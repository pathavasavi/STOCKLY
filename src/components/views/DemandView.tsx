import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  BarChart2,
  CalendarClock,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Info,
  Loader2,
  PackagePlus,
  Search,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import type { AuthenticatedUser } from '../../types/auth';
import type { ProductRecord } from '../../types/inventory';
import type {
  FestivalAlertsApiResponse,
  FestivalDemandAlertApi,
  FestivalListResponse,
  ForecastEvaluationResponse,
  ProductForecastDetailResponse,
  ProductForecastListResponse,
  ProductForecastRecord,
} from '../../types/forecasting';
import type {
  PurchaseOrderDetail,
  PurchaseOrderItemInput,
  SupplierRecord,
} from '../../types/purchasing';
import type { Branch, SalesTrendPoint } from '../../types/retail';
import {
  ApiError,
  fetchFestivalAlertsApi,
  fetchFestivalsApi,
  fetchForecastDetailApi,
  fetchForecastEvaluationApi,
  fetchProductForecastsApi,
  fetchProductsApi,
  fetchSuppliersApi,
} from '../../services/api';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';
import { PosFreshnessBanner } from '../common/PosFreshnessBanner';
import { SalesTrendChart } from '../dashboard/SalesTrendChart';
import { FestivalCalendarPanel } from './FestivalCalendarPanel';
import { ForecastAccuracyPanel } from './ForecastAccuracyPanel';
import { ForecastExplainModal } from './ForecastExplainModal';
import { PurchaseOrderModal } from './PurchaseOrderModal';

interface DemandViewProps {
  currentUser: AuthenticatedUser;
  branches: Branch[];
  branchId: string;
  trendData: SalesTrendPoint[];
  scopeLabel: string;
  mode: 'forecasting' | 'alerts';
  globalSearch?: string;
  onPoCreated?: (po: PurchaseOrderDetail) => void;
}

type ForecastSubTab = 'forecasts' | 'accuracy';
type AlertSubTab = 'alerts' | 'calendar';

