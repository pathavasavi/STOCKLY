from datetime import datetime, timezone
import re
import secrets
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_business_scope, require_permission
from app.core.rbac import ROLE_LABELS, Role
from app.core.security import hash_password
from app.db.session import get_db
from app.models.entities import AppSettings, Branch, User, UserSession
from app.schemas import (
    SettingsOut,
    SettingsUpdateRequest,
    UserCreateRequest,
    UserListItemOut,
    UserResetPasswordRequest,
    UserResetPasswordResponse,
    UserUpdateRequest,
)

router = APIRouter(prefix="/api", tags=["Administration"])


def _to_user_list_item(user: User) -> UserListItemOut:
    role = Role(user.role)
    return UserListItemOut(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=role,
        role_label=ROLE_LABELS[role],
        branch_id=user.branch_id,
        branch_code=user.branch.code if user.branch else None,
        branch_name=user.branch.name if user.branch else None,
        business_id=user.business_id,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def _generate_unique_username(db: Session, email: str) -> str:
    local_part = email.split("@", 1)[0].strip().lower()
    base = re.sub(r"[^a-z0-9_.-]+", ".", local_part).strip(".")
    if len(base) < 3:
        base = f"staff.{base or 'user'}"
    base = base[:54]
    candidate = base
    while (
        db.scalar(select(User.id).where(func.lower(User.username) == candidate))
        is not None
    ):
        candidate = f"{base[:48]}.{secrets.token_hex(2)}"
    return candidate


def _validate_target_branch(
    db: Session, *, branch_id: str, admin: User
) -> Branch:
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Assigned branch not found")
    if admin.business_id is not None and branch.business_id != admin.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Assigned branch belongs to another business workspace",
        )
    if branch.verification_status != "Approved" or not branch.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign staff to an unverified or inactive branch",
        )
    return branch


def _revoke_user_sessions(db: Session, user_id: int) -> None:
    now = datetime.now(timezone.utc)
    sessions = db.scalars(
        select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.revoked_at.is_(None),
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now


@router.get("/users", response_model=List[UserListItemOut])
def list_users(
    role: Optional[Role] = Query(default=None),
    branch_id: Optional[str] = Query(default=None),
    is_active: Optional[bool] = Query(default=None),
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> List[UserListItemOut]:
    stmt = (
        select(User)
        .options(joinedload(User.branch))
        .order_by(User.id)
    )
    if admin.business_id is not None:
        stmt = stmt.where(User.business_id == admin.business_id)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if branch_id:
        stmt = stmt.where(User.branch_id == branch_id)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    users = db.scalars(stmt).all()
    return [_to_user_list_item(u) for u in users]


@router.post("/users", response_model=UserListItemOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserListItemOut:
    email_clean = payload.email.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email_clean)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An employee account with this email already exists",
        )

    if payload.username and payload.username.strip():
        username_clean = payload.username.strip().lower()
        if (
            db.scalar(select(User.id).where(func.lower(User.username) == username_clean))
            is not None
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An employee account with this username already exists",
            )
    else:
        username_clean = _generate_unique_username(db, email_clean)

    assigned_branch_id: Optional[str] = None
    assigned_business_id: Optional[int] = admin.business_id

    if payload.role == Role.OWNER_ADMIN:
        assigned_branch_id = None
    else:
        raw_branch = payload.branch_id.strip() if payload.branch_id else None
        if payload.role in (Role.BRANCH_MANAGER, Role.CASHIER) and not raw_branch:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Branch Manager and Cashier accounts must be assigned to a branch",
            )
        if raw_branch:
            branch = _validate_target_branch(db, branch_id=raw_branch, admin=admin)
            assigned_branch_id = branch.id
            if assigned_business_id is None:
                assigned_business_id = branch.business_id

    user = User(
        username=username_clean,
        email=email_clean,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        branch_id=assigned_branch_id,
        business_id=assigned_business_id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    created = db.scalar(
        select(User).options(joinedload(User.branch)).where(User.id == user.id)
    )
    return _to_user_list_item(created)  # type: ignore[arg-type]


@router.patch("/users/{user_id}", response_model=UserListItemOut)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserListItemOut:
    user = db.scalar(
        select(User).options(joinedload(User.branch)).where(User.id == user_id)
    )
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if admin.business_id is not None and user.business_id != admin.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot manage employees from another business workspace",
        )

    if user.id == admin.id and payload.is_active is False:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own admin account",
        )
    if user.id == admin.id and payload.role is not None and payload.role != Role.OWNER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot downgrade your own Owner role",
        )

    should_revoke_sessions = False

    if payload.email is not None:
        email_clean = payload.email.strip().lower()
        conflict = db.scalar(
            select(User.id).where(
                func.lower(User.email) == email_clean,
                User.id != user.id,
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another employee account already uses this email address",
            )
        user.email = email_clean

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()

    next_role = payload.role if payload.role is not None else Role(user.role)
    if payload.role is not None and payload.role != Role(user.role):
        should_revoke_sessions = True
    user.role = next_role

    if next_role == Role.OWNER_ADMIN:
        if user.branch_id is not None:
            should_revoke_sessions = True
        user.branch_id = None
    elif payload.branch_id is not None:
        raw_branch = payload.branch_id.strip()
        if raw_branch == "":
            if user.branch_id is not None:
                should_revoke_sessions = True
            user.branch_id = None
        else:
            branch = _validate_target_branch(db, branch_id=raw_branch, admin=admin)
            if user.branch_id != branch.id:
                should_revoke_sessions = True
            user.branch_id = branch.id

    if next_role in (Role.BRANCH_MANAGER, Role.CASHIER) and not user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Branch Manager and Cashier accounts must remain assigned to a branch",
        )

    if payload.is_active is not None:
        if not payload.is_active and user.is_active:
            should_revoke_sessions = True
        user.is_active = payload.is_active

    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        should_revoke_sessions = True

    if should_revoke_sessions:
        _revoke_user_sessions(db, user.id)

    db.commit()
    updated = db.scalar(
        select(User).options(joinedload(User.branch)).where(User.id == user.id)
    )
    return _to_user_list_item(updated)  # type: ignore[arg-type]


