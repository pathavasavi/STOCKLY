import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Calendar, Info, Loader2 } from 'lucide-react';
import type {
  AnalyticsBill,
  AnalyticsDatePreset,
  CategorySalesItem,
  CompareMode,
  ProductSalesItem,
  SalesSummaryResponse,
  TrendInterval,
} from '../../types/analytics';
import type { ProductRecord } from '../../types/inventory';
import type { DateRangeKey, ProductPerformance, SalesTrendPoint } from '../../types/retail';
import {
  ApiError,
  cancelPosBillApi,
  fetchAnalyticsBillsApi,
  fetchAnalyticsCategoriesApi,
  fetchAnalyticsProductsApi,
  fetchAnalyticsSummaryApi,
  fetchAnalyticsTrendApi,
  fetchProductsApi,
} from '../../services/api';
import {
  formatCurrencyExact,
  formatNumber,
  formatPercent,
} from '../../utils/formatters';
import { RecentBillsTable } from '../dashboard/RecentBillsTable';
import { SalesTrendChart } from '../dashboard/SalesTrendChart';
import { TopProductsTable } from '../dashboard/TopProductsTable';

interface SalesAnalyticsViewProps {
  branchId: string;
  dateRange: DateRangeKey;
  scopeLabel: string;
  globalSearch: string;
  canViewProfit?: boolean;
}

