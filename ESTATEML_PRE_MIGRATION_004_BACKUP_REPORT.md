# EstateML — Pre-Migration 004 Production Backup Report

**Project:** EstateML — Intelligent Real Estate Price Prediction Platform
**Purpose:** Safe backup and verification before migration 004
**Database:** `estateml`
**Date:** 2026-12-20
**Overall Verdict:** **PASS**

## 1. Production Database Identification

The active PostgreSQL production target resolved from `DATABASE_URL` was:

- **Database:** `estateml`
- **Host:** `127.0.0.1`
- **Port:** `5432`
- **Engine:** PostgreSQL 18.6

No password or connection credential was included in this report.

## 2. Backup Creation

Tool used:

- `pg_dump` 18.6
- Format: PostgreSQL custom format (`--format=custom`)
- Dump options: `--no-owner --no-privileges`

Backup location:

- `backups/pre_migration_004/`

Backup filename:

- `estateml_pre_migration_004_20261220_180547.dump`

Full project-relative path:

- `backups/pre_migration_004/estateml_pre_migration_004_20261220_180547.dump`

The UTC timestamp in the accompanying baseline JSON was `2026-12-20T18:05:47Z`. The archive header records `2026-12-20 23:35:47` as local system time.

## 3. Backup Verification

Verification command:

```text
pg_restore --list estateml_pre_migration_004_20261220_180547.dump
```

Verification result:

- **Exit code:** `0`
- **Format:** Custom PostgreSQL archive
- **Dumped database:** `estateml`
- **Dumped from PostgreSQL:** `18.6`
- **pg_dump version:** `18.6`
- **Archive TOC entries:** `81`
- **File exists:** Yes
- **File non-empty:** Yes
- **File size:** `32,682` bytes
- **SHA-256:** `EF43239F4191F4F1D8897B5B334755AAEF2D0CF9D4E673AD1FB501FDDD7C10E5`

**Verdict:** PASS

## 4. Baseline Counts

Read-only baseline counts captured before backup creation:

| Table | Count |
|---|---:|
| `predictions` | 1 |
| `prediction_history` | 2 |
| `model_versions` | 1 |
| `users` | 0 |
| `locations` | 2 |
| `schema_migrations` | 3 |

The baseline JSON report is stored at:

- `backups/pre_migration_004/estateml_pre_migration_004_baseline_20261220_180547.json`

## 5. Post-Backup Count Recheck

Read-only counts rechecked after backup creation:

| Table | Baseline | Post-Backup | Result |
|---|---:|---:|---|
| `predictions` | 1 | 1 | Unchanged |
| `prediction_history` | 2 | 2 | Unchanged |
| `model_versions` | 1 | 1 | Unchanged |
| `users` | 0 | 0 | Unchanged |
| `locations` | 2 | 2 | Unchanged |
| `schema_migrations` | 3 | 3 | Unchanged |

**Verdict:** PASS — no baseline count changed during backup preparation.

## 6. Step 3.4 Report Checksum Correction

The incorrect transcription in `ESTATEML_STEP3_4_MODEL_INTEGRATION_REPORT.md` was corrected.

Correct Indian preprocessing pipeline checksum:

- `1e04c5e1bd52728e66f3c8d6835d38f9cb23a4f27bbaf7e6a5be3e74ba524ebe`

The verified SHA-256 was also returned for this artifact during the Step 3.4 audit.

## 7. Safety Confirmation

The following operations were not performed:

- Migration 004 was not executed.
- Production records were not inserted, updated, or deleted.
- Production schema was not modified.
- Application startup was not run.
- No restore was performed.
- No database or backup file was overwritten.
- Model artifacts were not modified or retrained.
- No credentials were recorded in project reports.

## 8. Remaining State

Production `estateml` remains at:

- `model_versions`: 1
- `schema_migrations`: 3
- Migration 004: not applied

The fresh verified backup is ready for the subsequent, separately approved migration step.

## 9. Final Verdict

**PASS**
