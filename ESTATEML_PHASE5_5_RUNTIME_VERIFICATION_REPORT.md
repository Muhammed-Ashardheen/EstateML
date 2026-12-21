# EstateML — Phase 5.5 Runtime Security Verification Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Verification Scope:** Browser, Redis, release configuration and regression suites
**Date:** 2026-12-21
**Overall Verdict:** **BLOCKED**

## 1. Executive Summary

Phase 5.5 established the following runtime evidence:

- Integrated browser automation was available and successfully exercised malicious DOM values.
- Leaflet popups, autocomplete, Ames and Indian prediction result surfaces rendered malicious strings as text.
- Complete SQLite suite: `111 passed, 9 deselected`.
- Complete live PostgreSQL `estateml_test` suite: `9 passed, 111 deselected`.
- Base and production dependency audits found no known vulnerabilities.
- Production migration startup remains explicitly controlled.
- Redis multi-worker runtime verification remains **NOT VERIFIED** because no Redis server, Redis executable or Docker runtime is available and port `6379` is closed.

No production records or migrations were changed.

## 2. Browser Verification

### Browser Runtime

The integrated browser automation page and Playwright code execution were available. A temporary Flask preview used only a temporary SQLite database.

### Tests Executed

The browser execution verified:

1. Malicious autocomplete address:
   - Rendered as text
   - `0` injected `<img>` elements
   - XSS flag remained `0`

2. Malicious Leaflet popup:
   - Rendered as text inside the popup
   - `0` injected `<img>` elements
   - XSS flag remained `0`

3. Malicious Ames API payload:
   - Warning text rendered as text
   - Factor name/value/impact rendered as text
   - Property summary rendered as text
   - Location text rendered as text
   - `0` injected `<img>` elements

4. Malicious Indian API payload:
   - Warning text rendered as text
   - Factor name/value/impact rendered as text
   - Indian locality/summary text rendered as text
   - `0` injected `<img>` elements

The temporary browser preview was stopped and its SQLite database removed after verification.

### Persistent Browser Test Coverage

Added:

- `tests/browser_dom_injection.spec.js`

The spec covers:

- Leaflet popup
- Location autocomplete
- Ames warnings/factors/summaries
- Indian warnings/factors/summaries
- Executable HTML/`window.__estateXss` prevention

The Python environment does not contain `@playwright/test`, and no Playwright package was installed. The spec is ready for a browser test environment with Playwright dependencies; the browser behavior itself was executed through the integrated browser runtime.

## 3. Redis Runtime Verification

**Status:** NOT VERIFIED

Observed environment:

- Redis Python client: installed
- Redis server executable: not found
- `redis-cli`: not found
- Docker: not found
- `127.0.0.1:6379`: closed

### Verified Source Behavior

- Production startup rejects `RATE_LIMIT_BACKEND=memory`.
- Redis backend uses a shared Redis sorted-set Lua script.
- Redis evaluation exceptions return deny/retry responses.
- No memory fallback is used inside the Redis limiter.

### Not Verified

- Authenticated Redis connectivity
- TLS `rediss://` connectivity
- Shared state across two real application workers
- Redis timeout behavior under network loss
- Redis restart/reconnect behavior
- Multi-worker rate-limit threshold accuracy

These checks require a real Redis service and authorization to run disposable infrastructure. No service or infrastructure was provisioned.

## 4. Release Readiness Audit

### Security Controls

| Control | Status |
|---|---|
| Guest exact-token isolation | PASS |
| Legacy NULL-token records inaccessible | PASS |
| JSON logout CSRF/origin | PASS |
| HTML logout CSRF | PASS |
| Ames/Indian routing | PASS |
| Unsupported city handling | PASS |
| INR/USD formatting | PASS |
| Mixed-currency API separation | PASS |
| Separate dashboard currency panels | PASS |
| Shared Redis production configuration | READY, runtime NOT VERIFIED |
| Migration startup separation | PASS |
| Explicit migration command | PASS |
| Dependency CI coverage | PASS |

### Production Startup

Production startup:

- Requires Redis shared limiting
- Performs schema readiness verification
- Blocks pending migrations
- Does not execute migrations automatically

### Environment Documentation

Deployment documentation includes:

- Redis URL/backend settings
- Production database URL
- SECRET_KEY requirements
- Secure cookie settings
- Migration command
- Redis production requirements

## 5. Regression Test Results

### Complete SQLite/Non-Live Suite

**Result:** `111 passed, 9 deselected, 0 failed`

### Complete Live `estateml_test` Suite

**Result:** `9 passed, 111 deselected, 0 failed`

### Browser Runtime

- Malicious autocomplete: PASS
- Malicious Leaflet popup: PASS
- Ames malicious result payload: PASS
- Indian malicious result payload: PASS

## 6. Dependency Audit

Final independent audits:

- `requirements.txt`: no known vulnerabilities
- `requirements-prod.txt`: no known vulnerabilities
- `pip check`: no broken requirements

## 7. Database and Artifact Preservation

### Production PostgreSQL

Read-only counts:

| Table | Count |
|---|---:|
| `predictions` | 1 |
| `prediction_history` | 2 |
| `model_versions` | 3 |
| `users` | 0 |
| `locations` | 2 |
| `schema_migrations` | 4 |

### Test PostgreSQL

Read-only cleanup:

| Table | Count |
|---|---:|
| `predictions` | 0 |
| `prediction_history` | 0 |
| `model_versions` | 3 |
| `users` | 0 |
| `locations` | 0 |
| `schema_migrations` | 4 |

No production records or migrations were changed.

### Artifact Checksums

- Ames model: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- Ames preprocessing: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- Ames metadata: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`
- Indian model: `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005`
- Indian preprocessing: `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe`
- Indian metadata: `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96`
- SQLite database: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921`

No artifact was retrained or overwritten.

## 8. Changed Files

- `tests/browser_dom_injection.spec.js`

No application source changes were required for this runtime verification.

## 9. Remaining Blockers

1. Real Redis service and Redis TLS/authentication not available.
2. Multi-worker Redis shared-state threshold test not executable.
3. Redis timeout/reconnect and fail-closed behavior under real network loss not verified.
4. Automated `@playwright/test` package runner was not available; persistent spec was not executed through its package runner, although equivalent integrated-browser Playwright code executed successfully.

## 10. Final Verdict

**BLOCKED**
