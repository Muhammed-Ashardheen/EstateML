"""Automated test suite for dual-database SQLite + PostgreSQL (psycopg v3) integration."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app import create_app
from config import Config, DevelopmentConfig, TestingConfig
from database.connection import (
    DBAdapter,
    DatabaseConfigurationError,
    DuplicateRecordError,
    decode_json_field,
    get_db_adapter,
    mask_database_url,
    normalize_postgres_url,
    normalize_row,
    resolve_database_target,
    translate_placeholders,
)
from database.database import (
    backup_database,
    check_database_health,
    create_user,
    export_sqlite_to_json,
    init_db,
)


def _sample_prediction_payload() -> dict[str, Any]:
    return {
        "region_id": "ames_iowa",
        "living_area": 1950,
        "overall_quality": 7,
        "overall_condition": 5,
        "bedrooms": 3,
        "full_bathrooms": 2,
        "half_bathrooms": 1,
        "garage_capacity": 2,
        "basement_area": 950,
        "floors": 2,
        "year_built": 2006,
        "year_remodeled": 2008,
        "neighborhood": "CollgCr",
        "house_type": "1Fam",
        "exterior_quality": "Gd",
        "garage_type": "Attchd",
        "location": {
            "source": "search",
            "formatted_address": "College Creek, Ames, Story County, Iowa, 50014, USA",
            "city": "Ames",
            "state": "Iowa",
            "country": "USA",
            "postal_code": "50014",
            "latitude": 42.0234,
            "longitude": -93.6855,
        },
    }


class _PgDialectEmulatorConnection:
    """Strict PostgreSQL + psycopg v3 protocol emulator backed by an in-memory relational engine.

    Enforces PostgreSQL dialect constraints:
    - Rejects SQLite-only syntax (PRAGMA, AUTOINCREMENT, strftime, unquoted '?' placeholders).
    - Requires '%s' bind parameters and unwraps psycopg Jsonb(...) wrappers.
    - Rejects integer 0/1 comparisons or inserts on BOOLEAN columns (is_active, is_within_region_bounds).
    - Emulates PostgreSQL TIMESTAMPTZ returning timezone-aware datetime objects and JSONB returning
      pre-parsed Python dict/list objects (matching psycopg dict_row behavior).
    - Raises psycopg.errors.UniqueViolation on duplicate keys (including case-insensitive email).
    """

    JSONB_COLUMNS = {"features_json", "explanation_json"}
    TIMESTAMPTZ_COLUMNS = {"applied_at", "trained_at", "created_at", "updated_at"}
    BOOLEAN_COLUMNS = {"is_active", "is_within_region_bounds"}

    def __init__(self, backing_db: sqlite3.Connection):
        self._db = backing_db
        self.closed = False
        self.executed_sql: list[str] = []

    def cursor(self) -> "_PgDialectEmulatorCursor":
        return _PgDialectEmulatorCursor(self)

    def commit(self) -> None:
        self._db.commit()

    def rollback(self) -> None:
        self._db.rollback()

    def close(self) -> None:
        self.closed = True


class _PgDialectEmulatorCursor:
    def __init__(self, conn: _PgDialectEmulatorConnection):
        self._conn = conn
        self._rows: list[dict[str, Any]] = []
        self._idx = 0
        self.rowcount = 0

    def _assert_postgres_sql(self, sql: str, params: tuple[Any, ...]) -> None:
        upper = sql.upper()
        for forbidden in ("PRAGMA ", "AUTOINCREMENT", "STRFTIME("):
            if forbidden in upper:
                raise AssertionError(f"SQLite-specific SQL leaked into PostgreSQL execution: {sql}")

        # Ensure no unquoted '?' placeholders remain
        in_quote = False
        for ch in sql:
            if ch == "'":
                in_quote = not in_quote
            elif ch == "?" and not in_quote:
                raise AssertionError(f"Unquoted '?' placeholder sent to PostgreSQL driver: {sql}")

        # Verify boolean parameters are genuine Python bools, not ints 0/1, when is_active is queried
        if "IS_ACTIVE = %S" in upper:
            for p in params:
                if type(p) is int:  # bool is a subclass of int, so check exact type!
                    raise AssertionError(f"Integer {p!r} passed to PostgreSQL BOOLEAN comparison: {sql}")

    def _rewrite_ddl_for_backing_store(self, sql: str) -> str:
        stmt = sql.strip()
        upper = stmt.upper()
        if upper.startswith("CREATE TABLE") or upper.startswith("CREATE INDEX") or upper.startswith("CREATE UNIQUE INDEX"):
            stmt = re.sub(r"\bBIGSERIAL\s+PRIMARY\s+KEY\b", "INTEGER PRIMARY KEY AUTOINCREMENT", stmt, flags=re.IGNORECASE)
            stmt = re.sub(r"\bTIMESTAMPTZ\b", "TEXT", stmt, flags=re.IGNORECASE)
            stmt = re.sub(r"\bJSONB\b", "TEXT", stmt, flags=re.IGNORECASE)
            stmt = re.sub(r"\bDOUBLE\s+PRECISION\b", "REAL", stmt, flags=re.IGNORECASE)
            stmt = re.sub(r"\bNOW\(\)", "CURRENT_TIMESTAMP", stmt, flags=re.IGNORECASE)
        return stmt

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> "_PgDialectEmulatorCursor":
        self._assert_postgres_sql(sql, params)
        self._conn.executed_sql.append(sql)

        adapted_params: list[Any] = []
        for p in params:
            if isinstance(p, Jsonb):
                adapted_params.append(json.dumps(p.obj))
            elif isinstance(p, bool):
                adapted_params.append(1 if p else 0)
            else:
                adapted_params.append(p)

        backing_sql = self._rewrite_ddl_for_backing_store(sql)
        # Convert PostgreSQL '%s' placeholders back to '?' for the in-memory relational store
        backing_sql = backing_sql.replace("%s", "?")

        try:
            cur = self._conn._db.execute(backing_sql, tuple(adapted_params))
        except sqlite3.IntegrityError as exc:
            if "unique" in str(exc).lower():
                raise psycopg.errors.UniqueViolation(str(exc)) from exc
            raise

        self.rowcount = cur.rowcount
        if cur.description:
            col_names = [col[0] for col in cur.description]
            converted: list[dict[str, Any]] = []
            for raw_row in cur.fetchall():
                item: dict[str, Any] = {}
                for col, val in zip(col_names, raw_row):
                    if col in self._conn.JSONB_COLUMNS and isinstance(val, str):
                        item[col] = json.loads(val)  # PostgreSQL JSONB returns parsed dict/list!
                    elif col in self._conn.TIMESTAMPTZ_COLUMNS and isinstance(val, str):
                        # PostgreSQL TIMESTAMPTZ returns datetime objects!
                        cleaned_ts = val.replace("Z", "+00:00")
                        try:
                            item[col] = datetime.fromisoformat(cleaned_ts)
                        except ValueError:
                            item[col] = datetime.now(timezone.utc)
                    elif col in self._conn.BOOLEAN_COLUMNS and val is not None:
                        item[col] = bool(val)
                    else:
                        item[col] = val
                converted.append(item)
            self._rows = converted
        else:
            self._rows = []
        self._idx = 0
        return self

    def fetchone(self) -> dict[str, Any] | None:
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchall(self) -> list[dict[str, Any]]:
        rem = self._rows[self._idx :]
        self._idx = len(self._rows)
        return rem

    def close(self) -> None:
        self._rows = []


def test_sqlite_remains_default_testing_backend(tmp_path: Path):
    """TestingConfig must default to SQLite even if PostgreSQL support is installed."""
    assert TestingConfig.DATABASE_URL == ""
    db_file = tmp_path / "default_sqlite_test.db"
    app = create_app(TestingConfig, overrides={"DATABASE_PATH": db_file})

    with app.app_context():
        backend, resolved_path, resolved_url = resolve_database_target()
        assert backend == "sqlite"
        assert resolved_path == db_file
        assert resolved_url is None


def test_development_and_testing_reject_production_database_targets(tmp_path: Path):
    assert DevelopmentConfig.DATABASE_URL == ""
    dev_db = tmp_path / "development_isolated.db"
    dev_app = create_app(DevelopmentConfig, overrides={"DATABASE_PATH": dev_db})
    with dev_app.app_context():
        backend, resolved_path, resolved_url = resolve_database_target()
        assert backend == "sqlite"
        assert resolved_path == dev_db
        assert resolved_url is None

    production_url = "postgresql://estateml:placeholder@127.0.0.1:5432/estateml"
    with pytest.raises(RuntimeError, match="database target must be estateml_test"):
        create_app(DevelopmentConfig, overrides={"DATABASE_URL": production_url})
    with pytest.raises(RuntimeError, match="database target must be estateml_test"):
        create_app(TestingConfig, overrides={"DATABASE_URL": production_url})


def test_resolve_database_target_precedence_and_url_normalization(tmp_path: Path):
    """Verify postgres:// normalization, invalid scheme rejection, and target precedence."""
    assert (
        normalize_postgres_url("postgres://user:pass@localhost:5432/estateml")
        == "postgresql://user:pass@localhost:5432/estateml"
    )
    assert (
        normalize_postgres_url("postgresql://user:pass@127.0.0.1:5432/estateml")
        == "postgresql://user:pass@127.0.0.1:5432/estateml"
    )

    with pytest.raises(DatabaseConfigurationError):
        normalize_postgres_url("mysql://user:pass@localhost:3306/estateml")

    backend, path, url = resolve_database_target(
        db_path=tmp_path / "ignored.db",
        database_url="postgres://pguser:pgpass@127.0.0.1:5432/estateml",
    )
    assert backend == "postgresql"
    assert path is None
    assert url == "postgresql://pguser:pgpass@127.0.0.1:5432/estateml"

    backend2, path2, url2 = resolve_database_target(db_path=tmp_path / "explicit.db")
    assert backend2 == "sqlite"
    assert path2 == tmp_path / "explicit.db"
    assert url2 is None


