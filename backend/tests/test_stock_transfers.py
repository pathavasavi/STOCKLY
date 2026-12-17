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
    MovementType,
    Product,
    StockMovement,
    StockTransfer,
    StockTransferItem,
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


def _get_qty(branch_id: str, product_id: int) -> int:
    with SessionLocal() as db:
        inv = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == branch_id,
                BranchInventory.product_id == product_id,
            )
        )
        return inv.available_quantity if inv is not None else 0


@pytest.fixture()
def transfer_sandbox():
    seed(
        admin_password=f"Adm!n-{secrets.token_urlsafe(8)}",
        staff_password=f"St@ff-{secrets.token_urlsafe(8)}",
        reset_passwords=False,
    )
    suffix = secrets.token_hex(4)
    pwd = f"TrTest!-{secrets.token_urlsafe(8)}"

    biz_ids: list[int] = []
    branch_ids: list[str] = []
    user_ids: list[int] = []
    product_ids: list[int] = []

    with SessionLocal() as db:
        biz1 = WorkspaceBusiness(
            business_name=f"Transfer Biz One {suffix}",
            trade_name=f"Transfer Biz One {suffix}",
            registration_number=f"CIN-TR1-{suffix.upper()}",
            business_category="Retail",
            registered_address="100 Main Rd",
            contact_phone="9800011111",
            contact_email=f"tr1_{suffix}@example.com",
            challenge_code="TR-1001",
            verification_status="Approved",
        )
        biz2 = WorkspaceBusiness(
            business_name=f"Transfer Biz Two {suffix}",
            trade_name=f"Transfer Biz Two {suffix}",
            registration_number=f"CIN-TR2-{suffix.upper()}",
            business_category="Retail",
            registered_address="200 Cross Rd",
            contact_phone="9800022222",
            contact_email=f"tr2_{suffix}@example.com",
            challenge_code="TR-2002",
            verification_status="Approved",
        )
        db.add_all([biz1, biz2])
        db.flush()
        biz_ids = [biz1.id, biz2.id]

        b1 = Branch(
            id=f"trb1-{suffix}",
            code=f"TR1-{suffix[:4].upper()}",
            name="Transfer Branch One",
            city="Mumbai",
            region="West",
            manager_name="Mgr 1",
            business_id=biz1.id,
            verification_status="Approved",
            is_active=True,
        )
        b2 = Branch(
            id=f"trb2-{suffix}",
            code=f"TR2-{suffix[:4].upper()}",
            name="Transfer Branch Two",
            city="Pune",
            region="West",
            manager_name="Mgr 2",
            business_id=biz1.id,
            verification_status="Approved",
            is_active=True,
        )
        b3 = Branch(
            id=f"trb3-{suffix}",
            code=f"TR3-{suffix[:4].upper()}",
            name="Transfer Branch Three",
            city="Nashik",
            region="West",
            manager_name="Mgr 3",
            business_id=biz1.id,
            verification_status="Approved",
            is_active=True,
        )
        b_other = Branch(
            id=f"trbo-{suffix}",
            code=f"TRO-{suffix[:4].upper()}",
            name="Other Biz Branch",
            city="Delhi",
            region="North",
            manager_name="Other Mgr",
            business_id=biz2.id,
            verification_status="Approved",
            is_active=True,
        )
        db.add_all([b1, b2, b3, b_other])
        db.flush()
        branch_ids = [b1.id, b2.id, b3.id, b_other.id]

        owner = User(
            username=f"tr_owner_{suffix}",
            email=f"tr_owner_{suffix}@example.com",
            full_name="Transfer Owner",
            password_hash=hash_password(pwd),
            role=Role.OWNER_ADMIN.value,
            business_id=biz1.id,
            branch_id=None,
            is_active=True,
        )
        mgr1 = User(
            username=f"tr_mgr1_{suffix}",
            email=f"tr_mgr1_{suffix}@example.com",
            full_name="Transfer Mgr One",
            password_hash=hash_password(pwd),
            role=Role.BRANCH_MANAGER.value,
            business_id=biz1.id,
            branch_id=b1.id,
            is_active=True,
        )
        cashier1 = User(
            username=f"tr_cash1_{suffix}",
            email=f"tr_cash1_{suffix}@example.com",
            full_name="Transfer Cashier One",
            password_hash=hash_password(pwd),
            role=Role.CASHIER.value,
            business_id=biz1.id,
            branch_id=b1.id,
            is_active=True,
        )
        db.add_all([owner, mgr1, cashier1])
        db.flush()
        user_ids = [owner.id, mgr1.id, cashier1.id]

        p1 = Product(
            name=f"Transfer Widget Alpha {suffix}",
            sku=f"TRW-A-{suffix}",
            barcode=f"8801{suffix[:6]}",
            category="Electronics",
            brand="TechCo",
            unit_of_measurement="pcs",
            cost_price=500.0,
            selling_price=900.0,
            tax_percentage=18.0,
            status="active",
            business_id=biz1.id,
        )
        p2 = Product(
            name=f"Transfer Widget Beta {suffix}",
            sku=f"TRW-B-{suffix}",
            barcode=f"8802{suffix[:6]}",
            category="Accessories",
            brand="TechCo",
            unit_of_measurement="box",
            cost_price=200.0,
            selling_price=400.0,
            tax_percentage=12.0,
            status="active",
            business_id=biz1.id,
        )
        p_other = Product(
            name=f"Other Biz Product {suffix}",
            sku=f"OTH-P-{suffix}",
            barcode=f"8809{suffix[:6]}",
            category="Groceries",
            brand="OtherCo",
            unit_of_measurement="pcs",
            cost_price=100.0,
            selling_price=150.0,
            tax_percentage=5.0,
            status="active",
            business_id=biz2.id,
        )
        db.add_all([p1, p2, p_other])
        db.flush()
        product_ids = [p1.id, p2.id, p_other.id]

        db.add_all(
            [
                BranchInventory(
                    branch_id=b1.id,
                    product_id=p1.id,
                    available_quantity=50,
                    minimum_stock_level=5,
                    reorder_level=10,
                ),
                BranchInventory(
                    branch_id=b1.id,
                    product_id=p2.id,
                    available_quantity=20,
                    minimum_stock_level=5,
                    reorder_level=10,
                ),
                BranchInventory(
                    branch_id=b2.id,
                    product_id=p1.id,
                    available_quantity=5,
                    minimum_stock_level=5,
                    reorder_level=15,
                ),
                BranchInventory(
                    branch_id=b2.id,
                    product_id=p2.id,
                    available_quantity=10,
                    minimum_stock_level=5,
                    reorder_level=15,
                ),
                BranchInventory(
                    branch_id=b_other.id,
                    product_id=p_other.id,
                    available_quantity=30,
                    minimum_stock_level=5,
                    reorder_level=10,
                ),
            ]
        )
        db.commit()

    yield {
        "suffix": suffix,
        "pwd": pwd,
        "owner": f"tr_owner_{suffix}",
        "mgr1": f"tr_mgr1_{suffix}",
        "cashier1": f"tr_cash1_{suffix}",
        "biz1": biz_ids[0],
        "biz2": biz_ids[1],
        "b1": branch_ids[0],
        "b2": branch_ids[1],
        "b3": branch_ids[2],
        "b_other": branch_ids[3],
        "p1": product_ids[0],
        "p2": product_ids[1],
        "p_other": product_ids[2],
    }

    with SessionLocal() as db:
        tr_ids = db.scalars(
            select(StockTransfer.id).where(StockTransfer.business_id.in_(biz_ids))
        ).all()
        if tr_ids:
            db.execute(
                delete(StockTransferItem).where(StockTransferItem.transfer_id.in_(tr_ids))
            )
            db.execute(delete(StockTransfer).where(StockTransfer.id.in_(tr_ids)))
        db.execute(
            delete(StockMovement).where(StockMovement.branch_id.in_(branch_ids))
        )
        db.execute(
            delete(BranchInventory).where(BranchInventory.branch_id.in_(branch_ids))
        )
        db.execute(delete(Product).where(Product.id.in_(product_ids)))
        db.execute(delete(UserSession).where(UserSession.user_id.in_(user_ids)))
        db.execute(delete(User).where(User.id.in_(user_ids)))
        db.execute(delete(Branch).where(Branch.id.in_(branch_ids)))
        db.execute(delete(WorkspaceBusiness).where(WorkspaceBusiness.id.in_(biz_ids)))
        db.commit()


