import type { NavSection } from './retail';

export type UserRole = 'owner_admin' | 'branch_manager' | 'cashier';

export interface AuthenticatedUser {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  role_label: string;
  branch_id: string | null;
  branch_name: string | null;
  branch_code: string | null;
  business_id?: number | null;
  business_name?: string | null;
  workspace_status?: string;
  is_active: boolean;
  permissions: string[];
  allowed_sections: NavSection[];
  default_section: NavSection;
  last_login_at: string | null;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: AuthenticatedUser;
}

export interface UserManagementRecord {
  id: number;
  username: string;
  email: string;
  full_name: string;
  role: UserRole;
  role_label: string;
  branch_id: string | null;
  branch_code?: string | null;
  branch_name: string | null;
  business_id?: number | null;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface UserResetPasswordResponse {
  id: number;
  username: string;
  email: string;
  temporary_password?: string | null;
  message: string;
}

export interface PosBillItem {
  id: number;
  sku: string;
  product_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface PosBill {
  id: number;
  bill_number: string;
  branch_id: string;
  cashier_user_id: number;
  cashier_name: string;
  customer_name: string;
  customer_phone: string | null;
  payment_method: 'UPI' | 'Card' | 'Cash';
  subtotal: number;
  tax_amount: number;
  total_amount: number;
  status: string;
  idempotency_key?: string | null;
  created_at: string;
  items: PosBillItem[];
}

export interface AppSettingsConfig {
  safety_cover_days: number;
  auto_draft_festival_pos: boolean;
  default_tax_rate_pct: number;
  safety_service_level_z?: number;
  default_lead_time_days?: number;
  default_lead_time_std_days?: number;
  excess_stock_days_threshold?: number;
  expiry_warning_days?: number;
  expiry_critical_days?: number;
  updated_at: string;
}
