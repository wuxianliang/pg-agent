#!/usr/bin/env python3
"""M0 kernel-boundary inventory gate.

This is a standalone read-only gate.  It prints the complete machine-readable
inventory as JSON and exits nonzero on any baseline/coverage assertion failure.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.kernel.inventory import build_inventory  # noqa: E402

SQL_ORDER = [
    "00_schema.sql", "10_schema.sql", "20_triggers.sql", "30_advance.sql",
    "40_interpreters.sql", "45_capability.sql", "46_cleanup.sql", "47_verbs.sql",
    "48_loop.sql", "48_session.sql", "49_recovery.sql", "49_host_reads.sql", "50_permissions.sql",
]
ENTRYPOINT_NAMES = [
    "canonical_json", "effect_id_for", "principal_id", "error_v1", "advance",
    "scope_control", "install", "resolve", "poll", "wait_check",
    "recoverable_effects", "command_recover", "start", "cancel", "steer",
    "respond", "fiber_control", "dispose", "host_scopes", "host_runs",
    "host_effects", "host_run_effects", "host_effect", "host_scope_installs",
    "host_install_fibers", "host_run_pins", "host_request", "recoverable_effects",
    "resolve_session", "session_start", "session_cancel", "session_respond",
    "session_steer", "session_import_binding",
]
ROLES = ["v24_admin", "v24_service", "v24_operator"]
HOST_READS = {
    "host_scopes", "host_runs", "host_effects", "host_run_effects", "host_effect",
    "host_scope_installs", "host_install_fibers", "host_run_pins", "host_request",
}
MATRIX_METHODS = [
    "recover", "step", "complete", "observe", "journal_debt_scopes", "rehydrate",
    "close", "wait_check", "start", "poll", "cancel", "steer", "respond",
    "dispose_session", "has_history", "interaction_payload", "recover_start", "replay_page",
]
DUCK_TYPED = {"dispose_session", "has_history", "interaction_payload", "recover_start", "replay_page"}
EXPECTED_BACKEND_CALLS = {
    ('v24/session/driver.py', 248, '_initialize', 'journal_debt_scopes', 'direct'),
    ('v24/session/driver.py', 260, '_initialize', 'close', 'direct'),
    ('v24/session/driver.py', 496, '_observe', 'observe', 'direct'),
    ('v24/session/driver.py', 635, '_roster', 'recover', 'direct'),
    ('v24/session/driver.py', 705, '_finish', 'complete', 'direct'),
    ('v24/session/driver.py', 747, 'tick', 'step', 'direct'),
    ('v24/session/driver.py', 748, 'tick', 'step', 'direct'),
    ('v24/session/driver.py', 802, '_try_quiesce', 'close', 'direct'),
    ('v24/session/service.py', 80, 'build', 'poll', 'direct'),
    ('v24/session/service.py', 90, 'build', 'close', 'direct'),
    ('v24/session/service.py', 190, '_presentation_owner', 'observe', '_backend_call'),
    ('v24/session/service.py', 194, '_presentation_owner', 'interaction_payload', 'direct'),
    ('v24/session/service.py', 210, '_presentation_payload_owner', 'interaction_payload', 'direct'),
    ('v24/session/service.py', 219, 'page', 'replay_page', '_backend_call'),
    ('v24/session/service.py', 256, '_close_session_owner', 'dispose_session', '_backend_call'),
    ('v24/session/service.py', 278, '_projection', 'poll', '_backend_call'),
    ('v24/session/service.py', 393, '_start_owner', 'start', '_backend_call'),
    ('v24/session/service.py', 471, '_recover_start', 'recover_start', '_backend_call_dynamic'),
    ('v24/session/service.py', 548, '_recover_owner', 'recover', '_backend_call'),
    ('v24/session/service.py', 693, '_steer_locked', 'has_history', '_backend_call'),
    ('v24/session/service.py', 712, '_steer_locked', 'start', '_backend_call'),
    ('v24/session/service.py', 776, '_steer_locked', 'steer', '_backend_call'),
    ('v24/session/service.py', 900, '_respond_owner', 'respond', '_backend_call'),
    ('v24/session/service.py', 954, '_wait_page', 'wait_check', '_backend_call'),
    ('v24/session/service.py', 1345, '_cancel_owner', 'cancel', '_backend_call'),
    ('v24/ui/app.py', 745, 'close', 'close', 'direct'),
    ('v24/ui/app.py', 818, '_hub', '*', 'dynamic_ui_dispatch'),
}
EXPECTED_ACTIVE_EVENTS = {
    ('v24/session/service.py', 1303, '_cancel_owner', 'active_run_id', 'assign'),
    ('v24/session/store.py', 285, '_validate_rows', 'active_run_id', 'setdefault'),
    ('v24/session/store.py', 319, '_migrate_v1', 'active_run_id', 'setdefault'),
    ('v24/session/store.py', 431, 'complete_command', 'active_run_id', 'assign'),
    ('v24/session/store.py', 460, 'freeze_command', 'active_run_id', 'assign'),
    ('v24/session/store.py', 504, 'complete_steer_run', 'active_binding', 'assign'),
    ('v24/session/store.py', 505, 'complete_steer_run', 'active_run_id', 'assign'),
    ('v24/session/store.py', 537, '_new_session', 'active_binding', 'initialize'),
    ('v24/session/store.py', 537, '_new_session', 'active_run_id', 'initialize'),
    ('v24/session/store.py', 670, 'complete_start', 'active_binding', 'assign'),
    ('v24/session/store.py', 671, 'complete_start', 'active_run_id', 'assign'),
    ('v24/session/store.py', 720, 'bind', 'active_binding', 'assign'),
    ('v24/session/store.py', 721, 'bind', 'active_run_id', 'assign'),
    ('v24/session/store.py', 736, 'detach', 'active_binding', 'assign'),
    ('v24/session/store.py', 737, 'detach', 'active_run_id', 'assign'),
    ('v24/ui/app.py', 642, 'resume', 'active_binding', 'assign'),
}
EXPECTED_WRITE_METHODS = [
    "_migrate_v1", "append_turn", "begin_command", "begin_start", "bind",
    "complete_command", "complete_start", "complete_steer_active", "complete_steer_run",
    "detach", "freeze_command", "freeze_deferred", "new_conversation", "remove",
]
EXPECTED_STORE_WRITE_CALLS = {
    ('v24/session/driver.py', 788, '_try_quiesce', 'flush'),
    ('v24/session/service.py', 259, '_close_session_owner', 'remove'),
    ('v24/session/service.py', 336, '_deferred', 'freeze_deferred'),
    ('v24/session/service.py', 379, '_start_owner', 'begin_start'),
    ('v24/session/service.py', 417, '_start_owner', 'complete_start'),
    ('v24/session/service.py', 479, '_recover_start', 'complete_start'),
    ('v24/session/service.py', 581, '_freeze_recovery_pending', 'freeze_deferred'),
    ('v24/session/service.py', 583, '_freeze_recovery_pending', 'freeze_command'),
    ('v24/session/service.py', 600, '_reject_command', 'begin_command'),
    ('v24/session/service.py', 617, '_reject_command', 'complete_command'),
    ('v24/session/service.py', 704, '_steer_locked', 'begin_command'),
    ('v24/session/service.py', 733, '_steer_locked', 'freeze_command'),
    ('v24/session/service.py', 748, '_steer_locked', 'complete_steer_run'),
    ('v24/session/service.py', 760, '_steer_locked', 'freeze_command'),
    ('v24/session/service.py', 768, '_steer_locked', 'begin_command'),
    ('v24/session/service.py', 793, '_steer_locked', 'complete_command'),
    ('v24/session/service.py', 803, '_steer_locked', 'freeze_command'),
    ('v24/session/service.py', 827, '_steer_locked', 'complete_steer_active'),
    ('v24/session/service.py', 838, '_steer_locked', 'freeze_command'),
    ('v24/session/service.py', 892, '_respond_owner', 'begin_command'),
    ('v24/session/service.py', 915, '_respond_owner', 'complete_command'),
    ('v24/session/service.py', 929, '_respond_owner', 'complete_command'),
    ('v24/session/service.py', 1290, '_cancel_owner', 'begin_command'),
    ('v24/session/service.py', 1311, '_cancel_owner', 'complete_command'),
    ('v24/session/service.py', 1325, '_cancel_owner', 'complete_command'),
    ('v24/session/service.py', 1338, '_cancel_owner', 'complete_command'),
    ('v24/session/service.py', 1366, '_cancel_owner', 'freeze_command'),
    ('v24/session/service.py', 1383, '_cancel_owner', 'complete_command'),
    ('v24/session/service.py', 1393, '_cancel_owner', 'complete_command'),
    ('v24/ui/app.py', 345, '_reclaim', 'remove'),
    ('v24/ui/app.py', 360, 'new', 'new_conversation'),
    ('v24/ui/app.py', 373, 'new', 'flush'),
    ('v24/ui/app.py', 390, '_turn', 'append_turn'),
    ('v24/ui/app.py', 461, 'command', 'bind'),
    ('v24/ui/app.py', 614, 'resume', 'detach'),
    ('v24/ui/app.py', 643, 'resume', 'flush'),
    ('v24/ui/app.py', 697, 'close_conversation', 'remove'),
    ('v24/ui/app.py', 724, 'close_conversation', 'remove'),
    ('v24/ui/app.py', 734, 'detach', 'detach'),
    ('v24/ui/app.py', 755, 'close', 'flush'),
}
EXPECTED_FROZEN_POSITIONS = {
    ('v24/cordis/dp4/test_closeout.py', 'dp4_sql_audit'),
    ('v24/cordis/dp4/test_closeout.py', 'frozen_gate'),
    ('v24/cordis/dp4/test_closeout.py', 'legacy_acl_execute_inventory'),
    ('v24/cordis/dp4/test_closeout.py', 'sql_hash_map'),
    ('v24/cordis/dp5/test_boundaries.py', 'd_ui_6_head'),
    ('v24/cordis/dp5/test_boundaries.py', 'd_ui_6_readmes'),
    ('v24/cordis/dp5/test_boundaries.py', 'd_ui_6_substitutions'),
    ('v24/cordis/dp5/test_boundaries.py', 'frozen_gate'),
    ('v24/cordis/dp5/test_boundaries.py', 'legacy_acl_execute_inventory'),
    ('v24/cordis/dp5/test_boundaries.py', 'sql_hash_map'),
    ('v24/cordis/dp6/test_boundaries.py', 'd_ui_6_head'),
    ('v24/cordis/dp6/test_boundaries.py', 'd_ui_6_readmes'),
    ('v24/cordis/dp6/test_boundaries.py', 'd_ui_6_substitutions'),
    ('v24/cordis/dp6/test_boundaries.py', 'frozen_gate'),
    ('v24/cordis/dp6/test_boundaries.py', 'legacy_acl_execute_inventory'),
    ('v24/cordis/dp6/test_boundaries.py', 'legacy_catalog_tables'),
    ('v24/cordis/dp6/test_boundaries.py', 'sql_hash_map'),
    ('v24/load.py', 'canonical_order'),
    ('v24/load.py', 'sql_load_order'),
    ('v24/s1/setup_db.py', 'expected_canonical'),
    ('v24/s1/setup_db.py', 'expected_tables'),
    ('v24/s1/setup_db.py', 'legacy_catalog_tables'),
    ('v24/s1/test_ddl.py', 'legacy_catalog_tables'),
    ('v24/s1/test_ddl.py', 'legacy_trigger_inventory'),
    ('v24/s1/test_g1.py', 'legacy_acl_execute_inventory'),
    ('v24/s1/test_g1.py', 'legacy_catalog_tables'),
    ('v24/s9/h_support.py', 'legacy_acl_execute_inventory'),
    ('v24/s9/h_support.py', 'legacy_catalog_tables'),
    ('v24/s9/test_g8.py', 'legacy_acl_execute_inventory'),
    ('v24/s9/test_g8.py', 'legacy_catalog_tables'),
    ('v24/ui/env.py', 'env_expected_tables'),
    ('v24/ui/env.py', 'env_fingerprint'),
    ('v24/ui/env.py', 'env_sql_digests'),
    ('v24/ui/env.py', 'legacy_catalog_tables'),
    ('v24/ui/m4_source_manifest.json', 'source_manifest_include'),
    ('v24/ui/run_m4_checks.py', 'm4_command_count'),
    ('v24/ui/test_m4_checks.py', 'm4_exact_count'),
    ('v24/ui/test_ui_gate.py', 'legacy_catalog_tables'),
    ('v24/s13/test_wiring.py', 'dp4_sql_audit'),
    ('v24/s13/test_wiring.py', 'journal_m4_hash'),
    ('v24/s13/test_wiring.py', 'legacy_acl_execute_inventory'),
}


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def frozen_map(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "FROZEN" for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"missing FROZEN map: {path}")


def key_rows(rows, names):
    return {
        tuple(row[name] for name in names)
        for row in rows
    }


def assert_baseline(inv):
    check(inv["format"] == "v24-kernel-m0-inventory-v1", "inventory format")
    check(re.fullmatch(r"[0-9a-f]{40}", inv["git"]["head"]), "HEAD shape")
    check(type(inv["git"]["dirty"]) is bool, "dirty type")
    check(type(inv["git"]["status_entries"]) is int and inv["git"]["status_entries"] >= 0,
          "status entry count")

    sources = inv["sources"]
    check(sources["canonical_order"] == SQL_ORDER, "canonical SQL order drift")
    check(sources["sql_load_order"] == SQL_ORDER, "load SQL order drift")
    check(sources["canonical_order_equals_load_order"] is True, "canonical/load order mismatch")
    check([row["path"] for row in sources["sql_files"]] == [f"v24/sql/{name}" for name in SQL_ORDER],
          "SQL file inventory mismatch")
    check(all(re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) for row in sources["sql_files"]),
          "SQL hash shape")
    dp4 = frozen_map("v24/cordis/dp4/test_closeout.py")
    dp5 = frozen_map("v24/cordis/dp5/test_boundaries.py")
    dp6 = frozen_map("v24/cordis/dp6/test_boundaries.py")
    check(dp4 == dp5 == dp6, "frozen SQL hash maps diverge")
    check({row["path"].removeprefix("v24/sql/"): row["sha256"] for row in sources["sql_files"]} == dp6,
          "SQL bytes differ from frozen DP4/DP5/DP6 baseline")
    for key in ("v24_load_py", "run_m4_checks_py"):
        check(re.fullmatch(r"[0-9a-f]{64}", sources[key]["sha256"]), f"{key} hash shape")

    entrypoints = inv["sql_public_entrypoints"]
    check([row["name"] for row in entrypoints] == ENTRYPOINT_NAMES, "public SQL entrypoint set/order")
    expected_roles = {name: ROLES for name in ENTRYPOINT_NAMES}
    for name in ("resolve_session", "session_start", "session_cancel", "session_respond", "session_steer"):
        expected_roles[name] = ["v24_admin", "v24_operator"]
    expected_roles["session_import_binding"] = ["v24_admin"]
    check(all(row["grant_roles"] == expected_roles[row["name"]] for row in entrypoints), "SQL grant roles drift")
    check(all(row["signature"] == row["definition_signature"] for row in entrypoints),
          "grant/definition signature mismatch")
    for row in entrypoints:
        name = row["name"]
        if name in {"poll", "wait_check", "resolve", "recoverable_effects"} or name.startswith("host_"):
            check((row["security"], row["volatility"]) == ("definer", "stable"), f"{name} read contract")
        elif name in {"canonical_json", "effect_id_for", "principal_id", "error_v1"}:
            check((row["security"], row["volatility"]) == ("invoker", "immutable"), f"{name} helper contract")
        elif name == "advance":
            check((row["security"], row["volatility"]) == ("definer", "volatile"), "advance contract")
        elif name in {"session_start", "session_cancel", "session_respond", "session_steer", "session_import_binding"}:
            check((row["security"], row["volatility"]) == ("definer", "volatile"), f"{name} session write contract")
        elif name == "resolve_session":
            check((row["security"], row["volatility"]) == ("definer", "stable"), "resolve_session read contract")
        else:
            check((row["security"], row["volatility"]) == ("invoker", "volatile"), f"{name} write contract")

    host = inv["hostdb"]
    check(set(host["reads"]) == HOST_READS and len(host["reads"]) == 9, "HostDB read surface")
    check(set(host["read_methods"]) == HOST_READS, "HostDB read wrapper surface")
    expected_allowed = ({"v24." + name for name in HOST_READS}
                        | {"v24.advance", "v24.command_recover", "v24.recoverable_effects",
                           "v24.poll", "v24.wait_check", "v24.start", "v24.cancel",
                           "v24.steer", "v24.respond", "v24.scope_control", "v24.install",
                           "v24.fiber_control", "v24.dispose", "v24.resolve_session",
                           "v24.session_start", "v24.session_cancel", "v24.session_steer",
                           "v24.session_respond"})
    check(set(host["allowed_sql_functions"]) == expected_allowed,
          "HostDB allowed SQL functions")
    check(host["write_methods"] == {
        "claim": ["SELECT v24.advance(%s,%s)"],
        "settle": ["SELECT v24.advance(%s,%s)"],
        "recover": ["SELECT v24.command_recover(%s,%s,%s)"],
    }, "HostDB write RPC surface")
    check(host["control_methods"] == {
        "poll": ["SELECT v24.poll(%s,%s)"],
        "wait_check": ["SELECT v24.wait_check(%s,%s,%s,%s)"],
        "start": ["SELECT v24.start(%s,%s,%s,%s,%s)"],
        "cancel": ["SELECT v24.cancel(%s,%s,%s)"],
        "steer": ["SELECT v24.steer(%s,%s,%s,%s)"],
        "respond": ["SELECT v24.respond(%s,%s,%s,%s,%s)"],
        "scope_control": ["SELECT v24.scope_control(%s,%s,%s,%s,%s)"],
        "install": ["SELECT v24.install(%s,%s,%s,%s,%s)"],
        "fiber_control": ["SELECT v24.fiber_control(%s,%s,%s,%s)"],
        "dispose": ["SELECT v24.dispose(%s,%s)"],
        "resolve_session": ["SELECT v24.resolve_session(%s,%s)"],
        "session_start": ["SELECT v24.session_start(%s,%s,%s,%s,%s,%s,%s)"],
        "session_cancel": ["SELECT v24.session_cancel(%s,%s,%s,%s,%s)"],
        "session_steer": ["SELECT v24.session_steer(%s,%s,%s,%s,%s,%s,%s,%s)"],
        "session_respond": ["SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)"],
        "recoverable_effects": ["SELECT to_jsonb(t) FROM v24.recoverable_effects(%s,%s) AS t"],
    }, "HostDB typed control RPC surface")

    matrix = inv["backend_method_matrix"]
    check([row["method"] for row in matrix] == MATRIX_METHODS, "backend method matrix")
    check(all(row["implemented"] for row in matrix), "unimplemented backend protocol/duck method")
    check({row["method"] for row in matrix if row["classification"] == "duck_typed"} == DUCK_TYPED,
          "duck-typed backend method set")
    check(all(row["in_driver_protocol"] or row["in_session_protocol"]
              for row in matrix if row["classification"] != "duck_typed"), "protocol classification")

    calls = key_rows(inv["backend_call_sites"], ("path", "line", "enclosing", "method", "access"))
    check(calls == EXPECTED_BACKEND_CALLS, "backend call-site inventory omission/drift")
    session_calls = {row for row in calls if row[0].startswith("v24/session/")}
    check(len(session_calls) == 25, "v24/session backend call-site count drift")
    compositions = key_rows(inv["backend_composition_sites"], ("path", "line", "enclosing", "construct"))
    check(compositions == {
        ("v24/ui/app.py", 224, "_initialize", "AgentRuntimeBackend"),
        ("v24/ui/app.py", 230, "_initialize", "SessionService"),
        ("v24/ui/app.py", 248, "_initialize", "SessionUiBackend"),
        ("v24/ui/app.py", 799, "_hub", "Backend"),
    }, "backend composition inventory drift")

    active = inv["sessions_json_active_binding"]
    events = key_rows(active["active_field_events"], ("path", "line", "enclosing", "field", "operation"))
    check(events == EXPECTED_ACTIVE_EVENTS, "sessions.json active-binding field write inventory drift")
    check(active["write_method_names"] == EXPECTED_WRITE_METHODS, "SessionStore write-method inventory drift")
    write_calls = key_rows(active["store_write_call_sites"], ("path", "line", "enclosing", "method"))
    check(write_calls == EXPECTED_STORE_WRITE_CALLS, "sessions.json write call-site inventory omission/drift")
    physical = key_rows(active["physical_writers"], ("path", "enclosing", "operation"))
    check(physical == {
        ("v24/session/store.py", "flush", "atomic_replace_sessions_json"),
        ("v24/session/rollback.py", "restore_v1", "atomic_replace_sessions_json"),
        ("v24/ui/env.py", "drop_env", "delete_sessions_json_on_drop"),
    }, "sessions.json physical writer inventory drift")

    legacy = {(row["line"], row["expression"]) for row in inv["legacy_ui_runtime_call_sites"]}
    check(len(legacy) == 29, "legacy UI runtime call count drift")
    check({
        (458, "self.rt.start_run"), (493, "self.rt.steer"), (513, "self.rt.respond"),
        (567, "self.rt.cancel"), (708, "self.rt.cancel"),
    } <= legacy, "legacy UI run-control call missing")

    frozen = key_rows(inv["frozen_baseline_positions"], ("path", "category"))
    check(frozen == EXPECTED_FROZEN_POSITIONS, "frozen hash/provenance/count position inventory drift")

    sql_text = "\n".join((ROOT / row["path"]).read_text(encoding="utf-8") for row in sources["sql_files"])
    check("session_bindings" in sql_text and "session_commands" in sql_text,
          "M2 session schema missing from inventory baseline")
    check((ROOT / "v24/sql/48_session.sql").is_file(), "M2 must add 48_session.sql")
    check(len(sources["sql_files"]) == 13, "M2 SQL file count drift")

    contracts_source = (ROOT / "v24/kernel/contracts.py").read_text(encoding="utf-8")
    contracts_tree = ast.parse(contracts_source)
    check(not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in ast.walk(contracts_tree)),
          "contracts.py must contain types only")
    forbidden_imports = {"psycopg2", "psycopg", "sqlite3", "socket", "subprocess"}
    imports = set()
    for node in ast.walk(contracts_tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
    check(not imports & forbidden_imports, "contracts.py must not import I/O modules")

    return {
        "sql_files": len(sources["sql_files"]),
        "sql_entrypoints": len(entrypoints),
        "host_reads": len(host["reads"]),
        "backend_methods": len(matrix),
        "backend_call_sites": len(calls),
        "session_backend_call_sites": len(session_calls),
        "active_field_events": len(events),
        "sessions_json_write_call_sites": len(write_calls),
        "frozen_positions": len(frozen),
        "legacy_ui_runtime_call_sites": len(legacy),
    }


def main():
    inventory = build_inventory(ROOT)
    assertions = assert_baseline(inventory)
    result = {
        "format": "v24-kernel-m0-inventory-result-v1",
        "status": "passed",
        "assertions": assertions,
        "inventory": inventory,
    }
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
