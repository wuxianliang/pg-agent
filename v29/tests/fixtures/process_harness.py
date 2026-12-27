#!/usr/bin/env python3
"""Minimal H4-02 process harness fixture.

Reads exactly one strict JSON frame line from stdin and writes one response
frame line to stdout.  Modes:
  ok | error | timeout | crash | badframe | big | stderr
"""
from __future__ import annotations

import base64
import json
import sys
import time


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else "ok"
    line = sys.stdin.buffer.readline()
    try:
        frame = json.loads(line.decode("utf-8"))
    except Exception:
        print("bad frame", file=sys.stderr)
        return 2
    if set(frame) != {"v", "profile", "descriptor_digest", "input_b64", "timeout_ms"}:
        print("bad frame keys", file=sys.stderr)
        return 2
    payload = base64.b64decode(frame["input_b64"])
    if mode == "timeout":
        time.sleep(float(frame.get("timeout_ms", 1000)) / 1000.0 + 5)
        return 0
    if mode == "crash":
        return 3
    if mode == "badframe":
        sys.stdout.write("not-json\n")
        sys.stdout.flush()
        return 0
    output = payload
    stderr = b""
    status = "ok"
    exit_code = 0
    if mode == "error":
        status = "error"
        exit_code = 1
        stderr = b"fixture error"
    elif mode == "big":
        output = b"x" * (70 * 1024)
    elif mode == "stderr":
        stderr = b"y" * (32 * 1024)
    response = {
        "v": 1,
        "status": status,
        "output_b64": base64.b64encode(output).decode("ascii"),
        "stderr_b64": base64.b64encode(stderr).decode("ascii"),
        "exit_code": exit_code,
    }
    sys.stdout.write(json.dumps(response, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
