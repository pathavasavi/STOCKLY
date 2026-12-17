import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Loader2,
  Mail,
  Phone,
  Plus,
  Power,
  Search,
  Truck,
  X,
} from 'lucide-react';
import type { AuthenticatedUser } from '../../types/auth';
import type { ProductRecord } from '../../types/inventory';
import type {
  SupplierDetail,
  SupplierProductLinkInput,
  SupplierRecord,
  SupplierStatus,
} from '../../types/purchasing';
import {
  ApiError,
  createSupplierApi,
  fetchProductsApi,
  fetchSupplierDetailApi,
  fetchSuppliersApi,
  toggleSupplierStatusApi,
  updateSupplierApi,
} from '../../services/api';
import { formatCurrencyExact } from '../../utils/formatters';

interface SuppliersViewProps {
  currentUser: AuthenticatedUser;
  globalSearch: string;
}

export function SuppliersView({ currentUser, globalSearch }: SuppliersViewProps) {
  const canManage = currentUser.permissions.includes('suppliers:manage');
  const canViewCost = currentUser.permissions.includes('products:view_cost');

  const [search, setSearch] = useState(globalSearch);
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [suppliers, setSuppliers] = useState<SupplierRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [modalMode, setModalMode] = useState<'create' | 'edit' | null>(null);
  const [editingSupplier, setEditingSupplier] = useState<SupplierDetail | null>(null);
  const [detailSupplier, setDetailSupplier] = useState<SupplierDetail | null>(null);
  const [confirmToggle, setConfirmToggle] = useState<SupplierRecord | null>(null);
  const [catalogProducts, setCatalogProducts] = useState<ProductRecord[]>([]);

  useEffect(() => {
    setSearch(globalSearch);
    setPage(1);
  }, [globalSearch]);

  useEffect(() => {
    fetchProductsApi({ status: 'active', page: 1, page_size: 100 })
      .then((res) => setCatalogProducts(res.items))
      .catch(() => {});
  }, []);

  const loadSuppliers = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchSuppliersApi({
        search: search || undefined,
        status: statusFilter,
        page,
        page_size: 12,
      });
      setSuppliers(res.items);
      setTotal(res.total);
      setTotalPages(res.total_pages);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load suppliers.');
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, page]);

  useEffect(() => {
    loadSuppliers();
  }, [loadSuppliers]);

  const handleViewDetail = async (supplierId: number) => {
    setErrorMsg(null);
    try {
      const detail = await fetchSupplierDetailApi(supplierId);
      setDetailSupplier(detail);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load supplier details.');
    }
  };

  const handleOpenEdit = async (supplierId: number) => {
    setErrorMsg(null);
    try {
      const detail = await fetchSupplierDetailApi(supplierId);
      setEditingSupplier(detail);
      setModalMode('edit');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to load supplier.');
    }
  };

  const handleConfirmToggleStatus = async () => {
    if (!confirmToggle) return;
    const target = confirmToggle;
    const activate = target.status !== 'active';
    setConfirmToggle(null);
    try {
      await toggleSupplierStatusApi(target.id, activate);
      setSuccessMsg(
        `Supplier ${target.code} ${activate ? 'activated' : 'deactivated'} successfully.`
      );
      loadSuppliers();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to update supplier status.');
    }
  };

  return (
    <div className="space-y-4">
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

      <section className="rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-col gap-2.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2">
            <Truck className="h-4 w-4 text-slate-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Supplier Directory</h2>
              <p className="text-xs text-slate-500">
                Vendor contacts, supplied SKUs, lead times, and cumulative purchase volume
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search name, code, contact..."
                aria-label="Search suppliers"
                className="h-8 w-48 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter suppliers by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as 'all' | 'active' | 'inactive');
                setPage(1);
              }}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
            >
              <option value="all">All Statuses</option>
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>

            {canManage && (
              <button
                type="button"
                onClick={() => {
                  setEditingSupplier(null);
                  setModalMode('create');
                }}
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-medium text-white hover:bg-blue-700"
              >
                <Plus className="h-3.5 w-3.5" />
                Add Supplier
              </button>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[820px] border-collapse text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="px-4 py-2.5">Supplier &amp; Code</th>
                <th className="px-3 py-2.5">Contact</th>
                <th className="px-3 py-2.5 text-right">Lead Time</th>
                <th className="px-3 py-2.5 text-right">SKUs</th>
                {canViewCost && <th className="px-3 py-2.5 text-right">Total Purchases</th>}
                <th className="px-3 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loading ? (
                <tr>
                  <td colSpan={canViewCost ? 7 : 6} className="px-4 py-8 text-center text-slate-500">
                    <span className="inline-flex items-center gap-2">
                      <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                      Loading suppliers...
                    </span>
                  </td>
                </tr>
              ) : suppliers.length === 0 ? (
                <tr>
                  <td colSpan={canViewCost ? 7 : 6} className="px-4 py-8 text-center text-slate-500">
                    No suppliers match your search or status filter.
                  </td>
                </tr>
              ) : (
                suppliers.map((sup) => (
                  <tr key={sup.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <button
                        type="button"
                        onClick={() => handleViewDetail(sup.id)}
                        className="text-left font-medium text-slate-900 hover:text-blue-700"
                      >
                        {sup.name}
                      </button>
                      <div className="font-mono text-[11px] text-slate-500">{sup.code}</div>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="font-medium text-slate-800">{sup.contact_person}</div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                        <span className="inline-flex items-center gap-1">
                          <Phone className="h-3 w-3" />
                          {sup.phone}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Mail className="h-3 w-3" />
                          {sup.email}
                        </span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-right text-slate-700 tabular-nums">
                      {sup.default_lead_time_days}d
                    </td>
                    <td className="px-3 py-2.5 text-right font-medium text-slate-800 tabular-nums">
                      {sup.products_count}
                    </td>
                    {canViewCost && (
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        <div className="font-semibold text-slate-900">
                          {sup.total_purchases_amount !== null
                            ? formatCurrencyExact(sup.total_purchases_amount)
                            : '—'}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {sup.po_count} orders
                        </div>
                      </td>
                    )}
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-flex rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          sup.status === 'active'
                            ? 'bg-emerald-50 text-emerald-700'
                            : 'bg-slate-100 text-slate-500'
                        }`}
                      >
                        {sup.status === 'active' ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleViewDetail(sup.id)}
                          className="rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                        >
                          View
                        </button>
                        {canManage && (
                          <>
                            <button
                              type="button"
                              onClick={() => handleOpenEdit(sup.id)}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                            >
                              <Edit3 className="h-3 w-3" />
                              Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmToggle(sup)}
                              className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium ${
                                sup.status === 'active'
                                  ? 'border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                                  : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                              }`}
                            >
                              <Power className="h-3 w-3" />
                              {sup.status === 'active' ? 'Deactivate' : 'Activate'}
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs text-slate-500">
          <span className="tabular-nums">
            Page {page} of {totalPages} · {total} suppliers
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage(page + 1)}
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </section>

      {modalMode && (
        <SupplierFormModal
          mode={modalMode}
          supplier={editingSupplier}
          catalogProducts={catalogProducts}
          onClose={() => {
            setModalMode(null);
            setEditingSupplier(null);
          }}
          onSaved={(msg) => {
            setModalMode(null);
            setEditingSupplier(null);
            setSuccessMsg(msg);
            loadSuppliers();
          }}
        />
      )}

      {/* Supplier Detail Modal */}
      {detailSupplier && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  {detailSupplier.name}
                </h3>
                <p className="font-mono text-[11px] text-slate-500">
                  {detailSupplier.code} · Lead time {detailSupplier.default_lead_time_days}d
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDetailSupplier(null)}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4 p-5 text-xs">
              <div
                className={`grid grid-cols-1 gap-3 rounded-md border border-slate-200 bg-slate-50/70 p-3 ${
                  canViewCost ? 'sm:grid-cols-3' : 'sm:grid-cols-2'
                }`}
              >
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Contact</span>
                  <p className="font-medium text-slate-900">{detailSupplier.contact_person}</p>
                  <p className="text-[11px] text-slate-500">{detailSupplier.phone}</p>
                </div>
                <div>
                  <span className="text-[10px] uppercase text-slate-400">Email &amp; Address</span>
                  <p className="font-medium text-slate-900">{detailSupplier.email}</p>
                  <p className="text-[11px] text-slate-500">{detailSupplier.address}</p>
                </div>
                {canViewCost && (
                  <div>
                    <span className="text-[10px] uppercase text-slate-400">Total Purchases</span>
                    <p className="text-sm font-semibold text-slate-900 tabular-nums">
                      {detailSupplier.total_purchases_amount !== null
                        ? formatCurrencyExact(detailSupplier.total_purchases_amount)
                        : '—'}
                    </p>
                    <p className="text-[11px] text-slate-500">
                      {detailSupplier.po_count} purchase orders
                    </p>
                  </div>
                )}
              </div>

              <div>
                <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Products Supplied ({detailSupplier.supplied_products.length})
                </h4>
                {detailSupplier.supplied_products.length === 0 ? (
                  <p className="text-slate-500">No catalog products linked yet.</p>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                    {detailSupplier.supplied_products.map((sp) => (
                      <div
                        key={sp.id}
                        className="flex items-center justify-between px-3 py-2"
                      >
                        <div>
                          <span className="font-medium text-slate-900">
                            {sp.product_name}
                          </span>
                          <span className="ml-2 font-mono text-[11px] text-slate-400">
                            {sp.sku}
                          </span>
                          {sp.is_preferred && (
                            <span className="ml-2 rounded bg-blue-50 px-1.5 py-0.5 text-[10px] font-medium text-blue-700">
                              Preferred
                            </span>
                          )}
                        </div>
                        <div className="text-right tabular-nums text-slate-700">
                          {canViewCost && sp.unit_cost != null
                            ? `${formatCurrencyExact(sp.unit_cost)} · `
                            : ''}
                          {sp.lead_time_days ?? detailSupplier.default_lead_time_days}d lead
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Purchase Order History ({detailSupplier.purchase_history.length})
                </h4>
                {detailSupplier.purchase_history.length === 0 ? (
                  <p className="text-slate-500">No purchase orders recorded for this supplier.</p>
                ) : (
                  <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                    {detailSupplier.purchase_history.map((po) => (
                      <div
                        key={po.id}
                        className="flex items-center justify-between px-3 py-2"
                      >
                        <div>
                          <span className="font-mono font-semibold text-slate-900">
                            {po.po_number}
                          </span>
                          <span className="ml-2 text-slate-600">{po.branch_name}</span>
                        </div>
                        <div className="flex items-center gap-3 tabular-nums">
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                            {po.status}
                          </span>
                          {canViewCost && po.total_amount !== null && (
                            <span className="font-semibold text-slate-900">
                              {formatCurrencyExact(po.total_amount)}
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Deactivate / Activate Confirmation */}
      {confirmToggle && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
        >
          <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-5 shadow-xl space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              {confirmToggle.status === 'active'
                ? 'Deactivate Supplier?'
                : 'Reactivate Supplier?'}
            </h3>
            <p className="text-xs text-slate-600">
              {confirmToggle.status === 'active'
                ? `Deactivating ${confirmToggle.name} (${confirmToggle.code}) prevents creating new POs with this vendor while retaining historical records.`
                : `Reactivating ${confirmToggle.name} (${confirmToggle.code}) makes this supplier selectable for new purchase orders.`}
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmToggle(null)}
                className="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmToggleStatus}
                className={`h-8 rounded-md px-3 text-xs font-medium text-white ${
                  confirmToggle.status === 'active'
                    ? 'bg-rose-600 hover:bg-rose-700'
                    : 'bg-emerald-600 hover:bg-emerald-700'
                }`}
              >
                {confirmToggle.status === 'active' ? 'Deactivate' : 'Activate'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function SupplierFormModal({
  mode,
  supplier,
  catalogProducts,
  onClose,
  onSaved,
}: {
  mode: 'create' | 'edit';
  supplier: SupplierDetail | null;
  catalogProducts: ProductRecord[];
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [code, setCode] = useState(supplier?.code ?? '');
  const [name, setName] = useState(supplier?.name ?? '');
  const [contactPerson, setContactPerson] = useState(supplier?.contact_person ?? '');
  const [phone, setPhone] = useState(supplier?.phone ?? '');
  const [email, setEmail] = useState(supplier?.email ?? '');
  const [address, setAddress] = useState(supplier?.address ?? '');
  const [leadTime, setLeadTime] = useState(
    String(supplier?.default_lead_time_days ?? 4)
  );
  const [status, setStatus] = useState<SupplierStatus>(supplier?.status ?? 'active');
  const [linkedProducts, setLinkedProducts] = useState<SupplierProductLinkInput[]>(
    supplier?.supplied_products.map((sp) => ({
      product_id: sp.product_id,
      unit_cost: sp.unit_cost,
      lead_time_days: sp.lead_time_days,
      is_preferred: sp.is_preferred,
    })) ?? []
  );

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const toggleProductLink = (product: ProductRecord) => {
    setLinkedProducts((prev) => {
      const exists = prev.some((p) => p.product_id === product.id);
      if (exists) {
        return prev.filter((p) => p.product_id !== product.id);
      }
      return [
        ...prev,
        {
          product_id: product.id,
          unit_cost: product.cost_price ?? undefined,
          lead_time_days: Number(leadTime) || 4,
          is_preferred: true,
        },
      ];
    });
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (
      !code.trim() ||
      !name.trim() ||
      !contactPerson.trim() ||
      !phone.trim() ||
      !email.trim() ||
      !address.trim()
    ) {
      setErrorMsg('All supplier contact and address fields are required.');
      return;
    }

    setSubmitting(true);
    try {
      if (mode === 'create') {
        const created = await createSupplierApi({
          code: code.trim().toUpperCase(),
          name: name.trim(),
          contact_person: contactPerson.trim(),
          phone: phone.trim(),
          email: email.trim(),
          address: address.trim(),
          default_lead_time_days: Number(leadTime) || 4,
          status,
          products: linkedProducts,
        });
        onSaved(`Supplier ${created.code} (${created.name}) created.`);
      } else if (supplier) {
        const updated = await updateSupplierApi(supplier.id, {
          code: code.trim().toUpperCase(),
          name: name.trim(),
          contact_person: contactPerson.trim(),
          phone: phone.trim(),
          email: email.trim(),
          address: address.trim(),
          default_lead_time_days: Number(leadTime) || 4,
          status,
          products: linkedProducts,
        });
        onSaved(`Supplier ${updated.code} updated.`);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to save supplier.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
    >
      <div className="max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              {mode === 'create' ? 'Add New Supplier' : `Edit Supplier · ${supplier?.code}`}
            </h3>
            <p className="text-xs text-slate-500">
              Supplier code must be unique across the organization
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 p-5">
          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Supplier Code *
              </label>
              <input
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="e.g., SUP-RAY-01"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 font-mono text-xs text-slate-900 uppercase focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Supplier Name *
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Raymond Apparel Supply"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Contact Person *
              </label>
              <input
                type="text"
                value={contactPerson}
                onChange={(e) => setContactPerson(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Phone Number *
              </label>
              <input
                type="text"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Email *
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Lead Time (d)
                </label>
                <input
                  type="number"
                  min={1}
                  max={90}
                  value={leadTime}
                  onChange={(e) => setLeadTime(e.target.value)}
                  className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Status
                </label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as SupplierStatus)}
                  className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                >
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </div>
            </div>
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Address *
              </label>
              <input
                type="text"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <p className="mb-1.5 text-xs font-medium text-slate-700">
              Products Supplied ({linkedProducts.length} selected)
            </p>
            <div className="max-h-36 overflow-y-auto rounded-md border border-slate-200 divide-y divide-slate-100">
              {catalogProducts.map((prod) => {
                const checked = linkedProducts.some((lp) => lp.product_id === prod.id);
                return (
                  <label
                    key={prod.id}
                    className="flex cursor-pointer items-center justify-between px-3 py-1.5 text-xs hover:bg-slate-50"
                  >
                    <span className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleProductLink(prod)}
                        className="h-3.5 w-3.5 rounded border-slate-300 text-blue-600"
                      />
                      <span className="font-medium text-slate-800">{prod.name}</span>
                    </span>
                    <span className="font-mono text-[11px] text-slate-400">{prod.sku}</span>
                  </label>
                );
              })}
            </div>
          </div>

          <div className="flex justify-end gap-2 border-t border-slate-100 pt-3">
            <button
              type="button"
              onClick={onClose}
              className="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-60"
            >
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {mode === 'create' ? 'Create Supplier' : 'Save Supplier'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
