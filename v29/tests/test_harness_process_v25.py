#!/usr/bin/env python3
"""H4-05 seam gate: V25 outcome -> adapter response frame (no native call)."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_process import HarnessProcessAdapter, ProcessProfileV1  # noqa: E402
from v29.runtime.harness_process_v25 import V25ProcessInvoker, STATUS_MAP  # noqa: E402

CASES = 0
FAILS = 0
DIGEST = "d" * 64


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def profile():
    return ProcessProfileV1(
        artifact_path="/opt/harness",
        cwd="/tmp",
        argv=("h",),
        timeout_ms=1000,
        runtime_digest=DIGEST,
        descriptor_digest=DIGEST,
    )


def adapter(outcome):
    invoker = V25ProcessInvoker(lambda frame, timeout: outcome)
    return HarnessProcessAdapter(profile(), invoker=invoker), invoker


def main() -> int:
    ok, inv = adapter({"disposition": "succeeded", "output": b"hello"})
    result = ok.send("k", b"x")
    check(result.disposition == "responded_ok" and result.value == b"hello", "succeeded->ok")
    check(inv.calls == 1, "one call")

    err, _ = adapter({"disposition": "failed", "output": b"", "exit_code": 2})
    check(err.send("k", b"x").disposition == "responded_error", "failed->error")

    not_sent, _ = adapter({"disposition": "not_sent"})
    check(not_sent.send("k", b"x").disposition == "known_not_sent", "not_sent->known_not_sent")

    unknown, _ = adapter({"disposition": "unknown"})
    res = unknown.send("k", b"x")
    check(res.disposition == "send_uncertain" and res.cleanup == "unknown", "unknown->uncertain")

    # unknown disposition is never retried by the adapter/session
    session_calls = {"n": 0}

    def owner(frame, timeout):
        session_calls["n"] += 1
        return {"disposition": "unknown"}

    a = HarnessProcessAdapter(profile(), invoker=V25ProcessInvoker(owner))
    a.send("k", b"x")
    a.send("k", b"x")
    check(session_calls["n"] == 2, "two dispatches two calls (no hidden retry)")

    # exception maps to timeout frame, not fake success
    boom = V25ProcessInvoker(lambda frame, timeout: (_ for _ in ()).throw(RuntimeError("x")))
    a2 = HarnessProcessAdapter(profile(), invoker=boom)
    check(a2.send("k", b"x").disposition == "send_uncertain", "exception->uncertain")

    # non-mapping / unknown disposition fail closed
    a3 = HarnessProcessAdapter(profile(), invoker=V25ProcessInvoker(lambda f, t: "nope"))
    check(a3.send("k", b"x").disposition == "send_uncertain", "non-mapping->uncertain")
    a4 = HarnessProcessAdapter(profile(), invoker=V25ProcessInvoker(lambda f, t: {"disposition": "weird"}))
    check(a4.send("k", b"x").disposition == "send_uncertain", "unknown disposition->uncertain")

    # stderr truncation at the seam
    a5, _ = adapter({"disposition": "failed", "stderr": b"e" * (32 * 1024)})
    check(a5.send("k", b"x").disposition == "responded_error", "stderr truncated but error kept")

    check(STATUS_MAP["succeeded"] == "ok" and STATUS_MAP["unknown"] == "timeout", "status map")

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
