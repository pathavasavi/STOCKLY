"""Idempotent production bootstrap command to provision the initial verification reviewer.

Usage (from backend/ after running Alembic migrations):
    APP_ENV=production \
    BOOTSTRAP_REVIEWER_NAME="Platform Reviewer" \
    BOOTSTRAP_REVIEWER_EMAIL="reviewer@example.com" \
    BOOTSTRAP_REVIEWER_PASSWORD="strong-unique-password" \
    python bootstrap_prod.py
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import sys
from typing import Optional

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rbac import Role
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.entities import User


_EMAIL_ADAPTER = TypeAdapter(EmailStr)
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128


@dataclass(frozen=True)
class BootstrapResult:
    created: bool
    email: str
    username: str
    message: str


def _derive_username(email: str, explicit_username: Optional[str]) -> str:
    raw = (explicit_username or email.split("@", 1)[0]).strip().lower()
    sanitized = re.sub(r"[^a-z0-9_.-]+", ".", raw).strip("._-")
    if len(sanitized) < 3:
        sanitized = "reviewer"
    return sanitized[:64]


def bootstrap_reviewer(
    db: Session,
    *,
    app_env: str,
    full_name: Optional[str],
    email: Optional[str],
    password: Optional[str],
    username: Optional[str] = None,
) -> BootstrapResult:
    """Create the initial Owner user idempotently in production only (3-role consolidated)."""
    if app_env.strip().lower() != "production":
        raise RuntimeError(
            "Refusing to run production reviewer bootstrap unless APP_ENV=production."
        )

    name_clean = (full_name or "").strip()
    email_input = (email or "").strip()
    password_raw = password or ""

    if len(name_clean) < 2 or len(name_clean) > 120:
        raise ValueError("BOOTSTRAP_REVIEWER_NAME must be between 2 and 120 characters.")
    try:
        email_clean = str(_EMAIL_ADAPTER.validate_python(email_input)).strip().lower()
    except ValidationError as exc:
        raise ValueError("BOOTSTRAP_REVIEWER_EMAIL must be a valid email address.") from exc
    if not password_raw.strip():
        raise ValueError("BOOTSTRAP_REVIEWER_PASSWORD cannot be blank or whitespace only.")
    if len(password_raw) < PASSWORD_MIN_LENGTH or len(password_raw) > PASSWORD_MAX_LENGTH:
        raise ValueError(
            f"BOOTSTRAP_REVIEWER_PASSWORD must be between {PASSWORD_MIN_LENGTH} and {PASSWORD_MAX_LENGTH} characters."
        )

    existing_by_email = db.scalar(
        select(User).where(func.lower(User.email) == email_clean)
    )
    if existing_by_email is not None:
        if existing_by_email.role != Role.OWNER_ADMIN:
            raise ValueError(
                f"Email '{email_clean}' is already assigned to a non-owner account."
            )
        return BootstrapResult(
            created=False,
            email=existing_by_email.email,
            username=existing_by_email.username,
            message="Owner account already exists; existing password left unchanged.",
        )

    existing_owner = db.scalar(
        select(User).where(User.role == Role.OWNER_ADMIN)
    )
    if existing_owner is not None:
        return BootstrapResult(
            created=False,
            email=existing_owner.email,
            username=existing_owner.username,
            message="Initial owner account already exists; existing password left unchanged.",
        )

    username_clean = _derive_username(email_clean, username)
    existing_by_username = db.scalar(
        select(User).where(func.lower(User.username) == username_clean)
    )
    if existing_by_username is not None:
        raise ValueError(
            f"Derived username '{username_clean}' is already in use; set BOOTSTRAP_REVIEWER_USERNAME."
        )

    reviewer = User(
        username=username_clean,
        email=email_clean,
        full_name=name_clean,
        password_hash=hash_password(password_raw),
        role=Role.OWNER_ADMIN,
        branch_id=None,
        business_id=None,
        is_active=True,
    )
    db.add(reviewer)
    db.commit()
    db.refresh(reviewer)

    return BootstrapResult(
        created=True,
        email=reviewer.email,
        username=reviewer.username,
        message="Created initial production owner account.",
    )


def main() -> int:
    try:
        settings = get_settings()
        with SessionLocal() as db:
            result = bootstrap_reviewer(
                db,
                app_env=settings.app_env,
                full_name=os.environ.get("BOOTSTRAP_REVIEWER_NAME"),
                email=os.environ.get("BOOTSTRAP_REVIEWER_EMAIL"),
                password=os.environ.get("BOOTSTRAP_REVIEWER_PASSWORD"),
                username=os.environ.get("BOOTSTRAP_REVIEWER_USERNAME"),
            )
    except ValidationError as exc:
        missing_or_invalid = ", ".join(
            ".".join(str(part) for part in err["loc"]) for err in exc.errors()
        )
        print(
            f"Bootstrap aborted: invalid or missing backend configuration ({missing_or_invalid}).",
            file=sys.stderr,
        )
        return 1
    except (RuntimeError, ValueError) as exc:
        print(f"Bootstrap aborted: {exc}", file=sys.stderr)
        return 1

    action = "Created" if result.created else "Skipped"
    print(f"{action} reviewer ({result.username} <{result.email}>): {result.message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
