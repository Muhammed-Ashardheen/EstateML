# EstateML

**Intelligent Real Estate Price Prediction Platform**

EstateML is an existing Flask application for estimating residential property prices with region-specific machine-learning models. It supports the Ames, Iowa market in USD and a trained Indian listing-price model in INR. The application also provides location search, prediction explanations, user and guest history, analytics, and SQLite/PostgreSQL persistence.

> **Release status:** The latest SQLite, live `estateml_test` PostgreSQL, and Playwright browser suites have run successfully where recorded. Production readiness is not established. Real Redis TLS/authentication and multi-worker behavior remain unverified. See [ESTATEML_FINAL_RELEASE_REPORT.md](./ESTATEML_FINAL_RELEASE_REPORT.md).

## Objectives

- Provide estimates only for markets covered by the corresponding trained model.
- Keep regional model routing and currencies explicit; never apply Ames prices to Indian properties.
- Preserve prediction history with user/guest isolation and persistent database records.
- Present model context, uncertainty, warnings, and limitations alongside each estimate.

## Features

- Flask web application with the restored white/emerald design, responsive templates, and light/dark theme.
- Ames and Indian prediction workflows with input validation and regional routing.
- Location search/geocoding using OpenStreetMap Nominatim when enabled and local reference entries.
- Prediction history, feedback, analytics, and model information endpoints.
- Per-prediction explanation/monitoring details and model-specific caveats.
- SQLite or PostgreSQL persistence using the project's raw SQL/`psycopg` database layer; **SQLAlchemy is not used**.
- Security controls for sessions, CSRF, trusted origins, guest/user data isolation, safe DOM rendering, and API rate limiting.

## Architecture and technology

| Layer | Technologies |
|---|---|
| Web application | Python, Flask, Jinja templates, application factory and route blueprints |
| Machine learning | scikit-learn, XGBoost, pandas, NumPy, joblib |
| Data storage | SQLite for local use; PostgreSQL through psycopg v3; raw SQL migrations |
| Frontend | Bootstrap 5, Bootstrap Icons, Chart.js, Leaflet |
| Location services | OpenStreetMap Nominatim plus application reference data |
| Shared production rate limits | Redis backend; production startup rejects the process-local memory backend |

Typical request flow:

```text
Browser
  -> Flask routes and services
  -> regional prediction dispatcher
  -> saved preprocessing/model artifacts
  -> SQLite or PostgreSQL persistence
  -> API response and dashboard/history views
```

## Models, datasets, and evaluation

These are statistical estimates for the documented datasets, not appraisals or guaranteed sale prices. Metrics below are taken from the project's model metadata and training reports.

### Ames, Iowa, USA

- Dataset: Kaggle *House Prices: Advanced Regression Techniques*, 1,460 records and 81 columns.
- Active model: Gradient Boosting Regressor, version `v2.0.0`.
- Validation: R² **0.9208**, RMSE **$24,648.01**, MAE **$14,810.03**.
- Five-fold cross-validation mean R²: **0.9121**.
- Price outputs and Ames history are denominated in **USD**.

The reported validation metrics describe this historical Ames dataset; they should not be interpreted as current-market accuracy or as applicable to other regions.

### India

- Active model: HistGradientBoostingRegressor, version `v1.0.0`, using the validated enriched feature pipeline.
- Data sources: *Housing Prices in Metropolitan Areas of India* and *Bengaluru House price data*, both recorded as CC0 in the training metadata.
- The training report records 19,698 rows in the combined Chennai and other-city dataset, split by property clusters into 14,133 training, 2,962 validation, and 2,603 held-out test rows.
- Held-out test metrics: R² **0.742**, MAE **₹2,478,693**, RMSE **₹5,902,641**, median absolute error **₹1,010,858**, MAPE **20.4%**.

The Indian dataset contains **asking/listing prices, not registered sale deeds**. It represents apartments and Bengaluru independent houses. The returned empirical 80% interval is not a calibrated probabilistic guarantee. Unseen localities are flagged; Kolkata is marked low confidence because it is underrepresented.