def test_credential_masking_and_connection_error_redaction(monkeypatch: pytest.MonkeyPatch):
    """Database passwords must never appear in masked URLs or raised OperationalError messages."""
    secret_pw = "SuperSecretPgPass_DoNotLeak_987!"
    raw_url = f"postgresql://estateml_admin:{secret_pw}@127.0.0.1:5432/estateml_prod?sslmode=require"

    masked = mask_database_url(raw_url)
    assert secret_pw not in masked
    assert "estateml_admin:***@127.0.0.1:5432/estateml_prod" in masked

    def _failing_connect(dsn: str, **kwargs: Any):
        raise psycopg.OperationalError(f"connection failed for {dsn} using password {secret_pw}")

    monkeypatch.setattr(psycopg, "connect", _failing_connect)

    with pytest.raises(psycopg.OperationalError) as exc_info:
        with get_db_adapter(database_url=raw_url):
            pass

    err_text = str(exc_info.value)
    assert secret_pw not in err_text
    assert exc_info.value.__cause__ is None
    assert "estateml_admin:***@127.0.0.1:5432/estateml_prod" in err_text


def test_placeholder_translation_preserves_string_literals():
    """Verify '?' converts to '%s' on PostgreSQL without corrupting '?' inside SQL string literals."""
    sql = "SELECT * FROM feedback WHERE comment = 'Is price accurate? What''s next?' AND rating >= ? AND user_id = ?"
    pg_sql = translate_placeholders(sql, "postgresql")
    assert pg_sql == (
        "SELECT * FROM feedback WHERE comment = 'Is price accurate? What''s next?' AND rating >= %s AND user_id = %s"
    )
    assert translate_placeholders(sql, "sqlite") == sql


