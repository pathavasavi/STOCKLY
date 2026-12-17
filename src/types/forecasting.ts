export type DataBasisType =
  | 'historical_data'
  | 'hybrid_historical_rule'
  | 'rule_based_estimate'
  | 'insufficient_history';

export type UpliftSourceType = 'historical_evidence' | 'estimated_business_rule';

export interface FestivalOccurrenceRecord {
  id: number;
  year: number;
  festival_date: string;
  start_date: string | null;
  end_date: string | null;
  notes: string | null;
  updated_at: string | null;
}

export interface FestivalCategoryMappingRecord {
  id: number;
  category_name: string;
  expected_uplift_pct: number;
  priority: 'High' | 'Medium' | string;
  notes: string | null;
  is_active: boolean;
}

export interface FestivalRecord {
  id: number;
  code: string;
  name: string;
  festival_category: string;
  region: string;
  alert_lead_days: number;
  default_uplift_pct: number;
  description: string | null;
  is_active: boolean;
  occurrences: FestivalOccurrenceRecord[];
  category_mappings: FestivalCategoryMappingRecord[];
}

export interface LearnedFestivalUpliftRecord {
  festival_code: string;
  festival_name: string;
  year: number;
  festival_date: string;
  branch_id: string;
  branch_name: string;
  category_name: string;
  baseline_daily_units: number;
  pre_festival_daily_units: number;
  observed_uplift_pct: number;
  sample_units: number;
  sufficient_evidence: boolean;
}

export interface FestivalListResponse {
  items: FestivalRecord[];
  learned_uplifts: LearnedFestivalUpliftRecord[];
  available_categories: string[];
}

export interface FestivalDemandAlertApi {
  alert_id: string;
  festival_id: number;
  festival_code: string;
  festival_name: string;
  festival_category: string;
  region: string;
  festival_date: string;
  start_date: string | null;
  end_date: string | null;
  days_remaining: number;
  alert_lead_days: number;
  in_lead_window: boolean;
  branch_id: string;
  branch_code: string;
  branch_name: string;
  branch_region: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  baseline_daily_demand: number;
  expected_demand: number;
  planning_days: number;
  uplift_pct: number;
  uplift_source: UpliftSourceType;
  uplift_label: string;
  data_basis: DataBasisType;
  data_basis_label: string;
  current_stock: number;
  incoming_po_qty: number;
  pending_approval_qty: number;
  safety_stock: number;
  lead_time_days: number;
  estimated_stock_gap: number;
  suggested_order_qty: number;
  preferred_supplier_id: number | null;
  preferred_supplier_name: string | null;
  unit_cost: number | null;
  cost_is_available: boolean;
  estimated_purchase_cost: number | null;
  forecast_confidence: string;
  readiness_status: 'Action Required' | 'Buffer Partial' | 'Stocked';
  existing_draft_po_id: string | null;
  existing_draft_po_number: string | null;
  reason: string;
}

export interface FestivalSummaryApi {
  summary_id: string;
  festival_id: number;
  festival_code: string;
  festival_name: string;
  festival_date: string;
  start_date: string | null;
  end_date: string | null;
  days_remaining: number;
  alert_lead_days: number;
  in_lead_window: boolean;
  region: string;
  impacted_branch_ids: string[];
  affected_categories: string[];
  affected_products: string[];
  sku_alert_count: number;
  action_required_count: number;
  expected_demand_units: number;
  current_stock_units: number;
  incoming_po_units: number;
  estimated_stock_gap_units: number;
  suggested_order_qty: number;
  estimated_purchase_cost: number | null;
  avg_uplift_pct: number;
  has_estimated_rule_uplift: boolean;
  has_historical_evidence: boolean;
  readiness_status: 'Action Required' | 'Buffer Partial' | 'Stocked';
  top_alert: FestivalDemandAlertApi | null;
}

export interface BranchPosFreshness {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  latest_pos_sale_date: string | null;
  data_lag_days: number | null;
  has_sales_history: boolean;
  is_stale: boolean;
  status: 'fresh' | 'stale' | 'missing_history';
}

export interface FestivalAlertsApiResponse {
  scope: string;
  as_of_date: string;
  latest_pos_sale_date: string | null;
  data_lag_days: number | null;
  is_stale_data: boolean;
  any_branch_stale?: boolean;
  any_branch_missing_history?: boolean;
  active_branch_count?: number;
  fresh_branch_count?: number;
  stale_branch_count?: number;
  missing_history_branch_count?: number;
  branch_freshness?: BranchPosFreshness[];
  stale_data_warning: string | null;
  replenishment_paused: boolean;
  horizon_days: number;
  total_alerts: number;
  action_required_count: number;
  total_suggested_units: number;
  total_estimated_cost: number | null;
  summaries: FestivalSummaryApi[];
  items: FestivalDemandAlertApi[];
}

