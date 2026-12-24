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
import hashlib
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
from v29.contracts.envelope import canonical_digest, canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.lifecycle_driver import (  # noqa: E402
    CordisLifecycleDriver,
    ListenerRecoveryEvidence,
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


def mark_lane(lane: str, *, consumption_fixture: bool = False) -> None:
    if lane not in LANES:
        raise AssertionError(f"unknown lane {lane}")
    if lane in PASSED_LANES:
        raise AssertionError(f"duplicate lane pass {lane}")
    PASSED_LANES.add(lane)
    fixture = " fixture=consumption-only" if consumption_fixture else ""
    print(
        f"[lane] {lane} pass oracle=ordered-full-snapshot+canonical-bytes+allocator+row-exact-no-unexpected-delta"
        f" scanner=real{fixture}"
    )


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
    check("%s::boolean OR d.state <> 'resolved'" in KIND_SQL["debt"] and "include_resolved_debt" in production,
          "static scanner: terminal resolved debt visibility is an explicit scan projection option")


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
    check("ListenerRecoveryEvidence" in production and "recovery_evidence_required" in production
          and "worker_crash" in production and "lost_result" in production,
          "static driver: unknown recovery requires explicit same-owner crash/lost-result evidence")
    check("BLOCKING_DEBT_STATES" in production and '"resolved"' not in production.split("BLOCKING_DEBT_STATES =", 1)[1].split(")", 1)[0],
          "static driver: production readiness excludes resolved debt from run_once blockers")
    check("include_resolved_debt=False" in production and "_scan_position" in production
          and "next_cursor_position" in production and 'outcome = "deferred"' in production,
          "static driver: arbitration filters terminal debt and continues fair bounded scans without empty blockers")
    check("type_code != 17" in production and "self._runner.discarded" in production
          and "commit_unknown" in production and "mirrors its transaction boundary" in production,
          "static driver: settlement boundary aligns runner discard, bytea type, and commit-unknown protections")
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
    bad_error_reason = {"v": 1, "error": {"code": "stale_claim", "detail": {"reason": 17}}}
    negatives.append(bad_error_reason)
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
    table_allowlist_fragment = "allowed" + "_tables"
    check("row_level_snapshot_diff" in source and "delta_validator" in source and table_allowlist_fragment not in source,
          "static hygiene: write oracle is row-level exact-delta validation, not table allowlists")
    check("validate_unknown_listener_delta" in source and "validate_inverse_close_delta" in source
          and "validate_resolution_delta" in source and "xmin_changed" in source,
          "static hygiene: settlement/close/resolution write lanes pin exact mutation identities and row-version evidence")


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


def lifecycle_pair(writer: Any, observer: Any, *, page_size: int = 256, max_pages: int = 8) -> tuple[CordisLifecycleScanner, CordisLifecycleDriver]:
    scanner = CordisLifecycleScanner(observer, page_size=page_size)
    driver = CordisLifecycleDriver(SqlCommandPort(writer), observer, max_pages=max_pages)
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


def row_identity(table: str, row: dict[str, Any]) -> Any:
    key_fields = {
        "scopes": ("scope_id",), "installs": ("install_id",), "fibers": ("fiber_id",),
        "episodes": ("episode_id",), "contributions": ("contribution_id",), "pins": ("pin_id",),
        "runs": ("run_id",), "effects": ("effect_id",), "events": ("global_seq",),
        "event_allocator": ("singleton",), "requests": ("principal", "request_key"),
        "debts": ("debt_id",), "debt_resolutions": ("resolution_id",),
        "successor_readiness": ("run_id", "stage"), "session_bindings": ("session_id",),
        "compensation_policies": ("compensation_policy_id",), "operator_approvals": ("approval_ref",),
        "operator_reconcile_windows": ("window_id",),
    }
    fields = key_fields.get(table)
    if fields is None:
        return canonical_json_bytes(row)
    return tuple(row[field] for field in fields)


def row_order_key(table: str, row: dict[str, Any]) -> Any:
    if table == "contributions":
        return (row["fiber_id"], row["episode_id"], row["seq"], row["contribution_id"])
    if table == "episodes":
        return (row["fiber_id"], row["epoch"], row["episode_id"])
    return row_identity(table, row)


def ordered_full_snapshot(chain: fx.ScratchChain, label: str) -> dict[str, list[dict[str, Any]]]:
    """Independent ordered closure snapshot with canonical-byte and allocator checks."""

    snap = fx.snapshot(chain.bootstrap)
    canonical_json_bytes(snap)
    for table in fx.SNAPSHOT_TABLES:
        rows = snap[table]
        order_keys = [row_order_key(table, row) for row in rows]
        identity_keys = [row_identity(table, row) for row in rows]
        check_live(order_keys == sorted(order_keys) and len(set(identity_keys)) == len(identity_keys),
                   f"{label}: {table} snapshot rows are ordered unique identities")
        canonical_json_bytes(rows)
    for row in snap["requests"]:
        raw = bytes.fromhex(row["request_canonical_bytes"])
        check_live(hashlib.sha256(raw).hexdigest() == row["request_digest"], f"{label}: request canonical bytes digest exact")
    for row in snap["effects"]:
        check_live(row["input_digest"] == canonical_digest(row["input"]), f"{label}: effect input canonical digest exact")
        if row["outcome"] is not None:
            check_live(row["outcome_digest"] == canonical_digest(row["outcome"]), f"{label}: effect outcome canonical digest exact")
    for row in snap["events"]:
        check_live(row["payload_digest"] == canonical_digest(row["payload"]), f"{label}: event payload canonical digest exact")
    for row in snap["debt_resolutions"]:
        check_live(row["payload_digest"] == canonical_digest(row["payload"]), f"{label}: resolution payload canonical digest exact")
    seqs = [int(row["global_seq"]) for row in snap["events"]]
    allocator = snap["event_allocator"]
    check_live(len(allocator) == 1 and allocator[0]["singleton"] is True, f"{label}: exactly one event allocator row")
    check_live(int(allocator[0]["next_global_seq"]) == (max(seqs) + 1 if seqs else 1),
               f"{label}: allocator exactly follows ordered events without unexpected allocation")
    check_live(seqs == list(range(1, max(seqs) + 1)) if seqs else True,
               f"{label}: ordered event global sequence has no gap or duplicate")
    return snap


def oracle_zero_write(chain: fx.ScratchChain, operation: Callable[[], Any], label: str) -> Any:
    before = ordered_full_snapshot(chain, label)
    result = operation()
    after = ordered_full_snapshot(chain, label)
    check_live(before == after, f"{label}: full ordered snapshot exact zero-write/no-unexpected-delta")
    return result


class DynamicValue:
    def __init__(self, kind: str) -> None:
        self.kind = kind


DYNAMIC_TIMESTAMP = DynamicValue("timestamp")
DYNAMIC_TEXT = DynamicValue("text")
DYNAMIC_UUID = DynamicValue("uuid")


def _dynamic_valid(value: Any, kind: str) -> bool:
    if kind == "timestamp":
        if type(value) is not str or not value.strip():
            return False
        try:
            from datetime import datetime
            datetime.fromisoformat(value)
            return True
        except ValueError:
            return False
    if kind == "text":
        return type(value) is str and bool(value.strip())
    if kind == "uuid":
        if type(value) is not str:
            return False
        try:
            return str(uuid.UUID(value)) == value
        except (ValueError, AttributeError):
            return False
    return False


def _snapshot_row_key(table: str, row: dict[str, Any]) -> Any:
    if table in fx.SNAPSHOT_TABLES:
        key = row_identity(table, row)
    else:
        key = canonical_json_bytes(row)
    return key


def row_level_snapshot_diff(before: dict[str, list[dict[str, Any]]], after: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, dict[Any, Any]]]:
    """Exact row-level mutation projection over the complete ordered closure snapshot.

    ``row_xmin`` is not a logical field, but it is still used to detect physical
    row mutation.  Expected updates therefore validate exact logical changed
    fields while requiring the row version to have changed exactly once at the
    declared row identity.
    """

    diff: dict[str, dict[str, dict[Any, Any]]] = {}
    for table in sorted(set(before) | set(after)):
        before_rows: dict[Any, dict[str, Any]] = {}
        after_rows: dict[Any, dict[str, Any]] = {}
        for row in before.get(table, []):
            key = _snapshot_row_key(table, row)
            if key in before_rows:
                raise AssertionError(f"{table}: duplicate before-snapshot row identity")
            before_rows[key] = row
        for row in after.get(table, []):
            key = _snapshot_row_key(table, row)
            if key in after_rows:
                raise AssertionError(f"{table}: duplicate after-snapshot row identity")
            after_rows[key] = row
        inserted = {key: after_rows[key] for key in sorted(after_rows.keys() - before_rows.keys(), key=repr)}
        deleted = {key: before_rows[key] for key in sorted(before_rows.keys() - after_rows.keys(), key=repr)}
        updated: dict[Any, dict[str, Any]] = {}
        for key in sorted(before_rows.keys() & after_rows.keys(), key=repr):
            old = before_rows[key]
            new = after_rows[key]
            if old == new:
                continue
            logical_old = {field: value for field, value in old.items() if field != "row_xmin"}
            logical_new = {field: value for field, value in new.items() if field != "row_xmin"}
            fields = {
                field: {"before": logical_old.get(field), "after": logical_new.get(field)}
                for field in sorted(set(logical_old) | set(logical_new))
                if logical_old.get(field) != logical_new.get(field)
            }
            updated[key] = {
                "before": old,
                "after": new,
                "logical_fields": fields,
                "xmin_changed": old.get("row_xmin") != new.get("row_xmin"),
            }
        if inserted or deleted or updated:
            diff[table] = {"inserted": inserted, "deleted": deleted, "updated": updated}
    return diff


