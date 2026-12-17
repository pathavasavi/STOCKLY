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
    Branch,
    BranchInventory,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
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


def test_overview_live_low_stock_and_manager_scope_redaction(client: TestClient):
    seed(
        admin_password=f"Adm!n-{secrets.token_urlsafe(8)}",
        staff_password=f"St@ff-{secrets.token_urlsafe(8)}",
        reset_passwords=False,
    )
    suffix = secrets.token_hex(4)
    pwd = f"OvLive!-{secrets.token_urlsafe(8)}"

    biz_id: int | None = None
    branch_ids: list[str] = []
    user_ids: list[int] = []
    product_ids: list[int] = []
    supplier_ids: list[int] = []

    try:
        with SessionLocal() as db:
            biz = WorkspaceBusiness(
                business_name=f"Overview Live Biz {suffix}",
                trade_name=f"Overview Live Biz {suffix}",
                registration_number=f"CIN-OV-{suffix.upper()}",
                business_category="Supermarket",
                registered_address="10 MG Road, Pune",
                contact_phone="9876543210",
                contact_email=f"owner_ov_{suffix}@example.com",
                challenge_code="OV-1001",
                verification_status="Approved",
            )
            db.add(biz)
            db.flush()
            biz_id = biz.id

            b1 = Branch(
                id=f"ov-b1-{suffix}",
                code=f"OV1-{suffix[:4].upper()}",
                name="Overview Branch One",
                city="Pune",
                region="West",
                manager_name="Mgr One",
                sqft=3000,
                staff_count=8,
                status="Optimal",
                inventory_value=0,
                sku_count=0,
                monthly_target=50000,
                sales_share=50,
                gross_margin_pct=20,
                growth_pct=0,
                avg_order_value=300,
                business_id=biz.id,
                verification_status="Approved",
                is_active=True,
            )
            b2 = Branch(
                id=f"ov-b2-{suffix}",
                code=f"OV2-{suffix[:4].upper()}",
                name="Overview Branch Two",
                city="Nashik",
                region="West",
                manager_name="Mgr Two",
                sqft=2500,
                staff_count=6,
                status="Optimal",
                inventory_value=0,
                sku_count=0,
                monthly_target=40000,
                sales_share=50,
                gross_margin_pct=20,
                growth_pct=0,
                avg_order_value=300,
                business_id=biz.id,
                verification_status="Approved",
                is_active=True,
            )
            db.add_all([b1, b2])
            db.flush()
            branch_ids = [b1.id, b2.id]

            owner = User(
                username=f"ov_owner_{suffix}",
                email=f"owner_ov_{suffix}@example.com",
                full_name="Owner Ov",
                password_hash=hash_password(pwd),
                role=Role.OWNER_ADMIN.value,
                business_id=biz.id,
                branch_id=None,
                is_active=True,
            )
            mgr1 = User(
                username=f"ov_mgr1_{suffix}",
                email=f"mgr1_ov_{suffix}@example.com",
                full_name="Mgr One",
                password_hash=hash_password(pwd),
                role=Role.BRANCH_MANAGER.value,
                business_id=biz.id,
                branch_id=b1.id,
                is_active=True,
            )
            db.add_all([owner, mgr1])
            db.flush()
            user_ids = [owner.id, mgr1.id]

            sup = Supplier(
                code=f"SUP-{suffix[:5].upper()}",
                name=f"Live Vendor {suffix}",
                contact_person="Vendor Rep",
                phone="9000011111",
                email=f"vendor_{suffix}@example.com",
                address="Pune Market",
                default_lead_time_days=3,
                status="active",
                business_id=biz.id,
            )
            db.add(sup)
            db.flush()
            supplier_ids = [sup.id]

            p_zero = Product(
                name=f"Zero Stock Item {suffix}",
                sku=f"OV-Z-{suffix}",
                barcode=f"8991{suffix[:6]}",
                category="Groceries",
                brand="Aisle",
                unit_of_measurement="Unit",
                cost_price=120.0,
                selling_price=180.0,
                tax_percentage=5.0,
                status="active",
                business_id=biz.id,
            )
            p_low = Product(
                name=f"Low Stock Item {suffix}",
                sku=f"OV-L-{suffix}",
                barcode=f"8992{suffix[:6]}",
                category="Beverages",
                brand="Aisle",
                unit_of_measurement="Bottle",
                cost_price=60.0,
                selling_price=95.0,
                tax_percentage=12.0,
                status="active",
                business_id=biz.id,
            )
            db.add_all([p_zero, p_low])
            db.flush()
            product_ids = [p_zero.id, p_low.id]

            db.add(
                SupplierProduct(
                    supplier_id=sup.id,
                    product_id=p_zero.id,
                    unit_cost=115.0,
                    lead_time_days=3,
                    is_preferred=True,
                )
            )
            db.add_all(
                [
                    BranchInventory(
                        branch_id=b1.id,
                        product_id=p_zero.id,
                        available_quantity=0,
                        minimum_stock_level=5,
                        reorder_level=10,
                    ),
                    BranchInventory(
                        branch_id=b2.id,
                        product_id=p_low.id,
                        available_quantity=4,
                        minimum_stock_level=5,
                        reorder_level=10,
                    ),
                ]
            )
            db.commit()

        owner_headers = _login_headers(client, f"ov_owner_{suffix}", pwd)
        mgr_headers = _login_headers(client, f"ov_mgr1_{suffix}", pwd)

        # Owner sees out_of_stock in Branch 1 and low_stock in Branch 2 with cost_price intact
        out_owner = client.get(
            "/api/inventory?stock_state=out_of_stock&page=1&page_size=50",
            headers=owner_headers,
        )
        assert out_owner.status_code == 200
        out_skus = {i["sku"]: i for i in out_owner.json()["items"]}
        assert f"OV-Z-{suffix}" in out_skus
        assert out_skus[f"OV-Z-{suffix}"]["cost_price"] == 120.0

        low_owner = client.get(
            "/api/inventory?stock_state=low_stock&page=1&page_size=50",
            headers=owner_headers,
        )
        assert low_owner.status_code == 200
        low_skus = {i["sku"]: i for i in low_owner.json()["items"]}
        assert f"OV-L-{suffix}" in low_skus

        # Owner suggestions include preferred supplier and unit cost
        sug_owner = client.get(
            "/api/purchase-orders/suggestions", headers=owner_headers
        )
        assert sug_owner.status_code == 200
        sug_map = {i["sku"]: i for i in sug_owner.json()["items"]}
        assert f"OV-Z-{suffix}" in sug_map
        assert sug_map[f"OV-Z-{suffix}"]["preferred_supplier_name"] == f"Live Vendor {suffix}"
        assert sug_map[f"OV-Z-{suffix}"]["unit_cost"] == 115.0

        # Branch 1 Manager sees only Branch 1 out-of-stock, NOT Branch 2, and NO cost fields
        out_mgr = client.get(
            "/api/inventory?stock_state=out_of_stock&page=1&page_size=50",
            headers=mgr_headers,
        )
        assert out_mgr.status_code == 200
        mgr_out_items = out_mgr.json()["items"]
        assert all(i["branch_id"] == branch_ids[0] for i in mgr_out_items)
        assert all(i["cost_price"] is None and i["stock_value"] is None for i in mgr_out_items)

        low_mgr = client.get(
            "/api/inventory?stock_state=low_stock&page=1&page_size=50",
            headers=mgr_headers,
        )
        assert low_mgr.status_code == 200
        assert all(i["branch_id"] == branch_ids[0] for i in low_mgr.json()["items"])
        assert f"OV-L-{suffix}" not in [i["sku"] for i in low_mgr.json()["items"]]

        sug_mgr = client.get(
            "/api/purchase-orders/suggestions", headers=mgr_headers
        )
        assert sug_mgr.status_code == 200
        sug_mgr_items = sug_mgr.json()["items"]
        assert all(i["branch_id"] == branch_ids[0] for i in sug_mgr_items)
        assert all(
            i["unit_cost"] is None and i["estimated_purchase_cost"] is None
            for i in sug_mgr_items
        )

        # Branch Manager drafting a PO from Overview suggestion works without passing unit_cost
        # and returns redacted cost fields
        po_resp = client.post(
            "/api/purchase-orders",
            headers=mgr_headers,
            json={
                "supplier_id": supplier_ids[0],
                "supplier": f"Live Vendor {suffix}",
                "branch_id": branch_ids[0],
                "source": "Low Stock",
                "submit_for_approval": False,
                "items": [
                    {
                        "product_id": product_ids[0],
                        "sku": f"OV-Z-{suffix}",
                        "product_name": f"Zero Stock Item {suffix}",
                        "ordered_quantity": 20,
                        "tax_percentage": 12,
                        "discount_amount": 0,
                    }
                ],
            },
        )
        assert po_resp.status_code == 201, po_resp.text
        po_data = po_resp.json()
        assert po_data["total_cost"] is None
        assert po_data["total_amount"] is None
        assert po_data["items"][0]["unit_cost"] is None

    finally:
        with SessionLocal() as db:
            if branch_ids:
                po_ids_q = db.scalars(
                    select(PurchaseOrder.id).where(PurchaseOrder.branch_id.in_(branch_ids))
                ).all()
                if po_ids_q:
                    db.execute(
                        delete(PurchaseOrderItem).where(
                            PurchaseOrderItem.purchase_order_id.in_(po_ids_q)
                        )
                    )
                    db.execute(delete(PurchaseOrder).where(PurchaseOrder.id.in_(po_ids_q)))
                db.execute(delete(StockMovement).where(StockMovement.branch_id.in_(branch_ids)))
                db.execute(delete(BranchInventory).where(BranchInventory.branch_id.in_(branch_ids)))
            if supplier_ids:
                db.execute(delete(SupplierProduct).where(SupplierProduct.supplier_id.in_(supplier_ids)))
                db.execute(delete(Supplier).where(Supplier.id.in_(supplier_ids)))
            if product_ids:
                db.execute(delete(Product).where(Product.id.in_(product_ids)))
            if user_ids:
                db.execute(delete(UserSession).where(UserSession.user_id.in_(user_ids)))
                db.execute(delete(User).where(User.id.in_(user_ids)))
            if branch_ids:
                db.execute(delete(Branch).where(Branch.id.in_(branch_ids)))
            if biz_id is not None:
                db.execute(delete(WorkspaceBusiness).where(WorkspaceBusiness.id == biz_id))
            db.commit()
