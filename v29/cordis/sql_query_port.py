"""Production SQL implementation of the V29 Cordis Query port.

The public surface is a pair of closed point projections over an independent
read-only observer connection.  The queried subject is never supplied by wire
bytes or by a username parameter: construction verifies an already
authenticated trusted writer/session connection and permanently binds that
connection's ``session_user`` to the instance.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_json_bytes
from v29.cordis.sql_command_port import COMMAND_KINDS
from v29.cordis.sql_port_boundary import (
    AUTHORITY_SQLSTATES,
    PortError,
    TRANSACTION_STATUS_IDLE,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    classify_precommit_error,
    ensure_idle_connection,
    parse_wire_bytes,
    principal_id_for_login,
    reject_sql_canonical_divergence,
    require_uuid_text,
    sqlstate_of,
    transaction_status,
    verify_command_writer,
)

QUERY_PARSE_OPERATION = "query.parse"
QUERY_CONSTRUCT_OPERATION = "query.construct"
COMMAND_RECEIPT_OPERATION = "query.command_receipt"
CURRENT_RUN_OPERATION = "query.current_run"

SET_TRANSACTION_READ_ONLY_SQL = "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"

COMMAND_RECEIPT_SQL = (
    "SELECT verb AS kind, effect_id::text AS effect_id, request_state "
    "FROM v29_cordis.requests "
    "WHERE principal=%s AND request_key=%s "
    "AND verb IN ('command_install','command_reconcile','command_dispose')"
)
CURRENT_RUN_SQL = (
    "SELECT r.run_id::text AS run_id, b.binding_generation, r.status "
    "FROM v29_cordis.session_bindings b "
    "JOIN v29_cordis.runs r ON r.run_id=b.current_run_id "
    "WHERE b.principal=%s AND b.session_id=%s::uuid"
)

OBSERVER_AUTHORITY_PROBE_SQL = (
    "SELECT has_schema_privilege(session_user,'v29_cordis','USAGE'), "
    "has_table_privilege(session_user,'v29_cordis.requests','SELECT'), "
    "has_table_privilege(session_user,'v29_cordis.session_bindings','SELECT'), "
    "has_table_privilege(session_user,'v29_cordis.runs','SELECT'), "
    "has_any_column_privilege(session_user,'v29_cordis.requests','INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.requests','UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.requests','DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.requests','TRUNCATE'), "
    "has_any_column_privilege(session_user,'v29_cordis.session_bindings','INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.session_bindings','UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.session_bindings','DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.session_bindings','TRUNCATE'), "
    "has_any_column_privilege(session_user,'v29_cordis.runs','INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.runs','UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.runs','DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.runs','TRUNCATE'), "
    "has_function_privilege(session_user,'v29_cordis.advance(uuid,bytea)','EXECUTE'), "
    "pg_has_role(session_user,'v29_loader_admin','USAGE'), "
    "pg_has_role(session_user,'v29_runtime','USAGE'), "
    "pg_has_role(session_user,'v29_operator','USAGE'), "
    "(SELECT owner.rolname::text FROM pg_namespace n JOIN pg_roles owner ON owner.oid=n.nspowner "
    "WHERE n.nspname='v29_cordis'), "
    "has_table_privilege(session_user,'v29_migrations.schema_migrations','SELECT')"
)

OBSERVER_PROFILE_PROBE_SQL = (
    "SELECT version, name FROM v29_migrations.schema_migrations ORDER BY version"
)

_G2_CHAIN = (
    (1, "0001_cordis_base"),
    (2, "0002_cordis_lifecycle"),
    (3, "0003_exec_base"),
    (4, "0004_exec_runtime"),
    (5, "0005_runtime_projection"),
    (7, "0007_cordis_kernel"),
)
_G4_CHAIN = _G2_CHAIN + (
    (8, "0008_exec_obligations"),
    (9, "0009_runtime_agent_run"),
)
OBSERVER_PROFILE_CHAINS = {
    "g2": _G2_CHAIN,
    "g4": _G4_CHAIN,
}

QUERY_KINDS = frozenset({"command_receipt", "current_run"})
COMMAND_RECEIPT_REQUEST_KEYS = frozenset({"v", "kind", "request_key"})
CURRENT_RUN_REQUEST_KEYS = frozenset({"v", "kind", "session_id"})
REQUEST_STATES = frozenset({"pending", "committed", "unknown", "resolved"})
RUN_STATUSES = frozenset(
    {
        "running",
        "waiting_interaction",
        "awaiting_reconciliation",
        "blocked_unknown",
        "compensating",
        "terminal_success",
        "terminal_failure",
        "terminal_cancelled",
        "terminal_blocked",
    }
)

COMMAND_RECEIPT_COLUMNS = ("kind", "effect_id", "request_state")
CURRENT_RUN_COLUMNS = ("run_id", "binding_generation", "status")
NOT_FOUND_BYTES = canonical_json_bytes({"v": 1, "error": {"code": "not_found_or_denied"}})


@dataclass(frozen=True)
class VerifiedQueryObserver:
    session_user: str
    database_encoding: str
    profile: str


@dataclass(frozen=True)
class VerifiedQuerySubject:
    session_user: str
    group: str


def _construction_error(
    code: str,
    *,
    connection_usable: bool = False,
    terminal: bool = True,
) -> PortError:
    return PortError(
        code,
        QUERY_CONSTRUCT_OPERATION,
        connection_usable=connection_usable,
        terminal=terminal,
    )


def _invalid(operation: str) -> PortError:
    return PortError("invalid_request", operation)


def _invalid_reply(operation: str) -> PortError:
    return PortError("invalid_reply", operation)


def _fetchall_rows(cursor: Any, *, operation: str) -> list[Any]:
    try:
        rows = cursor.fetchall()
    except BaseException:
        raise PortError("db_failure", operation, connection_usable=False, terminal=True) from None
    if type(rows) is not list:
        rows = list(rows)
    return rows


def _probe_rollback(connection: Any) -> bool:
    try:
        connection.rollback()
    except BaseException:
        return False
    return transaction_status(connection) == TRANSACTION_STATUS_IDLE


def _classify_observer_probe_error(exc: BaseException) -> str:
    state = sqlstate_of(exc)
    if state in AUTHORITY_SQLSTATES or state == "0A000":
        return "authority_unavailable"
    return "db_failure"


def verify_query_observer(connection: Any, *, operation: str = QUERY_CONSTRUCT_OPERATION) -> VerifiedQueryObserver:
    """Verify the dedicated read-only observer and end its probe IDLE.

    The probe itself is one ``READ ONLY`` transaction finished by rollback.  It
    proves the exact authenticated login shape, single readonly membership,
    UTF-8 database, needed SELECT grants, absence of table-write and writer
    function/role authority, Cordis ownership, and an exact g2/g4 migration
    profile.  No privilege is granted or inferred from a bootstrap connection.
    """

    ensure_idle_connection(connection, operation=operation)
    try:
        with connection.cursor() as cursor:
            cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
            cursor.execute(WRITER_IDENTITY_PROBE_SQL)
            identity_rows = _fetchall_rows(cursor, operation=operation)
            cursor.execute(WRITER_MEMBERSHIP_PROBE_SQL)
            membership_rows = _fetchall_rows(cursor, operation=operation)
            cursor.execute(OBSERVER_AUTHORITY_PROBE_SQL)
            authority_rows = _fetchall_rows(cursor, operation=operation)
            cursor.execute(OBSERVER_PROFILE_PROBE_SQL)
            profile_rows = _fetchall_rows(cursor, operation=operation)
    except PortError as exc:
        _probe_rollback(connection)
        raise _construction_error(exc.code) from None
    except BaseException as exc:
        code = _classify_observer_probe_error(exc)
        rollback_ok = _probe_rollback(connection)
        if not rollback_ok:
            raise _construction_error("db_failure") from None
        raise _construction_error(code) from None

    if not _probe_rollback(connection):
        raise _construction_error("db_failure")

    if len(identity_rows) != 1 or len(authority_rows) != 1:
        raise _construction_error("authority_unavailable")
    identity = identity_rows[0]
    authority = authority_rows[0]
    if not isinstance(identity, (tuple, list)) or len(identity) != 10:
        raise _construction_error("authority_unavailable")
    if not isinstance(authority, (tuple, list)) or len(authority) != 22:
        raise _construction_error("authority_unavailable")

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
        requests_select,
        bindings_select,
        runs_select,
        requests_insert,
        requests_update,
        requests_delete,
        requests_truncate,
        bindings_insert,
        bindings_update,
        bindings_delete,
        bindings_truncate,
        runs_insert,
        runs_update,
        runs_delete,
        runs_truncate,
        advance_execute,
        loader_role,
        runtime_role,
        operator_role,
        schema_owner,
        migrations_select,
    ) = authority

    memberships: list[str] = []
    for row in membership_rows:
        if not isinstance(row, (tuple, list)) or len(row) != 1 or type(row[0]) is not str:
            raise _construction_error("authority_unavailable")
        memberships.append(row[0])

    valid_identity = (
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
    )
    valid_membership = memberships == ["v29_readonly"]
    valid_read_acl = (
        schema_usage is True
        and requests_select is True
        and bindings_select is True
        and runs_select is True
        and migrations_select is True
    )
    write_flags = (
        requests_insert,
        requests_update,
        requests_delete,
        requests_truncate,
        bindings_insert,
        bindings_update,
        bindings_delete,
        bindings_truncate,
        runs_insert,
        runs_update,
        runs_delete,
        runs_truncate,
    )
    valid_no_write = all(flag is False for flag in write_flags)
    valid_no_writer = (
        advance_execute is False
        and loader_role is False
        and runtime_role is False
        and operator_role is False
        and schema_owner == "v29_cordis_executor"
        and session_user != schema_owner
    )
    if not (valid_identity and valid_membership and valid_read_acl and valid_no_write and valid_no_writer):
        raise _construction_error("authority_unavailable")

    observed_chain: list[tuple[int, str]] = []
    for row in profile_rows:
        if (
            not isinstance(row, (tuple, list))
            or len(row) != 2
            or type(row[0]) is not int
            or type(row[1]) is not str
        ):
            raise _construction_error("authority_unavailable")
        observed_chain.append((row[0], row[1]))
    profile = None
    for profile_name, expected_chain in OBSERVER_PROFILE_CHAINS.items():
        if tuple(observed_chain) == expected_chain:
            profile = profile_name
            break
    if profile is None:
        raise _construction_error("authority_unavailable")

    return VerifiedQueryObserver(
        session_user=session_user,
        database_encoding=database_encoding,
        profile=profile,
    )


def verify_query_subject(connection: Any) -> VerifiedQuerySubject:
    """Bind a subject only from a verified trusted writer/session connection."""

    if connection is None or isinstance(connection, (str, bytes, bytearray)):
        raise _construction_error("authority_unavailable")
    if not callable(getattr(connection, "cursor", None)):
        raise _construction_error("authority_unavailable")
    try:
        identity = verify_command_writer(connection, operation=QUERY_CONSTRUCT_OPERATION)
    except PortError as exc:
        if exc.code == "connection_not_idle":
            raise
        if exc.code == "db_failure":
            raise _construction_error("db_failure") from None
        raise _construction_error("authority_unavailable") from None
    return VerifiedQuerySubject(session_user=identity.session_user, group=identity.group)


def parse_query_request(request_canonical: bytes) -> dict[str, Any]:
    """Parse and locally validate one closed Query wire object."""

    value = parse_wire_bytes(request_canonical, operation=QUERY_PARSE_OPERATION)
    if type(value) is not dict:
        raise _invalid(QUERY_PARSE_OPERATION)
    if type(value.get("v")) is not int or value["v"] != 1:
        raise _invalid(QUERY_PARSE_OPERATION)
    kind = value.get("kind")
    if type(kind) is not str or kind not in QUERY_KINDS:
        raise _invalid(QUERY_PARSE_OPERATION)
    if kind == "command_receipt":
        if set(value) != set(COMMAND_RECEIPT_REQUEST_KEYS):
            raise _invalid(QUERY_PARSE_OPERATION)
        request_key = value["request_key"]
        if type(request_key) is not str or not 1 <= len(request_key) <= 512 or not request_key.strip():
            raise _invalid(QUERY_PARSE_OPERATION)
    else:
        if set(value) != set(CURRENT_RUN_REQUEST_KEYS):
            raise _invalid(QUERY_PARSE_OPERATION)
        require_uuid_text(value["session_id"], operation=QUERY_PARSE_OPERATION)
    reject_sql_canonical_divergence(value, operation=QUERY_PARSE_OPERATION)
    return value


def _column_name(column: Any) -> Any:
    name = getattr(column, "name", None)
    if type(name) is str:
        return name
    try:
        return column[0]
    except BaseException:
        return None


def _validate_projection_description(description: Any, expected: tuple[str, ...], *, operation: str) -> None:
    if not isinstance(description, (tuple, list)) or len(description) != len(expected):
        raise _invalid_reply(operation)
    if tuple(_column_name(column) for column in description) != expected:
        raise _invalid_reply(operation)


class _SqlReadOnlyQueryRunner:
    """Run one fixed projection SELECT in one owned READ ONLY transaction."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._discarded = False
        self._lock = threading.Lock()

    @property
    def discarded(self) -> bool:
        return self._discarded

    def discard(self) -> None:
        self._discarded = True

    def ensure_idle(self, *, operation: str) -> None:
        ensure_idle_connection(
            self._connection,
            operation=operation,
            discarded=self._discarded,
        )

    def _rollback_after_failure(self) -> bool:
        try:
            self._connection.rollback()
        except BaseException:
            self._discarded = True
            return False
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            return False
        return True

    def execute_projection(
        self,
        *,
        sql: str,
        params: tuple[Any, ...],
        columns: tuple[str, ...],
        project_row: Callable[[Any], dict[str, Any] | None],
        operation: str,
    ) -> dict[str, Any] | None:
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", operation)
        try:
            self.ensure_idle(operation=operation)
            try:
                with self._connection.cursor() as cursor:
                    cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
                    cursor.execute(sql, params)
                    _validate_projection_description(
                        getattr(cursor, "description", None), columns, operation=operation
                    )
                    row = cursor.fetchone()
                    extra = cursor.fetchone()
                if extra is not None:
                    raise _invalid_reply(operation)
                projected = project_row(row)
            except PortError as exc:
                rollback_ok = self._rollback_after_failure()
                if not rollback_ok:
                    raise PortError(
                        "db_failure",
                        operation,
                        connection_usable=False,
                        terminal=True,
                    ) from None
                raise PortError(exc.code, operation) from None
            except BaseException as exc:
                code = classify_precommit_error(exc)
                rollback_ok = self._rollback_after_failure()
                if not rollback_ok:
                    raise PortError(
                        "db_failure",
                        operation,
                        connection_usable=False,
                        terminal=True,
                    ) from None
                raise PortError(code, operation) from None

            try:
                self._connection.rollback()
            except BaseException:
                self._discarded = True
                raise PortError(
                    "db_failure",
                    operation,
                    connection_usable=False,
                    terminal=True,
                ) from None
            if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
                self._discarded = True
                raise PortError(
                    "db_failure",
                    operation,
                    connection_usable=False,
                    terminal=True,
                )
            return projected
        finally:
            self._lock.release()


