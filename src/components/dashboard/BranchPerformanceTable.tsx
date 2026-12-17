import { ArrowUpRight } from 'lucide-react';
import {
  formatCurrencyCompact,
  formatNumber,
  formatPercent,
} from '../../utils/formatters';

interface BranchRow {
  id: string;
  code: string;
  fullName: string;
  city: string;
  status: 'Optimal' | 'Attention' | 'Peak Load';
  actualSales: number;
  targetSales: number;
  grossMarginPct: number;
  growthPct: number;
  orders: number;
  attainmentPct: number;
}

interface BranchPerformanceTableProps {
  branches: BranchRow[];
  selectedBranchId: string;
  onSelectBranch: (branchId: string) => void;
  onViewDetails?: () => void;
}

export function BranchPerformanceTable({
  branches,
  selectedBranchId,
  onSelectBranch,
  onViewDetails,
}: BranchPerformanceTableProps) {
  return (
    <section className="flex h-full flex-col rounded-lg border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Branch Performance</h2>
          <p className="text-xs text-slate-500">
            Click a row to filter dashboard scope by store
          </p>
        </div>

        <div className="flex items-center gap-3">
          {selectedBranchId !== 'all' && (
            <button
              type="button"
              onClick={() => onSelectBranch('all')}
              className="text-xs font-medium text-blue-600 hover:text-blue-700"
            >
              Reset
            </button>
          )}
          {onViewDetails && (
            <button
              type="button"
              onClick={onViewDetails}
              className="text-xs font-medium text-slate-600 hover:text-slate-900"
            >
              Full view →
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-x-auto">
        <table className="w-full min-w-[560px] border-collapse text-left">
          <thead>
            <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <th className="px-4 py-2.5">Branch</th>
              <th className="px-3 py-2.5 text-right">Revenue</th>
              <th className="px-3 py-2.5">Quota</th>
              <th className="px-3 py-2.5 text-right">Margin</th>
              <th className="px-3 py-2.5 text-right">Orders</th>
              <th className="px-4 py-2.5 text-right">State</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-xs">
            {branches.map((branch) => {
              const isSelected = selectedBranchId === branch.id;
              const barWidth = Math.min(100, branch.attainmentPct);

              return (
                <tr
                  key={branch.id}
                  onClick={() => onSelectBranch(isSelected ? 'all' : branch.id)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? 'bg-blue-50/70' : 'hover:bg-slate-50/80'
                  }`}
                >
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] font-medium text-slate-400">
                        {branch.code}
                      </span>
                      <span className="font-medium text-slate-900">{branch.fullName}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    <span className="font-semibold text-slate-900">
                      {formatCurrencyCompact(branch.actualSales)}
                    </span>
                    <span className="ml-1.5 inline-flex items-center text-[10px] font-medium text-emerald-700">
                      <ArrowUpRight className="h-2.5 w-2.5" />
                      {formatPercent(branch.growthPct)}
                    </span>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full rounded-full ${
                            branch.attainmentPct >= 100 ? 'bg-blue-600' : 'bg-amber-500'
                          }`}
                          style={{ width: `${barWidth}%` }}
                        />
                      </div>
                      <span className="text-[11px] font-medium text-slate-700 tabular-nums">
                        {branch.attainmentPct}%
                      </span>
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-medium text-slate-700 tabular-nums">
                    {formatPercent(branch.grossMarginPct)}
                  </td>
                  <td className="px-3 py-2.5 text-right text-slate-600 tabular-nums">
                    {formatNumber(branch.orders)}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <span
                      className={`inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        branch.status === 'Optimal'
                          ? 'bg-emerald-50 text-emerald-700'
                          : branch.status === 'Peak Load'
                            ? 'bg-blue-50 text-blue-700'
                            : 'bg-amber-50 text-amber-700'
                      }`}
                    >
                      {branch.status}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
