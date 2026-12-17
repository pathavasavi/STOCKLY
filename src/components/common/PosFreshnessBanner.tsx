import { AlertTriangle, CheckCircle2, Clock } from 'lucide-react';
import type { BranchPosFreshness } from '../../types/forecasting';

interface PosFreshnessBannerProps {
  title: string;
  isStaleData?: boolean;
  anyBranchStale?: boolean;
  anyBranchMissingHistory?: boolean;
  dataLagDays?: number | null;
  staleDataWarning?: string | null;
  branchFreshness?: BranchPosFreshness[];
  staleBranchCount?: number;
  missingHistoryBranchCount?: number;
  activeBranchCount?: number;
}

export function PosFreshnessBanner({
  title,
  isStaleData = false,
  anyBranchStale = false,
  anyBranchMissingHistory = false,
  dataLagDays = null,
  staleDataWarning = null,
  branchFreshness = [],
  staleBranchCount = 0,
  missingHistoryBranchCount = 0,
  activeBranchCount = 0,
}: PosFreshnessBannerProps) {
  const showStale = isStaleData || anyBranchStale;
  const showMultiBranchStrip = branchFreshness.length > 1;
  if (!showStale && !anyBranchMissingHistory && !showMultiBranchStrip) {
    return null;
  }

  const missingCodes = branchFreshness
    .filter((bf) => bf.status === 'missing_history')
    .map((bf) => `${bf.branch_code} (${bf.branch_name})`);

  const isMultiBranch = branchFreshness.length > 1;
  const headline = showStale
    ? isMultiBranch && staleBranchCount > 0
      ? `Paused (Stale POS) — ${staleBranchCount} of ${activeBranchCount || branchFreshness.length} Active Branches Behind (up to ${dataLagDays ?? '?'}d) · ${title}`
      : `Paused (Stale POS) — ${dataLagDays ?? '?'} Days Behind · ${title}`
    : `POS History Missing in ${missingHistoryBranchCount} Branch${missingHistoryBranchCount === 1 ? '' : 'es'} · ${title}`;

  return (
    <div
      role="alert"
      className={`rounded-lg border px-4 py-3 text-xs ${
        showStale
          ? 'border-amber-300 bg-amber-50 text-amber-950'
          : anyBranchMissingHistory
            ? 'border-slate-300 bg-slate-50 text-slate-800'
            : 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
      }`}
    >
      <div className="flex items-start gap-2.5">
        {showStale ? (
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        ) : anyBranchMissingHistory ? (
          <Clock className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
        ) : (
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
        )}
        <div className="min-w-0 flex-1 space-y-2">
          <p className="font-semibold">
            {showStale || anyBranchMissingHistory
              ? headline
              : `All ${branchFreshness.length} Active Branches POS Sync Current — ${title}`}
          </p>

          {staleDataWarning && (
            <p className="leading-relaxed text-amber-900/90">{staleDataWarning}</p>
          )}

          {!staleDataWarning && missingCodes.length > 0 && (
            <p className="leading-relaxed text-slate-600">
              No valid POS sales history recorded yet for: {missingCodes.join(', ')}. Missing
              history is tracked separately and never treated as fresh sales.
            </p>
          )}

          {branchFreshness.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {branchFreshness.map((bf) => {
                const badgeClass =
                  bf.status === 'fresh'
                    ? 'border-emerald-200 bg-emerald-100/70 text-emerald-800'
                    : bf.status === 'stale'
                      ? 'border-amber-300 bg-white/90 text-amber-900'
                      : 'border-slate-300 bg-white text-slate-700';
                const statusText =
                  bf.status === 'fresh'
                    ? `${bf.latest_pos_sale_date} (${bf.data_lag_days ?? 0}d · Fresh)`
                    : bf.status === 'stale'
                      ? `${bf.latest_pos_sale_date} (${bf.data_lag_days ?? '?'}d behind · Stale)`
                      : 'No POS history';
                return (
                  <span
                    key={bf.branch_id}
                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-medium tabular-nums ${badgeClass}`}
                  >
                    <span className="font-semibold">{bf.branch_code}</span>
                    <span className="opacity-80">· {statusText}</span>
                  </span>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