def test_stock_transfer_full_lifecycle_movements_and_partial_receive(
    client: TestClient, transfer_sandbox: dict
):
    headers = _login_headers(client, transfer_sandbox["owner"], transfer_sandbox["pwd"])
    b1, b2 = transfer_sandbox["b1"], transfer_sandbox["b2"]
    p1, p2 = transfer_sandbox["p1"], transfer_sandbox["p2"]
    suffix = transfer_sandbox["suffix"]

    # Source branch search works by barcode and omits cost/profit fields
    src_resp = client.get(
        f"/api/stock-transfers/source-stock?from_branch_id={b1}&search=8801{suffix[:6]}",
        headers=headers,
    )
    assert src_resp.status_code == 200, src_resp.text
    src_items = src_resp.json()
    assert len(src_items) == 1
    assert src_items[0]["product_id"] == p1
    assert src_items[0]["available_quantity"] == 50
    for sensitive in ("cost_price", "unit_cost", "gross_profit", "total_cost"):
        assert sensitive not in src_items[0]

    # Create multi-item Draft transfer
    create_resp = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "priority": "High",
            "estimated_transit_days": 2,
            "impact_note": "Restock branch 2",
            "submit_for_approval": False,
            "items": [
                {"product_id": p1, "requested_qty": 12},
                {"product_id": p2, "requested_qty": 8},
            ],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    tr = create_resp.json()
    tr_id = tr["id"]
    assert tr["status"] == "Draft"
    assert tr["transfer_qty"] == 20
    assert len(tr["items"]) == 2
    assert tr["transfer_number"].startswith("TR-")
    for sensitive in ("cost_price", "unit_cost", "gross_profit", "total_cost"):
        assert sensitive not in tr

    # Cannot approve or dispatch Draft before Submit
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/approve", headers=headers).status_code
        == 400
    )
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=headers).status_code
        == 400
    )

    # Stock untouched before Dispatch
    assert _get_qty(b1, p1) == 50
    assert _get_qty(b2, p1) == 5

    # Submit -> Approve
    sub_resp = client.post(f"/api/stock-transfers/{tr_id}/submit", headers=headers)
    assert sub_resp.status_code == 200
    assert sub_resp.json()["status"] == "Submitted"
    assert sub_resp.json()["submitted_at"] is not None

    app_resp = client.post(f"/api/stock-transfers/{tr_id}/approve", headers=headers)
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "Approved"
    assert _get_qty(b1, p1) == 50  # Still untouched until Dispatch

    # Dispatch: deducts b1 stock and creates TRANSFER_OUT movements exactly once
    disp_resp = client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=headers)
    assert disp_resp.status_code == 200, disp_resp.text
    disp_data = disp_resp.json()
    assert disp_data["status"] == "Dispatched"
    assert disp_data["dispatched_qty"] == 20
    assert disp_data["dispatched_at"] is not None
    assert _get_qty(b1, p1) == 38
    assert _get_qty(b1, p2) == 12
    assert _get_qty(b2, p1) == 5  # Destination not incremented yet

    # Duplicate dispatch prevented (409) and Cancel blocked after Dispatch (400)
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/dispatch", headers=headers).status_code
        == 409
    )
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/cancel", headers=headers).status_code
        == 400
    )
    assert _get_qty(b1, p1) == 38

    # Partial receipt of p1 (7 of 12) and full receipt of p2 (8 of 8)
    item1_id = next(i["id"] for i in disp_data["items"] if i["product_id"] == p1)
    item2_id = next(i["id"] for i in disp_data["items"] if i["product_id"] == p2)

    part_resp = client.post(
        f"/api/stock-transfers/{tr_id}/receive",
        headers=headers,
        json={
            "notes": "First pallet received",
            "items": [
                {"transfer_item_id": item1_id, "quantity_received": 7},
                {"transfer_item_id": item2_id, "quantity_received": 8},
            ],
        },
    )
    assert part_resp.status_code == 200, part_resp.text
    assert part_resp.json()["status"] == "Partially Received"
    assert part_resp.json()["received_qty"] == 15
    assert _get_qty(b2, p1) == 12  # 5 + 7
    assert _get_qty(b2, p2) == 18  # 10 + 8

    # Over-receiving remaining units blocked (remaining for p1 is 5)
    over_resp = client.post(
        f"/api/stock-transfers/{tr_id}/receive",
        headers=headers,
        json={"items": [{"transfer_item_id": item1_id, "quantity_received": 6}]},
    )
    assert over_resp.status_code == 400

    # Final receive (default remaining items)
    final_resp = client.post(f"/api/stock-transfers/{tr_id}/receive", headers=headers)
    assert final_resp.status_code == 200, final_resp.text
    assert final_resp.json()["status"] == "Received"
    assert final_resp.json()["received_qty"] == 20
    assert _get_qty(b2, p1) == 17  # 5 + 12
    assert _get_qty(b2, p2) == 18  # 10 + 8

    # Duplicate receipt prevented (409)
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/receive", headers=headers).status_code
        == 409
    )

    with SessionLocal() as db:
        mvs = db.scalars(
            select(StockMovement).where(StockMovement.reference_id == tr_id)
        ).all()
        out_mvs = [m for m in mvs if m.movement_type == MovementType.TRANSFER_OUT]
        in_mvs = [m for m in mvs if m.movement_type == MovementType.TRANSFER_IN]
        assert sum(m.quantity_change for m in out_mvs) == -20
        assert sum(m.quantity_change for m in in_mvs) == 20


