"""Comprehensive test suite for upgraded EstateML platform capabilities."""

from __future__ import annotations

import sqlite3
import pandas as pd
import pytest

from app import create_app
from app.security import rate_limiter
from config import TestingConfig
from database.database import backup_database, export_sqlite_to_json, init_db
from src.predict import clear_artifact_cache
from src.regional_pipeline import train_regional_model


@pytest.fixture()
def app_ctx(tmp_path):
    test_db = tmp_path / "upgrade_test.db"
    rate_limiter.reset()
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": test_db})
    return app, test_db


@pytest.fixture()
def client(app_ctx):
    app, _ = app_ctx
    with app.test_client() as c:
        yield c


def _ames_payload(**overrides) -> dict:
    base = {
        "region_id": "ames_iowa",
        "living_area": 1950,
        "overall_quality": 8,
        "overall_condition": 5,
        "bedrooms": 3,
        "full_bathrooms": 2,
        "half_bathrooms": 1,
        "garage_capacity": 2,
        "basement_area": 950,
        "floors": 2,
        "year_built": 2006,
        "year_remodeled": 2007,
        "neighborhood": "CollgCr",
        "house_type": "1Fam",
        "exterior_quality": "Gd",
        "garage_type": "Attchd",
    }
    base.update(overrides)
    return base


# =========================================================
# 1. Legacy SQLite Migration & Backup Preservation Tests
# =========================================================

def test_legacy_sqlite_migration_preserves_existing_history(tmp_path):
    legacy_db = tmp_path / "legacy_v1.db"
    with sqlite3.connect(str(legacy_db)) as conn:
        conn.execute(
            """
            CREATE TABLE prediction_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                living_area REAL NOT NULL,
                overall_quality INTEGER NOT NULL,
                overall_condition INTEGER NOT NULL,
                bedrooms INTEGER NOT NULL,
                full_bathrooms INTEGER NOT NULL,
                half_bathrooms INTEGER NOT NULL,
                garage_capacity INTEGER NOT NULL,
                basement_area REAL NOT NULL,
                floors INTEGER NOT NULL,
                year_built INTEGER NOT NULL,
                year_remodeled INTEGER NOT NULL,
                neighborhood TEXT NOT NULL,
                house_type TEXT NOT NULL,
                exterior_quality TEXT NOT NULL,
                garage_type TEXT NOT NULL,
                predicted_price REAL NOT NULL,
                formatted_price TEXT NOT NULL,
                model_used TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT '2026-01-01T00:00:00Z'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO prediction_history (
                living_area, overall_quality, overall_condition, bedrooms,
                full_bathrooms, half_bathrooms, garage_capacity, basement_area,
                floors, year_built, year_remodeled, neighborhood, house_type,
                exterior_quality, garage_type, predicted_price, formatted_price, model_used
            ) VALUES (1800, 7, 5, 3, 2, 1, 2, 850, 2, 2004, 2004, 'CollgCr', '1Fam', 'Gd', 'Attchd', 215000.0, '$215,000', 'Gradient Boosting Regressor')
            """
        )
        conn.commit()

    applied = init_db(db_path=legacy_db)
    assert "001_core_relational_tables" in applied
    assert "002_upgrade_prediction_history_and_indexes" in applied

    exported = export_sqlite_to_json(db_path=legacy_db)
    assert len(exported["prediction_history"]) == 1
    assert exported["prediction_history"][0]["predicted_price"] == 215000.0
    assert exported["prediction_history"][0]["region_id"] == "ames_iowa"

    backup_file = backup_database(db_path=legacy_db, backup_dir=tmp_path / "backups")
    assert backup_file.exists() and backup_file.stat().st_size > 0


# =========================================================
# 2. Authentication, Password Security & User Isolation
# =========================================================

