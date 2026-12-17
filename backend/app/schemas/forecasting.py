from datetime import date, datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class FestivalOccurrenceIn(BaseModel):
    year: int = Field(ge=2020, le=2050)
    festival_date: date
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_dates(self) -> "FestivalOccurrenceIn":
        if self.start_date and self.start_date > self.festival_date:
            raise ValueError("start_date cannot be after festival_date")
        if self.end_date and self.end_date < self.festival_date:
            raise ValueError("end_date cannot be before festival_date")
        return self


class FestivalOccurrenceOut(BaseModel):
    id: int
    year: int
    festival_date: date
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    notes: Optional[str] = None
    updated_at: Optional[datetime] = None


class FestivalCategoryMappingIn(BaseModel):
    category_name: str = Field(min_length=2, max_length=80)
    expected_uplift_pct: float = Field(ge=0.0, le=500.0)
    priority: Literal["High", "Medium"] = "High"
    notes: Optional[str] = Field(default=None, max_length=400)
    is_active: bool = True


class FestivalCategoryMappingOut(BaseModel):
    id: int
    category_name: str
    expected_uplift_pct: float
    priority: str
    notes: Optional[str] = None
    is_active: bool


class FestivalCreateRequest(BaseModel):
    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=120)
    festival_category: str = Field(default="Cultural & Religious", min_length=2, max_length=64)
    region: str = Field(default="All India", min_length=2, max_length=120)
    alert_lead_days: int = Field(default=21, ge=1, le=120)
    default_uplift_pct: float = Field(default=35.0, ge=0.0, le=500.0)
    description: Optional[str] = Field(default=None, max_length=600)
    is_active: bool = True
    occurrences: List[FestivalOccurrenceIn] = Field(default_factory=list)
    category_mappings: List[FestivalCategoryMappingIn] = Field(default_factory=list)


class FestivalUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    festival_category: Optional[str] = Field(default=None, min_length=2, max_length=64)
    region: Optional[str] = Field(default=None, min_length=2, max_length=120)
    alert_lead_days: Optional[int] = Field(default=None, ge=1, le=120)
    default_uplift_pct: Optional[float] = Field(default=None, ge=0.0, le=500.0)
    description: Optional[str] = Field(default=None, max_length=600)
    is_active: Optional[bool] = None


class FestivalMappingsUpdateRequest(BaseModel):
    mappings: List[FestivalCategoryMappingIn]


class LearnedFestivalUpliftOut(BaseModel):
    festival_code: str
    festival_name: str
    year: int
    festival_date: date
    branch_id: str
    branch_name: str
    category_name: str
    baseline_daily_units: float
    pre_festival_daily_units: float
    observed_uplift_pct: float
    sample_units: int
    sufficient_evidence: bool


class FestivalOut(BaseModel):
    id: int
    code: str
    name: str
    festival_category: str
    region: str
    alert_lead_days: int
    default_uplift_pct: float
    description: Optional[str] = None
    is_active: bool
    occurrences: List[FestivalOccurrenceOut]
    category_mappings: List[FestivalCategoryMappingOut]


class FestivalListResponse(BaseModel):
    items: List[FestivalOut]
    learned_uplifts: List[LearnedFestivalUpliftOut]
    available_categories: List[str]


class FestivalDemandAlertOut(BaseModel):
    alert_id: str
    festival_id: int
    festival_code: str
    festival_name: str
    festival_category: str
    region: str
    festival_date: date
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    days_remaining: int
    alert_lead_days: int
    in_lead_window: bool
    branch_id: str
    branch_code: str
    branch_name: str
    branch_region: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_of_measurement: str
    baseline_daily_demand: float
    expected_demand: float
    planning_days: int
    uplift_pct: float
    uplift_source: Literal["historical_evidence", "estimated_business_rule"]
    uplift_label: str
    data_basis: Literal[
        "historical_data",
        "hybrid_historical_rule",
        "rule_based_estimate",
        "insufficient_history",
    ]
    data_basis_label: str
    current_stock: int
    incoming_po_qty: int
    pending_approval_qty: int
    safety_stock: int
    lead_time_days: int
    estimated_stock_gap: int
    suggested_order_qty: int
    preferred_supplier_id: Optional[int] = None
    preferred_supplier_name: Optional[str] = None
    unit_cost: Optional[float] = None
    cost_is_available: bool
    estimated_purchase_cost: Optional[float] = None
    forecast_confidence: str
    readiness_status: Literal["Action Required", "Buffer Partial", "Stocked"]
    existing_draft_po_id: Optional[str] = None
    existing_draft_po_number: Optional[str] = None
    reason: str