def test_stock_transfer_validation_cross_business_and_atomic_rollback(
    client: TestClient, transfer_sandbox: dict
):
    headers = _login_headers(client, transfer_sandbox["owner"], transfer_sandbox["pwd"])
    b1, b2, b_other = (
        transfer_sandbox["b1"],
        transfer_sandbox["b2"],
        transfer_sandbox["b_other"],
    )
    p1, p2, p_other = (
        transfer_sandbox["p1"],
        transfer_sandbox["p2"],
        transfer_sandbox["p_other"],
    )

    # Zero / negative quantity rejected
    assert (
        client.post(
            "/api/stock-transfers",
            headers=headers,
            json={
                "from_branch_id": b1,
                "to_branch_id": b2,
                "items": [{"product_id": p1, "requested_qty": 0}],
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/stock-transfers",
            headers=headers,
            json={
                "from_branch_id": b1,
                "to_branch_id": b2,
                "items": [{"product_id": p1, "requested_qty": -5}],
            },
        ).status_code
        == 422
    )

    # Excessive quantity > source stock rejected
    excessive = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "items": [{"product_id": p1, "requested_qty": 999}],
        },
    )
    assert excessive.status_code == 400
    assert "Insufficient source stock" in excessive.json()["detail"]

    # Cross-business branch transfer rejected
    cross_br = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b_other,
            "items": [{"product_id": p1, "requested_qty": 2}],
        },
    )
    assert cross_br.status_code == 403

    # Cross-business product rejected
    cross_prod = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "items": [{"product_id": p_other, "requested_qty": 2}],
        },
    )
    assert cross_prod.status_code == 403

    # Atomic rollback test: create approved 2-item transfer, drop b1 stock of p2 below requested_qty
    tr_resp = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "submit_for_approval": True,
            "items": [
                {"product_id": p1, "requested_qty": 5},
                {"product_id": p2, "requested_qty": 10},
            ],
        },
    )
    assert tr_resp.status_code == 201
    tr_id = tr_resp.json()["id"]
    assert (
        client.post(f"/api/stock-transfers/{tr_id}/approve", headers=headers).status_code
        == 200
    )

    before_p1 = _get_qty(b1, p1)
    # Reduce b1 inventory of p2 to 2 (< 10 needed by transfer)
    with SessionLocal() as db:
        inv_p2 = db.scalar(
            select(BranchInventory).where(
                BranchInventory.branch_id == b1, BranchInventory.product_id == p2
            )
        )
        assert inv_p2 is not None
        inv_p2.available_quantity = 2
        db.commit()

    fail_dispatch = client.post(
        f"/api/stock-transfers/{tr_id}/dispatch", headers=headers
    )
    assert fail_dispatch.status_code == 400
    assert "Insufficient stock" in fail_dispatch.json()["detail"]

    # First item (p1) deduction MUST be rolled back!
    assert _get_qty(b1, p1) == before_p1
    assert _get_qty(b1, p2) == 2
    with SessionLocal() as db:
        tr_row = db.get(StockTransfer, tr_id)
        assert tr_row is not None
        assert tr_row.status == "Approved"
        mvs = db.scalars(
            select(StockMovement).where(StockMovement.reference_id == tr_id)
        ).all()
        assert len(mvs) == 0


