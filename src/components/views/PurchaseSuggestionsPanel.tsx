import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, Info, Loader2, PackagePlus, PauseCircle } from 'lucide-react';
import type {
  PurchaseSuggestionRecord,
  PurchaseSuggestionsResponse,
} from '../../types/purchasing';
import {
  ApiError,
  createPurchaseOrderV2Api,
  fetchPurchaseSuggestionsApi,
} from '../../services/api';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';
import { PosFreshnessBanner } from '../common/PosFreshnessBanner';

interface PurchaseSuggestionsPanelProps {
  branchId: string;
  canCreatePo: boolean;
  canViewCost?: boolean;
  onPoCreated?: (poNumber: string) => void;
}

export function PurchaseSuggestionsPanel({
  branchId,
  canCreatePo,
  canViewCost = true,
  onPoCreated,
}: PurchaseSuggestionsPanelProps) {
  const [responseMeta, setResponseMeta] = useState<PurchaseSuggestionsResponse | null>(null);
  const [suggestions, setSuggestions] = useState<PurchaseSuggestionRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [creatingKey, setCreatingKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loadSuggestions = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchPurchaseSuggestionsApi(branchId);
      setResponseMeta(res);
      setSuggestions(res.items);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to load purchase suggestions.'
      );
    } finally {
      setLoading(false);
    }
  }, [branchId]);

  useEffect(() => {
    loadSuggestions();
  }, [loadSuggestions]);

  const handleCreateDraftPo = async (sug: PurchaseSuggestionRecord) => {
    const key = `${sug.branch_id}-${sug.product_id}`;
    setCreatingKey(key);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await createPurchaseOrderV2Api({
        supplier_id: sug.preferred_supplier_id,
        supplier: sug.preferred_supplier_name ?? 'Preferred Vendor',
        branch_id: sug.branch_id,
        source: 'Suggestion',
        submit_for_approval: true,
        items: [
          {
            product_id: sug.product_id,
            sku: sug.sku,
            product_name: sug.product_name,
            ordered_quantity: sug.suggested_order_qty,
            ...(canViewCost ? { unit_cost: sug.unit_cost } : {}),
            tax_percentage: 12,
            discount_amount: 0,
          },
        ],
      });
      setSuccessMsg(
        `Created ${created.po_number} (${created.status}) for ${sug.sku} at ${sug.branch_code}.`
      );
      await loadSuggestions();
      if (onPoCreated) onPoCreated(created.po_number);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to create PO.');
    } finally {
      setCreatingKey(null);
    }
  };

  const actionableCount =
    responseMeta?.actionable_count ??
    suggestions.filter((s) => !s.is_paused_stale_pos && s.suggested_order_qty > 0).length;
  const pausedCount =
    responseMeta?.paused_stale_count ??
    suggestions.filter((s) => s.is_paused_stale_pos || s.suggested_order_qty <= 0).length;

  return (
    <div className="space-y-3">
      {responseMeta && (
        <PosFreshnessBanner
          title="Demand-Based Purchase Suggestions"
          isStaleData={responseMeta.is_stale_data}
          anyBranchStale={responseMeta.any_branch_stale}
          anyBranchMissingHistory={responseMeta.any_branch_missing_history}
          dataLagDays={responseMeta.data_lag_days ?? null}
          staleDataWarning={responseMeta.stale_data_warning ?? null}
          branchFreshness={responseMeta.branch_freshness ?? []}
          staleBranchCount={responseMeta.stale_branch_count ?? 0}
          missingHistoryBranchCount={responseMeta.missing_history_branch_count ?? 0}
          activeBranchCount={responseMeta.active_branch_count ?? 0}
        />
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {successMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      <section className="rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Replenishment &amp; Purchase Suggestions
            </h2>
            <p className="text-xs text-slate-500">
              Calculated from branch stock, incoming on-order POs, 30-day sales velocity, and supplier lead time
            </p>
          </div>
          <span className="text-xs font-medium text-slate-500 tabular-nums">
            {actionableCount} actionable
            {pausedCount > 0 ? ` · ${pausedCount} paused (stale POS)` : ''}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-4 py-2.5">Product &amp; Branch</th>
                <th className="px-3 py-2.5 text-right">Stock / On Order</th>
                <th className="px-3 py-2.5 text-right">Min / Reorder</th>
                <th className="px-3 py-2.5 text-right">30d Velocity</th>
                <th className="px-3 py-2.5 text-right">Suggested Qty</th>
                <th className="px-3 py-2.5">Preferred Supplier</th>
                <th className="px-3 py-2.5">Basis &amp; Reason</th>
                <th className="px-4 py-2.5 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                      Analyzing inventory, incoming POs, and sales velocity...
                    </span>
                  </td>
                </tr>
              ) : suggestions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    All SKUs in this scope are covered by current stock or incoming purchase orders.
                  </td>
                </tr>
              ) : (
                suggestions.map((sug) => {
                  const key = `${sug.branch_id}-${sug.product_id}`;
                  const isCreating = creatingKey === key;
                  const isPaused = Boolean(
                    sug.is_paused_stale_pos ||
                      sug.actionable === false ||
                      sug.suggested_order_qty <= 0
                  );
                  return (
                    <tr key={key} className="hover:bg-slate-50/70">
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-slate-900">{sug.product_name}</div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          <span className="font-mono">{sug.sku}</span> · {sug.branch_code}{' '}
                          {sug.branch_name}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-semibold text-slate-900">
                          {sug.current_stock} {sug.unit_of_measurement}
                        </div>
                        <div className="text-[10px] text-slate-500">
                          +{sug.incoming_stock} PO
                          {(sug.in_transit_transfer_qty ?? 0) > 0 &&
                            ` · +${sug.in_transit_transfer_qty} transit`}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right text-[11px] text-slate-600 tabular-nums">
                        <div>
                          Safety {sug.safety_stock ?? sug.minimum_stock_level} / ROP{' '}
                          {sug.reorder_point ?? sug.reorder_level}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          Min {sug.minimum_stock_level} · {sug.safety_stock_method ?? 'policy'}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-medium text-slate-800">
                          {sug.daily_velocity}/day
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {sug.sales_30d_units} in 30d
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        {isPaused ? (
                          <div>
                            <div className="font-semibold text-amber-800">0</div>
                            <div className="text-[10px] text-amber-700">Paused (Stale POS)</div>
                          </div>
                        ) : (
                          <>
                            <div className="font-semibold text-blue-700">
                              +{formatNumber(sug.suggested_order_qty)}
                            </div>
                            {canViewCost && sug.estimated_purchase_cost !== null && (
                              <div className="text-[10px] text-slate-500">
                                {formatCurrencyExact(sug.estimated_purchase_cost)}
                              </div>
                            )}
                          </>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-slate-700">
                        <div>{sug.preferred_supplier_name ?? 'No preferred vendor'}</div>
                        <div className="text-[10px] text-slate-400">
                          Lead time: {sug.lead_time_days}d (
                          {sug.lead_time_source === 'historical_po_receipts'
                            ? 'PO history'
                            : sug.lead_time_source === 'supplier_configured_fallback'
                              ? 'supplier config'
                              : 'fallback'}
                          )
                        </div>
                      </td>
                      <td className="px-3 py-2.5 max-w-[260px]">
                        <div className="flex flex-wrap items-center gap-1">
                          <span
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              sug.basis_type === 'demand_forecast'
                                ? 'bg-blue-50 text-blue-700'
                                : 'bg-amber-50 text-amber-800'
                            }`}
                          >
                            {sug.basis_type === 'reorder_level_fallback' && (
                              <Info className="h-2.5 w-2.5" />
                            )}
                            {sug.basis_type === 'demand_forecast'
                              ? 'Demand Forecast'
                              : 'Basic Reorder Level'}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              sug.severity === 'Critical'
                                ? 'bg-rose-50 text-rose-700'
                                : 'bg-amber-50 text-amber-700'
                            }`}
                          >
                            {sug.severity}
                          </span>
                          {isPaused && (
                            <span className="inline-flex items-center gap-1 rounded border border-amber-300 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                              <PauseCircle className="h-2.5 w-2.5" />
                              Paused (Stale POS)
                            </span>
                          )}
                        </div>
                        <p className="mt-1 text-[11px] text-slate-500">{sug.reason}</p>
                        {typeof sug.calculation_breakdown?.formula === 'string' && (
                          <p className="mt-1 font-mono text-[10px] text-slate-600">
                            {sug.calculation_breakdown.formula}
                          </p>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        {canCreatePo &&
                          (isPaused ? (
                            <span
                              title="Demand-based orders are paused until POS sales sync for this branch"
                              className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-800"
                            >
                              <PauseCircle className="h-3 w-3" />
                              Paused (Stale POS)
                            </span>
                          ) : (
                            <button
                              type="button"
                              disabled={isCreating}
                              onClick={() => handleCreateDraftPo(sug)}
                              className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 disabled:opacity-60"
                            >
                              {isCreating ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <PackagePlus className="h-3 w-3" />
                              )}
                              Order +{sug.suggested_order_qty}
                            </button>
                          ))}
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
