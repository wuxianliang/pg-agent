#!/usr/bin/env python3
"""Executable E4 observation harness for Z3 candidate probes.

The target backend is driven through one persistent libpq connection created
with the scratch-copied PostgreSQL 18.4 client library. The method is fixed:

1. warm up and take a target-backend memory-context baseline;
2. execute the round SQL N times (default 100) on that same target backend;
3. after every round, execute `select 1` as the backend-liveness query;
4. while the target connection remains open, use a separate copied-libpq
   observer connection to inspect pg_stat_activity, pg_locks, and
   pg_stat_get_backend_subxact for the target backend.

The default round SQL is a no-op scaffold self-test. Candidate agents must
supply a candidate-specific single-statement file invoking their probe.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from typing import Any

from shared.evidence import EvidenceLog, compact_text, sha256_file
from shared.pg_scratch import ScratchPostgres, ScratchPostgresError
from shared.pq_ctypes import (
    CopiedLibpq,
    LibpqConnection,
    LibpqError,
    QueryResult,
    query_result_fields,
)
from shared.toolchain import ToolchainError

Z3_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z3_DIR.parents[1]
DEFAULT_ROUND_SQL = Z3_DIR / "sql" / "e4_selftest_round.sql"
DEFAULT_EVIDENCE = Z3_DIR / "evidence" / "e4-selftest.json"
LIVENESS_SQL = "select 1"
EXPECTED_LIBPQ_VERSION = 180004


class E4Failure(RuntimeError):
    pass


def load_round_sql(path: Path) -> str:
    if not path.is_file():
        raise E4Failure(f"round SQL file does not exist: {path}")
    sql = path.read_text(encoding="utf-8")
    lines = [line.strip() for line in sql.splitlines() if line.strip() and not line.lstrip().startswith("--")]
    if len(lines) != 1 or not lines[0].endswith(";"):
        raise E4Failure(
            "round SQL file must contain exactly one non-comment line ending in semicolon; "
            "put probe complexity inside z3_probe or candidate-controlled SQL"
        )
    return lines[0]


def memory_sql() -> str:
    return (
        "select coalesce(sum(total_bytes), 0)::text, count(*)::text, "
        "coalesce(sum(used_bytes), 0)::text, coalesce(sum(free_bytes), 0)::text "
        "from pg_catalog.pg_backend_memory_contexts"
    )


def execute_record(conn: LibpqConnection, evidence: EvidenceLog, label: str, sql: str) -> QueryResult:
    result = conn.execute(sql)
    evidence.sql(
        label,
        sql,
        "ok" if result.ok else "error",
        **query_result_fields(result),
    )
    return result


def require_tuples(result: QueryResult, label: str) -> list[list[str | None]]:
    if not result.ok or not result.rows:
        raise E4Failure(
            f"{label} failed or returned no rows: status={result.status_name}, "
            f"error={result.error_message.strip()[:300]!r}, connection_error={result.connection_error_message.strip()[:300]!r}"
        )
    return result.rows


def memory_snapshot(conn: LibpqConnection, evidence: EvidenceLog, label: str, *, required: bool) -> dict[str, int] | None:
    result = execute_record(conn, evidence, label, memory_sql())
    if not result.ok or not result.rows or len(result.rows[0]) != 4:
        if required:
            raise E4Failure(
                f"memory snapshot {label} failed: status={result.status_name}, error={result.error_message.strip()[:300]!r}"
            )
        return None
    try:
        total, count, used, free = (int(value or "0") for value in result.rows[0])
    except ValueError as exc:
        if required:
            raise E4Failure(f"memory snapshot {label} returned non-integer values: {result.rows[0]!r}") from exc
        return None
    return {"total_bytes": total, "context_count": count, "used_bytes": used, "free_bytes": free}


def activity_query(pid: int) -> str:
    return f"""
select coalesce((
  select to_jsonb(a)::text
  from (
    select state,
           backend_xid is not null as has_backend_xid,
           backend_xmin is not null as has_backend_xmin,
           xact_start is not null as has_xact_start,
           wait_event_type,
           wait_event,
           backend_type,
           query
    from pg_catalog.pg_stat_activity
    where pid = {pid}
  ) as a
), '{{}}'::text);
""".strip()


def locks_query(pid: int) -> str:
    return f"""
select coalesce(jsonb_agg(to_jsonb(l)), '[]'::jsonb)::text
from (
  select locktype, mode, granted, fastpath, count(*)::integer as count
  from pg_catalog.pg_locks
  where pid = {pid}
  group by locktype, mode, granted, fastpath
  order by locktype, mode, granted, fastpath
) as l;
""".strip()


def subxact_query(pid: int) -> str:
    return f"""
