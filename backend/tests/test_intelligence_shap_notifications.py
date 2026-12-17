from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import secrets
import sys

from alembic import command
from alembic.config import Config
from fastapi import Depends, Header
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.rbac import Role
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.entities import (
    AppSettings,
    Branch,
    BranchInventory,
    Notification,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    StockTransfer,
    StockTransferItem,
    Supplier,
    SupplierProduct,
    User,
    WorkspaceBusiness,
)


def _hdr(username: str) -> dict[str, str]:
    return {"X-Test-User": username}


@pytest.fixture()
def full_env():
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
        return session.query(User).filter(User.username == x_test_user).one()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    today = datetime.now(timezone.utc).date()
    try:
        biz1 = WorkspaceBusiness(
            id=1,
            business_name="Stockly Test Retail",
            trade_name="Stockly Test",
            registration_number="REG-TEST-1",
            business_category="Groceries",
            registered_address="Mumbai",
            contact_phone="9876543210",
            contact_email="owner@stocklytest.in",
            challenge_code="AP-1001",
            verification_status="Approved",
        )
        biz2 = WorkspaceBusiness(
            id=2,
            business_name="Other Retail",
            trade_name="Other",
            registration_number="REG-TEST-2",
            business_category="Groceries",
            registered_address="Pune",
            contact_phone="9876543211",
            contact_email="other@stocklytest.in",
            challenge_code="AP-2002",
            verification_status="Approved",
        )
        br_mum = Branch(
            id="br-mum",
            code="MUM-01",
            name="Mumbai Flagship",
            city="Mumbai",
            region="West",
            manager_name="Asha Rao",
            business_id=1,
            monthly_target=500000.0,
            is_active=True,
            verification_status="Approved",
        )
        br_del = Branch(
            id="br-del",
            code="DEL-01",
            name="Delhi Central",
            city="Delhi",
            region="North",
            manager_name="Vikram Sen",
            business_id=1,
            monthly_target=500000.0,
            is_active=True,
            verification_status="Approved",
        )
        br_other = Branch(
            id="br-oth",
            code="OTH-01",
            name="Other Branch",
            city="Pune",
            region="West",
            manager_name="Other Mgr",
            business_id=2,
            monthly_target=300000.0,
            is_active=True,
            verification_status="Approved",
        )
        db.add_all([biz1, biz2, br_mum, br_del, br_other])

        owner1 = User(
            id=1,
            username="owner1",
            email="owner1@stocklytest.in",
            full_name="Owner One",
            password_hash=hash_password("Pass!123"),
            role=Role.OWNER_ADMIN,
            business_id=1,
            is_active=True,
        )
        mgr_mum = User(
            id=2,
            username="mgr_mum",
            email="mgr_mum@stocklytest.in",
            full_name="Mumbai Manager",
            password_hash=hash_password("Pass!123"),
            role=Role.BRANCH_MANAGER,
            branch_id="br-mum",
            business_id=1,
            is_active=True,
        )
        mgr_del = User(
            id=3,
            username="mgr_del",
            email="mgr_del@stocklytest.in",
            full_name="Delhi Manager",
            password_hash=hash_password("Pass!123"),
            role=Role.BRANCH_MANAGER,
            branch_id="br-del",
            business_id=1,
            is_active=True,
        )
        cash_mum = User(
            id=4,
            username="cash_mum",
            email="cash_mum@stocklytest.in",
            full_name="Mumbai Cashier",
            password_hash=hash_password("Pass!123"),
            role=Role.CASHIER,
            branch_id="br-mum",
            business_id=1,
            is_active=True,
        )
        cash_del = User(
            id=5,
            username="cash_del",
            email="cash_del@stocklytest.in",
            full_name="Delhi Cashier",
            password_hash=hash_password("Pass!123"),
            role=Role.CASHIER,
            branch_id="br-del",
            business_id=1,
            is_active=True,
        )
        db.add_all([owner1, mgr_mum, mgr_del, cash_mum, cash_del])

        settings = AppSettings(
            id=1,
            business_id=1,
            safety_cover_days=14,
            auto_draft_festival_pos=False,
            default_tax_rate_pct=5.0,
            safety_service_level_z=1.65,
            default_lead_time_days=4,
            default_lead_time_std_days=1.5,
            excess_stock_days_threshold=45,
            expiry_warning_days=30,
            expiry_critical_days=7,
        )
        db.add(settings)

        p_rice = Product(
            id=101,
            business_id=1,
            name="Basmati Rice 5kg",
            sku="RICE-005",
            barcode="8901000101",
            category="Staples",
            brand="RoyalGrain",
            unit_of_measurement="bag",
            cost_price=320.0,
            selling_price=450.0,
            tax_percentage=5.0,
            status="active",
        )
        p_milk = Product(
            id=102,
            business_id=1,
            name="Organic Milk 1L",
            sku="MILK-001",
            barcode="8901000102",
            category="Dairy",
            brand="FreshFarm",
            unit_of_measurement="pack",
            cost_price=60.0,
            selling_price=85.0,
            tax_percentage=0.0,
            status="active",
        )
        p_excess = Product(
            id=103,
            business_id=1,
            name="Winter Thermal Scarf",
            sku="SCARF-01",
            barcode="8901000103",
            category="Apparel",
            brand="WarmWeave",
            unit_of_measurement="pcs",
            cost_price=200.0,
            selling_price=499.0,
            tax_percentage=12.0,
            status="active",
        )
        p_new = Product(
            id=104,
            business_id=1,
            name="Newly Launched Matcha",
            sku="TEA-NEW1",
            barcode="8901000104",
            category="Beverages",
            brand="ZenLeaf",
            unit_of_measurement="tin",
            cost_price=400.0,
            selling_price=650.0,
            tax_percentage=5.0,
            status="active",
        )
        db.add_all([p_rice, p_milk, p_excess, p_new])

        sup = Supplier(
            id=1,
            business_id=1,
            code="SUP-001",
            name="Metro Wholesale",
            contact_person="Rohan Mehta",
            phone="9820011223",
            email="orders@metrowholesale.in",
            address="APMC Market, Navi Mumbai",
            default_lead_time_days=4,
            status="active",
        )
        db.add(sup)
        db.flush()
        db.add_all([
            SupplierProduct(supplier_id=1, product_id=101, unit_cost=Decimal("320.00"), lead_time_days=4, is_preferred=True),
            SupplierProduct(supplier_id=1, product_id=102, unit_cost=Decimal("60.00"), lead_time_days=4, is_preferred=True),
        ])

        db.add_all([
            BranchInventory(branch_id="br-mum", product_id=101, available_quantity=20, minimum_stock_level=10, reorder_level=15),
            BranchInventory(branch_id="br-del", product_id=101, available_quantity=40, minimum_stock_level=10, reorder_level=15),
            BranchInventory(branch_id="br-mum", product_id=102, available_quantity=25, minimum_stock_level=10, reorder_level=15),
            BranchInventory(branch_id="br-del", product_id=102, available_quantity=18, minimum_stock_level=10, reorder_level=15),
            BranchInventory(branch_id="br-mum", product_id=103, available_quantity=600, minimum_stock_level=10, reorder_level=20),
            BranchInventory(branch_id="br-del", product_id=103, available_quantity=3, minimum_stock_level=20, reorder_level=40),
            BranchInventory(branch_id="br-mum", product_id=104, available_quantity=15, minimum_stock_level=5, reorder_level=10),
        ])

        po_open = PurchaseOrder(
            id="PO-OPEN-101",
            po_number="PO-2026-OPEN101",
            sku="RICE-005",
            product_name="Basmati Rice 5kg",
            branch_id="br-mum",
            branch_name="Mumbai Flagship",
            supplier_id=1,
            supplier="Metro Wholesale",
            quantity=5,
            total_cost=1600.0,
            subtotal_amount=Decimal("1600.00"),
            tax_amount=Decimal("80.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("1680.00"),
            status="Approved",
            eta_date=(today + timedelta(days=3)).isoformat(),
            source="Manual",
            created_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
        db.add(po_open)
        db.flush()
        db.add(PurchaseOrderItem(
            purchase_order_id="PO-OPEN-101",
            product_id=101,
            sku="RICE-005",
            product_name="Basmati Rice 5kg",
            ordered_quantity=5,
            received_quantity=0,
            unit_cost=Decimal("320.00"),
            tax_percentage=Decimal("5.00"),
            discount_amount=Decimal("0.00"),
            line_subtotal=Decimal("1600.00"),
            line_tax=Decimal("80.00"),
            line_total=Decimal("1680.00"),
        ))

        def _add_bill(bill_no: str, bid: str, uid: int, items: list[tuple[Product, int]], day_dt: datetime):
            total = sum(float(p.selling_price) * q for p, q in items)
            bill = PosBill(
                bill_number=bill_no,
                branch_id=bid,
                cashier_user_id=uid,
                cashier_name="Cashier",
                customer_name="Walk-in",
                payment_method="UPI",
                subtotal=total,
                discount_amount=0.0,
                tax_amount=0.0,
                total_amount=total,
                status="Paid",
                created_at=day_dt,
            )
            for p, q in items:
                line = float(p.selling_price) * q
                bill.items.append(PosBillItem(
                    product_id=p.id,
                    sku=p.sku,
                    product_name=p.name,
                    category=p.category,
                    quantity=q,
                    unit_price=float(p.selling_price),
                    cost_price_at_sale=float(p.cost_price),
                    discount_amount=0.0,
                    tax_amount=0.0,
                    net_sales_amount=line,
                    line_total=line,
                ))
            db.add(bill)

        # 45 days of historical POS transactions across Mumbai & Delhi
        for offset in range(1, 46):
            day_dt = datetime.combine(today - timedelta(days=offset), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=14)
            dow = day_dt.weekday()
            rice_qty = 9 if dow >= 5 else 6
            mum_items = [(p_rice, rice_qty)]
            if offset % 3 == 0:
                mum_items.append((p_excess, 1))
            _add_bill(f"MUM-{offset:03d}", "br-mum", 4, mum_items, day_dt)
            _add_bill(f"DEL-{offset:03d}", "br-del", 5, [(p_excess, 8), (p_milk, 4), (p_rice, 3)], day_dt)

        db.commit()
        with TestClient(app) as client:
            yield {"client": client, "db": db, "Session": TestingSession, "today": today}
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
        artifacts_dir = Path(__file__).resolve().parents[1] / "ml" / "artifacts"
        for p in (
            artifacts_dir / "workspace_1_demand_model.joblib",
            artifacts_dir / "workspace_1_metadata.json",
        ):
            if p.exists():
                p.unlink()


def test_alembic_migrations_and_three_role_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "alembic_test.sqlite3"
    backend_dir = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    get_settings.cache_clear()
    try:
        cfg = Config(str(backend_dir / "alembic.ini"))
        cfg.set_main_option("script_location", str(backend_dir / "alembic"))

        # Seed minimal pre-migration tables (before c2a7e4f19b30) and stamp 9d4f8c2a6b11
        engine = create_engine(f"sqlite:///{db_file}")
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE workspace_businesses (id INTEGER PRIMARY KEY, business_name TEXT)"))
            conn.execute(text("CREATE TABLE branches (id TEXT PRIMARY KEY, name TEXT, business_id INTEGER)"))
            conn.execute(text("CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, business_id INTEGER)"))
            conn.execute(text("CREATE TABLE purchase_orders (id TEXT PRIMARY KEY, po_number TEXT)"))
            conn.execute(text("CREATE TABLE stock_transfers (id TEXT PRIMARY KEY, transfer_number TEXT)"))
            conn.execute(text("CREATE TABLE branch_inventory (id INTEGER PRIMARY KEY, branch_id TEXT, product_id INTEGER)"))
            conn.execute(text("CREATE TABLE app_settings (id INTEGER PRIMARY KEY, business_id INTEGER, safety_cover_days INTEGER)"))
            conn.execute(text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, email TEXT, full_name TEXT, password_hash TEXT, role TEXT, branch_id TEXT, business_id INTEGER, is_active INTEGER)"
            ))
            conn.execute(text("INSERT INTO workspace_businesses (id, business_name) VALUES (1, 'Test Biz')"))
            conn.execute(text("INSERT INTO branches (id, name, business_id) VALUES ('br-1', 'Branch 1', 1)"))
            conn.execute(text("INSERT INTO app_settings (id, business_id, safety_cover_days) VALUES (1, 1, 14)"))
            conn.execute(text(
                "INSERT INTO users (username, email, full_name, password_hash, role, branch_id, business_id, is_active) "
                "VALUES ('old_inv_unscoped', 'oiu@b.in', 'Inv Unscoped', 'hash', 'inventory_manager', NULL, 1, 1)"
            ))
            conn.execute(text(
                "INSERT INTO users (username, email, full_name, password_hash, role, branch_id, business_id, is_active) "
                "VALUES ('old_inv_branch', 'oib@b.in', 'Inv Branch', 'hash', 'inventory_manager', 'br-1', 1, 1)"
            ))
            conn.execute(text(
                "INSERT INTO users (username, email, full_name, password_hash, role, branch_id, business_id, is_active) "
                "VALUES ('old_rev', 'or@b.in', 'Old Rev', 'hash', 'reviewer', NULL, 1, 1)"
            ))
        command.stamp(cfg, "9d4f8c2a6b11")

        # Run our two new migrations to head
        command.upgrade(cfg, "head")

        insp = inspect(engine)
        assert "inventory_batches" in insp.get_table_names()
        assert "notifications" in insp.get_table_names()
        settings_cols = {c["name"] for c in insp.get_columns("app_settings")}
        assert {"safety_service_level_z", "default_lead_time_days", "expiry_warning_days", "expiry_critical_days"} <= settings_cols

        with engine.connect() as conn:
            roles = dict(conn.execute(text("SELECT username, role FROM users")).fetchall())
        assert roles["old_inv_unscoped"] == "owner_admin"
        assert roles["old_inv_branch"] == "branch_manager"
        assert roles["old_rev"] == "owner_admin"
        engine.dispose()
    finally:
        get_settings.cache_clear()


