from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.base import Base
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
    Supplier,
    SupplierProduct,
    User,
    WorkspaceBusiness,
)
from app.services.forecasting import (
    _festival_multiplier_for_day,
    _fit_candidate_params,
    _historical_festival_days,
    compute_learned_festival_uplifts,
    evaluate_forecast_models,
    generate_festival_alerts,
    generate_product_forecasts,
)


@pytest.fixture()
def mem_db() -> Session:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()
    try:
        owner = User(
            id=1,
            username="owner_test",
            email="owner@test.local",
            full_name="Owner Test",
            password_hash="x",
            role="owner_admin",
            is_active=True,
        )
        db.add(owner)
        db.flush()

        biz = WorkspaceBusiness(
            id=1,
            owner_user_id=1,
            business_name="Test Retail Pvt Ltd",
            trade_name="Test Retail",
            registration_number="REG-TEST-001",
            business_category="Multi-Category Retail",
            registered_address="123 MG Road, Mumbai",
            contact_phone="+91-9876543210",
            contact_email="contact@test.local",
            challenge_code="AP-TEST-1234",
            verification_status="Approved",
        )
        db.add(biz)
        db.add(AppSettings(id=1, business_id=1, safety_cover_days=5, default_tax_rate_pct=12.0))

        branch = Branch(
            id="br-mum",
            business_id=1,
            code="MUM-01",
            name="Mumbai Flagship",
            city="Mumbai",
            region="West",
            manager_name="Mgr",
            is_active=True,
        )
        db.add(branch)

        prod = Product(
            id=10,
            business_id=1,
            name="Artisan Chocolate",
            sku="TST-CHC-01",
            barcode="89000010",
            category="Chocolates",
            brand="Verve",
            unit_of_measurement="box",
            cost_price=Decimal("200.00"),
            selling_price=Decimal("400.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        zero_prod = Product(
            id=11,
            business_id=1,
            name="Zero Holdout Item",
            sku="TST-ZER-02",
            barcode="89000011",
            category="Snacks",
            brand="Verve",
            unit_of_measurement="pack",
            cost_price=Decimal("50.00"),
            selling_price=Decimal("100.00"),
            tax_percentage=Decimal("5.00"),
            status="active",
        )
        db.add_all([prod, zero_prod])

        sup = Supplier(
            id=1,
            business_id=1,
            code="SUP-01",
            name="Test Supplier",
            contact_person="Rep",
            phone="9999999999",
            email="sup@test.local",
            address="Mumbai",
            default_lead_time_days=4,
            status="active",
        )
        db.add(sup)
        db.add(SupplierProduct(supplier_id=1, product_id=10, unit_cost=Decimal("190.00"), lead_time_days=4, is_preferred=True))

        db.add(
            BranchInventory(
                branch_id="br-mum",
                product_id=10,
                available_quantity=5,
                minimum_stock_level=10,
                reorder_level=20,
            )
        )
        db.add(
            BranchInventory(
                branch_id="br-mum",
                product_id=11,
                available_quantity=15,
                minimum_stock_level=5,
                reorder_level=10,
            )
        )
        db.commit()
        yield db
    finally:
        db.close()
        engine.dispose()


def _add_bill(
    db: Session,
    *,
    bill_no: str,
    day: date,
    product_id: int,
    sku: str,
    category: str,
    qty: int,
    status: str = "Paid",
) -> None:
    bill = PosBill(
        bill_number=bill_no,
        branch_id="br-mum",
        cashier_user_id=1,
        cashier_name="Cashier",
        customer_name="Walk-in",
        payment_method="UPI",
        subtotal=float(qty * 100),
        discount_amount=0.0,
        tax_amount=0.0,
        total_amount=float(qty * 100),
        status=status,
        created_at=datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc),
    )
    bill.items.append(
        PosBillItem(
            product_id=product_id,
            sku=sku,
            product_name=sku,
            category=category,
            quantity=qty,
            unit_price=100.0,
            cost_price_at_sale=50.0,
            discount_amount=0.0,
            tax_amount=0.0,
            net_sales_amount=float(qty * 100),
            line_total=float(qty * 100),
        )
    )
    db.add(bill)


