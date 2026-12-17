from datetime import datetime, timezone
from typing import Callable, Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.rbac import (
    ROLE_ALLOWED_SECTIONS,
    ROLE_DEFAULT_SECTION,
    ROLE_LABELS,
    Role,
    get_permissions_for_role,
    has_permission,
)
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.entities import Branch, User, UserSession
from app.schemas import UserProfileOut


def extract_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token

    settings = get_settings()
    cookie_token = request.cookies.get(settings.cookie_name)
    if cookie_token:
        return cookie_token.strip()
    return None


def build_user_profile(user: User) -> UserProfileOut:
    role = Role(user.role)
    workspace_status = (
        user.business.verification_status if user.business is not None else "Approved"
    )
    if role == Role.OWNER_ADMIN and workspace_status != "Approved":
        permissions = ["verification:submit", "verification:review", "verification:view_proofs"]
        allowed_sections = ["verification-onboarding"]
        default_section = "verification-onboarding"
    else:
        permissions = get_permissions_for_role(role)
        allowed_sections = ROLE_ALLOWED_SECTIONS[role]
        default_section = ROLE_DEFAULT_SECTION[role]

    return UserProfileOut(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=role,
        role_label=ROLE_LABELS[role],
        branch_id=user.branch_id,
        branch_name=user.branch.name if user.branch else None,
        branch_code=user.branch.code if user.branch else None,
        business_id=user.business_id,
        business_name=user.business.trade_name if user.business else None,
        workspace_status=workspace_status,
        is_active=user.is_active,
        permissions=permissions,
        allowed_sections=allowed_sections,
        default_section=default_section,
        last_login_at=user.last_login_at,
    )


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
        jti = str(payload["jti"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session_row = db.scalar(select(UserSession).where(UserSession.jti == jti))
    now = datetime.now(timezone.utc)
    expires_at = (
        session_row.expires_at.replace(tzinfo=timezone.utc)
        if session_row is not None and session_row.expires_at.tzinfo is None
        else (session_row.expires_at if session_row is not None else None)
    )
    if (
        session_row is None
        or session_row.revoked_at is not None
        or expires_at is None
        or expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has expired or been signed out",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.scalar(
        select(User)
        .options(joinedload(User.branch), joinedload(User.business))
        .where(User.id == user_id)
    )
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )

    request.state.token_jti = jti
    return user


def require_roles(*allowed_roles: Role) -> Callable[[User], User]:
    allowed = set(allowed_roles)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if Role(current_user.role) not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this resource",
            )
        return current_user

    return _dependency


def _enforce_workspace_approved(current_user: User, permission: str) -> None:
    if permission in ("verification:submit", "verification:review", "verification:view_proofs"):
        return
    if current_user.business is not None and current_user.business.verification_status != "Approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Workspace verification status is '{current_user.business.verification_status}'. "
                "Full features unlock after reviewer approval."
            ),
        )


def require_permission(permission: str) -> Callable[[User], User]:
    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        _enforce_workspace_approved(current_user, permission)
        if not has_permission(Role(current_user.role), permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission}",
            )
        return current_user

    return _dependency


def require_any_permission(*permissions: str) -> Callable[[User], User]:
    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if not any(
            perm in ("verification:submit", "verification:review", "verification:view_proofs")
            for perm in permissions
        ):
            _enforce_workspace_approved(current_user, permissions[0] if permissions else "")
        role = Role(current_user.role)
        if not any(has_permission(role, perm) for perm in permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource",
            )
        return current_user

    return _dependency


def user_has_all_branch_access(user: User) -> bool:
    return Role(user.role) == Role.OWNER_ADMIN


def resolve_business_scope(current_user: User) -> Optional[int]:
    if current_user.business_id is not None:
        return current_user.business_id
    if current_user.branch is not None:
        return current_user.branch.business_id
    return None


def require_business_scope(current_user: User) -> int:
    biz_id = resolve_business_scope(current_user)
    if biz_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No business workspace is associated with your account",
        )
    return biz_id


def resolve_branch_scope(
    requested_branch_id: Optional[str],
    current_user: User,
    db: Session,
) -> Optional[str]:
    """
    Enforce branch-level AND workspace/business-level isolation server-side.
    - Returns None for 'all branches' when user is permitted (callers must still filter by business_id).
    - Raises 403 Forbidden if a branch-scoped user attempts to access 'all' or another branch,
      or if an Owner attempts to access a branch belonging to another business workspace.
    """
    if user_has_all_branch_access(current_user):
        if requested_branch_id is None or requested_branch_id == "all":
            return None
        branch = db.get(Branch, requested_branch_id)
        if branch is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Branch '{requested_branch_id}' not found",
            )
        if (
            current_user.business_id is not None
            and branch.business_id != current_user.business_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: branch belongs to another business workspace",
            )
        return branch.id

    if not current_user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No branch is assigned to your account",
        )

    if requested_branch_id is not None and requested_branch_id != current_user.branch_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you are restricted to your assigned branch",
        )

    return current_user.branch_id
