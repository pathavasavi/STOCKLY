import secrets
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.rbac import Role
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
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
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    StockMovement,
    Supplier,
    SupplierProduct,
    User,
    UserSession,
    WorkspaceBusiness,
)
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def _login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_complete_multi_business_tenant_isolation(client: TestClient):
    seed(
        admin_password=f"Adm!n-{secrets.token_urlsafe(8)}",
        staff_password=f"St@ff-{secrets.token_urlsafe(8)}",
        reset_passwords=False,
    )
    suffix = secrets.token_hex(4)
    pwd = f"Tenant!-{secrets.token_urlsafe(8)}"

    created_biz_ids: list[int] = []
    created_branch_ids: list[str] = []
    created_user_ids: list[int] = []

    with SessionLocal() as db:
        biz_a = WorkspaceBusiness(
            business_name=f"Alpha Mart {suffix}",
            trade_name=f"Alpha Mart {suffix}",
            registration_number=f"CIN-ALP-{suffix.upper()}",
            business_category="Multi-Category Retail",
            registered_address="10 MG Road, Pune",
            contact_phone="+91 9811110001",
            contact_email=f"alpha_{suffix}@retail.in",
            challenge_code="AP-1001",
            verification_status="Approved",
        )
        biz_b = WorkspaceBusiness(
            business_name=f"Beta Mart {suffix}",
            trade_name=f"Beta Mart {suffix}",
            registration_number=f"CIN-BET-{suffix.upper()}",
            business_category="Multi-Category Retail",
            registered_address="20 Park Street, Kolkata",
            contact_phone="+91 9822220002",
            contact_email=f"beta_{suffix}@retail.in",
            challenge_code="AP-2002",
            verification_status="Approved",
        )
        db.add_all([biz_a, biz_b])
        db.flush()
        created_biz_ids.extend([biz_a.id, biz_b.id])

        br_a = Branch(
            id=f"br-a-{suffix}",
            code=f"ALP-{suffix[:4].upper()}",
            name="Alpha Flagship",
            city="Pune",
            region="West",
            manager_name="Alpha Mgr",
            business_id=biz_a.id,
            verification_status="Approved",
            is_active=True,
        )
        br_b = Branch(
            id=f"br-b-{suffix}",
            code=f"BET-{suffix[:4].upper()}",
            name="Beta Flagship",
            city="Kolkata",
            region="East",
            manager_name="Beta Mgr",
            business_id=biz_b.id,
            verification_status="Approved",
            is_active=True,
        )
        db.add_all([br_a, br_b])
        db.flush()
        created_branch_ids.extend([br_a.id, br_b.id])

        own_a = User(
            username=f"own_a_{suffix}",
            email=f"own_a_{suffix}@alpha.in",
            full_name="Alpha Owner",
            password_hash=hash_password(pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=biz_a.id,
            is_active=True,
        )
        bm_a = User(
            username=f"bm_a_{suffix}",
            email=f"bm_a_{suffix}@alpha.in",
            full_name="Alpha Manager",
            password_hash=hash_password(pwd),
            role=Role.BRANCH_MANAGER,
            branch_id=br_a.id,
            business_id=biz_a.id,
            is_active=True,
        )
        cash_a = User(
            username=f"cash_a_{suffix}",
            email=f"cash_a_{suffix}@alpha.in",
            full_name="Alpha Cashier",
            password_hash=hash_password(pwd),
            role=Role.CASHIER,
            branch_id=br_a.id,
            business_id=biz_a.id,
            is_active=True,
        )
        own_b = User(
            username=f"own_b_{suffix}",
            email=f"own_b_{suffix}@beta.in",
            full_name="Beta Owner",
            password_hash=hash_password(pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=biz_b.id,
            is_active=True,
        )
        cash_b = User(
            username=f"cash_b_{suffix}",
            email=f"cash_b_{suffix}@beta.in",
            full_name="Beta Cashier",
            password_hash=hash_password(pwd),
            role=Role.CASHIER,
            branch_id=br_b.id,
            business_id=biz_b.id,
            is_active=True,
        )
        db.add_all([own_a, bm_a, cash_a, own_b, cash_b])
        db.flush()
        created_user_ids.extend([own_a.id, bm_a.id, cash_a.id, own_b.id, cash_b.id])
        biz_a.owner_user_id = own_a.id
        biz_b.owner_user_id = own_b.id
        db.commit()

        biz_a_id, biz_b_id = biz_a.id, biz_b.id
        br_a_id, br_b_id = br_a.id, br_b.id

    try:
        hdr_a = _login_headers(client, f"own_a_{suffix}", pwd)
        hdr_bm_a = _login_headers(client, f"bm_a_{suffix}", pwd)
        hdr_cash_a = _login_headers(client, f"cash_a_{suffix}", pwd)
        hdr_b = _login_headers(client, f"own_b_{suffix}", pwd)
        hdr_cash_b = _login_headers(client, f"cash_b_{suffix}", pwd)

        # 1. Business-scoped Products + same SKU/barcode across different businesses
        shared_sku = f"SHARED-{suffix.upper()}"
        shared_barcode = f"89091{suffix}"

        pa_resp = client.post(
            "/api/products",
            headers=hdr_a,
            json={
                "name": f"Alpha Espresso {suffix}",
                "sku": shared_sku,
                "barcode": shared_barcode,
                "category": f"AlphaCat-{suffix}",
                "brand": "AlphaBrand",
                "unit_of_measurement": "pcs",
                "cost_price": 400.0,
                "selling_price": 1000.0,
                "tax_percentage": 5.0,
                "status": "active",
                "initial_stock": {br_a_id: 20},
                "minimum_stock_level": 5,
                "reorder_level": 25,
            },
        )
        assert pa_resp.status_code == 201, pa_resp.text
        prod_a_id = pa_resp.json()["id"]

        pb_resp = client.post(
            "/api/products",
            headers=hdr_b,
            json={
                "name": f"Beta Smartwatch {suffix}",
                "sku": shared_sku,
                "barcode": shared_barcode,
                "category": f"BetaCat-{suffix}",
                "brand": "BetaBrand",
                "unit_of_measurement": "pcs",
                "cost_price": 1200.0,
                "selling_price": 2500.0,
                "tax_percentage": 18.0,
                "status": "active",
                "initial_stock": {br_b_id: 8},
                "minimum_stock_level": 5,
                "reorder_level": 15,
            },
        )
        assert pb_resp.status_code == 201, pb_resp.text
        prod_b_id = pb_resp.json()["id"]
        assert prod_a_id != prod_b_id

        # Each business sees ONLY its own products and categories (never unassigned NULL or other business)
        prods_a = client.get("/api/products?page_size=100", headers=hdr_a).json()
        prods_b = client.get("/api/products?page_size=100", headers=hdr_b).json()
        assert [p["id"] for p in prods_a["items"]] == [prod_a_id]
        assert [p["id"] for p in prods_b["items"]] == [prod_b_id]
        assert prods_a["categories"] == [f"AlphaCat-{suffix}"]
        assert prods_b["categories"] == [f"BetaCat-{suffix}"]

        # Barcode lookup resolves strictly within own business
        lk_a = client.get(f"/api/products/lookup/barcode/{shared_barcode}", headers=hdr_a)
        lk_b = client.get(f"/api/products/lookup/barcode/{shared_barcode}", headers=hdr_b)
        assert lk_a.status_code == 200 and lk_a.json()["id"] == prod_a_id
        assert lk_b.status_code == 200 and lk_b.json()["id"] == prod_b_id
        # Business B cannot find Business 1's seeded barcode
        assert (
            client.get("/api/products/lookup/barcode/8901425004821", headers=hdr_b).status_code
            == 404
        )

        # Cross-business product ID inspection/mutations return 403
        assert client.get(f"/api/products/{prod_a_id}", headers=hdr_b).status_code == 403
        assert (
            client.patch(f"/api/products/{prod_a_id}", headers=hdr_b, json={"name": "Hack"}).status_code
            == 403
        )
        assert (
            client.post(f"/api/products/{prod_a_id}/deactivate", headers=hdr_b).status_code == 403
        )

        # 2. Inventory & POS Billing isolation with colliding SKU strings
        assert (
            client.post(
                "/api/inventory/adjust",
                headers=hdr_b,
                json={
                    "branch_id": br_b_id,
                    "product_id": prod_a_id,
                    "movement_type": "stock_adjustment",
                    "quantity_change": 5,
                    "reason": "Cross tenant adjust attempt",
                },
            ).status_code
            == 403
        )
        assert (
            client.patch(
                "/api/inventory/thresholds",
                headers=hdr_b,
                json={
                    "branch_id": br_b_id,
                    "product_id": prod_a_id,
                    "minimum_stock_level": 2,
                    "reorder_level": 5,
                },
            ).status_code
            == 403
        )

        # Business B consolidated & branch inventory excludes Business A
        inv_b = client.get("/api/inventory", headers=hdr_b).json()
        cons_b = client.get("/api/inventory/consolidated", headers=hdr_b).json()
        assert [it["product_id"] for it in inv_b["items"]] == [prod_b_id]
        assert [it["product_id"] for it in cons_b["items"]] == [prod_b_id]

        # Cashier A & Cashier B bill the same SKU string cleanly inside their own businesses
        bill_a = client.post(
            "/api/pos/bills",
            headers=hdr_cash_a,
            json={
                "branch_id": br_a_id,
                "customer_name": "Alpha Customer",
                "payment_method": "UPI",
                "idempotency_key": f"mbi-a-{suffix}",
                "items": [{"sku": shared_sku, "product_name": "Alpha Espresso", "quantity": 2, "unit_price": 1000.0}],
            },
        )
        assert bill_a.status_code == 201, bill_a.text
        assert bill_a.json()["subtotal"] == 2000.0
        assert bill_a.json()["tax_amount"] == 100.0  # 5% of 2000

        bill_b = client.post(
            "/api/pos/bills",
            headers=hdr_cash_b,
            json={
                "branch_id": br_b_id,
                "customer_name": "Beta Customer",
                "payment_method": "Card",
                "idempotency_key": f"mbi-b-{suffix}",
                "items": [{"sku": shared_sku, "product_name": "Beta Smartwatch", "quantity": 1, "unit_price": 2500.0}],
            },
        )
        assert bill_b.status_code == 201, bill_b.text
        assert bill_b.json()["subtotal"] == 2500.0
        assert bill_b.json()["tax_amount"] == 450.0  # 18% of 2500

        # Verify stock only reduced in each respective business (A: 20->18, B: 8->7)
        assert client.get("/api/inventory", headers=hdr_a).json()["items"][0]["available_quantity"] == 18
        assert client.get("/api/inventory", headers=hdr_b).json()["items"][0]["available_quantity"] == 7

        # Analytics stays strictly isolated without duplicate SKU outerjoin inflation
        sum_a = client.get("/api/analytics/summary?date_range=7d", headers=hdr_a).json()
        sum_b = client.get("/api/analytics/summary?date_range=7d", headers=hdr_b).json()
        assert sum_a["current"]["net_sales"] == 2000.0
        assert sum_a["current"]["gross_profit"] == 1200.0  # 2000 - 2*400
        assert sum_b["current"]["net_sales"] == 2500.0
        assert sum_b["current"]["gross_profit"] == 1300.0  # 2500 - 1*1200

        # 3. Business-scoped Suppliers + cross-business product/PO rejection
        sup_code = f"SUP-SH-{suffix[:4].upper()}"
        sup_a_resp = client.post(
            "/api/suppliers",
            headers=hdr_a,
            json={
                "code": sup_code,
                "name": f"Alpha Vendor {suffix}",
                "contact_person": "Raj",
                "phone": "9999900001",
                "email": f"vendorA_{suffix}@sup.in",
                "address": "Pune",
                "default_lead_time_days": 4,
                "products": [{"product_id": prod_a_id, "unit_cost": 390.0, "lead_time_days": 3, "is_preferred": True}],
            },
        )
        assert sup_a_resp.status_code == 201, sup_a_resp.text
        sup_a_id = sup_a_resp.json()["id"]

        sup_b_resp = client.post(
            "/api/suppliers",
            headers=hdr_b,
            json={
                "code": sup_code,
                "name": f"Beta Vendor {suffix}",
                "contact_person": "Sen",
                "phone": "9999900002",
                "email": f"vendorB_{suffix}@sup.in",
                "address": "Kolkata",
                "default_lead_time_days": 5,
                "products": [{"product_id": prod_b_id, "unit_cost": 1150.0, "lead_time_days": 4, "is_preferred": True}],
            },
        )
        assert sup_b_resp.status_code == 201, sup_b_resp.text
        sup_b_id = sup_b_resp.json()["id"]

        # List isolation & cross-business supplier access blocked (403)
        assert [s["id"] for s in client.get("/api/suppliers", headers=hdr_a).json()["items"]] == [sup_a_id]
        assert [s["id"] for s in client.get("/api/suppliers", headers=hdr_b).json()["items"]] == [sup_b_id]
        assert client.get(f"/api/suppliers/{sup_a_id}", headers=hdr_b).status_code == 403
        assert (
            client.post(f"/api/suppliers/{sup_a_id}/deactivate", headers=hdr_b).status_code == 403
        )
        # Linking Business A's product onto Business B's supplier rejected (403)
        assert (
            client.patch(
                f"/api/suppliers/{sup_b_id}",
                headers=hdr_b,
                json={"products": [{"product_id": prod_a_id, "unit_cost": 10.0, "lead_time_days": 2, "is_preferred": True}]},
            ).status_code
            == 403
        )

        # Cross-business supplier or product in Purchase Order rejected (403)
        assert (
            client.post(
                "/api/purchase-orders",
                headers=hdr_b,
                json={
                    "supplier_id": sup_a_id,
                    "branch_id": br_b_id,
                    "items": [{"product_id": prod_b_id, "sku": shared_sku, "product_name": "Beta Smartwatch", "ordered_quantity": 5}],
                },
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/purchase-orders",
                headers=hdr_b,
                json={
                    "supplier_id": sup_b_id,
                    "branch_id": br_b_id,
                    "items": [{"product_id": prod_a_id, "sku": shared_sku, "product_name": "Alpha", "ordered_quantity": 5}],
                },
            ).status_code
            == 403
        )

        # Valid PO in Business B + suggestions isolated per business
        po_b_resp = client.post(
            "/api/purchase-orders",
            headers=hdr_b,
            json={
                "supplier_id": sup_b_id,
                "branch_id": br_b_id,
                "submit_for_approval": True,
                "items": [{"product_id": prod_b_id, "sku": shared_sku, "product_name": "Beta Smartwatch", "ordered_quantity": 10}],
            },
        )
        assert po_b_resp.status_code == 201, po_b_resp.text
        po_b_id = po_b_resp.json()["id"]
        assert client.get(f"/api/purchase-orders/{po_b_id}", headers=hdr_a).status_code == 403
        assert client.post(f"/api/purchase-orders/{po_b_id}/approve", headers=hdr_a).status_code == 403

        sug_a = client.get("/api/purchase-orders/suggestions", headers=hdr_a).json()
        assert all(s["product_id"] == prod_a_id for s in sug_a["items"])

        # 4. Business-scoped AppSettings + fallback POS tax check
        assert client.put(
            "/api/settings",
            headers=hdr_a,
            json={"safety_cover_days": 9, "auto_draft_festival_pos": False, "default_tax_rate_pct": 5.0},
        ).status_code == 200
        assert client.put(
            "/api/settings",
            headers=hdr_b,
            json={"safety_cover_days": 3, "auto_draft_festival_pos": True, "default_tax_rate_pct": 18.0},
        ).status_code == 200
        assert client.get("/api/settings", headers=hdr_a).json()["safety_cover_days"] == 9
        assert client.get("/api/settings", headers=hdr_b).json()["safety_cover_days"] == 3
        # Uncatalogued/unknown SKU must be rejected (no ad-hoc orphan POS bills)
        adhoc_b = client.post(
            "/api/pos/bills",
            headers=hdr_cash_b,
            json={
                "branch_id": br_b_id,
                "customer_name": "Adhoc",
                "payment_method": "Cash",
                "idempotency_key": f"mbi-adhoc-{suffix}",
                "items": [{"sku": f"ADHOC-{suffix}", "product_name": "Misc", "quantity": 1, "unit_price": 100.0}],
            },
        )
        assert adhoc_b.status_code == 404

        # 5. Festival isolation: global calendar shared read-only, overrides & custom festivals isolated
        fests_a = client.get("/api/festivals", headers=hdr_a).json()
        fests_b = client.get("/api/festivals", headers=hdr_b).json()
        assert fests_a["available_categories"] == sorted(set(fests_a["available_categories"]))
        assert f"BetaCat-{suffix}" not in fests_a["available_categories"]
        assert f"AlphaCat-{suffix}" not in fests_b["available_categories"]

        diwali = next(f for f in fests_a["items"] if f["code"] == "DIWALI")
        # Direct edit to global festival metadata is forbidden (403)
        assert (
            client.patch(
                f"/api/festivals/{diwali['id']}",
                headers=hdr_a,
                json={"name": "Hijacked Diwali"},
            ).status_code
            == 403
        )
        # Per-business mapping & occurrence overrides only affect Business A
        assert (
            client.put(
                f"/api/festivals/{diwali['id']}/mappings",
                headers=hdr_a,
                json={
                    "mappings": [
                        {"category_name": f"AlphaCat-{suffix}", "expected_uplift_pct": 120.0, "priority": "High", "is_active": True}
                    ]
                },
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/festivals/{diwali['id']}/occurrences/2026",
                headers=hdr_a,
                json={
                    "year": 2026,
                    "festival_date": "2026-12-15",
                    "start_date": "2026-12-10",
                    "end_date": "2026-12-16",
                    "notes": "Alpha local promo",
                },
            ).status_code
            == 200
        )

        diwali_a_after = next(f for f in client.get("/api/festivals", headers=hdr_a).json()["items"] if f["code"] == "DIWALI")
        diwali_b_after = next(f for f in client.get("/api/festivals", headers=hdr_b).json()["items"] if f["code"] == "DIWALI")
        assert [m["category_name"] for m in diwali_a_after["category_mappings"]] == [f"AlphaCat-{suffix}"]
        assert f"AlphaCat-{suffix}" not in [m["category_name"] for m in diwali_b_after["category_mappings"]]
        assert next(o for o in diwali_a_after["occurrences"] if o["year"] == 2026)["festival_date"] == "2026-12-15"
        assert next(o for o in diwali_b_after["occurrences"] if o["year"] == 2026)["festival_date"] != "2026-12-15"

        # Custom festival belongs only to creator business
        custom_fest_resp = client.post(
            "/api/festivals",
            headers=hdr_a,
            json={
                "code": f"ALPHAFEST_{suffix.upper()}",
                "name": f"Alpha Gala {suffix}",
                "festival_category": "Store Promo",
                "region": "West",
                "alert_lead_days": 20,
                "default_uplift_pct": 45.0,
                "is_active": True,
                "occurrences": [{"year": 2026, "festival_date": "2026-12-20", "start_date": "2026-12-18", "end_date": "2026-12-21"}],
                "category_mappings": [{"category_name": f"AlphaCat-{suffix}", "expected_uplift_pct": 55.0, "priority": "High", "is_active": True}],
            },
        )
        assert custom_fest_resp.status_code == 201, custom_fest_resp.text
        custom_fest_id = custom_fest_resp.json()["id"]
        assert all(f["id"] != custom_fest_id for f in client.get("/api/festivals", headers=hdr_b).json()["items"])
        assert (
            client.patch(f"/api/festivals/{custom_fest_id}", headers=hdr_b, json={"name": "Stolen"}).status_code
            == 403
        )

        # Forecasting & festival alerts are strictly business-isolated
        fc_a = client.get("/api/forecasting/products", headers=hdr_a).json()
        fc_b = client.get("/api/forecasting/products", headers=hdr_b).json()
        assert [it["product_id"] for it in fc_a["items"]] == [prod_a_id]
        assert [it["product_id"] for it in fc_b["items"]] == [prod_b_id]
        al_a = client.get("/api/festivals/alerts?horizon_days=90&as_of_date=2026-12-02", headers=hdr_a).json()
        assert any(a["festival_name"] == f"Alpha Gala {suffix}" for a in al_a["items"])
        al_b = client.get("/api/festivals/alerts?horizon_days=90&as_of_date=2026-12-02", headers=hdr_b).json()
        assert all(a["product_id"] == prod_b_id for a in al_b["items"])

        # 6. Branch Manager RBAC & cost redaction preserved inside isolated business
        assert client.get(f"/api/branches/{br_b_id}", headers=hdr_bm_a).status_code == 403
        assert client.get("/api/settings", headers=hdr_bm_a).status_code == 403
        assert client.get("/api/users", headers=hdr_bm_a).status_code == 403
        bm_inv = client.get("/api/inventory", headers=hdr_bm_a).json()
        assert bm_inv["items"][0]["cost_price"] is None
        assert client.get("/api/analytics/summary?date_range=7d", headers=hdr_bm_a).json()["current"]["gross_profit"] is None
    finally:
        with SessionLocal() as db:
            if created_branch_ids:
                po_ids = list(
                    db.scalars(select(PurchaseOrder.id).where(PurchaseOrder.branch_id.in_(created_branch_ids))).all()
                )
                if po_ids:
                    r_ids = list(
                        db.scalars(select(PurchaseReceipt.id).where(PurchaseReceipt.purchase_order_id.in_(po_ids))).all()
                    )
                    if r_ids:
                        db.execute(delete(PurchaseReceiptItem).where(PurchaseReceiptItem.receipt_id.in_(r_ids)))
                        db.execute(delete(PurchaseReceipt).where(PurchaseReceipt.id.in_(r_ids)))
                    db.execute(delete(PurchaseOrderItem).where(PurchaseOrderItem.purchase_order_id.in_(po_ids)))
                    db.execute(delete(PurchaseOrder).where(PurchaseOrder.id.in_(po_ids)))
                bill_ids = list(
                    db.scalars(select(PosBill.id).where(PosBill.branch_id.in_(created_branch_ids))).all()
                )
                if bill_ids:
                    db.execute(delete(PosBillItem).where(PosBillItem.bill_id.in_(bill_ids)))
                    db.execute(delete(PosBill).where(PosBill.id.in_(bill_ids)))
                db.execute(delete(StockMovement).where(StockMovement.branch_id.in_(created_branch_ids)))
                db.execute(delete(BranchInventory).where(BranchInventory.branch_id.in_(created_branch_ids)))
            if created_biz_ids:
                db.execute(delete(FestivalCategoryMapping).where(FestivalCategoryMapping.business_id.in_(created_biz_ids)))
                db.execute(delete(FestivalOccurrence).where(FestivalOccurrence.business_id.in_(created_biz_ids)))
                db.execute(delete(Festival).where(Festival.business_id.in_(created_biz_ids)))
                db.execute(delete(AppSettings).where(AppSettings.business_id.in_(created_biz_ids)))
                sup_ids = list(
                    db.scalars(select(Supplier.id).where(Supplier.business_id.in_(created_biz_ids))).all()
                )
                if sup_ids:
                    db.execute(delete(SupplierProduct).where(SupplierProduct.supplier_id.in_(sup_ids)))
                    db.execute(delete(Supplier).where(Supplier.id.in_(sup_ids)))
                db.execute(delete(Product).where(Product.business_id.in_(created_biz_ids)))
            if created_user_ids:
                db.execute(delete(UserSession).where(UserSession.user_id.in_(created_user_ids)))
                db.execute(delete(User).where(User.id.in_(created_user_ids)))
            if created_branch_ids:
                db.execute(delete(Branch).where(Branch.id.in_(created_branch_ids)))
            if created_biz_ids:
                db.execute(delete(WorkspaceBusiness).where(WorkspaceBusiness.id.in_(created_biz_ids)))
            db.commit()
