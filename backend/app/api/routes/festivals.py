from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    require_any_permission,
    require_business_scope,
    require_permission,
    resolve_branch_scope,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import (
    Branch,
    BranchInventory,
    Festival,
    FestivalCategoryMapping,
    FestivalOccurrence,
    Product,
    User,
)
from app.schemas.forecasting import (
    FestivalAlertsResponse,
    FestivalCategoryMappingOut,
    FestivalCreateRequest,
    FestivalListResponse,
    FestivalMappingsUpdateRequest,
    FestivalOccurrenceIn,
    FestivalOccurrenceOut,
    FestivalOut,
    FestivalUpdateRequest,
)
from app.services.forecasting import (
    EffectiveFestival,
    _load_daily_sales,
    compute_learned_festival_uplifts,
    generate_festival_alerts,
    to_effective_festival,
)

router = APIRouter(prefix="/api/festivals", tags=["Festivals & Alerts"])


def _serialize_festival(
    fest: Festival | EffectiveFestival,
    *,
    year: Optional[int] = None,
    business_id: Optional[int] = None,
) -> FestivalOut:
    eff = (
        to_effective_festival(fest, business_id)
        if isinstance(fest, Festival)
        else fest
    )
    occs = sorted(
        [o for o in eff.occurrences if year is None or o.year == year],
        key=lambda o: (o.year, o.festival_date),
    )
    maps = sorted(
        eff.category_mappings,
        key=lambda m: (0 if m.priority == "High" else 1, m.category_name.lower()),
    )
    return FestivalOut(
        id=eff.id,
        code=eff.code,
        name=eff.name,
        festival_category=eff.festival_category,
        region=eff.region,
        alert_lead_days=eff.alert_lead_days,
        default_uplift_pct=eff.default_uplift_pct,
        description=eff.description,
        is_active=eff.is_active,
        occurrences=[
            FestivalOccurrenceOut(
                id=o.id,
                year=o.year,
                festival_date=o.festival_date,
                start_date=o.start_date,
                end_date=o.end_date,
                notes=o.notes,
                updated_at=o.updated_at,
            )
            for o in occs
        ],
        category_mappings=[
            FestivalCategoryMappingOut(
                id=m.id,
                category_name=m.category_name,
                expected_uplift_pct=m.expected_uplift_pct,
                priority=m.priority,
                notes=m.notes,
                is_active=m.is_active,
            )
            for m in maps
        ],
    )


def _load_festival(db: Session, festival_id: int) -> Festival:
    fest = db.scalar(
        select(Festival)
        .options(
            joinedload(Festival.occurrences),
            joinedload(Festival.category_mappings),
        )
        .execution_options(populate_existing=True)
        .where(Festival.id == festival_id)
    )
    if fest is None:
        raise HTTPException(status_code=404, detail="Festival not found")
    return fest


@router.get("", response_model=FestivalListResponse)
def list_festivals(
    year: Optional[int] = Query(default=None, ge=2020, le=2050),
    region: Optional[str] = Query(default=None),
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("alerts:view", "forecasts:read", "suggestions:view")
    ),
    db: Session = Depends(get_db),
) -> FestivalListResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    stmt = (
        select(Festival)
        .options(
            joinedload(Festival.occurrences),
            joinedload(Festival.category_mappings),
        )
        .where(or_(Festival.business_id.is_(None), Festival.business_id == biz_id))
        .order_by(Festival.name.asc())
    )
    if region and region.strip() and region != "All":
        stmt = stmt.where(Festival.region.ilike(f"%{region.strip()}%"))

    raw_festivals = list(db.scalars(stmt).unique().all())
    eff_festivals = [to_effective_festival(f, biz_id) for f in raw_festivals]

    inv_stmt = (
        select(BranchInventory)
        .join(BranchInventory.product)
        .join(BranchInventory.branch)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(
            Product.status == "active",
            Product.business_id == biz_id,
            Branch.business_id == biz_id,
        )
    )
    if scoped_branch_id:
        inv_stmt = inv_stmt.where(BranchInventory.branch_id == scoped_branch_id)
    inventories = list(db.scalars(inv_stmt).all())

    today_d = datetime.now(timezone.utc).date()
    daily_sales, _, branch_active_days, _, _ = _load_daily_sales(
        db,
        as_of_date=today_d,
        branch_id=scoped_branch_id,
        business_id=biz_id,
    )
    _, learned_list = compute_learned_festival_uplifts(
        festivals=eff_festivals,  # type: ignore[arg-type]
        inventories=inventories,
        daily_sales=daily_sales,
        cutoff_date=today_d,
        branch_active_days=branch_active_days,
    )

    product_cats = set(
        db.scalars(
            select(Product.category)
            .where(Product.status == "active", Product.business_id == biz_id)
            .distinct()
        ).all()
    )
    mapped_cats = {
        m.category_name
        for f in eff_festivals
        for m in f.category_mappings
    }
    available_categories = sorted(product_cats | mapped_cats)

    return FestivalListResponse(
        items=[_serialize_festival(f, year=year, business_id=biz_id) for f in eff_festivals],
        learned_uplifts=learned_list[:40],
        available_categories=available_categories,
    )


