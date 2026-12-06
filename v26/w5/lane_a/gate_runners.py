"""Lane A runner registrations for the W5 C0 gate skeleton.

These runners execute real Lane A SQL behavior in fresh scratch PostgreSQL
clusters.  They emit observations only; Lane C remains the sole comparator.
"""
from __future__ import annotations

import json
import time
from typing import Any, Mapping

from .control import (
    W5Scratch,
    compare_snapshots,
    consume_inverse_tx,
    final_close_tx,
    inverse_identity,
    restore_piece,
    rows,
    seed_episode,
    stable_digest,
    system_table_snapshot,
    target_key_diff,
    update_inverse_status,
    write_acquire_intent,
    write_inverse,
    write_target,
)
from .pq_ctypes import sql_literal

A_CELL_IDS = (
    "W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-01c-positive-current-owner",
    "W5-02a-missing-target", "W5-02b-same-id-different-version", "W5-02c-partial-domain-mismatch",
    "W5-02d-positive-exact-reclaim", "W5-02e-ordinary-inverse-error", "W5-02f-outer-abort-control",
    "W5-02g-consumed-retry-adopt", "W5-02h-identity-mismatch-rejected", "W5-02i-failed-resume-no-auto-retry",
    "W5-02j-corrupt-stop-regression", "W5-02k-first-seal-scan-defer-and-seal",
)


def _digest(value: Any) -> str:
    return stable_digest(value)


def _obs(kind: str, evidence: dict[str, Any], ref: dict[str, Any], variants=(), ok: bool = True, reason: str = "complete Lane A runtime observation") -> dict[str, Any]:
    return {
        "observation_kind": "observed_pass" if ok else "observed_violation",
        "evidence": evidence,
        "evidence_ref": ref,
        "iterations": [1],
        "variants": list(variants),
        "reason": reason if ok else "Lane A runtime result differed from required cell shape",
    }


def _register_scratch_connections(context: Mapping[str, Any], scratch: W5Scratch) -> None:
    register = context.get("register_connection") if isinstance(context, Mapping) else None
    if callable(register):
        for conn in scratch.connections:
            register(conn)


def _connect(context: Mapping[str, Any], scratch: W5Scratch):
    out = []
    for role, name in (("w5_fixture", "gate_fixture"), ("w5_owner", "gate_owner"), ("w5_auditor", "gate_auditor")):
        conn = scratch.connect(role, name)
        out.append(conn)
        register = context.get("register_connection") if isinstance(context, Mapping) else None
        if callable(register):
            register(conn)
    return out


def _base(fx, fiber: str, ep: str, key: str, effect: str = "e", version: int = 1, target_effect=None, target_version=None, sealed: bool = True):
    seed_episode(fx, fiber, ep, state="Unloading", retire_requested=True, sealed=sealed)
    if key:
        write_target(fx, key, target_effect or effect, target_version if target_version is not None else version, {"state": "new"}, 7)
    input_hash, descriptor_digest, _ = inverse_identity(fiber, ep, 1, effect, version, [key] if key else ["K-absent"])
    write_inverse(
        fx,
        fiber,
        ep,
        1,
        effect,
        version,
        [key] if key else ["K-absent"],
        {(key or "K-absent"): restore_piece(effect, version, 1, {"state": "old"})},
    )
    return input_hash, descriptor_digest


def _run(context, cell: str, fn):
    try:
        with W5Scratch(prefix="v26-w5-gate-a-") as scratch:
            try:
                fixture, owner, auditor = _connect(context, scratch)
                return fn(fixture, owner, auditor)
            finally:
                _register_scratch_connections(context, scratch)
    except Exception as exc:  # noqa: BLE001 - infrastructure must remain distinguishable from a measurement
        return {
            "observation_kind": "probe_unbuildable",
            "evidence": {},
            "evidence_ref": {"scenario": cell},
            "iterations": [],
            "variants": [],
            "reason": "runner infrastructure exception",
            "infrastructure_error": type(exc).__name__ + ": " + str(exc)[:500],
        }


def _where_episode(fiber: str, episode: str) -> str:
    return "where fiber_id=" + sql_literal(fiber) + " and episode_id=" + sql_literal(episode)


def _snapshot(auditor, table: str, where_sql: str = "", order_sql: str = "") -> dict[str, Any]:
    return system_table_snapshot(auditor, table, where_sql=where_sql, order_sql=order_sql, label="gate " + table)


def _scoped_state(auditor, fiber: str, episode: str, target_keys: list[str]) -> dict[str, dict[str, Any]]:
    episode_where = _where_episode(fiber, episode)
    key_list = ",".join(sql_literal(key) for key in target_keys)
    target_where = "where target_key in (" + key_list + ")" if key_list else "where false"
    return {
        "inverse_ledger": _snapshot(auditor, "inverse_ledger", episode_where, "order by seq"),
        "effect_target": _snapshot(auditor, "effect_target", target_where, "order by target_key"),
        "lifecycle_progress": _snapshot(auditor, "lifecycle_progress", episode_where, "order by progress_index"),
        "receipt_journal": _snapshot(auditor, "receipt_journal", episode_where, "order by receipt_id"),
        "inverse_probe_event": _snapshot(auditor, "inverse_probe_event", episode_where, "order by probe_id"),
        "compensation_intent": _snapshot(auditor, "compensation_intent", episode_where, "order by execution_id,attempt"),
        "compensation_debt": _snapshot(auditor, "compensation_debt", episode_where, "order by inverse_seq,debt_kind"),
        "compensation_local_projection": _snapshot(auditor, "compensation_local_projection", episode_where, "order by inverse_seq,execution_id,attempt,adopted_original_settlement"),
        "compensation_peer_evidence": _snapshot(auditor, "compensation_peer_evidence", episode_where, "order by receipt_id"),
    }


