from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

import joblib
import numpy as np
import pandas as pd
import shap
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Branch, PosBill, PosBillItem, Product
from ml.features import (
    FEATURE_LABELS,
    FEATURE_NAMES,
    compute_causal_features_for_day,
    format_feature_reason,
)
from ml.train_demand_model import (
    ARTIFACTS_DIR,
    METADATA_ARTIFACT_PATH,
    MODEL_ARTIFACT_PATH,
    build_panel_feature_frame,
    train_and_evaluate_frame,
)

_MODEL_CACHE_LOCK = threading.Lock()
_MODEL_CACHE: Dict[str, Tuple[float, Dict[str, Any], shap.TreeExplainer]] = {}


def _artifact_paths_for_business(business_id: Optional[int]) -> Tuple[Path, Path]:
    if business_id is not None:
        ws_model = ARTIFACTS_DIR / f"workspace_{business_id}_demand_model.joblib"
        ws_meta = ARTIFACTS_DIR / f"workspace_{business_id}_metadata.json"
        if ws_model.exists() and ws_meta.exists():
            return ws_model, ws_meta
    return MODEL_ARTIFACT_PATH, METADATA_ARTIFACT_PATH


def get_loaded_ml_bundle(
    business_id: Optional[int] = None,
) -> Optional[Tuple[Dict[str, Any], shap.TreeExplainer, Dict[str, Any]]]:
    """Load persisted ML model + SHAP TreeExplainer + evaluation metadata (cached by mtime)."""
    model_path, meta_path = _artifact_paths_for_business(business_id)
    if not model_path.exists() or not meta_path.exists():
        return None

    mtime = model_path.stat().st_mtime
    cache_key = str(model_path)

    with _MODEL_CACHE_LOCK:
        cached = _MODEL_CACHE.get(cache_key)
        if cached is not None and cached[0] == mtime:
            bundle, explainer = cached[1], cached[2]
        else:
            bundle = joblib.load(model_path)
            explainer = shap.TreeExplainer(bundle["model"])
            _MODEL_CACHE[cache_key] = (mtime, bundle, explainer)

    with meta_path.open("r", encoding="utf-8") as f:
        metadata = json.load(f)

    return bundle, explainer, metadata


def get_model_info_payload(business_id: Optional[int] = None) -> Dict[str, Any]:
    """Return model training/evaluation metadata and public dataset manifest."""
    public_meta: Optional[Dict[str, Any]] = None
    if METADATA_ARTIFACT_PATH.exists():
        with METADATA_ARTIFACT_PATH.open("r", encoding="utf-8") as f:
            public_meta = json.load(f)

    ws_meta: Optional[Dict[str, Any]] = None
    if business_id is not None:
        ws_meta_path = ARTIFACTS_DIR / f"workspace_{business_id}_metadata.json"
        if ws_meta_path.exists():
            with ws_meta_path.open("r", encoding="utf-8") as f:
                ws_meta = json.load(f)

    active_meta = ws_meta or public_meta
    return {
        "model_available": active_meta is not None,
        "active_metadata": active_meta,
        "public_benchmark_metadata": public_meta,
        "workspace_retrained_metadata": ws_meta,
    }


