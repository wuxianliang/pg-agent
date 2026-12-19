"""V29 G3s host-side slot/phase type layer.

This module is deliberately a *host constructor and projection* layer: it adds no
SQL objects, does not change ``contributions.kind``, and is not a database
constraint.  A hand-built envelope or direct SQL write can bypass these checks;
the frozen kernel remains the authority for addresses, pins, inverse and audit.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

PHASES: tuple[str, ...] = (
    "driver",
    "input",
    "context",
    "model",
    "tools",
    "gate",
    "output",
)
PHASE_SET = frozenset(PHASES)
LIVE_SLOT_CAPABILITIES = MappingProxyType({
    "model": "model_call",
    "tools": "tool_call",
})
RESERVED_PHASES = tuple(phase for phase in PHASES if phase not in LIVE_SLOT_CAPABILITIES)
CONTRIBUTION_KINDS = frozenset({"service", "listener", "cell", "reservation", "child"})
SLOT_PREFIX = "slot:"
STACK_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
MAX_SLOT_KEY_LENGTH = 128
ALLOWED_MANIFEST_KEYS = frozenset({"requires", "provides", "priority", "check", "listeners"})
REQUIRED_MANIFEST_KEYS = frozenset({"requires", "provides", "priority", "check"})


class SlotValidationError(ValueError):
    """A typed host-construction failure for the G3s slot/phase contract."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


def validate_contribution_kind(kind: Any) -> str:
    """Keep the five-value mechanism axis distinct from the phase vocabulary."""
    if not isinstance(kind, str) or kind not in CONTRIBUTION_KINDS:
        raise SlotValidationError("unknown_kind", f"unknown contribution kind {kind!r}")
    return kind


def _validate_phase(phase: Any) -> str:
    if not isinstance(phase, str) or phase not in PHASES:
        raise SlotValidationError(
            "unknown_phase",
            f"unknown phase {phase!r}; expected one of {', '.join(PHASES)}",
        )
    return phase


def _validate_stack(stack: Any) -> str:
    if not isinstance(stack, str) or not STACK_PATTERN.fullmatch(stack):
        raise SlotValidationError(
            "invalid_stack",
            "stack must match ^[a-z][a-z0-9_-]{0,63}$",
        )
    return stack


def slot_key(phase: str, stack: str = "main") -> str:
    """Return the full logical slot key ``slot:<phase>:<stack>``."""
    phase = _validate_phase(phase)
    stack = _validate_stack(stack)
    key = f"{SLOT_PREFIX}{phase}:{stack}"
    if len(key) > MAX_SLOT_KEY_LENGTH:
        raise SlotValidationError("slot_key_length", "slot key exceeds 128 characters")
    return key


def parse_slot_key(key: Any) -> tuple[str, str]:
    """Parse a full slot key; does not decide whether the phase is live."""
    if not isinstance(key, str) or not key.startswith(SLOT_PREFIX):
        raise SlotValidationError("not_slot_key", f"not a slot key: {key!r}")
    parts = key.split(":")
    if len(parts) != 3 or parts[0] != "slot":
        raise SlotValidationError("invalid_slot_key", f"invalid slot key shape: {key!r}")
    phase = _validate_phase(parts[1])
    stack = _validate_stack(parts[2])
    if len(key) > MAX_SLOT_KEY_LENGTH:
        raise SlotValidationError("slot_key_length", "slot key exceeds 128 characters")
    return phase, stack


def expected_slot_capability(phase: str) -> str | None:
    """Return the v1 live capability mapping, or ``None`` for reserved phases."""
    phase = _validate_phase(phase)
    return LIVE_SLOT_CAPABILITIES.get(phase)


def _require_key(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, Mapping) and isinstance(item.get("key"), str):
        return item["key"]
    raise SlotValidationError("invalid_require", "requires entries must be a key string or an object with key")


def _validate_manifest_shape(manifest: Any) -> Mapping[str, Any]:
    if not isinstance(manifest, Mapping):
        raise SlotValidationError("manifest_shape", "manifest must be an object")
    unknown = sorted(set(manifest) - ALLOWED_MANIFEST_KEYS)
    if unknown:
        raise SlotValidationError(
            "unknown_manifest_field",
            f"manifest has unsupported top-level fields: {', '.join(unknown)}",
        )
    missing = sorted(REQUIRED_MANIFEST_KEYS - set(manifest))
    if missing:
        raise SlotValidationError(
            "manifest_shape",
            f"manifest is missing required fields: {', '.join(missing)}",
        )
    if not isinstance(manifest["requires"], list) or not isinstance(manifest["provides"], list):
        raise SlotValidationError("manifest_shape", "manifest requires/provides must be arrays")
    if (
        not isinstance(manifest["priority"], int)
        or isinstance(manifest["priority"], bool)
    ):
        raise SlotValidationError("manifest_shape", "manifest priority must be an integer")
    if not isinstance(manifest["check"], Mapping):
        raise SlotValidationError("manifest_shape", "manifest check must be an object")
    if "listeners" in manifest and not isinstance(manifest["listeners"], list):
        raise SlotValidationError("manifest_shape", "manifest listeners must be an array")
    return manifest


