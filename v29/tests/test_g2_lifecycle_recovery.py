#!/usr/bin/env python3
"""V29 M6 gate for local lifecycle scanner/driver recovery.

Static mode is the default and opens no socket.  ``--live`` uses disposable
PostgreSQL scratch clusters, real runtime LOGINs for writer paths, readonly
LOGINs for scanner/observer paths, and bootstrap only for fixture setup,
fault injection, and independent readback.  Listener recovery is driven only
through ``CordisLifecycleDriver``/``run_once``; debt rows remain observational
and operator ``debt_resolve`` is the only resolution authority.
"""
from __future__ import annotations

import ast
import copy
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_cordis_debt as debt_gate  # noqa: E402
import test_cordis_events as events_gate  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.lifecycle_driver import (  # noqa: E402
    CordisLifecycleDriver,
    lifecycle_ensure_key,
    validate_advance_response,
)
from v29.cordis.lifecycle_scanner import (  # noqa: E402
    KIND_SQL,
    SCANNER_TABLES,
    WORK_KINDS,
    CordisLifecycleScanner,
    LifecycleCandidate,
    derive_lifecycle_control_anchor,
)
from v29.cordis.sql_command_port import SqlCommandPort  # noqa: E402
from v29.cordis.sql_port_boundary import PortError  # noqa: E402
from v29.cordis.upgrade_switch import UpgradeSwitchDriver  # noqa: E402

STATIC_CASES = 0
LIVE_CASES = 0

EVENT_MODES = ("emit", "parallel", "serial", "bail", "waterfall")
RECOVERY_VECTORS = ("CRASH-UNKNOWN", "BUSY-FOREIGN-STALE", "SETTLE-RACE", "REPLAY-RESTART")
EVENT_LANES = tuple(f"EV-{mode.upper()}-{vector}" for mode in EVENT_MODES for vector in RECOVERY_VECTORS)
DEBT_KINDS = ("dispatch", "execution", "inverse")
DEBT_STATES = ("open", "reconciling", "resolved", "accepted_unknown")
DEBT_ASPECTS = ("PRODUCTION", "REPLAY", "ROLLBACK", "RESTART", "CONCURRENT-RESOLUTION")
DEBT_STATE_LANES = tuple(f"DB-{kind.upper()}-STATE-{state.upper()}" for kind in DEBT_KINDS for state in DEBT_STATES)
DEBT_ASPECT_LANES = tuple(f"DB-{kind.upper()}-{aspect}" for kind in DEBT_KINDS for aspect in DEBT_ASPECTS)
LANES = EVENT_LANES + DEBT_STATE_LANES + DEBT_ASPECT_LANES
PASSED_LANES: set[str] = set()


def check(ok: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not ok:
        raise AssertionError(label)


def check_live(ok: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    if not ok:
        raise AssertionError(label)


def mark_lane(lane: str) -> None:
    if lane not in LANES:
        raise AssertionError(f"unknown lane {lane}")
    if lane in PASSED_LANES:
        raise AssertionError(f"duplicate lane pass {lane}")
    PASSED_LANES.add(lane)
    print(f"[lane] {lane} pass")


def event_lane(mode: str, vector: str) -> str:
    return f"EV-{mode.upper()}-{vector}"


def debt_state_lane(kind: str, state: str) -> str:
    return f"DB-{kind.upper()}-STATE-{state.upper()}"


def debt_aspect_lane(kind: str, aspect: str) -> str:
    return f"DB-{kind.upper()}-{aspect}"


def one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    rows = fx._read_dicts(conn, sql, params)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, got {len(rows)}")
    return rows[0]


# ------------------------------ static checks ------------------------------


def static_lane_manifest() -> None:
    check(len(EVENT_LANES) == 20, "static: exactly 20 event recovery lanes")
    check(len(DEBT_STATE_LANES) == 12, "static: exactly 12 debt state lanes")
    check(len(DEBT_ASPECT_LANES) == 15, "static: exactly 15 debt aspect lanes")
    check(len(LANES) == 47 and len(set(LANES)) == 47, "static: exactly 47 unique lanes")
    check(WORK_KINDS == ("continuation", "debt", "dispose_pending", "lifecycle_control", "listener_recovery", "upgrade_phase"),
          "static: scanner work kinds are closed and keyset ordered")


def static_scanner_source_and_sql() -> None:
    production = (ROOT / "v29/cordis/lifecycle_scanner.py").read_text()
    tree = ast.parse(production)
    forbidden_sql = ("INSERT INTO v29_cordis", "UPDATE v29_cordis", "DELETE FROM v29_cordis", "TRUNCATE v29_cordis",
                     "CREATE TABLE", "CREATE FUNCTION", "v29_cordis.advance")
    check(not any(fragment in production for fragment in forbidden_sql), "static scanner: no writes, DDL, or advance invocation")
    commit_calls = sum(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "commit" for node in ast.walk(tree))
    check(commit_calls == 0, "static scanner: scanner never commits")
    check("SET_TRANSACTION_READ_ONLY_SQL" in production and "sql_query_port" in production,
          "static scanner: readonly repeatable-read transaction uses the shared query-port boundary")
    check("rollback" in production and "scan_page" in production and "threading.Lock" in production,
          "static scanner: rollback finish and serialized scan page exist")
    check(SCANNER_TABLES == (
        "contributions", "debt_resolutions", "debts", "effects", "episodes", "event_allocator", "events",
        "fibers", "installs", "pins", "requests", "runs", "scopes",
    ), "static scanner: authority probe covers exactly the scan closure")
    check(set(KIND_SQL) == set(WORK_KINDS), "static scanner: every work kind has exactly one fixed query")
    for kind, sql in KIND_SQL.items():
        normalized = " ".join(sql.split()).upper()
        check("ORDER BY" in normalized and "LIMIT %S::INTEGER" in normalized, f"static scanner: {kind} is bounded keyset SQL")
        check("%S::TEXT IS NULL OR" in normalized, f"static scanner: {kind} has an opaque keyset boundary")
    check("jsonb_build_object" in KIND_SQL["listener_recovery"] and "lease_expired" in KIND_SQL["listener_recovery"],
          "static scanner: listener recovery exposes durable facts and conservative expiry bit")


def static_driver_source_and_contract() -> None:
    production = (ROOT / "v29/cordis/lifecycle_driver.py").read_text()
    tree = ast.parse(production)
    check("class CordisLifecycleDriver" in production and "_LockedCommandExecution" in production,
          "static driver: command path reuses the locked primitive")
    check("CordisDisposeScanner" in production and "CordisDisposeDriver" in production and "UpgradeSwitchDriver" in production,
          "static driver: dispose/upgrade work is delegated to their production drivers")
    forbidden_sql = ("INSERT INTO v29_cordis", "UPDATE v29_cordis", "DELETE FROM v29_cordis", "TRUNCATE v29_cordis",
                     "CREATE TABLE", "CREATE FUNCTION", "SELECT v29_cordis.debt_resolve")
    check(not any(fragment in production for fragment in forbidden_sql), "static driver: no reducer, DDL, direct DML, or debt resolution")
    check("class\":\"claim\"" not in production and "\"class\": \"claim\"" not in production,
          "static driver: recovery never claims or redispatches work")
    commit_methods = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and any(
        isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute) and inner.func.attr == "commit"
        for inner in ast.walk(node)
    )]
    check([node.name for node in commit_methods] == ["execute"], "static driver: only the locked settlement execute commits")
    anchor_material = {
        "fiber_id": "00000000-0000-4000-8000-000000000001",
        "install_id": "00000000-0000-4000-8000-000000000002",
        "want_on": True,
        "control_seq": 7,
        "current_episode_id": None,
        "episode_state": None,
        "episode_closed": False,
        "install_state": "installed",
        "retire_started": False,
        "dispose_requested": False,
        "disposed": False,
        "failure_control_seq": None,
        "open_reconcile_slots": 0,
    }
    anchor = derive_lifecycle_control_anchor(anchor_material)
    key = lifecycle_ensure_key(anchor_material["fiber_id"], 7, anchor)
    check(len(anchor) == 64 and anchor == derive_lifecycle_control_anchor(dict(anchor_material)),
          "static driver: lifecycle control anchor is deterministic")
    check(key.startswith("cordis/g2-lifecycle/v1/ensure/") and key.endswith(f"/7/{anchor}") and len(key) <= 512,
          "static driver: ensure key is versioned, bounded, and anchored")
    for bad in ((-1, anchor), (7, "A" * 64), (7, anchor[:-1])):
        try:
            lifecycle_ensure_key(anchor_material["fiber_id"], bad[0], bad[1])
        except PortError as exc:
            check(exc.code == "invalid_request", "static driver: malformed ensure key input is invalid_request")
        else:
            check(False, "static driver: malformed ensure key input accepted")


