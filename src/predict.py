"""Validation, regional model routing, local explainable AI, monitoring, and ML inference."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from config import Config, DATASET_PROFILES
from src.indian_model import (
    DEFAULT_ARTIFACT_DIR,
    UnsupportedRegionError,
    predict_indian_price,
)

MAX_VALID_YEAR = datetime.now().year + 1

VALID_NEIGHBORHOODS = [
    "Blmngtn", "Blueste", "BrDale", "BrkSide", "ClearCr", "CollgCr",
    "Crawfor", "Edwards", "Gilbert", "IDOTRR", "MeadowV", "Mitchel",
    "NAmes", "NPkVill", "NWAmes", "NoRidge", "NridgHt", "OldTown",
    "SWISU", "Sawyer", "SawyerW", "Somerst", "StoneBr", "Timber", "Veenker",
]

NEIGHBORHOOD_LABELS: dict[str, str] = {
    "Blmngtn": "Bloomington Heights",
    "Blueste": "Bluestem",
    "BrDale": "Briardale",
    "BrkSide": "Brookside",
    "ClearCr": "Clear Creek",
    "CollgCr": "College Creek",
    "Crawfor": "Crawford",
    "Edwards": "Edwards",
    "Gilbert": "Gilbert",
    "IDOTRR": "Iowa DOT and Rail Road",
    "MeadowV": "Meadow Village",
    "Mitchel": "Mitchell",
    "NAmes": "North Ames",
    "NPkVill": "Northpark Villa",
    "NWAmes": "Northwest Ames",
    "NoRidge": "Northridge",
    "NridgHt": "Northridge Heights",
    "OldTown": "Old Town",
    "SWISU": "South & West of Iowa State Univ.",
    "Sawyer": "Sawyer",
    "SawyerW": "Sawyer West",
    "Somerst": "Somerset",
    "StoneBr": "Stone Brook",
    "Timber": "Timberland",
    "Veenker": "Veenker",
}

HOUSE_TYPE_LABELS: dict[str, str] = {
    "1Fam": "Single-Family Detached",
    "2fmCon": "Two-Family Conversion",
    "Duplex": "Duplex",
    "TwnhsE": "Townhouse End Unit",
    "Twnhs": "Townhouse Inside Unit",
}

EXTERIOR_QUALITY_LABELS: dict[str, str] = {
    "Ex": "Excellent",
    "Gd": "Good",
    "TA": "Average / Typical",
    "Fa": "Fair",
    "Po": "Poor",
}

GARAGE_TYPE_LABELS: dict[str, str] = {
    "Attchd": "Attached to Home",
    "Detchd": "Detached from Home",
    "BuiltIn": "Built-In (Garage part of house)",
    "Basment": "Basement Garage",
    "CarPort": "Car Port",
    "2Types": "More than one type",
    "None": "No Garage",
}


class InputValidationError(ValueError):
    """Raised when user prediction inputs fail server-side validation."""

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        summary = "; ".join(f"{k}: {v}" for k, v in errors.items())
        super().__init__(f"Invalid property inputs: {summary}")


class RegionalModelUnavailableError(RuntimeError):
    """Raised when a user requests a valuation for an untrained regional dataset (e.g. Indian city)."""

    def __init__(self, region_id: str, message: str):
        self.region_id = region_id
        super().__init__(message)


@lru_cache(maxsize=1)
def load_artifacts() -> tuple[Any, Any, dict[str, Any]]:
    """Load cached Ames baseline preprocessing pipeline, trained model, and metadata."""
    if not Config.MODEL_PATH.exists() or not Config.PREPROCESSOR_PATH.exists():
        raise FileNotFoundError(
            "Trained model artifacts not found. Run 'python -m src.train_model' first."
        )
    model = joblib.load(Config.MODEL_PATH)
    preprocessor = joblib.load(Config.PREPROCESSOR_PATH)
    metadata: dict[str, Any] = {}
    if Config.MODEL_METADATA_PATH.exists():
        with open(Config.MODEL_METADATA_PATH, "r", encoding="utf-8") as fp:
            metadata = json.load(fp)
    return preprocessor, model, metadata


@lru_cache(maxsize=8)
def load_regional_bundle(region_id: str, models_dir_str: str | None = None) -> dict[str, Any]:
    """Load a trained regional model bundle if available, else raise RegionalModelUnavailableError."""
    profile = DATASET_PROFILES.get(region_id)
    if not profile:
        raise InputValidationError({"region_id": f"Unsupported region '{region_id}'."})

    base_dir = Path(models_dir_str) if models_dir_str else Config.MODELS_DIR
    bundle_path = base_dir / str(profile.get("model_bundle", f"regional/{region_id}_bundle.pkl"))
    if not bundle_path.exists():
        raise RegionalModelUnavailableError(
            region_id=region_id,
            message=(
                f"Predictions for {profile['region']} are currently disabled because no verified "
                f"regional dataset has been trained yet. EstateML never applies the Ames, Iowa (USD) "
                f"demonstration model to Indian properties or fabricates regional prices. "
                f"To enable {profile['city']}, train an authorized dataset via "
                f"'python -m src.regional_pipeline --region {region_id} --csv data/raw/{profile['train_filename']}'."
            ),
        )
    return joblib.load(bundle_path)


def clear_artifact_cache() -> None:
    """Reset cached artifacts (useful in tests or after retraining)."""
    load_artifacts.cache_clear()
    load_regional_bundle.cache_clear()


def _parse_int(
    payload: dict[str, Any],
    key: str,
    errors: dict[str, str],
    min_val: int,
    max_val: int,
    required: bool = True,
    default: int | None = None,
) -> int | None:
    raw = payload.get(key)
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            errors[key] = "This field is required."
            return None
        return default
    try:
        num = float(raw)
        if not num.is_integer():
            errors[key] = "Must be a whole number."
            return None
        val = int(num)
    except (TypeError, ValueError):
        errors[key] = "Must be a valid integer."
        return None
    if val < min_val or val > max_val:
        errors[key] = f"Must be between {min_val} and {max_val}."
        return None
    return val


def _parse_float(
    payload: dict[str, Any],
    key: str,
    errors: dict[str, str],
    min_val: float,
    max_val: float,
    required: bool = True,
    default: float | None = None,
) -> float | None:
    raw = payload.get(key)
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            errors[key] = "This field is required."
            return None
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        errors[key] = "Must be a valid number."
        return None
    if val != val or val < min_val or val > max_val:
        errors[key] = f"Must be between {min_val:g} and {max_val:g}."
        return None
    return val


def _parse_choice(
    payload: dict[str, Any],
    key: str,
    errors: dict[str, str],
    allowed: list[str],
    required: bool = True,
    default: str | None = None,
) -> str | None:
    raw = payload.get(key)
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        if required:
            errors[key] = "This field is required."
            return None
        return default
    val = str(raw).strip()
    if val not in allowed:
        errors[key] = f"Unsupported option '{val}'."
        return None
    return val


def validate_location_payload(
    location: Any,
    region_id: str,
    errors: dict[str, str],
) -> dict[str, Any] | None:
    """Validate optional selected property location and enforce regional geographic consistency."""
    if not location or not isinstance(location, dict):
        return None

    raw_lat = location.get("latitude")
    raw_lng = location.get("longitude")
    if raw_lat in (None, "") or raw_lng in (None, ""):
        return None

    try:
        lat = float(raw_lat)
        lng = float(raw_lng)
    except (TypeError, ValueError):
        errors["location"] = "Latitude and longitude must be valid numbers."
        return None

    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lng <= 180.0):
        errors["location"] = "Coordinates are outside valid geographic bounds."
        return None

    country = str(location.get("country") or "").strip()
    state = str(location.get("state") or "").strip()
    city = str(location.get("city") or "").strip()
    postal_code = str(location.get("postal_code") or "").strip() or None
    address = str(location.get("formatted_address") or "").strip()

    # Prevent misapplying Ames, Iowa demonstration model to Indian or non-Ames coordinates
    if region_id == "ames_iowa":
        in_india_bbox = (6.0 <= lat <= 37.5) and (68.0 <= lng <= 97.5)
        if country.lower() in ("india", "in") or in_india_bbox:
            errors["location"] = (
                "Selected property coordinates are in India, while the active model is the "
                "Ames, Iowa, USA demonstration model. Switch to an Indian regional profile "
                "(requires a trained regional dataset) or select a property in Ames, Iowa."
            )
            return None
        ames_bbox = DATASET_PROFILES["ames_iowa"]["bbox"]
        # Allow a reasonable Story County / Central Iowa buffer around Ames
        if not (41.70 <= lat <= 42.35 and -94.05 <= lng <= -93.20):
            errors["location"] = (
                f"Selected coordinates ({lat:.4f}, {lng:.4f}) are outside the Ames, Iowa "
                f"supported coverage area ({ames_bbox['min_lat']}..{ames_bbox['max_lat']}, "
                f"{ames_bbox['min_lng']}..{ames_bbox['max_lng']})."
            )
            return None

    return {
        "formatted_address": address or f"{city or 'Ames'}, {state or 'Iowa'} ({lat:.4f}, {lng:.4f})",
        "locality": str(location.get("locality") or "").strip() or None,
        "city": city or DATASET_PROFILES[region_id]["city"],
        "district": str(location.get("district") or "").strip() or None,
        "state": state or DATASET_PROFILES[region_id]["state"],
        "country": country or DATASET_PROFILES[region_id]["country"],
        "postal_code": postal_code,
        "latitude": round(lat, 6),
        "longitude": round(lng, 6),
        "region_id": region_id,
        "source": str(location.get("source") or "map"),
    }


def validate_property_input(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize raw form/API property payload for Ames baseline."""
    if not isinstance(payload, dict):
        raise InputValidationError({"payload": "Request body must be a JSON object."})

    errors: dict[str, str] = {}

    living_area = _parse_float(payload, "living_area", errors, min_val=200.0, max_val=15000.0, required=True)
    overall_quality = _parse_int(payload, "overall_quality", errors, min_val=1, max_val=10, required=True)
    overall_condition = _parse_int(payload, "overall_condition", errors, min_val=1, max_val=10, required=False, default=5)
    bedrooms = _parse_int(payload, "bedrooms", errors, min_val=0, max_val=15, required=True)
    full_bathrooms = _parse_int(payload, "full_bathrooms", errors, min_val=0, max_val=8, required=True)
    half_bathrooms = _parse_int(payload, "half_bathrooms", errors, min_val=0, max_val=6, required=False, default=0)
    garage_capacity = _parse_int(payload, "garage_capacity", errors, min_val=0, max_val=6, required=False, default=2)
    basement_area = _parse_float(payload, "basement_area", errors, min_val=0.0, max_val=10000.0, required=False, default=0.0)
    floors = _parse_int(payload, "floors", errors, min_val=1, max_val=4, required=False, default=1)
    year_built = _parse_int(payload, "year_built", errors, min_val=1850, max_val=MAX_VALID_YEAR, required=True)
    year_remodeled = _parse_int(
        payload,
        "year_remodeled",
        errors,
        min_val=1850,
        max_val=MAX_VALID_YEAR,
        required=False,
        default=year_built,
    )

    neighborhood = _parse_choice(payload, "neighborhood", errors, VALID_NEIGHBORHOODS, required=True)
    house_type = _parse_choice(
        payload, "house_type", errors, list(HOUSE_TYPE_LABELS.keys()), required=False, default="1Fam"
    )
    exterior_quality = _parse_choice(
        payload, "exterior_quality", errors, list(EXTERIOR_QUALITY_LABELS.keys()), required=False, default="TA"
    )
    garage_type = _parse_choice(
        payload, "garage_type", errors, list(GARAGE_TYPE_LABELS.keys()), required=False, default="Attchd"
    )

    if year_built is not None and year_remodeled is not None and year_remodeled < year_built:
        errors["year_remodeled"] = "Year remodeled cannot be earlier than year built."

    validated_location = validate_location_payload(payload.get("location"), "ames_iowa", errors)

    if errors:
        raise InputValidationError(errors)

    if garage_type == "None" or garage_capacity == 0:
        garage_capacity = 0
        garage_type = "None"

    result = {
        "living_area": float(living_area),
        "overall_quality": int(overall_quality),
        "overall_condition": int(overall_condition),
        "bedrooms": int(bedrooms),
        "full_bathrooms": int(full_bathrooms),
        "half_bathrooms": int(half_bathrooms),
        "garage_capacity": int(garage_capacity),
        "basement_area": float(basement_area),
        "floors": int(floors),
        "year_built": int(year_built),
        "year_remodeled": int(year_remodeled),
        "neighborhood": str(neighborhood),
        "house_type": str(house_type),
        "exterior_quality": str(exterior_quality),
        "garage_type": str(garage_type),
    }
    if validated_location:
        result["location"] = validated_location
    return result


