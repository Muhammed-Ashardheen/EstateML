"""Flexible regional & Indian real estate dataset preprocessing, training, and inference pipeline."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.model_selection import KFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBRegressor

from config import Config, DATASET_PROFILES
from database.database import register_model_version
from src.evaluate_model import compute_regression_metrics

REQUIRED_REGIONAL_COLUMNS = {
    "city",
    "locality",
    "property_type",
    "builtup_area_sqft",
    "bedrooms",
    "bathrooms",
    "sale_price",
}

COLUMN_ALIASES: dict[str, str] = {
    "living_area": "builtup_area_sqft",
    "built_up_area": "builtup_area_sqft",
    "land_area": "land_area_sqft",
    "plot_area": "land_area_sqft",
    "price": "sale_price",
    "actual_sale_price": "sale_price",
    "Neighborhood": "locality",
    "house_type": "property_type",
    "full_bathrooms": "bathrooms",
    "overall_quality": "construction_quality",
    "garage_capacity": "parking",
}


def haversine_km(lat1: np.ndarray, lon1: np.ndarray, lat2: float, lon2: float) -> np.ndarray:
    """Vectorized Haversine distance in kilometers from a regional city center."""
    r = 6371.0
    phi1 = np.radians(lat1)
    phi2 = np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlambda = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2.0) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(dlambda / 2.0) ** 2
    return 2.0 * r * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


class RegionalPropertyTransformer(BaseEstimator, TransformerMixin):
    """Stateless row-level feature engineering for Indian and regional real estate datasets."""

    def __init__(self, center_lat: float = 13.0827, center_lng: float = 80.2707):
        self.center_lat = center_lat
        self.center_lng = center_lng

    def fit(self, X: pd.DataFrame, y=None):  # noqa: D401
        return self

    def transform(self, X: pd.DataFrame) -> pd.DataFrame:
        df = X.copy()
        builtup = pd.to_numeric(df.get("builtup_area_sqft", 1000.0), errors="coerce").fillna(1000.0)
        land = pd.to_numeric(df.get("land_area_sqft", builtup), errors="coerce").fillna(builtup)
        df["builtup_area_sqft"] = builtup
        df["land_area_sqft"] = np.maximum(land, 0.0)
        df["builtup_to_land_ratio"] = np.where(land > 0, np.clip(builtup / land, 0.05, 10.0), 1.0)

        # Parse amenities count cleanly from comma/pipe-delimited text
        if "amenities" in df.columns:
            am_series = df["amenities"].fillna("").astype(str)
            df["amenity_count"] = am_series.apply(
                lambda s: len([tok for tok in s.replace("|", ",").split(",") if tok.strip()])
            ).astype(float)
            df = df.drop(columns=["amenities"])
        else:
            df["amenity_count"] = 0.0

        # Parse transaction_date into transaction_year if present
        if "transaction_date" in df.columns:
            parsed_dt = pd.to_datetime(df["transaction_date"], errors="coerce")
            df["transaction_year"] = parsed_dt.dt.year.fillna(datetime.now().year).astype(float)
            df = df.drop(columns=["transaction_date"])

        # Property age normalization
        current_yr = float(datetime.now().year)
        if "property_age" in df.columns:
            df["property_age"] = pd.to_numeric(df["property_age"], errors="coerce").fillna(5.0).clip(lower=0.0)
        elif "year_built" in df.columns:
            yb = pd.to_numeric(df["year_built"], errors="coerce").fillna(current_yr - 5.0)
            df["property_age"] = np.clip(current_yr - yb, 0.0, 200.0)
        else:
            df["property_age"] = 5.0

        # Geospatial distance from city center when coordinates are available
        if "latitude" in df.columns and "longitude" in df.columns:
            lat = pd.to_numeric(df["latitude"], errors="coerce").fillna(self.center_lat)
            lng = pd.to_numeric(df["longitude"], errors="coerce").fillna(self.center_lng)
            df["latitude"] = lat
            df["longitude"] = lng
            df["distance_from_center_km"] = haversine_km(
                lat.to_numpy(), lng.to_numpy(), self.center_lat, self.center_lng
            )

        if "postal_code" in df.columns:
            df["postal_code"] = df["postal_code"].fillna("UNKNOWN").astype(str)

        return df


def normalize_and_validate_regional_df(
    df: pd.DataFrame,
    region_id: str,
    min_rows: int = 30,
) -> pd.DataFrame:
    """Standardize column names, filter region, remove duplicates, and validate values."""
    if region_id not in DATASET_PROFILES:
        raise ValueError(f"Unknown region_id '{region_id}'.")

    renamed = df.rename(columns={k: v for k, v in COLUMN_ALIASES.items() if k in df.columns and v not in df.columns}).copy()
    missing = REQUIRED_REGIONAL_COLUMNS.difference(renamed.columns)
    if missing:
        raise ValueError(f"Regional dataset is missing required columns: {sorted(missing)}")

    # Drop exact duplicates
    cleaned = renamed.drop_duplicates().copy()

    # Coerce numeric target & built-up area and filter invalid records
    cleaned["sale_price"] = pd.to_numeric(cleaned["sale_price"], errors="coerce")
    cleaned["builtup_area_sqft"] = pd.to_numeric(cleaned["builtup_area_sqft"], errors="coerce")
    cleaned = cleaned.dropna(subset=["sale_price", "builtup_area_sqft"])
    cleaned = cleaned[(cleaned["sale_price"] > 10000) & (cleaned["builtup_area_sqft"] >= 100)].copy()

    # Optional city filter if single-city profile
    profile = DATASET_PROFILES[region_id]
    expected_city = profile.get("city")
    if expected_city and expected_city not in ("Multi-City", "Ames"):
        city_matches = cleaned[cleaned["city"].astype(str).str.strip().str.lower() == expected_city.lower()]
        if len(city_matches) >= min_rows:
            cleaned = city_matches.copy()

    if len(cleaned) < min_rows:
        raise ValueError(
            f"Regional dataset for '{region_id}' has only {len(cleaned)} valid rows; "
            f"at least {min_rows} verified records are required for reliable training."
        )
    return cleaned.reset_index(drop=True)


def build_regional_preprocessor(X_sample: pd.DataFrame, center_lat: float, center_lng: float) -> Pipeline:
    """Create a leakage-free Scikit-learn preprocessing pipeline for regional data (dropping 100%-empty optional columns)."""
    dom = RegionalPropertyTransformer(center_lat=center_lat, center_lng=center_lng)
    sample_out = dom.transform(X_sample)
    observed_cols = [c for c in sample_out.columns if sample_out[c].notna().any()]
    observed_df = sample_out[observed_cols]
    num_cols = observed_df.select_dtypes(include=[np.number]).columns.tolist()
    cat_cols = observed_df.select_dtypes(exclude=[np.number]).columns.tolist()

    col_tf = ColumnTransformer(
        transformers=[
            (
                "num",
                Pipeline([("imputer", SimpleImputer(strategy="median")), ("scaler", StandardScaler())]),
                num_cols,
            ),
            (
                "cat",
                Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        (
                            "encoder",
                            OneHotEncoder(
                                handle_unknown="infrequent_if_exist",
                                min_frequency=2,
                                sparse_output=False,
                            ),
                        ),
                    ]
                ),
                cat_cols,
            ),
        ],
        remainder="drop",
        verbose_feature_names_out=False,
    )
    return Pipeline([("domain", dom), ("preprocessor", col_tf)])


def train_regional_model(
    region_id: str,
    csv_path: Path | None = None,
    version_tag: str = "v1.0.0",
    min_rows: int = 30,
    models_dir: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Train, cross-validate, version, and persist an authorized regional real estate model."""
    if region_id not in DATASET_PROFILES or region_id == "ames_iowa":
        raise ValueError("Use src.train_model for ames_iowa; src.regional_pipeline is for regional datasets.")

    profile = DATASET_PROFILES[region_id]
    source_csv = Path(csv_path) if csv_path else (Config.DATA_RAW_DIR / profile["train_filename"])
    if not source_csv.exists():
        raise FileNotFoundError(
            f"Verified dataset for '{profile['region']}' not found at '{source_csv}'. "
            "Supply an authorized CSV before training; synthetic data generation is prohibited."
        )

    raw_df = pd.read_csv(source_csv)
    clean_df = normalize_and_validate_regional_df(raw_df, region_id=region_id, min_rows=min_rows)

    X = clean_df.drop(columns=["sale_price"])
    y = clean_df["sale_price"].astype(float)

    X_train, X_val, y_train, y_val = train_test_split(X, y, test_size=0.2, random_state=42)
    center = profile["center"]

    preprocessor = build_regional_preprocessor(X_train, center["lat"], center["lng"])
    X_train_proc = preprocessor.fit_transform(X_train)
    X_val_proc = preprocessor.transform(X_val)

    def _log_wrap(est):
        return TransformedTargetRegressor(regressor=est, func=np.log1p, inverse_func=np.expm1)

    candidates = {
        "Linear Regression": LinearRegression(),
        "Ridge Regression": _log_wrap(Ridge(alpha=5.0)),
        "Random Forest Regressor": _log_wrap(
            RandomForestRegressor(n_estimators=200, max_depth=16, random_state=42, n_jobs=-1)
        ),
        "Gradient Boosting Regressor": _log_wrap(
            GradientBoostingRegressor(n_estimators=250, learning_rate=0.05, max_depth=4, random_state=42)
        ),
        "XGBoost Regressor": _log_wrap(
            XGBRegressor(n_estimators=250, learning_rate=0.05, max_depth=4, random_state=42, n_jobs=-1)
        ),
    }

    n_splits = min(5, max(2, len(X_train) // 10))
    cv = KFold(n_splits=n_splits, shuffle=True, random_state=42)

    results: list[dict[str, Any]] = []
    fitted_models: dict[str, Any] = {}

    for name, est in candidates.items():
        cv_pipe = Pipeline(
            [
                ("prep", build_regional_preprocessor(X_train, center["lat"], center["lng"])),
                ("model", est),
            ]
        )
        cv_scores = cross_validate(
            cv_pipe,
            X_train,
            y_train,
            cv=cv,
            scoring={"r2": "r2", "neg_rmse": "neg_root_mean_squared_error"},
        )
        est.fit(X_train_proc, y_train)
        val_pred = np.clip(est.predict(X_val_proc), a_min=0.0, a_max=None)
        val_metrics = compute_regression_metrics(y_val.to_numpy(), val_pred)
        fitted_models[name] = est
        results.append(
            {
                "model_name": name,
                "validation_metrics": val_metrics,
                "cv_metrics": {
                    "cv_r2_mean": round(float(np.mean(cv_scores["test_r2"])), 4),
                    "cv_rmse_mean": round(float(-np.mean(cv_scores["test_neg_rmse"])), 2),
                },
            }
        )

    results.sort(key=lambda r: (r["validation_metrics"]["rmse"], -r["validation_metrics"]["r2"]))
    best = results[0]
    best_name = best["model_name"]
    best_model = fitted_models[best_name]

    # Compute training defaults for inference
    defaults: dict[str, Any] = {}
    for col in X_train.columns:
        if pd.api.types.is_numeric_dtype(X_train[col]):
            med = X_train[col].median()
            defaults[col] = 0.0 if pd.isna(med) else float(med)
        else:
            modes = X_train[col].dropna().mode()
            defaults[col] = str(modes.iloc[0]) if not modes.empty else "Unknown"

    trained_at = datetime.now(timezone.utc).isoformat()
    target_models_dir = Path(models_dir) if models_dir else Config.MODELS_DIR
    bundle_path = target_models_dir / profile["model_bundle"]
    meta_path = target_models_dir / profile["metadata_file"]
    bundle_path.parent.mkdir(parents=True, exist_ok=True)

    metadata = {
        "region_id": region_id,
        "version_tag": version_tag,
        "trained_at_utc": trained_at,
        "dataset_profile": profile,
        "best_model_name": best_name,
        "best_validation_metrics": best["validation_metrics"],
        "best_cv_metrics": best["cv_metrics"],
        "model_comparison": results,
        "train_rows": int(len(X_train)),
        "validation_rows": int(len(X_val)),
        "raw_columns": X_train.columns.tolist(),
        "defaults": defaults,
        "localities": sorted(X_train["locality"].dropna().astype(str).unique().tolist()),
    }

    bundle = {
        "preprocessor": preprocessor,
        "model": best_model,
        "metadata": metadata,
    }
    joblib.dump(bundle, bundle_path)
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    register_model_version(
        region_id=region_id,
        version_tag=version_tag,
        algorithm=best_name,
        artifact_name=str(profile["model_bundle"]),
        metrics={**best["validation_metrics"], "cv_r2": best["cv_metrics"]["cv_r2_mean"]},
        trained_at=trained_at,
        db_path=db_path,
    )
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train a regional real estate price model from a verified CSV.")
    parser.add_argument("--region", required=True, choices=[k for k in DATASET_PROFILES if k != "ames_iowa"])
    parser.add_argument("--csv", type=Path, default=None, help="Path to authorized regional CSV file")
    parser.add_argument("--version", default="v1.0.0", help="Semantic model version tag")
    args = parser.parse_args()
    info = train_regional_model(region_id=args.region, csv_path=args.csv, version_tag=args.version)
    print(f"Trained {info['best_model_name']} ({info['version_tag']}) for {info['dataset_profile']['region']}")
    print("Validation Metrics:", info["best_validation_metrics"])