def test_stale_pos_data_warning_and_replenishment_pause(mem_db: Session):
    end_day = date(2026, 11, 30)
    for i in range(30):
        d = end_day - timedelta(days=i)
        _add_bill(
            mem_db,
            bill_no=f"STALE-{i}",
            day=d,
            product_id=10,
            sku="TST-CHC-01",
            category="Chocolates",
            qty=4 if d.weekday() >= 5 else 2,
        )
    mem_db.add(
        Festival(
            id=1,
            business_id=1,
            code="WINTER_TEST",
            name="Winter Test",
            festival_category="Seasonal",
            region="All India",
            alert_lead_days=30,
            default_uplift_pct=40.0,
            is_active=True,
            occurrences=[FestivalOccurrence(year=2026, festival_date=date(2026, 12, 20))],
            category_mappings=[FestivalCategoryMapping(category_name="Chocolates", expected_uplift_pct=50.0, priority="High", is_active=True)],
        )
    )
    mem_db.commit()

    # Stale query: 5 days past latest POS bill -> warning shown, accuracy promotion & orders paused
    stale_as_of = date(2026, 12, 5)
    fc_items, ev_stale = generate_product_forecasts(mem_db, business_id=1, as_of_date=stale_as_of)
    al_stale = generate_festival_alerts(mem_db, business_id=1, horizon_days=30, as_of_date=stale_as_of)

    assert ev_stale.latest_pos_sale_date == date(2026, 11, 30)
    assert ev_stale.data_lag_days == 5
    assert ev_stale.is_stale_data is True
    assert ev_stale.stale_data_warning is not None
    assert ev_stale.evaluation_is_reliable is False
    assert ev_stale.beats_baseline is False
    assert ev_stale.active_model_selected == "baseline"
    assert all(it.recommended_order_qty == 0 for it in fc_items)
    assert al_stale.is_stale_data is True
    assert al_stale.replenishment_paused is True
    assert al_stale.total_suggested_units == 0

    # Fresh query anchored to active date -> lag=0, replenishment active
    fc_fresh, ev_fresh = generate_product_forecasts(mem_db, business_id=1, as_of_date=end_day)
    al_fresh = generate_festival_alerts(mem_db, business_id=1, horizon_days=30, as_of_date=end_day)
    assert ev_fresh.is_stale_data is False
    assert ev_fresh.data_lag_days == 0
    assert any(it.recommended_order_qty > 0 for it in fc_fresh)
    assert al_fresh.replenishment_paused is False
    assert al_fresh.total_suggested_units > 0


def test_missing_unrecorded_dates_not_treated_as_zero_sales(mem_db: Session):
    # 25 active trading days followed by a 4-day unrecorded sync gap inside the trailing 14d window
    for i in range(4, 29):
        d = date(2026, 11, 30) - timedelta(days=i)
        _add_bill(
            mem_db,
            bill_no=f"GAP-{i}",
            day=d,
            product_id=10,
            sku="TST-CHC-01",
            category="Chocolates",
            qty=4,
        )
    mem_db.commit()

    fc_items, ev = generate_product_forecasts(mem_db, business_id=1, as_of_date=date(2026, 11, 30))
    choco = next(it for it in fc_items if it.sku == "TST-CHC-01")

    # Active rate is 4/day -> unrecorded 4-day gap must NOT drag daily demand down to ~2.8/day
    assert choco.expected_daily_demand == pytest.approx(4.0, abs=0.25)
    assert ev.latest_pos_sale_date == date(2026, 11, 26)
    assert ev.is_stale_data is True  # 4 days lag > 2


def test_learned_festival_uplift_denominator_and_minimum_evidence(mem_db: Session):
    fest = Festival(
        id=2,
        business_id=1,
        code="DIWALI",
        name="Diwali",
        festival_category="Cultural",
        region="All India",
        alert_lead_days=28,
        default_uplift_pct=60.0,
        is_active=True,
        occurrences=[
            FestivalOccurrence(
                year=2026,
                festival_date=date(2026, 11, 8),
                start_date=date(2026, 11, 6),
                end_date=date(2026, 11, 10),
            )
        ],
        category_mappings=[
            FestivalCategoryMapping(
                category_name="Chocolates",
                expected_uplift_pct=60.0,
                priority="High",
                is_active=True,
            )
        ],
    )
    mem_db.add(fest)

    # Only 10 days of baseline history (Oct 20..Oct 29) before pre-festival window (Oct 30..Nov 8):
    # baseline = 2 units/day (20 total); festival = 4 units/day (40 total) -> true uplift ~100% (shrunk), NOT >200%
    for i in range(10):
        d = date(2026, 10, 20) + timedelta(days=i)
        _add_bill(mem_db, bill_no=f"DBASE-{i}", day=d, product_id=10, sku="TST-CHC-01", category="Chocolates", qty=2)
    for i in range(10):
        d = date(2026, 10, 30) + timedelta(days=i)
        _add_bill(mem_db, bill_no=f"DFEST-{i}", day=d, product_id=10, sku="TST-CHC-01", category="Chocolates", qty=4)
    mem_db.commit()

    inv = mem_db.query(BranchInventory).filter_by(product_id=10).one()
    daily_sales = {(inv.branch_id, 10): {}}
    branch_days = {inv.branch_id: set()}
    for i in range(10):
        d1 = date(2026, 10, 20) + timedelta(days=i)
        d2 = date(2026, 10, 30) + timedelta(days=i)
        daily_sales[(inv.branch_id, 10)][d1] = 2
        daily_sales[(inv.branch_id, 10)][d2] = 4
        branch_days[inv.branch_id].update({d1, d2})

    _, rows_short = compute_learned_festival_uplifts(
        festivals=[fest],
        inventories=[inv],
        daily_sales=daily_sales,
        cutoff_date=date(2026, 11, 10),
        branch_active_days=branch_days,
    )
    assert len(rows_short) == 1
    assert rows_short[0].baseline_daily_units == pytest.approx(2.0, abs=0.01)
    assert rows_short[0].sufficient_evidence is False  # < 14 active baseline days

    # Extend baseline to 16 days (>= 14 required) -> baseline stays 2.0/day and becomes sufficient
    for i in range(1, 7):
        d = date(2026, 10, 20) - timedelta(days=i)
        daily_sales[(inv.branch_id, 10)][d] = 2
        branch_days[inv.branch_id].add(d)

    _, rows_full = compute_learned_festival_uplifts(
        festivals=[fest],
        inventories=[inv],
        daily_sales=daily_sales,
        cutoff_date=date(2026, 11, 10),
        branch_active_days=branch_days,
    )
    assert rows_full[0].baseline_daily_units == pytest.approx(2.0, abs=0.01)
    assert rows_full[0].pre_festival_daily_units == pytest.approx(4.0, abs=0.01)
    assert rows_full[0].sufficient_evidence is True
    assert rows_full[0].observed_uplift_pct < 100.0


