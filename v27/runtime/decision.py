"""Composition-local decision readiness contracts.

Decision readiness generations are monotonic V27 composition configuration
versions only.  They are not V24 persistent authority, grant state, or a
provider capability.  This module accepts/cancels decision requests and
classifies immutable results; it never invokes a provider inline.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

from v27.session.models import canonical_digest

DECISION_ADMISSION_STATUSES = frozenset({
    "accepted", "replay", "conflict", "completed", "cancelled", "missing", "stale_generation",
})
DECISION_READINESS_STATES = frozenset({"ready", "pending", "cancelled", "missing", "stale_generation"})


class DecisionContractError(ValueError):
    pass


def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise DecisionContractError(field)
    return value


def _digest(value, field: str) -> str:
    text = _text(value, field)
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise DecisionContractError(field)
    return text


def _int(value, field: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise DecisionContractError(field)
    return value


@dataclass(frozen=True)
class DecisionRequest:
    decision_id: str
    request_key: str
    session_id: str
    run_id: str
    binding_generation: int
    generation: int
    payload_digest: str

    def __post_init__(self) -> None:
        _digest(self.decision_id, "decision_id")
        _text(self.request_key, "request_key")
        _text(self.session_id, "session_id")
        _text(self.run_id, "run_id")
        _int(self.binding_generation, "binding_generation")
        _int(self.generation, "generation")
        _digest(self.payload_digest, "payload_digest")

    def to_mapping(self):
        return {
            "decision_id": self.decision_id,
            "request_key": self.request_key,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "generation": self.generation,
            "payload_digest": self.payload_digest,
        }


@dataclass(frozen=True)
class DecisionResult:
    decision_id: str
    generation: int
    outcome_digest: str

    def __post_init__(self) -> None:
        _digest(self.decision_id, "decision_id")
        _int(self.generation, "generation")
        _digest(self.outcome_digest, "outcome_digest")

    def to_mapping(self):
        return {
            "decision_id": self.decision_id,
            "generation": self.generation,
            "outcome_digest": self.outcome_digest,
        }


@dataclass(frozen=True)
class DecisionAdmission:
    status: str
    request: DecisionRequest | None = None

    def __post_init__(self) -> None:
        if self.status not in DECISION_ADMISSION_STATUSES:
            raise DecisionContractError("admission status")


@dataclass(frozen=True)
class DecisionReadiness:
    state: str
    usable: bool
    generation: int
    request: DecisionRequest | None = None
    result: DecisionResult | None = None

    def __post_init__(self) -> None:
        if self.state not in DECISION_READINESS_STATES:
            raise DecisionContractError("readiness state")
        _int(self.generation, "generation")
        if type(self.usable) is not bool or self.usable != (self.state == "ready"):
            raise DecisionContractError("readiness usability")

    def to_mapping(self):
        return {
            "state": self.state,
            "usable": self.usable,
            "generation": self.generation,
            "request": None if self.request is None else self.request.to_mapping(),
            "result": None if self.result is None else self.result.to_mapping(),
        }


class DecisionCoordinator:
    """Process-local monotonic decision configuration coordinator."""

    def __init__(self, initial_config_digest: str):
        self._config_digest = _digest(initial_config_digest, "initial_config_digest")
        self._generation = 1
        self._lock = threading.RLock()
        self._requests: dict[str, DecisionRequest] = {}
        self._results: dict[str, DecisionResult] = {}
        self._cancelled: set[str] = set()

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def config_digest(self) -> str:
        with self._lock:
            return self._config_digest

    def advance_configuration(self, config_digest: str) -> int:
        """Advance the composition-local generation; callers cannot choose it."""
        digest = _digest(config_digest, "config_digest")
        with self._lock:
            self._generation += 1
            self._config_digest = digest
            return self._generation

    def request(self, *, request_key: str, session_id: str, run_id: str,
                binding_generation: int, payload_digest: str) -> DecisionAdmission:
        key = _text(request_key, "request_key")
        session = _text(session_id, "session_id")
        run = _text(run_id, "run_id")
        binding = _int(binding_generation, "binding_generation")
        payload = _digest(payload_digest, "payload_digest")
        with self._lock:
            generation = self._generation
            material = {
                "request_key": key,
                "session_id": session,
                "run_id": run,
                "binding_generation": binding,
                "generation": generation,
                "payload_digest": payload,
            }
            decision_id = canonical_digest(material)
            existing = self._requests.get(decision_id)
            if existing is not None:
                return DecisionAdmission("replay", existing)
            # Request-key conflicts are evaluated within one configuration
            # generation.  A later generation is a new decision scope, so an
            # old result cannot silently satisfy the new configuration.
            for request in self._requests.values():
                if (request.request_key, request.generation) == (key, generation):
                    return DecisionAdmission("conflict", request)
            request = DecisionRequest(decision_id, key, session, run, binding, generation, payload)
            self._requests[decision_id] = request
            return DecisionAdmission("accepted", request)

    def submit_result(self, decision_id: str, *, generation: int, outcome_digest: str) -> DecisionAdmission:
        decision = _digest(decision_id, "decision_id")
        result_generation = _int(generation, "generation")
        outcome = _digest(outcome_digest, "outcome_digest")
        with self._lock:
            request = self._requests.get(decision)
            if request is None:
                return DecisionAdmission("missing")
            if decision in self._cancelled:
                return DecisionAdmission("cancelled", request)
            result = DecisionResult(decision, result_generation, outcome)
            if result_generation != request.generation:
                return DecisionAdmission("stale_generation", request)
            existing = self._results.get(decision)
            if existing is not None:
                return DecisionAdmission("replay" if existing == result else "conflict", request)
            self._results[decision] = result
            if result_generation != self._generation:
                return DecisionAdmission("stale_generation", request)
            return DecisionAdmission("completed", request)

    def cancel(self, decision_id: str) -> DecisionAdmission:
        decision = _digest(decision_id, "decision_id")
        with self._lock:
            request = self._requests.get(decision)
            if request is None:
                return DecisionAdmission("missing")
            if decision in self._cancelled:
                return DecisionAdmission("replay", request)
            if decision in self._results:
                return DecisionAdmission("conflict", request)
            self._cancelled.add(decision)
            return DecisionAdmission("cancelled", request)

    def readiness(self, decision_id: str) -> DecisionReadiness:
        decision = _digest(decision_id, "decision_id")
        with self._lock:
            generation = self._generation
            request = self._requests.get(decision)
            if request is None:
                return DecisionReadiness("missing", False, generation)
            if decision in self._cancelled:
                return DecisionReadiness("cancelled", False, generation, request)
            result = self._results.get(decision)
            if result is None:
                state = "pending" if request.generation == generation else "stale_generation"
                return DecisionReadiness(state, False, generation, request)
            if request.generation != generation or result.generation != generation:
                return DecisionReadiness("stale_generation", False, generation, request, result)
            return DecisionReadiness("ready", True, generation, request, result)


__all__ = [
    "DECISION_ADMISSION_STATUSES",
    "DECISION_READINESS_STATES",
    "DecisionAdmission",
    "DecisionContractError",
    "DecisionCoordinator",
    "DecisionReadiness",
    "DecisionRequest",
    "DecisionResult",
]
