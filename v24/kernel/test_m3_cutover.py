#!/usr/bin/env python3
"""M3 cutover gate: legacy control freeze, fail-closed SQL probe, static no-shadow audit."""
from __future__ import annotations

import ast
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope, setup_db
from v24.session import wire
from v24.session.driver import SessionDriver
from v24.session.service import SessionService
from v24.session.store import SessionStore, StoreError
from v24.host.db import HostDB
from v24.ui.session_backend import AgentRuntimeBackend


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def principal(conn):
    return one(conn, "SELECT v24.principal_id(session_user)")


def make_session_row(store, *, session_id=None, run_id=None):
    metadata = {"scope_id": "scope", "realm": "realm"}
    if session_id is not None:
        metadata["session_id"] = str(session_id)
    row, _token = store.new_conversation(**metadata)
    row["state"] = "active"
    row["active_run_id"] = str(run_id or uuid4())
    row["active_binding"] = {"run_id": row["active_run_id"], "scope_id": "scope"}
    row["bindings"] = [dict(row["active_binding"])]
    store.flush()
    return row


def expect_store_frozen(fn):
    try:
        fn()
    except StoreError as exc:
        check(str(exc) == "legacy_control_frozen", exc)
    else:
        raise AssertionError("frozen legacy control mutation accepted")


class ProbeBackend:
    def __init__(self, controlled=True, *, fail=False):
        self.controlled = controlled
        self.fail = fail
        self.calls = []
        self.closed = False

    def _sql_session_binding_exists(self, session_id):
        self.calls.append(str(session_id))
        if self.fail:
            raise RuntimeError("probe_unavailable")
        return self.controlled

    def journal_debt_scopes(self):
        return []

    def close(self):
        self.closed = True


def test_store_control_guard():
    with tempfile.TemporaryDirectory(prefix="v24-m3-store-") as td:
        store = SessionStore(td)
        row = make_session_row(store)
        sid = row["session_id"]
        check(not store.control_frozen(sid), "new unimported row incorrectly frozen")
        store.freeze_control(sid)
        check(store.control_frozen(sid), "freeze marker absent")
        expect_store_frozen(lambda: store.begin_command(
            sid, principal_id="local", op="cancel", key_hash="k", command_id=str(uuid4()),
            normalized_request={}, digest="d"))
        expect_store_frozen(lambda: store.bind(
            sid, "scope", str(uuid4()), realm="realm", workspace_root="", toolset="",
            catalog_digest=""))
        expect_store_frozen(lambda: store.detach(sid))
        # Read-only inspection and UI-local history metadata remain available;
        # the freeze is specifically for control authority.
        check(store.get(sid)["session_id"] == sid, "read-only inspection blocked")
        store.append_turn(conversation_id=sid, run_id=row["active_run_id"], seq=1,
                          user_text="presentation mirror")
        check(store.get(sid)["session_id"] == sid, "presentation mirror destroyed row")
    print("[passed] m3_store_control_guard")


def test_service_driver_freeze_and_fail_closed():
    with tempfile.TemporaryDirectory(prefix="v24-m3-service-") as td:
        store = SessionStore(td)
        row = make_session_row(store)
        sid, rid = row["session_id"], row["active_run_id"]
        backend = ProbeBackend(controlled=True)
        service = SessionService(store, backend)
        for op, request in (
            ("cancel", {"session_id": sid, "request_key": "m3-cancel", "expected_run_id": rid,
                        "expected_generation": 1}),
            ("respond", {"session_id": sid, "run_id": rid, "interaction_id": str(uuid4()),
                         "response": "yes", "request_key": "m3-respond",
                         "expected_generation": 1}),
            ("steer", {"session_id": sid, "message": "next", "request_key": "m3-steer",
                       "expected_run_id": rid, "expected_generation": 1}),
        ):
            result = getattr(service, op)(request)
            check(result["ok"] is False and result["error"]["code"] == "legacy_control_frozen",
                  (op, result))
        closed = service.close_session(sid, "m3-close")
        check(closed["ok"] is False and closed["error"]["code"] == "legacy_control_frozen", closed)
        check(store.control_frozen(sid), "service did not mark store control frozen")
        check(backend.calls, "SQL authority probe unused")

        # A start receipt replay for a row that became SQL-controlled after its
        # legacy intent was written is also frozen; it must not complete or
        # freeze the pending legacy intent through the shadow path.
        replay_store = SessionStore(td + "-replay")
        replay_request = {"message": "shadow replay", "request_key": "m3-start-replay"}
        norm = wire.normalize_start(replay_request)
        replay_row, _token = replay_store.begin_start(
            session_id=str(uuid4()), principal_id="local", key_hash=norm["key_hash"],
            command_id=str(uuid4()), run_key="m3-run-key",
            normalized_request=norm["normalized"], digest=norm["digest"])
        replay_service = SessionService(replay_store, ProbeBackend(controlled=True))
        replayed = replay_service.start(replay_request)
        check(replayed["error"]["code"] == "legacy_control_frozen", replayed)
        check(replay_store.control_frozen(replay_row["session_id"]),
              "start replay did not mark SQL-controlled row frozen")

        # Lookup failure is never interpreted as unimported/cleared.
        failing = ProbeBackend(controlled=False, fail=True)
        failing_service = SessionService(store, failing)
        result = failing_service.cancel({"session_id": sid, "request_key": "m3-fail-closed"})
        check(result["error"]["code"] == "legacy_control_frozen", result)

        # Production composition explicitly refuses even a brand-new legacy start.
        product = SessionService(SessionStore(td + "-product"), ProbeBackend(controlled=False),
                                 allow_legacy_start=False)
        started = product.start({"message": "new", "request_key": "m3-start"})
        check(started["error"]["code"] == "legacy_control_frozen", started)
        check(not product.store.sessions, "frozen legacy start created a row")

    with tempfile.TemporaryDirectory(prefix="v24-m3-driver-") as td:
        store = SessionStore(td)
        row = make_session_row(store)
        backend = ProbeBackend(controlled=True)
        service = SessionService(store, backend)
        driver = SessionDriver.hosted(service)
        try:
            entries, _refresh = driver._resolve_bindings()
            check(driver._frozen_sessions.get(row["session_id"]) == "sql_binding_authority",
                  driver._frozen_sessions)
            check(all(row["session_id"] != entry_sid
                      for pairs in entries.values() for entry_sid, _rid in pairs),
                  "SQL-controlled legacy row remained in driver roster")
        finally:
            driver.stop()
    print("[passed] m3_service_driver_freeze_fail_closed")