### Dataset preparation

The Indian preparation pipeline standardizes prices to exact INR and area to square feet, removes target-derived/leakage fields, and treats source placeholders as missing rather than as observed property values. Repeated floor-plan/property clusters are kept within a single train, validation, or test split; preprocessing is fitted on training data. The held-out test split is used for final evaluation, not model selection. Detailed source, cleaning, and split evidence is in the [Step 3.3 report](./ESTATEML_STEP3_3_INDIAN_MODEL_TRAINING_REPORT.md).

The Ames workflow uses the Kaggle Ames training dataset and the project's preprocessing/feature-transformation code. The reported Ames validation/CV results and Indian held-out-test results come from different datasets and evaluation splits, so they are not directly comparable.

### Indian routing

| City/region | Model region | Status |
|---|---|---|
| Chennai | `in_tn_chennai` | Supported |
| Bengaluru, Mumbai, Delhi, Hyderabad, Kolkata | `in_other` | Supported; Kolkata is low confidence |
| Salem, Coimbatore | — | Unsupported; prediction returns HTTP 422 |

The Indian feature schema includes city, locality, property type, built-up area, bedrooms, bathrooms, balconies, parking, resale status, and amenities. Required/optional fields and valid ranges are enforced by the model helper and server-side validation.

## Prediction workflows and currency

1. Select the Ames region or a supported Indian city/model region.
2. Enter the property details required for that model. The frontend shows region-appropriate fields.
3. Submit the prediction through `POST /api/predict`; the server validates the region and input schema before inference.
4. Review the price, currency, model/version information, explanation/monitoring details, warnings, uncertainty interval, and disclaimer.
5. Prediction persistence and history follow the existing guest-token or authenticated-user ownership rules.

Ames responses and analytics use **USD**. Indian responses and analytics use **INR**, including Indian digit grouping. The dashboard keeps USD and INR trends and summaries separate; it does not combine raw amounts or apply an exchange rate.

## Main pages and API

HTML pages:

- `/` — home
- `/predict` — prediction form
- `/dashboard` — model and prediction analytics
- `/history` — current user's or guest session's history
- `/about` — project information

Selected API routes:

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/api/health` | Application, database, and model readiness |
| `GET` | `/api/model-info` | Model metadata and regional catalog |
| `POST` | `/api/predict` | Validated Ames or Indian prediction |
| `GET` | `/api/history` | Current owner's prediction history |
| `DELETE` | `/api/history/<id>` | Delete an owned history record |
| `GET` | `/api/analytics` | Dataset and currency-separated history analytics |
| `GET` | `/api/locations/regions` | Regional catalog and readiness |
| `GET` | `/api/locations/search?q=...` | Location search |
| `POST` | `/api/locations/geocode` | Forward or reverse geocoding |
| `GET`, `POST` | `/api/properties` | Property records |
| `POST` | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | JSON authentication endpoints |

State-changing browser/API requests are subject to the application's CSRF and trusted-origin protections. Refer to the route implementation for the complete request and response schemas.

## Windows installation and local setup

From PowerShell at the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Review `.env` for local settings. Generate a strong secret key when needed:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Do not commit `.env` or paste secret values into source code, documentation, tickets, or logs. `.env.example` contains placeholders only.

## Environment configuration

`.env.example` is the configuration template. Important settings include:

| Setting | Local use | Production requirement |
|---|---|---|
| `FLASK_ENV` | `development` | `production` |
| `FLASK_DEBUG` | `false` recommended | Must be `false` |
| `SECRET_KEY` | Set a non-placeholder value | Strong random value from a secret manager |
| `DATABASE_PATH` | SQLite file path; defaults under `database/` | Use the approved database target |
| `DATABASE_URL` | Optional PostgreSQL connection | Set securely to the intended PostgreSQL database |
| `RATE_LIMIT_BACKEND` | `memory` is allowed for development/tests | `redis` is required |
| `REDIS_URL` | Only if using Redis locally | Authenticated TLS URL (`rediss://...`) recommended |
| `SESSION_COOKIE_SECURE` | `false` only for local plain HTTP | `true` behind HTTPS |
| `CORS_ALLOWED_ORIGINS` | Local origins | Explicit trusted application origins |
| `GEOCODING_ENABLE_LIVE` | Enable/disable live Nominatim requests | Respect the provider's usage policy and configure a responsible User-Agent |