def test_rbac_three_roles_and_strict_branch_isolation(full_env):
    client: TestClient = full_env["client"]
    assert {r.value for r in Role} == {"owner_admin", "branch_manager", "cashier"}

    for path in (
        "/api/forecasting/branch-summary",
        "/api/forecasting/excess",
        "/api/forecasting/products/br-mum/101/detail",
        "/api/inventory/expiry-alerts",
        "/api/purchase-orders/suggestions",
    ):
        assert client.get(path, headers=_hdr("cash_mum")).status_code == 403

    assert client.get("/api/forecasting/products/br-del/101/detail", headers=_hdr("mgr_mum")).status_code == 403
    assert client.get("/api/forecasting/excess?branch_id=br-del", headers=_hdr("mgr_mum")).status_code == 403
    assert client.get("/api/inventory/expiry-alerts?branch_id=br-del", headers=_hdr("mgr_mum")).status_code == 403
    assert client.get("/api/notifications?branch_id=br-del", headers=_hdr("mgr_mum")).status_code == 403
    assert client.post("/api/forecasting/retrain", headers=_hdr("mgr_mum")).status_code == 403

    detail_mum = client.get("/api/forecasting/products/br-mum/101/detail", headers=_hdr("mgr_mum"))
    assert detail_mum.status_code == 200
    assert detail_mum.json()["forecast"]["branch_id"] == "br-mum"
    assert detail_mum.json()["forecast"]["unit_cost"] is None  # Cost redacted for manager

    summary = client.get("/api/forecasting/branch-summary", headers=_hdr("owner1"))
    assert summary.status_code == 200
    body = summary.json()
    assert len(body["items"]) == 2
    assert {b["branch_id"] for b in body["items"]} == {"br-mum", "br-del"}


