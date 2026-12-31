#!/usr/bin/env python3
"""V29 GC-08 gate: additive Cordis settlement projection production semantics."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import cordis_b5_fixture as fx
import v29.migrations as migrations
from v29.contracts import sql_canonical
from v29.contracts.envelope import canonical_json_bytes
from v29.exec.tool_result import project_process_response
from v29.runtime.cordis_sql_driver import CordisSqlDriver
from v29.runtime.session import SessionAPI
from v29.runtime.gateway import ExecutionResult, FakeProviderGateway, GatewayDispatch
from v29.runtime.settlement_projection import SettlementProjectionWriter
from v29.runtime.worker import RuntimeWorker, settlement_envelope
import test_agent_loop as agent_loop
from v29.exec import native
from v29.exec import process
import test_g3_process_wire as process_wire

CASES = 0
POLICY = "0" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def digest_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def open_world() -> Any:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "gc08-projection")
    bootstrap = cluster.connect()
    registry = migrations._load_step_registry(profile="g4v2")
    applied = migrations._apply_registered_steps(bootstrap, registry)
    check(tuple(applied) == migrations.G4V2_REQUIRED_VERSIONS,
          f"G4V2 chain applied {applied}")
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    operator_handle = fx.open_login(cluster, "v29_operator")
    loader = loader_handle.connection
    root = fx.install_root(loader, label="GC-08 root")
    root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64,
                             label="GC-08 root activation").owner
    model = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "gc08-model-v1"}],
        label="GC-08 model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                label="GC-08 model activation")
    tools = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "gc08-tools-v1"}],
        label="GC-08 tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label="GC-08 tool activation")
    process_tools = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "gc08.process", "descriptor": {"capability": "tool_call"},
                   "contract_version": "gc08-process-tools-v1"}],
        label="GC-08 process tool provider",
    )
    fx.activate(loader, bootstrap, process_tools.payload["fiber_id"], max_steps=64,
                label="GC-08 process tool activation")
    runner = fx.install_owned(
        loader, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main", "gc08.process"], label="GC-08 runner",
    )
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                               label="GC-08 runner activation").owner
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'gc08', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'gc08-test')",
            (POLICY,),
        )
    bootstrap.commit()
    return SimpleNamespace(
        cluster=cluster, bootstrap=bootstrap, loader=loader,
        runtime=runtime_handle.connection, operator=operator_handle.connection,
        runtime_login=runtime_handle.login, runner_fiber=runner_owner.fiber_id,
    )


def close_world(world: Any) -> None:
    for connection in (world.loader, world.runtime, world.operator, world.bootstrap):
        if connection is not None:
            connection.close()
    world.cluster.destroy()
    check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
          "scratch cleanup proof is complete")


def start_run(world: Any) -> tuple[str, SessionAPI]:
    api = SessionAPI(agent_loop.SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key="gc08-client-" + uuid.uuid4().hex,
        request_key="gc08-start-" + uuid.uuid4().hex,
        input={"text": "gc08"}, budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(started["ok"] and started["disposition"] == "committed", "session start commits")
    return str(started["run_id"]), api


def effect_row(connection: Any, effect_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT effect_id::text, run_id::text, episode_id::text, fiber_id::text, kind, status, "
            "       input, input_digest, outcome, outcome_digest, attempt, fence, claim_owner, "
            "       claim_owner IS NULL, lease_until IS NULL, settled_at IS NOT NULL "
            "FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )
        row = cursor.fetchone()
    connection.rollback()
    check(row is not None, "effect row exists")
    return {
        "effect_id": row[0], "run_id": row[1], "episode_id": row[2], "fiber_id": row[3],
        "kind": row[4], "status": row[5], "input": row[6], "input_digest": row[7],
        "outcome": row[8], "outcome_digest": row[9], "attempt": int(row[10]),
        "fence": int(row[11]), "claim_owner": row[12], "claim_cleared": bool(row[13]),
        "lease_cleared": bool(row[14]), "settled": bool(row[15]),
    }


def seed_v25_settlement(world: Any, effect: Mapping[str, Any], outcome: str, *,
                        execution_suffix: str | None = None,
                        input_digest: str | None = None,
                        record_body: Mapping[str, Any] | None = None,
                        include_tool_record: bool = False,
                        record_normalized: bool = False) -> str:
    execution_id = "gc08-" + (execution_suffix or uuid.uuid4().hex[:20])
    ticket = digest_text(execution_id + ":ticket")
    outcome_digest = digest_text(execution_id + ":" + outcome)
    fence = "fence-" + execution_id
    response_digest = None
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s, 1, %s, %s, 'owner', %s, 'script', %s, 'approval', %s, %s, '{}'::jsonb, '{}'::jsonb, "
            " %s::jsonb, %s, 'SETTLED', %s, %s, 1, 2)",
            (execution_id, "effect:" + effect["effect_id"], fence,
             digest_text(execution_id + ":artifact"), digest_text(execution_id + ":runtime"),
             digest_text(execution_id + ":descriptor"), input_digest or effect["input_digest"],
             json.dumps({"schema_version": "v25-retry-policy-v1", "automatic_retry": "forbidden",
                         "new_attempt": "requires_new_policy_commit"}),
             ticket, outcome, outcome_digest),
        )
        if include_tool_record and record_body is not None:
            exact = sql_canonical.encode(dict(record_body))
            response_digest = hashlib.sha256(exact).hexdigest()
        cursor.execute(
            "INSERT INTO v29_exec.outcome_receipts "
            "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, "
            " evidence_refs, visible, committed_at_ms) "
            "VALUES (%s, %s, 1, %s, %s, %s, '[]'::jsonb, true, 3)",
            ("orc-" + execution_id, execution_id, outcome, outcome_digest, response_digest),
        )
        cursor.execute(
            "INSERT INTO v29_exec.settle_receipts "
            "(settle_receipt_id, outcome_receipt_id, execution_id, attempt, ticket_digest, outcome, "
            " outcome_digest, fence, committed_at_ms) "
            "VALUES (%s, %s, %s, 1, %s, %s, %s, %s, 4)",
            ("settle-" + execution_id, "orc-" + execution_id, execution_id, ticket,
             outcome, outcome_digest, fence),
        )
        cursor.execute(
            "INSERT INTO v29_exec.external_obligations "
            "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, fiber_id, "
            " attribution_state, state, generation, compensation_policy_id, compensation_parameters) "
            "VALUES (%s::uuid, %s, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, 'adopted', %s, 1, %s, '{}'::jsonb)",
            (str(uuid.uuid4()), execution_id, "origin-" + execution_id,
             effect["effect_id"], effect["run_id"], effect["episode_id"], effect["fiber_id"],
             "resolved_not_sent" if outcome == "known_not_sent" else "settled", POLICY),
        )
        if include_tool_record and record_body is not None:
            exact = sql_canonical.encode(dict(record_body))
            normalized_json = json.dumps(dict(record_body), sort_keys=True, separators=(",", ":")) if record_normalized else None
            exact_bytes = None if record_normalized else exact
            cursor.execute(
                "INSERT INTO v29_exec.tool_result_records "
                "(tool_result_id, external_execution_id, attempt, effect_id, normalized_value, exact_response_bytes, response_digest, "
                " settlement_state, settled_at) "
                "VALUES (%s::uuid, %s, 1, %s::uuid, %s::jsonb, %s::bytea, %s, 'settled', now())",
                (str(uuid.uuid4()), execution_id, effect["effect_id"], normalized_json,
                 exact_bytes, hashlib.sha256(exact).hexdigest()),
            )
    world.bootstrap.commit()
    return execution_id


def claim_step(world: Any, run_id: str, connection: Any | None = None) -> tuple[Any, Any]:
    conn = connection if connection is not None else world.runtime
    driver = CordisSqlDriver(conn, conn, lease_ms=3000, claim_owner="gc08-worker")
    step = driver.step(run_id)
    check(step is not None, "a ready model/tool effect is claimable")
    return driver, step


def claim_tool_step(world: Any, tool_args: Mapping[str, Any] | None = None,
                    tool_key: str = "slot:tools:main") -> tuple[str, Any, Any]:
    """Create a real Cordis tool_call through the frozen model->tool successor path."""
    use_args = dict(tool_args) if tool_args is not None else {"n": 1}
    run_id, _api = start_run(world)
    driver = CordisSqlDriver(world.runtime, world.runtime, lease_ms=3000, claim_owner="gc08-worker")
    model_step = driver.step(run_id)
    check(model_step is not None and model_step.kind == "model_call", "tool fixture starts with a model claim")
    gateway = FakeProviderGateway(
        model_handler={"text": "use tool", "tool_calls": [
            {"call_id": "gc08-call", "key": tool_key, "args": use_args}],
            "interaction": None, "final": False, "usage": None},
        tool_handlers={tool_key: {"status": "ok", "output": {"value": 1}, "usage": None}},
    )
    owner = gateway.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    dispatch = GatewayDispatch(effect_id=model_step.effect_id, run_id=run_id, kind=model_step.kind,
                               input=dict(model_step.input), context=dict(model_step.context))
    result = gateway.send(owner, dispatch)
    outcome = settlement_envelope(model_step, result)
    receipt = driver.settle(run_id, model_step.effect_id, model_step.token, outcome)
    check(receipt.get("disposition") in {"committed", "replay"}, "fixture model settlement commits")
    driver.refresh(run_id)
    tool_step = driver.step(run_id)
    check(tool_step is not None and tool_step.kind == "tool_call",
          "frozen run successor emits a real claimed tool_call effect")
    return run_id, driver, tool_step


def open_exec_owner_login(cluster: Any, owner: str, fence: int) -> Any:
    login = f"v29_projection_exec_owner_{uuid.uuid4().hex[:8]}"
    with cluster.connect() as bootstrap:
        with bootstrap.cursor() as cursor:
            cursor.execute("CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
            cursor.execute("GRANT v29_exec_owner TO " + login)
    connection = cluster.connect(login=login)
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence),
        )
    connection.commit()
    return connection


def run_real_process_projection_lane(world: Any, case: str) -> None:
    label = "responded_ok" if case == "success" else "responded_error"
    process_case = "success" if case == "success" else "typed_error"
    interpreter = process_wire.gc06_fd_capable_python()
    with tempfile.TemporaryDirectory() as tmp:
        trusted = str(Path(tmp, "trusted-root").resolve())
        os.makedirs(os.path.join(trusted, "private"), mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(trusted, "evidence"), mode=0o700, exist_ok=True)
        artifact_path = os.path.join(trusted, f"gc08-{case}-tool.py")
        Path(artifact_path).write_text(process_wire.GC06_CHILD_SCRIPT)
        os.chmod(artifact_path, 0o600)
        artifact_bytes = Path(artifact_path).read_bytes()
        count_path = os.path.join(trusted, "private", f"gc08-{case}.count")
        process_args = {"input": {"case": process_case, "count_path": count_path}}
        tool_key = "gc08.process"
        descriptor = process.make_process_descriptor(
            artifact_path=artifact_path, argv0=interpreter, cwd=trusted,
            approval_id=f"gc08-{case}-approval", tool=tool_key,
            timeout_ms=350, max_action_deadline_ms=500, cleanup_margin_ms=300)
        trusted_roots = process.trusted_root_entries([trusted, str(Path(interpreter).parent)])

        def spawn_count() -> int:
            if not os.path.exists(count_path):
                return 0
            return len(Path(count_path).read_text().splitlines())

        run_id, driver, tool_step = claim_tool_step(world, process_args, tool_key=tool_key)
        initial_effect = effect_row(world.bootstrap, tool_step.effect_id)
        check(initial_effect["status"] == "claimed" and initial_effect["kind"] == "tool_call"
              and isinstance(initial_effect["input"], Mapping)
              and initial_effect["input"].get("key") == tool_key
              and initial_effect["input"].get("args") == process_args,
              f"{label} lane claims a real Cordis tool effect bound to the process args")

        execution_id = "exec-gc08-" + case + "-" + uuid.uuid4().hex[:10]
        owner = f"projection-process-owner-{case}-{uuid.uuid4().hex[:8]}"
        fence = "fence-projection-" + uuid.uuid4().hex[:8]
        invocation = process.make_process_invocation(descriptor, process_args)
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        record = process.bind_process_record(record, descriptor, artifact_bytes, process_args)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        envelope["payload"].update({
            "effect_id": str(initial_effect["effect_id"]),
            "run_id": str(initial_effect["run_id"]),
            "episode_id": str(initial_effect["episode_id"]),
            "fiber_id": str(initial_effect["fiber_id"]),
        })
        envelope = process.attach_process_invocation(envelope, invocation)
        evidence_dir = os.path.join(trusted, "evidence", execution_id)
        os.mkdir(evidence_dir, 0o700)

        owner_connection = open_exec_owner_login(world.cluster, owner, fence)
        try:
            auth = native.make_auth(owner, fence)
            transport = native.PermitAuthorityTransport(owner_connection)
            execute_owner = native.NativeOwnerExecute(transport, trusted_roots=trusted_roots)
            before = spawn_count()
            code, report = execute_owner.execute(record, auth, evidence_dir, envelope)
            check(code == 0 and report.get("stage") == "settled" and report.get("outcome") == label
                  and report.get("action_attempted") is True and spawn_count() == before + 1,
                  f"{label} real NativeOwnerExecute process commits once: {code} {report}")
            with owner_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT settlement_state, effect_id::text, response_digest, normalized_value IS NOT NULL, "
                    "exact_response_bytes IS NOT NULL FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s AND attempt=1",
                    (execution_id,),
                )
                tool_record = cursor.fetchone()
                cursor.execute(
                    "SELECT input_bytes_sha256, outcome, core_state FROM v29_exec.execution_records "
                    "WHERE execution_id=%s AND attempt=1",
                    (execution_id,),
                )
                execution_record = cursor.fetchone()
                cursor.execute(
                    "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s AND attempt=1",
                    (execution_id,),
                )
                settle_count = cursor.fetchone()[0]
            owner_connection.rollback()
            expected_input = process.process_input_bytes_sha256(
                process.invoke_request_wire(descriptor, f"v25:{execution_id}:1", process_args))
            success_normalized = case == "success"
            check(tool_record is not None and tool_record[0] == "settled"
                  and tool_record[1] == str(initial_effect["effect_id"]) and tool_record[2] is not None
                  and bool(tool_record[3]) is success_normalized
                  and bool(tool_record[4]) is not success_normalized,
                  f"{label} ToolResultRecord is settled on the Cordis effect identity with the production byte shape")
            check(execution_record is not None and execution_record[0] == expected_input
                  and execution_record[1] == label and execution_record[2] == "SETTLED" and settle_count == 1,
                  f"{label} execution identity, process input digest, outcome and settle receipt align")
            op31_positions = [index for index, op in enumerate(transport.calls) if op == native.OP_RECORD_OUTCOME]
            op23_positions = [index for index, op in enumerate(transport.calls) if op == native.OP_SETTLE]
            check(len(op31_positions) == 1 and len(op23_positions) == 1
                  and op31_positions[0] < op23_positions[0]
                  and native.OP_TXN_OPEN in transport.calls,
                  f"{label} owner ledger has one outcome write before one settle write behind the IDLE gate: {transport.calls}")

            before_spawn_count = spawn_count()
            before_requests = request_rows(world.bootstrap, str(initial_effect["effect_id"]))
            writer = SettlementProjectionWriter(driver)
            projected = writer.project_effect(str(initial_effect["run_id"]), str(initial_effect["effect_id"]),
                                              dict(tool_step.token))
            after_projection = effect_row(world.bootstrap, str(initial_effect["effect_id"]))
            after_spawn_count = spawn_count()
            after_requests = request_rows(world.bootstrap, str(initial_effect["effect_id"]))
            expected_status = "succeeded" if case == "success" else "failed"
            check(projected.disposition == "committed"
                  and after_projection["status"] == expected_status and after_projection["outcome"] is not None
                  and after_projection["outcome_digest"] is not None,
                  f"{label} projection terminates the real effect as {expected_status}: {projected}")
            check(after_spawn_count == before_spawn_count == 1 and after_requests == before_requests,
                  f"{label} projection performs no process respawn and no extra receipt write outside the terminal mutation: "
                  f"spawns={before_spawn_count}->{after_spawn_count} requests={len(before_requests)}->{len(after_requests)}")

            first_terminal = dict(after_projection)
            first_request_count = len(after_requests)
            replay = writer.project_effect(str(initial_effect["run_id"]), str(initial_effect["effect_id"]),
                                           dict(tool_step.token))
            replayed_effect = effect_row(world.bootstrap, str(initial_effect["effect_id"]))
            replay_requests = request_rows(world.bootstrap, str(initial_effect["effect_id"]))
            check(replay.disposition == "replay" and replayed_effect == first_terminal
                  and len(replay_requests) == first_request_count and spawn_count() == before_spawn_count,
                  f"{label} repeated projection is idempotent replay without double terminal writes: {replay}")
        finally:
            owner_connection.close()

def newline_settlement_checks(world: Any) -> None:
    """C5: control-bearing settlement stays one identity and one fact.

    A real model/tool settlement whose text contains a real newline must commit
    through the frozen writer, be re-readable by projection from the SQL
    canonical preimage, replay with zero new facts, and refuse a single changed
    newline.  ``probe_checks`` above is intentionally left untouched.
    """
    text = "第一行\n第二行"

    def model_body(value_text: str) -> dict[str, Any]:
        return {"kind": "model_call", "result": {
            "text": value_text, "tool_calls": [], "interaction": None,
            "final": True, "usage": None}}

    def fact_counts() -> tuple[int, int]:
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.requests")
            requests_count = int(cursor.fetchone()[0])
            cursor.execute("SELECT count(*) FROM v29_cordis.events")
            events_count = int(cursor.fetchone()[0])
        world.bootstrap.rollback()
        return requests_count, events_count

    # 1) The legacy production driver settles a newline model result through
    # the real frozen writer; SQL computes the terminal digest over the same
    # SQL-domain preimage projection will re-derive.
    run_id, _api = start_run(world)
    driver, step = claim_step(world, run_id)
    result = ExecutionResult("responded_ok", value=model_body(text)["result"], wall_ms=5)
    outcome = settlement_envelope(step, result)
    receipt = driver.settle(run_id, step.effect_id, step.token, outcome)
    check(receipt.get("disposition") == "committed",
          f"a newline model settlement commits through the real driver: {receipt}")
    settled = effect_row(world.bootstrap, step.effect_id)
    check(settled["status"] == "succeeded" and settled["outcome"] == outcome,
          "the stored outcome is the exact control-bearing settlement envelope")
    check(settled["outcome"]["body"]["result"]["text"] == text,
          "the two-line model text round-trips through SQL jsonb unchanged")
    check(settled["outcome_digest"] == sql_canonical.digest(outcome),
          "the SQL terminal digest is sha256 over the SQL canonical envelope")
    check(sql_canonical.digest(outcome) != hashlib.sha256(
        canonical_json_bytes(outcome)).hexdigest(),
        "the wrong-domain envelope digest is a different value")

    # Matching V25 facts make projection re-read that exact terminal digest: it
    # must be a pure replay with zero new facts, never a second settlement.
    seed_v25_settlement(world, settled, "responded_ok",
                        record_body=model_body(text), include_tool_record=True)
    writer = SettlementProjectionWriter(driver)
    before_facts = fact_counts()
    replayed = writer.project_effect(run_id, step.effect_id, step.token)
    check(replayed.disposition == "replay" and replayed.reason == "terminal_response",
          f"projection re-reads the newline terminal digest exactly: {replayed}")
    check(fact_counts() == before_facts and effect_row(world.bootstrap, step.effect_id) == settled,
          "newline terminal replay writes no request, event or effect fact")

    # 2) One changed newline in the historical record is a different preimage.
    run2, _api2 = start_run(world)
    driver2, step2 = claim_step(world, run2)
    result2 = ExecutionResult("responded_ok", value=model_body(text)["result"], wall_ms=5)
    outcome2 = settlement_envelope(step2, result2)
    check(driver2.settle(run2, step2.effect_id, step2.token, outcome2).get("disposition") == "committed",
          "the second newline settlement commits")
    effect2 = effect_row(world.bootstrap, step2.effect_id)
    changed = text.replace("\n", "\r", 1)
    seed_v25_settlement(world, effect2, "responded_ok",
                        record_body=model_body(changed), include_tool_record=True)
    tampered = SettlementProjectionWriter(driver2).project_effect(run2, step2.effect_id, step2.token)
    check(tampered.disposition == "refused" and tampered.reason == "terminal_outcome_digest_mismatch",
          f"changing one newline is a digest conflict, never a replay: {tampered}")
    check(effect_row(world.bootstrap, step2.effect_id) == effect2,
          "a tampered newline leaves the settled effect untouched")

    # 3) Projection-first settlement of a claimed effect with a control-bearing
    # exact tool-result record still reaches the frozen writer once.
    run3, _api3 = start_run(world)
    driver3, step3 = claim_step(world, run3)
    effect3 = effect_row(world.bootstrap, step3.effect_id)
    seed_v25_settlement(world, effect3, "responded_ok",
                        record_body=model_body(text), include_tool_record=True)
    writer3 = SettlementProjectionWriter(driver3)
    projected = writer3.project_effect(run3, step3.effect_id, step3.token)
    check(projected.disposition == "committed",
          f"a newline exact record projects through the frozen writer: {projected}")
    after3 = effect_row(world.bootstrap, step3.effect_id)
    check(after3["status"] == "succeeded"
          and after3["outcome"]["body"] == model_body(text)
          and after3["outcome_digest"] == sql_canonical.digest(after3["outcome"]),
          "the projection writes the newline body with the SQL terminal digest")
    after_projection_facts = fact_counts()
    replay3 = writer3.project_effect(run3, step3.effect_id, step3.token)
    check(replay3.disposition == "replay" and fact_counts() == after_projection_facts,
          "projection replay of the newline settlement adds no fact")

    # 4) The same proof for a real tool_call effect whose output spans lines.
    tool_text = "tool line one\ntool line two"
    tool_body = {"kind": "tool_call", "result": {
        "output": {"text": tool_text, "tab": "a\tb"}, "status": "ok", "usage": None}}
    tool_run, tool_driver, tool_step = claim_tool_step(world, tool_args={"text": tool_text})
    tool_effect = effect_row(world.bootstrap, tool_step.effect_id)
    check(tool_effect["input"].get("args") == {"text": tool_text},
          "the real tool effect input stores the newline arguments")
    seed_v25_settlement(world, tool_effect, "responded_ok",
                        record_body=tool_body, include_tool_record=True)
    tool_writer = SettlementProjectionWriter(tool_driver)
    tool_projected = tool_writer.project_effect(tool_run, tool_step.effect_id, tool_step.token)
    check(tool_projected.disposition == "committed",
          f"a newline tool settlement projects once: {tool_projected}")
    tool_after = effect_row(world.bootstrap, tool_step.effect_id)
    check(tool_after["status"] == "succeeded"
          and tool_after["outcome"]["body"] == tool_body
          and tool_after["outcome_digest"] == sql_canonical.digest(tool_after["outcome"]),
          "the tool outcome keeps the newline output and the SQL digest")
    before_tool_facts = fact_counts()
    tool_replay = tool_writer.project_effect(tool_run, tool_step.effect_id, tool_step.token)
    check(tool_replay.disposition == "replay" and fact_counts() == before_tool_facts,
          "tool settlement replay adds no fact")


NEWLINE_CHILD_SCRIPT = r"""
import json
import os
import sys