def static_advance_response_contract() -> None:
    effect_id = "00000000-0000-4000-8000-000000000123"
    success = {"v": 1, "disposition": "committed", "effect_id": effect_id, "emitted": [], "revision": 0, "claim": None}
    raw = canonical_json_bytes(success)
    check(validate_advance_response(raw, expected_effect_id=effect_id) == success, "static response: minimal committed reply accepted")
    with_ready = dict(success)
    with_ready["emitted"] = [effect_id]
    with_ready["ready_effects"] = [{"effect_id": effect_id, "kind": "listener_call"}]
    check(validate_advance_response(canonical_json_bytes(with_ready), expected_effect_id=effect_id) == with_ready,
          "static response: schema-defined ready_effects accepted")
    error = {"v": 1, "error": {"code": "stale_claim", "detail": {"reason": "claim_busy"}}}
    check(validate_advance_response(canonical_json_bytes(error), expected_effect_id=effect_id) == error,
          "static response: closed error reply accepted")
    negatives = []
    unknown_key = dict(success)
    unknown_key["extra"] = True
    negatives.append(unknown_key)
    bad_ready = dict(success)
    bad_ready["ready_effects"] = [{"effect_id": effect_id, "kind": "tool_call"}]
    negatives.append(bad_ready)
    wrong_effect = dict(success)
    wrong_effect["effect_id"] = "00000000-0000-4000-8000-000000000124"
    negatives.append(wrong_effect)
    for value in negatives:
        try:
            validate_advance_response(canonical_json_bytes(value), expected_effect_id=effect_id)
        except PortError as exc:
            check(exc.code == "invalid_reply", "static response: malformed reply is invalid_reply")
        else:
            check(False, f"static response: malformed reply accepted: {value!r}")


def static_test_hygiene() -> None:
    source = Path(__file__).read_text()
    sleep_fragment = "time." + "sleep"
    sql_pause_fragment = "pg_" + "sleep"
    check(sleep_fragment not in source and sql_pause_fragment not in source,
          "static hygiene: lock/expiry waits are observable database predicates, not sleeps")
    check("[lane]" in source and " pass" in source,
          "static hygiene: successful live lanes emit stable lane markers")


def check_static() -> None:
    static_lane_manifest()
    static_scanner_source_and_sql()
    static_driver_source_and_contract()
    static_advance_response_contract()
    static_test_hygiene()


# ------------------------------ live helpers -------------------------------


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def install_root_world(chain: fx.ScratchChain, writer: Any, label: str) -> fx.OwnerRef:
    payload = unique_root_payload(label)
    result = fx.install_root(writer, payload=payload, request_key="m6/root/" + uuid.uuid4().hex, label=label + " root")
    check_live(result.response.get("disposition") == "committed", f"{label}: root install committed")
    return fx.activate(writer, chain.bootstrap, payload["fiber_id"], max_steps=96, label=label + " root activation").owner


def drive_to_dispatch(chain: fx.ScratchChain, writer: Any, fiber_id: str, label: str) -> dict[str, Any]:
    first = fx.reconcile(writer, fiber_id, "on", 0, label=label + " on")
    check_live(first.response.get("disposition") == "committed", f"{label}: initial on committed")
    parent = first
    for _ in range(96):
        row = fx._continuation_row(chain.bootstrap, parent.effect_id, 0)
        check_live(row is not None, f"{label}: activation continuation exists")
        if row["kind"] == "dispatch":
            return row
        check_live(row["kind"] == "command_reconcile", f"{label}: continuation kind before dispatch")
        continuation = fx.advance_child(parent, writer, chain.bootstrap)
        parent = fx.apply_child(writer, continuation, label=label + " activation child")
        check_live(parent.response.get("disposition") == "committed", f"{label}: activation child committed")
    raise AssertionError(f"{label}: activation did not reach dispatch")


def install_filtered_listeners(writer: Any, owner: fx.OwnerRef, mode: str, label: str, *, listeners: int) -> fx.CommandResult:
    """Install host listeners filtered to the not-yet-activated child fiber."""
    install_id = str(uuid.uuid4())
    fiber_id = str(uuid.uuid4())
    listener_rows = []
    for index in range(listeners):
        listener = events_gate.host_listener(f"{label}-host-{index}", mode, priority=index)
        listener["filter"] = {"v": 1, "op": "equals", "path": ["fiber_id"], "value": fiber_id}
        listener_rows.append(listener)
    contracts = {
        "listener_call": {
            "contract_version": "host_v1",
            "handler_digest": "a" * 64,
            "replay": {"repeat": True, "concurrent": False},
        }
    }
    payload = {
        "install_id": install_id,
        "fiber_id": fiber_id,
        "scope": {"mode": "existing", "id": owner.scope_id},
        "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
        "identity": "m6-listener-" + uuid.uuid4().hex[:12],
        "version": "1",
        "manifest": {"requires": [], "provides": [], "priority": 0, "check": {}, "listeners": listener_rows},
        "artifact_digest": "a" * 64,
        "artifact_kind": "process_invoke",
        "contracts": contracts,
        "policy_ref": None,
        "overlay": {},
    }
    return fx._advance_command(
        writer,
        "command_install",
        payload,
        "m6/install/listener/" + uuid.uuid4().hex,
        commit=True,
        label=label + " listener install",
    )


