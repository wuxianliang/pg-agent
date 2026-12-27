#!/usr/bin/env python3
"""H4-03 unit gate: session idempotency, unknown, reconcile, cancel."""
from __future__ import annotations

import base64
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29" / "runtime"))

from v29.runtime.harness_process import (  # noqa: E402
    HarnessProcessAdapter,
    HarnessProcessSession,
    ProcessProfileV1,
    ProcessProtocolError,
)

CASES = 0
FAILS = 0
DIGEST = "c" * 64


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def response(status="ok", output=b"ok"):
    return (
        json.dumps(
            {
                "v": 1,
                "status": status,
                "output_b64": base64.b64encode(output).decode(),
                "stderr_b64": "",
                "exit_code": 0,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        + b"\n"
    )


class Counter:
    def __init__(self, payload):
        self.calls = 0
        self.payload = payload

    def __call__(self, frame, timeout):
        self.calls += 1
        return self.payload


def make(payload, *, cancel=None, cleanup=None):
    profile = ProcessProfileV1(
        artifact_path="/opt/harness",
        cwd="/tmp",
        argv=("h",),
        timeout_ms=1000,
        runtime_digest=DIGEST,
        descriptor_digest=DIGEST,
    )
    counter = Counter(payload)
    adapter = HarnessProcessAdapter(profile, invoker=counter, cancel=cancel, cleanup=cleanup)
    return HarnessProcessSession(adapter), counter


def main() -> int:
    session, counter = make(response())
    first = session.dispatch("k", b"x")
    check(first.disposition == "responded_ok", "first ok")
    check(counter.calls == 1, "first call once")
    second = session.dispatch("k", b"x")
    check(second is first, "replay same result")
    check(counter.calls == 1, "replay no second call")
    check(session.status("k") == "found", "status found")

    session2, counter2 = make(response("timeout"))
    unknown = session2.dispatch("k", b"x")
    check(unknown.disposition == "send_uncertain", "timeout uncertain")
    session2.dispatch("k", b"x")
    check(counter2.calls == 1, "unknown not retried")
    check(session2.status("k") == "found", "unknown status found")
    unresolved = session2.reconcile("k", {})
    check(unresolved.disposition == "send_uncertain", "reconcile unresolved")
    check(counter2.calls == 1, "reconcile never executes")
    trusted = session2.reconcile("k", {"trusted_not_sent": True})
    check(trusted.disposition == "known_not_sent", "reconcile trusted not_sent")
    check(counter2.calls == 1, "trusted reconcile no execute")
    check(session2.reconcile("k", {"trusted_not_sent": True}).disposition == "known_not_sent", "reconcile stable")

    session3, counter3 = make(response("error"))
    check(session3.dispatch("k", b"x").disposition == "responded_error", "error mapped")
    check(session3.reconcile("k", {"trusted_not_sent": True}).disposition == "responded_error", "settled keeps outcome")

    # cancel
    cancelled = {"hit": 0}

    def cancel():
        cancelled["hit"] += 1

    session4, counter4 = make(response("timeout"), cancel=cancel)
    session4.dispatch("k", b"x")
    outcome = session4.cancel("k")
    check(outcome == {"accepted": True}, "cancel accepted")
    check(cancelled["hit"] == 1, "cancel callback")
    check(session4.status("k") == "found", "cancelled status found")

    session5, counter5 = make(response("ok"))
    session5.dispatch("k", b"x")
    check(session5.cancel("k") == {"accepted": False, "reason": "already_settled"}, "cancel settled refused")

    # unknown key reconcile / status
    check(session5.status("missing") == "unknown", "missing status")
    check(session5.reconcile("missing", {"trusted_not_sent": True}).disposition == "send_uncertain", "missing reconcile uncertain")

    # cleanup closes session
    session6, _ = make(response(), cleanup=lambda: None)
    check(session6.cleanup() == {"accepted": True}, "cleanup accepted")
    try:
        session6.dispatch("k", b"x")
    except ProcessProtocolError as exc:
        check(exc.reason == "session_closed", "closed session refused")
    else:
        check(False, "closed session refused")

    # binary and empty payloads
    session7, _ = make(response(output=b""))
    check(session7.dispatch("k", b"").value == b"", "empty payload")
    session8, _ = make(response(output=bytes(range(256))))
    check(session8.dispatch("k", b"x").value == bytes(range(256)), "binary payload")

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
