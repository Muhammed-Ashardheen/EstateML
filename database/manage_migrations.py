"""Explicit database migration command for EstateML."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

from database.database import init_db, verify_schema_ready


def main() -> int:
    parser = argparse.ArgumentParser(description="EstateML explicit migration manager")
    parser.add_argument("--check", action="store_true", help="Only report pending migrations")
    parser.add_argument("--apply", action="store_true", help="Apply pending migrations")
    parser.add_argument("--database-url", default="", help="Explicit PostgreSQL DATABASE_URL")
    parser.add_argument("--database-path", default="", help="Explicit SQLite database path")
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    database_path = Path(args.database_path).resolve() if args.database_path else None
    database_url = (
        args.database_url.strip()
        if args.database_url.strip()
        else ("" if database_path else os.environ.get("DATABASE_URL", "").strip())
    )

    if not args.check and not args.apply:
        parser.error("Specify --check or --apply")
    if args.check and args.apply:
        parser.error("--check and --apply are mutually exclusive")

    pending = verify_schema_ready(
        database_url=database_url or None,
        db_path=database_path,
    )
    print("Pending migrations:", ", ".join(str(v) for v in pending) if pending else "none")

    if args.apply:
        if database_url:
            if "/estateml_test" in database_url:
                raise SystemExit("Refusing migration command against estateml_test.")
        applied = init_db(
            database_url=database_url or None,
            db_path=database_path,
        )
        print("Applied migrations:", ", ".join(applied) if applied else "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
