"""V29 G3s host-side slot/phase type layer.

This module is deliberately a *host constructor and projection* layer: it adds no
SQL objects, does not change ``contributions.kind``, and is not a database
constraint.  A hand-built envelope or direct SQL write can bypass these checks;
the frozen kernel remains the authority for addresses, pins, inverse and audit.
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from v29.contracts.envelope import canonical_digest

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
            phase, stack = parse_slot_key(key)
            if "builtin" in descriptor and type(descriptor["builtin"]) is not bool:
                raise SlotValidationError(
                    "invalid_builtin",
                    "provide descriptor builtin must be a JSON boolean",
                )
            if descriptor.get("builtin") is True and stack != "main":
                raise SlotValidationError(
                    "builtin_stack",
                    "a builtin default must use stack 'main'",
                )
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


def _cursor_dicts(cursor: Any) -> list[dict[str, Any]]:
    names = [column.name if hasattr(column, "name") else column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _mapping_value(value: Any, label: str) -> Mapping[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError as exc:
            raise SlotValidationError("slot_scope_unavailable", f"{label} is not readable") from exc
        if isinstance(decoded, Mapping):
            return decoded
    raise SlotValidationError("slot_scope_unavailable", f"{label} is not an object")


def _json_text(value: Any) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= 128


def _descriptor_depth(value: Any) -> int:
    if isinstance(value, Mapping):
        return 1 + max((_descriptor_depth(item) for item in value.values()), default=0)
    if isinstance(value, (list, tuple)):
        return 1 + max((_descriptor_depth(item) for item in value), default=0)
    return 0


def _validate_realm_overrides(overrides: Mapping[str, Any]) -> None:
    for name, value in overrides.items():
        if not isinstance(name, str) or not _json_text(value):
            raise SlotValidationError(
                "slot_scope_unavailable",
                "scope realm_overrides contains an invalid text map entry",
            )


def _validate_intercept(intercept: Mapping[str, Any]) -> None:
    if not intercept:
        return
    if set(intercept) != {"v", "rules"}:
        raise SlotValidationError("slot_scope_unavailable", "scope intercept envelope is not exact")
    if type(intercept.get("v")) is not int or intercept.get("v") != 1:
        raise SlotValidationError("slot_scope_unavailable", "scope intercept version is invalid")
    rules = intercept.get("rules")
    if not isinstance(rules, list) or not 1 <= len(rules) <= 16:
        raise SlotValidationError("slot_scope_unavailable", "scope intercept rules are invalid")
    seen: set[tuple[str, str]] = set()
    for rule in rules:
        if not isinstance(rule, Mapping):
            raise SlotValidationError("slot_scope_unavailable", "scope intercept rule is not an object")
        realm = rule.get("realm")
        key = rule.get("key")
        action = rule.get("action")
        if not _json_text(realm) or not _json_text(key):
            raise SlotValidationError("slot_scope_unavailable", "scope intercept rule realm/key is invalid")
        pair = (realm, key)
        if pair in seen:
            raise SlotValidationError("slot_scope_unavailable", "scope intercept rule is duplicated")
        seen.add(pair)
        if action == "reject":
            if set(rule) != {"realm", "key", "action"}:
                raise SlotValidationError("slot_scope_unavailable", "scope reject rule is not exact")
        elif action == "replace":
            if set(rule) != {
                "realm",
                "key",
                "action",
                "descriptor",
                "descriptor_digest",
                "contract_version",
            }:
                raise SlotValidationError("slot_scope_unavailable", "scope replace rule is not exact")
            descriptor = rule.get("descriptor")
            if not isinstance(descriptor, Mapping) or not _json_text(descriptor.get("capability")):
                raise SlotValidationError("slot_scope_unavailable", "scope replace descriptor is invalid")
            if _descriptor_depth(descriptor) > 4:
                raise SlotValidationError("slot_scope_unavailable", "scope replace descriptor is too deep")
            if not _json_text(rule.get("contract_version")):
                raise SlotValidationError("slot_scope_unavailable", "scope replace contract_version is invalid")
            digest = rule.get("descriptor_digest")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise SlotValidationError("slot_scope_unavailable", "scope replace descriptor_digest is invalid")
            try:
                expected = canonical_digest(descriptor)
            except Exception as exc:
                raise SlotValidationError(
                    "slot_scope_unavailable",
                    "scope replace descriptor is not canonical JSON",
                ) from exc
            if digest != expected:
                raise SlotValidationError("slot_scope_unavailable", "scope replace descriptor_digest does not match")
        else:
            raise SlotValidationError("slot_scope_unavailable", "scope intercept action is invalid")


def assert_live_slot_realm_root(conn: Any, scope_id: Any, key: str) -> None:
    """Fail-closed live check: the slot key resolves from root, with no slot hook.

    The complete ancestor chain is read in one recursive query.  Any slot:*
    override or intercept anywhere on the chain is illegal, even when its value
    happens to be 'root'.  A missing, closed, cyclic, too-deep or unreadable
    chain is rejected; this function never falls back to the local scope alone.
    """
    parse_slot_key(key)
    try:
        scope_uuid = str(uuid.UUID(str(scope_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise SlotValidationError("slot_scope_unavailable", "scope id is not readable") from exc

    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                WITH RECURSIVE a(scope_id, parent_scope_id, realm_overrides, intercept,
                                 closed_at, depth, path, cycle) AS (
                  SELECT s.scope_id, s.parent_scope_id, s.realm_overrides, s.intercept,
                         s.closed_at, 0, ARRAY[s.scope_id], false
                    FROM v29_cordis.scopes s
                   WHERE s.scope_id = %s::uuid
                  UNION ALL
                  SELECT s.scope_id, s.parent_scope_id, s.realm_overrides, s.intercept,
                         s.closed_at, a.depth + 1, a.path || s.scope_id,
                         s.scope_id = ANY(a.path)
                    FROM a
                    JOIN v29_cordis.scopes s ON s.scope_id = a.parent_scope_id
                   WHERE NOT a.cycle AND a.depth < 513
                )
                SELECT scope_id::text AS scope_id, parent_scope_id::text AS parent_scope_id,
                       realm_overrides, intercept, closed_at, depth, cycle
                  FROM a
                 ORDER BY depth
                """,
                (scope_uuid,),
            )
            rows = _cursor_dicts(cursor)
    except SlotValidationError:
        raise
    except Exception as exc:
        raise SlotValidationError("slot_scope_unavailable", "scope ancestry is not readable") from exc

    if not rows:
        raise SlotValidationError("slot_scope_missing", "scope is missing or unreadable")
    if any(row["closed_at"] is not None for row in rows):
        raise SlotValidationError("slot_scope_closed", "scope ancestry contains a closed scope")
    if any(bool(row["cycle"]) for row in rows):
        raise SlotValidationError("slot_scope_cycle", "scope ancestry contains a cycle")
    if max(int(row["depth"]) for row in rows) >= 512:
        raise SlotValidationError("slot_scope_depth", "scope ancestry exceeds the 512-node bound")
    if rows[-1]["parent_scope_id"] is not None:
        raise SlotValidationError("slot_scope_unavailable", "scope ancestry does not terminate at a root")

    for row in rows:
        overrides = _mapping_value(row["realm_overrides"], "scope realm_overrides")
        _validate_realm_overrides(overrides)
        if any(isinstance(name, str) and name.startswith(SLOT_PREFIX) for name in overrides):
            raise SlotValidationError(
                "slot_realm_override",
                "scope ancestry contains a slot:* realm override",
            )
        intercept = _mapping_value(row["intercept"], "scope intercept")
        _validate_intercept(intercept)
        for rule in intercept.get("rules", []):
            for field in ("key", "realm"):
                value = rule.get(field)
                if isinstance(value, str) and value.startswith(SLOT_PREFIX):
                    raise SlotValidationError(
                        "slot_intercept",
                        "scope ancestry contains a slot:* intercept rule",
                    )


