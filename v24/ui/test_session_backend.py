"""Adapter gate: AgentRuntimeBackend maps one session to one scope without DB."""
from __future__ import annotations

import copy
import dataclasses
import sys
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.ui import catalog
from v24.ui.control import AgentRuntime
from v24.ui.session_backend import AgentRuntimeBackend, OFFLOAD
from v24.host.db import HostContractError, HostDBError
from v24.host.worker import PendingDispatch, PreparedRound, RoundStats, DispatchOutcome


def check(condition, message):
    if not condition:
        raise AssertionError(message)


class FakeRuntime:
    def __init__(self):
        self.caches = {}
        self.scopes = {}
        self.fibers = {}
        self.starts = []
        self.rehydrated = []
        self.runs = {}
        self.cancelled = []
        self.steered = []
        self.responded = []
        self.wait_checks = []
        self.wait_result = {"run": {}, "events": [], "wake": "none"}
        self.polls = []
        self.limits = catalog.LEGACY_UI_LIMITS

    def create_scope(self, realm):
        scope = "scope-" + uuid.uuid4().hex[:8]
        self.scopes[scope] = realm
        return scope

    def install_tools(self, scope, families):
        self.caches[scope] = {("fiber",): (scope, "fiber-1")}
        return {family.identity: "install" for family in families}

    def fiber_for(self, scope, identity):
        return "fiber-1"

    def start_run(self, scope, owner, messages, *, toolset="exec", budget=None, key=None):
        run_id = str(uuid.uuid4())
        self.starts.append((scope, owner, messages, toolset, budget, key))
        self.runs[run_id] = {"run_id": run_id, "status": "running", "revision": 1,
                             "epoch_no": 1, "registration_generation": 1,
                             "driving_generation": 1, "created_at": "",
                             "updated_at": "", "interaction": None,
                             "pending_steer": None, "result": None}
        return (run_id,)

    def run_state(self, run_id, after_revision=0):
        self.polls.append((run_id, after_revision))
        return {"v": 1, "run": dict(self.runs[run_id]), "events": [], "revision": 1,
                "changed": True}

    def rehydrate(self, scope, realm, workspace_root, toolset):
        self.rehydrated.append((scope, realm, workspace_root, toolset))
        self.scopes[scope] = realm
        self.fibers[scope] = "fiber-1"
        self.caches[scope] = {("fiber",): (scope, "fiber-1")}

    def cancel(self, run_id, key, *, expected_generation=None):
        self.cancelled.append((run_id, key, expected_generation))
        self.runs[run_id]["status"] = "cancelled"
        return {"disposition": "committed", "emitted": [run_id]}

    def steer(self, run_id, message, key, *, expected_generation=None):
        self.steered.append((run_id, message, key, expected_generation))
        return {"disposition": "committed", "emitted": [run_id]}

    def respond(self, run_id, interaction_id, response, key, *, expected_generation=None):
        self.responded.append((run_id, interaction_id, response, key, expected_generation))
        return {"disposition": "committed", "emitted": [run_id]}

    def wait_check(self, run_id, registration_generation, epoch_no, after_event_seq):
        self.wait_checks.append((run_id, registration_generation, epoch_no, after_event_seq))
        return self.wait_result


def _fake_backend():
    runtime = FakeRuntime()
    runtime.runs["run"] = {"run_id": "run", "driving_generation": 99,
                           "registration_generation": 4, "status": "running"}
    env = type("Env", (), {"workspace_root": ROOT})()
    return AgentRuntimeBackend(runtime, env, mode="fake", toolset="read"), runtime


def generation_forwarded_steer():
    backend, runtime = _fake_backend()
    backend.steer("run", "more", 7, "steer-key")
    check(runtime.steered == [("run", "more", "steer-key", 7)], runtime.steered)