def host_fixture(chain: fx.ScratchChain, writer: Any, owner: fx.OwnerRef, mode: str, label: str, *, listeners: int = 2) -> dict[str, Any]:
    install = install_filtered_listeners(writer, owner, mode, label, listeners=listeners)
    check_live(install.response.get("disposition") == "committed", f"{label}: listener install committed: {install.response!r}")
    dispatch = drive_to_dispatch(chain, writer, install.payload["fiber_id"], label)
    children = events_gate.listener_children(chain, dispatch["effect_id"])
    check_live(bool(children), f"{label}: host listener child materialized")
    return {"owner": owner, "install": install, "dispatch": dispatch, "children": children, "fiber_id": install.payload["fiber_id"]}


def lifecycle_pair(writer: Any, observer: Any, *, page_size: int = 256) -> tuple[CordisLifecycleScanner, CordisLifecycleDriver]:
    scanner = CordisLifecycleScanner(observer, page_size=page_size)
    driver = CordisLifecycleDriver(SqlCommandPort(writer), observer)
    return scanner, driver


def scan_all(scanner: CordisLifecycleScanner, *, limit: int = 32) -> list[LifecycleCandidate]:
    position = None
    seen: list[LifecycleCandidate] = []
    for _ in range(limit):
        page = scanner.scan_page(position)
        seen.extend(page.candidates)
        if len(page.candidates) < scanner.page_size:
            pairs = [(item.work_kind, item.work_id) for item in seen]
            check_live(pairs == sorted(pairs) and len(set(pairs)) == len(pairs), "scan pages are ordered without duplicates")
            return seen
        if page.next_work_kind is None:
            return seen
        position = (page.next_work_kind, page.next_work_id)
    raise AssertionError("lifecycle scan did not terminate")


def scan_one(scanner: CordisLifecycleScanner, kind: str, work_id: str, label: str) -> LifecycleCandidate:
    matches = [item for item in scan_all(scanner) if item.work_kind == kind and item.work_id == work_id]
    check_live(len(matches) == 1, f"{label}: exactly one {kind} candidate for {work_id}")
    return matches[0]


def claim_effect(writer: Any, effect_id: str, lease_ms: int, label: str) -> dict[str, Any]:
    _raw, response, _request = fx.advance(writer, effect_id, fx.claim(lease_ms), label=label + " claim")
    check_live(response.get("disposition") == "claimed" and isinstance(response.get("claim"), dict),
               f"{label}: claim committed: {response!r}")
    return response["claim"]


def wait_lease_expired(chain: fx.ScratchChain, effect_id: str, label: str) -> None:
    deadline = time.monotonic() + 5.0
    row: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        row = one(
            chain.bootstrap,
            "SELECT (lease_until <= clock_timestamp()) AS expired FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (effect_id,),
        )
        if row["expired"] is True:
            return
    raise AssertionError(f"{label}: lease did not expire; last={row!r}")


def unknown_envelope(token: dict[str, Any]) -> dict[str, Any]:
    return {"v": 1, "class": "unknown", "claim": copy.deepcopy(token), "body": {"kind": "listener_call"}}


def debt_rows(chain: fx.ScratchChain, *, kind: str | None = None, effect_id: str | None = None, debt_id: str | None = None) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if kind is not None:
        clauses.append("kind=%s")
        params.append(kind)
    if effect_id is not None:
        clauses.append("effect_id=%s::uuid")
        params.append(effect_id)
    if debt_id is not None:
        clauses.append("debt_id=%s::uuid")
        params.append(debt_id)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    return fx._read_dicts(chain.bootstrap, "SELECT * FROM v29_cordis.debts" + where + " ORDER BY debt_id", tuple(params))


def progress_rows(chain: fx.ScratchChain, dispatch_id: str) -> list[dict[str, Any]]:
    return events_gate.progress_events(chain, dispatch_id)


def assert_unknown_recovery(chain: fx.ScratchChain, fixture: dict[str, Any], child_id: str, token: dict[str, Any], label: str) -> None:
    row = fx._effect_row(chain.bootstrap, child_id)
    expected = unknown_envelope(token)
    check_live(row["status"] == "unknown" and row["outcome"] == expected and row["settled_at"] is not None,
               f"{label}: recovery persists exact unknown receipt")
    check_live(row["claim_owner"] is None and row["lease_until"] is None, f"{label}: recovery consumes the claim")
    debts = debt_rows(chain, kind="dispatch", effect_id=child_id)
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and debts[0]["reason_code"] == "unknown_effect_debt",
               f"{label}: exactly one open dispatch debt")
    mode = fixture["dispatch"]["input"]["mode"]
    children = events_gate.listener_children(chain, fixture["dispatch"]["effect_id"])
    if mode in {"serial", "bail", "waterfall"}:
        check_live(len(children) == len(fixture["children"]), f"{label}: unknown does not fabricate the next sequential child")
    if mode == "emit":
        dispatch = events_gate.dispatch_row(chain, fixture["dispatch"]["effect_id"])
        check_live(dispatch["status"] == "succeeded", f"{label}: emit parent is not reversed by child unknown")
    elif mode == "parallel":
        dispatch = events_gate.dispatch_row(chain, fixture["dispatch"]["effect_id"])
        check_live(dispatch["status"] == "ready", f"{label}: parallel parent remains blocked/incomplete before other children")


def zero_write_step(chain: fx.ScratchChain, driver: CordisLifecycleDriver, candidate: LifecycleCandidate, label: str) -> Any:
    return fx.assert_zero_write(chain.bootstrap, lambda: driver.step(candidate), label=label)


# ------------------------------ event lanes --------------------------------


def lane_crash_unknown(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-crash"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    check_live(candidate.facts["mode"] == mode and candidate.facts["lease_expired"] is True,
               f"{label}: scanner exposes mode/expiry without deciding crash")
    progress_before = len(progress_rows(chain, fixture["dispatch"]["effect_id"]))
    child_count_before = len(events_gate.listener_children(chain, fixture["dispatch"]["effect_id"]))
    result = driver.run_once(scanner)
    check_live(result.outcome == "progressed" and result.step is not None and result.step.advance_called is True,
               f"{label}: bounded run_once performs one recovery advance: {result!r}")
    check_live(result.step.work_kind == "listener_recovery" and result.step.work_id == child["effect_id"],
               f"{label}: run_once consumes scanner candidate identity")
    assert_unknown_recovery(chain, fixture, child["effect_id"], token, label)
    check_live(len(progress_rows(chain, fixture["dispatch"]["effect_id"])) == progress_before + 1,
               f"{label}: exactly one dispatch progress projection")
    check_live(len(events_gate.listener_children(chain, fixture["dispatch"]["effect_id"])) == child_count_before,
               f"{label}: no duplicate listener child")
    events_gate.check_global_event_projection(chain, label)
    mark_lane(event_lane(mode, "CRASH-UNKNOWN"))


