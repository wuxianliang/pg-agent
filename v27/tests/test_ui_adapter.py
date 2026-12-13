#!/usr/bin/env python3
"""Standalone N2 UI/CLI compatibility facade gate."""
from __future__ import annotations

import json
import re
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope, setup_db  # noqa: E402
from v24.ui.control import AgentRuntime, build_v27_ui_composition  # noqa: E402
from v24.ui.env import UiEnv  # noqa: E402
from v24.ui.fake import ScriptedUiAdapter  # noqa: E402
from v24.ui.session_backend import AgentRuntimeBackend  # noqa: E402
from v24.ui.sessions import SessionStore  # noqa: E402
from v27.adapters.v24_commands import ScopeResolutionError  # noqa: E402
from v27.providers.v24_model import V24ModelGateway  # noqa: E402
from v27.ui_adapter import V27UiKernelBackend, compose_ui_service  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


class ThreadRecordingGateway:
    def __init__(self, inner):
        self.inner = inner
        self.dispatches = []
        self.contexts = []
        self.send_threads = []

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def contract(self):
        return self.inner.contract()

    def capabilities(self):
        return self.inner.capabilities()

    def start(self, *args, **kwargs):
        return self.inner.start(*args, **kwargs)

    def send(self, owner, dispatch, *, context=None):
        self.dispatches.append(dispatch)
        self.contexts.append(dispatch.context)
        self.send_threads.append(threading.get_ident())
        return self.inner.send(owner, dispatch, context=context)


