from datetime import timezone
from http.cookies import SimpleCookie
import json
from pathlib import Path
import re
import secrets

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, engine_from_config, event, func, pool, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import auth as auth_routes
from app.core.config import Settings, get_settings, normalize_database_url
from app.core.rbac import Role
from app.core.security import hash_password, verify_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app, create_app
from app.models.entities import Branch, Product, User, UserSession, WorkspaceBusiness
from bootstrap_prod import bootstrap_reviewer, main as bootstrap_main


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _make_sqlite_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    @event.listens_for(factory, "loaded_as_persistent")
    def _coerce_sqlite_utc(_session, instance) -> None:
        # SQLite omits timezone offsets from DateTime(timezone=True); restore UTC for PostgreSQL parity.
        if isinstance(instance, UserSession) and instance.expires_at is not None:
            if instance.expires_at.tzinfo is None:
                instance.expires_at = instance.expires_at.replace(tzinfo=timezone.utc)

    return engine, factory


def test_database_url_normalization_and_alembic_encoded_credentials(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = secrets.token_hex(16)

    encoded_postgres = (
        "postgres://produser:p%40ss%21word@dpg-host.oregon-postgres.render.com:5432/stockly"
        "?sslmode=require"
    )
    postgresql_scheme = (
        "postgresql://produser:prodpass@dpg-host.oregon-postgres.render.com:5432/stockly"
    )
    psycopg_scheme = "postgresql+psycopg://postgres:postgres@localhost:5432/vantage_retail"

    expected_encoded = (
        "postgresql+psycopg://produser:p%40ss%21word@dpg-host.oregon-postgres.render.com:5432/stockly"
        "?sslmode=require"
    )
    assert normalize_database_url(encoded_postgres) == expected_encoded
    assert normalize_database_url(postgresql_scheme) == (
        "postgresql+psycopg://produser:prodpass@dpg-host.oregon-postgres.render.com:5432/stockly"
    )
    assert normalize_database_url(psycopg_scheme) == psycopg_scheme

    s1 = Settings(database_url=encoded_postgres, jwt_secret_key=secret)
    assert s1.database_url == expected_encoded

    parsed = make_url(s1.database_url)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.password == "p@ss!word"
    assert parsed.query.get("sslmode") == "require"

    # Execute backend/alembic/env.py via Alembic's real Config/upgrade(sql=True) pipeline
    alembic_cfg = AlembicConfig(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))

    monkeypatch.setenv("DATABASE_URL", encoded_postgres)
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    get_settings.cache_clear()
    try:
        alembic_command.upgrade(alembic_cfg, "b5d9bf86e07b", sql=True)
    finally:
        get_settings.cache_clear()

    captured_sql = capsys.readouterr().out
    assert alembic_cfg.get_main_option("sqlalchemy.url") == expected_encoded
    section = alembic_cfg.get_section(alembic_cfg.config_ini_section, {})
    assert section["sqlalchemy.url"] == expected_encoded
    alembic_engine = engine_from_config(
        section, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    try:
        assert alembic_engine.url.drivername == "postgresql+psycopg"
        assert alembic_engine.url.password == "p@ss!word"
        assert alembic_engine.url.query.get("sslmode") == "require"
    finally:
        alembic_engine.dispose()
    assert "CREATE TABLE branches" in captured_sql


def test_health_check_success_and_session_closed_on_db_failure() -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    close_calls = {"ok": 0, "broken": 0}

    def _override_ok_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()
            close_calls["ok"] += 1

    class _BrokenSession:
        def __init__(self) -> None:
            self.closed = False

        def execute(self, *_args, **_kwargs):
            raise RuntimeError(
                "connection failed for postgresql+psycopg://secret_user:SuperSecretPass!@db:5432/stockly"
            )

        def close(self) -> None:
            self.closed = True
            close_calls["broken"] += 1

    broken_session = _BrokenSession()

    def _override_broken_db():
        try:
            yield broken_session
        finally:
            broken_session.close()

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_ok_db
        with TestClient(app) as client:
            ok_resp = client.get("/api/health")
            assert ok_resp.status_code == 200
            ok_body = ok_resp.json()
            assert ok_body["status"] == "ok"
            assert ok_body["database"] == "ok"
            assert close_calls["ok"] == 1

        app.dependency_overrides[get_db] = _override_broken_db
        with TestClient(app) as client:
            err_resp = client.get("/api/health")
            assert err_resp.status_code == 503
            err_body = err_resp.json()
            assert err_body["status"] == "error"
            assert err_body["database"] == "unavailable"
            assert broken_session.closed is True
            assert close_calls["broken"] == 1
            raw_text = err_resp.text
            assert "SuperSecretPass" not in raw_text
            assert "secret_user" not in raw_text
            assert "postgresql+psycopg" not in raw_text
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_reviewer_bootstrap_validation_idempotency_and_cli_error_handling(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    initial_pwd = f"Rev!{secrets.token_urlsafe(12)}"
    second_pwd = f"Other!{secrets.token_urlsafe(12)}"

    try:
        with SessionFactory() as db:
            with pytest.raises(RuntimeError, match="APP_ENV=production"):
                bootstrap_reviewer(
                    db,
                    app_env="development",
                    full_name="Prod Reviewer",
                    email="reviewer@stockly-prod.example",
                    password=initial_pwd,
                )

            with pytest.raises(ValueError, match="BOOTSTRAP_REVIEWER_NAME"):
                bootstrap_reviewer(
                    db,
                    app_env="production",
                    full_name=" ",
                    email="reviewer@stockly-prod.example",
                    password=initial_pwd,
                )

            for bad_email in ("not-an-email", "bad@@stockly-prod.example", "user@localhost"):
                with pytest.raises(ValueError, match="BOOTSTRAP_REVIEWER_EMAIL"):
                    bootstrap_reviewer(
                        db,
                        app_env="production",
                        full_name="Prod Reviewer",
                        email=bad_email,
                        password=initial_pwd,
                    )

            with pytest.raises(ValueError, match="whitespace"):
                bootstrap_reviewer(
                    db,
                    app_env="production",
                    full_name="Prod Reviewer",
                    email="reviewer@stockly-prod.example",
                    password="        ",
                )

            with pytest.raises(ValueError, match="BOOTSTRAP_REVIEWER_PASSWORD"):
                bootstrap_reviewer(
                    db,
                    app_env="production",
                    full_name="Prod Reviewer",
                    email="reviewer@stockly-prod.example",
                    password="short",
                )

            with pytest.raises(ValueError, match="BOOTSTRAP_REVIEWER_PASSWORD"):
                bootstrap_reviewer(
                    db,
                    app_env="production",
                    full_name="Prod Reviewer",
                    email="reviewer@stockly-prod.example",
                    password="x" * 129,
                )

            first = bootstrap_reviewer(
                db,
                app_env="production",
                full_name="Prod Reviewer",
                email="Reviewer@Stockly-Prod.example",
                password=initial_pwd,
            )
            assert first.created is True
            assert first.email == "reviewer@stockly-prod.example"

            # Verify no demo workspace/branch/product data was created
            assert db.scalar(select(func.count(WorkspaceBusiness.id))) == 0
            assert db.scalar(select(func.count(Branch.id))) == 0
            assert db.scalar(select(func.count(Product.id))) == 0

            # Re-running with different password must NOT overwrite the existing reviewer password
            second = bootstrap_reviewer(
                db,
                app_env="production",
                full_name="Prod Reviewer",
                email="reviewer@stockly-prod.example",
                password=second_pwd,
            )
            assert second.created is False

            # Re-running with another email must also preserve existing initial reviewer
            third = bootstrap_reviewer(
                db,
                app_env="production",
                full_name="Second Reviewer",
                email="reviewer2@stockly-prod.example",
                password=second_pwd,
            )
            assert third.created is False

            reviewers = list(
                db.scalars(select(User).where(User.role == Role.OWNER_ADMIN)).all()
            )
            assert len(reviewers) == 1
            assert verify_password(initial_pwd, reviewers[0].password_hash)
            assert not verify_password(second_pwd, reviewers[0].password_hash)

            # Existing non-owner email conflict must fail explicitly
            db.add(
                User(
                    username="cashier1",
                    email="owner@stockly-prod.example",
                    full_name="Cashier One",
                    password_hash=hash_password(initial_pwd),
                    role=Role.CASHIER,
                    is_active=True,
                )
            )
            db.commit()

            with pytest.raises(ValueError, match="non-owner"):
                bootstrap_reviewer(
                    db,
                    app_env="production",
                    full_name="Conflict",
                    email="owner@stockly-prod.example",
                    password=initial_pwd,
                )

        # CLI main() cleanly handles missing JWT_SECRET_KEY without traceback
        def _missing_jwt():
            return Settings(_env_file=None, jwt_secret_key="")

        monkeypatch.setattr("bootstrap_prod.get_settings", lambda: Settings(_env_file=None))
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        exit_code = bootstrap_main()
        captured = capsys.readouterr()
        assert exit_code == 1
        assert "Bootstrap aborted:" in captured.err
        assert "jwt_secret_key" in captured.err
    finally:
        engine.dispose()


def test_bootstrapped_reviewer_permissions_and_owner_route_denial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    reviewer_pwd = f"Rev!{secrets.token_urlsafe(12)}"
    test_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        cookie_secure=True,
    )

    with SessionFactory() as db:
        result = bootstrap_reviewer(
            db,
            app_env="production",
            full_name="Initial Reviewer",
            email="reviewer@stockly-prod.example",
            password=reviewer_pwd,
        )
        assert result.created is True

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(auth_routes, "get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.deps.get_settings", lambda: test_settings)

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            login_resp = client.post(
                "/api/auth/login",
                json={"identifier": "reviewer@stockly-prod.example", "password": reviewer_pwd},
            )
            assert login_resp.status_code == 200
            token = login_resp.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            me_resp = client.get("/api/auth/me", headers=headers)
            assert me_resp.status_code == 200
            me = me_resp.json()
            assert me["role"] == "owner_admin"
            assert "verification:review" in me["permissions"]
            assert "verification:view_proofs" in me["permissions"]

            # Owner verification review route succeeds
            assert client.get("/api/verification/queue", headers=headers).status_code == 200

            # Unonboarded Owner has no branches yet (/api/branches empty list)
            branches_resp = client.get("/api/branches", headers=headers)
            assert branches_resp.status_code == 200
            assert branches_resp.json() == []

            # Branch-restricted non-owner operations (Cashier) must be blocked on owner routes
            cashier_pwd = f"Cash!{secrets.token_urlsafe(12)}"
            with SessionFactory() as db:
                db.add(
                    User(
                        username="prod.cashier",
                        email="cashier@stockly-prod.example",
                        full_name="Prod Cashier",
                        password_hash=hash_password(cashier_pwd),
                        role=Role.CASHIER,
                        branch_id="br-test",
                        is_active=True,
                    )
                )
                db.commit()
            c_login = client.post(
                "/api/auth/login",
                json={"identifier": "cashier@stockly-prod.example", "password": cashier_pwd},
            )
            assert c_login.status_code == 200
            c_hdr = {"Authorization": f"Bearer {c_login.json()['access_token']}"}
            for owner_path in (
                "/api/branches/rankings",
                "/api/analytics/summary",
                "/api/products",
                "/api/users",
                "/api/settings",
                "/api/verification/queue",
            ):
                resp = client.get(owner_path, headers=c_hdr)
                assert resp.status_code == 403, f"Expected 403 on {owner_path}, got {resp.status_code}"

            create_branch_resp = client.post(
                "/api/branches",
                headers=c_hdr,
                json={
                    "id": "br-test",
                    "code": "BR-TST",
                    "name": "Test Branch",
                    "city": "Pune",
                    "region": "West",
                    "manager_name": "Manager",
                },
            )
            assert create_branch_resp.status_code == 403
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


@pytest.mark.parametrize("cookie_secure", [True, False])
def test_cookie_login_logout_revocation_and_attributes_match(
    monkeypatch: pytest.MonkeyPatch, cookie_secure: bool
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    test_pwd = f"Auth!{secrets.token_urlsafe(10)}"
    test_settings = Settings(
        app_env="production" if cookie_secure else "development",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        cookie_secure=cookie_secure,
    )

    with SessionFactory() as db:
        db.add(
            User(
                username="prod.tester",
                email="prod.tester@stockly.example",
                full_name="Prod Tester",
                password_hash=hash_password(test_pwd),
                role=Role.OWNER_ADMIN,
                is_active=True,
            )
        )
        db.commit()

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(auth_routes, "get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.deps.get_settings", lambda: test_settings)

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        scheme = "https" if cookie_secure else "http"
        with TestClient(app, base_url=f"{scheme}://testserver") as client:
            login_resp = client.post(
                "/api/auth/login",
                json={"identifier": "prod.tester", "password": test_pwd},
            )
            assert login_resp.status_code == 200
            set_header = login_resp.headers.get("set-cookie", "")
            assert test_settings.cookie_name in set_header

            set_cookie = SimpleCookie()
            set_cookie.load(set_header)
            login_morsel = set_cookie[test_settings.cookie_name]
            issued_cookie_token = login_morsel.value
            assert issued_cookie_token
            assert login_morsel["path"] == "/"
            assert login_morsel["samesite"].lower() == "lax"
            assert bool(login_morsel["httponly"]) is True
            assert bool(login_morsel["secure"]) is cookie_secure

            # Cookie-authenticated request succeeds before logout
            me_before = client.get("/api/auth/me")
            assert me_before.status_code == 200
            assert me_before.json()["username"] == "prod.tester"

            # Logout using cookie-based auth (no Authorization header)
            logout_resp = client.post("/api/auth/logout")
            assert logout_resp.status_code == 200
            del_header = logout_resp.headers.get("set-cookie", "")
            assert test_settings.cookie_name in del_header

            del_cookie = SimpleCookie()
            del_cookie.load(del_header)
            logout_morsel = del_cookie[test_settings.cookie_name]
            assert logout_morsel.value == ""
            assert logout_morsel["max-age"] == "0"
            assert logout_morsel["path"] == login_morsel["path"]
            assert logout_morsel["samesite"].lower() == login_morsel["samesite"].lower()
            assert bool(logout_morsel["httponly"]) is bool(login_morsel["httponly"])
            assert bool(logout_morsel["secure"]) is cookie_secure

            # Client cookie jar should now be cleared -> /api/auth/me returns 401
            assert client.get("/api/auth/me").status_code == 401

        # Replaying the revoked cookie value directly must also fail with 401
        with TestClient(app, base_url=f"{scheme}://testserver") as replay_client:
            replay_client.cookies.set(test_settings.cookie_name, issued_cookie_token)
            assert replay_client.get("/api/auth/me").status_code == 401
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_production_openapi_docs_disabled_and_dev_enabled() -> None:
    secret = secrets.token_hex(32)
    prod_app = create_app(
        Settings(
            app_env="production",
            database_url="sqlite:///:memory:",
            jwt_secret_key=secret,
        )
    )
    dev_app = create_app(
        Settings(
            app_env="development",
            database_url="sqlite:///:memory:",
            jwt_secret_key=secret,
        )
    )

    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404

    with TestClient(dev_app) as dev_client:
        assert dev_client.get("/docs").status_code == 200
        assert dev_client.get("/openapi.json").status_code == 200


def test_vercel_rewrites_and_runtime_pinning() -> None:
    vercel_cfg = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
    rewrites = vercel_cfg["rewrites"]
    assert len(rewrites) == 2
    assert rewrites[0]["source"] == "/api/:path*"
    assert rewrites[0]["destination"] == "https://stockly-u2me.onrender.com/api/:path*"

    spa_source = rewrites[1]["source"]
    assert rewrites[1]["destination"] == "/index.html"
    assert spa_source == "/((?!api(?:/|$)).*)"

    # Verify regex semantics: /api and /api/* never match SPA fallback; app routes do
    spa_pattern = re.compile(rf"^{spa_source}$")
    assert spa_pattern.match("/api") is None
    assert spa_pattern.match("/api/") is None
    assert spa_pattern.match("/api/health") is None
    assert spa_pattern.match("/api/auth/login") is None
    assert spa_pattern.match("/") is not None
    assert spa_pattern.match("/login") is not None
    assert spa_pattern.match("/dashboard") is not None
    assert spa_pattern.match("/appliances") is not None

    root_py = (REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    backend_py = (BACKEND_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    assert root_py.startswith("3.13")
    assert backend_py == root_py

    pkg = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    assert pkg["engines"]["node"] == ">=20.0.0"
