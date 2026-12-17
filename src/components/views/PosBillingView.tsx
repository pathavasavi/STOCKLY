import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  Barcode,
  CheckCircle2,
  Loader2,
  Minus,
  Plus,
  Printer,
  Receipt,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import type { PosBill } from '../../types/auth';
import type { ProductRecord } from '../../types/inventory';
import type { Branch, ProductPerformance } from '../../types/retail';
import {
  ApiError,
  createPosBillApi,
  fetchPosBillsApi,
  fetchProductsApi,
  lookupProductByBarcodeApi,
} from '../../services/api';
import { formatCurrencyExact } from '../../utils/formatters';

interface PosBillingViewProps {
  branches: Branch[];
  activeBranchId: string;
  userBranchId: string | null;
  products: ProductPerformance[];
}

interface CartLine {
  sku: string;
  productName: string;
  unitPrice: number;
  taxPercentage: number;
  quantity: number;
}

function generateCheckoutUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `pos-${Date.now()}-${Math.random().toString(16).slice(2, 14)}`;
}

export function PosBillingView({
  branches,
  activeBranchId,
  userBranchId,
  products,
}: PosBillingViewProps) {
  const defaultBranchId =
    userBranchId ?? (activeBranchId !== 'all' ? activeBranchId : branches[0]?.id ?? 'br-mum');

  const [billBranchId, setBillBranchId] = useState(defaultBranchId);
  const [skuSearch, setSkuSearch] = useState('');
  const [barcodeInput, setBarcodeInput] = useState('');
  const [catalogItems, setCatalogItems] = useState<ProductRecord[]>([]);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [customerName, setCustomerName] = useState('Walk-in Customer');
  const [customerPhone, setCustomerPhone] = useState('');
  const [paymentMethod, setPaymentMethod] = useState<'UPI' | 'Card' | 'Cash'>('UPI');

  const [bills, setBills] = useState<PosBill[]>([]);
  const [loadingBills, setLoadingBills] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [receiptBill, setReceiptBill] = useState<PosBill | null>(null);

  // Persist idempotency key across delayed responses or network retries for the same checkout attempt
  const checkoutKeyRef = useRef<string | null>(null);
  const checkoutSigRef = useRef<string | null>(null);
  const checkoutInFlightRef = useRef(false);

  useEffect(() => {
    if (userBranchId) {
      setBillBranchId(userBranchId);
    } else if (activeBranchId !== 'all') {
      setBillBranchId(activeBranchId);
    }
  }, [activeBranchId, userBranchId]);

  const loadCatalog = useCallback(async (branchScope: string) => {
    try {
      const res = await fetchProductsApi({
        status: 'active',
        branch_id: userBranchId ?? branchScope,
        page: 1,
        page_size: 50,
      });
      setCatalogItems(res.items);
    } catch {
      // keep mock fallback if API unavailable
    }
  }, [userBranchId]);

  const loadBills = async (branchScope: string) => {
    setLoadingBills(true);
    setErrorMsg(null);
    try {
      const data = await fetchPosBillsApi(userBranchId ?? branchScope);
      setBills(data);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to load POS bills.');
    } finally {
      setLoadingBills(false);
    }
  };

  useEffect(() => {
    loadBills(billBranchId);
    loadCatalog(billBranchId);
  }, [billBranchId, userBranchId, loadCatalog]);

  const filteredCatalog = useMemo(() => {
    const q = skuSearch.trim().toLowerCase();
    if (catalogItems.length > 0) {
      return catalogItems
        .filter(
          (p) =>
            !q ||
            p.name.toLowerCase().includes(q) ||
            p.sku.toLowerCase().includes(q) ||
            p.barcode.toLowerCase().includes(q) ||
            p.category.toLowerCase().includes(q)
        )
        .slice(0, 8)
        .map((p) => ({
          id: String(p.id),
          sku: p.sku,
          name: p.name,
          category: p.category,
          unitPrice: p.selling_price,
          taxPercentage: p.tax_percentage,
          availableStock: p.branch_stock ?? p.total_stock ?? 0,
          barcode: p.barcode,
        }));
    }
    return products
      .filter(
        (p) =>
          !q ||
          p.name.toLowerCase().includes(q) ||
          p.sku.toLowerCase().includes(q) ||
          p.category.toLowerCase().includes(q)
      )
      .slice(0, 8)
      .map((p) => ({
        id: p.id,
        sku: p.sku,
        name: p.name,
        category: p.category,
        unitPrice: p.unitPrice,
        taxPercentage: 12,
        availableStock: p.availableStock,
        barcode: undefined as string | undefined,
      }));
  }, [catalogItems, products, skuSearch]);

  const addToCart = (product: {
    sku: string;
    name: string;
    unitPrice: number;
    taxPercentage?: number;
  }) => {
    setCart((prev) => {
      const existing = prev.find((c) => c.sku === product.sku);
      if (existing) {
        return prev.map((c) =>
          c.sku === product.sku ? { ...c, quantity: c.quantity + 1 } : c
        );
      }
      return [
        ...prev,
        {
          sku: product.sku,
          productName: product.name,
          unitPrice: product.unitPrice,
          taxPercentage: product.taxPercentage ?? 12,
          quantity: 1,
        },
      ];
    });
  };

  const handleBarcodeAdd = async () => {
    if (!barcodeInput.trim()) return;
    setErrorMsg(null);
    try {
      const found = await lookupProductByBarcodeApi(
        barcodeInput.trim(),
        userBranchId ?? billBranchId
      );
      if (found.status !== 'active') {
        setErrorMsg(`Product ${found.sku} is inactive and cannot be billed.`);
        return;
      }
      if ((found.branch_stock ?? found.total_stock ?? 0) <= 0) {
        setErrorMsg(`${found.name} (${found.sku}) is out of stock at this branch.`);
        return;
      }
      addToCart({
        sku: found.sku,
        name: found.name,
        unitPrice: found.selling_price,
        taxPercentage: found.tax_percentage,
      });
      setBarcodeInput('');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Barcode not found.');
    }
  };

  const updateQty = (sku: string, delta: number) => {
    setCart((prev) =>
      prev
        .map((c) => (c.sku === sku ? { ...c, quantity: c.quantity + delta } : c))
        .filter((c) => c.quantity > 0)
    );
  };

  const subtotal =
    Math.round(
      cart.reduce((sum, item) => sum + item.quantity * item.unitPrice, 0) * 100
    ) / 100;
  const estimatedTax =
    Math.round(
      cart.reduce(
        (sum, item) =>
          sum +
          Math.round(item.quantity * item.unitPrice * (item.taxPercentage / 100) * 100) /
            100,
        0
      ) * 100
    ) / 100;
  const totalAmount = Math.round((subtotal + estimatedTax) * 100) / 100;

  const handleCheckout = async () => {
    if (checkoutInFlightRef.current || submitting) {
      return;
    }
    if (cart.length === 0) {
      setErrorMsg('Add at least one SKU to create a POS bill.');
      return;
    }

    const targetBranchId = userBranchId ?? billBranchId;
    const normalizedCustomer = customerName.trim() || 'Walk-in Customer';
    const normalizedPhone = customerPhone.trim() || undefined;
    const itemsPayload = cart.map((c) => ({
      sku: c.sku,
      product_name: c.productName,
      quantity: c.quantity,
      unit_price: c.unitPrice,
    }));

    const checkoutSignature = JSON.stringify({
      branch_id: targetBranchId,
      customer_name: normalizedCustomer,
      customer_phone: normalizedPhone ?? null,
      payment_method: paymentMethod,
      items: itemsPayload,
    });

    if (!checkoutKeyRef.current || checkoutSigRef.current !== checkoutSignature) {
      checkoutKeyRef.current = generateCheckoutUuid();
      checkoutSigRef.current = checkoutSignature;
    }
    const idempotencyKey = checkoutKeyRef.current;

    checkoutInFlightRef.current = true;
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const created = await createPosBillApi({
        branch_id: targetBranchId,
        customer_name: normalizedCustomer,
        customer_phone: normalizedPhone,
        payment_method: paymentMethod,
        idempotency_key: idempotencyKey,
        items: itemsPayload,
      });
      // Confirmed response received: clear key for the next checkout and show original receipt
      checkoutKeyRef.current = null;
      checkoutSigRef.current = null;
      setBills((prev) =>
        prev.some((existing) => existing.id === created.id) ? prev : [created, ...prev]
      );
      setCart([]);
      setCustomerName('Walk-in Customer');
      setCustomerPhone('');
      setSuccessMsg(`Bill ${created.bill_number} recorded (${formatCurrencyExact(created.total_amount)}).`);
      setReceiptBill(created);
      loadCatalog(billBranchId);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Key conflicted with another checkout; reset so next attempt gets a fresh key
        checkoutKeyRef.current = null;
        checkoutSigRef.current = null;
      }
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : 'Network error while recording POS bill. Click "Complete & Issue Bill" to safely retry with the same transaction key.'
      );
    } finally {
      checkoutInFlightRef.current = false;
      setSubmitting(false);
    }
  };

  const activeBranchName =
    branches.find((b) => b.id === billBranchId)?.name ?? billBranchId;

  return (
    <div className="space-y-4">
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

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left: Product Quick Pick */}
        <section className="xl:col-span-7 rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">POS Register Catalog</h2>
              <p className="text-xs text-slate-500">
                Active terminal: <strong className="text-slate-700">{activeBranchName}</strong>
              </p>
            </div>
            {!userBranchId && (
              <select
                aria-label="POS Billing Branch"
                value={billBranchId}
                onChange={(e) => setBillBranchId(e.target.value)}
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="border-b border-slate-100 px-4 py-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={skuSearch}
                onChange={(e) => setSkuSearch(e.target.value)}
                placeholder="Search SKU, name, category..."
                className="h-8 w-full rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-3 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
              />
            </div>
            <div className="flex gap-1.5">
              <div className="relative flex-1">
                <Barcode className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={barcodeInput}
                  onChange={(e) => setBarcodeInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleBarcodeAdd();
                  }}
                  placeholder="Scan barcode to add..."
                  aria-label="Scan barcode"
                  className="h-8 w-full rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 font-mono text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                />
              </div>
              <button
                type="button"
                onClick={handleBarcodeAdd}
                className="h-8 shrink-0 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Scan
              </button>
            </div>
          </div>

          <div className="divide-y divide-slate-100">
            {filteredCatalog.map((item) => (
              <div
                key={item.id}
                className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-slate-50/70"
              >
                <div className="min-w-0">
                  <div className="truncate text-xs font-medium text-slate-900">{item.name}</div>
                  <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-500">
                    <span className="font-mono">{item.sku}</span>
                    <span>·</span>
                    <span>{item.category}</span>
                    <span>·</span>
                    <span>{item.availableStock} in stock</span>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-xs font-semibold text-slate-900 tabular-nums">
                    {formatCurrencyExact(item.unitPrice)}
                  </span>
                  <button
                    type="button"
                    onClick={() => addToCart(item)}
                    disabled={catalogItems.length > 0 && item.availableStock <= 0}
                    className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
                  >
                    <Plus className="h-3 w-3" />
                    {catalogItems.length > 0 && item.availableStock <= 0 ? 'Out' : 'Add'}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Right: Current Bill Cart */}
        <section className="xl:col-span-5 rounded-lg border border-slate-200 bg-white flex flex-col">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <div className="flex items-center gap-2">
              <Receipt className="h-4 w-4 text-slate-500" />
              <h2 className="text-sm font-semibold text-slate-900">Current Bill</h2>
            </div>
            <span className="text-xs text-slate-500 tabular-nums">
              {cart.reduce((s, i) => s + i.quantity, 0)} items
            </span>
          </div>

          <div className="flex-1 divide-y divide-slate-100 px-4 py-2">
            {cart.length === 0 ? (
              <p className="py-8 text-center text-xs text-slate-400">
                Select products from the catalog to start a new bill.
              </p>
            ) : (
              cart.map((line) => (
                <div key={line.sku} className="flex items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-xs font-medium text-slate-900">
                      {line.productName}
                    </p>
                    <p className="font-mono text-[11px] text-slate-400">
                      {line.sku} · {formatCurrencyExact(line.unitPrice)} · {line.taxPercentage}% GST
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => updateQty(line.sku, -1)}
                      aria-label={`Decrease quantity for ${line.sku}`}
                      className="rounded border border-slate-200 p-1 text-slate-600 hover:bg-slate-50"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-6 text-center text-xs font-medium tabular-nums">
                      {line.quantity}
                    </span>
                    <button
                      type="button"
                      onClick={() => updateQty(line.sku, 1)}
                      aria-label={`Increase quantity for ${line.sku}`}
                      className="rounded border border-slate-200 p-1 text-slate-600 hover:bg-slate-50"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => updateQty(line.sku, -line.quantity)}
                      aria-label={`Remove ${line.sku}`}
                      className="ml-1 rounded p-1 text-slate-400 hover:text-rose-600"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="border-t border-slate-200 bg-slate-50/60 p-4 space-y-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="text"
                value={customerName}
                onChange={(e) => setCustomerName(e.target.value)}
                placeholder="Customer name"
                aria-label="Customer name"
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-800 focus:border-blue-600 focus:outline-none"
              />
              <select
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value as 'UPI' | 'Card' | 'Cash')}
                aria-label="Payment method"
                className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
              >
                <option value="UPI">UPI</option>
                <option value="Card">Card</option>
                <option value="Cash">Cash</option>
              </select>
            </div>

            <div className="space-y-1 text-xs tabular-nums">
              <div className="flex justify-between text-slate-500">
                <span>Subtotal</span>
                <span>{formatCurrencyExact(subtotal)}</span>
              </div>
              <div className="flex justify-between text-slate-500">
                <span>Estimated GST (SKU rates)</span>
                <span>{formatCurrencyExact(estimatedTax)}</span>
              </div>
              <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-semibold text-slate-900">
                <span>Total Payable</span>
                <span>{formatCurrencyExact(totalAmount)}</span>
              </div>
            </div>

            <button
              type="button"
              onClick={handleCheckout}
              disabled={submitting || cart.length === 0}
              className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-xl bg-[#6655E8] px-4 text-xs font-semibold text-white hover:bg-[#5746DB] shadow-[0_6px_18px_-6px_rgba(102,85,232,0.65)] disabled:cursor-not-allowed disabled:opacity-60 transition-colors"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Recording Bill...
                </>
              ) : (
                'Complete & Issue Bill'
              )}
            </button>
          </div>
        </section>
      </div>

      {/* Permitted Bills Table */}
      <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)] print:hidden">
        <div className="flex items-center justify-between border-b border-[#ECEEF6] px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-[#0B1020]">Branch POS Bills</h2>
            <p className="text-xs text-[#7C849E]">
              Permitted billing history scoped to your branch access
            </p>
          </div>
          <span className="text-xs font-medium text-[#7C849E] tabular-nums">
            {bills.length} bills
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] border-collapse text-left">
            <thead>
              <tr className="border-b border-[#ECEEF6] bg-[#F5F6FC]/80 text-[10px] font-semibold uppercase tracking-wider text-[#7C849E]">
                <th className="px-4 py-2.5">Bill #</th>
                <th className="px-3 py-2.5">Customer</th>
                <th className="px-3 py-2.5">Cashier</th>
                <th className="px-3 py-2.5">Branch</th>
                <th className="px-3 py-2.5">Payment</th>
                <th className="px-3 py-2.5 text-right">Total</th>
                <th className="px-3 py-2.5 text-right">Status</th>
                <th className="px-4 py-2.5 text-right">Receipt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-xs">
              {loadingBills ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-slate-500">
                    Loading bills...
                  </td>
                </tr>
              ) : bills.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-slate-500">
                    No POS bills recorded yet for this branch.
                  </td>
                </tr>
              ) : (
                bills.map((bill) => (
                  <tr key={bill.id} className="hover:bg-[#FAF9FF]">
                    <td className="px-4 py-2.5 font-mono font-semibold text-[#0B1020]">
                      {bill.bill_number}
                    </td>
                    <td className="px-3 py-2.5 text-[#0B1020]">{bill.customer_name}</td>
                    <td className="px-3 py-2.5 text-[#7C849E]">{bill.cashier_name}</td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-[#7C849E]">
                      {bill.branch_id}
                    </td>
                    <td className="px-3 py-2.5 text-[#7C849E]">{bill.payment_method}</td>
                    <td className="px-3 py-2.5 text-right font-semibold text-[#0B1020] tabular-nums">
                      {formatCurrencyExact(bill.total_amount)}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <span className="inline-flex rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
                        {bill.status}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => setReceiptBill(bill)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E4E7F2] bg-[#F5F6FC] px-2.5 py-1 text-[11px] font-medium text-[#6655E8] hover:border-[#6655E8] hover:bg-white transition-colors"
                      >
                        <Printer className="h-3 w-3" />
                        Print
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Printable Customer Receipt Modal */}
      {receiptBill && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="POS Receipt Preview"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1020]/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md overflow-hidden rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-[#ECEEF6] bg-[#0B1020] px-5 py-3.5 text-white print:hidden">
              <div className="flex items-center gap-2">
                <Receipt className="h-4 w-4 text-[#A99BFF]" />
                <span className="text-[13px] font-semibold">
                  Customer Receipt · {receiptBill.bill_number}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setReceiptBill(null)}
                className="rounded-lg p-1 text-[#7C849E] hover:bg-[#151C30] hover:text-white"
                aria-label="Close receipt preview"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div id="stockly-printable-receipt" className="p-6 text-[#0B1020] text-xs space-y-4">
              <div className="text-center border-b border-dashed border-slate-300 pb-3">
                <div className="text-base font-bold tracking-tight">STOCKLY Retail</div>
                <div className="text-[11px] text-slate-600 mt-0.5">
                  {branches.find((b) => b.id === receiptBill.branch_id)?.name ??
                    receiptBill.branch_id}
                </div>
                <div className="font-mono text-[11px] text-slate-500 mt-1">
                  Bill #{receiptBill.bill_number} ·{' '}
                  {new Date(receiptBill.created_at).toLocaleString('en-IN')}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-1 text-[11px] text-slate-600">
                <div>
                  <span className="text-slate-400">Customer:</span>{' '}
                  <span className="font-medium text-slate-900">{receiptBill.customer_name}</span>
                </div>
                <div className="text-right">
                  <span className="text-slate-400">Cashier:</span>{' '}
                  <span className="font-medium text-slate-900">{receiptBill.cashier_name}</span>
                </div>
                <div>
                  <span className="text-slate-400">Payment:</span>{' '}
                  <span className="font-medium text-slate-900">{receiptBill.payment_method}</span>
                </div>
                <div className="text-right">
                  <span className="text-slate-400">Status:</span>{' '}
                  <span className="font-semibold uppercase text-emerald-700">
                    {receiptBill.status}
                  </span>
                </div>
              </div>

              <table className="w-full border-collapse text-[11px]">
                <thead>
                  <tr className="border-y border-dashed border-slate-300 text-slate-500">
                    <th className="py-1.5 text-left font-semibold">Item</th>
                    <th className="py-1.5 text-right font-semibold">Qty</th>
                    <th className="py-1.5 text-right font-semibold">Rate</th>
                    <th className="py-1.5 text-right font-semibold">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {receiptBill.items.map((item) => (
                    <tr key={item.id}>
                      <td className="py-1.5 pr-2">
                        <div className="font-medium text-slate-900">{item.product_name}</div>
                        <div className="font-mono text-[10px] text-slate-400">{item.sku}</div>
                      </td>
                      <td className="py-1.5 text-right tabular-nums">{item.quantity}</td>
                      <td className="py-1.5 text-right tabular-nums">
                        {formatCurrencyExact(item.unit_price)}
                      </td>
                      <td className="py-1.5 text-right font-medium tabular-nums">
                        {formatCurrencyExact(item.line_total)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              <div className="border-t border-dashed border-slate-300 pt-3 space-y-1 text-[11px] tabular-nums">
                <div className="flex justify-between text-slate-600">
                  <span>Subtotal</span>
                  <span>{formatCurrencyExact(receiptBill.subtotal)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Tax</span>
                  <span>{formatCurrencyExact(receiptBill.tax_amount)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-1.5 text-sm font-bold text-[#0B1020]">
                  <span>Total Paid</span>
                  <span>{formatCurrencyExact(receiptBill.total_amount)}</span>
                </div>
              </div>

              <div className="pt-2 text-center text-[10px] text-slate-400 border-t border-dashed border-slate-200">
                Thank you for shopping with us · Powered by STOCKLY
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 border-t border-[#ECEEF6] bg-[#F5F6FC] px-5 py-3.5 print:hidden">
              <button
                type="button"
                onClick={() => setReceiptBill(null)}
                className="rounded-xl border border-[#DCE1F0] bg-white px-4 py-2 text-[12px] font-medium text-[#0B1020] hover:bg-slate-50"
              >
                Close
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#6655E8] px-4 py-2 text-[12px] font-semibold text-white hover:bg-[#5746DB] shadow-[0_4px_14px_rgba(102,85,232,0.4)]"
              >
                <Printer className="h-3.5 w-3.5" />
                Print Receipt
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
