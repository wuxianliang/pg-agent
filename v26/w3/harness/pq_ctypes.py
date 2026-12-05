"""Small ctypes binding to the scratch-copied PostgreSQL libpq.

This is intentionally limited to the synchronous API surface needed by the W3
harness.  Target and observer connections are separate physical libpq objects;
this module is a checker dependency, not a candidate executor implementation.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import time
from typing import Any, Iterator

CONNECTION_OK = 0
PGRES_EMPTY_QUERY = 0
PGRES_COMMAND_OK = 1
PGRES_TUPLES_OK = 2
SUCCESS_STATUSES = {PGRES_EMPTY_QUERY, PGRES_COMMAND_OK, PGRES_TUPLES_OK}

PQTRANS_IDLE = 0
PQTRANS_ACTIVE = 1
PQTRANS_INTRANS = 2
PQTRANS_INERROR = 3
PQTRANS_UNKNOWN = 4

PG_DIAG_SQLSTATE = ord("C")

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


class LibpqError(RuntimeError):
    pass


def _decode(value: bytes | None) -> str:
    if not value:
        return ""
    return value.decode("utf-8", errors="replace")


def conninfo_quote(value: object) -> str:
    text = str(value)
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


@contextmanager
def scrubbed_pg_env() -> Iterator[None]:
    saved: dict[str, str] = {}
    for key in list(os.environ):
        if key.startswith("PG"):
            saved[key] = os.environ.pop(key)
    try:
        yield
    finally:
        os.environ.update(saved)


class CopiedLibpq:
    """Loaded copy-local libpq plus typed function prototypes."""

    def __init__(self, library_path: Path) -> None:
        self.library_path = library_path
        if not library_path.is_file():
            raise LibpqError(f"copied libpq library does not exist: {library_path}")
        self.lib = ctypes.CDLL(str(library_path))
        lib = self.lib

        lib.PQlibVersion.argtypes = []
        lib.PQlibVersion.restype = ctypes.c_int
        lib.PQconnectdb.argtypes = [ctypes.c_char_p]
        lib.PQconnectdb.restype = ctypes.c_void_p
        lib.PQstatus.argtypes = [ctypes.c_void_p]
        lib.PQstatus.restype = ctypes.c_int
        lib.PQserverVersion.argtypes = [ctypes.c_void_p]
        lib.PQserverVersion.restype = ctypes.c_int
        lib.PQbackendPID.argtypes = [ctypes.c_void_p]
        lib.PQbackendPID.restype = ctypes.c_int
        lib.PQtransactionStatus.argtypes = [ctypes.c_void_p]
        lib.PQtransactionStatus.restype = ctypes.c_int
        lib.PQerrorMessage.argtypes = [ctypes.c_void_p]
        lib.PQerrorMessage.restype = ctypes.c_char_p
        lib.PQfinish.argtypes = [ctypes.c_void_p]
        lib.PQfinish.restype = None

        lib.PQexec.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.PQexec.restype = ctypes.c_void_p
        lib.PQresultStatus.argtypes = [ctypes.c_void_p]
        lib.PQresultStatus.restype = ctypes.c_int
        lib.PQresultErrorMessage.argtypes = [ctypes.c_void_p]
        lib.PQresultErrorMessage.restype = ctypes.c_char_p
        lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.PQresultErrorField.restype = ctypes.c_char_p
        lib.PQcmdStatus.argtypes = [ctypes.c_void_p]
        lib.PQcmdStatus.restype = ctypes.c_char_p
        lib.PQntuples.argtypes = [ctypes.c_void_p]
        lib.PQntuples.restype = ctypes.c_int
        lib.PQnfields.argtypes = [ctypes.c_void_p]
        lib.PQnfields.restype = ctypes.c_int
        lib.PQgetvalue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.PQgetvalue.restype = ctypes.c_char_p
        lib.PQgetisnull.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.PQgetisnull.restype = ctypes.c_int
        lib.PQclear.argtypes = [ctypes.c_void_p]
        lib.PQclear.restype = None

    def version(self) -> int:
        return int(self.lib.PQlibVersion())

    def connect(
        self,
        *,
        socket_dir: Path,
        port: int,
        dbname: str = "postgres",
        user: str = "postgres",
        application_name: str,
    ) -> "LibpqConnection":
        conninfo = (
            f"host={conninfo_quote(socket_dir)} port={int(port)} dbname={conninfo_quote(dbname)} "
            f"user={conninfo_quote(user)} connect_timeout=5 "
            f"fallback_application_name={conninfo_quote(application_name)}"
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
        return LibpqConnection(self, handle, conninfo=conninfo, application_name=application_name)


class QueryResult:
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
    ) -> None:
        self.status = status
        self.status_name = STATUS_NAMES.get(status, f"PGRES_STATUS_{status}")
        self.rows = rows
        self.error_message = error_message
        self.command_status = command_status
        self.duration_ms = duration_ms
        self.connection_error_message = connection_error_message
        self.sqlstate = sqlstate

    @property
    def ok(self) -> bool:
        return self.status in SUCCESS_STATUSES


class LibpqConnection:
    def __init__(self, owner: CopiedLibpq, handle: int, *, conninfo: str, application_name: str) -> None:
        self.owner = owner
        self.handle = handle
        self.conninfo = conninfo
        self.application_name = application_name
        self.closed = False

    def _result_from_handle(self, result_handle: int, started: float) -> QueryResult:
        try:
            status = int(self.owner.lib.PQresultStatus(result_handle))
            rows: list[list[str | None]] = []
            if status == PGRES_TUPLES_OK:
                ntuples = int(self.owner.lib.PQntuples(result_handle))
                nfields = int(self.owner.lib.PQnfields(result_handle))
                for row_index in range(ntuples):
                    row: list[str | None] = []
                    for field_index in range(nfields):
                        if int(self.owner.lib.PQgetisnull(result_handle, row_index, field_index)):
                            row.append(None)
                        else:
                            row.append(_decode(self.owner.lib.PQgetvalue(result_handle, row_index, field_index)))
                    rows.append(row)
            raw_state = self.owner.lib.PQresultErrorField(result_handle, PG_DIAG_SQLSTATE)
            return QueryResult(
                status=status,
                rows=rows,
                error_message=_decode(self.owner.lib.PQresultErrorMessage(result_handle)),
                command_status=_decode(self.owner.lib.PQcmdStatus(result_handle)),
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                connection_error_message=_decode(self.owner.lib.PQerrorMessage(self.handle)),
                sqlstate=_decode(raw_state),
            )
        finally:
            self.owner.lib.PQclear(result_handle)

    def execute(self, sql: str) -> QueryResult:
        if self.closed:
            raise LibpqError("cannot execute on a closed libpq connection")
        started = time.monotonic()
        result_handle = self.owner.lib.PQexec(self.handle, sql.encode("utf-8"))
        if not result_handle:
            message = _decode(self.owner.lib.PQerrorMessage(self.handle))
            return QueryResult(
                status=-1,
                rows=[],
                error_message=message,
                command_status="",
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                connection_error_message=message,
            )
        return self._result_from_handle(result_handle, started)

    def execute_with_diag(self, sql: str) -> tuple[QueryResult, str]:
        result = self.execute(sql)
        return result, result.sqlstate

    def scalar(self, sql: str) -> str:
        result = self.execute(sql)
        if not result.ok or result.status != PGRES_TUPLES_OK or not result.rows or not result.rows[0]:
            raise LibpqError(
                "scalar query failed or returned no value: "
                f"status={result.status_name}, sqlstate={result.sqlstate!r}, error={result.error_message.strip()[:240]!r}"
            )
        value = result.rows[0][0]
        if value is None:
            raise LibpqError("scalar query returned SQL NULL")
        return value

    def server_version(self) -> int:
        return int(self.owner.lib.PQserverVersion(self.handle))

    def backend_pid(self) -> int:
        return int(self.owner.lib.PQbackendPID(self.handle))

    def connection_status(self) -> int:
        return int(self.owner.lib.PQstatus(self.handle))

    def transaction_status(self) -> int:
        if self.closed:
            return PQTRANS_IDLE
        return int(self.owner.lib.PQtransactionStatus(self.handle))

    def transaction_status_name(self) -> str:
        return TRANSACTION_STATUS_NAMES.get(self.transaction_status(), f"PQTRANS_{self.transaction_status()}")

    def close(self) -> None:
        if not self.closed:
            self.owner.lib.PQfinish(self.handle)
            self.closed = True

    def __enter__(self) -> "LibpqConnection":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()


def query_result_fields(result: QueryResult) -> dict[str, Any]:
    text_rows = repr(result.rows)
    return {
        "result_status": result.status,
        "result_status_name": result.status_name,
        "result_ok": result.ok,
        "row_count": len(result.rows),
        "command_status": result.command_status,
        "duration_ms": result.duration_ms,
        "sqlstate": result.sqlstate,
        "error_preview": result.error_message.strip()[:400],
        "connection_error_preview": result.connection_error_message.strip()[:400],
        "result_rows_preview": text_rows[:400],
    }
