# EstateML — Complete Technical Audit Report & Records

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform  
**Workspace:** `c:\Users\mdash\OneDrive\Pictures\Desktop\House_price_predictor`  
**Audit Date:** 2026-12-18  
**Audit Scope:** Full read-only technical inspection across Frontend, Flask Backend, ML Models, Dataset/Preprocessing, SQLite Database Records, REST APIs, Location Intelligence, Security, Tests, and Deployment Readiness.

---

## 1. Executive Verification Snapshot

| Check | Result | Details |
| :--- | :--- | :--- |
| **Python Runtime** | Python `3.13.3` (`.venv`) | Active isolated virtual environment |
| **Automated Test Suite (`pytest -v`)** | **32 passed, 0 failed** (`21.31s`) | `test_api.py` (6), `test_prediction.py` (11), `test_preprocessing.py` (4), `test_upgrade_platform.py` (11) |
| **SQLite Database (`database/predictions.db`)** | Exists (`102,400` bytes) | 8 application tables + `sqlite_sequence`, WAL mode enabled, 3 migrations applied |
| **Local `.env` File** | **Not present** | `.env.example` exists; `.env` must be created for production |
| **Regional Indian Datasets (`data/raw/regional/`)** | Empty (`0` files) | Indian predictions safely disabled (`HTTP 422`) until verified CSVs are trained |
| **Regional Indian Models (`models/regional/`)** | Empty (`0` files) | `ames_iowa` is the only active trained model (`Gradient Boosting Regressor`, `v2.0.0`) |
| **Installed Core Packages** | Installed | `flask`, `sklearn`, `xgboost`, `joblib`, `pandas`, `numpy`, `pytest` |
| **Production Packages (`requirements-prod.txt`)** | **Not yet installed in `.venv`** | `waitress`: False, `gunicorn`: False, `psycopg`: False |

---

## 2. Complete Live Database Records (`database/predictions.db`)

### 2.1 `schema_migrations` (3 records)
| version | name | applied_at |
| ---: | :--- | :--- |
| 1 | `001_core_relational_tables` | `2026-12-18T05:50:53Z` |
| 2 | `002_upgrade_prediction_history_and_indexes` | `2026-12-18T05:50:53Z` |
| 3 | `003_seed_baseline_model_version` | `2026-12-18T05:50:53Z` |

### 2.2 `model_versions` (1 record)
| id | region_id | version_tag | algorithm | artifact_name | r2_score | rmse | mae | cv_r2 | is_active | trained_at |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| 1 | `ames_iowa` | `v2.0.0` | `Gradient Boosting Regressor` | `best_model.pkl` | `0.9208` | `24648.01` | `14810.03` | `0.9121` | `1` | `2026-12-17T14:52:24.014171+00:00` |

### 2.3 `locations` (2 records)
| id | formatted_address | city | state | country | latitude | longitude | region_id | source | created_at |
| ---: | :--- | :--- | :--- | :--- | ---: | ---: | :--- | :--- | :--- |
| 1 | `College Creek, Ames, IA` | `Ames` | `Iowa` | `USA` | `42.0218` | `-93.6855` | `ames_iowa` | `map` | `2026-12-18T06:07:07Z` |
| 2 | `College Creek, Ames, IA` | `Ames` | `Iowa` | `USA` | `42.0218` | `-93.6855` | `ames_iowa` | `map` | `2026-12-18T06:08:05Z` |

### 2.4 `predictions` (1 record)
| id | user_id | guest_token | location_id | model_version_id | region_id | predicted_price | formatted_price | currency_code | uncertainty_lower | uncertainty_upper | created_at |
| ---: | :--- | :--- | ---: | ---: | :--- | ---: | :--- | :--- | ---: | ---: | :--- |
| 1 | `NULL` | `a4fce0c97974b11e5fe3c686f1112851` | 1 | 1 | `ames_iowa` | `192398.46` | `$192,398` | `USD` | `167750.45` | `217046.47` | `2026-12-18T06:07:08Z` |

### 2.5 `prediction_history` (2 records)
| id | region_id | neighborhood | house_type | living_area | overall_quality | bedrooms | full_bath | half_bath | garage | basement | year_built | predicted_price | formatted_price | model_used | model_version | address_summary | prediction_id | created_at |
| ---: | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- | :--- | :--- | :--- | :--- |
| 2 | `ames_iowa` | `Blmngtn` | `2fmCon` | `1750.0` | `7` | `3` | `2` | `1` | `2` | `850.0` | `2004` | `187636.08` | `$187,636` | `Gradient Boosting Regressor` | `v1.0.0` | `NULL` *(legacy v1 row)* | `NULL` | `2026-12-17T14:35:10Z` |
| 3 | `ames_iowa` | `CollgCr` | `1Fam` | `1850.0` | `7` | `3` | `2` | `1` | `2` | `900.0` | `2005` | `192398.46` | `$192,398` | `Gradient Boosting Regressor` | `v2.0.0` | `College Creek, Ames, IA` | `1` | `2026-12-18T06:07:08Z` |

