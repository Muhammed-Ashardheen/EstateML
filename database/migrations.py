"""Idempotent schema migrations for both SQLite and PostgreSQL backends."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from config import Config
from database.connection import DBAdapter, utc_now_iso

POSTGRES_SCHEMA_PATH = Path(__file__).resolve().parent / "postgres_schema.sql"


def _sqlite_table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(row[1]) for row in rows}


def _split_sql_statements(sql_script: str) -> list[str]:
    """Split a DDL SQL file into executable statements, stripping comment-only blocks."""
    statements: list[str] = []
    for chunk in sql_script.split(";"):
        lines = [
            ln for ln in chunk.splitlines()
            if ln.strip() and not ln.strip().startswith("--")
        ]
        stmt = "\n".join(lines).strip()
        if stmt:
            statements.append(stmt)
    return statements


def _seed_baseline_model_version(adapter: DBAdapter) -> None:
    """Seed active model_versions entry from models/model_metadata.json on both engines."""
    meta_path: Path = Config.MODEL_METADATA_PATH
    if not meta_path.exists():
        return
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        vm = raw.get("best_validation_metrics", {})
        cv = raw.get("best_cv_metrics", {})
        trained_at = str(raw.get("trained_at_utc") or utc_now_iso())
        adapter.execute(
            """
            INSERT INTO model_versions (
                region_id, version_tag, algorithm, artifact_name,
                r2_score, rmse, mae, cv_r2, is_active, trained_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (region_id, version_tag) DO NOTHING
            """,
            (
                "ames_iowa",
                str(raw.get("model_version", Config.MODEL_VERSION)),
                str(raw.get("best_model_name", "Gradient Boosting Regressor")),
                "best_model.pkl",
                float(vm.get("r2", 0.0)),
                float(vm.get("rmse", 0.0)),
                float(vm.get("mae", 0.0)),
                float(cv.get("cv_r2_mean", 0.0)),
                True,
                trained_at,
                utc_now_iso(),
            ),
        )
    except Exception:
        pass


def _seed_indian_model_versions(adapter: DBAdapter) -> None:
    """Safely seed the existing, already-trained Indian v1.0.0 artifacts for both Indian regions."""
    from src.indian_model import (
        DEFAULT_ARTIFACT_DIR,
        METADATA_FILENAME,
        MODEL_FILENAME,
        PIPELINE_FILENAME,
    )

    required = (
        DEFAULT_ARTIFACT_DIR / MODEL_FILENAME,
        DEFAULT_ARTIFACT_DIR / PIPELINE_FILENAME,
        DEFAULT_ARTIFACT_DIR / METADATA_FILENAME,
    )
    if not all(path.exists() for path in required):
        return

    raw = json.loads(required[2].read_text(encoding="utf-8"))
    if raw.get("model_version") != "1.0.0":
        raise RuntimeError("Refusing to register an unexpected Indian model version.")
    if not str(raw.get("status", "")).startswith("trained_not_integrated") and raw.get("overall_pass") is not True:
        raise RuntimeError("Refusing to register Indian model artifacts that were not verified.")

    metrics = raw.get("metrics", {})
    test_overall = metrics.get("test_overall", {})
    mae = float(test_overall.get("mae", 0.0))
    rmse = float(test_overall.get("rmse", 0.0))
    r2 = float(test_overall.get("r2", 0.0))
    cv_r2 = float(raw.get("groupkfold_metrics", {}).get("r2_mean", r2))
    trained_at = str(raw.get("training_timestamp_utc") or raw.get("trained_at_utc") or utc_now_iso())

    for region_id in ("in_tn_chennai", "in_other"):
        adapter.execute(
            "UPDATE model_versions SET is_active = ? WHERE region_id = ?",
            (False, region_id),
        )
        adapter.execute(
            """
            INSERT INTO model_versions (
                region_id, version_tag, algorithm, artifact_name,
                r2_score, rmse, mae, cv_r2, is_active, trained_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (region_id, version_tag) DO UPDATE SET
                algorithm = excluded.algorithm,
                artifact_name = excluded.artifact_name,
                r2_score = excluded.r2_score,
                rmse = excluded.rmse,
                mae = excluded.mae,
                cv_r2 = excluded.cv_r2,
                is_active = TRUE
            """,
            (
                region_id,
                "v1.0.0",
                "HistGradientBoostingRegressor",
                "models/indian/indian_price_model_v1_0_0.pkl",
                r2,
                rmse,
                mae,
                cv_r2,
                True,
                trained_at,
                utc_now_iso(),
            ),
        )


def _run_sqlite_migrations(adapter: DBAdapter) -> list[str]:
    conn: sqlite3.Connection = adapter.raw_conn
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
        """
    )

    applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    applied_versions = {int(r[0]) for r in applied_rows}
    newly_applied: list[str] = []

    if 1 not in applied_versions:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                preferred_region TEXT NOT NULL DEFAULT 'ames_iowa',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS locations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                formatted_address TEXT NOT NULL,
                locality TEXT,
                city TEXT NOT NULL,
                district TEXT,
                state TEXT NOT NULL,
                country TEXT NOT NULL,
                postal_code TEXT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                region_id TEXT NOT NULL DEFAULT 'ames_iowa',
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS properties (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                location_id INTEGER REFERENCES locations(id) ON DELETE SET NULL,
                region_id TEXT NOT NULL DEFAULT 'ames_iowa',
                title TEXT NOT NULL,
                property_type TEXT NOT NULL DEFAULT '1Fam',
                living_area REAL NOT NULL,
                land_area REAL,
                bedrooms INTEGER NOT NULL DEFAULT 3,
                bathrooms REAL NOT NULL DEFAULT 2.0,
                floors INTEGER NOT NULL DEFAULT 1,
                year_built INTEGER NOT NULL DEFAULT 2000,
                overall_quality INTEGER NOT NULL DEFAULT 6,
                listed_price REAL,
                currency_code TEXT NOT NULL DEFAULT 'USD',
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS model_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                region_id TEXT NOT NULL,
                version_tag TEXT NOT NULL,
                algorithm TEXT NOT NULL,
                artifact_name TEXT NOT NULL,
                r2_score REAL,
                rmse REAL,
                mae REAL,
                cv_r2 REAL,
                is_active INTEGER NOT NULL DEFAULT 1,
                trained_at TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                UNIQUE(region_id, version_tag)
            );

            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                guest_token TEXT,
                property_id INTEGER REFERENCES properties(id) ON DELETE SET NULL,
                location_id INTEGER REFERENCES locations(id) ON DELETE SET NULL,
                model_version_id INTEGER REFERENCES model_versions(id) ON DELETE SET NULL,
                region_id TEXT NOT NULL DEFAULT 'ames_iowa',
                predicted_price REAL NOT NULL,
                formatted_price TEXT NOT NULL,
                currency_code TEXT NOT NULL DEFAULT 'USD',
                uncertainty_lower REAL,
                uncertainty_upper REAL,
                confidence_note TEXT,
                features_json TEXT NOT NULL,
                explanation_json TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS prediction_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                living_area REAL NOT NULL,
                overall_quality INTEGER NOT NULL,
                overall_condition INTEGER NOT NULL,
                bedrooms INTEGER NOT NULL,
                full_bathrooms INTEGER NOT NULL,
                half_bathrooms INTEGER NOT NULL,
                garage_capacity INTEGER NOT NULL,
                basement_area REAL NOT NULL,
                floors INTEGER NOT NULL,
                year_built INTEGER NOT NULL,
                year_remodeled INTEGER NOT NULL,
                neighborhood TEXT NOT NULL,
                house_type TEXT NOT NULL,
                exterior_quality TEXT NOT NULL,
                garage_type TEXT NOT NULL,
                predicted_price REAL NOT NULL,
                formatted_price TEXT NOT NULL,
                model_used TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                prediction_id INTEGER REFERENCES predictions(id) ON DELETE CASCADE,
                history_id INTEGER REFERENCES prediction_history(id) ON DELETE CASCADE,
                rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                comment TEXT,
                actual_observed_price REAL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            );
            """
        )
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (1, "001_core_relational_tables", utc_now_iso()),
        )
        newly_applied.append("001_core_relational_tables")

    if 2 not in applied_versions:
        existing_cols = _sqlite_table_columns(conn, "prediction_history")
        alter_specs = [
            ("user_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL"),
            ("guest_token", "TEXT"),
            ("location_id", "INTEGER REFERENCES locations(id) ON DELETE SET NULL"),
            ("property_id", "INTEGER REFERENCES properties(id) ON DELETE SET NULL"),
            ("prediction_id", "INTEGER REFERENCES predictions(id) ON DELETE SET NULL"),
            ("region_id", "TEXT NOT NULL DEFAULT 'ames_iowa'"),
            ("currency_code", "TEXT NOT NULL DEFAULT 'USD'"),
            ("model_version", "TEXT NOT NULL DEFAULT 'v1.0.0'"),
            ("address_summary", "TEXT"),
            ("latitude", "REAL"),
            ("longitude", "REAL"),
            ("uncertainty_lower", "REAL"),
            ("uncertainty_upper", "REAL"),
            ("explanation_json", "TEXT"),
            ("updated_at", "TEXT"),
        ]
        for col_name, col_type in alter_specs:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE prediction_history ADD COLUMN {col_name} {col_type}")

        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
            CREATE INDEX IF NOT EXISTS idx_history_user_created ON prediction_history(user_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_history_guest_created ON prediction_history(guest_token, id DESC);
            CREATE INDEX IF NOT EXISTS idx_history_region ON prediction_history(region_id);
            CREATE INDEX IF NOT EXISTS idx_predictions_user ON predictions(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_locations_city_state ON locations(city, state);
            CREATE INDEX IF NOT EXISTS idx_locations_coords ON locations(latitude, longitude);
            CREATE INDEX IF NOT EXISTS idx_properties_region ON properties(region_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_properties_user ON properties(user_id);
            CREATE INDEX IF NOT EXISTS idx_model_versions_active ON model_versions(region_id, is_active);
            """
        )
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (2, "002_upgrade_prediction_history_and_indexes", utc_now_iso()),
        )
        newly_applied.append("002_upgrade_prediction_history_and_indexes")

    if 3 not in applied_versions:
        _seed_baseline_model_version(adapter)
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (3, "003_seed_baseline_model_version", utc_now_iso()),
        )
        newly_applied.append("003_seed_baseline_model_version")

    if 4 not in applied_versions:
        _seed_indian_model_versions(adapter)
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (4, "004_register_indian_hgb_v1_0_0", utc_now_iso()),
        )
        newly_applied.append("004_register_indian_hgb_v1_0_0")

    adapter.commit()
    return newly_applied


