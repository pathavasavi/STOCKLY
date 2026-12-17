import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Calculator, Clock, Loader2, Sparkles, X } from 'lucide-react';
import type { ProductForecastDetailResponse } from '../../types/forecasting';

interface ForecastExplainModalProps {
  detail: ProductForecastDetailResponse | null;
  loading: boolean;
  errorMsg: string | null;
  onClose: () => void;
}

export function ForecastExplainModal({
  detail,
  loading,
  errorMsg,
  onClose,
}: ForecastExplainModalProps) {
  const fc = detail?.forecast;
  const expl = detail?.explanation;
  const bd = (fc?.calculation_breakdown || {}) as Record<string, unknown>;

  const timelineData = detail
    ? [
        ...detail.historical_daily.map((h) => ({
          label: h.day_label,
          fullDate: h.date,
          actualSales: h.actual_units,
          predictedDemand: null as number | null,
          type: 'Actual',
        })),
        ...detail.daily_predictions.map((p) => ({
          label: p.day_label,
          fullDate: p.date,
          actualSales: null as number | null,
          predictedDemand: p.predicted_demand,
          type: 'Forecast',
        })),
      ]
    : [];

  const driverData = expl
    ? expl.drivers.map((d) => ({
        name: d.label,
        contribution:
          expl.explanation_type === 'shap_ml' && d.shap_value !== null
            ? Number(d.shap_value.toFixed(3))
            : d.direction === 'negative'
              ? -Math.abs(d.impact_score)
              : Math.abs(d.impact_score),
        reason: d.reason,
        direction: d.direction,
        rawVal: d.feature_value,
      }))
    : [];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Product Forecast & Explainable AI Detail"
    >
      <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-[#E4E7F2] bg-white shadow-2xl">
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-[#E4E7F2] bg-white px-5 py-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-[15px] font-semibold text-[#0B1020]">
                {fc ? `${fc.product_name} (${fc.sku})` : '7-Day Demand Forecast & Explainable AI'}
              </h3>
              {fc && (
                <span className="rounded-full bg-[#EEF0FF] px-2.5 py-0.5 text-[11px] font-medium text-[#4B3CC4]">
                  {fc.branch_name} ({fc.branch_code})
                </span>
              )}
              {expl && (
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    expl.explanation_type === 'shap_ml'
                      ? 'bg-emerald-50 text-emerald-700'
                      : 'bg-amber-50 text-amber-800'
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  {expl.explanation_type === 'shap_ml'
                    ? 'SHAP (TreeExplainer ML)'
                    : 'Rule-Based Attribution'}
                </span>
              )}
            </div>
            {detail && (
              <p className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-[#64748B]">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  Generated: {new Date(detail.forecast_generated_at).toLocaleString()}
                </span>
                <span>•</span>
                <span>
                  7-Day Period: {detail.forecast_period_start} → {detail.forecast_period_end}
                </span>
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-[#64748B] hover:bg-slate-100 hover:text-[#0B1020]"
            aria-label="Close detail"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-5 p-5">
          {loading && (
            <div className="flex items-center justify-center gap-2 py-12 text-xs text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
              <span>Loading 7-day daily predictions, actual history, and feature attributions...</span>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
              {errorMsg}
            </div>
          )}

          {detail && fc && expl && (
            <>
              {fc.is_insufficient_history && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                  <strong>Insufficient Historical Data:</strong> Only {fc.sale_days_count} active sale days ({fc.total_history_units} units) recorded. Showing conservative fallback instead of an overstated ML prediction.
                </div>
              )}

              {/* Historical Actuals + 7-Day Daily Forecast Chart */}
              <div className="rounded-xl border border-[#E4E7F2] p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-[13px] font-semibold text-[#0B1020]">
                      Actual POS History (21d) vs Next 7-Day Predicted Demand
                    </h4>
                    <p className="text-[11px] text-[#64748B]">
                      Daily units sold historically alongside day-by-day 7-day predictions (model: {fc.model_used})
                    </p>
                  </div>
                  <div className="text-right text-[12px] tabular-nums">
                    <span className="font-semibold text-[#0B1020]">
                      7d Total: {fc.expected_7d_demand} {fc.unit_of_measurement}
                    </span>
                    <div className="text-[10px] text-[#64748B]">
                      Range {fc.confidence_low_7d}–{fc.confidence_high_7d}
                    </div>
                  </div>
                </div>

                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={timelineData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                      <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#64748B' }} />
                      <YAxis tick={{ fontSize: 10, fill: '#64748B' }} allowDecimals={false} />
                      <Tooltip
                        contentStyle={{
                          borderRadius: '10px',
                          borderColor: '#E4E7F2',
                          fontSize: '12px',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      <Bar
                        dataKey="actualSales"
                        name="Actual POS Sales"
                        fill="#94A3B8"
                        radius={[4, 4, 0, 0]}
                      />
                      <Line
                        type="monotone"
                        dataKey="predictedDemand"
                        name="7d Predicted Demand"
                        stroke="#6655E8"
                        strokeWidth={2.5}
                        dot={{ r: 3.5, fill: '#6655E8' }}
                        connectNulls
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>

                {/* 7-Day Daily Table */}
                <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-7">
                  {detail.daily_predictions.map((pt) => (
                    <div
                      key={pt.date}
                      className={`rounded-lg border px-2.5 py-2 text-center ${
                        pt.festival_name
                          ? 'border-blue-200 bg-blue-50/70'
                          : pt.is_weekend
                            ? 'border-indigo-200 bg-indigo-50/40'
                            : 'border-slate-200 bg-slate-50/60'
                      }`}
                    >
                      <div className="text-[10px] font-medium text-slate-500">{pt.day_label}</div>
                      <div className="mt-0.5 text-[13px] font-bold text-slate-900 tabular-nums">
                        {pt.predicted_demand}
                      </div>
                      <div className="text-[9px] text-slate-500 tabular-nums">
                        {pt.lower_bound}–{pt.upper_bound}
                      </div>
                      {pt.festival_name && (
                        <div className="mt-0.5 truncate text-[9px] font-semibold text-blue-700">
                          {pt.festival_name}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {/* Restocking Calculation & Safety Stock Reasoning */}
              <div className="rounded-xl border border-[#E4E7F2] bg-[#FAFBFD] p-4">
                <div className="mb-2 flex items-center gap-2">
                  <Calculator className="h-4 w-4 text-[#6655E8]" />
                  <h4 className="text-[13px] font-semibold text-[#0B1020]">
                    Intelligent Restocking &amp; Safety Stock Calculation
                  </h4>
                </div>
                <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-5">
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                    <div className="text-[10px] text-slate-500">Current Stock</div>
                    <div className="font-semibold text-slate-900 tabular-nums">{fc.current_stock}</div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                    <div className="text-[10px] text-slate-500">Incoming POs</div>
                    <div className="font-semibold text-slate-900 tabular-nums">+{fc.incoming_po_qty}</div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                    <div className="text-[10px] text-slate-500">In-Transit Transfers</div>
                    <div className="font-semibold text-indigo-700 tabular-nums">
                      +{fc.in_transit_transfer_qty ?? 0}
                    </div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                    <div className="text-[10px] text-slate-500">Safety Stock</div>
                    <div className="font-semibold text-slate-900 tabular-nums">{fc.safety_stock}</div>
                  </div>
                  <div className="rounded-lg border border-[#C9C2FF] bg-[#EEF0FF] p-2.5">
                    <div className="text-[10px] text-[#4B3CC4]">Recommended Order</div>
                    <div className="font-bold text-[#4B3CC4] tabular-nums">
                      +{fc.recommended_order_qty} {fc.unit_of_measurement}
                    </div>
                  </div>
                </div>
                <div className="mt-2.5 space-y-1 text-[11px] text-slate-600">
                  {typeof bd.formula === 'string' && (
                    <div className="font-mono text-[11px] text-slate-800">
                      Formula: {bd.formula}
                    </div>
                  )}
                  <div>
                    <strong>Reorder Point:</strong> {fc.reorder_point ?? fc.reorder_level} units ·{' '}
                    <strong>Lead Time:</strong> {fc.lead_time_days}d (source: {fc.lead_time_source ?? 'default'}) ·{' '}
                    <strong>Safety Method:</strong> {fc.safety_stock_method ?? 'service_level'}
                  </div>
                  <div>
                    <strong>Reasoning:</strong> {fc.recommendation_reason}
                  </div>
                </div>
              </div>

              {/* SHAP or Rule-Based Feature Attribution */}
              <div className="rounded-xl border border-[#E4E7F2] p-4">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-[13px] font-semibold text-[#0B1020]">
                      {expl.explanation_type === 'shap_ml'
                        ? 'SHAP Feature Contribution Chart'
                        : 'Transparent Rule-Based Factor Breakdown'}
                    </h4>
                    <p className="text-[11px] text-[#64748B]">{expl.summary}</p>
                  </div>
                  {expl.base_value !== null && (
                    <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 tabular-nums">
                      Base: {expl.base_value.toFixed(2)} → Pred: {expl.predicted_daily_mean.toFixed(2)}/day
                    </span>
                  )}
                </div>

                {driverData.length > 0 && (
                  <div className="mt-3 grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div className="h-56 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={driverData}
                          layout="vertical"
                          margin={{ top: 4, right: 16, left: 20, bottom: 4 }}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" horizontal={false} />
                          <XAxis type="number" tick={{ fontSize: 10, fill: '#64748B' }} />
                          <YAxis
                            type="category"
                            dataKey="name"
                            width={130}
                            tick={{ fontSize: 10, fill: '#1E293B' }}
                          />
                          <Tooltip
                            contentStyle={{
                              borderRadius: '10px',
                              borderColor: '#E4E7F2',
                              fontSize: '12px',
                            }}
                          />
                          <ReferenceLine x={0} stroke="#64748B" />
                          <Bar dataKey="contribution" name="Feature Impact" radius={[0, 4, 4, 0]}>
                            {driverData.map((entry, idx) => (
                              <Cell
                                key={`cell-${idx}`}
                                fill={entry.contribution >= 0 ? '#10B981' : '#EF4444'}
                              />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>

                    <div className="space-y-2">
                      {expl.drivers.map((drv) => (
                        <div
                          key={drv.feature}
                          className="rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-[11px]"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-slate-900">{drv.label}</span>
                            <span
                              className={`font-semibold tabular-nums ${
                                drv.direction === 'positive'
                                  ? 'text-emerald-700'
                                  : drv.direction === 'negative'
                                    ? 'text-rose-700'
                                    : 'text-slate-600'
                              }`}
                            >
                              {expl.explanation_type === 'shap_ml' && drv.shap_value !== null
                                ? `${drv.shap_value >= 0 ? '+' : ''}${drv.shap_value.toFixed(3)} SHAP`
                                : `${drv.direction === 'negative' ? '-' : '+'}${drv.impact_score}`}
                            </span>
                          </div>
                          <div className="mt-0.5 text-slate-600">{drv.reason}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