def _table_diff(diff: dict[str, dict[str, dict[Any, Any]]], table: str) -> dict[str, dict[Any, Any]]:
    return diff.get(table, {"inserted": {}, "deleted": {}, "updated": {}})


def expect_table_shape(diff: dict[str, dict[str, dict[Any, Any]]], table: str, label: str, *, inserted: int = 0, updated: int = 0, deleted: int = 0) -> dict[str, dict[Any, Any]]:
    part = _table_diff(diff, table)
    check_live(len(part["inserted"]) == inserted and len(part["updated"]) == updated and len(part["deleted"]) == deleted,
               f"{label}: {table} exact mutation shape inserted={len(part['inserted'])} updated={len(part['updated'])} deleted={len(part['deleted'])}")
    return part


def expect_delta_tables(diff: dict[str, dict[str, dict[Any, Any]]], expected: frozenset[str], label: str) -> None:
    check_live(set(diff) == set(expected), f"{label}: exact changed-table closure {sorted(diff)} != {sorted(expected)}")
    for table in diff:
        check_live(not diff[table]["deleted"], f"{label}: {table} has no deleted rows")


def expect_update(diff: dict[str, dict[str, dict[Any, Any]]], table: str, key: Any, expected: dict[str, tuple[Any, Any]], label: str) -> dict[str, Any]:
    entry = _table_diff(diff, table)["updated"].get(key)
    check_live(entry is not None, f"{label}: expected {table} update at row identity {key!r}")
    if entry is None:
        raise AssertionError(label)
    fields = entry["logical_fields"]
    check_live(set(fields) == set(expected), f"{label}: {table} exact logical changed fields {sorted(fields)} != {sorted(expected)}")
    check_live(entry["xmin_changed"] is True, f"{label}: {table} expected update has row-version evidence")
    for field, (before_expected, after_expected) in expected.items():
        actual = fields[field]
        for position, want in (("before", before_expected), ("after", after_expected)):
            if isinstance(want, DynamicValue):
                check_live(_dynamic_valid(actual[position], want.kind), f"{label}: {table}.{field} {position} is valid {want.kind}")
            else:
                check_live(actual[position] == want, f"{label}: {table}.{field} {position} exact value")
    return entry


def single_insert(diff: dict[str, dict[str, dict[Any, Any]]], table: str, label: str) -> dict[str, Any]:
    inserted = _table_diff(diff, table)["inserted"]
    check_live(len(inserted) == 1, f"{label}: exactly one inserted {table} row")
    row = next(iter(inserted.values()))
    check_live(type(row.get("row_xmin")) is str and row["row_xmin"].strip(), f"{label}: inserted {table} row has row-version evidence")
    return row


def expect_allocator_increment(diff: dict[str, dict[str, dict[Any, Any]]], label: str) -> int:
    entry = _table_diff(diff, "event_allocator")["updated"].get((True,))
    check_live(entry is not None, f"{label}: allocator singleton update exists")
    if entry is None:
        raise AssertionError(label)
    fields = entry["logical_fields"]
    check_live(set(fields) == {"next_global_seq"} and entry["xmin_changed"] is True,
               f"{label}: allocator changes only next_global_seq with row-version evidence")
    before = fields["next_global_seq"]["before"]
    after = fields["next_global_seq"]["after"]
    check_live(type(before) is int and type(after) is int and after == before + 1,
               f"{label}: allocator advances exactly one ordered global sequence")
    return after


def expect_progress_event(diff: dict[str, dict[str, dict[Any, Any]]], *, effect_id: str, dispatch_id: str, mode: str, sealed: bool, allocator_after: int, label: str) -> None:
    row = single_insert(diff, "events", label)
    check_live(_dynamic_valid(row["event_id"], "uuid") and _dynamic_valid(row["created_at"], "timestamp"),
               f"{label}: progress event dynamic identity/timestamp valid")
    expected_payload = {
        "bailed": False,
        "dispatch_id": dispatch_id,
        "effect_id": effect_id,
        "joined": 1,
        "mode": mode,
        "ordinal": 0,
        "sealed": sealed,
    }
    check_live(row["global_seq"] == allocator_after - 1 and row["effect_id"] == effect_id
               and row["entity_type"] == "effect" and row["entity_id"] == dispatch_id and row["entity_seq"] == 1
               and row["event_kind"] == "dispatch_progress" and row["payload"] == expected_payload
               and row["payload_digest"] == canonical_digest(expected_payload),
               f"{label}: exactly one canonical dispatch-progress row")


def expect_settlement_effect(diff: dict[str, dict[str, dict[Any, Any]]], *, effect_id: str, envelope: dict[str, Any], owner: str, label: str) -> dict[str, Any]:
    status = {"success": "succeeded", "unknown": "unknown", "failed": "failed"}[envelope["class"]]
    return expect_update(
        diff,
        "effects",
        (effect_id,),
        {
            "status": ("claimed", status),
            "outcome": (None, envelope),
            "outcome_digest": (None, canonical_digest(envelope)),
            "settled_at": (None, DYNAMIC_TIMESTAMP),
            "claim_owner": (owner, None),
            "lease_until": (DYNAMIC_TIMESTAMP, None),
        },
        label + " settlement-effect",
    )


