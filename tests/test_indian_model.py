"""Step 3.3 - India model artifact, loading and prediction tests.

These tests use the saved artifacts under models/indian/ (produced by
``python -m src.train_indian_model``). They never write to any database.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd
import pytest

from src.indian_model import (DEFAULT_ARTIFACT_DIR, METADATA_FILENAME, MODEL_FILENAME,
                              PIPELINE_FILENAME, IndianFeatureEngineer, UnsupportedRegionError,
                              load_indian_artifacts, predict_indian_price)

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_PRESENT = all((DEFAULT_ARTIFACT_DIR / f).exists()
                        for f in (MODEL_FILENAME, PIPELINE_FILENAME, METADATA_FILENAME))
needs_artifacts = pytest.mark.skipif(not ARTIFACTS_PRESENT, reason="Run python -m src.train_indian_model first")

AMES_CHECKSUMS = {
    "models/best_model.pkl": "7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69",
    "models/preprocessing_pipeline.pkl": "8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f",
    "models/model_metadata.json": "5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2",
}

BASE = {"locality": "Anna Nagar", "property_type": "Apartment", "builtup_area_sqft": 1200,
        "bedrooms": 2, "bathrooms": 2, "parking": 1, "resale": 0, "amenities": ["Lift", "Gymnasium"]}
CITY_LOCALITIES = {"Chennai": "Anna Nagar", "Bengaluru": "Whitefield", "Mumbai": "Andheri West",
                   "Delhi": "Dwarka", "Hyderabad": "Gachibowli"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_feature_engineer_is_stateless_and_handles_missing():
    fe = IndianFeatureEngineer()
    df = pd.DataFrame([{"city": " chennai ", "locality": "anna  nagar", "builtup_area_sqft": 1000, "bedrooms": 2,
                        "amenities": None}])
    out = fe.fit_transform(df)
    assert out.loc[0, "city_locality"] == "Chennai::Anna Nagar"
    assert out.loc[0, "area_per_bedroom"] == 500
    assert out.loc[0, "amenities_known"] == 0 and math.isnan(out.loc[0, "amenity_count"])
    out2 = fe.transform(df.assign(amenities=""))
    assert out2.loc[0, "amenities_known"] == 1 and out2.loc[0, "amenity_count"] == 0


@needs_artifacts
def test_artifacts_load_and_metadata_complete():
    art = load_indian_artifacts()
    meta = art["metadata"]
    assert meta["target"]["currency"] == "INR" and meta["area_unit"] == "sq.ft"
    assert meta["model_version"] == "1.0.0"
    assert meta["selected_model"]["name"] in {"RandomForestRegressor", "ExtraTreesRegressor",
                                              "GradientBoostingRegressor", "HistGradientBoostingRegressor"}
    for src in meta["dataset_provenance"]["sources"][:2]:
        assert src["license"] == "CC0: Public Domain"
    assert sum(meta["split"]["cluster_overlap"].values()) == 0
    high = {r["city"] for r in meta["supported_regions"]["supported_high_confidence"]}
    assert {"Chennai", "Bengaluru", "Mumbai", "Delhi", "Hyderabad"} <= high
    assert "Kolkata" in {r["city"] for r in meta["supported_regions"]["supported_low_confidence"]}
    assert {"Salem", "Coimbatore"} == {r["city"] for r in meta["supported_regions"]["unsupported"]}
    for key in ("test_overall", "test_by_city", "baselines_test", "unseen_locality_groupkfold"):
        assert key in meta["metrics"]
    assert meta["disclaimer"]


@needs_artifacts
@pytest.mark.parametrize("city", list(CITY_LOCALITIES))
def test_predictions_finite_positive_and_defensible(city):
    res = predict_indian_price({**BASE, "city": city, "locality": CITY_LOCALITIES[city]})
    price = res["predicted_price_inr"]
    assert math.isfinite(price) and 5_00_000 <= price <= 50_00_00_000
    lo, hi = res["interval_80pct_inr"]
    assert lo < price < hi
    assert res["currency"] == "INR" and res["confidence"] == "high"


@needs_artifacts
@pytest.mark.parametrize("city", list(CITY_LOCALITIES))
def test_larger_home_is_priced_higher(city):
    small = predict_indian_price({**BASE, "city": city, "locality": CITY_LOCALITIES[city],
                                  "builtup_area_sqft": 650, "bedrooms": 1, "bathrooms": 1})
    large = predict_indian_price({**BASE, "city": city, "locality": CITY_LOCALITIES[city],
                                  "builtup_area_sqft": 2400, "bedrooms": 4, "bathrooms": 4})
    assert large["predicted_price_inr"] > small["predicted_price_inr"]


@needs_artifacts
def test_unseen_locality_and_missing_optionals_do_not_crash():
    res = predict_indian_price({"city": "Chennai", "locality": "Totally New Layout Xyz",
                                "builtup_area_sqft": 1100, "bedrooms": 2})
    assert res["locality_seen_in_training"] is False
    assert math.isfinite(res["predicted_price_inr"]) and res["predicted_price_inr"] > 0


@needs_artifacts
@pytest.mark.parametrize("city", ["Salem", "Coimbatore", "Ames", ""])
def test_unsupported_regions_are_refused(city):
    with pytest.raises(UnsupportedRegionError):
        predict_indian_price({**BASE, "city": city})


@needs_artifacts
def test_kolkata_flagged_low_confidence():
    res = predict_indian_price({**BASE, "city": "Kolkata", "locality": "Salt Lake City"})
    assert res["confidence"] == "low"


@needs_artifacts
@pytest.mark.parametrize("bad", [{"builtup_area_sqft": -5}, {"builtup_area_sqft": "abc"},
                                 {"bedrooms": 0}, {"bedrooms": 99}, {"locality": ""}])
def test_invalid_inputs_rejected(bad):
    with pytest.raises(ValueError):
        predict_indian_price({**BASE, "city": "Chennai", **bad})


@needs_artifacts
def test_artifact_files_are_versioned_under_models_indian_only():
    meta = json.loads((DEFAULT_ARTIFACT_DIR / METADATA_FILENAME).read_text(encoding="utf-8"))
    assert meta["status"].startswith("trained_not_integrated")
    # Regional production bundles must NOT have been created by this step.
    assert not (ROOT / "models/regional/in_tn_chennai_bundle.pkl").exists()
    assert not (ROOT / "models/regional/in_other_bundle.pkl").exists()


def test_ames_artifacts_unchanged():
    for rel, digest in AMES_CHECKSUMS.items():
        assert _sha(ROOT / rel) == digest, rel
