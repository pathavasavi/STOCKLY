from datetime import datetime, timezone
import hashlib
import json
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    require_any_permission,
    require_permission,
    resolve_branch_scope,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import (
    Branch,
    MovementType,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    User,
)
from app.services.analytics import (
    query_live_inventory_kpis,
    query_period_metrics,
    resolve_date_window,
)
from app.services.inventory import apply_stock_movement
from app.services.notifications import emit_pos_billing_notification
from app.schemas import (
    PosBillCreateRequest,
    PosBillItemOut,
    PosBillOut,
)

router = APIRouter(prefix="/api", tags=["Retail Operations"])


@router.get("/dashboard/summary")
def get_dashboard_summary(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(default="30d", pattern=r"^(7d|30d|90d|ytd|this_week|this_month)$"),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> dict:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(date_range=date_range)
    metrics, profit_basis, _, _ = query_period_metrics(
        db,
        start_dt=window.start_dt,
        end_dt=window.end_dt,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
    )
    inv_kpis = query_live_inventory_kpis(
        db,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
    )
    if scoped_branch_id:
        branches_count = 1
    else:
        b_stmt = select(Branch.id)
        if current_user.business_id is not None:
            b_stmt = b_stmt.where(Branch.business_id == current_user.business_id)
        branches_count = len(list(db.scalars(b_stmt).all()))

    can_view_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    return {
        "scope": "all" if scoped_branch_id is None else scoped_branch_id,
        "date_range": date_range,
        "total_sales": metrics.net_sales,
        "gross_profit": metrics.gross_profit if can_view_profit else None,
        "gross_margin_pct": metrics.gross_margin_pct if can_view_profit else None,
        "total_orders": metrics.total_orders,
        "average_bill_value": metrics.average_bill_value,
        "profit_basis": profit_basis if can_view_profit else "redacted",
        "inventory_value": inv_kpis.inventory_value if can_view_profit else None,
        "active_skus": inv_kpis.active_skus,
        "branch_count": branches_count,
    }


@router.get("/analytics/sales")
def get_sales_analytics(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(default="30d", pattern=r"^(7d|30d|90d|ytd|this_week|this_month)$"),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> dict:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    return {
        "scope": "all" if scoped_branch_id is None else scoped_branch_id,
        "date_range": date_range,
        "can_view_company_profit": Role(current_user.role) == Role.OWNER_ADMIN,
    }


@router.get("/inventory/overview")
def get_inventory_overview(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
) -> dict:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    b_stmt = select(Branch)
    if current_user.business_id is not None:
        b_stmt = b_stmt.where(Branch.business_id == current_user.business_id)
    branches = list(db.scalars(b_stmt).all())
    target = (
        [b for b in branches if b.id == scoped_branch_id]
        if scoped_branch_id
        else branches
    )
    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")
    return {
        "scope": "all" if scoped_branch_id is None else scoped_branch_id,
        "inventory_value": sum(b.inventory_value for b in target) if include_cost else None,
        "active_skus": sum(b.sku_count for b in target),
    }


def _serialize_pos_bill(bill: PosBill, current_user: User) -> PosBillOut:
    hide_cost = not has_permission(Role(current_user.role), "products:view_cost")
    return PosBillOut(
        id=bill.id,
        bill_number=bill.bill_number,
        branch_id=bill.branch_id,
        cashier_user_id=bill.cashier_user_id,
        cashier_name=bill.cashier_name,
        customer_name=bill.customer_name,
        customer_phone=bill.customer_phone,
        payment_method=bill.payment_method,
        subtotal=float(bill.subtotal),
        discount_amount=float(bill.discount_amount),
        tax_amount=float(bill.tax_amount),
        total_amount=float(bill.total_amount),
        status=bill.status,
        idempotency_key=bill.idempotency_key,
        created_at=bill.created_at,
        items=[
            PosBillItemOut(
                id=it.id,
                product_id=it.product_id,
                sku=it.sku,
                product_name=it.product_name,
                category=it.category,
                quantity=it.quantity,
                unit_price=float(it.unit_price),
                cost_price_at_sale=None
                if hide_cost
                else (
                    float(it.cost_price_at_sale)
                    if it.cost_price_at_sale is not None
                    else None
                ),
                discount_amount=float(it.discount_amount),
                tax_amount=float(it.tax_amount),
                net_sales_amount=(
                    float(it.net_sales_amount)
                    if it.net_sales_amount is not None
                    else None
                ),
                line_total=float(it.line_total),
            )
            for it in bill.items
        ],
    )


@router.get("/pos/bills", response_model=List[PosBillOut])
def list_pos_bills(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("pos:view_bills")),
    db: Session = Depends(get_db),
) -> List[PosBillOut]:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    stmt = (
        select(PosBill)
        .options(joinedload(PosBill.items))
        .order_by(desc(PosBill.created_at))
    )
    if scoped_branch_id:
        stmt = stmt.where(PosBill.branch_id == scoped_branch_id)
    elif current_user.business_id is not None:
        stmt = stmt.where(
            PosBill.branch_id.in_(
                select(Branch.id).where(Branch.business_id == current_user.business_id)
            )
        )
    bills = list(db.scalars(stmt).unique().all())
    return [_serialize_pos_bill(b, current_user) for b in bills]


def _resolve_pos_idempotency_key(
    payload_key: Optional[str],
    header_key: Optional[str],
) -> str:
    b_key = payload_key.strip() if payload_key else ""
    h_key = header_key.strip() if header_key else ""
    if b_key and h_key and b_key != h_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting idempotency keys provided in header and request body",
        )
    effective = b_key or h_key
    if not effective or len(effective) < 8 or len(effective) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A valid idempotency_key (8-128 characters) is required for POS checkout",
        )
    return effective


