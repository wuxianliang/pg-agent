#!/usr/bin/env python3
"""V29 M2-D static/live gate: real claim, projection handoff, typed finish.

No provider/network is used. Live setup uses disposable scratch migrations and
fixture LOGIN subjects. The driver itself never sends; the deterministic fake
gateway is invoked only by the test after a real durable claim has committed.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import threading
import time
import uuid
from dataclasses import FrozenInstanceError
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
import v29.migrations as migrations
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.cordis.sql_port_boundary import PortError, connection_is_open
from v29.runtime.cordis_sql_driver import (
    CLAIM_LOCK_SQL, DRIVER_AUTHORITY_PROBE_SQL, DRIVER_DATABASE_PROBE_SQL,
    DRIVER_FINISH_EFFECT_SQL, DRIVER_FINISH_OBLIGATION_CONFLICT_SQL,
    DRIVER_FINISH_PINS_SQL, DRIVER_FINISH_SUCCESSORS_SQL, DRIVER_FINISH_TARGET_SQL,
    DRIVER_HISTORY_SQL, DRIVER_OBLIGATION_CONFLICT_SQL, DRIVER_READY_SQL,
    DRIVER_RECOVERY_SQL, DRIVER_TARGET_SQL, DRIVER_WRITER_SELECT_PROBE_SQL,
    OBSERVER_AUTHORITY_PROBE_SQL, OBSERVER_DISALLOWED_PRIVILEGES,
    OBSERVER_TRANSACTION_BEGIN_SQL, OBSERVER_WRITE_AUTHORITY_PROBE_SQL,
    READ_ONLY_PROBE_SQL, READ_ONLY_TRANSACTION_SQL, CordisSqlDriver,
    PreparedDriverHandle, ProjectionRecovery, SqlCordisDriverPort,
)
from v29.runtime.gateway import ExecutionResult, FakeProviderGateway, GatewayDispatch
from v29.runtime.session import SessionAPI
from v29.runtime.sql_session_port import SqlSessionPort
from v29.runtime.settlement_projection import SettlementProjectionWriter

STATIC_CASES = 0
LIVE_CASES = 0
LIVE_ACTIVE = False
LAST_APPLIED = "unread"
LAST_CLEANUP = "unavailable"
LOGIN = "v29c_0123456789abcdef0123"
READER = "v29c_abcdef01234567890123"
RUN = "00000000-0000-4000-8000-0000000000d1"
EFFECT = "00000000-0000-4000-8000-0000000000d2"
OTHER_RUN = "00000000-0000-4000-8000-0000000000d3"
EPISODE = "00000000-0000-4000-8000-0000000000d4"
FIBER = "00000000-0000-4000-8000-0000000000d5"
OTHER_EPISODE = "00000000-0000-4000-8000-0000000000d6"
OTHER_FIBER = "00000000-0000-4000-8000-0000000000d7"
CONTRIBUTION = "00000000-0000-4000-8000-0000000000e3"
PROVIDER_FIBER = "00000000-0000-4000-8000-0000000000e4"
PROVIDER_EPISODE = "00000000-0000-4000-8000-0000000000e5"
MODEL_INPUT = {"text": "hello", "key": "slot:model:main", "args": {}, "pin_id": EFFECT, "flag": True}
MODEL_SUCCESS_VALUE = {"text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None}


def check(condition: bool, label: str) -> None:
    global STATIC_CASES, LIVE_CASES
    if LIVE_ACTIVE:
        LIVE_CASES += 1
    else:
        STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def live(condition: bool, label: str) -> None:
    check(condition, label)


def expect(code: str, fn: Any, label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: {exc.code} != {code}")
        return exc
    check(False, f"{label}: expected {code}")
    raise AssertionError("unreachable")


def claim_reply(*, owner: str = LOGIN, effect: str = EFFECT, execution: bool = False,
                disposition: str = "claimed") -> bytes:
    value: dict[str, Any] = {
        "v": 1, "disposition": disposition, "effect_id": effect, "emitted": [],
        "revision": 0, "claim": {"attempt": 1, "fence": 1, "owner": owner},
        "input": static_input(),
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
        self.conflict_rows: list[Any] = []
        self.finish_conflict_rows: list[Any] = []
        self.target_rows: list[Any] | None = None
        self.finish_target_rows: list[Any] | None = None
        self.history_rows: list[Any] | None = None
        self.reply = claim_reply()
        self.database_row = ("fake-db", 42001, "postmaster-start", False)
        self.observer_positive = True
        self.observer_write_negative = False
        self.writer_select_positive = True
        self.read_only = True
        self.read_committed = True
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
            return [(m, f"v29_cordis.{m}(uuid,bytea)", True, True, "v29_cordis_executor", True)
                    for m in ("advance", "advance_v2")], 25
        if sql == DRIVER_WRITER_SELECT_PROBE_SQL:
            tables = ("v29_cordis.effects", "v29_cordis.runs", "v29_cordis.session_bindings",
                      "v29_exec.external_obligations", "v29_exec.settle_receipts")
            return [(table, self.writer_select_positive) for table in tables], 25
        if sql == DRIVER_DATABASE_PROBE_SQL:
            return [self.database_row], 25
        if sql == OBSERVER_TRANSACTION_BEGIN_SQL or sql == READ_ONLY_TRANSACTION_SQL:
            return [], 0
        if sql == "SET TRANSACTION ISOLATION LEVEL READ COMMITTED":
            return [], 0
        if sql == READ_ONLY_PROBE_SQL:
            return [("on" if self.read_only else "off",)], 25
        if sql == "SHOW transaction_isolation":
            return [("read committed" if self.read_committed else "repeatable read",)], 25
        if sql == OBSERVER_AUTHORITY_PROBE_SQL:
            return [(s, t, self.observer_positive) for s, t in (
                ("v29_cordis", "effects"), ("v29_cordis", "runs"), ("v29_cordis", "session_bindings"),
                ("v29_exec", "external_obligations"), ("v29_exec", "settle_receipts"))], 25
        if sql == OBSERVER_WRITE_AUTHORITY_PROBE_SQL:
            return [(label, self.observer_write_negative) for label in OBSERVER_DISALLOWED_PRIVILEGES], 16
        if sql == DRIVER_OBLIGATION_CONFLICT_SQL:
            return list(self.conflict_rows), 25
        if sql == DRIVER_READY_SQL:
            return ([(EFFECT, self.kind, static_input(), {"text": "run"}, None)] if self.ready else []), 25
        if sql == DRIVER_RECOVERY_SQL:
            return list(self.recovery_rows), 25
        if sql == DRIVER_HISTORY_SQL:
            return ([] if self.history_rows is None else list(self.history_rows)), 25
        if sql == CLAIM_LOCK_SQL:
            return [("",)], 0
        if sql == DRIVER_TARGET_SQL:
            rows = self.target_rows
            if rows is None:
                rows = [(EFFECT, self.kind, static_input())]
            return list(rows), 25
        if sql == DRIVER_FINISH_OBLIGATION_CONFLICT_SQL:
            return list(self.finish_conflict_rows), 25
        if sql == DRIVER_FINISH_TARGET_SQL:
            rows = self.finish_target_rows
            if rows is None:
                rows = [(EFFECT, self.kind)]
            return list(rows), 25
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


def model_success() -> ExecutionResult:
    return ExecutionResult("responded_ok", value=copy.deepcopy(MODEL_SUCCESS_VALUE))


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

    mutations = (
        ("writer select gap", lambda w, r: setattr(w, "writer_select_positive", False)),
        ("observer select gap", lambda w, r: setattr(r, "observer_positive", False)),
        ("observer write privilege", lambda w, r: setattr(r, "observer_write_negative", True)),
        ("observer not read only", lambda w, r: setattr(r, "read_only", False)),
        ("different database", lambda w, r: setattr(r, "database_row", ("other-db", 42002, "postmaster-start", False))),
        ("different postmaster", lambda w, r: setattr(r, "database_row", ("fake-db", 42001, "other-postmaster", False))),
    )
    for label, mutate in mutations:
        writer, reader = FakeDriverConnection(), FakeDriverConnection(reader=True)
        mutate(writer, reader)
        expect("authority_unavailable", lambda w=writer, r=reader: SqlCordisDriverPort(w, r), label)

    # Constructor probe failure must finalize both owned transactions, not only
    # the connection whose probe raised.
    writer, reader = FakeDriverConnection(), FakeDriverConnection(reader=True)
    reader.probe_faults[OBSERVER_AUTHORITY_PROBE_SQL] = boundary.FakeDbError(pgcode="42501")
    expect("authority_unavailable", lambda: SqlCordisDriverPort(writer, reader),
           "observer constructor probe exception")
    check(writer.rollback_count == 1 and reader.rollback_count == 1,
          "observer probe failure finalizes writer and observer")
    check(writer.get_transaction_status() == 0 and reader.get_transaction_status() == 0,
          "constructor probe failure leaves both IDLE")

    # A first rollback failure must not prevent an independent cleanup attempt
    # on the other constructor connection.
    writer, reader = FakeDriverConnection(), FakeDriverConnection(reader=True)
    writer.rollback_error = boundary.FakeDbError("writer constructor rollback failed")
    expect("db_failure", lambda: SqlCordisDriverPort(writer, reader),
           "first constructor rollback failure is terminal")
    check(writer.rollback_count == 1 and reader.rollback_count == 1,
          "first rollback failure still attempts observer cleanup")
    check(writer.close_count == 1 and reader.close_count == 0,
          "failed constructor rollback retires only the affected writer")
    check(reader.get_transaction_status() == 0, "observer constructor cleanup independently reaches IDLE")

    # A rollback that returns without proving IDLE is not sufficient evidence;
    # that physical session is retired while the other remains independently usable.
    writer, reader = FakeDriverConnection(), FakeDriverConnection(reader=True)
    writer.after_rollback_status = 2
    expect("db_failure", lambda: SqlCordisDriverPort(writer, reader),
           "unconfirmed constructor rollback state is terminal")
    check(writer.rollback_count == 1 and reader.rollback_count == 1,
          "unconfirmed writer state still attempts observer cleanup")
    check(writer.close_count == 1 and reader.close_count == 0,
          "unconfirmed constructor rollback retires only the affected writer")
    check(reader.get_transaction_status() == 0, "observer remains IDLE after writer retirement")


def static_prepare() -> None:
    port, writer, reader = static_port()
    result = port.prepare({"run_id": RUN})
    handle = result["handle"]
    check(result["disposition"] == "prepared" and type(handle) is PreparedDriverHandle, "fresh prepared")
    check(not hasattr(port, "refresh") and not hasattr(port, "step") and not hasattr(port, "settle"),
          "bridge exposes no refresh or worker methods")
    check(type(result["dispatch"]) is GatewayDispatch and result["dispatch"].run_id == RUN
          and result["dispatch"].effect_id == EFFECT, "typed dispatch carries fixed DB values")
    check(not hasattr(handle, "token") and not hasattr(handle, "step") and not hasattr(handle, "effect_id")
          and not hasattr(handle, "run_id") and not hasattr(handle, "kind"),
          "handle exposes no mutable SQL authority or dispatch payload")
    record = next(iter(port._handles.values()))
    try:
        record.fence = 2  # type: ignore[misc]
    except FrozenInstanceError:
        frozen = True
    else:
        frozen = False
    check(frozen, "private claim authority record is immutable")
    check(writer.commit_count == 1 and reader.rollback_count == 1, "claim commit and observer snapshot ended")
    check(writer.get_transaction_status() == reader.get_transaction_status() == 0, "claim leaves both IDLE")
    check(writer.execute_log[0][0] == "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
          and writer.execute_log[1][0] == "SHOW transaction_isolation"
          and writer.execute_log[2][0] == CLAIM_LOCK_SQL,
          "writer establishes verified READ COMMITTED before lock")
    check(any(sql == CLAIM_LOCK_SQL for sql, _ in writer.execute_log), "claim takes advance advisory lock")
    check(any(sql == DRIVER_TARGET_SQL for sql, _ in writer.execute_log), "locked visibility recheck")
    expect("unsupported", lambda: port.finish({"handle": handle, "result": ExecutionResult("send_uncertain")}),
           "legacy finish refused by immutable default lane")
    try:
        port.legacy_finish = True  # type: ignore[attr-defined]
    except AttributeError:
        immutable = True
    else:
        immutable = False
    check(immutable and port.legacy_finish is False, "legacy opt-in cannot be mutated after construction")

    port, writer, reader = static_port(legacy=True)
    handle = port.prepare({"run_id": RUN})["handle"]
    forged = copy.copy(handle)
    expect("invalid_handle", lambda: port.finish({"handle": forged, "result": ExecutionResult("send_uncertain")}),
           "copied handle is foreign")
    foreign_port, _fw, _fr = static_port(legacy=True)
    expect("invalid_handle", lambda: foreign_port.finish({"handle": handle, "result": ExecutionResult("send_uncertain")}),
           "another bridge instance cannot consume handle")
    expect("invalid_handle", lambda: port.finish({"handle": PreparedDriverHandle(port, handle._owner_thread),
           "result": ExecutionResult("send_uncertain")}), "constructed handle is unregistered")
    check(port._owner_thread is threading.current_thread() and handle._owner_thread is port._owner_thread,
          "owner lane retains thread object identity")
    thread_errors: list[tuple[str, str]] = []
    def foreign_thread() -> None:
        for action in (
            lambda: port.finish({"handle": handle, "result": ExecutionResult("send_uncertain")}),
            lambda: port.prepare({"run_id": RUN}),
        ):
            try:
                action()
            except PortError as exc:
                thread_errors.append((exc.code, exc.operation))
    thread = threading.Thread(target=foreign_thread)
    thread.start(); thread.join()
    check(thread_errors == [("invalid_handle", "driver.finish"), ("invalid_handle", "driver.prepare")],
          "owner thread object is bound with correct operation names")

    port, writer, reader = static_port()
    writer.read_committed = False
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "non-READ-COMMITTED writer transaction rejected")
    check(not any(sql == CLAIM_LOCK_SQL for sql, _ in writer.execute_log),
          "isolation mismatch never reaches advisory lock")

    compact_history = [(EFFECT, "model_call", "succeeded", {}, None) for _ in range(64)]
    port, writer, reader = static_port()
    reader.history_rows = compact_history
    prepared = port.prepare({"run_id": RUN})
    check(len(prepared["dispatch"].context["history"]) == 64,
          "compact valid 64-row history is accepted")
    port, writer, reader = static_port()
    reader.history_rows = compact_history + [(EFFECT, "model_call", "succeeded", {}, None)]
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "65-row history is rejected")

    port, writer, reader = static_port()
    reader.ready = False
    check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "missing/no-ready is no_work")
    port, writer, reader = static_port()
    writer.reply = canonical_json_bytes({"v": 1, "disposition": "deferred", "effect_id": EFFECT,
                                        "emitted": [], "revision": 0, "claim": None})
    check(port.prepare({"run_id": RUN}) == {"disposition": "deferred"}, "SQL deferred has no handle")
    check(writer.commit_count == 1, "deferred domain reply commits")
    port, writer, reader = static_port()
    writer.reply = error_reply("already_terminal")
    check(port.prepare({"run_id": RUN}) == {"disposition": "refused", "code": "already_terminal"},
          "SQL domain refusal has no handle")
    check(writer.commit_count == 1, "domain refusal commits its receipt")

    bad_replies = [
        b'{"v":1,"disposition":"claimed"}',
        settle_reply(),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0}),
        canonical_json_bytes({"v": True, "disposition": "claimed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "input": dict(MODEL_INPUT),
                              "claim": {"attempt": 1, "fence": 1, "owner": LOGIN}}),
        claim_reply(owner="not-the-login"), claim_reply(effect=OTHER_RUN),
        canonical_json_bytes({"v": 1, "disposition": "claimed", "effect_id": EFFECT, "emitted": [EFFECT],
                              "revision": 0, "input": dict(MODEL_INPUT),
                              "claim": {"attempt": True, "fence": 1, "owner": LOGIN}}),
        claim_reply(),
    ]
    # The final claim_reply is made invalid by changing the echoed input type in
    # a way Python equality alone would miss (true versus integer 1).
    bad_replies[-1] = canonical_json_bytes({"v": 1, "disposition": "claimed", "effect_id": EFFECT,
        "emitted": [], "revision": 0, "claim": {"attempt": 1, "fence": 1, "owner": LOGIN},
        "input": dict(MODEL_INPUT, flag=1)})
    for reply in bad_replies:
        port, writer, reader = static_port()
        writer.reply = reply
        expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "invalid claim reply precommit")
        check(writer.commit_count == 0 and writer.rollback_count >= 1, "invalid claim never commits")
        check(writer.get_transaction_status() == 0, "invalid claim rolls back IDLE")

    port, writer, reader = static_port()
    writer.target_rows = []
    check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "claim race recheck returns no_work")
    check(writer.commit_count == 0 and writer.get_transaction_status() == 0, "lock-only race rolls back")
    for rows in (
        [(EFFECT, "model_call", dict(MODEL_INPUT, flag=1))],
        [(EFFECT, "model_call", dict(MODEL_INPUT)), (OTHER_RUN, "tool_call", {})],
        [("malformed",)],
    ):
        port, writer, reader = static_port()
        writer.target_rows = list(rows)
        expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "malformed/type-drifted target fails closed")
        check(writer.commit_count == 0, "bad target never commits")
    port, writer, reader = static_port()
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
    for rows in ([], [(EFFECT, "model_call", dict(MODEL_INPUT), {}, None),
                      (OTHER_RUN, "tool_call", {}, {}, None)]):
        port, writer, reader = static_port()
        original = reader.handler
        reader.handler = lambda sql, params, rows=rows: (list(rows), 25) if sql == DRIVER_READY_SQL else original(sql, params)
        if rows:
            expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "ambiguous ready read")
        else:
            check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"}, "empty ready read is no_work")
    port, writer, reader = static_port()
    original = writer.handler
    writer.handler = lambda sql, params: ([], 0) if sql == CLAIM_LOCK_SQL else original(sql, params)
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "advisory lock reply shape")
    check(writer.commit_count == 0 and writer.get_transaction_status() == 0, "bad lock rolls back")
    port, writer, reader = static_port()
    reader.conflict_rows = [(EFFECT, str(uuid.uuid4()), OTHER_RUN, EFFECT)]
    expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), "contradictory obligation refs surface")


def static_commit_unknown() -> None:
    for pgcode in ("08006", "57014", "40003"):
        port, writer, reader = static_port()
        writer.commit_error = boundary.FakeDbError(pgcode=pgcode)
        writer.commit_error_status = 0
        writer.commit_error_closed = 0
        error = expect("commit_unknown", lambda: port.prepare({"run_id": RUN}), f"claim uncertain commit {pgcode}")
        check(error.connection_usable is False and error.terminal is True, "claim uncertain commit is irreversible")
        check(not port.connection_usable and writer.commit_count == 1, f"{pgcode} claim never retries")
        check(writer.close_count == 1 and reader.close_count == 1 and port.disposed,
              "claim uncertain commit retires both physical sessions")
        expect("authority_unavailable", lambda: port.prepare({"run_id": RUN}), "claim run quarantined")

    for pgcode in ("08006", "57014"):
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = settle_reply()
        writer.commit_error = boundary.FakeDbError(pgcode=pgcode)
        writer.commit_error_status = 0
        writer.commit_error_closed = 0
        expect("commit_unknown", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               f"settlement uncertain commit {pgcode}")
        check(not port.connection_usable and writer.commit_count == 2, "settlement unknown discards writer")
        check(writer.close_count == 1 and reader.close_count == 1 and port.disposed,
              "settlement uncertain commit retires both physical sessions")
        expect("authority_unavailable", lambda: port.prepare({"run_id": RUN}), "settlement run quarantined")

    # Allowlisted SQLSTATEs are definite only when paired with affirmative
    # PostgreSQL transaction state captured immediately after the commit error.
    for status in (2, 4):
        port, writer, reader = static_port()
        writer.commit_error = boundary.FakeDbError(pgcode="40001")
        writer.commit_error_status = status
        writer.commit_error_closed = 0
        expect("commit_unknown", lambda: port.prepare({"run_id": RUN}),
               f"allowlisted SQLSTATE with non-affirmative status {status}")
        check(writer.close_count == 1 and reader.close_count == 1,
              f"status {status} uncertainty retires physical sessions")

    port, writer, reader = static_port()
    writer.commit_error = boundary.FakeDbError(pgcode="40001")
    writer.commit_error_status = 0
    writer.commit_error_closed = 0
    original_status = writer.get_transaction_status

    def unreadable_status() -> int:
        if writer.commit_count:
            raise boundary.FakeDbError("transaction status unreadable")
        return original_status()

    writer.get_transaction_status = unreadable_status  # type: ignore[method-assign]
    expect("commit_unknown", lambda: port.prepare({"run_id": RUN}),
           "allowlisted SQLSTATE with unreadable status")
    check(writer.close_count == 1 and reader.close_count == 1,
          "unreadable status uncertainty retires physical sessions")

    # Close/disposal failure is externally visible as terminal but must never
    # alter the original uncertainty classification or prevent observer close.
    port, writer, reader = static_port()
    writer.commit_error = boundary.FakeDbError(pgcode="08006")
    writer.commit_error_status = 0
    writer.commit_error_closed = 0

    def failing_close() -> None:
        writer.close_count += 1
        raise boundary.FakeDbError("writer close failed")

    writer.close = failing_close  # type: ignore[method-assign]
    error = expect("commit_unknown", lambda: port.prepare({"run_id": RUN}),
                   "close failure never changes commit-unknown classification")
    check(error.connection_usable is False and error.terminal is True and port.disposed,
          "close failure remains terminally disposed")
    check(writer.close_count == 1 and reader.close_count == 1,
          "writer close failure does not prevent observer retirement")

    port, writer, reader = static_port()
    writer.commit_error = boundary.FakeDbError(pgcode="40001")
    writer.commit_error_status = 3  # PostgreSQL INERROR: positive pre-commit abort state.
    writer.commit_error_closed = 0
    writer.after_rollback_status = 0
    expect("db_failure", lambda: port.prepare({"run_id": RUN}),
           "allowlisted SQLSTATE with affirmative INERROR is definite after rollback")
    check(writer.rollback_count == 1 and writer.close_count == 0,
          "proven INERROR abort uses rollback and does not retire a reusable writer")

    for pgcode in ("42501", "23505", "40001"):
        port, writer, reader = static_port()
        writer.commit_error = boundary.FakeDbError(pgcode=pgcode)
        writer.commit_error_status = 0
        writer.commit_error_closed = 0
        expect("db_failure", lambda: port.prepare({"run_id": RUN}), f"proven commit rejection {pgcode}")

    port, writer, reader = static_port()
    writer.reply = b'{"v":1'
    writer.rollback_error = boundary.FakeDbError("rollback failed")
    error = expect("db_failure", lambda: port.prepare({"run_id": RUN}), "rollback failure is terminal")
    check(error.connection_usable is False and error.terminal is True and not port.connection_usable,
          "rollback failure irreversibly discards bridge")
    check(writer.close_count == 1 and reader.close_count == 1,
          "rollback failure retires both physical sessions")


def static_projection_only() -> None:
    valid = [(EFFECT, "model_call", 1, 1, LOGIN, 1, 1, "execution-1", EPISODE, FIBER, RUN, EFFECT, EPISODE, FIBER)]
    port, writer, reader = static_port(legacy=True)
    reader.recovery_rows = valid
    result = port.prepare({"run_id": RUN})
    check(result["disposition"] == "projection_only" and type(result["recovery"]) is ProjectionRecovery,
          "durable receipt candidate is projection-only")
    check("handle" not in result and "dispatch" not in result
          and not hasattr(result["recovery"], "input") and not hasattr(result["recovery"], "context"),
          "recovery exposes no dispatch capability or context")
    check(writer.commit_count == 0 and not writer.execute_log, "recovery has zero writer settle/send")
    check(reader.rollback_count == 1, "recovery observation ended")

    port, writer, reader = static_port(legacy=True)
    reader.recovery_rows = valid
    reader.history_rows = [(OTHER_RUN, "model_call", "succeeded", {}, None)] * 65
    result = port.prepare({"run_id": RUN})
    check(result["disposition"] == "projection_only" and type(result["recovery"]) is ProjectionRecovery,
          "valid recovery is not blocked by unrelated oversized fresh history")
    check(not any(sql == DRIVER_HISTORY_SQL for sql, _ in reader.execute_log),
          "recovery precedence performs zero fresh history read")
    check(not writer.execute_log, "recovery precedence performs zero writer operations")

    wrong_episode = list(valid[0])
    wrong_episode[12] = OTHER_EPISODE
    wrong_fiber = list(valid[0])
    wrong_fiber[13] = OTHER_FIBER
    for rows, label in (
        (valid + [(OTHER_RUN, "tool_call", 2, 2, LOGIN, 1, 1, "execution-2", OTHER_EPISODE, OTHER_FIBER, OTHER_RUN, OTHER_RUN, OTHER_EPISODE, OTHER_FIBER)],
         "ambiguous receipt facts"),
        ([tuple(wrong_episode)], "contradictory obligation episode"),
        ([tuple(wrong_fiber)], "contradictory obligation fiber"),
        ([(EFFECT, "model_call", 1, 1, LOGIN, 1, 1, "execution-1", EPISODE, FIBER, OTHER_RUN, EFFECT, EPISODE, FIBER)], "foreign obligation binding"),
        ([(EFFECT, "model_call", 1, 1, LOGIN, 2, 1, "execution-1", EPISODE, FIBER, RUN, EFFECT, EPISODE, FIBER)], "duplicate obligation count"),
        ([(EFFECT, "model_call", 1, 1, LOGIN, 0, 1, "execution-1", EPISODE, FIBER, RUN, EFFECT, EPISODE, FIBER)], "receipt without obligation"),
    ):
        port, writer, reader = static_port()
        reader.recovery_rows = rows
        expect("invalid_reply", lambda: port.prepare({"run_id": RUN}), label)
    port, writer, reader = static_port()
    reader.recovery_rows = [(EFFECT, "model_call", 1, 1, LOGIN, 1, 0, "execution-1", EPISODE, FIBER, RUN, EFFECT, EPISODE, FIBER)]
    check(port.prepare({"run_id": RUN}) == {"disposition": "no_work"},
          "incomplete claimed obligation evidence never becomes fresh")


def static_finish_mappings() -> None:
    model_error = ExecutionResult("responded_error", error={"code": "provider_unavailable"})
    model_error_detail = ExecutionResult("responded_error", error={"code": "provider_unavailable",
                                       "detail": {"reason": "frozen detail object"}})
    uncertain = ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "lost"})
    for result, klass in ((model_success(), "success"), (model_error, "failure"),
                          (model_error_detail, "failure"), (uncertain, "unknown")):
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = settle_reply()
        settled = port.finish({"handle": prepared["handle"], "result": result})
        check(settled["disposition"] == "settled" and settled["receipt"]["disposition"] == "committed",
              f"{result.disposition} settles only after commit")
        envelope = next(params[1] for sql, params in reversed(writer.execute_log)
                        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)")
        parsed = parse_canonical_json(envelope)
        check(parsed["class"] == klass and parsed["claim"] == {"attempt": 1, "fence": 1, "owner": LOGIN},
              f"strict {result.disposition} -> {klass}")
        if result is model_error_detail:
            check(parsed["body"]["error"] == {"code": "provider_unavailable",
                                              "detail": {"reason": "frozen detail object"}},
                  "optional frozen model error detail is preserved exactly")
        check(writer.commit_count == 2 and writer.get_transaction_status() == 0, "finish committed IDLE")
        expect("invalid_handle", lambda: port.finish({"handle": prepared["handle"], "result": result}),
               "handle is one use")

    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    before = len(writer.execute_log)
    result = port.finish({"handle": prepared["handle"], "result": ExecutionResult("known_not_sent")})
    check(result == {"disposition": "unsupported"} and writer.commit_count == 1,
          "known_not_sent is unsupported with zero settle")
    check(len(writer.execute_log) == before, "known_not_sent performs zero writer SQL")

    cyclic: dict[str, Any] = {}
    cyclic["self"] = cyclic
    bad_results = [
        {"disposition": "responded_ok", "value": copy.deepcopy(MODEL_SUCCESS_VALUE)},
        ExecutionResult("responded_ok", value={}),
        ExecutionResult("responded_ok", value=[]),
        ExecutionResult("responded_error"),
        ExecutionResult("responded_error", value={"x": 1}, error={"code": "conflict"}),
        ExecutionResult("responded_ok", value=dict(MODEL_SUCCESS_VALUE), error={"code": "conflict"}),
        ExecutionResult("responded_ok", value=dict(MODEL_SUCCESS_VALUE, final=True,
                                                  tool_calls=[{"call_id": "c", "key": "k", "args": {}}])),
        ExecutionResult("responded_ok", value=dict(MODEL_SUCCESS_VALUE, usage={"input": True})),
        ExecutionResult("responded_ok", value=cyclic),
        ExecutionResult("send_uncertain", value={"text": "fabricated"}),
        ExecutionResult("send_uncertain", error={"code": "fabricated"}),
        ExecutionResult("known_not_sent", value={}),
    ]
    for bad in bad_results:
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        count = writer.commit_count
        before = len(writer.execute_log)
        expect("invalid_request", lambda bad=bad: port.finish({"handle": prepared["handle"], "result": bad}),
               "typed result shape is closed")
        check(writer.commit_count == count and len(writer.execute_log) == before, "bad result never reaches SQL")
        expect("invalid_handle", lambda bad=bad: port.finish({"handle": prepared["handle"], "result": bad}),
               "invalid result still consumes handle")

    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    # Mutating caller-visible dispatch/context payload mappings cannot rewrite
    # the private immutable attempt/fence/owner used by settlement.
    prepared["dispatch"].input["pin_id"] = "caller-tampered"  # type: ignore[index]
    prepared["dispatch"].context["run_input"] = {"text": "caller-tampered"}  # type: ignore[index]
    writer.reply = settle_reply()
    settled = port.finish({"handle": prepared["handle"], "result": model_success()})
    parsed = parse_canonical_json(next(params[1] for sql, params in reversed(writer.execute_log)
                                       if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"))
    check(settled["disposition"] == "settled" and parsed["claim"] == {"attempt": 1, "fence": 1, "owner": LOGIN},
          "in-place payload tampering cannot substitute claim authority")

    port, writer, reader = static_port(legacy=True)
    writer.kind = reader.kind = "tool_call"
    prepared = port.prepare({"run_id": RUN})
    expect("invalid_request", lambda: port.finish({"handle": prepared["handle"],
           "result": ExecutionResult("responded_ok", value={"status": "error", "output": {}, "usage": None})}),
           "tool responded_ok requires status ok")
    port, writer, reader = static_port(legacy=True)
    writer.kind = reader.kind = "tool_call"
    prepared = port.prepare({"run_id": RUN})
    writer.reply = settle_reply()
    check(port.finish({"handle": prepared["handle"], "result": ExecutionResult(
        "responded_error", value={"status": "error", "output": {"error": {"code": "tool_failed"}}, "usage": None})})
        ["disposition"] == "settled", "tool responded_error maps to failure")
    port, writer, reader = static_port(legacy=True)
    writer.kind = reader.kind = "tool_call"
    prepared = port.prepare({"run_id": RUN})
    writer.reply = settle_reply()
    provider_failure = ExecutionResult("responded_error", error={"code": "provider_unavailable",
                                       "detail": {"reason": "missing tool handler"}})
    check(port.finish({"handle": prepared["handle"], "result": provider_failure})["disposition"] == "settled",
          "tool provider error without direct value maps to frozen failure")
    parsed = parse_canonical_json(next(params[1] for sql, params in reversed(writer.execute_log)
                                       if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"))
    check(parsed["body"]["result"]["status"] == "error"
          and parsed["body"]["result"]["output"]["error"] == {"code": "provider_unavailable",
                                                              "detail": {"reason": "missing tool handler"}},
          "tool provider error detail is preserved exactly")
    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    expect("invalid_request", lambda: port.finish({"handle": prepared["handle"],
           "result": ExecutionResult("responded_ok", value={"status": "ok"})}), "model shape not tool shape")


def static_finish_rollback_and_permissions() -> None:
    good = model_success()
    bad_replies = [
        canonical_json_bytes({"v": 1, "disposition": "deferred", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": None}),
        settle_reply(effect=OTHER_RUN), error_reply("not_a_real_code"), claim_reply(),
        canonical_json_bytes({"v": 1, "error": {"code": "stale_claim", "detail": {"extra": True}}}),
        canonical_json_bytes({"v": 1, "error": {"code": "stale_claim", "detail": {"reason": None}}}),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": {"attempt": 1, "fence": 1, "owner": LOGIN}}),
        canonical_json_bytes({"v": 1, "disposition": "replay", "effect_id": EFFECT,
                              "emitted": [EFFECT], "revision": 0, "claim": None}),
        canonical_json_bytes({"v": 1, "disposition": "replay", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": None, "reason": "final"}),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": None,
                              "ready_effects": []}),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 1, "claim": None}),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": None, "reason": None}),
        canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                              "emitted": [], "revision": 0, "claim": None, "reason": "final"}),
    ]
    for reply in bad_replies:
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = reply
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": good}),
               "invalid settle reply")
        check(writer.commit_count == 1 and writer.get_transaction_status() == 0,
              "invalid settle rolls back before commit")
    # Unknown settlements have an empty successor list in the frozen unknown
    # delta; a committed reply carrying emitted successors is malformed even
    # though nonempty emitted arrays are valid for success settlements.
    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    writer.reply = canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                                         "emitted": [EFFECT], "revision": 0, "claim": None})
    expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": ExecutionResult(
        "send_uncertain", cleanup="unknown", residual_debt={"reason": "lost"})}),
        "unknown settlement cannot emit successors")
    check(writer.commit_count == 1 and writer.get_transaction_status() == 0,
          "malformed unknown settlement rolls back before commit")

    for bad_reason in ([], {"reason": "object"}):
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        writer.reply = canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                                             "emitted": [], "revision": 0, "claim": None,
                                             "reason": bad_reason})
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": good}),
               "non-string settlement reason is invalid_reply")

    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    writer.reply = canonical_json_bytes({"v": 1, "disposition": "committed", "effect_id": EFFECT,
                                         "emitted": [], "revision": 0, "claim": None})
    check(port.finish({"handle": prepared["handle"], "result": good})["disposition"] == "settled",
          "success settlement commits the database-backed empty successor list")

    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    writer.reply = error_reply("receipt_conflict")
    check(port.finish({"handle": prepared["handle"], "result": good}) ==
          {"disposition": "refused", "code": "receipt_conflict"}, "settle domain refusal")
    check(writer.commit_count == 2, "settle refusal receipt committed")

    for mutate, label in (
        (lambda w: setattr(w, "finish_target_rows", []), "stale fence/attempt/target"),
        (lambda w: setattr(w, "finish_target_rows", [(EFFECT, "model_call"), (EFFECT, "model_call")]), "multiple finish targets"),
        (lambda w: setattr(w, "finish_conflict_rows", [(OTHER_RUN, EFFECT, EPISODE, FIBER)]), "finish contradictory obligation"),
    ):
        port, writer, reader = static_port(legacy=True)
        prepared = port.prepare({"run_id": RUN})
        mutate(writer)
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": good}), label)
        check(writer.commit_count == 1, label + " never commits")

    port, writer, reader = static_port(legacy=True)
    prepared = port.prepare({"run_id": RUN})
    old_handler = writer.handler
    writer.handler = lambda sql, params: (_ for _ in ()).throw(boundary.FakeDbError(pgcode="42501")) \
        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)" else old_handler(sql, params)
    expect("authority_unavailable", lambda: port.finish({"handle": prepared["handle"], "result": good}),
           "writer permission gap")
    check(writer.get_transaction_status() == 0, "permission gap rollback IDLE")
    port, writer, reader = static_port()
    reader.probe_faults[DRIVER_READY_SQL] = boundary.FakeDbError(pgcode="42501")
    expect("authority_unavailable", lambda: port.prepare({"run_id": RUN}), "observer permission gap never becomes fresh")


class CursorProxy:
    def __init__(self, connection: "ConnectionProxy", cursor: Any) -> None:
        self.connection = connection
        self.cursor = cursor

    def __enter__(self) -> "CursorProxy":
        self.cursor.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return self.cursor.__exit__(exc_type, exc, tb)

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        if sql == CLAIM_LOCK_SQL:
            hook = getattr(self.connection, "before_lock_execute", None)
            if hook is not None:
                hook()
        if sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)":
            self.connection.advance_count += 1
        return self.cursor.execute(sql, params)

    def fetchone(self) -> Any:
        return self.cursor.fetchone()

    def fetchall(self) -> Any:
        return self.cursor.fetchall()

    @property
    def description(self) -> Any:
        return self.cursor.description


class CommitAckError(Exception):
    pgcode = "08006"


class ConnectionProxy:
    def __init__(self, inner: Any, *, commit_mode: str | None = None) -> None:
        self.inner = inner
        self.commit_mode = commit_mode
        self.commit_calls = 0
        self.advance_count = 0

    @property
    def closed(self) -> Any:
        return self.inner.closed

    @property
    def autocommit(self) -> bool:
        return self.inner.autocommit

    @property
    def info(self) -> Any:
        return self.inner.info

    def get_transaction_status(self) -> int:
        return self.inner.get_transaction_status()

    def cursor(self) -> CursorProxy:
        return CursorProxy(self, self.inner.cursor())

    def commit(self) -> None:
        self.commit_calls += 1
        if self.commit_mode == "pre":
            raise CommitAckError("controlled pre-commit acknowledgement uncertainty")
        self.inner.commit()
        if self.commit_mode == "post":
            raise CommitAckError("controlled post-commit acknowledgement loss")

    def rollback(self) -> None:
        return self.inner.rollback()

    def close(self) -> None:
        return self.inner.close()


class SynchronizedObserver(ConnectionProxy):
    def __init__(self, inner: Any, barrier: threading.Barrier) -> None:
        super().__init__(inner)
        self.barrier = barrier
        self.rollback_calls = 0

    def rollback(self) -> None:
        self.rollback_calls += 1
        self.inner.rollback()
        if self.rollback_calls == 2:
            # Constructor probe is rollback 1; the driver observation snapshot is
            # rollback 2. Both lanes meet here, immediately before writer locking.
            self.barrier.wait(timeout=10)


def open_world() -> Any:
    global LAST_APPLIED
    world = gc08.open_world()
    reader_handle = fx.open_login(world.cluster, "v29_readonly")
    world.reader = reader_handle.connection
    world.reader_login = reader_handle.login
    registry = migrations._load_step_registry(profile="g4v2")
    with world.bootstrap.cursor() as cursor:
        cursor.execute("SELECT version, name, digest FROM v29_migrations.schema_migrations ORDER BY version")
        ledger_rows = [(int(row[0]), str(row[1]), str(row[2])) for row in cursor.fetchall()]
    world.bootstrap.rollback()
    applied = tuple(row[0] for row in ledger_rows)
    live(applied == migrations.G4V2_REQUIRED_VERSIONS,
         "live G4V2 ledger readback has the exact migration chain")
    live(all(row[1] == registry.steps[row[0]].name and row[2] == registry.steps[row[0]].digest
             for row in ledger_rows),
         "live G4V2 migration names/digests match registry")
    LAST_APPLIED = ",".join(str(version) for version in applied)
    return world


def close_world(world: Any) -> None:
    global LAST_CLEANUP
    world.reader.close()
    gc08.close_world(world)
    proof = dict(world.cluster.cleanup_proof)
    LAST_CLEANUP = (f"pg_ctl={proof.get('pg_ctl_returncode')},pid_absent={proof.get('postmaster_pid_absent')},"
                    f"root_removed={proof.get('root_removed')},socket_removed={proof.get('socket_removed')},"
                    f"destroyed={proof.get('destroyed')}")


def new_port(world: Any, connection: Any | None = None, *, legacy: bool = False,
             lease_ms: int = 5000) -> SqlCordisDriverPort:
    return SqlCordisDriverPort(connection or world.runtime, world.reader, lease_ms=lease_ms, legacy_finish=legacy)


def start(world: Any, connection: Any | None = None, principal: str | None = None) -> tuple[str, SessionAPI]:
    writer = world.runtime if connection is None else connection
    login = world.runtime_login if principal is None else principal
    api = SessionAPI(SqlSessionPort(writer))
    started = api.start(principal=login,
                        client_session_key="m2d-" + uuid.uuid4().hex,
                        request_key="m2d-start-" + uuid.uuid4().hex,
                        input={"text": "M2-D héllo \\ snowman ☃"}, budget={"steps": 8},
                        catalog={"owner_fiber_id": world.runner_fiber})
    live(started["ok"] and started["disposition"] == "committed", "production SessionAPI starts real run")
    return str(started["run_id"]), api


def advisory_lock_available(world: Any) -> bool:
    """Independently probe the global writer lock without touching the writer."""
    probe = world.cluster.connect()
    try:
        with probe.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(24,1)")
            row = cursor.fetchone()
        probe.rollback()
        return bool(row and row[0] is True)
    finally:
        probe.close()


def model_result(*, tool: bool = False) -> dict[str, Any]:
    return {"text": "use tool" if tool else "done",
            "tool_calls": [{"call_id": "m2d-call", "key": "slot:tools:main", "args": {"n": 1}}] if tool else [],
            "interaction": None, "final": not tool, "usage": None}


def fake_gateway(world: Any, run_id: str, prepared: Mapping[str, Any], *, tool: bool = False,
                 tool_error: bool = False) -> ExecutionResult:
    calls = []
    def callback(dispatch: GatewayDispatch, context: Mapping[str, Any]) -> dict[str, Any]:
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
    live(len(calls) == 1 and gateway.send_count == 1, "exactly one explicit fake gateway call")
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


def effect_id(prepared: Mapping[str, Any]) -> str:
    return str(prepared["dispatch"].effect_id)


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
        live(effect(world, effect_id(prepared))[0] == "succeeded", "model success persisted")
        CordisSqlDriver(world.runtime, world.reader).refresh(run_id)
        tool = port.prepare({"run_id": run_id})
        live(tool["disposition"] == "prepared" and tool["dispatch"].kind == "tool_call",
             "real frozen model success emits tool successor")
        tool_result = fake_gateway(world, run_id, tool, tool=True)
        finish(world, port, tool, tool_result)
        state = effect(world, effect_id(tool))
        live(state[0] == "succeeded" and state[4] is not None and state[5] is True,
             "tool success terminal outcome independently read back")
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
        live(effect(world, effect_id(tool))[0] == "failed", "tool error persists failure not success")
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
                live(effect(world, effect_id(prepared))[0] == "failed", "responded_error persists failure")
            elif mode == "unknown":
                result = ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "lost"})
                finish(world, port, prepared, result)
                live(effect(world, effect_id(prepared))[0] == "unknown", "send_uncertain persists unknown")
            else:
                finish(world, port, prepared, ExecutionResult("known_not_sent"), "unsupported")
                state = effect(world, effect_id(prepared))
                live(state[0] == "claimed" and state[5] is False, "known_not_sent stays claimed with zero settle")
                live(port.prepare({"run_id": run_id}) == {"disposition": "no_work"}, "no automatic reclaim")
                live(not hasattr(port, "gateway") and not hasattr(port, "send"),
                     "known_not_sent lane structurally has zero dispatch capability")
        finally:
            close_world(world)


def live_commit_ack_boundary() -> None:
    world = open_world()
    connections: list[Any] = []

    def fresh_pair() -> tuple[Any, Any]:
        writer_handle = fx.open_login(world.cluster, "v29_runtime")
        try:
            reader_handle = fx.open_login(world.cluster, "v29_readonly")
        except BaseException:
            writer_handle.connection.close()
            raise
        connections.extend((writer_handle.connection, reader_handle.connection))
        return writer_handle, reader_handle

    try:
        # Claim/post-commit ACK loss: the real commit has already become durable
        # when the controlled client-side ACK failure is raised.
        writer_handle, reader_handle = fresh_pair()
        run_id, _api = start(world, writer_handle.connection, writer_handle.login)
        proxy = ConnectionProxy(writer_handle.connection, commit_mode="post")
        port = SqlCordisDriverPort(proxy, reader_handle.connection, legacy_finish=True)
        proxy.advance_count = 0
        expect("commit_unknown", lambda: port.prepare({"run_id": run_id}), "claim post-commit ACK loss")
        live(port.disposed and not connection_is_open(writer_handle.connection)
             and not connection_is_open(reader_handle.connection),
             "claim ACK loss terminally retires writer and observer sessions")
        model = row(world, "SELECT effect_id::text, status, attempt, outcome FROM v29_cordis.effects "
                           "WHERE run_id=%s::uuid AND kind='model_call'", (run_id,))
        live(model[1] == "claimed" and int(model[2]) == 1 and model[3] is None,
             "post-commit claim is independently durable")
        live(proxy.commit_calls == 1 and proxy.advance_count == 1, "claim ACK loss performs no retry")
        expect("authority_unavailable", lambda: port.prepare({"run_id": run_id}), "post-commit claim quarantined")
        live(proxy.advance_count == 1, "quarantined claim never re-executes advance")
        live(not hasattr(port, "gateway") and not hasattr(port, "send"),
             "claim ACK-loss bridge structurally has zero dispatch capability")

        # Claim/pre-commit uncertainty: the controlled failure occurs before the
        # real commit call, so independent readback proves no claim became durable.
        writer_handle, reader_handle = fresh_pair()
        run_id, _api = start(world, writer_handle.connection, writer_handle.login)
        proxy = ConnectionProxy(writer_handle.connection, commit_mode="pre")
        port = SqlCordisDriverPort(proxy, reader_handle.connection)
        proxy.advance_count = 0
        expect("commit_unknown", lambda: port.prepare({"run_id": run_id}), "claim pre-commit uncertainty")
        live(port.disposed and not connection_is_open(writer_handle.connection)
             and not connection_is_open(reader_handle.connection),
             "pre-commit claim disposal closes writer and observer without changing classification")
        live(advisory_lock_available(world),
             "independent connection acquires global advisory lock after claim disposal")
        model = row(world, "SELECT effect_id::text, status, attempt, outcome FROM v29_cordis.effects "
                           "WHERE run_id=%s::uuid AND kind='model_call'", (run_id,))
        live(model[1] == "ready" and int(model[2]) == 0 and model[3] is None,
             "pre-commit claim independently remains unclaimed")
        live(proxy.commit_calls == 1 and proxy.advance_count == 1, "pre-commit claim performs no retry")
        expect("authority_unavailable", lambda: port.prepare({"run_id": run_id}), "pre-commit claim quarantined")
        live(proxy.advance_count == 1, "pre-commit quarantine never re-executes claim")

        # Settlement/post-commit ACK loss: the outcome is durable even though the
        # client cannot know that from the failed ACK.
        writer_handle, reader_handle = fresh_pair()
        run_id, _api = start(world, writer_handle.connection, writer_handle.login)
        proxy = ConnectionProxy(writer_handle.connection)
        port = SqlCordisDriverPort(proxy, reader_handle.connection, legacy_finish=True)
        prepared = port.prepare({"run_id": run_id})
        proxy.commit_mode = "post"
        proxy.advance_count = 0
        expect("commit_unknown", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "settlement post-commit ACK loss")
        live(port.disposed and not connection_is_open(writer_handle.connection)
             and not connection_is_open(reader_handle.connection),
             "settlement ACK loss terminally retires writer and observer sessions")
        state = effect(world, effect_id(prepared))
        live(state[0] == "succeeded" and state[4] is not None,
             "post-commit settlement is independently durable")
        live(proxy.commit_calls == 2 and proxy.advance_count == 1, "settlement ACK loss performs no retry")
        expect("authority_unavailable", lambda: port.prepare({"run_id": run_id}), "post-commit settlement quarantined")
        live(proxy.advance_count == 1, "quarantined settlement never re-executes advance")

        # Settlement/pre-commit uncertainty: the claim stays claimed and no
        # outcome/receipt is fabricated or retried.  No fixture rollback repairs
        # the writer; only the bridge's synchronous disposal may release the lock.
        writer_handle, reader_handle = fresh_pair()
        run_id, _api = start(world, writer_handle.connection, writer_handle.login)
        proxy = ConnectionProxy(writer_handle.connection)
        port = SqlCordisDriverPort(proxy, reader_handle.connection, legacy_finish=True)
        prepared = port.prepare({"run_id": run_id})
        proxy.commit_mode = "pre"
        proxy.advance_count = 0
        expect("commit_unknown", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "settlement pre-commit uncertainty")
        live(port.disposed and not connection_is_open(writer_handle.connection)
             and not connection_is_open(reader_handle.connection),
             "pre-commit settlement disposal closes writer and observer without changing classification")
        live(advisory_lock_available(world),
             "independent connection acquires global advisory lock after settlement disposal")
        state = effect(world, effect_id(prepared))
        live(state[0] == "claimed" and state[4] is None and state[5] is False,
             "pre-commit settlement independently leaves claim unsettled")
        live(proxy.commit_calls == 2 and proxy.advance_count == 1, "pre-commit settlement performs no retry")
        expect("invalid_handle", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "pre-commit settlement handle cannot be reused")
        expect("authority_unavailable", lambda: port.prepare({"run_id": run_id}), "pre-commit settlement quarantined")
        live(proxy.advance_count == 1, "pre-commit quarantine never re-executes settlement")
        live(not hasattr(port, "gateway") and not hasattr(port, "send"),
             "settlement commit-unknown bridge structurally has zero dispatch capability")
    finally:
        for connection in connections:
            connection.close()
        close_world(world)


def live_writer_isolation_recheck() -> None:
    """A lock-wait insertion must be visible to the post-lock READ COMMITTED recheck."""
    world = open_world()
    holder = None
    try:
        run_id, _api = start(world)
        target = row(world, "SELECT effect_id::text FROM v29_cordis.effects "
                            "WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'", (run_id,))[0]
        with world.runtime.cursor() as cursor:
            cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        world.runtime.commit()

        holder = world.cluster.connect()
        with holder.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            cursor.fetchall()
        proxy = ConnectionProxy(world.runtime)
        lock_entered = threading.Event()
        proxy.before_lock_execute = lock_entered.set
        backend_pid = world.runtime.info.backend_pid
        outputs: list[Any] = []
        errors: list[BaseException] = []

        def lane() -> None:
            try:
                lane_port = SqlCordisDriverPort(proxy, world.reader)
                outputs.append(lane_port.prepare({"run_id": run_id}))
            except BaseException as exc:
                errors.append(exc)

        thread = threading.Thread(target=lane)
        thread.start()
        live(lock_entered.wait(timeout=5), "writer reaches advisory lock acquisition")
        deadline = time.monotonic() + 5
        waiting = False
        while time.monotonic() < deadline and not waiting:
            with world.bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pg_locks "
                               "WHERE pid=%s AND locktype='advisory' AND NOT granted", (backend_pid,))
                waiting = int(cursor.fetchone()[0]) > 0
            world.bootstrap.rollback()
            if not waiting:
                time.sleep(0.01)
        live(waiting, "writer is objectively waiting for the held advisory lock")
        facts = gc08.effect_row(world.bootstrap, target)
        gc08.seed_v25_settlement(world, facts, "responded_ok")
        holder.rollback()
        thread.join(timeout=10)
        live(not thread.is_alive() and not errors, "lock-wait writer lane finishes")
        live(outputs == [{"disposition": "no_work"}],
             "obligation committed during lock wait is visible to post-lock recheck")
        state = effect(world, target)
        live(state[0] == "ready" and int(state[1]) == 0 and int(state[2]) == 0,
             "post-lock no_work does not claim obligated effect")
    finally:
        if holder is not None:
            holder.rollback()
            holder.close()
        close_world(world)


def live_competition() -> None:
    """Backward-compatible lane name used by the M4 driver-core gate."""
    live_expiry_competition()


def live_expiry_competition() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
        port = new_port(world, legacy=True, lease_ms=1)
        prepared = port.prepare({"run_id": run_id})
        finish(world, port, prepared, ExecutionResult("known_not_sent"), "unsupported")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT pg_sleep(0.02)")
            cursor.fetchall()
        world.bootstrap.commit()
        proof = row(world, "SELECT lease_until < clock_timestamp(), lease_until IS NOT NULL, status, attempt, fence "
                           "FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id(prepared),))
        live(proof[0] is True and proof[1] is True and proof[2] == "claimed"
             and int(proof[3]) == 1 and int(proof[4]) == 1,
             "database clock proves lease expiry and attempt/fence remain independently unchanged")
        live(new_port(world).prepare({"run_id": run_id}) == {"disposition": "no_work"},
             "expired claimed effect is not automatically reclaimed")

        run_id, _api = start(world)
        second = world.cluster.connect(login=world.runtime_login)
        second_reader_inner = world.cluster.connect(login=world.reader_login)
        barrier = threading.Barrier(2)
        first_reader = SynchronizedObserver(world.reader, barrier)
        second_reader = SynchronizedObserver(second_reader_inner, barrier)
        outputs: list[Any] = []
        errors: list[BaseException] = []
        def lane(conn: Any, reader: Any) -> None:
            try:
                lane_port = SqlCordisDriverPort(conn, reader, legacy_finish=True)
                result = lane_port.prepare({"run_id": run_id})
                outputs.append(result["disposition"])
                if result["disposition"] == "prepared":
                    lane_port.finish({"handle": result["handle"], "result": ExecutionResult("known_not_sent")})
            except BaseException as exc:
                errors.append(exc)
        threads = [threading.Thread(target=lane, args=(world.runtime, first_reader)),
                   threading.Thread(target=lane, args=(second, second_reader))]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=30)
        live(not any(thread.is_alive() for thread in threads), "competition lanes terminate")
        live(not errors and sorted(outputs) == ["no_work", "prepared"],
             f"post-observation/pre-lock competition yields one fresh handle: {outputs} {errors}")
        live(new_port(world).prepare({"run_id": run_id}) == {"disposition": "no_work"},
             "competition loser cannot redispatch claimed effect")
        second.close(); second_reader_inner.close()
    finally:
        close_world(world)


def live_finish_negatives() -> None:
    world = open_world()
    try:
        # Genuine nonlegacy lane: a real prepared handle cannot be finished even
        # by the same bridge because the immutable construction-time lane is off.
        run_id, _api = start(world)
        plain = new_port(world)
        prepared = plain.prepare({"run_id": run_id})
        expect("unsupported", lambda: plain.finish({"handle": prepared["handle"],
               "result": ExecutionResult("send_uncertain")}),
               "nonlegacy prepared-handle finish is refused")
        state = effect(world, effect_id(prepared))
        live(state[0] == "claimed" and state[4] is None, "nonlegacy refusal writes no outcome")

        # Stale attempt/fence/target: test-only direct contradiction changes the
        # row after claim; finish must fail before invoking the writer again.
        run_id, _api = start(world)
        port = new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        with world.bootstrap.cursor() as cursor:
            cursor.execute("UPDATE v29_cordis.effects SET attempt=attempt+1, fence=fence+1 "
                           "WHERE effect_id=%s::uuid", (effect_id(prepared),))
        world.bootstrap.commit()
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "stale attempt/fence target fails before settle")
        state = effect(world, effect_id(prepared))
        live(state[0] == "claimed" and state[4] is None, "stale finish writes no outcome")

        # A valid external obligation introduced between prepare and finish is
        # not hidden by effect-only filtering; target revalidation fails closed.
        run_id, _api = start(world)
        port = new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        facts = gc08.effect_row(world.bootstrap, effect_id(prepared))
        gc08.seed_v25_settlement(world, facts, "responded_ok")
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "obligation introduced between prepare and finish fails closed")
        state = effect(world, effect_id(prepared))
        live(state[0] == "claimed" and state[4] is None, "obligation-window finish writes no outcome")

        # A cancelled target is likewise malformed for this claimed capability.
        run_id, api = start(world)
        port = new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        session_id = row(world, "SELECT session_id::text FROM v29_cordis.session_bindings "
                                "WHERE current_run_id=%s::uuid", (run_id,))[0]
        cancelled = api.cancel(session_id=session_id, expected_run_id=run_id,
                               expected_generation=1, request_key="m2d-cancel-" + uuid.uuid4().hex)
        live(cancelled["ok"], "cancel before finish commits")
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": model_success()}),
               "cancelled target fails closed")
    finally:
        close_world(world)


def live_refused_claim() -> None:
    world = open_world()
    try:
        run_id, _api = start(world)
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
                (unknown_id, hashlib.sha256(b"{}").hexdigest(), json.dumps(outcome),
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
        finish(world, port, prepared, ExecutionResult("send_uncertain", cleanup="unknown"))
        CordisSqlDriver(world.runtime, world.reader).refresh(run2)
        unknown_status = row(world, "SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid", (run2,))[0]
        live(unknown_status == "blocked_unknown", "unknown run status independently read back")
        live(port.prepare({"run_id": run2}) == {"disposition": "no_work"}, "blocked unknown run zero dispatch")

        # A final model success is a genuine terminal transition.  Read the
        # terminal status and terminal effect back independently before proving
        # that prepare cannot produce another dispatch.
        run3, _api = start(world)
        terminal_prepare = port.prepare({"run_id": run3})
        finish(world, port, terminal_prepare, model_success())
        CordisSqlDriver(world.runtime, world.reader).refresh(run3)
        terminal_status = row(world, "SELECT status, ended_at IS NOT NULL FROM v29_cordis.runs "
                                     "WHERE run_id=%s::uuid", (run3,))
        terminal_effect = effect(world, effect_id(terminal_prepare))
        live(terminal_status[0] == "terminal_success" and terminal_status[1] is True
             and terminal_effect[0] == "succeeded" and terminal_effect[5] is True,
             "terminal success run/effect independently read back")
        live(port.prepare({"run_id": run3}) == {"disposition": "no_work"}, "terminal success run zero dispatch")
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
            prepared = port.prepare({"run_id": run_id})
            live(prepared["disposition"] == "projection_only" and type(prepared["recovery"]) is ProjectionRecovery,
                 f"{mode} durable settle candidate has projection-only handoff")
            live("dispatch" not in prepared and "handle" not in prepared
                 and not hasattr(port, "gateway") and not hasattr(port, "send"),
                 f"{mode} recovery exercised path structurally has no dispatch capability")
            before_projector = effect(world, step.effect_id)
            live(before_projector[0] == "claimed" and before_projector[4] is None and before_projector[5] is False,
                 f"{mode} projection handoff itself changes no settlement state")
            projector = SettlementProjectionWriter(CordisSqlDriver(world.runtime, world.reader))
            projected = projector.project_effect(run_id, prepared["recovery"].effect_id,
                                                 dict(prepared["recovery"].token))
            if mode == "valid":
                live(projected.disposition == "committed", "GC-08 valid sample projects through existing writer")
                live(effect(world, step.effect_id)[0] == "succeeded", "valid projection persists real terminal effect")
            else:
                live(projected.disposition == "refused", "GC-08 mismatched sample refuses")
                live(effect(world, step.effect_id)[0] == "claimed", "refused projection leaves claim unchanged")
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
        before = effect(world, facts["effect_id"])
        port = new_port(world, legacy=True)
        result = port.prepare({"run_id": run_id})
        after = effect(world, facts["effect_id"])
        live(result == {"disposition": "no_work"}, "ready effect with existing obligation is never redispatched")
        live(before == after and after[0] == "ready" and int(after[1]) == 0 and int(after[2]) == 0
             and after[4] is None and after[5] is False,
             "obligation-ready effect facts remain independently unchanged")
        live(not hasattr(port, "gateway") and not hasattr(port, "send"),
             "obligation-ready exercised path structurally has no dispatch capability")
    finally:
        close_world(world)


def live_ambiguous_and_permissions() -> None:
    """Backward-compatible lane name used by the M4 driver-core gate."""
    live_ambiguous_permissions_and_database()


def live_ambiguous_permissions_and_database() -> None:
    world = open_world()
    try:
        run_id, _driver, step = gc08.claim_tool_step(world)
        facts = gc08.effect_row(world.bootstrap, step.effect_id)
        gc08.seed_v25_settlement(world, facts, "responded_ok")
        gc08.seed_v25_settlement(world, facts, "responded_ok", execution_suffix="ambiguous")
        port = new_port(world)
        expect("invalid_reply", lambda: port.prepare({"run_id": run_id}), "ambiguous durable facts fail closed")
        observer = fx.open_login(world.cluster, "v29_operator")
        try:
            expect("authority_unavailable", lambda: SqlCordisDriverPort(world.runtime, observer.connection),
                   "operator observer profile rejected")
        finally:
            observer.connection.close()

        # A fully migrated second database is a valid ACL shape but objectively
        # not the writer's database/postmaster; construction must still refuse.
        cluster2 = migrations.ScratchCluster.create(str(uuid.uuid4()), "m2d-other-db")
        try:
            bootstrap2 = cluster2.connect()
            registry = migrations._load_step_registry(profile="g4v2")
            migrations._apply_registered_steps(bootstrap2, registry)
            reader2 = fx.open_login(cluster2, "v29_readonly")
            try:
                expect("authority_unavailable", lambda: SqlCordisDriverPort(world.runtime, reader2.connection),
                       "same-shaped observer in another database rejected")
            finally:
                reader2.connection.close(); bootstrap2.close()
        finally:
            cluster2.destroy()
            live(migrations._cleanup_proof_ok(cluster2.cleanup_proof), "cross-database scratch cleanup complete")
    finally:
        close_world(world)


def live_g4_negative() -> None:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "m2d-g4-negative")
    try:
        bootstrap = cluster.connect()
        registry = migrations._load_step_registry(profile="g4")
        migrations._apply_registered_steps(bootstrap, registry)
        runtime = fx.open_login(cluster, "v29_runtime")
        reader = fx.open_login(cluster, "v29_readonly")
        try:
            expect("authority_unavailable", lambda: SqlCordisDriverPort(runtime.connection, reader.connection),
                   "g4 without migration 12 has no fallback")
        finally:
            runtime.connection.close(); reader.connection.close(); bootstrap.close()
    finally:
        cluster.destroy()
        live(migrations._cleanup_proof_ok(cluster.cleanup_proof), "g4 negative scratch cleanup complete")


def run_static() -> None:
    static_wire_and_authority()
    static_prepare()
    static_busy_and_bad_rows()
    static_commit_unknown()
    static_projection_only()
    static_finish_mappings()
    static_finish_rollback_and_permissions()


def main() -> int:
    global LIVE_ACTIVE
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run_static()
    if args.live:
        LIVE_ACTIVE = True
        live_model_tool_success()
        live_tool_error()
        live_error_and_unknown()
        live_commit_ack_boundary()
        live_writer_isolation_recheck()
        live_expiry_competition()
        live_finish_negatives()
        live_refused_claim()
        live_foreign_cancel_terminal()
        live_projection_recovery()
        live_ready_obligation()
        live_ambiguous_permissions_and_database()
        live_g4_negative()
        print(f"[evidence] m2-driver-live profile=g4v2 applied={LAST_APPLIED} digest_readback=exact")
        print(f"[evidence] m2-driver-cleanup {LAST_CLEANUP}")
    print(f"PASS static_cases={STATIC_CASES} live_cases={LIVE_CASES} mode={'live' if args.live else 'static'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL static_cases={STATIC_CASES} live_cases={LIVE_CASES}: {type(exc).__name__}: {exc}")
        raise