def expect_parent_blocked_unknown(diff: dict[str, dict[str, dict[Any, Any]]], *, parent_effect_id: str, mode: str, label: str) -> None:
    part = _table_diff(diff, "effects")
    entry = part["updated"].get((parent_effect_id,))
    check_live(entry is not None, f"{label}: terminal blocked parent update exists")
    if entry is None:
        raise AssertionError(label)
    fields = entry["logical_fields"]
    check_live(set(fields) == {"outcome", "outcome_digest", "settled_at", "status"},
               f"{label}: parent terminal update exact fields")
    check_live(fields["status"]["before"] == "ready" and fields["status"]["after"] == "succeeded"
               and fields["settled_at"]["before"] is None and _dynamic_valid(fields["settled_at"]["after"], "timestamp"),
               f"{label}: parent terminal status/timestamp exact")
    outcome = fields["outcome"]["after"]
    check_live(fields["outcome"]["before"] is None and fields["outcome_digest"]["after"] == canonical_digest(outcome)
               and outcome.get("class") == "success" and outcome.get("body", {}).get("kind") == "dispatch"
               and outcome.get("body", {}).get("result", {}).get("classification") == "blocked_unknown"
               and outcome.get("body", {}).get("result", {}).get("mode") == mode,
               f"{label}: parent outcome is exact blocked_unknown dispatch classification")


def expect_unknown_debt_insert(diff: dict[str, dict[str, dict[Any, Any]]], *, kind: str, effect_id: str | None, run_id: str | None, label: str) -> dict[str, Any]:
    row = single_insert(diff, "debts", label)
    check_live(_dynamic_valid(row["debt_id"], "uuid") and _dynamic_valid(row["created_at"], "timestamp")
               and _dynamic_valid(row["updated_at"], "timestamp"),
               f"{label}: debt dynamic id/timestamps valid")
    check_live(row["kind"] == kind and row["state"] == "open" and row["effect_id"] == effect_id and row["run_id"] == run_id
               and row["external_obligation_id"] is None and row["evidence_ref"] is None
               and row["resolved_at"] is None and row["resolution_ref"] is None
               and row["reason_code"] == ("inverse_unknown_debt" if kind == "inverse" else "unknown_effect_debt")
               and type(row["principal"]) is str and row["principal"].strip()
               and row["created_at"] == row["updated_at"],
               f"{label}: inserted debt stable fields exact")
    return row


def validate_unknown_listener_delta(
    diff: dict[str, dict[str, dict[Any, Any]]],
    _result: Any,
    *,
    effect_id: str,
    envelope: dict[str, Any],
    owner: str,
    dispatch_id: str,
    mode: str,
    parent_update: bool,
    sealed: bool,
    label: str,
) -> None:
    expect_delta_tables(diff, frozenset({"effects", "events", "event_allocator", "debts"}), label)
    expect_table_shape(diff, "effects", label, inserted=0, updated=2 if parent_update else 1)
    expect_table_shape(diff, "debts", label, inserted=1)
    expect_table_shape(diff, "events", label, inserted=1)
    expect_table_shape(diff, "event_allocator", label, updated=1)
    effect_entry = expect_settlement_effect(diff, effect_id=effect_id, envelope=envelope, owner=owner, label=label)
    if parent_update:
        expect_parent_blocked_unknown(diff, parent_effect_id=dispatch_id, mode=mode, label=label)
    allocator_after = expect_allocator_increment(diff, label)
    expect_progress_event(diff, effect_id=effect_id, dispatch_id=dispatch_id, mode=mode, sealed=sealed,
                          allocator_after=allocator_after, label=label)
    debt = expect_unknown_debt_insert(diff, kind="dispatch", effect_id=effect_id, run_id=None, label=label)
    check_live(debt["fiber_id"] == effect_entry["after"]["fiber_id"] and debt["episode_id"] == effect_entry["after"]["episode_id"]
               and debt["principal"] == effect_entry["after"]["request_actor"],
               f"{label}: dispatch debt binds exactly to the unknown listener fiber/episode/actor")


def validate_success_listener_delta(
    diff: dict[str, dict[str, dict[Any, Any]]],
    _result: Any,
    *,
    effect_id: str,
    envelope: dict[str, Any],
    owner: str,
    dispatch_id: str,
    mode: str,
    sealed: bool,
    label: str,
) -> None:
    sequential_insert = mode in {"serial", "bail", "waterfall"}
    expect_delta_tables(diff, frozenset({"effects", "events", "event_allocator"}), label)
    expect_table_shape(diff, "effects", label, inserted=1 if sequential_insert else 0, updated=1)
    expect_table_shape(diff, "events", label, inserted=1)
    expect_table_shape(diff, "event_allocator", label, updated=1)
    effect_entry = expect_settlement_effect(diff, effect_id=effect_id, envelope=envelope, owner=owner, label=label)
    allocator_after = expect_allocator_increment(diff, label)
    expect_progress_event(diff, effect_id=effect_id, dispatch_id=dispatch_id, mode=mode, sealed=sealed,
                          allocator_after=allocator_after, label=label)
    if sequential_insert:
        row = single_insert(diff, "effects", label)
        settled = effect_entry["after"]
        check_live(_dynamic_valid(row["effect_id"], "uuid") and _dynamic_valid(row["created_at"], "timestamp")
                   and row["kind"] == "listener_call" and row["status"] == "ready"
                   and row["parent_effect_id"] == dispatch_id and row["ordinal"] == int(settled["ordinal"]) + 1
                   and row["fiber_id"] == settled["fiber_id"] and row["episode_id"] == settled["episode_id"]
                   and row["request_actor"] == settled["request_actor"] and row["run_id"] is None
                   and row["attempt"] == 0 and row["fence"] == 0 and row["claim_owner"] is None
                   and row["lease_until"] is None and row["outcome"] is None and row["outcome_digest"] is None
                   and row["settled_at"] is None and row["input_digest"] == canonical_digest(row["input"]),
                   f"{label}: success materializes exactly one untouched next sequential listener")


def validate_execution_unknown_delta(
    diff: dict[str, dict[str, dict[Any, Any]]],
    _result: Any,
    *,
    effect_id: str,
    envelope: dict[str, Any],
    owner: str,
    run_id: str,
    label: str,
) -> None:
    expect_delta_tables(diff, frozenset({"effects", "debts"}), label)
    expect_table_shape(diff, "effects", label, updated=1)
    expect_table_shape(diff, "debts", label, inserted=1)
    effect_entry = expect_settlement_effect(diff, effect_id=effect_id, envelope=envelope, owner=owner, label=label)
    debt = expect_unknown_debt_insert(diff, kind="execution", effect_id=effect_id, run_id=run_id, label=label)
    check_live(debt["fiber_id"] == effect_entry["after"]["fiber_id"] and debt["episode_id"] == effect_entry["after"]["episode_id"]
               and debt["principal"] == effect_entry["after"]["request_actor"],
               f"{label}: execution debt binds exactly to the unknown model fiber/episode/actor")