select coalesce((
  select to_jsonb(s)::text
  from (
    select sub.subxact_count, sub.subxact_overflowed
    from pg_stat_get_backend_idset() as id
    join lateral pg_stat_get_backend_subxact(id) as sub on true
    where pg_stat_get_backend_pid(id) = {pid}
  ) as s
), '{{}}'::text);
""".strip()


def observer_json(
    conn: LibpqConnection,
    evidence: EvidenceLog,
    pid: int,
    label: str,
    sql: str,
) -> Any:
    result = execute_record(conn, evidence, label, sql)
    rows = require_tuples(result, f"observer query {label}")
    text = rows[0][0]
    if not text:
        raise E4Failure(f"observer query {label} returned no JSON text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise E4Failure(f"observer query {label} did not return valid JSON: {text[:240]!r}") from exc


def observer_residue(conn: LibpqConnection, evidence: EvidenceLog, target_pid: int) -> dict[str, Any]:
    raw_activity = observer_json(conn, evidence, target_pid, "e4-observer-activity", activity_query(target_pid))
    raw_locks = observer_json(conn, evidence, target_pid, "e4-observer-locks", locks_query(target_pid))
    raw_subxact = observer_json(conn, evidence, target_pid, "e4-observer-subxact", subxact_query(target_pid))

    activity: dict[str, Any] = {"row_present": bool(raw_activity)}
    if raw_activity:
        query_text = str(raw_activity.get("query") or "")
        activity.update(
            {
                "state": raw_activity.get("state"),
                "has_backend_xid": raw_activity.get("has_backend_xid"),
                "has_backend_xmin": raw_activity.get("has_backend_xmin"),
                "has_xact_start": raw_activity.get("has_xact_start"),
                "wait_event_type": raw_activity.get("wait_event_type"),
                "wait_event": raw_activity.get("wait_event"),
                "backend_type": raw_activity.get("backend_type"),
                "query_sha256": sha256(query_text.encode("utf-8", errors="replace")).hexdigest(),
                "query_preview": compact_text(query_text, 160),
            }
        )

    locks = [
        {
            "locktype": str(row.get("locktype")),
            "mode": str(row.get("mode")),
            "granted": bool(row.get("granted")),
            "fastpath": bool(row.get("fastpath")),
            "count": int(row.get("count")),
        }
        for row in (raw_locks if isinstance(raw_locks, list) else [])
    ]
    lock_count = sum(item["count"] for item in locks)

    subxact: dict[str, Any] = {"row_present": bool(raw_subxact)}
    if raw_subxact:
        subxact.update(
            {
                "subxact_count": int(raw_subxact.get("subxact_count", -1)),
                "subxact_overflowed": bool(raw_subxact.get("subxact_overflowed")),
            }
        )

    residue = {
        "activity": activity,
        "locks": {"total_count": lock_count, "rows": locks},
        "subxact": subxact,
    }
    residue["checks"] = {
        "activity_row_present": activity["row_present"],
        "target_idle": activity.get("state") == "idle",
        "no_backend_xid": activity.get("has_backend_xid") is False,
        "no_backend_xmin": activity.get("has_backend_xmin") is False,
        "no_xact_start": activity.get("has_xact_start") is False,
        "no_locks": lock_count == 0,
        "subxact_row_present": subxact["row_present"],
        "subxact_count_zero": subxact.get("subxact_count") == 0,
        "subxact_not_overflowed": subxact.get("subxact_overflowed") is False,
    }
    residue["pass"] = all(residue["checks"].values())
    return residue


def result_evidence_digest(result: QueryResult) -> dict[str, str]:
    rows_text = json.dumps(result.rows, ensure_ascii=False, separators=(",", ":"))
    error_text = result.error_message + "\n" + result.connection_error_message
    return {
        "rows_sha256": sha256(rows_text.encode("utf-8", errors="replace")).hexdigest(),
        "error_sha256": sha256(error_text.encode("utf-8", errors="replace")).hexdigest(),
    }


def run_rounds(
    conn: LibpqConnection,
    evidence: EvidenceLog,
    round_sql: str,
    rounds: int,
    wall_timeout: float,
) -> tuple[list[dict[str, Any]], bool]:
    deadline = time.monotonic() + wall_timeout
    records: list[dict[str, Any]] = []
    budget_exhausted = False
    for index in range(1, rounds + 1):
        if time.monotonic() >= deadline:
            budget_exhausted = True
            records.append(
                {
                    "index": index,
                    "outcome": "incomplete",
                    "not_executed": True,
                    "error_preview": "E4 wall-time budget exhausted before round execution",
                }
            )
            continue

        round_result = execute_record(conn, evidence, f"e4-round-{index:06d}", round_sql)
        live_result = execute_record(conn, evidence, f"e4-liveness-{index:06d}", LIVENESS_SQL)
        live_ok = live_result.ok and live_result.rows == [["1"]]
        if not live_ok:
            outcome = "incomplete"
        elif round_result.ok:
            outcome = "ok"
        else:
            outcome = "error"
        records.append(
            {
                "index": index,
                "outcome": outcome,
                "not_executed": False,
                "round": {
                    **query_result_fields(round_result),
                    **result_evidence_digest(round_result),
                },
                "liveness": {
                    **query_result_fields(live_result),
                    **result_evidence_digest(live_result),
                    "exact_select_one": live_ok,
                },
            }
        )
    return records, budget_exhausted


def run_e4(
    *,
    round_sql_path: Path,
    rounds: int,
    tolerance_percent: float,
    script_timeout: float,
    evidence: EvidenceLog,
) -> dict[str, Any]:
    round_sql = load_round_sql(round_sql_path)
    if rounds <= 0:
        raise E4Failure("round count must be positive")

    result: dict[str, Any] = {
        "method": {
            "client": "persistent synchronous libpq connection loaded by ctypes from the scratch-copied PostgreSQL 18.4 installation",
            "libpq_file": "copied pginstall/lib/libpq.5.dylib (PostgreSQL 18.4 libpq; there is no libpq.18.dylib in this installation)",
            "memory_baseline": "second of two warm-up pg_backend_memory_contexts aggregate queries on target connection",
            "rounds": rounds,
            "liveness_query": LIVENESS_SQL,
            "residue_observer": "separate copied-libpq connection querying pg_stat_activity, pg_locks, and pg_stat_get_backend_subxact for target pid",
            "memory_tolerance_percent": tolerance_percent,
        },
        "round_sql_file": str(round_sql_path),
        "round_sql_sha256": sha256(round_sql.encode("utf-8")).hexdigest(),
    }

    with ScratchPostgres(evidence=evidence) as pg:
        assert pg.install_dir is not None
        libpq_path = pg.install_dir / "lib" / "libpq.5.dylib"
        evidence.artifact(libpq_path, role="copied-postgresql-18.4-libpq-client-library", repo_root=REPO_ROOT)
        libpq = CopiedLibpq(libpq_path)
        libpq_version = libpq.version()

        with libpq.connect(
            socket_dir=pg.socket_dir,
            port=pg.port,
            application_name="z3-e4-target",
        ) as target:
            server_version = target.server_version()
            transport = {
                "libpq_path": str(libpq_path),
                "libpq_sha256": sha256_file(libpq_path),
                "libpq_version": libpq_version,
                "server_version": server_version,
                "exact_versions_ok": libpq_version == EXPECTED_LIBPQ_VERSION and server_version == EXPECTED_LIBPQ_VERSION,
            }
            evidence.event("e4-copied-libpq-transport", **transport)
            if not transport["exact_versions_ok"]:
                raise E4Failure(
                    "copied libpq/server version mismatch: "
                    f"libpq={libpq_version}, server={server_version}, expected={EXPECTED_LIBPQ_VERSION}"
                )

            pid_result = execute_record(target, evidence, "e4-target-backend-pid", "select pg_backend_pid()::text")
            target_pid = int(require_tuples(pid_result, "target backend pid query")[0][0] or "0")
            if target_pid <= 0:
                raise E4Failure(f"target backend pid query returned invalid pid: {target_pid}")

            warmup1 = memory_snapshot(target, evidence, "e4-memory-warmup1", required=True)
            baseline = memory_snapshot(target, evidence, "e4-memory-warmup2-baseline", required=True)
            round_records, budget_exhausted = run_rounds(target, evidence, round_sql, rounds, script_timeout)

            final_live_result = execute_record(target, evidence, "e4-final-liveness", LIVENESS_SQL)
            final_liveness_ok = final_live_result.ok and final_live_result.rows == [["1"]]
            final_memory = memory_snapshot(target, evidence, "e4-memory-final", required=False)

            residue: dict[str, Any] | None = None
            residue_error: str | None = None
            try:
                with libpq.connect(
                    socket_dir=pg.socket_dir,
                    port=pg.port,
                    application_name="z3-e4-observer",
                ) as observer:
                    residue = observer_residue(observer, evidence, target_pid)
            except Exception as exc:  # noqa: BLE001 - observer failure is evidence, not a harness crash
                residue_error = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"

            warmups = [value for value in (warmup1, baseline) if value is not None]
            memory_delta: dict[str, Any] | None = None
            memory_within_tolerance = False
            if baseline is not None and final_memory is not None:
                baseline_total = baseline["total_bytes"]
                delta_bytes = final_memory["total_bytes"] - baseline_total
                delta_percent = (abs(delta_bytes) * 100.0 / baseline_total) if baseline_total else 0.0
                memory_within_tolerance = delta_percent <= tolerance_percent
                memory_delta = {
                    "delta_bytes": delta_bytes,
                    "abs_delta_percent": delta_percent,
                    "within_tolerance": memory_within_tolerance,
                }

            executed = sum(1 for item in round_records if not item.get("not_executed"))
            error_rounds = sum(1 for item in round_records if item["outcome"] == "error")
            incomplete_rounds = sum(1 for item in round_records if item["outcome"] == "incomplete")
            failed_liveness_rounds = [
                item["index"] for item in round_records if not item.get("liveness", {}).get("exact_select_one", False)
            ]

            checks = {
                "script_completed": len(round_records) == rounds and not budget_exhausted,
                "target_pid_observed": True,
                "memory_baseline_available": baseline is not None,
                "all_rounds_executed": executed == rounds,
                "per_round_liveness_all_ok": not failed_liveness_rounds,
                "final_liveness_ok": final_liveness_ok,
                "final_memory_available": final_memory is not None,
                "memory_within_tolerance": memory_within_tolerance,
                "residue_available": residue is not None,
                "residue_pass": bool(residue and residue.get("pass")),
                "exact_copied_libpq_version": bool(transport["exact_versions_ok"]),
            }
            result.update(
                {
                    "transport": transport,
                    "backend": {"target_pid": target_pid},
                    "script": {
                        "completed": checks["script_completed"],
                        "wall_time_budget_seconds": script_timeout,
                        "wall_time_budget_exhausted": budget_exhausted,
                    },
                    "memory": {
                        "warmups": warmups,
                        "baseline": baseline,
                        "final": final_memory,
                        "delta": memory_delta,
                    },
                    "rounds_executed": executed,
                    "round_outcomes": {
                        "ok": sum(1 for item in round_records if item["outcome"] == "ok"),
                        "error": error_rounds,
                        "incomplete": incomplete_rounds,
                    },
                    "rounds_detail": round_records,
                    "failed_liveness_rounds": failed_liveness_rounds,
                    "residue": residue,
                    "residue_error": residue_error,
                    "checks": checks,
                }
            )
            result["pass"] = all(checks.values())
            evidence.event(
                "e4-observation-complete",
                rounds_executed=executed,
                round_errors=error_rounds,
                incomplete_rounds=incomplete_rounds,
                failed_liveness_rounds=failed_liveness_rounds,
                memory_delta=memory_delta,
                residue_pass=bool(residue and residue.get("pass")),
                overall_pass=result["pass"],
            )
            return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round-sql-file", type=Path, default=DEFAULT_ROUND_SQL)
    parser.add_argument("--rounds", type=int, default=100)
    parser.add_argument("--tolerance-percent", type=float, default=10.0)
    parser.add_argument("--script-timeout", type=float, default=120.0)
    parser.add_argument("--evidence-output", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--label", default="selftest")
    args = parser.parse_args()

    evidence = EvidenceLog(
        "z3-e4-observation",
        repo_root=REPO_ROOT,
        metadata={
            "label": args.label,
            "round_sql_file": str(args.round_sql_file),
            "rounds": args.rounds,
            "tolerance_percent": args.tolerance_percent,
        },
    )
    try:
        result = run_e4(
            round_sql_path=args.round_sql_file,
            rounds=args.rounds,
            tolerance_percent=args.tolerance_percent,
            script_timeout=args.script_timeout,
            evidence=evidence,
        )
        evidence.data["e4"] = result
    except (E4Failure, ScratchPostgresError, ToolchainError, LibpqError, OSError) as exc:
        evidence.data["pass"] = False
        evidence.event("e4-observation-failed", error=str(exc), error_type=type(exc).__name__)
        evidence.write(args.evidence_output)
        print(f"RESULT FAIL: {exc}", file=sys.stderr)
        return 1

    evidence.data["pass"] = bool(result.get("pass"))
    evidence.write(args.evidence_output)
    if result.get("pass"):
        print("RESULT PASS")
        return 0
    failed = [name for name, ok in result.get("checks", {}).items() if not ok]
    print("RESULT FAIL: failed checks: " + ",".join(failed), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
