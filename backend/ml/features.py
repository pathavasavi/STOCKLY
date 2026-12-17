from __future__ import annotations

from datetime import date, timedelta
import math
from typing import Dict, List, Optional, Sequence, Tuple

FEATURE_NAMES: List[str] = [
    "lag_1",
    "lag_2",
    "lag_3",
    "lag_7",
    "lag_14",
    "rolling_mean_7",
    "rolling_mean_14",
    "rolling_mean_28",
    "rolling_std_14",
    "nonzero_ratio_14",
    "recent_trend_ratio",
    "day_of_week",
    "is_weekend",
    "is_friday",
    "day_of_month",
    "month",
    "is_month_end",
    "is_festival_window",
    "days_to_festival",
    "branch_dow_mean",
]

FEATURE_LABELS: Dict[str, str] = {
    "lag_1": "Previous Day Sales",
    "lag_2": "Sales 2 Days Ago",
    "lag_3": "Sales 3 Days Ago",
    "lag_7": "Same Weekday Last Week",
    "lag_14": "Same Weekday 2 Weeks Ago",
    "rolling_mean_7": "7-Day Average Daily Sales",
    "rolling_mean_14": "14-Day Average Daily Sales",
    "rolling_mean_28": "28-Day Baseline Daily Sales",
    "rolling_std_14": "14-Day Demand Volatility",
    "nonzero_ratio_14": "Recent Active Sale Frequency (14d)",
    "recent_trend_ratio": "Recent Sales Momentum (7d vs 28d)",
    "day_of_week": "Day of Week",
    "is_weekend": "Weekend Demand Effect",
    "is_friday": "Friday Pre-Weekend Lift",
    "day_of_month": "Day of Month",
    "month": "Seasonal Month",
    "is_month_end": "Month-End Shopping Period",
    "is_festival_window": "Festival Peak Window",
    "days_to_festival": "Proximity to Upcoming Festival",
    "branch_dow_mean": "Branch Historical Weekday Average",
}