def _compute_pos_request_hash(
    *,
    business_id: Optional[int],
    branch_id: str,
    cashier_user_id: int,
    payload: PosBillCreateRequest,
) -> str:
    canonical = {
        "business_id": business_id,
        "branch_id": branch_id,
        "cashier_user_id": cashier_user_id,
        "customer_name": (payload.customer_name or "Walk-in Customer").strip(),
        "customer_phone": payload.customer_phone.strip() if payload.customer_phone else None,
        "payment_method": payload.payment_method,
        "discount_amount": round(float(payload.discount_amount or 0.0), 2),
        "items": [
            {
                **({"product_id": int(it.product_id)} if it.product_id is not None else {}),
                "sku": it.sku.strip().upper(),
                "product_name": it.product_name.strip(),
                "quantity": int(it.quantity),
                "unit_price": round(float(it.unit_price), 4) if it.unit_price is not None else None,
                "discount_amount": round(float(it.discount_amount or 0.0), 2),
            }
            for it in payload.items
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _find_existing_idempotent_bill(
    db: Session,
    *,
    business_id: Optional[int],
    idempotency_key: str,
) -> Optional[PosBill]:
    stmt = (
        select(PosBill)
        .options(joinedload(PosBill.items))
        .where(PosBill.idempotency_key == idempotency_key)
    )
    if business_id is not None:
        stmt = stmt.where(PosBill.business_id == business_id)
    else:
        stmt = stmt.where(PosBill.business_id.is_(None))
    return db.scalar(stmt)


@router.post(
    "/pos/bills",
    response_model=PosBillOut,
    status_code=status.HTTP_201_CREATED,
)
def create_pos_bill(
    payload: PosBillCreateRequest,
    idempotency_key_header: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission("pos:create_bill")),
    db: Session = Depends(get_db),
) -> PosBillOut:
    effective_key = _resolve_pos_idempotency_key(payload.idempotency_key, idempotency_key_header)
    scoped_branch_id = resolve_branch_scope(payload.branch_id, current_user, db)
    if scoped_branch_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please specify a branch_id when creating a POS bill",
        )

    branch = db.get(Branch, scoped_branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")

    biz_id = branch.business_id if branch.business_id is not None else current_user.business_id
    req_hash = _compute_pos_request_hash(
        business_id=biz_id,
        branch_id=branch.id,
        cashier_user_id=current_user.id,
        payload=payload,
    )

    # Fast-path idempotent replay / conflict detection
    existing = _find_existing_idempotent_bill(
        db, business_id=biz_id, idempotency_key=effective_key
    )
    if existing is not None:
        if existing.request_hash != req_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key has already been used for a different POS checkout request",
            )
        return _serialize_pos_bill(existing, current_user)

    # Resolve authoritative catalog products and selling prices server-side before creating any bill
    resolved_lines: list[dict] = []
    for item in payload.items:
        sku_clean = item.sku.strip().upper()
        product = None
        if item.product_id is not None:
            product = db.get(Product, item.product_id)
            if product is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown product ID {item.product_id} for SKU '{sku_clean}'",
                )
            if branch.business_id is not None and product.business_id != branch.business_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied: product belongs to another business workspace",
                )
            if product.sku.strip().upper() != sku_clean:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Product ID {item.product_id} does not match SKU '{sku_clean}'",
                )
        else:
            prod_stmt = select(Product).where(func.lower(Product.sku) == sku_clean.lower())
            if branch.business_id is not None:
                prod_stmt = prod_stmt.where(Product.business_id == branch.business_id)
            product = db.scalar(prod_stmt)
            if product is None:
                if branch.business_id is not None:
                    other_prod = db.scalar(
                        select(Product.id)
                        .where(func.lower(Product.sku) == sku_clean.lower())
                        .limit(1)
                    )
                    if other_prod is not None:
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Access denied: SKU '{sku_clean}' belongs to another business workspace",
                        )
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Unknown product SKU '{sku_clean}'",
                )

        if product.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Product '{product.sku}' is inactive and cannot be sold",
            )

        authoritative_unit_price = round(float(product.selling_price), 2)
        line_total = round(item.quantity * authoritative_unit_price, 2)
        if item.discount_amount > line_total:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Discount for {product.sku} cannot exceed line total",
            )
        resolved_lines.append(
            {
                "item": item,
                "product": product,
                "sku": product.sku,
                "unit_price": authoritative_unit_price,
                "line_total": line_total,
            }
        )

    subtotal = round(sum(line["line_total"] for line in resolved_lines), 2)
    item_discount_sum = round(sum(float(line["item"].discount_amount) for line in resolved_lines), 2)
    bill_discount = round(payload.discount_amount or item_discount_sum, 2)
    if bill_discount > subtotal:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Discount cannot exceed bill subtotal",
        )

    bill_number = f"INV-{branch.code}-{uuid4().hex[:6].upper()}"
    bill = PosBill(
        bill_number=bill_number,
        business_id=biz_id,
        branch_id=branch.id,
        cashier_user_id=current_user.id,
        cashier_name=current_user.full_name,
        customer_name=payload.customer_name.strip() or "Walk-in Customer",
        customer_phone=payload.customer_phone.strip() if payload.customer_phone else None,
        payment_method=payload.payment_method,
        subtotal=subtotal,
        discount_amount=bill_discount,
        tax_amount=0.0,
        total_amount=0.0,
        status="Paid",
        idempotency_key=effective_key,
        request_hash=req_hash,
    )

    try:
        # Insert & flush PosBill first so concurrent duplicate requests with the same
        # (business_id, idempotency_key) block at the DB unique-index gate before stock deduction.
        db.add(bill)
        db.flush()

        total_tax = 0.0
        low_stock_skus: List[str] = []
        for line in resolved_lines:
            item = line["item"]
            product = line["product"]
            authoritative_unit_price = line["unit_price"]
            line_total = line["line_total"]

            # Proportional share of bill-level discount if item-level discount not supplied
            if item_discount_sum == 0 and bill_discount > 0 and subtotal > 0:
                item_discount = round(bill_discount * (line_total / subtotal), 2)
            else:
                item_discount = round(float(item.discount_amount), 2)

            net_sales = round(max(0.0, line_total - item_discount), 2)
            item_tax_rate = float(product.tax_percentage) / 100.0
            item_tax = round(net_sales * item_tax_rate, 2)
            total_tax += item_tax

            bill.items.append(
                PosBillItem(
                    product_id=product.id,
                    sku=product.sku,
                    product_name=product.name,
                    category=product.category,
                    quantity=item.quantity,
                    unit_price=authoritative_unit_price,
                    cost_price_at_sale=float(product.cost_price),
                    discount_amount=item_discount,
                    tax_amount=item_tax,
                    net_sales_amount=net_sales,
                    line_total=line_total,
                )
            )
            inv_after, _ = apply_stock_movement(
                db,
                branch_id=branch.id,
                product_id=product.id,
                quantity_change=-item.quantity,
                movement_type=MovementType.SALE,
                user_id=current_user.id,
                reason=f"POS billing sale ({bill_number})",
                reference_id=bill_number,
            )
            if inv_after.available_quantity <= max(
                inv_after.minimum_stock_level, inv_after.reorder_level
            ):
                low_stock_skus.append(product.sku)

        net_bill_subtotal = round(subtotal - bill_discount, 2)
        bill.tax_amount = round(total_tax, 2)
        bill.total_amount = round(net_bill_subtotal + bill.tax_amount, 2)

        emit_pos_billing_notification(
            db,
            bill=bill,
            event_type="bill_completed",
            low_stock_skus=low_stock_skus,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        winner = _find_existing_idempotent_bill(
            db, business_id=biz_id, idempotency_key=effective_key
        )
        if winner is not None:
            if winner.request_hash != req_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency key has already been used for a different POS checkout request",
                )
            return _serialize_pos_bill(winner, current_user)
        raise
    except Exception:
        db.rollback()
        raise

    created = db.scalar(
        select(PosBill).options(joinedload(PosBill.items)).where(PosBill.id == bill.id)
    )
    return _serialize_pos_bill(created, current_user)  # type: ignore[arg-type]