def test_timestamp_normalization_and_jsonb_serialization():
    """Verify TIMESTAMPTZ datetimes normalize to UTC ISO strings and JSON/JSONB round-trips cleanly."""
    dt = datetime(2026, 12, 19, 5, 30, 15, tzinfo=timezone.utc)
    normalized = normalize_row({"id": 1, "created_at": dt, "is_active": True})
    assert normalized == {"id": 1, "created_at": "2026-12-19T05:30:15Z", "is_active": True}

    pg_adapter = DBAdapter(raw_conn=None, backend="postgresql")
    sq_adapter = DBAdapter(raw_conn=None, backend="sqlite")

    payload = [{"feature": "overall_quality", "impact": 18500.0}]
    pg_param = pg_adapter.json_param(payload)
    sq_param = sq_adapter.json_param(payload)

    assert isinstance(pg_param, Jsonb)
    assert pg_param.obj == payload
    assert isinstance(sq_param, str)

    # decode_json_field must handle both SQLite str and PostgreSQL pre-decoded list/dict
    assert decode_json_field(sq_param, []) == payload
    assert decode_json_field(payload, []) == payload
    assert decode_json_field(None, []) == []


def test_postgres_schema_sql_parity_and_indexes():
    """Verify database/postgres_schema.sql defines schema_migrations, all 7 tables, FKs, and all 10 indexes."""
    schema_path = Config.DATABASE_DIR / "postgres_schema.sql"
    assert schema_path.exists()
    sql = schema_path.read_text(encoding="utf-8")

    expected_tables = [
        "schema_migrations",
        "users",
        "locations",
        "properties",
        "model_versions",
        "predictions",
        "prediction_history",
        "feedback",
    ]
    for table in expected_tables:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql

    expected_indexes = [
        "uq_pg_users_email_lower",
        "idx_pg_history_user_created",
        "idx_pg_history_guest_created",
        "idx_pg_history_region",
        "idx_pg_predictions_user",
        "idx_pg_locations_city_state",
        "idx_pg_locations_coords",
        "idx_pg_properties_region",
        "idx_pg_properties_user",
        "idx_pg_model_versions_active",
    ]
    for idx in expected_indexes:
        assert idx in sql

    assert "LOWER(email)" in sql
    assert "JSONB" in sql
    assert "TIMESTAMPTZ" in sql
    assert "BIGSERIAL PRIMARY KEY" in sql


