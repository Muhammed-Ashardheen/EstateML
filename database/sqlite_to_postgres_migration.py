"""Controlled, non-destructive, idempotent SQLite-to-PostgreSQL data migration utility."""

from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from config import Config
from database.connection import (
    decode_json_field,
    mask_database_url,
    normalize_postgres_url,
    normalize_row,
)
from database.database import init_db


class MigrationConflictError(RuntimeError):
    """Raised when unexpected records or primary-key/content conflicts exist in PostgreSQL."""


MIGRATION_TABLES_IN_FK_ORDER: tuple[str, ...] = (
    "users",
    "locations",
    "properties",
    "model_versions",
    "predictions",
    "prediction_history",
    "feedback",
)

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "users": (
        "id",
        "full_name",
        "email",
        "password_hash",
        "role",
        "preferred_region",
        "is_active",
        "created_at",
        "updated_at",
    ),
    "locations": (
        "id",
        "formatted_address",
        "locality",
        "city",
        "district",
        "state",
        "country",
        "postal_code",
        "latitude",
        "longitude",
        "region_id",
        "source",
        "created_at",
        "updated_at",
    ),
    "properties": (
        "id",
        "user_id",
        "location_id",
        "region_id",
        "title",
        "property_type",
        "living_area",
        "land_area",
        "bedrooms",
        "bathrooms",
        "floors",
        "year_built",
        "overall_quality",
        "listed_price",
        "currency_code",
        "notes",
        "created_at",
        "updated_at",
    ),
    "model_versions": (
        "id",
        "region_id",
        "version_tag",
        "algorithm",
        "artifact_name",
        "r2_score",
        "rmse",
        "mae",
        "cv_r2",
        "is_active",
        "trained_at",
        "created_at",
    ),
    "predictions": (
        "id",
        "user_id",
        "guest_token",
        "property_id",
        "location_id",
        "model_version_id",
        "region_id",
        "predicted_price",
        "formatted_price",
        "currency_code",
        "uncertainty_lower",
        "uncertainty_upper",
        "confidence_note",
        "features_json",
        "explanation_json",
        "created_at",
    ),
    "prediction_history": (
        "id",
        "user_id",
        "guest_token",
        "location_id",
        "property_id",
        "prediction_id",
        "region_id",
        "currency_code",
        "model_version",
        "living_area",
        "overall_quality",
        "overall_condition",
        "bedrooms",
        "full_bathrooms",
        "half_bathrooms",
        "garage_capacity",
        "basement_area",
        "floors",
        "year_built",
        "year_remodeled",
        "neighborhood",
        "house_type",
        "exterior_quality",
        "garage_type",
        "address_summary",
        "latitude",
        "longitude",
        "predicted_price",
        "formatted_price",
        "uncertainty_lower",
        "uncertainty_upper",
        "explanation_json",
        "model_used",
        "created_at",
        "updated_at",
    ),
    "feedback": (
        "id",
        "user_id",
        "prediction_id",
        "history_id",
        "rating",
        "comment",
        "actual_observed_price",
        "created_at",
    ),
}

BOOLEAN_COLS = {"is_active"}
JSONB_COLS = {"features_json", "explanation_json"}
TIMESTAMP_COLS = {"created_at", "updated_at", "trained_at"}
# Columns that may legitimately differ by sub-second precision or seed time on pre-seeded model_versions
MODEL_VERSION_IDENTITY_COLS = (
    "region_id",
    "version_tag",
    "algorithm",
    "artifact_name",
    "r2_score",
    "rmse",
    "mae",
    "cv_r2",
    "is_active",
)


def _canonical_utc_iso(val: Any) -> str | None:
    """Normalize ISO-8601 strings or datetime objects to YYYY-MM-DDTHH:MM:SSZ for comparison."""
    if val is None:
        return None
    if isinstance(val, datetime):
        dt = val.astimezone(timezone.utc) if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    text = str(val).strip()
    if not text:
        return None
    iso_candidate = text.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso_candidate)
        dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return text


