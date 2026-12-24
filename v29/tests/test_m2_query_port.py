#!/usr/bin/env python3
"""V29 M2-B gate for the production SQL Query port.

Without ``--live`` this is a pure closed-wire/fault-injection suite.  With
``--live`` it additionally uses disposable ScratchCluster instances, the frozen
migration registries, and ordinary test LOGIN subjects; the behavior under test
is only the production ``SqlQueryPort`` projection boundary.
"""
from __future__ import annotations

import copy
import hashlib
import inspect
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_m2_port_boundary as boundary  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.sql_command_port import SqlCommandPort  # noqa: E402
from v29.cordis.sql_port_boundary import (  # noqa: E402
    COMMAND_AUTHORITY_PROBE_SQL,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    PortError,
    principal_id_for_login,
)
from v29.cordis.sql_query_port import (  # noqa: E402
    COMMAND_RECEIPT_COLUMNS,
    COMMAND_RECEIPT_SQL,
    CURRENT_RUN_COLUMNS,
    CURRENT_RUN_SQL,
    OBSERVER_AUTHORITY_PROBE_SQL,
    OBSERVER_PROFILE_CHAINS,
    OBSERVER_PROFILE_PROBE_SQL,
    SET_TRANSACTION_READ_ONLY_SQL,
    SqlQueryPort,
    parse_query_request,
)

STATIC_CASES = 0
LIVE_CASES = 0
STATIC_SUBJECT_LOGIN = "v29c_0123456789abcdef0123"
STATIC_OBSERVER_LOGIN = "v29c_abcdef0123456789abcd"
STATIC_EFFECT_ID = "ce88685a-a646-6fc3-38cc-dfc754b0ac10"
STATIC_RUN_ID = "ce88685a-a646-6fc3-38cc-dfc754b0ac11"
STATIC_SESSION_ID = "ce88685a-a646-6fc3-38cc-dfc754b0ac12"
EXPECTED_NOT_FOUND_BYTES = b'{"error":{"code":"not_found_or_denied"},"v":1}'


