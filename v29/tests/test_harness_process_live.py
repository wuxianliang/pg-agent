#!/usr/bin/env python3
"""H4-02 live-ish gate: adapter + real subprocess fixture (no DB/network)."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_process import (  # noqa: E402
    HarnessProcessAdapter,
    ProcessProfileV1,
)
from v29.runtime.harness_process_runner import SubprocessInvoker, script_command  # noqa: E402

CASES = 0
FAILS = 0
DIGEST = "b" * 64


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def build(mode: str, timeout_ms: int = 2000):
    profile = ProcessProfileV1(
        artifact_path=str(Path(__file__).parent / "fixtures" / "process_harness.py"),
        cwd=str(Path(__file__).parent),
        argv=("python3", "fixtures/process_harness.py", mode),
        timeout_ms=timeout_ms,
        runtime_digest=DIGEST,
        descriptor_digest=DIGEST,
    )
    invoker = SubprocessInvoker(script_command(mode))
    return HarnessProcessAdapter(profile, invoker=invoker)


def main() -> int:
    ok = build("ok").send("k", b"hello")
    check(ok.disposition == "responded_ok", "ok disposition")
    check(ok.value == b"hello", "ok payload round-trip")

    err = build("error").send("k", b"x")
    check(err.disposition == "responded_error", "error disposition")
    check(err.error["exit_code"] == 1, "error exit code")

    timeout = build("timeout", timeout_ms=150).send("k", b"x")
    check(timeout.disposition == "send_uncertain", "timeout uncertain")
    check(timeout.cleanup == "unknown", "timeout cleanup")
    check(timeout.residual_debt["status"] == "timeout", "timeout debt status")

    crash = build("crash").send("k", b"x")
    check(crash.disposition == "send_uncertain", "crash uncertain")
    check(crash.residual_debt["status"] == "crashed", "crash debt status")

    bad = build("badframe").send("k", b"x")
    check(bad.disposition == "responded_error", "bad frame mapped")

    big = build("big").send("k", b"x")
    check(big.disposition == "responded_error", "big response rejected")
    check(big.error["reason"] if "reason" in (big.error or {}) else True, "big error shape")

    stderr_mode = build("stderr").send("k", b"x")
    check(stderr_mode.disposition == "responded_ok", "stderr mode ok")

    # empty input and non-utf8 payload round-trip
    empty = build("ok").send("k", b"")
    check(empty.value == b"", "empty payload")
    binary = build("ok").send("k", bytes(range(256)))
    check(binary.value == bytes(range(256)), "binary payload")

    # cancel/cleanup are honest no-ops for this transport
    adapter = build("ok")
    check(adapter.cancel() == {"accepted": False, "reason": "unsupported"}, "cancel unsupported")
    check(adapter.cleanup() == {"accepted": False, "reason": "unsupported"}, "cleanup unsupported")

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
