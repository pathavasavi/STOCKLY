from datetime import datetime, timezone
from decimal import Decimal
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
    PurchaseOrder,
    StockMovement,
    Supplier,
    User,
)
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def e2e_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"e2e_admin_{suffix}",
            "email": f"e2e_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "inv_mgr": {
            "username": f"e2e_inv_{suffix}",
            "email": f"e2e_inv_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "bm_mum": {
            "username": f"e2e_bm_mum_{suffix}",
            "email": f"e2e_bm_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "bm_del": {
            "username": f"e2e_bm_del_{suffix}",
            "email": f"e2e_bm_del_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-del",
        },
        "cashier_mum": {
            "username": f"e2e_cash_{suffix}",
            "email": f"e2e_cash_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
    }

    created_user_ids: list[int] = []
    created_product_ids: list[int] = []
    created_supplier_ids: list[int] = []
    created_po_ids: list[str] = []
    created_bill_ids: list[int] = []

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

        sup = Supplier(
            business_id=1,
            code=f"E2ESUP-{suffix.upper()}",
            name=f"E2E Festive Vendor {suffix}",
            contact_person="QA Lead",
            phone="+91 22 4000 1234",
            email=f"e2e_{suffix}@vendor.in",
            address="Mumbai",
            default_lead_time_days=3,
            status="active",
        )
        db.add(sup)
        db.flush()
        created_supplier_ids.append(sup.id)
        db.commit()

    yield {
        "accounts": accounts,
        "suffix": suffix,
        "supplier_id": sup.id,
        "created_product_ids": created_product_ids,
        "created_po_ids": created_po_ids,
        "created_bill_ids": created_bill_ids,
    }

    with SessionLocal() as db:
        for po_id in created_po_ids:
            po = db.get(PurchaseOrder, po_id)
            if po is not None:
                db.delete(po)
        for bid in created_bill_ids:
            b = db.get(PosBill, bid)
            if b is not None:
                db.delete(b)
        for uid in created_user_ids:
            for b in db.scalars(select(PosBill).where(PosBill.cashier_user_id == uid)).all():
                db.delete(b)
        db.flush()
        for sid in created_supplier_ids:
            s = db.get(Supplier, sid)
            if s is not None:
                db.delete(s)
        for pid in created_product_ids:
            for mv in db.scalars(select(StockMovement).where(StockMovement.product_id == pid)).all():
                db.delete(mv)
            for inv in db.scalars(select(BranchInventory).where(BranchInventory.product_id == pid)).all():
                db.delete(inv)
            p = db.get(Product, pid)
            if p is not None:
                db.delete(p)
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