def test_auth_register_login_profile_and_cross_user_isolation(app_ctx):
    app, _ = app_ctx
    client_a = app.test_client()
    client_b = app.test_client()

    # Protected route redirects anonymous HTML user
    prof_anon = client_a.get("/profile")
    assert prof_anon.status_code == 302
    assert "/login" in prof_anon.headers["Location"]

    # Weak password rejected
    weak = client_a.post(
        "/api/auth/register",
        json={"full_name": "Alice", "email": "alice@example.com", "password": "short"},
    )
    assert weak.status_code == 400
    assert "password" in weak.get_json()["errors"]

    # Register User A
    reg_a = client_a.post(
        "/api/auth/register",
        json={"full_name": "Alice Doe", "email": "alice@example.com", "password": "Password123"},
    )
    assert reg_a.status_code == 201
    user_a = reg_a.get_json()["data"]
    csrf_a = reg_a.get_json()["csrf_token"]
    assert "password_hash" not in user_a

    # Duplicate email rejected
    dup = client_b.post(
        "/api/auth/register",
        json={"full_name": "Alice Clone", "email": "alice@example.com", "password": "Password123"},
    )
    assert dup.status_code == 400

    # Protected profile accessible for User A
    assert client_a.get("/profile").status_code == 200

    # User A creates a private prediction (sending session-bound X-CSRF-Token)
    pred_a = client_a.post(
        "/api/predict",
        json=_ames_payload(),
        headers={"X-CSRF-Token": csrf_a},
    )
    assert pred_a.status_code == 201
    rec_a_id = pred_a.get_json()["data"]["history_id"]

    # Register User B in separate client session
    reg_b = client_b.post(
        "/api/auth/register",
        json={"full_name": "Bob Rao", "email": "bob@example.com", "password": "Password123"},
    )
    assert reg_b.status_code == 201
    csrf_b = reg_b.get_json()["csrf_token"]

    # User B cannot see User A's history
    hist_b = client_b.get("/api/history").get_json()
    assert hist_b["count"] == 0

    # User B gets 403 Forbidden trying to delete User A's prediction (even with User B's valid CSRF)
    forbidden_del = client_b.delete(
        f"/api/history/{rec_a_id}",
        headers={"X-CSRF-Token": csrf_b},
    )
    assert forbidden_del.status_code == 403

    # User A can still see and delete their own prediction
    hist_a = client_a.get("/api/history").get_json()
    assert hist_a["count"] == 1
    assert client_a.delete(
        f"/api/history/{rec_a_id}",
        headers={"X-CSRF-Token": csrf_a},
    ).status_code == 200

    # Logout & verify invalid login returns 401
    assert client_a.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert client_a.get("/api/auth/me").get_json()["authenticated"] is False
    bad_login = client_a.post("/api/auth/login", json={"email": "alice@example.com", "password": "WrongPassword9"})
    assert bad_login.status_code == 401


# =========================================================
# 3. Location Intelligence: Search, Geocode & Validation
# =========================================================

def test_location_search_and_forward_reverse_geocoding(client):
    # Short query rejected
    assert client.get("/api/locations/search?q=a").status_code == 400

    # Ames neighborhood search
    s_ames = client.get("/api/locations/search?q=College+Creek")
    assert s_ames.status_code == 200
    ames_results = s_ames.get_json()["data"]["results"]
    assert len(ames_results) >= 1
    assert ames_results[0]["ames_neighborhood_code"] == "CollgCr"
    assert ames_results[0]["region_model_available"] is True

    # Tamil Nadu city search (Salem, Chennai, Coimbatore)
    for city, expected_rid in [("Salem", "in_tn_salem"), ("Chennai", "in_tn_chennai"), ("Coimbatore", "in_tn_coimbatore")]:
        resp = client.get(f"/api/locations/search?q={city}")
        assert resp.status_code == 200
        items = resp.get_json()["data"]["results"]
        expected_available = expected_rid == "in_tn_chennai"
        assert any(
            it["region_id"] == expected_rid and it["region_model_available"] is expected_available
            for it in items
        )

    # Reverse geocode inside Ames
    rev = client.post("/api/locations/geocode", json={"latitude": 42.0525, "longitude": -93.6531})
    assert rev.status_code == 200
    rev_data = rev.get_json()["data"]
    assert rev_data["region_id"] == "ames_iowa"
    assert rev_data["ames_neighborhood_code"] == "NoRidge"
    assert "does not retrieve or invent verified house prices" in rev_data["pricing_note"]

    # Invalid coordinates rejected
    bad_geo = client.post("/api/locations/geocode", json={"latitude": 145.0, "longitude": 999.0})
    assert bad_geo.status_code == 400


