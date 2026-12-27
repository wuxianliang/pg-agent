#!/usr/bin/env python3
"""R2-03 unit gate: explicit Harness driver decisions."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.gateway import DRIVER_DECISIONS, ExecutionResult  # noqa: E402
from v29.runtime.harness_gateway import HarnessGateway  # noqa: E402

CASES = 0
FAILS = 0


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


def main() -> int:
    check(DRIVER_DECISIONS == frozenset({"continue", "stop_recovery", "stop_rejected"}), "closed decision set")
    check(ExecutionResult("responded_ok").driver_decision is None, "default none")
    check(ExecutionResult("responded_ok", driver_decision="continue").driver_decision == "continue", "accept continue")
    try:
        ExecutionResult("responded_ok", driver_decision="maybe")
    except ValueError:
        check(True, "reject unknown")
    else:
        check(False, "reject unknown")

    error = HarnessGateway._error("operation_not_allowed")
    check(error.driver_decision == "stop_rejected", "pre-admission error is rejected (legacy settlement stays eligible)")

    uncertain = HarnessGateway._withheld_uncertain("attempt_pending")
    check(uncertain.disposition == "send_uncertain" and uncertain.driver_decision == "stop_recovery", "uncertain recovery")

    refused = HarnessGateway._withheld_error("invalid_input")
    check(refused.disposition == "responded_error" and refused.driver_decision == "stop_rejected", "withheld error rejected")

    slot = HarnessGateway._slot_failure("slot_lookup_failed")
    check(slot.driver_decision == "stop_recovery", "slot failure recovery")

    print(f"PASS: {CASES} cases" if not FAILS else f"FAIL: {FAILS}/{CASES}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
