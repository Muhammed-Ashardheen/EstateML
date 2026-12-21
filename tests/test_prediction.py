"""Tests for model artifacts, validation rules, and ML prediction pipeline."""

from __future__ import annotations

import json

import pytest

from config import Config
from src.predict import (
    InputValidationError,
    load_artifacts,
    predict_house_price,
    validate_property_input,
)


def _sample_valid_payload() -> dict:
    return {
        "living_area": 1850,
        "overall_quality": 7,
        "overall_condition": 5,
        "bedrooms": 3,
        "full_bathrooms": 2,
        "half_bathrooms": 1,
        "garage_capacity": 2,
        "basement_area": 900,
        "floors": 2,
        "year_built": 2005,
        "year_remodeled": 2006,
        "neighborhood": "CollgCr",
        "house_type": "1Fam",
        "exterior_quality": "Gd",
        "garage_type": "Attchd",
    }


def test_saved_model_artifacts_load_and_meet_accuracy_threshold():
    preprocessor, model, metadata = load_artifacts()
    assert preprocessor is not None
    assert model is not None
    assert metadata["best_validation_metrics"]["r2"] >= 0.85
    assert metadata["best_validation_metrics"]["rmse"] < 35000
    assert len(metadata["model_comparison"]) == 5


def test_prediction_outputs_reasonable_dollar_estimate():
    res = predict_house_price(_sample_valid_payload())
    assert res["predicted_price"] > 50000
    assert res["predicted_price"] < 1000000
    assert res["formatted_price"].startswith("$")
    assert res["dataset_region"] == "Ames, Iowa, USA"
    assert "Ames, Iowa" in res["disclaimer"]


def test_higher_quality_and_area_produces_higher_price():
    modest = _sample_valid_payload()
    modest.update({"living_area": 1000, "overall_quality": 4, "neighborhood": "Edwards", "garage_capacity": 1})

    luxury = _sample_valid_payload()
    luxury.update({"living_area": 3000, "overall_quality": 9, "neighborhood": "NoRidge", "garage_capacity": 3})

    res_modest = predict_house_price(modest)
    res_luxury = predict_house_price(luxury)
    assert res_luxury["predicted_price"] > res_modest["predicted_price"]


def test_optional_fields_use_defaults():
    minimal = {
        "living_area": 1500,
        "overall_quality": 6,
        "bedrooms": 3,
        "full_bathrooms": 2,
        "year_built": 1995,
        "neighborhood": "NAmes",
    }
    validated = validate_property_input(minimal)
    assert validated["year_remodeled"] == 1995
    assert validated["half_bathrooms"] == 0
    res = predict_house_price(minimal)
    assert res["predicted_price"] > 0


@pytest.mark.parametrize(
    "bad_patch,bad_key",
    [
        ({"living_area": -500}, "living_area"),
        ({"overall_quality": 15}, "overall_quality"),
        ({"bedrooms": -1}, "bedrooms"),
        ({"year_built": 1700}, "year_built"),
        ({"year_built": 2005, "year_remodeled": 1990}, "year_remodeled"),
        ({"neighborhood": "Chennai"}, "neighborhood"),
        ({"exterior_quality": "Invalid"}, "exterior_quality"),
    ],
)
def test_invalid_inputs_raise_validation_error(bad_patch, bad_key):
    payload = _sample_valid_payload()
    payload.update(bad_patch)
    with pytest.raises(InputValidationError) as exc_info:
        validate_property_input(payload)
    assert bad_key in exc_info.value.errors
