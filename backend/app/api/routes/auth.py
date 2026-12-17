from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    build_user_profile,
    extract_token_from_request,
    get_current_user,
)
from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.db.session import get_db
from app.models.entities import User, UserSession
from app.schemas import LoginRequest, LoginResponse, UserProfileOut

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _auth_cookie_attributes(settings: Settings) -> dict[str, object]:
    """Shared cookie security attributes for login set_cookie and logout delete_cookie."""
    return {
        "key": settings.cookie_name,
        "httponly": True,
        "samesite": "lax",
        "secure": settings.cookie_secure,
        "path": "/",
    }


@router.post("/login", response_model=LoginResponse)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    ident = payload.identifier.strip().lower()
    if not ident or not payload.password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Email or username and password are required",
        )

    user = db.scalar(
        select(User)
        .options(joinedload(User.branch))
        .where(
            or_(
                func.lower(User.email) == ident,
                func.lower(User.username) == ident,
            )
        )
    )

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/username or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been deactivated. Contact an administrator.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)

    now = datetime.now(timezone.utc)
    user.last_login_at = now

    token, jti, expires_at = create_access_token(
        user_id=user.id,
        role=user.role.value,
        branch_id=user.branch_id,
    )
    db.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    db.refresh(user)

    settings = get_settings()
    response.set_cookie(
        value=token,
        max_age=settings.access_token_expire_minutes * 60,
        **_auth_cookie_attributes(settings),
    )

    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_at=expires_at,
        user=build_user_profile(user),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    token = extract_token_from_request(request)
    if token:
        try:
            payload = decode_access_token(token)
            jti = str(payload.get("jti", ""))
            if jti:
                session_row = db.scalar(select(UserSession).where(UserSession.jti == jti))
                if session_row is not None and session_row.revoked_at is None:
                    session_row.revoked_at = datetime.now(timezone.utc)
                    db.commit()
        except jwt.PyJWTError:
            pass

    response.delete_cookie(**_auth_cookie_attributes(settings))
    return {"message": "Signed out successfully"}


@router.get("/me", response_model=UserProfileOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfileOut:
    return build_user_profile(current_user)
