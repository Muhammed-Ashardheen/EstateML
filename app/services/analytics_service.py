"""Analytics and ML explainability service combining dataset EDA, model metrics, and DB trends."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import Config, get_regional_catalog
from database.database import get_history_analytics_summary, list_model_versions
from src.predict import NEIGHBORHOOD_LABELS


def get_analytics_payload(
    db_path: Path | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Combine EDA summary, model comparison metrics, explainability, and live DB history stats."""
    if not Config.EDA_SUMMARY_PATH.exists():
        raise FileNotFoundError("EDA summary not found. Run preprocessing first.")
    if not Config.MODEL_METADATA_PATH.exists():
        raise FileNotFoundError("Model metadata not found. Run model training first.")

    with open(Config.EDA_SUMMARY_PATH, "r", encoding="utf-8") as fp:
        eda = json.load(fp)
    with open(Config.MODEL_METADATA_PATH, "r", encoding="utf-8") as fp:
        model_meta = json.load(fp)

    neighborhood_summary = [
        {
            **item,
            "label": NEIGHBORHOOD_LABELS.get(item["neighborhood"], item["neighborhood"]),
        }
        for item in eda.get("neighborhood_summary", [])
    ]

    chart_files = eda.get("generated_charts", []) + model_meta.get("evaluation_charts", [])
    chart_urls = {
        name.replace(".png", ""): f"/static/images/charts/{name}"
        for name in chart_files
    }

    history_summary = get_history_analytics_summary(db_path=db_path, user_id=user_id)

    return {
        "dataset_profile": eda.get("dataset_profile", Config.DATASET_PROFILE),
        "dataset_stats": {
            "total_records": eda.get("total_records"),
            "total_columns": eda.get("total_columns"),
            "numeric_features": eda.get("numeric_features"),
            "categorical_features": eda.get("categorical_features"),
            "train_rows": model_meta.get("train_rows"),
            "validation_rows": model_meta.get("validation_rows"),
            "encoded_feature_count": model_meta.get("encoded_feature_count"),
            "exact_duplicates": eda.get("exact_duplicates"),
            "extreme_leverage_outliers": eda.get("extreme_leverage_outliers"),
        },
        "price_stats": eda.get("price_stats", {}),
        "price_histogram": eda.get("price_histogram", {}),
        "neighborhood_summary": neighborhood_summary,
        "quality_summary": eda.get("quality_summary", []),
        "top_correlations": eda.get("top_correlations", []),
        "best_model_name": model_meta.get("best_model_name"),
        "model_version": model_meta.get("model_version", Config.MODEL_VERSION),
        "best_validation_metrics": model_meta.get("best_validation_metrics", {}),
        "best_cv_metrics": model_meta.get("best_cv_metrics", {}),
        "model_comparison": model_meta.get("model_comparison", []),
        "feature_importance": model_meta.get("feature_importance", []),
        "actual_vs_predicted_samples": model_meta.get("actual_vs_predicted_samples", []),
        "history_analytics": history_summary,
        "regional_catalog": get_regional_catalog(),
        "model_versions": list_model_versions(db_path=db_path),
        "charts": chart_urls,
        "explainability_note": (
            "Permutation feature importance shows how much validation R² decreases when a "
            "feature's values are shuffled. It explains model reliance, not real-world causation."
        ),
    }