def generation_forwarded_respond():
    backend, runtime = _fake_backend()
    response = {"text": "answer"}
    backend.respond("run", "interaction", response, 8, "respond-key")
    check(runtime.responded == [("run", "interaction", response, "respond-key", 8)],
          runtime.responded)


def generation_forwarded_cancel():
    backend, runtime = _fake_backend()
    backend.cancel("run", "cancel-key", generation=9)
    check(runtime.cancelled == [("run", "cancel-key", 9)], runtime.cancelled)


def wait_check_forwarded():
    backend, runtime = _fake_backend()
    envelope = {"v": 1, "run": runtime.runs["run"],
                "events": [{"seq": 165}], "wake": "event"}
    runtime.wait_result = envelope
    check(backend.wait_check("run", 4, 2, 164) is envelope, "wait envelope changed")
    check(runtime.wait_checks == [("run", 4, 2, 164)], runtime.wait_checks)
    check(not runtime.polls, runtime.polls)

    runtime.wait_result = {"v": 1, "error": {"code": "registration_stale"}}
    stale = backend.wait_check("run", 3, 2, 164)
    check(stale == {"stale": True, "run": runtime.runs["run"], "events": []}, stale)
    check(runtime.polls == [("run", 0)], runtime.polls)
    check("run" not in stale["run"], stale)

    # Denial (and any other kernel error) must not trigger a recovery poll.
    for code in ("not_found_or_denied", "invalid_args"):
        denied = {"v": 1, "error": {"code": code}, "detail": "kept"}
        runtime.wait_result = denied
        check(backend.wait_check("run", 4, 2, 164) is denied, denied)
    check(runtime.polls == [("run", 0)], runtime.polls)


class FakeConnection:
    def __init__(self, db):
        self.db = db
        self.commits = 0

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, params):
        self.db.calls.append((self, statement, params))
        self.value = self.db.reply(statement, params)

    def fetchone(self):
        return (self.value,)

    def commit(self):
        self.commits += 1

    def rollback(self):
        raise AssertionError("unexpected rollback")


class FakeDB:
    """Exercise the real _rpc routing without opening a database or socket."""
    def __init__(self, reply):
        self.reply = reply
        self.calls = []
        self.control = FakeConnection(self)
        self.service = FakeConnection(self)

    def idle(self, conn):
        return True


def _control_runtime(reply):
    runtime = AgentRuntime.__new__(AgentRuntime)
    runtime.db = FakeDB(reply)
    return runtime


def generation_cas_enforced():
    # The kernel stand-in has advanced beyond the service's observed generation.
    # Use the real control methods: a re-read would incorrectly accept the call.
    stale = {"v": 1, "disposition": "rejected", "error": {"code": "stale_generation"}}
    committed = {"v": 1, "disposition": "committed"}
    statements = {
        "SELECT v24.cancel(%s,%s,%s)": 1,
        "SELECT v24.steer(%s,%s,%s,%s)": 1,
        "SELECT v24.respond(%s,%s,%s,%s,%s)": 3,
    }
    def reply(statement, params):
        if statement == "SELECT v24.poll(%s,%s)":
            return {"run": {"driving_generation": 8}}
        index = statements[statement]
        if statement.startswith("SELECT v24.respond"):
            check(params[2].adapted == {"text": "answer"}, params)
        return committed if params[index] == 8 else stale

    for verb, args in (("cancel", ("run", "key")),
                       ("steer", ("run", "more", "key")),
                       ("respond", ("run", "interaction", {"text": "answer"}, "key"))):
        runtime = _control_runtime(reply)
        for expected in (7, 0):
            runtime.db.calls.clear()
            check(getattr(runtime, verb)(*args, expected_generation=expected) is stale, verb)
            check(len(runtime.db.calls) == 1, runtime.db.calls)
            _, statement, params = runtime.db.calls[0]
            check(params[statements[statement]] == expected, params)
        # Both omitted and explicit None preserve the legacy read-then-RPC path.
        for kwargs in ({}, {"expected_generation": None}):
            runtime.db.calls.clear()
            check(getattr(runtime, verb)(*args, **kwargs) is committed, verb)
            check(len(runtime.db.calls) == 2, runtime.db.calls)
            check(runtime.db.calls[0][1:] == ("SELECT v24.poll(%s,%s)", ("run", 0)),
                  runtime.db.calls)


