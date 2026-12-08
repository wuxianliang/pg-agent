#!/usr/bin/env python3
"""Build canonical W9 Lane C debt artifacts and append the authorized addendum once."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from debtlib import (  # noqa: E402
    append_addendum_once,
    build_addendum_text,
    build_debt_delta,
    find_repo_root,
    integration_debt_schema,
    load_lane_a,
    sha256_file,
    validate_debt_delta,
    write_json,
    write_text,
)


def main() -> int:
    repo = find_repo_root()
    _inventory, _pins_doc, pin_by_path = load_lane_a(repo)
    delta = build_debt_delta(repo)
    errors = validate_debt_delta(delta, pin_by_path)
    if errors:
        print("debt delta construction failed validation:")
        for error in errors:
            print(f"- {error}")
        return 1

    base = repo / "v26" / "w9" / "debt"
    generated = base / "generated"
    addendum = build_addendum_text(delta)
    write_json(generated / "integration-debt-delta.json", delta)
    write_text(generated / "w9-finalization-addendum.md", addendum)
    write_json(base / "schema" / "integration-debt-delta.schema.json", integration_debt_schema())

    append_result = append_addendum_once(repo, addendum)
    write_json(generated / "integration-debt-append-result.json", append_result)

    manifest = {
        "schema_version": "v26-w9-lane-c-debt-manifest-v1",
        "artifacts": {
            "integration_debt_delta": {
                "path": "v26/w9/debt/generated/integration-debt-delta.json",
                "sha256": sha256_file(generated / "integration-debt-delta.json"),
            },
            "w9_finalization_addendum": {
                "path": "v26/w9/debt/generated/w9-finalization-addendum.md",
                "sha256": sha256_file(generated / "w9-finalization-addendum.md"),
            },
            "append_result": {
                "path": "v26/w9/debt/generated/integration-debt-append-result.json",
                "sha256": sha256_file(generated / "integration-debt-append-result.json"),
            },
            "schema": {
                "path": "v26/w9/debt/schema/integration-debt-delta.schema.json",
                "sha256": sha256_file(base / "schema" / "integration-debt-delta.schema.json"),
            },
        },
        "counts": {
            "debt_items": len(delta["debt_items"]),
            "formal_version_decisions_required": sum(len(i["formal_version_decisions_required"]) for i in delta["debt_items"]),
            "w5_addendum_questions_preserved": len(delta["w5_addendum_questions_preserved"]),
            "debt_schema_rules": len(integration_debt_schema()["rules"]),
        },
        "append_status": append_result["status"],
        "integration_debt_before_sha256": append_result["before_sha256"],
        "integration_debt_after_sha256": append_result["after_sha256"],
    }
    write_json(generated / "manifest.json", manifest)
    print(f"RESULT PASS lane_c_debt_build append_status={append_result['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
