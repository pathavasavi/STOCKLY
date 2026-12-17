from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import secrets
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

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
    PosBillItem,
    Product,
    PurchaseOrder,
    PurchaseReceiptItem,
    StockMovement,
    StockTransfer,
    User,
    WorkspaceBusiness,
)

ISOLATED_DB_NAME = "aislepilot_phase37_e2e_test"


def _login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, f"Login failed for {identifier}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="module")
def e2e_pg_env():
    """
    Create a disposable PostgreSQL database (`aislepilot_phase37_e2e_test`) completely
    isolated from `vantage_retail` and recovery databases, run full PostgreSQL
    end-to-end tests against it via FastAPI TestClient, and drop it on teardown.
    """
    base_url = make_url(get_settings().database_url)
    assert "vantage_retail" in (base_url.database or "")
    admin_url = base_url.set(database="postgres")
    test_url = base_url.set(database=ISOLATED_DB_NAME)
    assert ISOLATED_DB_NAME == test_url.database
    assert "vantage_retail" not in test_url.render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_DB_NAME}"'))
        conn.execute(text(f'CREATE DATABASE "{ISOLATED_DB_NAME}"'))

    test_engine = create_engine(test_url, pool_pre_ping=True)
    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(test_engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    pwd = f"E2e!{secrets.token_urlsafe(8)}"
    try:
        with TestingSession() as db:
            # Disposable synthetic businesses, branches, users (no real customer/supplier data)
            u_admin = User(
                username="admin",
                email="admin@e2e-synthetic.local",
                full_name="Synthetic Owner",
                password_hash=hash_password(pwd),
                role=Role.OWNER_ADMIN,
                business_id=None,
                is_active=True,
            )
            u_mgr_mum = User(
                username="mgr.mumbai",
                email="mgr.mum@e2e-synthetic.local",
                full_name="Synthetic Mumbai Mgr",
                password_hash=hash_password(pwd),
                role=Role.BRANCH_MANAGER,
                branch_id=None,
                business_id=None,
                is_active=True,
            )
            u_mgr_del = User(
                username="mgr.delhi",
                email="mgr.del@e2e-synthetic.local",
                full_name="Synthetic Delhi Mgr",
                password_hash=hash_password(pwd),
                role=Role.BRANCH_MANAGER,
                branch_id=None,
                business_id=None,
                is_active=True,
            )
            u_cash_mum = User(
                username="cashier.mumbai",
                email="cash.mum@e2e-synthetic.local",
                full_name="Synthetic Mumbai Cashier",
                password_hash=hash_password(pwd),
                role=Role.CASHIER,
                branch_id=None,
                business_id=None,
                is_active=True,
            )
            u_b2_owner = User(
                username="b2.owner",
                email="b2.owner@e2e-synthetic.local",
                full_name="Synthetic Biz2 Owner",
                password_hash=hash_password(pwd),
                role=Role.OWNER_ADMIN,
                business_id=None,
                is_active=True,
            )
            db.add_all([u_admin, u_mgr_mum, u_mgr_del, u_cash_mum, u_b2_owner])
            db.flush()

            biz1 = WorkspaceBusiness(
                owner_user_id=u_admin.id,
                business_name="Synthetic Retail Org One",
                trade_name="Org One",
                registration_number="SYN-REG-001",
                business_category="Multi-Category Retail",
                registered_address="100 Test Park",
                contact_phone="+91-0000000001",
                contact_email="org1@e2e-synthetic.local",
                challenge_code="AP-SYN-1",
                verification_status="Approved",
            )
            biz2 = WorkspaceBusiness(
                owner_user_id=u_b2_owner.id,
                business_name="Synthetic Retail Org Two",
                trade_name="Org Two",
                registration_number="SYN-REG-002",
                business_category="Retail",
                registered_address="200 Test Park",
                contact_phone="+91-0000000002",
                contact_email="org2@e2e-synthetic.local",
                challenge_code="AP-SYN-2",
                verification_status="Approved",
            )
            db.add_all([biz1, biz2])
            db.flush()

            db.add_all(
                [
                    AppSettings(business_id=biz1.id, safety_cover_days=5, default_tax_rate_pct=12.0),
                    AppSettings(business_id=biz2.id, safety_cover_days=5, default_tax_rate_pct=18.0),
                    Branch(
                        id="br-mum",
                        business_id=biz1.id,
                        code="MUM-01",
                        name="Mumbai Flagship (Test)",
                        city="Mumbai",
                        region="West",
                        manager_name="Synthetic Mumbai Mgr",
                        is_active=True,
                    ),
                    Branch(
                        id="br-del",
                        business_id=biz1.id,
                        code="DEL-03",
                        name="Delhi Hub (Test)",
                        city="Delhi",
                        region="North",
                        manager_name="Synthetic Delhi Mgr",
                        is_active=True,
                    ),
                    Branch(
                        id="br-b2",
                        business_id=biz2.id,
                        code="B2-01",
                        name="Biz2 Branch (Test)",
                        city="Pune",
                        region="West",
                        manager_name="Synthetic Biz2 Owner",
                        is_active=True,
                    ),
                ]
            )
            db.flush()

            u_admin.business_id = biz1.id
            u_mgr_mum.business_id = biz1.id
            u_mgr_mum.branch_id = "br-mum"
            u_mgr_del.business_id = biz1.id
            u_mgr_del.branch_id = "br-del"
            u_cash_mum.business_id = biz1.id
            u_cash_mum.branch_id = "br-mum"
            u_b2_owner.business_id = biz2.id
            db.commit()

        client = TestClient(app)
        yield {
            "client": client,
            "Session": TestingSession,
            "password": pwd,
            "state": {},
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        test_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    f"WHERE datname = '{ISOLATED_DB_NAME}' AND pid <> pg_backend_pid()"
                )
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_DB_NAME}"'))
        admin_engine.dispose()