def build_model_feature_frame(
    validated: dict[str, Any],
    feature_defaults: dict[str, Any],
) -> pd.DataFrame:
    """Map validated user fields into the exact 79-column feature DataFrame expected by the pipeline."""
    defaults = dict(feature_defaults.get("defaults", {}))
    raw_columns = feature_defaults.get("raw_columns", list(defaults.keys()))
    avg_area_per_car = float(feature_defaults.get("avg_garage_area_per_car", 260.0))

    row = dict(defaults)

    living_area = validated["living_area"]
    floors = validated["floors"]
    basement_area = validated["basement_area"]
    garage_capacity = validated["garage_capacity"]
    garage_type = validated["garage_type"]
    year_built = validated["year_built"]

    row["GrLivArea"] = living_area
    row["OverallQual"] = validated["overall_quality"]
    row["OverallCond"] = validated["overall_condition"]
    row["BedroomAbvGr"] = validated["bedrooms"]
    row["FullBath"] = validated["full_bathrooms"]
    row["HalfBath"] = validated["half_bathrooms"]
    row["YearBuilt"] = year_built
    row["YearRemodAdd"] = validated["year_remodeled"]
    row["Neighborhood"] = validated["neighborhood"]
    row["BldgType"] = validated["house_type"]
    row["ExterQual"] = validated["exterior_quality"]

    if floors <= 1:
        row["1stFlrSF"] = living_area
        row["2ndFlrSF"] = 0.0
        row["HouseStyle"] = "1Story"
    else:
        row["1stFlrSF"] = round(living_area * 0.55, 1)
        row["2ndFlrSF"] = round(living_area * 0.45, 1)
        row["HouseStyle"] = "2Story"

    row["TotalBsmtSF"] = basement_area
    if basement_area <= 0:
        row["BsmtFinSF1"] = 0.0
        row["BsmtFinSF2"] = 0.0
        row["BsmtUnfSF"] = 0.0
        row["BsmtQual"] = "None"
        row["BsmtCond"] = "None"
        row["BsmtExposure"] = "None"
        row["BsmtFinType1"] = "None"
        row["BsmtFinType2"] = "None"
    else:
        row["BsmtFinSF1"] = round(basement_area * 0.5, 1)
        row["BsmtFinSF2"] = 0.0
        row["BsmtUnfSF"] = round(basement_area * 0.5, 1)

    row["GarageCars"] = garage_capacity
    row["GarageType"] = garage_type
    if garage_capacity <= 0 or garage_type == "None":
        row["GarageArea"] = 0.0
        row["GarageYrBlt"] = 0.0
        row["GarageFinish"] = "None"
        row["GarageQual"] = "None"
        row["GarageCond"] = "None"
    else:
        row["GarageArea"] = round(garage_capacity * avg_area_per_car, 1)
        row["GarageYrBlt"] = float(year_built)

    return pd.DataFrame([row], columns=raw_columns)


