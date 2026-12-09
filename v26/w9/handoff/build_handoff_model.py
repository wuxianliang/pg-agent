#!/usr/bin/env python3
"""Build canonical W9 Lane C handoff/index/decision/next-step schemas and models."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "debt"))

from debtlib import load_json, load_lane_a, sha256_file, write_json  # noqa: E402
from handofflib import (  # noqa: E402
    AUTHORIZATION_BOUNDARY,
    decision_materialization_model,
    decision_schema,
    handoff_schema,
    index_handoff_model,
    index_schema,
    next_step_schema,
    next_steps_source_model,
    verdict_materialization_input_schema,
)


def pin_ref(pin_by_path: dict[str, dict[str, Any]], path: str, role: str, evidence_class: str = "F_context") -> dict[str, Any]:
    pin = pin_by_path.get(path)
    if pin is None:
        raise KeyError(f"required Lane A pin absent for {path}")
    return {
        "ref_type": "artifact",
        "path": path,
        "sha256": pin.get("sha256"),
        "bytes": pin.get("bytes"),
        "availability": pin.get("availability"),
        "protected_input": pin.get("protected_input"),
        "lane_a_evidence_class_hint": pin.get("evidence_class_hint"),
        "evidence_class": evidence_class,
        "role": role,
    }


def build_optional_catalog(pin_by_path: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    w6_ledger = "docs/reviews/v26-w6-deviation-ledger-2026-12-06.md"
    w8_ledger = "docs/reviews/v26-w8-deviation-ledger-2026-12-08.md"
    w8_readme = "v26/w8/README.md"

    def refs(paths: list[str]) -> list[dict[str, Any]]:
        return [pin_ref(pin_by_path, path, "optional_follow_up_gap_source", "E_counterevidence") for path in paths]

    return [
        {
            "catalog_id": "optional-independent-toolchain-probe",
            "action": "Optionally recommend that a future project evaluate a bounded independent-toolchain diversity probe before relying on language-surface feasibility beyond the LLVM/Clang-family spike boundary.",
            "rationale": "W6-MISS-09/toolchain independence remains open; the existing C17/C++20 evidence does not close independent compiler ecosystem diversity.",
            "source_refs": refs([w6_ledger]),
            "addresses": {
                "proposition_refs": ["P4"],
                "gap_refs": ["open-gap-registry.json#/gaps/W6-MISS-09"],
                "debt_refs": [],
            },
        },
        {
            "catalog_id": "optional-commit-branch-probe",
            "action": "Optionally recommend that a future project evaluate a bounded controlled COMMIT-in-flight branch probe before relying on crash-recovery behavior in the committed-branch window.",
            "rationale": "W8-MISS-02 remains open because the final run observed the rolled-back/zero-row branch followed by explicit retry, not a controlled committed in-flight branch hit.",
            "source_refs": refs([w8_ledger, w8_readme]),
            "addresses": {
                "proposition_refs": ["P5"],
                "gap_refs": ["open-gap-registry.json#/gaps/W8-MISS-02"],
                "debt_refs": [],
            },
        },
        {
            "catalog_id": "optional-in-backend-executor-crash-probe",
            "action": "Optionally recommend that a future project evaluate a bounded in-backend wasm executor crash-semantics probe after separate formal design, because W8 did not test that layer.",
            "rationale": "W8-MISS-01 remains open; W8 covers PostgreSQL transaction-boundary crash recovery only.",
            "source_refs": refs([w8_ledger, w8_readme]),
            "addresses": {
                "proposition_refs": ["P5"],
                "gap_refs": ["open-gap-registry.json#/gaps/W8-MISS-01"],
                "debt_refs": [],
            },
        },
        {
            "catalog_id": "optional-production-compensation-design-probe",
            "action": "Optionally recommend that a future project evaluate a bounded production-compensation architecture study before treating fixture settlement/inverse behavior as production compensation evidence.",
            "rationale": "W8-MISS-03 remains open because inverse/settlement/intent/fake executor send behavior is fixture-constructed spike semantics.",
            "source_refs": refs([w8_ledger, w8_readme]),
            "addresses": {
                "proposition_refs": ["P3", "P5"],
                "gap_refs": ["open-gap-registry.json#/gaps/W8-MISS-03"],
                "debt_refs": [],
            },
        },
        {
            "catalog_id": "optional-multi-connection-crash-matrix-probe",
            "action": "Optionally recommend that a future project evaluate a bounded multi-connection crash-matrix probe before generalizing the single-backend/single-postmaster W8 result.",
            "rationale": "W8-MISS-04 remains open; W8 is a single backend/single postmaster scratch matrix.",
            "source_refs": refs([w8_ledger, w8_readme]),
            "addresses": {
                "proposition_refs": ["P5"],
                "gap_refs": ["open-gap-registry.json#/gaps/W8-MISS-04"],
                "debt_refs": [],
            },
        },
    ]


def main() -> int:
    repo = Path.cwd()
    if not (repo / "v26").is_dir():
        repo = Path(__file__).resolve().parents[3]
    _inventory, _pins_doc, pin_by_path = load_lane_a(repo)
    base = repo / "v26" / "w9" / "handoff"
    generated = base / "generated"
    schema_dir = base / "schema"

    schemas = {
        "decisions.schema.json": decision_schema(),
        "next-steps.schema.json": next_step_schema(),
        "index.schema.json": index_schema(),
        "handoff.schema.json": handoff_schema(),
        "lane-d-verdict-input.schema.json": verdict_materialization_input_schema(),
    }
    for name, schema in schemas.items():
        write_json(schema_dir / name, schema)

    optional_catalog = build_optional_catalog(pin_by_path)
    write_json(generated / "optional-follow-up-catalog.json", {
        "schema_version": "v26-w9-optional-follow-up-catalog-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "artifact_semantics": "source-backed optional recommendation seeds only; optional entries never satisfy formal_version_prerequisite coverage",
        "entries": optional_catalog,
    })
    write_json(generated / "decision-materialization-model.json", decision_materialization_model())
    write_json(generated / "next-steps-source-model.json", next_steps_source_model())
    write_json(generated / "index-handoff-model.json", index_handoff_model())

    artifacts = {}
    for path in sorted(schema_dir.glob("*.schema.json")) + sorted(generated.glob("*.json")):
        if path.name == "manifest.json":
            continue
        artifacts[path.stem] = {
            "path": path.relative_to(repo).as_posix(),
            "sha256": sha256_file(path),
        }
    manifest = {
        "schema_version": "v26-w9-lane-c-handoff-model-manifest-v1",
        "artifacts": artifacts,
        "counts": {
            "decision_schema_rules": len(decision_schema()["rules"]),
            "next_step_schema_rules": len(next_step_schema()["rules"]),
            "index_schema_rules": len(index_schema()["rules"]),
            "handoff_schema_rules": len(handoff_schema()["rules"]),
            "lane_d_verdict_input_schema_rules": len(verdict_materialization_input_schema()["rules"]),
            "optional_follow_up_catalog_entries": len(optional_catalog),
        },
    }
    write_json(generated / "manifest.json", manifest)
    print("RESULT PASS lane_c_handoff_model_build")
    return 0


if __name__ == "__main__":
    sys.exit(main())
