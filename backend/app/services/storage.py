"""Object storage abstraction supporting local disk (dev/test) and Cloudflare R2 (prod)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from io import BytesIO
import logging
from pathlib import Path
import re
from typing import Any, BinaryIO, Dict, Iterable, Iterator, Optional, Protocol
from urllib.parse import urlparse
from uuid import uuid4

import boto3
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

_SAFE_SEGMENT_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_ALLOWED_EXTENSIONS = frozenset({"png", "jpg", "jpeg", "webp", "pdf"})
_STREAM_CHUNK_SIZE = 64 * 1024


class StorageError(RuntimeError):
    """Base storage failure."""


class StorageConfigurationError(StorageError):
    """Raised when storage configuration is incomplete or invalid."""


class StorageObjectNotFoundError(StorageError):
    """Raised when the referenced stored object does not exist."""


class StorageUnavailableError(StorageError):
    """Raised when the upstream storage backend fails or times out."""


@dataclass(frozen=True)
class StoredObjectInfo:
    backend: str
    key: str
    size_bytes: int
    etag: Optional[str] = None
    sha256_metadata: Optional[str] = None


class StorageBackend(Protocol):
    backend_name: str

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> StoredObjectInfo: ...

    def open_stream(self, key: str) -> Iterator[bytes]: ...

    def get_bytes(self, key: str) -> bytes: ...

    def head_object(self, key: str) -> StoredObjectInfo: ...

    def delete_object(self, key: str) -> None: ...


def sanitize_key_segment(segment: Optional[str], *, fallback: str = "workspace") -> str:
    raw = (segment or "").strip()
    cleaned = _SAFE_SEGMENT_RE.sub("-", raw).strip("-_")
    return cleaned[:64] if cleaned else fallback


def build_verification_object_key(
    *,
    business_id: int,
    branch_id: Optional[str],
    doc_type: str,
    extension: str,
    key_prefix: str = "verification",
) -> str:
    """Generate a deterministic, non-guessable, tenant-namespaced object key."""
    ext_clean = extension.strip().lower().lstrip(".")
    if ext_clean == "jpeg":
        ext_clean = "jpg"
    if ext_clean not in _ALLOWED_EXTENSIONS:
        raise StorageError("Unsupported object file extension")

    prefix_parts = [
        sanitize_key_segment(part, fallback="verification")
        for part in key_prefix.strip("/").split("/")
        if part.strip()
    ]
    prefix = "/".join(prefix_parts) if prefix_parts else "verification"
    scope = sanitize_key_segment(branch_id, fallback="workspace")
    doc_segment = sanitize_key_segment(doc_type, fallback="document")
    return f"{prefix}/biz-{int(business_id)}/{scope}/{doc_segment}/{uuid4().hex}.{ext_clean}"


def normalize_relative_key(key: str) -> str:
    cleaned = key.replace("\\", "/").strip().lstrip("/")
    if not cleaned or ".." in cleaned.split("/"):
        raise StorageError("Invalid storage object key")
    return cleaned


class LocalStorageBackend:
    backend_name = "local"

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()

    def _resolve_key_path(self, key: str) -> Path:
        rel = normalize_relative_key(key)
        candidate = (self.root_dir / rel).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as exc:
            raise StorageError("Invalid storage path outside root directory") from exc
        return candidate

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> StoredObjectInfo:
        dest = self._resolve_key_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return StoredObjectInfo(
            backend=self.backend_name,
            key=normalize_relative_key(key),
            size_bytes=len(data),
            etag=hashlib.md5(data).hexdigest(),
            sha256_metadata=hashlib.sha256(data).hexdigest(),
        )

    def open_stream(self, key: str) -> Iterator[bytes]:
        path = self._resolve_key_path(key)
        if not path.is_file():
            raise StorageObjectNotFoundError("Document file unavailable")

        def _iter() -> Iterator[bytes]:
            with path.open("rb") as fh:
                while chunk := fh.read(_STREAM_CHUNK_SIZE):
                    yield chunk

        return _iter()

    def get_bytes(self, key: str) -> bytes:
        path = self._resolve_key_path(key)
        if not path.is_file():
            raise StorageObjectNotFoundError("Document file unavailable")
        return path.read_bytes()

    def head_object(self, key: str) -> StoredObjectInfo:
        path = self._resolve_key_path(key)
        if not path.is_file():
            raise StorageObjectNotFoundError("Document file unavailable")
        data = path.read_bytes()
        return StoredObjectInfo(
            backend=self.backend_name,
            key=normalize_relative_key(key),
            size_bytes=len(data),
            etag=hashlib.md5(data).hexdigest(),
            sha256_metadata=hashlib.sha256(data).hexdigest(),
        )

    def delete_object(self, key: str) -> None:
        path = self._resolve_key_path(key)
        if path.is_file():
            path.unlink()


class R2StorageBackend:
    """S3-compatible object storage backend supporting Cloudflare R2 and Supabase Storage."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket_name: str,
        access_key_id: str,
        secret_access_key: str,
        region_name: str = "auto",
        backend_name: str = "r2",
        connect_timeout_seconds: int = 5,
        read_timeout_seconds: int = 15,
        max_retries: int = 2,
        client: Optional[Any] = None,
    ) -> None:
        normalized_backend = (backend_name or "r2").strip().lower()
        endpoint_clean = (endpoint_url or "").strip()
        bucket_clean = (bucket_name or "").strip()
        access_key_clean = (access_key_id or "").strip()
        secret_key_clean = (secret_access_key or "").strip()
        region_clean = (region_name or "").strip()

        if not all(
            [
                endpoint_clean,
                bucket_clean,
                access_key_clean,
                secret_key_clean,
                region_clean,
            ]
        ):
            logger.error(
                "Object storage configuration incomplete backend=%s has_endpoint=%s has_bucket=%s has_access_key=%s has_secret_key=%s has_region=%s",
                normalized_backend,
                bool(endpoint_clean),
                bool(bucket_clean),
                bool(access_key_clean),
                bool(secret_key_clean),
                bool(region_clean),
            )
            raise StorageConfigurationError(
                "Object storage requires endpoint URL, region, bucket name, and access credentials."
            )

        if normalized_backend == "supabase" and region_clean.lower() == "auto":
            logger.error(
                "Invalid Supabase Storage region configuration backend=%s region=auto",
                normalized_backend,
            )
            raise StorageConfigurationError(
                "Supabase Storage requires an explicit project region; 'auto' is not allowed."
            )

        parsed_endpoint = urlparse(endpoint_clean)
        if parsed_endpoint.scheme not in {"http", "https"} or not parsed_endpoint.netloc:
            logger.error(
                "Malformed object storage endpoint URL backend=%s scheme=%s",
                normalized_backend,
                parsed_endpoint.scheme or "missing",
            )
            raise StorageConfigurationError("Invalid object storage endpoint URL.")

        self.backend_name = normalized_backend
        self.bucket_name = bucket_clean
        if client is not None:
            self._client = client
        else:
            try:
                self._client = boto3.client(
                    "s3",
                    endpoint_url=endpoint_clean,
                    aws_access_key_id=access_key_clean,
                    aws_secret_access_key=secret_key_clean,
                    region_name=region_clean,
                    config=BotocoreConfig(
                        signature_version="s3v4",
                        s3={"addressing_style": "path"},
                        request_checksum_calculation="when_required",
                        response_checksum_validation="when_required",
                        connect_timeout=max(1, int(connect_timeout_seconds)),
                        read_timeout=max(1, int(read_timeout_seconds)),
                        retries={"max_attempts": max(0, int(max_retries)) + 1, "mode": "standard"},
                    ),
                )
            except (ValueError, BotoCoreError) as exc:
                logger.exception(
                    "Failed to initialize S3 storage client backend=%s error_type=%s",
                    normalized_backend,
                    type(exc).__name__,
                )
                raise StorageConfigurationError("Invalid object storage client configuration.") from exc

    @staticmethod
    def _extract_error_details(exc: BaseException) -> tuple[str, Optional[str], Optional[int]]:
        error_type = type(exc).__name__
        if not isinstance(exc, ClientError) or not hasattr(exc, "response"):
            return error_type, None, None
        err = exc.response.get("Error", {}) or {}
        code = str(err.get("Code", "")).strip() or None
        status_code = (exc.response.get("ResponseMetadata") or {}).get("HTTPStatusCode")
        return error_type, code, status_code

    def _log_operation_failure(
        self,
        *,
        operation: str,
        key: str,
        exc: BaseException,
    ) -> None:
        error_type, s3_code, http_status = self._extract_error_details(exc)
        logger.exception(
            "Object storage operation failed backend=%s operation=%s bucket=%s key=%s error_type=%s s3_code=%s http_status=%s",
            self.backend_name,
            operation,
            self.bucket_name,
            key,
            error_type,
            s3_code or "none",
            http_status if http_status is not None else "none",
        )

    @staticmethod
    def _is_not_found(exc: ClientError) -> bool:
        err = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
        code = str(err.get("Code", "")).strip()
        status_code = (
            exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if hasattr(exc, "response")
            else None
        )
        return code in {"NoSuchKey", "NotFound", "404"} or status_code == 404

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> StoredObjectInfo:
        clean_key = normalize_relative_key(key)
        sha256_hex = hashlib.sha256(data).hexdigest()
        merged_meta = {"sha256": sha256_hex}
        if metadata:
            merged_meta.update({str(k): str(v) for k, v in metadata.items()})

        try:
            resp = self._client.put_object(
                Bucket=self.bucket_name,
                Key=clean_key,
                Body=BytesIO(data),
                ContentLength=len(data),
                ContentType=content_type,
                Metadata=merged_meta,
            )
        except (ClientError, BotoCoreError, OSError) as exc:
            self._log_operation_failure(operation="put_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable during upload") from exc

        etag_raw = str(resp.get("ETag", "")).strip().strip('"') or None
        return StoredObjectInfo(
            backend=self.backend_name,
            key=clean_key,
            size_bytes=len(data),
            etag=etag_raw,
            sha256_metadata=sha256_hex,
        )

    def open_stream(self, key: str) -> Iterator[bytes]:
        clean_key = normalize_relative_key(key)
        try:
            resp = self._client.get_object(Bucket=self.bucket_name, Key=clean_key)
            body: BinaryIO = resp["Body"]
        except ClientError as exc:
            if self._is_not_found(exc):
                raise StorageObjectNotFoundError("Document file unavailable") from exc
            self._log_operation_failure(operation="get_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable during retrieval") from exc
        except (BotoCoreError, OSError, KeyError) as exc:
            self._log_operation_failure(operation="get_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable during retrieval") from exc

        def _iter() -> Iterator[bytes]:
            try:
                while chunk := body.read(_STREAM_CHUNK_SIZE):
                    yield chunk
            finally:
                close_fn = getattr(body, "close", None)
                if callable(close_fn):
                    close_fn()

        return _iter()

    def get_bytes(self, key: str) -> bytes:
        return b"".join(self.open_stream(key))

    def head_object(self, key: str) -> StoredObjectInfo:
        clean_key = normalize_relative_key(key)
        try:
            resp = self._client.head_object(Bucket=self.bucket_name, Key=clean_key)
        except ClientError as exc:
            if self._is_not_found(exc):
                raise StorageObjectNotFoundError("Document file unavailable") from exc
            self._log_operation_failure(operation="head_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable") from exc
        except (BotoCoreError, OSError) as exc:
            self._log_operation_failure(operation="head_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable") from exc

        meta = resp.get("Metadata") or {}
        return StoredObjectInfo(
            backend=self.backend_name,
            key=clean_key,
            size_bytes=int(resp.get("ContentLength", 0)),
            etag=str(resp.get("ETag", "")).strip().strip('"') or None,
            sha256_metadata=meta.get("sha256"),
        )

    def delete_object(self, key: str) -> None:
        clean_key = normalize_relative_key(key)
        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=clean_key)
        except (ClientError, BotoCoreError, OSError) as exc:
            self._log_operation_failure(operation="delete_object", key=clean_key, exc=exc)
            raise StorageUnavailableError("Object storage service unavailable during deletion") from exc