def test_restocking_calculation_safety_stock_and_in_transit_deduction(full_env):
    client: TestClient = full_env["client"]
    Session = full_env["Session"]

    with Session() as db:
        tr = StockTransfer(
            id="TR-INTRANSIT-1",
            transfer_number="TR-2026-IN01",
            business_id=1,
            product_id=101,
            sku="RICE-005",
            product_name="Basmati Rice 5kg",
            from_branch_id="br-del",
            from_branch_name="Delhi Central",
            to_branch_id="br-mum",
            to_branch_name="Mumbai Flagship",
            transfer_qty=10,
            dispatched_qty=10,
            received_qty=0,
            created_by_user_id=2,
            approved_by_user_id=1,
            status="Dispatched",
            priority="High",
            notes="Urgent transit",
        )
        db.add(tr)
        db.flush()
        db.add(StockTransferItem(
            transfer_id="TR-INTRANSIT-1",
            product_id=101,
            sku="RICE-005",
            product_name="Basmati Rice 5kg",
            unit_of_measurement="bag",
            requested_qty=10,
            dispatched_qty=10,
            received_qty=0,
        ))
        db.commit()

    detail = client.get("/api/forecasting/products/br-mum/101/detail", headers=_hdr("owner1"))
    assert detail.status_code == 200, detail.text
    d = detail.json()
    fc = d["forecast"]

    assert fc["current_stock"] == 20
    assert fc["incoming_po_qty"] == 5
    assert fc["in_transit_transfer_qty"] == 10
    assert len(d["daily_predictions"]) == 7
    assert len(d["historical_daily"]) >= 14
    assert d["forecast_generated_at"] is not None
    assert d["forecast_period_start"] <= d["forecast_period_end"]

    bd = fc["calculation_breakdown"]
    assert bd["in_transit_transfer_qty"] == 10
    assert bd["effective_supply"] == 35
    assert fc["safety_stock"] >= 1
    assert fc["lead_time_source"] == "supplier_configured_fallback"
    assert fc["recommended_order_qty"] >= 0

    po_sug = client.get("/api/purchase-orders/suggestions?branch_id=br-mum", headers=_hdr("owner1"))
    assert po_sug.status_code == 200
    rice_sug = next(i for i in po_sug.json()["items"] if i["product_id"] == 101)
    assert rice_sug["in_transit_transfer_qty"] == 10
    assert rice_sug["safety_stock"] >= 1
    assert abs(rice_sug["safety_stock"] - fc["safety_stock"]) <= 5

    new_detail = client.get("/api/forecasting/products/br-mum/104/detail", headers=_hdr("owner1"))
    assert new_detail.status_code == 200
    assert new_detail.json()["forecast"]["is_insufficient_history"] is True
    assert new_detail.json()["explanation"]["explanation_type"] == "rule_based"