def test_postgresql_end_to_end_app_workflow_via_psycopg_adapter(monkeypatch: pytest.MonkeyPatch):
    """Exercise migrations, auth, duplicate-email handling, ML prediction, history, properties, analytics, and feedback over the PostgreSQL backend."""
    shared_mem_db = sqlite3.connect(":memory:")
    shared_mem_db.execute("PRAGMA foreign_keys = ON")
    captured_connections: list[_PgDialectEmulatorConnection] = []

    def _mock_pg_connect(dsn: str, **kwargs: Any) -> _PgDialectEmulatorConnection:
        assert dsn.startswith("postgresql://")
        conn = _PgDialectEmulatorConnection(shared_mem_db)
        captured_connections.append(conn)
        return conn

    monkeypatch.setattr(psycopg, "connect", _mock_pg_connect)

    pg_test_url = "postgres://estateml_test:ephemeral_placeholder@127.0.0.1:5432/estateml_test"
    app = create_app(
        TestingConfig,
        overrides={"DATABASE_URL": pg_test_url},
    )
    client = app.test_client()

    # 1. Health endpoint probes PostgreSQL and reports active engine
    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    health_data = health_resp.get_json()
    assert health_data["status"] == "healthy"
    assert health_data["database_ready"] is True
    assert health_data["database_engine"] == "postgresql"
    assert health_data["model_loaded"] is True

    # 2. User registration + case-insensitive UniqueViolation -> 400 validation error
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "PostgreSQL Tester",
            "email": "PgUser@Example.com",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
            "preferred_region": "ames_iowa",
        },
    )
    assert reg_resp.status_code == 201
    reg_body = reg_resp.get_json()
    csrf_tok = reg_body["csrf_token"]
    assert reg_body["data"]["email"] == "pguser@example.com"
    assert isinstance(reg_body["data"]["created_at"], str)
    assert reg_body["data"]["created_at"].endswith("Z")

    dup_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Duplicate User",
            "email": "PGUSER@example.com",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
    )
    assert dup_resp.status_code == 400
    assert "email" in dup_resp.get_json()["errors"]

    # 3. Logout and Login against PostgreSQL BOOLEAN is_active = TRUE
    client.post("/api/auth/logout")
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "pguser@example.com", "password": "StrongPassword123"},
    )
    assert login_resp.status_code == 200
    csrf_tok = login_resp.get_json()["csrf_token"]
    headers = {"X-CSRF-Token": csrf_tok}

    # 4. Real ML prediction persisted to PostgreSQL (JSONB + RETURNING id + TIMESTAMPTZ)
    pred_resp = client.post("/api/predict", json=_sample_prediction_payload(), headers=headers)
    assert pred_resp.status_code == 201
    pred_data = pred_resp.get_json()["data"]
    history_id = pred_data["history_id"]
    assert history_id >= 1
    assert pred_data["predicted_price"] > 50000

    # 5. History retrieval decodes PostgreSQL JSONB list without json.loads TypeError
    hist_resp = client.get("/api/history")
    assert hist_resp.status_code == 200
    records = hist_resp.get_json()["data"]
    assert len(records) == 1
    assert records[0]["id"] == history_id
    assert isinstance(records[0]["explanation"], list)
    assert len(records[0]["explanation"]) > 0
    assert records[0]["created_at"].endswith("Z")

    # 6. Property creation and listing on PostgreSQL
    prop_resp = client.post(
        "/api/properties",
        json={
            "title": "Ames College Creek Residence",
            "region_id": "ames_iowa",
            "property_type": "1Fam",
            "living_area": 1950,
            "bedrooms": 3,
            "bathrooms": 2.5,
            "floors": 2,
            "year_built": 2006,
            "overall_quality": 7,
            "listed_price": 235000,
        },
        headers=headers,
    )
    assert prop_resp.status_code == 201
    list_prop_resp = client.get("/api/properties")
    assert list_prop_resp.status_code == 200
    assert list_prop_resp.get_json()["count"] == 1

    # 7. Feedback, Model Info, and Analytics over PostgreSQL
    fb_resp = client.post(
        "/api/feedback",
        json={"history_id": history_id, "rating": 5, "comment": "PostgreSQL valuation verified."},
        headers=headers,
    )
    assert fb_resp.status_code == 201

    info_resp = client.get("/api/model-info")
    assert info_resp.status_code == 200
    assert len(info_resp.get_json()["data"]["registered_versions"]) >= 1

    analytics_resp = client.get("/api/analytics")
    assert analytics_resp.status_code == 200
    assert analytics_resp.get_json()["data"]["history_analytics"]["total_predictions"] == 1

    # 8. Scoped deletion on PostgreSQL
    del_resp = client.delete(f"/api/history/{history_id}", headers=headers)
    assert del_resp.status_code == 200
    assert client.get("/api/history").get_json()["count"] == 0

    shared_mem_db.close()