def validate_resolution_delta(
    diff: dict[str, dict[str, dict[Any, Any]]],
    _result: Any,
    *,
    debt_id: str,
    before_state: str,
    before_resolution_ref: str | None,
    resolution_kind: str,
    resolution_ref: str,
    principal: str,
    label: str,
) -> None:
    expect_delta_tables(diff, frozenset({"debts", "debt_resolutions"}), label)
    expect_table_shape(diff, "debts", label, updated=1)
    expect_table_shape(diff, "debt_resolutions", label, inserted=1)
    update = expect_update(
        diff,
        "debts",
        (debt_id,),
        {
            "state": (before_state, resolution_kind),
            "resolution_ref": (before_resolution_ref, resolution_ref),
            "resolved_at": (None if before_state == "open" else DYNAMIC_TIMESTAMP, DYNAMIC_TIMESTAMP),
            "updated_at": (DYNAMIC_TIMESTAMP, DYNAMIC_TIMESTAMP),
        },
        label + " debt-update",
    )
    fields = update["logical_fields"]
    from datetime import datetime
    resolved_after = datetime.fromisoformat(fields["resolved_at"]["after"])
    updated_after = datetime.fromisoformat(fields["updated_at"]["after"])
    check_live(abs((updated_after - resolved_after).total_seconds()) <= 1.0,
               f"{label}: debt resolution timestamps are same-row atomic clock values")
    row = single_insert(diff, "debt_resolutions", label)
    expected_payload = {"resolution_kind": resolution_kind, "resolution_ref": resolution_ref, "evidence_ref": "ev-" + resolution_ref}
    check_live(_dynamic_valid(row["resolution_id"], "uuid") and _dynamic_valid(row["created_at"], "timestamp")
               and row["debt_id"] == debt_id and row["principal"] == principal
               and row["resolution_kind"] == resolution_kind and row["resolution_ref"] == resolution_ref
               and row["evidence_ref"] == "ev-" + resolution_ref and row["payload"] == expected_payload
               and row["payload_digest"] == canonical_digest(expected_payload),
               f"{label}: exactly one canonical resolution history row")


def validate_inverse_close_delta(
    diff: dict[str, dict[str, dict[Any, Any]]],
    result: Any,
    *,
    continuation: Any,
    fiber_id: str,
    label: str,
) -> None:
    expect_delta_tables(diff, frozenset({"contributions", "debts", "effects", "episodes", "event_allocator", "events", "requests"}), label)
    expect_table_shape(diff, "contributions", label, updated=2)
    expect_table_shape(diff, "debts", label, inserted=1)
    expect_table_shape(diff, "effects", label, updated=1)
    expect_table_shape(diff, "episodes", label, updated=1)
    expect_table_shape(diff, "event_allocator", label, updated=1)
    expect_table_shape(diff, "events", label, inserted=1)
    expect_table_shape(diff, "requests", label, inserted=1)

    contribution_entries = list(_table_diff(diff, "contributions")["updated"].values())
    check_live(all(entry["before"]["fiber_id"] == fiber_id and entry["before"]["state"] == "active" for entry in contribution_entries),
               f"{label}: close withdraws exactly the fixture fiber active contributions")
    for entry in sorted(contribution_entries, key=lambda item: int(item["before"]["seq"])):
        fields = entry["logical_fields"]
        check_live(set(fields) == {"state", "withdrawn_at"}
                   and fields["state"]["before"] == "active" and fields["state"]["after"] == "withdrawn"
                   and fields["withdrawn_at"]["before"] is None and _dynamic_valid(fields["withdrawn_at"]["after"], "timestamp")
                   and entry["xmin_changed"] is True,
                   f"{label}: contribution withdrawal exact field mutation")
    withdrawn_ids = sorted(entry["before"]["contribution_id"] for entry in contribution_entries)

    effect_entry = expect_update(
        diff,
        "effects",
        (continuation.effect_id,),
        {
            "status": ("ready", "succeeded"),
            "outcome": (None, continuation.envelope),
            "outcome_digest": (None, canonical_digest(continuation.envelope)),
            "settled_at": (None, DYNAMIC_TIMESTAMP),
        },
        label + " close-effect",
    )
    episode_id = effect_entry["after"]["episode_id"]
    episode_entry = expect_update(
        diff,
        "episodes",
        (episode_id,),
        {
            "state": ("active", "closing"),
            "outcome": (None, "ok"),
        },
        label + " episode-close",
    )
    debt = expect_unknown_debt_insert(diff, kind="inverse", effect_id=None, run_id=None, label=label)
    check_live(debt["fiber_id"] == fiber_id and debt["episode_id"] == episode_id
               and debt["principal"] == effect_entry["after"]["request_actor"],
               f"{label}: inverse debt binds exactly to closing fiber/episode/actor")

    allocator_after = expect_allocator_increment(diff, label)
    event = single_insert(diff, "events", label)
    expected_payload = {
        "control_seq": int(continuation.payload["expected_control_seq"]) - 1,
        "episode_id": episode_id,
        "epoch": int(episode_entry["before"]["epoch"]),
        "failure": None,
        "outcome": "ok",
        "reason": "target_drift",
        "withdrawn_ids": withdrawn_ids,
    }
    check_live(_dynamic_valid(event["event_id"], "uuid") and _dynamic_valid(event["created_at"], "timestamp"),
               f"{label}: episode_closing event dynamic identity/timestamp valid")
    check_live(event["global_seq"] == allocator_after - 1 and event["effect_id"] == continuation.effect_id
               and event["entity_type"] == "fiber" and event["entity_id"] == fiber_id
               and event["event_kind"] == "episode_closing",
               f"{label}: episode_closing event exact identity/ordering fields")
    check_live(event["payload"] == expected_payload and event["payload_digest"] == canonical_digest(expected_payload),
               f"{label}: episode_closing event exact canonical payload; actual={event['payload']!r} expected={expected_payload!r}")

    request = single_insert(diff, "requests", label)
    actor = effect_entry["after"]["request_actor"]
    check_live(_dynamic_valid(request["created_at"], "timestamp")
               and request["principal"] == str(fx.principal_id(actor)) and request["request_key"] == continuation.request_key
               and request["verb"] == continuation.kind and request["effect_id"] == continuation.effect_id
               and request["request_canonical_bytes"] == canonical_json_bytes(continuation.payload).hex()
               and request["request_digest"] == canonical_digest(continuation.payload)
               and request["request_state"] == "committed" and request["reconcile_attempts"] == 0
               and request["last_reconcile_at"] is None and request["resolved_at"] is None
               and request["response_envelope"] == result.response,
               f"{label}: exactly one canonical continuation request row")


def oracle_write(chain: fx.ScratchChain, operation: Callable[[], Any], label: str, *, delta_validator: Callable[[dict[str, dict[str, dict[Any, Any]]], Any], None]) -> Any:
    before = ordered_full_snapshot(chain, label)
    result = operation()
    after = ordered_full_snapshot(chain, label)
    diff = row_level_snapshot_diff(before, after)
    delta_validator(diff, result)
    return result


def zero_write_step(chain: fx.ScratchChain, driver: CordisLifecycleDriver, candidate: LifecycleCandidate, label: str) -> Any:
    return oracle_zero_write(chain, lambda: driver.step(candidate), label=label)


def fake_worker_crash(chain: fx.ScratchChain, runtime: Any, effect_id: str, lease_ms: int, label: str) -> tuple[dict[str, Any], tuple[ListenerRecoveryEvidence, ...]]:
    """A separate same-login worker connection claims, then crashes before any result."""

    worker = chain.cluster.connect(login=runtime.login)
    try:
        token = claim_effect(worker, effect_id, lease_ms, label + " fake-worker")
    finally:
        worker.close()
    evidence = ListenerRecoveryEvidence(
        effect_id=effect_id,
        claim_owner=token["owner"],
        attempt=token["attempt"],
        fence=token["fence"],
        proof="worker_crash",
        evidence_ref="fw-crash-lost-" + uuid.uuid4().hex[:20],
    )
    return token, (evidence,)


