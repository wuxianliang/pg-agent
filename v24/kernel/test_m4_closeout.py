#!/usr/bin/env python3
"""M4 kernel-boundary closeout gate.

Static/offline proof for journal minimality, compatibility closure, V27 adapter
boundaries, documentation coverage, source-manifest coverage, runner governance,
and frozen-governance presence.  It opens no provider socket and no database.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.deepseek import PreparedCall  # noqa: E402
from v24.host.journal import EVENT_TYPES, HostJournal, JournalError, canonical_json  # noqa: E402
from v24.host.worker import RoundStats  # noqa: E402
from v24.kernel.driver import KernelDriverAdapter  # noqa: E402
from v24.kernel.inventory import build_inventory  # noqa: E402


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def parse(relative):
    return ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = dotted(node.value)
        return None if base is None else base + "." + node.attr
    return None


def parent_map(tree):
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def enclosing_function(node, parents):
    current = parents.get(node)
    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return current.name
        current = parents.get(current)
    return "<module>"


def store_receiver(node):
    receiver = dotted(node) or ""
    return receiver == "store" or receiver.endswith(".store")


def store_call(node, names):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in names and store_receiver(node.func.value))


def contains_store_factory(node):
    return any(store_call(child, {
        "get", "find_by_token", "get_start", "get_receipt",
        "new_conversation", "begin_start", "bind", "begin_command",
    }) for child in ast.walk(node))


def target_names(target):
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        result = set()
        for item in target.elts:
            result.update(target_names(item))
        return result
    return set()


def reference_root(node):
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def subscript_depth(node):
    depth = 0
    while isinstance(node, ast.Subscript):
        depth += 1
        node = node.value
    return depth


def constant_subscript_field(node):
    fields = []
    while isinstance(node, ast.Subscript):
        if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            fields.append(node.slice.value)
        node = node.value
    return fields[-1] if fields else "<dynamic>"


def store_collection_reference(node):
    return (isinstance(node, ast.Attribute) and node.attr in {"sessions", "conversations", "turns"}
            and store_receiver(node.value))


def exposes_store_collection(node):
    return any(store_collection_reference(child) for child in ast.walk(node))


def scan_store_reference_function(function):
    """Conservative per-function mutable store-reference scan.

    `get`/token/receipt lookups return mutable objects owned by SessionStore.
    `dict(row)` is a shallow copy: first-level writes are local, but nested
    mutation through it may still hit store-owned mutable objects, so any such
    nested write is reported separately instead of being silently ignored.
    """
    refs = set()
    copies = set()
    for _ in range(20):
        before = (set(refs), set(copies))
        for node in ast.walk(function):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                value = node.value
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if store_call(value, {"new_conversation", "begin_start"}):
                    for target in targets:
                        if isinstance(target, (ast.Tuple, ast.List)) and target.elts:
                            refs.update(target_names(target.elts[0]))
                        else:
                            refs.update(target_names(target))
                elif contains_store_factory(value) or store_call(value, {"bind", "begin_command"}):
                    for target in targets:
                        refs.update(target_names(target))
                elif (isinstance(value, ast.Call) and dotted(value.func) in {"dict", "copy.copy"}
                      and value.args and any(isinstance(arg, ast.Name) and arg.id in refs for arg in value.args)):
                    for target in targets:
                        copies.update(target_names(target))
                else:
                    derived = False
                    copy_alias = False
                    if isinstance(value, ast.Name) and value.id in refs:
                        derived = True
                    elif isinstance(value, ast.Name) and value.id in copies:
                        copy_alias = True
                    elif isinstance(value, ast.Subscript) and reference_root(value) in refs:
                        derived = True
                    elif isinstance(value, ast.Subscript) and reference_root(value) in copies:
                        # A nested object read through a shallow copy is still the
                        # store-owned mutable object, not copy-local state.
                        derived = True
                    elif store_collection_reference(value):
                        derived = True
                    elif (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                          and value.func.attr == "get" and reference_root(value.func.value) in refs):
                        derived = True
                    elif (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                          and value.func.attr == "get" and reference_root(value.func.value) in copies):
                        derived = True
                    if derived:
                        for target in targets:
                            refs.update(target_names(target))
                    elif copy_alias:
                        for target in targets:
                            copies.update(target_names(target))
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                if exposes_store_collection(node.iter) or reference_root(node.iter) in refs:
                    refs.update(target_names(node.target))
        if (refs, copies) == before:
            break

    direct = []
    copy_writes = []
    nested_copy_writes = []
    for node in ast.walk(function):
        targets = []
        operation = None
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
            operation = "assign"
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            operation = "annassign"
        elif isinstance(node, ast.AugAssign):
            targets = [node.target]
            operation = "augassign"
        elif isinstance(node, ast.Delete):
            targets = list(node.targets)
            operation = "delete"
        for target in targets:
            if not isinstance(target, ast.Subscript):
                continue
            root_name = reference_root(target)
            field = constant_subscript_field(target)
            if root_name in refs:
                direct.append((node.lineno, operation, field, ast.unparse(target)))
            elif root_name in copies:
                row = (node.lineno, operation, field, ast.unparse(target))
                (nested_copy_writes if subscript_depth(target) > 1 else copy_writes).append(row)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"append", "extend", "insert", "pop", "clear", "update", "setdefault"}):
            root_name = reference_root(node.func.value)
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                field = node.func.attr + ":" + node.args[0].value
            else:
                field = "mutate:" + node.func.attr
            if root_name in refs:
                direct.append((node.lineno, "mutate", field, ast.unparse(node)))
            elif root_name in copies:
                row = (node.lineno, "mutate", field, ast.unparse(node))
                (nested_copy_writes if isinstance(node.func.value, ast.Subscript) else copy_writes).append(row)
    return direct, copy_writes, nested_copy_writes


def load_runner():
    spec = importlib.util.spec_from_file_location(
        "m4_closeout_runner_target", ROOT / "v24/ui/run_m4_checks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_journal_minimal_projection_and_debt():
    expected_events = {
        "command_prepared", "command_committed", "effect_prepared",
        "dispatch_started", "dispatch_finished", "settlement_committed",
    }
    check(EVENT_TYPES == expected_events, "journal closed event vocabulary changed")

    sentinel = "m4-user-plaintext-must-not-appear"
    descriptor_sentinel = "descriptor-body-must-not-appear"
    prepared = PreparedCall(
        body={
            "model": "fake", "stream": False, "max_tokens": 8,
            "messages": [{"role": "user", "content": sentinel}],
            "tools": [{"type": "function", "function": {"name": "tool"}}],
            "api_key": "sk-m4-must-not-appear",
            "authorization": "Bearer m4-must-not-appear",
        },
        tool_map={
            "by_provider": {"tool": "read"}, "by_key": {"read": "tool"},
            "descriptors": {"read": {"description": descriptor_sentinel}},
        },
        messages=[{"role": "user", "content": sentinel}],
        reserve_tokens=64, max_tokens=8, estimate=32,
    )
    projection = prepared.to_journal()
    check(set(projection) == {
        "body_sha256", "body_bytes", "admission_body_sha256", "messages_sha256",
        "tools_sha256", "tool_map", "reserve_tokens", "max_tokens", "estimate",
    }, projection)
    check(set(projection["tool_map"]) == {"by_provider", "by_key"}, projection["tool_map"])
    encoded = json.dumps(projection, sort_keys=True)
    check(sentinel not in encoded and descriptor_sentinel not in encoded,
          "full provider request or descriptor body leaked into journal projection")
    check("sk-m4-must-not-appear" not in encoded and "Bearer m4-must-not-appear" not in encoded
          and "api_key" not in encoded and "authorization" not in encoded,
          "provider secret/token key or value leaked into minimal journal projection")
    check("body" not in projection and "messages" not in projection,
          "non-minimal plaintext provider body retained")
    digest = lambda value: hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    check(projection["messages_sha256"] == [digest({"role": "user", "content": sentinel})],
          "message hash projection mismatch")
    check(projection["body_sha256"] == digest(prepared.body), "body hash projection mismatch")

    worker_tree = parse("v24/host/worker.py")
    worker_text = (ROOT / "v24/host/worker.py").read_text(encoding="utf-8")
    check("raw_response_base64" not in worker_text and "_encode_raw" not in worker_text,
          "raw provider response projection still exists")
    base = next(node for node in ast.walk(worker_tree)
                if isinstance(node, ast.FunctionDef) and node.name == "_base_payload")
    check("request" not in [arg.arg for arg in base.args.args],
          "journal base payload still accepts duplicated SQL effect request")
    base_assign = next(node for node in ast.walk(base)
                       if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "payload" for t in node.targets))
    check(isinstance(base_assign.value, ast.Dict)
          and [key.value for key in base_assign.value.keys] == ["kind", "claim"],
          "journal base payload keys drifted")
    forbidden_projection_keys = {
        "request", "raw_response_base64", "raw_response", "session_id", "binding",
        "active_binding", "binding_generation", "draft", "input", "api_key",
        "authorization", "dsn", "database_url", "resume_token", "access_token",
    }
    base_keys = {"kind", "claim"}
    allowed_payload_keys = {
        "effect_prepared": base_keys | {"seed_messages", "appended_messages", "local_failure"},
        "dispatch_started": base_keys | {"prepared", "provider_tool_call_id"},
        "dispatch_finished": base_keys | {
            "outcome", "http_status", "wall_ms", "mapping", "assistant_message",
            "tool_calls", "reason", "tool_result", "tool_message", "parent_effect_id",
            "ordinal", "resource_result", "no_io",
        },
        "settlement_committed": {"outcome", "response", "reconciled", "conflict", "reason", "stored_claim", "database_status"},
        "command_prepared": base_keys,
        "command_committed": base_keys,
    }
    observed = {name: set() for name in allowed_payload_keys}
    unknown_payload_shapes = []
    for node in ast.walk(worker_tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append" and dotted(node.func.value) == "self.journal"):
            continue
        event = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
        if event not in allowed_payload_keys or len(node.args) < 4:
            unknown_payload_shapes.append((node.lineno, event, "unknown event/shape"))
            continue
        payload = node.args[3]
        keys = None
        if isinstance(payload, ast.Call) and isinstance(payload.func, ast.Attribute) and payload.func.attr == "_base_payload":
            keys = base_keys | {kw.arg for kw in payload.keywords if kw.arg}
        elif isinstance(payload, ast.Dict) and all(isinstance(key, ast.Constant) for key in payload.keys):
            keys = {key.value for key in payload.keys}
        elif event == "settlement_committed" and isinstance(payload, ast.Name):
            continue  # reconciler dictionaries are pinned through _record_settlement calls below
        else:
            unknown_payload_shapes.append((node.lineno, event, ast.dump(payload)[:120]))
        if keys is not None:
            observed[event].update(keys)
            check(keys <= allowed_payload_keys[event],
                  ("payload keys exceed event vocabulary", event, sorted(keys - allowed_payload_keys[event])))
            check(not keys & forbidden_projection_keys,
                  ("forbidden journal projection key", event, sorted(keys & forbidden_projection_keys)))
    settlement_keys = set()
    for node in ast.walk(worker_tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "_record_settlement" and len(node.args) >= 5):
            continue
        value = node.args[4]
        if isinstance(value, ast.Dict) and all(isinstance(key, ast.Constant) for key in value.keys):
            settlement_keys.update(key.value for key in value.keys)
        else:
            unknown_payload_shapes.append((node.lineno, "settlement_committed", ast.dump(value)[:120]))
    observed["settlement_committed"].update(settlement_keys)
    observed["settlement_committed"].update({"outcome", "response"})  # direct _settle dictionary above
    check(settlement_keys <= allowed_payload_keys["settlement_committed"],
          ("settlement payload keys exceed vocabulary", sorted(settlement_keys)))
    check(not settlement_keys & forbidden_projection_keys,
          ("forbidden settlement projection key", sorted(settlement_keys & forbidden_projection_keys)))
    check(not unknown_payload_shapes, ("unpinned journal payload construction", unknown_payload_shapes))
    expected_minimal_shapes = {
        "effect_prepared", "dispatch_started", "dispatch_finished", "settlement_committed",
    }
    check(expected_minimal_shapes <= {event for event, keys in observed.items() if keys},
          ("not all written event payload families are statically pinned", observed))

    digest64 = hashlib.sha256(b"m4").hexdigest()
    with tempfile.TemporaryDirectory(prefix="v24-m4-journal-") as td:
        journal = HostJournal.open(Path(td) / "journal.jsonl")
        try:
            journal.append("effect_prepared", "e-prepared", digest64, {"kind": "model_call"}, run_id="run",
                           claim={"attempt": 1, "fence": 1, "owner": "owner-a"})
            journal.append("effect_prepared", "e-unfinished", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("dispatch_started", "e-unfinished", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("effect_prepared", "e-pending", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("dispatch_started", "e-pending", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("dispatch_finished", "e-pending", digest64, {"kind": "model_call", "outcome": {"v": 1}}, run_id="run", claim={})
            journal.append("effect_prepared", "e-done", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("dispatch_started", "e-done", digest64, {"kind": "model_call"}, run_id="run", claim={})
            journal.append("dispatch_finished", "e-done", digest64, {"kind": "model_call", "outcome": {"v": 1}}, run_id="run", claim={})
            journal.append("settlement_committed", "e-done", digest64, {"outcome": {"v": 1}}, run_id="run", claim={})
            check(journal.prepared_without_dispatch() == ["e-prepared"], journal.prepared_without_dispatch())
            check(journal.unfinished_dispatches() == ["e-unfinished"], journal.unfinished_dispatches())
            check(journal.pending_settlements() == ["e-pending"], journal.pending_settlements())
            legal_claim = {"attempt": 1, "fence": 1, "owner": "owner-a"}
            check(journal.records_for("e-prepared")[0]["claim"] == legal_claim,
                  "legal attempt/fence/owner claim shape changed")
            journal.append("command_prepared", "e-legal-token-counters", digest64,
                           {"kind": "model_call", "reserve_tokens": 8, "max_tokens": 4,
                            "tool_map": {"by_key": {"read": "read"}}},
                           claim=legal_claim)
            check(journal.records_for("e-legal-token-counters")[0]["claim"] == legal_claim,
                  "legal token-budget counters or claim were rejected")

            for bad in (
                {"api_key": "x"}, {"nested": {"authorization": "x"}},
                {"nested": {"dsn": "postgres://example"}},
                {"nested": {"token": "Bearer x"}},
                {"refresh_token": "x"}, {"client_secret": "x"},
                {"nested": {"credential": "x"}}, {"apiKey": "x"},
                {"nested": {"client-secret": "x"}}, {"some_token": "x"},
                {"secret_key": "x"},
            ):
                try:
                    journal.append("effect_prepared", "bad", digest64, bad)
                except JournalError:
                    pass
                else:
                    raise AssertionError(("secret/token/DSN payload projection accepted", bad))
            check(not journal.records_for("bad"), "rejected secret payload reached the journal")

            for bad_claim in (
                {"token": "x"}, {"nested": {"refresh_token": "x"}},
                {"owner": "Bearer x"}, {"nested": {"dsn": "postgresql://example"}},
                {"apiKey": "x"}, {"nested": {"some_token": "x"}},
            ):
                try:
                    journal.append("effect_prepared", "bad-claim", digest64,
                                   {"kind": "model_call"}, claim=bad_claim)
                except JournalError:
                    pass
                else:
                    raise AssertionError(("secret/token/DSN claim projection accepted", bad_claim))
            check(not journal.records_for("bad-claim"), "rejected secret claim reached the journal")

            class DB:
                def host_effect(self, effect_id):
                    scope = {
                        "e-prepared": "scope-a", "e-unfinished": "scope-b",
                        "e-pending": "scope-c",
                    }.get(effect_id)
                    if scope is None:
                        return {"v": 1, "error": {"code": "not_found_or_denied"}}
                    return {"v": 1, "effect": {"scope_id": scope}}

            driver = object.__new__(KernelDriverAdapter)
            driver.runtime = SimpleNamespace(journal=journal, db=DB())
            check(driver.journal_debt_scopes() == {"scope-a", "scope-b", "scope-c"},
                  "DriverPort does not report all three journal debt sources")

            def broken_debt_read():
                raise RuntimeError("debt_read_unknown")

            driver.journal_debt_scopes = broken_debt_read
            step = driver._step_result("scope-a", RoundStats())
            check(step.pending_work is None and step.recovery_has_more is None,
                  "unknown journal debt was converted into a cleared/false state")
        finally:
            journal.close()
    print("[passed] m4_journal_minimal_projection_and_debt")


def first_statement_is_legacy_guard(function):
    body = list(function.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    return bool(body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Call)
                and dotted(body[0].value.func) == "self._assert_legacy_control")


def test_compatibility_closure_and_mirror_boundary(inventory):
    methods = {row["method"] for row in inventory["backend_method_matrix"]}
    expected_methods = {
        "recover", "step", "complete", "observe", "journal_debt_scopes", "rehydrate",
        "close", "wait_check", "start", "poll", "cancel", "steer", "respond",
        "dispose_session", "has_history", "interaction_payload", "recover_start", "replay_page",
    }
    check(methods == expected_methods, ("compatibility feature surface changed", sorted(methods)))

    deprecated_files = [
        "v24/session/__init__.py", "v24/session/models.py", "v24/session/service.py",
        "v24/session/driver.py", "v24/session/store.py", "v24/session/rollback.py",
        "v24/session/locking.py", "v24/session/wire.py", "v24/ui/session_backend.py",
    ]
    for relative in deprecated_files:
        module = ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)
        doc = ast.get_docstring(module) or ""
        check("deprecated-control-plane" in doc and "SQL session bindings/commands" in doc,
              ("missing explicit compatibility deprecation marker", relative))

    backend_tree = parse("v24/ui/session_backend.py")
    backend_class = next(node for node in backend_tree.body
                         if isinstance(node, ast.ClassDef) and node.name == "AgentRuntimeBackend")
    backend_methods = {node.name: node for node in backend_class.body if isinstance(node, ast.FunctionDef)}
    unguarded = [name for name in ("start", "cancel", "steer", "respond")
                 if not first_statement_is_legacy_guard(backend_methods[name])]
    check(not unguarded, ("legacy control verbs lack leading freeze guards", unguarded))

    physical = {(row["path"], row["operation"])
                for row in inventory["sessions_json_active_binding"]["physical_writers"]}
    check(physical == {
        ("v24/session/rollback.py", "atomic_replace_sessions_json"),
        ("v24/session/store.py", "atomic_replace_sessions_json"),
        ("v24/ui/env.py", "delete_sessions_json_on_drop"),
    }, ("unexpected sessions.json physical writer", sorted(physical)))

    v27_tree = parse("v27/ui_adapter.py")
    v27_text = (ROOT / "v27/ui_adapter.py").read_text(encoding="utf-8")
    check("sessions.json" not in v27_text, "V27 product path names the legacy file authority")
    check(not [node for node in ast.walk(v27_tree) if isinstance(node, ast.Name) and node.id == "SessionService"],
          "V27 references legacy SessionService")
    control_store_methods = {
        "begin_start", "complete_start", "begin_command", "complete_command",
        "freeze_command", "freeze_deferred", "complete_steer_active",
        "complete_steer_run", "bind", "detach",
    }
    shadow_calls = []
    for node in ast.walk(v27_tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = dotted(node.func.value) or ""
            if receiver.endswith("store") and node.func.attr in control_store_methods:
                shadow_calls.append((node.lineno, node.func.attr))
    check(not shadow_calls, ("V27 uses legacy control-authority store verbs", shadow_calls))

    parents = parent_map(v27_tree)
    write_capable = {"new_conversation", "flush", "append_turn", "remove"}
    read_only = {"get", "next_turn_seq", "history_block", "find_by_token"}
    write_calls = Counter()
    readonly_calls = Counter()
    other_store_calls = []
    for node in ast.walk(v27_tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        receiver = dotted(node.func.value) or ""
        if not receiver.endswith("store"):
            continue
        method, owner = node.func.attr, enclosing_function(node, parents)
        if method in write_capable:
            write_calls[(owner, method)] += 1
        elif method in read_only:
            readonly_calls[(owner, method)] += 1
        else:
            other_store_calls.append((owner, method, node.lineno))
    expected_writes = Counter({
        ("_mirror_run", "new_conversation"): 1,
        ("_mirror_run", "flush"): 1,
        ("_mirror_run", "append_turn"): 1,
        ("_record_command_generation", "flush"): 1,
        ("respond", "append_turn"): 1,
        ("close_session", "remove"): 1,
    })
    expected_reads = Counter({
        ("_scope_hint", "get"): 1,
        ("_successor_input", "history_block"): 1,
        ("_mirror_run", "get"): 2,
        ("_mirror_run", "next_turn_seq"): 1,
        ("_record_command_generation", "get"): 1,
        ("_command_generation", "get"): 1,
        ("respond", "next_turn_seq"): 1,
        ("close_session", "get"): 1,
        ("_allowed", "get"): 1,
        ("_binding_metadata", "get"): 1,
        ("resolve_run", "find_by_token"): 1,
        ("resolve_run", "get"): 1,
    })
    check(write_calls == expected_writes, ("V27 write-capable store call inventory drift", write_calls))
    check(readonly_calls == expected_reads, ("V27 read-only store call inventory drift", readonly_calls))
    check(not other_store_calls, ("unclassified V27 store call", other_store_calls))

    # Full production-store write surface.  Derivation starts at the two file-write
    # primitives (`flush` for sessions.json and `_write_turns` for turns.jsonl),
    # then closes over internal `self.*` callers.  Every production caller, including
    # constructors whose `load()` can repair/migrate files, is inventoried by AST.
    store_tree = parse("v24/session/store.py")
    store_text = (ROOT / "v24/session/store.py").read_text(encoding="utf-8")
    store_class = next(node for node in store_tree.body
                       if isinstance(node, ast.ClassDef) and node.name == "SessionStore")
    store_methods = {node.name: node for node in store_class.body if isinstance(node, ast.FunctionDef)}
    self_calls = {}
    for method_name, function in store_methods.items():
        self_calls[method_name] = {
            node.func.attr for node in ast.walk(function)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"
        }
    direct_flush_methods = {name for name, calls in self_calls.items() if "flush" in calls}
    direct_turn_write_methods = {name for name, calls in self_calls.items() if "_write_turns" in calls}
    expected_direct_flush_methods = {
        "_migrate_v1", "append_turn", "begin_command", "begin_start", "bind",
        "complete_command", "complete_start", "complete_steer_active", "complete_steer_run",
        "detach", "freeze_command", "freeze_deferred", "new_conversation", "remove",
    }
    check(direct_flush_methods == expected_direct_flush_methods,
          ("SessionStore direct flush-method derivation drift", sorted(direct_flush_methods)))
    check(direct_turn_write_methods == {
        "_load_turns", "append_turn", "complete_start", "complete_steer_active",
        "complete_steer_run", "remove",
    }, ("SessionStore turn-write method derivation drift", sorted(direct_turn_write_methods)))
    write_reaching = {"flush", "_write_turns"}
    while True:
        expanded = set(write_reaching)
        for name, calls in self_calls.items():
            if calls & write_reaching:
                expanded.add(name)
        if expanded == write_reaching:
            break
        write_reaching = expanded
    expected_write_reaching = expected_direct_flush_methods | {
        "__init__", "load", "_load_turns", "_write_turns", "flush",
    }
    check(write_reaching == expected_write_reaching,
          ("SessionStore transitive write-capable method closure drift", sorted(write_reaching)))
    check('self.path = Path(data_dir) / "sessions.json"' in store_text,
          "SessionStore active path no longer bound to sessions.json")
    flush_writes = [node for node in ast.walk(store_methods["flush"])
                    if isinstance(node, ast.Call) and dotted(node.func) == "atomic_json"
                    and node.args and dotted(node.args[0]) == "self.path"]
    turn_writes = [node for node in ast.walk(store_methods["_write_turns"])
                   if isinstance(node, ast.Call) and dotted(node.func) == "atomic_bytes"
                   and node.args and dotted(node.args[0]) == "self.turn_path"]
    check(len(flush_writes) == 1 and len(turn_writes) == 1,
          "SessionStore internal flush/write primitive drift")
    derived_write_methods = write_reaching

    scan_files = [
        str(path.relative_to(ROOT))
        for path in sorted((ROOT / "v24/session").glob("*.py"))
        if not path.name.startswith("test_") and path.name != "store.py"
    ] + [
        "v24/ui/app.py", "v24/ui/session_app.py", "v24/ui/session_backend.py",
        "v24/ui/control.py", "v24/ui/real.py", "v27/ui_adapter.py",
    ]

    # Independent physical-file audit: inventory all atomic helper uses in the
    # production scan scope, prove the only active sessions.json replacements are
    # store flush and rollback restore, and pin drop-env deletion separately.
    atomic_calls = Counter()
    direct_file_writes = []
    physical_scan_files = list(dict.fromkeys(["v24/session/store.py", *scan_files, "v24/ui/env.py"]))
    for relative in physical_scan_files:
        tree = parse(relative)
        scan_parents = parent_map(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = dotted(node.func)
            if function_name in {"atomic_json", "atomic_bytes"} and node.args:
                owner = enclosing_function(node, scan_parents)
                atomic_calls[(relative, owner, function_name, ast.unparse(node.args[0]))] += 1
            write_method = node.func.attr if isinstance(node.func, ast.Attribute) else ""
            if ((write_method in {"write_text", "write_bytes", "unlink"} or function_name in {"os.replace", "os.remove"})
                    and any(isinstance(child, ast.Constant) and child.value == "sessions.json"
                            for child in ast.walk(node))):
                direct_file_writes.append((relative, node.lineno, ast.unparse(node)))
    expected_atomic_calls = Counter({
        ("v24/session/store.py", "atomic_json", "atomic_bytes", "path"): 1,
        ("v24/session/store.py", "flush", "atomic_json", "self.path"): 1,
        ("v24/session/store.py", "_write_turns", "atomic_bytes", "self.turn_path"): 1,
        ("v24/session/store.py", "_migrate_v1", "atomic_bytes", "bak"): 1,
        ("v24/session/store.py", "_migrate_v1", "atomic_bytes", "turn_bak"): 1,
        ("v24/session/rollback.py", "archive_v2", "atomic_json", "target / 'manifest.json'"): 1,
        ("v24/session/rollback.py", "restore_v1", "atomic_bytes", "data_dir / 'sessions.json'"): 1,
        ("v24/session/rollback.py", "restore_v1", "atomic_bytes", "data_dir / 'turns.jsonl'"): 1,
    })
    check(atomic_calls == expected_atomic_calls,
          ("physical atomic-write helper inventory drift",
           sorted((atomic_calls - expected_atomic_calls).items()),
           sorted((expected_atomic_calls - atomic_calls).items())))
    check(not direct_file_writes,
          ("unclassified direct sessions.json file write", direct_file_writes))
    env_tree = parse("v24/ui/env.py")
    env_parents = parent_map(env_tree)
    drop_unlinks = [node for node in ast.walk(env_tree)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "unlink"
                    and enclosing_function(node, env_parents) == "drop_env"]
    env_text = (ROOT / "v24/ui/env.py").read_text(encoding="utf-8")
    check(len(drop_unlinks) == 1
          and 'for name in ("loaded.json", "journal.jsonl", "sessions.json", "turns.jsonl")' in env_text,
          "drop-env sessions.json deletion shape drift")

    production_write_calls = Counter()
    for relative in scan_files:
        tree = parse(relative)
        scan_parents = parent_map(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            owner = enclosing_function(node, scan_parents)
            constructor = dotted(node.func) or ""
            if constructor.endswith("SessionStore"):
                # Construction performs load(); load can repair turns or migrate v1,
                # so composition is itself part of the write-capable surface.
                production_write_calls[(relative, owner, "<init>")] += 1
                continue
            if not isinstance(node.func, ast.Attribute):
                continue
            if not store_receiver(node.func.value):
                continue
            method = node.func.attr
            if method in derived_write_methods:
                production_write_calls[(relative, owner, method)] += 1
    expected_production_write_calls = Counter({
        ("v24/session/driver.py", "_try_quiesce", "flush"): 1,
        ("v24/session/service.py", "build", "<init>"): 1,
        ("v24/session/service.py", "_cancel_owner", "begin_command"): 1,
        ("v24/session/service.py", "_cancel_owner", "complete_command"): 5,
        ("v24/session/service.py", "_cancel_owner", "freeze_command"): 1,
        ("v24/session/service.py", "_close_session_owner", "remove"): 1,
        ("v24/session/service.py", "_deferred", "freeze_deferred"): 1,
        ("v24/session/service.py", "_freeze_recovery_pending", "freeze_command"): 1,
        ("v24/session/service.py", "_freeze_recovery_pending", "freeze_deferred"): 1,
        ("v24/session/service.py", "_recover_start", "complete_start"): 1,
        ("v24/session/service.py", "_reject_command", "begin_command"): 1,
        ("v24/session/service.py", "_reject_command", "complete_command"): 1,
        ("v24/session/service.py", "_respond_owner", "begin_command"): 1,
        ("v24/session/service.py", "_respond_owner", "complete_command"): 2,
        ("v24/session/service.py", "_start_owner", "begin_start"): 1,
        ("v24/session/service.py", "_start_owner", "complete_start"): 1,
        ("v24/session/service.py", "_steer_locked", "begin_command"): 2,
        ("v24/session/service.py", "_steer_locked", "complete_command"): 1,
        ("v24/session/service.py", "_steer_locked", "complete_steer_active"): 1,
        ("v24/session/service.py", "_steer_locked", "complete_steer_run"): 1,
        ("v24/session/service.py", "_steer_locked", "freeze_command"): 4,
        ("v24/ui/app.py", "_initialize", "<init>"): 2,
        ("v24/ui/app.py", "_reclaim", "remove"): 1,
        ("v24/ui/app.py", "_turn", "append_turn"): 1,
        ("v24/ui/app.py", "close", "flush"): 1,
        ("v24/ui/app.py", "close_conversation", "remove"): 2,
        ("v24/ui/app.py", "command", "bind"): 1,
        ("v24/ui/app.py", "detach", "detach"): 1,
        ("v24/ui/app.py", "new", "flush"): 1,
        ("v24/ui/app.py", "new", "new_conversation"): 1,
        ("v24/ui/app.py", "resume", "detach"): 1,
        ("v24/ui/app.py", "resume", "flush"): 1,
        ("v24/ui/real.py", "_compose_cli_service", "<init>"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "append_turn"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "flush"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "new_conversation"): 1,
        ("v27/ui_adapter.py", "_record_command_generation", "flush"): 1,
        ("v27/ui_adapter.py", "close_session", "remove"): 1,
        ("v27/ui_adapter.py", "respond", "append_turn"): 1,
    })
    check(production_write_calls == expected_production_write_calls,
          ("full production SessionStore write-call inventory drift",
           sorted((production_write_calls - expected_production_write_calls).items()),
           sorted((expected_production_write_calls - production_write_calls).items())))

    legacy_app_write_keys = {
        ("v24/ui/app.py", "command", "bind"),
        ("v24/ui/app.py", "resume", "detach"),
        ("v24/ui/app.py", "resume", "flush"),
        ("v24/ui/app.py", "detach", "detach"),
    }
    v27_audited_write_keys = {
        ("v27/ui_adapter.py", "_mirror_run", "new_conversation"),
        ("v27/ui_adapter.py", "_mirror_run", "flush"),
        ("v27/ui_adapter.py", "_mirror_run", "append_turn"),
        ("v27/ui_adapter.py", "_record_command_generation", "flush"),
    }
    write_call_classifications = {}
    for key in expected_production_write_calls:
        relative, owner, method = key
        if key in v27_audited_write_keys:
            classification = "V27 audited mirror"
        elif key in legacy_app_write_keys or relative in {"v24/session/driver.py", "v24/session/service.py"}:
            classification = "legacy frozen compatibility"
        elif relative in {"v24/ui/app.py", "v24/ui/real.py", "v27/ui_adapter.py"}:
            classification = "UI-local lifecycle/presentation mirror"
        else:
            classification = "unclassified"
        write_call_classifications[key] = classification
    unclassified_write_calls = sorted(key for key, value in write_call_classifications.items()
                                      if value == "unclassified")
    check(not unclassified_write_calls,
          ("write-capable SessionStore call escaped compatibility classification", unclassified_write_calls))
    check(set(write_call_classifications.values()) == {
        "legacy frozen compatibility", "UI-local lifecycle/presentation mirror", "V27 audited mirror",
    }, "write-surface compatibility categories drifted")

    v27_control_writes = sorted(
        (owner, method) for (relative, owner, method), count in production_write_calls.items()
        if relative == "v27/ui_adapter.py" and method in control_store_methods and count
    )
    check(not v27_control_writes,
          ("V27 control-authority write in full store surface", v27_control_writes))

    # Direct mutable-row escape analysis.  Store lookups return mutable row/receipt
    # objects, so write-method call inventory alone is insufficient.  Track those
    # references through simple aliases and distinguish `dict(row)` shallow copies:
    # first-level copy writes are local evidence construction, while nested copy
    # mutation is rejected outright because it can still mutate store-owned objects.
    row_mutations = Counter()
    copy_mutations = Counter()
    nested_copy_mutations = []
    store_attribute_mutations = Counter()
    for relative in scan_files:
        tree = parse(relative)
        scan_parents = parent_map(tree)
        functions = [node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for function in functions:
            direct, copies, nested = scan_store_reference_function(function)
            for _line, _operation, field, _expression in direct:
                row_mutations[(relative, function.name, field)] += 1
            for _line, _operation, field, _expression in copies:
                copy_mutations[(relative, function.name, field)] += 1
            nested_copy_mutations.extend((relative, function.name, row) for row in nested)
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                targets = [node.target]
            for target in targets:
                if (isinstance(target, ast.Attribute) and store_receiver(target.value)
                        and target.attr in {"active_conversation_id", "active_session_id", "sessions", "conversations", "turns"}):
                    store_attribute_mutations[(relative, enclosing_function(node, scan_parents), target.attr)] += 1
    check(not nested_copy_mutations,
          ("nested mutation through shallow-copy may bypass SessionStore verbs", nested_copy_mutations))
    expected_copy_mutations = Counter({
        ("v24/session/service.py", "_cancel_owner", "state"): 1,
        ("v24/session/service.py", "_cancel_owner", "pending_intent"): 1,
        ("v24/session/service.py", "_cancel_owner", "active_run_id"): 1,
    })
    check(copy_mutations == expected_copy_mutations,
          ("local shallow-copy mutation inventory drift",
           sorted((copy_mutations - expected_copy_mutations).items()),
           sorted((expected_copy_mutations - copy_mutations).items())))
    expected_row_mutations = Counter({
        ("v24/ui/app.py", "new", "pop:setup_incomplete"): 1,
        ("v24/ui/app.py", "resume", "active_binding"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "bindings"): 2,
        ("v27/ui_adapter.py", "_mirror_run", "active_binding"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "active_run_id"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "run_no"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "state"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "session_revision"): 1,
        ("v27/ui_adapter.py", "_record_command_generation", "v27_command_generations"): 1,
    })
    check(row_mutations == expected_row_mutations,
          ("direct SessionStore row-mutation inventory drift",
           sorted((row_mutations - expected_row_mutations).items()),
           sorted((expected_row_mutations - row_mutations).items())))
    expected_store_attribute_mutations = Counter({
        ("v24/ui/app.py", "resume", "active_conversation_id"): 1,
        ("v27/ui_adapter.py", "_mirror_run", "active_conversation_id"): 1,
    })
    check(store_attribute_mutations == expected_store_attribute_mutations,
          ("direct SessionStore attribute-mutation inventory drift",
           sorted((store_attribute_mutations - expected_store_attribute_mutations).items()),
           sorted((expected_store_attribute_mutations - store_attribute_mutations).items())))

    legacy_imports = {}
    for relative in ("v24/ui/app.py", "v24/ui/real.py", "v24/ui/session_backend.py",
                     "v24/ui/session_app.py", "v24/ui/control.py", "v27/ui_adapter.py"):
        tree = parse(relative)
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(("v24.session", "v24.ui.sessions")):
                found.add(ast.unparse(node))
            elif isinstance(node, ast.Import) and any(alias.name.startswith(("v24.session", "v24.ui.sessions")) for alias in node.names):
                found.add(ast.unparse(node))
        legacy_imports[relative] = found
    check(legacy_imports == {
        "v24/ui/app.py": {"from v24.ui.sessions import SessionStore, TERMINAL", "from v24.session.service import SessionService"},
        "v24/ui/real.py": {"from v24.ui.sessions import SessionStore"},
        "v24/ui/session_backend.py": {"from v24.session.models import StartResult"},
        "v24/ui/session_app.py": set(),
        "v24/ui/control.py": set(),
        "v27/ui_adapter.py": set(),
    }, ("legacy session import boundary drift", legacy_imports))

    control_fields = {"bindings", "active_binding", "active_run_id", "active_conversation_id", "active_session_id"}
    v27_binding_mutations = Counter()
    v27_generation_mutations = Counter()
    for (relative, owner, field), count in row_mutations.items():
        if relative != "v27/ui_adapter.py":
            continue
        if field in control_fields:
            v27_binding_mutations[(owner, field)] += count
        if field == "v27_command_generations":
            v27_generation_mutations[(owner, field)] += count
    for (relative, owner, field), count in store_attribute_mutations.items():
        if relative == "v27/ui_adapter.py" and field in control_fields:
            v27_binding_mutations[(owner, field)] += count
    binding_escapes = sorted((owner, field) for (owner, field), count in v27_binding_mutations.items()
                             if owner != "_mirror_run" and count)
    generation_escapes = sorted((owner, field) for (owner, field), count in v27_generation_mutations.items()
                                if owner != "_record_command_generation" and count)
    check(not binding_escapes, ("binding-shaped presentation mirror escaped _mirror_run", binding_escapes))
    check(not generation_escapes,
          ("command-generation metadata escaped _record_command_generation", generation_escapes))
    check(v27_generation_mutations == Counter({("_record_command_generation", "v27_command_generations"): 1}),
          ("command-generation mirror mutation inventory drift", v27_generation_mutations))
    check(v27_binding_mutations[("_mirror_run", "bindings")] == 2
          and v27_binding_mutations[("_mirror_run", "active_binding")] == 1
          and v27_binding_mutations[("_mirror_run", "active_run_id")] == 1
          and v27_binding_mutations[("_mirror_run", "active_conversation_id")] == 1,
          ("binding-shaped mirror mutation inventory drift", v27_binding_mutations))
    print("[passed] m4_compatibility_closure_and_mirror_boundary")


def test_v27_static_boundary():
    files = [
        "v27/ui_adapter.py", "v27/runtime/worker.py", "v27/runtime/attempt.py",
        "v27/runtime/delivery.py", "v27/runtime/incarnation.py",
        "v27/runtime/start_stop_fence.py", "v27/runtime/terminal_barrier.py",
        "v27/adapters/v24_commands.py", "v27/adapters/v24_queries.py",
        "v27/adapters/v24_driver.py", "v27/adapters/contracts.py",
    ]
    sql_re = re.compile(r"^\s*(?:SELECT|INSERT|UPDATE|DELETE|WITH|CREATE|DROP|ALTER)\b", re.I)
    offenders = []
    for relative in files:
        tree = parse(relative)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in node.names]
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.append(node.module)
                if any(name.split(".")[0] in {"psycopg", "psycopg2", "pg8000", "asyncpg", "sqlite3"}
                       for name in names):
                    offenders.append((relative, node.lineno, "database import"))
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute) and node.func.attr in {"cursor", "execute", "executemany", "raw"}:
                    offenders.append((relative, node.lineno, "cursor/raw execution call"))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and sql_re.match(node.value):
                offenders.append((relative, node.lineno, "raw SQL string"))
    check(not offenders, ("V27 adapter/runtime database boundary violation", offenders))
    print("[passed] m4_v27_static_boundary")


def test_docs_manifest_runner_and_frozen_governance(inventory):
    matrix = (ROOT / "docs/reviews/v24-ui-conformance-matrix-2026-11-01.md").read_text(encoding="utf-8")
    ledger = (ROOT / "docs/reviews/v24-ui-deviation-ledger-2026-11-01.md").read_text(encoding="utf-8")
    kernel_readme = (ROOT / "v24/kernel/README.md").read_text(encoding="utf-8")
    ui_readme = (ROOT / "v24/ui/README.md").read_text(encoding="utf-8")
    for milestone in ("M0", "M1", "M2", "M3", "M4"):
        check(f"Kernel boundary {milestone}" in matrix, ("matrix missing milestone", milestone))
    matrix_requirements = [
        "journal minimality", "48/48", "deprecated-control-plane",
        "V27 joint", "sessions.json", "no second mutating authority",
        "service-shaped UI/CLI compatibility composition", "resume-token/run resolution",
        "post-M4 UI redesign work", "Full store write surface", "payload and claim projections",
        "fixed AST-scanned production/UI/V27 file set", "historical pre-reinforcement evidence",
        "Final acceptance for the current source state awaits the coordinator",
        "JOURNAL_M4_SHA256` exact byte pin",
    ]
    for needle in matrix_requirements:
        check(needle in matrix, ("matrix missing M4 evidence", needle))
    ledger_requirements = [
        "plan §0.3 clarification 1: session_steer carries successor input/budget",
        "plan §0.3 clarification 2: composite run-identity plus generation fencing",
        "plan §0.3 clarification 3: outer session_commands receipt table",
        "plan §0.3 clarification 4: terminal drain is a V27 barrier predicate",
        "plan §0.3 clarification 5: recovery cursor timing deviation",
        "plan §0.3 clarification 6: V27 N2 and V24 M3 are joint gates",
        "frozen governance change",
        "schema migration/drift operations facts",
        "V27 N2 joint-gate boundary",
        "service-shaped UI/CLI compatibility composition", "post-M4 UI redesign work",
        "Secret/token journal rejection is fail-closed input hygiene",
        "Static write-surface evidence and stale-receipt scope are deliberately narrow",
        "final acceptance for the current source state awaits the coordinator",
        "JOURNAL_M4_SHA256` for host-only secret/token hardening",
    ]
    for needle in ledger_requirements:
        check(needle in ledger, ("ledger missing required deviation", needle))
    for text in ("journal minimality", "48 commands", "deprecated-control-plane",
                "service-shaped UI/CLI compatibility composition", "resume-token/run resolution",
                "post-M4 UI redesign work", "historical pre-reinforcement evidence",
                "Final acceptance for the current source state awaits the coordinator",
                "JOURNAL_M4_SHA256"):
        check(text in kernel_readme, ("kernel README missing closeout fact", text))
    for text in ("kernel-boundary M4", "48 commands", "supersedes the historical session-control M4",
                "service-shaped UI/CLI compatibility composition", "resume-token/run resolution",
                "post-M4 UI redesign work", "historical pre-reinforcement evidence",
                "Final acceptance for the current source state awaits the coordinator",
                "fixed AST-scanned production/UI/V27 file set", "payload and claim projections"):
        check(text in ui_readme, ("UI README missing scoped closeout fact", text))

    runner = load_runner()
    check(len(runner.CHECKS) == 48, "authoritative runner count is not 48")
    kernel_entries = [(index, argv[0]) for index, (_group, argv, _code, _last) in enumerate(runner.CHECKS, 1)
                      if _group == "kernel"]
    check(kernel_entries[-1] == (14, "v24/kernel/test_m4_closeout.py"),
          ("M4 closeout is not immediately after M3 kernel tests", kernel_entries))
    check(runner.CHECKS[13][0] == "kernel" and runner.CHECKS[13][1] == ["v24/kernel/test_m4_closeout.py"],
          "M4 closeout runner position mismatch")
    runner_text = (ROOT / "v24/ui/run_m4_checks.py").read_text(encoding="utf-8")
    for needle in ("[SKIP]", "source_drift", "milestone_acceptance", "len(CHECKS) == 48"):
        check(needle in runner_text, ("runner receipt governance missing", needle))

    manifest = json.loads((ROOT / "v24/ui/m4_source_manifest.json").read_text(encoding="utf-8"))
    include = manifest["include"]
    for needle in (
        "v24/kernel/*.py", "v24/session/*.py", "v24/host/db.py", "v24/host/worker.py",
        "v24/host/journal.py", "v24/host/deepseek.py", "v24/host/test_worker_phases.py",
        "v24/s13/test_wiring.py", "v24/ui/real.py", "v24/ui/test_ui_gate.py",
        "v24/ui/session_backend.py", "v24/ui/run_m4_checks.py", "v24/ui/test_m4_checks.py",
        "v24/sql/**", "v24/load.py", "v24/s1/setup_db.py", "v24/ui/m4_source_manifest.json",
    ):
        check(needle in include, ("source manifest omission", needle))
    hashed = runner.source_hashes(ROOT, manifest)
    for needle in (
        "v24/kernel/test_m4_closeout.py", "v24/host/journal.py", "v24/host/deepseek.py", "v24/host/test_worker_phases.py",
        "v24/s13/test_wiring.py", "v24/host/worker.py", "v24/ui/real.py",
        "v24/ui/test_ui_gate.py", "v24/session/service.py",
    ):
        check(needle in hashed and hashed[needle], ("changed file not hashed by manifest", needle))

    check(inventory["sources"]["canonical_order_equals_load_order"], "SQL canonical/load order drift")
    check(len(inventory["sources"]["sql_files"]) == 13, "M2 13-file SQL inventory missing")
    frozen = {(row["path"], row["category"]) for row in inventory["frozen_baseline_positions"]}
    required_frozen = {
        ("v24/cordis/dp4/test_closeout.py", "sql_hash_map"),
        ("v24/cordis/dp5/test_boundaries.py", "sql_hash_map"),
        ("v24/cordis/dp6/test_boundaries.py", "sql_hash_map"),
        ("v24/load.py", "canonical_order"),
        ("v24/load.py", "sql_load_order"),
        ("v24/s1/setup_db.py", "expected_tables"),
        ("v24/s1/setup_db.py", "expected_canonical"),
        ("v24/ui/env.py", "env_fingerprint"),
        ("v24/ui/run_m4_checks.py", "m4_command_count"),
        ("v24/ui/test_m4_checks.py", "m4_exact_count"),
        ("v24/ui/m4_source_manifest.json", "source_manifest_include"),
        ("v24/s13/test_wiring.py", "journal_m4_hash"),
    }
    check(required_frozen <= frozen, ("frozen governance positions missing", sorted(required_frozen - frozen)))
    print("[passed] m4_docs_manifest_runner_and_frozen_governance")


def main():
    inventory = build_inventory(ROOT)
    for test in (
        test_journal_minimal_projection_and_debt,
        test_v27_static_boundary,
    ):
        test()
    test_compatibility_closure_and_mirror_boundary(inventory)
    test_docs_manifest_runner_and_frozen_governance(inventory)
    print("[passed] v24 kernel M4 closeout; cases=4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