def check(condition: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def check_live(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_port_error(code: str, fn: Callable[[], Any], label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


class NamedColumn:
    def __init__(self, name: str, type_code: int = 25) -> None:
        self.name = name
        self.type_code = type_code

    def __len__(self) -> int:
        return 7

    def __getitem__(self, index: int) -> Any:
        values = (self.name, self.type_code, 0, 0, 0, 0, 0)
        return values[index]


class FakeObserverCursor(boundary.FakeCursor):
    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        check(not self.closed, "fake observer cursor used after close")
        self.connection.execute_log.append((sql, params))
        self.connection._status = 2
        try:
            rows, _type_code = self.connection._execute_result(sql, params)
        except BaseException:
            self.connection._status = 3
            raise
        self._rows = list(rows)
        self._index = 0
        if sql == COMMAND_RECEIPT_SQL:
            self.description = [NamedColumn(name) for name in COMMAND_RECEIPT_COLUMNS]
        elif sql == CURRENT_RUN_SQL:
            self.description = [NamedColumn(name) for name in CURRENT_RUN_COLUMNS]
        else:
            self.description = [boundary.FakeColumn(25)]

    def fetchone(self) -> Any:
        if self.connection.fetch_error is not None and self.connection.execute_log[-1][0] in (
            COMMAND_RECEIPT_SQL,
            CURRENT_RUN_SQL,
        ):
            raise self.connection.fetch_error
        return super().fetchone()


def valid_observer_authority() -> tuple[Any, ...]:
    return (
        True,   # v29_cordis schema USAGE
        True,   # requests SELECT
        True,   # session_bindings SELECT
        True,   # runs SELECT
        False, False, False, False,  # requests any-column INSERT/UPDATE; table DELETE/TRUNCATE
        False, False, False, False,  # bindings any-column INSERT/UPDATE; table DELETE/TRUNCATE
        False, False, False, False,  # runs any-column INSERT/UPDATE; table DELETE/TRUNCATE
        False,  # advance EXECUTE
        False,  # loader role
        False,  # runtime role
        False,  # operator role
        "v29_cordis_executor",
        True,   # migration ledger SELECT
    )


class FakeObserverConnection(boundary.FakeConnection):
    def __init__(
        self,
        *,
        login: str = STATIC_OBSERVER_LOGIN,
        profile: str = "g2",
        receipt_rows: list[Any] | None = None,
        run_rows: list[Any] | None = None,
    ) -> None:
        super().__init__(login=login, group="v29_readonly")
        self.membership_rows = [("v29_readonly",)]
        self.authority_row = valid_observer_authority()
        self.profile = profile
        self.receipt_rows = list(receipt_rows or [])
        self.run_rows = list(run_rows or [])
        self.fetch_error: BaseException | None = None
        self.query_faults: dict[str, BaseException] = {}

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql) or self.query_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == SET_TRANSACTION_READ_ONLY_SQL:
            return [], 25
        if sql == WRITER_IDENTITY_PROBE_SQL:
            return [self.identity_row], 25
        if sql == WRITER_MEMBERSHIP_PROBE_SQL:
            return list(self.membership_rows), 25
        if sql == OBSERVER_AUTHORITY_PROBE_SQL:
            return [self.authority_row], 16
        if sql == OBSERVER_PROFILE_PROBE_SQL:
            return [tuple(row) for row in OBSERVER_PROFILE_CHAINS.get(self.profile, ())], 25
        if sql == COMMAND_RECEIPT_SQL:
            return list(self.receipt_rows), 25
        if sql == CURRENT_RUN_SQL:
            return list(self.run_rows), 25
        return [], 25

    def cursor(self) -> FakeObserverCursor:
        return FakeObserverCursor(self)


def command_request_bytes(request_key: str = "m2/query/receipt") -> bytes:
    return canonical_json_bytes({"v": 1, "kind": "command_receipt", "request_key": request_key})


def run_request_bytes(session_id: str = STATIC_SESSION_ID) -> bytes:
    return canonical_json_bytes({"v": 1, "kind": "current_run", "session_id": session_id})


def valid_receipt_row() -> tuple[Any, ...]:
    return ("command_install", STATIC_EFFECT_ID, "committed")


def valid_run_row() -> tuple[Any, ...]:
    return (STATIC_RUN_ID, 1, "running")


def make_static_port(
    *,
    profile: str = "g2",
    receipt_rows: list[Any] | None = None,
    run_rows: list[Any] | None = None,
) -> tuple[SqlQueryPort, FakeObserverConnection, boundary.FakeConnection]:
    observer = FakeObserverConnection(
        profile=profile,
        receipt_rows=receipt_rows if receipt_rows is not None else [valid_receipt_row()],
        run_rows=run_rows if run_rows is not None else [valid_run_row()],
    )
    subject = boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN, group="v29_loader_admin")
    port = SqlQueryPort(observer, subject)
    observer.execute_log.clear()
    observer.commit_count = 0
    observer.rollback_count = 0
    subject.execute_log.clear()
    subject.commit_count = 0
    subject.rollback_count = 0
    return port, observer, subject


def assert_invalid_before_sql(request: bytes, label: str) -> None:
    port, observer, _subject = make_static_port()
    expect_port_error("invalid_request", lambda: port.query(request), label)
    check(observer.execute_log == [], f"{label}: rejected before any observer SQL")
    check(observer.commit_count == 0 and observer.rollback_count == 0,
          f"{label}: local rejection opens no observer transaction")


def check_static_sql_shape() -> None:
    signature = inspect.signature(SqlQueryPort)
    check(list(signature.parameters) == ["observer_connection", "subject_connection"],
          "constructor has no username/subject_login injection parameter")
    port, _observer, _subject = make_static_port()
    for forbidden in ("execute", "execute_sql", "sql", "write", "mutate", "send"):
        check(not hasattr(port, forbidden), f"query port exposes no generic/write entrypoint {forbidden}")

    for label, sql, required in (
        (
            "command receipt SQL",
            COMMAND_RECEIPT_SQL,
            (
                "SELECT VERB AS KIND, EFFECT_ID::TEXT AS EFFECT_ID, REQUEST_STATE",
                "FROM V29_CORDIS.REQUESTS",
                "WHERE PRINCIPAL=%S AND REQUEST_KEY=%S",
                "VERB IN ('COMMAND_INSTALL','COMMAND_RECONCILE','COMMAND_DISPOSE')",
            ),
        ),
        (
            "current run SQL",
            CURRENT_RUN_SQL,
            (
                "SELECT R.RUN_ID::TEXT AS RUN_ID, B.BINDING_GENERATION, R.STATUS",
                "FROM V29_CORDIS.SESSION_BINDINGS B",
                "JOIN V29_CORDIS.RUNS R ON R.RUN_ID=B.CURRENT_RUN_ID",
                "WHERE B.PRINCIPAL=%S AND B.SESSION_ID=%S::UUID",
            ),
        ),
    ):
        normalized = " ".join(sql.split()).upper()
        check(normalized.count("SELECT") == 1, f"{label}: exactly one SELECT keyword")
        for fragment in required:
            check(fragment in normalized, f"{label}: missing fixed fragment {fragment}")
        check("SELECT *" not in normalized, f"{label}: no SELECT star")
        check("FOR UPDATE" not in normalized, f"{label}: no row-locking read")
        check("%S" in normalized, f"{label}: dynamic values are parameterized")
        check("RUN_ID=%S" not in normalized, f"{label}: no arbitrary run-id selector")

    probe = " ".join(OBSERVER_AUTHORITY_PROBE_SQL.split()).upper()
    for table in ("REQUESTS", "SESSION_BINDINGS", "RUNS"):
        for privilege in ("INSERT", "UPDATE"):
            check(
                f"HAS_ANY_COLUMN_PRIVILEGE(SESSION_USER,'V29_CORDIS.{table}','{privilege}')" in probe,
                f"observer probe detects column-level {privilege} on {table}",
            )
            check(
                f"HAS_TABLE_PRIVILEGE(SESSION_USER,'V29_CORDIS.{table}','{privilege}')" not in probe,
                f"observer probe does not use table-only {privilege} check on {table}",
            )


def check_static_request_closure() -> None:
    valid_command = parse_query_request(command_request_bytes("unicode ☃ slash \\ key"))
    check(valid_command["kind"] == "command_receipt", "unicode/backslash command receipt selector parses")
    valid_run = parse_query_request(run_request_bytes())
    check(valid_run["kind"] == "current_run", "current run selector parses")

    base = {"v": 1, "kind": "command_receipt", "request_key": "m2/query/receipt"}
    mutations: list[tuple[str, Any]] = [
        ("extra top-level key", dict(base, session_id=STATIC_SESSION_ID)),
        ("missing request key", {"v": 1, "kind": "command_receipt"}),
        ("bool version", dict(base, v=True)),
        ("wrong version", dict(base, v=2)),
        ("unknown kind", dict(base, kind="run_history")),
        ("whitespace request key", dict(base, request_key=" \t ")),
        ("empty request key", dict(base, request_key="")),
        ("long request key", dict(base, request_key="x" * 513)),
        ("request key wrong type", dict(base, request_key=7)),
        ("caller subject injection", dict(base, subject_login="attacker")),
        ("principal injection", dict(base, principal="attacker")),
    ]
    for label, value in mutations:
        assert_invalid_before_sql(canonical_json_bytes(value), label)

    run_base = {"v": 1, "kind": "current_run", "session_id": STATIC_SESSION_ID}
    for label, value in (
        ("current run extra key", dict(run_base, request_key="x")),
        ("current run uppercase uuid", dict(run_base, session_id=STATIC_SESSION_ID.upper())),
        ("current run noncanonical uuid", dict(run_base, session_id="0" * 32)),
        ("current run uuid wrong type", dict(run_base, session_id=None)),
    ):
        assert_invalid_before_sql(canonical_json_bytes(value), label)

    assert_invalid_before_sql(b'{"v":1,"v":1,"kind":"command_receipt","request_key":"x"}', "duplicate wire key")
    assert_invalid_before_sql(b'{"v":1, "kind":"command_receipt","request_key":"x"}', "noncanonical whitespace")
    assert_invalid_before_sql(b'{"v":1,"kind":"command_receipt","request_key":"x"} trailing', "trailing bytes")
    assert_invalid_before_sql(b'{"v":1,"kind":"command_receipt","request_key":1.0}', "numeric selector")
    assert_invalid_before_sql(bytearray(command_request_bytes()), "bytearray is not public bytes")
    for char in ("\x00", "\b", "\t", "\n", "\f", "\r"):
        assert_invalid_before_sql(command_request_bytes("bad" + char), f"control character {ord(char):02x}")


def check_static_success_and_readonly_transactions() -> None:
    port, observer, _subject = make_static_port()
    key = "m2/query/receipt-success"
    raw = port.query(command_request_bytes(key))
    expected = canonical_json_bytes({
        "v": 1,
        "kind": "command_receipt",
        "result": {"kind": "command_install", "effect_id": STATIC_EFFECT_ID, "request_state": "committed"},
    })
    check(raw == expected, "command receipt success bytes are canonical and exact")
    principal = str(principal_id_for_login(STATIC_SUBJECT_LOGIN))
    check(observer.execute_log == [
        (SET_TRANSACTION_READ_ONLY_SQL, None),
        (COMMAND_RECEIPT_SQL, (principal, key)),
    ], "receipt query is SET READ ONLY plus exactly one fixed parameterized SELECT")
    check(observer.rollback_count == 1 and observer.commit_count == 0,
          "successful read transaction ends by rollback, never commit")
    check(observer.get_transaction_status() == 0, "successful receipt query exits IDLE")

    port, observer, _subject = make_static_port()
    raw = port.query(run_request_bytes())
    expected_run = canonical_json_bytes({
        "v": 1,
        "kind": "current_run",
        "result": {"run_id": STATIC_RUN_ID, "binding_generation": 1, "status": "running"},
    })
    check(raw == expected_run, "current run success bytes are canonical and exact")
    check(observer.execute_log == [
        (SET_TRANSACTION_READ_ONLY_SQL, None),
        (CURRENT_RUN_SQL, (STATIC_SUBJECT_LOGIN, STATIC_SESSION_ID)),
    ], "current run uses plaintext trusted session subject and fixed join SELECT")
    check(observer.rollback_count == 1 and observer.commit_count == 0,
          "current-run read transaction ends by rollback")

    port, observer, _subject = make_static_port(receipt_rows=[])
    check(EXPECTED_NOT_FOUND_BYTES == canonical_json_bytes({"v": 1, "error": {"code": "not_found_or_denied"}}),
          "independent expected not-found bytes equal canonical spec envelope")
    missing = port.query(command_request_bytes("missing"))
    check(missing == EXPECTED_NOT_FOUND_BYTES, "missing receipt returns the fixed not-found bytes")
    denied = port.query(command_request_bytes("other-principal-key"))
    check(denied == missing, "missing and not-visible receipt responses are byte-identical")
    check([sql for sql, _ in observer.execute_log].count(COMMAND_RECEIPT_SQL) == 2,
          "same query shape is used for missing and not-visible receipts")
    check(observer.commit_count == 0 and observer.rollback_count == 2,
          "each not-found read independently rolls back")

    port, observer, _subject = make_static_port(
        receipt_rows=[("command_reconcile", None, "pending")],
    )
    pending = parse_canonical_json(port.query(command_request_bytes("pending-key")))
    check(pending["result"] == {"kind": "command_reconcile", "effect_id": None, "request_state": "pending"},
          "pending receipt with SQL NULL effect uses exact minimal projection")


def check_static_subject_and_observer_binding() -> None:
    observer = FakeObserverConnection()
    expect_port_error("authority_unavailable", lambda: SqlQueryPort(observer, observer),
                      "observer connection cannot also supply the subject")
    observer = FakeObserverConnection()
    expect_port_error("authority_unavailable", lambda: SqlQueryPort(observer, None),
                      "unbound subject is refused")
    observer = FakeObserverConnection()
    expect_port_error("authority_unavailable", lambda: SqlQueryPort(observer, "attacker"),
                      "caller-injected username is not a trusted subject connection")
    observer = FakeObserverConnection()
    subject = boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)
    try:
        SqlQueryPort(observer, subject, subject_login="attacker")  # type: ignore[call-arg]
    except TypeError:
        check(True, "constructor rejects a subject_login keyword at the Python boundary")
    else:
        check(False, "constructor unexpectedly accepts subject_login")

    readonly_subject = boundary.FakeConnection(login="v29c_readonlysubject00", group="v29_readonly")
    readonly_subject.authority_row = (True, False, False, False, True, "v29_cordis_executor")
    expect_port_error("authority_unavailable", lambda: SqlQueryPort(FakeObserverConnection(), readonly_subject),
                      "observer/readonly login cannot pose as trusted writer subject")

    busy_subject = boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)
    busy_subject._status = 2
    expect_port_error("connection_not_idle", lambda: SqlQueryPort(FakeObserverConnection(), busy_subject),
                      "busy trusted-subject transaction is refused without touching it")
    check(busy_subject.execute_log == [] and busy_subject.rollback_count == 0,
          "busy subject refusal issues no SQL or rollback")

    def observer_error(mutate: Callable[[FakeObserverConnection], None], label: str) -> None:
        candidate = FakeObserverConnection()
        mutate(candidate)
        expect_port_error("authority_unavailable", lambda: SqlQueryPort(candidate, boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)), label)

    observer_error(lambda c: c.membership_rows.__setitem__(0, ("v29_runtime",)), "observer must be readonly group")
    observer_error(lambda c: c.membership_rows.extend([("v29_runtime",)]), "observer multiple membership rejected")
    observer_error(lambda c: setattr(c, "authority_row", valid_observer_authority()[:16] + (True,) + valid_observer_authority()[17:]),
                   "observer with advance EXECUTE rejected")
    observer_error(lambda c: setattr(c, "authority_row", valid_observer_authority()[:17] + (True,) + valid_observer_authority()[18:]),
                   "observer with loader role rejected")
    observer_error(lambda c: setattr(c, "authority_row", valid_observer_authority()[:4] + (True,) + valid_observer_authority()[5:]),
                   "observer with requests INSERT privilege rejected")
    observer_error(lambda c: setattr(c, "authority_row", valid_observer_authority()[:1] + (False,) + valid_observer_authority()[2:]),
                   "observer without requests SELECT privilege rejected")
    observer_error(lambda c: setattr(c, "profile", "g3"), "unsupported migration profile rejected")

    wrong_encoding = FakeObserverConnection()
    row = list(wrong_encoding.identity_row)
    row[2] = "SQL_ASCII"
    wrong_encoding.identity_row = tuple(row)
    expect_port_error("authority_unavailable", lambda: SqlQueryPort(wrong_encoding, boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)),
                      "non-UTF8 database rejected")

    busy_observer = FakeObserverConnection()
    busy_observer._status = 2
    subject = boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)
    expect_port_error("connection_not_idle", lambda: SqlQueryPort(busy_observer, subject),
                      "busy observer transaction refused at construction")
    check(busy_observer.execute_log == [] and busy_observer.rollback_count == 0,
          "busy observer constructor does not rollback caller transaction")

    port, observer, _subject = make_static_port(profile="g4")
    check(port.profile == "g4" and port.subject_login == STATIC_SUBJECT_LOGIN,
          "g4 profile and verified subject bind at construction")
    check(port.observer_login == STATIC_OBSERVER_LOGIN and port.subject_login != port.observer_login,
          "observer login is independent from the subject login")