def lane_busy_foreign_stale(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-busy"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 300000, label)
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    check_live(candidate.facts["lease_expired"] is False, f"{label}: unexpired claim is visible but not crash evidence")
    busy = zero_write_step(chain, driver, candidate, label + " busy zero-write")
    check_live(busy.outcome == "deferred" and busy.reason == "claim_busy" and busy.advance_called is False,
               f"{label}: unexpired lease defers before advance")

    foreign = fx.open_login(chain.cluster, "v29_runtime")
    try:
        _foreign_scanner, foreign_driver = lifecycle_pair(foreign.connection, readonly.connection)
        refused = zero_write_step(chain, foreign_driver, candidate, label + " foreign zero-write")
        check_live(refused.outcome == "refused" and refused.reason == "actor_mismatch" and refused.advance_called is False,
                   f"{label}: foreign runtime owner is refused before advance")
    finally:
        foreign.connection.close()

    success_envelope = fx.success({"kind": "listener_call", "result": {"value": {"winner": mode}}}, token)
    _raw, settled, _request = fx.advance(runtime.connection, child["effect_id"], success_envelope, label=label + " real success")
    check_live(settled.get("disposition") == "committed", f"{label}: real same-owner settlement commits")
    stale = zero_write_step(chain, driver, candidate, label + " stale zero-write")
    check_live(stale.outcome == "deferred" and stale.reason == "stale_claim" and stale.advance_called is False,
               f"{label}: stale scanner candidate is revalidated and never replayed")
    row = fx._effect_row(chain.bootstrap, child["effect_id"])
    check_live(row["status"] == "succeeded" and row["outcome"] == success_envelope,
               f"{label}: authoritative success remains unchanged")
    mark_lane(event_lane(mode, "BUSY-FOREIGN-STALE"))


def backend_pid(connection: Any) -> int:
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        value = int(cursor.fetchone()[0])
    connection.rollback()
    return value


def wait_for_g_waiter(chain: fx.ScratchChain, waiter_pid: int, blocker_pid: int, label: str) -> None:
    deadline = time.monotonic() + 8.0
    last: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        last = fx._read_dicts(
            chain.bootstrap,
            "SELECT pid, pg_blocking_pids(pid) AS blockers, wait_event_type, wait_event, state FROM pg_stat_activity WHERE pid=%s",
            (waiter_pid,),
        )
        if last and blocker_pid in last[0]["blockers"] and last[0]["wait_event_type"] == "Lock":
            return
    raise AssertionError(f"{label}: pid {waiter_pid} not observed behind G holder {blocker_pid}: {last!r}")


def threaded_after_barrier(barrier: threading.Barrier, name: str, fn: Callable[[], Any]) -> dict[str, Any]:
    box: dict[str, Any] = {"value": None, "error": None}

    def run() -> None:
        try:
            barrier.wait()
            box["value"] = fn()
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=run, name=name, daemon=True)
    box["thread"] = thread
    thread.start()
    return box


def finish_thread(box: dict[str, Any], label: str) -> Any:
    box["thread"].join(15)
    check_live(not box["thread"].is_alive(), f"{label}: thread finished")
    if box["error"] is not None:
        raise AssertionError(f"{label}: thread failed: {box['error']!r}")
    return box["value"]