def compute_causal_features_for_day(
    *,
    target_date: date,
    history_by_date: Dict[date, float],
    active_dates_sorted: Sequence[date],
    festival_window_dates: Optional[set[date]] = None,
    upcoming_festival_dates: Optional[Sequence[date]] = None,
) -> Dict[str, float]:
    """
    Build strictly causal features for `target_date` using ONLY observations strictly < `target_date`.
    Works identically for offline panel training and live recursive 7-day forecasting.
    """
    prior_dates = [d for d in active_dates_sorted if d < target_date]

    def _val_days_ago(days: int) -> float:
        d = target_date - timedelta(days=days)
        if d in history_by_date:
            return float(history_by_date[d])
        # If exact calendar day wasn't an active trading day, check nearest prior active day within 2d only for lag_1
        if days == 1 and prior_dates:
            return float(history_by_date.get(prior_dates[-1], 0.0))
        return 0.0

    # Trailing windows using active trading days strictly before target_date when sparse gaps exist
    last_7_vals = [float(history_by_date.get(d, 0.0)) for d in prior_dates[-7:]]
    last_14_vals = [float(history_by_date.get(d, 0.0)) for d in prior_dates[-14:]]
    last_28_vals = [float(history_by_date.get(d, 0.0)) for d in prior_dates[-28:]]

    mean_7 = sum(last_7_vals) / len(last_7_vals) if last_7_vals else 0.0
    mean_14 = sum(last_14_vals) / len(last_14_vals) if last_14_vals else 0.0
    mean_28 = sum(last_28_vals) / len(last_28_vals) if last_28_vals else 0.0

    if len(last_14_vals) >= 2:
        var_14 = sum((x - mean_14) ** 2 for x in last_14_vals) / len(last_14_vals)
        std_14 = math.sqrt(var_14)
    else:
        std_14 = 0.0

    nonzero_14 = (
        sum(1 for x in last_14_vals if x > 0) / len(last_14_vals)
        if last_14_vals
        else 0.0
    )
    trend_ratio = (mean_7 + 0.1) / (mean_28 + 0.1)

    dow = target_date.weekday()
    same_dow_vals = [
        float(history_by_date.get(d, 0.0))
        for d in prior_dates[-56:]
        if d.weekday() == dow
    ]
    branch_dow_mean = (
        sum(same_dow_vals) / len(same_dow_vals)
        if same_dow_vals
        else mean_14
    )

    lag_1 = _val_days_ago(1)
    lag_2 = _val_days_ago(2)
    lag_3 = _val_days_ago(3)
    lag_7 = _val_days_ago(7) if (target_date - timedelta(days=7)) in history_by_date else branch_dow_mean
    lag_14 = _val_days_ago(14) if (target_date - timedelta(days=14)) in history_by_date else branch_dow_mean

    is_fest = 1.0 if (festival_window_dates and target_date in festival_window_dates) else 0.0
    days_to_fest = 30.0
    if upcoming_festival_dates:
        diffs = [
            (fd - target_date).days
            for fd in upcoming_festival_dates
            if 0 <= (fd - target_date).days <= 30
        ]
        if diffs:
            days_to_fest = float(min(diffs))

    return {
        "lag_1": round(lag_1, 4),
        "lag_2": round(lag_2, 4),
        "lag_3": round(lag_3, 4),
        "lag_7": round(lag_7, 4),
        "lag_14": round(lag_14, 4),
        "rolling_mean_7": round(mean_7, 4),
        "rolling_mean_14": round(mean_14, 4),
        "rolling_mean_28": round(mean_28, 4),
        "rolling_std_14": round(std_14, 4),
        "nonzero_ratio_14": round(nonzero_14, 4),
        "recent_trend_ratio": round(trend_ratio, 4),
        "day_of_week": float(dow),
        "is_weekend": 1.0 if dow >= 5 else 0.0,
        "is_friday": 1.0 if dow == 4 else 0.0,
        "day_of_month": float(target_date.day),
        "month": float(target_date.month),
        "is_month_end": 1.0 if target_date.day >= 25 else 0.0,
        "is_festival_window": is_fest,
        "days_to_festival": days_to_fest,
        "branch_dow_mean": round(branch_dow_mean, 4),
    }


def format_feature_reason(feature_name: str, feature_value: float, shap_val: float) -> str:
    """Turn a feature name, value, and SHAP contribution into plain business English."""
    direction = "increased" if shap_val >= 0 else "reduced"
    if feature_name in ("rolling_mean_7", "rolling_mean_14", "rolling_mean_28"):
        return f"{FEATURE_LABELS[feature_name]} ({feature_value:.1f} units/day) {direction} expected demand"
    if feature_name in ("lag_1", "lag_7", "lag_14", "branch_dow_mean"):
        return f"{FEATURE_LABELS[feature_name]} ({feature_value:.1f} units) {direction} forecast"
    if feature_name == "recent_trend_ratio":
        pct = (feature_value - 1.0) * 100.0
        trend_word = "accelerating" if pct >= 5 else ("softening" if pct <= -5 else "steady")
        return f"Recent 7d vs 28d sales trend ({pct:+.0f}%, {trend_word}) {direction} demand"
    if feature_name == "is_weekend":
        return (
            "Weekend shopping pattern boosted expected demand"
            if feature_value >= 0.5 and shap_val >= 0
            else "Weekday vs weekend schedule adjusted expected demand"
        )
    if feature_name == "is_festival_window":
        return (
            "Active festival shopping window boosted forecast"
            if feature_value >= 0.5
            else "Non-festival baseline period"
        )
    if feature_name == "days_to_festival":
        if feature_value < 30:
            return f"Upcoming festival in {int(round(feature_value))} days influenced demand"
        return "No immediate festival within 30 days"
    if feature_name == "rolling_std_14":
        return f"Recent demand variability (std {feature_value:.1f}) {direction} forecast"
    if feature_name == "nonzero_ratio_14":
        return f"Active sales on {feature_value * 100:.0f}% of recent days {direction} forecast"
    return f"{FEATURE_LABELS.get(feature_name, feature_name)} ({feature_value:.1f}) {direction} forecast"
