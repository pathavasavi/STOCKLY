import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Ban,
  Check,
  CheckCircle2,
  Clock,
  Eye,
  Loader2,
  PackageCheck,
  Plus,
  RefreshCw,
  Search,
  Send,
  Trash2,
  Truck,
  X,
} from 'lucide-react';
import type { AuthenticatedUser } from '../../types/auth';
import type {
  StockTransferBranchOption,
  StockTransferRecord,
  StockTransferSourceProduct,
  StockTransferStatus,
} from '../../types/retail';
import {
  ApiError,
  approveStockTransferApi,
  cancelStockTransferApi,
  createStockTransferApi,
  dispatchStockTransferApi,
  fetchStockTransfersApi,
  fetchTransferBranchesApi,
  fetchTransferSourceStockApi,
  receiveStockTransferApi,
  rejectStockTransferApi,
  submitStockTransferApi,
} from '../../services/api';

interface StockTransfersViewProps {
  currentUser: AuthenticatedUser;
  selectedBranchId: string;
  globalSearch?: string;
  onTransferUpdated?: () => void;
}

const STATUS_BADGE_STYLES: Record<StockTransferStatus, string> = {
  Suggested: 'bg-slate-100 text-slate-700 border-slate-200',
  Draft: 'bg-slate-100 text-slate-700 border-slate-200',
  Submitted: 'bg-amber-50 text-amber-700 border-amber-200',
  Approved: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  Rejected: 'bg-rose-50 text-rose-700 border-rose-200',
  Dispatched: 'bg-violet-50 text-violet-700 border-violet-200',
  'Partially Received': 'bg-sky-50 text-sky-700 border-sky-200',
  Received: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  Cancelled: 'bg-slate-100 text-slate-500 border-slate-200',
};

const PRIORITY_STYLES: Record<'High' | 'Medium' | 'Low', string> = {
  High: 'bg-rose-50 text-rose-700',
  Medium: 'bg-amber-50 text-amber-700',
  Low: 'bg-slate-100 text-slate-600',
};

function formatTs(ts: string | null): string {
  if (!ts) return '—';
  try {
    return new Date(ts).toLocaleString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return ts;
  }
}

