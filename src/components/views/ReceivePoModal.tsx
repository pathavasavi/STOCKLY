import { useState, type FormEvent } from 'react';
import { AlertCircle, AlertTriangle, Loader2, PackageCheck, X } from 'lucide-react';
import type { PurchaseOrderDetail } from '../../types/purchasing';
import { ApiError, receivePurchaseOrderApi } from '../../services/api';

interface ReceivePoModalProps {
  po: PurchaseOrderDetail;
  canOverReceive: boolean;
  onClose: () => void;
  onReceived: (updated: PurchaseOrderDetail, message: string) => void;
}

export function ReceivePoModal({
  po,
  canOverReceive,
  onClose,
  onReceived,
}: ReceivePoModalProps) {
  const [quantities, setQuantities] = useState<Record<number, number>>(() => {
    const init: Record<number, number> = {};
    for (const item of po.items) {
      init[item.id] = item.remaining_quantity;
    }
    return init;
  });
  const [deliveryRef, setDeliveryRef] = useState('');
  const [notes, setNotes] = useState('');
  const [allowOverReceipt, setAllowOverReceipt] = useState(false);
  const [confirmStep, setConfirmStep] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selectedLines = po.items
    .map((it) => ({
      item: it,
      qty: Number(quantities[it.id] ?? 0),
    }))
    .filter((entry) => entry.qty > 0);

  const validate = (): boolean => {
    if (selectedLines.length === 0) {
      setErrorMsg('Enter a quantity > 0 for at least one line item.');
      return false;
    }
    for (const { item, qty } of selectedLines) {
      if (!Number.isInteger(qty) || qty < 1) {
        setErrorMsg(`Quantity for ${item.sku} must be a positive whole number.`);
        return false;
      }
      if (qty > item.remaining_quantity && !allowOverReceipt) {
        setErrorMsg(
          `Cannot receive ${qty} of ${item.sku}: only ${item.remaining_quantity} remaining.`
        );
        return false;
      }
    }
    return true;
  };

  const handleReview = (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!validate()) return;
    setConfirmStep(true);
  };

  const handleConfirmReceive = async () => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const updated = await receivePurchaseOrderApi(po.id, {
        delivery_reference: deliveryRef.trim() || undefined,
        notes: notes.trim() || undefined,
        allow_over_receipt: allowOverReceipt,
        items: selectedLines.map((l) => ({
          po_item_id: l.item.id,
          quantity_received: l.qty,
        })),
      });
      const totalAdded = selectedLines.reduce((s, l) => s + l.qty, 0);
      onReceived(
        updated,
        `Received ${totalAdded} unit(s) on ${updated.po_number} (Status: ${updated.status}).`
      );
    } catch (err) {
      setConfirmStep(false);
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to record receipt.');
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
      <div className="w-full max-w-lg rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <PackageCheck className="h-4 w-4 text-emerald-600" />
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                Receive Goods · {po.po_number}
              </h3>
              <p className="text-xs text-slate-500">
                Destination: {po.branch_name} · Supplier: {po.supplier}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
            >
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {!confirmStep ? (
            <form onSubmit={handleReview} className="space-y-3">
              <div className="divide-y divide-slate-100 rounded-md border border-slate-200">
                {po.items.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-3 px-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium text-slate-900">
                        {item.product_name}
                      </p>
                      <p className="font-mono text-[11px] text-slate-500">
                        {item.sku} · Ordered {item.ordered_quantity} · Received{' '}
                        {item.received_quantity} · Remaining {item.remaining_quantity}
                      </p>
                    </div>
                    <input
                      type="number"
                      min={0}
                      max={allowOverReceipt ? undefined : item.remaining_quantity}
                      value={quantities[item.id] ?? 0}
                      onChange={(e) =>
                        setQuantities((prev) => ({
                          ...prev,
                          [item.id]: Number(e.target.value) || 0,
                        }))
                      }
                      aria-label={`Receive qty for ${item.sku}`}
                      className="h-8 w-20 shrink-0 rounded-md border border-slate-200 px-2 text-right text-xs font-semibold tabular-nums focus:border-blue-600 focus:outline-none"
                    />
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Delivery / Challan Ref (Optional)
                  </label>
                  <input
                    type="text"
                    value={deliveryRef}
                    onChange={(e) => setDeliveryRef(e.target.value)}
                    placeholder="e.g., CHL-2026-881"
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Receiving Note
                  </label>
                  <input
                    type="text"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Packaging condition, carrier..."
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>

              {canOverReceive && (
                <label className="flex items-center gap-2 text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={allowOverReceipt}
                    onChange={(e) => setAllowOverReceipt(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-slate-300 text-blue-600"
                  />
                  <span>Authorize over-receipt above ordered quantity (Admin only)</span>
                </label>
              )}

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
                  className="h-8 rounded-md bg-blue-600 px-3.5 text-xs font-medium text-white hover:bg-blue-700"
                >
                  Review Receipt
                </button>
              </div>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start gap-2.5 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <p className="font-semibold">Confirm inventory receipt</p>
                  <p className="mt-0.5">
                    This will add{' '}
                    <strong>
                      {selectedLines.reduce((s, l) => s + l.qty, 0)} units
                    </strong>{' '}
                    into <strong>{po.branch_name}</strong> inventory and record{' '}
                    <code>PURCHASE_RECEIVED</code> stock movements.
                  </p>
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setConfirmStep(false)}
                  className="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Back
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleConfirmReceive}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-emerald-600 px-3.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
                >
                  {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Confirm &amp; Receive
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
