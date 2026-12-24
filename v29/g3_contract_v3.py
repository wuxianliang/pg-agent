"""Fail-closed active contract validator for the D-G2-17 G3 successor."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

CONTRACT_PATH = Path("v29/exec/g3_contract_v3.json")
V1_PATH = Path("v29/exec/g3_contract_v1.json")
V2_PATH = Path("v29/exec/g3_contract_v2.json")
AMENDMENT_PATH = Path("docs/reviews/v29-g3-d-g2-17-contract-amendment-2026-12-24.md")
CHANGED_PINS = ("v29/cordis/schema_v2.sql", "v29/cordis/guarded_ddl_manifest.json")


class ContractValidationError(ValueError):
    pass


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(root: str | Path) -> int:
    root = Path(root)
    checks = 0

    def require(condition: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            raise ContractValidationError(label)

    for relative in (CONTRACT_PATH, V1_PATH, V2_PATH, AMENDMENT_PATH):
        require((root / relative).is_file(), f"missing {relative}")
    contract = _load(root / CONTRACT_PATH)
    v1 = _load(root / V1_PATH)
    v2 = _load(root / V2_PATH)
    require(contract.get("schema") == "v29-g3-contract-v3", "active contract schema")
    lineage = contract.get("successor_lineage")
    amendment = contract.get("d_g2_17_amendment")
    require(type(lineage) is dict and type(amendment) is dict, "v3 lineage and amendment are objects")
    require(lineage.get("supersedes_path") == str(V2_PATH), "v3 supersedes v2 path")
    require(lineage.get("supersedes_schema") == "v29-g3-contract-v2", "v3 supersedes v2 schema")
    require(lineage.get("supersedes_sha256") == _sha(root / V2_PATH), "v2 predecessor digest mismatch")
    require(lineage.get("v1_sha256") == _sha(root / V1_PATH), "v1 predecessor digest mismatch")
    require(lineage.get("v1_byte_preserved") is True and lineage.get("v2_byte_preserved") is True,
            "historical contract byte preservation not declared")
    require(amendment.get("record_path") == str(AMENDMENT_PATH), "amendment record path")

    # Exact inheritance: v3 is v2 plus the schema id, live pin refresh, lineage,
    # amendment record, and the three S0 contract gates.  No silent policy drift.
    inherited = json.loads(json.dumps(v2))
    inherited["schema"] = "v29-g3-contract-v3"
    for row in inherited["forbidden_edits"]:
        if row["path"] in CHANGED_PINS:
            row["sha256"] = next(item["sha256"] for item in contract["forbidden_edits"]
                                 if item["path"] == row["path"])
    inherited["successor_lineage"] = lineage
    inherited["d_g2_17_amendment"] = amendment
    inherited["gate_sequence"][0]["gates"] = [
        "v29/tests/test_g3_contract.py",
        "v29/tests/test_g3_contract_v2.py",
        "v29/tests/test_g3_contract_v3.py",
    ]
    require(contract == inherited, "v3 changes an inherited v2 field outside the D-G2-17 amendment")

    forbidden = contract["forbidden_edits"]
    require([row["path"] for row in forbidden] == [row["path"] for row in v2["forbidden_edits"]],
            "forbidden-edit path inventory/order changed")
    for row in forbidden:
        require(re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) is not None, "pin digest shape")
        require(_sha(root / row["path"]) == row["sha256"], f"live forbidden-edit digest mismatch: {row['path']}")
    historical = {row["path"]: row["sha256"] for doc in (v1, v2) for row in doc["forbidden_edits"]}
    require(amendment.get("predecessor_forbidden_pins") == {path: historical[path] for path in CHANGED_PINS},
            "historical D-G2-17 pins differ from preserved contracts")
    require(amendment.get("current_forbidden_pins") == {row["path"]: row["sha256"] for row in forbidden
                                                        if row["path"] in CHANGED_PINS},
            "amendment current pins differ from active contract")
    constraints = amendment.get("constraints")
    require(constraints == {
        "no_new_migration_table_grant_or_rls": True,
        "legacy_profiles_and_version_6_hole_preserved": True,
        "generated_sql_only_via_repository_composer": True,
        "check_function_bodies_override_forbidden": True,
        "m2_untracked_files_untouched": True,
        "no_real_provider_or_network": True,
        "historical_contracts_byte_preserved": True,
    }, "D-G2-17 hard constraints changed")
    schema = (root / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    require("check_function_bodies" not in schema, "generated schema overrides function body checking")
    require("par.id" not in schema, "generated schema retains stale par.id")
    require("rq.effect_id=par.effect_id" in schema, "generated ensure projection lacks par.effect_id")
    return checks
