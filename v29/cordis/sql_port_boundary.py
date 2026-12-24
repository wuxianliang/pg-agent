"""Shared closed-wire, identity and transaction boundary for V29 SQL ports.

The helpers in this module are deliberately small and mechanical.  They do not
create connections, read environment variables, or infer principals from wire
input.  A composition root injects an already authenticated dedicated connection;
this module verifies the authority shape that the production adapters rely on,
then enforces exactly one owned transaction per port invocation.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from v29.contracts.envelope import (
    SAFE_INTEGER_MAX,
    SAFE_INTEGER_MIN,
    canonical_json_bytes,
    parse_canonical_json,
)
from v29.contracts.errors import CanonicalJSONError

MAX_WIRE_BYTES = 1024 * 1024
SQL_BODY_MAX_DEPTH = 32
SQL_BODY_MAX_OBJECT_KEYS = 200
TRANSACTION_STATUS_IDLE = 0

PORT_ERROR_CODES = frozenset(
    {
        "invalid_request",
        "connection_not_idle",
        "authority_unavailable",
        "unsupported",
        "invalid_reply",
        "db_failure",
        "commit_unknown",
        "invalid_handle",
        "projection_only",
    }
)

AUTHORITY_SQLSTATES = frozenset(
    {
        "0LP01",  # invalid grant/recreate role operation
        "28000",  # invalid authorization specification
        "42501",  # insufficient privilege
        "3D000",  # invalid catalog/database name
        "42P01",  # undefined table
        "42883",  # undefined function
    }
)

UUID_TEXT_LOWER = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
SQL_CANONICAL_DIVERGENT_CHARS = frozenset("\x00\b\t\n\f\r")

WRITER_IDENTITY_PROBE_SQL = (
    "SELECT session_user::text, current_user::text, "
    "pg_encoding_to_char((SELECT encoding FROM pg_database WHERE datname=current_database())), "
    "r.rolcanlogin, r.rolinherit, r.rolsuper, r.rolcreatedb, r.rolcreaterole, "
    "r.rolreplication, r.rolbypassrls "
    "FROM pg_roles r WHERE r.rolname=session_user"
)

WRITER_MEMBERSHIP_PROBE_SQL = (
    "SELECT grp.rolname::text "
    "FROM pg_auth_members m "
    "JOIN pg_roles member ON member.oid=m.member "
    "JOIN pg_roles grp ON grp.oid=m.roleid "
    "WHERE member.rolname=session_user "
    "ORDER BY grp.rolname"
)

COMMAND_AUTHORITY_PROBE_SQL = (
    "SELECT has_schema_privilege(session_user,'v29_cordis','USAGE'), "
    "has_function_privilege(session_user,'v29_cordis.advance(uuid,bytea)','EXECUTE'), "
    "has_function_privilege(session_user,'v29_cordis.principal_id(name)','EXECUTE'), "
    "has_function_privilege(session_user,'v29_cordis.effect_id_for(uuid,text,text)','EXECUTE'), "
    "(SELECT p.prosecdef FROM pg_proc p "
    "WHERE p.oid='v29_cordis.advance(uuid,bytea)'::regprocedure), "
    "(SELECT owner.rolname::text FROM pg_proc p JOIN pg_roles owner ON owner.oid=p.proowner "
    "WHERE p.oid='v29_cordis.advance(uuid,bytea)'::regprocedure)"
)

COMMAND_GROUPS = frozenset({"v29_loader_admin", "v29_runtime"})
OBSERVED_GROUP_ROLES = frozenset(
    {"v29_loader_admin", "v29_runtime", "v29_operator", "v29_readonly"}
)


class PortError(Exception):
    """Stable port failure surface.

    Only ``code``, ``operation``, a bounded safe correlation and irreversible
    connection state are exposed.  Database messages, SQL text, DSNs, payloads
    and raw driver exceptions are intentionally not copied into this object.
    """

    def __init__(
        self,
        code: str,
        operation: str,
        *,
        correlation: str | None = None,
        connection_usable: bool = True,
        terminal: bool = False,
    ) -> None:
        if code not in PORT_ERROR_CODES:
            raise ValueError(f"unknown port error code: {code}")
        if type(operation) is not str or not operation or len(operation) > 128:
            raise ValueError("operation must be bounded non-empty text")
        if correlation is not None:
            if type(correlation) is not str or not correlation or len(correlation) > 128:
                raise ValueError("correlation must be bounded non-empty text")
            if any(char.isspace() or ord(char) < 0x20 for char in correlation):
                raise ValueError("correlation contains unsafe text")
        self.code = code
        self.operation = operation
        self.correlation = correlation
        self.connection_usable = type(connection_usable) is bool and connection_usable
        self.terminal = type(terminal) is bool and terminal
        super().__init__(code, operation)

    def __str__(self) -> str:
        if self.correlation is None:
            return f"{self.code}:{self.operation}"
        return f"{self.code}:{self.operation}:{self.correlation}"


def _port_error(
    code: str,
    operation: str,
    *,
    correlation: str | None = None,
    connection_usable: bool = True,
    terminal: bool = False,
) -> PortError:
    return PortError(
        code,
        operation,
        correlation=correlation,
        connection_usable=connection_usable,
        terminal=terminal,
    )


def parse_wire_bytes(
    data: Any,
    *,
    operation: str,
    error_code: str = "invalid_request",
    max_bytes: int = MAX_WIRE_BYTES,
    correlation: str | None = None,
) -> Any:
    """Parse strict canonical JSON bytes or fail with a stable port error."""

    if type(data) is not bytes:
        raise _port_error(error_code, operation, correlation=correlation)
    if len(data) == 0 or len(data) > max_bytes:
        raise _port_error(error_code, operation, correlation=correlation)
    try:
        return parse_canonical_json(data)
    except (CanonicalJSONError, ValueError, RecursionError):
        raise _port_error(error_code, operation, correlation=correlation) from None


def require_object(value: Any, *, operation: str, error_code: str = "invalid_request") -> dict[str, Any]:
    if type(value) is not dict:
        raise _port_error(error_code, operation)
    return value


def require_exact_keys(
    value: dict[str, Any],
    keys: frozenset[str] | set[str],
    *,
    operation: str,
    error_code: str = "invalid_request",
) -> None:
    if set(value) != set(keys):
        raise _port_error(error_code, operation)


def require_int_range(
    value: Any,
    minimum: int,
    maximum: int,
    *,
    operation: str,
    error_code: str = "invalid_request",
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise _port_error(error_code, operation)
    return value


def require_uuid_text(value: Any, *, operation: str, error_code: str = "invalid_request") -> str:
    if type(value) is not str or UUID_TEXT_LOWER.fullmatch(value) is None:
        raise _port_error(error_code, operation)
    return value


def reject_sql_canonical_divergence(value: Any, *, operation: str) -> None:
    """Reject SQL-bound strings whose PostgreSQL canonical spelling may diverge.

    PostgreSQL ``to_json`` uses short escapes for backspace/tab/newline/feed/
    carriage-return while the frozen Python canonical serializer always uses
    ``\\u00xx`` for C0 controls.  JSONB cannot represent NUL.  Ordinary
    backslashes and all non-control Unicode remain valid.
    """

    def bad_text(text: str) -> bool:
        return any(char in SQL_CANONICAL_DIVERGENT_CHARS for char in text)

    def walk(item: Any) -> bool:
        if type(item) is str:
            return bad_text(item)
        if type(item) is list:
            return any(walk(child) for child in item)
        if type(item) is dict:
            return any(bad_text(key) or walk(child) for key, child in item.items())
        return False

    if walk(value):
        raise _port_error("invalid_request", operation)


def json_depth(value: Any) -> int:
    if type(value) is dict:
        if not value:
            return 1
        return 1 + max(json_depth(item) for item in value.values())
    if type(value) is list:
        if not value:
            return 1
        return 1 + max(json_depth(item) for item in value)
    return 1


def json_object_key_count(value: Any) -> int:
    if type(value) is dict:
        return len(value) + sum(json_object_key_count(item) for item in value.values())
    if type(value) is list:
        return sum(json_object_key_count(item) for item in value)
    return 0


def require_sql_body_limits(body: dict[str, Any], *, operation: str) -> None:
    if json_depth(body) > SQL_BODY_MAX_DEPTH:
        raise _port_error("invalid_request", operation)
    if json_object_key_count(body) > SQL_BODY_MAX_OBJECT_KEYS:
        raise _port_error("invalid_request", operation)
    if len(canonical_json_bytes(body)) > MAX_WIRE_BYTES:
        raise _port_error("invalid_request", operation)


def principal_id_for_login(login: str) -> uuid.UUID:
    """Frozen storage-ID mapping: raw md5(login) bytes rendered as a UUID."""

    if type(login) is not str or not login:
        raise ValueError("login must be non-empty text")
    return uuid.UUID(hashlib.md5(login.encode("utf-8")).hexdigest())


def sqlstate_of(exc: BaseException) -> str | None:
    for name in ("pgcode", "sqlstate"):
        value = getattr(exc, name, None)
        if type(value) is str and len(value) == 5:
            return value
    return None


def connection_is_open(connection: Any) -> bool:
    closed = getattr(connection, "closed", None)
    return closed == 0 or closed is False


def transaction_status(connection: Any) -> int | None:
    getter = getattr(connection, "get_transaction_status", None)
    if callable(getter):
        try:
            value = getter()
        except BaseException:
            return None
    else:
        value = getattr(connection, "transaction_status", None)
    if type(value) is not int:
        return None
    return value


def ensure_idle_connection(
    connection: Any,
    *,
    operation: str,
    correlation: str | None = None,
    discarded: bool = False,
) -> None:
    if discarded:
        raise _port_error(
            "authority_unavailable",
            operation,
            correlation=correlation,
            connection_usable=False,
            terminal=True,
        )
    if not connection_is_open(connection):
        raise _port_error(
            "authority_unavailable",
            operation,
            correlation=correlation,
            connection_usable=False,
            terminal=True,
        )
    if getattr(connection, "autocommit", None) is not False:
        raise _port_error(
            "authority_unavailable",
            operation,
            correlation=correlation,
            connection_usable=False,
            terminal=True,
        )
    if transaction_status(connection) != TRANSACTION_STATUS_IDLE:
        raise _port_error("connection_not_idle", operation, correlation=correlation)


def classify_precommit_error(exc: BaseException) -> str:
    state = sqlstate_of(exc)
    if state == "0A000":
        return "unsupported"
    if state in AUTHORITY_SQLSTATES:
        return "authority_unavailable"
    return "db_failure"


@dataclass(frozen=True)
class VerifiedCommandWriter:
    session_user: str
    database_encoding: str
    group: str


class SqlByteaTransactionRunner:
    """Execute one fixed bytea-returning SELECT inside one owned transaction."""

    def __init__(self, connection: Any, *, operation: str) -> None:
        self._connection = connection
        self._operation = operation
        self._discarded = False

    @property
    def discarded(self) -> bool:
        return self._discarded

    def discard(self) -> None:
        self._discarded = True

    def ensure_idle(self, *, correlation: str | None = None) -> None:
        ensure_idle_connection(
            self._connection,
            operation=self._operation,
            correlation=correlation,
            discarded=self._discarded,
        )

    def _rollback_after_precommit_failure(self, *, correlation: str | None) -> bool:
        try:
            self._connection.rollback()
        except BaseException:
            self._discarded = True
            return False
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            return False
        return True

    def _raise_precommit(
        self,
        code: str,
        *,
        correlation: str | None,
    ) -> None:
        rollback_ok = self._rollback_after_precommit_failure(correlation=correlation)
        if not rollback_ok:
            raise _port_error(
                "db_failure",
                self._operation,
                correlation=correlation,
                connection_usable=False,
                terminal=True,
            )
        raise _port_error(code, self._operation, correlation=correlation)

    @staticmethod
    def _invalid_reply(*, operation: str, correlation: str | None) -> PortError:
        return _port_error("invalid_reply", operation, correlation=correlation)

    def execute_bytea(
        self,
        *,
        sql: str,
        params: tuple[Any, ...],
        validate_reply: Callable[[bytes], None],
        correlation: str | None = None,
        max_reply_bytes: int = MAX_WIRE_BYTES,
    ) -> bytes:
        self.ensure_idle(correlation=correlation)
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(sql, params)
                description = getattr(cursor, "description", None)
                if not isinstance(description, (tuple, list)) or len(description) != 1:
                    raise self._invalid_reply(operation=self._operation, correlation=correlation)
                column = description[0]
                type_code = getattr(column, "type_code", column[1] if len(column) > 1 else None)
                if type_code != 17:
                    raise self._invalid_reply(operation=self._operation, correlation=correlation)
                row = cursor.fetchone()
                if row is None or not isinstance(row, (tuple, list)) or len(row) != 1:
                    raise self._invalid_reply(operation=self._operation, correlation=correlation)
                extra = cursor.fetchone()
                if extra is not None:
                    raise self._invalid_reply(operation=self._operation, correlation=correlation)
            raw_value = row[0]
            if type(raw_value) is bytes:
                raw = raw_value
            elif isinstance(raw_value, memoryview):
                raw = raw_value.tobytes()
            else:
                raise self._invalid_reply(operation=self._operation, correlation=correlation)
            if len(raw) == 0 or len(raw) > max_reply_bytes:
                raise self._invalid_reply(operation=self._operation, correlation=correlation)
            validate_reply(raw)
        except PortError as exc:
            rollback_ok = self._rollback_after_precommit_failure(correlation=correlation)
            if not rollback_ok:
                raise _port_error(
                    "db_failure",
                    self._operation,
                    correlation=correlation,
                    connection_usable=False,
                    terminal=True,
                ) from None
            raise PortError(
                exc.code,
                exc.operation,
                correlation=exc.correlation,
                connection_usable=True,
                terminal=False,
            ) from None
        except BaseException as exc:
            code = classify_precommit_error(exc)
            rollback_ok = self._rollback_after_precommit_failure(correlation=correlation)
            if not rollback_ok:
                raise _port_error(
                    "db_failure",
                    self._operation,
                    correlation=correlation,
                    connection_usable=False,
                    terminal=True,
                ) from None
            raise _port_error(code, self._operation, correlation=correlation) from None

        try:
            self._connection.commit()
        except BaseException as exc:
            state = sqlstate_of(exc)
            definite_server_rejection = (
                state is not None
                and not state.startswith("08")
                and connection_is_open(self._connection)
                and transaction_status(self._connection) == TRANSACTION_STATUS_IDLE
            )
            if definite_server_rejection:
                raise _port_error("db_failure", self._operation, correlation=correlation) from None
            self._discarded = True
            raise _port_error(
                "commit_unknown",
                self._operation,
                correlation=correlation,
                connection_usable=False,
                terminal=True,
            ) from None

        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            raise _port_error(
                "commit_unknown",
                self._operation,
                correlation=correlation,
                connection_usable=False,
                terminal=True,
            )
        return raw


def _fetchall_rows(cursor: Any, *, operation: str) -> list[Any]:
    try:
        rows = cursor.fetchall()
    except BaseException:
        raise _port_error("db_failure", operation) from None
    if type(rows) is not list:
        rows = list(rows)
    return rows


def _probe_failure(
    exc: BaseException,
    *,
    operation: str,
) -> PortError:
    state = sqlstate_of(exc)
    if state in AUTHORITY_SQLSTATES or state == "0A000":
        return _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    return _port_error("db_failure", operation, connection_usable=False, terminal=True)


def verify_command_writer(connection: Any, *, operation: str) -> VerifiedCommandWriter:
    """Verify the dedicated Command writer without granting it new authority.

    The probe runs inside one SELECT-only transaction and always ends it with
    rollback before the identity is returned.  The migration profile is proven
    by the exact version-7 ABI object, owner, SECURITY DEFINER property and
    effective EXECUTE ACL visible to this login; the adapter never substitutes a
    bootstrap connection or reads the migration ledger through another role.
    """

    ensure_idle_connection(connection, operation=operation)
    rollback_needed = False
    try:
        with connection.cursor() as cursor:
            cursor.execute(WRITER_IDENTITY_PROBE_SQL)
            identity_rows = _fetchall_rows(cursor, operation=operation)
            cursor.execute(WRITER_MEMBERSHIP_PROBE_SQL)
            membership_rows = _fetchall_rows(cursor, operation=operation)
            cursor.execute(COMMAND_AUTHORITY_PROBE_SQL)
            authority_rows = _fetchall_rows(cursor, operation=operation)
        rollback_needed = True
    except BaseException as exc:
        try:
            connection.rollback()
        except BaseException:
            pass
        raise _probe_failure(exc, operation=operation) from None

    try:
        connection.rollback()
    except BaseException:
        raise _port_error("db_failure", operation, connection_usable=False, terminal=True) from None
    if transaction_status(connection) != TRANSACTION_STATUS_IDLE:
        raise _port_error("db_failure", operation, connection_usable=False, terminal=True)

    if len(identity_rows) != 1 or len(authority_rows) != 1:
        raise _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    identity = identity_rows[0]
    authority = authority_rows[0]
    if not isinstance(identity, (tuple, list)) or len(identity) != 10:
        raise _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    if not isinstance(authority, (tuple, list)) or len(authority) != 6:
        raise _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)

    (
        session_user,
        current_user,
        database_encoding,
        can_login,
        inherit,
        superuser,
        createdb,
        createrole,
        replication,
        bypassrls,
    ) = identity
    (
        schema_usage,
        advance_execute,
        principal_helper_execute,
        effect_helper_execute,
        advance_security_definer,
        advance_owner,
    ) = authority

    memberships: list[str] = []
    for row in membership_rows:
        if not isinstance(row, (tuple, list)) or len(row) != 1 or type(row[0]) is not str:
            raise _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)
        memberships.append(row[0])

    membership_set = frozenset(memberships)
    valid_shape = (
        type(session_user) is str
        and session_user == current_user
        and database_encoding == "UTF8"
        and can_login is True
        and inherit is True
        and superuser is False
        and createdb is False
        and createrole is False
        and replication is False
        and bypassrls is False
        and len(memberships) == 1
        and len(membership_set) == 1
        and next(iter(membership_set)) in COMMAND_GROUPS
        and not bool(membership_set - COMMAND_GROUPS)
        and schema_usage is True
        and advance_execute is True
        and principal_helper_execute is False
        and effect_helper_execute is False
        and advance_security_definer is True
        and advance_owner == "v29_cordis_executor"
    )
    if not valid_shape:
        raise _port_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    return VerifiedCommandWriter(
        session_user=session_user,
        database_encoding=database_encoding,
        group=next(iter(membership_set)),
    )


__all__ = [
    "MAX_WIRE_BYTES",
    "SQL_BODY_MAX_DEPTH",
    "SQL_BODY_MAX_OBJECT_KEYS",
    "TRANSACTION_STATUS_IDLE",
    "PORT_ERROR_CODES",
    "UUID_TEXT_LOWER",
    "WRITER_IDENTITY_PROBE_SQL",
    "WRITER_MEMBERSHIP_PROBE_SQL",
    "COMMAND_AUTHORITY_PROBE_SQL",
    "COMMAND_GROUPS",
    "PortError",
    "VerifiedCommandWriter",
    "SqlByteaTransactionRunner",
    "parse_wire_bytes",
    "require_object",
    "require_exact_keys",
    "require_int_range",
    "require_uuid_text",
    "reject_sql_canonical_divergence",
    "json_depth",
    "json_object_key_count",
    "require_sql_body_limits",
    "principal_id_for_login",
    "sqlstate_of",
    "connection_is_open",
    "transaction_status",
    "ensure_idle_connection",
    "classify_precommit_error",
    "verify_command_writer",
]