raw = sys.stdin.buffer.read()
try:
    request = json.loads(raw.decode("utf-8"))
    input_value = request.get("args", {}).get("input", {})
except Exception:
    input_value = {}
if not isinstance(input_value, dict):
    input_value = {}
count_path = input_value.get("count_path")
if count_path:
    with open(count_path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps({"keys": sorted(os.environ.keys())}, separators=(",", ":")) + "\n")
if input_value.get("case") == "newline":
    text = "第一行\n第二行"
else:
    text = "fallback"
frame = {"v": 2, "ok": True, "result": {"value": {
    "text": text, "tab": "a\tb", "literal": "\\n", "crlf": "c\r\nd",
}}}
sys.stdout.write(json.dumps(frame, ensure_ascii=False, separators=(",", ":")) + "\n")
"""


def run_real_process_newline_vector(world: Any) -> None:
    """C3: a real Rust process projection of control-bearing output.

    The child prints a strict-JSON frame whose value contains a newline, tab,
    literal backslash-n and CRLF.  Rust ``tool_result_projection_bytes`` owns
    the resulting ``response_digest``; Python's ``project_process_response``
    must reproduce the exact bytes, the stored record must decode back to the
    same value, and projection must settle the real effect without redispatch.
    """
    interpreter = process_wire.gc06_fd_capable_python()
    text = "第一行\n第二行"
    with tempfile.TemporaryDirectory() as tmp:
        trusted = str(Path(tmp, "trusted-root").resolve())
        os.makedirs(os.path.join(trusted, "private"), mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(trusted, "evidence"), mode=0o700, exist_ok=True)
        artifact_path = os.path.join(trusted, "g8-newline-tool.py")
        Path(artifact_path).write_text(NEWLINE_CHILD_SCRIPT)
        os.chmod(artifact_path, 0o600)
        artifact_bytes = Path(artifact_path).read_bytes()
        count_path = os.path.join(trusted, "private", "g8-newline.count")
        # The v29_exec owner seam has its own long-escape strict contract and
        # rejects control characters in its *request*; the newline exercised
        # here lives in the child's response body, which is the Rust projection
        # preimage this vector proves.
        process_args = {"input": {"case": "newline", "count_path": count_path}}
        tool_key = "gc08.process"
        descriptor = process.make_process_descriptor(
            artifact_path=artifact_path, argv0=interpreter, cwd=trusted,
            approval_id="g8-newline-approval", tool=tool_key,
            timeout_ms=350, max_action_deadline_ms=500, cleanup_margin_ms=300)
        trusted_roots = process.trusted_root_entries([trusted, str(Path(interpreter).parent)])

        def spawn_count() -> int:
            if not os.path.exists(count_path):
                return 0
            return len(Path(count_path).read_text().splitlines())

        run_id, driver, tool_step = claim_tool_step(world, process_args, tool_key=tool_key)
        initial_effect = effect_row(world.bootstrap, tool_step.effect_id)
        check(initial_effect["status"] == "claimed"
              and initial_effect["input"].get("args") == process_args,
              "the newline vector claims a real Cordis tool effect on the process args")

        execution_id = "exec-g8-newline-" + uuid.uuid4().hex[:10]
        owner = f"g8-newline-owner-{uuid.uuid4().hex[:8]}"
        fence = "fence-g8-newline-" + uuid.uuid4().hex[:8]
        invocation = process.make_process_invocation(descriptor, process_args)
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        record = process.bind_process_record(record, descriptor, artifact_bytes, process_args)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        envelope["payload"].update({
            "effect_id": str(initial_effect["effect_id"]),
            "run_id": str(initial_effect["run_id"]),
            "episode_id": str(initial_effect["episode_id"]),
            "fiber_id": str(initial_effect["fiber_id"]),
        })
        envelope = process.attach_process_invocation(envelope, invocation)
        evidence_dir = os.path.join(trusted, "evidence", execution_id)
        os.mkdir(evidence_dir, 0o700)

        owner_connection = open_exec_owner_login(world.cluster, owner, fence)
        try:
            auth = native.make_auth(owner, fence)
            transport = native.PermitAuthorityTransport(owner_connection)
            execute_owner = native.NativeOwnerExecute(transport, trusted_roots=trusted_roots)
            before = spawn_count()
            code, report = execute_owner.execute(record, auth, evidence_dir, envelope)
            check(code == 0 and report.get("stage") == "settled"
                  and report.get("outcome") == "responded_ok"
                  and report.get("action_attempted") is True and spawn_count() == before + 1,
                  f"the real Rust process lane commits once: {code} {report}")

            buffered = sorted(Path(evidence_dir).glob("tool-result-*.bin"))
            check(len(buffered) == 1, "the exact guard-local response frame is durable once")
            payload = buffered[0].read_bytes()
            python_body, python_exact, python_digest = project_process_response(payload)
            check(python_body["result"]["output"]["text"] == text,
                  "Python decodes the newline child output without loss")

            with owner_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT response_digest, normalized_value, exact_response_bytes, "
                    "       settlement_state, effect_id::text "
                    "FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s AND attempt=1",
                    (execution_id,),
                )
                tool_record = cursor.fetchone()
                cursor.execute(
                    "SELECT input_bytes_sha256 FROM v29_exec.execution_records "
                    "WHERE execution_id=%s AND attempt=1",
                    (execution_id,),
                )
                execution_input_digest = cursor.fetchone()[0]
            owner_connection.rollback()
            check(tool_record is not None and tool_record[0] == python_digest,
                  "the Rust response_digest equals the Python SQL-domain projection digest")
            check(tool_record[1] == python_body and tool_record[4] == str(initial_effect["effect_id"]),
                  "the normalized record is the exact semantic body Rust projected")
            check(tool_record[3] == "settled",
                  "the tool result record is settled")
            check(initial_effect["input_digest"] != execution_input_digest,
                  "the effect input digest is not the process input digest (fallback path)")
            effect_after_execute = effect_row(world.bootstrap, str(initial_effect["effect_id"]))
            check(effect_after_execute["status"] == "claimed",
                  "the real effect stays claimed until projection runs")

            before_requests = request_rows(world.bootstrap, str(initial_effect["effect_id"]))
            projected = SettlementProjectionWriter(driver).project_effect(
                run_id, str(initial_effect["effect_id"]), dict(tool_step.token))
            check(projected.disposition == "committed",
                  f"the Rust-projected newline tool result terminates the real effect: {projected}")
            terminal = effect_row(world.bootstrap, str(initial_effect["effect_id"]))
            check(terminal["status"] == "succeeded"
                  and terminal["outcome"]["body"] == python_body
                  and terminal["outcome_digest"] == sql_canonical.digest(terminal["outcome"]),
                  "the projected outcome keeps the exact newline body and SQL digest")
            check(request_rows(world.bootstrap, str(initial_effect["effect_id"])) == before_requests
                  and spawn_count() == before + 1 == 1,
                  "projection neither respawns the process nor writes an extra request")
            replay = SettlementProjectionWriter(driver).project_effect(
                run_id, str(initial_effect["effect_id"]), dict(tool_step.token))
            check(replay.disposition == "replay" and spawn_count() == 1,
                  "a second projection is replay with no respawn")
        finally:
            owner_connection.close()


def probe_checks(world: Any) -> None:
    """G8-A read-only probe: absent only before any durable fact, otherwise in doubt."""

    def event_count() -> int:
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.events")
            value = cursor.fetchone()[0]
        world.bootstrap.rollback()
        return int(value)

    absent_run, _api = start_run(world)
    absent_driver, absent_step = claim_step(world, absent_run)
    absent_writer = SettlementProjectionWriter(absent_driver)
    absent_events = event_count()
    absent = absent_writer.probe(absent_run, absent_step.effect_id)
    check(absent["status"] == "absent" and absent["reason"] == "no_obligation"
          and absent["effect_status"] == "claimed",
          f"probe is absent only for a claimed effect without durable facts: {absent}")
    check(absent.get("execution_id") is None, "absent probe carries no execution identity")
    check(event_count() == absent_events, "probe allocates no event")

    committed_run, _api = start_run(world)
    committed_driver, committed_step = claim_step(world, committed_run)
    committed_effect = effect_row(world.bootstrap, committed_step.effect_id)
    body = {"kind": "model_call", "result": {
        "text": "probe", "tool_calls": [], "interaction": None, "final": True, "usage": None}}
    seed_v25_settlement(world, committed_effect, "responded_ok", record_body=body,
                        include_tool_record=True)
    committed_writer = SettlementProjectionWriter(committed_driver)
    before_requests = request_rows(world.bootstrap, str(committed_step.effect_id))
    committed_events = event_count()
    committed = committed_writer.probe(committed_run, committed_step.effect_id)
    check(committed["status"] == "committed" and committed["effect_status"] == "claimed",
          f"probe is committed while the Cordis effect is still claimed: {committed}")
    check(request_rows(world.bootstrap, str(committed_step.effect_id)) == before_requests,
          "probe writes no writer receipt")
    check(event_count() == committed_events, "probe allocates no event after a committed fact")
    projected = committed_writer.project_effect(committed_run, committed_step.effect_id,
                                                dict(committed_step.token))
    check(projected.disposition == "committed", "seeded committed fact projects")
    replayed = committed_writer.probe(committed_run, committed_step.effect_id)
    check(replayed["status"] == "replay" and replayed["effect_status"] in {"succeeded", "failed"},
          f"probe is replay after the exact terminal projection: {replayed}")

    doubt_run, _api = start_run(world)
    doubt_driver, doubt_step = claim_step(world, doubt_run)
    doubt_effect = effect_row(world.bootstrap, doubt_step.effect_id)
    doubt_execution = "probe-doubt-" + uuid.uuid4().hex[:10]
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.external_obligations "
            "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, "
            " fiber_id, attribution_state, state, generation, compensation_policy_id, compensation_parameters) "
            "VALUES (%s::uuid, %s, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, 'adopted', 'executing', 1, %s, '{}'::jsonb)",
            (str(uuid.uuid4()), doubt_execution, "origin-" + doubt_execution,
             doubt_effect["effect_id"], doubt_effect["run_id"], doubt_effect["episode_id"],
             doubt_effect["fiber_id"], POLICY),
        )
    world.bootstrap.commit()
    doubt = SettlementProjectionWriter(doubt_driver).probe(doubt_run, doubt_step.effect_id)
    check(doubt["status"] == "in_doubt" and doubt["reason"] == "settle_receipt_absent_or_ambiguous",
          f"an obligation without settlement is in doubt, never absent: {doubt}")

    ambiguous_run, _api = start_run(world)
    ambiguous_driver, ambiguous_step = claim_step(world, ambiguous_run)
    ambiguous_effect = effect_row(world.bootstrap, ambiguous_step.effect_id)
    with world.bootstrap.cursor() as cursor:
        for _ in range(2):
            execution_id = "probe-ambiguous-" + uuid.uuid4().hex[:10]
            cursor.execute(
                "INSERT INTO v29_exec.external_obligations "
                "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, "
                " fiber_id, attribution_state, state, generation, compensation_policy_id, compensation_parameters) "
                "VALUES (%s::uuid, %s, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, 'adopted', 'executing', 1, %s, '{}'::jsonb)",
                (str(uuid.uuid4()), execution_id, "origin-" + execution_id,
                 ambiguous_effect["effect_id"], ambiguous_effect["run_id"], ambiguous_effect["episode_id"],
                 ambiguous_effect["fiber_id"], POLICY),
            )
    world.bootstrap.commit()
    ambiguous = SettlementProjectionWriter(ambiguous_driver).probe(
        ambiguous_run, ambiguous_step.effect_id)
    check(ambiguous["status"] == "in_doubt" and ambiguous["reason"] == "obligation_ambiguous",
          f"two obligations on one effect are never absent: {ambiguous}")


def request_rows(connection: Any, effect_id: str) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT principal, request_key, verb, response_envelope FROM v29_cordis.requests "
            "WHERE effect_id=%s::uuid ORDER BY created_at, request_key",
            (effect_id,),
        )
        rows = cursor.fetchall()
    connection.rollback()
    return [{"principal": r[0], "request_key": r[1], "verb": r[2], "response": r[3]} for r in rows]


def runtime_activity(world: Any) -> list[tuple[str, str]]:
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT state, count(*)::text FROM pg_stat_activity WHERE usename=%s GROUP BY state ORDER BY state",
            (world.runtime_login,),
        )
        rows = cursor.fetchall()
    world.bootstrap.rollback()
    return [(str(state), count) for state, count in rows]


def static_checks() -> None:
    registry = migrations._load_step_registry(profile="g4v2")
    check(tuple(sorted(registry.steps)) == migrations.G4V2_REQUIRED_VERSIONS,
          "G4V2 profile is the G4 chain plus 10, 11 and 12")
    check(migrations.G4_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 9),
          "legacy G4 profile remains unchanged")
    check(migrations.G3_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8),
          "legacy G3 profile remains unchanged")
    check(6 not in registry.steps, "reserved wasm hole remains unfilled")
    step = registry.steps[12]
    manifest = migrations._load_g4v2_guarded_projection_manifest()
    check(step.digest == manifest["step_sha256"], "projection manifest binds exact step bytes")
    observed = sorted(migrations._scan_guarded_step_functions(step.buffer))
    expected = sorted((entry["name"].lower(), entry["signature"].lower()) for entry in manifest["functions"])
    check(observed == expected and expected == [("v29_cordis.advance_v2", "advance_v2(uuid, bytea)")],
          "projection function inventory is exactly advance_v2(uuid, bytea)")
    sys.path.insert(0, str(ROOT))
    import tools.compose_cordis_projection as composer
    body, recomposed = composer.compose()
    check((ROOT / "v29/cordis/schema_v3_projection.sql").read_bytes() == body,
          "generated projection SQL is byte-identical to the composer output")
    check(json.loads((ROOT / "v29/cordis/guarded_projection_manifest.json").read_text()) == recomposed,
          "projection manifest is byte-equivalent to the composer output")
    frozen1 = (ROOT / "v29/cordis/schema_v1.sql").read_text()
    frozen2 = (ROOT / "v29/cordis/schema_v2.sql").read_text()
    check("advance_v2" not in frozen1 and "advance_v2" not in frozen2,
          "frozen schema_v1/schema_v2 do not carry the additive writer")
    runtime_sources = "".join((ROOT / name).read_text() for name in (
        "v29/runtime/cordis_sql_driver.py", "v29/runtime/settlement_projection.py", "v29/runtime/worker.py"))
    for forbidden in ("INSERT INTO v29_cordis.effects", "UPDATE v29_cordis.effects",
                      "INSERT INTO v29_cordis.runs", "UPDATE v29_cordis.runs",
                      "DELETE FROM v29_cordis.effects", "DELETE FROM v29_cordis.runs"):
        check(forbidden.lower() not in runtime_sources.lower(),
              f"runtime projection has no direct write shape {forbidden}")
    for forbidden in ("socket", "requests.", "urllib", "subprocess"):
        check(forbidden not in (ROOT / "v29/runtime/settlement_projection.py").read_text(),
              f"projection writer contains no external-IO shape {forbidden}")


def live_checks() -> None:
    world = open_world()
    extra_connections = []
    try:
        # v1 delegation: the first claim is deliberately issued through advance_v2.
        run_id, _api = start_run(world)
        driver, step = claim_step(world, run_id)
        initial = effect_row(world.bootstrap, step.effect_id)
        check(initial["status"] == "claimed" and initial["kind"] == "model_call",
              "advance_v2 v=1 delegates claim to the frozen writer")
        seed_v25_settlement(world, initial, "known_not_sent")
        writer = SettlementProjectionWriter(driver)
        projected = writer.project_effect(run_id, step.effect_id, step.token)
        check(projected.disposition == "committed", f"known_not_sent projection commits: {projected}")
        after = effect_row(world.bootstrap, step.effect_id)
        check(after["status"] == "not_sent" and after["outcome"] is None and after["outcome_digest"] is None,
              "not_sent terminal effect carries NULL outcome/outcome_digest")
        check(after["claim_cleared"] and after["lease_cleared"] and after["settled"],
              "not_sent clears claim/lease and records settled_at")
        rows = request_rows(world.bootstrap, step.effect_id)
        check(len(rows) == 1 and rows[0]["verb"] == "settlement_not_sent",
              "not_sent uses exactly one requests-table receipt")
        replay = writer.project_effect(run_id, step.effect_id, step.token)
        check(replay.disposition == "replay", f"exact repeated projection replays: {replay}")
        check(len(request_rows(world.bootstrap, step.effect_id)) == 1,
              "replay does not double-write the projection receipt")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid",
                           (step.effect_id,))
            successors = cursor.fetchone()[0]
            cursor.execute("SELECT count(*) FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,))
            debts = cursor.fetchone()[0]
        world.bootstrap.rollback()
        check(successors == 0 and debts == 0,
              "not_sent projection emits no successors, intents, events or unknown debt")

        # GC-08 names tool_call explicitly: project a real tool effect emitted by the
        # frozen model->tool successor machinery, not a hand-inserted authority row.
        tool_run, tool_driver, tool_step = claim_tool_step(world)
        tool_effect = effect_row(world.bootstrap, tool_step.effect_id)
        seed_v25_settlement(world, tool_effect, "known_not_sent")
        tool_projection = SettlementProjectionWriter(tool_driver).project_effect(
            tool_run, tool_step.effect_id, tool_step.token)
        check(tool_projection.disposition == "committed",
              f"real tool_call known_not_sent projection commits: {tool_projection}")
        check(effect_row(world.bootstrap, tool_step.effect_id)["status"] == "not_sent",
              "real tool_call reaches terminal not_sent through advance_v2")

        # SQL-level stale token and malformed/kind-mismatch envelopes fail closed.
        run2, _api2 = start_run(world)
        driver2, step2 = claim_step(world, run2)
        effect2 = effect_row(world.bootstrap, step2.effect_id)
        seed_v25_settlement(world, effect2, "known_not_sent")
        bad_token = dict(step2.token)
        bad_token["attempt"] = int(bad_token["attempt"]) + 1
        envelope = {"v": 2, "class": "not_sent", "claim": bad_token,
                    "body": {"kind": step2.kind, "request_key": writer.request_key(step2.effect_id)}}
        _raw, stale_response, _req = driver2.advance_v2(step2.effect_id, envelope)
        check(stale_response.get("error", {}).get("code") == "stale_claim",
              f"stale exact claim token is rejected: {stale_response}")
        wrong_kind = {"v": 2, "class": "not_sent", "claim": dict(step2.token),
                      "body": {"kind": "tool_call", "request_key": writer.request_key(step2.effect_id)}}
        _raw, kind_response, _req = driver2.advance_v2(step2.effect_id, wrong_kind)
        check(kind_response.get("error", {}).get("code") == "invalid_outcome",
              "body kind must equal the effect kind")
        extra_body = {"v": 2, "class": "not_sent", "claim": dict(step2.token),
                      "body": {"kind": step2.kind, "request_key": "x", "successors": []}}
        _raw, malformed, _req = driver2.advance_v2(step2.effect_id, extra_body)
        check(malformed.get("error", {}).get("code") == "invalid_args",
              "v2 body is a closed kind/request_key set")
        correct = SettlementProjectionWriter(driver2).project_effect(run2, step2.effect_id, step2.token)
        check(correct.disposition == "committed", "correct token can still settle after stale rejection")
        conflict_envelope = {"v": 2, "class": "not_sent", "claim": bad_token,
                             "body": {"kind": step2.kind, "request_key": writer.request_key(step2.effect_id)}}
        _raw, conflict, _req = driver2.advance_v2(step2.effect_id, conflict_envelope)
        check(conflict.get("error", {}).get("code") == "request_conflict",
              "same request_key with different bytes is a request conflict")

        # send_uncertain projects through the frozen v1 unknown writer and creates debt,
        # never a success.  Once terminal, no recovery path can resend it.
        run3, _api3 = start_run(world)
        driver3, step3 = claim_step(world, run3)
        effect3 = effect_row(world.bootstrap, step3.effect_id)
        seed_v25_settlement(world, effect3, "send_uncertain")
        uncertain = SettlementProjectionWriter(driver3).project_effect(run3, step3.effect_id, step3.token)
        check(uncertain.disposition == "committed", f"send_uncertain projects as unknown: {uncertain}")
        uncertain_effect = effect_row(world.bootstrap, step3.effect_id)
        check(uncertain_effect["status"] == "unknown" and uncertain_effect["outcome"] is not None,
              "send_uncertain becomes unknown with an unknown outcome receipt")
        with world.bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.debts WHERE run_id=%s::uuid AND kind='execution'",
                           (run3,))
            settlement_debts = cursor.fetchone()[0]
        world.bootstrap.rollback()
        check(settlement_debts == 1, "unknown projection leaves exactly one execution debt")
        check(driver3.step(run3) is None, "terminal unknown is not re-claimed or re-sent")

        # Missing ToolResultRecord for a definite response fails closed and does not fabricate success.
        run4, _api4 = start_run(world)
        driver4, step4 = claim_step(world, run4)
        effect4 = effect_row(world.bootstrap, step4.effect_id)
        seed_v25_settlement(world, effect4, "responded_ok")
        missing = SettlementProjectionWriter(driver4).project_effect(run4, step4.effect_id, step4.token)
        check(missing.disposition == "not_run" and missing.reason == "tool_result_record_absent",
              f"responded_ok without ToolResultRecord is not_run: {missing}")
        check(effect_row(world.bootstrap, step4.effect_id)["status"] == "claimed",
              "missing ToolResultRecord leaves the exact claim unaltered")

        # Identity/digest mismatch is refused before reaching either writer.
        run5, _api5 = start_run(world)
        driver5, step5 = claim_step(world, run5)
        effect5 = effect_row(world.bootstrap, step5.effect_id)
        seed_v25_settlement(world, effect5, "known_not_sent", input_digest="f" * 64)
        mismatched = SettlementProjectionWriter(driver5).project_effect(run5, step5.effect_id, step5.token)
        check(mismatched.disposition == "refused" and mismatched.reason == "input_digest_mismatch",
              f"V25/Cordis identity digest mismatch is refused: {mismatched}")
        check(effect_row(world.bootstrap, step5.effect_id)["status"] == "claimed",
              "identity mismatch does not mutate the claimed effect")

        # Crash-after-V25-settle recovery: a fresh driver/worker re-reads the exact
        # claimed token and projects it; the counting gateway proves no resend.
        class CountingGateway:
            def __init__(self) -> None:
                self.sends = 0
            def start(self, run_id: str, identity: Mapping[str, Any], fence: Mapping[str, Any]) -> Mapping[str, Any]:
                return {"run_id": run_id}
            def send(self, owner: Mapping[str, Any], dispatch: Any) -> Any:
                self.sends += 1
                raise AssertionError("projection recovery must never resend external IO")
            def close(self, owner: Mapping[str, Any]) -> None:
                return None

        run6, _api6 = start_run(world)
        crashed_driver, crashed_step = claim_step(world, run6)
        crashed_effect = effect_row(world.bootstrap, crashed_step.effect_id)
        seed_v25_settlement(world, crashed_effect, "known_not_sent")
        # Simulate the crash by abandoning the first driver object/connection state after
        # the V25 facts are durable; a separate runtime connection performs recovery.
        recovery_conn = world.cluster.connect(login=world.runtime_login)
        extra_connections.append(recovery_conn)
        recovery_driver = CordisSqlDriver(recovery_conn, recovery_conn, lease_ms=3000,
                                          claim_owner="gc08-worker-recovery")
        recovery_writer = SettlementProjectionWriter(recovery_driver)
        gateway = CountingGateway()
        worker = RuntimeWorker(recovery_driver, gateway, max_steps=2,
                               settlement_projection=recovery_writer)
        recovered = worker.drive(run6)
        check(gateway.sends == 0, "crash recovery performs zero gateway sends")
        check(recovered["steps"] == 1 and recovered["trail"][0]["disposition"] == "projection_recovery",
              f"worker recovery projects instead of redispatching: {recovered}")
        check(effect_row(world.bootstrap, crashed_step.effect_id)["status"] == "not_sent",
              "crash recovery reaches terminal not_sent")

        # Two workers projecting the same exact claim race through the versioned writer:
        # the global writer serialization makes one commit and the other exact replay.
        run7, _api7 = start_run(world)
        driver7, step7 = claim_step(world, run7)
        effect7 = effect_row(world.bootstrap, step7.effect_id)
        seed_v25_settlement(world, effect7, "known_not_sent")
        login_a = fx.open_login(world.cluster, "v29_runtime")
        login_b = fx.open_login(world.cluster, "v29_runtime")
        conn_a = login_a.connection
        conn_b = login_b.connection
        extra_connections.extend([conn_a, conn_b])
        writer_a = SettlementProjectionWriter(CordisSqlDriver(conn_a, conn_a, claim_owner="gc08-worker"))
        writer_b = SettlementProjectionWriter(CordisSqlDriver(conn_b, conn_b, claim_owner="gc08-worker"))
        barrier = threading.Barrier(2)
        results = []
        errors = []
        def race(writer_obj: Any) -> None:
            try:
                barrier.wait(timeout=10)
                results.append(writer_obj.project_effect(run7, step7.effect_id, step7.token).disposition)
            except Exception as exc:  # test diagnostic path
                errors.append(repr(exc))
        threads = [threading.Thread(target=race, args=(writer_a,)),
                   threading.Thread(target=race, args=(writer_b,))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        check(not errors, f"projection race has no errors: {errors}")
        check(sorted(results) == ["committed", "replay"],
              f"double-worker race yields one commit and one replay: {results}")
        check(len(request_rows(world.bootstrap, step7.effect_id)) == 1,
              "racing projection still writes only one effect receipt across distinct principals")

        # Exact ToolResultRecord restoration reaches the existing v1 writer.  This is a
        # narrow positive proof that projection never needs redispatch to reconstruct bytes.
        run8, _api8 = start_run(world)
        driver8, step8 = claim_step(world, run8)
        effect8 = effect_row(world.bootstrap, step8.effect_id)
        result_body = {"kind": "model_call", "result": {
            "text": "restored", "tool_calls": [], "interaction": None, "final": True, "usage": None}}
        seed_v25_settlement(world, effect8, "responded_ok", record_body=result_body, include_tool_record=True)
        restored = SettlementProjectionWriter(driver8).project_effect(run8, step8.effect_id, step8.token)
        check(restored.disposition == "committed", f"exact ToolResultRecord projects through v1 writer: {restored}")
        restored_effect = effect_row(world.bootstrap, step8.effect_id)
        check(restored_effect["status"] == "succeeded" and restored_effect["outcome_digest"] is not None,
              "responded_ok with exact record reaches terminal success without redispatch")

        # GC-07 production shape: a successful process ToolResultRecord is stored in
        # normalized_value (not exact bytes), yet projection restores the same canonical
        # semantic body and reaches terminal success without redispatch.
        run9, driver9, step9 = claim_tool_step(world)
        effect9 = effect_row(world.bootstrap, step9.effect_id)
        tool_result_body = {"kind": "tool_call", "result": {
            "output": {"value": 1}, "status": "ok", "usage": None}}
        seed_v25_settlement(world, effect9, "responded_ok", record_body=tool_result_body,
                            include_tool_record=True, record_normalized=True)
        normalized_projection = SettlementProjectionWriter(driver9).project_effect(
            run9, step9.effect_id, step9.token)
        check(normalized_projection.disposition == "committed",
              f"normalized production ToolResultRecord projects through v1 writer: {normalized_projection}")
        normalized_effect = effect_row(world.bootstrap, step9.effect_id)
        check(normalized_effect["status"] == "succeeded" and normalized_effect["outcome_digest"] is not None,
              "normalized responded_ok ToolResultRecord reaches terminal success without redispatch")

        # End-to-end production lanes: a real claimed g4v2 tool effect is executed by
        # NativeOwnerExecute's process path, settled in V25, then projected. Success and
        # typed error both terminate exactly once; projection replay cannot respawn or double-write.
        run_real_process_projection_lane(world, "success")
        run_real_process_projection_lane(world, "error")

        # G8-A: the read-only probe is the only pre-send absence proof used by the
        # per-effect lane router; it must never confuse doubt with absence.
        probe_checks(world)

        # Canonical boundary: real newlines in model/tool settlements and a real
        # Rust process projection whose response_digest must equal Python's.
        newline_settlement_checks(world)
        run_real_process_newline_vector(world)

        # The runtime role cannot write authority tables directly; the production path
        # therefore cannot bypass the writers even if compromised code tries.
        for table in ("effects", "runs"):
            try:
                with world.runtime.cursor() as cursor:
                    cursor.execute(f"UPDATE v29_cordis.{table} SET status='failed' WHERE false")
                world.runtime.commit()
                direct_write_error = None
            except Exception as exc:
                world.runtime.rollback()
                direct_write_error = exc
            check(direct_write_error is not None,
                  f"runtime cannot directly UPDATE v29_cordis.{table}")

        # Connections are IDLE after projection transactions; no transaction spans an
        # external boundary and the projection phase itself owns no external IO object.
        states = runtime_activity(world)
        check(states and all(state == "idle" for state, _count in states),
              f"runtime connections are IDLE after projection: {states}")
    finally:
        for connection in extra_connections:
            try:
                connection.close()
            except Exception:
                pass
        close_world(world)


def composer_check() -> None:
    completed = subprocess.run(
        [sys.executable, "tools/compose_cordis_projection.py", "--check"],
        cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
    )
    check(completed.returncode == 0,
          f"composer --check passes: stdout={completed.stdout} stderr={completed.stderr}")


def main() -> int:
    global CASES
    CASES = 0
    static_checks()
    composer_check()
    live_checks()
    print(f"[passed] v29 settlement projection; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
