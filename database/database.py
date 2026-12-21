"""Dual-engine relational database access layer supporting SQLite and PostgreSQL (psycopg v3)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

from config import Config
from database.connection import (
    DBAdapter,
    DatabaseConfigurationError,
    DuplicateRecordError,
    decode_json_field,
    get_db_adapter,
    resolve_database_target,
    utc_now_iso,
)
from database.migrations import run_migrations

__all__ = [
    "DatabaseConfigurationError",
    "DuplicateRecordError",
    "RecordForbiddenError",
    "backup_database",
    "check_database_health",
    "create_property_record",
    "create_user",
    "delete_prediction_record",
    "export_sqlite_to_json",
    "get_active_database_engine",
    "get_history_analytics_summary",
    "get_property_by_id",
    "get_user_by_email",
    "get_user_by_id",
    "init_db",
    "verify_schema_ready",
    "list_model_versions",
    "list_prediction_history",
    "list_properties",
    "register_model_version",
    "save_feedback",
    "save_location",
    "save_prediction_record",
    "update_property_record",
    "update_user_region",
]

_INIT_LOCK = threading.Lock()
_INITIALIZED_TARGETS: set[tuple[str, str, int]] = set()


class RecordForbiddenError(PermissionError):
    """Raised when a user attempts to access or delete another user's private record."""