def _get_inv_qty(SessionLocalTest, branch_id: str, product_id: int) -> int:
    with SessionLocalTest() as db:
        inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == branch_id,
                BranchInventory.product_id == product_id,
            )
        )
        return inv.available_quantity if inv is not None else 0


def test_task2_complete_pos_workflow(e2e_pg_env):
    client: TestClient = e2e_pg_env["client"]
    SessionTest = e2e_pg_env["Session"]
    pwd: str = e2e_pg_env["password"]

    owner_hdr = _login_headers(client, "admin", pwd)
    mgr_mum_hdr = _login_headers(client, "mgr.mumbai", pwd)
    cashier_hdr = _login_headers(client, "cashier.mumbai", pwd)

    # 1. Create disposable test product with unique barcode
    prod_resp = client.post(
        "/api/products",
        headers=owner_hdr,
        json={
            "name": "Synthetic Filter Coffee 500g",
            "sku": "SYN-POS-101",
            "barcode": "8999900012345",
            "category": "Beverages",
            "brand": "SynthBrand",
            "unit_of_measurement": "pack",
            "cost_price": 60.0,
            "selling_price": 100.0,
            "tax_percentage": 18.0,
            "status": "active",
        },
    )
    assert prod_resp.status_code == 201, prod_resp.text
    prod_id = prod_resp.json()["id"]

    # 2. Add opening stock = 20 units to br-mum
    inv_before_open = _get_inv_qty(SessionTest, "br-mum", prod_id)
    adj_resp = client.post(
        "/api/inventory/adjust",
        headers=owner_hdr,
        json={
            "branch_id": "br-mum",
            "product_id": prod_id,
            "movement_type": "opening_stock",
            "quantity_change": 20,
            "reason": "Phase 3.7 E2E opening stock",
            "minimum_stock_level": 5,
            "reorder_level": 10,
        },
    )
    assert adj_resp.status_code == 200, adj_resp.text
    inv_after_open = _get_inv_qty(SessionTest, "br-mum", prod_id)
    assert inv_before_open == 0 and inv_after_open == 20
    print(f"[TASK 2] Opening stock br-mum: {inv_before_open} -> {inv_after_open}")

    # 3-5. Cashier scans valid barcode + rejects invalid barcode
    scan_ok = client.get(
        "/api/products/lookup/barcode/8999900012345?branch_id=br-mum",
        headers=cashier_hdr,
    )
    assert scan_ok.status_code == 200, scan_ok.text
    scan_data = scan_ok.json()
    assert scan_data["sku"] == "SYN-POS-101"
    assert scan_data["selling_price"] == 100.0
    assert scan_data["tax_percentage"] == 18.0
    assert scan_data["cost_price"] is None  # Redacted for Cashier

    scan_bad = client.get(
        "/api/products/lookup/barcode/INVALID-9999999",
        headers=cashier_hdr,
    )
    assert scan_bad.status_code == 404

    # 6-9. Complete POS bill (qty=3, UPI): 20 -> 17
    bill_payload = {
        "branch_id": "br-mum",
        "customer_name": "Test Walk-In",
        "payment_method": "UPI",
        "discount_amount": 0.0,
        "idempotency_key": "phase37-pos-bill-1",
        "items": [
            {
                "sku": "SYN-POS-101",
                "product_name": "Synthetic Filter Coffee 500g",
                "quantity": 3,
                "unit_price": 100.0,
                "discount_amount": 0.0,
            }
        ],
    }
    bill1_resp = client.post("/api/pos/bills", headers=cashier_hdr, json=bill_payload)
    assert bill1_resp.status_code == 201, bill1_resp.text
    bill1 = bill1_resp.json()
    assert bill1["status"] == "Paid"
    assert bill1["subtotal"] == 300.0
    assert bill1["tax_amount"] == 54.0
    assert bill1["total_amount"] == 354.0
    inv_after_bill1 = _get_inv_qty(SessionTest, "br-mum", prod_id)
    assert inv_after_bill1 == 17
    print(f"[TASK 2] After Paid POS bill #1 (qty 3): 20 -> {inv_after_bill1}")

    with SessionTest() as db:
        mv_sale = db.scalar(
            select(StockMovement).where(
                StockMovement.reference_id == bill1["bill_number"],
                StockMovement.movement_type == MovementType.SALE,
            )
        )
        assert mv_sale is not None
        assert mv_sale.quantity_change == -3
        assert mv_sale.quantity_before == 20 and mv_sale.quantity_after == 17

    # 10. Completed bill appears in Sales Analytics without double counting
    sum_resp = client.get("/api/analytics/summary?date_range=7d", headers=owner_hdr)
    assert sum_resp.status_code == 200
    cur = sum_resp.json()["current"]
    assert cur["total_orders"] == 1
    assert cur["total_units_sold"] == 3
    assert cur["net_sales"] == 300.0
    assert cur["gross_profit"] == 120.0  # (100 - 60) * 3

    # Insufficient stock rollback test (qty 50 > 17 available)
    bad_bill_resp = client.post(
        "/api/pos/bills",
        headers=cashier_hdr,
        json={
            **bill_payload,
            "idempotency_key": "phase37-pos-bill-bad",
            "items": [{**bill_payload["items"][0], "quantity": 50}],
        },
    )
    assert bad_bill_resp.status_code == 400
    assert "Insufficient stock" in bad_bill_resp.json()["detail"]
    assert _get_inv_qty(SessionTest, "br-mum", prod_id) == 17
    with SessionTest() as db:
        assert db.scalar(select(func.count()).select_from(PosBill)) == 1

    # Duplicate backend POS submit with SAME idempotency_key returns ORIGINAL bill without double deduction
    dup_resp = client.post("/api/pos/bills", headers=cashier_hdr, json=bill_payload)
    assert dup_resp.status_code == 201
    assert dup_resp.json()["id"] == bill1["id"]
    assert _get_inv_qty(SessionTest, "br-mum", prod_id) == 17

    # Separate checkout with a NEW idempotency_key creates bill #2: 17 -> 14
    bill2_resp = client.post(
        "/api/pos/bills",
        headers=cashier_hdr,
        json={**bill_payload, "idempotency_key": "phase37-pos-bill-2"},
    )
    assert bill2_resp.status_code == 201
    bill2 = bill2_resp.json()
    assert bill2["id"] != bill1["id"]
    inv_after_bill2 = _get_inv_qty(SessionTest, "br-mum", prod_id)
    assert inv_after_bill2 == 14
    print(f"[TASK 2] After separate POS bill #2 (qty 3): 17 -> {inv_after_bill2}")

    # Cancel bill: Cashier forbidden (403); Branch Manager cancels bill #2 -> restores 14 -> 17
    assert client.post(f"/api/pos/bills/{bill2['id']}/cancel", headers=cashier_hdr).status_code == 403
    cancel_resp = client.post(f"/api/pos/bills/{bill2['id']}/cancel", headers=mgr_mum_hdr)
    assert cancel_resp.status_code == 200, cancel_resp.text
    assert cancel_resp.json()["status"] == "Cancelled"
    inv_after_cancel = _get_inv_qty(SessionTest, "br-mum", prod_id)
    assert inv_after_cancel == 17
    print(f"[TASK 2] After cancelling bill #2 (qty 3): 14 -> {inv_after_cancel}")

    # Duplicate cancel blocked
    assert client.post(f"/api/pos/bills/{bill2['id']}/cancel", headers=mgr_mum_hdr).status_code == 400

    # Analytics after cancel excludes cancelled bill
    sum_after = client.get("/api/analytics/summary?date_range=7d", headers=owner_hdr).json()["current"]
    assert sum_after["total_orders"] == 1
    assert sum_after["total_units_sold"] == 3
    assert sum_after["net_sales"] == 300.0

    e2e_pg_env["state"]["pos_prod_id"] = prod_id
    e2e_pg_env["state"]["bill1_id"] = bill1["id"]
    e2e_pg_env["state"]["bill2_id"] = bill2["id"]


