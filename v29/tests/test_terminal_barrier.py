#!/usr/bin/env python3
"""V29 G4 terminal barrier gate: durable stages, successor linearization, debts."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from v29.contracts.envelope import canonical_json_bytes
from v29.runtime.barrier import (
    BARRIER_STAGES, BarrierIntegrityError, TerminalCommitBarrier,
    barrier_digest, snapshot_digest, stage_input_digest, stage_receipt_digest,
)
from v29.runtime.gateway import FakeProviderGateway
from v29.runtime.worker import RuntimeWorker
import test_agent_loop as ag

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _final_model(dispatch, context):
    return {"text": "done", "tool_calls": [], "interaction": None,
            "final": True, "usage": None}


def _drive_terminal(world, api, driver, *, steps: int = 2, barrier=None):
    start = ag._start(api, world.runtime_login, world.runner_fiber, steps=steps)
    gateway = FakeProviderGateway(model_handler=_final_model)
    worker = RuntimeWorker(driver, gateway, max_steps=2,
                           terminal_barrier=barrier, barrier_port=driver)
    result = worker.drive(start["run_id"], run_barrier=barrier is not None)
    return start, result, gateway


def _one_debt(observer, run_id: str) -> str | None:
    with observer.cursor() as cursor:
        cursor.execute("SELECT debt_id::text FROM v29_cordis.debts WHERE run_id=%s::uuid "
                       "ORDER BY created_at LIMIT 1", (run_id,))
        row = cursor.fetchone()
    observer.rollback()
    return None if row is None else row[0]


def _run_row(observer, run_id: str):
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT status, driving_generation, ended_at IS NOT NULL, "
            "terminal_digest, result FROM v29_cordis.runs WHERE run_id=%s::uuid",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    return row


def _counts(observer, run_id: str):
    with observer.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.successor_readiness WHERE run_id=%s::uuid", (run_id,))
        readiness = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='barrier'", (run_id,))
        barrier_effects = cursor.fetchone()[0]
        cursor.execute("SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s::uuid", (run_id,))
        events = cursor.fetchone()[0]
    observer.rollback()
    return readiness, barrier_effects, events


def _insert_blocking_debt(observer, run_id: str) -> str:
    debt_id = str(uuid.uuid4())
    with observer.cursor() as cursor:
        cursor.execute("SET ROLE v29_cordis_executor")
        cursor.execute(
            "INSERT INTO v29_cordis.debts(debt_id, kind, state, principal, run_id, reason_code) "
            "VALUES(%s::uuid, 'execution', 'open', 'g4-fixture', %s::uuid, 'g4_blocking')",
            (debt_id, run_id),
        )
        cursor.execute("RESET ROLE")
    observer.commit()
    return debt_id


def _insert_live_pin(observer, run_id: str) -> str:
    pin_id = str(uuid.uuid4())
    with observer.cursor() as cursor:
        cursor.execute("SET ROLE v29_cordis_executor")
        cursor.execute(
            "INSERT INTO v29_cordis.pins(pin_id, consumer_run_id, key, contribution_id, "
            " provider_fiber_id, provider_episode_id, provider_epoch, contract_digest, frozen_descriptor) "
            "SELECT %s::uuid, %s::uuid, c.key, c.contribution_id, c.fiber_id, c.episode_id, "
            "       e.epoch, c.contract_digest, c.descriptor "
            "  FROM v29_cordis.contributions c "
            "  JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id "
            " WHERE c.key='slot:model:main' AND c.released_at IS NULL LIMIT 1",
            (pin_id, run_id),
        )
        cursor.execute("RESET ROLE")
    observer.commit()
    return pin_id


def _resolve_debt(world, debt_id: str, kind: str, ref: str):
    request = canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1", "v": 1,
        "principal": "operator", "request_key": "g4-barrier-" + ref,
        "method": "debt_resolve",
        "payload": {"debt_id": debt_id, "resolution_kind": kind,
                    "resolution_ref": ref, "evidence_ref": "g4-barrier-evidence"},
    })
    with world.operator.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        response = json.loads(bytes(cursor.fetchone()[0]).decode())
    world.operator.commit()
    return response


def _static() -> None:
    check(BARRIER_STAGES == ("drain", "recheck", "assemble", "publish",
                             "teardown", "ready_for_successor"),
          "six barrier stages keep the design order")
    event_modes = ("emit", "parallel", "serial", "bail", "waterfall")
    check(not (set(BARRIER_STAGES) & set(event_modes)),
          "barrier stages are disjoint from Cordis event modes")
    sample = {"run_id": str(uuid.uuid4()), "stage": "drain"}
    check(stage_input_digest(sample) == hashlib.sha256(
        b"v29.barrier-input.v1\x00" + canonical_json_bytes(sample)).hexdigest(),
        "stage input digest domain prefix")
    check(stage_receipt_digest(sample["run_id"], "drain", "a" * 64, "b" * 36) == hashlib.sha256(
        b"v29.barrier-stage.v1\x00" + canonical_json_bytes({
            "run_id": sample["run_id"], "stage": "drain",
            "stage_input_digest": "a" * 64, "effect_id": "b" * 36})).hexdigest(),
        "stage receipt digest domain prefix")
    check(barrier_digest(sample["run_id"], "c" * 64, [], [], True) == hashlib.sha256(
        b"v29.barrier.v1\x00" + canonical_json_bytes({
            "run_id": sample["run_id"], "terminal_digest": "c" * 64,
            "ordered_stage_receipts": [], "debt_ids": [], "ready": True})).hexdigest(),
        "barrier digest domain prefix")
    check(snapshot_digest({"status": "terminal_success"}) == hashlib.sha256(
        b"v29.snapshot.v1\x00" + canonical_json_bytes({"status": "terminal_success"})).hexdigest(),
        "snapshot digest domain prefix")
    tree = ast.parse((ROOT / "v29/runtime/barrier.py").read_text())
    imports = {node.names[0].name.split(".")[0] for node in ast.walk(tree)
               if isinstance(node, ast.Import)}
    imports |= {node.module.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module}
    check("psycopg2" not in imports and "v27" not in imports,
          "barrier does not import the old runtime or database driver")
    manifest = ag.migrations._load_g4_guarded_ddl_manifest()
    names = {entry["name"] for entry in manifest["functions"]}
    check("v29_cordis.barrier_stage" in names, "step 9 declares the persistent barrier entrypoint")
    check("v29_cordis.session_refresh_run" in names, "step 9 declares run refresh")


def _live() -> None:
    world = ag._open_world()
    try:
        api = ag.SessionAPI(ag.SqlSessionPort(world.runtime), incarnation_id="g4-barrier-inc")
        driver = ag.SqlDriver(world.runtime, world.bootstrap)
        barrier = TerminalCommitBarrier()

        # 1. worker integration: terminal publication through all six stages.
        start, result, _gateway = _drive_terminal(world, api, driver, barrier=barrier)
        run_id = start["run_id"]
        check(result["terminal"] and result["barrier"] is not None
              and result["barrier"].successor_allowed,
              "worker drives the terminal run through a complete barrier")
        check(result["barrier"].steps == BARRIER_STAGES,
              "worker executes the fixed six-stage order")
        row = _run_row(world.bootstrap, run_id)
        check(row[3] == result["barrier"].terminal_digest,
              "published terminal_digest equals the barrier witness")
        readiness, barrier_effects, events = _counts(world.bootstrap, run_id)
        check(readiness == 6 and barrier_effects == 6,
              "six successor_readiness stages and six barrier effects exist")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid "
                           "AND kind IN ('dispatch','listener_call')", (run_id,))
            check(cursor.fetchone()[0] == 0,
                  "terminal barrier creates no event-dispatch children")
            cursor.execute("SELECT count(*) FROM v29_cordis.successor_readiness "
                           "WHERE run_id=%s::uuid AND ready", (run_id,))
            check(cursor.fetchone()[0] == 1, "only ready_for_successor is ready")
        world.bootstrap.rollback()
        replay = barrier.execute(run_id, driver)
        check(replay.successor_allowed and replay.steps == BARRIER_STAGES,
              "barrier replay is idempotent")
        readiness2, barrier_effects2, events2 = _counts(world.bootstrap, run_id)
        check((readiness2, barrier_effects2, events2) == (readiness, barrier_effects, events),
              "barrier replay writes no second witness/effect/event")

        # 2. terminal successor steer requires readiness and linearizes one successor.
        term_start, term_result, _ = _drive_terminal(world, api, driver)
        old_run = term_start["run_id"]
        old_cursor = api.poll(term_start["session_id"])["cursor"]
        row = _run_row(world.bootstrap, old_run)
        expected_generation = row[1]
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.runs")
            runs_before = cursor.fetchone()[0]
            cursor.execute("SELECT current_run_id::text, binding_generation FROM v29_cordis.session_bindings "
                           "WHERE session_id=%s::uuid", (term_start["session_id"],))
            binding_before = cursor.fetchone()
        world.bootstrap.rollback()
        steer_key = "g4-terminal-steer-" + uuid.uuid4().hex
        early = api.steer(session_id=term_start["session_id"], instruction="continue",
                          expected_run_id=old_run, expected_generation=expected_generation,
                          successor_input={"text": "next"}, successor_budget={"steps": 2},
                          request_key=steer_key)
        check(not early["ok"] and early["disposition"] == "stale"
              and early["error"]["code"] == "teardown_pending",
              "terminal steer before readiness is stale/teardown_pending")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.runs")
            check(cursor.fetchone()[0] == runs_before, "early terminal steer creates no run")
            cursor.execute("SELECT current_run_id::text, binding_generation FROM v29_cordis.session_bindings "
                           "WHERE session_id=%s::uuid", (term_start["session_id"],))
            check(cursor.fetchone() == binding_before, "early terminal steer creates no binding write")
        world.bootstrap.rollback()
        check(barrier.execute(old_run, driver).successor_allowed,
              "old run barrier completes before successor")
        accepted = api.steer(session_id=term_start["session_id"], instruction="continue",
                             expected_run_id=old_run, expected_generation=expected_generation,
                             successor_input={"text": "next"}, successor_budget={"steps": 2},
                             request_key=steer_key)
        check(accepted["ok"] and accepted["disposition"] == "committed"
              and accepted["binding_generation"] == binding_before[1] + 1,
              "terminal steer creates one successor and increments binding generation")
        successor_run = accepted["run_id"]
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT current_run_id::text, binding_generation FROM v29_cordis.session_bindings "
                           "WHERE session_id=%s::uuid", (term_start["session_id"],))
            check(cursor.fetchone() == (successor_run, accepted["binding_generation"]),
                  "binding switches to the successor in the same authority transaction")
            cursor.execute("SELECT count(*) FROM v29_cordis.runs")
            check(cursor.fetchone()[0] == runs_before + 1,
                  "exactly one successor run exists")
            cursor.execute("SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid "
                           "AND kind='model_call' AND status='ready'", (successor_run,))
            check(cursor.fetchone()[0] == 1, "successor starts with one ready model effect")
        world.bootstrap.rollback()
        again = api.steer(session_id=term_start["session_id"], instruction="continue",
                          expected_run_id=old_run, expected_generation=expected_generation,
                          successor_input={"text": "next"}, successor_budget={"steps": 2},
                          request_key=steer_key)
        check(again["disposition"] == "replay" and again["run_id"] == successor_run,
              "terminal steer exact replay returns the original successor")
        redirected = api.poll(term_start["session_id"], old_cursor)
        check(not redirected["ok"] and redirected["disposition"] == "stale"
              and redirected["error"]["code"] == "redirected",
              "a cursor from the old run/binding is redirected after successor switch")

        # 3. blocking debt stops ready_for_successor until all states resolve.
        debt_start, _debt_result, _ = _drive_terminal(world, api, driver)
        debt_run = debt_start["run_id"]
        debt_id = _insert_blocking_debt(world.bootstrap, debt_run)
        blocked = barrier.execute(debt_run, driver)
        check(blocked.state == "blocked" and len(blocked.steps) == 5,
              "blocking debt stops before ready_for_successor")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.successor_readiness "
                           "WHERE run_id=%s::uuid AND stage='ready_for_successor'", (debt_run,))
            check(cursor.fetchone()[0] == 0, "blocked ready stage wrote no witness")
        world.bootstrap.rollback()
        check(_resolve_debt(world, debt_id, "accepted_unknown",
                            "accepted-" + uuid.uuid4().hex[:8])["disposition"] == "committed",
              "operator accepts the unknown risk")
        accepted_blocked = barrier.execute(debt_run, driver)
        check(accepted_blocked.state == "blocked",
              "accepted_unknown still blocks ready_for_successor")
        check(_resolve_debt(world, debt_id, "resolved",
                            "resolved-" + uuid.uuid4().hex[:8])["disposition"] == "committed",
              "operator resolves the blocking debt")
        final = barrier.execute(debt_run, driver)
        check(final.state == "complete", "resolved debt permits the ready stage")
        check(final.debt_ids == (debt_id,), "ready freezes the run debt id")

        # 4. teardown uncertainty is durable and reusable after the pin is released.
        tear_start, _tear_result, _ = _drive_terminal(world, api, driver)
        tear_run = tear_start["run_id"]
        pin_id = _insert_live_pin(world.bootstrap, tear_run)
        uncertain = barrier.execute(tear_run, driver)
        check(uncertain.state == "teardown_uncertain" and len(uncertain.steps) == 4,
              "a live run pin makes teardown uncertain after publication")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.successor_readiness "
                           "WHERE run_id=%s::uuid AND stage IN ('teardown','ready_for_successor')",
                           (tear_run,))
            check(cursor.fetchone()[0] == 0,
                  "teardown_uncertain wrote no teardown/ready witness")
            cursor.execute("SET ROLE v29_cordis_executor")
            cursor.execute("UPDATE v29_cordis.pins SET released_at=clock_timestamp() "
                           "WHERE pin_id=%s::uuid", (pin_id,))
            cursor.execute("RESET ROLE")
        world.bootstrap.commit()
        recovered = barrier.execute(tear_run, driver)
        check(recovered.state == "complete",
              "releasing the original resource identity completes teardown")

        # 5. blocked_unknown -> terminal_blocked crosses the barrier only after debt resolution.
        def unknown_model(dispatch, context):
            return {"text": "use unknown tool", "final": False, "interaction": None,
                    "usage": None,
                    "tool_calls": [{"call_id": "barrier-unknown", "key": "slot:tools:main",
                                    "args": {}}]}

        def unknown_tool(dispatch, context):
            raise RuntimeError("scripted uncertainty")

        unknown_start = ag._start(api, world.runtime_login, world.runner_fiber, steps=3)
        unknown_result = RuntimeWorker(
            driver,
            FakeProviderGateway(model_handler=unknown_model,
                                tool_handlers={"slot:tools:main": unknown_tool,
                                               "slot:tools:second": unknown_tool}),
            max_steps=4,
        ).drive(unknown_start["run_id"])
        check(unknown_result["blocked_unknown"], "unknown tool blocks before terminal publication")
        debt_id = _one_debt(world.bootstrap, unknown_start["run_id"])
        check(debt_id is not None, "blocked run has a debt id")
        check(_resolve_debt(world, debt_id, "accepted_unknown",
                            "barrier-accepted-" + uuid.uuid4().hex[:8])["disposition"] == "committed",
              "accepted_unknown resolution commits")
        check(_resolve_debt(world, debt_id, "resolved",
                            "barrier-resolved-" + uuid.uuid4().hex[:8])["disposition"] == "committed",
              "resolved debt commits")
        driver.refresh(unknown_start["run_id"])
        blocked_observed = driver.observe(unknown_start["run_id"])
        check(blocked_observed.terminal and blocked_observed.status == "terminal_blocked",
              "resolved unknown reaches terminal_blocked")
        blocked_barrier = barrier.execute(unknown_start["run_id"], driver)
        check(blocked_barrier.state == "complete"
              and blocked_barrier.debt_ids == (debt_id,),
              "terminal_blocked can cross the full barrier with its debt witness")
    finally:
        world.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    _static()
    if args.live:
        _live()
    print(f"[passed] v29 g4 terminal barrier; cases={CASES}; live={'true' if args.live else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
