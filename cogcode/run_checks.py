"""Standalone gate runner for the cogcode subproject.

Run from the repository root:

    uv run --project cogcode python cogcode/run_checks.py

Every entry is an independent script; exit 0 means the gate passed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GATES = (
    "tests/unit/test_canonical.py",
    "tests/unit/test_signature.py",
    "tests/unit/test_skeleton.py",
    "tests/unit/test_cognition.py",
    "tests/unit/test_compiler.py",
    "tests/unit/test_snapshot_model.py",
    "tests/unit/test_patch.py",
    "tests/unit/test_verification.py",
    "tests/unit/test_alignment.py",
    "tests/unit/test_cpython_extract.py",
    "tests/unit/test_resolver.py",
    "tests/unit/test_bundle.py",
    "tests/unit/test_context.py",
    "tests/unit/test_context_codemap.py",
    "tests/unit/test_context_cognition.py",
    "tests/integration/test_workspace_gateway.py",
    "tests/integration/test_sitting_duck.py",
    "tests/integration/test_migrations.py",
    "tests/integration/test_idempotency.py",
    "tests/fault/test_revision_immutability.py",
    "tests/integration/test_gnomon.py",
    "tests/integration/test_snapshot_store.py",
    "tests/integration/test_analysis_service.py",
    "tests/integration/test_result_writer.py",
    "tests/integration/test_verification_writer.py",
    "tests/slices/test_slice_g.py",
    "tests/slices/test_slice_b.py",
)


def _run(path: str) -> tuple[str, int, str]:
    completed = subprocess.run(
        [sys.executable, str(ROOT / path)], cwd=str(ROOT),
        capture_output=True, text=True, timeout=900, check=False,
    )
    output = (completed.stdout or "") + (completed.stderr or "")
    tail = "\n".join(output.strip().splitlines()[-6:])
    return path, completed.returncode, tail


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="cogcode gates")
    parser.add_argument("--only", action="append", default=[],
                        help="run only gates whose path contains this text")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args(argv)
    selected = [path for path in GATES
                if not args.only or any(text in path for text in args.only)]
    if args.list:
        for path in selected:
            print(path)
        return 0
    failures = []
    for path in selected:
        _, code, tail = _run(path)
        print(f"[{'ok' if code == 0 else 'FAIL'}] {path}")
        if code != 0:
            failures.append(path)
            print(tail)
    if failures:
        print(f"[failed] cogcode gates; passed={len(selected) - len(failures)}; "
              f"failed={len(failures)}")
        return 1
    print(f"[passed] cogcode gates; total={len(selected)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
