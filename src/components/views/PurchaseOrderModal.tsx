import { useState, type FormEvent } from 'react';
import { AlertCircle, Loader2, Plus, Trash2, X } from 'lucide-react';
import type { ProductRecord } from '../../types/inventory';
import type {
  PurchaseOrderDetail,
  PurchaseOrderItemInput,
  SupplierRecord,
} from '../../types/purchasing';
import type { Branch } from '../../types/retail';
import {
  ApiError,
  createPurchaseOrderV2Api,
  updateDraftPurchaseOrderApi,
} from '../../services/api';
import { formatCurrencyExact } from '../../utils/formatters';

interface PurchaseOrderModalProps {
  mode: 'create' | 'edit';
  existingPo?: PurchaseOrderDetail | null;
  suppliers: SupplierRecord[];
  branches: Branch[];
  catalogProducts: ProductRecord[];
  defaultBranchId: string;
  userBranchId: string | null;
  canViewCost?: boolean;
  initialItem?: PurchaseOrderItemInput;
  initialSupplierId?: number | null;
  initialSource?: string;
  initialNotes?: string;
  initialExpectedDate?: string;
  onClose: () => void;
  onSaved: (po: PurchaseOrderDetail, message: string) => void;
}

export function PurchaseOrderModal({
  mode,
  existingPo,
  suppliers,
  branches,
  catalogProducts,
  defaultBranchId,
  userBranchId,
  canViewCost = true,
  initialItem,
  initialSupplierId,
  initialSource,
  initialNotes,
  initialExpectedDate,
  onClose,
  onSaved,
}: PurchaseOrderModalProps) {
  const activeSuppliers = suppliers.filter((s) => s.status === 'active');

  const [supplierId, setSupplierId] = useState<string>(
    existingPo?.supplier_id
      ? String(existingPo.supplier_id)
      : initialSupplierId
        ? String(initialSupplierId)
        : activeSuppliers[0]
          ? String(activeSuppliers[0].id)
          : ''
  );
  const [branchId, setBranchId] = useState<string>(
    userBranchId ??
      existingPo?.branch_id ??
      (defaultBranchId !== 'all' ? defaultBranchId : branches[0]?.id ?? 'br-mum')
  );
  const [expectedDate, setExpectedDate] = useState<string>(
    existingPo?.expected_delivery_date ?? initialExpectedDate ?? ''
  );
  const [discountAmount, setDiscountAmount] = useState<string>(
    String(existingPo?.discount_amount ?? 0)
  );
  const [notes, setNotes] = useState<string>(existingPo?.notes ?? initialNotes ?? '');

  const [items, setItems] = useState<PurchaseOrderItemInput[]>(() => {
    if (existingPo && existingPo.items.length > 0) {
      return existingPo.items.map((it) => ({
        product_id: it.product_id,
        sku: it.sku,
        product_name: it.product_name,
        ordered_quantity: it.ordered_quantity,
        unit_cost: it.unit_cost,
        tax_percentage: it.tax_percentage,
        discount_amount: it.discount_amount ?? 0,
      }));
    }
    if (initialItem) return [initialItem];
    const firstProd = catalogProducts[0];
    return firstProd
      ? [
          {
            product_id: firstProd.id,
            sku: firstProd.sku,
            product_name: firstProd.name,
            ordered_quantity: 20,
            unit_cost: firstProd.cost_price ?? 1000,
            tax_percentage: firstProd.tax_percentage,
            discount_amount: 0,
          },
        ]
      : [];
  });

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const addLine = () => {
    const prod = catalogProducts[0];
    if (!prod) return;
    setItems((prev) => [
      ...prev,
      {
        product_id: prod.id,
        sku: prod.sku,
        product_name: prod.name,
        ordered_quantity: 10,
        unit_cost: prod.cost_price ?? 1000,
        tax_percentage: prod.tax_percentage,
        discount_amount: 0,
      },
    ]);
  };

  const updateLineProduct = (idx: number, prodId: number) => {
    const prod = catalogProducts.find((p) => p.id === prodId);
    if (!prod) return;
    setItems((prev) =>
      prev.map((row, i) =>
        i === idx
          ? {
              ...row,
              product_id: prod.id,
              sku: prod.sku,
              product_name: prod.name,
              unit_cost: prod.cost_price ?? row.unit_cost,
              tax_percentage: prod.tax_percentage,
            }
          : row
      )
    );
  };

  const updateLineField = (
    idx: number,
    field: 'ordered_quantity' | 'unit_cost' | 'tax_percentage',
    val: number
  ) => {
    setItems((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [field]: val } : row))
    );
  };

  const rawSubtotal = items.reduce(
    (sum, it) => sum + it.ordered_quantity * (it.unit_cost ?? 0),
    0
  );
  const discVal = canViewCost ? Math.max(0, Number(discountAmount) || 0) : 0;
  const estimatedTax = items.reduce((sum, it) => {
    const lineSub = it.ordered_quantity * (it.unit_cost ?? 0);
    const shareDisc = rawSubtotal > 0 ? discVal * (lineSub / rawSubtotal) : 0;
    const taxable = Math.max(0, lineSub - shareDisc);
    return sum + taxable * (it.tax_percentage / 100);
  }, 0);
  const grandTotal = Math.max(0, rawSubtotal - discVal + estimatedTax);

  const submitForm = async (submitForApproval: boolean) => {
    setErrorMsg(null);
    if (!supplierId) {
      setErrorMsg('Select an active supplier.');
      return;
    }
    if (items.length === 0) {
      setErrorMsg('Add at least one product line item.');
      return;
    }
    for (const it of items) {
      if (it.ordered_quantity < 1 || (canViewCost && (it.unit_cost ?? 0) < 0)) {
        setErrorMsg(`Invalid quantity or cost on ${it.sku}.`);
        return;
      }
    }
    if (canViewCost && discVal > rawSubtotal) {
      setErrorMsg('Discount cannot exceed subtotal.');
      return;
    }

    const sanitizedItems: PurchaseOrderItemInput[] = canViewCost
      ? items
      : items.map(({ unit_cost: _uc, ...rest }) => rest);

    setSubmitting(true);
    try {
      if (mode === 'create') {
        const created = await createPurchaseOrderV2Api({
          supplier_id: Number(supplierId),
          branch_id: branchId,
          expected_delivery_date: expectedDate || null,
          discount_amount: discVal,
          notes: notes.trim() || undefined,
          source: initialSource || (initialItem ? 'Replenishment' : 'Manual'),
          submit_for_approval: submitForApproval,
          items: sanitizedItems,
        });
        onSaved(
          created,
          `Purchase Order ${created.po_number} ${
            submitForApproval ? 'submitted for approval' : 'saved as Draft'
          }.`
        );
      } else if (existingPo) {
        const updated = await updateDraftPurchaseOrderApi(existingPo.id, {
          supplier_id: Number(supplierId),
          branch_id: branchId,
          expected_delivery_date: expectedDate || null,
          discount_amount: discVal,
          notes: notes.trim() || undefined,
          items: sanitizedItems,
        });
        onSaved(updated, `Draft PO ${updated.po_number} updated.`);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Unable to save purchase order.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    submitForm(false);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
    >
      <div className="max-h-[92vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              {mode === 'create'
                ? 'Create Purchase Order'
                : `Edit Draft PO · ${existingPo?.po_number}`}
            </h3>
            <p className="text-xs text-slate-500">
              Select vendor, destination branch, and item quantities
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

        <form onSubmit={handleFormSubmit} className="space-y-4 p-5">
          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Supplier *
              </label>
              <select
                value={supplierId}
                onChange={(e) => setSupplierId(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {activeSuppliers.map((s) => (
                  <option key={s.id} value={String(s.id)}>
                    {s.code} · {s.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Destination Branch *
              </label>
              <select
                value={branchId}
                disabled={Boolean(userBranchId)}
                onChange={(e) => setBranchId(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none disabled:bg-slate-50"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Expected Delivery Date
              </label>
              <input
                type="date"
                value={expectedDate}
                onChange={(e) => setExpectedDate(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          {/* Line Items */}
          <div className="rounded-md border border-slate-200">
            <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50/70 px-3 py-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Order Line Items
              </span>
              <button
                type="button"
                onClick={addLine}
                className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
              >
                <Plus className="h-3 w-3" />
                Add Line
              </button>
            </div>

            <div className="divide-y divide-slate-100">
              {items.map((line, idx) => (
                <div
                  key={`${line.sku}-${idx}`}
                  className="grid grid-cols-1 gap-2 p-3 sm:grid-cols-12 sm:items-center"
                >
                  <div className={canViewCost ? 'sm:col-span-5' : 'sm:col-span-9'}>
                    <select
                      aria-label={`Product line ${idx + 1}`}
                      value={line.product_id ?? ''}
                      onChange={(e) => updateLineProduct(idx, Number(e.target.value))}
                      className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                    >
                      {catalogProducts.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.sku} · {p.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <input
                      type="number"
                      min={1}
                      aria-label="Order quantity"
                      value={line.ordered_quantity}
                      onChange={(e) =>
                        updateLineField(idx, 'ordered_quantity', Number(e.target.value) || 1)
                      }
                      className="h-8 w-full rounded-md border border-slate-200 px-2 text-right text-xs tabular-nums focus:border-blue-600 focus:outline-none"
                    />
                  </div>
                  {canViewCost && (
                    <>
                      <div className="sm:col-span-2">
                        <input
                          type="number"
                          min={0}
                          step="0.01"
                          aria-label="Unit cost"
                          value={line.unit_cost ?? 0}
                          onChange={(e) =>
                            updateLineField(idx, 'unit_cost', Number(e.target.value) || 0)
                          }
                          className="h-8 w-full rounded-md border border-slate-200 px-2 text-right text-xs tabular-nums focus:border-blue-600 focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2 text-right text-xs font-semibold text-slate-900 tabular-nums">
                        {formatCurrencyExact(line.ordered_quantity * (line.unit_cost ?? 0))}
                        <span className="block text-[10px] font-normal text-slate-400">
                          Tax {line.tax_percentage}%
                        </span>
                      </div>
                    </>
                  )}
                  <div className="sm:col-span-1 text-right">
                    {items.length > 1 && (
                      <button
                        type="button"
                        onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}
                        className="rounded p-1 text-slate-400 hover:text-rose-600"
                        aria-label="Remove line"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div
            className={`grid grid-cols-1 gap-4 ${canViewCost ? 'sm:grid-cols-2' : ''}`}
          >
            <div className="space-y-2">
              {canViewCost && (
                <>
                  <label className="block text-xs font-medium text-slate-700">
                    Order Discount (₹)
                  </label>
                  <input
                    type="number"
                    min={0}
                    step="0.01"
                    value={discountAmount}
                    onChange={(e) => setDiscountAmount(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </>
              )}
              <label className="block text-xs font-medium text-slate-700">Notes</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Delivery instructions or reference..."
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            {canViewCost && (
              <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3 space-y-1.5 text-xs tabular-nums">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal</span>
                  <span>{formatCurrencyExact(rawSubtotal)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Discount</span>
                  <span>-{formatCurrencyExact(discVal)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Estimated Tax</span>
                  <span>{formatCurrencyExact(estimatedTax)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-semibold text-slate-900">
                  <span>Total Purchase Amount</span>
                  <span>{formatCurrencyExact(grandTotal)}</span>
                </div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-3">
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
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-60"
            >
              {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save Draft
            </button>
            {mode === 'create' && (
              <button
                type="button"
                disabled={submitting}
                onClick={() => submitForm(true)}
                className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-60"
              >
                {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Submit for Approval
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
