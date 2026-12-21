"""Step 2.5 Full-Stack End-to-End & Regression Test Suite across SQLite and live PostgreSQL 18.6 (estateml_test)."""

from __future__ import annotations

import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from app import create_app
from app.security import rate_limiter
from app.services.prediction_service import create_prediction
from config import TestingConfig
from database.connection import DBAdapter, get_db_adapter
from database.database import create_property_record, init_db, save_prediction_record


def _extract_csrf_from_html(html_bytes: bytes) -> str:
    text = html_bytes.decode("utf-8")
    match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', text)
    assert match, "CSRF meta tag missing from rendered HTML page"
    return match.group(1)


def _valid_ames_prediction_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "region_id": "ames_iowa",
        "living_area": 2150,
        "overall_quality": 8,
        "overall_condition": 5,
        "bedrooms": 4,
        "full_bathrooms": 2,
        "half_bathrooms": 1,
        "garage_capacity": 2,
        "basement_area": 1050,
        "floors": 2,
        "year_built": 2007,
        "year_remodeled": 2008,
        "neighborhood": "NoRidge",
        "house_type": "1Fam",
        "exterior_quality": "Gd",
        "garage_type": "Attchd",
        "location": {
            "formatted_address": "Northridge (NoRidge), Ames, IA 50010, USA",
            "city": "Ames",
            "state": "Iowa",
            "country": "USA",
            "postal_code": "50010",
            "latitude": 42.0525,
            "longitude": -93.6531,
            "source": "autocomplete",
        },
    }
    payload.update(overrides)
    return payload


def _cleanup_postgres_test_db(test_url: str) -> None:
    """Clean domain tables in estateml_test only (guarded so it can never run against estateml)."""
    db_name = urlsplit(test_url).path.lstrip("/")
    assert db_name == "estateml_test", f"Refusing test cleanup on non-test database: {db_name}"
    with get_db_adapter(database_url=test_url) as db:
        for tbl in ("feedback", "prediction_history", "predictions", "properties", "locations", "users"):
            db.execute(f"DELETE FROM {tbl}")
        db.commit()


@pytest.fixture(params=["sqlite", "postgresql_live"])
def dual_backend_app(request: pytest.FixtureRequest, tmp_path: Path):
    """Parametrized Flask app running identical regression tests on SQLite and live estateml_test."""
    rate_limiter.reset()
    mode = request.param
    if mode == "sqlite":
        sq_path = tmp_path / "e2e_regression.db"
        app = create_app(TestingConfig, overrides={"DATABASE_PATH": sq_path})
        yield app, mode, {"db_path": sq_path, "database_url": None}
    else:
        live_test_url = os.environ.get("TEST_POSTGRES_URL", "").strip()
        if not live_test_url:
            pytest.skip("TEST_POSTGRES_URL not configured")
        assert urlsplit(live_test_url).path.lstrip("/") == "estateml_test"
        init_db(database_url=live_test_url)
        _cleanup_postgres_test_db(live_test_url)
        app = create_app(TestingConfig, overrides={"DATABASE_URL": live_test_url})
        try:
            yield app, mode, {"db_path": None, "database_url": live_test_url}
        finally:
            _cleanup_postgres_test_db(live_test_url)
    rate_limiter.reset()


# =========================================================
# 1. Regression Tests (Executed on BOTH SQLite & estateml_test)
# =========================================================