def test_ames_model_rejects_indian_property_coordinates(client):
    payload = _ames_payload(
        location={
            "formatted_address": "Adyar, Chennai, Tamil Nadu",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "country": "India",
            "latitude": 13.0012,
            "longitude": 80.2565,
        }
    )
    resp = client.post("/api/predict", json=payload)
    assert resp.status_code == 400
    assert "location" in resp.get_json()["errors"]


# =========================================================
# 4. Regional Model Guardrails & Regional Training Pipeline
# =========================================================

@pytest.mark.parametrize("indian_region", ["in_tn_salem", "in_tn_coimbatore"])
def test_unsupported_indian_regions_are_disabled_with_422(client, indian_region):
    city = "Salem" if indian_region == "in_tn_salem" else "Coimbatore"
    resp = client.post(
        "/api/predict",
        json={
            "region_id": indian_region,
            "city": city,
            "locality": "Central",
            "builtup_area_sqft": 1200,
            "bedrooms": 2,
        },
    )
    assert resp.status_code == 422
    body = resp.get_json()
    assert body["code"] == "REGIONAL_MODEL_UNAVAILABLE"
    assert body["region_id"] == indian_region


@pytest.mark.parametrize(
    ("indian_region", "city", "locality"),
    [
        ("in_tn_chennai", "Chennai", "Anna Nagar"),
        ("in_other", "Bengaluru", "Whitefield"),
        ("in_other", "Mumbai", "Andheri West"),
        ("in_other", "Delhi", "Dwarka"),
        ("in_other", "Hyderabad", "Gachibowli"),
        ("in_other", "Kolkata", "Salt Lake City"),
    ],
)
def test_supported_indian_regions_use_hgb_v1_0_0(client, indian_region, city, locality):
    resp = client.post(
        "/api/predict",
        json={
            "region_id": indian_region,
            "city": city,
            "locality": locality,
            "property_type": "Apartment",
            "builtup_area_sqft": 1200,
            "bedrooms": 2,
            "bathrooms": 2,
        },
    )
    assert resp.status_code == 201
    data = resp.get_json()["data"]
    assert data["currency_code"] == "INR"
    assert data["model_version"] == "1.0.0"


