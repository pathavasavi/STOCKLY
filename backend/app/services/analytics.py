import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import (
    Branch,
    BranchInventory,
    PosBill,
    PosBillItem,
    Product,
)
from app.schemas.analytics import (
    AnalyticsBillItemOut,
    AnalyticsBillOut,
    AnalyticsBillsResponse,
    BranchComparisonItemOut,
    CategorySalesItemOut,
    LiveInventoryKpisOut,
    PeriodWindowOut,
    ProductSalesItemOut,
    ProductSalesListResponse,
    SalesMetricsOut,
    SalesTrendPointOut,
)


@dataclass(frozen=True)
class ResolvedDateWindow:
    start_date: date
    end_date: date
    prev_start_date: date
    prev_end_date: date
    start_dt: datetime
    end_dt: datetime
    prev_start_dt: datetime
    prev_end_dt: datetime
    label: str
    previous_label: str
    days_count: int


def safe_pct_change(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return 0.0 if current == 0 else None
    return round(((current - previous) / abs(previous)) * 100.0, 1)


def _to_utc_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)


def _to_utc_end_exclusive(d: date) -> datetime:
    nxt = d + timedelta(days=1)
    return datetime(nxt.year, nxt.month, nxt.day, 0, 0, 0, tzinfo=timezone.utc)


def resolve_date_window(
    *,
    date_range: str = "30d",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    compare_mode: str = "previous_period",
) -> ResolvedDateWindow:
    today = datetime.now(timezone.utc).date()

    if start_date is not None or end_date is not None:
        if start_date is None or end_date is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Both start_date and end_date are required for custom date range",
            )
        if start_date > end_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="start_date cannot be after end_date",
            )
        cur_start, cur_end = start_date, end_date
        label = f"{cur_start.isoformat()} to {cur_end.isoformat()}"
    elif date_range == "7d":
        cur_end = today
        cur_start = today - timedelta(days=6)
        label = "Last 7 Days"
    elif date_range == "30d":
        cur_end = today
        cur_start = today - timedelta(days=29)
        label = "Last 30 Days"
    elif date_range == "90d":
        cur_end = today
        cur_start = today - timedelta(days=89)
        label = "Last 90 Days"
    elif date_range == "ytd":
        cur_end = today
        cur_start = date(today.year, 1, 1)
        label = "Year to Date"
    elif date_range == "this_week":
        cur_end = today
        cur_start = today - timedelta(days=today.weekday())
        label = "This Week"
        compare_mode = "previous_week"
    elif date_range == "this_month":
        cur_end = today
        cur_start = date(today.year, today.month, 1)
        label = "This Month"
        compare_mode = "previous_month"
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported date_range '{date_range}'",
        )

    days_count = (cur_end - cur_start).days + 1

    if compare_mode == "previous_week":
        cur_monday = cur_start - timedelta(days=cur_start.weekday())
        prev_start = cur_monday - timedelta(days=7)
        prev_end = cur_monday - timedelta(days=1)
        previous_label = "Previous Week"
    elif compare_mode == "previous_month":
        first_of_month = date(cur_start.year, cur_start.month, 1)
        prev_end = first_of_month - timedelta(days=1)
        prev_start = date(prev_end.year, prev_end.month, 1)
        previous_label = "Previous Month"
    else:
        prev_end = cur_start - timedelta(days=1)
        prev_start = prev_end - timedelta(days=days_count - 1)
        previous_label = f"Prev {days_count}d"

    return ResolvedDateWindow(
        start_date=cur_start,
        end_date=cur_end,
        prev_start_date=prev_start,
        prev_end_date=prev_end,
        start_dt=_to_utc_start(cur_start),
        end_dt=_to_utc_end_exclusive(cur_end),
        prev_start_dt=_to_utc_start(prev_start),
        prev_end_dt=_to_utc_end_exclusive(prev_end),
        label=label,
        previous_label=previous_label,
        days_count=days_count,
    )


def to_period_out(w: ResolvedDateWindow) -> PeriodWindowOut:
    return PeriodWindowOut(
        start_date=w.start_date.isoformat(),
        end_date=w.end_date.isoformat(),
        previous_start_date=w.prev_start_date.isoformat(),
        previous_end_date=w.prev_end_date.isoformat(),
        label=w.label,
        previous_label=w.previous_label,
    )


