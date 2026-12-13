#!/usr/bin/env python3
"""Standalone N1 same-process vertical-slice gate for V27."""
from __future__ import annotations

import hashlib
import json
import re
import socket
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.db import HostDB  # noqa: E402
from v24.host.journal import HostJournal  # noqa: E402
from v24.host.worker import HostCrash, HostWorker  # noqa: E402
from v24.kernel.bindings import HostSessionBindingPort  # noqa: E402
from v24.kernel.commands import HostCommandAdapter  # noqa: E402
from v24.kernel.driver import KernelDriverAdapter  # noqa: E402
from v24.kernel.queries import HostQueryAdapter  # noqa: E402
from v24.s1.setup_db import server_helper_scope, setup_db  # noqa: E402

from v27.adapters.v24_commands import StaticScopeResolver, V24SessionCommandAdapter, fixed_resolution  # noqa: E402
from v27.adapters.v24_driver import V24DriverPortAdapter  # noqa: E402
from v27.adapters.v24_queries import V24SessionQueryAdapter  # noqa: E402
from v27.providers.fake import FakeExecutorGateway, FakeModelAdapter  # noqa: E402
from v27.runtime.worker import RuntimeWorker, SessionControlAPI  # noqa: E402
from v27.session.models import (  # noqa: E402
    CancelRequest,
    PollRequest,
    RespondRequest,
    StartRequest,
    SteerRequest,
    WaitRequest,
    derive_session_id,
)

CASES = 0
BUDGET = {"steps": 8, "tokens": 4000, "tool_calls": 0, "wall_ms": 60000}
CATALOG = {"tools": []}
ENDPOINT = "fixture-endpoint"


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def principal_for(role: str) -> str:
    return str(uuid.UUID(hashlib.md5(role.encode("utf-8")).hexdigest()))


class KernelRuntime:
    def __init__(self, host, journal, worker):
        self.db = host
        self.journal = journal
        self.worker = worker

    def close(self):
        errors = []
        for obj in (self.journal, self.db):
            try:
                obj.close()
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise RuntimeError(str(errors[0]))


class ContextRecordingGateway:
    def __init__(self, inner):
        self.inner = inner
        self.dispatches = []
        self.contexts = []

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
        return self.inner.send(owner, dispatch, context=context)


class Harness:
    def __init__(self, fixture, root: Path, label: str, script, *, crash_after=None,
                 max_steps=16, gateway=None, publisher=None, existing_scope=None,
                 journal_path=None, principal=None, lease_ms=1000):
        self.fixture = fixture
        self.root = root
        self.label = label
        self.host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
        if existing_scope is None:
            scope = self.host.scope_control("create_root", None, {}, None, "v27-" + label)
            check(scope.get("disposition") == "committed", f"{label} scope create")
            self.scope_id = scope["emitted"][0]
        else:
            self.scope_id = str(existing_scope)
        self.principal = principal or principal_for(fixture.roles["admin"])
        if journal_path is None:
            journal_dir = root / label
            journal_dir.mkdir(mode=0o700)
            self.journal_path = journal_dir / "host.jsonl"
        else:
            self.journal_path = Path(journal_path)
        self.journal = HostJournal.open(self.journal_path)
        self.model = FakeModelAdapter(script)
        self.worker24 = HostWorker(
            self.host, self.journal, adapter=self.model,
            default_lease_ms=lease_ms, crash_after=crash_after,
        )
        self.kernel_runtime = KernelRuntime(self.host, self.journal, self.worker24)
        self.kernel_driver = KernelDriverAdapter(self.kernel_runtime)
        self.driver = V24DriverPortAdapter(self.kernel_driver)
        self.gateway = ContextRecordingGateway(gateway or FakeExecutorGateway())
        commands = V24SessionCommandAdapter(
            HostCommandAdapter(self.host),
            StaticScopeResolver({ENDPOINT: fixed_resolution(self.scope_id, None, CATALOG)}),
        )
        host_queries = HostQueryAdapter(self.host)
        queries = V24SessionQueryAdapter(HostSessionBindingPort(host_queries), host_queries)
        self.runtime = RuntimeWorker(
            self.driver, self.gateway, max_steps=max_steps,
            reconcile_limit=2,
        )
        self.runtime.publisher = publisher
        self.api = SessionControlAPI(commands, queries, self.runtime)

    def start_request(self, key: str, text: str = "hello") -> StartRequest:
        return StartRequest(
            principal=self.principal,
            client_session_key="client-" + self.label + "-" + key,
            input={"messages": [{"role": "user", "content": text}]},
            budget=dict(BUDGET),
            request_key="rk-" + self.label + "-" + key,
            endpoint=ENDPOINT,
            catalog=dict(CATALOG),
        )

    def close(self):
        self.runtime.close()