def predict_horizon_ml_with_shap(
    *,
    bundle: Dict[str, Any],
    explainer: shap.TreeExplainer,
    history_by_date: Dict[date, int],
    active_dates_sorted: Sequence[date],
    start_date: date,
    horizon_days: int = 30,
    festival_window_dates: Optional[set[date]] = None,
    upcoming_festival_dates: Optional[Sequence[date]] = None,
) -> Tuple[List[float], Dict[str, Any]]:
    """
    Generate recursive daily ML forecasts for `horizon_days` starting at `start_date`
    and compute genuine SHAP TreeExplainer feature contributions over the next 7 days.
    """
    model = bundle["model"]
    feature_names: List[str] = bundle.get("feature_names", FEATURE_NAMES)

    sim_history: Dict[date, float] = {d: float(q) for d, q in history_by_date.items()}
    sim_active_dates = list(active_dates_sorted)

    daily_preds: List[float] = []
    seven_day_feature_rows: List[List[float]] = []
    seven_day_feature_dicts: List[Dict[str, float]] = []

    for i in range(horizon_days):
        target_d = start_date + timedelta(days=i)
        feats = compute_causal_features_for_day(
            target_date=target_d,
            history_by_date=sim_history,
            active_dates_sorted=sim_active_dates,
            festival_window_dates=festival_window_dates,
            upcoming_festival_dates=upcoming_festival_dates,
        )
        row_vec = [float(feats[fn]) for fn in feature_names]
        pred_val = float(max(0.0, model.predict(np.asarray([row_vec], dtype=float))[0]))
        daily_preds.append(pred_val)
        if i < 7:
            seven_day_feature_rows.append(row_vec)
            seven_day_feature_dicts.append(feats)
        sim_history[target_d] = pred_val
        sim_active_dates.append(target_d)

    # Compute genuine SHAP TreeExplainer values across the 7-day forecast horizon
    X_7 = np.asarray(seven_day_feature_rows, dtype=float)
    shap_matrix = np.asarray(explainer.shap_values(X_7), dtype=float)
    mean_shap_7 = np.mean(shap_matrix, axis=0)
    mean_feats_7 = {
        fn: float(np.mean([fd[fn] for fd in seven_day_feature_dicts]))
        for fn in feature_names
    }

    exp_val_raw = explainer.expected_value
    if isinstance(exp_val_raw, (list, np.ndarray)):
        base_value = float(np.asarray(exp_val_raw).ravel()[0])
    else:
        base_value = float(exp_val_raw)

    avg_pred_7 = float(np.mean(daily_preds[:7])) if daily_preds else 0.0

    drivers = []
    for idx, fn in enumerate(feature_names):
        sv = float(mean_shap_7[idx])
        fv = float(mean_feats_7[fn])
        drivers.append(
            {
                "feature": fn,
                "label": FEATURE_LABELS.get(fn, fn),
                "feature_value": round(fv, 2),
                "shap_value": round(sv, 3),
                "direction": "positive" if sv >= 0 else "negative",
                "reason": format_feature_reason(fn, fv, sv),
            }
        )
    drivers.sort(key=lambda d: -abs(d["shap_value"]))

    shap_payload = {
        "explanation_type": "shap_ml",
        "model_name": bundle.get("model_name", "HistGradientBoostingRegressor"),
        "model_source": bundle.get("training_source", "public_uci_online_retail"),
        "base_value": round(base_value, 3),
        "predicted_daily_mean": round(avg_pred_7, 3),
        "top_drivers": drivers[:7],
    }
    return daily_preds, shap_payload


