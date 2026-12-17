export type ProductStatus = 'active' | 'inactive';

export type StockState = 'In Stock' | 'Low Stock' | 'Out of Stock';

export type MovementType =
  | 'opening_stock'
  | 'purchase_received'
  | 'sale'
  | 'stock_adjustment'
  | 'transfer_out'
  | 'transfer_in'
  | 'return'
  | 'wastage_expiry';

export interface ProductRecord {
  id: number;
  name: string;
  sku: string;
  barcode: string;
  category: string;
  brand: string;
  unit_of_measurement: string;
  cost_price: number | null;
  selling_price: number;
  tax_percentage: number;
  status: ProductStatus;
  total_stock: number | null;
  branch_stock: number | null;
  created_at: string;
  updated_at: string;
}

export interface ProductListResponse {
  items: ProductRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  categories: string[];
}

export interface ProductBranchStock {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  available_quantity: number;
  minimum_stock_level: number;
  reorder_level: number;
  stock_state: StockState;
  stock_value: number | null;
  last_updated_at: string;
}

export interface ProductDetail extends ProductRecord {
  branch_stocks: ProductBranchStock[];
}

export interface InventoryItemRecord {
  id: number;
  branch_id: string;
  branch_code: string;
  branch_name: string;
  product_id: number;
  sku: string;
  barcode: string;
  product_name: string;
  category: string;
  brand: string;
  unit_of_measurement: string;
  product_status: ProductStatus;
  cost_price: number | null;
  selling_price: number;
  available_quantity: number;
  minimum_stock_level: number;
  reorder_level: number;
  stock_value: number | null;
  stock_state: StockState;
  last_updated_at: string;
}

export interface InventorySummary {
  total_skus: number;
  total_units: number;
  total_stock_value: number | null;
  low_stock_count: number;
  out_of_stock_count: number;
}

export interface InventoryListResponse {
  items: InventoryItemRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary: InventorySummary;
}

export interface ConsolidatedBranchStock {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  available_quantity: number;
  minimum_stock_level: number;
  reorder_level: number;
  stock_value: number | null;
  stock_state: StockState;
  last_updated_at: string;
}

export interface ConsolidatedInventoryItem {
  product_id: number;
  sku: string;
  barcode: string;
  product_name: string;
  category: string;
  brand: string;
  unit_of_measurement: string;
  product_status: ProductStatus;
  cost_price: number | null;
  selling_price: number;
  total_quantity: number;
  total_stock_value: number | null;
  branch_count: number;
  low_stock_branches: number;
  out_of_stock_branches: number;
  stock_state: StockState;
  branches: ConsolidatedBranchStock[];
}

export interface ConsolidatedInventoryResponse {
  items: ConsolidatedInventoryItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary: InventorySummary;
}

export interface StockMovementRecord {
  id: number;
  product_id: number;
  sku: string;
  product_name: string;
  branch_id: string;
  branch_code: string;
  branch_name: string;
  quantity_change: number;
  quantity_before: number;
  quantity_after: number;
  movement_type: MovementType;
  movement_label: string;
  reason: string | null;
  reference_id: string | null;
  user_id: number;
  user_name: string;
  username: string;
  created_at: string;
}

export interface StockMovementListResponse {
  items: StockMovementRecord[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface InventoryBatchRecord {
  id: number;
  branch_id: string;
  branch_code: string;
  branch_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  batch_number: string;
  quantity_remaining: number;
  received_date: string;
  expiry_date: string | null;
  days_until_expiry: number | null;
  expiry_status: 'Expired' | 'Expiring Soon' | 'Approaching Expiry' | 'Healthy' | 'No Expiry Recorded';
  source_po_id: string | null;
  notes: string | null;
  status: string;
  created_at: string;
}

export interface ExpiryAlertsResponse {
  scope: string;
  as_of_date: string;
  warning_days: number;
  critical_days: number;
  expired_count: number;
  expiring_soon_count: number;
  approaching_expiry_count: number;
  total_tracked_batches: number;
  batches_without_expiry: number;
  items: InventoryBatchRecord[];
}
