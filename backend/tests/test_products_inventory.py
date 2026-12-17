from concurrent.futures import ThreadPoolExecutor
import secrets
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.rbac import Role
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.entities import (
    BranchInventory,
    PosBill,
    Product,
    StockMovement,
    User,
)
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def inv_test_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"inv_admin_{suffix}",
            "email": f"inv_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "inv_mgr": {
            "username": f"inv_mgr_{suffix}",
            "email": f"inv_mgr_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "mgr_mum": {
            "username": f"inv_bm_mum_{suffix}",
            "email": f"inv_bm_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "cashier_mum": {
            "username": f"inv_cashier_{suffix}",
            "email": f"inv_cashier_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
    }

    created_user_ids: list[int] = []
    with SessionLocal() as db:
        for acc in accounts.values():
            u = User(
                username=acc["username"],
                email=acc["email"],
                full_name=acc["username"],
                password_hash=hash_password(acc["password"]),
                role=acc["role"],
                branch_id=acc["branch_id"],
                business_id=1,
                is_active=True,
            )
            db.add(u)
            db.flush()
            acc["id"] = u.id
            created_user_ids.append(u.id)
        db.commit()

    created_product_ids: list[int] = []
    yield {
        "accounts": accounts,
        "suffix": suffix,
        "created_product_ids": created_product_ids,
    }

    # Cleanup test-created bills, movements, inventories, products, users
    with SessionLocal() as db:
        for uid in created_user_ids:
            for bill in db.scalars(select(PosBill).where(PosBill.cashier_user_id == uid)).all():
                db.delete(bill)
        db.flush()
        for pid in created_product_ids:
            for mv in db.scalars(select(StockMovement).where(StockMovement.product_id == pid)).all():
                db.delete(mv)
            for inv in db.scalars(select(BranchInventory).where(BranchInventory.product_id == pid)).all():
                db.delete(inv)
            prod = db.get(Product, pid)
            if prod is not None:
                db.delete(prod)
        db.flush()
        for uid in created_user_ids:
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
        db.commit()