def test_runtime_backend_probe_and_production_guard(db):
    admin = db.connect("admin")
    scope = one(admin, "SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)",
                ("m3-cutover-scope",))["emitted"][0]
    sid = uuid4()
    started = one(admin, "SELECT v24.session_start(%s,%s,%s,NULL,%s::jsonb,%s::jsonb,%s)",
                  (principal(admin), str(sid), scope, json.dumps({}), json.dumps({"steps": 2, "tokens": 100, "tool_calls": 1, "wall_ms": 1000}),
                   "m3-cutover-start"))
    check(started.get("disposition") == "committed", started)
    admin.commit()

    probe = object.__new__(AgentRuntimeBackend)
    host_db = HostDB(db.role_dsn("admin"), db.role_dsn("service"))
    probe.runtime = SimpleNamespace(db=host_db)
    probe.env = SimpleNamespace(admin_dsn=db.role_dsn("admin"))
    check(probe._sql_session_binding_exists(str(sid)), "existing SQL binding not visible")
    check(not probe._sql_session_binding_exists(str(uuid4())), "absent SQL binding visible")

    # An actually imported legacy row is frozen end-to-end: the same SQL-backed
    # probe that V24 production uses makes legacy service mutation fail closed,
    # while the session-aware authority itself may still legally mutate it.
    run_scope = one(admin, "SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)",
                    ("m3-import-target-scope",))["emitted"][0]
    run_started = one(admin, "SELECT v24.start(%s,NULL,%s::jsonb,%s::jsonb,%s)",
                      (run_scope, json.dumps({}),
                       json.dumps({"steps": 2, "tokens": 100, "tool_calls": 1, "wall_ms": 1000}),
                       "m3-import-target-run"))
    check(run_started["disposition"] == "committed", run_started)
    imported_run = run_started["emitted"][0]
    imported_sid = uuid4()
    imported = one(admin, "SELECT v24.session_import_binding(%s,%s,%s,NULL,%s::jsonb)",
                   (str(imported_sid), imported_run, 1, json.dumps({"source": "m3-cutover"})))
    check(imported["disposition"] == "imported", imported)
    admin.commit()
    check(probe._sql_session_binding_exists(str(imported_sid)), "imported binding not visible")
    with tempfile.TemporaryDirectory(prefix="v24-m3-imported-row-") as td:
        store = SessionStore(td)
        row = make_session_row(store, session_id=imported_sid, run_id=imported_run)
        service = SessionService(store, probe)
        refused = service.cancel({"session_id": row["session_id"], "request_key": "m3-imported-cancel"})
        check(refused["error"]["code"] == "legacy_control_frozen", refused)
        check(store.control_frozen(row["session_id"]), "imported row did not enter store freeze")
    resolved = one(admin, "SELECT v24.resolve_session(%s,%s)", (principal(admin), str(imported_sid)))
    allowed = one(admin, "SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                  (principal(admin), str(imported_sid), imported_run,
                   int(resolved["run"]["driving_generation"]), "m3-imported-sql-cancel"))
    check(allowed["disposition"] == "committed", allowed)
    admin.commit()

    guarded = object.__new__(AgentRuntimeBackend)
    guarded.allow_legacy_control = False
    try:
        guarded._assert_legacy_control()
    except RuntimeError as exc:
        check(str(exc) == "legacy_control_frozen", exc)
    else:
        raise AssertionError("production backend accepted legacy control")
    host_db.close()
    admin.close()
    print("[passed] m3_runtime_backend_probe_production_guard")