def _completed_bill_filters(
    start_dt: datetime,
    end_dt: datetime,
    branch_id: Optional[str],
    business_id: Optional[int] = None,
):
    filters = [
        PosBill.created_at >= start_dt,
        PosBill.created_at < end_dt,
        func.lower(PosBill.status).notin_(["cancelled", "voided"]),
    ]
    if branch_id:
        filters.append(PosBill.branch_id == branch_id)
    elif business_id is not None:
        filters.append(
            PosBill.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )
    return filters


def _item_net_sales_expr():
    return func.coalesce(
        PosBillItem.net_sales_amount,
        PosBillItem.line_total - PosBillItem.discount_amount,
    )


def _item_category_expr():
    return func.coalesce(PosBillItem.category, Product.category, "Uncategorized")


def _item_cost_unit_expr():
    return func.coalesce(PosBillItem.cost_price_at_sale, Product.cost_price)


def _product_join_cond(business_id: Optional[int] = None):
    if business_id is None:
        return or_(
            Product.id == PosBillItem.product_id,
            and_(
                PosBillItem.product_id.is_(None),
                func.lower(Product.sku) == func.lower(PosBillItem.sku),
            ),
        )
    return or_(
        and_(
            Product.id == PosBillItem.product_id,
            Product.business_id == business_id,
        ),
        and_(
            PosBillItem.product_id.is_(None),
            func.lower(Product.sku) == func.lower(PosBillItem.sku),
            Product.business_id == business_id,
        ),
    )


def _item_filter_clauses(
    product_id: Optional[int],
    category: Optional[str],
):
    clauses = []
    if product_id is not None:
        clauses.append(
            or_(
                PosBillItem.product_id == product_id,
                Product.id == product_id,
            )
        )
    if category and category != "All":
        clauses.append(_item_category_expr() == category)
    return clauses


def _determine_profit_basis(
    total_items: int,
    estimated_items: int,
    missing_cost_items: int,
) -> str:
    if total_items == 0:
        return "no_sales"
    if missing_cost_items > 0:
        return "partial"
    if estimated_items > 0:
        return "estimated"
    return "exact"


