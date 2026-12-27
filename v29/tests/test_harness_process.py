#!/usr/bin/env python3
"""Pure unit gate for v29/runtime/harness_process.py (H4-01 adapter)."""
from __future__ import annotations

import base64
import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.gateway import ExecutionResult  # noqa: E402
from v29.runtime.harness_process import (  # noqa: E402
    PROFILE,
    ProcessProfileError,
    ProcessProfileV1,
    ProcessProtocolError,
    HarnessProcessAdapter,
)

CASES = 0
FAILS = 0


def check(condition: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not condition:
        FAILS += 1
        print(f"FAIL {name}")


def expect_error(kind, fn, name: str) -> None:
    global CASES
    try:
        fn()
    except kind:
        CASES += 1
        return
    except Exception:
        CASES += 1
        print(f"FAIL {name}: wrong exception")
        return
    CASES += 1
    print(f"FAIL {name}: no exception")


DIGEST = "a" * 64


def profile(**over):
    data = dict(
        artifact_path="/opt/art/harness.wasm",
        cwd="/tmp/work",
        argv=("harness", "--once"),
        timeout_ms=1000,
        runtime_digest=DIGEST,
        descriptor_digest=DIGEST,
    )
    data.update(over)
    return ProcessProfileV1(**data)


def frame_response(status="ok", output=b"hello", stderr=b"", exit_code=0):
    return (
        json.dumps(
            {
                "v": 1,
                "status": status,
                "output_b64": base64.b64encode(output).decode("ascii"),
                "stderr_b64": base64.b64encode(stderr).decode("ascii"),
                "exit_code": exit_code,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    )


def adapter(response=None, calls=None, decoder=None, cancel=None, cleanup=None):
    calls = calls if calls is not None else []
    payload = frame_response() if response is None else response

    def invoker(frame, timeout):
        calls.append((frame, timeout))
        return payload

    return HarnessProcessAdapter(profile(), invoker=invoker, output_decoder=decoder, cancel=cancel, cleanup=cleanup), calls


def main() -> int:
    # profile validation
    check(profile().profile == PROFILE, "profile default")
    for bad in ("relative/path", "a/../b", "/a\x00b", ""):
        expect_error(ProcessProfileError, lambda b=bad: profile(artifact_path=b), f"artifact {bad!r}")
    expect_error(ProcessProfileError, lambda: profile(cwd="rel"), "cwd relative")
    expect_error(ProcessProfileError, lambda: profile(timeout_ms=0), "timeout 0")
    expect_error(ProcessProfileError, lambda: profile(timeout_ms=86_400_001), "timeout max")
    expect_error(ProcessProfileError, lambda: profile(runtime_digest="A" * 64), "runtime digest")
    expect_error(ProcessProfileError, lambda: profile(argv=()), "empty argv")
    expect_error(ProcessProfileError, lambda: profile(argv=("a/b",)), "argv0 with separator")
    expect_error(ProcessProfileError, lambda: profile(env={"API_KEY": "x"}), "secret env")
    expect_error(ProcessProfileError, lambda: profile(env={"PGHOST": "x"}), "PG env")
    expect_error(ProcessProfileError, lambda: profile(env={"DEEPSEEK_KEY": "x"}), "deepseek env")
    check(profile(env={"FOO": "bar"}).env == {"FOO": "bar"}, "allowed env")
    check(profile(interpreter_path="/usr/bin/python3").interpreter_path == "/usr/bin/python3", "interpreter abs")

    # frame
    a, calls = adapter()
    frame = a.build_frame(b"\x00\x01")
    check(frame.endswith(b"\n"), "frame LF")
    document = json.loads(frame)
    check(set(document) == {"v", "profile", "descriptor_digest", "input_b64", "timeout_ms"}, "frame closed keys")
    check(document["profile"] == PROFILE, "frame profile")
    check(base64.b64decode(document["input_b64"]) == b"\x00\x01", "frame input")
    check(document["timeout_ms"] == 1000, "frame timeout")
    expect_error(ProcessProtocolError, lambda: a.build_frame("x"), "frame non-bytes")
    expect_error(ProcessProtocolError, lambda: a.build_frame(b"", timeout_ms=0), "frame timeout 0")

    # response parsing
    ok = a.parse_response(frame_response())
    check(ok.status == "ok" and ok.output == b"hello", "parse ok")
    expect_error(ProcessProtocolError, lambda: a.parse_response(b"not json"), "parse json")
    expect_error(ProcessProtocolError, lambda: a.parse_response(b'{"v":1}'), "parse closed keys")
    expect_error(ProcessProtocolError, lambda: a.parse_response(frame_response(status="weird")), "parse status")
    expect_error(ProcessProtocolError, lambda: a.parse_response(b"x" * (64 * 1024 + 1)), "parse size")
    bad_b64 = json.loads(frame_response())
    bad_b64["output_b64"] = "!!!"
    expect_error(ProcessProtocolError, lambda: a.parse_response(json.dumps(bad_b64).encode()), "parse base64")
    truncated = a.parse_response(frame_response(stderr=b"x" * (32 * 1024)))
    check(len(truncated.stderr) == 16 * 1024, "stderr truncate")

    # mapping
    check(a.to_execution_result("k", ok).disposition == "responded_ok", "map ok")
    check(a.to_execution_result("k", a.parse_response(frame_response(status="error"))).disposition == "responded_error", "map error")
    check(a.to_execution_result("k", a.parse_response(frame_response(status="not_started"))).disposition == "known_not_sent", "map not_started")
    timeout = a.to_execution_result("k", a.parse_response(frame_response(status="timeout")))
    check(timeout.disposition == "send_uncertain" and timeout.cleanup == "unknown", "map timeout")
    check(timeout.residual_debt == {"reason": "process_unknown", "status": "timeout"}, "timeout debt")
    crashed = a.to_execution_result("k", a.parse_response(frame_response(status="crashed")))
    check(crashed.disposition == "send_uncertain", "map crashed")

    # decoder failure
    a2, _ = adapter(decoder=lambda key, out: (_ for _ in ()).throw(ValueError("bad")))
    check(a2.send("k", b"x").disposition == "responded_error", "decoder failure")

    # send: exactly one invoker call, no retry
    a3, calls3 = adapter()
    result = a3.send("k", b"x")
    check(result.disposition == "responded_ok" and result.value == b"hello", "send ok")
    check(len(calls3) == 1, "one invoker call")
    a4, calls4 = adapter(response=frame_response(status="timeout"))
    check(a4.send("k", b"x").disposition == "send_uncertain", "send timeout")
    check(len(calls4) == 1, "timeout no retry")
    a5, calls5 = adapter(response=frame_response(status="error"))
    check(a5.send("k", b"x").disposition == "responded_error", "send error")
    check(len(calls5) == 1, "error no retry")

    # invoker exception
    def boom(frame, timeout):
        raise RuntimeError("spawn failed")

    a6 = HarnessProcessAdapter(profile(), invoker=boom)
    res6 = a6.send("k", b"x")
    check(res6.disposition == "send_uncertain", "invoker exception")
    check(res6.residual_debt == {"reason": "process_invoker_exception"}, "invoker debt")

    # cancel/cleanup
    check(a.cancel() == {"accepted": False, "reason": "unsupported"}, "cancel unsupported")
    check(a.cleanup() == {"accepted": False, "reason": "unsupported"}, "cleanup unsupported")
    a7 = HarnessProcessAdapter(profile(), invoker=lambda f, t: frame_response(), cancel=lambda: None, cleanup=lambda: None)
    check(a7.cancel() == {"accepted": True}, "cancel supported")
    check(a7.cleanup() == {"accepted": True}, "cleanup supported")

    # protocol composition
    from v29.runtime.harness_protocol import encode_request

    request = encode_request(
        {
            "v": 1,
            "kind": "dispatch",
            "harness": {"logical_artifact_id": "1" * 8 + "-1111-1111-1111-" + "1" * 12, "build_id": "2" * 8 + "-2222-2222-2222-" + "2" * 12, "abi_version": "pgagent:fiber-core@1.0.0#fiber"},
            "assoc": {"harness_attempt_id": "3" * 8 + "-3333-3333-3333-" + "3" * 12, "effect_id": "4" * 8 + "-4444-4444-4444-" + "4" * 12, "episode_id": "5" * 8 + "-5555-5555-5555-" + "5" * 12, "fiber_id": "6" * 8 + "-6666-6666-6666-" + "6" * 12, "attempt": 1, "fence": 0},
            "call": {"key": "tool", "op": "dispatch", "input": b"x", "budget": {"depth": 1, "fuel": 1, "input_bytes": 1024, "memory_bytes": 1024, "output_bytes": 1024, "table_elements": 1}},
            "expect": {"output_schema_version": 1},
        }
    )
    a8, calls8 = adapter()
    check(a8.send("tool", request).disposition == "responded_ok", "protocol composition")
    check(len(calls8) == 1, "composition one call")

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