S3StorageBackend = R2StorageBackend


def get_storage_backend(
    backend_name: Optional[str] = None,
    settings_override: Optional[Settings] = None,
) -> StorageBackend:
    settings = settings_override or get_settings()
    selected = (backend_name or settings.storage_backend or "local").strip().lower()

    if selected == "local":
        return LocalStorageBackend(Path(settings.storage_local_root))

    if selected == "r2":
        return R2StorageBackend(
            endpoint_url=settings.r2_endpoint_url or "",
            bucket_name=settings.r2_bucket_name or "",
            access_key_id=settings.r2_access_key_id or "",
            secret_access_key=settings.r2_secret_access_key or "",
            region_name=settings.r2_region,
            backend_name="r2",
            connect_timeout_seconds=settings.r2_connect_timeout_seconds,
            read_timeout_seconds=settings.r2_read_timeout_seconds,
            max_retries=settings.r2_max_retries,
        )

    if selected in ("supabase", "s3"):
        return R2StorageBackend(
            endpoint_url=settings.s3_endpoint_url or "",
            bucket_name=settings.s3_bucket_name or "",
            access_key_id=settings.s3_access_key_id or "",
            secret_access_key=settings.s3_secret_access_key or "",
            region_name=settings.s3_region or "",
            backend_name=selected,
            connect_timeout_seconds=settings.r2_connect_timeout_seconds,
            read_timeout_seconds=settings.r2_read_timeout_seconds,
            max_retries=settings.r2_max_retries,
        )

    raise StorageConfigurationError(f"Unsupported storage backend '{selected}'")


def safe_cleanup_uploaded_objects(
    backend: StorageBackend,
    keys: Iterable[str],
) -> None:
    """Best-effort compensating cleanup after DB failure; never masks the original error."""
    for key in keys:
        try:
            backend.delete_object(key)
        except Exception as exc:
            logger.exception(
                "Compensating storage cleanup failed backend=%s key=%s error_type=%s",
                backend.backend_name,
                key,
                type(exc).__name__,
            )
