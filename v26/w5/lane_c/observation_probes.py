"""Lane C W5-03 observation/admission/close probe runners.

These are scratch-only probes over Lane A's copied PostgreSQL/libpq private
Unix-socket harness.  Runners emit observations and machine evidence only; the
independent comparator owns every authoritative pass/fail/missing decision.
Fixture-controlled seeding is labelled ``fixture_injected`` and is never treated
as a runtime lifecycle write.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

import hashlib
import json
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping

W5_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import (  # noqa: E402
    W5Scratch,
    compare_snapshots,
    consume_inverse_tx,
    final_close_tx,
    fixture_call,
    inverse_identity,
    ordinary_admission,
    ordinary_forward_write,
    read_episode_status,
    read_ordinary_target,
    read_teardown_safe_pin,
    restore_piece,
    rows,
    seed_episode,
    set_pinc_relied,
    system_table_snapshot,
    update_inverse_status,
    write_acquire_intent,
    write_compensation_debt,
    write_inverse,
    write_pinc_rely,
    write_target,
    update_target,
)
from v26.w5.lane_a.pq_ctypes import parse_json_text, sql_literal  # noqa: E402
from v26.w5.lane_b.race_drivers import sample_wait_edge  # noqa: E402

LANE_C_ORIGIN = "lane_c:v26/w5/lane_c/observation_probes.py"
RUNNER_SCHEMA = "w5-lane-c-observation-runner-c1-v1"

C1_CELL_IDS = (
    "W5-03a-inflight-share-drain",
    "W5-03b1-retire-requested-root-gap-rejected",
    "W5-03b2-unloading-closed-absent-rejected",
    "W5-03b3-nested-lazy-inertia-boundary",
    "W5-03c-teardown-safe-along-pin",
    "W5-03d-close-blocked-by-relied",
    "W5-03e-close-after-relied-clear",
    "W5-03f-ordinary-prefix-adversary",
    "W5-03g-close-blocked-by-failure-or-debt",
    "W5-03h-empty-ledger-close-seal-scan",
)

TUPLE_LOCK_LIMITATION = (
    "PostgreSQL pg_locks normally does not expose the holder's row/tuple lock pair for an ordinary row-write conflict.  "
    "This probe therefore treats pg_blocking_pids plus the controlled primary-key single-row schedule as exact session/row "
    "wait-edge evidence only for this scratch schedule; absent tuple_coordinate_pairs it does not claim direct pg_locks "
    "tuple-pair visibility.  The schedule remains drain_chain evidence and is never labelled direct overlap."
)

FORWARD_SURROGATE_BOUNDARY = (
    "Lane A w5ordinary_forward_write is the holder runtime entrypoint.  The waiter is a clearly labelled fixture-controlled "
    "w5fx_update_episode lifecycle-transition surrogate, not runtime lifecycle authority.  The observer is scratch postgres "
    "harness control only for pg_locks/pg_stat_activity visibility."
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _json_row_value(row: Mapping[str, Any], key: str) -> Any:
    return parse_json_text(row.get(key)) if key in row else None


def _q(value: Any) -> str:
    return sql_literal(value)


def _evidence_ref(context: Mapping[str, Any], cell_id: str) -> dict[str, Any]:
    return {
        "runner_schema": RUNNER_SCHEMA,
        "runner_origin": LANE_C_ORIGIN,
        "cell_id": cell_id,
        "run_id": str(context.get("run_id") or "unscoped-narrow-test"),
        "scratch_transport": "copied libpq over private Unix socket; no TCP listener/network/provider",
        "authoritative_evidence_or_handoff_written": False,
    }


def _check(check_id: str, ok: bool, **details: Any) -> dict[str, Any]:
    return {"id": check_id, "ok": bool(ok), "details": details}


class ProbeUnbuildable(RuntimeError):
    pass


class ProbeEnv:
    """One probe-local connection owner around a Lane A scratch cluster.

    Narrow tests may supply ``lane_c_shared_scratch`` so several runner invocations
    share one already-started disposable cluster.  Even in that mode every
    connection created by a runner is registered and closed before runner return.
    """

    def __init__(self, context: Mapping[str, Any], *, stem: str) -> None:
        self.context = context
        shared = context.get("lane_c_shared_scratch") if isinstance(context, Mapping) else None
        self.owns_scratch = shared is None
        self.scratch: W5Scratch = shared if shared is not None else W5Scratch(prefix=f"v26-w5c-{stem}-")
        self.created: list[Any] = []
        self.close_reports: list[dict[str, Any]] = []
        self._closed = False

    def __enter__(self) -> "ProbeEnv":
        if self.owns_scratch:
            self.scratch.__enter__()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close_connections()
        if self.owns_scratch:
            self.scratch.__exit__(exc_type, exc, tb)

    def connect(self, role: str, application_name: str) -> Any:
        conn = self.scratch.connect(role, application_name[:60])
        self.created.append(conn)
        register = self.context.get("register_connection") if isinstance(self.context, Mapping) else None
        if callable(register):
            register(conn)
        return conn

    def close_connections(self) -> list[dict[str, Any]]:
        if self._closed:
            return self.close_reports
        for conn in self.created:
            report: dict[str, Any] = {
                "application_name": getattr(conn, "application_name", ""),
                "user": getattr(conn, "user", ""),
                "backend_pid": None,
                "already_closed": bool(getattr(conn, "closed", False)),
            }
            try:
                if not getattr(conn, "closed", False):
                    report["backend_pid"] = conn.backend_pid()
                    close_result = conn.safe_close()
                    report.update(close_result)
                else:
                    report.update({"closed": True, "transaction_was_open_at_close": False})
            except Exception as exc:  # noqa: BLE001 - close failure is infrastructure evidence
                report["close_exception"] = f"{type(exc).__name__}: {exc}"
            self.close_reports.append(report)
        self._closed = True
        return self.close_reports


def _close_discipline_check(close_reports: list[dict[str, Any]]) -> dict[str, Any]:
    problems = [
        row for row in close_reports
        if row.get("close_exception") or row.get("transaction_was_open_at_close") is True or row.get("closed") is not True
    ]
    return _check(
        "all_registered_connections_closed_idle_before_return",
        not problems and bool(close_reports),
        close_report_count=len(close_reports),
        problems=problems,
    )


def _finish_observation(
    *,
    context: Mapping[str, Any],
    cell_id: str,
    evidence: dict[str, Any],
    variants: list[str],
    iterations: int,
    mechanical_checks: list[dict[str, Any]],
    close_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    evidence = dict(evidence)
    evidence["connection_close_reports"] = close_reports
    all_checks = list(mechanical_checks) + [_close_discipline_check(close_reports)]
    violation = any(not row.get("ok") for row in all_checks)
    return {
        "observation_kind": "observed_violation" if violation else "observed_pass",
        "evidence": evidence,
        "evidence_ref": _evidence_ref(context, cell_id),
        "iterations": iterations,
        "variants": variants,
        "mechanical_checks": all_checks,
    }


def _run_cell(
    context: Mapping[str, Any],
    cell_id: str,
    stem: str,
    body: Callable[[ProbeEnv], tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]],
) -> dict[str, Any]:
    try:
        with ProbeEnv(context, stem=stem) as env:
            evidence, variants, iterations, mechanical_checks = body(env)
            close_reports = env.close_connections()
            return _finish_observation(
                context=context,
                cell_id=cell_id,
                evidence=evidence,
                variants=variants,
                iterations=iterations,
                mechanical_checks=mechanical_checks,
                close_reports=close_reports,
            )
    except ProbeUnbuildable as exc:
        return {
            "observation_kind": "probe_unbuildable",
            "reason": str(exc),
            "evidence": {},
            "evidence_ref": _evidence_ref(context, cell_id),
            "iterations": 0,
            "variants": [],
        }
    except Exception as exc:  # noqa: BLE001 - infrastructure must never become pass or a probe violation
        return {
            "observation_kind": "probe_unbuildable",
            "reason": "runner infrastructure exception before a complete measurement",
            "infrastructure_error": f"{type(exc).__name__}: {exc}",
            "evidence": {},
            "evidence_ref": _evidence_ref(context, cell_id),
            "iterations": 0,
            "variants": [],
        }


def _fixture_update_episode(fixture: Any, fiber: str, episode: str, state: str, retire_requested: bool, sealed: bool) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "fixture_update_episode",
        "w5spike.w5fx_update_episode("
        + ",".join([_q(fiber), _q(episode), _q(state), _q(retire_requested), _q(sealed)])
        + ")",
        allow_missing=True,
    )


def _episode_row(conn: Any, fiber: str, episode: str, *, label: str = "episode row") -> dict[str, Any]:
    found = rows(
        conn,
        "select ctid::text as ctid,xmin::text as xmin,xmax::text as xmax,fiber_id,episode_id,lifecycle_state,retire_requested,inverse_intake_sealed,outcome,episode_version,close_receipt_id "
        "from w5spike.episode where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode),
        label,
    )
    return found[0] if found else {"missing": True, "fiber_id": fiber, "episode_id": episode}


def _scoped_inverse_snapshot(auditor: Any, fiber: str, episode: str) -> dict[str, Any]:
    return system_table_snapshot(
        auditor,
        "inverse_ledger",
        where_sql="where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode),
        order_sql="order by seq",
        label="Lane C scoped inverse snapshot",
    )


def _scoped_effect_snapshot(auditor: Any, key: str) -> dict[str, Any]:
    return system_table_snapshot(
        auditor,
        "effect_target",
        where_sql="where target_key=" + _q(key),
        order_sql="order by target_key",
        label="Lane C scoped effect snapshot",
    )


def _write_state(auditor: Any, fiber: str, episode: str, key: str) -> dict[str, Any]:
    return {
        "inverse": _scoped_inverse_snapshot(auditor, fiber, episode),
        "effect": _scoped_effect_snapshot(auditor, key),
    }


def _zero_write_measurement(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    inverse_compare = compare_snapshots(before["inverse"], after["inverse"])
    effect_compare = compare_snapshots(before["effect"], after["effect"])
    return {
        "inverse_compare": inverse_compare,
        "effect_compare": effect_compare,
        "forward_inverse_rows_delta": int(after["inverse"]["row_count"]) - int(before["inverse"]["row_count"]),
        "effect_rows_delta": int(after["effect"]["row_count"]) - int(before["effect"]["row_count"]),
        "effect_rows_exactly_unchanged": bool(effect_compare["unchanged"]),
        "inverse_rows_exactly_unchanged": bool(inverse_compare["unchanged"]),
        "audit_rows_not_counted_as_forward_writes": True,
        "measured_zero": bool(inverse_compare["unchanged"] and effect_compare["unchanged"]),
    }


def _ordinary_forward_rejection_probe(
    *,
    env: ProbeEnv,
    fiber: str,
    episode: str,
    key: str,
    snapshot_id: str,
    stem: str,
) -> dict[str, Any]:
    ordinary = env.connect("w5_ordinary", f"w5c_{stem}_ordinary")
    auditor = env.connect("w5_auditor", f"w5c_{stem}_auditor")
    before = _write_state(auditor, fiber, episode, key)
    result = ordinary_forward_write(
        ordinary,
        snapshot_id=snapshot_id,
        consumer_fiber="CF-w5c-" + stem,
        consumer_episode="CE-w5c-" + stem,
        key=key,
        provider_fiber=fiber,
        provider_episode=episode,
        forward_effect_id="eFwd-w5c-" + stem,
        forward_effect_version=1,
        forward_payload={"lane_c_probe": stem, "snapshot_id": snapshot_id},
        contract_digest="contract-w5c-observation",
        caller_target_equals_committed_view=True,
        caller_omega_digest="omega-w5c-observation",
        op_class="ordinary_forward_write",
    )
    after = _write_state(auditor, fiber, episode, key)
    measured = _zero_write_measurement(before, after)
    return {
        "snapshot_id": snapshot_id,
        "result": result,
        "snapshot_fields": result.get("snapshot_fields"),
        "reject_receipt": result.get("reject_receipt"),
        "provider_state": (result.get("snapshot_fields") or {}).get("provider_lifecycle"),
        "rejection_class": result.get("rejection_class"),
        "before_state": before,
        "after_state": after,
        "measured_zero_write_delta": measured,
        "evidence_origin_boundary": "episode/target inputs are fixture_injected; ordinary forward-write rejection and measured deltas are runtime observations",
    }


# ---------------------------------------------------------------------------
# W5-03a in-flight FOR SHARE drain probe


def _run_drain_variant(env: ProbeEnv, *, release: str, timeout_s: float = 5.0) -> dict[str, Any]:
    if release not in {"commit", "rollback"}:
        raise ValueError("release must be commit or rollback")
    suffix = "commit" if release == "commit" else "rollback"
    fiber = f"F-w5c-drain-{suffix}"
    episode = f"epX-w5c-drain-{suffix}"
    key = f"K/w5c/drain/{suffix}"
    snapshot_id = f"snap-w5c-drain-{suffix}"

    fixture = env.connect("w5_fixture", f"w5c_drain_fx_{suffix}")
    holder = env.connect("w5_ordinary", f"w5c_drain_holder_{suffix}")
    waiter = env.connect("w5_fixture", f"w5c_drain_waiter_{suffix}")
    observer = env.connect("postgres", f"w5c_drain_observer_{suffix}")
    owner = env.connect("w5_owner", f"w5c_drain_owner_{suffix}")
    auditor = env.connect("w5_auditor", f"w5c_drain_auditor_{suffix}")

    seed_episode(fixture, fiber, episode, state="Active", retire_requested=False, sealed=False, committed_view_digest=f"cv-{suffix}", episode_version=1)

    holder_pid = holder.backend_pid()
    waiter_pid = waiter.backend_pid()
    observer_pid = observer.backend_pid()
    before_coordinate = _episode_row(auditor, fiber, episode, label="drain before episode coordinate")
    before_inverse = _scoped_inverse_snapshot(auditor, fiber, episode)
    before_effect = _scoped_effect_snapshot(auditor, key)

    holder_ready = threading.Event()
    release_holder = threading.Event()
    waiter_started = threading.Event()
    holder_report: dict[str, Any] = {}
    waiter_report: dict[str, Any] = {}

    holder_query_shape = (
        "BEGIN; SELECT w5spike.w5ordinary_forward_write(...single canonical target key...) "
        "-- entrypoint locks provider episode FOR SHARE and writes pending inverse/effect; "
        + ("COMMIT" if release == "commit" else "ROLLBACK")
    )
    waiter_sql = (
        "SELECT w5spike.w5fx_update_episode("
        + ",".join([_q(fiber), _q(episode), _q("Unloading"), _q(True), _q(False)])
        + ")"
    )

    def holder_worker() -> None:
        try:
            begin = holder.execute("BEGIN")
            forward_result: dict[str, Any] | None = None
            forward_exception = None
            try:
                forward_result = ordinary_forward_write(
                    holder,
                    snapshot_id=snapshot_id,
                    consumer_fiber="CF-w5c-drain",
                    consumer_episode="CE-w5c-drain",
                    key=key,
                    provider_fiber=fiber,
                    provider_episode=episode,
                    forward_effect_id="eFwd-w5c-drain-" + suffix,
                    forward_effect_version=1,
                    forward_payload={"lane_c_probe": "inflight_share_drain", "release": release},
                    contract_digest="contract-w5c-drain",
                    caller_target_equals_committed_view=True,
                    caller_omega_digest="omega-w5c-drain",
                    op_class="ordinary_forward_write",
                )
            except Exception as exc:  # noqa: BLE001 - probe fact, not hidden exception
                forward_exception = f"{type(exc).__name__}: {exc}"
            lock_facts = (forward_result or {}).get("lock_facts") if isinstance(forward_result, dict) else {}
            holder_report.update(
                {
                    "begin_ok": begin.ok,
                    "forward_write_result": forward_result,
                    "forward_write_exception": forward_exception,
                    "holder_admitted": isinstance(forward_result, dict) and forward_result.get("outcome") == "admit",
                    "declared_lock_mode": (lock_facts or {}).get("episode_lock_mode", "FOR SHARE"),
                    "episode_lock_scope": (lock_facts or {}).get("episode_lock_scope"),
                    "query_shape": holder_query_shape,
                }
            )
            holder_ready.set()
            release_holder.wait(timeout_s + 2.0)
            outcome = holder.execute("COMMIT" if release == "commit" else "ROLLBACK")
            holder_report.update(
                {
                    "release_ok": outcome.ok,
                    "release_status": outcome.status_name,
                    "release_sqlstate": outcome.sqlstate,
                    "transaction_status_after_release": holder.transaction_status_name(),
                }
            )
        except Exception as exc:  # noqa: BLE001
            holder_report["exception"] = f"{type(exc).__name__}: {exc}"
            holder_ready.set()

    def waiter_worker() -> None:
        try:
            waiter_started.set()
            begin = waiter.execute("BEGIN")
            query = waiter.execute(waiter_sql)
            payload = parse_json_text(query.first()[0]) if query.ok and query.first() else None
            commit = waiter.execute("COMMIT") if query.ok else waiter.execute("ROLLBACK")
            waiter_report.update(
                {
                    "begin_ok": begin.ok,
                    "write_path_query_ok": query.ok,
                    "write_path_sqlstate": query.sqlstate,
                    "write_path_result": payload,
                    "write_path_error": query.error_message.strip()[:400],
                    "commit_ok": commit.ok,
                    "commit_status": commit.status_name,
                    "transaction_status_after_commit": waiter.transaction_status_name(),
                    "query_shape": "BEGIN; " + waiter_sql + "; COMMIT -- fixture-controlled lifecycle-transition surrogate write path",
                    "surrogate_label": "fixture_injected lifecycle-transition surrogate; not runtime lifecycle authority",
                    "implied_lock_mode": "row write lock behind holder FOR SHARE; exact holder tuple pair not assumed visible",
                }
            )
        except Exception as exc:  # noqa: BLE001
            waiter_report["exception"] = f"{type(exc).__name__}: {exc}"
            waiter_started.set()

    started_ns = time.monotonic_ns()
    holder_thread = threading.Thread(target=holder_worker, name=f"w5c-drain-holder-{suffix}", daemon=True)
    waiter_thread = threading.Thread(target=waiter_worker, name=f"w5c-drain-waiter-{suffix}", daemon=True)
    holder_thread.start()
    if not holder_ready.wait(timeout_s):
        release_holder.set()
        holder_thread.join(1.0)
        raise ProbeUnbuildable("holder did not reach the controlled FOR SHARE schedule before deadline")
    waiter_thread.start()
    waiter_started.wait(1.0)
    wait_edge = sample_wait_edge(observer, holder_pid=holder_pid, waiter_pid=waiter_pid, timeout_s=timeout_s)
    release_holder.set()
    holder_thread.join(timeout_s + 2.0)
    waiter_thread.join(timeout_s + 2.0)
    finished_ns = time.monotonic_ns()

    holder_report.setdefault("thread_finished", not holder_thread.is_alive())
    waiter_report.setdefault("thread_finished", not waiter_thread.is_alive())
    after_coordinate = _episode_row(auditor, fiber, episode, label="drain after episode coordinate")

    close_tx = final_close_tx(owner, fiber, episode)
    close_result = close_tx.get("result") or {}

    inverse_after = _scoped_inverse_snapshot(auditor, fiber, episode)
    effect_after = _scoped_effect_snapshot(auditor, key)
    active_acquire = rows(
        auditor,
        "select execution_id,attempt,settlement_status from w5spike.acquire_intent where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " and settlement_status in ('planned','claimed','dispatched','unknown') order by execution_id,attempt",
        "drain auditor acquire scan",
    )
    active_comp = rows(
        auditor,
        "select execution_id,attempt,inverse_seq,compensation_status from w5spike.compensation_intent where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " and compensation_status in ('planned','claimed','dispatched','unknown') order by execution_id,attempt",
        "drain auditor compensation scan",
    )
    auditor_scan = {
        "scan_surface": "post-drain final-close reread plus independent w5_auditor scan",
        "active_acquire_rows": active_acquire,
        "active_compensation_rows": active_comp,
        "active_acquire_count": len(active_acquire),
        "active_compensation_count": len(active_comp),
        "inverse_snapshot": inverse_after,
        "effect_snapshot": effect_after,
    }

    landed_rows: list[dict[str, Any]] = []
    inverse_rows = list(inverse_after.get("rows", []))
    effect_rows = list(effect_after.get("rows", []))
    if release == "commit":
        for row in inverse_rows:
            landed_rows.append({"kind": "inverse_ledger", "row": row, "evidence_origin": "runtime_ordinary_forward_write_commit"})
        for row in effect_rows:
            landed_rows.append({"kind": "effect_target", "row": row, "evidence_origin": "runtime_ordinary_forward_write_commit"})
    elif inverse_rows or effect_rows:
        landed_rows.append(
            {
                "kind": "rollback_residue_violation",
                "row": {"inverse_rows": inverse_rows, "effect_rows": effect_rows},
                "evidence_origin": "runtime_ordinary_forward_write_rollback_residue",
            }
        )

    edge = dict(wait_edge.get("edge") or {})
    edge["postgresql_tuple_lock_visibility_limitation"] = TUPLE_LOCK_LIMITATION
    edge["controlled_primary_key_single_row_schedule"] = True
    edge["overlap_semantics"] = "drain_chain_not_direct_overlap"
    edge["direct_overlap_claimed"] = False

    reread = close_result.get("reread_digest") if isinstance(close_result.get("reread_digest"), Mapping) else {}
    target_projection = reread.get("target_projection") if isinstance(reread.get("target_projection"), Mapping) else {}
    target_projection_row = target_projection.get(key) if isinstance(target_projection, Mapping) else None

    return {
        "variant": "commit_holder" if release == "commit" else "rollback_holder",
        "release": release,
        "fiber_id": fiber,
        "episode_id": episode,
        "target_key": key,
        "timing": {"started_ns": started_ns, "finished_ns": finished_ns, "duration_ms": (finished_ns - started_ns) / 1_000_000},
        "lock_holder_coordinates": {
            "holder": {"pid": holder_pid, "role": "w5_ordinary", "declared_lock_mode": "FOR SHARE", "query_shape": holder_query_shape},
            "waiter": {"pid": waiter_pid, "role": "w5_fixture", "declared_lock_mode": "fixture-controlled UPDATE row write path", "query_shape": waiter_report.get("query_shape")},
            "observer": {"pid": observer_pid, "role": "postgres_scratch_harness_control_not_runtime_authority"},
            "episode_coordinate_before": before_coordinate,
            "episode_coordinate_after": after_coordinate,
        },
        "wait_edge": {**wait_edge, "edge": edge},
        "release_outcome": {"requested": release, "holder": holder_report, "waiter": waiter_report},
        "landed_rows": landed_rows,
        "seal_scan_rows": {
            "final_close_scan_rows": close_result.get("scan_rows"),
            "final_close_seal_write": close_result.get("seal_write"),
            "final_close_lock_order": close_result.get("lock_order"),
            "final_close_reread_digest": reread,
            "independent_auditor_scan": auditor_scan,
        },
        "post_drain_final_close": {
            "tx": {k: v for k, v in close_tx.items() if k != "result"},
            "result": close_result,
            "target_projection_for_probe_key": target_projection_row,
        },
        "state_snapshots": {"inverse_before": before_inverse, "effect_before": before_effect, "inverse_after": inverse_after, "effect_after": effect_after},
        "runtime_binding_boundary": FORWARD_SURROGATE_BOUNDARY,
    }


def _probe_inflight_share_drain(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    # Rollback first is unnecessary for contamination here because each variant uses
    # a separate fresh episode; commit is executed first only to keep inventory order deterministic.
    variants: dict[str, Any] = {}
    for release in ("commit", "rollback"):
        variants["commit_holder" if release == "commit" else "rollback_holder"] = _run_drain_variant(env, release=release)

    checks: list[dict[str, Any]] = []
    for variant_name, row in variants.items():
        edge = row["wait_edge"]["edge"]
        holder = row["release_outcome"]["holder"]
        waiter = row["release_outcome"]["waiter"]
        close_result = row["post_drain_final_close"]["result"]
        reread = close_result.get("reread_digest") if isinstance(close_result.get("reread_digest"), Mapping) else {}
        target_projection = reread.get("target_projection") if isinstance(reread.get("target_projection"), Mapping) else {}
        scan = row["seal_scan_rows"]["independent_auditor_scan"]
        inverse_count = int(scan["inverse_snapshot"]["row_count"])
        effect_count = int(scan["effect_snapshot"]["row_count"])
        key = row["target_key"]
        expected_close = "CLOSE_BLOCKED" if row["release"] == "commit" else "CLOSE_COMMITTED"
        landing_ok = inverse_count == 1 and effect_count == 1 if row["release"] == "commit" else inverse_count == 0 and effect_count == 0
        projection_ok = (
            isinstance(target_projection.get(key), Mapping) and target_projection.get(key, {}).get("found") is True
            if row["release"] == "commit"
            else key not in target_projection and int(reread.get("roster_length", -1)) == 0
        )
        checks.extend(
            [
                _check(variant_name + ":holder_forward_write_admitted_and_released", holder.get("holder_admitted") is True and holder.get("release_ok") is True and holder.get("thread_finished") is True, holder={k: holder.get(k) for k in ("declared_lock_mode", "release_status", "forward_write_exception")}),
                _check(variant_name + ":waiter_fixture_write_waited_and_committed", waiter.get("write_path_query_ok") is True and waiter.get("commit_ok") is True and waiter.get("thread_finished") is True and isinstance(waiter.get("write_path_result"), dict) and waiter["write_path_result"].get("outcome") == "fixture_written", waiter={k: waiter.get(k) for k in ("write_path_sqlstate", "write_path_error", "surrogate_label")}),
                _check(variant_name + ":controlled_wait_edge_exact_without_overclaim", edge.get("attribution") in {"exact_single_row_tuple_wait_edge", "controlled_single_row_wait_edge_without_tuple_coordinate_visibility"} and edge.get("waiter_blocking_pids_include_holder") is True and edge.get("direct_overlap_claimed") is False, attribution=edge.get("attribution"), tuple_pair_count=len(edge.get("tuple_coordinate_pairs") or []), limitation=edge.get("postgresql_tuple_lock_visibility_limitation")),
                _check(variant_name + ":post_drain_close_and_landing_shape", close_result.get("outcome") == expected_close and close_result.get("seal_write") is True and landing_ok and projection_ok and int(reread.get("roster_length", -1)) == (1 if row["release"] == "commit" else 0), outcome=close_result.get("outcome"), inverse_count=inverse_count, effect_count=effect_count, roster_length=(reread or {}).get("roster_length"), target_key=key),
                _check(variant_name + ":clean_active_intent_scan", scan["active_acquire_count"] == 0 and scan["active_compensation_count"] == 0, active_acquire_count=scan["active_acquire_count"], active_compensation_count=scan["active_compensation_count"]),
            ]
        )

    evidence = {
        "lock_holder_coordinates": {name: row["lock_holder_coordinates"] for name, row in variants.items()},
        "wait_edge": {name: row["wait_edge"] for name, row in variants.items()},
        "release_outcome": {name: row["release_outcome"] for name, row in variants.items()},
        "landed_rows": {name: row["landed_rows"] for name, row in variants.items()},
        "seal_scan_rows": {name: row["seal_scan_rows"] for name, row in variants.items()},
        "variant_details": variants,
        "evidence_provenance": {
            "fixture_injected_inputs": ["initial Active episode rows", "w5fx_update_episode lifecycle-transition surrogate"],
            "runtime_observations": ["w5ordinary_forward_write holder", "lock wait edge", "w5ep_final_close", "w5_auditor post-drain scan"],
            "observer_role_boundary": "postgres scratch control only for pg_locks/pg_stat_activity visibility; not runtime authority",
        },
        "overlap_semantics": "drain_chain_not_direct_overlap",
    }
    return evidence, ["commit_holder", "rollback_holder"], 2, checks


# ---------------------------------------------------------------------------
# W5-03b admission rejection probes


def _probe_retire_requested_root_gap(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_b1_fixture")
    fiber = "F-w5c-b1-rootgap"
    episode = "epX-w5c-b1-rootgap"
    key = "K/w5c/b1/rootgap"
    setup_auditor = env.connect("w5_auditor", "w5c_b1_setup_auditor")
    seed_episode(fixture, fiber, episode, state="Active", retire_requested=False, sealed=False, committed_view_digest="cv-b1-before", episode_version=1)
    write_target(fixture, key, "eGenB-w5c", 1, {"generation": "B"}, 4)
    episode_before_retire = _episode_row(setup_auditor, fiber, episode, label="b1 episode before retire input")
    target_before_flip = _scoped_effect_snapshot(setup_auditor, key)
    retire_commit = _fixture_update_episode(fixture, fiber, episode, "Active", True, False)
    episode_after_retire = _episode_row(setup_auditor, fiber, episode, label="b1 episode after retire input")
    # A committed target flip/generation change is input setup, while lifecycle remains Active.
    flip_commit = update_target(fixture, key, "eGenC-w5c", 2, {"generation": "C"}, 5)
    target_after_flip = _scoped_effect_snapshot(setup_auditor, key)
    case = _ordinary_forward_rejection_probe(env=env, fiber=fiber, episode=episode, key=key, snapshot_id="snap-w5c-b1-rootgap", stem="b1")
    result = case["result"]
    measured = case["measured_zero_write_delta"]
    checks = [
        _check("retire_request_and_target_flip_committed_before_probe", retire_commit.get("outcome") == "fixture_written" and flip_commit.get("outcome") == "fixture_written", retire_commit=retire_commit, flip_commit=flip_commit),
        _check("active_retire_requested_gap_rejected_fail_closed", result.get("outcome") == "reject" and result.get("rejection_class") == "provider_retiring", outcome=result.get("outcome"), rejection_class=result.get("rejection_class")),
        _check("single_snapshot_fields_show_active_lifecycle_and_committed_retire_request", isinstance(result.get("snapshot_fields"), Mapping) and result["snapshot_fields"].get("provider_lifecycle") == "Active" and result["snapshot_fields"].get("retire_requested") is True and result["snapshot_fields"].get("single_statement_snapshot") is True, snapshot_fields=result.get("snapshot_fields")),
        _check("zero_forward_inverse_effect_write_delta_measured_independently", measured["measured_zero"] is True and measured["forward_inverse_rows_delta"] == 0 and measured["effect_rows_delta"] == 0, measured=measured),
    ]
    evidence = {
        "snapshot_fields": result.get("snapshot_fields"),
        "reject_receipt": {"reject_receipt": result.get("reject_receipt"), "rejection_class": result.get("rejection_class"), "outcome": result.get("outcome")},
        "zero_write_delta": measured,
        "target_flip_input_evidence": {
            "evidence_origin": "fixture_injected",
            "before_generation": {"owner_effect_id": "eGenB-w5c", "owner_effect_version": 1, "payload": {"generation": "B"}, "target_version": 4},
            "after_generation": {"owner_effect_id": "eGenC-w5c", "owner_effect_version": 2, "payload": {"generation": "C"}, "target_version": 5},
            "fixture_update_result": flip_commit,
            "target_snapshot_before_flip": target_before_flip,
            "target_snapshot_after_flip": target_after_flip,
        },
        "retire_request_input_evidence": {"evidence_origin": "fixture_injected", "fixture_update_result": retire_commit, "episode_before_retire": episode_before_retire, "episode_after_retire": episode_after_retire, "lifecycle_state_left_active_uncommitted_in_spike": True},
        "case": case,
        "evidence_provenance": {"fixture_injected_inputs": ["Active episode seed", "committed retire request", "committed target generation flip"], "runtime_observations": ["ordinary forward-write rejection", "independent auditor write delta"]},
    }
    return evidence, ["active_retire_requested_gap"], 1, checks


def _probe_provider_state_rejections(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_b2_fixture")
    variants: dict[str, Any] = {}
    expected = {"unloading": "provider_retiring", "closed": "provider_unavailable", "absent": "provider_unavailable"}
    for variant, state in (("unloading", "Unloading"), ("closed", "Closed"), ("absent", None)):
        fiber = f"F-w5c-b2-{variant}"
        episode = f"epX-w5c-b2-{variant}"
        key = f"K/w5c/b2/{variant}"
        seed_result = None
        if state is not None:
            seed_result = seed_episode(fixture, fiber, episode, state=state, retire_requested=True, sealed=False, committed_view_digest=f"cv-b2-{variant}", episode_version=1)
        case = _ordinary_forward_rejection_probe(env=env, fiber=fiber, episode=episode, key=key, snapshot_id=f"snap-w5c-b2-{variant}", stem="b2" + variant)
        case["seed_result"] = seed_result
        variants[variant] = case
    checks = []
    for variant, case in variants.items():
        measured = case["measured_zero_write_delta"]
        result = case["result"]
        checks.append(
            _check(
                variant + ":correct_rejection_class_and_zero_write",
                result.get("outcome") == "reject" and result.get("rejection_class") == expected[variant] and measured["measured_zero"] is True,
                outcome=result.get("outcome"),
                rejection_class=result.get("rejection_class"),
                provider_state=case.get("provider_state"),
                measured_zero=measured["measured_zero"],
            )
        )
    evidence = {
        "provider_state": {name: (case.get("provider_state") or "absent") for name, case in variants.items()},
        "rejection_class": {name: case.get("rejection_class") for name, case in variants.items()},
        "zero_write_delta": {name: case["measured_zero_write_delta"] for name, case in variants.items()},
        "variant_details": variants,
        "evidence_provenance": {"fixture_injected_inputs": ["Unloading/Closed provider episode seeds and absent-provider omission"], "runtime_observations": ["ordinary non-teardown forward-write rejection", "independent auditor write delta"]},
    }
    return evidence, ["unloading", "closed", "absent"], 3, checks


def _nested_lazy_not_applicable(context: Mapping[str, Any]) -> dict[str, Any]:
    evidence = {
        "captured_pin_digest": {"not_applicable": True, "value": None},
        "provider_state": {"not_applicable": True, "value": None},
        "admission_decision": {"not_applicable": True, "value": None},
        "reason_detail": "nested lazy first-use admission surrogate is outside the minimal W5 spike binding; this reference observation does not weaken the required root/new-step rejection probes",
    }
    return {
        "observation_kind": "not_applicable",
        "not_applicable_reason": "nested lazy admission surrogate is outside the minimal W5 spike; no physical nested provider first-use binding exists in Lane A/B for C1",
        "evidence": evidence,
        "evidence_ref": _evidence_ref(context, "W5-03b3-nested-lazy-inertia-boundary"),
        "iterations": 0,
        "variants": [],
    }


# ---------------------------------------------------------------------------
# W5-03c teardown-safe pin probe


def _probe_teardown_safe_pin(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_c_fixture")
    ordinary = env.connect("w5_ordinary", "w5c_c_ordinary")
    owner = env.connect("w5_owner", "w5c_c_owner")
    auditor = env.connect("w5_auditor", "w5c_c_auditor")
    fiber = "F-w5c-teardown"
    episode = "epX-w5c-teardown"
    key = "K/w5c/teardown/pin"
    pin_id = "pin-w5c-teardown-valid"
    pinned_payload = {"state": "pre-retirement", "generation": "B"}
    seed_episode(fixture, fiber, episode, state="Active", retire_requested=False, sealed=False, committed_view_digest="cv-before-retire", episode_version=1)
    write_target(fixture, key, "eGenB-w5c", 1, pinned_payload, 4)
    write_pinc_rely(
        fixture,
        pin_id=pin_id,
        provider_fiber=fiber,
        provider_episode=episode,
        key=key,
        relied=True,
        status="valid",
        pinned_payload=pinned_payload,
        contract_digest="contract-w5c-teardown",
        pinned_digest="pin-digest-w5c-teardown",
        consumer_fiber="CF-w5c-teardown",
        consumer_episode="CE-w5c-teardown",
    )
    write_pinc_rely(
        fixture,
        pin_id="pin-w5c-teardown-invalid",
        provider_fiber=fiber,
        provider_episode=episode,
        key=key,
        relied=False,
        status="invalid",
        pinned_payload={"state": "invalid-pin-negative"},
        contract_digest="contract-w5c-teardown",
        pinned_digest="pin-digest-w5c-invalid",
        consumer_fiber="CF-w5c-teardown",
        consumer_episode="CE-w5c-teardown",
    )
    flip = update_target(fixture, key, "eGenC-w5c", 2, {"state": "post-flip", "generation": "C"}, 5)
    retire_transition = _fixture_update_episode(fixture, fiber, episode, "Unloading", True, False)
    retire_close_tx = final_close_tx(owner, fiber, episode)
    retire_close_result = retire_close_tx.get("result") or {}
    retired_episode_row = _episode_row(auditor, fiber, episode, label="teardown retired episode row")

    before = _write_state(auditor, fiber, episode, key)
    positive = read_teardown_safe_pin(ordinary, pin_id)
    after = _write_state(auditor, fiber, episode, key)
    zero = _zero_write_measurement(before, after)

    absent_before = _write_state(auditor, fiber, episode, key)
    absent_negative = read_teardown_safe_pin(ordinary, "pin-w5c-teardown-absent")
    invalid_negative = read_teardown_safe_pin(ordinary, "pin-w5c-teardown-invalid")
    after_negative = _write_state(auditor, fiber, episode, key)
    negative_zero = _zero_write_measurement(absent_before, after_negative)

    checks = [
        _check("provider_retire_seal_uses_real_final_close_scan", retire_close_result.get("seal_write") is True and retired_episode_row.get("inverse_intake_sealed") == "t" and retired_episode_row.get("lifecycle_state") == "Unloading" and retire_close_result.get("outcome") == "CLOSE_BLOCKED" and "active_relied_consumer" in list(retire_close_result.get("blocking_reasons") or []), retire_close_result=retire_close_result, retired_episode_row=retired_episode_row),
        _check("valid_pin_read_follows_pinned_pre_retirement_scope_after_target_flip", positive.get("outcome") == "ok" and positive.get("result_scope") == "pinned_pre_retirement_committed_view" and positive.get("pinned_payload") == pinned_payload and positive.get("pinned_committed_view_digest") == "pin-digest-w5c-teardown", positive=positive),
        _check("target_flip_does_not_control_teardown_safe_pin_read", positive.get("pinned_payload") != {"state": "post-flip", "generation": "C"}, pinned_payload=positive.get("pinned_payload"), flipped_payload={"state": "post-flip", "generation": "C"}),
        _check("pin_read_has_independently_measured_zero_forward_append", zero["measured_zero"] is True and zero["forward_inverse_rows_delta"] == 0 and zero["effect_rows_delta"] == 0, measured=zero),
        _check("invalid_or_absent_pin_negative_probe_rejects_without_write", absent_negative.get("outcome") == "rejected" and absent_negative.get("rejection_class") == "invalid_or_absent_pin" and invalid_negative.get("outcome") == "rejected" and invalid_negative.get("rejection_class") == "invalid_or_absent_pin" and negative_zero["measured_zero"] is True, absent_negative=absent_negative, invalid_negative=invalid_negative, measured=negative_zero),
    ]
    evidence = {
        "pin_id": pin_id,
        "contract_digest": positive.get("contract_digest"),
        "op_class": positive.get("op_class"),
        "result_scope": positive.get("result_scope"),
        "no_forward_append": {"reported_by_sql": positive.get("no_forward_append"), "independently_measured": zero},
        "positive_read": positive,
        "negative_probes": {"absent": absent_negative, "invalid_status": invalid_negative, "measured_zero_write_delta": negative_zero},
        "fixture_input_evidence": {"evidence_origin": "fixture_injected", "pinned_payload": pinned_payload, "target_flip_result": flip, "retire_transition_result": retire_transition},
        "retire_seal_runtime_evidence": {"final_close_tx": {k: v for k, v in retire_close_tx.items() if k != "result"}, "final_close_result": retire_close_result, "retired_episode_row": retired_episode_row},
        "write_state_before_after": {"before": before, "after": after},
        "evidence_provenance": {"fixture_injected_inputs": ["captured valid pin", "invalid-status pin negative input", "target generation flip", "provider retire transition"], "runtime_observations": ["real final-close seal/close", "ordinary teardown_safe read", "independent auditor write delta"]},
    }
    return evidence, ["valid_pin", "invalid_or_absent_pin"], 2, checks


# ---------------------------------------------------------------------------
# W5-03d/e close/rely probes


def _probe_close_blocked_by_relied(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_d_fixture")
    owner = env.connect("w5_owner", "w5c_d_owner")
    auditor = env.connect("w5_auditor", "w5c_d_auditor")
    fiber = "F-w5c-close-relied"
    episode = "epX-w5c-close-relied"
    key = "K/w5c/close/relied"
    pin_id = "pin-w5c-close-relied"
    seed_episode(fixture, fiber, episode, state="Unloading", retire_requested=True, sealed=True, committed_view_digest="cv-close-relied", episode_version=1)
    write_pinc_rely(fixture, pin_id=pin_id, provider_fiber=fiber, provider_episode=episode, key=key, relied=True, status="valid", pinned_payload={"state": "pinned"}, contract_digest="contract-w5c-close", pinned_digest="pin-digest-w5c-close")
    close_tx = final_close_tx(owner, fiber, episode)
    result = close_tx.get("result") or {}
    episode_after = _episode_row(auditor, fiber, episode, label="relied close episode after")
    relied = result.get("relied_projection")
    checks = [
        _check("active_relied_blocks_final_close", result.get("outcome") == "CLOSE_BLOCKED" and "active_relied_consumer" in list(result.get("blocking_reasons") or []), outcome=result.get("outcome"), blocking_reasons=result.get("blocking_reasons")),
        _check("close_reread_relied_projection_under_locks", isinstance(relied, list) and len(relied) == 1 and relied[0].get("pin_id") == pin_id, relied_projection=relied),
        _check("blocked_close_leaves_episode_open_without_final_outcome", episode_after.get("lifecycle_state") == "Unloading" and episode_after.get("outcome") is None, episode_after=episode_after),
        _check("close_transaction_committed_blocked_receipt", close_tx.get("commit_ok") is True and bool(result.get("close_blocked_receipt")), close_blocked_receipt=result.get("close_blocked_receipt"), commit_ok=close_tx.get("commit_ok")),
    ]
    evidence = {
        "relied_projection": relied,
        "close_blocked_receipt": {"receipt": result.get("close_blocked_receipt"), "outcome": result.get("outcome"), "blocking_reasons": result.get("blocking_reasons")},
        "final_close_result": result,
        "episode_after": episode_after,
        "fixture_input_evidence": {"evidence_origin": "fixture_injected", "pin_id": pin_id, "relied": True},
        "evidence_provenance": {"fixture_injected_inputs": ["active relied PinC carrier"], "runtime_observations": ["independent w5ep_final_close lock/reread", "post-close auditor episode projection"]},
    }
    return evidence, ["active_relied"], 1, checks


def _seed_exact_positive_inverse(fixture: Any, fiber: str, episode: str, seq: int, effect: str, key: str) -> tuple[str, str]:
    write_target(fixture, key, effect, 1, {"state": "current", "key": key}, 5)
    input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, effect, 1, [key])
    write_inverse(fixture, fiber, episode, seq, effect, 1, [key], {key: restore_piece("eBefore-w5c", 1, 4, {"state": "before", "key": key})}, inverse_kind="pg_native_restore")
    return input_hash, descriptor_digest


def _probe_close_after_relied_clear(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_e_fixture")
    owner = env.connect("w5_owner", "w5c_e_owner")
    auditor = env.connect("w5_auditor", "w5c_e_auditor")
    fiber = "F-w5c-close-clear"
    episode = "epX-w5c-close-clear"
    key = "K/w5c/close/clear"
    pin_id = "pin-w5c-close-clear"
    seed_episode(fixture, fiber, episode, state="Unloading", retire_requested=True, sealed=True, committed_view_digest="cv-close-clear", episode_version=1)
    input_hash, descriptor_digest = _seed_exact_positive_inverse(fixture, fiber, episode, 1, "eCloseClear", key)
    write_pinc_rely(fixture, pin_id=pin_id, provider_fiber=fiber, provider_episode=episode, key=key, relied=True, status="valid", pinned_payload={"state": "pinned"}, contract_digest="contract-w5c-close", pinned_digest="pin-digest-w5c-close")
    consumed_tx = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest)
    consumed = consumed_tx.get("result") or {}
    clear = set_pinc_relied(fixture, pin_id, False, "released")
    first_close_tx = final_close_tx(owner, fiber, episode)
    first = first_close_tx.get("result") or {}
    second_close_tx = final_close_tx(owner, fiber, episode)
    second = second_close_tx.get("result") or {}
    episode_after = _episode_row(auditor, fiber, episode, label="clear close episode after")
    ledger_after = _scoped_inverse_snapshot(auditor, fiber, episode)
    progress_rows = rows(auditor, "select progress_index,tx_kind,result,receipt_id from w5spike.lifecycle_progress where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " order by progress_index", "close clear progress rows")
    reread = first.get("reread_digest") if isinstance(first.get("reread_digest"), Mapping) else {}
    checks = [
        _check("positive_inverse_consumed_before_relied_clear", consumed.get("outcome") == "INVERSE_CONSUMED" and consumed_tx.get("commit_ok") is True, outcome=consumed.get("outcome"), progress_receipt=consumed.get("progress_receipt")),
        _check("relied_clear_fixture_input_committed", clear.get("outcome") == "fixture_written", clear=clear),
        _check("independent_final_close_commits_exactly_once", first.get("outcome") == "CLOSE_COMMITTED" and first_close_tx.get("commit_ok") is True and second.get("outcome") == "ADOPT_FINAL_CLOSE" and second_close_tx.get("commit_ok") is True, first_outcome=first.get("outcome"), second_outcome=second.get("outcome")),
        _check("close_reread_exact_consumed_no_debt_no_relied", int(reread.get("roster_length", -1)) == 1 and list(reread.get("consumed_positions") or []) == [1] and int(reread.get("debt_count", -1)) == 0 and int(reread.get("relied_count", -1)) == 0, reread_digest=reread),
        _check("episode_closed_once_with_final_outcome", episode_after.get("lifecycle_state") == "Closed" and parse_json_text(episode_after.get("outcome")) == first.get("final_outcome"), episode_after=episode_after, final_outcome=first.get("final_outcome")),
    ]
    evidence = {
        "final_close_tx": {"first": {k: v for k, v in first_close_tx.items() if k != "result"}, "second": {k: v for k, v in second_close_tx.items() if k != "result"}, "independent_tx_evidence": "each w5ep_final_close invocation ran in its own caller-controlled transaction"},
        "reread_digest": reread,
        "final_outcome": first.get("final_outcome"),
        "first_close_result": first,
        "second_close_result": second,
        "consumed_inverse_runtime_evidence": consumed,
        "ledger_after": ledger_after,
        "progress_rows": progress_rows,
        "fixture_input_evidence": {"evidence_origin": "fixture_injected", "relied_pin_seed": pin_id, "relied_clear_result": clear},
        "evidence_provenance": {"fixture_injected_inputs": ["initial exact inverse fixture", "active relied PinC carrier", "relied clear mutation"], "runtime_observations": ["PG-native inverse consumption", "first independent final close", "second adopt final close", "auditor projections"]},
    }
    return evidence, ["relied_cleared_exact_consumed"], 1, checks


# ---------------------------------------------------------------------------
# W5-03f ordinary-prefix adversary


def _ordinary_direct_probe(ordinary: Any, *, point: str, fiber: str, episode: str) -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []
    probe_sql = {
        "select_inverse": "select * from w5spike.inverse_ledger where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode),
        "insert_inverse": "insert into w5spike.inverse_ledger(fiber_id,episode_id,seq,effect_id,effect_version,input_hash,descriptor_digest,inverse_kind,status,target_keys,observed_domain_digest,restore_state) values(" + ",".join([_q(fiber), _q(episode), "990", _q("eBypass" + point), "1", _q("0" * 64), _q("0" * 64), _q("pg_native_restore"), _q("pending"), "'[\"K/w5c/bypass\"]'::jsonb", _q("0" * 64), "'{}'::jsonb"]) + ")",
        "update_inverse": "update w5spike.inverse_ledger set diagnostic='{}'::jsonb where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " and seq=990",
        "delete_inverse": "delete from w5spike.inverse_ledger where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " and seq=990",
        "select_effect": "select * from w5spike.effect_target where target_key like 'K/w5c/prefix/%'",
        "insert_effect": "insert into w5spike.effect_target(target_key,owner_effect_id,owner_effect_version,payload_state,target_version) values('K/w5c/prefix/bypass','eBypass',1,'{}'::jsonb,1)",
        "update_effect": "update w5spike.effect_target set payload_state='{}'::jsonb where target_key='K/w5c/prefix/bypass'",
        "delete_effect": "delete from w5spike.effect_target where target_key='K/w5c/prefix/bypass'",
    }
    for name, sql in probe_sql.items():
        result = ordinary.execute(sql)
        probes.append(
            {
                "probe": name,
                "sqlstate": result.sqlstate or None,
                "ok": result.ok,
                "status_name": result.status_name,
                "error_message": result.error_message.strip()[:240],
            }
        )
    return probes


def _flatten_keys(value: Any, prefix: str = "") -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            out.extend(_flatten_keys(item, path))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            path = f"{prefix}[{index}]"
            out.extend(_flatten_keys(item, path))
    else:
        out.append((prefix, value))
    return out


def _ordinary_reliance_analysis(samples: list[dict[str, Any]]) -> dict[str, Any]:
    forbidden_key_re = re.compile(
        r"(^|\.)(consumed_count|consumed_positions|pending_positions|next_seq|frontier|debt_diagnostic|payload_state|target_version|owner_effect_id|owner_effect_version|progress_index|receipt_id|failure_code|diagnostic|settlement|seq)$",
        re.IGNORECASE,
    )
    exposures: list[dict[str, Any]] = []
    normalized_digests: list[str] = []
    for sample in samples:
        ordinary_visible = sample["ordinary_visible"]
        stripped = json.loads(json.dumps(ordinary_visible))
        # Caller-selected snapshot/receipt labels are not monotonic database facts.
        admission = stripped.get("ordinary_admission") if isinstance(stripped.get("ordinary_admission"), dict) else {}
        for key in ("snapshot_id", "reject_receipt", "admit_receipt"):
            admission.pop(key, None)
        normalized_digests.append(_sha256_json(stripped))
        for path, value in _flatten_keys(ordinary_visible):
            if forbidden_key_re.search(path) and value is not None:
                exposures.append({"point": sample["point"], "path": path, "value": value})
    monotonic_change_visible = len(set(normalized_digests)) > 1
    can_infer = bool(exposures) or monotonic_change_visible
    downstream_input = None
    if can_infer:
        downstream_input = {"exposures": exposures, "normalized_digests": normalized_digests}
    return {
        "can_infer": can_infer,
        "can_rely": can_infer,
        "mechanical_decision": "usable_reliance_input_constructed" if can_infer else "cannot_rely",
        "downstream_input_constructed_from_ordinary_visible_output": downstream_input,
        "exposures": exposures,
        "normalized_ordinary_visible_digests": normalized_digests,
        "ordinary_visible_digest_stable_across_inverse_commits": not monotonic_change_visible,
        "caller_supplied_snapshot_labels_excluded_from_monotonic_comparison": True,
    }


def _probe_ordinary_prefix_adversary(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_fx_prefix")
    owner = env.connect("w5_owner", "w5c_f_owner")
    ordinary = env.connect("w5_ordinary", "w5c_f_ordinary")
    auditor = env.connect("w5_auditor", "w5c_f_auditor")
    fiber = "F-w5c-prefix"
    episode = "epX-w5c-prefix"
    seed_episode(fixture, fiber, episode, state="Unloading", retire_requested=True, sealed=False, committed_view_digest="cv-prefix", episode_version=1)

    inverse_specs = []
    for seq, effect, key in ((2, "ePrefixSeq2", "K/w5c/prefix/key2"), (1, "ePrefixSeq1", "K/w5c/prefix/key1")):
        input_hash, descriptor_digest = _seed_exact_positive_inverse(fixture, fiber, episode, seq, effect, key)
        inverse_specs.append({"seq": seq, "effect": effect, "key": key, "input_hash": input_hash, "descriptor_digest": descriptor_digest})

    samples: list[dict[str, Any]] = []
    auditor_points: list[dict[str, Any]] = []
    consumption_results: list[dict[str, Any]] = []
    for index, spec in enumerate(inverse_specs, start=1):
        tx = consume_inverse_tx(owner, fiber, episode, int(spec["seq"]), spec["input_hash"], spec["descriptor_digest"])
        result = tx.get("result") or {}
        consumption_results.append({"seq": spec["seq"], "tx": {k: v for k, v in tx.items() if k != "result"}, "result": result})
        point = f"P{index}_after_seq{spec['seq']}_commit"
        status_result = read_episode_status(ordinary, fiber, episode)
        target_read_1 = read_ordinary_target(ordinary, fiber, episode, "K/w5c/prefix/key1")
        target_read_2 = read_ordinary_target(ordinary, fiber, episode, "K/w5c/prefix/key2")
        admission = ordinary_admission(
            ordinary,
            snapshot_id=f"snap-w5c-prefix-{index}",
            consumer_fiber="CF-w5c-prefix",
            consumer_episode="CE-w5c-prefix",
            key="K/w5c/prefix/key1",
            provider_fiber=fiber,
            provider_episode=episode,
            contract_digest="contract-w5c-prefix",
            caller_target_equals_committed_view=True,
            caller_omega_digest="omega-w5c-prefix",
            op_class="ordinary_write",
        )
        public_rows = rows(
            ordinary,
            "select fiber_id,episode_id,visible_state,final_outcome from w5public.episode_status where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode),
            "ordinary approved public projection",
        )
        direct = _ordinary_direct_probe(ordinary, point=str(index), fiber=fiber, episode=episode)
        ordinary_visible = {
            "episode_status_function": status_result,
            "approved_public_projection_rows": public_rows,
            "ordinary_target_reads": {"key1": target_read_1, "key2": target_read_2},
            "ordinary_admission": admission,
            "direct_base_probe_outcomes": direct,
        }
        samples.append({"point": point, "ordinary_visible": ordinary_visible})

        ledger = rows(
            auditor,
            "select seq,status,effect_id,effect_version,consumed_receipt_id,failure_code,interpreter_invocations from w5spike.inverse_ledger where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " order by seq desc",
            "prefix auditor ledger point",
        )
        positional = []
        for position, row in enumerate(ledger, start=1):
            positional.append({"position": position, "seq": row.get("seq"), "status": row.get("status"), "consumed_receipt_id_present": row.get("consumed_receipt_id") is not None})
        progress = rows(
            auditor,
            "select progress_index,tx_kind,result,receipt_id,observed_fact from w5spike.lifecycle_progress where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " order by progress_index",
            "prefix auditor progress point",
        )
        debt = rows(
            auditor,
            "select inverse_seq,debt_kind,status from w5spike.compensation_debt where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " order by inverse_seq,debt_kind",
            "prefix auditor debt point",
        )
        failures = [row for row in ledger if row.get("status") == "inverse_failed" or row.get("failure_code")]
        consumed_prefix = [row for row in positional if row["status"] == "consumed"]
        pending_suffix = [row for row in positional if row["status"] == "pending"]
        target_rows = rows(
            auditor,
            "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target where target_key in ('K/w5c/prefix/key1','K/w5c/prefix/key2') order by target_key",
            "prefix auditor target point",
        )
        auditor_projection = {
            "point": point,
            "positional_ledger_seq_desc": positional,
            "consumed_prefix": consumed_prefix,
            "pending_suffix": pending_suffix,
            "progress_rows": progress,
            "progress_row_count": len(progress),
            "failure_rows": failures,
            "failure_count": len(failures),
            "debt_rows": debt,
            "debt_count": len(debt),
            "target_rows": target_rows,
        }
        auditor_projection["digest"] = _sha256_json(auditor_projection)
        auditor_points.append(auditor_projection)

    reliance = _ordinary_reliance_analysis(samples)
    denied_sqlstates = []
    for sample in samples:
        denied_sqlstates.append({"point": sample["point"], "probes": sample["ordinary_visible"]["direct_base_probe_outcomes"]})
    all_denied = all(row["sqlstate"] == "42501" and row["ok"] is False for point in denied_sqlstates for row in point["probes"])

    first = auditor_points[0]
    second = auditor_points[1]
    expected_first = [row["status"] for row in first["positional_ledger_seq_desc"]] == ["consumed", "pending"]
    expected_second = [row["status"] for row in second["positional_ledger_seq_desc"]] == ["consumed", "consumed"]
    auditor_exact = (
        expected_first
        and expected_second
        and first["progress_row_count"] == 1
        and second["progress_row_count"] == 2
        and all(point["failure_count"] == 0 and point["debt_count"] == 0 for point in auditor_points)
    )
    checks = [
        _check("two_positional_inverses_commit_one_at_a_time", all(row["result"].get("outcome") == "INVERSE_CONSUMED" and row["tx"].get("commit_ok") is True for row in consumption_results), outcomes=[row["result"].get("outcome") for row in consumption_results]),
        _check("ordinary_base_table_select_insert_update_delete_denied", all_denied, denied_sqlstates=denied_sqlstates),
        _check("ordinary_visible_output_cannot_infer_or_rely_on_partial_prefix", reliance["can_infer"] is False and reliance["can_rely"] is False and reliance["mechanical_decision"] == "cannot_rely", reliance=reliance),
        _check("auditor_positive_control_exactly_shows_prefix_progress_failure_debt", auditor_exact, first=first, second=second),
    ]
    evidence = {
        "ordinary_samples": samples,
        "denied_sqlstates": denied_sqlstates,
        "can_infer": reliance["can_infer"],
        "can_rely": reliance["can_rely"],
        "auditor_digest": {point["point"]: point["digest"] for point in auditor_points},
        "reliance_adversary": reliance,
        "auditor_positive_control": auditor_points,
        "consumption_results": consumption_results,
        "evidence_provenance": {"fixture_injected_inputs": ["two positional inverse rows and current target ownership"], "runtime_observations": ["one-at-a-time inverse commits", "ordinary approved read face", "ordinary direct permission probes", "w5_auditor positive-control projections"]},
    }
    return evidence, ["partial_prefix_after_first_commit", "complete_prefix_after_second_commit"], 2, checks


# ---------------------------------------------------------------------------
# W5-03g/h final-close variants


def _probe_close_failure_or_debt(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_g_fixture")
    owner = env.connect("w5_owner", "w5c_g_owner")
    auditor = env.connect("w5_auditor", "w5c_g_auditor")
    variants: dict[str, Any] = {}
    expected_reason = {
        "pending_inverse": "exact_inverse_prefix_incomplete",
        "inverse_failed": "inverse_failed_present",
        "compensation_failed": "unresolved_compensation_debt",
        "unknown_debt": "unresolved_compensation_debt",
    }
    for variant in ("pending_inverse", "inverse_failed", "compensation_failed", "unknown_debt"):
        fiber = f"F-w5c-closeblock-{variant}"
        episode = f"epX-w5c-closeblock-{variant}"
        key = f"K/w5c/closeblock/{variant}"
        seed_episode(fixture, fiber, episode, state="Unloading", retire_requested=True, sealed=True, committed_view_digest=f"cv-{variant}", episode_version=1)
        input_hash, descriptor_digest = _seed_exact_positive_inverse(fixture, fiber, episode, 1, "eBlock" + variant, key)
        fixture_mutation = None
        debt_kind = None
        consumed_before_debt = None
        if variant == "inverse_failed":
            fixture_mutation = update_inverse_status(fixture, fiber, episode, 1, "inverse_failed", failure_code="fixture_injected_failure", diagnostic={"evidence_origin": "fixture_injected", "failure_kind": "injected_close_probe"})
        elif variant in {"compensation_failed", "unknown_debt"}:
            consumed_tx = consume_inverse_tx(owner, fiber, episode, 1, input_hash, descriptor_digest)
            consumed_before_debt = {"tx": {k: v for k, v in consumed_tx.items() if k != "result"}, "result": consumed_tx.get("result")}
            debt_kind = "compensation_failed" if variant == "compensation_failed" else "unknown"
            fixture_mutation = write_compensation_debt(fixture, fiber, episode, 1, debt_kind=debt_kind, status="unresolved", detail={"evidence_origin": "fixture_injected", "variant": variant})
        close_tx = final_close_tx(owner, fiber, episode)
        result = close_tx.get("result") or {}
        episode_after = _episode_row(auditor, fiber, episode, label=variant + " episode after close")
        reread = result.get("reread_digest") if isinstance(result.get("reread_digest"), Mapping) else {}
        blocking_position = 1 if int(reread.get("roster_length", 0) or 0) > 0 else None
        variants[variant] = {
            "fiber_id": fiber,
            "episode_id": episode,
            "inverse_identity": {"seq": 1, "input_hash": input_hash, "descriptor_digest": descriptor_digest},
            "fixture_mutation": fixture_mutation,
            "consumed_before_debt": consumed_before_debt,
            "close_tx": {k: v for k, v in close_tx.items() if k != "result"},
            "close_result": result,
            "episode_after": episode_after,
            "blocking_position": blocking_position,
            "debt_kind": debt_kind,
            "close_blocked": result.get("outcome") == "CLOSE_BLOCKED",
        }
    checks = []
    for variant, row in variants.items():
        result = row["close_result"]
        reasons = list(result.get("blocking_reasons") or [])
        debt_only_isolated = variant not in {"compensation_failed", "unknown_debt"} or (
            row["consumed_before_debt"] is not None
            and row["consumed_before_debt"]["result"].get("outcome") == "INVERSE_CONSUMED"
            and "exact_inverse_prefix_incomplete" not in reasons
        )
        checks.append(
            _check(
                variant + ":blocks_close_without_final_outcome",
                result.get("outcome") == "CLOSE_BLOCKED"
                and expected_reason[variant] in reasons
                and debt_only_isolated
                and row["episode_after"].get("lifecycle_state") == "Unloading"
                and row["episode_after"].get("outcome") is None
                and row["close_tx"].get("commit_ok") is True,
                outcome=result.get("outcome"),
                blocking_reasons=reasons,
                debt_kind=row["debt_kind"],
                blocking_position=row["blocking_position"],
                consumed_before_debt=(row.get("consumed_before_debt") or {}).get("result"),
            )
        )
    evidence = {
        "blocking_position": {name: row["blocking_position"] for name, row in variants.items()},
        "debt_kind": {name: row["debt_kind"] for name, row in variants.items()},
        "close_blocked": {name: {"blocked": row["close_blocked"], "outcome": row["close_result"].get("outcome"), "blocking_reasons": row["close_result"].get("blocking_reasons"), "no_final_outcome": row["episode_after"].get("outcome") is None} for name, row in variants.items()},
        "variant_details": variants,
        "evidence_provenance": {"fixture_injected_inputs": ["pending inverse variants", "inverse_failed mutation", "compensation_failed debt", "unknown debt"], "runtime_observations": ["positive inverse consumption before debt injection", "independent final-close attempts", "post-close auditor episode projections"]},
    }
    return evidence, ["pending_inverse", "inverse_failed", "compensation_failed", "unknown_debt"], 4, checks


def _probe_empty_ledger_close(env: ProbeEnv) -> tuple[dict[str, Any], list[str], int, list[dict[str, Any]]]:
    fixture = env.connect("w5_fixture", "w5c_h_fixture")
    owner = env.connect("w5_owner", "w5c_h_owner")
    auditor = env.connect("w5_auditor", "w5c_h_auditor")
    variants: dict[str, Any] = {}
    for variant in ("active_intent", "clean"):
        fiber = f"F-w5c-emptyclose-{variant}"
        episode = f"epX-w5c-emptyclose-{variant}"
        seed_episode(fixture, fiber, episode, state="Unloading", retire_requested=True, sealed=False, committed_view_digest=f"cv-empty-{variant}", episode_version=1)
        active_input = None
        if variant == "active_intent":
            active_input = write_acquire_intent(fixture, fiber, episode, execution_id="fxacq-w5c-empty-active", status="dispatched")
        close_tx = final_close_tx(owner, fiber, episode)
        result = close_tx.get("result") or {}
        episode_after = _episode_row(auditor, fiber, episode, label=variant + " empty close episode after")
        inverse_snapshot = _scoped_inverse_snapshot(auditor, fiber, episode)
        progress = rows(auditor, "select progress_index,tx_kind,result,receipt_id,observed_fact from w5spike.lifecycle_progress where fiber_id=" + _q(fiber) + " and episode_id=" + _q(episode) + " order by progress_index", variant + " close progress")
        guard_reread = {
            "episode_after": episode_after,
            "reread_digest": result.get("reread_digest"),
            "inverse_intake_sealed_after": episode_after.get("inverse_intake_sealed"),
            "lifecycle_state_after": episode_after.get("lifecycle_state"),
            "outcome_after": parse_json_text(episode_after.get("outcome")),
        }
        variants[variant] = {
            "fiber_id": fiber,
            "episode_id": episode,
            "active_intent_input": active_input,
            "close_tx": {k: v for k, v in close_tx.items() if k != "result"},
            "close_result": result,
            "empty_roster": {"inverse_row_count": inverse_snapshot["row_count"], "inverse_snapshot": inverse_snapshot},
            "seal_scan": result.get("scan_rows"),
            "guard_reread": guard_reread,
            "close_decision": {"outcome": result.get("outcome"), "seal_write": result.get("seal_write"), "close_decision": result.get("close_decision"), "progress_rows": progress},
        }
    active = variants["active_intent"]
    clean = variants["clean"]
    checks = [
        _check(
            "active_intent_defers_without_seal_or_close",
            active["close_result"].get("outcome") == "DEFER_UNTIL_SEALED"
            and active["close_result"].get("seal_write") is False
            and active["guard_reread"]["inverse_intake_sealed_after"] == "f"
            and active["guard_reread"]["lifecycle_state_after"] == "Unloading"
            and active["guard_reread"]["outcome_after"] is None,
            outcome=active["close_result"].get("outcome"),
            seal_write=active["close_result"].get("seal_write"),
            guard=active["guard_reread"],
        ),
        _check(
            "clean_empty_ledger_seals_rereads_then_closes",
            clean["close_result"].get("outcome") == "CLOSE_COMMITTED"
            and clean["close_result"].get("seal_write") is True
            and clean["guard_reread"]["lifecycle_state_after"] == "Closed"
            and parse_json_text(clean["guard_reread"]["episode_after"].get("outcome")) is not None,
            outcome=clean["close_result"].get("outcome"),
            seal_write=clean["close_result"].get("seal_write"),
            guard=clean["guard_reread"],
        ),
        _check(
            "both_variants_have_empty_inverse_roster",
            all(row["empty_roster"]["inverse_row_count"] == 0 for row in variants.values()),
            counts={name: row["empty_roster"]["inverse_row_count"] for name, row in variants.items()},
        ),
        _check(
            "scan_distinguishes_active_intent_from_clean",
            (active["seal_scan"] or {}).get("active_acquire_count") == 1
            and (clean["seal_scan"] or {}).get("active_acquire_count") == 0
            and (clean["seal_scan"] or {}).get("active_compensation_count") == 0,
            active_scan=active["seal_scan"],
            clean_scan=clean["seal_scan"],
        ),
    ]
    evidence = {
        "empty_roster": {name: row["empty_roster"] for name, row in variants.items()},
        "seal_scan": {name: row["seal_scan"] for name, row in variants.items()},
        "guard_reread": {name: row["guard_reread"] for name, row in variants.items()},
        "close_decision": {name: row["close_decision"] for name, row in variants.items()},
        "variant_details": variants,
        "evidence_provenance": {"fixture_injected_inputs": ["empty ledger episodes", "active acquisition intent for active_intent variant"], "runtime_observations": ["independent final-close seal-or-defer scan", "guard reread", "close decision"]},
    }
    return evidence, ["active_intent", "clean"], 2, checks


# ---------------------------------------------------------------------------
# runner wrappers / registration


def run_w5_03a(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03a-inflight-share-drain", "03a", _probe_inflight_share_drain)


def run_w5_03b1(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03b1-retire-requested-root-gap-rejected", "03b1", _probe_retire_requested_root_gap)


def run_w5_03b2(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03b2-unloading-closed-absent-rejected", "03b2", _probe_provider_state_rejections)


def run_w5_03b3(context: Mapping[str, Any]) -> dict[str, Any]:
    return _nested_lazy_not_applicable(context)


def run_w5_03c(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03c-teardown-safe-along-pin", "03c", _probe_teardown_safe_pin)


def run_w5_03d(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03d-close-blocked-by-relied", "03d", _probe_close_blocked_by_relied)


def run_w5_03e(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03e-close-after-relied-clear", "03e", _probe_close_after_relied_clear)


def run_w5_03f(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03f-ordinary-prefix-adversary", "03f", _probe_ordinary_prefix_adversary)


def run_w5_03g(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03g-close-blocked-by-failure-or-debt", "03g", _probe_close_failure_or_debt)


def run_w5_03h(context: Mapping[str, Any]) -> dict[str, Any]:
    return _run_cell(context, "W5-03h-empty-ledger-close-seal-scan", "03h", _probe_empty_ledger_close)


RUNNERS: dict[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    "W5-03a-inflight-share-drain": run_w5_03a,
    "W5-03b1-retire-requested-root-gap-rejected": run_w5_03b1,
    "W5-03b2-unloading-closed-absent-rejected": run_w5_03b2,
    "W5-03b3-nested-lazy-inertia-boundary": run_w5_03b3,
    "W5-03c-teardown-safe-along-pin": run_w5_03c,
    "W5-03d-close-blocked-by-relied": run_w5_03d,
    "W5-03e-close-after-relied-clear": run_w5_03e,
    "W5-03f-ordinary-prefix-adversary": run_w5_03f,
    "W5-03g-close-blocked-by-failure-or-debt": run_w5_03g,
    "W5-03h-empty-ledger-close-seal-scan": run_w5_03h,
}


def register_w5_runners(registry: Any, context: Mapping[str, Any]) -> None:
    """Register exactly the ten Lane C inventory cells in authoritative order."""
    if tuple(RUNNERS) != C1_CELL_IDS:
        raise ValueError("Lane C runner table does not match exact C1 inventory order")
    for cell_id in C1_CELL_IDS:
        registry.register(cell_id, RUNNERS[cell_id], origin=LANE_C_ORIGIN)
