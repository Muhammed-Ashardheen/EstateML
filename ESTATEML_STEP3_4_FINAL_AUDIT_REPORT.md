# EstateML — Step 3.4 Final Verification Audit Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Audit Scope:** Completed Step 3.4 Indian Model Integration
**Date:** 2026-12-20
**Audit Mode:** Strictly read-only
**Overall Verdict:** **BLOCKED**

## 1. Audit Constraints

The audit used:

- Read-only PostgreSQL transactions
- A read-only SQLite URI with `PRAGMA query_only=ON`
- SHA-256 file hashing
- Source and report inspection
- Read-only pytest collection

The audit did not:

- Execute migrations
- Call application startup
- Run live or database-writing test suites
- Write to either PostgreSQL database
- Modify source files
- Retrain or modify models
- Delete or overwrite any records

## 2. Executive Summary

Step 3.4 source integration and test evidence are intact, but production readiness is not complete:

| Finding | Verdict |
|---|---|
| Explain production/test registry difference | **PASS** |
| Migration 004 status in both databases | **FAIL** for production; **PASS** for test |
| Production artifact loading/registry completeness | **BLOCKED** |
| Indian and Ames checksums | **PASS**, with one report checksum error |
| Migration 004 idempotency and prediction-record safety | **PASS** |
| Production startup write behavior | **BLOCKED** until migration 004 is explicitly approved |
| Existing 109-test inventory and Step 3.4 changes | **PASS** |

The final Step 3.4 audit verdict is **BLOCKED** because production `estateml` has not received migration 004 and does not contain the two Indian model registry entries.

## 3. Finding 1: Production vs. Test Model Registry Counts

### Evidence

Read-only PostgreSQL registry queries returned:

**Production `estateml`**

- `model_versions`: 1 record
- `ames_iowa / v2.0.0 / Gradient Boosting Regressor / best_model.pkl / active`

**Test `estateml_test`**

- `model_versions`: 3 records
- `ames_iowa / v2.0.0 / Gradient Boosting Regressor / best_model.pkl / active`
- `in_tn_chennai / v1.0.0 / HistGradientBoostingRegressor / active`
- `in_other / v1.0.0 / HistGradientBoostingRegressor / active`

### Explanation

The test database received migration 004 during the live PostgreSQL verification workflow and retains two Indian registry rows because test cleanup intentionally preserves `model_versions`.

Production has not received migration 004, so it retains only the baseline Ames seed record.

**Verdict: PASS** — The count difference is explained and consistent with migration state.

## 4. Finding 2: Migration 004 Status

### Production `estateml`

Read-only `schema_migrations` query returned only:

1. `001_core_relational_tables`
2. `002_upgrade_prediction_history_and_indexes`
3. `003_seed_baseline_model_version`

Migration 4 is absent.

### Test `estateml_test`

Read-only `schema_migrations` query returned:

1. `001_core_relational_tables`
2. `002_upgrade_prediction_history_and_indexes`
3. `003_seed_baseline_model_version`
4. `004_register_indian_hgb_v1_0_0`

### Source Evidence

The PostgreSQL migration implementation in `database/migrations.py`:

- Checks if version `4` is absent.
- Calls `_seed_indian_model_versions()`.
- Inserts migration version 4 with `ON CONFLICT DO NOTHING`.
- Calls `adapter.commit()`.

**Verdict: FAIL for production / PASS for test.** Production migration 004 must not be assumed applied.

## 5. Finding 3: Production Indian Model Loading and Registry Completeness

### Artifact Loading

All three Indian artifacts exist on disk:

- `indian_price_model_v1_0_0.pkl`
- `indian_preprocessing_pipeline_v1_0_0.pkl`
- `indian_model_metadata_v1_0_0.json`

The Flask route dispatches Chennai and supported multi-city India to `predict_indian_price()` and can load these artifacts directly.

### Registry/Persistence Risk

`save_prediction_record()` queries:

- `model_versions`
- Matching `region_id`
- `is_active = TRUE`

When no matching Indian registry row exists, `mv_id` becomes `NULL`. Prediction and prediction-history persistence can still occur, but the prediction is not linked to an active Indian model version.

Consequently:

- Direct inference may work based on artifact files.
- Region/persistence registry completeness is incomplete.
- The model should not be considered fully production-ready until migration 004 is explicitly applied or an equivalent approved idempotent registration is completed.

**Verdict: BLOCKED** — missing production registry entries block complete integration verification.

## 6. Finding 4: SHA-256 Preservation Audit

### Ames Artifacts

