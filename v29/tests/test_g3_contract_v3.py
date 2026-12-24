#!/usr/bin/env python3
"""Active G3 v3 contract gate, including D-G2-17 lineage and live pins."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.g3_contract_v3 import (  # noqa: E402
    AMENDMENT_PATH,
    CHANGED_PINS,
    CONTRACT_PATH,
    V1_PATH,
    V2_PATH,
    ContractValidationError,
    validate,
)

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_failure(label: str, mutate) -> None:
    with tempfile.TemporaryDirectory(prefix="v29-g3-contract-v3-test-") as temporary:
        root = Path(temporary)
        relatives = [CONTRACT_PATH, V1_PATH, V2_PATH, AMENDMENT_PATH]
        relatives += [row["path"] for row in json.loads((ROOT / CONTRACT_PATH).read_text())["forbidden_edits"]]
        for relative in relatives:
            destination = root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, destination)
        mutate(root)
        try:
            validate(root)
        except ContractValidationError:
            check(True, label)
        else:
            check(False, f"{label}: invalid fixture accepted")


def mutate_contract(root: Path, mutation) -> None:
    path = root / CONTRACT_PATH
    document = json.loads(path.read_text())
    mutation(document)
    path.write_text(json.dumps(document, sort_keys=True, indent=1) + "\n")


def main() -> int:
    check(validate(ROOT) > 20, "positive active validation")
    expect_failure("inherited policy drift rejected", lambda root: mutate_contract(
        root, lambda doc: doc["closeout_write_policy"].__setitem__("permitted_edits_rule", "relaxed")))
    expect_failure("bad v2 lineage rejected", lambda root: mutate_contract(
        root, lambda doc: doc["successor_lineage"].__setitem__("supersedes_sha256", "0" * 64)))
    expect_failure("dropped historical pin rejected", lambda root: mutate_contract(
        root, lambda doc: doc["d_g2_17_amendment"]["predecessor_forbidden_pins"].pop(CHANGED_PINS[0])))

    def bad_live_pin(root: Path) -> None:
        path = root / CHANGED_PINS[0]
        path.write_bytes(path.read_bytes() + b"\n")

    expect_failure("live schema digest drift rejected", bad_live_pin)
    print(f"[passed] v29 g3 contract v3 D-G2-17 successor; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