def active_generation(api: SessionControlAPI, principal: str, session_id: str):
    binding = api.queries.resolve_session(principal, session_id)
    return binding, str(binding.current_run_id), int(binding.run["driving_generation"])


def final_text(envelope):
    return ((envelope.snapshot or {}).get("result") or {}).get("final_text")


def test_happy_path_replay_cursor_and_terminal_successor(h: Harness):
    start = h.api.start(h.start_request("happy"))
    check(start.disposition == "committed" and start.ok, f"start failed: {start.to_mapping()}")
    session_id = start.session_id
    check(start.snapshot["status"] == "completed", "fake final did not reach terminal")
    check(final_text(start) == "done", "final text missing")
    check(start.delivery == "accepted", "start delivery was not accepted")
    check(h.gateway.send_count == 1, "fake executor did not send exactly once")
    check(start.cursor is not None and start.cursor.incarnation_id == h.runtime.incarnations.incarnation_id,
          "cursor missing current incarnation")

    replay = h.api.start(h.start_request("happy"))
    check(replay.disposition == "replay", "same key/payload did not replay")
    check(h.gateway.send_count == 1, "start replay re-sent provider IO")
    changed = h.start_request("happy")
    changed = type(changed)(
        principal=changed.principal, client_session_key=changed.client_session_key,
        input=changed.input, budget={**BUDGET, "tokens": 4001}, request_key=changed.request_key,
        endpoint=changed.endpoint, catalog=changed.catalog,
    )
    conflict = h.api.start(changed)
    check(conflict.disposition == "conflict" and conflict.error.code == "request_conflict",
          "same key changed payload did not conflict")
    other_key = h.start_request("happy")
    other_key = type(other_key)(
        principal=other_key.principal, client_session_key=other_key.client_session_key,
        input=other_key.input, budget=other_key.budget, request_key="rk-different",
        endpoint=other_key.endpoint, catalog=other_key.catalog,
    )
    exists = h.api.start(other_key)
    check(exists.disposition == "conflict" and exists.error.code == "session_exists",
          "existing client session did not produce session_exists")

    poll = h.api.poll(h.principal, PollRequest(session_id=session_id))
    check(poll.ok and poll.disposition == "committed", "initial poll failed")
    check(poll.cursor.after_event_seq >= 2, "authoritative events did not advance cursor")
    old_cursor = poll.cursor
    wait = h.api.wait(h.principal, WaitRequest(session_id=session_id, cursor=old_cursor, timeout_ms=0))
    check(wait.ok and wait.wake.ready and wait.wake.reason == "terminal", "terminal wait did not wake")

    binding = h.api.queries.resolve_session(h.principal, session_id)
    wrong = CancelRequest(
        session_id=session_id, expected_run_id=str(uuid.uuid4()),
        expected_generation=int(binding.run["driving_generation"]), request_key="rk-wrong-run",
    )
    stale = h.api.cancel(h.principal, wrong)
    check(stale.disposition == "stale" and stale.error.code == "stale_generation",
          "wrong run incarnation was not stale")

    steer = SteerRequest(
        session_id=session_id,
        instruction="continue in successor",
        expected_run_id=str(binding.current_run_id),
        expected_generation=int(binding.run["driving_generation"]),
        successor_input={"messages": [{"role": "user", "content": "successor"}]},
        successor_budget=dict(BUDGET),
        request_key="rk-terminal-steer",
    )
    succ = h.api.steer(h.principal, steer)
    check(succ.disposition == "committed", f"terminal steer failed: {succ.to_mapping()}")
    check(succ.run_id != str(binding.current_run_id) and succ.binding_generation == 2,
          "terminal successor did not switch binding atomically")
    check(succ.snapshot["status"] == "completed" and final_text(succ) == "done",
          "successor was not driven by fake executor")
    replay_succ = h.api.steer(h.principal, steer)
    check(replay_succ.disposition == "replay", "terminal steer same key/payload did not replay")
    check(h.gateway.send_count == 2, "terminal steer replay duplicated provider IO")
    check(len(h.gateway.contexts) == 2 and all(context is not None for context in h.gateway.contexts),
          "core dispatch did not carry immutable gateway context")
    check(all(context.principal_ref == h.principal for context in h.gateway.contexts),
          "core admission principal did not match authoritative command principal")
    check(all(context.identity == dispatch.identity for context, dispatch in zip(h.gateway.contexts, h.gateway.dispatches)),
          "core context identity did not exactly match captured dispatch identity")
    check(all(context.attempt_sequence >= 1 for context in h.gateway.contexts),
          "core context missing monotonic capture sequence")
    check(all(owner.contract_digest == h.runtime.provider_contract.digest and owner.catalog_digest is not None
              and owner.incarnation_id == h.runtime.incarnations.incarnation_id and owner.fence_digest is not None
              for owner in h.runtime._owners.values()),
          "core owner metadata missing contract/catalog/incarnation/fence digest")
    check(len(h.published) >= 2 and h.published[0] == h.published[1],
          "publication retry did not reuse the identical staged delta")
    first_owner = next(key for key in h.gateway.cleanup_owner_keys if key.endswith(":1"))
    check(h.gateway.cleanup_owner_keys.count(first_owner) == 1,
          "terminal teardown was not exactly-once deduped")
    check(sum(1 for owner in h.gateway.closed if owner.owner_key == first_owner) == 1,
          "terminal cleanup was not followed by exactly one close")
    check(first_owner not in h.runtime._owners, "closed first owner was not evicted")
    check(not h.runtime._owners and not h.runtime._trackers,
          "successful terminal successors did not evict owner/tracker lifecycle state")
    check(not h.runtime.reconcile_debt(), "successful terminal close retained reconcile debt")

    redirected = h.api.poll(h.principal, PollRequest(session_id=session_id, cursor=old_cursor))
    check(redirected.disposition == "stale" and redirected.error.code == "redirected",
          "old run cursor was not redirected")
    check(redirected.run_id == succ.run_id and redirected.binding_generation == 2,
          "redirected cursor did not target successor")
    incarnation_stale = h.api.poll(
        h.principal,
        PollRequest(session_id=session_id, cursor=type(redirected.cursor)(**{
            **redirected.cursor.to_mapping(), "incarnation_id": "old-incarnation",
        })),
    )
    check(incarnation_stale.disposition == "stale" and incarnation_stale.error.code == "cursor_stale",
          "stale incarnation was not rejected")
    print("[passed] happy_path_replay_cursor_and_terminal_successor")


