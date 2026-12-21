# EstateML — Step 2.2: PostgreSQL Integration Final Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform  
**Stage:** Step 2.2 — Dual-Database Architecture & PostgreSQL Integration (`psycopg` v3)  
**Date:** 2026-12-19  
**Environment:** Windows | Python 3.13.3 (`.venv`) | PostgreSQL 18.6 (`postgresql-x64-18`, Running on `127.0.0.1:5432`) | `psycopg==3.3.10` + `psycopg-binary==3.3.10`  
**Status:** Completed (Code & Automated Verification Passed; Stopped Before Live Database Creation / Data Migration Awaiting Local PostgreSQL Credentials)

---

## 1. Executive Summary

Dual-database support for **SQLite** and **PostgreSQL 18+** (via `psycopg` v3) has been implemented in the existing EstateML Flask + Machine Learning application without rebuilding the application, altering the UI, or modifying any trained ML artifacts.

- **SQLite** remains the default zero-configuration local and testing backend (`TestingConfig.DATABASE_URL = ""`).
- **PostgreSQL** activates automatically whenever `DATABASE_URL` (`postgresql://...` or `postgres://...`) is configured.
- All **12 PostgreSQL compatibility issues** identified in the approved Phase 1 Environment Audit have been resolved.
- All **48 pre-existing tests** plus **9 new PostgreSQL integration tests** pass (`57 passed, 0 failed, 1 skipped` opt-in live-server test awaiting local `TEST_POSTGRES_URL`).
- No credentials were invented, stored, or logged, and **execution stopped prior to any destructive operations or SQLite-to-PostgreSQL data migration**.

---

## 2. Pre-Modification Backup

Before modifying any source files, a full archive of the workspace was created:

- **Backup File:** `_backups/pre_step2_postgres_20261219_105417.zip`
- **Files Archived:** `81` project files (preserving pre-Step-2.2 state alongside Step 1 backup `_backups/pre_step1_security_20261218_192634.zip`)

---

## 3. Created & Modified Files

### Created Files (2)
1. `database/connection.py`
   - Implements `DBAdapter`, `get_db_adapter()`, and `resolve_database_target()`.
   - Target resolution precedence: explicit `database_url` → explicit `db_path` → active Flask `current_app.config["DATABASE_URL"]` / `DATABASE_PATH` → `Config.DATABASE_URL` / `Config.DATABASE_PATH`.
   - Validates and normalizes `postgres://` → `postgresql://` (`normalize_postgres_url()`), rejecting unsupported URI schemes with `DatabaseConfigurationError`.
   - Redacts passwords in diagnostics (`mask_database_url()`) and strips raw exception chains (`from None`) on `psycopg.Error` so database credentials can never leak into logs or API responses.
   - Provides quote-aware SQL placeholder translation (`translate_placeholders()`: unquoted `?` → `%s` for PostgreSQL without modifying `?` inside SQL string literals).
   - Provides `insert_returning_id()` (`INSERT ... RETURNING id`), `normalize_row()` (`TIMESTAMPTZ` `datetime` → UTC ISO-8601 `YYYY-MM-DDTHH:MM:SSZ`), `json_param()` (`psycopg.types.json.Jsonb` on PostgreSQL vs `json.dumps()` on SQLite), `decode_json_field()`, and database-agnostic `DuplicateRecordError`.

2. `tests/test_postgresql_integration.py`
   - Adds 10 automated PostgreSQL-specific tests covering:
     - SQLite default testing backend preservation
     - Target resolution precedence, `postgres://` normalization, and invalid scheme rejection
     - Credential masking and `OperationalError` redaction
     - Quote-aware `?` → `%s` placeholder translation
     - `TIMESTAMPTZ` normalization and `JSONB` vs `TEXT` serialization/deserialization
     - `database/postgres_schema.sql` table, FK, and index parity (10 indexes)
     - End-to-end Flask + ML workflow over a strict PostgreSQL `psycopg` v3 dialect emulator (migrations, `/api/health`, `/api/auth/register`, case-insensitive duplicate email `400`, `/api/auth/login`, `/api/predict`, `/api/history`, `/api/properties`, `/api/feedback`, `/api/model-info`, `/api/analytics`, `DELETE /api/history/<id>`)
     - Degraded `/api/health` (`HTTP 503`, zero password exposure) when PostgreSQL is unreachable
     - SQLite online backup & JSON export preservation and PostgreSQL `pg_dump` guard
     - Opt-in live PostgreSQL 18 connection test gated by `TEST_POSTGRES_URL`

