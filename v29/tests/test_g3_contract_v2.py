#!/usr/bin/env python3
"""Static fail-closed gate for the G3 OA/ES freeze amendment and contract v2.

This gate executes no SQL and no vector lane.  It proves the exact contract/manifest
binding and then probes every required rejection class against disposable copies.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.g3_contract_v2 import (  # noqa: E402
    CONTRACT_PATH,
    ES_PATH,
    G0_MANIFEST_PATH,
    MANIFEST_PATH,
    OA_PATH,
    V1_PATH,
    ContractValidationError,
    validate,
)

CASES = 0
FIXTURE_FILES = [
    CONTRACT_PATH,
    V1_PATH,
    MANIFEST_PATH,
    ES_PATH,
    OA_PATH,
    G0_MANIFEST_PATH,
    Path("v29/g2_evidence.py"),
    Path("v29/cordis/schema_v1.sql"),
    Path("v29/cordis/schema_v2.sql"),
    Path("v29/cordis/guarded_ddl_manifest.json"),
    Path("v29/exec/schema_v1.sql"),
]


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _write_json(root: Path, relative: Path, document: dict) -> None:
    (root / relative).write_text(
        json.dumps(document, ensure_ascii=False, sort_keys=True, indent=1) + "\n",
        encoding="utf-8",
    )


def _fixture() -> tuple[tempfile.TemporaryDirectory, Path]:
    temporary = tempfile.TemporaryDirectory(prefix="v29-g3-contract-v2-test-")
    root = Path(temporary.name)
    for relative in FIXTURE_FILES:
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, destination)
    return temporary, root


def _mutate_json(root: Path, relative: Path, mutate) -> None:
    document = json.loads((root / relative).read_text(encoding="utf-8"))
    mutate(document)
    _write_json(root, relative, document)


def expect_failure(label: str, relative: Path, mutate, needle: str) -> None:
    temporary, root = _fixture()
    successor = json.loads((ROOT / "v29/exec/g3_contract_v3.json").read_text(encoding="utf-8"))
    try:
        _mutate_json(root, relative, mutate)
        try:
            validate(root, historical_pins=successor["d_g2_17_amendment"]["predecessor_forbidden_pins"])
        except ContractValidationError as exc:
            check(needle in str(exc), f"{label}: expected {needle!r} in {exc!r}")
        else:
            check(False, f"{label}: invalid fixture was accepted")
    finally:
        temporary.cleanup()


def _vector_row(document: dict, vector_id: str) -> dict:
    return next(row for row in document["vectors"] if row["vector_id"] == vector_id)


def main() -> int:
    global CASES
    CASES = 0

    # Positive control on the real repository files.  This is intentionally a static
    # validation result, not vector execution or GC-05 completion evidence.
    # v2 is historical after the explicit D-G2-17 successor.  Its two old pins
    # must still equal the predecessor values recorded by v3; the active v3 gate
    # independently checks the replacement bytes.  Every other pin stays live.
    successor = json.loads((ROOT / "v29/exec/g3_contract_v3.json").read_text(encoding="utf-8"))
    validation_cases = validate(ROOT, historical_pins=successor["d_g2_17_amendment"]["predecessor_forbidden_pins"])
    check(validation_cases > 100, "positive validation performs substantive checks")
    contract = json.loads((ROOT / CONTRACT_PATH).read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / MANIFEST_PATH).read_text(encoding="utf-8"))
    check(contract["schema"] == "v29-g3-contract-v2", "positive contract schema")
    check(manifest["schema"] == "v29-g3-oa-es-vector-freeze-amendment-v1", "positive manifest schema")
    check(len(manifest["vectors"]) == 23, "positive manifest has 23 rows")
    check(sum(row["g3_requirement"] == "required" for row in manifest["vectors"]) == 21,
          "positive manifest has 21 required rows")
    check(sum(row["g3_requirement"] == "deferred" for row in manifest["vectors"]) == 2,
          "positive manifest has 2 deferred rows")
    check(contract["implementation_truth"]["vector_lanes_implemented"] is False,
          "positive contract does not claim lanes")
    check(contract["vector_freeze_amendment"]["gc05_claim"] == "in_progress_partial_not_pass",
          "positive contract does not claim GC-05 pass")
    permitted_identity = [
        (row.get("match"), row.get("path") or row.get("path_pattern"))
        for row in contract["permitted_edits"]
    ]
    check(("glob", "v29/exec/schema_v3*") in permitted_identity,
          "positive contract permits bounded schema_v3 family")
    check(("exact", "v29/exec/migrations.py") in permitted_identity,
          "positive contract permits exec migration registration")
    check(("exact", "v29/migrations.py") in permitted_identity,
          "positive contract retains guarded root migration exception")
    check(("exact", "v29/exec/ledger.py") in permitted_identity,
          "positive contract permits narrowly scoped ledger v2-response adaptation")
    for op33_path in (
        "v29/exec/native/src/lib.rs",
        "v29/exec/native/src/pg_owner_ledger.rs",
        "v29/exec/native.py",
        "v29/tests/test_g3_native_owner.py",
        "v29/tests/test_g3_export_contract.py",
    ):
        check(("exact", op33_path) in permitted_identity,
              f"positive contract permits OA-EXPIRY-002 op33 scoped path {op33_path}")
    op33_constraints = contract["closeout_write_policy"]["oa_expiry_op33_constraints"]
    check(op33_constraints["approval_checkpoint_only"] is True,
          "positive OA-EXPIRY-002 policy is approval-checkpoint only")
    check(op33_constraints["must_fail_closed_before_fixture_action"] is True,
          "positive OA-EXPIRY-002 policy requires fail-closed checkpoint ordering")
    check(op33_constraints["permit_semantics_must_remain_unmodified"] is True
          and op33_constraints["custody_semantics_must_remain_unmodified"] is True
          and op33_constraints["clock_semantics_must_remain_unmodified"] is True,
          "positive OA-EXPIRY-002 policy preserves permit/custody/clock semantics")
    for gc06_path in (
        "v29/exec/native/Cargo.toml",
        "v29/exec/native/Cargo.lock",
        "v29/exec/native/src/process_security.rs",
        "v29/exec/native/src/process_executor.rs",
        "v29/exec/process.py",
        "v29/tests/test_g3_process_wire.py",
        "v29/tests/test_g3_process_security.py",
    ):
        check(("exact", gc06_path) in permitted_identity,
              f"positive contract permits GC-06 process path {gc06_path}")
    check(("exact", "v29/tests/test_g3_toolchain.py") in permitted_identity,
          "positive contract permits GC-06 toolchain dependency declaration")
    toolchain_row = next(row for row in contract["permitted_edits"]
                         if row.get("path") == "v29/tests/test_g3_toolchain.py")
    check("v25-process path dependency" in toolchain_row["reason"]
          and "lock digest" in toolchain_row["reason"]
          and "must not be relaxed" in toolchain_row["reason"],
          "positive GC-06 toolchain reason is dependency-declaration scoped")
    gc06_constraints = contract["closeout_write_policy"]["gc06_process_constraints"]
    check(gc06_constraints["vendored_process_invoke_executor_integration_only"] is True,
          "positive GC-06 policy is vendored-executor integration only")
    check(gc06_constraints["real_native_process_execution_only"] is True
          and gc06_constraints["trusted_root_admission_required"] is True
          and gc06_constraints["response_frame_validation_required"] is True,
          "positive GC-06 policy requires real execution, trusted root, and frame validation")
    check(gc06_constraints["generated_v25_sources_must_remain_unmodified"] is True
          and gc06_constraints["permit_semantics_must_remain_unmodified"] is True
          and gc06_constraints["custody_semantics_must_remain_unmodified"] is True
          and gc06_constraints["clock_semantics_must_remain_unmodified"] is True,
          "positive GC-06 policy preserves v25 sources and permit/custody/clock semantics")
    toolchain_constraints = contract["closeout_write_policy"]["gc06_toolchain_dependency_constraints"]
    check(toolchain_constraints["v25_process_path_dependency_declaration_only"] is True
          and toolchain_constraints["lock_digest_update_allowed"] is True,
          "positive GC-06 toolchain policy allows only dependency declaration and lock digest update")
    check(toolchain_constraints["other_dependency_policy_must_not_be_relaxed"] is True,
          "positive GC-06 toolchain policy forbids broader dependency-policy relaxation")
    for gc07_path in (
        "v29/exec/native/src/tool_result.rs",
        "v29/exec/tool_result.py",
        "v29/tests/test_g3_tool_result.py",
    ):
        check(("exact", gc07_path) in permitted_identity,
              f"positive contract permits GC-07 ToolResultRecord path {gc07_path}")
    tool_result_constraints = contract["closeout_write_policy"]["gc07_tool_result_constraints"]
    check(tool_result_constraints["guard_local_append_fsync_only"] is True
          and tool_result_constraints["pg_pending_promotion_required"] is True,
          "positive GC-07 policy scopes guard-local append/fsync and PG pending promotion")
    check(tool_result_constraints["settle_must_be_same_transaction"] is True
          and tool_result_constraints["crash_recovery_quarantine_required"] is True,
          "positive GC-07 policy requires same-transaction settle and crash recovery/quarantine")
    check(tool_result_constraints["permit_semantics_must_remain_unmodified"] is True
          and tool_result_constraints["custody_semantics_must_remain_unmodified"] is True
          and tool_result_constraints["clock_semantics_must_remain_unmodified"] is True
          and tool_result_constraints["response_forgery_forbidden"] is True,
          "positive GC-07 policy preserves permit/custody/clock semantics and forbids forged responses")
    check(("exact", "v29/tests/check_g3_d_g3_01_mutations.py") in permitted_identity,
          "positive contract permits narrowly scoped mutation-audit re-anchoring")
    for required_test_path in (
        "v29/tests/test_g3_schema_v3.py",
        "v29/tests/test_contracts.py",
        "v29/tests/test_g3_registry.py",
        "v29/tests/test_g3_accept.py",
        "v29/tests/test_g3_evidence.py",
    ):
        check(("exact", required_test_path) in permitted_identity,
              f"positive contract permits closeout test path {required_test_path}")
    for gc08_path in (
        "v29/cordis/schema_v3_projection_base.sql",
        "v29/cordis/schema_v3_projection.sql",
        "v29/cordis/guarded_projection_manifest.json",
        "v29/cordis/migrations.py",
        "tools/compose_cordis_projection.py",
        "v29/runtime/cordis_sql_driver.py",
        "v29/runtime/settlement_projection.py",
        "v29/runtime/worker.py",
        "v29/tests/test_settlement_projection.py",
    ):
        check(("exact", gc08_path) in permitted_identity,
              f"positive contract permits GC-08 projection path {gc08_path}")
    projection_constraints = contract["closeout_write_policy"]["cordis_projection_constraints"]
    check(projection_constraints["must_call_existing_versioned_advance_writer"] is True,
          "positive GC-08 policy requires the versioned advance writer")
    check(projection_constraints["direct_effects_table_writes_forbidden"] is True
          and projection_constraints["direct_runs_table_writes_forbidden"] is True,
          "positive GC-08 policy forbids direct effects/runs writes")
    check(projection_constraints["frozen_cordis_schema_v1_v2_must_remain_unmodified"] is True
          and projection_constraints["g2_evidence_must_remain_unmodified"] is True,
          "positive GC-08 policy preserves frozen Cordis schema and G2 evidence")

    # Closeout write-set negatives: required paths cannot be omitted or substituted,
    # and frozen G0/G1/G2 surfaces cannot be smuggled into the mutable set.
    def missing_runner_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/g3_vector_runner.py"
        ]

    expect_failure("required closeout edit missing", CONTRACT_PATH, missing_runner_edit,
                   "closeout permitted edit count mismatch")

    def missing_schema_test_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/tests/test_g3_schema_v3.py"
        ]

    expect_failure("required schema test edit missing", CONTRACT_PATH, missing_schema_test_edit,
                   "closeout permitted edit count mismatch")

    def missing_ledger_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/exec/ledger.py"
        ]

    expect_failure("required ledger edit missing", CONTRACT_PATH, missing_ledger_edit,
                   "closeout permitted edit count mismatch")

    def missing_mutation_audit_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/tests/check_g3_d_g3_01_mutations.py"
        ]

    expect_failure("required mutation-audit edit missing", CONTRACT_PATH, missing_mutation_audit_edit,
                   "closeout permitted edit count mismatch")

    def missing_projection_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/runtime/settlement_projection.py"
        ]

    expect_failure("required GC-08 projection edit missing", CONTRACT_PATH, missing_projection_edit,
                   "closeout permitted edit count mismatch")

    def missing_native_op33_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/exec/native/src/lib.rs"
        ]

    expect_failure("required OA-EXPIRY-002 native edit missing", CONTRACT_PATH,
                   missing_native_op33_edit, "closeout permitted edit count mismatch")

    def weakened_op33_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/exec/native/src/lib.rs")
        row["reason"] = "OA-EXPIRY-002 native implementation may change owner behavior."

    expect_failure("unscoped op33 native reason rejected", CONTRACT_PATH,
                   weakened_op33_reason, "not scoped to the op33 approval checkpoint")

    def weakened_op33_constraints(document: dict) -> None:
        constraints = document["closeout_write_policy"]["oa_expiry_op33_constraints"]
        constraints["must_fail_closed_before_fixture_action"] = False

    expect_failure("weakened op33 fail-closed constraint rejected", CONTRACT_PATH,
                   weakened_op33_constraints, "OA-EXPIRY-002 op33 approval-checkpoint constraints")

    def missing_process_executor_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/exec/native/src/process_executor.rs"
        ]

    expect_failure("required GC-06 process executor edit missing", CONTRACT_PATH,
                   missing_process_executor_edit, "closeout permitted edit count mismatch")

    def missing_toolchain_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/tests/test_g3_toolchain.py"
        ]

    expect_failure("required GC-06 toolchain edit missing", CONTRACT_PATH,
                   missing_toolchain_edit, "closeout permitted edit count mismatch")

    def weakened_process_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/exec/native/src/process_executor.rs")
        row["reason"] = "GC-06 native process integration may change process behavior."

    expect_failure("unscoped GC-06 process reason rejected", CONTRACT_PATH,
                   weakened_process_reason, "not scoped to vendored ProcessInvokeExecutor execution")

    def weakened_process_constraints(document: dict) -> None:
        constraints = document["closeout_write_policy"]["gc06_process_constraints"]
        constraints["response_frame_validation_required"] = False

    expect_failure("weakened GC-06 frame-validation constraint rejected", CONTRACT_PATH,
                   weakened_process_constraints, "GC-06 process executor constraints")

    def weakened_process_drift_guard(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/exec/process.py")
        row["reason"] = (
            "GC-06 Python process bridge may expose real native process execution using the "
            "vendored ProcessInvokeExecutor while preserving trusted-root admission and "
            "response frame validation."
        )

    expect_failure("GC-06 semantic-drift guard removal rejected", CONTRACT_PATH,
                   weakened_process_drift_guard,
                   "does not prohibit generated-v25/permit/custody/clock semantic drift")

    def unscoped_toolchain_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/tests/test_g3_toolchain.py")
        row["reason"] = "GC-06 toolchain dependency gate may update dependency policy."

    expect_failure("unscoped GC-06 toolchain reason rejected", CONTRACT_PATH,
                   unscoped_toolchain_reason,
                   "not scoped to v25-process dependency/lock-digest maintenance")

    def relaxing_toolchain_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/tests/test_g3_toolchain.py")
        row["reason"] = (
            "GC-06 toolchain dependency gate may declare the v25-process path dependency "
            "and update the corresponding lock digest. Other dependency policy may be relaxed."
        )

    expect_failure("dependency-policy relaxation reason rejected", CONTRACT_PATH,
                   relaxing_toolchain_reason,
                   "does not prohibit other dependency-policy relaxation")

    def weakened_toolchain_constraints(document: dict) -> None:
        constraints = document["closeout_write_policy"]["gc06_toolchain_dependency_constraints"]
        constraints["other_dependency_policy_must_not_be_relaxed"] = False

    expect_failure("weakened GC-06 toolchain dependency constraint rejected", CONTRACT_PATH,
                   weakened_toolchain_constraints, "GC-06 toolchain dependency constraints")

    def missing_tool_result_edit(document: dict) -> None:
        document["permitted_edits"] = [
            row for row in document["permitted_edits"]
            if row.get("path") != "v29/exec/native/src/tool_result.rs"
        ]

    expect_failure("required GC-07 tool-result native edit missing", CONTRACT_PATH,
                   missing_tool_result_edit, "closeout permitted edit count mismatch")

    def unscoped_tool_result_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/exec/native/src/tool_result.rs")
        row["reason"] = "GC-07 native ToolResultRecord implementation may change tool-result behavior."

    expect_failure("unscoped GC-07 tool-result reason rejected", CONTRACT_PATH,
                   unscoped_tool_result_reason, "not scoped to durable ToolResultRecord lifecycle")

    def response_forgery_guard_removed(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/exec/tool_result.py")
        row["reason"] = (
            "GC-07 Python ToolResultRecord bridge may be edited only for durable ToolResultRecord lifecycle "
            "guard-local append/fsync, PG pending promotion, settle in the same transaction as settled state, "
            "and crash recovery/quarantine. Permit, custody, and clock semantics must not change."
        )

    expect_failure("GC-07 forged-response guard removal rejected", CONTRACT_PATH,
                   response_forgery_guard_removed, "does not forbid forged responses")

    def weakened_tool_result_constraints(document: dict) -> None:
        constraints = document["closeout_write_policy"]["gc07_tool_result_constraints"]
        constraints["settle_must_be_same_transaction"] = False

    expect_failure("weakened GC-07 same-transaction settle constraint rejected", CONTRACT_PATH,
                   weakened_tool_result_constraints, "GC-07 ToolResultRecord lifecycle constraints")

    def frozen_cordis_schema_edit(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/runtime/worker.py")
        row["path"] = "v29/cordis/schema_v1.sql"

    expect_failure("frozen Cordis schema in closeout edit set rejected", CONTRACT_PATH,
                   frozen_cordis_schema_edit, "intersects forbidden frozen surface")

    def dropped_cordis_exception(document: dict) -> None:
        exceptions = document["closeout_write_policy"]["cordis_projection_controlled_exceptions"]
        exceptions.remove("v29/cordis/migrations.py")

    expect_failure("dropped Cordis projection exception rejected", CONTRACT_PATH,
                   dropped_cordis_exception, "Cordis projection controlled exception paths")

    def weakened_projection_constraints(document: dict) -> None:
        constraints = document["closeout_write_policy"]["cordis_projection_constraints"]
        constraints["must_call_existing_versioned_advance_writer"] = False

    expect_failure("weakened advance-writer constraint rejected", CONTRACT_PATH,
                   weakened_projection_constraints, "Cordis projection advance-writer constraints")

    def weakened_worker_reason(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/runtime/worker.py")
        row["reason"] = "GC-08 worker integration."

    expect_failure("direct-write scope weakening rejected", CONTRACT_PATH,
                   weakened_worker_reason, "does not require the versioned advance writer")

    def substituted_closeout_edit(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "tools/compose_exec_schema.py")
        row["path"] = "tools/compose_exec_schema_unowned.py"

    expect_failure("closeout edit substitution rejected", CONTRACT_PATH, substituted_closeout_edit,
                   "closeout permitted edit set")

    def extra_permitted_field(document: dict) -> None:
        document["permitted_edits"][0]["bypass_gate"] = True

    expect_failure("unknown permitted-edit field rejected", CONTRACT_PATH, extra_permitted_field,
                   "missing or unknown field")

    def forbidden_surface_edit(document: dict) -> None:
        row = next(row for row in document["permitted_edits"]
                   if row.get("path") == "v29/g3_vector_runner.py")
        row["path"] = "v29/g2_evidence.py"

    expect_failure("frozen surface in closeout edit set rejected", CONTRACT_PATH, forbidden_surface_edit,
                   "intersects forbidden frozen surface")

    def removed_frozen_surface_rule(document: dict) -> None:
        patterns = document["closeout_write_policy"]["forbidden_frozen_surface_patterns"]
        patterns.remove("docs/designs/v29-g0/vectors/**")

    expect_failure("removed G0 frozen-surface rule rejected", CONTRACT_PATH, removed_frozen_surface_rule,
                   "closeout forbidden frozen-surface patterns")

    # Required negative classes from the freeze-amendment contract.
    def unknown_id(document: dict) -> None:
        document["vectors"][0]["vector_id"] = "XX-UNKNOWN-001"

    expect_failure("unknown vector id", MANIFEST_PATH, unknown_id, "unknown vector id")

    def missing_id(document: dict) -> None:
        document["vectors"] = [row for row in document["vectors"] if row["vector_id"] != "ES-REPLAY-001"]

    expect_failure("missing vector id", MANIFEST_PATH, missing_id, "missing vector id")

    def duplicate_id(document: dict) -> None:
        document["vectors"].append(dict(document["vectors"][0]))

    expect_failure("duplicate vector id", MANIFEST_PATH, duplicate_id, "duplicate vector id")

    def bad_vector_digest(document: dict) -> None:
        row = _vector_row(document, "ES-REPLAY-001")
        row["vector_digest"] = "0" + row["vector_digest"][1:]

    expect_failure("vector digest mismatch", MANIFEST_PATH, bad_vector_digest, "vector digest mismatch")

    def bad_family_sha(document: dict) -> None:
        row = _vector_row(document, "OA-ADMIT-001")
        row["family_file_sha256"] = "0" + row["family_file_sha256"][1:]

    expect_failure("family file sha mismatch", MANIFEST_PATH, bad_family_sha, "family file sha256 mismatch")

    def missing_binding(document: dict) -> None:
        _vector_row(document, "OA-ADMIT-001")["binding"] = None

    expect_failure("required vector missing binding", MANIFEST_PATH, missing_binding,
                   "required vector missing binding")

    def dropped_deferred(document: dict) -> None:
        document["vectors"] = [row for row in document["vectors"] if row["vector_id"] != "OA-CANCEL-001"]

    expect_failure("deferred vector silently dropped", MANIFEST_PATH, dropped_deferred,
                   "deferred vector silently dropped or unmarked")

    def unmarked_deferred(document: dict) -> None:
        _vector_row(document, "OA-RESTORE-001")["deferral"]["status"] = "deferred"

    expect_failure("deferred vector silently unmarked", MANIFEST_PATH, unmarked_deferred,
                   "deferred vector silently dropped or unmarked")

    def bad_v1_sha(document: dict) -> None:
        document["successor_lineage"]["supersedes_sha256"] = "0" * 64

    expect_failure("v1 sha mismatch", CONTRACT_PATH, bad_v1_sha, "v1 sha256 mismatch")

    # Contract-semantic negatives: the validator must remain fail-closed even when the
    # manifest rows themselves are still exact.
    def wrong_dispositions(document: dict) -> None:
        document["vocabularies"]["exec_obligation_wire"]["response_dispositions"] = [
            "committed", "claimed", "replay", "deferred"
        ]

    expect_failure("legacy wire dispositions rejected", CONTRACT_PATH, wrong_dispositions,
                   "exec wire disposition vocabulary")

    def refusal_has_disposition(document: dict) -> None:
        refusal = document["vocabularies"]["exec_obligation_wire"]["zero_write_refusal_error_object"]
        refusal["no_disposition"] = False

    expect_failure("refusal disposition rejected", CONTRACT_PATH, refusal_has_disposition,
                   "refusal object does not forbid disposition")

    def replay_without_method(document: dict) -> None:
        document["replay_identity"]["tuple"] = ["session_user", "request_key", "strict_canonical_payload"]

    expect_failure("methodless replay identity rejected", CONTRACT_PATH, replay_without_method,
                   "replay identity tuple")

    def lax_canonical(document: dict) -> None:
        strict = document["strict_canonical_json"]
        strict["rejections"] = [item for item in strict["rejections"] if item != "duplicate_object_keys"]

    expect_failure("lax canonical validation rejected", CONTRACT_PATH, lax_canonical,
                   "strict canonical rejection missing duplicate_object_keys")

    def wrong_g1_binding(document: dict) -> None:
        binding = _vector_row(document, "ES-CANON-001")["binding"]["g1_operation_binding"]
        binding["operation"] = "some_other_operation"

    expect_failure("G1 binding substitution rejected", MANIFEST_PATH, wrong_g1_binding,
                   "must reuse the exact G1 operation binding")

    print(f"[passed] v29 g3 contract v2 freeze amendment; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
