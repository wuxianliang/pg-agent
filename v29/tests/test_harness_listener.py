#!/usr/bin/env python3
"""H2b-01 unit gate: listener claim/settle envelope construction."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_listener import (  # noqa: E402
    HarnessListenerDriver,
    HarnessListenerError,
    ListenerClaim,
)

CASES = 0
FAILS = 0


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def expect_error(fn, reason: str, name: str) -> None:
    global CASES
    try:
        fn()
    except HarnessListenerError as exc:
        CASES += 1
        if exc.reason != reason:
            FAILS += 1
            print(f"FAIL {name}: reason {exc.reason}")
        return
    CASES += 1
    print(f"FAIL {name}: no error")


class FakeAdvance:
    def __init__(self, response=None):
        self.calls = []
        self.response = response or {"claim": {"attempt": 1, "fence": 0, "owner": "o"}, "ok": True}

    def __call__(self, effect_id, envelope):
        self.calls.append((effect_id, envelope))
        return b"", self.response, envelope


def main() -> int:
    fake = FakeAdvance()
    driver = HarnessListenerDriver(fake, lease_ms=1234)
    claim = driver.claim("eff-1")
    check(claim.token == {"attempt": 1, "fence": 0, "owner": "o"}, "claim token")
    check(fake.calls[0][0] == "eff-1", "claim effect id")
    check(fake.calls[0][1] == {"v": 1, "class": "claim", "claim": None, "body": {"lease_ms": 1234}}, "claim envelope")

    driver.settle(claim, disposition="ok", value={"x": 1})
    envelope = fake.calls[-1][1]
    check(envelope["class"] == "success", "success class")
    check(envelope["body"] == {"kind": "listener_call", "result": {"value": {"x": 1}}}, "success body")
    check(envelope["claim"] == claim.token, "claim echoed")

    driver.settle(claim, disposition="error", code="bad", detail={"why": "x"})
    envelope = fake.calls[-1][1]
    check(envelope["class"] == "failure", "failure class")
    check(envelope["body"] == {"kind": "listener_call", "error": {"code": "bad", "detail": {"why": "x"}}}, "failure body")

    driver.settle(claim, disposition="error", code="bad")
    check(fake.calls[-1][1]["body"] == {"kind": "listener_call", "error": {"code": "bad"}}, "failure without detail")

    driver.settle(claim, disposition="unknown")
    envelope = fake.calls[-1][1]
    check(envelope["class"] == "unknown", "unknown class")
    check(envelope["body"] == {"kind": "listener_call"}, "unknown body")

    expect_error(lambda: driver.settle(claim, disposition="weird"), "invalid_disposition", "bad disposition")
    expect_error(lambda: driver.settle(claim, disposition="error"), "invalid_error", "error no code")
    expect_error(lambda: driver.settle(claim, disposition="error", code="x", detail=[]), "invalid_error", "detail non-mapping")

    # malformed claims / responses
    expect_error(lambda: HarnessListenerDriver(FakeAdvance({"ok": True})).claim("e"), "claim_missing", "missing claim")
    expect_error(lambda: HarnessListenerDriver(FakeAdvance("nope")).claim("e"), "invalid_response", "non-mapping response")

    def boom(effect_id, envelope):
        raise RuntimeError("db")

    expect_error(lambda: HarnessListenerDriver(boom).claim("e"), "advance_failed", "writer exception")
    expect_error(lambda: HarnessListenerDriver(lambda e, x: (b"", {"ok": False}), ).settle(claim, disposition="ok", value=1),
                 "settle_refused", "settle refused")
    expect_error(lambda: HarnessListenerDriver(lambda e, x: b"", ).claim("e"), "invalid_response", "bytes response")

    # constructor guards
    try:
        HarnessListenerDriver("nope")
    except ValueError:
        check(True, "callable guard")
    else:
        check(False, "callable guard")
    try:
        HarnessListenerDriver(lambda e, x: {}, lease_ms=0)
    except ValueError:
        check(True, "lease guard")
    else:
        check(False, "lease guard")

    # claim object identity
    check(ListenerClaim("e", {"a": 1}).effect_id == "e", "claim dataclass")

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
