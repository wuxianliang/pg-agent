"""V29 G10 N1: `RuntimeBindingV1`, the Cordis activation extension for native services.

Design authority: `docs/plans/v29-native-tool-plane-2026-12-29.md` section 9.1
item 4. A binding is the *controlled extension* of one Cordis activation. It
stores exactly the identity a dispatch, a fence check and a receipt can be
re-derived from:

``activation_id``               run-owned native activation (provider episode)
``run_id``                      the consuming run
``pin_id``                      the exact frozen run pin actually dispatched
``pinned_descriptor_digest``    the frozen contribution descriptor of that pin
``artifact_digest``             the artifact bytes V29 hashed itself
``implemented_catalog_digest``  pinned by the artifact (N0)
``effective_catalog_digest``    recomputed by V29 from the descriptor + policy
``owner_epoch``                 activation epoch, re-checked on every CAS
``generation_id``               monotonic per activation; never reused
``state`` / ``cleanup_status``  availability fact and physical reclamation fact

The process handle and the PID are **not** identity. They live in
`v29/native/executor.py` only, are never persisted as authority and must never
be accepted from a child, a model, a browser or a descriptor.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts.envelope import canonical_digest, canonical_json_bytes
from v29.native.contracts import is_hex64, is_uuid_text

PAYLOAD_VERSION = 1

# --- closed sets -----------------------------------------------------------

BINDING_STATES = ("starting", "ready", "revoked", "released")
CLEANUP_STATES = ("none", "pending", "unknown", "confirmed")

#: The only legal transitions. `starting -> revoked` is the slow-start loser;
#: `ready -> revoked` is dispose/owner loss; `revoked -> released` needs physical
#: reclamation evidence, so a revoked binding without it stays revoked with
#: `cleanup_status` pending/unknown.
TRANSITIONS: Mapping[str, tuple[str, ...]] = {
    "starting": ("ready", "revoked"),
    "ready": ("revoked",),
    "revoked": ("released",),
    "released": (),
}

#: A release may only be confirmed from a revoked binding whose cleanup is
#: exactly `pending` (i.e. logical revocation committed, physical reclamation
#: not yet proven). Unknown cleanup can never be promoted to confirmed here; it
#: stays visible through the existing debt/reconcile surface.
RELEASABLE_CLEANUP = ("pending",)

#: Identity fields that would be wrong even to store. Kept as data so the gate
#: can assert the dataclass really does not accept them.
FORBIDDEN_IDENTITY_FIELDS = frozenset(
    {"pid", "process", "process_handle", "stdio", "stdin", "stdout", "stderr", "fd", "socket"}
)

#: Contract tokens the executor emits in request/call ids. The protocol allows
#: `[A-Za-z0-9._:/-]{1,128}`; every generated token below stays well inside it.
REQUEST_ID_PREFIX = "native/req/"
CALL_ID_PREFIX = "native/call/"


class RuntimeBindingError(ValueError):
    """Closed-set / lifecycle violation with a stable lowercase ``reason``."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(reason if not detail else f"{reason}: {detail}")


class QualificationDisabled(RuntimeBindingError):
    """The native-service qualification policy is default-closed."""

    def __init__(self, detail: str = "") -> None:
        super().__init__("qualification_disabled", detail)


def _require(condition: bool, reason: str, detail: str = "") -> None:
    if not condition:
        raise RuntimeBindingError(reason, detail)


