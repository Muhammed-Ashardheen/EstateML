"""Application configuration with hardened secret validation, session security, and regional profiles."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

LOCAL_DEV_FALLBACK_SECRET = "local-dev-only-non-production-secret-key-estateml-dev-mode"

REJECTED_PLACEHOLDER_SECRETS = {
    "",
    "dev",
    "test",
    "secret",
    "secret-key",
    "secret_key",
    "changeme",
    "change-me",
    "default",
    "password",
    "your-secret-key",
    "replace-with-a-long-random-secret-key",
    "replace-with-64-char-cryptographic-random-hex-secret",
    "test-only-ephemeral-key",
    LOCAL_DEV_FALLBACK_SECRET,
}

REJECTED_SECRET_PREFIXES = (
    "replace-with",
    "placeholder",
    "changeme",
    "change-me",
    "your-secret",
    "example-",
    "local-dev-only",
)


def validate_production_secret_key(secret_key: Any) -> None:
    """Validate that a production SECRET_KEY is present, non-placeholder, and high-entropy.

    Never includes the secret value itself in exception messages or logs.
    """
    if not isinstance(secret_key, str) or not secret_key.strip():
        raise RuntimeError(
            "Production startup blocked: SECRET_KEY environment variable is missing or empty. "
            "Set a strong random SECRET_KEY (>= 32 characters) in your environment."
        )

    candidate = secret_key.strip()
    lowered = candidate.lower()

    if lowered in REJECTED_PLACEHOLDER_SECRETS or any(
        lowered.startswith(prefix) for prefix in REJECTED_SECRET_PREFIXES
    ):
        raise RuntimeError(
            "Production startup blocked: SECRET_KEY is set to an insecure placeholder or development value. "
            "Generate a real cryptographic key with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )

    if len(candidate) < 32 or len(set(candidate)) < 8:
        raise RuntimeError(
            "Production startup blocked: SECRET_KEY must be at least 32 characters long with sufficient entropy."
        )


DATASET_PROFILES: dict[str, dict[str, Any]] = {
    "ames_iowa": {
        "id": "ames_iowa",
        "name": "Kaggle House Prices: Advanced Regression Techniques",
        "region": "Ames, Iowa, USA",
        "city": "Ames",
        "state": "Iowa",
        "country": "USA",
        "currency_code": "USD",
        "currency_symbol": "$",
        "train_filename": "train.csv",
        "test_filename": "test.csv",
        "target_column": "SalePrice",
        "is_demo_baseline": True,
        "center": {"lat": 42.0308, "lng": -93.6319},
        "bbox": {"min_lat": 41.97, "max_lat": 42.09, "min_lng": -93.72, "max_lng": -93.54},
        "source_url": "https://www.kaggle.com/competitions/house-prices-advanced-regression-techniques",
        "disclaimer": (
            "Demonstration model trained on historical residential sales in Ames, Iowa, USA "
            "(Kaggle House Prices dataset). Statistical estimates are not guaranteed selling "
            "prices, certified appraisals, or valuations for Indian real estate markets."
        ),
    },
    "in_tn_salem": {
        "id": "in_tn_salem",
        "name": "Salem Residential Property Valuation Dataset",
        "region": "Salem, Tamil Nadu, India",
        "city": "Salem",
        "state": "Tamil Nadu",
        "country": "India",
        "currency_code": "INR",
        "currency_symbol": "₹",
        "train_filename": "regional/salem_tn.csv",
        "model_bundle": "regional/in_tn_salem_bundle.pkl",
        "metadata_file": "regional/in_tn_salem_metadata.json",
        "target_column": "sale_price",
        "is_demo_baseline": False,
        "center": {"lat": 11.6643, "lng": 78.1460},
        "bbox": {"min_lat": 11.55, "max_lat": 11.78, "min_lng": 78.02, "max_lng": 78.28},
        "source_url": "Authorized regional dataset required (data/raw/regional/salem_tn.csv)",
        "disclaimer": (
            "Regional model slot for Salem, Tamil Nadu, India. Predictions are enabled only "
            "after training on a verified, legally licensed Salem transaction dataset."
        ),
    },
    "in_tn_chennai": {
        "id": "in_tn_chennai",
        "name": "Chennai Metropolitan Residential Property Dataset",
        "region": "Chennai, Tamil Nadu, India",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "country": "India",
        "currency_code": "INR",
        "currency_symbol": "₹",
        "train_filename": "regional/chennai_tn.csv",
        "model_bundle": "regional/in_tn_chennai_bundle.pkl",
        "metadata_file": "regional/in_tn_chennai_metadata.json",
        "target_column": "sale_price",
        "is_demo_baseline": False,
        "center": {"lat": 13.0827, "lng": 80.2707},
        "bbox": {"min_lat": 12.82, "max_lat": 13.26, "min_lng": 80.08, "max_lng": 80.35},
        "source_url": "Authorized regional dataset required (data/raw/regional/chennai_tn.csv)",
        "disclaimer": (
            "Statistical estimate from public CC0 Indian listing data (asking prices, not registered "
            "sale deeds). Not a professional valuation."
        ),
    },
    "in_tn_coimbatore": {
        "id": "in_tn_coimbatore",
        "name": "Coimbatore Residential Property Valuation Dataset",
        "region": "Coimbatore, Tamil Nadu, India",
        "city": "Coimbatore",
        "state": "Tamil Nadu",
        "country": "India",
        "currency_code": "INR",
        "currency_symbol": "₹",
        "train_filename": "regional/coimbatore_tn.csv",
        "model_bundle": "regional/in_tn_coimbatore_bundle.pkl",
        "metadata_file": "regional/in_tn_coimbatore_metadata.json",
        "target_column": "sale_price",
        "is_demo_baseline": False,
        "center": {"lat": 11.0168, "lng": 76.9558},
        "bbox": {"min_lat": 10.88, "max_lat": 11.16, "min_lng": 76.84, "max_lng": 77.12},
        "source_url": "Authorized regional dataset required (data/raw/regional/coimbatore_tn.csv)",
        "disclaimer": (
            "Regional model slot for Coimbatore, Tamil Nadu, India. Predictions are enabled only "
            "after training on a verified, legally licensed Coimbatore transaction dataset."
        ),
    },
    "in_other": {
        "id": "in_other",
        "name": "India Multi-City Residential Property Dataset",
        "region": "Other Indian Cities",
        "city": "Multi-City",
        "state": "India",
        "country": "India",
        "currency_code": "INR",
        "currency_symbol": "₹",
        "train_filename": "regional/india_other.csv",
        "model_bundle": "regional/in_other_bundle.pkl",
        "metadata_file": "regional/in_other_metadata.json",
        "target_column": "sale_price",
        "is_demo_baseline": False,
        "center": {"lat": 20.5937, "lng": 78.9629},
        "bbox": {"min_lat": 8.0, "max_lat": 37.1, "min_lng": 68.1, "max_lng": 97.4},
        "source_url": "Authorized regional dataset required (data/raw/regional/india_other.csv)",
        "disclaimer": (
            "Statistical estimate from public CC0 Indian listing data (asking prices, not registered "
            "sale deeds). Not a professional valuation."
        ),
    },
}


def get_regional_catalog(models_dir: Path | None = None, data_raw_dir: Path | None = None) -> list[dict[str, Any]]:
    """Inspect disk artifacts to report availability of every configured regional dataset/model."""
    m_dir = models_dir or (BASE_DIR / "models")
    d_dir = data_raw_dir or (BASE_DIR / "data" / "raw")
    catalog: list[dict[str, Any]] = []
    for region_id, profile in DATASET_PROFILES.items():
        if region_id == "ames_iowa":
            model_ready = (m_dir / "best_model.pkl").exists() and (m_dir / "preprocessing_pipeline.pkl").exists()
            dataset_present = (d_dir / profile["train_filename"]).exists()
            status = "active_demo" if model_ready else "untrained"
        elif region_id in {"in_tn_chennai", "in_other"}:
            indian_dir = m_dir / "indian"
            model_ready = all(
                (indian_dir / filename).exists()
                for filename in (
                    "indian_price_model_v1_0_0.pkl",
                    "indian_preprocessing_pipeline_v1_0_0.pkl",
                    "indian_model_metadata_v1_0_0.json",
                )
            )
            dataset_present = model_ready
            status = "active_indian" if model_ready else "awaiting_verified_dataset"
        else:
            bundle_rel = profile.get("model_bundle", f"regional/{region_id}_bundle.pkl")
            model_ready = (m_dir / bundle_rel).exists()
            dataset_present = (d_dir / profile["train_filename"]).exists()
            status = "active_regional" if model_ready else ("dataset_ready_untrained" if dataset_present else "awaiting_verified_dataset")
        catalog.append(
            {
                "id": region_id,
                "name": profile["name"],
                "region": profile["region"],
                "city": profile["city"],
                "state": profile["state"],
                "country": profile["country"],
                "currency_code": profile["currency_code"],
                "currency_symbol": profile["currency_symbol"],
                "is_demo_baseline": bool(profile.get("is_demo_baseline", False)),
                "model_available": model_ready,
                "dataset_present": dataset_present,
                "status": status,
                "center": profile["center"],
                "bbox": profile["bbox"],
                "disclaimer": profile["disclaimer"],
            }
        )
    return catalog


class Config:
    """Base configuration loaded from environment variables (never auto-generates random worker secrets)."""

    BASE_DIR: Path = BASE_DIR
    DATA_DIR: Path = BASE_DIR / "data"
    DATA_RAW_DIR: Path = DATA_DIR / "raw"
    DATA_PROCESSED_DIR: Path = DATA_DIR / "processed"
    MODELS_DIR: Path = BASE_DIR / "models"
    REGIONAL_MODELS_DIR: Path = MODELS_DIR / "regional"
    NOTEBOOKS_DIR: Path = BASE_DIR / "notebooks"
    DATABASE_DIR: Path = BASE_DIR / "database"
    BACKUP_DIR: Path = DATABASE_DIR / "backups"
    STATIC_CHARTS_DIR: Path = BASE_DIR / "app" / "static" / "images" / "charts"

    # Security & Flask Settings (debug disabled by default)
    ENV: str = os.environ.get("FLASK_ENV", "development").strip().lower()
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "").strip()
    DEBUG: bool = os.environ.get("FLASK_DEBUG", "false").strip().lower() == "true"
    TESTING: bool = False
    HOST: str = os.environ.get("HOST", "127.0.0.1")
    PORT: int = int(os.environ.get("PORT", "5000"))
    JSON_SORT_KEYS: bool = False

    # Session Cookie Security & Lifetime
    SESSION_COOKIE_NAME: str = "estateml_session"
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_SECURE: bool = os.environ.get("SESSION_COOKIE_SECURE", "false").strip().lower() == "true"
    SESSION_REFRESH_EACH_REQUEST: bool = True
    PERMANENT_SESSION_LIFETIME: timedelta = timedelta(
        hours=max(1, int(os.environ.get("SESSION_LIFETIME_HOURS", "12")))
    )

    # CSRF & Reverse Proxy Configuration (ProxyFix is strictly opt-in)
    CSRF_ENABLED: bool = True
    TRUST_PROXY_HEADERS: bool = os.environ.get("TRUST_PROXY_HEADERS", "false").strip().lower() == "true"
    TRUSTED_PROXY_COUNT: int = max(0, int(os.environ.get("TRUSTED_PROXY_COUNT", "0")))

    # Rate Limiting & CORS
    RATE_LIMIT_ENABLED: bool = os.environ.get("RATE_LIMIT_ENABLED", "true").strip().lower() == "true"
    RATE_LIMIT_PER_MINUTE: int = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "120"))
    RATE_LIMIT_BACKEND: str = os.environ.get("RATE_LIMIT_BACKEND", "memory").strip().lower()
    REDIS_URL: str = os.environ.get("REDIS_URL", "").strip()
    CORS_ALLOWED_ORIGINS: list[str] = [
        o.strip()
        for o in os.environ.get(
            "CORS_ALLOWED_ORIGINS", "http://127.0.0.1:5000,http://localhost:5000"
        ).split(",")
        if o.strip()
    ]

    # Location Intelligence (OpenStreetMap Nominatim + Offline Reference Catalog)
    GEOCODING_PROVIDER: str = os.environ.get("GEOCODING_PROVIDER", "osm_nominatim")
    GEOCODING_ENABLE_LIVE: bool = os.environ.get("GEOCODING_ENABLE_LIVE", "true").strip().lower() == "true"
    NOMINATIM_BASE_URL: str = os.environ.get("NOMINATIM_BASE_URL", "https://nominatim.openstreetmap.org")
    NOMINATIM_USER_AGENT: str = os.environ.get(
        "NOMINATIM_USER_AGENT", "EstateML-RealEstatePlatform/2.0 (Academic-Portfolio-App)"
    )
    GEOCODING_TIMEOUT_SECONDS: float = float(os.environ.get("GEOCODING_TIMEOUT_SECONDS", "4.0"))

    # Dataset Profile (dataset-driven architecture)
    ACTIVE_DATASET: str = os.environ.get("ACTIVE_DATASET", "ames_iowa")
    DATASET_PROFILE: dict[str, Any] = DATASET_PROFILES.get(
        ACTIVE_DATASET, DATASET_PROFILES["ames_iowa"]
    )

    RAW_TRAIN_PATH: Path = DATA_RAW_DIR / DATASET_PROFILE["train_filename"]
    RAW_TEST_PATH: Path = DATA_RAW_DIR / str(DATASET_PROFILE.get("test_filename", "test.csv"))
    PROCESSED_TRAIN_PATH: Path = DATA_PROCESSED_DIR / "cleaned_train.csv"
    EDA_SUMMARY_PATH: Path = DATA_PROCESSED_DIR / "eda_summary.json"

    # Baseline Model Artifacts (Ames, Iowa)
    MODEL_VERSION: str = os.environ.get("MODEL_VERSION", "v2.0.0")
    MODEL_PATH: Path = MODELS_DIR / "best_model.pkl"
    PREPROCESSOR_PATH: Path = MODELS_DIR / "preprocessing_pipeline.pkl"
    MODEL_METADATA_PATH: Path = MODELS_DIR / "model_metadata.json"

    # Database Configuration (SQLite default)
    DATABASE_PATH: Path = Path(
        os.environ.get("DATABASE_PATH", str(DATABASE_DIR / "predictions.db"))
    )
    DATABASE_URL: str = os.environ.get("DATABASE_URL", "").strip()


class DevelopmentConfig(Config):
    """Local development configuration (preserves zero-setup local runs with a fixed dev key)."""

    ENV: str = "development"
    DEBUG: bool = os.environ.get("FLASK_DEBUG", "false").strip().lower() == "true"
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "").strip() or LOCAL_DEV_FALLBACK_SECRET
    SESSION_COOKIE_SECURE: bool = os.environ.get("SESSION_COOKIE_SECURE", "false").strip().lower() == "true"
    DATABASE_URL: str = ""


class ProductionConfig(Config):
    """Hardened HTTPS production configuration requiring a validated SECRET_KEY from environment."""

    ENV: str = "production"
    DEBUG: bool = False
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "").strip()
    SESSION_COOKIE_SECURE: bool = os.environ.get("SESSION_COOKIE_SECURE", "true").strip().lower() == "true"
    PREFERRED_URL_SCHEME: str = "https"


class TestingConfig(Config):
    """Isolated testing configuration (preserves SQLite as default test backend unless overridden)."""

    TESTING: bool = True
    DEBUG: bool = False
    ENV: str = "testing"
    SECRET_KEY: str = "test-only-ephemeral-key"
    DATABASE_URL: str = ""
    SESSION_COOKIE_SECURE: bool = False
    GEOCODING_ENABLE_LIVE: bool = False
    RATE_LIMIT_ENABLED: bool = False
