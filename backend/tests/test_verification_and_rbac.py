import base64
from pathlib import Path
import secrets
import struct
import sys
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.rbac import Role
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.main import app
from app.models.entities import (
    Branch,
    User,
    VerificationDocument,
    WorkspaceBusiness,
)
from seed_dev import seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def _make_png_b64(width: int, height: int, *, mode: str = "checker", brightness_shift: int = 0) -> str:
    """Create a real valid 8-bit RGB PNG encoded as base64 in pure Python."""
    rows = []
    for y in range(height):
        row = bytearray([0])  # filter type 0
        for x in range(width):
            nx = x / max(1, width - 1)
            ny = y / max(1, height - 1)
            if mode == "blank":
                r = g = b = 220
            elif mode == "stripes":
                # Distinct diagonal/horizontal pattern (unrelated to gradient_block)
                band = int((nx * 6 + ny * 2)) % 2
                r = 210 if band == 0 else 40
                g = 60 if band == 0 else 190
                b = 240 if band == 0 else 75
            else:
                # High-contrast storefront-like banner + doorway blocks
                if ny < 0.35:
                    r = 40 if int(nx * 10) % 2 == 0 else 235
                    g = 55 if int(nx * 10) % 2 == 0 else 210
                    b = 180
                elif nx < 0.5:
                    r, g, b = 220, 140, 70
                else:
                    r, g, b = 30, 45, 90
            r = max(0, min(255, r + brightness_shift))
            g = max(0, min(255, g + brightness_shift))
            b = max(0, min(255, b + brightness_shift))
            row.extend((r, g, b))
        rows.append(bytes(row))

    raw_data = b"".join(rows)

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw_data))
        + _chunk(b"IEND", b"")
    )
    return base64.b64encode(png_bytes).decode("ascii")


