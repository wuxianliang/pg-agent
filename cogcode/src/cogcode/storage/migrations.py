"""Forward-only SQL migration runner (blueprint §5.1, §10.2).

Each ``*.sql`` file is applied exactly once, in filename order, inside its own
transaction.  The ``cogcode.schema_migrations`` ledger is written in the same
transaction as the file it records, so a failed migration leaves neither a
partial schema nor a ledger row.  Re-running the loader is a no-op.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from psycopg2.extensions import connection as PgConnection

from .db import transaction

__all__ = ["DEFAULT_MIGRATIONS_DIR", "load_migrations"]

#: ``migrations/`` sits next to ``src/`` in the repository checkout.
DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"

_VERSION_RE = re.compile(r"^(?P<number>[0-9]{4})_.+\.sql$")

_BOOTSTRAP = """
CREATE SCHEMA IF NOT EXISTS cogcode;
CREATE TABLE IF NOT EXISTS cogcode.schema_migrations (
    version text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"""


def _migration_files(migrations_dir: Path) -> tuple[Path, ...]:
    if not migrations_dir.is_dir():
        raise FileNotFoundError(f"migrations directory not found: {migrations_dir}")
    files: list[Path] = []
    seen_numbers: dict[str, str] = {}
    for path in sorted(migrations_dir.glob("*.sql")):
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"migration is not a regular file: {path}")
        match = _VERSION_RE.fullmatch(path.name)
        if match is None:
            raise ValueError(f"migration filename must be NNNN_name.sql: {path.name}")
        number = match.group("number")
        if number in seen_numbers:
            raise ValueError(
                f"duplicate migration number {number}: "
                f"{seen_numbers[number]} and {path.name}"
            )
        seen_numbers[number] = path.name
        files.append(path)
    if not files:
        raise ValueError(f"no migrations found in {migrations_dir}")
    return tuple(files)


def _scalar_list(rows: list[Any]) -> set[str]:
    values: set[str] = set()
    for row in rows:
        if isinstance(row, Mapping):
            values.add(str(row["version"]))
        else:
            values.add(str(row[0]))
    return values


def load_migrations(
    conn: PgConnection,
    migrations_dir: str | Path | None = None,
) -> tuple[str, ...]:
    """Apply all pending migrations and return the versions applied now.

    ``conn`` must be a non-autocommit connection.  The caller keeps ownership
    of the session; this function commits each applied migration (and the
    ledger row that records it) but does not close the connection.
    """
    if conn.autocommit:
        raise ValueError("load_migrations requires a non-autocommit connection")
    directory = (
        DEFAULT_MIGRATIONS_DIR if migrations_dir is None else Path(migrations_dir)
    )
    files = _migration_files(directory)

    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute(_BOOTSTRAP)

    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute("SELECT version FROM cogcode.schema_migrations")
            applied = _scalar_list(cur.fetchall())

    newly_applied: list[str] = []
    for path in files:
        if path.name in applied:
            continue
        sql_text = path.read_text(encoding="utf-8")
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(sql_text)
                cur.execute(
                    "INSERT INTO cogcode.schema_migrations (version) VALUES (%s)",
                    (path.name,),
                )
        newly_applied.append(path.name)

    return tuple(newly_applied)
