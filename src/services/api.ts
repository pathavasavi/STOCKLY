import type {
  AnalyticsBillsResponse,
  AnalyticsDatePreset,
  BranchComparisonResponse,
  CategorySalesResponse,
  CompareMode,
  ProductSalesListResponse,
  SalesSummaryResponse,
  SalesTrendResponse,
  TrendInterval,
} from '../types/analytics';
import type {
  AppSettingsConfig,
  AuthenticatedUser,
  LoginResponse,
  PosBill,
  UserManagementRecord,
  UserResetPasswordResponse,
  UserRole,
} from '../types/auth';
import type {
  ConsolidatedInventoryResponse,
  ExpiryAlertsResponse,
  InventoryBatchRecord,
  InventoryItemRecord,
  InventoryListResponse,
  MovementType,
  ProductDetail,
  ProductListResponse,
  ProductRecord,
  StockMovementListResponse,
  StockMovementRecord,
} from '../types/inventory';
import type {
  NotificationListResponse,
  NotificationRecord,
  NotificationSyncResponse,
} from '../types/notifications';
import type {
  PurchaseOrderDetail,
  PurchaseOrderItemInput,
  PurchaseOrderSummary,
  PurchaseSuggestionsResponse,
  SupplierDetail,
  SupplierListResponse,
  SupplierProductLinkInput,
  SupplierRecord,
} from '../types/purchasing';
import type {
  BranchIntelligenceSummaryResponse,
  ExcessInventoryResponse,
  FestivalAlertsApiResponse,
  FestivalListResponse,
  FestivalRecord,
  ForecastEvaluationResponse,
  ModelInfoResponse,
  ProductForecastDetailResponse,
  ProductForecastListResponse,
  RetrainModelResponse,
} from '../types/forecasting';
import type {
  BranchRankingsResponse,
  BusinessVerificationRecord,
  DocumentUploadPayload,
  VerificationStatus,
  WorkspaceRegisterPayload,
} from '../types/verification';
import type {
  PurchaseOrderRecord,
  StockTransferBranchOption,
  StockTransferRecord,
  StockTransferSourceProduct,
  StockTransferStatus,
} from '../types/retail';

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? '';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

let inMemoryToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function setAuthToken(token: string | null) {
  inMemoryToken = token;
}

export function getAuthToken(): string | null {
  return inMemoryToken;
}

