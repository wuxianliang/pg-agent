"""R2-02: trusted S1 attempt identity derived from authoritative Cordis rows.

The builder never trusts control fields from dispatch.input/business payload.
It takes the already-authenticated claim context, the pin identity returned by
``v29_cordis.harness_identity_get``, and the frozen budget, then produces the
per-attempt ``HarnessAttemptRecorder`` and the HC section 6.4 ``binding_digest``.
Missing or inconsistent material fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import v29.runtime.harness_composition as hc
import v29.runtime.harness_protocol as hp
from v29.contracts.envelope import canonical_json_bytes
from v29.runtime.harness_gateway import S1_PROFILE

BINDING_DOMAIN = "binding"
REQUIRED_IDENTITY = (
    "logical_artifact_id",
    "build_id",
    "approval_id",
    "attestation_id",
    "admission_id",
    "artifact_digest",
    "contract_digest",
    "descriptor_digest",
)


class RuntimeIdentityError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _require(value: Any, name: str, reason: str) -> None:
    if value is None or (isinstance(value, str) and not value):
        raise RuntimeIdentityError(reason, name)


def _uuid(value: Any, name: str) -> str:
    try:
        hp.validate_uuid_text(value, label=name)
    except hp.HarnessProtocolError as exc:
        raise RuntimeIdentityError("invalid_identity", f"{name}: {exc}") from None
    return value


def _digest(value: Any, name: str) -> str:
    try:
        hp.validate_digest_hex(value, label=name)
    except hp.HarnessProtocolError as exc:
        raise RuntimeIdentityError("invalid_identity", f"{name}: {exc}") from None
    return value


@dataclass(frozen=True)
class AttemptIdentity:
    recorder: hc.HarnessAttemptRecorder
    binding_digest: str
    binding_object: Mapping[str, Any]
    contract_digest: str
    descriptor_digest: str
    budget_digest: str
    state_revision: int
    admission_id: str
    build_id: str
    logical_artifact_id: str


def build_attempt_identity(
    *,
    context: Mapping[str, Any],
    identity: Mapping[str, Any],
    budget: Mapping[str, int],
    state_revision: int = 0,
) -> AttemptIdentity:
    """Build the per-attempt recorder and binding digest, or fail closed."""
    if not isinstance(context, Mapping) or not isinstance(identity, Mapping):
        raise RuntimeIdentityError("invalid_identity", "mapping required")
    if not isinstance(budget, Mapping):
        raise RuntimeIdentityError("invalid_budget", "mapping required")
    try:
        hp.validate_budget(budget)
    except hp.HarnessProtocolError as exc:
        raise RuntimeIdentityError("invalid_budget", str(exc)) from None
    if type(state_revision) is not int or state_revision < 0:
        raise RuntimeIdentityError("invalid_state_revision", str(state_revision))
    if identity.get("found") is not True:
        raise RuntimeIdentityError("identity_not_found", str(identity.get("reason") or ""))
    for name in REQUIRED_IDENTITY:
        _require(identity.get(name), name, "identity_incomplete")

    effect_id = _uuid(context.get("effect_id"), "effect_id")
    fiber_id = _uuid(context.get("fiber_id"), "fiber_id")
    episode_id = _uuid(context.get("episode_id"), "episode_id")
    claim_owner = context.get("owner")
    if type(claim_owner) is not str or not claim_owner:
        raise RuntimeIdentityError("identity_incomplete", "owner")
    attempt = context.get("attempt")
    fence = context.get("fence")
    if type(attempt) is not int or attempt < 1 or type(fence) is not int or fence < 0 or fence > attempt:
        raise RuntimeIdentityError("invalid_claim", "attempt/fence")
    episode_epoch = context.get("episode_epoch")
    if type(episode_epoch) is not int or episode_epoch < 1:
        raise RuntimeIdentityError("identity_incomplete", "episode_epoch")
    request_actor = context.get("request_actor")
    if type(request_actor) is not str or not request_actor.strip():
        raise RuntimeIdentityError("identity_incomplete", "request_actor")
    pin_id = _uuid(context.get("pin_id"), "pin_id")
    handler_key = context.get("handler_key")
    operation = context.get("operation")
    if type(handler_key) is not str or not handler_key or type(operation) is not str or not operation:
        raise RuntimeIdentityError("identity_incomplete", "handler_key/operation")
    request_kind = context.get("request_kind", "dispatch")
    if request_kind not in ("dispatch", "inverse", "teardown"):
        raise RuntimeIdentityError("invalid_identity", "request_kind")

    has_run = "run_id" in context or "generation" in context
    run_id = None
    generation = None
    if has_run:
        run_id = _uuid(context.get("run_id"), "run_id")
        generation = context.get("generation")
        if type(generation) is not int or generation < 1:
            raise RuntimeIdentityError("invalid_identity", "generation")

    contract_digest = _digest(identity.get("contract_digest"), "contract_digest")
    descriptor_digest = _digest(identity.get("descriptor_digest"), "descriptor_digest")
    artifact_digest = _digest(identity.get("artifact_digest"), "artifact_digest")
    logical_artifact_id = _uuid(identity.get("logical_artifact_id"), "logical_artifact_id")
    build_id = _uuid(identity.get("build_id"), "build_id")
    approval_id = _uuid(identity.get("approval_id"), "approval_id")
    attestation_id = _uuid(identity.get("attestation_id"), "attestation_id")
    admission_id = _uuid(identity.get("admission_id"), "admission_id")
    budget_digest = hp.budget_digest(dict(budget))

    binding: dict[str, Any] = {
        "v": 1,
        "request_actor": request_actor,
        "effect_id": effect_id,
        "effect_kind": "tool_call",
        "attempt": attempt,
        "fence": fence,
        "claim_owner": claim_owner,
        "fiber_id": fiber_id,
        "episode_id": episode_id,
        "episode_epoch": episode_epoch,
        "request_kind": request_kind,
        "logical_artifact_id": logical_artifact_id,
        "abi_version": hp.S1_ABI_VERSION,
        "handler_key": handler_key,
        "operation": operation,
        "contract_digest": contract_digest,
        "descriptor_digest": descriptor_digest,
        "budget_digest": budget_digest,
        "pin_id": pin_id,
        "build_id": build_id,
        "admission_id": admission_id,
        "approval_id": approval_id,
        "attestation_id": attestation_id,
        "artifact_digest": artifact_digest,
    }
    if has_run:
        binding["run_id"] = run_id
        binding["driving_generation"] = generation
    binding_digest = hp.domain_digest(BINDING_DOMAIN, canonical_json_bytes(binding))

    recorder = hc.HarnessAttemptRecorder(
        contract_digest=contract_digest,
        descriptor_digest=descriptor_digest,
        budget_digest=budget_digest,
        state_revision=state_revision,
        profile=S1_PROFILE,
        logical_artifact_id=logical_artifact_id,
        build_id=build_id,
        abi_version=hp.S1_ABI_VERSION,
        pin_id=pin_id,
        execution_lane="g5",
    )
    return AttemptIdentity(
        recorder=recorder,
        binding_digest=binding_digest,
        binding_object=binding,
        contract_digest=contract_digest,
        descriptor_digest=descriptor_digest,
        budget_digest=budget_digest,
        state_revision=state_revision,
        admission_id=admission_id,
        build_id=build_id,
        logical_artifact_id=logical_artifact_id,
    )


__all__ = ["BINDING_DOMAIN", "RuntimeIdentityError", "AttemptIdentity", "build_attempt_identity"]
