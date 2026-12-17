import { Fragment, useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Barcode,
  Boxes,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Edit3,
  History,
  Loader2,
  Package,
  PackageCheck,
  Plus,
  Power,
  Search,
  SlidersHorizontal,
} from 'lucide-react';
import { ExcessInventoryPanel, ExpiryAlertsPanel } from './ExcessAndExpiryPanel';
import type { AuthenticatedUser } from '../../types/auth';
import type {
  ConsolidatedInventoryItem,
  InventoryItemRecord,
  InventorySummary,
  MovementType,
  ProductDetail,
  ProductRecord,
  StockMovementRecord,
} from '../../types/inventory';
import type {
  Branch,
  KpiSummary,
  LowStockItem,
  ProductPerformance,
} from '../../types/retail';
import {
  ApiError,
  fetchBranchInventoryApi,
  fetchConsolidatedInventoryApi,
  fetchProductDetailApi,
  fetchProductsApi,
  fetchStockMovementsApi,
  lookupProductByBarcodeApi,
  toggleProductStatusApi,
} from '../../services/api';
import {
  formatCurrencyCompact,
  formatCurrencyExact,
  formatNumber,
} from '../../utils/formatters';
import { LowStockTable } from '../dashboard/LowStockTable';
import { ProductModal } from './ProductModal';
import { PurchaseSuggestionsPanel } from './PurchaseSuggestionsPanel';
import { StockAdjustmentModal } from './StockAdjustmentModal';

interface InventoryViewProps {
  currentUser: AuthenticatedUser;
  branches: Branch[];
  selectedBranchId: string;
  kpis: KpiSummary;
  lowStockItems: LowStockItem[];
  products: ProductPerformance[];
  draftedPoKeys: Record<string, boolean>;
  onDraftPo: (item: LowStockItem) => void;
  globalSearch: string;
}

type InventoryTab = 'stock' | 'catalog' | 'movements' | 'replenishment' | 'excess' | 'expiry';

const MOVEMENT_FILTER_OPTIONS: { value: MovementType | ''; label: string }[] = [
  { value: '', label: 'All Movement Types' },
  { value: 'opening_stock', label: 'Opening stock' },
  { value: 'purchase_received', label: 'Purchase received' },
  { value: 'sale', label: 'Sale' },
  { value: 'stock_adjustment', label: 'Stock adjustment' },
  { value: 'transfer_out', label: 'Transfer out' },
  { value: 'transfer_in', label: 'Transfer in' },
  { value: 'return', label: 'Return' },
  { value: 'wastage_expiry', label: 'Wastage or expiry' },
];

