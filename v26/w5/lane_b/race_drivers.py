"""Reusable W5 in-flight/reader race driver primitives.

The preferred physical binding is Lane A's additive scratch-only
``w5ordinary_forward_write`` runtime entrypoint: the holder connection calls it
inside a caller-controlled transaction, the entrypoint takes the provider
episode row ``FOR SHARE``, and the holder's COMMIT/ROLLBACK determines whether
forward inverse/effect rows land.  A separate harness-controlled waiter then
attempts ``FOR UPDATE`` on the same episode row.  If the Lane A entrypoint is
unavailable in an older checkout, the primitive can only run a lock-only
fallback and reports that binding gap structurally; it never patches Lane A or
uses fixture writes as runtime lifecycle evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
import sys
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import rows, scalar  # noqa: E402
from v26.w5.lane_a.pq_ctypes import sql_literal  # noqa: E402

try:  # Lane A additive interface; absent only in older concurrent working trees.
    from v26.w5.lane_a.control import ordinary_admission as _ordinary_admission  # noqa: E402
    from v26.w5.lane_a.control import ordinary_forward_write as _ordinary_forward_write  # noqa: E402
except ImportError:  # pragma: no cover - exercised only against a stale Lane A interface
    _ordinary_admission = None
    _ordinary_forward_write = None

RACE_PRIMITIVE_SCHEMA = "w5-lane-b-race-primitive-v1"
RUNTIME_BINDING_GAP = (
    "Lane A additive ordinary forward-write runtime entrypoint is unavailable in this checkout.  Direct base-table "
    "or w5fx writes would be fixture_injected/harness control facts, not runtime lifecycle writes, so only a "
    "lock-only fallback can be observed and W5-03a runtime landing evidence remains unbuildable without Lane A."
)
RUNTIME_BINDING_USED = (
    "Lane A w5ordinary_forward_write runtime entrypoint adapter used.  Evidence remains scratch-only single-key "
    "surrogate evidence; it is not production forward runtime, PinC, CAD, or multi-key/general write pipeline proof."
)


class RaceDriverError(RuntimeError):
    pass


def q(value: Any) -> str:
    return sql_literal(value)


def _backend_pid(conn: Any, label: str) -> int:
    value = scalar(conn, "select pg_backend_pid()::text", label + " backend pid")
    return int(value or "0")


def _episode_coordinate(conn: Any, fiber: str, episode: str, label: str) -> dict[str, Any]:
    found = rows(
        conn,
        "select ctid::text as ctid,xmin::text as xmin,xmax::text as xmax,fiber_id,episode_id,lifecycle_state "
        "from w5spike.episode where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode),
        label,
    )
    return found[0] if found else {"missing": True, "fiber_id": fiber, "episode_id": episode}


def _parse_pid_array(text: str | None) -> list[int]:
    if not text:
        return []
    return [int(item) for item in re.findall(r"\d+", text)]


def _safe_key_component(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.:/-]+", "-", value)


def default_race_target_key(fiber: str, episode: str, release: str) -> str:
    return "K/w5b/race/" + "/".join(_safe_key_component(part) for part in (fiber, episode, release))


def make_ordinary_forward_write_binding(
    *,
    key: str,
    snapshot_stem: str = "w5b-race",
    consumer_fiber: str = "Fc-w5b-race",
    consumer_episode: str = "epC-w5b-race",
    contract_digest: str = "contract-w5b-race",
    caller_omega_digest: str = "omega-w5b-race",
):
    """Return a Lane A runtime-entrypoint adapter suitable for ``forward_write``.

    The adapter intentionally performs no BEGIN/COMMIT itself.  It uses the
    deterministic scratch digest helpers inside Lane A's ``ordinary_forward_write``
    wrapper and leaves atomicity to the holder transaction controlled by this
    race primitive.
    """

    if _ordinary_forward_write is None:
        raise RaceDriverError("Lane A ordinary_forward_write control helper is unavailable")

    def binding(conn: Any, info: Mapping[str, Any]) -> dict[str, Any]:
        release = str(info["release"])
        snapshot_id = f"{snapshot_stem}-{release}"
        effect_id = "e-w5b-race-" + "-".join(
            _safe_key_component(str(part)) for part in (info["fiber_id"], info["episode_id"], release)
        )
        return _ordinary_forward_write(
            conn,
            snapshot_id=snapshot_id,
            consumer_fiber=consumer_fiber,
            consumer_episode=consumer_episode,
            key=key,
            provider_fiber=str(info["fiber_id"]),
            provider_episode=str(info["episode_id"]),
            forward_effect_id=effect_id,
            forward_effect_version=1,
            forward_payload={"race_driver": "lane_b", "release": release, "snapshot_id": snapshot_id},
            contract_digest=contract_digest,
            caller_target_equals_committed_view=True,
            caller_omega_digest=caller_omega_digest,
            op_class="ordinary_forward_write",
        )

    return binding


def lock_snapshot(observer: Any, *, holder_pid: int, waiter_pid: int) -> dict[str, Any]:
    pids = f"({holder_pid},{waiter_pid})"
    activity = rows(
        observer,
        "select pid,datname,usename,application_name,state,wait_event_type,wait_event,"
        "backend_xid::text as backend_xid,backend_xmin::text as backend_xmin,left(query,180) as query_prefix "
        "from pg_catalog.pg_stat_activity where pid in "
        + pids
        + " order by pid",
        "race activity snapshot",
    )
    locks = rows(
        observer,
        "select pid,locktype,coalesce(relation::regclass::text,'') as relation,page,tuple,virtualxid,transactionid::text as transactionid,"
        "mode,granted,fastpath,waitstart::text as waitstart "
        "from pg_catalog.pg_locks where pid in "
        + pids
        + " order by pid,locktype,mode,granted",
        "race lock snapshot",
    )
    blocking_text = scalar(observer, f"select pg_blocking_pids({waiter_pid})::text", "race blocking pids")
    return {
        "monotonic_ns": time.monotonic_ns(),
        "holder_pid": holder_pid,
        "waiter_pid": waiter_pid,
        "activity": activity,
        "locks": locks,
        "blocking_pids": _parse_pid_array(blocking_text),
        "blocking_pids_text": blocking_text,
    }


def analyze_wait_edge(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    holder_pid = int(snapshot["holder_pid"])
    waiter_pid = int(snapshot["waiter_pid"])
    blocking = [int(pid) for pid in snapshot.get("blocking_pids", [])]
    locks = list(snapshot.get("locks", []))
    holder_granted = [row for row in locks if int(row["pid"]) == holder_pid and row["granted"] == "t"]
    waiter_ungranted = [row for row in locks if int(row["pid"]) == waiter_pid and row["granted"] == "f"]
    tuple_pairs: list[dict[str, Any]] = []
    for wait_lock in waiter_ungranted:
        for hold_lock in holder_granted:
            if (
                wait_lock.get("locktype") == hold_lock.get("locktype") == "tuple"
                and wait_lock.get("relation") == hold_lock.get("relation")
                and wait_lock.get("page") == hold_lock.get("page")
                and wait_lock.get("tuple") == hold_lock.get("tuple")
            ):
                tuple_pairs.append({"holder_lock": hold_lock, "waiter_lock": wait_lock})

    waiter_activity = [row for row in snapshot.get("activity", []) if int(row["pid"]) == waiter_pid]
    waiter_waiting = bool(
        waiter_activity
        and (
            waiter_activity[0].get("wait_event_type") == "Lock"
            or holder_pid in blocking
        )
    )
    if tuple_pairs and holder_pid in blocking:
        attribution = "exact_single_row_tuple_wait_edge"
    elif waiter_waiting and holder_pid in blocking:
        attribution = "controlled_single_row_wait_edge_without_tuple_coordinate_visibility"
    else:
        attribution = "missing"
    return {
        "attribution": attribution,
        "waiter_blocking_pids_include_holder": holder_pid in blocking,
        "waiter_waiting_on_lock": waiter_waiting,
        "holder_granted_locks": holder_granted,
        "waiter_ungranted_locks": waiter_ungranted,
        "tuple_coordinate_pairs": tuple_pairs,
        "waiter_activity": waiter_activity[0] if waiter_activity else None,
    }


def sample_wait_edge(observer: Any, *, holder_pid: int, waiter_pid: int, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    snapshots: list[dict[str, Any]] = []
    first_edge: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        snapshot = lock_snapshot(observer, holder_pid=holder_pid, waiter_pid=waiter_pid)
        edge = analyze_wait_edge(snapshot)
        snapshot["edge"] = edge
        snapshots.append(snapshot)
        if edge["attribution"] != "missing":
            first_edge = edge
            break
        time.sleep(0.03)
    if first_edge is None and snapshots:
        first_edge = snapshots[-1]["edge"]
    retained = snapshots[:1]
    if len(snapshots) > 1:
        retained.append(snapshots[-1])
    return {
        "sample_count": len(snapshots),
        "timeout_s": timeout_s,
        "edge": first_edge or {"attribution": "missing", "reason": "no samples collected"},
        "retained_snapshots": retained,
    }


def scan_rows(observer: Any, fiber: str, episode: str, *, target_keys: tuple[str, ...] = ()) -> dict[str, Any]:
    acquire = rows(
        observer,
        "select execution_id,attempt,settlement_status from w5spike.acquire_intent where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " and settlement_status in ('planned','claimed','dispatched','unknown') order by execution_id,attempt",
        "post-drain acquire scan rows",
    )
    compensation = rows(
        observer,
        "select execution_id,attempt,inverse_seq,compensation_status from w5spike.compensation_intent where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " and compensation_status in ('planned','claimed','dispatched','unknown') order by execution_id,attempt",
        "post-drain compensation scan rows",
    )
    inverse = rows(
        observer,
        "select fiber_id,episode_id,seq,status,input_hash,inverse_kind,target_keys from w5spike.inverse_ledger where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " order by seq",
        "post-drain inverse scan rows",
    )
    key_filter = ""
    if target_keys:
        key_filter = " where target_key in (" + ",".join(q(key) for key in sorted(target_keys)) + ")"
    effects = rows(
        observer,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target"
        + key_filter
        + " order by target_key",
        "post-drain effect scan rows",
    )
    return {
        "scan_surface": "active intent scan plus committed inverse/effect rows visible after drain",
        "active_acquire_rows": acquire,
        "active_compensation_rows": compensation,
        "active_acquire_count": len(acquire),
        "active_compensation_count": len(compensation),
        "inverse_ledger_rows": inverse,
        "inverse_ledger_count": len(inverse),
        "effect_target_rows": effects,
        "effect_target_count": len(effects),
    }


def run_episode_share_update_wait(
    scratch: Any,
    *,
    fiber: str,
    episode: str,
    release: str,
    timeout_s: float = 5.0,
    stem: str = "race",
    forward_write: Any = None,
    target_keys: tuple[str, ...] = (),
    use_runtime_forward_write: bool = True,
    holder_role: str | None = None,
) -> dict[str, Any]:
    """Run one holder-FOR-SHARE / waiter-FOR-UPDATE controlled schedule.

    By default the holder uses Lane A's ``w5ordinary_forward_write`` runtime
    entrypoint as ``w5_ordinary``.  The entrypoint itself takes the episode row
    FOR SHARE inside the holder transaction.  ``forward_write`` may inject a
    custom adapter for Lane C probes; ``use_runtime_forward_write=False`` or an
    absent Lane A interface selects the honest lock-only fallback.
    """
    if release not in {"commit", "rollback"}:
        raise ValueError("release must be commit or rollback")

    runtime_adapter_preferred = False
    if forward_write is None and use_runtime_forward_write and _ordinary_forward_write is not None:
        if not target_keys:
            target_keys = (default_race_target_key(fiber, episode, release),)
        if len(target_keys) != 1:
            raise ValueError("the Lane A scratch forward-write surrogate supports exactly one target key")
        forward_write = make_ordinary_forward_write_binding(key=target_keys[0], snapshot_stem=f"w5b-{stem}-{fiber}-{episode}")
        runtime_adapter_preferred = True
    runtime_binding_active = callable(forward_write)
    selected_holder_role = holder_role or ("w5_ordinary" if runtime_binding_active else "postgres")

    holder = scratch.connect(selected_holder_role, f"w5b_{stem}_holder_{release}"[:60])
    waiter = scratch.connect("postgres", f"w5b_{stem}_waiter_{release}"[:60])
    observer = scratch.connect("postgres", f"w5b_{stem}_observer_{release}"[:60])
    holder_pid = _backend_pid(holder, "holder")
    waiter_pid = _backend_pid(waiter, "waiter")
    observer_pid = _backend_pid(observer, "observer")
    before_coordinate = _episode_coordinate(observer, fiber, episode, "before episode coordinate")
    inverse_before = rows(
        observer,
        "select fiber_id,episode_id,seq,status,input_hash,descriptor_digest,target_keys,observed_domain_digest,inverse_kind from w5spike.inverse_ledger where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " order by seq",
        "before inverse rows",
    )
    key_filter = ""
    if target_keys:
        key_filter = " where target_key in (" + ",".join(q(key) for key in sorted(target_keys)) + ")"
    effects_before = rows(
        observer,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target" + key_filter + " order by target_key",
        "before effect rows",
    )
    admission_before = rows(
        observer,
        "select snapshot_id,key,admission_decision,rejection_class,txid::text as txid from w5spike.w5_fixture_admission_snapshot where provider_fiber="
        + q(fiber)
        + " and provider_episode="
        + q(episode)
        + " order by snapshot_id",
        "before admission audit rows",
    )

    holder_ready = threading.Event()
    release_holder = threading.Event()
    waiter_started = threading.Event()
    holder_report: dict[str, Any] = {}
    waiter_report: dict[str, Any] = {}

    def holder_worker() -> None:
        try:
            begin = holder.execute("BEGIN")
            if callable(forward_write):
                forward_result: dict[str, Any] | None = None
                forward_exception: str | None = None
                try:
                    forward_result = forward_write(
                        holder,
                        {
                            "fiber_id": fiber,
                            "episode_id": episode,
                            "release": release,
                            "target_keys": list(target_keys),
                            "holder_lock": "FOR SHARE",
                        },
                    )
                except Exception as exc:  # noqa: BLE001 - preserve as probe fact
                    forward_exception = f"{type(exc).__name__}: {exc}"
                lock_facts = (forward_result or {}).get("lock_facts") if isinstance(forward_result, dict) else {}
                if not isinstance(lock_facts, dict):
                    lock_facts = {}
                holder_report.update(
                    {
                        "begin_ok": begin.ok,
                        "lock_ok": lock_facts.get("episode_lock_mode") == "FOR SHARE" and forward_exception is None,
                        "lock_status": (forward_result or {}).get("outcome") if isinstance(forward_result, dict) else "adapter_exception",
                        "lock_sqlstate": None,
                        "row_count": (forward_result or {}).get("forward_inverse_rows", 0) if isinstance(forward_result, dict) else 0,
                        "declared_lock_mode": lock_facts.get("episode_lock_mode", "FOR SHARE"),
                        "runtime_entrypoint": "w5spike.w5ordinary_forward_write",
                        "forward_write_result": forward_result,
                        "forward_write_exception": forward_exception,
                    }
                )
            else:
                lock = holder.execute(
                    "select fiber_id,episode_id,lifecycle_state from w5spike.episode where fiber_id="
                    + q(fiber)
                    + " and episode_id="
                    + q(episode)
                    + " FOR SHARE"
                )
                holder_report.update(
                    {
                        "begin_ok": begin.ok,
                        "lock_ok": lock.ok,
                        "lock_status": lock.status_name,
                        "lock_sqlstate": lock.sqlstate,
                        "row_count": len(lock.rows),
                        "declared_lock_mode": "FOR SHARE",
                        "runtime_entrypoint": None,
                        "forward_write_result": None,
                        "forward_write_exception": None,
                    }
                )
            holder_ready.set()
            if holder_report.get("lock_ok") or holder_report.get("forward_write_result") is not None:
                release_holder.wait(timeout_s + 2.0)
            outcome = holder.execute("COMMIT" if release == "commit" else "ROLLBACK")
            holder_report.update({"release_ok": outcome.ok, "release_status": outcome.status_name, "release_sqlstate": outcome.sqlstate})
        except Exception as exc:  # noqa: BLE001 - reported as harness infrastructure detail
            holder_report["exception"] = f"{type(exc).__name__}: {exc}"
            holder_ready.set()

    def waiter_worker() -> None:
        try:
            waiter_started.set()
            begin = waiter.execute("BEGIN")
            lock = waiter.execute(
                "select fiber_id,episode_id,lifecycle_state from w5spike.episode where fiber_id="
                + q(fiber)
                + " and episode_id="
                + q(episode)
                + " FOR UPDATE"
            )
            waiter_report.update(
                {
                    "begin_ok": begin.ok,
                    "lock_ok": lock.ok,
                    "lock_status": lock.status_name,
                    "lock_sqlstate": lock.sqlstate,
                    "row_count": len(lock.rows),
                    "declared_lock_mode": "FOR UPDATE",
                }
            )
            outcome = waiter.execute("COMMIT")
            waiter_report.update({"release_ok": outcome.ok, "release_status": outcome.status_name, "release_sqlstate": outcome.sqlstate})
        except Exception as exc:  # noqa: BLE001
            waiter_report["exception"] = f"{type(exc).__name__}: {exc}"
            waiter_started.set()

    holder_thread = threading.Thread(target=holder_worker, name=f"w5b-holder-{release}", daemon=True)
    waiter_thread = threading.Thread(target=waiter_worker, name=f"w5b-waiter-{release}", daemon=True)
    started_ns = time.monotonic_ns()
    holder_thread.start()
    if not holder_ready.wait(timeout_s):
        release_holder.set()
        holder_thread.join(1.0)
        raise RaceDriverError("holder did not report ready before deadline")
    waiter_thread.start()
    waiter_started.wait(1.0)
    wait_edge = sample_wait_edge(observer, holder_pid=holder_pid, waiter_pid=waiter_pid, timeout_s=timeout_s)
    release_holder.set()
    holder_thread.join(timeout_s + 2.0)
    waiter_thread.join(timeout_s + 2.0)
    finished_ns = time.monotonic_ns()

    after_coordinate = _episode_coordinate(observer, fiber, episode, "after episode coordinate")
    seal_scan = scan_rows(observer, fiber, episode, target_keys=target_keys)
    inverse_after = rows(
        observer,
        "select fiber_id,episode_id,seq,status,input_hash,descriptor_digest,target_keys,observed_domain_digest,inverse_kind from w5spike.inverse_ledger where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " order by seq",
        "after inverse rows",
    )
    effects_after = rows(
        observer,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target" + key_filter + " order by target_key",
        "after effect rows",
    )
    admission_after = rows(
        observer,
        "select snapshot_id,key,admission_decision,rejection_class,txid::text as txid from w5spike.w5_fixture_admission_snapshot where provider_fiber="
        + q(fiber)
        + " and provider_episode="
        + q(episode)
        + " order by snapshot_id",
        "after admission audit rows",
    )
    before_inverse_keys = {(row["fiber_id"], row["episode_id"], row["seq"], row["input_hash"]) for row in inverse_before}
    after_inverse_keys = {(row["fiber_id"], row["episode_id"], row["seq"], row["input_hash"]) for row in inverse_after}
    before_effect_keys = {(row["target_key"], row["owner_effect_id"], row["owner_effect_version"], row["payload_state"], row["target_version"]) for row in effects_before}
    after_effect_keys = {(row["target_key"], row["owner_effect_id"], row["owner_effect_version"], row["payload_state"], row["target_version"]) for row in effects_after}
    before_admission_ids = {row["snapshot_id"] for row in admission_before}
    after_admission_ids = {row["snapshot_id"] for row in admission_after}
    landed_rows: list[dict[str, Any]] = []
    landed_origin = "runtime_ordinary_forward_write" if runtime_binding_active else "runtime_entrypoint_absent_lock_only_fallback"
    if release == "commit":
        for row in inverse_after:
            key = (row["fiber_id"], row["episode_id"], row["seq"], row["input_hash"])
            if key not in before_inverse_keys:
                landed_rows.append({"kind": "inverse_ledger", "row": row, "evidence_origin": landed_origin})
        for row in effects_after:
            key = (row["target_key"], row["owner_effect_id"], row["owner_effect_version"], row["payload_state"], row["target_version"])
            if key not in before_effect_keys:
                landed_rows.append({"kind": "effect_target", "row": row, "evidence_origin": landed_origin})
    else:
        rollback_inverse_residue = sorted(after_inverse_keys - before_inverse_keys)
        rollback_effect_residue = sorted(after_effect_keys - before_effect_keys)
        rollback_admission_residue = sorted(after_admission_ids - before_admission_ids)
        if rollback_inverse_residue or rollback_effect_residue or rollback_admission_residue:
            landed_rows.append(
                {
                    "kind": "rollback_residue_violation",
                    "row": {
                        "inverse": rollback_inverse_residue,
                        "effect": rollback_effect_residue,
                        "admission_audit": rollback_admission_residue,
                    },
                    "evidence_origin": landed_origin,
                }
            )
    holder_report.setdefault("thread_finished", not holder_thread.is_alive())
    waiter_report.setdefault("thread_finished", not waiter_thread.is_alive())

    result = {
        "schema": RACE_PRIMITIVE_SCHEMA,
        "case": "episode_share_update_wait",
        "release_outcome": release,
        "fiber_id": fiber,
        "episode_id": episode,
        "timing": {"started_ns": started_ns, "finished_ns": finished_ns, "duration_ms": (finished_ns - started_ns) / 1_000_000},
        "lock_holder_coordinates": {
            "holder": {"pid": holder_pid, "role": selected_holder_role, "application_name": holder_report.get("application_name"), "declared_lock_mode": "FOR SHARE"},
            "waiter": {"pid": waiter_pid, "role": "postgres", "application_name": waiter_report.get("application_name"), "declared_lock_mode": "FOR UPDATE"},
            "observer": {"pid": observer_pid, "role": "postgres_scratch_superuser_control"},
            "episode_coordinate_before": before_coordinate,
            "episode_coordinate_after": after_coordinate,
        },
        "wait_edge": wait_edge,
        "release_outcome_detail": {
            "requested": release,
            "holder": holder_report,
            "waiter": waiter_report,
        },
        "landed_rows": landed_rows,
        "seal_scan_rows": seal_scan,
        "runtime_binding": {
            "lane_a_runtime_entrypoint_adapter_supplied": runtime_binding_active,
            "preferred_lane_a_adapter_constructed": runtime_adapter_preferred,
            "entrypoint": "w5spike.w5ordinary_forward_write" if runtime_binding_active else None,
            "boundary": RUNTIME_BINDING_USED if runtime_binding_active else RUNTIME_BINDING_GAP,
        },
        "runtime_binding_gap": {
            "present": not runtime_binding_active,
            "reason": RUNTIME_BINDING_GAP if not runtime_binding_active else RUNTIME_BINDING_USED,
            "lane_a_runtime_entrypoint_adapter_supplied": runtime_binding_active,
            "direct_fixture_writes_used_as_runtime": False,
        },
        "forward_write_observation": {
            "result": holder_report.get("forward_write_result"),
            "exception": holder_report.get("forward_write_exception"),
            "inverse_rows_before": inverse_before,
            "inverse_rows_after": inverse_after,
            "effect_rows_before": effects_before,
            "effect_rows_after": effects_after,
            "admission_rows_before": admission_before,
            "admission_rows_after": admission_after,
            "admission_audit_delta": sorted(after_admission_ids - before_admission_ids) if release == "commit" else [],
        },
        "boundary": (
            "scratch-only ordinary forward-write runtime entrypoint inside controlled lock schedule"
            if runtime_binding_active
            else "harness-controlled lock-only fallback; not runtime root-step lifecycle evidence"
        ),
    }
    return result


def run_inflight_share_drain_pair(scratch: Any, *, fiber: str, episode: str, timeout_s: float = 5.0) -> dict[str, Any]:
    """Run the paired ROLLBACK/COMMIT variants required by W5-03 probes.

    Rollback runs first so a committed variant cannot contaminate the rollback
    variant's zero-residue measurement.  The returned mapping keeps the
    inventory-facing names ``commit_holder`` and ``rollback_holder``.
    """
    rollback = run_episode_share_update_wait(scratch, fiber=fiber, episode=episode, release="rollback", timeout_s=timeout_s, stem="pairr")
    commit = run_episode_share_update_wait(scratch, fiber=fiber, episode=episode, release="commit", timeout_s=timeout_s, stem="pairc")
    return {
        "schema": RACE_PRIMITIVE_SCHEMA,
        "case": "inflight_share_drain_pair",
        "execution_order": ["rollback_holder", "commit_holder"],
        "variants": {"commit_holder": commit, "rollback_holder": rollback},
        "contract_checks": [
            {
                "id": "commit_wait_edge_attributed",
                "ok": commit["wait_edge"]["edge"]["attribution"] != "missing",
                "attribution": commit["wait_edge"]["edge"]["attribution"],
            },
            {
                "id": "rollback_wait_edge_attributed",
                "ok": rollback["wait_edge"]["edge"]["attribution"] != "missing",
                "attribution": rollback["wait_edge"]["edge"]["attribution"],
            },
            {
                "id": "runtime_forward_write_binding_preferred",
                "ok": commit["runtime_binding"]["lane_a_runtime_entrypoint_adapter_supplied"] is True
                and rollback["runtime_binding"]["lane_a_runtime_entrypoint_adapter_supplied"] is True,
                "boundary": RUNTIME_BINDING_USED,
            },
        ],
    }


def _rows_digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _forward_write_rows(observer: Any, fiber: str, episode: str, key: str) -> dict[str, Any]:
    inverse_rows = rows(
        observer,
        "select fiber_id,episode_id,seq,status,input_hash,descriptor_digest,target_keys,inverse_kind from w5spike.inverse_ledger where fiber_id="
        + q(fiber)
        + " and episode_id="
        + q(episode)
        + " order by seq",
        "reader inverse rows",
    )
    effect_rows = rows(
        observer,
        "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target where target_key="
        + q(key)
        + " order by target_key",
        "reader effect rows",
    )
    return {
        "forward_inverse_rows": inverse_rows,
        "effect_rows": effect_rows,
        "digests": {"forward_inverse_rows": _rows_digest(inverse_rows), "effect_rows": _rows_digest(effect_rows)},
    }


def _forward_write_counts(observer: Any, fiber: str, episode: str, key: str) -> dict[str, int]:
    snapshot = _forward_write_rows(observer, fiber, episode, key)
    return {"forward_inverse_rows": len(snapshot["forward_inverse_rows"]), "effect_rows": len(snapshot["effect_rows"])}


def run_reader_admission_case(
    scratch: Any,
    *,
    fiber: str,
    episode: str,
    key: str,
    snapshot_id: str,
    consumer_fiber: str = "Fc-w5b-reader",
    consumer_episode: str = "epC-w5b-reader",
    entrypoint: str = "forward_write",
    stem: str = "reader",
) -> dict[str, Any]:
    """Run one ordinary reader/admission input and measure forward-write delta.

    ``entrypoint='forward_write'`` uses Lane A's additive physical write binding;
    ``entrypoint='admission'`` uses the older admission-only read-face probe.
    The function itself does not seed provider state, so callers control exact
    Active/Unloading/Closed/absent fixture inputs.  It never treats audit rows
    as forward writes.
    """
    if entrypoint not in {"forward_write", "admission"}:
        raise ValueError("entrypoint must be forward_write or admission")
    ordinary = scratch.connect("w5_ordinary", f"w5b_{stem}_ordinary"[:60])
    observer = scratch.connect("w5_auditor", f"w5b_{stem}_observer"[:60])
    before_rows = _forward_write_rows(observer, fiber, episode, key)
    before = {"forward_inverse_rows": len(before_rows["forward_inverse_rows"]), "effect_rows": len(before_rows["effect_rows"])}
    if entrypoint == "forward_write":
        if _ordinary_forward_write is None:
            raise RaceDriverError("Lane A ordinary_forward_write control helper is unavailable")
        result = _ordinary_forward_write(
            ordinary,
            snapshot_id=snapshot_id,
            consumer_fiber=consumer_fiber,
            consumer_episode=consumer_episode,
            key=key,
            provider_fiber=fiber,
            provider_episode=episode,
            forward_effect_id="e-w5b-reader-" + _safe_key_component(snapshot_id),
            forward_effect_version=1,
            forward_payload={"reader_probe": "lane_b", "snapshot_id": snapshot_id},
            contract_digest="contract-w5b-reader",
            caller_target_equals_committed_view=True,
            caller_omega_digest="omega-w5b-reader",
            op_class="ordinary_forward_write",
        )
    else:
        if _ordinary_admission is None:
            raise RaceDriverError("Lane A ordinary_admission control helper is unavailable")
        result = _ordinary_admission(
            ordinary,
            snapshot_id=snapshot_id,
            consumer_fiber=consumer_fiber,
            consumer_episode=consumer_episode,
            key=key,
            provider_fiber=fiber,
            provider_episode=episode,
            contract_digest="contract-w5b-reader",
            caller_target_equals_committed_view=True,
            caller_omega_digest="omega-w5b-reader",
            op_class="ordinary_write",
        )
    after_rows = _forward_write_rows(observer, fiber, episode, key)
    after = {"forward_inverse_rows": len(after_rows["forward_inverse_rows"]), "effect_rows": len(after_rows["effect_rows"])}
    delta = {
        "forward_inverse_rows": after["forward_inverse_rows"] - before["forward_inverse_rows"],
        "effect_rows": after["effect_rows"] - before["effect_rows"],
    }
    row_level_zero_write = {
        "forward_inverse_rows_digest_equal": before_rows["digests"]["forward_inverse_rows"] == after_rows["digests"]["forward_inverse_rows"],
        "effect_rows_digest_equal": before_rows["digests"]["effect_rows"] == after_rows["digests"]["effect_rows"],
        "before_digests": before_rows["digests"],
        "after_digests": after_rows["digests"],
    }
    snapshot_fields = result.get("snapshot_fields") if isinstance(result, dict) else {}
    return {
        "entrypoint": entrypoint,
        "snapshot_id": snapshot_id,
        "provider_fiber": fiber,
        "provider_episode": episode,
        "key": key,
        "result": result,
        "snapshot_fields": snapshot_fields,
        "provider_state": (snapshot_fields or {}).get("provider_lifecycle"),
        "rejection_class": result.get("rejection_class"),
        "reject_receipt": result.get("reject_receipt"),
        "admit_receipt": result.get("admit_receipt"),
        "before_counts": before,
        "after_counts": after,
        "before_write_rows": before_rows,
        "after_write_rows": after_rows,
        "zero_write_delta": {
            "measured": delta,
            "row_level_zero_write": row_level_zero_write,
            "reported": result.get("zero_write_delta"),
            "write_delta": result.get("write_delta"),
            "audit_rows_not_counted_as_forward_writes": True,
        },
        "evidence_origin_boundary": "provider state is fixture_injected; admission/rejection result is runtime read-face evidence",
    }


def run_retire_requested_root_gap(scratch: Any, fixture_conn: Any, *, stem: str = "rootgap") -> dict[str, Any]:
    """Drive the committed retire-request/target-flip, uncommitted-lifecycle root gap input."""
    from v26.w5.lane_a.control import fixture_call, seed_episode, update_target, write_target

    fiber = f"F-w5b-{stem}-active-gap"
    episode = f"epX-w5b-{stem}-active-gap"
    key = f"K/w5b/{stem}/active-gap"
    observer = scratch.connect("w5_auditor", f"w5b_{stem}_rootgap_input"[:60])

    def input_rows(label: str) -> dict[str, Any]:
        episode_rows = rows(
            observer,
            "select fiber_id,episode_id,lifecycle_state,retire_requested,inverse_intake_sealed,(outcome is not null) as outcome_present,xmin::text as row_xmin "
            "from w5spike.episode where fiber_id=" + q(fiber) + " and episode_id=" + q(episode),
            label + " episode",
        )
        target_rows_all = rows(
            observer,
            "select target_key,owner_effect_id,owner_effect_version,payload_state,target_version,xmin::text as row_xmin "
            "from w5spike.effect_target where target_key=" + q(key),
            label + " target",
        )
        return {
            "episode": episode_rows[0] if episode_rows else None,
            "target": target_rows_all[0] if target_rows_all else None,
        }

    seed_episode(fixture_conn, fiber, episode, state="Active", retire_requested=False, sealed=False)
    initial_target_write = write_target(fixture_conn, key, "e-w5b-rootgap-initial", 1, {"generation": "initial"}, 1)
    before_retire = input_rows("before retire request")
    retire_request_write = fixture_call(
        fixture_conn,
        "retire request fixture commit",
        "w5spike.w5fx_update_episode(" + ",".join([q(fiber), q(episode), q("Active"), "true", "false"]) + ")",
    )
    after_retire = input_rows("after retire request")
    target_flip_write = update_target(fixture_conn, key, "e-w5b-rootgap-flipped", 2, {"generation": "flipped"}, 2)
    after_flip = input_rows("after target flip")

    post_retire_episode = after_retire["episode"] or {}
    post_flip_episode = after_flip["episode"] or {}
    post_flip_target = after_flip["target"] or {}
    before_target = before_retire["target"] or {}
    target_flip_after_retire = None
    try:
        target_flip_after_retire = int(str(post_flip_target.get("row_xmin"))) > int(str(post_retire_episode.get("row_xmin")))
    except (TypeError, ValueError):
        pass
    input_evidence = {
        "construction_order": [
            "seed Active episode with retire_requested=false",
            "write initial target generation",
            "commit retire request while lifecycle remains Active",
            "commit target flip/generation change while lifecycle remains Active",
            "run ordinary forward-write root call",
        ],
        "fixture_writes": {
            "initial_target_write": initial_target_write,
            "retire_request_write": retire_request_write,
            "target_flip_write": target_flip_write,
        },
        "before_retire": before_retire,
        "after_retire": after_retire,
        "after_target_flip": after_flip,
        "retire_request_committed": post_retire_episode.get("retire_requested") == "t" and post_flip_episode.get("retire_requested") == "t",
        "target_flip_committed": before_target.get("target_version") == "1" and post_flip_target.get("target_version") == "2",
        "target_flip_after_retire_request_by_xmin": target_flip_after_retire,
        "lifecycle_transition_not_committed": post_flip_episode.get("lifecycle_state") == "Active" and post_flip_episode.get("outcome_present") == "f",
        "evidence_origin_boundary": "input rows are fixture_injected state construction; ordinary forward-write rejection is runtime read-face evidence",
    }

    case = run_reader_admission_case(
        scratch,
        fiber=fiber,
        episode=episode,
        key=key,
        snapshot_id=f"snap-w5b-{stem}-active-gap",
        entrypoint="forward_write",
        stem=stem + "gap",
    )
    measured = case["zero_write_delta"]["measured"]
    case["root_gap_input_evidence"] = input_evidence
    case["contract_checks"] = [
        {
            "id": "retire_requested_gap_rejected_zero_write",
            "ok": case["result"].get("outcome") == "reject"
            and case["rejection_class"] == "provider_retiring"
            and measured == {"forward_inverse_rows": 0, "effect_rows": 0}
            and case["zero_write_delta"]["row_level_zero_write"]["forward_inverse_rows_digest_equal"] is True
            and case["zero_write_delta"]["row_level_zero_write"]["effect_rows_digest_equal"] is True,
            "outcome": case["result"].get("outcome"),
            "rejection_class": case["rejection_class"],
            "measured": measured,
        },
        {
            "id": "retire_request_and_target_flip_committed_but_lifecycle_active",
            "ok": input_evidence["retire_request_committed"] is True
            and input_evidence["target_flip_committed"] is True
            and input_evidence["target_flip_after_retire_request_by_xmin"] is True
            and input_evidence["lifecycle_transition_not_committed"] is True,
            "retire_request_committed": input_evidence["retire_request_committed"],
            "target_flip_committed": input_evidence["target_flip_committed"],
            "target_flip_after_retire_request_by_xmin": input_evidence["target_flip_after_retire_request_by_xmin"],
            "lifecycle_transition_not_committed": input_evidence["lifecycle_transition_not_committed"],
        },
    ]
    return case


def run_provider_state_rejection_schedule(scratch: Any, fixture_conn: Any, *, stem: str = "states") -> dict[str, Any]:
    """Drive paired Unloading/Closed/absent ordinary non-teardown rejections."""
    from v26.w5.lane_a.control import seed_episode

    variants: dict[str, Any] = {}
    for variant, state in (("unloading", "Unloading"), ("closed", "Closed"), ("absent", None)):
        fiber = f"F-w5b-{stem}-{variant}"
        episode = f"epX-w5b-{stem}-{variant}"
        key = f"K/w5b/{stem}/{variant}"
        if state is not None:
            seed_episode(fixture_conn, fiber, episode, state=state, retire_requested=True, sealed=False)
        variants[variant] = run_reader_admission_case(
            scratch,
            fiber=fiber,
            episode=episode,
            key=key,
            snapshot_id=f"snap-w5b-{stem}-{variant}",
            entrypoint="forward_write",
            stem=stem + variant,
        )
    expected = {"unloading": "provider_retiring", "closed": "provider_unavailable", "absent": "provider_unavailable"}
    checks = []
    for variant, case in variants.items():
        measured = case["zero_write_delta"]["measured"]
        checks.append(
            {
                "id": f"{variant}_rejected_zero_write",
                "ok": case["result"].get("outcome") == "reject"
                and case["rejection_class"] == expected[variant]
                and measured == {"forward_inverse_rows": 0, "effect_rows": 0},
                "outcome": case["result"].get("outcome"),
                "rejection_class": case["rejection_class"],
                "provider_state": case["provider_state"],
                "measured": measured,
            }
        )
    return {
        "case": "provider_state_rejection_schedule",
        "variants": variants,
        "required_variants": ["unloading", "closed", "absent"],
        "contract_checks": checks,
    }
