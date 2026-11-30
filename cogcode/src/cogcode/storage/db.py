"""PostgreSQL connection and transaction primitives (blueprint §11).

Every storage service shares this module so that canonical JSON adaptation,
transaction boundaries and advisory locks behave identically.  The connection
uses :class:`psycopg2.extras.RealDictCursor`; callers may pass its cursors
directly to the repository helpers.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg2
from psycopg2 import extras
from psycopg2.extensions import connection as PgConnection

from ..domain.canonical import canonical_json

__all__ = [
    "advisory_lock",
    "connect",
    "isolated",
    "jsonb",
    "parse_jsonb",
    "set_local",
    "transaction",
]

#: Session search path for domain services.  The schema may not exist yet (for
#: example on an admin connection), which PostgreSQL accepts.
SEARCH_PATH = "cogcode, public"


class _CanonicalJson(extras.Json):
    """Adapt a Python value as ``jsonb`` using the shared canonical encoder."""

    def __init__(self, value: Any):
        super().__init__(value, dumps=canonical_json)


def jsonb(value: Any) -> extras.Json:
    """Return a psycopg2 adapter that serializes ``value`` canonically.

    ``canonical_json`` is the single serialization implementation in the
    package, so a database round-trip preserves the content hash.
    """
    return _CanonicalJson(value)


def parse_jsonb(value: Any) -> Any:
    """Parse a JSON text value; already-decoded values pass through.

    psycopg2 decodes ``jsonb`` columns automatically, so this is only needed
    when reading a text/bytea column or a stored response explicitly.
    """
    if isinstance(value, extras.Json):
        value = value.adapted
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        value = bytes(value).decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            # A JSON string scalar is already decoded by psycopg2 to ``str``;
            # only parse text that is actually valid JSON.
            return value
    return value


def connect(dsn: str) -> PgConnection:
    """Open a non-autocommit connection with dict rows and the domain path."""
    conn = psycopg2.connect(dsn, cursor_factory=extras.RealDictCursor)
    conn.autocommit = False
    with conn.cursor() as cur:
        cur.execute("SET search_path TO " + SEARCH_PATH)
    conn.commit()
    return conn


@contextmanager
def transaction(conn: PgConnection) -> Iterator[PgConnection]:
    """Commit on success, roll back on any exception, and yield ``conn``."""
    if conn.autocommit:
        raise ValueError("transaction() requires a non-autocommit connection")
    try:
        yield conn
    except BaseException:
        conn.rollback()
        raise
    else:
        conn.commit()


@contextmanager
def isolated(dsn: str) -> Iterator[PgConnection]:
    """Yield a fresh connection and close it without committing.

    Callers make commit boundaries explicit with :func:`transaction`; on exit
    any uncommitted work is rolled back and the session is closed.
    """
    conn = connect(dsn)
    try:
        yield conn
    finally:
        try:
            conn.rollback()
        except psycopg2.Error:
            pass
        conn.close()


def set_local(conn: PgConnection, key: str, value: Any) -> None:
    """Set a transaction-local GUC (``SET LOCAL`` equivalent).

    Used for request-scoped identity such as ``cogcode.actor_id``.  The value
    is converted to text; PostgreSQL applies it only to the current
    transaction.
    """
    if not isinstance(key, str) or not key:
        raise ValueError("set_local requires a non-empty setting name")
    text = "" if value is None else str(value)
    with conn.cursor() as cur:
        cur.execute("SELECT set_config(%s, %s, true)", (key, text))


def advisory_lock(conn: PgConnection, key: str) -> None:
    """Take a transaction-scoped advisory lock for ``key``.

    The lock is released automatically at COMMIT/ROLLBACK.  The hash function
    is the one named by the blueprint so every caller shares the same lock
    namespace.
    """
    if not isinstance(key, str) or not key:
        raise ValueError("advisory_lock requires a non-empty key")
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (key,),
        )