def test_task3_purchasing_workflow_with_stale_safety_partial_and_duplicate_receive(e2e_pg_env):
    client: TestClient = e2e_pg_env["client"]
    SessionTest = e2e_pg_env["Session"]
    pwd: str = e2e_pg_env["password"]

    owner_hdr = _login_headers(client, "admin", pwd)
    mgr_del_hdr = _login_headers(client, "mgr.delhi", pwd)

    # Create fresh test product at br-del + stale test product setup at br-del (later) ->
    # Wait: Task 2 already created a Paid bill TODAY on br-mum (so br-mum is FRESH!).
    # Meanwhile br-del has NO fresh sales yet -> let's give br-del a STALE historical sale
    # (8 days ago) for SKU SYN-PO-STL, and verify Phase 3.6 stale guard pauses it on br-del,
    # while running full PO workflow cleanly on fresh br-mum!
    prod_fresh = client.post(
        "/api/products",
        headers=owner_hdr,
        json={
            "name": "Synthetic Espresso Beans 1kg",
            "sku": "SYN-PO-201",
            "barcode": "8999900022345",
            "category": "Beverages",
            "brand": "SynthBrand",
            "unit_of_measurement": "bag",
            "cost_price": 250.0,
            "selling_price": 450.0,
            "tax_percentage": 12.0,
            "status": "active",
        },
    ).json()

    prod_stale = client.post(
        "/api/products",
        headers=owner_hdr,
        json={
            "name": "Synthetic Kettle Stale Branch",
            "sku": "SYN-PO-STL",
            "barcode": "8999900022346",
            "category": "Home & Living",
            "brand": "SynthBrand",
            "unit_of_measurement": "pcs",
            "cost_price": 400.0,
            "selling_price": 750.0,
            "tax_percentage": 12.0,
            "status": "active",
        },
    ).json()

    # 1. Create synthetic supplier and map both products
    sup_resp = client.post(
        "/api/suppliers",
        headers=owner_hdr,
        json={
            "code": "SYN-SUP-01",
            "name": "Synthetic Roasters Wholesale",
            "contact_person": "QA Synthetic",
            "phone": "+91-0000009999",
            "email": "supplier@e2e-synthetic.example",
            "address": "Plot 9, Test Industrial Area",
            "default_lead_time_days": 4,
            "status": "active",
            "products": [
                {"product_id": prod_fresh["id"], "unit_cost": 240.0, "lead_time_days": 3, "is_preferred": True},
                {"product_id": prod_stale["id"], "unit_cost": 380.0, "lead_time_days": 4, "is_preferred": True},
            ],
        },
    )
    assert sup_resp.status_code == 201, sup_resp.text
    sup_id = sup_resp.json()["id"]

    # Add low opening stock: 4 units of SYN-PO-201 on fresh br-mum (reorder=20), 4 units of SYN-PO-STL on br-del
    assert client.post(
        "/api/inventory/adjust",
        headers=owner_hdr,
        json={
            "branch_id": "br-mum",
            "product_id": prod_fresh["id"],
            "movement_type": "opening_stock",
            "quantity_change": 4,
            "reason": "Low stock trigger for fresh branch PO suggestion",
            "minimum_stock_level": 5,
            "reorder_level": 20,
        },
    ).status_code == 200
    assert client.post(
        "/api/inventory/adjust",
        headers=owner_hdr,
        json={
            "branch_id": "br-del",
            "product_id": prod_stale["id"],
            "movement_type": "opening_stock",
            "quantity_change": 4,
            "reason": "Low stock trigger on stale branch",
            "minimum_stock_level": 5,
            "reorder_level": 20,
        },
    ).status_code == 200

    # Add fresh sales today on br-mum for SYN-PO-201 (4 units) AND stale sales (8d ago, 5 units) on br-del for SYN-PO-STL
    assert client.post(
        "/api/pos/bills",
        headers=_login_headers(client, "cashier.mumbai", pwd),
        json={
            "branch_id": "br-mum",
            "customer_name": "Fresh Sale",
            "payment_method": "Card",
            "idempotency_key": "phase37-pos-fresh-sale",
            "items": [{"sku": "SYN-PO-201", "product_name": prod_fresh["name"], "quantity": 1, "unit_price": 450.0}],
        },
    ).status_code == 201
    # Opening 4 - 1 sold = 3 units at br-mum
    inv_mum_before_po = _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"])
    assert inv_mum_before_po == 3

    with SessionTest() as db:
        stale_dt = datetime.now(timezone.utc) - timedelta(days=8)
        b_stale = PosBill(
            bill_number="SYN-DEL-STALE-1",
            branch_id="br-del",
            cashier_user_id=3,
            cashier_name="Mgr Delhi",
            customer_name="Old Sale",
            payment_method="Cash",
            subtotal=3750.0,
            discount_amount=0.0,
            tax_amount=450.0,
            total_amount=4200.0,
            status="Paid",
            created_at=stale_dt,
        )
        b_stale.items.append(
            PosBillItem(
                product_id=prod_stale["id"],
                sku="SYN-PO-STL",
                product_name=prod_stale["name"],
                category="Home & Living",
                quantity=5,
                unit_price=750.0,
                cost_price_at_sale=400.0,
                discount_amount=0.0,
                tax_amount=450.0,
                net_sales_amount=3750.0,
                line_total=3750.0,
            )
        )
        db.add(b_stale)
        db.commit()

    # 2. Verify suggestions: br-del stale demand suggestion is Paused (Stale POS) & blocked from bypass (409),
    #    while br-mum fresh branch generates an actionable suggestion!
    sug_del = client.get("/api/purchase-orders/suggestions?branch_id=br-del", headers=mgr_del_hdr).json()
    assert sug_del["is_stale_data"] is True
    stl_item = next(it for it in sug_del["items"] if it["sku"] == "SYN-PO-STL")
    assert stl_item["is_paused_stale_pos"] is True
    assert stl_item["suggested_order_qty"] == 0

    bypass_po = client.post(
        "/api/purchase-orders",
        headers=owner_hdr,
        json={
            "supplier_id": sup_id,
            "branch_id": "br-del",
            "source": "Suggestion",
            "submit_for_approval": False,
            "items": [{"product_id": prod_stale["id"], "sku": "SYN-PO-STL", "product_name": prod_stale["name"], "ordered_quantity": 25}],
        },
    )
    assert bypass_po.status_code == 409

    sug_mum = client.get("/api/purchase-orders/suggestions?branch_id=br-mum", headers=owner_hdr).json()
    assert sug_mum["is_stale_data"] is False
    fresh_sug = next(it for it in sug_mum["items"] if it["sku"] == "SYN-PO-201")
    assert fresh_sug["is_paused_stale_pos"] is False
    assert fresh_sug["actionable"] is True
    assert fresh_sug["suggested_order_qty"] > 0
    ordered_qty = fresh_sug["suggested_order_qty"]  # e.g. 37

    # 3. Create PO from fresh suggestion
    po_resp = client.post(
        "/api/purchase-orders",
        headers=owner_hdr,
        json={
            "supplier_id": sup_id,
            "branch_id": "br-mum",
            "source": "Suggestion",
            "submit_for_approval": True,
            "items": [
                {
                    "product_id": prod_fresh["id"],
                    "sku": "SYN-PO-201",
                    "product_name": prod_fresh["name"],
                    "ordered_quantity": ordered_qty,
                    "unit_cost": 240.0,
                    "tax_percentage": 12.0,
                }
            ],
        },
    )
    assert po_resp.status_code == 201, po_resp.text
    po = po_resp.json()
    assert po["status"] == "Pending approval"
    po_item_id = po["items"][0]["id"]

    # 4. Approval: Branch Manager denied (403); Owner approves
    assert client.post(f"/api/purchase-orders/{po['id']}/approve", headers=mgr_del_hdr).status_code == 403
    app_resp = client.post(f"/api/purchase-orders/{po['id']}/approve", headers=owner_hdr)
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "Approved"

    # 5-9. Partial receive (15 units) -> stock 3 -> 18, remaining = ordered_qty - 15
    partial_qty = min(15, ordered_qty - 5)
    rec1_resp = client.post(
        f"/api/purchase-orders/{po['id']}/receive",
        headers=owner_hdr,
        json={
            "delivery_reference": "SYN-GRN-001",
            "notes": "First partial shipment",
            "items": [{"po_item_id": po_item_id, "quantity_received": partial_qty}],
        },
    )
    assert rec1_resp.status_code == 200, rec1_resp.text
    rec1_data = rec1_resp.json()
    assert rec1_data["status"] == "Partially received"
    assert rec1_data["items"][0]["received_quantity"] == partial_qty
    assert rec1_data["items"][0]["remaining_quantity"] == ordered_qty - partial_qty
    inv_after_rec1 = _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"])
    assert inv_after_rec1 == inv_mum_before_po + partial_qty
    print(f"[TASK 3] PO partial receive (+{partial_qty} of {ordered_qty}): {inv_mum_before_po} -> {inv_after_rec1}")

    # 10. Duplicate delivery_reference rejected (409) & stock unchanged
    dup_rec = client.post(
        f"/api/purchase-orders/{po['id']}/receive",
        headers=owner_hdr,
        json={
            "delivery_reference": "SYN-GRN-001",
            "items": [{"po_item_id": po_item_id, "quantity_received": 5}],
        },
    )
    assert dup_rec.status_code == 409
    assert _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"]) == inv_after_rec1

    # Over-receive rejected (400)
    over_rec = client.post(
        f"/api/purchase-orders/{po['id']}/receive",
        headers=owner_hdr,
        json={
            "delivery_reference": "SYN-GRN-OVER",
            "items": [{"po_item_id": po_item_id, "quantity_received": ordered_qty}],
        },
    )
    assert over_rec.status_code == 400
    assert _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"]) == inv_after_rec1

    # Receive remaining units -> Received
    rem_qty = ordered_qty - partial_qty
    rec2_resp = client.post(
        f"/api/purchase-orders/{po['id']}/receive",
        headers=owner_hdr,
        json={
            "delivery_reference": "SYN-GRN-002",
            "notes": "Final shipment",
            "items": [{"po_item_id": po_item_id, "quantity_received": rem_qty}],
        },
    )
    assert rec2_resp.status_code == 200, rec2_resp.text
    assert rec2_resp.json()["status"] == "Received"
    assert rec2_resp.json()["items"][0]["remaining_quantity"] == 0
    inv_after_rec2 = _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"])
    assert inv_after_rec2 == inv_mum_before_po + ordered_qty
    print(f"[TASK 3] PO final receive (+{rem_qty}): {inv_after_rec1} -> {inv_after_rec2}")

    # Receiving already-Received PO rejected (400) & stock unchanged
    dup_final = client.post(
        f"/api/purchase-orders/{po['id']}/receive",
        headers=owner_hdr,
        json={
            "delivery_reference": "SYN-GRN-003",
            "items": [{"po_item_id": po_item_id, "quantity_received": 1}],
        },
    )
    assert dup_final.status_code == 400
    assert _get_inv_qty(SessionTest, "br-mum", prod_fresh["id"]) == inv_after_rec2

    e2e_pg_env["state"]["po_id"] = po["id"]
    e2e_pg_env["state"]["sup_id"] = sup_id
    e2e_pg_env["state"]["po_fresh_prod_id"] = prod_fresh["id"]