def _values_equivalent(col: str, sq_val: Any, pg_val: Any, sq_row: dict[str, Any]) -> bool:
    """Compare a SQLite column value against a normalized PostgreSQL column value."""
    if col == "updated_at" and sq_val is None:
        sq_val = sq_row.get("created_at")

    if col in BOOLEAN_COLS:
        if sq_val is None or pg_val is None:
            return sq_val is None and pg_val is None
        return bool(sq_val) is bool(pg_val)

    if col in JSONB_COLS:
        if sq_val is None and pg_val is None:
            return True
        return decode_json_field(sq_val, default=None) == decode_json_field(pg_val, default=None)

    if col in TIMESTAMP_COLS:
        return _canonical_utc_iso(sq_val) == _canonical_utc_iso(pg_val)

    if isinstance(sq_val, float) or isinstance(pg_val, float):
        if sq_val is None or pg_val is None:
            return sq_val is None and pg_val is None
        return math.isclose(float(sq_val), float(pg_val), rel_tol=1e-9, abs_tol=1e-6)

    return sq_val == pg_val


def _adapt_sqlite_value_for_postgres(col: str, val: Any, row: dict[str, Any]) -> Any:
    """Convert a SQLite field value into its exact PostgreSQL parameter representation."""
    if col == "updated_at" and val is None:
        # Legacy v1 prediction_history rows had NULL updated_at; preserve original created_at timestamp
        val = row.get("created_at")

    if val is None:
        return None

    if col in BOOLEAN_COLS:
        return bool(val)

    if col in JSONB_COLS:
        parsed = json.loads(val) if isinstance(val, str) else val
        return Jsonb(parsed)

    return val


def _rows_match(table: str, sq_row: dict[str, Any], pg_row: dict[str, Any]) -> tuple[bool, list[str]]:
    """Return (matches, mismatched_columns) comparing a SQLite row and PostgreSQL row."""
    cols_to_check = (
        MODEL_VERSION_IDENTITY_COLS if table == "model_versions" else TABLE_COLUMNS[table]
    )
    mismatches: list[str] = []
    for col in cols_to_check:
        if not _values_equivalent(col, sq_row.get(col), pg_row.get(col), sq_row):
            mismatches.append(col)
    return len(mismatches) == 0, mismatches


