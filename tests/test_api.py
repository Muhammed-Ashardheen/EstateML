"""Integration tests for Flask pages, REST API endpoints, and SQLite prediction history."""

from __future__ import annotations

import pytest
from pathlib import Path

from app import create_app
from config import TestingConfig
from database.connection import get_db_adapter
from database.database import save_prediction_record


@pytest.fixture()
def client(tmp_path):
    test_db = tmp_path / "test_predictions.db"
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": test_db})
    with app.test_client() as test_client:
        yield test_client


def _sample_payload() -> dict:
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


def test_html_pages_render_successfully(client):
    for route in ["/", "/predict", "/dashboard", "/history", "/about"]:
        resp = client.get(route)
        assert resp.status_code == 200
        assert b'id="themeToggle"' in resp.data


def test_health_and_model_info_endpoints(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.get_json()
    assert body["status"] == "healthy"
    assert body["model_loaded"] is True
    assert body["database_ready"] is True
    assert body["dataset_region"] == "Ames, Iowa, USA"

    info = client.get("/api/model-info")
    assert info.status_code == 200
    info_data = info.get_json()["data"]
    assert info_data["best_model_name"]
    assert len(info_data["model_comparison"]) == 5


def test_analytics_endpoint(client):
    resp = client.get("/api/analytics")
    assert resp.status_code == 200
    data = resp.get_json()["data"]
    assert data["dataset_stats"]["total_records"] == 1460
    assert data["price_stats"]["mean"] > 0
    assert len(data["feature_importance"]) > 0


def test_predict_history_lifecycle_and_delete(client):
    # Initially empty
    empty_hist = client.get("/api/history")
    assert empty_hist.status_code == 200
    assert empty_hist.get_json()["count"] == 0

    # Create prediction
    pred_resp = client.post("/api/predict", json=_sample_payload())
    assert pred_resp.status_code == 201
    pred_data = pred_resp.get_json()["data"]
    record_id = pred_data["history_id"]
    assert pred_data["predicted_price"] > 0

    # Verify persisted in history
    hist = client.get("/api/history")
    assert hist.status_code == 200
    hist_json = hist.get_json()
    assert hist_json["count"] == 1
    assert hist_json["data"][0]["id"] == record_id

    # Delete history record
    del_resp = client.delete(f"/api/history/{record_id}")
    assert del_resp.status_code == 200

    # Deleting again returns 404
    del_again = client.delete(f"/api/history/{record_id}")
    assert del_again.status_code == 404


def test_predict_rejects_invalid_payload_with_400(client):
    bad = _sample_payload()
    bad["living_area"] = -100
    bad["overall_quality"] = 99
    resp = client.post("/api/predict", json=bad)
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["status"] == "error"
    assert "living_area" in body["errors"]
    assert "overall_quality" in body["errors"]


def test_predict_rejects_non_json(client):
    resp = client.post("/api/predict", data="not-json", content_type="text/plain")
    assert resp.status_code == 400


def test_indian_prediction_workflow(client):
    payload = {
        "region_id": "in_tn_chennai",
        "city": "Chennai",
        "locality": "Anna Nagar",
        "property_type": "Apartment",
        "builtup_area_sqft": 1200,
        "bedrooms": 2,
        "bathrooms": 2,
        "balconies": 1,
        "parking": 1,
        "resale": 0,
        "amenities": ["Lift", "Gymnasium"],
    }
    resp = client.post("/api/predict", json=payload)
    assert resp.status_code == 201
    data = resp.get_json()["data"]
    assert data["currency_code"] == "INR"
    assert data["formatted_price"].startswith("₹")
    assert data["model_version"] == "1.0.0"
    assert data["estimated_range"]["formatted_lower"].startswith("₹")
    assert data["estimated_range"]["formatted_upper"].startswith("₹")
    assert "disclaimer" in data
    assert data["history_id"] > 0


def test_indian_other_cities_warnings_and_unsupported_regions(client):
    kolkata = client.post(
        "/api/predict",
        json={
            "region_id": "in_other",
            "city": "Kolkata",
            "locality": "Salt Lake City",
            "property_type": "Apartment",
            "builtup_area_sqft": 1100,
            "bedrooms": 2,
        },
    )
    assert kolkata.status_code == 201
    kolkata_data = kolkata.get_json()["data"]
    assert kolkata_data["confidence"] == "low"
    assert any("Low-confidence" in warning for warning in kolkata_data["monitoring_warnings"])

    unseen = client.post(
        "/api/predict",
        json={
            "region_id": "in_other",
            "city": "Bengaluru",
            "locality": "Totally New Layout Xyz",
            "property_type": "Apartment",
            "builtup_area_sqft": 1100,
            "bedrooms": 2,
        },
    )
    assert unseen.status_code == 201
    unseen_data = unseen.get_json()["data"]
    assert unseen_data["locality_seen_in_training"] is False
    assert any("not seen" in warning for warning in unseen_data["monitoring_warnings"])

    for region_id in ("in_tn_salem", "in_tn_coimbatore"):
        blocked = client.post(
            "/api/predict",
            json={"region_id": region_id, "city": region_id.rsplit("_", 1)[-1].title()},
        )
        assert blocked.status_code == 422
        assert blocked.get_json()["code"] == "REGIONAL_MODEL_UNAVAILABLE"


def test_two_guest_sessions_do_not_read_legacy_null_token_history(client):
    db_path = client.application.config["DATABASE_PATH"]
    legacy_id = save_prediction_record(
        inputs={"living_area": 1000, "bedrooms": 2, "locality": "LegacySecret"},
        predicted_price=100000.0,
        formatted_price="$100,000",
        model_used="Legacy Ames",
        db_path=db_path,
        guest_token=None,
        region_id="ames_iowa",
        currency_code="USD",
    )

    guest_a = client.application.test_client()
    guest_b = client.application.test_client()

    pred_a = guest_a.post(
        "/api/predict",
        json={
            "region_id": "ames_iowa",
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
        },
    )
    assert pred_a.status_code == 201
    owned_id = pred_a.get_json()["data"]["history_id"]

    for guest in (guest_a, guest_b):
        history = guest.get("/api/history")
        assert history.status_code == 200
        ids = [row["id"] for row in history.get_json()["data"]]
        assert legacy_id not in ids

    cross_delete = guest_b.delete(f"/api/history/{owned_id}")
    assert cross_delete.status_code == 403

    legacy_delete = guest_a.delete(f"/api/history/{legacy_id}")
    assert legacy_delete.status_code in (403, 404)


def test_json_logout_requires_csrf_for_authenticated_session(client):
    registered = client.post(
        "/api/auth/register",
        json={"full_name": "Logout Owner", "email": "logout_owner@example.com", "password": "Password123"},
    )
    assert registered.status_code == 201
    token = registered.get_json()["csrf_token"]

    missing = client.post("/api/auth/logout")
    assert missing.status_code == 403

    invalid_origin = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": token, "Origin": "https://evil.example"},
    )
    assert invalid_origin.status_code == 403

    valid = client.post("/api/auth/logout", headers={"X-CSRF-Token": token})
    assert valid.status_code == 200


