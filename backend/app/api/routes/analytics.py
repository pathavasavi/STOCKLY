from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_any_permission, resolve_branch_scope
from app.core.rbac import Role, has_permission
from app.db.session import get_db
from app.models.entities import User
from app.schemas.analytics import (
    AnalyticsBillsResponse,
    BranchComparisonResponse,
    CategorySalesResponse,
    ProductSalesListResponse,
    SalesDeltasOut,
    SalesSummaryResponse,
    SalesTrendResponse,
)
from app.services.analytics import (
    query_branch_comparison,
    query_category_sales,
    query_live_inventory_kpis,
    query_period_metrics,
    query_product_sales,
    query_recent_bills,
    query_sales_trend,
    resolve_date_window,
    safe_pct_change,
    to_period_out,
)

router = APIRouter(prefix="/api/analytics", tags=["Sales Analytics"])


@router.get("/summary", response_model=SalesSummaryResponse)
def get_sales_summary(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    compare_mode: str = Query(
        default="previous_period",
        pattern=r"^(previous_period|previous_week|previous_month)$",
    ),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> SalesSummaryResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
        compare_mode=compare_mode,
    )

    current_metrics, profit_basis, est_count, missing_count = query_period_metrics(
        db,
        start_dt=window.start_dt,
        end_dt=window.end_dt,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
    )
    previous_metrics, _, _, _ = query_period_metrics(
        db,
        start_dt=window.prev_start_dt,
        end_dt=window.prev_end_dt,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
    )
    inv_kpis = query_live_inventory_kpis(
        db,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")

    if not can_profit:
        current_metrics.gross_profit = None
        current_metrics.gross_margin_pct = None
        previous_metrics.gross_profit = None
        previous_metrics.gross_margin_pct = None
        inv_kpis.inventory_value = None

    return SalesSummaryResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        period=to_period_out(window),
        current=current_metrics,
        previous=previous_metrics,
        deltas=SalesDeltasOut(
            net_sales_pct=safe_pct_change(
                current_metrics.net_sales, previous_metrics.net_sales
            ),
            gross_profit_pct=(
                safe_pct_change(current_metrics.gross_profit, previous_metrics.gross_profit)
                if can_profit and current_metrics.gross_profit is not None and previous_metrics.gross_profit is not None
                else None
            ),
            total_orders_pct=safe_pct_change(
                current_metrics.total_orders, previous_metrics.total_orders
            ),
            average_bill_value_pct=safe_pct_change(
                current_metrics.average_bill_value, previous_metrics.average_bill_value
            ),
        ),
        profit_basis=profit_basis if can_profit else "redacted",
        estimated_items_count=est_count if can_profit else 0,
        missing_cost_items_count=missing_count if can_profit else 0,
        inventory=inv_kpis,
    )


@router.get("/trend", response_model=SalesTrendResponse)
def get_sales_trend(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    interval: str = Query(default="day", pattern=r"^(day|week|month)$"),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> SalesTrendResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
    )
    items, profit_basis = query_sales_trend(
        db,
        window=window,
        interval=interval,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    if not can_profit:
        for pt in items:
            pt.gross_profit = None
    return SalesTrendResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        interval=interval,
        profit_basis=profit_basis if can_profit else "redacted",
        items=items,
    )


@router.get("/branches", response_model=BranchComparisonResponse)
def get_branch_comparison(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> BranchComparisonResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
    )
    items, profit_basis = query_branch_comparison(
        db,
        window=window,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    if not can_profit:
        for item in items:
            item.gross_profit = None
            item.gross_margin_pct = None
            item.profit_basis = "redacted"
    return BranchComparisonResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        period=to_period_out(window),
        profit_basis=profit_basis if can_profit else "redacted",
        items=items,
    )


@router.get("/products", response_model=ProductSalesListResponse)
def get_product_sales(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(
        default="revenue", pattern=r"^(revenue|quantity|profit|margin)$"
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> ProductSalesListResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    safe_sort = sort_by if (can_profit or sort_by not in ("profit", "margin")) else "revenue"
    res = query_product_sales(
        db,
        window=window,
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
        search=search,
        sort_by=safe_sort,
        page=page,
        page_size=page_size,
    )
    if not can_profit:
        res.profit_basis = "redacted"
        for it in res.items:
            it.cogs = None
            it.gross_profit = None
            it.gross_margin_pct = None
            it.profit_is_estimated = False
    return res


@router.get("/categories", response_model=CategorySalesResponse)
def get_category_sales(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> CategorySalesResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
    )
    items, total_net_sales, profit_basis = query_category_sales(
        db,
        window=window,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    if not can_profit:
        for it in items:
            it.gross_profit = None
            it.gross_margin_pct = None
            it.profit_is_estimated = False
    return CategorySalesResponse(
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        total_net_sales=total_net_sales,
        profit_basis=profit_basis if can_profit else "redacted",
        items=items,
    )


@router.get("/bills", response_model=AnalyticsBillsResponse)
def get_completed_bills(
    branch_id: Optional[str] = Query(default=None),
    date_range: str = Query(
        default="30d",
        pattern=r"^(7d|30d|90d|ytd|this_week|this_month|custom)$",
    ),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    product_id: Optional[int] = Query(default=None, ge=1),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    include_cancelled: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    current_user: User = Depends(
        require_any_permission("sales:view_company_profit", "sales:view_branch")
    ),
    db: Session = Depends(get_db),
) -> AnalyticsBillsResponse:
    scoped_branch_id = resolve_branch_scope(branch_id, current_user, db)
    window = resolve_date_window(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
    )
    res = query_recent_bills(
        db,
        window=window,
        scope="all" if scoped_branch_id is None else scoped_branch_id,
        branch_id=scoped_branch_id,
        business_id=current_user.business_id,
        product_id=product_id,
        category=category,
        search=search,
        include_cancelled=include_cancelled,
        page=page,
        page_size=page_size,
    )
    can_profit = has_permission(Role(current_user.role), "sales:view_company_profit")
    if not can_profit:
        for bill in res.items:
            bill.gross_profit = None
            bill.profit_is_estimated = False
            for it in bill.items:
                it.cost_price_at_sale = None
                it.gross_profit = None
                it.profit_is_estimated = False
    return res