def check_static_projection_faults() -> None:
    fault_rows = [
        ("multiple receipt rows", [valid_receipt_row(), valid_receipt_row()]),
        ("receipt row wrong arity", [("command_install", STATIC_EFFECT_ID)]),
        ("receipt NULL kind", [(None, STATIC_EFFECT_ID, "committed")]),
        ("receipt wrong kind", [("settlement_not_sent", STATIC_EFFECT_ID, "committed")]),
        ("receipt NULL state", [("command_install", STATIC_EFFECT_ID, None)]),
        ("receipt wrong state", [("command_install", STATIC_EFFECT_ID, "settled")]),
        ("receipt NULL effect wrong type", [("command_install", 0, "committed")]),
        ("receipt uppercase effect", [("command_install", STATIC_EFFECT_ID.upper(), "committed")]),
    ]
    for label, rows in fault_rows:
        port, observer, _subject = make_static_port(receipt_rows=rows)
        expect_port_error("invalid_reply", lambda port=port: port.query(command_request_bytes()), label)
        check(observer.rollback_count == 1 and observer.commit_count == 0,
              f"{label}: invalid projection rolls back before publication")
        check(observer.get_transaction_status() == 0, f"{label}: fault leaves observer IDLE")

    run_faults = [
        ("multiple run rows", [valid_run_row(), valid_run_row()]),
        ("run row wrong arity", [(STATIC_RUN_ID, 1)]),
        ("run NULL run_id", [(None, 1, "running")]),
        ("run uppercase run_id", [(STATIC_RUN_ID.upper(), 1, "running")]),
        ("run bool generation", [(STATIC_RUN_ID, True, "running")]),
        ("run zero generation", [(STATIC_RUN_ID, 0, "running")]),
        ("run negative generation", [(STATIC_RUN_ID, -1, "running")]),
        ("run wrong status", [(STATIC_RUN_ID, 1, "settled")]),
        ("run NULL status", [(STATIC_RUN_ID, 1, None)]),
    ]
    for label, rows in run_faults:
        port, observer, _subject = make_static_port(run_rows=rows)
        expect_port_error("invalid_reply", lambda port=port: port.query(run_request_bytes()), label)
        check(observer.rollback_count == 1 and observer.commit_count == 0,
              f"{label}: invalid run projection rolls back")
        check(observer.get_transaction_status() == 0, f"{label}: run fault leaves observer IDLE")

    for pgcode, expected in (("42501", "authority_unavailable"), ("57014", "db_failure"), ("0A000", "unsupported")):
        port, observer, _subject = make_static_port()
        observer.query_faults[COMMAND_RECEIPT_SQL] = boundary.FakeDbError(pgcode=pgcode)
        expect_port_error(expected, lambda port=port: port.query(command_request_bytes()), f"execute SQLSTATE {pgcode}")
        check(observer.rollback_count == 1 and observer.commit_count == 0,
              f"{pgcode}: execution failure rolls back the read transaction")
        check(observer.get_transaction_status() == 0, f"{pgcode}: rollback leaves observer IDLE")

    port, observer, _subject = make_static_port()
    observer.fetch_error = boundary.FakeDbError(pgcode="XX000")
    expect_port_error("db_failure", lambda: port.query(command_request_bytes()), "fetch failure")
    check(observer.rollback_count == 1 and observer.commit_count == 0, "fetch failure rolls back")

    port, observer, _subject = make_static_port()
    observer._status = 2
    expect_port_error("connection_not_idle", lambda: port.query(command_request_bytes()), "busy caller transaction at query entry")
    check(observer.execute_log == [] and observer.rollback_count == 0 and observer.commit_count == 0,
          "busy query entry does not execute or touch the caller transaction")

    port, observer, _subject = make_static_port()
    observer.query_faults[COMMAND_RECEIPT_SQL] = boundary.FakeDbError(pgcode="XX000")
    observer.rollback_error = boundary.FakeDbError("rollback failed")
    error = expect_port_error("db_failure", lambda: port.query(command_request_bytes()), "rollback failure is terminal")
    check(error.connection_usable is False and error.terminal is True, "rollback failure exposes irreversible state")
    check(port._runner.discarded, "rollback failure discards the query runner")
    expect_port_error("authority_unavailable", lambda: port.query(command_request_bytes()), "discarded observer cannot be reused")

    port, observer, _subject = make_static_port()
    observer.after_rollback_status = 2
    error = expect_port_error("db_failure", lambda: port.query(command_request_bytes()), "non-IDLE after read rollback")
    check(error.terminal is True and port._runner.discarded, "unverifiable post-rollback state discards observer")


