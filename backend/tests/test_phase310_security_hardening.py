import datetime as dt
from pathlib import Path
import secrets
import sys
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.core.rbac import Role
from app.core.security import hash_password
import app.db.session as db_session_module
from app.db.session import SessionLocal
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
    PurchaseOrderItem,
    PurchaseReceipt,
    StockMovement,
    Supplier,
    User,
    WorkspaceBusiness,
)
from tests.conftest import PROTECTED_DATABASES


def _login_hdr(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, f"Login failed for {identifier}: {resp.text}"
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="module")
def sec_env():
    assert db_session_module.engine.url.database not in PROTECTED_DATABASES
    pwd = f"Sec310!{secrets.token_urlsafe(8)}"
    sfx = secrets.token_hex(4)

    with SessionLocal() as db:
        u_own_a = User(
            username=f"sec310_own_a_{sfx}",
            email=f"own_a_{sfx}@sec310.example",
            full_name="Sec Owner A",
            password_hash=hash_password(pwd),
            role=Role.OWNER_ADMIN,
            is_active=True,
        )
        u_mgr_a = User(
            username=f"sec310_mgr_a_{sfx}",
            email=f"mgr_a_{sfx}@sec310.example",
            full_name="Sec Manager A",
            password_hash=hash_password(pwd),
            role=Role.BRANCH_MANAGER,
            is_active=True,
        )
        u_cash_a = User(
            username=f"sec310_cash_a_{sfx}",
            email=f"cash_a_{sfx}@sec310.example",
            full_name="Sec Cashier A",
            password_hash=hash_password(pwd),
            role=Role.CASHIER,
            is_active=True,
        )
        u_own_b = User(
            username=f"sec310_own_b_{sfx}",
            email=f"own_b_{sfx}@sec310.example",
            full_name="Sec Owner B",
            password_hash=hash_password(pwd),
            role=Role.OWNER_ADMIN,
            is_active=True,
        )
        db.add_all([u_own_a, u_mgr_a, u_cash_a, u_own_b])
        db.flush()

        biz_a = WorkspaceBusiness(
            owner_user_id=u_own_a.id,
            business_name=f"Sec310 Alpha {sfx}",
            trade_name="SecAlpha",
            registration_number=f"SEC310-A-{sfx}",
            business_category="Retail",
            registered_address="10 Alpha Rd",
            contact_phone="+91-9111111111",
            contact_email=f"alpha_{sfx}@sec310.example",
            challenge_code=f"AP-310A-{sfx}",
            verification_status="Approved",
        )
        biz_b = WorkspaceBusiness(
            owner_user_id=u_own_b.id,
            business_name=f"Sec310 Beta {sfx}",
            trade_name="SecBeta",
            registration_number=f"SEC310-B-{sfx}",
            business_category="Retail",
            registered_address="20 Beta Rd",
            contact_phone="+91-9222222222",
            contact_email=f"beta_{sfx}@sec310.example",
            challenge_code=f"AP-310B-{sfx}",
            verification_status="Approved",
        )
        db.add_all([biz_a, biz_b])
        db.flush()

        u_own_a.business_id = biz_a.id
        u_mgr_a.business_id = biz_a.id
        u_cash_a.business_id = biz_a.id
        u_own_b.business_id = biz_b.id

        br_a_stale = Branch(
            id=f"br-s310-a-{sfx}",
            business_id=biz_a.id,
            code=f"S310A{sfx[:3].upper()}",
            name="Alpha Stale Branch",
            city="Mumbai",
            region="West",
            manager_name="Sec Manager A",
            sqft=1500,
            staff_count=8,
            monthly_target=250000,
            is_active=True,
            verification_status="Approved",
        )
        br_a_stale_po = Branch(
            id=f"br-s310-ap-{sfx}",
            business_id=biz_a.id,
            code=f"S310P{sfx[:3].upper()}",
            name="Alpha Stale Source Branch",
            city="Mumbai",
            region="West",
            manager_name="Sec Owner A",
            sqft=1500,
            staff_count=8,
            monthly_target=250000,
            is_active=True,
            verification_status="Approved",
        )
        br_b = Branch(
            id=f"br-s310-b-{sfx}",
            business_id=biz_b.id,
            code=f"S310B{sfx[:3].upper()}",
            name="Beta Branch",
            city="Pune",
            region="West",
            manager_name="Sec Owner B",
            sqft=1500,
            staff_count=8,
            monthly_target=250000,
            is_active=True,
            verification_status="Approved",
        )
        db.add_all([br_a_stale, br_a_stale_po, br_b])
        db.flush()

        u_mgr_a.branch_id = br_a_stale.id
        u_cash_a.branch_id = br_a_stale.id

        db.add_all(
            [
                AppSettings(business_id=biz_a.id, safety_cover_days=5, default_tax_rate_pct=18.0),
                AppSettings(business_id=biz_b.id, safety_cover_days=5, default_tax_rate_pct=12.0),
            ]
        )

        p_active = Product(
            business_id=biz_a.id,
            sku=f"SEC-ACT-{sfx}",
            barcode=f"8931001{sfx}",
            name="Authoritative Headphones",
            category="Electronics",
            brand="SecAudio",
            unit_of_measurement="pcs",
            cost_price=1200.0,
            selling_price=2000.0,
            tax_percentage=18.0,
            status="active",
        )
        p_inactive = Product(
            business_id=biz_a.id,
            sku=f"SEC-INA-{sfx}",
            barcode=f"8931002{sfx}",
            name="Discontinued Cable",
            category="Electronics",
            brand="SecAudio",
            unit_of_measurement="pcs",
            cost_price=100.0,
            selling_price=300.0,
            tax_percentage=18.0,
            status="inactive",
        )
        p_other_biz = Product(
            business_id=biz_b.id,
            sku=f"SEC-BIZB-{sfx}",
            barcode=f"8931003{sfx}",
            name="Beta Exclusive Jacket",
            category="Apparel",
            brand="BetaWear",
            unit_of_measurement="pcs",
            cost_price=900.0,
            selling_price=1800.0,
            tax_percentage=12.0,
            status="active",
        )
        db.add_all([p_active, p_inactive, p_other_biz])
        db.flush()

        db.add_all(
            [
                BranchInventory(
                    branch_id=br_a_stale.id,
                    product_id=p_active.id,
                    available_quantity=30,
                    minimum_stock_level=5,
                    reorder_level=10,
                ),
                BranchInventory(
                    branch_id=br_a_stale.id,
                    product_id=p_inactive.id,
                    available_quantity=10,
                    minimum_stock_level=2,
                    reorder_level=4,
                ),
                BranchInventory(
                    branch_id=br_b.id,
                    product_id=p_other_biz.id,
                    available_quantity=15,
                    minimum_stock_level=3,
                    reorder_level=6,
                ),
                StockMovement(
                    branch_id=br_a_stale.id,
                    product_id=p_active.id,
                    movement_type=MovementType.OPENING_STOCK,
                    quantity_change=30,
                    quantity_before=0,
                    quantity_after=30,
                    reason="Sec310 init",
                    user_id=u_own_a.id,
                ),
            ]
        )

        sup_a = Supplier(
            business_id=biz_a.id,
            code=f"SUP310-{sfx}",
            name="Sec Alpha Supplier",
            contact_person="Anita",
            phone="9000001234",
            email=f"sup_{sfx}@sec310.example",
            address="1 Supplier Way",
            default_lead_time_days=4,
            status="active",
        )
        db.add(sup_a)
        db.flush()

        po_pending = PurchaseOrder(
            id=f"po-s310-{sfx}",
            po_number=f"PO-310-{sfx.upper()}",
            sku=p_active.sku,
            product_name=p_active.name,
            branch_id=br_a_stale.id,
            branch_name=br_a_stale.name,
            supplier_id=sup_a.id,
            supplier=sup_a.name,
            quantity=10,
            total_cost=12000,
            subtotal_amount=12000,
            tax_amount=0,
            discount_amount=0,
            total_amount=12000,
            status="Pending approval",
            eta_date="TBD",
            source="Manual",
            created_by_user_id=u_mgr_a.id,
        )
        po_pending.items.append(
            PurchaseOrderItem(
                product_id=p_active.id,
                sku=p_active.sku,
                product_name=p_active.name,
                ordered_quantity=10,
                received_quantity=0,
                unit_cost=1200.0,
                tax_percentage=0.0,
                discount_amount=0.0,
                line_subtotal=12000.0,
                line_tax=0.0,
                line_total=12000.0,
            )
        )
        db.add(po_pending)

        # Make br_a_stale_po POS history 10 days stale (untouched by POS billing tests)
        stale_dt = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=10)
        stale_bill = PosBill(
            bill_number=f"INV-STALE-{sfx.upper()}",
            business_id=biz_a.id,
            branch_id=br_a_stale_po.id,
            cashier_user_id=u_own_a.id,
            cashier_name=u_own_a.full_name,
            customer_name="Historic",
            payment_method="Cash",
            subtotal=2000.0,
            discount_amount=0.0,
            tax_amount=360.0,
            total_amount=2360.0,
            status="Paid",
            created_at=stale_dt,
        )
        stale_bill.items.append(
            PosBillItem(
                product_id=p_active.id,
                sku=p_active.sku,
                product_name=p_active.name,
                category=p_active.category,
                quantity=1,
                unit_price=2000.0,
                cost_price_at_sale=1200.0,
                discount_amount=0.0,
                tax_amount=360.0,
                net_sales_amount=2000.0,
                line_total=2000.0,
            )
        )
        db.add(stale_bill)
        db.commit()

        return {
            "pwd": pwd,
            "own_a": u_own_a.username,
            "mgr_a": u_mgr_a.username,
            "cash_a": u_cash_a.username,
            "own_b": u_own_b.username,
            "br_a": br_a_stale.id,
            "br_a_stale_po": br_a_stale_po.id,
            "br_b": br_b.id,
            "sup_a": sup_a.id,
            "po_id": po_pending.id,
            "po_item_id": po_pending.items[0].id,
            "p_active": {"id": p_active.id, "sku": p_active.sku, "name": p_active.name},
            "p_inactive": {"id": p_inactive.id, "sku": p_inactive.sku, "name": p_inactive.name},
            "p_other_biz": {"id": p_other_biz.id, "sku": p_other_biz.sku, "name": p_other_biz.name},
        }