def test_regression_guest_isolation_logout_csrf_and_mixed_currency(dual_backend_app):
    app, _, db_kwargs = dual_backend_app
    guest_a = app.test_client()
    guest_b = app.test_client()

    legacy_id = save_prediction_record(
        inputs={"living_area": 1000, "bedrooms": 2, "locality": "LegacySecret"},
        predicted_price=100000.0,
        formatted_price="$100,000",
        model_used="Legacy Ames",
        db_path=db_kwargs["db_path"],
        database_url=db_kwargs["database_url"],
        guest_token=None,
        region_id="ames_iowa",
        currency_code="USD",
    )

    ames = guest_a.post("/api/predict", json=_valid_ames_prediction_payload())
    assert ames.status_code == 201
    owned_id = ames.get_json()["data"]["history_id"]

    for guest in (guest_a, guest_b):
        history = guest.get("/api/history")
        ids = [row["id"] for row in history.get_json()["data"]]
        assert legacy_id not in ids

    assert guest_b.delete(f"/api/history/{owned_id}").status_code == 403
    assert guest_a.delete(f"/api/history/{legacy_id}").status_code in (403, 404)

    indian = guest_a.post(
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
    assert indian.status_code == 201

    analytics = guest_a.get("/api/analytics")
    assert analytics.status_code == 200
    summary = analytics.get_json()["data"]["history_analytics"]
    assert "USD" in summary["by_currency"]
    assert "INR" in summary["by_currency"]
    assert summary["mixed_currency"] is True
    assert summary["avg_predicted_price"] == 0.0

    registered = guest_a.post(
        "/api/auth/register",
        json={"full_name": "Phase 5 Owner", "email": "phase5_owner@example.com", "password": "Password123"},
    )
    assert registered.status_code == 201
    token = registered.get_json()["csrf_token"]
    assert guest_a.post("/api/auth/logout").status_code == 403
    assert guest_a.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": token, "Origin": "https://evil.example"},
    ).status_code == 403
    assert guest_a.post("/api/auth/logout", headers={"X-CSRF-Token": token}).status_code == 200


def test_indian_model_regression_routing_persistence_and_registry(dual_backend_app):
    """Verify Indian routing, INR results, warnings, unsupported regions and persistence on both backends."""
    app, _, db_kwargs = dual_backend_app
    client = app.test_client()

    chennai = client.post(
        "/api/predict",
        json={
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
        },
    )
    assert chennai.status_code == 201
    data = chennai.get_json()["data"]
    assert data["currency_code"] == "INR"
    assert data["model_version"] == "1.0.0"
    assert data["estimated_range"]["lower"] < data["predicted_price"] < data["estimated_range"]["upper"]
    assert "listing" in data["disclaimer"].lower()

    with get_db_adapter(**db_kwargs) as db:
        history_row = db.fetchone(
            "SELECT * FROM prediction_history WHERE id = ?",
            (data["history_id"],),
        )
        assert history_row is not None
        assert history_row["region_id"] == "in_tn_chennai"
        assert history_row["currency_code"] == "INR"
        assert history_row["model_version"] == "1.0.0"

        indian_versions = db.fetchall(
            "SELECT * FROM model_versions WHERE region_id IN (?, ?) AND is_active = ?",
            ("in_tn_chennai", "in_other", True),
        )
        assert len(indian_versions) == 2
        assert all(row["version_tag"] == "v1.0.0" for row in indian_versions)
        assert all(row["algorithm"] == "HistGradientBoostingRegressor" for row in indian_versions)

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

    for region_id in ("in_tn_salem", "in_tn_coimbatore"):
        blocked = client.post(
            "/api/predict",
            json={"region_id": region_id, "city": "Salem" if region_id == "in_tn_salem" else "Coimbatore"},
        )
        assert blocked.status_code == 422
        assert blocked.get_json()["code"] == "REGIONAL_MODEL_UNAVAILABLE"


