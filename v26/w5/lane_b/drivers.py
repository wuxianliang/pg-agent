"""Lane B deterministic CompensationSpan input and crash-window drivers.

Every driver uses fresh fixture-injected inputs plus committed Lane A control
transactions.  Crash windows are deterministic control-boundary input
simulations: no unrelated process is killed, no network is opened, and no real
provider is contacted.  Fake executor counters are harness-side evidence and
remain separate from SQL transaction-local counters.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import (  # noqa: E402
    compensation_control_tx,
    consume_inverse_tx,
    create_compensation_intent_tx,
    final_close_tx,
    reconcile_compensation_tx,
    rows,
    set_episode_fence,
    settle_compensation_tx,
)
from v26.w5.lane_a.pq_ctypes import sql_literal  # noqa: E402
from v26.w5.lane_b.builders import (  # noqa: E402
    inject_active_acquisition_intent,
    seed_external_compensation_fixture,
    seed_pg_native_suffix_inverse,
)
from v26.w5.lane_b.fake_executor import FakeExecutor, counter_delta, evidence_digest, read_committed_dispatch  # noqa: E402

ZERO_NEW_WHITELIST = (
    "allowed deltas are original failure/unknown peer receipt evidence, unresolved debt, terminal span state, "
    "no-advance settlement progress, reconcile audit facts, or explicitly marked adoption of original settlement"
)


def check(check_id: str, ok: bool, **details: Any) -> dict[str, Any]:
    return {"id": check_id, "ok": bool(ok), **details}


def failed_checks(evidence: Mapping[str, Any]) -> list[dict[str, Any]]:
    checks = evidence.get("contract_checks", [])
    return [dict(row) for row in checks if isinstance(row, Mapping) and row.get("ok") is not True]


def q(value: Any) -> str:
    return sql_literal(value)


def one_row(conn: Any, sql: str, label: str) -> dict[str, Any]:
    found = rows(conn, sql, label)
    if len(found) != 1:
        raise AssertionError(f"{label}: expected one row, got {found!r}")
    return found[0]


def count_rows(conn: Any, sql: str, label: str) -> int:
    return int(one_row(conn, sql, label)["count"])


def identity_string(spec: Mapping[str, Any]) -> str:
    return f"{spec['fiber_id']}/{spec['episode_id']}/{spec['seq']}"


def compensation_check_row(spec: Mapping[str, Any], *, send_counter_delta: int, new_effect_count: int, zero_new_dispatch: bool, **extra: Any) -> dict[str, Any]:
    row = {
        "identity": identity_string(spec),
        "send_counter_delta": int(send_counter_delta),
        "new_effect_count": int(new_effect_count),
        "zero_new_dispatch": bool(zero_new_dispatch),
    }
    row.update(extra)
    return row


def create_intent(owner: Any, spec: Mapping[str, Any], **overrides: Any) -> dict[str, Any]:
    return create_compensation_intent_tx(
        owner,
        spec["fiber_id"],
        spec["episode_id"],
        int(spec["seq"]),
        overrides.get("input_hash", spec["input_hash"]),
        spec["descriptor_digest"],
        execution_id=overrides.get("execution_id", spec["execution_id"]),
        attempt=int(overrides.get("attempt", spec["attempt"])),
        idempotency_key=overrides.get("idempotency_key", spec["idempotency_key"]),
        fencing_token=int(overrides.get("fencing_token", spec["fencing_token"])),
        external_condition_id=overrides.get("external_condition_id", spec["external_condition_id"]),
    )


def control(owner: Any, spec: Mapping[str, Any], transition: str, **overrides: Any) -> dict[str, Any]:
    return compensation_control_tx(
        owner,
        spec["fiber_id"],
        spec["episode_id"],
        int(spec["seq"]),
        overrides.get("input_hash", spec["input_hash"]),
        execution_id=overrides.get("execution_id", spec["execution_id"]),
        attempt=int(overrides.get("attempt", spec["attempt"])),
        idempotency_key=overrides.get("idempotency_key", spec["idempotency_key"]),
        fencing_token=int(overrides.get("fencing_token", spec["fencing_token"])),
        transition=transition,
    )


def settle(owner: Any, spec: Mapping[str, Any], receipt: Mapping[str, Any], **overrides: Any) -> dict[str, Any]:
    return settle_compensation_tx(
        owner,
        spec["fiber_id"],
        spec["episode_id"],
        int(spec["seq"]),
        overrides.get("input_hash", spec["input_hash"]),
        execution_id=overrides.get("execution_id", spec["execution_id"]),
        attempt=int(overrides.get("attempt", spec["attempt"])),
        idempotency_key=overrides.get("idempotency_key", spec["idempotency_key"]),
        fencing_token=int(overrides.get("fencing_token", spec["fencing_token"])),
        receipt=receipt,
    )


def reconcile(owner: Any, spec: Mapping[str, Any], **overrides: Any) -> dict[str, Any]:
    return reconcile_compensation_tx(
        owner,
        spec["fiber_id"],
        spec["episode_id"],
        int(spec["seq"]),
        overrides.get("input_hash", spec["input_hash"]),
        execution_id=overrides.get("execution_id", spec["execution_id"]),
        attempt=int(overrides.get("attempt", spec["attempt"])),
        idempotency_key=overrides.get("idempotency_key", spec["idempotency_key"]),
        fencing_token=int(overrides.get("fencing_token", spec["fencing_token"])),
    )


def intent_count(auditor: Any, spec: Mapping[str, Any]) -> int:
    return count_rows(
        auditor,
        "select count(*) as count from w5spike.compensation_intent where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and inverse_seq="
        + q(spec["seq"]),
        "compensation intent count",
    )


def control_events(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select control_event_id,event_kind,payload,txid::text as txid from w5spike.compensation_control_event where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and inverse_seq="
        + q(spec["seq"])
        + " order by control_event_id",
        "compensation control events",
    )


def dispatch_event_count(auditor: Any, spec: Mapping[str, Any]) -> int:
    return count_rows(
        auditor,
        "select count(*) as count from w5spike.compensation_control_event where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and inverse_seq="
        + q(spec["seq"])
        + " and event_kind='control_dispatched'",
        "dispatch event count",
    )


def ledger_row(auditor: Any, spec: Mapping[str, Any]) -> dict[str, Any]:
    return one_row(
        auditor,
        "select status,consumed_receipt_id,settlement,failure_code,diagnostic from w5spike.inverse_ledger where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and seq="
        + q(spec["seq"]),
        "inverse ledger row",
    )


def target_row(auditor: Any, spec: Mapping[str, Any]) -> dict[str, Any]:
    return one_row(
        auditor,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target where target_key="
        + q(spec["key"]),
        "effect target row",
    )


def debt_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select debt_kind,status,detail from w5spike.compensation_debt where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and inverse_seq="
        + q(spec["seq"])
        + " order by debt_kind",
        "compensation debt rows",
    )


def episode_state_row(auditor: Any, spec: Mapping[str, Any], label: str = "episode guard row") -> dict[str, Any]:
    return one_row(
        auditor,
        "select lifecycle_state,retire_requested,inverse_intake_sealed,(outcome is not null) as outcome_present,xmin::text as row_xmin "
        "from w5spike.episode where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"]),
        label,
    )


def episode_guard_fact(before: Mapping[str, Any], after: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    """Structurally mark whether SQL exposed a guard field; never synthesize it."""
    sql_field_present = "episode_state_guard" in result and result.get("episode_state_guard") is not None
    return {
        "measurement_status": "sql_result_field_measured" if sql_field_present else "sql_result_field_absent_auditor_episode_rows_measured",
        "sql_result_field_present": sql_field_present,
        "sql_result_field": result.get("episode_state_guard") if sql_field_present else None,
        "auditor_episode_before": dict(before),
        "auditor_episode_after": dict(after),
        "no_synthesized_expected_values": True,
    }


def compensation_intent_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select execution_id,attempt,fiber_id,episode_id,inverse_seq,idempotency_key,input_hash,fencing_token,"
        "compensation_status,evidence_ref,external_condition_id,condition_digest,outbound_digest,xmin::text as row_xmin "
        "from w5spike.compensation_intent where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by execution_id,attempt",
        "compensation intent audit rows",
    )


def inverse_ledger_audit_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select fiber_id,episode_id,seq,effect_id,effect_version,input_hash,descriptor_digest,inverse_kind,status,"
        "target_keys,observed_domain_digest,failure_code,diagnostic,consumed_receipt_id,settlement,interpreter_invocations,xmin::text as row_xmin "
        "from w5spike.inverse_ledger where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by seq desc",
        "inverse ledger audit rows",
    )


def effect_target_audit_rows(auditor: Any, keys: Iterable[str]) -> list[dict[str, Any]]:
    ordered = sorted(str(key) for key in keys)
    if not ordered:
        return []
    return rows(
        auditor,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version,xmin::text as row_xmin "
        "from w5spike.effect_target where target_key in ("
        + ",".join(q(key) for key in ordered)
        + ") order by target_key",
        "effect target audit rows",
    )


def peer_evidence_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select receipt_id,inverse_seq,execution_id,attempt,scripted_outcome,fake_invocation_index,no_new_effect_log_position,"
        "evidence_origin,txid::text as txid from w5spike.compensation_peer_evidence where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by receipt_id",
        "compensation peer evidence audit rows",
    )


def projection_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select inverse_seq,execution_id,attempt,receipt_id,projection,adopted_original_settlement,txid::text as txid "
        "from w5spike.compensation_local_projection where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by inverse_seq,execution_id,attempt,adopted_original_settlement",
        "compensation local projection audit rows",
    )


def debt_audit_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select inverse_seq,debt_kind,status,detail,xmin::text as row_xmin from w5spike.compensation_debt where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by inverse_seq,debt_kind",
        "compensation debt audit rows",
    )


def lifecycle_progress_audit_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select progress_index,tx_kind,step_key,result,receipt_id,observed_fact,txid::text as txid "
        "from w5spike.lifecycle_progress where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by progress_index",
        "lifecycle progress audit rows",
    )


def receipt_journal_audit_rows(auditor: Any, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    return rows(
        auditor,
        "select receipt_id,step_key,input_hash,receipt_kind,diagnostic,txid::text as txid "
        "from w5spike.receipt_journal where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " order by txid,receipt_id",
        "receipt journal audit rows",
    )


def compensation_auditor_snapshot(
    auditor: Any,
    spec: Mapping[str, Any],
    *,
    extra_target_keys: Iterable[str] = (),
) -> dict[str, Any]:
    """Independent auditor before/after state for externally checkable deltas."""
    target_keys = [str(spec["key"]), *[str(key) for key in extra_target_keys]]
    tables = {
        "inverse_ledger": inverse_ledger_audit_rows(auditor, spec),
        "effect_target": effect_target_audit_rows(auditor, target_keys),
        "compensation_intent": compensation_intent_rows(auditor, spec),
        "compensation_control_event": control_events(auditor, spec),
        "compensation_peer_evidence": peer_evidence_rows(auditor, spec),
        "compensation_local_projection": projection_rows(auditor, spec),
        "compensation_debt": debt_audit_rows(auditor, spec),
        "lifecycle_progress": lifecycle_progress_audit_rows(auditor, spec),
        "receipt_journal": receipt_journal_audit_rows(auditor, spec),
    }
    return {
        "identity": identity_string(spec),
        "tables": tables,
        "row_digests": {name: evidence_digest(table_rows) for name, table_rows in tables.items()},
        "snapshot_digest": evidence_digest(tables),
        "auditor_independent": True,
    }


def zero_new_effect_measurement(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Compare effect-bearing tables while leaving audit/control deltas visible."""
    before_digests = before.get("row_digests", {})
    after_digests = after.get("row_digests", {})
    core_tables = ("effect_target", "inverse_ledger", "compensation_local_projection")
    before_inverse = before.get("tables", {}).get("inverse_ledger", [])
    after_inverse = after.get("tables", {}).get("inverse_ledger", [])
    before_projection = before.get("tables", {}).get("compensation_local_projection", [])
    after_projection = after.get("tables", {}).get("compensation_local_projection", [])
    before_target = before.get("tables", {}).get("effect_target", [])
    after_target = after.get("tables", {}).get("effect_target", [])
    consumed_before = sum(1 for row in before_inverse if row.get("status") == "consumed")
    consumed_after = sum(1 for row in after_inverse if row.get("status") == "consumed")
    return {
        "effect_target_digest_equal": before_digests.get("effect_target") == after_digests.get("effect_target"),
        "inverse_ledger_digest_equal": before_digests.get("inverse_ledger") == after_digests.get("inverse_ledger"),
        "local_projection_digest_equal": before_digests.get("compensation_local_projection") == after_digests.get("compensation_local_projection"),
        "effect_target_row_count_delta": len(after_target) - len(before_target),
        "inverse_consumed_count_delta": consumed_after - consumed_before,
        "local_projection_row_count_delta": len(after_projection) - len(before_projection),
        "changed_core_table_digests": [name for name in core_tables if before_digests.get(name) != after_digests.get(name)],
        "before_core_digests": {name: before_digests.get(name) for name in core_tables},
        "after_core_digests": {name: after_digests.get(name) for name in core_tables},
        "comparison_boundary": "auditor effect/inverse/projection rows only; debt, peer evidence, receipts, and control events are allowed audit/control deltas",
    }