@router.post("", response_model=FestivalOut, status_code=status.HTTP_201_CREATED)
def create_festival(
    payload: FestivalCreateRequest,
    current_user: User = Depends(require_permission("festivals:manage")),
    db: Session = Depends(get_db),
) -> FestivalOut:
    biz_id = require_business_scope(current_user)
    code_norm = payload.code.strip().upper().replace(" ", "_")
    existing = db.scalar(
        select(Festival).where(
            func.upper(Festival.code) == code_norm,
            or_(Festival.business_id.is_(None), Festival.business_id == biz_id),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Festival code '{code_norm}' already exists",
        )

    fest = Festival(
        business_id=biz_id,
        code=code_norm,
        name=payload.name.strip(),
        festival_category=payload.festival_category.strip(),
        region=payload.region.strip(),
        alert_lead_days=payload.alert_lead_days,
        default_uplift_pct=payload.default_uplift_pct,
        description=payload.description.strip() if payload.description else None,
        is_active=payload.is_active,
    )
    db.add(fest)
    db.flush()

    seen_years: set[int] = set()
    for occ in payload.occurrences:
        if occ.year in seen_years:
            continue
        seen_years.add(occ.year)
        fest.occurrences.append(
            FestivalOccurrence(
                business_id=biz_id,
                year=occ.year,
                festival_date=occ.festival_date,
                start_date=occ.start_date,
                end_date=occ.end_date,
                notes=occ.notes.strip() if occ.notes else None,
                updated_by_user_id=current_user.id,
            )
        )

    seen_cats: set[str] = set()
    for mp in payload.category_mappings:
        c_norm = mp.category_name.strip().lower()
        if c_norm in seen_cats:
            continue
        seen_cats.add(c_norm)
        fest.category_mappings.append(
            FestivalCategoryMapping(
                business_id=biz_id,
                category_name=mp.category_name.strip(),
                expected_uplift_pct=mp.expected_uplift_pct,
                priority=mp.priority,
                notes=mp.notes.strip() if mp.notes else None,
                is_active=mp.is_active,
                updated_by_user_id=current_user.id,
            )
        )

    db.commit()
    return _serialize_festival(_load_festival(db, fest.id), business_id=biz_id)


@router.patch("/{festival_id}", response_model=FestivalOut)
def update_festival(
    festival_id: int,
    payload: FestivalUpdateRequest,
    current_user: User = Depends(require_permission("festivals:manage")),
    db: Session = Depends(get_db),
) -> FestivalOut:
    biz_id = require_business_scope(current_user)
    fest = _load_festival(db, festival_id)
    if fest.business_id != biz_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot modify shared reference or another business's festival",
        )
    if payload.name is not None:
        fest.name = payload.name.strip()
    if payload.festival_category is not None:
        fest.festival_category = payload.festival_category.strip()
    if payload.region is not None:
        fest.region = payload.region.strip()
    if payload.alert_lead_days is not None:
        fest.alert_lead_days = payload.alert_lead_days
    if payload.default_uplift_pct is not None:
        fest.default_uplift_pct = payload.default_uplift_pct
    if payload.description is not None:
        fest.description = payload.description.strip() or None
    if payload.is_active is not None:
        fest.is_active = payload.is_active

    db.commit()
    return _serialize_festival(_load_festival(db, festival_id), business_id=biz_id)