class FestivalSummaryOut(BaseModel):
    summary_id: str
    festival_id: int
    festival_code: str
    festival_name: str
    festival_date: date
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    days_remaining: int
    alert_lead_days: int
    in_lead_window: bool
    region: str
    impacted_branch_ids: List[str]
    affected_categories: List[str]
    affected_products: List[str]
    sku_alert_count: int
    action_required_count: int
    expected_demand_units: float
    current_stock_units: int
    incoming_po_units: int
    estimated_stock_gap_units: int
    suggested_order_qty: int
    estimated_purchase_cost: Optional[float] = None
    avg_uplift_pct: float
    has_estimated_rule_uplift: bool
    has_historical_evidence: bool
    readiness_status: Literal["Action Required", "Buffer Partial", "Stocked"]
    top_alert: Optional[FestivalDemandAlertOut] = None


class BranchPosFreshnessOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    latest_pos_sale_date: Optional[date] = None
    data_lag_days: Optional[int] = None
    has_sales_history: bool = True
    is_stale: bool = False
    status: Literal["fresh", "stale", "missing_history"]


class FestivalAlertsResponse(BaseModel):
    scope: str
    as_of_date: date
    latest_pos_sale_date: Optional[date] = None
    data_lag_days: Optional[int] = None
    is_stale_data: bool = False
    any_branch_stale: bool = False
    any_branch_missing_history: bool = False
    active_branch_count: int = 0
    fresh_branch_count: int = 0
    stale_branch_count: int = 0
    missing_history_branch_count: int = 0
    branch_freshness: List[BranchPosFreshnessOut] = Field(default_factory=list)
    stale_data_warning: Optional[str] = None
    replenishment_paused: bool = False
    horizon_days: int
    total_alerts: int
    action_required_count: int
    total_suggested_units: int
    total_estimated_cost: Optional[float] = None
    summaries: List[FestivalSummaryOut]
    items: List[FestivalDemandAlertOut]


class ProductForecastOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_of_measurement: str
    expected_daily_demand: float
    expected_7d_demand: float
    confidence_low_7d: float
    confidence_high_7d: float
    expected_30d_demand: float
    confidence_low_30d: float
    confidence_high_30d: float
    confidence_level: Literal["High", "Medium", "Low (Insufficient History)", "Low (Rule-Based)"]
    data_basis: Literal[
        "historical_data",
        "hybrid_historical_rule",
        "rule_based_estimate",
        "insufficient_history",
    ]
    data_basis_label: str
    model_used: str
    is_insufficient_history: bool
    history_days: int
    sale_days_count: int
    total_history_units: int
    recent_7d_units: int
    recent_30d_units: int
    weekend_uplift_pct: float
    trend_direction: Literal["Rising", "Stable", "Softening", "Insufficient Data"]
    upcoming_festival_name: Optional[str] = None
    upcoming_festival_days: Optional[int] = None
    festival_uplift_pct: float = 0.0
    festival_uplift_source: Optional[Literal["historical_evidence", "estimated_business_rule"]] = None
    current_stock: int
    incoming_po_qty: int
    pending_approval_qty: int
    minimum_stock_level: int
    reorder_level: int
    safety_stock: int
    safety_stock_method: str = "demand_variance_with_fallback_lead_time"
    reorder_point: int = 0
    lead_time_days: int
    lead_time_std_days: float = 1.0
    lead_time_source: str = "configured_fallback"
    in_transit_transfer_qty: int = 0
    recommended_order_qty: int
    preferred_supplier_id: Optional[int] = None
    preferred_supplier_name: Optional[str] = None
    unit_cost: Optional[float] = None
    estimated_purchase_cost: Optional[float] = None
    existing_draft_po_id: Optional[str] = None
    existing_draft_po_number: Optional[str] = None
    forecast_generated_at: Optional[datetime] = None
    forecast_period_start: Optional[date] = None
    forecast_period_end: Optional[date] = None
    explanation_type: Literal["shap_ml", "rule_based"] = "rule_based"
    calculation_breakdown: Optional[Dict[str, object]] = None
    recommendation_reason: str