def check_static_constructor_probe_shape() -> None:
    observer = FakeObserverConnection(profile="g2")
    subject = boundary.FakeConnection(login=STATIC_SUBJECT_LOGIN)
    SqlQueryPort(observer, subject)
    observer_statements = [sql for sql, _params in observer.execute_log]
    check(observer_statements == [
        SET_TRANSACTION_READ_ONLY_SQL,
        WRITER_IDENTITY_PROBE_SQL,
        WRITER_MEMBERSHIP_PROBE_SQL,
        OBSERVER_AUTHORITY_PROBE_SQL,
        OBSERVER_PROFILE_PROBE_SQL,
    ], "observer constructor probe is fixed READ ONLY SQL in exact order")
    check(observer.rollback_count == 1 and observer.commit_count == 0,
          "observer constructor probe ends by rollback")
    subject_statements = [sql for sql, _params in subject.execute_log]
    check(subject_statements == [
        WRITER_IDENTITY_PROBE_SQL,
        WRITER_MEMBERSHIP_PROBE_SQL,
        COMMAND_AUTHORITY_PROBE_SQL,
    ], "trusted subject is verified through the writer probe, not wire input")


def check_static() -> None:
    check_static_sql_shape()
    check_static_request_closure()
    check_static_success_and_readonly_transactions()
    check_static_subject_and_observer_binding()
    check_static_projection_faults()
    check_static_constructor_probe_shape()