def lane_settle_race(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-race"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, _driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    envelope = unknown_envelope(token)
    progress_before = len(progress_rows(chain, fixture["dispatch"]["effect_id"]))

    blocker = chain.cluster.connect()
    driver_conn = chain.cluster.connect(login=runtime.login)
    settle_conn = chain.cluster.connect(login=runtime.login)
    try:
        blocker.rollback()
        with blocker.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            blocker_pid = int(cursor.fetchone()[0])
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
        driver_pid = backend_pid(driver_conn)
        settle_pid = backend_pid(settle_conn)
        _scanner2, race_driver = lifecycle_pair(driver_conn, readonly.connection)
        barrier = threading.Barrier(3)
        driver_box = threaded_after_barrier(barrier, f"{label}-driver", lambda: race_driver.step(candidate))
        settle_box = threaded_after_barrier(barrier, f"{label}-settle", lambda: fx.advance(settle_conn, child["effect_id"], envelope, label=label + " direct unknown"))
        barrier.wait()
        wait_for_g_waiter(chain, driver_pid, blocker_pid, label + " driver")
        wait_for_g_waiter(chain, settle_pid, blocker_pid, label + " settle")
        blocker.rollback()
        driver_result = finish_thread(driver_box, label + " driver")
        settle_result = finish_thread(settle_box, label + " settle")
    finally:
        try:
            blocker.rollback()
        except Exception:
            pass
        blocker.close()
        driver_conn.close()
        settle_conn.close()

    _raw, settle_response, _request = settle_result
    if driver_result.outcome == "progressed":
        check_live(driver_result.advance_called is True and settle_response.get("disposition") == "replay",
                   f"{label}: driver winner leaves exact settlement replay for loser")
    else:
        check_live(settle_response.get("disposition") == "committed" and driver_result.outcome == "deferred"
                   and driver_result.reason == "stale_claim" and driver_result.advance_called is False,
                   f"{label}: settlement winner leaves stale scanner candidate writeless")
    assert_unknown_recovery(chain, fixture, child["effect_id"], token, label)
    check_live(len(progress_rows(chain, fixture["dispatch"]["effect_id"])) == progress_before + 1,
               f"{label}: race has exactly one durable progress winner")
    events_gate.check_global_event_projection(chain, label)
    mark_lane(event_lane(mode, "SETTLE-RACE"))


def lane_replay_restart(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-restart"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    result = driver.run_once(scanner)
    check_live(result.outcome == "progressed" and result.step is not None and result.step.work_id == child["effect_id"],
               f"{label}: initial recovery progressed")
    stored = fx._effect_row(chain.bootstrap, child["effect_id"])["outcome"]
    check_live(stored == unknown_envelope(token), f"{label}: stored outcome is the exact recovery receipt")

    readonly_restart = fx.open_login(chain.cluster, "v29_readonly")
    restart_writer = chain.cluster.connect(login=runtime.login)
    try:
        restart_scanner, restart_driver = lifecycle_pair(restart_writer, readonly_restart.connection)
        recovered = [item for item in scan_all(restart_scanner) if item.work_kind == "listener_recovery" and item.work_id == child["effect_id"]]
        check_live(recovered == [], f"{label}: restart rescan does not rediscover terminal unknown work")
        stale = zero_write_step(chain, restart_driver, candidate, label + " restart stale zero-write")
        check_live(stale.outcome == "deferred" and stale.reason == "stale_claim" and stale.advance_called is False,
                   f"{label}: stale pre-restart candidate remains writeless after restart")
        replayed = fx.assert_zero_write(
            chain.bootstrap,
            lambda: fx.advance(restart_writer, child["effect_id"], stored, label=label + " exact replay"),
            label=label + " exact replay zero-write",
        )
        _raw, replay_response, _request = replayed
        check_live(replay_response.get("disposition") == "replay", f"{label}: exact settlement reread is replay")
    finally:
        readonly_restart.connection.close()
        restart_writer.close()
    assert_unknown_recovery(chain, fixture, child["effect_id"], token, label)
    mark_lane(event_lane(mode, "REPLAY-RESTART"))


def run_event_mode_live(mode: str) -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain(f"m6-events-{mode}") as chain:
        runtime = fx.open_login(chain.cluster, "v29_runtime")
        readonly = fx.open_login(chain.cluster, "v29_readonly")
        try:
            owner = install_root_world(chain, runtime.connection, f"m6-{mode}-shared-root")
            lane_crash_unknown(chain, runtime, readonly, mode, owner)
            lane_busy_foreign_stale(chain, runtime, readonly, mode, owner)
            lane_settle_race(chain, runtime, readonly, mode, owner)
            lane_replay_restart(chain, runtime, readonly, mode, owner)
        finally:
            runtime.connection.close()
            readonly.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


# ------------------------------- debt lanes --------------------------------


def produce_dispatch_debt(chain: fx.ScratchChain, runtime: Any, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
    fixture = host_fixture(chain, runtime.connection, owner, "parallel", label, listeners=1)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 5000, label)
    envelope = fx.unknown({"kind": "listener_call"}, token)
    before = fx.snapshot(chain.bootstrap)
    fx.advance(runtime.connection, child["effect_id"], envelope, commit=False, label=label + " rollback unknown")
    runtime.connection.rollback()
    check_live(fx.snapshot(chain.bootstrap) == before and debt_rows(chain, kind="dispatch", effect_id=child["effect_id"]) == [],
               f"{label}: rollback is atomic and leaves no dispatch debt")
    mark_lane(debt_aspect_lane("dispatch", "ROLLBACK"))
    _raw, response, _request = fx.advance(runtime.connection, child["effect_id"], envelope, label=label + " committed unknown")
    check_live(response.get("disposition") == "committed", f"{label}: unknown settlement committed")
    debts = debt_rows(chain, kind="dispatch", effect_id=child["effect_id"])
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and debts[0]["run_id"] is None,
               f"{label}: real SQL producer projected exactly one open dispatch debt")
    mark_lane(debt_aspect_lane("dispatch", "PRODUCTION"))
    replayed = fx.assert_zero_write(chain.bootstrap, lambda: fx.advance(runtime.connection, child["effect_id"], envelope, label=label + " replay"), label=label + " replay zero-write")
    check_live(replayed[1].get("disposition") == "replay" and len(debt_rows(chain, kind="dispatch", effect_id=child["effect_id"])) == 1,
               f"{label}: exact settlement replay does not duplicate debt")
    mark_lane(debt_aspect_lane("dispatch", "REPLAY"))
    return {"kind": "dispatch", "debt": debts[0], "effect_id": child["effect_id"], "replay_envelope": envelope, "replay_connection": runtime.connection}


def produce_execution_debt(chain: fx.ScratchChain, runtime: Any, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
    model_contract = debt_gate._contract("m6-exec-model-v1", concurrent=True)
    run_contract = debt_gate._contract("m6-exec-run-v1", concurrent=True)
    provider = debt_gate._install_custom(
        chain.login_connection,
        owner,
        provides=[{"key": "m6.exec.model", "descriptor": {"capability": "model_call"}, "contract_version": "m6-exec-model-v1"}],
        contracts={"model_call": model_contract},
        identity="m6-exec-provider-" + uuid.uuid4().hex[:8],
        label=label + " provider install",
    )
    fx.activate(chain.login_connection, chain.bootstrap, provider.payload["fiber_id"], max_steps=48, label=label + " provider activation")
    runner = debt_gate._install_custom(
        chain.login_connection,
        owner,
        requires=["m6.exec.model"],
        contracts={"run_start": run_contract},
        identity="m6-exec-runner-" + uuid.uuid4().hex[:8],
        label=label + " runner install",
    )
    debt_gate._mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.installs SET policy_ref='chat_tool' WHERE install_id=%s::uuid", (runner.payload["install_id"],))],
    )
    run_row = debt_gate._drive_activation(chain, runner.payload["fiber_id"], "run_start", label + " runner activation")
    _raw, run_claim, _ = fx.advance(runtime.connection, run_row["effect_id"], fx.claim(5000), label=label + " run claim")
    start_body = {"v": 1, "request": {"input": "m6 execution debt probe"}, "steps": 4}
    _raw, start_response, _ = fx.advance(runtime.connection, run_row["effect_id"], fx.success(start_body, run_claim["claim"]), label=label + " run start")
    check_live(start_response.get("disposition") == "committed", f"{label}: run_start committed")
    model = one(
        chain.bootstrap,
        "SELECT effect_id::text AS effect_id, run_id::text AS run_id, status FROM v29_cordis.effects WHERE kind='model_call' AND fiber_id=%s::uuid ORDER BY created_at DESC LIMIT 1",
        (runner.payload["fiber_id"],),
    )
    token = claim_effect(runtime.connection, model["effect_id"], 5000, label + " model")
    envelope = fx.unknown({"kind": "model_call"}, token)
    before = fx.snapshot(chain.bootstrap)
    fx.advance(runtime.connection, model["effect_id"], envelope, commit=False, label=label + " rollback unknown")
    runtime.connection.rollback()
    check_live(fx.snapshot(chain.bootstrap) == before and debt_rows(chain, kind="execution", effect_id=model["effect_id"]) == [],
               f"{label}: rollback is atomic and leaves no execution debt")
    mark_lane(debt_aspect_lane("execution", "ROLLBACK"))
    _raw, response, _request = fx.advance(runtime.connection, model["effect_id"], envelope, label=label + " committed unknown")
    check_live(response.get("disposition") == "committed", f"{label}: execution unknown committed")
    debts = debt_rows(chain, kind="execution", effect_id=model["effect_id"])
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and str(debts[0]["run_id"]) == model["run_id"],
               f"{label}: real SQL producer projected exactly one open execution debt")
    mark_lane(debt_aspect_lane("execution", "PRODUCTION"))
    replayed = fx.assert_zero_write(chain.bootstrap, lambda: fx.advance(runtime.connection, model["effect_id"], envelope, label=label + " replay"), label=label + " replay zero-write")
    check_live(replayed[1].get("disposition") == "replay" and len(debt_rows(chain, kind="execution", effect_id=model["effect_id"])) == 1,
               f"{label}: exact execution settlement replay does not duplicate debt")
    mark_lane(debt_aspect_lane("execution", "REPLAY"))
    return {"kind": "execution", "debt": debts[0], "effect_id": model["effect_id"], "replay_envelope": envelope, "replay_connection": runtime.connection}