def assert_settlement_exact_and_conflicts(chain: fx.ScratchChain, connection: Any, effect_id: str, envelope: dict[str, Any], label: str) -> None:
    exact = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, effect_id, envelope, label=label + " exact replay"),
        label + " exact replay full-oracle",
    )
    check_live(exact[1].get("disposition") == "replay", f"{label}: exact settlement bytes replay with zero writes")
    changed = copy.deepcopy(envelope)
    changed["body"]["oracle_changed_bytes"] = "changed"
    changed_result = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, effect_id, changed, label=label + " changed bytes"),
        label + " changed-bytes full-oracle",
    )
    check_live(changed_result[1].get("error", {}).get("code") == "receipt_conflict",
               f"{label}: changed settlement bytes are stable receipt_conflict/zero-write")
    kind_conflict = copy.deepcopy(envelope)
    kind_conflict["body"]["kind"] = "tool_call" if kind_conflict["body"].get("kind") != "tool_call" else "listener_call"
    kind_result = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, effect_id, kind_conflict, label=label + " kind conflict"),
        label + " kind-conflict full-oracle",
    )
    check_live(kind_result[1].get("error", {}).get("code") == "receipt_conflict",
               f"{label}: settlement kind conflict is stable receipt_conflict/zero-write")


def assert_command_exact_and_conflicts(chain: fx.ScratchChain, connection: Any, effect_id: str, envelope: dict[str, Any], label: str) -> None:
    exact = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, effect_id, envelope, label=label + " exact command replay"),
        label + " exact command replay full-oracle",
    )
    check_live(exact[1].get("effect_id") == effect_id and "error" not in exact[1],
               f"{label}: exact command bytes replay/readback with zero writes")
    body = envelope["body"]
    kind = body["kind"]
    key = body["request_key"]
    changed_payload = copy.deepcopy(body["payload"])
    changed_payload["oracle_changed_bytes"] = "changed"
    changed = fx.command(kind, changed_payload, key)
    changed_result = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, effect_id, changed, label=label + " command changed bytes"),
        label + " command changed-bytes full-oracle",
    )
    check_live(changed_result[1].get("error", {}).get("code") == "request_conflict",
               f"{label}: changed command bytes are stable request_conflict/zero-write")
    other_kind = "command_dispose" if kind != "command_dispose" else "command_install"
    kind_conflict = fx.command(other_kind, copy.deepcopy(body["payload"]), key)
    actor = fx._session_user(connection)
    other_effect = fx.effect_id_for(fx.principal_id(actor), other_kind, key)
    kind_result = oracle_zero_write(
        chain,
        lambda: fx.advance(connection, other_effect, kind_conflict, label=label + " command kind conflict"),
        label + " command kind-conflict full-oracle",
    )
    check_live(kind_result[1].get("error", {}).get("code") == "request_conflict",
               f"{label}: same key different command kind is stable request_conflict/zero-write")


# ------------------------------ event lanes --------------------------------


def lane_crash_unknown(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-crash"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token, evidence = fake_worker_crash(chain, runtime, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    check_live(candidate.facts["mode"] == mode and candidate.facts["lease_expired"] is True,
               f"{label}: scanner exposes mode/expiry without deciding crash")
    expiry_only = oracle_zero_write(
        chain,
        lambda: driver.step(candidate, recovery_evidence=()),
        label + " expiry-only control",
    )
    check_live(expiry_only.outcome == "deferred" and expiry_only.reason == "recovery_evidence_required"
               and expiry_only.advance_called is False,
               f"{label}: expiry alone is investigation-only/no-write/no-unknown")
    progress_before = len(progress_rows(chain, fixture["dispatch"]["effect_id"]))
    child_count_before = len(events_gate.listener_children(chain, fixture["dispatch"]["effect_id"]))
    result = oracle_write(
        chain,
        lambda: driver.run_once(scanner, recovery_evidence=evidence),
        label + " evidenced recovery write",
        delta_validator=lambda diff, op_result: validate_unknown_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=unknown_envelope(token), owner=token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode=mode,
            parent_update=mode in {"serial", "bail", "waterfall"}, sealed=mode != "parallel", label=label,
        ),
    )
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
    assert_settlement_exact_and_conflicts(chain, runtime.connection, child["effect_id"], unknown_envelope(token), label)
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
    _raw, settled, _request = oracle_write(
        chain,
        lambda: fx.advance(runtime.connection, child["effect_id"], success_envelope, label=label + " real success"),
        label + " busy-success full-oracle",
        delta_validator=lambda diff, op_result: validate_success_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=success_envelope, owner=token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode=mode, sealed=mode == "emit", label=label,
        ),
    )
    check_live(settled.get("disposition") == "committed", f"{label}: real same-owner settlement commits")
    stale = zero_write_step(chain, driver, candidate, label + " stale zero-write")
    check_live(stale.outcome == "deferred" and stale.reason == "stale_claim" and stale.advance_called is False,
               f"{label}: stale scanner candidate is revalidated and never replayed")
    row = fx._effect_row(chain.bootstrap, child["effect_id"])
    check_live(row["status"] == "succeeded" and row["outcome"] == success_envelope,
               f"{label}: authoritative success remains unchanged")
    assert_settlement_exact_and_conflicts(chain, runtime.connection, child["effect_id"], success_envelope, label)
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
    token, evidence = fake_worker_crash(chain, runtime, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, _driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    envelope = unknown_envelope(token)
    progress_before = len(progress_rows(chain, fixture["dispatch"]["effect_id"]))

    def run_settlement_race() -> tuple[Any, Any]:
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
            driver_box = threaded_after_barrier(
                barrier,
                f"{label}-driver",
                lambda: race_driver.step(candidate, recovery_evidence=evidence),
            )
            settle_box = threaded_after_barrier(barrier, f"{label}-settle", lambda: fx.advance(settle_conn, child["effect_id"], envelope, label=label + " direct unknown"))
            barrier.wait()
            wait_for_g_waiter(chain, driver_pid, blocker_pid, label + " driver")
            wait_for_g_waiter(chain, settle_pid, blocker_pid, label + " settle")
            blocker.rollback()
            driver_result = finish_thread(driver_box, label + " driver")
            settle_result = finish_thread(settle_box, label + " settle")
            return driver_result, settle_result
        finally:
            try:
                blocker.rollback()
            except Exception:
                pass
            blocker.close()
            driver_conn.close()
            settle_conn.close()

    driver_result, settle_result = oracle_write(
        chain,
        run_settlement_race,
        label + " settlement-race full-oracle",
        delta_validator=lambda diff, op_result: validate_unknown_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=envelope, owner=token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode=mode,
            parent_update=mode in {"serial", "bail", "waterfall"}, sealed=mode != "parallel", label=label,
        ),
    )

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
    assert_settlement_exact_and_conflicts(chain, runtime.connection, child["effect_id"], envelope, label)
    mark_lane(event_lane(mode, "SETTLE-RACE"))


