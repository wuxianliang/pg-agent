#!/usr/bin/env python3
"""V29 G3s slot/phase type-layer gate.

The static half is pure Python and never connects to PostgreSQL.  ``--live`` is
the explicit opt-in gate for the scratch PostgreSQL 18.4 vectors (M3).
"""
from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.cordis import slots  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _expect_error(code: str, operation, label: str) -> slots.SlotValidationError:
    try:
        operation()
    except slots.SlotValidationError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}: {exc}")
        return exc
    raise AssertionError(f"{label}: expected {code}, nothing was rejected")


def _manifest(*, provides: list[Any] | None = None, requires: list[Any] | None = None) -> dict[str, Any]:
    return {
        "requires": list(requires or []),
        "provides": list(provides or []),
        "priority": 0,
        "check": {},
    }


def _provide(phase: str, stack: str = "main", *, builtin: bool = False) -> dict[str, Any]:
    return slots.build_slot_provide_entry(phase, stack, builtin=builtin)


def _static_vocabulary() -> None:
    check(slots.PHASES == ("driver", "input", "context", "model", "tools", "gate", "output"), "SLOT-000: seven phases in frozen order")
    check(slots.RESERVED_PHASES == ("driver", "input", "context", "gate", "output"), "SLOT-000: reserved phases")
    check(slots.expected_slot_capability("model") == "model_call", "SLOT-000: model capability")
    check(slots.expected_slot_capability("tools") == "tool_call", "SLOT-000: tools capability")
    check(slots.expected_slot_capability("gate") is None, "SLOT-000: gate is reserved")
    check(slots.slot_key("model", "main") == "slot:model:main", "SLOT-000: key grammar")
    check(slots.parse_slot_key("slot:model:cheap") == ("model", "cheap"), "SLOT-000: parse key")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "Cheap"), "SLOT-000: uppercase stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "two:parts"), "SLOT-000: colon stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", ""), "SLOT-000: empty stack")
    _expect_error("invalid_stack", lambda: slots.slot_key("model", "-bad"), "SLOT-000: leading dash")


def _slot_001_unknown_phase() -> None:
    error = _expect_error(
        "unknown_phase",
        lambda: slots.slot_key("prompt", "main"),
        "SLOT-001: prompt phase",
    )
    check("unknown phase" in str(error), "SLOT-001: message names unknown phase")
    error = _expect_error(
        "unknown_phase",
        lambda: slots.parse_slot_key("slot:prompt:main"),
        "SLOT-001: prompt in key",
    )
    check(error.code != "unknown_kind", "SLOT-001: phase error differs from kind error")
    kind_error = _expect_error(
        "unknown_kind",
        lambda: slots.validate_contribution_kind("phase"),
        "SLOT-001: unknown mechanism kind",
    )
    check(kind_error.code != error.code, "SLOT-001: unknown phase and unknown kind are distinguishable")
    _expect_error(
        "unknown_manifest_field",
        lambda: slots.validate_manifest_slot_keys({**_manifest(), "phase": "prompt"}),
        "SLOT-001: manifest cannot invent phase field",
    )


def _slot_003a_multiple_model_slots() -> None:
    manifest = _manifest(requires=["slot:model:main", "slot:model:cheap"])
    _expect_error(
        "multiple_model_slots",
        lambda: slots.validate_manifest_slot_keys(manifest),
        "SLOT-003A: two model slots in one manifest",
    )
    manifest = _manifest(requires=["slot:model:main", "slot:tools:main"])
    slots.validate_manifest_slot_keys(manifest)
    check(True, "SLOT-003A: model + tools is allowed")


def _slot_006_multi_phase_manifest() -> None:
    manifest = _manifest(
        provides=[
            _provide("model", "main"),
            _provide("tools", "main"),
        ]
    )
    slots.validate_manifest_slot_keys(manifest)
    check(manifest["provides"][0]["key"] == "slot:model:main", "SLOT-006: model provide key")
    check(manifest["provides"][1]["key"] == "slot:tools:main", "SLOT-006: tools provide key")
    check(manifest["provides"][0]["descriptor"]["capability"] == "model_call", "SLOT-006: model capability")
    check(manifest["provides"][1]["descriptor"]["capability"] == "tool_call", "SLOT-006: tools capability")
    _expect_error(
        "duplicate_provide_key",
        lambda: slots.validate_manifest_slot_keys(_manifest(provides=[_provide("model"), _provide("model")])),
        "SLOT-006: duplicate provide key",
    )