def project_command_receipt_row(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    operation = COMMAND_RECEIPT_OPERATION
    if not isinstance(row, (tuple, list)) or len(row) != 3:
        raise _invalid_reply(operation)
    kind, effect_id, request_state = row
    if type(kind) is not str or kind not in COMMAND_KINDS:
        raise _invalid_reply(operation)
    if effect_id is not None:
        if type(effect_id) is not str:
            raise _invalid_reply(operation)
        require_uuid_text(effect_id, operation=operation, error_code="invalid_reply")
    if type(request_state) is not str or request_state not in REQUEST_STATES:
        raise _invalid_reply(operation)
    return {"kind": kind, "effect_id": effect_id, "request_state": request_state}


def project_current_run_row(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    operation = CURRENT_RUN_OPERATION
    if not isinstance(row, (tuple, list)) or len(row) != 3:
        raise _invalid_reply(operation)
    run_id, binding_generation, status = row
    if type(run_id) is not str:
        raise _invalid_reply(operation)
    require_uuid_text(run_id, operation=operation, error_code="invalid_reply")
    if (
        type(binding_generation) is not int
        or not 1 <= binding_generation <= SAFE_INTEGER_MAX
    ):
        raise _invalid_reply(operation)
    if type(status) is not str or status not in RUN_STATUSES:
        raise _invalid_reply(operation)
    return {
        "run_id": run_id,
        "binding_generation": binding_generation,
        "status": status,
    }


class SqlQueryPort:
    """Dedicated-observer production implementation of ``CordisQueryPort``."""

    def __init__(self, observer_connection: Any, subject_connection: Any) -> None:
        if observer_connection is subject_connection:
            raise _construction_error("authority_unavailable")
        subject = verify_query_subject(subject_connection)
        observer = verify_query_observer(observer_connection, operation=QUERY_CONSTRUCT_OPERATION)
        if observer.session_user == subject.session_user:
            raise _construction_error("authority_unavailable")
        self._subject = subject
        self._observer = observer
        self._subject_principal = principal_id_for_login(subject.session_user)
        self._runner = _SqlReadOnlyQueryRunner(observer_connection)

    @property
    def subject_login(self) -> str:
        return self._subject.session_user

    @property
    def observer_login(self) -> str:
        return self._observer.session_user

    @property
    def profile(self) -> str:
        return self._observer.profile

    @property
    def subject_principal_id(self) -> uuid.UUID:
        return self._subject_principal

    def query(self, request_canonical: bytes) -> bytes:
        request = parse_query_request(request_canonical)
        kind = request["kind"]
        if kind == "command_receipt":
            operation = COMMAND_RECEIPT_OPERATION
            result = self._runner.execute_projection(
                sql=COMMAND_RECEIPT_SQL,
                params=(str(self._subject_principal), request["request_key"]),
                columns=COMMAND_RECEIPT_COLUMNS,
                project_row=project_command_receipt_row,
                operation=operation,
            )
        else:
            operation = CURRENT_RUN_OPERATION
            result = self._runner.execute_projection(
                sql=CURRENT_RUN_SQL,
                params=(self.subject_login, request["session_id"]),
                columns=CURRENT_RUN_COLUMNS,
                project_row=project_current_run_row,
                operation=operation,
            )
        if result is None:
            return NOT_FOUND_BYTES
        return canonical_json_bytes({"v": 1, "kind": kind, "result": result})


__all__ = [
    "QUERY_PARSE_OPERATION",
    "QUERY_CONSTRUCT_OPERATION",
    "COMMAND_RECEIPT_OPERATION",
    "CURRENT_RUN_OPERATION",
    "SET_TRANSACTION_READ_ONLY_SQL",
    "COMMAND_RECEIPT_SQL",
    "CURRENT_RUN_SQL",
    "OBSERVER_AUTHORITY_PROBE_SQL",
    "OBSERVER_PROFILE_PROBE_SQL",
    "OBSERVER_PROFILE_CHAINS",
    "QUERY_KINDS",
    "COMMAND_RECEIPT_REQUEST_KEYS",
    "CURRENT_RUN_REQUEST_KEYS",
    "REQUEST_STATES",
    "RUN_STATUSES",
    "COMMAND_RECEIPT_COLUMNS",
    "CURRENT_RUN_COLUMNS",
    "NOT_FOUND_BYTES",
    "VerifiedQueryObserver",
    "VerifiedQuerySubject",
    "verify_query_observer",
    "verify_query_subject",
    "parse_query_request",
    "project_command_receipt_row",
    "project_current_run_row",
    "SqlQueryPort",
]