export function registerUnauthorizedHandler(handler: () => void) {
  unauthorizedHandler = handler;
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  skipUnauthorizedCallback = false
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }
  if (inMemoryToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${inMemoryToken}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  });

  if (response.status === 401 && !skipUnauthorizedCallback && unauthorizedHandler) {
    inMemoryToken = null;
    unauthorizedHandler();
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data?.detail === 'string') {
        detail = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        detail = data.detail[0].msg;
      }
    } catch {
      // keep default error message
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export async function loginApi(
  identifier: string,
  password: string
): Promise<LoginResponse> {
  const data = await apiRequest<LoginResponse>(
    '/api/auth/login',
    {
      method: 'POST',
      body: JSON.stringify({ identifier, password }),
    },
    true
  );
  inMemoryToken = data.access_token;
  return data;
}

export async function logoutApi(): Promise<void> {
  try {
    await apiRequest<{ message: string }>(
      '/api/auth/logout',
      { method: 'POST' },
      true
    );
  } finally {
    inMemoryToken = null;
  }
}

export async function fetchCurrentUserApi(): Promise<AuthenticatedUser> {
  return apiRequest<AuthenticatedUser>('/api/auth/me', {}, true);
}

export interface ApiPurchaseOrder {
  id: string;
  po_number: string;
  sku: string;
  product_name: string;
  branch_id: string;
  branch_name: string;
  supplier: string;
  quantity: number;
  total_cost: number;
  status: 'Draft' | 'Submitted' | 'In Transit' | 'Received';
  eta_date: string;
  source: 'Low Stock' | 'Festival Buffer' | 'Manual';
}

export function mapApiPoToRecord(po: ApiPurchaseOrder): PurchaseOrderRecord {
  return {
    id: po.id,
    poNumber: po.po_number,
    sku: po.sku,
    productName: po.product_name,
    branchId: po.branch_id,
    branchName: po.branch_name,
    supplier: po.supplier,
    quantity: po.quantity,
    totalCost: po.total_cost,
    status: po.status,
    etaDate: po.eta_date,
    source: po.source,
  };
}

export async function fetchPurchaseOrdersApi(
  branchId?: string
): Promise<PurchaseOrderRecord[]> {
  const query = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  const rows = await apiRequest<ApiPurchaseOrder[]>(`/api/purchase-orders${query}`);
  return rows.map(mapApiPoToRecord);
}

export async function createPurchaseOrderApi(payload: {
  sku: string;
  product_name: string;
  branch_id: string;
  supplier: string;
  quantity: number;
  unit_cost: number;
  eta_date: string;
  source: string;
}): Promise<PurchaseOrderRecord> {
  const row = await apiRequest<ApiPurchaseOrder>('/api/purchase-orders', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  return mapApiPoToRecord(row);
}

export async function updatePurchaseOrderStatusApi(
  poId: string,
  status: 'Draft' | 'Submitted' | 'In Transit'
): Promise<PurchaseOrderRecord> {
  const row = await apiRequest<ApiPurchaseOrder>(`/api/purchase-orders/${poId}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  });
  return mapApiPoToRecord(row);
}

export interface ApiStockTransferItem {
  id: number;
  product_id: number | null;
  sku: string;
  product_name: string;
  unit_of_measurement: string;
  requested_qty: number;
  dispatched_qty: number;
  received_qty: number;
  remaining_to_receive_qty: number;
}

export interface ApiStockTransfer {
  id: string;
  transfer_number: string;
  business_id: number | null;
  product_id: number | null;
  sku: string;
  product_name: string;
  from_branch_id: string;
  from_branch_name: string;
  from_branch_surplus: number;
  to_branch_id: string;
  to_branch_name: string;
  to_branch_deficit: number;
  transfer_qty: number;
  dispatched_qty: number;
  received_qty: number;
  estimated_transit_days: number;
  impact_note: string;
  notes: string | null;
  priority: 'High' | 'Medium' | 'Low';
  status: StockTransferStatus;
  is_invalid: boolean;
  validation_error: string | null;
  rejection_reason: string | null;
  cancellation_reason: string | null;
  receipt_notes: string | null;
  created_by_name: string | null;
  submitted_by_name: string | null;
  approved_by_name: string | null;
  rejected_by_name: string | null;
  dispatched_by_name: string | null;
  received_by_name: string | null;
  cancelled_by_name: string | null;
  created_at: string | null;
  updated_at: string | null;
  submitted_at: string | null;
  approved_at: string | null;
  rejected_at: string | null;
  dispatched_at: string | null;
  received_at: string | null;
  cancelled_at: string | null;
  items: ApiStockTransferItem[];
}

function mapApiTransferToRecord(tr: ApiStockTransfer): StockTransferRecord {
  return {
    id: tr.id,
    transferNumber: tr.transfer_number,
    businessId: tr.business_id,
    productId: tr.product_id,
    sku: tr.sku,
    productName: tr.product_name,
    fromBranchId: tr.from_branch_id,
    fromBranchName: tr.from_branch_name,
    fromBranchSurplus: tr.from_branch_surplus,
    toBranchId: tr.to_branch_id,
    toBranchName: tr.to_branch_name,
    toBranchDeficit: tr.to_branch_deficit,
    transferQty: tr.transfer_qty,
    dispatchedQty: tr.dispatched_qty,
    receivedQty: tr.received_qty,
    estimatedTransitDays: tr.estimated_transit_days,
    impactNote: tr.impact_note,
    notes: tr.notes,
    priority: tr.priority,
    status: tr.status,
    isInvalid: tr.is_invalid,
    validationError: tr.validation_error,
    rejectionReason: tr.rejection_reason,
    cancellationReason: tr.cancellation_reason,
    receiptNotes: tr.receipt_notes,
    createdByName: tr.created_by_name,
    submittedByName: tr.submitted_by_name,
    approvedByName: tr.approved_by_name,
    rejectedByName: tr.rejected_by_name,
    dispatchedByName: tr.dispatched_by_name,
    receivedByName: tr.received_by_name,
    cancelledByName: tr.cancelled_by_name,
    createdAt: tr.created_at,
    updatedAt: tr.updated_at,
    submittedAt: tr.submitted_at,
    approvedAt: tr.approved_at,
    rejectedAt: tr.rejected_at,
    dispatchedAt: tr.dispatched_at,
    receivedAt: tr.received_at,
    cancelledAt: tr.cancelled_at,
    items: (tr.items ?? []).map((it) => ({
      id: it.id,
      productId: it.product_id,
      sku: it.sku,
      productName: it.product_name,
      unitOfMeasurement: it.unit_of_measurement,
      requestedQty: it.requested_qty,
      dispatchedQty: it.dispatched_qty,
      receivedQty: it.received_qty,
      remainingToReceiveQty: it.remaining_to_receive_qty,
    })),
  };
}

export async function fetchStockTransfersApi(
  branchId?: string,
  statusFilter?: string,
  search?: string
): Promise<{ items: StockTransferRecord[]; approvedIds: Record<string, boolean> }> {
  const qs = new URLSearchParams();
  if (branchId && branchId !== 'all') qs.set('branch_id', branchId);
  if (statusFilter && statusFilter !== 'All') qs.set('status', statusFilter);
  if (search && search.trim()) qs.set('search', search.trim());
  const query = qs.toString() ? `?${qs.toString()}` : '';
  const rows = await apiRequest<ApiStockTransfer[]>(`/api/stock-transfers${query}`);
  const approvedIds: Record<string, boolean> = {};
  const items = rows.map((tr) => {
    if (
      tr.status === 'Approved' ||
      tr.status === 'Dispatched' ||
      tr.status === 'Partially Received' ||
      tr.status === 'Received'
    ) {
      approvedIds[tr.id] = true;
    }
    return mapApiTransferToRecord(tr);
  });
  return { items, approvedIds };
}

export async function fetchTransferBranchesApi(): Promise<StockTransferBranchOption[]> {
  return apiRequest<StockTransferBranchOption[]>('/api/stock-transfers/branches');
}

export async function fetchTransferSourceStockApi(
  fromBranchId: string,
  search?: string
): Promise<StockTransferSourceProduct[]> {
  const qs = new URLSearchParams({ from_branch_id: fromBranchId });
  if (search && search.trim()) qs.set('search', search.trim());
  return apiRequest<StockTransferSourceProduct[]>(
    `/api/stock-transfers/source-stock?${qs.toString()}`
  );
}

export async function createStockTransferApi(payload: {
  from_branch_id: string;
  to_branch_id: string;
  priority: 'High' | 'Medium' | 'Low';
  estimated_transit_days: number;
  impact_note?: string;
  notes?: string;
  submit_for_approval?: boolean;
  items: { product_id: number; requested_qty: number }[];
}): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>('/api/stock-transfers', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  return mapApiTransferToRecord(row);
}

export async function submitStockTransferApi(
  transferId: string
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/submit`,
    { method: 'POST' }
  );
  return mapApiTransferToRecord(row);
}

export async function approveStockTransferApi(
  transferId: string
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/approve`,
    { method: 'POST' }
  );
  return mapApiTransferToRecord(row);
}

export async function rejectStockTransferApi(
  transferId: string,
  reason: string
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/reject`,
    { method: 'POST', body: JSON.stringify({ reason }) }
  );
  return mapApiTransferToRecord(row);
}

export async function dispatchStockTransferApi(
  transferId: string
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/dispatch`,
    { method: 'POST' }
  );
  return mapApiTransferToRecord(row);
}

export async function receiveStockTransferApi(
  transferId: string,
  payload?: {
    notes?: string;
    items?: { transfer_item_id: number; quantity_received: number }[];
  }
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/receive`,
    {
      method: 'POST',
      ...(payload ? { body: JSON.stringify(payload) } : {}),
    }
  );
  return mapApiTransferToRecord(row);
}