export function InventoryView({
  currentUser,
  branches,
  selectedBranchId,
  kpis,
  lowStockItems,
  draftedPoKeys,
  onDraftPo,
  globalSearch,
}: InventoryViewProps) {
  const isCashier = currentUser.role === 'cashier';
  const canManageProducts = currentUser.permissions.includes('products:manage');
  const canManageInventory = currentUser.permissions.includes('inventory:manage');
  const canViewConsolidated = currentUser.permissions.includes('inventory:view_consolidated');
  const canReadInventory = currentUser.permissions.includes('inventory:read');
  const canViewCost = currentUser.permissions.includes('products:view_cost');
  const canViewInventoryCost = currentUser.permissions.includes('inventory:view_cost');

  const [activeTab, setActiveTab] = useState<InventoryTab>(
    isCashier ? 'catalog' : 'stock'
  );

  useEffect(() => {
    if (isCashier) {
      setActiveTab('catalog');
    }
  }, [isCashier]);

  // Shared feedback banners
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // --- Inventory Tab State ---
  const [invSearch, setInvSearch] = useState(globalSearch);
  const [invCategory, setInvCategory] = useState('All');
  const [invStockState, setInvStockState] = useState<
    'all' | 'in_stock' | 'low_stock' | 'out_of_stock'
  >('all');
  const [invPage, setInvPage] = useState(1);
  const [invLoading, setInvLoading] = useState(false);
  const [branchInventory, setBranchInventory] = useState<InventoryItemRecord[]>([]);
  const [consolidatedInventory, setConsolidatedInventory] = useState<
    ConsolidatedInventoryItem[]
  >([]);
  const [expandedConsolidatedId, setExpandedConsolidatedId] = useState<number | null>(null);
  const [invTotal, setInvTotal] = useState(0);
  const [invTotalPages, setInvTotalPages] = useState(1);
  const [invSummary, setInvSummary] = useState<InventorySummary | null>(null);

  // --- Catalog Tab State ---
  const [catSearch, setCatSearch] = useState(globalSearch);
  const [catCategory, setCatCategory] = useState('All');
  const [catStatus, setCatStatus] = useState<'all' | 'active' | 'inactive'>('all');
  const [catPage, setCatPage] = useState(1);
  const [catLoading, setCatLoading] = useState(false);
  const [catalogProducts, setCatalogProducts] = useState<ProductRecord[]>([]);
  const [catalogCategories, setCatalogCategories] = useState<string[]>([]);
  const [catTotal, setCatTotal] = useState(0);
  const [catTotalPages, setCatTotalPages] = useState(1);

  // Barcode quick lookup
  const [barcodeQuery, setBarcodeQuery] = useState('');
  const [barcodeLoading, setBarcodeLoading] = useState(false);
  const [barcodeResult, setBarcodeResult] = useState<ProductRecord | null>(null);

  // Product detail / modal states
  const [productModalMode, setProductModalMode] = useState<'create' | 'edit' | null>(null);
  const [editingProduct, setEditingProduct] = useState<ProductRecord | null>(null);
  const [detailProduct, setDetailProduct] = useState<ProductDetail | null>(null);
  const [confirmToggleProduct, setConfirmToggleProduct] = useState<ProductRecord | null>(
    null
  );
  const [adjustingItem, setAdjustingItem] = useState<InventoryItemRecord | null>(null);

  // --- Movement History State ---
  const [mvSearch, setMvSearch] = useState('');
  const [mvType, setMvType] = useState<MovementType | ''>('');
  const [mvPage, setMvPage] = useState(1);
  const [mvLoading, setMvLoading] = useState(false);
  const [movements, setMovements] = useState<StockMovementRecord[]>([]);
  const [mvTotal, setMvTotal] = useState(0);
  const [mvTotalPages, setMvTotalPages] = useState(1);

  useEffect(() => {
    setInvSearch(globalSearch);
    setCatSearch(globalSearch);
    setInvPage(1);
    setCatPage(1);
  }, [globalSearch]);

  const showConsolidated =
    selectedBranchId === 'all' && canViewConsolidated && !currentUser.branch_id;

  const loadInventory = useCallback(async () => {
    if (!canReadInventory) return;
    setInvLoading(true);
    setErrorMsg(null);
    const hasTableFilter =
      Boolean(invSearch.trim()) || invCategory !== 'All' || invStockState !== 'all';
    try {
      if (showConsolidated) {
        const [res, scopeRes] = await Promise.all([
          fetchConsolidatedInventoryApi({
            search: invSearch || undefined,
            category: invCategory,
            stock_state: invStockState,
            page: invPage,
            page_size: 10,
          }),
          hasTableFilter
            ? fetchConsolidatedInventoryApi({ page: 1, page_size: 1 })
            : Promise.resolve(null),
        ]);
        setConsolidatedInventory(res.items);
        setBranchInventory([]);
        setInvTotal(res.total);
        setInvTotalPages(res.total_pages);
        setInvSummary(scopeRes ? scopeRes.summary : res.summary);
      } else {
        const branchScope = currentUser.branch_id ?? selectedBranchId;
        const [res, scopeRes] = await Promise.all([
          fetchBranchInventoryApi({
            branch_id: branchScope,
            search: invSearch || undefined,
            category: invCategory,
            stock_state: invStockState,
            page: invPage,
            page_size: 10,
          }),
          hasTableFilter
            ? fetchBranchInventoryApi({ branch_id: branchScope, page: 1, page_size: 1 })
            : Promise.resolve(null),
        ]);
        setBranchInventory(res.items);
        setConsolidatedInventory([]);
        setInvTotal(res.total);
        setInvTotalPages(res.total_pages);
        setInvSummary(scopeRes ? scopeRes.summary : res.summary);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load inventory data.');
    } finally {
      setInvLoading(false);
    }
  }, [
    canReadInventory,
    showConsolidated,
    invSearch,
    invCategory,
    invStockState,
    invPage,
    currentUser.branch_id,
    selectedBranchId,
  ]);

  const loadProducts = useCallback(async () => {
    setCatLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchProductsApi({
        search: catSearch || undefined,
        category: catCategory,
        status: catStatus,
        branch_id: currentUser.branch_id ?? selectedBranchId,
        page: catPage,
        page_size: 10,
      });
      setCatalogProducts(res.items);
      setCatalogCategories(res.categories);
      setCatTotal(res.total);
      setCatTotalPages(res.total_pages);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load product catalog.');
    } finally {
      setCatLoading(false);
    }
  }, [catSearch, catCategory, catStatus, catPage, currentUser.branch_id, selectedBranchId]);

  const loadMovements = useCallback(async () => {
    if (!canReadInventory) return;
    setMvLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchStockMovementsApi({
        branch_id: currentUser.branch_id ?? selectedBranchId,
        movement_type: mvType,
        search: mvSearch || undefined,
        page: mvPage,
        page_size: 12,
      });
      setMovements(res.items);
      setMvTotal(res.total);
      setMvTotalPages(res.total_pages);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load stock movements.');
    } finally {
      setMvLoading(false);
    }
  }, [canReadInventory, currentUser.branch_id, selectedBranchId, mvType, mvSearch, mvPage]);

  useEffect(() => {
    if (activeTab === 'stock') {
      loadInventory();
    } else if (activeTab === 'catalog') {
      loadProducts();
    } else if (activeTab === 'movements') {
      loadMovements();
    }
  }, [activeTab, loadInventory, loadProducts, loadMovements]);

  // Also preload summary KPIs & categories when component mounts or branch changes
  useEffect(() => {
    if (canReadInventory && activeTab !== 'stock') {
      loadInventory();
    }
    if (catalogCategories.length === 0 && activeTab !== 'catalog') {
      fetchProductsApi({
        branch_id: currentUser.branch_id ?? selectedBranchId,
        page: 1,
        page_size: 10,
      })
        .then((res) => setCatalogCategories(res.categories))
        .catch(() => {});
    }
  }, [selectedBranchId]);

  const handleBarcodeLookup = async () => {
    if (!barcodeQuery.trim()) return;
    setBarcodeLoading(true);
    setErrorMsg(null);
    try {
      const found = await lookupProductByBarcodeApi(
        barcodeQuery.trim(),
        currentUser.branch_id ?? selectedBranchId
      );
      setBarcodeResult(found);
    } catch (err) {
      setBarcodeResult(null);
      setErrorMsg(err instanceof ApiError ? err.message : 'Barcode not found.');
    } finally {
      setBarcodeLoading(false);
    }
  };

  const handleConfirmToggleStatus = async () => {
    if (!confirmToggleProduct) return;
    const target = confirmToggleProduct;
    const activate = target.status !== 'active';
    setConfirmToggleProduct(null);
    setErrorMsg(null);
    try {
      await toggleProductStatusApi(target.id, activate);
      setSuccessMsg(
        `Product ${target.sku} ${activate ? 'activated' : 'deactivated'} successfully.`
      );
      loadProducts();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to update product status.');
    }
  };

  const handleOpenDetail = async (productId: number) => {
    setErrorMsg(null);
    try {
      const detail = await fetchProductDetailApi(
        productId,
        currentUser.branch_id ?? selectedBranchId
      );
      setDetailProduct(detail);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load product details.');
    }
  };

  const summaryValue = invSummary ? invSummary.total_stock_value : kpis.inventoryValue;
  const summarySkus = invSummary ? invSummary.total_skus : kpis.activeSkus;
  const summaryLow = invSummary ? invSummary.low_stock_count : kpis.lowStockCount;
  const summaryOut = invSummary ? invSummary.out_of_stock_count : kpis.criticalStockCount;
  const summaryUnits = invSummary ? invSummary.total_units : 0;

  return (
    <div className="space-y-4">
      {/* KPI Summary Strip (hidden for Cashier lookup-only mode) */}
      {!isCashier && (
        <div className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)] overflow-hidden">
          <div
            className={`grid grid-cols-1 divide-y divide-[#ECEEF6] sm:grid-cols-2 sm:divide-y-0 lg:divide-x ${
              canViewInventoryCost ? 'lg:grid-cols-4' : 'lg:grid-cols-3'
            }`}
          >
            {canViewInventoryCost && (
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                  Stock Value (Cost)
                </span>
                <p className="mt-1 text-xl font-semibold text-[#0B1020] tabular-nums">
                  {summaryValue !== null ? formatCurrencyCompact(summaryValue) : '—'}
                </p>
                <p className="text-xs text-[#7C849E] tabular-nums">
                  {formatNumber(summarySkus)} active catalog SKUs
                </p>
              </div>
            )}
            <div className="px-4 py-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                On-Hand Units
              </span>
              <p className="mt-1 text-xl font-semibold text-[#0B1020] tabular-nums">
                {invSummary
                  ? formatNumber(summaryUnits)
                  : kpis.inventoryTurnover !== null
                    ? `${kpis.inventoryTurnover}x`
                    : '—'}
              </p>
              <p className="text-xs text-[#7C849E]">
                {selectedBranchId === 'all'
                  ? 'Consolidated across branches'
                  : branches.find((b) => b.id === selectedBranchId)?.name ?? selectedBranchId}
              </p>
            </div>
            <div className="px-4 py-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Low-Stock Alerts
              </span>
              <p className="mt-1 text-xl font-semibold text-[#0B1020] tabular-nums">
                {summaryLow} SKUs
              </p>
              <p className="text-xs text-amber-700 tabular-nums">
                At or below reorder threshold
              </p>
            </div>
            <div className="px-4 py-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Out-of-Stock SKUs
              </span>
              <p className="mt-1 text-xl font-semibold text-[#0B1020] tabular-nums">
                {summaryOut}
              </p>
              <p className="text-xs text-rose-600 tabular-nums">
                Zero available units in scope
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex flex-wrap items-center rounded-md border border-slate-200 bg-white p-0.5"
          role="tablist"
          aria-label="Products and Inventory Views"
        >
          {canReadInventory && (
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'stock'}
              onClick={() => setActiveTab('stock')}
              className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === 'stock'
                  ? 'bg-slate-900 text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Boxes className="h-3.5 w-3.5" />
              {showConsolidated ? 'Consolidated Stock' : 'Branch Inventory'}
            </button>
          )}
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'catalog'}
            onClick={() => setActiveTab('catalog')}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'catalog'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Package className="h-3.5 w-3.5" />
            {isCashier ? 'Product & Barcode Lookup' : 'Product Catalog'}
          </button>
          {canReadInventory && (
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'movements'}
              onClick={() => setActiveTab('movements')}
              className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === 'movements'
                  ? 'bg-slate-900 text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <History className="h-3.5 w-3.5" />
              Movement History
            </button>
          )}
          {!isCashier && (
            <>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'replenishment'}
                onClick={() => setActiveTab('replenishment')}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === 'replenishment'
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Replenishment Queue
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'excess'}
                onClick={() => setActiveTab('excess')}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === 'excess'
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <PackageCheck className="h-3.5 w-3.5" />
                Excess Stock
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'expiry'}
                onClick={() => setActiveTab('expiry')}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                  activeTab === 'expiry'
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Clock className="h-3.5 w-3.5" />
                Expiry Alerts
              </button>
            </>
          )}
        </div>

        {canManageProducts && (
          <button
            type="button"
            onClick={() => {
              setEditingProduct(null);
              setProductModalMode('create');
            }}
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Product
          </button>
        )}
      </div>

      {/* Feedback Alerts */}
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {errorMsg}
          </span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="text-[11px] font-medium underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {successMsg && (
        <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            {successMsg}
          </span>
          <button
            type="button"
            onClick={() => setSuccessMsg(null)}
            className="text-[11px] font-medium underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* TAB 1: BRANCH / CONSOLIDATED INVENTORY */}
      {activeTab === 'stock' && canReadInventory && (
        <section className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-col gap-2.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                {showConsolidated
                  ? 'Consolidated Multi-Branch Stock'
                  : 'Branch Stock Levels'}
              </h2>
              <p className="text-xs text-slate-500">
                {showConsolidated
                  ? 'Aggregated inventory valuation at cost price with branch-level breakdown'
                  : 'Real-time branch stock quantities, reorder thresholds, and controlled adjustments'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={invSearch}
                  onChange={(e) => {
                    setInvSearch(e.target.value);
                    setInvPage(1);
                  }}
                  placeholder="Search SKU, barcode, name..."
                  className="h-8 w-48 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                />
              </div>

              <select
                aria-label="Filter inventory by category"
                value={invCategory}
                onChange={(e) => {
                  setInvCategory(e.target.value);
                  setInvPage(1);
                }}
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                <option value="All">All Categories</option>
                {catalogCategories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by stock state"
                value={invStockState}
                onChange={(e) => {
                  setInvStockState(
                    e.target.value as 'all' | 'in_stock' | 'low_stock' | 'out_of_stock'
                  );
                  setInvPage(1);
                }}
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                <option value="all">All Stock States</option>
                <option value="in_stock">In Stock</option>
                <option value="low_stock">Low Stock</option>
                <option value="out_of_stock">Out of Stock</option>
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            {showConsolidated ? (
              <table className="w-full min-w-[780px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    <th className="px-4 py-2.5">Product &amp; SKU</th>
                    <th className="px-3 py-2.5">Category</th>
                    <th className="px-3 py-2.5 text-right">Total Qty</th>
                    {canViewInventoryCost && (
                      <th className="px-3 py-2.5 text-right">Stock Value (Cost)</th>
                    )}
                    <th className="px-3 py-2.5 text-right">Branches</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Breakdown</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {invLoading ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                        <span className="inline-flex items-center gap-2">
                          <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                          Loading consolidated stock...
                        </span>
                      </td>
                    </tr>
                  ) : consolidatedInventory.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                        No consolidated inventory records match your current filters.
                      </td>
                    </tr>
                  ) : (
                    consolidatedInventory.map((item) => {
                      const isExpanded = expandedConsolidatedId === item.product_id;
                      return (
                        <Fragment key={item.product_id}>
                          <tr className="hover:bg-slate-50/70">
                            <td className="px-4 py-2.5">
                              <div className="font-medium text-slate-900">
                                {item.product_name}
                              </div>
                              <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-500">
                                <span className="font-mono">{item.sku}</span>
                                <span>·</span>
                                <span className="font-mono">{item.barcode}</span>
                              </div>
                            </td>
                            <td className="px-3 py-2.5">
                              <span className="inline-flex rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">
                                {item.category}
                              </span>
                            </td>
                            <td className="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                              {formatNumber(item.total_quantity)} {item.unit_of_measurement}
                            </td>
                            {canViewInventoryCost && (
                              <td className="px-3 py-2.5 text-right font-medium text-slate-900 tabular-nums">
                                {item.total_stock_value !== null
                                  ? formatCurrencyExact(item.total_stock_value)
                                  : '—'}
                              </td>
                            )}
                            <td className="px-3 py-2.5 text-right text-[11px] text-slate-600 tabular-nums">
                              {item.branch_count} stores
                              {(item.low_stock_branches > 0 ||
                                item.out_of_stock_branches > 0) && (
                                <span className="block text-rose-600">
                                  {item.low_stock_branches} low · {item.out_of_stock_branches} out
                                </span>
                              )}
                            </td>
                            <td className="px-3 py-2.5">
                              <span
                                className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                  item.stock_state === 'In Stock'
                                    ? 'bg-emerald-50 text-emerald-700'
                                    : item.stock_state === 'Low Stock'
                                      ? 'bg-amber-50 text-amber-700'
                                      : 'bg-rose-50 text-rose-700'
                                }`}
                              >
                                {item.stock_state}
                              </span>
                            </td>
                            <td className="px-4 py-2.5 text-right">
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedConsolidatedId(
                                    isExpanded ? null : item.product_id
                                  )
                                }
                                className="rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                              >
                                {isExpanded ? 'Hide Branches' : 'View Branches'}
                              </button>
                            </td>
                          </tr>
                          {isExpanded && (
                            <tr key={`${item.product_id}-exp`} className="bg-slate-50/70">
                              <td colSpan={7} className="px-6 py-3">
                                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
                                  {item.branches.map((br) => (
                                    <div
                                      key={br.branch_id}
                                      className="rounded-md border border-slate-200 bg-white p-2.5"
                                    >
                                      <div className="flex items-center justify-between text-[11px]">
                                        <span className="font-mono font-semibold text-slate-700">
                                          {br.branch_code}
                                        </span>
                                        <span
                                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                            br.stock_state === 'In Stock'
                                              ? 'bg-emerald-50 text-emerald-700'
                                              : br.stock_state === 'Low Stock'
                                                ? 'bg-amber-50 text-amber-700'
                                                : 'bg-rose-50 text-rose-700'
                                          }`}
                                        >
                                          {br.stock_state}
                                        </span>
                                      </div>
                                      <p className="mt-1 truncate text-[11px] text-slate-500">
                                        {br.branch_name}
                                      </p>
                                      <div className="mt-1.5 flex items-baseline justify-between text-xs tabular-nums">
                                        <span className="font-semibold text-slate-900">
                                          {br.available_quantity} units
                                        </span>
                                        {canViewInventoryCost && br.stock_value !== null && (
                                          <span className="text-[11px] text-slate-500">
                                            {formatCurrencyCompact(br.stock_value)}
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      );
                    })
                  )}
                </tbody>
              </table>
            ) : (
              <table className="w-full min-w-[820px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    <th className="px-4 py-2.5">Product &amp; SKU</th>
                    <th className="px-3 py-2.5">Branch</th>
                    <th className="px-3 py-2.5 text-right">Available</th>
                    <th className="px-3 py-2.5 text-right">Min / Reorder</th>
                    {canViewInventoryCost && (
                      <th className="px-3 py-2.5 text-right">Stock Value (Cost)</th>
                    )}
                    <th className="px-3 py-2.5">State</th>
                    <th className="px-3 py-2.5">Last Updated</th>
                    <th className="px-4 py-2.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {invLoading ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                        <span className="inline-flex items-center gap-2">
                          <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                          Loading branch inventory...
                        </span>
                      </td>
                    </tr>
                  ) : branchInventory.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                        No branch inventory records match the selected filters.
                      </td>
                    </tr>
                  ) : (
                    branchInventory.map((inv) => (
                      <tr key={inv.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-slate-900">
                            {inv.product_name}
                          </div>
                          <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-500">
                            <span className="font-mono">{inv.sku}</span>
                            <span>·</span>
                            <span>{inv.brand}</span>
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-slate-700">
                          <span className="font-mono text-[11px] text-slate-500 mr-1">
                            {inv.branch_code}
                          </span>
                          {inv.branch_name}
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                          {formatNumber(inv.available_quantity)} {inv.unit_of_measurement}
                        </td>
                        <td className="px-3 py-2.5 text-right text-[11px] text-slate-500 tabular-nums">
                          {inv.minimum_stock_level} / {inv.reorder_level}
                        </td>
                        {canViewInventoryCost && (
                          <td className="px-3 py-2.5 text-right font-medium text-slate-900 tabular-nums">
                            {inv.stock_value !== null
                              ? formatCurrencyExact(inv.stock_value)
                              : '—'}
                          </td>
                        )}
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              inv.stock_state === 'In Stock'
                                ? 'bg-emerald-50 text-emerald-700'
                                : inv.stock_state === 'Low Stock'
                                  ? 'bg-amber-50 text-amber-700'
                                  : 'bg-rose-50 text-rose-700'
                            }`}
                          >
                            {inv.stock_state}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-[11px] text-slate-500 tabular-nums">
                          {new Date(inv.last_updated_at).toLocaleDateString('en-IN', {
                            day: '2-digit',
                            month: 'short',
                          })}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          {canManageInventory && (
                            <button
                              type="button"
                              onClick={() => setAdjustingItem(inv)}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
                            >
                              Adjust Stock
                            </button>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}
          </div>

          <PaginationFooter
            page={invPage}
            totalPages={invTotalPages}
            total={invTotal}
            onPageChange={setInvPage}
          />
        </section>
      )}

      {/* TAB 2: PRODUCT CATALOG & BARCODE LOOKUP */}
      {activeTab === 'catalog' && (
        <div className="space-y-4">
          {/* Fast Barcode Lookup Bar */}
          <section className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2">
                <Barcode className="h-4 w-4 text-slate-500" />
                <div>
                  <h2 className="text-xs font-semibold text-slate-900">
                    Quick Barcode / SKU Lookup
                  </h2>
                  <p className="text-[11px] text-slate-500">
                    Scan or enter an exact EAN/UPC barcode or SKU to check price and branch availability
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={barcodeQuery}
                  onChange={(e) => setBarcodeQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleBarcodeLookup();
                  }}
                  placeholder="e.g. 8901425004821 or ELC-4821"
                  aria-label="Barcode or SKU lookup"
                  className="h-8 w-56 rounded-md border border-slate-200 bg-slate-50/70 px-2.5 font-mono text-xs text-slate-900 focus:border-blue-600 focus:bg-white focus:outline-none"
                />
                <button
                  type="button"
                  onClick={handleBarcodeLookup}
                  disabled={barcodeLoading}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  {barcodeLoading ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    'Lookup'
                  )}
                </button>
              </div>
            </div>

            {barcodeResult && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-md border border-blue-200 bg-blue-50/60 px-3.5 py-2.5 text-xs">
                <div>
                  <span className="font-semibold text-slate-900">
                    {barcodeResult.name}
                  </span>
                  <span className="ml-2 font-mono text-[11px] text-slate-600">
                    SKU: {barcodeResult.sku} · Barcode: {barcodeResult.barcode}
                  </span>
                  <p className="mt-0.5 text-[11px] text-slate-600">
                    {barcodeResult.brand} · {barcodeResult.category} · Tax{' '}
                    {barcodeResult.tax_percentage}%
                  </p>
                </div>
                <div className="flex items-center gap-4 tabular-nums">
                  <div className="text-right">
                    <span className="block text-[10px] uppercase text-slate-400">
                      Selling Price
                    </span>
                    <span className="font-semibold text-slate-900">
                      {formatCurrencyExact(barcodeResult.selling_price)}
                    </span>
                  </div>
                  <div className="text-right">
                    <span className="block text-[10px] uppercase text-slate-400">
                      {barcodeResult.branch_stock != null ? 'Branch Stock' : 'Total Stock'}
                    </span>
                    <span className="font-semibold text-slate-900">
                      {barcodeResult.branch_stock ?? barcodeResult.total_stock ?? 0}{' '}
                      {barcodeResult.unit_of_measurement}
                    </span>
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Product Catalog Table */}
          <section className="rounded-lg border border-slate-200 bg-white">
            <div className="flex flex-col gap-2.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  {isCashier ? 'Store Product Directory' : 'Master Product Catalog'}
                </h2>
                <p className="text-xs text-slate-500">
                  Search by product name, SKU, or barcode and filter by category or status
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={catSearch}
                    onChange={(e) => {
                      setCatSearch(e.target.value);
                      setCatPage(1);
                    }}
                    placeholder="Search name, SKU, barcode..."
                    aria-label="Search catalog products"
                    className="h-8 w-48 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                  />
                </div>

                <select
                  aria-label="Filter catalog by category"
                  value={catCategory}
                  onChange={(e) => {
                    setCatCategory(e.target.value);
                    setCatPage(1);
                  }}
                  className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
                >
                  <option value="All">All Categories</option>
                  {catalogCategories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter catalog by status"
                  value={catStatus}
                  onChange={(e) => {
                    setCatStatus(e.target.value as 'all' | 'active' | 'inactive');
                    setCatPage(1);
                  }}
                  className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
                >
                  <option value="all">All Statuses</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[780px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    <th className="px-4 py-2.5">Product &amp; Brand</th>
                    <th className="px-3 py-2.5">SKU / Barcode</th>
                    <th className="px-3 py-2.5">Category</th>
                    {!isCashier && canViewCost && <th className="px-3 py-2.5 text-right">Cost</th>}
                    <th className="px-3 py-2.5 text-right">Selling</th>
                    <th className="px-3 py-2.5 text-right">Tax</th>
                    <th className="px-3 py-2.5 text-right">Stock</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {catLoading ? (
                    <tr>
                      <td
                        colSpan={isCashier ? 8 : 9}
                        className="px-4 py-8 text-center text-slate-500"
                      >
                        <span className="inline-flex items-center gap-2">
                          <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                          Loading product catalog...
                        </span>
                      </td>
                    </tr>
                  ) : catalogProducts.length === 0 ? (
                    <tr>
                      <td
                        colSpan={isCashier ? 8 : 9}
                        className="px-4 py-8 text-center text-slate-500"
                      >
                        No products match your search or filter criteria.
                      </td>
                    </tr>
                  ) : (
                    catalogProducts.map((p) => (
                      <tr key={p.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2.5">
                          <button
                            type="button"
                            onClick={() => handleOpenDetail(p.id)}
                            className="text-left font-medium text-slate-900 hover:text-blue-700"
                          >
                            {p.name}
                          </button>
                          <div className="text-[11px] text-slate-500">
                            {p.brand} · {p.unit_of_measurement}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 font-mono text-[11px]">
                          <div className="font-semibold text-slate-800">{p.sku}</div>
                          <div className="text-slate-400">{p.barcode}</div>
                        </td>
                        <td className="px-3 py-2.5">
                          <span className="inline-flex rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[11px] font-medium text-slate-700">
                            {p.category}
                          </span>
                        </td>
                        {!isCashier && canViewCost && (
                          <td className="px-3 py-2.5 text-right text-slate-600 tabular-nums">
                            {p.cost_price != null ? formatCurrencyExact(p.cost_price) : '—'}
                          </td>
                        )}
                        <td className="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                          {formatCurrencyExact(p.selling_price)}
                        </td>
                        <td className="px-3 py-2.5 text-right text-slate-600 tabular-nums">
                          {p.tax_percentage}%
                        </td>
                        <td className="px-3 py-2.5 text-right font-medium text-slate-800 tabular-nums">
                          {formatNumber(p.branch_stock ?? p.total_stock ?? 0)}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              p.status === 'active'
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-slate-100 text-slate-500'
                            }`}
                          >
                            {p.status === 'active' ? 'Active' : 'Inactive'}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleOpenDetail(p.id)}
                              className="rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                            >
                              View
                            </button>
                            {canManageProducts && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingProduct(p);
                                    setProductModalMode('edit');
                                  }}
                                  aria-label={`Edit ${p.sku}`}
                                  className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                                >
                                  <Edit3 className="h-3 w-3" />
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmToggleProduct(p)}
                                  className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium ${
                                    p.status === 'active'
                                      ? 'border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                                      : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                                  }`}
                                >
                                  <Power className="h-3 w-3" />
                                  {p.status === 'active' ? 'Deactivate' : 'Activate'}
                                </button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <PaginationFooter
              page={catPage}
              totalPages={catTotalPages}
              total={catTotal}
              onPageChange={setCatPage}
            />
          </section>
        </div>
      )}

      {/* TAB 3: STOCK MOVEMENT HISTORY */}
      {activeTab === 'movements' && canReadInventory && (
        <section className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-col gap-2.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Stock Movement Audit Log
              </h2>
              <p className="text-xs text-slate-500">
                Immutable ledger of every inventory change, user attribution, and reason
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={mvSearch}
                  onChange={(e) => {
                    setMvSearch(e.target.value);
                    setMvPage(1);
                  }}
                  placeholder="Search SKU, reason, ref..."
                  className="h-8 w-48 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                />
              </div>

              <select
                aria-label="Filter by movement type"
                value={mvType}
                onChange={(e) => {
                  setMvType(e.target.value as MovementType | '');
                  setMvPage(1);
                }}
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                {MOVEMENT_FILTER_OPTIONS.map((opt) => (
                  <option key={opt.value || 'all'} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] border-collapse text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-3 py-2.5">Product</th>
                  <th className="px-3 py-2.5">Branch</th>
                  <th className="px-3 py-2.5">Movement Type</th>
                  <th className="px-3 py-2.5 text-right">Change</th>
                  <th className="px-3 py-2.5 text-right">Before → After</th>
                  <th className="px-3 py-2.5">User</th>
                  <th className="px-4 py-2.5">Reason / Ref</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {mvLoading ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                      <span className="inline-flex items-center gap-2">
                        <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                        Loading movement history...
                      </span>
                    </td>
                  </tr>
                ) : movements.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                      No stock movements recorded for the selected filters.
                    </td>
                  </tr>
                ) : (
                  movements.map((mv) => (
                    <tr key={mv.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-2.5 text-[11px] text-slate-500 tabular-nums whitespace-nowrap">
                        {new Date(mv.created_at).toLocaleString('en-IN', {
                          day: '2-digit',
                          month: 'short',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-medium text-slate-900">{mv.product_name}</div>
                        <div className="font-mono text-[11px] text-slate-500">{mv.sku}</div>
                      </td>
                      <td className="px-3 py-2.5 text-slate-700">
                        <span className="font-mono text-[11px] text-slate-500 mr-1">
                          {mv.branch_code}
                        </span>
                        {mv.branch_name}
                      </td>
                      <td className="px-3 py-2.5">
                        <span className="inline-flex rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                          {mv.movement_label}
                        </span>
                      </td>
                      <td
                        className={`px-3 py-2.5 text-right font-semibold tabular-nums ${
                          mv.quantity_change > 0 ? 'text-emerald-700' : 'text-rose-700'
                        }`}
                      >
                        {mv.quantity_change > 0
                          ? `+${mv.quantity_change}`
                          : mv.quantity_change}
                      </td>
                      <td className="px-3 py-2.5 text-right text-[11px] text-slate-600 tabular-nums">
                        {mv.quantity_before} → <strong>{mv.quantity_after}</strong>
                      </td>
                      <td className="px-3 py-2.5 text-[11px] text-slate-700">
                        {mv.user_name}
                      </td>
                      <td className="px-4 py-2.5 max-w-[220px] text-[11px] text-slate-600">
                        <div className="truncate">{mv.reason || '—'}</div>
                        {mv.reference_id && (
                          <div className="font-mono text-[10px] text-slate-400">
                            Ref: {mv.reference_id}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <PaginationFooter
            page={mvPage}
            totalPages={mvTotalPages}
            total={mvTotal}
            onPageChange={setMvPage}
          />
        </section>
      )}

      {/* TAB 4: REPLENISHMENT QUEUE (LIVE PURCHASE SUGGESTIONS + ALERT QUEUE) */}
      {activeTab === 'replenishment' && !isCashier && (
        <div className="space-y-4">
          <PurchaseSuggestionsPanel
            branchId={currentUser.branch_id ?? selectedBranchId}
            canCreatePo={currentUser.permissions.includes('purchase_orders:manage')}
            canViewCost={currentUser.permissions.includes('products:view_cost')}
            onPoCreated={(poNum) =>
              setSuccessMsg(`Created replenishment order ${poNum}.`)
            }
          />
          <LowStockTable
            items={lowStockItems}
            draftedPoKeys={draftedPoKeys}
            onDraftPo={onDraftPo}
          />
        </div>
      )}

      {/* TAB 5: EXCESS INVENTORY DETECTION & TRANSFER OPPORTUNITIES */}
      {activeTab === 'excess' && !isCashier && (
        <ExcessInventoryPanel
          branchId={currentUser.branch_id ?? selectedBranchId}
          canViewCost={canViewInventoryCost}
        />
      )}

      {/* TAB 6: BATCH EXPIRY ALERTS */}
      {activeTab === 'expiry' && !isCashier && (
        <ExpiryAlertsPanel
          currentUser={currentUser}
          branches={branches}
          selectedBranchId={selectedBranchId}
        />
      )}

      {/* Modals */}
      {productModalMode && (
        <ProductModal
          mode={productModalMode}
          product={editingProduct}
          branches={branches}
          defaultBranchId={selectedBranchId}
          onClose={() => {
            setProductModalMode(null);
            setEditingProduct(null);
          }}
          onSaved={(_saved, msg) => {
            setProductModalMode(null);
            setEditingProduct(null);
            setSuccessMsg(msg);
            loadProducts();
            if (canReadInventory) loadInventory();
          }}
        />
      )}

      {adjustingItem && (
        <StockAdjustmentModal
          item={adjustingItem}
          onClose={() => setAdjustingItem(null)}
          onAdjusted={(_updated, msg) => {
            setAdjustingItem(null);
            setSuccessMsg(msg);
            loadInventory();
          }}
        />
      )}

      {/* Product Detail Drawer/Modal */}
      {detailProduct && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  {detailProduct.name}
                </h3>
                <p className="font-mono text-[11px] text-slate-500">
                  {detailProduct.sku} · Barcode {detailProduct.barcode}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailProduct(null)}
                className="rounded border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                Close
              </button>
            </div>
            <div className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-3 rounded-md border border-slate-200 bg-slate-50/60 p-3 sm:grid-cols-3">
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Brand</span>
                  <p className="font-medium text-slate-900">{detailProduct.brand}</p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Category</span>
                  <p className="font-medium text-slate-900">{detailProduct.category}</p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-slate-400">UOM / Tax</span>
                  <p className="font-medium text-slate-900">
                    {detailProduct.unit_of_measurement} · {detailProduct.tax_percentage}%
                  </p>
                </div>
                {!isCashier && detailProduct.cost_price != null && (
                  <div>
                    <span className="text-[10px] uppercase text-slate-400">Cost Price</span>
                    <p className="font-semibold text-slate-900 tabular-nums">
                      {formatCurrencyExact(detailProduct.cost_price)}
                    </p>
                  </div>
                )}
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Selling Price</span>
                  <p className="font-semibold text-slate-900 tabular-nums">
                    {formatCurrencyExact(detailProduct.selling_price)}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Status</span>
                  <p className="font-medium capitalize text-slate-900">
                    {detailProduct.status}
                  </p>
                </div>
              </div>

              <div>
                <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Branch Availability
                </h4>
                {detailProduct.branch_stocks.length === 0 ? (
                  <p className="text-slate-500">No branch stock records yet.</p>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                    {detailProduct.branch_stocks.map((bs) => (
                      <div
                        key={bs.branch_id}
                        className="flex items-center justify-between px-3 py-2"
                      >
                        <div>
                          <span className="font-mono text-[11px] text-slate-500 mr-1.5">
                            {bs.branch_code}
                          </span>
                          <span className="font-medium text-slate-800">{bs.branch_name}</span>
                        </div>
                        <div className="flex items-center gap-3 tabular-nums">
                          <span className="font-semibold text-slate-900">
                            {bs.available_quantity} {detailProduct.unit_of_measurement}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              bs.stock_state === 'In Stock'
                                ? 'bg-emerald-50 text-emerald-700'
                                : bs.stock_state === 'Low Stock'
                                  ? 'bg-amber-50 text-amber-700'
                                  : 'bg-rose-50 text-rose-700'
                            }`}
                          >
                            {bs.stock_state}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Product Deactivate / Activate Confirmation */}
      {confirmToggleProduct && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-5 shadow-xl space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              {confirmToggleProduct.status === 'active'
                ? 'Deactivate Product?'
                : 'Reactivate Product?'}
            </h3>
            <p className="text-xs text-slate-600">
              {confirmToggleProduct.status === 'active'
                ? `Deactivating ${confirmToggleProduct.name} (${confirmToggleProduct.sku}) will block new POS sales while keeping historical stock movements intact.`
                : `Reactivating ${confirmToggleProduct.name} (${confirmToggleProduct.sku}) will make it available for POS sales again.`}
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmToggleProduct(null)}
                className="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmToggleStatus}
                className={`h-8 rounded-md px-3 text-xs font-medium text-white ${
                  confirmToggleProduct.status === 'active'
                    ? 'bg-rose-600 hover:bg-rose-700'
                    : 'bg-emerald-600 hover:bg-emerald-700'
                }`}
              >
                {confirmToggleProduct.status === 'active' ? 'Deactivate' : 'Activate'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function PaginationFooter({
  page,
  totalPages,
  total,
  onPageChange,
}: {
  page: number;
  totalPages: number;
  total: number;
  onPageChange: (next: number) => void;
}) {
  return (
    <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs text-slate-500">
      <span className="tabular-nums">
        Page {page} of {totalPages} · {total} records
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label="Previous page"
          className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          aria-label="Next page"
          className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
