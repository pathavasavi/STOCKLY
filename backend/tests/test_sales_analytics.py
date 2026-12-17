from datetime import datetime, timedelta, timezone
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
    PosBillItem,
    Product,
    StockMovement,
    User,
)
from app.services.inventory import apply_stock_movement
from app.models.entities import MovementType
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def sales_test_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"sls_admin_{suffix}",
            "email": f"sls_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "mgr_mum": {
            "username": f"sls_bm_mum_{suffix}",
            "email": f"sls_bm_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "cashier_mum": {
            "username": f"sls_cashier_{suffix}",
            "email": f"sls_cashier_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
    }

    created_user_ids: list[int] = []
    created_product_ids: list[int] = []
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

        # Two dedicated test products with known cost & selling prices
        p1 = Product(
            business_id=1,
            name=f"Analytics Jacket {suffix}",
            sku=f"ANA-JKT-{suffix.upper()}",
            barcode=f"8905551{suffix}",
            category=f"CatA-{suffix}",
            brand="Vantage",
            unit_of_measurement="pcs",
            cost_price=Decimal("1000.00"),
            selling_price=Decimal("2000.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        p2 = Product(
            business_id=1,
            name=f"Analytics Watch {suffix}",
            sku=f"ANA-WCH-{suffix.upper()}",
            barcode=f"8905552{suffix}",
            category=f"CatB-{suffix}",
            brand="PulseFit",
            unit_of_measurement="pcs",
            cost_price=Decimal("3000.00"),
            selling_price=Decimal("5000.00"),
            tax_percentage=Decimal("18.00"),
            status="active",
        )
        db.add_all([p1, p2])
        db.flush()
        created_product_ids.extend([p1.id, p2.id])

        for b_id in ("br-mum", "br-del"):
            for prod in (p1, p2):
                apply_stock_movement(
                    db,
                    branch_id=b_id,
                    product_id=prod.id,
                    quantity_change=50,
                    movement_type=MovementType.OPENING_STOCK,
                    user_id=accounts["admin"]["id"],
                    reason="Sales analytics test stock",
                )

        # Create historical bills in a clean isolated past date window (2024-03-10..2024-03-15)
        # Current window: 2024-03-10 .. 2024-03-15 (6 days)
        # Previous window: 2024-03-04 .. 2024-03-09 (6 days)
        base_cur = datetime(2024, 3, 12, 10, 0, 0, tzinfo=timezone.utc)
        base_prev = datetime(2024, 3, 6, 10, 0, 0, tzinfo=timezone.utc)

        # Bill 1 (Mumbai, current window): 2x p1 (4000) + 1x p2 (5000), discount 500 -> net 8500
        # COGS = 2*1000 + 1*3000 = 5000 -> Gross Profit = 3500
        b1 = PosBill(
            bill_number=f"ANA-MUM-1-{suffix}",
            branch_id="br-mum",
            cashier_user_id=accounts["cashier_mum"]["id"],
            cashier_name="Test Cashier",
            customer_name="Cust 1",
            payment_method="UPI",
            subtotal=9000.0,
            discount_amount=500.0,
            tax_amount=1200.0,
            total_amount=9700.0,
            status="Paid",
            created_at=base_cur,
        )
        b1.items.append(
            PosBillItem(
                product_id=p1.id,
                sku=p1.sku,
                product_name=p1.name,
                category=p1.category,
                quantity=2,
                unit_price=2000.0,
                cost_price_at_sale=1000.0,
                discount_amount=222.22,
                tax_amount=453.33,
                net_sales_amount=3777.78,
                line_total=4000.0,
            )
        )
        b1.items.append(
            PosBillItem(
                product_id=p2.id,
                sku=p2.sku,
                product_name=p2.name,
                category=p2.category,
                quantity=1,
                unit_price=5000.0,
                cost_price_at_sale=3000.0,
                discount_amount=277.78,
                tax_amount=850.0,
                net_sales_amount=4722.22,
                line_total=5000.0,
            )
        )

        # Bill 2 (Delhi, current window): 1x p1 (2000), 0 discount -> net 2000, COGS 1000, GP 1000
        b2 = PosBill(
            bill_number=f"ANA-DEL-2-{suffix}",
            branch_id="br-del",
            cashier_user_id=accounts["admin"]["id"],
            cashier_name="Admin",
            customer_name="Cust 2",
            payment_method="Card",
            subtotal=2000.0,
            discount_amount=0.0,
            tax_amount=240.0,
            total_amount=2240.0,
            status="Paid",
            created_at=base_cur + timedelta(days=1),
        )
        b2.items.append(
            PosBillItem(
                product_id=p1.id,
                sku=p1.sku,
                product_name=p1.name,
                category=p1.category,
                quantity=1,
                unit_price=2000.0,
                cost_price_at_sale=1000.0,
                discount_amount=0.0,
                tax_amount=240.0,
                net_sales_amount=2000.0,
                line_total=2000.0,
            )
        )

        # Bill 3 (Mumbai, current window, CANCELLED — must be excluded!)
        b3 = PosBill(
            bill_number=f"ANA-MUM-CANC-{suffix}",
            branch_id="br-mum",
            cashier_user_id=accounts["cashier_mum"]["id"],
            cashier_name="Test Cashier",
            customer_name="Voided Cust",
            payment_method="Cash",
            subtotal=10000.0,
            discount_amount=0.0,
            tax_amount=1800.0,
            total_amount=11800.0,
            status="Cancelled",
            created_at=base_cur,
        )
        b3.items.append(
            PosBillItem(
                product_id=p2.id,
                sku=p2.sku,
                product_name=p2.name,
                category=p2.category,
                quantity=2,
                unit_price=5000.0,
                cost_price_at_sale=3000.0,
                discount_amount=0.0,
                tax_amount=1800.0,
                net_sales_amount=10000.0,
                line_total=10000.0,
            )
        )

        # Bill 4 (Mumbai, previous window 2024-03-06, with cost_price_at_sale=None to test estimated profit!)
        b4 = PosBill(
            bill_number=f"ANA-MUM-PREV-{suffix}",
            branch_id="br-mum",
            cashier_user_id=accounts["cashier_mum"]["id"],
            cashier_name="Test Cashier",
            customer_name="Prev Cust",
            payment_method="UPI",
            subtotal=4000.0,
            discount_amount=0.0,
            tax_amount=480.0,
            total_amount=4480.0,
            status="Paid",
            created_at=base_prev,
        )
        b4.items.append(
            PosBillItem(
                product_id=p1.id,
                sku=p1.sku,
                product_name=p1.name,
                category=p1.category,
                quantity=2,
                unit_price=2000.0,
                cost_price_at_sale=None,
                discount_amount=0.0,
                tax_amount=480.0,
                net_sales_amount=4000.0,
                line_total=4000.0,
            )
        )

        db.add_all([b1, b2, b3, b4])
        db.flush()
        created_bill_ids.extend([b1.id, b2.id, b3.id, b4.id])
        db.commit()

    yield {
        "accounts": accounts,
        "suffix": suffix,
        "p1_id": p1.id,
        "p2_id": p2.id,
        "p1_sku": p1.sku,
        "p2_sku": p2.sku,
        "cat1": f"CatA-{suffix}",
        "cat2": f"CatB-{suffix}",
        "created_bill_ids": created_bill_ids,
    }

    with SessionLocal() as db:
        for uid in created_user_ids:
            for bill in db.scalars(select(PosBill).where(PosBill.cashier_user_id == uid)).all():
                db.delete(bill)
        for bid in created_bill_ids:
            b = db.get(PosBill, bid)
            if b is not None:
                db.delete(b)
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


def test_revenue_profit_margin_and_cancelled_bill_exclusion(
    client: TestClient, sales_test_env: dict
):
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])

    # Current window 2024-03-10..2024-03-15:
    # Bill 1 (net 8500, COGS 5000, GP 3500) + Bill 2 (net 2000, COGS 1000, GP 1000)
    # Bill 3 (Cancelled 10000) MUST BE EXCLUDED!
    # Totals: net_sales=10500, gross_profit=4500, margin=42.9%, orders=2, avg_bill=5250.0
    resp = client.get(
        "/api/analytics/summary?date_range=custom&start_date=2024-03-10&end_date=2024-03-15",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["current"]["net_sales"] == 10500.0
    assert data["current"]["gross_profit"] == 4500.0
    assert data["current"]["gross_margin_pct"] == 42.9
    assert data["current"]["total_orders"] == 2
    assert data["current"]["average_bill_value"] == 5250.0
    assert data["current"]["total_units_sold"] == 4
    assert data["profit_basis"] == "exact"

    # Previous window 2024-03-04..2024-03-09 has Bill 4 (net 4000, COGS 2000, GP 2000, orders 1)
    assert data["previous"]["net_sales"] == 4000.0
    assert data["previous"]["gross_profit"] == 2000.0
    assert data["deltas"]["net_sales_pct"] == 162.5
    assert data["deltas"]["gross_profit_pct"] == 125.0
    assert data["deltas"]["total_orders_pct"] == 100.0


def test_estimated_profit_flag_when_historical_cost_missing(
    client: TestClient, sales_test_env: dict
):
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])

    # Query the previous window (2024-03-04..2024-03-09) directly where Bill 4 has cost_price_at_sale=None
    resp = client.get(
        "/api/analytics/summary?date_range=custom&start_date=2024-03-04&end_date=2024-03-09",
        headers=admin_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["current"]["net_sales"] == 4000.0
    assert data["current"]["gross_profit"] == 2000.0
    assert data["profit_basis"] == "estimated"
    assert data["estimated_items_count"] == 1


def test_branch_comparison_and_access_restrictions(
    client: TestClient, sales_test_env: dict
):
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])
    bm_headers = _headers(client, sales_test_env["accounts"]["mgr_mum"])

    # Admin sees all branches; Mumbai has 8500 net_sales, best-selling product is p2 (4722.22 > 3777.78)
    br_resp = client.get(
        "/api/analytics/branches?date_range=custom&start_date=2024-03-10&end_date=2024-03-15",
        headers=admin_headers,
    )
    assert br_resp.status_code == 200
    by_id = {b["branch_id"]: b for b in br_resp.json()["items"]}
    assert by_id["br-mum"]["net_sales"] == 8500.0
    assert by_id["br-mum"]["gross_profit"] == 3500.0
    assert by_id["br-mum"]["orders_count"] == 1
    assert by_id["br-mum"]["best_selling_sku"] == sales_test_env["p2_sku"]
    assert by_id["br-del"]["net_sales"] == 2000.0
    assert by_id["br-del"]["best_selling_sku"] == sales_test_env["p1_sku"]

    # Branch manager sees ONLY br-mum and gets 403 for br-del or 'all'
    bm_ok = client.get(
        "/api/analytics/branches?branch_id=br-mum&date_range=custom&start_date=2024-03-10&end_date=2024-03-15",
        headers=bm_headers,
    )
    assert bm_ok.status_code == 200
    assert len(bm_ok.json()["items"]) == 1
    assert bm_ok.json()["items"][0]["branch_id"] == "br-mum"

    assert (
        client.get("/api/analytics/branches?branch_id=br-del", headers=bm_headers).status_code
        == 403
    )
    assert (
        client.get("/api/analytics/branches?branch_id=all", headers=bm_headers).status_code
        == 403
    )
    assert (
        client.get("/api/analytics/summary?branch_id=br-del", headers=bm_headers).status_code
        == 403
    )