# ----------------------------- live helpers -----------------------------


def live_query(port: SqlQueryPort, request: bytes, label: str) -> dict[str, Any]:
    before = port._runner._connection.get_transaction_status()
    check_live(before == 0, f"{label}: observer entry is IDLE")
    raw = port.query(request)
    check_live(port._runner._connection.get_transaction_status() == 0, f"{label}: observer exit is IDLE")
    return parse_canonical_json(raw)


def live_counts(observer: Any) -> dict[str, int]:
    rows = fx._read_dicts(
        observer,
        "SELECT (SELECT count(*) FROM v29_cordis.requests) AS requests,"
        " (SELECT count(*) FROM v29_cordis.effects) AS effects,"
        " (SELECT count(*) FROM v29_cordis.events) AS events,"
        " (SELECT count(*) FROM v29_cordis.runs) AS runs,"
        " (SELECT count(*) FROM v29_cordis.session_bindings) AS session_bindings",
    )
    return {name: int(rows[0][name]) for name in ("requests", "effects", "events", "runs", "session_bindings")}


def live_state_snapshot(observer: Any) -> dict[str, list[tuple[Any, ...]]]:
    """Owner-observed full relevant row state (not just cardinalities)."""
    queries = {
        "requests": (
            "SELECT principal, request_key, verb, encode(request_canonical_bytes, 'hex'),"
            " request_digest, effect_id::text, response_envelope::text, request_state,"
            " reconcile_attempts, last_reconcile_at, resolved_at"
            " FROM v29_cordis.requests ORDER BY principal, request_key"
        ),
        "events": (
            "SELECT event_id::text, global_seq, effect_id::text, entity_type, entity_id::text,"
            " entity_seq, event_kind, payload::text, payload_digest"
            " FROM v29_cordis.events ORDER BY global_seq"
        ),
        "effects": (
            "SELECT effect_id::text, kind, status, attempt, fence, outcome::text, settled_at"
            " FROM v29_cordis.effects ORDER BY effect_id"
        ),
        "session_bindings": (
            "SELECT session_id::text, principal, client_session_key, current_run_id::text,"
            " current_run_request_key, binding_generation, updated_at, closed_at"
            " FROM v29_cordis.session_bindings ORDER BY session_id"
        ),
        "runs": (
            "SELECT run_id::text, status, driving_generation, state::text, remaining_steps,"
            " terminal_digest, result::text, cancel_intent::text, ended_at"
            " FROM v29_cordis.runs ORDER BY run_id"
        ),
    }
    snapshot: dict[str, list[tuple[Any, ...]]] = {}
    for table, sql in queries.items():
        rows = fx._read_dicts(observer, sql)
        snapshot[table] = [tuple(row.values()) for row in rows]
    return snapshot


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def unique_owned_payload(owner: fx.OwnerRef, identity: str) -> dict[str, Any]:
    return {
        "install_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "scope": {"mode": "existing", "id": owner.scope_id},
        "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
        "identity": identity,
        "version": "1",
        "manifest": {"requires": [], "provides": [], "priority": 0, "check": {}},
        "artifact_digest": "a" * 64,
        "artifact_kind": "process_invoke",
        "contracts": {},
        "policy_ref": None,
        "overlay": {},
    }


