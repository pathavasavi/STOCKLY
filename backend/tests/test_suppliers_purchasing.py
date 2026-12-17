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
    MovementType,
    Product,
    PurchaseOrder,
    StockMovement,
    Supplier,
    User,
)
from app.services.inventory import apply_stock_movement
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def po_test_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"po_admin_{suffix}",
            "email": f"po_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "inv_mgr": {
            "username": f"po_inv_{suffix}",
            "email": f"po_inv_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "bm_mum": {
            "username": f"po_bm_mum_{suffix}",
            "email": f"po_bm_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "cashier_mum": {
            "username": f"po_cash_{suffix}",
            "email": f"po_cash_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
    }

    created_user_ids: list[int] = []
    created_product_ids: list[int] = []
    created_supplier_ids: list[int] = []
    created_po_ids: list[str] = []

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

        prod = Product(
            business_id=1,
            name=f"PO Test Cardigan {suffix}",
            sku=f"POT-CRD-{suffix.upper()}",
            barcode=f"890444{suffix}",
            category="Apparel",
            brand="Vantage",
            unit_of_measurement="pcs",
            cost_price=Decimal("1500.00"),
            selling_price=Decimal("2999.00"),
            tax_percentage=Decimal("12.00"),
            status="active",
        )
        db.add(prod)
        db.flush()
        created_product_ids.append(prod.id)

        # Low stock at Mumbai (3 <= reorder 20) to trigger suggestion
        apply_stock_movement(
            db,
            branch_id="br-mum",
            product_id=prod.id,
            quantity_change=3,
            movement_type=MovementType.OPENING_STOCK,
            user_id=accounts["admin"]["id"],
            reason="PO test initial low stock",
            minimum_stock_level=5,
            reorder_level=20,
        )
        db.commit()

    yield {
        "accounts": accounts,
        "suffix": suffix,
        "product_id": prod.id,
        "product_sku": prod.sku,
        "product_name": prod.name,
        "created_supplier_ids": created_supplier_ids,
        "created_po_ids": created_po_ids,
    }

    with SessionLocal() as db:
        for po_id in created_po_ids:
            po = db.get(PurchaseOrder, po_id)
            if po is not None:
                db.delete(po)
        for sid in created_supplier_ids:
            s = db.get(Supplier, sid)
            if s is not None:
                db.delete(s)
        db.flush()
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