@dataclass(frozen=True)
class NativeQualificationPolicyV1:
    """Default-closed qualification policy for the whole `native_service` lane.

    Nothing in this slice enables the lane implicitly. `enabled=False` is the
    construction default, so a descriptor that reaches the executor without an
    explicit, separately recorded enablement is refused before a spawn.
    """

    enabled: bool = False
    max_generations: int = 1
    allow_restart: bool = False
    allow_third_party: bool = False

    def validate(self) -> None:
        _require(type(self.enabled) is bool, "policy_enabled")
        _require(type(self.allow_restart) is bool, "policy_restart")
        _require(type(self.allow_third_party) is bool, "policy_third_party")
        _require(type(self.max_generations) is int and 1 <= self.max_generations <= 8, "policy_generations")

    def require_enabled(self) -> None:
        self.validate()
        if not self.enabled:
            raise QualificationDisabled("native_service lane is default-closed")

    def require_no_restart(self) -> None:
        self.validate()
        _require(not self.allow_restart, "policy_restart_forbidden")

    def require_host_owned(self, trust_class: str) -> None:
        self.validate()
        _require(
            self.allow_third_party or trust_class == "host_owned",
            "policy_third_party_forbidden",
            trust_class,
        )


@dataclass(frozen=True)
class DispatchCorrelationV1:
    """The exact identity a native reply must echo and a settle must re-verify."""

    activation_id: str
    owner_epoch: int
    generation_id: int
    effect_id: str
    attempt: int
    fence: int

    def validate(self) -> None:
        _require(is_uuid_text(self.activation_id), "correlation_activation", self.activation_id)
        _require(is_uuid_text(self.effect_id), "correlation_effect", self.effect_id)
        for name, value in (
            ("owner_epoch", self.owner_epoch),
            ("generation_id", self.generation_id),
            ("attempt", self.attempt),
            ("fence", self.fence),
        ):
            _require(type(value) is int and value >= 0, f"correlation_{name}", repr(value))

    def request_id(self) -> str:
        self.validate()
        return f"{REQUEST_ID_PREFIX}{self.generation_id}/{self.effect_id}"

    def call_id(self) -> str:
        self.validate()
        return f"{CALL_ID_PREFIX}{self.effect_id}"

    def payload(self) -> dict[str, Any]:
        return {
            "activation_id": self.activation_id,
            "attempt": self.attempt,
            "effect_id": self.effect_id,
            "fence": self.fence,
            "generation_id": self.generation_id,
            "owner_epoch": self.owner_epoch,
            "v": PAYLOAD_VERSION,
        }

    def fingerprint(self) -> str:
        return canonical_digest(self.payload())


