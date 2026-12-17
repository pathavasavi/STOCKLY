from decimal import Decimal
import math
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_business_scope, require_permission, user_has_all_branch_access
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import (
    Branch,
    Product,
    PurchaseOrder,
    Supplier,
    SupplierProduct,
    User,
)
from app.schemas.purchasing import (
    SupplierCreateRequest,
    SupplierDetailOut,
    SupplierListResponse,
    SupplierOut,
    SupplierProductLinkIn,
    SupplierProductOut,
    SupplierPurchaseHistoryItemOut,
    SupplierUpdateRequest,
)

router = APIRouter(prefix="/api/suppliers", tags=["Suppliers"])


def _get_scoped_supplier(db: Session, supplier_id: int, biz_id: int) -> Supplier:
    sup = db.scalar(
        select(Supplier)
        .options(
            joinedload(Supplier.supplier_products).joinedload(SupplierProduct.product)
        )
        .where(Supplier.id == supplier_id)
    )
    if sup is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    if sup.business_id != biz_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: supplier belongs to another business workspace",
        )
    return sup


def _sync_supplier_products(
    db: Session,
    supplier_id: int,
    links: List[SupplierProductLinkIn],
    *,
    business_id: int,
) -> None:
    existing = db.scalars(
        select(SupplierProduct).where(SupplierProduct.supplier_id == supplier_id)
    ).all()
    for row in existing:
        db.delete(row)
    db.flush()

    seen_pids: set[int] = set()
    for link in links:
        if link.product_id in seen_pids:
            continue
        seen_pids.add(link.product_id)
        prod = db.get(Product, link.product_id)
        if prod is None:
            raise HTTPException(
                status_code=404,
                detail=f"Linked product ID {link.product_id} not found",
            )
        if prod.business_id != business_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: cannot link a product from another business workspace",
            )
        db.add(
            SupplierProduct(
                supplier_id=supplier_id,
                product_id=prod.id,
                unit_cost=(
                    Decimal(str(round(link.unit_cost, 2)))
                    if link.unit_cost is not None
                    else None
                ),
                lead_time_days=link.lead_time_days,
                is_preferred=link.is_preferred,
            )
        )


def _compute_supplier_stats(
    db: Session,
    supplier_ids: List[int],
    branch_id: Optional[str],
    business_id: Optional[int] = None,
) -> dict[int, tuple[int, float]]:
    if not supplier_ids:
        return {}
    stmt = (
        select(
            PurchaseOrder.supplier_id,
            func.count(PurchaseOrder.id).label("po_count"),
            func.coalesce(
                func.sum(
                    case(
                        (PurchaseOrder.status != "Cancelled", PurchaseOrder.total_amount),
                        else_=0,
                    )
                ),
                0,
            ).label("total_amt"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            PurchaseOrder.status != "Cancelled",
                            PurchaseOrder.total_cost,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("legacy_amt"),
        )
        .where(PurchaseOrder.supplier_id.in_(supplier_ids))
        .group_by(PurchaseOrder.supplier_id)
    )
    if branch_id:
        stmt = stmt.where(PurchaseOrder.branch_id == branch_id)
    elif business_id is not None:
        stmt = stmt.where(
            PurchaseOrder.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )

    stats: dict[int, tuple[int, float]] = {}
    for row in db.execute(stmt).all():
        amt = float(row.total_amt or 0.0)
        if amt == 0.0 and float(row.legacy_amt or 0.0) > 0:
            amt = float(row.legacy_amt or 0.0)
        stats[row.supplier_id] = (int(row.po_count or 0), round(amt, 2))
    return stats


def _serialize_supplier(
    sup: Supplier,
    *,
    po_count: int = 0,
    total_purchases_amount: Optional[float] = 0.0,
    include_cost: bool = True,
) -> SupplierOut:
    return SupplierOut(
        id=sup.id,
        code=sup.code,
        name=sup.name,
        contact_person=sup.contact_person,
        phone=sup.phone,
        email=sup.email,
        address=sup.address,
        default_lead_time_days=sup.default_lead_time_days,
        status=sup.status,
        products_count=len(sup.supplier_products or []),
        po_count=po_count,
        total_purchases_amount=total_purchases_amount if include_cost else None,
        created_at=sup.created_at,
        updated_at=sup.updated_at,
    )


@router.get("", response_model=SupplierListResponse)
def list_suppliers(
    search: Optional[str] = Query(default=None),
    status_filter: str = Query(
        default="all", alias="status", pattern=r"^(all|active|inactive)$"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission("suppliers:read")),
    db: Session = Depends(get_db),
) -> SupplierListResponse:
    biz_id = require_business_scope(current_user)
    stmt = (
        select(Supplier)
        .options(joinedload(Supplier.supplier_products))
        .where(Supplier.business_id == biz_id)
    )
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.name.ilike(q),
                Supplier.code.ilike(q),
                Supplier.contact_person.ilike(q),
                Supplier.email.ilike(q),
            )
        )
    if status_filter != "all":
        stmt = stmt.where(Supplier.status == status_filter)

    all_matching = list(
        db.scalars(stmt.order_by(Supplier.name.asc())).unique().all()
    )
    total = len(all_matching)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_rows = all_matching[offset : offset + page_size]

    branch_scope = (
        None if user_has_all_branch_access(current_user) else current_user.branch_id
    )
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    stats = _compute_supplier_stats(
        db,
        [s.id for s in page_rows],
        branch_scope,
        business_id=current_user.business_id,
    )

    items = [
        _serialize_supplier(
            sup,
            po_count=stats.get(sup.id, (0, 0.0))[0],
            total_purchases_amount=stats.get(sup.id, (0, 0.0))[1],
            include_cost=include_cost,
        )
        for sup in page_rows
    ]
    return SupplierListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{supplier_id}", response_model=SupplierDetailOut)
def get_supplier_detail(
    supplier_id: int,
    current_user: User = Depends(require_permission("suppliers:read")),
    db: Session = Depends(get_db),
) -> SupplierDetailOut:
    biz_id = require_business_scope(current_user)
    sup = _get_scoped_supplier(db, supplier_id, biz_id)

    branch_scope = (
        None if user_has_all_branch_access(current_user) else current_user.branch_id
    )
    include_cost = has_permission(Role(current_user.role), "products:view_cost")
    po_stmt = (
        select(PurchaseOrder)
        .where(PurchaseOrder.supplier_id == sup.id)
        .order_by(desc(PurchaseOrder.created_at))
    )
    if branch_scope:
        po_stmt = po_stmt.where(PurchaseOrder.branch_id == branch_scope)
    elif current_user.business_id is not None:
        po_stmt = po_stmt.where(
            PurchaseOrder.branch_id.in_(
                select(Branch.id).where(Branch.business_id == current_user.business_id)
            )
        )
    orders = list(db.scalars(po_stmt).all())

    total_purchases = sum(
        float(o.total_amount) if float(o.total_amount or 0) > 0 else float(o.total_cost)
        for o in orders
        if o.status != "Cancelled"
    )

    supplied = [
        SupplierProductOut(
            id=sp.id,
            product_id=sp.product_id,
            sku=sp.product.sku,
            product_name=sp.product.name,
            category=sp.product.category,
            unit_cost=(
                (float(sp.unit_cost) if sp.unit_cost is not None else float(sp.product.cost_price))
                if include_cost
                else None
            ),
            lead_time_days=sp.lead_time_days or sup.default_lead_time_days,
            is_preferred=sp.is_preferred,
        )
        for sp in sup.supplier_products
        if sp.product.business_id == biz_id
    ]

    history = [
        SupplierPurchaseHistoryItemOut(
            id=o.id,
            po_number=o.po_number,
            branch_id=o.branch_id,
            branch_name=o.branch_name,
            order_date=o.order_date,
            expected_delivery_date=o.expected_delivery_date,
            status=o.status,
            total_amount=(
                (float(o.total_amount) if float(o.total_amount or 0) > 0 else float(o.total_cost))
                if include_cost
                else None
            ),
        )
        for o in orders
    ]

    base = _serialize_supplier(
        sup,
        po_count=len(orders),
        total_purchases_amount=round(total_purchases, 2),
        include_cost=include_cost,
    )
    return SupplierDetailOut(
        **base.model_dump(),
        supplied_products=supplied,
        purchase_history=history,
    )


@router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreateRequest,
    user: User = Depends(require_permission("suppliers:manage")),
    db: Session = Depends(get_db),
) -> SupplierOut:
    biz_id = require_business_scope(user)
    code_norm = payload.code.strip().upper()
    dup = db.scalar(
        select(Supplier).where(
            Supplier.business_id == biz_id,
            func.lower(Supplier.code) == code_norm.lower(),
        )
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A supplier with code '{code_norm}' already exists",
        )

    sup = Supplier(
        business_id=biz_id,
        code=code_norm,
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip(),
        phone=payload.phone.strip(),
        email=payload.email.strip().lower(),
        address=payload.address.strip(),
        default_lead_time_days=payload.default_lead_time_days,
        status=payload.status,
    )
    db.add(sup)
    db.flush()

    if payload.products:
        _sync_supplier_products(db, sup.id, payload.products, business_id=biz_id)

    db.commit()
    loaded = db.scalar(
        select(Supplier)
        .options(joinedload(Supplier.supplier_products))
        .where(Supplier.id == sup.id)
    )
    return _serialize_supplier(loaded)  # type: ignore[arg-type]


@router.patch("/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdateRequest,
    user: User = Depends(require_permission("suppliers:manage")),
    db: Session = Depends(get_db),
) -> SupplierOut:
    biz_id = require_business_scope(user)
    sup = _get_scoped_supplier(db, supplier_id, biz_id)

    if payload.code is not None:
        code_norm = payload.code.strip().upper()
        dup = db.scalar(
            select(Supplier).where(
                Supplier.business_id == biz_id,
                func.lower(Supplier.code) == code_norm.lower(),
                Supplier.id != supplier_id,
            )
        )
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A supplier with code '{code_norm}' already exists",
            )
        sup.code = code_norm

    if payload.name is not None:
        sup.name = payload.name.strip()
    if payload.contact_person is not None:
        sup.contact_person = payload.contact_person.strip()
    if payload.phone is not None:
        sup.phone = payload.phone.strip()
    if payload.email is not None:
        sup.email = payload.email.strip().lower()
    if payload.address is not None:
        sup.address = payload.address.strip()
    if payload.default_lead_time_days is not None:
        sup.default_lead_time_days = payload.default_lead_time_days
    if payload.status is not None:
        sup.status = payload.status
    if payload.products is not None:
        _sync_supplier_products(db, sup.id, payload.products, business_id=biz_id)

    db.commit()
    loaded = db.scalar(
        select(Supplier)
        .options(joinedload(Supplier.supplier_products))
        .where(Supplier.id == sup.id)
    )
    return _serialize_supplier(loaded)  # type: ignore[arg-type]


@router.post("/{supplier_id}/deactivate", response_model=SupplierOut)
def deactivate_supplier(
    supplier_id: int,
    user: User = Depends(require_permission("suppliers:manage")),
    db: Session = Depends(get_db),
) -> SupplierOut:
    biz_id = require_business_scope(user)
    sup = _get_scoped_supplier(db, supplier_id, biz_id)
    sup.status = "inactive"
    db.commit()
    loaded = db.scalar(
        select(Supplier)
        .options(joinedload(Supplier.supplier_products))
        .where(Supplier.id == sup.id)
    )
    return _serialize_supplier(loaded)  # type: ignore[arg-type]


@router.post("/{supplier_id}/activate", response_model=SupplierOut)
def activate_supplier(
    supplier_id: int,
    user: User = Depends(require_permission("suppliers:manage")),
    db: Session = Depends(get_db),
) -> SupplierOut:
    biz_id = require_business_scope(user)
    sup = _get_scoped_supplier(db, supplier_id, biz_id)
    sup.status = "active"
    db.commit()
    loaded = db.scalar(
        select(Supplier)
        .options(joinedload(Supplier.supplier_products))
        .where(Supplier.id == sup.id)
    )
    return _serialize_supplier(loaded)  # type: ignore[arg-type]
