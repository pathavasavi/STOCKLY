export type NotificationSeverity = 'critical' | 'high' | 'medium' | 'info';

export interface NotificationRecord {
  id: number;
  branch_id: string | null;
  branch_code: string | null;
  branch_name: string | null;
  target_role: string | null;
  category: string;
  severity: NotificationSeverity;
  title: string;
  message: string;
  recommended_action: string | null;
  entity_type: string | null;
  entity_id: string | null;
  explanation_type: 'shap_ml' | 'rule_based';
  explanation_summary: string | null;
  metadata: Record<string, unknown> | null;
  status: 'active' | 'resolved';
  is_read: boolean;
  read_at: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface NotificationListResponse {
  scope: string;
  unread_count: number;
  active_count: number;
  total: number;
  items: NotificationRecord[];
}

export interface NotificationSyncResponse {
  created_count: number;
  updated_count: number;
  resolved_count: number;
  active_count: number;
  unread_count: number;
}