def test_active_steer_cancel_respond_and_wait_timeout(h: Harness, hwait: Harness):
    # max_steps=1 leaves a plain-text continuation ready, producing an active
    # no-wake state suitable for a real timeout envelope.
    start = h.api.start(h.start_request("active"))
    check(start.disposition == "committed" and start.snapshot["status"] == "running",
          f"active fixture did not remain running: {start.to_mapping()}")
    session_id = start.session_id
    poll = h.api.poll(h.principal, PollRequest(session_id=session_id))
    timeout = h.api.wait(h.principal, WaitRequest(session_id=session_id, cursor=poll.cursor, timeout_ms=0))
    check(timeout.ok and timeout.disposition == "committed", "timeout was not a successful read")
    check(timeout.wake.ready is False and timeout.wake.reason == "none", "timeout wake was not none")

    binding, run_id, generation = active_generation(h.api, h.principal, session_id)
    active = h.api.steer(h.principal, SteerRequest(
        session_id=session_id, instruction="steer while active", expected_run_id=run_id,
        expected_generation=generation, successor_input={"messages": [{"role": "user", "content": "later"}]},
        successor_budget=dict(BUDGET), request_key="rk-active-steer",
    ))
    check(active.disposition == "committed", f"active steer failed: {active.to_mapping()}")
    check(active.run_id == run_id and active.binding_generation == 1,
          "active steer must not switch binding")
    check(h.gateway.send_count >= 2, "active steer was not dispatched")

    # Controlled waiting fixture: first model interaction, then final after respond.
    waiting_start = hwait.api.start(hwait.start_request("waiting"))
    # This session uses the same script queue; when interaction appears, exact respond is required.
    if waiting_start.snapshot.get("status") != "waiting":
        check(False, f"waiting fixture did not enter waiting: {waiting_start.to_mapping()}")
    interaction = waiting_start.snapshot["interaction"]["interaction_id"]
    wbinding, wrun, wgen = active_generation(hwait.api, hwait.principal, waiting_start.session_id)
    mismatch = hwait.api.respond(hwait.principal, RespondRequest(
        session_id=waiting_start.session_id, interaction_id=str(uuid.uuid4()), response={"answer": "yes"},
        expected_run_id=wrun, expected_generation=wgen, request_key="rk-respond-mismatch",
    ))
    check(mismatch.disposition in {"stale", "unknown"} and mismatch.error.code in {"interaction_mismatch", "unknown"},
          "wrong interaction did not fail closed")
    respond = hwait.api.respond(hwait.principal, RespondRequest(
        session_id=waiting_start.session_id, interaction_id=interaction, response={"answer": "yes"},
        expected_run_id=wrun, expected_generation=wgen, request_key="rk-respond",
    ))
    check(respond.disposition == "committed", f"respond failed: {respond.to_mapping()}")
    respond_replay = hwait.api.respond(hwait.principal, RespondRequest(
        session_id=waiting_start.session_id, interaction_id=interaction, response={"answer": "yes"},
        expected_run_id=wrun, expected_generation=wgen, request_key="rk-respond",
    ))
    check(respond_replay.disposition == "replay", "respond did not exact replay")
    check(hwait.model.interpret_calls >= 2, "respond was not driven through fake executor")

    cbinding, crun, cgen = active_generation(h.api, h.principal, session_id)
    before_interrupts = len(h.gateway.interrupt_calls)
    cancel = h.api.cancel(h.principal, CancelRequest(
        session_id=session_id, expected_run_id=crun, expected_generation=cgen,
        request_key="rk-cancel",
    ))
    check(cancel.disposition == "committed", f"cancel failed: {cancel.to_mapping()}")
    check(cancel.snapshot["status"] == "cancelled", "cancel did not reach terminal")
    check(len(h.gateway.interrupt_calls) == before_interrupts,
          "V27 must not claim interrupt means provider stopped")
    print("[passed] active_steer_cancel_respond_and_wait_timeout")


