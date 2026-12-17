from datetime import date, datetime, timedelta, timezone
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
    Festival,
    MovementType,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    StockMovement,
    Supplier,
    SupplierProduct,
    User,
)
from app.services.inventory import apply_stock_movement
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def fc_test_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"fc_admin_{suffix}",
            "email": f"fc_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "inv_mgr": {
            "username": f"fc_inv_{suffix}",
            "email": f"fc_inv_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "bm_mum": {
            "username": f"fc_bm_mum_{suffix}",
            "email": f"fc_bm_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "cashier_mum": {
            "username": f"fc_cash_{suffix}",
            "email": f"fc_cash_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
    }

    created_user_ids: list[int] = []
    created_product_ids: list[int] = []
    created_bill_ids: list[int] = []
    created_supplier_ids: list[int] = []
    created_po_ids: list[str] = []
    created_festival_ids: list[int] = []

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

        # Product 1: Rich historical series (30d daily sales in Mumbai)
        rich_cat = f"ChocTest-{suffix}"
        p_rich = Product(
            business_id=1,
            name=f"Forecast Rich Chocolate {suffix}",
            sku=f"FCR-CHC-{suffix.upper()}",
            barcode=f"8908881{suffix}",
            category=rich_cat,
            brand="Vantage Test",
            unit_of_measurement="box",
            cost_price=Decimal("400.00"),
            selling_price=Decimal("750.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        # Product 2: Insufficient history SKU (only 2 units sold)
        p_sparse = Product(
            business_id=1,
            name=f"Forecast Sparse Mithai {suffix}",
            sku=f"FCR-SPR-{suffix.upper()}",
            barcode=f"8908882{suffix}",
            category=rich_cat,
            brand="Vantage Test",
            unit_of_measurement="box",
            cost_price=Decimal("300.00"),
            selling_price=Decimal("550.00"),
            tax_percentage=Decimal("5.00"),
            status="active",
        )
        # Product 3: Heavily overstocked SKU (should never suggest negative qty)
        p_over = Product(
            business_id=1,
            name=f"Forecast Overstocked Item {suffix}",
            sku=f"FCR-OVR-{suffix.upper()}",
            barcode=f"8908883{suffix}",
            category=rich_cat,
            brand="Vantage Test",
            unit_of_measurement="box",
            cost_price=Decimal("200.00"),
            selling_price=Decimal("400.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        db.add_all([p_rich, p_sparse, p_over])
        db.flush()
        created_product_ids.extend([p_rich.id, p_sparse.id, p_over.id])

        # Inventories at Mumbai
        apply_stock_movement(
            db,
            branch_id="br-mum",
            product_id=p_rich.id,
            quantity_change=10,
            movement_type=MovementType.OPENING_STOCK,
            user_id=accounts["admin"]["id"],
            reason="FC test opening",
            minimum_stock_level=10,
            reorder_level=20,
        )
        apply_stock_movement(
            db,
            branch_id="br-mum",
            product_id=p_sparse.id,
            quantity_change=6,
            movement_type=MovementType.OPENING_STOCK,
            user_id=accounts["admin"]["id"],
            reason="FC sparse opening",
            minimum_stock_level=8,
            reorder_level=15,
        )
        apply_stock_movement(
            db,
            branch_id="br-mum",
            product_id=p_over.id,
            quantity_change=500,
            movement_type=MovementType.OPENING_STOCK,
            user_id=accounts["admin"]["id"],
            reason="FC overstocked opening",
            minimum_stock_level=5,
            reorder_level=15,
        )

        sup = Supplier(
            business_id=1,
            code=f"FCSUP-{suffix.upper()}",
            name=f"Forecast Supplier {suffix}",
            contact_person="Test Rep",
            phone="9988776655",
            email=f"sup_{suffix}@example.com",
            address="Mumbai",
            default_lead_time_days=4,
            status="active",
        )
        db.add(sup)
        db.flush()
        created_supplier_ids.append(sup.id)
        db.add(
            SupplierProduct(
                supplier_id=sup.id,
                product_id=p_rich.id,
                unit_cost=Decimal("390.00"),
                lead_time_days=4,
                is_preferred=True,
            )
        )

        # Anchor test POS bills around fixed ref date 2026-11-30
        ref_d = date(2026, 11, 30)
        for day_ago in range(0, 35):
            d = ref_d - timedelta(days=day_ago)
            qty = 4 if d.weekday() >= 5 else 2
            bill = PosBill(
                bill_number=f"FCBILL-{suffix}-{day_ago:02d}",
                branch_id="br-mum",
                cashier_user_id=accounts["cashier_mum"]["id"],
                cashier_name="Cashier",
                customer_name="Walk-in",
                payment_method="UPI",
                subtotal=float(p_rich.selling_price) * qty,
                discount_amount=0.0,
                tax_amount=0.0,
                total_amount=float(p_rich.selling_price) * qty,
                status="Paid",
                created_at=datetime(d.year, d.month, d.day, 12, 0, tzinfo=timezone.utc),
            )
            bill.items.append(
                PosBillItem(
                    product_id=p_rich.id,
                    sku=p_rich.sku,
                    product_name=p_rich.name,
                    category=p_rich.category,
                    quantity=qty,
                    unit_price=float(p_rich.selling_price),
                    cost_price_at_sale=float(p_rich.cost_price),
                    discount_amount=0.0,
                    tax_amount=0.0,
                    net_sales_amount=float(p_rich.selling_price) * qty,
                    line_total=float(p_rich.selling_price) * qty,
                )
            )
            db.add(bill)
            db.flush()
            created_bill_ids.append(bill.id)

        # Cancelled bill with large qty (MUST NOT distort forecast)
        c_bill = PosBill(
            bill_number=f"FCCANCEL-{suffix}",
            branch_id="br-mum",
            cashier_user_id=accounts["cashier_mum"]["id"],
            cashier_name="Cashier",
            customer_name="Voided",
            payment_method="Cash",
            subtotal=150000.0,
            discount_amount=0.0,
            tax_amount=0.0,
            total_amount=150000.0,
            status="Cancelled",
            created_at=datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc),
        )
        c_bill.items.append(
            PosBillItem(
                product_id=p_rich.id,
                sku=p_rich.sku,
                product_name=p_rich.name,
                category=p_rich.category,
                quantity=200,
                unit_price=750.0,
                cost_price_at_sale=400.0,
                discount_amount=0.0,
                tax_amount=0.0,
                net_sales_amount=150000.0,
                line_total=150000.0,
            )
        )
        db.add(c_bill)
        db.flush()
        created_bill_ids.append(c_bill.id)

        # Sparse SKU: only 2 units sold 1 day ago -> insufficient history
        s_bill = PosBill(
            bill_number=f"FCSPARSE-{suffix}",
            branch_id="br-mum",
            cashier_user_id=accounts["cashier_mum"]["id"],
            cashier_name="Cashier",
            customer_name="Walk-in",
            payment_method="UPI",
            subtotal=1100.0,
            discount_amount=0.0,
            tax_amount=0.0,
            total_amount=1100.0,
            status="Paid",
            created_at=datetime(2026, 11, 29, 11, 0, tzinfo=timezone.utc),
        )
        s_bill.items.append(
            PosBillItem(
                product_id=p_sparse.id,
                sku=p_sparse.sku,
                product_name=p_sparse.name,
                category=p_sparse.category,
                quantity=2,
                unit_price=550.0,
                cost_price_at_sale=300.0,
                discount_amount=0.0,
                tax_amount=0.0,
                net_sales_amount=1100.0,
                line_total=1100.0,
            )
        )
        db.add(s_bill)
        db.flush()
        created_bill_ids.append(s_bill.id)

        db.commit()

    yield {
        "accounts": accounts,
        "suffix": suffix,
        "rich_cat": rich_cat,
        "p_rich": p_rich.id,
        "p_rich_sku": p_rich.sku,
        "p_sparse": p_sparse.id,
        "p_sparse_sku": p_sparse.sku,
        "p_over": p_over.id,
        "p_over_sku": p_over.sku,
        "supplier_id": sup.id,
        "created_po_ids": created_po_ids,
        "created_festival_ids": created_festival_ids,
    }

    with SessionLocal() as db:
        for po_id in created_po_ids:
            po = db.get(PurchaseOrder, po_id)
            if po is not None:
                db.delete(po)
        for fid in created_festival_ids:
            fest = db.get(Festival, fid)
            if fest is not None:
                db.delete(fest)
        for bid in created_bill_ids:
            b = db.get(PosBill, bid)
            if b is not None:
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
            pr = db.get(Product, pid)
            if pr is not None:
                db.delete(pr)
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


def test_indian_festival_calendar_and_year_dates(
    client: TestClient, fc_test_env: dict
):
    admin_headers = _headers(client, fc_test_env["accounts"]["admin"])
    bm_headers = _headers(client, fc_test_env["accounts"]["bm_mum"])
    cashier_headers = _headers(client, fc_test_env["accounts"]["cashier_mum"])

    # Cashier blocked
    assert client.get("/api/festivals", headers=cashier_headers).status_code == 403

    # Major Indian festivals seeded with distinct multi-year dates (e.g. Diwali shifts each year)
    resp = client.get("/api/festivals", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    by_code = {f["code"]: f for f in resp.json()["items"]}
    for required in (
        "DIWALI",
        "DUSSEHRA",
        "SANKRANTI_PONGAL",
        "HOLI",
        "EID_UL_FITR",
        "CHRISTMAS",
        "GANESH_CHATURTHI",
        "RAKSHA_BANDHAN",
        "ONAM",
    ):
        assert required in by_code

    diwali_dates = {o["year"]: o["festival_date"] for o in by_code["DIWALI"]["occurrences"]}
    assert diwali_dates[2025] != diwali_dates[2026] != diwali_dates[2027]

    # Create a custom test festival with category mapped to test category (and clean up via created_festival_ids)
    f_code = f"TESTFEST_{fc_test_env['suffix'].upper()}"
    create_resp = client.post(
        "/api/festivals",
        headers=admin_headers,
        json={
            "code": f_code,
            "name": "Winter Test Festival",
            "festival_category": "Seasonal",
            "region": "West",
            "alert_lead_days": 30,
            "default_uplift_pct": 50.0,
            "occurrences": [
                {"year": 2026, "festival_date": "2026-12-20"},
            ],
            "category_mappings": [
                {
                    "category_name": fc_test_env["rich_cat"],
                    "expected_uplift_pct": 50.0,
                    "priority": "High",
                }
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    fest_id = create_resp.json()["id"]
    fc_test_env["created_festival_ids"].append(fest_id)

    # Branch manager cannot modify festival calendar/mappings
    assert (
        client.put(
            f"/api/festivals/{fest_id}/occurrences/2027",
            headers=bm_headers,
            json={"year": 2027, "festival_date": "2027-12-18"},
        ).status_code
        == 403
    )

    # Admin updates 2027 lunar date cleanly
    occ_resp = client.put(
        f"/api/festivals/{fest_id}/occurrences/2027",
        headers=admin_headers,
        json={"year": 2027, "festival_date": "2027-12-18", "notes": "Updated date"},
    )
    assert occ_resp.status_code == 200
    yrs = {o["year"]: o["festival_date"] for o in occ_resp.json()["occurrences"]}
    assert yrs[2027] == "2027-12-18"


def test_demand_forecasting_insufficient_history_and_cancelled_exclusion(
    client: TestClient, fc_test_env: dict
):
    admin_headers = _headers(client, fc_test_env["accounts"]["admin"])

    resp = client.get(
        f"/api/forecasting/products?branch_id=br-mum&category={fc_test_env['rich_cat']}",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    by_sku = {r["sku"]: r for r in resp.json()["items"]}

    rich = by_sku[fc_test_env["p_rich_sku"]]
    sparse = by_sku[fc_test_env["p_sparse_sku"]]
    over = by_sku[fc_test_env["p_over_sku"]]

    # Rich SKU: historical data basis, cancelled 200-unit bill NOT inflating daily demand (~2-3/day baseline)
    assert rich["is_insufficient_history"] is False
    assert rich["data_basis"] in ("historical_data", "hybrid_historical_rule")
    assert rich["expected_daily_demand"] < 15.0
    assert rich["confidence_low_7d"] <= rich["expected_7d_demand"] <= rich["confidence_high_7d"]
    assert rich["confidence_low_30d"] <= rich["expected_30d_demand"] <= rich["confidence_high_30d"]

    # Sparse SKU separated honestly
    assert sparse["is_insufficient_history"] is True
    assert sparse["confidence_level"] == "Low (Insufficient History)"

    # Heavily overstocked SKU never recommends negative order quantity
    assert over["recommended_order_qty"] == 0


def test_festival_alerts_approved_po_deduction_and_draft_workflow(
    client: TestClient, fc_test_env: dict
):
    admin_headers = _headers(client, fc_test_env["accounts"]["admin"])
    bm_headers = _headers(client, fc_test_env["accounts"]["bm_mum"])
    cashier_headers = _headers(client, fc_test_env["accounts"]["cashier_mum"])

    # Cashier blocked & Branch manager blocked on another branch
    assert client.get("/api/festivals/alerts", headers=cashier_headers).status_code == 403
    assert client.get("/api/festivals/alerts?branch_id=br-del", headers=bm_headers).status_code == 403

    before_pos_count = len(client.get("/api/purchase-orders?branch_id=br-mum", headers=admin_headers).json())

    # Alerts for custom Winter Test Festival (2026-12-20) as of 2026-11-30 (20 days left)
    al_resp = client.get(
        f"/api/festivals/alerts?branch_id=br-mum&horizon_days=30&category={fc_test_env['rich_cat']}&as_of_date=2026-11-30",
        headers=bm_headers,
    )
    assert al_resp.status_code == 200, al_resp.text
    items = [it for it in al_resp.json()["items"] if it["sku"] == fc_test_env["p_rich_sku"]]
    assert len(items) == 1
    alert = items[0]
    assert alert["days_remaining"] == 20
    assert alert["uplift_source"] == "estimated_business_rule"
    assert alert["suggested_order_qty"] > 0
    # Branch manager sees quantities & reason, but purchase cost/budget is redacted
    assert alert["unit_cost"] is None
    assert alert["estimated_purchase_cost"] is None
    assert alert["cost_is_available"] is False
    assert al_resp.json()["total_estimated_cost"] is None

    # Owner sees exact estimated purchase cost for the same query
    owner_al = client.get(
        f"/api/festivals/alerts?branch_id=br-mum&horizon_days=30&category={fc_test_env['rich_cat']}&as_of_date=2026-11-30",
        headers=admin_headers,
    )
    assert owner_al.status_code == 200
    owner_alert = [it for it in owner_al.json()["items"] if it["sku"] == fc_test_env["p_rich_sku"]][0]
    assert owner_alert["estimated_purchase_cost"] == round(owner_alert["suggested_order_qty"] * 390.0, 2)
    initial_suggested = alert["suggested_order_qty"]

    # Must NOT auto-create POs
    after_pos_count = len(client.get("/api/purchase-orders?branch_id=br-mum", headers=admin_headers).json())
    assert after_pos_count == before_pos_count

    # Overstocked SKU has 0 suggested order qty (never negative)
    over_items = [it for it in al_resp.json()["items"] if it["sku"] == fc_test_env["p_over_sku"]]
    assert len(over_items) == 1
    assert over_items[0]["suggested_order_qty"] == 0

    # User explicitly reviews and creates a Draft PO (NOT auto-approved)
    draft_resp = client.post(
        "/api/purchase-orders",
        headers=bm_headers,
        json={
            "supplier_id": fc_test_env["supplier_id"],
            "branch_id": "br-mum",
            "source": "Festival Buffer",
            "submit_for_approval": False,
            "items": [
                {
                    "product_id": fc_test_env["p_rich"],
                    "sku": fc_test_env["p_rich_sku"],
                    "product_name": "Forecast Rich Chocolate",
                    "ordered_quantity": 25,
                    "unit_cost": 390.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ],
        },
    )
    assert draft_resp.status_code == 201, draft_resp.text
    po_id = draft_resp.json()["id"]
    po_num = draft_resp.json()["po_number"]
    fc_test_env["created_po_ids"].append(po_id)
    assert draft_resp.json()["status"] == "Draft"

    # Unapproved Draft does NOT reduce confirmed incoming_po_qty, but surfaces open draft number
    al_draft = client.get(
        f"/api/festivals/alerts?branch_id=br-mum&horizon_days=30&category={fc_test_env['rich_cat']}&as_of_date=2026-11-30",
        headers=admin_headers,
    )
    alert2 = [it for it in al_draft.json()["items"] if it["sku"] == fc_test_env["p_rich_sku"]][0]
    assert alert2["incoming_po_qty"] == 0
    assert alert2["existing_draft_po_number"] == po_num

    # Submit and Approve the PO -> confirmed incoming_po_qty increases by 25 and gap drops by 25
    assert client.post(f"/api/purchase-orders/{po_id}/submit", headers=bm_headers).status_code == 200
    assert client.post(f"/api/purchase-orders/{po_id}/approve", headers=admin_headers).status_code == 200

    al_app = client.get(
        f"/api/festivals/alerts?branch_id=br-mum&horizon_days=30&category={fc_test_env['rich_cat']}&as_of_date=2026-11-30",
        headers=admin_headers,
    )
    alert3 = [it for it in al_app.json()["items"] if it["sku"] == fc_test_env["p_rich_sku"]][0]
    assert alert3["incoming_po_qty"] == 25
    assert alert3["suggested_order_qty"] == max(0, initial_suggested - 25)


def test_time_based_forecast_evaluation_and_rbac(
    client: TestClient, fc_test_env: dict
):
    admin_headers = _headers(client, fc_test_env["accounts"]["admin"])
    bm_headers = _headers(client, fc_test_env["accounts"]["bm_mum"])
    cashier_headers = _headers(client, fc_test_env["accounts"]["cashier_mum"])

    assert client.get("/api/forecasting/evaluation", headers=cashier_headers).status_code == 403
    assert (
        client.get("/api/forecasting/evaluation?branch_id=br-del", headers=bm_headers).status_code
        == 403
    )

    ev_resp = client.get(
        "/api/forecasting/evaluation?branch_id=br-mum&holdout_days=7",
        headers=bm_headers,
    )
    assert ev_resp.status_code == 200, ev_resp.text
    data = ev_resp.json()

    assert data["scope"] == "br-mum"
    assert data["holdout_days"] == 7
    assert data["train_window_end"] < data["test_window_start"]
    assert data["evaluable_series_count"] >= 1
    assert data["baseline_model"]["mae"] >= 0
    assert data["baseline_model"]["wape_pct"] >= 0
    assert data["candidate_model"]["mae"] >= 0
    assert data["candidate_model"]["wape_pct"] >= 0
    # Model selection claim strictly matches actual metric comparison
    if data["beats_baseline"]:
        assert data["active_model_selected"] == "candidate"
        assert data["candidate_model"]["wape_pct"] < data["baseline_model"]["wape_pct"]
    else:
        assert data["active_model_selected"] == "baseline"

    # Also verify global scope for admin works
    adm_ev = client.get("/api/forecasting/evaluation", headers=admin_headers)
    assert adm_ev.status_code == 200
    assert adm_ev.json()["scope"] == "all"