def test_regression_feedback_fk_validation_cascade_and_user_isolation(dual_backend_app):
    """Verify POST /api/feedback handles invalid/missing history_id (400/404), blocks cross-user IDOR (403), links prediction_id, and cascades delete."""
    app, _, db_kwargs = dual_backend_app
    client_a = app.test_client()
    client_b = app.test_client()

    reg_a = client_a.post(
        "/api/auth/register",
        json={"full_name": "Feedback Owner", "email": "fb_owner@example.com", "password": "Password123"},
    )
    assert reg_a.status_code == 201
    csrf_a = reg_a.get_json()["csrf_token"]
    hdr_a = {"X-CSRF-Token": csrf_a}

    reg_b = client_b.post(
        "/api/auth/register",
        json={"full_name": "Other User", "email": "fb_other@example.com", "password": "Password123"},
    )
    assert reg_b.status_code == 201
    csrf_b = reg_b.get_json()["csrf_token"]
    hdr_b = {"X-CSRF-Token": csrf_b}

    # Malformed history_id -> 400 (previously raised unhandled ValueError 500)
    bad_id_resp = client_a.post("/api/feedback", json={"rating": 4, "history_id": "not-an-int"}, headers=hdr_a)
    assert bad_id_resp.status_code == 400

    # Non-existent history_id -> 404 (previously raised ForeignKeyViolation 500)
    missing_fk_resp = client_a.post("/api/feedback", json={"rating": 4, "history_id": 999999}, headers=hdr_a)
    assert missing_fk_resp.status_code == 404

    # User A creates a real valuation
    pred_a = client_a.post("/api/predict", json=_valid_ames_prediction_payload(), headers=hdr_a)
    assert pred_a.status_code == 201
    hist_id = pred_a.get_json()["data"]["history_id"]

    # User B cannot attach feedback to User A's private prediction -> 403 Forbidden
    idor_resp = client_b.post(
        "/api/feedback",
        json={"rating": 1, "history_id": hist_id, "comment": "Unauthorized cross-user feedback"},
        headers=hdr_b,
    )
    assert idor_resp.status_code == 403

    # User A submits valid feedback with actual_observed_price -> 201 Created
    ok_fb = client_a.post(
        "/api/feedback",
        json={
            "rating": 5,
            "history_id": hist_id,
            "actual_observed_price": 289000.0,
            "comment": "Accurate Northridge valuation",
        },
        headers=hdr_a,
    )
    assert ok_fb.status_code == 201
    fb_id = ok_fb.get_json()["id"]

    # Verify both history_id AND prediction_id foreign keys were linked in feedback table
    with get_db_adapter(**db_kwargs) as db:
        fb_row = db.fetchone("SELECT * FROM feedback WHERE id = ?", (fb_id,))
        assert fb_row is not None
        assert int(fb_row["history_id"]) == hist_id
        assert fb_row["prediction_id"] is not None

    # Deleting the parent history record cascades ON DELETE CASCADE to feedback
    del_resp = client_a.delete(f"/api/history/{hist_id}", headers=hdr_a)
    assert del_resp.status_code == 200
    with get_db_adapter(**db_kwargs) as db:
        assert db.fetchone("SELECT id FROM feedback WHERE id = ?", (fb_id,)) is None


def test_regression_property_crud_update_and_user_isolation(dual_backend_app):
    """Verify property creation, GET-by-ID, PUT/PATCH update, validation errors, and strict user/guest data isolation."""
    app, _, _ = dual_backend_app
    client_a = app.test_client()
    client_b = app.test_client()
    guest_client = app.test_client()

    reg_a = client_a.post(
        "/api/auth/register",
        json={"full_name": "Property Owner", "email": "prop_a@example.com", "password": "Password123"},
    )
    csrf_a = reg_a.get_json()["csrf_token"]
    hdr_a = {"X-CSRF-Token": csrf_a}

    reg_b = client_b.post(
        "/api/auth/register",
        json={"full_name": "Property Peer", "email": "prop_b@example.com", "password": "Password123"},
    )
    csrf_b = reg_b.get_json()["csrf_token"]
    hdr_b = {"X-CSRF-Token": csrf_b}

    # User A creates a private property with location
    create_resp = client_a.post(
        "/api/properties",
        json={
            "title": "Somerset Executive Home",
            "region_id": "ames_iowa",
            "property_type": "1Fam",
            "living_area": 2400,
            "land_area": 10200,
            "bedrooms": 4,
            "bathrooms": 3.0,
            "floors": 2,
            "year_built": 2009,
            "overall_quality": 8,
            "listed_price": 315000,
            "notes": "Initial listing",
            "location": {
                "formatted_address": "Somerset, Ames, IA 50010",
                "city": "Ames",
                "state": "Iowa",
                "country": "USA",
                "latitude": 42.0519,
                "longitude": -93.6438,
            },
        },
        headers=hdr_a,
    )
    assert create_resp.status_code == 201
    prop_id = create_resp.get_json()["data"]["id"]

    # User A sees their property in list and GET-by-ID
    assert client_a.get("/api/properties").get_json()["count"] == 1
    single_a = client_a.get(f"/api/properties/{prop_id}")
    assert single_a.status_code == 200
    assert single_a.get_json()["data"]["title"] == "Somerset Executive Home"

    # Guest and User B CANNOT see User A's private property in list or GET-by-ID, nor update it
    assert guest_client.get("/api/properties").get_json()["count"] == 0
    assert client_b.get("/api/properties").get_json()["count"] == 0
    assert guest_client.get(f"/api/properties/{prop_id}").status_code == 403
    assert client_b.get(f"/api/properties/{prop_id}").status_code == 403
    assert (
        client_b.patch(
            f"/api/properties/{prop_id}",
            json={"title": "Hijacked Title"},
            headers=hdr_b,
        ).status_code
        == 403
    )

    # Missing CSRF on PATCH rejected with 403
    assert client_a.patch(f"/api/properties/{prop_id}", json={"listed_price": 325000}).status_code == 403

    # Invalid update payload rejected with 400 without corrupting stored record
    bad_upd = client_a.patch(
        f"/api/properties/{prop_id}",
        json={"living_area": -50, "overall_quality": 15},
        headers=hdr_a,
    )
    assert bad_upd.status_code == 400
    assert "living_area" in bad_upd.get_json()["errors"]

    # Valid PATCH update by User A succeeds and updates fields + location atomically
    ok_upd = client_a.patch(
        f"/api/properties/{prop_id}",
        json={
            "title": "Somerset Executive Home (Updated)",
            "living_area": 2550,
            "listed_price": 332000,
            "notes": "Finished bonus room added",
        },
        headers=hdr_a,
    )
    assert ok_upd.status_code == 200
    upd_data = ok_upd.get_json()["data"]
    assert upd_data["title"] == "Somerset Executive Home (Updated)"
    assert upd_data["living_area"] == 2550.0
    assert upd_data["listed_price"] == 332000.0
    assert upd_data["notes"] == "Finished bonus room added"

    # Non-existent property returns 404
    assert client_a.get("/api/properties/999999").status_code == 404
    assert client_a.put("/api/properties/999999", json={"title": "Ghost"}, headers=hdr_a).status_code == 404


