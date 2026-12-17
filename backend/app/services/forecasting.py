from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import (
    AppSettings,
    Branch,
    BranchInventory,
    Festival,
    FestivalCategoryMapping,
    FestivalOccurrence,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    Supplier,
    SupplierProduct,
)
from app.schemas.forecasting import (
    AblationVariantSummaryOut,
    BranchPosFreshnessOut,
    CategoryEvalMetricsOut,
    DailyForecastPointOut,
    ExplanationDriverOut,
    FestivalAlertsResponse,
    FestivalDemandAlertOut,
    FestivalSummaryOut,
    ForecastEvaluationResponse,
    ForecastExplanationOut,
    HistoricalDailySaleOut,
    HorizonEvalMetricsOut,
    LearnedFestivalUpliftOut,
    ModelMetricsOut,
    ProductForecastDetailResponse,
    ProductForecastOut,
    RollingFoldMetricsOut,
    SkuEvalSampleOut,
)
from app.services.inventory_intelligence import (
    compute_safety_stock_and_rop,
    get_workspace_intelligence_settings,
    load_in_transit_transfer_map,
    load_supplier_lead_time_stats,
)
from app.services.ml_forecasting import (
    get_loaded_ml_bundle,
    predict_horizon_ml_with_shap,
)

# Confirmed / approved incoming purchase orders deduct from stock gap.
CONFIRMED_INCOMING_PO_STATUSES = (
    "Approved",
    "Partially received",
    "Submitted",
    "In Transit",
)

# Thresholds for separating insufficient-history SKUs from statistical forecasts.
MIN_HISTORY_SPAN_DAYS = 14
MIN_SALE_DAYS = 5
MIN_HISTORY_UNITS = 8

# Minimum non-festival active history required before learning festival uplift.
MIN_LEARNED_BASE_DAYS = 14
MIN_LEARNED_FEST_DAYS = 3
MIN_LEARNED_BASE_UNITS = 15
MIN_LEARNED_FEST_UNITS = 8

# POS data staleness & evaluation parameters.
STALE_POS_DATA_DAYS = 2
DEFAULT_HOLDOUT_DAYS = 7
PLANNING_EVAL_HORIZON_DAYS = 14
ROLLING_FOLD_COUNT = 4
LOOKBACK_DAYS = 400
CATASTROPHIC_WAPE_THRESHOLD_PCT = 100.0
MIN_WAPE_IMPROVEMENT_PP = 0.5
MAX_FOLD_REGRESSION_PP = 3.0


def _to_utc_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=timezone.utc)


def _to_utc_end_exclusive(d: date) -> datetime:
    nxt = d + timedelta(days=1)
    return datetime(nxt.year, nxt.month, nxt.day, 0, 0, 0, tzinfo=timezone.utc)


def _norm_cat(name: Optional[str]) -> str:
    return (name or "").strip().lower()


def festival_applies_to_branch(festival_region: str, branch: Branch) -> bool:
    reg = (festival_region or "All India").strip().lower()
    if reg in ("all india", "pan-india", "national", "all"):
        return True
    b_tokens = {
        branch.region.strip().lower(),
        *(part.strip().lower() for part in branch.city.replace(",", " ").split() if part.strip()),
    }
    # State aliases for major regions/cities in India
    city_lower = branch.city.lower()
    if "mumbai" in city_lower or "pune" in city_lower:
        b_tokens.update({"maharashtra", "west"})
    if "bengaluru" in city_lower or "bangalore" in city_lower:
        b_tokens.update({"karnataka", "south"})
    if "hyderabad" in city_lower:
        b_tokens.update({"telangana", "south"})
    if "delhi" in city_lower:
        b_tokens.update({"delhi", "ncr", "north"})
    if "kerala" in city_lower or "kochi" in city_lower:
        b_tokens.update({"kerala", "south"})

    f_tokens = {
        tok.strip().lower()
        for chunk in reg.replace("/", ",").replace("&", ",").split(",")
        for tok in chunk.split()
        if tok.strip()
    }
    return bool(b_tokens & f_tokens)


@dataclass
class EffectiveFestival:
    id: int
    business_id: Optional[int]
    code: str
    name: str
    festival_category: str
    region: str
    alert_lead_days: int
    default_uplift_pct: float
    description: Optional[str]
    is_active: bool
    occurrences: List[FestivalOccurrence]
    category_mappings: List[FestivalCategoryMapping]


def to_effective_festival(
    fest: Festival,
    business_id: Optional[int],
) -> EffectiveFestival:
    """Resolve global calendar defaults merged with per-business overrides without mutating ORM relations."""
    occ_by_year: Dict[int, FestivalOccurrence] = {}
    for o in fest.occurrences:
        if o.business_id is None:
            occ_by_year.setdefault(o.year, o)
        elif business_id is not None and o.business_id == business_id:
            occ_by_year[o.year] = o

    biz_maps = [
        m for m in fest.category_mappings
        if business_id is not None and m.business_id == business_id
    ]
    global_maps = [m for m in fest.category_mappings if m.business_id is None]
    eff_maps = biz_maps if biz_maps else global_maps

    return EffectiveFestival(
        id=fest.id,
        business_id=fest.business_id,
        code=fest.code,
        name=fest.name,
        festival_category=fest.festival_category,
        region=fest.region,
        alert_lead_days=fest.alert_lead_days,
        default_uplift_pct=fest.default_uplift_pct,
        description=fest.description,
        is_active=fest.is_active,
        occurrences=list(occ_by_year.values()),
        category_mappings=eff_maps,
    )


@dataclass
class _PosFreshnessSummary:
    as_of_date: date
    latest_pos_sale_date: Optional[date]
    data_lag_days: Optional[int]
    is_stale_data: bool
    any_branch_stale: bool
    any_branch_missing_history: bool
    stale_data_warning: Optional[str]
    active_branch_count: int
    fresh_branch_count: int
    stale_branch_count: int
    missing_history_branch_count: int
    branch_freshness: List[BranchPosFreshnessOut]
    by_branch: Dict[str, BranchPosFreshnessOut]


@dataclass
class _SharedContext:
    as_of_date: date
    effective_eval_date: date
    latest_pos_sale_date: Optional[date]
    data_lag_days: Optional[int]
    is_stale_data: bool
    stale_data_warning: Optional[str]
    freshness: _PosFreshnessSummary
    safety_cover_days: int
    inventories: List[BranchInventory]
    daily_sales: Dict[Tuple[str, int], Dict[date, int]]
    first_sale_date: Dict[Tuple[str, int], date]
    branch_active_days: Dict[str, set[date]]
    store_active_days: set[date]
    confirmed_incoming: Dict[Tuple[str, str], int]
    pending_incoming: Dict[Tuple[str, str], int]
    in_transit_transfers: Dict[Tuple[str, str], int]
    existing_draft_po: Dict[Tuple[str, str], Tuple[str, str]]
    supplier_by_product: Dict[int, SupplierProduct]
    supplier_lead_stats: Dict[int, Tuple[float, float, int]]
    intel_settings: dict
    ml_bundle: Optional[Tuple[Dict[str, Any], Any, Dict[str, Any]]]
    festivals: List[EffectiveFestival]
    learned_uplifts: Dict[Tuple[str, str, str], LearnedFestivalUpliftOut]
    learned_uplift_list: List[LearnedFestivalUpliftOut]


def _utc_sale_day_expr(db: Session):
    dialect_name = db.bind.dialect.name if db.bind is not None else "postgresql"
    if dialect_name == "postgresql":
        return func.date(func.timezone("UTC", PosBill.created_at))
    return func.date(PosBill.created_at)


def _parse_db_date(val: object) -> date:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return date.fromisoformat(str(val))


def compute_pos_freshness(
    db: Session,
    *,
    as_of_date: date,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    stale_threshold_days: int = STALE_POS_DATA_DAYS,
) -> _PosFreshnessSummary:
    """Compute independent per-branch and aggregate POS freshness metrics."""
    br_stmt = select(Branch).where(Branch.is_active.is_(True))
    if business_id is not None:
        br_stmt = br_stmt.where(Branch.business_id == business_id)
    if branch_id:
        br_stmt = br_stmt.where(Branch.id == branch_id)
    br_stmt = br_stmt.order_by(Branch.code.asc())
    active_branches = list(db.scalars(br_stmt).all())

    sale_day_expr = _utc_sale_day_expr(db)
    latest_stmt = (
        select(
            PosBill.branch_id.label("branch_id"),
            func.max(sale_day_expr).label("latest_day"),
        )
        .select_from(PosBill)
        .where(
            func.lower(PosBill.status).notin_(["cancelled", "voided"]),
            PosBill.created_at < _to_utc_end_exclusive(as_of_date),
            *([PosBill.branch_id == branch_id] if branch_id else []),
            *(
                [
                    PosBill.branch_id.in_(
                        select(Branch.id).where(Branch.business_id == business_id)
                    )
                ]
                if business_id is not None
                else []
            ),
        )
        .group_by(PosBill.branch_id)
    )
    latest_by_branch: Dict[str, date] = {
        row.branch_id: _parse_db_date(row.latest_day)
        for row in db.execute(latest_stmt).all()
        if row.latest_day is not None
    }

    branch_freshness: List[BranchPosFreshnessOut] = []
    by_branch: Dict[str, BranchPosFreshnessOut] = {}
    for br in active_branches:
        b_latest = latest_by_branch.get(br.id)
        if b_latest is None:
            entry = BranchPosFreshnessOut(
                branch_id=br.id,
                branch_code=br.code,
                branch_name=br.name,
                latest_pos_sale_date=None,
                data_lag_days=None,
                has_sales_history=False,
                is_stale=False,
                status="missing_history",
            )
        else:
            b_lag = max(0, (as_of_date - b_latest).days)
            b_stale = b_lag > stale_threshold_days
            entry = BranchPosFreshnessOut(
                branch_id=br.id,
                branch_code=br.code,
                branch_name=br.name,
                latest_pos_sale_date=b_latest,
                data_lag_days=b_lag,
                has_sales_history=True,
                is_stale=b_stale,
                status="stale" if b_stale else "fresh",
            )
        branch_freshness.append(entry)
        by_branch[br.id] = entry

    dated = [bf for bf in branch_freshness if bf.latest_pos_sale_date is not None]
    stale_list = [bf for bf in branch_freshness if bf.status == "stale"]
    missing_list = [bf for bf in branch_freshness if bf.status == "missing_history"]
    fresh_list = [bf for bf in branch_freshness if bf.status == "fresh"]

    if dated:
        latest_pos_sale_date: Optional[date] = max(
            bf.latest_pos_sale_date for bf in dated if bf.latest_pos_sale_date is not None
        )
        data_lag_days: Optional[int] = max(
            bf.data_lag_days for bf in dated if bf.data_lag_days is not None
        )
    elif latest_by_branch:
        latest_pos_sale_date = max(latest_by_branch.values())
        data_lag_days = max(0, (as_of_date - latest_pos_sale_date).days)
    else:
        latest_pos_sale_date = None
        data_lag_days = None

    any_branch_stale = len(stale_list) > 0 or (
        not active_branches and data_lag_days is not None and data_lag_days > stale_threshold_days
    )
    any_branch_missing_history = len(missing_list) > 0
    is_stale_data = any_branch_stale or (latest_pos_sale_date is None)

    if len(branch_freshness) == 1 and stale_list:
        bf0 = stale_list[0]
        stale_data_warning: Optional[str] = (
            f"POS sales data at {bf0.branch_code} ({bf0.branch_name}) is stale "
            f"(latest valid sale: {bf0.latest_pos_sale_date.isoformat()}, "
            f"{bf0.data_lag_days} days before {as_of_date.isoformat()}). Unrecorded dates are not "
            "treated as zero-demand days; accuracy promotion and automatic replenishment "
            "recommendations are paused until recent POS data is synced."
        )
    elif stale_list:
        stale_details = ", ".join(
            f"{bf.branch_code}: {bf.latest_pos_sale_date.isoformat()} ({bf.data_lag_days}d behind)"
            for bf in stale_list
            if bf.latest_pos_sale_date is not None
        )
        missing_note = (
            f" Missing POS history: {', '.join(bf.branch_code for bf in missing_list)}."
            if missing_list
            else ""
        )
        stale_data_warning = (
            f"POS sales data is stale in {len(stale_list)} of {len(branch_freshness)} active branches "
            f"[{stale_details}].{missing_note} Unrecorded dates are not treated as zero-demand days; "
            "accuracy promotion and automatic replenishment recommendations are paused until all active "
            "branches sync recent POS data."
        )
    elif latest_pos_sale_date is None:
        stale_data_warning = (
            f"No valid POS sales records exist on or before {as_of_date.isoformat()}. "
            "Accuracy evaluation and automatic replenishment recommendations are paused."
        )
    elif any_branch_stale and data_lag_days is not None:
        stale_data_warning = (
            f"POS sales data is stale (latest valid sale: {latest_pos_sale_date.isoformat()}, "
            f"{data_lag_days} days before {as_of_date.isoformat()}). Unrecorded dates are not "
            "treated as zero-demand days; accuracy promotion and automatic replenishment "
            "recommendations are paused until recent POS data is synced."
        )
    else:
        stale_data_warning = None

    return _PosFreshnessSummary(
        as_of_date=as_of_date,
        latest_pos_sale_date=latest_pos_sale_date,
        data_lag_days=data_lag_days,
        is_stale_data=is_stale_data,
        any_branch_stale=any_branch_stale,
        any_branch_missing_history=any_branch_missing_history,
        stale_data_warning=stale_data_warning,
        active_branch_count=len(branch_freshness),
        fresh_branch_count=len(fresh_list),
        stale_branch_count=len(stale_list),
        missing_history_branch_count=len(missing_list),
        branch_freshness=branch_freshness,
        by_branch=by_branch,
    )