def format_currency(amount: float, currency_symbol: str | None = None, currency_code: str = "USD") -> str:
    """Format predicted price using USD or INR digit grouping."""
    symbol = currency_symbol or Config.DATASET_PROFILE.get("currency_symbol", "$")
    rounded = int(round(amount))
    if currency_code == "INR":
        s = str(abs(rounded))
        if len(s) > 3:
            last3 = s[-3:]
            rest = s[:-3]
            parts = []
            while len(rest) > 2:
                parts.append(rest[-2:])
                rest = rest[:-2]
            if rest:
                parts.append(rest)
            grouped = ",".join(reversed(parts)) + "," + last3
        else:
            grouped = s
        prefix = "-" if rounded < 0 else ""
        return f"{prefix}{symbol}{grouped}"
    return f"{symbol}{rounded:,}"


def compute_local_explanations(
    validated: dict[str, Any],
    predicted_price: float,
    feature_defaults: dict[str, Any],
    preprocessor: Any,
    model: Any,
    currency_symbol: str = "$",
    currency_code: str = "USD",
) -> list[dict[str, Any]]:
    """Compute per-prediction local feature impacts via counterfactual baseline ablation."""
    defaults = feature_defaults.get("defaults", {})
    baseline_overrides = [
        (
            "Overall Quality",
            f"{validated['overall_quality']}/10",
            {"overall_quality": int(defaults.get("OverallQual", 6))},
        ),
        (
            "Living Area & Floors",
            f"{validated['living_area']:,.0f} sq ft ({validated['floors']} flr)",
            {"living_area": float(defaults.get("GrLivArea", 1464.0)), "floors": 1},
        ),
        (
            "Neighborhood",
            NEIGHBORHOOD_LABELS.get(validated["neighborhood"], validated["neighborhood"]),
            {"neighborhood": str(defaults.get("Neighborhood", "NAmes"))},
        ),
        (
            "Basement Area",
            f"{validated['basement_area']:,.0f} sq ft",
            {"basement_area": float(defaults.get("TotalBsmtSF", 991.0))},
        ),
        (
            "Construction & Remodel",
            f"Built {validated['year_built']} / Remod {validated['year_remodeled']}",
            {
                "year_built": int(defaults.get("YearBuilt", 1973)),
                "year_remodeled": int(defaults.get("YearRemodAdd", 1994)),
            },
        ),
        (
            "Garage Capacity & Type",
            f"{validated['garage_capacity']} car ({validated['garage_type']})",
            {
                "garage_capacity": int(defaults.get("GarageCars", 2)),
                "garage_type": "Attchd",
            },
        ),
        (
            "Exterior Quality",
            EXTERIOR_QUALITY_LABELS.get(validated["exterior_quality"], validated["exterior_quality"]),
            {"exterior_quality": str(defaults.get("ExterQual", "TA"))},
        ),
        (
            "Bedrooms & Bathrooms",
            f"{validated['bedrooms']} bd / {validated['full_bathrooms']}f {validated['half_bathrooms']}h",
            {
                "bedrooms": int(defaults.get("BedroomAbvGr", 3)),
                "full_bathrooms": int(defaults.get("FullBath", 2)),
                "half_bathrooms": int(defaults.get("HalfBath", 0)),
            },
        ),
    ]

    frames = []
    for _, _, patch in baseline_overrides:
        cf_input = dict(validated)
        cf_input.update(patch)
        frames.append(build_model_feature_frame(cf_input, feature_defaults))

    batch_df = pd.concat(frames, ignore_index=True)
    transformed_batch = preprocessor.transform(batch_df)
    cf_preds = model.predict(transformed_batch)

    contributions: list[dict[str, Any]] = []
    for idx, (factor_name, display_val, _) in enumerate(baseline_overrides):
        cf_price = max(0.0, float(cf_preds[idx]))
        impact = round(predicted_price - cf_price, 2)
        sign = "+" if impact >= 0 else "-"
        contributions.append(
            {
                "factor": factor_name,
                "value": display_val,
                "impact": impact,
                "formatted_impact": f"{sign}{format_currency(abs(impact), currency_symbol, currency_code)}",
                "direction": "positive" if impact > 250 else ("negative" if impact < -250 else "neutral"),
            }
        )

    contributions.sort(key=lambda item: abs(item["impact"]), reverse=True)
    return contributions[:6]


