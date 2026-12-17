import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Loader2,
  PackagePlus,
  Repeat,
} from 'lucide-react';
import type {
  FestivalDemandAlert,
  LowStockItem,
  NavSection,
  StockTransferSuggestion,
} from '../../types/retail';
import { formatCurrencyCompact, formatNumber } from '../../utils/formatters';

interface InventoryActionPanelProps {
  lowStockItems: LowStockItem[];
  transfers: StockTransferSuggestion[];
  festivalAlerts: FestivalDemandAlert[];
  draftedPoKeys: Record<string, boolean>;
  canViewCost?: boolean;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  onDraftPo: (item: LowStockItem) => void;
  onNavigate: (section: NavSection) => void;
}

type ActionTab = 'critical' | 'replenish' | 'transfers' | 'festival';

export function InventoryActionPanel({
  lowStockItems,
  transfers,
  festivalAlerts,
  draftedPoKeys,
  canViewCost = true,
  loading = false,
  error = null,
  onRetry,
  onDraftPo,
  onNavigate,
}: InventoryActionPanelProps) {
  const [activeTab, setActiveTab] = useState<ActionTab>('critical');

  const criticalItems = lowStockItems.filter((i) => i.severity === 'Critical');

  const tabs: { id: ActionTab; label: string; count: number }[] = [
    { id: 'critical', label: 'Critical', count: criticalItems.length },
    { id: 'replenish', label: 'Replenish', count: lowStockItems.length },
    { id: 'transfers', label: 'Transfers', count: transfers.length },
    { id: 'festival', label: 'Festival', count: festivalAlerts.length },
  ];

  return (
    <section className="flex h-full flex-col rounded-lg border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Inventory Action Queue</h2>
          <p className="text-xs text-slate-500">
            Prioritized replenishment, transfers & seasonal buffers
          </p>
        </div>
        <button
          type="button"
          onClick={() => onNavigate('products-stock')}
          className="text-xs font-medium text-blue-600 hover:text-blue-700"
        >
          Manage all
        </button>
      </div>

      {/* Priority Tabs */}
      <div className="flex border-b border-slate-200 bg-slate-50/60 px-3 pt-2 gap-1 overflow-x-auto">
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 border-b-2 px-2.5 pb-2 text-xs font-medium whitespace-nowrap transition-colors ${
                isActive
                  ? 'border-blue-600 text-blue-700'
                  : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              <span>{tab.label}</span>
              <span
                className={`rounded px-1.5 py-px text-[10px] font-semibold tabular-nums ${
                  isActive
                    ? 'bg-blue-50 text-blue-700'
                    : 'bg-slate-200/70 text-slate-600'
                }`}
              >
                {tab.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      <div className="flex-1 divide-y divide-slate-100 overflow-y-auto max-h-[292px]">
        {(activeTab === 'critical' || activeTab === 'replenish') && (
          <>
            {loading ? (
              <div className="flex items-center justify-center gap-2 px-4 py-8 text-xs text-slate-500">
                <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                <span>Loading replenishment queue...</span>
              </div>
            ) : error ? (
              <div className="px-4 py-6 text-center text-xs">
                <p className="font-medium text-rose-700">{error}</p>
                {onRetry && (
                  <button
                    type="button"
                    onClick={onRetry}
                    className="mt-2 inline-flex items-center rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                  >
                    Retry
                  </button>
                )}
              </div>
            ) : (activeTab === 'critical' ? criticalItems : lowStockItems).length === 0 ? (
              <p className="px-4 py-8 text-center text-xs text-slate-500">
                No items require immediate action in this branch scope.
              </p>
            ) : (
              (activeTab === 'critical' ? criticalItems : lowStockItems).map((item) => {
                const isDrafted = Boolean(draftedPoKeys[item.id]);
                return (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-slate-50/70"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        {item.severity === 'Critical' && (
                          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
                        )}
                        <p className="truncate text-xs font-medium text-slate-900">
                          {item.productName}
                        </p>
                      </div>
                      <p className="mt-0.5 text-[11px] text-slate-500 tabular-nums">
                        <span className="font-mono">{item.sku}</span> · {item.branchName} ·{' '}
                        <span
                          className={
                            item.currentStock === 0 ||
                            (item.daysRemaining !== null && item.daysRemaining <= 3)
                              ? 'font-medium text-rose-600'
                              : 'text-slate-600'
                          }
                        >
                          {item.currentStock} left
                          {item.daysRemaining !== null ? ` (${item.daysRemaining}d)` : ''}
                        </span>
                      </p>
                    </div>

                    {item.isPausedStalePos || item.recommendedOrderQty <= 0 ? (
                      <span className="inline-flex shrink-0 items-center rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800">
                        Paused (Stale POS)
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onDraftPo(item)}
                        disabled={isDrafted}
                        className={`inline-flex shrink-0 items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
                          isDrafted
                            ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                            : 'border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700'
                        }`}
                      >
                        {isDrafted ? (
                          <>
                            <Check className="h-3 w-3" />
                            PO Drafted
                          </>
                        ) : (
                          <>
                            <PackagePlus className="h-3 w-3" />
                            PO +{item.recommendedOrderQty}
                          </>
                        )}
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </>
        )}

        {activeTab === 'transfers' && (
          <>
            {transfers.length === 0 ? (
              <p className="px-4 py-8 text-center text-xs text-slate-500">
                No active inter-branch transfers for the selected store.
              </p>
            ) : (
              transfers.map((tr) => (
                <div
                  key={tr.id}
                  className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-slate-50/70"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <p className="truncate text-xs font-medium text-slate-900">
                        {tr.productName}
                      </p>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          tr.isInvalid
                            ? 'bg-amber-50 text-amber-700'
                            : tr.status === 'Dispatched' ||
                                tr.status === 'Partially Received'
                              ? 'bg-violet-50 text-violet-700'
                              : tr.status === 'Approved'
                                ? 'bg-indigo-50 text-indigo-700'
                                : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {tr.isInvalid ? 'Review' : tr.status ?? 'Suggested'}
                      </span>
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1 text-[11px] text-slate-500">
                      <span className="font-medium text-slate-700">{tr.fromBranchName}</span>
                      <ArrowRight className="h-3 w-3 text-slate-400" />
                      <span className="font-medium text-slate-700">{tr.toBranchName}</span>
                      <span className="tabular-nums">· {tr.transferQty} units</span>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => onNavigate('stock-transfers')}
                    className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 transition-colors hover:border-[#6655E8] hover:bg-[#F5F6FC] hover:text-[#6655E8]"
                  >
                    <Repeat className="h-3 w-3" />
                    Manage
                  </button>
                </div>
              ))
            )}
          </>
        )}

        {activeTab === 'festival' && (
          <>
            {festivalAlerts.length === 0 ? (
              <p className="px-4 py-8 text-center text-xs text-slate-500">
                No upcoming festival alerts affect the selected branch scope.
              </p>
            ) : (
              festivalAlerts.map((alert) => (
                <div
                  key={alert.id}
                  className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-slate-50/70"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <p className="truncate text-xs font-medium text-slate-900">
                        {alert.festivalName}
                      </p>
                      <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700 tabular-nums">
                        +{alert.projectedLiftPct}%
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-500 tabular-nums">
                      {alert.festivalDate} ({alert.daysUntil}d) · Need +{formatNumber(alert.suggestedOrderQty)} units
                      {canViewCost && alert.estimatedAdditionalRevenue > 0
                        ? ` · Est. ${formatCurrencyCompact(alert.estimatedAdditionalRevenue)}`
                        : ''}
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => onNavigate('festival-alerts')}
                    className="shrink-0 text-[11px] font-medium text-blue-600 hover:text-blue-700"
                  >
                    Review
                  </button>
                </div>
              ))
            )}
          </>
        )}
      </div>
    </section>
  );
}
