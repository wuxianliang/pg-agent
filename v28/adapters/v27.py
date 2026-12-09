"""Typed V28 adapter over the injected V27 N1 SessionControlAPI.

Only public V27 request/response models are imported.  No provider, HostDB,
private runtime state, database, or journal object is accessed here.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Mapping

from v27.session.models import CancelRequest, Cursor as V27Cursor, PollRequest, StartRequest, WaitRequest
from v28.contracts import (
    AdapterOutcome, AdapterOutcomeKind, Cursor, IntentState, NormalizedV27Envelope,
    Observation, Snapshot, SnapshotStatus, StoredStart, Wake, canonical_digest,
    check_bool, check_int, check_json_object, check_principal, check_text, check_uuid, start_request_value, thaw_json,
)

TERMINAL = frozenset({"completed", "failed", "cancelled"})
RESET_ERRORS = frozenset({"redirected", "cursor_stale", "cursor_expired", "registration_stale"})


class AdapterError(RuntimeError):
    def __init__(self, code: str = "unknown", *, retryable: bool = True):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class CancelFenceUnavailable(AdapterError):
    def __init__(self):
        super().__init__("cancel_fence_unavailable")


@dataclass(frozen=True, slots=True)
class EndpointConfig:
    endpoint: str
    scope_id: str
    owner_fiber_id: str | None
    catalog: Mapping

    def __post_init__(self):
        check_text(self.endpoint, "endpoint")
        check_uuid(self.scope_id, "scope_id")
        if self.owner_fiber_id is not None:
            check_uuid(self.owner_fiber_id, "owner_fiber_id")
        object.__setattr__(self, "catalog", check_json_object(self.catalog, "catalog"))


def normalize_envelope(envelope, session_id: str) -> NormalizedV27Envelope:
    raw = envelope.to_mapping() if hasattr(envelope, "to_mapping") else dict(envelope)
    raw.setdefault("snapshot", None)
    raw.setdefault("cursor", None)
    raw.setdefault("wake", None)
    raw.setdefault("delivery", None)
    raw.setdefault("error", None)
    if raw["session_id"] != session_id:
        raise AdapterError("unknown")
    return NormalizedV27Envelope.from_mapping(raw)


def _wake(raw):
    if raw is None:
        return None
    return Wake(raw["ready"], raw["reason"])


def observation_from_envelope(envelope, dispatch_id: str, *, state=None,
                              cursor_reset: bool = False) -> Observation:
    normalized = normalize_envelope(envelope, envelope.session_id)
    if not normalized.ok or normalized.snapshot is None or normalized.cursor is None:
        raise AdapterError("unknown")
    snapshot = thaw_json(normalized.snapshot)
    status = snapshot.get("status")
    if status not in {item.value for item in SnapshotStatus}:
        raise AdapterError("unknown")
    # Presence is authoritative: generation zero is valid, absence is not.
    if "driving_generation" not in snapshot or snapshot["driving_generation"] is None:
        raise AdapterError("unknown")
    cursor = Cursor.from_mapping(normalized.cursor.to_mapping())
    if (normalized.run_id != cursor.run_id
            or normalized.binding_generation != cursor.binding_generation):
        raise AdapterError("unknown")
    scope_id = snapshot.get("scope_id")
    interaction = snapshot.get("waiting_interaction")
    interaction_id = interaction.get("interaction_id") if isinstance(interaction, Mapping) else None
    projected = Snapshot(status, scope_id, check_int(snapshot["driving_generation"], "driving_generation"),
                         interaction_id, canonical_digest(snapshot))
    if state is None:
        state = "observed" if status in TERMINAL else (
            "unknown" if status == "blocked_unknown" else "submitted")
    return Observation(dispatch_id, state, normalized.session_id, cursor.run_id,
                       cursor.binding_generation, projected, cursor,
                       _wake(normalized.wake.to_mapping() if normalized.wake else None),
                       check_bool(cursor_reset, "cursor_reset"))


class V27Adapter:
    def __init__(self, api, endpoints: Mapping[str, EndpointConfig],
                 principal_map: Mapping[str, str], owner_registry: dict | None = None,
                 owner_stop_attestation=None):
        if not callable(getattr(api, "start", None)):
            raise TypeError("SessionControlAPI required")
        self.api = api
        self.validate_worker()
        self.endpoints = dict(endpoints)
        self.principal_map = {check_principal(key): check_uuid(value, "execution_principal")
                              for key, value in principal_map.items()}
        self.incarnation_id = str(getattr(getattr(api, "worker", None),
                                          "incarnations", None).incarnation_id)
        # One owner admission section spans preflight through result recording.
        self.admission = threading.RLock()
        self.closed = False
        self._owner_registry = {} if owner_registry is None else owner_registry
        self._owner_stop_attestation = owner_stop_attestation

    def _owner_key(self, stored: StoredStart):
        return (stored.scope_id, self.execution_principal(stored))

    def _register_owner(self, stored: StoredStart) -> None:
        owners = self._owner_registry.setdefault(self._owner_key(stored), [])
        if self not in owners:
            owners.append(self)

    def prior_owner_stopped(self, stored: StoredStart) -> bool:
        """Transient safety only: every prior same-scope owner must be closed."""
        key = self._owner_key(stored)
        owners = self._owner_registry.get(key, [])
        known_owner = bool(owners)
        self._register_owner(stored)
        if not all(owner is self or owner.closed for owner in owners):
            return False
        if not known_owner:
            # A fresh process has no transient evidence about the crashed owner.
            # Only a trusted host attestation can authorize that cold reattach.
            if self._owner_stop_attestation is None:
                return False
            return bool(self._owner_stop_attestation(key))
        return True

    def close(self) -> None:
        if self.closed:
            return
        # RuntimeWorker.close is the public V27 owner-stop path.  A failed close
        # is not recorded as stopped and therefore cannot authorize reattachment.
        self.api.worker.close()
        self.closed = True

    def validate_worker(self) -> None:
        worker = getattr(self.api, "worker", None)
        if type(getattr(worker, "max_steps", None)) is not int or worker.max_steps != 16:
            raise ValueError("V27 RuntimeWorker.max_steps must be exactly 16")

    def execution_principal(self, stored: StoredStart) -> str:
        if stored.principal in self.principal_map.values():
            return stored.principal
        try:
            return self.principal_map[stored.principal]
        except KeyError as exc:
            raise AdapterError("config_unknown") from exc

    def validate_start(self, stored: StoredStart) -> None:
        config = self.endpoints.get(stored.endpoint)
        if config is None or config.endpoint != stored.endpoint or str(config.scope_id) != stored.scope_id:
            raise AdapterError("config_unknown")
        if config.owner_fiber_id != stored.owner_fiber_id:
            raise AdapterError("config_unknown")
        if canonical_digest(config.catalog) != stored.catalog_digest:
            raise AdapterError("config_unknown")
        if self.execution_principal(stored) != stored.principal:
            # StoredStart.principal is the mapped V24 execution UUID; principal_map
            # maps application principals in the service before this check.
            raise AdapterError("config_unknown")
        self._register_owner(stored)

    def validate_stored(self, row: dict) -> StoredStart:
        import json
        blob = row.get("_stored_start")
        if blob is None:
            raise AdapterError("config_unknown")
        raw = bytes(blob["content"])
        import hashlib
        if hashlib.sha256(raw).hexdigest() != bytes(row["request_blob_hash"]).hex():
            raise AdapterError("config_unknown")
        try:
            stored = StoredStart.from_mapping(json.loads(raw))
        except (ValueError, TypeError, KeyError) as exc:
            raise AdapterError("config_unknown") from exc
        if (stored.client_session_key != row["client_session_key"]
                or stored.session_id != str(row["session_id"])
                or stored.request_key != row["request_key"]):
            raise AdapterError("config_unknown")
        owner = str(row.get("owner_principal", ""))
        if owner in self.principal_map and self.execution_principal(stored) != self.principal_map[owner]:
            raise AdapterError("config_unknown")
        return stored

    def load_start(self, row: dict, blob: dict | None) -> StoredStart:
        enriched = dict(row, _stored_start=blob)
        return self.validate_stored(enriched)

    def _config(self, stored: StoredStart) -> EndpointConfig:
        self.validate_start(stored)
        return self.endpoints[stored.endpoint]

    def _poll(self, stored: StoredStart, cursor=None):
        principal = self.execution_principal(stored)
        try:
            return self.api.poll(principal, PollRequest(stored.session_id, cursor))
        except Exception as exc:
            raise AdapterError(getattr(exc, "code", "unknown")) from exc

    def _wait(self, stored: StoredStart, cursor, timeout_ms: int):
        principal = self.execution_principal(stored)
        try:
            return self.api.wait(principal, WaitRequest(stored.session_id, cursor, timeout_ms))
        except Exception as exc:
            raise AdapterError(getattr(exc, "code", "unknown")) from exc

    def observe(self, stored: StoredStart, dispatch_id: str, cursor: Cursor | None,
                timeout_ms: int) -> Observation:
        self._config(stored)
        v27_cursor = None if cursor is None else V27Cursor.from_mapping(cursor.to_mapping())
        envelope = self._poll(stored) if v27_cursor is None else (
            self._poll(stored, v27_cursor) if timeout_ms == 0
            else self._wait(stored, v27_cursor, timeout_ms))
        normalized = normalize_envelope(envelope, stored.session_id)
        if normalized.ok:
            return observation_from_envelope(envelope, dispatch_id)
        if normalized.error.code in RESET_ERRORS:
            try:
                reset = normalize_envelope(self._poll(stored), stored.session_id)
                return observation_from_envelope(reset, dispatch_id, cursor_reset=True)
            except AdapterError:
                if normalized.error.code in {"cursor_stale", "cursor_expired", "registration_stale"}:
                    raise AdapterError("cursor_stale")
                raise
        if normalized.error.code == "not_found_or_denied":
            raise AdapterError("session_missing")
        raise AdapterError(normalized.error.code, retryable=normalized.error.retryable)

    def reattach(self, stored: StoredStart, dispatch_id: str) -> Observation:
        self._config(stored)
        if not self.prior_owner_stopped(stored):
            raise AdapterError("unknown")
        try:
            info = self.api.recover_session(self.execution_principal(stored), stored.session_id,
                                            catalog=thaw_json(stored.catalog), drive=False)
        except Exception as exc:
            raise AdapterError(getattr(exc, "code", "unknown")) from exc
        if info is None:
            raise AdapterError("session_missing")
        return self.observe(stored, dispatch_id, None, 0)

    def start(self, stored: StoredStart, dispatch_id: str) -> AdapterOutcome:
        self._config(stored)
        # Establish the pre-call absence required for a definitive scope-rejection
        # no-send proof.  An existing binding is never started a second time.
        try:
            preexisting = normalize_envelope(self._poll(stored), stored.session_id)
            absent_before = not preexisting.ok and preexisting.error.code == "not_found_or_denied"
        except AdapterError:
            absent_before = False
        if not absent_before:
            return AdapterOutcome("uncertain", None, None, "delivery", None, None)
        try:
            envelope = self.api.start(StartRequest(**start_request_value(stored)))
        except Exception as exc:
            # The pinned V27 scope resolver rejects before HostCommandAdapter.
            if type(exc).__name__ == "ScopeResolutionError" and getattr(exc, "code", None) == "config_unknown":
                try:
                    absent = self._poll(stored)
                    normalized = normalize_envelope(absent, stored.session_id)
                    if absent_before and not normalized.ok and normalized.error.code == "not_found_or_denied":
                        return AdapterOutcome("not_sent", None, None, None, "config_unknown",
                                              "scope_resolution_rejected")
                except AdapterError:
                    pass
                return AdapterOutcome("uncertain", None, None, "delivery", None, None)
            return AdapterOutcome("uncertain", None, None, "delivery", None, None)
        try:
            normalized = normalize_envelope(envelope, stored.session_id)
            observed = observation_from_envelope(envelope, dispatch_id)
            return AdapterOutcome("observed", normalized, observed, None, None, None)
        except AdapterError:
            return AdapterOutcome("uncertain", None, None, "delivery", None, None)

    def drive(self, stored: StoredStart, dispatch_id: str, original: dict) -> AdapterOutcome:
        self._config(stored)
        before = self.observe(stored, dispatch_id, None, 0)
        if not self._matches(before, original):
            return AdapterOutcome("uncertain", None, None, "execution", None, None)
        if before.snapshot.status is SnapshotStatus.WAITING:
            raise AdapterError("invalid_state", retryable=False)
        try:
            self.api.recover_session(self.execution_principal(stored), stored.session_id,
                                     catalog=thaw_json(stored.catalog), drive=True)
            after = self.observe(stored, dispatch_id, None, 0)
        except AdapterError as exc:
            return AdapterOutcome("uncertain", None, None, "execution", None, None)
        except Exception:
            return AdapterOutcome("uncertain", None, None, "execution", None, None)
        if not self._matches(after, original, generation=False):
            return AdapterOutcome("uncertain", None, None, "execution", None, None)
        return AdapterOutcome("observed", None, after, None, None, None)

    @staticmethod
    def _matches(observed: Observation, original: dict, *, generation: bool = True) -> bool:
        if (observed.session_id != str(original["session_id"])
                or observed.run_id != str(original["run_id"])
                or observed.binding_generation != int(original["binding_generation"])
                or original["driving_generation"] is None
                or observed.snapshot.driving_generation is None):
            return False
        return not generation or observed.snapshot.driving_generation == int(original["driving_generation"])

    def cancel(self, stored: StoredStart, dispatch_id: str, attempt: dict) -> AdapterOutcome:
        self._config(stored)
        try:
            fresh = self.observe(stored, dispatch_id, None, 0)
        except AdapterError:
            raise CancelFenceUnavailable()
        if not self._matches(fresh, attempt) or fresh.snapshot.driving_generation is None:
            raise CancelFenceUnavailable()
        request = CancelRequest(
            session_id=str(attempt["session_id"]), expected_run_id=str(attempt["run_id"]),
            expected_generation=int(attempt["driving_generation"]),
            request_key=str(attempt["v27_request_key"]),
        )
        try:
            envelope = self.api.cancel(self.execution_principal(stored), request)
        except Exception:
            envelope = None
        post = None
        try:
            post = self.observe(stored, dispatch_id, None, 0)
        except AdapterError:
            post = None
        if envelope is not None:
            normalized = normalize_envelope(envelope, stored.session_id)
            if (not normalized.ok and normalized.disposition == "stale"
                    and normalized.error.code == "stale_generation"
                    and normalized.session_id == str(attempt["session_id"])):
                return AdapterOutcome("stale_run_fence", normalized, post, None, None, None)
            if normalized.ok and post is not None:
                if self._matches(post, attempt, generation=False):
                    return AdapterOutcome("observed", normalized, post, None, None, None)
                return AdapterOutcome("uncertain", normalized, None, "execution", None, None)
        return AdapterOutcome("uncertain", None, None, "execution", None, None)