@router.post("/users/{user_id}/reset-password", response_model=UserResetPasswordResponse)
def reset_employee_password(
    user_id: int,
    payload: Optional[UserResetPasswordRequest] = None,
    admin: User = Depends(require_permission("users:manage")),
    db: Session = Depends(get_db),
) -> UserResetPasswordResponse:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if admin.business_id is not None and user.business_id != admin.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot reset accounts belonging to another business workspace",
        )

    generated_password: Optional[str] = None
    if payload and payload.password:
        new_pwd = payload.password
    else:
        generated_password = f"Ap!{secrets.token_urlsafe(9)}"
        new_pwd = generated_password

    user.password_hash = hash_password(new_pwd)
    _revoke_user_sessions(db, user.id)
    db.commit()

    return UserResetPasswordResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        temporary_password=generated_password,
        message=f"Password reset for {user.full_name}; active sessions were signed out.",
    )


@router.get("/settings", response_model=SettingsOut)
def get_app_settings(
    admin: User = Depends(require_permission("settings:manage")),
    db: Session = Depends(get_db),
) -> AppSettings:
    biz_id = require_business_scope(admin)
    row = db.scalar(select(AppSettings).where(AppSettings.business_id == biz_id))
    if row is None:
        row = AppSettings(
            business_id=biz_id,
            safety_cover_days=5,
            auto_draft_festival_pos=True,
            default_tax_rate_pct=12.0,
            safety_service_level_z=1.65,
            default_lead_time_days=5,
            default_lead_time_std_days=1.0,
            excess_stock_days_threshold=60,
            expiry_warning_days=30,
            expiry_critical_days=7,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.put("/settings", response_model=SettingsOut)
def update_app_settings(
    payload: SettingsUpdateRequest,
    admin: User = Depends(require_permission("settings:manage")),
    db: Session = Depends(get_db),
) -> AppSettings:
    biz_id = require_business_scope(admin)
    if payload.expiry_critical_days >= payload.expiry_warning_days:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="expiry_critical_days must be smaller than expiry_warning_days",
        )
    row = db.scalar(select(AppSettings).where(AppSettings.business_id == biz_id))
    if row is None:
        row = AppSettings(business_id=biz_id)
        db.add(row)
    row.safety_cover_days = payload.safety_cover_days
    row.auto_draft_festival_pos = payload.auto_draft_festival_pos
    row.default_tax_rate_pct = payload.default_tax_rate_pct
    row.safety_service_level_z = payload.safety_service_level_z
    row.default_lead_time_days = payload.default_lead_time_days
    row.default_lead_time_std_days = payload.default_lead_time_std_days
    row.excess_stock_days_threshold = payload.excess_stock_days_threshold
    row.expiry_warning_days = payload.expiry_warning_days
    row.expiry_critical_days = payload.expiry_critical_days
    db.commit()
    db.refresh(row)
    return row
