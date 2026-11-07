"""S0 AgentRuntime adapter for the headless SessionService.

The service owns the host ledger (``sessions.json`` v2).  This adapter owns the
PostgreSQL runtime: scope creation, installs, run start/poll and the existing
run-level control verbs.  It is deliberately not imported by the legacy UI
unless ``V24_SESSION_API`` selects the service path.
"""
from __future__ import annotations

import base64
import copy
import dataclasses
from functools import partial
import hashlib
import json
from pathlib import Path

from v24.host.canonical import pg_jsonb_text
from v24.host.db import HostContractError, HostDBError, is_error
from v24.host.worker import RoundStats, execute_dispatch
from v24.session.models import Observation, StartResult, StepResult

OFFLOAD = ("model_call",)
from v24.ui import catalog


class AgentRuntimeBackend:
    """Map a session command onto one AgentRuntime scope.

    The adapter is owner-thread only, like ``AgentRuntime`` itself.  ``respond``
    is intentionally unsupported in S0 real mode; the durable run and its
    interaction remain inspectable, but no provider answer is fabricated.
    """

    def __init__(self, runtime, env, *, mode, toolset, limits=None,
                 max_pages=1, max_refresh=16):
        self.runtime = runtime
        self.env = env
        self.mode = mode
        self.toolset = toolset
        self.limits = limits or runtime.limits
        for cap in (max_pages, max_refresh):
            if type(cap) is not int or cap < 1:
                raise ValueError("invalid_discovery_cap")
        self.max_pages = max_pages
        self.max_refresh = max_refresh
        self._prepared = None
        self._tasks = {}
        self._record_offsets = {}
        self._closed = False

    @staticmethod
    def _task_arguments(scope_id, token):
        # Exclude owner-only context/adapter objects. Finish always uses the
        # original PreparedRound, never state supplied by a completion caller.
        return copy.deepcopy((str(scope_id), token.scope_id, token.effect_id,
                              token.run_id, token.driver_epoch, token.kind,
                              token.digest, token.token))

    @staticmethod
    def _outcome_arguments(outcome):
        error = outcome.error
        return (outcome.disposition, copy.deepcopy(outcome.value), outcome.wall_ms,
                None if error is None else (type(error), repr(error.args)))

    def _step_result(self, scope_id, stats, *, dispatch=None, token=None):
        # RoundStats alone does not certify that recovery indexes are empty.
        if dispatch is not None:
            # No fallible DB bookkeeping after dispatch_started and before
            # handing the task to the driver. The dispatch itself proves debt.
            debt = True
        else:
            try:
                debt = str(scope_id) in self.journal_debt_scopes()
            except Exception as exc:
                if {c.__name__ for c in type(exc).__mro__} & {
                        "HostCrash", "JournalCorrupt", "HostContractError"}:
                    raise
                debt = None  # unknown retains debt; never retry a finished task
        return StepResult(progress=bool(stats.progress), dispatch=dispatch,
                          token=token, idle=stats.idle,
                          pending_work=None if debt is None else bool(stats.pending_work or debt),
                          recovery_has_more=None if debt is None else bool(stats.recovery_has_more))

    def step(self, scope_id, *, allow_dispatch=True):
        worker = self.runtime.worker
        if not allow_dispatch:
            # W3's allow_dispatch=False means synchronous execution preparation,
            # NOT maintenance-only. Never prepare fresh/recovered IO here.
            worker.db.assert_all_idle()
            stats = RoundStats(reconciled=worker._reconcile(scope_id))
            live, expired = worker._orphan_state(scope_id)
            if live:
                stats.skipped += 1
                stats.idle = False
            elif expired or worker._expired_claims(scope_id):
                stats.recovered = worker._recover(scope_id)
                stats.settled += stats.recovered
                stats.idle = not bool(stats.recovered)
            worker.db.assert_all_idle()
            return self._step_result(scope_id, stats)
        if self._prepared is not None:
            raise HostContractError("dispatch_in_flight")
        prepared = worker.prepare(scope_id, offload_kinds=OFFLOAD)
        pending = prepared.dispatch
        if pending is None:
            return self._step_result(scope_id, prepared.stats)
        if pending.kind not in OFFLOAD:
            raise HostContractError("unexpected_offload_kind")
        self._prepared = prepared
        arguments = self._task_arguments(scope_id, pending)
        if pending.task_id in self._tasks:
            raise HostContractError("duplicate_dispatch_task")
        self._tasks[pending.task_id] = (arguments, False, None)
        return self._step_result(scope_id, prepared.stats,
                                 dispatch=partial(execute_dispatch, pending),
                                 token=pending)

    def complete(self, scope_id, token, outcome):
        # Fence before worker.finish (and therefore before ALL journal writes).
        arguments = self._task_arguments(scope_id, token)
        outcome_arguments = self._outcome_arguments(outcome)
        prior = self._tasks.get(token.task_id)
        if prior is not None:
            expected, consumed, previous_outcome = prior
            if arguments != expected or (consumed and outcome_arguments != previous_outcome):
                raise HostContractError("contradictory_completion")
            if consumed:
                return StepResult()
        prepared = self._prepared
        current = prepared.dispatch if prepared is not None else None
        if (current is None or token.task_id != current.task_id
                or token.driver_epoch != current.driver_epoch
                or token.driver_epoch != self.runtime.worker.driver_epoch):
            self._tasks[token.task_id] = (arguments, True, outcome_arguments)
            return StepResult()
        if arguments != self._task_arguments(current.scope_id, current):
            raise HostContractError("contradictory_completion")
        # Consume even if a fatal finish/crash hook raises. Recovery owns the
        # durable journal from that point; a callback must never retry finish.
        self._tasks[token.task_id] = (arguments, True, outcome_arguments)
        self._prepared = None
        stats = self.runtime.worker.finish(prepared, outcome)
        return self._step_result(scope_id, stats)

    def observe(self, run_id):
        discovery = self.runtime.discovery(run_id)
        self.runtime.advance(discovery, max_pages=self.max_pages,
                             max_refresh=self.max_refresh)
        projection = self.runtime.run_state(run_id)
        if not isinstance(projection.get("run"), dict):
            raise RuntimeError("not_found_or_denied")
        offset = self._record_offsets.get(str(run_id), 0)
        end = min(len(discovery.records), offset + self.max_refresh)
        observation = Observation(copy.deepcopy(projection["run"]),
                                  tuple(copy.deepcopy(discovery.records[offset:end])),
                                  pending=bool(discovery.has_more or discovery.active
                                               or end < len(discovery.records)))
        # Advance only after successful projection/copy: a failed poll must not
        # swallow finalized deltas discovered by advance on this same tick.
        # Delivery is capped too: repeated failed polls may accumulate a tail.
        self._record_offsets[str(run_id)] = end
        return observation

    def journal_debt_scopes(self):
        journal = self.runtime.journal
        effect_ids = set(journal.prepared_without_dispatch())
        effect_ids.update(journal.pending_settlements())
        effect_ids.update(journal.unfinished_dispatches())
        scopes = set()
        for effect_id in effect_ids:
            response = self.runtime.db.host_effect(effect_id)
            if is_error(response):
                raise HostDBError(response)
            effect = response.get("effect")
            if not isinstance(effect, dict) or not effect.get("scope_id"):
                raise HostDBError({"error": {"code": "debt_scope_unknown"}})
            scopes.add(str(effect["scope_id"]))
        return scopes

    def rehydrate(self, scope_id, realm, toolset):
        self.runtime.rehydrate(scope_id, realm, str(self.env.workspace_root), toolset)

    def has_history(self, run_id):
        return bool(self.runtime.worker._history(run_id))

    def replay_page(self, run_id, cursor=None):
        # A fresh reader never consumes the driver's finalized-delta offsets.
        from v24.ui.control import Discovery
        discovery, offset = cursor if cursor is not None else (Discovery(run_id=run_id), 0)
        self.runtime.advance(discovery, max_pages=self.max_pages, max_refresh=self.max_refresh)
        end = min(len(discovery.records), offset + self.max_refresh)
        effects = tuple(copy.deepcopy(discovery.records[offset:end]))
        pending = bool(discovery.has_more or discovery.active or end < len(discovery.records))
        return effects, (discovery, end), pending

    def interaction_payload(self, run):
        interaction = run.get("interaction") or {}
        if not interaction:
            return None
        effect = self.runtime.db.host_effect(interaction["interaction_id"]).get("effect") or {}
        result = ((effect.get("outcome") or {}).get("body") or {}).get("result") or {}
        return copy.deepcopy((result.get("interaction") or
                              (result.get("result") or {}).get("interaction") or {}).get("payload", {}))

    def dispose_session(self, session):
        """Dispose terminal scopes after service cancellation, without driving IO."""
        bindings = session.get("bindings", [])
        for binding in bindings:
            run = self.poll(binding["run_id"]).get("run") or {}
            if run.get("status") not in ("completed", "cancelled", "failed"):
                raise RuntimeError("session_busy")
        scopes = {b["scope_id"]: b for b in bindings}
        for scope, binding in scopes.items():
            self._validate_binding(binding)
            realm = binding.get("realm", "")
            if scope not in self.runtime.caches:
                self.rehydrate(scope, realm, binding.get("toolset", self.toolset))
            self.runtime.uninstall_tools(scope, [f.identity for f in catalog.families(realm, self.toolset)])
            self.runtime.close_scope(scope)

    def close(self):
        if not self._closed:
            self._closed = True
            self.runtime.close()

    def _limits_digest(self):
        values = dataclasses.asdict(self.limits)
        values["budget_items"] = sorted(self.limits.budget_items)
        return hashlib.sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def _binding(self, *, scope, realm, run_id, binding=None):
        value = dict(binding or {})
        value.update({
            "scope_id": str(scope),
            "realm": realm,
            "run_id": str(run_id),
            "workspace_root": str(self.env.workspace_root),
            "toolset": self.toolset,
            "catalog_digest": catalog.catalog_digest(catalog.families(realm, self.toolset)),
            "mode": self.mode,
            "limits_digest": self._limits_digest(),
        })
        return value

    def start(self, *, session_id, message, toolset, budget, run_key,
              workspace_root, model, seed=None, binding=None):
        binding = dict(binding or {})
        scope = binding.get("scope_id")
        realm = binding.get("realm")
        if scope and scope not in self.runtime.caches:
            self.runtime.rehydrate(scope, realm, str(self.env.workspace_root), self.toolset)
        if not scope:
            realm = f"ui-{session_id}"
            scope = self.runtime.create_scope(realm)
            self.runtime.install_tools(scope, catalog.families(realm, self.toolset))
        realm = realm or f"ui-{session_id}"
        owner = self.runtime.fiber_for(scope, "v24.ui.pi_tools")
        messages = seed if isinstance(seed, list) and seed else [
            {"role": "user", "content": message}]
        emitted = self.runtime.start_run(
            scope, owner, messages, toolset=self.toolset, budget=budget,
            key=run_key)
        run_id = str(emitted[0])
        projection = self.runtime.run_state(run_id)
        run = projection.get("run") or {}
        out_binding = self._binding(scope=scope, realm=realm, run_id=run_id,
                                    binding=binding)
        return StartResult(run_id=run_id, scope_id=str(scope), realm=realm,
                           binding=out_binding, run=run)

    def poll(self, run_id, after_revision=0):
        value = self.runtime.run_state(run_id, after_revision)
        if isinstance(value, dict) and isinstance(value.get("run"), dict):
            return value
        return {"v": 1, "error": {"code": "not_found_or_denied"}}

    def wait_check(self, run_id, registration_generation, epoch_no, after_event_seq):
        value = self.runtime.wait_check(run_id, registration_generation, epoch_no,
                                        after_event_seq)
        if isinstance(value.get("error"), dict) and value["error"].get("code") == "registration_stale":
            projection = self.poll(run_id)
            if isinstance(projection.get("error"), dict):
                return projection
            return {"stale": True, "run": projection["run"], "events": []}
        return value

    def cancel(self, run_id, request_key, *, generation):
        value = self.runtime.cancel(run_id, request_key, expected_generation=generation)
        if isinstance(value, dict) and value.get("disposition") in (
                "committed", "replay", "deferred"):
            try:
                value["run"] = self.runtime.run_state(run_id).get("run")
            except Exception:
                pass
        return value

    def steer(self, run_id, message, generation, request_key):
        value = self.runtime.steer(run_id, message, request_key,
                                   expected_generation=generation)
        if isinstance(value, dict) and value.get("disposition") in (
                "committed", "replay", "deferred"):
            value.setdefault("queued", True)
            value.setdefault("superseded", False)
            try:
                value["run"] = self.runtime.run_state(run_id).get("run")
            except Exception:
                pass
        return value

    def respond(self, run_id, interaction_id, response, generation, request_key):
        # S0 real mode has no durable interaction outcome in the provider
        # adapter.  Never claim a respond that did not happen.
        if self.mode == "real":
            raise RuntimeError("waiting_unsupported")
        return self.runtime.respond(run_id, interaction_id, response, request_key,
                                    expected_generation=generation)

    def _validate_binding(self, binding):
        expected = self._binding(scope=binding.get("scope_id"),
                                 realm=binding.get("realm", ""),
                                 run_id=binding.get("run_id"))
        for field in ("workspace_root", "toolset", "catalog_digest", "mode", "limits_digest"):
            if field not in binding or binding[field] is None:
                continue
            saved, current = binding[field], expected[field]
            if field == "workspace_root":
                saved, current = Path(saved).resolve(), Path(current).resolve()
            if saved != current:
                raise RuntimeError("catalog_changed")

    def recover_start(self, session, intent, receipt):
        """Resolve an unbound start by its durable key; never call start again."""
        value = self.runtime.db.host_request(intent["run_key"])
        if is_error(value):
            if value["error"].get("code") == "not_found_or_denied":
                return None
            raise HostDBError(value)
        # Fence the saved profile before checking profile-dependent input.
        # Even an unbound hit must remain replay-only under a changed profile.
        self._validate_binding({key: session[key] for key in (
            "workspace_root", "toolset", "mode", "limits_digest")
            if session.get(key) is not None})
        try:
            request = value["request"]
            raw = base64.b64decode("".join(request["request_bytes_base64"].split()), validate=True)
            payload = json.loads(raw)
            response = request["response"]
            norm = receipt["normalized_request"]
            scope = payload["scope_id"]
            realm = f"ui-{session['session_id']}"
            families = catalog.families(realm, self.toolset)
            expected_input = {
                "messages": [{"role": "user", "content": norm["message"]}],
                "requires": [{"key": key} for key in catalog.toolset_keys(self.toolset, families)],
                "max_output_tokens": self.limits.completion_cap,
            }
            if (payload["input"].get("requires") != expected_input["requires"]
                    or payload["input"].get("max_output_tokens") != expected_input["max_output_tokens"]):
                raise RuntimeError("catalog_changed")
            if (request["request_key"] != intent["run_key"]
                    or request["kind"] != "command_start"
                    or raw != pg_jsonb_text(payload).encode()
                    or hashlib.sha256(raw).hexdigest() != request["request_digest_hex"]
                    or payload["input"] != expected_input
                    or payload["budget"] != norm["budget"]
                    or response.get("disposition") != "committed"
                    or response.get("effect_id") != request["effect_id"]):
                raise ValueError("identity")
            run_id = response["emitted"][0]
            projection = self.poll(run_id)
            run = projection["run"]
            if (run["run_id"] != run_id or run["scope_id"] != scope
                    or run["owner_fiber_id"] != payload["owner_fiber_id"]):
                raise ValueError("identity")
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise RuntimeError("recovery_pending") from exc
        binding = self._binding(scope=scope, realm=realm, run_id=run_id)
        return StartResult(run_id=run_id, scope_id=scope, realm=realm,
                           binding=binding, run=run)

    def recover(self, session, binding):
        """Read first; only running/waiting runs need live plugin caches."""
        scope = binding.get("scope_id")
        realm = binding.get("realm", "")
        if not scope:
            raise RuntimeError("setup_incomplete")
        run_id = session.get("active_run_id") or binding.get("run_id")
        if not run_id:
            return None
        projection = self.poll(run_id)
        if is_error(projection):
            raise HostDBError(projection)
        run = projection["run"]
        self._validate_binding(binding)
        if run.get("scope_id") != scope:
            raise RuntimeError("catalog_changed")
        if run.get("status") in ("running", "waiting") and scope not in self.runtime.caches:
            self.runtime.rehydrate(scope, realm, binding.get("workspace_root", str(self.env.workspace_root)),
                                   binding.get("toolset", self.toolset))
        return run
