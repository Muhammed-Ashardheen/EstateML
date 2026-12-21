# EstateML — Step 2.5: Full Application Integration & End-to-End Test Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform  
**Stage:** Step 2.5 — Full-Stack Post-Migration Integration & End-to-End Verification  
**Date:** 2026-12-20  
**Environment:** Windows | Python 3.13.3 (`.venv`) | Flask | PostgreSQL 18.6 (`estateml` & `estateml_test`) | `psycopg` `3.3.10` | SQLite 3 Compatibility Retained (Raw SQL Architecture — No SQLAlchemy)  
**Overall Verification Verdict:** **PASS (`68/68` Automated Tests Passed — `61/61` Default SQLite Suite + `7/7` Live PostgreSQL 18.6 `estateml_test` Suite | `4` Integration Bugs Fixed & Regression-Tested | `0` Regressions)**

---

## 1. Executive Summary

A full-stack architectural audit and live end-to-end integration test of **EstateML** was executed following the Step 2.4 PostgreSQL 18.6 data migration.

- **4 genuine integration bugs** were discovered during the full-stack audit (feedback foreign-key/IDOR error handling, property single-record retrieval/update & cross-user listing isolation, multi-table transaction rollback atomicity, and per-query DDL lock overhead) and **all 4 were fixed with dedicated dual-backend regression tests**.
- **68 automated tests (`68/68`) pass** with `0` failures and `0` skips (`61/61` in the default SQLite test run and `7/7` in the live PostgreSQL 18.6 test run executed strictly against `estateml_test`).
- **Production PostgreSQL database (`estateml`)** was verified read-only and retains 100% of its migrated records (`locations: [1, 2]`, `model_versions: [1]`, `predictions: [1]`, `prediction_history: [2, 3]`, `schema_migrations: 3`).
- **Original SQLite database (`database/predictions.db`)** and **all 3 ML artifacts** remain **100% byte-for-byte unchanged** (verified by SHA-256 checksums), raw SQL architecture is preserved without SQLAlchemy, and zero credentials or secrets appear in logs or responses.

---

## 2. Pre-Step Backup

- **Workspace Archive (secret-free):** `_backups/pre_step2_5_e2e_20261220_061543.zip` (`90` files archived prior to modifications)

---

## 3. Features Tested (Tasks 1–16 Coverage)

1. **Application Startup & Configuration (`run.py`, `config.py`, `app/__init__.py`):** Verified `DevelopmentConfig`, `ProductionConfig`, and `TestingConfig` loading, `.env` resolution, startup `init_db()`, and lazy/cached `joblib` ML model loading (`GradientBoostingRegressor` `v2.0.0`).
2. **Authentication & User Data Isolation (`auth_routes.py`, `auth_service.py`, `security.py`):** Verified HTML form and JSON API registration, case-insensitive duplicate email rejection (`400`), `scrypt` password hashing, password strength policy, session rotation & CSRF token rotation on login/register, `/profile` regional preference update, logout session clearing, and strict cross-user & guest session isolation across `/api/history`, `/api/properties`, and `/api/feedback`.
3. **Property Lifecycle CRUD & Validation (`property_routes.py`, `database.py`):** Verified `POST /api/properties`, `GET /api/properties`, `GET /api/properties/<id>`, and `PUT`/`PATCH /api/properties/<id>`, coordinate validation, boundary validation (`living_area`, `overall_quality`, `year_built`, `listed_price`), and `403`/`404` ownership enforcement.
4. **ML Valuation & Regional Guardrails (`prediction_routes.py`, `src/predict.py`, `src/regional_pipeline.py`):** Verified real Ames, Iowa USD valuations, 6-factor counterfactual Local XAI explanations, `±1 RMSE` uncertainty ranges, out-of-distribution monitoring warnings, rejection of Indian coordinates against the Ames model (`400`), and HTTP `422 REGIONAL_MODEL_UNAVAILABLE` guardrails for untrained Indian regional slots (`in_tn_salem`, `in_tn_chennai`, `in_tn_coimbatore`, `in_other`), plus isolated regional training/inference verification.
5. **History, Analytics, Feedback & Location Intelligence:** Verified `/api/history`, `DELETE /api/history/<id>`, `/api/analytics`, `/api/feedback` (`ON DELETE CASCADE`), `/api/locations/regions`, `/api/locations/search`, and `/api/locations/geocode` (forward & reverse geocoding with offline gazetteer fallback).
6. **Database Transactions, Foreign Keys & Concurrency:** Verified atomic multi-table rollback across `locations` + `predictions` + `prediction_history` (and `locations` + `properties`), all `13` foreign-key relationships, and `6`-thread concurrent `ThreadPoolExecutor` ML predictions writing simultaneously to live PostgreSQL 18.6 (`estateml_test`) with zero primary-key collisions or deadlocks.
7. **Frontend-to-Backend Integration & Logs:** Verified all HTML pages (`/`, `/predict`, `/dashboard`, `/history`, `/about`, `/login`, `/register`, `/profile`), dark-mode toggle markup, `<meta name="csrf-token">`, live PostgreSQL history & analytics rendering in SSR templates, and zero `ERROR` logs or leaked secrets in `app.logger`.

