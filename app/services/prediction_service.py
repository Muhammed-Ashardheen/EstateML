"""Business logic connecting regional ML prediction pipeline and relational database history."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config import Config, get_regional_catalog
from database.database import (
    delete_prediction_record,
    list_model_versions,
    list_prediction_history,
    save_prediction_record,
)
from src.predict import (
    EXTERIOR_QUALITY_LABELS,
    GARAGE_TYPE_LABELS,
    HOUSE_TYPE_LABELS,
    MAX_VALID_YEAR,
    NEIGHBORHOOD_LABELS,
    VALID_NEIGHBORHOODS,
    load_artifacts,
    predict_house_price,
)


def get_form_options() -> dict[str, Any]:
    """Return dropdown options, regional catalog, and metadata for the prediction form."""
    return {
        "neighborhoods": [
            {"code": code, "label": f"{NEIGHBORHOOD_LABELS.get(code, code)} ({code})"}
            for code in VALID_NEIGHBORHOODS
        ],
        "house_types": [
            {"code": code, "label": label}
            for code, label in HOUSE_TYPE_LABELS.items()
        ],
        "exterior_qualities": [
            {"code": code, "label": f"{label} ({code})"}
            for code, label in EXTERIOR_QUALITY_LABELS.items()
        ],
        "garage_types": [
            {"code": code, "label": label}
            for code, label in GARAGE_TYPE_LABELS.items()
        ],
        "max_year": MAX_VALID_YEAR,
        "dataset_profile": Config.DATASET_PROFILE,
        "regional_catalog": get_regional_catalog(),
        "indian_supported_cities": [
            "Chennai",
            "Bengaluru",
            "Mumbai",
            "Delhi",
            "Hyderabad",
            "Kolkata",
        ],
        "indian_property_types": ["Apartment", "Independent House"],
    }


def get_model_info(db_path: Path | None = None) -> dict[str, Any]:
    """Return sanitized model metadata, version history, and regional catalog."""
    if not Config.MODEL_METADATA_PATH.exists():
        raise FileNotFoundError("Model metadata is not available. Train the model first.")
    with open(Config.MODEL_METADATA_PATH, "r", encoding="utf-8") as fp:
        raw = json.load(fp)

    return {
        "model_version": raw.get("model_version", Config.MODEL_VERSION),
        "trained_at_utc": raw.get("trained_at_utc"),
        "dataset_profile": raw.get("dataset_profile"),
        "best_model_name": raw.get("best_model_name"),
        "selection_criterion": raw.get("selection_criterion"),
        "best_validation_metrics": raw.get("best_validation_metrics"),
        "best_cv_metrics": raw.get("best_cv_metrics"),
        "model_comparison": raw.get("model_comparison", []),
        "feature_importance": raw.get("feature_importance", []),
        "train_rows": raw.get("train_rows"),
        "validation_rows": raw.get("validation_rows"),
        "encoded_feature_count": raw.get("encoded_feature_count"),
        "registered_versions": list_model_versions(db_path=db_path),
        "regional_catalog": get_regional_catalog(),
        "explainability_note": (
            "Feature importance and local counterfactual impacts measure how strongly each feature "
            "affects model predictions; they describe model behavior and do not establish causation."
        ),
    }


def create_prediction(
    payload: dict[str, Any],
    persist: bool = True,
    db_path: Path | None = None,
    *,
    user_id: int | None = None,
    guest_token: str | None = None,
    models_dir: Path | None = None,
) -> dict[str, Any]:
    """Run regional ML prediction and persist it to relational tables + prediction_history."""
    result = predict_house_price(payload, models_dir=models_dir)
    if persist:
        est_range = result.get("estimated_range") or {}
        record_id = save_prediction_record(
            inputs=result["inputs"],
            predicted_price=result["predicted_price"],
            formatted_price=result["formatted_price"],
            model_used=result["model_used"],
            db_path=db_path,
            user_id=user_id,
            guest_token=guest_token,
            region_id=result.get("region_id", "ames_iowa"),
            currency_code=result.get("currency_code", "USD"),
            model_version=result.get("model_version", Config.MODEL_VERSION),
            location_data=result.get("location"),
            uncertainty_lower=est_range.get("lower"),
            uncertainty_upper=est_range.get("upper"),
            confidence_note=est_range.get("note"),
            explanation=result.get("important_factors"),
        )
        result["history_id"] = record_id
    return result


def get_history(
    limit: int = 100,
    db_path: Path | None = None,
    *,
    user_id: int | None = None,
    guest_token: str | None = None,
    enforce_isolation: bool = False,
) -> list[dict[str, Any]]:
    """Fetch stored prediction history records enriched with readable labels."""
    rows = list_prediction_history(
        limit=limit,
        db_path=db_path,
        user_id=user_id,
        guest_token=guest_token,
        enforce_isolation=enforce_isolation,
    )
    for row in rows:
        row["neighborhood_label"] = NEIGHBORHOOD_LABELS.get(
            row["neighborhood"], row["neighborhood"]
        )
        row["house_type_label"] = HOUSE_TYPE_LABELS.get(
            row["house_type"], row["house_type"]
        )
        row["exterior_quality_label"] = EXTERIOR_QUALITY_LABELS.get(
            row["exterior_quality"], row["exterior_quality"]
        )
        row["garage_type_label"] = GARAGE_TYPE_LABELS.get(
            row["garage_type"], row["garage_type"]
        )
    return rows


def remove_history_item(
    record_id: int,
    db_path: Path | None = None,
    *,
    user_id: int | None = None,
    guest_token: str | None = None,
    enforce_isolation: bool = False,
) -> bool:
    """Delete a history entry by ID respecting user ownership."""
    return delete_prediction_record(
        record_id=record_id,
        db_path=db_path,
        user_id=user_id,
        guest_token=guest_token,
        enforce_isolation=enforce_isolation,
    )


def check_model_ready() -> bool:
    """Check whether baseline model artifacts can be loaded cleanly."""
    try:
        load_artifacts()
        return True
    except Exception:
        return False
