from functools import lru_cache
from pathlib import Path
from typing import Any, List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_LOCAL_UPLOAD_ROOT = str(Path(__file__).resolve().parents[2] / "uploads")


def normalize_database_url(url: str) -> str:
    """Normalize Render/libpq postgres URLs to SQLAlchemy's psycopg v3 dialect."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/vantage_retail"
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    cookie_secure: bool = False
    cookie_name: str = "vantage_access_token"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Persistent file storage ('local' default for dev/tests; 'supabase', 's3', or 'r2' for object storage)
    storage_backend: str = "local"
    storage_local_root: str = DEFAULT_LOCAL_UPLOAD_ROOT

    # Vendor-neutral S3-compatible configuration (used by 'supabase' and 's3')
    s3_endpoint_url: Optional[str] = None
    s3_bucket_name: Optional[str] = None
    s3_access_key_id: Optional[str] = None
    s3_secret_access_key: Optional[str] = None
    s3_region: Optional[str] = None
    s3_key_prefix: str = "verification"

    # Cloudflare R2 configuration (kept for compatibility when storage_backend='r2')
    r2_endpoint_url: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_access_key_id: Optional[str] = None
    r2_secret_access_key: Optional[str] = None
    r2_region: str = "auto"
    r2_key_prefix: str = "verification"
    r2_connect_timeout_seconds: int = 5
    r2_read_timeout_seconds: int = 15
    r2_max_retries: int = 2

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: Any) -> Any:
        if isinstance(value, str):
            return normalize_database_url(value)
        return value

    @field_validator("storage_backend", mode="before")
    @classmethod
    def _validate_storage_backend(cls, value: Any) -> Any:
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized not in ("local", "supabase", "s3", "r2"):
                raise ValueError("STORAGE_BACKEND must be 'local', 'supabase', 's3', or 'r2'")
            return normalized
        return value

    def resolve_object_key_prefix(self, backend_name: Optional[str] = None) -> str:
        selected = (backend_name or self.storage_backend or "local").strip().lower()
        if selected == "r2":
            return self.r2_key_prefix
        if selected in ("supabase", "s3"):
            return self.s3_key_prefix
        return "verification"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
