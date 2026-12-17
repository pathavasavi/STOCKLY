import base64
from datetime import timezone
import hashlib
from io import BytesIO
import logging
import os
from pathlib import Path
import secrets
import struct
import subprocess
import sys
from typing import Any, Dict, Optional
import zlib

from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.rbac import Role
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.entities import (
    Branch,
    User,
    UserSession,
    VerificationDocument,
    WorkspaceBusiness,
)
from app.services import storage as storage_service
from app.services.storage import (
    LocalStorageBackend,
    R2StorageBackend,
    StorageConfigurationError,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
    build_verification_object_key,
    get_storage_backend,
)
from migrate_local_uploads_to_r2 import migrate_local_uploads_to_r2

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ISOLATED_R2_MIG_DB = f"stockly_pytest_r2_mig_{os.getpid()}"


def _make_png_bytes(width: int = 360, height: int = 240, *, seed_shift: int = 0) -> bytes:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            nx = x / max(1, width - 1)
            ny = y / max(1, height - 1)
            if ny < 0.35:
                r = 45 if int(nx * 10) % 2 == 0 else 235
                g = 60 if int(nx * 10) % 2 == 0 else 210
                b = 185
            elif nx < 0.5:
                r, g, b = 220, 135, 70
            else:
                r, g, b = 30, 50, 95
            row.extend(
                (
                    max(0, min(255, r + seed_shift)),
                    max(0, min(255, g + seed_shift)),
                    max(0, min(255, b + seed_shift)),
                )
            )
        rows.append(bytes(row))
    raw_data = b"".join(rows)

    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw_data))
        + _chunk(b"IEND", b"")
    )


def _make_png_b64(width: int = 360, height: int = 240, *, seed_shift: int = 0) -> str:
    return base64.b64encode(_make_png_bytes(width, height, seed_shift=seed_shift)).decode("ascii")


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
        if isinstance(instance, UserSession) and instance.expires_at is not None:
            if instance.expires_at.tzinfo is None:
                instance.expires_at = instance.expires_at.replace(tzinfo=timezone.utc)

    return engine, factory


class _FakeS3Client:
    """In-memory S3/R2 stub emitting real botocore exceptions on missing/outage conditions."""

    def __init__(self) -> None:
        self.objects: Dict[tuple[str, str], Dict[str, Any]] = {}
        self.fail_on_put: Optional[Exception] = None
        self.fail_on_get: Optional[Exception] = None
        self.fail_on_delete: Optional[Exception] = None
        self.put_calls: list[str] = []
        self.delete_calls: list[str] = []

    def put_object(self, *, Bucket: str, Key: str, Body: BytesIO, ContentLength: int, ContentType: str, Metadata: Dict[str, str]):
        self.put_calls.append(Key)
        if self.fail_on_put is not None:
            raise self.fail_on_put
        data = Body.read()
        etag = hashlib.md5(data).hexdigest()
        self.objects[(Bucket, Key)] = {
            "data": data,
            "content_type": ContentType,
            "metadata": dict(Metadata),
            "etag": etag,
        }
        return {"ETag": f'"{etag}"'}

    def get_object(self, *, Bucket: str, Key: str):
        if self.fail_on_get is not None:
            raise self.fail_on_get
        item = self.objects.get((Bucket, Key))
        if item is None:
            raise ClientError(
                {
                    "Error": {"Code": "NoSuchKey", "Message": "The specified key does not exist."},
                    "ResponseMetadata": {"HTTPStatusCode": 404},
                },
                "GetObject",
            )
        return {
            "Body": BytesIO(item["data"]),
            "ContentLength": len(item["data"]),
            "ContentType": item["content_type"],
            "ETag": f'"{item["etag"]}"',
            "Metadata": item["metadata"],
        }

    def head_object(self, *, Bucket: str, Key: str):
        item = self.objects.get((Bucket, Key))
        if item is None:
            raise ClientError(
                {
                    "Error": {"Code": "404", "Message": "Not Found"},
                    "ResponseMetadata": {"HTTPStatusCode": 404},
                },
                "HeadObject",
            )
        return {
            "ContentLength": len(item["data"]),
            "ETag": f'"{item["etag"]}"',
            "Metadata": item["metadata"],
        }

    def delete_object(self, *, Bucket: str, Key: str):
        self.delete_calls.append(Key)
        if self.fail_on_delete is not None:
            raise self.fail_on_delete
        self.objects.pop((Bucket, Key), None)
        return {}