def lane_replay_restart(chain: fx.ScratchChain, runtime: Any, readonly: Any, mode: str, owner: fx.OwnerRef) -> None:
    label = f"m6-{mode}-restart"
    fixture = host_fixture(chain, runtime.connection, owner, mode, label)
    child = fixture["children"][0]
    token, evidence = fake_worker_crash(chain, runtime, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_one(scanner, "listener_recovery", child["effect_id"], label)
    result = oracle_write(
        chain,
        lambda: driver.run_once(scanner, recovery_evidence=evidence),
        label + " restart-initial-recovery full-oracle",
        delta_validator=lambda diff, op_result: validate_unknown_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=unknown_envelope(token), owner=token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode=mode,
            parent_update=mode in {"serial", "bail", "waterfall"}, sealed=mode != "parallel", label=label,
        ),
    )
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
        replayed = oracle_zero_write(
            chain,
            lambda: fx.advance(restart_writer, child["effect_id"], stored, label=label + " exact replay"),
            label=label + " exact replay zero-write",
        )
        _raw, replay_response, _request = replayed
        check_live(replay_response.get("disposition") == "replay", f"{label}: exact settlement reread is replay")
    finally:
        readonly_restart.connection.close()
        restart_writer.close()
    assert_unknown_recovery(chain, fixture, child["effect_id"], token, label)
    assert_settlement_exact_and_conflicts(chain, runtime.connection, child["effect_id"], stored, label)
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


