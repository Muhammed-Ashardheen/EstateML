# EstateML Pre-Deployment Verification — Stage 1

## Overall verdict: BLOCKED

The application passed isolated SQLite startup, requested page checks, supported Ames and Indian prediction checks, currency-separated analytics checks, browser smoke checks, and the non-live SQLite regression suite. Release verification remains blocked: a development startup initially resolved to the production database, so production-data preservation cannot be confirmed; the project Playwright runner, disposable Redis service, and live `estateml_test` PostgreSQL suite were unavailable.

No application source, configuration, migration, model, or dataset files were changed for this audit. The requested report is the only workspace file created.

## Results

| Check | Result | Evidence |
|---|---|---|
| Workspace, structure, and prior reports | PASS | Reviewed the current project structure and the Phase 5.6, final release, and UI restoration reports before testing. |
| Safe local startup and health | PASS | A second local run used an isolated temporary SQLite database. `/api/health` returned healthy, with model and database ready and engine `sqlite`. The server was stopped after checks. |
| Development startup database isolation | FAIL | The first startup resolved `DATABASE_URL` from `.env` to the PostgreSQL database named `estateml` while the application was in development mode. Source inspection showed development startup calls `init_db()` and the migration runner. The process was stopped; no prediction POSTs were made through it. |
| Requested pages | PASS | `/`, `/predict`, `/dashboard`, `/history`, `/about`, `/login`, and `/register` each returned HTTP 200 in the isolated local environment. |
| Desktop/mobile smoke checks | PASS | Browser automation checked all seven pages at 1440×900 and 390×844: all returned 200, no horizontal overflow was detected, and the mobile navigation toggle was visible. |
| Ames and Indian predictions | PASS | Isolated local API checks returned 201 for Ames/USD, Chennai/INR, and Bengaluru/INR (`in_other`). Browser form submission also displayed the Ames estimate in USD and a Chennai estimate in INR with the empirical interval. No production prediction requests were made. |
| Currency-separated analytics | PASS | The analytics API reported separate USD and INR data (`mixed_currency=true`). The dashboard rendered separate USD/INR KPIs and trend canvases (`historyTrendUsdChart`, `historyTrendInrChart`); Chart.js loaded, with no browser page or console errors during this dashboard check. |
| Authentication, guest isolation, CSRF, and DOM-security regressions | PASS | Covered by the non-live regression suite below. This was suite-level verification, not a separate manual exploit test. |
| Complete non-live SQLite regression suite | PASS | `112 passed, 3 skipped, 9 deselected` in 23.31 seconds. Live PostgreSQL selectors were excluded. |
| Project Playwright test runner | BLOCKED | The integrated browser smoke check ran, but `node_modules/@playwright/test` and the local Playwright CLI were absent. No package was installed. |
| Redis test service | BLOCKED | `ESTATEML_REDIS_TEST_URL` was not configured and no local listener was present on port 6379. No Redis connection was attempted. |
| Live PostgreSQL suite against `estateml_test` | BLOCKED | `TEST_POSTGRES_URL` was not configured. No PostgreSQL test suite was run. |
| Model, dataset, and local SQLite file preservation | PASS | SHA-256 and size comparison against the pre-check manifest matched all 30 files across `models/`, `data/`, and `database/predictions.db`; 0 changed and 0 missing. |
| Production database preservation | BLOCKED | See the production-target incident below. This audit cannot establish that production schema/data were untouched. |

## Production-target startup incident

The initial local development startup resolved to the production PostgreSQL database `estateml`. Its health response identified the engine as PostgreSQL. The application startup path calls database initialization and migrations in development mode. Although only GET requests were sent to that process and no prediction POSTs were made, startup could have performed schema work; therefore this report does **not** claim production data or schema remained untouched.

During investigation, a read-only query observed migration versions 1–4 and these table counts: predictions 5, prediction history 6, model versions 3, users 1, locations 3, and schema migrations 4. A prior Phase 5.6 report contains different counts for some of these tables (including predictions, prediction history, users, and locations). The cause and timing of those differences are unknown. No further production access was made, and this report does not attribute the differences to this audit.

The safe second startup used a non-empty environment sentinel so dotenv could not replace the database setting, plus an explicit temporary SQLite path. All subsequent local predictions and browser checks used that isolated database.

## Notes and limitations

- One browser request for `/favicon.ico` returned HTTP 404; the requested application pages and workflows remained operational.
- Redis authentication/TLS, rate-limit sharing across workers, and fail-closed runtime behavior were not verified.
- The project’s Playwright suite was not run; manual browser smoke checks are not a substitute for that suite.
- Live PostgreSQL behavior against `estateml_test` remains unverified in this Stage 1 run.
- No dependency installation, infrastructure provisioning, database migration command, model training, or artifact replacement was performed.

## Release recommendation

Do not treat this Stage 1 run as deployment approval. First resolve and verify the development database-target configuration so normal local startup cannot point at production. Then repeat the production-preservation check under an approved, read-only procedure and run the missing Playwright, disposable Redis, and `estateml_test` PostgreSQL checks when their dependencies are explicitly available.