---

## 4. Genuine Integration Bugs Discovered & Fixes Applied

| # | Module(s) | Bug Discovered | Fix Applied | Regression Test Added |
| :-: | :--- | :--- | :--- | :--- |
| **1** | `app/routes/prediction_routes.py`, `database/database.py` | **Feedback FK Crash (`500`) & Cross-User IDOR:** Passing a non-integer `history_id` raised uncaught `ValueError` (`500`), passing a non-existent `history_id` triggered a raw `ForeignKeyViolation` (`500`), cross-user feedback on another user's private `history_id` was not blocked, and `feedback.prediction_id` was left `NULL`. | Added positive-integer validation (`400`), pre-insert `prediction_history` existence check (`LookupError` → `404`), ownership/session isolation check (`RecordForbiddenError` → `403`), and automatic linking of `feedback.prediction_id`. | `test_regression_feedback_fk_validation_cascade_and_user_isolation` *(SQLite & live `estateml_test`)* |
| **2** | `app/routes/property_routes.py`, `database/database.py` | **Property Listing Data Leak & Missing Single-Record GET/Update:** Unauthenticated `GET /api/properties` (`user_id=None`) lacked `WHERE p.user_id IS NULL`, exposing authenticated users' saved properties to guests; `/api/properties/<id>` lacked `GET` and `PUT`/`PATCH` update routes. | Enforced `enforce_isolation=True` on `list_properties` (`p.user_id = ?` for authenticated users, `p.user_id IS NULL` for guests) and added `GET /api/properties/<id>` and CSRF-protected `PUT`/`PATCH /api/properties/<id>` with ownership checks (`403`/`404`). | `test_regression_property_crud_update_and_user_isolation` *(SQLite & live `estateml_test`)* |
| **3** | `database/database.py` | **Non-Atomic Multi-Table Writes:** `save_prediction_record()` and `create_property_record()` called `save_location()` in a separate connection/transaction that committed `locations` before inserting `predictions`/`prediction_history` or `properties`, leaving orphaned `locations` rows if the parent insert failed. | Extracted `_insert_location_in_tx(db, ...)` so `locations` + `predictions` + `prediction_history` (and `locations` + `properties`) commit or roll back atomically inside a single `DBAdapter` transaction. | `test_regression_multi_table_transaction_atomicity_rolls_back_location` *(SQLite & live `estateml_test`)* |
| **4** | `database/database.py` | **Per-Query DDL Lock & Extra Connection Overhead:** Every CRUD call invoked `init_db()`, opening an extra PostgreSQL connection and issuing `CREATE TABLE IF NOT EXISTS schema_migrations` on every query. | Added thread-safe `_INIT_LOCK` + `_INITIALIZED_TARGETS` cache (`_ensure_db_ready()`), serializing initial schema checks and eliminating redundant per-query DDL connections while invalidating automatically on new temp SQLite paths or mocked `psycopg.connect`. | `test_live_postgres_concurrent_predictions_thread_safety` *(6-thread live PostgreSQL 18.6 concurrency test)* |

---

## 5. Automated Test Suite Results (`68/68 PASSED`)

