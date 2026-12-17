"""Safe, idempotent backfill utility to copy existing local uploads to Cloudflare R2.

Defaults to --dry-run. Requires explicit --execute before uploading files or
updating VerificationDocument rows. Original local files are never deleted or modified.

Usage (from backend/):
    # Dry-run inspection (default):
    python migrate_local_uploads_to_r2.py

    # Execute upload + DB update when ready:
    STORAGE_BACKEND=r2 ... python migrate_local_uploads_to_r2.py --execute
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import sys
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.entities import VerificationDocument
from app.services.storage import (
    LocalStorageBackend,
    R2StorageBackend,
    StorageBackend,
    StorageConfigurationError,
    StorageObjectNotFoundError,
    build_verification_object_key,
    get_storage_backend,
    normalize_relative_key,
)


@dataclass
class MigrationRecordResult:
    doc_id: int
    status: str  # dry_run | migrated | skipped_already_r2 | failed
    target_key: Optional[str] = None
    detail: str = ""


@dataclass
class MigrationReport:
    execute: bool
    total_inspected: int = 0
    already_r2: int = 0
    migrated: int = 0
    dry_run_ready: int = 0
    failed: int = 0
    records: List[MigrationRecordResult] = field(default_factory=list)


def _read_local_doc_bytes(
    doc: VerificationDocument, local_backend: LocalStorageBackend
) -> bytes:
    if doc.storage_key:
        try:
            return local_backend.get_bytes(doc.storage_key)
        except StorageObjectNotFoundError:
            pass

    if doc.storage_path:
        path = Path(doc.storage_path)
        if path.is_file():
            return path.read_bytes()

    raise FileNotFoundError("Local upload file not found")


def _infer_extension(doc: VerificationDocument) -> str:
    for candidate in (doc.storage_key, doc.storage_path, doc.file_name):
        if candidate:
            suffix = Path(candidate).suffix.lower().lstrip(".")
            if suffix in {"png", "jpg", "jpeg", "webp", "pdf"}:
                return "jpg" if suffix == "jpeg" else suffix
    mime = (doc.mime_type or "").lower()
    if "pdf" in mime:
        return "pdf"
    if "webp" in mime:
        return "webp"
    if "jpeg" in mime or "jpg" in mime:
        return "jpg"
    return "png"


def _resolve_target_r2_key(
    doc: VerificationDocument, *, key_prefix: str
) -> str:
    if doc.storage_key:
        clean = normalize_relative_key(doc.storage_key)
        prefix_clean = key_prefix.strip("/")
        if not prefix_clean or clean.startswith(f"{prefix_clean}/"):
            return clean
        return f"{prefix_clean}/{clean}"

    return build_verification_object_key(
        business_id=doc.business_id or 0,
        branch_id=doc.branch_id,
        doc_type=doc.doc_type,
        extension=_infer_extension(doc),
        key_prefix=key_prefix,
    )


def migrate_local_uploads_to_r2(
    db: Session,
    *,
    local_backend: LocalStorageBackend,
    r2_backend: Optional[StorageBackend],
    execute: bool = False,
    key_prefix: str = "verification",
) -> MigrationReport:
    report = MigrationReport(execute=execute)
    docs = list(
        db.scalars(select(VerificationDocument).order_by(VerificationDocument.id.asc())).all()
    )

    for doc in docs:
        report.total_inspected += 1
        current_backend = (doc.storage_backend or "local").strip().lower()
        if current_backend in ("r2", "supabase", "s3"):
            report.already_r2 += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="skipped_already_r2",
                    target_key=doc.storage_key,
                    detail=f"Already stored in {current_backend}",
                )
            )
            continue

        try:
            raw_bytes = _read_local_doc_bytes(doc, local_backend)
        except Exception as exc:
            report.failed += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="failed",
                    detail=f"Unable to read local file: {exc}",
                )
            )
            continue

        local_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        if doc.sha256_hash and local_sha256 != doc.sha256_hash:
            report.failed += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="failed",
                    detail="Pre-upload SHA-256 mismatch against database record",
                )
            )
            continue

        target_key = _resolve_target_r2_key(doc, key_prefix=key_prefix)

        if not execute:
            report.dry_run_ready += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="dry_run",
                    target_key=target_key,
                    detail="Verified local SHA-256; ready for R2 upload",
                )
            )
            continue

        if r2_backend is None:
            raise StorageConfigurationError("R2 backend is required when execute=True")

        try:
            r2_backend.put_bytes(
                target_key,
                raw_bytes,
                content_type=doc.mime_type,
                metadata={"doc_type": doc.doc_type, "doc_id": str(doc.id)},
            )
            uploaded_bytes = r2_backend.get_bytes(target_key)
            remote_sha256 = hashlib.sha256(uploaded_bytes).hexdigest()
            if remote_sha256 != local_sha256 or len(uploaded_bytes) != len(raw_bytes):
                raise RuntimeError("Post-upload SHA-256 verification failed")
        except Exception as exc:
            report.failed += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="failed",
                    target_key=target_key,
                    detail=f"R2 upload verification failed (database row unchanged): {exc}",
                )
            )
            continue

        try:
            doc.storage_backend = r2_backend.backend_name
            doc.storage_key = target_key
            db.add(doc)
            db.commit()
            report.migrated += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="migrated",
                    target_key=target_key,
                    detail=f"Uploaded to {r2_backend.backend_name}, SHA-256 verified, and database row updated",
                )
            )
        except Exception as exc:
            db.rollback()
            report.failed += 1
            report.records.append(
                MigrationRecordResult(
                    doc_id=doc.id,
                    status="failed",
                    target_key=target_key,
                    detail=f"Database update failed after upload; local file preserved: {exc}",
                )
            )

    return report


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backfill local verification uploads to S3-compatible object storage (dry-run by default)."
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform actual uploads and update VerificationDocument rows.",
    )
    parser.add_argument(
        "--backend",
        choices=("supabase", "s3", "r2"),
        default=None,
        help="Target remote backend (defaults to STORAGE_BACKEND env value).",
    )
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
        local_backend = LocalStorageBackend(Path(settings.storage_local_root))
        target_backend_name = (args.backend or settings.storage_backend or "local").strip().lower()
        key_prefix = settings.resolve_object_key_prefix(target_backend_name)
        remote_backend: Optional[R2StorageBackend] = None
        if args.execute:
            if target_backend_name == "local":
                raise StorageConfigurationError(
                    "Set STORAGE_BACKEND=supabase|s3|r2 or pass --backend when running --execute."
                )
            backend = get_storage_backend(
                backend_name=target_backend_name, settings_override=settings
            )
            if not isinstance(backend, R2StorageBackend):
                raise StorageConfigurationError("Failed to initialize object storage backend")
            remote_backend = backend

        with SessionLocal() as db:
            report = migrate_local_uploads_to_r2(
                db,
                local_backend=local_backend,
                r2_backend=remote_backend,
                execute=args.execute,
                key_prefix=key_prefix,
            )
    except Exception as exc:
        print(f"Migration aborted: {exc}", file=sys.stderr)
        return 1

    mode_label = "EXECUTE" if report.execute else "DRY-RUN"
    print(
        f"[{mode_label}] inspected={report.total_inspected} already_r2={report.already_r2} "
        f"dry_run_ready={report.dry_run_ready} migrated={report.migrated} failed={report.failed}"
    )
    for rec in report.records:
        print(f"  doc_id={rec.doc_id} status={rec.status} key={rec.target_key or '-'} :: {rec.detail}")

    return 1 if report.failed > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