export interface ProductForecastRecord {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  expected_daily_demand: number;
  expected_7d_demand: number;
  confidence_low_7d: number;
  confidence_high_7d: number;
  expected_30d_demand: number;
  confidence_low_30d: number;
  confidence_high_30d: number;
  confidence_level:
    | 'High'
    | 'Medium'
    | 'Low (Insufficient History)'
    | 'Low (Rule-Based)';
  data_basis: DataBasisType;
  data_basis_label: string;
  model_used: string;
  is_insufficient_history: boolean;
  history_days: number;
  sale_days_count: number;
  total_history_units: number;
  recent_7d_units: number;
  recent_30d_units: number;
  weekend_uplift_pct: number;
  trend_direction: 'Rising' | 'Stable' | 'Softening' | 'Insufficient Data';
  upcoming_festival_name: string | null;
  upcoming_festival_days: number | null;
  festival_uplift_pct: number;
  festival_uplift_source: UpliftSourceType | null;
  current_stock: number;
  incoming_po_qty: number;
  pending_approval_qty: number;
  minimum_stock_level: number;
  reorder_level: number;
  safety_stock: number;
  safety_stock_method?: string;
  reorder_point?: number;
  lead_time_days: number;
  lead_time_std_days?: number;
  lead_time_source?: string;
  in_transit_transfer_qty?: number;
  recommended_order_qty: number;
  preferred_supplier_id: number | null;
  preferred_supplier_name: string | null;
  unit_cost: number | null;
  estimated_purchase_cost: number | null;
  existing_draft_po_id: string | null;
  existing_draft_po_number: string | null;
  forecast_generated_at?: string | null;
  forecast_period_start?: string | null;
  forecast_period_end?: string | null;
  explanation_type?: 'shap_ml' | 'rule_based';
  calculation_breakdown?: Record<string, unknown> | null;
  recommendation_reason: string;
}

export interface ProductForecastListResponse {
  scope: string;
  as_of_date: string;
  latest_pos_sale_date: string | null;
  data_lag_days: number | null;
  is_stale_data: boolean;
  any_branch_stale?: boolean;
  any_branch_missing_history?: boolean;
  active_branch_count?: number;
  fresh_branch_count?: number;
  stale_branch_count?: number;
  missing_history_branch_count?: number;
  branch_freshness?: BranchPosFreshness[];
  stale_data_warning: string | null;
  replenishment_paused: boolean;
  active_model_name: string;
  model_beats_baseline: boolean;
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  historical_count: number;
  insufficient_history_count: number;
  reorder_needed_count: number;
  items: ProductForecastRecord[];
}

export interface ModelMetricsRecord {
  name: string;
  mae: number;
  wape_pct: number | null;
  bias_pct: number | null;
  horizon_wape_pct: number | null;
  total_predicted_units: number;
}

export interface CategoryEvalMetricsRecord {
  category: string;
  series_count: number;
  total_actual_units: number;
  total_predicted_units: number;
  baseline_mae: number;
  baseline_wape_pct: number | null;
  baseline_bias_pct: number | null;
  candidate_mae: number;
  candidate_wape_pct: number | null;
  candidate_bias_pct: number | null;
  beats_baseline: boolean;
}

export interface SkuEvalSampleRecord {
  branch_code: string;
  sku: string;
  product_name: string;
  category: string;
  actual_holdout_units: number;
  baseline_predicted_units: number;
  candidate_predicted_units: number;
  baseline_mae: number;
  candidate_mae: number;
  baseline_wape_pct: number | null;
  candidate_wape_pct: number | null;
  beats_baseline: boolean;
}

export interface HorizonEvalMetricsRecord {
  horizon_days: number;
  evaluable_series_count: number;
  total_actual_units: number;
  baseline_predicted_units: number;
  candidate_predicted_units: number;
  baseline_wape_pct: number | null;
  candidate_wape_pct: number | null;
  baseline_bias_pct: number | null;
  candidate_bias_pct: number | null;
  sufficient_data: boolean;
}

export interface RollingFoldMetricsRecord {
  fold_index: number;
  regime: 'normal' | 'festival' | 'post_festival';
  regime_detail: string;
  train_window_end: string;
  test_window_start: string;
  test_window_end: string;
  evaluable_series_count: number;
  total_actual_units: number;
  baseline_mae: number;
  baseline_wape_pct: number | null;
  baseline_bias_pct: number | null;
  dow_mae: number;
  dow_wape_pct: number | null;
  dow_bias_pct: number | null;
  trend_mae: number;
  trend_wape_pct: number | null;
  festival_mae: number;
  festival_wape_pct: number | null;
  candidate_mae: number;
  candidate_wape_pct: number | null;
  candidate_bias_pct: number | null;
  candidate_horizon_wape_pct: number | null;
  beats_baseline: boolean;
}

export interface AblationVariantSummaryRecord {
  variant_key: string;
  variant_name: string;
  mean_wape_pct: number | null;
  max_wape_pct: number | null;
  mean_mae: number;
  mean_abs_bias_pct: number | null;
  folds_beating_baseline: number;
  total_folds: number;
  catastrophic_regressions: number;
  enabled_in_candidate: boolean;
}

