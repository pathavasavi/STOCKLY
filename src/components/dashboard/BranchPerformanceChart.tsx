import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { formatCurrencyCompact, formatCurrencyExact } from '../../utils/formatters';

interface BranchChartDatum {
  id: string;
  code: string;
  name: string;
  fullName: string;
  actualSales: number;
  targetSales: number;
  grossProfit: number;
  attainmentPct: number;
}

interface BranchPerformanceChartProps {
  data: BranchChartDatum[];
  selectedBranchId: string;
  onSelectBranch?: (branchId: string) => void;
}

interface BranchTooltipPayload {
  payload?: BranchChartDatum;
}

function CustomBranchTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: BranchTooltipPayload[];
}) {
  if (!active || !payload || payload.length === 0) return null;
  const item = payload[0]?.payload;
  if (!item) return null;

  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 shadow-md">
      <p className="mb-1 text-[11px] font-semibold text-slate-900">
        {item.code} · {item.fullName}
      </p>
      <div className="space-y-1 text-xs">
        <div className="flex items-center justify-between gap-4">
          <span className="text-slate-500">Actual Sales</span>
          <span className="font-semibold text-slate-900 tabular-nums">
            {formatCurrencyExact(item.actualSales)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-slate-500">Target</span>
          <span className="font-medium text-slate-700 tabular-nums">
            {formatCurrencyExact(item.targetSales)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-4 border-t border-slate-100 pt-1">
          <span className="text-slate-500">Attainment</span>
          <span
            className={`font-semibold tabular-nums ${
              item.attainmentPct >= 100 ? 'text-emerald-700' : 'text-amber-700'
            }`}
          >
            {item.attainmentPct}%
          </span>
        </div>
      </div>
    </div>
  );
}

export function BranchPerformanceChart({
  data,
  selectedBranchId,
  onSelectBranch,
}: BranchPerformanceChartProps) {
  return (
    <section className="rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
      <div className="flex items-center justify-between border-b border-[#ECEEF6] px-5 py-3.5">
        <div>
          <h2 className="text-sm font-semibold text-[#0B1020]">
            Branch Revenue vs Target Quota
          </h2>
          <p className="text-xs text-[#7C849E]">
            Click a bar to filter dashboard scope by store
          </p>
        </div>
        {selectedBranchId !== 'all' && onSelectBranch && (
          <button
            type="button"
            onClick={() => onSelectBranch('all')}
            className="text-xs font-semibold text-[#6655E8] hover:text-[#5746DB]"
          >
            Reset filter
          </button>
        )}
      </div>

      <div className="p-4">
        {data.length === 0 ? (
          <div className="flex h-64 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50/50 text-xs text-slate-500">
            No branch performance data available for the selected scope.
          </div>
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data}
                margin={{ top: 6, right: 8, left: 0, bottom: 0 }}
                barGap={6}
              >
                <CartesianGrid stroke="#ECEEF6" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="name"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#7C849E', fontSize: 11 }}
                  dy={6}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#7C849E', fontSize: 11 }}
                  tickFormatter={(val: number) => formatCurrencyCompact(val)}
                  width={64}
                />
                <Tooltip
                  content={<CustomBranchTooltip />}
                  cursor={{ fill: '#F5F6FC' }}
                />
                <Bar
                  dataKey="targetSales"
                  name="Target"
                  fill="#E0E4F5"
                  radius={[4, 4, 0, 0]}
                  barSize={16}
                />
                <Bar
                  dataKey="actualSales"
                  name="Actual"
                  radius={[4, 4, 0, 0]}
                  barSize={20}
                  className="cursor-pointer"
                  onClick={(entry) => {
                    if (onSelectBranch && entry?.id) {
                      onSelectBranch(entry.id === selectedBranchId ? 'all' : entry.id);
                    }
                  }}
                >
                  {data.map((entry) => {
                    const isHighlighted =
                      selectedBranchId === 'all' || entry.id === selectedBranchId;
                    return (
                      <Cell
                        key={entry.id}
                        fill={isHighlighted ? '#6655E8' : '#A99BFF'}
                      />
                    );
                  })}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}

        <div className="mt-2.5 flex items-center justify-end gap-5 border-t border-[#ECEEF6] pt-2.5 text-[11px] text-[#7C849E]">
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-xs bg-[#6655E8]" />
            Actual Revenue
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-xs bg-[#E0E4F5]" />
            Target Quota
          </span>
        </div>
      </div>
    </section>
  );
}
