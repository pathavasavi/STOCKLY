import { useEffect, useMemo, useState } from 'react';
import { ArrowUpDown, Search } from 'lucide-react';
import type { ProductPerformance } from '../../types/retail';
import { formatCurrencyExact, formatNumber, formatPercent } from '../../utils/formatters';

interface TopProductsTableProps {
  products: ProductPerformance[];
  externalSearch?: string;
  canViewProfit?: boolean;
}

type SortField = 'revenue' | 'unitsSold' | 'marginPct';

export function TopProductsTable({
  products,
  externalSearch = '',
  canViewProfit = true,
}: TopProductsTableProps) {
  const [searchQuery, setSearchQuery] = useState(externalSearch);
  const [categoryFilter, setCategoryFilter] = useState<string>('All');
  const [sortBy, setSortBy] = useState<SortField>('revenue');
  const [sortAsc, setSortAsc] = useState(false);

  useEffect(() => {
    setSearchQuery(externalSearch);
  }, [externalSearch]);

  const categories = useMemo(
    () => ['All', ...Array.from(new Set(products.map((p) => p.category)))],
    [products]
  );

  const filteredProducts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return products
      .filter((p) => {
        const matchesCategory = categoryFilter === 'All' || p.category === categoryFilter;
        const matchesQuery =
          !q ||
          p.name.toLowerCase().includes(q) ||
          p.sku.toLowerCase().includes(q) ||
          p.category.toLowerCase().includes(q);
        return matchesCategory && matchesQuery;
      })
      .sort((a, b) => {
        const diff = a[sortBy] - b[sortBy];
        return sortAsc ? diff : -diff;
      });
  }, [products, searchQuery, categoryFilter, sortBy, sortAsc]);

  const handleSort = (field: SortField) => {
    if (sortBy === field) {
      setSortAsc(!sortAsc);
    } else {
      setSortBy(field);
      setSortAsc(false);
    }
  };

  return (
    <section className="rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-col gap-2.5 border-b border-slate-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Product Catalog & Sales Velocity</h2>
          <p className="text-xs text-slate-500">
            {canViewProfit
              ? 'SKU-level unit volume, available stock, revenue contribution, and gross margin'
              : 'SKU-level unit volume, available stock, and revenue contribution'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter SKU or item..."
              aria-label="Filter products"
              className="h-8 w-44 rounded-md border border-slate-200 bg-slate-50/70 pl-8 pr-2.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter products by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 focus:border-blue-600 focus:outline-none"
          >
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat === 'All' ? 'All Categories' : cat}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">Product & SKU</th>
              <th className="px-3 py-2.5">Category</th>
              <th className="px-3 py-2.5 text-right">Stock</th>
              <th className="px-3 py-2.5 text-right">
                <button
                  type="button"
                  onClick={() => handleSort('unitsSold')}
                  className="inline-flex items-center gap-1 hover:text-slate-800"
                >
                  Units Sold
                  <ArrowUpDown className="h-3 w-3" />
                </button>
              </th>
              <th className="px-3 py-2.5 text-right">
                <button
                  type="button"
                  onClick={() => handleSort('revenue')}
                  className="inline-flex items-center gap-1 hover:text-[#0B1020]"
                >
                  Revenue
                  <ArrowUpDown className="h-3 w-3" />
                </button>
              </th>
              {canViewProfit && (
                <th className="px-3 py-2.5 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort('marginPct')}
                    className="inline-flex items-center gap-1 hover:text-[#0B1020]"
                  >
                    Margin
                    <ArrowUpDown className="h-3 w-3" />
                  </button>
                </th>
              )}
              <th className="px-4 py-2.5 text-right">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {filteredProducts.length === 0 ? (
              <tr>
                <td colSpan={canViewProfit ? 7 : 6} className="px-4 py-6 text-center text-slate-500">
                  No products match the current search or category filter.
                </td>
              </tr>
            ) : (
              filteredProducts.map((product) => (
                <tr key={product.id} className="hover:bg-[#FAF9FF]">
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-[#0B1020]">{product.name}</div>
                    <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-[#7C849E]">
                      <span className="font-mono">{product.sku}</span>
                      <span>·</span>
                      <span className="tabular-nums">{formatCurrencyExact(product.unitPrice)}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="inline-flex rounded border border-[#E4E7F2] bg-[#F5F6FC] px-1.5 py-0.5 text-[11px] font-medium text-[#0B1020]">
                      {product.category}
                    </span>
                  </td>
                  <td className="px-3 py-2.5 text-right text-[#0B1020] tabular-nums">
                    {formatNumber(product.availableStock)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-medium text-[#0B1020] tabular-nums">
                    {formatNumber(product.unitsSold)}
                  </td>
                  <td className="px-3 py-2.5 text-right font-semibold text-[#0B1020] tabular-nums">
                    {formatCurrencyExact(product.revenue)}
                  </td>
                  {canViewProfit && (
                    <td className="px-3 py-2.5 text-right text-[#6655E8] font-medium tabular-nums">
                      {formatPercent(product.marginPct)}
                    </td>
                  )}
                  <td className="px-4 py-2.5 text-right">
                    <span
                      className={`inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        product.stockStatus === 'In Stock'
                          ? 'bg-emerald-50 text-emerald-700'
                          : product.stockStatus === 'Low Stock'
                            ? 'bg-amber-50 text-amber-700'
                            : 'bg-rose-50 text-rose-700'
                      }`}
                    >
                      {product.stockStatus}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
