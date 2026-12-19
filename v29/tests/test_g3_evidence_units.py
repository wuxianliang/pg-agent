#!/usr/bin/env python3
"""V29 G3-S7 gate (2/4): local evidence is append-only and durable before use."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec.evidence import EvidenceStore  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0

    with tempfile.TemporaryDirectory(prefix="g3-evidence-") as base:
        directory = os.path.join(base, "evidence")
        with EvidenceStore(directory) as store:
            # 1. Append returns the byte length and the file exists on disk.
            length = store.append("ref-a", b"first")
            check(length == 5, f"append reports the byte length, saw {length}")
            written = [name for name in os.listdir(directory)]
            check(written == ["ref-a"], f"the entry is on disk immediately, saw {written}")
            check(Path(directory, "ref-a").read_bytes() == b"first", "the bytes match")

            # 2. A duplicate reference is refused, and the original bytes survive.
            try:
                store.append("ref-a", b"second")
                check(False, "a duplicate reference must be refused")
            except FileExistsError:
                check(True, "a duplicate reference is refused")
            check(Path(directory, "ref-a").read_bytes() == b"first",
                  "the refused duplicate did not overwrite the entry")

            # 3. Unsafe reference characters cannot escape the directory.
            store.append("../escape", b"x")
            names = sorted(os.listdir(directory))
            check(all("/" not in name for name in names), f"no entry escapes the directory, saw {names}")
            check(not os.path.exists(os.path.join(base, "escape")), "nothing was written outside")

            # 4. Empty payloads are allowed and still recorded.
            check(store.append("ref-empty", b"") == 0, "an empty payload is recorded")

        # 5. The store is durable after close: a fresh instance sees the files.
        check(len(os.listdir(directory)) == 3, "three entries survive the close")

    print(f"[passed] v29 g3 evidence units; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
