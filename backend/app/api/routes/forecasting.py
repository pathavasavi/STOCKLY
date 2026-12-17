from datetime import date, datetime, timezone
import math
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import (
    require_any_permission,
    require_business_scope,
    require_permission,
    resolve_branch_scope,
)
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import User
from app.schemas.forecasting import (
    BranchIntelligenceSummaryItemOut,
    BranchIntelligenceSummaryResponse,
    ExcessInventoryResponse,
    ForecastEvaluationResponse,
    ModelInfoResponse,
    ProductForecastDetailResponse,
    ProductForecastListResponse,
    RetrainModelResponse,
)
from app.services.forecasting import (
    _build_shared_context,
    _upcoming_festival_dates,
    _upcoming_or_recent_festival_window_dates,
    evaluate_forecast_models,
    generate_product_forecasts,
    get_product_forecast_detail,
)
from app.services.inventory_intelligence import detect_excess_inventory
from app.services.ml_forecasting import (
    get_model_info_payload,
    retrain_workspace_ml_model,
)

router = APIRouter(prefix="/api/forecasting", tags=["Demand Forecasting"])


@router.get("/products", response_model=ProductForecastListResponse)
def list_product_forecasts(
    branch_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    data_basis: Optional[str] = Query(default=None),
    only_reorder_needed: bool = Query(default=False),
    as_of_date: Optional[date] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(
        require_any_permission("forecasts:read", "suggestions:view", "alerts:view")
    ),
    db: Session = Depends(get_db),
) -> ProductForecastListResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    all_items, eval_res = generate_product_forecasts(
        db,
        branch_id=scoped_branch_id,
        business_id=biz_id,
        category=category,
        search=search,
        data_basis_filter=data_basis,
        only_reorder_needed=only_reorder_needed,
        as_of_date=as_of_date,
    )

    total = len(all_items)
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    page_items = all_items[start : start + page_size]

    if not has_permission(Role(current_user.role), "products:view_cost"):
        for item in page_items:
            item.unit_cost = None
            item.estimated_purchase_cost = None

    historical_count = sum(1 for it in all_items if not it.is_insufficient_history)
    insufficient_count = sum(1 for it in all_items if it.is_insufficient_history)
    reorder_needed_count = sum(1 for it in all_items if it.recommended_order_qty > 0)

    active_name = (
        eval_res.candidate_model.name
        if eval_res.active_model_selected == "candidate"
        else eval_res.baseline_model.name
    )

    return ProductForecastListResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        as_of_date=as_of_date or datetime.now(timezone.utc).date(),
        latest_pos_sale_date=eval_res.latest_pos_sale_date,
        data_lag_days=eval_res.data_lag_days,
        is_stale_data=eval_res.is_stale_data,
        any_branch_stale=eval_res.any_branch_stale,
        any_branch_missing_history=eval_res.any_branch_missing_history,
        active_branch_count=eval_res.active_branch_count,
        fresh_branch_count=eval_res.fresh_branch_count,
        stale_branch_count=eval_res.stale_branch_count,
        missing_history_branch_count=eval_res.missing_history_branch_count,
        branch_freshness=eval_res.branch_freshness,
        stale_data_warning=eval_res.stale_data_warning,
        replenishment_paused=eval_res.is_stale_data,
        active_model_name=active_name,
        model_beats_baseline=eval_res.beats_baseline,
        page=safe_page,
        page_size=page_size,
        total=total,
        total_pages=total_pages,
        historical_count=historical_count,
        insufficient_history_count=insufficient_count,
        reorder_needed_count=reorder_needed_count,
        items=page_items,
    )


@router.get("/evaluation", response_model=ForecastEvaluationResponse)
def get_forecast_evaluation(
    branch_id: Optional[str] = Query(default=None),
    holdout_days: int = Query(default=7, ge=3, le=30),
    as_of_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("forecasts:read", "suggestions:view", "alerts:view")
    ),
    db: Session = Depends(get_db),
) -> ForecastEvaluationResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    return evaluate_forecast_models(
        db,
        branch_id=scoped_branch_id,
        business_id=biz_id,
        as_of_date=as_of_date,
        holdout_days=holdout_days,
    )


@router.get("/products/{branch_id}/{product_id}/detail", response_model=ProductForecastDetailResponse)
def get_product_forecast_detail_route(
    branch_id: str,
    product_id: int,
    as_of_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("forecasts:read", "suggestions:view", "alerts:view")
    ),
    db: Session = Depends(get_db),
) -> ProductForecastDetailResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    if scoped_branch_id is None:
        scoped_branch_id = branch_id
    detail = get_product_forecast_detail(
        db,
        branch_id=scoped_branch_id,
        product_id=product_id,
        business_id=biz_id,
        as_of_date=as_of_date,
    )
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail="Product forecast detail not found for this branch and SKU",
        )
    if not has_permission(Role(current_user.role), "products:view_cost"):
        detail.forecast.unit_cost = None
        detail.forecast.estimated_purchase_cost = None
    return detail