def test_stock_transfer_reject_cancel_and_invalid_seed_records(
    client: TestClient, transfer_sandbox: dict
):
    headers = _login_headers(client, transfer_sandbox["owner"], transfer_sandbox["pwd"])
    b1, b2, p1 = transfer_sandbox["b1"], transfer_sandbox["b2"], transfer_sandbox["p1"]

    # Reject flow
    r_tr = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "submit_for_approval": True,
            "items": [{"product_id": p1, "requested_qty": 3}],
        },
    ).json()
    rej = client.post(
        f"/api/stock-transfers/{r_tr['id']}/reject",
        headers=headers,
        json={"reason": "Source promo stock held"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "Rejected"
    assert rej.json()["rejection_reason"] == "Source promo stock held"

    # Cancel Approved flow before Dispatch
    c_tr = client.post(
        "/api/stock-transfers",
        headers=headers,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "submit_for_approval": True,
            "items": [{"product_id": p1, "requested_qty": 3}],
        },
    ).json()
    client.post(f"/api/stock-transfers/{c_tr['id']}/approve", headers=headers)
    can = client.post(
        f"/api/stock-transfers/{c_tr['id']}/cancel",
        headers=headers,
        json={"reason": "No longer needed"},
    )
    assert can.status_code == 200
    assert can.json()["status"] == "Cancelled"
    assert can.json()["cancellation_reason"] == "No longer needed"

    # Verify default workspace invalid seeded transfers tr-2 (VR-ELC-218) and tr-3 (VR-FTW-511)
    with SessionLocal() as db:
        for invalid_id in ("tr-2", "tr-3"):
            row = db.get(StockTransfer, invalid_id)
            assert row is not None
            assert row.is_invalid is True
            assert row.status == "Suggested"
            assert row.validation_error is not None


def test_stock_transfer_manager_branch_restrictions_and_cashier_denial(
    client: TestClient, transfer_sandbox: dict
):
    owner_h = _login_headers(client, transfer_sandbox["owner"], transfer_sandbox["pwd"])
    mgr1_h = _login_headers(client, transfer_sandbox["mgr1"], transfer_sandbox["pwd"])
    cash_h = _login_headers(client, transfer_sandbox["cashier1"], transfer_sandbox["pwd"])
    b1, b2, b3 = (
        transfer_sandbox["b1"],
        transfer_sandbox["b2"],
        transfer_sandbox["b3"],
    )
    p1 = transfer_sandbox["p1"]

    # Cashier has zero transfer access
    assert client.get("/api/stock-transfers", headers=cash_h).status_code == 403
    assert client.get("/api/stock-transfers/branches", headers=cash_h).status_code == 403
    assert (
        client.post(
            "/api/stock-transfers",
            headers=cash_h,
            json={
                "from_branch_id": b1,
                "to_branch_id": b2,
                "items": [{"product_id": p1, "requested_qty": 1}],
            },
        ).status_code
        == 403
    )

    # Manager (b1) cannot create transfer between unrelated branches b2 -> b3
    unrel_create = client.post(
        "/api/stock-transfers",
        headers=mgr1_h,
        json={
            "from_branch_id": b2,
            "to_branch_id": b3,
            "items": [{"product_id": p1, "requested_qty": 2}],
        },
    )
    assert unrel_create.status_code == 403

    # Owner creates b2 -> b3 transfer: Manager (b1) must NOT see or touch it
    owner_tr = client.post(
        "/api/stock-transfers",
        headers=owner_h,
        json={
            "from_branch_id": b2,
            "to_branch_id": b3,
            "submit_for_approval": True,
            "items": [{"product_id": p1, "requested_qty": 2}],
        },
    ).json()
    mgr_list = client.get("/api/stock-transfers", headers=mgr1_h).json()
    assert all(t["id"] != owner_tr["id"] for t in mgr_list)
    assert (
        client.post(
            f"/api/stock-transfers/{owner_tr['id']}/approve", headers=mgr1_h
        ).status_code
        == 403
    )

    # Manager (b1) creates b1 -> b2 transfer, dispatches from b1, CANNOT receive for b2
    mgr_tr = client.post(
        "/api/stock-transfers",
        headers=mgr1_h,
        json={
            "from_branch_id": b1,
            "to_branch_id": b2,
            "submit_for_approval": True,
            "items": [{"product_id": p1, "requested_qty": 4}],
        },
    )
    assert mgr_tr.status_code == 201
    mgr_tr_id = mgr_tr.json()["id"]
    assert (
        client.post(
            f"/api/stock-transfers/{mgr_tr_id}/approve", headers=owner_h
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/stock-transfers/{mgr_tr_id}/dispatch", headers=mgr1_h
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/stock-transfers/{mgr_tr_id}/receive", headers=mgr1_h
        ).status_code
        == 403
    )
