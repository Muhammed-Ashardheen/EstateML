"""India-focused real-estate model: feature engineering and inference helpers.

This module is deliberately independent from the active (Ames) production
model.  Artifacts produced by ``src/train_indian_model.py`` live under
``models/indian/`` and are NOT wired into the Flask routes until a separate,
approved integration step.

Units
-----
* Target / predictions: Indian Rupees (INR), exact rupees (not lakhs/crores).
* Areas: square feet (sq.ft).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACT_DIR = PROJECT_ROOT / "models" / "indian"
MODEL_VERSION = "1.0.0"
VERSION_TAG = "v" + MODEL_VERSION.replace(".", "_")

MODEL_FILENAME = f"indian_price_model_{VERSION_TAG}.pkl"
PIPELINE_FILENAME = f"indian_preprocessing_pipeline_{VERSION_TAG}.pkl"
METADATA_FILENAME = f"indian_model_metadata_{VERSION_TAG}.json"

# Key amenity flags parsed from the comma-separated ``amenities`` column.
KEY_AMENITIES = {
    "has_lift": ("lift",),
    "has_gym": ("gymnasium", "gym"),
    "has_pool": ("swimming pool",),
    "has_security": ("24x7 security", "security"),
    "has_power_backup": ("power backup",),
    "has_clubhouse": ("club house", "clubhouse"),
}

# Raw input columns the feature engineer understands.
RAW_INPUT_COLUMNS = [
    "city", "locality", "property_type", "builtup_area_sqft", "bedrooms",
    "bathrooms", "balconies", "parking", "resale", "amenities",
]

CORE_NUMERIC = ["builtup_area_sqft", "log_builtup_area", "bedrooms", "area_per_bedroom"]
ENRICHED_NUMERIC = CORE_NUMERIC + [
    "bathrooms", "bath_to_bed_ratio", "balconies", "parking", "resale",
    "amenity_count", "amenities_known", *KEY_AMENITIES.keys(),
]
LOW_CARD_CATEGORICAL = ["city", "property_type"]
HIGH_CARD_CATEGORICAL = ["city_locality"]

FEATURE_SETS = {
    "core": {"numeric": CORE_NUMERIC},
    "enriched": {"numeric": ENRICHED_NUMERIC},
}


def normalise_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return " ".join(str(value).strip().split())


class IndianFeatureEngineer(BaseEstimator, TransformerMixin):
    """Stateless, row-wise feature engineering (no target information used)."""

    def fit(self, X, y=None):  # noqa: D401 - sklearn API
        return self

    def transform(self, X):
        df = pd.DataFrame(X).copy()
        for col in RAW_INPUT_COLUMNS:
            if col not in df.columns:
                df[col] = np.nan
        out = pd.DataFrame(index=df.index)
        city = df["city"].map(normalise_text).str.title()
        locality = df["locality"].map(normalise_text).str.title()
        out["city"] = city
        out["property_type"] = df["property_type"].map(normalise_text).replace("", "Apartment")
        out["city_locality"] = city + "::" + locality

        area = pd.to_numeric(df["builtup_area_sqft"], errors="coerce")
        beds = pd.to_numeric(df["bedrooms"], errors="coerce")
        baths = pd.to_numeric(df["bathrooms"], errors="coerce")
        out["builtup_area_sqft"] = area
        out["log_builtup_area"] = np.log1p(area)
        out["bedrooms"] = beds
        out["area_per_bedroom"] = area / beds.where(beds > 0)
        out["bathrooms"] = baths
        out["bath_to_bed_ratio"] = baths / beds.where(beds > 0)
        out["balconies"] = pd.to_numeric(df["balconies"], errors="coerce")
        out["parking"] = pd.to_numeric(df["parking"], errors="coerce")
        out["resale"] = pd.to_numeric(df["resale"], errors="coerce")

        # amenities: NaN => unknown; "" => known, none listed.
        amen_raw = df["amenities"]
        known = amen_raw.notna()
        amen_lower = amen_raw.fillna("").astype(str).str.lower()
        tokens = amen_lower.map(lambda s: [t.strip() for t in s.split(",") if t.strip()])
        out["amenities_known"] = known.astype(float)
        out["amenity_count"] = tokens.map(len).astype(float).where(known)
        for flag, names in KEY_AMENITIES.items():
            out[flag] = tokens.map(lambda ts, n=names: float(any(t in n for t in ts))).where(known)
        return out

    def get_feature_names_out(self, input_features=None):
        return np.array(["city", "property_type", "city_locality", "builtup_area_sqft", "log_builtup_area",
                         "bedrooms", "area_per_bedroom", "bathrooms", "bath_to_bed_ratio", "balconies",
                         "parking", "resale", "amenities_known", "amenity_count", *KEY_AMENITIES.keys()],
                        dtype=object)


# --------------------------------------------------------------------------
# Inference
# --------------------------------------------------------------------------
class UnsupportedRegionError(ValueError):
    """Raised when a prediction is requested for a region without training data."""


_CACHE: dict[str, Any] = {}


def load_indian_artifacts(artifact_dir: Path | str | None = None) -> dict[str, Any]:
    directory = Path(artifact_dir) if artifact_dir else DEFAULT_ARTIFACT_DIR
    key = str(directory.resolve())
    if key not in _CACHE:
        metadata = json.loads((directory / METADATA_FILENAME).read_text(encoding="utf-8"))
        _CACHE[key] = {
            "pipeline": joblib.load(directory / PIPELINE_FILENAME),
            "model": joblib.load(directory / MODEL_FILENAME),
            "metadata": metadata,
        }
    return _CACHE[key]


def _validate_payload(payload: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    city = normalise_text(payload.get("city")).title()
    regions = metadata["supported_regions"]
    supported = {r["city"]: r for r in regions["supported_high_confidence"]}
    low_conf = {r["city"]: r for r in regions["supported_low_confidence"]}
    if city not in supported and city not in low_conf:
        raise UnsupportedRegionError(
            f"City '{city or '(missing)'}' is not covered by the Indian training data; "
            "prediction refused rather than extrapolated."
        )
    area = payload.get("builtup_area_sqft")
    beds = payload.get("bedrooms")
    try:
        area = float(area)
        beds = int(beds)
    except (TypeError, ValueError) as exc:
        raise ValueError("builtup_area_sqft and bedrooms are required numeric fields") from exc
    lim = metadata["input_ranges"]
    if not (lim["builtup_area_sqft"]["min"] <= area <= lim["builtup_area_sqft"]["max"]):
        raise ValueError("builtup_area_sqft outside the supported training range")
    if not (lim["bedrooms"]["min"] <= beds <= lim["bedrooms"]["max"]):
        raise ValueError("bedrooms outside the supported training range")
    if not normalise_text(payload.get("locality")):
        raise ValueError("locality is required")
    row = {col: payload.get(col) for col in RAW_INPUT_COLUMNS}
    row.update(city=city, builtup_area_sqft=area, bedrooms=beds)
    if isinstance(row.get("amenities"), (list, tuple)):
        row["amenities"] = ",".join(str(a) for a in row["amenities"])
    return {"row": row, "confidence": "high" if city in supported else "low"}


def predict_indian_price(payload: dict[str, Any], artifact_dir: Path | str | None = None) -> dict[str, Any]:
    """Predict a sale price in INR using the saved Indian pipeline + model."""
    art = load_indian_artifacts(artifact_dir)
    meta = art["metadata"]
    checked = _validate_payload(payload, meta)
    frame = pd.DataFrame([checked["row"]], columns=RAW_INPUT_COLUMNS)
    features = art["pipeline"].transform(frame)
    price = float(art["model"].predict(features)[0])
    if not math.isfinite(price) or price <= 0:
        raise RuntimeError("Model produced a non-finite or non-positive prediction")

    city = checked["row"]["city"]
    band = meta["uncertainty"]["validation_log_residual_quantiles"].get(
        city, meta["uncertainty"]["validation_log_residual_quantiles"]["__overall__"]
    )
    known_localities = set(meta.get("training_localities", {}).get(city, []))
    locality = normalise_text(checked["row"]["locality"]).title()
    return {
        "predicted_price_inr": round(price, 2),
        "currency": "INR",
        "area_unit": "sq.ft",
        "interval_80pct_inr": [round(price * math.exp(band["q10"]), 2), round(price * math.exp(band["q90"]), 2)],
        "city": city,
        "locality_seen_in_training": locality in known_localities,
        "confidence": checked["confidence"],
        "model_version": meta["model_version"],
        "model_name": meta["selected_model"]["name"],
        "disclaimer": meta["disclaimer"],
    }