def _headers(client: TestClient, acc: dict) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": acc["username"], "password": acc["password"]},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_create_update_search_and_deactivate_product(client: TestClient, inv_test_env: dict):
    admin_headers = _headers(client, inv_test_env["accounts"]["admin"])
    sfx = inv_test_env["suffix"].upper()

    create_resp = client.post(
        "/api/products",
        json={
            "name": f"Test Linen Blazer {sfx}",
            "sku": f"TST-BLZ-{sfx}",
            "barcode": f"890999{sfx}",
            "category": "Apparel",
            "brand": "Vantage Studio",
            "unit_of_measurement": "pcs",
            "cost_price": 2500.0,
            "selling_price": 4999.0,
            "tax_percentage": 12.0,
            "status": "active",
            "initial_stock": {"br-mum": 20, "br-blr": 15},
            "minimum_stock_level": 5,
            "reorder_level": 12,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    prod = create_resp.json()
    inv_test_env["created_product_ids"].append(prod["id"])
    assert prod["sku"] == f"TST-BLZ-{sfx}"
    assert prod["total_stock"] == 35

    # Search by barcode and SKU
    lookup_resp = client.get(
        f"/api/products/lookup/barcode/890999{sfx}?branch_id=br-mum",
        headers=admin_headers,
    )
    assert lookup_resp.status_code == 200
    assert lookup_resp.json()["branch_stock"] == 20

    list_resp = client.get(
        f"/api/products?search=890999{sfx}&category=Apparel&status=active",
        headers=admin_headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Update product price & name
    upd_resp = client.patch(
        f"/api/products/{prod['id']}",
        json={"name": f"Updated Linen Blazer {sfx}", "selling_price": 5499.0},
        headers=admin_headers,
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["selling_price"] == 5499.0

    # Deactivate & reactivate
    deact_resp = client.post(f"/api/products/{prod['id']}/deactivate", headers=admin_headers)
    assert deact_resp.status_code == 200
    assert deact_resp.json()["status"] == "inactive"

    act_resp = client.post(f"/api/products/{prod['id']}/activate", headers=admin_headers)
    assert act_resp.status_code == 200
    assert act_resp.json()["status"] == "active"


def test_duplicate_sku_and_barcode_prevented(client: TestClient, inv_test_env: dict):
    admin_headers = _headers(client, inv_test_env["accounts"]["admin"])
    sfx = inv_test_env["suffix"].upper()
    pid = inv_test_env["created_product_ids"][0]

    # Duplicate SKU
    dup_sku = client.post(
        "/api/products",
        json={
            "name": "Duplicate SKU Item",
            "sku": f"tst-blz-{sfx.lower()}",
            "barcode": f"890888{sfx}",
            "category": "Apparel",
            "brand": "Vantage",
            "cost_price": 1000,
            "selling_price": 1500,
        },
        headers=admin_headers,
    )
    assert dup_sku.status_code == 409

    # Duplicate Barcode
    dup_bc = client.post(
        "/api/products",
        json={
            "name": "Duplicate Barcode Item",
            "sku": f"TST-UNQ-{sfx}",
            "barcode": f"890999{sfx}",
            "category": "Apparel",
            "brand": "Vantage",
            "cost_price": 1000,
            "selling_price": 1500,
        },
        headers=admin_headers,
    )
    assert dup_bc.status_code == 409

    # Invalid selling price < cost price
    bad_price = client.patch(
        f"/api/products/{pid}",
        json={"cost_price": 6000.0, "selling_price": 5000.0},
        headers=admin_headers,
    )
    assert bad_price.status_code == 422


def test_branch_inventory_adjustment_movement_and_insufficient_stock(
    client: TestClient, inv_test_env: dict
):
    inv_headers = _headers(client, inv_test_env["accounts"]["inv_mgr"])
    admin_headers = _headers(client, inv_test_env["accounts"]["admin"])
    pid = inv_test_env["created_product_ids"][0]

    # Check Mumbai inventory & cost valuation (20 * 2500 = 50000)
    mum_inv = client.get(
        f"/api/inventory?branch_id=br-mum&search=TST-BLZ-{inv_test_env['suffix'].upper()}",
        headers=inv_headers,
    )
    assert mum_inv.status_code == 200
    row = mum_inv.json()["items"][0]
    assert row["available_quantity"] == 20
    assert row["stock_value"] == 50000.0

    # Consolidated stock across branches (20 + 15 = 35)
    cons_resp = client.get(
        f"/api/inventory/consolidated?search=TST-BLZ-{inv_test_env['suffix'].upper()}",
        headers=admin_headers,
    )
    assert cons_resp.status_code == 200
    assert cons_resp.json()["items"][0]["total_quantity"] == 35

    # Controlled positive adjustment (+10)
    adj_resp = client.post(
        "/api/inventory/adjust",
        json={
            "branch_id": "br-mum",
            "product_id": pid,
            "movement_type": "purchase_received",
            "quantity_change": 10,
            "reason": "Restock delivery verified",
            "reference_id": "GRN-1001",
        },
        headers=inv_headers,
    )
    assert adj_resp.status_code == 200, adj_resp.text
    assert adj_resp.json()["inventory"]["available_quantity"] == 30
    assert adj_resp.json()["movement"]["quantity_before"] == 20
    assert adj_resp.json()["movement"]["quantity_after"] == 30
    assert adj_resp.json()["movement"]["movement_type"] == "purchase_received"

    # Insufficient stock rejected (cannot deduct 35 when only 30 available)
    insuff_resp = client.post(
        "/api/inventory/adjust",
        json={
            "branch_id": "br-mum",
            "product_id": pid,
            "movement_type": "wastage_expiry",
            "quantity_change": -35,
            "reason": "Attempt invalid deduction",
        },
        headers=inv_headers,
    )
    assert insuff_resp.status_code == 400
    assert "Insufficient stock" in insuff_resp.json()["detail"]

    # Movement history contains opening_stock and purchase_received
    mv_resp = client.get(
        f"/api/inventory/movements?branch_id=br-mum&product_id={pid}",
        headers=inv_headers,
    )
    assert mv_resp.status_code == 200
    mv_types = [m["movement_type"] for m in mv_resp.json()["items"]]
    assert "purchase_received" in mv_types
    assert "opening_stock" in mv_types


def test_rbac_and_unauthorized_branch_access(client: TestClient, inv_test_env: dict):
    bm_headers = _headers(client, inv_test_env["accounts"]["mgr_mum"])
    cashier_headers = _headers(client, inv_test_env["accounts"]["cashier_mum"])
    sfx = inv_test_env["suffix"].upper()
    pid = inv_test_env["created_product_ids"][0]

    # Branch manager can view & adjust br-mum
    assert client.get("/api/inventory?branch_id=br-mum", headers=bm_headers).status_code == 200
    assert (
        client.post(
            "/api/inventory/adjust",
            json={
                "branch_id": "br-mum",
                "product_id": pid,
                "movement_type": "stock_adjustment",
                "quantity_change": -2,
                "reason": "Cycle count adjustment",
            },
            headers=bm_headers,
        ).status_code
        == 200
    )

    # Branch manager CANNOT access another branch, consolidated, or movements of another branch
    assert client.get("/api/inventory?branch_id=br-del", headers=bm_headers).status_code == 403
    assert client.get("/api/inventory/consolidated", headers=bm_headers).status_code == 403
    assert client.get("/api/inventory/movements?branch_id=br-del", headers=bm_headers).status_code == 403
    assert (
        client.post(
            "/api/inventory/adjust",
            json={
                "branch_id": "br-blr",
                "product_id": pid,
                "movement_type": "stock_adjustment",
                "quantity_change": 5,
                "reason": "Cross branch tamper",
            },
            headers=bm_headers,
        ).status_code
        == 403
    )

    # Cashier CAN lookup products & barcode (without cost_price), CANNOT adjust stock or manage products
    c_lookup = client.get(
        f"/api/products/lookup/barcode/890999{sfx}",
        headers=cashier_headers,
    )
    assert c_lookup.status_code == 200
    assert c_lookup.json()["cost_price"] is None
    assert c_lookup.json()["branch_stock"] == 28

    assert (
        client.post(
            "/api/products",
            json={
                "name": "Unauthorized Product",
                "sku": f"NO-{sfx}",
                "barcode": f"999{sfx}",
                "category": "Apparel",
                "brand": "X",
                "cost_price": 10,
                "selling_price": 20,
            },
            headers=cashier_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/inventory/adjust",
            json={
                "branch_id": "br-mum",
                "product_id": pid,
                "movement_type": "stock_adjustment",
                "quantity_change": 10,
                "reason": "Unauthorized cashier adjust",
            },
            headers=cashier_headers,
        ).status_code
        == 403
    )
    assert client.get("/api/inventory/movements", headers=cashier_headers).status_code == 403

    # POS sale deducts stock atomically and prevents selling more than available
    pos_fail = client.post(
        "/api/pos/bills",
        json={
            "branch_id": "br-mum",
            "customer_name": "Too Many",
            "payment_method": "Cash",
            "idempotency_key": f"pi-fail-{sfx}",
            "items": [
                {
                    "sku": f"TST-BLZ-{sfx}",
                    "product_name": f"Updated Linen Blazer {sfx}",
                    "quantity": 99,
                    "unit_price": 5499.0,
                }
            ],
        },
        headers=cashier_headers,
    )
    assert pos_fail.status_code == 400
    assert "Insufficient stock" in pos_fail.json()["detail"]

    pos_ok = client.post(
        "/api/pos/bills",
        json={
            "branch_id": "br-mum",
            "customer_name": "POS Buyer",
            "payment_method": "UPI",
            "idempotency_key": f"pi-ok-{sfx}",
            "items": [
                {
                    "sku": f"TST-BLZ-{sfx}",
                    "product_name": f"Updated Linen Blazer {sfx}",
                    "quantity": 3,
                    "unit_price": 5499.0,
                }
            ],
        },
        headers=cashier_headers,
    )
    assert pos_ok.status_code == 201
    # 28 - 3 = 25 remaining
    after_sale = client.get(
        f"/api/products/lookup/barcode/890999{sfx}",
        headers=cashier_headers,
    )
    assert after_sale.json()["branch_stock"] == 25


def test_concurrent_stock_updates_are_linearizable(client: TestClient, inv_test_env: dict):
    admin_headers = _headers(client, inv_test_env["accounts"]["admin"])
    sfx = inv_test_env["suffix"].upper()

    # Create a fresh product with exactly 10 units at br-hyd
    create_resp = client.post(
        "/api/products",
        json={
            "name": f"Concurrency Test Item {sfx}",
            "sku": f"CONC-{sfx}",
            "barcode": f"890777{sfx}",
            "category": "Electronics",
            "brand": "NexTech",
            "cost_price": 1000.0,
            "selling_price": 1800.0,
            "tax_percentage": 18.0,
            "status": "active",
            "initial_stock": {"br-hyd": 10},
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    pid = create_resp.json()["id"]
    inv_test_env["created_product_ids"].append(pid)

    # Fire 8 concurrent deductions of 2 units each (total requested = 16 > 10 available)
    # Exactly 5 must succeed (5 * 2 = 10), 3 must fail with 400 Insufficient stock,
    # and final stock must be 0 (never negative, no lost updates).
    def attempt_deduct(_idx: int) -> int:
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/inventory/adjust",
                json={
                    "branch_id": "br-hyd",
                    "product_id": pid,
                    "movement_type": "stock_adjustment",
                    "quantity_change": -2,
                    "reason": "Concurrent deduction stress test",
                },
                headers=admin_headers,
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(attempt_deduct, range(8)))

    assert statuses.count(200) == 5, f"Expected 5 successes, got {statuses}"
    assert statuses.count(400) == 3, f"Expected 3 rejections, got {statuses}"

    check = client.get(
        f"/api/products/lookup/barcode/890777{sfx}?branch_id=br-hyd",
        headers=admin_headers,
    )
    assert check.status_code == 200
    assert check.json()["branch_stock"] == 0