def execute_command(port: SqlCommandPort, payload: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    outer = {"v": 1, "kind": "command_install", "request_key": key, "payload": payload}
    response = parse_canonical_json(port.execute(canonical_json_bytes(outer)))
    check_live(response.get("disposition") == "committed", f"{label}: command install commits: {response}")
    return response


def acl_shape(observer: Any, login: str) -> tuple[Any, ...]:
    rows = fx._read_dicts(
        observer,
        "SELECT has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE') AS advance_execute,"
        " has_table_privilege(%s,'v29_cordis.requests','INSERT') AS requests_insert,"
        " has_table_privilege(%s,'v29_cordis.requests','UPDATE') AS requests_update,"
        " has_table_privilege(%s,'v29_cordis.session_bindings','INSERT') AS bindings_insert,"
        " has_table_privilege(%s,'v29_cordis.runs','UPDATE') AS runs_update",
        (login, login, login, login, login),
    )
    row = rows[0]
    return (
        row["advance_execute"], row["requests_insert"], row["requests_update"],
        row["bindings_insert"], row["runs_update"],
    )


def permission_probe(observer_connection: Any, login: str, authority_observer: Any) -> None:
    before = acl_shape(authority_observer, login)
    check_live(before == (False, False, False, False, False),
               f"{login}: readonly ACL baseline has no writer function or table-write privilege")
    for label, sql, params in (
        (
            "writer advance function",
            "SELECT v29_cordis.advance(%s::uuid, %s::bytea)",
            (str(uuid.uuid4()), b"{}"),
        ),
        (
            "authority table write",
            "UPDATE v29_cordis.requests SET request_state=request_state WHERE false",
            (),
        ),
    ):
        check_live(observer_connection.get_transaction_status() == 0, f"{label}: probe entry IDLE")
        try:
            with observer_connection.cursor() as cursor:
                cursor.execute(sql, params)
        except Exception as exc:
            sqlstate = getattr(exc, "pgcode", getattr(exc, "sqlstate", None))
            check_live(sqlstate == "42501", f"{label}: insufficient_privilege SQLSTATE, got {sqlstate}")
        else:
            check_live(False, f"{label}: readonly observer unexpectedly executed writer/write SQL")
        observer_connection.rollback()
        check_live(observer_connection.get_transaction_status() == 0, f"{label}: permission probe rollback leaves IDLE")
    after = acl_shape(authority_observer, login)
    check_live(after == before, f"{login}: permission probes do not alter grants")


def run_g2_live() -> tuple[str, tuple[int, ...], bool]:
    import v29.migrations as migrations

    cases_start = LIVE_CASES
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "m2-query-g2")
    connections: list[Any] = []
    cleanup_ok = False
    outcome: tuple[str, tuple[int, ...]] | None = None
    try:
        bootstrap = cluster.connect()
        connections.append(bootstrap)
        registry = migrations._load_step_registry(profile="g2")
        applied = tuple(migrations._apply_registered_steps(bootstrap, registry))
        check_live(applied == migrations.G2_REQUIRED_VERSIONS, f"g2 live applies exact chain {applied}")

        loader_a = fx.open_login(cluster, "v29_loader_admin")
        loader_b = fx.open_login(cluster, "v29_loader_admin")
        readonly_a = fx.open_login(cluster, "v29_readonly")
        readonly_b = fx.open_login(cluster, "v29_readonly")
        handles = (loader_a, loader_b, readonly_a, readonly_b)
        connections.extend(handle.connection for handle in handles)

        command_a = SqlCommandPort(loader_a.connection)
        command_b = SqlCommandPort(loader_b.connection)
        query_a = SqlQueryPort(readonly_a.connection, loader_a.connection)
        query_b = SqlQueryPort(readonly_b.connection, loader_b.connection)
        check_live(query_a.profile == "g2" and query_b.profile == "g2", "g2 query adapters validate the migration profile")
        check_live(query_a.subject_login == loader_a.login and query_b.subject_login == loader_b.login,
                   "query subjects bind verified writer logins")
        check_live(query_a.observer_login != query_a.subject_login and query_b.observer_login != query_b.subject_login,
                   "query observers are independent readonly logins")

        shared_key = "m2/query/shared/" + uuid.uuid4().hex
        payload_a = unique_root_payload("m2 query g2 subject A")
        response_a = execute_command(command_a, payload_a, shared_key, "subject A shared-key install")
        owner_a = fx.activate(
            loader_a.connection,
            bootstrap,
            payload_a["fiber_id"],
            max_steps=64,
            label="m2 query g2 root activation",
        ).owner
        payload_b = unique_owned_payload(owner_a, "m2 query g2 subject B")
        response_b = execute_command(command_b, payload_b, shared_key, "subject B shared-key install")

        state_before_own_reads = live_state_snapshot(bootstrap)
        own_a = live_query(query_a, command_request_bytes(shared_key), "subject A shared-key query")
        own_b = live_query(query_b, command_request_bytes(shared_key), "subject B shared-key query")
        check_live(own_a["result"]["effect_id"] == response_a["effect_id"]
                   and own_a["result"]["kind"] == "command_install"
                   and own_a["result"]["request_state"] == "committed",
                   f"subject A receives only its own shared-key receipt: {own_a}")
        check_live(own_b["result"]["effect_id"] == response_b["effect_id"]
                   and own_b["result"]["effect_id"] != own_a["result"]["effect_id"],
                   f"subject B receives its distinct own shared-key receipt: {own_b}")
        check_live(live_state_snapshot(bootstrap) == state_before_own_reads,
                   "g2 successful receipt queries leave requests/events/effects/runs/bindings state unchanged")

        b_only_key = "m2/query/b-only/" + uuid.uuid4().hex
        b_only_payload = unique_owned_payload(owner_a, "m2 query g2 B-only")
        response_b_only = execute_command(command_b, b_only_payload, b_only_key, "subject B-only install")
        state_before_denied_missing = live_state_snapshot(bootstrap)
        cross_raw = query_a.query(command_request_bytes(b_only_key))
        missing_raw = query_a.query(command_request_bytes("m2/query/missing/" + uuid.uuid4().hex))
        check_live(cross_raw == EXPECTED_NOT_FOUND_BYTES, "existing but cross-subject receipt returns fixed not-found bytes")
        check_live(missing_raw == cross_raw, "cross-subject and truly missing receipt bytes are identical")
        visible_b = live_query(query_b, command_request_bytes(b_only_key), "subject B-only receipt query")
        check_live(visible_b["result"]["effect_id"] == response_b_only["effect_id"],
                   "same cross-subject key remains visible to its owning subject")
        check_live(live_state_snapshot(bootstrap) == state_before_denied_missing,
                   "g2 denied/missing and owner receipt queries leave DB state unchanged")

        pending_key = "m2/query/pending/" + uuid.uuid4().hex
        pending_bytes = canonical_json_bytes({"fixture": "pending"})
        with bootstrap.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_cordis.requests("
                "principal,request_key,verb,request_canonical_bytes,request_digest,"
                "effect_id,response_envelope,request_state) "
                "VALUES (%s,%s,'command_install',%s,%s,NULL,NULL,'pending')",
                (
                    str(query_a.subject_principal_id),
                    pending_key,
                    pending_bytes,
                    hashlib.sha256(pending_bytes).hexdigest(),
                ),
            )
        bootstrap.commit()
        state_before_pending_read = live_state_snapshot(bootstrap)
        pending = live_query(query_a, command_request_bytes(pending_key), "pending fixture receipt query")
        check_live(pending["result"] == {"kind": "command_install", "effect_id": None, "request_state": "pending"},
                   f"pending receipt projects SQL NULL effect and exact state: {pending}")
        check_live(live_state_snapshot(bootstrap) == state_before_pending_read,
                   "g2 pending receipt read leaves DB state unchanged")

        print(
            "[evidence] m2-query-live profile=g2 applied="
            + ",".join(str(version) for version in applied)
            + " shared_key_isolation=true cross_missing_byte_identical=true pending=true committed=true"
            + f" zero_mutation_state_snapshot=true live_cases={LIVE_CASES - cases_start}"
        )
        outcome = ("g2", applied)
    finally:
        for connection in connections:
            try:
                connection.close()
            except Exception:
                pass
        cluster.destroy()
        cleanup_ok = migrations._cleanup_proof_ok(cluster.cleanup_proof)
        check_live(cleanup_ok, "g2 scratch cleanup proof is complete")
    if outcome is None:
        raise AssertionError("g2 live finished without an outcome")
    return outcome[0], outcome[1], cleanup_ok


