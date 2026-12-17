from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel


class NotificationOut(BaseModel):
    id: int
    branch_id: Optional[str] = None
    branch_code: Optional[str] = None
    branch_name: Optional[str] = None
    target_role: Optional[str] = None
    category: str
    severity: Literal["critical", "high", "medium", "info"]
    title: str
    message: str
    recommended_action: Optional[str] = None
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    explanation_type: Literal["shap_ml", "rule_based"] = "rule_based"
    explanation_summary: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    status: Literal["active", "resolved"]
    is_read: bool
    read_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    resolved_at: Optional[datetime] = None


class NotificationListResponse(BaseModel):
    scope: str
    unread_count: int
    active_count: int
    total: int
    items: List[NotificationOut]


class NotificationSyncResponse(BaseModel):
    created_count: int
    updated_count: int
    resolved_count: int
    active_count: int
    unread_count: int
