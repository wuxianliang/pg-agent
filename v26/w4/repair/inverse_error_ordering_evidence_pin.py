#!/usr/bin/env python3
"""Inverse-error ordering/evidence narrow pin for the authorized W4 repair.

T1-T5 are deliberately narrower than the authoritative W4 gate.  They use a
real copied scratch PostgreSQL cluster and the real Lane B/Lane C call chain,
but write only repair-test artifacts under prompt-exports/.  The script never
runs the authoritative gate, never uses network/provider IO, and never treats a
retried failed iteration as the same iteration.
"""
from __future__ import annotations

import argparse
import copy
import importlib
import json
import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any, Mapping
from unittest.mock import patch

REPAIR_DIR = Path(__file__).resolve().parent
W4_DIR = REPAIR_DIR.parent
REPO_ROOT = W4_DIR.parents[1]
sys.path.insert(0, str(W4_DIR))
sys.dont_write_bytecode = True

import run_checks  # noqa: E402
from harness.checks import W4CheckRunner, evidence_sha256_json, summarize_concurrency_facts  # noqa: E402
from harness.evidence import EvidenceLog, EvidenceWriter, sha256_file  # noqa: E402
from harness.matrix import CASE_ORDER, CASE_SPECS, count_iterations, validate_iteration_document  # noqa: E402

SCHEDULE_NAME = "inverse-error-lock-retention"
TEST_IDS = ("T1", "T2", "T3", "T4", "T5")


class NarrowAssertion(AssertionError):
    """A semantic/test assertion failed; this is exit-code-1 evidence."""