class ProductForecastListResponse(BaseModel):
    scope: str
    as_of_date: date
    latest_pos_sale_date: Optional[date] = None
    data_lag_days: Optional[int] = None
    is_stale_data: bool = False
    any_branch_stale: bool = False
    any_branch_missing_history: bool = False
    active_branch_count: int = 0
    fresh_branch_count: int = 0
    stale_branch_count: int = 0
    missing_history_branch_count: int = 0
    branch_freshness: List[BranchPosFreshnessOut] = Field(default_factory=list)
    stale_data_warning: Optional[str] = None
    replenishment_paused: bool = False
    active_model_name: str
    model_beats_baseline: bool
    page: int
    page_size: int
    total: int
    total_pages: int
    historical_count: int
    insufficient_history_count: int
    reorder_needed_count: int
    items: List[ProductForecastOut]


class ModelMetricsOut(BaseModel):
    name: str
    mae: float
    wape_pct: Optional[float] = None
    bias_pct: Optional[float] = None
    horizon_wape_pct: Optional[float] = None
    total_predicted_units: float = 0.0


class CategoryEvalMetricsOut(BaseModel):
    category: str
    series_count: int
    total_actual_units: int
    total_predicted_units: float = 0.0
    baseline_mae: float
    baseline_wape_pct: Optional[float] = None
    baseline_bias_pct: Optional[float] = None
    candidate_mae: float
    candidate_wape_pct: Optional[float] = None
    candidate_bias_pct: Optional[float] = None
    beats_baseline: bool


class SkuEvalSampleOut(BaseModel):
    branch_code: str
    sku: str
    product_name: str
    category: str
    actual_holdout_units: int
    baseline_predicted_units: float
    candidate_predicted_units: float
    baseline_mae: float
    candidate_mae: float
    baseline_wape_pct: Optional[float] = None
    candidate_wape_pct: Optional[float] = None
    beats_baseline: bool


class HorizonEvalMetricsOut(BaseModel):
    horizon_days: int
    evaluable_series_count: int
    total_actual_units: int
    baseline_predicted_units: float
    candidate_predicted_units: float
    baseline_wape_pct: Optional[float] = None
    candidate_wape_pct: Optional[float] = None
    baseline_bias_pct: Optional[float] = None
    candidate_bias_pct: Optional[float] = None
    sufficient_data: bool = True


class RollingFoldMetricsOut(BaseModel):
    fold_index: int
    regime: Literal["normal", "festival", "post_festival"]
    regime_detail: str
    train_window_end: date
    test_window_start: date
    test_window_end: date
    evaluable_series_count: int
    total_actual_units: int
    baseline_mae: float
    baseline_wape_pct: Optional[float] = None
    baseline_bias_pct: Optional[float] = None
    dow_mae: float
    dow_wape_pct: Optional[float] = None
    dow_bias_pct: Optional[float] = None
    trend_mae: float
    trend_wape_pct: Optional[float] = None
    festival_mae: float
    festival_wape_pct: Optional[float] = None
    candidate_mae: float
    candidate_wape_pct: Optional[float] = None
    candidate_bias_pct: Optional[float] = None
    candidate_horizon_wape_pct: Optional[float] = None
    beats_baseline: bool


class AblationVariantSummaryOut(BaseModel):
    variant_key: str
    variant_name: str
    mean_wape_pct: Optional[float] = None
    max_wape_pct: Optional[float] = None
    mean_mae: float
    mean_abs_bias_pct: Optional[float] = None
    folds_beating_baseline: int
    total_folds: int
    catastrophic_regressions: int
    enabled_in_candidate: bool