def test_zero_post_festival_uplift_and_no_future_lookahead(mem_db: Session):
    fest = Festival(
        id=3,
        business_id=1,
        code="DIWALI",
        name="Diwali",
        festival_category="Cultural",
        region="All India",
        alert_lead_days=28,
        default_uplift_pct=60.0,
        is_active=True,
        occurrences=[
            FestivalOccurrence(
                year=2026,
                festival_date=date(2026, 11, 8),
                start_date=date(2026, 11, 6),
                end_date=date(2026, 11, 10),
            )
        ],
        category_mappings=[
            FestivalCategoryMapping(
                category_name="Chocolates",
                expected_uplift_pct=60.0,
                priority="High",
                is_active=True,
            )
        ],
    )
    branch = mem_db.query(Branch).filter_by(id="br-mum").one()

    mult_peak, *_ = _festival_multiplier_for_day(
        target_date=date(2026, 11, 8),
        branch=branch,
        category_name="Chocolates",
        festivals=[fest],
        learned_uplifts={},
    )
    mult_post_1, *_ = _festival_multiplier_for_day(
        target_date=date(2026, 11, 9),
        branch=branch,
        category_name="Chocolates",
        festivals=[fest],
        learned_uplifts={},
    )
    mult_post_2, *_ = _festival_multiplier_for_day(
        target_date=date(2026, 11, 10),
        branch=branch,
        category_name="Chocolates",
        festivals=[fest],
        learned_uplifts={},
    )
    assert mult_peak > 1.0
    assert mult_post_1 == 1.0
    assert mult_post_2 == 1.0

    # No 7-day lookahead past cutoff_date=2026-11-04 when festival is 2026-11-08
    hist_days = _historical_festival_days([fest], date(2026, 11, 4))
    assert date(2026, 11, 4) not in hist_days
    assert date(2026, 11, 3) not in hist_days


def test_symmetric_festival_exclusion_prevents_post_festival_trend_spike():
    series = {}
    active_days = set()
    # Flat 4/day except festival spike 10/day on Nov 1..Nov 7, then flat 4/day Nov 8..Nov 21
    start = date(2026, 10, 10)
    cutoff = date(2026, 11, 21)
    hist_fest = {date(2026, 11, 1) + timedelta(days=i) for i in range(7)}
    d = start
    while d <= cutoff:
        series[d] = 10 if d in hist_fest else 4
        active_days.add(d)
        d += timedelta(days=1)

    base_daily, trend_mult, _, _, trend_dir = _fit_candidate_params(
        series=series,
        first_date=start,
        cutoff_date=cutoff,
        hist_fest_days=hist_fest,
        branch_active_days=active_days,
    )
    assert base_daily == pytest.approx(4.0, abs=0.05)
    assert trend_mult == pytest.approx(1.0, abs=0.02)
    assert trend_dir == "Stable"


