import math
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    require_business_scope,
    require_permission,
    resolve_branch_scope,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import (
    Branch,
    BranchInventory,
    MovementType,
    Product,
    StockMovement,
    User,
)
from app.schemas import (
    ConsolidatedBranchStockOut,
    ConsolidatedInventoryItemOut,
    ConsolidatedInventoryResponse,
    ExpiryAlertsResponse,
    InventoryBatchCreateRequest,
    InventoryBatchOut,
    InventoryItemOut,
    InventoryListResponse,
    InventorySummaryOut,
    InventoryThresholdsRequest,
    StockAdjustRequest,
    StockAdjustResponse,
    StockMovementListResponse,
    StockMovementOut,
)
from app.services.inventory import (
    MOVEMENT_TYPE_LABELS,
    apply_stock_movement,
    compute_stock_state,
)
from app.services.inventory_intelligence import (
    compute_expiry_alerts,
    create_inventory_batch,
    dispose_expired_batch,
)
from app.services.notifications import emit_stock_movement_notification

router = APIRouter(prefix="/api/inventory", tags=["Inventory"])


def _serialize_inventory_item(
    inv: BranchInventory, *, include_cost: bool = True
) -> InventoryItemOut:
    cost_price = float(inv.product.cost_price)
    selling_price = float(inv.product.selling_price)
    stock_state = compute_stock_state(
        inv.available_quantity, inv.minimum_stock_level, inv.reorder_level
    )
    return InventoryItemOut(
        id=inv.id,
        branch_id=inv.branch_id,
        branch_code=inv.branch.code,
        branch_name=inv.branch.name,
        product_id=inv.product_id,
        sku=inv.product.sku,
        barcode=inv.product.barcode,
        product_name=inv.product.name,
        category=inv.product.category,
        brand=inv.product.brand,
        unit_of_measurement=inv.product.unit_of_measurement,
        product_status=inv.product.status,
        cost_price=cost_price if include_cost else None,
        selling_price=selling_price,
        available_quantity=inv.available_quantity,
        minimum_stock_level=inv.minimum_stock_level,
        reorder_level=inv.reorder_level,
        stock_value=round(inv.available_quantity * cost_price, 2) if include_cost else None,
        stock_state=stock_state,
        last_updated_at=inv.last_updated_at,
    )


def _serialize_movement(mv: StockMovement) -> StockMovementOut:
    return StockMovementOut(
        id=mv.id,
        product_id=mv.product_id,
        sku=mv.product.sku,
        product_name=mv.product.name,
        branch_id=mv.branch_id,
        branch_code=mv.branch.code,
        branch_name=mv.branch.name,
        quantity_change=mv.quantity_change,
        quantity_before=mv.quantity_before,
        quantity_after=mv.quantity_after,
        movement_type=mv.movement_type,
        movement_label=MOVEMENT_TYPE_LABELS[MovementType(mv.movement_type)],
        reason=mv.reason,
        reference_id=mv.reference_id,
        user_id=mv.user_id,
        user_name=mv.user.full_name,
        username=mv.user.username,
        created_at=mv.created_at,
    )