### 2.6 Empty Tables (0 records)
- `users`: `0` rows
- `properties`: `0` rows
- `feedback`: `0` rows

---

## 3. ML Model Benchmark & Dataset Records

- **Dataset:** Kaggle *House Prices: Advanced Regression Techniques* (`data/raw/train.csv`, Ames, Iowa, USA)
- **Dimensions:** `1,460` rows × `81` columns (`36` numeric, `43` categorical raw features; `0` exact duplicates; `2` train-only extreme leverage outliers removed; `1,166` train / `292` validation split)
- **Target (`SalePrice`) Statistics:** Min `$34,900` | Median `$163,000` | Mean `$180,921.20` | Max `$755,000` | Std `$79,442.50`

| Model | Val MAE | Val RMSE | Val R² | Train R² | 5-Fold CV R² | Status |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **Gradient Boosting Regressor** | **$14,810.03** | **$24,648.01** | **0.9208** | 0.9903 | **0.9121** | **Selected Active Baseline** |
| XGBoost Regressor | $14,675.76 | $24,910.25 | 0.9191 | 0.9904 | 0.9033 | Benchmarked |
| Linear Regression | $18,056.42 | $27,740.18 | 0.8997 | 0.9441 | 0.8820 | Benchmarked |
| Random Forest Regressor | $16,954.10 | $29,039.85 | 0.8901 | 0.9770 | 0.8850 | Benchmarked |
| Decision Tree Regressor | $22,164.82 | $34,700.26 | 0.8430 | 0.9422 | 0.8007 | Benchmarked |

**Top Permutation Features (Validation Set):** `OverallQual` (`33.27%`), `TotalBsmtSF` (`14.83%`), `1stFlrSF` (`14.40%`), `2ndFlrSF`, `GrLivArea`.

---

## 4. Detailed Audit Findings (Sections A–J)

### A. Features Already Working
1. **Frontend UI & Dark Mode** (`app/templates/base.html`, `app/static/css/style.css`, `app/static/js/main.js`): White & Emerald Green SaaS theme + zero-flash `localStorage` Dark Mode toggle across all 8 templates (`/`, `/predict`, `/dashboard`, `/history`, `/about`, `/login`, `/register`, `/profile`).
2. **Baseline ML Pipeline** (`src/transformers.py`, `src/data_preprocessing.py`, `src/train_model.py`, `src/evaluate_model.py`): Leakage-free `ColumnTransformer` + 5-model CV benchmark + serialized `best_model.pkl` & `preprocessing_pipeline.pkl`.
3. **Real-Time Prediction & Local XAI** (`src/predict.py`, `app/routes/prediction_routes.py`): Validated `POST /api/predict` returning formatted USD estimate, statistical ±RMSE range, 6 counterfactual local feature impacts, and out-of-distribution tail warnings.
4. **Regional Guardrails & Indian Pipeline** (`config.py`, `src/regional_pipeline.py`): Disables untrained Indian regions (`422 REGIONAL_MODEL_UNAVAILABLE`), rejects Indian coordinates on Ames model (`400`), and passes isolated Indian INR training/inference test.
5. **SQLite Migrations & Backups** (`database/migrations.py`, `database/database.py`): Preserves legacy `prediction_history` records during schema upgrades; online SQLite backup & JSON export verified.
6. **Authentication & Cross-User Isolation** (`app/services/auth_service.py`, `app/routes/auth_routes.py`, `app/security.py`): Scrypt hashing, session rotation, protected `/profile`, and `403 Forbidden` on cross-user history deletion.
7. **Location Search & Geocoding** (`app/services/location_service.py`, `app/routes/location_routes.py`, `app/static/js/location.js`): Autocomplete search, forward/reverse geocoding, and interactive Leaflet map separating user GPS view from property valuation pin.
8. **Automated Pytest Suite** (`tests/test_api.py`, `tests/test_prediction.py`, `tests/test_preprocessing.py`, `tests/test_upgrade_platform.py`): All 32 tests passing.

