import { useEffect, useState } from 'react';
import { AlertCircle, Award, Info, Loader2, MapPin } from 'lucide-react';
import type { BranchComparisonItem, ProfitBasis } from '../../types/analytics';
import type { Branch, DateRangeKey } from '../../types/retail';
import { ApiError, fetchAnalyticsBranchesApi } from '../../services/api';
import {
  formatCurrencyCompact,
  formatCurrencyExact,
  formatNumber,
  formatPercent,
} from '../../utils/formatters';
import { BranchPerformanceChart } from '../dashboard/BranchPerformanceChart';
import { BranchRankingPanel } from '../dashboard/BranchRankingPanel';

interface BranchesViewProps {
  branches: Branch[];
  selectedBranchId: string;
  selectedDateRange: DateRangeKey;
  onSelectBranch: (branchId: string) => void;
  isBranchLocked?: boolean;
  showChart?: boolean;
  canViewProfit?: boolean;
}

export function BranchesView({
  branches,
  selectedBranchId,
  selectedDateRange,
  onSelectBranch,
  isBranchLocked = false,
  showChart = true,
  canViewProfit = true,
}: BranchesViewProps) {
  const [items, setItems] = useState<BranchComparisonItem[]>([]);
  const [profitBasis, setProfitBasis] = useState<ProfitBasis>('exact');
  const [periodLabel, setPeriodLabel] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setErrorMsg(null);
    fetchAnalyticsBranchesApi({
      branch_id: isBranchLocked ? selectedBranchId : 'all',
      date_range: selectedDateRange,
    })
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setProfitBasis(res.profit_basis);
        setPeriodLabel(res.period.label);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof ApiError
            ? err.message
            : 'Unable to load live branch performance.'
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedBranchId, selectedDateRange, isBranchLocked]);

  const chartData = items.map((item) => ({
    id: item.branch_id,
    code: item.code,
    name: item.name
      .replace(' Flagship', '')
      .replace(' Central', '')
      .replace(' Hub', '')
      .replace(' Jubilee', '')
      .replace(' Westend', ''),
    fullName: item.name,
    actualSales: item.net_sales,
    targetSales: item.target_sales,
    grossProfit: item.gross_profit ?? 0,
    attainmentPct: Math.round(item.attainment_pct),
  }));

  const isEstimated =
    canViewProfit && (profitBasis === 'estimated' || profitBasis === 'partial');

  return (
    <div className="space-y-5">
      <BranchRankingPanel
        dateRange={selectedDateRange}
        selectedBranchId={selectedBranchId}
        onSelectBranch={isBranchLocked ? undefined : onSelectBranch}
      />

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {showChart && (
        <BranchPerformanceChart
          data={chartData}
          selectedBranchId={selectedBranchId}
          onSelectBranch={isBranchLocked ? undefined : onSelectBranch}
        />
      )}

      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#ECEEF6] px-5 py-3.5">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-[#0B1020]">
                Branch Performance Comparison
              </h2>
              {isEstimated && (
                <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
                  <Info className="h-3 w-3" />
                  Includes estimated cost
                </span>
              )}
            </div>
            <p className="text-xs text-[#7C849E]">
              {periodLabel ? `${periodLabel} · ` : ''}
              {isBranchLocked
                ? 'Scoped to your assigned branch'
                : canViewProfit
                  ? 'Live completed sales, gross profit, margin, bill volume, and top SKU per branch'
                  : 'Live completed sales, bill volume, and top SKU for your branch'}
            </p>
          </div>
          {!isBranchLocked && selectedBranchId !== 'all' && (
            <button
              type="button"
              onClick={() => onSelectBranch('all')}
              className="text-xs font-semibold text-[#6655E8] hover:text-[#5746DB]"
            >
              Show all branches
            </button>
          )}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[780px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#ECEEF6] bg-[#F5F6FC]/70 text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                <th className="px-4 py-2.5">Branch</th>
                <th className="px-3 py-2.5 text-right">Net Revenue</th>
                {canViewProfit && <th className="px-3 py-2.5 text-right">Gross Profit</th>}
                {canViewProfit && <th className="px-3 py-2.5 text-right">Margin</th>}
                <th className="px-3 py-2.5 text-right">Bills</th>
                <th className="px-3 py-2.5 text-right">Avg Bill</th>
                <th className="px-3 py-2.5">Best-Selling Product</th>
                <th className="px-4 py-2.5 text-right">Quota</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                <tr>
                  <td colSpan={canViewProfit ? 8 : 6} className="px-4 py-8 text-center text-slate-500">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                      Aggregating branch sales metrics...
                    </span>
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={canViewProfit ? 8 : 6} className="px-4 py-8 text-center text-slate-500">
                    No branch sales data found.
                  </td>
                </tr>
              ) : (
                items.map((item) => {
                  const meta = branches.find((b) => b.id === item.branch_id);
                  const isSelected = selectedBranchId === item.branch_id;

                  return (
                    <tr
                      key={item.branch_id}
                      onClick={() => {
                        if (!isBranchLocked) {
                          onSelectBranch(isSelected ? 'all' : item.branch_id);
                        }
                      }}
                      className={`transition-colors ${
                        !isBranchLocked ? 'cursor-pointer' : ''
                      } ${isSelected ? 'bg-[#F5F6FC]' : 'hover:bg-[#FAF9FF]'}`}
                    >
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-[#0B1020]">
                          <span className="mr-1.5 font-mono text-[11px] text-[#7C849E]">
                            {item.code}
                          </span>
                          {item.name}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1 text-[11px] text-[#7C849E]">
                          <MapPin className="h-3 w-3" />
                          {meta?.city ?? item.city} · {item.manager_name}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-semibold text-[#0B1020]">
                          {formatCurrencyExact(item.net_sales)}
                        </div>
                        <div className="text-[10px] text-[#7C849E]">
                          Incl. tax {formatCurrencyCompact(item.total_revenue)}
                        </div>
                      </td>
                      {canViewProfit && (
                        <td className="px-3 py-2.5 text-right font-semibold text-emerald-700 tabular-nums">
                          {item.gross_profit !== null
                            ? formatCurrencyExact(item.gross_profit)
                            : '—'}
                          {item.profit_basis === 'estimated' ||
                          item.profit_basis === 'partial' ? (
                            <span className="ml-1 text-[10px] font-normal text-amber-700">
                              (est.)
                            </span>
                          ) : null}
                        </td>
                      )}
                      {canViewProfit && (
                        <td className="px-3 py-2.5 text-right font-medium text-[#6655E8] tabular-nums">
                          {item.gross_margin_pct !== null
                            ? formatPercent(item.gross_margin_pct)
                            : '—'}
                        </td>
                      )}
                      <td className="px-3 py-2.5 text-right font-medium text-slate-800 tabular-nums">
                        {formatNumber(item.orders_count)}
                        <div className="text-[10px] font-normal text-slate-400">
                          {formatNumber(item.units_sold)} units
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right text-slate-700 tabular-nums">
                        {formatCurrencyExact(item.average_bill_value)}
                      </td>
                      <td className="px-3 py-2.5 max-w-[220px]">
                        {item.best_selling_product ? (
                          <div className="flex items-start gap-1.5">
                            <Award className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
                            <div className="min-w-0">
                              <p className="truncate font-medium text-slate-800">
                                {item.best_selling_product}
                              </p>
                              <p className="font-mono text-[10px] text-slate-400">
                                {item.best_selling_sku}
                              </p>
                            </div>
                          </div>
                        ) : (
                          <span className="text-slate-400">No sales in period</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right tabular-nums">
                        <span
                          className={`inline-flex rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                            item.attainment_pct >= 100
                              ? 'bg-emerald-50 text-emerald-700'
                              : 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {item.attainment_pct}%
                        </span>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
