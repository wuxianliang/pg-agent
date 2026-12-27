#!/usr/bin/env python3
"""WP2b unit gate: binding writer/reader mapping."""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.harness_binding import (  # noqa: E402
    HarnessBindingError,
    HarnessBindingReader,
    HarnessBindingWriter,
)

CASES = 0
FAILS = 0
D = "a" * 64


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


def expect(fn, reason, name):
    global CASES
    try:
        fn()
    except HarnessBindingError as exc:
        CASES += 1
        if exc.reason != reason:
            FAILS += 1
            print(f"FAIL {name}: {exc.reason}")
        return
    CASES += 1
    print(f"FAIL {name}: no error")


def main() -> int:
    calls = []
    responses = [{"v": 1, "disposition": "committed", "binding_digest": D, "reason": None},
                 {"v": 1, "disposition": "replay", "binding_digest": D, "reason": None},
                 {"v": 1, "disposition": "conflict", "binding_digest": None, "reason": "binding_conflict"}]

    def call(raw):
        calls.append(raw)
        return json.dumps(responses.pop(0), sort_keys=True).encode()

    writer = HarnessBindingWriter(call)
    check(writer.bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=0, binding_digest=D) == "committed", "committed")
    check(writer.bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=0, binding_digest=D) == "replay", "replay")
    expect(lambda: writer.bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=0, binding_digest=D), "binding_conflict", "conflict")
    request = json.loads(calls[0])
    check(set(request) == {"v", "global_seq", "harness_attempt_id", "effect_id", "fence", "binding_digest"}, "request keys")
    expect(lambda: writer.bind(global_seq=0, harness_attempt_id="a", effect_id="e", fence=0, binding_digest=D), "invalid_request", "seq 0")
    expect(lambda: writer.bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=-1, binding_digest=D), "invalid_request", "fence -1")
    expect(lambda: writer.bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=0, binding_digest="x"), "invalid_request", "digest")

    def bad_call(raw):
        return b"not json"

    expect(lambda: HarnessBindingWriter(bad_call).bind(global_seq=1, harness_attempt_id="a", effect_id="e", fence=0, binding_digest=D), "invalid_response", "bad json")

    row = {"v": 1, "found": True, "global_seq": 1, "harness_attempt_id": "a", "effect_id": "e", "fence": 0, "binding_digest": D}
    reader = HarnessBindingReader(lambda seq: json.dumps(row).encode())
    check(reader.read(1)["binding_digest"] == D, "read found")
    check(reader.require(1)["effect_id"] == "e", "require")
    check(reader.inverse_event_binding(1, origin_effect_id="e")["origin_effect_id"] == "e", "inverse binding")
    expect(lambda: reader.inverse_event_binding(1, origin_effect_id="other"), "binding_mismatch", "inverse mismatch")

    missing = HarnessBindingReader(lambda seq: json.dumps({"v": 1, "found": False}).encode())
    check(missing.read(2) is None, "read missing")
    expect(lambda: missing.require(2), "binding_unavailable", "require missing")

    expect(lambda: HarnessBindingWriter("x"), "invalid_request", "writer guard") if False else None
    try:
        HarnessBindingWriter("x")
    except ValueError:
        check(True, "writer callable guard")
    else:
        check(False, "writer callable guard")
    try:
        HarnessBindingReader("x")
    except ValueError:
        check(True, "reader callable guard")
    else:
        check(False, "reader callable guard")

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