def test_terminal_cleanup_unknown_close_preserves_debt_and_blocks_successor(h: Harness):
    start = h.api.start(h.start_request("cleanup-unknown"))
    check(start.disposition == "committed" and start.snapshot["status"] == "completed",
          f"cleanup-unknown start failed: {start.to_mapping()}")
    session_id = start.session_id
    binding = h.api.queries.resolve_session(h.principal, session_id)
    steer = SteerRequest(
        session_id=session_id,
        instruction="must remain blocked",
        expected_run_id=str(binding.current_run_id),
        expected_generation=int(binding.run["driving_generation"]),
        successor_input={"messages": [{"role": "user", "content": "blocked successor"}]},
        successor_budget=dict(BUDGET),
        request_key="rk-cleanup-unknown-successor",
    )
    refused = h.api.steer(h.principal, steer)
    check(not refused.ok and refused.disposition == "unknown" and refused.error.code == "teardown_uncertain",
          f"cleanup unknown did not block successor: {refused.to_mapping()}")
    again = h.api.queries.resolve_session(h.principal, session_id)
    check(str(again.current_run_id) == str(binding.current_run_id) and int(again.binding_generation) == 1,
          "cleanup unknown changed the authoritative binding")
    check(h.gateway.cleanup_calls == 1 and len(h.gateway.closed) == 1,
          "cleanup unknown did not continue through exactly one close")
    debt = h.runtime.reconcile_debt()
    check(any(item.get("reason") == "cleanup_incomplete" and item.get("cleanup_state") == "unknown"
              and item.get("retain_debt") is True for item in debt.values()),
          "close cleared cleanup-unknown debt")
    check(h.runtime._owners and h.runtime._trackers,
          "cleanup unknown incorrectly evicted owner or tracker")
    print("[passed] terminal_cleanup_unknown_close_preserves_debt_and_blocks_successor")