def _comparison_map(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {table: compare_snapshots(before[table], after[table]) for table in before}


def _all_unchanged(comparison: Mapping[str, Any]) -> bool:
    return all(bool(row.get("unchanged")) for row in comparison.values())


def _seq_row(state: Mapping[str, Any], seq: int) -> dict[str, Any]:
    for row in state.get("inverse_ledger", {}).get("rows", []):
        if row.get("seq") == str(seq):
            return row
    return {}


def _measure_zero_write_attempt(owner, auditor, fiber: str, episode: str, seq: int, input_hash: str, descriptor_digest: str, target_keys: list[str], *, role: str):
    before = _scoped_state(auditor, fiber, episode, target_keys)
    tx = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)
    result = tx.get("result") or {}
    after = _scoped_state(auditor, fiber, episode, target_keys)
    comparison = _comparison_map(before, after)
    unchanged = _all_unchanged(comparison)
    ledger_row = _seq_row(after, seq)
    zero_retry_measurement = {
        "ledger_unchanged": comparison["inverse_ledger"]["unchanged"],
        "target_unchanged": comparison["effect_target"]["unchanged"],
        "lifecycle_progress_unchanged": comparison["lifecycle_progress"]["unchanged"],
        "receipt_journal_unchanged": comparison["receipt_journal"]["unchanged"],
        "probe_events_unchanged": comparison["inverse_probe_event"]["unchanged"],
        "projection_tables_unchanged": (
            comparison["compensation_local_projection"]["unchanged"]
            and comparison["compensation_peer_evidence"]["unchanged"]
        ),
        "interpreter_invocations_before": _seq_row(before, seq).get("interpreter_invocations"),
        "interpreter_invocations_after": ledger_row.get("interpreter_invocations"),
        "result_interpreter_invocation_delta": result.get("interpreter_invocation_delta"),
    }
    measured_zero_write = unchanged and zero_retry_measurement["interpreter_invocations_before"] == zero_retry_measurement["interpreter_invocations_after"]
    measurement = {
        "measurement_role": role,
        "attempted_seq": seq,
        "caller_commit_ok": tx.get("commit_ok"),
        "transaction_status_after_commit": tx.get("transaction_status_after_commit"),
        "outcome": result.get("outcome"),
        "result": result,
        "receipt_observation": {
            "result_receipt_id": result.get("receipt_id"),
            "result_failure_receipt": result.get("failure_receipt"),
            "result_progress_receipt": result.get("progress_receipt"),
            "independent_receipt_table_unchanged": comparison["receipt_journal"]["unchanged"],
        },
        "zero_retry_measurement": zero_retry_measurement,
        "before_state": before,
        "after_state": after,
        "table_comparison": comparison,
        "measured_zero_write": measured_zero_write,
    }
    return measurement, measured_zero_write


def _row_by_key(snapshot: Mapping[str, Any], key: str) -> dict[str, Any]:
    for row in snapshot.get("rows", []):
        if row.get("target_key") == key:
            return row
    return {}


def _unrelated_preservation(before: Mapping[str, Any], after: Mapping[str, Any], key: str, observed_domain: list[str]) -> dict[str, Any]:
    before_row = _row_by_key(before, key)
    after_row = _row_by_key(after, key)
    return {
        "target_key": key,
        "outside_observed_domain": key not in observed_domain,
        "newer_row_marker": {
            "owner_effect_version": before_row.get("owner_effect_version"),
            "target_version": before_row.get("target_version"),
        },
        "before_row": before_row,
        "after_row": after_row,
        "before_digest": _digest(before_row),
        "after_digest": _digest(after_row),
        "unchanged": bool(before_row) and before_row == after_row,
    }


def _atomic_system_evidence(auditor, fiber: str, episode: str, seq: int, key: str, receipt_id: str | None, tx: Mapping[str, Any]) -> dict[str, Any]:
    episode_where = _where_episode(fiber, episode)
    target = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key), "order by target_key")
    ledger = _snapshot(auditor, "inverse_ledger", episode_where + " and seq=" + sql_literal(seq), "order by seq")
    receipt = _snapshot(auditor, "receipt_journal", "where receipt_id=" + sql_literal(receipt_id), "order by receipt_id") if receipt_id else {"rows": [], "row_count": 0, "digest": _digest([])}
    progress = _snapshot(auditor, "lifecycle_progress", episode_where + " and receipt_id=" + sql_literal(receipt_id), "order by progress_index") if receipt_id else {"rows": [], "row_count": 0, "digest": _digest([])}
    event = _snapshot(
        auditor,
        "inverse_probe_event",
        episode_where + " and inverse_seq=" + sql_literal(seq) + " and event_kind='inverse_consumed'",
        "order by probe_id",
    )
    target_row = target["rows"][0] if target["rows"] else {}
    ledger_row = ledger["rows"][0] if ledger["rows"] else {}
    receipt_row = receipt["rows"][0] if receipt["rows"] else {}
    progress_row = progress["rows"][0] if progress["rows"] else {}
    event_row = event["rows"][0] if event["rows"] else {}
    receipt_txid = receipt_row.get("txid")
    progress_txid = progress_row.get("txid")
    event_txid = event_row.get("txid")
    ledger_xmin = ledger_row.get("xmin")
    target_xmin = target_row.get("xmin")
    receipt_progress_equal = bool(receipt_txid) and receipt_txid == progress_txid
    event_equal = bool(receipt_txid) and receipt_txid == event_txid
    ledger_equal = bool(receipt_txid) and receipt_txid == ledger_xmin
    target_equal = bool(receipt_txid) and receipt_txid == target_xmin
    exact_system_column_equality = bool(receipt_txid) and receipt_progress_equal and event_equal and ledger_equal and target_equal
    all_visible = bool(target_row) and ledger_row.get("status") == "consumed" and bool(receipt_row) and bool(progress_row) and bool(event_row)
    limitation = (
        "Raw xmin equality is not itself proof of top-level transaction equality: compensation target writes execute "
        "inside the PL/pgSQL compensation-boundary subtransaction, so a target xmin can be a child subtransaction id "
        "even when every write commits or aborts with the same outer RetirementTx."
    )
    if not target_equal:
        limitation += " In this measurement target_xmin differs from the receipt/progress top-level txid, so exact four-write system-column equality is explicitly not claimed."
    return {
        "target_row": target_row,
        "inverse_ledger_row": ledger_row,
        "receipt_row": receipt_row,
        "lifecycle_progress_row": progress_row,
        "inverse_consumed_event_row": event_row,
        "system_values": {
            "target_xmin": target_xmin,
            "inverse_ledger_xmin": ledger_xmin,
            "receipt_txid": receipt_txid,
            "progress_txid": progress_txid,
            "inverse_consumed_event_txid": event_txid,
        },
        "same_top_level_transaction_measurement": {
            "caller_commit_ok": tx.get("commit_ok"),
            "transaction_status_after_commit": tx.get("transaction_status_after_commit"),
            "post_commit_visibility_all_four_writes": all_visible,
            "receipt_progress_txid_equal": receipt_progress_equal,
            "inverse_consumed_event_txid_equal": event_equal,
            "inverse_marker_xmin_equal_to_receipt_txid": ledger_equal,
            "target_xmin_equal_to_receipt_txid": target_equal,
            "exact_system_column_equality": exact_system_column_equality,
            "exact_system_column_claim": "observed_exact_values_but_not_sole_basis" if exact_system_column_equality else "not_claimed",
            "claim_limitation": limitation,
        },
    }