def evaluate_input_monitoring(validated: dict[str, Any]) -> tuple[list[str], str]:
    """Check inputs against Ames historical training distribution (1872-2010, 334-4676 sq ft)."""
    warnings: list[str] = []
    if validated["living_area"] > 3600 or validated["living_area"] < 500:
        warnings.append(
            f"Living area ({validated['living_area']:,.0f} sq ft) lies in the extreme tail of the training distribution; uncertainty band widened."
        )
    if validated["year_built"] > 2010:
        warnings.append(
            f"Year built ({validated['year_built']}) is newer than the Ames dataset sales window (2006–2010); evaluated as a new-build equivalent."
        )
    if validated["basement_area"] > 3000:
        warnings.append("Basement area exceeds 99th percentile of historical Ames records.")

    confidence_level = "moderate_extrapolation" if warnings else "high_in_distribution"
    return warnings, confidence_level


def _predict_regional_bundle(payload: dict[str, Any], region_id: str, models_dir: Path | None = None) -> dict[str, Any]:
    """Run inference using a trained regional/Indian model bundle."""
    bundle = load_regional_bundle(region_id, str(models_dir) if models_dir else None)
    preprocessor = bundle["preprocessor"]
    model = bundle["model"]
    meta = bundle["metadata"]
    profile = DATASET_PROFILES[region_id]

    errors: dict[str, str] = {}
    builtup = _parse_float(
        payload,
        "builtup_area_sqft" if "builtup_area_sqft" in payload else "living_area",
        errors,
        min_val=150.0,
        max_val=25000.0,
        required=True,
    )
    land = _parse_float(payload, "land_area_sqft", errors, min_val=0.0, max_val=100000.0, required=False, default=builtup)
    bedrooms = _parse_int(payload, "bedrooms", errors, min_val=0, max_val=15, required=True)
    bathrooms = _parse_int(
        payload,
        "bathrooms" if "bathrooms" in payload else "full_bathrooms",
        errors,
        min_val=0,
        max_val=12,
        required=True,
    )
    floors = _parse_int(payload, "floors", errors, min_val=1, max_val=30, required=False, default=1)
    quality = _parse_int(
        payload,
        "construction_quality" if "construction_quality" in payload else "overall_quality",
        errors,
        min_val=1,
        max_val=10,
        required=False,
        default=7,
    )
    parking = _parse_int(
        payload,
        "parking" if "parking" in payload else "garage_capacity",
        errors,
        min_val=0,
        max_val=10,
        required=False,
        default=1,
    )
    year_built = _parse_int(payload, "year_built", errors, min_val=1900, max_val=MAX_VALID_YEAR, required=False, default=2018)
    validated_loc = validate_location_payload(payload.get("location"), region_id, errors)
    if errors:
        raise InputValidationError(errors)

    row = dict(meta.get("defaults", {}))
    locality = str(payload.get("locality") or payload.get("neighborhood") or row.get("locality", profile["city"])).strip()
    prop_type = str(payload.get("property_type") or payload.get("house_type") or row.get("property_type", "Apartment")).strip()

    row.update(
        {
            "city": profile["city"],
            "locality": locality,
            "property_type": prop_type,
            "builtup_area_sqft": float(builtup),
            "land_area_sqft": float(land or builtup),
            "bedrooms": int(bedrooms),
            "bathrooms": int(bathrooms),
            "floors": int(floors),
            "construction_quality": int(quality),
            "parking": int(parking),
            "property_age": max(0.0, float(datetime.now().year - int(year_built))),
        }
    )
    if validated_loc:
        row["latitude"] = validated_loc["latitude"]
        row["longitude"] = validated_loc["longitude"]
        if validated_loc.get("postal_code"):
            row["postal_code"] = validated_loc["postal_code"]

    raw_cols = meta.get("raw_columns", list(row.keys()))
    feature_df = pd.DataFrame([{c: row.get(c) for c in raw_cols}], columns=raw_cols)
    transformed = preprocessor.transform(feature_df)
    predicted_price = max(0.0, round(float(model.predict(transformed)[0]), 2))

    val_rmse = float(meta.get("best_validation_metrics", {}).get("rmse", 0.0))
    lower = max(0.0, round(predicted_price - val_rmse, 2)) if val_rmse else None
    upper = round(predicted_price + val_rmse, 2) if val_rmse else None
    sym = profile["currency_symbol"]
    cc = profile["currency_code"]

    normalized_inputs = {
        "living_area": float(builtup),
        "overall_quality": int(quality),
        "overall_condition": 5,
        "bedrooms": int(bedrooms),
        "full_bathrooms": int(bathrooms),
        "half_bathrooms": 0,
        "garage_capacity": int(parking),
        "basement_area": 0.0,
        "floors": int(floors),
        "year_built": int(year_built),
        "year_remodeled": int(year_built),
        "neighborhood": locality,
        "house_type": prop_type,
        "exterior_quality": "Gd",
        "garage_type": "Attchd" if parking else "None",
    }
    if validated_loc:
        normalized_inputs["location"] = validated_loc

    return {
        "predicted_price": predicted_price,
        "formatted_price": format_currency(predicted_price, sym, cc),
        "currency_code": cc,
        "currency_symbol": sym,
        "region_id": region_id,
        "dataset_region": profile["region"],
        "is_demo_model": False,
        "model_used": meta.get("best_model_name", "Regional Regression Model"),
        "model_version": meta.get("version_tag", "v1.0.0"),
        "predicted_at_utc": datetime.now(timezone.utc).isoformat(),
        "estimated_range": {
            "lower": lower,
            "upper": upper,
            "formatted_lower": format_currency(lower, sym, cc) if lower is not None else None,
            "formatted_upper": format_currency(upper, sym, cc) if upper is not None else None,
            "confidence_level": "high_in_distribution",
            "note": "Approximate ±1 validation RMSE statistical range",
        },
        "important_factors": [],
        "monitoring_warnings": [],
        "location": validated_loc,
        "disclaimer": profile["disclaimer"],
        "inputs": normalized_inputs,
    }