def produce_inverse_debt(chain: fx.ScratchChain, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
    install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, provides=["m6.inverse.low"], label=label + " install")
    active = fx.activate(chain.login_connection, chain.bootstrap, install.payload["fiber_id"], max_steps=64, label=label + " activation").owner
    debt_gate._insert_contribution(
        chain.bootstrap,
        install.payload["fiber_id"],
        active.episode_id,
        20,
        "service",
        {"op": "unknown", "debt": {"reason": "m6-inverse-fixture"}},
        realm="root",
        key="m6-inverse-unknown-service",
    )
    control = fx._fiber_control_seq(chain.bootstrap, install.payload["fiber_id"])
    off = fx.reconcile(chain.login_connection, install.payload["fiber_id"], "off", control, label=label + " closing off")
    continuation = fx.advance_child(off, chain.login_connection, chain.bootstrap)
    before = fx.snapshot(chain.bootstrap)
    fx.apply_child(chain.login_connection, continuation, commit=False, label=label + " close-start rollback")
    chain.login_connection.rollback()
    check_live(fx.snapshot(chain.bootstrap) == before
               and debt_rows(chain, kind="inverse") == [],
               f"{label}: close-start rollback is atomic and leaves no inverse debt")
    mark_lane(debt_aspect_lane("inverse", "ROLLBACK"))
    close_result = fx.apply_child(chain.login_connection, continuation, label=label + " close-start")
    check_live(close_result.response.get("disposition") == "committed", f"{label}: close-start committed")
    debts = [row for row in debt_rows(chain, kind="inverse") if str(row["fiber_id"]) == install.payload["fiber_id"]]
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and debts[0]["effect_id"] is None and debts[0]["run_id"] is None,
               f"{label}: real close producer projected exactly one open inverse debt")
    mark_lane(debt_aspect_lane("inverse", "PRODUCTION"))

    def replay_inverse() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(chain.login_connection, continuation.effect_id, continuation.envelope, label=label + " close replay")

    replayed = fx.assert_zero_write(chain.bootstrap, replay_inverse, label=label + " inverse replay zero-write")
    check_live(replayed[1] == close_result.response
               and len([row for row in debt_rows(chain, kind="inverse") if str(row["fiber_id"]) == install.payload["fiber_id"]]) == 1,
               f"{label}: exact close replay does not duplicate inverse debt")
    mark_lane(debt_aspect_lane("inverse", "REPLAY"))
    return {"kind": "inverse", "debt": debts[0], "effect_id": continuation.effect_id, "replay_envelope": continuation.envelope, "replay_connection": chain.login_connection}


def debt_resolution_request(login: str, debt_id: str, kind: str, ref: str) -> bytes:
    return canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1",
        "v": 1,
        "principal": login,
        "request_key": "m6-dr-" + ref,
        "method": "debt_resolve",
        "payload": {"debt_id": str(debt_id), "resolution_kind": kind, "resolution_ref": ref, "evidence_ref": "ev-" + ref},
    })


def resolve_debt(operator: Any, debt_id: str, kind: str, ref: str) -> dict[str, Any]:
    request = debt_resolution_request(operator.login, debt_id, kind, ref)
    with operator.connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0])
    operator.connection.commit()
    return parse_canonical_json(raw)


def scan_debt(scanner: CordisLifecycleScanner, debt_id: str, label: str) -> LifecycleCandidate:
    return scan_one(scanner, "debt", debt_id, label)


def observe_debt_state(chain: fx.ScratchChain, scanner: CordisLifecycleScanner, driver: CordisLifecycleDriver,
                       debt_id: str, kind: str, state: str) -> None:
    label = f"m6-{kind}-{state}-observe"
    candidate = scan_debt(scanner, debt_id, label)
    check_live(candidate.facts["kind"] == kind and candidate.facts["state"] == state,
               f"{label}: scanner projects exact kind/state")
    before_resolutions = fx._read_dicts(chain.bootstrap, "SELECT resolution_id::text AS resolution_id FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid", (debt_id,))
    result = zero_write_step(chain, driver, candidate, label + " zero-write")
    check_live(result.outcome == "observed" and result.reason == "debt_" + state and result.advance_called is False,
               f"{label}: driver observes debt without resolving or advancing")
    after_resolutions = fx._read_dicts(chain.bootstrap, "SELECT resolution_id::text AS resolution_id FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid", (debt_id,))
    row = one(chain.bootstrap, "SELECT state FROM v29_cordis.debts WHERE debt_id=%s::uuid", (debt_id,))
    check_live(row["state"] == state and after_resolutions == before_resolutions,
               f"{label}: debt state/history unchanged")
    mark_lane(debt_state_lane(kind, state))


def probe_public_debt_write_denied(connection: Any, label: str) -> None:
    try:
        with connection.cursor() as cursor:
            cursor.execute("UPDATE v29_cordis.debts SET state=state WHERE false")
    except Exception as exc:
        sqlstate = getattr(exc, "pgcode", getattr(exc, "sqlstate", None))
        check_live(sqlstate == "42501", f"{label}: direct debt write gets insufficient_privilege, got {sqlstate}")
    else:
        check_live(False, f"{label}: direct debt write unexpectedly permitted")
    connection.rollback()


def restart_observe_open(chain: fx.ScratchChain, runtime: Any, probe: dict[str, Any]) -> None:
    kind = probe["kind"]
    debt_id = str(probe["debt"]["debt_id"])
    label = f"m6-{kind}-restart"
    readonly = fx.open_login(chain.cluster, "v29_readonly")
    writer = chain.cluster.connect(login=runtime.login)
    try:
        scanner, driver = lifecycle_pair(writer, readonly.connection)
        candidate = scan_debt(scanner, debt_id, label)
        check_live(candidate.facts["state"] == "open", f"{label}: restart rescan rediscovers durable open debt")
        result = zero_write_step(chain, driver, candidate, label + " zero-write")
        check_live(result.outcome == "observed" and result.reason == "debt_open" and result.advance_called is False,
                   f"{label}: restarted driver observes without auto-resolution")
    finally:
        readonly.connection.close()
        writer.close()
    mark_lane(debt_aspect_lane(kind, "RESTART"))