def run_g4_live() -> tuple[str, tuple[int, ...], bool]:
    import v29.migrations as migrations
    import test_agent_loop as ag
    import test_terminal_barrier as barrier_gate

    cases_start = LIVE_CASES
    world = ag._open_world()
    extra_connections: list[Any] = []
    cleanup_ok = False
    outcome: tuple[str, tuple[int, ...]] | None = None
    applied: tuple[int, ...] = migrations.G4_REQUIRED_VERSIONS
    try:
        runtime_b_handle = fx.open_login(world.cluster, "v29_runtime")
        readonly_a_handle = fx.open_login(world.cluster, "v29_readonly")
        readonly_b_handle = fx.open_login(world.cluster, "v29_readonly")
        extra_connections.extend([
            runtime_b_handle.connection,
            readonly_a_handle.connection,
            readonly_b_handle.connection,
        ])

        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT version FROM v29_migrations.schema_migrations ORDER BY version")
            versions = tuple(int(row[0]) for row in cursor.fetchall())
        world.bootstrap.rollback()
        check_live(versions == migrations.G4_REQUIRED_VERSIONS, f"g4 live migration chain exact: {versions}")
        applied = versions

        query_a = SqlQueryPort(readonly_a_handle.connection, world.runtime)
        query_b = SqlQueryPort(readonly_b_handle.connection, runtime_b_handle.connection)
        check_live(query_a.profile == "g4" and query_b.profile == "g4", "g4 query adapters validate the migration profile")
        check_live(query_a.subject_login == world.runtime_login and query_b.subject_login == runtime_b_handle.login,
                   "g4 subjects bind their distinct runtime logins")

        api_a = ag.SessionAPI(ag.SqlSessionPort(world.runtime), incarnation_id="m2-query-a")
        api_b = ag.SessionAPI(ag.SqlSessionPort(runtime_b_handle.connection), incarnation_id="m2-query-b")
        start_b = ag._start(api_b, runtime_b_handle.login, world.runner_fiber, steps=1)
        check_live(start_b["ok"] and start_b["disposition"] == "committed", "second runtime session start commits")

        driver = ag.SqlDriver(world.runtime, world.bootstrap)
        barrier = barrier_gate.TerminalCommitBarrier()
        start_a, result_a, _gateway = barrier_gate._drive_terminal(world, api_a, driver, barrier=barrier)
        check_live(result_a["terminal"] and result_a["barrier"].successor_allowed,
                   "first runtime session reaches terminal barrier readiness")
        old_run = str(start_a["run_id"])
        session_a = str(start_a["session_id"])

        state_before_pre_successor_read = live_state_snapshot(world.bootstrap)
        before_successor = live_query(query_a, run_request_bytes(session_a), "pre-successor current run query")
        check_live(before_successor["result"]["run_id"] == old_run
                   and before_successor["result"]["binding_generation"] == 1
                   and before_successor["result"]["status"].startswith("terminal_"),
                   f"pre-successor query returns only the terminal current run: {before_successor}")
        check_live(live_state_snapshot(world.bootstrap) == state_before_pre_successor_read,
                   "g4 pre-successor current-run read leaves DB state unchanged")

        run_row = barrier_gate._run_row(world.bootstrap, old_run)
        expected_generation = int(run_row[1])
        accepted = api_a.steer(
            session_id=session_a,
            instruction="continue",
            expected_run_id=old_run,
            expected_generation=expected_generation,
            successor_input={"text": "m2 query successor"},
            successor_budget={"steps": 2},
            request_key="m2-query-steer-" + uuid.uuid4().hex,
        )
        check_live(accepted["ok"] and accepted["disposition"] == "committed",
                   f"terminal steer creates successor: {accepted}")
        successor_run = str(accepted["run_id"])
        check_live(successor_run != old_run, "steer successor is a new run")

        after_scenario_state = live_state_snapshot(world.bootstrap)
        after_successor_raw = query_a.query(run_request_bytes(session_a))
        after_successor = parse_canonical_json(after_successor_raw)
        check_live(after_successor["result"]["run_id"] == successor_run
                   and after_successor["result"]["run_id"] != old_run
                   and after_successor["result"]["binding_generation"] == int(accepted["binding_generation"])
                   and after_successor["result"]["binding_generation"] > 1
                   and after_successor["result"]["status"] == "running",
                   f"post-successor query returns only the new current run: {after_successor}")

        own_b = live_query(query_b, run_request_bytes(str(start_b["session_id"])), "second runtime current run query")
        check_live(own_b["result"]["run_id"] == str(start_b["run_id"])
                   and own_b["result"]["binding_generation"] == 1,
                   f"second runtime sees its own current binding: {own_b}")
        unauthorized_raw = query_a.query(run_request_bytes(str(start_b["session_id"])))
        missing_raw = query_a.query(run_request_bytes(str(uuid.uuid4())))
        check_live(unauthorized_raw == EXPECTED_NOT_FOUND_BYTES, "existing foreign-runtime binding returns fixed not-found bytes")
        check_live(missing_raw == unauthorized_raw, "foreign-runtime and missing current-run bytes are identical")
        check_live(live_state_snapshot(world.bootstrap) == after_scenario_state,
                   "g4 successful/foreign/missing current-run reads leave receipt/event/effect/run/binding state unchanged")

        permission_probe(readonly_a_handle.connection, readonly_a_handle.login, world.bootstrap)
        permission_probe(readonly_b_handle.connection, readonly_b_handle.login, world.bootstrap)
        check_live(live_state_snapshot(world.bootstrap) == after_scenario_state,
                   "permission probes leave full DB state unchanged after rollback")

        print(
            "[evidence] m2-query-live profile=g4 applied="
            + ",".join(str(version) for version in applied)
            + " cross_missing_byte_identical=true steer_successor_current_only=true"
            + f" zero_mutation_state_snapshot=true acl_probe=insufficient_privilege live_cases={LIVE_CASES - cases_start}"
        )
        outcome = ("g4", applied)
    finally:
        for connection in extra_connections:
            try:
                connection.close()
            except Exception:
                pass
        world.close()
        cleanup_ok = migrations._cleanup_proof_ok(world.cluster.cleanup_proof)
        check_live(cleanup_ok, "g4 scratch cleanup proof is complete")
    if outcome is None:
        raise AssertionError("g4 live finished without an outcome")
    return outcome[0], outcome[1], cleanup_ok


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: uv run --frozen python v29/tests/test_m2_query_port.py [--live]", file=sys.stderr)
        return 2
    check_static()
    cleanup_proofs: list[bool] = []
    if live:
        try:
            _profile_g2, _applied_g2, cleanup_g2 = run_g2_live()
            cleanup_proofs.append(cleanup_g2)
            _profile_g4, _applied_g4, cleanup_g4 = run_g4_live()
            cleanup_proofs.append(cleanup_g4)
        except BaseException:
            print(
                f"[failed] v29 m2 query port checks; static_cases={STATIC_CASES}; "
                f"live_cases={LIVE_CASES}; live=yes",
                file=sys.stderr,
            )
            raise
    cleanup_text = "not_applicable" if not live else ",".join(str(item).lower() for item in cleanup_proofs)
    print(
        f"[passed] v29 m2 query port checks; static_cases={STATIC_CASES}; "
        f"live_cases={LIVE_CASES}; live={'yes' if live else 'no'}; "
        f"cleanup_proof={cleanup_text}; exit_code=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
