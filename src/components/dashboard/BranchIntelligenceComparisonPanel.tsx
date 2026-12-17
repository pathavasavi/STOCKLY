import { AlertTriangle, Award, Clock, PackageCheck, TrendingDown, TrendingUp } from 'lucide-react';
import type { BranchComparisonItem } from '../../types/analytics';
import type { BranchIntelligenceSummaryItem } from '../../types/forecasting';
import type { ExpiryAlertsResponse } from '../../types/inventory';
import type { NavSection } from '../../types/retail';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';

interface BranchIntelligenceComparisonPanelProps {
  isOwner: boolean;
  branchComparison: BranchComparisonItem[] | null;
  intelligenceItems: BranchIntelligenceSummaryItem[];
  expirySummary: ExpiryAlertsResponse | null;
  canViewProfit: boolean;
  canViewInventoryCost: boolean;
  onSelectBranch?: (branchId: string) => void;
  onNavigate: (section: NavSection) => void;
}

export function BranchIntelligenceComparisonPanel({
  isOwner,
  branchComparison,
  intelligenceItems,
  expirySummary,
  canViewProfit,
  canViewInventoryCost,
  onSelectBranch,
  onNavigate,
}: BranchIntelligenceComparisonPanelProps) {
  const rankedBranches = branchComparison
    ? [...branchComparison].sort((a, b) => b.net_sales - a.net_sales)
    : [];
  const topBranch = rankedBranches[0] ?? null;
  const lowestBranch =
    rankedBranches.length > 1 ? rankedBranches[rankedBranches.length - 1] : null;

  const branchSummary = intelligenceItems[0] ?? null;

  if (!isOwner && !branchSummary && !expirySummary) {
    return null;
  }

  return (
    <section
      aria-label="Branch Intelligence Comparison and Operational Summary"
      className="space-y-4"
    >
      {/* Owner-Only Top vs Lowest Performing Branch Comparison Cards */}
      {isOwner && topBranch && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-100 text-emerald-700">
                  <Award className="h-4 w-4" />
                </div>
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-emerald-700">
                    Top-Performing Branch
                  </span>
                  <h3 className="text-sm font-bold text-[#0B1020]">
                    {topBranch.name} ({topBranch.code})
                  </h3>
                </div>
              </div>
              {onSelectBranch && (
                <button
                  type="button"
                  onClick={() => onSelectBranch(topBranch.branch_id)}
                  className="rounded-lg border border-emerald-200 bg-white px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-50"
                >
                  Inspect Branch
                </button>
              )}
            </div>
            <div className="mt-3 grid grid-cols-3 gap-2 text-xs tabular-nums">
              <div>
                <div className="text-[10px] text-[#64748B]">Net Sales</div>
                <div className="font-bold text-[#0B1020]">
                  {formatCurrencyExact(topBranch.net_sales)}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-[#64748B]">Orders / Target</div>
                <div className="font-semibold text-[#0B1020]">
                  {formatNumber(topBranch.orders_count)} · {topBranch.attainment_pct.toFixed(1)}%
                </div>
              </div>
              {canViewProfit && (
                <div>
                  <div className="text-[10px] text-[#64748B]">Gross Margin</div>
                  <div className="font-semibold text-emerald-700">
                    {topBranch.gross_margin_pct !== null
                      ? `${topBranch.gross_margin_pct.toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
              )}
            </div>
          </div>

          {lowestBranch && lowestBranch.branch_id !== topBranch.branch_id && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
                    <TrendingDown className="h-4 w-4" />
                  </div>
                  <div>
                    <span className="text-[11px] font-semibold uppercase tracking-wide text-amber-800">
                      Lowest-Performing Branch
                    </span>
                    <h3 className="text-sm font-bold text-[#0B1020]">
                      {lowestBranch.name} ({lowestBranch.code})
                    </h3>
                  </div>
                </div>
                {onSelectBranch && (
                  <button
                    type="button"
                    onClick={() => onSelectBranch(lowestBranch.branch_id)}
                    className="rounded-lg border border-amber-200 bg-white px-2.5 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-50"
                  >
                    Review Branch
                  </button>
                )}
              </div>
              <div className="mt-3 grid grid-cols-3 gap-2 text-xs tabular-nums">
                <div>
                  <div className="text-[10px] text-[#64748B]">Net Sales</div>
                  <div className="font-bold text-[#0B1020]">
                    {formatCurrencyExact(lowestBranch.net_sales)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-[#64748B]">Orders / Target</div>
                  <div className="font-semibold text-[#0B1020]">
                    {formatNumber(lowestBranch.orders_count)} ·{' '}
                    {lowestBranch.attainment_pct.toFixed(1)}%
                  </div>
                </div>
                {canViewProfit && (
                  <div>
                    <div className="text-[10px] text-[#64748B]">Gross Margin</div>
                    <div className="font-semibold text-amber-800">
                      {lowestBranch.gross_margin_pct !== null
                        ? `${lowestBranch.gross_margin_pct.toFixed(1)}%`
                        : '—'}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Owner Multi-Branch Inventory & Forecast Comparison OR Manager Single-Branch Intelligence Strip */}
      {isOwner && intelligenceItems.length > 0 && (
        <div className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ECEEF6] px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-[#0B1020]">
                Branch-Wise Inventory, Risk &amp; Demand Forecast Comparison
              </h2>
              <p className="text-xs text-[#7C849E]">
                Centralized stock levels, low/excess SKUs, 7-day &amp; 30-day demand projections, and expiry alerts
              </p>
            </div>
            {expirySummary &&
              expirySummary.expired_count +
                expirySummary.expiring_soon_count +
                expirySummary.approaching_expiry_count >
                0 && (
                <button
                  type="button"
                  onClick={() => onNavigate('products-stock')}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                >
                  <Clock className="h-3.5 w-3.5" />
                  {expirySummary.expired_count +
                    expirySummary.expiring_soon_count +
                    expirySummary.approaching_expiry_count}{' '}
                  Expiry Alerts Across Branches
                </button>
              )}
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[780px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#ECEEF6] bg-[#F8F9FC] text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                  <th className="px-4 py-2.5">Branch</th>
                  <th className="px-3 py-2.5 text-right">Stock Units</th>
                  {canViewInventoryCost && <th className="px-3 py-2.5 text-right">Inventory Value</th>}
                  <th className="px-3 py-2.5 text-right">Low / OOS</th>
                  <th className="px-3 py-2.5 text-right">Excess Stock</th>
                  <th className="px-3 py-2.5 text-right">7d Forecast</th>
                  <th className="px-3 py-2.5 text-right">30d Forecast</th>
                  <th className="px-4 py-2.5 text-right">Restock Needed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F1F3F9] tabular-nums">
                {intelligenceItems.map((b) => (
                  <tr key={b.branch_id} className="hover:bg-[#FAFBFD]">
                    <td className="px-4 py-2.5">
                      <button
                        type="button"
                        onClick={() => onSelectBranch && onSelectBranch(b.branch_id)}
                        className="text-left font-semibold text-[#0B1020] hover:text-[#6655E8]"
                      >
                        {b.branch_name}
                      </button>
                      <div className="text-[10px] text-[#7C849E]">
                        {b.branch_code} · {b.sku_count} SKUs
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#0B1020]">
                      {formatNumber(b.total_stock_units)}
                    </td>
                    {canViewInventoryCost && (
                      <td className="px-3 py-2.5 text-right text-[#334155]">
                        {b.stock_value !== null ? formatCurrencyExact(b.stock_value) : '—'}
                      </td>
                    )}
                    <td className="px-3 py-2.5 text-right">
                      <span
                        className={`font-semibold ${
                          b.low_stock_count + b.out_of_stock_count > 0
                            ? 'text-rose-600'
                            : 'text-emerald-700'
                        }`}
                      >
                        {b.low_stock_count} low / {b.out_of_stock_count} OOS
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <span
                        className={`font-medium ${
                          b.excess_stock_count > 0 ? 'text-amber-700' : 'text-[#64748B]'
                        }`}
                      >
                        {b.excess_stock_count} SKUs ({formatNumber(b.excess_units)}u)
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#4B3CC4]">
                      {formatNumber(Math.round(b.expected_7d_demand))} u
                    </td>
                    <td className="px-3 py-2.5 text-right text-[#334155]">
                      {formatNumber(Math.round(b.expected_30d_demand))} u
                    </td>
                    <td className="px-4 py-2.5 text-right font-semibold text-blue-700">
                      +{formatNumber(b.recommended_order_units)} u
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Branch Manager Assigned-Branch Operational Intelligence Strip */}
      {!isOwner && (branchSummary || expirySummary) && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <button
            type="button"
            onClick={() => onNavigate('demand-forecasting')}
            className="rounded-2xl border border-[#E4E7F2] bg-white p-4 text-left hover:border-[#6655E8]/50"
          >
            <div className="flex items-center justify-between text-[11px] font-medium text-[#7C849E]">
              <span>Next 7-Day Branch Demand</span>
              <TrendingUp className="h-4 w-4 text-[#6655E8]" />
            </div>
            <div className="mt-1 text-xl font-bold text-[#0B1020] tabular-nums">
              {branchSummary ? `${formatNumber(Math.round(branchSummary.expected_7d_demand))} units` : '—'}
            </div>
            <div className="text-[11px] text-[#64748B]">View product-wise 7d forecasts</div>
          </button>

          <button
            type="button"
            onClick={() => onNavigate('products-stock')}
            className="rounded-2xl border border-[#E4E7F2] bg-white p-4 text-left hover:border-[#6655E8]/50"
          >
            <div className="flex items-center justify-between text-[11px] font-medium text-[#7C849E]">
              <span>Recommended Replenishment</span>
              <AlertTriangle className="h-4 w-4 text-blue-600" />
            </div>
            <div className="mt-1 text-xl font-bold text-blue-700 tabular-nums">
              {branchSummary ? `+${formatNumber(branchSummary.recommended_order_units)} units` : '—'}
            </div>
            <div className="text-[11px] text-[#64748B]">Net of stock, POs &amp; in-transit</div>
          </button>

          <button
            type="button"
            onClick={() => onNavigate('products-stock')}
            className="rounded-2xl border border-[#E4E7F2] bg-white p-4 text-left hover:border-[#6655E8]/50"
          >
            <div className="flex items-center justify-between text-[11px] font-medium text-[#7C849E]">
              <span>Branch Excess Stock</span>
              <PackageCheck className="h-4 w-4 text-amber-600" />
            </div>
            <div className="mt-1 text-xl font-bold text-amber-700 tabular-nums">
              {branchSummary
                ? `${branchSummary.excess_stock_count} SKUs (${formatNumber(branchSummary.excess_units)}u)`
                : '0'}
            </div>
            <div className="text-[11px] text-[#64748B]">Review transfer / holding risk</div>
          </button>

          <button
            type="button"
            onClick={() => onNavigate('products-stock')}
            className="rounded-2xl border border-[#E4E7F2] bg-white p-4 text-left hover:border-[#6655E8]/50"
          >
            <div className="flex items-center justify-between text-[11px] font-medium text-[#7C849E]">
              <span>Batch Expiry Alerts</span>
              <Clock className="h-4 w-4 text-rose-600" />
            </div>
            <div className="mt-1 text-xl font-bold text-rose-700 tabular-nums">
              {expirySummary
                ? `${expirySummary.expired_count + expirySummary.expiring_soon_count} urgent / ${expirySummary.approaching_expiry_count} soon`
                : '0'}
            </div>
            <div className="text-[11px] text-[#64748B]">Tracked lots in your branch</div>
          </button>
        </div>
      )}
    </section>
  );
}
