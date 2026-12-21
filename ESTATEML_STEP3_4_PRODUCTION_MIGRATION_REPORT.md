# EstateML — Step 3.4 Production Migration 004 Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Database:** `estateml`
**Server:** `127.0.0.1:5432`
**Migration:** `004_register_indian_hgb_v1_0_0`
**Date:** 2026-12-20
**Overall Verdict:** **PASS**

## 1. Backup Verification

Verified before migration:

- **Backup:** `backups/pre_migration_004/estateml_pre_migration_004_20261220_180547.dump`
- **SHA-256:** `EF43239F4191F4F1D8897B5B334755AAEF2D0CF9D4E673AD1FB501FDDD7C10E5`
- **Expected report SHA-256:** `EF43239F4191F4F1D8897B5B334755AAEF2D0CF9D4E673AD1FB501FDDD7C10E5`
- **File size:** `32,682` bytes
- **`pg_restore --list`:** Exit code `0`
- **Archive TOC entries:** `77` entries in the direct verification result

The SHA-256 matched the pre-migration backup report and the archive catalog was readable.

## 2. Production Target Verification

The resolved active target was verified as:

- **Host:** `127.0.0.1`
- **Port:** `5432`
- **Database:** `estateml`
- **Not targeted:** `estateml_test`

The database path in `DATABASE_URL` exactly matched `estateml`.

## 3. Migration 004 Inspection

The PostgreSQL migration implementation was inspected in `database/migrations.py`.

Migration 004:

1. Checks whether schema migration version `4` already exists.
2. Calls `_seed_indian_model_versions(adapter)`.
3. Registers:
   - `in_tn_chennai / v1.0.0 / HistGradientBoostingRegressor`
   - `in_other / v1.0.0 / HistGradientBoostingRegressor`
4. Uses `ON CONFLICT (region_id, version_tag) DO UPDATE` for safe repeatability.
5. Records migration version `4` with name `004_register_indian_hgb_v1_0_0`.
6. Commits the adapter transaction.

It does not delete or truncate prediction, history, user, location, property, feedback, or migration data.

## 4. Pre-Migration Counts

Fresh read-only counts immediately before migration 004:

| Table | Count |
|---|---:|
| `predictions` | 1 |
| `prediction_history` | 2 |
| `model_versions` | 1 |
| `users` | 0 |
| `locations` | 2 |
| `schema_migrations` | 3 |

The active Ames registry entry before migration was:

- `ames_iowa`
- `v2.0.0`
- `Gradient Boosting Regressor`
- `best_model.pkl`
- Active

## 5. Migration Execution

Migration 004 was executed exactly once by calling the existing database migration implementation directly through `get_db_adapter(database_url=production_url)` and `run_migrations(db)`.

No application startup was invoked.

Migration result:

- `["004_register_indian_hgb_v1_0_0"]`

The transaction completed successfully and committed only the migration 004 changes.

## 6. Post-Migration Registry Verification

The following active entries were verified:

| Region | Version | Algorithm | Artifact | Active |
|---|---|---|---|---|
| `in_tn_chennai` | `v1.0.0` | `HistGradientBoostingRegressor` | `models/indian/indian_price_model_v1_0_0.pkl` | Yes |
| `in_other` | `v1.0.0` | `HistGradientBoostingRegressor` | `models/indian/indian_price_model_v1_0_0.pkl` | Yes |

Natural duplicate-key groups for `(region_id, version_tag)` returned `0`.

## 7. Migration Tracking Verification

Production `schema_migrations` now contains:

- `4`
- `004_register_indian_hgb_v1_0_0`

The migration implementation remains idempotent; rerunning migration logic would detect version 4 and would not register a third copy or rerun the Indian seed.

## 8. Before/After Counts

| Table | Before | After | Result |
|---|---:|---:|---|
| `predictions` | 1 | 1 | Unchanged |
| `prediction_history` | 2 | 2 | Unchanged |
| `model_versions` | 1 | 3 | Expected +2 |
| `users` | 0 | 0 | Unchanged |
| `locations` | 2 | 2 | Unchanged |
| `schema_migrations` | 3 | 4 | Expected +1 |

## 9. Ames Registry Verification

The Ames registry entry remained unchanged and active:

- `ames_iowa`
- `v2.0.0`
- `Gradient Boosting Regressor`
- `best_model.pkl`
- Exact active match count: `1`

No Ames model artifact or registry metric was changed.

## 10. Commands Used

Representative commands and operations:

1. `Get-FileHash` verified the custom-format dump SHA-256.
2. `pg_restore --list <dump>` verified the archive catalog.
3. `DATABASE_URL` was checked against exact database `estateml`.
4. `run_migrations(db)` was invoked through `get_db_adapter(database_url=...)`.
5. Read-only PostgreSQL queries verified counts, migration 4, registry rows, duplicate keys, and Ames status.

No prediction tests or application startup were run against production.

## 11. Evidence Files

- Pre/post migration JSON:
  - `backups/pre_migration_004/estateml_migration_004_pre_post_20261220_181659.json`
- Original production backup:
  - `backups/pre_migration_004/estateml_pre_migration_004_20261220_180547.dump`

## 12. Remaining Risks

- The migration registers model metadata but is not a prediction smoke test.
- Production should not receive prediction test writes.
- No automated restore or repair was needed.
- The original pre-migration backup remains available if any future rollback decision is made.

## 13. Final Verdict

**PASS**
