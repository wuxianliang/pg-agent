#!/usr/bin/env python3
"""V29 M4 gate for the four driver-core-v2 sub-claims.

All external callbacks are fake.  Live cases use disposable PostgreSQL through
the existing g4v2 fixture, and every callback proves writer/observer IDLE.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_m2_driver_port as m2
import v29.migrations as migrations
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.cordis.sql_port_boundary import PortError

STATIC_CASES = 0
LIVE_CASES = 0


def check(condition: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def live_check(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    if not condition:
        raise AssertionError(label)


def expect(code: str, callback: Callable[[], Any], label: str, *, live: bool = False) -> PortError:
    try:
        callback()
    except PortError as exc:
        (live_check if live else check)(exc.code == code, f"{label}: {exc.code} != {code}")
        return exc
    (live_check if live else check)(False, f"{label}: expected {code}")
    raise AssertionError("unreachable")


def capture_m2(callback: Callable[[], Any]) -> Any:
    """Execute M2 assertions and account for them independently in this gate."""
    global STATIC_CASES, LIVE_CASES
    static_before = m2.STATIC_CASES
    live_before = m2.LIVE_CASES
    value = callback()
    live_delta = m2.LIVE_CASES - live_before
    STATIC_CASES += m2.STATIC_CASES - static_before - live_delta
    LIVE_CASES += live_delta
    return value


def start_run(world: Any) -> str:
    run_id, _api = capture_m2(lambda: m2.start(world))
    return run_id


def fake_result(world: Any, run_id: str, prepared: Mapping[str, Any]) -> Any:
    return capture_m2(lambda: m2.fake_gateway(world, run_id, prepared))


def close_world(world: Any) -> None:
    m2.close_world(world)
    live_check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof), "scratch cleanup proof")


def child_ids(world: Any, parent: str) -> list[str]:
    value = m2.row(world, "SELECT coalesce(jsonb_agg(effect_id::text ORDER BY ordinal),'[]'::jsonb) "
                          "FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid", (parent,))
    return list(value[0])


def effect_state(world: Any, effect_id: str) -> tuple[Any, ...]:
    value = m2.row(world, "SELECT status, attempt, fence, claim_owner, outcome, settled_at IS NOT NULL "
                          "FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    live_check(value is not None, "independent effect readback exists")
    return value


def run_snapshot(world: Any, run_id: str) -> tuple[Any, ...]:
    return m2.row(world, "SELECT status, state, remaining_steps, result, revision, ended_at IS NOT NULL "
                         "FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))


def event_count(world: Any, effect_id: str) -> int:
    return int(m2.row(world, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid",
                      (effect_id,))[0])


def good_result() -> Any:
    return m2.ExecutionResult("responded_ok", value={
        "text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None,
    })


def mutated_reply(payload: bytes, **changes: Any) -> bytes:
    value = parse_canonical_json(payload)
    value.update(changes)
    return canonical_json_bytes(value)


def static_finish_reply_faults() -> None:
    for mode in ("emitted", "replay", "revision", "error_after_write"):
        port, writer, _reader = m2.static_port(legacy=True)
        prepared = port.prepare({"run_id": m2.RUN})
        invented = str(uuid.uuid4())
        if mode == "emitted":
            writer.reply = mutated_reply(m2.settle_reply(), emitted=[invented])
        elif mode == "replay":
            writer.reply = m2.settle_reply(disposition="replay")
        elif mode == "revision":
            writer.reply = mutated_reply(m2.settle_reply(), revision=1)
        else:
            writer.apply_outcome_on_error = True
            writer.reply = m2.error_reply("stale_claim")
        expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": good_result()}),
               f"static {mode} reply mismatch")
        check(writer.commit_count == 1, f"static {mode} never reaches settle commit")
        check(writer.rollback_count >= 1 and writer.get_transaction_status() == 0,
              f"static {mode} rolls back IDLE")
        check(writer.last_outcome is not None, f"static {mode} fault follows a real fake-writer transition")


def static_finish_reverse_controls() -> None:
    port, writer, _reader = m2.static_port(legacy=True)
    prepared = port.prepare({"run_id": m2.RUN})
    writer.reply = m2.settle_reply()
    settled = port.finish({"handle": prepared["handle"], "result": good_result()})
    check(settled["disposition"] == "settled" and settled["receipt"]["emitted"] == [],
          "truthful static reply commits")
    check(writer.commit_count == 2 and writer.get_transaction_status() == 0,
          "truthful static control commits once and returns IDLE")

    port, writer, _reader = m2.static_port(legacy=True)
    prepared = port.prepare({"run_id": m2.RUN})
    writer.reply = m2.error_reply("receipt_conflict")
    refused = port.finish({"handle": prepared["handle"], "result": good_result()})
    check(refused == {"disposition": "refused", "code": "receipt_conflict"},
          "genuine zero-write domain refusal remains valid")
    check(writer.last_outcome is None and writer.commit_count == 2,
          "genuine refusal rereads unchanged claim before commit")


def static_boundary_contract() -> None:
    port, writer, _reader = m2.static_port(legacy=True)
    prepared = port.prepare({"run_id": m2.RUN})
    dict_handle = {"run_id": m2.RUN, "effect_id": m2.EFFECT,
                   "token": dict(prepared["handle"].token)}
    expect("invalid_handle", lambda: port.finish({"handle": dict_handle, "result": good_result()}),
           "dict fake handle/token is not a capability")
    expect("invalid_request", lambda: port.finish({"handle": prepared["handle"],
           "result": {"v": 1, "class": "success", "claim": dict(prepared["handle"].token),
                      "body": {"kind": "model_call", "result": {}}}}),
           "arbitrary settlement envelope is not an ExecutionResult")
    check(writer.commit_count == 1, "fake handle/envelope performs no settle commit")

    source = (ROOT / "v29/runtime/cordis_sql_driver.py").read_text()
    finish = source[source.index("    def finish(self"):]
    advance_at = finish.index("self._advance(handle.effect_id")
    validate_at = finish.index("self._validate_finish_state(handle, outcome, response)")
    commit_at = finish.index("self._commit(self.connection, handle.run_id, FINISH_OPERATION")
    check(advance_at < validate_at < commit_at, "finish reread/compare precedes commit")
    check("if \"error\" not in response and response[\"disposition\"]" not in finish,
          "error replies cannot bypass transaction-local reread")
    for token in ("DRIVER_FINISH_EFFECT_SQL", "DRIVER_FINISH_SUCCESSORS_SQL", "DRIVER_FINISH_PINS_SQL"):
        check(token in source, f"missing protected reread {token}")
    design = (ROOT / "docs/designs/v29-g2-driver-core-v2.md").read_text()
    for token in ("v29-g2-driver-core-v2", "port_protocols.driver_port", "driver_v2.prepare_claim",
                  "driver_v2.prepare_recovery", "driver_v2.finish_legacy", "driver_v2.boundary",
                  "GC-08", "D-M2-01", "D-M2-02", "known_not_sent", "projection_only"):
        check(token in design, f"design contract missing {token}")


def live_finish_fault_and_reverse() -> None:
    invented = str(uuid.uuid4())

    class InventedSuccessorCursor(migrations.psycopg2.extensions.cursor):
        def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
            self.replace_reply = sql == "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"
            return super().execute(sql, params)

        def fetchone(self) -> Any:
            row = super().fetchone()
            if row is None or not getattr(self, "replace_reply", False):
                return row
            reply = parse_canonical_json(bytes(row[0]))
            if reply.get("disposition") == "committed":
                reply["emitted"] = [invented]
                return (memoryview(canonical_json_bytes(reply)),)
            return row

    world = m2.open_world()
    try:
        run_id = start_run(world)
        port = m2.new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        result = fake_result(world, run_id, prepared)
        parent = prepared["handle"].effect_id
        before_run = run_snapshot(world, run_id)
        world.runtime.cursor_factory = InventedSuccessorCursor
        try:
            expect("invalid_reply", lambda: port.finish({"handle": prepared["handle"], "result": result}),
                   "live poisoned emitted reply", live=True)
        finally:
            world.runtime.cursor_factory = None
        state = effect_state(world, parent)
        live_check(state[0] == "claimed" and state[4] is None and state[5] is False,
                   "poisoned reply rolls back to the original unsettled claim")
        live_check(child_ids(world, parent) == [], "poisoned reply publishes no real successor")
        live_check(m2.row(world, "SELECT EXISTS (SELECT 1 FROM v29_cordis.effects WHERE effect_id=%s::uuid)",
                          (invented,))[0] is False, "invented successor is absent after rollback")
        live_check(run_snapshot(world, run_id) == before_run,
                   "precommit rollback restores the complete run snapshot")
        live_check(event_count(world, parent) == 0, "precommit rollback publishes no event receipt")
        live_check(world.runtime.get_transaction_status() == 0 and world.reader.get_transaction_status() == 0,
                   "fault exit leaves both connections IDLE")
        expect("invalid_handle", lambda: port.finish({"handle": prepared["handle"], "result": result}),
               "fault consumes the one-use handle", live=True)
    finally:
        close_world(world)

    world = m2.open_world()
    try:
        run_id = start_run(world)
        port = m2.new_port(world, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        result = fake_result(world, run_id, prepared)
        settled = port.finish({"handle": prepared["handle"], "result": result})
        parent = prepared["handle"].effect_id
        actual = child_ids(world, parent)
        live_check(settled["disposition"] == "settled", "genuine reply reverse control settles")
        live_check(bool(actual) and settled["receipt"]["emitted"] == actual,
                   "genuine reply exactly matches persisted successor IDs")
        live_check(effect_state(world, parent)[0] == "succeeded", "reverse control persists success")
        live_check(event_count(world, parent) == 1, "reverse control has exactly one event receipt")
    finally:
        close_world(world)


def live_restart_handle_isolation() -> None:
    world = m2.open_world()
    restarted_runtime = None
    restarted_reader = None
    try:
        run_id = start_run(world)
        original = m2.new_port(world, legacy=True)
        prepared = original.prepare({"run_id": run_id})
        restarted_runtime = world.cluster.connect(login=world.runtime_login)
        restarted_reader = world.cluster.connect(login=world.reader_login)
        # New connections and a new bridge registry simulate process restart;
        # neither the handle nor either connection is carried across it.
        restarted = m2.SqlCordisDriverPort(restarted_runtime, restarted_reader, legacy_finish=True)
        expect("invalid_handle", lambda: restarted.finish({
            "handle": prepared["handle"], "result": m2.ExecutionResult("known_not_sent"),
        }), "restart cannot consume an old sendable handle", live=True)
        live_check(restarted.prepare({"run_id": run_id}) == {"disposition": "no_work"},
                   "restart does not reclaim or redispatch the claimed effect")
        live_check(effect_state(world, prepared["handle"].effect_id)[0] == "claimed",
                   "restart isolation leaves the original claim intact")
    finally:
        if restarted_runtime is not None:
            restarted_runtime.close()
        if restarted_reader is not None:
            restarted_reader.close()
        close_world(world)


class RealCommitFault:
    """Arm only settle commit; before=rollback on close, after=commit then lost ACK."""
    def __init__(self, connection: Any, mode: str) -> None:
        self.connection = connection
        self.mode = mode
        self.armed = False
        self.fault_calls = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self.connection, name)

    def cursor(self) -> Any:
        return self.connection.cursor()

    def commit(self) -> None:
        if not self.armed:
            self.connection.commit()
            return
        self.fault_calls += 1
        if self.mode == "before":
            self.connection.close()  # real server-side rollback of the open writer transaction
            raise RuntimeError("injected pre-commit connection loss")
        self.connection.commit()
        raise RuntimeError("injected ACK loss after real commit")


def live_commit_unknown_one(mode: str) -> None:
    world = m2.open_world()
    try:
        run_id = start_run(world)
        transport = RealCommitFault(world.runtime, mode)
        port = m2.new_port(world, transport, legacy=True)
        prepared = port.prepare({"run_id": run_id})
        result = fake_result(world, run_id, prepared)
        parent = prepared["handle"].effect_id
        transport.armed = True
        error = expect("commit_unknown", lambda: port.finish({"handle": prepared["handle"], "result": result}),
                       f"real {mode} commit ACK loss", live=True)
        live_check(not port.connection_usable and error.terminal is True,
                   f"{mode} ACK loss discards writer and quarantines run")
        expect("authority_unavailable", lambda: port.prepare({"run_id": run_id}),
               f"{mode} ACK loss has no automatic retry", live=True)
        live_check(transport.fault_calls == 1, f"{mode} ACK loss attempts exactly one settle commit")
        state = effect_state(world, parent)
        children = child_ids(world, parent)
        events = event_count(world, parent)
        if mode == "before":
            live_check(state[0] == "claimed" and state[4] is None and state[5] is False,
                       "uncommitted ACK loss independently observes original claim")
            live_check(children == [] and events == 0,
                       "uncommitted ACK loss has no successor or durable event")
        else:
            live_check(state[0] == "succeeded" and state[4] is not None and state[5] is True,
                       "committed ACK loss independently observes settled effect/outcome")
            live_check(len(children) == 1 and events == 1,
                       "committed ACK loss has exactly one successor and event, never a replay")
        live_check(run_snapshot(world, run_id)[0] == "running",
                   f"{mode} ACK loss independent run observation is consistent")
    finally:
        close_world(world)


def live_commit_unknown_boundary() -> None:
    live_commit_unknown_one("before")
    live_commit_unknown_one("after")


def live_expired_claim_not_reclaimed() -> None:
    world = m2.open_world()
    try:
        run_id = start_run(world)
        port = m2.SqlCordisDriverPort(world.runtime, world.reader, lease_ms=1)
        prepared = port.prepare({"run_id": run_id})
        live_check(prepared["disposition"] == "prepared", "one-millisecond claim is prepared")
        effect_id = prepared["handle"].effect_id
        m2.row(world, "SELECT pg_sleep(0.02)", ())
        expired = m2.row(world, "SELECT lease_until <= clock_timestamp() FROM v29_cordis.effects "
                                "WHERE effect_id=%s::uuid", (effect_id,))[0]
        live_check(expired is True, "claim lease is actually expired in database time")
        live_check(m2.new_port(world).prepare({"run_id": run_id}) == {"disposition": "no_work"},
                   "expired claimed effect is not reclaimed or redispatched")
        state = effect_state(world, effect_id)
        live_check(state[0] == "claimed" and state[1] == prepared["handle"].token["attempt"]
                   and state[2] == prepared["handle"].token["fence"],
                   "expiry leaves claim token and state untouched")
    finally:
        close_world(world)


STATIC_LANES: dict[str, list[Callable[[], Any]]] = {
    "driver_v2.prepare_claim": [m2.static_wire_and_authority, m2.static_prepare],
    "driver_v2.prepare_recovery": [m2.static_projection_only],
    "driver_v2.finish_legacy": [m2.static_finish_mappings, m2.static_finish_rollback_and_permissions,
                                 static_finish_reply_faults, static_finish_reverse_controls],
    "driver_v2.boundary": [m2.static_busy_and_bad_rows, m2.static_commit_unknown, static_boundary_contract],
}

LIVE_LANES: dict[str, list[Callable[[], Any]]] = {
    "driver_v2.prepare_claim": [m2.live_refused_claim, m2.live_foreign_cancel_terminal,
                                 m2.live_competition, m2.live_ready_obligation,
                                 m2.live_ambiguous_and_permissions, m2.live_g4_negative,
                                 live_expired_claim_not_reclaimed],
    "driver_v2.prepare_recovery": [m2.live_projection_recovery],
    "driver_v2.finish_legacy": [m2.live_model_tool_success, m2.live_tool_error, m2.live_error_and_unknown,
                                 live_finish_fault_and_reverse, live_restart_handle_isolation],
    "driver_v2.boundary": [live_commit_unknown_boundary],
}

LANE_ORDER = ("driver_v2.prepare_claim", "driver_v2.prepare_recovery",
              "driver_v2.finish_legacy", "driver_v2.boundary")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    for name in LANE_ORDER:
        for callback in STATIC_LANES[name]:
            if callback.__module__ == m2.__name__:
                capture_m2(callback)
            else:
                callback()
        if args.live:
            for callback in LIVE_LANES[name]:
                if callback.__module__ == m2.__name__:
                    capture_m2(callback)
                else:
                    callback()
        print(f"[lane] {name} pass")
    print(f"[counts] static_cases={STATIC_CASES} live_cases={LIVE_CASES}")
    print(f"[passed] g2-driver-core-v2; live={'yes' if args.live else 'no'}; lanes=4; "
          f"cleanup={'pass' if args.live else 'not_applicable'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