@router.post("/pos/bills/{bill_id}/cancel", response_model=PosBillOut)
def cancel_pos_bill(
    bill_id: int,
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> PosBill:
    bill = db.scalar(
        select(PosBill).options(joinedload(PosBill.items)).where(PosBill.id == bill_id)
    )
    if bill is None:
        raise HTTPException(status_code=404, detail="Bill not found")

    resolve_branch_scope(bill.branch_id, current_user, db)

    if bill.status in ("Cancelled", "Voided"):
        raise HTTPException(status_code=400, detail="Bill is already cancelled or voided")

    bill_branch = db.get(Branch, bill.branch_id)
    bill_biz_id = bill_branch.business_id if bill_branch is not None else current_user.business_id

    for item in bill.items:
        product = None
        if item.product_id is not None:
            cand = db.get(Product, item.product_id)
            if cand is not None and (bill_biz_id is None or cand.business_id == bill_biz_id):
                product = cand
        if product is None:
            p_stmt = select(Product).where(func.lower(Product.sku) == item.sku.lower())
            if bill_biz_id is not None:
                p_stmt = p_stmt.where(Product.business_id == bill_biz_id)
            product = db.scalar(p_stmt)
        if product is not None:
            apply_stock_movement(
                db,
                branch_id=bill.branch_id,
                product_id=product.id,
                quantity_change=item.quantity,
                movement_type=MovementType.RETURN,
                user_id=current_user.id,
                reason=f"Cancelled POS bill {bill.bill_number}",
                reference_id=bill.bill_number,
            )

    bill.status = "Cancelled"
    emit_pos_billing_notification(db, bill=bill, event_type="bill_cancelled")
    db.commit()
    db.refresh(bill)
    return _serialize_pos_bill(bill, current_user)


@router.get("/reports/access")
def get_reports_access(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission(
            "reports:view_all",
            "reports:view_branch",
            "reports:view_inventory",
        )
    ),
    db: Session = Depends(get_db),
) -> dict:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    role = Role(current_user.role)
    allowed_reports = ["inventory"]
    if role in (Role.OWNER_ADMIN, Role.BRANCH_MANAGER):
        allowed_reports.extend(["sales", "branches"])
    return {
        "scope": "all" if scoped_branch_id is None else scoped_branch_id,
        "allowed_reports": allowed_reports,
    }