def _ownership_audit(auditor, fiber: str, episode: str, seq: int, keys: list[str], result: Mapping[str, Any], before: Mapping[str, Any]):
    after = _scoped_state(auditor, fiber, episode, keys)
    comparison = _comparison_map(before, after)
    probe_rows = after["inverse_probe_event"]["rows"]
    event_names = [row.get("event_kind") for row in probe_rows]
    boundary_events = sum(1 for name in event_names if name == "compensation_boundary_opened")
    target_write_events = sum(1 for name in event_names if name == "compensation_target_write")
    target_unchanged = comparison["effect_target"]["unchanged"]
    ledger_rows = after["inverse_ledger"]["rows"]
    failure_rows = [row for row in ledger_rows if row.get("status") == "inverse_failed" and row.get("seq") == str(seq)]
    combined = json.dumps({"result": result, "ledger": ledger_rows, "probe_events": probe_rows}, sort_keys=True, default=str)
    absent_ok_present = "absent_ok" in combined
    audit = {
        "before_state": before,
        "after_state": after,
        "table_comparison": comparison,
        "target_preservation": {
            "comparison": comparison["effect_target"],
            "rows_unchanged": target_unchanged,
        },
        "boundary_no_compensation": {
            "sql_boundary_opened": result.get("boundary_opened"),
            "boundary_open_event_count": boundary_events,
            "compensation_target_write_event_count": target_write_events,
            "probe_event_names": event_names,
            "no_compensation_boundary_observed": result.get("boundary_opened") is False and boundary_events == 0 and target_write_events == 0 and target_unchanged,
        },
        "failure_row_exactness": {
            "ledger_before_digest": before["inverse_ledger"]["digest"],
            "ledger_after_digest": after["inverse_ledger"]["digest"],
            "ledger_row_count_before": before["inverse_ledger"]["row_count"],
            "ledger_row_count_after": after["inverse_ledger"]["row_count"],
            "failure_rows": failure_rows,
            "exactly_one_failure_row": len(ledger_rows) == 1 and len(failure_rows) == 1,
            "absent_ok_present_in_result_or_auditor_rows": absent_ok_present,
        },
        "outer_failure_commit": {
            "progress_row_count_after": after["lifecycle_progress"]["row_count"],
            "receipt_row_count_after": after["receipt_journal"]["row_count"],
            "progress_digest_after": after["lifecycle_progress"]["digest"],
            "receipt_digest_after": after["receipt_journal"]["digest"],
        },
    }
    return after, audit


def _probe_target_key_order(auditor, fiber: str, episode: str):
    found = rows(
        auditor,
        "select event_kind,payload from w5spike.inverse_probe_event "
        + _where_episode(fiber, episode)
        + " and event_kind='owner_compare_after_lock' order by probe_id",
        "owner compare probe order",
    )
    if not found:
        return None
    payload = json.loads(found[-1]["payload"])
    return payload.get("target_key_order")