def test_regression_multi_table_transaction_atomicity_rolls_back_location(
    dual_backend_app, monkeypatch: pytest.MonkeyPatch
):
    """If an error occurs mid-way through create_property_record or save_prediction_record, the preliminary location insert must roll back too."""
    _, _, db_kwargs = dual_backend_app

    with get_db_adapter(**db_kwargs) as db:
        before_locs = int(db.fetchone("SELECT COUNT(*) AS c FROM locations")["c"])
        before_preds = int(db.fetchone("SELECT COUNT(*) AS c FROM predictions")["c"])

    orig_insert = DBAdapter.insert_returning_id

    def _fail_on_predictions_or_properties(self: DBAdapter, sql: str, params=()):
        if "INSERT INTO predictions" in sql or "INSERT INTO properties" in sql:
            raise RuntimeError("Simulated mid-transaction failure after location insert")
        return orig_insert(self, sql, params)

    monkeypatch.setattr(DBAdapter, "insert_returning_id", _fail_on_predictions_or_properties)

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        save_prediction_record(
            inputs={"living_area": 1800, "overall_quality": 7},
            predicted_price=205000.0,
            formatted_price="$205,000",
            model_used="Gradient Boosting Regressor",
            location_data={
                "formatted_address": "Rollback Test Pin, Ames, IA",
                "city": "Ames",
                "state": "Iowa",
                "country": "USA",
                "latitude": 42.0308,
                "longitude": -93.6319,
            },
            **db_kwargs,
        )

    with pytest.raises(RuntimeError, match="Simulated mid-transaction failure"):
        create_property_record(
            {
                "title": "Rollback Property",
                "living_area": 1800,
                "location": {
                    "formatted_address": "Rollback Prop Pin, Ames, IA",
                    "city": "Ames",
                    "state": "Iowa",
                    "country": "USA",
                    "latitude": 42.0310,
                    "longitude": -93.6320,
                },
            },
            **db_kwargs,
        )

    monkeypatch.setattr(DBAdapter, "insert_returning_id", orig_insert)

    with get_db_adapter(**db_kwargs) as db:
        after_locs = int(db.fetchone("SELECT COUNT(*) AS c FROM locations")["c"])
        after_preds = int(db.fetchone("SELECT COUNT(*) AS c FROM predictions")["c"])

    assert after_locs == before_locs, "Orphaned location row survived failed multi-table transaction!"
    assert after_preds == before_preds