def resolution_rows(chain: fx.ScratchChain, debt_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        chain.bootstrap,
        "SELECT resolution_id::text AS resolution_id, resolution_kind, resolution_ref FROM v29_cordis.debt_resolutions WHERE debt_id=%s::uuid ORDER BY created_at, resolution_id",
        (debt_id,),
    )


def run_resolution_thread(connection: Any, request: bytes) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0])
    connection.commit()
    return parse_canonical_json(raw)


def concurrent_resolution(chain: fx.ScratchChain, probe: dict[str, Any]) -> None:
    kind = probe["kind"]
    debt_id = str(probe["debt"]["debt_id"])
    label = f"m6-{kind}-concurrent-resolution"
    operator_a = fx.open_login(chain.cluster, "v29_operator")
    operator_b = fx.open_login(chain.cluster, "v29_operator")
    try:
        ref_a = "m6-cr-a-" + uuid.uuid4().hex[:10]
        ref_b = "m6-cr-b-" + uuid.uuid4().hex[:10]
        request_a = debt_resolution_request(operator_a.login, debt_id, "resolved", ref_a)
        request_b = debt_resolution_request(operator_b.login, debt_id, "resolved", ref_b)
        pid_a = backend_pid(operator_a.connection)
        pid_b = backend_pid(operator_b.connection)
        with operator_a.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request_a,))
            raw_a = bytes(cursor.fetchone()[0])
        box: dict[str, Any] = {"value": None, "error": None}

        def second() -> None:
            try:
                box["value"] = run_resolution_thread(operator_b.connection, request_b)
            except BaseException as exc:
                box["error"] = exc

        thread = threading.Thread(target=second, name=label, daemon=True)
        thread.start()
        wait_for_g_waiter(chain, pid_b, pid_a, label)
        before_rows = resolution_rows(chain, debt_id)
        operator_a.connection.commit()
        thread.join(15)
        check_live(not thread.is_alive(), f"{label}: second resolution finished")
        if box["error"] is not None:
            raise AssertionError(f"{label}: second resolution thread failed: {box['error']!r}")
        first = parse_canonical_json(raw_a)
        second_response = box["value"]
        check_live(first.get("disposition") == "committed" and first.get("result", {}).get("state") == "resolved",
                   f"{label}: first resolution commits resolved")
        check_live(second_response.get("error", {}).get("code") == "already_terminal",
                   f"{label}: loser gets stable already_terminal after lock release")
        rows = resolution_rows(chain, debt_id)
        refs = [row["resolution_ref"] for row in rows]
        check_live(len(rows) == len(before_rows) + 1 and refs.count(ref_a) == 1 and ref_b not in refs,
                   f"{label}: exactly one resolution row survives; loser has zero writes")
        state = one(chain.bootstrap, "SELECT state, resolution_ref FROM v29_cordis.debts WHERE debt_id=%s::uuid", (debt_id,))
        check_live(state["state"] == "resolved" and state["resolution_ref"] == ref_a,
                   f"{label}: debt terminal state belongs to winning resolution")
    finally:
        operator_a.connection.close()
        operator_b.connection.close()
    mark_lane(debt_aspect_lane(kind, "CONCURRENT-RESOLUTION"))


def run_debt_kind(chain: fx.ScratchChain, runtime: Any, readonly: Any, operator: Any, probe: dict[str, Any]) -> None:
    kind = probe["kind"]
    debt_id = str(probe["debt"]["debt_id"])
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    restart_observe_open(chain, runtime, probe)
    observe_debt_state(chain, scanner, driver, debt_id, kind, "open")

    debt_gate._mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.debts SET state='reconciling' WHERE debt_id=%s::uuid", (debt_id,))],
    )
    probe_public_debt_write_denied(runtime.connection, f"m6-{kind}-runtime-debt-write")
    probe_public_debt_write_denied(operator.connection, f"m6-{kind}-operator-debt-write")
    probe_public_debt_write_denied(readonly.connection, f"m6-{kind}-readonly-debt-write")
    observe_debt_state(chain, scanner, driver, debt_id, kind, "reconciling")
    debt_gate._mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.debts SET state='open' WHERE debt_id=%s::uuid", (debt_id,))],
    )

    accepted = resolve_debt(operator, debt_id, "accepted_unknown", "m6-accept-" + uuid.uuid4().hex[:10])
    check_live(accepted.get("result", {}).get("state") == "accepted_unknown", f"m6-{kind}: operator accepted_unknown commits")
    observe_debt_state(chain, scanner, driver, debt_id, kind, "accepted_unknown")
    concurrent_resolution(chain, probe)
    observe_debt_state(chain, scanner, driver, debt_id, kind, "resolved")


def run_debt_live() -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain("m6-debt") as chain:
        runtime = fx.open_login(chain.cluster, "v29_runtime")
        readonly = fx.open_login(chain.cluster, "v29_readonly")
        operator = fx.open_login(chain.cluster, "v29_operator")
        try:
            owner = install_root_world(chain, runtime.connection, "m6-debt-shared-root")
            dispatch_probe = produce_dispatch_debt(chain, runtime, owner, "m6-dispatch-debt")
            run_debt_kind(chain, runtime, readonly, operator, dispatch_probe)
            execution_probe = produce_execution_debt(chain, runtime, owner, "m6-execution-debt")
            run_debt_kind(chain, runtime, readonly, operator, execution_probe)
            inverse_probe = produce_inverse_debt(chain, owner, "m6-inverse-debt")
            run_debt_kind(chain, runtime, readonly, operator, inverse_probe)
        finally:
            runtime.connection.close()
            readonly.connection.close()
            operator.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


# ------------------------- production delegation smoke ---------------------