def wait_check_control_role():
    envelope = {"v": 1, "run": {"run_id": "run"},
                "events": [{"seq": 165}], "wake": "event"}
    runtime = _control_runtime(lambda statement, params: envelope)
    check(runtime.run_state("run", 12) is envelope, "poll envelope changed")
    check(runtime.wait_check("run", 4, 2, 164) is envelope, "wait envelope changed")
    check(runtime.db.calls == [
        (runtime.db.control, "SELECT v24.poll(%s,%s)", ("run", 12)),
        (runtime.db.control, "SELECT v24.wait_check(%s,%s,%s,%s)", ("run", 4, 2, 164)),
    ], runtime.db.calls)
    check(runtime.db.control.commits == 2 and runtime.db.service.commits == 0,
          "poll/wait_check must use the identical control connection/principal")
    for code in ("registration_stale", "not_found_or_denied"):
        error = {"v": 1, "error": {"code": code}}
        runtime.db.reply = lambda statement, params: error
        check(runtime.wait_check("run", 4, 2, 164) is error, error)


class PhaseWorker:
    driver_epoch = "epoch"

    def __init__(self):
        self.prepares = []
        self.finishes = []
        self.pending = PendingDispatch("effect", "run", "scope", "task", "epoch",
                                       "model_call", {"claim": 1}, "digest",
                                       lambda: (200, b"{}", 1), {})

    def prepare(self, scope, *, offload_kinds):
        self.prepares.append((scope, offload_kinds))
        return PreparedRound(RoundStats(claimed=1, idle=False),
                             dispatch=self.pending, execution=self.pending)

    def finish(self, prepared, outcome):
        self.finishes.append((prepared, outcome))
        return RoundStats(settled=1)


def phase_backend():
    backend, runtime = _fake_backend()
    runtime.worker = PhaseWorker()
    runtime.journal = SimpleNamespace(prepared_without_dispatch=lambda: [],
                                      pending_settlements=lambda: [],
                                      unfinished_dispatches=lambda: [])
    runtime.db = SimpleNamespace(host_effect=lambda eid: {})
    runtime.closed = 0
    def close():
        runtime.closed += 1
    runtime.close = close
    return backend, runtime


def step_returns_dispatch_for_model():
    backend, runtime = phase_backend()
    result = backend.step("scope")
    check(runtime.worker.prepares == [("scope", OFFLOAD)], runtime.worker.prepares)
    check(result.dispatch is not None and result.token is runtime.worker.pending, result)
    outcome = result.dispatch()
    check(outcome.disposition == "responded" and outcome.value == (200, b"{}", 1), outcome)
    check(not runtime.worker.finishes, "finish ran on dispatch thread")
    completed = backend.complete("scope", result.token, outcome)
    check(completed.progress and len(runtime.worker.finishes) == 1, completed)
    backend.close()
    backend.close()
    check(runtime.closed == 1, "close repeated")


def duplicate_completion_once():
    backend, runtime = phase_backend()
    result = backend.step("scope")
    outcome = result.dispatch()
    backend.complete("scope", result.token, outcome)
    backend.complete("scope", result.token, copy.deepcopy(outcome))
    check(len(runtime.worker.finishes) == 1, "duplicate finish")
    for scope, token, response in (
            ("other", result.token, outcome),
            ("scope", dataclasses.replace(result.token, driver_epoch="other"), outcome),
            ("scope", dataclasses.replace(result.token, token={"claim": 2}), outcome),
            ("scope", result.token, dataclasses.replace(outcome, value="contradiction"))):
        try:
            backend.complete(scope, token, response)
        except HostContractError:
            pass
        else:
            raise AssertionError("contradictory task accepted")
    check(len(runtime.worker.finishes) == 1, "contradiction wrote journal")