def _slot_010_forbidden_phases() -> None:
    for phase in ("workspace", "memory", "event"):
        _expect_error(
            "unknown_phase",
            lambda phase=phase: slots.slot_key(phase, "main"),
            f"SLOT-010: {phase} is not a phase",
        )
        _expect_error(
            "unknown_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(provides=[{"key": f"slot:{phase}:main", "descriptor": {"capability": "cap"}, "contract_version": "1"}])),
            f"SLOT-010: {phase} rejected in manifest",
        )


def _slot_011a_scope_reservation() -> None:
    root = {"mode": "root", "id": "00000000-0000-4000-8000-0000000000b3", "realm_overrides": {"slot:model:main": "cheap"}}
    _expect_error(
        "slot_realm_override",
        lambda: slots.validate_scope_slot_reservation(root),
        "SLOT-011A: root slot override",
    )
    child = {
        "mode": "child",
        "id": "00000000-0000-4000-8000-0000000000c3",
        "parent_id": "00000000-0000-4000-8000-0000000000b3",
        "realm_overrides": {},
        "intercept": {
            "v": 1,
            "rules": [
                {"realm": "root", "key": "slot:tools:main", "action": "reject"},
            ],
        },
    }
    _expect_error(
        "slot_intercept",
        lambda: slots.validate_scope_slot_reservation(child),
        "SLOT-011A: child slot intercept",
    )
    clean = {"mode": "existing", "id": "00000000-0000-4000-8000-0000000000b3"}
    slots.validate_scope_slot_reservation(clean)
    check(True, "SLOT-011A: ordinary scope accepted")


def _slot_012a_manifest_shape() -> None:
    base = _manifest(provides=[_provide("model")])
    for field in ("uses", "exports", "extra"):
        manifest = copy.deepcopy(base)
        manifest[field] = []
        _expect_error(
            "unknown_manifest_field",
            lambda manifest=manifest: slots.validate_manifest_slot_keys(manifest),
            f"SLOT-012A: rejects top-level {field}",
        )
    _expect_error(
        "manifest_shape",
        lambda: slots.validate_manifest_slot_keys({"requires": [], "provides": []}),
        "SLOT-012A: missing required manifest entries",
    )


def _slot_013_014_capability_and_reserved() -> None:
    for phase in ("driver", "input", "context", "gate", "output"):
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.build_slot_provide_entry(phase),
            f"SLOT-014: reserved phase {phase}",
        )
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(provides=[{"key": f"slot:{phase}:main", "descriptor": {"capability": "cap"}, "contract_version": "1"}])),
            f"SLOT-014: reserved phase {phase} in manifest",
        )
        _expect_error(
            "reserved_phase",
            lambda phase=phase: slots.validate_manifest_slot_keys(_manifest(requires=[f"slot:{phase}:main"])),
            f"SLOT-014: reserved phase {phase} requirement",
        )
    _expect_error(
        "capability_mismatch",
        lambda: slots.build_slot_provide_entry("model", capability="tool_call"),
        "SLOT-013: model capability mismatch",
    )
    manifest = {
        "requires": [],
        "provides": [
            {"key": "slot:model:main", "descriptor": {"capability": "tool_call"}, "contract_version": "1"}
        ],
        "priority": 0,
        "check": {},
    }
    _expect_error(
        "capability_mismatch",
        lambda: slots.validate_manifest_slot_keys(manifest),
        "SLOT-013: manifest capability mismatch",
    )


def _slot_builtin_marker() -> None:
    entry = slots.build_slot_provide_entry("model", "main", builtin=True)
    check(entry["descriptor"] == {"capability": "model_call", "builtin": True}, "SLOT-004: builtin marker")
    check("builtin" not in slots.build_slot_provide_entry("model", "main")["descriptor"], "SLOT-004: non-default has no builtin marker")
    builtin_manifest = _manifest(provides=[entry])
    slots.validate_manifest_slot_keys(builtin_manifest)
    check(True, "SLOT-004: builtin manifest accepted")


STATIC_CASES = (
    _static_vocabulary,
    _slot_001_unknown_phase,
    _slot_003a_multiple_model_slots,
    _slot_006_multi_phase_manifest,
    _slot_010_forbidden_phases,
    _slot_011a_scope_reservation,
    _slot_012a_manifest_shape,
    _slot_013_014_capability_and_reserved,
    _slot_builtin_marker,
)


def _run_live() -> int:
    print("[not_run] v29 g3s slots live; reason=live_vectors_land_in_m3; vectors_pass=0")
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="run the scratch PostgreSQL 18.4 vectors")
    args = parser.parse_args(argv)
    if args.live:
        return _run_live()

    global CASES
    CASES = 0
    try:
        for case in STATIC_CASES:
            case()
    except (AssertionError, ValueError, TypeError) as exc:
        print(f"[failed] v29 g3s slots cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g3s slots static; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
