import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ClipboardList,
  Edit3,
  Loader2,
  PackageCheck,
  Plus,
  Search,
  Send,
  Sparkles,
  X,
  XCircle,
} from 'lucide-react';
import type { AuthenticatedUser } from '../../types/auth';
import type { ProductRecord } from '../../types/inventory';
import type {
  PurchaseOrderDetail,
  PurchaseOrderSummary,
  SupplierRecord,
} from '../../types/purchasing';
import type { Branch } from '../../types/retail';
import {
  ApiError,
  approvePurchaseOrderApi,
  cancelPurchaseOrderApi,
  fetchProductsApi,
  fetchPurchaseOrderDetailApi,
  fetchPurchaseOrdersV2Api,
  fetchSuppliersApi,
  rejectPurchaseOrderApi,
  submitPurchaseOrderApi,
} from '../../services/api';
import { formatCurrencyExact, formatNumber } from '../../utils/formatters';
import { PurchaseOrderModal } from './PurchaseOrderModal';
import { PurchaseSuggestionsPanel } from './PurchaseSuggestionsPanel';
import { ReceivePoModal } from './ReceivePoModal';

interface PurchaseOrdersViewProps {
  currentUser: AuthenticatedUser;
  branches: Branch[];
  selectedBranchId: string;
  globalSearch: string;
}

type PoTab = 'orders' | 'suggestions';

const STATUS_FILTERS = [
  'All',
  'Draft',
  'Pending approval',
  'Approved',
  'Partially received',
  'Received',
  'Cancelled',
];

function getStatusBadgeClass(status: string): string {
  switch (status) {
    case 'Received':
      return 'bg-emerald-50 text-emerald-700';
    case 'Partially received':
      return 'bg-blue-50 text-blue-700';
    case 'Approved':
      return 'bg-indigo-50 text-indigo-700';
    case 'Pending approval':
    case 'Submitted':
      return 'bg-amber-50 text-amber-800';
    case 'Cancelled':
      return 'bg-rose-50 text-rose-700';
    default:
      return 'bg-slate-100 text-slate-700';
  }
}

