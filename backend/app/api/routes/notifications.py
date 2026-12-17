from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_business_scope, require_permission, resolve_branch_scope
from app.core.rbac import Role
from app.db.session import get_db
from app.models.entities import User
from app.schemas.notifications import (
    NotificationListResponse,
    NotificationOut,
    NotificationSyncResponse,
)
from app.services.notifications import (
    list_notifications_for_user,
    mark_all_notifications_read,
    mark_notification_read,
    sync_inventory_and_insight_notifications,
)

router = APIRouter(prefix="/api/notifications", tags=["Smart Notifications"])


@router.get("", response_model=NotificationListResponse)
def get_notifications(
    branch_id: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    unread_only: bool = Query(default=False),
    status_filter: str = Query(default="active", alias="status", pattern=r"^(active|resolved|all)$"),
    sync: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_permission("notifications:read")),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    biz_id = require_business_scope(current_user)
    role = Role(current_user.role)
    scoped_branch = resolve_branch_scope(branch_id, current_user, db)

    if sync and role in (Role.OWNER_ADMIN, Role.BRANCH_MANAGER):
        sync_inventory_and_insight_notifications(
            db,
            business_id=biz_id,
            branch_id=scoped_branch,
            include_owner_insights=(role == Role.OWNER_ADMIN),
        )

    return list_notifications_for_user(
        db,
        current_user=current_user,
        branch_id=scoped_branch,
        category=category,
        unread_only=unread_only,
        status_filter=status_filter,
        limit=limit,
    )


@router.post("/sync", response_model=NotificationSyncResponse)
def sync_notifications(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("notifications:read")),
    db: Session = Depends(get_db),
) -> NotificationSyncResponse:
    biz_id = require_business_scope(current_user)
    role = Role(current_user.role)
    scoped_branch = resolve_branch_scope(branch_id, current_user, db)

    if role == Role.CASHIER:
        # Cashiers never trigger inventory/branch-comparison syncs; return current POS notification counts.
        res = list_notifications_for_user(db, current_user=current_user, branch_id=scoped_branch)
        return NotificationSyncResponse(
            created_count=0,
            updated_count=0,
            resolved_count=0,
            active_count=res.active_count,
            unread_count=res.unread_count,
        )

    created, updated, resolved = sync_inventory_and_insight_notifications(
        db,
        business_id=biz_id,
        branch_id=scoped_branch,
        include_owner_insights=(role == Role.OWNER_ADMIN),
    )
    res = list_notifications_for_user(db, current_user=current_user, branch_id=scoped_branch)
    return NotificationSyncResponse(
        created_count=created,
        updated_count=updated,
        resolved_count=resolved,
        active_count=res.active_count,
        unread_count=res.unread_count,
    )


@router.patch("/{notification_id}/read", response_model=NotificationOut)
def set_notification_read_state(
    notification_id: int,
    is_read: bool = Query(default=True),
    current_user: User = Depends(require_permission("notifications:read")),
    db: Session = Depends(get_db),
) -> NotificationOut:
    return mark_notification_read(
        db, notification_id=notification_id, current_user=current_user, is_read=is_read
    )


@router.post("/mark-all-read")
def mark_all_read(
    branch_id: Optional[str] = Query(default=None),
    current_user: User = Depends(require_permission("notifications:read")),
    db: Session = Depends(get_db),
) -> dict:
    scoped_branch = resolve_branch_scope(branch_id, current_user, db)
    updated_count = mark_all_notifications_read(
        db, current_user=current_user, branch_id=scoped_branch
    )
    return {"marked_read": updated_count}