export function StockTransfersView({
  currentUser,
  selectedBranchId,
  globalSearch = '',
  onTransferUpdated,
}: StockTransfersViewProps) {
  const [transfers, setTransfers] = useState<StockTransferRecord[]>([]);
  const [branchOptions, setBranchOptions] = useState<StockTransferBranchOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [actionBanner, setActionBanner] = useState<{
    type: 'success' | 'error';
    message: string;
  } | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>('All');
  const [searchQuery, setSearchQuery] = useState(globalSearch);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Modals
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [detailTransfer, setDetailTransfer] = useState<StockTransferRecord | null>(null);
  const [rejectTarget, setRejectTarget] = useState<StockTransferRecord | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [cancelTarget, setCancelTarget] = useState<StockTransferRecord | null>(null);
  const [cancelReason, setCancelReason] = useState('');
  const [receiveTarget, setReceiveTarget] = useState<StockTransferRecord | null>(null);
  const [receiveQtys, setReceiveQtys] = useState<Record<number, number>>({});
  const [receiveNotes, setReceiveNotes] = useState('');

  useEffect(() => {
    setSearchQuery(globalSearch);
  }, [globalSearch]);

  const isOwner = currentUser.role === 'owner_admin';
  const canManage = currentUser.permissions.includes('stock_transfers:manage');
  const canApprove = currentUser.permissions.includes('stock_transfers:approve');
  const effectiveBranchId = currentUser.branch_id ?? selectedBranchId;

  const loadData = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [trRes, brOpts] = await Promise.all([
        fetchStockTransfersApi(effectiveBranchId),
        fetchTransferBranchesApi(),
      ]);
      setTransfers(trRes.items);
      setBranchOptions(brOpts);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : 'Unable to load stock transfers from backend.'
      );
    } finally {
      setLoading(false);
    }
  }, [effectiveBranchId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const filteredTransfers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return transfers.filter((tr) => {
      const matchesStatus = statusFilter === 'All' || tr.status === statusFilter;
      const matchesSearch =
        !q ||
        tr.transferNumber.toLowerCase().includes(q) ||
        tr.sku.toLowerCase().includes(q) ||
        tr.productName.toLowerCase().includes(q) ||
        tr.fromBranchName.toLowerCase().includes(q) ||
        tr.toBranchName.toLowerCase().includes(q) ||
        tr.items.some(
          (i) =>
            i.sku.toLowerCase().includes(q) || i.productName.toLowerCase().includes(q)
        );
      return matchesStatus && matchesSearch;
    });
  }, [transfers, statusFilter, searchQuery]);

  const kpiCounts = useMemo(() => {
    const pendingReview = transfers.filter((t) =>
      ['Draft', 'Suggested', 'Submitted'].includes(t.status)
    ).length;
    const readyDispatch = transfers.filter((t) => t.status === 'Approved').length;
    const inTransit = transfers.filter((t) =>
      ['Dispatched', 'Partially Received'].includes(t.status)
    ).length;
    const completed = transfers.filter((t) => t.status === 'Received').length;
    const invalidCount = transfers.filter((t) => t.isInvalid).length;
    return { pendingReview, readyDispatch, inTransit, completed, invalidCount };
  }, [transfers]);

  const runAction = async (
    transferId: string,
    fn: () => Promise<StockTransferRecord>,
    successText: (updated: StockTransferRecord) => string
  ) => {
    setBusyId(transferId);
    setActionBanner(null);
    try {
      const updated = await fn();
      setTransfers((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      if (detailTransfer?.id === updated.id) {
        setDetailTransfer(updated);
      }
      setActionBanner({ type: 'success', message: successText(updated) });
      if (onTransferUpdated) onTransferUpdated();
    } catch (err) {
      setActionBanner({
        type: 'error',
        message: err instanceof ApiError ? err.message : 'Transfer action failed.',
      });
    } finally {
      setBusyId(null);
    }
  };

  const openReceiveModal = (tr: StockTransferRecord) => {
    const defaults: Record<number, number> = {};
    for (const it of tr.items) {
      defaults[it.id] = it.remainingToReceiveQty;
    }
    setReceiveQtys(defaults);
    setReceiveNotes('');
    setReceiveTarget(tr);
  };

  return (
    <div className="space-y-4">
      {/* Header & Summary */}
      <div className="rounded-2xl border border-[#E4E7F2] bg-white p-4 shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#0B1020]">
              Inter-Branch Stock Transfers
            </h2>
            <p className="text-xs text-[#7C849E]">
              Create, approve, dispatch, and receive inventory transfers across active workspace branches
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={loadData}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4E7F2] bg-white px-3 py-2 text-xs font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
            >
              <RefreshCw className="h-3.5 w-3.5 text-[#7C849E]" />
              Refresh
            </button>
            {canManage && branchOptions.length >= 2 && (
              <button
                type="button"
                onClick={() => setShowCreateModal(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-[#5746DB]"
              >
                <Plus className="h-3.5 w-3.5" />
                Create Transfer
              </button>
            )}
          </div>
        </div>

        {/* Summary KPI Strip */}
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div className="rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 px-3 py-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Draft / Submitted
            </p>
            <p className="mt-1 text-lg font-semibold text-[#0B1020] tabular-nums">
              {kpiCounts.pendingReview}
            </p>
          </div>
          <div className="rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 px-3 py-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Ready to Dispatch
            </p>
            <p className="mt-1 text-lg font-semibold text-indigo-700 tabular-nums">
              {kpiCounts.readyDispatch}
            </p>
          </div>
          <div className="rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 px-3 py-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
              In Transit
            </p>
            <p className="mt-1 text-lg font-semibold text-[#6655E8] tabular-nums">
              {kpiCounts.inTransit}
            </p>
          </div>
          <div className="rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 px-3 py-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Completed Receipts
            </p>
            <p className="mt-1 text-lg font-semibold text-emerald-700 tabular-nums">
              {kpiCounts.completed}
            </p>
          </div>
          <div className="rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 px-3 py-2.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
              Flagged Invalid
            </p>
            <p
              className={`mt-1 text-lg font-semibold tabular-nums ${
                kpiCounts.invalidCount > 0 ? 'text-amber-700' : 'text-[#0B1020]'
              }`}
            >
              {kpiCounts.invalidCount}
            </p>
          </div>
        </div>
      </div>

      {actionBanner && (
        <div
          role={actionBanner.type === 'error' ? 'alert' : 'status'}
          className={`flex items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-xs ${
            actionBanner.type === 'error'
              ? 'border-rose-200 bg-rose-50 text-rose-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {actionBanner.type === 'error' ? (
              <AlertCircle className="h-4 w-4 shrink-0" />
            ) : (
              <CheckCircle2 className="h-4 w-4 shrink-0" />
            )}
            <span>{actionBanner.message}</span>
          </div>
          <button
            type="button"
            onClick={() => setActionBanner(null)}
            className="font-medium underline hover:no-underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={loadData}
            className="rounded-lg border border-rose-300 bg-white px-2.5 py-1 font-semibold text-rose-700 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      )}

      {/* Main Transfers Card */}
      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)] overflow-hidden">
        {/* Search & Status Filters */}
        <div className="flex flex-col gap-3 border-b border-[#ECEEF6] px-4 py-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              'All',
              'Draft',
              'Submitted',
              'Approved',
              'Dispatched',
              'Partially Received',
              'Received',
              'Rejected',
              'Cancelled',
              'Suggested',
            ].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  statusFilter === st
                    ? 'bg-[#6655E8] text-white'
                    : 'bg-[#F5F6FC] text-[#7C849E] hover:text-[#0B1020]'
                }`}
              >
                {st}
              </button>
            ))}
          </div>

          <div className="relative">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#7C849E]"
              aria-hidden="true"
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search transfer #, SKU, branch..."
              aria-label="Search stock transfers"
              className="h-8 w-full sm:w-64 rounded-lg border border-[#E4E7F2] bg-[#F5F6FC]/70 pl-8 pr-3 text-xs text-[#0B1020] placeholder:text-[#7C849E] focus:border-[#6655E8] focus:bg-white focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[960px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#ECEEF6] bg-[#F5F6FC]/70 text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                <th className="px-4 py-2.5">Transfer &amp; Created</th>
                <th className="px-3 py-2.5">Route</th>
                <th className="px-3 py-2.5">Products &amp; Quantities</th>
                <th className="px-3 py-2.5">Status &amp; Timeline</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ECEEF6] text-xs">
              {loading ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-[#7C849E]">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
                      Loading stock transfers...
                    </span>
                  </td>
                </tr>
              ) : filteredTransfers.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-[#7C849E]">
                    No stock transfers match the active branch or status filter.
                  </td>
                </tr>
              ) : (
                filteredTransfers.map((tr) => {
                  const isBusy = busyId === tr.id;
                  const canDispatchThis =
                    canManage &&
                    !tr.isInvalid &&
                    tr.status === 'Approved' &&
                    (isOwner || currentUser.branch_id === tr.fromBranchId);
                  const canReceiveThis =
                    canManage &&
                    !tr.isInvalid &&
                    (tr.status === 'Dispatched' || tr.status === 'Partially Received') &&
                    (isOwner || currentUser.branch_id === tr.toBranchId);
                  const canCancelThis =
                    canManage &&
                    ['Suggested', 'Draft', 'Submitted', 'Approved'].includes(tr.status);

                  return (
                    <tr key={tr.id} className="hover:bg-[#F5F6FC]/60">
                      <td className="px-4 py-3 align-top">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-xs font-semibold text-[#0B1020]">
                            {tr.transferNumber}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${PRIORITY_STYLES[tr.priority]}`}
                          >
                            {tr.priority}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center gap-1 text-[11px] text-[#7C849E]">
                          <Clock className="h-3 w-3 shrink-0" />
                          <span>{formatTs(tr.createdAt)}</span>
                        </div>
                        {tr.createdByName && (
                          <div className="mt-0.5 text-[11px] text-[#7C849E]">
                            By {tr.createdByName}
                          </div>
                        )}
                      </td>

                      <td className="px-3 py-3 align-top">
                        <div className="flex items-center gap-1.5 font-medium text-[#0B1020]">
                          <span>{tr.fromBranchName}</span>
                          <ArrowRight className="h-3.5 w-3.5 text-[#6655E8]" />
                          <span>{tr.toBranchName}</span>
                        </div>
                        <div className="mt-1 text-[11px] text-[#7C849E]">
                          Est. {tr.estimatedTransitDays}d transit
                        </div>
                        {tr.impactNote && (
                          <p className="mt-0.5 max-w-[240px] truncate text-[11px] text-[#7C849E]">
                            {tr.impactNote}
                          </p>
                        )}
                      </td>

                      <td className="px-3 py-3 align-top">
                        <div className="font-medium text-[#0B1020]">{tr.productName}</div>
                        <div className="mt-0.5 font-mono text-[11px] text-[#7C849E]">
                          {tr.sku}
                        </div>
                        <div className="mt-1 text-[11px] text-[#0B1020] tabular-nums">
                          Req: <span className="font-semibold">{tr.transferQty}</span>
                          {tr.dispatchedQty > 0 && (
                            <>
                              {' '}
                              · Disp: <span className="font-semibold">{tr.dispatchedQty}</span>
                            </>
                          )}
                          {tr.receivedQty > 0 && (
                            <>
                              {' '}
                              · Recv:{' '}
                              <span className="font-semibold text-emerald-700">
                                {tr.receivedQty}
                              </span>
                            </>
                          )}
                        </div>
                        {tr.isInvalid && (
                          <div className="mt-1.5 inline-flex items-start gap-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[10px] font-medium text-amber-800 max-w-[280px]">
                            <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0 text-amber-600" />
                            <span>
                              {tr.validationError ||
                                'Invalid product SKU — requires manual review.'}
                            </span>
                          </div>
                        )}
                      </td>

                      <td className="px-3 py-3 align-top">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGE_STYLES[tr.status]}`}
                        >
                          {tr.status}
                        </span>
                        <div className="mt-1 space-y-0.5 text-[10px] text-[#7C849E]">
                          {tr.submittedAt && <div>Submitted: {formatTs(tr.submittedAt)}</div>}
                          {tr.approvedAt && <div>Approved: {formatTs(tr.approvedAt)}</div>}
                          {tr.dispatchedAt && (
                            <div>Dispatched: {formatTs(tr.dispatchedAt)}</div>
                          )}
                          {tr.receivedAt && <div>Received: {formatTs(tr.receivedAt)}</div>}
                          {tr.rejectedAt && (
                            <div className="text-rose-600">
                              Rejected: {tr.rejectionReason || formatTs(tr.rejectedAt)}
                            </div>
                          )}
                          {tr.cancelledAt && (
                            <div>
                              Cancelled:{' '}
                              {tr.cancellationReason || formatTs(tr.cancelledAt)}
                            </div>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3 align-top text-right">
                        <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                          <button
                            type="button"
                            onClick={() => setDetailTransfer(tr)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#E4E7F2] bg-white px-2 py-1 text-[11px] font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
                          >
                            <Eye className="h-3 w-3 text-[#7C849E]" />
                            Details
                          </button>

                          {!tr.isInvalid &&
                            (tr.status === 'Draft' || tr.status === 'Suggested') &&
                            canManage && (
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  runAction(
                                    tr.id,
                                    () => submitStockTransferApi(tr.id),
                                    (u) => `Submitted ${u.transferNumber} for approval.`
                                  )
                                }
                                className="inline-flex items-center gap-1 rounded-lg bg-[#6655E8] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-50"
                              >
                                <Send className="h-3 w-3" />
                                Submit
                              </button>
                            )}

                          {!tr.isInvalid && tr.status === 'Submitted' && canApprove && (
                            <>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() =>
                                  runAction(
                                    tr.id,
                                    () => approveStockTransferApi(tr.id),
                                    (u) => `Approved ${u.transferNumber}. Ready for dispatch.`
                                  )
                                }
                                className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                              >
                                <Check className="h-3 w-3" />
                                Approve
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => {
                                  setRejectReason('');
                                  setRejectTarget(tr);
                                }}
                                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                              >
                                <X className="h-3 w-3" />
                                Reject
                              </button>
                            </>
                          )}

                          {canDispatchThis && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() =>
                                runAction(
                                  tr.id,
                                  () => dispatchStockTransferApi(tr.id),
                                  (u) =>
                                    `Dispatched ${u.transferNumber}. Deducted ${u.dispatchedQty} units from ${u.fromBranchName}.`
                                )
                              }
                              className="inline-flex items-center gap-1 rounded-lg bg-[#6655E8] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#5746DB] disabled:opacity-50"
                            >
                              <Truck className="h-3 w-3" />
                              Dispatch
                            </button>
                          )}

                          {canReceiveThis && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => openReceiveModal(tr)}
                              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                            >
                              <PackageCheck className="h-3 w-3" />
                              Receive
                            </button>
                          )}

                          {canCancelThis && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => {
                                setCancelReason('');
                                setCancelTarget(tr);
                              }}
                              className="inline-flex items-center gap-1 rounded-lg border border-[#E4E7F2] bg-white px-2 py-1 text-[11px] font-medium text-[#7C849E] hover:border-rose-200 hover:text-rose-700 disabled:opacity-50"
                            >
                              <Ban className="h-3 w-3" />
                              Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Create Transfer Modal */}
      {showCreateModal && (
        <CreateTransferModal
          branches={branchOptions}
          userBranchId={currentUser.branch_id}
          isOwner={isOwner}
          onClose={() => setShowCreateModal(false)}
          onCreated={(created) => {
            setShowCreateModal(false);
            setTransfers((prev) => [created, ...prev]);
            setActionBanner({
              type: 'success',
              message: `Created ${created.transferNumber} (${created.status}) from ${created.fromBranchName} to ${created.toBranchName}.`,
            });
            if (onTransferUpdated) onTransferUpdated();
          }}
        />
      )}

      {/* Receive Modal (supports partial or full receiving) */}
      {receiveTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="receive-transfer-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
        >
          <div className="w-full max-w-lg rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between gap-2 border-b border-[#ECEEF6] pb-3">
              <div>
                <h3
                  id="receive-transfer-title"
                  className="text-sm font-semibold text-[#0B1020]"
                >
                  Receive Stock Transfer · {receiveTarget.transferNumber}
                </h3>
                <p className="mt-0.5 text-xs text-[#7C849E]">
                  {receiveTarget.fromBranchName} → {receiveTarget.toBranchName}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setReceiveTarget(null)}
                className="rounded-lg p-1 text-[#7C849E] hover:bg-[#F5F6FC]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-4 max-h-64 overflow-y-auto space-y-2.5">
              {receiveTarget.items.map((it) => {
                const maxRem = it.remainingToReceiveQty;
                const val = receiveQtys[it.id] ?? 0;
                return (
                  <div
                    key={it.id}
                    className="flex items-center justify-between gap-3 rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/50 px-3 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-[#0B1020]">
                        {it.productName}
                      </p>
                      <p className="text-[11px] text-[#7C849E] tabular-nums">
                        <span className="font-mono">{it.sku}</span> · Dispatched:{' '}
                        {it.dispatchedQty} · Received: {it.receivedQty} · Remaining:{' '}
                        <span className="font-semibold text-[#0B1020]">{maxRem}</span>
                      </p>
                    </div>
                    <input
                      type="number"
                      min={0}
                      max={maxRem}
                      value={val}
                      onChange={(e) => {
                        const parsed = Math.max(
                          0,
                          Math.min(maxRem, Number.parseInt(e.target.value || '0', 10) || 0)
                        );
                        setReceiveQtys((prev) => ({ ...prev, [it.id]: parsed }));
                      }}
                      aria-label={`Quantity received for ${it.sku}`}
                      className="h-8 w-20 rounded-lg border border-[#E4E7F2] bg-white px-2 text-right text-xs font-semibold text-[#0B1020] tabular-nums focus:border-[#6655E8] focus:outline-none"
                    />
                  </div>
                );
              })}
            </div>

            <div className="mt-3">
              <label className="block text-[11px] font-medium text-[#7C849E]">
                Receipt Notes (optional)
              </label>
              <input
                type="text"
                value={receiveNotes}
                onChange={(e) => setReceiveNotes(e.target.value)}
                placeholder="e.g., Received intact at backroom bay"
                className="mt-1 h-9 w-full rounded-lg border border-[#E4E7F2] px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
              />
            </div>

            <div className="mt-4 flex justify-end gap-2 border-t border-[#ECEEF6] pt-3">
              <button
                type="button"
                onClick={() => setReceiveTarget(null)}
                className="rounded-xl border border-[#E4E7F2] px-3.5 py-2 text-xs font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={
                  busyId === receiveTarget.id ||
                  Object.values(receiveQtys).reduce((a, b) => a + b, 0) <= 0
                }
                onClick={async () => {
                  const target = receiveTarget;
                  const payloadItems = target.items.map((it) => ({
                    transfer_item_id: it.id,
                    quantity_received: receiveQtys[it.id] ?? 0,
                  }));
                  setReceiveTarget(null);
                  await runAction(
                    target.id,
                    () =>
                      receiveStockTransferApi(target.id, {
                        notes: receiveNotes || undefined,
                        items: payloadItems,
                      }),
                    (u) =>
                      `Recorded receipt for ${u.transferNumber} (${u.status}: ${u.receivedQty}/${u.dispatchedQty} received at ${u.toBranchName}).`
                  );
                }}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <PackageCheck className="h-3.5 w-3.5" />
                Confirm Receipt
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Reject Modal */}
      {rejectTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="reject-transfer-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
        >
          <div className="w-full max-w-md rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-xl">
            <h3 id="reject-transfer-title" className="text-sm font-semibold text-[#0B1020]">
              Reject Transfer · {rejectTarget.transferNumber}
            </h3>
            <p className="mt-1 text-xs text-[#7C849E]">
              Provide a clear reason for rejecting this transfer request.
            </p>
            <textarea
              rows={3}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="e.g., Source branch promotion reserves require existing stock"
              className="mt-3 w-full rounded-xl border border-[#E4E7F2] p-2.5 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRejectTarget(null)}
                className="rounded-xl border border-[#E4E7F2] px-3 py-1.5 text-xs font-medium text-[#0B1020]"
              >
                Back
              </button>
              <button
                type="button"
                disabled={rejectReason.trim().length < 2}
                onClick={async () => {
                  const target = rejectTarget;
                  const reason = rejectReason.trim();
                  setRejectTarget(null);
                  await runAction(
                    target.id,
                    () => rejectStockTransferApi(target.id, reason),
                    (u) => `Rejected ${u.transferNumber}.`
                  );
                }}
                className="rounded-xl bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                Reject Transfer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Cancel Modal */}
      {cancelTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="cancel-transfer-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
        >
          <div className="w-full max-w-md rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-xl">
            <h3 id="cancel-transfer-title" className="text-sm font-semibold text-[#0B1020]">
              Cancel Transfer · {cancelTarget.transferNumber}
            </h3>
            <p className="mt-1 text-xs text-[#7C849E]">
              Transfers can only be cancelled prior to dispatch.
            </p>
            <input
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Cancellation reason (optional)"
              className="mt-3 h-9 w-full rounded-xl border border-[#E4E7F2] px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCancelTarget(null)}
                className="rounded-xl border border-[#E4E7F2] px-3 py-1.5 text-xs font-medium text-[#0B1020]"
              >
                Keep Transfer
              </button>
              <button
                type="button"
                onClick={async () => {
                  const target = cancelTarget;
                  const reason = cancelReason.trim() || undefined;
                  setCancelTarget(null);
                  await runAction(
                    target.id,
                    () => cancelStockTransferApi(target.id, reason),
                    (u) => `Cancelled ${u.transferNumber}.`
                  );
                }}
                className="rounded-xl bg-slate-800 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-900"
              >
                Confirm Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Transfer Details Drawer/Modal */}
      {detailTransfer && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="detail-transfer-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
        >
          <div className="w-full max-w-2xl rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-xl max-h-[90vh] overflow-y-auto">
            <div className="flex items-start justify-between gap-2 border-b border-[#ECEEF6] pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <h3
                    id="detail-transfer-title"
                    className="text-sm font-semibold text-[#0B1020]"
                  >
                    {detailTransfer.transferNumber}
                  </h3>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGE_STYLES[detailTransfer.status]}`}
                  >
                    {detailTransfer.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-[#7C849E]">
                  {detailTransfer.fromBranchName} → {detailTransfer.toBranchName} · Est.{' '}
                  {detailTransfer.estimatedTransitDays}d transit
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailTransfer(null)}
                className="rounded-lg p-1 text-[#7C849E] hover:bg-[#F5F6FC]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {detailTransfer.isInvalid && (
              <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  {detailTransfer.validationError ||
                    'Flagged invalid: referenced SKU missing from workspace catalog.'}
                </span>
              </div>
            )}

            <div className="mt-4">
              <h4 className="text-xs font-semibold text-[#0B1020]">Transfer Line Items</h4>
              <div className="mt-2 overflow-x-auto rounded-xl border border-[#ECEEF6]">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#ECEEF6] bg-[#F5F6FC] text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                      <th className="px-3 py-2">Product &amp; SKU</th>
                      <th className="px-3 py-2 text-right">Requested</th>
                      <th className="px-3 py-2 text-right">Dispatched</th>
                      <th className="px-3 py-2 text-right">Received</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#ECEEF6]">
                    {detailTransfer.items.map((it) => (
                      <tr key={it.id}>
                        <td className="px-3 py-2">
                          <div className="font-medium text-[#0B1020]">{it.productName}</div>
                          <div className="font-mono text-[11px] text-[#7C849E]">
                            {it.sku} · {it.unitOfMeasurement}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right font-semibold tabular-nums">
                          {it.requestedQty}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums">
                          {it.dispatchedQty}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-emerald-700 tabular-nums">
                          {it.receivedQty}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="mt-4 grid grid-cols-1 gap-2 rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/60 p-3 text-[11px] sm:grid-cols-2">
              <div>
                <span className="font-semibold text-[#0B1020]">Created:</span>{' '}
                {formatTs(detailTransfer.createdAt)}
                {detailTransfer.createdByName ? ` (${detailTransfer.createdByName})` : ''}
              </div>
              <div>
                <span className="font-semibold text-[#0B1020]">Submitted:</span>{' '}
                {formatTs(detailTransfer.submittedAt)}
                {detailTransfer.submittedByName
                  ? ` (${detailTransfer.submittedByName})`
                  : ''}
              </div>
              <div>
                <span className="font-semibold text-[#0B1020]">Approved:</span>{' '}
                {formatTs(detailTransfer.approvedAt)}
                {detailTransfer.approvedByName ? ` (${detailTransfer.approvedByName})` : ''}
              </div>
              <div>
                <span className="font-semibold text-[#0B1020]">Dispatched:</span>{' '}
                {formatTs(detailTransfer.dispatchedAt)}
                {detailTransfer.dispatchedByName
                  ? ` (${detailTransfer.dispatchedByName})`
                  : ''}
              </div>
              <div>
                <span className="font-semibold text-[#0B1020]">Received:</span>{' '}
                {formatTs(detailTransfer.receivedAt)}
                {detailTransfer.receivedByName ? ` (${detailTransfer.receivedByName})` : ''}
              </div>
              <div>
                <span className="font-semibold text-[#0B1020]">Updated:</span>{' '}
                {formatTs(detailTransfer.updatedAt)}
              </div>
            </div>

            {(detailTransfer.notes ||
              detailTransfer.receiptNotes ||
              detailTransfer.rejectionReason ||
              detailTransfer.cancellationReason) && (
              <div className="mt-3 space-y-1 text-xs text-[#7C849E]">
                {detailTransfer.notes && (
                  <p>
                    <strong className="text-[#0B1020]">Notes:</strong> {detailTransfer.notes}
                  </p>
                )}
                {detailTransfer.receiptNotes && (
                  <p>
                    <strong className="text-[#0B1020]">Receipt Notes:</strong>{' '}
                    {detailTransfer.receiptNotes}
                  </p>
                )}
                {detailTransfer.rejectionReason && (
                  <p className="text-rose-700">
                    <strong>Rejection Reason:</strong> {detailTransfer.rejectionReason}
                  </p>
                )}
                {detailTransfer.cancellationReason && (
                  <p>
                    <strong className="text-[#0B1020]">Cancellation Reason:</strong>{' '}
                    {detailTransfer.cancellationReason}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

interface SelectedLineItem {
  product: StockTransferSourceProduct;
  requestedQty: number;
}

function CreateTransferModal({
  branches,
  userBranchId,
  isOwner,
  onClose,
  onCreated,
}: {
  branches: StockTransferBranchOption[];
  userBranchId: string | null;
  isOwner: boolean;
  onClose: () => void;
  onCreated: (created: StockTransferRecord) => void;
}) {
  const defaultFrom =
    (!isOwner && userBranchId) || branches[0]?.id || '';
  const defaultTo =
    branches.find((b) => b.id !== defaultFrom)?.id || '';

  const [fromBranchId, setFromBranchId] = useState(defaultFrom);
  const [toBranchId, setToBranchId] = useState(defaultTo);
  const [priority, setPriority] = useState<'High' | 'Medium' | 'Low'>('Medium');
  const [transitDays, setTransitDays] = useState(2);
  const [impactNote, setImpactNote] = useState('');
  const [notes, setNotes] = useState('');

  const [productSearch, setProductSearch] = useState('');
  const [sourceProducts, setSourceProducts] = useState<StockTransferSourceProduct[]>([]);
  const [searching, setSearching] = useState(false);
  const [selectedItems, setSelectedItems] = useState<SelectedLineItem[]>([]);

  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedItems([]);
    if (!fromBranchId) {
      setSourceProducts([]);
      return;
    }
    let active = true;
    setSearching(true);
    fetchTransferSourceStockApi(fromBranchId, productSearch)
      .then((rows) => {
        if (!active) return;
        setSourceProducts(rows);
      })
      .catch((err) => {
        if (!active) return;
        setFormError(
          err instanceof ApiError
            ? err.message
            : 'Unable to fetch source branch stock.'
        );
      })
      .finally(() => {
        if (active) setSearching(false);
      });
    return () => {
      active = false;
    };
  }, [fromBranchId, productSearch]);

  const handleFromBranchChange = (nextFrom: string) => {
    setFromBranchId(nextFrom);
    if (nextFrom === toBranchId) {
      const alt = branches.find((b) => b.id !== nextFrom);
      if (alt) setToBranchId(alt.id);
    }
    if (!isOwner && userBranchId && nextFrom !== userBranchId) {
      setToBranchId(userBranchId);
    }
  };

  const handleToBranchChange = (nextTo: string) => {
    setToBranchId(nextTo);
    if (nextTo === fromBranchId) {
      const alt = branches.find((b) => b.id !== nextTo);
      if (alt) setFromBranchId(alt.id);
    }
    if (!isOwner && userBranchId && nextTo !== userBranchId && fromBranchId !== userBranchId) {
      setFromBranchId(userBranchId);
    }
  };

  const addProduct = (prod: StockTransferSourceProduct) => {
    if (prod.available_quantity <= 0) return;
    if (selectedItems.some((s) => s.product.product_id === prod.product_id)) return;
    setSelectedItems((prev) => [
      ...prev,
      { product: prod, requestedQty: Math.min(10, prod.available_quantity) },
    ]);
  };

  const invalidLine = selectedItems.find(
    (s) => s.requestedQty <= 0 || s.requestedQty > s.product.available_quantity
  );
  const managerConstraintError =
    !isOwner &&
    userBranchId &&
    fromBranchId !== userBranchId &&
    toBranchId !== userBranchId
      ? 'Branch managers can only create transfers involving their assigned branch.'
      : null;

  const canSubmit =
    Boolean(fromBranchId) &&
    Boolean(toBranchId) &&
    fromBranchId !== toBranchId &&
    selectedItems.length > 0 &&
    !invalidLine &&
    !managerConstraintError &&
    !submitting;

  const handleSave = async (submitForApproval: boolean) => {
    if (!canSubmit) return;
    setSubmitting(true);
    setFormError(null);
    try {
      const created = await createStockTransferApi({
        from_branch_id: fromBranchId,
        to_branch_id: toBranchId,
        priority,
        estimated_transit_days: transitDays,
        impact_note: impactNote.trim() || undefined,
        notes: notes.trim() || undefined,
        submit_for_approval: submitForApproval,
        items: selectedItems.map((it) => ({
          product_id: it.product.product_id,
          requested_qty: it.requestedQty,
        })),
      });
      onCreated(created);
    } catch (err) {
      setFormError(
        err instanceof ApiError ? err.message : 'Unable to create stock transfer.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-transfer-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
    >
      <div className="w-full max-w-3xl rounded-2xl border border-[#E4E7F2] bg-white p-5 shadow-xl max-h-[92vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-2 border-b border-[#ECEEF6] pb-3">
          <div>
            <h3 id="create-transfer-title" className="text-base font-semibold text-[#0B1020]">
              Create Stock Transfer
            </h3>
            <p className="text-xs text-[#7C849E]">
              Select source &amp; destination branches and allocate verified source stock
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-[#7C849E] hover:bg-[#F5F6FC]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {(formError || managerConstraintError) && (
          <div
            role="alert"
            className="mt-3 flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
          >
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{formError || managerConstraintError}</span>
          </div>
        )}

        {/* Branches & Metadata */}
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-[#0B1020]">Source Branch</label>
            <select
              aria-label="Source Branch"
              value={fromBranchId}
              onChange={(e) => handleFromBranchChange(e.target.value)}
              className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] bg-white px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            >
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-[#0B1020]">
              Destination Branch
            </label>
            <select
              aria-label="Destination Branch"
              value={toBranchId}
              onChange={(e) => handleToBranchChange(e.target.value)}
              className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] bg-white px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            >
              {branches
                .filter((b) => b.id !== fromBranchId)
                .map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name}
                  </option>
                ))}
            </select>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-[#0B1020]">Priority</label>
            <select
              aria-label="Priority"
              value={priority}
              onChange={(e) => setPriority(e.target.value as 'High' | 'Medium' | 'Low')}
              className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] bg-white px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            >
              <option value="High">High</option>
              <option value="Medium">Medium</option>
              <option value="Low">Low</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-[#0B1020]">
              Est. Transit (Days)
            </label>
            <input
              type="number"
              min={1}
              max={60}
              value={transitDays}
              onChange={(e) =>
                setTransitDays(
                  Math.max(1, Math.min(60, Number.parseInt(e.target.value || '1', 10) || 1))
                )
              }
              className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] px-3 text-xs text-[#0B1020] tabular-nums focus:border-[#6655E8] focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-[#0B1020]">
              Operational Rationale
            </label>
            <input
              type="text"
              value={impactNote}
              onChange={(e) => setImpactNote(e.target.value)}
              placeholder="e.g., Cover weekend festival demand"
              className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
            />
          </div>
        </div>

        {/* Source Stock Picker */}
        <div className="mt-4 rounded-xl border border-[#ECEEF6] bg-[#F5F6FC]/50 p-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <span className="text-xs font-semibold text-[#0B1020]">
              Select Products from Source Branch Stock
            </span>
            <div className="relative w-full sm:w-64">
              <Search
                className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#7C849E]"
                aria-hidden="true"
              />
              <input
                type="text"
                value={productSearch}
                onChange={(e) => setProductSearch(e.target.value)}
                placeholder="Search name, SKU or barcode..."
                aria-label="Search source products"
                className="h-8 w-full rounded-lg border border-[#E4E7F2] bg-white pl-8 pr-2.5 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
              />
            </div>
          </div>

          <div className="mt-2.5 max-h-44 overflow-y-auto divide-y divide-[#ECEEF6] rounded-lg border border-[#E4E7F2] bg-white">
            {searching ? (
              <div className="flex items-center justify-center gap-2 py-4 text-xs text-[#7C849E]">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-[#6655E8]" />
                Searching source stock...
              </div>
            ) : sourceProducts.length === 0 ? (
              <div className="py-4 text-center text-xs text-[#7C849E]">
                No matching active products found.
              </div>
            ) : (
              sourceProducts.map((prod) => {
                const alreadyAdded = selectedItems.some(
                  (s) => s.product.product_id === prod.product_id
                );
                const outOfStock = prod.available_quantity <= 0;
                return (
                  <div
                    key={prod.product_id}
                    className="flex items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-[#F5F6FC]/60"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium text-[#0B1020]">
                        {prod.product_name}
                      </p>
                      <p className="text-[11px] text-[#7C849E] tabular-nums">
                        <span className="font-mono">{prod.sku}</span> · Barcode:{' '}
                        {prod.barcode} · Available:{' '}
                        <span
                          className={
                            outOfStock
                              ? 'font-semibold text-rose-600'
                              : 'font-semibold text-emerald-700'
                          }
                        >
                          {prod.available_quantity} {prod.unit_of_measurement}
                        </span>
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={alreadyAdded || outOfStock}
                      onClick={() => addProduct(prod)}
                      className="shrink-0 rounded-lg border border-[#E4E7F2] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#6655E8] hover:bg-[#6655E8] hover:text-white disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      {outOfStock ? 'Out of stock' : alreadyAdded ? 'Added' : '+ Add'}
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Selected Line Items */}
        <div className="mt-4">
          <h4 className="text-xs font-semibold text-[#0B1020]">
            Selected Items ({selectedItems.length})
          </h4>
          {selectedItems.length === 0 ? (
            <p className="mt-2 rounded-xl border border-dashed border-[#E4E7F2] py-4 text-center text-xs text-[#7C849E]">
              Add one or more available products above to build this stock transfer.
            </p>
          ) : (
            <div className="mt-2 space-y-2">
              {selectedItems.map((it) => {
                const overStock = it.requestedQty > it.product.available_quantity;
                const invalidQty = it.requestedQty <= 0;
                return (
                  <div
                    key={it.product.product_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#ECEEF6] bg-white px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-[#0B1020]">
                        {it.product.product_name}
                      </p>
                      <p className="text-[11px] text-[#7C849E] tabular-nums">
                        <span className="font-mono">{it.product.sku}</span> · Source avail:{' '}
                        {it.product.available_quantity} {it.product.unit_of_measurement}
                      </p>
                      {(overStock || invalidQty) && (
                        <p className="text-[11px] font-medium text-rose-600">
                          {invalidQty
                            ? 'Quantity must be at least 1.'
                            : `Cannot exceed ${it.product.available_quantity} available at source.`}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        type="number"
                        min={1}
                        max={it.product.available_quantity}
                        value={it.requestedQty}
                        aria-label={`Transfer quantity for ${it.product.sku}`}
                        onChange={(e) => {
                          const parsed = Number.parseInt(e.target.value || '0', 10) || 0;
                          setSelectedItems((prev) =>
                            prev.map((row) =>
                              row.product.product_id === it.product.product_id
                                ? { ...row, requestedQty: parsed }
                                : row
                            )
                          );
                        }}
                        className={`h-8 w-20 rounded-lg border px-2 text-right text-xs font-semibold tabular-nums focus:outline-none ${
                          overStock || invalidQty
                            ? 'border-rose-400 text-rose-700'
                            : 'border-[#E4E7F2] text-[#0B1020] focus:border-[#6655E8]'
                        }`}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedItems((prev) =>
                            prev.filter(
                              (row) => row.product.product_id !== it.product.product_id
                            )
                          )
                        }
                        aria-label={`Remove ${it.product.sku}`}
                        className="rounded-lg p-1.5 text-[#7C849E] hover:bg-rose-50 hover:text-rose-600"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="mt-3">
          <label className="block text-xs font-medium text-[#0B1020]">
            Transfer Notes (optional)
          </label>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Dispatch instructions or handling notes"
            className="mt-1 h-9 w-full rounded-xl border border-[#E4E7F2] px-3 text-xs text-[#0B1020] focus:border-[#6655E8] focus:outline-none"
          />
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-end gap-2 border-t border-[#ECEEF6] pt-3">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl border border-[#E4E7F2] px-3.5 py-2 text-xs font-medium text-[#0B1020] hover:bg-[#F5F6FC]"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!canSubmit}
            onClick={() => handleSave(false)}
            className="rounded-xl border border-[#6655E8]/40 bg-[#F5F6FC] px-3.5 py-2 text-xs font-semibold text-[#6655E8] hover:bg-[#ECEAFD] disabled:opacity-45"
          >
            Save as Draft
          </button>
          <button
            type="button"
            disabled={!canSubmit}
            onClick={() => handleSave(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-4 py-2 text-xs font-semibold text-white hover:bg-[#5746DB] disabled:opacity-45"
          >
            {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Create &amp; Submit
          </button>
        </div>
      </div>
    </div>
  );
}