@router.put("/{festival_id}/occurrences/{year}", response_model=FestivalOut)
def upsert_festival_occurrence(
    festival_id: int,
    year: int,
    payload: FestivalOccurrenceIn,
    current_user: User = Depends(require_permission("festivals:manage")),
    db: Session = Depends(get_db),
) -> FestivalOut:
    biz_id = require_business_scope(current_user)
    if payload.year != year:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Path year does not match payload year",
        )
    fest = _load_festival(db, festival_id)
    if fest.business_id is not None and fest.business_id != biz_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: festival belongs to another business workspace",
        )
    occ = db.scalar(
        select(FestivalOccurrence).where(
            FestivalOccurrence.festival_id == fest.id,
            FestivalOccurrence.business_id == biz_id,
            FestivalOccurrence.year == year,
        )
    )
    if occ is None:
        occ = FestivalOccurrence(
            business_id=biz_id,
            festival_id=fest.id,
            year=year,
            festival_date=payload.festival_date,
            start_date=payload.start_date,
            end_date=payload.end_date,
            notes=payload.notes.strip() if payload.notes else None,
            updated_by_user_id=current_user.id,
        )
        fest.occurrences.append(occ)
    else:
        occ.festival_date = payload.festival_date
        occ.start_date = payload.start_date
        occ.end_date = payload.end_date
        occ.notes = payload.notes.strip() if payload.notes else None
        occ.updated_by_user_id = current_user.id

    db.commit()
    return _serialize_festival(_load_festival(db, festival_id), business_id=biz_id)


@router.put("/{festival_id}/mappings", response_model=FestivalOut)
def replace_festival_mappings(
    festival_id: int,
    payload: FestivalMappingsUpdateRequest,
    current_user: User = Depends(require_permission("festivals:manage")),
    db: Session = Depends(get_db),
) -> FestivalOut:
    biz_id = require_business_scope(current_user)
    fest = _load_festival(db, festival_id)
    if fest.business_id is not None and fest.business_id != biz_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: festival belongs to another business workspace",
        )
    seen: set[str] = set()
    new_rows = []
    for mp in payload.mappings:
        cat_clean = mp.category_name.strip()
        if cat_clean.lower() in seen:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Duplicate category mapping '{cat_clean}'",
            )
        seen.add(cat_clean.lower())
        new_rows.append(
            FestivalCategoryMapping(
                business_id=biz_id,
                festival_id=fest.id,
                category_name=cat_clean,
                expected_uplift_pct=mp.expected_uplift_pct,
                priority=mp.priority,
                notes=mp.notes.strip() if mp.notes else None,
                is_active=mp.is_active,
                updated_by_user_id=current_user.id,
            )
        )

    db.execute(
        delete(FestivalCategoryMapping).where(
            FestivalCategoryMapping.festival_id == fest.id,
            FestivalCategoryMapping.business_id == biz_id,
        )
    )
    db.flush()
    for nr in new_rows:
        db.add(nr)
    db.commit()
    return _serialize_festival(_load_festival(db, festival_id), business_id=biz_id)


@router.get("/alerts", response_model=FestivalAlertsResponse)
def get_festival_demand_alerts(
    branch_id: Optional[str] = Query(default=None),
    horizon_days: int = Query(default=60, ge=1, le=180),
    category: Optional[str] = Query(default=None),
    readiness: Optional[str] = Query(default=None),
    as_of_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("alerts:view", "forecasts:read", "suggestions:view")
    ),
    db: Session = Depends(get_db),
) -> FestivalAlertsResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    res = generate_festival_alerts(
        db,
        branch_id=scoped_branch_id,
        business_id=biz_id,
        horizon_days=horizon_days,
        category=category,
        readiness=readiness,
        as_of_date=as_of_date,
    )
    if not has_permission(Role(current_user.role), "products:view_cost"):
        res.total_estimated_cost = None
        for alert in res.items:
            alert.unit_cost = None
            alert.cost_is_available = False
            alert.estimated_purchase_cost = None
        for summary in res.summaries:
            summary.estimated_purchase_cost = None
            if summary.top_alert is not None:
                summary.top_alert.unit_cost = None
                summary.top_alert.cost_is_available = False
                summary.top_alert.estimated_purchase_cost = None
    return res