def _parse(relative):
    return ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return (base + "." if base else "") + node.attr
    return ""


def _constructor_calls(tree, class_name):
    return [node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and _dotted(node.func).rsplit(".", 1)[-1] == class_name]


def _has_false_keyword(call, name):
    return any(keyword.arg == name and isinstance(keyword.value, ast.Constant)
               and keyword.value.value is False for keyword in call.keywords)


def _parent_map(tree):
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _enclosing_function(node, parents):
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
        current = parents.get(current)
    return None


def _first_statement_is_legacy_guard(function):
    body = list(function.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    if not body or not isinstance(body[0], ast.Expr) or not isinstance(body[0].value, ast.Call):
        return False
    return _dotted(body[0].value.func) == "self._assert_legacy_control"


def test_static_no_shadow_inventory():
    app_tree = _parse("v24/ui/app.py")
    real_tree = _parse("v24/ui/real.py")
    backend_tree = _parse("v24/ui/session_backend.py")
    v27_tree = _parse("v27/ui_adapter.py")

    app_backend = _constructor_calls(app_tree, "AgentRuntimeBackend")
    app_service = _constructor_calls(app_tree, "SessionService")
    real_backend = _constructor_calls(real_tree, "AgentRuntimeBackend")
    check(app_backend and all(_has_false_keyword(call, "allow_legacy_control") for call in app_backend),
          "UI composition did not freeze every legacy backend")
    check(app_service and all(_has_false_keyword(call, "allow_legacy_start") for call in app_service),
          "UI composition did not freeze every legacy service start")
    check(real_backend and all(_has_false_keyword(call, "allow_legacy_control") for call in real_backend),
          "CLI composition did not freeze every legacy backend")

    backend_class = next(node for node in backend_tree.body
                         if isinstance(node, ast.ClassDef) and node.name == "AgentRuntimeBackend")
    methods = {node.name: node for node in backend_class.body if isinstance(node, ast.FunctionDef)}
    unguarded = [name for name in ("start", "cancel", "steer", "respond")
                 if name not in methods or not _first_statement_is_legacy_guard(methods[name])]
    check(not unguarded, ("legacy run-control verbs lack leading guards", unguarded))

    forbidden = {"start", "steer", "respond", "cancel", "close_session", "bind", "detach"}
    offenders = []
    for node in ast.walk(app_tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = _dotted(node.func.value)
            if receiver in {"legacy_service", "self._legacy_session_service"} and node.func.attr in forbidden:
                offenders.append((node.lineno, receiver, node.func.attr))
    check(not offenders, offenders)
    recovery_calls = [node for node in ast.walk(app_tree)
                      if isinstance(node, ast.Call) and _dotted(node.func) == "legacy_service.recover"]
    check(len(recovery_calls) == 1, "migration inspection hook missing or duplicated")
    facade_calls = [node for node in ast.walk(app_tree)
                    if isinstance(node, ast.Call) and _dotted(node.func) == "compose_ui_service"]
    check(len(facade_calls) == 1, "V27 facade composition missing or duplicated")

    # V27 may maintain disposable presentation/reattach metadata, but it may not
    # call the legacy control-authority mutations.  Binding-shaped mirror bytes
    # are confined to the explicitly audited _mirror_run seam.
    session_service_names = [node for node in ast.walk(v27_tree)
                             if isinstance(node, ast.Name) and node.id == "SessionService"]
    check(not session_service_names, "V27 imports or references legacy SessionService")
    parents = _parent_map(v27_tree)
    mirror_escape = []
    control_fields = {"bindings", "active_binding", "active_run_id"}
    for node in ast.walk(v27_tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for target in targets:
            control_write = False
            if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                control_write = target.slice.value in control_fields
            elif isinstance(target, ast.Attribute):
                control_write = target.attr in {"active_conversation_id", "active_session_id"}
            if control_write and _enclosing_function(node, parents) != "_mirror_run":
                mirror_escape.append((node.lineno, _enclosing_function(node, parents)))
    check(not mirror_escape, ("binding-shaped writes escaped _mirror_run", mirror_escape))

    control_store_methods = {
        "begin_start", "complete_start", "begin_command", "complete_command",
        "freeze_command", "freeze_deferred", "complete_steer_active",
        "complete_steer_run", "bind", "detach",
    }
    shadow_calls = []
    for node in ast.walk(v27_tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = _dotted(node.func.value)
            if receiver.endswith("store") and node.func.attr in control_store_methods:
                shadow_calls.append((node.lineno, node.func.attr))
    check(not shadow_calls, ("V27 called legacy control-authority store methods", shadow_calls))
    print("[passed] m3_static_no_shadow_inventory")


def main():
    test_store_control_guard()
    test_service_driver_freeze_and_fail_closed()
    test_static_no_shadow_inventory()
    with server_helper_scope(), setup_db() as db:
        test_runtime_backend_probe_and_production_guard(db)
    print("[passed] v24 kernel M3 cutover")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
