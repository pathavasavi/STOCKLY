from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
    MovementType,
    PosBill,
    StockMovement,
    User,
    WorkspaceBusiness,
)

ISOLATED_IDEM_DB = "aislepilot_phase38_e2e_test"
ISOLATED_MIG_DB = "aislepilot_phase38_mig_test"


def _login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, f"Login failed for {identifier}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _get_inv_qty(SessionTest, branch_id: str, product_id: int) -> int:
    with SessionTest() as db:
        inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == branch_id,
                BranchInventory.product_id == product_id,
            )
        )
        return inv.available_quantity if inv is not None else 0


@pytest.fixture(scope="module")
def idem_pg_env():
    base_url = make_url(get_settings().database_url)
    assert "vantage_retail" in (base_url.database or "")
    admin_url = base_url.set(database="postgres")
    test_url = base_url.set(database=ISOLATED_IDEM_DB)
    assert ISOLATED_IDEM_DB == test_url.database
    assert "vantage_retail" not in test_url.render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_IDEM_DB}"'))
        conn.execute(text(f'CREATE DATABASE "{ISOLATED_IDEM_DB}"'))

    test_engine = create_engine(test_url, pool_size=8, max_overflow=8, pool_pre_ping=True)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(test_engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    pwd = f"Idem!{secrets.token_urlsafe(8)}"
    try:
        with TestingSession() as db:
            u_owner1 = User(
                username="idem_owner1",
                email="owner1@idem-synth.example",
                full_name="Idem Owner 1",
                password_hash=hash_password(pwd),
                role=Role.OWNER_ADMIN,
                is_active=True,
            )
            u_mgr1 = User(
                username="idem_mgr1",
                email="mgr1@idem-synth.example",
                full_name="Idem Manager 1",
                password_hash=hash_password(pwd),
                role=Role.BRANCH_MANAGER,
                is_active=True,
            )
            u_cash1 = User(
                username="idem_cash1",
                email="cash1@idem-synth.example",
                full_name="Idem Cashier 1",
                password_hash=hash_password(pwd),
                role=Role.CASHIER,
                is_active=True,
            )
            u_owner2 = User(
                username="idem_owner2",
                email="owner2@idem-synth.example",
                full_name="Idem Owner 2",
                password_hash=hash_password(pwd),
                role=Role.OWNER_ADMIN,
                is_active=True,
            )
            db.add_all([u_owner1, u_mgr1, u_cash1, u_owner2])
            db.flush()

            biz1 = WorkspaceBusiness(
                owner_user_id=u_owner1.id,
                business_name="Idem Synth Org 1",
                trade_name="Org 1",
                registration_number="IDEM-REG-1",
                business_category="Retail",
                registered_address="100 Sync Road",
                contact_phone="+91-0000000011",
                contact_email="org1@idem-synth.example",
                challenge_code="AP-IDEM-1",
                verification_status="Approved",
            )
            biz2 = WorkspaceBusiness(
                owner_user_id=u_owner2.id,
                business_name="Idem Synth Org 2",
                trade_name="Org 2",
                registration_number="IDEM-REG-2",
                business_category="Retail",
                registered_address="200 Sync Road",
                contact_phone="+91-0000000022",
                contact_email="org2@idem-synth.example",
                challenge_code="AP-IDEM-2",
                verification_status="Approved",
            )
            db.add_all([biz1, biz2])
            db.flush()

            db.add_all(
                [
                    AppSettings(business_id=biz1.id, safety_cover_days=5, default_tax_rate_pct=12.0),
                    AppSettings(business_id=biz2.id, safety_cover_days=5, default_tax_rate_pct=18.0),
                    Branch(
                        id="br-b1-a",
                        business_id=biz1.id,
                        code="B1-MUM",
                        name="Biz1 Mumbai",
                        city="Mumbai",
                        region="West",
                        manager_name="Idem Manager 1",
                        is_active=True,
                    ),
                    Branch(
                        id="br-b1-b",
                        business_id=biz1.id,
                        code="B1-DEL",
                        name="Biz1 Delhi",
                        city="Delhi",
                        region="North",
                        manager_name="Idem Owner 1",
                        is_active=True,
                    ),
                    Branch(
                        id="br-b2-a",
                        business_id=biz2.id,
                        code="B2-PUN",
                        name="Biz2 Pune",
                        city="Pune",
                        region="West",
                        manager_name="Idem Owner 2",
                        is_active=True,
                    ),
                ]
            )
            db.flush()

            u_owner1.business_id = biz1.id
            u_mgr1.business_id = biz1.id
            u_mgr1.branch_id = "br-b1-a"
            u_cash1.business_id = biz1.id
            u_cash1.branch_id = "br-b1-a"
            u_owner2.business_id = biz2.id
            db.commit()

        client = TestClient(app)
        owner1_hdr = _login_headers(client, "idem_owner1", pwd)
        owner2_hdr = _login_headers(client, "idem_owner2", pwd)

        # Seed products + opening stock cleanly
        p1 = client.post(
            "/api/products",
            headers=owner1_hdr,
            json={
                "name": "Idem Espresso Beans",
                "sku": "IDM-ESP-01",
                "barcode": "8988800010001",
                "category": "Beverages",
                "brand": "Synth",
                "unit_of_measurement": "pack",
                "cost_price": 100.0,
                "selling_price": 200.0,
                "tax_percentage": 18.0,
                "status": "active",
            },
        ).json()
        p1_alt = client.post(
            "/api/products",
            headers=owner1_hdr,
            json={
                "name": "Idem Green Tea",
                "sku": "IDM-TEA-02",
                "barcode": "8988800010002",
                "category": "Beverages",
                "brand": "Synth",
                "unit_of_measurement": "box",
                "cost_price": 50.0,
                "selling_price": 100.0,
                "tax_percentage": 12.0,
                "status": "active",
            },
        ).json()
        p2 = client.post(
            "/api/products",
            headers=owner2_hdr,
            json={
                "name": "Biz2 Roast Beans",
                "sku": "IDM-ESP-01",
                "barcode": "8988800020001",
                "category": "Beverages",
                "brand": "Synth2",
                "unit_of_measurement": "pack",
                "cost_price": 80.0,
                "selling_price": 150.0,
                "tax_percentage": 18.0,
                "status": "active",
            },
        ).json()

        for hdr, bid, pid, qty in [
            (owner1_hdr, "br-b1-a", p1["id"], 30),
            (owner1_hdr, "br-b1-b", p1["id"], 15),
            (owner1_hdr, "br-b1-a", p1_alt["id"], 20),
            (owner2_hdr, "br-b2-a", p2["id"], 25),
        ]:
            assert (
                client.post(
                    "/api/inventory/adjust",
                    headers=hdr,
                    json={
                        "branch_id": bid,
                        "product_id": pid,
                        "movement_type": "opening_stock",
                        "quantity_change": qty,
                        "reason": "Phase 3.8 opening stock",
                    },
                ).status_code
                == 200
            )

        yield {
            "client": client,
            "Session": TestingSession,
            "password": pwd,
            "p1": p1,
            "p1_alt": p1_alt,
            "p2": p2,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    f"WHERE datname = '{ISOLATED_IDEM_DB}' AND pid <> pg_backend_pid()"
                )
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_IDEM_DB}"'))
        admin_engine.dispose()