def test_pytest_safety_guard_blocks_protected_live_databases():
    base_url = make_url(get_settings().database_url)
    for protected in PROTECTED_DATABASES:
        guarded_engine = create_engine(base_url.set(database=protected))
        try:
            with pytest.raises(RuntimeError, match="PYTEST SAFETY GUARD"):
                guarded_engine.connect()
        finally:
            guarded_engine.dispose()


def test_finding_1_legacy_po_status_hardened_and_proper_receive_required(sec_env):
    with TestClient(app) as client:
        h_mgr = _login_hdr(client, sec_env["mgr_a"], sec_env["pwd"])
        h_own = _login_hdr(client, sec_env["own_a"], sec_env["pwd"])
        po_id = sec_env["po_id"]
        br_a = sec_env["br_a"]
        prod_id = sec_env["p_active"]["id"]

        with SessionLocal() as db:
            stock_before = db.scalar(
                select(BranchInventory.available_quantity).where(
                    BranchInventory.branch_id == br_a, BranchInventory.product_id == prod_id
                )
            )

        # Branch Manager cannot mark Pending approval PO as Received or In Transit or Submitted
        assert (
            client.patch(
                f"/api/purchase-orders/{po_id}/status",
                headers=h_mgr,
                json={"status": "Received"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/purchase-orders/{po_id}/status",
                headers=h_mgr,
                json={"status": "In Transit"},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/purchase-orders/{po_id}/status",
                headers=h_mgr,
                json={"status": "Submitted"},
            ).status_code
            == 400
        )

        # Even Owner cannot bypass PurchaseReceipt workflow via legacy Received status
        r_own_legacy_recv = client.patch(
            f"/api/purchase-orders/{po_id}/status",
            headers=h_own,
            json={"status": "Received"},
        )
        assert r_own_legacy_recv.status_code == 400

        with SessionLocal() as db:
            po_row = db.get(PurchaseOrder, po_id)
            assert po_row is not None and po_row.status == "Pending approval"
            assert (
                db.scalar(
                    select(func.count(PurchaseReceipt.id)).where(
                        PurchaseReceipt.purchase_order_id == po_id
                    )
                )
                == 0
            )
            assert (
                db.scalar(
                    select(BranchInventory.available_quantity).where(
                        BranchInventory.branch_id == br_a, BranchInventory.product_id == prod_id
                    )
                )
                == stock_before
            )

        # Proper workflow: Owner approves -> Manager denied receive (403) -> Owner receives -> stock +10 & receipt saved
        assert client.post(f"/api/purchase-orders/{po_id}/approve", headers=h_own).status_code == 200
        assert (
            client.post(
                f"/api/purchase-orders/{po_id}/receive",
                headers=h_mgr,
                json={"items": [{"po_item_id": sec_env["po_item_id"], "quantity_received": 10}]},
            ).status_code
            == 403
        )
        r_rec = client.post(
            f"/api/purchase-orders/{po_id}/receive",
            headers=h_own,
            json={"items": [{"po_item_id": sec_env["po_item_id"], "quantity_received": 10}]},
        )
        assert r_rec.status_code == 200 and r_rec.json()["status"] == "Received"

        with SessionLocal() as db:
            assert (
                db.scalar(
                    select(func.count(PurchaseReceipt.id)).where(
                        PurchaseReceipt.purchase_order_id == po_id
                    )
                )
                == 1
            )
            assert (
                db.scalar(
                    select(BranchInventory.available_quantity).where(
                        BranchInventory.branch_id == br_a, BranchInventory.product_id == prod_id
                    )
                )
                == stock_before + 10
            )


def test_finding_2_and_4_server_side_pos_pricing_unknown_sku_and_cross_tenant(sec_env):
    with TestClient(app) as client:
        h_cash = _login_hdr(client, sec_env["cash_a"], sec_env["pwd"])
        br_a = sec_env["br_a"]
        p_act = sec_env["p_active"]
        p_inact = sec_env["p_inactive"]
        p_other = sec_env["p_other_biz"]

        with SessionLocal() as db:
            stock_0 = db.scalar(
                select(BranchInventory.available_quantity).where(
                    BranchInventory.branch_id == br_a, BranchInventory.product_id == p_act["id"]
                )
            )
            bills_0 = db.scalar(select(func.count(PosBill.id)))

        # 1. Manipulated unit_price=1.0 (or omitted) must use authoritative DB price 2000.0
        # 2 * 2000.0 = 4000.0 subtotal - 200.0 discount = 3800.0 net + 18% GST (684.0) = 4484.0
        k_tamper = str(uuid.uuid4())
        r_tamper = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "UPI",
                "discount_amount": 200.0,
                "idempotency_key": k_tamper,
                "items": [
                    {
                        "sku": p_act["sku"],
                        "product_name": "Tampered Name",
                        "quantity": 2,
                        "unit_price": 1.0,
                    }
                ],
            },
        )
        assert r_tamper.status_code == 201, r_tamper.text
        data = r_tamper.json()
        assert data["subtotal"] == 4000.0
        assert data["discount_amount"] == 200.0
        assert data["tax_amount"] == 684.0
        assert data["total_amount"] == 4484.0
        assert data["items"][0]["unit_price"] == 2000.0
        assert data["items"][0]["product_name"] == p_act["name"]

        # 2. Unknown SKU -> 404, zero bills or stock changes
        r_unknown = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "Cash",
                "idempotency_key": str(uuid.uuid4()),
                "items": [{"sku": "UNKNOWN-GHOST-999", "product_name": "Ghost", "quantity": 1, "unit_price": 50.0}],
            },
        )
        assert r_unknown.status_code == 404

        # 3. Inactive SKU -> 400, zero bills or stock changes
        r_inactive = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "Cash",
                "idempotency_key": str(uuid.uuid4()),
                "items": [{"sku": p_inact["sku"], "product_name": p_inact["name"], "quantity": 1}],
            },
        )
        assert r_inactive.status_code == 400

        # 4. Other business SKU -> 403, zero bills or stock changes
        r_other_sku = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "UPI",
                "idempotency_key": str(uuid.uuid4()),
                "items": [{"sku": p_other["sku"], "product_name": p_other["name"], "quantity": 1}],
            },
        )
        assert r_other_sku.status_code == 403

        # 5. Other business product_id -> 403
        r_other_pid = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "UPI",
                "idempotency_key": str(uuid.uuid4()),
                "items": [{"product_id": p_other["id"], "sku": p_other["sku"], "product_name": p_other["name"], "quantity": 1}],
            },
        )
        assert r_other_pid.status_code == 403

        # 6. Multi-line failed validation (line 1 valid, line 2 unknown) leaves zero partial deduction/bills
        r_multi_fail = client.post(
            "/api/pos/bills",
            headers=h_cash,
            json={
                "branch_id": br_a,
                "payment_method": "Cash",
                "idempotency_key": str(uuid.uuid4()),
                "items": [
                    {"sku": p_act["sku"], "product_name": p_act["name"], "quantity": 1},
                    {"sku": "DOES-NOT-EXIST", "product_name": "Bad", "quantity": 1},
                ],
            },
        )
        assert r_multi_fail.status_code == 404

        with SessionLocal() as db:
            stock_after = db.scalar(
                select(BranchInventory.available_quantity).where(
                    BranchInventory.branch_id == br_a, BranchInventory.product_id == p_act["id"]
                )
            )
            bills_after = db.scalar(select(func.count(PosBill.id)))
            assert stock_after == stock_0 - 2
            assert bills_after == bills_0 + 1


