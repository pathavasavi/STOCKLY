export type SupplierStatus = 'active' | 'inactive';

export type PurchaseOrderStatus =
  | 'Draft'
  | 'Pending approval'
  | 'Approved'
  | 'Partially received'
  | 'Received'
  | 'Cancelled'
  | 'Submitted'
  | 'In Transit';

export interface SupplierProductLinkInput {
  product_id: number;
  unit_cost?: number | null;
  lead_time_days?: number | null;
  is_preferred: boolean;
}

export interface SupplierProductItem {
  id: number;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_cost: number | null;
  lead_time_days: number | null;
  is_preferred: boolean;
}

import type { BranchPosFreshness } from './forecasting';

export interface SupplierRecord {
  id: number;
  code: string;
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  address: string;
  default_lead_time_days: number;
  status: SupplierStatus;
  products_count: number;
  po_count: number;
  total_purchases_amount: number | null;
  created_at: string;
  updated_at: string;
}

export interface SupplierListResponse {
  items: SupplierRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface SupplierPurchaseHistoryItem {
  id: string;
  po_number: string;
  branch_id: string;
  branch_name: string;
  order_date: string;
  expected_delivery_date: string | null;
  status: string;
  total_amount: number | null;
}

export interface SupplierDetail extends SupplierRecord {
  supplied_products: SupplierProductItem[];
  purchase_history: SupplierPurchaseHistoryItem[];
}

export interface PurchaseOrderItemInput {
  product_id?: number | null;
  sku: string;
  product_name: string;
  ordered_quantity: number;
  unit_cost?: number | null;
  tax_percentage: number;
  discount_amount: number;
}

export interface PurchaseOrderItemRecord {
  id: number;
  product_id: number | null;
  sku: string;
  product_name: string;
  ordered_quantity: number;
  received_quantity: number;
  remaining_quantity: number;
  unit_cost: number | null;
  tax_percentage: number;
  discount_amount: number | null;
  line_subtotal: number | null;
  line_tax: number | null;
  line_total: number | null;
}

export interface PurchaseReceiptRecord {
  id: number;
  delivery_reference: string | null;
  received_by_name: string;
  received_at: string;
  notes: string | null;
  allow_over_receipt: boolean;
  items: {
    po_item_id: number;
    sku: string;
    quantity_received: number;
  }[];
}

export interface PurchaseOrderSummary {
  id: string;
  po_number: string;
  sku: string;
  product_name: string;
  branch_id: string;
  branch_name: string;
  supplier_id: number | null;
  supplier: string;
  quantity: number;
  received_quantity: number;
  total_cost: number | null;
  subtotal_amount: number | null;
  tax_amount: number | null;
  discount_amount: number | null;
  total_amount: number | null;
  status: PurchaseOrderStatus;
  order_date: string;
  expected_delivery_date: string | null;
  eta_date: string;
  source: string;
  created_by_name: string | null;
  approved_by_name: string | null;
  received_by_name: string | null;
  created_at: string;
}

export interface PurchaseOrderDetail extends PurchaseOrderSummary {
  notes: string | null;
  rejection_reason: string | null;
  approved_at: string | null;
  received_at: string | null;
  cancelled_at: string | null;
  items: PurchaseOrderItemRecord[];
  receipts: PurchaseReceiptRecord[];
}

export interface PurchaseSuggestionRecord {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  current_stock: number;
  incoming_stock: number;
  in_transit_transfer_qty?: number;
  minimum_stock_level: number;
  reorder_level: number;
  safety_stock?: number;
  safety_stock_method?: string;
  reorder_point?: number;
  sales_30d_units: number;
  daily_velocity: number;
  lead_time_days: number;
  lead_time_source?: string;
  suggested_order_qty: number;
  calculation_breakdown?: Record<string, unknown> | null;
  preferred_supplier_id: number | null;
  preferred_supplier_name: string | null;
  unit_cost: number | null;
  estimated_purchase_cost: number | null;
  basis_type: 'demand_forecast' | 'reorder_level_fallback';
  basis_label: string;
  reason: string;
  severity: 'Critical' | 'Low';
  actionable?: boolean;
  is_paused_stale_pos?: boolean;
  recommendation_status?: string;
  branch_latest_pos_sale_date?: string | null;
  branch_data_lag_days?: number | null;
}

export interface PurchaseSuggestionsResponse {
  scope: string;
  as_of_date?: string | null;
  latest_pos_sale_date?: string | null;
  data_lag_days?: number | null;
  is_stale_data?: boolean;
  any_branch_stale?: boolean;
  any_branch_missing_history?: boolean;
  replenishment_paused?: boolean;
  stale_data_warning?: string | null;
  actionable_count?: number;
  paused_stale_count?: number;
  active_branch_count?: number;
  fresh_branch_count?: number;
  stale_branch_count?: number;
  missing_history_branch_count?: number;
  branch_freshness?: BranchPosFreshness[];
  total: number;
  items: PurchaseSuggestionRecord[];
}
