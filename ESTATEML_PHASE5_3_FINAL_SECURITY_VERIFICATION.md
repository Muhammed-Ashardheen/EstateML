# EstateML — Phase 5.3 Final Security Verification

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Verification Scope:** Phase 5.1 and Phase 5.2 implementations
**Date:** 2026-12-21
**Mode:** Primarily read-only
**Overall Verdict:** **BLOCKED**

## 1. Executive Summary

Phase 5.1 and 5.2 implementations include substantial security improvements. Complete SQLite and live PostgreSQL test suites pass.

However, final verification identified unresolved items:

1. External location and prediction values still contain HTML-string interpolation paths after the initial autocomplete fix.
2. The dashboard trend chart keeps USD and INR datasets on a shared raw numeric axis.
3. Redis multi-worker behavior could not be executed because no Redis server, redis-cli, or Docker runtime was available.
4. The CI dependency script audits `requirements.txt`, but not production-only `requirements-prod.txt`; production dependencies were audited manually and passed.

No production database writes, migrations, artifact changes, or source fixes were performed during this verification.

## 2. Verification Matrix

| Area | Result |
|---|---|
| Guest history exact-token isolation | PASS |
| Legacy NULL-token isolation | PASS |
| Location autocomplete DOM rendering | PASS |
| All external location rendering | NOT VERIFIED / residual risk |
| JSON logout CSRF/origin | PASS |
| USD/INR API separation | PASS |
| Profile/dashboard currency labels | PARTIAL |
| Redis configuration/fail-closed code | PASS |
| Redis multi-worker runtime | NOT VERIFIED |
| Migration readiness command | PASS |
| Production startup migration guard | PASS |
| CI workflow presence | PASS |
| Python 3.13 compatibility | PASS |
| Requirements base audit | PASS |
| Requirements production audit | PASS |
| SQLite suite | PASS |
| Live `estateml_test` suite | PASS |
| Production database preservation | PASS |

## 3. Guest History Isolation

**Status:** PASS

Evidence:

- Guest history SQL now requires `guest_token = ?` and no longer includes `guest_token IS NULL`.
- Guest deletion requires a non-NULL exact session-token match.
- Legacy NULL-token rows remain preserved by the database and are not assigned a new owner.
- The test suite includes two guest sessions and legacy-row coverage.
- The dual-backend SQLite/PostgreSQL regression passes.

This finding is functionally remediated for guest API and server-rendered history paths.

## 4. Safe DOM Rendering

### Verified Safe Paths

- Location autocomplete is built with `replaceChildren()`, `createElement()`, and `textContent`.
- Resolved location text in the result card is appended with `textContent`/text nodes.
- Location status strings use `textContent`.

### Residual Risk

**Status:** NOT VERIFIED / BLOCKED for complete F2 closure

The following external or user-derived values are still interpolated into `innerHTML` strings:

1. `placePropertyMarker()` calls `bindPopup` with external location title text:
   - `app/static/js/location.js`
   - The title is inserted into a Leaflet popup HTML template.

2. Prediction warning and factor rendering:
   - `app/static/js/prediction.js`
   - Monitoring warning strings, factors, factor values and summary values are mapped into HTML strings.

3. Indian locality/property summaries:
   - `resSummaryGrid.innerHTML` receives `inputs.locality` and `inputs.property_type`.
   - These values originate from user/API payloads and can contain markup unless escaped or rendered by DOM APIs.

The source-level location test is not sufficient; it checks only autocomplete and result location strings. It does not verify Leaflet popup or prediction summary/factor rendering.

**Required closure before declaration:** Replace all untrusted `innerHTML`/HTML-template paths with text nodes or a trusted escaping/DOM API strategy and add browser or DOM-level injection tests.

## 5. JSON Logout CSRF and Trusted-Origin Enforcement

**Status:** PASS

Evidence:

- `/api/auth/logout` is decorated with `@require_api_csrf`.
- Missing authenticated CSRF header returns `403`.
- Invalid origin returns `403`.
- Valid session-bound CSRF header succeeds.
- HTML logout retains its existing form-CSRF validation.

Test coverage passes in SQLite and dual-backend suites.

## 6. USD/INR Analytics

### API Separation

**Status:** PASS

The analytics response includes:

- `by_currency`
- Separate `USD` and `INR` average/minimum/maximum values
- Separate currency trend lists
- `mixed_currency`
- `currency_codes`

Raw mixed aggregates are neutralized (`0.0`) for mixed-currency histories.

### Dashboard/Profile

**Status:** PARTIAL

- Profile templates display separate USD and INR average/range cards.
- Dashboard templates display separate USD and INR average/range cards.
- The dashboard trend chart creates separate USD and INR datasets.
- However, both datasets remain on the same raw numeric y-axis. This visually combines incompatible magnitudes even though the series are labeled separately.

No exchange-rate conversion was introduced.

**Recommended verification closure:** Add separate chart axes or separate chart panels, and add an explicit test asserting no mixed-series raw y-axis combination.

## 7. Redis Multi-Worker and Fail-Closed Behavior

### Source and Unit Evidence

**Status:** PASS for implementation/configuration; NOT VERIFIED for real multi-worker runtime