@router.get("/excess", response_model=ExcessInventoryResponse)
def get_excess_inventory(
    branch_id: Optional[str] = Query(default=None),
    as_of_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("inventory:read", "forecasts:read")
    ),
    db: Session = Depends(get_db),
) -> ExcessInventoryResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")
    # Generate workspace-wide forecasts so excess at one branch can match deficits at peer branches
    all_forecasts, _ = generate_product_forecasts(
        db,
        branch_id=None,
        business_id=biz_id,
        as_of_date=as_of_date,
    )
    return detect_excess_inventory(
        db,
        forecasts=all_forecasts,
        business_id=biz_id,
        branch_id=scoped_branch_id,
        include_cost=include_cost,
        as_of_date=as_of_date,
    )


@router.get("/model-info", response_model=ModelInfoResponse)
def get_forecast_model_info(
    current_user: User = Depends(
        require_any_permission("forecasts:read", "suggestions:view")
    ),
) -> ModelInfoResponse:
    biz_id = require_business_scope(current_user)
    payload = get_model_info_payload(business_id=biz_id)
    return ModelInfoResponse(**payload)


@router.post("/retrain", response_model=RetrainModelResponse)
def retrain_workspace_forecast_model(
    current_user: User = Depends(require_permission("forecasts:retrain")),
    db: Session = Depends(get_db),
) -> RetrainModelResponse:
    biz_id = require_business_scope(current_user)
    ref_date = datetime.now(timezone.utc).date()
    ctx = _build_shared_context(
        db, branch_id=None, business_id=biz_id, as_of_date=ref_date
    )
    res = retrain_workspace_ml_model(
        db,
        business_id=biz_id,
        festival_window_dates=_upcoming_or_recent_festival_window_dates(ctx.festivals),
        upcoming_festival_dates=_upcoming_festival_dates(ctx.festivals),
    )
    return RetrainModelResponse(**res)


@router.get("/branch-summary", response_model=BranchIntelligenceSummaryResponse)
def get_branch_intelligence_summary(
    branch_id: Optional[str] = Query(default=None),
    as_of_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("forecasts:read", "inventory:read")
    ),
    db: Session = Depends(get_db),
) -> BranchIntelligenceSummaryResponse:
    biz_id = require_business_scope(current_user)
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    include_cost = has_permission(Role(current_user.role), "inventory:view_cost")

    all_forecasts, _ = generate_product_forecasts(
        db, branch_id=None, business_id=biz_id, as_of_date=as_of_date
    )
    excess_res = detect_excess_inventory(
        db,
        forecasts=all_forecasts,
        business_id=biz_id,
        branch_id=scoped_branch_id,
        include_cost=include_cost,
        as_of_date=as_of_date,
    )
    excess_by_branch: Dict[str, tuple[int, int]] = {}
    for ex in excess_res.items:
        cnt, units = excess_by_branch.get(ex.branch_id, (0, 0))
        excess_by_branch[ex.branch_id] = (cnt + 1, units + ex.excess_quantity)

    scoped_forecasts = (
        [f for f in all_forecasts if f.branch_id == scoped_branch_id]
        if scoped_branch_id
        else all_forecasts
    )
    grouped: Dict[str, dict] = {}
    for f in scoped_forecasts:
        b = grouped.setdefault(
            f.branch_id,
            {
                "branch_id": f.branch_id,
                "branch_code": f.branch_code,
                "branch_name": f.branch_name,
                "sku_count": 0,
                "total_stock_units": 0,
                "stock_value": 0.0,
                "low_stock_count": 0,
                "out_of_stock_count": 0,
                "expected_7d_demand": 0.0,
                "expected_30d_demand": 0.0,
                "recommended_order_units": 0,
            },
        )
        b["sku_count"] += 1
        b["total_stock_units"] += f.current_stock
        if include_cost and f.unit_cost is not None:
            b["stock_value"] += f.current_stock * f.unit_cost
        if f.current_stock == 0:
            b["out_of_stock_count"] += 1
        elif f.current_stock <= max(f.minimum_stock_level, f.reorder_level):
            b["low_stock_count"] += 1
        b["expected_7d_demand"] += f.expected_7d_demand
        b["expected_30d_demand"] += f.expected_30d_demand
        b["recommended_order_units"] += f.recommended_order_qty

    items = []
    for b_id, row in sorted(grouped.items(), key=lambda kv: kv[1]["branch_code"]):
        ex_cnt, ex_units = excess_by_branch.get(b_id, (0, 0))
        items.append(
            BranchIntelligenceSummaryItemOut(
                branch_id=row["branch_id"],
                branch_code=row["branch_code"],
                branch_name=row["branch_name"],
                sku_count=row["sku_count"],
                total_stock_units=row["total_stock_units"],
                stock_value=round(row["stock_value"], 2) if include_cost else None,
                low_stock_count=row["low_stock_count"],
                out_of_stock_count=row["out_of_stock_count"],
                excess_stock_count=ex_cnt,
                excess_units=ex_units,
                expected_7d_demand=round(row["expected_7d_demand"], 1),
                expected_30d_demand=round(row["expected_30d_demand"], 1),
                recommended_order_units=row["recommended_order_units"],
            )
        )

    return BranchIntelligenceSummaryResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        as_of_date=as_of_date or datetime.now(timezone.utc).date(),
        items=items,
    )
