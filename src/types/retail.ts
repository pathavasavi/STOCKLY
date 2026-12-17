export type DateRangeKey = '7d' | '30d' | '90d' | 'ytd';

export type NavSection =
  | 'overview'
  | 'sales-analytics'
  | 'branch-performance'
  | 'pos-billing'
  | 'products-stock'
  | 'suppliers'
  | 'purchase-orders'
  | 'stock-transfers'
  | 'demand-forecasting'
  | 'festival-alerts'
  | 'notifications'
  | 'branches'
  | 'verification'
  | 'verification-review'
  | 'verification-onboarding'
  | 'employees'
  | 'users'
  | 'reports'
  | 'settings';

export interface Branch {
  id: string;
  code: string;
  name: string;
  city: string;
  region: string;
  manager: string;
  sqft: number;
  staffCount: number;
  status: 'Optimal' | 'Attention' | 'Peak Load';
  inventoryValue: number;
  skuCount: number;
  monthlyTarget: number;
  salesShare: number;
  grossMarginPct: number;
  growthPct: number;
  avgOrderValue: number;
  isActive?: boolean;
  verificationStatus?: string;
}

export interface SalesTrendPoint {
  label: string;
  sales: number;
  target: number;
  previousSales: number;
  grossProfit: number;
  orders: number;
}

export interface ProductPerformance {
  id: string;
  sku: string;
  name: string;
  category: 'Apparel' | 'Electronics' | 'Home & Living' | 'Footwear' | 'Accessories';
  unitPrice: number;
  unitsSold: number;
  availableStock: number;
  reorderPoint: number;
  revenue: number;
  marginPct: number;
  stockStatus: 'In Stock' | 'Low Stock' | 'Out of Stock';
  primaryBranchId: string;
  trendPct: number;
}

export interface LowStockItem {
  id: string;
  productId?: number;
  sku: string;
  productName: string;
  category: string;
  branchId: string;
  branchName: string;
  currentStock: number;
  reorderPoint: number;
  incomingStock?: number;
  recommendedOrderQty: number;
  daysRemaining: number | null;
  unitCost: number | null;
  supplierId?: number | null;
  supplier: string;
  basisLabel?: string;
  isPausedStalePos?: boolean;
  severity: 'Critical' | 'Low';
}

export type StockTransferStatus =
  | 'Suggested'
  | 'Draft'
  | 'Submitted'
  | 'Approved'
  | 'Rejected'
  | 'Dispatched'
  | 'Partially Received'
  | 'Received'
  | 'Cancelled';

export interface StockTransferBranchOption {
  id: string;
  code: string;
  name: string;
  city: string;
  region: string;
  is_active: boolean;
  verification_status: string;
}

export interface StockTransferSourceProduct {
  product_id: number;
  sku: string;
  barcode: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  available_quantity: number;
  minimum_stock_level: number;
  reorder_level: number;
}

export interface StockTransferItemRecord {
  id: number;
  productId: number | null;
  sku: string;
  productName: string;
  unitOfMeasurement: string;
  requestedQty: number;
  dispatchedQty: number;
  receivedQty: number;
  remainingToReceiveQty: number;
}

export interface StockTransferSuggestion {
  id: string;
  sku: string;
  productName: string;
  fromBranchId: string;
  fromBranchName: string;
  fromBranchSurplus: number;
  toBranchId: string;
  toBranchName: string;
  toBranchDeficit: number;
  transferQty: number;
  estimatedTransitDays: number;
  impactNote: string;
  priority: 'High' | 'Medium' | 'Low';
  status?: StockTransferStatus;
  transferNumber?: string;
  isInvalid?: boolean;
  validationError?: string | null;
}

export interface StockTransferRecord extends StockTransferSuggestion {
  transferNumber: string;
  businessId: number | null;
  productId: number | null;
  dispatchedQty: number;
  receivedQty: number;
  notes: string | null;
  status: StockTransferStatus;
  isInvalid: boolean;
  validationError: string | null;
  rejectionReason: string | null;
  cancellationReason: string | null;
  receiptNotes: string | null;
  createdByName: string | null;
  submittedByName: string | null;
  approvedByName: string | null;
  rejectedByName: string | null;
  dispatchedByName: string | null;
  receivedByName: string | null;
  cancelledByName: string | null;
  createdAt: string | null;
  updatedAt: string | null;
  submittedAt: string | null;
  approvedAt: string | null;
  rejectedAt: string | null;
  dispatchedAt: string | null;
  receivedAt: string | null;
  cancelledAt: string | null;
  items: StockTransferItemRecord[];
}

export interface PurchaseOrderRecord {
  id: string;
  poNumber: string;
  sku: string;
  productName: string;
  branchId: string;
  branchName: string;
  supplier: string;
  quantity: number;
  totalCost: number;
  status: 'Draft' | 'Submitted' | 'In Transit' | 'Received';
  etaDate: string;
  source: 'Low Stock' | 'Festival Buffer' | 'Manual';
}

export interface FestivalDemandAlert {
  id: string;
  festivalName: string;
  festivalDate: string;
  dateWindow: string;
  daysUntil: number;
  projectedLiftPct: number;
  affectedCategories: string[];
  affectedProducts: string[];
  impactedBranchIds: string[];
  estimatedDemandUnits: number;
  availableStockUnits: number;
  suggestedOrderQty: number;
  estimatedAdditionalRevenue: number;
  readinessStatus: 'Action Required' | 'Buffer Partial' | 'Stocked';
  actionSummary: string;
}

export interface EmployeeRecord {
  id: string;
  empCode: string;
  name: string;
  role: string;
  department: 'Store Operations' | 'Inventory' | 'Sales' | 'Merchandising';
  branchId: string;
  branchName: string;
  shift: 'Morning' | 'General' | 'Evening';
  status: 'Active' | 'On Leave';
  email: string;
}

export interface KpiSummary {
  totalSales: number;
  previousSales: number;
  salesDeltaPct: number;
  grossProfit: number;
  grossMarginPct: number;
  profitDeltaPct: number;
  totalOrders: number;
  ordersDeltaPct: number;
  avgOrderValue: number;
  inventoryValue: number;
  inventoryTurnover: number | null;
  activeSkus: number;
  lowStockCount: number;
  criticalStockCount: number;
  actionableAlertsCount: number;
}

export interface BusinessInsight {
  id: string;
  category: 'Branch' | 'Inventory' | 'Margin' | 'Forecast';
  title: string;
  detail: string;
  metricBadge: string;
  tone: 'positive' | 'warning' | 'neutral';
  targetSection: NavSection;
}