def validate_manifest_slot_keys(manifest: Mapping[str, Any]) -> None:
    """Validate the G3s slot constraints of a manifest before host construction.

    This is the live constructor gate: reserved phases (driver/input/context/gate/
    output) are vocabulary-only and are rejected here until G4 supplies a
    capability contract.  The kernel still re-validates the manifest shape and
    owns the address/pin/inverse lifecycle.
    """
    manifest = _validate_manifest_shape(manifest)

    provided: set[str] = set()
    for item in manifest["provides"]:
        if not isinstance(item, Mapping):
            raise SlotValidationError("invalid_provide_entry", "provides entries must be objects")
        if set(item) != {"key", "descriptor", "contract_version"}:
            raise SlotValidationError(
                "invalid_provide_entry",
                "provides entries require exactly key, descriptor and contract_version",
            )
        key = item["key"]
        descriptor = item["descriptor"]
        contract_version = item["contract_version"]
        if not isinstance(key, str) or not key or len(key) > MAX_SLOT_KEY_LENGTH:
            raise SlotValidationError("invalid_provide_entry", "provide key must be 1..128 characters")
        if not isinstance(descriptor, Mapping):
            raise SlotValidationError("invalid_provide_entry", "provide descriptor must be an object")
        capability = descriptor.get("capability")
        if not isinstance(capability, str) or not capability:
            raise SlotValidationError("invalid_provide_entry", "provide descriptor needs a capability")
        if not isinstance(contract_version, str) or not contract_version.strip():
            raise SlotValidationError("invalid_provide_entry", "provide contract_version must be non-empty")
        if key in provided:
            raise SlotValidationError("duplicate_provide_key", f"duplicate provide key {key!r}")
        provided.add(key)
        if key.startswith(SLOT_PREFIX):
            phase, _stack = parse_slot_key(key)
            expected = expected_slot_capability(phase)
            if expected is None:
                raise SlotValidationError(
                    "reserved_phase",
                    f"phase {phase!r} is vocabulary-only; no live slot capability is frozen yet",
                )
            if capability != expected:
                raise SlotValidationError(
                    "capability_mismatch",
                    f"slot phase {phase!r} requires capability {expected!r}, got {capability!r}",
                )

    required: set[str] = set()
    model_requires = 0
    for item in manifest["requires"]:
        key = _require_key(item)
        if not key or len(key) > MAX_SLOT_KEY_LENGTH:
            raise SlotValidationError("invalid_require", "require key must be 1..128 characters")
        if key in required:
            raise SlotValidationError("duplicate_require_key", f"duplicate require key {key!r}")
        required.add(key)
        if key.startswith(SLOT_PREFIX):
            phase, _stack = parse_slot_key(key)
            expected = expected_slot_capability(phase)
            if expected is None:
                raise SlotValidationError(
                    "reserved_phase",
                    f"phase {phase!r} is vocabulary-only; no live slot capability is frozen yet",
                )
            if phase == "model":
                model_requires += 1
    if model_requires > 1:
        raise SlotValidationError(
            "multiple_model_slots",
            "a manifest may require at most one model slot; use separate consumer fibers for main/cheap",
        )


def validate_scope_slot_reservation(scope: Mapping[str, Any]) -> None:
    """Reject local slot:* realm overrides and intercept rules in a scope."""
    if not isinstance(scope, Mapping):
        raise SlotValidationError("invalid_scope", "scope must be an object")
    overrides = scope.get("realm_overrides", {})
    if overrides is None:
        overrides = {}
    if not isinstance(overrides, Mapping):
        raise SlotValidationError("invalid_scope", "scope realm_overrides must be an object")
    for key in overrides:
        if isinstance(key, str) and key.startswith(SLOT_PREFIX):
            raise SlotValidationError(
                "slot_realm_override",
                f"slot key {key!r} may not be given a realm override",
            )
    intercept = scope.get("intercept")
    if intercept is None:
        return
    if not isinstance(intercept, Mapping):
        raise SlotValidationError("invalid_scope", "scope intercept must be an object")
    rules = intercept.get("rules")
    if rules is None:
        return
    if not isinstance(rules, list):
        raise SlotValidationError("invalid_scope", "scope intercept rules must be an array")
    for rule in rules:
        if not isinstance(rule, Mapping):
            raise SlotValidationError("invalid_scope", "scope intercept rules must be objects")
        for field in ("key", "realm"):
            value = rule.get(field)
            if isinstance(value, str) and value.startswith(SLOT_PREFIX):
                raise SlotValidationError(
                    "slot_intercept",
                    f"slot namespace may not be intercepted via {field}={value!r}",
                )


def build_slot_provide_entry(
    phase: str,
    stack: str = "main",
    *,
    capability: str | None = None,
    contract_version: str = "1",
    builtin: bool = False,
) -> dict[str, Any]:
    """Build one ordinary manifest ``provides`` entry for a live phase."""
    key = slot_key(phase, stack)
    expected = expected_slot_capability(phase)
    if expected is None:
        raise SlotValidationError(
            "reserved_phase",
            f"phase {phase!r} is vocabulary-only; no live slot capability is frozen yet",
        )
    if capability is None:
        capability = expected
    if capability != expected:
        raise SlotValidationError(
            "capability_mismatch",
            f"slot phase {phase!r} requires capability {expected!r}, got {capability!r}",
        )
    if not isinstance(contract_version, str) or not contract_version.strip():
        raise SlotValidationError("invalid_provide_entry", "contract_version must be non-empty")
    descriptor: dict[str, Any] = {"capability": capability}
    if builtin:
        descriptor["builtin"] = True
    return {
        "key": key,
        "descriptor": descriptor,
        "contract_version": contract_version,
    }


__all__ = [
    "ALLOWED_MANIFEST_KEYS",
    "CONTRIBUTION_KINDS",
    "LIVE_SLOT_CAPABILITIES",
    "PHASES",
    "RESERVED_PHASES",
    "SLOT_PREFIX",
    "SlotValidationError",
    "build_slot_provide_entry",
    "expected_slot_capability",
    "parse_slot_key",
    "slot_key",
    "validate_contribution_kind",
    "validate_manifest_slot_keys",
    "validate_scope_slot_reservation",
]