def test_excess_inventory_and_expiry_batches_without_fake_dates(full_env):
    client: TestClient = full_env["client"]
    today: date = full_env["today"]

    excess = client.get("/api/forecasting/excess", headers=_hdr("owner1"))
    assert excess.status_code == 200, excess.text
    items = excess.json()["items"]
    scarf_mum = next(i for i in items if i["product_id"] == 103 and i["branch_id"] == "br-mum")
    assert scarf_mum["excess_quantity"] > 0
    assert scarf_mum["holding_risk"] in ("High", "Medium", "Low")
    assert any(opp["to_branch_id"] == "br-del" for opp in scarf_mum["transfer_opportunities"])

    initial_exp = client.get("/api/inventory/expiry-alerts?only_alerts=true", headers=_hdr("owner1"))
    assert initial_exp.status_code == 200
    assert initial_exp.json()["items"] == []

    for bnum, days_off, qty in [
        ("LOT-EXP", -2, 4),
        ("LOT-CRIT", 3, 6),
        ("LOT-WARN", 15, 8),
        ("LOT-OK", 60, 7),
    ]:
        r = client.post(
            "/api/inventory/batches",
            headers=_hdr("mgr_mum"),
            json={
                "branch_id": "br-mum",
                "product_id": 102,
                "batch_number": bnum,
                "quantity_remaining": qty,
                "expiry_date": (today + timedelta(days=days_off)).isoformat(),
                "received_date": (today - timedelta(days=10)).isoformat(),
            },
        )
        assert r.status_code == 201, r.text

    alerts_resp = client.get("/api/inventory/expiry-alerts?branch_id=br-mum&only_alerts=true", headers=_hdr("mgr_mum"))
    assert alerts_resp.status_code == 200
    by_lot = {x["batch_number"]: x for x in alerts_resp.json()["items"]}
    assert by_lot["LOT-EXP"]["expiry_status"] == "Expired"
    assert by_lot["LOT-CRIT"]["expiry_status"] == "Expiring Soon"
    assert by_lot["LOT-WARN"]["expiry_status"] == "Approaching Expiry"
    assert "LOT-OK" not in by_lot

    exp_id = by_lot["LOT-EXP"]["id"]
    disp = client.post(f"/api/inventory/batches/{exp_id}/dispose?reason=Spoilage+writeoff", headers=_hdr("mgr_mum"))
    assert disp.status_code == 200
    assert disp.json()["status"] == "disposed"
    assert disp.json()["quantity_remaining"] == 0


