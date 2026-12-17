from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys

import pytest
from fastapi import Depends, Header
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.deps import get_current_user
from app.core.rbac import Role
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.entities import (
    AppSettings,
    Branch,
    BranchInventory,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    SupplierProduct,
    User,
    WorkspaceBusiness,
)
from app.services.forecasting import compute_pos_freshness


def _auth_headers(_client: TestClient, username: str) -> dict[str, str]:
    return {"X-Test-User": username}


@pytest.fixture()
def isolated_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = TestingSession()

    def override_get_db():
        session = TestingSession()
        try:
            yield session
        finally:
            session.close()

    def override_get_current_user(
        x_test_user: str = Header(..., alias="X-Test-User"),
        session: Session = Depends(override_get_db),
    ) -> User:
        user = session.query(User).filter(User.username == x_test_user).one()
        return user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    today = datetime.now(timezone.utc).date()

    try:
        # Business 1 users
        owner1 = User(
            id=1,
            username="owner_b1",
            email="owner1@test.local",
            full_name="Owner B1",
            password_hash=hash_password("Pass!123"),
            role=Role.OWNER_ADMIN,
            business_id=1,
            is_active=True,
        )
        mgr_stale = User(
            id=2,
            username="mgr_stale",
            email="mgr_stale@test.local",
            full_name="Mgr Stale",
            password_hash=hash_password("Pass!123"),
            role=Role.BRANCH_MANAGER,
            branch_id="br-stale",
            business_id=1,
            is_active=True,
        )
        cashier_stale = User(
            id=3,
            username="cashier_stale",
            email="cashier@test.local",
            full_name="Cashier Stale",
            password_hash=hash_password("Pass!123"),
            role=Role.CASHIER,
            branch_id="br-stale",
            business_id=1,
            is_active=True,
        )
        # Business 2 user
        owner2 = User(
            id=4,
            username="owner_b2",
            email="owner2@test.local",
            full_name="Owner B2",
            password_hash=hash_password("Pass!123"),
            role=Role.OWNER_ADMIN,
            business_id=2,
            is_active=True,
        )
        db.add_all([owner1, mgr_stale, cashier_stale, owner2])
        db.flush()

        db.add_all(
            [
                WorkspaceBusiness(
                    id=1,
                    owner_user_id=1,
                    business_name="Biz One Retail",
                    trade_name="Biz One",
                    registration_number="REG-B1",
                    business_category="Retail",
                    registered_address="Addr 1",
                    contact_phone="+91-9000000001",
                    contact_email="b1@test.local",
                    challenge_code="AP-B1",
                    verification_status="Approved",
                ),
                WorkspaceBusiness(
                    id=2,
                    owner_user_id=4,
                    business_name="Biz Two Retail",
                    trade_name="Biz Two",
                    registration_number="REG-B2",
                    business_category="Retail",
                    registered_address="Addr 2",
                    contact_phone="+91-9000000002",
                    contact_email="b2@test.local",
                    challenge_code="AP-B2",
                    verification_status="Approved",
                ),
            ]
        )
        db.add_all(
            [
                AppSettings(id=1, business_id=1, safety_cover_days=5, default_tax_rate_pct=12.0),
                AppSettings(id=2, business_id=2, safety_cover_days=5, default_tax_rate_pct=12.0),
            ]
        )

        # Active branches for Business 1: fresh, stale (9d), missing history
        br_fresh = Branch(
            id="br-fresh",
            business_id=1,
            code="FRH-01",
            name="Fresh Branch",
            city="Pune",
            region="West",
            manager_name="Mgr A",
            is_active=True,
        )
        br_stale = Branch(
            id="br-stale",
            business_id=1,
            code="STL-02",
            name="Stale Branch",
            city="Mumbai",
            region="West",
            manager_name="Mgr Stale",
            is_active=True,
        )
        br_empty = Branch(
            id="br-empty",
            business_id=1,
            code="EMP-03",
            name="New No-Sales Branch",
            city="Surat",
            region="West",
            manager_name="Mgr Empty",
            is_active=True,
        )
        # Business 2 fresh branch
        br_b2 = Branch(
            id="br-b2",
            business_id=2,
            code="B2-01",
            name="Biz2 Flagship",
            city="Delhi",
            region="North",
            manager_name="Mgr B2",
            is_active=True,
        )
        db.add_all([br_fresh, br_stale, br_empty, br_b2])

        # Products
        p_dem = Product(
            id=10,
            business_id=1,
            name="High Velocity Coffee",
            sku="DEM-COF-10",
            barcode="8901010",
            category="Beverages",
            brand="Verve",
            unit_of_measurement="pack",
            cost_price=Decimal("100.00"),
            selling_price=Decimal("180.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        p_fb = Product(
            id=11,
            business_id=1,
            name="Slow Fallback Kettle",
            sku="FBL-KTL-11",
            barcode="8901011",
            category="Home & Living",
            brand="Verve",
            unit_of_measurement="pcs",
            cost_price=Decimal("400.00"),
            selling_price=Decimal("700.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        p_b2 = Product(
            id=20,
            business_id=2,
            name="Biz2 Tea",
            sku="B2-TEA-20",
            barcode="8902020",
            category="Beverages",
            brand="Beta",
            unit_of_measurement="box",
            cost_price=Decimal("80.00"),
            selling_price=Decimal("150.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        db.add_all([p_dem, p_fb, p_b2])

        sup1 = Supplier(
            id=1,
            business_id=1,
            code="SUP-B1",
            name="Biz1 Vendor",
            contact_person="Vendor Rep 1",
            phone="+91-9000001111",
            email="vendor1@test.local",
            address="1 Vendor Lane",
            status="active",
            default_lead_time_days=5,
        )
        sup2 = Supplier(
            id=2,
            business_id=2,
            code="SUP-B2",
            name="Biz2 Vendor",
            contact_person="Vendor Rep 2",
            phone="+91-9000002222",
            email="vendor2@test.local",
            address="2 Vendor Lane",
            status="active",
            default_lead_time_days=5,
        )
        db.add_all([sup1, sup2])
        db.flush()

        db.add_all(
            [
                SupplierProduct(supplier_id=1, product_id=10, unit_cost=Decimal("95.00"), lead_time_days=4, is_preferred=True),
                SupplierProduct(supplier_id=1, product_id=11, unit_cost=Decimal("390.00"), lead_time_days=5, is_preferred=True),
                SupplierProduct(supplier_id=2, product_id=20, unit_cost=Decimal("75.00"), lead_time_days=4, is_preferred=True),
            ]
        )

        # Low stock at both br-fresh and br-stale
        db.add_all(
            [
                BranchInventory(branch_id="br-fresh", product_id=10, available_quantity=2, minimum_stock_level=10, reorder_level=20),
                BranchInventory(branch_id="br-stale", product_id=10, available_quantity=2, minimum_stock_level=10, reorder_level=20),
                BranchInventory(branch_id="br-stale", product_id=11, available_quantity=1, minimum_stock_level=5, reorder_level=15),
                BranchInventory(branch_id="br-b2", product_id=20, available_quantity=2, minimum_stock_level=10, reorder_level=20),
            ]
        )

        def add_bill(bill_no: str, bid: str, user_id: int, prod: Product, qty: int, day: date):
            dt = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc).replace(hour=12)
            amt = float(qty * float(prod.selling_price))
            bill = PosBill(
                bill_number=bill_no,
                branch_id=bid,
                cashier_user_id=user_id,
                cashier_name="Cashier",
                customer_name="Walk-in",
                payment_method="UPI",
                subtotal=amt,
                discount_amount=0.0,
                tax_amount=0.0,
                total_amount=amt,
                status="Paid",
                created_at=dt,
            )
            bill.items.append(
                PosBillItem(
                    product_id=prod.id,
                    sku=prod.sku,
                    product_name=prod.name,
                    category=prod.category,
                    quantity=qty,
                    unit_price=float(prod.selling_price),
                    cost_price_at_sale=float(prod.cost_price),
                    discount_amount=0.0,
                    tax_amount=0.0,
                    net_sales_amount=amt,
                    line_total=amt,
                )
            )
            db.add(bill)

        # Fresh sales at br-fresh (today and recent days -> >= 3 units in 30d)
        for i in range(5):
            add_bill(f"FRH-{i}", "br-fresh", 1, p_dem, 3, today - timedelta(days=i))

        # Stale sales at br-stale (ended 9 days ago, >= 3 units in 30d for product 10, 0 units for product 11)
        for i in range(9, 14):
            add_bill(f"STL-{i}", "br-stale", 3, p_dem, 4, today - timedelta(days=i))

        # Existing historical PO to ensure unrelated PO reading remains unblocked
        hist_po = PurchaseOrder(
            id="po-hist-1",
            po_number="PO-2026-HIST01",
            sku="DEM-COF-10",
            product_name="High Velocity Coffee",
            branch_id="br-stale",
            branch_name="Stale Branch",
            supplier_id=1,
            supplier="Biz1 Vendor",
            quantity=10,
            total_cost=950,
            subtotal_amount=Decimal("950.00"),
            tax_amount=Decimal("114.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("1064.00"),
            status="Received",
            eta_date="Delivered",
            source="Manual",
        )
        db.add(hist_po)
        db.add(
            PurchaseOrderItem(
                purchase_order_id="po-hist-1",
                product_id=10,
                sku="DEM-COF-10",
                product_name="High Velocity Coffee",
                ordered_quantity=10,
                received_quantity=10,
                unit_cost=Decimal("95.00"),
                tax_percentage=Decimal("12.00"),
                discount_amount=Decimal("0.00"),
                line_subtotal=Decimal("950.00"),
                line_tax=Decimal("114.00"),
                line_total=Decimal("1064.00"),
            )
        )

        # Fresh sales in Business 2
        add_bill("B2-1", "br-b2", 4, p_b2, 4, today)

        db.commit()

        yield {
            "db": db,
            "today": today,
            "client": TestClient(app),
            "owner1": owner1,
            "mgr_stale": mgr_stale,
            "cashier_stale": cashier_stale,
            "owner2": owner2,
        }
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)
        db.close()


def test_company_wide_vs_per_branch_pos_freshness_and_missing_history(isolated_env):
    db: Session = isolated_env["db"]
    today: date = isolated_env["today"]

    # Company-wide freshness must NOT hide stale branch behind fresh branch,
    # and must report missing-history branch separately (never as fresh).
    all_freshness = compute_pos_freshness(db, as_of_date=today, branch_id=None, business_id=1)
    assert all_freshness.active_branch_count == 3
    assert all_freshness.fresh_branch_count == 1
    assert all_freshness.stale_branch_count == 1
    assert all_freshness.missing_history_branch_count == 1
    assert all_freshness.any_branch_stale is True
    assert all_freshness.any_branch_missing_history is True
    assert all_freshness.is_stale_data is True
    assert all_freshness.data_lag_days == 9
    assert all_freshness.stale_data_warning is not None
    assert "STL-02" in all_freshness.stale_data_warning
    assert "EMP-03" in all_freshness.stale_data_warning

    by_code = {bf.branch_code: bf for bf in all_freshness.branch_freshness}
    assert by_code["FRH-01"].status == "fresh"
    assert by_code["FRH-01"].data_lag_days == 0
    assert by_code["STL-02"].status == "stale"
    assert by_code["STL-02"].data_lag_days == 9
    assert by_code["EMP-03"].status == "missing_history"
    assert by_code["EMP-03"].has_sales_history is False
    assert by_code["EMP-03"].data_lag_days is None

    # Individual fresh branch view stays fresh
    frh_only = compute_pos_freshness(db, as_of_date=today, branch_id="br-fresh", business_id=1)
    assert frh_only.is_stale_data is False
    assert frh_only.any_branch_stale is False
    assert frh_only.data_lag_days == 0

    # Individual empty branch reports missing_history separately
    emp_only = compute_pos_freshness(db, as_of_date=today, branch_id="br-empty", business_id=1)
    assert emp_only.fresh_branch_count == 0
    assert emp_only.missing_history_branch_count == 1
    assert emp_only.branch_freshness[0].status == "missing_history"


def test_purchase_suggestions_stale_pos_protection_and_api_bypass_blocking(isolated_env):
    client: TestClient = isolated_env["client"]
    owner1_hdr = _auth_headers(client, "owner_b1")

    # 1. Owner All-Branches Purchase Suggestions exposes per-branch freshness and pauses stale demand-based item
    sug_resp = client.get("/api/purchase-orders/suggestions", headers=owner1_hdr)
    assert sug_resp.status_code == 200
    body = sug_resp.json()
    assert body["is_stale_data"] is True
    assert body["any_branch_stale"] is True
    assert body["any_branch_missing_history"] is True
    assert body["replenishment_paused"] is True
    assert body["stale_branch_count"] == 1
    assert body["fresh_branch_count"] == 1
    assert body["missing_history_branch_count"] == 1
    assert body["stale_data_warning"] is not None
    assert "STL-02" in body["stale_data_warning"]
    assert len(body["branch_freshness"]) == 3

    by_key = {(it["branch_id"], it["sku"]): it for it in body["items"]}
    stale_dem = by_key[("br-stale", "DEM-COF-10")]
    assert stale_dem["basis_type"] == "demand_forecast"
    assert stale_dem["is_paused_stale_pos"] is True
    assert stale_dem["actionable"] is False
    assert stale_dem["suggested_order_qty"] == 0
    assert stale_dem["recommendation_status"] == "Paused (Stale POS)"
    assert "Paused (Stale POS)" in stale_dem["reason"]

    # Fresh branch demand item remains actionable
    fresh_dem = by_key[("br-fresh", "DEM-COF-10")]
    assert fresh_dem["is_paused_stale_pos"] is False
    assert fresh_dem["actionable"] is True
    assert fresh_dem["suggested_order_qty"] > 0

    # Non-demand static reorder fallback remains actionable
    stale_fb = by_key[("br-stale", "FBL-KTL-11")]
    assert stale_fb["basis_type"] == "reorder_level_fallback"
    assert stale_fb["is_paused_stale_pos"] is False
    assert stale_fb["actionable"] is True
    assert stale_fb["suggested_order_qty"] > 0

    # 2. Direct API bypass attempts to create demand-driven POs on stale branch must be blocked (409)
    for src in ("Suggestion", "Demand Forecast", "Festival Buffer"):
        bypass_resp = client.post(
            "/api/purchase-orders",
            headers=owner1_hdr,
            json={
                "supplier_id": 1,
                "branch_id": "br-stale",
                "source": src,
                "submit_for_approval": False,
                "items": [
                    {
                        "product_id": 10,
                        "sku": "DEM-COF-10",
                        "product_name": "High Velocity Coffee",
                        "ordered_quantity": 25,
                    }
                ],
            },
        )
        assert bypass_resp.status_code == 409, f"Expected 409 for source={src}, got {bypass_resp.status_code}"
        assert "Paused (Stale POS)" in bypass_resp.json()["detail"]

    # 3. Unrelated PO operations remain unblocked (viewing existing historical PO + manual PO creation + fresh branch PO)
    assert client.get("/api/purchase-orders", headers=owner1_hdr).status_code == 200
    assert client.get("/api/purchase-orders/po-hist-1", headers=owner1_hdr).status_code == 200

    manual_ok = client.post(
        "/api/purchase-orders",
        headers=owner1_hdr,
        json={
            "supplier_id": 1,
            "branch_id": "br-stale",
            "source": "Manual",
            "submit_for_approval": False,
            "items": [
                {
                    "product_id": 10,
                    "sku": "DEM-COF-10",
                    "product_name": "High Velocity Coffee",
                    "ordered_quantity": 12,
                }
            ],
        },
    )
    assert manual_ok.status_code == 201

    fresh_ok = client.post(
        "/api/purchase-orders",
        headers=owner1_hdr,
        json={
            "supplier_id": 1,
            "branch_id": "br-fresh",
            "source": "Suggestion",
            "submit_for_approval": False,
            "items": [
                {
                    "product_id": 10,
                    "sku": "DEM-COF-10",
                    "product_name": "High Velocity Coffee",
                    "ordered_quantity": fresh_dem["suggested_order_qty"],
                }
            ],
        },
    )
    assert fresh_ok.status_code == 201


def test_rbac_manager_redaction_cashier_denial_and_tenant_isolation(isolated_env):
    client: TestClient = isolated_env["client"]
    mgr_hdr = _auth_headers(client, "mgr_stale")
    cashier_hdr = _auth_headers(client, "cashier_stale")
    owner1_hdr = _auth_headers(client, "owner_b1")
    owner2_hdr = _auth_headers(client, "owner_b2")

    # Branch Manager sees only assigned branch, with cost fields redacted
    mgr_sug = client.get("/api/purchase-orders/suggestions", headers=mgr_hdr)
    assert mgr_sug.status_code == 200
    mgr_body = mgr_sug.json()
    assert mgr_body["scope"] == "br-stale"
    assert mgr_body["is_stale_data"] is True
    assert len(mgr_body["branch_freshness"]) == 1
    assert mgr_body["branch_freshness"][0]["branch_code"] == "STL-02"
    assert all(it["branch_id"] == "br-stale" for it in mgr_body["items"])
    assert all(
        it["unit_cost"] is None and it["estimated_purchase_cost"] is None
        for it in mgr_body["items"]
    )
    assert (
        client.get("/api/purchase-orders/suggestions?branch_id=br-fresh", headers=mgr_hdr).status_code
        == 403
    )

    # Forecasting All Branches vs Business 2 isolation
    fc_b1 = client.get("/api/forecasting/products", headers=owner1_hdr)
    assert fc_b1.status_code == 200
    assert fc_b1.json()["any_branch_stale"] is True
    assert fc_b1.json()["stale_branch_count"] == 1
    assert fc_b1.json()["fresh_branch_count"] == 1
    assert fc_b1.json()["missing_history_branch_count"] == 1

    # Business 2 is completely isolated from Business 1's stale branches
    sug_b2 = client.get("/api/purchase-orders/suggestions", headers=owner2_hdr)
    assert sug_b2.status_code == 200
    b2_body = sug_b2.json()
    assert b2_body["is_stale_data"] is False
    assert b2_body["any_branch_stale"] is False
    assert b2_body["stale_branch_count"] == 0
    assert b2_body["fresh_branch_count"] == 1
    assert b2_body["branch_freshness"][0]["branch_code"] == "B2-01"
    assert all(it["product_id"] == 20 for it in b2_body["items"])

    # Cashier remains denied from suggestions, forecasting, and festival alerts
    for path in (
        "/api/purchase-orders/suggestions",
        "/api/forecasting/products",
        "/api/forecasting/evaluation",
        "/api/festivals/alerts",
    ):
        assert client.get(path, headers=cashier_hdr).status_code == 403