Keep actual credentials in environment variables or a deployment secret manager. Never use a production Redis endpoint for integration tests.

## Database setup

### SQLite

SQLite is the default local backend. In development/testing, the application initializes its local database using the existing migrations. The default database path is configured in `config.py` and can be overridden with `DATABASE_PATH`.

### PostgreSQL

The application supports PostgreSQL through psycopg v3 and the existing raw SQL adapter/migration system. Install the production dependencies with `requirements-prod.txt`, provision a database, and set `DATABASE_URL` securely. The PostgreSQL schema and migrations are maintained in `database/`.

Production does **not** apply migrations on normal application startup. Check readiness and apply migrations only through the explicit migration manager, with approval and a verified backup:

```powershell
.\.venv\Scripts\python.exe -m database.manage_migrations --check
# Only for an approved target and change:
.\.venv\Scripts\python.exe -m database.manage_migrations --apply
```

Do not point test commands at production. Live PostgreSQL tests use `TEST_POSTGRES_URL` and are guarded to require the database name `estateml_test`; they may create and clean test records. The latest recorded production migration report says migration 004 registered the two Indian model versions. Verify the target's current readiness before any later deployment or migration.

## Run the application

For local development:

```powershell
.\.venv\Scripts\python.exe run.py
```

Open `http://127.0.0.1:5000`. The local entrypoint uses the development configuration unless `FLASK_ENV` selects production. Do not use the Flask development server in production. Production WSGI, HTTPS, backup, database, and Redis guidance is in [DEPLOYMENT.md](./DEPLOYMENT.md).

## Tests and verification

### SQLite/non-live regression suite

```powershell
.\.venv\Scripts\python.exe -m pytest -k "not postgresql_live and not live_postgres" --tb=short -v
```

Latest post-restoration report: **112 passed, 3 skipped, 9 deselected**. Redis-service-dependent cases are skipped when no approved disposable Redis endpoint is configured.

### Live PostgreSQL tests

Set `TEST_POSTGRES_URL` through a protected test environment to a disposable database named exactly `estateml_test`, then run:

```powershell
.\.venv\Scripts\python.exe -m pytest -k "postgresql_live or live_postgres" --tb=short -v
```

The latest recorded live suite result is **9 passed** against `estateml_test`. Never set this variable to a production database.

### Redis integration tests

`tests/test_redis_integration.py` is opt-in via `ESTATEML_REDIS_TEST_URL` and only accepts a disposable Redis database number `14` or `15`. It covers configured connectivity, shared state between limiter instances, and fail-closed behavior. Real Redis TLS/authentication and multi-worker runtime verification have **not** yet been completed.

### Playwright browser tests

The persistent browser suite is configured by `playwright.config.js` and `package.json`. The project-declared Playwright package and Chromium runtime can be installed locally, then run against an isolated application:

```powershell
npm install
npx playwright install chromium
$env:ESTATEML_BROWSER_BASE_URL = "http://127.0.0.1:5000"
npm run test:browser
```

The latest local run completed **3 browser injection tests passed** against an isolated SQLite application. Do not run browser or prediction tests against production.

## Project structure

