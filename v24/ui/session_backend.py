"""Deprecated compatibility shell over the kernel driver and AgentRuntime.

SQL session bindings/commands are the control authority.  The legacy
SessionService/``sessions.json`` control plane is deprecated and frozen in
production composition; this class remains for kernel-driver delegation,
read/recovery compatibility, and explicit legacy freeze tests.  It must not
gain feature surface or act as a second session-binding authority.

Compatibility status: deprecated-control-plane.
"""
from __future__ import annotations

import base64
import copy
import dataclasses
import hashlib
import json
from pathlib import Path

from v24.host.canonical import pg_jsonb_text
from v24.host.db import HostContractError, HostDBError, is_error
from v24.kernel.driver import KERNEL_OFFLOAD, KernelDriverAdapter
from v24.session.models import StartResult
from v24.ui.control import principal_from_dsn

OFFLOAD = KERNEL_OFFLOAD
from v24.ui import catalog


class AgentRuntimeBackend:
    """Map deprecated compatibility calls onto one AgentRuntime scope.

    The adapter is owner-thread only, like ``AgentRuntime`` itself.  ``respond``
    is intentionally unsupported in S0 real mode; the durable run and its
    interaction remain inspectable, but no provider answer is fabricated.
    """

    def __init__(self, runtime, env, *, mode, toolset, limits=None,
                 max_pages=1, max_refresh=16, allow_legacy_control=True):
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
        self.allow_legacy_control = allow_legacy_control
        self._kernel_driver = KernelDriverAdapter(
            runtime, workspace_root=str(env.workspace_root),
            max_pages=max_pages, max_refresh=max_refresh, offload_kinds=OFFLOAD)

    # -- DriverPort compatibility delegates ------------------------------
    def step(self, scope_id, *, allow_dispatch=True):
        return self._kernel_driver.step(scope_id, allow_dispatch=allow_dispatch)

    def complete(self, scope_id, token, outcome):
        return self._kernel_driver.complete(scope_id, token, outcome)

    def observe(self, run_id):
        return self._kernel_driver.observe(run_id)

    def journal_debt_scopes(self):
        return self._kernel_driver.journal_debt_scopes()

    def rehydrate(self, scope_id, realm, toolset):
        return self._kernel_driver.rehydrate(scope_id, realm, toolset)

    def has_history(self, run_id):
        return self._kernel_driver.has_history(run_id)

    def replay_page(self, run_id, cursor=None):
        return self._kernel_driver.replay_page(run_id, cursor)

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
        self._kernel_driver.close()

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

    def _assert_legacy_control(self):
        if not self.allow_legacy_control:
            raise RuntimeError("legacy_control_frozen")

    def _sql_session_binding_exists(self, session_id):
        """Read-only authority probe used by the M3 legacy freeze.

        SQL is authoritative. A not-found answer is false; any other failure is
        propagated so callers fail closed instead of reopening a shadow writer.
        """
        principal = principal_from_dsn(self.env.admin_dsn)
        value = self.runtime.db.resolve_session(principal, session_id)
        if is_error(value):
            if value.get("error", {}).get("code") == "not_found_or_denied":
                return False
            raise HostDBError(value)
        return isinstance(value, dict) and isinstance(value.get("session"), dict)

    def start(self, *, session_id, message, toolset, budget, run_key,
              workspace_root, model, seed=None, binding=None):
        self._assert_legacy_control()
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
        self._assert_legacy_control()
        value = self.runtime.cancel(run_id, request_key, expected_generation=generation)
        if isinstance(value, dict) and value.get("disposition") in (
                "committed", "replay", "deferred"):
            try:
                value["run"] = self.runtime.run_state(run_id).get("run")
            except Exception:
                pass
        return value

    def steer(self, run_id, message, generation, request_key):
        self._assert_legacy_control()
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
        self._assert_legacy_control()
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