def stale_completion_ignored():
    backend, runtime = phase_backend()
    result = backend.step("scope")
    outcome = result.dispatch()
    stale = dataclasses.replace(result.token, task_id="old-task", driver_epoch="old-epoch")
    backend.complete("scope", stale, outcome)
    backend.complete("scope", stale, outcome)
    check(not runtime.worker.finishes, "stale completion wrote journal")
    backend.complete("scope", result.token, outcome)
    check(len(runtime.worker.finishes) == 1, "stale callback consumed current task")
    backend, runtime = phase_backend()
    result = backend.step("scope")
    runtime.worker.driver_epoch = "new-epoch"
    backend.complete("scope", result.token, result.dispatch())
    check(not runtime.worker.finishes, "old driver epoch wrote journal")


class DiscoveryDB:
    def __init__(self, count):
        self.effects = {f"e{i:04}": {"effect_id": f"e{i:04}", "scope_id": "scope",
                                     "created_at": str(i), "status": "claimed",
                                     "outcome": {"nested": [i]}}
                        for i in range(count)}
        self.pages = []
        self.refreshes = []

    def host_run_effects(self, run_id, cursor_at, cursor_id, limit):
        self.pages.append(run_id)
        ids = [eid for eid in self.effects if cursor_id is None or eid > cursor_id]
        return {"items": [self.effects[eid] for eid in ids[:limit]],
                "has_more": len(ids) > limit}

    def host_effect(self, effect_id):
        self.refreshes.append(effect_id)
        return {"effect": self.effects[effect_id]}


def observation_backend(count=1):
    class ExplicitRuntime(AgentRuntime):
        @property
        def _active_run(self):
            raise AssertionError("session observation read _active_run")

        @_active_run.setter
        def _active_run(self, value):
            raise AssertionError("session observation wrote _active_run")

        def run_state(self, run_id, after_revision=0):
            check(run_id == "explicit-run", run_id)
            return {"run": {"run_id": run_id, "result": {"items": [1]}}}

    runtime = ExplicitRuntime.__new__(ExplicitRuntime)
    runtime.discoveries = {}
    runtime.limits = catalog.LEGACY_UI_LIMITS
    runtime.db = DiscoveryDB(count)
    backend = AgentRuntimeBackend(runtime, SimpleNamespace(workspace_root=ROOT),
                                  mode="fake", toolset="read", max_pages=1, max_refresh=8)
    return backend, runtime


def step_uses_explicit_run_id():
    backend, runtime = observation_backend()
    backend.observe("explicit-run")
    check(runtime.db.pages == ["explicit-run"], runtime.db.pages)


def observe_returns_copies():
    backend, runtime = observation_backend()
    runtime.db.effects["e0000"]["status"] = "succeeded"
    observation = backend.observe("explicit-run")
    observation.run["result"]["items"].append(2)
    observation.effects[0]["outcome"]["nested"].append(2)
    check(runtime.discovery("explicit-run").records[0]["outcome"]["nested"] == [0], "record alias")
    check(backend.observe("explicit-run").run["result"]["items"] == [1], "run alias")
    check(not backend.observe("explicit-run").effects, "final delta repeated")


