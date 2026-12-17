from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import math
import re
from typing import Dict, List, Optional, Sequence, Tuple
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.rbac import Role, has_permission
from app.models.entities import (
    Branch,
    BranchInventory,
    MovementType,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    Supplier,
    SupplierProduct,
    User,
)
from app.schemas.purchasing import (
    PurchaseOrderDetailOut,
    PurchaseOrderItemIn,
    PurchaseOrderItemOut,
    PurchaseOrderReceiveRequest,
    PurchaseOrderSummaryOut,
    PurchaseReceiptItemOut,
    PurchaseReceiptOut,
    PurchaseSuggestionOut,
    PurchaseSuggestionsResponse,
)
from app.services.forecasting import compute_pos_freshness
from app.services.inventory import apply_stock_movement
from app.services.notifications import emit_stock_movement_notification
from app.services.inventory_intelligence import (
    compute_safety_stock_and_rop,
    get_workspace_intelligence_settings,
    load_in_transit_transfer_map,
    load_supplier_lead_time_stats,
)

ACTIVE_INCOMING_PO_STATUSES = (
    "Pending approval",
    "Approved",
    "Partially received",
    "Submitted",
    "In Transit",
)


def compute_po_totals(
    items_in: List[PurchaseOrderItemIn],
    bill_discount: float,
    db: Session,
    supplier_id: Optional[int] = None,
    business_id: Optional[int] = None,
) -> Tuple[List[dict], Decimal, Decimal, Decimal, Decimal]:
    prepared_lines: List[dict] = []
    raw_subtotal = Decimal("0.00")
    line_discounts_sum = Decimal("0.00")

    for item in items_in:
        sku_clean = item.sku.strip().upper()
        product = None
        if item.product_id is not None:
            product = db.get(Product, item.product_id)
            if product is None:
                raise HTTPException(status_code=404, detail=f"Product ID {item.product_id} not found")
            if business_id is not None and product.business_id != business_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: product belongs to another business workspace",
                )
        if product is None:
            p_stmt = select(Product).where(func.lower(Product.sku) == sku_clean.lower())
            if business_id is not None:
                p_stmt = p_stmt.where(Product.business_id == business_id)
            product = db.scalar(p_stmt)

        resolved_unit_cost = item.unit_cost
        if resolved_unit_cost is None and product is not None:
            sp_cost = None
            if supplier_id is not None:
                sp_row = db.scalar(
                    select(SupplierProduct).where(
                        SupplierProduct.supplier_id == supplier_id,
                        SupplierProduct.product_id == product.id,
                    )
                )
                if sp_row is not None and sp_row.unit_cost is not None:
                    sp_cost = float(sp_row.unit_cost)
            resolved_unit_cost = sp_cost if sp_cost is not None else float(product.cost_price)
        if resolved_unit_cost is None:
            resolved_unit_cost = 0.0

        line_sub = Decimal(str(round(item.ordered_quantity * resolved_unit_cost, 2)))
        line_disc = Decimal(str(round(item.discount_amount, 2)))
        raw_subtotal += line_sub
        line_discounts_sum += line_disc
        prepared_lines.append(
            {
                "product": product,
                "sku": product.sku if product else sku_clean,
                "product_name": product.name if product else item.product_name.strip(),
                "ordered_quantity": item.ordered_quantity,
                "unit_cost": Decimal(str(round(resolved_unit_cost, 2))),
                "tax_percentage": Decimal(str(round(item.tax_percentage, 2))),
                "line_sub": line_sub,
                "line_disc": line_disc,
            }
        )

    order_discount = (
        Decimal(str(round(bill_discount, 2)))
        if bill_discount > 0
        else line_discounts_sum
    )
    if order_discount > raw_subtotal:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Purchase order discount cannot exceed subtotal",
        )

    total_tax = Decimal("0.00")
    finalized: List[dict] = []
    for line in prepared_lines:
        if line_discounts_sum == Decimal("0.00") and order_discount > Decimal("0.00") and raw_subtotal > Decimal("0.00"):
            alloc_disc = (order_discount * (line["line_sub"] / raw_subtotal)).quantize(
                Decimal("0.01")
            )
        else:
            alloc_disc = line["line_disc"]
        taxable = max(Decimal("0.00"), line["line_sub"] - alloc_disc)
        line_tax = (taxable * (line["tax_percentage"] / Decimal("100.00"))).quantize(
            Decimal("0.01")
        )
        line_total = (taxable + line_tax).quantize(Decimal("0.01"))
        total_tax += line_tax

        finalized.append(
            {
                "product_id": line["product"].id if line["product"] else None,
                "sku": line["sku"],
                "product_name": line["product_name"],
                "ordered_quantity": line["ordered_quantity"],
                "unit_cost": line["unit_cost"],
                "tax_percentage": line["tax_percentage"],
                "discount_amount": alloc_disc,
                "line_subtotal": line["line_sub"],
                "line_tax": line_tax,
                "line_total": line_total,
            }
        )

    total_amount = (raw_subtotal - order_discount + total_tax).quantize(Decimal("0.01"))
    return finalized, raw_subtotal, total_tax, order_discount, total_amount


