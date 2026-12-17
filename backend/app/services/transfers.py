from datetime import datetime, timezone
from typing import List, Optional
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import resolve_branch_scope
from app.core.rbac import Role
from app.models.entities import (
    Branch,
    BranchInventory,
    MovementType,
    Product,
    StockMovement,
    StockTransfer,
    StockTransferItem,
    User,
)
from app.schemas.transfers import (
    StockTransferBranchOption,
    StockTransferCreateRequest,
    StockTransferItemOut,
    StockTransferOut,
    StockTransferReceiveRequest,
    StockTransferSourceProductOut,
)
from app.services.inventory import apply_stock_movement
from app.services.notifications import emit_transfer_lifecycle_notification

CANCELLABLE_STATUSES = {"Suggested", "Draft", "Submitted", "Approved"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _transfer_query():
    return select(StockTransfer).options(
        selectinload(StockTransfer.items),
        selectinload(StockTransfer.created_by),
        selectinload(StockTransfer.submitted_by),
        selectinload(StockTransfer.approved_by),
        selectinload(StockTransfer.rejected_by),
        selectinload(StockTransfer.dispatched_by),
        selectinload(StockTransfer.received_by),
        selectinload(StockTransfer.cancelled_by),
    )


def serialize_transfer(tr: StockTransfer) -> StockTransferOut:
    items_sorted = sorted(tr.items or [], key=lambda x: x.id)
    item_outs = [
        StockTransferItemOut(
            id=it.id,
            product_id=it.product_id,
            sku=it.sku,
            product_name=it.product_name,
            unit_of_measurement=it.unit_of_measurement,
            requested_qty=it.requested_qty,
            dispatched_qty=it.dispatched_qty,
            received_qty=it.received_qty,
            remaining_to_receive_qty=max(0, it.dispatched_qty - it.received_qty),
        )
        for it in items_sorted
    ]
    return StockTransferOut(
        id=tr.id,
        transfer_number=tr.transfer_number,
        business_id=tr.business_id,
        product_id=tr.product_id,
        sku=tr.sku,
        product_name=tr.product_name,
        from_branch_id=tr.from_branch_id,
        from_branch_name=tr.from_branch_name,
        from_branch_surplus=tr.from_branch_surplus,
        to_branch_id=tr.to_branch_id,
        to_branch_name=tr.to_branch_name,
        to_branch_deficit=tr.to_branch_deficit,
        transfer_qty=tr.transfer_qty,
        dispatched_qty=tr.dispatched_qty,
        received_qty=tr.received_qty,
        estimated_transit_days=tr.estimated_transit_days,
        impact_note=tr.impact_note,
        notes=tr.notes,
        priority=tr.priority,
        status=tr.status,
        is_invalid=tr.is_invalid,
        validation_error=tr.validation_error,
        rejection_reason=tr.rejection_reason,
        cancellation_reason=tr.cancellation_reason,
        receipt_notes=tr.receipt_notes,
        created_by_name=tr.created_by.full_name if tr.created_by else None,
        submitted_by_name=tr.submitted_by.full_name if tr.submitted_by else None,
        approved_by_name=tr.approved_by.full_name if tr.approved_by else None,
        rejected_by_name=tr.rejected_by.full_name if tr.rejected_by else None,
        dispatched_by_name=tr.dispatched_by.full_name if tr.dispatched_by else None,
        received_by_name=tr.received_by.full_name if tr.received_by else None,
        cancelled_by_name=tr.cancelled_by.full_name if tr.cancelled_by else None,
        created_at=tr.created_at,
        updated_at=tr.updated_at,
        submitted_at=tr.submitted_at,
        approved_at=tr.approved_at,
        rejected_at=tr.rejected_at,
        dispatched_at=tr.dispatched_at,
        received_at=tr.received_at,
        cancelled_at=tr.cancelled_at,
        items=item_outs,
    )


def _load_transfer_for_update(
    db: Session, transfer_id: str, current_user: User
) -> StockTransfer:
    transfer = db.scalar(
        select(StockTransfer)
        .where(StockTransfer.id == transfer_id)
        .with_for_update()
    )
    if transfer is None:
        raise HTTPException(status_code=404, detail="Stock transfer not found")

    from_br = db.get(Branch, transfer.from_branch_id)
    to_br = db.get(Branch, transfer.to_branch_id)
    if current_user.business_id is not None:
        if (
            (transfer.business_id is not None and transfer.business_id != current_user.business_id)
            or (from_br is not None and from_br.business_id != current_user.business_id)
            or (to_br is not None and to_br.business_id != current_user.business_id)
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: transfer belongs to another business workspace",
            )

    if current_user.role != Role.OWNER_ADMIN and current_user.branch_id is not None:
        if current_user.branch_id not in (
            transfer.from_branch_id,
            transfer.to_branch_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: transfer does not involve your assigned branch",
            )

    return transfer


def _reload_serialized(db: Session, transfer_id: str) -> StockTransferOut:
    loaded = db.scalar(_transfer_query().where(StockTransfer.id == transfer_id))
    if loaded is None:
        raise HTTPException(status_code=404, detail="Stock transfer not found")
    return serialize_transfer(loaded)


def list_transfers(
    db: Session,
    *,
    current_user: User,
    branch_id: Optional[str] = None,
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
) -> List[StockTransferOut]:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    stmt = _transfer_query().order_by(desc(StockTransfer.created_at), desc(StockTransfer.id))

    if scoped_branch_id:
        stmt = stmt.where(
            or_(
                StockTransfer.from_branch_id == scoped_branch_id,
                StockTransfer.to_branch_id == scoped_branch_id,
            )
        )
    elif current_user.business_id is not None:
        biz_branches = select(Branch.id).where(Branch.business_id == current_user.business_id)
        stmt = stmt.where(
            or_(
                StockTransfer.business_id == current_user.business_id,
                StockTransfer.from_branch_id.in_(biz_branches),
                StockTransfer.to_branch_id.in_(biz_branches),
            )
        )

    if status_filter and status_filter != "All":
        stmt = stmt.where(StockTransfer.status == status_filter)

    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                StockTransfer.transfer_number.ilike(q),
                StockTransfer.sku.ilike(q),
                StockTransfer.product_name.ilike(q),
                StockTransfer.from_branch_name.ilike(q),
                StockTransfer.to_branch_name.ilike(q),
            )
        )

    rows = list(db.scalars(stmt).unique().all())
    return [serialize_transfer(tr) for tr in rows]