def test_send_uncertain_reconcile_boundary_and_no_resend(h: Harness):
    start = h.api.start(h.start_request("uncertain"))
    session_id = start.session_id
    check(h.gateway.send_count == 1, "uncertain fixture sent unexpected extra IO")
    binding = h.api.queries.resolve_session(h.principal, session_id)
    check(binding is not None and binding.run["status"] == "blocked_unknown",
          f"send_uncertain did not settle as blocked_unknown: {binding.run if binding else None}")
    check(h.gateway.status_calls, "status reconciliation was not queried")
    debt = h.runtime.reconcile_debt()
    check(any(item.get("blocked") for item in debt.values()), "missing reconcile capability was not blocked")
    check(h.gateway.send_count == 1, "send_uncertain auto-resent side effects")
    print("[passed] send_uncertain_reconcile_boundary_and_no_resend")


def test_crash_recovery_windows(fixture, tmp: Path):
    # prepared without dispatch_started: cold reattach resumes the same claimed
    # effect exactly once; there is no fabricated active work and no new key.
    h = Harness(fixture, tmp, "crash-prepared", [], crash_after="prepared")
    req = h.start_request("one")
    session_id = derive_session_id(req.client_session_key)
    scope_id, principal, journal_path = h.scope_id, h.principal, h.journal_path
    try:
        try:
            h.api.start(req)
        except HostCrash:
            pass
        else:
            check(False, "prepared crash hook did not fire")
        check(len(h.model.send_calls) == 0, "prepared-crash window performed external IO")
    finally:
        h.close()

    recovered = Harness(
        fixture, tmp, "recover-prepared", [{"kind": "final", "text": "recovered"}],
        existing_scope=scope_id, journal_path=journal_path, principal=principal,
    )
    try:
        info = recovered.api.recover_session(principal, session_id, catalog=CATALOG, drive=True)
        check(info is not None and info["send_after"] == 1, "prepared crash did not resume original effect")
        binding = recovered.api.queries.resolve_session(principal, session_id)
        check(binding is not None and binding.run["status"] == "completed", "prepared recovery did not complete")
        prepared_records = [r for r in recovered.journal.records if r.get("event_type") == "effect_prepared"]
        started_records = [r for r in recovered.journal.records if r.get("event_type") == "dispatch_started"]
        check(len(prepared_records) == 1 and len(started_records) == 1,
              "prepared recovery duplicated journal/effect identity")
    finally:
        recovered.close()
    print("[passed] crash_prepared_cold_reattach_resume_once")

    # dispatch_finished without settlement: reopening the same journal settles
    # the saved outcome with zero provider sends.
    h = Harness(fixture, tmp, "crash-finished", [{"kind": "final", "text": "settled"}], crash_after="finished")
    req = h.start_request("one")
    session_id = derive_session_id(req.client_session_key)
    scope_id, principal, journal_path = h.scope_id, h.principal, h.journal_path
    try:
        try:
            h.api.start(req)
        except HostCrash:
            pass
        else:
            check(False, "finished crash hook did not fire")
        check(len(h.model.send_calls) == 1, "finished-crash send did not happen exactly once")
    finally:
        h.close()

    recovered = Harness(
        fixture, tmp, "recover-finished", [], existing_scope=scope_id,
        journal_path=journal_path, principal=principal,
    )
    try:
        info = recovered.api.recover_session(principal, session_id, catalog=CATALOG, drive=True)
        check(info is not None and info["send_after"] == 0, "finished crash re-sent provider IO")
        binding = recovered.api.queries.resolve_session(principal, session_id)
        check(binding is not None and binding.run["status"] == "completed",
              "finished crash did not settle saved outcome")
    finally:
        recovered.close()
    print("[passed] crash_finished_reconciles_without_resend")

    # started without finished is ambiguous.  Recovery must not re-send; after
    # lease expiry the original effect becomes unknown/blocked_unknown.
    h = Harness(fixture, tmp, "crash-started", [{"kind": "final", "text": "never"}],
                crash_after="started", lease_ms=1)
    req = h.start_request("one")
    session_id = derive_session_id(req.client_session_key)
    scope_id, principal, journal_path = h.scope_id, h.principal, h.journal_path
    try:
        try:
            h.api.start(req)
        except HostCrash:
            pass
        else:
            check(False, "started crash hook did not fire")
        check(len(h.model.send_calls) == 0, "started-crash fixture unexpectedly sent")
    finally:
        h.close()

    time.sleep(0.01)
    recovered = Harness(
        fixture, tmp, "recover-started", [], existing_scope=scope_id,
        journal_path=journal_path, principal=principal,
    )
    # Test-local fake clock: the durable lease value is unchanged, but the
    # recovered owner observes it as expired.  This avoids a minute-long gate
    # while still exercising V24's real recovery path.
    recovered.host.remaining_lease_ms = lambda lease_until: 0
    try:
        info = recovered.api.recover_session(principal, session_id, catalog=CATALOG, drive=True)
        check(info is not None and info["send_after"] == 0, "started crash re-sent uncertain IO")
        binding = recovered.api.queries.resolve_session(principal, session_id)
        check(binding is not None and binding.run["status"] == "running",
              "live started crash did not remain isolated without resend")
        check(str(scope_id) in recovered.driver.journal_debt_scopes(),
              "unfinished started dispatch did not retain recovery debt")
    finally:
        recovered.close()
    print("[passed] crash_started_isolates_live_uncertainty_without_resend")