export function PurchaseOrdersView({
  currentUser,
  branches,
  selectedBranchId,
  globalSearch,
}: PurchaseOrdersViewProps) {
  const canManage = currentUser.permissions.includes('purchase_orders:manage');
  const canApprove = currentUser.permissions.includes('purchase_orders:approve');
  const canReceive = currentUser.permissions.includes('purchase_orders:receive');
  const canOverReceive = currentUser.permissions.includes('purchase_orders:over_receive');
  const canViewSuggestions = currentUser.permissions.includes('suggestions:view');
  const canViewCost = currentUser.permissions.includes('products:view_cost');

  const [activeTab, setActiveTab] = useState<PoTab>('orders');
  const [search, setSearch] = useState(globalSearch);
  const [statusFilter, setStatusFilter] = useState('All');

  const [orders, setOrders] = useState<PurchaseOrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [catalogProducts, setCatalogProducts] = useState<ProductRecord[]>([]);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [poModalMode, setPoModalMode] = useState<'create' | 'edit' | null>(null);
  const [editingPo, setEditingPo] = useState<PurchaseOrderDetail | null>(null);
  const [detailPo, setDetailPo] = useState<PurchaseOrderDetail | null>(null);
  const [receivingPo, setReceivingPo] = useState<PurchaseOrderDetail | null>(null);

  // Confirmation modal state for approve / cancel / reject
  const [confirmAction, setConfirmAction] = useState<{
    type: 'approve' | 'cancel' | 'submit' | 'reject';
    po: PurchaseOrderSummary | PurchaseOrderDetail;
  } | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [actionBusy, setActionBusy] = useState(false);

  useEffect(() => {
    setSearch(globalSearch);
  }, [globalSearch]);

  useEffect(() => {
    fetchSuppliersApi({ status: 'all', page: 1, page_size: 100 })
      .then((res) => setSuppliers(res.items))
      .catch(() => {});
    fetchProductsApi({ status: 'active', page: 1, page_size: 100 })
      .then((res) => setCatalogProducts(res.items))
      .catch(() => {});
  }, []);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchPurchaseOrdersV2Api({
        branch_id: currentUser.branch_id ?? selectedBranchId,
        status: statusFilter,
        search: search || undefined,
      });
      setOrders(rows);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to load purchase orders.'
      );
    } finally {
      setLoading(false);
    }
  }, [currentUser.branch_id, selectedBranchId, statusFilter, search]);

  useEffect(() => {
    if (activeTab === 'orders') {
      loadOrders();
    }
  }, [activeTab, loadOrders]);

  const openDetail = async (poId: string) => {
    setErrorMsg(null);
    try {
      const detail = await fetchPurchaseOrderDetailApi(poId);
      setDetailPo(detail);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to load purchase order details.'
      );
    }
  };

  const openEditDraft = async (poId: string) => {
    setErrorMsg(null);
    try {
      const detail = await fetchPurchaseOrderDetailApi(poId);
      setEditingPo(detail);
      setPoModalMode('edit');
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to load draft purchase order.'
      );
    }
  };

  const openReceive = async (poId: string) => {
    setErrorMsg(null);
    try {
      const detail = await fetchPurchaseOrderDetailApi(poId);
      setReceivingPo(detail);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to open receiving dialog.'
      );
    }
  };

  const handleConfirmWorkflow = async () => {
    if (!confirmAction) return;
    const { type, po } = confirmAction;
    if (type === 'reject' && !rejectReason.trim()) {
      setErrorMsg('Provide a reason when rejecting a purchase order.');
      return;
    }

    setActionBusy(true);
    setErrorMsg(null);
    try {
      let updated: PurchaseOrderDetail;
      if (type === 'submit') {
        updated = await submitPurchaseOrderApi(po.id);
        setSuccessMsg(`PO ${updated.po_number} submitted for approval.`);
      } else if (type === 'approve') {
        updated = await approvePurchaseOrderApi(po.id);
        setSuccessMsg(`PO ${updated.po_number} approved for receiving.`);
      } else if (type === 'reject') {
        updated = await rejectPurchaseOrderApi(po.id, rejectReason.trim());
        setSuccessMsg(`PO ${updated.po_number} returned to Draft.`);
      } else {
        updated = await cancelPurchaseOrderApi(po.id);
        setSuccessMsg(`PO ${updated.po_number} cancelled.`);
      }
      setConfirmAction(null);
      setRejectReason('');
      if (detailPo && detailPo.id === updated.id) {
        setDetailPo(updated);
      }
      loadOrders();
    } catch (err) {
      setConfirmAction(null);
      setErrorMsg(err instanceof ApiError ? err.message : 'Workflow action failed.');
    } finally {
      setActionBusy(false);
    }
  };

  const pendingApprovalCount = orders.filter(
    (o) => o.status === 'Pending approval' || o.status === 'Submitted'
  ).length;
  const openCommitment = orders
    .filter((o) => !['Received', 'Cancelled'].includes(o.status))
    .reduce((sum, o) => sum + (o.total_amount ?? 0), 0);

  return (
    <div className="space-y-4">
      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex items-center rounded-md border border-slate-200 bg-white p-0.5"
          role="tablist"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'orders'}
            onClick={() => setActiveTab('orders')}
            className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
              activeTab === 'orders'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <ClipboardList className="h-3.5 w-3.5" />
            Purchase Orders
          </button>
          {canViewSuggestions && (
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'suggestions'}
              onClick={() => setActiveTab('suggestions')}
              className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === 'suggestions'
                  ? 'bg-slate-900 text-white'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              Purchase Suggestions
            </button>
          )}
        </div>

        {canManage && (
          <button
            type="button"
            onClick={() => {
              setEditingPo(null);
              setPoModalMode('create');
            }}
            className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-medium text-white hover:bg-blue-700"
          >
            <Plus className="h-3.5 w-3.5" />
            Create Purchase Order
          </button>
        )}
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {errorMsg}
          </span>
          <button type="button" onClick={() => setErrorMsg(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {successMsg && (
        <div className="flex items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-700">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            {successMsg}
          </span>
          <button type="button" onClick={() => setSuccessMsg(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {activeTab === 'orders' ? (
        <div className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-col gap-3 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Purchase Order Registry
              </h2>
              <p className="text-xs text-slate-500">
                Pending Approval: <strong className="text-slate-800">{pendingApprovalCount}</strong>
                {canViewCost && (
                  <>
                    {' '}
                    · Open Commitment:{' '}
                    <strong className="text-slate-800">
                      {formatCurrencyExact(openCommitment)}
                    </strong>
                  </>
                )}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search PO #, supplier, SKU..."
                  className="h-8 w-48 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                />
              </div>

              <select
                aria-label="Filter purchase orders by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                {STATUS_FILTERS.map((st) => (
                  <option key={st} value={st}>
                    {st === 'All' ? 'All Statuses' : st}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px] border-collapse text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="px-4 py-2.5">PO Number</th>
                  <th className="px-3 py-2.5">Items &amp; SKU</th>
                  <th className="px-3 py-2.5">Branch</th>
                  <th className="px-3 py-2.5">Supplier</th>
                  <th className="px-3 py-2.5 text-right">Qty (Rec/Ord)</th>
                  {canViewCost && <th className="px-3 py-2.5 text-right">Total</th>}
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-4 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {loading ? (
                  <tr>
                    <td colSpan={canViewCost ? 8 : 7} className="px-4 py-8 text-center text-slate-500">
                      <span className="inline-flex items-center gap-2">
                        <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                        Loading purchase orders...
                      </span>
                    </td>
                  </tr>
                ) : orders.length === 0 ? (
                  <tr>
                    <td colSpan={canViewCost ? 8 : 7} className="px-4 py-8 text-center text-slate-500">
                      No purchase orders match your current filters.
                    </td>
                  </tr>
                ) : (
                  orders.map((po) => {
                    const isDraft = po.status === 'Draft';
                    const isPending =
                      po.status === 'Pending approval' || po.status === 'Submitted';
                    const isReceivable =
                      po.status === 'Approved' ||
                      po.status === 'Partially received' ||
                      po.status === 'In Transit';
                    const isCancellable =
                      ['Draft', 'Pending approval', 'Submitted', 'Approved'].includes(
                        po.status
                      ) && po.received_quantity === 0;

                    return (
                      <tr key={po.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2.5">
                          <button
                            type="button"
                            onClick={() => openDetail(po.id)}
                            className="font-mono font-semibold text-blue-700 hover:underline"
                          >
                            {po.po_number}
                          </button>
                          <div className="text-[10px] text-slate-400">
                            {new Date(po.order_date).toLocaleDateString('en-IN', {
                              day: '2-digit',
                              month: 'short',
                            })}{' '}
                            · ETA {po.eta_date}
                          </div>
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="font-medium text-slate-900">
                            {po.product_name}
                          </div>
                          <div className="font-mono text-[11px] text-slate-500">
                            {po.sku}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-slate-700">{po.branch_name}</td>
                        <td className="px-3 py-2.5 text-slate-600">{po.supplier}</td>
                        <td className="px-3 py-2.5 text-right font-medium text-slate-900 tabular-nums">
                          {formatNumber(po.received_quantity)} / {formatNumber(po.quantity)}
                        </td>
                        {canViewCost && (
                          <td className="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                            {po.total_amount !== null ? formatCurrencyExact(po.total_amount) : '—'}
                          </td>
                        )}
                        <td className="px-3 py-2.5">
                          <span
                            className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${getStatusBadgeClass(
                              po.status
                            )}`}
                          >
                            {po.status}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <div className="inline-flex flex-wrap items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => openDetail(po.id)}
                              className="rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                            >
                              Details
                            </button>
                            {isDraft && canManage && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => openEditDraft(po.id)}
                                  className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                                >
                                  <Edit3 className="h-3 w-3" />
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmAction({ type: 'submit', po })}
                                  className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100"
                                >
                                  <Send className="h-3 w-3" />
                                  Submit
                                </button>
                              </>
                            )}
                            {isPending && canApprove && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => setConfirmAction({ type: 'approve', po })}
                                  className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmAction({ type: 'reject', po })}
                                  className="inline-flex items-center gap-1 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-100"
                                >
                                  Reject
                                </button>
                              </>
                            )}
                            {isReceivable && canReceive && (
                              <button
                                type="button"
                                onClick={() => openReceive(po.id)}
                                className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                              >
                                <PackageCheck className="h-3 w-3" />
                                Receive
                              </button>
                            )}
                            {isCancellable && canManage && (
                              <button
                                type="button"
                                onClick={() => setConfirmAction({ type: 'cancel', po })}
                                className="inline-flex items-center gap-1 rounded border border-rose-200 bg-white px-2 py-1 text-[11px] font-medium text-rose-600 hover:bg-rose-50"
                              >
                                <XCircle className="h-3 w-3" />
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
        </div>
      ) : (
        <PurchaseSuggestionsPanel
          branchId={currentUser.branch_id ?? selectedBranchId}
          canCreatePo={canManage}
          canViewCost={canViewCost}
          onPoCreated={() => {
            loadOrders();
          }}
        />
      )}

      {poModalMode && (
        <PurchaseOrderModal
          mode={poModalMode}
          existingPo={editingPo}
          suppliers={suppliers}
          branches={branches}
          catalogProducts={catalogProducts}
          defaultBranchId={selectedBranchId}
          userBranchId={currentUser.branch_id}
          canViewCost={canViewCost}
          onClose={() => {
            setPoModalMode(null);
            setEditingPo(null);
          }}
          onSaved={(_po, msg) => {
            setPoModalMode(null);
            setEditingPo(null);
            setSuccessMsg(msg);
            loadOrders();
          }}
        />
      )}

      {receivingPo && (
        <ReceivePoModal
          po={receivingPo}
          canOverReceive={canOverReceive}
          onClose={() => setReceivingPo(null)}
          onReceived={(updated, msg) => {
            setReceivingPo(null);
            setSuccessMsg(msg);
            if (detailPo && detailPo.id === updated.id) {
              setDetailPo(updated);
            }
            loadOrders();
          }}
        />
      )}

      {/* PO Detail Modal */}
      {detailPo && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="font-mono text-sm font-semibold text-slate-900">
                    {detailPo.po_number}
                  </h3>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${getStatusBadgeClass(
                      detailPo.status
                    )}`}
                  >
                    {detailPo.status}
                  </span>
                </div>
                <p className="text-xs text-slate-500">
                  {detailPo.supplier} → {detailPo.branch_name}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailPo(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4 p-5 text-xs">
              <div
                className={`grid grid-cols-2 gap-3 rounded-md border border-slate-200 bg-slate-50/70 p-3 ${
                  canViewCost ? 'sm:grid-cols-4' : 'sm:grid-cols-2'
                }`}
              >
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Created By</span>
                  <p className="font-medium text-slate-900">
                    {detailPo.created_by_name ?? 'System'}
                  </p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Approved By</span>
                  <p className="font-medium text-slate-900">
                    {detailPo.approved_by_name ?? 'Pending'}
                  </p>
                </div>
                {canViewCost && (
                  <>
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">Subtotal / Tax</span>
                      <p className="font-medium text-slate-900 tabular-nums">
                        {detailPo.subtotal_amount !== null
                          ? `${formatCurrencyExact(detailPo.subtotal_amount)} + ${formatCurrencyExact(detailPo.tax_amount ?? 0)}`
                          : '—'}
                      </p>
                    </div>
                    <div>
                      <span className="text-[10px] uppercase text-slate-400">Total Amount</span>
                      <p className="font-semibold text-slate-900 tabular-nums">
                        {detailPo.total_amount !== null
                          ? formatCurrencyExact(detailPo.total_amount)
                          : '—'}
                      </p>
                    </div>
                  </>
                )}
              </div>

              {detailPo.rejection_reason && (
                <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
                  <strong>Rejection Note:</strong> {detailPo.rejection_reason}
                </div>
              )}

              <div>
                <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Line Items
                </h4>
                <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                  {detailPo.items.map((it) => (
                    <div
                      key={it.id}
                      className="flex items-center justify-between gap-2 px-3 py-2"
                    >
                      <div>
                        <p className="font-medium text-slate-900">{it.product_name}</p>
                        <p className="font-mono text-[11px] text-slate-500">
                          {it.sku}
                          {canViewCost && it.unit_cost !== null
                            ? ` · ${formatCurrencyExact(it.unit_cost)}/unit`
                            : ''}
                          {` · Tax ${it.tax_percentage}%`}
                        </p>
                      </div>
                      <div className="text-right tabular-nums">
                        <p className="font-semibold text-slate-900">
                          {it.received_quantity} / {it.ordered_quantity} received
                        </p>
                        {canViewCost && it.line_total !== null && (
                          <p className="text-[11px] text-slate-500">
                            {formatCurrencyExact(it.line_total)}
                          </p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Receiving History ({detailPo.receipts.length})
                </h4>
                {detailPo.receipts.length === 0 ? (
                  <p className="text-slate-500">No goods received yet.</p>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                    {detailPo.receipts.map((rec) => (
                      <div key={rec.id} className="px-3 py-2 space-y-1">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="font-semibold text-slate-800">
                            {rec.delivery_reference || `Receipt #${rec.id}`} ·{' '}
                            {rec.received_by_name}
                          </span>
                          <span className="text-slate-500 tabular-nums">
                            {new Date(rec.received_at).toLocaleString('en-IN')}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-600">
                          {rec.items
                            .map((ri) => `${ri.quantity_received}× ${ri.sku}`)
                            .join(', ')}
                          {rec.notes ? ` — ${rec.notes}` : ''}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Confirmation Dialog */}
      {confirmAction && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-5 shadow-xl space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              {confirmAction.type.charAt(0).toUpperCase() + confirmAction.type.slice(1)}{' '}
              Purchase Order?
            </h3>
            <p className="text-xs text-slate-600">
              {confirmAction.type === 'approve' &&
                `Approve ${confirmAction.po.po_number}${
                  canViewCost && confirmAction.po.total_amount !== null
                    ? ` (${formatCurrencyExact(confirmAction.po.total_amount)})`
                    : ''
                } so goods can be received into ${confirmAction.po.branch_name}?`}
              {confirmAction.type === 'submit' &&
                `Submit ${confirmAction.po.po_number} for approval? Draft editing will lock once submitted.`}
              {confirmAction.type === 'cancel' &&
                `Cancel ${confirmAction.po.po_number}? This action cannot be undone.`}
              {confirmAction.type === 'reject' &&
                `Return ${confirmAction.po.po_number} to Draft with a rejection reason:`}
            </p>
            {confirmAction.type === 'reject' && (
              <input
                type="text"
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Reason for returning to draft..."
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={actionBusy}
                onClick={() => {
                  setConfirmAction(null);
                  setRejectReason('');
                }}
                className="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Back
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={handleConfirmWorkflow}
                className={`inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium text-white ${
                  confirmAction.type === 'cancel'
                    ? 'bg-rose-600 hover:bg-rose-700'
                    : 'bg-blue-600 hover:bg-blue-700'
                }`}
              >
                {actionBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