def serialize_po_summary(
    po: PurchaseOrder, *, include_cost: bool = True
) -> PurchaseOrderSummaryOut:
    items = po.items or []
    ordered_qty = sum(i.ordered_quantity for i in items) if items else po.quantity
    received_qty = sum(i.received_quantity for i in items) if items else (
        po.quantity if po.status == "Received" else 0
    )
    total_amt = float(po.total_amount) if float(po.total_amount or 0) > 0 else float(po.total_cost)
    sub_amt = float(po.subtotal_amount) if float(po.subtotal_amount or 0) > 0 else float(po.total_cost)

    return PurchaseOrderSummaryOut(
        id=po.id,
        po_number=po.po_number,
        sku=po.sku,
        product_name=po.product_name,
        branch_id=po.branch_id,
        branch_name=po.branch_name,
        supplier_id=po.supplier_id,
        supplier=po.supplier,
        quantity=ordered_qty,
        received_quantity=received_qty,
        total_cost=int(round(total_amt)) if include_cost else None,
        subtotal_amount=sub_amt if include_cost else None,
        tax_amount=float(po.tax_amount or 0.0) if include_cost else None,
        discount_amount=float(po.discount_amount or 0.0) if include_cost else None,
        total_amount=total_amt if include_cost else None,
        status=po.status,
        order_date=po.order_date,
        expected_delivery_date=po.expected_delivery_date,
        eta_date=po.eta_date,
        source=po.source,
        created_by_name=po.created_by.full_name if po.created_by else None,
        approved_by_name=po.approved_by.full_name if po.approved_by else None,
        received_by_name=po.received_by.full_name if po.received_by else None,
        created_at=po.created_at,
    )


def serialize_po_detail(
    po: PurchaseOrder, *, include_cost: bool = True
) -> PurchaseOrderDetailOut:
    summary = serialize_po_summary(po, include_cost=include_cost)
    item_outs = [
        PurchaseOrderItemOut(
            id=it.id,
            product_id=it.product_id,
            sku=it.sku,
            product_name=it.product_name,
            ordered_quantity=it.ordered_quantity,
            received_quantity=it.received_quantity,
            remaining_quantity=max(0, it.ordered_quantity - it.received_quantity),
            unit_cost=float(it.unit_cost) if include_cost else None,
            tax_percentage=float(it.tax_percentage),
            discount_amount=float(it.discount_amount) if include_cost else None,
            line_subtotal=float(it.line_subtotal) if include_cost else None,
            line_tax=float(it.line_tax) if include_cost else None,
            line_total=float(it.line_total) if include_cost else None,
        )
        for it in sorted(po.items, key=lambda x: x.id)
    ]
    receipt_outs = [
        PurchaseReceiptOut(
            id=r.id,
            delivery_reference=r.delivery_reference,
            received_by_name=r.received_by.full_name if r.received_by else "Staff",
            received_at=r.received_at,
            notes=r.notes,
            allow_over_receipt=r.allow_over_receipt,
            items=[
                PurchaseReceiptItemOut(
                    po_item_id=ri.po_item_id,
                    sku=ri.sku,
                    quantity_received=ri.quantity_received,
                )
                for ri in r.items
            ],
        )
        for r in sorted(po.receipts, key=lambda x: x.received_at, reverse=True)
    ]
    return PurchaseOrderDetailOut(
        **summary.model_dump(),
        notes=po.notes,
        rejection_reason=po.rejection_reason,
        approved_at=po.approved_at,
        received_at=po.received_at,
        cancelled_at=po.cancelled_at,
        items=item_outs,
        receipts=receipt_outs,
    )


