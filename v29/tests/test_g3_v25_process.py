#!/usr/bin/env python3
"""V29 G3-S3 gate: the vendored V25 process crate keeps E2's evidence.

Two things must stay true: the reference suite still passes inside the vendored tree,
and the E2 vector file is *generated*, never hand-edited — so the builder is re-run in
a throwaway working directory and its bytes are compared with the vendored copy.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "v29/exec/native/v25-process"
VENDORED_VECTORS = CRATE / "vectors/e2_vectors.json"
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


def _passed(output: str) -> int:
    return sum(int(match.group(1)) for match in
               re.finditer(r"test result: ok\. (\d+) passed", output))


def main() -> int:
    global CASES
    CASES = 0

    manifest = (CRATE / "Cargo.toml").read_text()
    check('path = "../v25-core"' in manifest, "the crate points at the vendored core")
    check("../core" not in manifest, "the reference path dependency is gone")
    check(VENDORED_VECTORS.is_file(), "the E2 vector file is vendored")

    before = _sha(VENDORED_VECTORS)

    # 1. The reference suite passes unchanged.
    tests = subprocess.run(["cargo", "test", "--offline", "--locked"], cwd=CRATE,
                           capture_output=True, text=True, env=_env(), timeout=1800)
    check(tests.returncode == 0, f"process tests pass: {tests.stderr.strip()[:200]}")
    check(_passed(tests.stdout) == 68, f"68 process tests, saw {_passed(tests.stdout)}")

    # 2. The vector builder is deterministic and writes only into a throwaway cwd.
    with tempfile.TemporaryDirectory(prefix="g3-e2-vectors-") as workspace:
        result = subprocess.run(
            ["cargo", "run", "--quiet", "--offline", "--locked",
             "--manifest-path", str(CRATE / "Cargo.toml"), "--bin", "v25_process_build_vectors"],
            cwd=workspace, capture_output=True, text=True, env=_env(), timeout=1800,
        )
        check(result.returncode == 0, f"the vector builder runs: {result.stderr.strip()[:200]}")
        produced = Path(workspace) / "v25/process/vectors/e2_vectors.json"
        check(produced.is_file(), "the builder wrote its vector file into the throwaway cwd")
        check(_sha(produced) == before,
              "the rebuilt vectors are byte-identical to the vendored file")
        remaining = sorted(str(path.relative_to(workspace)) for path in Path(workspace).rglob("*")
                           if path.is_file())
        check(remaining == ["v25/process/vectors/e2_vectors.json"],
              f"the builder wrote nothing else, saw {remaining[:3]}")

    # 3. The checked-in vector file was not touched by the run.
    check(_sha(VENDORED_VECTORS) == before, "the vendored E2 vector file is unchanged")

    # 4. The vendored tree is generated, so a manual edit is a build error.
    compose = subprocess.run([str(ROOT / ".venv/bin/python"), "tools/compose_v25_exec.py", "--check"],
                             cwd=ROOT, capture_output=True, text=True, timeout=600)
    check(compose.returncode == 0, f"compose --check passes: {compose.stderr.strip()[:200]}")

    # 5. No process module reached for a database or the network.
    imports = [line.strip() for path in (CRATE / "src").rglob("*.rs")
               for line in path.read_text().splitlines() if line.strip().startswith("use ")]
    for forbidden in ("psycopg", "sqlx", "postgres", "reqwest", "hyper"):
        check(not any(forbidden in line.lower() for line in imports),
              f"no process module imports {forbidden}")

    print(f"[passed] v29 g3 v25 process; cases={CASES}; stage=G3-S3")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
