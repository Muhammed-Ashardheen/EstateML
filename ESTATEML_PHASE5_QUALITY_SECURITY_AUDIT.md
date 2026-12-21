# EstateML — Phase 5: Final Quality, Security & Performance Audit

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Audit Mode:** Read-only
**Date:** 2026-12-21
**Overall Verdict:** **BLOCKED**

## 1. Executive Summary

EstateML has a strong base architecture, dual-database compatibility, server-side validation, CSRF controls, scoped history deletion, atomic multi-table writes, and meaningful automated coverage. However, the audit identified one high-severity guest-history isolation gap that prevents a production-ready declaration.

No source, configuration, dependency, database, migration, or model file was modified during this audit.

| Area | Status |
|---|---|
| Flask route structure | PASS |
| Authentication | PASS |
| Authorization | HIGH finding for guest history |
| CSRF/API origin controls | PASS with one low-severity logout gap |
| Ames workflow | PASS |
| Indian workflow | PASS |
| INR/USD formatting | PASS, mixed analytics issue found |
| SQLite/PostgreSQL compatibility | PASS |
| Transaction safety | PASS |
| Query plans | PASS for measured small datasets |
| Model artifact preservation | PASS |
| Production database preservation | PASS |
| Dependency consistency | PASS |
| Automated test inventory | PASS |
| Overall production readiness | **BLOCKED** |

## 2. Security Review Summary

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🟠 HIGH | `database/database.py` | 740-748 | Guest history exposes legacy or unowned rows with `guest_token IS NULL` | 10/10 |
| 2 | 🟠 HIGH | `app/static/js/location.js` | 89-98, 163-164 | External geocoding text is inserted through `innerHTML`, enabling DOM XSS if an external location name contains markup | 8/10 |
| 3 | ⚪ LOW | `app/routes/auth_routes.py` | 233-236 | JSON logout does not validate CSRF or origin | 9/10 |
| 4 | 🟡 MEDIUM | `database/database.py`, `app/static/js/dashboard.js`, `app/templates/profile.html` | 819-855, 218-244, profile average KPI | Mixed-currency averages and charts combine raw USD and INR values | 10/10 |
| 5 | 🟡 MEDIUM | `app/security.py` | 154-177 | In-memory rate limiter is process-local and cannot enforce a single limit across WSGI workers | 10/10 |
| 6 | 🟡 MEDIUM | `app/__init__.py`, `database/database.py` | 75-84, 101-125 | Application startup executes pending migrations automatically | 9/10 |
| 7 | 🟡 MEDIUM | `requirements.txt`, `requirements-prod.txt` | Dependency ranges | Dependency versions are ranges and no automated lock/advisory scan is present in the project | 8/10 |

## 3. Finding Details

### F1 — Guest History Token Leak — HIGH

**Evidence**

`list_prediction_history()` includes:

```sql
WHERE user_id IS NULL AND (guest_token = ? OR guest_token IS NULL)
```

This means every guest session can read guest-unowned or legacy history rows with a `NULL` guest token.

**Impact**

- Cross-session disclosure of property inputs and location metadata
- Disclosure of prediction values and model details
- Applies to `/api/history` and SSR history rendering

**Regression Gap**

There is no two-guest-session test covering legacy `guest_token IS NULL` rows.

**Recommendation**

Exact-match guest sessions, plus a migration/data-quarantine policy for legacy rows. Do not expose legacy rows until an explicit owner is assigned.

### F2 — Potential Location DOM XSS — HIGH

**Evidence**

`location.js` applies external or user-search-derived location strings through `innerHTML`:

- `locationAutocomplete` item rendering
- `applyResolvedLocation()` status text
- `locLine` or location result UI where server-provided data is used

**Impact**

If geocoding or fallback gazetteer content can include attacker-controlled markup, HTML injection could execute in an EstateML origin.

**Recommendation**

Use text nodes or escape HTML before inserting external display names. Prefer DOM APIs for address and status rendering.

### F3 — JSON Logout Missing CSRF — LOW

`POST /api/auth/logout` clears the session without `@require_api_csrf`.

**Impact**

- Logout CSRF and session disruption
- No account takeover or data modification

**Recommendation**

Apply the existing JSON CSRF decorator and trusted-origin validation to logout.

### F4 — Mixed-Currency Analytics — MEDIUM

**Evidence**

The database aggregation averages and ranges all `predicted_price` values regardless of `currency_code`.

The profile displays a dollar sign for the average. The dashboard trend chart mixes raw USD and INR values under a single axis. The dashboard chart only renames the label to "mixed currency" in one case; it still plots incompatible units.

**Safe Recommendation**

Do not convert existing values implicitly. Recommended approaches:

1. Group all averages, min/max, and recent trends by `currency_code`.
2. Return separate USD and INR series.
3. Render separate axes or separate charts.
4. If combining into one index is desired, persist a separately defined normalized metric only after an approved exchange-rate policy exists.

### F5 — Multi-Worker Rate Limiter — MEDIUM

