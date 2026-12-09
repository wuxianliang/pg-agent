"""Deprecated legacy session-control compatibility service.

SQL session bindings/commands are the control authority.  This service is kept
for explicit compatibility/import/freeze tests and read-only inspection; its
control-authority surface is deprecated, frozen for SQL-controlled rows, and
must not gain feature surface.  Compatibility status: deprecated-control-plane.
"""
from __future__ import annotations

import copy
import time
import uuid
from pathlib import Path

from . import wire
from .driver import SessionDriver, SessionSerialDomain
from .store import SessionStore, StoreError
from .locking import AlreadyRunning, acquire_lock, release_lock
from .models import StartResult

_SAFE_ERRORS = frozenset({
    "invalid_args", "request_conflict", "not_found_or_denied", "scope_closed",
    "provider_unavailable", "dependency_unresolved", "budget_exceeded",
    "catalog_changed", "workspace_mismatch", "setup_incomplete", "session_busy",
    "session_closed", "owner_fenced", "invalid_run", "receipt_missing",
    "already_terminal", "interaction_pending", "interaction_mismatch",
    "not_waiting", "stale_generation", "waiting_unsupported", "blocked_unknown",
    "legacy_control_frozen",
})


def _error_code(exc):
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code in _SAFE_ERRORS:
        return code
    text = str(exc)
    return text if text in _SAFE_ERRORS else "provider_unavailable"


class _RecoveryCommitError(RuntimeError):
    """Abort construction if a local recovery commit cannot finish."""