| File | Audited SHA-256 | Result |
|---|---|---|
| `models/best_model.pkl` | `7eaf7c0a9c7395dd61dbc9486b9e84c3f2c49eb1e572127ee78ea11107c70f69` | PASS |
| `models/preprocessing_pipeline.pkl` | `8e99c504943cf491f8aa6e8660b460839653903376c5060df04b8e4d9394571f` | PASS |
| `models/model_metadata.json` | `5c192bf53f7206e9c7c247cbe2de9e1da5d69a8676b3928c6b5e440c546c49b2` | PASS |

### Indian Artifacts

| File | Audited SHA-256 | Report Value | Result |
|---|---|---|---|
| `models/indian/indian_price_model_v1_0_0.pkl` | `f36c24ae0ec00027d0b0cbc620d0b7fff5dcaded4074c1cf990e55549dc25005` | Correct | PASS |
| `models/indian/indian_preprocessing_pipeline_v1_0_0.pkl` | `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe` | `1e04c5e1bd52728e66f3c8d64136f7c1ff` | **REPORT CHECKSUM ERROR** |
| `models/indian/indian_model_metadata_v1_0_0.json` | `ba37d8c32094df0c12e437dd7b1ff4ec09ef9e933bedac70e16a34ead63b7e96` | Correct | PASS |
| `database/predictions.db` | `7fcff08e8575a49997618eb701aec36d90109450c5450e585e950c64868fe921` | Correct | PASS |

The Ames and Indian model artifacts match their known Step 3.3/3.4 values. The only checksum discrepancy is a transcription error in the Step 3.4 report for the Indian preprocessing pipeline.

**Verdict: PASS with report correction required.**

## 7. Finding 5: Migration 004 Idempotency and Prediction Safety

Migration 004 is structurally idempotent:

- Version 4 is gated by `applied_versions`.
- Region/ID registration uses `UNIQUE (region_id, version_tag)`.
- PostgreSQL uses `ON CONFLICT (region_id, version_tag) DO UPDATE`.
- The seed function changes only:
  - Active status for existing same-region registry rows
  - Indian `model_versions` rows
- It does not issue `DELETE`, `TRUNCATE`, or prediction-table updates.
- Migration 004 does not modify `predictions`, `prediction_history`, `feedback`, `locations`, `properties`, or `users`.

Read-only database evidence confirms production data remains:

- `predictions: 1`
- `prediction_history: 2`
- `users: 0`
- `locations: 2`

Test database evidence confirms:

- `predictions: 0`
- `prediction_history: 0`
- `users: 0`
- `locations: 0`

**Verdict: PASS** — Migration 004 is repeatable and isolated from existing prediction records. This audit did not execute it.

## 8. Finding 6: Application Startup Behavior

Both `run.py` and `wsgi.py` construct the Flask application during startup.

`create_app()` calls `init_db()` inside `app.app_context()`. `init_db()` invokes `run_migrations()`.

Therefore, if the production application is started against `estateml` now:

- It will detect version 4 as missing.
- It can seed two Indian `model_versions` rows.
- It can insert schema migration 4.
- It does not delete or truncate existing records.
- It can make a database write even though no HTTP prediction request was made.

This startup behavior is intentional migration execution, not an application request against the model. However, it means the audit cannot confirm "no database modification" on a production startup: startup is capable of applying migration 004 and modifying `model_versions`/`schema_migrations`.

**Verdict: BLOCKED** — production startup must have migration 004 intentionally approved before production startup with write access is used.

## 9. Finding 7: Test Inventory and Step 3.4 Integrity

Read-only pytest collection collected **109 tests**.

Previously verified by executed suites:

- SQLite/sandboxed selector: `101 passed, 8 deselected, 0 failed`
- Live PostgreSQL selector: `8 passed, 101 deselected, 0 failed`

The combined 109-test inventory is therefore:

- 101 SQLite/non-live test executions passing
- 8 live PostgreSQL test executions passing

No Step 3.4 source changes were observed during this audit. The 109-test inventory and integration test modules remain present.

**Verdict: PASS** — test inventory and completed Step 3.4 test evidence remain intact.

## 10. Remaining Risk and Required Action

Before production activation:

1. Obtain explicit approval to apply migration 004 to `estateml`.
2. Apply migration 004 once through the established migration mechanism.
3. Verify the following production registry rows exist:
   - `in_tn_chennai / v1.0.0 / HistGradientBoostingRegressor / active`
   - `in_other / v1.0.0 / HistGradientBoostingRegressor / active`
4. Correct the Indian preprocessing pipeline checksum transcription in the Step 3.4 report.
5. Recheck production prediction persistence to confirm `model_version_id` linkage.

No source changes, database writes, migrations, model modifications, or record deletions were performed during this audit.

## 11. Final Verdict

**BLOCKED**

The integration code and test inventory are intact, migration 004 is correctly idempotent in source, and test `estateml_test` is fully registered. Production `estateml` remains at migration 3 with only the Ames model registry entry, so complete production registry verification is pending.