def test_task4_stock_transfers_lifecycle_partial_receive_and_guards(e2e_pg_env):
    client: TestClient = e2e_pg_env["client"]
    SessionTest = e2e_pg_env["Session"]
    pwd: str = e2e_pg_env["password"]

    owner_hdr = _login_headers(client, "admin", pwd)
    mgr_mum_hdr = _login_headers(client, "mgr.mumbai", pwd)
    mgr_del_hdr = _login_headers(client, "mgr.delhi", pwd)
    cashier_hdr = _login_headers(client, "cashier.mumbai", pwd)

    tr_prod = client.post(
        "/api/products",
        headers=owner_hdr,
        json={
            "name": "Synthetic Ceramic Mug",
            "sku": "SYN-TRF-301",
            "barcode": "8999900032345",
            "category": "Home & Living",
            "brand": "SynthBrand",
            "unit_of_measurement": "pcs",
            "cost_price": 120.0,
            "selling_price": 249.0,
            "tax_percentage": 12.0,
            "status": "active",
        },
    ).json()
    prod_id = tr_prod["id"]

    # Source br-mum stock = 30, destination br-del stock = 5
    assert client.post(
        "/api/inventory/adjust",
        headers=owner_hdr,
        json={
            "branch_id": "br-mum",
            "product_id": prod_id,
            "movement_type": "opening_stock",
            "quantity_change": 30,
            "reason": "Transfer source opening stock",
        },
    ).status_code == 200
    assert client.post(
        "/api/inventory/adjust",
        headers=owner_hdr,
        json={
            "branch_id": "br-del",
            "product_id": prod_id,
            "movement_type": "opening_stock",
            "quantity_change": 5,
            "reason": "Transfer destination opening stock",
        },
    ).status_code == 200

    src_start = _get_inv_qty(SessionTest, "br-mum", prod_id)
    dst_start = _get_inv_qty(SessionTest, "br-del", prod_id)
    assert src_start == 30 and dst_start == 5

    # Excessive quantity transfer rejected cleanly
    assert (
        client.post(
            "/api/stock-transfers",
            headers=owner_hdr,
            json={
                "from_branch_id": "br-mum",
                "to_branch_id": "br-del",
                "items": [{"product_id": prod_id, "requested_qty": 999}],
            },
        ).status_code
        == 400
    )

    # 1. Create Draft transfer (10 units from br-mum -> br-del)
    tr_resp = client.post(
        "/api/stock-transfers",
        headers=mgr_mum_hdr,
        json={
            "from_branch_id": "br-mum",
            "to_branch_id": "br-del",
            "submit_for_approval": False,
            "items": [{"product_id": prod_id, "requested_qty": 10}],
        },
    )
    assert tr_resp.status_code == 201, tr_resp.text
    tr = tr_resp.json()
    tr_id = tr["id"]
    tr_item_id = tr["items"][0]["id"]
    assert tr["status"] == "Draft"

    # 2. Submit & approve (Cashier denied 403; Owner approves — note Branch Managers involved in the transfer also have stock_transfers:approve)
    sub_resp = client.post(f"/api/stock-transfers/{tr_id}/submit", headers=mgr_mum_hdr)
    assert sub_resp.status_code == 200 and sub_resp.json()["status"] == "Submitted"
    assert client.post(f"/api/stock-transfers/{tr_id}/approve", headers=cashier_hdr).status_code == 403

    app_resp = client.post(f"/api/stock-transfers/{tr_id}/approve", headers=owner_hdr)
    assert app_resp.status_code == 200 and app_resp.json()["status"] == "Approved"
    assert _get_inv_qty(SessionTest, "br-mum", prod_id) == 30
    assert _get_inv_qty(SessionTest, "br-del", prod_id) == 5

    # 3. Dispatch (destination manager forbidden; source manager/owner dispatches)
    assert client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=mgr_del_hdr).status_code == 403
    disp_resp = client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=mgr_mum_hdr)
    assert disp_resp.status_code == 200 and disp_resp.json()["status"] == "Dispatched"
    src_after_disp = _get_inv_qty(SessionTest, "br-mum", prod_id)
    assert src_after_disp == 20 and _get_inv_qty(SessionTest, "br-del", prod_id) == 5
    print(f"[TASK 4] Transfer dispatched (-10 at br-mum): {src_start} -> {src_after_disp}")

    # Duplicate dispatch blocked (409)
    assert client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=mgr_mum_hdr).status_code == 409
    assert _get_inv_qty(SessionTest, "br-mum", prod_id) == 20

    # 4. Partial receive (6 of 10 at br-del)
    # Source manager cannot receive at destination if restricted to from_branch
    assert (
        client.post(
            f"/api/stock-transfers/{tr_id}/receive",
            headers=mgr_mum_hdr,
            json={"items": [{"transfer_item_id": tr_item_id, "quantity_received": 6}]},
        ).status_code
        == 403
    )
    rec1_resp = client.post(
        f"/api/stock-transfers/{tr_id}/receive",
        headers=mgr_del_hdr,
        json={"items": [{"transfer_item_id": tr_item_id, "quantity_received": 6}], "notes": "Box 1 arrived"},
    )
    assert rec1_resp.status_code == 200, rec1_resp.text
    assert rec1_resp.json()["status"] == "Partially Received"
    dst_after_rec1 = _get_inv_qty(SessionTest, "br-del", prod_id)
    assert dst_after_rec1 == 11
    print(f"[TASK 4] Transfer partial receive (+6 at br-del): {dst_start} -> {dst_after_rec1}")

    # Over-receive blocked (5 > 4 remaining)
    assert (
        client.post(
            f"/api/stock-transfers/{tr_id}/receive",
            headers=mgr_del_hdr,
            json={"items": [{"transfer_item_id": tr_item_id, "quantity_received": 5}]},
        ).status_code
        == 400
    )
    assert _get_inv_qty(SessionTest, "br-del", prod_id) == 11

    # Final receive (remaining 4)
    rec2_resp = client.post(
        f"/api/stock-transfers/{tr_id}/receive",
        headers=mgr_del_hdr,
        json={"items": [{"transfer_item_id": tr_item_id, "quantity_received": 4}], "notes": "Box 2 arrived"},
    )
    assert rec2_resp.status_code == 200, rec2_resp.text
    assert rec2_resp.json()["status"] == "Received"
    dst_after_rec2 = _get_inv_qty(SessionTest, "br-del", prod_id)
    assert dst_after_rec2 == 15
    print(f"[TASK 4] Transfer final receive (+4 at br-del): {dst_after_rec1} -> {dst_after_rec2}")

    # Duplicate receive blocked (409)
    assert client.post(f"/api/stock-transfers/{tr_id}/receive", headers=mgr_del_hdr).status_code == 409
    assert _get_inv_qty(SessionTest, "br-del", prod_id) == 15

    e2e_pg_env["state"]["tr_id"] = tr_id