def test_finding_5_po_source_normalization_blocks_stale_variants(sec_env):
    with TestClient(app) as client:
        h_own = _login_hdr(client, sec_env["own_a"], sec_env["pwd"])
        for src in ("Demand Forecast", "demand forecast", "demand_forecast", "demand-forecast", "festival_buffer"):
            resp = client.post(
                "/api/purchase-orders",
                headers=h_own,
                json={
                    "branch_id": sec_env["br_a_stale_po"],
                    "supplier_id": sec_env["sup_a"],
                    "source": src,
                    "items": [
                        {
                            "product_id": sec_env["p_active"]["id"],
                            "sku": sec_env["p_active"]["sku"],
                            "product_name": sec_env["p_active"]["name"],
                            "ordered_quantity": 5,
                        }
                    ],
                },
            )
            assert resp.status_code == 409, f"Source '{src}' bypassed stale guard: {resp.status_code} {resp.text}"

        manual_resp = client.post(
            "/api/purchase-orders",
            headers=h_own,
            json={
                "branch_id": sec_env["br_a_stale_po"],
                "supplier_id": sec_env["sup_a"],
                "source": "Manual",
                "items": [
                    {
                        "product_id": sec_env["p_active"]["id"],
                        "sku": sec_env["p_active"]["sku"],
                        "product_name": sec_env["p_active"]["name"],
                        "ordered_quantity": 5,
                    }
                ],
            },
        )
        assert manual_resp.status_code == 201