# =========================================================
# 2. Live PostgreSQL 18.6 Concurrent & Full-Stack E2E Tests (estateml_test ONLY)
# =========================================================


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="Set TEST_POSTGRES_URL to execute live PostgreSQL 18.6 E2E concurrency test.",
)
def test_live_postgres_concurrent_predictions_thread_safety():
    """Execute 6 concurrent ML predictions persisting simultaneously to live PostgreSQL 18.6 (estateml_test)."""
    live_test_url = os.environ["TEST_POSTGRES_URL"]
    assert urlsplit(live_test_url).path.lstrip("/") == "estateml_test"
    init_db(database_url=live_test_url)
    _cleanup_postgres_test_db(live_test_url)

    app = create_app(TestingConfig, overrides={"DATABASE_URL": live_test_url})

    def _worker(idx: int) -> int:
        with app.app_context():
            res = create_prediction(
                payload=_valid_ames_prediction_payload(
                    living_area=1600 + idx * 120,
                    guest_token=f"concurrent_guest_{idx}",
                ),
                persist=True,
                guest_token=f"concurrent_guest_{idx}",
            )
            return int(res["history_id"])

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = list(pool.map(_worker, range(6)))

        assert len(ids) == 6
        assert len(set(ids)) == 6, f"Primary key collision or duplicate IDs under concurrency: {ids}"

        with get_db_adapter(database_url=live_test_url) as db:
            assert int(db.fetchone("SELECT COUNT(*) AS c FROM prediction_history")["c"]) == 6
            assert int(db.fetchone("SELECT COUNT(*) AS c FROM predictions")["c"]) == 6
            assert int(db.fetchone("SELECT COUNT(*) AS c FROM locations")["c"]) == 6
    finally:
        _cleanup_postgres_test_db(live_test_url)


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="Set TEST_POSTGRES_URL to execute live PostgreSQL 18.6 full-stack E2E workflow.",
)
def test_live_postgres_full_stack_frontend_api_security_and_log_audit():
    """End-to-end verification of HTML forms, API routes, ML inference, dashboard sync, security headers, rate limiting, and secret-free logs on estateml_test."""
    live_test_url = os.environ["TEST_POSTGRES_URL"]
    assert urlsplit(live_test_url).path.lstrip("/") == "estateml_test"
    pg_password = urlsplit(live_test_url).password or ""
    rate_limiter.reset()
    init_db(database_url=live_test_url)
    _cleanup_postgres_test_db(live_test_url)

    app = create_app(
        TestingConfig,
        overrides={"DATABASE_URL": live_test_url},
    )

    captured_records: list[logging.LogRecord] = []

    class _ListLogHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured_records.append(record)

    handler = _ListLogHandler()
    app.logger.addHandler(handler)

    try:
        client = app.test_client()

        # 1. Health & Model Info endpoints against live PostgreSQL 18.6
        health = client.get("/api/health")
        assert health.status_code == 200
        h_json = health.get_json()
        assert h_json["status"] == "healthy"
        assert h_json["database_engine"] == "postgresql"
        assert h_json["database_ready"] is True
        assert h_json["model_loaded"] is True

        m_info = client.get("/api/model-info")
        assert m_info.status_code == 200
        assert len(m_info.get_json()["data"]["model_comparison"]) == 5
        assert len(m_info.get_json()["data"]["registered_versions"]) >= 1

        # 2. All Frontend HTML pages render 200 with CSP headers & CSRF meta token
        for page_path in ("/", "/predict", "/dashboard", "/history", "/about", "/login", "/register"):
            page_resp = client.get(page_path)
            assert page_resp.status_code == 200, f"GET {page_path} failed with {page_resp.status_code}"
            assert "Content-Security-Policy" in page_resp.headers
            assert page_resp.headers.get("X-Content-Type-Options") == "nosniff"
            _extract_csrf_from_html(page_resp.data)

        # 3. HTML Form Registration -> Profile Update -> Logout -> HTML Form Login
        reg_page = client.get("/register")
        reg_csrf = _extract_csrf_from_html(reg_page.data)
        reg_post = client.post(
            "/register",
            data={
                "csrf_token": reg_csrf,
                "full_name": "E2E Live Postgres User",
                "email": "e2e_live@example.com",
                "preferred_region": "ames_iowa",
                "password": "StrongPassword123",
                "confirm_password": "StrongPassword123",
            },
            follow_redirects=True,
        )
        assert reg_post.status_code == 200
        assert b"E2E Live" in reg_post.data

        prof_get = client.get("/profile")
        assert prof_get.status_code == 200
        prof_csrf = _extract_csrf_from_html(prof_get.data)
        prof_upd = client.post(
            "/profile",
            data={"csrf_token": prof_csrf, "preferred_region": "in_tn_chennai"},
            follow_redirects=True,
        )
        assert prof_upd.status_code == 200
        assert client.get("/api/auth/me").get_json()["data"]["preferred_region"] == "in_tn_chennai"

        # Logout via HTML form and log back in via HTML form
        logout_csrf = _extract_csrf_from_html(prof_upd.data)
        client.post("/logout", data={"csrf_token": logout_csrf}, follow_redirects=True)
        assert client.get("/profile").status_code == 302

        login_get = client.get("/login")
        login_csrf = _extract_csrf_from_html(login_get.data)
        login_post = client.post(
            "/login",
            data={
                "csrf_token": login_csrf,
                "email": "e2e_live@example.com",
                "password": "StrongPassword123",
            },
            follow_redirects=True,
        )
        assert login_post.status_code == 200
        active_csrf = _extract_csrf_from_html(login_post.data)
        api_hdr = {"X-CSRF-Token": active_csrf}

        # 4. Location Intelligence endpoints (regions, search, forward & reverse geocode)
        assert client.get("/api/locations/regions").status_code == 200
        loc_search = client.get("/api/locations/search?q=Northridge&region_id=ames_iowa")
        assert loc_search.status_code == 200
        picked_loc = loc_search.get_json()["data"]["results"][0]
        assert picked_loc["ames_neighborhood_code"] == "NoRidge"

        geo_rev = client.post(
            "/api/locations/geocode",
            json={"latitude": picked_loc["latitude"], "longitude": picked_loc["longitude"]},
            headers=api_hdr,
        )
        assert geo_rev.status_code == 200

        # 5. Real ML Valuation -> Persisted in PostgreSQL -> Visible in /history HTML & /api/analytics
        pred_resp = client.post(
            "/api/predict",
            json=_valid_ames_prediction_payload(location=picked_loc),
            headers=api_hdr,
        )
        assert pred_resp.status_code == 201
        pred_body = pred_resp.get_json()["data"]
        formatted_price = pred_body["formatted_price"]
        hist_id = pred_body["history_id"]

        history_html = client.get("/history").get_data(as_text=True)
        assert formatted_price in history_html
        assert "Northridge" in history_html

        dashboard_html = client.get("/dashboard").get_data(as_text=True)
        assert "Gradient Boosting Regressor" in dashboard_html

        analytics_json = client.get("/api/analytics").get_json()["data"]
        assert analytics_json["history_analytics"]["total_predictions"] == 1
        assert abs(analytics_json["history_analytics"]["avg_predicted_price"] - pred_body["predicted_price"]) < 0.05

        # 6. Structured API Error Handling (400, 404, 405, 422)
        assert client.post("/api/predict", data="{bad", content_type="application/json", headers=api_hdr).status_code == 400
        indian_resp = client.post(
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
            headers=api_hdr,
        )
        assert indian_resp.status_code == 201
        assert indian_resp.get_json()["data"]["currency_code"] == "INR"
        indian_history_id = indian_resp.get_json()["data"]["history_id"]
        assert client.post(
            "/api/predict",
            json={"region_id": "in_tn_salem", "city": "Salem"},
            headers=api_hdr,
        ).status_code == 422
        not_found = client.get("/api/unknown-endpoint")
        assert not_found.status_code == 404 and not_found.is_json
        wrong_method = client.delete("/api/health")
        assert wrong_method.status_code == 405 and wrong_method.is_json

        # 7. Delete prediction & verify count drops to 0
        assert client.delete(f"/api/history/{hist_id}", headers=api_hdr).status_code == 200
        assert client.delete(f"/api/history/{indian_history_id}", headers=api_hdr).status_code == 200
        assert client.get("/api/history").get_json()["count"] == 0

        # 8. Audit captured application logs for errors or secret leakage
        error_logs = [r.getMessage() for r in captured_records if r.levelno >= logging.ERROR]
        assert error_logs == [], f"Unexpected ERROR logs emitted during E2E workflow: {error_logs}"

        secret_key_val = str(app.config["SECRET_KEY"])
        for rec in captured_records:
            msg = rec.getMessage()
            assert secret_key_val not in msg
            if len(pg_password) >= 4:
                assert pg_password not in msg
    finally:
        app.logger.removeHandler(handler)
        _cleanup_postgres_test_db(live_test_url)
        rate_limiter.reset()
