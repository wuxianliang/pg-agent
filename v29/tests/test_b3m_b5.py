#!/usr/bin/env python3
"""B3-M-4 / B5 gate: model action outcome/settle/projection closure.

The B3-M-1/2/3 gate (`test_owner_model_action.py`) proves the frozen owner sequence
and its local report.  This independent gate proves the durable closure around it:

  * success closure   — one op31, one settle, committed projection, exact replay;
  * unknown/debt      — exception / malformed / `send_uncertain` all settle as
                        `send_uncertain`, project the Cordis effect to `unknown`, and
                        publish the deterministic `unknown_effect_debt`; the
                        `known_not_sent` refusal never settles and never projects;
  * same-identity re-read — a committed settle whose ACK was lost is re-read from the
                        original effect/token, with zero new settle and zero new
                        callback; receipt identity and digest do not move;
  * crash window      — a durable model buffer with no settle re-enters recovery with
                        zero callbacks and zero ledger calls; recovery only re-reads
                        the same identity and never fabricates a success.  A crash
                        between op31 and settle stays RECEIPTED/in_doubt: the
                        model-aware recovery promotion is a recorded residual
                        (`not_run`), and the tool-frame recovery entry — which would
                        quarantine the model buffer — is only characterised under a
                        rolled-back probe, never used as the B3-M restart path;
  * probe alignment   — `absent` / `committed` / `replay` / `in_doubt` on real owner
                        facts, with no write;
  * action-edge negatives — an over-limit action deadline and an insufficient lease
                        refuse before the callback.

The world, stubs, and request builders are imported from the existing gate; this file
adds only the B5 vectors.  A real disposable PostgreSQL scratch cluster; no network,
no pytest.  Exit 0 means pass.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_owner_model_action as gate  # noqa: E402
from v29.exec import ledger, native  # noqa: E402
from v29.exec.tool_result import GuardLocalToolResultBuffer, tool_result_file_name  # noqa: E402
from v29.runtime.settlement_projection import SettlementProjectionWriter  # noqa: E402

CASES = 0
EVIDENCE: dict[str, dict[str, Any]] = {}


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not bool(condition):
        raise AssertionError(label)


def note(name: str, **fields: Any) -> None:
    EVIDENCE[name] = dict(fields)


# ---------------------------------------------------------------------------
# Small read/count helpers (the SQL readers come from the existing gate).
# ---------------------------------------------------------------------------

def execution_row(world: SimpleNamespace, execution_id: str) -> Any:
    return gate.row(
        world.owner_connection,
        "SELECT core_state, outcome, outcome_digest FROM v29_exec.execution_records "
        " WHERE execution_id=%s AND attempt=1",
        (execution_id,),
    )


def settle_row(world: SimpleNamespace, execution_id: str) -> Any:
    return gate.row(
        world.owner_connection,
        "SELECT settle_receipt_id::text, outcome, outcome_digest, ticket_digest "
        "  FROM v29_exec.settle_receipts WHERE execution_id=%s AND attempt=1",
        (execution_id,),
    )


def model_result_row(world: SimpleNamespace, execution_id: str) -> Any:
    return gate.row(
        world.owner_connection,
        "SELECT settlement_state, effect_id::text, response_digest, normalized_value IS NOT NULL, "
        "       exact_response_bytes IS NOT NULL "
        "  FROM v29_exec.tool_result_records WHERE external_execution_id=%s AND attempt=1",
        (execution_id,),
    )


def op_counts(transport: native.PermitAuthorityTransport, start: int) -> dict[str, int]:
    names = {
        native.OP_CREATE_OBLIGATION: "claim_create",
        native.OP_CLAIM_CORE: "claim",
        native.OP_RECORD_OUTCOME: "outcome",
        native.OP_SETTLE: "settle",
    }
    counts = {name: 0 for name in names.values()}
    for op in transport.calls[start:]:
        if op in names:
            counts[names[op]] += 1
    return counts


def count_driver_settle(driver: Any) -> dict[str, int]:
    counts = {"settle": 0}
    original = driver.settle

    def settled(*args: Any, **kwargs: Any) -> Any:
        counts["settle"] += 1
        return original(*args, **kwargs)

    driver.settle = settled
    return counts


def own_model_action(world: SimpleNamespace, evidence_root: str, tag: str) -> SimpleNamespace:
    """Claim one real Cordis model effect and bind a fresh execution identity to it."""
    run_id, driver, step = gate.claim_model_step(world)
    effect_id = str(step.effect_id)
    effect = gate.effect_row(world.bootstrap, effect_id)
    execution_id = f"exec-b5-{tag}-" + uuid.uuid4().hex[:10]
    record = gate.model_record(execution_id, world.owner, world.fence, effect)
    envelope = gate.model_envelope(execution_id, effect)
    evidence_dir = gate.new_evidence_dir(evidence_root, execution_id)
    return SimpleNamespace(
        run_id=run_id, driver=driver, step=step, effect=effect, effect_id=effect_id,
        execution_id=execution_id, record=record, envelope=envelope,
        evidence_dir=evidence_dir, token=dict(step.token),
        writer=SettlementProjectionWriter(driver),
    )


def execute(world: SimpleNamespace, action: SimpleNamespace, stub: Any, *,
            auth: dict | None = None) -> tuple[int, dict]:
    return world.owner_model.execute_model(
        record=action.record,
        auth=world.auth if auth is None else auth,
        evidence_dir=action.evidence_dir,
        obligation_envelope=action.envelope,
        model_request=gate.MODEL_REQUEST,
        callback=stub,
    )


# ---------------------------------------------------------------------------
# Vector 1: success closure — op31 -> settle -> projection committed -> replay.
# ---------------------------------------------------------------------------

def run_success_closure(world: SimpleNamespace, evidence_root: str) -> SimpleNamespace:
    action = own_model_action(world, evidence_root, "ok")
    transport = world.transport
    settle_calls = count_driver_settle(action.driver)
    body = gate.success_body("b5-1 success")
    wire = hashlib.sha256(b"b5-1 stub provider wire").hexdigest()
    stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=body, wire_sha256=wire),
        connection=world.owner_connection,
    )
    call_start = len(transport.calls)
    tx_start = transport.transactions

    code, report = execute(world, action, stub)
    check(code == 0 and report.get("stage") == "settled"
          and report.get("reason") == "committed" and report.get("action_attempted") is True,
          f"success: the owner settles the real model action: {code} {report}")
    check(stub.calls == 1, "success: exactly one model callback")
    counts = op_counts(transport, call_start)
    check(counts["claim_create"] == 1 and counts["claim"] == 1
          and counts["outcome"] == 1 and counts["settle"] == 1,
          f"success: exactly one create/claim/outcome/settle: {counts}")
    check(settle_calls["settle"] == 0,
          "success: the V25 settle goes through the native owner, not driver.settle")
    check(transport.transactions - tx_start == 8,
          "success: the owner commits its eight short transactions")

    before = action.writer.probe(action.run_id, action.effect_id)
    check(before.get("status") == "committed" and before.get("reason") == "committed_fact"
          and before.get("execution_id") == action.execution_id,
          f"success: probe reads a committed fact while the effect is claimed: {before}")
    tx_after_owner = transport.transactions

    first = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    effect_after = gate.effect_row(world.bootstrap, action.effect_id)
    check(first.disposition == "committed" and first.reason == "writer_receipt"
          and first.effect_id == action.effect_id and first.execution_id == action.execution_id,
          f"success: the real projection commits the model result: {first}")
    check(effect_after["status"] == "succeeded",
          f"success: the Cordis effect terminates as succeeded: {effect_after}")
    settle_committed = settle_row(world, action.execution_id)
    receipts_committed = gate.request_rows(world.bootstrap, action.effect_id)
    check(settle_committed is not None and settle_committed[1] == "responded_ok"
          and len(settle_committed[2]) == 64,
          f"success: one settle receipt carries the outcome digest: {settle_committed}")

    second = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    check(second.disposition == "replay" and second.reason == "terminal_response",
          f"success: the repeated projection is an exact replay: {second}")
    check(gate.effect_row(world.bootstrap, action.effect_id) == effect_after
          and gate.request_rows(world.bootstrap, action.effect_id) == receipts_committed,
          "success: replay writes no second terminal fact")
    check(transport.transactions == tx_after_owner,
          "success: projection/replay never adds an owner transaction")
    check(settle_calls["settle"] == 0 and stub.calls == 1,
          "success: replay adds no driver settle and no external call")
    check(settle_row(world, action.execution_id) == settle_committed,
          "success: the settle receipt identity/digest never move")
    after = action.writer.probe(action.run_id, action.effect_id)
    check(after.get("status") == "replay" and after.get("reason") == "terminal_fact",
          f"success: probe reads the terminal fact as replay: {after}")

    body_digest = hashlib.sha256(native._json_bytes(body)).hexdigest()
    note(
        "success_closure",
        claim=counts["claim"], outcome=counts["outcome"], settle=counts["settle"],
        callback=stub.calls, driver_settle=settle_calls["settle"],
        projection=first.disposition, projection_replay=second.disposition,
        probe_before=before["status"], probe_after=after["status"],
        execution_id=action.execution_id, effect_id=action.effect_id,
        settle_receipt_id=settle_committed[0], outcome_digest=settle_committed[2],
        response_digest=body_digest,
    )
    action.probe_before = before
    action.probe_after = after
    return action


# ---------------------------------------------------------------------------
# Vector 2: unknown / debt — send_uncertain projects unknown and publishes debt.
# ---------------------------------------------------------------------------

UNKNOWN_STUBS = {
    "callback_raises": lambda world: gate.ModelStub(
        failure=RuntimeError("b5-2 callback exploded"), connection=world.owner_connection),
    "malformed_json": lambda world: gate.ModelStub(
        b'{"schema":"v29-model-action-response/v1","v":1,', connection=world.owner_connection),
    "send_uncertain": lambda world: gate.ModelStub(
        gate.response_bytes("send_uncertain", wire_sha256="a" * 64),
        connection=world.owner_connection),
}


def run_unknown_case(world: SimpleNamespace, evidence_root: str, label: str) -> None:
    action = own_model_action(world, evidence_root, "unknown-" + label)
    transport = world.transport
    stub = UNKNOWN_STUBS[label](world)
    call_start = len(transport.calls)

    code, report = execute(world, action, stub)
    check(code == 0 and report.get("stage") == "settled"
          and report.get("outcome") == "send_uncertain"
          and report.get("action_attempted") is True,
          f"[{label}] an unclassifiable model action settles as send_uncertain: {code} {report}")
    check(stub.calls == 1, f"[{label}] the callback is attempted exactly once")
    counts = op_counts(transport, call_start)
    check(counts["outcome"] == 1 and counts["settle"] == 1,
          f"[{label}] the unknown outcome still publishes one outcome and one settle: {counts}")
    evidence = gate.row(
        world.owner_connection,
        "SELECT observation, cleanup_status FROM v29_exec.evidence_index "
        " WHERE execution_id=%s AND attempt=1", (action.execution_id,))
    check(evidence == ("send_uncertain", "unknown"),
          f"[{label}] evidence cleanup is explicitly unknown: {evidence}")
    execution = execution_row(world, action.execution_id)
    check(execution is not None and execution[0] == "SETTLED" and execution[1] == "send_uncertain",
          f"[{label}] the execution is settled as send_uncertain: {execution}")
    check(model_result_row(world, action.execution_id) is None,
          f"[{label}] no durable model success is fabricated")
    settle = settle_row(world, action.execution_id)
    check(settle is not None and settle[1] == "send_uncertain",
          f"[{label}] the settle receipt records send_uncertain: {settle}")

    before = action.writer.probe(action.run_id, action.effect_id)
    check(before.get("status") == "committed" and before.get("reason") == "committed_fact",
          f"[{label}] probe reads the committed uncertain fact: {before}")
    first = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    effect_after = gate.effect_row(world.bootstrap, action.effect_id)
    check(first.disposition == "committed" and first.reason == "writer_receipt",
          f"[{label}] the projection commits the unknown outcome: {first}")
    check(effect_after["status"] == "unknown",
          f"[{label}] the Cordis effect becomes unknown, never success: {effect_after}")
    debt = gate.row(
        world.bootstrap,
        "SELECT debt_id::text, kind, state, reason_code, effect_id::text, run_id::text "
        "  FROM v29_cordis.debts WHERE effect_id=%s::uuid",
        (action.effect_id,))
    debt_id = str(uuid.UUID(hashlib.md5(
        ("v29.debt.unknown_effect.v1/" + action.effect_id).encode()).hexdigest()))
    check(debt is not None and debt[0] == debt_id and debt[1] == "execution"
          and debt[2] == "open" and debt[3] == "unknown_effect_debt"
          and debt[4] == action.effect_id and debt[5] == action.run_id,
          f"[{label}] one deterministic unknown_effect_debt is visible: {debt}")
    run_status = gate.scalar(
        world.bootstrap, "SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid", (action.run_id,))
    check(run_status == "running",
          f"[{label}] the run stays running and is blocked by the unknown effect: {run_status}")

    second = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    check(second.disposition == "replay" and second.reason == "terminal_unknown",
          f"[{label}] replaying the unknown projection is terminal_unknown: {second}")
    check(gate.effect_row(world.bootstrap, action.effect_id) == effect_after,
          f"[{label}] replay never rewrites the unknown effect")
    check(gate.scalar(
        world.bootstrap,
        "SELECT count(*) FROM v29_cordis.debts WHERE effect_id=%s::uuid",
        (action.effect_id,)) == 1, f"[{label}] replay creates no second debt")
    check(stub.calls == 1 and op_counts(transport, call_start)["settle"] == 1,
          f"[{label}] replay adds no callback and no settle")
    after = action.writer.probe(action.run_id, action.effect_id)
    check(after.get("status") == "replay" and after.get("reason") == "terminal_fact"
          and after.get("effect_status") == "unknown",
          f"[{label}] probe reads the unknown terminal fact: {after}")

    note(
        "unknown_" + label,
        claim=counts["claim"], outcome=counts["outcome"], settle=counts["settle"],
        callback=stub.calls, projection=first.disposition, projection_replay=second.disposition,
        probe_before=before["status"], probe_after=after["status"],
        execution_id=action.execution_id, effect_id=action.effect_id,
        settle_receipt_id=settle[0], outcome_digest=settle[2],
        debt_id=debt[0], run_status=run_status,
    )


def run_known_not_sent(world: SimpleNamespace, evidence_root: str) -> None:
    run_id, driver, step = gate.claim_model_step(world)
    effect = gate.effect_row(world.bootstrap, str(step.effect_id))
    execution_id = "exec-b5-notsent-" + uuid.uuid4().hex[:8]
    record = gate.model_record(execution_id, world.owner, world.fence, effect)
    envelope = gate.model_envelope(execution_id, effect)
    evidence_dir = gate.new_evidence_dir(evidence_root, execution_id)
    transport = world.transport
    stub = gate.ModelStub(gate.response_bytes("known_not_sent", wire_sha256="a" * 64),
                          connection=world.owner_connection)
    call_start = len(transport.calls)
    code, report = world.owner_model.execute_model(
        record=record, auth=world.auth, evidence_dir=evidence_dir,
        obligation_envelope=envelope, model_request=gate.MODEL_REQUEST, callback=stub)
    check(code == 1 and report.get("stage") == "model_action"
          and report.get("reason") == "known_not_sent"
          and report.get("action_attempted") is False,
          f"known_not_sent: the frozen zero-send refusal holds: {code} {report}")
    check(stub.calls == 1, "known_not_sent: exactly one callback proves the zero send")
    counts = op_counts(transport, call_start)
    check(counts["outcome"] == 0 and counts["settle"] == 0,
          f"known_not_sent: no outcome and no settle are written: {counts}")
    check(execution_row(world, execution_id) == ("DISPATCHED", None, None),
          "known_not_sent: the original execution stays un-settled")
    check(settle_row(world, execution_id) is None, "known_not_sent: no settle receipt exists")

    writer = SettlementProjectionWriter(driver)
    projected = writer.project_effect(run_id, str(step.effect_id), dict(step.token))
    check(projected.disposition == "not_run" and projected.reason == "settle_receipt_absent_or_ambiguous",
          f"known_not_sent: projection refuses to invent a settlement: {projected}")
    check(gate.effect_row(world.bootstrap, str(step.effect_id))["status"] == "claimed",
          "known_not_sent: the claimed effect is untouched")
    probe = writer.probe(run_id, str(step.effect_id))
    check(probe.get("status") == "in_doubt" and probe.get("reason") == "settle_receipt_absent_or_ambiguous",
          f"known_not_sent: probe reports in_doubt, never success: {probe}")
    check(gate.scalar(
        world.bootstrap, "SELECT count(*) FROM v29_cordis.debts WHERE effect_id=%s::uuid",
        (str(step.effect_id),)) == 0, "known_not_sent: no unknown debt is fabricated")
    note(
        "known_not_sent",
        claim=counts["claim"], outcome=counts["outcome"], settle=counts["settle"],
        callback=stub.calls, projection=projected.disposition,
        probe=probe["status"], execution_id=execution_id, effect_id=str(step.effect_id),
    )


# ---------------------------------------------------------------------------
# Vector 3: settle committed, ACK lost — same identity re-read only.
# ---------------------------------------------------------------------------

def run_ack_loss_reread(world: SimpleNamespace, evidence_root: str) -> None:
    action = own_model_action(world, evidence_root, "ack")
    transport = world.transport
    settle_calls = count_driver_settle(action.driver)
    body = gate.success_body("b5-3 ack loss")
    stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=body,
                            wire_sha256=hashlib.sha256(b"b5-3 wire").hexdigest()),
        connection=world.owner_connection,
    )
    transport.lose_next_ack(native.OP_SETTLE)
    call_start = len(transport.calls)

    code, report = execute(world, action, stub)
    check(code == 3 and report.get("stage") == "settle"
          and report.get("reason") == "settle_wire_unknown"
          and report.get("action_attempted") is True,
          f"ack loss: the owner reports the lost settle ACK as unknown: {code} {report}")
    check(stub.calls == 1, "ack loss: the single action already happened")
    check(not transport.ack_loss_ops, "ack loss: the one-shot ACK fault was consumed")
    counts = op_counts(transport, call_start)
    check(counts["outcome"] == 1 and counts["settle"] == 1,
          f"ack loss: one outcome and one settle attempt: {counts}")
    check("settle_receipt_id" not in report and report.get("outcome_digest") is None,
          f"ack loss: the owner cannot see the committed receipt: {report}")

    execution_committed = execution_row(world, action.execution_id)
    settle_committed = settle_row(world, action.execution_id)
    check(execution_committed is not None and execution_committed[0] == "SETTLED"
          and execution_committed[1] == "responded_ok",
          f"ack loss: PostgreSQL committed before the ACK was lost: {execution_committed}")
    check(settle_committed is not None and settle_committed[1] == "responded_ok"
          and settle_committed[2] == execution_committed[2],
          f"ack loss: exactly one committed settle receipt: {settle_committed}")

    settle_calls_before = settle_calls["settle"]
    first = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    check(first.disposition == "committed" and first.reason == "writer_receipt",
          f"ack loss: the original effect/token re-reads the committed fact: {first}")
    effect_after = gate.effect_row(world.bootstrap, action.effect_id)
    check(effect_after["status"] == "succeeded",
          f"ack loss: the re-read terminates the effect as succeeded: {effect_after}")
    receipts_after = gate.request_rows(world.bootstrap, action.effect_id)

    second = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    check(second.disposition == "replay" and second.reason == "terminal_response",
          f"ack loss: the second re-read is a replay: {second}")
    check(gate.effect_row(world.bootstrap, action.effect_id) == effect_after
          and gate.request_rows(world.bootstrap, action.effect_id) == receipts_after,
          "ack loss: re-read writes no second terminal fact")
    check(op_counts(transport, call_start)["settle"] == 1 and stub.calls == 1
          and settle_calls["settle"] == settle_calls_before,
          "ack loss: re-read adds no settle, no callback, and no driver settle")
    check(settle_row(world, action.execution_id) == settle_committed,
          "ack loss: receipt identity and outcome digest do not move")

    recovery_stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=gate.success_body("b5-3 must not run")),
        connection=world.owner_connection)
    recovery_start = len(transport.calls)
    code_repeat, repeat = execute(world, action, recovery_stub)
    check(code_repeat == 1 and repeat.get("stage") == "tool_result_recovery"
          and repeat.get("reason") == "durable_tool_result_exists"
          and repeat.get("action_attempted") is False,
          f"ack loss: a repeat action closes into recovery: {code_repeat} {repeat}")
    check(recovery_stub.calls == 0 and transport.calls[recovery_start:] == [],
          "ack loss: the recovery repeat invokes no callback and no ledger op")
    note(
        "ack_loss_reread",
        claim=counts["claim"], outcome=counts["outcome"], settle_attempt=counts["settle"],
        settle_committed=1, callback=stub.calls,
        projection=first.disposition, projection_replay=second.disposition,
        execution_id=action.execution_id, effect_id=action.effect_id,
        settle_receipt_id=settle_committed[0], outcome_digest=settle_committed[2],
        receipt_unchanged=True,
    )


# ---------------------------------------------------------------------------
# Vector 4: crash window — durable buffer, no settle, recovery re-reads identity.
# ---------------------------------------------------------------------------

def run_crash_slot_only(world: SimpleNamespace, evidence_root: str) -> None:
    execution_id = "exec-b5-crashslot-" + uuid.uuid4().hex[:8]
    record = gate.model_record(execution_id, world.owner, world.fence)
    envelope = gate.model_envelope(execution_id)
    evidence_dir = gate.new_evidence_dir(evidence_root, execution_id)
    payload = gate.response_bytes("responded_ok", body=gate.success_body("b5-4 durable"))
    slot = GuardLocalToolResultBuffer(evidence_dir, execution_id, 1).write_exact_once(payload)
    check(Path(slot.path).name == tool_result_file_name(execution_id, 1, slot.digest),
          "crash slot: the frozen digest-addressed slot is durable")
    transport = world.transport
    stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=gate.success_body("b5-4 must not run")),
        connection=world.owner_connection)
    call_start = len(transport.calls)
    request_start = len(transport.requests)
    tx_start = transport.transactions

    code, report = world.owner_model.execute_model(
        record=record, auth=world.auth, evidence_dir=evidence_dir,
        obligation_envelope=envelope, model_request=gate.MODEL_REQUEST, callback=stub)
    check(code == 1 and report.get("stage") == "tool_result_recovery"
          and report.get("reason") == "durable_tool_result_exists"
          and report.get("action_attempted") is False,
          f"crash slot: the entry re-enters recovery before any ledger mutation: {code} {report}")
    check(stub.calls == 0, "crash slot: recovery invokes zero callbacks")
    check(transport.calls[call_start:] == [] and transport.requests[request_start:] == []
          and transport.transactions == tx_start,
          "crash slot: recovery performs zero ledger calls")
    check(gate.scalar(
        world.owner_connection,
        "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s",
        (execution_id,)) == 0, "crash slot: no execution record exists")
    check(gate.scalar(
        world.owner_connection,
        "SELECT count(*) FROM v29_exec.external_obligations WHERE external_execution_id=%s",
        (execution_id,)) == 0, "crash slot: no obligation exists")
    check(guard_digest(evidence_dir, execution_id) == slot.digest,
          "crash slot: the durable buffer digest is unchanged")

    recovered = native.NativeOwnerExecute(transport).recover(
        record, world.auth, evidence_dir, envelope)
    check(recovered.get("status") == "Missing" and recovered.get("reason") == "missing_original"
          and recovered.get("action_attempted") is False
          and recovered.get("spawn_attempted") is False,
          f"crash slot: owner recovery re-reads the identity and finds no original: {recovered}")
    check(recovered.get("status") not in {"Promoted", "Settled"},
          "crash slot: owner recovery never fabricates a success")
    check(transport.calls[call_start:] == [] and transport.transactions == tx_start,
          "crash slot: owner recovery performs zero ledger calls")
    check(world.owner_connection.get_transaction_status() == 0,
          "crash slot: owner recovery leaves the connection IDLE")
    check(guard_digest(evidence_dir, execution_id) == slot.digest
          and os.listdir(evidence_dir) == [Path(slot.path).name],
          "crash slot: owner recovery re-reads the same slot and digest only")
    note(
        "crash_slot_only",
        claim=0, outcome=0, settle=0, callback=stub.calls,
        entry_stage=report.get("stage"), recovery_status=recovered.get("status"),
        execution_id=execution_id, local_buffer_digest=slot.digest,
    )


def guard_digest(evidence_dir: str, execution_id: str) -> str | None:
    slot = GuardLocalToolResultBuffer(evidence_dir, execution_id, 1).inspect()
    return None if slot is None else slot.digest


def run_crash_before_settle(world: SimpleNamespace, evidence_root: str) -> SimpleNamespace:
    action = own_model_action(world, evidence_root, "crash")
    transport = world.transport
    body = gate.success_body("b5-4 pre-settle crash")
    stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=body),
        connection=world.owner_connection)

    def block_settle(op: int) -> bool | None:
        return False if int(op) == native.OP_SETTLE else None

    call_start = len(transport.calls)
    transport.before_commit_hook = block_settle
    try:
        code, report = execute(world, action, stub)
    finally:
        transport.before_commit_hook = None
    check(code == 3 and report.get("stage") == "settle"
          and report.get("reason") == "pre_commit_fault"
          and report.get("action_attempted") is True,
          f"crash window: the settle is rolled back as a pre-commit fault: {code} {report}")
    check(stub.calls == 1, "crash window: the one model action already happened")
    counts = op_counts(transport, call_start)
    check(counts["outcome"] == 1 and counts["settle"] == 1,
          f"crash window: one outcome and one refused settle: {counts}")
    slot = GuardLocalToolResultBuffer(action.evidence_dir, action.execution_id, 1).inspect()
    check(slot is not None, "crash window: the durable model buffer is on disk")
    files = sorted(os.listdir(action.evidence_dir))
    check(len(files) == 2 and Path(slot.path).name in files,
          f"crash window: exactly the buffer and one evidence file exist: {files}")
    execution_crashed = execution_row(world, action.execution_id)
    check(execution_crashed is not None and execution_crashed[0] == "RECEIPTED"
          and execution_crashed[1] == "responded_ok",
          f"crash window: op31 is durable but nothing is settled: {execution_crashed}")
    check(model_result_row(world, action.execution_id) is not None
          and model_result_row(world, action.execution_id)[0] == "pending",
          f"crash window: the model result stays pending: {model_result_row(world, action.execution_id)}")
    check(settle_row(world, action.execution_id) is None,
          "crash window: no settle receipt exists")

    recovery_stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=gate.success_body("b5-4 must not rerun")),
        connection=world.owner_connection)
    tx_before = transport.transactions
    recovery_start = len(transport.calls)
    code_repeat, repeat = execute(world, action, recovery_stub)
    check(code_repeat == 1 and repeat.get("stage") == "tool_result_recovery"
          and repeat.get("reason") == "durable_tool_result_exists"
          and repeat.get("action_attempted") is False,
          f"crash window: the same execution/attempt re-enters recovery: {code_repeat} {repeat}")
    check(recovery_stub.calls == 0, "crash window: recovery invokes zero callbacks")
    check(transport.calls[recovery_start:] == [] and transport.transactions == tx_before,
          "crash window: recovery performs zero ledger calls")
    check(guard_digest(action.evidence_dir, action.execution_id) == slot.digest,
          "crash window: the durable buffer digest is unchanged")

    projected = action.writer.project_effect(action.run_id, action.effect_id, action.token)
    check(projected.disposition == "not_run"
          and projected.reason == "settle_receipt_absent_or_ambiguous",
          f"crash window: projection invents no success: {projected}")
    check(gate.effect_row(world.bootstrap, action.effect_id)["status"] == "claimed",
          "crash window: the effect stays claimed")
    probe = action.writer.probe(action.run_id, action.effect_id)
    check(probe.get("status") == "in_doubt"
          and probe.get("reason") == "settle_receipt_absent_or_ambiguous",
          f"crash window: probe reports in_doubt: {probe}")
    check(settle_row(world, action.execution_id) is None
          and execution_row(world, action.execution_id) == execution_crashed,
          "crash window: re-read adds no settle and changes no outcome")

    # RESIDUAL (fail-closed, no model-aware promotion yet): the tool-frame recovery
    # entry does not understand a canonical model buffer.  It must never fabricate a
    # success; it records quarantine debt and leaves settlement untouched.  The whole
    # probe is rolled back so this characterisation leaves no false quarantine behind;
    # the B3-M restart entry is the native startup probe above.
    cross = ledger.recover_tool_result(
        world.owner_connection,
        execution_id=action.execution_id, attempt=1, effect_id=action.effect_id,
        evidence_dir=action.evidence_dir, owner=world.owner, current_fence=world.fence,
    )
    with world.owner_connection.cursor() as cursor:
        cursor.execute(
            "SELECT reason_code, debt_class, state FROM v29_exec.v25_residual_debts "
            " WHERE execution_id=%s AND attempt=1",
            (action.execution_id,),
        )
        cross_debt = cursor.fetchone()
    world.owner_connection.rollback()
    check(world.owner_connection.get_transaction_status() == 0,
          "crash window: the cross-lane recovery probe leaves the connection IDLE")
    check(cross.get("status") == "Quarantined"
          and cross.get("reason") == "tool_result_local_missing_or_corrupt",
          f"crash window: the tool-frame recovery closes a model buffer as quarantine: {cross}")
    check(cross_debt is not None
          and cross_debt[0] == "tool_result_local_missing_or_corrupt"
          and cross_debt[1] == "quarantine" and cross_debt[2] == "quarantined",
          f"crash window: the fail-closed cross-lane path records quarantine debt: {cross_debt}")
    check(settle_row(world, action.execution_id) is None,
          "crash window: the cross-lane recovery probe settles nothing")
    check(gate.scalar(
        world.owner_connection,
        "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id=%s",
        (action.execution_id,)) == 0,
        "crash window: the rolled-back probe leaves no durable debt")
    check(guard_digest(action.evidence_dir, action.execution_id) == slot.digest,
          "crash window: the cross-lane recovery probe re-reads the same digest only")
    note(
        "crash_before_settle",
        claim=counts["claim"], outcome=counts["outcome"], settle_attempt=counts["settle"],
        settle_committed=0, callback=stub.calls, projection=projected.disposition,
        probe=probe["status"], execution_id=action.execution_id, effect_id=action.effect_id,
        local_buffer_digest=slot.digest, cross_lane_status=cross.get("status"),
        cross_lane_reason=cross.get("reason"), cross_lane_debt=cross_debt[0],
        residual="model_aware_recovery_promotion_not_run",
    )
    action.probe = probe
    return action


# ---------------------------------------------------------------------------
# Vector 5: probe alignment (absent / committed / replay / in_doubt, no write).
# ---------------------------------------------------------------------------

def run_probe_alignment(world: SimpleNamespace, evidence_root: str,
                        success: SimpleNamespace, crash: SimpleNamespace) -> None:
    run_id, driver, step = gate.claim_model_step(world)
    effect_id = str(step.effect_id)
    writer = SettlementProjectionWriter(driver)
    transport = world.transport
    tx_before = transport.transactions
    absent = writer.probe(run_id, effect_id)
    check(absent.get("status") == "absent" and absent.get("reason") == "no_obligation"
          and absent.get("effect_status") == "claimed",
          f"probe: a claimed effect without any V25 fact is absent: {absent}")
    ghost = writer.probe(run_id, str(uuid.uuid4()))
    check(ghost.get("status") == "in_doubt" and ghost.get("reason") == "effect_absent",
          f"probe: an unknown effect is in_doubt, never absent: {ghost}")

    check(success.probe_before.get("status") == "committed",
          f"probe: the settled-but-unprojected model effect is committed: {success.probe_before}")
    success_after = success.writer.probe(success.run_id, success.effect_id)
    check(success_after.get("status") == "replay"
          and success_after.get("reason") == "terminal_fact",
          f"probe: the projected model effect is replay: {success_after}")
    crash_after = crash.writer.probe(crash.run_id, crash.effect_id)
    check(crash_after.get("status") == "in_doubt"
          and crash_after.get("reason") == "settle_receipt_absent_or_ambiguous",
          f"probe: an obligation without a settle is in_doubt: {crash_after}")
    check(transport.transactions == tx_before,
          "probe: every probe above is read-only (no owner transaction)")
    note(
        "probe_alignment",
        absent=absent["status"], unknown_effect=ghost["status"],
        committed=success.probe_before["status"], replay=success_after["status"],
        in_doubt=crash_after["status"],
        execution_id=success.execution_id, effect_id=success.effect_id,
    )


# ---------------------------------------------------------------------------
# Vector 6: action-edge negatives — deadline and lease refuse before the action.
# ---------------------------------------------------------------------------

def run_action_edge_negatives(world: SimpleNamespace, evidence_root: str) -> None:
    transport = world.transport

    deadline_id = "exec-b5-deadline-" + uuid.uuid4().hex[:8]
    deadline_record = gate.model_record(deadline_id, world.owner, world.fence)
    # The frozen action-edge predicate is strictly `action_deadline_ms >
    # max_action_deadline_ms`; equality is independently unreachable because the
    # boundary authorization expiry is `created_at + max_action_deadline_ms`, so any
    # deadline at or above the limit cannot reach the callback.  max+1 exercises the
    # explicit predicate without depending on that second edge.
    deadline_record["deadline"] = {"action_deadline_ms": 60001}
    deadline_envelope = gate.model_envelope(deadline_id)
    deadline_dir = gate.new_evidence_dir(evidence_root, deadline_id)
    deadline_stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=gate.success_body("must not run")),
        connection=world.owner_connection)
    call_start = len(transport.calls)
    code, deadline_report = world.owner_model.execute_model(
        record=deadline_record, auth=world.auth, evidence_dir=deadline_dir,
        obligation_envelope=deadline_envelope, model_request=gate.MODEL_REQUEST,
        callback=deadline_stub)
    check(code == 1 and deadline_report.get("stage") == "clock_check"
          and deadline_report.get("reason") == "action_deadline_exceeds_limit"
          and deadline_report.get("action_attempted") is False,
          f"deadline: an over-limit action deadline is refused at the action edge: "
          f"{code} {deadline_report}")
    check(deadline_stub.calls == 0, "deadline: the refusal invokes zero callbacks")
    deadline_counts = op_counts(transport, call_start)
    check(deadline_counts["outcome"] == 0 and deadline_counts["settle"] == 0,
          f"deadline: the refusal publishes no outcome and no settle: {deadline_counts}")
    check(execution_row(world, deadline_id) == ("DISPATCHED", None, None),
          "deadline: the refusal leaves the claimed boundary un-settled")
    check(os.listdir(deadline_dir) == [], "deadline: the refusal writes no evidence")

    lease_id = "exec-b5-lease-" + uuid.uuid4().hex[:8]
    lease_record = gate.model_record(lease_id, world.owner, world.fence)
    lease_envelope = gate.model_envelope(lease_id)
    lease_dir = gate.new_evidence_dir(evidence_root, lease_id)
    lease_stub = gate.ModelStub(
        gate.response_bytes("responded_ok", body=gate.success_body("must not run")),
        connection=world.owner_connection)
    lease_auth = native.make_auth(world.owner, world.fence, lease_until_ms=0)
    call_start = len(transport.calls)
    code, lease_report = world.owner_model.execute_model(
        record=lease_record, auth=lease_auth, evidence_dir=lease_dir,
        obligation_envelope=lease_envelope, model_request=gate.MODEL_REQUEST,
        callback=lease_stub)
    check(code == 1 and lease_report.get("stage") == "lease_check"
          and lease_report.get("reason") == "insufficient_lease"
          and lease_report.get("action_attempted") is False,
          f"lease: an insufficient lease is refused at the action edge: {code} {lease_report}")
    check(lease_stub.calls == 0, "lease: the refusal invokes zero callbacks")
    lease_counts = op_counts(transport, call_start)
    check(lease_counts["outcome"] == 0 and lease_counts["settle"] == 0,
          f"lease: the refusal publishes no outcome and no settle: {lease_counts}")
    check(os.listdir(lease_dir) == [], "lease: the refusal writes no evidence")
    check(settle_row(world, lease_id) is None, "lease: the refusal writes no settle receipt")

    note(
        "action_edge_negatives",
        deadline_stage=deadline_report.get("stage"),
        deadline_callback=deadline_stub.calls,
        deadline_outcome=deadline_counts["outcome"], deadline_settle=deadline_counts["settle"],
        lease_stage=lease_report.get("stage"), lease_callback=lease_stub.calls,
        lease_outcome=lease_counts["outcome"], lease_settle=lease_counts["settle"],
        execution_id=deadline_id,
    )


# ---------------------------------------------------------------------------
# World lifecycle and main.
# ---------------------------------------------------------------------------

def open_b5_world() -> SimpleNamespace:
    world = gate.open_world()
    owner_connection = None
    try:
        owner = "b5-owner-" + uuid.uuid4().hex[:8]
        fence = "b5-fence-" + uuid.uuid4().hex[:8]
        owner_connection = gate.open_exec_owner_login(world.cluster, owner, fence)
        world.owner = owner
        world.fence = fence
        world.owner_connection = owner_connection
        world.auth = native.make_auth(owner, fence)
        world.transport = native.PermitAuthorityTransport(owner_connection)
        world.owner_model = native.NativeOwnerModelExecute(world.transport)
        return world
    except BaseException:
        if owner_connection is not None:
            try:
                owner_connection.close()
            except Exception:
                pass
        gate.close_world(world)
        raise


def close_b5_world(world: SimpleNamespace) -> None:
    try:
        world.owner_connection.close()
    finally:
        gate.close_world(world)


def live_checks() -> None:
    world = open_b5_world()
    try:
        with tempfile.TemporaryDirectory(prefix="v29-b3m-b5-") as evidence_root:
            success = run_success_closure(world, evidence_root)
            for label in UNKNOWN_STUBS:
                run_unknown_case(world, evidence_root, label)
            run_known_not_sent(world, evidence_root)
            run_ack_loss_reread(world, evidence_root)
            run_crash_slot_only(world, evidence_root)
            crash = run_crash_before_settle(world, evidence_root)
            run_probe_alignment(world, evidence_root, success, crash)
            run_action_edge_negatives(world, evidence_root)
    finally:
        close_b5_world(world)


def main() -> int:
    global CASES
    CASES = 0
    live_checks()
    print(json.dumps(EVIDENCE, indent=2, sort_keys=True))
    print(f"[passed] v29 b3-m-4/b5 model action closure; cases={CASES} "
          f"(setup cases={gate.CASES})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
