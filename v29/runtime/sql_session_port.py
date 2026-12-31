"""Production G4 SQL implementation of the six-verb Session command port.

The public bytes and response ABI remain owned by :mod:`v29.runtime.session`.
This module adds only a dedicated-connection authority check, closed request
shape checks, literal statement selection, and the shared one-transaction
boundary.  Domain decisions, replay receipts, bindings, runs and events remain
in the frozen ``v29_cordis`` SQL functions.
"""
from __future__ import annotations

import hashlib
import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from v29.contracts import sql_canonical
from v29.contracts.envelope import canonical_json_bytes
from v29.cordis.sql_port_boundary import (
    MAX_WIRE_BYTES,
    TRANSACTION_STATUS_IDLE,
    PortError,
    SqlByteaTransactionRunner,
    classify_precommit_error,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    connection_is_open,
    ensure_idle_connection,
    parse_wire_bytes,
    require_exact_keys,
    require_int_range,
    require_object,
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
# G4 SQL json_uuid accepts standard hyphenated UUID text in either letter
# case.  The adapter validates that shape but never rewrites caller bytes.
SESSION_UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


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


def _session_uuid(value: Any) -> str:
    if type(value) is not str or SESSION_UUID_TEXT.fullmatch(value) is None:
        raise _invalid()
    return value


def _same_uuid(left: Any, right: Any) -> bool:
    try:
        return uuid.UUID(left) == uuid.UUID(right)
    except (AttributeError, TypeError, ValueError):
        return False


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
    # Cursor owns the original G4 cursor field semantics, including
    # nonnegative generations.  Its historical version check accepts bool
    # through equality, so close only that hole here.
    if type(cursor["v"]) is not int or cursor["v"] != CONTRACT_VERSION:
        raise _invalid()
    for name in ("session_id", "run_id"):
        _session_uuid(cursor[name])
    for name in ("binding_generation", "registration_generation"):
        require_int_range(cursor[name], 0, SQL_BIGINT_MAX, operation=SESSION_OPERATION)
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
        _session_uuid(payload["session_id"])
        _object(payload["input"])
        _budget(payload["budget"])
        _object(payload["catalog"])
    elif method in {"poll", "wait"}:
        _session_uuid(payload["session_id"])
        _text(payload["incarnation_id"])
        if method == "wait":
            _cursor(payload["cursor"])
            require_int_range(payload["timeout_ms"], 0, 300000, operation=SESSION_OPERATION)
        elif "cursor" in payload:
            _cursor(payload["cursor"])
    else:
        _request_key(payload["request_key"])
        _session_uuid(payload["session_id"])
        _session_uuid(payload["expected_run_id"])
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
            _session_uuid(payload["interaction_id"])
            _object(payload["response"])


def parse_session_request(request_canonical: bytes) -> dict[str, Any]:
    """Validate the closed outer wire and the original per-verb basic shapes.

    The caller's bytes are the frozen Python envelope domain and are validated
    as such.  Admission into the SQL boundary additionally requires the value to
    have SQL canonical bytes; this is a translation check, not a second accepted
    public representation.  U+0000 is rejected here because ``jsonb`` cannot
    represent it.
    """
    request = parse_wire_bytes(request_canonical, operation=SESSION_OPERATION)
    require_object(request, operation=SESSION_OPERATION)
    require_exact_keys(request, REQUEST_KEYS, operation=SESSION_OPERATION)
    if type(request["v"]) is not int or request["v"] != CONTRACT_VERSION:
        raise _invalid()
    method = request["method"]
    if type(method) is not str or method not in SESSION_METHODS:
        raise _invalid()
    _validate_payload(method, request["payload"])
    try:
        sql_canonical.encode(request)
    except sql_canonical.SqlCanonicalError:
        raise _invalid() from None
    return request


def _validate_session_response_value(response: Any, request: dict[str, Any]) -> None:
    """Validate the frozen G4 envelope and request/response identity."""
    try:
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
    if "session_id" in response and not _same_uuid(response["session_id"], payload["session_id"]):
        raise _invalid_reply()
    if not response["ok"]:
        # Domain refusals report the authoritative current state.  In
        # particular, a stale control response may legitimately name a current
        # run different from the caller's expected run, so only successful
        # responses are correlated more tightly below.
        return

    required = {"session_id", "run_id", "binding_generation", "snapshot"}
    if method in {"poll", "wait"}:
        required |= {"cursor", "events"}
        if method == "wait":
            required.add("wake")
    else:
        # Every successful receipt-producing G4 branch uses this exact
        # delivery state, including its byte-preserving replay.
        required.add("delivery")
    if method == "cancel":
        required.add("control")
    if not required <= set(response):
        raise _invalid_reply()
    if method not in {"poll", "wait"} and response["delivery"] != "accepted":
        raise _invalid_reply()
    if method in {"cancel", "respond"}:
        if not _same_uuid(response["run_id"], payload["expected_run_id"]):
            raise _invalid_reply()
    # A successful terminal steer deliberately returns the successor run; its
    # replay must preserve that identity rather than rewrite it to the old run.
    # The request does not carry binding state that could distinguish those two
    # legitimate branches locally, so SQL remains the authority for run choice.
    if method in {"poll", "wait"}:
        cursor = response["cursor"]
        if (not _same_uuid(cursor["session_id"], response["session_id"])
                or not _same_uuid(cursor["run_id"], response["run_id"])
                or cursor["binding_generation"] != response["binding_generation"]):
            raise _invalid_reply()
        if cursor["incarnation_id"] != payload["incarnation_id"]:
            raise _invalid_reply()
        events = response["events"]
        for event in events:
            if (event["entity_type"] != "run"
                    or not _same_uuid(event["entity_id"], response["run_id"])):
                raise _invalid_reply()
        if events and cursor["after_event_seq"] != max(event["global_seq"] for event in events):
            raise _invalid_reply()


def validate_session_response(raw: bytes, request: dict[str, Any]) -> dict[str, Any]:
    """Strictly decode and validate one SQL-canonical session response.

    Both the frozen SQL writer and this adapter speak the SQL canonical domain
    on this side of the boundary.  The returned value is a semantic object; the
    public bytes are produced separately by :func:`encode_session_response`.
    """
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_WIRE_BYTES:
        raise _invalid_reply()
    try:
        response = sql_canonical.decode(raw)
    except sql_canonical.SqlCanonicalError:
        raise _invalid_reply() from None
    _validate_session_response_value(response, request)
    return response


def encode_session_response(response: dict[str, Any]) -> bytes:
    """Public canonical response bytes published only after COMMIT."""
    try:
        raw = canonical_json_bytes(response)
    except Exception:
        raise _invalid_reply() from None
    if not 0 < len(raw) <= MAX_WIRE_BYTES:
        raise _invalid_reply()
    return raw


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


class _SessionTransactionRunner(SqlByteaTransactionRunner):
    """Session-local transaction boundary with read rollback finalization.

    The shared runner is owned by the Command slice and intentionally remains
    unchanged here.  This subclass preserves its row/type validation and
    pre-commit cleanup semantics exactly, then applies the Session contract:
    read-only poll/wait end by rollback while receipt-bearing verbs commit.
    """

    def execute_session_bytea(
        self,
        *,
        sql: str,
        params: tuple[Any, ...],
        validate_reply: Callable[[bytes], None],
        correlation: str | None,
        read_only: bool,
        max_reply_bytes: int = MAX_WIRE_BYTES,
    ) -> bytes:
        self.ensure_idle(correlation=correlation)

        def invalid_reply() -> PortError:
            return PortError("invalid_reply", SESSION_OPERATION, correlation=correlation)

        try:
            with self._connection.cursor() as cursor:
                cursor.execute(sql, params)
                description = getattr(cursor, "description", None)
                if not isinstance(description, (tuple, list)) or len(description) != 1:
                    raise invalid_reply()
                column = description[0]
                type_code = getattr(column, "type_code", column[1] if len(column) > 1 else None)
                if type_code != 17:
                    raise invalid_reply()
                row = cursor.fetchone()
                if row is None or not isinstance(row, (tuple, list)) or len(row) != 1:
                    raise invalid_reply()
                extra = cursor.fetchone()
                if extra is not None:
                    raise invalid_reply()
            raw_value = row[0]
            if type(raw_value) is bytes:
                raw = raw_value
            elif isinstance(raw_value, memoryview):
                raw = raw_value.tobytes()
            else:
                raise invalid_reply()
            if len(raw) == 0 or len(raw) > max_reply_bytes:
                raise invalid_reply()
            validate_reply(raw)
        except PortError as exc:
            rollback_ok = self._rollback_after_precommit_failure(correlation=correlation)
            if not rollback_ok:
                raise PortError(
                    "db_failure", SESSION_OPERATION, correlation=correlation,
                    connection_usable=False, terminal=True,
                ) from None
            raise PortError(exc.code, exc.operation, correlation=exc.correlation) from None
        except BaseException as exc:
            code = classify_precommit_error(exc)
            rollback_ok = self._rollback_after_precommit_failure(correlation=correlation)
            if not rollback_ok:
                raise PortError(
                    "db_failure", SESSION_OPERATION, correlation=correlation,
                    connection_usable=False, terminal=True,
                ) from None
            raise PortError(code, SESSION_OPERATION, correlation=correlation) from None

        if read_only:
            try:
                self._connection.rollback()
            except BaseException:
                self._discarded = True
                raise PortError(
                    "db_failure", SESSION_OPERATION, correlation=correlation,
                    connection_usable=False, terminal=True,
                ) from None
            if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
                self._discarded = True
                raise PortError(
                    "db_failure", SESSION_OPERATION, correlation=correlation,
                    connection_usable=False, terminal=True,
                )
            return raw

        try:
            self._connection.commit()
        except BaseException as exc:
            state = sqlstate_of(exc)
            # statement_completion_unknown is explicit non-proof, and the
            # operator-intervention class (including 57014 cancellation) can
            # race the point at which the server made the commit durable.
            ambiguous_state = state == "40003" or (state is not None and state.startswith("57"))
            definite_server_rejection = (
                state is not None
                and not state.startswith("08")
                and not ambiguous_state
                and connection_is_open(self._connection)
                and transaction_status(self._connection) == TRANSACTION_STATUS_IDLE
            )
            if definite_server_rejection:
                raise PortError("db_failure", SESSION_OPERATION, correlation=correlation) from None
            self._discarded = True
            raise PortError(
                "commit_unknown", SESSION_OPERATION, correlation=correlation,
                connection_usable=False, terminal=True,
            ) from None

        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            raise PortError(
                "commit_unknown", SESSION_OPERATION, correlation=correlation,
                connection_usable=False, terminal=True,
            )
        return raw


class SqlSessionPort:
    """Dedicated-connection production implementation of the Session port."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._identity = verify_session_writer(connection)
        self._runner = _SessionTransactionRunner(connection, operation=SESSION_OPERATION)
        self._invocation_lock = threading.Lock()

    @property
    def session_user(self) -> str:
        return self._identity.session_user

    @property
    def connection_usable(self) -> bool:
        return not self._runner.discarded and connection_is_open(self._connection)

    def send(self, request_canonical: bytes) -> bytes:
        request = parse_session_request(request_canonical)
        # The frozen SQL functions require their own canonical bytes as the
        # request identity.  Translation happens once, here, before any
        # statement, lock or receipt write: the SQL request bytes are the
        # unique replay identity and are never derived from the response.
        try:
            sql_request = sql_canonical.encode(request)
        except sql_canonical.SqlCanonicalError:
            raise _invalid() from None
        if not 0 < len(sql_request) <= MAX_WIRE_BYTES:
            raise _invalid()
        method = request["method"]
        # A digest is bounded and safe even for the ABI's 512-character keys;
        # never echo caller key/text into the stable error surface.
        correlation = hashlib.sha256(request_canonical).hexdigest()
        if not self._invocation_lock.acquire(blocking=False):
            raise PortError("connection_not_idle", SESSION_OPERATION, correlation=correlation)

        converted: list[bytes] = []

        def validate(raw: bytes) -> None:
            # Decode from the SQL domain, validate the complete public result
            # and re-encode into the public domain all before COMMIT.  A reply
            # that cannot be translated is a pre-commit invalid_reply.
            try:
                response = validate_session_response(raw, request)
                converted.append(encode_session_response(response))
            except PortError as exc:
                raise PortError(
                    exc.code, SESSION_OPERATION, correlation=correlation,
                ) from None
            except Exception:
                raise PortError(
                    "invalid_reply", SESSION_OPERATION, correlation=correlation,
                ) from None

        try:
            # Exactly one SELECT and one owned transaction.  No sleep, retries,
            # implicit reconnection, connection acquisition or caller transaction.
            self._runner.execute_session_bytea(
                sql=SESSION_SQL[method],
                params=(sql_request,),
                validate_reply=validate,
                correlation=correlation,
                read_only=method in {"poll", "wait"},
            )
        finally:
            self._invocation_lock.release()
        if len(converted) != 1:
            raise PortError("invalid_reply", SESSION_OPERATION, correlation=correlation)
        return converted[0]


__all__ = [
    "SESSION_OPERATION", "SESSION_METHODS", "SESSION_SQL", "SESSION_STATEMENTS",
    "SESSION_AUTHORITY_PROBE_SQL", "PAYLOAD_KEYS", "parse_session_request",
    "validate_session_response", "encode_session_response", "verify_session_writer",
    "SqlSessionPort",
]