def _run_postgres_migrations(adapter: DBAdapter) -> list[str]:
    """Apply PostgreSQL DDL statements and record versions in schema_migrations."""
    adapter.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name VARCHAR(160) NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    rows = adapter.fetchall("SELECT version FROM schema_migrations")
    applied_versions = {int(r["version"]) for r in rows}
    newly_applied: list[str] = []

    if 1 not in applied_versions or 2 not in applied_versions:
        ddl_script = POSTGRES_SCHEMA_PATH.read_text(encoding="utf-8")
        for stmt in _split_sql_statements(ddl_script):
            adapter.execute(stmt)

        if 1 not in applied_versions:
            adapter.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT (version) DO NOTHING",
                (1, "001_core_relational_tables", utc_now_iso()),
            )
            newly_applied.append("001_core_relational_tables")

        if 2 not in applied_versions:
            adapter.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT (version) DO NOTHING",
                (2, "002_upgrade_prediction_history_and_indexes", utc_now_iso()),
            )
            newly_applied.append("002_upgrade_prediction_history_and_indexes")

    if 3 not in applied_versions:
        _seed_baseline_model_version(adapter)
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT (version) DO NOTHING",
            (3, "003_seed_baseline_model_version", utc_now_iso()),
        )
        newly_applied.append("003_seed_baseline_model_version")

    if 4 not in applied_versions:
        _seed_indian_model_versions(adapter)
        adapter.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?) ON CONFLICT (version) DO NOTHING",
            (4, "004_register_indian_hgb_v1_0_0", utc_now_iso()),
        )
        newly_applied.append("004_register_indian_hgb_v1_0_0")

    adapter.commit()
    return newly_applied


def run_migrations(conn_or_adapter: Any) -> list[str]:
    """Run idempotent migrations on either a DBAdapter or a raw sqlite3.Connection."""
    if isinstance(conn_or_adapter, DBAdapter):
        if conn_or_adapter.backend == "postgresql":
            return _run_postgres_migrations(conn_or_adapter)
        return _run_sqlite_migrations(conn_or_adapter)
    # Backward compatibility for callers passing a raw sqlite3.Connection
    return _run_sqlite_migrations(DBAdapter(conn_or_adapter, backend="sqlite"))
