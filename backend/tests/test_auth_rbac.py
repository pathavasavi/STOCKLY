import os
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
from app.models.entities import PosBill, StockMovement, User
from seed_dev import SEED_BRANCHES, SEED_PURCHASE_ORDERS, SEED_STOCK_TRANSFERS, seed


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def test_credentials() -> dict[str, dict[str, str]]:
    admin_pwd = f"Adm!n-{secrets.token_urlsafe(8)}"
    staff_pwd = f"St@ff-{secrets.token_urlsafe(8)}"

    # Ensure branches and baseline data exist
    seed(admin_password=admin_pwd, staff_password=staff_pwd, reset_passwords=False)

    suffix = secrets.token_hex(4)
    accounts = {
        "admin": {
            "username": f"test_admin_{suffix}",
            "email": f"test_admin_{suffix}@vantageretail.in",
            "password": admin_pwd,
            "role": Role.OWNER_ADMIN,
            "branch_id": None,
        },
        "mgr_mum": {
            "username": f"test_mgr_mum_{suffix}",
            "email": f"test_mgr_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
        "cashier_mum": {
            "username": f"test_cashier_mum_{suffix}",
            "email": f"test_cashier_mum_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.CASHIER,
            "branch_id": "br-mum",
        },
        "inv_mgr": {
            "username": f"test_inv_{suffix}",
            "email": f"test_inv_{suffix}@vantageretail.in",
            "password": staff_pwd,
            "role": Role.BRANCH_MANAGER,
            "branch_id": "br-mum",
        },
    }

    created_ids: list[int] = []
    with SessionLocal() as db:
        for acc in accounts.values():
            user = User(
                username=acc["username"],
                email=acc["email"],
                full_name=acc["username"],
                password_hash=hash_password(acc["password"]),
                role=acc["role"],
                branch_id=acc["branch_id"],
                business_id=1,
                is_active=True,
            )
            db.add(user)
            db.flush()
            created_ids.append(user.id)
        db.commit()

    yield accounts  # type: ignore[misc]

    # Cleanup test bills, movements, sessions, and test users
    with SessionLocal() as db:
        if created_ids:
            db.execute(delete(StockMovement).where(StockMovement.user_id.in_(created_ids)))
        for uid in created_ids:
            bills = db.scalars(select(PosBill).where(PosBill.cashier_user_id == uid)).all()
            for bill in bills:
                db.delete(bill)
        db.flush()
        for uid in created_ids:
            u = db.get(User, uid)
            if u is not None:
                db.delete(u)
        db.commit()


def _login_headers(client: TestClient, identifier: str, password: str) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"identifier": identifier, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_successful_login_email_and_username(client: TestClient, test_credentials: dict):
    admin = test_credentials["admin"]

    # Login by email
    resp_email = client.post(
        "/api/auth/login",
        json={"identifier": admin["email"], "password": admin["password"]},
    )
    assert resp_email.status_code == 200
    body = resp_email.json()
    assert body["user"]["username"] == admin["username"]
    assert body["user"]["role"] == "owner_admin"
    assert "access_token" in body

    # Login by username
    resp_user = client.post(
        "/api/auth/login",
        json={"identifier": admin["username"], "password": admin["password"]},
    )
    assert resp_user.status_code == 200
    assert resp_user.json()["user"]["email"] == admin["email"]

    # Ensure password hash is not plain text
    with SessionLocal() as db:
        db_user = db.scalar(select(User).where(User.username == admin["username"]))
        assert db_user is not None
        assert db_user.password_hash != admin["password"]
        assert db_user.password_hash.startswith("$argon2")


def test_invalid_password_rejected(client: TestClient, test_credentials: dict):
    admin = test_credentials["admin"]
    resp = client.post(
        "/api/auth/login",
        json={"identifier": admin["email"], "password": "WrongPassword!999"},
    )
    assert resp.status_code == 401
    assert "Invalid" in resp.json()["detail"]


def test_protected_routes_require_auth(client: TestClient):
    client.cookies.clear()
    for path in ["/api/auth/me", "/api/branches", "/api/dashboard/summary", "/api/users", "/api/settings"]:
        resp = client.get(path)
        assert resp.status_code == 401, f"Expected 401 for {path}, got {resp.status_code}"


def test_logout_revokes_session(client: TestClient, test_credentials: dict):
    admin = test_credentials["admin"]
    headers = _login_headers(client, admin["username"], admin["password"])

    me_before = client.get("/api/auth/me", headers=headers)
    assert me_before.status_code == 200

    logout_resp = client.post("/api/auth/logout", headers=headers)
    assert logout_resp.status_code == 200

    me_after = client.get("/api/auth/me", headers=headers)
    assert me_after.status_code == 401


def test_branch_level_access_restrictions(client: TestClient, test_credentials: dict):
    mgr = test_credentials["mgr_mum"]
    headers = _login_headers(client, mgr["username"], mgr["password"])

    # Allowed: own branch (br-mum)
    assert client.get("/api/branches/br-mum", headers=headers).status_code == 200
    assert client.get("/api/dashboard/summary?branch_id=br-mum", headers=headers).status_code == 200
    assert client.get("/api/purchase-orders?branch_id=br-mum", headers=headers).status_code == 200

    # Forbidden: another branch or 'all'
    assert client.get("/api/branches/br-del", headers=headers).status_code == 403
    assert client.get("/api/dashboard/summary?branch_id=br-del", headers=headers).status_code == 403
    assert client.get("/api/dashboard/summary?branch_id=all", headers=headers).status_code == 403
    assert client.get("/api/purchase-orders?branch_id=br-del", headers=headers).status_code == 403

    # Forbidden: updating PO belonging to another branch (po-2 belongs to br-blr)
    assert (
        client.patch(
            "/api/purchase-orders/po-2/status",
            json={"status": "Received"},
            headers=headers,
        ).status_code
        == 403
    )

    # Forbidden: admin routes
    assert client.get("/api/users", headers=headers).status_code == 403
    assert client.get("/api/settings", headers=headers).status_code == 403


def test_cashier_permissions_and_pos_isolation(client: TestClient, test_credentials: dict):
    cashier = test_credentials["cashier_mum"]
    headers = _login_headers(client, cashier["username"], cashier["password"])

    # Allowed: POS billing in assigned branch (br-mum)
    list_resp = client.get("/api/pos/bills", headers=headers)
    assert list_resp.status_code == 200
    assert all(bill["branch_id"] == "br-mum" for bill in list_resp.json())

    create_resp = client.post(
        "/api/pos/bills",
        json={
            "branch_id": "br-mum",
            "customer_name": "Test Customer",
            "payment_method": "UPI",
            "idempotency_key": f"auth-pos-{secrets.token_hex(6)}",
            "items": [
                {
                    "sku": "ACC-3410",
                    "product_name": "Cashmere Blend Winter Scarf",
                    "quantity": 1,
                }
            ],
        },
        headers=headers,
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["branch_id"] == "br-mum"

    # Forbidden: viewing/creating POS bills for another branch
    assert client.get("/api/pos/bills?branch_id=br-del", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/pos/bills",
            json={
                "branch_id": "br-del",
                "customer_name": "Cross Branch",
                "payment_method": "Card",
                "idempotency_key": f"auth-cross-{secrets.token_hex(6)}",
                "items": [{"sku": "VR-APP-309", "product_name": "Coat", "quantity": 1, "unit_price": 7490.0}],
            },
            headers=headers,
        ).status_code
        == 403
    )

    # Forbidden: company-wide profit, inventory management, reports, settings, users
    assert client.get("/api/dashboard/summary", headers=headers).status_code == 403
    assert client.get("/api/analytics/sales", headers=headers).status_code == 403
    assert client.get("/api/inventory/overview", headers=headers).status_code == 403
    assert client.get("/api/reports/access", headers=headers).status_code == 403
    assert client.get("/api/settings", headers=headers).status_code == 403
    assert client.get("/api/users", headers=headers).status_code == 403


def test_three_role_consolidation_and_branch_manager_inventory_access(
    client: TestClient, test_credentials: dict
):
    assert {r.value for r in Role} == {"owner_admin", "branch_manager", "cashier"}

    mgr = test_credentials["inv_mgr"]
    headers = _login_headers(client, mgr["username"], mgr["password"])

    assert client.get("/api/inventory/overview", headers=headers).status_code == 200
    assert client.get("/api/purchase-orders", headers=headers).status_code == 200
    assert client.get("/api/stock-transfers", headers=headers).status_code == 200

    rep = client.get("/api/reports/access", headers=headers)
    assert rep.status_code == 200
    assert rep.json()["allowed_reports"] == ["inventory"]

    # Forbidden for branch manager: settings, users, POS, other branches
    assert client.get("/api/settings", headers=headers).status_code == 403
    assert client.get("/api/users", headers=headers).status_code == 403
    assert client.get("/api/pos/bills", headers=headers).status_code == 403


def test_owner_admin_full_access(client: TestClient, test_credentials: dict):
    admin = test_credentials["admin"]
    headers = _login_headers(client, admin["username"], admin["password"])

    assert client.get("/api/dashboard/summary?branch_id=all", headers=headers).status_code == 200
    assert client.get("/api/branches", headers=headers).status_code == 200
    assert len(client.get("/api/branches", headers=headers).json()) >= 5
    assert client.get("/api/users", headers=headers).status_code == 200
    assert client.get("/api/settings", headers=headers).status_code == 200
    assert client.get("/api/reports/access", headers=headers).json()["allowed_reports"] == [
        "inventory",
        "sales",
        "branches",
    ]


def test_employee_lifecycle_duplicate_email_deactivation_and_role_redirects(
    client: TestClient, test_credentials: dict
):
    from app.models.entities import Branch, UserSession, WorkspaceBusiness
    from sqlalchemy import delete

    suffix = secrets.token_hex(4)
    owner_pwd = f"Own!-{secrets.token_urlsafe(8)}"
    staff_pwd = f"Emp!-{secrets.token_urlsafe(8)}"

    created_user_ids: list[int] = []
    created_branch_ids: list[str] = []
    created_biz_ids: list[int] = []

    with SessionLocal() as db:
        owner1 = User(
            username=f"emp_own1_{suffix}",
            email=f"emp_own1_{suffix}@aislepilot.in",
            full_name="Workspace 1 Owner",
            password_hash=hash_password(owner_pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=1,
            is_active=True,
        )
        biz2 = WorkspaceBusiness(
            business_name=f"Other Retail {suffix}",
            trade_name=f"Other Retail {suffix}",
            registration_number=f"CIN-OTR-{suffix.upper()}",
            business_category="Retail",
            registered_address="100 Park Street, Kolkata",
            contact_phone="+91 9800001122",
            contact_email=f"emp_own2_{suffix}@aislepilot.in",
            challenge_code="AP-9999",
            verification_status="Approved",
        )
        db.add_all([owner1, biz2])
        db.flush()
        created_user_ids.append(owner1.id)
        created_biz_ids.append(biz2.id)

        br2 = Branch(
            id=f"br-oth-{suffix}",
            code=f"OTH-{suffix[:4].upper()}",
            name="Other Business Branch",
            city="Kolkata",
            region="East",
            manager_name="Other Mgr",
            business_id=biz2.id,
            verification_status="Approved",
            is_active=True,
        )
        owner2 = User(
            username=f"emp_own2_{suffix}",
            email=f"emp_own2_{suffix}@aislepilot.in",
            full_name="Other Business Owner",
            password_hash=hash_password(owner_pwd),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            business_id=biz2.id,
            is_active=True,
        )
        db.add_all([br2, owner2])
        db.flush()
        created_branch_ids.append(br2.id)
        created_user_ids.append(owner2.id)
        db.commit()

    try:
        own1_hdrs = _login_headers(client, f"emp_own1_{suffix}", owner_pwd)
        own2_hdrs = _login_headers(client, f"emp_own2_{suffix}", owner_pwd)

        # 1. Owner creates a Cashier (without supplying username -> auto-derived cleanly)
        cash_email = f"Cashier.New.{suffix}@AislePilot.in"
        cash_resp = client.post(
            "/api/users",
            headers=own1_hdrs,
            json={
                "email": cash_email,
                "full_name": "Priya Cashier",
                "password": staff_pwd,
                "role": "cashier",
                "branch_id": "br-mum",
            },
        )
        assert cash_resp.status_code == 201, cash_resp.text
        cash_data = cash_resp.json()
        created_user_ids.append(cash_data["id"])
        assert cash_data["email"] == cash_email.lower()
        assert cash_data["branch_id"] == "br-mum"
        assert cash_data["business_id"] == 1
        assert "password" not in cash_data and "password_hash" not in cash_data

        # 2. Owner creates a Branch Manager assigned to br-mum
        mgr_email = f"mgr.new.{suffix}@aislepilot.in"
        mgr_resp = client.post(
            "/api/users",
            headers=own1_hdrs,
            json={
                "email": mgr_email,
                "full_name": "Aarav Manager",
                "password": staff_pwd,
                "role": "branch_manager",
                "branch_id": "br-mum",
            },
        )
        assert mgr_resp.status_code == 201, mgr_resp.text
        mgr_data = mgr_resp.json()
        created_user_ids.append(mgr_data["id"])
        assert mgr_data["branch_id"] == "br-mum"
        assert mgr_data["business_id"] == 1

        # 3. Duplicate email registration (case-insensitive) is rejected with 409
        dup_resp = client.post(
            "/api/users",
            headers=own1_hdrs,
            json={
                "email": cash_email.upper(),
                "full_name": "Duplicate Cashier",
                "password": staff_pwd,
                "role": "cashier",
                "branch_id": "br-mum",
            },
        )
        assert dup_resp.status_code == 409

        # 4. Security: cross-business branch assignment, reviewer creation, extra fields, and Manager staff creation blocked
        assert (
            client.post(
                "/api/users",
                headers=own1_hdrs,
                json={
                    "email": f"cross.{suffix}@aislepilot.in",
                    "full_name": "Cross Branch",
                    "password": staff_pwd,
                    "role": "cashier",
                    "branch_id": f"br-oth-{suffix}",
                },
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/users",
                headers=own1_hdrs,
                json={
                    "email": f"rev.{suffix}@aislepilot.in",
                    "full_name": "Bad Reviewer",
                    "password": staff_pwd,
                    "role": "reviewer",
                },
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/users",
                headers=own1_hdrs,
                json={
                    "email": f"smuggle.{suffix}@aislepilot.in",
                    "full_name": "Bad Payload",
                    "password": staff_pwd,
                    "role": "cashier",
                    "branch_id": "br-mum",
                    "business_id": 2,
                },
            ).status_code
            == 422
        )
        # Other business Owner cannot view or modify Business 1's employees
        assert all(u["business_id"] != 1 for u in client.get("/api/users", headers=own2_hdrs).json())
        assert (
            client.patch(
                f"/api/users/{cash_data['id']}",
                headers=own2_hdrs,
                json={"is_active": False},
            ).status_code
            == 403
        )

        # 5. Cashier login returns backend-determined POS redirect metadata and cannot access dashboard/modules
        cash_login = client.post(
            "/api/auth/login",
            json={"identifier": cash_email, "password": staff_pwd},
        )
        assert cash_login.status_code == 200
        cash_profile = cash_login.json()["user"]
        assert cash_profile["role"] == "cashier"
        assert cash_profile["default_section"] == "pos-billing"
        assert cash_profile["allowed_sections"] == ["pos-billing"]
        assert cash_profile["branch_id"] == "br-mum"
        cash_hdrs = {"Authorization": f"Bearer {cash_login.json()['access_token']}"}
        for blocked_ep in (
            "/api/dashboard/summary",
            "/api/analytics/summary",
            "/api/inventory",
            "/api/suppliers",
            "/api/purchase-orders",
            "/api/forecasting/products",
            "/api/users",
            "/api/reports/access",
        ):
            assert client.get(blocked_ep, headers=cash_hdrs).status_code == 403

        # 6. Branch Manager login redirects to assigned branch and cannot open Delhi branch details or manage staff
        mgr_login = client.post(
            "/api/auth/login",
            json={"identifier": mgr_email, "password": staff_pwd},
        )
        assert mgr_login.status_code == 200
        mgr_profile = mgr_login.json()["user"]
        assert mgr_profile["role"] == "branch_manager"
        assert mgr_profile["default_section"] == "overview"
        assert mgr_profile["branch_id"] == "br-mum"
        mgr_hdrs = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
        assert client.get("/api/branches/br-mum", headers=mgr_hdrs).status_code == 200
        assert client.get("/api/branches/br-mum", headers=mgr_hdrs).json()["gross_margin_pct"] is None
        assert client.get("/api/branches/br-del", headers=mgr_hdrs).status_code == 403
        assert client.get("/api/analytics/summary?branch_id=br-del", headers=mgr_hdrs).status_code == 403
        assert client.get("/api/inventory?branch_id=br-del", headers=mgr_hdrs).status_code == 403
        assert (
            client.post(
                "/api/users",
                headers=mgr_hdrs,
                json={
                    "email": f"mgr.sneak.{suffix}@aislepilot.in",
                    "full_name": "Sneak Cashier",
                    "password": staff_pwd,
                    "role": "cashier",
                    "branch_id": "br-mum",
                },
            ).status_code
            == 403
        )

        # 7. Deactivated employee cannot log in and active token is revoked immediately
        deact = client.patch(
            f"/api/users/{cash_data['id']}",
            headers=own1_hdrs,
            json={"is_active": False},
        )
        assert deact.status_code == 200 and deact.json()["is_active"] is False
        assert client.get("/api/auth/me", headers=cash_hdrs).status_code == 401
        deact_login = client.post(
            "/api/auth/login",
            json={"identifier": cash_email, "password": staff_pwd},
        )
        assert deact_login.status_code == 403

        # 8. Reactivate + Reset password works and revokes old session
        react = client.patch(
            f"/api/users/{cash_data['id']}",
            headers=own1_hdrs,
            json={"is_active": True},
        )
        assert react.status_code == 200 and react.json()["is_active"] is True
        reset_resp = client.post(
            f"/api/users/{cash_data['id']}/reset-password",
            headers=own1_hdrs,
            json={},
        )
        assert reset_resp.status_code == 200
        temp_pwd = reset_resp.json()["temporary_password"]
        assert temp_pwd and len(temp_pwd) >= 8
        assert (
            client.post(
                "/api/auth/login",
                json={"identifier": cash_email, "password": staff_pwd},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/auth/login",
                json={"identifier": cash_email, "password": temp_pwd},
            ).status_code
            == 200
        )
    finally:
        with SessionLocal() as db:
            if created_user_ids:
                db.execute(delete(UserSession).where(UserSession.user_id.in_(created_user_ids)))
                db.execute(delete(User).where(User.id.in_(created_user_ids)))
            if created_branch_ids:
                db.execute(delete(Branch).where(Branch.id.in_(created_branch_ids)))
            if created_biz_ids:
                db.execute(delete(WorkspaceBusiness).where(WorkspaceBusiness.id.in_(created_biz_ids)))
            db.commit()