PROJECTION_SCHEMA_VERSION = "v29_g3s_slot_projection_v0"


def project_slots(conn: Any) -> dict[str, Any]:
    """Read-only phase → stack → contribution@digest → builtin → pins projection.

    Contributions and pins are read by one SQL statement, so the projection is
    a single statement snapshot under the caller's isolation level.
    """
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.contribution_id::text AS contribution_id,
                       c.fiber_id::text AS fiber_id,
                       c.episode_id::text AS episode_id,
                       c.seq, c.kind, c.realm, c.key,
                       c.descriptor->>'capability' AS capability,
                       c.descriptor->'builtin' AS builtin,
                       c.descriptor_digest,
                       c.contract_version,
                       c.contract_digest,
                       c.state,
                       c.withdrawn_at::text AS withdrawn_at,
                       c.released_at::text AS released_at,
                       c.created_at::text AS created_at,
                       coalesce(p.pins, '[]'::jsonb) AS pins
                  FROM v29_cordis.contributions c
                  LEFT JOIN LATERAL (
                    SELECT jsonb_agg(jsonb_build_object(
                             'pin_id', p.pin_id::text,
                             'key', p.key,
                             'consumer_fiber_id', p.consumer_fiber_id::text,
                             'consumer_episode_id', p.consumer_episode_id::text,
                             'consumer_run_id', p.consumer_run_id::text,
                             'provider_fiber_id', p.provider_fiber_id::text,
                             'provider_episode_id', p.provider_episode_id::text,
                             'provider_epoch', p.provider_epoch,
                             'contract_digest', p.contract_digest,
                             'released_at', p.released_at::text,
                             'created_at', p.created_at::text
                           ) ORDER BY p.pin_id) AS pins
                      FROM v29_cordis.pins p
                     WHERE p.contribution_id = c.contribution_id
                  ) p ON true
                 WHERE c.kind = 'service' AND left(c.key, 5) = 'slot:'
                 ORDER BY c.key, c.created_at, c.contribution_id
                """
            )
            contributions = _cursor_dicts(cursor)
    except Exception as exc:
        raise SlotValidationError("slot_projection_unreadable", "slot projection could not read contributions/pins") from exc

    grouped: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in contributions:
        key = row.get("key")
        if not isinstance(key, str) or not key.startswith(SLOT_PREFIX):
            continue
        if row.get("realm") != "root":
            continue
        try:
            phase, stack = parse_slot_key(key)
        except SlotValidationError:
            continue
        pins = row.get("pins")
        if isinstance(pins, str):
            try:
                pins = json.loads(pins)
            except ValueError as exc:
                raise SlotValidationError("slot_projection_unreadable", "projected pins are not readable") from exc
        if pins is None:
            pins = []
        if not isinstance(pins, list):
            raise SlotValidationError("slot_projection_unreadable", "projected pins are not an array")
        entry = {
            "contribution_id": row["contribution_id"],
            "fiber_id": row["fiber_id"],
            "episode_id": row["episode_id"],
            "seq": row["seq"],
            "capability": row["capability"],
            "descriptor_digest": row["descriptor_digest"],
            "contract_version": row["contract_version"],
            "contract_digest": row["contract_digest"],
            "builtin": row["builtin"] is True,
            "state": row["state"],
            "withdrawn_at": row["withdrawn_at"],
            "released_at": row["released_at"],
            "created_at": row["created_at"],
            "pins": pins,
        }
        grouped.setdefault(phase, {}).setdefault(stack, []).append(entry)

    phases: list[dict[str, Any]] = []
    for phase in PHASES:
        stacks = grouped.get(phase)
        if not stacks:
            continue
        phases.append({
            "phase": phase,
            "stacks": [
                {
                    "stack": stack,
                    "key": slot_key(phase, stack),
                    "contributions": stacks[stack],
                }
                for stack in sorted(stacks)
            ],
        })
    return {
        "schema_version": PROJECTION_SCHEMA_VERSION,
        "phases": phases,
    }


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
    if type(builtin) is not bool:
        raise SlotValidationError("invalid_builtin", "builtin must be a JSON boolean")
    if builtin and stack != "main":
        raise SlotValidationError("builtin_stack", "a builtin default must use stack 'main'")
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
    "assert_live_slot_realm_root",
    "build_slot_provide_entry",
    "expected_slot_capability",
    "parse_slot_key",
    "project_slots",
    "slot_key",
    "validate_contribution_kind",
    "validate_manifest_slot_keys",
    "validate_scope_slot_reservation",
]