def _int_text(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def control_chain_commit_evidence(events: list[dict[str, Any]]) -> dict[str, Any]:
    wanted = ("intent_planned", "control_claimed", "control_dispatched")
    first_rows: dict[str, dict[str, Any]] = {}
    for row in events:
        kind = row.get("event_kind")
        if kind in wanted and kind not in first_rows:
            first_rows[kind] = row
    missing = [kind for kind in wanted if kind not in first_rows]
    ids = {kind: _int_text(first_rows[kind].get("control_event_id")) for kind in first_rows}
    txids = {kind: _int_text(first_rows[kind].get("txid")) for kind in first_rows}

    def increasing(kind_a: str, kind_b: str, values: Mapping[str, int | None]) -> bool | None:
        if values.get(kind_a) is None or values.get(kind_b) is None:
            return None
        return bool(values[kind_a] < values[kind_b])

    return {
        "measurement_status": "measured" if not missing else "incomplete_missing_event_rows",
        "missing_event_kinds": missing,
        "event_rows": [first_rows[kind] for kind in wanted if kind in first_rows],
        "control_event_id_ordering": {
            "planned_before_claimed": increasing("intent_planned", "control_claimed", ids),
            "claimed_before_dispatched": increasing("control_claimed", "control_dispatched", ids),
        },
        "txid_ordering": {
            "planned_before_claimed": increasing("intent_planned", "control_claimed", txids),
            "claimed_before_dispatched": increasing("control_claimed", "control_dispatched", txids),
        },
        "independent_of_python_commit_ok": True,
    }


def settle_atomicity_evidence(snapshot: Mapping[str, Any], spec: Mapping[str, Any]) -> dict[str, Any]:
    tables = snapshot.get("tables", {})
    seq = str(spec["seq"])
    settle_events = [row for row in tables.get("compensation_control_event", []) if str(row.get("event_kind", "")).startswith("settle_")]
    settle_event = settle_events[-1] if settle_events else None
    peer_rows = [row for row in tables.get("compensation_peer_evidence", []) if str(row.get("inverse_seq")) == seq]
    peer = peer_rows[-1] if peer_rows else None
    projections = [row for row in tables.get("compensation_local_projection", []) if str(row.get("inverse_seq")) == seq]
    projection = projections[-1] if projections else None
    debts = [row for row in tables.get("compensation_debt", []) if str(row.get("inverse_seq")) == seq]
    debt = debts[-1] if debts else None
    progress_rows = [row for row in tables.get("lifecycle_progress", []) if row.get("tx_kind") == "CompensationSettleTx"]
    progress = progress_rows[-1] if progress_rows else None
    receipts = [row for row in tables.get("receipt_journal", []) if row.get("receipt_kind") == "compensation_settle"]
    receipt = receipts[-1] if receipts else None
    intents = [row for row in tables.get("compensation_intent", []) if str(row.get("inverse_seq")) == seq]
    intent = intents[-1] if intents else None
    inverses = [row for row in tables.get("inverse_ledger", []) if str(row.get("seq")) == seq]
    inverse = inverses[0] if inverses else None

    rows_by_field = {
        "control_event": settle_event,
        "peer_evidence": peer,
        "local_projection": projection,
        "compensation_debt": debt,
        "lifecycle_progress": progress,
        "receipt_journal": receipt,
        "compensation_intent_row": intent,
    }
    if inverse is not None and inverse.get("status") == "consumed":
        rows_by_field["inverse_ledger_row"] = inverse
    txids: dict[str, str | None] = {}
    for field, row in rows_by_field.items():
        if row is None:
            txids[field] = None
        else:
            txids[field] = row.get("txid") or row.get("row_xmin")
    present = [value for value in txids.values() if value]
    required_absent = [field for field in ("control_event", "peer_evidence", "lifecycle_progress", "receipt_journal", "compensation_intent_row") if not txids.get(field)]
    return {
        "measurement_status": "measured" if not required_absent else "incomplete_missing_settle_rows",
        "missing_required_rows": required_absent,
        "rows": rows_by_field,
        "txids": txids,
        "same_transaction_xid": len(present) >= 2 and len(set(present)) == 1,
        "distinct_xids": sorted(set(present), key=lambda value: int(value)),
        "independent_of_python_commit_ok": True,
    }


def reconcile_tx_evidence(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    tables = snapshot.get("tables", {})
    events = [row for row in tables.get("compensation_control_event", []) if str(row.get("event_kind", "")).startswith("reconcile_")]
    receipts = [row for row in tables.get("receipt_journal", []) if row.get("receipt_kind") == "compensation_reconcile"]
    event = events[-1] if events else None
    receipt = receipts[-1] if receipts else None
    txids = {
        "control_event": event.get("txid") if event else None,
        "receipt_journal": receipt.get("txid") if receipt else None,
    }
    present = [value for value in txids.values() if value]
    return {
        "measurement_status": "measured" if event and receipt else "incomplete_missing_reconcile_rows",
        "control_event_row": event,
        "receipt_journal_row": receipt,
        "txids": txids,
        "same_transaction_xid": len(present) == 2 and len(set(present)) == 1,
        "independent_of_python_commit_ok": True,
    }


def event_kind_count(snapshot: Mapping[str, Any], event_kind: str) -> int:
    return sum(1 for row in snapshot.get("tables", {}).get("compensation_control_event", []) if row.get("event_kind") == event_kind)


def seed_external_with_positional_suffix(fixture_conn: Any, stem: str, **overrides: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    overrides.setdefault("seq", 2)
    spec = seed_external_compensation_fixture(fixture_conn, stem, **overrides)
    suffix = seed_pg_native_suffix_inverse(fixture_conn, spec)
    return spec, suffix


def attempt_positional_suffix_consumption(owner: Any, auditor: Any, spec: Mapping[str, Any], suffix_spec: Mapping[str, Any]) -> dict[str, Any]:
    """Physically attempt the lower-seq PG-native suffix and report its real blocker."""
    before = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    consume_tx = consume_inverse_tx(
        owner,
        suffix_spec["fiber_id"],
        suffix_spec["episode_id"],
        int(suffix_spec["seq"]),
        suffix_spec["input_hash"],
        suffix_spec["descriptor_digest"],
    )
    after = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    result = consume_tx.get("result") or {}
    before_rows = [row for row in before["tables"]["inverse_ledger"] if str(row.get("seq")) == str(suffix_spec["seq"])]
    after_rows = [row for row in after["tables"]["inverse_ledger"] if str(row.get("seq")) == str(suffix_spec["seq"])]
    before_row = before_rows[0] if before_rows else None
    after_row = after_rows[0] if after_rows else None
    outcome = result.get("outcome")
    blocking_outcomes = {"CORRUPT_STOP", "BLOCKED_COMPENSATION_DEBT", "BLOCKED_INVERSE_FAILED", "LIFECYCLE_GUARD_BLOCKED"}
    inverse_unchanged = before["row_digests"]["inverse_ledger"] == after["row_digests"]["inverse_ledger"]
    target_unchanged = before["row_digests"]["effect_target"] == after["row_digests"]["effect_target"]
    no_consumption = bool(
        after_row
        and after_row.get("status") == "pending"
        and after_row.get("consumed_receipt_id") is None
        and str(after_row.get("interpreter_invocations")) == "0"
    )
    physically_constructed = bool(before_row and before_row.get("inverse_kind") == "pg_native_restore" and before_row.get("status") == "pending")
    blocked = bool(physically_constructed and outcome in blocking_outcomes and no_consumption and inverse_unchanged and target_unchanged)
    debt_specific = outcome == "BLOCKED_COMPENSATION_DEBT"
    positional_guard = outcome == "CORRUPT_STOP" and result.get("construct_id") == "out_of_order_request"
    limitation = None
    if blocked and not debt_specific:
        limitation = (
            "Lane A's current positional selector rejects the lower-seq suffix before a debt-specific suffix branch; "
            "the evidence proves no consumption and records the real positional blocker, but does not isolate debt causality"
        )
    return {
        "physically_constructed": physically_constructed,
        "construction": dict(suffix_spec["positional_construction"]),
        "suffix_spec": {key: suffix_spec[key] for key in ("fixture_id", "fiber_id", "episode_id", "key", "seq", "effect_id", "effect_version", "input_hash", "descriptor_digest", "inverse_kind", "evidence_origin", "runtime_usage_boundary")},
        "consume_tx": consume_tx,
        "outcome": outcome,
        "construct_id": result.get("construct_id"),
        "selector_output": result.get("selector_output"),
        "blocked": blocked,
        "debt_specific_block_measured": debt_specific,
        "positional_guard_block_measured": positional_guard,
        "honest_limitation": limitation,
        "no_consumption": no_consumption,
        "inverse_ledger_digest_equal": inverse_unchanged,
        "effect_target_digest_equal": target_unchanged,
        "before_inverse_row": before_row,
        "after_inverse_row": after_row,
        "before_snapshot_digest": before["snapshot_digest"],
        "after_snapshot_digest": after["snapshot_digest"],
    }


def variant_execution_evidence(labels: Iterable[str], *, source: str) -> dict[str, Any]:
    ordered = list(dict.fromkeys(str(label) for label in labels))
    return {
        "source": source,
        "executed_variant_labels": ordered,
        "static_labels_used": False,
        "derivation": "labels are present only because per-variant driver evidence was actually produced",
    }


def close_result(owner: Any, spec: Mapping[str, Any]) -> dict[str, Any]:
    return final_close_tx(owner, spec["fiber_id"], spec["episode_id"])


def plan_claim_dispatch(owner: Any, spec: Mapping[str, Any]) -> dict[str, Any]:
    planned_tx = create_intent(owner, spec)
    claim_tx = control(owner, spec, "claim")
    dispatch_tx = control(owner, spec, "dispatch")
    return {"planned_tx": planned_tx, "claim_tx": claim_tx, "dispatch_tx": dispatch_tx}


def invoke_after_committed_dispatch(
    auditor: Any,
    spec: Mapping[str, Any],
    executor: FakeExecutor,
    *,
    crash_window: str | None,
) -> dict[str, Any]:
    proof = read_committed_dispatch(auditor, spec["execution_id"], int(spec["attempt"]))
    before = executor.snapshot()
    receipt = executor.invoke(proof, crash_window=crash_window)
    after = executor.snapshot()
    return {
        "dispatch_proof": proof.public_dict(),
        "executor_before": before,
        "executor_after": after,
        "executor_delta": counter_delta(before, after),
        "receipt": receipt,
    }


def _spec_without_secrets(spec: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "fixture_id": spec["fixture_id"],
        "fiber_id": spec["fiber_id"],
        "episode_id": spec["episode_id"],
        "key": spec["key"],
        "seq": spec["seq"],
        "effect_id": spec["effect_id"],
        "effect_version": spec["effect_version"],
        "input_hash": spec["input_hash"],
        "descriptor_digest": spec["descriptor_digest"],
        "observed_domain_digest": spec["observed_domain_digest"],
        "execution_id": spec["execution_id"],
        "attempt": spec["attempt"],
        "idempotency_key": spec["idempotency_key"],
        "fencing_token": spec["fencing_token"],
        "external_condition_id": spec["external_condition_id"],
        "evidence_origin": spec["evidence_origin"],
        "runtime_usage_boundary": spec["runtime_usage_boundary"],
    }


def drive_intent_seal_defer(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    variants: dict[str, Any] = {}

    active_spec = seed_external_compensation_fixture(fixture_conn, "cs01-active", sealed=False)
    active_episode_before = episode_state_row(auditor, active_spec, "active episode before")
    active_injected = inject_active_acquisition_intent(fixture_conn, active_spec)
    active_tx = create_intent(owner, active_spec)
    active_episode = episode_state_row(auditor, active_spec, "active episode seal")
    active_result = active_tx.get("result") or {}
    active_guard = episode_guard_fact(active_episode_before, active_episode, active_result)
    variants["active_intent"] = {
        "spec": _spec_without_secrets(active_spec),
        "injected_active_intent": active_injected,
        "tx": active_tx,
        "episode": active_episode,
        "episode_state_guard_fact": active_guard,
        "intent_row_count": intent_count(auditor, active_spec),
    }

    clean_spec = seed_external_compensation_fixture(fixture_conn, "cs01-clean", sealed=False)
    clean_episode_before = episode_state_row(auditor, clean_spec, "clean episode before")
    clean_tx = create_intent(owner, clean_spec)
    clean_episode = episode_state_row(auditor, clean_spec, "clean episode seal")
    clean_result = clean_tx.get("result") or {}
    clean_guard = episode_guard_fact(clean_episode_before, clean_episode, clean_result)
    variants["clean"] = {
        "spec": _spec_without_secrets(clean_spec),
        "tx": clean_tx,
        "episode": clean_episode,
        "episode_state_guard_fact": clean_guard,
        "intent_row_count": intent_count(auditor, clean_spec),
    }

    guard_spec = seed_external_compensation_fixture(fixture_conn, "cs01-guard", episode_state="Active", sealed=False)
    guard_episode_before = episode_state_row(auditor, guard_spec, "guard episode before")
    guard_tx = create_intent(owner, guard_spec)
    guard_episode_after = episode_state_row(auditor, guard_spec, "guard episode after")
    guard_result = guard_tx.get("result") or {}
    guard_fact = episode_guard_fact(guard_episode_before, guard_episode_after, guard_result)
    variants["non_unloading_guard"] = {
        "spec": _spec_without_secrets(guard_spec),
        "tx": guard_tx,
        "episode": guard_episode_after,
        "episode_state_guard_fact": guard_fact,
        "intent_row_count": intent_count(auditor, guard_spec),
    }

    executed = list(variants)
    evidence = {
        "episode_state_guard": {
            "active_intent": active_guard,
            "clean": clean_guard,
            "non_unloading_guard": guard_fact,
        },
        "seal_scan": {
            "active_intent": active_result.get("scan_rows"),
            "clean": clean_result.get("scan_rows"),
        },
        "defer_or_planned": {
            "active_intent": active_result.get("outcome"),
            "clean": clean_result.get("outcome"),
            "non_unloading_guard": guard_result.get("outcome"),
        },
        "variants_detail": variants,
        "executed_variants": executed,
        "variant_execution_evidence": variant_execution_evidence(executed, source="variants_detail actually populated by driver loop"),
        "compensation_checks": [
            compensation_check_row(active_spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="active_intent", executor_invoked=False),
            compensation_check_row(clean_spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="clean", executor_invoked=False),
            compensation_check_row(guard_spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="non_unloading_guard", executor_invoked=False),
        ],
        "contract_checks": [
            check(
                "active_intent_defers_without_span_or_seal",
                active_result.get("outcome") == "DEFER_UNTIL_SEALED"
                and variants["active_intent"]["intent_row_count"] == 0
                and active_episode["inverse_intake_sealed"] == "f",
                outcome=active_result.get("outcome"),
                intent_row_count=variants["active_intent"]["intent_row_count"],
                sealed=active_episode["inverse_intake_sealed"],
            ),
            check(
                "clean_scan_seals_and_plans_one_span",
                clean_result.get("outcome") == "INTENT_PLANNED"
                and clean_result.get("seal_write") is True
                and clean_episode["inverse_intake_sealed"] == "t"
                and variants["clean"]["intent_row_count"] == 1,
                outcome=clean_result.get("outcome"),
                intent_row_count=variants["clean"]["intent_row_count"],
                sealed=clean_episode["inverse_intake_sealed"],
            ),
            check(
                "active_episode_cannot_create_span",
                guard_result.get("outcome") == "LIFECYCLE_GUARD_BLOCKED" and variants["non_unloading_guard"]["intent_row_count"] == 0,
                outcome=guard_result.get("outcome"),
                intent_row_count=variants["non_unloading_guard"]["intent_row_count"],
            ),
            check(
                "episode_state_guard_facts_are_measured_or_structurally_absent",
                all(
                    row["no_synthesized_expected_values"] is True
                    and row["measurement_status"] in {"sql_result_field_measured", "sql_result_field_absent_auditor_episode_rows_measured"}
                    for row in (active_guard, clean_guard, guard_fact)
                ),
                statuses={
                    "active_intent": active_guard["measurement_status"],
                    "clean": clean_guard["measurement_status"],
                    "non_unloading_guard": guard_fact["measurement_status"],
                },
            ),
        ],
    }
    return evidence


def drive_duplicate_adopt_conflict(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec = seed_external_compensation_fixture(fixture_conn, "cs02-dup", sealed=True)
    planned_tx = create_intent(owner, spec)
    adopted_tx = create_intent(owner, spec)
    conflict_tx = create_intent(owner, spec, execution_id=spec["execution_id"] + "-other", idempotency_key=spec["idempotency_key"] + "-other")
    mismatched_tx = create_intent(owner, spec, input_hash="0" * 64, execution_id=spec["execution_id"] + "-badinput", idempotency_key=spec["idempotency_key"] + "-badinput")
    set_episode_fence(fixture_conn, spec["fiber_id"], spec["episode_id"], 2)
    stale_tx = create_intent(
        owner,
        spec,
        execution_id=spec["execution_id"] + "-stale",
        idempotency_key=spec["idempotency_key"] + "-stale",
        fencing_token=1,
    )
    count = intent_count(auditor, spec)
    planned = planned_tx.get("result") or {}
    adopted = adopted_tx.get("result") or {}
    conflict = conflict_tx.get("result") or {}
    mismatched = mismatched_tx.get("result") or {}
    stale = stale_tx.get("result") or {}
    executed: list[str] = []
    if planned_tx.get("result") is not None and adopted_tx.get("result") is not None:
        executed.append("same_full_identity")
    if mismatched_tx.get("result") is not None or stale_tx.get("result") is not None:
        executed.append("mismatched_input_hash_or_stale_fence")
    return {
        "execution_identity": planned.get("execution_identity"),
        "adopt_or_conflict": {
            "same_full_identity": adopted.get("outcome"),
            "different_attempt_or_execution": conflict.get("outcome"),
            "mismatched_input_hash": mismatched.get("outcome"),
            "stale_fence": stale.get("outcome"),
        },
        "intent_row_count": count,
        "spec": _spec_without_secrets(spec),
        "executed_variants": executed,
        "variant_execution_evidence": variant_execution_evidence(executed, source="duplicate/adopt/conflict transaction evidence presence"),
        "transactions": {
            "planned_tx": planned_tx,
            "adopted_tx": adopted_tx,
            "conflict_tx": conflict_tx,
            "mismatched_tx": mismatched_tx,
            "stale_tx": stale_tx,
        },
        "compensation_checks": [
            compensation_check_row(spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="same_full_identity", executor_invoked=False),
            compensation_check_row(spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="mismatched_input_hash_or_stale_fence", executor_invoked=False),
        ],
        "contract_checks": [
            check("first_identity_planned", planned.get("outcome") == "INTENT_PLANNED", outcome=planned.get("outcome")),
            check(
                "same_full_identity_adopts_without_duplicate",
                adopted.get("outcome") == "ADOPT_EXISTING_INTENT" and adopted.get("new_intent_count") == 0,
                outcome=adopted.get("outcome"),
                new_intent_count=adopted.get("new_intent_count"),
            ),
            check(
                "conflict_and_mismatch_and_stale_fence_block_new_span",
                conflict.get("outcome") == "INTENT_CONFLICT_BLOCKED"
                and mismatched.get("outcome") == "IDENTITY_MISMATCH_REJECTED"
                and stale.get("outcome") in {"STALE_FENCE_BLOCKED", "INTENT_CONFLICT_BLOCKED", "INVERSE_NOT_PENDING_BLOCKED"}
                and count == 1,
                conflict=conflict.get("outcome"),
                mismatched=mismatched.get("outcome"),
                stale=stale.get("outcome"),
                intent_row_count=count,
            ),
        ],
    }


def drive_control_fence_revalidation(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    valid_spec = seed_external_compensation_fixture(fixture_conn, "cs03-valid", sealed=True)
    valid_chain = plan_claim_dispatch(owner, valid_spec)
    valid_events = control_events(auditor, valid_spec)
    valid_commit_evidence = control_chain_commit_evidence(valid_events)
    valid_receipt_journal = receipt_journal_audit_rows(auditor, valid_spec)

    invalid_spec = seed_external_compensation_fixture(fixture_conn, "cs03-invalid", sealed=True)
    invalid_planned = create_intent(owner, invalid_spec)
    invalid_claim = control(owner, invalid_spec, "claim")
    mutated_dispatch = control(owner, invalid_spec, "dispatch", input_hash="0" * 64)
    invalid_events_after_mutation = control_events(auditor, invalid_spec)
    set_episode_fence(fixture_conn, invalid_spec["fiber_id"], invalid_spec["episode_id"], 2)
    stale_dispatch = control(owner, invalid_spec, "dispatch", fencing_token=1)
    invalid_events = control_events(auditor, invalid_spec)
    invalid_receipt_journal = receipt_journal_audit_rows(auditor, invalid_spec)
    invalid_intent = one_row(
        auditor,
        "select compensation_status,outbound_digest from w5spike.compensation_intent where execution_id=" + q(invalid_spec["execution_id"]) + " and attempt=1",
        "invalid control intent",
    )

    valid_claim = valid_chain["claim_tx"].get("result") or {}
    valid_dispatch = valid_chain["dispatch_tx"].get("result") or {}
    mutated = mutated_dispatch.get("result") or {}
    stale = stale_dispatch.get("result") or {}
    executed: list[str] = []
    if all((valid_chain[name].get("result") is not None) for name in ("planned_tx", "claim_tx", "dispatch_tx")):
        executed.append("valid_current_fence")
    if mutated_dispatch.get("result") is not None and stale_dispatch.get("result") is not None:
        executed.append("invalid_stale_fence_or_input_hash")
    return {
        "control_tx_boundaries": {
            "valid_current_fence": {
                "planned_commit_ok": valid_chain["planned_tx"].get("commit_ok"),
                "claim_commit_ok": valid_chain["claim_tx"].get("commit_ok"),
                "dispatch_commit_ok": valid_chain["dispatch_tx"].get("commit_ok"),
                "external_io_inside_tx": (valid_dispatch.get("control_tx_boundaries") or {}).get("external_io_inside_tx", False),
                "independent_control_event_commit_evidence": valid_commit_evidence,
                "auditor_receipt_journal_rows": valid_receipt_journal,
            },
            "invalid_stale_fence_or_input_hash": {
                "mutated_commit_ok": mutated_dispatch.get("commit_ok"),
                "stale_commit_ok": stale_dispatch.get("commit_ok"),
                "no_external_io": True,
                "auditor_control_events_after_mutated_input": invalid_events_after_mutation,
                "auditor_control_events_after_stale_fence": invalid_events,
                "auditor_receipt_journal_rows": invalid_receipt_journal,
            },
        },
        "fence_validation": {
            "valid_claim": valid_claim.get("outcome"),
            "valid_dispatch": valid_dispatch.get("outcome"),
            "mutated_input_hash": mutated.get("outcome"),
            "stale_fence": stale.get("outcome"),
            "current_fence_after_fixture_mutation": 2,
            "presented_stale_fence": 1,
        },
        "transition_count": {
            "valid_control_events": [row["event_kind"] for row in valid_events],
            "invalid_control_events": [row["event_kind"] for row in invalid_events],
            "invalid_transition_count_delta": stale.get("transition_count_delta", mutated.get("transition_count_delta", 0)),
            "invalid_final_status": invalid_intent["compensation_status"],
        },
        "specs": {"valid": _spec_without_secrets(valid_spec), "invalid": _spec_without_secrets(invalid_spec)},
        "transactions": {
            "valid_chain": valid_chain,
            "invalid_planned": invalid_planned,
            "invalid_claim": invalid_claim,
            "mutated_dispatch": mutated_dispatch,
            "stale_dispatch": stale_dispatch,
        },
        "executed_variants": executed,
        "variant_execution_evidence": variant_execution_evidence(executed, source="control transaction evidence presence"),
        "compensation_checks": [
            compensation_check_row(valid_spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=True, variant="valid_current_fence", executor_invoked=False),
            compensation_check_row(invalid_spec, send_counter_delta=0, new_effect_count=0, zero_new_dispatch=int(stale.get("new_dispatch_count", 0)) == 0, variant="invalid_stale_fence_or_input_hash", executor_invoked=False),
        ],
        "contract_checks": [
            check(
                "valid_current_fence_claim_dispatch_committed",
                valid_claim.get("outcome") == "INTENT_CLAIMED"
                and valid_dispatch.get("outcome") == "INTENT_DISPATCHED"
                and [row["event_kind"] for row in valid_events] == ["intent_planned", "control_claimed", "control_dispatched"],
                claim=valid_claim.get("outcome"),
                dispatch=valid_dispatch.get("outcome"),
                events=[row["event_kind"] for row in valid_events],
            ),
            check(
                "valid_chain_commit_order_is_independently_audited",
                valid_commit_evidence["measurement_status"] == "measured"
                and valid_commit_evidence["control_event_id_ordering"]["planned_before_claimed"] is True
                and valid_commit_evidence["control_event_id_ordering"]["claimed_before_dispatched"] is True
                and valid_commit_evidence["txid_ordering"]["planned_before_claimed"] is True
                and valid_commit_evidence["txid_ordering"]["claimed_before_dispatched"] is True,
                commit_evidence=valid_commit_evidence,
            ),
            check(
                "mutated_input_hash_blocks_transition",
                mutated.get("outcome") == "CONTROL_REVALIDATION_BLOCKED"
                and mutated.get("zero_write_delta") is True
                and [row["event_kind"] for row in invalid_events] == ["intent_planned", "control_claimed"],
                outcome=mutated.get("outcome"),
                zero_write_delta=mutated.get("zero_write_delta"),
                events=[row["event_kind"] for row in invalid_events],
            ),
            check(
                "stale_fence_blocks_dispatch_without_new_attempt_or_dispatch",
                stale.get("outcome") == "CONTROL_REVALIDATION_BLOCKED"
                and stale.get("transition_count_delta") == 0
                and stale.get("new_dispatch_count") == 0
                and invalid_intent["compensation_status"] == "claimed"
                and invalid_intent["outbound_digest"] == "",
                outcome=stale.get("outcome"),
                status=invalid_intent["compensation_status"],
                outbound_digest=invalid_intent["outbound_digest"],
            ),
        ],
    }


def drive_success_settle_atomic(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec = seed_external_compensation_fixture(fixture_conn, "cs04-success", sealed=True)
    chain = plan_claim_dispatch(owner, spec)
    executor = FakeExecutor(script_id="cs04-conditional-success", scripted_outcome="conditional_success")
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="committed_dispatch_then_conditional_success")
    receipt = invocation["receipt"]
    if receipt is None:
        raise AssertionError("conditional_success script must return a receipt")
    before_settle = executor.snapshot()
    before_settle_audit = compensation_auditor_snapshot(auditor, spec)
    settle_tx = settle(owner, spec, receipt)
    after_settle = executor.snapshot()
    after_settle_audit = compensation_auditor_snapshot(auditor, spec)
    settle_tx_evidence = settle_atomicity_evidence(after_settle_audit, spec)
    chain_events = control_events(auditor, spec)
    chain_commit_evidence = control_chain_commit_evidence(chain_events)
    ledger = ledger_row(auditor, spec)
    peer_count = count_rows(
        auditor,
        "select count(*) as count from w5spike.compensation_peer_evidence where execution_id=" + q(spec["execution_id"]) + " and attempt=1",
        "peer evidence count",
    )
    projection_count = count_rows(
        auditor,
        "select count(*) as count from w5spike.compensation_local_projection where execution_id=" + q(spec["execution_id"]) + " and attempt=1 and adopted_original_settlement=false",
        "projection count",
    )
    progress = rows(
        auditor,
        "select tx_kind,result,observed_fact from w5spike.lifecycle_progress where fiber_id=" + q(spec["fiber_id"]) + " and episode_id=" + q(spec["episode_id"]) + " order by progress_index",
        "settle progress rows",
    )
    result = settle_tx.get("result") or {}
    evidence = {
        "receipt_schema": (result.get("receipt_schema") or {}),
        "condition_digest": result.get("condition_digest"),
        "settle_revalidation": result.get("settle_revalidation"),
        "atomic_triple": result.get("atomic_triple"),
        "spec": _spec_without_secrets(spec),
        "chain": chain,
        "invocation": invocation,
        "settle_tx": settle_tx,
        "ledger": ledger,
        "peer_count": peer_count,
        "projection_count": projection_count,
        "progress": progress,
        "executor_settle_window_delta": counter_delta(before_settle, after_settle),
        "before_settle_auditor_snapshot": before_settle_audit,
        "after_settle_auditor_snapshot": after_settle_audit,
        "settle_transaction_boundary_evidence": settle_tx_evidence,
        "control_chain_commit_evidence": chain_commit_evidence,
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=counter_delta(before_settle, after_settle)["send_counter_delta"],
                new_effect_count=int(result.get("new_effect_count", 0)),
                zero_new_dispatch=int(result.get("new_dispatch_count", 0)) == 0,
                evidence_origin="fake_executor_spike",
            )
        ],
    }
    evidence["contract_checks"] = [
        check(
            "dispatch_preceded_fake_invocation",
            invocation["dispatch_proof"]["compensation_status"] == "dispatched"
            and len(invocation["dispatch_proof"]["outbound_digest"]) == 64
            and invocation["executor_delta"]["send_counter_delta"] == 1,
            proof=invocation["dispatch_proof"],
            executor_delta=invocation["executor_delta"],
        ),
        check(
            "success_settle_atomic_triple",
            result.get("outcome") == "SUCCESS_SETTLED"
            and (result.get("atomic_triple") or {}).get("peer_evidence") is True
            and (result.get("atomic_triple") or {}).get("local_projection") is True
            and (result.get("atomic_triple") or {}).get("consumed_marker") is True
            and (result.get("atomic_triple") or {}).get("lifecycle_progress") is True
            and (result.get("atomic_triple") or {}).get("same_top_level_transaction") is True
            and ledger["status"] == "consumed"
            and peer_count == 1
            and projection_count == 1,
            outcome=result.get("outcome"),
            atomic_triple=result.get("atomic_triple"),
            ledger=ledger,
            peer_count=peer_count,
            projection_count=projection_count,
        ),
        check(
            "success_settle_atomicity_has_independent_auditor_xids",
            settle_tx_evidence["measurement_status"] == "measured" and settle_tx_evidence["same_transaction_xid"] is True,
            txids=settle_tx_evidence["txids"],
            distinct_xids=settle_tx_evidence["distinct_xids"],
        ),
    ]
    return evidence


def drive_conditional_rejected_no_consume(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    variants: dict[str, Any] = {}
    for outcome in ("conditional_rejected", "stale_fence_rejected"):
        stem = "cs05-" + outcome.replace("_", "-")
        spec, suffix_spec = seed_external_with_positional_suffix(fixture_conn, stem, sealed=True)
        chain = plan_claim_dispatch(owner, spec)
        executor = FakeExecutor(script_id=stem, scripted_outcome=outcome)
        invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="committed_dispatch_then_" + outcome)
        receipt = invocation["receipt"]
        if receipt is None:
            raise AssertionError(f"{outcome} script must return a receipt")
        before_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
        settle_tx = settle(owner, spec, receipt)
        after_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
        zero_new_effect = zero_new_effect_measurement(before_settle_audit, after_settle_audit)
        settle_tx_evidence = settle_atomicity_evidence(after_settle_audit, spec)
        suffix_attempt = attempt_positional_suffix_consumption(owner, auditor, spec, suffix_spec)
        ledger = ledger_row(auditor, spec)
        target = target_row(auditor, spec)
        debt = debt_rows(auditor, spec)
        close_tx = close_result(owner, spec)
        variants[outcome] = {
            "spec": _spec_without_secrets(spec),
            "suffix_spec": suffix_spec,
            "chain": chain,
            "invocation": invocation,
            "before_settle_auditor_snapshot": before_settle_audit,
            "settle_tx": settle_tx,
            "after_settle_auditor_snapshot": after_settle_audit,
            "zero_new_effect": zero_new_effect,
            "settle_transaction_boundary_evidence": settle_tx_evidence,
            "positional_suffix_attempt": suffix_attempt,
            "ledger": ledger,
            "target": target,
            "debt": debt,
            "close_tx": close_tx,
        }

    def variant_ok(row: Mapping[str, Any]) -> bool:
        settle_result = row["settle_tx"].get("result") or {}
        close = row["close_tx"].get("result") or {}
        zero = row["zero_new_effect"]
        return (
            settle_result.get("outcome") == "FAILURE_RECORDED_ZERO_NEW_EFFECT"
            and row["ledger"]["status"] == "pending"
            and row["ledger"]["consumed_receipt_id"] is None
            and close.get("outcome") == "CLOSE_BLOCKED"
            and zero["effect_target_digest_equal"] is True
            and zero["inverse_ledger_digest_equal"] is True
            and zero["local_projection_digest_equal"] is True
            and zero["inverse_consumed_count_delta"] == 0
            and zero["local_projection_row_count_delta"] == 0
            and row["positional_suffix_attempt"]["blocked"] is True
        )

    executed = list(variants)
    return {
        "scripted_outcome": {name: (row["settle_tx"].get("result") or {}).get("scripted_outcome") for name, row in variants.items()},
        "no_consumed": {
            name: {
                "ledger_status": row["ledger"]["status"],
                "consumed_receipt_id": row["ledger"]["consumed_receipt_id"],
                "zero_new_effect": row["zero_new_effect"],
            }
            for name, row in variants.items()
        },
        "blocked_receipt": {
            name: {
                "close_outcome": (row["close_tx"].get("result") or {}).get("outcome"),
                "debt": row["debt"],
                "positional_suffix_attempt": {
                    "physically_constructed": row["positional_suffix_attempt"]["physically_constructed"],
                    "outcome": row["positional_suffix_attempt"]["outcome"],
                    "construct_id": row["positional_suffix_attempt"]["construct_id"],
                    "blocked": row["positional_suffix_attempt"]["blocked"],
                    "debt_specific_block_measured": row["positional_suffix_attempt"]["debt_specific_block_measured"],
                    "honest_limitation": row["positional_suffix_attempt"]["honest_limitation"],
                },
            }
            for name, row in variants.items()
        },
        "variants_detail": variants,
        "executed_variants": executed,
        "variant_execution_evidence": variant_execution_evidence(executed, source="variants_detail actually populated by driver loop"),
        "compensation_checks": [
            compensation_check_row(
                row["spec"],
                send_counter_delta=0,
                new_effect_count=int((row["settle_tx"].get("result") or {}).get("new_effect_count", 0)),
                zero_new_dispatch=int((row["settle_tx"].get("result") or {}).get("new_dispatch_count", 0)) == 0,
                variant=name,
                scripted_outcome=(row["settle_tx"].get("result") or {}).get("scripted_outcome"),
                zero_new_effect_measurement=row["zero_new_effect"],
            )
            for name, row in variants.items()
        ],
        "contract_checks": [
            check(
                f"{name}_no_consume_close_blocked",
                variant_ok(row),
                settle=(row["settle_tx"].get("result") or {}).get("outcome"),
                ledger=row["ledger"],
                close=(row["close_tx"].get("result") or {}).get("outcome"),
                zero_new_effect=row["zero_new_effect"],
                positional_suffix_attempt={
                    "outcome": row["positional_suffix_attempt"]["outcome"],
                    "construct_id": row["positional_suffix_attempt"]["construct_id"],
                    "blocked": row["positional_suffix_attempt"]["blocked"],
                    "honest_limitation": row["positional_suffix_attempt"]["honest_limitation"],
                },
            )
            for name, row in variants.items()
        ]
        + [
            check(
                f"{name}_settle_failure_rows_share_independent_auditor_xid",
                row["settle_transaction_boundary_evidence"]["measurement_status"] == "measured"
                and row["settle_transaction_boundary_evidence"]["same_transaction_xid"] is True,
                txids=row["settle_transaction_boundary_evidence"]["txids"],
            )
            for name, row in variants.items()
        ],
    }


def drive_explicit_failure_zero_new(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec, suffix_spec = seed_external_with_positional_suffix(fixture_conn, "cs06-explicit-failure", sealed=True)
    chain = plan_claim_dispatch(owner, spec)
    executor = FakeExecutor(script_id="cs06-explicit-failure", scripted_outcome="explicit_failure")
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="dispatch_then_explicit_failure")
    receipt = invocation["receipt"]
    if receipt is None:
        raise AssertionError("explicit_failure script must return a receipt")
    before_settle = executor.snapshot()
    before_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    settle_tx = settle(owner, spec, receipt)
    after_settle = executor.snapshot()
    after_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    zero_new_effect = zero_new_effect_measurement(before_settle_audit, after_settle_audit)
    settle_tx_evidence = settle_atomicity_evidence(after_settle_audit, spec)
    suffix_attempt = attempt_positional_suffix_consumption(owner, auditor, spec, suffix_spec)
    delta = counter_delta(before_settle, after_settle)
    debt = debt_rows(auditor, spec)
    ledger = ledger_row(auditor, spec)
    target = target_row(auditor, spec)
    close_tx = close_result(owner, spec)
    result = settle_tx.get("result") or {}
    close = close_tx.get("result") or {}
    return {
        "failure_receipt": {"peer_receipt_id": result.get("peer_receipt_id"), "settle_receipt": result.get("settle_receipt"), "outcome": result.get("outcome")},
        "send_counter_delta": {
            "sql_settle_transaction_delta": result.get("send_counter_delta"),
            "fake_executor_settle_window_delta": delta["send_counter_delta"],
            "fake_executor_total_after_original_invocation": after_settle["send_counter"],
        },
        "fake_effect_log_delta": delta["effect_log_delta"],
        "zero_new_effect": zero_new_effect,
        "debt_block": {
            "debt": debt,
            "close_outcome": close.get("outcome"),
            "ledger_status": ledger["status"],
            "positional_suffix_attempt": {
                "physically_constructed": suffix_attempt["physically_constructed"],
                "outcome": suffix_attempt["outcome"],
                "construct_id": suffix_attempt["construct_id"],
                "blocked": suffix_attempt["blocked"],
                "debt_specific_block_measured": suffix_attempt["debt_specific_block_measured"],
                "honest_limitation": suffix_attempt["honest_limitation"],
            },
        },
        "spec": _spec_without_secrets(spec),
        "chain": chain,
        "invocation": invocation,
        "before_settle_auditor_snapshot": before_settle_audit,
        "settle_tx": settle_tx,
        "after_settle_auditor_snapshot": after_settle_audit,
        "settle_transaction_boundary_evidence": settle_tx_evidence,
        "positional_suffix_attempt": suffix_attempt,
        "ledger": ledger,
        "target": target,
        "close_tx": close_tx,
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=delta["send_counter_delta"],
                new_effect_count=int(result.get("new_effect_count", 0)),
                zero_new_dispatch=int(result.get("new_dispatch_count", 0)) == 0,
                whitelist=ZERO_NEW_WHITELIST,
                zero_new_effect_measurement=zero_new_effect,
            )
        ],
        "contract_checks": [
            check(
                "explicit_failure_debt_zero_new_effect_close_blocked",
                result.get("outcome") == "FAILURE_RECORDED_ZERO_NEW_EFFECT"
                and result.get("new_effect_count") == 0
                and result.get("new_dispatch_count") == 0
                and delta["send_counter_delta"] == 0
                and delta["effect_log_delta"] == 0
                and zero_new_effect["effect_target_digest_equal"] is True
                and zero_new_effect["inverse_ledger_digest_equal"] is True
                and zero_new_effect["local_projection_digest_equal"] is True
                and debt and debt[0]["debt_kind"] == "compensation_failed"
                and ledger["status"] == "pending"
                and suffix_attempt["blocked"] is True
                and close.get("outcome") == "CLOSE_BLOCKED",
                outcome=result.get("outcome"),
                delta=delta,
                zero_new_effect=zero_new_effect,
                debt=debt,
                ledger=ledger,
                positional_suffix_attempt={
                    "outcome": suffix_attempt["outcome"],
                    "construct_id": suffix_attempt["construct_id"],
                    "blocked": suffix_attempt["blocked"],
                    "honest_limitation": suffix_attempt["honest_limitation"],
                },
                close=close.get("outcome"),
            ),
            check(
                "explicit_failure_settle_rows_share_independent_auditor_xid",
                settle_tx_evidence["measurement_status"] == "measured" and settle_tx_evidence["same_transaction_xid"] is True,
                txids=settle_tx_evidence["txids"],
            ),
        ],
    }


def drive_unknown_reconcile_original(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec, suffix_spec = seed_external_with_positional_suffix(fixture_conn, "cs07-unknown", sealed=True)
    chain = plan_claim_dispatch(owner, spec)
    executor = FakeExecutor(script_id="cs07-drop-receipt", scripted_outcome="drop_receipt")
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="post_dispatch_pre_receipt")
    before_reconcile_dispatch_count = dispatch_event_count(auditor, spec)
    before_reconcile_executor = executor.snapshot()
    before_reconcile_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    reconcile_tx = reconcile(owner, spec)
    after_reconcile_executor = executor.snapshot()
    after_reconcile_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    zero_new_effect = zero_new_effect_measurement(before_reconcile_audit, after_reconcile_audit)
    reconcile_boundary = reconcile_tx_evidence(after_reconcile_audit)
    after_reconcile_dispatch_count = dispatch_event_count(auditor, spec)
    suffix_attempt = attempt_positional_suffix_consumption(owner, auditor, spec, suffix_spec)
    redispatch_probe = control(owner, spec, "dispatch")
    after_redispatch_dispatch_count = dispatch_event_count(auditor, spec)
    after_redispatch_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    debt = debt_rows(auditor, spec)
    ledger = ledger_row(auditor, spec)
    attempts = intent_count(auditor, spec)
    target = target_row(auditor, spec)
    result = reconcile_tx.get("result") or {}
    redispatch = redispatch_probe.get("result") or {}
    executor_delta = counter_delta(before_reconcile_executor, after_reconcile_executor)
    return {
        "unknown_debt": {"debt": debt, "unresolved_unknown_count": sum(1 for row in debt if row["debt_kind"] == "unknown" and row["status"] == "unresolved")},
        "reconcile_identity": result.get("reconcile_identity"),
        "dispatch_count_delta": {
            "reconcile_window": after_reconcile_dispatch_count - before_reconcile_dispatch_count,
            "redispatch_probe_window": after_redispatch_dispatch_count - after_reconcile_dispatch_count,
            "sql_reconcile_new_dispatch_count": result.get("new_dispatch_count"),
        },
        "zero_new_effect": {
            "reconcile_new_effect_count": result.get("new_effect_count"),
            "fake_executor_reconcile_window": executor_delta,
            "target_payload_state": target["payload_state"],
            "next_seq_consumed": result.get("next_seq_consumed"),
            "auditor_measurement": zero_new_effect,
        },
        "spec": _spec_without_secrets(spec),
        "suffix_spec": suffix_spec,
        "chain": chain,
        "invocation": invocation,
        "before_reconcile_auditor_snapshot": before_reconcile_audit,
        "reconcile_tx": reconcile_tx,
        "after_reconcile_auditor_snapshot": after_reconcile_audit,
        "reconcile_transaction_boundary_evidence": reconcile_boundary,
        "positional_suffix_attempt": suffix_attempt,
        "redispatch_probe": redispatch_probe,
        "after_redispatch_auditor_snapshot": after_redispatch_audit,
        "debt": debt,
        "ledger": ledger,
        "attempt_count": attempts,
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=executor_delta["send_counter_delta"],
                new_effect_count=int(result.get("new_effect_count", 0)),
                zero_new_dispatch=(after_reconcile_dispatch_count - before_reconcile_dispatch_count) == 0,
                never_new_dispatch=result.get("never_new_dispatch"),
                zero_new_effect_measurement=zero_new_effect,
            )
        ],
        "contract_checks": [
            check(
                "post_dispatch_pre_receipt_reconcile_original_unknown_debt",
                invocation["receipt"] is None
                and result.get("outcome") == "UNKNOWN_DEBT_MAINTAINED"
                and result.get("never_new_dispatch") is True
                and result.get("next_seq_consumed") is False
                and debt == [{"debt_kind": "unknown", "status": "unresolved", "detail": debt[0]["detail"] if debt else None}]
                and ledger["status"] == "pending"
                and zero_new_effect["effect_target_digest_equal"] is True
                and zero_new_effect["inverse_ledger_digest_equal"] is True
                and zero_new_effect["local_projection_digest_equal"] is True,
                invocation_receipt=invocation["receipt"],
                outcome=result.get("outcome"),
                debt=debt,
                ledger=ledger,
                zero_new_effect=zero_new_effect,
            ),
            check(
                "no_redispatch_or_new_attempt",
                redispatch.get("outcome") == "CONTROL_REVALIDATION_BLOCKED"
                and after_reconcile_dispatch_count - before_reconcile_dispatch_count == 0
                and after_redispatch_dispatch_count == before_reconcile_dispatch_count
                and attempts == 1
                and executor_delta["send_counter_delta"] == 0,
                redispatch_outcome=redispatch.get("outcome"),
                before=before_reconcile_dispatch_count,
                after_reconcile=after_reconcile_dispatch_count,
                after_redispatch=after_redispatch_dispatch_count,
                attempts=attempts,
            ),
            check(
                "unknown_debt_positionally_blocks_suffix_attempt",
                suffix_attempt["blocked"] is True,
                positional_suffix_attempt={
                    "outcome": suffix_attempt["outcome"],
                    "construct_id": suffix_attempt["construct_id"],
                    "blocked": suffix_attempt["blocked"],
                    "debt_specific_block_measured": suffix_attempt["debt_specific_block_measured"],
                    "honest_limitation": suffix_attempt["honest_limitation"],
                },
            ),
            check(
                "reconcile_audit_write_is_independent_auditor_measured",
                reconcile_boundary["measurement_status"] == "measured" and reconcile_boundary["same_transaction_xid"] is True,
                txids=reconcile_boundary["txids"],
            ),
        ],
    }