@pytest.fixture(scope="module")
def ver_env() -> dict:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    rev_username = f"ver_rev_{suffix}"
    rev_pwd = f"Rev!ew-{secrets.token_urlsafe(8)}"
    bm_username = f"ver_bm_{suffix}"

    created_user_ids: list[int] = []
    created_biz_ids: list[int] = []
    created_branch_ids: list[str] = []

    with SessionLocal() as db:
        rev = User(
            username=rev_username,
            email=f"{rev_username}@aislepilot.in",
            full_name="Verification QA Reviewer",
            password_hash=hash_password(rev_pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=None,
            is_active=True,
        )
        bm = User(
            username=bm_username,
            email=f"{bm_username}@aislepilot.in",
            full_name="Mumbai Manager",
            password_hash=hash_password(staff_pwd),
            role=Role.BRANCH_MANAGER,
            branch_id="br-mum",
            business_id=1,
            is_active=True,
        )
        owner1_uname = f"ver_own1_{suffix}"
        owner1 = User(
            username=owner1_uname,
            email=f"{owner1_uname}@aislepilot.in",
            full_name="Business 1 Owner",
            password_hash=hash_password(staff_pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=1,
            is_active=True,
        )
        cashier_uname = f"ver_cash_{suffix}"
        cashier = User(
            username=cashier_uname,
            email=f"{cashier_uname}@aislepilot.in",
            full_name="Mumbai Cashier",
            password_hash=hash_password(staff_pwd),
            role=Role.CASHIER,
            branch_id="br-mum",
            business_id=1,
            is_active=True,
        )
        db.add_all([rev, bm, owner1, cashier])
        db.flush()
        created_user_ids.extend([rev.id, bm.id, owner1.id, cashier.id])
        db.commit()

    yield {
        "suffix": suffix,
        "reviewer": {"username": rev_username, "password": rev_pwd},
        "bm_mum": {"username": bm_username, "password": staff_pwd},
        "owner1": {"username": owner1_uname, "password": staff_pwd},
        "cashier_mum": {"username": cashier_uname, "password": staff_pwd},
        "created_user_ids": created_user_ids,
        "created_biz_ids": created_biz_ids,
        "created_branch_ids": created_branch_ids,
    }

    with SessionLocal() as db:
        for bid in created_biz_ids:
            docs = db.scalars(
                select(VerificationDocument).where(VerificationDocument.business_id == bid)
            ).all()
            for d in docs:
                p = Path(d.storage_path)
                if p.is_file():
                    p.unlink()
            biz = db.get(WorkspaceBusiness, bid)
            if biz is not None:
                db.delete(biz)
        db.flush()
        for uid in created_user_ids:
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
        db.commit()


def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": username, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_workspace_registration_duplicate_detection_and_approval_flow(
    client: TestClient, ver_env: dict
):
    suffix = ver_env["suffix"]
    rev_headers = _headers(
        client, ver_env["reviewer"]["username"], ver_env["reviewer"]["password"]
    )
    bm_headers = _headers(
        client, ver_env["bm_mum"]["username"], ver_env["bm_mum"]["password"]
    )

    ch_resp = client.get("/api/auth/registration-challenge")
    assert ch_resp.status_code == 200
    challenge_code = ch_resp.json()["challenge_code"]

    storefront_img = _make_png_b64(360, 260, mode="storefront")
    # Same image resized & brightness-shifted (simulates resized/edited duplicate!)
    storefront_resized = _make_png_b64(240, 180, mode="storefront", brightness_shift=14)
    interior_img = _make_png_b64(360, 260, mode="stripes")
    blank_proof = _make_png_b64(180, 140, mode="blank")

    owner_username = f"owner_{suffix}"
    owner_pwd = f"Own!r-{secrets.token_urlsafe(8)}"

    reg_resp = client.post(
        "/api/auth/register-workspace",
        json={
            "full_name": "Anika Verma",
            "username": owner_username,
            "email": f"{owner_username}@retail.in",
            "password": owner_pwd,
            "business_name": f"Verma Lifestyle Pvt Ltd {suffix}",
            "trade_name": f"Verma Mart {suffix}",
            "registration_number": f"GSTIN-{suffix.upper()}",
            "business_category": "Apparel & Gifts",
            "registered_address": "12 Link Road, Bandra West, Mumbai 400050",
            "contact_phone": "+91 98201 11223",
            "challenge_code": challenge_code,
            "business_proof": {
                "doc_type": "business_proof",
                "file_name": "gst_cert.png",
                "mime_type": "image/png",
                "file_base64": interior_img,
            },
            "branches": [
                {
                    "code": f"VRM-{suffix[:4].upper()}",
                    "name": "Verma Bandra Flagship",
                    "city": "Bandra West, Mumbai",
                    "region": "West",
                    "street_address": "14 Hill Road, Bandra West, Mumbai",
                    "monthly_target": 3200000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "bandra_front.png",
                        "mime_type": "image/png",
                        "file_base64": storefront_img,
                        "challenge_code_confirmed": True,
                    },
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "bandra_inside.png",
                        "mime_type": "image/png",
                        "file_base64": interior_img,
                    },
                    "address_proof": {
                        "doc_type": "branch_address_proof",
                        "file_name": "lease_1.png",
                        "mime_type": "image/png",
                        "file_base64": blank_proof,
                    },
                },
                {
                    "code": f"VRP-{suffix[:4].upper()}",
                    "name": "Verma Pune Studio",
                    "city": "Koregaon Park, Pune",
                    "region": "West",
                    "street_address": "8 Lane 7, Koregaon Park, Pune",
                    "monthly_target": 2400000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "pune_resized_dup.png",
                        "mime_type": "image/png",
                        "file_base64": storefront_resized,
                        "challenge_code_confirmed": True,
                    },
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "pune_inside.png",
                        "mime_type": "image/png",
                        "file_base64": interior_img,
                    },
                    "address_proof": {
                        "doc_type": "branch_address_proof",
                        "file_name": "lease_2.png",
                        "mime_type": "image/png",
                        "file_base64": blank_proof,
                    },
                },
            ],
        },
    )
    assert reg_resp.status_code == 201, reg_resp.text
    biz = reg_resp.json()
    biz_id = biz["id"]
    ver_env["created_biz_ids"].append(biz_id)
    ver_env["created_user_ids"].append(biz["owner_user_id"])

    assert biz["verification_status"] == "Pending"
    assert len(biz["branches"]) == 2
    assert biz["branches"][0]["is_active"] is False

    # Perceptual duplicate / cross-branch reuse flagged on Branch 2 resized storefront photo!
    br2_storefront = [
        d for d in biz["branches"][1]["documents"] if d["doc_type"] == "branch_storefront"
    ][0]
    assert br2_storefront["is_suspicious"] is True
    assert br2_storefront["duplicate_status"] in ("Perceptual Match", "Cross-Branch Reuse")
    assert "Demo verification check" in (br2_storefront["ai_check_summary"] or "")

    # Owner signs in while Pending: CANNOT access operational endpoints before approval
    owner_headers = _headers(client, owner_username, owner_pwd)
    me_resp = client.get("/api/auth/me", headers=owner_headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["workspace_status"] == "Pending"
    assert me_resp.json()["allowed_sections"] == ["verification-onboarding"]

    assert client.get("/api/dashboard/summary", headers=owner_headers).status_code == 403
    assert client.get("/api/products", headers=owner_headers).status_code == 403
    assert client.get("/api/users", headers=owner_headers).status_code == 403
    assert client.get("/api/verification/queue", headers=owner_headers).status_code == 403

    # Branch Manager CANNOT access verification queue OR proof files!
    doc_id = biz["business_documents"][0]["id"]
    assert client.get("/api/verification/queue", headers=bm_headers).status_code == 403
    assert (
        client.get(f"/api/verification/documents/{doc_id}/file", headers=bm_headers).status_code
        == 403
    )

    # Reviewer sees pending submission and requests resubmission first
    queue = client.get("/api/verification/queue?status=Pending", headers=rev_headers)
    assert queue.status_code == 200
    assert any(b["id"] == biz_id for b in queue.json())

    resub_review = client.post(
        f"/api/verification/businesses/{biz_id}/review",
        headers=rev_headers,
        json={
            "decision": "Resubmission required",
            "notes": "Branch 2 storefront matched Branch 1 resized photo. Upload distinct storefront.",
        },
    )
    assert resub_review.status_code == 200
    assert resub_review.json()["verification_status"] == "Resubmission required"

    # Owner uploads distinct fresh photo and resubmits
    br2_id = biz["branches"][1]["id"]
    distinct_img = _make_png_b64(380, 280, mode="stripes", brightness_shift=20)
    resub = client.post(
        "/api/verification/my-workspace/resubmit",
        headers=owner_headers,
        json={
            "branch_id": br2_id,
            "storefront_photo": {
                "doc_type": "branch_storefront",
                "file_name": "pune_distinct.png",
                "mime_type": "image/png",
                "file_base64": distinct_img,
                "challenge_code_confirmed": True,
            },
        },
    )
    assert resub.status_code == 200
    assert resub.json()["verification_status"] == "Pending"

    # Reviewer approves workspace
    approve = client.post(
        f"/api/verification/businesses/{biz_id}/review",
        headers=rev_headers,
        json={"decision": "Approved", "notes": "Verified business & distinct storefronts"},
    )
    assert approve.status_code == 200
    app_data = approve.json()
    assert app_data["verification_status"] == "Approved"
    assert all(br["verification_status"] == "Approved" and br["is_active"] for br in app_data["branches"])
    assert all(br["verified_storefront_doc_id"] is not None for br in app_data["branches"])

    # Owner profile now unlocks full workspace features & branch rankings!
    me_after = client.get("/api/auth/me", headers=owner_headers).json()
    assert me_after["workspace_status"] == "Approved"
    assert "overview" in me_after["allowed_sections"]
    assert client.get("/api/dashboard/summary", headers=owner_headers).status_code == 200

    # Visual Branch Rankings omit revenue/profit numbers & provide verified photo URL
    ranks = client.get("/api/branches/rankings?date_range=30d", headers=owner_headers)
    assert ranks.status_code == 200
    rank_items = ranks.json()["items"]
    assert len(rank_items) == 2
    for item in rank_items:
        assert "net_sales" not in item
        assert "revenue" not in item
        assert "gross_profit" not in item
        assert item["photo_url"] == f"/api/branches/{item['branch_id']}/photo"
        assert item["can_open_details"] is True

    # Invite a Branch Manager for Bandra branch
    mgr_uname = f"ver_mgr_{suffix}"
    inv_mgr_resp = client.post(
        "/api/users",
        headers=owner_headers,
        json={
            "username": mgr_uname,
            "email": f"{mgr_uname}@retail.in",
            "full_name": "Bandra Store Manager",
            "password": "StoreMgr!Password1",
            "role": "branch_manager",
            "branch_id": biz["branches"][0]["id"],
        },
    )
    assert inv_mgr_resp.status_code == 201, inv_mgr_resp.text
    ver_env["created_user_ids"].append(inv_mgr_resp.json()["id"])

    mgr_hdrs = _headers(client, mgr_uname, "StoreMgr!Password1")
    mgr_ranks = client.get("/api/branches/rankings?date_range=30d", headers=mgr_hdrs).json()["items"]
    assert len(mgr_ranks) == 2
    by_br = {r["branch_id"]: r for r in mgr_ranks}
    assert by_br[biz["branches"][0]["id"]]["can_open_details"] is True
    assert by_br[br2_id]["can_open_details"] is False
    assert client.get(f"/api/verification/documents/{doc_id}/file", headers=mgr_hdrs).status_code == 403

    # --- Multi-Business Isolation: Owner B (biz_id != 1) CANNOT see Business 1 data ---
    owner1_hdrs = _headers(
        client, ver_env["owner1"]["username"], ver_env["owner1"]["password"]
    )
    # Owner 1 has seeded Business 1 branches, orders, and inventory
    own1_branches = client.get("/api/branches", headers=owner1_hdrs)
    assert own1_branches.status_code == 200
    assert any(b["id"] == "br-mum" for b in own1_branches.json())
    assert all(b["business_id"] == 1 for b in own1_branches.json())
    own1_sum = client.get("/api/analytics/summary?date_range=30d", headers=owner1_hdrs)
    assert own1_sum.status_code == 200
    assert own1_sum.json()["current"]["gross_profit"] is not None

    # Owner B has 0 sales/inventory/forecasts/POs from Business 1 when querying "all"
    own2_sum = client.get("/api/analytics/summary?date_range=30d", headers=owner_headers)
    assert own2_sum.status_code == 200
    assert own2_sum.json()["current"]["total_orders"] == 0
    assert own2_sum.json()["current"]["net_sales"] == 0.0
    assert own2_sum.json()["inventory"]["active_skus"] == 0

    own2_inv = client.get("/api/inventory", headers=owner_headers)
    assert own2_inv.status_code == 200
    assert own2_inv.json()["items"] == []

    own2_cons = client.get("/api/inventory/consolidated", headers=owner_headers)
    assert own2_cons.status_code == 200
    assert own2_cons.json()["items"] == []

    own2_fc = client.get("/api/forecasting/products", headers=owner_headers)
    assert own2_fc.status_code == 200
    assert own2_fc.json()["items"] == []

    own2_fest = client.get("/api/festivals/alerts", headers=owner_headers)
    assert own2_fest.status_code == 200
    assert own2_fest.json()["items"] == []

    own2_pos = client.get("/api/purchase-orders", headers=owner_headers)
    assert own2_pos.status_code == 200
    assert own2_pos.json()["items"] if isinstance(own2_pos.json(), dict) else own2_pos.json() == []

    # Owner B directly targeting Business 1 branch `br-mum` is rejected with 403
    for blocked_url in (
        "/api/analytics/summary?branch_id=br-mum",
        "/api/inventory?branch_id=br-mum",
        "/api/forecasting/products?branch_id=br-mum",
        "/api/purchase-orders?branch_id=br-mum",
    ):
        assert client.get(blocked_url, headers=owner_headers).status_code == 403


def test_branch_manager_cost_profit_redaction_and_cashier_multi_rate_gst(
    client: TestClient, ver_env: dict
):
    from app.db.session import SessionLocal
    from app.models.entities import BranchInventory, PosBill, PosBillItem, Product, StockMovement
    from sqlalchemy import delete, select

    bm_hdrs = _headers(
        client, ver_env["bm_mum"]["username"], ver_env["bm_mum"]["password"]
    )
    owner1_hdrs = _headers(
        client, ver_env["owner1"]["username"], ver_env["owner1"]["password"]
    )
    cashier_hdrs = _headers(
        client, ver_env["cashier_mum"]["username"], ver_env["cashier_mum"]["password"]
    )

    # 1. Branch Manager financial redaction across analytics, inventory, forecasting, festivals, suppliers, POs
    inv_ov = client.get("/api/inventory/overview", headers=bm_hdrs)
    assert inv_ov.status_code == 200
    assert inv_ov.json()["inventory_value"] is None

    inv_list = client.get("/api/inventory", headers=bm_hdrs)
    assert inv_list.status_code == 200
    assert inv_list.json()["summary"]["total_stock_value"] is None
    for row in inv_list.json()["items"]:
        assert row["cost_price"] is None
        assert row["stock_value"] is None

    fc = client.get("/api/forecasting/products", headers=bm_hdrs)
    assert fc.status_code == 200
    for item in fc.json()["items"]:
        assert item["unit_cost"] is None
        assert item["estimated_purchase_cost"] is None

    fest = client.get("/api/festivals/alerts", headers=bm_hdrs)
    assert fest.status_code == 200
    assert fest.json()["total_estimated_cost"] is None
    for s in fest.json()["summaries"]:
        assert s["estimated_purchase_cost"] is None

    sugs = client.get("/api/purchase-orders/suggestions", headers=bm_hdrs)
    assert sugs.status_code == 200
    for sug in sugs.json()["items"]:
        assert sug["unit_cost"] is None
        assert sug["estimated_purchase_cost"] is None

    sups = client.get("/api/suppliers", headers=bm_hdrs)
    assert sups.status_code == 200
    assert len(sups.json()["items"]) >= 1
    first_sup_id = sups.json()["items"][0]["id"]
    for sup in sups.json()["items"]:
        assert sup["total_purchases_amount"] is None

    sup_detail = client.get(f"/api/suppliers/{first_sup_id}", headers=bm_hdrs)
    assert sup_detail.status_code == 200
    assert sup_detail.json()["total_purchases_amount"] is None
    for sp in sup_detail.json()["supplied_products"]:
        assert sp["unit_cost"] is None
    for hist in sup_detail.json()["purchase_history"]:
        assert hist["total_amount"] is None

    pos_list = client.get("/api/purchase-orders", headers=bm_hdrs)
    assert pos_list.status_code == 200
    for po in pos_list.json():
        assert po["total_cost"] is None
        assert po["subtotal_amount"] is None
        assert po["tax_amount"] is None
        assert po["discount_amount"] is None
        assert po["total_amount"] is None

    # Manager retains access to assigned branch rankings
    bm_ranks = client.get("/api/branches/rankings?date_range=30d", headers=bm_hdrs)
    assert bm_ranks.status_code == 200
    assert any(r["branch_id"] == "br-mum" and r["can_open_details"] for r in bm_ranks.json()["items"])

    # 2. Cashier multi-rate GST accuracy (5% + 18% items billed together)
    suffix = ver_env["suffix"]
    sku_5 = f"TAX5-{suffix[:5].upper()}"
    sku_18 = f"TAX18-{suffix[:5].upper()}"
    created_prod_ids: list[int] = []
    created_bill_ids: list[int] = []

    try:
        for sku, price, tax_pct in ((sku_5, 200.0, 5.0), (sku_18, 500.0, 18.0)):
            pr = client.post(
                "/api/products",
                headers=owner1_hdrs,
                json={
                    "name": f"Tax Test {sku}",
                    "sku": sku,
                    "barcode": f"89099{sku}",
                    "category": "Groceries",
                    "brand": "AisleTest",
                    "unit_of_measurement": "pcs",
                    "cost_price": 100.0,
                    "selling_price": price,
                    "tax_percentage": tax_pct,
                    "status": "active",
                    "initial_stock": {"br-mum": 25},
                    "minimum_stock_level": 5,
                    "reorder_level": 10,
                },
            )
            assert pr.status_code == 201, pr.text
            created_prod_ids.append(pr.json()["id"])

        # Lookup exposes exact tax_percentage to Cashier POS without exposing cost_price
        lk_5 = client.get(f"/api/products/lookup/barcode/89099{sku_5}?branch_id=br-mum", headers=cashier_hdrs)
        lk_18 = client.get(f"/api/products/lookup/barcode/89099{sku_18}?branch_id=br-mum", headers=cashier_hdrs)
        assert lk_5.status_code == 200 and lk_5.json()["tax_percentage"] == 5.0
        assert lk_5.json()["cost_price"] is None
        assert lk_18.status_code == 200 and lk_18.json()["tax_percentage"] == 18.0

        # Cashier submits POS bill: 200 @ 5% (= 10) + 500 @ 18% (= 90) -> tax 100, total 800
        bill_resp = client.post(
            "/api/pos/bills",
            headers=cashier_hdrs,
            json={
                "branch_id": "br-mum",
                "customer_name": "GST Check Customer",
                "payment_method": "UPI",
                "idempotency_key": f"vr-gst-{secrets.token_hex(6)}",
                "items": [
                    {"sku": sku_5, "product_name": f"Tax Test {sku_5}", "quantity": 1, "unit_price": 200.0},
                    {"sku": sku_18, "product_name": f"Tax Test {sku_18}", "quantity": 1, "unit_price": 500.0},
                ],
            },
        )
        assert bill_resp.status_code == 201, bill_resp.text
        bill = bill_resp.json()
        created_bill_ids.append(bill["id"])
        assert bill["subtotal"] == 700.0
        assert bill["tax_amount"] == 100.0
        assert bill["total_amount"] == 800.0
    finally:
        with SessionLocal() as db:
            if created_bill_ids:
                db.execute(delete(PosBillItem).where(PosBillItem.bill_id.in_(created_bill_ids)))
                db.execute(delete(PosBill).where(PosBill.id.in_(created_bill_ids)))
            if created_prod_ids:
                db.execute(delete(StockMovement).where(StockMovement.product_id.in_(created_prod_ids)))
                db.execute(delete(BranchInventory).where(BranchInventory.product_id.in_(created_prod_ids)))
                db.execute(delete(Product).where(Product.id.in_(created_prod_ids)))
            db.commit()


def test_workspace_registration_without_branch_photos_and_business_proof_only(
    client: TestClient, ver_env: dict
) -> None:
    suffix = secrets.token_hex(4)
    rev_headers = _headers(
        client, ver_env["reviewer"]["username"], ver_env["reviewer"]["password"]
    )
    bm_headers = _headers(
        client, ver_env["bm_mum"]["username"], ver_env["bm_mum"]["password"]
    )

    biz_proof_img = _make_png_b64(360, 260, mode="stripes", brightness_shift=5)
    owner_username = f"nophoto_owner_{suffix}"
    owner_pwd = f"NoPh!-{secrets.token_urlsafe(8)}"

    # Missing business_proof must still be rejected with 422
    missing_proof_resp = client.post(
        "/api/auth/register-workspace",
        json={
            "full_name": "Missing Proof Owner",
            "username": f"miss_{suffix}",
            "email": f"miss_{suffix}@retail.in",
            "password": owner_pwd,
            "business_name": f"Missing Proof Retail {suffix}",
            "trade_name": f"Missing Proof {suffix}",
            "registration_number": f"GST-MISS-{suffix.upper()}",
            "business_category": "Groceries",
            "registered_address": "10 Main St, Mumbai 400001",
            "contact_phone": "+91 98200 10000",
            "branches": [
                {
                    "code": f"NP-{suffix[:4].upper()}",
                    "name": "No Photo Branch",
                    "city": "Bandra West, Mumbai",
                    "region": "West",
                    "street_address": "Shop 4, Hill Road, Bandra West, Mumbai, Maharashtra, 400050",
                    "monthly_target": 1500000,
                }
            ],
        },
    )
    assert missing_proof_resp.status_code == 422

    # Valid registration WITHOUT branch photos and WITHOUT challenge_code, WITH business_proof
    reg_resp = client.post(
        "/api/auth/register-workspace",
        json={
            "full_name": "Photo Free Owner",
            "username": owner_username,
            "email": f"{owner_username}@retail.in",
            "password": owner_pwd,
            "business_name": f"Photo Free Retail Pvt Ltd {suffix}",
            "trade_name": f"Photo Free Mart {suffix}",
            "registration_number": f"27NP{suffix.upper()}Z1",
            "business_category": "Supermarket",
            "registered_address": "44 Linking Road, Bandra West, Mumbai, Maharashtra 400050",
            "contact_phone": "+91 98201 22334",
            "business_proof": {
                "doc_type": "business_proof",
                "file_name": "gst_registration.png",
                "mime_type": "image/png",
                "file_base64": biz_proof_img,
            },
            "branches": [
                {
                    "code": f"NPB1-{suffix[:3].upper()}",
                    "name": "Bandra Flagship",
                    "city": "Bandra West, Mumbai",
                    "region": "West",
                    "street_address": "Shop 4, Hill Road, Bandra West, Mumbai, Maharashtra, 400050",
                    "monthly_target": 2500000,
                },
                {
                    "code": f"NPB2-{suffix[:3].upper()}",
                    "name": "Koregaon Branch",
                    "city": "Koregaon Park, Pune",
                    "region": "West",
                    "street_address": "Lane 7, Koregaon Park, Pune, Maharashtra, 411001",
                    "monthly_target": 1800000,
                },
            ],
        },
    )
    assert reg_resp.status_code == 201, reg_resp.text
    biz = reg_resp.json()
    biz_id = biz["id"]
    ver_env["created_biz_ids"].append(biz_id)
    ver_env["created_user_ids"].append(biz["owner_user_id"])

    assert biz["verification_status"] == "Pending"
    assert len(biz["business_documents"]) == 1
    assert biz["business_documents"][0]["doc_type"] == "business_proof"
    assert len(biz["branches"]) == 2
    assert all(br["documents"] == [] for br in biz["branches"])
    assert all(br["is_active"] is False for br in biz["branches"])

    # Owner signs in while Pending; business proof is isolated from branch managers
    owner_headers = _headers(client, owner_username, owner_pwd)
    biz_doc_id = biz["business_documents"][0]["id"]
    assert client.get(f"/api/verification/documents/{biz_doc_id}/file", headers=owner_headers).status_code == 200
    assert client.get(f"/api/verification/documents/{biz_doc_id}/file", headers=bm_headers).status_code == 403

    # Reviewer approves workspace and branches WITHOUT branch photos
    approve = client.post(
        f"/api/verification/businesses/{biz_id}/review",
        headers=rev_headers,
        json={"decision": "Approved", "notes": "GST proof and branch details verified"},
    )
    assert approve.status_code == 200, approve.text
    approved = approve.json()
    assert approved["verification_status"] == "Approved"
    assert all(
        br["verification_status"] == "Approved"
        and br["is_active"] is True
        and br["verified_storefront_doc_id"] is None
        for br in approved["branches"]
    )

    # Approved owner can submit an additional branch WITHOUT branch photos
    add_br_resp = client.post(
        "/api/verification/my-workspace/branches",
        headers=owner_headers,
        json={
            "code": f"NPB3-{suffix[:3].upper()}",
            "name": "Indiranagar Store",
            "city": "Indiranagar, Bengaluru",
            "region": "South",
            "street_address": "100 Feet Road, Indiranagar, Bengaluru, Karnataka, 560038",
            "monthly_target": 2000000,
        },
    )
    assert add_br_resp.status_code == 201, add_br_resp.text
    added_branch = next(
        b for b in add_br_resp.json()["branches"] if b["code"] == f"NPB3-{suffix[:3].upper()}"
    )
    assert added_branch["verification_status"] == "Pending"
    assert added_branch["documents"] == []

    # Reviewer can approve the new photo-free branch individually
    br_approve = client.post(
        f"/api/verification/branches/{added_branch['id']}/review",
        headers=rev_headers,
        json={"decision": "Approved", "notes": "Branch address details verified"},
    )
    assert br_approve.status_code == 200, br_approve.text

    # Approved owner can ALSO submit an additional branch WITH optional photos (partial or full)
    with_photo_code = f"NPB4-{suffix[:3].upper()}"
    sf_opt = _make_png_b64(360, 260, mode="storefront", brightness_shift=9)
    add_with_photo = client.post(
        "/api/verification/my-workspace/branches",
        headers=owner_headers,
        json={
            "code": with_photo_code,
            "name": "Whitefield Flagship",
            "city": "Whitefield, Bengaluru",
            "region": "South",
            "street_address": "ITPL Main Road, Whitefield, Bengaluru, Karnataka, 560066",
            "monthly_target": 2200000,
            "storefront_photo": {
                "doc_type": "branch_storefront",
                "file_name": "whitefield_front.png",
                "mime_type": "image/png",
                "file_base64": sf_opt,
                "challenge_code_confirmed": True,
            },
        },
    )
    assert add_with_photo.status_code == 201, add_with_photo.text
    added_with_photo = next(
        b for b in add_with_photo.json()["branches"] if b["code"] == with_photo_code
    )
    assert len(added_with_photo["documents"]) == 1
    assert added_with_photo["documents"][0]["doc_type"] == "branch_storefront"

    br_with_photo_approve = client.post(
        f"/api/verification/branches/{added_with_photo['id']}/review",
        headers=rev_headers,
        json={"decision": "Approved", "notes": "Branch details and optional storefront photo verified"},
    )
    assert br_with_photo_approve.status_code == 200, br_with_photo_approve.text
    approved_with_photo = next(
        b for b in br_with_photo_approve.json()["branches"] if b["code"] == with_photo_code
    )
    assert approved_with_photo["is_active"] is True
    assert approved_with_photo["verified_storefront_doc_id"] == added_with_photo["documents"][0]["id"]

    # Branch rankings work cleanly with mixed photo / photo-free branches
    ranks = client.get("/api/branches/rankings?date_range=30d", headers=owner_headers)
    assert ranks.status_code == 200
    items = ranks.json()["items"]
    assert len(items) == 4
    by_code = {item["code"]: item for item in items}
    assert by_code[f"NPB1-{suffix[:3].upper()}"]["photo_url"] is None
    assert by_code[with_photo_code]["photo_url"] == f"/api/branches/{added_with_photo['id']}/photo"


def test_workspace_registration_with_partial_optional_branch_photos(
    client: TestClient, ver_env: dict
) -> None:
    suffix = secrets.token_hex(4)
    rev_headers = _headers(
        client, ver_env["reviewer"]["username"], ver_env["reviewer"]["password"]
    )
    biz_proof_img = _make_png_b64(360, 260, mode="stripes", brightness_shift=12)
    storefront_img = _make_png_b64(360, 260, mode="storefront", brightness_shift=4)
    interior_img = _make_png_b64(360, 260, mode="checker", brightness_shift=18)

    owner_username = f"part_owner_{suffix}"
    owner_pwd = f"Part!-{secrets.token_urlsafe(8)}"

    # Branch 1 uploads ONLY storefront_photo + interior_photo (no address_proof)
    # Branch 2 uploads ONLY storefront_photo reusing Branch 1's storefront -> duplicate check still flags it
    reg_resp = client.post(
        "/api/auth/register-workspace",
        json={
            "full_name": "Partial Photo Owner",
            "username": owner_username,
            "email": f"{owner_username}@retail.in",
            "password": owner_pwd,
            "business_name": f"Partial Photo Retail {suffix}",
            "trade_name": f"Partial Mart {suffix}",
            "registration_number": f"27PART{suffix.upper()}Z1",
            "business_category": "Apparel",
            "registered_address": "15 MG Road, Pune 411001",
            "contact_phone": "+91 98201 33445",
            "challenge_code": "AP-9191",
            "business_proof": {
                "doc_type": "business_proof",
                "file_name": "gst_partial.png",
                "mime_type": "image/png",
                "file_base64": biz_proof_img,
            },
            "branches": [
                {
                    "code": f"PT1-{suffix[:3].upper()}",
                    "name": "Partial Branch One",
                    "city": "Camp, Pune",
                    "region": "West",
                    "street_address": "15 MG Road, Camp, Pune, Maharashtra, 411001",
                    "monthly_target": 1500000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "pt1_front.png",
                        "mime_type": "image/png",
                        "file_base64": storefront_img,
                        "challenge_code_confirmed": True,
                    },
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "pt1_inside.png",
                        "mime_type": "image/png",
                        "file_base64": interior_img,
                    },
                },
                {
                    "code": f"PT2-{suffix[:3].upper()}",
                    "name": "Partial Branch Two",
                    "city": "Viman Nagar, Pune",
                    "region": "West",
                    "street_address": "22 Datta Mandir Chowk, Viman Nagar, Pune, Maharashtra, 411014",
                    "monthly_target": 1500000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "pt2_dup_front.png",
                        "mime_type": "image/png",
                        "file_base64": storefront_img,
                        "challenge_code_confirmed": False,
                    },
                },
            ],
        },
    )
    assert reg_resp.status_code == 201, reg_resp.text
    biz = reg_resp.json()
    ver_env["created_biz_ids"].append(biz["id"])
    ver_env["created_user_ids"].append(biz["owner_user_id"])

    assert len(biz["business_documents"]) == 1
    assert len(biz["branches"][0]["documents"]) == 2
    assert len(biz["branches"][1]["documents"]) == 1
    br2_doc = biz["branches"][1]["documents"][0]
    assert br2_doc["is_suspicious"] is True
    assert br2_doc["duplicate_status"] in ("Exact Duplicate", "Cross-Branch Reuse")

    approve = client.post(
        f"/api/verification/businesses/{biz['id']}/review",
        headers=rev_headers,
        json={"decision": "Approved", "notes": "Reviewed partial branch docs and approved"},
    )
    assert approve.status_code == 200
    assert all(br["is_active"] is True for br in approve.json()["branches"])
