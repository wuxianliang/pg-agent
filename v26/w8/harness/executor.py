"""Statement-by-statement W8 execution transaction driver.

Scratch-only Lane C harness code.  The driver never batches multiple SQL
statements into one simple-protocol message: every BEGIN, lock, INSERT, UPDATE,
window sleep, COMMIT, and ROLLBACK is independently dispatched through
``send_query`` and independently completed.  It writes no evidence/handoff
files and performs no network/provider/DuckDB IO.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time
from typing import Any, Callable, Mapping

from v26.w8.harness.pq import (
    LibpqConnection,
    LibpqError,
    QueryResult,
    classify_statement,
    parse_json_text,
    quote_ident,
    sql_literal,
)

EXECUTOR_API_VERSION = "w8-executor-driver-v1"

OUTCOME_COMMITTED = "committed"
OUTCOME_BLOCKED_REREAD = "blocked_reread"
OUTCOME_RECEIPT_FAILED_ROLLED_BACK = "receipt_insert_failed_rolled_back"
OUTCOME_STATEMENT_FAILED_ROLLED_BACK = "statement_failed_rolled_back"
OUTCOME_CONNECTION_LOST = "connection_lost"
OUTCOME_COMMIT_IN_FLIGHT_CONNECTION_LOST = "commit_in_flight_connection_lost"

WINDOW_NONE = "none"
WINDOW_PRE_COMMIT = "pre_commit"
WINDOW_COMMIT_IN_FLIGHT = "commit_in_flight"
WINDOW_M1 = "m1"
WINDOW_M2 = "m2"
WINDOW_M3 = "m3"

WindowHook = Callable[[dict[str, Any]], Any]


class W8ExecutorError(RuntimeError):
    """Caller-contract, fixture-template, or harness-use violation."""


class DriverStatementError(RuntimeError):
    def __init__(self, label: str, result: QueryResult):
        self.label = label
        self.result = result
        super().__init__(
            f"{label} failed: status={result.status_name} sqlstate={result.sqlstate!r} "
            f"error={' '.join(result.error_message.split())[:400]!r}"
        )


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def insert_statement(table: str, row: Mapping[str, Any]) -> str:
    columns = ", ".join(quote_ident(str(column)) for column in row)
    values = ", ".join(sql_literal(value) for value in row.values())
    return f"INSERT INTO {table} ({columns}) VALUES ({values})"


def result_facts(result: QueryResult) -> dict[str, Any]:
    return {
        "status_name": result.status_name,
        "ok": result.ok,
        "sqlstate": result.sqlstate,
        "error_message": " ".join(result.error_message.split())[:500],
        "command_status": result.command_status,
        "command_tuples": result.command_tuples,
        "duration_ms": result.duration_ms,
        "completion_monotonic_ns": result.monotonic_ns,
    }


class NonblockingStatementRunner:
    """One-owner-connection statement runner with structured dispatch evidence."""

    def __init__(self, conn: LibpqConnection, *, transaction_name: str) -> None:
        if conn.closed:
            raise W8ExecutorError("cannot drive a transaction on a closed connection")
        if conn.pending:
            raise W8ExecutorError("cannot drive a transaction while another statement is pending")
        transaction_status = conn.transaction_status_name()
        if transaction_status != "PQTRANS_IDLE":
            raise W8ExecutorError(
                "driver transactions require exclusive ownership of an idle connection; "
                f"got transaction status {transaction_status}"
            )
        self.conn = conn
        self.transaction_name = transaction_name
        self.statements: list[dict[str, Any]] = []

    def dispatch(self, label: str, sql: str) -> dict[str, Any]:
        if self.conn.closed:
            raise W8ExecutorError(f"connection closed before dispatching {label}")
        if self.conn.pending:
            raise W8ExecutorError(f"connection has a pending statement before dispatching {label}")
        before_ns = time.monotonic_ns()
        dispatched_ns = self.conn.send_query(sql)
        fingerprint = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        record = {
            "label": label,
            "sequence": len(self.statements) + 1,
            "api": "send_query",
            "pre_dispatch_monotonic_ns": before_ns,
            "dispatch_monotonic_ns": dispatched_ns,
            "statement_sha256": fingerprint,
            "statement_length": len(sql),
            "classification": classify_statement(sql),
        }
        self.statements.append(record)
        return record

    def complete(self, record: dict[str, Any], *, timeout_s: float = 10.0) -> QueryResult:
        deadline = time.monotonic() + timeout_s
        result = self.conn.wait_result(deadline)
        facts = result_facts(result)
        record.update(facts)
        record["completed"] = True
        return result

    def run(self, label: str, sql: str, *, timeout_s: float = 10.0, require_ok: bool = True) -> QueryResult:
        record = self.dispatch(label, sql)
        result = self.complete(record, timeout_s=timeout_s)
        if require_ok and not result.ok:
            raise DriverStatementError(label, result)
        return result


def _local_json_pointer(document: Mapping[str, Any], pointer: str) -> Any:
    if not pointer.startswith("#/"):
        raise W8ExecutorError(f"only local JSON pointers are supported: {pointer!r}")
    value: Any = document
    for part in pointer[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, Mapping) or part not in value:
            raise W8ExecutorError(f"fixture JSON pointer does not resolve: {pointer!r}")
        value = value[part]
    return value


def execution_attempt_template(execution_case: Mapping[str, Any], attempt: int) -> dict[str, list[dict[str, Any]]]:
    """Resolve the Lane B runtime row template for one attempt.

    The returned mapping contains deep-copied row dictionaries only (not the
    fixture provenance wrappers), keyed by unqualified table name.
    """
    spec = execution_case.get("execution_spec")
    if not isinstance(spec, Mapping):
        raise W8ExecutorError("execution case lacks execution_spec")
    ref: str | None = None
    attempts = spec.get("attempts") or {}
    for attempt_spec in attempts.values():
        if isinstance(attempt_spec, Mapping) and int(attempt_spec.get("attempt", -1)) == int(attempt):
            ref = str(attempt_spec.get("row_template_ref") or "")
            break
    if not ref:
        ref = f"#/runtime_row_templates/execution_attempt_{int(attempt)}"
    template = _local_json_pointer(execution_case, ref)
    rows = (((template or {}).get("rows")) if isinstance(template, Mapping) else None)
    if not isinstance(rows, Mapping):
        raise W8ExecutorError(f"execution attempt template has no rows mapping: {ref}")
    out: dict[str, list[dict[str, Any]]] = {}
    for table in ("w8_effect", "w8_receipt", "w8_inverse"):
        items = rows.get(table) or []
        out[table] = [copy.deepcopy(item["row"]) for item in items]
    if len(out["w8_effect"]) != 1 or len(out["w8_receipt"]) != 1 or not out["w8_inverse"]:
        raise W8ExecutorError(
            "execution template must contain exactly one effect, one receipt, and at least one inverse: "
            f"{ref} counts={{k: len(v) for k, v in out.items()}}"
        )
    expected_count = int(spec.get("inverse_count", len(out["w8_inverse"])))
    if len(out["w8_inverse"]) != expected_count:
        raise W8ExecutorError(f"execution template inverse count mismatch: {len(out['w8_inverse'])} != {expected_count}")
    seqs = sorted(int(row["seq"]) for row in out["w8_inverse"])
    if seqs != list(range(1, expected_count + 1)):
        raise W8ExecutorError(f"execution template inverse seqs are not program-order 1..n: {seqs}")
    return out


def _seeded_row(execution_case: Mapping[str, Any], table: str) -> dict[str, Any] | None:
    rows = ((execution_case.get("seed_rows") or {}).get(table)) or []
    if not rows:
        return None
    return copy.deepcopy(rows[0].get("row") or {})


def _one_row(result: QueryResult, label: str) -> dict[str, str | None]:
    rows = result.row_dicts()
    if len(rows) != 1:
        raise W8ExecutorError(f"{label} expected exactly one row, got {len(rows)}")
    return rows[0]


def _lock_order_entry(sequence: int, table: str, key: Mapping[str, Any], statement_sha256: str) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "table": table,
        "lock": "FOR UPDATE",
        "key": dict(key),
        "statement_sha256": statement_sha256,
    }


def _rollback_best_effort(runner: NonblockingStatementRunner) -> dict[str, Any]:
    if runner.conn.closed or runner.conn.pending:
        return {"attempted": False, "reason": "connection closed or statement pending"}
    status = runner.conn.transaction_status_name()
    if status not in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
        return {"attempted": False, "reason": f"transaction status {status}"}
    try:
        result = runner.run("rollback", "ROLLBACK", require_ok=False)
        return {"attempted": True, "result": result_facts(result)}
    except Exception as exc:  # best-effort cleanup evidence only
        return {"attempted": True, "error": str(exc)[:300]}


def execute_attempt(
    conn: LibpqConnection,
    execution_case: Mapping[str, Any],
    *,
    attempt: int = 1,
    window_kind: str = WINDOW_NONE,
    window_sleep_s: float = 0.25,
    window_hook: WindowHook | None = None,
    force_receipt_failure: bool = False,
    statement_timeout_s: float = 10.0,
) -> dict[str, Any]:
    """Run one explicit execution transaction statement-by-statement.

    ``window_hook`` is invoked after the relevant independently flushed window
    statement has been dispatched and before its result is awaited.  For
    ``commit_in_flight`` the hook runs after COMMIT bytes are flushed, so a
    kill there genuinely makes commit outcome unknown.
    """
    if window_sleep_s <= 0 or window_sleep_s > 60:
        raise W8ExecutorError("window_sleep_s must be in (0, 60]")
    aliases = {
        "m1_after_effect_insert_before_receipt_insert": WINDOW_M1,
        "m2_after_receipt_insert_before_inverse_insert": WINDOW_M2,
        "m3_after_inverse1_insert_before_inverse2_insert": WINDOW_M3,
    }
    window_kind = aliases.get(window_kind, window_kind)
    supported = {WINDOW_NONE, WINDOW_PRE_COMMIT, WINDOW_COMMIT_IN_FLIGHT, WINDOW_M1, WINDOW_M2, WINDOW_M3}
    if window_kind not in supported:
        raise W8ExecutorError(f"unsupported execution window_kind {window_kind!r}")

    spec = execution_case.get("execution_spec") or {}
    template = execution_attempt_template(execution_case, attempt)
    fiber_id = str(spec.get("fiber_id") or template["w8_effect"][0]["fiber_id"])
    episode_id = str(spec.get("episode_id") or template["w8_effect"][0]["episode_id"])
    execution_id = str(spec.get("execution_id") or template["w8_effect"][0]["execution_id"])
    expected_authority = _seeded_row(execution_case, "w8_authority") or {}
    expected_episode = _seeded_row(execution_case, "w8_episode") or {}

    runner = NonblockingStatementRunner(conn, transaction_name=f"execute:{execution_id}:{attempt}")
    lock_order: list[dict[str, Any]] = []
    reread: dict[str, Any] = {}
    window_facts: dict[str, Any] = {"kind": window_kind, "dispatch_monotonic_ns": None, "hook_invoked": False}
    commit_facts: dict[str, Any] = {"independently_dispatched": False}
    rollback_facts: dict[str, Any] = {"attempted": False}
    commit_dispatched = False
    outcome = "not_completed"
    terminal_error: dict[str, Any] | None = None

    def invoke_hook(stage: str) -> None:
        window_facts["hook_invoked"] = window_hook is not None
        if window_hook is None:
            return
        hook_input = {
            "stage": stage,
            "connection_backend_pid": conn.backend_pid(),
            "window_kind": window_kind,
            "execution_id": execution_id,
            "attempt": int(attempt),
        }
        try:
            hook_result = window_hook(hook_input)
            window_facts["hook_result"] = hook_result if isinstance(hook_result, (dict, list, str, int, float, bool, type(None))) else repr(hook_result)
        except Exception as exc:
            window_facts["hook_error"] = str(exc)[:500]

    def run_window(stage: str) -> None:
        sql = f"SELECT pg_sleep({float(window_sleep_s)!r})"
        record = runner.dispatch(f"window:{stage}", sql)
        window_facts.update(
            {
                "stage": stage,
                "sleep_s": float(window_sleep_s),
                "dispatch_monotonic_ns": record["dispatch_monotonic_ns"],
                "statement_sha256": record["statement_sha256"],
            }
        )
        invoke_hook(stage)
        result = runner.complete(record, timeout_s=statement_timeout_s + window_sleep_s + 2.0)
        if not result.ok:
            raise DriverStatementError(f"window:{stage}", result)

    try:
        runner.run("begin", "BEGIN", timeout_s=statement_timeout_s)

        auth_sql = (
            "SELECT fiber_id,authority_digest,current_fencing_token,detail_json::text "
            "FROM w8spike.w8_authority WHERE fiber_id=" + sql_literal(fiber_id) + " FOR UPDATE"
        )
        auth_record = runner.dispatch("lock:authority", auth_sql)
        auth_result = runner.complete(auth_record, timeout_s=statement_timeout_s)
        if not auth_result.ok:
            raise DriverStatementError("lock:authority", auth_result)
        auth = _one_row(auth_result, "authority lock")
        lock_order.append(_lock_order_entry(1, "w8_authority", {"fiber_id": fiber_id}, auth_record["statement_sha256"]))

        ep_sql = (
            "SELECT fiber_id,episode_id,state,inverse_intake_sealed,inverse_count,consumed_prefix,"
            "retire_requested,close_receipt_id FROM w8spike.w8_episode "
            "WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id) + " FOR UPDATE"
        )
        ep_record = runner.dispatch("lock:episode", ep_sql)
        ep_result = runner.complete(ep_record, timeout_s=statement_timeout_s)
        if not ep_result.ok:
            raise DriverStatementError("lock:episode", ep_result)
        episode = _one_row(ep_result, "episode lock")
        lock_order.append(_lock_order_entry(2, "w8_episode", {"fiber_id": fiber_id, "episode_id": episode_id}, ep_record["statement_sha256"]))

        mismatches: list[str] = []
        if expected_authority:
            if auth.get("authority_digest") != expected_authority.get("authority_digest"):
                mismatches.append("authority_digest")
            if int(auth.get("current_fencing_token") or -1) != int(expected_authority.get("current_fencing_token", -2)):
                mismatches.append("current_fencing_token")
        if expected_episode:
            for column in ("state", "inverse_intake_sealed", "inverse_count", "consumed_prefix", "retire_requested", "close_receipt_id"):
                observed = episode.get(column)
                expected = expected_episode.get(column)
                if column in {"inverse_count", "consumed_prefix"}:
                    observed_cmp: Any = int(observed or -1)
                elif column in {"inverse_intake_sealed", "retire_requested"}:
                    observed_cmp = observed in {"t", "true", "1"}
                else:
                    observed_cmp = observed
                if observed_cmp != expected:
                    mismatches.append(f"episode.{column}")
        reread = {
            "authority": {
                "observed_authority_digest": auth.get("authority_digest"),
                "observed_fencing_token": int(auth.get("current_fencing_token") or 0),
                "expected_authority_digest": expected_authority.get("authority_digest"),
                "expected_fencing_token": expected_authority.get("current_fencing_token"),
            },
            "episode": {
                "observed": {k: parse_json_text(v) if k.endswith("_json") else v for k, v in episode.items()},
                "expected_core": {k: expected_episode.get(k) for k in ("state", "inverse_intake_sealed", "inverse_count", "consumed_prefix", "retire_requested", "close_receipt_id") if expected_episode},
            },
            "mismatches": mismatches,
            "match": not mismatches,
        }
        if mismatches:
            outcome = OUTCOME_BLOCKED_REREAD
            rollback_facts = _rollback_best_effort(runner)
            return _execution_facts(
                outcome, execution_case, spec, template, runner, lock_order, reread, window_facts, commit_facts, rollback_facts, None
            )

        effect = copy.deepcopy(template["w8_effect"][0])
        receipt = copy.deepcopy(template["w8_receipt"][0])
        inverses = sorted((copy.deepcopy(row) for row in template["w8_inverse"]), key=lambda row: int(row["seq"]))

        runner.run("insert:effect", insert_statement("w8spike.w8_effect", effect), timeout_s=statement_timeout_s)
        if window_kind == WINDOW_M1:
            run_window("m1_after_effect_before_receipt")

        receipt_for_write = copy.deepcopy(receipt)
        if force_receipt_failure:
            receipt_for_write["receipt_id"] = None
        receipt_record = runner.dispatch("insert:receipt", insert_statement("w8spike.w8_receipt", receipt_for_write))
        receipt_result = runner.complete(receipt_record, timeout_s=statement_timeout_s)
        if not receipt_result.ok:
            if not force_receipt_failure:
                raise DriverStatementError("insert:receipt", receipt_result)
            rollback_record = runner.run("rollback:after_forced_receipt_failure", "ROLLBACK", timeout_s=statement_timeout_s, require_ok=False)
            outcome = OUTCOME_RECEIPT_FAILED_ROLLED_BACK
            rollback_facts = {"attempted": True, "explicit": True, "result": result_facts(rollback_record)}
            terminal_error = {"stage": "insert:receipt", "forced": True, **result_facts(receipt_result)}
            return _execution_facts(
                outcome, execution_case, spec, template, runner, lock_order, reread, window_facts, commit_facts, rollback_facts, terminal_error
            )

        if window_kind == WINDOW_M2:
            run_window("m2_after_receipt_before_inverse1")

        for inverse in inverses:
            seq = int(inverse["seq"])
            runner.run(f"insert:inverse_seq{seq}", insert_statement("w8spike.w8_inverse", inverse), timeout_s=statement_timeout_s)
            if seq == 1 and window_kind == WINDOW_M3:
                run_window("m3_after_inverse1_before_inverse2")

        update_sql = (
            "UPDATE w8spike.w8_episode SET inverse_count=" + sql_literal(len(inverses)) +
            " WHERE fiber_id=" + sql_literal(fiber_id) + " AND episode_id=" + sql_literal(episode_id)
        )
        update_result = runner.run("update:episode_inverse_count", update_sql, timeout_s=statement_timeout_s)
        if update_result.command_tuples != "1":
            raise W8ExecutorError(f"episode inverse_count update affected {update_result.command_tuples!r} rows")

        if window_kind == WINDOW_PRE_COMMIT:
            run_window("pre_commit")

        commit_record = runner.dispatch("commit", "COMMIT")
        commit_dispatched = True
        commit_facts.update(
            {
                "independently_dispatched": True,
                "dispatch_monotonic_ns": commit_record["dispatch_monotonic_ns"],
                "statement_sha256": commit_record["statement_sha256"],
                "simple_protocol_message": True,
            }
        )
        if window_kind == WINDOW_COMMIT_IN_FLIGHT:
            window_facts.update({"stage": "commit_in_flight", "dispatch_monotonic_ns": commit_record["dispatch_monotonic_ns"]})
            invoke_hook("commit_in_flight")
        commit_result = runner.complete(commit_record, timeout_s=statement_timeout_s)
        if not commit_result.ok:
            raise DriverStatementError("commit", commit_result)
        outcome = OUTCOME_COMMITTED
        return _execution_facts(
            outcome, execution_case, spec, template, runner, lock_order, reread, window_facts, commit_facts, rollback_facts, None
        )

    except DriverStatementError as exc:
        rollback_facts = _rollback_best_effort(runner)
        outcome = OUTCOME_STATEMENT_FAILED_ROLLED_BACK
        terminal_error = {"stage": exc.label, **result_facts(exc.result)}
        return _execution_facts(
            outcome, execution_case, spec, template, runner, lock_order, reread, window_facts, commit_facts, rollback_facts, terminal_error
        )
    except LibpqError as exc:
        outcome = OUTCOME_COMMIT_IN_FLIGHT_CONNECTION_LOST if commit_dispatched else OUTCOME_CONNECTION_LOST
        terminal_error = {"exception_type": type(exc).__name__, "message": str(exc)[:500]}
        return _execution_facts(
            outcome, execution_case, spec, template, runner, lock_order, reread, window_facts, commit_facts, rollback_facts, terminal_error
        )
    except Exception:
        _rollback_best_effort(runner)
        raise


def _execution_facts(
    outcome: str,
    execution_case: Mapping[str, Any],
    spec: Mapping[str, Any],
    template: Mapping[str, list[dict[str, Any]]],
    runner: NonblockingStatementRunner,
    lock_order: list[dict[str, Any]],
    reread: Mapping[str, Any],
    window: Mapping[str, Any],
    commit: Mapping[str, Any],
    rollback: Mapping[str, Any],
    terminal_error: Mapping[str, Any] | None,
) -> dict[str, Any]:
    effect = template["w8_effect"][0]
    receipt = template["w8_receipt"][0]
    inverse_ids = [row["inverse_id"] for row in sorted(template["w8_inverse"], key=lambda item: int(item["seq"]))]
    facts = {
        "api_version": EXECUTOR_API_VERSION,
        "fact_class": "runtime_produced",
        "outcome": outcome,
        "case_id": execution_case.get("case_id"),
        "execution_id": effect.get("execution_id") or spec.get("execution_id"),
        "attempt": int(effect.get("attempt") or 0),
        "step_key": effect.get("step_key"),
        "fiber_id": effect.get("fiber_id") or spec.get("fiber_id"),
        "episode_id": effect.get("episode_id") or spec.get("episode_id"),
        "row_identities": {
            "effect_id": effect.get("effect_id"),
            "receipt_id": receipt.get("receipt_id"),
            "inverse_ids": inverse_ids,
        },
        "provenance_partition": {
            "fixture_constructed_inputs": ["execution_case.execution_spec", "execution_case.runtime_row_templates"],
            "runtime_produced_rows": ["w8_effect", "w8_receipt", "w8_inverse", "w8_episode.inverse_count"],
        },
        "lock_order_json": lock_order,
        "reread_evidence": dict(reread),
        "window": dict(window),
        "commit": dict(commit),
        "rollback": dict(rollback),
        "terminal_error": dict(terminal_error or {}) or None,
        "statements": runner.statements,
        "statement_count": len(runner.statements),
        "multi_statement_simple_query_used": False,
    }
    json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return facts


__all__ = [
    "EXECUTOR_API_VERSION",
    "OUTCOME_BLOCKED_REREAD",
    "OUTCOME_COMMIT_IN_FLIGHT_CONNECTION_LOST",
    "OUTCOME_COMMITTED",
    "OUTCOME_CONNECTION_LOST",
    "OUTCOME_RECEIPT_FAILED_ROLLED_BACK",
    "OUTCOME_STATEMENT_FAILED_ROLLED_BACK",
    "WINDOW_COMMIT_IN_FLIGHT",
    "WINDOW_M1",
    "WINDOW_M2",
    "WINDOW_M3",
    "WINDOW_NONE",
    "WINDOW_PRE_COMMIT",
    "DriverStatementError",
    "NonblockingStatementRunner",
    "W8ExecutorError",
    "canonical_json",
    "execute_attempt",
    "execution_attempt_template",
    "insert_statement",
    "result_facts",
    "sha256_json",
    "sha256_text",
]