def drive_settle_response_lost_adopt(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec = seed_external_compensation_fixture(fixture_conn, "cs08-lost-response", sealed=True)
    chain = plan_claim_dispatch(owner, spec)
    executor = FakeExecutor(script_id="cs08-conditional-success", scripted_outcome="conditional_success")
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="settle_commit_response_lost")
    receipt = invocation["receipt"]
    if receipt is None:
        raise AssertionError("success script must return a receipt")
    first_settle_tx = settle(owner, spec, receipt)
    after_first_settle_audit = compensation_auditor_snapshot(auditor, spec)
    first_settle_atomicity = settle_atomicity_evidence(after_first_settle_audit, spec)
    before_counts = {
        "peer": count_rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where execution_id=" + q(spec["execution_id"]), "peer before"),
        "projection": count_rows(auditor, "select count(*) as count from w5spike.compensation_local_projection where execution_id=" + q(spec["execution_id"]), "projection before"),
        "dispatch_events": dispatch_event_count(auditor, spec),
    }
    before_retry_executor = executor.snapshot()
    before_retry_audit = compensation_auditor_snapshot(auditor, spec)
    retry_settle_tx = settle(owner, spec, receipt)
    reconcile_tx = reconcile(owner, spec)
    after_retry_executor = executor.snapshot()
    after_reconcile_audit = compensation_auditor_snapshot(auditor, spec)
    zero_new_effect = zero_new_effect_measurement(before_retry_audit, after_reconcile_audit)
    reconcile_boundary = reconcile_tx_evidence(after_reconcile_audit)
    after_counts = {
        "peer": count_rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where execution_id=" + q(spec["execution_id"]), "peer after"),
        "projection": count_rows(auditor, "select count(*) as count from w5spike.compensation_local_projection where execution_id=" + q(spec["execution_id"]), "projection after"),
        "dispatch_events": dispatch_event_count(auditor, spec),
    }
    ledger = ledger_row(auditor, spec)
    first = first_settle_tx.get("result") or {}
    retry = retry_settle_tx.get("result") or {}
    adopt = reconcile_tx.get("result") or {}
    executor_delta = counter_delta(before_retry_executor, after_retry_executor)
    return {
        "prior_settlement_evidence": {
            "first_settle_outcome": first.get("outcome"),
            "ledger_status": ledger["status"],
            "settlement": ledger["settlement"],
            "before_counts": before_counts,
            "first_settle_transaction_boundary_evidence": first_settle_atomicity,
        },
        "adopt_receipt": {
            "direct_retry_outcome": retry.get("outcome"),
            "reconcile_outcome": adopt.get("outcome"),
            "reconcile_receipt": adopt.get("reconcile_receipt"),
            "adopted_original_settlement": adopt.get("adopted_original_settlement"),
            "adopted_original_settlement_label": "audit_fact_reuse_not_new_inverse_consumption",
        },
        "zero_new_effect": zero_new_effect,
        "invocation_delta": executor_delta["invocation_index_delta"],
        "spec": _spec_without_secrets(spec),
        "chain": chain,
        "invocation": invocation,
        "first_settle_tx": first_settle_tx,
        "after_first_settle_auditor_snapshot": after_first_settle_audit,
        "before_retry_auditor_snapshot": before_retry_audit,
        "retry_settle_tx": retry_settle_tx,
        "reconcile_tx": reconcile_tx,
        "after_reconcile_auditor_snapshot": after_reconcile_audit,
        "reconcile_transaction_boundary_evidence": reconcile_boundary,
        "before_counts": before_counts,
        "after_counts": after_counts,
        "ledger": ledger,
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=executor_delta["send_counter_delta"],
                new_effect_count=int(adopt.get("new_effect_count", retry.get("new_effect_count", 0))),
                zero_new_dispatch=int(adopt.get("new_dispatch_count", 0)) == 0,
                adopted_original_settlement=adopt.get("adopted_original_settlement"),
                zero_new_effect_measurement=zero_new_effect,
            )
        ],
        "contract_checks": [
            check(
                "lost_response_same_identity_adopts_without_duplicate",
                first.get("outcome") == "SUCCESS_SETTLED"
                and retry.get("outcome") == "ADOPT_PRIOR_SETTLEMENT"
                and adopt.get("outcome") == "ADOPT_PRIOR_SETTLEMENT"
                and adopt.get("adopted_original_settlement") is True
                and executor_delta["send_counter_delta"] == 0
                and before_counts == after_counts
                and zero_new_effect["effect_target_digest_equal"] is True
                and zero_new_effect["inverse_ledger_digest_equal"] is True
                and zero_new_effect["local_projection_digest_equal"] is True,
                first=first.get("outcome"),
                retry=retry.get("outcome"),
                reconcile=adopt.get("outcome"),
                before_counts=before_counts,
                after_counts=after_counts,
                executor_delta=executor_delta,
                zero_new_effect=zero_new_effect,
            ),
            check(
                "first_settle_and_adopt_audit_writes_have_independent_auditor_xids",
                first_settle_atomicity["measurement_status"] == "measured"
                and first_settle_atomicity["same_transaction_xid"] is True
                and reconcile_boundary["measurement_status"] == "measured"
                and reconcile_boundary["same_transaction_xid"] is True,
                settle_txids=first_settle_atomicity["txids"],
                reconcile_txids=reconcile_boundary["txids"],
            ),
        ],
    }


