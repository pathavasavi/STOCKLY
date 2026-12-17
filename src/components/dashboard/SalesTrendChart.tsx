import { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { SalesTrendPoint } from '../../types/retail';
import { formatCurrencyCompact, formatCurrencyExact, formatNumber } from '../../utils/formatters';

interface SalesTrendChartProps {
  data: SalesTrendPoint[];
  scopeLabel: string;
  canViewProfit?: boolean;
}

type MetricView = 'sales' | 'grossProfit' | 'orders';

interface TooltipPayloadEntry {
  payload?: SalesTrendPoint;
}

function CustomTrendTooltip({
  active,
  payload,
  label,
  canViewProfit = false,
}: {
  active?: boolean;
  payload?: TooltipPayloadEntry[];
  label?: string;
  canViewProfit?: boolean;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0]?.payload;
  if (!point) return null;

  return (
    <div className="rounded-md border border-slate-200 bg-white px-3 py-2 shadow-md">
      <p className="mb-1 text-[11px] font-semibold text-slate-900">{label}</p>
      <div className="space-y-1 text-xs">
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-slate-500">
            <span className="h-1.5 w-1.5 rounded-full bg-blue-600" />
            Revenue
          </span>
          <span className="font-semibold text-slate-900 tabular-nums">
            {formatCurrencyExact(point.sales)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-slate-500">
            <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
            Target
          </span>
          <span className="font-medium text-slate-700 tabular-nums">
            {formatCurrencyExact(point.target)}
          </span>
        </div>
        {canViewProfit && (
          <div className="flex items-center justify-between gap-4 border-t border-slate-100 pt-1">
            <span className="text-slate-500">Gross Profit</span>
            <span className="font-medium text-emerald-700 tabular-nums">
              {formatCurrencyExact(point.grossProfit)}
            </span>
          </div>
        )}
        <div className="flex items-center justify-between gap-4">
          <span className="text-slate-500">Orders</span>
          <span className="font-medium text-slate-700 tabular-nums">
            {formatNumber(point.orders)}
          </span>
        </div>
      </div>
    </div>
  );
}

export function SalesTrendChart({
  data,
  scopeLabel,
  canViewProfit = false,
}: SalesTrendChartProps) {
  const [metric, setMetric] = useState<MetricView>('sales');
  const activeMetric: MetricView =
    !canViewProfit && metric === 'grossProfit' ? 'sales' : metric;

  const metricOptions: { id: MetricView; label: string }[] = [
    { id: 'sales', label: 'Revenue' },
    ...(canViewProfit ? [{ id: 'grossProfit' as const, label: 'Gross Profit' }] : []),
    { id: 'orders', label: 'Orders' },
  ];

  return (
    <section className="flex h-full flex-col rounded-2xl border border-[#E4E7F2] bg-white shadow-[0_8px_28px_-16px_rgba(11,16,32,0.12)]">
      <div className="flex flex-col gap-2 border-b border-[#ECEEF6] px-5 py-3.5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-[#0B1020]">Sales & Demand Trajectory</h2>
          <p className="text-xs text-[#7C849E]">{scopeLabel}</p>
        </div>

        <div className="inline-flex rounded-xl border border-[#E4E7F2] bg-[#F5F6FC] p-0.5 self-start sm:self-auto">
          {metricOptions.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setMetric(item.id)}
              className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors ${
                activeMetric === item.id
                  ? 'bg-[#6655E8] text-white shadow-2xs'
                  : 'text-[#7C849E] hover:text-[#0B1020]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 p-4">
        {data.length === 0 ? (
          <div className="flex h-64 items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50/50 text-xs text-slate-500">
            No completed sales recorded for the selected filters and date range.
          </div>
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data} margin={{ top: 6, right: 8, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="label"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#64748B', fontSize: 11 }}
                  dy={6}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: '#64748B', fontSize: 11 }}
                  tickFormatter={(val: number) =>
                    activeMetric === 'orders' ? formatNumber(val) : formatCurrencyCompact(val)
                  }
                  width={64}
                />
                <Tooltip content={<CustomTrendTooltip canViewProfit={canViewProfit} />} />
                {activeMetric === 'sales' && (
                  <Area
                    type="monotone"
                    dataKey="target"
                    name="Target"
                    stroke="#7C849E"
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    fill="none"
                    dot={false}
                  />
                )}
                <Area
                  type="monotone"
                  dataKey={activeMetric}
                  stroke="#6655E8"
                  strokeWidth={2.25}
                  fill="#A99BFF"
                  fillOpacity={0.18}
                  activeDot={{ r: 4, fill: '#6655E8', stroke: '#FFFFFF', strokeWidth: 2 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}

        <div className="mt-2.5 flex items-center justify-between border-t border-[#ECEEF6] pt-2.5 text-[11px] text-[#7C849E]">
          <span>
            {activeMetric === 'sales'
              ? 'Actual revenue vs period benchmark'
              : activeMetric === 'grossProfit'
                ? 'Net merchandise margin contribution'
                : 'Completed POS & omni-channel order volume'}
          </span>
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-[#6655E8]" />
              {activeMetric === 'sales'
                ? 'Actual'
                : activeMetric === 'grossProfit'
                  ? 'Gross Profit'
                  : 'Orders'}
            </span>
            {activeMetric === 'sales' && (
              <span className="flex items-center gap-1.5">
                <span className="h-0.5 w-3 border-t-2 border-dashed border-slate-400" />
                Target
              </span>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