def test_product_category_aggregation_and_trend_intervals(
    client: TestClient, sales_test_env: dict
):
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])

    prod_resp = client.get(
        "/api/analytics/products?date_range=custom&start_date=2024-03-10&end_date=2024-03-15",
        headers=admin_headers,
    )
    assert prod_resp.status_code == 200
    prods = {p["sku"]: p for p in prod_resp.json()["items"]}
    assert prods[sales_test_env["p1_sku"]]["units_sold"] == 3
    assert prods[sales_test_env["p1_sku"]]["net_sales"] == 5777.78
    assert prods[sales_test_env["p2_sku"]]["units_sold"] == 1
    assert prods[sales_test_env["p2_sku"]]["net_sales"] == 4722.22

    cat_resp = client.get(
        "/api/analytics/categories?date_range=custom&start_date=2024-03-10&end_date=2024-03-15",
        headers=admin_headers,
    )
    assert cat_resp.status_code == 200
    cats = {c["category"]: c for c in cat_resp.json()["items"]}
    assert cats[sales_test_env["cat1"]]["net_sales"] == 5777.78
    assert cats[sales_test_env["cat2"]]["net_sales"] == 4722.22

    # Trend daily, weekly, monthly
    for interval in ("day", "week", "month"):
        tr = client.get(
            f"/api/analytics/trend?date_range=custom&start_date=2024-03-10&end_date=2024-03-15&interval={interval}",
            headers=admin_headers,
        )
        assert tr.status_code == 200
        assert sum(pt["net_sales"] for pt in tr.json()["items"]) == pytest.approx(10500.0, abs=0.05)