def test_incarnation_fence_and_waiter_units():
    from v27.runtime.incarnation import SessionIncarnationIndex, StaleIncarnation
    from v27.runtime.start_stop_fence import StartStopFenceCoordinator, StaleFence

    index = SessionIncarnationIndex("incarnation-test")
    first = index.register("endpoint-a", "session", "run", 1)
    check(index.validate(first), "current endpoint registration rejected")
    second = index.register("endpoint-b", "session", "run", 1)
    try:
        index.validate(first)
    except StaleIncarnation:
        pass
    else:
        raise AssertionError("stale endpoint registration accepted")
    check(index.validate(second), "replacement endpoint registration rejected")
    foreign = type(first)("other-incarnation", first.endpoint, first.session_id, first.run_id,
                          first.binding_generation, first.local_seq)
    try:
        index.validate(foreign)
    except StaleIncarnation:
        pass
    else:
        raise AssertionError("stale incarnation accepted")

    fences = StartStopFenceCoordinator("incarnation-test")
    captured = fences.capture("session", "run", 1, 3, "epoch")
    check(fences.validate(captured, session_id="session", run_id="run", binding_generation=1,
                          expected_generation=3), "captured start fence rejected")
    followup = fences.capture("session", "run", 1, 3, "epoch")
    check(fences.validate(followup, session_id="session", run_id="run", binding_generation=1,
                          expected_generation=3), "follow-up unexpectedly refreshed or invalidated fence")
    fences.stop("session", "run", 1)
    for fence in (captured, followup):
        try:
            fences.validate(fence, session_id="session", run_id="run", binding_generation=1,
                            expected_generation=3)
        except StaleFence:
            pass
        else:
            raise AssertionError("stop did not stale old producer/token")
    print("[passed] incarnation_fence_and_waiter_units")