def ensure_po_items_for_legacy_po(db: Session, po: PurchaseOrder) -> None:
    """Backfill PurchaseOrderItem for any legacy single-SKU seeded PO that lacks item rows."""
    if po.items:
        return
    product = db.scalar(
        select(Product).where(func.lower(Product.sku) == po.sku.lower())
    )
    unit_cost = round(float(po.total_cost) / max(1, po.quantity), 2)
    item = PurchaseOrderItem(
        purchase_order_id=po.id,
        product_id=product.id if product else None,
        sku=po.sku,
        product_name=po.product_name,
        ordered_quantity=po.quantity,
        received_quantity=po.quantity if po.status == "Received" else 0,
        unit_cost=Decimal(str(unit_cost)),
        tax_percentage=Decimal("0.00"),
        discount_amount=Decimal("0.00"),
        line_subtotal=Decimal(str(po.total_cost)),
        line_tax=Decimal("0.00"),
        line_total=Decimal(str(po.total_cost)),
    )
    db.add(item)
    db.flush()
    db.refresh(po)


def receive_purchase_order_items(
    db: Session,
    *,
    po_id: str,
    payload: PurchaseOrderReceiveRequest,
    current_user: User,
) -> PurchaseOrder:
    # Lock PO header and line items separately (PostgreSQL disallows FOR UPDATE on outer joins)
    po = db.scalar(
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .with_for_update()
    )
    if po is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")

    if po.status in ("Cancelled", "Draft", "Pending approval"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot receive goods for PO in '{po.status}' status. Approval is required first.",
        )
    if po.status == "Received":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Purchase order has already been fully received",
        )

    po_items = list(
        db.scalars(
            select(PurchaseOrderItem)
            .where(PurchaseOrderItem.purchase_order_id == po.id)
            .with_for_update()
        ).all()
    )
    if not po_items:
        ensure_po_items_for_legacy_po(db, po)
        po_items = list(
            db.scalars(
                select(PurchaseOrderItem)
                .where(PurchaseOrderItem.purchase_order_id == po.id)
                .with_for_update()
            ).all()
        )

    # Check duplicate delivery reference
    delivery_ref = payload.delivery_reference.strip() if payload.delivery_reference else None
    if delivery_ref:
        existing_ref = db.scalar(
            select(PurchaseReceipt).where(
                PurchaseReceipt.purchase_order_id == po.id,
                func.lower(PurchaseReceipt.delivery_reference) == delivery_ref.lower(),
            )
        )
        if existing_ref is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Delivery reference '{delivery_ref}' has already been received for {po.po_number}",
            )

    if payload.allow_over_receipt and not has_permission(
        Role(current_user.role), "purchase_orders:over_receive"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to receive more than the ordered quantity",
        )

    po_items_map: Dict[int, PurchaseOrderItem] = {it.id: it for it in po_items}
    now = datetime.now(timezone.utc)

    receipt = PurchaseReceipt(
        purchase_order_id=po.id,
        delivery_reference=delivery_ref,
        received_by_user_id=current_user.id,
        notes=payload.notes.strip() if payload.notes else None,
        allow_over_receipt=payload.allow_over_receipt,
        received_at=now,
    )
    db.add(receipt)
    db.flush()

    seen_item_ids: set[int] = set()
    po_branch = db.get(Branch, po.branch_id)
    po_biz_id = po_branch.business_id if po_branch is not None else current_user.business_id

    for line_in in payload.items:
        if line_in.po_item_id in seen_item_ids:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate PO item id {line_in.po_item_id} in receipt payload",
            )
        seen_item_ids.add(line_in.po_item_id)

        po_item = po_items_map.get(line_in.po_item_id)
        if po_item is None:
            raise HTTPException(
                status_code=404,
                detail=f"PO line item {line_in.po_item_id} not found on {po.po_number}",
            )

        remaining = max(0, po_item.ordered_quantity - po_item.received_quantity)
        if line_in.quantity_received > remaining and not payload.allow_over_receipt:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot receive {line_in.quantity_received} of {po_item.sku}: "
                    f"only {remaining} remaining (ordered {po_item.ordered_quantity}, "
                    f"received {po_item.received_quantity})"
                ),
            )

        po_item.received_quantity += line_in.quantity_received

        product = None
        if po_item.product_id is not None:
            cand = db.get(Product, po_item.product_id)
            if cand is not None and (po_biz_id is None or cand.business_id == po_biz_id):
                product = cand
        if product is None:
            p_stmt = select(Product).where(func.lower(Product.sku) == po_item.sku.lower())
            if po_biz_id is not None:
                p_stmt = p_stmt.where(Product.business_id == po_biz_id)
            product = db.scalar(p_stmt)

        if product is None:
            raise HTTPException(
                status_code=400,
                detail=f"SKU '{po_item.sku}' does not exist in Product Catalog and cannot update inventory",
            )

        _, mv_rec = apply_stock_movement(
            db,
            branch_id=po.branch_id,
            product_id=product.id,
            quantity_change=line_in.quantity_received,
            movement_type=MovementType.PURCHASE_RECEIVED,
            user_id=current_user.id,
            reason=(
                f"Received {line_in.quantity_received} units from {po.supplier}"
                + (f" (Ref: {delivery_ref})" if delivery_ref else "")
            ),
            reference_id=po.po_number,
        )
        if po_branch is not None:
            emit_stock_movement_notification(
                db,
                branch=po_branch,
                product=product,
                movement=mv_rec,
                actor=current_user,
            )

        db.add(
            PurchaseReceiptItem(
                receipt_id=receipt.id,
                po_item_id=po_item.id,
                product_id=product.id,
                sku=po_item.sku,
                quantity_received=line_in.quantity_received,
            )
        )

    all_received = all(
        it.received_quantity >= it.ordered_quantity for it in po_items
    )
    po.status = "Received" if all_received else "Partially received"
    po.received_by_user_id = current_user.id
    po.received_at = now

    db.commit()

    reloaded = db.scalar(
        select(PurchaseOrder)
        .options(
            joinedload(PurchaseOrder.items),
            joinedload(PurchaseOrder.receipts).joinedload(PurchaseReceipt.items),
            joinedload(PurchaseOrder.receipts).joinedload(PurchaseReceipt.received_by),
            joinedload(PurchaseOrder.created_by),
            joinedload(PurchaseOrder.approved_by),
            joinedload(PurchaseOrder.received_by),
        )
        .where(PurchaseOrder.id == po.id)
    )
    return reloaded  # type: ignore[return-value]


