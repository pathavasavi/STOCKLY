from datetime import datetime, timezone
import math
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_permission, resolve_branch_scope
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import (
    Branch,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    Supplier,
    User,
)
from app.schemas import PurchaseOrderOut, PurchaseOrderStatusRequest
from app.schemas.purchasing import (
    PurchaseOrderCreateV2Request,
    PurchaseOrderDetailOut,
    PurchaseOrderItemIn,
    PurchaseOrderListResponse,
    PurchaseOrderReceiveRequest,
    PurchaseOrderRejectRequest,
    PurchaseOrderSummaryOut,
    PurchaseOrderUpdateRequest,
    PurchaseSuggestionsResponse,
)
from app.services.purchasing import (
    compute_po_totals,
    ensure_po_items_for_legacy_po,
    generate_purchase_suggestions,
    receive_purchase_order_items,
    serialize_po_detail,
    serialize_po_summary,
    validate_po_creation_pos_freshness,
)

router = APIRouter(prefix="/api/purchase-orders", tags=["Purchase Orders"])


def _load_po_detail(db: Session, po_id: str) -> Optional[PurchaseOrder]:
    return db.scalar(
        select(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.items),
            joinedload(PurchaseOrder.receipts).joinedload(PurchaseReceipt.items),
            joinedload(PurchaseOrder.receipts).joinedload(PurchaseReceipt.received_by),
            joinedload(PurchaseOrder.created_by),
            joinedload(PurchaseOrder.approved_by),
            joinedload(PurchaseOrder.received_by),
        )
        .where(PurchaseOrder.id == po_id)
    )


@router.get("", response_model=List[PurchaseOrderSummaryOut])
def list_purchase_orders(
    branch_id: Optional[str] = Query(default=None),
    supplier_id: Optional[int] = Query(default=None, ge=1),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("purchase_orders:read")),
    db: Session = Depends(get_db),
) -> List[PurchaseOrderSummaryOut]:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    stmt = (
        select(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.items),
            joinedload(PurchaseOrder.created_by),
            joinedload(PurchaseOrder.approved_by),
            joinedload(PurchaseOrder.received_by),
        )
        .order_by(desc(PurchaseOrder.created_at))
    )
    if scoped_branch_id:
        stmt = stmt.where(PurchaseOrder.branch_id == scoped_branch_id)
    elif current_user.business_id is not None:
        stmt = stmt.where(
            PurchaseOrder.branch_id.in_(
                select(Branch.id).where(Branch.business_id == current_user.business_id)
            )
        )
    if supplier_id:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status_filter and status_filter != "All":
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PurchaseOrder.po_number.ilike(q),
                PurchaseOrder.supplier.ilike(q),
                PurchaseOrder.sku.ilike(q),
                PurchaseOrder.product_name.ilike(q),
            )
        )

    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    rows = list(db.scalars(stmt).unique().all())
    return [serialize_po_summary(po, include_cost=include_cost) for po in rows]