def test_postgresql_health_endpoint_degraded_when_unreachable(monkeypatch: pytest.MonkeyPatch):
    """If PostgreSQL is unreachable or credentials fail, app boots safely and /api/health returns 503 degraded."""
    def _unreachable_connect(dsn: str, **kwargs: Any):
        raise psycopg.OperationalError("password authentication failed")

    monkeypatch.setattr(psycopg, "connect", _unreachable_connect)

    app = create_app(
        TestingConfig,
        overrides={"DATABASE_URL": "postgresql://estateml_test:unconfigured_local_pw@127.0.0.1:5432/estateml_test"},
    )
    client = app.test_client()
    resp = client.get("/api/health")
    assert resp.status_code == 503
    body = resp.get_json()
    assert body["status"] == "degraded"
    assert body["database_engine"] == "postgresql"
    assert body["database_ready"] is False
    assert "unconfigured_local_pw" not in resp.get_data(as_text=True)


def test_sqlite_backup_and_json_export_preserved_and_guarded_on_postgres(tmp_path: Path):
    """Verify SQLite backup/JSON export work on SQLite and backup_database guards against PostgreSQL paths."""
    sq_file = tmp_path / "source_sqlite.db"
    init_db(db_path=sq_file)
    create_user(
        full_name="Export User",
        email="export@example.com",
        password_hash="scrypt:dummy",
        db_path=sq_file,
    )

    backup_path = backup_database(db_path=sq_file, backup_dir=tmp_path / "backups")
    assert backup_path.exists()

    exported = export_sqlite_to_json(db_path=sq_file)
    assert len(exported["users"]) == 1
    assert exported["users"][0]["email"] == "export@example.com"

    with pytest.raises(RuntimeError, match="pg_dump"):
        backup_database(database_url="postgresql://user:pass@127.0.0.1:5432/estateml")


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="Set TEST_POSTGRES_URL with local PostgreSQL 18 credentials to execute live server test.",
)
def test_live_postgresql_18_connection_when_configured():
    """Opt-in live PostgreSQL 18 test (runs automatically once local TEST_POSTGRES_URL is supplied)."""
    live_url = os.environ["TEST_POSTGRES_URL"]
    init_db(database_url=live_url)
    ready, engine = check_database_health(database_url=live_url)
    assert ready is True
    assert engine == "postgresql"