def test_regional_pipeline_trains_but_salem_remains_unsupported(tmp_path):
    # Verify isolated training remains separate; Step 3.4 policy still refuses Salem.
    rows = []
    localities = ["Fairlands", "Alagapuram", "Hasthampatti", "Suramangalam"]
    for i in range(48):
        area = 850 + (i * 35)
        beds = 2 if area < 1400 else 3
        loc = localities[i % len(localities)]
        loc_bonus = 600000 if loc == "Fairlands" else 200000
        price = area * 4800 + beds * 350000 + loc_bonus
        rows.append(
            {
                "city": "Salem",
                "district": "Salem",
                "locality": loc,
                "postal_code": "636016",
                "latitude": 11.67 + (i % 5) * 0.002,
                "longitude": 78.14 + (i % 5) * 0.002,
                "property_type": "Apartment" if i % 2 == 0 else "Independent House",
                "land_area_sqft": area * 1.2,
                "builtup_area_sqft": area,
                "bedrooms": beds,
                "bathrooms": beds,
                "floors": 2,
                "property_age": i % 12,
                "construction_quality": 7,
                "parking": 1,
                "amenities": "Parking,Lift,Security",
                "transaction_date": "2025-06-15",
                "sale_price": price,
            }
        )
    csv_file = tmp_path / "salem_fixture.csv"
    pd.DataFrame(rows).to_csv(csv_file, index=False)

    isolated_models = tmp_path / "models"
    isolated_db = tmp_path / "reg_test.db"
    clear_artifact_cache()
    meta = train_regional_model(
        region_id="in_tn_salem",
        csv_path=csv_file,
        version_tag="v1.0.0-test",
        min_rows=30,
        models_dir=isolated_models,
        db_path=isolated_db,
    )
    assert meta["best_validation_metrics"]["r2"] > 0.85

    app = create_app(
        TestingConfig,
        overrides={"DATABASE_PATH": isolated_db, "MODELS_DIR": isolated_models},
    )
    with app.test_client() as reg_client:
        pred = reg_client.post(
            "/api/predict",
            json={
                "region_id": "in_tn_salem",
                "city": "Salem",
                "locality": "Fairlands",
                "property_type": "Apartment",
                "builtup_area_sqft": 1450,
                "bedrooms": 3,
                "bathrooms": 3,
                "floors": 2,
                "parking": 1,
                "year_built": 2022,
                "location": {"city": "Salem", "state": "Tamil Nadu", "country": "India", "latitude": 11.6784, "longitude": 78.1407},
            },
        )
        assert pred.status_code == 422
        pdata = pred.get_json()
        assert pdata["code"] == "REGIONAL_MODEL_UNAVAILABLE"
    clear_artifact_cache()


# =========================================================
# 5. Properties API, Local XAI, Monitoring, Feedback & Rate Limit
# =========================================================

def test_properties_api_and_feedback_and_xai_monitoring(client):
    # Create property record with Ames coordinates
    prop_resp = client.post(
        "/api/properties",
        json={
            "title": "College Creek Modern Colonial",
            "region_id": "ames_iowa",
            "property_type": "1Fam",
            "living_area": 2100,
            "land_area": 9500,
            "bedrooms": 4,
            "bathrooms": 2.5,
            "floors": 2,
            "year_built": 2007,
            "overall_quality": 8,
            "listed_price": 255000,
            "location": {
                "formatted_address": "College Creek, Ames, IA 50014",
                "city": "Ames",
                "state": "Iowa",
                "country": "USA",
                "latitude": 42.0218,
                "longitude": -93.6855,
            },
        },
    )
    assert prop_resp.status_code == 201
    list_resp = client.get("/api/properties?region_id=ames_iowa")
    assert list_resp.status_code == 200
    assert list_resp.get_json()["count"] == 1

    # Prediction with tail inputs triggers monitoring warnings + local XAI factors
    pred = client.post("/api/predict", json=_ames_payload(living_area=4200, year_built=2022, year_remodeled=2022))
    assert pred.status_code == 201
    data = pred.get_json()["data"]
    assert len(data["important_factors"]) >= 4
    assert len(data["monitoring_warnings"]) >= 1
    assert data["estimated_range"]["confidence_level"] == "moderate_extrapolation"

    # Submit feedback
    fb = client.post("/api/feedback", json={"rating": 5, "history_id": data["history_id"], "comment": "Clear explanation"})
    assert fb.status_code == 201
    assert client.post("/api/feedback", json={"rating": 9}).status_code == 400


def test_api_rate_limiting_returns_429(tmp_path):
    rate_limiter.reset()
    app = create_app(
        TestingConfig,
        overrides={
            "DATABASE_PATH": tmp_path / "rl.db",
            "RATE_LIMIT_ENABLED": True,
            "RATE_LIMIT_PER_MINUTE": 5,
        },
    )
    with app.test_client() as rl_client:
        codes = [rl_client.get("/api/health").status_code for _ in range(7)]
        assert 200 in codes
        assert 429 in codes
    rate_limiter.reset()
