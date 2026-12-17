export type AnalyticsDatePreset =
  | '7d'
  | '30d'
  | '90d'
  | 'ytd'
  | 'this_week'
  | 'this_month'
  | 'custom';

export type CompareMode = 'previous_period' | 'previous_week' | 'previous_month';

export type TrendInterval = 'day' | 'week' | 'month';

export type ProfitBasis = 'exact' | 'estimated' | 'partial' | 'no_sales' | 'redacted';

export interface PeriodWindow {
  start_date: string;
  end_date: string;
  previous_start_date: string;
  previous_end_date: string;
  label: string;
  previous_label: string;
}

export interface SalesMetrics {
  net_sales: number;
  total_revenue: number;
  gross_profit: number | null;
  gross_margin_pct: number | null;
  total_orders: number;
  average_bill_value: number;
  total_units_sold: number;
  total_discount: number;
  total_tax: number;
}

export interface SalesDeltas {
  net_sales_pct: number | null;
  gross_profit_pct: number | null;
  total_orders_pct: number | null;
  average_bill_value_pct: number | null;
}

export interface LiveInventoryKpis {
  inventory_value: number | null;
  active_skus: number;
  low_stock_count: number;
  out_of_stock_count: number;
}

export interface SalesSummaryResponse {
  scope: string;
  period: PeriodWindow;
  current: SalesMetrics;
  previous: SalesMetrics;
  deltas: SalesDeltas;
  profit_basis: ProfitBasis;
  estimated_items_count: number;
  missing_cost_items_count: number;
  inventory: LiveInventoryKpis;
}

export interface SalesTrendPointApi {
  bucket: string;
  label: string;
  net_sales: number;
  total_revenue: number;
  gross_profit: number | null;
  orders: number;
  units_sold: number;
  target: number;
}

export interface SalesTrendResponse {
  scope: string;
  interval: string;
  profit_basis: ProfitBasis;
  items: SalesTrendPointApi[];
}

export interface BranchComparisonItem {
  branch_id: string;
  code: string;
  name: string;
  city: string;
  manager_name: string;
  status: string;
  net_sales: number;
  total_revenue: number;
  gross_profit: number | null;
  gross_margin_pct: number | null;
  orders_count: number;
  average_bill_value: number;
  units_sold: number;
  target_sales: number;
  attainment_pct: number;
  best_selling_product: string | null;
  best_selling_sku: string | null;
  profit_basis: ProfitBasis;
}

export interface BranchComparisonResponse {
  scope: string;
  period: PeriodWindow;
  profit_basis: ProfitBasis;
  items: BranchComparisonItem[];
}

export interface ProductSalesItem {
  product_id: number | null;
  sku: string;
  product_name: string;
  category: string;
  units_sold: number;
  net_sales: number;
  cogs: number | null;
  gross_profit: number | null;
  gross_margin_pct: number | null;
  avg_selling_price: number;
  bills_count: number;
  available_stock?: number;
  reorder_level?: number;
  profit_is_estimated: boolean;
}

export interface ProductSalesListResponse {
  scope: string;
  items: ProductSalesItem[];
  total: int_number;
  page: number;
  page_size: number;
  total_pages: number;
  profit_basis: ProfitBasis;
}

type int_number = number;

export interface CategorySalesItem {
  category: string;
  units_sold: number;
  net_sales: number;
  gross_profit: number | null;
  gross_margin_pct: number | null;
  share_pct: number;
  bills_count: number;
  available_stock?: number;
  reorder_level?: number;
  profit_is_estimated: boolean;
}

export interface CategorySalesResponse {
  scope: string;
  total_net_sales: number;
  profit_basis: ProfitBasis;
  items: CategorySalesItem[];
}

export interface AnalyticsBillItem {
  sku: string;
  product_name: string;
  category: string;
  quantity: number;
  unit_price: number;
  cost_price_at_sale: number | null;
  discount_amount: number;
  tax_amount: number;
  net_sales_amount: number;
  gross_profit: number | null;
  profit_is_estimated: boolean;
}

export interface AnalyticsBill {
  id: number;
  bill_number: string;
  branch_id: string;
  branch_code: string;
  branch_name: string;
  cashier_name: string;
  customer_name: string;
  payment_method: string;
  subtotal: number;
  discount_amount: number;
  tax_amount: number;
  net_sales: number;
  total_amount: number;
  gross_profit: number | null;
  profit_is_estimated: boolean;
  status: string;
  created_at: string;
  items: AnalyticsBillItem[];
}

export interface AnalyticsBillsResponse {
  scope: string;
  items: AnalyticsBill[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}