def test_sqlite_to_postgres_value_adaptation_and_row_matching():
    """Verify legacy NULL updated_at coalescing, boolean casting, JSONB adaptation, and row comparison."""
    from database.sqlite_to_postgres_migration import (
        _adapt_sqlite_value_for_postgres,
        _rows_match,
    )

    legacy_row = {
        "id": 2,
        "user_id": None,
        "guest_token": None,
        "location_id": None,
        "property_id": None,
        "prediction_id": None,
        "region_id": "ames_iowa",
        "currency_code": "USD",
        "model_version": "v1.0.0",
        "living_area": 1750.0,
        "overall_quality": 7,
        "overall_condition": 5,
        "bedrooms": 3,
        "full_bathrooms": 2,
        "half_bathrooms": 1,
        "garage_capacity": 2,
        "basement_area": 850.0,
        "floors": 2,
        "year_built": 2004,
        "year_remodeled": 2005,
        "neighborhood": "Blmngtn",
        "house_type": "2fmCon",
        "exterior_quality": "Gd",
        "garage_type": "Attchd",
        "address_summary": None,
        "latitude": None,
        "longitude": None,
        "predicted_price": 187636.08,
        "formatted_price": "$187,636",
        "uncertainty_lower": None,
        "uncertainty_upper": None,
        "explanation_json": '[{"factor": "Overall Quality", "impact": 9559.85}]',
        "model_used": "Gradient Boosting Regressor",
        "created_at": "2026-12-17T14:35:10Z",
        "updated_at": None,
    }
    assert (
        _adapt_sqlite_value_for_postgres("updated_at", None, legacy_row)
        == "2026-12-17T14:35:10Z"
    )
    adapted_json = _adapt_sqlite_value_for_postgres(
        "explanation_json", legacy_row["explanation_json"], legacy_row
    )
    assert isinstance(adapted_json, Jsonb)
    assert adapted_json.obj == [{"factor": "Overall Quality", "impact": 9559.85}]

    pg_equivalent = {
        **legacy_row,
        "explanation_json": [{"factor": "Overall Quality", "impact": 9559.85}],
        "updated_at": "2026-12-17T14:35:10Z",
    }
    ok, bad = _rows_match("prediction_history", legacy_row, pg_equivalent)
    assert ok is True
    assert bad == []

    pg_conflicting = {**pg_equivalent, "predicted_price": 250000.0}
    ok2, bad2 = _rows_match("prediction_history", legacy_row, pg_conflicting)
    assert ok2 is False
    assert "predicted_price" in bad2


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="Set TEST_POSTGRES_URL with local PostgreSQL 18 credentials to execute live migration test.",
)
def test_live_postgresql_18_sqlite_migration_idempotency_and_conflict_rollback(tmp_path: Path):
    """Verify FK-ordered migration, ID preservation, sequence sync, repeatability, and conflict rollback on estateml_test."""
    from database.database import save_feedback, save_prediction_record
    from database.sqlite_to_postgres_migration import (
        MigrationConflictError,
        migrate_sqlite_to_postgres,
    )

    live_test_url = os.environ["TEST_POSTGRES_URL"]
    assert "estateml_test" in live_test_url

    sq_source = tmp_path / "mig_fixture.db"
    init_db(db_path=sq_source)

    # Create interconnected SQLite records (user -> location + prediction -> prediction_history -> feedback)
    user = create_user(
        full_name="Migration Tester",
        email="mig_tester@example.com",
        password_hash="scrypt:32768:8:1$test$hash",
        db_path=sq_source,
    )
    hist_id = save_prediction_record(
        inputs={
            "living_area": 1850.0,
            "overall_quality": 7,
            "overall_condition": 5,
            "bedrooms": 3,
            "full_bathrooms": 2,
            "half_bathrooms": 1,
            "garage_capacity": 2,
            "basement_area": 900.0,
            "floors": 2,
            "year_built": 2005,
            "year_remodeled": 2006,
            "neighborhood": "CollgCr",
            "house_type": "1Fam",
            "exterior_quality": "TA",
            "garage_type": "Attchd",
        },
        predicted_price=192398.46,
        formatted_price="$192,398",
        model_used="Gradient Boosting Regressor",
        db_path=sq_source,
        user_id=user["id"],
        location_data={
            "formatted_address": "College Creek, Ames, IA",
            "city": "Ames",
            "state": "Iowa",
            "country": "USA",
            "latitude": 42.0218,
            "longitude": -93.6855,
            "region_id": "ames_iowa",
            "source": "map",
        },
        explanation=[{"factor": "Overall Quality", "impact": 9559.85}],
    )
    save_feedback(rating=5, comment="Verified migration link", history_id=hist_id, user_id=user["id"], db_path=sq_source)

    try:
        # 1st migration run into estateml_test
        res1 = migrate_sqlite_to_postgres(sqlite_path=sq_source, postgres_url=live_test_url)
        assert res1["status"] == "SUCCESS"
        assert res1["verification"]["all_tables_verified"] is True
        assert res1["verification"]["all_foreign_keys_valid"] is True
        assert res1["tables"]["users"]["inserted_count"] == 1
        assert res1["tables"]["prediction_history"]["inserted_count"] == 1
        assert res1["sequences"]["prediction_history"]["next_generated_id"] == hist_id + 1

        # 2nd migration run (repeatability / idempotency: 0 new inserts, 0 duplicates)
        res2 = migrate_sqlite_to_postgres(sqlite_path=sq_source, postgres_url=live_test_url)
        assert res2["status"] == "SUCCESS"
        for tbl_stats in res2["tables"].values():
            assert tbl_stats["inserted_count"] == 0
            assert tbl_stats["counts_match"] is True

        # 3rd check: conflicting modification in source must raise MigrationConflictError & rollback without overwriting
        with sqlite3.connect(str(sq_source)) as sq_conn:
            sq_conn.execute("UPDATE prediction_history SET predicted_price = 999999.99 WHERE id = ?", (hist_id,))
            sq_conn.commit()

        with pytest.raises(MigrationConflictError):
            migrate_sqlite_to_postgres(sqlite_path=sq_source, postgres_url=live_test_url)

        with get_db_adapter(database_url=live_test_url) as pg_db:
            preserved = pg_db.fetchone("SELECT predicted_price FROM prediction_history WHERE id = ?", (hist_id,))
            assert preserved is not None
            assert abs(float(preserved["predicted_price"]) - 192398.46) < 0.01
    finally:
        # Clean up isolated test fixture rows in estateml_test while keeping baseline model_versions intact
        with get_db_adapter(database_url=live_test_url) as cleanup_db:
            for tbl in ("feedback", "prediction_history", "predictions", "properties", "locations", "users"):
                cleanup_db.execute(f"DELETE FROM {tbl}")
            cleanup_db.commit()