def _stale(context, cell: str, version: int):
    def inner(fx, owner, auditor):
        fiber, episode = "F" + cell, "E" + cell
        key_c = "K" + cell + "-C"
        key_suffix = "K" + cell + "-S"
        failing_seq, suffix_seq = 2, 1
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, key_c, "eC", 3, {"generation": "C", "case": cell}, 7)
        write_target(fx, key_suffix, "eSuffix", 1, {"state": "suffix-current"}, 3)

        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, failing_seq, "eOld", version, [key_c])
        write_inverse(fx, fiber, episode, failing_seq, "eOld", version, [key_c], {key_c: restore_piece("eA0", 1, 0, {"generation": "pre-A"})})
        suffix_input, suffix_descriptor, _ = inverse_identity(fiber, episode, suffix_seq, "eSuffix", 1, [key_suffix])
        write_inverse(fx, fiber, episode, suffix_seq, "eSuffix", 1, [key_suffix], {key_suffix: restore_piece("eBefore", 1, 0, {"state": "suffix-before"})})

        c_before = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key_c), "order by target_key")
        failed_tx = consume_inverse_tx(owner, fiber, episode, failing_seq, input_hash, descriptor_digest)
        result = failed_tx.get("result") or {}
        c_after_failure = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key_c), "order by target_key")
        failure_snapshot = _snapshot(auditor, "inverse_ledger", _where_episode(fiber, episode) + " and seq=" + sql_literal(failing_seq), "order by seq")
        suffix_measurement, suffix_zero_write = _measure_zero_write_attempt(
            owner, auditor, fiber, episode, suffix_seq, suffix_input, suffix_descriptor, [key_c, key_suffix], role="seq-DESC positional suffix after stale failure"
        )
        c_after_suffix = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key_c), "order by target_key")
        close = (final_close_tx(owner, fiber, episode).get("result") or {})
        stale_compare = compare_snapshots(c_before, c_after_failure)
        suffix_compare = compare_snapshots(c_after_failure, c_after_suffix)
        c_unchanged = stale_compare["unchanged"] and suffix_compare["unchanged"]
        suffix_blocked = suffix_measurement["outcome"] == "BLOCKED_INVERSE_FAILED" and suffix_zero_write
        close_blocked = close.get("outcome") == "CLOSE_BLOCKED"
        suffix_measurement["positional_role"] = "position 2 in seq-DESC consumption order; lower seq is the suffix of the failed higher-seq inverse"
        evidence = {
            "case_depth": 2 if cell.endswith("two-generation-stale") else 1,
            "lock_order": result.get("lock_order"),
            "owner_compare": result.get("owner_compare"),
            "boundary_opened": result.get("boundary_opened"),
            "failure_row": failure_snapshot["rows"][0] if failure_snapshot["rows"] else {},
            "c_digest": c_after_failure["digest"],
            "c_target_preservation": {
                "pre_attempt": c_before,
                "post_stale_attempt": c_after_failure,
                "post_suffix_attempt": c_after_suffix,
                "pre_to_post_stale_comparison": stale_compare,
                "post_stale_to_post_suffix_comparison": suffix_compare,
                "current_c_row_unchanged": c_unchanged,
            },
            "positional_suffix_construction": {
                "consumption_order": "seq DESC",
                "positions": [
                    {"position": 1, "seq": failing_seq, "role": "failing stale inverse"},
                    {"position": 2, "seq": suffix_seq, "role": "pending suffix inverse actually attempted"},
                ],
            },
            "suffix_blocked": suffix_blocked,
            "suffix_measurement": suffix_measurement,
            "close_blocked": close_blocked,
            "close_measurement": {"outcome": close.get("outcome"), "blocking_reasons": close.get("blocking_reasons")},
        }
        ok = (
            result.get("outcome") == "INVERSE_FAILED_COMMITTED"
            and result.get("boundary_opened") is False
            and c_unchanged
            and suffix_blocked
            and close_blocked
        )
        return _obs(cell, evidence, {"scenario": cell, "receipt": result.get("progress_receipt"), "table": "inverse_ledger"}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _positive(context, cell: str):
    def inner(fx, owner, auditor):
        fiber, episode, key = "F" + cell, "E" + cell, "K" + cell
        unrelated_key = "K-newer-outside-" + cell
        input_hash, descriptor_digest = _base(fx, fiber, episode, key)
        write_target(fx, unrelated_key, "eNewer", 99, {"state": "unrelated-newer"}, 30)
        before_target_table = _snapshot(auditor, "effect_target", "", "order by target_key")
        tx = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest)
        result = tx.get("result") or {}
        after_target_table = _snapshot(auditor, "effect_target", "", "order by target_key")
        diff = target_key_diff(before_target_table, after_target_table)
        allowed = result.get("exact_write_set") or result.get("target_diff_whitelist") or []
        unexpected = [target_key for target_key in diff["write_keys"] if target_key not in set(allowed)]
        unrelated = _unrelated_preservation(before_target_table, after_target_table, unrelated_key, [key])
        atomic = _atomic_system_evidence(auditor, fiber, episode, 1, key, result.get("progress_receipt"), tx)
        progress = rows(auditor, f"select * from w5spike.lifecycle_progress where fiber_id={sql_literal(fiber)} and episode_id={sql_literal(episode)}", "progress")
        full_target_diff = {
            "before_projection": before_target_table,
            "after_projection": after_target_table,
            "before_digest": before_target_table["digest"],
            "after_digest": after_target_table["digest"],
            "diff": diff,
            "sql_declared_write_keys": allowed,
            "unexpected_write_keys_outside_sql_whitelist": unexpected,
            "independent_write_keys_match_sql_whitelist": diff["write_keys"] == sorted(allowed),
        }
        common = {
            "atomic_triple": result.get("atomic_triple") or result.get("write_delta"),
            "atomic_triple_system_columns": atomic,
            "unrelated_preservation": unrelated,
            "full_target_diff": full_target_diff,
        }
        if cell.startswith("W5-01"):
            evidence = {"target_diff_whitelist": result.get("target_diff_whitelist"), "progress_receipt": progress, **common}
        else:
            evidence = {
                "exact_write_set": result.get("exact_write_set"),
                "xid_order": [row.get("txid") for row in progress] or result.get("progress_receipt"),
                **common,
            }
        ok = (
            result.get("outcome") == "INVERSE_CONSUMED"
            and bool(progress)
            and unrelated["unchanged"]
            and unrelated["outside_observed_domain"]
            and not unexpected
            and full_target_diff["independent_write_keys_match_sql_whitelist"]
            and atomic["same_top_level_transaction_measurement"]["post_commit_visibility_all_four_writes"]
        )
        return _obs(cell, evidence, {"scenario": cell, "sql_result": result.get("outcome"), "receipt": result.get("progress_receipt")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _missing_target(context):
    cell = "W5-02a-missing-target"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02a", "E02a", "Kmissing"
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 1, "eMiss", 1, [key])
        write_inverse(fx, fiber, episode, 1, "eMiss", 1, [key], {key: restore_piece("eMiss", 1, 1, {"s": "old"})})
        before = _scoped_state(auditor, fiber, episode, [key])
        tx = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest)
        result = tx.get("result") or {}
        after, audit = _ownership_audit(auditor, fiber, episode, 1, [key], result, before)
        evidence = {
            "missing_target_key": result.get("missing_target_key"),
            "before_after_projection": {
                "before": result.get("target_before"),
                "after": result.get("target_after"),
                "compare": (result.get("owner_compare") or {}).get("per_key_compare"),
                "independent_target_before": before["effect_target"],
                "independent_target_after": after["effect_target"],
                "independent_comparison": audit["table_comparison"]["effect_target"],
            },
            "failure_kind": result.get("failure_kind"),
            "ownership_failure_audit": audit,
        }
        ok = (
            result.get("outcome") == "INVERSE_FAILED_COMMITTED"
            and result.get("failure_kind") == "missing_target"
            and audit["boundary_no_compensation"]["no_compensation_boundary_observed"]
            and audit["failure_row_exactness"]["exactly_one_failure_row"]
            and not audit["failure_row_exactness"]["absent_ok_present_in_result_or_auditor_rows"]
        )
        return _obs(cell, evidence, {"scenario": cell, "sql_result": result.get("outcome"), "receipt": result.get("progress_receipt")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _version_mismatch(context):
    cell = "W5-02b-same-id-different-version"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02b", "E02b", "K02b"
        input_hash, descriptor_digest = _base(fx, fiber, episode, key, "eSame", 1, "eSame", 2)
        before = _scoped_state(auditor, fiber, episode, [key])
        result = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest).get("result") or {}
        after, audit = _ownership_audit(auditor, fiber, episode, 1, [key], result, before)
        compare = ((result.get("owner_compare") or {}).get("per_key_compare") or [{}])[0]
        evidence = {
            "expected_owner": {"effect_id": "eSame", "version": 1},
            "actual_owner": {"effect_id": compare.get("actual_owner_effect_id"), "version": compare.get("actual_owner_effect_version")},
            "version_compare": compare,
            "ownership_failure_audit": audit,
        }
        ok = (
            result.get("outcome") == "INVERSE_FAILED_COMMITTED"
            and compare.get("owner_match") is False
            and audit["boundary_no_compensation"]["no_compensation_boundary_observed"]
            and audit["failure_row_exactness"]["exactly_one_failure_row"]
        )
        return _obs(cell, evidence, {"scenario": cell, "sql_result": result.get("outcome"), "receipt": result.get("progress_receipt")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _partial(context):
    cell = "W5-02c-partial-domain-mismatch"

    def inner(fx, owner, auditor):
        details = []
        oks = []
        for variant, bad_missing in (("missing_key", True), ("mismatched_key", False)):
            fiber, episode = "F02c" + variant, "E02c" + variant
            input_order = ["Z" + variant, "A" + variant]
            keys = sorted(input_order)
            seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
            write_target(fx, keys[0], "eP", 1, {"s": "n"}, 1)
            if not bad_missing:
                write_target(fx, keys[1], "eOther", 1, {"s": "n"}, 1)
            input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 1, "eP", 1, input_order)
            write_inverse(fx, fiber, episode, 1, "eP", 1, input_order, {key: restore_piece("eP", 1, 1, {"s": "old"}) for key in keys})
            before = _scoped_state(auditor, fiber, episode, keys)
            result = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest).get("result") or {}
            after, audit = _ownership_audit(auditor, fiber, episode, 1, keys, result, before)
            sql_order = result.get("target_key_order")
            probe_order = _probe_target_key_order(auditor, fiber, episode)
            order_evidence = {
                "input_order_not_canonical": input_order,
                "canonical_expected_order": keys,
                "sql_output": sql_order,
                "sql_output_present": sql_order is not None,
                "independent_probe_event_output": probe_order,
                "sql_matches_independent_probe": sql_order == probe_order,
                "no_expected_input_fallback_used": True,
            }
            detail = {
                "variant": variant,
                "target_key_order": sql_order,
                "target_key_order_evidence": order_evidence,
                "per_key_compare": result.get("per_key_compare") or (result.get("owner_compare") or {}).get("per_key_compare"),
                "all_or_nothing_digest": after["effect_target"]["digest"],
                "all_or_nothing_independent": audit["target_preservation"],
                "ownership_failure_audit": audit,
                "failure_kind": result.get("failure_kind"),
            }
            details.append(detail)
            oks.append(
                result.get("outcome") == "INVERSE_FAILED_COMMITTED"
                and order_evidence["sql_output_present"]
                and sql_order == keys
                and order_evidence["sql_matches_independent_probe"]
                and audit["boundary_no_compensation"]["no_compensation_boundary_observed"]
                and audit["failure_row_exactness"]["exactly_one_failure_row"]
            )
        evidence = {
            "target_key_order": details,
            "per_key_compare": [row["per_key_compare"] for row in details],
            "all_or_nothing_digest": [row["all_or_nothing_digest"] for row in details],
            "all_or_nothing_independent": [row["all_or_nothing_independent"] for row in details],
        }
        return _obs(cell, evidence, {"scenario": "W5-02c", "variants": details}, ("missing_key", "mismatched_key"), all(oks))

    return lambda ctx: _run(ctx, cell, inner)


def _ordinary_error(context):
    cell = "W5-02e-ordinary-inverse-error"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02e", "E02e", "K02e"
        input_hash, descriptor_digest = _base(fx, fiber, episode, key)
        before_rows = rows(auditor, "select * from w5spike.effect_target where target_key=" + sql_literal(key), "before")
        before_snapshot = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key), "order by target_key")
        result = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest, force_inverse_error=True).get("result") or {}
        after_rows = rows(auditor, "select * from w5spike.effect_target where target_key=" + sql_literal(key), "after")
        after_snapshot = _snapshot(auditor, "effect_target", "where target_key=" + sql_literal(key), "order by target_key")
        evidence = {
            "boundary_opened": result.get("boundary_opened"),
            "boundary_rolled_back": result.get("boundary_rolled_back"),
            "outer_failure_commit": result.get("progress_receipt") or result.get("receipt_id"),
            "target_digest_before_after": [_digest(before_rows), _digest(after_rows)],
            "independent_target_projection_before_after": {
                "before": before_snapshot,
                "after": after_snapshot,
                "comparison": compare_snapshots(before_snapshot, after_snapshot),
            },
        }
        ok = result.get("outcome") == "INVERSE_FAILED_COMMITTED" and result.get("boundary_rolled_back") is True and before_rows == after_rows
        return _obs(cell, evidence, {"scenario": cell, "sql_result": result.get("outcome"), "receipt": result.get("progress_receipt")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


_ABORT_TABLE_ORDER = {
    "episode": "order by fiber_id,episode_id",
    "inverse_ledger": "order by fiber_id,episode_id,seq",
    "effect_target": "order by target_key",
    "lifecycle_progress": "order by fiber_id,episode_id,progress_index",
    "receipt_journal": "order by receipt_id",
    "inverse_probe_event": "order by probe_id",
    "acquire_intent": "order by execution_id,attempt",
    "compensation_intent": "order by execution_id,attempt",
    "compensation_debt": "order by fiber_id,episode_id,inverse_seq,debt_kind",
    "compensation_control_event": "order by control_event_id",
    "compensation_peer_evidence": "order by receipt_id",
    "compensation_local_projection": "order by fiber_id,episode_id,inverse_seq,execution_id,attempt,adopted_original_settlement",
    "compensation_degraded_projection": "order by fiber_id,episode_id,inverse_seq,execution_id,attempt,degraded_kind",
    "w5_fixture_lifecycle_progress": "order by fiber_id,episode_id",
}


def _abort_snapshots(auditor) -> dict[str, dict[str, Any]]:
    return {table: _snapshot(auditor, table, "", order) for table, order in _ABORT_TABLE_ORDER.items()}


def _outer_abort(context):
    cell = "W5-02f-outer-abort-control"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02f", "E02f", "K02f"
        input_hash, descriptor_digest = _base(fx, fiber, episode, key)
        baseline = _abort_snapshots(auditor)
        owner.execute("BEGIN")
        call = "SELECT w5spike.w5ep_consume_inverse(" + ",".join([
            sql_literal(fiber), sql_literal(episode), "1", sql_literal(input_hash), sql_literal(descriptor_digest), "false", "2000"
        ]) + ")"
        owner.send_query(call)
        time.sleep(0.25)
        cancel = owner.cancel()
        query_result = owner.wait_result(time.monotonic() + 5)
        rollback = owner.execute("ROLLBACK")
        post_abort = _abort_snapshots(auditor)
        table_comparison = {table: compare_snapshots(baseline[table], post_abort[table]) for table in baseline}
        zero_new_residue = all(row["unchanged"] for row in table_comparison.values())
        fixture_input_tables = ("episode", "inverse_ledger", "effect_target", "w5_fixture_lifecycle_progress")
        fixture_inputs = {
            table: {
                "row_count": baseline[table]["row_count"],
                "digest": baseline[table]["digest"],
                "rows": baseline[table]["rows"],
                "label": "pre-existing fixture_injected input, not runtime residue",
            }
            for table in fixture_input_tables
        }
        runtime_residue_counts = {
            table: post_abort[table]["row_count"] - baseline[table]["row_count"]
            for table in baseline
            if table not in fixture_input_tables
        }
        zero_residue = {
            "measurement_scope": "pre-scenario fixture baseline compared with post-abort independent w5_auditor projections across retirement and compensation residue tables",
            "pre_scenario_fixture_baseline": baseline,
            "post_abort_independent_auditor": post_abort,
            "table_comparison": table_comparison,
            "fixture_injected_inputs": fixture_inputs,
            "runtime_residue_count_deltas": runtime_residue_counts,
            "zero_new_authoritative_residue": zero_new_residue,
            "residue_interpretation": "seeded episode/inverse/target/fixture-progress rows are pre-existing inputs; only runtime-created residue would be a new or changed authoritative row",
        }
        ledger_row = post_abort["inverse_ledger"]["rows"][0] if post_abort["inverse_ledger"]["rows"] else {}
        evidence = {
            "backend_error_class": query_result.sqlstate,
            "post_abort_projection": post_abort["inverse_ledger"]["rows"],
            "zero_residue": zero_residue,
        }
        ok = (
            query_result.sqlstate == "57014"
            and rollback.ok
            and zero_new_residue
            and ledger_row.get("status") == "pending"
            and ledger_row.get("interpreter_invocations") == "0"
        )
        return _obs(cell, evidence, {"scenario": "W5-02f", "sqlstate": query_result.sqlstate, "cancel": cancel}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _retry_adopt(context):
    cell = "W5-02g-consumed-retry-adopt"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02g", "E02g", "K02g"
        input_hash, descriptor_digest = _base(fx, fiber, episode, key)
        first = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest).get("result") or {}
        before = _scoped_state(auditor, fiber, episode, [key])
        retry = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest).get("result") or {}
        after = _scoped_state(auditor, fiber, episode, [key])
        comparison = _comparison_map(before, after)
        independent_zero_write = {
            "before_state": before,
            "after_state": after,
            "table_comparison": comparison,
            "all_tables_unchanged": _all_unchanged(comparison),
        }
        evidence = {
            "retry_count": retry.get("retry_count"),
            "interpreter_invocation_delta": retry.get("interpreter_invocation_delta"),
            "write_delta": retry.get("write_delta"),
            "independent_zero_write": independent_zero_write,
        }
        ok = first.get("outcome") == "INVERSE_CONSUMED" and retry.get("outcome") == "ADOPT_PRIOR_SETTLEMENT" and retry.get("interpreter_invocation_delta") == 0 and independent_zero_write["all_tables_unchanged"]
        return _obs(cell, evidence, {"scenario": cell, "sql_result": retry.get("outcome"), "receipt": retry.get("receipt_id")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _identity_mismatch(context):
    cell = "W5-02h-identity-mismatch-rejected"

    def inner(fx, owner, auditor):
        fiber, episode, key = "F02h", "E02h", "K02h"
        input_hash, descriptor_digest = _base(fx, fiber, episode, key)
        before = _scoped_state(auditor, fiber, episode, [key])
        result = consume_inverse_tx(owner, fiber, episode, 1, "0" * 64, descriptor_digest).get("result") or {}
        after = _scoped_state(auditor, fiber, episode, [key])
        comparison = _comparison_map(before, after)
        independent_zero_write = {
            "before_state": before,
            "after_state": after,
            "table_comparison": comparison,
            "all_tables_unchanged": _all_unchanged(comparison),
        }
        evidence = {
            "identity_compare": result.get("identity_compare"),
            "rejection": result.get("rejection"),
            "zero_write_delta": result.get("zero_write_delta"),
            "independent_zero_write": independent_zero_write,
        }
        ok = result.get("outcome") == "IDENTITY_MISMATCH_REJECTED" and independent_zero_write["all_tables_unchanged"]
        return _obs(cell, evidence, {"scenario": cell, "sql_result": result.get("outcome")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _failed_resume(context):
    cell = "W5-02i-failed-resume-no-auto-retry"

    def inner(fx, owner, auditor):
        fiber, episode = "F02i", "E02i"
        high_key, low_key = "K02i-high", "K02i-low"
        failing_seq, suffix_seq = 2, 1
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, high_key, "eHigh", 1, {"state": "high-current"}, 5)
        write_target(fx, low_key, "eLow", 1, {"state": "low-current"}, 6)
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, failing_seq, "eHigh", 1, [high_key])
        write_inverse(fx, fiber, episode, failing_seq, "eHigh", 1, [high_key], {high_key: restore_piece("eBeforeHigh", 1, 0, {"state": "high-before"})})
        suffix_input, suffix_descriptor, _ = inverse_identity(fiber, episode, suffix_seq, "eLow", 1, [low_key])
        write_inverse(fx, fiber, episode, suffix_seq, "eLow", 1, [low_key], {low_key: restore_piece("eBeforeLow", 1, 0, {"state": "low-before"})})

        first = consume_inverse_tx(owner, fiber, episode, failing_seq, input_hash, descriptor_digest, force_inverse_error=True).get("result") or {}
        after_failure = _scoped_state(auditor, fiber, episode, [high_key, low_key])
        resume_measurements = []
        for attempt_index in (1, 2):
            measurement, zero_write = _measure_zero_write_attempt(
                owner, auditor, fiber, episode, failing_seq, input_hash, descriptor_digest, [high_key, low_key], role="repeated same-identity resume after inverse_failed"
            )
            measurement["resume_attempt_index"] = attempt_index
            measurement["measured_blocked_without_retry"] = measurement["outcome"] == "BLOCKED_INVERSE_FAILED" and zero_write
            resume_measurements.append(measurement)
        last_resume = resume_measurements[-1]["result"]
        after_retries = _scoped_state(auditor, fiber, episode, [high_key, low_key])
        suffix_measurement, suffix_zero_write = _measure_zero_write_attempt(
            owner, auditor, fiber, episode, suffix_seq, suffix_input, suffix_descriptor, [high_key, low_key], role="seq-DESC positional suffix after inverse_failed"
        )
        suffix_measurement["positional_role"] = "position 2 in seq-DESC consumption order; lower seq is the suffix of the failed higher-seq inverse"
        close = (final_close_tx(owner, fiber, episode).get("result") or {})
        invocation_after_failure = _seq_row(after_failure, failing_seq).get("interpreter_invocations")
        invocation_after_retries = _seq_row(after_retries, failing_seq).get("interpreter_invocations")
        independent_delta = int(invocation_after_retries or 0) - int(invocation_after_failure or 0)
        suffix_blocked = suffix_measurement["outcome"] == "BLOCKED_INVERSE_FAILED" and suffix_zero_write
        close_blocked = close.get("outcome") == "CLOSE_BLOCKED"
        evidence = {
            "retry_attempt_count": last_resume.get("retry_attempt_count"),
            "interpreter_invocation_delta": last_resume.get("interpreter_invocation_delta"),
            "suffix_blocked": suffix_blocked,
            "close_blocked": close_blocked,
            "positional_suffix_construction": {
                "consumption_order": "seq DESC",
                "positions": [
                    {"position": 1, "seq": failing_seq, "role": "inverse_failed higher-seq inverse"},
                    {"position": 2, "seq": suffix_seq, "role": "pending lower-seq suffix actually attempted"},
                ],
            },
            "independent_interpreter_invocations": {
                "after_failure": invocation_after_failure,
                "after_repeated_resume": invocation_after_retries,
                "independent_delta": independent_delta,
            },
            "repeated_resume_evidence": resume_measurements,
            "suffix_measurement": suffix_measurement,
            "close_measurement": {"outcome": close.get("outcome"), "blocking_reasons": close.get("blocking_reasons")},
        }
        ok = (
            first.get("outcome") == "INVERSE_FAILED_COMMITTED"
            and invocation_after_failure == "1"
            and all(row["measured_blocked_without_retry"] for row in resume_measurements)
            and independent_delta == 0
            and suffix_blocked
            and close_blocked
        )
        return _obs(cell, evidence, {"scenario": cell, "sql_result": last_resume.get("outcome"), "receipt": last_resume.get("receipt_id")}, ok=ok)

    return lambda ctx: _run(ctx, cell, inner)


def _corrupt(context):
    cell = "W5-02j-corrupt-stop-regression"

    def inner(fx, owner, auditor):
        variants = []
        oks = []
        for variant in ("positional_gap", "out_of_order", "duplicate_consumption"):
            fiber = "F02j"
            episode = "E" + variant
            key = "K" + variant
            seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
            write_target(fx, key, "eJ", 1, {"s": "n"}, 1)

            def inverse(seq, effect, status=None):
                ih2, dd2, _ = inverse_identity(fiber, episode, seq, effect, 1, [key])
                write_inverse(fx, fiber, episode, seq, effect, 1, [key], {key: restore_piece("eJ", 1, 1, {"s": "old"})})
                if status:
                    update_inverse_status(fx, fiber, episode, seq, status, consumed_receipt_id="fx-" + variant + str(seq))
                return ih2, dd2

            if variant == "positional_gap":
                ih2, dd2 = inverse(2, "eJ2")
                inverse(1, "eJ1", "consumed")
                use = (2, ih2, dd2)
            elif variant == "out_of_order":
                inverse(2, "eJ2")
                ih2, dd2 = inverse(1, "eJ1")
                use = (1, ih2, dd2)
            else:
                ih2, dd2 = inverse(2, "eDup")
                inverse(1, "eDup")
                use = (2, ih2, dd2)
            before_ledger = _snapshot(auditor, "inverse_ledger", _where_episode(fiber, episode), "order by seq desc")
            result = consume_inverse_tx(owner, fiber, episode, use[0], use[1], use[2]).get("result") or {}
            after_ledger = _snapshot(auditor, "inverse_ledger", _where_episode(fiber, episode), "order by seq desc")
            independent = {
                "before": before_ledger,
                "after": after_ledger,
                "comparison": compare_snapshots(before_ledger, after_ledger),
                "no_fill_skip_reorder_observed": before_ledger["logical_rows"] == after_ledger["logical_rows"],
                "system_column_note": "logical row content is the no-fill/skip/reorder basis; FOR UPDATE row locks may alter xmax without ledger writes",
            }
            variants.append({
                "variant": variant,
                "construct_id": result.get("construct_id"),
                "selector_output": result.get("outcome"),
                "ledger_snapshot": result.get("ledger_snapshot"),
                "independent_ledger_before_after": independent,
            })
            oks.append(result.get("outcome") == "CORRUPT_STOP" and independent["no_fill_skip_reorder_observed"])
        evidence = {
            "construct_id": variants,
            "provenance": "fixture_injected",
            "selector_output": [row["selector_output"] for row in variants],
            "ledger_snapshot": [row["ledger_snapshot"] for row in variants],
            "independent_ledger_before_after": [row["independent_ledger_before_after"] for row in variants],
        }
        return _obs(cell, evidence, {"scenario": "W5-02j", "variants": variants}, tuple(row["variant"] for row in variants), all(oks))

    return lambda ctx: _run(ctx, cell, inner)


def _seal(context):
    cell = "W5-02k-first-seal-scan-defer-and-seal"

    def inner(fx, owner, auditor):
        variants = []
        oks = []
        for variant in ("active_intent", "clean"):
            fiber = "F02k"
            episode = "E" + variant
            key = "K" + variant
            input_hash, descriptor_digest = _base(fx, fiber, episode, key, sealed=False)
            if variant == "active_intent":
                write_acquire_intent(fx, fiber, episode, execution_id="active-seal", status="dispatched")
            result = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest).get("result") or {}
            variants.append({
                "variant": variant,
                "episode_state_guard": result.get("episode_state_guard"),
                "scan_rows": result.get("scan_rows"),
                "defer_receipt": result.get("defer_receipt"),
                "seal_write": result.get("seal_write"),
                "outcome": result.get("outcome"),
            })
            oks.append((result.get("outcome") == "DEFER_UNTIL_SEALED") if variant == "active_intent" else (result.get("outcome") == "INVERSE_CONSUMED" and result.get("seal_write") is True))
        evidence = {
            "episode_state_guard": variants,
            "scan_rows": [row["scan_rows"] for row in variants],
            "defer_receipt": [row.get("defer_receipt") for row in variants],
            "seal_write": [row["seal_write"] for row in variants],
        }
        return _obs(cell, evidence, {"scenario": "W5-02k", "variants": variants}, ("active_intent", "clean"), all(oks))

    return lambda ctx: _run(ctx, cell, inner)


def register_w5_runners(registry, context):
    """Register exactly the fourteen Lane A authoritative cell runners."""
    runners = {
        "W5-01a-two-generation-stale": _stale(context, "W5-01a-two-generation-stale", 1),
        "W5-01b-one-generation-stale": _stale(context, "W5-01b-one-generation-stale", 2),
        "W5-01c-positive-current-owner": _positive(context, "W5-01c-positive-current-owner"),
        "W5-02a-missing-target": _missing_target(context),
        "W5-02b-same-id-different-version": _version_mismatch(context),
        "W5-02c-partial-domain-mismatch": _partial(context),
        "W5-02d-positive-exact-reclaim": _positive(context, "W5-02d-positive-exact-reclaim"),
        "W5-02e-ordinary-inverse-error": _ordinary_error(context),
        "W5-02f-outer-abort-control": _outer_abort(context),
        "W5-02g-consumed-retry-adopt": _retry_adopt(context),
        "W5-02h-identity-mismatch-rejected": _identity_mismatch(context),
        "W5-02i-failed-resume-no-auto-retry": _failed_resume(context),
        "W5-02j-corrupt-stop-regression": _corrupt(context),
        "W5-02k-first-seal-scan-defer-and-seal": _seal(context),
    }
    for cell, runner in runners.items():
        registry.register(cell, runner, origin="v26.w5.lane_a.gate_runners")
    return runners