Evidence:

- `SharedRedisRateLimiter` uses a Redis atomic Lua sliding-window operation.
- Redis URL and backend are explicit.
- Redis evaluation exceptions return deny/retry behavior.
- No memory fallback exists in the Redis class.
- Production startup rejects `RATE_LIMIT_BACKEND=memory`.
- Test coverage verifies Redis fail-closed behavior with a disposable fake client.

### Runtime Verification

No Redis server, `redis-server`, `redis-cli`, or Docker runtime is available in the verification environment.

Therefore:

- Redis synchronization across two real application workers is **NOT VERIFIED**.
- Redis TLS/authentication behavior is **NOT VERIFIED**.
- Redis timeout/reconnect behavior at process level is **NOT VERIFIED**.

This is a deployment/environment gap, not a source-failure conclusion.

## 8. Dependency Audit and Lock Consistency

**Status:** PASS for known advisories; PARTIAL for CI scope

### Requirements

- `requirements.txt`: pytest upgraded to `>=9.0.3,<10.0.0`
- Redis client: `redis>=6.0.0,<7.0.0`
- `requirements-prod.txt`: includes production Gunicorn/Waitress/PostgreSQL dependencies
- `requirements-lock.txt`: exact freeze from Python 3.13 environment

Key locked versions:

- Python environment: 3.13
- pytest: `9.2.0`
- redis: `6.4.0`
- Flask: `3.1.3`
- psycopg: `3.3.10`

### Vulnerability Audit

- `requirements.txt`: no known vulnerabilities.
- `requirements-prod.txt`: no known vulnerabilities.
- `requirements-lock.txt`: the same active environment audit scope is clean.

### CI Gap

The CI script currently audits `requirements.txt` only. `requirements-prod.txt` should be included in the repeatable check when CI scope is finalized.

The lock file is a freeze of the current environment and includes audit/tool packages that may not be runtime-only requirements. It should be documented as a deployment review artifact or separate dev/prod lock if strict reproducibility is required.

## 9. Migration Command and Startup

**Status:** PASS

Evidence:

- `database/manage_migrations.py` supports `--check` and `--apply`.
- `verify_schema_ready()` performs read-only migration-state queries.
- Explicit SQLite check/apply/check behavior passed.
- The migration CLI prefers an explicit `--database-path` over `.env` production `DATABASE_URL`.
- Production startup no longer applies migrations automatically.
- Production startup fails when migrations are pending.
- Tests cover pending migration state and explicit readiness.

No migration or production database write was executed during verification.

## 10. Deployment Documentation

**Status:** PASS

The deployment guide documents:

- Redis production settings
- Shared rate limiter behavior
- Redis/TLS URL format
- Explicit migration command
- Pending-migration startup blocking
- Backup guidance

One remaining operational requirement is a real Redis service and multi-worker smoke test.

## 11. CI Workflow and Python 3.13

**Status:** PASS with scope enhancement recommendation

Evidence:

- CI workflow uses Python `3.13`.
- Workflow installs `requirements.txt` and `pip-audit`.
- Weekly, push and pull-request triggers are configured.
- Repeatable `scripts/dependency_security_check.py` command exists.

Production dependency audit scope should be added to the CI script/workflow.

## 12. Test Results

### Complete SQLite/Non-Live Suite

**Result:** `109 passed, 9 deselected, 0 failed`

### Complete Live PostgreSQL `estateml_test` Suite

**Result:** `9 passed, 109 deselected, 0 failed`

Test database cleanup:

- Test predictions: `0`
- Test history: `0`
- Test model versions: `3`
- Test locations: `0`
- Test users: `0`

No production test writes were performed.

## 13. Database, Model and Artifact Preservation

### Production PostgreSQL

Read-only counts:

- Predictions: `1`
- Prediction history: `2`
- Model versions: `3`
- Users: `0`
- Locations: `2`
- Schema migrations: `4`

Migration 4 remains recorded; no production records were changed.

### Artifact Checksums

- Ames model: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- Ames preprocessing: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- Ames metadata: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`
- Indian model: `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005`
- Indian preprocessing: `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe`
- Indian metadata: `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96`
- SQLite database: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921`

No artifact was retrained or overwritten.

## 14. Unresolved Risks

1. **Safe DOM completion:** remove remaining `innerHTML`/HTML interpolation for external location, locality, factor and summary values.
2. **Mixed-currency chart:** use separate axes/panels rather than a shared raw y-axis.
3. **Redis runtime:** perform a real Redis multi-worker smoke test.
4. **Redis operations:** verify TLS, authentication, timeout, eviction and availability alerting in deployment.
5. **Future migrations:** replace the migration readiness hardcoded version set with a configurable latest-migration policy if migration count grows beyond 4.
6. **CI dependency scope:** audit both base and production requirements.

## 15. Production-Readiness Status

**BLOCKED**

The application is robust under the automated suites and base/production dependency audits are clean. Production readiness remains blocked until:

- all external/location/prediction HTML-string paths are verified safe,
- mixed-currency charts are separated safely,
- and Redis is smoke-tested across multiple real workers.

## 16. Final Verdict

**BLOCKED**
