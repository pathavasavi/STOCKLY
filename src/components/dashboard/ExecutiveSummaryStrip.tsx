import { AlertTriangle, ArrowDownRight, ArrowUpRight, ChevronRight, Info } from 'lucide-react';
import type { ProfitBasis } from '../../types/analytics';
import type { KpiSummary, NavSection } from '../../types/retail';
import {
  formatCurrencyCompact,
  formatCurrencyExact,
  formatNumber,
  formatPercent,
} from '../../utils/formatters';

interface ExecutiveSummaryStripProps {
  kpis: KpiSummary;
  periodLabel: string;
  salesDeltaPct?: number | null;
  profitDeltaPct?: number | null;
  profitBasis?: ProfitBasis;
  canViewProfit?: boolean;
  canViewInventoryCost?: boolean;
  onNavigate: (section: NavSection) => void;
}

function DeltaBadge({ delta }: { delta: number | null }) {
  if (delta === null) {
    return (
      <span className="inline-flex items-center rounded-full bg-[#6655E8]/10 px-2 py-0.5 text-[11px] font-semibold text-[#6655E8]">
        New
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 text-[11px] font-semibold tabular-nums ${
        delta >= 0 ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
      }`}
    >
      {delta >= 0 ? (
        <ArrowUpRight className="h-3 w-3" />
      ) : (
        <ArrowDownRight className="h-3 w-3" />
      )}
      {formatPercent(delta, true)}
    </span>
  );
}

export function ExecutiveSummaryStrip({
  kpis,
  periodLabel,
  salesDeltaPct,
  profitDeltaPct,
  profitBasis = 'exact',
  canViewProfit = true,
  canViewInventoryCost = true,
  onNavigate,
}: ExecutiveSummaryStripProps) {
  const effectiveSalesDelta = salesDeltaPct !== undefined ? salesDeltaPct : kpis.salesDeltaPct;
  const effectiveProfitDelta =
    profitDeltaPct !== undefined ? profitDeltaPct : kpis.profitDeltaPct;
  const isEstimatedProfit = profitBasis === 'estimated' || profitBasis === 'partial';

  return (
    <section
      aria-label="Executive Summary"
      className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)] overflow-hidden"
    >
      <div className="grid grid-cols-1 divide-y divide-[#ECEEF6] sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-12 lg:divide-x">
        {/* 1. Primary Lead Metric: Total Revenue + Orders + Avg Bill */}
        <div
          className={`p-4 sm:border-b sm:border-r sm:border-[#ECEEF6] lg:border-b-0 lg:border-r-0 lg:px-5 lg:py-4 ${
            canViewProfit && canViewInventoryCost
              ? 'lg:col-span-4'
              : canViewProfit || canViewInventoryCost
                ? 'lg:col-span-5'
                : 'lg:col-span-6'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Total Revenue · {periodLabel}
            </span>
            <DeltaBadge delta={effectiveSalesDelta} />
          </div>
          <div className="mt-1.5 flex items-baseline gap-2.5">
            <p className="text-2xl font-semibold tracking-tight text-[#0B1020] tabular-nums">
              {formatCurrencyCompact(kpis.totalSales)}
            </p>
            <span className="text-xs text-[#7C849E] tabular-nums">
              {formatNumber(kpis.totalOrders)} orders · Avg {formatCurrencyExact(kpis.avgOrderValue)}
            </span>
          </div>
        </div>

        {/* 2. Gross Profit (Owner / authorized only) */}
        {canViewProfit && (
          <div className="p-4 sm:border-b sm:border-[#ECEEF6] lg:col-span-3 lg:border-b-0 lg:px-5 lg:py-4">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Gross Profit
                {isEstimatedProfit && (
                  <span
                    title="Estimated using current product cost where historical cost was not recorded"
                    className="inline-flex items-center gap-0.5 rounded bg-amber-50 px-1 py-0.5 text-[9px] font-medium normal-case tracking-normal text-amber-700"
                  >
                    <Info className="h-2.5 w-2.5" />
                    Est. cost
                  </span>
                )}
              </span>
              <DeltaBadge delta={effectiveProfitDelta} />
            </div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <p className="text-xl font-semibold tracking-tight text-[#0B1020] tabular-nums">
                {formatCurrencyCompact(kpis.grossProfit)}
              </p>
              <span className="text-xs font-medium text-[#6655E8] tabular-nums">
                {formatPercent(kpis.grossMarginPct)} margin
              </span>
            </div>
          </div>
        )}

        {/* 3. Inventory Value (Hidden for Branch Managers who cannot view cost valuation) */}
        {canViewInventoryCost ? (
          <div className="p-4 sm:border-r sm:border-[#ECEEF6] lg:col-span-3 lg:border-r-0 lg:px-5 lg:py-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Inventory Value
              </span>
              {kpis.inventoryTurnover !== null && (
                <span className="rounded-full bg-[#F5F6FC] px-2 py-0.5 text-[11px] font-medium text-[#6655E8] tabular-nums border border-[#E4E7F2]">
                  {kpis.inventoryTurnover}x turn
                </span>
              )}
            </div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <p className="text-xl font-semibold tracking-tight text-[#0B1020] tabular-nums">
                {formatCurrencyCompact(kpis.inventoryValue)}
              </p>
              <span className="text-xs text-[#7C849E] tabular-nums">
                {formatNumber(kpis.activeSkus)} SKUs
              </span>
            </div>
          </div>
        ) : (
          <div className="p-4 sm:border-r sm:border-[#ECEEF6] lg:col-span-3 lg:border-r-0 lg:px-5 lg:py-4">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
                Branch Catalog
              </span>
              <span className="rounded-full bg-[#F5F6FC] px-2 py-0.5 text-[11px] font-medium text-[#6655E8] tabular-nums border border-[#E4E7F2]">
                Active Stock
              </span>
            </div>
            <div className="mt-1.5 flex items-baseline gap-2">
              <p className="text-xl font-semibold tracking-tight text-[#0B1020] tabular-nums">
                {formatNumber(kpis.activeSkus)} SKUs
              </p>
              {kpis.inventoryTurnover !== null && (
                <span className="text-xs text-[#7C849E] tabular-nums">
                  {kpis.inventoryTurnover}x turn
                </span>
              )}
            </div>
          </div>
        )}

        {/* 4. Low-Stock Items */}
        <button
          type="button"
          onClick={() => onNavigate('products-stock')}
          className={`group p-4 text-left transition-colors hover:bg-[#FAF9FF] lg:px-5 lg:py-4 ${
            canViewProfit && canViewInventoryCost
              ? 'lg:col-span-2'
              : canViewProfit || canViewInventoryCost
                ? 'lg:col-span-3'
                : 'lg:col-span-3'
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Low-Stock Items
            </span>
            <ChevronRight className="h-3.5 w-3.5 text-[#7C849E] group-hover:text-[#6655E8]" />
          </div>
          <div className="mt-1.5 flex items-baseline gap-2">
            <p className="text-xl font-semibold tracking-tight text-[#0B1020] tabular-nums">
              {kpis.lowStockCount}
            </p>
            <span
              className={`inline-flex items-center gap-1 text-xs font-medium tabular-nums ${
                kpis.criticalStockCount > 0 ? 'text-rose-600' : 'text-[#7C849E]'
              }`}
            >
              {kpis.criticalStockCount > 0 && <AlertTriangle className="h-3 w-3" />}
              {kpis.criticalStockCount} critical
            </span>
          </div>
        </button>
      </div>
    </section>
  );
}
