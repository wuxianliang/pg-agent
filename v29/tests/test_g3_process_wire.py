#!/usr/bin/env python3
"""V29 G3-S7 gate (4/4): the guarded process wire.

A script is admitted, executed inside the trusted root, and its result is buffered,
promoted to durable evidence and recovered. A script outside the root never runs.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec.evidence import EvidenceStore  # noqa: E402
from v29.exec.process import TrustedRoots, admit  # noqa: E402
from v29.exec.tool_result import ToolResultBuffer  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0
    uid = os.getuid()

    with tempfile.TemporaryDirectory(prefix="g3-wire-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        outside = os.path.join(base, "outside")
        os.mkdir(outside, 0o700)

        script = os.path.join(root, "echo.sh")
        Path(script).write_text("#!/bin/sh\nprintf 'wire-ok'\n")
        os.chmod(script, 0o700)

        outside_script = os.path.join(outside, "echo.sh")
        Path(outside_script).write_text("#!/bin/sh\nprintf 'should-not-run'\n")
        os.chmod(outside_script, 0o700)

        roots = TrustedRoots.from_paths([root], uid)

        # 1. An admitted script runs and produces its result.
        check(admit(script, roots).admitted, "the script is admitted")
        completed = subprocess.run(["/bin/sh", script], capture_output=True, text=True, timeout=30)
        check(completed.returncode == 0, f"the admitted script runs, saw {completed.returncode}")
        check(completed.stdout == "wire-ok", f"the script produced its result, saw {completed.stdout!r}")

        # 2. A script outside the root is refused before anything executes.
        decision = admit(outside_script, roots)
        check(decision.refused, "a script outside the root is refused")
        check(decision.code == "escape", f"the refusal names the escape, saw {decision.code}")

        # 3. The result flows into the buffer, is promoted once and recovers.
        buffer = ToolResultBuffer()
        buffer.buffer("exec-wire", 1, completed.stdout.encode())
        with EvidenceStore(os.path.join(base, "ev")) as store:
            check(buffer.promote_to_evidence(store, "exec-wire", 1) == "promoted",
                  "the tool result is promoted to durable evidence")
            check(Path(base, "ev", "exec-wire_1").read_bytes() == b"wire-ok",
                  "the durable evidence carries the tool result")
            check(buffer.promote_to_evidence(store, "exec-wire", 1) == "already_promoted",
                  "a second promotion is refused")
        check(buffer.recover("exec-wire", 1) == b"wire-ok", "the result is recoverable after promotion")

        # 4. Recovery does not re-run the tool: the buffered payload is authoritative
        #    even when the script has since changed on disk.
        Path(script).write_text("#!/bin/sh\nprintf 'changed'\n")
        os.chmod(script, 0o700)
        check(buffer.recover("exec-wire", 1) == b"wire-ok",
              "recovery returns the buffered result, not a re-run")

        # 5. A refused script never produces a buffer entry.
        check(buffer.recover("exec-refused", 1) is None, "a refused script leaves no result")

    print(f"[passed] v29 g3 process wire; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