def produce_dispatch_debt(chain: fx.ScratchChain, runtime: Any, readonly: Any, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
    fixture = host_fixture(chain, runtime.connection, owner, "parallel", label, listeners=1)
    child = fixture["children"][0]
    token = claim_effect(runtime.connection, child["effect_id"], 5000, label)
    envelope = fx.unknown({"kind": "listener_call"}, token)
    before = ordered_full_snapshot(chain, label)
    fx.advance(runtime.connection, child["effect_id"], envelope, commit=False, label=label + " rollback unknown")
    runtime.connection.rollback()
    check_live(ordered_full_snapshot(chain, label) == before and debt_rows(chain, kind="dispatch", effect_id=child["effect_id"]) == [],
               f"{label}: rollback is atomic and leaves no dispatch debt")
    assert_no_matching_debt_scan(chain, readonly, "dispatch", label, effect_id=child["effect_id"])
    _raw, response, _request = oracle_write(
        chain,
        lambda: fx.advance(runtime.connection, child["effect_id"], envelope, label=label + " committed unknown"),
        label + " production full-oracle",
        delta_validator=lambda diff, op_result: validate_unknown_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=envelope, owner=token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode="parallel", parent_update=True, sealed=True, label=label,
        ),
    )
    check_live(response.get("disposition") == "committed", f"{label}: unknown settlement committed")
    debts = debt_rows(chain, kind="dispatch", effect_id=child["effect_id"])
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and debts[0]["run_id"] is None,
               f"{label}: real SQL producer projected exactly one open dispatch debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "dispatch", "open", label + " production")
    replayed = oracle_zero_write(chain, lambda: fx.advance(runtime.connection, child["effect_id"], envelope, label=label + " replay"), label=label + " replay zero-write")
    check_live(replayed[1].get("disposition") == "replay" and len(debt_rows(chain, kind="dispatch", effect_id=child["effect_id"])) == 1,
               f"{label}: exact settlement replay does not duplicate debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "dispatch", "open", label + " replay")
    assert_settlement_exact_and_conflicts(chain, runtime.connection, child["effect_id"], envelope, label)
    mark_lane(debt_aspect_lane("dispatch", "ROLLBACK"))
    mark_lane(debt_aspect_lane("dispatch", "PRODUCTION"))
    mark_lane(debt_aspect_lane("dispatch", "REPLAY"))
    return {"kind": "dispatch", "debt": debts[0], "effect_id": child["effect_id"], "replay_envelope": envelope, "replay_connection": runtime.connection}


def produce_execution_debt(chain: fx.ScratchChain, runtime: Any, readonly: Any, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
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
    before = ordered_full_snapshot(chain, label)
    fx.advance(runtime.connection, model["effect_id"], envelope, commit=False, label=label + " rollback unknown")
    runtime.connection.rollback()
    check_live(ordered_full_snapshot(chain, label) == before and debt_rows(chain, kind="execution", effect_id=model["effect_id"]) == [],
               f"{label}: rollback is atomic and leaves no execution debt")
    assert_no_matching_debt_scan(chain, readonly, "execution", label, effect_id=model["effect_id"])
    _raw, response, _request = oracle_write(
        chain,
        lambda: fx.advance(runtime.connection, model["effect_id"], envelope, label=label + " committed unknown"),
        label + " production full-oracle",
        delta_validator=lambda diff, op_result: validate_execution_unknown_delta(
            diff, op_result, effect_id=model["effect_id"], envelope=envelope, owner=token["owner"],
            run_id=model["run_id"], label=label,
        ),
    )
    check_live(response.get("disposition") == "committed", f"{label}: execution unknown committed")
    debts = debt_rows(chain, kind="execution", effect_id=model["effect_id"])
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and str(debts[0]["run_id"]) == model["run_id"],
               f"{label}: real SQL producer projected exactly one open execution debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "execution", "open", label + " production")
    replayed = oracle_zero_write(chain, lambda: fx.advance(runtime.connection, model["effect_id"], envelope, label=label + " replay"), label=label + " replay zero-write")
    check_live(replayed[1].get("disposition") == "replay" and len(debt_rows(chain, kind="execution", effect_id=model["effect_id"])) == 1,
               f"{label}: exact execution settlement replay does not duplicate debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "execution", "open", label + " replay")
    assert_settlement_exact_and_conflicts(chain, runtime.connection, model["effect_id"], envelope, label)
    mark_lane(debt_aspect_lane("execution", "ROLLBACK"))
    mark_lane(debt_aspect_lane("execution", "PRODUCTION"))
    mark_lane(debt_aspect_lane("execution", "REPLAY"))
    return {"kind": "execution", "debt": debts[0], "effect_id": model["effect_id"], "replay_envelope": envelope, "replay_connection": runtime.connection}


def produce_inverse_debt(chain: fx.ScratchChain, runtime: Any, readonly: Any, owner: fx.OwnerRef, label: str) -> dict[str, Any]:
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
    before = ordered_full_snapshot(chain, label)
    fx.apply_child(chain.login_connection, continuation, commit=False, label=label + " close-start rollback")
    chain.login_connection.rollback()
    check_live(ordered_full_snapshot(chain, label) == before
               and debt_rows(chain, kind="inverse") == [],
               f"{label}: close-start rollback is atomic and leaves no inverse debt")
    assert_no_matching_debt_scan(chain, readonly, "inverse", label, fiber_id=install.payload["fiber_id"])
    close_result = oracle_write(
        chain,
        lambda: fx.apply_child(chain.login_connection, continuation, label=label + " close-start"),
        label + " production full-oracle",
        delta_validator=lambda diff, op_result: validate_inverse_close_delta(
            diff, op_result, continuation=continuation, fiber_id=install.payload["fiber_id"], label=label,
        ),
    )
    check_live(close_result.response.get("disposition") == "committed", f"{label}: close-start committed")
    debts = [row for row in debt_rows(chain, kind="inverse") if str(row["fiber_id"]) == install.payload["fiber_id"]]
    check_live(len(debts) == 1 and debts[0]["state"] == "open" and debts[0]["effect_id"] is None and debts[0]["run_id"] is None,
               f"{label}: real close producer projected exactly one open inverse debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "inverse", "open", label + " production")

    def replay_inverse() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(chain.login_connection, continuation.effect_id, continuation.envelope, label=label + " close replay")

    replayed = oracle_zero_write(chain, replay_inverse, label=label + " inverse replay zero-write")
    check_live(replayed[1] == close_result.response
               and len([row for row in debt_rows(chain, kind="inverse") if str(row["fiber_id"]) == install.payload["fiber_id"]]) == 1,
               f"{label}: exact close replay does not duplicate inverse debt")
    consume_debt_with_scanner(chain, runtime, readonly, str(debts[0]["debt_id"]), "inverse", "open", label + " replay")
    assert_command_exact_and_conflicts(chain, chain.login_connection, continuation.effect_id, continuation.envelope, label)
    mark_lane(debt_aspect_lane("inverse", "ROLLBACK"))
    mark_lane(debt_aspect_lane("inverse", "PRODUCTION"))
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


def consume_debt_with_scanner(chain: fx.ScratchChain, runtime: Any, readonly: Any, debt_id: str, kind: str, state: str, label: str) -> LifecycleCandidate:
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    candidate = scan_debt(scanner, debt_id, label)
    check_live(candidate.facts["kind"] == kind and candidate.facts["state"] == state,
               f"{label}: real scanner discovers exact durable debt kind/state")
    result = zero_write_step(chain, driver, candidate, label + " scanner-consumption")
    check_live(result.outcome == "observed" and result.reason == "debt_" + state and result.advance_called is False,
               f"{label}: real scanner consumption observes without resolution/write")
    return candidate


def assert_no_matching_debt_scan(chain: fx.ScratchChain, readonly: Any, kind: str, label: str, *, effect_id: str | None = None, fiber_id: str | None = None) -> None:
    scanner = CordisLifecycleScanner(readonly.connection, page_size=256)
    matches = []
    for item in scan_all(scanner):
        if item.work_kind != "debt" or item.facts.get("kind") != kind:
            continue
        if effect_id is not None and item.facts.get("effect_id") == effect_id:
            matches.append(item)
        if fiber_id is not None and item.facts.get("fiber_id") == fiber_id:
            matches.append(item)
    check_live(matches == [], f"{label}: real scanner confirms rollback left no matching {kind} debt")


def assert_probe_exact_and_conflicts(chain: fx.ScratchChain, probe: dict[str, Any], label: str) -> None:
    if probe["kind"] == "inverse":
        assert_command_exact_and_conflicts(
            chain, probe["replay_connection"], probe["effect_id"], probe["replay_envelope"], label
        )
    else:
        assert_settlement_exact_and_conflicts(
            chain, probe["replay_connection"], probe["effect_id"], probe["replay_envelope"], label
        )


def observe_debt_state(chain: fx.ScratchChain, scanner: CordisLifecycleScanner, driver: CordisLifecycleDriver,
                       debt_id: str, kind: str, state: str, probe: dict[str, Any] | None = None) -> None:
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
    if probe is not None:
        assert_probe_exact_and_conflicts(chain, probe, label)
    mark_lane(debt_state_lane(kind, state), consumption_fixture=(state == "reconciling"))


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


def concurrent_resolution(chain: fx.ScratchChain, probe: dict[str, Any], scanner: CordisLifecycleScanner, driver: CordisLifecycleDriver) -> None:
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
        before_candidate = scan_debt(scanner, debt_id, label + " pre-resolution")
        check_live(before_candidate.facts["state"] == "accepted_unknown",
                   f"{label}: real scanner rediscovers accepted_unknown before concurrent resolution")
        before_observe = zero_write_step(chain, driver, before_candidate, label + " pre-resolution scanner consumption")
        check_live(before_observe.outcome == "observed" and before_observe.advance_called is False,
                   f"{label}: pre-resolution scanner consumption is zero-write")
        pid_a = backend_pid(operator_a.connection)
        pid_b = backend_pid(operator_b.connection)

        def run_resolution_race() -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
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
            return parse_canonical_json(raw_a), box["value"], before_rows

        before_resolution_ref = one(
            chain.bootstrap,
            "SELECT resolution_ref FROM v29_cordis.debts WHERE debt_id=%s::uuid",
            (debt_id,),
        )["resolution_ref"]
        first, second_response, before_rows = oracle_write(
            chain,
            run_resolution_race,
            label + " concurrent-resolution write full-oracle",
            delta_validator=lambda diff, op_result: validate_resolution_delta(
                diff, op_result, debt_id=debt_id, before_state="accepted_unknown", before_resolution_ref=before_resolution_ref,
                resolution_kind="resolved", resolution_ref=ref_a, principal=str(fx.principal_id(operator_a.login)), label=label,
            ),
        )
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
        exact_replay = oracle_zero_write(
            chain,
            lambda: run_resolution_thread(operator_a.connection, request_a),
            label + " exact resolution replay full-oracle",
        )
        check_live(exact_replay.get("disposition") == "replay",
                   f"{label}: exact resolution bytes replay without a second resolution row")
        changed_ref = debt_resolution_request(operator_a.login, debt_id, "resolved", ref_a + "-changed")
        changed = oracle_zero_write(
            chain,
            lambda: run_resolution_thread(operator_a.connection, changed_ref),
            label + " changed resolution bytes full-oracle",
        )
        check_live(changed.get("error", {}).get("code") == "already_terminal",
                   f"{label}: changed resolution bytes are stable already_terminal/zero-write")
        kind_conflict = debt_resolution_request(operator_a.login, debt_id, "accepted_unknown", ref_a + "-kind")
        kind_result = oracle_zero_write(
            chain,
            lambda: run_resolution_thread(operator_a.connection, kind_conflict),
            label + " resolution kind-conflict full-oracle",
        )
        check_live(kind_result.get("error", {}).get("code") == "already_terminal",
                   f"{label}: resolution kind conflict is stable already_terminal/zero-write")
        after_candidate = scan_debt(scanner, debt_id, label + " post-resolution")
        check_live(after_candidate.facts["state"] == "resolved",
                   f"{label}: real scanner rediscovers resolved state")
        after_observe = zero_write_step(chain, driver, after_candidate, label + " post-resolution scanner consumption")
        check_live(after_observe.outcome == "observed" and after_observe.reason == "debt_resolved"
                   and after_observe.advance_called is False,
                   f"{label}: resolved scanner consumption remains observational/zero-write")
    finally:
        operator_a.connection.close()
        operator_b.connection.close()
    mark_lane(debt_aspect_lane(kind, "CONCURRENT-RESOLUTION"))


def assert_resolved_debt_not_blocking(chain: fx.ScratchChain, scanner: CordisLifecycleScanner, driver: CordisLifecycleDriver,
                                      debt_id: str, kind: str) -> None:
    label = f"m6-{kind}-resolved-not-blocking"
    candidate = scan_debt(scanner, debt_id, label)
    check_live(candidate.facts["state"] == "resolved", f"{label}: real scanner sees terminal resolved metadata")
    result = driver.run_once(scanner)
    check_live(debt_id not in result.blocked_debt_ids,
               f"{label}: resolved debt is not collected as a run_once blocker")
    check_live(result.outcome != "blocked" or result.blocked_debt_ids != (debt_id,),
               f"{label}: resolved debt alone cannot block/starve run_once")


def run_debt_kind(chain: fx.ScratchChain, runtime: Any, readonly: Any, operator: Any, probe: dict[str, Any]) -> None:
    kind = probe["kind"]
    debt_id = str(probe["debt"]["debt_id"])
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection)
    restart_observe_open(chain, runtime, probe)
    observe_debt_state(chain, scanner, driver, debt_id, kind, "open", probe)

    debt_gate._mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.debts SET state='reconciling' WHERE debt_id=%s::uuid", (debt_id,))],
    )
    probe_public_debt_write_denied(runtime.connection, f"m6-{kind}-runtime-debt-write")
    probe_public_debt_write_denied(operator.connection, f"m6-{kind}-operator-debt-write")
    probe_public_debt_write_denied(readonly.connection, f"m6-{kind}-readonly-debt-write")
    observe_debt_state(chain, scanner, driver, debt_id, kind, "reconciling", probe)
    debt_gate._mutate_bootstrap(
        chain.bootstrap,
        [("UPDATE v29_cordis.debts SET state='open' WHERE debt_id=%s::uuid", (debt_id,))],
    )

    accepted_ref = "m6-accept-" + uuid.uuid4().hex[:10]
    accepted = oracle_write(
        chain,
        lambda: resolve_debt(operator, debt_id, "accepted_unknown", accepted_ref),
        f"m6-{kind}-accepted-resolution full-oracle",
        delta_validator=lambda diff, op_result: validate_resolution_delta(
            diff, op_result, debt_id=debt_id, before_state="open", before_resolution_ref=None,
            resolution_kind="accepted_unknown", resolution_ref=accepted_ref, principal=str(fx.principal_id(operator.login)),
            label=f"m6-{kind}-accepted-resolution",
        ),
    )
    check_live(accepted.get("result", {}).get("state") == "accepted_unknown", f"m6-{kind}: operator accepted_unknown commits")
    observe_debt_state(chain, scanner, driver, debt_id, kind, "accepted_unknown", probe)
    concurrent_resolution(chain, probe, scanner, driver)
    observe_debt_state(chain, scanner, driver, debt_id, kind, "resolved", probe)
    assert_resolved_debt_not_blocking(chain, scanner, driver, debt_id, kind)


def run_debt_live() -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain("m6-debt") as chain:
        runtime = fx.open_login(chain.cluster, "v29_runtime")
        readonly = fx.open_login(chain.cluster, "v29_readonly")
        operator = fx.open_login(chain.cluster, "v29_operator")
        try:
            owner = install_root_world(chain, runtime.connection, "m6-debt-shared-root")
            dispatch_probe = produce_dispatch_debt(chain, runtime, readonly, owner, "m6-dispatch-debt")
            run_debt_kind(chain, runtime, readonly, operator, dispatch_probe)
            execution_probe = produce_execution_debt(chain, runtime, readonly, owner, "m6-execution-debt")
            run_debt_kind(chain, runtime, readonly, operator, execution_probe)
            inverse_probe = produce_inverse_debt(chain, runtime, readonly, owner, "m6-inverse-debt")
            run_debt_kind(chain, runtime, readonly, operator, inverse_probe)
        finally:
            runtime.connection.close()
            readonly.connection.close()
            operator.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


# ------------------------- production delegation smoke ---------------------


def seed_resolved_debt_metadata(chain: fx.ScratchChain, count: int, label: str) -> list[str]:
    """Fixture-only terminal debt metadata used to prove scan fairness."""

    statements: list[tuple[str, tuple[Any, ...]]] = []
    debt_ids: list[str] = []
    principal = str(fx.principal_id("v29_operator"))
    for index in range(count):
        debt_id = str(uuid.uuid4())
        resolution_id = str(uuid.uuid4())
        ref = f"{label}-resolved-{index}-{uuid.uuid4().hex[:12]}"
        payload = {"resolution_kind": "resolved", "resolution_ref": ref, "evidence_ref": "ev-" + ref}
        debt_ids.append(debt_id)
        statements.append((
            "INSERT INTO v29_cordis.debts "
            "(debt_id, kind, state, principal, reason_code, resolved_at, resolution_ref) "
            "VALUES (%s::uuid, 'dispatch', 'resolved', %s, 'm6_scan_fairness', now(), %s)",
            (debt_id, principal, ref),
        ))
        statements.append((
            "INSERT INTO v29_cordis.debt_resolutions "
            "(resolution_id, debt_id, principal, resolution_kind, resolution_ref, evidence_ref, payload, payload_digest) "
            "VALUES (%s::uuid, %s::uuid, %s, 'resolved', %s, %s, %s::jsonb, %s)",
            (
                resolution_id,
                debt_id,
                principal,
                ref,
                "ev-" + ref,
                canonical_json_bytes(payload).decode("utf-8"),
                canonical_digest(payload),
            ),
        ))
    debt_gate._mutate_bootstrap(chain.bootstrap, statements)
    return debt_ids


def run_scan_fairness_regression(chain: fx.ScratchChain, runtime: Any, readonly: Any, owner: fx.OwnerRef) -> None:
    """Terminal resolved metadata ahead of listener work cannot exhaust arbitration."""

    label = "m6-scan-fairness"
    seeded_ids = seed_resolved_debt_metadata(chain, 7, label)
    fixture = host_fixture(chain, runtime.connection, owner, "emit", label, listeners=1)
    child = fixture["children"][0]
    _token, evidence = fake_worker_crash(chain, runtime, child["effect_id"], 1, label)
    wait_lease_expired(chain, child["effect_id"], label)
    page_size = 2
    max_pages = 2
    scanner, driver = lifecycle_pair(runtime.connection, readonly.connection, page_size=page_size, max_pages=max_pages)
    visible = scan_all(scanner)
    visible_resolved = {item.work_id for item in visible if item.work_kind == "debt" and item.facts.get("state") == "resolved"}
    check_live(set(seeded_ids) <= visible_resolved,
               f"{label}: default real scanner keeps all terminal resolved metadata visible")
    positions = {(item.work_kind, item.work_id): index for index, item in enumerate(visible)}
    seeded_positions = [positions[("debt", debt_id)] for debt_id in seeded_ids]
    listener_position = positions[("listener_recovery", child["effect_id"])]
    check_live(len(seeded_ids) > page_size * max_pages and max(seeded_positions) < listener_position,
               f"{label}: regression fixture places more than one bounded scan round of resolved debt ahead of later work")
    result = oracle_write(
        chain,
        lambda: driver.run_once(scanner, recovery_evidence=evidence),
        label + " arbitration full-oracle",
        delta_validator=lambda diff, op_result: validate_unknown_listener_delta(
            diff, op_result, effect_id=child["effect_id"], envelope=unknown_envelope(_token), owner=_token["owner"],
            dispatch_id=fixture["dispatch"]["effect_id"], mode="emit", parent_update=False, sealed=True, label=label,
        ),
    )
    check_live(result.outcome == "progressed" and result.step is not None
               and result.step.work_kind == "listener_recovery" and result.step.work_id == child["effect_id"],
               f"{label}: terminal resolved metadata cannot starve later listener recovery: {result!r}")
    check_live(result.pages == 1 and result.scanned == 1 and result.blocked_debt_ids == ()
               and result.next_cursor_position is None,
               f"{label}: resolved metadata consumes no driver scan/page blocking budget: {result!r}")


def run_production_smoke_live() -> tuple[tuple[int, ...], bool]:
    """Non-lane smoke: scan fairness, continuation, dispose, upgrade, and ensure delegation."""
    with fx.scratch_chain("m6-production-smoke") as chain:
        runtime = fx.open_login(chain.cluster, "v29_runtime")
        readonly = fx.open_login(chain.cluster, "v29_readonly")
        try:
            owner = install_root_world(chain, runtime.connection, "m6-smoke-root")
            run_scan_fairness_regression(chain, runtime, readonly, owner)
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
            ensure_retry = oracle_zero_write(chain, lambda: driver.step(ensure_candidate), label="m6 smoke ensure stale zero-write")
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