@router.get("/paginated", response_model=PurchaseOrderListResponse)
def list_purchase_orders_paginated(
    branch_id: Optional[str] = Query(default=None),
    supplier_id: Optional[int] = Query(default=None, ge=1),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    current_user: User = Depends(require_permission("purchase_orders:read")),
    db: Session = Depends(get_db),
) -> PurchaseOrderListResponse:
    items = list_purchase_orders(
        branch_id=branch_id,
        supplier_id=supplier_id,
        status_filter=status_filter,
        search=search,
        current_user=current_user,
        db=db,
    )
    total = len(items)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    return PurchaseOrderListResponse(
        items=items[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/suggestions", response_model=PurchaseSuggestionsResponse)
def get_purchase_suggestions(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("suggestions:view")),
    db: Session = Depends(get_db),
) -> PurchaseSuggestionsResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return generate_purchase_suggestions(
        db,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        include_cost=include_cost,
    )


@router.get("/{po_id}", response_model=PurchaseOrderDetailOut)
def get_purchase_order_detail(
    po_id: str,
    current_user: User = Depends(require_permission("purchase_orders:read")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")

    resolve_branch_scope(po.branch_id, current_user, db)
    ensure_po_items_for_legacy_po(db, po)
    db.commit()
    reloaded = _load_po_detail(db, po_id)
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(reloaded, include_cost=include_cost)  # type: ignore[arg-type]


@router.post(
    "",
    response_model=PurchaseOrderDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def create_purchase_order(
    payload: PurchaseOrderCreateV2Request,
    current_user: User = Depends(require_permission("purchase_orders:manage")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    scoped_branch_id = resolve_branch_scope(payload.branch_id, current_user, db)
    branch = db.get(Branch, scoped_branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Target branch not found")

    supplier_obj: Optional[Supplier] = None
    supplier_name = (payload.supplier or "").strip()
    if payload.supplier_id is not None:
        supplier_obj = db.get(Supplier, payload.supplier_id)
        if supplier_obj is None:
            raise HTTPException(status_code=404, detail="Supplier not found")
        if branch.business_id is not None and supplier_obj.business_id != branch.business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: supplier belongs to another business workspace",
            )
        if supplier_obj.status != "active":
            raise HTTPException(
                status_code=400,
                detail=f"Supplier '{supplier_obj.name}' is inactive",
            )
        supplier_name = supplier_obj.name

    items_in = payload.items or [
        PurchaseOrderItemIn(
            sku=payload.sku or "",
            product_name=payload.product_name or "",
            ordered_quantity=payload.quantity or 1,
            unit_cost=payload.unit_cost or 0.0,
            tax_percentage=0.0,
            discount_amount=0.0,
        )
    ]

    validate_po_creation_pos_freshness(
        db,
        branch=branch,
        source=payload.source,
        items_in=items_in,
    )

    finalized, subtotal, total_tax, discount, total_amount = compute_po_totals(
        items_in,
        payload.discount_amount,
        db,
        supplier_id=supplier_obj.id if supplier_obj else None,
        business_id=branch.business_id,
    )

    po_suffix = uuid4().hex[:6].upper()
    lead_sku = finalized[0]["sku"]
    lead_name = (
        finalized[0]["product_name"]
        if len(finalized) == 1
        else f"{finalized[0]['product_name']} (+{len(finalized) - 1} more)"
    )
    total_qty = sum(line["ordered_quantity"] for line in finalized)
    eta_label = (
        payload.expected_delivery_date.strftime("%b %d, %Y")
        if payload.expected_delivery_date
        else (payload.eta_date or "TBD")
    )

    po = PurchaseOrder(
        id=f"po-{uuid4().hex[:10]}",
        po_number=f"PO-2026-{po_suffix}",
        sku=lead_sku,
        product_name=lead_name,
        branch_id=branch.id,
        branch_name=branch.name,
        supplier_id=supplier_obj.id if supplier_obj else None,
        supplier=supplier_name,
        quantity=total_qty,
        total_cost=int(round(float(total_amount))),
        subtotal_amount=subtotal,
        tax_amount=total_tax,
        discount_amount=discount,
        total_amount=total_amount,
        status="Pending approval" if payload.submit_for_approval else "Draft",
        expected_delivery_date=payload.expected_delivery_date,
        eta_date=eta_label,
        source=payload.source,
        notes=payload.notes.strip() if payload.notes else None,
        created_by_user_id=current_user.id,
    )
    for line in finalized:
        po.items.append(PurchaseOrderItem(**line))

    db.add(po)
    db.commit()
    reloaded = _load_po_detail(db, po.id)
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(reloaded, include_cost=include_cost)  # type: ignore[return-value]


@router.patch("/{po_id}", response_model=PurchaseOrderDetailOut)
def update_draft_purchase_order(
    po_id: str,
    payload: PurchaseOrderUpdateRequest,
    current_user: User = Depends(require_permission("purchase_orders:manage")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")

    resolve_branch_scope(po.branch_id, current_user, db)
    if po.status != "Draft":
        raise HTTPException(
            status_code=400,
            detail="Only Draft purchase orders can be edited",
        )

    if payload.branch_id is not None:
        scoped = resolve_branch_scope(payload.branch_id, current_user, db)
        branch = db.get(Branch, scoped)
        if branch is None:
            raise HTTPException(status_code=404, detail="Branch not found")
        po.branch_id = branch.id
        po.branch_name = branch.name

    if payload.supplier_id is not None:
        sup = db.get(Supplier, payload.supplier_id)
        if sup is None or sup.status != "active":
            raise HTTPException(status_code=400, detail="Active supplier not found")
        target_br = db.get(Branch, po.branch_id)
        if target_br is not None and target_br.business_id is not None and sup.business_id != target_br.business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: supplier belongs to another business workspace",
            )
        po.supplier_id = sup.id
        po.supplier = sup.name

    if payload.expected_delivery_date is not None:
        po.expected_delivery_date = payload.expected_delivery_date
        po.eta_date = payload.expected_delivery_date.strftime("%b %d, %Y")

    if payload.notes is not None:
        po.notes = payload.notes.strip()

    if payload.items is not None:
        po.items.clear()
        db.flush()

        target_br = db.get(Branch, po.branch_id)
        discount_val = (
            payload.discount_amount
            if payload.discount_amount is not None
            else float(po.discount_amount)
        )
        finalized, subtotal, total_tax, discount, total_amount = compute_po_totals(
            payload.items,
            discount_val,
            db,
            supplier_id=po.supplier_id,
            business_id=target_br.business_id if target_br else current_user.business_id,
        )
        po.sku = finalized[0]["sku"]
        po.product_name = (
            finalized[0]["product_name"]
            if len(finalized) == 1
            else f"{finalized[0]['product_name']} (+{len(finalized) - 1} more)"
        )
        po.quantity = sum(line["ordered_quantity"] for line in finalized)
        po.subtotal_amount = subtotal
        po.tax_amount = total_tax
        po.discount_amount = discount
        po.total_amount = total_amount
        po.total_cost = int(round(float(total_amount)))
        for line in finalized:
            po.items.append(PurchaseOrderItem(**line))

    db.commit()
    db.expire_all()
    reloaded = _load_po_detail(db, po.id)
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(reloaded, include_cost=include_cost)  # type: ignore[return-value]


@router.post("/{po_id}/submit", response_model=PurchaseOrderDetailOut)
def submit_purchase_order(
    po_id: str,
    current_user: User = Depends(require_permission("purchase_orders:manage")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    resolve_branch_scope(po.branch_id, current_user, db)
    if po.status != "Draft":
        raise HTTPException(
            status_code=400, detail="Only Draft purchase orders can be submitted"
        )
    po.status = "Pending approval"
    po.rejection_reason = None
    db.commit()
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(_load_po_detail(db, po.id), include_cost=include_cost)  # type: ignore[arg-type]


@router.post("/{po_id}/approve", response_model=PurchaseOrderDetailOut)
def approve_purchase_order(
    po_id: str,
    current_user: User = Depends(require_permission("purchase_orders:approve")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    resolve_branch_scope(po.branch_id, current_user, db)
    if po.status not in ("Pending approval", "Draft", "Submitted"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot approve PO in '{po.status}' status",
        )
    po.status = "Approved"
    po.approved_by_user_id = current_user.id
    po.approved_at = datetime.now(timezone.utc)
    po.rejection_reason = None
    db.commit()
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(_load_po_detail(db, po.id), include_cost=include_cost)  # type: ignore[arg-type]


@router.post("/{po_id}/reject", response_model=PurchaseOrderDetailOut)
def reject_purchase_order(
    po_id: str,
    payload: PurchaseOrderRejectRequest,
    current_user: User = Depends(require_permission("purchase_orders:approve")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    resolve_branch_scope(po.branch_id, current_user, db)
    if po.status not in ("Pending approval", "Submitted"):
        raise HTTPException(
            status_code=400,
            detail="Only Pending approval purchase orders can be rejected",
        )
    po.status = "Draft"
    po.rejection_reason = payload.reason.strip()
    db.commit()
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(_load_po_detail(db, po.id), include_cost=include_cost)  # type: ignore[arg-type]


@router.post("/{po_id}/cancel", response_model=PurchaseOrderDetailOut)
def cancel_purchase_order(
    po_id: str,
    current_user: User = Depends(require_permission("purchase_orders:manage")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = _load_po_detail(db, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    resolve_branch_scope(po.branch_id, current_user, db)

    if po.status in ("Received", "Partially received", "Cancelled"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot cancel PO in '{po.status}' status",
        )
    if any(it.received_quantity > 0 for it in po.items):
        raise HTTPException(
            status_code=400,
            detail="Cannot cancel a PO that already has received items",
        )
    po.status = "Cancelled"
    po.cancelled_at = datetime.now(timezone.utc)
    db.commit()
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(_load_po_detail(db, po.id), include_cost=include_cost)  # type: ignore[arg-type]


@router.post("/{po_id}/receive", response_model=PurchaseOrderDetailOut)
def receive_purchase_order(
    po_id: str,
    payload: PurchaseOrderReceiveRequest,
    current_user: User = Depends(require_permission("purchase_orders:receive")),
    db: Session = Depends(get_db),
) -> PurchaseOrderDetailOut:
    po = db.get(PurchaseOrder, po_id)
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    resolve_branch_scope(po.branch_id, current_user, db)

    updated = receive_purchase_order_items(
        db,
        po_id=po_id,
        payload=payload,
        current_user=current_user,
    )
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    return serialize_po_detail(updated, include_cost=include_cost)


@router.patch("/{po_id}/status", response_model=PurchaseOrderOut)
def update_purchase_order_status_legacy(
    po_id: str,
    payload: PurchaseOrderStatusRequest,
    current_user: User = Depends(require_permission("purchase_orders:manage")),
    db: Session = Depends(get_db),
) -> PurchaseOrder:
    """
    Restricted backward-compatible PO status endpoint.
    Enforces row locking, RBAC for approval/receiving, and state validation;
    direct receiving via this legacy route is disabled (use /{po_id}/receive).
    """
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .with_for_update()
    )
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")

    resolve_branch_scope(po.branch_id, current_user, db)

    if payload.status == "Received":
        if not has_permission(Role(current_user.role), "purchase_orders:receive"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required permission: purchase_orders:receive",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Direct transition to 'Received' via this legacy endpoint is disabled. "
                "Use POST /api/purchase-orders/{po_id}/receive to record a verified PurchaseReceipt."
            ),
        )

    if po.status in ("Received", "Partially received", "Cancelled", "Rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot modify purchase order in '{po.status}' status",
        )

    if payload.status == po.status:
        return po

    if payload.status == "In Transit":
        if not has_permission(Role(current_user.role), "purchase_orders:approve"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required permission: purchase_orders:approve",
            )
        if po.status != "Approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only Approved purchase orders can transition to In Transit (current: '{po.status}')",
            )
    elif payload.status == "Submitted":
        if po.status != "Draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only Draft purchase orders can transition to Submitted (current: '{po.status}')",
            )
    elif payload.status == "Draft":
        if po.status != "Submitted":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot revert purchase order from '{po.status}' to Draft",
            )

    po.status = payload.status
    db.commit()
    db.refresh(po)
    return po
