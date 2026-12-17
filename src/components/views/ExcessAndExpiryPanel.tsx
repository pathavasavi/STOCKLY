import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowRightLeft,
  Clock,
  Loader2,
  PackageCheck,
  Plus,
  Trash2,
} from 'lucide-react';
import type { AuthenticatedUser } from '../../types/auth';
import type { ExcessInventoryResponse } from '../../types/forecasting';
import type { ExpiryAlertsResponse, ProductRecord } from '../../types/inventory';
import type { Branch } from '../../types/retail';
import {
  ApiError,
  createInventoryBatchApi,
  disposeInventoryBatchApi,
  fetchExcessInventoryApi,
  fetchExpiryAlertsApi,
  fetchProductsApi,
} from '../../services/api';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';

interface ExcessInventoryPanelProps {
  branchId: string;
  canViewCost: boolean;
}

export function ExcessInventoryPanel({ branchId, canViewCost }: ExcessInventoryPanelProps) {
  const [data, setData] = useState<ExcessInventoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchExcessInventoryApi(branchId);
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load excess inventory.');
    } finally {
      setLoading(false);
    }
  }, [branchId]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white py-12 text-xs text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
        Analyzing inventory holding cover and cross-branch transfer opportunities...
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {data && (
        <section className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Excess Inventory Detection &amp; Transfer Opportunities
              </h2>
              <p className="text-xs text-slate-500">
                Items holding more than {data.excess_threshold_days} days of forecasted demand cover
              </p>
            </div>
            <div className="flex items-center gap-3 text-xs tabular-nums">
              <span className="rounded-md bg-amber-50 px-2.5 py-1 font-medium text-amber-800">
                {data.total_excess_items} overstocked rows · {formatNumber(data.total_excess_units)} excess units
              </span>
              {canViewCost && data.total_excess_value !== null && (
                <span className="font-semibold text-slate-900">
                  Holding Value: {formatCurrencyExact(data.total_excess_value)}
                </span>
              )}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] border-collapse text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-2.5">Product &amp; Branch</th>
                  <th className="px-3 py-2.5 text-right">Stock (+Incoming)</th>
                  <th className="px-3 py-2.5 text-right">30d Demand</th>
                  <th className="px-3 py-2.5 text-right">Excess Qty</th>
                  <th className="px-3 py-2.5">Holding Risk</th>
                  <th className="px-4 py-2.5">Transfer Opportunities</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {data.items.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                      No excess inventory detected above the {data.excess_threshold_days}-day threshold.
                    </td>
                  </tr>
                ) : (
                  data.items.map((item) => (
                    <tr key={`${item.branch_id}-${item.product_id}`} className="hover:bg-slate-50/70">
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-slate-900">{item.product_name}</div>
                        <div className="text-[11px] text-slate-500">
                          <span className="font-mono">{item.sku}</span> · {item.branch_name} ({item.branch_code})
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-semibold text-slate-900">
                          {item.current_stock} {item.unit_of_measurement}
                        </div>
                        {(item.incoming_po_qty > 0 || item.in_transit_transfer_qty > 0) && (
                          <div className="text-[10px] text-slate-500">
                            +{item.incoming_po_qty} PO · +{item.in_transit_transfer_qty} transit
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">
                        <div>{item.expected_30d_demand} units</div>
                        <div className="text-[10px] text-slate-500">
                          {item.days_of_cover !== null ? `${item.days_of_cover}d cover` : 'Slow / 0/day'}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-semibold text-amber-700">
                          +{formatNumber(item.excess_quantity)}
                        </div>
                        {canViewCost && item.excess_value !== null && (
                          <div className="text-[10px] text-slate-500">
                            {formatCurrencyExact(item.excess_value)}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`inline-block rounded px-2 py-0.5 text-[10px] font-semibold ${
                            item.holding_risk === 'High'
                              ? 'bg-rose-50 text-rose-700'
                              : item.holding_risk === 'Medium'
                                ? 'bg-amber-50 text-amber-800'
                                : 'bg-slate-100 text-slate-700'
                          }`}
                        >
                          {item.holding_risk}
                        </span>
                        <div className="mt-1 max-w-[220px] text-[10px] text-slate-500">{item.reason}</div>
                      </td>
                      <td className="px-4 py-2.5">
                        {item.transfer_opportunities.length > 0 ? (
                          <div className="space-y-1">
                            {item.transfer_opportunities.map((opp) => (
                              <div
                                key={opp.to_branch_id}
                                className="flex items-center gap-1.5 rounded bg-indigo-50 px-2 py-1 text-[11px] text-indigo-800"
                              >
                                <ArrowRightLeft className="h-3 w-3 shrink-0" />
                                <span>
                                  Move <strong>{opp.suggested_transfer_qty}</strong> to{' '}
                                  <strong>{opp.to_branch_name}</strong> (stock {opp.to_branch_current_stock} vs ROP{' '}
                                  {opp.to_branch_reorder_point})
                                </span>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <span className="text-[11px] text-slate-400">No deficit branch found</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

interface ExpiryAlertsPanelProps {
  currentUser: AuthenticatedUser;
  branches: Branch[];
  selectedBranchId: string;
}

export function ExpiryAlertsPanel({
  currentUser,
  branches,
  selectedBranchId,
}: ExpiryAlertsPanelProps) {
  const canManageBatches = currentUser.permissions.includes('batches:manage');
  const [data, setData] = useState<ExpiryAlertsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [onlyAlerts, setOnlyAlerts] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Add Batch Modal state
  const [showAddModal, setShowAddModal] = useState(false);
  const [products, setProducts] = useState<ProductRecord[]>([]);
  const [batchBranchId, setBatchBranchId] = useState(
    currentUser.branch_id ?? (selectedBranchId !== 'all' ? selectedBranchId : branches[0]?.id ?? '')
  );
  const [batchProductId, setBatchProductId] = useState<number | ''>('');
  const [batchNumber, setBatchNumber] = useState('');
  const [batchQty, setBatchQty] = useState(10);
  const [expiryDate, setExpiryDate] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchExpiryAlertsApi({
        branch_id: currentUser.branch_id ?? selectedBranchId,
        only_alerts: onlyAlerts,
      });
      setData(res);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load batch expiry alerts.');
    } finally {
      setLoading(false);
    }
  }, [currentUser.branch_id, selectedBranchId, onlyAlerts]);

  useEffect(() => {
    load();
  }, [load]);

  const openAddBatch = async () => {
    setShowAddModal(true);
    if (products.length === 0) {
      try {
        const res = await fetchProductsApi({
          branch_id: currentUser.branch_id ?? selectedBranchId,
          status: 'active',
          page: 1,
          page_size: 100,
        });
        setProducts(res.items);
        if (res.items[0]) setBatchProductId(res.items[0].id);
      } catch {
        // ignore
      }
    }
  };

  const handleCreateBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!batchBranchId || !batchProductId || !batchNumber.trim()) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await createInventoryBatchApi({
        branch_id: batchBranchId,
        product_id: Number(batchProductId),
        batch_number: batchNumber.trim(),
        quantity_remaining: batchQty,
        expiry_date: expiryDate || null,
        notes: notes.trim() || undefined,
      });
      setShowAddModal(false);
      setBatchNumber('');
      setExpiryDate('');
      setNotes('');
      setSuccessMsg('Inventory batch recorded successfully.');
      await load();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to record batch.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDispose = async (batchId: number, lot: string) => {
    setErrorMsg(null);
    try {
      await disposeInventoryBatchApi(batchId, 'Disposed via Expiry Management');
      setSuccessMsg(`Batch ${lot} marked as disposed and removed from active alerts.`);
      await load();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to dispose batch.');
    }
  };

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {errorMsg}
        </div>
      )}
      {successMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          {successMsg}
        </div>
      )}

      {data && (
        <section className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Batch-Level Expiry Tracking &amp; Alerts
              </h2>
              <p className="text-xs text-slate-500">
                Critical ≤ {data.critical_days}d · Warning ≤ {data.warning_days}d. Expiry dates are shown strictly from recorded lots (never fabricated).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={onlyAlerts}
                  onChange={(e) => setOnlyAlerts(e.target.checked)}
                />
                Alert lots only
              </label>
              {canManageBatches && (
                <button
                  type="button"
                  onClick={openAddBatch}
                  className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Record Batch
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 border-b border-slate-200 bg-slate-50/50 px-4 py-3 sm:grid-cols-4 text-xs">
            <div>
              <span className="text-slate-500">Expired</span>
              <p className="text-base font-bold text-rose-700 tabular-nums">{data.expired_count}</p>
            </div>
            <div>
              <span className="text-slate-500">Expiring Soon (≤ {data.critical_days}d)</span>
              <p className="text-base font-bold text-amber-700 tabular-nums">{data.expiring_soon_count}</p>
            </div>
            <div>
              <span className="text-slate-500">Approaching (≤ {data.warning_days}d)</span>
              <p className="text-base font-bold text-blue-700 tabular-nums">{data.approaching_expiry_count}</p>
            </div>
            <div>
              <span className="text-slate-500">Tracked Active Lots</span>
              <p className="text-base font-bold text-slate-900 tabular-nums">{data.total_tracked_batches}</p>
            </div>
          </div>

          <div className="overflow-x-auto">
            {loading ? (
              <div className="py-10 text-center text-xs text-slate-500">Loading batches...</div>
            ) : (
              <table className="w-full min-w-[820px] border-collapse text-left">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    <th className="px-4 py-2.5">Batch / Lot</th>
                    <th className="px-3 py-2.5">Product &amp; Branch</th>
                    <th className="px-3 py-2.5 text-right">Qty Remaining</th>
                    <th className="px-3 py-2.5">Expiry Date</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-4 py-2.5 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {data.items.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                        No batch records match the selected filter.
                      </td>
                    </tr>
                  ) : (
                    data.items.map((b) => (
                      <tr key={b.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                          {b.batch_number}
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="font-medium text-slate-900">{b.product_name}</div>
                          <div className="text-[11px] text-slate-500">
                            {b.sku} · {b.branch_name}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-right font-semibold tabular-nums">
                          {b.quantity_remaining} {b.unit_of_measurement}
                        </td>
                        <td className="px-3 py-2.5 tabular-nums text-slate-700">
                          {b.expiry_date ? (
                            <span>
                              {b.expiry_date}{' '}
                              {b.days_until_expiry !== null && (
                                <span className="text-[11px] text-slate-500">
                                  ({b.days_until_expiry < 0 ? `${Math.abs(b.days_until_expiry)}d ago` : `in ${b.days_until_expiry}d`})
                                </span>
                              )}
                            </span>
                          ) : (
                            <span className="text-slate-400">Not recorded</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold ${
                              b.expiry_status === 'Expired'
                                ? 'bg-rose-50 text-rose-700'
                                : b.expiry_status === 'Expiring Soon'
                                  ? 'bg-amber-50 text-amber-800'
                                  : b.expiry_status === 'Approaching Expiry'
                                    ? 'bg-blue-50 text-blue-700'
                                    : b.expiry_status === 'Healthy'
                                      ? 'bg-emerald-50 text-emerald-700'
                                      : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            {b.expiry_status === 'Healthy' ? (
                              <PackageCheck className="h-3 w-3" />
                            ) : (
                              <Clock className="h-3 w-3" />
                            )}
                            {b.expiry_status}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          {canManageBatches && b.status === 'active' ? (
                            <button
                              type="button"
                              onClick={() => handleDispose(b.id, b.batch_number)}
                              className="inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                            >
                              <Trash2 className="h-3 w-3" />
                              Dispose
                            </button>
                          ) : (
                            <span className="text-[11px] uppercase text-slate-400">{b.status}</span>
                          )}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}
          </div>
        </section>
      )}

      {showAddModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
          role="dialog"
          aria-modal="true"
        >
          <form
            onSubmit={handleCreateBatch}
            className="w-full max-w-md space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xl"
          >
            <h3 className="text-sm font-semibold text-slate-900">Record Inventory Batch / Lot</h3>
            {!currentUser.branch_id && (
              <div>
                <label className="block text-xs font-medium text-slate-700">Branch</label>
                <select
                  value={batchBranchId}
                  onChange={(e) => setBatchBranchId(e.target.value)}
                  className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
                  required
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label className="block text-xs font-medium text-slate-700">Product</label>
              <select
                value={batchProductId}
                onChange={(e) => setBatchProductId(Number(e.target.value))}
                className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
                required
              >
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.sku})
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-700">Batch / Lot #</label>
                <input
                  type="text"
                  value={batchNumber}
                  onChange={(e) => setBatchNumber(e.target.value)}
                  placeholder="LOT-2026-01"
                  className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Quantity</label>
                <input
                  type="number"
                  min={1}
                  value={batchQty}
                  onChange={(e) => setBatchQty(Number(e.target.value) || 1)}
                  className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
                  required
                />
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Expiry Date (leave blank if non-perishable)
              </label>
              <input
                type="date"
                value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)}
                className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">Notes (optional)</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Supplier lot or storage notes"
                className="mt-1 h-8 w-full rounded-md border border-slate-200 px-2 text-xs"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAddModal(false)}
                className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="rounded-md bg-blue-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                {submitting ? 'Saving...' : 'Save Batch'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