def test_transfer_lifecycle_notifications_pos_isolation_and_dedup(full_env):
    client: TestClient = full_env["client"]
    Session = full_env["Session"]

    # 1. Create Draft transfer as Mumbai Manager
    create_tr = client.post(
        "/api/stock-transfers",
        headers=_hdr("mgr_mum"),
        json={
            "from_branch_id": "br-mum",
            "to_branch_id": "br-del",
            "priority": "High",
            "estimated_transit_days": 2,
            "impact_note": "Rebalance excess scarves",
            "submit_for_approval": False,
            "items": [{"product_id": 103, "requested_qty": 20}],
        },
    )
    assert create_tr.status_code == 201, create_tr.text
    tr_data = create_tr.json()
    tr_id = tr_data["id"]
    tr_item_id = tr_data["items"][0]["id"]

    # 2. Submit -> 3. Approve -> 4. Dispatch -> 5. Partial receive -> 6. Complete receive
    assert client.post(f"/api/stock-transfers/{tr_id}/submit", headers=_hdr("mgr_mum")).status_code == 200
    assert client.post(f"/api/stock-transfers/{tr_id}/approve", headers=_hdr("owner1")).status_code == 200
    assert client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=_hdr("mgr_mum")).status_code == 200
    part = client.post(
        f"/api/stock-transfers/{tr_id}/receive",
        headers=_hdr("mgr_del"),
        json={"items": [{"transfer_item_id": tr_item_id, "quantity_received": 12}]},
    )
    assert part.status_code == 200, part.text
    comp = client.post(f"/api/stock-transfers/{tr_id}/receive", headers=_hdr("mgr_del"))
    assert comp.status_code == 200, comp.text

    # 7. Reject & 8. Cancel on two separate requests
    tr_rej = client.post(
        "/api/stock-transfers",
        headers=_hdr("mgr_mum"),
        json={"from_branch_id": "br-mum", "to_branch_id": "br-del", "submit_for_approval": True, "items": [{"product_id": 103, "requested_qty": 5}]},
    ).json()["id"]
    assert client.post(f"/api/stock-transfers/{tr_rej}/reject", headers=_hdr("owner1"), json={"reason": "Not needed"}).status_code == 200

    tr_can = client.post(
        "/api/stock-transfers",
        headers=_hdr("mgr_mum"),
        json={"from_branch_id": "br-mum", "to_branch_id": "br-del", "submit_for_approval": False, "items": [{"product_id": 103, "requested_qty": 5}]},
    ).json()["id"]
    assert client.post(f"/api/stock-transfers/{tr_can}/cancel", headers=_hdr("mgr_mum"), json={"reason": "Cancelled"}).status_code == 200

    with Session() as db:
        keys = set(
            db.scalars(
                select(Notification.dedup_key).where(
                    Notification.category.in_(["transfer_approval", "transfer_status"])
                )
            ).all()
        )
    for event_suffix in ("created", "submitted", "approved", "dispatched", "partially_received", "received", "rejected", "cancelled"):
        assert any(event_suffix in (k or "") for k in keys), f"Missing transfer event {event_suffix} in {keys}"

    # POS checkout notification -> visible ONLY to Mumbai Cashier
    pos_create = client.post(
        "/api/pos/bills",
        headers=_hdr("cash_mum"),
        json={
            "branch_id": "br-mum",
            "customer_name": "Walk-in POS",
            "payment_method": "UPI",
            "idempotency_key": f"pos-{secrets.token_hex(4)}",
            "items": [{"sku": "RICE-005", "product_name": "Basmati Rice 5kg", "quantity": 1}],
        },
    )
    assert pos_create.status_code == 201, pos_create.text

    cash_mum_notes = client.get("/api/notifications?sync=false", headers=_hdr("cash_mum")).json()["items"]
    cash_del_notes = client.get("/api/notifications?sync=false", headers=_hdr("cash_del")).json()["items"]
    assert any(n["category"].startswith("pos") and n["branch_id"] == "br-mum" for n in cash_mum_notes)
    assert all(n["branch_id"] != "br-mum" for n in cash_del_notes)

    # Sync deduplication
    sync1 = client.post("/api/notifications/sync", headers=_hdr("owner1")).json()
    sync2 = client.post("/api/notifications/sync", headers=_hdr("owner1")).json()
    assert sync1["created_count"] >= 1
    assert sync2["created_count"] == 0

    # Mark single read & mark all read
    owner_notes = client.get("/api/notifications?sync=false", headers=_hdr("owner1")).json()
    assert owner_notes["unread_count"] >= 1
    first_id = owner_notes["items"][0]["id"]
    mark_one = client.patch(f"/api/notifications/{first_id}/read?is_read=true", headers=_hdr("owner1"))
    assert mark_one.status_code == 200 and mark_one.json()["is_read"] is True
    mark_all = client.post("/api/notifications/mark-all-read", headers=_hdr("owner1"))
    assert mark_all.status_code == 200
    after_all = client.get("/api/notifications?sync=false&unread_only=true", headers=_hdr("owner1")).json()
    assert after_all["unread_count"] == 0


def test_ml_retraining_and_genuine_shap_explanation(full_env):
    client: TestClient = full_env["client"]

    info = client.get("/api/forecasting/model-info", headers=_hdr("owner1"))
    assert info.status_code == 200
    pub_meta = info.json()["public_benchmark_metadata"]
    assert pub_meta is not None
    assert "UCI Online Retail" in pub_meta["dataset"]["dataset_name"]

    retrain = client.post("/api/forecasting/retrain", headers=_hdr("owner1"))
    assert retrain.status_code == 200, retrain.text
    rb = retrain.json()
    assert rb["status"] == "retrained"
    assert rb["metadata"]["selected_test_metrics"]["mae"] >= 0
    assert rb["metadata"]["selected_test_metrics"]["rmse"] >= 0

    detail = client.get("/api/forecasting/products/br-mum/101/detail", headers=_hdr("owner1"))
    assert detail.status_code == 200
    d = detail.json()
    assert d["explanation"]["explanation_type"] == "shap_ml"
    assert len(d["explanation"]["drivers"]) >= 3
    assert all(drv["shap_value"] is not None for drv in d["explanation"]["drivers"])