def test_empty_sales_period_and_zero_previous_comparison(
    client: TestClient, sales_test_env: dict
):
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])

    # Completely empty window in 2020
    empty_resp = client.get(
        "/api/analytics/summary?date_range=custom&start_date=2020-01-01&end_date=2020-01-10",
        headers=admin_headers,
    )
    assert empty_resp.status_code == 200
    empty_data = empty_resp.json()
    assert empty_data["current"]["net_sales"] == 0.0
    assert empty_data["current"]["total_orders"] == 0
    assert empty_data["current"]["gross_margin_pct"] == 0.0
    assert empty_data["deltas"]["net_sales_pct"] == 0.0
    assert empty_data["profit_basis"] == "no_sales"

    # Zero previous sales vs positive current sales (2024-03-06 has 4000, prev window 2024-03-05 has 0)
    zero_prev_resp = client.get(
        "/api/analytics/summary?date_range=custom&start_date=2024-03-06&end_date=2024-03-06",
        headers=admin_headers,
    )
    assert zero_prev_resp.status_code == 200
    zp = zero_prev_resp.json()
    assert zp["current"]["net_sales"] == 4000.0
    assert zp["previous"]["net_sales"] == 0.0
    assert zp["deltas"]["net_sales_pct"] is None

    # Invalid date range rejected cleanly
    bad_dates = client.get(
        "/api/analytics/summary?date_range=custom&start_date=2024-03-15&end_date=2024-03-10",
        headers=admin_headers,
    )
    assert bad_dates.status_code == 422