def test_complete_12_step_end_to_end_business_workflow(
    client: TestClient, e2e_env: dict
):
    admin_headers = _headers(client, e2e_env["accounts"]["admin"])
    inv_headers = _headers(client, e2e_env["accounts"]["inv_mgr"])
    bm_mum_headers = _headers(client, e2e_env["accounts"]["bm_mum"])
    cashier_headers = _headers(client, e2e_env["accounts"]["cashier_mum"])

    suffix = e2e_env["suffix"].upper()
    sku = f"E2E-CHOC-{suffix}"
    barcode = f"890999{suffix}"

    # 1. Create a product with barcode, SKU, cost price (400) and selling price (750) in category Chocolates (mapped to Christmas)
    create_prod = client.post(
        "/api/products",
        headers=inv_headers,
        json={
            "name": f"E2E Holiday Truffles {suffix}",
            "sku": sku,
            "barcode": barcode,
            "category": "Chocolates",
            "brand": "Vantage E2E",
            "unit_of_measurement": "box",
            "cost_price": 400.0,
            "selling_price": 750.0,
            "tax_percentage": 12.0,
            "status": "active",
        },
    )
    assert create_prod.status_code == 201, create_prod.text
    prod_id = create_prod.json()["id"]
    e2e_env["created_product_ids"].append(prod_id)

    # Link preferred supplier at ₹390 unit cost
    sup_upd = client.patch(
        f"/api/suppliers/{e2e_env['supplier_id']}",
        headers=inv_headers,
        json={
            "products": [
                {
                    "product_id": prod_id,
                    "unit_cost": 390.0,
                    "lead_time_days": 3,
                    "is_preferred": True,
                }
            ]
        },
    )
    assert sup_upd.status_code == 200, sup_upd.text

    # 2. Add opening stock of 100 units at br-mum (reorder_level 130 so festival alert triggers recommendation)
    open_adj = client.post(
        "/api/inventory/adjust",
        headers=inv_headers,
        json={
            "branch_id": "br-mum",
            "product_id": prod_id,
            "quantity_change": 100,
            "movement_type": "opening_stock",
            "reason": "E2E initial 100 units",
            "minimum_stock_level": 20,
            "reorder_level": 130,
        },
    )
    assert open_adj.status_code == 200, open_adj.text
    assert open_adj.json()["inventory"]["available_quantity"] == 100

    # 3. Lookup by barcode and create a POS bill selling 5 units as Cashier
    scan_resp = client.get(
        f"/api/products/lookup/barcode/{barcode}?branch_id=br-mum",
        headers=cashier_headers,
    )
    assert scan_resp.status_code == 200, scan_resp.text
    scanned = scan_resp.json()
    assert scanned["sku"] == sku
    assert scanned["selling_price"] == 750.0
    assert scanned["cost_price"] is None  # Edge case: Cashier cannot see cost price

    bill_resp = client.post(
        "/api/pos/bills",
        headers=cashier_headers,
        json={
            "branch_id": "br-mum",
            "customer_name": "E2E Walk-in",
            "payment_method": "UPI",
            "idempotency_key": f"e2e-b1-{secrets.token_hex(6)}",
            "items": [
                {
                    "sku": scanned["sku"],
                    "product_name": scanned["name"],
                    "quantity": 5,
                    "unit_price": scanned["selling_price"],
                }
            ],
        },
    )
    assert bill_resp.status_code == 201, bill_resp.text
    bill_data = bill_resp.json()
    bill_num = bill_data["bill_number"]
    e2e_env["created_bill_ids"].append(bill_data["id"])
    assert bill_data["items"][0]["cost_price_at_sale"] is None  # Cashier must NOT see cost

    # 4. Verify inventory decreases to 95 units
    inv_check = client.get(
        f"/api/inventory?branch_id=br-mum&search={sku}",
        headers=inv_headers,
    )
    assert inv_check.status_code == 200
    assert inv_check.json()["items"][0]["available_quantity"] == 95

    # 5. Verify completed bill appears in Sales Analytics
    an_bills = client.get(
        f"/api/analytics/bills?branch_id=br-mum&date_range=7d&search={bill_num}",
        headers=bm_mum_headers,
    )
    assert an_bills.status_code == 200
    assert an_bills.json()["total"] == 1
    assert an_bills.json()["items"][0]["bill_number"] == bill_num

    # 6. Verify sales revenue (for branch manager, profit is redacted) and profit calculations (for Owner)
    bm_sum = client.get(
        f"/api/analytics/summary?branch_id=br-mum&date_range=7d&product_id={prod_id}",
        headers=bm_mum_headers,
    )
    assert bm_sum.status_code == 200, bm_sum.text
    assert bm_sum.json()["current"]["net_sales"] == 3750.0
    assert bm_sum.json()["current"]["gross_profit"] is None
    assert bm_sum.json()["current"]["gross_margin_pct"] is None
    assert bm_sum.json()["inventory"]["inventory_value"] is None

    an_sum = client.get(
        f"/api/analytics/summary?branch_id=br-mum&date_range=7d&product_id={prod_id}",
        headers=admin_headers,
    )
    assert an_sum.status_code == 200, an_sum.text
    cur = an_sum.json()["current"]
    assert cur["total_orders"] == 1
    assert cur["total_units_sold"] == 5
    assert cur["net_sales"] == 3750.0
    assert cur["gross_profit"] == 1750.0
    assert an_sum.json()["profit_basis"] == "exact"

    # 7. Verify product appears in Demand Forecasting (with insufficient history -> Low confidence)
    fc_resp = client.get(
        f"/api/forecasting/products?branch_id=br-mum&search={sku}",
        headers=bm_mum_headers,
    )
    assert fc_resp.status_code == 200, fc_resp.text
    assert fc_resp.json()["total"] == 1
    fc_item = fc_resp.json()["items"][0]
    assert fc_item["sku"] == sku
    assert fc_item["is_insufficient_history"] is True
    assert fc_item["confidence_level"] == "Low (Insufficient History)"

    # 8. Verify Festival Alerts and stock recommendations work ahead of Christmas
    fest_resp = client.get(
        "/api/festivals/alerts?branch_id=br-mum&horizon_days=45&category=Chocolates&as_of_date=2026-11-30",
        headers=bm_mum_headers,
    )
    assert fest_resp.status_code == 200, fest_resp.text
    fest_matches = [a for a in fest_resp.json()["items"] if a["sku"] == sku]
    assert len(fest_matches) >= 1
    fest_alert = fest_matches[0]
    assert fest_alert["current_stock"] == 95
    assert fest_alert["suggested_order_qty"] > 0

    # 9. Create a Draft PO from the recommendation (20 units) — stock must still be 95
    po_resp = client.post(
        "/api/purchase-orders",
        headers=bm_mum_headers,
        json={
            "supplier_id": fest_alert["preferred_supplier_id"],
            "branch_id": "br-mum",
            "source": "Festival Buffer",
            "submit_for_approval": False,
            "items": [
                {
                    "product_id": prod_id,
                    "sku": sku,
                    "product_name": create_prod.json()["name"],
                    "ordered_quantity": 20,
                    "unit_cost": 390.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ],
        },
    )
    assert po_resp.status_code == 201, po_resp.text
    po_id = po_resp.json()["id"]
    po_item_id = po_resp.json()["items"][0]["id"]
    e2e_env["created_po_ids"].append(po_id)
    assert po_resp.json()["status"] == "Draft"

    inv_after_draft = client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers).json()
    assert inv_after_draft["items"][0]["available_quantity"] == 95

    # 10. Submit and Approve the PO — stock must still be 95 before receiving
    assert client.post(f"/api/purchase-orders/{po_id}/submit", headers=bm_mum_headers).status_code == 200
    app_resp = client.post(f"/api/purchase-orders/{po_id}/approve", headers=admin_headers)
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "Approved"

    inv_after_approve = client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers).json()
    assert inv_after_approve["items"][0]["available_quantity"] == 95

    # 11. Receive 20 units
    rec_resp = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        headers=inv_headers,
        json={
            "delivery_reference": f"GRN-E2E-{suffix}",
            "notes": "E2E final workflow receipt",
            "items": [{"po_item_id": po_item_id, "quantity_received": 20}],
        },
    )
    assert rec_resp.status_code == 200, rec_resp.text
    assert rec_resp.json()["status"] == "Received"

    # 12. Verify inventory increases to 115 units
    inv_final = client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers).json()
    assert inv_final["items"][0]["available_quantity"] == 115

    # Store references for edge-case test below
    e2e_env["prod_id"] = prod_id
    e2e_env["sku"] = sku
    e2e_env["barcode"] = barcode
    e2e_env["po_id"] = po_id
    e2e_env["po_item_id"] = po_item_id
    e2e_env["delivery_ref"] = f"GRN-E2E-{suffix}"