def test_local_storage_backend_crud_and_path_traversal_protection(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    payload = _make_png_bytes()

    key = build_verification_object_key(
        business_id=7,
        branch_id="../bad/branch",
        doc_type="branch_storefront",
        extension="jpeg",
    )
    assert key.startswith("verification/biz-7/bad-branch/branch_storefront/")
    assert key.endswith(".jpg")
    assert ".." not in key

    info = backend.put_bytes(key, payload, content_type="image/jpeg")
    assert info.backend == "local"
    assert info.size_bytes == len(payload)
    assert (tmp_path / key).is_file()

    assert b"".join(backend.open_stream(key)) == payload
    assert backend.get_bytes(key) == payload
    assert backend.head_object(key).size_bytes == len(payload)

    with pytest.raises(StorageError):
        backend.get_bytes("../../etc/passwd")

    backend.delete_object(key)
    assert not (tmp_path / key).exists()
    with pytest.raises(StorageObjectNotFoundError):
        backend.open_stream(key)


def test_r2_storage_backend_crud_missing_and_outage_handling() -> None:
    with pytest.raises(StorageConfigurationError):
        R2StorageBackend(
            endpoint_url="",
            bucket_name="bucket",
            access_key_id="key",
            secret_access_key="secret",
        )

    fake_client = _FakeS3Client()
    r2 = R2StorageBackend(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        bucket_name="stockly-private-test",
        access_key_id="AKIATESTKEY",
        secret_access_key="SUPER_SECRET_R2_TOKEN",
        client=fake_client,
    )
    payload = _make_png_bytes()
    key = "verification/biz-3/br-1/branch_storefront/test.png"

    stored = r2.put_bytes(key, payload, content_type="image/png")
    assert stored.backend == "r2"
    assert stored.size_bytes == len(payload)
    assert b"".join(r2.open_stream(key)) == payload
    assert r2.head_object(key).size_bytes == len(payload)

    r2.delete_object(key)
    with pytest.raises(StorageObjectNotFoundError):
        r2.open_stream(key)

    # Connection outage must raise StorageUnavailableError without exposing credentials
    fake_client.fail_on_get = EndpointConnectionError(endpoint_url="https://acct.r2.cloudflarestorage.com")
    with pytest.raises(StorageUnavailableError) as exc_info:
        r2.open_stream(key)
    assert "SUPER_SECRET_R2_TOKEN" not in str(exc_info.value)
    assert "AKIATESTKEY" not in str(exc_info.value)

    fake_client.fail_on_put = ClientError(
        {"Error": {"Code": "InternalError", "Message": "Down"}, "ResponseMetadata": {"HTTPStatusCode": 500}},
        "PutObject",
    )
    with pytest.raises(StorageUnavailableError):
        r2.put_bytes(key, payload, content_type="image/png")


def test_r2_authenticated_access_rbac_tenant_isolation_and_error_states(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_client = _FakeS3Client()
    r2_backend = R2StorageBackend(
        endpoint_url="https://acct-secret.r2.cloudflarestorage.com",
        bucket_name="stockly-private-prod",
        access_key_id="SECRET_R2_ACCESS_ID",
        secret_access_key="SECRET_R2_ACCESS_KEY_VALUE",
        client=fake_client,
    )

    test_pwd = f"R2!{secrets.token_urlsafe(10)}"
    with SessionFactory() as db:
        reviewer = User(
            username="r2.reviewer",
            email="reviewer@r2test.example",
            full_name="Reviewer",
            password_hash=hash_password(test_pwd),
            role=Role.OWNER_ADMIN,
            is_active=True,
        )
        other_biz = WorkspaceBusiness(
            business_name="Other Biz",
            trade_name="Other Biz",
            registration_number="REG-OTHER-2",
            business_category="Retail",
            registered_address="Delhi",
            contact_phone="9999999999",
            contact_email="other@r2test.example",
            challenge_code="AP-9999",
            verification_status="Approved",
        )
        db.add_all([reviewer, other_biz])
        db.flush()
        other_owner = User(
            username="r2.other_owner",
            email="other.owner@r2test.example",
            full_name="Other Owner",
            password_hash=hash_password(test_pwd),
            role=Role.OWNER_ADMIN,
            business_id=other_biz.id,
            is_active=True,
        )
        other_branch = Branch(
            id="br-other-2",
            code="OTH-01",
            name="Other Branch",
            city="Delhi",
            region="North",
            manager_name="Other Mgr",
            business_id=other_biz.id,
            verification_status="Approved",
            is_active=True,
        )
        db.add_all([other_owner, other_branch])
        db.commit()

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    def _fake_get_storage_backend(backend_name=None, settings_override=None):
        if backend_name in (None, "r2"):
            return r2_backend
        raise StorageConfigurationError("Unexpected local backend in R2 test")

    monkeypatch.setattr("app.api.routes.verification.get_storage_backend", _fake_get_storage_backend)
    monkeypatch.setattr("app.services.verification.get_storage_backend", _fake_get_storage_backend)
    monkeypatch.setattr(
        "app.services.verification.get_settings",
        lambda: Settings(
            app_env="production",
            database_url="sqlite:///:memory:",
            jwt_secret_key=secrets.token_hex(32),
            storage_backend="r2",
            r2_key_prefix="verification",
        ),
    )

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            sf_bytes = _make_png_bytes(360, 240, seed_shift=0)
            int_bytes = _make_png_bytes(360, 240, seed_shift=25)
            addr_bytes = _make_png_bytes(360, 240, seed_shift=50)
            biz_bytes = _make_png_bytes(360, 240, seed_shift=75)

            reg_resp = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "R2 Owner",
                    "username": "r2.owner1",
                    "email": "owner1@r2test.example",
                    "password": test_pwd,
                    "business_name": "Stockly R2 Test Biz",
                    "trade_name": "R2 Test Mart",
                    "registration_number": "CIN-R2-001",
                    "business_category": "Groceries",
                    "registered_address": "10 MG Road, Pune 411001",
                    "contact_phone": "+91 98200 12345",
                    "challenge_code": "AP-4321",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "../../evil_name.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(biz_bytes).decode("ascii"),
                    },
                    "branches": [
                        {
                            "code": "PUN-R2",
                            "name": "Pune R2 Branch",
                            "city": "Pune",
                            "region": "West",
                            "street_address": "10 MG Road, Pune",
                            "monthly_target": 1500000,
                            "storefront_photo": {
                                "doc_type": "branch_storefront",
                                "file_name": "front.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(sf_bytes).decode("ascii"),
                                "challenge_code_confirmed": True,
                            },
                            "interior_photo": {
                                "doc_type": "branch_interior",
                                "file_name": "inside.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(int_bytes).decode("ascii"),
                            },
                            "address_proof": {
                                "doc_type": "branch_address_proof",
                                "file_name": "lease.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(addr_bytes).decode("ascii"),
                            },
                        }
                    ],
                },
            )
            assert reg_resp.status_code == 201, reg_resp.text
            reg_body = reg_resp.json()
            reg_raw = reg_resp.text
            assert "SECRET_R2_ACCESS" not in reg_raw
            assert "r2.cloudflarestorage.com" not in reg_raw
            assert "storage_key" not in reg_raw
            assert "storage_path" not in reg_raw
            assert "evil_name" not in " ".join(k for _, k in fake_client.objects.keys())
            assert len(fake_client.objects) == 4

            biz_id = reg_body["id"]
            branch_id = reg_body["branches"][0]["id"]
            sf_doc_id = next(
                d["id"] for d in reg_body["branches"][0]["documents"] if d["doc_type"] == "branch_storefront"
            )
            biz_proof_id = reg_body["business_documents"][0]["id"]

            # Create manager & cashier for approved biz_id testing
            with SessionFactory() as db:
                mgr = User(
                    username="r2.mgr1",
                    email="mgr1@r2test.example",
                    full_name="R2 Manager",
                    password_hash=hash_password(test_pwd),
                    role=Role.BRANCH_MANAGER,
                    branch_id=branch_id,
                    business_id=biz_id,
                    is_active=True,
                )
                cashier = User(
                    username="r2.cashier1",
                    email="cash1@r2test.example",
                    full_name="R2 Cashier",
                    password_hash=hash_password(test_pwd),
                    role=Role.CASHIER,
                    branch_id=branch_id,
                    business_id=biz_id,
                    is_active=True,
                )
                db.add_all([mgr, cashier])
                db.commit()

            def _login(u: str) -> Dict[str, str]:
                r = client.post("/api/auth/login", json={"identifier": u, "password": test_pwd})
                assert r.status_code == 200
                client.cookies.clear()
                return {"Authorization": f"Bearer {r.json()['access_token']}"}

            rev_hdr = _login("r2.reviewer")
            owner_hdr = _login("r2.owner1")
            other_hdr = _login("r2.other_owner")
            mgr_hdr = _login("r2.mgr1")
            cash_hdr = _login("r2.cashier1")

            # Unauthenticated -> 401
            assert client.get(f"/api/verification/documents/{sf_doc_id}/file").status_code == 401
            assert client.get(f"/api/branches/{branch_id}/photo").status_code == 401

            # Reviewer & owning owner can read proof documents; manager, cashier, and other business denied (403)
            rev_dl = client.get(f"/api/verification/documents/{biz_proof_id}/file", headers=rev_hdr)
            assert rev_dl.status_code == 200
            assert rev_dl.content == biz_bytes
            assert rev_dl.headers.get("x-content-type-options") == "nosniff"
            assert "no-store" in (rev_dl.headers.get("cache-control") or "")

            own_dl = client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=owner_hdr)
            assert own_dl.status_code == 200
            assert own_dl.content == sf_bytes

            assert client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=other_hdr).status_code == 403
            assert client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=mgr_hdr).status_code == 403
            assert client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=cash_hdr).status_code == 403

            # Unapproved workspace must be denied (403) before business approval
            assert client.get(f"/api/branches/{branch_id}/photo", headers=owner_hdr).status_code == 403

            # Approve business so branch storefront photo activates
            appr = client.post(
                f"/api/verification/businesses/{biz_id}/review",
                headers=rev_hdr,
                json={"decision": "Approved", "notes": "Verified"},
            )
            assert appr.status_code == 200

            # Approved business with an unapproved/pending branch must return 404 for branch photo
            with SessionFactory() as db:
                pending_br = Branch(
                    id="br-pending-2",
                    code="PND-01",
                    name="Pending Branch",
                    city="Pune",
                    region="West",
                    manager_name="Mgr",
                    business_id=biz_id,
                    verification_status="Pending",
                    verified_storefront_doc_id=sf_doc_id,
                    is_active=False,
                )
                db.add(pending_br)
                db.commit()
            assert client.get("/api/branches/br-pending-2/photo", headers=owner_hdr).status_code == 404

            # Approved photo: owner & manager allowed; cashier and other business denied (403)
            own_photo = client.get(f"/api/branches/{branch_id}/photo", headers=owner_hdr)
            assert own_photo.status_code == 200 and own_photo.content == sf_bytes
            mgr_photo = client.get(f"/api/branches/{branch_id}/photo", headers=mgr_hdr)
            assert mgr_photo.status_code == 200 and mgr_photo.content == sf_bytes
            assert client.get(f"/api/branches/{branch_id}/photo", headers=cash_hdr).status_code == 403
            assert client.get(f"/api/branches/{branch_id}/photo", headers=other_hdr).status_code == 403

            # Non-branch_storefront doc linked to verified_storefront_doc_id must be rejected (404)
            with SessionFactory() as db:
                br = db.get(Branch, branch_id)
                br.verified_storefront_doc_id = biz_proof_id
                db.commit()
            assert client.get(f"/api/branches/{branch_id}/photo", headers=owner_hdr).status_code == 404

            # Cross-business doc linked to verified_storefront_doc_id must also be rejected (404)
            with SessionFactory() as db:
                cross_doc = VerificationDocument(
                    business_id=other_biz.id,
                    doc_type="branch_storefront",
                    file_name="other.png",
                    mime_type="image/png",
                    file_size_bytes=len(sf_bytes),
                    storage_backend="r2",
                    storage_key="verification/biz-other/other.png",
                    storage_path="verification/biz-other/other.png",
                    sha256_hash="f" * 64,
                )
                db.add(cross_doc)
                db.flush()
                br = db.get(Branch, branch_id)
                br.verified_storefront_doc_id = cross_doc.id
                db.commit()
            assert client.get(f"/api/branches/{branch_id}/photo", headers=owner_hdr).status_code == 404

            # Restore storefront doc id and simulate missing R2 object -> sanitized 404
            with SessionFactory() as db:
                br = db.get(Branch, branch_id)
                br.verified_storefront_doc_id = sf_doc_id
                sf_row = db.get(VerificationDocument, sf_doc_id)
                sf_key = sf_row.storage_key
                db.commit()

            fake_client.objects.pop(("stockly-private-prod", sf_key), None)
            missing_resp = client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=rev_hdr)
            assert missing_resp.status_code == 404
            assert "r2" not in missing_resp.text.lower()
            assert client.get(f"/api/branches/{branch_id}/photo", headers=owner_hdr).status_code == 404

            # Simulate R2 service outage -> sanitized 503 without leaking credentials or URLs
            fake_client.fail_on_get = EndpointConnectionError(
                endpoint_url="https://acct-secret.r2.cloudflarestorage.com"
            )
            outage_resp = client.get(f"/api/verification/documents/{biz_proof_id}/file", headers=rev_hdr)
            assert outage_resp.status_code == 503
            assert "SECRET_R2_ACCESS" not in outage_resp.text
            assert "acct-secret" not in outage_resp.text
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_r2_upload_rollback_and_db_commit_failure_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_client = _FakeS3Client()
    r2_backend = R2StorageBackend(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        bucket_name="stockly-private-prod",
        access_key_id="K",
        secret_access_key="S",
        client=fake_client,
    )

    monkeypatch.setattr("app.api.routes.verification.get_storage_backend", lambda *a, **kw: r2_backend)
    monkeypatch.setattr("app.services.verification.get_storage_backend", lambda *a, **kw: r2_backend)

    # Case 1: validation failure on a later file cleans up earlier R2 uploads
    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            valid_img = _make_png_b64(360, 240, seed_shift=10)
            bad_b64 = base64.b64encode(b"not-a-valid-image").decode("ascii")
            resp = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "Rollback Owner",
                    "username": "rb.owner",
                    "email": "rb@r2test.example",
                    "password": "StrongPassword!123",
                    "business_name": "Rollback Biz",
                    "trade_name": "Rollback Mart",
                    "registration_number": "CIN-RB-1",
                    "business_category": "Retail",
                    "registered_address": "10 Main St, Mumbai",
                    "contact_phone": "+91 98200 12345",
                    "challenge_code": "AP-1111",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                    "branches": [
                        {
                            "code": "RB-01",
                            "name": "Rollback Branch",
                            "city": "Mumbai",
                            "region": "West",
                            "street_address": "10 Main St, Mumbai",
                            "monthly_target": 1000000,
                            "storefront_photo": {
                                "doc_type": "branch_storefront",
                                "file_name": "front.png",
                                "mime_type": "image/png",
                                "file_base64": valid_img,
                                "challenge_code_confirmed": True,
                            },
                            "interior_photo": {
                                "doc_type": "branch_interior",
                                "file_name": "bad.png",
                                "mime_type": "image/png",
                                "file_base64": bad_b64,
                            },
                            "address_proof": {
                                "doc_type": "branch_address_proof",
                                "file_name": "addr.png",
                                "mime_type": "image/png",
                                "file_base64": valid_img,
                            },
                        }
                    ],
                },
            )
            assert resp.status_code == 422
            assert len(fake_client.put_calls) == 2
            assert len(fake_client.delete_calls) == 2
            assert len(fake_client.objects) == 0

        # Case 2: DB commit() failure cleans up all uploaded R2 objects AND never masks original error even if cleanup fails
        class _CommitFailingSession(Session):
            def commit(self) -> None:
                raise RuntimeError("Simulated database commit failure")

        failing_factory = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            class_=_CommitFailingSession,
        )

        def _override_commit_fail_db():
            db = failing_factory()
            try:
                yield db
            finally:
                db.close()

        fake_client.put_calls.clear()
        fake_client.delete_calls.clear()
        fake_client.fail_on_delete = RuntimeError("Cleanup network glitch")
        app.dependency_overrides[get_db] = _override_commit_fail_db

        with TestClient(app, raise_server_exceptions=True) as client:
            valid_img = _make_png_b64(360, 240, seed_shift=20)
            with pytest.raises(RuntimeError, match="Simulated database commit failure"):
                client.post(
                    "/api/auth/register-workspace",
                    json={
                        "full_name": "CommitFail Owner",
                        "username": "cf.owner",
                        "email": "cf@r2test.example",
                        "password": "StrongPassword!123",
                        "business_name": "CommitFail Biz",
                        "trade_name": "CommitFail Mart",
                        "registration_number": "CIN-CF-1",
                        "business_category": "Retail",
                        "registered_address": "10 Main St, Mumbai",
                        "contact_phone": "+91 98200 12345",
                        "challenge_code": "AP-2222",
                        "business_proof": {
                            "doc_type": "business_proof",
                            "file_name": "biz.png",
                            "mime_type": "image/png",
                            "file_base64": valid_img,
                        },
                        "branches": [
                            {
                                "code": "CF-01",
                                "name": "CF Branch",
                                "city": "Mumbai",
                                "region": "West",
                                "street_address": "10 Main St, Mumbai",
                                "monthly_target": 1000000,
                                "storefront_photo": {
                                    "doc_type": "branch_storefront",
                                    "file_name": "front.png",
                                    "mime_type": "image/png",
                                    "file_base64": valid_img,
                                    "challenge_code_confirmed": True,
                                },
                                "interior_photo": {
                                    "doc_type": "branch_interior",
                                    "file_name": "inside.png",
                                    "mime_type": "image/png",
                                    "file_base64": valid_img,
                                },
                                "address_proof": {
                                    "doc_type": "branch_address_proof",
                                    "file_name": "addr.png",
                                    "mime_type": "image/png",
                                    "file_base64": valid_img,
                                },
                            }
                        ],
                    },
                )
            assert len(fake_client.put_calls) == 4
            assert len(fake_client.delete_calls) == 4
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_local_to_r2_backfill_dry_run_idempotency_and_failures(tmp_path: Path) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    local_backend = LocalStorageBackend(tmp_path)
    fake_client = _FakeS3Client()
    r2_backend = R2StorageBackend(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        bucket_name="stockly-private-prod",
        access_key_id="K",
        secret_access_key="S",
        client=fake_client,
    )

    good_bytes = _make_png_bytes(320, 240, seed_shift=5)
    good_sha = hashlib.sha256(good_bytes).hexdigest()
    good_rel_key = "verification/existing-good.png"
    local_backend.put_bytes(good_rel_key, good_bytes, content_type="image/png")

    bad_bytes = _make_png_bytes(320, 240, seed_shift=15)
    bad_rel_key = "verification/corrupt.png"
    local_backend.put_bytes(bad_rel_key, bad_bytes, content_type="image/png")

    try:
        with SessionFactory() as db:
            doc_good = VerificationDocument(
                business_id=1,
                doc_type="business_proof",
                file_name="good.png",
                mime_type="image/png",
                file_size_bytes=len(good_bytes),
                storage_backend="local",
                storage_key=good_rel_key,
                storage_path=str(tmp_path / good_rel_key),
                sha256_hash=good_sha,
            )
            doc_tampered = VerificationDocument(
                business_id=1,
                doc_type="branch_storefront",
                file_name="bad.png",
                mime_type="image/png",
                file_size_bytes=len(bad_bytes),
                storage_backend="local",
                storage_key=bad_rel_key,
                storage_path=str(tmp_path / bad_rel_key),
                sha256_hash="0" * 64,  # mismatch against local file bytes
            )
            db.add_all([doc_good, doc_tampered])
            db.commit()
            good_id = doc_good.id
            tampered_id = doc_tampered.id

        # 1. Dry-run must upload nothing and leave DB untouched
        with SessionFactory() as db:
            dry = migrate_local_uploads_to_r2(
                db, local_backend=local_backend, r2_backend=None, execute=False
            )
            assert dry.execute is False
            assert dry.dry_run_ready == 1
            assert dry.failed == 1
            assert dry.migrated == 0
            assert len(fake_client.objects) == 0
            assert db.get(VerificationDocument, good_id).storage_backend == "local"

        # 2. DB commit failure preserves local file and keeps row as 'local'
        commit_fail_bytes = _make_png_bytes(320, 240, seed_shift=33)
        cf_key = "verification/commit-fail.png"
        local_backend.put_bytes(cf_key, commit_fail_bytes, content_type="image/png")
        with SessionFactory() as db:
            db.add(
                VerificationDocument(
                    business_id=1,
                    doc_type="business_proof",
                    file_name="cf.png",
                    mime_type="image/png",
                    file_size_bytes=len(commit_fail_bytes),
                    storage_backend="local",
                    storage_key=cf_key,
                    storage_path=str(tmp_path / cf_key),
                    sha256_hash=hashlib.sha256(commit_fail_bytes).hexdigest(),
                )
            )
            db.commit()

        class _CommitErrorSession(Session):
            def commit(self) -> None:
                raise RuntimeError("DB write error")

        fail_factory = sessionmaker(
            bind=engine, autocommit=False, autoflush=False, expire_on_commit=False, class_=_CommitErrorSession
        )
        with fail_factory() as db:
            rep_cf = migrate_local_uploads_to_r2(
                db, local_backend=local_backend, r2_backend=r2_backend, execute=True
            )
            assert rep_cf.migrated == 0
            assert rep_cf.failed >= 1
            assert (tmp_path / good_rel_key).is_file()
            assert (tmp_path / cf_key).is_file()

        with SessionFactory() as db:
            assert db.get(VerificationDocument, good_id).storage_backend == "local"

        # 3. Clean --execute run migrates valid rows, verifies post-upload SHA-256, preserves local files
        with SessionFactory() as db:
            exec_rep = migrate_local_uploads_to_r2(
                db, local_backend=local_backend, r2_backend=r2_backend, execute=True
            )
            assert exec_rep.migrated == 2
            assert exec_rep.failed == 1  # doc_tampered
            assert db.get(VerificationDocument, good_id).storage_backend == "r2"
            assert db.get(VerificationDocument, tampered_id).storage_backend == "local"
            assert (tmp_path / good_rel_key).read_bytes() == good_bytes

        # 4. Re-running execute is idempotent and skips already-migrated rows
        fake_client.put_calls.clear()
        with SessionFactory() as db:
            rerun = migrate_local_uploads_to_r2(
                db, local_backend=local_backend, r2_backend=r2_backend, execute=True
            )
            assert rerun.already_r2 == 2
            assert rerun.migrated == 0
            assert len(fake_client.put_calls) == 0
    finally:
        engine.dispose()