def test_cancel_pos_bill_excludes_from_analytics_and_restores_stock(
    client: TestClient, sales_test_env: dict
):
    cashier_headers = _headers(client, sales_test_env["accounts"]["cashier_mum"])
    bm_headers = _headers(client, sales_test_env["accounts"]["mgr_mum"])
    sku = sales_test_env["p1_sku"]

    # Create a live bill today for 2 units of p1 at Mumbai
    bill_resp = client.post(
        "/api/pos/bills",
        json={
            "branch_id": "br-mum",
            "customer_name": "Cancel Test",
            "payment_method": "UPI",
            "idempotency_key": f"sa-cancel-{secrets.token_hex(6)}",
            "items": [
                {
                    "sku": sku,
                    "product_name": "Analytics Jacket",
                    "quantity": 2,
                    "unit_price": 2000.0,
                }
            ],
        },
        headers=cashier_headers,
    )
    assert bill_resp.status_code == 201, bill_resp.text
    bill_id = bill_resp.json()["id"]
    bill_num = bill_resp.json()["bill_number"]
    # Cashiers must not receive product cost_price in POS responses
    assert bill_resp.json()["items"][0]["cost_price_at_sale"] is None
    # Branch manager must NOT see cost_price_at_sale or gross_profit
    mgr_bill_check = client.get(
        f"/api/analytics/bills?branch_id=br-mum&search={bill_num}",
        headers=bm_headers,
    )
    assert mgr_bill_check.status_code == 200
    assert mgr_bill_check.json()["items"][0]["gross_profit"] is None
    assert mgr_bill_check.json()["items"][0]["items"][0]["cost_price_at_sale"] is None
    # Owner/Admin CAN inspect the captured historical cost in analytics
    admin_headers = _headers(client, sales_test_env["accounts"]["admin"])
    adm_bill_check = client.get(
        f"/api/analytics/bills?branch_id=br-mum&search={bill_num}",
        headers=admin_headers,
    )
    assert adm_bill_check.status_code == 200
    assert adm_bill_check.json()["items"][0]["items"][0]["cost_price_at_sale"] == 1000.0

    # Cancel the bill as Branch Manager
    cancel_resp = client.post(f"/api/pos/bills/{bill_id}/cancel", headers=bm_headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "Cancelled"

    # Verify bill is excluded from completed bills endpoint
    bills_list = client.get(
        f"/api/analytics/bills?branch_id=br-mum&search={bill_num}",
        headers=bm_headers,
    )
    assert bills_list.status_code == 200
    assert bills_list.json()["total"] == 0