### Modified Files (12)
3. `database/postgres_schema.sql`
   - Added `schema_migrations` table alongside all 7 domain tables (`users`, `locations`, `properties`, `model_versions`, `predictions`, `prediction_history`, `feedback`).
   - Added foreign key constraints (`ON DELETE SET NULL` / `ON DELETE CASCADE`), `BIGSERIAL PRIMARY KEY`, `TIMESTAMPTZ`, `JSONB`, `BOOLEAN`, case-insensitive unique email index `uq_pg_users_email_lower ON users (LOWER(email))`, and 9 performance indexes matching SQLite coverage:
     - `idx_pg_history_user_created`
     - `idx_pg_history_guest_created`
     - `idx_pg_history_region`
     - `idx_pg_predictions_user`
     - `idx_pg_locations_city_state`
     - `idx_pg_locations_coords`
     - `idx_pg_properties_region`
     - `idx_pg_properties_user`
     - `idx_pg_model_versions_active`

4. `database/migrations.py`
   - Added dual-engine idempotent migration runner (`run_migrations()`):
     - `_run_sqlite_migrations(adapter)`: Preserves legacy SQLite `ALTER TABLE` upgrades and existing migration history.
     - `_run_postgres_migrations(adapter)`: Applies `database/postgres_schema.sql` statements and records migration versions idempotently with `ON CONFLICT (version) DO NOTHING`.

5. `database/database.py`
   - Refactored all CRUD functions (`init_db`, `create_user`, `get_user_by_email`, `get_user_by_id`, `update_user_region`, `save_location`, `create_property_record`, `list_properties`, `register_model_version`, `list_model_versions`, `save_prediction_record`, `list_prediction_history`, `delete_prediction_record`, `get_history_analytics_summary`, `save_feedback`, `backup_database`, `export_sqlite_to_json`) to use `get_db_adapter()`.
   - Replaced all `cursor.lastrowid` calls with `db.insert_returning_id()`.
   - Replaced integer `1`/`0` boolean flags with Python `True`/`False`.
   - Standardized UTC timestamps via `utc_now_iso()`.
   - Added `check_database_health()` (`SELECT 1 AS ok`) and `get_active_database_engine()`.

6. `app/services/auth_service.py`
   - Caught `(sqlite3.IntegrityError, DuplicateRecordError)` around `create_user()` so duplicate registrations return HTTP `400` validation errors consistently on both SQLite and PostgreSQL.
   - Removed forced `db_path or Config.DATABASE_PATH` fallback when `db_path=None`, allowing `DATABASE_URL` resolution.

7. `config.py`
   - Pinned `TestingConfig.DATABASE_URL = ""` so automated tests always default to SQLite unless explicitly overridden.

8. `.env.example`
   - Updated database configuration comments with safe placeholder `DATABASE_URL` guidance for local PostgreSQL 18+.

9. `app/__init__.py`
   - Switched startup DB initialization to run inside `with app.app_context(): init_db()`.
   - Gracefully logs a redacted warning on `psycopg.OperationalError` during startup so `/api/health` remains available to report `503 degraded` instead of crashing the WSGI worker.

10. `app/security.py`
    - Updated `load_logged_in_user()` to call `get_user_by_id(int(user_id))` via app-context target resolution (supporting both SQLite and PostgreSQL) and safely handle `psycopg.OperationalError`.

11. `app/routes/prediction_routes.py`
    - Wired `GET /api/health` to `check_database_health()` so it actively probes the configured database engine and returns real `database_ready` and `database_engine` (`"sqlite"` or `"postgresql"`).
    - Removed hardcoded `db_path = Path(current_app.config["DATABASE_PATH"])` overrides across `/api/model-info`, `/api/predict`, `/api/history`, `DELETE /api/history/<id>`, and `/api/feedback`.

12. `app/routes/auth_routes.py`, `app/routes/property_routes.py`, `app/routes/analytics_routes.py`, `app/routes/main_routes.py`
    - Removed hardcoded SQLite `DATABASE_PATH` overrides when `DATABASE_URL` is configured so every HTML page and REST API endpoint seamlessly uses the active database engine.

---

## 4. Database Compatibility Matrix

