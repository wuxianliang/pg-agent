#!/usr/bin/env python3
"""Differential proof: frozen core resolver vs independent host resolver.

Runs every G5 corpus component through both binaries in `surface` and
`admit-core` modes. Missing inputs or binaries are hard failures, never skips.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE_WIT = ROOT / "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
CORPUS = ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus/components"
CORE_BINARY = Path(os.environ.get(
    "V29_G5_RESOLVER",
    str(ROOT / "v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver"),
))
HOST_BINARY = Path(os.environ.get(
    "V29_G7_HOST_RESOLVER",
    str(ROOT / "v29/.scratch/g7-1/host-resolver/pgagent_wasm_resolver"),
))


def invoke(binary: Path, component: Path, mode: str) -> subprocess.CompletedProcess:
    command = [str(binary), "resolve", "--mode", mode, "--input", str(component),
               "--expected-wit", str(CORE_WIT)]
    if mode == "admit-core":
        command += ["--profile", "v29-wasm-admission-profile-v1"]
    return subprocess.run(command, capture_output=True, timeout=30, check=False)


def main() -> int:
    components = sorted(CORPUS.glob("*.wasm"))
    if len(components) != 145:
        print(f"[failed] v29 g7 core host differential; corpus_count={len(components)} expected=145", file=sys.stderr)
        return 1
    for binary in (CORE_BINARY, HOST_BINARY):
        if not binary.is_file():
            print(f"[failed] v29 g7 core host differential; missing_binary={binary}", file=sys.stderr)
            return 1
    comparisons = 0
    mismatches = []
    for component in components:
        for mode in ("surface", "admit-core"):
            core = invoke(CORE_BINARY, component, mode)
            host = invoke(HOST_BINARY, component, mode)
            comparisons += 1
            left = (core.returncode, core.stdout)
            right = (host.returncode, host.stdout)
            if left != right:
                mismatches.append((component.name, mode, left, right))
    if mismatches:
        for name, mode, left, right in mismatches[:10]:
            print(f"mismatch component={name} mode={mode} core={left!r} host={right!r}", file=sys.stderr)
        print(f"[failed] v29 g7 core host differential; comparisons={comparisons} mismatches={len(mismatches)}", file=sys.stderr)
        return 1
    print(f"[passed] v29 g7 core host differential; components=145; comparisons={comparisons}; mismatches=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