### B. Features Partially Working
1. **PostgreSQL / Supabase Runtime Driver** (`database/database.py`, `database/postgres_schema.sql`): DDL exists, but runtime queries still execute only via `sqlite3.connect()`.
   - *Solution:* Add a dual SQLite / `psycopg` PostgreSQL adapter honoring `DATABASE_URL`.
2. **Properties API Without Frontend UI** (`app/routes/property_routes.py`): `GET/POST /api/properties` works via API only; no UI page/widget exists and `PUT`/`DELETE` are missing.
   - *Solution:* Add Saved Properties UI in `/profile` (or `/predict`) and implement `DELETE /api/properties/<id>` with ownership checks.
3. **Regional Form Field Switching** (`app/templates/predict.html`, `app/static/js/prediction.js`): Selecting an Indian city still displays Ames fields (`CollgCr`, `Basement Area`, `Garage Type`).
   - *Solution:* Dynamically toggle Indian fields (`locality`, `land_area_sqft`, `builtup_area_sqft`, `parking`, `amenities`) when an `in_*` region is selected.
4. **Local XAI for Regional Bundles** (`src/predict.py` → `_predict_regional_bundle`): Returns `"important_factors": []`.
   - *Solution:* Add generic counterfactual ablation for regional bundles.
5. **History Page Empty State** (`app/templates/history.html`): Deleting the last row leaves an empty `<table>` header.
   - *Solution:* Toggle empty-state card when remaining `tbody tr` count reaches 0.

### C. Features Broken or Misleading
1. **Misleading `/api/health` Engine Field** (`app/routes/prediction_routes.py`, line 45): Reports `"database_engine": "postgresql"` whenever `DATABASE_URL` is non-empty even though SQLite is still executing.
   - *Solution:* Return the actual active DB driver from `database/database.py` and wire real PostgreSQL execution.
2. **Multi-Worker `SECRET_KEY` Fallback** (`config.py`, line 194): Falls back to per-process `secrets.token_hex(32)`, breaking sessions/CSRF across multi-worker Gunicorn if `SECRET_KEY` is omitted from `.env`.
   - *Solution:* Fail fast in `ProductionConfig` if `SECRET_KEY` is missing or placeholder.

### D. Missing Features
1. **Dashboard Model Version & Feedback Widgets** (`app/templates/dashboard.html`, `app/services/analytics_service.py`): `model_versions` and `feedback` tables are not yet visualized on `/dashboard`.
2. **Authorized Indian Regional Datasets** (`data/raw/regional/`): Empty until legally usable CSVs for Salem, Chennai, or Coimbatore are supplied.
3. **Installed Production Packages**: `waitress`, `gunicorn`, and `psycopg` are not installed in `.venv` yet.

### E. Database Integration Requirements
- **Files:** `database/database.py`, `database/migrations.py`, `database/postgres_schema.sql`
- **Issue:** Legacy `prediction_history` row `id=2` has `prediction_id=NULL` (not backfilled into `predictions`), and there is no automated SQLite → PostgreSQL loader script.
- **Solution:** Add a `database/migrate_to_postgres.py` importer and backfill legacy `prediction_history` rows cleanly.

### F. Location & GPS Problems
- **Files:** `app/static/js/location.js`, `app/services/location_service.py`
- **Issues:**
  1. Typing manually into `#loc_latitude`/`#loc_longitude` does not move the Leaflet pin.
  2. `#loc_formatted_address` is `readonly`, blocking manual address edits.
  3. No server-side TTL cache in `location_service.py` to respect OpenStreetMap Nominatim's 1 req/sec policy.
  4. Browser GPS requires HTTPS on non-localhost origins.
- **Solution:** Bind `change` listeners on lat/lng fields to update the marker, add a server-side TTL cache for Nominatim responses, and allow editable street address text.

### G. ML Model Limitations
- **Files:** `src/train_model.py`, `src/predict.py`, `models/model_metadata.json`
- **Issues:**
  1. Homoscedastic uncertainty band (`±1 * val_rmse` = `$24,648` for every price tier).
  2. `best_model.pkl` and `preprocessing_pipeline.pkl` are stored separately; `train_model.py` does not write `"model_version"` or call `register_model_version()`.
  3. Ames historical window (`2006–2010`) requires clamping newer construction years (`> 2010`) to age `0`.
- **Solution:** Add log-space heteroscedastic/quantile intervals, write atomic versioned pipeline bundles, and auto-register versions during `train_model.py`.