@dataclass(frozen=True)
class RuntimeBindingV1:
    """Persisted availability fact for one (run, pin) native activation."""

    binding_id: str
    activation_id: str
    run_id: str
    pin_id: str
    install_id: str
    pinned_descriptor_digest: str
    artifact_digest: str
    implemented_catalog_digest: str
    effective_catalog_digest: str
    owner_epoch: int
    generation_id: int
    state: str = "starting"
    cleanup_status: str = "none"

    # -- validation --------------------------------------------------------

    def validate(self) -> None:
        for name, value in (
            ("binding_id", self.binding_id),
            ("activation_id", self.activation_id),
            ("run_id", self.run_id),
            ("pin_id", self.pin_id),
            ("install_id", self.install_id),
        ):
            _require(is_uuid_text(value), f"binding_{name}", repr(value))
        for name, value in (
            ("pinned_descriptor_digest", self.pinned_descriptor_digest),
            ("artifact_digest", self.artifact_digest),
            ("implemented_catalog_digest", self.implemented_catalog_digest),
            ("effective_catalog_digest", self.effective_catalog_digest),
        ):
            _require(is_hex64(value), f"binding_{name}", repr(value))
        _require(type(self.owner_epoch) is int and self.owner_epoch >= 0, "binding_owner_epoch")
        _require(type(self.generation_id) is int and self.generation_id >= 1, "binding_generation")
        _require(self.state in BINDING_STATES, "binding_state", repr(self.state))
        _require(self.cleanup_status in CLEANUP_STATES, "binding_cleanup", repr(self.cleanup_status))
        _require(
            (self.state == "released") == (self.cleanup_status == "confirmed"),
            "binding_release_cleanup",
            f"{self.state}/{self.cleanup_status}",
        )
        _require(
            self.state not in ("starting", "ready") or self.cleanup_status == "none",
            "binding_live_cleanup",
            self.cleanup_status,
        )
        _require(
            self.state != "revoked" or self.cleanup_status in ("pending", "unknown"),
            "binding_revoked_cleanup",
            self.cleanup_status,
        )

    # -- queries -----------------------------------------------------------

    def may_dispatch(self) -> bool:
        """Only a published `ready` binding may be sent to (never `starting`)."""
        return self.state == "ready" and self.cleanup_status == "none"

    def correlation(self, *, effect_id: str, attempt: int, fence: int) -> DispatchCorrelationV1:
        _require(self.state == "ready", "binding_not_ready", self.state)
        correlation = DispatchCorrelationV1(
            activation_id=self.activation_id,
            owner_epoch=self.owner_epoch,
            generation_id=self.generation_id,
            effect_id=effect_id,
            attempt=attempt,
            fence=fence,
        )
        correlation.validate()
        return correlation

    def matches_correlation(self, correlation: DispatchCorrelationV1) -> bool:
        return (
            correlation.activation_id == self.activation_id
            and correlation.owner_epoch == self.owner_epoch
            and correlation.generation_id == self.generation_id
        )

    def payload(self) -> dict[str, Any]:
        return {
            "activation_id": self.activation_id,
            "artifact_digest": self.artifact_digest,
            "binding_id": self.binding_id,
            "cleanup_status": self.cleanup_status,
            "effective_catalog_digest": self.effective_catalog_digest,
            "generation_id": self.generation_id,
            "implemented_catalog_digest": self.implemented_catalog_digest,
            "install_id": self.install_id,
            "owner_epoch": self.owner_epoch,
            "pin_id": self.pin_id,
            "pinned_descriptor_digest": self.pinned_descriptor_digest,
            "run_id": self.run_id,
            "state": self.state,
            "v": PAYLOAD_VERSION,
        }

    def identity_payload(self) -> dict[str, Any]:
        """Identity facts only; state and cleanup are facts, not identity."""
        return {
            key: value
            for key, value in self.payload().items()
            if key not in {"cleanup_status", "state", "v"}
        }

    def identity_fingerprint(self) -> str:
        return canonical_digest(self.identity_payload())

    def identity_bytes(self) -> bytes:
        return canonical_json_bytes(self.identity_payload())

    # -- transitions -------------------------------------------------------

    def _replace(self, **changes: Any) -> "RuntimeBindingV1":
        values = {
            field: getattr(self, field)
            for field in (
                "binding_id",
                "activation_id",
                "run_id",
                "pin_id",
                "install_id",
                "pinned_descriptor_digest",
                "artifact_digest",
                "implemented_catalog_digest",
                "effective_catalog_digest",
                "owner_epoch",
                "generation_id",
                "state",
                "cleanup_status",
            )
        }
        values.update(changes)
        return RuntimeBindingV1(**values)

    def transition(self, next_state: str) -> "RuntimeBindingV1":
        self.validate()
        _require(next_state in BINDING_STATES, "binding_next_state", repr(next_state))
        _require(next_state in TRANSITIONS[self.state], "binding_transition", f"{self.state}->{next_state}")
        if next_state == "released":
            _require(
                self.cleanup_status in RELEASABLE_CLEANUP,
                "binding_release_without_cleanup",
                self.cleanup_status,
            )
            return self._replace(state="released", cleanup_status="confirmed")
        if next_state == "revoked":
            # Logical revocation precedes physical reclamation: the cleanup fact
            # is `pending` until the executor proves close/drain/reap.
            return self._replace(state="revoked", cleanup_status="pending")
        return self._replace(state=next_state)

    def revoke(self, cleanup: str = "pending") -> "RuntimeBindingV1":
        _require(cleanup in ("pending", "unknown"), "binding_revoke_cleanup", cleanup)
        revoked = self.transition("revoked")
        return revoked._replace(cleanup_status=cleanup)

    def mark_cleanup(self, cleanup: str) -> "RuntimeBindingV1":
        self.validate()
        _require(cleanup in ("pending", "unknown"), "binding_cleanup_next", cleanup)
        _require(self.state == "revoked", "binding_cleanup_state", self.state)
        return self._replace(cleanup_status=cleanup)

    def generation_is_current(self, generation_id: int) -> bool:
        return type(generation_id) is int and generation_id == self.generation_id

    def reject_stale(self, other: "RuntimeBindingV1") -> None:
        """Refuse a reply/delivery carrying an older generation or activation."""
        _require(other.activation_id == self.activation_id, "binding_stale_activation", other.activation_id)
        _require(
            other.generation_id >= self.generation_id,
            "binding_stale_generation",
            f"{other.generation_id}<{self.generation_id}",
        )

    def assert_pinned_descriptor(self, digest: str) -> None:
        _require(is_hex64(digest), "binding_pin_digest", repr(digest))
        _require(
            hmac.compare_digest(digest, self.pinned_descriptor_digest),
            "binding_pin_mismatch",
            digest,
        )

    def assert_artifact(self, digest: str) -> None:
        _require(is_hex64(digest), "binding_artifact_digest", repr(digest))
        _require(hmac.compare_digest(digest, self.artifact_digest), "binding_artifact_mismatch", digest)

    def begin_request(self) -> dict[str, Any]:
        """`native_binding_begin` wire body."""
        return {
            "activation_id": self.activation_id,
            "binding_id": self.binding_id,
            "install_id": self.install_id,
            "pin_id": self.pin_id,
            "run_id": self.run_id,
            "v": PAYLOAD_VERSION,
        }

    def ready_request(self) -> dict[str, Any]:
        return {
            "binding_id": self.binding_id,
            "generation_id": self.generation_id,
            "owner_epoch": self.owner_epoch,
            "v": PAYLOAD_VERSION,
        }

    def revoke_request(self, reason: str) -> dict[str, Any]:
        _require(isinstance(reason, str) and 1 <= len(reason) <= 64, "binding_revoke_reason")
        return {
            "binding_id": self.binding_id,
            "generation_id": self.generation_id,
            "reason": reason,
            "v": PAYLOAD_VERSION,
        }

    def release_request(self, cleanup: str) -> dict[str, Any]:
        _require(cleanup in ("confirmed", "unknown"), "binding_release_cleanup", cleanup)
        return {
            "binding_id": self.binding_id,
            "cleanup": cleanup,
            "generation_id": self.generation_id,
            "v": PAYLOAD_VERSION,
        }

    @classmethod
    def from_payload(cls, value: Mapping[str, Any]) -> "RuntimeBindingV1":
        _require(isinstance(value, Mapping), "binding_shape", type(value).__name__)
        binding = cls(
            binding_id=str(value["binding_id"]),
            activation_id=str(value["activation_id"]),
            run_id=str(value["run_id"]),
            pin_id=str(value["pin_id"]),
            install_id=str(value["install_id"]),
            pinned_descriptor_digest=str(value["pinned_descriptor_digest"]),
            artifact_digest=str(value["artifact_digest"]),
            implemented_catalog_digest=str(value["implemented_catalog_digest"]),
            effective_catalog_digest=str(value["effective_catalog_digest"]),
            owner_epoch=int(value["owner_epoch"]),
            generation_id=int(value["generation_id"]),
            state=str(value["state"]),
            cleanup_status=str(value["cleanup_status"]),
        )
        binding.validate()
        return binding


__all__ = [
    "BINDING_STATES",
    "CALL_ID_PREFIX",
    "CLEANUP_STATES",
    "DispatchCorrelationV1",
    "FORBIDDEN_IDENTITY_FIELDS",
    "NativeQualificationPolicyV1",
    "QualificationDisabled",
    "REQUEST_ID_PREFIX",
    "RELEASABLE_CLEANUP",
    "RuntimeBindingError",
    "RuntimeBindingV1",
    "TRANSITIONS",
]
