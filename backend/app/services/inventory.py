from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.entities import (
    Branch,
    BranchInventory,
    MovementType,
    Product,
    StockMovement,
)

MOVEMENT_TYPE_LABELS: dict[MovementType, str] = {
    MovementType.OPENING_STOCK: "Opening stock",
    MovementType.PURCHASE_RECEIVED: "Purchase received",
    MovementType.SALE: "Sale",
    MovementType.STOCK_ADJUSTMENT: "Stock adjustment",
    MovementType.TRANSFER_OUT: "Transfer out",
    MovementType.TRANSFER_IN: "Transfer in",
    MovementType.RETURN: "Return",
    MovementType.WASTAGE_EXPIRY: "Wastage or expiry",
}


def compute_stock_state(
    available_quantity: int,
    minimum_stock_level: int,
    reorder_level: int,
) -> str:
    if available_quantity <= 0:
        return "Out of Stock"
    if available_quantity <= max(minimum_stock_level, reorder_level):
        return "Low Stock"
    return "In Stock"


def apply_stock_movement(
    db: Session,
    *,
    branch_id: str,
    product_id: int,
    quantity_change: int,
    movement_type: MovementType,
    user_id: int,
    reason: Optional[str] = None,
    reference_id: Optional[str] = None,
    minimum_stock_level: Optional[int] = None,
    reorder_level: Optional[int] = None,
) -> tuple[BranchInventory, StockMovement]:
    """
    Atomically lock and update branch inventory and record a StockMovement entry
    within the caller's database transaction. Never allows negative stock.
    """
    if quantity_change == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity change must be non-zero",
        )

    branch = db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")

    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    if branch.business_id is not None and product.business_id != branch.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: product does not belong to this branch's business workspace",
        )

    if product.status != "active" and movement_type == MovementType.SALE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Product '{product.sku}' is inactive and cannot be sold",
        )

    now = datetime.now(timezone.utc)

    # Ensure row exists without racing on concurrent first-time initialization
    insert_stmt = (
        pg_insert(BranchInventory)
        .values(
            branch_id=branch_id,
            product_id=product_id,
            available_quantity=0,
            minimum_stock_level=minimum_stock_level if minimum_stock_level is not None else 10,
            reorder_level=reorder_level if reorder_level is not None else 25,
            last_updated_at=now,
        )
        .on_conflict_do_nothing(index_elements=["branch_id", "product_id"])
    )
    db.execute(insert_stmt)

    # Lock the row for the remainder of the transaction
    inv = db.scalar(
        select(BranchInventory)
        .where(
            BranchInventory.branch_id == branch_id,
            BranchInventory.product_id == product_id,
        )
        .with_for_update()
    )
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to lock branch inventory record",
        )

    qty_before = inv.available_quantity
    qty_after = qty_before + quantity_change
    if qty_after < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Insufficient stock for {product.sku} at {branch.name}: "
                f"available {qty_before}, requested change {quantity_change}"
            ),
        )

    inv.available_quantity = qty_after
    inv.last_updated_at = now
    if minimum_stock_level is not None:
        inv.minimum_stock_level = minimum_stock_level
    if reorder_level is not None:
        inv.reorder_level = reorder_level

    movement = StockMovement(
        product_id=product_id,
        branch_id=branch_id,
        quantity_change=quantity_change,
        quantity_before=qty_before,
        quantity_after=qty_after,
        movement_type=movement_type,
        reason=reason.strip() if reason else None,
        reference_id=reference_id.strip() if reference_id else None,
        user_id=user_id,
        created_at=now,
    )
    db.add(movement)
    db.flush()
    return inv, movement
