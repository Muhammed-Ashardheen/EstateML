"""Dual-database connection adapter supporting SQLite and PostgreSQL (psycopg v3)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
from flask import current_app, has_app_context
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from config import Config


class DuplicateRecordError(Exception):
    """Database-agnostic exception raised when a UNIQUE constraint is violated."""


class DatabaseConfigurationError(RuntimeError):
    """Raised when DATABASE_URL uses an unsupported or malformed scheme."""


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted consistently as YYYY-MM-DDTHH:MM:SSZ."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def mask_database_url(url: str) -> str:
    """Redact password credentials from a database URI for safe diagnostics."""
    if not url or not url.strip():
        return ""
    try:
        parts = urlsplit(url.strip())
        if not parts.scheme:
            return "<invalid-database-url>"
        netloc = parts.netloc
        if "@" in netloc:
            userinfo, hostinfo = netloc.rsplit("@", 1)
            if ":" in userinfo:
                username, _ = userinfo.split(":", 1)
                netloc = f"{username}:***@{hostinfo}"
            else:
                netloc = f"{userinfo}@{hostinfo}"
        return urlunsplit((parts.scheme, netloc, parts.path, "", ""))
    except Exception:
        return "<redacted-database-url>"


def normalize_postgres_url(url: str) -> str:
    """Validate PostgreSQL URI scheme and normalize legacy postgres:// prefix."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]
    if not cleaned.startswith("postgresql://"):
        raise DatabaseConfigurationError(
            "Unsupported DATABASE_URL scheme. Expected 'postgresql://' (or leave empty for SQLite)."
        )
    return cleaned


def resolve_database_target(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> tuple[str, Path | None, str | None]:
    """Determine active database backend ('sqlite' or 'postgresql') and target endpoint."""
    if database_url is not None and str(database_url).strip():
        return "postgresql", None, normalize_postgres_url(str(database_url))

    if db_path is not None:
        return "sqlite", Path(db_path), None

    if has_app_context():
        cfg_url = str(current_app.config.get("DATABASE_URL") or "").strip()
        if cfg_url:
            return "postgresql", None, normalize_postgres_url(cfg_url)
        cfg_path = Path(current_app.config.get("DATABASE_PATH", Config.DATABASE_PATH))
        return "sqlite", cfg_path, None

    if Config.DATABASE_URL:
        return "postgresql", None, normalize_postgres_url(Config.DATABASE_URL)

    return "sqlite", Config.DATABASE_PATH, None


def translate_placeholders(sql: str, backend: str) -> str:
    """Convert '?' bind placeholders to '%s' for PostgreSQL while ignoring quoted string literals."""
    if backend != "postgresql" or "?" not in sql:
        return sql

    out: list[str] = []
    in_single_quote = False
    i = 0
    length = len(sql)
    while i < length:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_single_quote and i + 1 < length and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_single_quote = not in_single_quote
        elif ch == "?" and not in_single_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def normalize_row(row: Any) -> dict[str, Any]:
    """Convert a SQLite Row or psycopg dict_row into a JSON-safe dictionary with UTC ISO timestamps."""
    raw = dict(row)
    normalized: dict[str, Any] = {}
    for key, val in raw.items():
        if isinstance(val, datetime):
            if val.tzinfo is not None:
                val = val.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            else:
                val = val.replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        elif isinstance(val, date):
            val = val.isoformat()
        normalized[key] = val
    return normalized


def decode_json_field(raw: Any, default: Any) -> Any:
    """Safely decode a JSON column regardless of whether the driver returned str or JSONB list/dict."""
    if raw is None:
        return default
    if isinstance(raw, (list, dict)):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return default
        try:
            return json.loads(text)
        except Exception:
            return default
    return default


def _is_unique_violation(exc: Exception) -> bool:
    if isinstance(exc, psycopg.errors.UniqueViolation):
        return True
    sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    if sqlstate == "23505":
        return True
    if isinstance(exc, sqlite3.IntegrityError) and "unique" in str(exc).lower():
        return True
    return False


class DBAdapter:
    """Unified query execution wrapper over SQLite and PostgreSQL connections."""

    def __init__(self, raw_conn: Any, backend: str):
        self.raw_conn = raw_conn
        self.backend = backend

    def json_param(self, value: Any) -> Any:
        """Prepare a Python dict/list for storage in SQLite TEXT or PostgreSQL JSONB."""
        if value is None:
            return None
        if self.backend == "postgresql":
            return Jsonb(value)
        return json.dumps(value)

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> Any:
        """Execute a parameterized query, translating placeholders and normalizing unique errors."""
        prepared_sql = translate_placeholders(sql, self.backend)
        param_tuple = tuple(params)
        try:
            if self.backend == "postgresql":
                cur = self.raw_conn.cursor()
                cur.execute(prepared_sql, param_tuple)
                return cur
            return self.raw_conn.execute(prepared_sql, param_tuple)
        except (sqlite3.IntegrityError, psycopg.IntegrityError) as exc:
            if _is_unique_violation(exc):
                raise DuplicateRecordError("A record with this unique identifier already exists.") from exc
            raise

    def fetchone(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        if self.backend == "postgresql":
            cur.close()
        return normalize_row(row) if row is not None else None

    def fetchall(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        cur = self.execute(sql, params)
        rows = cur.fetchall()
        if self.backend == "postgresql":
            cur.close()
        return [normalize_row(r) for r in rows]

    def insert_returning_id(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> int:
        """Execute an INSERT ... RETURNING id statement across SQLite 3.35+ and PostgreSQL."""
        stripped = sql.strip().rstrip(";")
        if "returning " not in stripped.lower():
            stripped = f"{stripped} RETURNING id"
        row = self.fetchone(stripped, params)
        if not row or "id" not in row:
            raise RuntimeError("INSERT ... RETURNING id did not return a primary key.")
        return int(row["id"])

    def execute_rowcount(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> int:
        """Execute UPDATE/DELETE and return affected rowcount."""
        cur = self.execute(sql, params)
        count = int(cur.rowcount or 0)
        if self.backend == "postgresql":
            cur.close()
        return count

    def commit(self) -> None:
        self.raw_conn.commit()


@contextmanager
def get_db_adapter(
    db_path: Path | None = None,
    database_url: str | None = None,
) -> Iterator[DBAdapter]:
    """Open a managed SQLite or PostgreSQL database session without leaking credentials on failure."""
    backend, resolved_path, resolved_url = resolve_database_target(
        db_path=db_path, database_url=database_url
    )

    if backend == "postgresql":
        assert resolved_url is not None
        try:
            pg_conn = psycopg.connect(resolved_url, row_factory=dict_row, connect_timeout=5)
        except psycopg.Error:
            masked = mask_database_url(resolved_url)
            resolved_url = masked
            database_url = masked
            raise psycopg.OperationalError(
                f"PostgreSQL connection failed for target '{masked}'. Verify service readiness and credentials."
            ) from None
        try:
            yield DBAdapter(pg_conn, backend="postgresql")
        except Exception:
            pg_conn.rollback()
            raise
        finally:
            pg_conn.close()
    else:
        assert resolved_path is not None
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        sq_conn = sqlite3.connect(str(resolved_path), timeout=15.0)
        sq_conn.row_factory = sqlite3.Row
        sq_conn.execute("PRAGMA foreign_keys = ON")
        sq_conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield DBAdapter(sq_conn, backend="sqlite")
        except Exception:
            sq_conn.rollback()
            raise
        finally:
            sq_conn.close()
