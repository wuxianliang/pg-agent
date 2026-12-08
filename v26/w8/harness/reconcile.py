"""Authority-first reconciliation primitives for the W8 crash-matrix spike.

Reconciliation is a single explicit top-level transaction.  It always locks
``w8_authority`` first and ``w8_episode`` second, then effect/receipt/inverse /
debt target rows in canonical key order, performs post-lock rereads, writes one
typed reconcile journal row, and commits.  It never starts a retry attempt,
never redispatches compensation, and never mutates retirement state.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Mapping, Sequence

from v26.w8.harness.executor import DriverStatementError, NonblockingStatementRunner, insert_statement, result_facts
from v26.w8.harness.observe import RETENTION_COMPLETE, RETENTION_INCOMPLETE, negative_inference_permitted, recompute_desc_prefix, sha256_json
from v26.w8.harness.pq import LibpqConnection, LibpqError, QueryResult, sql_literal

RECONCILE_API_VERSION = "w8-authority-first-reconcile-v1"
RETRIEVAL_API_VERSION = "w8-retirement-adopt-retrieval-v1"

DECISION_ADOPT_COMMITTED = "adopt_committed"
DECISION_NOT_COMMITTED_CLEAN_RETRY = "not_committed_clean_retry"
DECISION_UNKNOWN_BLOCKED = "unknown_blocked"
DECISION_IDEMPOTENCY_CONFLICT = "idempotency_conflict"
DECISIONS = {
    DECISION_ADOPT_COMMITTED,
    DECISION_NOT_COMMITTED_CLEAN_RETRY,
    DECISION_UNKNOWN_BLOCKED,
    DECISION_IDEMPOTENCY_CONFLICT,
}

OUTCOME_CONNECTION_LOST = "connection_lost"
OUTCOME_STATEMENT_FAILED_ROLLED_BACK = "statement_failed_rolled_back"
OUTCOME_RECONCILED = "reconciled"
OUTCOME_RETRIEVED = "retrieved"

_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")


class W8ReconcileError(RuntimeError):
    """Caller-contract or reconciliation harness-use violation."""


def _one_row(result: QueryResult, label: str) -> dict[str, str | None]:
    rows = result.row_dicts()
    if len(rows) != 1:
        raise W8ReconcileError(f"{label} expected exactly one row, got {len(rows)}")
    return rows[0]


def _tracked(runner: NonblockingStatementRunner, label: str, sql: str, *, timeout_s: float = 10.0) -> tuple[QueryResult, dict[str, Any]]:
    record = runner.dispatch(label, sql)
    result = runner.complete(record, timeout_s=timeout_s)
    if not result.ok:
        raise DriverStatementError(label, result)
    return result, record


def _lock_entry(sequence: int, table: str, key: Mapping[str, Any], statement_sha256: str, row_count: int) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "table": table,
        "lock": "FOR UPDATE",
        "key": dict(key),
        "row_count": int(row_count),
        "statement_sha256": statement_sha256,
    }


def _append_lock(ctx: dict[str, Any], table: str, key: Mapping[str, Any], record: Mapping[str, Any], row_count: int) -> None:
    ctx["lock_order"].append(_lock_entry(len(ctx["lock_order"]) + 1, table, key, str(record["statement_sha256"]), row_count))


def _rollback(runner: NonblockingStatementRunner) -> dict[str, Any]:
    if runner.conn.closed or runner.conn.pending:
        return {"attempted": False, "reason": "connection closed or statement pending"}
    if runner.conn.transaction_status_name() not in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
        return {"attempted": False, "reason": runner.conn.transaction_status_name()}
    try:
        result = runner.run("rollback", "ROLLBACK", require_ok=False)
        return {"attempted": True, "result": result_facts(result)}
    except Exception as error:
        return {"attempted": True, "error": str(error)[:300]}


def _require_fresh_idle_connection(conn: LibpqConnection, *, api: str) -> None:
    if conn.closed or conn.pending or conn.broken or conn.transaction_status_name() != "PQTRANS_IDLE" or len(conn.statement_surface()) != 0:
        raise W8ReconcileError(
            f"{api} requires a fresh idle connection with an empty statement surface: "
            f"closed={conn.closed} pending={conn.pending} broken={conn.broken} "
            f"tx={conn.transaction_status_name()} statements={len(conn.statement_surface())}"
        )


def _require_text(name: str, value: object) -> str:
    text = str(value or "")
    if not text:
        raise W8ReconcileError(f"{name} must be nonempty")
    return text


def _validate_hash(name: str, value: object, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise W8ReconcileError(f"{name} is required")
        return None
    text = str(value)
    if not _SHA256.fullmatch(text):
        raise W8ReconcileError(f"{name} must be lowercase sha256 hex")
    return text


def _rows_digest(rows: Sequence[Mapping[str, Any]]) -> str:
    return sha256_json([dict(row) for row in rows])


def _txid(runner: NonblockingStatementRunner) -> str:
    result, _record = _tracked(runner, "read:txid", "SELECT txid_current()::text")
    return str(result.scalar_value() or "")


def _select_effect_rows_sql(step_key: str, execution_id: str, attempt: int, *, for_update: bool) -> str:
    sql = (
        "SELECT effect_id,execution_id,attempt,step_key,fiber_id,episode_id,input_hash,state,payload_json::text "
        "FROM w8spike.w8_effect WHERE step_key=" + sql_literal(step_key) +
        " OR (execution_id=" + sql_literal(execution_id) + " AND attempt=" + sql_literal(int(attempt)) + ") "
        "ORDER BY step_key,execution_id,attempt,effect_id"
    )
    if for_update:
        sql += " FOR UPDATE"
    return sql


def _select_receipts_sql(effect_ids: Sequence[str], *, for_update: bool) -> str:
    if effect_ids:
        predicate = "effect_id IN (" + ",".join(sql_literal(value) for value in sorted(effect_ids)) + ")"
    else:
        predicate = "1=0"
    sql = (
        "SELECT receipt_id,effect_id,execution_id,attempt,envelope_sha256,envelope::text,status "
        "FROM w8spike.w8_receipt WHERE " + predicate + " ORDER BY effect_id,receipt_id"
    )
    if for_update:
        sql += " FOR UPDATE"
    return sql


def _select_inverses_sql(effect_ids: Sequence[str], *, for_update: bool) -> str:
    if effect_ids:
        predicate = "effect_id IN (" + ",".join(sql_literal(value) for value in sorted(effect_ids)) + ")"
    else:
        predicate = "1=0"
    sql = (
        "SELECT fiber_id,episode_id,seq,inverse_id,execution_id,attempt,effect_id,spec_digest,spec_json::text,status,"
        "settlement_json::text,consumed_in_tx FROM w8spike.w8_inverse WHERE " + predicate +
        " ORDER BY fiber_id,episode_id,seq,inverse_id"
    )
    if for_update:
        sql += " FOR UPDATE"
    return sql


def _select_debt_sql(fiber_id: str, episode_id: str, *, for_update: bool) -> str:
    sql = (
        "SELECT debt_id,fiber_id,episode_id,seq,debt_kind,status,detail_json::text "
        "FROM w8spike.w8_compensation_debt WHERE fiber_id=" + sql_literal(fiber_id) +
        " AND episode_id=" + sql_literal(episode_id) + " ORDER BY debt_id"
    )
    if for_update:
        sql += " FOR UPDATE"
    return sql


def _parse_int(row: Mapping[str, str | None], key: str) -> int:
    return int(row.get(key) or 0)


def _snapshot_has_matching_effect(snapshot: Mapping[str, Any] | None, *, step_key: str, execution_id: str, attempt: int) -> bool:
    if not isinstance(snapshot, Mapping):
        return False
    rows = list((((snapshot.get("tables") or {}).get("w8_effect")) or {}).get("rows") or [])
    for row in rows:
        if row.get("step_key") == step_key or (row.get("execution_id") == execution_id and int(row.get("attempt") or 0) == int(attempt)):
            return True
    return False


def _validate_debt_rows(rows: Sequence[Mapping[str, Any]], *, fiber_id: str, episode_id: str) -> list[dict[str, Any]]:
    required = {"debt_id", "fiber_id", "episode_id", "seq", "debt_kind", "status", "detail_json"}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, row in enumerate(rows):
        item = dict(row)
        missing = sorted(required - set(item))
        if missing:
            raise W8ReconcileError(f"unknown_debt_rows[{index}] missing required keys: {missing}")
        if item["fiber_id"] != fiber_id or item["episode_id"] != episode_id:
            raise W8ReconcileError("unknown debt row fiber/episode identity does not match reconcile identity")
        if int(item["seq"]) <= 0:
            raise W8ReconcileError("unknown debt row seq must be positive")
        if item["debt_kind"] not in {"unknown", "failed"} or item["status"] not in {"unresolved", "resolved"}:
            raise W8ReconcileError("unknown debt row kind/status is outside the w8spike vocabulary")
        debt_id = str(item["debt_id"])
        if not debt_id or debt_id in seen:
            raise W8ReconcileError("unknown debt row ids must be nonempty and distinct")
        seen.add(debt_id)
        out.append(item)
    # Strict JSON-check before entering the transaction.
    json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return out


def reconcile_execution(
    conn: LibpqConnection,
    *,
    fiber_id: str,
    episode_id: str,
    execution_id: str,
    attempt: int,
    step_key: str,
    input_hash: str,
    observer_snapshot: Mapping[str, Any] | None = None,
    incoming_envelope_sha256: str | None = None,
    reconcile_id: str | None = None,
    negative_reason: str = "no_committed_effect_rows",
    unknown_reason: str = "retention_completeness_incomplete_or_unproven",
    basis_extra: Mapping[str, Any] | None = None,
    unknown_debt_rows: Sequence[Mapping[str, Any]] = (),
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Reconcile one execution identity without any automatic retry.

    ``observer_snapshot`` must be a complete Lane-D observer export for a
    negative ``not_committed`` inference.  If it is absent, incomplete, or
    contradicted by the locked rows, the absent-row branch is
    ``unknown_blocked``.  ``unknown_debt_rows`` is inserted exactly and only on
    that branch; callers pass zero rows where debt is prohibited and the frozen
    one-row identity for W8W-09a/b.
    """
    fiber_id = _require_text("fiber_id", fiber_id)
    episode_id = _require_text("episode_id", episode_id)
    execution_id = _require_text("execution_id", execution_id)
    step_key = _require_text("step_key", step_key)
    input_hash = str(_validate_hash("input_hash", input_hash))
    incoming_envelope_sha256 = _validate_hash("incoming_envelope_sha256", incoming_envelope_sha256, required=False)
    if int(attempt) <= 0:
        raise W8ReconcileError("attempt must be positive")
    attempt = int(attempt)
    negative_reason = _require_text("negative_reason", negative_reason)
    unknown_reason = _require_text("unknown_reason", unknown_reason)
    debt_rows = _validate_debt_rows(unknown_debt_rows, fiber_id=fiber_id, episode_id=episode_id)
    _require_fresh_idle_connection(conn, api="reconcile_execution")

    if reconcile_id is None:
        reconcile_id = "rec-" + sha256_json({"execution_id": execution_id, "attempt": attempt, "step_key": step_key, "input_hash": input_hash})[:24]
    reconcile_id = _require_text("reconcile_id", reconcile_id)

    runner = NonblockingStatementRunner(conn, transaction_name=f"reconcile:{execution_id}:{attempt}")
    ctx: dict[str, Any] = {"lock_order": [], "reread": {}}
    commit: dict[str, Any] = {"independently_dispatched": False}
    rollback: dict[str, Any] = {"attempted": False}
    tx_disposition = "not_completed"
    terminal_error: dict[str, Any] | None = None
    body_out: dict[str, Any] | None = None

    def lock_authority() -> dict[str, str | None]:
        sql = (
            "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text "
            "FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id) + " FOR UPDATE"
        )
        result, record = _tracked(runner, "lock:authority", sql, timeout_s=statement_timeout_s)
        rows = result.row_dicts()
        _append_lock(ctx, "w8_authority", {"fiber_id": fiber_id}, record, len(rows))
        return _one_row(result, "authority lock")

    def lock_episode() -> dict[str, str | None]:
        sql = (
            "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,retire_requested,close_receipt_id "
            "FROM w8spike.w8_episode WHERE fiber_id=" + sql_literal(fiber_id) +
            " AND episode_id=" + sql_literal(episode_id) + " FOR UPDATE"
        )
        result, record = _tracked(runner, "lock:episode", sql, timeout_s=statement_timeout_s)
        rows = result.row_dicts()
        _append_lock(ctx, "w8_episode", {"fiber_id": fiber_id, "episode_id": episode_id}, record, len(rows))
        return _one_row(result, "episode lock")

    def body() -> dict[str, Any]:
        authority = lock_authority()
        episode = lock_episode()

        effect_result, effect_record = _tracked(
            runner,
            "lock:effect_rows",
            _select_effect_rows_sql(step_key, execution_id, attempt, for_update=True),
            timeout_s=statement_timeout_s,
        )
        effect_rows = effect_result.row_dicts()
        _append_lock(
            ctx,
            "w8_effect",
            {"step_key": step_key, "execution_id": execution_id, "attempt": attempt},
            effect_record,
            len(effect_rows),
        )
        effect_ids = sorted(str(row.get("effect_id")) for row in effect_rows if row.get("effect_id"))

        receipt_result, receipt_record = _tracked(
            runner,
            "lock:receipt_rows",
            _select_receipts_sql(effect_ids, for_update=True),
            timeout_s=statement_timeout_s,
        )
        receipt_rows = receipt_result.row_dicts()
        _append_lock(ctx, "w8_receipt", {"effect_ids": effect_ids}, receipt_record, len(receipt_rows))

        inverse_result, inverse_record = _tracked(
            runner,
            "lock:inverse_rows",
            _select_inverses_sql(effect_ids, for_update=True),
            timeout_s=statement_timeout_s,
        )
        inverse_rows = inverse_result.row_dicts()
        _append_lock(ctx, "w8_inverse", {"effect_ids": effect_ids}, inverse_record, len(inverse_rows))

        debt_result, debt_record = _tracked(
            runner,
            "lock:existing_debt_rows",
            _select_debt_sql(fiber_id, episode_id, for_update=True),
            timeout_s=statement_timeout_s,
        )
        existing_debt_rows = debt_result.row_dicts()
        _append_lock(ctx, "w8_compensation_debt", {"fiber_id": fiber_id, "episode_id": episode_id}, debt_record, len(existing_debt_rows))

        # Explicit post-lock rereads.  Because the transaction already holds
        # the row locks, these reads must be byte-identical to the locked row
        # snapshots; any divergence is evidence of a harness/implementation bug.
        reread_auth, _ = _tracked(
            runner,
            "reread:authority",
            "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id),
            timeout_s=statement_timeout_s,
        )
        reread_episode, _ = _tracked(
            runner,
            "reread:episode",
            "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,retire_requested,close_receipt_id "
            "FROM w8spike.w8_episode WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id),
            timeout_s=statement_timeout_s,
        )
        reread_effects, _ = _tracked(runner, "reread:effect_rows", _select_effect_rows_sql(step_key, execution_id, attempt, for_update=False), timeout_s=statement_timeout_s)
        reread_receipts, _ = _tracked(runner, "reread:receipt_rows", _select_receipts_sql(effect_ids, for_update=False), timeout_s=statement_timeout_s)
        reread_inverses, _ = _tracked(runner, "reread:inverse_rows", _select_inverses_sql(effect_ids, for_update=False), timeout_s=statement_timeout_s)
        reread_debt, _ = _tracked(runner, "reread:debt_rows", _select_debt_sql(fiber_id, episode_id, for_update=False), timeout_s=statement_timeout_s)
        reread = {
            "authority": {
                "locked_sha256": _rows_digest([authority]),
                "post_lock_reread_sha256": _rows_digest(reread_auth.row_dicts()),
                "observed_authority_digest": authority.get("authority_digest"),
                "observed_fencing_token": int(authority.get("current_fencing_token") or 0),
            },
            "episode": {
                "locked_sha256": _rows_digest([episode]),
                "post_lock_reread_sha256": _rows_digest(reread_episode.row_dicts()),
                "observed": dict(episode),
            },
            "effect_rows": {"locked_sha256": _rows_digest(effect_rows), "post_lock_reread_sha256": _rows_digest(reread_effects.row_dicts()), "row_count": len(effect_rows)},
            "receipt_rows": {"locked_sha256": _rows_digest(receipt_rows), "post_lock_reread_sha256": _rows_digest(reread_receipts.row_dicts()), "row_count": len(receipt_rows)},
            "inverse_rows": {"locked_sha256": _rows_digest(inverse_rows), "post_lock_reread_sha256": _rows_digest(reread_inverses.row_dicts()), "row_count": len(inverse_rows)},
            "debt_rows": {"locked_sha256": _rows_digest(existing_debt_rows), "post_lock_reread_sha256": _rows_digest(reread_debt.row_dicts()), "row_count": len(existing_debt_rows)},
        }
        reread["match"] = all(
            section["locked_sha256"] == section["post_lock_reread_sha256"]
            for section in (reread["authority"], reread["episode"], reread["effect_rows"], reread["receipt_rows"], reread["inverse_rows"], reread["debt_rows"])
        )
        ctx["reread"] = reread

        retention_complete = negative_inference_permitted(observer_snapshot)
        retention_status = RETENTION_COMPLETE if retention_complete else RETENTION_INCOMPLETE
        observer_match = _snapshot_has_matching_effect(observer_snapshot, step_key=step_key, execution_id=execution_id, attempt=attempt)
        basis: dict[str, Any] = {
            "execution_id": execution_id,
            "attempt": attempt,
            "step_key": step_key,
            "incoming_input_hash": input_hash,
        }

        decision: str
        decision_reason: str
        matched_effect = effect_rows[0] if len(effect_rows) == 1 else None
        supplied_incomplete_observer = observer_snapshot is not None and not retention_complete
        if supplied_incomplete_observer:
            # W8W-09a/b frozen contract: once the caller supplies an observer
            # snapshot whose retention/completeness proof is incomplete, the
            # outcome remains unknown even if fixture baseline rows are visible
            # under the reconcile locks.  The positive rows are still locked,
            # reread, and evidenced above; they must not be adopted or treated
            # as a conflict when the caller is reconciling the frozen unknown
            # retention vector.  Debt cardinality/identity remain exactly the
            # caller-supplied rows validated before the transaction.
            decision = DECISION_UNKNOWN_BLOCKED
            decision_reason = unknown_reason
            basis["positive_rows_present_under_lock"] = len(effect_rows)
            basis["incomplete_observer_snapshot_dominates_positive_rows"] = True
        elif len(effect_rows) > 1:
            decision = DECISION_UNKNOWN_BLOCKED
            decision_reason = "ambiguous_committed_identity_multiple_effect_rows"
        elif matched_effect is not None:
            committed_hash = str(matched_effect.get("input_hash") or "")
            receipt_for_effect = next((row for row in receipt_rows if row.get("effect_id") == matched_effect.get("effect_id")), None)
            committed_envelope_hash = receipt_for_effect.get("envelope_sha256") if receipt_for_effect else None
            basis.update(
                {
                    "committed_effect_id": matched_effect.get("effect_id"),
                    "committed_execution_id": matched_effect.get("execution_id"),
                    "committed_attempt": _parse_int(matched_effect, "attempt"),
                    "committed_step_key": matched_effect.get("step_key"),
                    "committed_input_hash": committed_hash,
                    "committed_envelope_sha256": committed_envelope_hash,
                    "committed_effect_row_sha256": sha256_json(dict(matched_effect)),
                }
            )
            if matched_effect.get("step_key") != step_key:
                decision = DECISION_UNKNOWN_BLOCKED
                decision_reason = "execution_attempt_matches_but_step_key_differs"
            elif committed_hash != input_hash:
                decision = DECISION_IDEMPOTENCY_CONFLICT
                decision_reason = "same_step_key_different_input_hash"
                basis["conflict"] = {"committed_input_hash": committed_hash, "incoming_input_hash": input_hash}
            elif incoming_envelope_sha256 is not None and committed_envelope_hash is not None and committed_envelope_hash != incoming_envelope_sha256:
                decision = DECISION_IDEMPOTENCY_CONFLICT
                decision_reason = "same_step_key_input_hash_but_envelope_hash_differs"
                basis["conflict"] = {
                    "committed_input_hash": committed_hash,
                    "incoming_input_hash": input_hash,
                    "committed_envelope_sha256": committed_envelope_hash,
                    "incoming_envelope_sha256": incoming_envelope_sha256,
                }
            else:
                decision = DECISION_ADOPT_COMMITTED
                decision_reason = "same_step_key_same_input_hash_committed"
        else:
            if retention_complete and not observer_match:
                decision = DECISION_NOT_COMMITTED_CLEAN_RETRY
                decision_reason = negative_reason
            else:
                decision = DECISION_UNKNOWN_BLOCKED
                if retention_complete and observer_match:
                    decision_reason = "observer_snapshot_contradicts_locked_rows"
                else:
                    decision_reason = unknown_reason

        basis["reason"] = decision_reason
        if decision == DECISION_NOT_COMMITTED_CLEAN_RETRY:
            basis["retention_completeness"] = RETENTION_COMPLETE
            basis["negative_inference"] = {
                "permitted": True,
                "rule": "scratch_no_gc_all_11_tables_exported_observer_queries_succeeded_no_matching_committed_row",
                "observer_label": (observer_snapshot or {}).get("label"),
                "observer_sha256_input_used": observer_snapshot is not None,
            }
        elif decision == DECISION_UNKNOWN_BLOCKED:
            basis["retention_completeness"] = retention_status
            basis["negative_inference"] = {
                "permitted": False,
                "rule": "any_export_connection_or_retention_completeness_problem_is_unknown_never_not_committed",
                "observer_label": (observer_snapshot or {}).get("label") if isinstance(observer_snapshot, Mapping) else None,
                "observer_status": (observer_snapshot or {}).get("status") if isinstance(observer_snapshot, Mapping) else None,
            }
        if basis_extra:
            basis.update(dict(basis_extra))

        txid = _txid(runner)
        journal_row = {
            "reconcile_id": reconcile_id,
            "execution_id": execution_id,
            "attempt": attempt,
            "decision": decision,
            "basis_json": basis,
            "lock_order_json": ctx["lock_order"],
            "decided_in_tx": txid,
        }
        insert_journal = runner.run("insert:reconcile_journal", insert_statement("w8spike.w8_reconcile_journal", journal_row), timeout_s=statement_timeout_s)
        if insert_journal.command_tuples != "1":
            raise W8ReconcileError(f"reconcile journal insert affected {insert_journal.command_tuples!r} rows")

        inserted_debt_rows: list[dict[str, Any]] = []
        if decision == DECISION_UNKNOWN_BLOCKED:
            for index, debt in enumerate(debt_rows):
                insert_debt = runner.run(f"insert:unknown_debt_{index + 1}", insert_statement("w8spike.w8_compensation_debt", debt), timeout_s=statement_timeout_s)
                if insert_debt.command_tuples != "1":
                    raise W8ReconcileError(f"unknown debt insert affected {insert_debt.command_tuples!r} rows")
                inserted_debt_rows.append(dict(debt))

        return {
            "outcome": OUTCOME_RECONCILED,
            "decision": decision,
            "decision_reason": decision_reason,
            "reconcile_id": reconcile_id,
            "journal_row": journal_row,
            "basis_json": basis,
            "debt_rows_inserted": inserted_debt_rows,
            "debt_cardinality": len(inserted_debt_rows),
            "caller_specified_unknown_debt_cardinality": len(debt_rows),
            "zero_authoritative_delta": True,
            "authoritative_tables_mutated": [],
            "audit_tables_mutated": ["w8_reconcile_journal"] + (["w8_compensation_debt"] if inserted_debt_rows else []),
            "auto_retry_count": 0,
            "attempt_started_by_reconcile": False,
            "explicit_retry_required_for_not_committed": decision == DECISION_NOT_COMMITTED_CLEAN_RETRY,
            "redispatch_performed": False,
            "retirement_state_mutated": False,
        }

    try:
        runner.run("begin", "BEGIN", timeout_s=statement_timeout_s)
        body_out = body()
        commit_record = runner.dispatch("commit", "COMMIT")
        commit.update(
            {
                "independently_dispatched": True,
                "simple_protocol_message": True,
                "dispatch_monotonic_ns": commit_record["dispatch_monotonic_ns"],
                "statement_sha256": commit_record["statement_sha256"],
            }
        )
        commit_result = runner.complete(commit_record, timeout_s=statement_timeout_s)
        if not commit_result.ok:
            raise DriverStatementError("commit", commit_result)
        commit["result"] = result_facts(commit_result)
        tx_disposition = "committed"
    except DriverStatementError as error:
        rollback = _rollback(runner)
        tx_disposition = "rolled_back_after_statement_error"
        terminal_error = {"stage": error.label, **result_facts(error.result)}
        body_out = {"outcome": OUTCOME_STATEMENT_FAILED_ROLLED_BACK, "decision": None, "auto_retry_count": 0}
    except LibpqError as error:
        tx_disposition = "connection_lost"
        terminal_error = {"exception_type": type(error).__name__, "message": str(error)[:500]}
        body_out = {"outcome": OUTCOME_CONNECTION_LOST, "decision": None, "auto_retry_count": 0}
    except Exception:
        _rollback(runner)
        raise

    facts = dict(body_out or {"outcome": "not_completed", "decision": None})
    facts.update(
        {
            "schema_version": "w8-reconcile-result-v1",
            "api_version": RECONCILE_API_VERSION,
            "fact_class": "runtime_produced",
            "fiber_id": fiber_id,
            "episode_id": episode_id,
            "execution_id": execution_id,
            "attempt": attempt,
            "step_key": step_key,
            "tx_disposition": tx_disposition,
            "lock_order_json": ctx.get("lock_order") or [],
            "post_lock_reread_evidence": ctx.get("reread") or {},
            "commit": commit,
            "rollback": rollback,
            "terminal_error": terminal_error,
            "statements": runner.statements,
            "statement_count": len(runner.statements),
            "multi_statement_simple_query_used": False,
        }
    )
    json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return facts


