import { ArrowRight, Lightbulb, Loader2 } from 'lucide-react';
import type { BusinessInsight, NavSection } from '../../types/retail';

interface BusinessInsightsPanelProps {
  insights: BusinessInsight[];
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  onNavigate: (section: NavSection) => void;
}

export function BusinessInsightsPanel({
  insights,
  loading = false,
  error = null,
  onRetry,
  onNavigate,
}: BusinessInsightsPanelProps) {
  return (
    <section className="flex h-full flex-col rounded-lg border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <Lightbulb className="h-3.5 w-3.5 text-blue-600" />
          <h2 className="text-sm font-semibold text-slate-900">Business Insights</h2>
        </div>
        <span className="text-[11px] font-medium text-slate-400">
          {loading
            ? 'Loading…'
            : error
              ? 'Unavailable'
              : insights.length > 0
                ? 'Live Data'
                : 'Awaiting Data'}
        </span>
      </div>

      <div className="flex-1 divide-y divide-slate-100">
        {loading ? (
          <div className="flex items-center justify-center gap-2 px-4 py-8 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-[#6655E8]" />
            <span>Computing workspace insights...</span>
          </div>
        ) : error ? (
          <div className="px-4 py-6 text-center text-xs">
            <p className="font-medium text-rose-700">{error}</p>
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="mt-2 inline-flex items-center rounded border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
              >
                Retry
              </button>
            )}
          </div>
        ) : insights.length === 0 ? (
          <div className="px-4 py-8 text-center">
            <p className="text-xs font-medium text-slate-700">Not enough data yet</p>
            <p className="mt-1 text-[11px] text-slate-400">
              Record POS sales, stock movements, or festival forecasts to populate insights.
            </p>
          </div>
        ) : (
          insights.map((insight) => {
            const badgeClass =
              insight.tone === 'positive'
                ? 'bg-emerald-50 text-emerald-700'
                : insight.tone === 'warning'
                  ? 'bg-amber-50 text-amber-700'
                  : 'bg-slate-100 text-slate-600';

            return (
              <button
                key={insight.id}
                type="button"
                onClick={() => onNavigate(insight.targetSection)}
                className="group flex w-full flex-col gap-1 px-4 py-3 text-left transition-colors hover:bg-slate-50/80"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    {insight.category}
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${badgeClass}`}
                  >
                    {insight.metricBadge}
                  </span>
                </div>

                <p className="text-[13px] font-medium text-slate-900 group-hover:text-blue-700">
                  {insight.title}
                </p>

                <div className="flex items-end justify-between gap-2">
                  <p className="text-xs leading-relaxed text-slate-500">{insight.detail}</p>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-slate-300 transition-transform group-hover:translate-x-0.5 group-hover:text-blue-600" />
                </div>
              </button>
            );
          })
        )}
      </div>
    </section>
  );
}