| Compatibility Area | SQLite (Default & Testing) | PostgreSQL 18+ (`psycopg` v3 `3.3.10`) |
| :--- | :--- | :--- |
| **Activation** | Automatic when `DATABASE_URL` is unset/empty (`TestingConfig` default). | Automatic when `DATABASE_URL` uses `postgresql://` or `postgres://`. |
| **Connection & Rows** | `sqlite3.connect(..., timeout=15.0)`, `sqlite3.Row`, `PRAGMA foreign_keys = ON`, `WAL`. | `psycopg.connect(..., row_factory=dict_row, connect_timeout=5)`, rollback on error. |
| **Primary Key Retrieval** | `INSERT ... RETURNING id` (SQLite 3.35+). | `INSERT ... RETURNING id` (`BIGSERIAL PRIMARY KEY`). |
| **Placeholders** | Native `?`. | Quote-aware unquoted `?` → `%s` translation. |
| **Booleans** | Python `True`/`False` bound cleanly and normalized to `bool`. | Native PostgreSQL `BOOLEAN` (`is_active = TRUE`). |
| **JSON / JSONB** | Serialized via `json.dumps()` into `TEXT`; decoded via `decode_json_field()`. | Adapted via `Jsonb(...)` into `JSONB`; pre-parsed `dict`/`list` handled cleanly. |
| **Timestamps** | Stored and returned as UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`). | Stored in `TIMESTAMPTZ`; `datetime` values normalized to UTC `YYYY-MM-DDTHH:MM:SSZ`. |
| **Email Uniqueness** | `UNIQUE COLLATE NOCASE` → `DuplicateRecordError` → HTTP `400`. | `uq_pg_users_email_lower` (`LOWER(email)`) + `UniqueViolation` (`23505`) → HTTP `400`. |
| **Health Endpoint** | `GET /api/health` executes `SELECT 1` → `"database_engine": "sqlite"`. | `GET /api/health` executes `SELECT 1` → `"database_engine": "postgresql"` (`200` / `503`). |
| **Credential Protection** | Internal paths omitted from API responses. | Passwords masked (`user:***@host:port/db`), raw `psycopg.Error` causes stripped. |

---

## 5. Automated Test Results

**Command Executed:**
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

| Test Module | Passed | Failed | Skipped | Notes |
| :--- | :---: | :---: | :---: | :--- |
| `tests/test_api.py` | 6 | 0 | 0 | HTML pages, health, model-info, analytics, prediction CRUD & validation |
| `tests/test_prediction.py` | 11 | 0 | 0 | Saved Ames ML artifacts, inference sanity, input validation |
| `tests/test_preprocessing.py` | 4 | 0 | 0 | Dataset schema, leakage-free split & preprocessing |
| `tests/test_security_hardening.py` | 16 | 0 | 0 | Production `SECRET_KEY`, secure cookies, CSRF, `ProxyFix`, CSP/HSTS |
| `tests/test_upgrade_platform.py` | 11 | 0 | 0 | Legacy SQLite migration, auth isolation, location/geocoding, regional guards, rate limiting |
| `tests/test_postgresql_integration.py` | 9 | 0 | 1 | Dual-DB adapter, credential redaction, `JSONB`/`TIMESTAMPTZ`, full PG workflow, degraded health; 1 opt-in live PG test skipped |
| **Total** | **57** | **0** | **1** | **Exit Code `0` — 0 Regressions** |

**Skipped Test Detail:**
- `tests/test_postgresql_integration.py::test_live_postgresql_18_connection_when_configured` — Intentionally skipped because `TEST_POSTGRES_URL` is not yet configured locally. Runs automatically as soon as `TEST_POSTGRES_URL` is supplied.

---

## 6. Preservation & Integrity Verification

Verified via SHA-256 checksums and SQLite inspection before and after running the full 58-test suite:

### ML Model Artifacts (100% Unchanged)
- `models/best_model.pkl`  
  SHA-256: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69` (**EXACT MATCH**)
- `models/preprocessing_pipeline.pkl`  
  SHA-256: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f` (**EXACT MATCH**)
- `models/model_metadata.json`  
  SHA-256: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2` (**EXACT MATCH**)

### Existing SQLite Database (`database/predictions.db` — 100% Intact)
- `prediction_history`: `2` rows (IDs `[2, 3]`)
- `locations`: `2` rows
- `predictions`: `1` row
- `model_versions`: `1` row
- `schema_migrations`: `3` rows
- `users`: `0` rows
- `properties`: `0` rows
- `feedback`: `0` rows

---

## 7. Remaining Items & Required Local Configuration

1. **Missing Local PostgreSQL Credentials:** Local PostgreSQL `18.6` (`postgresql-x64-18` on `127.0.0.1:5432`) requires password authentication, and `.env` is currently not present (`env_exists=False`, `DATABASE_URL` unset).
2. **Next Steps (Awaiting Your Local Setup & Approval):**
   - Create a local PostgreSQL database and role in pgAdmin or `psql` (e.g., database `estateml`, role `estateml_user`, and an optional separate `estateml_test` database for `TEST_POSTGRES_URL`).
   - Copy `.env.example` to `.env` locally and set:
     ```ini
     DATABASE_URL=postgresql://estateml_user:<your-local-password>@127.0.0.1:5432/estateml
     TEST_POSTGRES_URL=postgresql://estateml_user:<your-local-password>@127.0.0.1:5432/estateml_test
     ```
   - Confirm when ready to run **Step 2.3**: live PostgreSQL 18 schema initialization, executing the live `TEST_POSTGRES_URL` test, and controlled non-destructive SQLite-to-PostgreSQL data migration.