DEMAND_PO_SOURCES = {
    "demand forecast",
    "forecast",
    "festival buffer",
    "festival alert",
    "auto replenishment",
}
SUGGESTION_PO_SOURCES = {"suggestion", "low stock"}


def _load_recent_30d_sales_map(
    db: Session,
    *,
    ref_date: date,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
) -> Dict[Tuple[str, str], int]:
    cutoff_start = datetime.combine(ref_date - timedelta(days=30), time.min, tzinfo=timezone.utc)
    cutoff_end_excl = datetime.combine(ref_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
    sales_stmt = (
        select(
            PosBill.branch_id,
            func.lower(PosBillItem.sku).label("sku_lower"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("qty_sold"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .where(
            PosBill.created_at >= cutoff_start,
            PosBill.created_at < cutoff_end_excl,
            func.lower(PosBill.status).notin_(["cancelled", "voided"]),
            *([PosBill.branch_id == branch_id] if branch_id else []),
            *(
                [
                    PosBill.branch_id.in_(
                        select(Branch.id).where(Branch.business_id == business_id)
                    )
                ]
                if not branch_id and business_id is not None
                else []
            ),
        )
        .group_by(PosBill.branch_id, func.lower(PosBillItem.sku))
    )
    return {
        (r.branch_id, r.sku_lower): int(r.qty_sold or 0)
        for r in db.execute(sales_stmt).all()
    }


def normalize_po_source(source: Optional[str]) -> str:
    """Normalize PO source strings across spacing, underscores, hyphens, and casing."""
    normalized = re.sub(r"[\s_-]+", " ", (source or "Manual").strip().lower()).strip()
    return normalized or "manual"


def validate_po_creation_pos_freshness(
    db: Session,
    *,
    branch: Branch,
    source: str,
    items_in: Sequence[PurchaseOrderItemIn],
    as_of_date: Optional[date] = None,
) -> None:
    """Prevent direct PO creation from bypassing stale POS pauses on demand-based workflows."""
    src_norm = normalize_po_source(source)
    if src_norm not in DEMAND_PO_SOURCES and src_norm not in SUGGESTION_PO_SOURCES:
        return

    ref_date = as_of_date or datetime.now(timezone.utc).date()
    freshness = compute_pos_freshness(
        db, as_of_date=ref_date, branch_id=branch.id, business_id=branch.business_id
    )
    bf = freshness.by_branch.get(branch.id)
    if bf is None:
        return

    if src_norm in DEMAND_PO_SOURCES and bf.status != "fresh":
        if bf.status == "missing_history":
            detail = (
                f"Paused (Stale POS): Cannot create '{source}' purchase order for "
                f"{branch.code} ({branch.name}) because no valid POS sales history exists yet."
            )
        else:
            detail = (
                f"Paused (Stale POS): Cannot create '{source}' purchase order for "
                f"{branch.code} ({branch.name}) because POS sales data is {bf.data_lag_days} days stale "
                f"(latest valid sale: {bf.latest_pos_sale_date})."
            )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    if src_norm in SUGGESTION_PO_SOURCES and bf.status == "stale":
        sales_map = _load_recent_30d_sales_map(
            db, ref_date=ref_date, branch_id=branch.id, business_id=branch.business_id
        )
        blocked_skus = [
            it.sku
            for it in items_in
            if sales_map.get((branch.id, it.sku.strip().lower()), 0) >= 3
        ]
        if blocked_skus:
            sku_list = ", ".join(blocked_skus[:5])
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Paused (Stale POS): Cannot execute demand-based purchase suggestion for "
                    f"{branch.code} ({branch.name}) [{sku_list}] because POS sales data is "
                    f"{bf.data_lag_days} days stale (latest valid sale: {bf.latest_pos_sale_date}). "
                    "Sync recent POS sales before creating demand-driven orders."
                ),
            )


def generate_purchase_suggestions(
    db: Session,
    *,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    include_cost: bool = True,
    as_of_date: Optional[date] = None,
) -> PurchaseSuggestionsResponse:
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    freshness = compute_pos_freshness(
        db, as_of_date=ref_date, branch_id=branch_id, business_id=business_id
    )

    inv_stmt = (
        select(BranchInventory)
        .join(BranchInventory.product)
        .join(BranchInventory.branch)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(Product.status == "active", Branch.is_active.is_(True))
    )
    if branch_id:
        inv_stmt = inv_stmt.where(BranchInventory.branch_id == branch_id)
    if business_id is not None:
        inv_stmt = inv_stmt.where(
            Branch.business_id == business_id,
            Product.business_id == business_id,
        )
    inventories = list(db.scalars(inv_stmt).all())
    if not inventories:
        return PurchaseSuggestionsResponse(
            scope="all" if branch_id is None else branch_id,
            as_of_date=ref_date,
            latest_pos_sale_date=freshness.latest_pos_sale_date,
            data_lag_days=freshness.data_lag_days,
            is_stale_data=freshness.any_branch_stale,
            any_branch_stale=freshness.any_branch_stale,
            any_branch_missing_history=freshness.any_branch_missing_history,
            replenishment_paused=False,
            stale_data_warning=freshness.stale_data_warning if freshness.any_branch_stale else None,
            actionable_count=0,
            paused_stale_count=0,
            active_branch_count=freshness.active_branch_count,
            fresh_branch_count=freshness.fresh_branch_count,
            stale_branch_count=freshness.stale_branch_count,
            missing_history_branch_count=freshness.missing_history_branch_count,
            branch_freshness=freshness.branch_freshness,
            total=0,
            items=[],
        )

    # 1. Incoming on-order quantities per (branch_id, product_sku_lower)
    incoming_map: Dict[Tuple[str, str], int] = {}
    po_rows = db.scalars(
        select(PurchaseOrder)
        .options(joinedload(PurchaseOrder.items))
        .where(
            PurchaseOrder.status.in_(ACTIVE_INCOMING_PO_STATUSES),
            *([PurchaseOrder.branch_id == branch_id] if branch_id else []),
            *(
                [
                    PurchaseOrder.branch_id.in_(
                        select(Branch.id).where(Branch.business_id == business_id)
                    )
                ]
                if not branch_id and business_id is not None
                else []
            ),
        )
    ).unique().all()

    for po in po_rows:
        if po.items:
            for it in po.items:
                rem = max(0, it.ordered_quantity - it.received_quantity)
                if rem > 0:
                    key = (po.branch_id, it.sku.lower())
                    incoming_map[key] = incoming_map.get(key, 0) + rem
        else:
            key = (po.branch_id, po.sku.lower())
            incoming_map[key] = incoming_map.get(key, 0) + po.quantity

    # 2. Recent 30-day sales velocity per (branch_id, sku_lower)
    sales_map = _load_recent_30d_sales_map(
        db, ref_date=ref_date, branch_id=branch_id, business_id=business_id
    )

    # 3. Preferred active suppliers per product_id
    sp_stmt = (
        select(SupplierProduct)
        .join(SupplierProduct.supplier)
        .join(SupplierProduct.product)
        .options(joinedload(SupplierProduct.supplier))
        .where(Supplier.status == "active")
    )
    if business_id is not None:
        sp_stmt = sp_stmt.where(
            Supplier.business_id == business_id,
            Product.business_id == business_id,
        )
    sp_rows = db.scalars(sp_stmt).all()
    supplier_by_product: Dict[int, SupplierProduct] = {}
    for sp in sp_rows:
        existing = supplier_by_product.get(sp.product_id)
        if existing is None:
            supplier_by_product[sp.product_id] = sp
        elif sp.is_preferred and not existing.is_preferred:
            supplier_by_product[sp.product_id] = sp

    # 3b. In-transit inter-branch transfers & supplier lead-time stats
    in_transit_map = load_in_transit_transfer_map(
        db, branch_id=branch_id, business_id=business_id
    )
    supplier_lead_stats = load_supplier_lead_time_stats(db, business_id=business_id)
    intel_cfg = get_workspace_intelligence_settings(db, business_id)

    suggestions: List[PurchaseSuggestionOut] = []
    for inv in inventories:
        prod = inv.product
        br = inv.branch
        key = (br.id, prod.sku.lower())

        current_stock = inv.available_quantity
        incoming_stock = incoming_map.get(key, 0)
        in_transit_qty = in_transit_map.get(key, 0)
        sales_30d = sales_map.get(key, 0)
        daily_velocity = round(sales_30d / 30.0, 2)

        sp = supplier_by_product.get(prod.id)
        unit_cost = float(
            sp.unit_cost if (sp is not None and sp.unit_cost is not None) else prod.cost_price
        )

        has_sufficient_history = sales_30d >= 3
        demand_sigma_est = max(0.25, daily_velocity * 0.35) if has_sufficient_history else 0.0
        ss_info = compute_safety_stock_and_rop(
            expected_daily_demand=daily_velocity,
            demand_sigma=demand_sigma_est,
            minimum_stock_level=inv.minimum_stock_level,
            reorder_level=inv.reorder_level,
            has_sufficient_demand_history=has_sufficient_history,
            supplier_product=sp,
            supplier_lead_stats=supplier_lead_stats,
            settings_cfg=intel_cfg,
        )
        lead_time = int(ss_info["lead_time_days"])
        safety_stock = int(ss_info["safety_stock"])
        reorder_point = int(ss_info["reorder_point"])

        # Only trigger suggestions when current stock is at/below reorder point or configured reorder_level
        threshold = max(inv.minimum_stock_level, inv.reorder_level, reorder_point)
        if current_stock > threshold:
            continue

        horizon_days = lead_time + 14
        if has_sufficient_history:
            forecast_horizon_demand = round(daily_velocity * horizon_days, 1)
            target_stock = max(threshold, math.ceil(forecast_horizon_demand + safety_stock))
            basis_type = "demand_forecast"
            basis_label = "Sales velocity + safety stock + lead-time forecast"
            reason = (
                f"Stock ({current_stock}) <= reorder ({threshold}); "
                f"{horizon_days}d demand ({forecast_horizon_demand}) + safety stock ({safety_stock}) "
                f"- on hand ({current_stock}) - incoming POs ({incoming_stock}) - in-transit ({in_transit_qty})"
            )
        else:
            forecast_horizon_demand = round(daily_velocity * horizon_days, 1)
            target_stock = max(threshold * 2, inv.minimum_stock_level * 2, 20)
            basis_type = "reorder_level_fallback"
            basis_label = "Basic reorder-level recommendation (insufficient sales history)"
            reason = (
                f"Stock ({current_stock}) <= reorder ({threshold}); "
                f"using policy target ({target_stock}) minus POs ({incoming_stock}) & in-transit ({in_transit_qty}) due to low 30d sales ({sales_30d}u)"
            )

        effective_position = current_stock + incoming_stock + in_transit_qty
        if effective_position >= target_stock:
            # Already covered by existing stock + incoming POs + in-transit transfers
            continue

        bf = freshness.by_branch.get(br.id)
        branch_is_stale = bool(bf and bf.status == "stale")
        is_paused_demand = basis_type == "demand_forecast" and branch_is_stale

        raw_suggested_qty = target_stock - effective_position
        suggested_qty = 0 if is_paused_demand else raw_suggested_qty
        actionable = not is_paused_demand
        rec_status = "Paused (Stale POS)" if is_paused_demand else "Actionable"
        if is_paused_demand and bf is not None:
            reason = (
                f"Paused (Stale POS): POS sales data at {br.code} ({br.name}) is {bf.data_lag_days}d stale "
                f"(latest valid sale: {bf.latest_pos_sale_date}). Demand-based suggestion "
                f"(~{raw_suggested_qty} units at {daily_velocity}/day) is paused until POS sales sync."
            )
        severity = "Critical" if current_stock <= inv.minimum_stock_level else "Low"
        calc_breakdown = {
            "current_stock": current_stock,
            "forecasted_horizon_demand": forecast_horizon_demand,
            "horizon_days": horizon_days,
            "incoming_po_qty": incoming_stock,
            "in_transit_transfer_qty": in_transit_qty,
            "safety_stock": safety_stock,
            "safety_stock_method": ss_info["safety_stock_method"],
            "reorder_point": reorder_point,
            "lead_time_days": lead_time,
            "lead_time_source": ss_info["lead_time_source"],
            "effective_supply": effective_position,
            "target_stock": target_stock,
            "recommended_order_qty": suggested_qty,
        }

        suggestions.append(
            PurchaseSuggestionOut(
                branch_id=br.id,
                branch_code=br.code,
                branch_name=br.name,
                product_id=prod.id,
                sku=prod.sku,
                product_name=prod.name,
                category=prod.category,
                unit_of_measurement=prod.unit_of_measurement,
                current_stock=current_stock,
                incoming_stock=incoming_stock,
                in_transit_transfer_qty=in_transit_qty,
                minimum_stock_level=inv.minimum_stock_level,
                reorder_level=inv.reorder_level,
                safety_stock=safety_stock,
                safety_stock_method=str(ss_info["safety_stock_method"]),
                reorder_point=reorder_point,
                sales_30d_units=sales_30d,
                daily_velocity=daily_velocity,
                lead_time_days=lead_time,
                lead_time_source=str(ss_info["lead_time_source"]),
                suggested_order_qty=suggested_qty,
                calculation_breakdown=calc_breakdown,
                preferred_supplier_id=sp.supplier_id if sp else None,
                preferred_supplier_name=sp.supplier.name if sp else None,
                unit_cost=unit_cost if include_cost else None,
                estimated_purchase_cost=round(suggested_qty * unit_cost, 2) if include_cost else None,
                basis_type=basis_type,
                basis_label=basis_label,
                reason=reason,
                severity=severity,
                actionable=actionable,
                is_paused_stale_pos=is_paused_demand,
                recommendation_status=rec_status,
                branch_latest_pos_sale_date=bf.latest_pos_sale_date if bf else None,
                branch_data_lag_days=bf.data_lag_days if bf else None,
            )
        )

    suggestions.sort(
        key=lambda s: (
            0 if s.severity == "Critical" else 1,
            0 if s.is_paused_stale_pos else 1,
            -s.suggested_order_qty,
        )
    )
    actionable_count = sum(1 for s in suggestions if s.actionable)
    paused_stale_count = sum(1 for s in suggestions if s.is_paused_stale_pos)
    return PurchaseSuggestionsResponse(
        scope="all" if branch_id is None else branch_id,
        as_of_date=ref_date,
        latest_pos_sale_date=freshness.latest_pos_sale_date,
        data_lag_days=freshness.data_lag_days,
        is_stale_data=freshness.any_branch_stale,
        any_branch_stale=freshness.any_branch_stale,
        any_branch_missing_history=freshness.any_branch_missing_history,
        replenishment_paused=paused_stale_count > 0 or freshness.any_branch_stale,
        stale_data_warning=freshness.stale_data_warning if freshness.any_branch_stale else None,
        actionable_count=actionable_count,
        paused_stale_count=paused_stale_count,
        active_branch_count=freshness.active_branch_count,
        fresh_branch_count=freshness.fresh_branch_count,
        stale_branch_count=freshness.stale_branch_count,
        missing_history_branch_count=freshness.missing_history_branch_count,
        branch_freshness=freshness.branch_freshness,
        total=len(suggestions),
        items=suggestions,
    )
