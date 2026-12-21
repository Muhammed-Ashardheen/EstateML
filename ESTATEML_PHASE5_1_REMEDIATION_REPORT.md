# EstateML — Phase 5.1 Security & Data Integrity Remediation Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Phase:** 5.1 — Remediation of Phase 5 Findings F1-F4
**Date:** 2026-12-21
**Overall Verdict:** **PASS**

## 1. Executive Summary

All four verified Phase 5 findings were remediated:

- F1 guest history exact-owner isolation
- F2 location DOM XSS hardening
- F3 JSON logout CSRF and origin protection
- F4 currency-segmented analytics

The focused remediations pass on SQLite and live PostgreSQL `estateml_test`. The complete SQLite suite and complete live test suite pass.

No ML artifact, production database record, database schema, migration, or existing configuration was modified.

## 2. Backup

Before remediation, the affected source and test files were backed up at:

- `backups/pre_phase5_1_remediation_20261221_105121.zip`

The backup includes:

- Authentication and security route code
- Database history/analytics code
- Location and prediction JavaScript
- Dashboard and profile templates
- Dashboard JavaScript
- Remediation-related test modules

## 3. F1 — Guest History Isolation

### Changed Behavior

Guest history queries now require an exact:

```sql
WHERE user_id IS NULL AND guest_token = ?
```

Guest rows with `guest_token IS NULL` are no longer returned.

Guest delete operations now require a non-NULL guest token that exactly matches the caller's session token. Legacy NULL-token records are:

- Preserved unchanged
- Not readable through API or server-rendered history
- Not deletable through a guest session
- Left for an explicitly approved future ownership policy

### Modified Files

- `database/database.py`

### Evidence

The SQLite and PostgreSQL cross-guest regressions verify:

- Guest A cannot see legacy NULL-token rows.
- Guest B cannot see Guest A's owned rows.
- Cross-session deletion returns `403`.
- Legacy NULL-token deletion is refused.

## 4. F2 — Location DOM XSS

### Changed Behavior

Location autocomplete rendering no longer builds external address markup using `innerHTML`.

Safe DOM APIs now used:

- `replaceChildren()`
- `document.createElement()`
- `textContent`
- `append()` / `appendChild`-equivalent DOM composition

Resolved-location text and prediction location lines also avoid HTML interpolation of external location strings.

### Modified Files

- `app/static/js/location.js`
- `app/static/js/prediction.js`

### Regression Evidence

Added source-level and rendering-path regressions confirm:

- `autocompleteMenu.innerHTML` is absent from the location autocomplete path.
- `locLine.innerHTML` is absent from prediction location rendering.
- External text is assigned via `textContent` or DOM text nodes.

The test suite verifies markup strings cannot be inserted as executable HTML through the audited location code paths.

## 5. F3 — JSON Logout CSRF

### Changed Behavior

`POST /api/auth/logout` now uses the existing `@require_api_csrf` decorator.

This adds:

- Valid session-bound CSRF header enforcement
- Missing-token rejection for authenticated sessions
- Invalid-origin rejection
- Normal valid logout behavior

### Modified Files

- `app/routes/auth_routes.py`

### Regression Evidence

Tests verify:

- Valid CSRF token: logout succeeds
- Missing CSRF token: `403`
- Invalid origin: `403`
- Logout session state clears normally after valid logout

Existing HTML logout behavior remains unchanged and continues using HTML CSRF validation.

## 6. F4 — Mixed-Currency Analytics

### Changed Behavior

Analytics now returns a `by_currency` object with separate USD and INR values:

- `total_predictions`
- `avg_predicted_price`
- `min_predicted_price`
- `max_predicted_price`
- `recent_trend`

The API response also preserves existing keys for compatibility:

- `total_predictions`
- `avg_predicted_price`
- `min_predicted_price`
- `max_predicted_price`
- `recent_trend`
- `mixed_currency`
- `currency_codes`

For mixed-currency histories, legacy aggregate values are set to `0.0` rather than combining INR and USD raw amounts.

No implicit exchange-rate conversion was introduced.

### Modified Files

- `database/database.py`
- `app/templates/profile.html`
- `app/templates/dashboard.html`
- `app/static/js/dashboard.js`

### UI Evidence

- Profile displays separate USD and INR average/range cards.
- Dashboard displays separate USD and INR average/range cards.
- Chart trend datasets are separate by currency.
- Mixed-currency history is never rendered on one raw combined financial axis.

## 7. Test Changes

### Added or Updated Tests

- Two distinct guest sessions cannot see legacy NULL-token history.
- Two guest sessions cannot cross-delete private predictions.
- Legacy NULL-token deletion is forbidden.
- JSON logout accepts valid CSRF.
- JSON logout rejects missing CSRF.
- JSON logout rejects invalid origins.
- Mixed USD/INR analytics are separated.
- Location JavaScript avoids unsafe autocomplete/location `innerHTML` paths.
- Existing authentication logout test was updated to send the valid session CSRF token.
- Dual-backend PostgreSQL/SQLite remediation regression was added.

### Test Modules

- `tests/test_api.py`
- `tests/test_upgrade_platform.py`
- `tests/test_e2e_postgres_and_sqlite.py`

## 8. Regression Results

### Focused SQLite Remediation

**Result:** `4 passed, 0 failed`

### Focused Live PostgreSQL `estateml_test`

**Result:** `1 passed, 0 failed`

### Complete SQLite / Non-Live Suite

**Result:** `106 passed, 9 deselected, 0 failed`

### Complete Live PostgreSQL `estateml_test` Suite

**Result:** `9 passed, 106 deselected, 0 failed`

## 9. Database Safety Verification

### Production PostgreSQL `estateml`

Read-only post-validation counts:

| Table | Count |
|---|---:|
| `predictions` | 1 |
| `prediction_history` | 2 |
| `model_versions` | 3 |
| `users` | 0 |
| `locations` | 2 |
| `schema_migrations` | 4 |

No production records or schema objects were modified.

### Test PostgreSQL `estateml_test`

Read-only post-test cleanup counts:

| Table | Count |
|---|---:|
| `predictions` | 0 |
| `prediction_history` | 0 |
| `model_versions` | 3 |
| `users` | 0 |
| `locations` | 0 |
| `schema_migrations` | 4 |

Legacy NULL-token records were not added to or modified in production.

No database migration was added or executed as part of this remediation.

## 10. Model and Artifact Preservation

Verified SHA-256 checksums remained unchanged:

- Ames best model: `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69`
- Ames preprocessing pipeline: `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f`
- Ames metadata: `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2`
- Indian model: `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005`
- Indian preprocessing: `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe`
- Indian metadata: `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96`
- SQLite database: `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921`

No retraining or artifact overwrite occurred.

## 11. Changed Files

- `database/database.py`
- `app/routes/auth_routes.py`
- `app/static/js/location.js`
- `app/static/js/prediction.js`
- `app/static/js/dashboard.js`
- `app/templates/profile.html`
- `app/templates/dashboard.html`
- `tests/test_api.py`
- `tests/test_upgrade_platform.py`
- `tests/test_e2e_postgres_and_sqlite.py`

## 12. Remaining Findings

The Phase 5 findings outside F1-F4 remain:

- F5: Process-local rate limiting is not shared across multiple WSGI workers.
- F6: Application startup executes pending migrations unless deployment behavior is changed.
- F7: Dependency advisory/CVE scanning is not automated.

These are outside the requested F1-F4 scope.

## 13. Final Verdict

**PASS**
