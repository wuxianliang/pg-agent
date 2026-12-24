#!/usr/bin/env python3
"""V29 M2-C static/live gate for the production six-verb Session port.

Static mode is socket-free fault injection.  Live mode reuses the frozen G4
fixture setup but issues every Session behavior through SessionAPI backed by
production SqlSessionPort.  ScratchCluster and ordinary test LOGINs only; no
provider/network, DDL, GRANT or RLS changes are added by this gate.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_agent_loop as ag  # noqa: E402
import test_m2_port_boundary as boundary  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.sql_port_boundary import PortError  # noqa: E402
from v29.runtime.session import Cursor, SessionAPI, derive_session_id, validate_response_envelope  # noqa: E402
from v29.runtime.sql_session_port import (  # noqa: E402
    SESSION_AUTHORITY_PROBE_SQL,
    SESSION_METHODS,
    SESSION_SQL,
    SESSION_STATEMENTS,
    SqlSessionPort,
    parse_session_request,
)

STATIC_CASES = 0
LIVE_CASES = 0
LOGIN = "v29c_0123456789abcdef0123"
SESSION = "00000000-0000-4000-8000-0000000000c1"
RUN = "00000000-0000-4000-8000-0000000000c2"
INTERACTION = "00000000-0000-4000-8000-0000000000c3"
FIBER = "00000000-0000-4000-8000-0000000000c4"
INCARNATION = "m2-session-incarnation"


def check(condition: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def check_live(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    check(condition, label)


def expect_error(code: str, fn: Any, label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


def authority_rows() -> list[tuple[Any, ...]]:
    return [(method, True, True, "v29_cordis_executor", True) for method in sorted(SESSION_METHODS)]


class FakeSessionConnection(boundary.FakeConnection):
    def __init__(self, reply: bytes | None = None) -> None:
        super().__init__(login=LOGIN, group="v29_runtime", reply=reply or start_reply())
        self.authority_rows = authority_rows()
        self.session_rows: list[Any] | None = None
        self.session_type_code = 17
        self.session_faults: dict[str, BaseException] = {}
        self.fetch_fault: BaseException | None = None

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql) or self.session_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == SESSION_AUTHORITY_PROBE_SQL:
            return list(self.authority_rows), 25
        if sql == boundary.WRITER_IDENTITY_PROBE_SQL:
            return [self.identity_row], 25
        if sql == boundary.WRITER_MEMBERSHIP_PROBE_SQL:
            return list(self.membership_rows), 25
        if self.handler is not None:
            return self.handler(sql, params)
        if self.session_rows is not None:
            return list(self.session_rows), self.session_type_code
        return [(memoryview(self.reply),)], 17

    def cursor(self) -> Any:
        connection = self

        class Cursor(boundary.FakeCursor):
            def fetchone(self) -> Any:
                if connection.fetch_fault is not None and connection.execute_log[-1][0] in SESSION_STATEMENTS:
                    raise connection.fetch_fault
                return super().fetchone()

        return Cursor(self)


def cursor_value() -> dict[str, Any]:
    return {
        "v": 1, "session_id": SESSION, "run_id": RUN,
        "binding_generation": 1, "registration_generation": 1, "epoch_no": 0,
        "after_event_seq": 0, "after_revision": 0, "incarnation_id": INCARNATION,
    }


def snapshot_value() -> dict[str, Any]:
    import hashlib
    snapshot = {
        "status": "running", "scope_id": FIBER, "driving_generation": 1,
        "waiting_interaction_id": None,
    }
    snapshot["digest"] = hashlib.sha256(
        b"v29.snapshot.v1\x00" + canonical_json_bytes(snapshot)
    ).hexdigest()
    return snapshot


def start_reply() -> bytes:
    return canonical_json_bytes({
        "v": 1, "ok": True, "disposition": "committed", "session_id": SESSION,
        "run_id": RUN, "binding_generation": 1, "snapshot": snapshot_value(),
        "delivery": "accepted", "error": None,
    })


def poll_reply() -> bytes:
    return canonical_json_bytes({
        "v": 1, "ok": True, "disposition": "committed", "session_id": SESSION,
        "run_id": RUN, "binding_generation": 1, "snapshot": snapshot_value(),
        "cursor": cursor_value(), "events": [], "wake": {"ready": False, "reason": "none"},
        "error": None,
    })


def request(method: str, **changes: Any) -> dict[str, Any]:
    common = {"session_id": SESSION, "expected_run_id": RUN,
              "expected_generation": 1, "request_key": "m2/key"}
    if method == "start":
        payload = {"request_key": "m2/key", "session_id": SESSION,
                   "client_session_key": "client", "input": {"text": "héllo ☃ \\"},
                   "budget": {"steps": 2}, "catalog": {"owner_fiber_id": FIBER}}
    elif method == "poll":
        payload = {"session_id": SESSION, "incarnation_id": INCARNATION}
    elif method == "wait":
        payload = {"session_id": SESSION, "incarnation_id": INCARNATION,
                   "cursor": cursor_value(), "timeout_ms": 0}
    elif method == "cancel":
        payload = dict(common)
    elif method == "steer":
        payload = dict(common, instruction="next", successor_input={"text": "next"},
                       successor_budget={"steps": 2})
    else:
        payload = dict(common, interaction_id=INTERACTION, response={"answer": "yes"})
    payload.update(changes)
    return {"v": 1, "method": method, "payload": payload}


def static_port(reply: bytes | None = None) -> tuple[SqlSessionPort, FakeSessionConnection]:
    connection = FakeSessionConnection(reply)
    port = SqlSessionPort(connection)
    connection.execute_log.clear()
    connection.commit_count = 0
    connection.rollback_count = 0
    return port, connection


def check_static_whitelist_and_binding() -> None:
    check(set(SESSION_SQL) == SESSION_METHODS, "literal whitelist has exactly the six verbs")
    check(SESSION_STATEMENTS == frozenset(f"SELECT v29_cordis.session_{m}(%s::bytea)" for m in SESSION_METHODS),
          "six statements are complete literal SQL")
    for method in sorted(SESSION_METHODS):
        reply = poll_reply() if method in {"poll", "wait"} else start_reply()
        port, connection = static_port(reply)
        raw_request = canonical_json_bytes(request(method))
        raw = port.send(raw_request)
        check(raw == reply, f"{method}: exact reply bytes published")
        calls = connection.execute_log
        check(len(calls) == 1 and calls[0][0] == SESSION_SQL[method], f"{method}: exactly one literal SELECT")
        check(calls[0][1] == (raw_request,), f"{method}: original canonical bytes are the sole bind")
        check(connection.commit_count == 1 and connection.rollback_count == 0,
              f"{method}: one successful commit and no rollback")
        check(connection.get_transaction_status() == 0, f"{method}: successful exit is IDLE")
    # The method can never become an SQL identifier or parameter.
    port, connection = static_port()
    bad = canonical_json_bytes(request("start", session_id="x'); DROP TABLE x; --"))
    expect_error("invalid_request", lambda: port.send(bad), "SQL injection selector")
    for method in ("refresh_run", "START", "start;select 1", "", None, True):
        expect_error("invalid_request", lambda method=method: port.send(
            canonical_json_bytes({"v": 1, "method": method, "payload": {}})),
            f"foreign method {method!r}")
    check(connection.execute_log == [] and connection.commit_count == 0,
          "malicious/unknown methods execute zero SQL")


def check_static_request_closure() -> None:
    valid = request("start")
    invalid_wires = [
        b"", b"[]", b"\xff", b'{"v":1,"v":1,"method":"start","payload":{}}',
        b'{"v":1,"method":"start","payload":{}} trailing',
        canonical_json_bytes(dict(valid, extra=1)),
        canonical_json_bytes({"v": 1, "method": "start"}),
        canonical_json_bytes(dict(valid, v=True)),
        canonical_json_bytes(dict(valid, v=2)),
        canonical_json_bytes(dict(valid, payload=[])),
        canonical_json_bytes(dict(valid, principal="forged")),
    ]
    # Float is not canonical even though numerically equal to the version.
    invalid_wires.append(canonical_json_bytes(valid).replace(b'"v":1', b'"v":1.0', 1))
    invalid_wires.append(canonical_json_bytes(valid).replace(b'"v":1', b'"v":9007199254740992', 1))
    for raw in invalid_wires:
        port, connection = static_port()
        expect_error("invalid_request", lambda raw=raw: port.send(raw), "closed outer wire")
        check(connection.execute_log == [] and connection.commit_count == connection.rollback_count == 0,
              "outer rejection occurs before SQL/transaction")
    for char in ("\x00", "\b", "\t", "\n", "\f", "\r"):
        port, connection = static_port()
        expect_error("invalid_request", lambda char=char: port.send(canonical_json_bytes(
            request("start", input={"text": "bad" + char}))), f"control {ord(char):02x}")
        check(not connection.execute_log, "canonical-divergent SQL input rejected locally")
    port, connection = static_port()
    port.send(canonical_json_bytes(request("start", input={"text": "☃ \\ backslash"})))
    check(connection.commit_count == 1, "unicode sorting and ordinary backslash remain supported")

    mutations: list[tuple[str, Any]] = []
    for method in SESSION_METHODS:
        base = request(method)
        mutations.extend([
            (method + " extra key", dict(base, payload=dict(base["payload"], extra=1))),
            (method + " missing key", dict(base, payload={k: v for k, v in base["payload"].items()
                                                          if k != next(iter(base["payload"]))})),
        ])
    mutations.extend([
        ("start uppercase uuid", request("start", session_id=SESSION.upper())),
        ("start malformed uuid", request("start", session_id="x" * 32)),
        ("start bool budget", request("start", budget={"steps": True})),
        ("start input list", request("start", input=[])),
        ("start empty request key", request("start", request_key="")),
        ("start long client key", request("start", client_session_key="x" * 513)),
        ("poll cursor bool version", request("poll", cursor=dict(cursor_value(), v=True))),
        ("poll cursor extra key", request("poll", cursor=dict(cursor_value(), extra=1))),
        ("poll cursor bool generation", request("poll", cursor=dict(cursor_value(), epoch_no=False))),
        ("wait missing cursor", request("wait", cursor=None)),
        ("wait bool timeout", request("wait", timeout_ms=True)),
        ("wait negative timeout", request("wait", timeout_ms=-1)),
        ("wait excessive timeout", request("wait", timeout_ms=300001)),
        ("cancel bool generation", request("cancel", expected_generation=True)),
        ("steer empty instruction", request("steer", instruction="")),
        ("steer long instruction", request("steer", instruction="x" * 8193)),
        ("respond wrong interaction type", request("respond", interaction_id=3)),
        ("respond response list", request("respond", response=[])),
    ])
    for label, value in mutations:
        port, connection = static_port()
        expect_error("invalid_request", lambda value=value: port.send(canonical_json_bytes(value)), label)
        check(connection.execute_log == [] and connection.commit_count == 0,
              f"{label}: zero SQL/commit")
    check(parse_session_request(canonical_json_bytes(request("poll", cursor=cursor_value())))["method"] == "poll",
          "original cursor mapping is accepted by the adapter")


def check_static_response_and_faults() -> None:
    good_poll = poll_reply()
    good_start = start_reply()
    for raw in (good_poll, good_start):
        validate_response_envelope(parse_canonical_json(raw))
        check(True, "test reply is a valid frozen G4 envelope")
    domain_error = canonical_json_bytes({
        "v": 1, "ok": False, "disposition": "invalid", "session_id": SESSION,
        "error": {"code": "invalid_args", "retryable": False},
    })
    port, connection = static_port(domain_error)
    check(port.send(canonical_json_bytes(request("start"))) == domain_error,
          "valid SQL domain error is returned byte-for-byte")
    check(connection.commit_count == 1 and connection.rollback_count == 0,
          "valid SQL domain error commits its authoritative transaction")
    malformed: list[tuple[str, bytes, str]] = []
    value = parse_canonical_json(good_start)
    malformed.extend([
        ("bool response version", canonical_json_bytes(dict(value, v=True)), "start"),
        ("unknown response key", canonical_json_bytes(dict(value, foreign=1)), "start"),
        ("missing start run", canonical_json_bytes({k: v for k, v in value.items() if k != "run_id"}), "start"),
        ("wrong start session", canonical_json_bytes(dict(value, session_id=RUN)), "start"),
        ("bad digest", canonical_json_bytes(dict(value, snapshot=dict(value["snapshot"], digest="0" * 64))), "start"),
        ("unknown disposition", canonical_json_bytes(dict(value, disposition="sent")), "start"),
        ("ok with error", canonical_json_bytes(dict(value, error={"code": "unknown", "retryable": False})), "start"),
        ("noncanonical reply", b'{"v":1,"ok":true,"disposition":"committed","session_id":"' + SESSION.encode() + b'","run_id":"' + RUN.encode() + b'","binding_generation":1,"snapshot":' + canonical_json_bytes(snapshot_value()) + b',"delivery":"accepted"}', "start"),
    ])
    poll = parse_canonical_json(good_poll)
    malformed.extend([
        ("bad cursor keys", canonical_json_bytes(dict(poll, cursor={"v": 1})), "poll"),
        ("bad cursor bool version", canonical_json_bytes(dict(poll, cursor=dict(cursor_value(), v=True))), "poll"),
        ("bad cursor incarnation", canonical_json_bytes(dict(poll, cursor=dict(cursor_value(), incarnation_id="other"))), "poll"),
        ("bad event shape", canonical_json_bytes(dict(poll, events=[{"global_seq": 1}])), "poll"),
        ("bad event order", canonical_json_bytes(dict(poll, events=[
            {"global_seq": 2, "entity_type": "run", "entity_id": RUN, "seq": 1,
             "kind": "receipt", "payload_digest": "0" * 64},
            {"global_seq": 1, "entity_type": "run", "entity_id": RUN, "seq": 2,
             "kind": "receipt", "payload_digest": "1" * 64},
        ])), "poll"),
        ("wait missing wake", canonical_json_bytes({k: v for k, v in poll.items() if k != "wake"}), "wait"),
    ])
    long_key_port, _long_key_connection = static_port(malformed[0][1])
    long_key_error = expect_error("invalid_reply", lambda: long_key_port.send(canonical_json_bytes(
        request("start", request_key="x" * 512))), "long key error correlation")
    check(long_key_error.correlation is not None and len(long_key_error.correlation) == 64,
          "error correlation is a bounded digest, never the caller key")
    for label, raw, method in malformed:
        port, connection = static_port(raw)
        expect_error("invalid_reply", lambda: port.send(canonical_json_bytes(request(method))), label)
        check(connection.rollback_count == 1 and connection.commit_count == 0,
              f"{label}: rollback before commit")
        check(connection.get_transaction_status() == 0, f"{label}: rollback returns IDLE")

    fault_cases = [
        ("no row", [], 17, "invalid_reply"),
        ("two rows", [(memoryview(good_start),), (memoryview(good_start),)], 17, "invalid_reply"),
        ("NULL", [(None,)], 17, "invalid_reply"),
        ("text instead of bytea", [(good_start,)], 25, "invalid_reply"),
        ("wrong row arity", [(memoryview(good_start), 1)], 17, "invalid_reply"),
        ("coercible string", [("bytea-looking-string",)], 17, "invalid_reply"),
    ]
    for label, rows, type_code, code in fault_cases:
        port, connection = static_port()
        connection.session_rows, connection.session_type_code = rows, type_code
        expect_error(code, lambda: port.send(canonical_json_bytes(request("start"))), label)
        check(connection.rollback_count == 1 and connection.commit_count == 0, f"{label}: rolled back")
    for label, field, code in [
        ("execute failure", "session_faults", "db_failure"),
        ("fetch failure", "fetch_fault", "db_failure"),
        ("authority failure", "session_faults", "authority_unavailable"),
    ]:
        port, connection = static_port()
        fault = boundary.FakeDbError(pgcode="42501" if label == "authority failure" else None)
        if field == "session_faults":
            connection.session_faults[SESSION_SQL["start"]] = fault
        else:
            connection.fetch_fault = fault
        expect_error(code, lambda: port.send(canonical_json_bytes(request("start"))), label)
        check(connection.commit_count == 0 and connection.rollback_count == 1, f"{label}: rollback once")

    port, connection = static_port()
    connection.commit_error = boundary.FakeDbError(pgcode="08006")
    connection.commit_error_status = 4
    connection.commit_error_closed = 1
    exc = expect_error("commit_unknown", lambda: port.send(canonical_json_bytes(request("start"))),
                       "ambiguous commit")
    check(not exc.connection_usable and connection.commit_count == 1 and connection.rollback_count == 0,
          "commit unknown discards connection without rollback/retry")
    expect_error("authority_unavailable", lambda: port.send(canonical_json_bytes(request("start"))),
                 "discarded connection never reused")

    port, connection = static_port()
    connection.rollback_error = RuntimeError("rollback failed")
    connection.fetch_fault = RuntimeError("fetch failed")
    expect_error("db_failure", lambda: port.send(canonical_json_bytes(request("start"))),
                 "rollback failure discards")
    check(not port.connection_usable and connection.commit_count == 0, "rollback failure has no commit/reuse")


def check_static_external_wait_loop() -> None:
    port, connection = static_port(poll_reply())
    now = [0.0]
    sleep_states: list[int | None] = []
    def clock() -> float:
        return now[0]
    def sleep(seconds: float) -> None:
        sleep_states.append(connection.get_transaction_status())
        now[0] += seconds
    api = SessionAPI(port, incarnation_id=INCARNATION, clock=clock, sleep=sleep)
    result = api.wait(SESSION, cursor_value(), 20, poll_interval_ms=10)
    check(result["ok"] and len(sleep_states) == 2, "SessionAPI owns the external poll/sleep loop")
    check(all(state == 0 for state in sleep_states), "injected sleep observes IDLE between adapter calls")
    check(connection.commit_count == 3 and connection.rollback_count == 0,
          "each external wait poll owns exactly one committed transaction")
    check(connection.get_transaction_status() == 0, "external wait loop exits IDLE")


def check_static_idle_and_authority() -> None:
    port, connection = static_port()
    connection._status = 2
    expect_error("connection_not_idle", lambda: port.send(canonical_json_bytes(request("start"))),
                 "caller busy transaction")
    check(connection.commit_count == connection.rollback_count == 0 and not connection.execute_log,
          "busy caller transaction is neither committed nor rolled back nor queried")
    port, connection = static_port()
    connection.autocommit = True
    expect_error("authority_unavailable", lambda: port.send(canonical_json_bytes(request("start"))),
                 "autocommit connection")
    for label, mutate in [
        ("foreign role", lambda c: setattr(c, "membership_rows", [("v29_loader_admin",)])),
        ("superuser", lambda c: setattr(c, "identity_row", c._valid_identity_row()[:5] + (True,) + c._valid_identity_row()[6:])),
        ("non UTF8", lambda c: setattr(c, "identity_row", c._valid_identity_row()[:2] + ("LATIN1",) + c._valid_identity_row()[3:])),
    ]:
        connection = FakeSessionConnection()
        mutate(connection)
        expect_error("authority_unavailable", lambda connection=connection: SqlSessionPort(connection), label)
        check(connection.rollback_count == 1 and connection.get_transaction_status() == 0,
              f"{label}: authority probe rolls back")
    connection = FakeSessionConnection()
    rows = authority_rows()
    rows[0] = ("start", True, False, "v29_cordis_executor", True)
    connection.authority_rows = rows
    expect_error("authority_unavailable", lambda: SqlSessionPort(connection), "missing EXECUTE")


class RecordingPort:
    """Records the exact facade request while delegating only to production."""
    def __init__(self, port: SqlSessionPort) -> None:
        self.port = port
        self.requests: list[bytes] = []

    def send(self, raw: bytes) -> bytes:
        self.requests.append(raw)
        return self.port.send(raw)


class RealCursorFault:
    """Execute real SQL, then inject a precommit fetch/transport failure."""
    def __init__(self, connection: Any, *, mode: str) -> None:
        self.connection = connection
        self.mode = mode

    def __getattr__(self, name: str) -> Any:
        return getattr(self.connection, name)

    def cursor(self) -> Any:
        outer = self
        class Cursor:
            def __init__(self) -> None:
                self.real = outer.connection.cursor()
            def __enter__(self) -> "Cursor":
                self.real.__enter__()
                return self
            def __exit__(self, *args: Any) -> Any:
                return self.real.__exit__(*args)
            @property
            def description(self) -> Any:
                return self.real.description
            def execute(self, sql: str, params: Any = None) -> None:
                self.real.execute(sql, params)
                if outer.mode == "execute_after_sql" and sql in SESSION_STATEMENTS:
                    raise RuntimeError("injected lost execute response")
            def fetchone(self) -> Any:
                row = self.real.fetchone()
                if outer.mode == "tamper_reply":
                    # The authority probe has already finished; only the public
                    # SELECT result is changed, after real SQL executed.
                    if len(self.real.description or ()) == 1 and row is not None and isinstance(row[0], (bytes, memoryview)):
                        value = parse_canonical_json(bytes(row[0]))
                        value["snapshot"]["digest"] = "0" * 64
                        return (memoryview(canonical_json_bytes(value)),)
                if outer.mode == "fetch_failure" and row is not None:
                    raise RuntimeError("injected fetch failure")
                return row
            def fetchall(self) -> Any:
                return self.real.fetchall()
        return Cursor()


class RealCommitFault:
    """Inject commit uncertainty without mutating psycopg connection methods."""
    def __init__(self, connection: Any, *, mode: str) -> None:
        self.connection = connection
        self.mode = mode
        self.commit_calls = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self.connection, name)

    def cursor(self) -> Any:
        return self.connection.cursor()

    def commit(self) -> None:
        self.commit_calls += 1
        if self.mode == "before":
            raise RuntimeError("injected pre-commit ACK uncertainty")
        self.connection.commit()
        raise RuntimeError("injected ACK loss after durable commit")


def _counts(world: Any, request_key: str) -> tuple[int, int, int, int]:
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
                       (world.runtime_login, request_key))
        receipts = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM v29_cordis.runs WHERE run_id IN "
                       "(SELECT current_run_id FROM v29_cordis.session_bindings WHERE session_id=%s::uuid)",
                       (SESSION,))
        runs = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM v29_cordis.session_bindings WHERE session_id=%s::uuid", (SESSION,))
        bindings = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM v29_cordis.events WHERE entity_id=%s::uuid", (RUN,))
        events = cursor.fetchone()[0]
    world.bootstrap.rollback()
    return receipts, runs, bindings, events


def check_live_faults(world: Any, api: SessionAPI) -> None:
    import v29.migrations as migrations
    # Real rollback after the SQL SELECT has executed: no staged receipt/run.
    key = "m2-rollback-execute-" + uuid.uuid4().hex
    recording = RecordingPort(SqlSessionPort(RealCursorFault(world.runtime, mode="execute_after_sql")))
    fault_api = SessionAPI(recording, incarnation_id=INCARNATION)
    expected_session = derive_session_id(world.runtime_login, key)
    expected_session = derive_session_id(world.runtime_login, "fault-" + key)
    start_payload = {
        "request_key": key, "session_id": expected_session, "client_session_key": "fault-" + key,
        "input": {"text": "rollback"}, "budget": {"steps": 1}, "catalog": {"owner_fiber_id": world.runner_fiber},
    }
    # Replace the facade-generated client key to match the exact bytes we count.
    raw = canonical_json_bytes({"v": 1, "method": "start", "payload": start_payload})
    expect_error("db_failure", lambda: recording.send(raw), "live execute failure rollback")
    check_live(world.runtime.get_transaction_status() == 0, "live execute failure leaves connection IDLE")
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
                       (world.runtime_login, key))
        check_live(cursor.fetchone()[0] == 0, "real SQL writes rolled back before receipt publication")
        cursor.execute("SELECT count(*) FROM v29_cordis.session_bindings WHERE session_id=%s::uuid",
                       (expected_session,))
        check_live(cursor.fetchone()[0] == 0, "rolled-back start leaves no binding")
    world.bootstrap.rollback()

    # A syntactically invalid response digest is rejected before commit; prove
    # that the real run/receipt/binding/events were all rolled back.
    bad_recording = RecordingPort(SqlSessionPort(RealCursorFault(world.runtime, mode="tamper_reply")))
    bad_key = "m2-rollback-reply-" + uuid.uuid4().hex
    bad_sid = derive_session_id(world.runtime_login, bad_key)
    bad_raw = canonical_json_bytes({"v": 1, "method": "start", "payload": {
        "request_key": bad_key, "session_id": bad_sid, "client_session_key": bad_key,
        "input": {"text": "bad reply"}, "budget": {"steps": 1},
        "catalog": {"owner_fiber_id": world.runner_fiber},
    }})
    expect_error("invalid_reply", lambda: bad_recording.send(bad_raw), "live bad response digest")
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests WHERE request_key=%s", (bad_key,))
        check_live(cursor.fetchone()[0] == 0, "invalid response leaves zero receipts")
        cursor.execute("SELECT count(*) FROM v29_cordis.session_bindings WHERE session_id=%s::uuid", (bad_sid,))
        check_live(cursor.fetchone()[0] == 0, "invalid response leaves zero bindings")
        cursor.execute("SELECT count(*) FROM v29_cordis.runs WHERE owner_fiber_id=%s AND input=%s::jsonb",
                       (world.runner_fiber, '{"text":"bad reply"}'))
        check_live(cursor.fetchone()[0] == 0, "invalid response leaves zero runs")
    world.bootstrap.rollback()

    # Commit unknown before server commit: discarded, zero durable rows.
    unknown_transport = RealCommitFault(world.runtime, mode="before")
    unknown_port = SqlSessionPort(unknown_transport)
    unknown_recording = RecordingPort(unknown_port)
    unknown_key = "m2-commit-unknown-" + uuid.uuid4().hex
    unknown_raw = canonical_json_bytes({"v": 1, "method": "start", "payload": {
        "request_key": unknown_key, "session_id": derive_session_id(world.runtime_login, unknown_key),
        "client_session_key": unknown_key, "input": {"text": "unknown"},
        "budget": {"steps": 1}, "catalog": {"owner_fiber_id": world.runner_fiber},
    }})
    expect_error("commit_unknown", lambda: unknown_recording.send(unknown_raw),
                 "live commit unknown before server commit")
    check_live(unknown_transport.commit_calls == 1, "commit attempted exactly once; no automatic retry")
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.requests WHERE request_key=%s", (unknown_key,))
        check_live(cursor.fetchone()[0] == 0, "server did not commit: no receipt exists")
    world.bootstrap.rollback()
    expect_error("authority_unavailable", lambda: unknown_recording.send(unknown_raw),
                 "live discarded port refuses second call")
    check_live(unknown_transport.commit_calls == 1, "discarded port performs no second SQL/commit")
    world.runtime.close()
    world.runtime = world.cluster.connect(login=world.runtime_login)

    # Real commit followed by lost ACK: prove persistence through a separate
    # observer, then explicitly reconcile by replaying original key/bytes on a
    # new production port.  Never auto-retry inside the adapter.
    ack_transport = RealCommitFault(world.runtime, mode="after")
    committed_port = SqlSessionPort(ack_transport)
    committed_recording = RecordingPort(committed_port)
    client_key = "m2-ack-" + uuid.uuid4().hex
    committed_key = "m2-ack-start-" + uuid.uuid4().hex
    # Prepare the facade bytes first using a throwaway in-memory port; the
    # subsequent call is still production and receives those exact bytes.
    capture: list[bytes] = []
    class Capture:
        def send(self, raw: bytes) -> bytes:
            capture.append(raw)
            return start_reply()
    SessionAPI(Capture(), incarnation_id=INCARNATION).start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=committed_key, input={"text": "ack committed"},
        budget={"steps": 1}, catalog={"owner_fiber_id": world.runner_fiber},
    )
    expect_error("commit_unknown", lambda: committed_recording.send(capture[0]),
                 "live ACK lost after real commit")
    check_live(ack_transport.commit_calls == 1 and committed_recording.requests == [capture[0]],
               "ACK loss does not replay the request")
    expected_sid = derive_session_id(world.runtime_login, client_key)
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT request_canonical_bytes, response_envelope FROM v29_cordis.requests "
                       "WHERE principal=%s AND request_key=%s", (world.runtime_login, committed_key))
        receipt = cursor.fetchone()
        check_live(receipt is not None and bytes(receipt[0]) == capture[0],
                   "independent observer proves original bytes were durably committed")
        cursor.execute("SELECT current_run_id::text, binding_generation FROM v29_cordis.session_bindings "
                       "WHERE principal=%s AND session_id=%s::uuid", (world.runtime_login, expected_sid))
        durable_binding = cursor.fetchone()
        check_live(durable_binding is not None, "independent observer proves committed binding")
    world.bootstrap.rollback()
    world.runtime.close()
    new_runtime = world.cluster.connect(login=world.runtime_login)
    try:
        replay_api = SessionAPI(SqlSessionPort(new_runtime), incarnation_id=INCARNATION)
        reconciled = replay_api.start(
            principal=world.runtime_login, client_session_key=client_key,
            request_key=committed_key, input={"text": "ack committed"},
            budget={"steps": 1}, catalog={"owner_fiber_id": world.runner_fiber},
        )
        check_live(reconciled["ok"] and reconciled["disposition"] == "replay"
                   and reconciled["run_id"] == durable_binding[0],
                   "explicit same-login/key/bytes replay reconciles commit unknown on new connection")
    finally:
        new_runtime.close()
    world.runtime = world.cluster.connect(login=world.runtime_login)


def check_live_six_verbs(world: Any) -> None:
    import cordis_b5_fixture as fx
    recording = RecordingPort(SqlSessionPort(world.runtime))
    api = SessionAPI(recording, incarnation_id=INCARNATION)
    client_key = "m2-live-client"
    start_key = "m2-live-start"
    first = ag._start(api, world.runtime_login, world.runner_fiber,
                      client_key=client_key, request_key=start_key, steps=4)
    validate_response_envelope(first)
    check_live(first["ok"] and first["disposition"] == "committed", "live production SessionAPI start commits")
    sid, run = first["session_id"], first["run_id"]
    check_live(sid == derive_session_id(world.runtime_login, client_key), "start uses facade deterministic session id")
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT principal, session_id::text, current_run_id::text, binding_generation "
                       "FROM v29_cordis.session_bindings WHERE session_id=%s::uuid", (sid,))
        check_live(cursor.fetchone() == (world.runtime_login, sid, run, 1), "start readback: real principal/binding/run")
        cursor.execute("SELECT verb, request_canonical_bytes FROM v29_cordis.requests "
                       "WHERE principal=%s AND request_key=%s", (world.runtime_login, start_key))
        receipt = cursor.fetchone()
        check_live(receipt is not None and receipt[0] == "start"
                   and bytes(receipt[1]) == recording.requests[0], "start readback: exact canonical receipt bytes")
        cursor.execute("SELECT count(*) FROM v29_cordis.events "
                       "WHERE entity_type='run' AND entity_id=%s::uuid", (run,))
        check_live(cursor.fetchone()[0] == 0, "start readback: no synthetic session event rows")
    world.bootstrap.rollback()
    replay = ag._start(api, world.runtime_login, world.runner_fiber,
                       client_key=client_key, request_key=start_key, steps=4)
    check_live(replay["disposition"] == "replay" and replay["run_id"] == run,
               "exact start replay returns the same run through production adapter")
    conflict = api.start(principal=world.runtime_login, client_session_key=client_key,
                         request_key=start_key, input={"text": "changed"}, budget={"steps": 4},
                         catalog={"owner_fiber_id": world.runner_fiber})
    check_live(not conflict["ok"] and conflict["disposition"] == "conflict"
               and conflict["error"]["code"] == "request_conflict", "same key/different bytes conflicts")

    polled = api.poll(sid)
    check_live(polled["ok"] and polled["events"] == [], "live poll returns the real empty event window")
    cursor = polled["cursor"]
    waited_event = api.wait(sid, cursor, 0)
    check_live(waited_event["ok"] and not waited_event["wake"]["ready"]
               and waited_event["wake"]["reason"] == "none", "live wait reports no wake without events/terminal state")
    empty = api.poll(sid, waited_event["cursor"])
    check_live(empty["ok"] and empty["events"] == [], "live poll cursor suppresses already delivered events")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT count(*) FROM v29_cordis.requests WHERE verb IN ('poll','wait')")
        check_live(cursor_db.fetchone()[0] == 0, "poll/wait create no mutation receipts")
    world.bootstrap.rollback()

    # Active steer succeeds, advances generation/epoch and wakes on epoch.
    steered = api.steer(session_id=sid, instruction="active redirect", expected_run_id=run,
                        expected_generation=first["snapshot"]["driving_generation"],
                        successor_input={"text": "next"}, successor_budget={"steps": 2},
                        request_key="m2-active-steer-" + uuid.uuid4().hex)
    check_live(steered["ok"] and steered["snapshot"]["driving_generation"] == 2,
               "live active steer succeeds and increments generation")
    epoch_wait = api.wait(sid, waited_event["cursor"], 0)
    check_live(not epoch_wait["ok"] and epoch_wait["error"]["code"] == "cursor_stale",
               "old cursor after active steer is stale")
    stale = api.cancel(session_id=sid, expected_run_id=run, expected_generation=1,
                       request_key="m2-stale-cancel-" + uuid.uuid4().hex)
    check_live(not stale["ok"] and stale["error"]["code"] == "stale_generation",
               "cancel rejects stale generation")

    # Cancel succeeds at the current generation; verify real intent/event row.
    before_cancel = api.poll(sid)
    generation = before_cancel["snapshot"]["driving_generation"]
    cancel_key = "m2-cancel-" + uuid.uuid4().hex
    cancelled = api.cancel(session_id=sid, expected_run_id=run, expected_generation=generation,
                           request_key=cancel_key)
    check_live(cancelled["ok"] and cancelled["control"]["cancel_requested"],
               "live cancel records accepted intent")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT cancel_intent->>'source', driving_generation FROM v29_cordis.runs "
                          "WHERE run_id=%s::uuid", (run,))
        check_live(cursor_db.fetchone() == ("session_cancel", generation + 1), "cancel readback: real run intent/generation")
    world.bootstrap.rollback()
    cancelled_replay = api.cancel(session_id=sid, expected_run_id=run, expected_generation=generation,
                                  request_key=cancel_key)
    check_live(cancelled_replay["disposition"] == "replay", "cancel exact request replay is idempotent")

    # Wrong interaction is a stable SQL domain refusal with zero new effects.
    wrong = api.respond(session_id=sid, interaction_id=INTERACTION, response={"answer": "no"},
                        expected_run_id=run, expected_generation=generation,
                        request_key="m2-wrong-interaction-" + uuid.uuid4().hex)
    check_live(not wrong["ok"] and wrong["error"]["code"] in {"stale_generation", "interaction_mismatch"},
               "respond rejects stale generation/wrong interaction")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='model_call'",
                          (run,))
        check_live(cursor_db.fetchone()[0] == 1, "rejected controls create no extra model effects")
    world.bootstrap.rollback()

    # A separate runtime LOGIN is denied the first login's binding.
    foreign = fx.open_login(world.cluster, "v29_runtime")
    try:
        foreign_api = SessionAPI(SqlSessionPort(foreign.connection), incarnation_id=INCARNATION)
        denied_poll = foreign_api.poll(sid)
        check_live(not denied_poll["ok"] and denied_poll["error"]["code"] == "not_found_or_denied",
                   "foreign runtime LOGIN cannot poll another principal's session")
        denied_cancel = foreign_api.cancel(session_id=sid, expected_run_id=run,
                                           expected_generation=generation,
                                           request_key="m2-foreign-" + uuid.uuid4().hex)
        check_live(not denied_cancel["ok"] and denied_cancel["error"]["code"] == "not_found_or_denied",
                   "foreign runtime LOGIN cannot cancel another principal's session")
    finally:
        foreign.connection.close()

    # Real worker/fake gateway drives terminal_success and publishes the frozen
    # barrier.  Worker setup is reused; the steer under test is production.
    term_api = SessionAPI(SqlSessionPort(world.runtime), incarnation_id=INCARNATION)
    driver = ag.SqlDriver(world.runtime, world.bootstrap)
    term_start = ag._start(term_api, world.runtime_login, world.runner_fiber, steps=3)
    def final_model(dispatch: Any, context: Any) -> dict[str, Any]:
        return {"text": "finished", "tool_calls": [], "interaction": None,
                "final": True, "usage": None}
    result = ag.RuntimeWorker(driver, ag.FakeProviderGateway(model_handler=final_model),
                              max_steps=4).drive(term_start["run_id"])
    check_live(result["terminal"] and result["status"] == "terminal_success",
               "real terminal run setup reaches terminal_success")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT event_kind, payload_digest FROM v29_cordis.events "
                          "WHERE entity_type='run' AND entity_id=%s::uuid ORDER BY global_seq",
                          (term_start["run_id"],))
        terminal_events = cursor_db.fetchall()
        check_live(bool(terminal_events) and all(len(row[1]) == 64 for row in terminal_events),
                   "worker terminal setup readback: real event rows/digests")
    world.bootstrap.rollback()
    terminal_wait = term_api.wait(term_start["session_id"], api_cursor(term_api, term_start), 0)
    check_live(terminal_wait["ok"] and terminal_wait["wake"]["ready"]
               and terminal_wait["wake"]["reason"] == "terminal", "live wait wakes on terminal run")
    early = term_api.steer(session_id=term_start["session_id"], instruction="continue",
                           expected_run_id=term_start["run_id"],
                           expected_generation=term_start["snapshot"]["driving_generation"],
                           successor_input={"text": "next"}, successor_budget={"steps": 2},
                           request_key="m2-terminal-steer-" + uuid.uuid4().hex)
    check_live(not early["ok"] and early["error"]["code"] == "teardown_pending",
               "terminal steer refuses before readiness")
    check_live(driver.barrier_stage(term_start["run_id"], "drain") is not None,
               "terminal barrier drain setup")
    for stage in ("recheck", "assemble", "publish", "teardown", "ready_for_successor"):
        check_live(driver.barrier_stage(term_start["run_id"], stage) is not None,
                   f"terminal barrier {stage} setup")
    old_run = term_start["run_id"]
    terminal_steer_key = "m2-terminal-steer-" + uuid.uuid4().hex
    successor = term_api.steer(session_id=term_start["session_id"], instruction="continue",
                               expected_run_id=old_run,
                               expected_generation=term_start["snapshot"]["driving_generation"],
                               successor_input={"text": "next"}, successor_budget={"steps": 2},
                               request_key=terminal_steer_key)
    check_live(successor["ok"] and successor["run_id"] != old_run
               and successor["binding_generation"] == 2,
               "terminal steer creates a successor run and increments binding generation")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT current_run_id::text, binding_generation FROM v29_cordis.session_bindings "
                          "WHERE session_id=%s::uuid", (term_start["session_id"],))
        check_live(cursor_db.fetchone() == (successor["run_id"], 2), "terminal steer readback: switched binding")
        cursor_db.execute("SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid", (old_run,))
        check_live(cursor_db.fetchone()[0] == "terminal_success", "old run remains terminal_success")
    world.bootstrap.rollback()
    successor_replay = term_api.steer(session_id=term_start["session_id"], instruction="continue",
                                      expected_run_id=old_run,
                                      expected_generation=term_start["snapshot"]["driving_generation"],
                                      successor_input={"text": "next"}, successor_budget={"steps": 2},
                                      request_key=terminal_steer_key)
    check_live(successor_replay["disposition"] == "replay"
               and successor_replay["run_id"] == successor["run_id"],
               "terminal steer replay preserves successor identity")

    # Establish an authoritative waiting interaction using the old fixture's
    # explicit setup, then prove the production respond verb mutates real rows.
    respond_api = SessionAPI(SqlSessionPort(world.runtime), incarnation_id=INCARNATION)
    respond_start = ag._start(respond_api, world.runtime_login, world.runner_fiber, steps=2)
    interaction_id = str(uuid.uuid4())
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SET ROLE v29_cordis_executor")
        cursor_db.execute("UPDATE v29_cordis.effects SET status='cancelled', settled_at=clock_timestamp() "
                          "WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'",
                          (respond_start["run_id"],))
        cursor_db.execute("UPDATE v29_cordis.runs SET status='waiting_interaction', interaction=%s::jsonb "
                          "WHERE run_id=%s::uuid",
                          ('{"interaction_id":"' + interaction_id + '","origin_effect_id":"'
                           + interaction_id + '","generation":1}', respond_start["run_id"]))
        cursor_db.execute("RESET ROLE")
    world.bootstrap.commit()
    interaction_wait = respond_api.wait(respond_start["session_id"], api_cursor(respond_api, respond_start), 0)
    check_live(interaction_wait["ok"] and interaction_wait["wake"]["reason"] == "interaction",
               "live wait wakes on interaction")
    wrong_wait = respond_api.respond(session_id=respond_start["session_id"],
                                     interaction_id=str(uuid.uuid4()), response={"answer": "yes"},
                                     expected_run_id=respond_start["run_id"], expected_generation=1,
                                     request_key="m2-wrong-id-" + uuid.uuid4().hex)
    check_live(not wrong_wait["ok"] and wrong_wait["error"]["code"] == "interaction_mismatch",
               "respond rejects wrong interaction id at correct generation")
    responded = respond_api.respond(session_id=respond_start["session_id"], interaction_id=interaction_id,
                                    response={"answer": "yes"}, expected_run_id=respond_start["run_id"],
                                    expected_generation=1, request_key="m2-respond-" + uuid.uuid4().hex)
    check_live(responded["ok"] and responded["snapshot"]["status"] == "running"
               and responded["snapshot"]["waiting_interaction_id"] is None,
               "live respond clears authoritative interaction")
    with world.bootstrap.cursor() as cursor_db:
        cursor_db.execute("SELECT status, interaction, driving_generation FROM v29_cordis.runs "
                          "WHERE run_id=%s::uuid", (respond_start["run_id"],))
        check_live(cursor_db.fetchone() == ("running", None, 2), "respond readback: run state/generation")
        cursor_db.execute("SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid "
                          "AND kind='model_call' AND status='ready'", (respond_start["run_id"],))
        check_live(cursor_db.fetchone()[0] == 1, "respond readback: exactly one continuation effect")
    world.bootstrap.rollback()


def api_cursor(api: SessionAPI, start: dict[str, Any]) -> dict[str, Any]:
    return api.poll(start["session_id"])["cursor"]


def run_live() -> None:
    world = ag._open_world()
    try:
        check_live(world.runtime.get_transaction_status() == 0 and not world.runtime.autocommit,
                   "fixture runtime connection is dedicated idle non-autocommit")
        check_live(tuple(__import__("v29.migrations", fromlist=["G4_REQUIRED_VERSIONS"]).G4_REQUIRED_VERSIONS)
                   == (1, 2, 3, 4, 5, 7, 8, 9), "live G4 sparse migration chain")
        check_live_six_verbs(world)
        check_live_faults(world, SessionAPI(SqlSessionPort(world.runtime), incarnation_id=INCARNATION))
        check_live(world.runtime.get_transaction_status() == 0, "final runtime connection IDLE")
    finally:
        world.close()
        check_live(bool(world.cluster.cleanup_proof), "disposable ScratchCluster cleanup proof exists")


def main() -> int:
    args = sys.argv[1:]
    if args not in ([], ["--live"]):
        print("usage: python v29/tests/test_m2_session_port.py [--live]", file=sys.stderr)
        return 2
    check_static_whitelist_and_binding()
    check_static_request_closure()
    check_static_response_and_faults()
    check_static_idle_and_authority()
    check_static_external_wait_loop()
    if args == ["--live"]:
        run_live()
    mode = "static+live" if args else "static"
    print(f"[passed] v29 m2 session port; mode={mode}; cases={STATIC_CASES}; live_cases={LIVE_CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