class BootstrapFailure(RuntimeError):
    """Scratch/libpq/SQL bootstrap failed; this is exit-code-2 evidence."""

    def __init__(self, message: str, *, facts: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.facts = dict(facts or {})


def utc_run_tag() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"


def default_output_dir() -> Path:
    path = REPO_ROOT / "prompt-exports" / f"v26-w4-repair-test-output-{utc_run_tag()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def json_copy_for_artifact(value: Any) -> Any:
    """Serialize runtime evidence for scratch output; str fallback is artifact-only."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_copy_for_artifact(value), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_artifact(path: Path, artifact: Mapping[str, Any]) -> None:
    write_json(path, artifact)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise NarrowAssertion(message)


def check(errors: list[str], condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


def elapsed_ms(started_ns: int) -> float:
    return round((time.monotonic_ns() - started_ns) / 1_000_000, 3)


def bootstrap_facts(runner: W4CheckRunner) -> dict[str, Any]:
    scratch = runner.runtime.scratch
    libpq = runner.runtime.libpq
    sql_install = runner.runtime.sql_install
    facts = {
        "scratch_started": scratch.get("started") is True,
        "copied_libpq_available": libpq.get("available") is True,
        "copied_libpq_version": libpq.get("version"),
        "copied_libpq_version_exact": libpq.get("version") == 180004,
        "lane_a_sql_status": sql_install.get("status"),
        "lane_a_sql_installed": sql_install.get("status") == "installed",
        "runtime_errors": list(runner.runtime.errors),
        "runtime_errors_empty": not runner.runtime.errors,
    }
    facts["ok"] = all(
        facts[key]
        for key in ("scratch_started", "copied_libpq_available", "copied_libpq_version_exact", "lane_a_sql_installed", "runtime_errors_empty")
    )
    return facts


def bootstrap_context(run_tag: str) -> dict[str, Any]:
    evidence = EvidenceLog("v26-w4-inverse-ordering-evidence-pin", repo_root=REPO_ROOT, metadata={"kind": "repair_test", "run_tag": run_tag})
    runner = W4CheckRunner(w4_dir=W4_DIR, repo_root=REPO_ROOT, run_id=f"repair-inverse-ordering-{run_tag}", evidence=evidence)
    try:
        runner.start()
        facts = bootstrap_facts(runner)
        if not facts.get("ok"):
            raise BootstrapFailure("scratch/libpq/SQL bootstrap did not reach the required state", facts=facts)
        module = importlib.import_module("harness.concurrency")
        return {"runner": runner, "module": module, "evidence": evidence, "facts": facts}
    except Exception:
        try:
            runner.close()
        except Exception:
            pass
        raise


def make_schedule_harness(ctx: Mapping[str, Any], *, iteration: int) -> Any:
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    spec = module.SCHEDULES[SCHEDULE_NAME]
    assert runner.pg is not None and runner.pg.socket_dir is not None and runner.pg.port is not None
    return module.W4ConcurrencyHarness(
        runner.libpq,
        module.HarnessEndpoint(socket_dir=runner.pg.socket_dir, port=runner.pg.port, dbname="postgres"),
        case_id=spec.case_id,
        iteration=iteration,
        schedule=SCHEDULE_NAME,
    )


def step_summary(steps: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for key, row in sorted(steps.items()):
        if isinstance(row, Mapping):
            rows.append(
                {
                    "key": key,
                    "actor": row.get("actor"),
                    "label": row.get("label"),
                    "kind": row.get("kind"),
                    "outcome": row.get("outcome"),
                    "result_ok": bool((row.get("result") or {}).get("result_ok")) if isinstance(row.get("result"), Mapping) else False,
                    "sqlstate": row.get("sqlstate"),
                    "backend_pid": row.get("backend_pid"),
                    "transaction_status_after": row.get("transaction_status_after"),
                }
            )
    return rows


def actor_close_map(result: Mapping[str, Any]) -> dict[str, Any]:
    close = result.get("actor_close")
    if isinstance(close, Mapping) and isinstance(close.get("actor_close"), Mapping):
        return dict(close["actor_close"])
    if isinstance(close, Mapping):
        return dict(close)
    return {}


def compact_actor_close(result: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, row in sorted(actor_close_map(result).items()):
        if isinstance(row, Mapping):
            out[name] = {
                "closed_cleanly": row.get("closed_cleanly"),
                "thread_alive_after_close": row.get("thread_alive_after_close"),
                "connection_closed": row.get("connection_closed"),
                "cancel_requested_before_close": row.get("cancel_requested_before_close"),
                "second_cancel": row.get("second_cancel"),
                "worker_close_error": row.get("worker_close_error"),
            }
    return out


def compact_sample(sample: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(sample, Mapping):
        return None
    return {
        "sample_index": sample.get("sample_index"),
        "monotonic_ns": sample.get("monotonic_ns"),
        "status": sample.get("status"),
        "duration_ms": sample.get("duration_ms"),
        "backend_keys": sorted((sample.get("backends") or {}).keys()) if isinstance(sample.get("backends"), Mapping) else [],
        "watch_row_count": len((sample.get("watch_rows") or {}).get("rows") or []) if isinstance(sample.get("watch_rows"), Mapping) else 0,
        "sha256": evidence_sha256_json(sample),
    }


def barrier_result_projection(result: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(result, Mapping):
        return {"status": "missing", "reason": "barrier helper did not return an object"}
    return {
        "status": result.get("status"),
        "termination_reason": result.get("termination_reason"),
        "barrier": result.get("barrier"),
        "sample_count": len(result.get("samples") or []),
        "sample_indexes": [sample.get("sample_index") for sample in (result.get("samples") or []) if isinstance(sample, Mapping)],
        "next_sample_index": result.get("next_sample_index"),
        "missing": result.get("missing"),
    }


def wait_for_post_release_mirror_state(
    sampler: Any,
    *,
    b_pid: int,
    p_pid: int,
    targets: list[Any],
    deadline: Any,
) -> dict[str, Any]:
    """Poll the real observer after A release: B must remain exactly behind P while P is idle-in-transaction."""
    samples: list[dict[str, Any]] = []
    while not deadline.expired():
        sample = sampler.snapshot(pids=[b_pid, p_pid], targets=targets, sample_index=len(samples))
        samples.append(sample)
        b_backend = (sample.get("backends") or {}).get(str(b_pid), {}) if isinstance(sample.get("backends"), Mapping) else {}
        p_backend = (sample.get("backends") or {}).get(str(p_pid), {}) if isinstance(sample.get("backends"), Mapping) else {}
        b_blocking = b_backend.get("blocking_pids") if isinstance(b_backend, Mapping) else None
        p_row = (p_backend.get("activity") or {}).get("row") if isinstance(p_backend.get("activity"), Mapping) else {}
        p_state = p_row.get("state") if isinstance(p_row, Mapping) else None
        if b_blocking == [p_pid] and p_state == "idle in transaction":
            return {
                "status": "observed",
                "b_blocking_pids": b_blocking,
                "p_state": p_state,
                "sample_count": len(samples),
                "observed_sample": sample,
                "samples": samples,
            }
        deadline.sleep_interval(sampler.sample_interval_ms / 1000.0)
    return {
        "status": "missing",
        "reason": "post-release mirrored blocking/idle-in-transaction state was not observed before deadline",
        "sample_count": len(samples),
        "last_sample": samples[-1] if samples else None,
        "samples": samples,
    }


def run_t1(ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Forced mirrored P-first reproduction on the real scratch lock graph."""
    started_ns = time.monotonic_ns()
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    record: dict[str, Any] = {"ok": False, "errors": [], "evidence": {}, "key_counts": {}}
    harness = make_schedule_harness(ctx, iteration=101)
    close_report: dict[str, Any] | None = None
    released_through_schedule = False
    try:
        runner._reset_schedule_database(harness, schedule=SCHEDULE_NAME, iteration=101)
        a = harness.make_actor("A", role=module.ROLE_OWNER)
        b = harness.make_actor("B", role=module.ROLE_OWNER)
        probe = harness.make_actor("P", role=module.ROLE_FIXTURE)
        run = module.ScheduleRun(SCHEDULE_NAME, harness)
        sampler = run.sampler()
        fiber_id = "f-t1-mirrored-p-first"
        episode_id = "e-t1-mirrored-p-first"
        target_key = "ta-t1-mirrored-p-first"
        identity, targets = module._consume_setup_identity(run, a, sampler, fiber_id=fiber_id, episode_id=episode_id, target_key=target_key)
        authority_target = next((target for target in targets if target.kind == "authority"), None)
        require(authority_target is not None, "authority TargetSpec absent from consume setup")

        delay = harness.timing.postfailure_precommit_delay_ms
        a_call = module._consume_call(fiber_id, episode_id, identity, force_local_error=True, prewrite_delay_ms=0, postfailure_delay_ms=delay)
        b_call = module._consume_call(fiber_id, episode_id, identity, force_local_error=False, prewrite_delay_ms=0, postfailure_delay_ms=0)
        probe_call = module.probe_lock(row_kind="authority", lock_mode="update")

        run.begin(a, "A-begin")
        a.call("A-consume", a_call)
        a_record, _a_json = run.finish(a, "A-consume")
        require(bool((a_record.result or {}).get("result_ok")), "A forced-error consume did not return a successful SQL result")
        require(a_record.transaction_status_after == "PQTRANS_INTRANS", "A forced-error consume did not return inside an open transaction")
        snapshot = sampler.snapshot(pids=[module._pid(a)], targets=targets)
        a_xid = module._backend_xid(snapshot, module._pid(a))
        initial_coordinate_facts = module._sample_authority_coordinate(snapshot)
        require(bool(a_xid), "A backend xid missing before mirrored barrier")
        require(initial_coordinate_facts.get("status") == "observed", "authority coordinate missing before mirrored barrier")

        edge_deadline = run.deadline(harness.timing.edge_timeout_s)
        run.begin(probe, "P-begin")
        p_dispatched_ns = run.dispatch_waiter(probe, "P-authority-probe", probe_call)
        first = module._wait_for_inverse_first_authority_barrier(
            sampler,
            waiter_pid=module._pid(probe),
            holder_pid=module._pid(a),
            a_xid=a_xid,
            authority_target=authority_target,
            deadline=edge_deadline,
            phase_provider=module._phase_provider(run),
            sample_index_start=0,
        )
        record["evidence"]["mirrored_first_barrier"] = barrier_result_projection(first)
        require(first.get("status") == "observed", "mirrored first-waiter barrier (P behind A) did not form; A was not released")
        first_barrier_ns = ((first.get("barrier") or {}).get("monotonic_ns") if isinstance(first.get("barrier"), Mapping) else None)
        require(isinstance(first_barrier_ns, int) and first_barrier_ns > p_dispatched_ns, "mirrored P barrier did not postdate P dispatch")

        run.begin(b, "B-begin")
        b_dispatched_ns = run.dispatch_waiter(b, "B-consume", b_call)
        second = module._wait_for_inverse_second_authority_barrier(
            sampler,
            first_pid=module._pid(probe),
            second_pid=module._pid(b),
            authority_target=authority_target,
            deadline=edge_deadline,
            phase_provider=module._phase_provider(run),
            sample_index_start=int(first.get("next_sample_index") or 0),
        )
        record["evidence"]["mirrored_second_barrier"] = barrier_result_projection(second)
        require(second.get("status") == "observed", "mirrored second-waiter barrier (B behind P) did not form; A was not released")
        second_barrier_ns = ((second.get("barrier") or {}).get("monotonic_ns") if isinstance(second.get("barrier"), Mapping) else None)
        require(isinstance(second_barrier_ns, int) and second_barrier_ns > b_dispatched_ns, "mirrored B-behind-P barrier did not postdate B dispatch")

        a_release = run.release(a, "A-release", "rollback")
        released_through_schedule = True
        probe_record, _probe_json = run.finish(probe, "P-authority-probe")
        post = wait_for_post_release_mirror_state(
            sampler,
            b_pid=module._pid(b),
            p_pid=module._pid(probe),
            targets=targets,
            deadline=run.deadline(harness.timing.edge_timeout_s),
        )
        record["evidence"]["post_release"] = {
            "status": post.get("status"),
            "reason": post.get("reason"),
            "b_blocking_pids": post.get("b_blocking_pids"),
            "p_state": post.get("p_state"),
            "sample_count": post.get("sample_count"),
            "observed_sample": compact_sample(post.get("observed_sample")),
            "last_sample": compact_sample(post.get("last_sample")),
        }
        require(post.get("status") == "observed", "after A release, pg_blocking_pids(B)==[P] and P idle-in-transaction were not both observed")

        run.rollback(probe, "P-rollback")
        b_record, _b_json = run.finish(b, "B-consume")
        run.commit(b, "B-commit")
        record["evidence"]["b_completion"] = {
            "finished": b_record.finished_monotonic_ns is not None,
            "outcome": b_record.outcome(),
            "transaction_status_after": b_record.transaction_status_after,
            "result_ok": bool((b_record.result or {}).get("result_ok")),
        }
        record["evidence"]["release"] = {
            "release_used": "rollback",
            "submitted_monotonic_ns": a_release.submitted_monotonic_ns,
            "finished_monotonic_ns": a_release.finished_monotonic_ns,
            "probe_finished_after_release": (probe_record.finished_monotonic_ns or 0) >= (a_release.submitted_monotonic_ns or 0),
        }
        record["evidence"]["step_summary"] = step_summary(run.steps)
        record["key_counts"] = {
            "first_barrier_sample_count": len(first.get("samples") or []),
            "second_barrier_sample_count": len(second.get("samples") or []),
            "post_release_sample_count": int(post.get("sample_count") or 0),
            "step_count": len(run.steps),
        }
    except NarrowAssertion as exc:
        record["errors"].append(str(exc))
    finally:
        try:
            close_report = harness.close()
        except Exception as exc:  # noqa: BLE001 - close failure is test infrastructure evidence
            close_report = {"close_error": f"{type(exc).__name__}: {exc}"}
        record["evidence"]["close"] = json_copy_for_artifact(close_report)
        record["evidence"]["a_release_step_present"] = "A.A-release" in getattr(locals().get("run", object()), "steps", {}) if "run" in locals() else False
        record["evidence"]["released_through_schedule"] = released_through_schedule

    actor_rows = (close_report or {}).get("actor_close", {}) if isinstance(close_report, Mapping) else {}
    close_ok = bool(actor_rows) and all(isinstance(row, Mapping) and row.get("thread_alive_after_close") is False and row.get("worker_close_error") in (None, "") for row in actor_rows.values())
    check(record["errors"], close_ok, "manual T1 actors did not all close without worker errors")
    record["duration_ms"] = elapsed_ms(started_ns)
    record["ok"] = not record["errors"]
    return record


def synthetic_inverse_sample(
    *,
    coordinate: Mapping[str, Any] | None = None,
    a_pid: int = 7101,
    b_pid: int = 7102,
    p_pid: int = 7103,
    a_xid: str = "99177",
    first_ready: bool = True,
    second_ready: bool = True,
    tuple_coordinate_shift: bool = False,
    xid_value: str | None = None,
    xid_granted: bool = False,
) -> dict[str, Any]:
    """Small synthetic sample in exactly the predicate access shape; never live PostgreSQL evidence."""
    base = {"relation_oid": "424242", "page": "17", "tuple": "3", "ctid": "(17,3)", "label": "authority:authority_scope=w4-spike-cordis"}
    if coordinate:
        base.update({key: str(value) for key, value in coordinate.items() if key in {"relation_oid", "page", "tuple", "ctid"}})
    shifted = dict(base)
    if tuple_coordinate_shift:
        shifted["tuple"] = str(int(base["tuple"]) + 1)
        shifted["page"] = base["page"]
    xid = str(a_xid if xid_value is None else xid_value)

    b_locks: list[dict[str, Any]] = []
    if first_ready or second_ready:
        b_locks.append(
            {
                "locktype": "tuple",
                "mode": "AccessExclusiveLock",
                "granted": True,
                "relation_oid": shifted["relation_oid"] if tuple_coordinate_shift else base["relation_oid"],
                "page": shifted["page"] if tuple_coordinate_shift else base["page"],
                "tuple": shifted["tuple"] if tuple_coordinate_shift else base["tuple"],
            }
        )
    if first_ready:
        b_locks.append({"locktype": "transactionid", "mode": "ShareLock", "granted": bool(xid_granted), "transactionid": xid})
    p_locks: list[dict[str, Any]] = []
    if second_ready:
        p_locks.append(
            {
                "locktype": "tuple",
                "mode": "AccessExclusiveLock",
                "granted": False,
                "relation_oid": base["relation_oid"],
                "page": base["page"],
                "tuple": base["tuple"],
            }
        )
    return {
        "status": "observed",
        "sample_index": 0,
        "monotonic_ns": 1,
        "backends": {
            str(a_pid): {"pid": a_pid, "blocking_pids": [], "activity": {"status": "observed", "row": {"state": "idle in transaction"}}, "locks": {"status": "observed", "rows": []}},
            str(b_pid): {
                "pid": b_pid,
                "blocking_pids": [a_pid] if first_ready else [],
                "activity": {"status": "observed", "row": {"state": "active"}},
                "locks": {"status": "observed", "rows": b_locks},
            },
            str(p_pid): {
                "pid": p_pid,
                "blocking_pids": [b_pid] if second_ready else [],
                "activity": {"status": "observed", "row": {"state": "active"}},
                "locks": {"status": "observed", "rows": p_locks},
            },
        },
        "watch_rows": {"status": "observed", "rows": [{"kind": "authority", "label": base["label"], "relation_oid": base["relation_oid"], "ctid": base["ctid"], "xmin": "1", "xmax": "2"}]},
    }


def predicate_projection(facts: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "status",
        "missing_reason",
        "satisfied",
        "coordinate_matches_watch_row",
        "granted_tuple_lock_on_authority",
        "ungranted_xid_share_lock",
        "blocking_pids_include_holder",
        "first_holds_granted_tuple_lock",
        "second_has_ungranted_tuple_lock",
        "second_blocking_pids_exact_first",
    )
    return {key: copy.deepcopy(facts.get(key)) for key in keys if key in facts}


class UnsatisfiedFakeSampler:
    sample_interval_ms = 1

    def __init__(self, sample: Mapping[str, Any]) -> None:
        self.sample = copy.deepcopy(sample)

    def sample_once(self, **_kwargs: Any) -> dict[str, Any]:
        sample = copy.deepcopy(self.sample)
        sample["sample_index"] = int(_kwargs.get("sample_index") or 0)
        sample["monotonic_ns"] = time.monotonic_ns()
        return sample


def controlled_first_barrier_replacement(module: Any, *, fail_on_call: int = 1, deterministic: bool = False) -> tuple[Any, Any, dict[str, int]]:
    """Controlled helper failure injection; the artifact explicitly never calls this a real inversion."""
    original = module._wait_for_inverse_first_authority_barrier
    state = {"calls": 0}

    def replacement(sampler: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        state["calls"] += 1
        if state["calls"] < int(fail_on_call):
            return original(sampler, *args, **kwargs)
        if deterministic:
            raise module.ScheduleFailure("controlled deterministic narrow-test failure inside first authority barrier", controlled_narrow_test=True)
        waiter_pid = kwargs.get("waiter_pid")
        holder_pid = kwargs.get("holder_pid")
        authority_target = kwargs.get("authority_target")
        phase_provider = kwargs.get("phase_provider")
        deadline = kwargs.get("deadline")
        sample_index_start = int(kwargs.get("sample_index_start") or 0)
        try:
            sample = sampler.sample_once(
                waiter_pids=[int(waiter_pid)],
                holder_pids=[int(holder_pid)],
                target=authority_target,
                sample_index=sample_index_start,
                phase_provider=phase_provider,
            )
        except Exception as exc:  # noqa: BLE001
            sample = module._missing_sample(sample_index_start, exc)
        remaining = deadline.remaining() if deadline is not None and hasattr(deadline, "remaining") else None
        return {
            "status": "missing",
            "termination_reason": "deadline_exceeded",
            "barrier": None,
            "samples": [sample],
            "next_sample_index": sample_index_start + 1,
            "missing": {
                "reason": "controlled narrow-test injected first-barrier deadline/ordering failure; not a measured PostgreSQL inversion",
                "controlled_injection": True,
                "actual_deadline_remaining_s": remaining,
                "last_reason": "injected controlled helper failure",
            },
        }

    return original, replacement, state


def run_t2(ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Synthetic rejection cases plus one real schedule infrastructure exception path."""
    started_ns = time.monotonic_ns()
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    record: dict[str, Any] = {"ok": False, "errors": [], "cases": {}, "key_counts": {}}
    errors: list[str] = record["errors"]
    a_pid, b_pid, p_pid, a_xid = 7101, 7102, 7103, "99177"
    coordinate = {"relation_oid": "424242", "page": "17", "tuple": "3", "ctid": "(17,3)"}

    baseline = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid)
    first_base = module._inverse_first_waiter_facts(baseline, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    second_base = module._inverse_second_waiter_facts(baseline, coordinate=coordinate, first_pid=b_pid, second_pid=p_pid)
    record["cases"]["baseline_control"] = {"first": predicate_projection(first_base), "second": predicate_projection(second_base)}
    check(errors, first_base.get("satisfied") is True, "synthetic baseline first predicate unexpectedly unsatisfied")
    check(errors, second_base.get("satisfied") is True, "synthetic baseline second predicate unexpectedly unsatisfied")

    wrong_coordinate_sample = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid, tuple_coordinate_shift=True)
    wrong_first = module._inverse_first_waiter_facts(wrong_coordinate_sample, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    wrong_second = module._inverse_second_waiter_facts(wrong_coordinate_sample, coordinate=coordinate, first_pid=b_pid, second_pid=p_pid)
    wrong_expected = dict(coordinate)
    wrong_expected["tuple"] = "4"
    wrong_expected_first = module._inverse_first_waiter_facts(baseline, coordinate=wrong_expected, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    record["cases"]["wrong_coordinate"] = {
        "shifted_lock_first": predicate_projection(wrong_first),
        "shifted_lock_second": predicate_projection(wrong_second),
        "wrong_expected_coordinate_first": predicate_projection(wrong_expected_first),
    }
    check(errors, wrong_first.get("satisfied") is not True and wrong_first.get("granted_tuple_lock_on_authority") is not True, "wrong tuple coordinate did not reject first predicate")
    check(errors, wrong_second.get("satisfied") is not True and wrong_second.get("first_holds_granted_tuple_lock") is not True, "wrong tuple coordinate did not reject second predicate")
    check(errors, wrong_expected_first.get("satisfied") is not True and wrong_expected_first.get("coordinate_matches_watch_row") is not True, "wrong expected coordinate did not reject watch-row matching")

    wrong_xid_sample = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid, xid_value="999999")
    wrong_xid = module._inverse_first_waiter_facts(wrong_xid_sample, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    granted_xid_sample = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid, xid_granted=True)
    granted_xid = module._inverse_first_waiter_facts(granted_xid_sample, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    record["cases"]["wrong_xid_or_granted_state"] = {"wrong_xid": predicate_projection(wrong_xid), "granted_xid": predicate_projection(granted_xid)}
    check(errors, wrong_xid.get("satisfied") is not True and wrong_xid.get("ungranted_xid_share_lock") is not True, "wrong xid did not reject first predicate")
    check(errors, granted_xid.get("satisfied") is not True and granted_xid.get("ungranted_xid_share_lock") is not True, "granted xid lock did not reject first predicate")

    sample_first_only = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid, first_ready=True, second_ready=False)
    sample_second_only = synthetic_inverse_sample(a_pid=a_pid, b_pid=b_pid, p_pid=p_pid, a_xid=a_xid, first_ready=False, second_ready=True)
    stitched_window = {"samples": [sample_first_only, sample_second_only]}
    first_only_facts = module._inverse_first_waiter_facts(sample_first_only, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
    second_only_facts = module._inverse_second_waiter_facts(sample_second_only, coordinate=coordinate, first_pid=b_pid, second_pid=p_pid)
    stitched_atomic = module._window_has_atomic_inverse_edges(stitched_window, coordinate=coordinate, first_pid=b_pid, second_pid=p_pid, holder_pid=a_pid, a_xid=a_xid)
    record["cases"]["cross_sample_stitched"] = {
        "sample1_first_satisfied": first_only_facts.get("satisfied"),
        "sample2_second_satisfied": second_only_facts.get("satisfied"),
        "window_atomic_inverse_edges": stitched_atomic,
    }
    check(errors, first_only_facts.get("satisfied") is True, "cross-sample control sample1 did not satisfy first predicate")
    check(errors, second_only_facts.get("satisfied") is True, "cross-sample control sample2 did not satisfy second predicate")
    check(errors, stitched_atomic is False, "cross-sample stitched edges were incorrectly accepted as atomic ordering evidence")

    fake = UnsatisfiedFakeSampler(wrong_coordinate_sample)
    first_deadline = module.MonotonicDeadline(0.03)
    first_timeout = module._wait_for_inverse_first_authority_barrier(
        fake,
        waiter_pid=b_pid,
        holder_pid=a_pid,
        a_xid=a_xid,
        authority_target=module.TargetSpec("authority"),
        deadline=first_deadline,
        phase_provider=None,
        sample_index_start=0,
    )
    second_deadline = module.MonotonicDeadline(0.03)
    second_timeout = module._wait_for_inverse_second_authority_barrier(
        fake,
        first_pid=b_pid,
        second_pid=p_pid,
        authority_target=module.TargetSpec("authority"),
        deadline=second_deadline,
        phase_provider=None,
        sample_index_start=0,
    )
    record["cases"]["deadline_expiry"] = {"first": barrier_result_projection(first_timeout), "second": barrier_result_projection(second_timeout)}
    check(errors, first_timeout.get("status") == "missing" and first_timeout.get("termination_reason") == "deadline_exceeded", "first helper did not reject by deadline expiry")
    check(errors, second_timeout.get("status") == "missing" and second_timeout.get("termination_reason") == "deadline_exceeded", "second helper did not reject by deadline expiry")

    harness = make_schedule_harness(ctx, iteration=201)
    runner._reset_schedule_database(harness, schedule=SCHEDULE_NAME, iteration=201)
    original, replacement, patch_state = controlled_first_barrier_replacement(module, fail_on_call=1)
    try:
        with patch.object(module, "_wait_for_inverse_first_authority_barrier", replacement):
            real_result = module.run_schedule(
                SCHEDULE_NAME,
                harness,
                release="rollback",
                fiber_id="f-t2-controlled-infra",
                episode_id="e-t2-controlled-infra",
            )
    finally:
        del original  # patch.object restores the original; the name only documents provenance here
    steps = real_result.get("steps") if isinstance(real_result.get("steps"), Mapping) else {}
    timeline = real_result.get("timeline") if isinstance(real_result.get("timeline"), list) else []
    failure = real_result.get("failure") if isinstance(real_result.get("failure"), Mapping) else {}
    diagnostic = real_result.get("failure_diagnostic") if isinstance(real_result.get("failure_diagnostic"), Mapping) else {}
    ordering = diagnostic.get("authority_ordering") if isinstance(diagnostic.get("authority_ordering"), Mapping) else {}
    a_release_step_present = "A.A-release" in steps
    first_barrier_event_index = next(
        (index for index, event in enumerate(timeline) if isinstance(event, Mapping) and event.get("kind") == "inverse_first_authority_barrier"),
        None,
    )
    a_release_event_present = any(
        isinstance(event, Mapping)
        and event.get("kind") == "release"
        and event.get("actor") == "A"
        and (first_barrier_event_index is None or index > first_barrier_event_index)
        for index, event in enumerate(timeline)
    )
    actor_reports = diagnostic.get("actor_reports") if isinstance(diagnostic.get("actor_reports"), Mapping) else {}
    observer_snapshot = diagnostic.get("observer_snapshot") if isinstance(diagnostic.get("observer_snapshot"), Mapping) else {}
    record["cases"]["real_schedule_exception_path"] = {
        "controlled_injection_meaning": "monkeypatched helper rejection exercises the real schedule exception/evidence path; it is not a measured PostgreSQL inversion",
        "helper_calls": patch_state["calls"],
        "attempt_kind": real_result.get("attempt_kind"),
        "status": real_result.get("status"),
        "failure_kind": failure.get("kind"),
        "failure_reason": failure.get("reason"),
        "stage": diagnostic.get("stage"),
        "a_release_step_present": a_release_step_present,
        "a_release_event_present": a_release_event_present,
        "failure_diagnostic_present": bool(diagnostic),
        "capture_status": (diagnostic.get("capture") or {}).get("status") if isinstance(diagnostic.get("capture"), Mapping) else None,
        "observer_snapshot_status": observer_snapshot.get("status"),
        "observer_snapshot_or_missing_present": bool(observer_snapshot),
        "actor_report_names": sorted(actor_reports),
        "non_missing_actor_reports": sorted(name for name, row in actor_reports.items() if isinstance(row, Mapping) and row.get("status") != "missing"),
        "authority_ordering_sample_count": len(ordering.get("samples") or []),
        "window_sample_count": len(((diagnostic.get("window") or {}).get("samples") or [])) if isinstance(diagnostic.get("window"), Mapping) else 0,
        "actor_close": compact_actor_close(real_result),
        "step_summary": step_summary(steps),
    }
    check(errors, not a_release_step_present, "controlled rejection path unexpectedly contains A.A-release step")
    check(errors, not a_release_event_present, "controlled rejection path unexpectedly contains an A release timeline event")
    check(errors, real_result.get("attempt_kind") == "infrastructure_error", "controlled rejection path was not classified as infrastructure_error")
    check(errors, failure.get("kind") == "infrastructure", "controlled rejection path failure.kind was not infrastructure")
    check(errors, bool(diagnostic), "controlled rejection path lacks failure_diagnostic")
    check(errors, bool(observer_snapshot), "failure_diagnostic lacks observer snapshot or structured snapshot-missing evidence")
    check(errors, any(isinstance(row, Mapping) and row.get("status") != "missing" for row in actor_reports.values()), "failure_diagnostic lacks non-missing actor reports")
    check(errors, "samples" in ordering, "failure_diagnostic authority_ordering lacks samples key")

    record["key_counts"] = {
        "synthetic_case_count": 4,
        "first_timeout_sample_count": len(first_timeout.get("samples") or []),
        "second_timeout_sample_count": len(second_timeout.get("samples") or []),
        "real_path_ordering_sample_count": len(ordering.get("samples") or []),
    }
    record["duration_ms"] = elapsed_ms(started_ns)
    record["ok"] = not errors
    return record


def result_step_pid(result: Mapping[str, Any], key: str) -> int | None:
    steps = result.get("steps") if isinstance(result.get("steps"), Mapping) else {}
    row = steps.get(key)
    if not isinstance(row, Mapping):
        return None
    try:
        return int(row.get("backend_pid"))
    except (TypeError, ValueError):
        return None


def validate_inverse_success_result(result: Mapping[str, Any], *, release: str, module: Any) -> dict[str, Any]:
    """Re-run persisted ordering predicates and semantic branch assertions for one valid result."""
    errors: list[str] = []
    ordering = result.get("authority_ordering") if isinstance(result.get("authority_ordering"), Mapping) else {}
    evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
    window_summary = result.get("window") if isinstance(result.get("window"), Mapping) else {}
    ordering_samples = ordering.get("samples") if isinstance(ordering.get("samples"), list) else []
    pg_samples = result.get("pg_locks_samples") if isinstance(result.get("pg_locks_samples"), list) else []

    for key in ("b_before_p", "p_waits_behind_b", "b_edge_before_p_dispatch", "p_edge_before_a_release", "sample_index_strictly_increasing"):
        check(errors, ordering.get(key) is True, f"authority_ordering.{key} is not true")
    check(errors, ordering.get("status") == "observed", "authority_ordering.status is not observed")
    check(errors, window_summary.get("all_required_edges_seen") is True, "window.all_required_edges_seen is not true")
    check(errors, result.get("attempt_kind") == "valid" and result.get("failure") is None, "result is not a clean valid envelope")

    a_pid = result_step_pid(result, "A.A-consume")
    b_pid = result_step_pid(result, "B.B-consume")
    p_pid = result_step_pid(result, "P.P-authority-probe")
    a_xid = evaluation.get("a_xid")
    if a_pid is None or b_pid is None or p_pid is None:
        errors.append("A/B/P backend pid missing from persisted steps")
    coordinate = ((ordering.get("b_barrier") or {}).get("coordinate") if isinstance(ordering.get("b_barrier"), Mapping) else None)
    if coordinate is None:
        errors.append("authority_ordering.b_barrier.coordinate missing")

    b_barrier_index = ((ordering.get("b_barrier") or {}).get("sample_index") if isinstance(ordering.get("b_barrier"), Mapping) else None)
    p_barrier_index = ((ordering.get("p_barrier") or {}).get("sample_index") if isinstance(ordering.get("p_barrier"), Mapping) else None)
    b_sample = next((sample for sample in ordering_samples if isinstance(sample, Mapping) and sample.get("sample_index") == b_barrier_index), None)
    p_sample = next((sample for sample in ordering_samples if isinstance(sample, Mapping) and sample.get("sample_index") == p_barrier_index), None)
    first_facts: dict[str, Any] = {}
    second_facts: dict[str, Any] = {}
    atomic_window = False
    if b_sample is None:
        errors.append("persisted authority_ordering.samples lacks the B barrier sample")
    if p_sample is None:
        errors.append("persisted authority_ordering.samples lacks the P barrier sample")
    if b_sample is not None and p_sample is not None and a_pid is not None and b_pid is not None and p_pid is not None:
        first_facts = module._inverse_first_waiter_facts(b_sample, coordinate=coordinate, waiter_pid=b_pid, holder_pid=a_pid, a_xid=a_xid)
        second_facts = module._inverse_second_waiter_facts(p_sample, coordinate=coordinate, first_pid=b_pid, second_pid=p_pid)
        check(errors, first_facts.get("satisfied") is True, "re-run first-waiter predicate on persisted B barrier sample is unsatisfied")
        check(errors, second_facts.get("satisfied") is True, "re-run second-waiter predicate on persisted P barrier sample is unsatisfied")
        atomic_window = module._window_has_atomic_inverse_edges(
            {**window_summary, "samples": pg_samples},
            coordinate=coordinate,
            first_pid=b_pid,
            second_pid=p_pid,
            holder_pid=a_pid,
            a_xid=a_xid,
        )
        check(errors, atomic_window is True, "persisted Lane C window lacks one atomic sample satisfying both inverse edges")

    semantic_keys: list[str]
    if release == "commit":
        semantic_keys = ["commit_b_blocked_inverse_failed", "commit_inverse_failed_persisted"]
        check(errors, evaluation.get("b_outcome") == "BLOCKED_INVERSE_FAILED", "COMMIT branch B outcome is not BLOCKED_INVERSE_FAILED")
    else:
        semantic_keys = ["rollback_inverse_failed_vanished", "rollback_b_consumed_exactly_once"]
        check(errors, evaluation.get("b_outcome") == "CONSUMED", "ROLLBACK branch B outcome is not CONSUMED")
    for key in semantic_keys:
        check(errors, evaluation.get(key) is True, f"evaluation.{key} is not true")

    recheck = {
        "first": predicate_projection(first_facts),
        "second": predicate_projection(second_facts),
        "atomic_window": atomic_window,
    }
    return {
        "ok": not errors,
        "errors": errors,
        "iteration": result.get("iteration"),
        "release": release,
        "result_sha256": evidence_sha256_json(result),
        "pids": {"A": a_pid, "B": b_pid, "P": p_pid},
        "a_xid": a_xid,
        "ordering": {
            "status": ordering.get("status"),
            "b_before_p": ordering.get("b_before_p"),
            "p_waits_behind_b": ordering.get("p_waits_behind_b"),
            "b_edge_before_p_dispatch": ordering.get("b_edge_before_p_dispatch"),
            "p_edge_before_a_release": ordering.get("p_edge_before_a_release"),
            "sample_count": len(ordering_samples),
            "b_barrier_sample_index": b_barrier_index,
            "p_barrier_sample_index": p_barrier_index,
            "b_barrier_sample_sha256": evidence_sha256_json(b_sample) if isinstance(b_sample, Mapping) else None,
            "p_barrier_sample_sha256": evidence_sha256_json(p_sample) if isinstance(p_sample, Mapping) else None,
        },
        "window": {
            "all_required_edges_seen": window_summary.get("all_required_edges_seen"),
            "termination_reason": window_summary.get("termination_reason"),
            "sample_count": len(pg_samples),
        },
        "predicate_recheck": recheck,
        "semantic": {
            "b_outcome": evaluation.get("b_outcome"),
            "required_keys": {key: evaluation.get(key) for key in semantic_keys},
        },
        "_barrier_samples": {"b": b_sample, "p": p_sample},
    }


def compact_series(series: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "complete": series.get("complete"),
        "valid_count": series.get("valid_count"),
        "invalid_timing_count": series.get("invalid_timing_count"),
        "infrastructure_error_count": series.get("infrastructure_error_count"),
        "stopped_on": series.get("stopped_on"),
        "result_iterations": [item.get("iteration") for item in series.get("results", []) if isinstance(item, Mapping)],
        "invalid_iterations": [item.get("iteration") for item in series.get("invalid_timing_results", []) if isinstance(item, Mapping)],
        "infrastructure_iterations": [item.get("iteration") for item in series.get("infrastructure_errors", []) if isinstance(item, Mapping)],
    }


def run_t3(ctx: Mapping[str, Any], *, commit_iterations: int, rollback_iterations: int, output_dir: Path) -> dict[str, Any]:
    """Real queue-order regression: COMMIT N + ROLLBACK N through Lane C's real invocation chain."""
    started_ns = time.monotonic_ns()
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    record: dict[str, Any] = {"ok": False, "errors": [], "releases": {}, "key_counts": {}, "barrier_samples_path": None}
    errors: list[str] = record["errors"]
    sample_rows: list[dict[str, Any]] = []
    totals = {"commit": commit_iterations, "rollback": rollback_iterations}
    total_valid = 0
    total_validated = 0

    for release, expected_count in (("commit", commit_iterations), ("rollback", rollback_iterations)):
        series = runner._run_simple_schedule_series(module, name=SCHEDULE_NAME, release=release, target_count=expected_count)
        series_info = compact_series(series)
        validations: list[dict[str, Any]] = []
        series_errors: list[str] = []
        check(series_errors, series.get("valid_count") == expected_count, f"{release}: valid_count {series.get('valid_count')} != {expected_count}")
        check(series_errors, series.get("invalid_timing_count") == 0, f"{release}: invalid_timing_count is not zero")
        check(series_errors, series.get("infrastructure_error_count") == 0, f"{release}: infrastructure_error_count is not zero")
        check(series_errors, series.get("complete") is True, f"{release}: series is incomplete")
        check(series_errors, series_info["result_iterations"] == list(range(expected_count)), f"{release}: valid iterations are not exactly 0..{expected_count - 1}; no retry substitution is allowed")
        for result in series.get("results", []):
            validation = validate_inverse_success_result(result, release=release, module=module)
            barrier_samples = validation.pop("_barrier_samples", {})
            validations.append(validation)
            total_validated += 1
            sample_rows.append(
                {
                    "release": release,
                    "iteration": validation.get("iteration"),
                    "result_sha256": validation.get("result_sha256"),
                    "b_barrier_sample": barrier_samples.get("b"),
                    "p_barrier_sample": barrier_samples.get("p"),
                }
            )
            if not validation.get("ok"):
                series_errors.extend(f"{release} iteration {validation.get('iteration')}: {message}" for message in validation.get("errors", []))
        total_valid += int(series.get("valid_count") or 0)
        record["releases"][release] = {
            "series": series_info,
            "expected_count": expected_count,
            "validations": validations,
            "errors": series_errors,
            "infrastructure_error_summaries": [
                {
                    "iteration": item.get("iteration"),
                    "failure": item.get("failure"),
                    "attempt_kind": item.get("attempt_kind"),
                    "status": item.get("status"),
                }
                for item in series.get("infrastructure_errors", [])
                if isinstance(item, Mapping)
            ],
        }
        errors.extend(series_errors)

    samples_path = output_dir / "t3-authority-barrier-samples.json"
    write_json(samples_path, {"schema_version": "v26-w4-inverse-ordering-t3-barrier-samples-v1", "rows": sample_rows})
    record["barrier_samples_path"] = str(samples_path)
    record["barrier_samples_sha256"] = sha256_file(samples_path)
    record["key_counts"] = {
        "commit_expected": totals["commit"],
        "rollback_expected": totals["rollback"],
        "total_expected": totals["commit"] + totals["rollback"],
        "total_valid_results": total_valid,
        "total_validated_results": total_validated,
        "persisted_barrier_sample_rows": len(sample_rows),
    }
    record["duration_ms"] = elapsed_ms(started_ns)
    record["ok"] = not errors
    return record


def document_lane_value(document: Mapping[str, Any], key: str) -> Any:
    """Read flattened lane fields first, while tolerating the older extra.* shape."""
    if key in document:
        return document.get(key)
    extra = document.get("extra")
    if isinstance(extra, Mapping):
        return extra.get(key)
    return None


def document_lane_result(document: Mapping[str, Any]) -> dict[str, Any]:
    value = document_lane_value(document, "lane_b_result")
    return dict(value) if isinstance(value, Mapping) else {}


def find_document_by_digest(documents: list[dict[str, Any]], digest: str) -> dict[str, Any] | None:
    for document in documents:
        if document_lane_value(document, "lane_b_result_sha256") == digest:
            return document
    return None


def close_evidence_ok(result: Mapping[str, Any]) -> tuple[bool, dict[str, Any]]:
    rows = actor_close_map(result)
    details: dict[str, Any] = {}
    ok = bool(rows)
    for name in ("A", "B", "P"):
        row = rows.get(name)
        if not isinstance(row, Mapping):
            details[name] = {"ok": False, "reason": "absent"}
            # P may legitimately be absent in a future implementation that creates it lazily.
            if name == "P":
                details[name]["absent_allowed"] = True
            else:
                ok = False
            continue
        clean = row.get("closed_cleanly") is True
        cancel_close = row.get("connection_closed") is True and (row.get("cancel_requested_before_close") is not None or row.get("second_cancel") is not None)
        row_ok = row.get("thread_alive_after_close") is False and row.get("worker_close_error") in (None, "") and (clean or cancel_close)
        details[name] = {
            "ok": row_ok,
            "closed_cleanly": clean,
            "cancel_close_evidence": cancel_close,
            "thread_alive_after_close": row.get("thread_alive_after_close"),
            "worker_close_error": row.get("worker_close_error"),
        }
        ok = ok and row_ok
    return ok, details


def run_t4(ctx: Mapping[str, Any], *, output_dir: Path) -> dict[str, Any]:
    """Failure-evidence persistence chain through the actual Lane C series/classify/document/write seam."""
    started_ns = time.monotonic_ns()
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    record: dict[str, Any] = {"ok": False, "errors": [], "evidence": {}, "key_counts": {}}
    errors: list[str] = record["errors"]

    original, replacement, patch_state = controlled_first_barrier_replacement(module, fail_on_call=2)
    try:
        with patch.object(module, "_wait_for_inverse_first_authority_barrier", replacement):
            infra_series = runner._run_simple_schedule_series(module, name=SCHEDULE_NAME, release="rollback", target_count=2)
    finally:
        del original

    def deterministic_replacement(sampler: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise module.ScheduleFailure("controlled deterministic narrow-test failure inside first authority barrier", controlled_narrow_test=True)

    with patch.object(module, "_wait_for_inverse_first_authority_barrier", deterministic_replacement):
        deterministic_series = runner._run_simple_schedule_series(module, name=SCHEDULE_NAME, release="commit", target_count=1)

    rollback_key = f"{SCHEDULE_NAME}:ROLLBACK"
    commit_key = f"{SCHEDULE_NAME}:COMMIT"
    facts: dict[str, Any] = {
        "status": "executed",
        "reason": None,
        "integration_api": "narrow T4 Lane C _run_simple_schedule_series chain",
        "schedules": {rollback_key: infra_series, commit_key: deterministic_series},
        "structured_missing": {},
        "valid_iterations": {rollback_key: infra_series.get("valid_count"), commit_key: deterministic_series.get("valid_count")},
        "invalid_timing_attempts": {rollback_key: infra_series.get("invalid_timing_count"), commit_key: deterministic_series.get("invalid_timing_count")},
        "infrastructure_error_count": int(infra_series.get("infrastructure_error_count") or 0) + int(deterministic_series.get("infrastructure_error_count") or 0),
        "lane_b_defects": [],
        "context": {"narrow_test": "T4 controlled persistence-chain evidence"},
    }
    runner.runtime.concurrency = facts

    check(errors, infra_series.get("valid_count") == 1, "infra rollback series does not preserve exactly one pre-failure valid result")
    check(errors, infra_series.get("invalid_timing_count") == 0, "infra rollback series invalid count increased")
    check(errors, infra_series.get("infrastructure_error_count") == 1, "infra rollback series does not contain exactly one controlled infrastructure error")
    check(errors, (infra_series.get("stopped_on") or {}).get("iteration") == 1, "infra rollback series did not stop on the controlled second iteration")
    check(errors, deterministic_series.get("valid_count") == 0, "deterministic commit series unexpectedly counted the stopped deterministic failure as valid")
    check(errors, deterministic_series.get("infrastructure_error_count") == 1, "deterministic commit series stopped bucket missing")
    if not infra_series.get("infrastructure_errors") or not deterministic_series.get("infrastructure_errors"):
        errors.append("controlled infra/deterministic results absent; document chain cannot be evaluated")
        record["duration_ms"] = elapsed_ms(started_ns)
        return record

    infra_result = infra_series["infrastructure_errors"][0]
    deterministic_result = deterministic_series["infrastructure_errors"][0]
    infra_digest = evidence_sha256_json(infra_result)
    deterministic_digest = evidence_sha256_json(deterministic_result)
    check(errors, infra_result.get("attempt_kind") == "infrastructure_error", "controlled infra result attempt_kind is not infrastructure_error")
    check(errors, deterministic_result.get("attempt_kind") == "valid", "controlled deterministic result attempt_kind is not valid")
    check(errors, ((deterministic_result.get("failure") or {}).get("kind") if isinstance(deterministic_result.get("failure"), Mapping) else None) == "deterministic", "controlled deterministic result failure.kind is not deterministic")

    environment = {
        "postgres_version": runner.runtime.environment.get("postgres_version", "unavailable"),
        "server_version_num": str(runner.runtime.environment.get("server_version_num", "0")),
        "os": os.uname().sysname if hasattr(os, "uname") else "unknown",
        "arch": os.uname().machine if hasattr(os, "uname") else "unknown",
    }
    lane_facts = {"manifest_sha256": runner.lane_inputs.lane_manifest_sha256 or "", "fixture_ids": [], "spike_only": True}
    documents = runner._schedule_iteration_documents(environment=environment, lane_facts=lane_facts)
    docs_w402 = documents.get("W4-02", [])
    infra_doc = find_document_by_digest(docs_w402, infra_digest)
    deterministic_doc = find_document_by_digest(docs_w402, deterministic_digest)
    check(errors, infra_doc is not None, "no W4-02 document carries the controlled infra result digest")
    check(errors, deterministic_doc is not None, "no W4-02 document carries the controlled deterministic result digest")
    if infra_doc is None or deterministic_doc is None:
        record["duration_ms"] = elapsed_ms(started_ns)
        return record

    t4_run_dir = output_dir / f"t4-evidence-{utc_run_tag()}"
    t4_run_dir.mkdir(parents=True, exist_ok=False)
    writer = EvidenceWriter(t4_run_dir, connections=[], iteration_validator=validate_iteration_document)
    written_paths: dict[str, str] = {}

    def record_write(path: Path) -> None:
        written_paths[str(path.relative_to(t4_run_dir))] = sha256_file(path)

    write_errors, result_locations = run_checks.write_iteration_documents(writer, documents, record_write)
    errors.extend(f"iteration write: {message}" for message in write_errors)
    summary = summarize_concurrency_facts(facts, result_locations=result_locations)
    missing_summary = summarize_concurrency_facts(facts, result_locations={})

    rollback_summary = (summary.get("schedules") or {}).get(rollback_key, {}) if isinstance(summary.get("schedules"), Mapping) else {}
    infra_summary_rows = [row for row in rollback_summary.get("infrastructure_error_summaries", []) if isinstance(row, Mapping) and row.get("result_sha256") == infra_digest]
    missing_rollback_summary = (missing_summary.get("schedules") or {}).get(rollback_key, {}) if isinstance(missing_summary.get("schedules"), Mapping) else {}
    missing_rows = [row for row in missing_rollback_summary.get("infrastructure_error_summaries", []) if isinstance(row, Mapping) and row.get("result_sha256") == infra_digest]
    check(errors, len(infra_summary_rows) == 1, "summary lacks exactly one controlled infra result entry")
    summary_entry = infra_summary_rows[0] if infra_summary_rows else {}
    location = summary_entry.get("full_result_location")
    readback: dict[str, Any] | None = None
    readback_path: Path | None = None
    if isinstance(location, str) and location:
        readback_path = t4_run_dir / location
        if readback_path.is_file():
            readback = json.loads(readback_path.read_text(encoding="utf-8"))
    check(errors, isinstance(location, str) and bool(location), "infra summary full_result_location is not a written run-relative path")
    check(errors, readback is not None, "full_result_location does not point to a readable persisted document")
    if readback is not None:
        check(errors, readback.get("attempt_kind") == "infrastructure_error", "persisted infra document attempt_kind is not infrastructure_error")
        check(errors, readback.get("execution_observed") is False, "persisted infra document execution_observed is not false")
        readback_lane = document_lane_result(readback)
        diagnostic = readback_lane.get("failure_diagnostic") if isinstance(readback_lane.get("failure_diagnostic"), Mapping) else {}
        actor_reports = diagnostic.get("actor_reports") if isinstance(diagnostic.get("actor_reports"), Mapping) else {}
        top_actors = readback_lane.get("actors") if isinstance(readback_lane.get("actors"), Mapping) else {}
        actors_non_empty = any(isinstance(row, Mapping) and row.get("status") != "missing" for row in actor_reports.values()) or bool(top_actors)
        check(errors, actors_non_empty, "persisted infra document has no non-empty pre-close actor evidence")
        cells = readback.get("cells") if isinstance(readback.get("cells"), list) else []
        check(errors, all(not (isinstance(cell, Mapping) and cell.get("state") == "pass") for cell in cells), "persisted infra document contains a pass cell")
        check(errors, all(not (isinstance(cell, Mapping) and cell.get("cell_id") == "construct_invalid_timing_classified") for cell in cells), "persisted infra document contains construct_invalid_timing_classified")
        check(errors, document_lane_value(readback, "infrastructure_diagnostic") is True, "persisted infra document lacks infrastructure_diagnostic=true")
        check(errors, document_lane_value(readback, "lane_b_result_sha256") == summary_entry.get("result_sha256"), "readback lane_b_result_sha256 differs from summary result_sha256")
        close_ok, close_details = close_evidence_ok(readback_lane)
        check(errors, close_ok, "persisted infra result lacks complete close/cancel evidence")
    else:
        close_details = {}

    if missing_rows:
        check(errors, missing_rows[0].get("full_result_location") is None, "unwritten-location simulation did not produce full_result_location=None")
        check(errors, bool(missing_rows[0].get("full_result_missing_reason")), "unwritten-location simulation lacks a missing reason")
    else:
        errors.append("unwritten-location simulation lacks the controlled infra summary entry")

    det_close_ok, det_close_details = close_evidence_ok(deterministic_result)
    check(errors, deterministic_doc.get("attempt_kind") == "valid", "deterministic diagnostic document was mislabeled as non-valid attempt kind")
    check(errors, deterministic_doc.get("execution_observed") is False, "deterministic diagnostic document execution_observed is not false")
    check(errors, document_lane_value(deterministic_doc, "failure_kind") == "deterministic", "deterministic diagnostic document lacks failure_kind=deterministic")
    det_cells = deterministic_doc.get("cells") if isinstance(deterministic_doc.get("cells"), list) else []
    check(errors, all(not (isinstance(cell, Mapping) and cell.get("state") == "pass") for cell in det_cells), "deterministic diagnostic document contains a pass cell")
    check(errors, det_close_ok, "deterministic controlled result lacks complete close/cancel evidence")

    valid_counts, invalid_count = count_iterations(docs_w402, CASE_SPECS["W4-02"])
    check(errors, valid_counts.get("inverse-error-lock-retention:ROLLBACK") == 1, "matrix counting changed the pre-failure valid ROLLBACK iteration count")
    check(errors, valid_counts.get("inverse-error-lock-retention:COMMIT", 0) == 0, "deterministic stopped diagnostic was counted as a valid COMMIT iteration")
    check(errors, invalid_count == 0, "stopped diagnostics increased the invalid-timing count")

    record["evidence"] = {
        "t4_evidence_dir": str(t4_run_dir),
        "write_iteration_documents_helper": "run_checks.write_iteration_documents",
        "write_errors": write_errors,
        "result_locations": result_locations,
        "written_paths": written_paths,
        "infra_series": compact_series(infra_series),
        "deterministic_series": compact_series(deterministic_series),
        "controlled_helper_calls": patch_state["calls"],
        "infra_digest": infra_digest,
        "deterministic_digest": deterministic_digest,
        "infra_document": {
            "attempt_kind": infra_doc.get("attempt_kind"),
            "execution_observed": infra_doc.get("execution_observed"),
            "construct": infra_doc.get("construct"),
            "cell_count": len(infra_doc.get("cells") or []),
            "location": location,
            "readback_path": str(readback_path) if readback_path else None,
            "close_details": close_details,
        },
        "deterministic_document": {
            "attempt_kind": deterministic_doc.get("attempt_kind"),
            "execution_observed": deterministic_doc.get("execution_observed"),
            "construct": deterministic_doc.get("construct"),
            "failure_kind": document_lane_value(deterministic_doc, "failure_kind"),
            "cell_count": len(deterministic_doc.get("cells") or []),
            "close_details": det_close_details,
        },
        "matrix_counts": {"valid_counts": valid_counts, "invalid_count": invalid_count},
        "missing_location_simulation": missing_rows[0] if missing_rows else None,
    }
    record["key_counts"] = {
        "w402_document_count": len(docs_w402),
        "w403_document_count": len(documents.get("W4-03", [])),
        "written_iteration_file_count": len(written_paths),
        "infra_series_valid_count": infra_series.get("valid_count"),
        "infra_series_invalid_count": infra_series.get("invalid_timing_count"),
        "infra_series_infrastructure_count": infra_series.get("infrastructure_error_count"),
    }
    record["duration_ms"] = elapsed_ms(started_ns)
    record["ok"] = not errors
    return record


def run_t5(ctx: Mapping[str, Any]) -> dict[str, Any]:
    """Controlled infra cleanup/reset regression followed by a fresh narrow valid iteration."""
    started_ns = time.monotonic_ns()
    module = ctx["module"]
    runner: W4CheckRunner = ctx["runner"]
    record: dict[str, Any] = {"ok": False, "errors": [], "evidence": {}, "key_counts": {}}
    errors: list[str] = record["errors"]

    original, replacement, patch_state = controlled_first_barrier_replacement(module, fail_on_call=1)
    try:
        with patch.object(module, "_wait_for_inverse_first_authority_barrier", replacement):
            failure_result = runner._call_laneb_schedule(
                module,
                name=SCHEDULE_NAME,
                iteration=501,
                release="rollback",
                schedule_kwargs={"fiber_id": "f-t5-controlled-cleanup", "episode_id": "e-t5-controlled-cleanup"},
                pass_release_argument=True,
                reset=True,
            )
    finally:
        del original

    failure = failure_result.get("failure") if isinstance(failure_result.get("failure"), Mapping) else {}
    check(errors, failure_result.get("attempt_kind") == "infrastructure_error", "controlled cleanup failure was not classified as infrastructure_error")
    check(errors, failure.get("kind") == "infrastructure", "controlled cleanup failure.kind is not infrastructure")
    close_ok, close_details = close_evidence_ok(failure_result)
    check(errors, close_ok, "controlled failure close/cancel evidence is incomplete")
    rows = actor_close_map(failure_result)
    for name, row in rows.items():
        if isinstance(row, Mapping):
            check(errors, row.get("thread_alive_after_close") is False, f"{name}.thread_alive_after_close is not false")
            check(errors, row.get("worker_close_error") in (None, ""), f"{name} has an unexplained worker close error")

    next_result = runner._call_laneb_schedule(
        module,
        name=SCHEDULE_NAME,
        iteration=502,
        release="rollback",
        schedule_kwargs={"fiber_id": "f-t5-next-valid", "episode_id": "e-t5-next-valid"},
        pass_release_argument=True,
        reset=True,
    )
    next_validation = validate_inverse_success_result(next_result, release="rollback", module=module)
    next_barrier_samples = next_validation.pop("_barrier_samples", {})
    errors.extend(f"next valid iteration: {message}" for message in next_validation.get("errors", []))
    integration = next_result.get("lane_c_integration") if isinstance(next_result.get("lane_c_integration"), Mapping) else {}
    reset_facts = integration.get("reset_fixture") if isinstance(integration.get("reset_fixture"), list) else []
    check(errors, bool(reset_facts) and all(isinstance(row, Mapping) and row.get("ok") is True for row in reset_facts), "next iteration reset evidence is absent or not fully ok")
    next_close_ok, next_close_details = close_evidence_ok(next_result)
    check(errors, next_close_ok, "next valid iteration close evidence is incomplete")

    record["evidence"] = {
        "controlled_failure": {
            "iteration": failure_result.get("iteration"),
            "attempt_kind": failure_result.get("attempt_kind"),
            "status": failure_result.get("status"),
            "failure": failure_result.get("failure"),
            "helper_calls": patch_state["calls"],
            "close_details": close_details,
            "actor_close": compact_actor_close(failure_result),
        },
        "next_valid_iteration": {
            "iteration": next_result.get("iteration"),
            "validation": next_validation,
            "reset_fact_count": len(reset_facts),
            "close_details": next_close_details,
            "b_barrier_sample_sha256": evidence_sha256_json(next_barrier_samples.get("b")) if isinstance(next_barrier_samples.get("b"), Mapping) else None,
            "p_barrier_sample_sha256": evidence_sha256_json(next_barrier_samples.get("p")) if isinstance(next_barrier_samples.get("p"), Mapping) else None,
        },
    }
    record["key_counts"] = {
        "controlled_failure_actor_close_count": len(rows),
        "reset_statement_count": len(reset_facts),
        "next_ordering_sample_count": next_validation.get("ordering", {}).get("sample_count"),
        "next_window_sample_count": next_validation.get("window", {}).get("sample_count"),
    }
    record["duration_ms"] = elapsed_ms(started_ns)
    record["ok"] = not errors
    return record


def execute_test(test_id: str, func: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
    started_ns = time.monotonic_ns()
    try:
        detail = func(*args, **kwargs)
        if not isinstance(detail, dict):
            return {"ok": False, "failure_class": "infrastructure_error", "error": f"{test_id} returned non-object detail", "duration_ms": elapsed_ms(started_ns)}
        detail.setdefault("duration_ms", elapsed_ms(started_ns))
        detail.setdefault("failure_class", "semantic_assertion" if not detail.get("ok") else "none")
        return detail
    except NarrowAssertion as exc:
        return {"ok": False, "failure_class": "semantic_assertion", "errors": [str(exc)], "duration_ms": elapsed_ms(started_ns)}
    except Exception as exc:  # noqa: BLE001 - operational driver failure is not semantic evidence
        return {
            "ok": False,
            "failure_class": "infrastructure_error",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
            "duration_ms": elapsed_ms(started_ns),
        }


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("iteration count must be positive")
    return parsed


def parse_only(value: str) -> list[str]:
    selected = [item.strip().upper() for item in value.split(",") if item.strip()]
    unknown = sorted(set(selected) - set(TEST_IDS))
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown test id(s): {', '.join(unknown)}")
    return selected or list(TEST_IDS)


def result_exit_code(statuses: Mapping[str, Any], bootstrap_ok: bool) -> int:
    if not bootstrap_ok:
        return 2
    if any((detail or {}).get("failure_class") == "infrastructure_error" for detail in statuses.values()):
        return 2
    return 0 if all((detail or {}).get("ok") for detail in statuses.values()) else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--artifact-name", default="inverse-error-ordering-evidence-pin.json")
    parser.add_argument("--commit-iterations", type=positive_int, default=50)
    parser.add_argument("--rollback-iterations", type=positive_int, default=50)
    parser.add_argument("--only", type=parse_only, default=None, help="debug-only comma subset of T1,T2,T3,T4,T5; default runs all")
    args = parser.parse_args()

    output_dir = args.output_dir or default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / args.artifact_name
    selected = args.only or list(TEST_IDS)
    run_tag = utc_run_tag().replace(":", "")
    started_ns = time.monotonic_ns()
    artifact: dict[str, Any] = {
        "schema_version": "v26-w4-inverse-error-ordering-evidence-pin-v1",
        "outcome": "infrastructure_error",
        "run_tag": run_tag,
        "command": "uv run --frozen python v26/w4/repair/inverse_error_ordering_evidence_pin.py",
        "selected_tests": selected,
        "defaults": {"commit_iterations": 50, "rollback_iterations": 50},
        "requested_iterations": {"commit": args.commit_iterations, "rollback": args.rollback_iterations},
        "strict_write_domain": {
            "script_path": "v26/w4/repair/inverse_error_ordering_evidence_pin.py",
            "artifact_root": str(REPO_ROOT / "prompt-exports"),
            "no_gate_executed": True,
            "no_network_or_provider_io": True,
        },
        "bootstrap": {"ok": False},
        "tests": {},
    }

    ctx: dict[str, Any] | None = None
    bootstrap_error: dict[str, Any] | None = None
    try:
        ctx = bootstrap_context(run_tag)
        artifact["bootstrap"] = json_copy_for_artifact(ctx["facts"])
    except BootstrapFailure as exc:
        bootstrap_error = {"error": str(exc), "facts": json_copy_for_artifact(exc.facts)}
    except Exception as exc:  # noqa: BLE001
        bootstrap_error = {"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}

    statuses: dict[str, dict[str, Any]] = {}
    if bootstrap_error is not None:
        artifact["bootstrap"] = {"ok": False, **bootstrap_error}
        for test_id in selected:
            statuses[test_id] = {"ok": False, "failure_class": "infrastructure_error", "error": "scratch/bootstrap unavailable", "duration_ms": 0.0}
    else:
        assert ctx is not None
        try:
            if "T1" in selected:
                statuses["T1"] = execute_test("T1", run_t1, ctx)
            if "T2" in selected:
                statuses["T2"] = execute_test("T2", run_t2, ctx)
            if "T3" in selected:
                statuses["T3"] = execute_test("T3", run_t3, ctx, commit_iterations=args.commit_iterations, rollback_iterations=args.rollback_iterations, output_dir=output_dir)
            if "T4" in selected:
                statuses["T4"] = execute_test("T4", run_t4, ctx, output_dir=output_dir)
            if "T5" in selected:
                statuses["T5"] = execute_test("T5", run_t5, ctx)
        finally:
            try:
                ctx["runner"].close()
            except Exception as exc:  # noqa: BLE001
                artifact.setdefault("cleanup_errors", []).append(f"runner close: {type(exc).__name__}: {exc}")

    # Unselected debug tests are reported as not run, never as pass.
    for test_id in TEST_IDS:
        if test_id not in statuses:
            statuses[test_id] = {"ok": False, "not_run": True, "failure_class": "not_run_debug_selection", "duration_ms": 0.0}

    artifact["tests"] = json_copy_for_artifact(statuses)
    artifact["key_counts"] = {
        "tests_passed": sum(1 for detail in statuses.values() if detail.get("ok")),
        "tests_failed": sum(1 for detail in statuses.values() if not detail.get("ok") and not detail.get("not_run")),
        "tests_not_run": sum(1 for detail in statuses.values() if detail.get("not_run")),
    }
    artifact["duration_ms"] = elapsed_ms(started_ns)
    bootstrap_ok = bootstrap_error is None
    exit_code = result_exit_code({key: value for key, value in statuses.items() if key in selected}, bootstrap_ok)
    if exit_code == 0:
        artifact["outcome"] = "pass"
    elif exit_code == 1:
        artifact["outcome"] = "semantic_or_assertion_failure"
    else:
        artifact["outcome"] = "infrastructure_error"
    artifact["exit_code"] = exit_code

    try:
        write_artifact(artifact_path, artifact)
    except Exception as exc:  # noqa: BLE001
        print(f"artifact write failed: {type(exc).__name__}: {exc}")
        for test_id in TEST_IDS:
            print(f"RESULT {test_id} FAIL")
        print("RESULT FAIL")
        return 2

    for test_id in TEST_IDS:
        detail = statuses.get(test_id, {})
        print(f"RESULT {test_id} {'PASS' if detail.get('ok') else 'FAIL'}")
    print(f"RESULT {'PASS' if exit_code == 0 else 'FAIL'}")
    print(f"artifact: {artifact_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