function DataBasisBadge({
  basis,
  label,
}: {
  basis: ProductForecastRecord['data_basis'];
  label: string;
}) {
  const styles =
    basis === 'historical_data'
      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : basis === 'hybrid_historical_rule'
        ? 'bg-blue-50 text-blue-700 border-blue-200'
        : basis === 'rule_based_estimate'
          ? 'bg-amber-50 text-amber-800 border-amber-200'
          : 'bg-slate-100 text-slate-600 border-slate-200';
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-medium ${styles}`}
    >
      {basis === 'insufficient_history' && <Info className="h-2.5 w-2.5" />}
      {label}
    </span>
  );
}

export function DemandView({
  currentUser,
  branches,
  branchId,
  trendData,
  scopeLabel,
  mode,
  globalSearch = '',
  onPoCreated,
}: DemandViewProps) {
  const [forecastTab, setForecastTab] = useState<ForecastSubTab>('forecasts');
  const [alertTab, setAlertTab] = useState<AlertSubTab>('alerts');

  const canCreatePo = currentUser.permissions.includes('purchase_orders:manage');
  const canManageFestivals = currentUser.permissions.includes('festivals:manage');
  const canViewCost = currentUser.permissions.includes('products:view_cost');
  const canViewProfit = currentUser.permissions.includes('sales:view_company_profit');

  // Forecasting state
  const [forecastRes, setForecastRes] = useState<ProductForecastListResponse | null>(null);
  const [forecastLoading, setForecastLoading] = useState(false);
  const [forecastError, setForecastError] = useState<string | null>(null);
  const [forecastPage, setForecastPage] = useState(1);
  const [forecastBasis, setForecastBasis] = useState('all');
  const [forecastCategory, setForecastCategory] = useState('All');
  const [onlyReorder, setOnlyReorder] = useState(false);
  const [localSearch, setLocalSearch] = useState('');

  // Evaluation state
  const [evalRes, setEvalRes] = useState<ForecastEvaluationResponse | null>(null);
  const [evalLoading, setEvalLoading] = useState(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [holdoutDays, setHoldoutDays] = useState(7);

  // Festival alerts & calendar state
  const [alertsRes, setAlertsRes] = useState<FestivalAlertsApiResponse | null>(null);
  const [alertsLoading, setAlertsLoading] = useState(false);
  const [alertsError, setAlertsError] = useState<string | null>(null);
  const [horizonDays, setHorizonDays] = useState(60);
  const [readinessFilter, setReadinessFilter] = useState('All');
  const [alertCategory, setAlertCategory] = useState('All');

  const [festivalsRes, setFestivalsRes] = useState<FestivalListResponse | null>(null);

  // Draft PO modal state (explicit human review, never auto-created)
  const [poModalContext, setPoModalContext] = useState<{
    branchId: string;
    supplierId: number | null;
    item: PurchaseOrderItemInput;
    source: string;
    notes: string;
    expectedDate?: string;
  } | null>(null);
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [catalogProducts, setCatalogProducts] = useState<ProductRecord[]>([]);
  const [poSuccessMsg, setPoSuccessMsg] = useState<string | null>(null);

  // Explain & 7d Chart Modal state
  const [explainOpen, setExplainOpen] = useState(false);
  const [explainDetail, setExplainDetail] = useState<ProductForecastDetailResponse | null>(null);
  const [explainLoading, setExplainLoading] = useState(false);
  const [explainError, setExplainError] = useState<string | null>(null);

  const handleOpenExplain = async (bId: string, productId: number) => {
    setExplainOpen(true);
    setExplainDetail(null);
    setExplainError(null);
    setExplainLoading(true);
    try {
      const res = await fetchForecastDetailApi(bId, productId);
      setExplainDetail(res);
    } catch (err) {
      setExplainError(
        err instanceof ApiError ? err.message : 'Unable to load 7-day forecast detail and explanations.'
      );
    } finally {
      setExplainLoading(false);
    }
  };

  const effectiveSearch = (localSearch || globalSearch).trim();

  useEffect(() => {
    setForecastPage(1);
  }, [branchId, forecastBasis, forecastCategory, onlyReorder, effectiveSearch]);

  const loadForecasts = useCallback(async () => {
    setForecastLoading(true);
    setForecastError(null);
    try {
      const res = await fetchProductForecastsApi({
        branch_id: branchId,
        category: forecastCategory,
        search: effectiveSearch || undefined,
        data_basis: forecastBasis,
        only_reorder_needed: onlyReorder,
        page: forecastPage,
        page_size: 15,
      });
      setForecastRes(res);
    } catch (err) {
      setForecastError(
        err instanceof ApiError ? err.message : 'Unable to load product forecasts.'
      );
    } finally {
      setForecastLoading(false);
    }
  }, [
    branchId,
    forecastCategory,
    effectiveSearch,
    forecastBasis,
    onlyReorder,
    forecastPage,
  ]);

  const loadEvaluation = useCallback(async () => {
    setEvalLoading(true);
    setEvalError(null);
    try {
      const res = await fetchForecastEvaluationApi({
        branch_id: branchId,
        holdout_days: holdoutDays,
      });
      setEvalRes(res);
    } catch (err) {
      setEvalError(
        err instanceof ApiError ? err.message : 'Unable to evaluate forecasting models.'
      );
    } finally {
      setEvalLoading(false);
    }
  }, [branchId, holdoutDays]);

  const loadAlertsAndCalendar = useCallback(async () => {
    setAlertsLoading(true);
    setAlertsError(null);
    try {
      const [alRes, feRes] = await Promise.all([
        fetchFestivalAlertsApi({
          branch_id: branchId,
          horizon_days: horizonDays,
          category: alertCategory,
          readiness: readinessFilter,
        }),
        fetchFestivalsApi({ branch_id: branchId }),
      ]);
      setAlertsRes(alRes);
      setFestivalsRes(feRes);
    } catch (err) {
      setAlertsError(
        err instanceof ApiError ? err.message : 'Unable to load festival demand alerts.'
      );
    } finally {
      setAlertsLoading(false);
    }
  }, [branchId, horizonDays, alertCategory, readinessFilter]);

  useEffect(() => {
    if (mode === 'forecasting') {
      loadForecasts();
      loadEvaluation();
    } else {
      loadAlertsAndCalendar();
    }
  }, [mode, loadForecasts, loadEvaluation, loadAlertsAndCalendar]);

  // Also load festival list for category filter options in forecasting mode
  useEffect(() => {
    fetchFestivalsApi({ branch_id: branchId })
      .then((res) => setFestivalsRes(res))
      .catch(() => {
        // optional metadata
      });
  }, [branchId]);

  const openDraftPoReview = async (params: {
    branchId: string;
    supplierId: number | null;
    productId: number;
    sku: string;
    productName: string;
    qty: number;
    unitCost: number | null;
    source: string;
    notes: string;
    expectedDate?: string;
  }) => {
    setPoSuccessMsg(null);
    try {
      const [supRes, prodRes] = await Promise.all([
        suppliers.length > 0
          ? Promise.resolve({ items: suppliers })
          : fetchSuppliersApi({ status: 'active', page_size: 100 }),
        catalogProducts.length > 0
          ? Promise.resolve({ items: catalogProducts })
          : fetchProductsApi({ status: 'active', page_size: 100 }),
      ]);
      setSuppliers(supRes.items);
      setCatalogProducts(prodRes.items);
      const matchedProd = prodRes.items.find((p) => p.id === params.productId);
      setPoModalContext({
        branchId: params.branchId,
        supplierId: params.supplierId,
        item: {
          product_id: params.productId,
          sku: params.sku,
          product_name: params.productName,
          ordered_quantity: Math.max(1, params.qty),
          unit_cost: canViewCost ? (params.unitCost ?? matchedProd?.cost_price ?? 100) : null,
          tax_percentage: matchedProd?.tax_percentage ?? 12,
          discount_amount: 0,
        },
        source: params.source,
        notes: params.notes,
        expectedDate: params.expectedDate,
      });
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : 'Unable to prepare Draft PO modal.';
      if (mode === 'forecasting') setForecastError(msg);
      else setAlertsError(msg);
    }
  };

  const categories = festivalsRes?.available_categories ?? [];

  const filteredAlerts = useMemo(() => {
    const raw = alertsRes?.items ?? [];
    if (!effectiveSearch) return raw;
    const q = effectiveSearch.toLowerCase();
    return raw.filter(
      (a) =>
        a.festival_name.toLowerCase().includes(q) ||
        a.product_name.toLowerCase().includes(q) ||
        a.sku.toLowerCase().includes(q) ||
        a.category.toLowerCase().includes(q) ||
        a.branch_name.toLowerCase().includes(q)
    );
  }, [alertsRes, effectiveSearch]);

  const forecast7dSum = useMemo(
    () =>
      (forecastRes?.items ?? []).reduce((s, r) => s + r.expected_7d_demand, 0),
    [forecastRes]
  );
  const forecast30dSum = useMemo(
    () =>
      (forecastRes?.items ?? []).reduce((s, r) => s + r.expected_30d_demand, 0),
    [forecastRes]
  );

  return (
    <div className="space-y-4">
      {poSuccessMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{poSuccessMsg}</span>
        </div>
      )}

      {mode === 'forecasting' ? (
        <>
          <PosFreshnessBanner
            title="Replenishment"
            isStaleData={forecastRes?.is_stale_data ?? evalRes?.is_stale_data}
            anyBranchStale={forecastRes?.any_branch_stale ?? evalRes?.any_branch_stale}
            anyBranchMissingHistory={
              forecastRes?.any_branch_missing_history ?? evalRes?.any_branch_missing_history
            }
            dataLagDays={forecastRes?.data_lag_days ?? evalRes?.data_lag_days ?? null}
            staleDataWarning={forecastRes?.stale_data_warning ?? evalRes?.stale_data_warning ?? null}
            branchFreshness={forecastRes?.branch_freshness ?? evalRes?.branch_freshness ?? []}
            staleBranchCount={forecastRes?.stale_branch_count ?? evalRes?.stale_branch_count ?? 0}
            missingHistoryBranchCount={
              forecastRes?.missing_history_branch_count ??
              evalRes?.missing_history_branch_count ??
              0
            }
            activeBranchCount={
              forecastRes?.active_branch_count ?? evalRes?.active_branch_count ?? 0
            }
          />

          {/* Forecasting KPI Summary Strip */}
          <div className="rounded-lg border border-slate-200 bg-white">
            <div
              className={`grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-2 sm:divide-y-0 lg:divide-x ${
                canViewCost ? 'lg:grid-cols-4' : 'lg:grid-cols-3'
              }`}
            >
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Page Expected Demand (7d / 30d)
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  {formatNumber(Math.round(forecast7dSum))} / {formatNumber(Math.round(forecast30dSum))} units
                </p>
                <p className="text-xs text-slate-500">
                  Feature-weighted branch-SKU demand ({scopeLabel})
                </p>
              </div>
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Forecast Data Basis
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  {forecastRes?.historical_count ?? 0} Historical
                </p>
                <p className="text-xs text-slate-500">
                  {forecastRes?.insufficient_history_count ?? 0} insufficient history (policy fallback)
                </p>
              </div>
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Replenishment Required
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  {forecastRes?.replenishment_paused
                    ? 'Paused (Stale POS)'
                    : `${forecastRes?.reorder_needed_count ?? 0} SKU-Branch rows`}
                </p>
                <p className="text-xs text-slate-500">
                  {forecastRes?.replenishment_paused
                    ? (forecastRes.active_branch_count ?? 0) > 1 &&
                      (forecastRes.stale_branch_count ?? 0) > 0
                      ? `${forecastRes.stale_branch_count}/${forecastRes.active_branch_count} branches stale (max ${forecastRes.data_lag_days ?? '?'}d)`
                      : `Latest valid POS sale: ${forecastRes.latest_pos_sale_date ?? 'None'}`
                    : 'Net of stock & approved incoming POs'}
                </p>
              </div>
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Chronological Backtest
                </span>
                <p className="mt-1 text-sm font-semibold text-slate-900">
                  {evalRes
                    ? (() => {
                        const selWape =
                          evalRes.active_model_selected === 'candidate'
                            ? evalRes.candidate_model.wape_pct
                            : evalRes.baseline_model.wape_pct;
                        const label =
                          evalRes.active_model_selected === 'candidate'
                            ? evalRes.candidate_model.name
                            : 'Baseline';
                        return `${selWape !== null ? `${selWape}%` : 'N/A'} WAPE (${label})`;
                      })()
                    : 'Evaluating...'}
                </p>
                <p className="text-xs text-slate-500">
                  {evalRes
                    ? evalRes.is_stale_data
                      ? `Promotion paused (POS data ${evalRes.data_lag_days ?? '?'}d stale)`
                      : evalRes.beats_baseline
                        ? `Beats baseline (${evalRes.baseline_model.wape_pct !== null ? `${evalRes.baseline_model.wape_pct}%` : 'N/A'} WAPE)`
                        : 'Simple baseline retained'
                    : 'Time-based split'}
                </p>
              </div>
            </div>
          </div>

          {/* Sub-navigation tabs */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200">
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setForecastTab('forecasts')}
                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                  forecastTab === 'forecasts'
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800'
                }`}
              >
                <TrendingUp className="h-3.5 w-3.5" />
                Product &amp; Branch Demand Forecasts
              </button>
              <button
                type="button"
                onClick={() => setForecastTab('accuracy')}
                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                  forecastTab === 'accuracy'
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800'
                }`}
              >
                <BarChart2 className="h-3.5 w-3.5" />
                Model Accuracy &amp; Validation (MAE / WAPE)
              </button>
            </div>
          </div>

          {forecastTab === 'forecasts' ? (
            <div className="space-y-4">
              {forecastError && (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
                >
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>{forecastError}</span>
                </div>
              )}

              <section className="rounded-lg border border-slate-200 bg-white">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">
                      Branch-Wise Demand Forecast &amp; Reorder Plan
                    </h2>
                    <p className="text-xs text-slate-500">
                      Expected daily, 7-day, and 30-day unit demand from live POS sales, weekend lift, trend, and approaching festivals
                      {forecastRes?.items?.[0]?.forecast_period_start &&
                        ` · 7d Window: ${forecastRes.items[0].forecast_period_start} → ${forecastRes.items[0].forecast_period_end}`}
                      {forecastRes?.items?.[0]?.forecast_generated_at &&
                        ` · Generated: ${new Date(forecastRes.items[0].forecast_generated_at).toLocaleString()}`}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative">
                      <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
                      <input
                        type="text"
                        value={localSearch}
                        onChange={(e) => setLocalSearch(e.target.value)}
                        placeholder="Filter SKU, product, branch..."
                        className="h-8 w-44 rounded-md border border-slate-200 pl-8 pr-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:outline-none"
                      />
                    </div>
                    <select
                      aria-label="Filter forecast category"
                      value={forecastCategory}
                      onChange={(e) => setForecastCategory(e.target.value)}
                      className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700"
                    >
                      <option value="All">All Categories</option>
                      {categories.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Filter forecast data basis"
                      value={forecastBasis}
                      onChange={(e) => setForecastBasis(e.target.value)}
                      className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700"
                    >
                      <option value="all">All Data Bases</option>
                      <option value="historical_data">Historical-data</option>
                      <option value="hybrid_historical_rule">Historical + Rule Uplift</option>
                      <option value="rule_based_estimate">Rule-based Estimate</option>
                      <option value="insufficient_history">Insufficient History</option>
                    </select>
                    <label className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-slate-200 px-2.5 text-xs text-slate-700">
                      <input
                        type="checkbox"
                        checked={onlyReorder}
                        onChange={(e) => setOnlyReorder(e.target.checked)}
                        className="h-3.5 w-3.5 rounded border-slate-300 text-blue-600"
                      />
                      Reorder needed only
                    </label>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[920px] border-collapse text-left">
                    <thead>
                      <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        <th className="px-4 py-2.5">Product &amp; Branch</th>
                        <th className="px-3 py-2.5 text-right">Daily &amp; Signals</th>
                        <th className="px-3 py-2.5 text-right">7d Forecast (Range)</th>
                        <th className="px-3 py-2.5 text-right">30d Forecast (Range)</th>
                        <th className="px-3 py-2.5">Basis &amp; Confidence</th>
                        <th className="px-3 py-2.5 text-right">Stock / Approved PO</th>
                        <th className="px-3 py-2.5 text-right">Recommended Order</th>
                        <th className="px-4 py-2.5 text-right">Review &amp; Draft PO</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-xs">
                      {forecastLoading ? (
                        <tr>
                          <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                            <span className="inline-flex items-center gap-2">
                              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                              Computing multi-feature demand forecasts from PostgreSQL POS history...
                            </span>
                          </td>
                        </tr>
                      ) : !forecastRes || forecastRes.items.length === 0 ? (
                        <tr>
                          <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                            No product forecasts match the current filters.
                          </td>
                        </tr>
                      ) : (
                        forecastRes.items.map((row) => (
                          <tr
                            key={`${row.branch_id}-${row.product_id}`}
                            className="hover:bg-slate-50/70"
                          >
                            <td className="px-4 py-2.5 max-w-[230px]">
                              <div className="truncate font-medium text-slate-900">
                                {row.product_name}
                              </div>
                              <div className="mt-0.5 text-[11px] text-slate-500">
                                <span className="font-mono">{row.sku}</span> · {row.branch_code} ·{' '}
                                {row.category}
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="font-semibold text-slate-900">
                                {row.expected_daily_demand}/day
                              </div>
                              <div className="text-[10px] text-slate-500">
                                {row.is_insufficient_history
                                  ? `${row.sale_days_count} sale days (${row.total_history_units}u)`
                                  : `Trend: ${row.trend_direction} · Wkend ${row.weekend_uplift_pct >= 0 ? '+' : ''}${row.weekend_uplift_pct}%`}
                              </div>
                              {row.upcoming_festival_name && (
                                <div className="text-[10px] font-medium text-blue-700">
                                  {row.upcoming_festival_name} (+{row.festival_uplift_pct}%{' '}
                                  {row.festival_uplift_source === 'historical_evidence'
                                    ? 'hist'
                                    : 'est. rule'}
                                  )
                                </div>
                              )}
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="font-semibold text-slate-900">
                                {row.expected_7d_demand} {row.unit_of_measurement}
                              </div>
                              <div className="text-[10px] text-slate-400">
                                Range: {row.confidence_low_7d}–{row.confidence_high_7d}
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="font-semibold text-slate-900">
                                {row.expected_30d_demand} {row.unit_of_measurement}
                              </div>
                              <div className="text-[10px] text-slate-400">
                                Range: {row.confidence_low_30d}–{row.confidence_high_30d}
                              </div>
                            </td>

                            <td className="px-3 py-2.5">
                              <DataBasisBadge
                                basis={row.data_basis}
                                label={row.data_basis_label}
                              />
                              <div className="mt-1 text-[10px] text-slate-500">
                                Conf: <span className="font-medium">{row.confidence_level}</span>
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="font-medium text-slate-900">
                                {row.current_stock} on hand
                              </div>
                              <div className="text-[10px] text-slate-500">
                                +{row.incoming_po_qty} PO · +{row.in_transit_transfer_qty ?? 0} transit · Safety {row.safety_stock}
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              {row.recommended_order_qty > 0 ? (
                                <>
                                  <div className="font-semibold text-blue-700">
                                    +{formatNumber(row.recommended_order_qty)}
                                  </div>
                                  {canViewCost && row.estimated_purchase_cost !== null && (
                                    <div className="text-[10px] text-slate-500">
                                      {formatCurrencyExact(row.estimated_purchase_cost)}
                                    </div>
                                  )}
                                </>
                              ) : (
                                <span className="inline-block rounded bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                                  Covered
                                </span>
                              )}
                            </td>

                            <td className="px-4 py-2.5 text-right">
                              <div className="flex flex-col items-end gap-1">
                                <button
                                  type="button"
                                  onClick={() => handleOpenExplain(row.branch_id, row.product_id)}
                                  className="inline-flex items-center gap-1 rounded border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700 hover:bg-indigo-100"
                                >
                                  <Sparkles className="h-3 w-3" />
                                  7d &amp; {row.explanation_type === 'shap_ml' ? 'SHAP' : 'Explain'}
                                </button>
                                {row.existing_draft_po_number && (
                                  <div className="text-[10px] font-medium text-amber-700">
                                    Open: {row.existing_draft_po_number}
                                  </div>
                                )}
                                {canCreatePo && row.recommended_order_qty > 0 && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      openDraftPoReview({
                                        branchId: row.branch_id,
                                        supplierId: row.preferred_supplier_id,
                                        productId: row.product_id,
                                        sku: row.sku,
                                        productName: row.product_name,
                                        qty: row.recommended_order_qty,
                                        unitCost: row.unit_cost,
                                        source: 'Demand Forecast',
                                        notes: row.recommendation_reason,
                                      })
                                    }
                                    className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                                  >
                                    <PackagePlus className="h-3 w-3" />
                                    Draft PO
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                {forecastRes && forecastRes.total_pages > 1 && (
                  <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs text-slate-600">
                    <span>
                      Page {forecastRes.page} of {forecastRes.total_pages} ({forecastRes.total} series)
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={forecastRes.page <= 1}
                        onClick={() => setForecastPage((p) => Math.max(1, p - 1))}
                        className="inline-flex h-7 items-center gap-1 rounded border border-slate-200 px-2 hover:bg-slate-50 disabled:opacity-40"
                      >
                        <ChevronLeft className="h-3.5 w-3.5" />
                        Prev
                      </button>
                      <button
                        type="button"
                        disabled={forecastRes.page >= forecastRes.total_pages}
                        onClick={() =>
                          setForecastPage((p) =>
                            Math.min(forecastRes.total_pages, p + 1)
                          )
                        }
                        className="inline-flex h-7 items-center gap-1 rounded border border-slate-200 px-2 hover:bg-slate-50 disabled:opacity-40"
                      >
                        Next
                        <ChevronRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                )}
              </section>

              <SalesTrendChart
                data={trendData}
                scopeLabel={scopeLabel}
                canViewProfit={canViewProfit}
              />
            </div>
          ) : (
            <ForecastAccuracyPanel
              evaluation={evalRes}
              loading={evalLoading}
              errorMsg={evalError}
              holdoutDays={holdoutDays}
              onChangeHoldoutDays={setHoldoutDays}
              canRetrain={currentUser.permissions.includes('forecasts:retrain')}
              onRetrained={() => {
                loadForecasts();
                loadEvaluation();
              }}
            />
          )}
        </>
      ) : (
        <>
          <PosFreshnessBanner
            title="Festival Reorder Suggestions"
            isStaleData={alertsRes?.is_stale_data}
            anyBranchStale={alertsRes?.any_branch_stale}
            anyBranchMissingHistory={alertsRes?.any_branch_missing_history}
            dataLagDays={alertsRes?.data_lag_days ?? null}
            staleDataWarning={alertsRes?.stale_data_warning ?? null}
            branchFreshness={alertsRes?.branch_freshness ?? []}
            staleBranchCount={alertsRes?.stale_branch_count ?? 0}
            missingHistoryBranchCount={alertsRes?.missing_history_branch_count ?? 0}
            activeBranchCount={alertsRes?.active_branch_count ?? 0}
          />

          {/* Festival Alerts Summary Strip */}
          <div className="rounded-lg border border-slate-200 bg-white">
            <div
              className={`grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-2 sm:divide-y-0 lg:divide-x ${
                canViewCost ? 'lg:grid-cols-4' : 'lg:grid-cols-3'
              }`}
            >
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Upcoming Festivals ({horizonDays}d)
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  {alertsRes?.summaries.length ?? 0} events
                </p>
                <p className="text-xs text-slate-500">
                  Regional &amp; Pan-India calendar matches ({scopeLabel})
                </p>
              </div>
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Alerts Requiring Action
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  {alertsRes?.action_required_count ?? 0} / {alertsRes?.total_alerts ?? 0}
                </p>
                <p className="text-xs text-amber-700">
                  Where stock + approved POs &lt; demand + safety
                </p>
              </div>
              <div className="px-4 py-3.5">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Suggested Replenishment
                </span>
                <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                  +{formatNumber(alertsRes?.total_suggested_units ?? 0)} units
                </p>
                <p className="text-xs text-slate-500">
                  Review &amp; draft POs before supplier cutoff
                </p>
              </div>
              {canViewCost && (
                <div className="px-4 py-3.5">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Est. Buffer Purchase Cost
                  </span>
                  <p className="mt-1 text-xl font-semibold text-slate-900 tabular-nums">
                    {alertsRes?.total_estimated_cost != null
                      ? formatCurrencyExact(alertsRes.total_estimated_cost)
                      : '—'}
                  </p>
                  <p className="text-xs text-slate-500">
                    Based on preferred supplier / cost price
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Sub-tabs */}
          <div className="flex flex-wrap items-center gap-1 border-b border-slate-200">
            <button
              type="button"
              onClick={() => setAlertTab('alerts')}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                alertTab === 'alerts'
                  ? 'border-blue-600 text-blue-700'
                  : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <CalendarClock className="h-3.5 w-3.5" />
              Festival Demand Alerts
            </button>
            <button
              type="button"
              onClick={() => setAlertTab('calendar')}
              className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-medium transition-colors ${
                alertTab === 'calendar'
                  ? 'border-blue-600 text-blue-700'
                  : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <CalendarDays className="h-3.5 w-3.5" />
              Festival Calendar &amp; Category Mappings
            </button>
          </div>

          {alertTab === 'alerts' ? (
            <div className="space-y-4">
              {alertsError && (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
                >
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>{alertsError}</span>
                </div>
              )}

              {/* Narrative Executive Alert Cards for Upcoming Events */}
              {alertsRes && alertsRes.summaries.length > 0 && (
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  {alertsRes.summaries.map((sum) => (
                    <div
                      key={sum.summary_id}
                      className={`rounded-lg border p-3.5 text-xs ${
                        sum.readiness_status === 'Action Required'
                          ? 'border-amber-200 bg-amber-50/60'
                          : 'border-slate-200 bg-white'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <AlertTriangle
                            className={`h-4 w-4 shrink-0 ${
                              sum.readiness_status === 'Action Required'
                                ? 'text-amber-600'
                                : 'text-slate-500'
                            }`}
                          />
                          <span className="font-semibold text-slate-900">
                            {sum.festival_name} · {sum.festival_date} ({sum.days_remaining} days left)
                          </span>
                        </div>
                        <span
                          className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                            sum.in_lead_window
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-slate-100 text-slate-600'
                          }`}
                        >
                          {sum.in_lead_window
                            ? `In ${sum.alert_lead_days}d Alert Window`
                            : `Early Horizon`}
                        </span>
                      </div>
                      <p className="mt-1.5 text-slate-700 leading-relaxed">
                        {sum.festival_name} is approaching in {sum.days_remaining} days. Demand for{' '}
                        <span className="font-medium">
                          {sum.affected_categories.slice(0, 3).join(', ')}
                          {sum.affected_categories.length > 3 ? ', and more' : ''}
                        </span>{' '}
                        across {sum.impacted_branch_ids.length} branch(es) is estimated at{' '}
                        <span className="font-semibold">
                          {formatNumber(Math.round(sum.expected_demand_units))} units
                        </span>{' '}
                        (avg +{sum.avg_uplift_pct}%{' '}
                        {sum.has_historical_evidence && !sum.has_estimated_rule_uplift
                          ? 'historical evidence'
                          : 'estimated uplift'}
                        ). On hand ({formatNumber(sum.current_stock_units)}) + approved POs (
                        {formatNumber(sum.incoming_po_units)}) leave{' '}
                        <span className="font-semibold text-blue-700">
                          +{formatNumber(sum.suggested_order_qty)} suggested units
                        </span>
                        .
                      </p>
                    </div>
                  ))}
                </div>
              )}

              {/* Granular Festival Stock Alerts Table */}
              <section className="rounded-lg border border-slate-200 bg-white">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">
                      Branch-Wise Festival Replenishment Alerts
                    </h2>
                    <p className="text-xs text-slate-500">
                      Combines POS sales velocity, festival uplift (evidence vs rule), on-hand stock, safety buffer, and approved incoming POs
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative">
                      <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
                      <input
                        type="text"
                        value={localSearch}
                        onChange={(e) => setLocalSearch(e.target.value)}
                        placeholder="Search product, festival, branch..."
                        className="h-8 w-44 rounded-md border border-slate-200 pl-8 pr-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:outline-none"
                      />
                    </div>
                    <select
                      aria-label="Festival lookahead horizon"
                      value={horizonDays}
                      onChange={(e) => setHorizonDays(Number(e.target.value))}
                      className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700"
                    >
                      <option value={30}>Next 30 Days</option>
                      <option value={60}>Next 60 Days</option>
                      <option value={90}>Next 90 Days</option>
                    </select>
                    <select
                      aria-label="Filter readiness status"
                      value={readinessFilter}
                      onChange={(e) => setReadinessFilter(e.target.value)}
                      className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700"
                    >
                      <option value="All">All Statuses</option>
                      <option value="Action Required">Action Required</option>
                      <option value="Buffer Partial">Buffer Partial</option>
                      <option value="Stocked">Stocked</option>
                    </select>
                    <select
                      aria-label="Filter alert category"
                      value={alertCategory}
                      onChange={(e) => setAlertCategory(e.target.value)}
                      className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-700"
                    >
                      <option value="All">All Categories</option>
                      {categories.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full min-w-[940px] border-collapse text-left">
                    <thead>
                      <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        <th className="px-4 py-2.5">Festival &amp; Countdown</th>
                        <th className="px-3 py-2.5">Branch &amp; Product</th>
                        <th className="px-3 py-2.5 text-right">Expected Demand</th>
                        <th className="px-3 py-2.5 text-right">Stock / Incoming / Gap</th>
                        <th className="px-3 py-2.5 text-right">
                          {canViewCost ? 'Suggested Order & Cost' : 'Suggested Order'}
                        </th>
                        <th className="px-3 py-2.5">Basis, Confidence &amp; Reason</th>
                        <th className="px-4 py-2.5 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 text-xs align-top">
                      {alertsLoading ? (
                        <tr>
                          <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                            <span className="inline-flex items-center gap-2">
                              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                              Evaluating upcoming Indian festival inventory coverage...
                            </span>
                          </td>
                        </tr>
                      ) : filteredAlerts.length === 0 ? (
                        <tr>
                          <td colSpan={7} className="px-4 py-8 text-center text-slate-500">
                            No festival alerts match your selected horizon and filters.
                          </td>
                        </tr>
                      ) : (
                        filteredAlerts.map((alert: FestivalDemandAlertApi) => (
                          <tr key={alert.alert_id} className="hover:bg-slate-50/70">
                            <td className="px-4 py-2.5 tabular-nums">
                              <div className="font-semibold text-slate-900">
                                {alert.festival_name}
                              </div>
                              <div className="text-[11px] text-slate-600">
                                {alert.festival_date} · {alert.days_remaining}d left
                              </div>
                              <span
                                className={`mt-0.5 inline-block rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                  alert.readiness_status === 'Action Required'
                                    ? 'bg-rose-50 text-rose-700'
                                    : alert.readiness_status === 'Buffer Partial'
                                      ? 'bg-amber-50 text-amber-800'
                                      : 'bg-emerald-50 text-emerald-700'
                                }`}
                              >
                                {alert.readiness_status}
                              </span>
                            </td>

                            <td className="px-3 py-2.5 max-w-[230px]">
                              <div className="truncate font-medium text-slate-900">
                                {alert.product_name}
                              </div>
                              <div className="text-[11px] text-slate-500">
                                <span className="font-mono">{alert.sku}</span> · {alert.category}
                              </div>
                              <div className="text-[11px] font-medium text-slate-700">
                                {alert.branch_code} · {alert.branch_name}
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="font-semibold text-slate-900">
                                {alert.expected_demand} {alert.unit_of_measurement}
                              </div>
                              <div className="text-[10px] text-slate-500">
                                Over {alert.planning_days}d · Base {alert.baseline_daily_demand}/d
                              </div>
                              <span
                                className={`mt-0.5 inline-block rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                  alert.uplift_source === 'historical_evidence'
                                    ? 'bg-emerald-50 text-emerald-700'
                                    : 'bg-amber-50 text-amber-800'
                                }`}
                              >
                                +{alert.uplift_pct}%{' '}
                                {alert.uplift_source === 'historical_evidence'
                                  ? 'Historical Evidence'
                                  : 'Estimated Rule'}
                              </span>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              <div className="text-slate-900">
                                Stock: <span className="font-semibold">{alert.current_stock}</span> ·
                                PO: <span className="font-semibold">{alert.incoming_po_qty}</span>
                              </div>
                              <div className="text-[10px] text-slate-500">
                                Safety: {alert.safety_stock} · Lead: {alert.lead_time_days}d
                              </div>
                              <div
                                className={`text-[11px] font-semibold ${
                                  alert.estimated_stock_gap > 0
                                    ? 'text-rose-600'
                                    : 'text-emerald-700'
                                }`}
                              >
                                Gap: {alert.estimated_stock_gap} units
                              </div>
                            </td>

                            <td className="px-3 py-2.5 text-right tabular-nums">
                              {alert.suggested_order_qty > 0 ? (
                                <>
                                  <div className="font-semibold text-blue-700">
                                    +{formatNumber(alert.suggested_order_qty)}{' '}
                                    {alert.unit_of_measurement}
                                  </div>
                                  {canViewCost && alert.estimated_purchase_cost !== null && (
                                    <div className="text-[11px] text-slate-700">
                                      {formatCurrencyExact(alert.estimated_purchase_cost)}
                                    </div>
                                  )}
                                  <div className="text-[10px] text-slate-400">
                                    {alert.preferred_supplier_name ?? 'Select supplier'}
                                  </div>
                                </>
                              ) : (
                                <span className="text-[11px] text-emerald-700 font-medium">
                                  No order needed
                                </span>
                              )}
                            </td>

                            <td className="px-3 py-2.5 min-w-[230px] max-w-[300px]">
                              <div className="flex flex-wrap items-center gap-1">
                                <DataBasisBadge
                                  basis={alert.data_basis}
                                  label={alert.data_basis_label}
                                />
                                <span className="text-[10px] text-slate-500">
                                  Conf: {alert.forecast_confidence}
                                </span>
                              </div>
                              <p className="mt-1 text-[11px] text-slate-600 leading-snug">
                                {alert.reason}
                              </p>
                            </td>

                            <td className="px-4 py-2.5 text-right">
                              {alert.existing_draft_po_number && (
                                <div className="mb-1 text-[10px] font-medium text-amber-700">
                                  Open: {alert.existing_draft_po_number}
                                </div>
                              )}
                              {canCreatePo && alert.suggested_order_qty > 0 ? (
                                <button
                                  type="button"
                                  onClick={() =>
                                    openDraftPoReview({
                                      branchId: alert.branch_id,
                                      supplierId: alert.preferred_supplier_id,
                                      productId: alert.product_id,
                                      sku: alert.sku,
                                      productName: alert.product_name,
                                      qty: alert.suggested_order_qty,
                                      unitCost: alert.unit_cost,
                                      source: 'Festival Buffer',
                                      notes: `${alert.festival_name} (${alert.festival_date}) replenishment — ${alert.uplift_label}`,
                                      expectedDate: alert.festival_date,
                                    })
                                  }
                                  className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                                >
                                  <PackagePlus className="h-3 w-3" />
                                  Review &amp; Draft PO
                                </button>
                              ) : (
                                <span className="text-[11px] text-slate-400">—</span>
                              )}
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          ) : (
            <FestivalCalendarPanel
              festivals={festivalsRes?.items ?? []}
              learnedUplifts={festivalsRes?.learned_uplifts ?? []}
              availableCategories={festivalsRes?.available_categories ?? []}
              canManage={canManageFestivals}
              onRefresh={loadAlertsAndCalendar}
            />
          )}
        </>
      )}

      {/* Product 7d Chart, Restocking Math & SHAP / Rule Explanation Modal */}
      {explainOpen && (
        <ForecastExplainModal
          detail={explainDetail}
          loading={explainLoading}
          errorMsg={explainError}
          onClose={() => setExplainOpen(false)}
        />
      )}

      {/* Explicit Review & Draft Purchase Order Modal */}
      {poModalContext && (
        <PurchaseOrderModal
          mode="create"
          suppliers={suppliers}
          branches={branches}
          catalogProducts={catalogProducts}
          defaultBranchId={poModalContext.branchId}
          userBranchId={currentUser.branch_id}
          canViewCost={canViewCost}
          initialItem={poModalContext.item}
          initialSupplierId={poModalContext.supplierId}
          initialSource={poModalContext.source}
          initialNotes={poModalContext.notes}
          initialExpectedDate={poModalContext.expectedDate}
          onClose={() => setPoModalContext(null)}
          onSaved={(po, message) => {
            setPoModalContext(null);
            setPoSuccessMsg(message);
            if (onPoCreated) onPoCreated(po);
            if (mode === 'forecasting') loadForecasts();
            else loadAlertsAndCalendar();
          }}
        />
      )}
    </div>
  );
}
