"""Step 1 Security & Configuration Hardening verification tests."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from app import create_app
from app.security import SharedRedisRateLimiter, create_rate_limiter, rate_limiter
from database.database import init_db, verify_schema_ready
from config import DevelopmentConfig, ProductionConfig, TestingConfig


STRONG_PROD_KEY = "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c5b4a39281706f5e4d3c2b1a0"


def _sample_ames_payload() -> dict:
    return {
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
    }


def _extract_meta_csrf(html_bytes: bytes) -> str:
    match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html_bytes.decode("utf-8"))
    assert match is not None, "Expected <meta name='csrf-token'> in HTML head"
    return match.group(1)


def _extract_form_csrf(html_bytes: bytes) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_bytes.decode("utf-8"))
    assert match is not None, "Expected hidden csrf_token input in HTML form"
    return match.group(1)


# =========================================================
# 1 & 2. Missing and Placeholder Production SECRET_KEY
# =========================================================

def test_missing_production_secret_key_blocks_startup(tmp_path):
    with pytest.raises(RuntimeError, match="missing or empty"):
        create_app(
            ProductionConfig,
            overrides={"DATABASE_PATH": tmp_path / "prod.db", "SECRET_KEY": ""},
        )


@pytest.mark.parametrize(
    "weak_secret",
    [
        "replace-with-64-char-cryptographic-random-hex-secret",
        "replace-with-a-long-random-secret-key",
        "changeme",
        "secret",
        "local-dev-only-non-production-secret-key-estateml-dev-mode",
        "short-random-key-12345",
        "a" * 64,  # low entropy repeated character
    ],
)
def test_placeholder_or_weak_production_secret_key_blocks_startup_without_leaking_secret(tmp_path, weak_secret):
    with pytest.raises(RuntimeError) as exc_info:
        create_app(
            ProductionConfig,
            overrides={"DATABASE_PATH": tmp_path / "prod.db", "SECRET_KEY": weak_secret},
        )
    # Ensure non-word secret values are never echoed in error message
    if len(weak_secret) > 8:
        assert weak_secret not in str(exc_info.value)


def test_development_config_preserves_local_startup_without_env_secret(tmp_path):
    app = create_app(
        DevelopmentConfig,
        overrides={"DATABASE_PATH": tmp_path / "dev.db"},
    )
    assert app.config["ENV"] == "development"
    assert len(app.config["SECRET_KEY"]) >= 32


# =========================================================
# 3. Secure Session Cookie Settings & Session Rotation
# =========================================================

def test_production_session_cookie_security_attributes(tmp_path):
    init_db(db_path=tmp_path / "prod_cookie.db")
    app = create_app(
        ProductionConfig,
        overrides={
            "DATABASE_PATH": tmp_path / "prod_cookie.db",
            "SECRET_KEY": STRONG_PROD_KEY,
            "SESSION_COOKIE_SECURE": True,
            "RATE_LIMIT_BACKEND": "redis",
            "REDIS_URL": "redis://127.0.0.1:6379/15",
        },
    )
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert isinstance(app.config["PERMANENT_SESSION_LIFETIME"], timedelta)
    assert app.config["PERMANENT_SESSION_LIFETIME"] >= timedelta(hours=1)

    with app.test_client() as c:
        resp = c.get("/login", base_url="https://estateml.example")
        set_cookie = resp.headers.get("Set-Cookie", "")
        assert "HttpOnly" in set_cookie
        assert "SameSite=Lax" in set_cookie
        assert "Secure" in set_cookie


# =========================================================
# 4, 5 & 6. CSRF Validation, Rejection & Valid Requests
# =========================================================

def test_authenticated_api_endpoints_reject_missing_or_invalid_csrf_and_accept_valid_csrf(tmp_path):
    rate_limiter.reset()
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": tmp_path / "csrf.db"})
    with app.test_client() as c:
        reg = c.post(
            "/api/auth/register",
            json={"full_name": "Sec Tester", "email": "sec@example.com", "password": "Password123"},
        )
        assert reg.status_code == 201
        csrf_token = reg.get_json()["csrf_token"]
        assert csrf_token and reg.headers.get("X-CSRF-Token") == csrf_token

        prop_payload = {
            "title": "Northridge Brick Residence",
            "region_id": "ames_iowa",
            "property_type": "1Fam",
            "living_area": 2100,
            "bedrooms": 4,
            "bathrooms": 2.5,
            "floors": 2,
            "year_built": 2006,
            "overall_quality": 8,
        }

        # Missing X-CSRF-Token on all 4 protected endpoints -> 403
        assert c.post("/api/predict", json=_sample_ames_payload()).status_code == 403
        assert c.post("/api/properties", json=prop_payload).status_code == 403
        assert c.post("/api/feedback", json={"rating": 5}).status_code == 403

        # Invalid X-CSRF-Token -> 403
        bad_hdr = {"X-CSRF-Token": "forged-invalid-csrf-token"}
        assert c.post("/api/predict", json=_sample_ames_payload(), headers=bad_hdr).status_code == 403
        assert c.post("/api/properties", json=prop_payload, headers=bad_hdr).status_code == 403
        assert c.post("/api/feedback", json={"rating": 5}, headers=bad_hdr).status_code == 403

        # Valid X-CSRF-Token -> succeeds on all 4 protected endpoints
        ok_hdr = {"X-CSRF-Token": csrf_token}
        pred_ok = c.post("/api/predict", json=_sample_ames_payload(), headers=ok_hdr)
        assert pred_ok.status_code == 201
        hist_id = pred_ok.get_json()["data"]["history_id"]

        prop_ok = c.post("/api/properties", json=prop_payload, headers=ok_hdr)
        assert prop_ok.status_code == 201

        fb_ok = c.post("/api/feedback", json={"rating": 5, "history_id": hist_id}, headers=ok_hdr)
        assert fb_ok.status_code == 201

        # DELETE /api/history/<id> rejects missing/invalid CSRF and succeeds with valid CSRF
        assert c.delete(f"/api/history/{hist_id}").status_code == 403
        assert c.delete(f"/api/history/{hist_id}", headers=bad_hdr).status_code == 403
        assert c.delete(f"/api/history/{hist_id}", headers=ok_hdr).status_code == 200


# =========================================================
# 7. Proxy Header Handling & Rate-Limit Anti-Spoofing
# =========================================================

def test_untrusted_x_forwarded_for_cannot_bypass_rate_limiter(tmp_path):
    rate_limiter.reset()
    app = create_app(
        TestingConfig,
        overrides={
            "DATABASE_PATH": tmp_path / "proxy_off.db",
            "RATE_LIMIT_ENABLED": True,
            "RATE_LIMIT_PER_MINUTE": 5,
            "TRUST_PROXY_HEADERS": False,
            "TRUSTED_PROXY_COUNT": 0,
        },
    )
    with app.test_client() as c:
        # Attacker rotates fake X-Forwarded-For on every request; still rate-limited on real socket IP
        statuses = [
            c.get("/api/health", headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code
            for i in range(1, 8)
        ]
        assert 429 in statuses
    rate_limiter.reset()


def test_opt_in_proxy_fix_honors_only_configured_proxy_hops(tmp_path):
    rate_limiter.reset()
    app = create_app(
        TestingConfig,
        overrides={
            "DATABASE_PATH": tmp_path / "proxy_on.db",
            "RATE_LIMIT_ENABLED": True,
            "RATE_LIMIT_PER_MINUTE": 5,
            "TRUST_PROXY_HEADERS": True,
            "TRUSTED_PROXY_COUNT": 1,
        },
    )
    with app.test_client() as c:
        # Behind 1 trusted proxy: proxy appends real client IP 198.51.100.42 on the right,
        # while client tries to prepend fake leftmost IPs 10.0.0.x -> ProxyFix(x_for=1) pins 198.51.100.42
        statuses = [
            c.get(
                "/api/health",
                headers={"X-Forwarded-For": f"10.0.0.{i}, 198.51.100.42"},
            ).status_code
            for i in range(1, 8)
        ]
        assert 429 in statuses
    rate_limiter.reset()


# =========================================================
# 8. Security Response Headers (CSP, HSTS, Nosniff, Framing)
# =========================================================

def test_security_response_headers_and_strict_csp(tmp_path):
    # Plain HTTP development/testing: CSP + nosniff + Referrer-Policy present; HSTS omitted
    dev_app = create_app(TestingConfig, overrides={"DATABASE_PATH": tmp_path / "hdr_dev.db"})
    with dev_app.test_client() as c:
        resp = c.get("/predict")
        assert resp.status_code == 200
        csp = resp.headers.get("Content-Security-Policy", "")
        assert "default-src 'self'" in csp
        assert "script-src 'self' https://cdn.jsdelivr.net https://unpkg.com" in csp
        assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]
        assert "https://*.tile.openstreetmap.org" in csp
        assert "frame-ancestors 'self'" in csp
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
        assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        assert "Strict-Transport-Security" not in resp.headers

    # HTTPS production: Strict-Transport-Security emitted
    init_db(db_path=tmp_path / "hdr_prod.db")
    prod_app = create_app(
        ProductionConfig,
        overrides={
            "DATABASE_PATH": tmp_path / "hdr_prod.db",
            "SECRET_KEY": STRONG_PROD_KEY,
            "SESSION_COOKIE_SECURE": True,
            "RATE_LIMIT_BACKEND": "redis",
            "REDIS_URL": "redis://127.0.0.1:6379/15",
        },
    )
    with prod_app.test_client() as pc:
        presp = pc.get("/", base_url="https://estateml.example")
        assert presp.status_code == 200
        assert "max-age=31536000" in presp.headers.get("Strict-Transport-Security", "")


# =========================================================
# 9 & 10. Guest Prediction & HTML Login/Registration Compatibility
# =========================================================

def test_guest_browser_prediction_with_meta_csrf_and_cross_origin_block(tmp_path):
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": tmp_path / "guest_csrf.db"})
    with app.test_client() as c:
        page = c.get("/predict")
        assert page.status_code == 200
        meta_token = _extract_meta_csrf(page.data)

        # Browser guest request WITHOUT X-CSRF-Token after visiting page is blocked
        no_tok = c.post(
            "/api/predict",
            json=_sample_ames_payload(),
            headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
        )
        assert no_tok.status_code == 403

        # Cross-origin Origin header is blocked even with token
        evil_origin = c.post(
            "/api/predict",
            json=_sample_ames_payload(),
            headers={"Origin": "https://evil.attacker.example", "X-CSRF-Token": meta_token},
        )
        assert evil_origin.status_code == 403

        # Legitimate browser guest request WITH meta X-CSRF-Token succeeds
        ok_guest = c.post(
            "/api/predict",
            json=_sample_ames_payload(),
            headers={"Origin": "http://localhost", "X-CSRF-Token": meta_token},
        )
        assert ok_guest.status_code == 201


def test_html_form_registration_logout_login_and_csrf_rotation(tmp_path):
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": tmp_path / "html_auth.db"})
    with app.test_client() as c:
        reg_get = c.get("/register")
        csrf_1 = _extract_form_csrf(reg_get.data)

        reg_post = c.post(
            "/register",
            data={
                "csrf_token": csrf_1,
                "full_name": "Priya Raman",
                "email": "priya@example.com",
                "preferred_region": "ames_iowa",
                "password": "SecurePass123",
                "confirm_password": "SecurePass123",
            },
            follow_redirects=True,
        )
        assert reg_post.status_code == 200
        csrf_after_reg = _extract_meta_csrf(reg_post.data)
        # Confirm CSRF token rotated upon authentication
        assert csrf_after_reg != csrf_1

        # Sign out via HTML POST form
        logout_post = c.post("/logout", data={"csrf_token": csrf_after_reg}, follow_redirects=True)
        assert logout_post.status_code == 200

        # Sign back in via HTML POST form
        login_get = c.get("/login")
        csrf_login = _extract_form_csrf(login_get.data)
        login_post = c.post(
            "/login",
            data={
                "csrf_token": csrf_login,
                "email": "priya@example.com",
                "password": "SecurePass123",
            },
            follow_redirects=True,
        )
        assert login_post.status_code == 200
        assert c.get("/profile").status_code == 200


def test_shared_rate_limiter_backend_configuration_and_fail_closed(monkeypatch):
    memory = create_rate_limiter({"RATE_LIMIT_BACKEND": "memory"})
    assert isinstance(memory, type(rate_limiter))

    with pytest.raises(RuntimeError, match="must be 'memory' or 'redis'"):
        create_rate_limiter({"RATE_LIMIT_BACKEND": "unknown"})

    class FakeRedisClient:
        def eval(self, *args, **kwargs):
            raise ConnectionError("redis unavailable")

        def scan_iter(self, **kwargs):
            return []

        def delete(self, key):
            return 1

    class FakeRedisModule:
        class Redis:
            @staticmethod
            def from_url(url, **kwargs):
                return FakeRedisClient()

    monkeypatch.setitem(__import__("sys").modules, "redis", FakeRedisModule)
    shared = SharedRedisRateLimiter("redis://127.0.0.1:6379/0")
    allowed, retry = shared.allow("127.0.0.1", 5, 60)
    assert allowed is False
    assert retry >= 1


def test_production_blocks_pending_migrations_and_process_local_limiter(tmp_path):
    pending_db = tmp_path / "pending_prod.db"
    with pytest.raises(RuntimeError, match="pending database migrations"):
        create_app(
            ProductionConfig,
            overrides={
                "DATABASE_PATH": pending_db,
                "DATABASE_URL": "",
                "SECRET_KEY": STRONG_PROD_KEY,
                "RATE_LIMIT_BACKEND": "redis",
                "REDIS_URL": "redis://127.0.0.1:6379/15",
            },
        )
    with pytest.raises(RuntimeError, match="shared Redis rate limiting"):
        create_app(
            ProductionConfig,
            overrides={
                "DATABASE_PATH": pending_db,
                "DATABASE_URL": "",
                "SECRET_KEY": STRONG_PROD_KEY,
                "RATE_LIMIT_BACKEND": "memory",
            },
        )

    init_db(db_path=pending_db)
    with pytest.raises(RuntimeError, match="shared Redis"):
        create_app(
            ProductionConfig,
            overrides={
                "DATABASE_PATH": pending_db,
                "DATABASE_URL": "",
                "SECRET_KEY": STRONG_PROD_KEY,
                "RATE_LIMIT_BACKEND": "memory",
            },
        )

    app = create_app(
        ProductionConfig,
        overrides={
            "DATABASE_PATH": pending_db,
            "DATABASE_URL": "",
            "SECRET_KEY": STRONG_PROD_KEY,
            "RATE_LIMIT_BACKEND": "redis",
            "REDIS_URL": "redis://127.0.0.1:6379/15",
        },
    )
    assert app.config["RATE_LIMIT_BACKEND"] == "redis"


def test_migration_state_check_is_read_only_and_explicit(tmp_path):
    db_path = tmp_path / "migration_state.db"
    pending = verify_schema_ready(db_path=db_path)
    assert pending == [1, 2, 3, 4]

    init_db(db_path=db_path)
    assert verify_schema_ready(db_path=db_path) == []
