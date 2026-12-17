import { ChevronLeft, ChevronRight, Info, Receipt } from 'lucide-react';
import type { AnalyticsBill } from '../../types/analytics';
import { formatCurrencyExact } from '../../utils/formatters';

interface RecentBillsTableProps {
  bills: AnalyticsBill[];
  total: number;
  page: number;
  totalPages: number;
  loading?: boolean;
  canViewProfit?: boolean;
  onPageChange: (nextPage: number) => void;
  onCancelBill?: (billId: number) => void;
}

export function RecentBillsTable({
  bills,
  total,
  page,
  totalPages,
  loading = false,
  canViewProfit = true,
  onPageChange,
  onCancelBill,
}: RecentBillsTableProps) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <Receipt className="h-4 w-4 text-slate-400" />
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Recent Completed Bills
            </h2>
            <p className="text-xs text-slate-500">
              Verified POS transactions excluding cancelled and voided bills
            </p>
          </div>
        </div>
        <span className="text-xs font-medium text-slate-500 tabular-nums">
          {total} completed bills
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[780px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">Bill # &amp; Date</th>
              <th className="px-3 py-2.5">Branch</th>
              <th className="px-3 py-2.5">Customer / Cashier</th>
              <th className="px-3 py-2.5">Items</th>
              <th className="px-3 py-2.5 text-right">Net Sales</th>
              <th className="px-3 py-2.5 text-right">Discount / Tax</th>
              {canViewProfit && <th className="px-3 py-2.5 text-right">Gross Profit</th>}
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {loading ? (
              <tr>
                <td colSpan={canViewProfit ? 8 : 7} className="px-4 py-6 text-center text-slate-500">
                  Loading completed sales bills...
                </td>
              </tr>
            ) : bills.length === 0 ? (
              <tr>
                <td colSpan={canViewProfit ? 8 : 7} className="px-4 py-6 text-center text-slate-500">
                  No completed POS bills in this date range and branch filter.
                </td>
              </tr>
            ) : (
              bills.map((bill) => (
                <tr key={bill.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5">
                    <div className="font-mono font-semibold text-slate-900">
                      {bill.bill_number}
                    </div>
                    <div className="text-[11px] text-slate-500 tabular-nums">
                      {new Date(bill.created_at).toLocaleString('en-IN', {
                        day: '2-digit',
                        month: 'short',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-slate-700">
                    <span className="font-mono text-[11px] text-slate-400 mr-1">
                      {bill.branch_code}
                    </span>
                    {bill.branch_name}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="font-medium text-slate-800">{bill.customer_name}</div>
                    <div className="text-[11px] text-slate-500">
                      {bill.cashier_name} · {bill.payment_method}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 max-w-[200px] text-[11px] text-slate-600">
                    <div className="truncate">
                      {bill.items.map((it) => `${it.quantity}× ${it.sku}`).join(', ')}
                    </div>
                    <div className="text-[10px] text-slate-400">
                      {bill.items.reduce((s, i) => s + i.quantity, 0)} units
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                    {formatCurrencyExact(bill.net_sales)}
                    <div className="text-[10px] font-normal text-slate-400">
                      Total {formatCurrencyExact(bill.total_amount)}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right text-[11px] text-slate-600 tabular-nums">
                    <div>Disc: {formatCurrencyExact(bill.discount_amount)}</div>
                    <div>Tax: {formatCurrencyExact(bill.tax_amount)}</div>
                  </td>
                  {canViewProfit && (
                    <td className="px-3 py-2.5 text-right font-medium text-emerald-700 tabular-nums">
                      <span>
                        {bill.gross_profit !== null
                          ? formatCurrencyExact(bill.gross_profit)
                          : '—'}
                      </span>
                      {bill.profit_is_estimated && bill.gross_profit !== null && (
                        <span
                          title="Estimated using current product cost"
                          className="ml-1 inline-flex items-center gap-0.5 rounded bg-amber-50 px-1 py-0.5 text-[9px] font-medium text-amber-700"
                        >
                          <Info className="h-2.5 w-2.5" />
                          Est.
                        </span>
                      )}
                    </td>
                  )}
                  <td className="px-4 py-2.5 text-right">
                    {onCancelBill && bill.status === 'Paid' ? (
                      <button
                        type="button"
                        onClick={() => onCancelBill(bill.id)}
                        className="rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
                      >
                        Void
                      </button>
                    ) : (
                      <span className="inline-flex rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                        {bill.status}
                      </span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2.5 text-xs text-slate-500">
        <span className="tabular-nums">
          Page {page} of {totalPages} · {total} bills
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
            aria-label="Previous bills page"
            className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
            aria-label="Next bills page"
            className="inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white text-slate-600 hover:bg-slate-50 disabled:opacity-40"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </section>
  );
}