def test_phase2_alembic_upgrade_and_downgrade_on_disposable_postgres() -> None:
    """Verify migration 9d4f8c2a6b11 upgrades from 7c41f9b2a1e3, preserves legacy docs, and downgrades cleanly."""
    base_url = make_url(get_settings().database_url)
    admin_url = base_url.set(database="postgres")
    mig_url = base_url.set(database=ISOLATED_R2_MIG_DB)
    assert "vantage_retail" not in mig_url.render_as_string(hide_password=False)

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    mig_engine = create_engine(mig_url, pool_pre_ping=True)
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_R2_MIG_DB}"'))
            conn.execute(text(f'CREATE DATABASE "{ISOLATED_R2_MIG_DB}"'))

        alembic_bin = str(Path(sys.executable).parent / "alembic")
        mig_env = {
            **os.environ,
            "DATABASE_URL": mig_url.render_as_string(hide_password=False),
        }

        subprocess.run(
            [alembic_bin, "upgrade", "7c41f9b2a1e3"],
            cwd=str(BACKEND_ROOT),
            env=mig_env,
            check=True,
        )

        with mig_engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT INTO users (id, username, email, full_name, password_hash, role, is_active, created_at, updated_at)
                    VALUES (1, 'r2mig_u', 'r2mig@example.com', 'Mig Owner', 'x', 'owner_admin', true, NOW(), NOW());
                    INSERT INTO workspace_businesses (id, owner_user_id, business_name, trade_name, registration_number, business_category, registered_address, contact_phone, contact_email, challenge_code, verification_status, created_at, updated_at)
                    VALUES (1, 1, 'Mig Biz', 'Mig', 'REG-MIG-1', 'Retail', 'Addr', '123456', 'm@example.com', 'AP-1', 'Approved', NOW(), NOW());
                    INSERT INTO verification_documents (id, business_id, branch_id, uploaded_by_user_id, doc_type, file_name, mime_type, file_size_bytes, storage_path, sha256_hash, quality_status, duplicate_status, challenge_code_confirmed, is_suspicious, verification_status, created_at)
                    VALUES (11, 1, NULL, 1, 'business_proof', 'proof.png', 'image/png', 1024, '/tmp/legacy/uploads/verification/legacy_file.png', 'abc123', 'Valid', 'Unique', false, false, 'Approved', NOW()),
                           (12, 1, NULL, 1, 'business_proof', 'nested.png', 'image/png', 1024, '/home/uploads/app/uploads/verification/nested.png', 'def456', 'Valid', 'Unique', false, false, 'Approved', NOW());
                    """
                )
            )

        # Upgrade to head (9d4f8c2a6b11) and verify legacy row remains readable with backfilled storage_key
        subprocess.run(
            [alembic_bin, "upgrade", "head"],
            cwd=str(BACKEND_ROOT),
            env=mig_env,
            check=True,
        )
        with mig_engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT storage_backend, storage_key, storage_path, file_name "
                    "FROM verification_documents WHERE id = 11"
                )
            ).mappings().first()
            assert row is not None
            assert row["storage_backend"] == "local"
            assert row["storage_key"] == "verification/legacy_file.png"
            assert row["storage_path"] == "/tmp/legacy/uploads/verification/legacy_file.png"
            assert row["file_name"] == "proof.png"

            row_nested = conn.execute(
                text(
                    "SELECT storage_backend, storage_key "
                    "FROM verification_documents WHERE id = 12"
                )
            ).mappings().first()
            assert row_nested is not None
            assert row_nested["storage_backend"] == "local"
            assert row_nested["storage_key"] == "verification/nested.png"

        # Verify reverse downgrade + re-upgrade cleanly preserves existing VerificationDocument row
        subprocess.run(
            [alembic_bin, "downgrade", "7c41f9b2a1e3"],
            cwd=str(BACKEND_ROOT),
            env=mig_env,
            check=True,
        )
        with mig_engine.connect() as conn:
            cols = {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'verification_documents'"
                    )
                ).all()
            }
            assert "storage_backend" not in cols
            assert "storage_key" not in cols
            assert "storage_path" in cols

        subprocess.run(
            [alembic_bin, "upgrade", "head"],
            cwd=str(BACKEND_ROOT),
            env=mig_env,
            check=True,
        )
    finally:
        mig_engine.dispose()
        with admin_engine.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    f"WHERE datname = '{ISOLATED_R2_MIG_DB}' AND pid <> pg_backend_pid()"
                )
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{ISOLATED_R2_MIG_DB}"'))
        admin_engine.dispose()


def test_incomplete_r2_config_returns_sanitized_503_on_all_upload_endpoints(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    test_pwd = f"Mis!{secrets.token_urlsafe(10)}"

    # Deliberately configure STORAGE_BACKEND=r2 with partial/missing credentials
    incomplete_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        storage_backend="r2",
        storage_local_root=str(tmp_path),
        r2_endpoint_url="https://leaky-endpoint.r2.cloudflarestorage.com",
        r2_bucket_name="leaky-bucket-name",
        r2_access_key_id="LEAKY_ACCESS_ID",
        r2_secret_access_key="",  # missing secret key
    )

    with SessionFactory() as db:
        pending_biz = WorkspaceBusiness(
            business_name="Pending Resubmit Biz",
            trade_name="Pending Mart",
            registration_number="REG-PND-503",
            business_category="Retail",
            registered_address="123 MG Road",
            contact_phone="9820012345",
            contact_email="pending@r2mis.example",
            challenge_code="AP-OLD1",
            verification_status="Resubmission required",
        )
        approved_biz = WorkspaceBusiness(
            business_name="Approved BranchAdd Biz",
            trade_name="Approved Mart",
            registration_number="REG-APP-503",
            business_category="Retail",
            registered_address="456 MG Road",
            contact_phone="9820054321",
            contact_email="approved@r2mis.example",
            challenge_code="AP-APP1",
            verification_status="Approved",
        )
        db.add_all([pending_biz, approved_biz])
        db.flush()

        pending_owner = User(
            username="mis.pending_owner",
            email="pending@r2mis.example",
            full_name="Pending Owner",
            password_hash=hash_password(test_pwd),
            role=Role.OWNER_ADMIN,
            business_id=pending_biz.id,
            is_active=True,
        )
        approved_owner = User(
            username="mis.approved_owner",
            email="approved@r2mis.example",
            full_name="Approved Owner",
            password_hash=hash_password(test_pwd),
            role=Role.OWNER_ADMIN,
            business_id=approved_biz.id,
            is_active=True,
        )
        cashier = User(
            username="mis.cashier",
            email="cashier@r2mis.example",
            full_name="Approved Cashier",
            password_hash=hash_password(test_pwd),
            role=Role.CASHIER,
            business_id=approved_biz.id,
            is_active=True,
        )
        existing_branch = Branch(
            id="br-existing-503",
            code="EX-503",
            name="Existing Branch",
            city="Mumbai",
            region="West",
            manager_name="Approved Owner",
            business_id=approved_biz.id,
            verification_status="Approved",
            is_active=True,
        )
        db.add_all([pending_owner, approved_owner, cashier, existing_branch])
        db.commit()
        pending_biz_id = pending_biz.id

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    # Use REAL get_storage_backend() with incomplete R2 Settings (not mocked out)
    monkeypatch.setattr(storage_service, "get_settings", lambda: incomplete_settings)
    monkeypatch.setattr("app.services.verification.get_settings", lambda: incomplete_settings)

    def _assert_sanitized_503(resp) -> None:
        assert resp.status_code == 503
        assert resp.json() == {"detail": "Document storage service temporarily unavailable"}
        body = resp.text
        for forbidden in (
            "leaky-endpoint",
            "leaky-bucket-name",
            "LEAKY_ACCESS_ID",
            "r2.cloudflarestorage.com",
            "StorageConfigurationError",
            "Traceback",
        ):
            assert forbidden not in body

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            valid_img = _make_png_b64(360, 240, seed_shift=7)

            # 1. register_owner_workspace() with incomplete R2 config -> 503 & zero DB/file writes
            reg_resp = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "Misconfig Owner",
                    "username": "mis.new_owner",
                    "email": "new.owner@r2mis.example",
                    "password": test_pwd,
                    "business_name": "Should Not Exist Biz",
                    "trade_name": "Should Not Exist",
                    "registration_number": "CIN-MIS-503",
                    "business_category": "Retail",
                    "registered_address": "10 Road, Mumbai",
                    "contact_phone": "+91 98200 11111",
                    "challenge_code": "AP-5030",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                    "branches": [
                        {
                            "code": "MIS-01",
                            "name": "Should Not Exist Branch",
                            "city": "Mumbai",
                            "region": "West",
                            "street_address": "10 Road, Mumbai",
                            "monthly_target": 1000000,
                            "storefront_photo": {
                                "doc_type": "branch_storefront",
                                "file_name": "front.png",
                                "mime_type": "image/png",
                                "file_base64": valid_img,
                                "challenge_code_confirmed": True,
                            },
                            "interior_photo": {
                                "doc_type": "branch_interior",
                                "file_name": "inside.png",
                                "mime_type": "image/png",
                                "file_base64": valid_img,
                            },
                            "address_proof": {
                                "doc_type": "branch_address_proof",
                                "file_name": "lease.png",
                                "mime_type": "image/png",
                                "file_base64": valid_img,
                            },
                        }
                    ],
                },
            )
            _assert_sanitized_503(reg_resp)

            def _login(u: str) -> Dict[str, str]:
                r = client.post("/api/auth/login", json={"identifier": u, "password": test_pwd})
                assert r.status_code == 200
                client.cookies.clear()
                return {"Authorization": f"Bearer {r.json()['access_token']}"}

            pending_hdr = _login("mis.pending_owner")
            approved_hdr = _login("mis.approved_owner")
            cashier_hdr = _login("mis.cashier")

            # Existing auth & validation must remain unchanged before storage resolution
            assert client.post("/api/verification/my-workspace/resubmit", json={}).status_code == 401
            assert (
                client.post(
                    "/api/verification/my-workspace/resubmit",
                    headers=cashier_hdr,
                    json={},
                ).status_code
                == 403
            )

            # 2. resubmit_workspace_documents() with incomplete R2 config -> 503 & DB unchanged
            resub_resp = client.post(
                "/api/verification/my-workspace/resubmit",
                headers=pending_hdr,
                json={
                    "challenge_code": "AP-NEW9",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz_new.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                },
            )
            _assert_sanitized_503(resub_resp)

            # Duplicate branch code validation (409) still triggers cleanly before storage check
            dup_br_resp = client.post(
                "/api/verification/my-workspace/branches",
                headers=approved_hdr,
                json={
                    "code": "EX-503",
                    "name": "Duplicate Code Branch",
                    "city": "Mumbai",
                    "region": "West",
                    "street_address": "20 Road, Mumbai",
                    "monthly_target": 1000000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "front.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                        "challenge_code_confirmed": True,
                    },
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "inside.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                    "address_proof": {
                        "doc_type": "branch_address_proof",
                        "file_name": "lease.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                },
            )
            assert dup_br_resp.status_code == 409

            # 3. submit_additional_branch_for_verification() with incomplete R2 config -> 503 & DB unchanged
            add_br_resp = client.post(
                "/api/verification/my-workspace/branches",
                headers=approved_hdr,
                json={
                    "code": "NEW-503",
                    "name": "New Branch 503",
                    "city": "Mumbai",
                    "region": "West",
                    "street_address": "30 Road, Mumbai",
                    "monthly_target": 1000000,
                    "storefront_photo": {
                        "doc_type": "branch_storefront",
                        "file_name": "front.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                        "challenge_code_confirmed": True,
                    },
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "inside.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                    "address_proof": {
                        "doc_type": "branch_address_proof",
                        "file_name": "lease.png",
                        "mime_type": "image/png",
                        "file_base64": valid_img,
                    },
                },
            )
            _assert_sanitized_503(add_br_resp)

        # Confirm zero DB creations/mutations and zero files written
        with SessionFactory() as db:
            assert db.scalar(select(func.count(User.id))) == 3
            assert db.scalar(select(func.count(WorkspaceBusiness.id))) == 2
            assert db.scalar(select(func.count(Branch.id))) == 1
            assert db.scalar(select(func.count(VerificationDocument.id))) == 0
            p_biz = db.get(WorkspaceBusiness, pending_biz_id)
            assert p_biz.verification_status == "Resubmission required"
            assert p_biz.challenge_code == "AP-OLD1"

        assert list(tmp_path.rglob("*")) == []
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_supabase_storage_s3_client_config_and_region_enforcement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_boto_kwargs: Dict[str, Any] = {}

    def _fake_boto_client(service_name: str, **kwargs: Any):
        captured_boto_kwargs["service_name"] = service_name
        captured_boto_kwargs.update(kwargs)
        return _FakeS3Client()

    monkeypatch.setattr("app.services.storage.boto3.client", _fake_boto_client)

    exact_endpoint = "https://projref123.storage.supabase.co/storage/v1/s3"
    supa_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        storage_backend="supabase",
        s3_endpoint_url=exact_endpoint,
        s3_region="ap-south-1",
        s3_bucket_name="stockly-verification",
        s3_access_key_id="supa_access_id",
        s3_secret_access_key="supa_secret_key",
        s3_key_prefix="verification",
    )

    backend = get_storage_backend(settings_override=supa_settings)
    assert backend.backend_name == "supabase"
    assert captured_boto_kwargs["service_name"] == "s3"
    assert captured_boto_kwargs["endpoint_url"] == exact_endpoint
    assert captured_boto_kwargs["region_name"] == "ap-south-1"
    botocore_cfg = captured_boto_kwargs["config"]
    assert botocore_cfg.signature_version == "s3v4"
    assert botocore_cfg.s3 == {"addressing_style": "path"}

    # Missing region or 'auto' region must be rejected for Supabase Storage
    for bad_region in ("", "auto"):
        bad_settings = Settings(
            app_env="production",
            database_url="sqlite:///:memory:",
            jwt_secret_key=secrets.token_hex(32),
            storage_backend="supabase",
            s3_endpoint_url=exact_endpoint,
            s3_region=bad_region,
            s3_bucket_name="stockly-verification",
            s3_access_key_id="supa_access_id",
            s3_secret_access_key="supa_secret_key",
        )
        with pytest.raises(StorageConfigurationError):
            get_storage_backend(settings_override=bad_settings)


def test_supabase_upload_streaming_rollback_and_backfill(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_client = _FakeS3Client()
    supa_backend = R2StorageBackend(
        endpoint_url="https://exact-panel-host.example/storage/v1/s3",
        bucket_name="stockly-verification",
        access_key_id="SUPA_ACCESS_KEY",
        secret_access_key="SUPA_SECRET_KEY",
        region_name="ap-south-1",
        backend_name="supabase",
        client=fake_client,
    )
    supa_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        storage_backend="supabase",
        storage_local_root=str(tmp_path),
        s3_endpoint_url="https://exact-panel-host.example/storage/v1/s3",
        s3_region="ap-south-1",
        s3_bucket_name="stockly-verification",
        s3_access_key_id="SUPA_ACCESS_KEY",
        s3_secret_access_key="SUPA_SECRET_KEY",
        s3_key_prefix="supa-verif",
    )

    test_pwd = f"Supa!{secrets.token_urlsafe(10)}"
    with SessionFactory() as db:
        reviewer = User(
            username="supa.reviewer",
            email="supa.rev@example.com",
            full_name="Supa Reviewer",
            password_hash=hash_password(test_pwd),
            role=Role.OWNER_ADMIN,
            is_active=True,
        )
        db.add(reviewer)
        db.commit()

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    def _fake_get_storage_backend(backend_name=None, settings_override=None):
        selected = (backend_name or supa_settings.storage_backend).strip().lower()
        if selected == "supabase":
            return supa_backend
        if selected == "local":
            return LocalStorageBackend(tmp_path)
        raise StorageConfigurationError("Unexpected backend")

    monkeypatch.setattr("app.api.routes.verification.get_storage_backend", _fake_get_storage_backend)
    monkeypatch.setattr("app.services.verification.get_storage_backend", _fake_get_storage_backend)
    monkeypatch.setattr("app.services.verification.get_settings", lambda: supa_settings)

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            sf_bytes = _make_png_bytes(360, 240, seed_shift=2)
            int_bytes = _make_png_bytes(360, 240, seed_shift=22)
            addr_bytes = _make_png_bytes(360, 240, seed_shift=42)
            biz_bytes = _make_png_bytes(360, 240, seed_shift=62)

            # 1. Rollback cleanup on validation error during Supabase upload
            bad_reg = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "Rollback Supa",
                    "username": "supa.rb",
                    "email": "supa.rb@example.com",
                    "password": test_pwd,
                    "business_name": "Supa Rollback",
                    "trade_name": "Supa Rollback",
                    "registration_number": "CIN-SUPA-RB",
                    "business_category": "Retail",
                    "registered_address": "10 Road, Mumbai",
                    "contact_phone": "+91 98200 12345",
                    "challenge_code": "AP-7777",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(biz_bytes).decode("ascii"),
                    },
                    "branches": [
                        {
                            "code": "SUP-RB",
                            "name": "Supa RB Branch",
                            "city": "Mumbai",
                            "region": "West",
                            "street_address": "10 Road, Mumbai",
                            "monthly_target": 1000000,
                            "storefront_photo": {
                                "doc_type": "branch_storefront",
                                "file_name": "front.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(b"invalid-bytes").decode("ascii"),
                                "challenge_code_confirmed": True,
                            },
                            "interior_photo": {
                                "doc_type": "branch_interior",
                                "file_name": "inside.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(int_bytes).decode("ascii"),
                            },
                            "address_proof": {
                                "doc_type": "branch_address_proof",
                                "file_name": "lease.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(addr_bytes).decode("ascii"),
                            },
                        }
                    ],
                },
            )
            assert bad_reg.status_code == 422
            assert len(fake_client.objects) == 0

            # 2. Successful Supabase upload + private authenticated streaming
            reg_resp = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "Supa Owner",
                    "username": "supa.owner",
                    "email": "supa.owner@example.com",
                    "password": test_pwd,
                    "business_name": "Supa Retail Pvt Ltd",
                    "trade_name": "Supa Mart",
                    "registration_number": "CIN-SUPA-01",
                    "business_category": "Groceries",
                    "registered_address": "10 MG Road, Mumbai",
                    "contact_phone": "+91 98200 55555",
                    "challenge_code": "AP-8888",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(biz_bytes).decode("ascii"),
                    },
                    "branches": [
                        {
                            "code": "SUP-01",
                            "name": "Supa Mumbai Flagship",
                            "city": "Mumbai",
                            "region": "West",
                            "street_address": "10 MG Road, Mumbai",
                            "monthly_target": 2000000,
                            "storefront_photo": {
                                "doc_type": "branch_storefront",
                                "file_name": "front.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(sf_bytes).decode("ascii"),
                                "challenge_code_confirmed": True,
                            },
                            "interior_photo": {
                                "doc_type": "branch_interior",
                                "file_name": "inside.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(int_bytes).decode("ascii"),
                            },
                            "address_proof": {
                                "doc_type": "branch_address_proof",
                                "file_name": "lease.png",
                                "mime_type": "image/png",
                                "file_base64": base64.b64encode(addr_bytes).decode("ascii"),
                            },
                        }
                    ],
                },
            )
            assert reg_resp.status_code == 201, reg_resp.text
            assert "SUPA_ACCESS_KEY" not in reg_resp.text
            assert "exact-panel-host" not in reg_resp.text
            assert "storage_key" not in reg_resp.text
            assert len(fake_client.objects) == 4
            assert all(k.startswith("supa-verif/biz-") for _, k in fake_client.objects.keys())

            biz_id = reg_resp.json()["id"]
            branch_id = reg_resp.json()["branches"][0]["id"]
            sf_doc_id = next(
                d["id"] for d in reg_resp.json()["branches"][0]["documents"] if d["doc_type"] == "branch_storefront"
            )

            with SessionFactory() as db:
                doc_row = db.get(VerificationDocument, sf_doc_id)
                assert doc_row.storage_backend == "supabase"
                assert doc_row.storage_key.startswith("supa-verif/biz-")

            rev_login = client.post(
                "/api/auth/login", json={"identifier": "supa.reviewer", "password": test_pwd}
            )
            own_login = client.post(
                "/api/auth/login", json={"identifier": "supa.owner", "password": test_pwd}
            )
            client.cookies.clear()
            rev_hdr = {"Authorization": f"Bearer {rev_login.json()['access_token']}"}
            own_hdr = {"Authorization": f"Bearer {own_login.json()['access_token']}"}

            # Stream proof doc as reviewer
            dl = client.get(f"/api/verification/documents/{sf_doc_id}/file", headers=rev_hdr)
            assert dl.status_code == 200
            assert dl.content == sf_bytes

            # Approve workspace & branch -> stream verified branch photo as owner
            assert (
                client.post(
                    f"/api/verification/businesses/{biz_id}/review",
                    headers=rev_hdr,
                    json={"decision": "Approved", "notes": "Verified"},
                ).status_code
                == 200
            )
            photo = client.get(f"/api/branches/{branch_id}/photo", headers=own_hdr)
            assert photo.status_code == 200
            assert photo.content == sf_bytes

            # 3. Missing S3_REGION config on upload endpoint returns sanitized 503
            missing_region_settings = Settings(
                app_env="production",
                database_url="sqlite:///:memory:",
                jwt_secret_key=secrets.token_hex(32),
                storage_backend="supabase",
                s3_endpoint_url="https://exact-panel-host.example/storage/v1/s3",
                s3_region="auto",
                s3_bucket_name="stockly-verification",
                s3_access_key_id="SUPA_ACCESS_KEY",
                s3_secret_access_key="SUPA_SECRET_KEY",
            )
            monkeypatch.setattr(storage_service, "get_settings", lambda: missing_region_settings)
            monkeypatch.setattr(
                "app.api.routes.verification.get_storage_backend",
                lambda *a, **kw: get_storage_backend(settings_override=missing_region_settings),
            )
            resub_503 = client.post(
                "/api/verification/my-workspace/resubmit",
                headers=own_hdr,
                json={
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "biz2.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(biz_bytes).decode("ascii"),
                    }
                },
            )
            assert resub_503.status_code == 503
            assert resub_503.json() == {"detail": "Document storage service temporarily unavailable"}

        # 4. Local-to-Supabase backfill compatibility
        local_backend = LocalStorageBackend(tmp_path)
        local_bytes = _make_png_bytes(320, 240, seed_shift=9)
        local_key = "verification/local-to-supa.png"
        local_backend.put_bytes(local_key, local_bytes, content_type="image/png")
        with SessionFactory() as db:
            local_doc = VerificationDocument(
                business_id=biz_id,
                doc_type="business_proof",
                file_name="local.png",
                mime_type="image/png",
                file_size_bytes=len(local_bytes),
                storage_backend="local",
                storage_key=local_key,
                storage_path=str(tmp_path / local_key),
                sha256_hash=hashlib.sha256(local_bytes).hexdigest(),
            )
            db.add(local_doc)
            db.commit()
            local_doc_id = local_doc.id

        with SessionFactory() as db:
            rep = migrate_local_uploads_to_r2(
                db,
                local_backend=local_backend,
                r2_backend=supa_backend,
                execute=True,
                key_prefix="supa-verif",
            )
            assert rep.migrated == 1
            assert rep.already_r2 == 4
            assert rep.failed == 0
            migrated_row = db.get(VerificationDocument, local_doc_id)
            assert migrated_row.storage_backend == "supabase"
            assert migrated_row.storage_key.startswith("supa-verif/")
            assert (tmp_path / local_key).read_bytes() == local_bytes
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_supabase_put_object_disables_aws_chunked_checksum_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend = R2StorageBackend(
        endpoint_url="https://projref123.storage.supabase.co/storage/v1/s3",
        bucket_name="stockly-verification",
        access_key_id="SUPA_ACCESS_KEY_ID",
        secret_access_key="SUPA_SECRET_ACCESS_KEY",
        region_name="ap-south-1",
        backend_name="supabase",
    )

    cfg = backend._client._client_config
    assert cfg.signature_version == "s3v4"
    assert cfg.s3 == {"addressing_style": "path"}
    assert cfg.request_checksum_calculation == "when_required"
    assert cfg.response_checksum_validation == "when_required"

    captured_requests: list[dict[str, Any]] = []

    class _AbortAfterInspect(Exception):
        pass

    def _inspect_prepared_request(request, **_kwargs):
        captured_requests.append(
            {
                "url": request.url,
                "headers": {
                    str(k): (v.decode("utf-8", errors="replace") if isinstance(v, bytes) else str(v))
                    for k, v in request.headers.items()
                },
            }
        )
        raise _AbortAfterInspect("stop before network")

    backend._client.meta.events.register("before-send.s3.PutObject", _inspect_prepared_request)
    payload = _make_png_bytes(360, 240, seed_shift=4)
    monkeypatch.setattr(backend, "_log_operation_failure", lambda **_kw: None)

    with pytest.raises(_AbortAfterInspect):
        backend.put_bytes(
            "verification/biz-1/br-1/branch_storefront/sample.png",
            payload,
            content_type="image/png",
            metadata={"doc_type": "branch_storefront", "business_id": "1"},
        )

    assert len(captured_requests) == 1
    headers = {k.lower(): v for k, v in captured_requests[0]["headers"].items()}
    assert headers.get("content-length") == str(len(payload))
    assert headers.get("content-encoding") != "aws-chunked"
    assert headers.get("transfer-encoding") != "chunked"
    assert "x-amz-trailer" not in headers
    assert "x-amz-decoded-content-length" not in headers
    assert headers.get("x-amz-content-sha256") == hashlib.sha256(payload).hexdigest()


def test_storage_configuration_failures_and_app_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app_logger = logging.getLogger("app")
    assert any(isinstance(h, logging.StreamHandler) for h in app_logger.handlers)
    assert app_logger.level <= logging.INFO

    secret_token = "SECRET_S3_KEY_DO_NOT_LOG_987654"
    access_token = "ACCESS_KEY_ID_DO_NOT_LOG_123456"

    with caplog.at_level(logging.INFO, logger="app"):
        # Malformed endpoint URL (missing scheme) must raise StorageConfigurationError, not ValueError/500
        with pytest.raises(StorageConfigurationError):
            R2StorageBackend(
                endpoint_url="projref.storage.supabase.co/storage/v1/s3",
                bucket_name="stockly-verification",
                access_key_id=access_token,
                secret_access_key=secret_token,
                region_name="ap-south-1",
                backend_name="supabase",
            )

        # Incomplete credentials must raise StorageConfigurationError
        with pytest.raises(StorageConfigurationError):
            get_storage_backend(
                settings_override=Settings(
                    app_env="production",
                    database_url="sqlite:///:memory:",
                    jwt_secret_key=secrets.token_hex(32),
                    storage_backend="supabase",
                    s3_endpoint_url="https://projref.storage.supabase.co/storage/v1/s3",
                    s3_bucket_name="stockly-verification",
                    s3_access_key_id=access_token,
                    s3_secret_access_key="",
                    s3_region="ap-south-1",
                )
            )

    joined_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "Malformed object storage endpoint URL" in joined_logs
    assert "Object storage configuration incomplete" in joined_logs
    assert secret_token not in caplog.text
    assert access_token not in caplog.text


def test_registration_storage_upload_failure_rollback_cleanup_and_safe_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()

    def _override_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    access_id = "SUPA_ACCESS_SECRET_TOKEN_111"
    secret_key = "SUPA_SECRET_ACCESS_TOKEN_999"
    account_password = f"StrongPass!{secrets.token_hex(6)}"
    sf_bytes = _make_png_bytes(360, 240, seed_shift=5)
    int_bytes = _make_png_bytes(360, 240, seed_shift=15)
    addr_bytes = _make_png_bytes(360, 240, seed_shift=25)
    biz_bytes = _make_png_bytes(360, 240, seed_shift=35)
    biz_b64 = base64.b64encode(biz_bytes).decode("ascii")

    class _PartialFailS3Client(_FakeS3Client):
        def __init__(self) -> None:
            super().__init__()
            self.call_num = 0

        def put_object(self, **kwargs):
            self.call_num += 1
            if self.call_num == 2:
                self.put_calls.append(kwargs["Key"])
                raise ClientError(
                    {
                        "Error": {
                            "Code": "InvalidRequest",
                            "Message": "Unsupported aws-chunked transfer encoding",
                        },
                        "ResponseMetadata": {"HTTPStatusCode": 400},
                    },
                    "PutObject",
                )
            return super().put_object(**kwargs)

    partial_client = _PartialFailS3Client()
    supa_backend = R2StorageBackend(
        endpoint_url="https://projref.storage.supabase.co/storage/v1/s3",
        bucket_name="stockly-verification",
        access_key_id=access_id,
        secret_access_key=secret_key,
        region_name="ap-south-1",
        backend_name="supabase",
        client=partial_client,
    )
    supa_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        storage_backend="supabase",
        s3_endpoint_url="https://projref.storage.supabase.co/storage/v1/s3",
        s3_region="ap-south-1",
        s3_bucket_name="stockly-verification",
        s3_access_key_id=access_id,
        s3_secret_access_key=secret_key,
        s3_key_prefix="verification",
    )

    monkeypatch.setattr("app.api.routes.verification.get_storage_backend", lambda *a, **kw: supa_backend)
    monkeypatch.setattr("app.services.verification.get_storage_backend", lambda *a, **kw: supa_backend)
    monkeypatch.setattr("app.services.verification.get_settings", lambda: supa_settings)

    payload = {
        "full_name": "Rollback Safe Owner",
        "username": "rollback.safe.owner",
        "email": "rollback.safe@example.com",
        "password": account_password,
        "business_name": "Rollback Retail Ltd",
        "trade_name": "Rollback Mart",
        "registration_number": "CIN-RB-503",
        "business_category": "Retail",
        "registered_address": "10 Road, Mumbai",
        "contact_phone": "+91 98200 11223",
        "challenge_code": "AP-4321",
        "business_proof": {
            "doc_type": "business_proof",
            "file_name": "biz.png",
            "mime_type": "image/png",
            "file_base64": biz_b64,
        },
        "branches": [
            {
                "code": "RB-503",
                "name": "Rollback Branch",
                "city": "Mumbai",
                "region": "West",
                "street_address": "10 Road, Mumbai",
                "monthly_target": 1000000,
                "storefront_photo": {
                    "doc_type": "branch_storefront",
                    "file_name": "front.png",
                    "mime_type": "image/png",
                    "file_base64": base64.b64encode(sf_bytes).decode("ascii"),
                    "challenge_code_confirmed": True,
                },
                "interior_photo": {
                    "doc_type": "branch_interior",
                    "file_name": "inside.png",
                    "mime_type": "image/png",
                    "file_base64": base64.b64encode(int_bytes).decode("ascii"),
                },
                "address_proof": {
                    "doc_type": "branch_address_proof",
                    "file_name": "lease.png",
                    "mime_type": "image/png",
                    "file_base64": base64.b64encode(addr_bytes).decode("ascii"),
                },
            }
        ],
    }

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            with caplog.at_level(logging.INFO, logger="app"):
                # 1. Second document upload fails -> HTTP 503, DB rolled back, first object deleted, safe logs emitted
                resp = client.post("/api/auth/register-workspace", json=payload)
                assert resp.status_code == 503
                assert resp.json() == {"detail": "Document storage service temporarily unavailable"}

            # Confirm compensating delete removed the first uploaded object
            assert len(partial_client.put_calls) == 2
            assert len(partial_client.delete_calls) == 1
            assert partial_client.delete_calls[0] == partial_client.put_calls[0]
            assert len(partial_client.objects) == 0

            # Confirm zero orphaned database records
            with SessionFactory() as db:
                assert db.scalar(select(func.count(User.id))) == 0
                assert db.scalar(select(func.count(WorkspaceBusiness.id))) == 0
                assert db.scalar(select(func.count(Branch.id))) == 0
                assert db.scalar(select(func.count(VerificationDocument.id))) == 0

            # Confirm structured logs include traceback & S3 code/status without secrets or doc payloads
            full_log_text = caplog.text + "\n" + "\n".join(r.exc_text or "" for r in caplog.records)
            assert "Object storage operation failed" in full_log_text
            assert "error_type=ClientError" in full_log_text
            assert "s3_code=InvalidRequest" in full_log_text
            assert "http_status=400" in full_log_text
            assert "Verification document upload failed" in full_log_text
            assert "Verification transaction aborted" in full_log_text
            assert "Traceback (most recent call last)" in full_log_text
            assert access_id not in full_log_text
            assert secret_key not in full_log_text
            assert account_password not in full_log_text
            assert biz_b64[:40] not in full_log_text

            # 2. Malformed endpoint configuration on registration -> sanitized 503 + structured config log
            caplog.clear()
            bad_endpoint_settings = Settings(
                app_env="production",
                database_url="sqlite:///:memory:",
                jwt_secret_key=secrets.token_hex(32),
                storage_backend="supabase",
                s3_endpoint_url="not-a-valid-url",
                s3_region="ap-south-1",
                s3_bucket_name="stockly-verification",
                s3_access_key_id=access_id,
                s3_secret_access_key=secret_key,
            )
            monkeypatch.setattr(
                "app.api.routes.verification.get_storage_backend",
                lambda *a, **kw: get_storage_backend(settings_override=bad_endpoint_settings),
            )
            with caplog.at_level(logging.INFO, logger="app"):
                cfg_resp = client.post("/api/auth/register-workspace", json=payload)
                assert cfg_resp.status_code == 503
                assert cfg_resp.json() == {"detail": "Document storage service temporarily unavailable"}

            assert "Malformed object storage endpoint URL" in caplog.text
            assert "Storage backend resolution failed" in caplog.text
            assert access_id not in caplog.text
            assert secret_key not in caplog.text
            assert account_password not in caplog.text
            assert biz_b64[:40] not in caplog.text

            # 3. Cleanup failure after mid-registration upload failure logs error safely without masking HTTP 503
            caplog.clear()
            partial_client.call_num = 0
            partial_client.put_calls.clear()
            partial_client.delete_calls.clear()
            partial_client.objects.clear()
            partial_client.fail_on_delete = EndpointConnectionError(endpoint_url="https://projref.storage.supabase.co/storage/v1/s3")
            monkeypatch.setattr("app.api.routes.verification.get_storage_backend", lambda *a, **kw: supa_backend)
            with caplog.at_level(logging.INFO, logger="app"):
                cleanup_fail_resp = client.post("/api/auth/register-workspace", json=payload)
                assert cleanup_fail_resp.status_code == 503
                assert cleanup_fail_resp.json() == {"detail": "Document storage service temporarily unavailable"}

            assert "Compensating storage cleanup failed" in caplog.text
            assert access_id not in caplog.text
            assert secret_key not in caplog.text
            assert account_password not in caplog.text
            assert biz_b64[:40] not in caplog.text
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def test_supabase_registration_without_branch_photos_uploads_only_business_proof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_client = _FakeS3Client()
    supa_backend = R2StorageBackend(
        endpoint_url="https://projref.storage.supabase.co/storage/v1/s3",
        bucket_name="stockly-verification",
        access_key_id="SUPA_ACCESS_KEY",
        secret_access_key="SUPA_SECRET_KEY",
        region_name="ap-south-1",
        backend_name="supabase",
        client=fake_client,
    )
    supa_settings = Settings(
        app_env="production",
        database_url="sqlite:///:memory:",
        jwt_secret_key=secrets.token_hex(32),
        storage_backend="supabase",
        s3_endpoint_url="https://projref.storage.supabase.co/storage/v1/s3",
        s3_region="ap-south-1",
        s3_bucket_name="stockly-verification",
        s3_access_key_id="SUPA_ACCESS_KEY",
        s3_secret_access_key="SUPA_SECRET_KEY",
        s3_key_prefix="verification",
    )

    test_pwd = f"SupaNoPhoto!{secrets.token_urlsafe(8)}"
    with SessionFactory() as db:
        db.add(
            User(
                username="supa.np.rev",
                email="supa.np.rev@example.com",
                full_name="Reviewer",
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

    monkeypatch.setattr("app.api.routes.verification.get_storage_backend", lambda *a, **kw: supa_backend)
    monkeypatch.setattr("app.services.verification.get_storage_backend", lambda *a, **kw: supa_backend)
    monkeypatch.setattr("app.services.verification.get_settings", lambda: supa_settings)

    prev_override = app.dependency_overrides.get(get_db)
    try:
        app.dependency_overrides[get_db] = _override_db
        with TestClient(app) as client:
            biz_bytes = _make_png_bytes(360, 240, seed_shift=17)
            reg_resp = client.post(
                "/api/auth/register-workspace",
                json={
                    "full_name": "Supa PhotoFree Owner",
                    "username": "supa.np.owner",
                    "email": "supa.np.owner@example.com",
                    "password": test_pwd,
                    "business_name": "Supa PhotoFree Retail Pvt Ltd",
                    "trade_name": "Supa PhotoFree Mart",
                    "registration_number": "27SUPANP01Z5",
                    "business_category": "Groceries",
                    "registered_address": "10 MG Road, Pune 411001",
                    "contact_phone": "+91 98200 77777",
                    "business_proof": {
                        "doc_type": "business_proof",
                        "file_name": "gst_cert.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(biz_bytes).decode("ascii"),
                    },
                    "branches": [
                        {
                            "code": "SNP-01",
                            "name": "Pune Main",
                            "city": "Koregaon Park, Pune",
                            "region": "West",
                            "street_address": "Shop 1, Lane 7, Koregaon Park, Pune, Maharashtra, 411001",
                            "monthly_target": 2000000,
                        },
                        {
                            "code": "SNP-02",
                            "name": "Mumbai West",
                            "city": "Andheri West, Mumbai",
                            "region": "West",
                            "street_address": "Plot 9, Link Road, Andheri West, Mumbai, Maharashtra, 400053",
                            "monthly_target": 2500000,
                        },
                    ],
                },
            )
            assert reg_resp.status_code == 201, reg_resp.text
            body = reg_resp.json()
            assert len(fake_client.objects) == 1
            uploaded_key = next(key for _, key in fake_client.objects.keys())
            assert uploaded_key.startswith("verification/biz-")
            assert "/business_proof/" in uploaded_key

            assert len(body["business_documents"]) == 1
            biz_doc_id = body["business_documents"][0]["id"]
            assert len(body["branches"]) == 2
            assert all(br["documents"] == [] for br in body["branches"])

            rev_login = client.post(
                "/api/auth/login", json={"identifier": "supa.np.rev", "password": test_pwd}
            )
            client.cookies.clear()
            rev_hdr = {"Authorization": f"Bearer {rev_login.json()['access_token']}"}

            # Business proof streams cleanly from Supabase Storage; approval succeeds without branch photos
            stream_resp = client.get(f"/api/verification/documents/{biz_doc_id}/file", headers=rev_hdr)
            assert stream_resp.status_code == 200
            assert stream_resp.content == biz_bytes

            approve_resp = client.post(
                f"/api/verification/businesses/{body['id']}/review",
                headers=rev_hdr,
                json={"decision": "Approved", "notes": "Verified GST and branch addresses"},
            )
            assert approve_resp.status_code == 200
            assert all(
                br["is_active"] is True and br["verified_storefront_doc_id"] is None
                for br in approve_resp.json()["branches"]
            )

            # Owner submits an additional branch WITH partial optional photos (only interior + address_proof) -> stored in Supabase
            own_login = client.post(
                "/api/auth/login", json={"identifier": "supa.np.owner", "password": test_pwd}
            )
            client.cookies.clear()
            own_hdr = {"Authorization": f"Bearer {own_login.json()['access_token']}"}
            interior_bytes = _make_png_bytes(360, 240, seed_shift=29)
            addr_bytes = _make_png_bytes(360, 240, seed_shift=41)
            add_partial = client.post(
                "/api/verification/my-workspace/branches",
                headers=own_hdr,
                json={
                    "code": "SNP-03",
                    "name": "Partial Optional Branch",
                    "city": "Baner, Pune",
                    "region": "West",
                    "street_address": "High Street, Baner, Pune, Maharashtra, 411045",
                    "monthly_target": 1900000,
                    "interior_photo": {
                        "doc_type": "branch_interior",
                        "file_name": "baner_inside.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(interior_bytes).decode("ascii"),
                    },
                    "address_proof": {
                        "doc_type": "branch_address_proof",
                        "file_name": "baner_lease.png",
                        "mime_type": "image/png",
                        "file_base64": base64.b64encode(addr_bytes).decode("ascii"),
                    },
                },
            )
            assert add_partial.status_code == 201, add_partial.text
            # Total objects in Supabase bucket = 1 (business_proof) + 2 (partial branch uploads)
            assert len(fake_client.objects) == 3
            snp3 = next(b for b in add_partial.json()["branches"] if b["code"] == "SNP-03")
            assert len(snp3["documents"]) == 2
            br_approve = client.post(
                f"/api/verification/branches/{snp3['id']}/review",
                headers=rev_hdr,
                json={"decision": "Approved", "notes": "Approved with partial optional uploads"},
            )
            assert br_approve.status_code == 200
            snp3_after = next(b for b in br_approve.json()["branches"] if b["code"] == "SNP-03")
            assert snp3_after["is_active"] is True
            assert snp3_after["verified_storefront_doc_id"] is None
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        engine.dispose()
