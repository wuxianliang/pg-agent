"""ctypes binding to the scratch-copied PostgreSQL 18.4 libpq for the W5 spike.

W5 Lane A owns this scratch-only ctypes layer.  It is adapted from the
W3/W4 copied-libpq harness pattern, with non-blocking query dispatch retained
so narrow tests can exercise real PQcancel/outer-abort behavior without
sharing one PGconn across threads.  It adds no third-party dependency.

Public surface (machine-readable summary in ``API_VERSION``/``PUBLIC_API``):

- ``CopiedLibpq(library_path)`` – loads the copied libpq, binds prototypes.
  ``connect(socket_dir, port, dbname, user, application_name, connect_timeout_s)``
  opens one physical connection.  ``version()``, ``threadsafe()``.
- ``LibpqConnection`` – one thread per connection at a time.
  - synchronous: ``execute(sql) -> QueryResult``, ``scalar(sql)``,
    ``execute_script((label, sql), ...) -> list[(label, QueryResult)]``
  - non-blocking: ``send_query(sql)`` (bytes flushed to the socket),
    ``poll_result() -> QueryResult | None``, ``wait_result(deadline) -> QueryResult``
    (monotonic deadline; raises ``QueryTimeout`` while the statement is still
    running on the server), ``pending`` flag.
  - lifecycle: ``cancel()`` (libpq ``PQcancel``; owning thread only; returns a
    small evidence dict), ``close()``, ``closed``, ``broken`` (set when libpq
    reports a lost connection so the evidence writer can demand backend-exit
    confirmation), ``facts()``, ``safe_close()``.
  - facts: ``backend_pid()``, ``server_version()``, ``transaction_status()``,
    ``transaction_status_name()``, ``connection_status()``, ``application_name``,
    ``session_user``, ``current_user`` (filled by ``refresh_identity()``).
- ``QueryResult`` – ``ok``, ``status_name``, ``rows`` (list of list[str|None]),
  ``row_dicts()``, ``fields``, ``sqlstate``, ``error_message``,
  ``error_fields`` (severity/sqlstate/message/detail/hint/context),
  ``command_status``, ``command_tuples`` (``PQcmdTuples``), ``duration_ms``,
  ``monotonic_ns`` (completion time).
- helpers: ``conninfo_quote``, ``sql_literal``, ``quote_ident``, ``sql_jsonb``,
  ``query_result_fields`` (W3-compatible evidence projection), ``scrubbed_pg_env``.
- exceptions: ``LibpqError`` (connection/protocol failure), ``QueryTimeout``.

The module never opens a database transaction on its own and never writes
evidence files.  Constants mirror libpq: ``PGRES_*``, ``PQTRANS_*``,
``CONNECTION_OK``/``CONNECTION_BAD``.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import select
import time
from typing import Any, Iterator

API_VERSION = "w5-pq-ctypes-v1"
PUBLIC_API = {
    "version": API_VERSION,
    "classes": {
        "CopiedLibpq": ["__init__(library_path)", "connect(...)", "version()", "threadsafe()"],
        "LibpqConnection": [
            "execute(sql)",
            "scalar(sql)",
            "execute_script(steps)",
            "send_query(sql)",
            "poll_result()",
            "wait_result(deadline)",
            "cancel()",
            "close()",
            "backend_pid()",
            "server_version()",
            "transaction_status()",
            "transaction_status_name()",
            "connection_status()",
            "refresh_identity()",
            "facts()",
            "safe_close()",
            "statement_surface()",
            "properties: closed, broken, pending, application_name, user, session_user, current_user, conninfo_redacted, statement_surface_log",
        ],
        "QueryResult": [
            "ok",
            "status_name",
            "rows",
            "row_dicts()",
            "fields",
            "sqlstate",
            "error_message",
            "error_fields",
            "command_status",
            "command_tuples",
            "duration_ms",
            "monotonic_ns",
        ],
    },
    "functions": [
        "conninfo_quote(value)",
        "sql_literal(value)",
        "quote_ident(identifier)",
        "sql_jsonb(value)",
        "query_result_fields(result)",
        "query_result_fields_with_rows(result)",
        "scrubbed_pg_env()",
        "parse_json_text(text)",
    ],
    "exceptions": ["LibpqError", "QueryTimeout"],
}

CONNECTION_OK = 0
CONNECTION_BAD = 1

PGRES_EMPTY_QUERY = 0
PGRES_COMMAND_OK = 1
PGRES_TUPLES_OK = 2
SUCCESS_STATUSES = {PGRES_EMPTY_QUERY, PGRES_COMMAND_OK, PGRES_TUPLES_OK}

PQTRANS_IDLE = 0
PQTRANS_ACTIVE = 1
PQTRANS_INTRANS = 2
PQTRANS_INERROR = 3
PQTRANS_UNKNOWN = 4

PG_DIAG_SEVERITY = ord("S")
PG_DIAG_SQLSTATE = ord("C")
PG_DIAG_MESSAGE_PRIMARY = ord("M")
PG_DIAG_MESSAGE_DETAIL = ord("D")
PG_DIAG_MESSAGE_HINT = ord("H")
PG_DIAG_CONTEXT = ord("W")

STATUS_NAMES = {
    PGRES_EMPTY_QUERY: "PGRES_EMPTY_QUERY",
    PGRES_COMMAND_OK: "PGRES_COMMAND_OK",
    PGRES_TUPLES_OK: "PGRES_TUPLES_OK",
    3: "PGRES_COPY_OUT",
    4: "PGRES_COPY_IN",
    5: "PGRES_BAD_RESPONSE",
    6: "PGRES_NONFATAL_ERROR",
    7: "PGRES_FATAL_ERROR",
    8: "PGRES_COPY_BOTH",
    9: "PGRES_SINGLE_TUPLE",
    10: "PGRES_PIPELINE_SYNC",
    11: "PGRES_PIPELINE_ABORTED",
}

TRANSACTION_STATUS_NAMES = {
    PQTRANS_IDLE: "PQTRANS_IDLE",
    PQTRANS_ACTIVE: "PQTRANS_ACTIVE",
    PQTRANS_INTRANS: "PQTRANS_INTRANS",
    PQTRANS_INERROR: "PQTRANS_INERROR",
    PQTRANS_UNKNOWN: "PQTRANS_UNKNOWN",
}

CONNECTION_STATUS_NAMES = {CONNECTION_OK: "CONNECTION_OK", CONNECTION_BAD: "CONNECTION_BAD"}


class LibpqError(RuntimeError):
    """Connection, protocol, or usage failure reported by libpq or this layer."""


class QueryTimeout(LibpqError):
    """Raised by ``wait_result`` when the monotonic deadline passes while the
    dispatched statement is still running on the server.  The statement is NOT
    cancelled automatically; the caller decides whether to ``cancel()``."""


def _decode(value: bytes | None) -> str:
    if not value:
        return ""
    return value.decode("utf-8", errors="replace")


def _now_ns() -> int:
    return time.monotonic_ns()


def conninfo_quote(value: object) -> str:
    text = str(value)
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def sql_literal(value: object) -> str:
    """Quote a Python value as a SQL literal (text, number, boolean, NULL, JSON).

    ``str``/``Path`` become quoted text literals relying on
    ``standard_conforming_strings`` (on by default since PostgreSQL 9.1); ``int``
    stays numeric; ``bool`` becomes ``true``/``false``; ``None`` becomes ``NULL``;
    ``dict``/``list`` become a ``jsonb`` literal via ``sql_jsonb``.
    """
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (dict, list)):
        return sql_jsonb(value)
    text = str(value)
    return "'" + text.replace("'", "''") + "'"


def quote_ident(identifier: str) -> str:
    return '"' + str(identifier).replace('"', '""') + '"'


def sql_jsonb(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "'" + payload.replace("'", "''") + "'::jsonb"


def parse_json_text(text: str | None) -> Any:
    """Parse a JSON value returned as text; ``None``/invalid input yields ``None``
    (callers decide whether a missing JSON body is an error)."""
    if text is None or text == "":
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


STATEMENT_TEXT_LIMIT = 1200


def _safe_statement_text(sql: str) -> tuple[str, bool]:
    """Bounded statement text with defensive password-pattern redaction."""
    redacted = re.sub(r"(?i)(password\s*=\s*)'[^']*'", r"\1'***'", sql)
    redacted = re.sub(r"(?i)(password\s+)'[^']*'", r"\1'***'", redacted)
    if len(redacted) <= STATEMENT_TEXT_LIMIT:
        return redacted, False
    return redacted[:STATEMENT_TEXT_LIMIT], True


def classify_statement(sql: str) -> dict[str, Any]:
    """Small machine classification retained beside the statement fingerprint."""
    stripped = sql.lstrip()
    match = re.match(r"([A-Za-z]+)", stripped)
    first = match.group(1).upper() if match else ""
    classification = {
        "first_keyword": first or "EMPTY",
        "statement_class": "other",
        "transaction_control": None,
        "dml_kind": None,
        "is_select": False,
        "is_function_call": False,
    }
    if first in {"BEGIN", "START"}:
        classification.update(statement_class="transaction_begin", transaction_control="begin")
    elif first in {"COMMIT", "END"}:
        classification.update(statement_class="transaction_commit", transaction_control="commit")
    elif first in {"ROLLBACK", "ABORT"}:
        classification.update(statement_class="transaction_rollback", transaction_control="rollback")
    elif first in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
        classification.update(statement_class="dml_" + first.lower(), dml_kind=first.lower())
    elif first in {"SELECT", "VALUES", "TABLE", "WITH"}:
        function_call = bool(re.match(r"(?is)^\s*select\s+(?:w5spike\.)?[a-z_][a-z0-9_.]*\s*\(", stripped))
        classification.update(
            statement_class="select_function_call" if function_call else "select",
            is_select=True,
            is_function_call=function_call,
        )
    return classification


def statement_fingerprint(sql: str) -> dict[str, Any]:
    bounded, truncated = _safe_statement_text(sql)
    return {
        "statement_text": bounded,
        "statement_text_truncated": truncated,
        "statement_text_limit": STATEMENT_TEXT_LIMIT,
        "statement_length": len(sql),
        "statement_sha256": hashlib.sha256(sql.encode("utf-8")).hexdigest(),
        "classification": classify_statement(sql),
    }


@contextmanager
def scrubbed_pg_env() -> Iterator[None]:
    """Temporarily remove every ``PG*`` environment variable so connections use
    only explicit conninfo parameters (no ambient PGHOST/PGSERVICE/PGOPTIONS)."""
    saved: dict[str, str] = {}
    for key in list(os.environ):
        if key.startswith("PG"):
            saved[key] = os.environ.pop(key)
    try:
        yield
    finally:
        os.environ.update(saved)


class QueryResult:
    """Completed result of one statement (synchronous or non-blocking)."""

    __slots__ = (
        "status",
        "rows",
        "fields",
        "error_message",
        "error_fields",
        "command_status",
        "command_tuples",
        "duration_ms",
        "connection_error_message",
        "sqlstate",
        "monotonic_ns",
    )

    def __init__(
        self,
        *,
        status: int,
        rows: list[list[str | None]],
        error_message: str,
        command_status: str,
        duration_ms: float,
        connection_error_message: str = "",
        sqlstate: str = "",
        fields: list[str] | None = None,
        error_fields: dict[str, str] | None = None,
        command_tuples: str = "",
        monotonic_ns: int | None = None,
    ) -> None:
        self.status = status
        self.rows = rows
        self.fields = list(fields or [])
        self.error_message = error_message
        self.error_fields = dict(error_fields or {})
        self.command_status = command_status
        self.command_tuples = command_tuples
        self.duration_ms = duration_ms
        self.connection_error_message = connection_error_message
        self.sqlstate = sqlstate
        self.monotonic_ns = _now_ns() if monotonic_ns is None else monotonic_ns

    @property
    def ok(self) -> bool:
        return self.status in SUCCESS_STATUSES

    @property
    def status_name(self) -> str:
        return STATUS_NAMES.get(self.status, f"PGRES_STATUS_{self.status}")

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def row_dicts(self) -> list[dict[str, str | None]]:
        if not self.fields:
            return [dict(enumerate(row)) for row in self.rows]
        return [dict(zip(self.fields, row)) for row in self.rows]

    def first(self) -> list[str | None] | None:
        return self.rows[0] if self.rows else None

    def scalar_value(self) -> str | None:
        if not self.ok or not self.rows or not self.rows[0]:
            return None
        return self.rows[0][0]


class CopiedLibpq:
    """Loaded copy-local libpq plus typed function prototypes."""

    def __init__(self, library_path: Path) -> None:
        self.library_path = Path(library_path)
        if not self.library_path.is_file():
            raise LibpqError(f"copied libpq library does not exist: {self.library_path}")
        self.lib = ctypes.CDLL(str(self.library_path))
        lib = self.lib

        lib.PQlibVersion.argtypes = []
        lib.PQlibVersion.restype = ctypes.c_int
        lib.PQisthreadsafe.argtypes = []
        lib.PQisthreadsafe.restype = ctypes.c_int
        lib.PQconnectdb.argtypes = [ctypes.c_char_p]
        lib.PQconnectdb.restype = ctypes.c_void_p
        lib.PQstatus.argtypes = [ctypes.c_void_p]
        lib.PQstatus.restype = ctypes.c_int
        lib.PQserverVersion.argtypes = [ctypes.c_void_p]
        lib.PQserverVersion.restype = ctypes.c_int
        lib.PQbackendPID.argtypes = [ctypes.c_void_p]
        lib.PQbackendPID.restype = ctypes.c_int
        lib.PQsocket.argtypes = [ctypes.c_void_p]
        lib.PQsocket.restype = ctypes.c_int
        lib.PQtransactionStatus.argtypes = [ctypes.c_void_p]
        lib.PQtransactionStatus.restype = ctypes.c_int
        lib.PQerrorMessage.argtypes = [ctypes.c_void_p]
        lib.PQerrorMessage.restype = ctypes.c_char_p
        lib.PQfinish.argtypes = [ctypes.c_void_p]
        lib.PQfinish.restype = None

        lib.PQexec.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.PQexec.restype = ctypes.c_void_p
        lib.PQsendQuery.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.PQsendQuery.restype = ctypes.c_int
        lib.PQflush.argtypes = [ctypes.c_void_p]
        lib.PQflush.restype = ctypes.c_int
        lib.PQconsumeInput.argtypes = [ctypes.c_void_p]
        lib.PQconsumeInput.restype = ctypes.c_int
        lib.PQisBusy.argtypes = [ctypes.c_void_p]
        lib.PQisBusy.restype = ctypes.c_int
        lib.PQgetResult.argtypes = [ctypes.c_void_p]
        lib.PQgetResult.restype = ctypes.c_void_p
        lib.PQgetCancel.argtypes = [ctypes.c_void_p]
        lib.PQgetCancel.restype = ctypes.c_void_p
        lib.PQfreeCancel.argtypes = [ctypes.c_void_p]
        lib.PQfreeCancel.restype = None
        lib.PQcancel.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.PQcancel.restype = ctypes.c_int

        lib.PQresultStatus.argtypes = [ctypes.c_void_p]
        lib.PQresultStatus.restype = ctypes.c_int
        lib.PQresultErrorMessage.argtypes = [ctypes.c_void_p]
        lib.PQresultErrorMessage.restype = ctypes.c_char_p
        lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.PQresultErrorField.restype = ctypes.c_char_p
        lib.PQcmdStatus.argtypes = [ctypes.c_void_p]
        lib.PQcmdStatus.restype = ctypes.c_char_p
        lib.PQcmdTuples.argtypes = [ctypes.c_void_p]
        lib.PQcmdTuples.restype = ctypes.c_char_p
        lib.PQntuples.argtypes = [ctypes.c_void_p]
        lib.PQntuples.restype = ctypes.c_int
        lib.PQnfields.argtypes = [ctypes.c_void_p]
        lib.PQnfields.restype = ctypes.c_int
        lib.PQfname.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.PQfname.restype = ctypes.c_char_p
        lib.PQgetvalue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.PQgetvalue.restype = ctypes.c_char_p
        lib.PQgetisnull.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.PQgetisnull.restype = ctypes.c_int
        lib.PQclear.argtypes = [ctypes.c_void_p]
        lib.PQclear.restype = None

    def version(self) -> int:
        return int(self.lib.PQlibVersion())

    def version_text(self) -> str:
        version = self.version()
        return f"{version // 10000}.{(version // 100) % 100}.{version % 100}"

    def threadsafe(self) -> bool:
        return int(self.lib.PQisthreadsafe()) == 1

    def connect(
        self,
        *,
        socket_dir: Path,
        port: int,
        dbname: str = "postgres",
        user: str = "postgres",
        application_name: str,
        connect_timeout_s: int = 5,
    ) -> "LibpqConnection":
        """Open one physical connection.  ``user`` is the login role (the W5
        scratch cluster uses local trust auth, so ``session_user`` == ``user``).
        ``application_name`` is set explicitly so every ``pg_stat_activity`` row
        carries the case/actor/iteration attribution."""
        app_name = application_name[:63]
        conninfo = (
            f"host={conninfo_quote(socket_dir)} port={int(port)} dbname={conninfo_quote(dbname)} "
            f"user={conninfo_quote(user)} application_name={conninfo_quote(app_name)} "
            f"connect_timeout={int(connect_timeout_s)} client_encoding=UTF8"
        )
        with scrubbed_pg_env():
            handle = self.lib.PQconnectdb(conninfo.encode("utf-8"))
        if not handle:
            raise LibpqError("PQconnectdb returned a null connection handle")
        status = int(self.lib.PQstatus(handle))
        if status != CONNECTION_OK:
            message = _decode(self.lib.PQerrorMessage(handle))
            self.lib.PQfinish(handle)
            raise LibpqError(f"libpq connection failed with status {status}: {message.strip()[:400]!r}")
        return LibpqConnection(self, handle, conninfo=conninfo, application_name=app_name)


class LibpqConnection:
    """One libpq connection.  Use from one thread at a time; the W5 driver is
    single-threaded and relies on ``send_query``/``wait_result`` for blocking
    statements so it never touches a busy ``PGconn`` from another thread."""

    def __init__(self, owner: CopiedLibpq, handle: int, *, conninfo: str, application_name: str) -> None:
        self.owner = owner
        self.handle = handle
        self._conninfo = conninfo
        self.application_name = application_name
        self.closed = False
        self.broken = False
        self.pending = False
        self.user = _conninfo_value(conninfo, "user")
        self.session_user: str | None = None
        self.current_user: str | None = None
        self.isolation_level: str | None = None
        self._last_query_text: str | None = None
        self.statement_surface_log: list[dict[str, Any]] = []
        self._pending_statement_log_index: int | None = None

    # ------------------------------------------------------------------ facts
    @property
    def conninfo_redacted(self) -> str:
        # conninfo built by this layer contains no password; keep the accessor
        # defensive anyway in case a caller extends the parameters.
        parts = []
        for token in self._conninfo.split():
            if token.startswith("password="):
                token = "password=***"
            parts.append(token)
        return " ".join(parts)

    def server_version(self) -> int:
        return int(self.owner.lib.PQserverVersion(self.handle))

    def backend_pid(self) -> int:
        return int(self.owner.lib.PQbackendPID(self.handle))

    def connection_status(self) -> int:
        return int(self.owner.lib.PQstatus(self.handle))

    def connection_status_name(self) -> str:
        return CONNECTION_STATUS_NAMES.get(self.connection_status(), f"CONNECTION_{self.connection_status()}")

    def transaction_status(self) -> int:
        if self.closed:
            return PQTRANS_IDLE
        return int(self.owner.lib.PQtransactionStatus(self.handle))

    def transaction_status_name(self) -> str:
        return TRANSACTION_STATUS_NAMES.get(self.transaction_status(), f"PQTRANS_{self.transaction_status()}")

    def error_message(self) -> str:
        if self.closed:
            return ""
        return _decode(self.owner.lib.PQerrorMessage(self.handle))

    def refresh_identity(self) -> dict[str, str | None]:
        """Record ``session_user``/``current_user``/isolation from the server.
        Only valid on an idle connection (no statement in flight)."""
        result = self.execute(
            "SELECT session_user::text, current_user::text, current_setting('transaction_isolation'), "
            "current_setting('is_superuser')"
        )
        row = result.first() or [None, None, None, None]
        self.session_user = row[0]
        self.current_user = row[1]
        self.isolation_level = row[2]
        return {
            "session_user": self.session_user,
            "current_user": self.current_user,
            "transaction_isolation": self.isolation_level,
            "is_superuser": row[3],
        }

    def facts(self) -> dict[str, Any]:
        """Connection facts for evidence (never touches a busy connection's
        result stream; ``transaction_status`` is read only when idle)."""
        facts = {
            "user": self.user,
            "application_name": self.application_name,
            "conninfo": self.conninfo_redacted,
            "closed": self.closed,
            "broken": self.broken,
            "pending_statement": self.pending,
            "server_version": None if self.closed else self.server_version(),
            "backend_pid": None if self.closed else self.backend_pid(),
            "connection_status": None if self.closed else self.connection_status_name(),
            "transaction_status": self.transaction_status_name(),
            "session_user": self.session_user,
            "current_user": self.current_user,
            "transaction_isolation": self.isolation_level,
        }
        return facts

    def safe_close(self) -> dict[str, Any]:
        """Close from the owning thread; report whether a transaction was still
        open (the caller must treat that as a discipline violation)."""
        was_open = None
        if not self.closed:
            was_open = self.transaction_status() in (PQTRANS_INTRANS, PQTRANS_INERROR)
        self.close()
        return {"closed": self.closed, "transaction_was_open_at_close": was_open}

    def identity(self) -> dict[str, Any]:
        return {
            **self.facts(),
            "application_name": self.application_name,
            "backend_pid": None if self.closed else self.backend_pid(),
            "session_user": self.session_user,
            "current_user": self.current_user,
            "transaction_isolation": self.isolation_level,
            "transaction_status": self.transaction_status_name(),
            "connection_status": None if self.closed else self.connection_status_name(),
            "closed": self.closed,
            "broken": self.broken,
            "pending_statement": self.pending,
        }

    # -------------------------------------------------------------- internal
    def _begin_statement_log(self, api: str, sql: str) -> tuple[int, int]:
        started_ns = _now_ns()
        entry: dict[str, Any] = {
            "sequence": len(self.statement_surface_log) + 1,
            "api": api,
            "user": self.user,
            "role": self.session_user or self.user,
            "session_user": self.session_user,
            "current_user": self.current_user,
            "application_name": self.application_name,
            "backend_pid": None if self.closed else self.backend_pid(),
            "start_monotonic_ns": started_ns,
            "dispatch_monotonic_ns": started_ns,
            "completion_monotonic_ns": None,
            "completion_state": "pending",
            "transaction_status_before": self.transaction_status_name(),
            "transaction_status_at_dispatch": None,
            "transaction_status_after": None,
            "result_status": None,
            "result_ok": None,
            "result_sqlstate": None,
            "result_command_status": None,
            **statement_fingerprint(sql),
        }
        self.statement_surface_log.append(entry)
        return len(self.statement_surface_log) - 1, started_ns

    def _finish_statement_log(self, index: int | None, result: QueryResult) -> None:
        if index is None or index < 0 or index >= len(self.statement_surface_log):
            return
        entry = self.statement_surface_log[index]
        entry.update(
            completion_monotonic_ns=result.monotonic_ns,
            completion_state="complete",
            transaction_status_after=self.transaction_status_name(),
            result_status=result.status_name,
            result_ok=result.ok,
            result_sqlstate=result.sqlstate,
            result_command_status=result.command_status,
        )

    def statement_surface(self) -> list[dict[str, Any]]:
        """Deep-copy the additive in-memory statement surface retained after close."""
        return json.loads(json.dumps(self.statement_surface_log, default=str))

    def _mark_broken_if_needed(self) -> None:
        if self.connection_status() != CONNECTION_OK:
            self.broken = True
            self.pending = False

    def _error_fields(self, result_handle: int) -> dict[str, str]:
        lib = self.owner.lib
        fields: dict[str, str] = {}
        for name, code in (
            ("severity", PG_DIAG_SEVERITY),
            ("sqlstate", PG_DIAG_SQLSTATE),
            ("message", PG_DIAG_MESSAGE_PRIMARY),
            ("detail", PG_DIAG_MESSAGE_DETAIL),
            ("hint", PG_DIAG_MESSAGE_HINT),
            ("context", PG_DIAG_CONTEXT),
        ):
            raw = lib.PQresultErrorField(result_handle, code)
            if raw:
                fields[name] = _decode(raw)
        return fields

    def _result_from_handle(self, result_handle: int, started: float) -> QueryResult:
        try:
            lib = self.owner.lib
            status = int(lib.PQresultStatus(result_handle))
            rows: list[list[str | None]] = []
            fields: list[str] = []
            if status == PGRES_TUPLES_OK:
                ntuples = int(lib.PQntuples(result_handle))
                nfields = int(lib.PQnfields(result_handle))
                for field_index in range(nfields):
                    fields.append(_decode(lib.PQfname(result_handle, field_index)))
                for row_index in range(ntuples):
                    row: list[str | None] = []
                    for field_index in range(nfields):
                        if int(lib.PQgetisnull(result_handle, row_index, field_index)):
                            row.append(None)
                        else:
                            row.append(_decode(lib.PQgetvalue(result_handle, row_index, field_index)))
                    rows.append(row)
            error_fields = self._error_fields(result_handle)
            return QueryResult(
                status=status,
                rows=rows,
                fields=fields,
                error_message=_decode(lib.PQresultErrorMessage(result_handle)),
                error_fields=error_fields,
                command_status=_decode(lib.PQcmdStatus(result_handle)),
                command_tuples=_decode(lib.PQcmdTuples(result_handle)),
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                connection_error_message=_decode(lib.PQerrorMessage(self.handle)),
                sqlstate=error_fields.get("sqlstate", ""),
            )
        finally:
            self.owner.lib.PQclear(result_handle)

    def _failure_result(self, message: str, started: float) -> QueryResult:
        return QueryResult(
            status=-1,
            rows=[],
            error_message=message,
            command_status="",
            duration_ms=round((time.monotonic() - started) * 1000, 3),
            connection_error_message=message,
            sqlstate="",
        )

    # ----------------------------------------------------------- synchronous
    def execute(self, sql: str) -> QueryResult:
        """Run one statement string synchronously (``PQexec``).  Blocks until the
        server answers; use only for statements that cannot wait on another
        session's lock (or for the holder's own entrypoint call)."""
        if self.closed:
            raise LibpqError("cannot execute on a closed libpq connection")
        if self.pending:
            raise LibpqError("cannot execute synchronously while a dispatched statement is pending")
        self._last_query_text = sql
        started = time.monotonic()
        log_index, _ = self._begin_statement_log("execute", sql)
        result_handle = self.owner.lib.PQexec(self.handle, sql.encode("utf-8"))
        if not result_handle:
            message = _decode(self.owner.lib.PQerrorMessage(self.handle))
            self._mark_broken_if_needed()
            result = self._failure_result(message, started)
            self._finish_statement_log(log_index, result)
            return result
        result = self._result_from_handle(result_handle, started)
        if result.status in (5, 7) and self.connection_status() != CONNECTION_OK:
            self.broken = True
        self._finish_statement_log(log_index, result)
        return result

    def execute_script(self, *steps: tuple[str, str]) -> list[tuple[str, QueryResult]]:
        """Run labelled statements in order, stopping at the first failure
        (returned, not raised).  Each step is ``PQexec``'d separately so the
        caller controls transaction boundaries explicitly."""
        out: list[tuple[str, QueryResult]] = []
        for label, sql in steps:
            result = self.execute(sql)
            out.append((label, result))
            if not result.ok:
                break
        return out

    def scalar(self, sql: str) -> str:
        result = self.execute(sql)
        value = result.scalar_value()
        if value is None:
            raise LibpqError(
                "scalar query failed or returned no value: "
                f"status={result.status_name}, sqlstate={result.sqlstate!r}, error={result.error_message.strip()[:240]!r}"
            )
        return value

    # ---------------------------------------------------------- non-blocking
    def send_query(self, sql: str) -> int:
        """Dispatch one statement without waiting for its result.  Returns the
        monotonic nanosecond timestamp at which the statement bytes were fully
        flushed to the server socket (the driver's ``dispatched`` barrier).
        The statement may then block server-side for as long as needed."""
        if self.closed:
            raise LibpqError("cannot dispatch on a closed libpq connection")
        if self.pending:
            raise LibpqError("a dispatched statement is already pending on this connection")
        self._last_query_text = sql
        log_index, _ = self._begin_statement_log("send_query", sql)
        if int(self.owner.lib.PQsendQuery(self.handle, sql.encode("utf-8"))) != 1:
            message = self.error_message()
            self._mark_broken_if_needed()
            entry = self.statement_surface_log[log_index]
            entry.update(completion_monotonic_ns=_now_ns(), completion_state="dispatch_error", transaction_status_after=self.transaction_status_name())
            raise LibpqError(f"PQsendQuery failed: {message.strip()[:400]!r}")
        deadline = time.monotonic() + 5.0
        while True:
            flush = int(self.owner.lib.PQflush(self.handle))
            if flush == 0:
                break
            if flush < 0:
                message = self.error_message()
                self.pending = False
                self._mark_broken_if_needed()
                raise LibpqError(f"PQflush failed: {message.strip()[:400]!r}")
            if time.monotonic() > deadline:
                self.pending = False
                raise LibpqError("PQflush did not drain the send buffer within 5s")
            _wait_writable(int(self.owner.lib.PQsocket(self.handle)), 0.05)
        self.pending = True
        dispatched_ns = _now_ns()
        entry = self.statement_surface_log[log_index]
        entry["dispatch_monotonic_ns"] = dispatched_ns
        entry["transaction_status_at_dispatch"] = self.transaction_status_name()
        self._pending_statement_log_index = log_index
        return dispatched_ns

    def poll_result(self) -> QueryResult | None:
        """Non-blocking poll: ``None`` while the statement is still running.
        Raises ``LibpqError`` if the connection was lost."""
        if self.closed or not self.pending:
            return None
        if int(self.owner.lib.PQconsumeInput(self.handle)) != 1:
            message = self.error_message()
            self.pending = False
            self._mark_broken_if_needed()
            raise LibpqError(f"connection lost while polling: {message.strip()[:400]!r}")
        if int(self.owner.lib.PQisBusy(self.handle)) != 0:
            return None
        started = time.monotonic()
        log_index = self._pending_statement_log_index
        result_handle = self.owner.lib.PQgetResult(self.handle)
        if not result_handle:
            # Server sent end-of-results without a result object: treat as an
            # empty completion so the driver never spins forever.
            self.pending = False
            result = self._failure_result("PQgetResult returned null for a pending statement", started)
            self._finish_statement_log(log_index, result)
            self._pending_statement_log_index = None
            return result
        result = self._result_from_handle(result_handle, started)
        # Drain the trailing null result that terminates a single-query send.
        while True:
            tail = self.owner.lib.PQgetResult(self.handle)
            if not tail:
                break
            self.owner.lib.PQclear(tail)
        self.pending = False
        if self.connection_status() != CONNECTION_OK:
            self.broken = True
        self._finish_statement_log(log_index, result)
        self._pending_statement_log_index = None
        return result

    def wait_result(self, deadline: float | None = None, *, poll_interval_s: float = 0.02) -> QueryResult:
        """Block until the dispatched statement completes or ``deadline``
        (``time.monotonic()`` seconds) passes.  Raises ``QueryTimeout`` on
        deadline without cancelling the server-side statement."""
        if self.closed or not self.pending:
            raise LibpqError("wait_result requires a pending dispatched statement")
        while True:
            result = self.poll_result()
            if result is not None:
                return result
            if deadline is not None and time.monotonic() >= deadline:
                raise QueryTimeout("dispatched statement did not complete before the monotonic deadline")
            sock = int(self.owner.lib.PQsocket(self.handle))
            if sock >= 0:
                _wait_readable(sock, poll_interval_s)
            else:
                time.sleep(poll_interval_s)

    def cancel(self) -> dict[str, Any]:
        """Request server-side cancellation of the running statement (libpq
        ``PQcancel``).  Call only from the thread that owns this connection
        (``PQgetCancel`` reads the ``PGconn``); the W5 actor worker does this
        itself when its stop flag is set.  Returns a small evidence dict; the
        next ``poll_result`` then yields the cancelled (failed) result."""
        if self.closed:
            return {"cancel_requested": False, "reason": "connection closed"}
        cancel_handle = self.owner.lib.PQgetCancel(self.handle)
        if not cancel_handle:
            return {"cancel_requested": False, "reason": "PQgetCancel returned null"}
        try:
            buf = ctypes.create_string_buffer(256)
            ok = int(self.owner.lib.PQcancel(cancel_handle, buf, 256))
            return {
                "cancel_requested": ok == 1,
                "backend_pid": self.backend_pid(),
                "error": "" if ok == 1 else _decode(buf.value),
            }
        finally:
            self.owner.lib.PQfreeCancel(cancel_handle)

    # -------------------------------------------------------------- lifecycle
    def close(self) -> None:
        if not self.closed:
            if self.pending:
                if self._pending_statement_log_index is not None and self._pending_statement_log_index < len(self.statement_surface_log):
                    entry = self.statement_surface_log[self._pending_statement_log_index]
                    if entry.get("completion_state") == "pending":
                        entry["completion_state"] = "close_before_completion"
                        entry["close_monotonic_ns"] = _now_ns()
                # Give the server a chance to abandon a statement that nobody
                # will read; never block the harness on it.
                try:
                    self.cancel()
                except Exception:  # noqa: BLE001 - closing must not raise
                    pass
                self.pending = False
                self._pending_statement_log_index = None
            self.owner.lib.PQfinish(self.handle)
            self.closed = True

    def __enter__(self) -> "LibpqConnection":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"LibpqConnection(app={self.application_name!r}, pid={None if self.closed else self.backend_pid()}, "
            f"tx={self.transaction_status_name()}, pending={self.pending}, closed={self.closed}, broken={self.broken})"
        )


def _conninfo_value(conninfo: str, key: str) -> str | None:
    for token in conninfo.split():
        if token.startswith(key + "="):
            value = token[len(key) + 1 :]
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1].replace("\\'", "'").replace("\\\\", "\\")
            return value
    return None


def _wait_readable(sock: int, timeout: float) -> None:
    try:
        select.select([sock], [], [], max(timeout, 0.0))
    except (OSError, ValueError):
        time.sleep(max(timeout, 0.0))


def _wait_writable(sock: int, timeout: float) -> None:
    try:
        select.select([], [sock], [], max(timeout, 0.0))
    except (OSError, ValueError):
        time.sleep(max(timeout, 0.0))


def query_result_fields(result: QueryResult) -> dict[str, Any]:
    """W3-compatible compact projection of a ``QueryResult`` for evidence JSON."""
    text_rows = repr(result.rows)
    return {
        "result_status": result.status,
        "result_status_name": result.status_name,
        "result_ok": result.ok,
        "row_count": result.row_count,
        "command_status": result.command_status,
        "command_tuples": result.command_tuples,
        "duration_ms": result.duration_ms,
        "monotonic_ns": result.monotonic_ns,
        "sqlstate": result.sqlstate,
        "error_fields": dict(result.error_fields),
        "error_preview": result.error_message.strip()[:400],
        "connection_error_preview": result.connection_error_message.strip()[:400],
        "result_rows_preview": text_rows[:400],
    }


def query_result_fields_with_rows(result: QueryResult) -> dict[str, Any]:
    """Like ``query_result_fields`` but keeps the full rows and column names so
    a caller can parse a returned JSON value (used by the actor workers)."""
    return {**query_result_fields(result), "rows": [list(row) for row in result.rows], "fields": list(result.fields)}
