"""W8 retirement, compensation-intent lifecycle, and close drivers.

Scratch-only Lane C transaction drivers implementing the plan §3.3 canonical
lock order: authority first, episode second, target inverse third, then
intent/other rows.  Every transaction is explicit and every statement is an
independently flushed nonblocking simple-protocol message.  The module writes
no evidence/handoff files and performs no external IO.
"""
from __future__ import annotations

import copy
import time
from typing import Any, Callable, Mapping

from v26.w8.harness.executor import (
    DriverStatementError,
    NonblockingStatementRunner,
    canonical_json,
    insert_statement,
    result_facts,
    sha256_json,
    sha256_text,
)
from v26.w8.harness.pq import LibpqConnection, LibpqError, QueryResult, parse_json_text, sql_literal

RETIRE_API_VERSION = "w8-retire-driver-v1"

OUTCOME_SEALED = "sealed"
OUTCOME_ALREADY_SEALED = "already_sealed"
OUTCOME_BLOCKED_INTAKE_INCOMPLETE = "blocked_intake_incomplete"
OUTCOME_BLOCKED_UNSEALED = "blocked_unsealed"
OUTCOME_BLOCKED_REREAD = "blocked_reread"
OUTCOME_PLANNED = "planned"
OUTCOME_ALREADY_PLANNED = "already_planned"
OUTCOME_CLAIMED = "claimed"
OUTCOME_DISPATCHED = "dispatched"
OUTCOME_REUSED_DISPATCHED = "reused_dispatched"
OUTCOME_CONTROL_BLOCKED = "control_blocked"
OUTCOME_ALREADY_CONTROL_BLOCKED = "already_control_blocked"
OUTCOME_INVALID_TRANSITION = "invalid_transition"
OUTCOME_CONSUMED = "consumed"
OUTCOME_BLOCKED_DUPLICATE_CONSUMPTION = "blocked_duplicate_consumption"
OUTCOME_BLOCKED_OUT_OF_ORDER = "blocked_out_of_order"
OUTCOME_BLOCKED_PREFIX_CORRUPTION = "blocked_prefix_corruption"
OUTCOME_BLOCKED_INTENT_NOT_DISPATCHED = "blocked_intent_not_dispatched"
OUTCOME_CLOSE_OR_CONFIRM = "CLOSE_OR_CONFIRM_L_UNLOAD"
OUTCOME_CLOSED = "closed"
OUTCOME_CLOSE_CONFIRMED = "close_confirmed"
OUTCOME_CLOSE_BLOCKED = "close_blocked"
OUTCOME_STATEMENT_FAILED_ROLLED_BACK = "statement_failed_rolled_back"
OUTCOME_CONNECTION_LOST = "connection_lost"

GENESIS_CONTROL_DIGEST = "w8-control-genesis"
CONTROL_EVENT_ORDER = {
    "intent_planned": 1,
    "control_claimed": 2,
    "control_dispatched": 3,
    "control_settled": 4,
}
CONTROL_EVENT_LABELS = {
    "intent_planned": "planned",
    "control_claimed": "claimed",
    "control_dispatched": "dispatched",
    "control_settled": "settled",
    "control_blocked": "blocked",
}

WindowHook = Callable[[dict[str, Any]], Any]


class W8RetireError(RuntimeError):
    """Caller-contract or harness-use violation."""


def _bool_text(value: str | None) -> bool:
    return value in {"t", "true", "1"}


def _int_text(value: str | None) -> int:
    return int(value or 0)


def _one_row(result: QueryResult, label: str) -> dict[str, str | None]:
    rows = result.row_dicts()
    if len(rows) != 1:
        raise W8RetireError(f"{label} expected exactly one row, got {len(rows)}")
    return rows[0]


def _parse_row_json(row: Mapping[str, str | None]) -> dict[str, Any]:
    out: dict[str, Any] = dict(row)
    for key, value in row.items():
        if key.endswith("_json"):
            out[key] = parse_json_text(value)
    return out


def _tracked(runner: NonblockingStatementRunner, label: str, sql: str, *, timeout_s: float = 10.0) -> tuple[QueryResult, dict[str, Any]]:
    record = runner.dispatch(label, sql)
    result = runner.complete(record, timeout_s=timeout_s)
    if not result.ok:
        raise DriverStatementError(label, result)
    return result, record


def _lock_entry(sequence: int, table: str, key: Mapping[str, Any], statement_sha256: str) -> dict[str, Any]:
    return {"sequence": sequence, "table": table, "lock": "FOR UPDATE", "key": dict(key), "statement_sha256": statement_sha256}


def _rollback(runner: NonblockingStatementRunner) -> dict[str, Any]:
    if runner.conn.closed or runner.conn.pending:
        return {"attempted": False, "reason": "connection closed or statement pending"}
    if runner.conn.transaction_status_name() not in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
        return {"attempted": False, "reason": runner.conn.transaction_status_name()}
    try:
        result = runner.run("rollback", "ROLLBACK", require_ok=False)
        return {"attempted": True, "result": result_facts(result)}
    except Exception as exc:
        return {"attempted": True, "error": str(exc)[:300]}


