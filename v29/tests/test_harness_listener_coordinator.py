#!/usr/bin/env python3
"""H2b-02 unit gate: listener mode coordination."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_listener_coordinator import (  # noqa: E402
    ListenerCoordinator,
    ListenerCoordinatorError,
    plan_listeners,
)

CASES = 0
FAILS = 0


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def dispatch(mode, count=3):
    return {"mode": mode, "listeners": [
        {"ordinal": i, "effect_id": f"e{i}", "key": f"k{i}"} for i in range(count)
    ]}


class Harness:
    def __init__(self, dispositions=None):
        self.claims = []
        self.settles = []
        self.executed = []
        self.debts = []
        self.dispositions = dispositions or {}

    def claim(self, effect_id):
        self.claims.append(effect_id)
        return {"effect_id": effect_id, "token": True}

    def settle(self, token, outcome):
        self.settles.append((token, outcome))
        return {"ok": True}

    def execute(self, entry, previous):
        self.executed.append((entry.ordinal, previous))
        disposition = self.dispositions.get(entry.ordinal, "ok")
        return {"disposition": disposition, "value": {"ordinal": entry.ordinal}, "code": "x" if disposition == "error" else None}

    def debt(self, entry, reason):
        self.debts.append((entry.ordinal, reason))
        return f"debt-{entry.ordinal}"


def coordinator(harness):
    return ListenerCoordinator(claim=harness.claim, settle=harness.settle,
                               execute=harness.execute, record_debt=harness.debt)


def main() -> int:
    # planning
    check([e.ordinal for e in plan_listeners(dispatch("serial"))] == [0, 1, 2], "plan order")
    check(plan_listeners({"mode": "emit", "listeners": []}) == [], "plan empty")
    for bad, reason in [
        ({"mode": "nope", "listeners": []}, "invalid_mode"),
        ({"mode": "serial", "listeners": [{"ordinal": 0}]}, "invalid_effect_id"),
        ({"mode": "serial", "listeners": [{"effect_id": "e"}]}, "invalid_ordinal"),
        ({"mode": "serial", "listeners": [{"ordinal": -1, "effect_id": "e"}]}, "invalid_ordinal"),
        ({"mode": "serial", "listeners": [{"ordinal": 0, "effect_id": "e"}, {"ordinal": 0, "effect_id": "f"}]}, "duplicate_ordinal"),
        ({"mode": "serial", "listeners": "x"}, "invalid_listeners"),
    ]:
        try:
            plan_listeners(bad)
        except ListenerCoordinatorError as exc:
            check(exc.reason == reason, f"plan {reason}")
        else:
            check(False, f"plan {reason}")

    # emit does nothing
    h = Harness()
    result = coordinator(h).run(dispatch("emit"))
    check(result.outcomes == [] and h.claims == [], "emit no-op")

    # parallel runs all, settles all, continues after error
    h = Harness({1: "error"})
    result = coordinator(h).run(dispatch("parallel"))
    check([o.ordinal for o in result.outcomes] == [0, 1, 2], "parallel all")
    check(h.claims == ["e0", "e1", "e2"], "parallel claims")
    check(len(h.settles) == 3, "parallel settles")
    check(result.debt_ids == [], "parallel no debt")

    # serial continues after error
    h = Harness({0: "error"})
    result = coordinator(h).run(dispatch("serial"))
    check(len(result.outcomes) == 3 and not result.stopped, "serial continues")

    # bail stops at first error
    h = Harness({1: "error"})
    result = coordinator(h).run(dispatch("bail"))
    check([o.ordinal for o in result.outcomes] == [0, 1], "bail stops")
    check(result.stopped and result.stop_reason == "bail_error", "bail reason")
    check(h.claims == ["e0", "e1"], "bail claims")

    # waterfall stops and passes previous value
    h = Harness({2: "error"})
    result = coordinator(h).run(dispatch("waterfall"))
    check([o.ordinal for o in result.outcomes] == [0, 1, 2], "waterfall all")
    check(h.executed[0] == (0, None) and h.executed[1][1] == {"ordinal": 0}, "waterfall previous")

    # unknown settles and records debt
    h = Harness({1: "unknown"})
    result = coordinator(h).run(dispatch("serial"))
    check(result.debt_ids == ["debt-1"], "unknown debt")
    check(h.settles[1][1]["disposition"] == "unknown", "unknown settled")

    # bail stops on unknown too
    h = Harness({0: "unknown"})
    result = coordinator(h).run(dispatch("bail"))
    check(result.stopped and len(result.outcomes) == 1, "bail unknown stop")

    # invalid outcome
    h = Harness()
    def bad_execute(entry, previous):
        return {"disposition": "weird"}
    try:
        ListenerCoordinator(claim=h.claim, settle=h.settle, execute=bad_execute).run(dispatch("serial"))
    except ListenerCoordinatorError as exc:
        check(exc.reason == "invalid_disposition", "invalid disposition")
    else:
        check(False, "invalid disposition")

    # no debt recorder: unknown still settles, no debt list
    h = Harness({0: "unknown"})
    result = ListenerCoordinator(claim=h.claim, settle=h.settle, execute=h.execute).run(dispatch("parallel"))
    check(result.debt_ids == [] and len(result.outcomes) == 3, "unknown without debt port")

    # constructor guards
    for kwargs in ({"claim": "x", "settle": lambda t, o: None, "execute": lambda e, p: {}},
                   {"claim": lambda e: None, "settle": "x", "execute": lambda e, p: {}}):
        try:
            ListenerCoordinator(**kwargs)
        except ValueError:
            check(True, "constructor guard")
        else:
            check(False, "constructor guard")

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