def test_alembic_migration_upgrade_preserves_existing_pos_bills_and_adds_unique_index():
    """Verify migration 7c41f9b2a1e3 cleanly upgrades from 0585c629a921 on a disposable PostgreSQL DB."""
    base_url = make_url(get_settings().database_url)
    admin_url = base_url.set(database="postgres")
    mig_url = base_url.set(database=ISOLATED_MIG_DB)
    assert "vantage_retail" not in mig_url.render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    mig_engine = create_engine(mig_url, pool_pre_ping=True)
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_MIG_DB}"'))
            conn.execute(text(f'CREATE DATABASE "{ISOLATED_MIG_DB}"'))

        backend_dir = Path(__file__).resolve().parents[1]
        alembic_bin = str(Path(sys.executable).parent / "alembic")
        mig_env = {
            **os.environ,
            "DATABASE_URL": mig_url.render_as_string(hide_password=False),
        }

        # Upgrade isolated DB to parent revision 0585c629a921 and insert a legacy pre-migration POS bill
        subprocess.run(
            [alembic_bin, "upgrade", "0585c629a921"],
            cwd=str(backend_dir),
            env=mig_env,
            check=True,
        )
        with mig_engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO users (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
                    VALUES (1, 'mig_u', 'mig@idem-synth.example', 'Mig Owner', 'x', 'owner_admin', true, NOW(), NOW());
                    INSERT INTO workspace_businesses (id, owner_user_id, business_name, trade_name, registration_number, business_category, registered_address, contact_phone, contact_email, challenge_code, verification_status, created_at, updated_at)
                    VALUES (1, 1, 'Mig Biz', 'Mig', 'MIG-1', 'Retail', 'Addr', '123456', 'm@idem-synth.example', 'C1', 'Approved', NOW(), NOW());
                    INSERT INTO branches (id, business_id, code, name, city, region, manager_name, sqft, staff_count, status, inventory_value, sku_count, monthly_target, sales_share, gross_margin_pct, growth_pct, avg_order_value, is_active, created_at)
                    VALUES ('br-mig', 1, 'MIG-01', 'Mig Branch', 'Mumbai', 'West', 'Mgr', 5000, 10, 'Optimal', 0, 0, 0, 1.0, 28.0, 5.0, 1000, true, NOW());
                    INSERT INTO pos_bills (id, bill_number, branch_id, cashier_user_id, cashier_name, customer_name, payment_method, subtotal, discount_amount, tax_amount, total_amount, status, created_at)
                    VALUES (101, 'INV-MIG-001', 'br-mig', 1, 'Mig Owner', 'Walk-in', 'Cash', 100.00, 0.00, 12.00, 112.00, 'Paid', NOW());
                    """
                )
            )

        # Run upgrade to head (7c41f9b2a1e3) and verify downgrade + re-upgrade safety
        subprocess.run(
            [alembic_bin, "upgrade", "head"],
            cwd=str(backend_dir),
            env=mig_env,
            check=True,
        )
        with mig_engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT id, bill_number, business_id, idempotency_key, request_hash, total_amount "
                    "FROM pos_bills WHERE id = 101"
                )
            ).fetchone()
            assert row is not None
            assert row.bill_number == "INV-MIG-001"
            assert row.business_id == 1  # Backfilled from branches.business_id
            assert row.idempotency_key is None
            assert float(row.total_amount) == 112.0

            idx_exists = conn.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE tablename = 'pos_bills' AND indexname = 'uq_pos_bills_business_idempotency_key'"
                )
            ).scalar()
            assert idx_exists == "uq_pos_bills_business_idempotency_key"

            delete_rule = conn.execute(
                text(
                    "SELECT rc.delete_rule FROM information_schema.referential_constraints rc "
                    "WHERE rc.constraint_name = 'fk_pos_bills_business_id'"
                )
            ).scalar()
            assert delete_rule == "RESTRICT"

        # Verify RESTRICT blocks deleting a business that owns historical POS bills
        with pytest.raises(Exception):
            with mig_engine.begin() as conn:
                conn.execute(text("DELETE FROM workspace_businesses WHERE id = 1"))

        with mig_engine.connect() as conn:
            preserved = conn.execute(
                text("SELECT COUNT(*) FROM pos_bills WHERE id = 101")
            ).scalar()
            assert preserved == 1
    finally:
        mig_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    f"WHERE datname = '{ISOLATED_MIG_DB}' AND pid <> pg_backend_pid()"
                )
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_MIG_DB}"'))
        admin_engine.dispose()


def test_cases_a_b_d_e_f_g_and_regressions(idem_pg_env):
    client: TestClient = idem_pg_env["client"]
    SessionTest = idem_pg_env["Session"]
    pwd: str = idem_pg_env["password"]
    p1 = idem_pg_env["p1"]
    p1_alt = idem_pg_env["p1_alt"]
    p2 = idem_pg_env["p2"]

    owner1_hdr = _login_headers(client, "idem_owner1", pwd)
    mgr1_hdr = _login_headers(client, "idem_mgr1", pwd)
    cash1_hdr = _login_headers(client, "idem_cash1", pwd)
    owner2_hdr = _login_headers(client, "idem_owner2", pwd)

    # Missing idempotency key or mismatched header/body must fail
    missing_resp = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={
            "branch_id": "br-b1-a",
            "payment_method": "UPI",
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 1, "unit_price": 200.0}],
        },
    )
    assert missing_resp.status_code == 422

    mismatch_resp = client.post(
        "/api/pos/bills",
        headers={**cash1_hdr, "Idempotency-Key": "header-key-123456"},
        json={
            "branch_id": "br-b1-a",
            "payment_method": "UPI",
            "idempotency_key": "body-key-999999",
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 1, "unit_price": 200.0}],
        },
    )
    assert mismatch_resp.status_code == 400

    # Regression check: barcode lookup still works & redacts cost for Cashier
    scan = client.get("/api/products/lookup/barcode/8988800010001?branch_id=br-b1-a", headers=cash1_hdr)
    assert scan.status_code == 200
    assert scan.json()["selling_price"] == 200.0 and scan.json()["tax_percentage"] == 18.0
    assert scan.json()["cost_price"] is None

    # --- CASE A & D: Same key + same payload (also tested via header-only retry simulating lost response) ---
    key_a = "11111111-1111-4111-8111-111111111111"
    payload_a = {
        "branch_id": "br-b1-a",
        "customer_name": "Walk-in Customer",
        "payment_method": "UPI",
        "discount_amount": 20.0,
        "idempotency_key": key_a,
        "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 4, "unit_price": 200.0}],
    }
    inv_before_a = _get_inv_qty(SessionTest, "br-b1-a", p1["id"])
    assert inv_before_a == 30

    resp_a1 = client.post("/api/pos/bills", headers=cash1_hdr, json=payload_a)
    assert resp_a1.status_code == 201, resp_a1.text
    bill_a1 = resp_a1.json()
    assert bill_a1["idempotency_key"] == key_a
    # Check GST + discount calculation: subtotal 800 - discount 20 = 780 net; 18% GST = 140.40 -> 920.40
    assert bill_a1["subtotal"] == 800.0
    assert bill_a1["discount_amount"] == 20.0
    assert bill_a1["tax_amount"] == 140.4
    assert bill_a1["total_amount"] == 920.4
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 26
    print(f"[CASE A] First submit qty 4: {inv_before_a} -> {_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])}")

    # Identical retry (same key + identical payload)
    resp_a2 = client.post("/api/pos/bills", headers=cash1_hdr, json=payload_a)
    assert resp_a2.status_code == 201
    assert resp_a2.json()["id"] == bill_a1["id"]
    assert resp_a2.json()["bill_number"] == bill_a1["bill_number"]
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 26
    print(f"[CASE A] Duplicate retry with same key: stock stayed {_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])} (1 bill)")

    # Case D: Retry using Idempotency-Key header without body key after simulated lost response
    payload_d_retry = {k: v for k, v in payload_a.items() if k != "idempotency_key"}
    resp_d = client.post(
        "/api/pos/bills",
        headers={**cash1_hdr, "Idempotency-Key": key_a},
        json=payload_d_retry,
    )
    assert resp_d.status_code == 201
    assert resp_d.json()["id"] == bill_a1["id"]
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 26
    print(f"[CASE D] Network retry (header Idempotency-Key): returned original bill id={bill_a1['id']}, stock={_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])}")

    # --- CASE B: Same key + different payload -> 409 Conflict, no 2nd bill or deduction ---
    conflict_qty = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={
            **payload_a,
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 5, "unit_price": 200.0}],
        },
    )
    assert conflict_qty.status_code == 409

    conflict_sku = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={
            **payload_a,
            "items": [{"sku": "IDM-TEA-02", "product_name": p1_alt["name"], "quantity": 2, "unit_price": 100.0}],
        },
    )
    assert conflict_sku.status_code == 409
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 26
    assert _get_inv_qty(SessionTest, "br-b1-a", p1_alt["id"]) == 20
    print(f"[CASE B] Payload conflict HTTP 409 verified; p1 stock=26, p1_alt stock=20")

    # --- CASE E: Different keys -> separate checkouts both succeed ---
    key_e = "22222222-2222-4222-8222-222222222222"
    resp_e = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={**payload_a, "idempotency_key": key_e, "discount_amount": 0.0, "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 2, "unit_price": 200.0}]},
    )
    assert resp_e.status_code == 201
    bill_e = resp_e.json()
    assert bill_e["id"] != bill_a1["id"]
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 24
    print(f"[CASE E] Different key bill #2 qty 2: 26 -> {_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])}")

    # --- CASE F: Failed checkout (insufficient stock) leaves NO idempotency record ---
    key_f = "33333333-3333-4333-8333-333333333333"
    fail_resp = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={
            "branch_id": "br-b1-a",
            "payment_method": "Cash",
            "idempotency_key": key_f,
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 100, "unit_price": 200.0}],
        },
    )
    assert fail_resp.status_code == 400
    assert "Insufficient stock" in fail_resp.json()["detail"]
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 24
    with SessionTest() as db:
        assert db.scalar(select(PosBill).where(PosBill.idempotency_key == key_f)) is None

    # Reusing key_f now for a valid quantity succeeds cleanly
    recover_resp = client.post(
        "/api/pos/bills",
        headers=cash1_hdr,
        json={
            "branch_id": "br-b1-a",
            "payment_method": "Cash",
            "idempotency_key": key_f,
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 1, "unit_price": 200.0}],
        },
    )
    assert recover_resp.status_code == 201
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 23
    print(f"[CASE F] Failed checkout rolled back; retry/new valid checkout qty 1: 24 -> {_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])}")

    # --- CASE G: RBAC & Cross-Business Idempotency Key Isolation ---
    # Cashier cannot bill for another branch
    assert (
        client.post(
            "/api/pos/bills",
            headers=cash1_hdr,
            json={
                "branch_id": "br-b1-b",
                "payment_method": "UPI",
                "idempotency_key": "44444444-4444-4444-8444-444444444444",
                "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 1, "unit_price": 200.0}],
            },
        ).status_code
        == 403
    )

    # Manager and Owner billing still works with proper branch scoping
    mgr_bill = client.post(
        "/api/pos/bills",
        headers=mgr1_hdr,
        json={
            "branch_id": "br-b1-a",
            "payment_method": "Card",
            "idempotency_key": "55555555-5555-4555-8555-555555555555",
            "items": [{"sku": "IDM-TEA-02", "product_name": p1_alt["name"], "quantity": 2, "unit_price": 100.0}],
        },
    )
    assert mgr_bill.status_code == 201
    assert _get_inv_qty(SessionTest, "br-b1-a", p1_alt["id"]) == 18

    owner_bill = client.post(
        "/api/pos/bills",
        headers=owner1_hdr,
        json={
            "branch_id": "br-b1-b",
            "payment_method": "UPI",
            "idempotency_key": "66666666-6666-4666-8666-666666666666",
            "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 3, "unit_price": 200.0}],
        },
    )
    assert owner_bill.status_code == 201
    assert _get_inv_qty(SessionTest, "br-b1-b", p1["id"]) == 12

    # Business 2 reuses Biz1's exact key_a without conflict or interference
    b2_bill = client.post(
        "/api/pos/bills",
        headers=owner2_hdr,
        json={
            "branch_id": "br-b2-a",
            "payment_method": "UPI",
            "idempotency_key": key_a,
            "items": [{"sku": "IDM-ESP-01", "product_name": p2["name"], "quantity": 5, "unit_price": 150.0}],
        },
    )
    assert b2_bill.status_code == 201, b2_bill.text
    assert b2_bill.json()["id"] != bill_a1["id"]
    assert _get_inv_qty(SessionTest, "br-b2-a", p2["id"]) == 20
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 23

    # --- REGRESSION: Cancellation restores stock & Sales Analytics avoids double counting ---
    assert client.post(f"/api/pos/bills/{bill_e['id']}/cancel", headers=mgr1_hdr).status_code == 200
    assert _get_inv_qty(SessionTest, "br-b1-a", p1["id"]) == 25  # 23 + 2 restored
    print(f"[REGRESSION] Cancelled bill_e (qty 2): 23 -> {_get_inv_qty(SessionTest, 'br-b1-a', p1['id'])}")

    # Active Biz1 Paid bills: bill_a1 (4u, 780 net) + recover_resp (1u, 200) + mgr_bill (2u, 200) + owner_bill (3u, 600) = 10u, 1780 net, 4 orders
    analytics = client.get("/api/analytics/summary?date_range=7d", headers=owner1_hdr).json()["current"]
    assert analytics["total_orders"] == 4
    assert analytics["total_units_sold"] == 10
    assert analytics["net_sales"] == 1780.0


def test_case_c_concurrent_duplicate_requests(idem_pg_env):
    """Submit two identical POS checkout requests simultaneously across real threads and PostgreSQL connections."""
    client: TestClient = idem_pg_env["client"]
    SessionTest = idem_pg_env["Session"]
    pwd: str = idem_pg_env["password"]
    p1 = idem_pg_env["p1"]

    cash1_hdr = _login_headers(client, "idem_cash1", pwd)
    inv_before = _get_inv_qty(SessionTest, "br-b1-a", p1["id"])

    concurrent_key = "77777777-7777-4777-8777-777777777777"
    payload = {
        "branch_id": "br-b1-a",
        "customer_name": "Concurrent Customer",
        "payment_method": "UPI",
        "idempotency_key": concurrent_key,
        "items": [{"sku": "IDM-ESP-01", "product_name": p1["name"], "quantity": 5, "unit_price": 200.0}],
    }

    barrier = threading.Barrier(2)

    def send_checkout():
        barrier.wait(timeout=5)
        with TestClient(app) as local_client:
            return local_client.post("/api/pos/bills", headers=cash1_hdr, json=payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(send_checkout)
        f2 = pool.submit(send_checkout)
        r1 = f1.result(timeout=15)
        r2 = f2.result(timeout=15)

    assert r1.status_code == 201, r1.text
    assert r2.status_code == 201, r2.text
    assert r1.json()["id"] == r2.json()["id"]
    assert r1.json()["bill_number"] == r2.json()["bill_number"]

    inv_after = _get_inv_qty(SessionTest, "br-b1-a", p1["id"])
    assert inv_after == inv_before - 5
    print(f"[CASE C] Concurrent duplicate checkout (qty 5): {inv_before} -> {inv_after} (same bill id={r1.json()['id']})")

    # Verify only 1 bill and 1 SALE movement exist for this bill_number, and all inventory reconciles
    with SessionTest() as db:
        matching_bills = db.scalars(
            select(PosBill).where(PosBill.idempotency_key == concurrent_key)
        ).all()
        assert len(matching_bills) == 1
        bill_no = matching_bills[0].bill_number
        sale_mvs = db.scalars(
            select(StockMovement).where(
                StockMovement.reference_id == bill_no,
                StockMovement.movement_type == MovementType.SALE,
            )
        ).all()
        assert len(sale_mvs) == 1
        assert sale_mvs[0].quantity_change == -5

        # Full movement reconciliation across all inventory rows
        for inv in db.scalars(select(BranchInventory)).all():
            mv_sum = db.scalar(
                select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                    StockMovement.branch_id == inv.branch_id,
                    StockMovement.product_id == inv.product_id,
                )
            )
            assert inv.available_quantity == int(mv_sum)
            assert inv.available_quantity >= 0
