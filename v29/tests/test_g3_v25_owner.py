#!/usr/bin/env python3
"""V29 G3-S4 gate: the vendored V25 owner crate keeps E3's evidence, and the E4A
neutral fixture is carried forward byte-identically for later seam requalification."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "v29/exec/native/v25-owner"
FIXTURE = ROOT / "v29/exec/conformance/v24_neutral_vectors.json"
SOURCE_FIXTURE = ROOT / "v25/seam-v24/fixtures/v24_neutral_vectors.json"
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _env() -> dict[str, str]:
    environment = dict(os.environ)
    environment["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + environment.get("PATH", "")
    return environment


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    global CASES
    CASES = 0

    manifest = (CRATE / "Cargo.toml").read_text()
    check('v25-core = { path = "../v25-core" }' in manifest, "the owner crate points at the vendored core")
    check('v25-process = { path = "../v25-process" }' in manifest,
          "the owner crate points at the vendored process crate")
    check("../core" not in manifest and "../process" not in manifest,
          "the reference path dependencies are gone")

    tests = subprocess.run(["cargo", "test", "--offline", "--locked"], cwd=CRATE,
                           capture_output=True, text=True, env=_env(), timeout=1800)
    check(tests.returncode == 0, f"owner tests pass: {tests.stderr.strip()[:200]}")
    total = sum(int(match.group(1)) for match in
                re.finditer(r"test result: ok\. (\d+) passed", tests.stdout))
    check(total == 36, f"36 owner tests across the crate's suites, saw {total}")
    check("FAILED" not in tests.stdout, "no owner test failed")

    # The E4A neutral fixture is carried forward unchanged; requalification is S8's job.
    check(FIXTURE.is_file(), "the E4A neutral fixture is vendored")
    check(_sha(FIXTURE) == _sha(SOURCE_FIXTURE),
          "the fixture is byte-identical to the reference source")
    vectors = json.loads(FIXTURE.read_text())
    check(isinstance(vectors, list) and len(vectors) == 10,
          f"the fixture carries 10 neutral vectors, saw {len(vectors) if isinstance(vectors, list) else '?'}")

    # Generated tree: a manual edit is a build error.
    compose = subprocess.run([str(ROOT / ".venv/bin/python"), "tools/compose_v25_exec.py", "--check"],
                             cwd=ROOT, capture_output=True, text=True, timeout=600)
    check(compose.returncode == 0, f"compose --check passes: {compose.stderr.strip()[:200]}")
    check("v25/owner" in compose.stdout, "the check covers the owner package")

    # No owner module reached for a database, the network, or a fake ledger on a
    # production path.
    imports = [line.strip() for path in (CRATE / "src").rglob("*.rs")
               for line in path.read_text().splitlines() if line.strip().startswith("use ")]
    for forbidden in ("psycopg", "sqlx", "postgres", "reqwest", "hyper"):
        check(not any(forbidden in line.lower() for line in imports),
              f"no owner module imports {forbidden}")

    print(f"[passed] v29 g3 v25 owner; cases={CASES}; stage=G3-S4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
