from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    require_permission,
    resolve_branch_scope,
    user_has_all_branch_access,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import Branch, User, VerificationDocument
from app.schemas import BranchCreateRequest, BranchOut
from app.schemas.verification import BranchRankingItemOut, BranchRankingsResponse
from app.services.analytics import query_branch_comparison, resolve_date_window
from app.services.verification import build_document_streaming_response

router = APIRouter(prefix="/api/branches", tags=["Branches"])


def _serialize_branch(b: Branch, *, include_financials: bool = True) -> BranchOut:
    photo_url = (
        f"/api/branches/{b.id}/photo"
        if b.verification_status == "Approved" and b.verified_storefront_doc_id is not None
        else None
    )
    return BranchOut(
        id=b.id,
        code=b.code,
        name=b.name,
        city=b.city,
        region=b.region,
        manager_name=b.manager_name,
        sqft=b.sqft,
        staff_count=b.staff_count,
        status=b.status,
        inventory_value=b.inventory_value if include_financials else None,
        sku_count=b.sku_count,
        monthly_target=b.monthly_target,
        sales_share=b.sales_share,
        gross_margin_pct=b.gross_margin_pct if include_financials else None,
        growth_pct=b.growth_pct,
        avg_order_value=b.avg_order_value,
        is_active=b.is_active,
        business_id=b.business_id,
        street_address=b.street_address,
        verification_status=b.verification_status,
        photo_url=photo_url,
    )


@router.get("/rankings", response_model=BranchRankingsResponse)
def get_branch_rankings(
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month)$",
    ),
    current_user: User = Depends(require_permission("branches:read_rankings")),
    db: Session = Depends(get_db),
) -> BranchRankingsResponse:
    """
    Rank all approved active branches internally by sales for the selected period,
    returning ONLY rank and branch identity (no revenue/profit figures).
    Owner can open all branches; Branch Manager can open only their assigned branch.
    """
    window = resolve_date_window(date_range=date_range)
    # Internal sales ordering across all branches (server-side only; numbers stripped before return)
    comp_items, _ = query_branch_comparison(
        db,
        window=window,
        branch_id=None,
        business_id=current_user.business_id,
    )
    sales_order: dict[str, float] = {
        c.branch_id: c.net_sales for c in comp_items
    }

    stmt = select(Branch).where(
        Branch.is_active.is_(True),
        Branch.verification_status == "Approved",
    )
    if current_user.business_id is not None:
        stmt = stmt.where(Branch.business_id == current_user.business_id)
    branches = list(db.scalars(stmt).all())

    branches.sort(
        key=lambda b: (-sales_order.get(b.id, 0.0), b.code)
    )

    is_owner = Role(current_user.role) == Role.OWNER_ADMIN
    items: List[BranchRankingItemOut] = []
    for idx, br in enumerate(branches, start=1):
        photo_url = (
            f"/api/branches/{br.id}/photo"
            if br.verification_status == "Approved"
            and br.verified_storefront_doc_id is not None
            else None
        )
        can_open = is_owner or (current_user.branch_id == br.id)
        items.append(
            BranchRankingItemOut(
                rank=idx,
                branch_id=br.id,
                code=br.code,
                name=br.name,
                city=br.city,
                region=br.region,
                photo_url=photo_url,
                verification_status=br.verification_status,
                can_open_details=can_open,
            )
        )

    return BranchRankingsResponse(period_label=window.label, items=items)


@router.get("/{branch_id}/photo")
def get_verified_branch_photo(
    branch_id: str,
    current_user: User = Depends(require_permission("branches:read_rankings")),
    db: Session = Depends(get_db),
):
    """Serve ONLY the verified storefront photo of an Approved branch (never proof docs)."""
    branch = db.get(Branch, branch_id)
    if (
        branch is None
        or branch.verification_status != "Approved"
        or branch.verified_storefront_doc_id is None
    ):
        raise HTTPException(status_code=404, detail="Verified branch photo not available")
    if (
        current_user.business_id is not None
        and branch.business_id is not None
        and branch.business_id != current_user.business_id
    ):
        raise HTTPException(status_code=403, detail="Access denied")

    doc = db.get(VerificationDocument, branch.verified_storefront_doc_id)
    if (
        doc is None
        or doc.doc_type != "branch_storefront"
        or (branch.business_id is not None and doc.business_id != branch.business_id)
    ):
        raise HTTPException(status_code=404, detail="Storefront photo record missing")
    return build_document_streaming_response(doc, cache_control="private, max-age=300")


@router.get("", response_model=List[BranchOut])
def list_branches(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BranchOut]:
    include_financials = has_permission(Role(current_user.role), "sales:view_company_profit")
    if user_has_all_branch_access(current_user):
        stmt = select(Branch).order_by(Branch.code)
        if current_user.business_id is not None:
            stmt = stmt.where(Branch.business_id == current_user.business_id)
        return [
            _serialize_branch(b, include_financials=include_financials)
            for b in db.scalars(stmt).all()
        ]

    if not current_user.branch_id:
        return []

    branch = db.get(Branch, current_user.branch_id)
    return [_serialize_branch(branch, include_financials=include_financials)] if branch else []


@router.get("/{branch_id}", response_model=BranchOut)
def get_branch(
    branch_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BranchOut:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    if scoped_branch_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        )
    branch = db.get(Branch, scoped_branch_id)
    if branch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Branch not found",
        )
    include_financials = has_permission(Role(current_user.role), "sales:view_company_profit")
    return _serialize_branch(branch, include_financials=include_financials)


@router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    payload: BranchCreateRequest,
    current_user: User = Depends(require_permission("branches:manage")),
    db: Session = Depends(get_db),
) -> BranchOut:
    existing = db.scalar(
        select(Branch).where((Branch.id == payload.id) | (Branch.code == payload.code))
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Branch with this ID or code already exists",
        )

    branch = Branch(
        id=payload.id,
        code=payload.code.upper(),
        name=payload.name,
        city=payload.city,
        region=payload.region,
        manager_name=payload.manager_name,
        sqft=payload.sqft,
        staff_count=payload.staff_count,
        monthly_target=payload.monthly_target,
        business_id=current_user.business_id,
        verification_status="Approved",
    )
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return _serialize_branch(branch)