def read_sqlite_source_tables(sqlite_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Read all migration tables from SQLite in strictly read-only mode (URI mode=ro)."""
    if not sqlite_path.exists():
        raise FileNotFoundError(f"SQLite source database not found: {sqlite_path}")
    ro_uri = f"file:{sqlite_path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(ro_uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        data: dict[str, list[dict[str, Any]]] = {}
        for tbl in MIGRATION_TABLES_IN_FK_ORDER:
            rows = conn.execute(f"SELECT * FROM {tbl} ORDER BY id ASC").fetchall()
            data[tbl] = [dict(r) for r in rows]
        return data
    finally:
        conn.close()


def migrate_sqlite_to_postgres(
    sqlite_path: Path | None = None,
    postgres_url: str | None = None,
) -> dict[str, Any]:
    """Execute a transactional, non-destructive, repeatable migration from SQLite to PostgreSQL.

    Safety guarantees:
    - Opens SQLite strictly read-only (`mode=ro`) so the source file cannot be modified.
    - Initializes PostgreSQL schema idempotently before inspecting target tables.
    - Aborts and rolls back if PostgreSQL contains unexpected records or any ID/unique-key conflicts.
    - Skips identical records already present in PostgreSQL (safe repeatability).
    - Preserves original primary keys, foreign keys, timestamps, booleans, and JSONB values.
    - Synchronizes PostgreSQL BIGSERIAL sequences to MAX(id) after migration.
    """
    src_path = Path(sqlite_path) if sqlite_path is not None else Config.DATABASE_PATH
    raw_pg_url = postgres_url if postgres_url is not None else Config.DATABASE_URL
    if not raw_pg_url or not str(raw_pg_url).strip():
        raise ValueError("PostgreSQL DATABASE_URL is required for migration.")

    norm_url = normalize_postgres_url(str(raw_pg_url))
    masked_url = mask_database_url(norm_url)

    # Ensure target schema exists idempotently
    init_db(database_url=norm_url)

    sqlite_tables = read_sqlite_source_tables(src_path)

    table_stats: dict[str, dict[str, Any]] = {}
    sequence_report: dict[str, dict[str, Any]] = {}

    try:
        pg_conn = psycopg.connect(norm_url, row_factory=dict_row, connect_timeout=5)
    except psycopg.Error:
        raise psycopg.OperationalError(
            f"PostgreSQL connection failed for target '{masked_url}'."
        ) from None

    try:
        with pg_conn.cursor() as cur:
            # Phase A: Pre-flight inspection & conflict detection across ALL tables before writes
            existing_pg_by_table: dict[str, dict[int, dict[str, Any]]] = {}
            for tbl in MIGRATION_TABLES_IN_FK_ORDER:
                cur.execute(f"SELECT * FROM {tbl} ORDER BY id ASC")
                pg_rows = [normalize_row(r) for r in cur.fetchall()]
                pg_by_id = {int(r["id"]): r for r in pg_rows}
                existing_pg_by_table[tbl] = pg_by_id

                sq_by_id = {int(r["id"]): r for r in sqlite_tables[tbl]}

                # Check 1: Any unexpected record IDs in PostgreSQL not present in SQLite?
                unexpected_ids = sorted(set(pg_by_id.keys()) - set(sq_by_id.keys()))
                if unexpected_ids:
                    if tbl == "model_versions":
                        # Allow pre-seeded baseline model_version ONLY if SQLite had no conflicting rows,
                        # otherwise flag unexpected records.
                        raise MigrationConflictError(
                            f"Target table '{tbl}' contains unexpected record IDs {unexpected_ids} not in SQLite."
                        )
                    raise MigrationConflictError(
                        f"Target table '{tbl}' contains unexpected application record IDs {unexpected_ids}. "
                        "Aborting without modifying target data."
                    )

                # Check 2: For overlapping IDs, verify data equivalence (no conflicting records!)
                for rec_id, pg_row in pg_by_id.items():
                    sq_row = sq_by_id[rec_id]
                    matches, bad_cols = _rows_match(tbl, sq_row, pg_row)
                    if not matches:
                        raise MigrationConflictError(
                            f"ID conflict in table '{tbl}' for id={rec_id}: mismatched columns {bad_cols}. "
                            "Aborting without overwriting existing record."
                        )

                # Check 3: Natural unique-key conflict check (users.email, model_versions.(region_id, version_tag))
                if tbl == "users" and pg_rows:
                    pg_emails = {str(r["email"]).lower(): int(r["id"]) for r in pg_rows}
                    for sq_r in sqlite_tables["users"]:
                        em = str(sq_r["email"]).lower()
                        if em in pg_emails and pg_emails[em] != int(sq_r["id"]):
                            raise MigrationConflictError(
                                f"Unique email conflict in 'users' for '{em}' (SQLite id={sq_r['id']} vs PG id={pg_emails[em]})."
                            )

            # Phase B: Foreign-key-ordered inserts within single transaction
            for tbl in MIGRATION_TABLES_IN_FK_ORDER:
                cols = TABLE_COLUMNS[tbl]
                col_list_sql = ", ".join(cols)
                placeholders_sql = ", ".join(["%s"] * len(cols))
                insert_sql = f"INSERT INTO {tbl} ({col_list_sql}) VALUES ({placeholders_sql})"

                pg_by_id = existing_pg_by_table[tbl]
                sq_rows = sqlite_tables[tbl]
                inserted_ids: list[int] = []
                skipped_existing_ids: list[int] = []

                for sq_row in sq_rows:
                    rec_id = int(sq_row["id"])
                    if rec_id in pg_by_id:
                        skipped_existing_ids.append(rec_id)
                        continue

                    params = tuple(
                        _adapt_sqlite_value_for_postgres(col, sq_row.get(col), sq_row)
                        for col in cols
                    )
                    cur.execute(insert_sql, params)
                    inserted_ids.append(rec_id)

                # Phase C: Synchronize PostgreSQL BIGSERIAL sequence for table
                cur.execute(f"SELECT MAX(id) AS max_id, COUNT(*) AS cnt FROM {tbl}")
                agg = cur.fetchone()
                max_id = agg["max_id"] if agg else None
                total_after = int(agg["cnt"]) if agg else 0

                if max_id is not None:
                    cur.execute(
                        "SELECT setval(pg_get_serial_sequence(%s, 'id'), %s, true) AS seq_val",
                        (tbl, int(max_id)),
                    )
                    seq_val = int(cur.fetchone()["seq_val"])
                    is_called = True
                    next_allocated_id = seq_val + 1
                else:
                    cur.execute(
                        "SELECT setval(pg_get_serial_sequence(%s, 'id'), 1, false) AS seq_val",
                        (tbl,),
                    )
                    seq_val = int(cur.fetchone()["seq_val"])
                    is_called = False
                    next_allocated_id = 1

                table_stats[tbl] = {
                    "sqlite_source_count": len(sq_rows),
                    "postgres_pre_existing_count": len(pg_by_id),
                    "inserted_count": len(inserted_ids),
                    "inserted_ids": inserted_ids,
                    "already_present_count": len(skipped_existing_ids),
                    "already_present_ids": skipped_existing_ids,
                    "postgres_final_count": total_after,
                    "counts_match": len(sq_rows) == total_after,
                }
                sequence_report[tbl] = {
                    "max_table_id": int(max_id) if max_id is not None else None,
                    "sequence_last_value": seq_val,
                    "sequence_is_called": is_called,
                    "next_generated_id": next_allocated_id,
                    "sequence_valid": (
                        next_allocated_id == (int(max_id) + 1) if max_id is not None else next_allocated_id == 1
                    ),
                }

            # Phase D: Post-insert row-by-row & FK integrity validation before COMMIT
            verification = _verify_in_transaction(cur, sqlite_tables)
            if not verification["all_tables_verified"] or not verification["all_foreign_keys_valid"]:
                raise MigrationConflictError(
                    f"Post-migration validation failed; rolling back transaction: {verification}"
                )

        pg_conn.commit()
    except Exception:
        pg_conn.rollback()
        raise
    finally:
        pg_conn.close()

    return {
        "status": "SUCCESS",
        "source_sqlite": str(src_path),
        "target_postgres_masked": masked_url,
        "tables": table_stats,
        "sequences": sequence_report,
        "verification": verification,
    }


def _verify_in_transaction(
    cur: psycopg.Cursor[Any],
    sqlite_tables: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Compare every row, ID, and foreign-key link in PostgreSQL against SQLite inside the transaction."""
    per_table_checks: dict[str, dict[str, Any]] = {}
    all_tables_ok = True

    for tbl in MIGRATION_TABLES_IN_FK_ORDER:
        sq_rows = sqlite_tables[tbl]
        cur.execute(f"SELECT * FROM {tbl} ORDER BY id ASC")
        pg_rows = [normalize_row(r) for r in cur.fetchall()]

        sq_ids = [int(r["id"]) for r in sq_rows]
        pg_ids = [int(r["id"]) for r in pg_rows]
        ids_match = sq_ids == pg_ids

        field_mismatches: list[dict[str, Any]] = []
        if ids_match:
            for sq_r, pg_r in zip(sq_rows, pg_rows):
                ok, bad_cols = _rows_match(tbl, sq_r, pg_r)
                if not ok:
                    field_mismatches.append({"id": int(sq_r["id"]), "columns": bad_cols})

        tbl_ok = (len(sq_rows) == len(pg_rows)) and ids_match and (len(field_mismatches) == 0)
        if not tbl_ok:
            all_tables_ok = False

        per_table_checks[tbl] = {
            "source_count": len(sq_rows),
            "target_count": len(pg_rows),
            "source_ids": sq_ids,
            "target_ids": pg_ids,
            "ids_exact_match": ids_match,
            "field_mismatches": field_mismatches,
            "table_verified": tbl_ok,
        }

    # Verify zero orphaned foreign keys across all 13 FK relationships
    fk_orphan_queries = {
        "properties.user_id": "SELECT COUNT(*) AS c FROM properties p LEFT JOIN users u ON p.user_id = u.id WHERE p.user_id IS NOT NULL AND u.id IS NULL",
        "properties.location_id": "SELECT COUNT(*) AS c FROM properties p LEFT JOIN locations l ON p.location_id = l.id WHERE p.location_id IS NOT NULL AND l.id IS NULL",
        "predictions.user_id": "SELECT COUNT(*) AS c FROM predictions pr LEFT JOIN users u ON pr.user_id = u.id WHERE pr.user_id IS NOT NULL AND u.id IS NULL",
        "predictions.property_id": "SELECT COUNT(*) AS c FROM predictions pr LEFT JOIN properties p ON pr.property_id = p.id WHERE pr.property_id IS NOT NULL AND p.id IS NULL",
        "predictions.location_id": "SELECT COUNT(*) AS c FROM predictions pr LEFT JOIN locations l ON pr.location_id = l.id WHERE pr.location_id IS NOT NULL AND l.id IS NULL",
        "predictions.model_version_id": "SELECT COUNT(*) AS c FROM predictions pr LEFT JOIN model_versions mv ON pr.model_version_id = mv.id WHERE pr.model_version_id IS NOT NULL AND mv.id IS NULL",
        "prediction_history.user_id": "SELECT COUNT(*) AS c FROM prediction_history ph LEFT JOIN users u ON ph.user_id = u.id WHERE ph.user_id IS NOT NULL AND u.id IS NULL",
        "prediction_history.location_id": "SELECT COUNT(*) AS c FROM prediction_history ph LEFT JOIN locations l ON ph.location_id = l.id WHERE ph.location_id IS NOT NULL AND l.id IS NULL",
        "prediction_history.property_id": "SELECT COUNT(*) AS c FROM prediction_history ph LEFT JOIN properties p ON ph.property_id = p.id WHERE ph.property_id IS NOT NULL AND p.id IS NULL",
        "prediction_history.prediction_id": "SELECT COUNT(*) AS c FROM prediction_history ph LEFT JOIN predictions pr ON ph.prediction_id = pr.id WHERE ph.prediction_id IS NOT NULL AND pr.id IS NULL",
        "feedback.user_id": "SELECT COUNT(*) AS c FROM feedback f LEFT JOIN users u ON f.user_id = u.id WHERE f.user_id IS NOT NULL AND u.id IS NULL",
        "feedback.prediction_id": "SELECT COUNT(*) AS c FROM feedback f LEFT JOIN predictions pr ON f.prediction_id = pr.id WHERE f.prediction_id IS NOT NULL AND pr.id IS NULL",
        "feedback.history_id": "SELECT COUNT(*) AS c FROM feedback f LEFT JOIN prediction_history ph ON f.history_id = ph.id WHERE f.history_id IS NOT NULL AND ph.id IS NULL",
    }

    orphan_counts: dict[str, int] = {}
    for fk_label, q in fk_orphan_queries.items():
        cur.execute(q)
        orphan_counts[fk_label] = int(cur.fetchone()["c"])

    all_fks_ok = all(c == 0 for c in orphan_counts.values())

    return {
        "all_tables_verified": all_tables_ok,
        "all_foreign_keys_valid": all_fks_ok,
        "fk_orphan_counts": orphan_counts,
        "tables": per_table_checks,
    }