def list_transfer_branch_options(
    db: Session, *, current_user: User
) -> List[StockTransferBranchOption]:
    stmt = select(Branch).where(
        Branch.is_active.is_(True),
        Branch.verification_status == "Approved",
    )
    if current_user.business_id is not None:
        stmt = stmt.where(Branch.business_id == current_user.business_id)
    rows = list(db.scalars(stmt.order_by(Branch.code.asc())).all())
    return [StockTransferBranchOption.model_validate(b) for b in rows]


def search_source_branch_stock(
    db: Session,
    *,
    current_user: User,
    from_branch_id: str,
    search: Optional[str] = None,
) -> List[StockTransferSourceProductOut]:
    branch = db.get(Branch, from_branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Source branch not found")
    if (
        current_user.business_id is not None
        and branch.business_id != current_user.business_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: source branch belongs to another business workspace",
        )
    if not branch.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source branch is inactive",
        )

    stmt = (
        select(Product, BranchInventory)
        .outerjoin(
            BranchInventory,
            (BranchInventory.product_id == Product.id)
            & (BranchInventory.branch_id == from_branch_id),
        )
        .where(Product.status == "active")
    )
    if branch.business_id is not None:
        stmt = stmt.where(Product.business_id == branch.business_id)
    elif current_user.business_id is not None:
        stmt = stmt.where(Product.business_id == current_user.business_id)

    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(q),
                Product.sku.ilike(q),
                Product.barcode.ilike(q),
                Product.category.ilike(q),
            )
        )

    stmt = stmt.order_by(
        func.coalesce(BranchInventory.available_quantity, 0).desc(),
        Product.name.asc(),
    ).limit(100)

    rows = db.execute(stmt).all()
    results: List[StockTransferSourceProductOut] = []
    for product, inv in rows:
        results.append(
            StockTransferSourceProductOut(
                product_id=product.id,
                sku=product.sku,
                barcode=product.barcode,
                product_name=product.name,
                category=product.category,
                unit_of_measurement=product.unit_of_measurement,
                available_quantity=inv.available_quantity if inv is not None else 0,
                minimum_stock_level=inv.minimum_stock_level if inv is not None else 0,
                reorder_level=inv.reorder_level if inv is not None else 0,
            )
        )
    return results