def _run_driver_tx(
    conn: LibpqConnection,
    *,
    transaction_name: str,
    body: Callable[[NonblockingStatementRunner, dict[str, Any]], dict[str, Any]],
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    runner = NonblockingStatementRunner(conn, transaction_name=transaction_name)
    ctx: dict[str, Any] = {"lock_order": [], "reread": {}, "window": {"kind": "none"}}
    commit: dict[str, Any] = {"independently_dispatched": False}
    rollback: dict[str, Any] = {"attempted": False}
    body_out: dict[str, Any] | None = None
    tx_disposition = "not_completed"
    terminal_error: dict[str, Any] | None = None
    try:
        runner.run("begin", "BEGIN", timeout_s=statement_timeout_s)
        body_out = body(runner, ctx)
        if body_out.pop("_rollback_zero_mutation", False):
            rollback = _rollback(runner)
            tx_disposition = "rolled_back_zero_mutation"
        else:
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
    except DriverStatementError as exc:
        rollback = _rollback(runner)
        tx_disposition = "rolled_back_after_statement_error"
        terminal_error = {"stage": exc.label, **result_facts(exc.result)}
        body_out = {"outcome": OUTCOME_STATEMENT_FAILED_ROLLED_BACK}
    except LibpqError as exc:
        tx_disposition = "connection_lost"
        terminal_error = {"exception_type": type(exc).__name__, "message": str(exc)[:500]}
        body_out = {"outcome": OUTCOME_CONNECTION_LOST}
    except Exception:
        _rollback(runner)
        raise

    facts = dict(body_out or {"outcome": "not_completed"})
    facts.update(
        {
            "api_version": RETIRE_API_VERSION,
            "fact_class": "runtime_produced",
            "transaction_name": transaction_name,
            "tx_disposition": tx_disposition,
            "lock_order_json": ctx.get("lock_order") or [],
            "reread_evidence": ctx.get("reread") or {},
            "window": ctx.get("window") or {"kind": "none"},
            "commit": commit,
            "rollback": rollback,
            "terminal_error": terminal_error,
            "statements": runner.statements,
            "statement_count": len(runner.statements),
            "multi_statement_simple_query_used": False,
        }
    )
    import json

    json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return facts


def _select_core_state(conn: LibpqConnection, fiber_id: str, episode_id: str) -> dict[str, Any]:
    auth_result = conn.execute(
        "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text "
        "FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id)
    )
    if not auth_result.ok:
        raise W8RetireError(f"authority pre-read failed: {' '.join(auth_result.error_message.split())[:300]!r}")
    ep_result = conn.execute(
        "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,retire_requested,close_receipt_id "
        "FROM w8spike.w8_episode WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id)
    )
    if not ep_result.ok:
        raise W8RetireError(f"episode pre-read failed: {' '.join(ep_result.error_message.split())[:300]!r}")
    authority = _parse_row_json(_one_row(auth_result, "authority pre-read"))
    episode = _parse_row_json(_one_row(ep_result, "episode pre-read"))
    authority["current_fencing_token"] = _int_text(authority.get("current_fencing_token"))
    for key in ("inverse_intake_sealed", "retire_requested"):
        episode[key] = _bool_text(episode.get(key))
    for key in ("inverse_count", "consumed_prefix"):
        episode[key] = _int_text(episode.get(key))
    return {"authority": authority, "episode": episode}


def _lock_authority(runner: NonblockingStatementRunner, ctx: dict[str, Any], fiber_id: str) -> dict[str, Any]:
    result, record = _tracked(
        runner,
        "lock:authority",
        "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text "
        "FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id) + " FOR UPDATE",
    )
    ctx["lock_order"].append(_lock_entry(len(ctx["lock_order"]) + 1, "w8_authority", {"fiber_id": fiber_id}, record["statement_sha256"]))
    return _parse_row_json(_one_row(result, "authority lock"))


def _lock_episode(runner: NonblockingStatementRunner, ctx: dict[str, Any], fiber_id: str, episode_id: str) -> dict[str, Any]:
    result, record = _tracked(
        runner,
        "lock:episode",
        "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,retire_requested,close_receipt_id "
        "FROM w8spike.w8_episode WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + " FOR UPDATE",
    )
    ctx["lock_order"].append(
        _lock_entry(len(ctx["lock_order"]) + 1, "w8_episode", {"fiber_id": fiber_id, "episode_id": episode_id}, record["statement_sha256"])
    )
    return _parse_row_json(_one_row(result, "episode lock"))


def _lock_inverse(runner: NonblockingStatementRunner, ctx: dict[str, Any], fiber_id: str, episode_id: str, seq: int) -> dict[str, Any] | None:
    result, record = _tracked(
        runner,
        f"lock:inverse_seq{seq}",
        "SELECT fiber_id,episode_id,seq,inverse_id,execution_id,attempt,effect_id,spec_digest,spec_json::text,status,"
        "settlement_json::text,consumed_in_tx FROM w8spike.w8_inverse "
        "WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + " AND seq=" + sql_literal(int(seq)) + " FOR UPDATE",
    )
    rows = result.row_dicts()
    ctx["lock_order"].append(
        _lock_entry(len(ctx["lock_order"]) + 1, "w8_inverse", {"fiber_id": fiber_id, "episode_id": episode_id, "seq": int(seq)}, record["statement_sha256"])
    )
    return _parse_row_json(rows[0]) if rows else None


def _lock_intent_by_id(runner: NonblockingStatementRunner, ctx: dict[str, Any], intent_id: str) -> dict[str, Any] | None:
    result, record = _tracked(
        runner,
        "lock:intent",
        "SELECT intent_id,fiber_id,episode_id,seq,inverse_id,execution_id,attempt,status,outbound_digest,spec_digest,spec_json::text "
        "FROM w8spike.w8_compensation_intent WHERE intent_id=" + sql_literal(intent_id) + " FOR UPDATE",
    )
    rows = result.row_dicts()
    ctx["lock_order"].append(_lock_entry(len(ctx["lock_order"]) + 1, "w8_compensation_intent", {"intent_id": intent_id}, record["statement_sha256"]))
    return _parse_row_json(rows[0]) if rows else None


def _lock_intent_by_inverse(runner: NonblockingStatementRunner, ctx: dict[str, Any], inverse_id: str) -> list[dict[str, Any]]:
    result, record = _tracked(
        runner,
        "lock:intent_by_inverse",
        "SELECT intent_id,fiber_id,episode_id,seq,inverse_id,execution_id,attempt,status,outbound_digest,spec_digest,spec_json::text "
        "FROM w8spike.w8_compensation_intent WHERE inverse_id=" + sql_literal(inverse_id) + " ORDER BY intent_id FOR UPDATE",
    )
    ctx["lock_order"].append(
        _lock_entry(len(ctx["lock_order"]) + 1, "w8_compensation_intent", {"inverse_id": inverse_id}, record["statement_sha256"])
    )
    return [_parse_row_json(row) for row in result.row_dicts()]


def _compare_core_prestate(pre: Mapping[str, Any], auth: Mapping[str, Any], episode: Mapping[str, Any], *, skip_episode_keys: set[str] | None = None) -> dict[str, Any]:
    skip_episode_keys = skip_episode_keys or set()
    expected_auth = pre.get("authority") or {}
    expected_episode = pre.get("episode") or {}
    mismatches: list[str] = []
    if auth.get("authority_digest") != expected_auth.get("authority_digest"):
        mismatches.append("authority_digest")
    if _int_text(auth.get("current_fencing_token")) != _int_text(expected_auth.get("current_fencing_token")):
        mismatches.append("current_fencing_token")
    for key in ("state", "inverse_intake_sealed", "inverse_count", "consumed_prefix", "retire_requested", "close_receipt_id"):
        if key in skip_episode_keys:
            continue
        observed = episode.get(key)
        expected = expected_episode.get(key)
        if key in {"inverse_count", "consumed_prefix"}:
            equal = _int_text(observed) == _int_text(expected)
        elif key in {"inverse_intake_sealed", "retire_requested"}:
            equal = _bool_text(observed) == (_bool_text(expected) if isinstance(expected, str) else bool(expected))
        else:
            equal = observed == expected
        if not equal:
            mismatches.append(f"episode.{key}")
    evidence = {
        "authority": {
            "observed_authority_digest": auth.get("authority_digest"),
            "expected_authority_digest": expected_auth.get("authority_digest"),
            "observed_fencing_token": _int_text(auth.get("current_fencing_token")),
            "expected_fencing_token": _int_text(expected_auth.get("current_fencing_token")),
        },
        "episode": {"observed": dict(episode), "expected": dict(expected_episode)},
        "mismatches": mismatches,
        "match": not mismatches,
    }
    return evidence


def _control_chain_sha(rows: list[dict[str, Any]]) -> str:
    return sha256_json(
        [
            {
                "event_id": row.get("event_id"),
                "event_kind": row.get("event_kind"),
                "event_digest": row.get("event_digest"),
                "chain_index": (row.get("detail_json") or {}).get("chain_index"),
            }
            for row in rows
        ]
    )


def _control_chain(runner: NonblockingStatementRunner, intent_id: str) -> dict[str, Any]:
    result, _record = _tracked(
        runner,
        "read:control_chain",
        "SELECT event_id,intent_id,event_kind,pg_xid,event_digest,detail_json::text "
        "FROM w8spike.w8_control_journal WHERE intent_id=" + sql_literal(intent_id) + " ORDER BY event_id",
    )
    rows = [_parse_row_json(row) for row in result.row_dicts()]
    rows.sort(key=lambda row: int((row.get("detail_json") or {}).get("chain_index") or 0))
    valid = True
    previous = GENESIS_CONTROL_DIGEST
    for index, row in enumerate(rows, 1):
        detail = row.get("detail_json") or {}
        expected_detail_prev = detail.get("prev_event_digest")
        recomputed = sha256_text(previous + "\n" + str(row.get("event_kind")) + "\n" + str(row.get("intent_id")) + "\n" + canonical_json(detail))
        if expected_detail_prev != previous or recomputed != row.get("event_digest") or int(detail.get("chain_index") or 0) != index:
            valid = False
        previous = str(row.get("event_digest") or previous)
    return {
        "rows": rows,
        "event_count": len(rows),
        "head_event_digest": rows[-1]["event_digest"] if rows else GENESIS_CONTROL_DIGEST,
        "chain_sha256": _control_chain_sha(rows),
        "digest_chain_valid": valid,
        "has_control_blocked": any(row.get("event_kind") == "control_blocked" for row in rows),
    }


def _txid(runner: NonblockingStatementRunner) -> int:
    result, _record = _tracked(runner, "read:txid", "SELECT txid_current()")
    return int(result.scalar_value() or 0)


def _control_event_row(intent: Mapping[str, Any], event_kind: str, previous_digest: str, chain_index: int, pg_xid: int, extra_detail: Mapping[str, Any] | None = None) -> dict[str, Any]:
    spec_json = intent.get("spec_json") or {}
    case_id = spec_json.get("case_id") or "unknown-case"
    seq = int(intent.get("seq") or spec_json.get("seq") or 0)
    label = CONTROL_EVENT_LABELS[event_kind]
    detail = {
        "case_id": case_id,
        "chain_index": int(chain_index),
        "event_label": label,
        "fixture_chain_note": "digest chain deterministic; row still requires explicit provenance classification",
        "intent_id": intent["intent_id"],
        "prev_event_digest": previous_digest,
        "seq": seq,
    }
    if extra_detail:
        detail.update(dict(extra_detail))
    digest = sha256_text(previous_digest + "\n" + event_kind + "\n" + str(intent["intent_id"]) + "\n" + canonical_json(detail))
    return {
        "event_id": f"ev-{case_id}-s{seq}-{label}",
        "intent_id": intent["intent_id"],
        "event_kind": event_kind,
        "pg_xid": int(pg_xid),
        "event_digest": digest,
        "detail_json": detail,
    }


def _insert_control_event(runner: NonblockingStatementRunner, intent: Mapping[str, Any], event_kind: str, extra_detail: Mapping[str, Any] | None = None) -> dict[str, Any]:
    chain = _control_chain(runner, str(intent["intent_id"]))
    row = _control_event_row(intent, event_kind, chain["head_event_digest"], chain["event_count"] + 1, _txid(runner), extra_detail)
    runner.run(f"insert:{event_kind}", insert_statement("w8spike.w8_control_journal", row))
    return row


def _run_window(
    runner: NonblockingStatementRunner,
    ctx: dict[str, Any],
    *,
    stage: str,
    sleep_s: float,
    hook: WindowHook | None,
    hook_input: Mapping[str, Any],
) -> None:
    record = runner.dispatch(f"window:{stage}", f"SELECT pg_sleep({float(sleep_s)!r})")
    ctx["window"] = {
        "kind": "pre_commit",
        "stage": stage,
        "sleep_s": float(sleep_s),
        "dispatch_monotonic_ns": record["dispatch_monotonic_ns"],
        "statement_sha256": record["statement_sha256"],
        "hook_invoked": hook is not None,
    }
    if hook is not None:
        try:
            ctx["window"]["hook_result"] = hook(dict(hook_input))
        except Exception as exc:
            ctx["window"]["hook_error"] = str(exc)[:500]
    result = runner.complete(record, timeout_s=float(sleep_s) + 12.0)
    if not result.ok:
        raise DriverStatementError(f"window:{stage}", result)


def outbound_digest_for_intent(intent_spec: Mapping[str, Any]) -> str:
    """Deterministic harness digest used when no fixture template digest is supplied."""
    return sha256_text(
        "w8-outbound-v1\n"
        + str(intent_spec["intent_id"])
        + "\n"
        + str(intent_spec["spec_digest"])
        + "\n"
        + canonical_json(intent_spec.get("spec_json") or {})
    )


def seal_inverse_intake(
    conn: LibpqConnection,
    fiber_id: str,
    episode_id: str,
    *,
    request_retirement: bool = False,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Explicitly seal inverse intake in one authority-first committed transaction."""
    pre = _select_core_state(conn, fiber_id, episode_id)

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        reread = _compare_core_prestate(pre, auth, episode)
        ctx["reread"] = reread
        if not reread["match"]:
            return {"outcome": OUTCOME_BLOCKED_REREAD, "_rollback_zero_mutation": True}
        rows_result, _record = _tracked(
            runner,
            "read:inverse_intake",
            "SELECT seq,inverse_id,status FROM w8spike.w8_inverse WHERE fiber_id=" + sql_literal(fiber_id) +
            " AND episode_id=" + sql_literal(episode_id) + " ORDER BY seq",
        )
        rows = rows_result.row_dicts()
        expected_count = _int_text(episode.get("inverse_count"))
        seqs = sorted(int(row["seq"]) for row in rows)
        complete = len(rows) == expected_count and seqs == list(range(1, expected_count + 1))
        intake_evidence = {"inverse_count": expected_count, "observed_count": len(rows), "seqs": seqs, "complete": complete}
        ctx["reread"]["inverse_intake"] = intake_evidence
        if not complete:
            return {"outcome": OUTCOME_BLOCKED_INTAKE_INCOMPLETE, "intake": intake_evidence, "_rollback_zero_mutation": True}
        if _bool_text(episode.get("inverse_intake_sealed")):
            return {"outcome": OUTCOME_ALREADY_SEALED, "intake": intake_evidence, "_rollback_zero_mutation": True}
        if request_retirement:
            update_sql = (
                "UPDATE w8spike.w8_episode SET inverse_intake_sealed=true,retire_requested=true,state='Unloading' "
                "WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id)
            )
        else:
            update_sql = (
                "UPDATE w8spike.w8_episode SET inverse_intake_sealed=true "
                "WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id)
            )
        update = runner.run("update:seal_inverse_intake", update_sql)
        if update.command_tuples != "1":
            raise W8RetireError(f"seal update affected {update.command_tuples!r} rows")
        return {"outcome": OUTCOME_SEALED, "intake": intake_evidence, "request_retirement": bool(request_retirement)}

    return _run_driver_tx(conn, transaction_name=f"seal:{fiber_id}:{episode_id}", body=body, statement_timeout_s=statement_timeout_s)


def _read_intent_unlocked(conn: LibpqConnection, intent_id: str) -> dict[str, Any]:
    result = conn.execute(
        "SELECT intent_id,fiber_id,episode_id,seq,inverse_id,execution_id,attempt,status,outbound_digest,spec_digest,spec_json::text "
        "FROM w8spike.w8_compensation_intent WHERE intent_id=" + sql_literal(intent_id)
    )
    if not result.ok:
        raise W8RetireError(f"intent pre-read failed: {' '.join(result.error_message.split())[:300]!r}")
    return _parse_row_json(_one_row(result, "intent pre-read"))


def plan_intent(conn: LibpqConnection, intent_spec: Mapping[str, Any], *, statement_timeout_s: float = 10.0) -> dict[str, Any]:
    """Create exactly one ``planned`` intent row plus ``intent_planned`` in one committed tx."""
    required = {"intent_id", "fiber_id", "episode_id", "seq", "inverse_id", "execution_id", "attempt", "spec_digest", "spec_json"}
    missing = sorted(required - set(intent_spec))
    if missing:
        raise W8RetireError(f"intent_spec missing required keys: {missing}")
    intent_spec = copy.deepcopy(dict(intent_spec))
    fiber_id = str(intent_spec["fiber_id"])
    episode_id = str(intent_spec["episode_id"])
    pre = _select_core_state(conn, fiber_id, episode_id)

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        inverse = _lock_inverse(runner, ctx, fiber_id, episode_id, int(intent_spec["seq"]))
        reread = _compare_core_prestate(pre, auth, episode)
        ctx["reread"] = reread
        if not reread["match"]:
            return {"outcome": OUTCOME_BLOCKED_REREAD, "_rollback_zero_mutation": True}
        if not _bool_text(episode.get("inverse_intake_sealed")):
            return {"outcome": OUTCOME_BLOCKED_UNSEALED, "_rollback_zero_mutation": True}
        if inverse is None or inverse.get("inverse_id") != intent_spec["inverse_id"] or inverse.get("status") != "pending":
            return {"outcome": OUTCOME_BLOCKED_REREAD, "reason": "target inverse missing, wrong identity, or not pending", "_rollback_zero_mutation": True}
        spec_json = intent_spec.get("spec_json") or {}
        inverse_checks = {
            "inverse_spec_digest_match": spec_json.get("inverse_spec_digest") == inverse.get("spec_digest"),
            "owner_effect_match": (spec_json.get("condition") or {}).get("expected_owner_effect_id") == inverse.get("effect_id"),
            "execution_attempt_match": [inverse.get("execution_id"), int(inverse.get("attempt") or 0)] == [intent_spec["execution_id"], int(intent_spec["attempt"])],
        }
        ctx["reread"]["inverse_intent_identity"] = inverse_checks
        if not all(inverse_checks.values()):
            return {"outcome": OUTCOME_BLOCKED_REREAD, "reason": "inverse/intent identity mismatch", "_rollback_zero_mutation": True}
        existing = _lock_intent_by_id(runner, ctx, str(intent_spec["intent_id"]))
        if existing is not None:
            same = all(
                existing.get(key) == intent_spec.get(key)
                for key in ("fiber_id", "episode_id", "inverse_id", "execution_id", "spec_digest")
            ) and int(existing.get("seq") or 0) == int(intent_spec["seq"]) and int(existing.get("attempt") or 0) == int(intent_spec["attempt"])
            return {
                "outcome": OUTCOME_ALREADY_PLANNED if same and existing.get("status") == "planned" else OUTCOME_INVALID_TRANSITION,
                "existing_intent_status": existing.get("status"),
                "_rollback_zero_mutation": True,
            }
        row = {
            "intent_id": intent_spec["intent_id"],
            "fiber_id": fiber_id,
            "episode_id": episode_id,
            "seq": int(intent_spec["seq"]),
            "inverse_id": intent_spec["inverse_id"],
            "execution_id": intent_spec["execution_id"],
            "attempt": int(intent_spec["attempt"]),
            "status": "planned",
            "outbound_digest": None,
            "spec_digest": intent_spec["spec_digest"],
            "spec_json": intent_spec["spec_json"],
        }
        insert = runner.run("insert:intent_planned", insert_statement("w8spike.w8_compensation_intent", row))
        if insert.command_tuples != "1":
            raise W8RetireError(f"intent insert affected {insert.command_tuples!r} rows")
        event = _insert_control_event(runner, row, "intent_planned")
        return {"outcome": OUTCOME_PLANNED, "intent_id": row["intent_id"], "control_event": event}

    return _run_driver_tx(conn, transaction_name=f"plan-intent:{intent_spec['intent_id']}", body=body, statement_timeout_s=statement_timeout_s)


def _transition_intent(
    conn: LibpqConnection,
    intent_id: str,
    *,
    from_status: str,
    to_status: str,
    event_kind: str,
    outbound_digest: str | None = None,
    window_sleep_s: float | None = None,
    window_hook: WindowHook | None = None,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    prior = _read_intent_unlocked(conn, intent_id)
    fiber_id = str(prior["fiber_id"])
    episode_id = str(prior["episode_id"])
    pre = _select_core_state(conn, fiber_id, episode_id)

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        inverse = _lock_inverse(runner, ctx, fiber_id, episode_id, int(prior["seq"]))
        intent = _lock_intent_by_id(runner, ctx, intent_id)
        reread = _compare_core_prestate(pre, auth, episode)
        ctx["reread"] = reread
        if not reread["match"]:
            return {"outcome": OUTCOME_BLOCKED_REREAD, "_rollback_zero_mutation": True}
        if inverse is None or inverse.get("inverse_id") != prior.get("inverse_id"):
            return {"outcome": OUTCOME_BLOCKED_REREAD, "reason": "inverse identity mismatch", "_rollback_zero_mutation": True}
        if intent is None:
            return {"outcome": OUTCOME_INVALID_TRANSITION, "reason": "intent missing", "_rollback_zero_mutation": True}
        identity_match = all(
            intent.get(key) == prior.get(key)
            for key in ("fiber_id", "episode_id", "inverse_id", "execution_id", "spec_digest")
        ) and int(intent.get("seq") or 0) == int(prior["seq"]) and int(intent.get("attempt") or 0) == int(prior["attempt"])
        ctx["reread"]["intent_identity_match"] = identity_match
        if not identity_match or intent.get("status") != from_status:
            return {
                "outcome": OUTCOME_INVALID_TRANSITION,
                "expected_status": from_status,
                "observed_status": intent.get("status"),
                "_rollback_zero_mutation": True,
            }
        if to_status == "dispatched":
            digest = outbound_digest or outbound_digest_for_intent(intent)
            update_sql = (
                "UPDATE w8spike.w8_compensation_intent SET status='dispatched',outbound_digest=" + sql_literal(digest) +
                " WHERE intent_id=" + sql_literal(intent_id)
            )
        else:
            update_sql = "UPDATE w8spike.w8_compensation_intent SET status=" + sql_literal(to_status) + " WHERE intent_id=" + sql_literal(intent_id)
        update = runner.run(f"update:intent_{to_status}", update_sql)
        if update.command_tuples != "1":
            raise W8RetireError(f"intent transition update affected {update.command_tuples!r} rows")
        mutated = dict(intent)
        mutated["status"] = to_status
        if to_status == "dispatched":
            mutated["outbound_digest"] = digest
        event = _insert_control_event(runner, mutated, event_kind)
        if window_sleep_s is not None:
            _run_window(
                runner,
                ctx,
                stage=f"{to_status}_pre_commit",
                sleep_s=window_sleep_s,
                hook=window_hook,
                hook_input={"intent_id": intent_id, "stage": f"{to_status}_pre_commit", "backend_pid": conn.backend_pid()},
            )
        out: dict[str, Any] = {"outcome": to_status if to_status in {"claimed", "dispatched", "settled"} else to_status, "intent_id": intent_id, "control_event": event}
        if to_status == "dispatched":
            out["outbound_digest"] = digest
        return out

    return _run_driver_tx(conn, transaction_name=f"{event_kind}:{intent_id}", body=body, statement_timeout_s=statement_timeout_s)


def claim_intent(conn: LibpqConnection, intent_id: str, *, statement_timeout_s: float = 10.0) -> dict[str, Any]:
    """Commit the independent ``planned``→``claimed`` lifecycle transaction."""
    return _transition_intent(conn, intent_id, from_status="planned", to_status="claimed", event_kind="control_claimed", statement_timeout_s=statement_timeout_s)


def dispatch_intent(
    conn: LibpqConnection,
    intent_id: str,
    *,
    outbound_digest: str | None = None,
    pre_commit_window_sleep_s: float | None = None,
    window_hook: WindowHook | None = None,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Commit the independent ``claimed``→``dispatched`` authorization transaction."""
    return _transition_intent(
        conn,
        intent_id,
        from_status="claimed",
        to_status="dispatched",
        event_kind="control_dispatched",
        outbound_digest=outbound_digest,
        window_sleep_s=pre_commit_window_sleep_s,
        window_hook=window_hook,
        statement_timeout_s=statement_timeout_s,
    )


def capture_continuation_snapshot(conn: LibpqConnection, intent_id: str) -> dict[str, Any]:
    """Capture pre-crash continuation expectations from committed PostgreSQL rows."""
    intent = _read_intent_unlocked(conn, intent_id)
    core = _select_core_state(conn, str(intent["fiber_id"]), str(intent["episode_id"]))
    runnerless_chain_rows = conn.execute(
        "SELECT event_id,intent_id,event_kind,pg_xid,event_digest,detail_json::text "
        "FROM w8spike.w8_control_journal WHERE intent_id=" + sql_literal(intent_id) + " ORDER BY event_id"
    )
    if not runnerless_chain_rows.ok:
        raise W8RetireError("control chain snapshot query failed")
    rows = [_parse_row_json(row) for row in runnerless_chain_rows.row_dicts()]
    rows.sort(key=lambda row: int((row.get("detail_json") or {}).get("chain_index") or 0))
    chain_sha = sha256_json(
        [
            {
                "event_id": row.get("event_id"),
                "event_kind": row.get("event_kind"),
                "event_digest": row.get("event_digest"),
                "chain_index": (row.get("detail_json") or {}).get("chain_index"),
            }
            for row in rows
        ]
    )
    return {
        "intent_id": intent_id,
        "fiber_id": intent["fiber_id"],
        "episode_id": intent["episode_id"],
        "seq": int(intent["seq"]),
        "inverse_id": intent["inverse_id"],
        "execution_id": intent["execution_id"],
        "attempt": int(intent["attempt"]),
        "authority_digest": core["authority"]["authority_digest"],
        "current_fencing_token": int(core["authority"]["current_fencing_token"]),
        "episode": dict(core["episode"]),
        "intent_status": intent["status"],
        "intent_spec_digest": intent["spec_digest"],
        "outbound_digest": intent["outbound_digest"],
        "control_event_count": len(rows),
        "control_head_event_digest": rows[-1]["event_digest"] if rows else GENESIS_CONTROL_DIGEST,
        "control_chain_sha256": chain_sha,
    }


def continue_dispatch_same_attempt(
    conn: LibpqConnection,
    expected_snapshot: Mapping[str, Any],
    *,
    outbound_digest: str | None = None,
    pre_commit_window_sleep_s: float | None = None,
    window_hook: WindowHook | None = None,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Same-attempt DISPATCHED continuation with strict post-lock revalidation.

    On any authority/fencing/episode/intent/control-chain mismatch the only
    committed mutation is exactly one ``control_blocked`` journal row (unless
    such a row already exists); intent/inverse/episode state remain untouched.
    """
    intent_id = str(expected_snapshot["intent_id"])
    prior = _read_intent_unlocked(conn, intent_id)
    fiber_id = str(prior["fiber_id"])
    episode_id = str(prior["episode_id"])

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        inverse = _lock_inverse(runner, ctx, fiber_id, episode_id, int(expected_snapshot["seq"]))
        intent = _lock_intent_by_id(runner, ctx, intent_id)
        chain = _control_chain(runner, intent_id)
        mismatches: list[str] = []
        if auth.get("authority_digest") != expected_snapshot.get("authority_digest"):
            mismatches.append("authority_digest")
        if _int_text(auth.get("current_fencing_token")) != int(expected_snapshot.get("current_fencing_token") or 0):
            mismatches.append("current_fencing_token")
        expected_episode = expected_snapshot.get("episode") or {}
        for key in ("state", "inverse_intake_sealed", "inverse_count", "consumed_prefix", "retire_requested", "close_receipt_id"):
            observed = episode.get(key)
            expected = expected_episode.get(key)
            if key in {"inverse_count", "consumed_prefix"}:
                equal = _int_text(observed) == _int_text(expected)
            elif key in {"inverse_intake_sealed", "retire_requested"}:
                equal = _bool_text(observed) == (_bool_text(expected) if isinstance(expected, str) else bool(expected))
            else:
                equal = observed == expected
            if not equal:
                mismatches.append(f"episode.{key}")
        if intent is None:
            mismatches.append("intent_missing")
        else:
            if int(intent.get("attempt") or 0) != int(expected_snapshot.get("attempt") or 0):
                mismatches.append("intent.attempt")
            if intent.get("execution_id") != expected_snapshot.get("execution_id"):
                mismatches.append("intent.execution_id")
            if intent.get("spec_digest") != expected_snapshot.get("intent_spec_digest"):
                mismatches.append("intent.spec_digest")
            if intent.get("status") not in {"claimed", "dispatched"}:
                mismatches.append("intent.status")
        if inverse is None or inverse.get("inverse_id") != expected_snapshot.get("inverse_id"):
            mismatches.append("inverse.identity")
        expected_count = int(expected_snapshot.get("control_event_count") or 0)
        chain_rows = list(chain["rows"])
        prefix_rows = chain_rows[:expected_count]
        prefix_match = (
            len(chain_rows) >= expected_count
            and bool(prefix_rows)
            and prefix_rows[-1].get("event_digest") == expected_snapshot.get("control_head_event_digest")
            and _control_chain_sha(prefix_rows) == expected_snapshot.get("control_chain_sha256")
            and chain["digest_chain_valid"]
        )
        if expected_count == 0:
            prefix_match = len(chain_rows) >= 0 and expected_snapshot.get("control_head_event_digest") == GENESIS_CONTROL_DIGEST and chain["digest_chain_valid"]
        exact_chain = len(chain_rows) == expected_count and prefix_match
        suffix_rows = chain_rows[expected_count:]
        digest = outbound_digest or (outbound_digest_for_intent(intent) if intent is not None else None)
        extension_is_same_dispatch = (
            prefix_match
            and len(suffix_rows) == 1
            and suffix_rows[0].get("event_kind") == "control_dispatched"
            and intent is not None
            and intent.get("status") == "dispatched"
            and bool(intent.get("outbound_digest"))
        )
        snapshot_reuse_exact = (
            exact_chain
            and intent is not None
            and expected_snapshot.get("intent_status") == "dispatched"
            and intent.get("status") == "dispatched"
            and bool(intent.get("outbound_digest"))
            and (
                expected_snapshot.get("outbound_digest") is None
                or intent.get("outbound_digest") == expected_snapshot.get("outbound_digest")
            )
        )
        continuation_mode: str | None = None
        if extension_is_same_dispatch or snapshot_reuse_exact:
            continuation_mode = "reuse_dispatched"
        elif exact_chain and intent is not None and intent.get("status") == "claimed" and not intent.get("outbound_digest"):
            continuation_mode = "perform_dispatch"
        else:
            mismatches.append("control_chain")
        ctx["reread"] = {
            "mismatches": mismatches,
            "match": not mismatches,
            "authority": dict(auth),
            "episode": dict(episode),
            "intent": dict(intent or {}),
            "control_chain": {k: v for k, v in chain.items() if k != "rows"},
        }
        if mismatches:
            if chain["has_control_blocked"]:
                return {"outcome": OUTCOME_ALREADY_CONTROL_BLOCKED, "revalidation_mismatches": mismatches, "_rollback_zero_mutation": True}
            if intent is None:
                return {"outcome": OUTCOME_INVALID_TRANSITION, "reason": "cannot write control_blocked without intent row", "_rollback_zero_mutation": True}
            event = _insert_control_event(runner, intent, "control_blocked", {"blocked_reason": "continuation_revalidation_mismatch"})
            return {"outcome": OUTCOME_CONTROL_BLOCKED, "revalidation_mismatches": mismatches, "control_event": event}
        if continuation_mode == "reuse_dispatched":
            return {"outcome": OUTCOME_REUSED_DISPATCHED, "intent_id": intent_id, "outbound_digest": intent.get("outbound_digest"), "_rollback_zero_mutation": True}
        if continuation_mode != "perform_dispatch":
            return {"outcome": OUTCOME_INVALID_TRANSITION, "reason": "continuation mode unresolved after revalidation", "_rollback_zero_mutation": True}
        update = runner.run(
            "update:continuation_dispatched",
            "UPDATE w8spike.w8_compensation_intent SET status='dispatched',outbound_digest=" + sql_literal(digest) +
            " WHERE intent_id=" + sql_literal(intent_id),
        )
        if update.command_tuples != "1":
            raise W8RetireError(f"continuation dispatch update affected {update.command_tuples!r} rows")
        mutated = dict(intent)
        mutated.update({"status": "dispatched", "outbound_digest": digest})
        event = _insert_control_event(runner, mutated, "control_dispatched")
        if pre_commit_window_sleep_s is not None:
            _run_window(
                runner,
                ctx,
                stage="continuation_dispatched_pre_commit",
                sleep_s=pre_commit_window_sleep_s,
                hook=window_hook,
                hook_input={"intent_id": intent_id, "stage": "continuation_dispatched_pre_commit", "backend_pid": conn.backend_pid()},
            )
        return {"outcome": OUTCOME_DISPATCHED, "intent_id": intent_id, "outbound_digest": digest, "control_event": event, "same_attempt": int(intent["attempt"])}

    return _run_driver_tx(conn, transaction_name=f"continue-dispatch:{intent_id}", body=body, statement_timeout_s=statement_timeout_s)


def _inverse_rows(runner: NonblockingStatementRunner, fiber_id: str, episode_id: str) -> list[dict[str, Any]]:
    result, _record = _tracked(
        runner,
        "read:inverse_rows_desc",
        "SELECT fiber_id,episode_id,seq,inverse_id,execution_id,attempt,effect_id,spec_digest,spec_json::text,status,settlement_json::text,consumed_in_tx "
        "FROM w8spike.w8_inverse WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + " ORDER BY seq DESC",
    )
    return [_parse_row_json(row) for row in result.row_dicts()]


def _desc_prefix(rows: list[dict[str, Any]]) -> tuple[int, bool]:
    count = 0
    valid = True
    seen_pending = False
    for row in sorted(rows, key=lambda item: int(item["seq"]), reverse=True):
        if row.get("status") == "consumed" and not seen_pending:
            count += 1
        elif row.get("status") == "pending":
            seen_pending = True
        else:
            valid = False
    return count, valid


def retire_next(
    conn: LibpqConnection,
    fiber_id: str,
    episode_id: str,
    *,
    requested_seq: int | None = None,
    retire_tx_id: str | None = None,
    settlement_context: Mapping[str, Any] | None = None,
    pre_commit_window_sleep_s: float | None = None,
    window_hook: WindowHook | None = None,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Consume exactly one inverse in strict descending seq order, or select terminal close."""
    pre = _select_core_state(conn, fiber_id, episode_id)

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        reread = _compare_core_prestate(pre, auth, episode)
        rows = _inverse_rows(runner, fiber_id, episode_id)
        inverse_count = _int_text(episode.get("inverse_count"))
        seqs = sorted(int(row["seq"]) for row in rows)
        intake_complete = len(rows) == inverse_count and seqs == list(range(1, inverse_count + 1))
        recomputed_prefix, order_valid = _desc_prefix(rows)
        prefix_match = recomputed_prefix == _int_text(episode.get("consumed_prefix"))
        pending = [row for row in rows if row.get("status") == "pending"]
        max_pending_seq = max((int(row["seq"]) for row in pending), default=None)
        requested = int(requested_seq) if requested_seq is not None else max_pending_seq
        row_by_seq = {int(row["seq"]): row for row in rows}
        selection = {
            "inverse_count": inverse_count,
            "intake_complete": intake_complete,
            "recomputed_consumed_prefix": recomputed_prefix,
            "episode_consumed_prefix": _int_text(episode.get("consumed_prefix")),
            "desc_order_valid": order_valid,
            "pending_suffix_seqs_desc": sorted((int(row["seq"]) for row in pending), reverse=True),
            "max_pending_seq": max_pending_seq,
            "requested_seq": requested,
        }
        reread["retirement_selection"] = selection
        ctx["reread"] = reread
        if not reread["match"]:
            return {"outcome": OUTCOME_BLOCKED_REREAD, "_rollback_zero_mutation": True}
        if not intake_complete or not order_valid or not prefix_match:
            return {"outcome": OUTCOME_BLOCKED_PREFIX_CORRUPTION, "selection": selection, "_rollback_zero_mutation": True}
        if max_pending_seq is None:
            return {"outcome": OUTCOME_CLOSE_OR_CONFIRM, "terminal_selector": OUTCOME_CLOSE_OR_CONFIRM, "selection": selection, "_rollback_zero_mutation": True}
        target_inverse = _lock_inverse(runner, ctx, fiber_id, episode_id, int(requested)) if requested is not None else None
        if requested is not None and target_inverse is not None and target_inverse.get("status") == "consumed":
            return {"outcome": OUTCOME_BLOCKED_DUPLICATE_CONSUMPTION, "seq": requested, "_rollback_zero_mutation": True}
        if requested != max_pending_seq:
            return {
                "outcome": OUTCOME_BLOCKED_OUT_OF_ORDER,
                "requested_seq": requested,
                "required_next_seq": max_pending_seq,
                "_rollback_zero_mutation": True,
            }
        if not _bool_text(episode.get("inverse_intake_sealed")):
            seal_update = runner.run(
                "update:lazy_seal_inverse_intake",
                "UPDATE w8spike.w8_episode SET inverse_intake_sealed=true WHERE fiber_id=" + sql_literal(fiber_id) +
                " AND episode_id=" + sql_literal(episode_id),
            )
            if seal_update.command_tuples != "1":
                raise W8RetireError(f"lazy seal update affected {seal_update.command_tuples!r} rows")
        inverse = target_inverse
        if inverse is None or inverse.get("status") != "pending":
            return {"outcome": OUTCOME_BLOCKED_OUT_OF_ORDER, "required_next_seq": max_pending_seq, "_rollback_zero_mutation": True}
        intents = _lock_intent_by_inverse(runner, ctx, str(inverse["inverse_id"]))
        if len(intents) != 1:
            return {"outcome": OUTCOME_BLOCKED_INTENT_NOT_DISPATCHED, "reason": f"expected exactly one intent, got {len(intents)}", "_rollback_zero_mutation": True}
        intent = intents[0]
        intent_ready = intent.get("status") == "dispatched" and bool(intent.get("outbound_digest"))
        identity_ready = [intent.get("execution_id"), int(intent.get("attempt") or 0)] == [inverse.get("execution_id"), int(inverse.get("attempt") or 0)]
        ctx["reread"]["settlement_identity"] = {"intent_ready": intent_ready, "identity_ready": identity_ready, "intent": dict(intent)}
        if not intent_ready or not identity_ready:
            return {"outcome": OUTCOME_BLOCKED_INTENT_NOT_DISPATCHED, "intent_status": intent.get("status"), "_rollback_zero_mutation": True}

        case_id = (inverse.get("spec_json") or {}).get("case_id") or "unknown-case"
        tx_id = retire_tx_id or f"retire-{case_id}-s{max_pending_seq}-a{int(inverse['attempt'])}"
        position_x = inverse_count - max_pending_seq + 1
        settlement_base = {
            "schema_version": "w8-fake-settlement-v1",
            "case_id": case_id,
            "seq": max_pending_seq,
            "inverse_id": inverse["inverse_id"],
            "intent_id": intent["intent_id"],
            "outbound_digest": intent["outbound_digest"],
            "outcome": "consumed",
            "evidence_origin": "runtime_produced",
            "runtime_fact_claim": True,
            "settlement_context": dict(settlement_context or {}),
        }
        settlement = dict(settlement_base)
        settlement["settlement_digest"] = sha256_json(settlement_base)

        update_intent = runner.run(
            "update:intent_settled",
            "UPDATE w8spike.w8_compensation_intent SET status='settled' WHERE intent_id=" + sql_literal(str(intent["intent_id"])),
        )
        update_inverse = runner.run(
            "update:inverse_consumed",
            "UPDATE w8spike.w8_inverse SET status='consumed',settlement_json=" + sql_literal(settlement) +
            ",consumed_in_tx=" + sql_literal(tx_id) + " WHERE fiber_id=" + sql_literal(fiber_id) +
            " AND episode_id=" + sql_literal(episode_id) + " AND seq=" + sql_literal(max_pending_seq),
        )
        update_episode = runner.run(
            "update:episode_consumed_prefix",
            "UPDATE w8spike.w8_episode SET consumed_prefix=consumed_prefix+1 WHERE fiber_id=" + sql_literal(fiber_id) +
            " AND episode_id=" + sql_literal(episode_id),
        )
        if [update_intent.command_tuples, update_inverse.command_tuples, update_episode.command_tuples] != ["1", "1", "1"]:
            raise W8RetireError("settlement atomic update did not affect exactly one intent, inverse, and episode row")
        xid = _txid(runner)
        journal_row = {
            "retire_tx_id": tx_id,
            "fiber_id": fiber_id,
            "episode_id": episode_id,
            "seq": max_pending_seq,
            "outcome": "consumed",
            "pg_xid": xid,
            "lock_order_json": ctx["lock_order"],
            "detail_json": {
                "case_id": case_id,
                "consumption_position_x": position_x,
                "desc_order": True,
                "runtime_fact_claim": True,
                "evidence_origin": "runtime_produced",
                "settlement_digest": settlement["settlement_digest"],
            },
        }
        runner.run("insert:retire_journal", insert_statement("w8spike.w8_retire_journal", journal_row))
        mutated_intent = dict(intent)
        mutated_intent["status"] = "settled"
        control_event = _insert_control_event(runner, mutated_intent, "control_settled")
        if pre_commit_window_sleep_s is not None:
            _run_window(
                runner,
                ctx,
                stage="retire_pre_commit",
                sleep_s=pre_commit_window_sleep_s,
                hook=window_hook,
                hook_input={"seq": max_pending_seq, "retire_tx_id": tx_id, "backend_pid": conn.backend_pid()},
            )
        return {
            "outcome": OUTCOME_CONSUMED,
            "seq": max_pending_seq,
            "consumption_position_x": position_x,
            "inverse_id": inverse["inverse_id"],
            "intent_id": intent["intent_id"],
            "retire_tx_id": tx_id,
            "settlement": settlement,
            "retire_journal_row": journal_row,
            "control_event": control_event,
        }

    return _run_driver_tx(conn, transaction_name=f"retire:{fiber_id}:{episode_id}:{requested_seq or 'next'}", body=body, statement_timeout_s=statement_timeout_s)


def close_episode(
    conn: LibpqConnection,
    fiber_id: str,
    episode_id: str,
    *,
    close_receipt_id: str,
    pre_commit_window_sleep_s: float | None = None,
    window_hook: WindowHook | None = None,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Close terminal k=n in a separate authority-first transaction; never consumes x[n+1]."""
    if not close_receipt_id:
        raise W8RetireError("close_receipt_id must be nonempty")
    pre = _select_core_state(conn, fiber_id, episode_id)

    def body(runner: NonblockingStatementRunner, ctx: dict[str, Any]) -> dict[str, Any]:
        auth = _lock_authority(runner, ctx, fiber_id)
        episode = _lock_episode(runner, ctx, fiber_id, episode_id)
        reread = _compare_core_prestate(pre, auth, episode)
        rows = _inverse_rows(runner, fiber_id, episode_id)
        inverse_count = _int_text(episode.get("inverse_count"))
        consumed_count = sum(1 for row in rows if row.get("status") == "consumed")
        pending_count = sum(1 for row in rows if row.get("status") == "pending")
        failed_count = sum(1 for row in rows if row.get("status") == "inverse_failed")
        recomputed_prefix, order_valid = _desc_prefix(rows)
        debt_result, _record = _tracked(
            runner,
            "read:unresolved_debt_count",
            "SELECT count(*)::text FROM w8spike.w8_compensation_debt WHERE fiber_id=" + sql_literal(fiber_id) +
            " AND episode_id=" + sql_literal(episode_id) + " AND status='unresolved'",
        )
        unresolved_debt = int(debt_result.scalar_value() or 0)
        terminal = (
            len(rows) == inverse_count
            and consumed_count == inverse_count
            and pending_count == 0
            and failed_count == 0
            and recomputed_prefix == inverse_count
            and order_valid
            and _int_text(episode.get("consumed_prefix")) == inverse_count
            and unresolved_debt == 0
        )
        terminal_evidence = {
            "inverse_count": inverse_count,
            "observed_inverse_rows": len(rows),
            "consumed_count": consumed_count,
            "pending_count": pending_count,
            "failed_count": failed_count,
            "recomputed_consumed_prefix": recomputed_prefix,
            "desc_order_valid": order_valid,
            "unresolved_debt_count": unresolved_debt,
            "terminal": terminal,
            "close_receipt_id": close_receipt_id,
        }
        reread["terminal_close"] = terminal_evidence
        ctx["reread"] = reread
        if not reread["match"]:
            return {"outcome": OUTCOME_BLOCKED_REREAD, "_rollback_zero_mutation": True}
        if episode.get("state") == "Closed" and episode.get("close_receipt_id") == close_receipt_id:
            return {"outcome": OUTCOME_CLOSE_CONFIRMED, "terminal": terminal_evidence, "_rollback_zero_mutation": True}
        if not terminal or episode.get("close_receipt_id") is not None:
            return {"outcome": OUTCOME_CLOSE_BLOCKED, "terminal": terminal_evidence, "_rollback_zero_mutation": True}
        update = runner.run(
            "update:episode_closed",
            "UPDATE w8spike.w8_episode SET state='Closed',close_receipt_id=" + sql_literal(close_receipt_id) +
            " WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id),
        )
        if update.command_tuples != "1":
            raise W8RetireError(f"close update affected {update.command_tuples!r} rows")
        if pre_commit_window_sleep_s is not None:
            _run_window(
                runner,
                ctx,
                stage="close_pre_commit",
                sleep_s=pre_commit_window_sleep_s,
                hook=window_hook,
                hook_input={"fiber_id": fiber_id, "episode_id": episode_id, "backend_pid": conn.backend_pid()},
            )
        return {"outcome": OUTCOME_CLOSED, "terminal": terminal_evidence, "close_receipt_id": close_receipt_id, "no_xn_plus_1_consumption": True}

    return _run_driver_tx(conn, transaction_name=f"close:{fiber_id}:{episode_id}", body=body, statement_timeout_s=statement_timeout_s)


__all__ = [
    "GENESIS_CONTROL_DIGEST",
    "OUTCOME_ALREADY_CONTROL_BLOCKED",
    "OUTCOME_ALREADY_PLANNED",
    "OUTCOME_ALREADY_SEALED",
    "OUTCOME_BLOCKED_DUPLICATE_CONSUMPTION",
    "OUTCOME_BLOCKED_INTAKE_INCOMPLETE",
    "OUTCOME_BLOCKED_INTENT_NOT_DISPATCHED",
    "OUTCOME_BLOCKED_OUT_OF_ORDER",
    "OUTCOME_BLOCKED_PREFIX_CORRUPTION",
    "OUTCOME_BLOCKED_REREAD",
    "OUTCOME_BLOCKED_UNSEALED",
    "OUTCOME_CLAIMED",
    "OUTCOME_CLOSE_BLOCKED",
    "OUTCOME_CLOSE_CONFIRMED",
    "OUTCOME_CLOSE_OR_CONFIRM",
    "OUTCOME_CLOSED",
    "OUTCOME_CONNECTION_LOST",
    "OUTCOME_CONTROL_BLOCKED",
    "OUTCOME_CONSUMED",
    "OUTCOME_DISPATCHED",
    "OUTCOME_INVALID_TRANSITION",
    "OUTCOME_PLANNED",
    "OUTCOME_REUSED_DISPATCHED",
    "OUTCOME_SEALED",
    "OUTCOME_STATEMENT_FAILED_ROLLED_BACK",
    "RETIRE_API_VERSION",
    "W8RetireError",
    "capture_continuation_snapshot",
    "claim_intent",
    "close_episode",
    "continue_dispatch_same_attempt",
    "dispatch_intent",
    "outbound_digest_for_intent",
    "plan_intent",
    "retire_next",
    "seal_inverse_intake",
]