class ForecastEvaluationResponse(BaseModel):
    scope: str
    as_of_date: date
    latest_pos_sale_date: Optional[date] = None
    data_lag_days: Optional[int] = None
    is_stale_data: bool = False
    any_branch_stale: bool = False
    any_branch_missing_history: bool = False
    active_branch_count: int = 0
    fresh_branch_count: int = 0
    stale_branch_count: int = 0
    missing_history_branch_count: int = 0
    branch_freshness: List[BranchPosFreshnessOut] = Field(default_factory=list)
    stale_data_warning: Optional[str] = None
    evaluation_is_reliable: bool = True
    evaluation_method: str
    holdout_days: int
    train_window_start: date
    train_window_end: date
    test_window_start: date
    test_window_end: date
    evaluable_series_count: int
    insufficient_history_series_count: int
    total_test_observations: int
    total_holdout_actual_units: int
    baseline_model: ModelMetricsOut
    candidate_model: ModelMetricsOut
    active_model_selected: Literal["candidate", "baseline"]
    beats_baseline: bool
    candidate_uses_trend: bool = False
    candidate_uses_festival: bool = False
    mae_improvement_pct: Optional[float] = None
    wape_improvement_pct: Optional[float] = None
    honest_verdict: str
    planning_horizon_metrics: Optional[HorizonEvalMetricsOut] = None
    rolling_folds: List[RollingFoldMetricsOut] = Field(default_factory=list)
    ablation_summary: List[AblationVariantSummaryOut] = Field(default_factory=list)
    per_category: List[CategoryEvalMetricsOut]
    sku_samples: List[SkuEvalSampleOut]


class HistoricalDailySaleOut(BaseModel):
    date: date
    day_label: str
    actual_units: int


class DailyForecastPointOut(BaseModel):
    date: date
    day_label: str
    predicted_demand: float
    lower_bound: float
    upper_bound: float
    is_weekend: bool
    festival_name: Optional[str] = None
    festival_uplift_pct: float = 0.0


class ExplanationDriverOut(BaseModel):
    feature: str
    label: str
    feature_value: float
    shap_value: Optional[float] = None
    impact_score: float = 0.0
    direction: Literal["positive", "negative", "neutral"]
    reason: str


class ForecastExplanationOut(BaseModel):
    explanation_type: Literal["shap_ml", "rule_based"]
    model_name: str
    model_source: str
    base_value: Optional[float] = None
    predicted_daily_mean: float
    summary: str
    drivers: List[ExplanationDriverOut]


class ProductForecastDetailResponse(BaseModel):
    forecast: ProductForecastOut
    forecast_generated_at: datetime
    forecast_period_start: date
    forecast_period_end: date
    historical_daily: List[HistoricalDailySaleOut]
    daily_predictions: List[DailyForecastPointOut]
    explanation: ForecastExplanationOut


class TransferOpportunityOut(BaseModel):
    to_branch_id: str
    to_branch_code: str
    to_branch_name: str
    to_branch_current_stock: int
    to_branch_reorder_point: int
    to_branch_deficit: int
    suggested_transfer_qty: int
    reason: str


class ExcessInventoryItemOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    product_id: int
    sku: str
    product_name: str
    category: str
    unit_of_measurement: str
    current_stock: int
    in_transit_transfer_qty: int
    incoming_po_qty: int
    expected_daily_demand: float
    expected_30d_demand: float
    days_of_cover: Optional[float] = None
    target_max_stock: int
    excess_quantity: int
    unit_cost: Optional[float] = None
    excess_value: Optional[float] = None
    holding_risk: Literal["High", "Medium", "Low"]
    reason: str
    transfer_opportunities: List[TransferOpportunityOut] = Field(default_factory=list)


class ExcessInventoryResponse(BaseModel):
    scope: str
    as_of_date: date
    excess_threshold_days: int
    total_excess_items: int
    total_excess_units: int
    total_excess_value: Optional[float] = None
    items: List[ExcessInventoryItemOut]


class ModelInfoResponse(BaseModel):
    model_available: bool
    active_metadata: Optional[Dict[str, object]] = None
    public_benchmark_metadata: Optional[Dict[str, object]] = None
    workspace_retrained_metadata: Optional[Dict[str, object]] = None


class RetrainModelResponse(BaseModel):
    status: str
    message: str
    rows_available: Optional[int] = None
    distinct_dates: Optional[int] = None
    metadata: Optional[Dict[str, object]] = None


class BranchIntelligenceSummaryItemOut(BaseModel):
    branch_id: str
    branch_code: str
    branch_name: str
    sku_count: int
    total_stock_units: int
    stock_value: Optional[float] = None
    low_stock_count: int
    out_of_stock_count: int
    excess_stock_count: int
    excess_units: int
    expected_7d_demand: float
    expected_30d_demand: float
    recommended_order_units: int


class BranchIntelligenceSummaryResponse(BaseModel):
    scope: str
    as_of_date: date
    items: List[BranchIntelligenceSummaryItemOut]