def create_stock_transfer(
    db: Session, *, current_user: User, payload: StockTransferCreateRequest
) -> StockTransferOut:
    from_id = payload.from_branch_id.strip()
    to_id = payload.to_branch_id.strip()
    if from_id == to_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Source and destination branches must be different",
        )

    from_br = db.get(Branch, from_id)
    to_br = db.get(Branch, to_id)
    if from_br is None:
        raise HTTPException(status_code=404, detail="Source branch not found")
    if to_br is None:
        raise HTTPException(status_code=404, detail="Destination branch not found")

    if (
        from_br.business_id is not None
        and to_br.business_id is not None
        and from_br.business_id != to_br.business_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-business stock transfers are strictly prohibited",
        )

    if current_user.business_id is not None and (
        from_br.business_id != current_user.business_id
        or to_br.business_id != current_user.business_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: transfers can only operate between branches in your workspace",
        )

    if not from_br.is_active or not to_br.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both source and destination branches must be active",
        )

    if current_user.role != Role.OWNER_ADMIN and current_user.branch_id is not None:
        if current_user.branch_id not in (from_br.id, to_br.id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: branch manager can only create transfers involving their assigned branch",
            )

    biz_id = from_br.business_id if from_br.business_id is not None else current_user.business_id
    prepared_items: List[dict] = []
    seen_product_ids: set[int] = set()
    lead_surplus = 0
    lead_deficit = 0

    for item_in in payload.items:
        product: Optional[Product] = None
        if item_in.product_id is not None:
            product = db.get(Product, item_in.product_id)
        elif item_in.sku is not None:
            p_stmt = select(Product).where(func.lower(Product.sku) == item_in.sku.strip().lower())
            if biz_id is not None:
                p_stmt = p_stmt.where(Product.business_id == biz_id)
            product = db.scalar(p_stmt)

        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product not found for transfer item ({item_in.product_id or item_in.sku})",
            )
        if biz_id is not None and product.business_id != biz_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: product '{product.sku}' belongs to another business workspace",
            )
        if product.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Product '{product.sku}' is inactive and cannot be transferred",
            )
        if product.id in seen_product_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate product '{product.sku}' in transfer line items",
            )
        seen_product_ids.add(product.id)

        from_inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == from_br.id,
                BranchInventory.product_id == product.id,
            )
        )
        available = from_inv.available_quantity if from_inv is not None else 0
        if item_in.requested_qty > available:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient source stock for {product.sku} at {from_br.name}: "
                    f"available {available}, requested {item_in.requested_qty}"
                ),
            )

        to_inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == to_br.id,
                BranchInventory.product_id == product.id,
            )
        )
        to_avail = to_inv.available_quantity if to_inv is not None else 0
        to_target = (
            max(to_inv.minimum_stock_level, to_inv.reorder_level)
            if to_inv is not None
            else 0
        )
        if not prepared_items:
            lead_surplus = available
            lead_deficit = max(0, to_target - to_avail)

        prepared_items.append(
            {
                "product": product,
                "requested_qty": item_in.requested_qty,
            }
        )

    now = _utc_now()
    lead_prod: Product = prepared_items[0]["product"]
    lead_name = (
        lead_prod.name
        if len(prepared_items) == 1
        else f"{lead_prod.name} (+{len(prepared_items) - 1} more)"
    )
    total_qty = sum(entry["requested_qty"] for entry in prepared_items)
    tr_id = f"tr-{uuid4().hex[:10]}"
    tr_number = f"TR-2026-{uuid4().hex[:6].upper()}"
    initial_status = "Submitted" if payload.submit_for_approval else "Draft"

    transfer = StockTransfer(
        id=tr_id,
        transfer_number=tr_number,
        business_id=biz_id,
        product_id=lead_prod.id,
        sku=lead_prod.sku,
        product_name=lead_name,
        from_branch_id=from_br.id,
        from_branch_name=from_br.name,
        from_branch_surplus=lead_surplus,
        to_branch_id=to_br.id,
        to_branch_name=to_br.name,
        to_branch_deficit=lead_deficit,
        transfer_qty=total_qty,
        dispatched_qty=0,
        received_qty=0,
        estimated_transit_days=payload.estimated_transit_days,
        impact_note=payload.impact_note.strip()
        or f"Rebalance stock from {from_br.name} to {to_br.name}",
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        priority=payload.priority,
        status=initial_status,
        is_invalid=False,
        validation_error=None,
        created_by_user_id=current_user.id,
        submitted_by_user_id=current_user.id if payload.submit_for_approval else None,
        submitted_at=now if payload.submit_for_approval else None,
        created_at=now,
        updated_at=now,
    )
    db.add(transfer)
    db.flush()

    for entry in prepared_items:
        prod = entry["product"]
        db.add(
            StockTransferItem(
                transfer_id=transfer.id,
                product_id=prod.id,
                sku=prod.sku,
                product_name=prod.name,
                unit_of_measurement=prod.unit_of_measurement,
                requested_qty=entry["requested_qty"],
                dispatched_qty=0,
                received_qty=0,
            )
        )

    db.flush()
    emit_transfer_lifecycle_notification(
        db, transfer=transfer, event_stage="created", actor=current_user
    )
    if payload.submit_for_approval:
        emit_transfer_lifecycle_notification(
            db, transfer=transfer, event_stage="submitted", actor=current_user
        )
    db.commit()
    return _reload_serialized(db, transfer.id)