```text
EstateML/
├── app/
│   ├── routes/                 # Page, prediction, auth, analytics, location, property routes
│   ├── services/               # Prediction, auth, location, analytics services
│   ├── static/                 # CSS, JavaScript, and image assets
│   └── templates/              # Home, prediction, dashboard, history, auth, About pages
├── config.py                   # Region catalog and environment configuration
├── database/
│   ├── connection.py           # SQLite/PostgreSQL adapter
│   ├── database.py             # Persistence and database operations
│   ├── migrations.py           # Raw SQL migration implementation
│   ├── manage_migrations.py    # Explicit migration CLI
│   └── postgres_schema.sql     # PostgreSQL schema
├── data/
│   ├── raw/                    # Source datasets
│   └── processed/              # Prepared datasets
├── models/
│   ├── best_model.pkl          # Ames model
│   ├── preprocessing_pipeline.pkl
│   └── indian/                 # Indian v1.0.0 model, pipeline, metadata
├── reports/                    # Evaluation outputs
├── scripts/                    # Dependency/security utilities
├── src/                        # Data preparation, training, inference, Indian helper
├── tests/                      # Unit, API, database, Redis, and browser tests
├── .env.example                # Safe configuration template
├── run.py                      # Local development entrypoint
├── wsgi.py                     # WSGI entrypoint
├── requirements.txt
├── requirements-prod.txt
└── requirements-lock.txt
```

Training scripts are for model-development workflows, not required to run the application. Do not retrain or overwrite the checked-in model artifacts without an approved data, evaluation, backup, and release process.

## Security features and limitations

Implemented controls documented by the project reports include:

- Scrypt password hashing, session protection, CSRF checks, and trusted-origin enforcement.
- User-specific and exact guest-token history ownership; legacy guest rows with NULL tokens remain inaccessible.
- Safe DOM rendering for external/API-derived location and prediction text.
- Secure production cookies and security headers; production secrets are validated at startup.
- Shared Redis rate limiting in production, with fail-closed behavior and no silent memory fallback.
- Production startup performs schema readiness checks and refuses pending migrations rather than applying them.
- Dependency security checks audit both `requirements.txt` and `requirements-prod.txt` in Python 3.13 CI.

The latest documented dependency audit found no known vulnerabilities at the time it ran; repeat the CI audit before a new release because advisory databases change.

**Outstanding verification:** Real Redis authentication/TLS, multi-worker sharing, and timeout/recovery behavior have not been tested against a live disposable Redis service. The Playwright DOM injection suite has now run successfully against a local isolated application, but Redis runtime verification and final production infrastructure review remain required before public deployment.

## Screenshots

Screenshots are intentionally placeholders; no unverified or illustrative product screenshots are presented as captured evidence.

| Page | Screenshot |
|---|---|
| Homepage | **Placeholder — capture from an approved local/test environment** |
| Ames prediction | **Placeholder — capture after browser verification** |
| Indian prediction | **Placeholder — capture after browser verification** |
| Dashboard and currency-separated charts | **Placeholder — capture after browser verification** |
| Property history | **Placeholder — capture after browser verification** |

## Future improvements

- Complete disposable Redis TLS/authentication and multi-worker runtime testing.
- Extend the Playwright suite to cover the remaining desktop/mobile page flows and authentication behavior.
- Add appropriately licensed transaction-price data and independently evaluated regional models for currently unsupported markets.
- Assess calibration and ongoing performance monitoring as new, authorized data becomes available.
- Repeat dependency and release checks as supported runtimes and dependencies change.

## Reports and deployment documentation

- [Production deployment guide](./DEPLOYMENT.md)
- [Step 3.3 Indian model training and evaluation](./ESTATEML_STEP3_3_INDIAN_MODEL_TRAINING_REPORT.md)
- [Step 3.4 Indian model integration](./ESTATEML_STEP3_4_MODEL_INTEGRATION_REPORT.md)
- [Step 3.4 production migration](./ESTATEML_STEP3_4_PRODUCTION_MIGRATION_REPORT.md)
- [Phase 5.6 final verification](./ESTATEML_PHASE5_6_FINAL_VERIFICATION_REPORT.md)
- [UI restoration report](./ESTATEML_UI_RESTORATION_REPORT.md)
- [Final release verification](./ESTATEML_FINAL_RELEASE_REPORT.md)