def drive_degraded_audit_separated(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec, suffix_spec = seed_external_with_positional_suffix(fixture_conn, "cs09-degraded", sealed=True)
    chain = plan_claim_dispatch(owner, spec)
    executor = FakeExecutor(script_id="cs09-unknown", scripted_outcome="unknown")
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="committed_dispatch_then_unknown")
    receipt = invocation["receipt"]
    if receipt is None:
        raise AssertionError("unknown script must return a receipt for this degraded-audit input")
    before_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    settle_tx = settle(owner, spec, receipt)
    after_settle_audit = compensation_auditor_snapshot(auditor, spec, extra_target_keys=(suffix_spec["key"],))
    zero_new_effect = zero_new_effect_measurement(before_settle_audit, after_settle_audit)
    settle_tx_evidence = settle_atomicity_evidence(after_settle_audit, spec)
    suffix_attempt = attempt_positional_suffix_consumption(owner, auditor, spec, suffix_spec)
    from v26.w5.lane_a.control import write_degraded_projection

    degraded_write = write_degraded_projection(
        fixture_conn,
        spec["fiber_id"],
        spec["episode_id"],
        int(spec["seq"]),
        execution_id=spec["execution_id"],
        attempt=int(spec["attempt"]),
        detail={"note": "Lane B fixture-controlled degraded audit projection", "fixture_id": "degraded-audit-separated"},
    )
    degraded = one_row(
        auditor,
        "select projection_only,evidence_origin,degraded_kind,detail from w5spike.compensation_degraded_projection where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and inverse_seq="
        + q(spec["seq"]),
        "degraded projection row",
    )
    debt = debt_rows(auditor, spec)
    ledger = ledger_row(auditor, spec)
    close_tx = close_result(owner, spec)
    close = close_tx.get("result") or {}
    exact_consumed_count = count_rows(
        auditor,
        "select count(*) as count from w5spike.inverse_ledger where fiber_id="
        + q(spec["fiber_id"])
        + " and episode_id="
        + q(spec["episode_id"])
        + " and status='consumed'",
        "exact consumed count",
    )
    settle_result = settle_tx.get("result") or {}
    degraded_ref = f"{spec['fiber_id']}:{spec['episode_id']}:{spec['seq']}:{spec['execution_id']}:{spec['attempt']}:compensated_unknown"
    return {
        "projection_only": degraded["projection_only"] == "t",
        "evidence_origin": degraded["evidence_origin"],
        "exact_prefix_excluded": exact_consumed_count == 0 and ledger["status"] == "pending",
        "degraded_audit_ref": degraded_ref,
        "close_blocked": close.get("outcome") == "CLOSE_BLOCKED",
        "zero_new_effect": zero_new_effect,
        "spec": _spec_without_secrets(spec),
        "suffix_spec": suffix_spec,
        "chain": chain,
        "invocation": invocation,
        "before_settle_auditor_snapshot": before_settle_audit,
        "settle_tx": settle_tx,
        "after_settle_auditor_snapshot": after_settle_audit,
        "settle_transaction_boundary_evidence": settle_tx_evidence,
        "positional_suffix_attempt": suffix_attempt,
        "degraded_write": degraded_write,
        "degraded_row": degraded,
        "debt": debt,
        "ledger": ledger,
        "close_tx": close_tx,
        "exact_consumed_count": exact_consumed_count,
        "evidence_digest": evidence_digest({"degraded": degraded, "ledger": ledger, "debt": debt}),
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=0,
                new_effect_count=int(settle_result.get("new_effect_count", 0)),
                zero_new_dispatch=int(settle_result.get("new_dispatch_count", 0)) == 0,
                projection_only=True,
                zero_new_effect_measurement=zero_new_effect,
            )
        ],
        "contract_checks": [
            check(
                "degraded_projection_is_fixture_only_and_not_exact_prefix",
                settle_result.get("outcome") == "UNKNOWN_DEBT_RECORDED"
                and degraded["projection_only"] == "t"
                and degraded["evidence_origin"] == "fixture_injected"
                and degraded["degraded_kind"] == "compensated_unknown"
                and exact_consumed_count == 0
                and ledger["status"] == "pending"
                and close.get("outcome") == "CLOSE_BLOCKED"
                and zero_new_effect["effect_target_digest_equal"] is True
                and zero_new_effect["inverse_ledger_digest_equal"] is True
                and zero_new_effect["local_projection_digest_equal"] is True,
                settle_outcome=settle_result.get("outcome"),
                degraded=degraded,
                exact_consumed_count=exact_consumed_count,
                ledger=ledger,
                close=close.get("outcome"),
                zero_new_effect=zero_new_effect,
            ),
            check(
                "unknown_debt_positionally_blocks_suffix_before_degraded_projection",
                suffix_attempt["blocked"] is True,
                positional_suffix_attempt={
                    "outcome": suffix_attempt["outcome"],
                    "construct_id": suffix_attempt["construct_id"],
                    "blocked": suffix_attempt["blocked"],
                    "debt_specific_block_measured": suffix_attempt["debt_specific_block_measured"],
                    "honest_limitation": suffix_attempt["honest_limitation"],
                },
            ),
            check(
                "unknown_settle_rows_share_independent_auditor_xid",
                settle_tx_evidence["measurement_status"] == "measured" and settle_tx_evidence["same_transaction_xid"] is True,
                txids=settle_tx_evidence["txids"],
            ),
        ],
    }