def _predict_indian_model(payload: dict[str, Any], region_id: str) -> dict[str, Any]:
    """Run the approved v1.0.0 Indian HGB artifacts without creating regional bundles."""
    city = str(payload.get("city") or "").strip()
    if not city:
        location = payload.get("location")
        if isinstance(location, dict):
            city = str(location.get("city") or "").strip()
    city = city.title()

    city_route_map = {
        "in_tn_chennai": {"Chennai"},
        "in_other": {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Kolkata"},
    }
    allowed = city_route_map.get(region_id)
    if allowed is None:
        raise RegionalModelUnavailableError(
            region_id,
            "Predictions for this Indian region are unsupported by the trained v1.0.0 model.",
        )
    if city not in allowed:
        raise InputValidationError(
            {
                "city": (
                    f"City '{city or '(missing)'}' does not match region '{region_id}'. "
                    f"Select one of: {', '.join(sorted(allowed))}."
                )
            }
        )

    indian_payload = {
        "city": city,
        "locality": str(payload.get("locality") or payload.get("neighborhood") or "").strip(),
        "property_type": str(payload.get("property_type") or payload.get("house_type") or "Apartment").strip(),
        "builtup_area_sqft": payload.get("builtup_area_sqft", payload.get("living_area")),
        "bedrooms": payload.get("bedrooms"),
        "bathrooms": payload.get("bathrooms", payload.get("full_bathrooms")),
        "balconies": payload.get("balconies", payload.get("half_bathrooms")),
        "parking": payload.get("parking", payload.get("garage_capacity")),
        "resale": payload.get("resale", 0),
        "amenities": payload.get("amenities"),
    }

    try:
        result = predict_indian_price(indian_payload)
    except UnsupportedRegionError as exc:
        raise RegionalModelUnavailableError(region_id, str(exc)) from exc
    except ValueError as exc:
        message = str(exc)
        errors: dict[str, str] = {}
        if "locality" in message:
            errors["locality"] = message
        elif "bedrooms" in message:
            errors["bedrooms"] = message
        elif "builtup_area_sqft" in message:
            errors["living_area"] = message
        elif "property_type" in message:
            errors["property_type"] = message
        else:
            errors["payload"] = message
        raise InputValidationError(errors) from exc

    profile = DATASET_PROFILES[region_id]
    predicted_price = float(result["predicted_price_inr"])
    lower = float(result["interval_80pct_inr"][0])
    upper = float(result["interval_80pct_inr"][1])

    warnings: list[str] = []
    if not result["locality_seen_in_training"]:
        warnings.append(
            "This locality was not seen during model training. The prediction is extrapolative and less reliable."
        )
    if result["confidence"] == "low":
        warnings.append(
            "Low-confidence market: Kolkata has limited training support (55 cleaned listings)."
        )

    normalized_inputs = {
        **indian_payload,
        "builtup_area_sqft": float(indian_payload["builtup_area_sqft"]),
        "bedrooms": int(indian_payload["bedrooms"]),
        "bathrooms": (
            float(indian_payload["bathrooms"])
            if indian_payload["bathrooms"] not in (None, "")
            else None
        ),
        "full_bathrooms": (
            int(indian_payload["bathrooms"])
            if indian_payload["bathrooms"] not in (None, "")
            else 2
        ),
        "half_bathrooms": int(indian_payload.get("balconies") or 0),
        "living_area": float(indian_payload["builtup_area_sqft"]),
        "garage_capacity": int(indian_payload.get("parking") or 0),
        "basement_area": 0.0,
        "floors": 1,
        "year_built": 2000,
        "year_remodeled": 2000,
        "overall_quality": 6,
        "overall_condition": 5,
        "currency_code": "INR",
    }
    if isinstance(payload.get("location"), dict):
        normalized_inputs["location"] = payload["location"]

    return {
        "predicted_price": predicted_price,
        "formatted_price": format_currency(predicted_price, "₹", "INR"),
        "currency_code": "INR",
        "currency_symbol": "₹",
        "region_id": region_id,
        "dataset_region": profile["region"],
        "is_demo_model": False,
        "model_used": result["model_name"],
        "model_version": result["model_version"],
        "predicted_at_utc": datetime.now(timezone.utc).isoformat(),
        "estimated_range": {
            "lower": lower,
            "upper": upper,
            "formatted_lower": format_currency(lower, "₹", "INR"),
            "formatted_upper": format_currency(upper, "₹", "INR"),
            "confidence_level": "empirical_80pct",
            "note": "80% empirical interval from city validation residuals",
        },
        "important_factors": [],
        "monitoring_warnings": warnings,
        "locality_seen_in_training": result["locality_seen_in_training"],
        "confidence": result["confidence"],
        "location": payload.get("location") if isinstance(payload.get("location"), dict) else None,
        "disclaimer": result["disclaimer"],
        "inputs": normalized_inputs,
    }


def predict_house_price(
    payload: dict[str, Any],
    models_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate property details, route to regional ML pipeline, and return explainable prediction."""
    if not isinstance(payload, dict):
        raise InputValidationError({"payload": "Request body must be a JSON object."})

    region_id = str(payload.get("region_id") or "ames_iowa").strip()
    if region_id not in DATASET_PROFILES:
        raise InputValidationError({"region_id": f"Unsupported region '{region_id}'."})

    if region_id != "ames_iowa":
        if region_id in {"in_tn_salem", "in_tn_coimbatore"}:
            raise RegionalModelUnavailableError(
                region_id,
                f"Predictions for {DATASET_PROFILES[region_id]['region']} are unsupported "
                "because no verified property-level training dataset is available.",
            )
        if region_id in {"in_tn_chennai", "in_other"}:
            if not DEFAULT_ARTIFACT_DIR.exists():
                raise RegionalModelUnavailableError(
                    region_id,
                    "The Indian v1.0.0 model artifacts are not available on this server.",
                )
            return _predict_indian_model(payload, region_id)
        return _predict_regional_bundle(payload, region_id=region_id, models_dir=models_dir)

    validated = validate_property_input(payload)
    preprocessor, model, metadata = load_artifacts()

    feature_defaults = metadata.get("feature_defaults")
    if not feature_defaults:
        raise RuntimeError("Model metadata missing 'feature_defaults'. Retrain model pipeline.")

    feature_df = build_model_feature_frame(validated, feature_defaults)
    transformed = preprocessor.transform(feature_df)
    raw_pred = float(model.predict(transformed)[0])
    predicted_price = max(0.0, round(raw_pred, 2))

    monitoring_warnings, confidence_level = evaluate_input_monitoring(validated)
    multiplier = 1.35 if monitoring_warnings else 1.0

    val_rmse = float(metadata.get("best_validation_metrics", {}).get("rmse", 0.0))
    band = val_rmse * multiplier
    lower_bound = max(0.0, round(predicted_price - band, 2)) if val_rmse else None
    upper_bound = round(predicted_price + band, 2) if val_rmse else None

    profile = DATASET_PROFILES["ames_iowa"]
    sym = profile["currency_symbol"]
    cc = profile["currency_code"]

    important_factors = compute_local_explanations(
        validated=validated,
        predicted_price=predicted_price,
        feature_defaults=feature_defaults,
        preprocessor=preprocessor,
        model=model,
        currency_symbol=sym,
        currency_code=cc,
    )

    return {
        "predicted_price": predicted_price,
        "formatted_price": format_currency(predicted_price, sym, cc),
        "currency_code": cc,
        "currency_symbol": sym,
        "region_id": "ames_iowa",
        "dataset_region": profile["region"],
        "is_demo_model": True,
        "model_used": metadata.get("best_model_name", "Gradient Boosting Regressor"),
        "model_version": metadata.get("model_version", Config.MODEL_VERSION),
        "predicted_at_utc": datetime.now(timezone.utc).isoformat(),
        "estimated_range": {
            "lower": lower_bound,
            "upper": upper_bound,
            "formatted_lower": format_currency(lower_bound, sym, cc) if lower_bound is not None else None,
            "formatted_upper": format_currency(upper_bound, sym, cc) if upper_bound is not None else None,
            "confidence_level": confidence_level,
            "note": (
                "Widened ±1.35 validation RMSE range due to tail inputs"
                if monitoring_warnings
                else "Approximate ±1 validation RMSE statistical range"
            ),
        },
        "important_factors": important_factors,
        "monitoring_warnings": monitoring_warnings,
        "location": validated.get("location"),
        "disclaimer": profile["disclaimer"],
        "inputs": {k: v for k, v in validated.items() if k != "location"},
    }
