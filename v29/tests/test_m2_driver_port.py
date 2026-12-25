#!/usr/bin/env python3
"""V29 M2-D static/live gate: real claim, projection handoff, typed finish.

No provider/network is used.  Live setup uses only the existing scratch
migrations and fixture LOGIN mechanism; all M2 behavior under test goes through
SqlCordisDriverPort and SessionAPI(SqlSessionPort).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import sys
import threading
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx
import test_m2_port_boundary as boundary
import test_settlement_projection as gc08
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.cordis.sql_port_boundary import PortError
from v29.runtime.cordis_sql_driver import (
    CLAIM_LOCK_SQL, DRIVER_AUTHORITY_PROBE_SQL, DRIVER_FINISH_EFFECT_SQL,
    DRIVER_FINISH_PINS_SQL, DRIVER_FINISH_SUCCESSORS_SQL, DRIVER_FINISH_TARGET_SQL,
    DRIVER_HISTORY_SQL, DRIVER_READY_SQL, DRIVER_RECOVERY_SQL, DRIVER_TARGET_SQL,
    OBSERVER_AUTHORITY_PROBE_SQL, CordisSqlDriver, PreparedDriverHandle,
    ProjectionRecovery, SqlCordisDriverPort,
)
from v29.runtime.gateway import ExecutionResult, FakeProviderGateway, GatewayDispatch
from v29.runtime.session import SessionAPI
from v29.runtime.sql_session_port import SqlSessionPort
from v29.runtime.settlement_projection import SettlementProjectionWriter
from v29.runtime.worker import RuntimeWorker

STATIC_CASES = 0
LIVE_CASES = 0
LOGIN = "v29c_0123456789abcdef0123"
READER = "v29c_abcdef01234567890123"
RUN = "00000000-0000-4000-8000-0000000000d1"
EFFECT = "00000000-0000-4000-8000-0000000000d2"
OTHER_RUN = "00000000-0000-4000-8000-0000000000d3"
FIBER = "00000000-0000-4000-8000-0000000000e1"
EPISODE = "00000000-0000-4000-8000-0000000000e2"
CONTRIBUTION = "00000000-0000-4000-8000-0000000000e3"
PROVIDER_FIBER = "00000000-0000-4000-8000-0000000000e4"
PROVIDER_EPISODE = "00000000-0000-4000-8000-0000000000e5"


def check(condition: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def live(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    check(condition, label)


def expect(code: str, fn: Any, label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: {exc.code} != {code}")
        return exc
    check(False, f"{label}: expected {code}")
    raise AssertionError("unreachable")


def claim_reply(*, owner: str = LOGIN, effect: str = EFFECT, execution: bool = False) -> bytes:
    value: dict[str, Any] = {
        "v": 1, "disposition": "claimed", "effect_id": effect, "emitted": [],
        "revision": 0, "claim": {"attempt": 1, "fence": 1, "owner": owner},
        "input": {"text": "hello", "key": "slot:model:main", "args": {}, "pin_id": EFFECT,
                  "contract": {"contract_version": "static-model-v1", "handler_digest": "a" * 64}},
    }
    if execution:
        value["execution"] = {"descriptor": {"capability": "model_call"}, "descriptor_digest": "a" * 64}
    return canonical_json_bytes(value)


def settle_reply(*, effect: str = EFFECT, disposition: str = "committed") -> bytes:
    return canonical_json_bytes({"v": 1, "disposition": disposition, "effect_id": effect,
                                 "emitted": [], "revision": 0, "claim": None})


def error_reply(code: str = "stale_claim") -> bytes:
    return canonical_json_bytes({"v": 1, "error": {"code": code, "detail": {}}})


def static_input() -> dict[str, Any]:
    return {"text": "hello", "key": "slot:model:main", "args": {}, "pin_id": EFFECT,
            "contract": {"contract_version": "static-model-v1", "handler_digest": "a" * 64}}


def digest_json(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


class FakeDriverConnection(boundary.FakeConnection):
    def __init__(self, *, reader: bool = False) -> None:
        super().__init__(login=READER if reader else LOGIN,
                         group="v29_readonly" if reader else "v29_runtime",
                         reply=claim_reply())
        self.reader = reader
        self.kind = "model_call"
        self.ready = True
        self.recovery_rows: list[Any] = []
        self.target_rows: list[Any] | None = None
        self.reply = claim_reply()
        self.extra_target_check: Any = None
        self.after_advance: Any = None
        self.last_outcome: dict[str, Any] | None = None
        self.apply_outcome_on_error = False
        self.handler = self._handle

    def finish_effect_row(self) -> tuple[Any, ...]:
        outcome = self.last_outcome
        effect_input = static_input()
        if outcome is None:
            return (EFFECT, RUN, FIBER, EPISODE, self.kind, "claimed", effect_input,
                    digest_json(effect_input), None, None, 1, 1, LOGIN, False, False, LOGIN,
                    "running", {"v": 1, "step": 1, "phase": "model", "batch": [], "final": False},
                    5, None, False, FIBER, EPISODE)
        status = {"success": "succeeded", "failure": "failed", "unknown": "unknown"}[outcome["class"]]
        return (EFFECT, RUN, FIBER, EPISODE, self.kind, status, effect_input, digest_json(effect_input),
                outcome, digest_json(outcome), 1, 1, None, True, True, LOGIN,
                "running", {"v": 1, "step": 1, "phase": "model", "batch": [], "final": False},
                5, None, False, FIBER, EPISODE)

    def finish_pin_rows(self) -> list[tuple[Any, ...]]:
        effect_input = static_input()
        key = effect_input["key"]
        version = effect_input["contract"]["contract_version"]
        descriptor_digest = "b" * 64
        view = {"contribution_id": CONTRIBUTION, "provider_fiber_id": PROVIDER_FIBER,
                "provider_episode_id": PROVIDER_EPISODE, "provider_epoch": 1,
                "descriptor_digest": descriptor_digest, "contract_version": version}
        descriptor = {"capability": "model_call"}
        return [(EFFECT, key, RUN, CONTRIBUTION, PROVIDER_FIBER, PROVIDER_EPISODE, 1,
                 digest_json(version), descriptor, True, version, True, 1, {key: view},
                 PROVIDER_FIBER, PROVIDER_EPISODE, descriptor)]

    def _handle(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        if sql == boundary.WRITER_IDENTITY_PROBE_SQL:
            return [self.identity_row], 25
        if sql == boundary.WRITER_MEMBERSHIP_PROBE_SQL:
            return list(self.membership_rows), 25
        if sql == DRIVER_AUTHORITY_PROBE_SQL:
            return [(m, f"v29_cordis.{m}(uuid, bytea)", True, True, "v29_cordis_executor", True)
                    for m in ("advance", "advance_v2")], 25
        if sql == OBSERVER_AUTHORITY_PROBE_SQL:
            return [(s, t, True) for s, t in (("v29_cordis", "session_bindings"), ("v29_cordis", "runs"),
                    ("v29_cordis", "effects"), ("v29_exec", "external_obligations"),
                    ("v29_exec", "settle_receipts"))], 25
        if sql == "SELECT has_table_privilege(session_user, %s, 'SELECT')":
            return [(True,)], 16
        if sql == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY":
            return [], 0
        if sql == DRIVER_READY_SQL:
            return ([(EFFECT, self.kind, static_input(), {"text": "run"}, None)] if self.ready else []), 25
        if sql == DRIVER_RECOVERY_SQL:
            return list(self.recovery_rows), 25
        if sql == DRIVER_HISTORY_SQL:
            return [], 25
        if sql == CLAIM_LOCK_SQL:
            return [("",)], 25
        if sql == DRIVER_TARGET_SQL:
            rows = self.target_rows
            if rows is None:
                rows = [(EFFECT, self.kind, static_input())]
            return list(rows), 25
        if sql == DRIVER_FINISH_TARGET_SQL:
            return [(EFFECT, self.kind)], 25
        if sql == DRIVER_FINISH_EFFECT_SQL:
            return [self.finish_effect_row()], 25
        if sql == DRIVER_FINISH_SUCCESSORS_SQL:
            return [], 25
        if sql == DRIVER_FINISH_PINS_SQL:
            return self.finish_pin_rows(), 25
        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)":
            if self.after_advance is not None:
                self.after_advance()
            if params is not None and len(params) == 2:
                try:
                    candidate = parse_canonical_json(bytes(params[1]))
                    reply_value = parse_canonical_json(self.reply)
                    self.last_outcome = (candidate if self.apply_outcome_on_error
                                         or reply_value.get("disposition") in {"committed", "replay"} else None)
                except Exception:
                    self.last_outcome = None
            return [(memoryview(self.reply),)], 17
        raise AssertionError(f"unexpected SQL {sql}")


def static_port(*, legacy: bool = False) -> tuple[SqlCordisDriverPort, FakeDriverConnection, FakeDriverConnection]:
    writer, reader = FakeDriverConnection(), FakeDriverConnection(reader=True)
    port = SqlCordisDriverPort(writer, reader, legacy_finish=legacy)
    for conn in (writer, reader):
        conn.execute_log.clear()
        conn.commit_count = conn.rollback_count = 0
    return port, writer, reader


def static_wire_and_authority() -> None:
    for value in (None, {}, {"run_id": RUN, "allow_dispatch": True}, {"run_id": RUN.upper()},
                  {"run_id": 1}, {"run_id": RUN, "effect_id": EFFECT}):
        port, writer, reader = static_port()
        expect("invalid_request", lambda value=value: port.prepare(value), "closed prepare input")
        check(not writer.execute_log and not reader.execute_log, "invalid prepare performs zero SQL")
    port, writer, reader = static_port()
    writer.membership_rows = [("v29_loader_admin",)]
    expect("authority_unavailable", lambda: SqlCordisDriverPort(writer, reader), "writer role gap")
    port, writer, reader = static_port()
    reader.membership_rows = [("v29_readonly",), ("v29_runtime",)]
    expect("authority_unavailable", lambda: SqlCordisDriverPort(writer, reader), "observer writer role gap")
    port, writer, reader = static_port()
    expect("authority_unavailable", lambda: SqlCordisDriverPort(writer, writer), "observer is not independent")


def static_prepare() -> None:
    port, writer, reader = static_port()
    result = port.prepare({"run_id": RUN})
    handle = result["handle"]
    check(result["disposition"] == "prepared" and isinstance(handle, PreparedDriverHandle), "fresh prepared")
    check(not hasattr(port, "refresh") and not hasattr(port, "step") and not hasattr(port, "settle"),
          "bridge exposes no sixth refresh or worker methods")
    check(type(result["dispatch"]) is GatewayDispatch and result["dispatch"].run_id == RUN
          and result["dispatch"].effect_id == EFFECT, "typed dispatch carries fixed DB values")
    check(handle.step.token == {"attempt": 1, "fence": 1, "owner": LOGIN}, "SQL token not local claim_owner")
    check(writer.commit_count == 1 and reader.rollback_count == 1, "claim commit and single observer snapshot ended")
    check(writer.get_transaction_status() == reader.get_transaction_status() == 0, "claim leaves both IDLE")
    check(any(sql == CLAIM_LOCK_SQL for sql, _ in writer.execute_log), "claim takes advance advisory lock")
    check(any(sql == DRIVER_TARGET_SQL for sql, _ in writer.execute_log), "locked visibility recheck")
    expect("unsupported", lambda: port.finish({"handle": handle, "result": ExecutionResult("send_uncertain")}),
           "legacy finish refused by default")
    port, writer, reader = static_port(legacy=True)
    handle = port.prepare({"run_id": RUN})["handle"]
    forged = copy.copy(handle)
    expect("invalid_handle", lambda: port.finish({"handle": forged, "result": ExecutionResult("send_uncertain")}),
           "copied handle is foreign")
    foreign_port, _fw, _fr = static_port(legacy=True)
    expect("invalid_handle", lambda: foreign_port.finish({"handle": handle, "result": ExecutionResult("send_uncertain")}),
           "another bridge instance cannot consume handle")
    expect("invalid_handle", lambda: port.finish({"handle": PreparedDriverHandle(port, handle._owner_thread,
           handle._secret, RUN, EFFECT, "model_call", handle.token, handle.step),
           "result": ExecutionResult("send_uncertain")}), "constructed handle is unregistered")
    thread_errors: list[str] = []
    def foreign_thread() -> None:
        try:
            port.prepare({"run_id": RUN})
        except PortError as exc:
            thread_errors.append(exc.code)
    thread = threading.Thread(target=foreign_thread)
    thread.start(); thread.join()
    check(thread_errors == ["invalid_handle"], "owner thread bound")

    port, writer, _reader = static_port()
    _reader.ready = False
    check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "missing/no-ready is no_work")
    port, writer, _reader = static_port()
    writer.reply = canonical_json_bytes({"v": 1, "disposition": "deferred", "effect_id": EFFECT,
                                        "emitted": [], "revision": 0, "claim": None})
    check(port.prepare({"run_id": RUN}) == {"disposition": "deferred"}, "SQL deferred has no handle")
    check(writer.commit_count == 1, "deferred domain reply commits")
    port, writer, _reader = static_port()
    writer.reply = error_reply("already_terminal")
    check(port.prepare({"run_id": RUN}) == {"disposition": "refused", "code": "already_terminal"},
          "SQL domain refusal has no handle")
    check(writer.commit_count == 1, "domain refusal commits its receipt")

    bad_replies = [
        b'{"v":1,"disposition":"claimed"}',
        canonical_json_bytes({"v": True, "disposition": "claimed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "input": {},
                              "claim": {"attempt": 1, "fence": 1, "owner": LOGIN}}),
        claim_reply(owner="not-the-login"), claim_reply(effect=OTHER_RUN),
        canonical_json_bytes({"v": 1, "disposition": "claimed", "effect_id": EFFECT, "emitted": [EFFECT],
                              "revision": 0, "input": {}, "claim": {"attempt": True, "fence": 1, "owner": LOGIN}}),
    ]
    for reply in bad_replies:
        port, writer, _reader = static_port()
        writer.reply = reply
        expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "invalid claim reply precommit")
        check(writer.commit_count == 0 and writer.rollback_count >= 1, "invalid claim never commits")
        check(writer.get_transaction_status() == 0, "invalid claim rolls back IDLE")
    port, writer, _reader = static_port()
    writer.target_rows = []
    check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "claim race recheck returns no_work")
    check(writer.commit_count == 0 and writer.get_transaction_status() == 0, "claim race rolls back lock-only transaction")
    port, writer, _reader = static_port()
    writer.target_rows = [(EFFECT, "model_call", {"text": "drifted"})]
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "stale input/fence drift recheck")
    check(writer.commit_count == 0, "drift never commits")
    port, writer, _reader = static_port()
    writer.reply = claim_reply(execution=True)
    expect("unsupported", lambda: port.prepare({"run_id": RUN}), "unsupported execution descriptor")
    check(writer.commit_count == 0, "unsupported execution rolls back claim")


def static_busy_and_bad_rows() -> None:
    for which in ("writer", "reader"):
        port, writer, reader = static_port()
        conn = writer if which == "writer" else reader
        conn._status = 2
        before = (writer.rollback_count, reader.rollback_count)
        expect("connection_not_idle", lambda: port.prepare({"run_id": RUN}), f"busy {which}")
        check((writer.rollback_count, reader.rollback_count) == before and conn._status == 2,
              f"busy {which} transaction is not taken over")
    for rows in ([], [(EFFECT, "model_call", {}, {}, None), (OTHER_RUN, "tool_call", {}, {}, None)]):
        port, _writer, reader = static_port()
        original = reader.handler
        reader.handler = lambda sql, params, rows=rows: (list(rows), 25) if sql == DRIVER_READY_SQL else original(sql, params)
        if rows:
            expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "ambiguous ready read")
        else:
            check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "empty ready read is no_work")
    port, writer, _reader = static_port()
    original = writer.handler
    writer.handler = lambda sql, params: ([], 25) if sql == CLAIM_LOCK_SQL else original(sql, params)
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "advisory lock reply shape")
    check(writer.commit_count == 0 and writer.get_transaction_status() == 0, "bad lock rolls back")


def static_commit_unknown() -> None:
    for operation in ("claim", "settle"):
        port, writer, _reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        result = ExecutionResult("responded_ok", value={"text": "done", "tool_calls": [],
                                  "interaction": None, "final": True, "usage": None})
        if operation == "settle":
            writer.reply = settle_reply()
        writer.commit_error = boundary.FakeDbError(pgcode="08006")
        expect("commit_unknown", lambda: port.finish({"handle": prepared["handle"], "result": result})
               if operation == "settle" else port.prepare({"run_id": RUN}), f"{operation} ACK loss")
        check(not port.connection_usable and writer.commit_count == 2, f"{operation} unknown discards writer")
        expect("authority_unavailable", lambda: port.prepare({"run_id": RUN}), f"{operation} run quarantined")
    # Definite server rejection is db_failure, not commit_unknown.
    port, writer, _reader = static_port()
    writer.commit_error = boundary.FakeDbError(pgcode="42501")
    writer.commit_error_status = 0
    writer.commit_error_closed = 0
    expect("db_failure", lambda: port.prepare({"run_id": RUN}), "definite commit rejection")


def static_projection_only() -> None:
    recovery = [(EFFECT, "model_call", 1, 1, LOGIN, "execution-1", RUN, EFFECT)]
    port, writer, reader = static_port(legacy=True)
    reader.recovery_rows = recovery
    result = port.prepare({"run_id": RUN})
    check(result["disposition"] == "projection_only" and type(result["recovery"]) is ProjectionRecovery,
          "durable receipt candidate is projection-only")
    check("handle" not in result and "dispatch" not in result
          and not hasattr(result["recovery"], "input") and not hasattr(result["recovery"], "context"),
          "recovery exposes no dispatch capability or context")
    check(writer.commit_count == 0 and not writer.execute_log, "recovery has zero writer settle/send")
    check(reader.rollback_count == 1, "recovery observation ended")
    port, writer, _reader = static_port()
    _reader.recovery_rows = recovery + [(OTHER_RUN, "tool_call", 2, 2, LOGIN, "execution-2", OTHER_RUN, OTHER_RUN)]
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "ambiguous receipt facts fail closed")
    port, _writer, reader = static_port()
    reader.recovery_rows = [(EFFECT, "model_call", 1, 1, LOGIN, "execution-1", OTHER_RUN, EFFECT)]
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "foreign obligation binding fails closed")


def static_finish_mappings() -> None:
    model_success = ExecutionResult("responded_ok", value={"text": "done", "tool_calls": [],
                                   "interaction": None, "final": True, "usage": None})
    model_error = ExecutionResult("responded_error", error={"code": "provider_unavailable"})
    uncertain = ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "lost"})
    for result, klass in ((model_success, "success"), (model_error, "failure"), (uncertain, "unknown")):
        port, writer, _reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = settle_reply()
        settled = port.finish({"handle": prepared["handle"], "result": result})
        check(settled["disposition"] == "settled" and settled["receipt"]["disposition"] == "committed",
              f"{result.disposition} settles only after commit")
        envelope = next(params[1] for sql, params in reversed(writer.execute_log)
                        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)")
        parsed = parse_canonical_json(envelope)
        check(parsed["class"] == klass and parsed["claim"] == prepared["handle"].token,
              f"strict {result.disposition} -> {klass}")
        check(writer.commit_count == 2 and writer.get_transaction_status() == 0, "finish committed IDLE")
        expect("invalid_handle", lambda: port.finish({"handle": prepared["handle"], "result": result}),
               "handle is one use")

    port, writer, _reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    before = len(writer.execute_log)
    result = port.finish({"handle": prepared["handle"], "result": ExecutionResult("known_not_sent")})
    check(result == {"disposition": "unsupported"} and writer.commit_count == 1,
          "known_not_sent is unsupported with zero settle")
    check(len(writer.execute_log) == before, "known_not_sent performs zero writer SQL")
    expect("invalid_handle", lambda: port.finish({"handle": prepared["handle"],
           "result": ExecutionResult("responded_ok", value=model_success.value)}), "known_not_sent cannot reuse handle")

    bad_results = [
        {"disposition": "responded_ok", "value": model_success.value},
        ExecutionResult("responded_ok", value={}),
        ExecutionResult("responded_ok", value=[]),
        ExecutionResult("responded_error"),
        ExecutionResult("send_uncertain", value={"text": "fabricated"}),
        ExecutionResult("known_not_sent", value={}),
    ]
    for bad in bad_results:
        port, writer, _reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        count = writer.commit_count
        expect("invalid_request", lambda bad=bad: port.finish({"handle": prepared["handle"], "result": bad}),
               "typed result shape is closed")
        check(writer.commit_count == count, "bad result never settles")
        expect("invalid_handle", lambda bad=bad: port.finish({"handle": prepared["handle"], "result": bad}),
               "invalid result still consumes handle")

    port, _writer, _reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    handle = prepared["handle"]
    tampered = PreparedDriverHandle(handle._bridge, handle._owner_thread, handle._secret, RUN, EFFECT,
                                    "model_call", dict(handle.token, fence=2), handle.step)
    expect("invalid_handle", lambda: port.finish({"handle": tampered, "result": model_success}), "token drift handle")
    # Tool status/disposition agreement is checked before the worker helper.
    port, writer, reader = static_port(legacy=True)
    writer.kind = reader.kind = "tool_call"
    prepared = port.prepare({"run_id": RUN})
    expect("invalid_request", lambda: port.finish({"handle": prepared["handle"],
           "result": ExecutionResult("responded_ok", value={"status": "error", "output": {}})}),
           "tool responded_ok requires status ok")
    port, writer, reader = static_port(legacy=True)
    writer.kind = reader.kind = "tool_call"
    prepared = port.prepare({"run_id": RUN})
    writer.reply = settle_reply()
    check(port.finish({"handle": prepared["handle"], "result": ExecutionResult(
        "responded_error", value={"status": "error", "output": {"error": {"code": "tool_failed"}}, "usage": None})})
        ["disposition"] == "settled", "tool responded_error maps to failure")
    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    expect("invalid_request", lambda: port.finish({"handle": prepared["handle"],
           "result": ExecutionResult("responded_ok", value={"status": "ok"})}), "model shape not tool shape")


def static_finish_rollback_and_permissions() -> None:
    good = ExecutionResult("responded_ok", value={"text": "done", "tool_calls": [],
                          "interaction": None, "final": True, "usage": None})
    for reply in (b'{"v":1,"disposition":"deferred","effect_id":"' + EFFECT.encode() + b'","emitted":[],"revision":0,"claim":null}',
                  settle_reply(effect=OTHER_RUN), error_reply("not_a_real_code")):
        port, writer, _reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = reply
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": good}),
               "invalid settle reply")
        check(writer.commit_count == 1 and writer.get_transaction_status() == 0,
              "invalid settle rolls back before commit")
    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    writer.reply = error_reply("receipt_conflict")
    check(port.finish({"handle": prepared["handle"], "result": good}) ==
          {"disposition": "refused", "code": "receipt_conflict"}, "settle domain refusal")
    check(writer.commit_count == 2, "settle refusal receipt committed")
    port, writer, _reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    old_handler = writer.handler
    writer.handler = lambda sql, params: (_ for _ in ()).throw(boundary.FakeDbError(pgcode="42501")) \
        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)" else old_handler(sql, params)
    expect("authority_unavailable", lambda: port.finish({"handle": prepared["handle"], "result": good}),
           "writer permission gap")
    check(writer.get_transaction_status() == 0, "permission gap rollback IDLE")
    port, _writer, reader = static_port()
    reader.probe_faults[DRIVER_READY_SQL] = boundary.FakeDbError(pgcode="42501")
    # Reconstruct to execute the observer probe with the fault in place.
    port = SqlCordisDriverPort(_writer, reader)
    expect("authority_unavailable", lambda: port.prepare({"run_id": RUN}), "observer permission gap never becomes fresh")


def open_world() -> Any:
    world = gc08.open_world()
    reader_handle = fx.open_login(world.cluster, "v29_readonly")
    world.reader = reader_handle.connection
    world.reader_login = reader_handle.login
    return world


def close_world(world: Any) -> None:
    world.reader.close()
    gc08.close_world(world)


def new_port(world: Any, connection: Any | None = None, *, legacy: bool = False) -> SqlCordisDriverPort:
    return SqlCordisDriverPort(connection or world.runtime, world.reader, legacy_finish=legacy)


def start(world: Any) -> tuple[str, SessionAPI]:
    api = SessionAPI(SqlSessionPort(world.runtime))
    started = api.start(principal=world.runtime_login,
                        client_session_key="m2d-" + uuid.uuid4().hex,
                        request_key="m2d-start-" + uuid.uuid4().hex,
                        input={"text": "M2-D héllo \\ snowman ☃"}, budget={"steps": 6},
                        catalog={"owner_fiber_id": world.runner_fiber})
    live(started["ok"] and started["disposition"] == "committed", "production SessionAPI starts real run")
    return str(started["run_id"]), api


def model_result(*, tool: bool = False) -> dict[str, Any]:
    return {"text": "use tool" if tool else "done",
            "tool_calls": [{"call_id": "m2d-call", "key": "slot:tools:main", "args": {"n": 1}}] if tool else [],
            "interaction": None, "final": not tool, "usage": None}


def fake_gateway(world: Any, run_id: str, prepared: Mapping[str, Any], *, tool: bool = False,
                 tool_error: bool = False) -> ExecutionResult:
    calls = []
    def callback(dispatch: GatewayDispatch, context: Mapping[str, Any]) -> dict[str, Any]:
        # Independent observer proves both injected connections are IDLE while
        # application/provider callback code runs (there is no real provider).
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT state FROM pg_stat_activity WHERE pid IN (%s,%s) ORDER BY pid",
                           (world.runtime.info.backend_pid, world.reader.info.backend_pid))
            states = [row[0] for row in cursor.fetchall()]
        world.bootstrap.rollback()
        calls.append((dispatch, states))
        live(states == ["idle", "idle"], "writer/observer IDLE during fake provider callback")
        if tool:
            return ({"status": "error", "output": {"error": {"code": "tool_failed"}}, "usage": None}
                    if tool_error else {"status": "ok", "output": {"value": 42}, "usage": None})
        return model_result(tool=True)
    gateway = FakeProviderGateway(model_handler=callback, tool_handlers={"slot:tools:main": callback})
    owner = gateway.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    result = gateway.send(owner, prepared["dispatch"])
    live(len(calls) == 1, "exactly one fake gateway call")
    return result


def finish(world: Any, port: SqlCordisDriverPort, prepared: Mapping[str, Any], result: ExecutionResult,
           expected: str = "settled") -> Mapping[str, Any]:
    receipt = port.finish({"handle": prepared["handle"], "result": result})
    live(receipt["disposition"] == expected, f"finish {result.disposition} -> {expected}")
    return receipt


def row(world: Any, sql: str, params: tuple[Any, ...]) -> Any:
    with world.bootstrap.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()
    world.bootstrap.rollback()
    return value


def effect(world: Any, effect_id: str) -> tuple[Any, ...]:
    value = row(world, "SELECT status, attempt, fence, claim_owner, outcome, settled_at IS NOT NULL "
                        "FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    live(value is not None, "real effect exists")
    return value


def live_model_tool_success() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        port = new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        live(prepared["disposition"] == "prepared" and prepared["dispatch"].kind == "model_call",
             "real SessionAPI model claim")
        result = fake_gateway(world, run_id, prepared)
        finish(world, port, prepared, result)
        live(effect(world, prepared["handle"].effect_id)[0] == "succeeded", "model success persisted")
        # Legacy finish never refreshes.  The frozen projector/owner is not
        # replaced; refresh is explicitly outside this Protocol.
        CordisSqlDriver(world.runtime, world.reader).refresh(run_id)
        tool = port.prepare({"run_id": run_id})
        live(tool["disposition"] == "prepared" and tool["dispatch"].kind == "tool_call",
             "real frozen model success emits tool successor")
        tool_result = fake_gateway(world, run_id, tool, tool=True)
        finish(world, port, tool, tool_result)
        live(effect(world, tool["handle"].effect_id)[0] == "succeeded", "tool success persisted")
        live(row(world, "SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))[0]
             == "running", "tool finish preserves running until a later model successor")
        live(world.runtime.info.transaction_status == 0 and world.reader.info.transaction_status == 0,
             "live chain leaves writer/observer IDLE")
    finally:
        close_world(world)


def live_tool_error() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        port = new_port(world, legacy=True)
        model = port.prepare({"run_id": run_id})
        finish(world, port, model, fake_gateway(world, run_id, model))
        CordisSqlDriver(world.runtime, world.reader).refresh(run_id)
        tool = port.prepare({"run_id": run_id})
        live(tool["disposition"] == "prepared" and tool["dispatch"].kind == "tool_call", "tool error fixture claims tool")
        result = fake_gateway(world, run_id, tool, tool=True, tool_error=True)
        live(result.disposition == "responded_error", "fake tool returns typed error")
        finish(world, port, tool, result)
        live(effect(world, tool["handle"].effect_id)[0] == "failed", "tool error persists failure not success")
    finally:
        close_world(world)


def live_error_and_unknown() -> None:
    for mode in ("error", "unknown", "not_sent"):
        world = open_world()
        try:
            run_id, _api = start(world)
            port = new_port(world, legacy=True)
            prepared = port.prepare({"run_id": run_id})
            if mode == "error":
                result = ExecutionResult("responded_error", error={"code": "provider_unavailable"})
                finish(world, port, prepared, result)
                live(effect(world, prepared["handle"].effect_id)[0] == "failed", "responded_error persists failure")
            elif mode == "unknown":
                result = ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "lost"})
                finish(world, port, prepared, result)
                live(effect(world, prepared["handle"].effect_id)[0] == "unknown", "send_uncertain persists unknown")
            else:
                finish(world, port, prepared, ExecutionResult("known_not_sent"), "unsupported")
                state = effect(world, prepared["handle"].effect_id)
                live(state[0] == "claimed" and state[5] is False, "known_not_sent stays claimed with zero settle")
                live(port.prepare({"run_id": run_id}) == {"disposition": "no_work"}, "no automatic reclaim")
        finally:
            close_world(world)


def live_refused_claim() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        # Fixture-only construction of an already-unknown barrier lets the real
        # frozen claim guard refuse the still-ready model effect. The adapter
        # performs the only claim and commits SQL's domain receipt; it does not
        # dispatch or rewrite the unknown effect.
        import hashlib
        unknown_id = str(uuid.uuid4())
        outcome = {"v": 1, "class": "unknown", "body": {"kind": "barrier"}}
        with world.bootstrap.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_cordis.effects "
                "(effect_id,fiber_id,episode_id,run_id,kind,status,input,input_digest,request_actor,"
                " attempt,fence,outcome,outcome_digest,settled_at) "
                "SELECT %s::uuid,fiber_id,episode_id,run_id,'barrier','unknown','{}'::jsonb,%s,'m2d-fixture',"
                "1,1,%s::jsonb,%s,now() FROM v29_cordis.effects "
                "WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'",
                (unknown_id, hashlib.sha256(b"{}").hexdigest(), __import__("json").dumps(outcome),
                 hashlib.sha256(canonical_json_bytes(outcome)).hexdigest(), run_id))
        world.bootstrap.commit()
        result = new_port(world, legacy=True).prepare({"run_id": run_id})
        live(result == {"disposition": "refused", "code": "blocked_unknown"},
             "real SQL claim domain refusal has no handle")
        live("handle" not in result and "dispatch" not in result, "refused claim has zero dispatch capability")
        live(effect(world, row(world, "SELECT effect_id::text FROM v29_cordis.effects "
                                   "WHERE run_id=%s::uuid AND kind='model_call'", (run_id,))[0])[0] == "ready",
             "refused claim does not fabricate settlement")
    finally:
        close_world(world)


def live_foreign_cancel_terminal() -> None:
    world = open_world()
    try:
        run_id, api = start(world)
        port = new_port(world, legacy=True)
        live(port.prepare({"run_id": OTHER_RUN}) == {"disposition": "no_work"}, "foreign run zero dispatch")
        # Same database, a different authenticated runtime LOGIN cannot claim
        # the first login's current binding.
        other = fx.open_login(world.cluster, "v29_runtime")
        try:
            other_port = SqlCordisDriverPort(other.connection, world.reader)
            live(other_port.prepare({"run_id": run_id}) == {"disposition": "no_work"},
                 "foreign login zero dispatch")
        finally:
            other.connection.close()
        session_id = row(world, "SELECT session_id::text FROM v29_cordis.session_bindings "
                                 "WHERE current_run_id=%s::uuid", (run_id,))[0]
        cancelled = api.cancel(session_id=session_id, expected_run_id=run_id,
                               expected_generation=1, request_key="m2d-cancel-" + uuid.uuid4().hex)
        live(cancelled["ok"], "real cancel commits")
        live(port.prepare({"run_id": run_id}) == {"disposition": "no_work"}, "cancelled run zero dispatch")
        run2, _api = start(world)
        prepared = port.prepare({"run_id": run2})
        result = ExecutionResult("send_uncertain", cleanup="unknown")
        finish(world, port, prepared, result)
        CordisSqlDriver(world.runtime, world.reader).refresh(run2)
        live(port.prepare({"run_id": run2}) == {"disposition": "no_work"}, "terminal unknown run zero dispatch")
    finally:
        close_world(world)


def live_competition() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        other = fx.open_login(world.cluster, "v29_runtime")
        # Competing bridges must share the same authenticated writer session;
        # otherwise the second is correctly foreign.  Use two independent
        # connections logged in as the same test login through the fixture.
        second = world.cluster.connect(login=world.runtime_login)
        second_reader = world.cluster.connect(login=world.reader_login)
        barrier = threading.Barrier(2)
        outputs: list[Any] = []
        errors: list[BaseException] = []
        # Each bridge binds to its creating thread, so run each complete
        # prepare/finish lane in its own thread and coordinate at the SQL lock.
        def lane(conn: Any, reader: Any) -> None:
            try:
                port = SqlCordisDriverPort(conn, reader, legacy_finish=True)
                barrier.wait(timeout=10)
                result = port.prepare({"run_id": run_id})
                outputs.append(result["disposition"])
                if result["disposition"] == "prepared":
                    port.finish({"handle": result["handle"], "result": ExecutionResult("known_not_sent")})
            except BaseException as exc:
                errors.append(exc)
        threads = [threading.Thread(target=lane, args=(world.runtime, world.reader)),
                   threading.Thread(target=lane, args=(second, second_reader))]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=30)
        live(not errors and sorted(outputs) == ["no_work", "prepared"],
             f"competing drivers produce one fresh handle: {outputs} {errors}")
        live(new_port(world).prepare({"run_id": run_id}) == {"disposition": "no_work"},
             "expired claimed effect is not automatically reclaimed")
        second.close(); second_reader.close(); other.connection.close()
    finally:
        close_world(world)


def live_projection_recovery() -> None:
    for mode in ("valid", "refused", "missing"):
        world = open_world()
        try:
            if mode == "missing":
                run_id, _api = start(world)
                port = new_port(world, legacy=True)
                prepared = port.prepare({"run_id": run_id})
                finish(world, port, prepared, ExecutionResult("known_not_sent"), "unsupported")
                recovery = new_port(world).prepare({"run_id": run_id})
                live(recovery == {"disposition": "no_work"}, "claimed without durable receipt never dispatches")
                continue
            run_id, _driver, step = gc08.claim_tool_step(world)
            effect_before = gc08.effect_row(world.bootstrap, step.effect_id)
            if mode == "valid":
                gc08.seed_v25_settlement(world, effect_before, "responded_ok",
                                         include_tool_record=True,
                                         record_body={"kind": "tool_call", "result": {
                                             "status": "ok", "output": {"value": 42}, "usage": None}})
            else:
                gc08.seed_v25_settlement(world, effect_before, "responded_ok",
                                         input_digest="b" * 64)
            port = new_port(world, legacy=True)
            gateway = FakeProviderGateway()
            prepared = port.prepare({"run_id": run_id})
            live(prepared["disposition"] == "projection_only" and type(prepared["recovery"]) is ProjectionRecovery,
                 f"{mode} durable settle candidate has projection-only handoff")
            live("dispatch" not in prepared and "handle" not in prepared and gateway.send_count == 0,
                 f"{mode} recovery performs zero gateway dispatch")
            projector = SettlementProjectionWriter(CordisSqlDriver(world.runtime, world.reader))
            projected = projector.project_effect(run_id, prepared["recovery"].effect_id,
                                                  dict(prepared["recovery"].token))
            if mode == "valid":
                live(projected.disposition == "committed", "GC-08 valid sample projects through existing writer")
                live(effect(world, step.effect_id)[0] == "succeeded", "valid projection persists real terminal effect")
            else:
                live(projected.disposition == "refused", "GC-08 mismatched sample refuses")
                live(effect(world, step.effect_id)[0] == "claimed", "refused projection leaves claim unchanged")
            live(gateway.send_count == 0, "GC-08 projection lane has zero fake gateway calls")
            expect("invalid_handle", lambda: port.finish({"handle": prepared["recovery"],
                   "result": ExecutionResult("send_uncertain")}), "recovery reference cannot legacy finish")
        finally:
            close_world(world)


def live_ready_obligation() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        ready = row(world, "SELECT effect_id::text, run_id::text, episode_id::text, fiber_id::text, kind, "
                             "input, input_digest FROM v29_cordis.effects WHERE run_id=%s::uuid "
                             "AND kind='model_call' AND status='ready'", (run_id,))
        facts = {"effect_id": ready[0], "run_id": ready[1], "episode_id": ready[2],
                 "fiber_id": ready[3], "kind": ready[4], "input": ready[5], "input_digest": ready[6]}
        gc08.seed_v25_settlement(world, facts, "responded_ok")
        gateway = FakeProviderGateway()
        result = new_port(world, legacy=True).prepare({"run_id": run_id})
        live(result == {"disposition": "no_work"}, "ready effect with existing obligation is never redispatched")
        live(gateway.send_count == 0, "obligation-ready path has zero fake gateway calls")
    finally:
        close_world(world)


def live_ambiguous_and_permissions() -> None:
    world = open_world()
    try:
        run_id, _driver, step = gc08.claim_tool_step(world)
        facts = gc08.effect_row(world.bootstrap, step.effect_id)
        gc08.seed_v25_settlement(world, facts, "responded_ok")
        # A second obligation for the same effect is genuinely ambiguous.
        gc08.seed_v25_settlement(world, facts, "responded_ok", execution_suffix="ambiguous")
        port = new_port(world)
        expect("invalid_reply", lambda: port.prepare({"run_id": run_id}), "ambiguous durable facts fail closed")
        # Missing observer ACL is not repaired and never degrades to fresh.
        observer = fx.open_login(world.cluster, "v29_operator")
        try:
            expect("authority_unavailable", lambda: SqlCordisDriverPort(world.runtime, observer.connection),
                   "operator observer profile rejected")
        finally:
            observer.connection.close()
    finally:
        close_world(world)


def live_g4_negative() -> None:
    cluster = gc08.migrations.ScratchCluster.create(str(uuid.uuid4()), "m2d-g4-negative")
    try:
        bootstrap = cluster.connect()
        registry = gc08.migrations._load_step_registry(profile="g4")
        gc08.migrations._apply_registered_steps(bootstrap, registry)
        runtime = fx.open_login(cluster, "v29_runtime")
        reader = fx.open_login(cluster, "v29_readonly")
        try:
            expect("authority_unavailable", lambda: SqlCordisDriverPort(runtime.connection, reader.connection),
                   "g4 without migration 12 has no fallback")
        finally:
            runtime.connection.close(); reader.connection.close(); bootstrap.close()
    finally:
        cluster.destroy()
        live(gc08.migrations._cleanup_proof_ok(cluster.cleanup_proof), "g4 negative scratch cleanup complete")


def run_static() -> None:
    static_wire_and_authority()
    static_prepare()
    static_busy_and_bad_rows()
    static_commit_unknown()
    static_projection_only()
    static_finish_mappings()
    static_finish_rollback_and_permissions()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run_static()
    if args.live:
        live_model_tool_success()
        live_tool_error()
        live_error_and_unknown()
        live_refused_claim()
        live_foreign_cancel_terminal()
        live_competition()
        live_projection_recovery()
        live_ready_obligation()
        live_ambiguous_and_permissions()
        live_g4_negative()
    print(f"PASS static_cases={STATIC_CASES - LIVE_CASES} live_cases={LIVE_CASES} mode={'live' if args.live else 'static'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL static_cases={STATIC_CASES - LIVE_CASES} live_cases={LIVE_CASES}: {type(exc).__name__}: {exc}")
        raise