@router.get("", response_model=InventoryListResponse)
def list_branch_inventory(
    branch_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    stock_state: str = Query(
        default="all",
        pattern=r"^(all|in_stock|low_stock|out_of_stock)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
) -> InventoryListResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)

    stmt = (
        select(BranchInventory)
        .join(BranchInventory.product)
        .join(BranchInventory.branch)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(Product.business_id == biz_id, Branch.business_id == biz_id)
    )

    if scoped_branch_id:
        stmt = stmt.where(BranchInventory.branch_id == scoped_branch_id)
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

    max_threshold_expr = case(
        (
            BranchInventory.minimum_stock_level >= BranchInventory.reorder_level,
            BranchInventory.minimum_stock_level,
        ),
        else_=BranchInventory.reorder_level,
    )
    if stock_state == "out_of_stock":
        stmt = stmt.where(BranchInventory.available_quantity == 0)
    elif stock_state == "low_stock":
        stmt = stmt.where(
            BranchInventory.available_quantity > 0,
            BranchInventory.available_quantity <= max_threshold_expr,
        )
    elif stock_state == "in_stock":
        stmt = stmt.where(BranchInventory.available_quantity > max_threshold_expr)

    all_matching = list(
        db.scalars(
            stmt.order_by(
                BranchInventory.available_quantity.asc(),
                Branch.code.asc(),
                Product.name.asc(),
            )
        ).all()
    )

    total = len(all_matching)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_rows = all_matching[offset : offset + page_size]

    total_units = 0
    total_stock_value = 0.0
    low_stock_count = 0
    out_of_stock_count = 0

    for inv in all_matching:
        total_units += inv.available_quantity
        total_stock_value += inv.available_quantity * float(inv.product.cost_price)
        state = compute_stock_state(
            inv.available_quantity, inv.minimum_stock_level, inv.reorder_level
        )
        if state == "Out of Stock":
            out_of_stock_count += 1
        elif state == "Low Stock":
            low_stock_count += 1

    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")
    return InventoryListResponse(
        items=[_serialize_inventory_item(inv, include_cost=include_cost) for inv in page_rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        summary=InventorySummaryOut(
            total_skus=len({inv.product_id for inv in all_matching}),
            total_units=total_units,
            total_stock_value=round(total_stock_value, 2) if include_cost else None,
            low_stock_count=low_stock_count,
            out_of_stock_count=out_of_stock_count,
        ),
    )


@router.get("/consolidated", response_model=ConsolidatedInventoryResponse)
def get_consolidated_inventory(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    stock_state: str = Query(
        default="all",
        pattern=r"^(all|in_stock|low_stock|out_of_stock)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _current_user: User = Depends(require_permission("inventory:view_consolidated")),
    db: Session = Depends(get_db),
) -> ConsolidatedInventoryResponse:
    biz_id = require_business_scope(_current_user)
    prod_stmt = (
        select(Product)
        .options(joinedload(Product.branch_inventories).joinedload(BranchInventory.branch))
        .where(Product.business_id == biz_id)
    )
    if search and search.strip():
        q = f"%{search.strip()}%"
        prod_stmt = prod_stmt.where(
            or_(
                Product.name.ilike(q),
                Product.sku.ilike(q),
                Product.barcode.ilike(q),
                Product.brand.ilike(q),
            )
        )
    if category and category != "All":
        prod_stmt = prod_stmt.where(Product.category == category)

    products = list(db.scalars(prod_stmt.order_by(Product.name.asc())).unique().all())
    include_cost = has_permission(Role(_current_user.role), "inventory:view_cost")

    consolidated_items: List[ConsolidatedInventoryItemOut] = []
    summary_units = 0
    summary_value = 0.0
    summary_low = 0
    summary_out = 0

    for prod in products:
        cost_price = float(prod.cost_price)
        selling_price = float(prod.selling_price)
        total_qty = 0
        low_branches = 0
        out_branches = 0
        branch_rows: List[ConsolidatedBranchStockOut] = []

        for inv in sorted(prod.branch_inventories, key=lambda r: r.branch.code):
            if inv.branch.business_id != biz_id:
                continue
            b_state = compute_stock_state(
                inv.available_quantity, inv.minimum_stock_level, inv.reorder_level
            )
            if b_state == "Out of Stock":
                out_branches += 1
            elif b_state == "Low Stock":
                low_branches += 1
            total_qty += inv.available_quantity
            branch_rows.append(
                ConsolidatedBranchStockOut(
                    branch_id=inv.branch_id,
                    branch_code=inv.branch.code,
                    branch_name=inv.branch.name,
                    available_quantity=inv.available_quantity,
                    minimum_stock_level=inv.minimum_stock_level,
                    reorder_level=inv.reorder_level,
                    stock_value=round(inv.available_quantity * cost_price, 2) if include_cost else None,
                    stock_state=b_state,
                    last_updated_at=inv.last_updated_at,
                )
            )

        if not branch_rows:
            continue

        if total_qty == 0:
            agg_state = "Out of Stock"
        elif low_branches > 0 or out_branches > 0:
            agg_state = "Low Stock"
        else:
            agg_state = "In Stock"

        if stock_state == "out_of_stock" and agg_state != "Out of Stock":
            continue
        if stock_state == "low_stock" and agg_state != "Low Stock":
            continue
        if stock_state == "in_stock" and agg_state != "In Stock":
            continue

        item_value = round(total_qty * cost_price, 2)
        summary_units += total_qty
        summary_value += item_value
        if agg_state == "Out of Stock":
            summary_out += 1
        elif agg_state == "Low Stock":
            summary_low += 1

        consolidated_items.append(
            ConsolidatedInventoryItemOut(
                product_id=prod.id,
                sku=prod.sku,
                barcode=prod.barcode,
                product_name=prod.name,
                category=prod.category,
                brand=prod.brand,
                unit_of_measurement=prod.unit_of_measurement,
                product_status=prod.status,
                cost_price=cost_price if include_cost else None,
                selling_price=selling_price,
                total_quantity=total_qty,
                total_stock_value=item_value if include_cost else None,
                branch_count=len(branch_rows),
                low_stock_branches=low_branches,
                out_of_stock_branches=out_branches,
                stock_state=agg_state,
                branches=branch_rows,
            )
        )

    total = len(consolidated_items)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size
    page_items = consolidated_items[offset : offset + page_size]

    return ConsolidatedInventoryResponse(
        items=page_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        summary=InventorySummaryOut(
            total_skus=total,
            total_units=summary_units,
            total_stock_value=round(summary_value, 2) if include_cost else None,
            low_stock_count=summary_low,
            out_of_stock_count=summary_out,
        ),
    )


@router.post("/adjust", response_model=StockAdjustResponse)
def adjust_inventory(
    payload: StockAdjustRequest,
    current_user: User = Depends(require_permission("inventory:manage")),
    db: Session = Depends(get_db),
) -> StockAdjustResponse:
    scoped_branch_id = resolve_branch_scope(payload.branch_id, current_user, db)
    if scoped_branch_id is None:
        raise HTTPException(
            status_code=400,
            detail="A specific branch_id is required for stock adjustment",
        )

    inv, movement = apply_stock_movement(
        db,
        branch_id=scoped_branch_id,
        product_id=payload.product_id,
        quantity_change=payload.quantity_change,
        movement_type=payload.movement_type,
        user_id=current_user.id,
        reason=payload.reason,
        reference_id=payload.reference_id,
        minimum_stock_level=payload.minimum_stock_level,
        reorder_level=payload.reorder_level,
    )
    db.flush()
    br_obj = db.get(Branch, scoped_branch_id)
    prod_obj = db.get(Product, payload.product_id)
    if br_obj is not None and prod_obj is not None:
        emit_stock_movement_notification(
            db, branch=br_obj, product=prod_obj, movement=movement, actor=current_user
        )
    db.commit()

    loaded_inv = db.scalar(
        select(BranchInventory)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(BranchInventory.id == inv.id)
    )
    loaded_mv = db.scalar(
        select(StockMovement)
        .options(
            joinedload(StockMovement.product),
            joinedload(StockMovement.branch),
            joinedload(StockMovement.user),
        )
        .where(StockMovement.id == movement.id)
    )

    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")
    return StockAdjustResponse(
        inventory=_serialize_inventory_item(loaded_inv, include_cost=include_cost),  # type: ignore[arg-type]
        movement=_serialize_movement(loaded_mv),  # type: ignore[arg-type]
    )


@router.patch("/thresholds", response_model=InventoryItemOut)
def update_inventory_thresholds(
    payload: InventoryThresholdsRequest,
    current_user: User = Depends(require_permission("inventory:manage")),
    db: Session = Depends(get_db),
) -> InventoryItemOut:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(payload.branch_id, current_user, db)
    if scoped_branch_id is None:
        raise HTTPException(status_code=400, detail="A specific branch_id is required")

    target_prod = db.get(Product, payload.product_id)
    if target_prod is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if target_prod.business_id != biz_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied: product belongs to another business workspace",
        )

    inv = db.scalar(
        select(BranchInventory)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(
            BranchInventory.branch_id == scoped_branch_id,
            BranchInventory.product_id == payload.product_id,
        )
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(
            status_code=404,
            detail="Inventory record not found for this branch and product",
        )

    inv.minimum_stock_level = payload.minimum_stock_level
    inv.reorder_level = payload.reorder_level
    db.commit()
    db.refresh(inv)
    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")
    return _serialize_inventory_item(inv, include_cost=include_cost)


@router.get("/movements", response_model=StockMovementListResponse)
def list_stock_movements(
    branch_id: Optional[str] = Query(default=None),
    product_id: Optional[int] = Query(default=None, ge=1),
    movement_type: Optional[MovementType] = Query(default=None),
    search: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(require_permission("inventory:read")),
    db: Session = Depends(get_db),
) -> StockMovementListResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)

    stmt = (
        select(StockMovement)
        .join(StockMovement.product)
        .join(StockMovement.branch)
        .options(
            joinedload(StockMovement.product),
            joinedload(StockMovement.branch),
            joinedload(StockMovement.user),
        )
        .where(Product.business_id == biz_id, Branch.business_id == biz_id)
    )
    if scoped_branch_id:
        stmt = stmt.where(StockMovement.branch_id == scoped_branch_id)
    if product_id:
        stmt = stmt.where(StockMovement.product_id == product_id)
    if movement_type:
        stmt = stmt.where(StockMovement.movement_type == movement_type)
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(q),
                Product.sku.ilike(q),
                Product.barcode.ilike(q),
                StockMovement.reason.ilike(q),
                StockMovement.reference_id.ilike(q),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    total_pages = max(1, math.ceil(total / page_size))

    rows = list(
        db.scalars(
            stmt.order_by(desc(StockMovement.created_at), desc(StockMovement.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )

    return StockMovementListResponse(
        items=[_serialize_movement(mv) for mv in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/expiry-alerts", response_model=ExpiryAlertsResponse)
def get_expiry_alerts(
    branch_id: Optional[str] = Query(default=None),
    only_alerts: bool = Query(default=False),
    current_user: User = Depends(require_permission("batches:read")),
    db: Session = Depends(get_db),
) -> ExpiryAlertsResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    return compute_expiry_alerts(
        db,
        business_id=biz_id,
        branch_id=scoped_branch_id,
        only_alerts=only_alerts,
    )


@router.post("/batches", response_model=InventoryBatchOut, status_code=status.HTTP_201_CREATED)
def add_inventory_batch(
    payload: InventoryBatchCreateRequest,
    current_user: User = Depends(require_permission("batches:manage")),
    db: Session = Depends(get_db),
) -> InventoryBatchOut:
    require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(payload.branch_id, current_user, db)
    if scoped_branch_id is None:
        raise HTTPException(
            status_code=400, detail="A specific branch_id is required when creating a batch"
        )
    return create_inventory_batch(
        db,
        current_user=current_user,
        payload=payload,
        scoped_branch_id=scoped_branch_id,
    )


@router.post("/batches/{batch_id}/dispose", response_model=InventoryBatchOut)
def dispose_batch(
    batch_id: int,
    reason: Optional[str] = Query(default=None, max_length=300),
    current_user: User = Depends(require_permission("batches:manage")),
    db: Session = Depends(get_db),
) -> InventoryBatchOut:
    require_business_scope(current_user)
    return dispose_expired_batch(
        db,
        batch_id=batch_id,
        current_user=current_user,
        reason=reason,
    )