The limiter is in-process memory. Gunicorn or Waitress worker processes enforce separate counters.

**Recommendation**

Use a shared Redis/Datastore-backed limiter or enforce limiting at a reverse proxy/load balancer.

### F6 — Startup Migration Behavior — MEDIUM

Flask startup calls `init_db()`, which executes pending migrations. This is useful for local deployment but requires controlled release practices in production.

**Recommendation**

Keep migration execution as an explicit deployment job or guarded startup mode. Production startup should clearly log migrations applied and fail closed if schema drift is detected.

### F7 — Dependency Advisory Coverage — MEDIUM

`python -m pip check` passed. A dependency-advisory tool was not installed, so no package vulnerability database was queried.

**Recommendation**

Use an approved lock/check process such as `pip-audit` or equivalent in a controlled CI environment.

## 4. Route and API Contract Audit

### Flask Routes

The route inventory is complete and uses Flask Blueprints:

- Main pages: `/`, `/predict`, `/dashboard`, `/history`, `/about`
- Authentication: register, login, logout, profile, `/api/auth/*`
- Prediction: health, model info, predict, history, feedback
- Location: region catalog, search, geocode
- Properties: list/create/get/update

**Status:** PASS

### Prediction Routing

Verified routing behavior:

- Ames → Ames USD pipeline
- Chennai → `in_tn_chennai`
- Bengaluru, Mumbai, Delhi, Hyderabad, Kolkata → `in_other`
- Salem and Coimbatore → HTTP `422`
- Other unsupported cities → validation/refusal
- Indian responses include INR, 80% interval, model version, confidence, unseen-locality warning and disclaimer

**Status:** PASS

### Ames/Indian Formatting

The INR formatter uses Indian digit grouping and the Ames formatter uses USD. The individual prediction API contracts return:

- `formatted_price`
- `currency_code`
- `currency_symbol`
- `estimated_range.formatted_lower`
- `estimated_range.formatted_upper`

**Status:** PASS, except the profile/dashboard mixed-currency aggregate finding.

### API Error Handling

The prediction route correctly separates:

- `400` validation
- `422` regional unavailable
- `503` missing artifacts
- `500` unexpected server errors

Unknown API routes and wrong methods return JSON errors.

**Status:** PASS

## 5. Authentication, Authorization and Session Security

### Strengths

- Scrypt password hashing
- Session token rotation on login/register
- `HttpOnly` session cookies
- `SameSite=Lax`
- Secure cookie configuration for production
- Server-side secret validation in production
- CSRF header/form validation
- Trusted origin enforcement
- User and guest ownership checks for history and property operations
- Atomic delete of history plus linked prediction
- Parameterized SQL and PostgreSQL placeholder translation
- Database credentials masked in connection errors

### Authorization Gap

The guest history query includes `guest_token IS NULL`, as described in F1.

### Session Gap

JSON logout lacks CSRF, as described in F3.

**Status:** BLOCKED

## 6. Database and Transaction Audit

### SQLite

Read-only baseline:

- `predictions`: 1
- `prediction_history`: 2
- `model_versions`: 1
- `users`: 0
- `locations`: 2
- `schema_migrations`: 3

SQLite uses WAL, foreign keys, parameterized queries and a read-only audit connection.

### PostgreSQL Production

Read-only baseline:

- `predictions`: 1
- `prediction_history`: 2
- `model_versions`: 3
- `users`: 0
- `locations`: 2
- `schema_migrations`: 4

The production registry contains Ames, Chennai, and `in_other` active entries.

**Status:** PASS

### Transaction Safety

Locations, predictions and history use one adapter transaction and commit together. Delete operations remove linked prediction records only after validating ownership.

**Status:** PASS

### Connection Handling

PostgreSQL uses `psycopg.connect(..., connect_timeout=5, row_factory=dict_row)`. SQLite uses timeout and foreign-key enforcement. Failed PostgreSQL connections return masked diagnostics.

**Status:** PASS

### Query-Plan Observations

PostgreSQL guest-history and recent-analytics queries use indexed history scans for `user_id IS NULL`.

For exact guest-token lookups, the design should use `idx_pg_history_guest_created` instead of an `OR guest_token IS NULL` predicate.

SQLite query-plan inspection used `idx_history_user_created` for guest-history scanning.

No broad table scan or data-corruption issue was found at current row counts.

**Status:** PASS with optimization recommendation

## 7. Mixed-Currency Analytics

The strongest existing repository evidence is:

- `get_history_analytics_summary()` aggregates raw `predicted_price` across all currencies.
- The profile template adds a dollar sign to the average.
- The dashboard trend passes raw amounts to one Chart.js axis.
- Recent trend rows include `currency_code`, but chart data does not separate by it.

**Status:** MEDIUM/HIGH data-integrity risk, depending on real use.

Safe solution:

- Currency-segmented `WHERE currency_code = ?` queries
- Separate USD and INR response keys
- Separate chart series/axes
- Add explicit currency labels to every KPI
- Do not present or infer a conversion rate without a defined source

## 8. Frontend, Responsiveness and Accessibility

