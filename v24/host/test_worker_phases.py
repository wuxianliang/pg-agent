#!/usr/bin/env python3
"""W3 phase/ownership gate. Scripted IO only; no provider sockets.

The deterministic seam probes include full-record equivalence. The DB probe
compares actual run/effect projections and finalized presentation as well.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import get_ident
from unittest.mock import patch
import hashlib
import json
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v15.provider.errors import ProviderRejected, ProviderUncertain, detail
from v24.host.db import HostContractError
from v24.host.deepseek import AdapterFailure, PreparedCall
from v24.host.journal import request_digest
from v24.host.worker import (HostWorker, HostCrash, DispatchOutcome,
                             execute_dispatch)
from v24.s12.fair_support import FakeDB, FakeJournal, effect, fresh_scope


class Watched:
    """Count *every* operation, including reads and assert_all_idle."""
    def __init__(self, target):
        self.target = target
        self.ops = []
        self.owner = get_ident()

    def __getattr__(self, name):
        assert get_ident() == self.owner, ("non-owner access", name)
        self.ops.append(name)
        return getattr(self.target, name)


class Journal(FakeJournal):
    def records_for_run(self, run_id):
        return [r for r in self.records if r.get("run_id") == run_id]


class DB(FakeDB):
    def host_run_pins(self, *args):
        return {"v": 1, "items": [], "has_more": False}


class Adapter:
    timeout_s = 1

    def __init__(self):
        self.calls = []
        self.interpret_threads = []
        self.action = None
        self.failure = None

    def preflight(self):
        return self.failure if isinstance(self.failure, dict) else None

    def build(self, item, history, pins):
        if isinstance(self.failure, AdapterFailure):
            raise self.failure
        messages = history or [{"role": "user", "content": "hello"}]
        return PreparedCall({"messages": deepcopy(messages)}, {}, messages, 64, 64, 32)

    def send(self, prepared):
        self.calls.append(deepcopy(prepared.body))
        if self.action:
            self.action()
        # Mutating the transferred input must not change owner's preparation.
        prepared.body["mutated_in_exec"] = True
        return 200, b'{"text":"done"}', 7

    def interpret(self, prepared, status, raw, wall_ms):
        self.interpret_threads.append(get_ident())
        assert "mutated_in_exec" not in prepared.body
        return {"class": "success", "result": {"final": {"text": "done"},
                    "usage": {"tokens": 3, "wall_ms": wall_ms}},
                "reply": {"text": "done"}, "assistant_message": {
                    "role": "assistant", "content": "done", "reasoning_content": "fake"},
                "tool_calls": None, "reason": None}


def rig(kind="model_call", *, crash=None, adapter=True,
        offload_kinds=("model_call",)):
    scope = fresh_scope()
    item = effect(scope, kind=kind)
    item["run_id"] = fresh_scope()
    item["request"] = {"cause": "start", "messages": [{"role": "user", "content": "hello"}]}
    records = []
    if kind == "tool_call":
        parent = fresh_scope()
        item.update(parent_effect_id=parent, ordinal=0)
        records = [{"v": 1, "seq": 1, "event_type": "dispatch_finished",
            "effect_id": parent, "request_digest": "0" * 64, "claim": {},
            "payload": {"assistant_message": {"tool_calls": [{"id": "call_1"}]}}}]
    raw_db = DB([scope], [item])
    raw_journal = Journal(records)
    db, journal = Watched(raw_db), Watched(raw_journal)
    model = Adapter() if adapter else None
    calls = []
    def handler(e):
        calls.append(deepcopy(e))
        if kind == "tool_call":
            return {"class": "success", "result": {"status": "ok", "output": {"text": "ok"},
                    "usage": {"wall_ms": 2}}, "model_text": "tool says ok"}
        return "success", {"v": 1, "observed": "fake"}
    worker = HostWorker(db, journal, adapter=model, tool_handler=handler,
                        resource_handler=handler, crash_after=crash,
                        offload_kinds=offload_kinds)
    return worker, scope, item, raw_db, raw_journal, model, calls


def split_step(worker, scope):
    prepared = worker.prepare(scope)
    if prepared.dispatch is not None:
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(execute_dispatch, prepared.dispatch).result(5)
        return worker.finish(prepared, result)
    return worker.finish(prepared, None)


def expect_contract(call):
    try:
        call()
    except HostContractError as exc:
        assert str(exc) == "dispatch_in_flight", exc
    else:
        raise AssertionError("reentrant dispatch accepted")


def prepare_offload_policy():
    for constructor, override, detached in (
            ((), None, False), (("model_call",), None, True),
            ((), ("model_call",), True), (("model_call",), (), False)):
        for resume in (False, True):
            w, scope, _, _, _, model, _ = rig(
                offload_kinds=constructor, crash="prepared" if resume else None)
            if resume:
                try:
                    w.prepare(scope)
                except HostCrash:
                    pass
                else:
                    raise AssertionError("prepared crash hook missing")
                w.crash_after = None
            prepared = w.prepare(scope, offload_kinds=override)
            assert (prepared.dispatch is not None) == detached
            assert w.offload_kinds == constructor, "per-call policy leaked"
            assert len(model.calls) == int(not detached)
            stats = w.finish(prepared, execute_dispatch(prepared.dispatch) if detached else None)
            assert stats.executed == 1 and stats.settled == 1
        # run_once must stay synchronous regardless of the constructor policy.
        w, scope, _, _, _, model, _ = rig(offload_kinds=constructor)
        assert w.run_once(scope).executed == 1 and len(model.calls) == 1
        assert w.inflight is None and w.offload_kinds == constructor
    for invalid in (("tool_call",), ("model_call", "tool_call"), ("model_call", "model_call")):
        w, scope, *_ = rig()
        w.db.ops.clear()
        w.journal.ops.clear()
        try:
            w.prepare(scope, offload_kinds=invalid)
        except ValueError as exc:
            assert str(exc) == "only model_call may be offloaded"
        else:
            raise AssertionError("invalid offload policy accepted")
        assert w.db.ops == [] and w.journal.ops == []


def inflight_same_scope_noop():
    w, scope, item, db, journal, _, _ = rig()
    pending = w.prepare(scope)
    assert pending.dispatch and pending.dispatch.task_id and pending.dispatch.driver_epoch
    w.db.ops.clear()
    w.journal.ops.clear()
    from uuid import UUID
    for spelling in (scope, scope.upper(), "{" + scope + "}", UUID(scope)):
        for action in (lambda: w.prepare(spelling),
                       lambda: w.prepare(spelling, offload_kinds=()),
                       lambda: w.prepare(spelling, offload_kinds=("model_call",)),
                       lambda: w.prepare(spelling, allow_dispatch=False),
                       lambda: w.run_once(spelling)):
            result = action()
            stats = result.stats if hasattr(result, "stats") else result
            assert stats.skipped == 1 and not stats.idle and stats.progress == 0
            if hasattr(result, "stats"):
                assert w.finish(result, None) is stats
    assert w.db.ops == [] and w.journal.ops == []
    w.finish(pending, execute_dispatch(pending.dispatch))


def stale_lease_guard_skips():
    w, scope, item, db, journal, _, _ = rig()
    pending = w.prepare(scope)
    db.effects[item["effect_id"]]["lease_until"] = datetime.now(timezone.utc) - timedelta(days=1)
    w.db.ops.clear()
    w.journal.ops.clear()
    assert w.run_once(scope).skipped == 1
    assert w.db.ops == [] and w.journal.ops == []
    assert db.effects[item["effect_id"]]["status"] == "claimed"
    assert journal.last("dispatch_finished", item["effect_id"]) is None
    # Direct journal-wide helpers also exclude the live ID before host_effect.
    assert w._orphan_state(scope) == (False, False)
    assert w._reconcile(scope) == 0
    assert not w._expired_claims(scope)
    assert "host_effect" not in w.db.ops and "remaining_lease_ms" not in w.db.ops
    w.finish(pending, execute_dispatch(pending.dispatch))


def inflight_other_scope_host_only():
    w, scope, item, db, journal, model, calls = rig()
    pending = w.prepare(scope)
    other = fresh_scope()
    kinds = ("model_call", "tool_call", "host_prepare", "inspect_resource", "host_release")
    items = [effect(other, kind=k) for k in kinds]
    for e in items:
        db.effects[e["effect_id"]] = e
    # Include a prepared business effect: resume precedes fresh discovery.
    token = {"attempt": 0, "fence": 0, "owner": None}
    journal.append("effect_prepared", items[0]["effect_id"], request_digest(items[0]["request"]),
                   {"kind": "model_call"}, claim=token)
    for index in range(4):
        if index % 2:
            w.run_once(other)
        else:
            p = w.prepare(other, allow_dispatch=True, offload_kinds=("model_call",))
            assert p.dispatch is None
            assert p.execution is None or p.finished
    assert all(e["status"] == "succeeded" for e in items[2:])
    assert all(e["status"] == "ready" for e in items[:2])
    assert len(calls) == 3 and model.calls == []
    assert w.inflight is pending.dispatch
    w.finish(pending, execute_dispatch(pending.dispatch))


def inflight_rejects_fair_loop():
    w, scope, *_ = rig()
    p = w.prepare(scope)
    expect_contract(lambda: w.run_scopes_until_idle([scope]))
    expect_contract(lambda: w.prepare(fresh_scope(), fair=True))
    # A second offload admission is rejected, independently of discovery.
    expect_contract(lambda: w._prepared_round(p.stats, p.dispatch, True, claimed=False))
    w.finish(p, execute_dispatch(p.dispatch))


def crash_hooks_positions():
    for kind in ("model_call", "tool_call", "inspect_resource"):
        for hook in ("prepared", "started", "finished"):
            w, scope, item, db, journal, model, calls = rig(kind, crash=hook)
            try:
                p = w.prepare(scope, allow_dispatch=False)
            except HostCrash:
                assert hook in (("prepared", "started") if kind == "model_call" else ("started",))
                assert not calls and not model.calls
                assert journal.has("dispatch_started", item["effect_id"]) == (hook == "started")
                continue
            assert hook != "started"
            if hook == "prepared":
                assert kind != "model_call"  # no invented tool/resource prepared hook
            result = w._inline(p.execution)
            assert not journal.has("dispatch_finished", item["effect_id"])
            try:
                w.finish(p, result)
            except HostCrash:
                assert hook == "finished"
                assert journal.has("dispatch_finished", item["effect_id"])
                assert not journal.has("settlement_committed", item["effect_id"])
            else:
                assert hook == "prepared"


def exec_has_no_db_or_journal_access():
    w, scope, item, db, journal, model, _ = rig()
    owner = get_ident()
    p = w.prepare(scope)
    w.db.ops.clear()
    w.journal.ops.clear()
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(execute_dispatch, p.dispatch).result(5)
    assert result.disposition == "responded" and not w.db.ops and not w.journal.ops
    assert model.interpret_threads == []
    w.finish(p, result)
    assert model.interpret_threads == [owner]


def reentrant_sync_drive_rejected():
    w, scope, item, db, journal, model, _ = rig()
    model.action = lambda: (expect_contract(lambda: w.run_once(scope)),
                            expect_contract(lambda: w.run_scopes_until_idle([scope])))
    assert w.run_once(scope).settled == 1


def cancel_during_execute_preserves_late_settlement():
    w, scope, item, db, journal, model, _ = rig()
    p = w.prepare(scope)
    # Kernel rejects a late result after cancellation; do not erase its durable
    # outcome or pretend settlement committed. Reconcile closes the debt.
    db.effects[item["effect_id"]]["status"] = "cancelled"
    with patch.object(db, "settle", return_value={"v": 1, "error": {"code": "stale_claim"}}):
        stats = w.finish(p, execute_dispatch(p.dispatch))
    assert stats.executed == 1 and stats.settled == 0
    assert journal.has("dispatch_finished", item["effect_id"])
    assert not journal.has("settlement_committed", item["effect_id"])
    w.run_once(scope)
    assert journal.last("settlement_committed", item["effect_id"])["payload"]["reason"] == "database_terminal"
    assert len(model.calls) == 1 and db.effects[item["effect_id"]]["status"] == "cancelled"


def outcome_semantics():
    from types import SimpleNamespace
    for error, disposition in ((ProviderRejected(detail("auth")), "known-not-sent"),
            (ProviderUncertain(detail("transport")), "send-uncertain"),
            (OSError("transport"), "send-uncertain")):
        def fail():
            raise error
        result = execute_dispatch(SimpleNamespace(call=fail))
        assert result.disposition == disposition and result.error is error
    try:
        DispatchOutcome("responded", error=OSError())
    except ValueError:
        pass
    else:
        raise AssertionError("contradictory transport facts accepted")


def seam_equivalence():
    # Identical identities, input bytes, fixed lease and full journal contents.
    for kind in ("model_call", "tool_call", "inspect_resource"):
        for failure in (None, "absent", {"class": "preflight"}, AdapterFailure("build"),
                        "pins", "lease", ProviderRejected(detail("auth")),
                        ProviderUncertain(detail("transport")), OSError("transport")):
            if kind != "model_call" and failure is not None:
                continue
            left = rig(kind, adapter=failure != "absent")
            right = rig(kind, adapter=failure != "absent")
            lw, scope, item, ldb, lj, la, lc = left
            rw, _, _, rdb, rj, ra, rc = right
            rdb.effects = deepcopy(ldb.effects)
            rj.records = deepcopy(lj.records)
            rj._seq = lj._seq
            ldb._clock = rdb._clock = datetime(2090, 1, 1, tzinfo=timezone.utc)
            if la is not None:
                la.failure = ra.failure = failure
            if failure == "pins":
                lw._run_pins = rw._run_pins = lambda run: None
            if failure == "lease":
                ldb.remaining_lease_ms = rdb.remaining_lease_ms = lambda lease: 1
            if isinstance(failure, Exception) and not isinstance(failure, AdapterFailure):
                def fail():
                    raise failure
                la.action = ra.action = fail
            ls = lw.run_once(scope)
            rs = split_step(rw, scope)
            assert ls == rs, (kind, failure, ls, rs)
            assert lj.records == rj.records, (kind, failure)
            assert ldb.effects == rdb.effects
            assert (la.calls if la else []) == (ra.calls if ra else [])
            assert lc == rc


def handler_failure_equivalence():
    for kind in ("tool_call", "inspect_resource"):
        failures = ("absent", "raises", "parent") if kind == "tool_call" else ("absent", "raises")
        for failure in failures:
            left, right = rig(kind), rig(kind)
            lw, scope, _, ldb, lj, _, lc = left
            rw, _, _, rdb, rj, _, rc = right
            rdb.effects = deepcopy(ldb.effects)
            rj.records, rj._seq = deepcopy(lj.records), lj._seq
            ldb._clock = rdb._clock = datetime(2090, 1, 1, tzinfo=timezone.utc)
            if failure == "parent":
                lj.records.clear()
                rj.records.clear()
                lj._seq = rj._seq = 0
            else:
                for worker, calls in ((lw, lc), (rw, rc)):
                    def failing(e, calls=calls):
                        calls.append(deepcopy(e))
                        raise OSError("scripted handler failure")
                    handler = None if failure == "absent" else failing
                    if kind == "tool_call":
                        worker.tool_handler = handler
                    else:
                        worker.resource_handler = handler
            assert lw.run_once(scope) == split_step(rw, scope), (kind, failure)
            assert_equal(lj.records, rj.records, (kind, failure, "journal"))
            assert_equal(ldb.effects, rdb.effects, (kind, failure, "effects"))
            assert_equal(lc, rc, (kind, failure, "calls"))
            assert len(lc) == int(failure == "raises")


def assert_equal(left, right, path=()):
    if isinstance(left, dict) and isinstance(right, dict):
        assert left.keys() == right.keys(), (path, left.keys(), right.keys())
        for key in left:
            assert_equal(left[key], right[key], (*path, key))
    elif isinstance(left, list) and isinstance(right, list):
        assert len(left) == len(right), (path, len(left), len(right))
        for index, (a, b) in enumerate(zip(left, right)):
            assert_equal(a, b, (*path, index))
    else:
        assert left == right, (path, left, right)


def split_equivalence():
    """C-15: actual kernel projections plus complete normalized records.

    Only generated identities, timestamps and derived request digests are
    normalized. Every original digest is checked against its original request;
    the normalized digest is recomputed, never discarded. Payloads, tokens,
    raw responses, mappings, messages and settlement responses remain intact.
    """
    from dataclasses import asdict
    from types import SimpleNamespace
    from uuid import UUID
    from v24.s10 import test_g9 as g9
    from v24.s1.setup_db import setup_db, server_helper_scope
    from v24.host.db import HostDB
    from v24.host.journal import HostJournal
    from v24.host.deepseek import provider_tool_name
    from v24.host.canonical import pg_jsonb_text
    from v24.ui.control import AgentRuntime, Discovery
    from v24.ui.render import render_effect

    def capture(host, owner, directory, scenario, phased):
        requires = ["search"] if scenario == "tool" else []
        scope, live = g9.new_scope(host, owner, requires)
        scope = str(scope)
        start_key = "w3-start:" + scope
        run, model_id = g9.start_run(host, scope, live, requires, key=start_key)
        script = ([g9.reply(g9.chat_body(content=None, finish="tool_calls", reasoning="plan",
                    tool_calls=[g9.call("call_1", provider_tool_name("search"), '{"q":"x"}')]))]
                  if scenario == "tool" else [])
        script.append(g9.reply(g9.chat_body(content="done", reasoning="answer")))
        adapter, transport, _ = g9.adapter_for(script)
        handler_calls = []
        def tool(item):
            handler_calls.append(deepcopy(item["request"]))
            return "success", {"status": "ok", "output": {"hits": [],
                "content": [{"type": "text", "text": "no hits"}]}, "usage": {"wall_ms": 1}}
        path = directory / "journal.jsonl"
        journal = HostJournal.open(path)
        worker = HostWorker(host, journal, adapter=None if scenario == "absent" else adapter,
                            tool_handler=tool)
        observer = SimpleNamespace(db=host)
        discovery = Discovery(run_id=run)
        presented = []
        stats = []
        def step():
            stats.append(split_step(worker, scope) if phased else worker.run_once(scope))
        try:
            if scenario in ("resume", "reconcile"):
                worker.crash_after = "prepared" if scenario == "resume" else "finished"
                try:
                    step()
                except HostCrash:
                    pass
                else:
                    raise AssertionError("crash hook not reached")
                journal.close()
                journal = HostJournal.open(path)
                # Rebuild the complete worker and journal, not just caches.
                worker = HostWorker(host, journal, adapter=adapter, tool_handler=tool)
            if scenario == "cancel":
                cancel = lambda: g9.one(host.control, "SELECT v24.cancel(%s,1,%s)",
                                        (run, "w3-cancel-" + run))
                send = adapter.send
                if phased:
                    from threading import Event
                    entered, release = Event(), Event()
                    def blocked(prepared):
                        entered.set()
                        assert release.wait(5)
                        return send(prepared)
                    adapter.send = blocked
                    p = worker.prepare(scope)
                    with ThreadPoolExecutor(1) as pool:
                        future = pool.submit(execute_dispatch, p.dispatch)
                        assert entered.wait(5)
                        try:
                            cancel()
                        finally:
                            release.set()
                        stats.append(worker.finish(p, future.result(5)))
                else:
                    def cancelling(prepared):
                        cancel()
                        return send(prepared)
                    adapter.send = cancelling
                    step()
            for _ in range(12):
                step()
                AgentRuntime.advance(observer, discovery, on_effect=lambda e:
                    presented.append(asdict(render_effect(e))) if render_effect(e) else None)
                if stats[-1].progress == 0:
                    break
            else:
                raise AssertionError("worker did not quiesce")
            effects = g9.one(owner, "SELECT jsonb_agg(to_jsonb(e) ORDER BY created_at,kind,ordinal,effect_id) "
                             "FROM v24.effects e WHERE run_id=%s AND kind IN "
                             "('model_call','tool_call','host_prepare','host_release','inspect_resource')", (run,))
            projection = g9.one(host.control, "SELECT v24.poll(%s,0)", (run,))
            assert (projection["run"]["status"] == "cancelled") == (scenario == "cancel")
            assert projection["run"]["status"] in ("completed", "failed", "cancelled")
            assert len(transport.calls) == (2 if scenario == "tool" else 0 if scenario == "absent" else 1)
            assert len(handler_calls) == int(scenario == "tool")
            assert len(discovery.records) == len([e for e in effects if e["kind"] in
                ("model_call", "tool_call", "host_prepare", "host_release", "inspect_resource")]), (
                    [(e["kind"], e["status"]) for e in effects],
                    [(e["kind"], e["status"]) for e in discovery.records])
            # Poll event seqs belong to a DB-global sequence; compare their
            # relative order, retaining all payloads and identity relationships.
            seqs = sorted(e["seq"] for e in projection.get("events", []))
            event_seq = {value: index + 1 for index, value in enumerate(seqs)}
            identities = {scope: "scope", run: "run", start_key: "start-request",
                          "w3-cancel-" + run: "cancel-request"}
            for index, e in enumerate(effects):
                identities[e["effect_id"]] = "effect-" + str(index)
            batches, digests = {}, {}
            for parent in effects:
                children = sorted([e for e in effects if e.get("parent_effect_id") == parent["effect_id"]
                                   and e["kind"] == "tool_call"], key=lambda e: e["ordinal"])
                if children:
                    original = hashlib.sha256(','.join(e["effect_id"] for e in children).encode()).hexdigest()
                    normalized = hashlib.sha256(','.join(identities[e["effect_id"]] for e in children).encode()).hexdigest()
                    assert all(e["request"]["batch_digest"] == original for e in children)
                    batches[original] = normalized
            times = {"created_at", "updated_at", "claimed_at", "lease_until", "settled_at",
                     "started_at", "finished_at", "completed_at", "cancelled_at", "deadline_at",
                     "resource_quiesced_at", "ended_at", "at"}
            def normalize(value, key=None):
                if key == "remaining_wall_ms":
                    # Kernel charges actual elapsed DB wall time, separately
                    # from the scripted provider usage (which remains exact).
                    assert type(value) is int and 0 <= value <= g9.BUDGET["wall_ms"]
                    return "elapsed-wall-budget"
                if key in times:
                    return None if value is None else "timestamp"
                if isinstance(value, dict):
                    return {k: (event_seq.get(v, v) if k == "seq" and "event_kind" in value
                                else normalize(v, k)) for k, v in value.items()}
                if isinstance(value, (tuple, list)):
                    return [normalize(v) for v in value]
                if isinstance(value, str):
                    if value in identities:
                        return identities[value]
                    if value in batches:
                        return batches[value]
                    if value in digests:
                        return digests[value]
                    try:
                        UUID(value)
                    except ValueError:
                        return value
                    identities[value] = "identity-" + str(len(identities))
                    return identities[value]
                return value
            records = deepcopy(list(journal.records))
            requests = {e["effect_id"]: e["request"] for e in effects}
            # Seed stable identity relationships before normalizing digests.
            normalized_effects = normalize(effects)
            for original, normalized in zip(effects, normalized_effects):
                assert original["request_digest"] == "\\x" + hashlib.sha256(
                    pg_jsonb_text(original["request"]).encode()).hexdigest()
                normalized["request_digest"] = "\\x" + hashlib.sha256(
                    pg_jsonb_text(normalized["request"]).encode()).hexdigest()
                digests[original["request_digest"]] = normalized["request_digest"]
            for record in records:
                original = requests[record["effect_id"]]
                assert record["request_digest"] == request_digest(original)
                record["request_digest"] = request_digest(normalize(original))
            return {"journal": normalize(records), "effects": normalized_effects,
                    "projection": normalize(projection), "finalized": normalize(discovery.records),
                    "presentation": normalize(presented), "model_calls": len(transport.calls),
                    "handler_calls": normalize(handler_calls),
                    "stats": [asdict(s) for s in stats]}
        finally:
            journal.close()

    with server_helper_scope(), setup_db() as fixture, tempfile.TemporaryDirectory(prefix="w3-equivalence-") as temp:
        owner = g9.bind_owner(fixture)
        host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
        try:
            for scenario in ("tool", "absent", "resume", "reconcile", "cancel"):
                outputs = []
                for phased in (False, True):
                    directory = Path(temp) / (scenario + str(phased))
                    directory.mkdir(mode=0o700)
                    outputs.append(capture(host, owner, directory, scenario, phased))
                for key in outputs[0]:
                    assert_equal(outputs[0][key], outputs[1][key], (scenario, key))
        finally:
            host.close()
            owner.close()


def inflight_other_scope_install_completes():
    from types import SimpleNamespace
    from v24.s1.setup_db import setup_db, server_helper_scope
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    from v24.ui import catalog
    with server_helper_scope(), setup_db() as fixture, tempfile.TemporaryDirectory(prefix="w3-install-") as temp:
        root = Path(temp)
        for name in ("workspace", "spawn", "spill", "skills"):
            (root / name).mkdir(mode=0o700)
        env = SimpleNamespace(repo_root=ROOT, data_dir=root, workspace_root=root / "workspace",
            spawn_dir=root / "spawn", spill_root=root / "spill", skills_root=root / "skills",
            admin_dsn=fixture.role_dsn("admin"), service_dsn=fixture.role_dsn("service"),
            journal_path=root / "journal.jsonl")
        adapter = ScriptedUiAdapter([{"text": "done"}])
        rt = AgentRuntime(env, adapter=adapter)
        try:
            a = rt.create_scope("w3-a")
            fa = catalog.families("w3-a", "read")
            rt.install_tools(a, fa)
            rt.start_run(a, rt.fiber_for(a, fa[0].identity), [{"role": "user", "content": "hi"}], toolset="read")
            p = rt.worker.prepare(a)
            assert p.dispatch is not None
            before = len(adapter.calls)
            b = rt.create_scope("w3-b")
            fb = catalog.families("w3-b", "read")
            rt.install_tools(b, fb)
            rows = rt.db.host_scope_installs(b, None, 64)["items"]
            assert len(rows) == 2 and all(row["state"] == "installed" for row in rows)
            assert rt.worker.inflight is p.dispatch and len(adapter.calls) == before
            rt.worker.finish(p, execute_dispatch(p.dispatch))
        finally:
            rt.close()


def main():
    cases = (seam_equivalence, handler_failure_equivalence, prepare_offload_policy,
        inflight_same_scope_noop, stale_lease_guard_skips,
        inflight_other_scope_host_only, inflight_rejects_fair_loop, crash_hooks_positions,
        exec_has_no_db_or_journal_access, reentrant_sync_drive_rejected,
        cancel_during_execute_preserves_late_settlement, outcome_semantics,
        split_equivalence, inflight_other_scope_install_completes)
    from v24.s10 import test_g9 as g9
    g9.install_no_network()
    try:
        for case in cases:
            case()
            print("[passed] " + case.__name__, flush=True)
    finally:
        g9.restore_no_network()
    print("[passed] v24 worker phases W3 gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