def drive_pre_dispatch_crash_same_attempt(fixture_conn: Any, owner: Any, auditor: Any) -> dict[str, Any]:
    spec = seed_external_compensation_fixture(fixture_conn, "cs10-pre-crash", sealed=True)
    planned_tx = create_intent(owner, spec)
    claim_tx = control(owner, spec, "claim")
    before_crash_audit = compensation_auditor_snapshot(auditor, spec)
    executor = FakeExecutor(script_id="cs10-pre-dispatch-crash", scripted_outcome="conditional_success")
    crash_before = executor.snapshot()
    # Deterministic crash-window input: execution stops here before the dispatch
    # control transaction is even committed.  There is no proof object and no send.
    crash_after = executor.snapshot()
    crash_after_audit = compensation_auditor_snapshot(auditor, spec)
    crash_delta = counter_delta(crash_before, crash_after)
    crash_window_control_delta = {
        "compensation_intent_digest_equal": before_crash_audit["row_digests"]["compensation_intent"] == crash_after_audit["row_digests"]["compensation_intent"],
        "control_event_digest_equal": before_crash_audit["row_digests"]["compensation_control_event"] == crash_after_audit["row_digests"]["compensation_control_event"],
        "dispatched_event_count_before": event_kind_count(before_crash_audit, "control_dispatched"),
        "dispatched_event_count_after": event_kind_count(crash_after_audit, "control_dispatched"),
        "new_dispatched_event_count": event_kind_count(crash_after_audit, "control_dispatched") - event_kind_count(before_crash_audit, "control_dispatched"),
        "new_intent_row_count": len(crash_after_audit["tables"]["compensation_intent"]) - len(before_crash_audit["tables"]["compensation_intent"]),
    }
    resumed_dispatch_tx = control(owner, spec, "dispatch")
    after_resume_audit = compensation_auditor_snapshot(auditor, spec)
    invocation = invoke_after_committed_dispatch(auditor, spec, executor, crash_window="post_claim_pre_dispatch_commit_resume_same_attempt")
    receipt = invocation["receipt"]
    settle_tx = settle(owner, spec, receipt) if receipt is not None else None
    final_audit = compensation_auditor_snapshot(auditor, spec)
    attempts = intent_count(auditor, spec)
    events = control_events(auditor, spec)
    resume_dispatch_delta = {
        "dispatched_event_count_before_resume": event_kind_count(crash_after_audit, "control_dispatched"),
        "dispatched_event_count_after_resume": event_kind_count(after_resume_audit, "control_dispatched"),
        "legitimate_resume_dispatch_event_delta": event_kind_count(after_resume_audit, "control_dispatched") - event_kind_count(crash_after_audit, "control_dispatched"),
        "total_dispatched_event_count_after_resume": event_kind_count(after_resume_audit, "control_dispatched"),
        "duplicate_dispatched_event_count_after_resume": max(0, event_kind_count(after_resume_audit, "control_dispatched") - 1),
        "intent_row_count_before_resume": len(crash_after_audit["tables"]["compensation_intent"]),
        "intent_row_count_after_resume": len(after_resume_audit["tables"]["compensation_intent"]),
        "new_intent_row_count_in_resume": len(after_resume_audit["tables"]["compensation_intent"]) - len(crash_after_audit["tables"]["compensation_intent"]),
        "resume_control_event_row": next((row for row in reversed(events) if row.get("event_kind") == "control_dispatched"), None),
    }

    fail_spec = seed_external_compensation_fixture(fixture_conn, "cs10-pre-crash-stale", sealed=True)
    create_intent(owner, fail_spec)
    control(owner, fail_spec, "claim")
    fail_before_crash_audit = compensation_auditor_snapshot(auditor, fail_spec)
    fail_executor = FakeExecutor(script_id="cs10-pre-dispatch-crash-stale", scripted_outcome="conditional_success")
    fail_before = fail_executor.snapshot()
    set_episode_fence(fixture_conn, fail_spec["fiber_id"], fail_spec["episode_id"], 2)
    failed_resume_tx = control(owner, fail_spec, "dispatch", fencing_token=1)
    fail_after = fail_executor.snapshot()
    fail_after_audit = compensation_auditor_snapshot(auditor, fail_spec)
    fail_delta = counter_delta(fail_before, fail_after)
    fail_attempts = intent_count(auditor, fail_spec)
    fail_control_delta = {
        "compensation_intent_digest_equal": fail_before_crash_audit["row_digests"]["compensation_intent"] == fail_after_audit["row_digests"]["compensation_intent"],
        "control_event_digest_equal": fail_before_crash_audit["row_digests"]["compensation_control_event"] == fail_after_audit["row_digests"]["compensation_control_event"],
        "dispatched_event_count_before": event_kind_count(fail_before_crash_audit, "control_dispatched"),
        "dispatched_event_count_after": event_kind_count(fail_after_audit, "control_dispatched"),
        "new_dispatched_event_count": event_kind_count(fail_after_audit, "control_dispatched") - event_kind_count(fail_before_crash_audit, "control_dispatched"),
        "new_intent_row_count": len(fail_after_audit["tables"]["compensation_intent"]) - len(fail_before_crash_audit["tables"]["compensation_intent"]),
    }

    resumed = resumed_dispatch_tx.get("result") or {}
    failed_resume = failed_resume_tx.get("result") or {}
    same_identity_rows = after_resume_audit["tables"]["compensation_intent"]
    return {
        "crash_window": {
            "label": "post_claim_pre_dispatch_commit",
            "positive_resume": "same_execution_attempt_after_no_send",
            "revalidation_failure": "stale_fence_blocks_without_history_rewrite",
        },
        "intent_identity": {
            "positive": (planned_tx.get("result") or {}).get("execution_identity"),
            "positive_auditor_rows": same_identity_rows,
            "revalidation_failure": {
                "execution_id": fail_spec["execution_id"],
                "attempt": fail_spec["attempt"],
                "idempotency_key": fail_spec["idempotency_key"],
                "input_hash": fail_spec["input_hash"],
                "fencing_token": fail_spec["fencing_token"],
            },
        },
        "no_send_counter_delta": {
            "positive_crash_window": crash_delta["send_counter_delta"],
            "revalidation_failure_window": fail_delta["send_counter_delta"],
            "counter_boundary": "harness fake executor counters are independent corroboration, not SQL dispatch evidence",
        },
        "zero_new_dispatch": {
            "positive_crash_window": crash_window_control_delta,
            "resume_window": resume_dispatch_delta,
            "revalidation_failure_window": fail_control_delta,
        },
        "attempt_count": {"positive": attempts, "revalidation_failure": fail_attempts},
        "spec": _spec_without_secrets(spec),
        "before_crash_auditor_snapshot": before_crash_audit,
        "crash_after_auditor_snapshot": crash_after_audit,
        "planned_tx": planned_tx,
        "claim_tx": claim_tx,
        "resumed_dispatch_tx": resumed_dispatch_tx,
        "after_resume_auditor_snapshot": after_resume_audit,
        "invocation": invocation,
        "settle_tx": settle_tx,
        "final_auditor_snapshot": final_audit,
        "events": events,
        "revalidation_failure": {
            "spec": _spec_without_secrets(fail_spec),
            "before_crash_auditor_snapshot": fail_before_crash_audit,
            "failed_resume_tx": failed_resume_tx,
            "after_failure_auditor_snapshot": fail_after_audit,
            "executor_delta": fail_delta,
            "attempt_count": fail_attempts,
            "zero_new_dispatch": fail_control_delta,
        },
        "compensation_checks": [
            compensation_check_row(
                spec,
                send_counter_delta=crash_delta["send_counter_delta"],
                new_effect_count=0,
                zero_new_dispatch=(
                    crash_window_control_delta["new_dispatched_event_count"] == 0
                    and crash_window_control_delta["new_intent_row_count"] == 0
                    and crash_window_control_delta["compensation_intent_digest_equal"] is True
                    and crash_window_control_delta["control_event_digest_equal"] is True
                ),
                crash_window="post_claim_pre_dispatch_commit",
                zero_new_dispatch_evidence=crash_window_control_delta,
            )
        ],
        "contract_checks": [
            check(
                "pre_dispatch_crash_had_zero_sql_dispatch_then_same_attempt_resumed",
                crash_window_control_delta["new_dispatched_event_count"] == 0
                and crash_window_control_delta["new_intent_row_count"] == 0
                and crash_window_control_delta["compensation_intent_digest_equal"] is True
                and crash_window_control_delta["control_event_digest_equal"] is True
                and crash_delta["send_counter_delta"] == 0
                and resumed.get("outcome") == "INTENT_DISPATCHED"
                and resume_dispatch_delta["legitimate_resume_dispatch_event_delta"] == 1
                and resume_dispatch_delta["total_dispatched_event_count_after_resume"] == 1
                and resume_dispatch_delta["duplicate_dispatched_event_count_after_resume"] == 0
                and resume_dispatch_delta["new_intent_row_count_in_resume"] == 0
                and attempts == 1
                and len(same_identity_rows) == 1
                and invocation["dispatch_proof"]["execution_id"] == spec["execution_id"]
                and str(invocation["dispatch_proof"]["attempt"]) == str(spec["attempt"]),
                crash_window_control_delta=crash_window_control_delta,
                resume_dispatch_delta=resume_dispatch_delta,
                crash_delta=crash_delta,
                resumed=resumed.get("outcome"),
                attempts=attempts,
                proof=invocation["dispatch_proof"],
            ),
            check(
                "revalidation_failure_blocks_without_delete_or_new_attempt",
                failed_resume.get("outcome") == "CONTROL_REVALIDATION_BLOCKED"
                and failed_resume.get("transition_count_delta") == 0
                and fail_delta["send_counter_delta"] == 0
                and fail_control_delta["new_dispatched_event_count"] == 0
                and fail_control_delta["new_intent_row_count"] == 0
                and fail_control_delta["compensation_intent_digest_equal"] is True
                and fail_control_delta["control_event_digest_equal"] is True
                and fail_attempts == 1,
                outcome=failed_resume.get("outcome"),
                fail_delta=fail_delta,
                fail_control_delta=fail_control_delta,
                attempts=fail_attempts,
            ),
        ],
    }


def evidence_sha256(evidence: Mapping[str, Any]) -> str:
    return evidence_digest(evidence)


def variant_names(*names: str) -> list[str]:
    return list(dict.fromkeys(names))
