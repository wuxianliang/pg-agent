"""Throwaway PostgreSQL cluster for storage gates.

Every call creates a private PGDATA under ``tempfile.mkdtemp()`` and a unique
database, so gates never touch the developer's ``.pgdata`` or another running
server.  The cluster is stopped and removed even when a check fails.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import sys
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2 import sql

import pgembed

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
MIGRATIONS_DIR = REPO_ROOT / "migrations"

for _path in (str(REPO_ROOT), str(SRC_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from cogcode.storage.db import connect  # noqa: E402
from cogcode.storage.migrations import load_migrations  # noqa: E402

__all__ = ["MIGRATIONS_DIR", "REPO_ROOT", "fresh_database"]


def _create_extensions(conn: psycopg2.extensions.connection,
                       *, autocommit: bool) -> None:
    previous = conn.autocommit
    conn.autocommit = autocommit
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS gnomon")
            cur.execute("CREATE EXTENSION IF NOT EXISTS gnomon_c")
        if not autocommit:
            conn.commit()
    finally:
        conn.autocommit = previous


@contextlib.contextmanager
def fresh_database() -> Iterator[dict[str, Any]]:
    """Yield a migrated, extension-enabled test database.

    Keys: ``dsn``, ``pgdata``, ``server``, ``conn``, ``database``,
    ``migrations`` (versions applied now) and ``root`` (the temporary
    directory removed on exit).
    """
    root = Path(tempfile.mkdtemp(prefix="cogcode-pg-"))
    pgdata = root / "pgdata"
    database = f"cogcode_test_{os.getpid()}_{uuid.uuid4().hex[:12]}"
    server: pgembed.PostgresServer | None = None
    admin: psycopg2.extensions.connection | None = None
    conn: psycopg2.extensions.connection | None = None
    try:
        server = pgembed.get_server(
            pgdata,
            shared_preload_libraries=["gnomon_c"],
            settings={"gnomon.heartbeat_databases": "postgres"},
        )
        admin = psycopg2.connect(server.get_uri("postgres"))
        admin.autocommit = True
        _create_extensions(admin, autocommit=True)
        with admin.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database))
            )
        admin.close()
        admin = None

        dsn = server.get_uri(database)
        conn = connect(dsn)
        _create_extensions(conn, autocommit=False)
        applied = load_migrations(conn, MIGRATIONS_DIR)
        yield {
            "dsn": dsn,
            "pgdata": pgdata,
            "server": server,
            "conn": conn,
            "database": database,
            "migrations": applied,
            "root": root,
        }
    finally:
        if conn is not None:
            with contextlib.suppress(Exception):
                conn.rollback()
            with contextlib.suppress(Exception):
                conn.close()
            conn = None
        try:
            if admin is None and server is not None:
                admin = psycopg2.connect(server.get_uri("postgres"))
                admin.autocommit = True
            if admin is not None:
                with admin.cursor() as cur:
                    cur.execute(
                        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                            sql.Identifier(database)
                        )
                    )
        finally:
            if admin is not None:
                admin.close()
            try:
                if server is not None:
                    server.cleanup()
            finally:
                shutil.rmtree(root, ignore_errors=True)