export function SalesAnalyticsView({
  branchId,
  dateRange,
  scopeLabel,
  globalSearch,
  canViewProfit = true,
}: SalesAnalyticsViewProps) {
  const [preset, setPreset] = useState<AnalyticsDatePreset>(dateRange);
  const [compareMode, setCompareMode] = useState<CompareMode>('previous_period');
  const [interval, setInterval] = useState<TrendInterval>('day');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('All');
  const [selectedProductId, setSelectedProductId] = useState<string>('');

  const [catalogOptions, setCatalogOptions] = useState<ProductRecord[]>([]);
  const [categoriesList, setCategoriesList] = useState<string[]>([]);

  const [summary, setSummary] = useState<SalesSummaryResponse | null>(null);
  const [trendData, setTrendData] = useState<SalesTrendPoint[]>([]);
  const [categories, setCategories] = useState<CategorySalesItem[]>([]);
  const [productSales, setProductSales] = useState<ProductSalesItem[]>([]);
  const [bills, setBills] = useState<AnalyticsBill[]>([]);
  const [billsTotal, setBillsTotal] = useState(0);
  const [billsPage, setBillsPage] = useState(1);
  const [billsTotalPages, setBillsTotalPages] = useState(1);

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    setPreset(dateRange);
    setCompareMode('previous_period');
    setInterval(dateRange === 'ytd' ? 'month' : dateRange === '90d' ? 'week' : 'day');
  }, [dateRange]);

  useEffect(() => {
    fetchProductsApi({ page: 1, page_size: 100 })
      .then((res) => {
        setCatalogOptions(res.items);
        setCategoriesList(res.categories);
      })
      .catch(() => {});
  }, []);

  const loadAnalytics = useCallback(async () => {
    if (preset === 'custom' && (!startDate || !endDate)) {
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    const filters = {
      branch_id: branchId,
      date_range: preset,
      start_date: preset === 'custom' ? startDate : undefined,
      end_date: preset === 'custom' ? endDate : undefined,
      compare_mode: compareMode,
      interval,
      category: selectedCategory !== 'All' ? selectedCategory : undefined,
      product_id: selectedProductId ? Number(selectedProductId) : undefined,
    };

    try {
      const [sumRes, trendRes, catRes, prodRes, billsRes] = await Promise.all([
        fetchAnalyticsSummaryApi(filters),
        fetchAnalyticsTrendApi(filters),
        fetchAnalyticsCategoriesApi(filters),
        fetchAnalyticsProductsApi({ ...filters, page: 1, page_size: 20 }),
        fetchAnalyticsBillsApi({
          ...filters,
          search: globalSearch || undefined,
          page: billsPage,
          page_size: 8,
        }),
      ]);

      setSummary(sumRes);
      setTrendData(
        trendRes.items.map((pt) => ({
          label: pt.label,
          sales: pt.net_sales,
          target: pt.target,
          previousSales: 0,
          grossProfit: pt.gross_profit ?? 0,
          orders: pt.orders,
        }))
      );
      setCategories(catRes.items);
      setProductSales(prodRes.items);
      setBills(billsRes.items);
      setBillsTotal(billsRes.total);
      setBillsTotalPages(billsRes.total_pages);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to load sales analytics.'
      );
    } finally {
      setLoading(false);
    }
  }, [
    branchId,
    preset,
    startDate,
    endDate,
    compareMode,
    interval,
    selectedCategory,
    selectedProductId,
    globalSearch,
    billsPage,
  ]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  const handleCancelBill = async (billId: number) => {
    setErrorMsg(null);
    try {
      await cancelPosBillApi(billId);
      loadAnalytics();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to void bill.');
    }
  };

  const mappedProducts: ProductPerformance[] = productSales.map((p) => {
    const avail = p.available_stock ?? 0;
    const reorder = p.reorder_level ?? 0;
    return {
      id: p.sku,
      sku: p.sku,
      name: p.product_name,
      category: (p.category as ProductPerformance['category']) || 'Apparel',
      unitPrice: p.avg_selling_price,
      unitsSold: p.units_sold,
      availableStock: avail,
      reorderPoint: reorder,
      revenue: p.net_sales,
      marginPct: p.gross_margin_pct ?? 0,
      stockStatus:
        avail === 0
          ? 'Out of Stock'
          : avail <= reorder
            ? 'Low Stock'
            : 'In Stock',
      primaryBranchId: branchId,
      trendPct: 0,
    };
  });

  const isEstimated =
    summary?.profit_basis === 'estimated' || summary?.profit_basis === 'partial';

  return (
    <div className="space-y-4">
      {/* Compact Filters & Comparison Bar */}
      <section className="rounded-lg border border-slate-200 bg-white p-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600">
              <Calendar className="h-3.5 w-3.5 text-slate-400" />
              <span>Period:</span>
            </div>
            <select
              aria-label="Comparison Period"
              value={preset}
              onChange={(e) => {
                const next = e.target.value as AnalyticsDatePreset;
                setPreset(next);
                setBillsPage(1);
                if (next === 'this_week') setCompareMode('previous_week');
                else if (next === 'this_month') setCompareMode('previous_month');
                else setCompareMode('previous_period');
              }}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="7d">Last 7 Days vs Prev 7d</option>
              <option value="30d">Last 30 Days vs Prev 30d</option>
              <option value="90d">Last 90 Days vs Prev 90d</option>
              <option value="ytd">Year to Date vs Prev</option>
              <option value="this_week">This Week vs Previous Week</option>
              <option value="this_month">This Month vs Previous Month</option>
              <option value="custom">Custom Date Range</option>
            </select>

            {preset === 'custom' && (
              <div className="flex items-center gap-1.5">
                <input
                  type="date"
                  aria-label="Start date"
                  value={startDate}
                  onChange={(e) => {
                    setStartDate(e.target.value);
                    setBillsPage(1);
                  }}
                  className="h-8 rounded-md border border-slate-200 px-2 text-xs text-slate-700 focus:border-blue-600 focus:outline-none"
                />
                <span className="text-xs text-slate-400">to</span>
                <input
                  type="date"
                  aria-label="End date"
                  value={endDate}
                  onChange={(e) => {
                    setEndDate(e.target.value);
                    setBillsPage(1);
                  }}
                  className="h-8 rounded-md border border-slate-200 px-2 text-xs text-slate-700 focus:border-blue-600 focus:outline-none"
                />
              </div>
            )}

            <select
              aria-label="Trend Grouping Interval"
              value={interval}
              onChange={(e) => setInterval(e.target.value as TrendInterval)}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="day">Daily</option>
              <option value="week">Weekly</option>
              <option value="month">Monthly</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter analytics by category"
              value={selectedCategory}
              onChange={(e) => {
                setSelectedCategory(e.target.value);
                setBillsPage(1);
              }}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="All">All Categories</option>
              {categoriesList.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter analytics by product"
              value={selectedProductId}
              onChange={(e) => {
                setSelectedProductId(e.target.value);
                setBillsPage(1);
              }}
              className="h-8 max-w-[200px] rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="">All Products</option>
              {catalogOptions.map((p) => (
                <option key={p.id} value={String(p.id)}>
                  {p.sku} · {p.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Comparison Summary Strip */}
        {summary && (
          <div
            className={`mt-3 grid grid-cols-2 gap-3 border-t border-slate-100 pt-3 text-xs ${
              canViewProfit ? 'sm:grid-cols-4' : 'sm:grid-cols-3'
            }`}
          >
            <div>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Net Sales ({summary.period.label})
              </span>
              <div className="mt-0.5 flex items-baseline gap-2 tabular-nums">
                <span className="text-sm font-semibold text-slate-900">
                  {formatCurrencyExact(summary.current.net_sales)}
                </span>
                <span className="text-[11px] text-slate-500">
                  {summary.deltas.net_sales_pct === null
                    ? 'New'
                    : formatPercent(summary.deltas.net_sales_pct, true)}
                </span>
              </div>
              <span className="text-[10px] text-slate-400 tabular-nums">
                {summary.period.previous_label}:{' '}
                {formatCurrencyExact(summary.previous.net_sales)}
              </span>
            </div>

            {canViewProfit && (
              <div>
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  Gross Profit &amp; Margin
                  {isEstimated && (
                    <span
                      title="Estimated using current product cost"
                      className="rounded bg-amber-50 px-1 py-0.5 text-[9px] font-medium normal-case text-amber-700"
                    >
                      Est.
                    </span>
                  )}
                </span>
                <div className="mt-0.5 flex items-baseline gap-2 tabular-nums">
                  <span className="text-sm font-semibold text-slate-900">
                    {summary.current.gross_profit !== null
                      ? formatCurrencyExact(summary.current.gross_profit)
                      : '—'}
                  </span>
                  <span className="text-[11px] text-emerald-700">
                    {summary.current.gross_margin_pct !== null
                      ? formatPercent(summary.current.gross_margin_pct)
                      : ''}
                  </span>
                </div>
                <span className="text-[10px] text-slate-400 tabular-nums">
                  {summary.period.previous_label}:{' '}
                  {summary.previous.gross_profit !== null
                    ? formatCurrencyExact(summary.previous.gross_profit)
                    : '—'}
                </span>
              </div>
            )}

            <div>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Completed Bills
              </span>
              <div className="mt-0.5 flex items-baseline gap-2 tabular-nums">
                <span className="text-sm font-semibold text-slate-900">
                  {formatNumber(summary.current.total_orders)}
                </span>
                <span className="text-[11px] text-slate-500">
                  {formatNumber(summary.current.total_units_sold)} units
                </span>
              </div>
              <span className="text-[10px] text-slate-400 tabular-nums">
                {summary.period.previous_label}:{' '}
                {formatNumber(summary.previous.total_orders)} bills
              </span>
            </div>

            <div>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Average Bill Value
              </span>
              <div className="mt-0.5 flex items-baseline gap-2 tabular-nums">
                <span className="text-sm font-semibold text-slate-900">
                  {formatCurrencyExact(summary.current.average_bill_value)}
                </span>
                <span className="text-[11px] text-slate-500">
                  {summary.deltas.average_bill_value_pct === null
                    ? 'New'
                    : formatPercent(summary.deltas.average_bill_value_pct, true)}
                </span>
              </div>
              <span className="text-[10px] text-slate-400 tabular-nums">
                Tax: {formatCurrencyExact(summary.current.total_tax)} · Disc:{' '}
                {formatCurrencyExact(summary.current.total_discount)}
              </span>
            </div>
          </div>
        )}
      </section>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {canViewProfit && isEstimated && (
        <div className="flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50/70 px-3.5 py-2 text-[11px] text-amber-800">
          <Info className="h-3.5 w-3.5 shrink-0 text-amber-600" />
          <span>
            Historical cost price was not stored on {summary?.estimated_items_count ?? 0}{' '}
            older sale line(s); gross profit for those items is estimated using current product cost.
          </span>
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="xl:col-span-8">
          <SalesTrendChart
            data={trendData}
            scopeLabel={summary ? `${scopeLabel} · ${summary.period.label}` : scopeLabel}
            canViewProfit={canViewProfit}
          />
        </div>

        <section className="xl:col-span-4 rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
          <div className="border-b border-[#ECEEF6] px-4 py-3">
            <h2 className="text-sm font-semibold text-[#0B1020]">Category Contribution</h2>
            <p className="text-xs text-[#7C849E]">
              {canViewProfit
                ? 'Live net sales share and gross margin by category'
                : 'Live net sales share by category'}
            </p>
          </div>

          <div className="divide-y divide-slate-100">
            {loading ? (
              <div className="flex items-center justify-center gap-2 px-4 py-8 text-xs text-slate-500">
                <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                Loading category breakdown...
              </div>
            ) : categories.length === 0 ? (
              <p className="px-4 py-8 text-center text-xs text-slate-500">
                No category sales in this period.
              </p>
            ) : (
              categories.map((cat) => (
                <div key={cat.category} className="px-4 py-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-[#0B1020]">{cat.category}</span>
                    <span className="font-semibold text-[#0B1020] tabular-nums">
                      {formatCurrencyExact(cat.net_sales)}
                    </span>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2.5">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-[#ECEEF6]">
                      <div
                        className="h-full rounded-full bg-[#6655E8]"
                        style={{ width: `${Math.min(100, Math.round(cat.share_pct))}%` }}
                      />
                    </div>
                    <span className="w-10 text-right text-[11px] font-medium text-[#7C849E] tabular-nums">
                      {cat.share_pct}%
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-[#7C849E] tabular-nums">
                    <span>{formatNumber(cat.units_sold)} units sold</span>
                    {canViewProfit && cat.gross_margin_pct !== null && (
                      <span>
                        {formatPercent(cat.gross_margin_pct)} margin
                        {cat.profit_is_estimated ? ' (est.)' : ''}
                      </span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      <TopProductsTable
        products={mappedProducts}
        externalSearch={globalSearch}
        canViewProfit={canViewProfit}
      />

      <RecentBillsTable
        bills={bills}
        total={billsTotal}
        page={billsPage}
        totalPages={billsTotalPages}
        loading={loading}
        canViewProfit={canViewProfit}
        onPageChange={setBillsPage}
        onCancelBill={handleCancelBill}
      />
    </div>
  );
}