### A. Default SQLite Test Suite (Task 11 — Sandboxed)
```powershell
.\.venv\Scripts\python.exe -m pytest -k "not postgresql_live and not live_postgres" --tb=short -v
```
- **Result:** **`61 passed, 0 failed` (`102.09s`, Exit Code `0`)**

### B. Live PostgreSQL 18.6 Integration & E2E Suite against `estateml_test` (Task 12)
```powershell
.\.venv\Scripts\python.exe -m pytest -k "postgresql_live or live_postgres" --tb=short -v
```
- **Result:** **`7 passed, 0 failed` (`21.83s`, Exit Code `0`)**

### C. Combined Breakdown by Test Module

| Test Module | Backend Target | Collected | Passed | Failed |
| :--- | :--- | :---: | :---: | :---: |
| `tests/test_api.py` | SQLite (`TestingConfig`) | 6 | **6** | 0 |
| `tests/test_prediction.py` | ML Pipeline (`joblib`) | 11 | **11** | 0 |
| `tests/test_preprocessing.py` | Dataset & `ColumnTransformer` | 4 | **4** | 0 |
| `tests/test_security_hardening.py` | SQLite + Security Middleware | 16 | **16** | 0 |
| `tests/test_upgrade_platform.py` | SQLite + Regional ML + Geocode | 11 | **11** | 0 |
| `tests/test_postgresql_integration.py` | Dual-DB Adapter + Live `estateml_test` | 12 | **12** | 0 |
| `tests/test_e2e_postgres_and_sqlite.py` | SQLite (`3`) + Live `estateml_test` (`5`) | 8 | **8** | 0 |
| **Total** | **Dual SQLite + Live PostgreSQL 18.6** | **68** | **68** | **0** |

---

## 6. API Endpoint Verification Matrix

| Endpoint | Method(s) | Auth / CSRF | Verified Status Codes | Verification Result |
| :--- | :---: | :--- | :--- | :---: |
| `/api/health` | `GET` | Public | `200` (`healthy`, `postgresql` / `sqlite`), `503` (`degraded`) | **PASS** |
| `/api/model-info` | `GET` | Public | `200` (5 models + `model_versions` registry) | **PASS** |
| `/api/analytics` | `GET` | Public / Scoped | `200` (EDA + XAI + live DB `history_analytics`) | **PASS** |
| `/api/auth/register` | `POST` | Public | `201` (rotates session + issues `X-CSRF-Token`), `400` (validation/duplicate) | **PASS** |
| `/api/auth/login` | `POST` | Public | `200` (rotates session + issues `X-CSRF-Token`), `401` (invalid credentials) | **PASS** |
| `/api/auth/logout` | `POST` | Session | `200` (clears session) | **PASS** |
| `/api/auth/csrf-token` | `GET` | Session | `200` (`csrf_token` JSON + `X-CSRF-Token` header) | **PASS** |
| `/api/auth/me` | `GET` | Session | `200` (`authenticated: true/false`, sanitized user profile) | **PASS** |
| `/api/predict` | `POST` | `@require_api_csrf` | `201` (real ML estimate + XAI), `400` (validation), `403` (CSRF), `422` (untrained region) | **PASS** |
| `/api/history` | `GET` | User/Guest Isolated | `200` (strictly isolated records with decoded `JSONB` explanations) | **PASS** |
| `/api/history/<id>` | `DELETE` | `@require_api_csrf` | `200` (cascades to `predictions` & `feedback`), `403` (cross-user/CSRF), `404` | **PASS** |
| `/api/feedback` | `POST` | `@require_api_csrf` | `201` (links `history_id` + `prediction_id`), `400`, `403` (IDOR/CSRF), `404` (missing FK) | **PASS** |
| `/api/properties` | `GET`, `POST` | `@require_api_csrf` on `POST` | `200` (user/guest isolated list), `201` (atomic location + property), `400`, `403` | **PASS** |
| `/api/properties/<id>` | `GET`, `PUT`, `PATCH` | `@require_api_csrf` on `PUT`/`PATCH` | `200` (retrieve/update), `400` (validation), `403` (ownership/CSRF), `404` | **PASS** |
| `/api/locations/regions` | `GET` | Public | `200` (5 regional dataset profiles & readiness flags) | **PASS** |
| `/api/locations/search` | `GET` | Public | `200` (gazetteer + optional OSM Nominatim), `400` (`len(q) < 2`) | **PASS** |
| `/api/locations/geocode` | `POST` | Public | `200` (forward/reverse geocode + pricing disclaimer), `400`, `404` | **PASS** |
| Unknown / Wrong Method | Any `/api/*` | Public | `404` JSON error / `405` JSON error (never HTML stack traces) | **PASS** |