def test_mixed_currency_analytics_are_separated(client):
    ames = client.post(
        "/api/predict",
        json={
            "region_id": "ames_iowa",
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
        },
    )
    indian = client.post(
        "/api/predict",
        json={
            "region_id": "in_tn_chennai",
            "city": "Chennai",
            "locality": "Anna Nagar",
            "property_type": "Apartment",
            "builtup_area_sqft": 1200,
            "bedrooms": 2,
            "bathrooms": 2,
        },
    )
    assert ames.status_code == 201
    assert indian.status_code == 201

    analytics = client.get("/api/analytics")
    assert analytics.status_code == 200
    summary = analytics.get_json()["data"]["history_analytics"]
    assert summary["mixed_currency"] is True
    assert "USD" in summary["by_currency"]
    assert "INR" in summary["by_currency"]
    assert summary["avg_predicted_price"] == 0.0
    assert summary["min_predicted_price"] == 0.0
    assert summary["max_predicted_price"] == 0.0


def test_location_js_uses_safe_dom_for_external_location_text():
    root = Path(__file__).resolve().parent.parent
    location_js = (root / "app/static/js/location.js").read_text(encoding="utf-8")
    prediction_js = (root / "app/static/js/prediction.js").read_text(encoding="utf-8")
    assert 'autocompleteMenu.innerHTML' not in location_js
    assert 'replaceChildren' in location_js
    assert 'textContent' in location_js
    assert 'locLine.innerHTML' not in prediction_js


def test_prediction_and_location_rendering_has_no_innerhtml_for_external_data():
    root = Path(__file__).resolve().parent.parent
    location_js = (root / "app/static/js/location.js").read_text(encoding="utf-8")
    prediction_js = (root / "app/static/js/prediction.js").read_text(encoding="utf-8")

    assert ".innerHTML" not in location_js
    assert ".innerHTML" not in prediction_js
    assert "bindPopup(() =>" in location_js
    assert "textContent" in location_js
    assert "textContent" in prediction_js
    assert "replaceChildren()" in location_js
    assert "replaceChildren()" in prediction_js


def test_mixed_currency_dashboard_uses_separate_panels_and_axes():
    root = Path(__file__).resolve().parent.parent
    template = (root / "app/templates/dashboard.html").read_text(encoding="utf-8")
    dashboard_js = (root / "app/static/js/dashboard.js").read_text(encoding="utf-8")
    assert 'id="historyTrendUsdChart"' in template
    assert 'id="historyTrendInrChart"' in template
    assert "Predicted Price (USD)" in dashboard_js
    assert "Predicted Price (INR)" in dashboard_js