def submit_stock_transfer(
    db: Session, *, current_user: User, transfer_id: str
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.is_invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=transfer.validation_error
            or "Invalid transfer record cannot be submitted; requires manual review.",
        )
    if transfer.status not in ("Draft", "Suggested"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only Draft or Suggested transfers can be submitted (current status: {transfer.status})",
        )

    now = _utc_now()
    transfer.status = "Submitted"
    transfer.submitted_by_user_id = current_user.id
    transfer.submitted_at = now
    transfer.updated_at = now
    emit_transfer_lifecycle_notification(
        db, transfer=transfer, event_stage="submitted", actor=current_user
    )
    db.commit()
    return _reload_serialized(db, transfer.id)


def approve_stock_transfer(
    db: Session, *, current_user: User, transfer_id: str
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.is_invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=transfer.validation_error
            or "Invalid transfer record cannot be approved; requires manual review.",
        )
    if transfer.status == "Approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stock transfer is already approved",
        )
    if transfer.status != "Submitted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only Submitted transfers can be approved (current status: {transfer.status})",
        )

    now = _utc_now()
    transfer.status = "Approved"
    transfer.approved_by_user_id = current_user.id
    transfer.approved_at = now
    transfer.updated_at = now
    emit_transfer_lifecycle_notification(
        db, transfer=transfer, event_stage="approved", actor=current_user
    )
    db.commit()
    return _reload_serialized(db, transfer.id)


def reject_stock_transfer(
    db: Session, *, current_user: User, transfer_id: str, reason: str
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.status != "Submitted":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only Submitted transfers can be rejected (current status: {transfer.status})",
        )

    now = _utc_now()
    transfer.status = "Rejected"
    transfer.rejection_reason = reason.strip()
    transfer.rejected_by_user_id = current_user.id
    transfer.rejected_at = now
    transfer.updated_at = now
    emit_transfer_lifecycle_notification(
        db, transfer=transfer, event_stage="rejected", actor=current_user
    )
    db.commit()
    return _reload_serialized(db, transfer.id)