class Harness:
    def __init__(self, fixture, root: Path, label: str, script):
        self.root = root
        self.label = label
        self.data = (root / "data").resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.data.mkdir(exist_ok=True)
        self.data.chmod(0o700)
        for name in ("workspace", "spawn", "spill"):
            (self.data / name).mkdir(exist_ok=True)
        readme = self.data / "workspace" / "README.md"
        if not readme.exists():
            readme.write_text("# fixture\n", encoding="utf-8")
        self.env = UiEnv(
            ROOT, self.data, "v27n2", self.data, 1,
            fixture.role_dsn("admin"), fixture.role_dsn("admin"), fixture.role_dsn("service"),
            self.data / "journal.jsonl", self.data / "spawn", self.data / "workspace",
            self.data / "spill", ROOT / "v24/ui/skills",
        )
        self.adapter = ScriptedUiAdapter(script)
        self.runtime = AgentRuntime(self.env, mode="fake", adapter=self.adapter)
        self.legacy_backend = AgentRuntimeBackend(self.runtime, self.env, mode="fake", toolset="read")
        self.backend = V27UiKernelBackend(self.runtime, self.legacy_backend)
        self.composition = build_v27_ui_composition(
            self.runtime, driver=self.legacy_backend, mode="fake", toolset="read",
            workspace_root=str(self.env.workspace_root), limits=self.runtime.limits,
        )
        self.store = SessionStore(self.data, read_run=self.runtime.run)
        self.gateway = ThreadRecordingGateway(V24ModelGateway())
        self.service = compose_ui_service(
            store=self.store, backend=self.backend, composition=self.composition,
            gateway=self.gateway, mode="fake", toolset="read", skills_block="",
        )
        self.finish_threads = []
        original_finish = self.service.worker.finish_dispatch

        def finish_spy(prepared, result):
            self.finish_threads.append(threading.get_ident())
            return original_finish(prepared, result)

        self.service.worker.finish_dispatch = finish_spy

    def pump(self, predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.service.tick()
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError(self.label + " did not converge")

    def close(self):
        self.service.close()


def start(service, key="start-1", text="hello"):
    return service.start({
        "message": text,
        "request_key": key,
        "workspace_root": str(service.backend.runtime.env.workspace_root),
        "toolset": "read",
    }, include_resume_token=True)


def test_vectors_and_static_inventory():
    vectors = json.loads((HERE / "vectors" / "ui_adapter_golden.json").read_text(encoding="utf-8"))
    check(vectors["format"] == "v27-ui-adapter-n2-vectors-1", "ui adapter vector format")
    source = (ROOT / "v27" / "ui_adapter.py").read_text(encoding="utf-8")
    provider = (ROOT / "v27" / "providers" / "v24_model.py").read_text(encoding="utf-8")
    forbidden = re.compile(r"psycopg|\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|HostDB\(|session_import_binding", re.I)
    check(forbidden.search(source) is None, "ui adapter has raw SQL/DB/shadow import")
    check(forbidden.search(provider) is None, "provider has raw SQL/DB")
    check(re.search(r"(?m)^\s*(?:import|from)\s+(?:socket|urllib|requests)\b", source) is None,
          "ui adapter imports network")
    check("DEEPSEEK_API_KEY" not in source + provider and "OPENAI_API_KEY" not in source + provider,
          "secret environment surface in adapter")
    print("[passed] ui adapter static inventory")


def test_lifecycle_successor_and_read_verbs(h: Harness):
    vectors = json.loads((HERE / "vectors" / "ui_adapter_golden.json").read_text(encoding="utf-8"))
    for verb in vectors["six_verbs"]:
        check(callable(getattr(h.service, verb, None)), "missing six-verb method " + verb)
    for verb in vectors["legacy_mutating_methods_absent_from_facade_backend"]:
        check(not hasattr(h.service.backend, verb), "facade backend exposes legacy mutator " + verb)

    result = start(h.service)
    check(result.get("ok") and result.get("session_id") and result.get("run_id"), f"start failed: {result}")
    check(result.get("resume_token"), "resume token missing")
    sid, first_run = result["session_id"], result["run_id"]
    check(len(h.adapter.calls) == 0, "start synchronously dispatched provider IO")
    busy = h.service.steer({"session_id": sid, "expected_run_id": first_run, "message": "too early",
                            "request_key": "steer-early"}, require_history=True)
    check(busy.get("error", {}).get("code") == "session_busy" and busy["error"].get("retryable") is True,
          f"pre-seed steer admission wrong: {busy}")

    h.pump(lambda: h.service.snapshot(sid).get("status") == "waiting")
    presentation = h.service.presentation(sid, first_run)
    interaction = (presentation.get("run", {}).get("interaction") or {})
    check(interaction.get("interaction_id"), "waiting interaction missing")
    check((presentation.get("interaction_payload") or {}).get("prompt") == "continue?", "interaction payload missing")

    mismatch = h.service.respond({"session_id": sid, "interaction_id": "00000000-0000-0000-0000-000000000000",
                                  "response": "yes", "request_key": "respond-mismatch"})
    check(not mismatch.get("ok"), "interaction mismatch accepted")
    response = {"session_id": sid, "interaction_id": interaction["interaction_id"],
                "response": "yes", "request_key": "respond-1"}
    answered = h.service.respond(response)
    check(answered.get("ok") and answered.get("disposition") == "committed", f"respond failed: {answered}")
    h.pump(lambda: h.service.snapshot(sid).get("status") == "completed")
    replay = h.service.respond(response)
    check(replay.get("ok") and replay.get("disposition") == "replay", f"respond replay wrong: {replay}")
    check(len(h.adapter.calls) == 2, "respond replay repeated provider IO")

    read = h.service.poll({"session_id": sid})
    check(read.get("ok") and read.get("disposition") == "committed" and read.get("cursor"), f"poll failed: {read}")
    waited = h.service.wait({"session_id": sid, "cursor": read["cursor"], "timeout_ms": 0})
    check(waited.get("ok") and waited.get("wake", {}).get("reason") in {"terminal", "none"}, f"wait failed: {waited}")

    steered = h.service.steer({"session_id": sid, "expected_run_id": first_run,
                               "message": "continue", "request_key": "steer-successor"}, require_history=True)
    check(steered.get("ok") and steered.get("run_id") != first_run, f"terminal successor failed: {steered}")
    binding = h.service.queries.resolve_session(h.service.principal, sid)
    check(binding is not None and int(binding.binding_generation) == 2, "binding generation did not advance")
    h.pump(lambda: h.service.snapshot(sid).get("status") == "completed")
    check(len(h.adapter.calls) == 3, "successor was not driven exactly once")
    check(len(h.gateway.contexts) == 3 and all(context is not None for context in h.gateway.contexts),
          "UI async dispatch did not carry immutable context")
    check(all(context.principal_ref == h.service.principal for context in h.gateway.contexts),
          "UI admission principal differed from composition principal")
    check(all(context.identity == dispatch.identity for context, dispatch in zip(h.gateway.contexts, h.gateway.dispatches)),
          "UI context identity did not exactly match dispatch identity")
    check(h.gateway.send_threads and all(ident != h.service.owner for ident in h.gateway.send_threads),
          "provider send did not execute on the IO thread")
    check(h.finish_threads and all(ident == h.service.owner for ident in h.finish_threads),
          "finish/settle did not return to the owner thread")
    check(all(context.serializable is False and context.same_process_only is True for context in h.gateway.contexts),
          "UI context lost same-process non-serializable authority markers")

    endpoint = h.service.provisioner.endpoint_for(sid)
    expected_catalog = h.service.provisioner.catalog_for(sid)
    try:
        h.service.resolver.resolve(h.service.principal, endpoint, None)
    except ScopeResolutionError as exc:
        check(exc.code == "config_unknown", "missing catalog error mismatch")
    else:
        raise AssertionError("missing catalog accepted")
    changed = dict(expected_catalog)
    changed["toolset"] = "write"
    try:
        h.service.resolver.resolve(h.service.principal, endpoint, changed)
    except ScopeResolutionError as exc:
        check(exc.code == "config_unknown", "catalog mismatch error mismatch")
    else:
        raise AssertionError("catalog mismatch accepted")
    print("[passed] ui lifecycle waiting respond terminal successor reads")


def test_cold_start_explicit_reattach(fixture, root: Path):
    first = Harness(fixture, root, "cold-first", [{"kind": "final", "text": "cold done"}])
    result = start(first.service, "cold-start", "cold")
    check(result.get("ok"), f"cold start failed: {result}")
    sid = result["session_id"]
    first.close()

    second = Harness(fixture, root, "cold-second", [{"kind": "final", "text": "cold done"}])
    try:
        attached = second.service.recover_session(sid)
        check(attached is not None and attached["binding"] is not None, "explicit cold reattach failed")
        check(second.service.snapshot(sid).get("status") == "running", "cold snapshot missing before drive")
        second.pump(lambda: second.service.snapshot(sid).get("status") == "completed")
        check(len(second.adapter.calls) == 1, "cold reattach did not resume original effect exactly once")
        read = second.service.poll({"session_id": sid})
        check(read.get("ok") and read.get("snapshot", {}).get("status") == "completed", "cold readback failed")
    finally:
        second.close()
    print("[passed] cold start lazy reattach")


def test_ui_shutdown_with_inflight_closes_worker(fixture, root: Path):
    h = Harness(fixture, root, "shutdown-inflight", [{"kind": "final", "text": "done"}])
    result = start(h.service, "shutdown-start", "hello")
    check(result.get("ok"), f"shutdown start failed: {result}")
    sid = result["session_id"]
    entered = threading.Event()
    release = threading.Event()
    original_send = h.gateway.send

    def blocking_send(owner, dispatch, *, context=None):
        entered.set()
        release.wait(5)
        return original_send(owner, dispatch, context=context)

    h.gateway.send = blocking_send
    h.service.tick()
    check(entered.wait(2), "UI shutdown fixture did not reach in-flight provider send")
    flight = h.service._flights[sid]
    before = time.monotonic()
    h.service.close()
    check(time.monotonic() - before < 1.0, "UI close waited for in-flight provider IO")
    check(h.service.worker.reconcile_debt(), "UI close did not retain owner cleanup/uncertainty debt")
    check(flight.future.done() is False, "UI close unexpectedly waited for provider future")
    release.set()
    flight.future.result(timeout=2)
    print("[passed] ui shutdown with inflight closes worker and retains debt")


def test_ui_close_normalizes_completed_exceptional_flight(fixture, root: Path):
    h = Harness(fixture, root, "close-exceptional-flight", [{"kind": "final", "text": "done"}])
    result = start(h.service, "close-exception-start", "hello")
    check(result.get("ok"), f"close-exception start failed: {result}")
    sid = result["session_id"]

    def raising_send(owner, dispatch, *, context=None):
        raise RuntimeError("scripted send exception")

    h.gateway.send = raising_send
    h.service.tick()
    flight = h.service._flights[sid]
    try:
        flight.future.result(timeout=2)
    except RuntimeError as exc:
        check(str(exc) == "scripted send exception", "unexpected exceptional-flight failure")
    else:
        raise AssertionError("exceptional flight did not preserve scripted send exception")
    check(flight.future.done(), "exceptional flight did not complete before close")
    h.service.close()
    check(h.service._closed, "UI close did not complete after exceptional flight")
    check(h.service.worker.reconcile_debt(), "exceptional flight close did not retain uncertainty debt")
    print("[passed] ui close normalizes completed exceptional flight")


def test_ui_close_settlement_failure_still_closes_worker(fixture, root: Path):
    h = Harness(fixture, root, "close-settlement-failure", [{"kind": "final", "text": "done"}])
    result = start(h.service, "close-settlement-start", "hello")
    check(result.get("ok"), f"close-settlement start failed: {result}")
    sid = result["session_id"]

    def failing_complete(*args, **kwargs):
        raise RuntimeError("scripted settlement failure")

    send_calls = []

    def raising_send(owner, dispatch, *, context=None):
        send_calls.append(dispatch.identity.attempt_id)
        raise RuntimeError("scripted send exception")

    h.gateway.send = raising_send
    h.service.worker.driver.complete = failing_complete
    recorded = []
    original_record = h.service.worker.record_shutdown_debt

    def record_spy(owner_key, *, reason, error_type):
        recorded.append((owner_key, reason, error_type))
        return original_record(owner_key, reason=reason, error_type=error_type)

    h.service.worker.record_shutdown_debt = record_spy
    closed = []
    original_close = h.gateway.close

    def close_spy(owner, *, context=None):
        closed.append(owner.owner_key)
        return original_close(owner, context=context)

    h.gateway.close = close_spy
    backend_closed = []
    original_backend_close = h.service.backend.close

    def backend_close_spy():
        backend_closed.append(True)
        return original_backend_close()

    h.service.backend.close = backend_close_spy
    h.service.tick()
    flight = h.service._flights[sid]
    try:
        flight.future.result(timeout=2)
    except RuntimeError as exc:
        check(str(exc) == "scripted send exception", "unexpected settlement-fixture send failure")
    else:
        raise AssertionError("exceptional flight did not complete before close")
    h.service.close()
    check(h.service._closed, "UI close aborted after settlement failure")
    check(recorded and recorded[0][1:] == ("close_finish_failed", "RuntimeError"),
          "UI close did not invoke settlement-failure debt recording")
    check(h.service.worker.reconcile_debt(), "UI close did not retain final debt")
    check(any(item.get("reason") == "close_finish_failed"
              or any(row.get("reason") == "close_finish_failed" for row in item.get("failure_history", []))
              for item in h.service.worker.reconcile_debt().values()),
          "UI close lost settlement-failure audit reason")
    check(len(send_calls) == 1, "UI close repeated provider send after settlement failure")
    check(closed, "UI close skipped owner close after settlement failure")
    check(backend_closed, "UI close skipped backend close after settlement failure")
    print("[passed] ui close settlement failure still closes worker")


def main() -> int:
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise RuntimeError("network blocked by N2 UI adapter tripwire")

    socket.create_connection = blocked
    urllib.request.urlopen = blocked
    try:
        test_vectors_and_static_inventory()
        with server_helper_scope(), setup_db() as fixture, tempfile.TemporaryDirectory(prefix="v27-n2-ui-") as td:
            root = Path(td)
            h = Harness(fixture, root / "live", "live", [
                {"kind": "interaction", "payload": {"prompt": "continue?"}},
                {"kind": "final", "text": "answered"},
                {"kind": "final", "text": "successor"},
            ])
            try:
                test_lifecycle_successor_and_read_verbs(h)
            finally:
                h.close()
            cold_root = root / "cold"
            cold_root.mkdir()
            test_cold_start_explicit_reattach(fixture, cold_root)
            shutdown_root = root / "shutdown"
            shutdown_root.mkdir()
            test_ui_shutdown_with_inflight_closes_worker(fixture, shutdown_root)
            exceptional_root = root / "exceptional"
            exceptional_root.mkdir()
            test_ui_close_normalizes_completed_exceptional_flight(fixture, exceptional_root)
            settlement_root = root / "settlement"
            settlement_root.mkdir()
            test_ui_close_settlement_failure_still_closes_worker(fixture, settlement_root)
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N2 UI/CLI compatibility adapter; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