def test_static_boundaries_and_vectors():
    vector_path = HERE / "vectors" / "vertical_slice_golden.json"
    vectors = json.loads(vector_path.read_text(encoding="utf-8"))
    check(vectors["format"] == "v27-vertical-slice-n1-vectors-1", "vertical vector format")
    files = [
        ROOT / "v27" / "runtime" / "incarnation.py",
        ROOT / "v27" / "runtime" / "attempt.py",
        ROOT / "v27" / "runtime" / "start_stop_fence.py",
        ROOT / "v27" / "runtime" / "delivery.py",
        ROOT / "v27" / "runtime" / "terminal_barrier.py",
        ROOT / "v27" / "runtime" / "worker.py",
        ROOT / "v27" / "providers" / "base.py",
        ROOT / "v27" / "providers" / "fake.py",
        ROOT / "v27" / "adapters" / "v24_commands.py",
        ROOT / "v27" / "adapters" / "v24_queries.py",
        ROOT / "v27" / "adapters" / "v24_driver.py",
    ]
    forbidden_sql = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|psycopg", re.IGNORECASE)
    forbidden_network = re.compile(r"(?m)^\s*(?:import|from)\s+(?:socket|urllib|requests)\b")
    forbidden_sleep = re.compile(r"\btime\.sleep\s*\(")
    forbidden_secrets = re.compile(r"DEEPSEEK_API_KEY|OPENAI_API_KEY|Authorization|postgresql://|postgres://", re.IGNORECASE)
    for path in files:
        text = path.read_text(encoding="utf-8")
        check(forbidden_sql.search(text) is None, path.name + " exposes SQL/psycopg")
        check(forbidden_network.search(text) is None, path.name + " imports network")
        check(forbidden_sleep.search(text) is None, path.name + " uses time.sleep")
        check(forbidden_secrets.search(text) is None, path.name + " has secret/DSN literal")
    print("[passed] static_boundaries_and_vectors")


def main() -> int:
    vectors = HERE / "vectors" / "vertical_slice_golden.json"
    if not vectors.exists():
        raise AssertionError("vertical_slice_golden.json missing")
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("TCP/provider network blocked by N1 tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_static_boundaries_and_vectors()
        test_incarnation_fence_and_waiter_units()
        with server_helper_scope(), setup_db() as fixture, tempfile.TemporaryDirectory(prefix="v27-n1-") as td:
            tmp = Path(td)
            published = []
            publication_failure = {"fail": True}

            def flaky_publisher(delta):
                published.append(dict(delta))
                if publication_failure["fail"]:
                    publication_failure["fail"] = False
                    raise RuntimeError("scripted publication loss")

            h = Harness(fixture, tmp, "happy", [
                {"kind": "final", "text": "done"},
                {"kind": "final", "text": "done"},
            ], publisher=flaky_publisher)
            h.published = published
            try:
                test_happy_path_replay_cursor_and_terminal_successor(h)
            finally:
                h.close()

            h = Harness(fixture, tmp, "active", [
                {"kind": "plain", "text": "partial"},
                {"kind": "plain", "text": "partial2"},
                {"kind": "final", "text": "unused"},
            ], max_steps=1)
            hwait = Harness(fixture, tmp, "waiting", [
                {"kind": "interaction", "payload": {"prompt": "continue"}},
                {"kind": "final", "text": "answered"},
            ])
            try:
                test_active_steer_cancel_respond_and_wait_timeout(h, hwait)
            finally:
                h.close()
                hwait.close()

            h = Harness(fixture, tmp, "uncertain", [
                {"send": "uncertain"},
            ], gateway=FakeExecutorGateway(uncertain_statuses=["unknown", "found"]))
            try:
                test_send_uncertain_reconcile_boundary_and_no_resend(h)
            finally:
                h.close()

            h = Harness(fixture, tmp, "cleanup-unknown", [
                {"kind": "final", "text": "done"},
            ], gateway=FakeExecutorGateway(cleanup_state="unknown"))
            try:
                test_terminal_cleanup_unknown_close_preserves_debt_and_blocks_successor(h)
            finally:
                h.close()

            test_crash_recovery_windows(fixture, tmp)
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N1 same-process vertical slice; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