def query_period_metrics(
    db: Session,
    *,
    start_dt: datetime,
    end_dt: datetime,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
) -> Tuple[SalesMetricsOut, str, int, int]:
    bill_filters = _completed_bill_filters(start_dt, end_dt, branch_id, business_id)
    item_filters = _item_filter_clauses(product_id, category)

    net_expr = _item_net_sales_expr()
    cost_unit_expr = _item_cost_unit_expr()
    cogs_expr = func.coalesce(cost_unit_expr, 0) * PosBillItem.quantity

    item_row = db.execute(
        select(
            func.count(PosBillItem.id).label("item_rows"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(cogs_expr), 0).label("total_cogs"),
            func.coalesce(func.sum(net_expr), 0).label("item_net_sales"),
            func.coalesce(func.sum(PosBillItem.tax_amount), 0).label("item_tax"),
            func.coalesce(func.sum(PosBillItem.discount_amount), 0).label("item_discount"),
            func.count(func.distinct(PosBillItem.bill_id)).label("distinct_bills"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_not(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("estimated_items"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_cost_items"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
    ).one()

    total_item_rows = int(item_row.item_rows or 0)
    units_sold = int(item_row.units_sold or 0)
    total_cogs = float(item_row.total_cogs or 0.0)
    estimated_items = int(item_row.estimated_items or 0)
    missing_cost_items = int(item_row.missing_cost_items or 0)

    if item_filters:
        # Filtered by product or category: aggregate directly on matching items (no double-counting)
        net_sales = round(float(item_row.item_net_sales or 0.0), 2)
        total_tax = round(float(item_row.item_tax or 0.0), 2)
        total_discount = round(float(item_row.item_discount or 0.0), 2)
        total_revenue = round(net_sales + total_tax, 2)
        total_orders = int(item_row.distinct_bills or 0)
    else:
        # Unfiltered: aggregate bill headers directly so bill discounts/taxes are exact without item join duplication
        bill_row = db.execute(
            select(
                func.count(PosBill.id).label("bills_count"),
                func.coalesce(
                    func.sum(PosBill.subtotal - PosBill.discount_amount), 0
                ).label("net_sales"),
                func.coalesce(func.sum(PosBill.total_amount), 0).label("total_revenue"),
                func.coalesce(func.sum(PosBill.discount_amount), 0).label("total_discount"),
                func.coalesce(func.sum(PosBill.tax_amount), 0).label("total_tax"),
            ).where(*bill_filters)
        ).one()
        total_orders = int(bill_row.bills_count or 0)
        net_sales = round(float(bill_row.net_sales or 0.0), 2)
        total_revenue = round(float(bill_row.total_revenue or 0.0), 2)
        total_discount = round(float(bill_row.total_discount or 0.0), 2)
        total_tax = round(float(bill_row.total_tax or 0.0), 2)

    gross_profit = round(net_sales - total_cogs, 2) if total_orders > 0 else 0.0
    gross_margin_pct = (
        round((gross_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0
    )
    avg_bill_value = (
        round(net_sales / total_orders, 2) if total_orders > 0 else 0.0
    )

    profit_basis = _determine_profit_basis(
        total_item_rows, estimated_items, missing_cost_items
    )

    return (
        SalesMetricsOut(
            net_sales=net_sales,
            total_revenue=total_revenue,
            gross_profit=gross_profit,
            gross_margin_pct=gross_margin_pct,
            total_orders=total_orders,
            average_bill_value=avg_bill_value,
            total_units_sold=units_sold,
            total_discount=total_discount,
            total_tax=total_tax,
        ),
        profit_basis,
        estimated_items,
        missing_cost_items,
    )


def query_live_inventory_kpis(
    db: Session,
    *,
    branch_id: Optional[str],
    business_id: Optional[int] = None,
) -> LiveInventoryKpisOut:
    stmt = (
        select(
            func.coalesce(
                func.sum(BranchInventory.available_quantity * Product.cost_price), 0
            ).label("inv_value"),
            func.count(func.distinct(BranchInventory.product_id)).label("active_skus"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                BranchInventory.available_quantity > 0,
                                BranchInventory.available_quantity
                                <= case(
                                    (
                                        BranchInventory.minimum_stock_level
                                        >= BranchInventory.reorder_level,
                                        BranchInventory.minimum_stock_level,
                                    ),
                                    else_=BranchInventory.reorder_level,
                                ),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("low_stock_count"),
            func.coalesce(
                func.sum(
                    case((BranchInventory.available_quantity == 0, 1), else_=0)
                ),
                0,
            ).label("out_of_stock_count"),
        )
        .select_from(BranchInventory)
        .join(Product, Product.id == BranchInventory.product_id)
        .where(Product.status == "active")
    )
    if branch_id:
        stmt = stmt.where(BranchInventory.branch_id == branch_id)
    if business_id is not None:
        stmt = stmt.where(
            Product.business_id == business_id,
            BranchInventory.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            ),
        )

    row = db.execute(stmt).one()
    return LiveInventoryKpisOut(
        inventory_value=round(float(row.inv_value or 0.0), 2),
        active_skus=int(row.active_skus or 0),
        low_stock_count=int(row.low_stock_count or 0),
        out_of_stock_count=int(row.out_of_stock_count or 0),
    )


def query_sales_trend(
    db: Session,
    *,
    window: ResolvedDateWindow,
    interval: str = "day",
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
) -> Tuple[List[SalesTrendPointOut], str]:
    bill_filters = _completed_bill_filters(window.start_dt, window.end_dt, branch_id, business_id)
    item_filters = _item_filter_clauses(product_id, category)

    dialect_name = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect_name == "sqlite":
        if interval == "month":
            bucket_expr = func.strftime("%Y-%m-01", PosBill.created_at)
        elif interval == "week":
            bucket_expr = func.date(PosBill.created_at, "weekday 0", "-6 days")
        else:
            bucket_expr = func.date(PosBill.created_at)
    else:
        bucket_expr = func.date_trunc(interval, PosBill.created_at)
    net_expr = _item_net_sales_expr()
    cost_unit_expr = _item_cost_unit_expr()

    # Target per bucket scaled from branch monthly_target
    branches_stmt = select(func.coalesce(func.sum(Branch.monthly_target), 0))
    if branch_id:
        branches_stmt = branches_stmt.where(Branch.id == branch_id)
    elif business_id is not None:
        branches_stmt = branches_stmt.where(Branch.business_id == business_id)
    monthly_target = float(db.scalar(branches_stmt) or 0.0)
    if interval == "month":
        bucket_target = round(monthly_target, 2)
    elif interval == "week":
        bucket_target = round(monthly_target / 4.3, 2)
    else:
        bucket_target = round(monthly_target / 30.0, 2)

    # Item-level COGS & units per bucket
    item_rows = db.execute(
        select(
            bucket_expr.label("bucket"),
            func.count(PosBillItem.id).label("item_rows"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(func.coalesce(cost_unit_expr, 0) * PosBillItem.quantity), 0).label(
                "cogs"
            ),
            func.coalesce(func.sum(net_expr), 0).label("item_net_sales"),
            func.coalesce(func.sum(PosBillItem.tax_amount), 0).label("item_tax"),
            func.count(func.distinct(PosBillItem.bill_id)).label("distinct_bills"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_not(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("estimated_items"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_cost_items"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
        .group_by(bucket_expr)
        .order_by(bucket_expr.asc())
    ).all()

    def _parse_bucket_dt(val: Any) -> datetime:
        if isinstance(val, datetime):
            return val
        if isinstance(val, date):
            return datetime(val.year, val.month, val.day, tzinfo=timezone.utc)
        return datetime.fromisoformat(str(val)[:10]).replace(tzinfo=timezone.utc)

    bill_map: Dict[datetime, Tuple[int, float, float]] = {}
    if not item_filters:
        bill_rows = db.execute(
            select(
                bucket_expr.label("bucket"),
                func.count(PosBill.id).label("orders"),
                func.coalesce(
                    func.sum(PosBill.subtotal - PosBill.discount_amount), 0
                ).label("net_sales"),
                func.coalesce(func.sum(PosBill.total_amount), 0).label("total_revenue"),
            )
            .where(*bill_filters)
            .group_by(bucket_expr)
            .order_by(bucket_expr.asc())
        ).all()
        for r in bill_rows:
            bill_map[_parse_bucket_dt(r.bucket)] = (
                int(r.orders or 0),
                float(r.net_sales or 0.0),
                float(r.total_revenue or 0.0),
            )

    total_item_rows = 0
    total_estimated = 0
    total_missing = 0
    points: List[SalesTrendPointOut] = []

    for r in item_rows:
        b_dt: datetime = _parse_bucket_dt(r.bucket)
        total_item_rows += int(r.item_rows or 0)
        total_estimated += int(r.estimated_items or 0)
        total_missing += int(r.missing_cost_items or 0)
        cogs = float(r.cogs or 0.0)

        if item_filters:
            orders = int(r.distinct_bills or 0)
            net_sales = round(float(r.item_net_sales or 0.0), 2)
            total_rev = round(net_sales + float(r.item_tax or 0.0), 2)
        else:
            orders, net_sales, total_rev = bill_map.get(b_dt, (0, 0.0, 0.0))
            net_sales = round(net_sales, 2)
            total_rev = round(total_rev, 2)

        if interval == "month":
            lbl = b_dt.strftime("%b %Y")
        elif interval == "week":
            lbl = f"Wk {b_dt.strftime('%d %b')}"
        else:
            lbl = b_dt.strftime("%d %b")

        points.append(
            SalesTrendPointOut(
                bucket=b_dt.date().isoformat(),
                label=lbl,
                net_sales=net_sales,
                total_revenue=total_rev,
                gross_profit=round(net_sales - cogs, 2),
                orders=orders,
                units_sold=int(r.units_sold or 0),
                target=bucket_target,
            )
        )

    profit_basis = _determine_profit_basis(
        total_item_rows, total_estimated, total_missing
    )
    return points, profit_basis


def query_branch_comparison(
    db: Session,
    *,
    window: ResolvedDateWindow,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
) -> Tuple[List[BranchComparisonItemOut], str]:
    branch_stmt = select(Branch).order_by(Branch.code.asc())
    if branch_id:
        branch_stmt = branch_stmt.where(Branch.id == branch_id)
    elif business_id is not None:
        branch_stmt = branch_stmt.where(Branch.business_id == business_id)
    branches = list(db.scalars(branch_stmt).all())

    bill_filters = _completed_bill_filters(window.start_dt, window.end_dt, branch_id, business_id)
    item_filters = _item_filter_clauses(product_id, category)
    net_expr = _item_net_sales_expr()
    cost_unit_expr = _item_cost_unit_expr()

    # Best-selling product per branch using ROW_NUMBER window function in SQL
    prod_agg_subq = (
        select(
            PosBill.branch_id.label("branch_id"),
            PosBillItem.sku.label("sku"),
            PosBillItem.product_name.label("product_name"),
            func.sum(net_expr).label("prod_net_sales"),
            func.sum(PosBillItem.quantity).label("prod_units"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
        .group_by(PosBill.branch_id, PosBillItem.sku, PosBillItem.product_name)
        .subquery()
    )

    ranked_subq = select(
        prod_agg_subq.c.branch_id,
        prod_agg_subq.c.sku,
        prod_agg_subq.c.product_name,
        func.row_number()
        .over(
            partition_by=prod_agg_subq.c.branch_id,
            order_by=(
                desc(prod_agg_subq.c.prod_net_sales),
                desc(prod_agg_subq.c.prod_units),
            ),
        )
        .label("rn"),
    ).subquery()

    best_rows = db.execute(
        select(
            ranked_subq.c.branch_id,
            ranked_subq.c.sku,
            ranked_subq.c.product_name,
        ).where(ranked_subq.c.rn == 1)
    ).all()
    best_by_branch = {r.branch_id: (r.product_name, r.sku) for r in best_rows}

    # Per-branch item aggregates
    item_rows = db.execute(
        select(
            PosBill.branch_id.label("branch_id"),
            func.count(PosBillItem.id).label("item_rows"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("units_sold"),
            func.coalesce(
                func.sum(func.coalesce(cost_unit_expr, 0) * PosBillItem.quantity), 0
            ).label("cogs"),
            func.coalesce(func.sum(net_expr), 0).label("item_net_sales"),
            func.coalesce(func.sum(PosBillItem.tax_amount), 0).label("item_tax"),
            func.count(func.distinct(PosBillItem.bill_id)).label("distinct_bills"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_not(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("estimated_items"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_cost_items"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
        .group_by(PosBill.branch_id)
    ).all()
    item_map = {r.branch_id: r for r in item_rows}

    bill_map = {}
    if not item_filters:
        bill_rows = db.execute(
            select(
                PosBill.branch_id.label("branch_id"),
                func.count(PosBill.id).label("orders"),
                func.coalesce(
                    func.sum(PosBill.subtotal - PosBill.discount_amount), 0
                ).label("net_sales"),
                func.coalesce(func.sum(PosBill.total_amount), 0).label("total_revenue"),
            )
            .where(*bill_filters)
            .group_by(PosBill.branch_id)
        ).all()
        bill_map = {r.branch_id: r for r in bill_rows}

    period_scale = window.days_count / 30.0
    total_item_rows = 0
    total_estimated = 0
    total_missing = 0
    results: List[BranchComparisonItemOut] = []

    for br in branches:
        ir = item_map.get(br.id)
        b_item_rows = int(ir.item_rows or 0) if ir else 0
        b_est = int(ir.estimated_items or 0) if ir else 0
        b_miss = int(ir.missing_cost_items or 0) if ir else 0
        total_item_rows += b_item_rows
        total_estimated += b_est
        total_missing += b_miss

        units_sold = int(ir.units_sold or 0) if ir else 0
        cogs = float(ir.cogs or 0.0) if ir else 0.0

        if item_filters:
            orders = int(ir.distinct_bills or 0) if ir else 0
            net_sales = round(float(ir.item_net_sales or 0.0), 2) if ir else 0.0
            total_rev = (
                round(net_sales + float(ir.item_tax or 0.0), 2) if ir else 0.0
            )
        else:
            br_bill = bill_map.get(br.id)
            orders = int(br_bill.orders or 0) if br_bill else 0
            net_sales = round(float(br_bill.net_sales or 0.0), 2) if br_bill else 0.0
            total_rev = (
                round(float(br_bill.total_revenue or 0.0), 2) if br_bill else 0.0
            )

        gross_profit = round(net_sales - cogs, 2) if orders > 0 else 0.0
        gross_margin_pct = (
            round((gross_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0
        )
        avg_bill = round(net_sales / orders, 2) if orders > 0 else 0.0
        target_sales = round(br.monthly_target * period_scale, 2)
        attainment_pct = (
            round((net_sales / target_sales) * 100.0, 1) if target_sales > 0 else 0.0
        )
        best_prod, best_sku = best_by_branch.get(br.id, (None, None))

        results.append(
            BranchComparisonItemOut(
                branch_id=br.id,
                code=br.code,
                name=br.name,
                city=br.city,
                manager_name=br.manager_name,
                status=br.status,
                net_sales=net_sales,
                total_revenue=total_rev,
                gross_profit=gross_profit,
                gross_margin_pct=gross_margin_pct,
                orders_count=orders,
                average_bill_value=avg_bill,
                units_sold=units_sold,
                target_sales=target_sales,
                attainment_pct=attainment_pct,
                best_selling_product=best_prod,
                best_selling_sku=best_sku,
                profit_basis=_determine_profit_basis(b_item_rows, b_est, b_miss),
            )
        )

    results.sort(key=lambda r: r.net_sales, reverse=True)
    return results, _determine_profit_basis(
        total_item_rows, total_estimated, total_missing
    )


def query_product_sales(
    db: Session,
    *,
    window: ResolvedDateWindow,
    scope: str,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "revenue",
    page: int = 1,
    page_size: int = 20,
) -> ProductSalesListResponse:
    bill_filters = _completed_bill_filters(window.start_dt, window.end_dt, branch_id, business_id)
    item_filters = _item_filter_clauses(product_id, category)
    if search and search.strip():
        q = f"%{search.strip()}%"
        item_filters.append(
            or_(
                PosBillItem.product_name.ilike(q),
                PosBillItem.sku.ilike(q),
                _item_category_expr().ilike(q),
            )
        )

    net_expr = _item_net_sales_expr()
    cat_expr = _item_category_expr()
    cost_unit_expr = _item_cost_unit_expr()
    cogs_expr = func.coalesce(cost_unit_expr, 0) * PosBillItem.quantity

    rows = db.execute(
        select(
            func.max(func.coalesce(PosBillItem.product_id, Product.id)).label(
                "product_id"
            ),
            func.upper(PosBillItem.sku).label("sku"),
            func.max(PosBillItem.product_name).label("product_name"),
            func.max(cat_expr).label("category"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(net_expr), 0).label("net_sales"),
            func.coalesce(func.sum(cogs_expr), 0).label("cogs"),
            func.count(func.distinct(PosBillItem.bill_id)).label("bills_count"),
            func.count(PosBillItem.id).label("item_rows"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_not(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("estimated_items"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_cost_items"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
        .group_by(func.upper(PosBillItem.sku))
    ).all()

    # Stock levels per product_id in scope
    inv_stmt = select(
        BranchInventory.product_id,
        func.coalesce(func.sum(BranchInventory.available_quantity), 0).label("avail"),
        func.coalesce(func.sum(BranchInventory.reorder_level), 0).label("reorder"),
    ).group_by(BranchInventory.product_id)
    if branch_id:
        inv_stmt = inv_stmt.where(BranchInventory.branch_id == branch_id)
    elif business_id is not None:
        inv_stmt = inv_stmt.where(
            BranchInventory.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )
    stock_by_prod = {
        int(row.product_id): (int(row.avail or 0), int(row.reorder or 0))
        for row in db.execute(inv_stmt).all()
    }

    total_item_rows = 0
    total_estimated = 0
    total_missing = 0
    items: List[ProductSalesItemOut] = []

    for r in rows:
        ir = int(r.item_rows or 0)
        est = int(r.estimated_items or 0)
        miss = int(r.missing_cost_items or 0)
        total_item_rows += ir
        total_estimated += est
        total_missing += miss

        units = int(r.units_sold or 0)
        net_sales = round(float(r.net_sales or 0.0), 2)
        cogs = round(float(r.cogs or 0.0), 2)
        gross_profit = round(net_sales - cogs, 2)
        margin_pct = round((gross_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0
        avg_price = round(net_sales / units, 2) if units > 0 else 0.0
        avail_qty, reorder_lvl = stock_by_prod.get(int(r.product_id), (0, 0)) if r.product_id else (0, 0)

        items.append(
            ProductSalesItemOut(
                product_id=r.product_id,
                sku=r.sku,
                product_name=r.product_name,
                category=r.category or "Uncategorized",
                units_sold=units,
                net_sales=net_sales,
                cogs=cogs,
                gross_profit=gross_profit,
                gross_margin_pct=margin_pct,
                avg_selling_price=avg_price,
                bills_count=int(r.bills_count or 0),
                available_stock=avail_qty,
                reorder_level=reorder_lvl,
                profit_is_estimated=(est > 0 or miss > 0),
            )
        )

    if sort_by == "quantity":
        items.sort(key=lambda x: x.units_sold, reverse=True)
    elif sort_by == "profit":
        items.sort(key=lambda x: x.gross_profit, reverse=True)
    elif sort_by == "margin":
        items.sort(key=lambda x: x.gross_margin_pct, reverse=True)
    else:
        items.sort(key=lambda x: x.net_sales, reverse=True)

    total = len(items)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size

    return ProductSalesListResponse(
        scope=scope,
        items=items[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        profit_basis=_determine_profit_basis(
            total_item_rows, total_estimated, total_missing
        ),
    )


def query_category_sales(
    db: Session,
    *,
    window: ResolvedDateWindow,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
) -> Tuple[List[CategorySalesItemOut], float, str]:
    bill_filters = _completed_bill_filters(window.start_dt, window.end_dt, branch_id, business_id)
    item_filters = _item_filter_clauses(product_id, category)

    net_expr = _item_net_sales_expr()
    cat_expr = _item_category_expr()
    cost_unit_expr = _item_cost_unit_expr()
    cogs_expr = func.coalesce(cost_unit_expr, 0) * PosBillItem.quantity

    rows = db.execute(
        select(
            cat_expr.label("category"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("units_sold"),
            func.coalesce(func.sum(net_expr), 0).label("net_sales"),
            func.coalesce(func.sum(cogs_expr), 0).label("cogs"),
            func.count(func.distinct(PosBillItem.bill_id)).label("bills_count"),
            func.count(PosBillItem.id).label("item_rows"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_not(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("estimated_items"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                PosBillItem.cost_price_at_sale.is_(None),
                                Product.cost_price.is_(None),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("missing_cost_items"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .outerjoin(Product, _product_join_cond(business_id))
        .where(*bill_filters, *item_filters)
        .group_by(cat_expr)
        .order_by(desc(func.sum(net_expr)))
    ).all()

    total_net_sales = round(sum(float(r.net_sales or 0.0) for r in rows), 2)
    total_item_rows = 0
    total_estimated = 0
    total_missing = 0
    items: List[CategorySalesItemOut] = []

    for r in rows:
        ir = int(r.item_rows or 0)
        est = int(r.estimated_items or 0)
        miss = int(r.missing_cost_items or 0)
        total_item_rows += ir
        total_estimated += est
        total_missing += miss

        net_sales = round(float(r.net_sales or 0.0), 2)
        cogs = round(float(r.cogs or 0.0), 2)
        gross_profit = round(net_sales - cogs, 2)
        margin_pct = round((gross_profit / net_sales) * 100.0, 1) if net_sales > 0 else 0.0
        share_pct = (
            round((net_sales / total_net_sales) * 100.0, 1)
            if total_net_sales > 0
            else 0.0
        )

        items.append(
            CategorySalesItemOut(
                category=r.category or "Uncategorized",
                units_sold=int(r.units_sold or 0),
                net_sales=net_sales,
                gross_profit=gross_profit,
                gross_margin_pct=margin_pct,
                share_pct=share_pct,
                bills_count=int(r.bills_count or 0),
                profit_is_estimated=(est > 0 or miss > 0),
            )
        )

    return (
        items,
        total_net_sales,
        _determine_profit_basis(total_item_rows, total_estimated, total_missing),
    )


def query_recent_bills(
    db: Session,
    *,
    window: ResolvedDateWindow,
    scope: str,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    product_id: Optional[int] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    include_cancelled: bool = False,
    page: int = 1,
    page_size: int = 10,
) -> AnalyticsBillsResponse:
    stmt = (
        select(PosBill)
        .options(
            joinedload(PosBill.branch),
            joinedload(PosBill.items).joinedload(PosBillItem.product),
        )
        .where(
            PosBill.created_at >= window.start_dt,
            PosBill.created_at < window.end_dt,
        )
    )
    if not include_cancelled:
        stmt = stmt.where(func.lower(PosBill.status).notin_(["cancelled", "voided"]))
    if branch_id:
        stmt = stmt.where(PosBill.branch_id == branch_id)
    elif business_id is not None:
        stmt = stmt.where(
            PosBill.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                PosBill.bill_number.ilike(q),
                PosBill.customer_name.ilike(q),
                PosBill.cashier_name.ilike(q),
            )
        )
    if product_id is not None or (category and category != "All"):
        item_sub = (
            select(PosBillItem.bill_id)
            .outerjoin(Product, _product_join_cond(business_id))
            .where(*_item_filter_clauses(product_id, category))
        )
        stmt = stmt.where(PosBill.id.in_(item_sub))

    count_subq = stmt.with_only_columns(PosBill.id).order_by(None).subquery()
    total = db.scalar(select(func.count()).select_from(count_subq)) or 0
    total_pages = max(1, math.ceil(total / page_size))

    bills = list(
        db.scalars(
            stmt.order_by(desc(PosBill.created_at), desc(PosBill.id))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )

    # Preload current product costs by SKU for any legacy items lacking product_id
    missing_skus = {
        it.sku.lower()
        for b in bills
        for it in b.items
        if it.cost_price_at_sale is None and it.product is None
    }
    sku_lookup: Dict[str, Product] = {}
    if missing_skus:
        p_stmt = select(Product).where(func.lower(Product.sku).in_(missing_skus))
        if business_id is not None:
            p_stmt = p_stmt.where(Product.business_id == business_id)
        prods = db.scalars(p_stmt).all()
        sku_lookup = {p.sku.lower(): p for p in prods}

    bill_outs: List[AnalyticsBillOut] = []
    for bill in bills:
        item_outs: List[AnalyticsBillItemOut] = []
        bill_cogs = 0.0
        bill_estimated = False

        for it in bill.items:
            matched_prod = it.product or sku_lookup.get(it.sku.lower())
            cat = it.category or (matched_prod.category if matched_prod else "Uncategorized")
            net_line = (
                float(it.net_sales_amount)
                if it.net_sales_amount is not None
                else round(float(it.line_total) - float(it.discount_amount or 0.0), 2)
            )
            if it.cost_price_at_sale is not None:
                unit_cost = float(it.cost_price_at_sale)
                item_est = False
            elif matched_prod is not None:
                unit_cost = float(matched_prod.cost_price)
                item_est = True
            else:
                unit_cost = 0.0
                item_est = True

            if item_est:
                bill_estimated = True

            item_cogs = round(unit_cost * it.quantity, 2)
            bill_cogs += item_cogs
            item_profit = round(net_line - item_cogs, 2)

            item_outs.append(
                AnalyticsBillItemOut(
                    sku=it.sku,
                    product_name=it.product_name,
                    category=cat,
                    quantity=it.quantity,
                    unit_price=float(it.unit_price),
                    cost_price_at_sale=(
                        float(it.cost_price_at_sale)
                        if it.cost_price_at_sale is not None
                        else None
                    ),
                    discount_amount=float(it.discount_amount or 0.0),
                    tax_amount=float(it.tax_amount or 0.0),
                    net_sales_amount=net_line,
                    gross_profit=item_profit,
                    profit_is_estimated=item_est,
                )
            )

        bill_net = round(float(bill.subtotal) - float(bill.discount_amount or 0.0), 2)
        bill_profit = round(bill_net - bill_cogs, 2)
        bill_outs.append(
            AnalyticsBillOut(
                id=bill.id,
                bill_number=bill.bill_number,
                branch_id=bill.branch_id,
                branch_code=bill.branch.code if bill.branch else bill.branch_id,
                branch_name=bill.branch.name if bill.branch else bill.branch_id,
                cashier_name=bill.cashier_name,
                customer_name=bill.customer_name,
                payment_method=bill.payment_method,
                subtotal=float(bill.subtotal),
                discount_amount=float(bill.discount_amount or 0.0),
                tax_amount=float(bill.tax_amount),
                net_sales=bill_net,
                total_amount=float(bill.total_amount),
                gross_profit=bill_profit,
                profit_is_estimated=bill_estimated,
                status=bill.status,
                created_at=bill.created_at,
                items=item_outs,
            )
        )

    return AnalyticsBillsResponse(
        scope=scope,
        items=bill_outs,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )
