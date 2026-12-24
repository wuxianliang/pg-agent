"""Production G4 SQL implementation of the six-verb Session command port.

The public bytes and response ABI remain owned by :mod:`v29.runtime.session`.
This module adds only a dedicated-connection authority check, closed request
shape checks, literal statement selection, and the shared one-transaction
boundary.  Domain decisions, replay receipts, bindings, runs and events remain
in the frozen ``v29_cordis`` SQL functions.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from v29.cordis.sql_port_boundary import (
    PortError,
    SqlByteaTransactionRunner,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    connection_is_open,
    ensure_idle_connection,
    parse_wire_bytes,
    reject_sql_canonical_divergence,
    require_exact_keys,
    require_int_range,
    require_object,
    require_uuid_text,
    sqlstate_of,
    transaction_status,
)
from v29.runtime.session import (
    CONTRACT_VERSION,
    CURSOR_KEYS,
    Cursor,
    REQUEST_KEYS,
    RESPONSE_KEYS,
    SessionValidationError,
    validate_response_envelope,
)

SESSION_OPERATION = "session.send"
SESSION_METHODS = frozenset({"start", "poll", "wait", "cancel", "steer", "respond"})
# Complete literal statements, never an identifier assembled from caller data.
SESSION_SQL = {
    "start": "SELECT v29_cordis.session_start(%s::bytea)",
    "poll": "SELECT v29_cordis.session_poll(%s::bytea)",
    "wait": "SELECT v29_cordis.session_wait(%s::bytea)",
    "cancel": "SELECT v29_cordis.session_cancel(%s::bytea)",
    "steer": "SELECT v29_cordis.session_steer(%s::bytea)",
    "respond": "SELECT v29_cordis.session_respond(%s::bytea)",
}
SESSION_STATEMENTS = frozenset(SESSION_SQL.values())

SESSION_AUTHORITY_PROBE_SQL = """
SELECT method, has_schema_privilege(session_user,'v29_cordis','USAGE'),
       has_function_privilege(session_user,signature,'EXECUTE'),
       owner.rolname, p.prosecdef
FROM (VALUES
 ('start','v29_cordis.session_start(bytea)'::regprocedure),
 ('poll','v29_cordis.session_poll(bytea)'::regprocedure),
 ('wait','v29_cordis.session_wait(bytea)'::regprocedure),
 ('cancel','v29_cordis.session_cancel(bytea)'::regprocedure),
 ('steer','v29_cordis.session_steer(bytea)'::regprocedure),
 ('respond','v29_cordis.session_respond(bytea)'::regprocedure)
) AS methods(method, signature)
JOIN pg_proc p ON p.oid=signature
JOIN pg_roles owner ON owner.oid=p.proowner
"""

START_KEYS = frozenset({
    "request_key", "session_id", "client_session_key", "input", "budget", "catalog",
})
POLL_REQUIRED_KEYS = frozenset({"session_id", "incarnation_id"})
POLL_KEYS = POLL_REQUIRED_KEYS | {"cursor"}
WAIT_KEYS = POLL_REQUIRED_KEYS | {"cursor", "timeout_ms"}
CONTROL_KEYS = frozenset({
    "session_id", "expected_run_id", "expected_generation", "request_key",
})
CANCEL_KEYS = CONTROL_KEYS
STEER_KEYS = CONTROL_KEYS | {"instruction", "successor_input", "successor_budget"}
RESPOND_KEYS = CONTROL_KEYS | {"interaction_id", "response"}
PAYLOAD_KEYS = {
    "start": START_KEYS,
    "poll": POLL_KEYS,
    "wait": WAIT_KEYS,
    "cancel": CANCEL_KEYS,
    "steer": STEER_KEYS,
    "respond": RESPOND_KEYS,
}
SQL_BIGINT_MAX = 9223372036854775807


@dataclass(frozen=True)
class VerifiedSessionWriter:
    session_user: str
    database_encoding: str


def _invalid() -> PortError:
    return PortError("invalid_request", SESSION_OPERATION)


def _invalid_reply() -> PortError:
    return PortError("invalid_reply", SESSION_OPERATION)


def _text(value: Any, *, nonempty: bool = True) -> str:
    if type(value) is not str or (nonempty and not value):
        raise _invalid()
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise _invalid()
    return value


def _object(value: Any) -> dict[str, Any]:
    if type(value) is not dict:
        raise _invalid()
    return value


def _budget(value: Any) -> None:
    budget = _object(value)
    # Domain range/admission remains SQL's decision, but bool is never an int.
    if "steps" in budget and type(budget["steps"]) is not int:
        raise _invalid()


def _request_key(value: Any) -> None:
    text = _text(value)
    if len(text) > 512:
        raise _invalid()


def _cursor(value: Any) -> None:
    cursor = _object(value)
    require_exact_keys(cursor, CURSOR_KEYS, operation=SESSION_OPERATION)
    # Cursor owns the original G4 cursor field semantics.  Its historical
    # version check accepts bool through equality, so close that hole here.
    if type(cursor["v"]) is not int or cursor["v"] != CONTRACT_VERSION:
        raise _invalid()
    for name in ("session_id", "run_id"):
        require_uuid_text(cursor[name], operation=SESSION_OPERATION)
    for name in ("binding_generation", "registration_generation"):
        require_int_range(cursor[name], 1, SQL_BIGINT_MAX, operation=SESSION_OPERATION)
    for name in ("epoch_no", "after_event_seq", "after_revision"):
        require_int_range(cursor[name], 0, SQL_BIGINT_MAX, operation=SESSION_OPERATION)
    _text(cursor["incarnation_id"])
    try:
        Cursor.from_mapping(cursor)
    except SessionValidationError:
        raise _invalid() from None


def _validate_payload(method: str, payload: Any) -> None:
    payload = _object(payload)
    keys = PAYLOAD_KEYS[method]
    if method == "poll":
        if set(payload) not in (set(POLL_REQUIRED_KEYS), set(POLL_KEYS)):
            raise _invalid()
    else:
        require_exact_keys(payload, keys, operation=SESSION_OPERATION)
    if method == "start":
        _request_key(payload["request_key"])
        _text(payload["client_session_key"])
        if len(payload["client_session_key"]) > 512:
            raise _invalid()
        require_uuid_text(payload["session_id"], operation=SESSION_OPERATION)
        _object(payload["input"])
        _budget(payload["budget"])
        _object(payload["catalog"])
    elif method in {"poll", "wait"}:
        require_uuid_text(payload["session_id"], operation=SESSION_OPERATION)
        _text(payload["incarnation_id"])
        if method == "wait":
            _cursor(payload["cursor"])
            require_int_range(payload["timeout_ms"], 0, 300000, operation=SESSION_OPERATION)
        elif "cursor" in payload:
            _cursor(payload["cursor"])
    else:
        _request_key(payload["request_key"])
        require_uuid_text(payload["session_id"], operation=SESSION_OPERATION)
        require_uuid_text(payload["expected_run_id"], operation=SESSION_OPERATION)
        require_int_range(
            payload["expected_generation"], 0, SQL_BIGINT_MAX,
            operation=SESSION_OPERATION,
        )
        if method == "steer":
            instruction = _text(payload["instruction"])
            if len(instruction) > 8192:
                raise _invalid()
            _object(payload["successor_input"])
            _budget(payload["successor_budget"])
        elif method == "respond":
            require_uuid_text(payload["interaction_id"], operation=SESSION_OPERATION)
            _object(payload["response"])


def parse_session_request(request_canonical: bytes) -> dict[str, Any]:
    """Validate the closed outer wire and the original per-verb basic shapes."""
    request = parse_wire_bytes(request_canonical, operation=SESSION_OPERATION)
    require_object(request, operation=SESSION_OPERATION)
    require_exact_keys(request, REQUEST_KEYS, operation=SESSION_OPERATION)
    if type(request["v"]) is not int or request["v"] != CONTRACT_VERSION:
        raise _invalid()
    method = request["method"]
    if type(method) is not str or method not in SESSION_METHODS:
        raise _invalid()
    _validate_payload(method, request["payload"])
    reject_sql_canonical_divergence(request, operation=SESSION_OPERATION)
    return request


def validate_session_response(raw: bytes, request: dict[str, Any]) -> None:
    """Validate frozen G4 envelope and request/response identity before commit."""
    try:
        response = parse_wire_bytes(raw, operation=SESSION_OPERATION, error_code="invalid_reply")
        validate_response_envelope(response)
    except PortError:
        raise
    except Exception:
        raise _invalid_reply() from None
    # The existing validator compares v == 1; exact int type is part of this
    # adapter's closed wire and must reject bool even though Python True == 1.
    if type(response["v"]) is not int or response["v"] != CONTRACT_VERSION:
        raise _invalid_reply()
    if "cursor" in response:
        try:
            _cursor(response["cursor"])
        except PortError:
            raise _invalid_reply() from None
    if not set(response) <= RESPONSE_KEYS:
        raise _invalid_reply()
    method = request["method"]
    payload = request["payload"]
    if "session_id" in response and response["session_id"] != payload["session_id"]:
        raise _invalid_reply()
    if method in {"cancel", "respond"} and "run_id" in response:
        if response["run_id"] != payload["expected_run_id"]:
            raise _invalid_reply()
    # A successful terminal steer deliberately returns the successor run; its
    # replay must preserve that identity rather than rewrite it to the old run.
    if method == "steer" and "run_id" in response and not response["ok"]:
        if response["run_id"] != payload["expected_run_id"]:
            raise _invalid_reply()
    if method == "start" and response["ok"] and "run_id" not in response:
        raise _invalid_reply()
    if method in {"cancel", "steer", "respond"} and response["ok"]:
        if not {"run_id", "snapshot"} <= set(response):
            raise _invalid_reply()
    if method in {"poll", "wait"} and response["ok"]:
        if not {"run_id", "snapshot", "cursor", "events"} <= set(response):
            raise _invalid_reply()
        if response["cursor"]["incarnation_id"] != payload["incarnation_id"]:
            raise _invalid_reply()
    if method == "wait" and response["ok"]:
        wake = response.get("wake")
        if type(wake) is not dict or type(wake.get("ready")) is not bool:
            raise _invalid_reply()


def _probe_failure(exc: BaseException) -> PortError:
    code = "authority_unavailable" if sqlstate_of(exc) in {
        "0LP01", "28000", "42501", "3D000", "42P01", "42883",
    } else "db_failure"
    return PortError(code, SESSION_OPERATION, connection_usable=False, terminal=True)


def verify_session_writer(connection: Any) -> VerifiedSessionWriter:
    """Prove runtime LOGIN, UTF-8 and the exact six-function authority profile.

    No SET ROLE, privilege probe transaction or adapter-created connection is
    used.  The probe always rolls back and proves IDLE before returning.
    """
    ensure_idle_connection(connection, operation=SESSION_OPERATION)
    try:
        with connection.cursor() as cursor:
            cursor.execute(WRITER_IDENTITY_PROBE_SQL)
            identity_rows = cursor.fetchall()
            cursor.execute(WRITER_MEMBERSHIP_PROBE_SQL)
            membership_rows = cursor.fetchall()
            cursor.execute(SESSION_AUTHORITY_PROBE_SQL)
            authority_rows = cursor.fetchall()
    except BaseException as exc:
        try:
            connection.rollback()
        except BaseException:
            pass
        raise _probe_failure(exc) from None
    try:
        connection.rollback()
    except BaseException:
        raise PortError("db_failure", SESSION_OPERATION, connection_usable=False, terminal=True) from None
    if (not connection_is_open(connection)
            or transaction_status(connection) != 0):
        raise PortError("db_failure", SESSION_OPERATION, connection_usable=False, terminal=True)
    try:
        if len(identity_rows) != 1 or len(membership_rows) != 1 or len(authority_rows) != 6:
            raise ValueError
        identity = identity_rows[0]
        (login, current, encoding, can_login, inherit, superuser,
         createdb, createrole, replication, bypassrls) = identity
        membership = membership_rows[0]
        if (login != current or encoding != "UTF8" or can_login is not True
                or inherit is not True or superuser is not False
                or createdb is not False or createrole is not False
                or replication is not False or bypassrls is not False
                or membership != ("v29_runtime",)):
            raise ValueError
        observed = set()
        for row in authority_rows:
            method, usage, execute, owner, definer = row
            if method not in SESSION_METHODS or method in observed:
                raise ValueError
            observed.add(method)
            if usage is not True or execute is not True or owner != "v29_cordis_executor" or definer is not True:
                raise ValueError
        if observed != SESSION_METHODS:
            raise ValueError
    except (TypeError, ValueError):
        raise PortError(
            "authority_unavailable", SESSION_OPERATION,
            connection_usable=False, terminal=True,
        ) from None
    return VerifiedSessionWriter(session_user=login, database_encoding=encoding)


class SqlSessionPort:
    """Dedicated-connection production implementation of the Session port."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._identity = verify_session_writer(connection)
        self._runner = SqlByteaTransactionRunner(connection, operation=SESSION_OPERATION)

    @property
    def session_user(self) -> str:
        return self._identity.session_user

    @property
    def connection_usable(self) -> bool:
        return not self._runner.discarded and connection_is_open(self._connection)

    def send(self, request_canonical: bytes) -> bytes:
        request = parse_session_request(request_canonical)
        method = request["method"]
        payload = request["payload"]
        # A digest is bounded and safe even for the ABI's 512-character keys;
        # never echo caller key/text into the stable error surface.
        correlation = hashlib.sha256(request_canonical).hexdigest()

        def validate(raw: bytes) -> None:
            try:
                validate_session_response(raw, request)
            except PortError as exc:
                raise PortError(
                    exc.code, SESSION_OPERATION, correlation=correlation,
                ) from None

        # Exactly one SELECT and one owned transaction.  No sleep, retries,
        # implicit reconnection, connection acquisition or caller transaction.
        return self._runner.execute_bytea(
            sql=SESSION_SQL[method],
            params=(request_canonical,),
            validate_reply=validate,
            correlation=correlation,
        )


__all__ = [
    "SESSION_OPERATION", "SESSION_METHODS", "SESSION_SQL", "SESSION_STATEMENTS",
    "SESSION_AUTHORITY_PROBE_SQL", "PAYLOAD_KEYS", "parse_session_request",
    "validate_session_response", "verify_session_writer", "SqlSessionPort",
]
