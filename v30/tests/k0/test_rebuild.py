#!/usr/bin/env python3
"""K0.7 first-slice negative admissions and OS guard; never asserts full K0.7."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "v30/contracts/tools/rebuild.py"
spec = importlib.util.spec_from_file_location("k07_rebuild", TOOL)
assert spec and spec.loader
cold = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cold)


def expect(code, fn):
    try:
        fn()
    except cold.Refusal as e:
        assert str(e) == code, (str(e), code)
    else:
        raise AssertionError(f"missing refusal {code}")


def stage_candidate(root, names):
    root.mkdir()
    for name in names:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, p)


def main():
    os.umask(0o077)
    _, names = cold.contract_inputs(ROOT)
    parent = Path(tempfile.mkdtemp(prefix="k07-slice-test-", dir=ROOT / "prompt-exports/v30-k0")).resolve()
    absent, corrupted, bad_lock = (parent / n for n in ("without-reference", "mutated-golden", "missing-lock"))
    for x in (absent, corrupted):
        stage_candidate(x, names)
    stage_candidate(bad_lock, [n for n in names if n != "v30/contracts/build/vigoo.lock"])
    doc = absent / "v30/contracts/manifest.toml"
    before, sep, _ = doc.read_bytes().partition(b"\n[extensions.k0_6_extension]\n")
    assert sep
    # Each fork is a newly created disposable synthetic admission candidate.
    doc.write_bytes(before)
    expect("CONTRACT_EXTENSION_SET", lambda: cold.contract_inputs(absent))
    p = corrupted / "v30/contracts/golden/frames/empty.hex"
    raw = p.read_bytes(); p.write_bytes((b"0" if raw[:1]!=b"0" else b"1") + raw[1:])
    expect("FRAME_GOLDEN_DRIFT", lambda: cold.contract_inputs(corrupted))
    expect("INPUT_MISSING_OR_LINK", lambda: cold.contract_inputs(bad_lock))
    clean = cold.fresh_root(parent, "isolated")
    (clean / "home/warm-marker").write_bytes(b"retained warm-candidate marker")
    expect("ROUND_NOT_FRESH", lambda: cold.fresh_root(parent, "isolated"))
    assert (clean / "home/warm-marker").read_bytes() == b"retained warm-candidate marker"
    expect("PATH_INVALID", lambda: cold.fresh_root(parent, "../unexpected"))
    candidate = cold.fresh_root(parent, "witness")
    _, proof = cold.attest(candidate)
    print(json.dumps({"schema":"v30-k0-7-admission-test-v1", "status":"pass", "full_k0_7_pass":False,
                      "coverage":{"dropped_extension":"CONTRACT_EXTENSION_SET","modified_golden":"FRAME_GOLDEN_DRIFT",
                                  "missing_lock":"INPUT_MISSING_OR_LINK","warm_root":"ROUND_NOT_FRESH","escape":"PATH_INVALID"},
                      "network":proof,"tool_sha256":hashlib.sha256(TOOL.read_bytes()).hexdigest()},sort_keys=True))


if __name__ == "__main__":
    main()