def test_supplier_crud_and_duplicate_code_prevention(client: TestClient, po_test_env: dict):
    admin_headers = _headers(client, po_test_env["accounts"]["admin"])
    sfx = po_test_env["suffix"].upper()

    create_resp = client.post(
        "/api/suppliers",
        json={
            "code": f"SUP-TST-{sfx}",
            "name": f"Test Vendor {sfx}",
            "contact_person": "Asha Menon",
            "phone": "+91 99887 76655",
            "email": f"vendor.{sfx.lower()}@example.in",
            "address": "MIDC Mumbai 400093",
            "default_lead_time_days": 3,
            "status": "active",
            "products": [
                {
                    "product_id": po_test_env["product_id"],
                    "unit_cost": 1450.0,
                    "lead_time_days": 3,
                    "is_preferred": True,
                }
            ],
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    sup = create_resp.json()
    po_test_env["created_supplier_ids"].append(sup["id"])
    assert sup["code"] == f"SUP-TST-{sfx}"
    assert sup["products_count"] == 1

    # Duplicate code rejected (case-insensitive)
    dup_resp = client.post(
        "/api/suppliers",
        json={
            "code": f"sup-tst-{sfx.lower()}",
            "name": "Duplicate Vendor",
            "contact_person": "Duplicate Contact",
            "phone": "1234567",
            "email": "dup@example.in",
            "address": "Somewhere",
        },
        headers=admin_headers,
    )
    assert dup_resp.status_code == 409

    # Update & deactivate / activate
    upd = client.patch(
        f"/api/suppliers/{sup['id']}",
        json={"contact_person": "Asha Menon-Kulkarni"},
        headers=admin_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["contact_person"] == "Asha Menon-Kulkarni"

    deact = client.post(f"/api/suppliers/{sup['id']}/deactivate", headers=admin_headers)
    assert deact.status_code == 200
    assert deact.json()["status"] == "inactive"

    act = client.post(f"/api/suppliers/{sup['id']}/activate", headers=admin_headers)
    assert act.status_code == 200
    assert act.json()["status"] == "active"

    list_resp = client.get(f"/api/suppliers?search=SUP-TST-{sfx}", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    det_resp = client.get(f"/api/suppliers/{sup['id']}", headers=admin_headers)
    assert det_resp.status_code == 200
    assert len(det_resp.json()["supplied_products"]) == 1


def test_purchase_suggestions_and_incoming_po_deduction(
    client: TestClient, po_test_env: dict
):
    inv_headers = _headers(client, po_test_env["accounts"]["inv_mgr"])
    admin_headers = _headers(client, po_test_env["accounts"]["admin"])
    sku = po_test_env["product_sku"]
    sup_id = po_test_env["created_supplier_ids"][0]

    # Before PO: product at br-mum has stock 3 <= reorder 20, insufficient sales history -> fallback recommendation
    sug_before = client.get(
        "/api/purchase-orders/suggestions?branch_id=br-mum", headers=inv_headers
    )
    assert sug_before.status_code == 200
    matches = [s for s in sug_before.json()["items"] if s["sku"] == sku]
    assert len(matches) == 1
    assert matches[0]["basis_type"] == "reorder_level_fallback"
    assert matches[0]["preferred_supplier_id"] == sup_id
    suggested_qty = matches[0]["suggested_order_qty"]
    assert suggested_qty > 0

    # Create & submit PO covering the suggested quantity
    po_resp = client.post(
        "/api/purchase-orders",
        json={
            "supplier_id": sup_id,
            "branch_id": "br-mum",
            "submit_for_approval": True,
            "items": [
                {
                    "product_id": po_test_env["product_id"],
                    "sku": sku,
                    "product_name": po_test_env["product_name"],
                    "ordered_quantity": suggested_qty,
                    "unit_cost": 1450.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ],
        },
        headers=admin_headers,
    )
    assert po_resp.status_code == 201, po_resp.text
    po_id = po_resp.json()["id"]
    po_test_env["created_po_ids"].append(po_id)

    # After incoming PO is pending approval, product is no longer suggested
    sug_after = client.get(
        "/api/purchase-orders/suggestions?branch_id=br-mum", headers=inv_headers
    )
    assert sug_after.status_code == 200
    assert all(s["sku"] != sku for s in sug_after.json()["items"])


def test_po_lifecycle_partial_full_receiving_and_duplicate_prevention(
    client: TestClient, po_test_env: dict
):
    admin_headers = _headers(client, po_test_env["accounts"]["admin"])
    inv_headers = _headers(client, po_test_env["accounts"]["inv_mgr"])
    bm_headers = _headers(client, po_test_env["accounts"]["bm_mum"])
    cashier_headers = _headers(client, po_test_env["accounts"]["cashier_mum"])

    po_id = po_test_env["created_po_ids"][0]
    detail_before = client.get(f"/api/purchase-orders/{po_id}", headers=admin_headers).json()
    po_item_id = detail_before["items"][0]["id"]
    ordered_qty = detail_before["items"][0]["ordered_quantity"]

    # Branch Manager & Cashier cannot approve POs
    assert client.post(f"/api/purchase-orders/{po_id}/approve", headers=bm_headers).status_code == 403
    assert client.post(f"/api/purchase-orders/{po_id}/approve", headers=cashier_headers).status_code == 403

    # Cashier has zero PO/Supplier/Suggestion access
    assert client.get("/api/suppliers", headers=cashier_headers).status_code == 403
    assert client.get("/api/purchase-orders", headers=cashier_headers).status_code == 403
    assert client.get("/api/purchase-orders/suggestions", headers=cashier_headers).status_code == 403

    # Cannot receive before approval
    pre_rec = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        json={"items": [{"po_item_id": po_item_id, "quantity_received": 5}]},
        headers=inv_headers,
    )
    assert pre_rec.status_code == 400

    # Admin approves PO
    app_resp = client.post(f"/api/purchase-orders/{po_id}/approve", headers=admin_headers)
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "Approved"

    # Partial receive (10 units) with delivery_reference "CHL-PART-1"
    part_qty = 10
    rec1 = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        json={
            "delivery_reference": "CHL-PART-1",
            "notes": "First carton batch",
            "items": [{"po_item_id": po_item_id, "quantity_received": part_qty}],
        },
        headers=inv_headers,
    )
    assert rec1.status_code == 200, rec1.text
    assert rec1.json()["status"] == "Partially received"
    assert rec1.json()["items"][0]["received_quantity"] == part_qty

    # Duplicate delivery_reference rejected (409 Conflict) — stock must NOT duplicate
    dup_rec = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        json={
            "delivery_reference": "CHL-PART-1",
            "items": [{"po_item_id": po_item_id, "quantity_received": 5}],
        },
        headers=inv_headers,
    )
    assert dup_rec.status_code == 409

    # Over-receiving without permission rejected for Inventory Manager
    rem_qty = ordered_qty - part_qty
    over_rec = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        json={
            "delivery_reference": "CHL-OVER",
            "allow_over_receipt": True,
            "items": [{"po_item_id": po_item_id, "quantity_received": rem_qty + 5}],
        },
        headers=inv_headers,
    )
    assert over_rec.status_code == 403

    # Cannot cancel Partially received PO
    assert client.post(f"/api/purchase-orders/{po_id}/cancel", headers=admin_headers).status_code == 400

    # Full receive remaining quantity
    rec2 = client.post(
        f"/api/purchase-orders/{po_id}/receive",
        json={
            "delivery_reference": "CHL-FINAL-2",
            "items": [{"po_item_id": po_item_id, "quantity_received": rem_qty}],
        },
        headers=inv_headers,
    )
    assert rec2.status_code == 200
    assert rec2.json()["status"] == "Received"
    assert rec2.json()["items"][0]["remaining_quantity"] == 0

    # Verify inventory updated (3 opening + ordered_qty received) and PURCHASE_RECEIVED movements exist
    inv_check = client.get(
        f"/api/products/lookup/barcode/890444{po_test_env['suffix']}?branch_id=br-mum",
        headers=inv_headers,
    )
    assert inv_check.json()["branch_stock"] == 3 + ordered_qty

    mv_check = client.get(
        f"/api/inventory/movements?branch_id=br-mum&product_id={po_test_env['product_id']}&movement_type=purchase_received",
        headers=inv_headers,
    )
    assert mv_check.status_code == 200
    assert mv_check.json()["total"] == 2


def test_draft_po_edit_cancel_and_branch_restrictions(
    client: TestClient, po_test_env: dict
):
    bm_headers = _headers(client, po_test_env["accounts"]["bm_mum"])
    sup_id = po_test_env["created_supplier_ids"][0]
    sku = po_test_env["product_sku"]

    # Branch manager CANNOT create PO for another branch (br-del)
    cross_br = client.post(
        "/api/purchase-orders",
        json={
            "supplier_id": sup_id,
            "branch_id": "br-del",
            "items": [
                {
                    "product_id": po_test_env["product_id"],
                    "sku": sku,
                    "product_name": po_test_env["product_name"],
                    "ordered_quantity": 5,
                    "unit_cost": 1450.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ],
        },
        headers=bm_headers,
    )
    assert cross_br.status_code == 403

    # Branch manager creates Draft PO for br-mum
    draft_resp = client.post(
        "/api/purchase-orders",
        json={
            "supplier_id": sup_id,
            "branch_id": "br-mum",
            "discount_amount": 100.0,
            "items": [
                {
                    "product_id": po_test_env["product_id"],
                    "sku": sku,
                    "product_name": po_test_env["product_name"],
                    "ordered_quantity": 4,
                    "unit_cost": 1500.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ],
        },
        headers=bm_headers,
    )
    assert draft_resp.status_code == 201
    draft_po = draft_resp.json()
    po_test_env["created_po_ids"].append(draft_po["id"])
    # Branch manager cannot inspect PO financial totals or line unit_cost
    assert draft_po["subtotal_amount"] is None
    assert draft_po["tax_amount"] is None
    assert draft_po["total_amount"] is None
    assert draft_po["items"][0]["unit_cost"] is None

    # Owner sees exact computed PO totals (4 * 1500 = 6000; discount 100 -> 5900 + 12% tax 708 = 6608)
    admin_headers = _headers(client, po_test_env["accounts"]["admin"])
    owner_po = client.get(f"/api/purchase-orders/{draft_po['id']}", headers=admin_headers)
    assert owner_po.status_code == 200
    assert owner_po.json()["subtotal_amount"] == 6000.0
    assert owner_po.json()["tax_amount"] == 708.0
    assert owner_po.json()["total_amount"] == 6608.0

    # Edit draft PO quantity -> 6
    edit_resp = client.patch(
        f"/api/purchase-orders/{draft_po['id']}",
        json={
            "items": [
                {
                    "product_id": po_test_env["product_id"],
                    "sku": sku,
                    "product_name": po_test_env["product_name"],
                    "ordered_quantity": 6,
                    "unit_cost": 1500.0,
                    "tax_percentage": 12.0,
                    "discount_amount": 0.0,
                }
            ]
        },
        headers=bm_headers,
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["quantity"] == 6

    # Cancel draft PO
    cancel_resp = client.post(
        f"/api/purchase-orders/{draft_po['id']}/cancel", headers=bm_headers
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "Cancelled"