def retrieve_retirement_adopt_evidence(
    conn: LibpqConnection,
    *,
    fiber_id: str,
    episode_id: str,
    seq: int | None = None,
    inverse_id: str | None = None,
) -> dict[str, Any]:
    """Read-only retrieval for W8W-08 settle-response-loss adoption evidence.

    This helper only reads a consistent PostgreSQL snapshot.  It performs no
    locks for mutation, no retirement mutation, no dispatch, and no redispatch;
    Lane E can use it to prove the original settlement identity before writing
    its own reconcile evidence.
    """
    fiber_id = _require_text("fiber_id", fiber_id)
    episode_id = _require_text("episode_id", episode_id)
    if seq is None and inverse_id is None:
        raise W8ReconcileError("seq or inverse_id is required for retirement retrieval")
    if seq is not None and int(seq) <= 0:
        raise W8ReconcileError("seq must be positive")
    _require_fresh_idle_connection(conn, api="retrieve_retirement_adopt_evidence")

    started_ns = time.monotonic_ns()
    errors: list[dict[str, str]] = []
    rows: dict[str, list[dict[str, str | None]]] = {}

    def query(label: str, sql: str) -> list[dict[str, str | None]]:
        result = conn.execute(sql)
        if not result.ok:
            raise W8ReconcileError(
                f"retirement retrieval {label} failed: status={result.status_name} sqlstate={result.sqlstate!r} "
                f"error={' '.join(result.error_message.split())[:400]!r}"
            )
        return result.row_dicts()

    try:
        begin = conn.execute("BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if not begin.ok:
            raise W8ReconcileError("retirement retrieval BEGIN failed")
        predicate = ""
        if seq is not None:
            predicate += " AND seq=" + sql_literal(int(seq))
        if inverse_id is not None:
            predicate += " AND inverse_id=" + sql_literal(str(inverse_id))
        rows["authority"] = query(
            "authority",
            "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id),
        )
        rows["episode"] = query(
            "episode",
            "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,retire_requested,close_receipt_id "
            "FROM w8spike.w8_episode WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id),
        )
        rows["inverse"] = query(
            "inverse",
            "SELECT fiber_id,episode_id,seq,inverse_id,execution_id,attempt,effect_id,spec_digest,spec_json::text,status,settlement_json::text,consumed_in_tx "
            "FROM w8spike.w8_inverse WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + predicate + " ORDER BY seq DESC",
        )
        inverse_ids = sorted(str(row["inverse_id"]) for row in rows["inverse"] if row.get("inverse_id"))
        intent_predicate = "1=0" if not inverse_ids else "inverse_id IN (" + ",".join(sql_literal(value) for value in inverse_ids) + ")"
        rows["intents"] = query(
            "intents",
            "SELECT intent_id,fiber_id,episode_id,seq,inverse_id,execution_id,attempt,status,outbound_digest,spec_digest,spec_json::text "
            "FROM w8spike.w8_compensation_intent WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) +
            " AND " + intent_predicate + " ORDER BY intent_id",
        )
        seqs = sorted(int(row["seq"] or 0) for row in rows["inverse"] if row.get("seq"))
        retire_predicate = "1=0" if not seqs else "seq IN (" + ",".join(str(seq_value) for seq_value in seqs) + ")"
        rows["retire_journal"] = query(
            "retire_journal",
            "SELECT retire_tx_id,fiber_id,episode_id,seq,outcome,pg_xid,lock_order_json::text,detail_json::text "
            "FROM w8spike.w8_retire_journal WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) +
            " AND " + retire_predicate + " ORDER BY retire_tx_id",
        )
        rows["all_inverse"] = query(
            "all_inverse",
            "SELECT fiber_id,episode_id,seq,inverse_id,execution_id,attempt,effect_id,spec_digest,spec_json::text,status,settlement_json::text,consumed_in_tx "
            "FROM w8spike.w8_inverse WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + " ORDER BY seq DESC",
        )
        commit = conn.execute("COMMIT")
        if not commit.ok:
            raise W8ReconcileError("retirement retrieval COMMIT failed")
    except Exception as error:
        errors.append({"stage": "retrieve", "error": f"{type(error).__name__}: {str(error)[:500]}"})
        try:
            if not conn.closed and not conn.pending and conn.transaction_status_name() in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
                conn.execute("ROLLBACK")
        except Exception:
            pass

    inverse = rows.get("inverse", [])
    target = inverse[0] if len(inverse) == 1 else None
    episode_rows = rows.get("episode") or []
    episode_row = episode_rows[0] if episode_rows else None
    prefix = None
    if episode_row is not None and rows.get("all_inverse") is not None:
        canonical_inverse_rows = []
        for row in rows["all_inverse"]:
            canonical_inverse_rows.append(
                {
                    "fiber_id": row.get("fiber_id"),
                    "episode_id": row.get("episode_id"),
                    "seq": int(row.get("seq") or 0),
                    "inverse_id": row.get("inverse_id"),
                    "status": row.get("status"),
                }
            )
        prefix = recompute_desc_prefix(
            canonical_inverse_rows,
            {
                "inverse_count": int((episode_row or {}).get("inverse_count") or 0),
                "consumed_prefix": int((episode_row or {}).get("consumed_prefix") or 0),
            },
        )
    consumed_journal = [row for row in rows.get("retire_journal", []) if row.get("outcome") == "consumed"]
    settled_intents = [row for row in rows.get("intents", []) if row.get("status") == "settled"]
    adopt_ready = bool(
        target is not None
        and target.get("status") == "consumed"
        and target.get("settlement_json") not in {None, ""}
        and target.get("consumed_in_tx")
        and len(consumed_journal) == 1
        and len(settled_intents) == 1
    )
    result = {
        "schema_version": "w8-retirement-adopt-retrieval-result-v1",
        "api_version": RETRIEVAL_API_VERSION,
        "fact_class": "runtime_produced",
        "outcome": OUTCOME_RETRIEVED if not errors else "unknown",
        "fiber_id": fiber_id,
        "episode_id": episode_id,
        "seq": None if seq is None else int(seq),
        "inverse_id": inverse_id,
        "started_monotonic_ns": started_ns,
        "finished_monotonic_ns": time.monotonic_ns(),
        "read_only": True,
        "repeatable_read_snapshot": True,
        "mutations_performed": 0,
        "retirement_state_mutated": False,
        "dispatch_performed": False,
        "redispatch_performed": False,
        "redispatch_prohibited": True,
        "target_inverse_row": target,
        "target_inverse_row_sha256": sha256_json(dict(target)) if target else None,
        "episode_row": episode_row,
        "intent_rows": rows.get("intents", []),
        "retire_journal_rows": rows.get("retire_journal", []),
        "consumed_journal_count": len(consumed_journal),
        "settled_intent_count": len(settled_intents),
        "adopt_ready": adopt_ready,
        "adopt_semantics": "adopt original committed settlement identity; never redispatch or replay side effects",
        "prefix_recompute": prefix,
        "errors": errors,
        "fresh_connection_enforced": True,
    }
    json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return result


__all__ = [
    "DECISIONS",
    "DECISION_ADOPT_COMMITTED",
    "DECISION_IDEMPOTENCY_CONFLICT",
    "DECISION_NOT_COMMITTED_CLEAN_RETRY",
    "DECISION_UNKNOWN_BLOCKED",
    "OUTCOME_CONNECTION_LOST",
    "OUTCOME_RECONCILED",
    "OUTCOME_RETRIEVED",
    "OUTCOME_STATEMENT_FAILED_ROLLED_BACK",
    "RECONCILE_API_VERSION",
    "RETRIEVAL_API_VERSION",
    "W8ReconcileError",
    "reconcile_execution",
    "retrieve_retirement_adopt_evidence",
]
