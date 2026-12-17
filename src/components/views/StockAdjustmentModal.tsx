import { useState, type FormEvent } from 'react';
import { AlertCircle, AlertTriangle, Loader2, X } from 'lucide-react';
import type { InventoryItemRecord, MovementType } from '../../types/inventory';
import { ApiError, adjustInventoryApi } from '../../services/api';

interface StockAdjustmentModalProps {
  item: InventoryItemRecord;
  onClose: () => void;
  onAdjusted: (updated: InventoryItemRecord, message: string) => void;
}

const MOVEMENT_OPTIONS: {
  value: MovementType;
  label: string;
  direction: 'add' | 'deduct' | 'signed';
}[] = [
  { value: 'stock_adjustment', label: 'Stock adjustment (+/-)', direction: 'signed' },
  { value: 'purchase_received', label: 'Purchase received (+)', direction: 'add' },
  { value: 'return', label: 'Customer / vendor return (+)', direction: 'add' },
  { value: 'opening_stock', label: 'Opening stock (+)', direction: 'add' },
  { value: 'wastage_expiry', label: 'Wastage or expiry (-)', direction: 'deduct' },
  { value: 'transfer_in', label: 'Transfer in (+)', direction: 'add' },
  { value: 'transfer_out', label: 'Transfer out (-)', direction: 'deduct' },
];

export function StockAdjustmentModal({
  item,
  onClose,
  onAdjusted,
}: StockAdjustmentModalProps) {
  const [movementType, setMovementType] = useState<MovementType>('stock_adjustment');
  const [qtyInput, setQtyInput] = useState('');
  const [reason, setReason] = useState('');
  const [referenceId, setReferenceId] = useState('');
  const [minLevel, setMinLevel] = useState(String(item.minimum_stock_level));
  const [reorderLevel, setReorderLevel] = useState(String(item.reorder_level));
  const [confirmStep, setConfirmStep] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selectedMeta =
    MOVEMENT_OPTIONS.find((m) => m.value === movementType) ?? MOVEMENT_OPTIONS[0];

  const computeSignedDelta = (): number => {
    const parsed = Number(qtyInput);
    if (Number.isNaN(parsed) || !Number.isInteger(parsed)) return NaN;
    if (selectedMeta.direction === 'add') return Math.abs(parsed);
    if (selectedMeta.direction === 'deduct') return -Math.abs(parsed);
    return parsed;
  };

  const signedDelta = computeSignedDelta();
  const projectedQty = Number.isNaN(signedDelta)
    ? item.available_quantity
    : item.available_quantity + signedDelta;

  const validate = (): boolean => {
    if (Number.isNaN(signedDelta) || signedDelta === 0) {
      setErrorMsg('Enter a valid non-zero whole number for quantity change.');
      return false;
    }
    if (projectedQty < 0) {
      setErrorMsg(
        `Insufficient stock: resulting quantity (${projectedQty}) cannot be negative.`
      );
      return false;
    }
    if (
      (movementType === 'stock_adjustment' ||
        movementType === 'wastage_expiry' ||
        movementType === 'return') &&
      !reason.trim()
    ) {
      setErrorMsg('Provide a reason for this stock movement.');
      return false;
    }
    return true;
  };

  const handleReview = (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!validate()) return;
    setConfirmStep(true);
  };

  const handleConfirmSubmit = async () => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const res = await adjustInventoryApi({
        branch_id: item.branch_id,
        product_id: item.product_id,
        movement_type: movementType,
        quantity_change: signedDelta,
        reason: reason.trim() || undefined,
        reference_id: referenceId.trim() || undefined,
        minimum_stock_level: Number(minLevel),
        reorder_level: Number(reorderLevel),
      });
      onAdjusted(
        res.inventory,
        `Stock updated for ${item.sku} at ${item.branch_code}: ${res.movement.quantity_before} → ${res.movement.quantity_after} ${item.unit_of_measurement}.`
      );
    } catch (err) {
      setConfirmStep(false);
      setErrorMsg(err instanceof ApiError ? err.message : 'Stock adjustment failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="stock-adjust-title"
    >
      <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h2 id="stock-adjust-title" className="text-sm font-semibold text-slate-900">
              Controlled Stock Adjustment
            </h2>
            <p className="text-xs text-slate-500">
              {item.branch_code} · {item.product_name} ({item.sku})
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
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

          {/* Current -> Projected summary */}
          <div className="grid grid-cols-3 gap-2 rounded-md border border-slate-200 bg-slate-50/70 p-3 text-center">
            <div>
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Current
              </span>
              <span className="text-sm font-semibold text-slate-900 tabular-nums">
                {item.available_quantity}
              </span>
            </div>
            <div>
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Change
              </span>
              <span
                className={`text-sm font-semibold tabular-nums ${
                  Number.isNaN(signedDelta) || signedDelta === 0
                    ? 'text-slate-400'
                    : signedDelta > 0
                      ? 'text-emerald-700'
                      : 'text-rose-700'
                }`}
              >
                {Number.isNaN(signedDelta)
                  ? '—'
                  : signedDelta > 0
                    ? `+${signedDelta}`
                    : signedDelta}
              </span>
            </div>
            <div>
              <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                After
              </span>
              <span
                className={`text-sm font-semibold tabular-nums ${
                  projectedQty < 0 ? 'text-rose-700' : 'text-slate-900'
                }`}
              >
                {projectedQty}
              </span>
            </div>
          </div>

          {!confirmStep ? (
            <form onSubmit={handleReview} className="space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Movement Type
                </label>
                <select
                  value={movementType}
                  onChange={(e) => {
                    setMovementType(e.target.value as MovementType);
                    setErrorMsg(null);
                  }}
                  className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                >
                  {MOVEMENT_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    {selectedMeta.direction === 'signed'
                      ? 'Quantity (+/-)'
                      : 'Quantity'}
                  </label>
                  <input
                    type="number"
                    step={1}
                    value={qtyInput}
                    onChange={(e) => setQtyInput(e.target.value)}
                    placeholder={selectedMeta.direction === 'signed' ? 'e.g. 15 or -4' : 'e.g. 10'}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-700">
                    Reference (Optional)
                  </label>
                  <input
                    type="text"
                    value={referenceId}
                    onChange={(e) => setReferenceId(e.target.value)}
                    placeholder="e.g. AUDIT-NOV-29"
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Reason / Audit Note
                </label>
                <textarea
                  rows={2}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Describe cycle count variance, damage, or restock source..."
                  className="w-full rounded-md border border-slate-200 px-2.5 py-1.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-600">
                    Min Stock Level
                  </label>
                  <input
                    type="number"
                    min={0}
                    value={minLevel}
                    onChange={(e) => setMinLevel(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-600">
                    Reorder Level
                  </label>
                  <input
                    type="number"
                    min={0}
                    value={reorderLevel}
                    onChange={(e) => setReorderLevel(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-3">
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
                  Review Adjustment
                </button>
              </div>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="flex items-start gap-2.5 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <p className="font-semibold">Confirm inventory adjustment</p>
                  <p className="mt-0.5">
                    This will record a permanent{' '}
                    <strong>{selectedMeta.label}</strong> movement of{' '}
                    <strong>
                      {signedDelta > 0 ? `+${signedDelta}` : signedDelta}
                    </strong>{' '}
                    units for <strong>{item.sku}</strong> at{' '}
                    <strong>{item.branch_name}</strong>.
                  </p>
                  {reason.trim() && (
                    <p className="mt-1 text-[11px] text-amber-700">
                      Reason: {reason.trim()}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2">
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
                  onClick={handleConfirmSubmit}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Confirm &amp; Save
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