---

## 7. Frontend Verification

Verified against live PostgreSQL 18.6 (`DevelopmentConfig` against `estateml` read-only and full read/write E2E against `estateml_test`):

- **Pages Verified (`HTTP 200`):** `/` (Home), `/predict` (Valuation & Leaflet Map), `/dashboard` (Analytics & XAI), `/history` (Scoped Valuation Log), `/about` (ML Architecture & Regional Catalog), `/login`, `/register`, and `/profile` (`302` redirect when anonymous, `200` when signed in).
- **CSRF Synchronization:** `<meta name="csrf-token">` in `base.html` integrates cleanly with `window.EstateMLSecurity.buildHeaders()` across `main.js`, `prediction.js`, `history.js`, and `location.js`, and hidden `csrf_token` inputs protect HTML forms (`/login`, `/register`, `/logout`, `/profile`).
- **Live PostgreSQL Data Synchronization:** `/history` and `/dashboard` render actual PostgreSQL records (migrated IDs `#2` `$187,636` and `#3` `$192,398` on `estateml`; newly predicted Northridge valuation on `estateml_test`).
- **UI & Theme Integrity:** White & emerald-green design palette and `#themeToggle` dark-mode switch remain intact on every page.

---

## 8. Database Integrity, SQLite & ML Checksum Preservation

### A. Production PostgreSQL Database (`estateml`) — **PASS (100% Untouched by Tests)**
- `schema_migrations`: `3` | `model_versions`: `1` | `locations`: `2` (IDs `[1, 2]`) | `predictions`: `1` (ID `[1]`) | `prediction_history`: `2` (IDs `[2, 3]`, `$187,636.08` & `$192,398.46`) | `users`: `0` | `properties`: `0` | `feedback`: `0`.

### B. Test PostgreSQL Database (`estateml_test`) — **PASS (Clean Post-Test State)**
- Verified clean after `finally:` teardown (`model_versions: 1`, all transient test tables `0` rows).

### C. Original SQLite Database (`database/predictions.db`) — **PASS (Byte-for-Byte Identical)**
- **SHA-256 Checksum:** `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921` (**EXACT MATCH**)
- **Row Counts:** `prediction_history: 2` (IDs `[2, 3]`), `locations: 2`, `predictions: 1`, `model_versions: 1`, `schema_migrations: 3`, `users: 0`, `properties: 0`, `feedback: 0`.
- **Default Testing Backend:** `TestingConfig.DATABASE_URL == ""` (SQLite preserved).