def observe_bounded_under_large_active_set():
    backend, runtime = observation_backend(200)
    seen = set()
    for _ in range(30):
        runtime.db.pages.clear()
        runtime.db.refreshes.clear()
        observation = backend.observe("explicit-run")
        check(len(runtime.db.pages) <= 1 and len(runtime.db.refreshes) <= 8, "unbounded observe")
        seen.update(runtime.db.refreshes)
    check(len(runtime.discovery("explicit-run").active) == 200 and len(seen) == 200,
          "refresh rotation starved effects beyond first page")
    for effect in runtime.db.effects.values():
        effect["status"] = "succeeded"
    # Discovery succeeds before poll fails: none of those deltas may be lost.
    with patch.object(runtime, "run_state", side_effect=RuntimeError("transient_poll")):
        for _ in range(6):
            try:
                backend.observe("explicit-run")
            except RuntimeError:
                pass
    delivered = []
    for _ in range(30):
        observation = backend.observe("explicit-run")
        check(len(observation.effects) <= 8, "poll retries created unbounded delta batch")
        delivered.extend(e["effect_id"] for e in observation.effects)
    check(len(delivered) == len(set(delivered)) == 200, "lost/duplicate finalized delta")
    # Also retain deltas when advance itself fails partway through refresh.
    backend, runtime = observation_backend(4)
    for effect in runtime.db.effects.values():
        effect["status"] = "succeeded"
    original = runtime.db.host_effect
    def interrupted(eid):
        if eid == "e0001":
            raise RuntimeError("read_failure")
        return original(eid)
    with patch.object(runtime.db, "host_effect", side_effect=interrupted):
        try:
            backend.observe("explicit-run")
        except RuntimeError:
            pass
    effects = backend.observe("explicit-run").effects
    check({e["effect_id"] for e in effects} == set(runtime.db.effects), "partial advance lost records")


def debt_read_failure_preserves_dispatch():
    backend, runtime = phase_backend()
    def unavailable():
        raise RuntimeError("debt_read_failure")
    runtime.journal.pending_settlements = unavailable
    result = backend.step("scope")
    check(result.dispatch is not None and result.pending_work is True, "debt read stranded task")
    completed = backend.complete("scope", result.token, result.dispatch())
    check(completed.pending_work is None and completed.recovery_has_more is None,
          "post-finish failure falsely certified empty debt")
    check(len(runtime.worker.finishes) == 1, "task did not finish")
    runtime.journal.pending_settlements = lambda: ["missing"]
    for response in ({"error": {"code": "unavailable"}}, {"effect": None}):
        runtime.db.host_effect = lambda eid: response
        try:
            backend.journal_debt_scopes()
        except HostDBError:
            pass
        else:
            raise AssertionError("unresolved effect cleared debt")


def maintenance_does_not_prepare():
    backend, runtime = phase_backend()
    visits = []
    runtime.worker.db = SimpleNamespace(assert_all_idle=lambda: None)
    runtime.worker._reconcile = lambda scope: visits.append(scope) or 1
    runtime.worker._orphan_state = lambda scope: (False, False)
    runtime.worker._expired_claims = lambda scope: False
    with patch.object(runtime.worker, "prepare", side_effect=AssertionError("maintenance prepared IO")):
        result = backend.step("scope", allow_dispatch=False)
    check(result.progress and result.dispatch is None and visits == ["scope"], result)


def prepare_policy_is_explicit():
    backend, runtime = phase_backend()
    runtime.worker.offload_kinds = ()
    result = backend.step("scope")
    check(runtime.worker.prepares == [("scope", OFFLOAD)], "missing explicit model-only policy")
    check(runtime.worker.offload_kinds == (), "backend mutated constructor policy")
    check(result.dispatch is not None, "explicit policy did not offload")
    backend.complete("scope", result.token, result.dispatch())


def reader_error_does_not_end_discovery():
    backend, runtime = observation_backend(130)
    for effect in runtime.db.effects.values():
        effect["status"] = "succeeded"
    delivered = list(backend.observe("explicit-run").effects)
    with patch.object(runtime.db, "host_run_effects", return_value={"error": {"code": "unavailable"}}):
        try:
            backend.observe("explicit-run")
        except HostDBError:
            pass
        else:
            raise AssertionError("error page treated as exhausted history")
    with patch.object(runtime.db, "host_effect", return_value={"error": {"code": "unavailable"}}):
        try:
            backend.observe("explicit-run")
        except HostDBError:
            pass
        else:
            raise AssertionError("error refresh treated as effect state")
    for _ in range(20):
        delivered.extend(backend.observe("explicit-run").effects)
    check(len({e["effect_id"] for e in delivered}) == len(delivered) == 130, "reader error lost final deltas")


