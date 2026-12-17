import { useState, type FormEvent } from 'react';
import { AlertCircle, Loader2, X } from 'lucide-react';
import type { ProductRecord, ProductStatus } from '../../types/inventory';
import type { Branch } from '../../types/retail';
import { ApiError, createProductApi, updateProductApi } from '../../services/api';

interface ProductModalProps {
  mode: 'create' | 'edit';
  product?: ProductRecord | null;
  branches: Branch[];
  defaultBranchId: string;
  onClose: () => void;
  onSaved: (product: ProductRecord, message: string) => void;
}

const DEFAULT_CATEGORIES = [
  'Apparel',
  'Electronics',
  'Home & Living',
  'Footwear',
  'Accessories',
  'Chocolates',
  'Sweets',
  'Dry fruits',
  'Cakes and bakery products',
  'Decorative lights',
  'Christmas trees and decorations',
  'Gifts',
  'Dates',
  'Puja items',
  'Rice',
  'Jaggery',
  'Sesame',
  'Sugar',
  'Fruits',
  'Related groceries',
  'Seasonal festival products',
];

const DEFAULT_UOMS = ['pcs', 'pair', 'set', 'box', 'kg', 'ltr'];

export function ProductModal({
  mode,
  product,
  branches,
  defaultBranchId,
  onClose,
  onSaved,
}: ProductModalProps) {
  const [name, setName] = useState(product?.name ?? '');
  const [sku, setSku] = useState(product?.sku ?? '');
  const [barcode, setBarcode] = useState(product?.barcode ?? '');
  const [category, setCategory] = useState(product?.category ?? DEFAULT_CATEGORIES[0]);
  const [brand, setBrand] = useState(product?.brand ?? '');
  const [uom, setUom] = useState(product?.unit_of_measurement ?? 'pcs');
  const [costPrice, setCostPrice] = useState(
    product?.cost_price != null ? String(product.cost_price) : ''
  );
  const [sellingPrice, setSellingPrice] = useState(
    product?.selling_price != null ? String(product.selling_price) : ''
  );
  const [taxPct, setTaxPct] = useState(
    product?.tax_percentage != null ? String(product.tax_percentage) : '12'
  );
  const [status, setStatus] = useState<ProductStatus>(product?.status ?? 'active');

  // Optional opening stock on creation
  const [initialBranchId, setInitialBranchId] = useState(
    defaultBranchId !== 'all' ? defaultBranchId : branches[0]?.id ?? 'br-mum'
  );
  const [openingQty, setOpeningQty] = useState('0');
  const [minLevel, setMinLevel] = useState('10');
  const [reorderLevel, setReorderLevel] = useState('25');

  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const validate = (): boolean => {
    if (!name.trim() || !sku.trim() || !barcode.trim() || !brand.trim() || !category.trim()) {
      setErrorMsg('Product name, SKU, barcode, category, and brand are required.');
      return false;
    }
    const cost = Number(costPrice);
    const sell = Number(sellingPrice);
    const tax = Number(taxPct);
    if (Number.isNaN(cost) || cost < 0) {
      setErrorMsg('Cost price must be 0 or greater.');
      return false;
    }
    if (Number.isNaN(sell) || sell <= 0) {
      setErrorMsg('Selling price must be greater than 0.');
      return false;
    }
    if (sell < cost) {
      setErrorMsg('Selling price cannot be lower than cost price.');
      return false;
    }
    if (Number.isNaN(tax) || tax < 0 || tax > 100) {
      setErrorMsg('Tax percentage must be between 0 and 100.');
      return false;
    }
    if (mode === 'create') {
      const qty = Number(openingQty);
      if (Number.isNaN(qty) || qty < 0 || !Number.isInteger(qty)) {
        setErrorMsg('Opening stock quantity must be a whole number >= 0.');
        return false;
      }
    }
    return true;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!validate()) return;

    setSubmitting(true);
    try {
      if (mode === 'create') {
        const qty = Number(openingQty) || 0;
        const created = await createProductApi({
          name: name.trim(),
          sku: sku.trim().toUpperCase(),
          barcode: barcode.trim(),
          category: category.trim(),
          brand: brand.trim(),
          unit_of_measurement: uom.trim(),
          cost_price: Number(costPrice),
          selling_price: Number(sellingPrice),
          tax_percentage: Number(taxPct),
          status,
          initial_stock: { [initialBranchId]: qty },
          minimum_stock_level: Number(minLevel) || 10,
          reorder_level: Number(reorderLevel) || 25,
        });
        onSaved(created, `Product ${created.sku} created successfully.`);
      } else if (product) {
        const updated = await updateProductApi(product.id, {
          name: name.trim(),
          sku: sku.trim().toUpperCase(),
          barcode: barcode.trim(),
          category: category.trim(),
          brand: brand.trim(),
          unit_of_measurement: uom.trim(),
          cost_price: Number(costPrice),
          selling_price: Number(sellingPrice),
          tax_percentage: Number(taxPct),
          status,
        });
        onSaved(updated, `Product ${updated.sku} updated successfully.`);
      }
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Unable to save product.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="product-modal-title"
    >
      <div className="w-full max-w-xl rounded-lg border border-slate-200 bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h2 id="product-modal-title" className="text-sm font-semibold text-slate-900">
              {mode === 'create' ? 'Add New Product' : `Edit Product · ${product?.sku}`}
            </h2>
            <p className="text-xs text-slate-500">
              SKU and barcode must be unique across the catalog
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
            <div className="sm:col-span-2">
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Product Name *
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g., Merino Wool Crewneck Sweater"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">SKU *</label>
              <input
                type="text"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                placeholder="e.g., APP-2045"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 font-mono text-xs text-slate-900 uppercase focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Barcode (EAN/UPC) *
              </label>
              <input
                type="text"
                value={barcode}
                onChange={(e) => setBarcode(e.target.value)}
                placeholder="e.g., 8901425002045"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 font-mono text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Category *</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {DEFAULT_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Brand *</label>
              <input
                type="text"
                value={brand}
                onChange={(e) => setBrand(e.target.value)}
                placeholder="e.g., Vantage Studio"
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Unit of Measurement
              </label>
              <select
                value={uom}
                onChange={(e) => setUom(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                {DEFAULT_UOMS.map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Status</label>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as ProductStatus)}
                className="h-8 w-full rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-900 focus:border-blue-600 focus:outline-none"
              >
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Cost Price (₹) *
              </label>
              <input
                type="number"
                min={0}
                step="0.01"
                value={costPrice}
                onChange={(e) => setCostPrice(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Selling Price (₹) *
              </label>
              <input
                type="number"
                min={0.01}
                step="0.01"
                value={sellingPrice}
                onChange={(e) => setSellingPrice(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Tax (%)
              </label>
              <input
                type="number"
                min={0}
                max={100}
                step="0.5"
                value={taxPct}
                onChange={(e) => setTaxPct(e.target.value)}
                className="h-8 w-full rounded-md border border-slate-200 px-2.5 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
              />
            </div>
          </div>

          {mode === 'create' && (
            <div className="rounded-md border border-slate-200 bg-slate-50/70 p-3 space-y-2.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Optional Initial Branch Opening Stock
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
                <div className="sm:col-span-2">
                  <label className="mb-1 block text-[11px] text-slate-600">Branch</label>
                  <select
                    value={initialBranchId}
                    onChange={(e) => setInitialBranchId(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-800 focus:border-blue-600 focus:outline-none"
                  >
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.code} · {b.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-600">Opening Qty</label>
                  <input
                    type="number"
                    min={0}
                    value={openingQty}
                    onChange={(e) => setOpeningQty(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-600">Reorder Level</label>
                  <input
                    type="number"
                    min={0}
                    value={reorderLevel}
                    onChange={(e) => setReorderLevel(e.target.value)}
                    className="h-8 w-full rounded-md border border-slate-200 bg-white px-2 text-xs text-slate-900 tabular-nums focus:border-blue-600 focus:outline-none"
                  />
                </div>
              </div>
              <input type="hidden" value={minLevel} onChange={(e) => setMinLevel(e.target.value)} />
            </div>
          )}

          <div className="flex items-center justify-end gap-2 border-t border-slate-100 pt-3">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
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
              {mode === 'create' ? 'Create Product' : 'Save Changes'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