def test_all_critical_edge_cases(client: TestClient, e2e_env: dict):
    admin_headers = _headers(client, e2e_env["accounts"]["admin"])
    inv_headers = _headers(client, e2e_env["accounts"]["inv_mgr"])
    bm_mum_headers = _headers(client, e2e_env["accounts"]["bm_mum"])
    bm_del_headers = _headers(client, e2e_env["accounts"]["bm_del"])
    cashier_headers = _headers(client, e2e_env["accounts"]["cashier_mum"])

    prod_id = e2e_env["prod_id"]
    sku = e2e_env["sku"]
    barcode = e2e_env["barcode"]

    # Edge Case A: Duplicate receipt submission must NOT increase stock twice
    dup_rec = client.post(
        f"/api/purchase-orders/{e2e_env['po_id']}/receive",
        headers=inv_headers,
        json={
            "delivery_reference": e2e_env["delivery_ref"],
            "items": [{"po_item_id": e2e_env["po_item_id"], "quantity_received": 20}],
        },
    )
    assert dup_rec.status_code in (400, 409)
    assert (
        client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers)
        .json()["items"][0]["available_quantity"]
        == 115
    )

    # Edge Case B: Inventory must never become negative (reject selling 500 units or negative adjustment)
    neg_sale = client.post(
        "/api/pos/bills",
        headers=cashier_headers,
        json={
            "branch_id": "br-mum",
            "payment_method": "Cash",
            "idempotency_key": f"e2e-neg-{secrets.token_hex(6)}",
            "items": [{"sku": sku, "product_name": "E2E", "quantity": 500, "unit_price": 750.0}],
        },
    )
    assert neg_sale.status_code == 400

    neg_adj = client.post(
        "/api/inventory/adjust",
        headers=inv_headers,
        json={
            "branch_id": "br-mum",
            "product_id": prod_id,
            "quantity_change": -500,
            "movement_type": "stock_adjustment",
            "reason": "Negative test",
        },
    )
    assert neg_adj.status_code == 400

    # Edge Case C: Cancelled bill restores stock & does NOT count in completed sales analytics
    bill2 = client.post(
        "/api/pos/bills",
        headers=cashier_headers,
        json={
            "branch_id": "br-mum",
            "customer_name": "Will Cancel",
            "payment_method": "Card",
            "idempotency_key": f"e2e-b2-{secrets.token_hex(6)}",
            "items": [{"sku": sku, "product_name": "E2E", "quantity": 4, "unit_price": 750.0}],
        },
    )
    assert bill2.status_code == 201
    bill2_id = bill2.json()["id"]
    e2e_env["created_bill_ids"].append(bill2_id)
    assert (
        client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers)
        .json()["items"][0]["available_quantity"]
        == 111
    )

    cancel_resp = client.post(f"/api/pos/bills/{bill2_id}/cancel", headers=bm_mum_headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "Cancelled"
    assert (
        client.get(f"/api/inventory?branch_id=br-mum&search={sku}", headers=inv_headers)
        .json()["items"][0]["available_quantity"]
        == 115
    )

    # Also test voided bill excluded from analytics
    with SessionLocal() as db:
        void_bill = PosBill(
            bill_number=f"VOID-E2E-{e2e_env['suffix']}",
            branch_id="br-mum",
            cashier_user_id=e2e_env["accounts"]["cashier_mum"]["id"],
            cashier_name="Cashier",
            customer_name="Void Test",
            payment_method="Cash",
            subtotal=7500.0,
            discount_amount=0.0,
            tax_amount=0.0,
            total_amount=7500.0,
            status="Voided",
            created_at=datetime.now(timezone.utc),
        )
        from app.models.entities import PosBillItem

        void_bill.items.append(
            PosBillItem(
                product_id=prod_id,
                sku=sku,
                product_name="Void Item",
                category="Chocolates",
                quantity=10,
                unit_price=750.0,
                cost_price_at_sale=400.0,
                discount_amount=0.0,
                tax_amount=0.0,
                net_sales_amount=7500.0,
                line_total=7500.0,
            )
        )
        db.add(void_bill)
        db.flush()
        e2e_env["created_bill_ids"].append(void_bill.id)
        db.commit()

    an_after_cancel = client.get(
        f"/api/analytics/summary?branch_id=br-mum&date_range=7d&product_id={prod_id}",
        headers=bm_mum_headers,
    ).json()
    assert an_after_cancel["current"]["total_orders"] == 1
    assert an_after_cancel["current"]["net_sales"] == 3750.0

    # Edge Case D: Cashiers must NOT view cost prices on ANY accessible endpoint & blocked on restricted endpoints
    c_prods = client.get(f"/api/products?search={sku}", headers=cashier_headers).json()
    assert all(p["cost_price"] is None for p in c_prods["items"])
    assert (
        client.get(f"/api/products/lookup/barcode/{barcode}", headers=cashier_headers).json()[
            "cost_price"
        ]
        is None
    )
    c_bills = client.get("/api/pos/bills?branch_id=br-mum", headers=cashier_headers).json()
    for b in c_bills:
        for it in b["items"]:
            assert it["cost_price_at_sale"] is None
    assert client.get("/api/inventory", headers=cashier_headers).status_code == 403
    assert client.get("/api/analytics/summary", headers=cashier_headers).status_code == 403

    # Edge Case E: Analytics must NOT double-count multi-item bills
    prod2 = client.post(
        "/api/products",
        headers=inv_headers,
        json={
            "name": f"E2E Multi Item Pair {e2e_env['suffix']}",
            "sku": f"E2E-MUL-{e2e_env['suffix'].upper()}",
            "barcode": f"890998{e2e_env['suffix']}",
            "category": f"MultiCat-{e2e_env['suffix']}",
            "brand": "Vantage E2E",
            "unit_of_measurement": "pcs",
            "cost_price": 100.0,
            "selling_price": 250.0,
            "tax_percentage": 12.0,
            "status": "active",
        },
    ).json()
    e2e_env["created_product_ids"].append(prod2["id"])
    client.post(
        "/api/inventory/adjust",
        headers=inv_headers,
        json={
            "branch_id": "br-mum",
            "product_id": prod2["id"],
            "quantity_change": 20,
            "movement_type": "opening_stock",
            "reason": "Multi-item test",
        },
    )
    multi_bill = client.post(
        "/api/pos/bills",
        headers=cashier_headers,
        json={
            "branch_id": "br-mum",
            "payment_method": "UPI",
            "idempotency_key": f"e2e-multi-{secrets.token_hex(6)}",
            "items": [
                {"sku": sku, "product_name": "E2E", "quantity": 1, "unit_price": 750.0},
                {"sku": prod2["sku"], "product_name": prod2["name"], "quantity": 2, "unit_price": 250.0},
            ],
        },
    )
    assert multi_bill.status_code == 201
    e2e_env["created_bill_ids"].append(multi_bill.json()["id"])

    # Bill count for this SKU should be 2 (initial 5-unit bill + this 1-unit multi-item bill),
    # and filtered by product_id=prod2["id"] should be total_orders==1, net_sales==500.0 (not doubled!)
    sum_p2 = client.get(
        f"/api/analytics/summary?branch_id=br-mum&date_range=7d&product_id={prod2['id']}",
        headers=admin_headers,
    ).json()
    assert sum_p2["current"]["total_orders"] == 1
    assert sum_p2["current"]["net_sales"] == 500.0
    assert sum_p2["current"]["gross_profit"] == 300.0

    # Edge Case F: Branch-specific isolation (Mumbai manager vs Delhi manager)
    for url in (
        f"/api/inventory?branch_id=br-mum&search={sku}",
        f"/api/analytics/bills?branch_id=br-mum&search={sku}",
        "/api/purchase-orders?branch_id=br-mum",
        "/api/forecasting/products?branch_id=br-mum",
        "/api/festivals/alerts?branch_id=br-mum",
    ):
        assert client.get(url, headers=bm_del_headers).status_code == 403

    del_inv = client.get(f"/api/inventory?branch_id=br-del&search={sku}", headers=bm_del_headers).json()
    assert del_inv["total"] == 0
    del_an = client.get(
        f"/api/analytics/summary?branch_id=br-del&date_range=7d&product_id={prod_id}",
        headers=bm_del_headers,
    ).json()
    assert del_an["current"]["total_orders"] == 0
    assert del_an["current"]["net_sales"] == 0.0
