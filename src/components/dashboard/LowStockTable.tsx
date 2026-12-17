import { AlertCircle, Check, Loader2, PackagePlus } from 'lucide-react';
import type { LowStockItem } from '../../types/retail';

interface LowStockTableProps {
  items: LowStockItem[];
  draftedPoKeys?: Record<string, boolean>;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  onDraftPo?: (item: LowStockItem) => void;
}

export function LowStockTable({
  items,
  draftedPoKeys = {},
  loading = false,
  error = null,
  onRetry,
  onDraftPo,
}: LowStockTableProps) {
  const criticalCount = items.filter((i) => i.severity === 'Critical').length;

  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-col gap-1.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Low-Stock & Reorder Queue</h2>
            {criticalCount > 0 && (
              <span className="inline-flex items-center gap-1 rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                <AlertCircle className="h-3 w-3" />
                {criticalCount} Critical
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500">
            SKUs below safety threshold requiring replenishment purchase orders
          </p>
        </div>

        <span className="text-xs font-medium text-slate-500 tabular-nums">
          {loading ? 'Loading…' : `${items.length} flagged`}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[660px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">SKU & Product</th>
              <th className="px-3 py-2.5">Branch</th>
              <th className="px-3 py-2.5">Stock vs Reorder</th>
              <th className="px-3 py-2.5 text-right">Cover</th>
              <th className="px-3 py-2.5">Severity</th>
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {loading ? (
              <tr>
                <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                  <span className="inline-flex items-center gap-2">
                    <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                    Loading live inventory &amp; reorder recommendations...
                  </span>
                </td>
              </tr>
            ) : error ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center">
                  <p className="text-xs font-medium text-rose-700">{error}</p>
                  {onRetry && (
                    <button
                      type="button"
                      onClick={onRetry}
                      className="mt-2 inline-flex items-center rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                    >
                      Retry
                    </button>
                  )}
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                  All SKUs for the selected branch are above reorder thresholds.
                </td>
              </tr>
            ) : (
              items.map((item) => {
                const ratioPct =
                  item.reorderPoint > 0
                    ? Math.min(100, Math.round((item.currentStock / item.reorderPoint) * 100))
                    : item.currentStock === 0
                      ? 0
                      : 100;
                const isDrafted = Boolean(draftedPoKeys[item.id]);

                return (
                  <tr key={item.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-900">{item.productName}</div>
                      <div className="mt-0.5 text-[11px] text-slate-500">
                        <span className="font-mono">{item.sku}</span> · {item.supplier}
                      </div>
                    </td>

                    <td className="px-3 py-2.5 font-medium text-slate-700">
                      {item.branchName}
                    </td>

                    <td className="px-3 py-2.5">
                      <div className="w-32">
                        <div className="mb-1 flex items-center justify-between text-[11px] tabular-nums">
                          <span className="font-semibold text-slate-900">
                            {item.currentStock}
                          </span>
                          <span className="text-slate-400">min {item.reorderPoint}</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className={`h-full rounded-full ${
                              item.severity === 'Critical' ? 'bg-rose-600' : 'bg-amber-500'
                            }`}
                            style={{ width: `${ratioPct}%` }}
                          />
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-2.5 text-right font-medium text-slate-700 tabular-nums">
                      {item.daysRemaining !== null ? `${item.daysRemaining}d left` : '—'}
                    </td>

                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          item.severity === 'Critical'
                            ? 'bg-rose-50 text-rose-700'
                            : 'bg-amber-50 text-amber-700'
                        }`}
                      >
                        {item.severity}
                      </span>
                    </td>

                    <td className="px-4 py-2.5 text-right">
                      {item.isPausedStalePos || item.recommendedOrderQty <= 0 ? (
                        <span className="inline-flex items-center rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800">
                          Paused (Stale POS)
                        </span>
                      ) : (
                        onDraftPo && (
                          <button
                            type="button"
                            onClick={() => onDraftPo(item)}
                            disabled={isDrafted}
                            className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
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
                                Order +{item.recommendedOrderQty}
                              </>
                            )}
                          </button>
                        )
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
