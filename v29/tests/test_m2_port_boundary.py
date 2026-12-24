#!/usr/bin/env python3
"""V29 M2-A static gate for the shared SQL port transaction boundary.

This suite is pure fault-injection: it never opens a socket or uses a database.
The fake connection exposes psycopg-like transaction state so rollback, commit
failure and commit-unknown branches are assertions rather than mocks of domain
semantics.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes
from v29.cordis.sql_port_boundary import (
    COMMAND_AUTHORITY_PROBE_SQL,
    MAX_WIRE_BYTES,
    PortError,
    SqlByteaTransactionRunner,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    json_depth,
    json_object_key_count,
    parse_wire_bytes,
    principal_id_for_login,
    reject_sql_canonical_divergence,
    require_sql_body_limits,
    verify_command_writer,
)

CASES = 0
BOUNDARY_OPERATION = "boundary.test"
BOUNDARY_SQL = "SELECT fake.bytea(%s)"


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


class FakeDbError(Exception):
    def __init__(self, message: str = "fake database error", *, pgcode: str | None = None) -> None:
        super().__init__(message)
        self.pgcode = pgcode


class FakeColumn:
    def __init__(self, type_code: int | None = 17) -> None:
        self.type_code = type_code

    def __len__(self) -> int:
        return 7

    def __getitem__(self, index: int) -> Any:
        values = (0, self.type_code, 0, 0, 0, 0, 0)
        return values[index]


class FakeCursor:
    def __init__(self, connection: "FakeConnection") -> None:
        self.connection = connection
        self.description: list[FakeColumn] | None = None
        self._rows: list[Any] = []
        self._index = 0
        self.closed = False

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.closed = True

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        check(not self.closed, "fake cursor used after close")
        self.connection.execute_log.append((sql, params))
        self.connection._status = 2
        try:
            rows, type_code = self.connection._execute_result(sql, params)
        except BaseException:
            self.connection._status = 3
            raise
        self._rows = list(rows)
        self._index = 0
        self.description = [FakeColumn(type_code)]

    def fetchone(self) -> Any:
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row

    def fetchall(self) -> list[Any]:
        rows = self._rows[self._index :]
        self._index = len(self._rows)
        return list(rows)


class FakeConnection:
    def __init__(
        self,
        *,
        login: str = "v29c_0123456789abcdef0123",
        group: str = "v29_loader_admin",
        reply: bytes = b'{"v":1,"ok":true}',
    ) -> None:
        self.login = login
        self.group = group
        self.reply = reply
        self.autocommit = False
        self.closed = 0
        self._status = 0
        self.execute_log: list[tuple[str, tuple[Any, ...] | None]] = []
        self.commit_log: list[str] = []
        self.rollback_count = 0
        self.commit_count = 0
        self.close_count = 0
        self.commit_error: BaseException | None = None
        self.commit_error_status = 4
        self.commit_error_closed = 1
        self.after_commit_status = 0
        self.rollback_error: BaseException | None = None
        self.after_rollback_status = 0
        self.probe_faults: dict[str, BaseException] = {}
        self.identity_row: tuple[Any, ...] = self._valid_identity_row()
        self.membership_rows: list[tuple[str]] = [(group,)]
        self.authority_row: tuple[Any, ...] = (
            True,
            True,
            False,
            False,
            True,
            "v29_cordis_executor",
        )
        self.advance_rows: list[Any] | None = None
        self.advance_type_code = 17
        self.handler: Callable[[str, tuple[Any, ...] | None], tuple[list[Any], int]] | None = None

    def _valid_identity_row(self) -> tuple[Any, ...]:
        return (
            self.login,
            self.login,
            "UTF8",
            True,
            True,
            False,
            False,
            False,
            False,
            False,
        )

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == WRITER_IDENTITY_PROBE_SQL:
            return [self.identity_row], 25
        if sql == WRITER_MEMBERSHIP_PROBE_SQL:
            return list(self.membership_rows), 25
        if sql == COMMAND_AUTHORITY_PROBE_SQL:
            return [self.authority_row], 16
        if self.handler is not None:
            return self.handler(sql, params)
        if self.advance_rows is not None:
            return list(self.advance_rows), self.advance_type_code
        return [(memoryview(self.reply),)], 17

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def get_transaction_status(self) -> int:
        return self._status

    def commit(self) -> None:
        self.commit_count += 1
        self.commit_log.append("commit")
        if self.commit_error is not None:
            self._status = self.commit_error_status
            self.closed = self.commit_error_closed
            raise self.commit_error
        self._status = self.after_commit_status

    def rollback(self) -> None:
        self.rollback_count += 1
        self.commit_log.append("rollback")
        if self.rollback_error is not None:
            raise self.rollback_error
        self._status = self.after_rollback_status

    def close(self) -> None:
        self.close_count += 1
        self.closed = 1


def expect_port_error(code: str, fn: Callable[[], Any], label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        check(isinstance(exc.operation, str) and exc.operation, f"{label}: operation is stable bounded text")
        return exc
    check(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


def make_runner(reply: bytes = b'{"v":1,"ok":true}') -> tuple[FakeConnection, SqlByteaTransactionRunner]:
    connection = FakeConnection(reply=reply)
    runner = SqlByteaTransactionRunner(connection, operation=BOUNDARY_OPERATION)
    return connection, runner


def execute_once(runner: SqlByteaTransactionRunner, validate: Callable[[bytes], None] | None = None) -> bytes:
    return runner.execute_bytea(
        sql=BOUNDARY_SQL,
        params=("parameter",),
        validate_reply=validate or (lambda raw: None),
        correlation="00000000-0000-0000-0000-000000000000",
    )


def nested(depth: int) -> Any:
    value: Any = {}
    for _ in range(depth - 1):
        value = {"x": value}
    return value


def many_keys(count: int) -> dict[str, Any]:
    return {f"k{index:03d}": 0 for index in range(count)}


def check_canonical_and_control_boundary() -> None:
    accepted = parse_wire_bytes(canonical_json_bytes({"b": [1, None, "x"], "a": {}}), operation=BOUNDARY_OPERATION)
    check(accepted == {"a": {}, "b": [1, None, "x"]}, "strict canonical bytes parse")
    for label, raw in {
        "duplicate object key": b'{"a":1,"a":2}',
        "noncanonical object order": b'{"b":1,"a":2}',
        "noncanonical whitespace": b'{"a": 1}',
        "invalid utf8": b'{"a":"\xff"}',
        "float rejected": b'{"a":1.0}',
        "unsafe integer rejected": b'{"a":9007199254740992}',
        "trailing bytes rejected": b'{"a":1} ',
        "empty input rejected": b"",
    }.items():
        expect_port_error("invalid_request", lambda raw=raw: parse_wire_bytes(raw, operation=BOUNDARY_OPERATION), label)
    expect_port_error(
        "invalid_request",
        lambda: parse_wire_bytes(bytearray(canonical_json_bytes({})), operation=BOUNDARY_OPERATION),
        "bytearray is not the public bytes type",
    )
    expect_port_error(
        "invalid_request",
        lambda: parse_wire_bytes(b"{}", operation=BOUNDARY_OPERATION, max_bytes=1),
        "configured byte limit is enforced",
    )

    safe_value = {"text": "unicode snowman ☃ and ordinary backslash \\", "key\\": ["✓"]}
    reject_sql_canonical_divergence(safe_value, operation=BOUNDARY_OPERATION)
    check(True, "unicode and ordinary backslash are inside the compatible subset")
    for char_name, char in {
        "NUL": "\x00",
        "backspace": "\b",
        "tab": "\t",
        "newline": "\n",
        "form feed": "\f",
        "carriage return": "\r",
    }.items():
        expect_port_error(
            "invalid_request",
            lambda char=char: reject_sql_canonical_divergence({"x": "a" + char}, operation=BOUNDARY_OPERATION),
            f"SQL canonical divergence rejects {char_name} in values",
        )
        expect_port_error(
            "invalid_request",
            lambda char=char: reject_sql_canonical_divergence({"x" + char: 1}, operation=BOUNDARY_OPERATION),
            f"SQL canonical divergence rejects {char_name} in keys",
        )

    check(json_depth({}) == 1, "empty object depth matches SQL walk")
    check(json_depth(nested(32)) == 32, "depth 32 boundary is measured")
    require_sql_body_limits(nested(32), operation=BOUNDARY_OPERATION)
    check(True, "depth 32 body is accepted")
    expect_port_error(
        "invalid_request",
        lambda: require_sql_body_limits(nested(33), operation=BOUNDARY_OPERATION),
        "depth 33 body is rejected before SQL",
    )
    check(json_object_key_count({"a": {"b": 1}, "c": [{"d": 2}]}) == 4, "recursive object key count")
    require_sql_body_limits(many_keys(200), operation=BOUNDARY_OPERATION)
    check(True, "200 object keys are accepted")
    expect_port_error(
        "invalid_request",
        lambda: require_sql_body_limits(many_keys(201), operation=BOUNDARY_OPERATION),
        "201 object keys are rejected before SQL",
    )


def check_writer_authority_probe() -> None:
    for group in ("v29_loader_admin", "v29_runtime"):
        connection = FakeConnection(group=group)
        identity = verify_command_writer(connection, operation=BOUNDARY_OPERATION)
        check(identity.session_user == connection.login, f"{group}: verified session user")
        check(identity.group == group, f"{group}: verified exactly one writer group")
        check(connection.rollback_count == 1, f"{group}: probe transaction ends by rollback")
        check(connection.get_transaction_status() == 0, f"{group}: probe returns connection to IDLE")
        check(
            [sql for sql, _ in connection.execute_log]
            == [WRITER_IDENTITY_PROBE_SQL, WRITER_MEMBERSHIP_PROBE_SQL, COMMAND_AUTHORITY_PROBE_SQL],
            f"{group}: probe uses fixed static SQL statements in order",
        )

    busy = FakeConnection()
    busy._status = 2
    error = expect_port_error(
        "connection_not_idle",
        lambda: verify_command_writer(busy, operation=BOUNDARY_OPERATION),
        "constructor refuses a caller-owned busy transaction",
    )
    check(error.connection_usable is True, "busy rejection does not claim connection destruction")
    check(busy.execute_log == [] and busy.rollback_count == 0, "busy constructor probe issues no SQL and no rollback")

    autocommit = FakeConnection()
    autocommit.autocommit = True
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(autocommit, operation=BOUNDARY_OPERATION),
        "constructor requires autocommit=false",
    )

    mismatched = FakeConnection()
    row = list(mismatched.identity_row)
    row[1] = "v29_runtime"
    mismatched.identity_row = tuple(row)
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(mismatched, operation=BOUNDARY_OPERATION),
        "constructor rejects session_user/current_user drift",
    )
    check(mismatched.rollback_count == 1, "authority mismatch probe still rolls back its own SELECT transaction")

    multi = FakeConnection()
    multi.membership_rows = [("v29_loader_admin",), ("v29_runtime",)]
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(multi, operation=BOUNDARY_OPERATION),
        "constructor rejects multiple role membership",
    )

    for group in ("v29_operator", "v29_readonly"):
        denied = FakeConnection(group=group)
        denied.authority_row = (True, False, False, False, True, "v29_cordis_executor")
        expect_port_error(
            "authority_unavailable",
            lambda denied=denied: verify_command_writer(denied, operation=BOUNDARY_OPERATION),
            f"{group}: constructor refuses the non-writer ACL/profile",
        )

    helper_open = FakeConnection()
    helper_open.authority_row = (True, True, True, False, True, "v29_cordis_executor")
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(helper_open, operation=BOUNDARY_OPERATION),
        "constructor refuses an internal principal helper with EXECUTE authority",
    )

    wrong_owner = FakeConnection()
    wrong_owner.authority_row = (True, True, False, False, True, "v29_bootstrap")
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(wrong_owner, operation=BOUNDARY_OPERATION),
        "constructor rejects drifted advance ownership",
    )

    invoker = FakeConnection()
    invoker.authority_row = (True, True, False, False, False, "v29_cordis_executor")
    expect_port_error(
        "authority_unavailable",
        lambda: verify_command_writer(invoker, operation=BOUNDARY_OPERATION),
        "constructor requires the frozen SECURITY DEFINER writer",
    )

    for pgcode, expected in (("42501", "authority_unavailable"), ("42883", "authority_unavailable"), ("XX000", "db_failure")):
        faulty = FakeConnection()
        faulty.probe_faults[WRITER_IDENTITY_PROBE_SQL] = FakeDbError(pgcode=pgcode)
        expect_port_error(
            expected,
            lambda faulty=faulty: verify_command_writer(faulty, operation=BOUNDARY_OPERATION),
            f"constructor probe SQLSTATE {pgcode} maps to {expected}",
        )


def check_success_and_reply_faults() -> None:
    connection, runner = make_runner()
    raw = execute_once(runner)
    check(raw == b'{"v":1,"ok":true}', "bytea response is returned byte-for-byte after commit")
    check(connection.execute_log == [(BOUNDARY_SQL, ("parameter",))], "exactly one fixed SELECT is executed")
    check(connection.commit_count == 1 and connection.rollback_count == 0, "success commits once without rollback")
    check(connection.get_transaction_status() == 0, "successful exit is IDLE")

    connection, runner = make_runner()
    connection.advance_rows = [(b'{"v":1,"ok":true}',)]
    raw = execute_once(runner)
    check(raw == b'{"v":1,"ok":true}', "exact bytes values are accepted without coercion")
    connection, runner = make_runner()
    connection.advance_rows = [(bytearray(b'{"v":1,"ok":true}'),)]
    expect_port_error("invalid_reply", lambda: execute_once(runner), "bytearray bytea substitute is rejected")
    check(connection.rollback_count == 1 and connection.commit_count == 0, "wrong bytea type rolls back before commit")

    fault_rows = [
        ("missing row", [], "invalid_reply"),
        ("multiple rows", [(memoryview(b'{"v":1}'),), (memoryview(b'{"v":1}'),)], "invalid_reply"),
        ("NULL bytea", [(None,)], "invalid_reply"),
        ("non-bytea Python value", [(17,)], "invalid_reply"),
    ]
    for label, rows, expected in fault_rows:
        connection, runner = make_runner()
        connection.advance_rows = rows
        expect_port_error(expected, lambda runner=runner: execute_once(runner), label)
        check(connection.rollback_count == 1 and connection.commit_count == 0, f"{label}: pre-commit rollback")
        check(connection.execute_log.count((BOUNDARY_SQL, ("parameter",))) == 1, f"{label}: no automatic retry")

    wrong_type = FakeConnection()
    wrong_type.advance_rows = [(memoryview(b'{"v":1,"ok":true}'),)]
    wrong_type.advance_type_code = 25
    runner = SqlByteaTransactionRunner(wrong_type, operation=BOUNDARY_OPERATION)
    expect_port_error("invalid_reply", lambda: execute_once(runner), "non-bytea result type code is rejected")
    check(wrong_type.commit_count == 0 and wrong_type.rollback_count == 1, "wrong type code rolls back before commit")

    connection, runner = make_runner(reply=b'{"not":"canonical", "x":1}')
    expect_port_error(
        "invalid_reply",
        lambda: execute_once(runner, lambda raw: (_ for _ in ()).throw(PortError("invalid_reply", BOUNDARY_OPERATION))),
        "validator failure happens before commit",
    )
    check(connection.commit_count == 0 and connection.rollback_count == 1, "validator failure rolls back")

    connection, runner = make_runner()
    connection._status = 2
    expect_port_error("connection_not_idle", lambda: execute_once(runner), "busy caller transaction rejected at entry")
    check(connection.execute_log == [] and connection.commit_count == 0 and connection.rollback_count == 0,
          "busy entry does not execute, commit or rollback")


def check_execution_and_rollback_faults() -> None:
    for pgcode, expected in (("0A000", "unsupported"), ("42501", "authority_unavailable"), ("57014", "db_failure")):
        connection = FakeConnection()

        def fail(sql: str, params: tuple[Any, ...] | None, pgcode=pgcode) -> tuple[list[Any], int]:
            raise FakeDbError(pgcode=pgcode)

        connection.handler = fail
        runner = SqlByteaTransactionRunner(connection, operation=BOUNDARY_OPERATION)
        expect_port_error(expected, lambda runner=runner: execute_once(runner), f"execute SQLSTATE {pgcode}")
        check(connection.rollback_count == 1 and connection.commit_count == 0, f"{pgcode}: execution failure rolls back")
        check(not runner.discarded, f"{pgcode}: successful rollback leaves connection measurable")

    connection = FakeConnection()

    def fail_execute(sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        raise FakeDbError(pgcode="XX000")

    connection.handler = fail_execute
    connection.rollback_error = FakeDbError("rollback failed")
    runner = SqlByteaTransactionRunner(connection, operation=BOUNDARY_OPERATION)
    error = expect_port_error("db_failure", lambda: execute_once(runner), "rollback failure is terminal")
    check(error.connection_usable is False and error.terminal is True, "rollback failure exposes irreversible state")
    check(runner.discarded, "rollback failure discards the runner")
    expect_port_error("authority_unavailable", lambda: execute_once(runner), "discarded runner cannot be reused")
    check(len(connection.execute_log) == 1 and connection.commit_count == 0, "discarded runner performs no retry")


def check_commit_faults() -> None:
    connection, runner = make_runner()
    connection.commit_error = FakeDbError("serialization failure", pgcode="40001")
    connection.commit_error_status = 0
    connection.commit_error_closed = 0
    error = expect_port_error("db_failure", lambda: execute_once(runner), "definite server commit rejection")
    check(error.connection_usable is True and error.terminal is False, "proven aborted commit is not commit-unknown")
    check(connection.commit_count == 1 and len(connection.execute_log) == 1, "commit failure is never retried")

    connection, runner = make_runner()
    connection.commit_error = FakeDbError("server closed the connection")
    connection.commit_error_status = 4
    connection.commit_error_closed = 1
    error = expect_port_error("commit_unknown", lambda: execute_once(runner), "lost commit ACK is commit_unknown")
    check(error.connection_usable is False and error.terminal is True, "commit_unknown exposes irreversible state")
    check(runner.discarded, "commit_unknown discards the runner")
    check(connection.commit_count == 1 and len(connection.execute_log) == 1, "commit_unknown performs no automatic retry")
    expect_port_error("authority_unavailable", lambda: execute_once(runner), "commit_unknown runner stays discarded")
    check(connection.commit_count == 1 and len(connection.execute_log) == 1, "post-discard call cannot replay")

    connection, runner = make_runner()
    connection.after_commit_status = 2
    error = expect_port_error("commit_unknown", lambda: execute_once(runner), "unverifiable post-commit state is unknown")
    check(error.terminal is True and runner.discarded, "post-commit non-IDLE state discards the runner")

    connection, runner = make_runner()
    connection.commit_error = FakeDbError("deadlock", pgcode="40P01")
    connection.commit_error_status = 4
    connection.commit_error_closed = 0
    error = expect_port_error("commit_unknown", lambda: execute_once(runner), "server error without proof of abort is unknown")
    check(error.terminal is True and runner.discarded, "unproven commit state is terminal")


def check_principal_storage_id() -> None:
    principal = principal_id_for_login("v29c_0123456789abcdef0123")
    check(str(principal) == "0e2c8b98-4db6-2c66-a9f5-089b9d099217", "principal helper is frozen md5 bytes as UUID")


def main() -> int:
    check_canonical_and_control_boundary()
    check_writer_authority_probe()
    check_success_and_reply_faults()
    check_execution_and_rollback_faults()
    check_commit_faults()
    check_principal_storage_id()
    print(f"[passed] v29 m2 port boundary static checks; cases={CASES}; live_cases=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