Phase 4 browser verification reported:

- Desktop `1440 × 900`: no horizontal overflow
- Mobile `390 × 844`: no horizontal overflow
- Indian and Ames form visibility switches correctly
- Indian INR result, range and disclaimer render correctly
- Dashboard and homepage render with responsive layout

The Phase 5 source audit found:

- Visible focus styles
- Live-region and live-result attributes
- Loading state on prediction submit
- Empty-state handling
- Field/API error handling
- Reduced-motion support

Remaining frontend concern:

- External geocoding values inserted through `innerHTML` should be escaped or rendered by DOM APIs.

**Status:** PASS with F2 finding

## 9. Configuration and Secret Exposure

Production configuration requires a strong 64-character secret. Development uses a fixed fallback key only for local non-production startup.

Database URL masking is implemented.

The audit did not print or copy credential values.

**Status:** PASS

## 10. Dependency Security

`python -m pip check` returned:

```text
No broken requirements found.
```

`pip-audit` was not installed. Therefore, no CVE/advisory status can be claimed.

**Status:** PARTIAL PASS

## 11. Test Coverage and Evidence

Safe read-only pytest collection found:

- `109 tests collected`

Existing executed verification evidence reports:

- SQLite/non-live suite: `101 passed, 8 deselected`
- Live `estateml_test` suite: `8 passed, 101 deselected`

No production database test writes were performed during this audit.

### Present Coverage

- Ames prediction
- Indian prediction
- Indian city routing
- Unsupported regions
- SQLite/PostgreSQL dual adapter
- Atomic writes
- CSRF/security headers
- Authentication and guest isolation
- Property CRUD
- Feedback and IDOR
- Concurrent PostgreSQL writes
- Migration idempotency
- Artifact preservation

### Missing or Weak Coverage

1. Two distinct guest sessions with legacy `guest_token IS NULL` rows
2. JSON logout CSRF/origin test
3. Location/geocode external HTML injection/DOM escaping test
4. Mixed-currency analytics grouping and profile labels
5. Exchange-conversion policy test only if a policy is added
6. Multi-worker rate-limiter behavior
7. Load test for large history datasets
8. PostgreSQL pool/connection saturation test
9. JavaScript automated accessibility test
10. Automated responsive browser assertions
11. Dependency advisory/CVE CI gate
12. Negative tests for malformed database migration metadata
13. Startup pending-migration policy test
14. Session-cookie `Secure` behavior over HTTPS

**Status:** 109-test suite is substantial but not complete for the findings above.

## 12. Model Artifact and Database Preservation

### Ames Artifacts

- `models/best_model.pkl`
- `models/preprocessing_pipeline.pkl`
- `models/model_metadata.json`

### Indian Artifacts

- `indian_price_model_v1_0_0.pkl`
- `indian_preprocessing_pipeline_v1_0_0.pkl`
- `indian_model_metadata_v1_0_0.json`

Read-only SHA-256 verification confirmed the known expected values.

Production read-only counts remained:

- `predictions`: 1
- `prediction_history`: 2
- `model_versions`: 3
- `users`: 0
- `locations`: 2

**Status:** PASS

## 13. Performance Observations

- Ames/Indian prediction inference was reported as fast in existing reports and browser verification.
- Existing PostgreSQL query plans use `idx_pg_history_user_created` for recent and guest rows.
- Guest exact-token queries should use `idx_pg_guest_history` or equivalent rather than an `OR guest_token IS NULL` filter.
- Dashboard history trend is capped at 15 rows.
- Profile history is capped at 10 rows.
- History API limit is clamped to 500.
- Rate limiter and connection pool remain process/local architecture concerns.

## 14. Production-Readiness Status

**BLOCKED**

EstateML is operationally mature, but production readiness should not be declared complete until at least F1 guest isolation and F2 external-location DOM escaping are resolved.

F3-F7 should be addressed according to severity and deployment profile.

## 15. Prioritized Recommendations

1. **Fix guest history exact-owner isolation and quarantine `NULL` guest-token legacy rows.**
2. **Escape or text-render external geocoding values before DOM insertion.**
3. **Add CSRF protection to JSON logout.**
4. **Separate dashboard/profile analytics by `currency_code`; never aggregate raw USD/INR values.**
5. **Move or add a shared rate limiter for multi-worker deployment.**
6. **Make migration execution explicit in deployment procedures.**
7. **Add a dependency advisory lock/CI step.**
8. **Add guest, logout, XSS, mixed-currency, load, and responsive browser regression tests.**

## 16. Final Classification

| Finding | Classification |
|---|---|
| Guest legacy-row disclosure | 🟠 HIGH |
| Location DOM XSS | 🟠 HIGH |
| Logout CSRF | ⚪ LOW |
| Mixed-currency analytics | 🟡 MEDIUM |
| Rate limiter scaling | 🟡 MEDIUM |
| Startup migration behavior | 🟡 MEDIUM |
| Dependency advisory gap | 🟡 MEDIUM |

No source, database, migration, model, or dependency changes were made.