export interface ForecastEvaluationResponse {
  scope: string;
  as_of_date: string;
  latest_pos_sale_date: string | null;
  data_lag_days: number | null;
  is_stale_data: boolean;
  any_branch_stale?: boolean;
  any_branch_missing_history?: boolean;
  active_branch_count?: number;
  fresh_branch_count?: number;
  stale_branch_count?: number;
  missing_history_branch_count?: number;
  branch_freshness?: BranchPosFreshness[];
  stale_data_warning: string | null;
  evaluation_is_reliable: boolean;
  evaluation_method: string;
  holdout_days: number;
  train_window_start: string;
  train_window_end: string;
  test_window_start: string;
  test_window_end: string;
  evaluable_series_count: number;
  insufficient_history_series_count: number;
  total_test_observations: number;
  total_holdout_actual_units: number;
  baseline_model: ModelMetricsRecord;
  candidate_model: ModelMetricsRecord;
  active_model_selected: 'candidate' | 'baseline';
  beats_baseline: boolean;
  candidate_uses_trend: boolean;
  candidate_uses_festival: boolean;
  mae_improvement_pct: number | null;
  wape_improvement_pct: number | null;
  honest_verdict: string;
  planning_horizon_metrics: HorizonEvalMetricsRecord | null;
  rolling_folds: RollingFoldMetricsRecord[];
  ablation_summary: AblationVariantSummaryRecord[];
  per_category: CategoryEvalMetricsRecord[];
  sku_samples: SkuEvalSampleRecord[];
}

export interface HistoricalDailySaleRecord {
  date: string;
  day_label: string;
  actual_units: number;
}

export interface DailyForecastPointRecord {
  date: string;
  day_label: string;
  predicted_demand: number;
  lower_bound: number;
  upper_bound: number;
  is_weekend: boolean;
  festival_name: string | null;
  festival_uplift_pct: number;
}

export interface ExplanationDriverRecord {
  feature: string;
  label: string;
  feature_value: number;
  shap_value: number | null;
  impact_score: number;
  direction: 'positive' | 'negative' | 'neutral';
  reason: string;
}

export interface ForecastExplanationRecord {
  explanation_type: 'shap_ml' | 'rule_based';
  model_name: string;
  model_source: string;
  base_value: number | null;
  predicted_daily_mean: number;
  summary: string;
  drivers: ExplanationDriverRecord[];
}

export interface ProductForecastDetailResponse {
  forecast: ProductForecastRecord;
  forecast_generated_at: string;
  forecast_period_start: string;
  forecast_period_end: string;
  historical_daily: HistoricalDailySaleRecord[];
  daily_predictions: DailyForecastPointRecord[];
  explanation: ForecastExplanationRecord;
}

export interface TransferOpportunityRecord {
  to_branch_id: string;
  to_branch_code: string;
  to_branch_name: string;
  to_branch_current_stock: number;
  to_branch_reorder_point: number;
  to_branch_deficit: number;
  suggested_transfer_qty: number;
  reason: string;
}

export interface ExcessInventoryItemRecord {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  product_id: number;
  sku: string;
  product_name: string;
  category: string;
  unit_of_measurement: string;
  current_stock: number;
  in_transit_transfer_qty: number;
  incoming_po_qty: number;
  expected_daily_demand: number;
  expected_30d_demand: number;
  days_of_cover: number | null;
  target_max_stock: number;
  excess_quantity: number;
  unit_cost: number | null;
  excess_value: number | null;
  holding_risk: 'High' | 'Medium' | 'Low';
  reason: string;
  transfer_opportunities: TransferOpportunityRecord[];
}

export interface ExcessInventoryResponse {
  scope: string;
  as_of_date: string;
  excess_threshold_days: number;
  total_excess_items: number;
  total_excess_units: number;
  total_excess_value: number | null;
  items: ExcessInventoryItemRecord[];
}

export interface ModelInfoResponse {
  model_available: boolean;
  active_metadata: Record<string, any> | null;
  public_benchmark_metadata: Record<string, any> | null;
  workspace_retrained_metadata: Record<string, any> | null;
}

export interface RetrainModelResponse {
  status: string;
  message: string;
  rows_available?: number | null;
  distinct_dates?: number | null;
  metadata?: Record<string, any> | null;
}

export interface BranchIntelligenceSummaryItem {
  branch_id: string;
  branch_code: string;
  branch_name: string;
  sku_count: number;
  total_stock_units: number;
  stock_value: number | null;
  low_stock_count: number;
  out_of_stock_count: number;
  excess_stock_count: number;
  excess_units: number;
  expected_7d_demand: number;
  expected_30d_demand: number;
  recommended_order_units: number;
}

export interface BranchIntelligenceSummaryResponse {
  scope: string;
  as_of_date: string;
  items: BranchIntelligenceSummaryItem[];
}