export async function cancelStockTransferApi(
  transferId: string,
  reason?: string
): Promise<StockTransferRecord> {
  const row = await apiRequest<ApiStockTransfer>(
    `/api/stock-transfers/${transferId}/cancel`,
    {
      method: 'POST',
      ...(reason ? { body: JSON.stringify({ reason }) } : {}),
    }
  );
  return mapApiTransferToRecord(row);
}

export async function fetchPosBillsApi(branchId?: string): Promise<PosBill[]> {
  const query = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<PosBill[]>(`/api/pos/bills${query}`);
}

export async function createPosBillApi(payload: {
  branch_id: string;
  customer_name: string;
  customer_phone?: string;
  payment_method: 'UPI' | 'Card' | 'Cash';
  idempotency_key: string;
  items: { sku: string; product_name: string; quantity: number; unit_price: number }[];
}): Promise<PosBill> {
  return apiRequest<PosBill>('/api/pos/bills', {
    method: 'POST',
    headers: {
      'Idempotency-Key': payload.idempotency_key,
    },
    body: JSON.stringify(payload),
  });
}

export async function fetchUsersApi(params?: {
  role?: UserRole;
  branch_id?: string;
  is_active?: boolean;
}): Promise<UserManagementRecord[]> {
  const qs = new URLSearchParams();
  if (params?.role) qs.set('role', params.role);
  if (params?.branch_id) qs.set('branch_id', params.branch_id);
  if (params?.is_active !== undefined) qs.set('is_active', String(params.is_active));
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return apiRequest<UserManagementRecord[]>(`/api/users${suffix}`);
}