def test_zero_actual_wape_is_none_and_high_error_never_promotes(mem_db: Session):
    # Product 11 has only training sales (Oct 15..Nov 20), 0 sales in holdout (Nov 24..Nov 30),
    # while branch stays active via Product 10 -> zero actuals for Snacks category & TST-ZER-02 SKU.
    for i in range(47):
        d = date(2026, 10, 15) + timedelta(days=i)
        _add_bill(mem_db, bill_no=f"ACT-{i}", day=d, product_id=10, sku="TST-CHC-01", category="Chocolates", qty=2)
        if d <= date(2026, 11, 15):
            _add_bill(mem_db, bill_no=f"ZER-{i}", day=d, product_id=11, sku="TST-ZER-02", category="Snacks", qty=3)
    mem_db.commit()

    ev = evaluate_forecast_models(mem_db, business_id=1, as_of_date=date(2026, 11, 30), holdout_days=7)
    snacks_cat = next(c for c in ev.per_category if c.category == "Snacks")
    assert snacks_cat.total_actual_units == 0
    assert snacks_cat.baseline_wape_pct is None
    assert snacks_cat.candidate_wape_pct is None
    assert snacks_cat.baseline_bias_pct is None
    assert snacks_cat.candidate_bias_pct is None
    assert snacks_cat.beats_baseline is False

    zero_sku = next(s for s in ev.sku_samples if s.sku == "TST-ZER-02")
    assert zero_sku.actual_holdout_units == 0
    assert zero_sku.baseline_wape_pct is None
    assert zero_sku.candidate_wape_pct is None
    assert zero_sku.beats_baseline is False

    # Extreme spike/drop (>100% WAPE) must NEVER promote candidate even if lower than baseline
    mem_db.query(PosBillItem).delete()
    mem_db.query(PosBill).delete()
    for i in range(47):
        d = date(2026, 10, 15) + timedelta(days=i)
        qty = 20 if d <= date(2026, 11, 23) else (1 if i == 46 else 0)
        _add_bill(mem_db, bill_no=f"HIGH-{i}", day=d, product_id=10, sku="TST-CHC-01", category="Chocolates", qty=qty)
    mem_db.commit()

    ev_high = evaluate_forecast_models(mem_db, business_id=1, as_of_date=date(2026, 11, 30), holdout_days=7)
    assert ev_high.candidate_model.wape_pct is not None
    assert ev_high.candidate_model.wape_pct >= 100.0
    assert ev_high.evaluation_is_reliable is False
    assert ev_high.beats_baseline is False
    assert ev_high.active_model_selected == "baseline"


def test_rolling_origin_backtest_regimes_and_feature_ablation(mem_db: Session):
    # 50 days (Oct 12..Nov 30) with weekday=2 / weekend=5 and a Diwali spike Nov 3..Nov 8 -> flat post-Diwali
    fest = Festival(
        id=4,
        business_id=1,
        code="DIWALI",
        name="Diwali",
        festival_category="Cultural",
        region="All India",
        alert_lead_days=28,
        default_uplift_pct=60.0,
        is_active=True,
        occurrences=[
            FestivalOccurrence(
                year=2026,
                festival_date=date(2026, 11, 8),
                start_date=date(2026, 11, 6),
                end_date=date(2026, 11, 10),
            )
        ],
        category_mappings=[
            FestivalCategoryMapping(category_name="Chocolates", expected_uplift_pct=60.0, priority="High", is_active=True)
        ],
    )
    mem_db.add(fest)

    start = date(2026, 10, 12)
    for i in range(50):
        d = start + timedelta(days=i)
        qty = 5 if d.weekday() >= 5 else 2
        if date(2026, 11, 3) <= d <= date(2026, 11, 8):
            qty += 3
        _add_bill(mem_db, bill_no=f"RB-{i}", day=d, product_id=10, sku="TST-CHC-01", category="Chocolates", qty=qty)
    mem_db.commit()

    ev = evaluate_forecast_models(mem_db, business_id=1, as_of_date=date(2026, 11, 30), holdout_days=7)
    assert ev.is_stale_data is False
    assert ev.evaluation_is_reliable is True
    assert len(ev.rolling_folds) == 4
    regimes = {rf.regime for rf in ev.rolling_folds}
    assert {"festival", "post_festival", "normal"}.issubset(regimes)

    variant_keys = {ab.variant_key for ab in ev.ablation_summary}
    assert variant_keys == {"base", "dow", "dow_trend", "dow_fest", "dow_trend_fest"}

    # No catastrophic post-festival regression (WAPE stays well below 100%)
    for rf in ev.rolling_folds:
        assert rf.candidate_wape_pct is not None
        assert rf.candidate_wape_pct < 50.0

    assert ev.planning_horizon_metrics is not None
    assert ev.planning_horizon_metrics.sufficient_data is True
    assert ev.planning_horizon_metrics.candidate_wape_pct is not None
    assert ev.candidate_model.horizon_wape_pct is not None
    assert ev.candidate_model.bias_pct is not None