def dispatch_stock_transfer(
    db: Session, *, current_user: User, transfer_id: str
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.is_invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=transfer.validation_error
            or "Invalid transfer record cannot be dispatched; requires manual review.",
        )

    if current_user.role != Role.OWNER_ADMIN and current_user.branch_id is not None:
        if current_user.branch_id != transfer.from_branch_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: only the source branch manager or workspace owner can dispatch stock",
            )

    if transfer.status in ("Dispatched", "Partially Received", "Received"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer has already been dispatched",
        )
    if transfer.status != "Approved":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only Approved transfers can be dispatched (current status: {transfer.status})",
        )

    existing_out = db.scalar(
        select(StockMovement.id).where(
            StockMovement.reference_id == transfer.id,
            StockMovement.movement_type == MovementType.TRANSFER_OUT,
        )
    )
    if existing_out is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate dispatch blocked: TRANSFER_OUT movement already recorded",
        )

    items = list(
        db.scalars(
            select(StockTransferItem)
            .where(StockTransferItem.transfer_id == transfer.id)
            .order_by(StockTransferItem.id.asc())
            .with_for_update()
        ).all()
    )
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transfer has no valid product items to dispatch",
        )

    biz_id = transfer.business_id
    try:
        total_dispatched = 0
        for item in items:
            if item.product_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line item SKU '{item.sku}' is not linked to a valid product",
                )
            product = db.get(Product, item.product_id)
            if product is None or (
                biz_id is not None and product.business_id != biz_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product '{item.sku}' is invalid for this workspace",
                )

            apply_stock_movement(
                db,
                branch_id=transfer.from_branch_id,
                product_id=product.id,
                quantity_change=-item.requested_qty,
                movement_type=MovementType.TRANSFER_OUT,
                user_id=current_user.id,
                reason=f"Transfer {transfer.transfer_number} dispatched to {transfer.to_branch_name}",
                reference_id=transfer.id,
            )
            item.dispatched_qty = item.requested_qty
            total_dispatched += item.requested_qty

        now = _utc_now()
        transfer.dispatched_qty = total_dispatched
        transfer.status = "Dispatched"
        transfer.dispatched_by_user_id = current_user.id
        transfer.dispatched_at = now
        transfer.updated_at = now
        emit_transfer_lifecycle_notification(
            db, transfer=transfer, event_stage="dispatched", actor=current_user
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return _reload_serialized(db, transfer.id)


def receive_stock_transfer(
    db: Session,
    *,
    current_user: User,
    transfer_id: str,
    payload: Optional[StockTransferReceiveRequest] = None,
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.is_invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=transfer.validation_error
            or "Invalid transfer record cannot be received; requires manual review.",
        )

    if current_user.role != Role.OWNER_ADMIN and current_user.branch_id is not None:
        if current_user.branch_id != transfer.to_branch_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: only the destination branch manager or workspace owner can receive stock",
            )

    if transfer.status == "Received":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer has already been fully received",
        )
    if transfer.status not in ("Dispatched", "Partially Received"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only Dispatched or Partially Received transfers can be received (current status: {transfer.status})",
        )

    items = list(
        db.scalars(
            select(StockTransferItem)
            .where(StockTransferItem.transfer_id == transfer.id)
            .order_by(StockTransferItem.id.asc())
            .with_for_update()
        ).all()
    )
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transfer has no items to receive",
        )

    item_map = {it.id: it for it in items}
    qty_plan: list[tuple[StockTransferItem, int]] = []

    if payload and payload.items:
        seen_ids: set[int] = set()
        for line in payload.items:
            if line.transfer_item_id in seen_ids:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Duplicate item ID {line.transfer_item_id} in receipt",
                )
            seen_ids.add(line.transfer_item_id)
            it = item_map.get(line.transfer_item_id)
            if it is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Transfer item {line.transfer_item_id} not found",
                )
            remaining = max(0, it.dispatched_qty - it.received_qty)
            if line.quantity_received > remaining:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot receive {line.quantity_received} units of {it.sku}; only {remaining} remaining in transit",
                )
            if line.quantity_received > 0:
                qty_plan.append((it, line.quantity_received))
    else:
        for it in items:
            remaining = max(0, it.dispatched_qty - it.received_qty)
            if remaining > 0:
                qty_plan.append((it, remaining))

    if not qty_plan:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a positive quantity to receive",
        )

    try:
        for it, qty_in in qty_plan:
            if it.product_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Line item SKU '{it.sku}' is not linked to a valid product",
                )
            apply_stock_movement(
                db,
                branch_id=transfer.to_branch_id,
                product_id=it.product_id,
                quantity_change=qty_in,
                movement_type=MovementType.TRANSFER_IN,
                user_id=current_user.id,
                reason=f"Transfer {transfer.transfer_number} received from {transfer.from_branch_name}",
                reference_id=transfer.id,
            )
            it.received_qty += qty_in

        now = _utc_now()
        transfer.received_qty = sum(it.received_qty for it in items)
        all_done = all(it.received_qty == it.dispatched_qty for it in items)
        transfer.status = "Received" if all_done else "Partially Received"
        transfer.received_by_user_id = current_user.id
        transfer.received_at = now
        if payload and payload.notes and payload.notes.strip():
            transfer.receipt_notes = payload.notes.strip()
        transfer.updated_at = now
        emit_transfer_lifecycle_notification(
            db,
            transfer=transfer,
            event_stage="received" if all_done else "partially_received",
            actor=current_user,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return _reload_serialized(db, transfer.id)


def cancel_stock_transfer(
    db: Session,
    *,
    current_user: User,
    transfer_id: str,
    reason: Optional[str] = None,
) -> StockTransferOut:
    transfer = _load_transfer_for_update(db, transfer_id, current_user)
    if transfer.status == "Cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stock transfer is already cancelled",
        )
    if transfer.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Transfer cannot be cancelled once {transfer.status}",
        )

    now = _utc_now()
    transfer.status = "Cancelled"
    transfer.cancellation_reason = reason.strip() if reason and reason.strip() else None
    transfer.cancelled_by_user_id = current_user.id
    transfer.cancelled_at = now
    transfer.updated_at = now
    emit_transfer_lifecycle_notification(
        db, transfer=transfer, event_stage="cancelled", actor=current_user
    )
    db.commit()
    return _reload_serialized(db, transfer.id)