def get_active_database_engine(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> str:
    """Return the resolved database engine name ('sqlite' or 'postgresql')."""
    backend, _, _ = resolve_database_target(db_path=db_path, database_url=database_url)
    return backend


def check_database_health(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> tuple[bool, str]:
    """Execute a live probe against the active database engine and report (is_ready, engine)."""
    try:
        backend = get_active_database_engine(db_path=db_path, database_url=database_url)
    except DatabaseConfigurationError:
        return False, "invalid_config"

    try:
        with get_db_adapter(db_path=db_path, database_url=database_url) as db:
            row = db.fetchone("SELECT 1 AS ok")
            return bool(row and int(row["ok"]) == 1), db.backend
    except Exception:
        return False, backend


def _target_cache_key(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> tuple[tuple[str, str, int], Path | None]:
    backend, resolved_path, resolved_url = resolve_database_target(
        db_path=db_path, database_url=database_url
    )
    if backend == "postgresql":
        assert resolved_url is not None
        return ("postgresql", resolved_url, id(psycopg.connect)), None
    assert resolved_path is not None
    return ("sqlite", str(resolved_path.resolve()), 0), resolved_path


def init_db(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> list[str]:
    """Initialize active database (SQLite or PostgreSQL) and run pending migrations safely under lock."""
    cache_key, _ = _target_cache_key(db_path=db_path, database_url=database_url)
    with _INIT_LOCK:
        with get_db_adapter(db_path=db_path, database_url=database_url) as db:
            applied = run_migrations(db)
        _INITIALIZED_TARGETS.add(cache_key)
        return applied


def verify_schema_ready(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> list[int]:
    """Read-only migration-state check; never applies schema migrations."""
    expected = {1, 2, 3, 4}
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        try:
            rows = db.fetchall(
                "SELECT version FROM schema_migrations ORDER BY version",
                (),
            )
        except (sqlite3.OperationalError, psycopg.Error):
            return sorted(expected)
        applied = {int(row["version"]) for row in rows}
        return sorted(expected - applied)


def _ensure_db_ready(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> None:
    """Ensure migrations have been applied once per active database target without per-query DDL locks."""
    cache_key, sq_path = _target_cache_key(db_path=db_path, database_url=database_url)
    if sq_path is not None:
        if cache_key in _INITIALIZED_TARGETS and sq_path.exists() and sq_path.stat().st_size > 0:
            return
    elif cache_key in _INITIALIZED_TARGETS:
        return
    init_db(db_path=db_path, database_url=database_url)


def backup_database(
    db_path: Path | None = None,
    backup_dir: Path | None = None,
    database_url: str | None = None,
) -> Path:
    """Create a consistent online SQLite backup copy using sqlite3.Connection.backup."""
    backend, resolved_path, _ = resolve_database_target(
        db_path=db_path, database_url=database_url
    )
    if backend != "sqlite" or resolved_path is None:
        raise RuntimeError(
            "Online file backup is for SQLite only; use pg_dump for PostgreSQL backups."
        )
    init_db(db_path=resolved_path)
    target_dir = Path(backup_dir) if backup_dir else Config.BACKUP_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = target_dir / f"predictions_backup_{stamp}.db"
    with sqlite3.connect(str(resolved_path), timeout=15.0) as src_conn:
        with sqlite3.connect(str(backup_path)) as dst_conn:
            src_conn.backup(dst_conn)
    return backup_path


def export_sqlite_to_json(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Export all relational tables to portable JSON."""
    init_db(db_path=db_path, database_url=database_url)
    tables = [
        "users",
        "locations",
        "properties",
        "model_versions",
        "predictions",
        "prediction_history",
        "feedback",
    ]
    dump: dict[str, list[dict[str, Any]]] = {}
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        for tbl in tables:
            dump[tbl] = db.fetchall(f"SELECT * FROM {tbl} ORDER BY id ASC")
    return dump


# =========================================================
# Users CRUD (Authentication)
# =========================================================

def create_user(
    full_name: str,
    email: str,
    password_hash: str,
    preferred_region: str = "ames_iowa",
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Insert a new user record; raises DuplicateRecordError on duplicate email."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    clean_email = email.strip().lower()
    now = utc_now_iso()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        user_id = db.insert_returning_id(
            """
            INSERT INTO users (full_name, email, password_hash, preferred_region, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (full_name.strip(), clean_email, password_hash, preferred_region, True, now, now),
        )
        db.commit()
        row = db.fetchone(
            "SELECT id, full_name, email, role, preferred_region, is_active, created_at FROM users WHERE id = ?",
            (user_id,),
        )
        assert row is not None
        row["is_active"] = bool(row["is_active"])
        return row


def get_user_by_email(
    email: str,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Fetch user row (including password_hash) by case-insensitive email."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT * FROM users WHERE LOWER(email) = LOWER(?)",
            (email.strip(),),
        )
        if row is not None:
            row["is_active"] = bool(row["is_active"])
        return row


def get_user_by_id(
    user_id: int,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Fetch sanitized user profile by ID."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT id, full_name, email, role, preferred_region, is_active, created_at, updated_at FROM users WHERE id = ?",
            (int(user_id),),
        )
        if row is not None:
            row["is_active"] = bool(row["is_active"])
        return row


def update_user_region(
    user_id: int,
    preferred_region: str,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> None:
    """Update a user's preferred dataset region using portable UTC timestamps."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        db.execute(
            """
            UPDATE users
            SET preferred_region = ?, updated_at = ?
            WHERE id = ?
            """,
            (preferred_region, utc_now_iso(), int(user_id)),
        )
        db.commit()


# =========================================================
# Locations & Properties CRUD
# =========================================================

def _insert_location_in_tx(db: DBAdapter, location_data: dict[str, Any], now: str) -> int:
    """Insert a location row within an active DBAdapter transaction without committing prematurely."""
    return db.insert_returning_id(
        """
        INSERT INTO locations (
            formatted_address, locality, city, district, state, country,
            postal_code, latitude, longitude, region_id, source, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(location_data.get("formatted_address") or "").strip() or "Unspecified Address",
            location_data.get("locality"),
            str(location_data.get("city") or "Ames").strip(),
            location_data.get("district"),
            str(location_data.get("state") or "Iowa").strip(),
            str(location_data.get("country") or "USA").strip(),
            location_data.get("postal_code"),
            float(location_data["latitude"]),
            float(location_data["longitude"]),
            str(location_data.get("region_id") or "ames_iowa"),
            str(location_data.get("source") or "manual"),
            now,
            now,
        ),
    )


def save_location(
    location_data: dict[str, Any],
    db_path: Path | None = None,
    database_url: str | None = None,
) -> int:
    """Persist a validated property location and return location_id."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    now = utc_now_iso()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        loc_id = _insert_location_in_tx(db, location_data, now)
        db.commit()
        return loc_id


def create_property_record(
    prop: dict[str, Any],
    user_id: int | None = None,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Create a property record (and optional linked location) atomically in one transaction."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    location_id = prop.get("location_id")
    loc_payload = prop.get("location")
    now = utc_now_iso()

    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        if not location_id and isinstance(loc_payload, dict) and "latitude" in loc_payload and "longitude" in loc_payload:
            location_id = _insert_location_in_tx(db, loc_payload, now)

        prop_id = db.insert_returning_id(
            """
            INSERT INTO properties (
                user_id, location_id, region_id, title, property_type,
                living_area, land_area, bedrooms, bathrooms, floors,
                year_built, overall_quality, listed_price, currency_code, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                location_id,
                str(prop.get("region_id") or "ames_iowa"),
                str(prop["title"]).strip(),
                str(prop.get("property_type") or "1Fam"),
                float(prop["living_area"]),
                float(prop["land_area"]) if prop.get("land_area") is not None else None,
                int(prop.get("bedrooms", 3)),
                float(prop.get("bathrooms", 2.0)),
                int(prop.get("floors", 1)),
                int(prop.get("year_built", 2000)),
                int(prop.get("overall_quality", 6)),
                float(prop["listed_price"]) if prop.get("listed_price") is not None else None,
                str(prop.get("currency_code") or "USD"),
                prop.get("notes"),
                now,
                now,
            ),
        )
        db.commit()
        row = db.fetchone(
            """
            SELECT p.*, l.formatted_address, l.city, l.state, l.country, l.postal_code, l.latitude, l.longitude
            FROM properties p
            LEFT JOIN locations l ON p.location_id = l.id
            WHERE p.id = ?
            """,
            (prop_id,),
        )
        assert row is not None
        return row


def get_property_by_id(
    property_id: int,
    *,
    user_id: int | None = None,
    enforce_isolation: bool = False,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single property record by ID with optional user ownership enforcement."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            """
            SELECT p.*, l.formatted_address, l.city, l.state, l.country, l.postal_code, l.latitude, l.longitude
            FROM properties p
            LEFT JOIN locations l ON p.location_id = l.id
            WHERE p.id = ?
            """,
            (int(property_id),),
        )
        if not row:
            return None
        if enforce_isolation and row["user_id"] is not None:
            if user_id is None or int(row["user_id"]) != int(user_id):
                raise RecordForbiddenError("You do not have permission to access this property record.")
        return row


def update_property_record(
    property_id: int,
    prop: dict[str, Any],
    *,
    user_id: int | None = None,
    enforce_isolation: bool = True,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any] | None:
    """Update an existing property record atomically while enforcing user ownership."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    now = utc_now_iso()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        existing = db.fetchone(
            "SELECT id, user_id, location_id FROM properties WHERE id = ?",
            (int(property_id),),
        )
        if not existing:
            return None

        owner_id = existing["user_id"]
        if enforce_isolation:
            if owner_id is not None:
                if user_id is None or int(owner_id) != int(user_id):
                    raise RecordForbiddenError("You do not have permission to modify this property record.")
            elif user_id is not None:
                raise RecordForbiddenError("Cannot claim or modify an unowned guest property record.")

        location_id = existing["location_id"]
        loc_payload = prop.get("location")
        if isinstance(loc_payload, dict) and "latitude" in loc_payload and "longitude" in loc_payload:
            location_id = _insert_location_in_tx(db, loc_payload, now)

        db.execute(
            """
            UPDATE properties
            SET location_id = ?, region_id = ?, title = ?, property_type = ?,
                living_area = ?, land_area = ?, bedrooms = ?, bathrooms = ?,
                floors = ?, year_built = ?, overall_quality = ?, listed_price = ?,
                currency_code = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                location_id,
                str(prop.get("region_id") or "ames_iowa"),
                str(prop["title"]).strip(),
                str(prop.get("property_type") or "1Fam"),
                float(prop["living_area"]),
                float(prop["land_area"]) if prop.get("land_area") is not None else None,
                int(prop.get("bedrooms", 3)),
                float(prop.get("bathrooms", 2.0)),
                int(prop.get("floors", 1)),
                int(prop.get("year_built", 2000)),
                int(prop.get("overall_quality", 6)),
                float(prop["listed_price"]) if prop.get("listed_price") is not None else None,
                str(prop.get("currency_code") or "USD"),
                prop.get("notes"),
                now,
                int(property_id),
            ),
        )
        db.commit()
        updated = db.fetchone(
            """
            SELECT p.*, l.formatted_address, l.city, l.state, l.country, l.postal_code, l.latitude, l.longitude
            FROM properties p
            LEFT JOIN locations l ON p.location_id = l.id
            WHERE p.id = ?
            """,
            (int(property_id),),
        )
        assert updated is not None
        return updated


def list_properties(
    region_id: str | None = None,
    user_id: int | None = None,
    limit: int = 50,
    db_path: Path | None = None,
    database_url: str | None = None,
    *,
    enforce_isolation: bool = False,
) -> list[dict[str, Any]]:
    """List saved property records joined with geographic coordinates and scoped by user ownership."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    clauses: list[str] = []
    params: list[Any] = []
    if region_id:
        clauses.append("p.region_id = ?")
        params.append(region_id)
    if user_id is not None:
        if enforce_isolation:
            clauses.append("p.user_id = ?")
        else:
            clauses.append("(p.user_id = ? OR p.user_id IS NULL)")
        params.append(int(user_id))
    elif enforce_isolation:
        clauses.append("p.user_id IS NULL")
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 200)))

    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        return db.fetchall(
            f"""
            SELECT p.*, l.formatted_address, l.city, l.state, l.country, l.postal_code, l.latitude, l.longitude
            FROM properties p
            LEFT JOIN locations l ON p.location_id = l.id
            {where_sql}
            ORDER BY p.id DESC
            LIMIT ?
            """,
            tuple(params),
        )


# =========================================================
# Model Versions, Predictions & Prediction History
# =========================================================

def register_model_version(
    region_id: str,
    version_tag: str,
    algorithm: str,
    artifact_name: str,
    metrics: dict[str, Any],
    trained_at: str | None = None,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> int:
    """Register or update an active model version entry in model_versions across SQLite & PostgreSQL."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    now = utc_now_iso()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        db.execute(
            "UPDATE model_versions SET is_active = ? WHERE region_id = ? AND version_tag != ?",
            (False, region_id, version_tag),
        )
        db.execute(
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
                is_active = excluded.is_active,
                trained_at = excluded.trained_at
            """,
            (
                region_id,
                version_tag,
                algorithm,
                artifact_name,
                float(metrics.get("r2", 0.0)),
                float(metrics.get("rmse", 0.0)),
                float(metrics.get("mae", 0.0)),
                float(metrics.get("cv_r2", 0.0)),
                True,
                trained_at or now,
                now,
            ),
        )
        db.commit()
        row = db.fetchone(
            "SELECT id FROM model_versions WHERE region_id = ? AND version_tag = ?",
            (region_id, version_tag),
        )
        assert row is not None
        return int(row["id"])


def list_model_versions(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> list[dict[str, Any]]:
    """Return registered model versions across regions."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        rows = db.fetchall("SELECT * FROM model_versions ORDER BY is_active DESC, id DESC")
        for r in rows:
            r["is_active"] = bool(r["is_active"])
        return rows


def save_prediction_record(
    inputs: dict[str, Any],
    predicted_price: float,
    formatted_price: str,
    model_used: str,
    db_path: Path | None = None,
    *,
    database_url: str | None = None,
    user_id: int | None = None,
    guest_token: str | None = None,
    region_id: str = "ames_iowa",
    currency_code: str = "USD",
    model_version: str = "v2.0.0",
    location_data: dict[str, Any] | None = None,
    uncertainty_lower: float | None = None,
    uncertainty_upper: float | None = None,
    confidence_note: str | None = None,
    explanation: list[dict[str, Any]] | None = None,
) -> int:
    """Persist prediction into normalized tables + prediction_history atomically and return history ID."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    location_id: int | None = None
    address_summary: str | None = None
    lat: float | None = None
    lng: float | None = None
    has_coords = (
        isinstance(location_data, dict)
        and location_data.get("latitude") is not None
        and location_data.get("longitude") is not None
    )

    now = utc_now_iso()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        if has_coords:
            assert location_data is not None
            location_id = _insert_location_in_tx(db, location_data, now)
            address_summary = str(location_data.get("formatted_address") or "").strip() or None
            lat = float(location_data["latitude"])
            lng = float(location_data["longitude"])
        mv_row = db.fetchone(
            "SELECT id FROM model_versions WHERE region_id = ? AND is_active = ? ORDER BY id DESC LIMIT 1",
            (region_id, True),
        )
        mv_id = int(mv_row["id"]) if mv_row else None

        features_param = db.json_param(inputs)
        explanation_param = db.json_param(explanation)

        prediction_id = db.insert_returning_id(
            """
            INSERT INTO predictions (
                user_id, guest_token, location_id, model_version_id, region_id,
                predicted_price, formatted_price, currency_code,
                uncertainty_lower, uncertainty_upper, confidence_note,
                features_json, explanation_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                guest_token,
                location_id,
                mv_id,
                region_id,
                float(predicted_price),
                str(formatted_price),
                currency_code,
                uncertainty_lower,
                uncertainty_upper,
                confidence_note,
                features_param,
                explanation_param,
                now,
            ),
        )

        history_id = db.insert_returning_id(
            """
            INSERT INTO prediction_history (
                living_area, overall_quality, overall_condition,
                bedrooms, full_bathrooms, half_bathrooms,
                garage_capacity, basement_area, floors,
                year_built, year_remodeled, neighborhood,
                house_type, exterior_quality, garage_type,
                predicted_price, formatted_price, model_used,
                user_id, guest_token, location_id, prediction_id,
                region_id, currency_code, model_version,
                address_summary, latitude, longitude,
                uncertainty_lower, uncertainty_upper, explanation_json,
                created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                float(inputs.get("living_area", inputs.get("builtup_area_sqft", 0.0))),
                int(inputs.get("overall_quality", inputs.get("construction_quality", 6))),
                int(inputs.get("overall_condition", 5)),
                int(inputs.get("bedrooms", 3)),
                int(inputs.get("full_bathrooms", inputs.get("bathrooms", 2))),
                int(inputs.get("half_bathrooms", 0)),
                int(inputs.get("garage_capacity", inputs.get("parking", 1))),
                float(inputs.get("basement_area", 0.0)),
                int(inputs.get("floors", 1)),
                int(inputs.get("year_built", 2000)),
                int(inputs.get("year_remodeled", inputs.get("year_built", 2000))),
                str(inputs.get("neighborhood", inputs.get("locality", "Unknown"))),
                str(inputs.get("house_type", inputs.get("property_type", "1Fam"))),
                str(inputs.get("exterior_quality", "TA")),
                str(inputs.get("garage_type", "Attchd")),
                float(predicted_price),
                str(formatted_price),
                str(model_used),
                user_id,
                guest_token,
                location_id,
                prediction_id,
                region_id,
                currency_code,
                model_version,
                address_summary,
                lat,
                lng,
                uncertainty_lower,
                uncertainty_upper,
                explanation_param,
                now,
                now,
            ),
        )
        db.commit()
        return history_id


def list_prediction_history(
    limit: int = 100,
    db_path: Path | None = None,
    *,
    database_url: str | None = None,
    user_id: int | None = None,
    guest_token: str | None = None,
    enforce_isolation: bool = False,
) -> list[dict[str, Any]]:
    """Return prediction history ordered newest-first with optional multi-user isolation."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    limit_clamped = max(1, min(int(limit), 500))
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        if user_id is not None:
            rows = db.fetchall(
                """
                SELECT * FROM prediction_history
                WHERE user_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (int(user_id), limit_clamped),
            )
        elif enforce_isolation:
            if guest_token:
                rows = db.fetchall(
                    """
                    SELECT * FROM prediction_history
                    WHERE user_id IS NULL AND guest_token = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (guest_token, limit_clamped),
                )
            else:
                rows = []
        else:
            rows = db.fetchall(
                "SELECT * FROM prediction_history ORDER BY id DESC LIMIT ?",
                (limit_clamped,),
            )

        for item in rows:
            item["explanation"] = decode_json_field(item.get("explanation_json"), default=[])
        return rows


def delete_prediction_record(
    record_id: int,
    db_path: Path | None = None,
    *,
    database_url: str | None = None,
    user_id: int | None = None,
    guest_token: str | None = None,
    enforce_isolation: bool = False,
) -> bool:
    """Delete a history record by ID, enforcing user ownership when isolation is active."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        row = db.fetchone(
            "SELECT id, user_id, guest_token, prediction_id FROM prediction_history WHERE id = ?",
            (int(record_id),),
        )
        if not row:
            return False

        owner_id = row["user_id"]
        rec_guest = row["guest_token"]

        if user_id is not None:
            if owner_id != int(user_id):
                raise RecordForbiddenError("You do not have permission to delete this prediction record.")
        elif enforce_isolation:
            if owner_id is not None:
                raise RecordForbiddenError("Authentication required to delete a private user record.")
            if rec_guest is None or rec_guest != guest_token:
                raise RecordForbiddenError("Session mismatch for this prediction record.")

        deleted_count = db.execute_rowcount(
            "DELETE FROM prediction_history WHERE id = ?",
            (int(record_id),),
        )
        if row["prediction_id"]:
            db.execute(
                "DELETE FROM predictions WHERE id = ?",
                (int(row["prediction_id"]),),
            )
        db.commit()
        return deleted_count > 0


def get_history_analytics_summary(
    db_path: Path | None = None,
    user_id: int | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Compute real-time database statistics across stored predictions for the dashboard."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    where_clause = "WHERE user_id = ?" if user_id is not None else ""
    params = (int(user_id),) if user_id is not None else ()
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        currency_rows = db.fetchall(
            f"""
            SELECT
                currency_code,
                COUNT(*) AS total_predictions,
                AVG(predicted_price) AS avg_predicted_price,
                MIN(predicted_price) AS min_predicted_price,
                MAX(predicted_price) AS max_predicted_price
            FROM prediction_history
            {where_clause}
            GROUP BY currency_code
            ORDER BY currency_code
            """,
            params,
        )

        recent_rows = db.fetchall(
            f"""
            SELECT id, neighborhood, region_id, currency_code, predicted_price, formatted_price, created_at
            FROM prediction_history
            {where_clause}
            ORDER BY id DESC
            LIMIT 15
            """,
            params,
        )

    by_currency: dict[str, dict[str, Any]] = {}
    for row in currency_rows:
        code = str(row.get("currency_code") or "UNKNOWN")
        by_currency[code] = {
            "total_predictions": int(row["total_predictions"] or 0),
            "avg_predicted_price": round(float(row["avg_predicted_price"]), 2) if row.get("avg_predicted_price") is not None else 0.0,
            "min_predicted_price": round(float(row["min_predicted_price"]), 2) if row.get("min_predicted_price") is not None else 0.0,
            "max_predicted_price": round(float(row["max_predicted_price"]), 2) if row.get("max_predicted_price") is not None else 0.0,
            "recent_trend": [],
        }

    recent_by_code: dict[str, list[dict[str, Any]]] = {}
    for row in recent_rows:
        code = str(row.get("currency_code") or "UNKNOWN")
        recent_by_code.setdefault(code, []).append(row)
    for code, rows in recent_by_code.items():
        by_currency.setdefault(code, {
            "total_predictions": 0,
            "avg_predicted_price": 0.0,
            "min_predicted_price": 0.0,
            "max_predicted_price": 0.0,
            "recent_trend": [],
        })
        by_currency[code]["recent_trend"] = list(reversed(rows))

    active_codes = [code for code in ("USD", "INR") if code in by_currency]
    mixed_currency = len(active_codes) > 1
    total = sum(int(v["total_predictions"]) for v in by_currency.values())
    if mixed_currency:
        legacy_avg = legacy_min = legacy_max = 0.0
    elif active_codes:
        single = by_currency[active_codes[0]]
        legacy_avg = single["avg_predicted_price"]
        legacy_min = single["min_predicted_price"]
        legacy_max = single["max_predicted_price"]
    else:
        legacy_avg = legacy_min = legacy_max = 0.0

    return {
        "total_predictions": total,
        "avg_predicted_price": legacy_avg,
        "min_predicted_price": legacy_min,
        "max_predicted_price": legacy_max,
        "recent_trend": list(reversed(recent_rows)),
        "mixed_currency": mixed_currency,
        "by_currency": by_currency,
        "currency_codes": active_codes,
    }


def save_feedback(
    rating: int,
    comment: str | None = None,
    history_id: int | None = None,
    actual_observed_price: float | None = None,
    user_id: int | None = None,
    db_path: Path | None = None,
    database_url: str | None = None,
    *,
    guest_token: str | None = None,
    enforce_isolation: bool = False,
) -> int:
    """Save user feedback on a prediction, validating history FK existence and ownership."""
    _ensure_db_ready(db_path=db_path, database_url=database_url)
    if rating < 1 or rating > 5:
        raise ValueError("Rating must be between 1 and 5.")

    prediction_id: int | None = None
    with get_db_adapter(db_path=db_path, database_url=database_url) as db:
        if history_id is not None:
            hist_row = db.fetchone(
                "SELECT id, user_id, guest_token, prediction_id FROM prediction_history WHERE id = ?",
                (int(history_id),),
            )
            if not hist_row:
                raise LookupError("Referenced prediction history record was not found.")

            owner_id = hist_row["user_id"]
            rec_guest = hist_row["guest_token"]
            if enforce_isolation:
                if owner_id is not None:
                    if user_id is None or int(owner_id) != int(user_id):
                        raise RecordForbiddenError(
                            "You do not have permission to submit feedback for this prediction record."
                        )
                elif user_id is None and rec_guest is not None and rec_guest != guest_token:
                    raise RecordForbiddenError("Session mismatch for this prediction record.")

            prediction_id = int(hist_row["prediction_id"]) if hist_row["prediction_id"] else None

        fb_id = db.insert_returning_id(
            """
            INSERT INTO feedback (user_id, prediction_id, history_id, rating, comment, actual_observed_price, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                prediction_id,
                int(history_id) if history_id is not None else None,
                int(rating),
                comment,
                actual_observed_price,
                utc_now_iso(),
            ),
        )
        db.commit()
        return fb_id