def run_production_smoke_live() -> tuple[tuple[int, ...], bool]:
    """Non-lane smoke: continuation, dispose, upgrade, and ensure delegation."""
    with fx.scratch_chain("m6-production-smoke") as chain:
        runtime = fx.open_login(chain.cluster, "v29_runtime")
        readonly = fx.open_login(chain.cluster, "v29_readonly")
        try:
            owner = install_root_world(chain, runtime.connection, "m6-smoke-root")
            continuation_install = fx.install_owned(runtime.connection, chain.bootstrap, owner, label="m6 smoke continuation install")
            first = fx.reconcile(runtime.connection, continuation_install.payload["fiber_id"], "on", 0, label="m6 smoke continuation on")
            check_live(first.response.get("disposition") == "committed", "smoke continuation: initial on commits")
            manual = fx.advance_child(first, runtime.connection, chain.bootstrap)
            runtime.connection.rollback()
            scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
            initial_candidate = scan_one(scanner, "continuation", str(first.response["emitted"][0]), "m6 smoke manual comparison")
            check_live(initial_candidate.work_id == manual.effect_id and initial_candidate.facts["input"] == manual.payload,
                       "smoke continuation: scanner rediscovery exactly matches the manual continuation choice")
            continuation_seen = False
            for _round in range(32):
                result = driver.run_once(scanner)
                if result.step is not None and result.step.work_kind == "continuation":
                    continuation_seen = True
                if result.outcome in {"idle", "blocked"}:
                    break
            active = fx.active_owner(chain.bootstrap, continuation_install.payload["fiber_id"])
            check_live(continuation_seen and active.fiber_id == continuation_install.payload["fiber_id"],
                       "smoke continuation: bounded run_once consumes real continuation chain to activation")

            source = fx.install_owned(runtime.connection, chain.bootstrap, owner, provides=["m6-smoke-upgrade-service"], label="m6 smoke upgrade source")
            fx.activate(runtime.connection, chain.bootstrap, source.payload["fiber_id"], max_steps=96, label="m6 smoke upgrade source activation")
            fiber = one(chain.bootstrap, "SELECT control_seq,current_episode_id::text FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (source.payload["fiber_id"],))
            install_row = one(chain.bootstrap, "SELECT owner_episode_id::text FROM v29_cordis.installs WHERE install_id=%s::uuid", (source.payload["install_id"],))
            declaration = copy.deepcopy(source.payload)
            declaration["install_id"] = str(uuid.uuid4())
            declaration["fiber_id"] = str(uuid.uuid4())
            declaration["version"] = "2"
            plan = {
                "v": 1,
                "operation_id": str(uuid.uuid4()),
                "source": {
                    "install_id": source.payload["install_id"],
                    "fiber_id": source.payload["fiber_id"],
                    "episode_id": fiber["current_episode_id"],
                    "control_seq": int(fiber["control_seq"]),
                    "owner_episode_id": install_row["owner_episode_id"],
                },
                "declaration": declaration,
            }
            upgrade = UpgradeSwitchDriver(SqlCommandPort(runtime.connection), readonly.connection)
            started = upgrade.start(plan)
            check_live(started.outcome == "progressed", "smoke upgrade: exact start receipt commits")
            scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
            upgrade_candidate = scan_one(scanner, "upgrade_phase", plan["operation_id"], "m6 smoke upgrade")
            check_live(upgrade_candidate.facts["receipt_count"] == 1, "smoke upgrade: scanner projects exact start receipt namespace")
            upgrade_progressed = False
            for _round in range(24):
                upgrade_result = driver.run_once(scanner)
                if upgrade_result.step is not None and upgrade_result.step.work_kind == "upgrade_phase":
                    check_live(upgrade_result.outcome == "progressed" and upgrade_result.step.advance_called is True,
                               "smoke upgrade: authorized phase advances through the production upgrade driver")
                    upgrade_progressed = True
                    break
                if upgrade_result.outcome in {"idle", "blocked"}:
                    break
            check_live(upgrade_progressed,
                       "smoke upgrade: bounded run_once arbitration reaches an authorized upgrade phase")

            dispose_install = fx.install_owned(runtime.connection, chain.bootstrap, owner, label="m6 smoke dispose install")
            initial = fx.dispose(runtime.connection, dispose_install.payload["install_id"], request_key="m6/smoke/dispose/" + uuid.uuid4().hex,
                                 label="m6 smoke initial dispose")
            check_live(initial.response.get("disposition") == "committed", "smoke dispose: initial intent commits")
            scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
            dispose_candidate = scan_one(scanner, "dispose_pending", dispose_install.payload["install_id"], "m6 smoke dispose")
            dispose_result = driver.step(dispose_candidate)
            check_live(dispose_result.outcome == "progressed" and dispose_result.work_kind == "dispose_pending"
                       and dispose_result.advance_called is True,
                       "smoke dispose: lifecycle driver delegates dispose_pending to the production dispose driver")

            ensure_install = fx.install_owned(runtime.connection, chain.bootstrap, owner, label="m6 smoke ensure install")
            fx.activate(runtime.connection, chain.bootstrap, ensure_install.payload["fiber_id"], max_steps=96, label="m6 smoke ensure activation")
            fx.enter_closing(runtime.connection, chain.bootstrap, ensure_install.payload["fiber_id"], label="m6 smoke ensure closing")
            runtime.connection.rollback()
            scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
            ensure_candidate = scan_one(scanner, "lifecycle_control", ensure_install.payload["fiber_id"], "m6 smoke ensure")
            ensure_result = driver.step(ensure_candidate)
            check_live(ensure_result.outcome == "progressed" and ensure_result.advance_called is True
                       and isinstance(ensure_result.response, dict) and len(ensure_result.response.get("emitted", [])) == 1,
                       f"smoke ensure: legal closing work progresses through one locked ensure advance: {ensure_result!r}")
            ensure_retry = fx.assert_zero_write(chain.bootstrap, lambda: driver.step(ensure_candidate), label="m6 smoke ensure stale zero-write")
            check_live(ensure_retry.outcome == "deferred" and ensure_retry.advance_called is False,
                       "smoke ensure: stale anchor/continuation visibility is zero-write")
        finally:
            runtime.connection.close()
            readonly.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


# --------------------------------- runner ----------------------------------


def run_live() -> None:
    applied_sets = []
    cleanups = []
    for mode in EVENT_MODES:
        applied, cleanup = run_event_mode_live(mode)
        applied_sets.append(applied)
        cleanups.append(cleanup)
    applied, cleanup = run_debt_live()
    applied_sets.append(applied)
    cleanups.append(cleanup)
    applied, cleanup = run_production_smoke_live()
    applied_sets.append(applied)
    cleanups.append(cleanup)
    check_live(all(applied == (1, 2, 3, 4, 5, 7) for applied in applied_sets), "all live clusters use the exact g2 chain")
    check_live(all(cleanups), "all scratch cleanup proofs complete")
    missing = sorted(set(LANES) - PASSED_LANES)
    extra = sorted(PASSED_LANES - set(LANES))
    check_live(not missing and not extra and len(PASSED_LANES) == 47,
               f"exactly 47 fixed lanes passed; missing={missing} extra={extra}")


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: uv run --frozen python v29/tests/test_g2_lifecycle_recovery.py [--live]", file=sys.stderr)
        return 2
    check_static()
    if live:
        try:
            run_live()
        except BaseException:
            print(
                f"[failed] g2-lifecycle-recovery; static_cases={STATIC_CASES}; live_cases={LIVE_CASES}; live=yes",
                file=sys.stderr,
            )
            raise
    cleanup_text = "pass" if live else "not_applicable"
    lanes_text = f"; lanes={len(PASSED_LANES)}" if live else ""
    print(
        f"[passed] g2-lifecycle-recovery; static_cases={STATIC_CASES}; live_cases={LIVE_CASES}; "
        f"live={'yes' if live else 'no'}{lanes_text}; cleanup={cleanup_text}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
