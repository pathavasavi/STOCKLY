import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, Cpu, Database, Info, Loader2, RefreshCw } from 'lucide-react';
import type { ForecastEvaluationResponse, ModelInfoResponse, RetrainModelResponse } from '../../types/forecasting';
import { ApiError, fetchModelInfoApi, retrainModelApi } from '../../services/api';
import { formatNumber } from '../../utils/formatters';
import { PosFreshnessBanner } from '../common/PosFreshnessBanner';

function formatPctMetric(val: number | null, signed = false): string {
  if (val === null || Number.isNaN(val)) return 'N/A';
  if (signed) return `${val >= 0 ? '+' : ''}${val}%`;
  return `${val}%`;
}

interface ForecastAccuracyPanelProps {
  evaluation: ForecastEvaluationResponse | null;
  loading: boolean;
  errorMsg: string | null;
  holdoutDays: number;
  onChangeHoldoutDays: (days: number) => void;
  canRetrain?: boolean;
  onRetrained?: () => void;
}

export function ForecastAccuracyPanel({
  evaluation,
  loading,
  errorMsg,
  holdoutDays,
  onChangeHoldoutDays,
  canRetrain = false,
  onRetrained,
}: ForecastAccuracyPanelProps) {
  const [modelInfo, setModelInfo] = useState<ModelInfoResponse | null>(null);
  const [retraining, setRetraining] = useState(false);
  const [retrainResult, setRetrainResult] = useState<RetrainModelResponse | null>(null);
  const [retrainError, setRetrainError] = useState<string | null>(null);

  const loadModelInfo = useCallback(async () => {
    try {
      const info = await fetchModelInfoApi();
      setModelInfo(info);
    } catch {
      // Ignore quietly if model metadata is unavailable
    }
  }, []);

  useEffect(() => {
    loadModelInfo();
  }, [loadModelInfo]);

  const handleRetrain = async () => {
    setRetraining(true);
    setRetrainError(null);
    setRetrainResult(null);
    try {
      const res = await retrainModelApi();
      setRetrainResult(res);
      await loadModelInfo();
      if (onRetrained) onRetrained();
    } catch (err) {
      setRetrainError(err instanceof ApiError ? err.message : 'Unable to retrain ML model.');
    } finally {
      setRetraining(false);
    }
  };

  const pubMeta = modelInfo?.public_benchmark_metadata as Record<string, any> | null | undefined;
  const wsMeta = modelInfo?.workspace_retrained_metadata as Record<string, any> | null | undefined;
  const pubDataset = pubMeta?.dataset as Record<string, any> | undefined;
  const pubMetrics = pubMeta?.selected_test_metrics as Record<string, any> | undefined;
  const wsMetrics = wsMeta?.selected_test_metrics as Record<string, any> | undefined;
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

      <section className="rounded-lg border border-slate-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">
              Time-Based Forecast Validation &amp; Baseline Comparison
            </h2>
            <p className="text-xs text-slate-500">
              Chronological out-of-sample holdout testing (MAE &amp; WAPE) comparing Feature-Aware forecasting against Trailing Moving Average baseline
            </p>
          </div>
          <div className="flex items-center gap-2">
            <label htmlFor="eval-holdout" className="text-xs text-slate-500">
              Holdout Window:
            </label>
            <select
              id="eval-holdout"
              value={holdoutDays}
              onChange={(e) => onChangeHoldoutDays(Number(e.target.value))}
              className="h-8 rounded-md border border-slate-200 bg-white px-2.5 text-xs text-slate-800 focus:border-blue-600 focus:outline-none"
            >
              <option value={7}>Last 7 Days</option>
              <option value={14}>Last 14 Days</option>
            </select>
          </div>
        </div>

        {loading || !evaluation ? (
          <div className="flex items-center justify-center gap-2 px-4 py-10 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
            <span>Running chronological validation across POS history...</span>
          </div>
        ) : (
          <div className="space-y-4 p-4">
            {/* Stale POS Data & Per-Branch Freshness Banner */}
            <PosFreshnessBanner
              title="Model Promotion Gate"
              isStaleData={evaluation.is_stale_data}
              anyBranchStale={evaluation.any_branch_stale}
              anyBranchMissingHistory={evaluation.any_branch_missing_history}
              dataLagDays={evaluation.data_lag_days}
              staleDataWarning={evaluation.stale_data_warning}
              branchFreshness={evaluation.branch_freshness ?? []}
              staleBranchCount={evaluation.stale_branch_count ?? 0}
              missingHistoryBranchCount={evaluation.missing_history_branch_count ?? 0}
              activeBranchCount={evaluation.active_branch_count ?? 0}
            />

            {/* Honest Verdict Banner */}
            <div
              className={`flex items-start gap-2.5 rounded-md border px-3.5 py-2.5 text-xs ${
                evaluation.is_stale_data || evaluation.evaluable_series_count === 0 || !evaluation.evaluation_is_reliable
                  ? 'border-amber-200 bg-amber-50 text-amber-800'
                  : evaluation.beats_baseline
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-slate-200 bg-slate-50 text-slate-700'
              }`}
            >
              {evaluation.beats_baseline && !evaluation.is_stale_data ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              ) : (
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
              )}
              <div>
                <p className="font-semibold">
                  {evaluation.is_stale_data
                    ? 'Accuracy Promotion Blocked (Stale POS Data)'
                    : evaluation.evaluable_series_count === 0
                      ? 'Insufficient Historical Span for Model Comparison'
                      : !evaluation.evaluation_is_reliable
                        ? 'Evaluation Unreliable — Baseline Retained'
                        : evaluation.beats_baseline
                          ? `${evaluation.candidate_model.name} Outperforms Baseline on Rolling Validation`
                          : 'Simple Baseline Retained (Candidate Did Not Outperform)'}
                </p>
                <p className="mt-0.5 leading-relaxed">{evaluation.honest_verdict}</p>
              </div>
            </div>

            {/* Key Evaluation Metrics */}
            <div className="grid grid-cols-1 divide-y divide-slate-200 rounded-lg border border-slate-200 sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4 lg:divide-x">
              <div className="px-4 py-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Baseline ({evaluation.baseline_model.name})
                </span>
                <p className="mt-1 text-lg font-semibold text-slate-900 tabular-nums">
                  {formatPctMetric(evaluation.baseline_model.wape_pct)} WAPE
                </p>
                <p className="text-xs text-slate-500 tabular-nums">
                  MAE {evaluation.baseline_model.mae} · Bias {formatPctMetric(evaluation.baseline_model.bias_pct, true)} · {holdoutDays}d Agg {formatPctMetric(evaluation.baseline_model.horizon_wape_pct)}
                </p>
              </div>

              <div className="px-4 py-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  {evaluation.candidate_model.name}
                </span>
                <p className="mt-1 text-lg font-semibold text-slate-900 tabular-nums">
                  {formatPctMetric(evaluation.candidate_model.wape_pct)} WAPE
                </p>
                <p className="text-xs text-slate-500 tabular-nums">
                  MAE {evaluation.candidate_model.mae} · Bias {formatPctMetric(evaluation.candidate_model.bias_pct, true)} · {holdoutDays}d Agg {formatPctMetric(evaluation.candidate_model.horizon_wape_pct)}
                  {evaluation.wape_improvement_pct !== null && (
                    <span
                      className={`ml-1.5 font-medium ${
                        evaluation.wape_improvement_pct > 0
                          ? 'text-emerald-700'
                          : 'text-amber-700'
                      }`}
                    >
                      ({evaluation.wape_improvement_pct > 0 ? '-' : '+'}
                      {Math.abs(evaluation.wape_improvement_pct)}% rel)
                    </span>
                  )}
                </p>
              </div>

              <div className="px-4 py-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Active Trading Anchor
                </span>
                <p className="mt-1 text-sm font-semibold text-slate-900 tabular-nums">
                  Test: {evaluation.test_window_start} → {evaluation.test_window_end}
                </p>
                <p className="text-xs text-slate-500 tabular-nums">
                  Train ≤ {evaluation.train_window_end} ({formatNumber(evaluation.total_holdout_actual_units)} actual units)
                </p>
              </div>

              <div className="px-4 py-3">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  {evaluation.planning_horizon_metrics?.sufficient_data
                    ? `${evaluation.planning_horizon_metrics.horizon_days}d Planning Horizon`
                    : 'Evaluated Coverage'}
                </span>
                <p className="mt-1 text-lg font-semibold text-slate-900 tabular-nums">
                  {evaluation.planning_horizon_metrics?.sufficient_data
                    ? `${formatPctMetric(evaluation.planning_horizon_metrics.candidate_wape_pct)} Agg Error`
                    : `${evaluation.evaluable_series_count} series`}
                </p>
                <p className="text-xs text-slate-500 tabular-nums">
                  {evaluation.planning_horizon_metrics?.sufficient_data
                    ? `Bias ${formatPctMetric(evaluation.planning_horizon_metrics.candidate_bias_pct, true)} · ${evaluation.evaluable_series_count} series (${evaluation.insufficient_history_series_count} sparse)`
                    : `${evaluation.insufficient_history_series_count} sparse-history excluded`}
                </p>
              </div>
            </div>

            {/* Rolling-Origin Folds by Regime */}
            {evaluation.rolling_folds.length > 0 && (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <div className="border-b border-slate-200 bg-slate-50/70 px-4 py-2">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Chronological Rolling-Origin Folds (Normal / Festival / Post-Festival)
                  </h3>
                </div>
                <table className="w-full min-w-[760px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/40 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      <th className="px-4 py-2">Fold / Regime</th>
                      <th className="px-3 py-2">Test Window</th>
                      <th className="px-3 py-2 text-right">Actual</th>
                      <th className="px-3 py-2 text-right">Baseline 14d</th>
                      <th className="px-3 py-2 text-right">Base + DOW</th>
                      <th className="px-3 py-2 text-right">+ Trend</th>
                      <th className="px-3 py-2 text-right">+ Festival</th>
                      <th className="px-3 py-2 text-right">Selected Candidate</th>
                      <th className="px-4 py-2 text-right">Signed Bias</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-xs">
                    {evaluation.rolling_folds.map((rf) => (
                      <tr key={rf.fold_index} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2">
                          <span className="font-medium text-slate-900">F{rf.fold_index}</span>
                          <span
                            className={`ml-1.5 rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              rf.regime === 'festival'
                                ? 'bg-amber-50 text-amber-800'
                                : rf.regime === 'post_festival'
                                  ? 'bg-blue-50 text-blue-700'
                                  : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            {rf.regime_detail}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-slate-600 tabular-nums">
                          {rf.test_window_start} → {rf.test_window_end}
                        </td>
                        <td className="px-3 py-2 text-right font-medium text-slate-900 tabular-nums">
                          {formatNumber(rf.total_actual_units)}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-600 tabular-nums">
                          {formatPctMetric(rf.baseline_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-700 tabular-nums">
                          {formatPctMetric(rf.dow_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-600 tabular-nums">
                          {formatPctMetric(rf.trend_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-600 tabular-nums">
                          {formatPctMetric(rf.festival_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-slate-900 tabular-nums">
                          {formatPctMetric(rf.candidate_wape_pct)}
                        </td>
                        <td className="px-4 py-2 text-right text-slate-600 tabular-nums">
                          {formatPctMetric(rf.candidate_bias_pct, true)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Feature Ablation Gate Summary */}
            {evaluation.ablation_summary.length > 0 && (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <div className="border-b border-slate-200 bg-slate-50/70 px-4 py-2">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Feature Ablation &amp; Stability Gate
                  </h3>
                </div>
                <table className="w-full min-w-[680px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/40 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      <th className="px-4 py-2">Variant</th>
                      <th className="px-3 py-2 text-right">Mean WAPE</th>
                      <th className="px-3 py-2 text-right">Max Fold WAPE</th>
                      <th className="px-3 py-2 text-right">Mean |Bias|</th>
                      <th className="px-3 py-2 text-right">Wins vs Base</th>
                      <th className="px-4 py-2 text-right">Gate Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-xs">
                    {evaluation.ablation_summary.map((ab) => (
                      <tr key={ab.variant_key} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2 font-medium text-slate-900">{ab.variant_name}</td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-700">
                          {formatPctMetric(ab.mean_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                          {formatPctMetric(ab.max_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                          {formatPctMetric(ab.mean_abs_bias_pct)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                          {ab.folds_beating_baseline}/{ab.total_folds}
                        </td>
                        <td className="px-4 py-2 text-right">
                          <span
                            className={`inline-block rounded px-2 py-0.5 text-[10px] font-medium ${
                              ab.enabled_in_candidate
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            {ab.enabled_in_candidate ? 'Enabled' : 'Disabled (Unstable/No Gain)'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Category Breakdown */}
            {evaluation.per_category.length > 0 && (
              <div className="overflow-x-auto rounded-lg border border-slate-200">
                <table className="w-full min-w-[680px] border-collapse text-left">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/70 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      <th className="px-4 py-2.5">Category</th>
                      <th className="px-3 py-2.5 text-right">SKU-Branch Series</th>
                      <th className="px-3 py-2.5 text-right">Holdout Actual Units</th>
                      <th className="px-3 py-2.5 text-right">Baseline MAE / WAPE</th>
                      <th className="px-3 py-2.5 text-right">Candidate MAE / WAPE / Bias</th>
                      <th className="px-4 py-2.5 text-right">Validation Result</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-xs">
                    {evaluation.per_category.map((cat) => (
                      <tr key={cat.category} className="hover:bg-slate-50/70">
                        <td className="px-4 py-2 font-medium text-slate-900">
                          {cat.category}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                          {cat.series_count}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums font-medium text-slate-900">
                          {formatNumber(cat.total_actual_units)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                          {cat.baseline_mae} · {formatPctMetric(cat.baseline_wape_pct)}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums font-medium text-slate-900">
                          {cat.candidate_mae} · {formatPctMetric(cat.candidate_wape_pct)} · {formatPctMetric(cat.candidate_bias_pct, true)}
                        </td>
                        <td className="px-4 py-2 text-right">
                          <span
                            className={`inline-block rounded px-2 py-0.5 text-[10px] font-medium ${
                              cat.total_actual_units === 0
                                ? 'bg-slate-100 text-slate-500'
                                : cat.beats_baseline
                                  ? 'bg-emerald-50 text-emerald-700'
                                  : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            {cat.total_actual_units === 0
                              ? 'N/A (No Actual Sales)'
                              : cat.beats_baseline
                                ? 'Feature Model Better'
                                : 'Baseline Equal/Better'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Public Benchmark Dataset, Saved ML Model & Owner Retraining */}
      {modelInfo && (
        <section className="rounded-lg border border-slate-200 bg-white">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-blue-600" />
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  ML Model Registry, Public Benchmark Dataset &amp; SHAP Explainability
                </h2>
                <p className="text-xs text-slate-500">
                  Chronological train/validation/test evaluation. Public benchmark data and live workspace POS transactions are kept strictly separate.
                </p>
              </div>
            </div>
            {canRetrain && (
              <button
                type="button"
                onClick={handleRetrain}
                disabled={retraining}
                className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${retraining ? 'animate-spin' : ''}`} />
                {retraining ? 'Retraining on POS...' : 'Retrain Workspace ML'}
              </button>
            )}
          </div>

          <div className="space-y-4 p-4 text-xs">
            {retrainError && (
              <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-rose-700">
                {retrainError}
              </div>
            )}
            {retrainResult && (
              <div
                className={`rounded-md border px-3 py-2 ${
                  retrainResult.status === 'retrained'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                    : 'border-amber-200 bg-amber-50 text-amber-800'
                }`}
              >
                {retrainResult.message}
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {/* Public Benchmark Model Card */}
              <div className="rounded-lg border border-slate-200 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                    <Database className="h-3.5 w-3.5 text-slate-500" />
                    Public Retail Benchmark Model
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-700">
                    {pubMeta?.model_name ?? 'Not trained'}
                  </span>
                </div>
                {pubDataset && (
                  <div className="mt-2 space-y-1 text-[11px] text-slate-600">
                    <div>
                      <span className="font-medium text-slate-800">Dataset:</span>{' '}
                      {pubDataset.dataset_name} ({pubDataset.license ?? 'Open'})
                    </div>
                    <div>
                      <span className="font-medium text-slate-800">Source:</span>{' '}
                      {pubDataset.source_url}
                    </div>
                    <div>
                      <span className="font-medium text-slate-800">Records:</span>{' '}
                      {formatNumber(pubDataset.raw_rows ?? 0)} raw →{' '}
                      {formatNumber(pubDataset.processed_panel_rows ?? 0)} panel rows across{' '}
                      {pubDataset.store_count ?? 0} stores &amp; {pubDataset.sku_count ?? 0} SKUs
                    </div>
                  </div>
                )}
                {pubMetrics && (
                  <div className="mt-2.5 flex flex-wrap gap-3 border-t border-slate-100 pt-2 text-[11px] tabular-nums text-slate-700">
                    <span>
                      Test MAE: <strong>{pubMetrics.mae}</strong>
                    </span>
                    <span>
                      RMSE: <strong>{pubMetrics.rmse}</strong>
                    </span>
                    <span>
                      WAPE: <strong>{pubMetrics.wape_pct}%</strong>
                    </span>
                  </div>
                )}
              </div>

              {/* Workspace POS Model Card */}
              <div className="rounded-lg border border-slate-200 p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 font-semibold text-slate-900">
                    <Cpu className="h-3.5 w-3.5 text-blue-600" />
                    Workspace Live POS ML Model (SHAP Active)
                  </span>
                  <span
                    className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                      wsMeta
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-amber-50 text-amber-800'
                    }`}
                  >
                    {wsMeta ? `${wsMeta.model_name} Active` : 'Statistical / Rule Fallback Active'}
                  </span>
                </div>
                {wsMeta ? (
                  <div className="mt-2 space-y-1 text-[11px] text-slate-600">
                    <div>
                      <span className="font-medium text-slate-800">Trained On:</span>{' '}
                      {wsMeta.dataset?.dataset_name} ({wsMeta.dataset?.date_min} →{' '}
                      {wsMeta.dataset?.date_max})
                    </div>
                    <div>
                      <span className="font-medium text-slate-800">SHAP Integration:</span>{' '}
                      TreeExplainer exact additive attributions active on 7-day product predictions
                    </div>
                    {wsMetrics && (
                      <div className="mt-2 flex flex-wrap gap-3 border-t border-slate-100 pt-2 text-[11px] tabular-nums text-slate-700">
                        <span>
                          Test MAE: <strong>{wsMetrics.mae}</strong>
                        </span>
                        <span>
                          RMSE: <strong>{wsMetrics.rmse}</strong>
                        </span>
                        <span>
                          WAPE: <strong>{wsMetrics.wape_pct}%</strong>
                        </span>
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="mt-2 text-[11px] leading-relaxed text-slate-600">
                    No workspace-specific ML model is trained yet (requires ≥ 120 chronological feature rows across ≥ 15 distinct sales dates). Until retrained on sufficient business POS data, STOCKLY uses validated statistical models and displays transparent rule-based explanations.
                  </p>
                )}
              </div>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