class SessionService:
    """Deprecated compatibility service; not a session-binding authority."""

    def __init__(self, store, backend, *, principal_id="local", driver=None, lock_fd=None,
                 allow_legacy_start=True):
        self.store = store
        self.backend = backend
        self.principal_id = principal_id
        self.driver = driver
        self.lock_fd = lock_fd  # borrowed from a hosted composition root
        self.allow_legacy_start = allow_legacy_start
        self.domain = SessionSerialDomain(store)
        self._wait_rotation = 0
        self._wait_read_cache = None
        self._recovery_errors = {}
        self.store.on_session_change = self._changed

    @classmethod
    def open(cls, data_dir, backend_factory, *, principal_id="local", lock_fd=None,
             allow_legacy_start=True):
        """Construct everything on a fresh owner, lock before store/backend.

        backend_factory() opens its resources on this thread. A supplied fd is
        borrowed; only this composition root's own acquisition is released.
        """
        def build(driver):
            directory = Path(data_dir)
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                fd = lock_fd if lock_fd is not None else acquire_lock(directory)
            except AlreadyRunning as exc:
                raise RuntimeError("env_locked") from exc
            backend = None
            try:
                store = SessionStore(directory)  # constructor performs load()
                backend = backend_factory()
                store.read_run = lambda run_id: backend.poll(run_id).get("run")
                service = cls(store, backend, principal_id=principal_id, driver=driver,
                              allow_legacy_start=allow_legacy_start)
                # Give initialize ownership before recovery, which can fail.
                driver._lock_fd = fd
                driver._owns_lock = lock_fd is None
                return service
            except BaseException:
                try:
                    if backend is not None:
                        backend.close()
                finally:
                    if lock_fd is None:
                        release_lock(fd)
                raise
        return SessionDriver.headless(build).service

    def _owner(self, fn, *args, **kwargs):
        if self.driver is None:
            return fn(*args, **kwargs)
        try:
            self.driver._admission()
            if self.driver.on_owner():
                result = fn(*args, **kwargs)
                self.driver.resolve_waiters()
                return result
            return self.driver.call(fn, *args, **kwargs)
        except BaseException as exc:
            if self.driver._fatal(exc):
                self.driver._fail()
            if not isinstance(exc, RuntimeError) or str(exc) not in ("driver_stopped", "driver_failed"):
                raise
            return wire.error_envelope(fn.__name__.removeprefix("_").removesuffix("_owner").removesuffix("_locked"),
                                       "provider_unavailable")

    def _backend_call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except BaseException as exc:
            if self.driver is not None and self.driver._fatal(exc):
                self.driver._fail()
            raise

    def _sql_controlled(self, session_id, *, mark_store=False):
        """True when SQL/V24 session binding authority exists for this row.

        Compatibility backends without a binding lookup are unimported legacy-only.
        Lookup failure fails closed; absence of a binding is never cached so an
        offline import becomes visible to a long-lived process.
        """
        lookup = getattr(self.backend, "_sql_session_binding_exists", None)
        if not callable(lookup):
            return False
        try:
            controlled = bool(lookup(session_id))
        except Exception:
            controlled = True
        if controlled and mark_store:
            self.store.freeze_control(session_id)
        return controlled

    def _control_freeze_code(self, session_id):
        if self.driver is not None:
            self.driver._resolve_bindings()
            if session_id in self.driver._frozen_sessions:
                return "session_busy"
        if self._sql_controlled(session_id, mark_store=True):
            return "legacy_control_frozen"
        return None

    def _control_frozen(self, session_id):
        return self._control_freeze_code(session_id) is not None

    def _current_binding(self, session):
        if self.driver is not None and not session.get("active_run_id"):
            resolved = self.driver._resolved_bindings.get(session["session_id"])
            if resolved is not None:
                return resolved
        return session.get("active_binding")

    def _changed(self, session_id):
        self.domain.notify()
        if self.driver is not None:
            self.driver.mark_dirty(session_id)

    # UI attachment support stays on the owner and returns detached values.
    def resolve_run(self, run_id, *, session_id=None, token=None):
        return self._owner(self._resolve_run_owner, run_id, session_id, token)

    def _resolve_run_owner(self, run_id, session_id, token):
        with self.domain.enter():
            row = self.store.find_by_token(token) if token else self.store.get(session_id)
            binding = next((b for b in (row or {}).get("bindings", [])
                            if b["run_id"] == run_id), None)
            if not binding or row.get("owner_principal_id") != self.principal_id:
                return None
            return copy.deepcopy({"session_id": row["session_id"], "binding": binding})

    def presentation(self, session_id, run_id):
        return self._owner(self._presentation_owner, session_id, run_id)

    def _presentation_owner(self, session_id, run_id):
        with self.domain.enter():
            row = self.store.get(session_id)
            if (not row or row.get("owner_principal_id") != self.principal_id
                    or not any(b["run_id"] == run_id for b in row["bindings"])):
                return {"error": {"code": "not_found_or_denied"}}
            # Poll preserves the API event contract; observe addresses the selected
            # retained run without ever changing the durable active binding.
            polled = self._poll_one(session_id, None, True, single=True)
            observed = self._backend_call(self.backend.observe, run_id)
            if self.driver is not None and observed.pending:
                binding = next(b for b in row["bindings"] if b["run_id"] == run_id)
                self.driver._pending_observations[run_id] = (binding["scope_id"], session_id)
            payload = self.backend.interaction_payload(observed.run)
            return copy.deepcopy({"run": observed.run, "effects": observed.effects,
                                  "interaction_payload": payload, "poll": polled})

    def presentation_payload(self, session_id, run):
        # Driver callbacks already run on owner, including STOPPING finishes.
        # Do not enter admission or recursively resolve waiters mid-observation.
        if self.driver is not None and self.driver.on_owner():
            return self._presentation_payload_owner(session_id, run)
        return self._owner(self._presentation_payload_owner, session_id, run)

    def _presentation_payload_owner(self, session_id, run):
        row = self.store.get(session_id)
        if (not row or row.get("owner_principal_id") != self.principal_id
                or not any(b["run_id"] == run.get("run_id") for b in row["bindings"])):
            return None
        return copy.deepcopy(self.backend.interaction_payload(run))

    def replay_run(self, session_id, run_id, emit):
        """Replay bounded, independent presentation pages to an attachment."""
        def page(cursor=None):
            row = self.store.get(session_id)
            if (not row or row.get("owner_principal_id") != self.principal_id
                    or not any(b["run_id"] == run_id for b in row["bindings"])):
                return
            effects, cursor, pending = self._backend_call(self.backend.replay_page, run_id, cursor)
            if emit(copy.deepcopy(effects)) is False:
                return
            if pending and self.driver is not None:
                self.driver.submit(lambda: page(cursor))
        return self._owner(page)

    def respond_to_run(self, run_id, request):
        return self._owner(self._respond_to_run_owner, run_id, request)

    def _respond_to_run_owner(self, run_id, request):
        row = self.store.get(request["session_id"])
        if not row or self._current_run_id(row) != run_id:
            return wire.error_envelope("respond", "interaction_mismatch")
        return self.respond(request)

    def close_session(self, session_id, request_key):
        return self._owner(self._close_session_owner, session_id, request_key)

    def _close_session_owner(self, session_id, request_key):
        with self.domain.enter():
            if self.driver is not None and self.driver._inflight is not None:
                return {"ok": False, "error": {"code": "session_busy", "retryable": True}}
            row = self.store.get(session_id)
            if not row or row.get("owner_principal_id") != self.principal_id:
                return {"ok": False, "error": {"code": "not_found_or_denied"}}
            frozen_code = self._control_freeze_code(session_id)
            if frozen_code:
                return {"ok": False, "error": {"code": frozen_code}}
            run_id = self._current_run_id(row)
            if run_id and self._projection(run_id).get("run", {}).get("status") not in (
                    "completed", "cancelled", "failed", "blocked_unknown"):
                result = self.cancel({"session_id": session_id, "request_key": request_key,
                                      "expected_run_id": run_id})
                if not result.get("ok"):
                    return result
            try:
                self._backend_call(self.backend.dispose_session, copy.deepcopy(row))
            except Exception as exc:
                return {"ok": False, "error": {"code": _error_code(exc)}}
            self.store.remove(session_id)
            self._changed(session_id)
            return {"ok": True}

    # ---- helpers -------------------------------------------------------------

    def _current_run_id(self, session):
        run_id = session.get("active_run_id")
        if run_id:
            return run_id
        binding = self._current_binding(session)
        if binding and self.driver is not None:
            return binding.get("run_id")
        bindings = session.get("bindings") or []
        return bindings[-1].get("run_id") if bindings else None

    def _projection(self, run_id):
        if not run_id:
            return {}
        value = self._backend_call(self.backend.poll, str(run_id), 0)
        if not isinstance(value, dict):
            raise wire.WireError("provider_unavailable", "projection")
        if isinstance(value.get("error"), dict):
            code = value["error"].get("code", "provider_unavailable")
            raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
        return value

    def _start_result(self, value, *, session_id, workspace_root, toolset):
        if isinstance(value, StartResult):
            result = value
        elif isinstance(value, dict):
            if isinstance(value.get("error"), dict):
                code = value["error"].get("code", "provider_unavailable")
                raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
            result = StartResult(
                run_id=value.get("run_id"),
                scope_id=value.get("scope_id"),
                realm=value.get("realm"),
                binding=value.get("binding") or {},
                run=value.get("run"),
            )
        elif isinstance(value, (tuple, list)) and value:
            result = StartResult(run_id=value[0],
                                 binding=value[1] if len(value) > 1 and isinstance(value[1], dict) else {})
        else:
            raise wire.WireError("provider_unavailable", "start_result")
        if not isinstance(result.run_id, str) or not result.run_id:
            raise wire.WireError("provider_unavailable", "run_id")
        run = result.run or {}
        if not run:
            try:
                run = self._projection(result.run_id).get("run") or {}
            except wire.WireError:
                run = {}
        if not run:
            run = {"run_id": result.run_id, "status": "running", "revision": 1,
                   "epoch_no": 1, "registration_generation": 1, "driving_generation": 1}
        binding = dict(result.binding or {})
        binding["run_id"] = result.run_id
        if result.scope_id is not None:
            binding.setdefault("scope_id", result.scope_id)
        if result.realm is not None:
            binding.setdefault("realm", result.realm)
        binding.setdefault("workspace_root", str(Path(workspace_root).resolve()) if workspace_root else "")
        binding.setdefault("toolset", toolset or "")
        binding.setdefault("at", run.get("created_at") or "")
        if not isinstance(binding.get("scope_id"), str):
            raise wire.WireError("setup_incomplete", "scope_id")
        return result, run, binding

    def _deferred(self, session, *, run_id, code, command_id=None):
        error = {"code": code}
        envelope = wire.start_envelope(
            disposition="deferred", session=session, run=None, run_id=run_id,
            started=False, error=error)
        if command_id is not None:
            try:
                self.store.freeze_deferred(session["session_id"], command_id, envelope)
            except StoreError:
                pass
        return envelope

    def _replay(self, receipt):
        envelope = copy.deepcopy(receipt.get("original_envelope"))
        if not isinstance(envelope, dict):
            return None
        if receipt.get("frozen_deferred"):
            envelope["ok"] = False
            envelope["disposition"] = "deferred"
            envelope["started"] = False
            return envelope
        envelope["ok"] = True
        envelope["disposition"] = "replay"
        envelope["started"] = bool(envelope.get("run_id"))
        envelope["error"] = None
        return envelope

    # ---- start ---------------------------------------------------------------

    def start(self, request, *, include_resume_token=False):
        return self._owner(self._start_owner, request, include_resume_token=include_resume_token)

    def _start_owner(self, request, *, include_resume_token=False):
        with self.domain.enter():
            try:
                norm = wire.normalize_start(request)
            except wire.WireError as exc:
                return wire.error_envelope("start", exc.code, message=exc.message)
            if not self.allow_legacy_start:
                return wire.error_envelope("start", "legacy_control_frozen")
            hit = self.store.get_start(self.principal_id, norm["key_hash"])
            if hit is not None:
                return self._replay_start(hit, norm)
            session_id = str(uuid.uuid4())
            run_key = f"s:{session_id}:start:{norm['key_hash'][:32]}"
            command_id = str(uuid.uuid4())
            name = norm["normalized"]["session_name"]
            if not name:
                name = norm["normalized"]["message"][:40]
            try:
                _, resume_token = self.store.begin_start(
                    session_id=session_id, principal_id=self.principal_id,
                    key_hash=norm["key_hash"], command_id=command_id,
                    run_key=run_key, normalized_request=norm["normalized"],
                    digest=norm["digest"], name=name,
                    metadata={
                        "toolset": norm["normalized"]["toolset"],
                        "workspace_root": norm["normalized"]["workspace_root"],
                        "model": norm["normalized"]["model"] or "deepseek-flash",
                    })
            except StoreError as exc:
                return wire.error_envelope("start", _error_code(exc))
            session = self.store.get(session_id)
            try:
                value = self._backend_call(self.backend.start,
                    session_id=session_id,
                    message=norm["normalized"]["message"],
                    toolset=norm["normalized"]["toolset"],
                    budget=norm["normalized"]["budget"],
                    run_key=run_key,
                    workspace_root=norm["normalized"]["workspace_root"],
                    model=norm["normalized"]["model"],
                )
                result, run, binding = self._start_result(
                    value, session_id=session_id,
                    workspace_root=norm["normalized"]["workspace_root"],
                    toolset=norm["normalized"]["toolset"])
            except Exception as exc:
                return self._deferred(session, run_id=getattr(exc, "run_id", None),
                                      code=_error_code(exc), command_id=command_id)
            holder = {}
            def build_envelope(session_row, _run_id):
                envelope = wire.start_envelope(
                    disposition="committed", session=session_row, run=run,
                    run_id=result.run_id, started=True, error=None)
                holder["envelope"] = envelope
                return envelope
            try:
                self.store.complete_start(
                    session_id=session_id, owner_epoch=session["pending_intent"]["owner_epoch"],
                    run_id=result.run_id, binding=binding,
                    message=norm["normalized"]["message"], envelope_factory=build_envelope)
            except Exception as exc:
                return self._deferred(session, run_id=result.run_id,
                                      code=_error_code(exc), command_id=command_id)
            self._changed(session_id)
            # Attachment-only capability: disclose once, after the receipt has
            # been copied. Never persist plaintext tokens in public receipts.
            if include_resume_token:
                holder["envelope"]["resume_token"] = resume_token
            return holder["envelope"]

    def _replay_start(self, hit, norm):
        session_id = hit.get("session_id")
        session = self.store.get(session_id)
        if session is None:
            return wire.error_envelope("start", "not_found_or_denied")
        frozen_code = self._control_freeze_code(session_id)
        if frozen_code:
            return wire.error_envelope("start", frozen_code, session_id=session_id)
        if hit.get("digest") not in (None, norm["digest"]):
            return wire.error_envelope("start", "request_conflict", session_id=session_id)
        receipt = self.store.get_receipt(session_id, "start", norm["key_hash"])
        if receipt is not None:
            replay = self._replay(receipt)
            if replay is not None:
                return replay
        # Intent without a frozen response: return the same deferred answer and
        # freeze it so a later call cannot turn the same key into a commit.
        pending = session.get("pending_intent") or {}
        return self._deferred(session, run_id=pending.get("run_id"),
                              code="setup_incomplete",
                              command_id=(receipt or {}).get("command_id"))

    # ---- recovery ------------------------------------------------------------

    def recover(self):
        # Startup recovery is the sole operation allowed before admission opens.
        if self.driver is not None and self.driver.on_owner() and self.driver.state == "STARTING":
            return self._recover_owner()
        return self._owner(self._recover_owner)

    def _recover_start(self, session, intent):
        receipt = next((r for r in session.get("receipts", [])
                        if r.get("command_id") == intent.get("command_id")), None)
        if receipt is None:
            raise StoreError("receipt_missing")
        if (receipt.get("op") != "start" or receipt.get("digest") != intent.get("digest")
                or wire.sha256_hex(receipt.get("normalized_request")) != intent.get("digest")
                or receipt.get("run_request_key") != intent.get("run_key")):
            raise RuntimeError("recovery_pending")
        lookup = getattr(self.backend, "recover_start", None)
        value = self._backend_call(lookup, session, intent, receipt) if lookup else None
        if value is None:
            return False
        norm = receipt["normalized_request"]
        result, run, binding = self._start_result(
            value, session_id=session["session_id"],
            workspace_root=norm.get("workspace_root"), toolset=norm.get("toolset"))
        try:
            self.store.complete_start(
                session_id=session["session_id"], owner_epoch=intent["owner_epoch"],
                run_id=result.run_id, binding=binding, message=norm["message"],
                envelope_factory=lambda row, rid: wire.start_envelope(
                    disposition="committed", session=row, run=run, run_id=rid, started=True))
        except Exception as exc:
            # Do not flush a partially mutated live row by freezing a response.
            # Disk's existing two-file window remains C-23; construction fails.
            raise _RecoveryCommitError("recovery_commit_failed") from exc
        self._recovery_errors.pop(session["session_id"], None)
        self._changed(session["session_id"])
        return True

    def _recover_owner(self):
        """Rebuild live scopes without re-opening terminal runs.

        ``recover`` is deliberately idempotent.  A session with a persisted
        start intent but no committed run is frozen as ``recovery_pending``;
        it is never treated as a fresh start.  The adapter owns provider/worker
        rehydrate and must not replay a terminal run.
        """
        counts = {"sessions": 0, "recovered": 0, "terminal": 0,
                  "deferred": 0, "errors": 0}
        with self.domain.enter():
            for session in list(self.store.sessions):
                counts["sessions"] += 1
                sid = session["session_id"]
                if self._sql_controlled(sid, mark_store=True):
                    # Imported/SQL-bound rows are recovered exclusively by the V24/V27
                    # typed authority. Legacy recovery must not consume or repair their
                    # command-intent shadow state.
                    continue
                if session.get("state") == "closed":
                    counts["terminal"] += 1
                    continue
                intent = session.get("pending_intent")
                if isinstance(intent, dict) and intent.get("phase") in ("intent", "deferred"):
                    if session.get("state") == "starting" and not session.get("active_run_id"):
                        try:
                            if self._recover_start(session, intent):
                                intent = None
                        except _RecoveryCommitError:
                            raise
                        except Exception as exc:
                            if self.driver is not None and self.driver._fatal(exc):
                                raise
                            counts["errors"] += 1
                            code = _error_code(exc)
                            if code in ("catalog_changed", "workspace_mismatch"):
                                self._recovery_errors[session["session_id"]] = "catalog_changed"
                            elif str(exc) != "recovery_pending":
                                # A failed read is not evidence of a miss. Keep
                                # an unpublished intent available for retry.
                                self._recovery_errors[session["session_id"]] = "provider_unavailable"
                                continue
                    if intent is None:
                        pass  # Continue below with the recovered durable binding.
                    elif intent.get("phase") == "deferred":
                        # An answer may already have been published. A miss or
                        # invalid identity must not change its replay bytes.
                        counts["deferred"] += 1
                        continue
                    else:
                        self._freeze_recovery_pending(session, intent, counts)
                        continue
                binding = session.get("active_binding")
                if not binding:
                    continue
                try:
                    run = self._backend_call(self.backend.recover, session, binding)
                except Exception as exc:
                    if self.driver is not None and self.driver._fatal(exc):
                        raise
                    self._recovery_errors[session["session_id"]] = (
                        "catalog_changed" if _error_code(exc) in ("catalog_changed", "workspace_mismatch")
                        else "provider_unavailable")
                    if self.driver is not None and self._recovery_errors[session["session_id"]] != "catalog_changed":
                        self.driver._fault(binding["scope_id"])
                    counts["errors"] += 1
                    continue
                self._recovery_errors.pop(session["session_id"], None)
                if self.driver is not None and isinstance(run, dict):
                    self.driver.seed_observation(run)
                if isinstance(run, dict) and wire.public_status(session, run) in (
                        "completed", "failed", "cancelled", "blocked_unknown"):
                    counts["terminal"] += 1
                else:
                    counts["recovered"] += 1
        return counts

    def _freeze_recovery_pending(self, session, intent, counts):
        envelope = {
            "v": wire.API_VERSION, "op": intent.get("op", "start"),
            "ok": False, "disposition": "deferred",
            "session_id": session.get("session_id"),
            "run_id": None, "started": False,
            "error": {"code": "recovery_pending"},
            "snapshot": wire.snapshot(session, None),
        }
        envelope["cursor"] = envelope["snapshot"]["cursor"]
        try:
            if intent.get("op", "start") == "start":
                self.store.freeze_deferred(session["session_id"], intent["command_id"], envelope)
            else:
                self.store.freeze_command(session["session_id"], intent["command_id"], envelope)
            counts["deferred"] += 1
        except StoreError:
            counts["errors"] += 1

    # ---- steer / respond -----------------------------------------------------

    def _replay_command(self, receipt):
        envelope = copy.deepcopy(receipt.get("original_envelope"))
        if not isinstance(envelope, dict):
            return None
        envelope["disposition"] = "deferred" if receipt.get("frozen_deferred") else "replay"
        return envelope

    def _reject_command(self, session, op, norm, code, *, details=None, run=None):
        command_id = str(uuid.uuid4())
        try:
            self.store.begin_command(
                session["session_id"], principal_id=self.principal_id, op=op,
                key_hash=norm["key_hash"], command_id=command_id,
                normalized_request=norm["normalized"], digest=norm["digest"],
                target_run_id=(run or {}).get("run_id"))
        except StoreError as exc:
            return wire.error_envelope(op, _error_code(exc), session_id=session["session_id"])
        snap = wire.snapshot(session, run)
        error = {"code": code}
        if details is not None:
            error["details"] = details
        envelope = {
            "v": wire.API_VERSION, "op": op, "ok": False,
            "disposition": "rejected", "session_id": session["session_id"],
            "run_id": (run or {}).get("run_id"), "error": error,
            "snapshot": snap, "cursor": snap["cursor"],
        }
        self.store.complete_command(session["session_id"], command_id, envelope,
                                    outcome="rejected",
                                    target_run_id=(run or {}).get("run_id"))
        return envelope

    def steer(self, request, *, require_history=False):
        try:
            norm = wire.normalize_steer(request)
        except wire.WireError as exc:
            return wire.error_envelope("steer", exc.code, message=exc.message)
        response = self._owner(self._steer_locked, request, require_history=require_history)
        if norm["wait"] and response.get("ok"):
            waited = self.wait({"session_id": norm["session_id"],
                                "cursor": response["cursor"],
                                "timeout_ms": norm["timeout_ms"],
                                "include_events": False})
            response["wake"] = waited.get("wake", {"ready": False, "reason": "none"})
            if "snapshot" in waited:
                response["snapshot"] = waited["snapshot"]
                response["cursor"] = waited["cursor"]
        return response

    def _steer_locked(self, request, *, require_history=False):
        with self.domain.enter():
            try:
                norm = wire.normalize_steer(request)
            except wire.WireError as exc:
                return wire.error_envelope("steer", exc.code, message=exc.message)
            session = self.store.get(norm["session_id"])
            if session is None:
                return wire.error_envelope("steer", "not_found_or_denied")
            sid = norm["session_id"]
            frozen_code = self._control_freeze_code(sid)
            if frozen_code:
                return wire.error_envelope("steer", frozen_code, session_id=sid)
            if session.get("state") == "closed":
                return wire.error_envelope("steer", "session_closed", session_id=sid)
            receipt = self.store.get_receipt(sid, "steer", norm["key_hash"])
            if receipt is not None:
                if receipt.get("digest") not in (None, norm["digest"]):
                    return wire.error_envelope("steer", "request_conflict", session_id=sid)
                replay = self._replay_command(receipt)
                if replay is not None:
                    return replay
            if sid in self._recovery_errors:
                return wire.error_envelope("steer", self._recovery_errors[sid], session_id=sid)
            run_id = self._current_run_id(session)
            run = None
            if run_id:
                try:
                    run = self._projection(run_id).get("run")
                except wire.WireError as exc:
                    return wire.error_envelope("steer", exc.code, session_id=sid)
            status = wire.public_status(session, run)
            if norm["expected_run_id"] is not None and norm["expected_run_id"] != run_id:
                return wire.error_envelope("steer", "stale_generation", session_id=sid)
            generation = int((run or {}).get("driving_generation", 0) or 0)
            if (norm["expected_generation"] is not None
                    and norm["expected_generation"] != generation):
                return wire.error_envelope("steer", "stale_generation", session_id=sid)

            if session.get("state") == "starting" or session.get("pending_intent"):
                return self._reject_command(session, "steer", norm,
                                            "setup_incomplete" if session.get("pending_intent")
                                            else "session_busy", run=run)
            if status == "waiting_for_input":
                interaction = (run or {}).get("interaction") or {}
                return self._reject_command(session, "steer", norm, "interaction_pending",
                                            details={"interaction_id": interaction.get("interaction_id")},
                                            run=run)
            if status == "blocked_unknown":
                return self._reject_command(session, "steer", norm, "blocked_unknown", run=run)
            if status == "starting":
                return self._reject_command(session, "steer", norm, "setup_incomplete", run=run)

            if (require_history and status == "running"
                    and not self._backend_call(self.backend.has_history, run_id)):
                return {"ok": False, "error": {"code": "session_busy", "retryable": True}}

            if status in ("completed", "failed", "cancelled", "closed", "idle"):
                command_id = str(uuid.uuid4())
                run_key = f"s:{sid}:steer:{norm['key_hash'][:32]}"
                pending = {"op": "steer", "command_id": command_id,
                           "variant": "steer_new_run", "run_key": run_key,
                           "owner_epoch": int(session.get("session_revision", 0)) + 1,
                           "phase": "intent"}
                try:
                    self.store.begin_command(
                        sid, principal_id=self.principal_id, op="steer",
                        key_hash=norm["key_hash"], command_id=command_id,
                        normalized_request=norm["normalized"], digest=norm["digest"],
                        pending_intent=pending)
                except StoreError as exc:
                    return wire.error_envelope("steer", _error_code(exc), session_id=sid)
                try:
                    value = self._backend_call(self.backend.start,
                        session_id=sid, message=norm["message"],
                        toolset=session.get("toolset") or None,
                        budget=wire.normalize_budget(None), run_key=run_key,
                        workspace_root=session.get("workspace_root"),
                        model=session.get("model"),
                        seed=self._seed_messages(sid, norm["message"]),
                        binding=self._current_binding(session))
                    result, new_run, binding = self._start_result(
                        value, session_id=sid,
                        workspace_root=session.get("workspace_root"),
                        toolset=session.get("toolset"))
                except Exception as exc:
                    snap = wire.snapshot(session, run)
                    envelope = {
                        "v": wire.API_VERSION, "op": "steer", "ok": False,
                        "disposition": "deferred", "session_id": sid,
                        "run_id": None, "started": False, "queued": False,
                        "superseded": False, "error": {"code": _error_code(exc)},
                        "snapshot": snap, "cursor": snap["cursor"],
                    }
                    self.store.freeze_command(sid, command_id, envelope)
                    return envelope
                holder = {}
                def build_steer_envelope(session_row):
                    envelope = {
                        "v": wire.API_VERSION, "op": "steer", "ok": True,
                        "disposition": "committed", "session_id": sid,
                        "run_id": result.run_id, "started": True,
                        "queued": False, "superseded": False,
                        "snapshot": wire.snapshot(session_row, new_run),
                    }
                    envelope["cursor"] = envelope["snapshot"]["cursor"]
                    holder["envelope"] = envelope
                    return envelope
                try:
                    self.store.complete_steer_run(sid, command_id, result.run_id,
                                                  binding, norm["message"],
                                                  build_steer_envelope)
                except Exception as exc:
                    snap = wire.snapshot(session, run)
                    envelope = {
                        "v": wire.API_VERSION, "op": "steer", "ok": False,
                        "disposition": "deferred", "session_id": sid,
                        "run_id": result.run_id, "started": False, "queued": False,
                        "superseded": False, "error": {"code": _error_code(exc)},
                        "snapshot": snap, "cursor": snap["cursor"],
                    }
                    self.store.freeze_command(sid, command_id, envelope)
                    return envelope
                self._changed(sid)
                return holder["envelope"]

            # Active run: queue the instruction on the same run.
            command_id = str(uuid.uuid4())
            try:
                self.store.begin_command(
                    sid, principal_id=self.principal_id, op="steer",
                    key_hash=norm["key_hash"], command_id=command_id,
                    normalized_request=norm["normalized"], digest=norm["digest"],
                    target_run_id=run_id)
            except StoreError as exc:
                return wire.error_envelope("steer", _error_code(exc), session_id=sid)
            try:
                value = self._backend_call(self.backend.steer, run_id, norm["message"], generation,
                                           self._command_key("steer", norm))
                if isinstance(value, dict) and isinstance(value.get("error"), dict):
                    code = value["error"].get("code", "provider_unavailable")
                    raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
            except Exception as exc:
                code = _error_code(exc)
                snap = wire.snapshot(session, run)
                if code in ("already_terminal", "interaction_pending",
                            "blocked_unknown", "stale_generation"):
                    envelope = {
                        "v": wire.API_VERSION, "op": "steer", "ok": False,
                        "disposition": "rejected", "session_id": sid,
                        "run_id": run_id, "started": False, "queued": False,
                        "superseded": False, "error": {"code": code},
                        "snapshot": snap, "cursor": snap["cursor"],
                    }
                    self.store.complete_command(sid, command_id, envelope,
                                                outcome="rejected", target_run_id=run_id)
                    return envelope
                envelope = {
                    "v": wire.API_VERSION, "op": "steer", "ok": False,
                    "disposition": "deferred", "session_id": sid,
                    "run_id": run_id, "started": False, "queued": False,
                    "superseded": False, "error": {"code": code},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.freeze_command(sid, command_id, envelope)
                return envelope
            if isinstance(value, dict) and isinstance(value.get("run"), dict):
                run = value["run"]
            else:
                try:
                    run = self._projection(run_id).get("run") or run
                except wire.WireError:
                    pass
            queued = bool(value.get("queued", True)) if isinstance(value, dict) else True
            superseded = bool(value.get("superseded", False)) if isinstance(value, dict) else False
            holder = {}
            def build_active_envelope(session_row):
                envelope = {
                    "v": wire.API_VERSION, "op": "steer", "ok": True,
                    "disposition": "committed", "session_id": sid,
                    "run_id": run_id, "started": False,
                    "queued": queued, "superseded": superseded,
                    "snapshot": wire.snapshot(session_row, run),
                }
                envelope["cursor"] = envelope["snapshot"]["cursor"]
                holder["envelope"] = envelope
                return envelope
            try:
                self.store.complete_steer_active(sid, command_id, run_id,
                                                  norm["message"], build_active_envelope)
            except Exception as exc:
                snap = wire.snapshot(session, run)
                envelope = {
                    "v": wire.API_VERSION, "op": "steer", "ok": False,
                    "disposition": "deferred", "session_id": sid,
                    "run_id": run_id, "started": False, "queued": False,
                    "superseded": False, "error": {"code": _error_code(exc)},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.freeze_command(sid, command_id, envelope)
                return envelope
            self._changed(sid)
            return holder["envelope"]

    def respond(self, request):
        return self._owner(self._respond_owner, request)

    def _respond_owner(self, request):
        with self.domain.enter():
            try:
                norm = wire.normalize_respond(request)
            except wire.WireError as exc:
                return wire.error_envelope("respond", exc.code, message=exc.message)
            session = self.store.get(norm["session_id"])
            if session is None:
                return wire.error_envelope("respond", "not_found_or_denied")
            sid = norm["session_id"]
            frozen_code = self._control_freeze_code(sid)
            if frozen_code:
                return wire.error_envelope("respond", frozen_code, session_id=sid)
            if session.get("state") == "closed":
                return wire.error_envelope("respond", "session_closed", session_id=sid)
            receipt = self.store.get_receipt(sid, "respond", norm["key_hash"])
            if receipt is not None:
                if receipt.get("digest") not in (None, norm["digest"]):
                    return wire.error_envelope("respond", "request_conflict", session_id=sid)
                replay = self._replay_command(receipt)
                if replay is not None:
                    return replay
            if sid in self._recovery_errors:
                return wire.error_envelope("respond", self._recovery_errors[sid], session_id=sid)
            run_id = self._current_run_id(session)
            if not run_id:
                return wire.error_envelope("respond", "not_waiting", session_id=sid)
            try:
                run = self._projection(run_id).get("run")
            except wire.WireError as exc:
                return wire.error_envelope("respond", exc.code, session_id=sid)
            status = wire.public_status(session, run)
            if status in ("completed", "failed", "cancelled", "blocked_unknown"):
                return wire.error_envelope("respond", "already_terminal", session_id=sid,
                                           details={"status": status})
            if status != "waiting_for_input":
                return wire.error_envelope("respond", "not_waiting", session_id=sid)
            interaction = (run or {}).get("interaction") or {}
            if interaction.get("interaction_id") != norm["interaction_id"]:
                return wire.error_envelope("respond", "interaction_mismatch", session_id=sid)
            generation = int((run or {}).get("driving_generation", 0) or 0)
            if (norm["expected_generation"] is not None
                    and norm["expected_generation"] != generation):
                return wire.error_envelope("respond", "stale_generation", session_id=sid)
            command_id = str(uuid.uuid4())
            try:
                self.store.begin_command(
                    sid, principal_id=self.principal_id, op="respond",
                    key_hash=norm["key_hash"], command_id=command_id,
                    normalized_request=norm["normalized"], digest=norm["digest"],
                    target_run_id=run_id)
            except StoreError as exc:
                return wire.error_envelope("respond", _error_code(exc), session_id=sid)
            try:
                value = self._backend_call(self.backend.respond, run_id, norm["interaction_id"],
                                             norm["response"], generation,
                                             self._command_key("respond", norm))
                if isinstance(value, dict) and isinstance(value.get("error"), dict):
                    code = value["error"].get("code", "provider_unavailable")
                    raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
            except Exception as exc:
                code = _error_code(exc)
                snap = wire.snapshot(session, run)
                envelope = {
                    "v": wire.API_VERSION, "op": "respond", "ok": False,
                    "disposition": "rejected", "session_id": sid,
                    "run_id": run_id, "error": {"code": code},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.complete_command(sid, command_id, envelope,
                                            outcome="rejected", target_run_id=run_id)
                return envelope
            try:
                run = self._projection(run_id).get("run") or run
            except wire.WireError:
                pass
            snap = wire.snapshot(session, run)
            envelope = {
                "v": wire.API_VERSION, "op": "respond", "ok": True,
                "disposition": "committed", "session_id": sid,
                "run_id": run_id, "consumed_interaction_id": norm["interaction_id"],
                "snapshot": snap, "cursor": snap["cursor"],
            }
            self.store.complete_command(sid, command_id, envelope,
                                        outcome="committed", target_run_id=run_id)
            self._changed(sid)
            return envelope

    # ---- wait ----------------------------------------------------------------

    def _wait_projection(self, run_id):
        cache = self._wait_read_cache
        if cache is None:
            return self._projection(run_id)
        projections, _ = cache
        if run_id not in projections:
            try:
                projections[run_id] = self._projection(run_id)
            except wire.WireError as exc:
                projections[run_id] = exc
        if isinstance(projections[run_id], wire.WireError):
            raise projections[run_id]
        return projections[run_id]

    def _wait_page(self, run, registration, epoch, after):
        key = (run["run_id"], registration, after)
        pages = self._wait_read_cache[1] if self._wait_read_cache is not None else {}
        if key not in pages:
            value = self._backend_call(self.backend.wait_check, run["run_id"],
                                       registration, epoch, after)
            pages[key] = value
        value = pages[key]
        if not isinstance(value, dict):
            raise wire.WireError("provider_unavailable")
        if isinstance(value.get("error"), dict):
            code = value["error"].get("code")
            raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
        return value

    def _read_state(self, session_id, cursor, include_events, *, baseline=False):
        with self.domain.enter():
            session = self.store.get(session_id)
            if session is None:
                return {"error": "not_found_or_denied"}
            # Copy ONLY public snapshot fields, never receipts, intents, tokens
            # or canonical command requests. No live store object escapes.
            fields = ("session_id", "name", "state", "workspace_root", "toolset", "model",
                      "created_at", "updated_at", "run_no", "user_turn_no", "session_revision")
            public = {key: copy.deepcopy(session[key]) for key in fields if key in session}
            run_id = self._current_run_id(session)
            try:
                projection = (self._wait_projection(run_id) if self.driver is not None
                              else self._projection(run_id))
                run = wire.run_view(projection.get("run"))
                same_run = (isinstance(cursor, dict) and cursor.get("session_id") == session_id
                            and cursor.get("run_id") == (run or {}).get("run_id"))
                event_seq = cursor.get("event_seq", 0) if same_run else 0
                if type(event_seq) is not int or event_seq < 0:
                    event_seq = 0
                stale = False
                if self.driver is not None and run:
                    # Check run identity BEFORE using the old registration. A
                    # new run always starts with its OWN generation and seq=0.
                    registration = (cursor.get("registration_generation", 0) if same_run
                                    else run.get("registration_generation", 0))
                    page = self._wait_page(run, registration, run.get("epoch_no", 0), event_seq)
                    stale = bool(page.get("stale"))
                    run = wire.run_view(page.get("run")) or run
                    events = [] if stale else page.get("events", [])
                else:
                    events = projection.get("events", [])
                if not isinstance(events, list):
                    events = []
                events = copy.deepcopy([event for event in events if isinstance(event, dict)][:64])
                high = max([0] + [event.get("seq", 0) for event in events
                                  if type(event.get("seq")) is int])
                if stale:
                    event_seq = 0
                elif baseline and cursor is None:
                    event_seq = high
                elif include_events:
                    event_seq = max(event_seq, high)
                snap = wire.snapshot(public, run, event_seq=event_seq)
                return {"run": run, "snapshot": snap, "events": events,
                        "high_water": high, "stale": stale}
            except wire.WireError as exc:
                return {"error": exc.code}

    def _baseline_page(self, session_id, previous):
        """One fresh metadata read + one suffix page per owner job."""
        state = self._read_state(session_id, previous, True, baseline=True)
        if "error" in state:
            return state, True
        current = state["snapshot"]["cursor"]
        if previous is not None and (
                previous.get("run_id"), previous.get("registration_generation")) != (
                current.get("run_id"), current.get("registration_generation")):
            # Discard all accumulated high-water when identity changes. Retry
            # on the next owner job, even if this page happened to be short.
            return None, False
        if state.get("stale"):
            return None, False
        return current, len(state["events"]) < 64

    def _wait_response(self, session_id, reason, state, *, include_events, cursor):
        snap = state["snapshot"]
        if self.driver is None and reason == "epoch":
            # Preserve the M1-M3 driverless wire contract. Driver paging uses
            # the actual returned sequence, including ordinary epoch wakes.
            snap = copy.deepcopy(snap)
            snap["cursor"]["event_seq"] = 0
        ready = reason not in ("timeout", "none")
        response = {
            "v": wire.API_VERSION,
            "op": "wait",
            "ok": True,
            "disposition": "read",
            "session_id": session_id,
            "run_id": snap["cursor"].get("run_id"),
            "wake": {"ready": ready, "reason": reason},
            "snapshot": snap,
            "events": copy.deepcopy(state["events"]) if include_events and reason in (
                "run_started", "terminal", "interaction", "epoch", "event") else [],
            "cursor": snap["cursor"],
            "changed": ready or (wire.changed(cursor, snap["cursor"])
                                 if cursor is not None else True),
        }
        if reason == "interaction":
            interaction = snap.get("interaction") or {}
            response["interaction_id"] = interaction.get("interaction_id")
        return response

    def _evaluate(self, session_ids, base_cursors, include_events, *, rotation):
        """Read detached states and decide a winner; never sleep or publish."""
        states, errors = {}, {}
        for sid in session_ids:
            state = self._read_state(sid, base_cursors.get(sid), include_events,
                                     baseline=sid not in base_cursors)
            if "error" in state:
                errors[sid] = {"code": state["error"]}
            else:
                states[sid] = state
        if errors:
            return {"errors": errors}
        for index in range(len(session_ids)):
            sid = session_ids[(rotation + index) % len(session_ids)]
            base = base_cursors.get(sid, states[sid]["snapshot"]["cursor"])
            reason = wire.wake_reason(base, states[sid]["snapshot"], include_events=include_events)
            if states[sid].get("stale") and reason not in ("run_started", "terminal", "interaction"):
                reason = "epoch"
            if reason:
                return sid, reason, states
        return None, None, states

    def _wait_error(self, handle, code):
        if not handle.many:
            return wire.error_envelope("wait", code, session_id=handle.session_ids[0])
        return {"v": wire.API_VERSION, "op": "wait", "ok": False,
                "disposition": "rejected", "errors": {
                    sid: {"code": code} for sid in handle.session_ids}}

    def _evaluation_response(self, handle, evaluation, *, fallback=None):
        if isinstance(evaluation, dict):
            errors = evaluation["errors"]
            if not handle.many:
                return wire.error_envelope("wait", errors[handle.session_ids[0]]["code"],
                                           session_id=handle.session_ids[0])
            return {"v": wire.API_VERSION, "op": "wait", "ok": False,
                    "disposition": "rejected", "errors": errors}
        winner, reason, states = evaluation
        if winner is None:
            if fallback is None:
                return None
            winner = handle.session_ids[handle.rotation % len(handle.session_ids)]
            reason = fallback
        response = self._wait_response(winner, reason, states[winner],
                                       include_events=handle.include_events,
                                       cursor=handle.base_cursors[winner])
        if handle.many:
            response["winner_session_id"] = winner
            response["pending_session_ids"] = [sid for sid in handle.session_ids if sid != winner]
            response["all_terminal"] = all(item["snapshot"]["terminal"] for item in states.values())
            response["cursors"] = copy.deepcopy(handle.base_cursors)
            response["cursors"][winner] = response["cursor"]
        return response

    def _wait_loop(self, session_ids, cursors, timeout_ms, include_events, *, many):
        # Driverless compatibility: same owner-local 20 ms loop and poll prefix.
        from .driver import WaiterHandle
        deadline = time.monotonic() + timeout_ms / 1000.0
        rotation = self._wait_rotation if many else 0
        if many:
            self._wait_rotation = (rotation + 1) % len(session_ids)
        handle = WaiterHandle(0, tuple(session_ids), dict(cursors or {}), include_events,
                              deadline, rotation, many, timeout_ms, None)
        while True:
            evaluation = self._evaluate(session_ids, handle.base_cursors, include_events,
                                        rotation=rotation)
            if not isinstance(evaluation, dict):
                for sid, state in evaluation[2].items():
                    handle.base_cursors.setdefault(sid, state["snapshot"]["cursor"])
            fallback = "none" if timeout_ms == 0 else (
                "timeout" if time.monotonic() >= deadline else None)
            response = self._evaluation_response(handle, evaluation, fallback=fallback)
            if response is not None:
                return response
            self.domain.pause(min(0.02, max(0, deadline - time.monotonic())))

    def _wait_single(self, session_id, cursor, timeout_ms, include_events):
        return self._wait_loop([session_id], {session_id: cursor} if cursor is not None else {},
                               timeout_ms, include_events, many=False)

    def _wait_many(self, session_ids, cursors, timeout_ms, include_events):
        return self._wait_loop(session_ids, cursors, timeout_ms, include_events, many=True)

    def _register_waiter(self, ids, base, include_events, deadline, *, many,
                         timeout_ms, baseline_ids):
        # Revalidate initialized items in the registration job. An earlier
        # item can change while another item's history is being paged. Share
        # these fresh projections with the first evaluation, in the same job.
        self._wait_read_cache = ({}, {})
        try:
            rebuild = []
            for sid in baseline_ids:
                session = self.store.get(sid)
                if session is None:
                    continue  # first evaluation returns the normal error
                try:
                    run = self._wait_projection(self._current_run_id(session)).get("run") or {}
                except wire.WireError:
                    continue
                cursor = base.get(sid, {})
                if (cursor.get("run_id"), cursor.get("registration_generation", 0)) != (
                        run.get("run_id"), run.get("registration_generation", 0)):
                    rebuild.append(sid)
            if rebuild:
                return {"rebuild": rebuild}
            return self.driver.register_waiter(ids, base, include_events, deadline,
                                               many=many, timeout_ms=timeout_ms)
        finally:
            self._wait_read_cache = None

    def _wait_driver(self, norm):
        driver = self.driver
        if driver.on_owner() and norm["timeout_ms"] > 0:
            raise RuntimeError("wait_on_owner")
        many = norm["session_id"] is None
        ids = norm["session_ids"] if many else [norm["session_id"]]
        supplied = norm["cursors"] if many else {ids[0]: norm["cursor"]}
        base = {sid: copy.deepcopy((supplied or {}).get(sid)) for sid in ids
                if (supplied or {}).get(sid) is not None}
        deadline = driver._clock() + norm["timeout_ms"] / 1000.0
        baseline_ids = [sid for sid in ids if sid not in base]
        try:
            # Baseline history is consumed one page/owner job. call() returns
            # between pages, allowing other controls and scheduling to run.
            pending = list(baseline_ids)
            while True:
                for sid in pending:
                    previous = None
                    while True:
                        previous, done = driver.call(self._baseline_page, sid, previous)
                        if isinstance(previous, dict) and "error" in previous:
                            # Register/evaluate all items together for many errors.
                            break
                        if done:
                            base[sid] = previous
                            break
                handle = driver.call(self._register_waiter, ids, base, norm["include_events"], deadline,
                                     many=many, timeout_ms=norm["timeout_ms"],
                                     baseline_ids=baseline_ids)
                if not isinstance(handle, dict):
                    break
                pending = handle["rebuild"]
        except RuntimeError as exc:
            if str(exc) not in ("driver_stopped", "driver_failed"):
                raise
            return wire.error_envelope("wait", "provider_unavailable")
        if handle.result is None:
            handle.event.wait(max(0, deadline - driver._clock()))
        # A sweep may have published just as Event.wait returned False. Always
        # inspect the handle before finalization, including stopped admission.
        if handle.result is not None:
            return copy.deepcopy(handle.result)
        try:
            return driver.call(driver.final_evaluate_and_unregister, handle)
        except RuntimeError as exc:
            if handle.result is not None:
                return copy.deepcopy(handle.result)
            if str(exc) not in ("driver_stopped", "driver_failed"):
                raise
            # Stop/failure may close admission before its owner tick publishes.
            handle.event.wait()
            return copy.deepcopy(handle.result)

    def wait(self, request):
        try:
            norm = wire.normalize_wait(request)
        except wire.WireError as exc:
            return wire.error_envelope("wait", exc.code, message=exc.message)
        if self.driver is not None:
            return self._wait_driver(norm)
        if norm["session_id"] is not None:
            return self._wait_single(norm["session_id"], norm["cursor"],
                                     norm["timeout_ms"], norm["include_events"])
        return self._wait_many(norm["session_ids"], norm["cursors"],
                               norm["timeout_ms"], norm["include_events"])

    # ---- cancel --------------------------------------------------------------

    def _cancel_replay(self, receipt):
        if receipt.get("digest") is None:
            return None
        envelope = copy.deepcopy(receipt.get("original_envelope"))
        if not isinstance(envelope, dict):
            return None
        envelope["disposition"] = "deferred" if receipt.get("frozen_deferred") else "replay"
        return envelope

    def cancel(self, request):
        return self._owner(self._cancel_owner, request)

    def _cancel_owner(self, request):
        with self.domain.enter():
            try:
                norm = wire.normalize_cancel(request)
            except wire.WireError as exc:
                return wire.error_envelope("cancel", exc.code, message=exc.message)
            session = self.store.get(norm["session_id"])
            if session is None:
                return wire.error_envelope("cancel", "not_found_or_denied")
            sid = norm["session_id"]
            frozen_code = self._control_freeze_code(sid)
            if frozen_code:
                return wire.error_envelope("cancel", frozen_code, session_id=sid)
            if session.get("state") == "closed":
                return wire.error_envelope("cancel", "session_closed", session_id=sid)
            receipt = self.store.get_receipt(sid, "cancel", norm["key_hash"])
            if receipt is not None:
                if receipt.get("digest") not in (None, norm["digest"]):
                    return wire.error_envelope("cancel", "request_conflict", session_id=sid)
                replay = self._cancel_replay(receipt)
                if replay is not None:
                    return replay
            if sid in self._recovery_errors:
                return wire.error_envelope("cancel", self._recovery_errors[sid], session_id=sid)
            run_id = self._current_run_id(session)
            run = None
            if run_id:
                try:
                    run = self._projection(run_id).get("run")
                except wire.WireError as exc:
                    if receipt is None:
                        return wire.error_envelope("cancel", exc.code, session_id=sid)
            if norm["expected_run_id"] is not None and norm["expected_run_id"] != run_id:
                return wire.error_envelope("cancel", "stale_generation", session_id=sid)
            generation = int((run or {}).get("driving_generation", 0) or 0)
            if (norm["expected_generation"] is not None
                    and norm["expected_generation"] != generation):
                return wire.error_envelope("cancel", "stale_generation", session_id=sid)

            if receipt is None:
                command_id = str(uuid.uuid4())
                try:
                    receipt = self.store.begin_command(
                        sid, principal_id=self.principal_id, op="cancel",
                        key_hash=norm["key_hash"], command_id=command_id,
                        normalized_request=norm["normalized"], digest=norm["digest"],
                        target_run_id=run_id)
                except StoreError as exc:
                    return wire.error_envelope("cancel", _error_code(exc), session_id=sid)
            command_id = receipt.get("command_id")

            if session.get("state") == "starting":
                closed = dict(session)
                closed["state"] = "closed"
                closed["pending_intent"] = None
                closed["active_run_id"] = None
                snap = wire.snapshot(closed, None)
                envelope = {
                    "v": wire.API_VERSION, "op": "cancel", "ok": True,
                    "disposition": "committed", "session_id": sid,
                    "run_id": run_id, "already_terminal": False,
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.complete_command(sid, command_id, envelope,
                                            outcome="committed", state="closed")
                self._changed(sid)
                return envelope

            if run_id is None:
                snap = wire.snapshot(session, None)
                envelope = {
                    "v": wire.API_VERSION, "op": "cancel", "ok": False,
                    "disposition": "rejected", "session_id": sid,
                    "run_id": None, "already_terminal": True,
                    "error": {"code": "already_terminal"},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.complete_command(sid, command_id, envelope, outcome="rejected")
                return envelope

            status = (run or {}).get("status")
            if status in ("completed", "failed", "cancelled", "blocked_unknown"):
                snap = wire.snapshot(session, run)
                envelope = {
                    "v": wire.API_VERSION, "op": "cancel", "ok": False,
                    "disposition": "rejected", "session_id": sid,
                    "run_id": run_id, "already_terminal": True,
                    "error": {"code": "already_terminal"},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.complete_command(sid, command_id, envelope,
                                            outcome="rejected", target_run_id=run_id)
                return envelope

            backend_already = False
            returned_run = None
            try:
                value = self._backend_call(self.backend.cancel, run_id, self._command_key("cancel", norm),
                                            generation=generation)
                if isinstance(value, dict):
                    if isinstance(value.get("error"), dict):
                        code = value["error"].get("code", "provider_unavailable")
                        if code == "already_terminal":
                            backend_already = True
                        else:
                            raise wire.WireError(code if code in _SAFE_ERRORS else "provider_unavailable")
                    if isinstance(value.get("run"), dict):
                        returned_run = value["run"]
            except Exception as exc:
                if _error_code(exc) != "already_terminal":
                    snap = wire.snapshot(session, run)
                    envelope = {
                        "v": wire.API_VERSION, "op": "cancel", "ok": False,
                        "disposition": "deferred", "session_id": sid,
                        "run_id": run_id, "already_terminal": False,
                        "error": {"code": _error_code(exc)},
                        "snapshot": snap, "cursor": snap["cursor"],
                    }
                    self.store.freeze_command(sid, command_id, envelope)
                    return envelope
                backend_already = True
            try:
                projection = self._projection(run_id)
                run = projection.get("run") or returned_run or run
            except wire.WireError:
                run = returned_run or run
            if backend_already:
                snap = wire.snapshot(session, run)
                envelope = {
                    "v": wire.API_VERSION, "op": "cancel", "ok": False,
                    "disposition": "rejected", "session_id": sid,
                    "run_id": run_id, "already_terminal": True,
                    "error": {"code": "already_terminal"},
                    "snapshot": snap, "cursor": snap["cursor"],
                }
                self.store.complete_command(sid, command_id, envelope,
                                            outcome="rejected", target_run_id=run_id)
                return envelope
            snap = wire.snapshot(session, run)
            envelope = {
                "v": wire.API_VERSION, "op": "cancel", "ok": True,
                "disposition": "committed", "session_id": sid,
                "run_id": run_id, "already_terminal": False,
                "snapshot": snap, "cursor": snap["cursor"],
            }
            self.store.complete_command(sid, command_id, envelope,
                                        outcome="committed", target_run_id=run_id)
            self._changed(sid)
            return envelope

    def _command_key(self, op, norm):
        return f"{op[0]}:{norm['session_id']}:{norm['key_hash'][:48]}"

    def _seed_messages(self, session_id, message):
        block = self.store.history_block(session_id)
        return [{"role": "system", "content": block},
                {"role": "user", "content": message}]

    # ---- poll ----------------------------------------------------------------

    def poll(self, request):
        return self._owner(self._poll_owner, request)

    def _poll_owner(self, request):
        with self.domain.enter():
            try:
                norm = wire.normalize_poll(request)
            except wire.WireError as exc:
                return wire.error_envelope("poll", exc.code, message=exc.message)
            if norm["session_ids"] is not None:
                items = [self._poll_one(sid, None, norm["include_events"])
                         for sid in norm["session_ids"]]
                return {"v": wire.API_VERSION, "op": "poll", "ok": True,
                        "disposition": "read", "sessions": items}
            return self._poll_one(norm["session_id"], norm["cursor"], norm["include_events"],
                                  single=True)

    def _poll_one(self, session_id, cursor, include_events, *, single=False):
        session = self.store.get(session_id)
        if session is None:
            if single:
                return wire.error_envelope("poll", "not_found_or_denied")
            return {"session_id": session_id, "ok": False,
                    "error": {"code": "not_found_or_denied"}}
        run_id = self._current_run_id(session)
        try:
            projection = self._projection(run_id)
        except wire.WireError as exc:
            if single:
                return wire.error_envelope("poll", exc.code, session_id=session_id)
            return {"session_id": session_id, "ok": False, "error": {"code": exc.code}}
        run = projection.get("run") if isinstance(projection, dict) else None
        events = projection.get("events", []) if isinstance(projection, dict) else []
        if not isinstance(events, list):
            events = []
        # v24.poll itself limits to the earliest 64; keep the S0 contract even
        # when a test/backend returns a larger page.
        events = [event for event in events if isinstance(event, dict)][:64]
        event_seq = 0
        if isinstance(cursor, dict) and cursor.get("session_id") == session_id:
            if cursor.get("run_id") == (run or {}).get("run_id"):
                value = cursor.get("event_seq", 0)
                event_seq = value if type(value) is int and value >= 0 else 0
        snap = wire.snapshot(session, run, event_seq=event_seq)
        if include_events and events:
            event_seq = max([event_seq] + [e.get("seq", 0) for e in events
                                          if isinstance(e, dict) and type(e.get("seq")) is int])
            snap = wire.snapshot(session, run, event_seq=event_seq)
        result = {
            "v": wire.API_VERSION,
            "op": "poll",
            "ok": True,
            "disposition": "read",
            "session_id": session_id,
            "run_id": (run or {}).get("run_id"),
            "changed": wire.changed(cursor, snap["cursor"]),
            "snapshot": snap,
            "events": copy.deepcopy(events) if include_events else [],
            "cursor": snap["cursor"],
        }
        if not single:
            result.pop("op", None)
            result.pop("v", None)
            result.pop("disposition", None)
        return result

    def snapshot(self, session_id):
        return self._owner(self._snapshot_owner, session_id)

    def _snapshot_owner(self, session_id):
        with self.domain.enter():
            return self._poll_one(session_id, None, False, single=True).get("snapshot")