def _load_daily_sales(
    db: Session,
    *,
    as_of_date: date,
    branch_id: Optional[str],
    business_id: Optional[int] = None,
) -> Tuple[
    Dict[Tuple[str, int], Dict[date, int]],
    Dict[Tuple[str, int], date],
    Dict[str, set[date]],
    set[date],
    Optional[date],
]:
    cutoff_start = as_of_date - timedelta(days=LOOKBACK_DAYS)
    sale_day_expr = _utc_sale_day_expr(db)

    branch_scope_filters = [
        func.lower(PosBill.status).notin_(["cancelled", "voided"]),
        PosBill.created_at >= _to_utc_start(cutoff_start),
        PosBill.created_at < _to_utc_end_exclusive(as_of_date),
        *([PosBill.branch_id == branch_id] if branch_id else []),
        *(
            [
                PosBill.branch_id.in_(
                    select(Branch.id).where(Branch.business_id == business_id)
                )
            ]
            if business_id is not None
            else []
        ),
    ]

    # Active store/branch trading days from all valid POS bills (distinguishes unrecorded days from zero demand).
    active_stmt = (
        select(
            PosBill.branch_id.label("branch_id"),
            sale_day_expr.label("sale_day"),
        )
        .select_from(PosBill)
        .where(*branch_scope_filters)
        .group_by(PosBill.branch_id, sale_day_expr)
    )
    branch_active_days: Dict[str, set[date]] = {}
    store_active_days: set[date] = set()
    for row in db.execute(active_stmt).all():
        d_val = _parse_db_date(row.sale_day)
        branch_active_days.setdefault(row.branch_id, set()).add(d_val)
        store_active_days.add(d_val)

    # Query latest POS bill date within scope even if older than LOOKBACK_DAYS.
    latest_stmt = select(func.max(sale_day_expr)).where(
        func.lower(PosBill.status).notin_(["cancelled", "voided"]),
        PosBill.created_at < _to_utc_end_exclusive(as_of_date),
        *([PosBill.branch_id == branch_id] if branch_id else []),
        *(
            [
                PosBill.branch_id.in_(
                    select(Branch.id).where(Branch.business_id == business_id)
                )
            ]
            if business_id is not None
            else []
        ),
    )
    latest_raw = db.scalar(latest_stmt)
    latest_pos_sale_date = _parse_db_date(latest_raw) if latest_raw is not None else None

    # Map POS bill items to Product strictly within business scope (by ID, or legacy SKU fallback)
    prod_join_cond = (
        or_(
            and_(PosBillItem.product_id == Product.id, Product.business_id == business_id),
            and_(
                PosBillItem.product_id.is_(None),
                func.lower(PosBillItem.sku) == func.lower(Product.sku),
                Product.business_id == business_id,
            ),
        )
        if business_id is not None
        else or_(
            PosBillItem.product_id == Product.id,
            and_(
                PosBillItem.product_id.is_(None),
                func.lower(PosBillItem.sku) == func.lower(Product.sku),
            ),
        )
    )

    stmt = (
        select(
            PosBill.branch_id.label("branch_id"),
            Product.id.label("product_id"),
            sale_day_expr.label("sale_day"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("qty"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .join(Product, prod_join_cond)
        .where(*branch_scope_filters)
        .group_by(PosBill.branch_id, Product.id, sale_day_expr)
    )

    daily_sales: Dict[Tuple[str, int], Dict[date, int]] = {}
    first_sale_date: Dict[Tuple[str, int], date] = {}
    for row in db.execute(stmt).all():
        key = (row.branch_id, int(row.product_id))
        day_val = _parse_db_date(row.sale_day)
        qty = int(row.qty or 0)
        if qty <= 0:
            continue
        series = daily_sales.setdefault(key, {})
        series[day_val] = series.get(day_val, 0) + qty
        prev_first = first_sale_date.get(key)
        if prev_first is None or day_val < prev_first:
            first_sale_date[key] = day_val

    return (
        daily_sales,
        first_sale_date,
        branch_active_days,
        store_active_days,
        latest_pos_sale_date,
    )


def compute_learned_festival_uplifts(
    *,
    festivals: List[Festival],
    inventories: List[BranchInventory],
    daily_sales: Dict[Tuple[str, int], Dict[date, int]],
    cutoff_date: date,
    branch_active_days: Optional[Dict[str, set[date]]] = None,
) -> Tuple[Dict[Tuple[str, str, str], LearnedFestivalUpliftOut], List[LearnedFestivalUpliftOut]]:
    """
    Learn historical uplift multipliers from past festival occurrences strictly <= cutoff_date.
    Uses actual active non-festival history days in the denominator rather than assuming 28 days,
    excludes overlapping prior festival days from baseline, and requires >= 14 clean baseline days.
    """
    branch_map: Dict[str, Branch] = {inv.branch_id: inv.branch for inv in inventories}
    cat_products: Dict[Tuple[str, str], List[int]] = {}
    cat_display: Dict[str, str] = {}
    inferred_active_days: Dict[str, set[date]] = {}
    for inv in inventories:
        c_low = _norm_cat(inv.product.category)
        cat_display.setdefault(c_low, inv.product.category)
        cat_products.setdefault((inv.branch_id, c_low), []).append(inv.product_id)
        for d in daily_sales.get((inv.branch_id, inv.product_id), {}):
            if d <= cutoff_date:
                inferred_active_days.setdefault(inv.branch_id, set()).add(d)

    active_by_branch = branch_active_days or inferred_active_days
    best_map: Dict[Tuple[str, str, str], LearnedFestivalUpliftOut] = {}
    all_rows: List[LearnedFestivalUpliftOut] = []

    for fest in festivals:
        if not fest.is_active:
            continue
        mapped_cats = {_norm_cat(m.category_name) for m in fest.category_mappings if m.is_active}
        past_occs = sorted(
            [o for o in fest.occurrences if o.festival_date <= cutoff_date],
            key=lambda o: o.festival_date,
            reverse=True,
        )
        for occ in past_occs:
            fest_start = (occ.start_date or occ.festival_date) - timedelta(days=7)
            fest_end = min(occ.festival_date, cutoff_date)
            if fest_end < fest_start:
                continue

            base_end = fest_start - timedelta(days=1)
            base_start = base_end - timedelta(days=27)

            # Exclude other festivals' peak windows from baseline comparison days.
            other_fest_days: set[date] = set()
            for other_f in festivals:
                if not other_f.is_active:
                    continue
                for other_occ in other_f.occurrences:
                    if other_f.code == fest.code and other_occ.festival_date == occ.festival_date:
                        continue
                    if other_occ.festival_date > base_end + timedelta(days=7):
                        continue
                    o_start = (other_occ.start_date or other_occ.festival_date) - timedelta(days=7)
                    o_end = other_occ.festival_date
                    cur = o_start
                    while cur <= o_end:
                        if cur <= base_end:
                            other_fest_days.add(cur)
                        cur += timedelta(days=1)

            for (b_id, c_low), pids in cat_products.items():
                if mapped_cats and c_low not in mapped_cats:
                    continue
                branch = branch_map.get(b_id)
                if branch is None or not festival_applies_to_branch(fest.region, branch):
                    continue

                b_days = active_by_branch.get(b_id, set())
                if not b_days:
                    continue
                earliest_b_day = min(b_days)
                eff_base_start = max(base_start, earliest_b_day)

                valid_base_days = {
                    d for d in b_days
                    if eff_base_start <= d <= base_end and d not in other_fest_days
                }
                valid_fest_days = {
                    d for d in b_days
                    if fest_start <= d <= fest_end
                }
                if not valid_base_days or not valid_fest_days:
                    continue

                base_units = 0
                fest_units = 0
                for pid in pids:
                    series = daily_sales.get((b_id, pid), {})
                    for d, q in series.items():
                        if d in valid_base_days:
                            base_units += q
                        elif d in valid_fest_days:
                            fest_units += q

                if base_units == 0 and fest_units == 0:
                    continue

                actual_base_days = len(valid_base_days)
                actual_fest_days = len(valid_fest_days)
                base_daily = base_units / actual_base_days
                fest_daily = fest_units / actual_fest_days

                sufficient = (
                    actual_base_days >= MIN_LEARNED_BASE_DAYS
                    and actual_fest_days >= MIN_LEARNED_FEST_DAYS
                    and base_units >= MIN_LEARNED_BASE_UNITS
                    and fest_units >= MIN_LEARNED_FEST_UNITS
                    and base_daily > 0.05
                )

                if base_daily > 0:
                    raw_uplift = ((fest_daily - base_daily) / base_daily) * 100.0
                    # Shrink observed uplift gently toward 0% when festival window has few days
                    shrink = actual_fest_days / (actual_fest_days + 4.0)
                    observed_uplift = round(max(0.0, min(120.0, raw_uplift * shrink)), 1)
                else:
                    observed_uplift = 0.0

                out = LearnedFestivalUpliftOut(
                    festival_code=fest.code,
                    festival_name=fest.name,
                    year=occ.year,
                    festival_date=occ.festival_date,
                    branch_id=b_id,
                    branch_name=branch.name,
                    category_name=cat_display.get(c_low, c_low),
                    baseline_daily_units=round(base_daily, 2),
                    pre_festival_daily_units=round(fest_daily, 2),
                    observed_uplift_pct=observed_uplift,
                    sample_units=base_units + fest_units,
                    sufficient_evidence=sufficient,
                )
                all_rows.append(out)
                key = (fest.code, b_id, c_low)
                prev = best_map.get(key)
                if prev is None or (sufficient and not prev.sufficient_evidence):
                    best_map[key] = out

    all_rows.sort(
        key=lambda r: (0 if r.sufficient_evidence else 1, -r.observed_uplift_pct, r.festival_date),
    )
    return best_map, all_rows


def _build_shared_context(
    db: Session,
    *,
    branch_id: Optional[str],
    business_id: Optional[int] = None,
    as_of_date: date,
) -> _SharedContext:
    settings = (
        db.scalar(select(AppSettings).where(AppSettings.business_id == business_id))
        if business_id is not None
        else db.get(AppSettings, 1)
    )
    safety_days = settings.safety_cover_days if settings is not None else 5

    inv_stmt = (
        select(BranchInventory)
        .join(BranchInventory.product)
        .join(BranchInventory.branch)
        .options(joinedload(BranchInventory.product), joinedload(BranchInventory.branch))
        .where(Product.status == "active", Branch.is_active.is_(True))
    )
    if branch_id:
        inv_stmt = inv_stmt.where(BranchInventory.branch_id == branch_id)
    if business_id is not None:
        inv_stmt = inv_stmt.where(
            Branch.business_id == business_id,
            Product.business_id == business_id,
        )
    inventories = list(db.scalars(inv_stmt).all())

    freshness = compute_pos_freshness(
        db, as_of_date=as_of_date, branch_id=branch_id, business_id=business_id
    )
    (
        daily_sales,
        first_sale_date,
        branch_active_days,
        store_active_days,
        _raw_latest_sale_date,
    ) = _load_daily_sales(
        db, as_of_date=as_of_date, branch_id=branch_id, business_id=business_id
    )

    latest_pos_sale_date = freshness.latest_pos_sale_date
    data_lag_days = freshness.data_lag_days
    is_stale_data = freshness.is_stale_data
    stale_data_warning = freshness.stale_data_warning
    effective_eval_date = latest_pos_sale_date if latest_pos_sale_date is not None else as_of_date

    # Incoming POs & existing drafts
    confirmed_incoming: Dict[Tuple[str, str], int] = {}
    pending_incoming: Dict[Tuple[str, str], int] = {}
    existing_draft_po: Dict[Tuple[str, str], Tuple[str, str]] = {}

    po_rows = (
        db.scalars(
            select(PurchaseOrder)
            .options(joinedload(PurchaseOrder.items))
            .where(
                PurchaseOrder.status.in_(
                    (*CONFIRMED_INCOMING_PO_STATUSES, "Pending approval", "Draft")
                ),
                *([PurchaseOrder.branch_id == branch_id] if branch_id else []),
                *(
                    [
                        PurchaseOrder.branch_id.in_(
                            select(Branch.id).where(Branch.business_id == business_id)
                        )
                    ]
                    if not branch_id and business_id is not None
                    else []
                ),
            )
            .order_by(PurchaseOrder.created_at.desc())
        )
        .unique()
        .all()
    )

    for po in po_rows:
        line_pairs: List[Tuple[str, int]] = []
        if po.items:
            for it in po.items:
                rem = max(0, it.ordered_quantity - it.received_quantity)
                line_pairs.append((it.sku.lower(), rem if rem > 0 else it.ordered_quantity))
        else:
            line_pairs.append((po.sku.lower(), po.quantity))

        for sku_low, rem_qty in line_pairs:
            key = (po.branch_id, sku_low)
            if po.status in CONFIRMED_INCOMING_PO_STATUSES and rem_qty > 0:
                confirmed_incoming[key] = confirmed_incoming.get(key, 0) + rem_qty
            elif po.status == "Pending approval" and rem_qty > 0:
                pending_incoming[key] = pending_incoming.get(key, 0) + rem_qty
                existing_draft_po.setdefault(key, (po.id, po.po_number))
            elif po.status == "Draft":
                existing_draft_po.setdefault(key, (po.id, po.po_number))

    # Preferred active supplier per product (strictly within business scope)
    sp_stmt = (
        select(SupplierProduct)
        .join(SupplierProduct.supplier)
        .join(SupplierProduct.product)
        .options(joinedload(SupplierProduct.supplier))
        .where(Supplier.status == "active")
    )
    if business_id is not None:
        sp_stmt = sp_stmt.where(
            Supplier.business_id == business_id,
            Product.business_id == business_id,
        )
    sp_rows = db.scalars(sp_stmt).all()
    supplier_by_product: Dict[int, SupplierProduct] = {}
    for sp in sp_rows:
        prev = supplier_by_product.get(sp.product_id)
        if prev is None or (sp.is_preferred and not prev.is_preferred):
            supplier_by_product[sp.product_id] = sp

    fest_stmt = (
        select(Festival)
        .options(
            joinedload(Festival.occurrences),
            joinedload(Festival.category_mappings),
        )
        .where(Festival.is_active.is_(True))
    )
    if business_id is not None:
        fest_stmt = fest_stmt.where(
            or_(Festival.business_id.is_(None), Festival.business_id == business_id)
        )
    else:
        fest_stmt = fest_stmt.where(Festival.business_id.is_(None))
    raw_festivals = db.scalars(fest_stmt).unique().all()
    festivals = [to_effective_festival(f, business_id) for f in raw_festivals]

    learned_map, learned_list = compute_learned_festival_uplifts(
        festivals=festivals,
        inventories=inventories,
        daily_sales=daily_sales,
        cutoff_date=effective_eval_date,
        branch_active_days=branch_active_days,
    )
    in_transit_transfers = load_in_transit_transfer_map(
        db, branch_id=branch_id, business_id=business_id
    )
    supplier_lead_stats = load_supplier_lead_time_stats(db, business_id=business_id)
    intel_settings = get_workspace_intelligence_settings(db, business_id)
    loaded_ml = get_loaded_ml_bundle(business_id=business_id)

    return _SharedContext(
        as_of_date=as_of_date,
        effective_eval_date=effective_eval_date,
        latest_pos_sale_date=latest_pos_sale_date,
        data_lag_days=data_lag_days,
        is_stale_data=is_stale_data,
        stale_data_warning=stale_data_warning,
        freshness=freshness,
        safety_cover_days=safety_days,
        inventories=inventories,
        daily_sales=daily_sales,
        first_sale_date=first_sale_date,
        branch_active_days=branch_active_days,
        store_active_days=store_active_days,
        confirmed_incoming=confirmed_incoming,
        pending_incoming=pending_incoming,
        in_transit_transfers=in_transit_transfers,
        existing_draft_po=existing_draft_po,
        supplier_by_product=supplier_by_product,
        supplier_lead_stats=supplier_lead_stats,
        intel_settings=intel_settings,
        ml_bundle=loaded_ml,
        festivals=festivals,
        learned_uplifts=learned_map,
        learned_uplift_list=learned_list,
    )


def _historical_festival_days(festivals: Iterable[Festival], cutoff_date: date) -> set[date]:
    """Identify historical festival peak windows strictly <= cutoff_date (no future lookahead)."""
    days: set[date] = set()
    for fest in festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            start_d = (occ.start_date or occ.festival_date) - timedelta(days=7)
            if occ.festival_date > cutoff_date or start_d > cutoff_date:
                continue
            end_d = min(occ.festival_date, cutoff_date)
            cur = start_d
            while cur <= end_d:
                days.add(cur)
                cur += timedelta(days=1)
    return days


def _active_days_up_to(
    branch_active_days: Optional[set[date]],
    first_date: date,
    cutoff_date: date,
) -> List[date]:
    """Return sorted active trading dates in [first_date, cutoff_date] (excluding unrecorded gap days)."""
    if branch_active_days is not None:
        return sorted(d for d in branch_active_days if first_date <= d <= cutoff_date)
    span = (cutoff_date - first_date).days + 1
    return [first_date + timedelta(days=i) for i in range(max(0, span))]


def _series_stats_up_to(
    series: Dict[date, int],
    first_date: Optional[date],
    cutoff_date: date,
    branch_active_days: Optional[set[date]] = None,
) -> Tuple[int, int, int, int, int]:
    """Return (active_history_days, sale_days_count, total_units, recent_7d_units, recent_30d_units)."""
    if not series or first_date is None or first_date > cutoff_date:
        return 0, 0, 0, 0, 0
    active_days = _active_days_up_to(branch_active_days, first_date, cutoff_date)
    history_days = len(active_days) if active_days else (cutoff_date - first_date).days + 1
    sale_days = 0
    total_units = 0
    r7 = 0
    r30 = 0
    d7 = cutoff_date - timedelta(days=6)
    d30 = cutoff_date - timedelta(days=29)
    for d, q in series.items():
        if d <= cutoff_date and q > 0:
            sale_days += 1
            total_units += q
            if d >= d7:
                r7 += q
            if d >= d30:
                r30 += q
    return history_days, sale_days, total_units, r7, r30


def _festival_multiplier_for_day(
    *,
    target_date: date,
    branch: Branch,
    category_name: str,
    festivals: List[Festival],
    learned_uplifts: Dict[Tuple[str, str, str], LearnedFestivalUpliftOut],
    dampen_unlearned_rule: bool = True,
) -> Tuple[float, Optional[str], float, Optional[str], Optional[int]]:
    """
    Return (multiplier, festival_name, applied_uplift_pct, uplift_source, days_until_main_date).
    Zero post-festival uplift: days strictly after occ.festival_date receive 1.0x multiplier.
    """
    c_low = _norm_cat(category_name)
    best_mult = 1.0
    best_name: Optional[str] = None
    best_pct = 0.0
    best_source: Optional[str] = None
    best_days_left: Optional[int] = None

    for fest in festivals:
        if not fest.is_active or not festival_applies_to_branch(fest.region, branch):
            continue
        mapping = next(
            (m for m in fest.category_mappings if m.is_active and _norm_cat(m.category_name) == c_low),
            None,
        )
        if mapping is None:
            continue

        for occ in fest.occurrences:
            eff_start = occ.start_date or occ.festival_date
            lead_days = min(10, max(5, fest.alert_lead_days // 3))
            lead_start = eff_start - timedelta(days=lead_days)
            # Remove post-festival overhang: only apply during [lead_start .. occ.festival_date]
            if not (lead_start <= target_date <= occ.festival_date):
                continue

            if target_date < eff_start:
                span = max(1, (eff_start - lead_start).days)
                progress = (target_date - lead_start).days / span
                ramp = 0.25 + 0.60 * max(0.0, min(1.0, progress))
            else:
                ramp = 1.0

            learned = learned_uplifts.get((fest.code, branch.id, c_low))
            if learned is not None and learned.sufficient_evidence:
                uplift_pct = learned.observed_uplift_pct
                source = "historical_evidence"
            else:
                raw_rule = mapping.expected_uplift_pct
                uplift_pct = round(min(raw_rule, 40.0) * 0.5, 1) if dampen_unlearned_rule else min(raw_rule, 60.0)
                source = "estimated_business_rule"

            mult = 1.0 + (uplift_pct / 100.0) * ramp
            if mult > best_mult:
                best_mult = mult
                best_name = fest.name
                best_pct = uplift_pct
                best_source = source
                best_days_left = (occ.festival_date - target_date).days

    return best_mult, best_name, best_pct, best_source, best_days_left


def _predict_baseline_daily(
    series: Dict[date, int],
    first_date: Optional[date],
    cutoff_date: date,
    branch_active_days: Optional[set[date]] = None,
) -> float:
    if not series or first_date is None or first_date > cutoff_date:
        return 0.0
    active_days = _active_days_up_to(branch_active_days, first_date, cutoff_date)
    window = active_days[-14:]
    if not window:
        return 0.0
    total = sum(series.get(d, 0) for d in window)
    return total / len(window)


def _fit_candidate_params(
    *,
    series: Dict[date, int],
    first_date: Optional[date],
    cutoff_date: date,
    hist_fest_days: set[date],
    branch_active_days: Optional[set[date]] = None,
) -> Tuple[float, float, List[float], float, str]:
    """
    Fit strictly from active history <= cutoff_date (no lookahead, symmetric festival exclusion):
    Returns (base_daily, trend_mult, dow_factors[0..6], residual_sigma, trend_direction).
    """
    if not series or first_date is None or first_date > cutoff_date:
        return 0.0, 1.0, [1.0] * 7, 0.25, "Insufficient Data"

    active_days = _active_days_up_to(branch_active_days, first_date, cutoff_date)
    if not active_days:
        return 0.0, 1.0, [1.0] * 7, 0.25, "Insufficient Data"

    recent_active = active_days[-60:]
    non_fest_active = [d for d in recent_active if d not in hist_fest_days]

    def _mean_active_window(days: int) -> float:
        w_days = non_fest_active[-days:] if len(non_fest_active) >= max(4, min(days, len(recent_active)) // 2) else recent_active[-days:]
        if not w_days:
            return 0.0
        return sum(series.get(d, 0) for d in w_days) / len(w_days)

    rate_14 = _mean_active_window(14)
    rate_28 = _mean_active_window(28)
    base_daily = 0.6 * rate_14 + 0.4 * rate_28

    # Symmetric festival-excluded trend comparison: last 14 clean days vs prior 14 clean days.
    if len(non_fest_active) >= 20:
        cur_clean = non_fest_active[-14:]
        prior_clean = non_fest_active[-28:-14]
        if len(cur_clean) >= 7 and len(prior_clean) >= 7:
            cur_rate = sum(series.get(d, 0) for d in cur_clean) / len(cur_clean)
            prior_rate = sum(series.get(d, 0) for d in prior_clean) / len(prior_clean)
            if prior_rate > 0.1:
                raw_rel = (cur_rate - prior_rate) / prior_rate
                trend_mult = max(0.85, min(1.20, 1.0 + 0.25 * raw_rel))
            else:
                raw_rel = 0.0
                trend_mult = 1.0
        else:
            raw_rel = 0.0
            trend_mult = 1.0
    else:
        raw_rel = 0.0
        trend_mult = 1.0

    if raw_rel >= 0.12:
        trend_dir = "Rising"
    elif raw_rel <= -0.12:
        trend_dir = "Softening"
    else:
        trend_dir = "Stable"

    # Day-of-week factors computed strictly on active trading days with Bayesian shrinkage toward 1.0
    dow_sums = [0.0] * 7
    dow_counts = [0] * 7
    dow_source_days = non_fest_active if len(non_fest_active) >= 14 else recent_active
    for d in dow_source_days:
        dow_sums[d.weekday()] += series.get(d, 0)
        dow_counts[d.weekday()] += 1

    global_mean = max(0.05, base_daily)
    alpha = 4.0
    raw_factors = [
        (dow_sums[w] + alpha * global_mean) / (dow_counts[w] * global_mean + alpha * global_mean)
        if dow_counts[w] > 0
        else 1.0
        for w in range(7)
    ]
    mean_factor = sum(raw_factors) / 7.0
    dow_factors = [
        max(0.6, min(1.65, f / mean_factor if mean_factor > 0 else 1.0))
        for f in raw_factors
    ]

    # Residual sigma over trailing 21 active days
    res_days = recent_active[-21:]
    sq_errs: List[float] = []
    for d in res_days:
        pred = base_daily * dow_factors[d.weekday()]
        err = series.get(d, 0) - pred
        sq_errs.append(err * err)
    sigma = math.sqrt(sum(sq_errs) / max(1, len(sq_errs)))
    sigma = max(sigma, max(0.2, base_daily * 0.22))

    return base_daily, trend_mult, dow_factors, sigma, trend_dir


def _predict_candidate_horizon(
    *,
    base_daily: float,
    trend_mult: float,
    dow_factors: List[float],
    branch: Branch,
    category_name: str,
    start_date: date,
    horizon_days: int,
    festivals: List[Festival],
    learned_uplifts: Dict[Tuple[str, str, str], LearnedFestivalUpliftOut],
    include_trend: bool = True,
    include_festival: bool = True,
    dampen_unlearned_rule: bool = True,
) -> Tuple[List[float], Optional[str], float, Optional[str], Optional[int]]:
    preds: List[float] = []
    top_fest_name: Optional[str] = None
    top_fest_pct = 0.0
    top_fest_src: Optional[str] = None
    top_fest_days: Optional[int] = None

    for i in range(horizon_days):
        d = start_date + timedelta(days=i)
        if include_festival:
            f_mult, f_name, f_pct, f_src, _ = _festival_multiplier_for_day(
                target_date=d,
                branch=branch,
                category_name=category_name,
                festivals=festivals,
                learned_uplifts=learned_uplifts,
                dampen_unlearned_rule=dampen_unlearned_rule,
            )
        else:
            f_mult, f_name, f_pct, f_src = 1.0, None, 0.0, None
        if include_trend:
            decay = 1.0 if i < 7 else max(0.4, 1.0 - (i - 7) / 40.0)
            eff_trend = 1.0 + (trend_mult - 1.0) * decay
        else:
            eff_trend = 1.0
        y_hat = max(0.0, base_daily * eff_trend * dow_factors[d.weekday()] * f_mult)
        preds.append(y_hat)
        if f_name and f_pct > top_fest_pct:
            top_fest_name = f_name
            top_fest_pct = f_pct
            top_fest_src = f_src
            top_fest_days = i + 1

    return preds, top_fest_name, top_fest_pct, top_fest_src, top_fest_days


def _safe_wape_pct(abs_err: float, actual_units: int) -> Optional[float]:
    if actual_units <= 0:
        return None
    return round((abs_err / actual_units) * 100.0, 2)


def _safe_bias_pct(pred_units: float, actual_units: int) -> Optional[float]:
    if actual_units <= 0:
        return None
    return round(((pred_units - actual_units) / actual_units) * 100.0, 2)


def _classify_fold_regime(
    festivals: Iterable[Festival],
    test_start: date,
    test_end: date,
) -> Tuple[str, str]:
    for fest in festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            eff_start = occ.start_date or occ.festival_date
            if eff_start <= test_end and occ.festival_date >= test_start:
                return "festival", fest.name
    for fest in festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            post_start = occ.festival_date + timedelta(days=1)
            post_end = occ.festival_date + timedelta(days=7)
            if post_start <= test_end and post_end >= test_start:
                return "post_festival", f"Post-{fest.name}"
    return "normal", "Normal trading"


@dataclass
class _VariantAccumulator:
    abs_err: float = 0.0
    pred_sum: float = 0.0
    horizon_abs_err: float = 0.0


def _evaluate_window_variants(
    *,
    ctx: _SharedContext,
    test_start: date,
    test_end: date,
    collect_details: bool = False,
) -> dict:
    """
    Evaluate 5 variants (base, dow, dow_trend, dow_fest, dow_trend_fest) on [test_start..test_end].
    Only evaluates dates where each branch actually recorded POS activity (never manufactures 0s for missing sync days).
    """
    train_cutoff = test_start - timedelta(days=1)
    hist_fest_days = _historical_festival_days(ctx.festivals, train_cutoff)
    learned_before_cutoff, _ = compute_learned_festival_uplifts(
        festivals=ctx.festivals,
        inventories=ctx.inventories,
        daily_sales=ctx.daily_sales,
        cutoff_date=train_cutoff,
        branch_active_days=ctx.branch_active_days,
    )

    variant_keys = ("base", "dow", "dow_trend", "dow_fest", "dow_trend_fest")
    acc: Dict[str, _VariantAccumulator] = {k: _VariantAccumulator() for k in variant_keys}

    evaluable_count = 0
    insufficient_count = 0
    total_obs = 0
    total_actual = 0
    earliest_train: Optional[date] = None
    cat_acc: Dict[str, dict] = {}
    series_details: List[dict] = []

    span_days = (test_end - test_start).days + 1

    for inv in ctx.inventories:
        key = (inv.branch_id, inv.product_id)
        series = ctx.daily_sales.get(key, {})
        first_d = ctx.first_sale_date.get(key)
        b_active = ctx.branch_active_days.get(inv.branch_id)

        h_days, s_days, t_units, _, _ = _series_stats_up_to(
            series, first_d, train_cutoff, branch_active_days=b_active
        )
        if h_days < MIN_HISTORY_SPAN_DAYS or s_days < MIN_SALE_DAYS or t_units < MIN_HISTORY_UNITS:
            insufficient_count += 1
            continue

        eval_indices = [
            i
            for i in range(span_days)
            if b_active is None or (test_start + timedelta(days=i)) in b_active
        ]
        if not eval_indices:
            insufficient_count += 1
            continue

        evaluable_count += 1
        if first_d and (earliest_train is None or first_d < earliest_train):
            earliest_train = first_d

        base_const = _predict_baseline_daily(
            series, first_d, train_cutoff, branch_active_days=b_active
        )
        base_daily, trend_mult, dow_factors, _, _ = _fit_candidate_params(
            series=series,
            first_date=first_d,
            cutoff_date=train_cutoff,
            hist_fest_days=hist_fest_days,
            branch_active_days=b_active,
        )

        # Predict once across [test_start..test_end] per variant mode
        preds_by_variant: Dict[str, List[float]] = {
            "base": [base_const] * span_days,
            "dow": _predict_candidate_horizon(
                base_daily=base_daily,
                trend_mult=trend_mult,
                dow_factors=dow_factors,
                branch=inv.branch,
                category_name=inv.product.category,
                start_date=test_start,
                horizon_days=span_days,
                festivals=ctx.festivals,
                learned_uplifts=learned_before_cutoff,
                include_trend=False,
                include_festival=False,
            )[0],
            "dow_trend": _predict_candidate_horizon(
                base_daily=base_daily,
                trend_mult=trend_mult,
                dow_factors=dow_factors,
                branch=inv.branch,
                category_name=inv.product.category,
                start_date=test_start,
                horizon_days=span_days,
                festivals=ctx.festivals,
                learned_uplifts=learned_before_cutoff,
                include_trend=True,
                include_festival=False,
            )[0],
            "dow_fest": _predict_candidate_horizon(
                base_daily=base_daily,
                trend_mult=trend_mult,
                dow_factors=dow_factors,
                branch=inv.branch,
                category_name=inv.product.category,
                start_date=test_start,
                horizon_days=span_days,
                festivals=ctx.festivals,
                learned_uplifts=learned_before_cutoff,
                include_trend=False,
                include_festival=True,
            )[0],
            "dow_trend_fest": _predict_candidate_horizon(
                base_daily=base_daily,
                trend_mult=trend_mult,
                dow_factors=dow_factors,
                branch=inv.branch,
                category_name=inv.product.category,
                start_date=test_start,
                horizon_days=span_days,
                festivals=ctx.festivals,
                learned_uplifts=learned_before_cutoff,
                include_trend=True,
                include_festival=True,
            )[0],
        }

        sku_actual = 0
        sku_abs: Dict[str, float] = {k: 0.0 for k in variant_keys}
        sku_pred: Dict[str, float] = {k: 0.0 for k in variant_keys}

        for i in eval_indices:
            d = test_start + timedelta(days=i)
            actual = series.get(d, 0)
            sku_actual += actual
            for vk in variant_keys:
                p = preds_by_variant[vk][i]
                sku_pred[vk] += p
                sku_abs[vk] += abs(actual - p)

        obs = len(eval_indices)
        total_obs += obs
        total_actual += sku_actual

        for vk in variant_keys:
            acc[vk].abs_err += sku_abs[vk]
            acc[vk].pred_sum += sku_pred[vk]
            acc[vk].horizon_abs_err += abs(sku_actual - sku_pred[vk])

        if collect_details:
            cat = inv.product.category
            ca = cat_acc.setdefault(
                cat,
                {
                    "series_count": 0,
                    "actual": 0,
                    "obs": 0,
                    "abs": {k: 0.0 for k in variant_keys},
                    "pred": {k: 0.0 for k in variant_keys},
                },
            )
            ca["series_count"] += 1
            ca["actual"] += sku_actual
            ca["obs"] += obs
            for vk in variant_keys:
                ca["abs"][vk] += sku_abs[vk]
                ca["pred"][vk] += sku_pred[vk]

            series_details.append(
                {
                    "branch_code": inv.branch.code,
                    "sku": inv.product.sku,
                    "product_name": inv.product.name,
                    "category": cat,
                    "actual": sku_actual,
                    "obs": obs,
                    "abs": sku_abs,
                    "pred": sku_pred,
                }
            )

    metrics = {}
    for vk in variant_keys:
        va = acc[vk]
        metrics[vk] = {
            "mae": round(va.abs_err / max(1, total_obs), 3) if total_obs > 0 else 0.0,
            "wape_pct": _safe_wape_pct(va.abs_err, total_actual) if total_obs > 0 else None,
            "bias_pct": _safe_bias_pct(va.pred_sum, total_actual) if total_obs > 0 else None,
            "horizon_wape_pct": _safe_wape_pct(va.horizon_abs_err, total_actual) if total_obs > 0 else None,
            "pred_sum": round(va.pred_sum, 1),
        }

    return {
        "train_cutoff": train_cutoff,
        "test_start": test_start,
        "test_end": test_end,
        "earliest_train": earliest_train,
        "evaluable_count": evaluable_count,
        "insufficient_count": insufficient_count,
        "total_obs": total_obs,
        "total_actual": total_actual,
        "metrics": metrics,
        "cat_acc": cat_acc,
        "series_details": series_details,
    }


def _summarize_ablation_variant(
    *,
    variant_key: str,
    variant_name: str,
    fold_results: List[dict],
    enabled: bool,
) -> AblationVariantSummaryOut:
    valid_folds = [
        f for f in fold_results
        if f["total_obs"] > 0 and f["metrics"][variant_key]["wape_pct"] is not None
    ]
    wapes = [f["metrics"][variant_key]["wape_pct"] for f in valid_folds if f["metrics"][variant_key]["wape_pct"] is not None]
    maes = [f["metrics"][variant_key]["mae"] for f in valid_folds]
    biases = [abs(f["metrics"][variant_key]["bias_pct"]) for f in valid_folds if f["metrics"][variant_key]["bias_pct"] is not None]

    beats_cnt = sum(
        1
        for f in valid_folds
        if f["metrics"]["base"]["wape_pct"] is not None
        and f["metrics"][variant_key]["wape_pct"] is not None
        and f["metrics"][variant_key]["wape_pct"] < f["metrics"]["base"]["wape_pct"]
    )
    catastrophic_cnt = sum(
        1
        for f in valid_folds
        if f["metrics"][variant_key]["wape_pct"] is not None
        and (
            f["metrics"][variant_key]["wape_pct"] >= CATASTROPHIC_WAPE_THRESHOLD_PCT
            or (
                f["metrics"]["dow"]["wape_pct"] is not None
                and variant_key != "base"
                and f["metrics"][variant_key]["wape_pct"] > f["metrics"]["dow"]["wape_pct"] + MAX_FOLD_REGRESSION_PP
            )
        )
    )

    return AblationVariantSummaryOut(
        variant_key=variant_key,
        variant_name=variant_name,
        mean_wape_pct=round(sum(wapes) / len(wapes), 2) if wapes else None,
        max_wape_pct=round(max(wapes), 2) if wapes else None,
        mean_mae=round(sum(maes) / len(maes), 3) if maes else 0.0,
        mean_abs_bias_pct=round(sum(biases) / len(biases), 2) if biases else None,
        folds_beating_baseline=beats_cnt,
        total_folds=len(valid_folds),
        catastrophic_regressions=catastrophic_cnt,
        enabled_in_candidate=enabled,
    )


def evaluate_forecast_models(
    db: Session,
    *,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    as_of_date: Optional[date] = None,
    holdout_days: int = DEFAULT_HOLDOUT_DAYS,
    _ctx: Optional[_SharedContext] = None,
) -> ForecastEvaluationResponse:
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    ctx = _ctx or _build_shared_context(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date
    )

    eval_anchor = ctx.effective_eval_date

    # 1. Chronological rolling-origin backtest across up to ROLLING_FOLD_COUNT non-overlapping folds
    fold_results: List[dict] = []
    for k in range(ROLLING_FOLD_COUNT - 1, -1, -1):
        f_end = eval_anchor - timedelta(days=k * holdout_days)
        f_start = f_end - timedelta(days=holdout_days - 1)
        res = _evaluate_window_variants(
            ctx=ctx,
            test_start=f_start,
            test_end=f_end,
            collect_details=(k == 0),
        )
        if res["total_obs"] > 0:
            regime, regime_detail = _classify_fold_regime(ctx.festivals, f_start, f_end)
            res["regime"] = regime
            res["regime_detail"] = regime_detail
            fold_results.append(res)

    latest_res = (
        fold_results[-1]
        if fold_results
        else _evaluate_window_variants(
            ctx=ctx,
            test_start=eval_anchor - timedelta(days=holdout_days - 1),
            test_end=eval_anchor,
            collect_details=True,
        )
    )

    # 2. Evidence-based ablation gate: only enable Trend / Festival if they beat DOW without regression
    valid_folds = [
        f for f in fold_results
        if f["total_obs"] > 0
        and f["metrics"]["dow"]["wape_pct"] is not None
    ]

    def _feature_passes(test_key: str, ref_key: str) -> bool:
        if len(valid_folds) < 2:
            return False
        ref_wapes = [f["metrics"][ref_key]["wape_pct"] for f in valid_folds if f["metrics"][ref_key]["wape_pct"] is not None]
        test_wapes = [f["metrics"][test_key]["wape_pct"] for f in valid_folds if f["metrics"][test_key]["wape_pct"] is not None]
        if not ref_wapes or len(ref_wapes) != len(test_wapes):
            return False
        mean_ref = sum(ref_wapes) / len(ref_wapes)
        mean_test = sum(test_wapes) / len(test_wapes)
        has_regression = any(
            tw >= CATASTROPHIC_WAPE_THRESHOLD_PCT or tw > rw + MAX_FOLD_REGRESSION_PP
            for rw, tw in zip(ref_wapes, test_wapes)
        )
        return (mean_test <= mean_ref - 0.25) and not has_regression

    use_trend = _feature_passes("dow_trend", "dow")
    fest_test_key = "dow_trend_fest" if use_trend else "dow_fest"
    fest_ref_key = "dow_trend" if use_trend else "dow"
    use_festival = _feature_passes(fest_test_key, fest_ref_key)

    if use_trend and use_festival:
        cand_key = "dow_trend_fest"
        cand_name = "Feature-Aware (DOW + Trend + Festival)"
    elif use_trend:
        cand_key = "dow_trend"
        cand_name = "Feature-Aware (DOW + Trend)"
    elif use_festival:
        cand_key = "dow_fest"
        cand_name = "Feature-Aware (DOW + Festival)"
    else:
        cand_key = "dow"
        cand_name = "Feature-Aware (Weekday/Weekend DOW)"

    # 3. Planning-horizon aggregate evaluation (14d window ending eval_anchor)
    plan_start = eval_anchor - timedelta(days=PLANNING_EVAL_HORIZON_DAYS - 1)
    plan_res = _evaluate_window_variants(
        ctx=ctx,
        test_start=plan_start,
        test_end=eval_anchor,
        collect_details=False,
    )
    planning_metrics = HorizonEvalMetricsOut(
        horizon_days=PLANNING_EVAL_HORIZON_DAYS,
        evaluable_series_count=plan_res["evaluable_count"],
        total_actual_units=plan_res["total_actual"],
        baseline_predicted_units=plan_res["metrics"]["base"]["pred_sum"],
        candidate_predicted_units=plan_res["metrics"][cand_key]["pred_sum"],
        baseline_wape_pct=plan_res["metrics"]["base"]["horizon_wape_pct"],
        candidate_wape_pct=plan_res["metrics"][cand_key]["horizon_wape_pct"],
        baseline_bias_pct=plan_res["metrics"]["base"]["bias_pct"],
        candidate_bias_pct=plan_res["metrics"][cand_key]["bias_pct"],
        sufficient_data=plan_res["total_obs"] > 0 and plan_res["evaluable_count"] > 0,
    )

    # 4. Build rolling fold output rows & variant ablation summary
    rolling_folds_out = [
        RollingFoldMetricsOut(
            fold_index=idx + 1,
            regime=f["regime"],  # type: ignore[arg-type]
            regime_detail=f["regime_detail"],
            train_window_end=f["train_cutoff"],
            test_window_start=f["test_start"],
            test_window_end=f["test_end"],
            evaluable_series_count=f["evaluable_count"],
            total_actual_units=f["total_actual"],
            baseline_mae=f["metrics"]["base"]["mae"],
            baseline_wape_pct=f["metrics"]["base"]["wape_pct"],
            baseline_bias_pct=f["metrics"]["base"]["bias_pct"],
            dow_mae=f["metrics"]["dow"]["mae"],
            dow_wape_pct=f["metrics"]["dow"]["wape_pct"],
            dow_bias_pct=f["metrics"]["dow"]["bias_pct"],
            trend_mae=f["metrics"]["dow_trend"]["mae"],
            trend_wape_pct=f["metrics"]["dow_trend"]["wape_pct"],
            festival_mae=f["metrics"]["dow_fest"]["mae"],
            festival_wape_pct=f["metrics"]["dow_fest"]["wape_pct"],
            candidate_mae=f["metrics"][cand_key]["mae"],
            candidate_wape_pct=f["metrics"][cand_key]["wape_pct"],
            candidate_bias_pct=f["metrics"][cand_key]["bias_pct"],
            candidate_horizon_wape_pct=f["metrics"][cand_key]["horizon_wape_pct"],
            beats_baseline=(
                f["metrics"][cand_key]["wape_pct"] is not None
                and f["metrics"]["base"]["wape_pct"] is not None
                and f["metrics"][cand_key]["wape_pct"] < f["metrics"]["base"]["wape_pct"]
            ),
        )
        for idx, f in enumerate(fold_results)
    ]

    ablation_summary = [
        _summarize_ablation_variant(
            variant_key="base",
            variant_name="Trailing 14d Moving Average (Baseline)",
            fold_results=fold_results,
            enabled=True,
        ),
        _summarize_ablation_variant(
            variant_key="dow",
            variant_name="Weighted Base + Weekday/Weekend (DOW)",
            fold_results=fold_results,
            enabled=True,
        ),
        _summarize_ablation_variant(
            variant_key="dow_trend",
            variant_name="Base + DOW + Trend",
            fold_results=fold_results,
            enabled=use_trend,
        ),
        _summarize_ablation_variant(
            variant_key="dow_fest",
            variant_name="Base + DOW + Festival Uplift",
            fold_results=fold_results,
            enabled=use_festival and not use_trend,
        ),
        _summarize_ablation_variant(
            variant_key="dow_trend_fest",
            variant_name="Full (DOW + Trend + Festival)",
            fold_results=fold_results,
            enabled=use_trend and use_festival,
        ),
    ]

    # 5. Final model selection gate & verdict
    base_m = latest_res["metrics"]["base"]
    cand_m = latest_res["metrics"][cand_key]
    total_obs = latest_res["total_obs"]
    total_actual = latest_res["total_actual"]
    evaluable_count = latest_res["evaluable_count"]
    insufficient_count = latest_res["insufficient_count"]

    base_mae = base_m["mae"]
    cand_mae = cand_m["mae"]
    base_wape = base_m["wape_pct"]
    cand_wape = cand_m["wape_pct"]

    if total_obs == 0 or total_actual == 0 or base_wape is None or cand_wape is None:
        evaluation_is_reliable = False
        beats_baseline = False
        selected = "baseline"
        mae_imp = None
        wape_imp = None
        verdict = (
            ctx.stale_data_warning
            or (
                "Insufficient historical sales horizon for chronological validation "
                f"({insufficient_count} SKUs lack >= {MIN_HISTORY_SPAN_DAYS} active days / {MIN_SALE_DAYS} sale days). "
                "Using simple moving-average and reorder-policy fallbacks without claiming accuracy."
            )
        )
    else:
        rolling_ok = True
        if len(valid_folds) >= 2:
            cand_fold_wins = sum(
                1
                for f in valid_folds
                if f["metrics"][cand_key]["wape_pct"] is not None
                and f["metrics"]["base"]["wape_pct"] is not None
                and f["metrics"][cand_key]["wape_pct"] < f["metrics"]["base"]["wape_pct"]
            )
            has_fold_blowup = any(
                f["metrics"][cand_key]["wape_pct"] is not None
                and (
                    f["metrics"][cand_key]["wape_pct"] >= CATASTROPHIC_WAPE_THRESHOLD_PCT
                    or (
                        f["metrics"]["base"]["wape_pct"] is not None
                        and f["metrics"][cand_key]["wape_pct"] > f["metrics"]["base"]["wape_pct"] + 10.0
                    )
                )
                for f in valid_folds
            )
            rolling_ok = cand_fold_wins >= (len(valid_folds) + 1) // 2 and not has_fold_blowup

        evaluation_is_reliable = (
            not ctx.is_stale_data
            and cand_wape < CATASTROPHIC_WAPE_THRESHOLD_PCT
            and base_wape < CATASTROPHIC_WAPE_THRESHOLD_PCT
        )
        beats_baseline = (
            evaluation_is_reliable
            and cand_wape <= base_wape - MIN_WAPE_IMPROVEMENT_PP
            and cand_mae <= base_mae * 1.01
            and rolling_ok
        )
        selected = "candidate" if beats_baseline else "baseline"
        mae_imp = (
            round(((base_mae - cand_mae) / base_mae) * 100.0, 1) if base_mae > 0 else None
        )
        wape_imp = (
            round(((base_wape - cand_wape) / base_wape) * 100.0, 1) if base_wape > 0 else None
        )

        disabled_notes: List[str] = []
        if not use_trend:
            disabled_notes.append("Trend disabled (did not improve rolling WAPE cleanly)")
        if not use_festival:
            disabled_notes.append("Festival point-uplift disabled (insufficient/unstable evidence)")
        feature_note = f" ({'; '.join(disabled_notes)})" if disabled_notes else ""

        if ctx.is_stale_data:
            verdict = (
                f"{ctx.stale_data_warning} Diagnostic active-window check "
                f"({latest_res['test_start']} to {latest_res['test_end']}, {total_actual} units): "
                f"{cand_name} WAPE {cand_wape}% vs Baseline {base_wape}%; promotion blocked while POS data is stale."
            )
        elif not evaluation_is_reliable:
            verdict = (
                f"Evaluation window ({latest_res['test_start']} to {latest_res['test_end']}) showed unreliable error "
                f"({cand_wape}% vs {base_wape}% Baseline). Promotion blocked; retained Baseline."
            )
        elif beats_baseline:
            verdict = (
                f"Time-based holdout ({latest_res['test_start']} to {latest_res['test_end']}, "
                f"{evaluable_count} series): {cand_name} improved WAPE from {base_wape}% to {cand_wape}% "
                f"(MAE {base_mae} -> {cand_mae}, Bias {cand_m['bias_pct']}%){feature_note}."
            )
        else:
            verdict = (
                f"Time-based holdout ({latest_res['test_start']} to {latest_res['test_end']}, "
                f"{evaluable_count} series): {cand_name} ({cand_wape}%) did not reliably beat Baseline "
                f"({base_wape}%){feature_note}. Retained simpler Baseline model."
            )

    per_category = [
        CategoryEvalMetricsOut(
            category=cat,
            series_count=vals["series_count"],
            total_actual_units=vals["actual"],
            total_predicted_units=round(vals["pred"][cand_key], 1),
            baseline_mae=round(vals["abs"]["base"] / max(1, vals["obs"]), 3),
            baseline_wape_pct=_safe_wape_pct(vals["abs"]["base"], vals["actual"]),
            baseline_bias_pct=_safe_bias_pct(vals["pred"]["base"], vals["actual"]),
            candidate_mae=round(vals["abs"][cand_key] / max(1, vals["obs"]), 3),
            candidate_wape_pct=_safe_wape_pct(vals["abs"][cand_key], vals["actual"]),
            candidate_bias_pct=_safe_bias_pct(vals["pred"][cand_key], vals["actual"]),
            beats_baseline=(
                vals["actual"] > 0 and vals["abs"][cand_key] < vals["abs"]["base"]
            ),
        )
        for cat, vals in sorted(latest_res["cat_acc"].items(), key=lambda x: -x[1]["actual"])
    ]

    sku_samples = [
        SkuEvalSampleOut(
            branch_code=sd["branch_code"],
            sku=sd["sku"],
            product_name=sd["product_name"],
            category=sd["category"],
            actual_holdout_units=sd["actual"],
            baseline_predicted_units=round(sd["pred"]["base"], 1),
            candidate_predicted_units=round(sd["pred"][cand_key], 1),
            baseline_mae=round(sd["abs"]["base"] / max(1, sd["obs"]), 3),
            candidate_mae=round(sd["abs"][cand_key] / max(1, sd["obs"]), 3),
            baseline_wape_pct=_safe_wape_pct(sd["abs"]["base"], sd["actual"]),
            candidate_wape_pct=_safe_wape_pct(sd["abs"][cand_key], sd["actual"]),
            beats_baseline=(
                sd["actual"] > 0 and sd["abs"][cand_key] < sd["abs"]["base"]
            ),
        )
        for sd in sorted(latest_res["series_details"], key=lambda s: -s["actual"])[:20]
    ]

    return ForecastEvaluationResponse(
        scope="all" if branch_id is None else branch_id,
        as_of_date=ref_date,
        latest_pos_sale_date=ctx.latest_pos_sale_date,
        data_lag_days=ctx.data_lag_days,
        is_stale_data=ctx.is_stale_data,
        any_branch_stale=ctx.freshness.any_branch_stale,
        any_branch_missing_history=ctx.freshness.any_branch_missing_history,
        active_branch_count=ctx.freshness.active_branch_count,
        fresh_branch_count=ctx.freshness.fresh_branch_count,
        stale_branch_count=ctx.freshness.stale_branch_count,
        missing_history_branch_count=ctx.freshness.missing_history_branch_count,
        branch_freshness=ctx.freshness.branch_freshness,
        stale_data_warning=ctx.stale_data_warning,
        evaluation_is_reliable=evaluation_is_reliable,
        evaluation_method=(
            f"Active-day chronological rolling backtest (anchored <= {eval_anchor}, "
            f"latest test {latest_res['test_start']}..{latest_res['test_end']})"
        ),
        holdout_days=holdout_days,
        train_window_start=latest_res["earliest_train"] or (latest_res["train_cutoff"] - timedelta(days=30)),
        train_window_end=latest_res["train_cutoff"],
        test_window_start=latest_res["test_start"],
        test_window_end=latest_res["test_end"],
        evaluable_series_count=evaluable_count,
        insufficient_history_series_count=insufficient_count,
        total_test_observations=total_obs,
        total_holdout_actual_units=total_actual,
        baseline_model=ModelMetricsOut(
            name="Trailing 14-Day Moving Average",
            mae=base_mae,
            wape_pct=base_wape,
            bias_pct=base_m["bias_pct"],
            horizon_wape_pct=base_m["horizon_wape_pct"],
            total_predicted_units=base_m["pred_sum"],
        ),
        candidate_model=ModelMetricsOut(
            name=cand_name,
            mae=cand_mae,
            wape_pct=cand_wape,
            bias_pct=cand_m["bias_pct"],
            horizon_wape_pct=cand_m["horizon_wape_pct"],
            total_predicted_units=cand_m["pred_sum"],
        ),
        active_model_selected=selected,
        beats_baseline=beats_baseline,
        candidate_uses_trend=use_trend,
        candidate_uses_festival=use_festival,
        mae_improvement_pct=mae_imp,
        wape_improvement_pct=wape_imp,
        honest_verdict=verdict,
        planning_horizon_metrics=planning_metrics,
        rolling_folds=rolling_folds_out,
        ablation_summary=ablation_summary,
        per_category=per_category,
        sku_samples=sku_samples,
    )


def generate_product_forecasts(
    db: Session,
    *,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    data_basis_filter: Optional[str] = None,
    only_reorder_needed: bool = False,
    as_of_date: Optional[date] = None,
) -> Tuple[List[ProductForecastOut], ForecastEvaluationResponse]:
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    ctx = _build_shared_context(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date
    )
    evaluation = evaluate_forecast_models(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date, _ctx=ctx
    )
    fit_cutoff = ctx.effective_eval_date
    hist_fest_days = _historical_festival_days(ctx.festivals, fit_cutoff)

    use_candidate = evaluation.active_model_selected == "candidate"
    generated_at = datetime.now(timezone.utc)
    period_start = fit_cutoff + timedelta(days=1)
    period_end = fit_cutoff + timedelta(days=7)
    ml_ws_ready = (
        ctx.ml_bundle is not None
        and ctx.ml_bundle[0].get("training_source") == "workspace_pos_retrained"
        and not ctx.is_stale_data
    )
    results: List[ProductForecastOut] = []

    q_clean = search.strip().lower() if search and search.strip() else None
    cat_clean = _norm_cat(category) if category and category != "All" else None

    for inv in ctx.inventories:
        prod = inv.product
        br = inv.branch
        if cat_clean and _norm_cat(prod.category) != cat_clean:
            continue
        if q_clean and (
            q_clean not in prod.name.lower()
            and q_clean not in prod.sku.lower()
            and q_clean not in br.name.lower()
        ):
            continue

        key = (br.id, prod.id)
        series = ctx.daily_sales.get(key, {})
        first_d = ctx.first_sale_date.get(key)
        b_active = ctx.branch_active_days.get(br.id)
        h_days, s_days, t_units, r7, r30 = _series_stats_up_to(
            series, first_d, fit_cutoff, branch_active_days=b_active
        )

        insufficient = (
            h_days < MIN_HISTORY_SPAN_DAYS
            or s_days < MIN_SALE_DAYS
            or t_units < MIN_HISTORY_UNITS
        )

        # Look up supplier & costs
        sp = ctx.supplier_by_product.get(prod.id)
        raw_cost = sp.unit_cost if (sp is not None and sp.unit_cost is not None) else prod.cost_price
        unit_cost = float(raw_cost) if raw_cost is not None else None

        sku_key = (br.id, prod.sku.lower())
        incoming_qty = ctx.confirmed_incoming.get(sku_key, 0)
        pending_qty = ctx.pending_incoming.get(sku_key, 0)
        in_transit_qty = ctx.in_transit_transfers.get(sku_key, 0)
        draft_info = ctx.existing_draft_po.get(sku_key)
        effective_supply = inv.available_quantity + incoming_qty + in_transit_qty

        if insufficient:
            rough_daily = round(t_units / max(1, h_days), 2) if t_units > 0 else 0.0
            _, fest_name, fest_pct, fest_src, fest_days = _predict_candidate_horizon(
                base_daily=rough_daily,
                trend_mult=1.0,
                dow_factors=[1.0] * 7,
                branch=br,
                category_name=prod.category,
                start_date=fit_cutoff + timedelta(days=1),
                horizon_days=30,
                festivals=ctx.festivals,
                learned_uplifts=ctx.learned_uplifts,
                include_trend=False,
                include_festival=True,
                dampen_unlearned_rule=True,
            )
            if fest_name:
                uplift_mult = 1.0 + fest_pct / 100.0
                exp_7 = round(rough_daily * 7.0 * (uplift_mult if (fest_days or 99) <= 7 else 1.0), 1)
                exp_30 = round(rough_daily * 30.0 * uplift_mult, 1)
                data_basis = "rule_based_estimate"
                data_basis_label = "Rule-based Festival + Sparse History"
                conf_level = "Low (Insufficient History)"
            else:
                exp_7 = round(rough_daily * 7.0, 1)
                exp_30 = round(rough_daily * 30.0, 1)
                data_basis = "insufficient_history"
                data_basis_label = "Insufficient History (Policy Fallback)"
                conf_level = "Low (Insufficient History)"

            low_7 = 0.0
            high_7 = round(max(float(inv.minimum_stock_level), exp_7 * 1.8 + 4.0), 1)
            low_30 = 0.0
            high_30 = round(max(float(inv.reorder_level), exp_30 * 1.8 + 8.0), 1)
            weekend_pct = 0.0
            trend_dir = "Insufficient Data"
            model_used = "Insufficient History Policy Fallback"
            explanation_type = "rule_based"

            ss_info = compute_safety_stock_and_rop(
                expected_daily_demand=rough_daily,
                demand_sigma=0.0,
                minimum_stock_level=inv.minimum_stock_level,
                reorder_level=inv.reorder_level,
                has_sufficient_demand_history=False,
                supplier_product=sp,
                supplier_lead_stats=ctx.supplier_lead_stats,
                settings_cfg=ctx.intel_settings,
            )
            lead_time = int(ss_info["lead_time_days"])
            safety_stock = int(ss_info["safety_stock"])
            reorder_point = int(ss_info["reorder_point"])
            planning_days = lead_time + 14
            planning_demand = round(rough_daily * planning_days, 1)
            target_stock = max(
                reorder_point,
                inv.minimum_stock_level * 2,
                math.ceil(planning_demand + safety_stock),
            )
            if fest_name and fest_pct > 0:
                target_stock = math.ceil(target_stock * (1.0 + fest_pct / 200.0))
            raw_rec_qty = (
                max(0, target_stock - effective_supply)
                if (effective_supply <= reorder_point or fest_name is not None)
                else 0
            )
            if ctx.is_stale_data:
                rec_qty = 0
                reason = (
                    f"Replenishment paused: POS data is stale "
                    f"(latest {ctx.latest_pos_sale_date or 'none'}). "
                    f"Policy fallback paused until recent POS sales are synced."
                )
            else:
                rec_qty = raw_rec_qty
                reason = (
                    f"Limited history ({s_days} sale days, {t_units} units); "
                    f"target {target_stock} - on hand ({inv.available_quantity}) "
                    f"- POs ({incoming_qty}) - in-transit transfers ({in_transit_qty}) = {rec_qty}"
                    + (
                        f" · conservative +{fest_pct:.0f}% rule uplift for {fest_name}."
                        if fest_name
                        else "."
                    )
                )
        else:
            base_daily, trend_mult, dow_factors, sigma, trend_dir = _fit_candidate_params(
                series=series,
                first_date=first_d,
                cutoff_date=fit_cutoff,
                hist_fest_days=hist_fest_days,
                branch_active_days=b_active,
            )
            base_const = _predict_baseline_daily(
                series, first_d, fit_cutoff, branch_active_days=b_active
            )

            explanation_type = "rule_based"
            if ml_ws_ready and ctx.ml_bundle is not None:
                ml_bundle, ml_explainer, _ = ctx.ml_bundle
                fest_win = _upcoming_or_recent_festival_window_dates(ctx.festivals)
                fest_dates = _upcoming_festival_dates(ctx.festivals)
                active_sorted = _active_days_up_to(b_active, first_d, fit_cutoff) if first_d else []
                preds_30, _ = predict_horizon_ml_with_shap(
                    bundle=ml_bundle,
                    explainer=ml_explainer,
                    history_by_date=series,
                    active_dates_sorted=active_sorted,
                    start_date=fit_cutoff + timedelta(days=1),
                    horizon_days=30,
                    festival_window_dates=fest_win,
                    upcoming_festival_dates=fest_dates,
                )
                _, fest_name, fest_pct, fest_src, fest_days = _predict_candidate_horizon(
                    base_daily=base_daily,
                    trend_mult=trend_mult,
                    dow_factors=dow_factors,
                    branch=br,
                    category_name=prod.category,
                    start_date=fit_cutoff + timedelta(days=1),
                    horizon_days=30,
                    festivals=ctx.festivals,
                    learned_uplifts=ctx.learned_uplifts,
                    include_trend=True,
                    include_festival=True,
                    dampen_unlearned_rule=True,
                )
                model_used = f"{ml_bundle.get('model_name', 'HistGradientBoostingRegressor')} (Workspace ML)"
                explanation_type = "shap_ml"
            elif use_candidate:
                preds_30, fest_name, fest_pct, fest_src, fest_days = _predict_candidate_horizon(
                    base_daily=base_daily,
                    trend_mult=trend_mult,
                    dow_factors=dow_factors,
                    branch=br,
                    category_name=prod.category,
                    start_date=fit_cutoff + timedelta(days=1),
                    horizon_days=30,
                    festivals=ctx.festivals,
                    learned_uplifts=ctx.learned_uplifts,
                    include_trend=evaluation.candidate_uses_trend,
                    include_festival=evaluation.candidate_uses_festival,
                    dampen_unlearned_rule=True,
                )
                model_used = evaluation.candidate_model.name
                if not evaluation.candidate_uses_trend:
                    trend_dir = "Stable"
            else:
                # Baseline selected (or POS data stale): inspect upcoming festival metadata conservatively
                _, fest_name, fest_pct, fest_src, fest_days = _predict_candidate_horizon(
                    base_daily=base_const,
                    trend_mult=1.0,
                    dow_factors=[1.0] * 7,
                    branch=br,
                    category_name=prod.category,
                    start_date=fit_cutoff + timedelta(days=1),
                    horizon_days=30,
                    festivals=ctx.festivals,
                    learned_uplifts=ctx.learned_uplifts,
                    include_trend=False,
                    include_festival=not ctx.is_stale_data,
                    dampen_unlearned_rule=True,
                )
                if ctx.is_stale_data:
                    preds_30 = [max(0.0, base_const)] * 30
                    fest_name, fest_pct, fest_src, fest_days = None, 0.0, None, None
                else:
                    preds_30, _, _, _, _ = _predict_candidate_horizon(
                        base_daily=base_const,
                        trend_mult=1.0,
                        dow_factors=[1.0] * 7,
                        branch=br,
                        category_name=prod.category,
                        start_date=fit_cutoff + timedelta(days=1),
                        horizon_days=30,
                        festivals=ctx.festivals,
                        learned_uplifts=ctx.learned_uplifts,
                        include_trend=False,
                        include_festival=evaluation.candidate_uses_festival,
                        dampen_unlearned_rule=True,
                    )
                model_used = evaluation.baseline_model.name
                trend_dir = "Stable"

            exp_7 = round(sum(preds_30[:7]), 1)
            exp_30 = round(sum(preds_30), 1)
            expected_daily = round(exp_7 / 7.0, 2)

            margin_7 = max(1.0, 1.28 * sigma * math.sqrt(7))
            margin_30 = max(2.0, 1.28 * sigma * math.sqrt(30))
            low_7 = round(max(0.0, exp_7 - margin_7), 1)
            high_7 = round(exp_7 + margin_7, 1)
            low_30 = round(max(0.0, exp_30 - margin_30), 1)
            high_30 = round(exp_30 + margin_30, 1)

            weekday_avg = sum(dow_factors[:5]) / 5.0
            weekend_avg = sum(dow_factors[5:]) / 2.0
            weekend_pct = round(((weekend_avg - weekday_avg) / max(0.1, weekday_avg)) * 100.0, 1)

            if fest_name and fest_src == "estimated_business_rule":
                data_basis = "hybrid_historical_rule"
                data_basis_label = "Historical-data + Conservative Rule Uplift"
            else:
                data_basis = "historical_data"
                data_basis_label = "Historical-data"

            cv = sigma / max(0.25, expected_daily)
            conf_level = (
                "Low (Rule-Based)"
                if ctx.is_stale_data
                else ("High" if (s_days >= 12 and cv <= 0.75) else "Medium")
            )
            rough_daily = expected_daily

            ss_info = compute_safety_stock_and_rop(
                expected_daily_demand=expected_daily,
                demand_sigma=sigma,
                minimum_stock_level=inv.minimum_stock_level,
                reorder_level=inv.reorder_level,
                has_sufficient_demand_history=True,
                supplier_product=sp,
                supplier_lead_stats=ctx.supplier_lead_stats,
                settings_cfg=ctx.intel_settings,
            )
            lead_time = int(ss_info["lead_time_days"])
            safety_stock = int(ss_info["safety_stock"])
            reorder_point = int(ss_info["reorder_point"])

            planning_days = lead_time + 14
            planning_demand = sum(preds_30[: min(30, planning_days)])
            if planning_days > 30:
                planning_demand += (planning_days - 30) * expected_daily
            target_stock = math.ceil(planning_demand + safety_stock)
            raw_gap = target_stock - effective_supply
            raw_rec_qty = max(0, raw_gap)
            if effective_supply <= inv.minimum_stock_level and raw_rec_qty == 0:
                raw_rec_qty = max(0, reorder_point - effective_supply)

            if ctx.is_stale_data:
                rec_qty = 0
                reason = (
                    f"Automatic replenishment paused: POS feed is {ctx.data_lag_days} days stale "
                    f"(latest sale {ctx.latest_pos_sale_date}). Historical active rate indicates "
                    f"~{planning_demand:.0f} units over {planning_days}d (on hand {inv.available_quantity}, "
                    f"POs {incoming_qty}, in-transit {in_transit_qty})."
                )
            else:
                rec_qty = raw_rec_qty
                reason = (
                    f"Expected {planning_days}d demand ({planning_demand:.0f}) + safety stock ({safety_stock}) "
                    f"- on hand ({inv.available_quantity}) - approved POs ({incoming_qty}) "
                    f"- in-transit transfers ({in_transit_qty})"
                    + (
                        f" · includes {'learned' if fest_src == 'historical_evidence' else 'conservative rule'} +{fest_pct:.0f}% uplift for {fest_name}."
                        if fest_name
                        else "."
                    )
                )

        if data_basis_filter and data_basis_filter != "all" and data_basis != data_basis_filter:
            continue
        if only_reorder_needed and rec_qty <= 0:
            continue

        est_cost = round(rec_qty * unit_cost, 2) if (unit_cost is not None) else None
        calc_breakdown = {
            "current_stock": inv.available_quantity,
            "forecasted_7d_demand": exp_7,
            "forecasted_horizon_demand": round(planning_demand, 1),
            "horizon_days": planning_days,
            "incoming_po_qty": incoming_qty,
            "in_transit_transfer_qty": in_transit_qty,
            "safety_stock": safety_stock,
            "safety_stock_method": ss_info["safety_stock_method"],
            "service_level_z": ss_info["service_level_z"],
            "lead_time_days": lead_time,
            "lead_time_std_days": ss_info["lead_time_std_days"],
            "lead_time_source": ss_info["lead_time_source"],
            "reorder_point": reorder_point,
            "effective_supply": effective_supply,
            "target_stock": target_stock,
            "recommended_order_qty": rec_qty,
            "formula": f"max(0, ceil({planning_demand:.1f} + {safety_stock}) - ({inv.available_quantity} + {incoming_qty} + {in_transit_qty})) = {rec_qty}",
        }

        results.append(
            ProductForecastOut(
                branch_id=br.id,
                branch_code=br.code,
                branch_name=br.name,
                product_id=prod.id,
                sku=prod.sku,
                product_name=prod.name,
                category=prod.category,
                unit_of_measurement=prod.unit_of_measurement,
                expected_daily_demand=rough_daily if insufficient else round(exp_7 / 7.0, 2),
                expected_7d_demand=exp_7,
                confidence_low_7d=low_7,
                confidence_high_7d=high_7,
                expected_30d_demand=exp_30,
                confidence_low_30d=low_30,
                confidence_high_30d=high_30,
                confidence_level=conf_level,
                data_basis=data_basis,
                data_basis_label=data_basis_label,
                model_used=model_used,
                is_insufficient_history=insufficient,
                history_days=h_days,
                sale_days_count=s_days,
                total_history_units=t_units,
                recent_7d_units=r7,
                recent_30d_units=r30,
                weekend_uplift_pct=weekend_pct,
                trend_direction=trend_dir,
                upcoming_festival_name=fest_name,
                upcoming_festival_days=fest_days,
                festival_uplift_pct=fest_pct,
                festival_uplift_source=fest_src,  # type: ignore[arg-type]
                current_stock=inv.available_quantity,
                incoming_po_qty=incoming_qty,
                pending_approval_qty=pending_qty,
                minimum_stock_level=inv.minimum_stock_level,
                reorder_level=inv.reorder_level,
                safety_stock=safety_stock,
                safety_stock_method=str(ss_info["safety_stock_method"]),
                reorder_point=reorder_point,
                lead_time_days=lead_time,
                lead_time_std_days=float(ss_info["lead_time_std_days"]),
                lead_time_source=str(ss_info["lead_time_source"]),
                in_transit_transfer_qty=in_transit_qty,
                recommended_order_qty=rec_qty,
                preferred_supplier_id=sp.supplier_id if sp else None,
                preferred_supplier_name=sp.supplier.name if sp else None,
                unit_cost=unit_cost,
                estimated_purchase_cost=est_cost,
                existing_draft_po_id=draft_info[0] if draft_info else None,
                existing_draft_po_number=draft_info[1] if draft_info else None,
                forecast_generated_at=generated_at,
                forecast_period_start=period_start,
                forecast_period_end=period_end,
                explanation_type=explanation_type,  # type: ignore[arg-type]
                calculation_breakdown=calc_breakdown,
                recommendation_reason=reason,
            )
        )

    results.sort(
        key=lambda r: (
            0 if r.recommended_order_qty > 0 else 1,
            -r.recommended_order_qty,
            -r.expected_30d_demand,
        )
    )
    return results, evaluation


def generate_festival_alerts(
    db: Session,
    *,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
    horizon_days: int = 60,
    category: Optional[str] = None,
    readiness: Optional[str] = None,
    as_of_date: Optional[date] = None,
) -> FestivalAlertsResponse:
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    ctx = _build_shared_context(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date
    )
    fit_cutoff = ctx.effective_eval_date
    hist_fest_days = _historical_festival_days(ctx.festivals, fit_cutoff)

    cat_filter = _norm_cat(category) if category and category != "All" else None
    alerts: List[FestivalDemandAlertOut] = []

    # Find upcoming festival occurrences within horizon_days
    upcoming_pairs: List[Tuple[Festival, FestivalOccurrence, int]] = []
    for fest in ctx.festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            if occ.festival_date < ref_date:
                continue
            days_rem = max(0, (occ.festival_date - ref_date).days)
            if days_rem <= horizon_days:
                upcoming_pairs.append((fest, occ, days_rem))

    upcoming_pairs.sort(key=lambda t: (t[2], t[0].name))

    for fest, occ, days_rem in upcoming_pairs:
        in_lead_window = days_rem <= fest.alert_lead_days
        mapping_by_cat: Dict[str, FestivalCategoryMapping] = {
            _norm_cat(m.category_name): m
            for m in fest.category_mappings
            if m.is_active
        }
        if not mapping_by_cat:
            continue

        for inv in ctx.inventories:
            prod = inv.product
            br = inv.branch
            c_low = _norm_cat(prod.category)
            if c_low not in mapping_by_cat:
                continue
            if cat_filter and c_low != cat_filter:
                continue
            if not festival_applies_to_branch(fest.region, br):
                continue

            mapping = mapping_by_cat[c_low]
            key = (br.id, prod.id)
            series = ctx.daily_sales.get(key, {})
            first_d = ctx.first_sale_date.get(key)
            b_active = ctx.branch_active_days.get(br.id)
            h_days, s_days, t_units, _, _ = _series_stats_up_to(
                series, first_d, fit_cutoff, branch_active_days=b_active
            )

            insufficient = (
                h_days < MIN_HISTORY_SPAN_DAYS
                or s_days < MIN_SALE_DAYS
                or t_units < MIN_HISTORY_UNITS
            )

            sp = ctx.supplier_by_product.get(prod.id)
            lead_time = (
                (sp.lead_time_days or sp.supplier.default_lead_time_days)
                if sp is not None
                else 5
            )
            raw_cost = (
                sp.unit_cost
                if (sp is not None and sp.unit_cost is not None)
                else prod.cost_price
            )
            unit_cost = float(raw_cost) if raw_cost is not None else None

            sku_key = (br.id, prod.sku.lower())
            incoming_qty = ctx.confirmed_incoming.get(sku_key, 0)
            pending_qty = ctx.pending_incoming.get(sku_key, 0)
            draft_info = ctx.existing_draft_po.get(sku_key)

            # Determine learned vs conservative fallback business rule uplift
            learned = ctx.learned_uplifts.get((fest.code, br.id, c_low))
            if learned is not None and learned.sufficient_evidence:
                uplift_pct = learned.observed_uplift_pct
                uplift_source = "historical_evidence"
                uplift_label = f"Historical evidence (+{uplift_pct:.0f}% vs baseline)"
            else:
                uplift_pct = round(min(mapping.expected_uplift_pct, 50.0), 1)
                uplift_source = "estimated_business_rule"
                uplift_label = f"Conservative rule uplift (+{uplift_pct:.0f}%)"

            fest_duration = (
                (occ.festival_date - (occ.start_date or occ.festival_date)).days + 1
            )
            planning_days = max(lead_time + 14, min(40, days_rem + max(3, fest_duration)))

            if insufficient:
                base_daily = round(t_units / max(1, h_days), 2) if t_units > 0 else 0.0
                baseline_horizon = base_daily * planning_days
                expected_demand = round(
                    max(
                        baseline_horizon * (1.0 + uplift_pct / 100.0),
                        inv.reorder_level * (1.0 + uplift_pct / 200.0),
                    ),
                    1,
                )
                safety_stock = inv.minimum_stock_level
                data_basis = "rule_based_estimate" if uplift_source == "estimated_business_rule" else "insufficient_history"
                data_basis_label = (
                    "Rule-based Estimate (Insufficient History)"
                    if uplift_source == "estimated_business_rule"
                    else "Insufficient History"
                )
                confidence = "Low (Insufficient History)"
            else:
                base_daily, _, dow_factors, sigma, _ = _fit_candidate_params(
                    series=series,
                    first_date=first_d,
                    cutoff_date=fit_cutoff,
                    hist_fest_days=hist_fest_days,
                    branch_active_days=b_active,
                )
                expected_sum = 0.0
                for i in range(planning_days):
                    d = ref_date + timedelta(days=i + 1)
                    d_to_fest = (occ.festival_date - d).days
                    if d > occ.festival_date:
                        ramp = 0.0
                    elif d_to_fest <= fest_duration - 1:
                        ramp = 1.0
                    elif d_to_fest <= 10:
                        ramp = max(0.25, 1.0 - (d_to_fest - max(0, fest_duration - 1)) / 12.0)
                    else:
                        ramp = 0.0
                    f_mult = 1.0 + (uplift_pct / 100.0) * ramp
                    expected_sum += max(
                        0.0, base_daily * dow_factors[d.weekday()] * f_mult
                    )
                expected_demand = round(expected_sum, 1)
                base_daily = round(base_daily, 2)
                safety_stock = max(
                    inv.minimum_stock_level,
                    math.ceil(base_daily * ctx.safety_cover_days + 0.5 * sigma * math.sqrt(lead_time)),
                )
                if uplift_source == "historical_evidence":
                    data_basis = "historical_data"
                    data_basis_label = "Historical-data"
                    confidence = "High" if s_days >= 12 else "Medium"
                else:
                    data_basis = "hybrid_historical_rule"
                    data_basis_label = "Historical-data + Conservative Rule Uplift"
                    confidence = "Medium"

            total_need = math.ceil(expected_demand + safety_stock)
            stock_gap = max(0, total_need - inv.available_quantity - incoming_qty)
            suggested_qty = 0 if ctx.is_stale_data else stock_gap

            if ctx.is_stale_data:
                status_label = "Buffer Partial" if inv.available_quantity + incoming_qty < total_need else "Stocked"
            elif suggested_qty == 0:
                status_label = "Stocked"
            elif inv.available_quantity + incoming_qty >= math.ceil(expected_demand * 0.6):
                status_label = "Buffer Partial"
            else:
                status_label = "Action Required"

            if readiness and readiness != "All" and status_label != readiness:
                continue

            est_cost = (
                round(suggested_qty * unit_cost, 2) if unit_cost is not None else None
            )

            uplift_phrase = (
                f"historical evidence (+{uplift_pct:.0f}%)"
                if uplift_source == "historical_evidence"
                else f"conservative rule uplift (+{uplift_pct:.0f}%)"
            )
            if ctx.is_stale_data:
                reason = (
                    f"{fest.name} is approaching in {days_rem} days, but automatic buffer suggestions "
                    f"are paused because POS sales data is stale (latest {ctx.latest_pos_sale_date}). "
                    f"Projected need ~{expected_demand:.0f} ({uplift_phrase}); sync POS bills first."
                )
            elif suggested_qty > 0:
                reason = (
                    f"{fest.name} is approaching in {days_rem} days. Demand for {prod.category} "
                    f"({prod.name}) at {br.name} is projected at {expected_demand:.0f} units ({uplift_phrase}). "
                    f"Current stock ({inv.available_quantity}) and approved incoming orders ({incoming_qty}) "
                    f"leave an estimated gap of {stock_gap} units including {safety_stock} safety stock. "
                    f"Review suggested order of +{suggested_qty} units."
                )
            else:
                reason = (
                    f"{fest.name} is in {days_rem} days. Current stock ({inv.available_quantity}) and "
                    f"approved incoming orders ({incoming_qty}) cover projected demand ({expected_demand:.0f}) "
                    f"+ safety stock ({safety_stock})."
                )

            alerts.append(
                FestivalDemandAlertOut(
                    alert_id=f"fest-{occ.id}-{br.id}-{prod.id}",
                    festival_id=fest.id,
                    festival_code=fest.code,
                    festival_name=fest.name,
                    festival_category=fest.festival_category,
                    region=fest.region,
                    festival_date=occ.festival_date,
                    start_date=occ.start_date,
                    end_date=occ.end_date,
                    days_remaining=days_rem,
                    alert_lead_days=fest.alert_lead_days,
                    in_lead_window=in_lead_window,
                    branch_id=br.id,
                    branch_code=br.code,
                    branch_name=br.name,
                    branch_region=br.region,
                    product_id=prod.id,
                    sku=prod.sku,
                    product_name=prod.name,
                    category=prod.category,
                    unit_of_measurement=prod.unit_of_measurement,
                    baseline_daily_demand=base_daily,
                    expected_demand=expected_demand,
                    planning_days=planning_days,
                    uplift_pct=uplift_pct,
                    uplift_source=uplift_source,  # type: ignore[arg-type]
                    uplift_label=uplift_label,
                    data_basis=data_basis,  # type: ignore[arg-type]
                    data_basis_label=data_basis_label,
                    current_stock=inv.available_quantity,
                    incoming_po_qty=incoming_qty,
                    pending_approval_qty=pending_qty,
                    safety_stock=safety_stock,
                    lead_time_days=lead_time,
                    estimated_stock_gap=stock_gap,
                    suggested_order_qty=suggested_qty,
                    preferred_supplier_id=sp.supplier_id if sp else None,
                    preferred_supplier_name=sp.supplier.name if sp else None,
                    unit_cost=unit_cost,
                    cost_is_available=unit_cost is not None,
                    estimated_purchase_cost=est_cost,
                    forecast_confidence=confidence,
                    readiness_status=status_label,  # type: ignore[arg-type]
                    existing_draft_po_id=draft_info[0] if draft_info else None,
                    existing_draft_po_number=draft_info[1] if draft_info else None,
                    reason=reason,
                )
            )

    # Prioritize alerts within lead window & with largest order deficits
    alerts.sort(
        key=lambda a: (
            0 if a.in_lead_window else 1,
            0 if a.readiness_status == "Action Required" else (1 if a.readiness_status == "Buffer Partial" else 2),
            a.days_remaining,
            -a.suggested_order_qty,
        )
    )

    # Group into Festival summaries
    grouped: Dict[Tuple[int, date], List[FestivalDemandAlertOut]] = {}
    for al in alerts:
        grouped.setdefault((al.festival_id, al.festival_date), []).append(al)

    summaries: List[FestivalSummaryOut] = []
    for (fid, fdate), group in grouped.items():
        first = group[0]
        exp_sum = round(sum(a.expected_demand for a in group), 1)
        stk_sum = sum(a.current_stock for a in group)
        inc_sum = sum(a.incoming_po_qty for a in group)
        gap_sum = sum(a.estimated_stock_gap for a in group)
        sug_sum = sum(a.suggested_order_qty for a in group)
        cost_sum = round(sum(a.estimated_purchase_cost or 0.0 for a in group), 2)
        act_cnt = sum(1 for a in group if a.readiness_status == "Action Required")

        if sug_sum == 0:
            s_status = "Stocked"
        elif act_cnt > 0:
            s_status = "Action Required"
        else:
            s_status = "Buffer Partial"

        summaries.append(
            FestivalSummaryOut(
                summary_id=f"sum-{fid}-{fdate.isoformat()}",
                festival_id=fid,
                festival_code=first.festival_code,
                festival_name=first.festival_name,
                festival_date=fdate,
                start_date=first.start_date,
                end_date=first.end_date,
                days_remaining=first.days_remaining,
                alert_lead_days=first.alert_lead_days,
                in_lead_window=first.in_lead_window,
                region=first.region,
                impacted_branch_ids=sorted({a.branch_id for a in group}),
                affected_categories=sorted({a.category for a in group}),
                affected_products=list(dict.fromkeys(a.product_name for a in group)),
                sku_alert_count=len(group),
                action_required_count=act_cnt,
                expected_demand_units=exp_sum,
                current_stock_units=stk_sum,
                incoming_po_units=inc_sum,
                estimated_stock_gap_units=gap_sum,
                suggested_order_qty=sug_sum,
                estimated_purchase_cost=cost_sum,
                avg_uplift_pct=round(sum(a.uplift_pct for a in group) / len(group), 1),
                has_estimated_rule_uplift=any(
                    a.uplift_source == "estimated_business_rule" for a in group
                ),
                has_historical_evidence=any(
                    a.uplift_source == "historical_evidence" for a in group
                ),
                readiness_status=s_status,  # type: ignore[arg-type]
                top_alert=first,
            )
        )

    summaries.sort(key=lambda s: (0 if s.in_lead_window else 1, s.days_remaining, -s.suggested_order_qty))

    return FestivalAlertsResponse(
        scope="all" if branch_id is None else branch_id,
        as_of_date=ref_date,
        latest_pos_sale_date=ctx.latest_pos_sale_date,
        data_lag_days=ctx.data_lag_days,
        is_stale_data=ctx.is_stale_data,
        any_branch_stale=ctx.freshness.any_branch_stale,
        any_branch_missing_history=ctx.freshness.any_branch_missing_history,
        active_branch_count=ctx.freshness.active_branch_count,
        fresh_branch_count=ctx.freshness.fresh_branch_count,
        stale_branch_count=ctx.freshness.stale_branch_count,
        missing_history_branch_count=ctx.freshness.missing_history_branch_count,
        branch_freshness=ctx.freshness.branch_freshness,
        stale_data_warning=ctx.stale_data_warning,
        replenishment_paused=ctx.is_stale_data,
        horizon_days=horizon_days,
        total_alerts=len(alerts),
        action_required_count=sum(1 for a in alerts if a.readiness_status == "Action Required"),
        total_suggested_units=sum(a.suggested_order_qty for a in alerts),
        total_estimated_cost=round(sum(a.estimated_purchase_cost or 0.0 for a in alerts), 2),
        summaries=summaries,
        items=alerts,
    )


def _upcoming_or_recent_festival_window_dates(
    festivals: Iterable[EffectiveFestival],
) -> set[date]:
    days: set[date] = set()
    for fest in festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            start_d = (occ.start_date or occ.festival_date) - timedelta(days=7)
            end_d = occ.festival_date
            cur = start_d
            while cur <= end_d:
                days.add(cur)
                cur += timedelta(days=1)
    return days


def _upcoming_festival_dates(festivals: Iterable[EffectiveFestival]) -> List[date]:
    dates: List[date] = []
    for fest in festivals:
        if not fest.is_active:
            continue
        for occ in fest.occurrences:
            dates.append(occ.festival_date)
    return sorted(set(dates))


def get_product_forecast_detail(
    db: Session,
    *,
    branch_id: str,
    product_id: int,
    business_id: Optional[int] = None,
    as_of_date: Optional[date] = None,
) -> Optional[ProductForecastDetailResponse]:
    """
    Build 7-day daily demand forecast alongside 21-day actual historical sales
    and genuine SHAP TreeExplainer feature contributions (when workspace ML model
    is active) or transparent rule-based feature attribution otherwise.
    """
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    ctx = _build_shared_context(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date
    )
    forecasts, evaluation = generate_product_forecasts(
        db, branch_id=branch_id, business_id=business_id, as_of_date=ref_date
    )
    fc = next(
        (f for f in forecasts if f.branch_id == branch_id and f.product_id == product_id),
        None,
    )
    inv = next(
        (i for i in ctx.inventories if i.branch_id == branch_id and i.product_id == product_id),
        None,
    )
    if fc is None or inv is None:
        return None

    fit_cutoff = ctx.effective_eval_date
    series = ctx.daily_sales.get((branch_id, product_id), {})
    first_d = ctx.first_sale_date.get((branch_id, product_id))
    b_active = ctx.branch_active_days.get(branch_id)
    hist_fest_days = _historical_festival_days(ctx.festivals, fit_cutoff)

    # 1. Historical daily actuals (last 21 days ending fit_cutoff)
    hist_start = fit_cutoff - timedelta(days=20)
    historical_daily: List[HistoricalDailySaleOut] = []
    for offset in range(21):
        d = hist_start + timedelta(days=offset)
        historical_daily.append(
            HistoricalDailySaleOut(
                date=d,
                day_label=d.strftime("%b %d"),
                actual_units=int(series.get(d, 0)),
            )
        )

    # 2. Next 7 days daily predictions + SHAP or Rule-Based Explanation
    period_start = fit_cutoff + timedelta(days=1)
    period_end = fit_cutoff + timedelta(days=7)
    generated_at = datetime.now(timezone.utc)

    ml_ws_ready = (
        ctx.ml_bundle is not None
        and ctx.ml_bundle[0].get("training_source") == "workspace_pos_retrained"
        and not ctx.is_stale_data
        and not fc.is_insufficient_history
    )

    daily_predictions: List[DailyForecastPointOut] = []
    if ml_ws_ready and ctx.ml_bundle is not None:
        ml_bundle, ml_explainer, _ = ctx.ml_bundle
        active_sorted = _active_days_up_to(b_active, first_d, fit_cutoff) if first_d else []
        preds_7, shap_raw = predict_horizon_ml_with_shap(
            bundle=ml_bundle,
            explainer=ml_explainer,
            history_by_date=series,
            active_dates_sorted=active_sorted,
            start_date=period_start,
            horizon_days=7,
            festival_window_dates=_upcoming_or_recent_festival_window_dates(ctx.festivals),
            upcoming_festival_dates=_upcoming_festival_dates(ctx.festivals),
        )
        _, _, _, sigma, _ = _fit_candidate_params(
            series=series,
            first_date=first_d,
            cutoff_date=fit_cutoff,
            hist_fest_days=hist_fest_days,
            branch_active_days=b_active,
        )
        for i in range(7):
            d = period_start + timedelta(days=i)
            f_mult, f_name, f_pct, _, _ = _festival_multiplier_for_day(
                target_date=d,
                branch=inv.branch,
                category_name=inv.product.category,
                festivals=ctx.festivals,
                learned_uplifts=ctx.learned_uplifts,
            )
            p_val = round(max(0.0, preds_7[i]), 2)
            margin = max(0.5, 1.28 * sigma)
            daily_predictions.append(
                DailyForecastPointOut(
                    date=d,
                    day_label=d.strftime("%a %d"),
                    predicted_demand=p_val,
                    lower_bound=round(max(0.0, p_val - margin), 2),
                    upper_bound=round(p_val + margin, 2),
                    is_weekend=d.weekday() >= 5,
                    festival_name=f_name,
                    festival_uplift_pct=f_pct if f_mult > 1.0 else 0.0,
                )
            )
        drivers = [
            ExplanationDriverOut(
                feature=d["feature"],
                label=d["label"],
                feature_value=float(d["feature_value"]),
                shap_value=float(d["shap_value"]),
                impact_score=round(abs(float(d["shap_value"])), 3),
                direction=d["direction"],  # type: ignore[arg-type]
                reason=d["reason"],
            )
            for d in shap_raw["top_drivers"]
        ]
        explanation = ForecastExplanationOut(
            explanation_type="shap_ml",
            model_name=str(shap_raw["model_name"]),
            model_source="workspace_pos_retrained",
            base_value=float(shap_raw["base_value"]),
            predicted_daily_mean=float(shap_raw["predicted_daily_mean"]),
            summary=(
                f"SHAP TreeExplainer attribution for {inv.product.name} at {inv.branch.name} "
                f"(baseline expected {shap_raw['base_value']:.2f}/day -> model forecast "
                f"{shap_raw['predicted_daily_mean']:.2f}/day)."
            ),
            drivers=drivers,
        )
    else:
        # Statistical or Insufficient-History Rule-Based Forecast + Transparent Rule Attribution
        if fc.is_insufficient_history:
            rough = fc.expected_daily_demand
            preds_7 = [rough] * 7
            sigma = max(0.5, rough * 0.5)
        else:
            base_daily, trend_mult, dow_factors, sigma, _ = _fit_candidate_params(
                series=series,
                first_date=first_d,
                cutoff_date=fit_cutoff,
                hist_fest_days=hist_fest_days,
                branch_active_days=b_active,
            )
            use_cand = evaluation.active_model_selected == "candidate"
            preds_7, _, _, _, _ = _predict_candidate_horizon(
                base_daily=base_daily if use_cand else _predict_baseline_daily(series, first_d, fit_cutoff, b_active),
                trend_mult=trend_mult if use_cand else 1.0,
                dow_factors=dow_factors if use_cand else [1.0] * 7,
                branch=inv.branch,
                category_name=inv.product.category,
                start_date=period_start,
                horizon_days=7,
                festivals=ctx.festivals,
                learned_uplifts=ctx.learned_uplifts,
                include_trend=use_cand and evaluation.candidate_uses_trend,
                include_festival=(not ctx.is_stale_data) and evaluation.candidate_uses_festival,
                dampen_unlearned_rule=True,
            )

        for i in range(7):
            d = period_start + timedelta(days=i)
            f_mult, f_name, f_pct, _, _ = _festival_multiplier_for_day(
                target_date=d,
                branch=inv.branch,
                category_name=inv.product.category,
                festivals=ctx.festivals,
                learned_uplifts=ctx.learned_uplifts,
            )
            p_val = round(max(0.0, preds_7[i]), 2)
            margin = max(0.5, 1.28 * sigma)
            daily_predictions.append(
                DailyForecastPointOut(
                    date=d,
                    day_label=d.strftime("%a %d"),
                    predicted_demand=p_val,
                    lower_bound=round(max(0.0, p_val - margin), 2),
                    upper_bound=round(p_val + margin, 2),
                    is_weekend=d.weekday() >= 5,
                    festival_name=f_name,
                    festival_uplift_pct=f_pct if f_mult > 1.0 else 0.0,
                )
            )

        r7_daily = round(fc.recent_7d_units / 7.0, 2)
        r30_daily = round(fc.recent_30d_units / 30.0, 2)
        rule_drivers = [
            ExplanationDriverOut(
                feature="recent_7d_units",
                label="Recent 7-Day POS Velocity",
                feature_value=r7_daily,
                shap_value=None,
                impact_score=round(r7_daily, 2),
                direction="positive" if r7_daily >= r30_daily else "negative",
                reason=f"7-day POS sales averaged {r7_daily}/day ({fc.recent_7d_units} units) vs 30-day average {r30_daily}/day",
            ),
            ExplanationDriverOut(
                feature="weekend_uplift_pct",
                label="Weekend vs Weekday Pattern",
                feature_value=fc.weekend_uplift_pct,
                shap_value=None,
                impact_score=round(abs(fc.weekend_uplift_pct) / 10.0, 2),
                direction="positive" if fc.weekend_uplift_pct > 2 else ("negative" if fc.weekend_uplift_pct < -2 else "neutral"),
                reason=f"Weekend sales show {fc.weekend_uplift_pct:+.1f}% variance relative to weekdays",
            ),
            ExplanationDriverOut(
                feature="current_stock_vs_demand",
                label="Stock Coverage vs 7d Demand",
                feature_value=float(fc.current_stock),
                shap_value=None,
                impact_score=round(abs(fc.expected_7d_demand - fc.current_stock), 2),
                direction="negative" if fc.current_stock < fc.expected_7d_demand else "positive",
                reason=f"On-hand ({fc.current_stock}u) + incoming POs ({fc.incoming_po_qty}u) + in-transit ({fc.in_transit_transfer_qty}u) vs 7d forecast ({fc.expected_7d_demand}u)",
            ),
        ]
        if fc.upcoming_festival_name:
            rule_drivers.append(
                ExplanationDriverOut(
                    feature="festival_uplift_pct",
                    label=f"Festival Window ({fc.upcoming_festival_name})",
                    feature_value=fc.festival_uplift_pct,
                    shap_value=None,
                    impact_score=round(fc.festival_uplift_pct / 10.0, 2),
                    direction="positive",
                    reason=f"Upcoming {fc.upcoming_festival_name} applies +{fc.festival_uplift_pct:.0f}% uplift ({fc.festival_uplift_source})",
                )
            )

        explanation = ForecastExplanationOut(
            explanation_type="rule_based",
            model_name=fc.model_used,
            model_source="statistical_or_policy_fallback",
            base_value=None,
            predicted_daily_mean=fc.expected_daily_demand,
            summary=(
                "Rule-based / statistical explanation (not ML SHAP): "
                + (
                    "insufficient historical POS horizon; using conservative policy fallback."
                    if fc.is_insufficient_history
                    else "computed from weighted POS velocity, day-of-week factors, and festival rules. Retrain workspace ML model to enable TreeExplainer SHAP attributions."
                )
            ),
            drivers=rule_drivers,
        )

    return ProductForecastDetailResponse(
        forecast=fc,
        forecast_generated_at=generated_at,
        forecast_period_start=period_start,
        forecast_period_end=period_end,
        historical_daily=historical_daily,
        daily_predictions=daily_predictions,
        explanation=explanation,
    )
