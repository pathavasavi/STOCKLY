import math
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    require_business_scope,
    require_permission,
    resolve_branch_scope,
    user_has_all_branch_access,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import Branch, BranchInventory, MovementType, Product, User
from app.schemas import (
    ProductBranchStockOut,
    ProductCreateRequest,
    ProductDetailOut,
    ProductListResponse,
    ProductOut,
    ProductUpdateRequest,
)
from app.services.inventory import apply_stock_movement, compute_stock_state

router = APIRouter(prefix="/api/products", tags=["Products"])


def _serialize_product(
    product: Product,
    *,
    include_cost: bool,
    total_stock: Optional[int] = None,
    branch_stock: Optional[int] = None,
) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        sku=product.sku,
        barcode=product.barcode,
        category=product.category,
        brand=product.brand,
        unit_of_measurement=product.unit_of_measurement,
        cost_price=float(product.cost_price) if include_cost else None,
        selling_price=float(product.selling_price),
        tax_percentage=float(product.tax_percentage),
        status=product.status,
        total_stock=total_stock,
        branch_stock=branch_stock,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


def _get_scoped_product(db: Session, product_id: int, biz_id: int) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.business_id != biz_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: product does not belong to your business workspace",
        )
    return product


@router.get("", response_model=ProductListResponse)
def list_products(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    status_filter: str = Query(default="all", alias="status", pattern=r"^(all|active|inactive)$"),
    branch_id: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission("products:read")),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    biz_id = require_business_scope(current_user)
    role = Role(current_user.role)
    include_cost = has_permission(role, "products:view_cost")

    scoped_branch_id = None
    if branch_id is not None or not user_has_all_branch_access(current_user):
        scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)

    stmt = select(Product).where(Product.business_id == biz_id)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(q),
                Product.sku.ilike(q),
                Product.barcode.ilike(q),
                Product.brand.ilike(q),
            )
        )
    if category and category != "All":
        stmt = stmt.where(Product.category == category)
    if status_filter != "all":
        stmt = stmt.where(Product.status == status_filter)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    total_pages = max(1, math.ceil(total / page_size))

    products = list(
        db.scalars(
            stmt.order_by(Product.name.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )

    product_ids = [p.id for p in products]
    stock_totals: Dict[int, int] = {}
    branch_stocks: Dict[int, int] = {}

    if product_ids:
        if scoped_branch_id is not None:
            rows = db.execute(
                select(BranchInventory.product_id, BranchInventory.available_quantity).where(
                    BranchInventory.product_id.in_(product_ids),
                    BranchInventory.branch_id == scoped_branch_id,
                )
            ).all()
            for pid, qty in rows:
                branch_stocks[pid] = qty
                stock_totals[pid] = qty
        else:
            tot_stmt = (
                select(
                    BranchInventory.product_id,
                    func.coalesce(func.sum(BranchInventory.available_quantity), 0),
                )
                .join(Branch, Branch.id == BranchInventory.branch_id)
                .where(BranchInventory.product_id.in_(product_ids))
                .group_by(BranchInventory.product_id)
            )
            if current_user.business_id is not None:
                tot_stmt = tot_stmt.where(Branch.business_id == current_user.business_id)
            rows = db.execute(tot_stmt).all()
            for pid, total_qty in rows:
                stock_totals[pid] = int(total_qty)

    categories = list(
        db.scalars(
            select(Product.category)
            .where(Product.business_id == biz_id)
            .distinct()
            .order_by(Product.category.asc())
        ).all()
    )

    items = [
        _serialize_product(
            p,
            include_cost=include_cost,
            total_stock=stock_totals.get(p.id, 0),
            branch_stock=branch_stocks.get(p.id, 0) if scoped_branch_id else None,
        )
        for p in products
    ]

    return ProductListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        categories=categories,
    )


@router.get("/lookup/barcode/{code}", response_model=ProductOut)
def lookup_product_by_barcode(
    code: str,
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("products:read")),
    db: Session = Depends(get_db),
) -> ProductOut:
    biz_id = require_business_scope(current_user)
    cleaned = code.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Barcode or SKU is required")

    product = db.scalar(
        select(Product).where(
            Product.business_id == biz_id,
            or_(
                func.lower(Product.barcode) == cleaned.lower(),
                func.lower(Product.sku) == cleaned.lower(),
            ),
        )
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No product found for barcode or SKU '{cleaned}'",
        )

    role = Role(current_user.role)
    include_cost = has_permission(role, "products:view_cost")

    scoped_branch_id = None
    if branch_id is not None or not user_has_all_branch_access(current_user):
        scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)

    branch_stock = None
    total_stock = 0
    if scoped_branch_id:
        inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.product_id == product.id,
                BranchInventory.branch_id == scoped_branch_id,
            )
        )
        branch_stock = inv.available_quantity if inv else 0
        total_stock = branch_stock
    else:
        sum_stmt = (
            select(func.coalesce(func.sum(BranchInventory.available_quantity), 0))
            .join(Branch, Branch.id == BranchInventory.branch_id)
            .where(BranchInventory.product_id == product.id)
        )
        if current_user.business_id is not None:
            sum_stmt = sum_stmt.where(Branch.business_id == current_user.business_id)
        total_stock = int(db.scalar(sum_stmt) or 0)

    return _serialize_product(
        product,
        include_cost=include_cost,
        total_stock=total_stock,
        branch_stock=branch_stock,
    )


@router.get("/{product_id}", response_model=ProductDetailOut)
def get_product_detail(
    product_id: int,
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("products:read")),
    db: Session = Depends(get_db),
) -> ProductDetailOut:
    biz_id = require_business_scope(current_user)
    product = _get_scoped_product(db, product_id, biz_id)

    role = Role(current_user.role)
    include_cost = has_permission(role, "products:view_cost")

    scoped_branch_id = None
    if branch_id is not None or not user_has_all_branch_access(current_user):
        scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)

    inv_stmt = (
        select(BranchInventory)
        .join(Branch, Branch.id == BranchInventory.branch_id)
        .options(joinedload(BranchInventory.branch))
        .where(BranchInventory.product_id == product.id)
    )
    if scoped_branch_id:
        inv_stmt = inv_stmt.where(BranchInventory.branch_id == scoped_branch_id)
    elif current_user.business_id is not None:
        inv_stmt = inv_stmt.where(Branch.business_id == current_user.business_id)
    inventories = list(db.scalars(inv_stmt).all())

    branch_stocks: List[ProductBranchStockOut] = []
    total_stock = 0
    for inv in sorted(inventories, key=lambda i: i.branch.code):
        total_stock += inv.available_quantity
        stock_value = (
            round(inv.available_quantity * float(product.cost_price), 2)
            if include_cost
            else None
        )
        branch_stocks.append(
            ProductBranchStockOut(
                branch_id=inv.branch_id,
                branch_code=inv.branch.code,
                branch_name=inv.branch.name,
                available_quantity=inv.available_quantity,
                minimum_stock_level=inv.minimum_stock_level,
                reorder_level=inv.reorder_level,
                stock_state=compute_stock_state(
                    inv.available_quantity, inv.minimum_stock_level, inv.reorder_level
                ),
                stock_value=stock_value,
                last_updated_at=inv.last_updated_at,
            )
        )

    return ProductDetailOut(
        id=product.id,
        name=product.name,
        sku=product.sku,
        barcode=product.barcode,
        category=product.category,
        brand=product.brand,
        unit_of_measurement=product.unit_of_measurement,
        cost_price=float(product.cost_price) if include_cost else None,
        selling_price=float(product.selling_price),
        tax_percentage=float(product.tax_percentage),
        status=product.status,
        total_stock=total_stock,
        branch_stock=total_stock if scoped_branch_id else None,
        created_at=product.created_at,
        updated_at=product.updated_at,
        branch_stocks=branch_stocks,
    )


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateRequest,
    current_user: User = Depends(require_permission("products:manage")),
    db: Session = Depends(get_db),
) -> ProductOut:
    biz_id = require_business_scope(current_user)
    sku_norm = payload.sku.strip().upper()
    barcode_norm = payload.barcode.strip()

    duplicate_sku = db.scalar(
        select(Product).where(
            Product.business_id == biz_id,
            func.lower(Product.sku) == sku_norm.lower(),
        )
    )
    if duplicate_sku is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A product with SKU '{sku_norm}' already exists",
        )

    duplicate_barcode = db.scalar(
        select(Product).where(
            Product.business_id == biz_id,
            func.lower(Product.barcode) == barcode_norm.lower(),
        )
    )
    if duplicate_barcode is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A product with barcode '{barcode_norm}' already exists",
        )

    product = Product(
        business_id=biz_id,
        name=payload.name.strip(),
        sku=sku_norm,
        barcode=barcode_norm,
        category=payload.category.strip(),
        brand=payload.brand.strip(),
        unit_of_measurement=payload.unit_of_measurement.strip(),
        cost_price=Decimal(str(round(payload.cost_price, 2))),
        selling_price=Decimal(str(round(payload.selling_price, 2))),
        tax_percentage=Decimal(str(round(payload.tax_percentage, 2))),
        status=payload.status,
    )
    db.add(product)
    db.flush()

    total_stock = 0
    if payload.initial_stock:
        for branch_id, qty in payload.initial_stock.items():
            scoped = resolve_branch_scope(branch_id, current_user, db)
            if not scoped:
                continue
            if qty > 0:
                apply_stock_movement(
                    db,
                    branch_id=scoped,
                    product_id=product.id,
                    quantity_change=qty,
                    movement_type=MovementType.OPENING_STOCK,
                    user_id=current_user.id,
                    reason="Initial product setup opening stock",
                    minimum_stock_level=payload.minimum_stock_level,
                    reorder_level=payload.reorder_level,
                )
                total_stock += qty
            elif qty == 0:
                db.add(
                    BranchInventory(
                        branch_id=scoped,
                        product_id=product.id,
                        available_quantity=0,
                        minimum_stock_level=payload.minimum_stock_level,
                        reorder_level=payload.reorder_level,
                    )
                )

    db.commit()
    db.refresh(product)
    return _serialize_product(product, include_cost=True, total_stock=total_stock)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdateRequest,
    current_user: User = Depends(require_permission("products:manage")),
    db: Session = Depends(get_db),
) -> ProductOut:
    biz_id = require_business_scope(current_user)
    product = _get_scoped_product(db, product_id, biz_id)

    if payload.sku is not None:
        sku_norm = payload.sku.strip().upper()
        dup_sku = db.scalar(
            select(Product).where(
                Product.business_id == biz_id,
                func.lower(Product.sku) == sku_norm.lower(),
                Product.id != product_id,
            )
        )
        if dup_sku is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A product with SKU '{sku_norm}' already exists",
            )
        product.sku = sku_norm

    if payload.barcode is not None:
        barcode_norm = payload.barcode.strip()
        dup_barcode = db.scalar(
            select(Product).where(
                Product.business_id == biz_id,
                func.lower(Product.barcode) == barcode_norm.lower(),
                Product.id != product_id,
            )
        )
        if dup_barcode is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A product with barcode '{barcode_norm}' already exists",
            )
        product.barcode = barcode_norm

    if payload.name is not None:
        product.name = payload.name.strip()
    if payload.category is not None:
        product.category = payload.category.strip()
    if payload.brand is not None:
        product.brand = payload.brand.strip()
    if payload.unit_of_measurement is not None:
        product.unit_of_measurement = payload.unit_of_measurement.strip()

    new_cost = (
        Decimal(str(round(payload.cost_price, 2)))
        if payload.cost_price is not None
        else product.cost_price
    )
    new_selling = (
        Decimal(str(round(payload.selling_price, 2)))
        if payload.selling_price is not None
        else product.selling_price
    )
    if new_selling < new_cost:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Selling price cannot be lower than cost price",
        )
    product.cost_price = new_cost
    product.selling_price = new_selling

    if payload.tax_percentage is not None:
        product.tax_percentage = Decimal(str(round(payload.tax_percentage, 2)))
    if payload.status is not None:
        product.status = payload.status

    db.commit()
    db.refresh(product)

    total_stock = int(
        db.scalar(
            select(func.coalesce(func.sum(BranchInventory.available_quantity), 0))
            .join(Branch, Branch.id == BranchInventory.branch_id)
            .where(
                BranchInventory.product_id == product.id,
                Branch.business_id == biz_id,
            )
        )
        or 0
    )
    return _serialize_product(product, include_cost=True, total_stock=total_stock)


@router.post("/{product_id}/deactivate", response_model=ProductOut)
def deactivate_product(
    product_id: int,
    current_user: User = Depends(require_permission("products:manage")),
    db: Session = Depends(get_db),
) -> ProductOut:
    biz_id = require_business_scope(current_user)
    product = _get_scoped_product(db, product_id, biz_id)
    product.status = "inactive"
    db.commit()
    db.refresh(product)
    return _serialize_product(product, include_cost=True)


@router.post("/{product_id}/activate", response_model=ProductOut)
def activate_product(
    product_id: int,
    current_user: User = Depends(require_permission("products:manage")),
    db: Session = Depends(get_db),
) -> ProductOut:
    biz_id = require_business_scope(current_user)
    product = _get_scoped_product(db, product_id, biz_id)
    product.status = "active"
    db.commit()
    db.refresh(product)
    return _serialize_product(product, include_cost=True)