def test_task5_and_6_consistency_rbac_and_cross_business_isolation(e2e_pg_env):
    client: TestClient = e2e_pg_env["client"]
    SessionTest = e2e_pg_env["Session"]
    pwd: str = e2e_pg_env["password"]

    owner_hdr = _login_headers(client, "admin", pwd)
    mgr_mum_hdr = _login_headers(client, "mgr.mumbai", pwd)
    cashier_hdr = _login_headers(client, "cashier.mumbai", pwd)
    b2_hdr = _login_headers(client, "b2.owner", pwd)

    # TASK 5: Global consistency & movement reconciliation across ALL rows in isolated DB
    with SessionTest() as db:
        invs = list(db.scalars(select(BranchInventory)).all())
        assert len(invs) >= 4
        for inv in invs:
            assert inv.available_quantity >= 0
            mv_sum = db.scalar(
                select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                    StockMovement.branch_id == inv.branch_id,
                    StockMovement.product_id == inv.product_id,
                )
            )
            assert inv.available_quantity == int(mv_sum), (
                f"Mismatch for ({inv.branch_id}, {inv.product_id}): "
                f"inv={inv.available_quantity}, movements={mv_sum}"
            )

        min_after = db.scalar(select(func.min(StockMovement.quantity_after)))
        assert min_after >= 0

        # Receipt qty == PURCHASE_RECEIVED movement sum
        rec_sum = db.scalar(select(func.coalesce(func.sum(PurchaseReceiptItem.quantity_received), 0)))
        mv_po_sum = db.scalar(
            select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                StockMovement.movement_type == MovementType.PURCHASE_RECEIVED
            )
        )
        assert int(rec_sum) == int(mv_po_sum)

        # Transfer OUT & IN reconcile with StockTransfer
        tr_id = e2e_pg_env["state"]["tr_id"]
        tr = db.get(StockTransfer, tr_id)
        tr_out = db.scalar(
            select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                StockMovement.reference_id == tr_id,
                StockMovement.movement_type == MovementType.TRANSFER_OUT,
            )
        )
        tr_in = db.scalar(
            select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                StockMovement.reference_id == tr_id,
                StockMovement.movement_type == MovementType.TRANSFER_IN,
            )
        )
        assert -int(tr_out) == tr.dispatched_qty == 10
        assert int(tr_in) == tr.received_qty == 10

        # Net POS SALE + RETURN == active Paid POS bill item quantities (for POS-checked-out bills)
        sale_net = db.scalar(
            select(func.coalesce(func.sum(StockMovement.quantity_change), 0)).where(
                StockMovement.movement_type.in_([MovementType.SALE, MovementType.RETURN])
            )
        )
        paid_items = db.scalar(
            select(func.coalesce(func.sum(PosBillItem.quantity), 0))
            .select_from(PosBillItem)
            .join(PosBill, PosBill.id == PosBillItem.bill_id)
            .where(PosBill.status == "Paid", PosBill.bill_number != "SYN-DEL-STALE-1")
        )
        assert -int(sale_net) == int(paid_items) == 4
        print(
            f"[TASK 5] Reconciled: inv_rows={len(invs)}, receipts={int(rec_sum)}==PO_mv={int(mv_po_sum)}, "
            f"transfer_out={-int(tr_out)}==transfer_in={int(tr_in)}, paid_pos_qty={int(paid_items)}==net_pos_mv={-int(sale_net)}"
        )

    # TASK 6: Role & cross-business boundaries
    # 1. Manager scoped strictly to assigned branch & cost/profit redacted
    assert client.get("/api/analytics/summary?branch_id=br-del", headers=mgr_mum_hdr).status_code == 403
    mgr_sum = client.get("/api/analytics/summary", headers=mgr_mum_hdr)
    assert mgr_sum.status_code == 200
    assert mgr_sum.json()["scope"] == "br-mum"
    assert mgr_sum.json()["profit_basis"] == "redacted"
    assert mgr_sum.json()["current"]["gross_profit"] is None
    assert mgr_sum.json()["current"]["gross_margin_pct"] is None

    mgr_inv = client.get("/api/inventory", headers=mgr_mum_hdr)
    assert mgr_inv.status_code == 200
    assert all(it["branch_id"] == "br-mum" for it in mgr_inv.json()["items"])
    assert all(it["cost_price"] is None and it["stock_value"] is None for it in mgr_inv.json()["items"])

    # 2. Cashier remains POS-only
    for path in (
        "/api/analytics/summary",
        "/api/purchase-orders",
        "/api/purchase-orders/suggestions",
        "/api/suppliers",
        "/api/stock-transfers",
        "/api/forecasting/products",
        "/api/forecasting/evaluation",
        "/api/festivals/alerts",
        "/api/inventory",
    ):
        assert client.get(path, headers=cashier_hdr).status_code == 403, f"Expected 403 for cashier on {path}"

    # 3. Cross-business isolation (Business 2 Owner vs Business 1 resources)
    assert client.get("/api/analytics/summary?branch_id=br-mum", headers=b2_hdr).status_code == 403
    assert client.get(f"/api/purchase-orders/{e2e_pg_env['state']['po_id']}", headers=b2_hdr).status_code == 403
    assert client.get(f"/api/suppliers/{e2e_pg_env['state']['sup_id']}", headers=b2_hdr).status_code == 403
    assert client.get("/api/stock-transfers", headers=b2_hdr).json() == []
    assert client.get("/api/products", headers=b2_hdr).json()["total"] == 0
    assert client.get("/api/pos/bills", headers=b2_hdr).json() == []
    # Confirm Business 1 Owner still sees full analytics + profit
    owner_sum = client.get("/api/analytics/summary", headers=owner_hdr).json()
    assert owner_sum["scope"] == "all"
    assert owner_sum["profit_basis"] != "redacted"
    assert owner_sum["current"]["gross_profit"] is not None