def journal_debt_scopes():
    backend, runtime = phase_backend()
    runtime.journal.prepared_without_dispatch = lambda: ["a", "b"]
    runtime.journal.pending_settlements = lambda: ["b", "c"]
    runtime.journal.unfinished_dispatches = lambda: ["d"]
    reads = []
    def effect(eid):
        reads.append(eid)
        return {"effect": {"scope_id": {"a": "s1", "b": "s2", "c": "s1", "d": "s3"}[eid]}}
    runtime.db.host_effect = effect
    check(backend.journal_debt_scopes() == {"s1", "s2", "s3"}, "debt scope mapping")
    check(len(reads) == 4, reads)


def main():
    with tempfile.TemporaryDirectory(prefix="v24-session-adapter-") as temp:
        env = type("Env", (), {"workspace_root": Path(temp)})()
        runtime = FakeRuntime()
        backend = AgentRuntimeBackend(runtime, env, mode="real", toolset="read")
        session_id = str(uuid.uuid4())
        result = backend.start(session_id=session_id, message="hello", toolset="read",
                               budget={"steps": 3}, run_key="k-start",
                               workspace_root=temp, model="fake")
        check(result.run_id and result.scope_id, result)
        check(result.binding["realm"] == "ui-" + session_id, result.binding)
        check(runtime.starts[-1][2][-1]["content"] == "hello", runtime.starts)
        check(result.run["status"] == "running", result.run)
        polled = backend.poll(result.run_id)
        check(polled["run"]["run_id"] == result.run_id, polled)

        # A terminal steer after a process restart rehydrates the persisted scope.
        runtime.caches.clear()
        seed = [{"role": "system", "content": "h"}, {"role": "user", "content": "next"}]
        second = backend.start(session_id=session_id, message="next", toolset="read",
                               budget={"steps": 3}, run_key="k-steer",
                               workspace_root=temp, model="fake", seed=seed,
                               binding=result.binding)
        check(second.binding["scope_id"] == result.binding["scope_id"], second.binding)
        check(runtime.starts[-1][2] == seed, runtime.starts[-1])
        check(runtime.rehydrated, runtime.rehydrated)

        backend.steer(second.run_id, "more", 1, "s-key")
        check(runtime.steered[-1][1] == "more", runtime.steered)
        backend.cancel(second.run_id, "c-key", generation=1)
        check(runtime.cancelled[-1][0] == second.run_id, runtime.cancelled)
        before = list(runtime.responded)
        try:
            backend.respond(second.run_id, "i", {"text": "x"}, 1, "r-key")
        except RuntimeError as exc:
            check(str(exc) == "waiting_unsupported", exc)
        else:
            raise AssertionError("real respond claimed success")
        check(runtime.responded == before, runtime.responded)
        print("[passed] real_respond_zero_write")
    for case in (generation_forwarded_steer, generation_forwarded_respond,
                 generation_forwarded_cancel, wait_check_forwarded,
                 generation_cas_enforced, wait_check_control_role,
                 step_returns_dispatch_for_model, duplicate_completion_once,
                 stale_completion_ignored, step_uses_explicit_run_id,
                 observe_returns_copies, observe_bounded_under_large_active_set,
                 journal_debt_scopes, debt_read_failure_preserves_dispatch,
                 prepare_policy_is_explicit, reader_error_does_not_end_discovery,
                 maintenance_does_not_prepare):
        case()
        print("[passed] " + case.__name__)
    print("[passed] v24 session backend adapter")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