export async function createUserApi(payload: {
  username?: string;
  email: string;
  full_name: string;
  password: string;
  role: UserRole;
  branch_id: string | null;
}): Promise<UserManagementRecord> {
  return apiRequest<UserManagementRecord>('/api/users', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateUserApi(
  userId: number,
  payload: {
    full_name?: string;
    email?: string;
    is_active?: boolean;
    role?: UserRole;
    branch_id?: string | null;
    password?: string;
  }
): Promise<UserManagementRecord> {
  return apiRequest<UserManagementRecord>(`/api/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function resetUserPasswordApi(
  userId: number,
  password?: string
): Promise<UserResetPasswordResponse> {
  return apiRequest<UserResetPasswordResponse>(`/api/users/${userId}/reset-password`, {
    method: 'POST',
    body: JSON.stringify(password ? { password } : {}),
  });
}

export async function fetchSettingsApi(): Promise<AppSettingsConfig> {
  return apiRequest<AppSettingsConfig>('/api/settings');
}

export async function updateSettingsApi(payload: {
  safety_cover_days: number;
  auto_draft_festival_pos: boolean;
  default_tax_rate_pct: number;
  safety_service_level_z?: number;
  default_lead_time_days?: number;
  default_lead_time_std_days?: number;
  excess_stock_days_threshold?: number;
  expiry_warning_days?: number;
  expiry_critical_days?: number;
}): Promise<AppSettingsConfig> {
  return apiRequest<AppSettingsConfig>('/api/settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

// --- Products & Inventory APIs ---

export async function fetchProductsApi(params: {
  search?: string;
  category?: string;
  status?: 'all' | 'active' | 'inactive';
  branch_id?: string;
  page?: number;
  page_size?: number;
}): Promise<ProductListResponse> {
  const qs = new URLSearchParams();
  if (params.search) qs.set('search', params.search);
  if (params.category && params.category !== 'All') qs.set('category', params.category);
  if (params.status) qs.set('status', params.status);
  if (params.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  return apiRequest<ProductListResponse>(`/api/products?${qs.toString()}`);
}

export async function lookupProductByBarcodeApi(
  code: string,
  branchId?: string
): Promise<ProductRecord> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<ProductRecord>(
    `/api/products/lookup/barcode/${encodeURIComponent(code.trim())}${qs}`
  );
}

export async function fetchProductDetailApi(
  productId: number,
  branchId?: string
): Promise<ProductDetail> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<ProductDetail>(`/api/products/${productId}${qs}`);
}

export async function createProductApi(payload: {
  name: string;
  sku: string;
  barcode: string;
  category: string;
  brand: string;
  unit_of_measurement: string;
  cost_price: number;
  selling_price: number;
  tax_percentage: number;
  status: 'active' | 'inactive';
  initial_stock?: Record<string, number>;
  minimum_stock_level?: number;
  reorder_level?: number;
}): Promise<ProductRecord> {
  return apiRequest<ProductRecord>('/api/products', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateProductApi(
  productId: number,
  payload: Partial<{
    name: string;
    sku: string;
    barcode: string;
    category: string;
    brand: string;
    unit_of_measurement: string;
    cost_price: number;
    selling_price: number;
    tax_percentage: number;
    status: 'active' | 'inactive';
  }>
): Promise<ProductRecord> {
  return apiRequest<ProductRecord>(`/api/products/${productId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function toggleProductStatusApi(
  productId: number,
  activate: boolean
): Promise<ProductRecord> {
  return apiRequest<ProductRecord>(
    `/api/products/${productId}/${activate ? 'activate' : 'deactivate'}`,
    { method: 'POST' }
  );
}

export async function fetchBranchInventoryApi(params: {
  branch_id?: string;
  search?: string;
  category?: string;
  stock_state?: 'all' | 'in_stock' | 'low_stock' | 'out_of_stock';
  page?: number;
  page_size?: number;
}): Promise<InventoryListResponse> {
  const qs = new URLSearchParams();
  if (params.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params.search) qs.set('search', params.search);
  if (params.category && params.category !== 'All') qs.set('category', params.category);
  if (params.stock_state) qs.set('stock_state', params.stock_state);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  return apiRequest<InventoryListResponse>(`/api/inventory?${qs.toString()}`);
}

export async function fetchConsolidatedInventoryApi(params: {
  search?: string;
  category?: string;
  stock_state?: 'all' | 'in_stock' | 'low_stock' | 'out_of_stock';
  page?: number;
  page_size?: number;
}): Promise<ConsolidatedInventoryResponse> {
  const qs = new URLSearchParams();
  if (params.search) qs.set('search', params.search);
  if (params.category && params.category !== 'All') qs.set('category', params.category);
  if (params.stock_state) qs.set('stock_state', params.stock_state);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  return apiRequest<ConsolidatedInventoryResponse>(
    `/api/inventory/consolidated?${qs.toString()}`
  );
}

export async function adjustInventoryApi(payload: {
  branch_id: string;
  product_id: number;
  movement_type: MovementType;
  quantity_change: number;
  reason?: string;
  reference_id?: string;
  minimum_stock_level?: number;
  reorder_level?: number;
}): Promise<{ inventory: InventoryItemRecord; movement: StockMovementRecord }> {
  return apiRequest<{ inventory: InventoryItemRecord; movement: StockMovementRecord }>(
    '/api/inventory/adjust',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    }
  );
}

export async function updateInventoryThresholdsApi(payload: {
  branch_id: string;
  product_id: number;
  minimum_stock_level: number;
  reorder_level: number;
}): Promise<InventoryItemRecord> {
  return apiRequest<InventoryItemRecord>('/api/inventory/thresholds', {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function fetchStockMovementsApi(params: {
  branch_id?: string;
  product_id?: number;
  movement_type?: MovementType | '';
  search?: string;
  page?: number;
  page_size?: number;
}): Promise<StockMovementListResponse> {
  const qs = new URLSearchParams();
  if (params.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params.product_id) qs.set('product_id', String(params.product_id));
  if (params.movement_type) qs.set('movement_type', params.movement_type);
  if (params.search) qs.set('search', params.search);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  return apiRequest<StockMovementListResponse>(`/api/inventory/movements?${qs.toString()}`);
}

export async function fetchExpiryAlertsApi(params?: {
  branch_id?: string;
  only_alerts?: boolean;
}): Promise<ExpiryAlertsResponse> {
  const qs = new URLSearchParams();
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params?.only_alerts !== undefined) qs.set('only_alerts', String(params.only_alerts));
  const query = qs.toString();
  return apiRequest<ExpiryAlertsResponse>(`/api/inventory/expiry-alerts${query ? `?${query}` : ''}`);
}

export async function createInventoryBatchApi(payload: {
  branch_id: string;
  product_id: number;
  batch_number: string;
  quantity_remaining: number;
  expiry_date?: string | null;
  received_date?: string | null;
  notes?: string;
}): Promise<InventoryBatchRecord> {
  return apiRequest<InventoryBatchRecord>('/api/inventory/batches', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function disposeInventoryBatchApi(
  batchId: number,
  reason?: string
): Promise<InventoryBatchRecord> {
  const qs = reason ? `?reason=${encodeURIComponent(reason)}` : '';
  return apiRequest<InventoryBatchRecord>(`/api/inventory/batches/${batchId}/dispose${qs}`, {
    method: 'POST',
  });
}

// --- Sales Analytics & Branch Performance APIs ---

export interface AnalyticsFilterParams {
  branch_id?: string;
  date_range?: AnalyticsDatePreset;
  start_date?: string;
  end_date?: string;
  compare_mode?: CompareMode;
  product_id?: number;
  category?: string;
  interval?: TrendInterval;
  search?: string;
  sort_by?: 'revenue' | 'quantity' | 'profit' | 'margin';
  page?: number;
  page_size?: number;
  include_cancelled?: boolean;
}

function buildAnalyticsQs(params: AnalyticsFilterParams): string {
  const qs = new URLSearchParams();
  if (params.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params.date_range) qs.set('date_range', params.date_range);
  if (params.start_date) qs.set('start_date', params.start_date);
  if (params.end_date) qs.set('end_date', params.end_date);
  if (params.compare_mode) qs.set('compare_mode', params.compare_mode);
  if (params.product_id) qs.set('product_id', String(params.product_id));
  if (params.category && params.category !== 'All') qs.set('category', params.category);
  if (params.interval) qs.set('interval', params.interval);
  if (params.search) qs.set('search', params.search);
  if (params.sort_by) qs.set('sort_by', params.sort_by);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  if (params.include_cancelled) qs.set('include_cancelled', 'true');
  return qs.toString();
}

export async function fetchAnalyticsSummaryApi(
  params: AnalyticsFilterParams
): Promise<SalesSummaryResponse> {
  return apiRequest<SalesSummaryResponse>(
    `/api/analytics/summary?${buildAnalyticsQs(params)}`
  );
}

export async function fetchAnalyticsTrendApi(
  params: AnalyticsFilterParams
): Promise<SalesTrendResponse> {
  return apiRequest<SalesTrendResponse>(
    `/api/analytics/trend?${buildAnalyticsQs(params)}`
  );
}

export async function fetchAnalyticsBranchesApi(
  params: AnalyticsFilterParams
): Promise<BranchComparisonResponse> {
  return apiRequest<BranchComparisonResponse>(
    `/api/analytics/branches?${buildAnalyticsQs(params)}`
  );
}

export async function fetchAnalyticsProductsApi(
  params: AnalyticsFilterParams
): Promise<ProductSalesListResponse> {
  return apiRequest<ProductSalesListResponse>(
    `/api/analytics/products?${buildAnalyticsQs(params)}`
  );
}

export async function fetchAnalyticsCategoriesApi(
  params: AnalyticsFilterParams
): Promise<CategorySalesResponse> {
  return apiRequest<CategorySalesResponse>(
    `/api/analytics/categories?${buildAnalyticsQs(params)}`
  );
}

export async function fetchAnalyticsBillsApi(
  params: AnalyticsFilterParams
): Promise<AnalyticsBillsResponse> {
  return apiRequest<AnalyticsBillsResponse>(
    `/api/analytics/bills?${buildAnalyticsQs(params)}`
  );
}

export async function cancelPosBillApi(billId: number): Promise<void> {
  await apiRequest(`/api/pos/bills/${billId}/cancel`, { method: 'POST' });
}

// --- Suppliers, Purchase Orders, Receiving & Suggestions APIs ---

export async function fetchSuppliersApi(params: {
  search?: string;
  status?: 'all' | 'active' | 'inactive';
  page?: number;
  page_size?: number;
}): Promise<SupplierListResponse> {
  const qs = new URLSearchParams();
  if (params.search) qs.set('search', params.search);
  if (params.status) qs.set('status', params.status);
  if (params.page) qs.set('page', String(params.page));
  if (params.page_size) qs.set('page_size', String(params.page_size));
  return apiRequest<SupplierListResponse>(`/api/suppliers?${qs.toString()}`);
}

export async function fetchSupplierDetailApi(
  supplierId: number
): Promise<SupplierDetail> {
  return apiRequest<SupplierDetail>(`/api/suppliers/${supplierId}`);
}

export async function createSupplierApi(payload: {
  code: string;
  name: string;
  contact_person: string;
  phone: string;
  email: string;
  address: string;
  default_lead_time_days: number;
  status: 'active' | 'inactive';
  products: SupplierProductLinkInput[];
}): Promise<SupplierRecord> {
  return apiRequest<SupplierRecord>('/api/suppliers', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateSupplierApi(
  supplierId: number,
  payload: Partial<{
    code: string;
    name: string;
    contact_person: string;
    phone: string;
    email: string;
    address: string;
    default_lead_time_days: number;
    status: 'active' | 'inactive';
    products: SupplierProductLinkInput[];
  }>
): Promise<SupplierRecord> {
  return apiRequest<SupplierRecord>(`/api/suppliers/${supplierId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function toggleSupplierStatusApi(
  supplierId: number,
  activate: boolean
): Promise<SupplierRecord> {
  return apiRequest<SupplierRecord>(
    `/api/suppliers/${supplierId}/${activate ? 'activate' : 'deactivate'}`,
    { method: 'POST' }
  );
}

export async function fetchPurchaseOrdersV2Api(params: {
  branch_id?: string;
  supplier_id?: number;
  status?: string;
  search?: string;
}): Promise<PurchaseOrderSummary[]> {
  const qs = new URLSearchParams();
  if (params.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params.supplier_id) qs.set('supplier_id', String(params.supplier_id));
  if (params.status && params.status !== 'All') qs.set('status', params.status);
  if (params.search) qs.set('search', params.search);
  return apiRequest<PurchaseOrderSummary[]>(`/api/purchase-orders?${qs.toString()}`);
}

export async function fetchPurchaseOrderDetailApi(
  poId: string
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}`);
}

export async function createPurchaseOrderV2Api(payload: {
  supplier_id?: number | null;
  supplier?: string;
  branch_id: string;
  expected_delivery_date?: string | null;
  discount_amount?: number;
  notes?: string;
  source?: string;
  submit_for_approval?: boolean;
  items: PurchaseOrderItemInput[];
}): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>('/api/purchase-orders', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateDraftPurchaseOrderApi(
  poId: string,
  payload: {
    supplier_id?: number;
    branch_id?: string;
    expected_delivery_date?: string | null;
    discount_amount?: number;
    notes?: string;
    items?: PurchaseOrderItemInput[];
  }
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function submitPurchaseOrderApi(poId: string): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}/submit`, {
    method: 'POST',
  });
}

export async function approvePurchaseOrderApi(poId: string): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}/approve`, {
    method: 'POST',
  });
}

export async function rejectPurchaseOrderApi(
  poId: string,
  reason: string
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}/reject`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  });
}

export async function cancelPurchaseOrderApi(poId: string): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}/cancel`, {
    method: 'POST',
  });
}

export async function receivePurchaseOrderApi(
  poId: string,
  payload: {
    delivery_reference?: string;
    notes?: string;
    allow_over_receipt?: boolean;
    items: { po_item_id: number; quantity_received: number }[];
  }
): Promise<PurchaseOrderDetail> {
  return apiRequest<PurchaseOrderDetail>(`/api/purchase-orders/${poId}/receive`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function fetchPurchaseSuggestionsApi(
  branchId?: string
): Promise<PurchaseSuggestionsResponse> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<PurchaseSuggestionsResponse>(`/api/purchase-orders/suggestions${qs}`);
}

export async function fetchFestivalsApi(params?: {
  year?: number;
  region?: string;
  branch_id?: string;
}): Promise<FestivalListResponse> {
  const qs = new URLSearchParams();
  if (params?.year) qs.set('year', String(params.year));
  if (params?.region && params.region !== 'All') qs.set('region', params.region);
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  const query = qs.toString();
  return apiRequest<FestivalListResponse>(`/api/festivals${query ? `?${query}` : ''}`);
}

export async function createFestivalApi(payload: {
  code: string;
  name: string;
  festival_category: string;
  region: string;
  alert_lead_days: number;
  default_uplift_pct: number;
  description?: string;
  occurrences?: {
    year: number;
    festival_date: string;
    start_date?: string | null;
    end_date?: string | null;
    notes?: string;
  }[];
  category_mappings?: {
    category_name: string;
    expected_uplift_pct: number;
    priority: 'High' | 'Medium';
  }[];
}): Promise<FestivalRecord> {
  return apiRequest<FestivalRecord>('/api/festivals', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateFestivalApi(
  festivalId: number,
  payload: Partial<{
    name: string;
    festival_category: string;
    region: string;
    alert_lead_days: number;
    default_uplift_pct: number;
    description: string;
    is_active: boolean;
  }>
): Promise<FestivalRecord> {
  return apiRequest<FestivalRecord>(`/api/festivals/${festivalId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export async function upsertFestivalOccurrenceApi(
  festivalId: number,
  year: number,
  payload: {
    year: number;
    festival_date: string;
    start_date?: string | null;
    end_date?: string | null;
    notes?: string;
  }
): Promise<FestivalRecord> {
  return apiRequest<FestivalRecord>(`/api/festivals/${festivalId}/occurrences/${year}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}

export async function replaceFestivalMappingsApi(
  festivalId: number,
  mappings: {
    category_name: string;
    expected_uplift_pct: number;
    priority: 'High' | 'Medium';
    notes?: string;
    is_active: boolean;
  }[]
): Promise<FestivalRecord> {
  return apiRequest<FestivalRecord>(`/api/festivals/${festivalId}/mappings`, {
    method: 'PUT',
    body: JSON.stringify({ mappings }),
  });
}

export async function fetchFestivalAlertsApi(params?: {
  branch_id?: string;
  horizon_days?: number;
  category?: string;
  readiness?: string;
  as_of_date?: string;
}): Promise<FestivalAlertsApiResponse> {
  const qs = new URLSearchParams();
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params?.horizon_days) qs.set('horizon_days', String(params.horizon_days));
  if (params?.category && params.category !== 'All') qs.set('category', params.category);
  if (params?.readiness && params.readiness !== 'All') qs.set('readiness', params.readiness);
  if (params?.as_of_date) qs.set('as_of_date', params.as_of_date);
  const query = qs.toString();
  return apiRequest<FestivalAlertsApiResponse>(
    `/api/festivals/alerts${query ? `?${query}` : ''}`
  );
}

export async function fetchProductForecastsApi(params?: {
  branch_id?: string;
  category?: string;
  search?: string;
  data_basis?: string;
  only_reorder_needed?: boolean;
  page?: number;
  page_size?: number;
}): Promise<ProductForecastListResponse> {
  const qs = new URLSearchParams();
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params?.category && params.category !== 'All') qs.set('category', params.category);
  if (params?.search) qs.set('search', params.search);
  if (params?.data_basis && params.data_basis !== 'all') qs.set('data_basis', params.data_basis);
  if (params?.only_reorder_needed) qs.set('only_reorder_needed', 'true');
  if (params?.page) qs.set('page', String(params.page));
  if (params?.page_size) qs.set('page_size', String(params.page_size));
  const query = qs.toString();
  return apiRequest<ProductForecastListResponse>(
    `/api/forecasting/products${query ? `?${query}` : ''}`
  );
}

export async function fetchForecastEvaluationApi(params?: {
  branch_id?: string;
  holdout_days?: number;
}): Promise<ForecastEvaluationResponse> {
  const qs = new URLSearchParams();
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params?.holdout_days) qs.set('holdout_days', String(params.holdout_days));
  const query = qs.toString();
  return apiRequest<ForecastEvaluationResponse>(
    `/api/forecasting/evaluation${query ? `?${query}` : ''}`
  );
}

export async function fetchForecastDetailApi(
  branchId: string,
  productId: number
): Promise<ProductForecastDetailResponse> {
  return apiRequest<ProductForecastDetailResponse>(
    `/api/forecasting/products/${encodeURIComponent(branchId)}/${productId}/detail`
  );
}

export async function fetchExcessInventoryApi(
  branchId?: string
): Promise<ExcessInventoryResponse> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<ExcessInventoryResponse>(`/api/forecasting/excess${qs}`);
}

export async function fetchBranchIntelligenceSummaryApi(
  branchId?: string
): Promise<BranchIntelligenceSummaryResponse> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<BranchIntelligenceSummaryResponse>(
    `/api/forecasting/branch-summary${qs}`
  );
}

export async function fetchModelInfoApi(): Promise<ModelInfoResponse> {
  return apiRequest<ModelInfoResponse>('/api/forecasting/model-info');
}

export async function retrainModelApi(): Promise<RetrainModelResponse> {
  return apiRequest<RetrainModelResponse>('/api/forecasting/retrain', {
    method: 'POST',
  });
}

// --- Smart Role-Based Notifications APIs ---

export async function fetchNotificationsApi(params?: {
  branch_id?: string;
  category?: string;
  unread_only?: boolean;
  status?: 'active' | 'resolved' | 'all';
  sync?: boolean;
  limit?: number;
}): Promise<NotificationListResponse> {
  const qs = new URLSearchParams();
  if (params?.branch_id && params.branch_id !== 'all') qs.set('branch_id', params.branch_id);
  if (params?.category && params.category !== 'all') qs.set('category', params.category);
  if (params?.unread_only) qs.set('unread_only', 'true');
  if (params?.status) qs.set('status', params.status);
  if (params?.sync !== undefined) qs.set('sync', String(params.sync));
  if (params?.limit) qs.set('limit', String(params.limit));
  const query = qs.toString();
  return apiRequest<NotificationListResponse>(`/api/notifications${query ? `?${query}` : ''}`);
}

export async function syncNotificationsApi(
  branchId?: string
): Promise<NotificationSyncResponse> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<NotificationSyncResponse>(`/api/notifications/sync${qs}`, {
    method: 'POST',
  });
}

export async function markNotificationReadApi(
  notificationId: number,
  isRead = true
): Promise<NotificationRecord> {
  return apiRequest<NotificationRecord>(
    `/api/notifications/${notificationId}/read?is_read=${String(isRead)}`,
    { method: 'PATCH' }
  );
}

export async function markAllNotificationsReadApi(
  branchId?: string
): Promise<{ marked_read: number }> {
  const qs = branchId && branchId !== 'all' ? `?branch_id=${encodeURIComponent(branchId)}` : '';
  return apiRequest<{ marked_read: number }>(`/api/notifications/mark-all-read${qs}`, {
    method: 'POST',
  });
}

// --- Workspace Registration, Branch Rankings & Verification APIs ---

export async function fetchRegistrationChallengeApi(): Promise<{
  challenge_code: string;
  note: string;
}> {
  return apiRequest<{ challenge_code: string; note: string }>(
    '/api/auth/registration-challenge',
    {},
    true
  );
}

export async function registerWorkspaceApi(
  payload: WorkspaceRegisterPayload
): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>(
    '/api/auth/register-workspace',
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
    true
  );
}

export async function fetchMyWorkspaceVerificationApi(): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>('/api/verification/my-workspace');
}

export async function resubmitWorkspaceDocsApi(payload: {
  challenge_code?: string;
  business_proof?: DocumentUploadPayload;
  branch_id?: string;
  storefront_photo?: DocumentUploadPayload;
  interior_photo?: DocumentUploadPayload;
  address_proof?: DocumentUploadPayload;
}): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>('/api/verification/my-workspace/resubmit', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function submitAdditionalBranchApi(payload: {
  code: string;
  name: string;
  city: string;
  region: string;
  street_address: string;
  monthly_target: number;
  challenge_code?: string;
  storefront_photo?: DocumentUploadPayload;
  interior_photo?: DocumentUploadPayload;
  address_proof?: DocumentUploadPayload;
}): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>('/api/verification/my-workspace/branches', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function fetchVerificationQueueApi(
  statusFilter = 'All'
): Promise<BusinessVerificationRecord[]> {
  const qs = statusFilter !== 'All' ? `?status=${encodeURIComponent(statusFilter)}` : '';
  return apiRequest<BusinessVerificationRecord[]>(`/api/verification/queue${qs}`);
}

export async function reviewBusinessVerificationApi(
  businessId: number,
  decision: VerificationStatus,
  notes?: string
): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>(
    `/api/verification/businesses/${businessId}/review`,
    {
      method: 'POST',
      body: JSON.stringify({ decision, notes }),
    }
  );
}

export async function reviewBranchVerificationApi(
  branchId: string,
  decision: VerificationStatus,
  notes?: string
): Promise<BusinessVerificationRecord> {
  return apiRequest<BusinessVerificationRecord>(
    `/api/verification/branches/${branchId}/review`,
    {
      method: 'POST',
      body: JSON.stringify({ decision, notes }),
    }
  );
}

export async function fetchBranchRankingsApi(
  dateRange = '30d'
): Promise<BranchRankingsResponse> {
  return apiRequest<BranchRankingsResponse>(
    `/api/branches/rankings?date_range=${encodeURIComponent(dateRange)}`
  );
}

export async function fetchBranchesApi(): Promise<
  Array<{
    id: string;
    code: string;
    name: string;
    city: string;
    region: string;
    manager_name: string;
    sqft: number;
    staff_count: number;
    status: string;
    inventory_value: number | null;
    sku_count: number;
    monthly_target: number;
    sales_share: number;
    gross_margin_pct: number | null;
    growth_pct: number;
    avg_order_value: number;
    is_active: boolean;
    verification_status?: string;
    photo_url?: string | null;
  }>
> {
  return apiRequest('/api/branches');
}