### H. API Integration Requirements
- **Files:** `app/routes/property_routes.py`, `app/routes/prediction_routes.py`, `app/__init__.py`
- **Issues:** No `/api/docs` OpenAPI schema, no `offset`/`region_id` filtering on `GET /api/history`, and `POST /api/properties` lacks auth/delete endpoints.
- **Solution:** Add pagination/filters to `/api/history`, add `DELETE /api/properties/<id>`, and expose `/api/docs`.

### I. Security Issues
- **Files:** `app/__init__.py`, `app/security.py`, `config.py`, `app/static/js/prediction.js`, `app/templates/history.html`
- **Issues:**
  1. `X-Forwarded-For` trusted unconditionally for rate limiting (spoofable without Werkzeug `ProxyFix`).
  2. In-memory rate limiter is per-process (not shared across multiple Gunicorn workers).
  3. Missing `Content-Security-Policy` (CSP) and `Strict-Transport-Security` (HSTS) headers.
  4. State-changing JSON endpoints (`/api/predict`, `/api/history/<id>`, `/api/properties`, `/api/feedback`) do not yet validate `X-CSRF-Token`.
  5. Random `SECRET_KEY` fallback in `ProductionConfig`.
- **Solution:** Add `ProxyFix`, fail-fast `SECRET_KEY` in production, emit CSP & HSTS (when HTTPS), and send/verify `X-CSRF-Token` on authenticated browser API calls.

### J. Deployment Requirements
- **Files:** `wsgi.py`, `Dockerfile`, `Procfile`, `requirements-prod.txt`, `.env.example`, `DEPLOYMENT.md`
- **Issues:** Local `.env` not created; `waitress`/`psycopg` not installed in `.venv`; Docker build not yet executed locally.
- **Solution:** Create `.env` from `.env.example`, install `waitress` for Windows WSGI smoke testing (`waitress-serve --port=8000 wsgi:app`), and validate `ProductionConfig`.

---

## 5. Complete Test Suite Execution Record (`32 / 32 PASSED`)

- `tests/test_api.py` (6/6 passed): HTML routes + `#themeToggle`, `/api/health`, `/api/model-info`, `/api/analytics`, `/api/predict` + `/api/history` lifecycle, invalid payload (`400`), non-JSON (`400`).
- `tests/test_prediction.py` (11/11 passed): Artifact loading & accuracy threshold, reasonable USD output, quality/area monotonicity, optional field defaults, 7 parameterized invalid input checks.
- `tests/test_preprocessing.py` (4/4 passed): Raw schema (`1460 x 81`), missing dataset instructions, inspection metrics, leakage-free train/val preprocessing.
- `tests/test_upgrade_platform.py` (11/11 passed): Legacy SQLite migration & backup preservation, auth registration/login/profile/cross-user `403` isolation, location search & forward/reverse geocoding, Ames rejection of Indian coordinates, 4 untrained Indian regions returning `422`, isolated regional INR training & inference, properties + feedback + XAI + monitoring warnings, and `429` rate limiting.

---

## 6. Prioritized Implementation Roadmap

| Priority | Phase | Scope | Target Files |
| :--- | :--- | :--- | :--- |
| **P0** | Security & Config Hardening | Fail-fast `SECRET_KEY`, `ProxyFix`, HSTS/CSP headers, `X-CSRF-Token` for API fetches | `config.py`, `app/__init__.py`, `app/security.py`, `base.html`, `prediction.js`, `history.html` |
| **P0** | Real PostgreSQL / SQLite Dual Engine | Wire real `psycopg` execution for `DATABASE_URL`, fix `/api/health` engine check, add Postgres migration script | `database/database.py`, `app/routes/prediction_routes.py`, `database/migrate_to_postgres.py` |
| **P1** | ML Uncertainty, Versioning & Regional XAI | Heteroscedastic log-space/quantile intervals, versioned bundle registration in `train_model.py`, regional local XAI | `src/train_model.py`, `src/predict.py` |
| **P1** | Location & Regional Form UX | Sync manual lat/lng with Leaflet pin, Nominatim TTL cache, dynamic Indian form fields | `app/static/js/location.js`, `app/services/location_service.py`, `predict.html`, `prediction.js` |
| **P2** | Properties UI, Dashboard Monitoring & History Polish | Connect `/api/properties` UI + `DELETE`, add `model_versions`/`feedback` panels to `/dashboard`, fix `/history` empty state | `app/routes/property_routes.py`, `dashboard.html`, `profile.html`, `history.html` |
| **P2** | Production WSGI & Regression Tests | Install & test `waitress` against `wsgi:app`, add Pytest coverage for all new fixes | `requirements-prod.txt`, `tests/test_upgrade_platform.py` |
