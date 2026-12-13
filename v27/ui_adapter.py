"""UI/CLI compatibility facade over the V27 six-verb session control API.

The facade owns only transient product composition: local attachment metadata,
deterministic successor templates, and asynchronous same-process driving.  All
command legality, replay/conflict, binding and run transitions are decided by
V24 through typed ports.  It deliberately does not expose the legacy run-level
mutating backend methods.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Mapping

from v27.adapters.v24_commands import ScopeResolution, ScopeResolutionError, V24SessionCommandAdapter
from v27.adapters.v24_driver import V24DriverPortAdapter
from v27.adapters.v24_queries import V24SessionQueryAdapter
from v27.providers.gateway import ProviderContractRejection, public_error_for_internal
from v27.runtime.recovery import RecoveryEvidenceError, validate_recovery_admission
from v27.runtime.worker import RuntimeWorker, SessionControlAPI, TERMINAL_STATUSES, send_exception_result
from v27.session.models import (
    CancelRequest,
    Cursor,
    PollRequest,
    RespondRequest,
    StartRequest,
    SteerRequest,
    WaitRequest,
    canonical_digest,
    derive_session_id,
    thaw_json,
)


def _err(code: str, *, retryable=False, session_id=None, **extra):
    value = {"ok": False, "error": {"code": code, "retryable": bool(retryable)}}
    if session_id is not None:
        value["session_id"] = str(session_id)
    value.update(extra)
    return value


def _fingerprint(binding):
    if binding is None:
        return None
    run = binding.run or {}
    return (
        str(binding.current_run_id), int(binding.binding_generation),
        str(run.get("status")), int(run.get("driving_generation") or 0),
        int(run.get("revision") or binding.revision or 0),
    )


class UiScopeResolver:
    """Resolve endpoint/catalog through the narrow V24 product seam."""

    def __init__(self, provisioner, scope_hint=None):
        self.provisioner = provisioner
        self.scope_hint = scope_hint or (lambda endpoint, session_id: None)
        self.provisioned = {}

    def resolve(self, principal: str, endpoint: str | None, catalog: Mapping[str, Any] | None) -> ScopeResolution:
        del principal
        if endpoint is None or catalog is None:
            raise ScopeResolutionError("config_unknown")
        try:
            catalog_value = thaw_json(catalog)
            session_id = self.provisioner.session_for_endpoint(endpoint)
            hint = self.scope_hint(endpoint, session_id)
            value = self.provisioner.provision(endpoint, catalog_value, scope_hint=hint)
        except (RuntimeError, ValueError, TypeError) as exc:
            raise ScopeResolutionError("config_unknown") from exc
        self.provisioned[endpoint] = dict(value)
        return ScopeResolution(
            value["scope_id"], value["owner_fiber_id"], canonical_digest(catalog_value),
        )


class V27UiKernelBackend:
    """Read/recovery/resource-cleanup seam; no legacy run-control verbs."""

    def __init__(self, runtime, kernel_backend):
        self.runtime = runtime
        self._kernel = kernel_backend
        self.driver_port = V24DriverPortAdapter(kernel_backend)

    @property
    def max_refresh(self):
        return self._kernel.max_refresh

    @max_refresh.setter
    def max_refresh(self, value):
        self._kernel.max_refresh = value
        self._kernel._kernel_driver.max_refresh = value

    @property
    def max_pages(self):
        return self._kernel.max_pages

    @max_pages.setter
    def max_pages(self, value):
        self._kernel.max_pages = value
        self._kernel._kernel_driver.max_pages = value

    def dispose_session(self, session):
        return self._kernel.dispose_session(session)

    def recover(self, session, binding):
        return self._kernel.recover(session, binding)

    def recover_start(self, session, intent, receipt):
        return self._kernel.recover_start(session, intent, receipt)

    def journal_debt_scopes(self):
        return self.driver_port.journal_debt_scopes()

    def interaction_payload(self, run):
        return self._kernel.interaction_payload(run)

    def close(self):
        self._kernel.close()


class V27UiCompatibilityDriver:
    """Hosted tick facade compatible with the existing UI root."""

    def __init__(self, service, *, lock_fd=None):
        self.service = service
        self.state = "RUNNING"
        self._lock_fd = lock_fd
        self._owns_lock = False
        self._faulted = set()
        self._frozen_sessions = set()

    @property
    def _inflight(self):
        return self.service.current_flight()

    def on_owner(self):
        return threading.get_ident() == self.service.owner

    def tick(self):
        if self.state == "FAILED":
            return None
        try:
            return self.service.tick()
        except HostContractError:
            self.state = "FAILED"
            raise
        except BaseException:
            self.state = "FAILED"
            raise

    def stop(self, timeout_s=5.0):
        del timeout_s
        if self.state != "FAILED":
            self.state = "STOPPING"
        self.service.close()
        if self.state != "FAILED":
            self.state = "STOPPED"


@dataclass
class _Flight:
    binding: object
    prepared: object
    future: object


class V27UiSessionService:
    """Service-shaped compatibility facade backed only by V27/V24 typed ports."""

    def __init__(self, *, store, backend: V27UiKernelBackend, composition,
                 gateway, lock_fd=None, mode="fake", toolset="read",
                 skills_block="", on_state=None, on_effect=None):
        self.store = store
        self.backend = backend
        self.mode = mode
        self.toolset = toolset
        self.skills_block = skills_block
        self.lock_fd = lock_fd
        self.principal = composition.principal
        self.provisioner = composition.provisioner
        self.resolver = UiScopeResolver(self.provisioner, self._scope_hint)
        self.commands = V24SessionCommandAdapter(composition.commands, self.resolver)
        self.queries = V24SessionQueryAdapter(composition.bindings, composition.queries)
        self.driver_port = backend.driver_port
        self.gateway = gateway
        self.worker = RuntimeWorker(self.driver_port, gateway, max_steps=1, reconcile_limit=1)
        self.read_api = SessionControlAPI(self.commands, self.queries, self.worker, endpoint="ui-read")
        self.driver = V27UiCompatibilityDriver(self, lock_fd=lock_fd)
        self.owner = threading.get_ident()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="v27-ui-io")
        self._flights: dict[str, _Flight] = {}
        self._catalogs: dict[str, dict] = {}
        self._active: set[str] = set()
        self._on_state = on_state or (lambda session_id, run: None)
        self._on_effect = on_effect or (lambda session_id, effect: None)
        self._closed = False

    # -- compatibility helpers -------------------------------------------------
    def current_flight(self):
        return next((item for item in self._flights.values() if not item.future.done()), None)

    def _scope_hint(self, endpoint: str, session_id: str):
        row = self.store.get(session_id)
        for binding in (row or {}).get("bindings", []):
            if binding.get("scope_id"):
                return str(binding["scope_id"])
        return None

    def _keys_and_cap(self, session_id):
        catalog = self.provisioner.catalog_for(session_id)
        return catalog["tool_keys"], int(catalog["completion_cap"]), catalog

    def _input_for(self, session_id, messages):
        keys, cap, _ = self._keys_and_cap(session_id)
        return {
            "messages": messages,
            "requires": [{"key": key} for key in keys],
            "max_output_tokens": cap,
        }

    def _budget(self, value=None):
        if isinstance(value, dict):
            return dict(value)
        return self.backend.runtime.limits.run_budget()

    def _resolve(self, session_id):
        return self.queries.resolve_session(self.principal, str(session_id))

    def _admission(self, binding, catalog):
        if catalog is None:
            return None
        return self.worker.context_factory.create_admission(
            principal_ref=self.principal,
            binding=binding,
            catalog=catalog,
        )

    @staticmethod
    def _public_provider_error(exc: ProviderContractRejection) -> RuntimeError:
        return RuntimeError(public_error_for_internal(exc.code))

    def _binding_metadata(self, session_id, run_id, provisioned):
        row = self.store.get(session_id) or {}
        catalog_value = provisioned["catalog"]
        return {
            "scope_id": str(provisioned["scope_id"]),
            "run_id": str(run_id),
            "realm": provisioned["realm"],
            "workspace_root": catalog_value["workspace_root"],
            "toolset": catalog_value["toolset"],
            "catalog_digest": catalog_value["catalog_digest"],
            "mode": self.mode,
            "limits_digest": catalog_value["limits_digest"],
        }

    def _mirror_run(self, session_id, run_id, provisioned, text, *, committed: bool):
        row = self.store.get(session_id)
        token = None
        if row is None:
            catalog_value = provisioned["catalog"]
            row, token = self.store.new_conversation(
                session_id=str(session_id), mode=self.mode,
                limits_digest=catalog_value["limits_digest"],
                workspace_root=catalog_value["workspace_root"],
                toolset=catalog_value["toolset"],
                catalog_digest=catalog_value["catalog_digest"],
            )
        if committed:
            binding = self._binding_metadata(session_id, run_id, provisioned)
            # Mirror the authoritative SQL binding into UI-local presentation
            # metadata without calling the legacy conversation mutation verb.
            row = self.store.get(session_id)
            known = {str(b.get("run_id")) for b in row.get("bindings", [])}
            row["bindings"] = [b for b in row.get("bindings", [])
                               if str(b.get("run_id")) != str(run_id)] + [binding]
            row["bindings"] = row["bindings"][-16:]
            row["active_binding"] = binding
            row["active_run_id"] = str(run_id)
            if str(run_id) not in known:
                row["run_no"] = int(row.get("run_no", 0)) + 1
            row["state"] = "active"
            row["session_revision"] = int(row.get("session_revision", 0)) + 1
            self.store.active_conversation_id = session_id
            self.store.flush()
            self.store.append_turn(conversation_id=session_id, run_id=str(run_id),
                                   seq=self.store.next_turn_seq(), user_text=text)
        return token

    def _register(self, session_id, catalog_value):
        self._catalogs[str(session_id)] = dict(catalog_value)
        self._active.add(str(session_id))


    def _command_generation(self, session_id, request_key):
        row = self.store.get(session_id) or {}
        value = (row.get("v27_command_generations") or {}).get(str(request_key))
        return None if value is None else int(value)

    def _record_command_generation(self, session_id, request_key, generation):
        row = self.store.get(session_id)
        if row is None:
            return
        values = dict(row.get("v27_command_generations") or {})
        values.setdefault(str(request_key), int(generation))
        row["v27_command_generations"] = values
        self.store.flush()

    def _admission_generation(self, session_id, request_key, binding, explicit=None):
        if explicit is not None:
            return int(explicit)
        saved = self._command_generation(session_id, request_key)
        if saved is not None:
            return saved
        return int((binding.run or {}).get("driving_generation") or 0)

    def _receipt_error(self, receipt, session_id):
        response = receipt.response if isinstance(receipt.response, Mapping) else {}
        error = response.get("error") if isinstance(response.get("error"), Mapping) else {}
        code = str(error.get("code") or "unknown")
        detail = error.get("detail") if isinstance(error.get("detail"), Mapping) else {}
        if receipt.disposition == "conflict":
            code = "session_exists" if detail.get("reason") == "session_binding_exists" else "request_conflict"
            return _err(code, session_id=session_id)
        if receipt.disposition == "stale":
            if code not in {"stale_generation", "already_terminal", "interaction_mismatch", "interaction_pending", "blocked_unknown"}:
                code = "stale_generation"
            return _err(code, retryable=True, session_id=session_id)
        if receipt.disposition == "invalid":
            return _err("invalid_args", session_id=session_id)
        return _err(code if code in {"not_found_or_denied", "blocked_unknown", "session_busy", "unknown"} else "unknown",
                    retryable=True, session_id=session_id)

    def _finish_write(self, session_id, receipt, prior, *, success_run=None):
        if receipt.disposition not in {"committed", "replay"}:
            return self._receipt_error(receipt, session_id)
        binding = self._resolve(session_id)
        if binding is None:
            return _err("unknown", retryable=True, session_id=session_id)
        disposition = receipt.disposition
        if disposition == "committed" and _fingerprint(prior) == _fingerprint(binding):
            disposition = "replay"
        return disposition, binding

    # -- six-verb product writes ----------------------------------------------
    def start(self, request, *, include_resume_token=False):
        try:
            message = str(request["message"])
            request_key = str(request["request_key"])
            if not message or not request_key:
                raise ValueError("invalid_args")
            client_key = "ui:" + request_key
            session_id = derive_session_id(client_key)
            endpoint = self.provisioner.endpoint_for(session_id)
            catalog_value = self.provisioner.catalog_for(session_id)
            supplied_input = request.get("input")
            if isinstance(supplied_input, Mapping) and isinstance(supplied_input.get("messages"), list):
                input_value = self._input_for(session_id, supplied_input["messages"])
            else:
                input_value = self._input_for(session_id, [{"role": "user", "content": message}])
            prior = self._resolve(session_id)
            typed = StartRequest(
                principal=self.principal, client_session_key=client_key,
                input=input_value, budget=self._budget(request.get("budget")),
                request_key=request_key, endpoint=endpoint, catalog=catalog_value,
            )
            try:
                receipt = self.commands.session_start(typed)
            except ScopeResolutionError as exc:
                return _err(exc.code, retryable=True, session_id=session_id)
            finished = self._finish_write(session_id, receipt, prior)
            if not isinstance(finished, tuple):
                return finished
            disposition, binding = finished
            endpoint_value = self.resolver.provisioned.get(endpoint)
            if endpoint_value is None:
                return _err("config_unknown", retryable=True, session_id=session_id)
            token = self._mirror_run(
                session_id, binding.current_run_id, endpoint_value, message,
                committed=disposition == "committed",
            )
            self._register(session_id, endpoint_value["catalog"])
            result = {
                "ok": True, "disposition": disposition,
                "session_id": str(session_id), "run_id": str(binding.current_run_id),
                "started": disposition == "committed",
            }
            if include_resume_token and token:
                result["resume_token"] = token
            return result
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")

    def _successor_input(self, session_id, message):
        history = self.store.history_block(session_id)
        return self._input_for(session_id, [
            {"role": "system", "content": history},
            {"role": "user", "content": message},
        ])

    def steer(self, request, *, require_history=False):
        try:
            session_id = str(request["session_id"])
            message = str(request["message"])
            request_key = str(request["request_key"])
            if not message or not request_key:
                raise ValueError("invalid_args")
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")
        prior = self._resolve(session_id)
        if prior is None:
            return _err("not_found_or_denied", session_id=session_id)
        run_id = str(prior.current_run_id)
        if request.get("expected_run_id") is not None and str(request.get("expected_run_id")) != run_id:
            return _err("stale_generation", retryable=True, session_id=session_id)
        run = prior.run or {}
        status = str(run.get("status"))
        if status == "waiting":
            return _err("interaction_pending", retryable=True, session_id=session_id)
        if status == "blocked_unknown":
            return _err("blocked_unknown", session_id=session_id)
        if require_history and status not in TERMINAL_STATUSES and not self.driver_port.has_history(run_id):
            return _err("session_busy", retryable=True, session_id=session_id)
        generation = self._admission_generation(session_id, request_key, prior)
        if status in TERMINAL_STATUSES:
            expected = (str(prior.session_id), str(prior.current_run_id), int(prior.binding_generation), status)

            def recheck():
                again = self._resolve(session_id)
                return again is not None and (
                    str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                    str((again.run or {}).get("status"))) == expected

            barrier = self.worker.run_terminal_barrier(prior, recheck)
            if not barrier.successor_allowed:
                return _err("teardown_uncertain", retryable=True, session_id=session_id)
        try:
            typed = SteerRequest(
                session_id=session_id, instruction=message,
                expected_run_id=run_id, expected_generation=generation,
                successor_input=self._successor_input(session_id, message),
                successor_budget=self._budget(), request_key=request_key,
            )
            receipt = self.commands.session_steer(typed, self.principal)
        except (ValueError, TypeError):
            return _err("invalid_args", session_id=session_id)
        finished = self._finish_write(session_id, receipt, prior)
        if not isinstance(finished, tuple):
            return finished
        disposition, binding = finished
        endpoint = self.provisioner.endpoint_for(session_id)
        provisioned = self.resolver.provisioned.get(endpoint)
        if provisioned is None:
            scope = self._scope_hint(endpoint, session_id)
            if scope:
                provisioned = self.provisioner.provision(endpoint, self.provisioner.catalog_for(session_id), scope_hint=scope)
                self.resolver.provisioned[endpoint] = provisioned
        if provisioned is None:
            return _err("config_unknown", retryable=True, session_id=session_id)
        if disposition == "committed":
            if str(binding.current_run_id) != run_id:
                self.worker.successor(prior)
            self._mirror_run(session_id, binding.current_run_id, provisioned, message, committed=True)
        self._register(session_id, provisioned["catalog"])
        self._record_command_generation(session_id, request_key, generation)
        return {"ok": True, "disposition": disposition, "session_id": session_id,
                "run_id": str(binding.current_run_id), "queued": status not in TERMINAL_STATUSES,
                "started": str(binding.current_run_id) != run_id, "superseded": False}

    def respond(self, request):
        try:
            session_id = str(request["session_id"])
            interaction_id = str(request["interaction_id"])
            request_key = str(request["request_key"])
            response = request["response"]
            if isinstance(response, str):
                response = {"text": response}
            if not isinstance(response, Mapping) or not request_key:
                raise ValueError("invalid_args")
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")
        prior = self._resolve(session_id)
        if prior is None:
            return _err("not_found_or_denied", session_id=session_id)
        generation = self._admission_generation(
            session_id, request_key, prior, request.get("expected_generation"),
        )
        try:
            typed = RespondRequest(
                session_id=session_id, interaction_id=interaction_id, response=response,
                expected_run_id=str(prior.current_run_id), expected_generation=generation,
                request_key=request_key,
            )
            receipt = self.commands.session_respond(typed, self.principal)
        except (ValueError, TypeError):
            return _err("invalid_args", session_id=session_id)
        finished = self._finish_write(session_id, receipt, prior)
        if not isinstance(finished, tuple):
            return finished
        disposition, binding = finished
        if disposition == "committed":
            text = response.get("text")
            if isinstance(text, str):
                self.store.append_turn(conversation_id=session_id, run_id=str(binding.current_run_id),
                                       seq=self.store.next_turn_seq(), user_text=text)
        self._active.add(session_id)
        self._record_command_generation(session_id, request_key, generation)
        return {"ok": True, "disposition": disposition, "session_id": session_id,
                "run_id": str(binding.current_run_id)}

    def respond_to_run(self, run_id, request):
        binding = self._resolve(request.get("session_id", ""))
        if binding is None or str(binding.current_run_id) != str(run_id):
            return _err("interaction_mismatch", session_id=request.get("session_id"))
        return self.respond(request)

    def cancel(self, request):
        try:
            session_id = str(request["session_id"])
            request_key = str(request["request_key"])
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")
        prior = self._resolve(session_id)
        if prior is None:
            return _err("not_found_or_denied", session_id=session_id)
        if request.get("expected_run_id") is not None and str(request.get("expected_run_id")) != str(prior.current_run_id):
            return _err("stale_generation", retryable=True, session_id=session_id)
        generation = self._admission_generation(session_id, request_key, prior)
        try:
            typed = CancelRequest(session_id=session_id, expected_run_id=str(prior.current_run_id),
                                  expected_generation=generation, request_key=request_key)
            receipt = self.commands.session_cancel(typed, self.principal)
        except (ValueError, TypeError):
            return _err("invalid_args", session_id=session_id)
        finished = self._finish_write(session_id, receipt, prior)
        if not isinstance(finished, tuple):
            return finished
        disposition, binding = finished
        if disposition == "committed":
            self.worker.stop(binding)
        self._active.add(session_id)
        return {"ok": True, "disposition": disposition, "session_id": session_id,
                "run_id": str(binding.current_run_id)}


    # -- six-verb authoritative reads ------------------------------------------
    @staticmethod
    def _cursor(value):
        if value is None or isinstance(value, Cursor):
            return value
        return Cursor.from_mapping(value)

    def poll(self, request):
        try:
            if isinstance(request, PollRequest):
                typed = request
            else:
                typed = PollRequest(str(request["session_id"]), self._cursor(request.get("cursor")))
            return self.read_api.poll(self.principal, typed).to_mapping()
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")

    def wait(self, request):
        try:
            if isinstance(request, WaitRequest):
                typed = request
            else:
                typed = WaitRequest(
                    str(request["session_id"]), self._cursor(request.get("cursor")),
                    int(request.get("timeout_ms", 0)),
                )
            return self.read_api.wait(self.principal, typed).to_mapping()
        except (KeyError, TypeError, ValueError):
            return _err("invalid_args")

    def recover_session(self, session_id, *, previous_admission=None):
        """Explicit lazy reattach for one known session; never scans sessions."""
        binding = self._resolve(session_id)
        if binding is None:
            return None
        endpoint = self.provisioner.endpoint_for(session_id)
        hint = self._scope_hint(endpoint, session_id)
        provisioned = self.provisioner.provision(
            endpoint, self.provisioner.catalog_for(session_id), scope_hint=hint,
        )
        self.resolver.provisioned[endpoint] = provisioned
        self._register(session_id, provisioned["catalog"])
        admission = self._admission(binding, provisioned["catalog"])
        if admission is not None:
            try:
                validate_recovery_admission(admission, previous_admission=previous_admission)
            except RecoveryEvidenceError as exc:
                raise RuntimeError("invalid_args") from exc
        return {"binding": binding, "scope_id": provisioned["scope_id"], "catalog": dict(provisioned["catalog"])}

    # -- local close/resource cleanup -----------------------------------------
    def close_session(self, session_id, request_key):
        row = self.store.get(session_id)
        if row is None:
            return _err("not_found_or_denied", session_id=session_id)
        flight = next((item for key, item in self._flights.items()
                       if key == str(session_id) and not item.future.done()), None)
        if flight is not None:
            return _err("session_busy", retryable=True, session_id=session_id)
        binding = self._resolve(session_id)
        if binding is not None and str((binding.run or {}).get("status")) not in TERMINAL_STATUSES:
            result = self.cancel({"session_id": session_id, "request_key": str(request_key) + ":cancel"})
            if not result.get("ok"):
                return result
            binding = self._resolve(session_id)
            if binding is not None:
                scope = str((binding.run or {}).get("scope_id"))
                try:
                    self.driver_port.step(scope, allow_dispatch=False)
                except Exception:
                    pass
                binding = self._resolve(session_id)
        if binding is not None and str((binding.run or {}).get("status")) not in TERMINAL_STATUSES:
            return _err("session_busy", retryable=True, session_id=session_id)
        try:
            self.backend.dispose_session(dict(row))
        except Exception:
            self.driver.state = "FAILED"
            return _err("close_incomplete", session_id=session_id)
        self.store.remove(session_id)
        self._active.discard(str(session_id))
        self._catalogs.pop(str(session_id), None)
        return {"ok": True}

    # -- reads/presentation -----------------------------------------------------
    def snapshot(self, session_id):
        binding = self._resolve(session_id)
        if binding is None:
            return {"error": {"code": "not_found_or_denied"}}
        return dict(binding.run or {})

    def _allowed(self, session_id, run_id):
        row = self.store.get(session_id)
        return bool(row and any(str(b.get("run_id")) == str(run_id) for b in row.get("bindings", [])))

    def presentation(self, session_id, run_id):
        if not self._allowed(session_id, run_id):
            return {"error": {"code": "not_found_or_denied"}}
        observed = self.driver_port.observe(run_id)
        return {"run": observed.run, "effects": list(observed.effects),
                "interaction_payload": self.backend.interaction_payload(observed.run)}

    def presentation_payload(self, session_id, run):
        if not self._allowed(session_id, run.get("run_id")):
            return None
        return self.backend.interaction_payload(run)

    def replay_run(self, session_id, run_id, emit):
        cursor = None
        while self._allowed(session_id, run_id):
            effects, cursor, pending = self.driver_port.replay_page(run_id, cursor)
            if emit(list(effects)) is False or not pending:
                break

    def resolve_run(self, run_id, *, session_id=None, token=None):
        row = self.store.find_by_token(token) if token else self.store.get(session_id)
        binding = next((b for b in (row or {}).get("bindings", []) if str(b.get("run_id")) == str(run_id)), None)
        if not row or not binding:
            return None
        return {"session_id": row["session_id"], "binding": dict(binding)}

    # -- asynchronous owner ticking --------------------------------------------
    def _emit_observation(self, session_id, run_id):
        observed = self.driver_port.observe(run_id)
        for effect in observed.effects:
            self._on_effect(session_id, effect)
        if observed.run:
            self._on_state(session_id, observed.run)
        return observed

    def _terminal_recheck(self, session_id, binding):
        expected = (str(binding.session_id), str(binding.current_run_id),
                    int(binding.binding_generation), str((binding.run or {}).get("status")))

        def recheck():
            again = self._resolve(session_id)
            return again is not None and (
                str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                str((again.run or {}).get("status"))) == expected
        return recheck

    def tick(self):
        if threading.get_ident() != self.owner:
            raise RuntimeError("runtime_thread_mismatch")
        session_ids = sorted(set(self._active) | {str(row.get("session_id")) for row in self.store.sessions
                                                  if row.get("state") == "active"})
        for session_id in session_ids:
            flight = self._flights.get(session_id)
            if flight is not None and not flight.future.done():
                # While captured external IO is in flight the owner performs no
                # DB reads/writes for that session.  Besides preserving the V24
                # IDLE-before-IO evidence boundary, this avoids concurrent use
                # of the owner-thread database connections.
                continue
            if flight is not None and flight.future.done():
                self._flights.pop(session_id, None)
                try:
                    result = flight.future.result()
                except Exception as exc:
                    result = send_exception_result(exc, flight.prepared.identity)
                self.worker.finish_dispatch(flight.prepared, result)
                # Completion is one owner activation.  Do not cascade into the
                # next authoritative step before callers have a chance to read
                # and legally cancel/steer the just-settled run state.
                continue
            binding = self._resolve(session_id)
            if binding is None:
                self._active.discard(session_id)
                continue
            run_id = str(binding.current_run_id)
            status = str((binding.run or {}).get("status"))
            if status in TERMINAL_STATUSES and session_id not in self._flights:
                self.worker.run_terminal_barrier(binding, self._terminal_recheck(session_id, binding))
                self._emit_observation(session_id, run_id)
                self._active.discard(session_id)
                continue
            if session_id not in self._flights and status not in TERMINAL_STATUSES:
                catalog = self._catalogs.get(session_id)
                registration = self.worker.attach(binding, "ui")
                try:
                    admission = self._admission(binding, catalog)
                    prepared = self.worker.prepare_dispatch(
                        binding, registration, catalog, admission=admission, expected_principal=self.principal,
                    )
                except ProviderContractRejection as exc:
                    raise self._public_provider_error(exc) from None
                if prepared is not None:
                    self.worker.validate_owner_open(prepared.owner)
                    future = self._executor.submit(self.gateway.send, prepared.owner, prepared.captured)
                    self._flights[session_id] = _Flight(binding, prepared, future)
                    # The provider thread may begin immediately after submit.
                    # Do not touch owner-thread DB connections in this same
                    # activation; the next owner tick observes the dispatch.
                    continue
            self._emit_observation(session_id, run_id)

    def stop_io(self):
        self._executor.shutdown(wait=False, cancel_futures=True)

    def close(self):
        if not self._closed:
            self._closed = True
            self.stop_io()
            for flight in list(self._flights.values()):
                if not flight.future.done():
                    continue
                try:
                    result = flight.future.result()
                except Exception as exc:
                    result = self.worker.result_from_send_exception(flight.prepared.identity, exc)
                try:
                    self.worker.finish_dispatch(flight.prepared, result)
                except Exception as exc:
                    self.worker.record_shutdown_debt(
                        flight.prepared.owner.owner_key, reason="close_finish_failed",
                        error_type=type(exc).__name__,
                    )
            self._flights.clear()
            try:
                self.worker.close()
            finally:
                self.backend.close()


def compose_ui_service(*, store, backend, composition, gateway, lock_fd=None,
                       mode="fake", toolset="read", skills_block="", on_state=None, on_effect=None):
    return V27UiSessionService(
        store=store, backend=backend, composition=composition, gateway=gateway,
        lock_fd=lock_fd, mode=mode, toolset=toolset, skills_block=skills_block,
        on_state=on_state, on_effect=on_effect,
    )


__all__ = [
    "UiScopeResolver",
    "V27UiCompatibilityDriver",
    "V27UiKernelBackend",
    "V27UiSessionService",
    "compose_ui_service",
]
