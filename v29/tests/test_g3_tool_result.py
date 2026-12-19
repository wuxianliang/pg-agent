#!/usr/bin/env python3
"""V29 G3-S7 gate (3/4): a tool result is produced once, promoted once, recoverable."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec.evidence import EvidenceStore  # noqa: E402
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

    buffer = ToolResultBuffer()

    # 1. A promoted result is visible and recoverable.
    buffer.buffer("exec-1", 1, b"payload-1")
    check(buffer.recover("exec-1", 1) == b"payload-1", "a buffered result is recoverable")
    check(buffer.promote("exec-1", 1) == "promoted", "the first promotion succeeds")
    check(buffer.recover("exec-1", 1) == b"payload-1", "a promoted result is still recoverable")

    # 2. A second promotion is refused: a result becomes visible exactly once.
    check(buffer.promote("exec-1", 1) == "already_promoted", "the second promotion is refused")

    # 3. Buffering the same key twice keeps the first payload.
    buffer.buffer("exec-2", 1, b"first")
    buffer.buffer("exec-2", 1, b"second")
    check(buffer.recover("exec-2", 1) == b"first", "re-buffering keeps the first payload")

    # 4. Promoting an unbuffered key is not a promotion.
    check(buffer.promote("exec-3", 1) == "buffered", "an unknown key cannot be promoted")

    # 5. Promotion through the evidence store is durable and ordered.
    with tempfile.TemporaryDirectory(prefix="g3-result-") as base:
        with EvidenceStore(os.path.join(base, "ev")) as store:
            outcome = buffer.promote_to_evidence(store, "exec-2", 1)
            check(outcome == "promoted", "promotion through evidence succeeds")
            check(Path(base, "ev", "exec-2_1").read_bytes() == b"first",
                  "the promoted payload is on disk")
            again = buffer.promote_to_evidence(store, "exec-2", 1)
            check(again == "already_promoted", "a second durable promotion is refused")

    # 6. Attempts are distinct keys: two attempts of one execution do not collide.
    buffer.buffer("exec-4", 1, b"attempt-1")
    buffer.buffer("exec-4", 2, b"attempt-2")
    check(buffer.recover("exec-4", 1) == b"attempt-1", "attempt 1 keeps its payload")
    check(buffer.recover("exec-4", 2) == b"attempt-2", "attempt 2 keeps its payload")

    print(f"[passed] v29 g3 tool result; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
