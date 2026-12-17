from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_any_permission, require_permission
from app.db.session import get_db
from app.models.entities import User
from app.schemas.transfers import (
    StockTransferBranchOption,
    StockTransferCancelRequest,
    StockTransferCreateRequest,
    StockTransferOut,
    StockTransferReceiveRequest,
    StockTransferRejectRequest,
    StockTransferSourceProductOut,
)
from app.services.transfers import (
    approve_stock_transfer,
    cancel_stock_transfer,
    create_stock_transfer,
    dispatch_stock_transfer,
    list_transfer_branch_options,
    list_transfers,
    receive_stock_transfer,
    reject_stock_transfer,
    search_source_branch_stock,
    submit_stock_transfer,
)

router = APIRouter(prefix="/api/stock-transfers", tags=["Stock Transfers"])


@router.get("", response_model=List[StockTransferOut])
def get_stock_transfers(
    branch_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("stock_transfers:read")),
    db: Session = Depends(get_db),
) -> List[StockTransferOut]:
    return list_transfers(
        db,
        current_user=current_user,
        branch_id=branch_id,
        status_filter=status_filter,
        search=search,
    )


@router.get("/branches", response_model=List[StockTransferBranchOption])
def get_transfer_branches(
    current_user: User = Depends(require_permission("stock_transfers:read")),
    db: Session = Depends(get_db),
) -> List[StockTransferBranchOption]:
    return list_transfer_branch_options(db, current_user=current_user)


@router.get("/source-stock", response_model=List[StockTransferSourceProductOut])
def get_source_branch_stock(
    from_branch_id: str = Query(..., min_length=2),
    search: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("stock_transfers:manage", "stock_transfers:read")
    ),
    db: Session = Depends(get_db),
) -> List[StockTransferSourceProductOut]:
    return search_source_branch_stock(
        db,
        current_user=current_user,
        from_branch_id=from_branch_id,
        search=search,
    )


@router.post("", response_model=StockTransferOut, status_code=status.HTTP_201_CREATED)
def create_transfer(
    payload: StockTransferCreateRequest,
    current_user: User = Depends(require_permission("stock_transfers:manage")),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return create_stock_transfer(db, current_user=current_user, payload=payload)


@router.post("/{transfer_id}/submit", response_model=StockTransferOut)
def submit_transfer(
    transfer_id: str,
    current_user: User = Depends(require_permission("stock_transfers:manage")),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return submit_stock_transfer(db, current_user=current_user, transfer_id=transfer_id)


@router.post("/{transfer_id}/approve", response_model=StockTransferOut)
def approve_transfer(
    transfer_id: str,
    current_user: User = Depends(require_permission("stock_transfers:approve")),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return approve_stock_transfer(db, current_user=current_user, transfer_id=transfer_id)


@router.post("/{transfer_id}/reject", response_model=StockTransferOut)
def reject_transfer(
    transfer_id: str,
    payload: StockTransferRejectRequest,
    current_user: User = Depends(require_permission("stock_transfers:approve")),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return reject_stock_transfer(
        db,
        current_user=current_user,
        transfer_id=transfer_id,
        reason=payload.reason,
    )


@router.post("/{transfer_id}/dispatch", response_model=StockTransferOut)
def dispatch_transfer(
    transfer_id: str,
    current_user: User = Depends(
        require_any_permission("stock_transfers:manage", "stock_transfers:approve")
    ),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return dispatch_stock_transfer(db, current_user=current_user, transfer_id=transfer_id)


@router.post("/{transfer_id}/receive", response_model=StockTransferOut)
def receive_transfer(
    transfer_id: str,
    payload: Optional[StockTransferReceiveRequest] = Body(default=None),
    current_user: User = Depends(
        require_any_permission("stock_transfers:manage", "stock_transfers:approve")
    ),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return receive_stock_transfer(
        db,
        current_user=current_user,
        transfer_id=transfer_id,
        payload=payload,
    )


@router.post("/{transfer_id}/cancel", response_model=StockTransferOut)
def cancel_transfer(
    transfer_id: str,
    payload: Optional[StockTransferCancelRequest] = Body(default=None),
    current_user: User = Depends(require_permission("stock_transfers:manage")),
    db: Session = Depends(get_db),
) -> StockTransferOut:
    return cancel_stock_transfer(
        db,
        current_user=current_user,
        transfer_id=transfer_id,
        reason=payload.reason if payload else None,
    )
