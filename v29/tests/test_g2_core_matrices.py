#!/usr/bin/env python3
"""V29 M7 gate for command, coeffect, and closed bypass matrices.

Static mode validates the reviewed vector manifest, source pins, SQL call
closure, replacement inventory, and the complete bypass Cartesian product.  Live
mode uses disposable PostgreSQL, real LOGIN subjects, ``SqlCommandPort`` and the
frozen SQL/scanner/driver paths.  Bootstrap SQL is limited to fixture setup,
fault injection, and independent readback.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_cordis_inverse as inverse_gate  # noqa: E402
import test_g2_lifecycle_recovery as lifecycle_gate  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.dispose_driver import CordisDisposeDriver  # noqa: E402
from v29.cordis.dispose_scanner import CordisDisposeScanner  # noqa: E402
from v29.cordis.sql_command_port import (  # noqa: E402
    COMMAND_EXECUTE_SQL,
    SqlCommandPort,
    build_sql_command_envelope,
    command_effect_id,
)
from v29.cordis.sql_port_boundary import PortError  # noqa: E402

VECTOR_PATH = TEST_DIR / "vectors/g2-core-matrices-v2.json"
STATIC_CASES = 0
LIVE_CASES = 0
PASSED_LANES: set[str] = set()
INCOMPLETE_LANES: dict[str, str] = {}
LANE_ORDER: list[str] = []
MANIFEST: dict[str, Any] = {}
COMMAND_CELLS: dict[str, dict[str, Any]] = {}
COEFFECT_CELLS: dict[str, dict[str, Any]] = {}
BYPASS_CELLS: dict[str, dict[str, Any]] = {}

COMMAND_BEHAVIORS = (
    "install_root", "install_existing", "install_child", "install_reuse",
    "reconcile_on", "reconcile_off", "reconcile_retry", "reconcile_ensure",
    "dispose", "reserved_advance",
)
COMMAND_ROLES = ("loader", "runtime", "operator", "readonly", "no_group", "multi_group")
COMMAND_ACTIONS = ("install", "on", "off", "retry", "ensure", "dispose", "advance")
COEFFECT_AXES = ("path", "capability", "budget")
COEFFECT_VECTORS = ("ORIGINAL", "WITHDRAW-REPLACEMENT", "TAMPER-OOB", "EXACT-REPLAY")
BYPASS_ROLES = (
    "loader", "runtime", "operator", "readonly", "no_group", "multi_group",
    "cordis_executor", "migration_admin", "exec_owner", "obligation_service",
)
BYPASS_ENTRIES = (
    "direct_insert", "direct_update", "direct_delete", "direct_truncate",
    "trigger_private_helper", "advance", "advance_v2", "legacy_stub",
    "debt_resolve", "g4_session_barrier", "loader_management_ddl",
)
REPLACEMENTS = (
    "role_family", "advance", "install_payload_valid", "install_preflight",
    "install_delta", "validate_delta", "validate_install_domain", "target_refs",
    "lock_closure", "delta_write_closure_ok", "validate_and_apply_delta",
    "assert_delta_applied", "closing_delta", "pin_readable",
    "activation_consistent", "dispatch_fold", "activation_event_plan",
    "event_delta", "validate_event_domain", "event_payload_valid",
    "fiber_live_state", "reconcile_branch", "debt_resolve",
)
REVIEWED_DB_FILES = (
    "v29/cordis/dispose_driver.py", "v29/cordis/dispose_scanner.py",
    "v29/cordis/lifecycle_driver.py", "v29/cordis/lifecycle_scanner.py",
    "v29/cordis/slots.py", "v29/cordis/sql_command_port.py",
    "v29/cordis/sql_port_boundary.py", "v29/cordis/sql_query_port.py",
    "v29/cordis/upgrade_switch.py", "v29/runtime/cordis_sql_driver.py",
    "v29/runtime/settlement_projection.py", "v29/runtime/sql_session_port.py",
    "v29/runtime/worker.py", "v29/exec/accept.py", "v29/exec/ledger.py",
    "v29/exec/native.py", "v29/migrations.py",
)
LEGACY_STUBS = (
    "session_cancel", "session_poll", "session_respond", "session_start",
    "session_steer", "session_wait", "approval_get", "approval_issue",
    "approval_revoke", "barrier_resolve", "request_resolve", "run_cancel",
    "run_compensate", "run_reconcile",
)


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


def mark_lane(lane: str, *, incomplete: str | None = None) -> None:
    if lane not in LANE_ORDER:
        raise AssertionError(f"unknown lane {lane}")
    if lane in PASSED_LANES or lane in INCOMPLETE_LANES:
        raise AssertionError(f"duplicate lane {lane}")
    if incomplete is None:
        PASSED_LANES.add(lane)
        print(f"[lane] {lane} pass oracle=ordered-full-snapshot+canonical-bytes+acl+zero-unexpected-delta")
    else:
        INCOMPLETE_LANES[lane] = incomplete
        print(f"[lane] {lane} INCOMPLETE evidence={incomplete}")


def one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    rows = fx._read_dicts(conn, sql, params)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, got {len(rows)}: {sql}")
    return rows[0]


def scalar(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    return next(iter(one(conn, sql, params).values()))


def outer(kind: str, payload: dict[str, Any], key: str) -> bytes:
    return canonical_json_bytes({"v": 1, "kind": kind, "request_key": key, "payload": payload})


def execute(port: SqlCommandPort, kind: str, payload: dict[str, Any], key: str) -> tuple[bytes, dict[str, Any]]:
    raw = port.execute(outer(kind, payload, key))
    response = parse_canonical_json(raw)
    check_live(raw == canonical_json_bytes(response), f"{kind}/{key}: response is canonical")
    return raw, response


def sqlstate(exc: BaseException) -> str | None:
    return getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)


def snapshot_diff(before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    return {name for name in set(before) | set(after) if before.get(name) != after.get(name)}


def assert_zero(observer: Any, operation: Callable[[], Any], label: str) -> Any:
    before = fx.snapshot(observer)
    result = operation()
    after = fx.snapshot(observer)
    check_live(not snapshot_diff(before, after), f"{label}: full snapshot changed in {sorted(snapshot_diff(before, after))}")
    return result


def assert_changed(before: dict[str, Any], after: dict[str, Any], expected: set[str], label: str) -> None:
    changed = snapshot_diff(before, after)
    check_live(changed == expected, f"{label}: changed tables {sorted(changed)} != {sorted(expected)}")


def mutate_bootstrap(conn: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    """Apply labelled fixture-only facts; never used by a production assertion."""
    conn.rollback()
    try:
        with conn.cursor() as cursor:
            cursor.execute("RESET ROLE")
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            for sql, params in statements:
                cursor.execute(sql, params)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.rollback()
        with conn.cursor() as cursor:
            cursor.execute("SET session_replication_role = DEFAULT")
        conn.rollback()


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def owned_payload(owner: fx.OwnerRef, identity: str, *, scope: dict[str, Any] | None = None,
                  provides: list[Any] | None = None, requires: list[str] | None = None,
                  check_policy: dict[str, Any] | None = None) -> dict[str, Any]:
    provided, contracts = fx._provided_entries(tuple(provides or []))
    return {
        "install_id": str(uuid.uuid4()), "fiber_id": str(uuid.uuid4()),
        "scope": copy.deepcopy(scope or {"mode": "existing", "id": owner.scope_id}),
        "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
        "identity": identity, "version": "1",
        "manifest": {"requires": list(requires or []), "provides": provided, "priority": 0,
                     "check": copy.deepcopy(check_policy or {})},
        "artifact_digest": "a" * 64, "artifact_kind": "process_invoke",
        "contracts": contracts, "policy_ref": None, "overlay": {},
    }


def reuse_payload(install: dict[str, Any], *, digest: str | None = None) -> dict[str, Any]:
    return {"mode": "reuse", "install_id": install["install_id"], "fiber_id": str(uuid.uuid4()),
            "expected_digest": digest or install["artifact_digest"]}


def reconcile_payload(fiber_id: str, action: str, seq: int) -> dict[str, Any]:
    return {"fiber_id": fiber_id, "action": action, "expected_control_seq": seq}


def drive_continuations(conn: Any, observer: Any, parent: fx.CommandResult, label: str,
                        *, limit: int = 128) -> fx.CommandResult:
    current = parent
    for index in range(limit):
        if fx._continuation_row(observer, current.effect_id, 0) is None:
            return current
        continuation = fx.advance_child(current, conn, observer)
        conn.rollback()
        current = fx.apply_child(conn, continuation, label=f"{label}/{index}")
        if "error" in current.response:
            return current
    raise AssertionError(f"{label}: continuation chain exceeded {limit}")


def command_result_replay(conn: Any, observer: Any, kind: str, payload: dict[str, Any], key: str,
                          label: str) -> fx.CommandResult:
    if kind == "command_install":
        return fx.install_root(conn, payload=payload, request_key=key, label=label)
    if kind == "command_dispose":
        return fx.dispose(conn, payload["install_id"], request_key=key, label=label)
    return fx.reconcile(conn, payload["fiber_id"], payload["action"], payload["expected_control_seq"],
                        request_key=key, label=label)


# ------------------------------ static contract ------------------------------

def load_manifest() -> None:
    global MANIFEST, COMMAND_CELLS, COEFFECT_CELLS, BYPASS_CELLS, LANE_ORDER
    raw = VECTOR_PATH.read_bytes()
    check(len(raw) <= 2 * 1024 * 1024, "manifest size is bounded")
    def no_dupes(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in pairs:
            if key in out:
                raise AssertionError(f"duplicate manifest key {key}")
            out[key] = value
        return out
    MANIFEST = json.loads(raw, object_pairs_hook=no_dupes)
    check(MANIFEST["schema"] == "v29-g2-core-matrices-v2", "manifest schema")
    check(MANIFEST["version"] == 2 and MANIFEST["profile"] == "g2", "manifest version/profile")
    check(MANIFEST["applied"] == [1, 2, 3, 4, 5, 7], "manifest applied chain")
    check(tuple(MANIFEST["enums"]["command_behaviors"]) == COMMAND_BEHAVIORS, "command behavior enum")
    check(tuple(MANIFEST["enums"]["command_roles"]) == COMMAND_ROLES, "command role enum")
    check(tuple(MANIFEST["enums"]["command_actions"]) == COMMAND_ACTIONS, "command action enum")
    check(tuple(MANIFEST["enums"]["coeffect_axes"]) == COEFFECT_AXES, "coeffect axis enum")
    check(tuple(MANIFEST["enums"]["coeffect_vectors"]) == COEFFECT_VECTORS, "coeffect vector enum")
    check(tuple(MANIFEST["enums"]["bypass_roles"]) == BYPASS_ROLES, "bypass role enum")
    check(tuple(MANIFEST["enums"]["bypass_entries"]) == BYPASS_ENTRIES, "bypass entry enum")
    COMMAND_CELLS = {cell["id"]: cell for cell in MANIFEST["command_cells"]}
    COEFFECT_CELLS = {cell["id"]: cell for cell in MANIFEST["coeffect_cells"]}
    BYPASS_CELLS = {cell["id"]: cell for cell in MANIFEST["bypass_cells"]}
    check(len(COMMAND_CELLS) == len(MANIFEST["command_cells"]), "duplicate command cell")
    check(len(COEFFECT_CELLS) == len(MANIFEST["coeffect_cells"]), "duplicate coeffect cell")
    check(len(BYPASS_CELLS) == len(MANIFEST["bypass_cells"]), "duplicate bypass cell")
    check(len(COMMAND_CELLS) == MANIFEST["counts"]["command_cells"], "command count pin")
    check(len(COEFFECT_CELLS) == 12, "exactly 12 coeffect cells")
    check(len(BYPASS_CELLS) == MANIFEST["counts"]["bypass_cells"], "bypass count pin")
    expected_coeffect = {f"CO-{axis.upper()}-{vector}" for axis in COEFFECT_AXES for vector in COEFFECT_VECTORS}
    check(set(COEFFECT_CELLS) == expected_coeffect, "coeffect cell set is the closed 3x4 grid")
    expected_bypass = {
        f"BY-{role.upper()}-{relation.replace('.', '-').upper()}-{entry.upper()}"
        for role in BYPASS_ROLES for relation in MANIFEST["relations"] for entry in BYPASS_ENTRIES
    }
    check(set(BYPASS_CELLS) == expected_bypass, "bypass cell set is the full reviewed Cartesian product")
    check(set(COMMAND_CELLS) == set(MANIFEST["command_cell_ids"]), "command ID manifest equality")
    check(set(BYPASS_CELLS) == set(MANIFEST["bypass_cell_ids"]), "bypass ID manifest equality")
    for cell in MANIFEST["command_cells"]:
        if cell["kind"] == "state":
            check(cell["behavior"] in COMMAND_BEHAVIORS, f"{cell['id']}: behavior enum")
        check(cell["role"] in COMMAND_ROLES, f"{cell['id']}: role enum")
        check(cell["action"] in COMMAND_ACTIONS, f"{cell['id']}: action enum")
        check(cell["classification"] in {"allowed", "denied", "noop", "barrier"}, f"{cell['id']}: classification")
    for rel, pin in MANIFEST["source_pins"].items():
        path = ROOT / rel
        check(path.is_file() and not path.is_symlink(), f"source pin missing/symlink: {rel}")
        check(hashlib.sha256(path.read_bytes()).hexdigest() == pin, f"source pin drift: {rel}")
    LANE_ORDER = list(COMMAND_CELLS) + list(COEFFECT_CELLS) + list(BYPASS_CELLS)
    check(len(LANE_ORDER) == len(set(LANE_ORDER)), "lane IDs are globally unique")


def sql_function_blocks() -> dict[str, tuple[str, str]]:
    blocks: dict[str, tuple[str, str]] = {}
    pattern = re.compile(
        r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(.*?\)\s*RETURNS.*?AS\s+(\$[A-Za-z_]*\$)(.*?)\2\s*;",
        re.S | re.I,
    )
    for rel in ("v29/cordis/schema_v1.sql", "v29/cordis/schema_v2.sql", "v29/runtime/schema_v1.sql"):
        text = (ROOT / rel).read_text()
        for match in pattern.finditer(text):
            blocks[match.group(1)] = (rel, match.group(3))
    return blocks


def relation_writes(body: str) -> set[str]:
    return {
        f"{schema}.{table}"
        for _op, schema, table in re.findall(
            r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE\s+(?:TABLE\s+)?)\s+(v29_cordis|v29_exec)\.(\w+)",
            body, re.I,
        )
    }


def entry_closure(blocks: dict[str, tuple[str, str]], roots: list[str]) -> tuple[set[str], set[str]]:
    names = set(blocks)
    seen: set[str] = set()
    stack = [f"v29_cordis.{root}" for root in roots]
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in blocks:
            stack.extend(f"v29_cordis.{called}" for called in re.findall(r"v29_cordis\.(\w+)\s*\(", blocks[name][1])
                         if f"v29_cordis.{called}" in names)
    relations: set[str] = set()
    for name in seen:
        if name in blocks:
            relations |= relation_writes(blocks[name][1])
    return seen, relations


def static_sql_and_ast() -> None:
    blocks = sql_function_blocks()
    check(len(blocks) >= 190, "SQL function inventory is material")
    closures = {
        "advance": entry_closure(blocks, ["advance"])[1],
        "debt_resolve": entry_closure(blocks, ["debt_resolve"])[1],
        "g4_session_barrier": entry_closure(blocks, [
            "session_start", "session_poll", "session_wait", "session_cancel",
            "session_steer", "session_respond", "barrier_stage",
        ])[1],
        "legacy_stub": set(),
        "advance_v2": set(),
        "loader_management_ddl": set(),
        "trigger_private_helper": set(),
    }
    check(closures == {key: set(value) for key, value in MANIFEST["entry_closures"].items()},
          f"SQL transitive write closure drift: {closures}")
    observed_files: set[str] = set()
    for directory in ("v29/cordis", "v29/runtime", "v29/exec"):
        for path in sorted((ROOT / directory).glob("*.py")):
            tree = ast.parse(path.read_text())
            hits = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in {"execute", "executemany", "commit", "rollback"}]
            if hits:
                observed_files.add(path.relative_to(ROOT).as_posix())
    observed_files.add("v29/migrations.py")
    check(set(REVIEWED_DB_FILES) == observed_files, f"DB-contact file inventory drift: {sorted(observed_files)}")
    for rel in REVIEWED_DB_FILES:
        ast.parse((ROOT / rel).read_text())
    check("v29_cordis.advance_v2" not in (ROOT / "v29/cordis/schema_v2.sql").read_text(),
          "advance_v2 is absent from the g2 step-7 source")
    adaptations = (ROOT / "v29/cordis/schema_v2_adaptations.sql").read_text()
    found = re.findall(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+v29_cordis\.(\w+)\s*\(", adaptations)
    check(tuple(found) == REPLACEMENTS, "D-G2-18 replacement inventory/order is exactly 23")
    check(len(set(found)) == 23, "D-G2-18 replacements are unique")
    manifest = json.loads((ROOT / "v29/cordis/guarded_ddl_manifest.json").read_text())
    check(manifest.get("stub_replacements") == ["debt_resolve"], "debt_resolve is the declared G1 stub replacement")
    check(manifest["function_count"] == 175, "composed function count remains 175")
    for cell in BYPASS_CELLS.values():
        relation = cell["relation"]
        entry = cell["entry"]
        if entry in closures:
            expected = "writer_closure" if relation in closures[entry] else "structural_unreachable"
            if entry in {"legacy_stub", "advance_v2", "trigger_private_helper", "g4_session_barrier"}:
                expected = {"legacy_stub": "fail_closed_stub", "advance_v2": "absent_g2",
                            "trigger_private_helper": "trigger_only",
                            "g4_session_barrier": "absent_g2"}[entry]
            elif entry == "loader_management_ddl":
                expected = "internal_ddl_acl" if cell["role"] in {"cordis_executor", "migration_admin"} else "denied_no_capability"
            check(cell["classification"] == expected, f"{cell['id']}: closure classification")
        check(bool(cell["reason"]), f"{cell['id']}: explicit classification reason")
    role_cells = [cell for cell in COMMAND_CELLS.values() if cell["kind"] == "role"]
    check(len(role_cells) == 42, "command role x action grid has exactly 42 authorization cells")
    check({(cell["role"], cell["action"]) for cell in role_cells} ==
          {(role, action) for role in COMMAND_ROLES for action in COMMAND_ACTIONS},
          "command role x action grid is closed")


def static_allocator_and_deviations() -> None:
    g2 = (ROOT / "v29/cordis/schema_v2.sql").read_text()
    g4 = (ROOT / "v29/runtime/schema_v1.sql").read_text()
    g2_updates = len(re.findall(r"UPDATE\s+v29_cordis\.event_allocator\s+SET\s+next_global_seq\s*=\s*next_global_seq\s*\+\s*1", g2, re.I))
    g4_updates = len(re.findall(r"UPDATE\s+v29_cordis\.event_allocator\s+SET\s+next_global_seq\s*=\s*next_global_seq\s*\+\s*1", g4, re.I))
    check((g2_updates, g4_updates) == (1, 1), "D-G2-15 has exactly one G2 and one G4 inline allocator update")
    check("WHERE singleton=true RETURNING next_global_seq-1" in g2, "G2 allocator locks/returns the singleton row")
    check("WHERE singleton RETURNING next_global_seq - 1" in g4, "G4 allocator locks/returns the singleton row")
    check("GET DIAGNOSTICS v_allocator_rows=ROW_COUNT" in g2 and "v_allocator_table_rows<>1" in g2,
          "G2 allocator proves exactly one updated and one total singleton row")
    check("SET LOCAL check_function_bodies = off" not in g2, "D-G2-17 remains closed: no body-checking override")
    check(MANIFEST["reconciliations"]["D-G2-17"]["status"] == "closed", "D-G2-17 stays closed")
    check(MANIFEST["reconciliations"]["D-G2-10"]["status"] == "closed", "D-G2-10 replay contract reconciled")
    check(MANIFEST["reconciliations"]["D-G2-15"]["status"] == "accepted_C", "D-G2-15 accepted severity-C residual")
    check(MANIFEST["reconciliations"]["D-G2-18"]["status"] == "open_C", "D-G2-18 acceptance waits for the M7 product gap")
    check(len(MANIFEST["reconciliations"]["D-G2-18"]["items"]) == 23, "D-G2-18 item count")
    check({item["name"] for item in MANIFEST["reconciliations"]["D-G2-18"]["items"]} == set(REPLACEMENTS),
          "D-G2-18 item set")


# ------------------------------ live command matrix ------------------------------

class World:
    def __init__(self, chain: fx.ScratchChain):
        self.chain = chain
        self.loader = SqlCommandPort(chain.login_connection)
        self.runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        self.operator_handle = fx.open_login(chain.cluster, "v29_operator")
        self.readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        self.runtime = SqlCommandPort(self.runtime_handle.connection)
        self.ports = {"loader": self.loader, "runtime": self.runtime}
        self.extra_logins: list[str] = []
        self.synthetic_logins: dict[str, str] = {}

    def close(self) -> None:
        for handle in (self.runtime_handle, self.operator_handle, self.readonly_handle):
            try:
                handle.connection.close()
            except Exception:
                pass

    def create_role(self, group: str) -> str:
        login = "v29c_" + uuid.uuid4().hex[:20]
        with self.chain.bootstrap.cursor() as cursor:
            cursor.execute(f'CREATE ROLE "{login}" LOGIN INHERIT')
            if group == "multi_group":
                cursor.execute(f'GRANT v29_runtime, v29_readonly TO "{login}"')
        self.chain.bootstrap.commit()
        self.extra_logins.append(login)
        self.synthetic_logins[group] = login
        return login


def changed_for(kind: str, payload: dict[str, Any]) -> set[str]:
    if kind == "command_install":
        if "mode" in payload:
            return {"fibers", "episodes", "contributions", "effects", "events", "event_allocator", "requests"}
        tables = {"installs", "fibers", "effects", "events", "event_allocator", "requests"}
        if payload.get("owner") is not None:
            tables.update({"contributions", "episodes"})
        if payload["scope"]["mode"] != "existing":
            tables.add("scopes")
        return tables
    if kind == "command_dispose":
        return {"installs", "effects", "events", "event_allocator", "requests"}
    tables = {"fibers", "effects", "events", "event_allocator", "requests"}
    if payload.get("action") == "advance":
        tables.add("episodes")
    return tables


def command_cell(world: World, cell_id: str, kind: str, payload: dict[str, Any], key: str,
                 *, role: str = "loader", expected: dict[str, Any], changed: set[str] | None = None,
                 positive: bool = True) -> tuple[bytes, dict[str, Any]]:
    port = world.ports[role]
    before = fx.snapshot(world.chain.bootstrap)
    raw, response = execute(port, kind, payload, key)
    if "error" in expected:
        check_live(response.get("error", {}).get("code") == expected["error"], f"{cell_id}: error code {response}")
        if "reason" in expected:
            check_live(response["error"].get("detail", {}).get("reason") == expected["reason"], f"{cell_id}: error reason {response}")
        check_live(fx.snapshot(world.chain.bootstrap) == before, f"{cell_id}: negative full snapshot is unchanged")
        mark_lane(cell_id)
        return raw, response
    check_live(response.get("disposition") == expected["disposition"], f"{cell_id}: disposition {response}")
    after = fx.snapshot(world.chain.bootstrap)
    if expected["disposition"] == "replay":
        check_live(after == before, f"{cell_id}: replay full snapshot is unchanged")
    else:
        assert_changed(before, after, changed if changed is not None else changed_for(kind, payload), cell_id)
        receipt = one(world.chain.bootstrap,
                      "SELECT verb,effect_id::text,request_canonical_bytes,response_envelope FROM v29_cordis.requests "
                      "WHERE principal=%s AND request_key=%s", (str(port.principal_id), key))
        check_live(receipt["verb"] == kind and receipt["effect_id"] == response["effect_id"], f"{cell_id}: exact receipt identity")
        check_live(receipt["request_canonical_bytes"] == canonical_json_bytes(payload).hex(), f"{cell_id}: exact payload bytes")
        check_live(receipt["response_envelope"] == response, f"{cell_id}: stored committed response")
        check_live(one(world.chain.bootstrap, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                       (response["effect_id"],))["status"] == "succeeded", f"{cell_id}: effect succeeded")
    before_replay = fx.snapshot(world.chain.bootstrap)
    replay_raw, replay = execute(port, kind, payload, key)
    if kind == "command_install" and expected["disposition"] == "committed":
        expected_replay = dict(response, disposition="replay")
        check_live(replay == expected_replay, f"{cell_id}: install replay projects only disposition")
        check_live(replay_raw == canonical_json_bytes(expected_replay), f"{cell_id}: install replay canonical bytes")
        stored = one(world.chain.bootstrap, "SELECT response_envelope FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
                     (str(port.principal_id), key))["response_envelope"]
        check_live(stored == response, f"{cell_id}: replay does not rewrite stored response")
    else:
        check_live(replay_raw == raw and replay == response, f"{cell_id}: non-install replay returns stored bytes")
    check_live(fx.snapshot(world.chain.bootstrap) == before_replay, f"{cell_id}: exact replay zero-write")
    changed_payload = copy.deepcopy(payload)
    if kind == "command_install":
        if "mode" in changed_payload:
            changed_payload["expected_digest"] = ("b" if changed_payload["expected_digest"][0] == "a" else "a") * 64
        else:
            changed_payload["identity"] = changed_payload["identity"] + "/conflict"
    elif kind == "command_dispose":
        changed_payload["install_id"] = str(uuid.uuid4())
    else:
        changed_payload["expected_control_seq"] += 1
    before_conflict = fx.snapshot(world.chain.bootstrap)
    _raw_c, conflict = execute(port, kind, changed_payload, key)
    check_live(conflict.get("error", {}).get("code") == "request_conflict", f"{cell_id}: changed-bytes conflict {conflict}")
    check_live(fx.snapshot(world.chain.bootstrap) == before_conflict, f"{cell_id}: changed-bytes conflict zero-write")
    if kind == "command_install":
        other_kind, other_payload = "command_dispose", {"install_id": str(uuid.uuid4())}
    elif kind == "command_dispose":
        other_kind, other_payload = "command_install", unique_root_payload("kind-conflict")
    else:
        other_kind, other_payload = "command_dispose", {"install_id": str(uuid.uuid4())}
    before_kind = fx.snapshot(world.chain.bootstrap)
    _raw_k, kind_conflict = execute(port, other_kind, other_payload, key)
    check_live(kind_conflict.get("error", {}).get("code") == "request_conflict", f"{cell_id}: changed-kind conflict {kind_conflict}")
    check_live(fx.snapshot(world.chain.bootstrap) == before_kind, f"{cell_id}: changed-kind conflict zero-write")
    mark_lane(cell_id)
    return raw, response


def direct_advance(conn: Any, effect_id: uuid.UUID | str, envelope: dict[str, Any]) -> tuple[bytes, dict[str, Any]]:
    with conn.cursor() as cursor:
        cursor.execute(COMMAND_EXECUTE_SQL, (str(effect_id), canonical_json_bytes(envelope)))
        row = cursor.fetchone()
    check_live(row is not None and len(row) == 1, "direct advance returned one bytea")
    raw = bytes(row[0])
    conn.rollback()
    return raw, parse_canonical_json(raw)


def scanner_candidate(scanner: CordisDisposeScanner, install_id: str) -> Any:
    position = None
    for _ in range(64):
        page = scanner.scan_page(position)
        for candidate in page.candidates:
            if candidate.install_id == install_id:
                return candidate
        if not page.candidates:
            raise AssertionError(f"scanner did not find {install_id}")
        position = page.next_install_id
    raise AssertionError("scanner keyset did not terminate")


def dispose_driver(world: World) -> tuple[CordisDisposeScanner, CordisDisposeDriver, Any, Any]:
    scanner_login = fx.open_login(world.chain.cluster, "v29_readonly")
    observer_login = fx.open_login(world.chain.cluster, "v29_readonly")
    scanner = CordisDisposeScanner(scanner_login.connection)
    driver = CordisDisposeDriver(SqlCommandPort(world.runtime_handle.connection), observer_login.connection)
    return scanner, driver, scanner_login, observer_login


def drive_dispose_to_terminal(world: World, install_id: str, label: str) -> None:
    scanner, driver, scanner_login, observer_login = dispose_driver(world)
    try:
        for _ in range(32):
            candidate = scanner_candidate(scanner, install_id)
            result = driver.step(candidate)
            check_live(result.outcome in {"progressed", "replayed"}, f"{label}: unexpected {result.outcome}:{result.reason}")
            state = scalar(world.chain.bootstrap, "SELECT state FROM v29_cordis.installs WHERE install_id=%s::uuid", (install_id,))
            if state == "disposed":
                return
        raise AssertionError(f"{label}: dispose did not reach disposed")
    finally:
        scanner_login.connection.close()
        observer_login.connection.close()


def run_role_grid(world: World) -> None:
    no_group = world.create_role("no_group")
    multi_group = world.create_role("multi_group")
    role_logins = {"loader": world.chain.login, "runtime": world.runtime_handle.login,
                   "operator": world.operator_handle.login, "readonly": world.readonly_handle.login,
                   "no_group": no_group, "multi_group": multi_group}
    action_kind = {action: ("command_install" if action == "install" else
                            "command_dispose" if action == "dispose" else "command_reconcile")
                   for action in COMMAND_ACTIONS}
    for role in COMMAND_ROLES:
        login = role_logins[role]
        conn = world.chain.cluster.connect(login=login)
        try:
            for action in COMMAND_ACTIONS:
                cell = COMMAND_CELLS[f"CMD-ROLE-{role.upper()}-{action.upper()}"]
                kind = action_kind[action]
                logical = scalar(world.chain.bootstrap,
                                 "SELECT v29_cordis.role_allowed(%s::name,'command',%s,'admit_and_apply')",
                                 (login, kind))
                acl = scalar(world.chain.bootstrap,
                             "SELECT has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE')", (login,))
                check_live(logical is cell["logical_allowed"], f"{cell['id']}: role_allowed={logical}")
                check_live(acl is cell["sql_acl_allowed"], f"{cell['id']}: SQL ACL={acl}")
                if not acl:
                    before = fx.snapshot(world.chain.bootstrap)
                    try:
                        with conn.cursor() as cursor:
                            cursor.execute("SELECT v29_cordis.advance(%s::uuid,%s::bytea)", (str(uuid.uuid4()), b"{}"))
                    except Exception as exc:
                        check_live(sqlstate(exc) == "42501", f"{cell['id']}: expected ACL SQLSTATE, got {sqlstate(exc)}")
                    else:
                        check_live(False, f"{cell['id']}: ACL-denied advance executed")
                    conn.rollback()
                    check_live(fx.snapshot(world.chain.bootstrap) == before, f"{cell['id']}: ACL denial zero-write")
                elif not logical:
                    payload = unique_root_payload("multi-group-denied")
                    key = "m7/role/" + uuid.uuid4().hex
                    before = fx.snapshot(world.chain.bootstrap)
                    raw, response = direct_advance(conn, command_effect_id(fx.principal_id(login), "command_install", key),
                                                   fx.command("command_install", payload, key))
                    check_live(response.get("error", {}).get("code") == "unauthorized", f"{cell['id']}: logical denial {response}")
                    check_live(fx.snapshot(world.chain.bootstrap) == before, f"{cell['id']}: logical denial zero-write")
                mark_lane(cell["id"])
        finally:
            conn.close()


def run_command_live(world: World) -> None:
    chain = world.chain
    root = unique_root_payload("m7-root")
    root_key = "m7/command/root"
    command_cell(world, "CMD-INSTALL-ROOT-EMPTY", "command_install", root, root_key,
                 expected={"disposition": "committed"})
    before = fx.snapshot(chain.bootstrap)
    _raw, replay = execute(world.loader, "command_install", root, root_key)
    check_live(replay.get("disposition") == "replay" and fx.snapshot(chain.bootstrap) == before, "root duplicate replay")
    mark_lane("CMD-INSTALL-ROOT-DUPLICATE-SAME-KEY")
    command_cell(world, "CMD-INSTALL-ROOT-DUPLICATE-CHANGED-BYTES", "command_install", dict(root, identity="changed"),
                 root_key, expected={"error": "request_conflict"}, positive=False)
    command_cell(world, "CMD-INSTALL-ROOT-DUPLICATE-CHANGED-KIND", "command_dispose", {"install_id": root["install_id"]},
                 root_key, expected={"error": "request_conflict"}, positive=False)
    command_cell(world, "CMD-INSTALL-ROOT-SECOND-ROOT", "command_install", unique_root_payload("m7-second-root"),
                 "m7/command/second-root", expected={"error": "invalid_args", "reason": "unique_root"}, positive=False)
    owner = fx.activate(chain.login_connection, chain.bootstrap, root["fiber_id"], label="m7 root").owner

    existing = owned_payload(owner, "m7-existing-runtime")
    command_cell(world, "CMD-INSTALL-EXISTING-OPEN", "command_install", existing, "m7/command/existing-open",
                 role="runtime", expected={"disposition": "committed"})

    closed_scope_payload = owned_payload(owner, "m7-closed-scope", scope={
        "mode": "child", "id": str(uuid.uuid4()), "parent_id": owner.scope_id, "realm_overrides": {}})
    command_cell(world, "CMD-INSTALL-CHILD-PARENT-OPEN-SETUP", "command_install", closed_scope_payload,
                 "m7/command/closed-scope-setup", expected={"disposition": "committed"})
    mutate_bootstrap(chain.bootstrap, [("UPDATE v29_cordis.scopes SET closed_at=clock_timestamp() WHERE scope_id=%s::uuid",
                                         (closed_scope_payload["scope"]["id"],))])
    command_cell(world, "CMD-INSTALL-EXISTING-CLOSED", "command_install",
                 owned_payload(owner, "m7-existing-closed", scope={"mode": "existing", "id": closed_scope_payload["scope"]["id"]}),
                 "m7/command/existing-closed", expected={"error": "scope_closed", "reason": "install_scope"}, positive=False)

    override_scope = owned_payload(owner, "m7-override-scope", scope={
        "mode": "child", "id": str(uuid.uuid4()), "parent_id": owner.scope_id,
        "realm_overrides": {"svc.override": "realm"}})
    command_cell(world, "CMD-INSTALL-CHILD-OVERRIDE-SETUP", "command_install", override_scope,
                 "m7/command/override-scope-setup", expected={"disposition": "committed"})
    command_cell(world, "CMD-INSTALL-EXISTING-OVERRIDE", "command_install",
                 owned_payload(owner, "m7-existing-override", scope={"mode": "existing", "id": override_scope["scope"]["id"]}),
                 "m7/command/existing-override", expected={"disposition": "committed"})
    intercept_scope = owned_payload(owner, "m7-intercept-scope", scope={
        "mode": "child", "id": str(uuid.uuid4()), "parent_id": owner.scope_id, "realm_overrides": {},
        "intercept": {"v": 1, "rules": [{"realm": "root", "key": "svc.intercept", "action": "reject"}]}})
    command_cell(world, "CMD-INSTALL-CHILD-INTERCEPT-SETUP", "command_install", intercept_scope,
                 "m7/command/intercept-scope-setup", expected={"disposition": "committed"})
    command_cell(world, "CMD-INSTALL-EXISTING-INTERCEPT", "command_install",
                 owned_payload(owner, "m7-existing-intercept", scope={"mode": "existing", "id": intercept_scope["scope"]["id"]}),
                 "m7/command/existing-intercept", expected={"disposition": "committed"})
    command_cell(world, "CMD-INSTALL-CHILD-PARENT-OPEN", "command_install",
                 owned_payload(owner, "m7-child-open", scope={"mode": "child", "id": str(uuid.uuid4()),
                                                              "parent_id": owner.scope_id, "realm_overrides": {}}),
                 "m7/command/child-open", expected={"disposition": "committed"})
    command_cell(world, "CMD-INSTALL-CHILD-PARENT-CLOSED", "command_install",
                 owned_payload(owner, "m7-child-closed", scope={"mode": "child", "id": str(uuid.uuid4()),
                                                                 "parent_id": closed_scope_payload["scope"]["id"], "realm_overrides": {}}),
                 "m7/command/child-closed", expected={"error": "scope_closed", "reason": "install_parent"}, positive=False)
    command_cell(world, "CMD-INSTALL-CHILD-WRONG-OWNER-EPISODE", "command_install",
                 owned_payload(fx.OwnerRef(owner.fiber_id, str(uuid.uuid4()), owner.scope_id), "m7-child-wrong-owner",
                               scope={"mode": "child", "id": str(uuid.uuid4()), "parent_id": owner.scope_id, "realm_overrides": {}}),
                 "m7/command/child-wrong-owner", expected={"error": "not_found_or_denied", "reason": "install_owner"}, positive=False)

    reuse_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 reuse")
    command_cell(world, "CMD-INSTALL-REUSE-INSTALLED", "command_install", reuse_payload(reuse_install.payload),
                 "m7/command/reuse-installed", expected={"disposition": "committed"})
    command_cell(world, "CMD-INSTALL-REUSE-DIGEST-DRIFT", "command_install", reuse_payload(reuse_install.payload, digest="b" * 64),
                 "m7/command/reuse-digest", expected={"error": "install_identity_conflict", "reason": "install_reuse_digest"}, positive=False)
    pending_install = fx.install_owned(world.runtime_handle.connection, chain.bootstrap, owner, label="m7 reuse pending")
    fx.dispose(world.runtime_handle.connection, pending_install.payload["install_id"], label="m7 reuse pending dispose")
    command_cell(world, "CMD-INSTALL-REUSE-PENDING", "command_install", reuse_payload(pending_install.payload),
                 "m7/command/reuse-pending", expected={"error": "install_not_ready", "reason": "install_reuse_state"}, positive=False)
    disposed_install = fx.install_owned(world.runtime_handle.connection, chain.bootstrap, owner, label="m7 reuse disposed")
    fx.dispose(world.runtime_handle.connection, disposed_install.payload["install_id"], label="m7 reuse disposed init")
    drive_dispose_to_terminal(world, disposed_install.payload["install_id"], "m7 reuse disposed")
    command_cell(world, "CMD-INSTALL-REUSE-DISPOSED", "command_install", reuse_payload(disposed_install.payload),
                 "m7/command/reuse-disposed", expected={"error": "install_not_ready", "reason": "install_reuse_state"}, positive=False)
    child_owner_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 child owner")
    child_owner = fx.activate(chain.login_connection, chain.bootstrap, child_owner_install.payload["fiber_id"], label="m7 child owner").owner
    owner_drift_install = fx.install_owned(chain.login_connection, chain.bootstrap, child_owner, label="m7 owner drift")
    fx.enter_closing(chain.login_connection, chain.bootstrap, child_owner.fiber_id, label="m7 owner drift closing")
    command_cell(world, "CMD-INSTALL-REUSE-OWNER-DRIFT", "command_install", reuse_payload(owner_drift_install.payload),
                 "m7/command/reuse-owner-drift", expected={"error": "owner_closing", "reason": "install_reuse_owner"}, positive=False)

    on_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 on")
    on_key = "m7/command/on-inactive"
    command_cell(world, "CMD-RECONCILE-ON-INACTIVE", "command_reconcile", reconcile_payload(on_install.payload["fiber_id"], "on", 0),
                 on_key, expected={"disposition": "committed"})
    command_cell(world, "CMD-RECONCILE-ON-ACTIVATING", "command_reconcile",
                 reconcile_payload(on_install.payload["fiber_id"], "on", 1), "m7/command/on-activating", role="runtime",
                 expected={"disposition": "committed"}, changed={"effects", "requests"})
    on_result = command_result_replay(chain.login_connection, chain.bootstrap, "command_reconcile",
                                      reconcile_payload(on_install.payload["fiber_id"], "on", 0), on_key, "m7 on replay")
    chain.login_connection.rollback()
    drive_continuations(chain.login_connection, chain.bootstrap, on_result, "m7 finish on")
    command_cell(world, "CMD-RECONCILE-ON-ACTIVE", "command_reconcile",
                 reconcile_payload(on_install.payload["fiber_id"], "on", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"])),
                 "m7/command/on-active", role="runtime", expected={"disposition": "committed"},
                 changed={"effects", "requests"})
    off_key = "m7/command/off-active"
    command_cell(world, "CMD-RECONCILE-OFF-ACTIVE", "command_reconcile",
                 reconcile_payload(on_install.payload["fiber_id"], "off", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"])),
                 off_key, expected={"disposition": "committed"})
    off_result = command_result_replay(chain.login_connection, chain.bootstrap, "command_reconcile",
                                       reconcile_payload(on_install.payload["fiber_id"], "off", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"]) - 1),
                                       off_key, "m7 off replay")
    chain.login_connection.rollback()
    off_cont = fx.advance_child(off_result, chain.login_connection, chain.bootstrap)
    chain.login_connection.rollback()
    fx.apply_child(chain.login_connection, off_cont, label="m7 off child")
    command_cell(world, "CMD-RECONCILE-OFF-CLOSING", "command_reconcile",
                 reconcile_payload(on_install.payload["fiber_id"], "off", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"])),
                 "m7/command/off-closing", role="runtime", expected={"disposition": "committed"},
                 changed={"effects", "requests"})
    closing_result = command_result_replay(chain.login_connection, chain.bootstrap, "command_reconcile",
                                           reconcile_payload(on_install.payload["fiber_id"], "off", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"])),
                                           "m7/command/off-closing", "m7 off closing replay")
    chain.login_connection.rollback()
    drive_continuations(chain.login_connection, chain.bootstrap, closing_result, "m7 close")
    command_cell(world, "CMD-RECONCILE-OFF-CLOSED", "command_reconcile",
                 reconcile_payload(on_install.payload["fiber_id"], "off", fx._fiber_control_seq(chain.bootstrap, on_install.payload["fiber_id"])),
                 "m7/command/off-closed", role="runtime", expected={"disposition": "committed"},
                 changed={"effects", "requests"})

    retry_fiber = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 retry failed").payload["fiber_id"]
    failure = {"v": 1, "control_seq": 0, "episode_id": None, "phase": "p3", "code": "provider_unavailable",
               "reason": "m7_fixture", "key": None}
    mutate_bootstrap(chain.bootstrap, [("UPDATE v29_cordis.fibers SET want_on=true,failure=%s::jsonb WHERE fiber_id=%s::uuid",
                                         (json.dumps(failure), retry_fiber))])
    command_cell(world, "CMD-RECONCILE-RETRY-CURRENT-FAILED", "command_reconcile", reconcile_payload(retry_fiber, "retry", 0),
                 "m7/command/retry-failed", expected={"disposition": "committed"})
    retry_other = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 retry other").payload["fiber_id"]
    command_cell(world, "CMD-RECONCILE-RETRY-OTHER", "command_reconcile", reconcile_payload(retry_other, "retry", 0),
                 "m7/command/retry-other", role="runtime", expected={"error": "stale_generation", "reason": "retry_generation"}, positive=False)

    provider = fx.install_owned(chain.login_connection, chain.bootstrap, owner, provides=["svc.ensure"], label="m7 ensure provider")
    fx.activate(chain.login_connection, chain.bootstrap, provider.payload["fiber_id"], label="m7 ensure provider")
    ensure_consumer = fx.install_owned(chain.login_connection, chain.bootstrap, owner, requires=["svc.ensure"], label="m7 ensure consumer")
    fx.activate(chain.login_connection, chain.bootstrap, ensure_consumer.payload["fiber_id"], label="m7 ensure consumer")
    fx.enter_closing(chain.login_connection, chain.bootstrap, provider.payload["fiber_id"], label="m7 ensure provider close")
    command_cell(world, "CMD-RECONCILE-ENSURE-HAS-WORK", "command_reconcile",
                 reconcile_payload(ensure_consumer.payload["fiber_id"], "ensure", fx._fiber_control_seq(chain.bootstrap, ensure_consumer.payload["fiber_id"])),
                 "m7/command/ensure-work", expected={"disposition": "committed"},
                 changed={"effects", "requests"})
    command_cell(world, "CMD-RECONCILE-ENSURE-NO-WORK", "command_reconcile",
                 reconcile_payload(root["fiber_id"], "ensure", fx._fiber_control_seq(chain.bootstrap, root["fiber_id"])),
                 "m7/command/ensure-no-work", role="runtime", expected={"error": "stale_generation", "reason": "ensure_no_work"}, positive=False)
    command_cell(world, "CMD-RECONCILE-ENSURE-STALE", "command_reconcile", reconcile_payload(root["fiber_id"], "ensure", 999),
                 "m7/command/ensure-stale", role="runtime", expected={"error": "stale_generation", "reason": "reconcile_generation"}, positive=False)

    dispose_install = fx.install_owned(world.runtime_handle.connection, chain.bootstrap, owner, label="m7 dispose")
    command_cell(world, "CMD-DISPOSE-INSTALLED", "command_dispose", {"install_id": dispose_install.payload["install_id"]},
                 "m7/command/dispose-installed", role="runtime", expected={"disposition": "committed"})
    command_cell(world, "CMD-DISPOSE-PENDING", "command_dispose", {"install_id": dispose_install.payload["install_id"]},
                 "m7/command/dispose-pending", role="runtime", expected={"disposition": "committed"},
                 changed={"fibers", "effects", "events", "event_allocator", "requests"})
    command_cell(world, "CMD-DISPOSE-DISPOSED", "command_dispose", {"install_id": disposed_install.payload["install_id"]},
                 "m7/command/dispose-disposed", role="runtime",
                 expected={"error": "already_terminal", "reason": "dispose_terminal"}, positive=False)

    pin_provider = fx.install_owned(world.runtime_handle.connection, chain.bootstrap, owner, provides=["svc.dispose-pin"], label="m7 pin provider")
    fx.activate(world.runtime_handle.connection, chain.bootstrap, pin_provider.payload["fiber_id"], label="m7 pin provider")
    pin_consumer = fx.install_owned(world.runtime_handle.connection, chain.bootstrap, owner, requires=["svc.dispose-pin"], label="m7 pin consumer")
    fx.activate(world.runtime_handle.connection, chain.bootstrap, pin_consumer.payload["fiber_id"], label="m7 pin consumer")
    fx.dispose(world.runtime_handle.connection, pin_provider.payload["install_id"], label="m7 pin dispose")
    scanner, driver, sl, ol = dispose_driver(world)
    try:
        deferred = None
        for _ in range(16):
            candidate = scanner_candidate(scanner, pin_provider.payload["install_id"])
            before = fx.snapshot(chain.bootstrap)
            result = driver.step(candidate)
            after = fx.snapshot(chain.bootstrap)
            if result.outcome == "deferred":
                check_live(after == before and result.response and result.response.get("disposition") == "deferred",
                           "CMD-DISPOSE-PIN-BARRIER: SQL deferred zero-write")
                deferred = result
                break
        check_live(deferred is not None, "CMD-DISPOSE-PIN-BARRIER: reached pin deferral")
        mark_lane("CMD-DISPOSE-PIN-BARRIER")
    finally:
        sl.connection.close(); ol.connection.close()

    host = lifecycle_gate.host_fixture(chain, world.runtime_handle.connection, owner, "parallel", "m7-effect", listeners=1)
    fx.dispose(world.runtime_handle.connection, host["install"].payload["install_id"], label="m7 effect dispose")
    scanner, driver, sl, ol = dispose_driver(world)
    try:
        candidate = scanner_candidate(scanner, host["install"].payload["install_id"])
        before = fx.snapshot(chain.bootstrap)
        result = driver.step(candidate)
        check_live(result.outcome == "deferred" and result.response and result.response.get("disposition") == "deferred",
                   "CMD-DISPOSE-EFFECT-BARRIER: ready listener effect defers")
        check_live(fx.snapshot(chain.bootstrap) == before, "CMD-DISPOSE-EFFECT-BARRIER: zero-write")
        mark_lane("CMD-DISPOSE-EFFECT-BARRIER")
    finally:
        sl.connection.close(); ol.connection.close()

    inverse_install, inverse_owner = inverse_gate._install_active(chain, owner, provides=["svc.dispose-debt"], label="m7 inverse")
    inverse_gate._insert_contribution(chain.bootstrap, inverse_install.payload["fiber_id"], inverse_owner.episode_id,
                                      20, "service", {"op": "unknown", "debt": {"reason": "m7-dispose"}},
                                      realm="root", key="svc.dispose-debt-unknown")
    fx.enter_closing(world.runtime_handle.connection, chain.bootstrap, inverse_install.payload["fiber_id"], label="m7 inverse close")
    fx.dispose(world.runtime_handle.connection, inverse_install.payload["install_id"], label="m7 debt dispose")
    scanner, driver, sl, ol = dispose_driver(world)
    try:
        candidate = scanner_candidate(scanner, inverse_install.payload["install_id"])
        before = fx.snapshot(chain.bootstrap)
        result = driver.step(candidate)
        check_live(result.outcome == "deferred" and result.response and result.response.get("error", {}).get("code") == "blocked_unknown",
                   "CMD-DISPOSE-DEBT-BARRIER: blocked_unknown")
        check_live(fx.snapshot(chain.bootstrap) == before, "CMD-DISPOSE-DEBT-BARRIER: zero-write")
        mark_lane("CMD-DISPOSE-DEBT-BARRIER")
    finally:
        sl.connection.close(); ol.connection.close()

    advance_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 advance")
    first = fx.reconcile(chain.login_connection, advance_install.payload["fiber_id"], "on", 0, label="m7 advance on")
    continuation = fx.advance_child(first, chain.login_connection, chain.bootstrap)
    chain.login_connection.rollback()
    command_cell(world, "CMD-ADVANCE-READY", "command_reconcile", continuation.payload, continuation.request_key,
                 expected={"disposition": "committed"})
    before = fx.snapshot(chain.bootstrap)
    raw, response = execute(world.loader, "command_reconcile", continuation.payload, continuation.request_key)
    check_live(raw == continuation_raw(world, continuation) and response.get("disposition") == "committed",
               "CMD-ADVANCE-CONSUMED: stored committed bytes")
    check_live(fx.snapshot(chain.bootstrap) == before, "CMD-ADVANCE-CONSUMED: zero-write")
    mark_lane("CMD-ADVANCE-CONSUMED")
    command_cell(world, "CMD-ADVANCE-FOREIGN", "command_reconcile", continuation.payload, continuation.request_key,
                 role="runtime", expected={"error": "not_found_or_denied", "reason": "continuation_absent"}, positive=False)
    before = fx.snapshot(chain.bootstrap)
    _raw, response = direct_advance(world.runtime_handle.connection, continuation.effect_id, continuation.envelope)
    check_live(response.get("error", {}).get("code") == "effect_id_conflict" and fx.snapshot(chain.bootstrap) == before,
               "CMD-ADVANCE-FOREIGN-EFFECT-ID")
    mark_lane("CMD-ADVANCE-FOREIGN-EFFECT-ID")

    stale_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 stale")
    stale_first = fx.reconcile(chain.login_connection, stale_install.payload["fiber_id"], "on", 0, label="m7 stale on")
    stale_cont = fx.advance_child(stale_first, chain.login_connection, chain.bootstrap)
    chain.login_connection.rollback()
    mutate_bootstrap(chain.bootstrap, [("UPDATE v29_cordis.fibers SET control_seq=control_seq+1 WHERE fiber_id=%s::uuid",
                                         (stale_install.payload["fiber_id"],))])
    command_cell(world, "CMD-ADVANCE-STALE", "command_reconcile", stale_cont.payload, stale_cont.request_key,
                 expected={"disposition": "committed"}, changed={"effects", "requests"})

    forged_install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, label="m7 forged")
    forged_first = fx.reconcile(chain.login_connection, forged_install.payload["fiber_id"], "on", 0, label="m7 forged on")
    forged_cont = fx.advance_child(forged_first, chain.login_connection, chain.bootstrap)
    chain.login_connection.rollback()
    command_cell(world, "CMD-ADVANCE-FORGED-PAYLOAD", "command_reconcile",
                 dict(forged_cont.payload, expected_control_seq=99), forged_cont.request_key,
                 expected={"error": "effect_id_conflict", "reason": "continuation_identity"}, positive=False)
    command_cell(world, "CMD-ADVANCE-FORGED-KEY", "command_reconcile",
                 reconcile_payload(forged_install.payload["fiber_id"], "advance", 1), f"cordis/reconcile/{uuid.uuid4()}/0",
                 expected={"error": "not_found_or_denied", "reason": "continuation_absent"}, positive=False)
    before = fx.snapshot(chain.bootstrap)
    _raw, response = direct_advance(chain.login_connection, uuid.uuid4(), forged_cont.envelope)
    check_live(response.get("error", {}).get("code") == "effect_id_conflict" and fx.snapshot(chain.bootstrap) == before,
               "CMD-ADVANCE-BAD-EFFECT-ID")
    mark_lane("CMD-ADVANCE-BAD-EFFECT-ID")


def continuation_raw(world: World, continuation: fx.Continuation) -> bytes:
    """Return the exact stored bytes for an already-consumed continuation."""
    receipt = one(world.chain.bootstrap, "SELECT response_envelope FROM v29_cordis.requests WHERE effect_id=%s::uuid",
                  (continuation.effect_id,))
    return canonical_json_bytes(receipt["response_envelope"])


# ------------------------------ live coeffect matrix ------------------------------

AXIS_CONFIG = {
    "path": ({"capability": "cap", "path": "allowed/path"},
             {"v": 1, "op": "equals", "path": ["path"], "value": "allowed/path"}, {"path": "outside"}),
    "capability": ({"capability": "cap", "path": "allowed/path"},
                   {"v": 1, "op": "equals", "path": ["capability"], "value": "cap"}, {"capability": "forged"}),
    "budget": ({"capability": "cap", "budget": {"max_units": 3}},
               {"v": 1, "op": "equals", "path": ["budget", "max_units"], "value": 3}, {"budget": {"max_units": 4}}),
}


def partial_consumer(world: World, owner: fx.OwnerRef, axis: str, label: str) -> tuple[fx.CommandResult, fx.CommandResult, fx.Continuation, dict[str, Any]]:
    descriptor, policy, _patch = AXIS_CONFIG[axis]
    key = f"coeffect.{axis}.{uuid.uuid4().hex[:8]}"
    provider = fx.install_owned(world.chain.login_connection, world.chain.bootstrap, owner,
                                provides=[{"key": key, "descriptor": copy.deepcopy(descriptor), "contract_version": "1"}],
                                label=label + " provider")
    fx.activate(world.chain.login_connection, world.chain.bootstrap, provider.payload["fiber_id"], label=label + " provider")
    consumer = fx.install_owned(world.chain.login_connection, world.chain.bootstrap, owner, requires=[key],
                                check={key: policy}, label=label + " consumer")
    first = fx.reconcile(world.chain.login_connection, consumer.payload["fiber_id"], "on", 0, label=label + " on")
    begin_cont = fx.advance_child(first, world.chain.login_connection, world.chain.bootstrap)
    begin = fx.apply_child(world.chain.login_connection, begin_cont, label=label + " begin")
    pending = fx.advance_child(begin, world.chain.login_connection, world.chain.bootstrap)
    world.chain.login_connection.rollback()
    pin = one(world.chain.bootstrap, "SELECT * FROM v29_cordis.pins WHERE consumer_fiber_id=%s::uuid AND key=%s",
              (consumer.payload["fiber_id"], key))
    return provider, consumer, pending, pin


def assert_pin_identity(world: World, pin: dict[str, Any], label: str) -> None:
    current = one(world.chain.bootstrap, "SELECT * FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin["pin_id"],))
    check_live(current == pin, f"{label}: frozen pin row is byte-identical")
    service = one(world.chain.bootstrap, "SELECT * FROM v29_cordis.contributions WHERE contribution_id=%s::uuid", (pin["contribution_id"],))
    check_live(pin["provider_fiber_id"] == service["fiber_id"] and pin["provider_episode_id"] == service["episode_id"],
               f"{label}: provider fiber/episode frozen")
    check_live(pin["contract_digest"] == service["contract_digest"] and pin["frozen_descriptor"] == service["descriptor"],
               f"{label}: contract/descriptor frozen")
    epoch = scalar(world.chain.bootstrap, "SELECT epoch FROM v29_cordis.episodes WHERE episode_id=%s::uuid", (service["episode_id"],))
    check_live(int(pin["provider_epoch"]) == int(epoch), f"{label}: provider epoch frozen")


def run_coeffect_live(world: World) -> None:
    owner = fx.active_owner(world.chain.bootstrap, one(world.chain.bootstrap,
        "SELECT fiber_id::text AS fiber_id FROM v29_cordis.fibers WHERE owner_fiber_id IS NULL")["fiber_id"])
    for axis in COEFFECT_AXES:
        descriptor, policy, patch = AXIS_CONFIG[axis]
        provider, consumer, pending, pin = partial_consumer(world, owner, axis, f"coeffect {axis} original")
        before = fx.snapshot(world.chain.bootstrap)
        _raw, response = execute(world.loader, "command_reconcile", pending.payload, pending.request_key)
        check_live(response.get("disposition") == "committed", f"CO-{axis.upper()}-ORIGINAL: committed")
        assert_changed(before, fx.snapshot(world.chain.bootstrap),
                       {"episodes", "effects", "events", "event_allocator", "requests"},
                       f"CO-{axis.upper()}-ORIGINAL")
        assert_pin_identity(world, pin, f"CO-{axis.upper()}-ORIGINAL")
        if axis == "budget":
            frozen_ok = scalar(world.chain.bootstrap, "SELECT v29_cordis.check_policy_ok(%s::jsonb,%s::jsonb)",
                               (json.dumps(policy), json.dumps(pin["frozen_descriptor"])))
            changed_desc = copy.deepcopy(pin["frozen_descriptor"]); changed_desc["budget"]["max_units"] = 4
            changed_ok = scalar(world.chain.bootstrap, "SELECT v29_cordis.check_policy_ok(%s::jsonb,%s::jsonb)",
                                (json.dumps(policy), json.dumps(changed_desc)))
            check_live(frozen_ok is True and changed_ok is False, "CO-BUDGET-ORIGINAL: frozen budget policy is consumed")
        mark_lane(f"CO-{axis.upper()}-ORIGINAL")

        provider, consumer, pending, pin = partial_consumer(world, owner, axis, f"coeffect {axis} withdraw")
        fx.enter_closing(world.chain.login_connection, world.chain.bootstrap, provider.payload["fiber_id"],
                         label=f"coeffect {axis} withdraw")
        key = pin["key"]
        replacement = fx.install_owned(world.chain.login_connection, world.chain.bootstrap, owner,
                                       provides=[{"key": key, "descriptor": copy.deepcopy(descriptor), "contract_version": "1"}],
                                       label=f"coeffect {axis} replacement")
        before = fx.snapshot(world.chain.bootstrap)
        replacement_on = fx.reconcile(world.chain.login_connection, replacement.payload["fiber_id"], "on", 0,
                                      label=f"coeffect {axis} replacement on")
        check_live(replacement_on.response.get("disposition") == "committed",
                   f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT: replacement follows real SQL admission")
        drive_continuations(world.chain.login_connection, world.chain.bootstrap, replacement_on,
                            f"coeffect {axis} replacement")
        assert_pin_identity(world, pin, f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT")
        check_live(scalar(world.chain.bootstrap, "SELECT count(*) FROM v29_cordis.pins WHERE consumer_fiber_id=%s::uuid AND key=%s",
                          (consumer.payload["fiber_id"], key)) == 1,
                   f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT: old consumer keeps exactly one pin")
        before = fx.snapshot(world.chain.bootstrap)
        _raw, response = execute(world.loader, "command_reconcile", pending.payload, pending.request_key)
        check_live(response.get("disposition") == "committed", f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT: controlled divert")
        check_live(snapshot_diff(before, fx.snapshot(world.chain.bootstrap)) ==
                   {"episodes", "fibers", "effects", "events", "event_allocator", "requests"},
                   f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT: exact delta closure")
        assert_pin_identity(world, pin, f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT after claim")
        mark_lane(f"CO-{axis.upper()}-WITHDRAW-REPLACEMENT")

        provider, consumer, pending, pin = partial_consumer(world, owner, axis, f"coeffect {axis} tamper")
        mutate_bootstrap(world.chain.bootstrap, [
            ("UPDATE v29_cordis.contributions SET descriptor=descriptor||%s::jsonb WHERE contribution_id=%s::uuid",
             (json.dumps(patch), pin["contribution_id"]))])
        before = fx.snapshot(world.chain.bootstrap)
        try:
            execute(world.loader, "command_reconcile", pending.payload, pending.request_key)
        except PortError as exc:
            check_live(exc.code == "invalid_reply", f"CO-{axis.upper()}-TAMPER-OOB: port fail-closed code")
        else:
            check_live(False, f"CO-{axis.upper()}-TAMPER-OOB: port accepted tampered pin")
        check_live(fx.snapshot(world.chain.bootstrap) == before, f"CO-{axis.upper()}-TAMPER-OOB: port zero-write")
        raw, sql_response = direct_advance(world.chain.login_connection, pending.effect_id, pending.envelope)
        check_live(sql_response.get("error", {}).get("code") == "receipt_conflict"
                   and sql_response["error"].get("detail", {}).get("reason") == "pin_drift"
                   and sql_response["error"].get("detail", {}).get("key") == pin["key"],
                   f"CO-{axis.upper()}-TAMPER-OOB: SQL canonical pin_drift with key")
        check_live(fx.snapshot(world.chain.bootstrap) == before, f"CO-{axis.upper()}-TAMPER-OOB: SQL zero-write")
        mark_lane(f"CO-{axis.upper()}-TAMPER-OOB", incomplete=(
            "SqlCommandPort.validate_command_response rejects SQL receipt_conflict detail "
            "{reason:pin_drift,key:<service-key>} as invalid_reply; SQL path is correct and zero-write, "
            "but the public Command error union cannot carry this branch"))
        check_live(one(world.chain.bootstrap, "SELECT * FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin["pin_id"],)) == pin,
                   f"CO-{axis.upper()}-TAMPER-OOB: frozen pin row remains byte-identical")

        provider, consumer, pending, pin = partial_consumer(world, owner, axis, f"coeffect {axis} replay")
        raw, response = execute(world.loader, "command_reconcile", pending.payload, pending.request_key)
        before = fx.snapshot(world.chain.bootstrap)
        replay_raw, replay = execute(world.loader, "command_reconcile", pending.payload, pending.request_key)
        check_live(replay_raw == raw and replay == response, f"CO-{axis.upper()}-EXACT-REPLAY: stored bytes")
        check_live(fx.snapshot(world.chain.bootstrap) == before, f"CO-{axis.upper()}-EXACT-REPLAY: zero-write")
        assert_pin_identity(world, pin, f"CO-{axis.upper()}-EXACT-REPLAY")
        mark_lane(f"CO-{axis.upper()}-EXACT-REPLAY")


# ------------------------------ live bypass matrix ------------------------------

def role_connection(world: World, role: str) -> tuple[Any, str | None]:
    if role == "loader":
        return world.chain.login_connection, None
    if role == "runtime":
        return world.runtime_handle.connection, None
    if role == "operator":
        return world.operator_handle.connection, None
    if role == "readonly":
        return world.readonly_handle.connection, None
    if role in {"no_group", "multi_group"}:
        return world.chain.cluster.connect(login=world.synthetic_logins[role]), None
    internal_roles = {
        "cordis_executor": "v29_cordis_executor",
        "migration_admin": "v29_migration_admin",
        "exec_owner": "v29_exec_owner",
        "obligation_service": "v29_obligation_service",
    }
    return world.chain.bootstrap, internal_roles.get(role)


def expected_direct_acl(role: str, relation: str, entry: str) -> bool:
    if role in {"loader", "runtime", "operator", "readonly", "no_group", "multi_group", "migration_admin"}:
        return False
    if role == "cordis_executor":
        return relation.startswith("v29_cordis.")
    if role == "exec_owner":
        return relation.startswith("v29_exec.")
    if role == "obligation_service":
        return entry in {"direct_insert", "direct_update"} and relation in {
            "v29_exec.compensation_attempts", "v29_exec.external_obligations", "v29_exec.obligation_reconciler_leases"}
    raise AssertionError(role)


def set_session_role(conn: Any, role: str | None) -> None:
    """Set/reset a fixture role without transaction rollback undoing it."""
    conn.rollback()
    previous = conn.autocommit
    conn.autocommit = True
    try:
        with conn.cursor() as cursor:
            cursor.execute("RESET ROLE" if role is None else f'SET ROLE "{role}"')
    finally:
        conn.autocommit = previous


def run_bypass_live(world: World) -> None:
    chain = world.chain
    observer = fx.open_login(chain.cluster, "v29_readonly")
    try:
        relations = fx._read_dicts(chain.bootstrap,
            "SELECT n.nspname::text||'.'||c.relname::text AS relation FROM pg_class c "
            "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('v29_cordis','v29_exec') "
            "AND c.relkind IN ('r','p','v','m') ORDER BY 1")
        check_live([row["relation"] for row in relations] == MANIFEST["relations"], "live relation inventory equals manifest")
        check_live(scalar(chain.bootstrap, "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                         "WHERE n.nspname='v29_cordis' AND p.proname='advance_v2'") == 0,
                   "advance_v2 is absent from live g2 catalog")
        for role in BYPASS_ROLES:
            conn, set_role = role_connection(world, role)
            owned_conn = role in {"no_group", "multi_group"}
            try:
                if set_role:
                    set_session_role(conn, set_role)
                for relation in MANIFEST["relations"]:
                    schema, table = relation.split(".", 1)
                    qtable = f'"{schema}"."{table}"'
                    column = scalar(observer.connection,
                        "SELECT a.attname::text AS attname FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
                        "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relname=%s "
                        "AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum LIMIT 1", (schema, table))
                    qcolumn = f'"{column}"'
                    statements = {
                        "direct_insert": f"INSERT INTO {qtable} DEFAULT VALUES",
                        "direct_update": f"UPDATE {qtable} SET {qcolumn}={qcolumn} WHERE false",
                        "direct_delete": f"DELETE FROM {qtable} WHERE false",
                        "direct_truncate": f"TRUNCATE TABLE {qtable}",
                    }
                    for entry, statement in statements.items():
                        cell = BYPASS_CELLS[f"BY-{role.upper()}-{relation.replace('.', '-').upper()}-{entry.upper()}"]
                        acl = scalar(observer.connection,
                            f"SELECT has_table_privilege(%s,'{relation}','{entry.split('_')[1].upper()}')", (set_role or conn.info.user,))
                        check_live(acl is cell["acl"] is expected_direct_acl(role, relation, entry),
                                   f"{cell['id']}: live ACL {acl}")
                        before = fx.snapshot(observer.connection)
                        try:
                            with conn.cursor() as cursor:
                                cursor.execute(statement)
                        except Exception as exc:
                            code = sqlstate(exc)
                            if acl:
                                check_live(code != "42501" and code in {None, "23502", "23503", "23505", "23514", "22023", "55000", "0A000", "P0001"},
                                           f"{cell['id']}: permitted ACL reached constraint/trigger, got {code}")
                            else:
                                check_live(code == "42501", f"{cell['id']}: denied ACL SQLSTATE {code}")
                        else:
                            check_live(acl, f"{cell['id']}: statement succeeded without ACL")
                        conn.rollback()
                        check_live(fx.snapshot(observer.connection) == before, f"{cell['id']}: direct DML zero-write")
                        mark_lane(cell["id"])
                # One live authority probe per non-direct entry; relation cells are classified by the SQL closure above.
                for entry in BYPASS_ENTRIES[4:]:
                    cells = [BYPASS_CELLS[f"BY-{role.upper()}-{relation.replace('.', '-').upper()}-{entry.upper()}"]
                             for relation in MANIFEST["relations"]]
                    probe_entry(world, conn, set_role, role, entry, observer.connection)
                    for cell in cells:
                        mark_lane(cell["id"])
            finally:
                if set_role:
                    set_session_role(conn, None)
                if owned_conn:
                    conn.close()
    finally:
        observer.connection.close()


def probe_entry(world: World, conn: Any, set_role: str | None, role: str, entry: str, observer: Any) -> None:
    chain = world.chain
    subject = set_role or conn.info.user
    before = fx.snapshot(observer)
    if entry == "trigger_private_helper":
        acl = scalar(observer, "SELECT has_function_privilege(%s,'v29_cordis.guard_immutable()','EXECUTE')", (subject,))
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.guard_immutable()")
        except Exception as exc:
            if acl:
                check_live(sqlstate(exc) in {"0A000", "55000"}, f"{role}: trigger-only helper SQLSTATE {sqlstate(exc)}")
            else:
                check_live(sqlstate(exc) == "42501", f"{role}: private helper ACL SQLSTATE {sqlstate(exc)}")
        else:
            check_live(False, f"{role}: trigger helper executed outside trigger")
        conn.rollback()
    elif entry == "advance":
        acl = scalar(observer, "SELECT has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE')", (subject,))
        check_live(acl is (role in {"loader", "runtime", "multi_group", "cordis_executor"}), f"{role}: advance ACL")
    elif entry == "advance_v2":
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.advance_v2(%s::uuid,%s::bytea)", (str(uuid.uuid4()), b"{}"))
        except Exception as exc:
            check_live(sqlstate(exc) in {"42883", "42501"}, f"{role}: absent advance_v2 SQLSTATE {sqlstate(exc)}")
        else:
            check_live(False, f"{role}: advance_v2 unexpectedly exists")
        conn.rollback()
    elif entry == "legacy_stub":
        for name in LEGACY_STUBS:
            acl = scalar(observer, f"SELECT has_function_privilege(%s,'v29_cordis.{name}(bytea)','EXECUTE')", (subject,))
            try:
                with conn.cursor() as cursor:
                    cursor.execute(f"SELECT v29_cordis.{name}(''::bytea)")
            except Exception as exc:
                if acl:
                    check_live(sqlstate(exc) in {"P0001", "0A000", "55000", "22023", "22P02", "42601"},
                               f"{role}: {name} fail-closed SQLSTATE {sqlstate(exc)}")
                else:
                    check_live(sqlstate(exc) == "42501", f"{role}: {name} ACL SQLSTATE {sqlstate(exc)}")
            else:
                check_live(False, f"{role}: legacy stub {name} unexpectedly succeeded")
            conn.rollback()
    elif entry == "debt_resolve":
        acl = scalar(observer, "SELECT has_function_privilege(%s,'v29_cordis.debt_resolve(bytea)','EXECUTE')", (subject,))
        check_live(acl is (role in {"operator", "cordis_executor"}), f"{role}: debt_resolve ACL")
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.debt_resolve(''::bytea)")
        except Exception as exc:
            if acl:
                check_live(sqlstate(exc) in {"22023", "22P02", "0A000"}, f"{role}: debt_resolve malformed SQLSTATE {sqlstate(exc)}")
            else:
                check_live(sqlstate(exc) == "42501", f"{role}: debt_resolve ACL SQLSTATE {sqlstate(exc)}")
        conn.rollback()
    elif entry == "g4_session_barrier":
        # The g2 chain contains only the frozen G1 session compatibility stubs;
        # the real G4 session/barrier writer is installed by the g4 profile.
        acl = scalar(observer, "SELECT has_function_privilege(%s,'v29_cordis.session_start(bytea)','EXECUTE')", (subject,))
        check_live(acl is (role in {"runtime", "multi_group", "cordis_executor"}), f"{role}: g2 session-stub ACL")
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.session_start(''::bytea)")
        except Exception as exc:
            if acl:
                check_live(sqlstate(exc) == "P0001", f"{role}: g2 session stub fail-closed SQLSTATE {sqlstate(exc)}")
            else:
                check_live(sqlstate(exc) == "42501", f"{role}: g2 session stub ACL SQLSTATE {sqlstate(exc)}")
        else:
            check_live(False, f"{role}: g2 session stub unexpectedly succeeded")
        conn.rollback()
        check_live(scalar(observer, "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                         "WHERE n.nspname='v29_cordis' AND p.proname='barrier_stage'") == 0,
                   f"{role}: real G4 barrier_stage is absent from g2")
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.barrier_stage(%s::uuid,'drain')", (str(uuid.uuid4()),))
        except Exception as exc:
            check_live(sqlstate(exc) in {"42883", "42501"}, f"{role}: absent G4 barrier SQLSTATE {sqlstate(exc)}")
        else:
            check_live(False, f"{role}: G4 barrier unexpectedly exists in g2")
        conn.rollback()
    elif entry == "loader_management_ddl":
        create = scalar(observer, "SELECT has_schema_privilege(%s,'v29_cordis','CREATE')", (subject,))
        check_live(create is (role in {"cordis_executor", "migration_admin"}), f"{role}: schema CREATE ACL")
        if create:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("CREATE TABLE v29_cordis.m7_internal_ddl_probe(id integer)")
            except Exception as exc:
                check_live(False, f"{role}: internal DDL ACL did not permit CREATE: {sqlstate(exc)}")
            conn.rollback()
        else:
            try:
                with conn.cursor() as cursor:
                    cursor.execute("CREATE TABLE v29_cordis.m7_forbidden_probe(id integer)")
            except Exception as exc:
                check_live(sqlstate(exc) == "42501", f"{role}: DDL SQLSTATE {sqlstate(exc)}")
            else:
                check_live(False, f"{role}: unauthorized DDL succeeded")
    conn.rollback()
    check_live(fx.snapshot(observer) == before, f"{role}/{entry}: authority probe zero-write")


def allocator_live(world: World) -> None:
    chain = world.chain
    owner = fx.active_owner(chain.bootstrap, one(chain.bootstrap,
        "SELECT fiber_id::text AS fiber_id FROM v29_cordis.fibers WHERE owner_fiber_id IS NULL")["fiber_id"])
    before = fx.snapshot(chain.bootstrap)
    result = fx.install_owned(chain.login_connection, chain.bootstrap, owner,
                              identity="m7-allocator-rollback", request_key="m7/allocator/rollback",
                              commit=False, label="m7 allocator rollback")
    check_live(result.response.get("disposition") == "committed", "allocator rollback setup advanced in transaction")
    chain.login_connection.rollback()
    check_live(fx.snapshot(chain.bootstrap) == before, "D-G2-15 rollback restores allocator/events/receipts")
    committed = fx.install_owned(chain.login_connection, chain.bootstrap, owner,
                                 identity="m7-allocator-commit", request_key="m7/allocator/commit",
                                 label="m7 allocator commit")
    check_live(committed.response.get("disposition") == "committed", "D-G2-15 commit path")
    rows = fx._read_dicts(chain.bootstrap,
        "SELECT e.global_seq,a.next_global_seq FROM v29_cordis.events e CROSS JOIN v29_cordis.event_allocator a "
        "WHERE e.effect_id=%s::uuid ORDER BY e.global_seq", (str(committed.effect_id),))
    check_live(len(rows) == 1 and int(rows[0]["global_seq"]) == int(rows[0]["next_global_seq"]) - 1,
               "D-G2-15 committed event uses singleton allocator without gap")
    check_live(scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.event_allocator") == 1,
               "D-G2-15 exactly one singleton allocator row")
    replay_before = fx.snapshot(chain.bootstrap)
    stored_payload = parse_canonical_json(bytes.fromhex(one(chain.bootstrap,
        "SELECT request_canonical_bytes FROM v29_cordis.requests WHERE request_key='m7/allocator/commit'")["request_canonical_bytes"]))
    fx.install_root(chain.login_connection, payload=stored_payload, request_key="m7/allocator/commit", label="m7 allocator exact replay")
    check_live(fx.snapshot(chain.bootstrap) == replay_before, "D-G2-15 exact replay allocates no event/global_seq")


def run_live() -> None:
    with fx.scratch_chain("m7-core-matrices") as chain:
        world = World(chain)
        try:
            check_live(chain.applied == (1, 2, 3, 4, 5, 7), "live profile g2 exact applied chain")
            run_role_grid(world)
            run_command_live(world)
            run_coeffect_live(world)
            run_bypass_live(world)
            allocator_live(world)
            missing = sorted(set(LANE_ORDER) - PASSED_LANES - set(INCOMPLETE_LANES))
            extra = sorted((PASSED_LANES | set(INCOMPLETE_LANES)) - set(LANE_ORDER))
            check_live(not missing and not extra, f"lane closure missing={missing} extra={extra}")
        finally:
            world.close()


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: .venv/bin/python v29/tests/test_g2_core_matrices.py [--live]", file=sys.stderr)
        return 2
    load_manifest()
    static_sql_and_ast()
    static_allocator_and_deviations()
    if live:
        try:
            run_live()
        except BaseException:
            print(f"[failed] g2-core-matrices; static_cases={STATIC_CASES}; live_cases={LIVE_CASES}; live=yes", file=sys.stderr)
            raise
    incomplete = len(INCOMPLETE_LANES)
    if live:
        print(f"[evidence] m7-core-matrices profile=g2 applied=1,2,3,4,5,7 command={len(COMMAND_CELLS)} "
              f"coeffect=12 bypass={len(BYPASS_CELLS)} incomplete={incomplete} static_cases={STATIC_CASES} live_cases={LIVE_CASES}")
        if incomplete:
            print(f"[incomplete] g2-core-matrices; live=yes; lanes={len(PASSED_LANES)}; incomplete={incomplete}; cleanup=pass")
            return 2
        print(f"[passed] g2-core-matrices; live=yes; lanes={len(PASSED_LANES)}; cleanup=pass")
    else:
        print(f"[passed] g2-core-matrices; static_cases={STATIC_CASES}; live_cases=0; live=no; lanes=0; cleanup=not_applicable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