def retrain_workspace_ml_model(
    db: Session,
    *,
    business_id: int,
    festival_window_dates: Optional[set[date]] = None,
    upcoming_festival_dates: Optional[Sequence[date]] = None,
) -> Dict[str, Any]:
    """
    Retrain the demand ML model exclusively on the business's real POS transactions
    using chronological Train / Validation / Test splits (no random leakage, no UCI mixing).
    """
    dialect_name = db.bind.dialect.name if db.bind is not None else "postgresql"
    sale_day_expr = (
        func.date(func.timezone("UTC", PosBill.created_at))
        if dialect_name == "postgresql"
        else func.date(PosBill.created_at)
    )

    branch_ids_stmt = select(Branch.id).where(
        Branch.business_id == business_id,
        Branch.is_active.is_(True),
    )

    # Active trading days per branch
    active_stmt = (
        select(PosBill.branch_id.label("branch_id"), sale_day_expr.label("sale_day"))
        .where(
            func.lower(PosBill.status).notin_(["cancelled", "voided"]),
            PosBill.branch_id.in_(branch_ids_stmt),
        )
        .group_by(PosBill.branch_id, sale_day_expr)
    )
    branch_active_dates: Dict[str, List[date]] = {}
    for row in db.execute(active_stmt).all():
        d_val = row.sale_day if isinstance(row.sale_day, date) else date.fromisoformat(str(row.sale_day))
        branch_active_dates.setdefault(row.branch_id, []).append(d_val)
    for b_id in branch_active_dates:
        branch_active_dates[b_id] = sorted(set(branch_active_dates[b_id]))

    # Daily SKU quantities per branch
    prod_join = or_(
        and_(PosBillItem.product_id == Product.id, Product.business_id == business_id),
        and_(
            PosBillItem.product_id.is_(None),
            func.lower(PosBillItem.sku) == func.lower(Product.sku),
            Product.business_id == business_id,
        ),
    )
    sales_stmt = (
        select(
            PosBill.branch_id.label("branch_id"),
            Product.sku.label("sku"),
            sale_day_expr.label("sale_day"),
            func.coalesce(func.sum(PosBillItem.quantity), 0).label("qty"),
        )
        .select_from(PosBillItem)
        .join(PosBill, PosBill.id == PosBillItem.bill_id)
        .join(Product, prod_join)
        .where(
            func.lower(PosBill.status).notin_(["cancelled", "voided"]),
            PosBill.branch_id.in_(branch_ids_stmt),
        )
        .group_by(PosBill.branch_id, Product.sku, sale_day_expr)
    )

    series_map: Dict[Tuple[str, str], Dict[date, int]] = {}
    for row in db.execute(sales_stmt).all():
        d_val = row.sale_day if isinstance(row.sale_day, date) else date.fromisoformat(str(row.sale_day))
        qty = int(row.qty or 0)
        if qty <= 0:
            continue
        series_map.setdefault((row.branch_id, row.sku), {})[d_val] = qty

    panel_rows: List[Dict[str, Any]] = []
    for (b_id, sku), qty_by_day in series_map.items():
        if not qty_by_day:
            continue
        first_d = min(qty_by_day.keys())
        last_d = max(qty_by_day.keys())
        for d in branch_active_dates.get(b_id, []):
            if first_d <= d <= last_d:
                panel_rows.append(
                    {
                        "store": b_id,
                        "sku": sku,
                        "date": d.isoformat(),
                        "quantity": int(qty_by_day.get(d, 0)),
                    }
                )

    if not panel_rows:
        return {
            "status": "insufficient_data",
            "message": "No valid historical POS transactions found for this workspace yet.",
            "rows_available": 0,
        }

    panel_df = pd.DataFrame(panel_rows)
    feat_df = build_panel_feature_frame(
        panel_df,
        min_prior_days=14,
        festival_window_dates=festival_window_dates,
        upcoming_festival_dates=upcoming_festival_dates,
    )

    unique_dates = feat_df["date_obj"].nunique() if not feat_df.empty else 0
    if len(feat_df) < 120 or unique_dates < 15:
        return {
            "status": "insufficient_data",
            "message": (
                f"Workspace POS history has {len(feat_df)} chronological feature rows across "
                f"{unique_dates} dates (requires >= 120 rows and >= 15 distinct dates after 14-day warmup). "
                "Retained active fallback model without fabricating metrics."
            ),
            "rows_available": int(len(feat_df)),
            "distinct_dates": int(unique_dates),
        }

    ws_model_path = ARTIFACTS_DIR / f"workspace_{business_id}_demand_model.joblib"
    ws_meta_path = ARTIFACTS_DIR / f"workspace_{business_id}_metadata.json"

    dataset_info = {
        "dataset_name": f"STOCKLY Workspace #{business_id} Live POS History",
        "source_url": "internal://pos_bills",
        "license": "Proprietary Business Data",
        "processed_panel_rows": int(len(panel_df)),
        "store_count": int(panel_df["store"].nunique()),
        "sku_count": int(panel_df["sku"].nunique()),
        "series_count": int(panel_df.groupby(["store", "sku"]).ngroups),
        "date_min": str(panel_df["date"].min()),
        "date_max": str(panel_df["date"].max()),
    }

    metadata = train_and_evaluate_frame(
        feat_df,
        source_label="workspace_pos_retrained",
        dataset_info=dataset_info,
        artifact_path=ws_model_path,
        metadata_path=ws_meta_path,
    )

    with _MODEL_CACHE_LOCK:
        _MODEL_CACHE.pop(str(ws_model_path), None)

    return {
        "status": "retrained",
        "message": (
            f"Retrained {metadata['model_name']} on {len(feat_df)} live workspace POS rows "
            f"(Test MAE {metadata['selected_test_metrics']['mae']}, "
            f"RMSE {metadata['selected_test_metrics']['rmse']}, "
            f"WAPE {metadata['selected_test_metrics']['wape_pct']}%)."
        ),
        "metadata": metadata,
    }