### D. ML Model Artifacts — **PASS (100% Exact SHA-256 Match)**
- `models/best_model.pkl`: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- `models/preprocessing_pipeline.pkl`: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- `models/model_metadata.json`: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`

---

## 9. Security Findings & Log Audit

- **Secret & Credential Protection (`PASS`):** Captured `app.logger` records across full-stack E2E workflows and startup probes showed **`0` `ERROR` logs** and **`0` occurrences** of `SECRET_KEY` or PostgreSQL passwords (`secret_leaked: false`). Failed connection diagnostics redact URIs to `postgresql://estateml_user:***@127.0.0.1:5432/...`.
- **CSRF & Origin Enforcement (`PASS`):** All state-changing browser/authenticated endpoints (`POST /api/predict`, `DELETE /api/history/<id>`, `POST /api/properties`, `PUT`/`PATCH /api/properties/<id>`, `POST /api/feedback`) reject missing/forged `X-CSRF-Token` headers and cross-origin `Origin` headers with `403`.
- **Authorization & IDOR Prevention (`PASS`):** Horizontal privilege escalation is blocked (`403 Forbidden`) across history deletion, property viewing/updating, and valuation feedback submission.
- **Headers, Cookies & Rate Limiting (`PASS`):** Strict `Content-Security-Policy` (no `'unsafe-inline'` in `script-src`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, HTTPS `Strict-Transport-Security`, `HttpOnly` + `SameSite=Lax` cookies, opt-in `ProxyFix`, and non-spoofable sliding-window rate limiting (`429` + `Retry-After`) are active and verified.

---

## 10. Performance Observations (Measured Live on PostgreSQL 18.6)

| Operation | Measured Latency | Notes |
| :--- | ---: | :--- |
| **Flask App Startup (`create_app` + PostgreSQL `init_db`)** | `95.23 ms` | Idempotent `schema_migrations` check on `127.0.0.1:5432` |
| **Cold `GET /api/health` (1st ML `joblib` load + PG `SELECT 1`)** | `1,361.95 ms` | Populates in-memory `_ARTIFACT_CACHE` once per worker |
| **Warm `GET /predict` (Interactive Form SSR)** | `13.21 ms` | Cached form options & template render |
| **Warm `GET /about` / `GET /api/model-info`** | `74.75 ms` / `75.21 ms` | Metadata JSON + PostgreSQL `model_versions` query (`_ensure_db_ready` cache active) |
| **Warm `GET /history` (SSR History Table)** | `78.40 ms` | Indexed PostgreSQL `prediction_history` query + `JSONB` decode |
| **ML Inference + 6-Factor Counterfactual Local XAI** | `89.78 ms` | `GradientBoostingRegressor` + `ColumnTransformer` + 6 local perturbations |
| **Warm `GET /api/analytics` / `GET /dashboard`** | `185.47 ms` / `205.16 ms` | EDA JSON + PostgreSQL aggregation (`COUNT`, `AVG`, `MIN`, `MAX`, recent trend) |
| **6-Thread Concurrent Predictions (`estateml_test`)** | `6/6` committed, `0` errors | Collision-free `BIGSERIAL` IDs & atomic 3-table transactions |

---

## 11. Modified & Created Files in Step 2.5

### Created
1. `tests/test_e2e_postgres_and_sqlite.py` — Dual-backend (`sqlite` + `postgresql_live` on `estateml_test`) regression, concurrency, full-stack HTML+API workflow, security, and log-audit test suite (`8` test executions).
2. `ESTATEML_STEP2_5_E2E_TEST_REPORT.md` — Complete Step 2.5 integration & E2E verification report.
3. `_backups/pre_step2_5_e2e_20261220_061543.zip` — Pre-Step-2.5 workspace backup archive.

### Modified
4. `database/database.py` — Added thread-safe `_INIT_LOCK` / `_ensure_db_ready()` initialization cache, single-transaction `_insert_location_in_tx()` atomicity, `get_property_by_id()`, `update_property_record()`, `enforce_isolation` filtering in `list_properties()`, and FK existence/ownership validation + `prediction_id` linking in `save_feedback()`.
5. `app/routes/prediction_routes.py` — Hardened `POST /api/feedback` input parsing (`400`), missing `history_id` handling (`404`), and cross-user ownership rejection (`403`).
6. `app/routes/property_routes.py` — Enabled `enforce_isolation=True` on `GET /api/properties` and added `GET /api/properties/<int:property_id>` and CSRF-protected `PUT`/`PATCH /api/properties/<int:property_id>`.

---

## 12. Remaining Issues & Production Recommendations

- **Remaining Critical / Integration Issues:** **None (`0` open bugs).**
- **Future Production Deployment Recommendations:**
  1. **Connection Pooling at Scale:** Each request currently opens and closes a lightweight `psycopg` v3 connection (`~2–5 ms` locally). For high-concurrency multi-worker Gunicorn/Waitress deployments, adding `psycopg_pool.ConnectionPool` (or PgBouncer) is recommended.
  2. **Shared Rate-Limiter Store for Multi-Worker WSGI:** As documented in `app/security.py`, `SlidingWindowRateLimiter` is per-process memory; if deploying behind multiple WSGI worker processes, back rate-limit counters with Redis or reverse-proxy rate limiting (Nginx/Cloudflare).
  3. **Production `SECRET_KEY`:** Before running with `FLASK_ENV=production`, set a strong 64-character hex `SECRET_KEY` in `.env` (`ProductionConfig` automatically blocks startup if missing or placeholder).
