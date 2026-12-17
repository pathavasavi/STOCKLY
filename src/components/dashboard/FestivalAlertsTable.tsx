import { Check, PackagePlus } from 'lucide-react';
import type { FestivalDemandAlert } from '../../types/retail';
import { formatNumber } from '../../utils/formatters';

interface FestivalAlertsTableProps {
  alerts: FestivalDemandAlert[];
  draftedAlertIds: Record<string, boolean>;
  onDraftFestivalBufferPo: (alert: FestivalDemandAlert) => void;
  onViewAll?: () => void;
}

export function FestivalAlertsTable({
  alerts,
  draftedAlertIds,
  onDraftFestivalBufferPo,
  onViewAll,
}: FestivalAlertsTableProps) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">
            Upcoming Festival Demand Alerts
          </h2>
          <p className="text-xs text-slate-500">
            Projected seasonal demand gaps, available stock coverage, and suggested replenishment quantities
          </p>
        </div>

        {onViewAll && (
          <button
            type="button"
            onClick={onViewAll}
            className="text-xs font-medium text-blue-600 hover:text-blue-700"
          >
            Forecasting view →
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[780px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">Festival / Event</th>
              <th className="px-3 py-2.5">Date & Countdown</th>
              <th className="px-3 py-2.5">Affected Products</th>
              <th className="px-3 py-2.5 text-right">Est. Demand</th>
              <th className="px-3 py-2.5 text-right">Available Stock</th>
              <th className="px-3 py-2.5 text-right">Suggested Order</th>
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {alerts.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-slate-500">
                  No upcoming festival alerts affect the selected branch.
                </td>
              </tr>
            ) : (
              alerts.map((alert) => {
                const isDrafted = Boolean(draftedAlertIds[alert.id]);
                const coveragePct =
                  alert.estimatedDemandUnits > 0
                    ? Math.min(
                        100,
                        Math.round(
                          (alert.availableStockUnits / alert.estimatedDemandUnits) * 100
                        )
                      )
                    : 100;

                return (
                  <tr key={alert.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-slate-900">
                          {alert.festivalName}
                        </span>
                        <span className="rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-semibold text-blue-700 tabular-nums">
                          +{alert.projectedLiftPct}%
                        </span>
                      </div>
                      <span
                        className={`mt-1 inline-block text-[10px] font-medium ${
                          alert.readinessStatus === 'Action Required'
                            ? 'text-rose-600'
                            : alert.readinessStatus === 'Buffer Partial'
                              ? 'text-amber-600'
                              : 'text-emerald-700'
                        }`}
                      >
                        {alert.readinessStatus} · {coveragePct}% stock covered
                      </span>
                    </td>

                    <td className="px-3 py-3 tabular-nums whitespace-nowrap">
                      <div className="font-medium text-slate-800">{alert.festivalDate}</div>
                      <div className="text-[11px] text-slate-500">
                        {alert.daysUntil} days left ({alert.dateWindow})
                      </div>
                    </td>

                    <td className="px-3 py-3 max-w-[260px]">
                      <div className="truncate font-medium text-slate-800">
                        {alert.affectedProducts[0]}
                      </div>
                      <div className="truncate text-[11px] text-slate-500">
                        {alert.affectedProducts.length > 1
                          ? `+${alert.affectedProducts.length - 1} more (${alert.affectedCategories.join(', ')})`
                          : alert.affectedCategories.join(', ')}
                      </div>
                    </td>

                    <td className="px-3 py-3 text-right font-medium text-slate-900 tabular-nums">
                      {formatNumber(alert.estimatedDemandUnits)} units
                    </td>

                    <td className="px-3 py-3 text-right text-slate-700 tabular-nums">
                      {formatNumber(alert.availableStockUnits)} units
                    </td>

                    <td className="px-3 py-3 text-right font-semibold text-slate-900 tabular-nums">
                      +{formatNumber(alert.suggestedOrderQty)} units
                    </td>

                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => onDraftFestivalBufferPo(alert)}
                        disabled={isDrafted || alert.suggestedOrderQty === 0}
                        className={`inline-flex items-center gap-1 rounded border px-2.5 py-1 text-[11px] font-medium transition-colors ${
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
                            Order Buffer
                          </>
                        )}
                      </button>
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
