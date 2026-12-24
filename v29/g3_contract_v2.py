"""Fail-closed validator for the V29 G3 OA/ES freeze amendment and contract v2.

The validator is deliberately static: it opens no database, runs no vector lane, and
gives no execution credit.  It proves only that the successor contract and manifest
are internally bound to the immutable G0 OA/ES vector bytes.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

CONTRACT_PATH = Path("v29/exec/g3_contract_v2.json")
V1_PATH = Path("v29/exec/g3_contract_v1.json")
MANIFEST_PATH = Path("docs/reviews/v29-g3-oa-es-vector-freeze-amendment-v1.json")
ES_PATH = Path("docs/designs/v29-g0/vectors/es.json")
OA_PATH = Path("docs/designs/v29-g0/vectors/oa.json")
G0_MANIFEST_PATH = Path("docs/designs/v29-g0/vectors/manifest.json")

CONTRACT_SCHEMA = "v29-g3-contract-v2"
MANIFEST_SCHEMA = "v29-g3-oa-es-vector-freeze-amendment-v1"
WIRE_DISPOSITIONS = ["committed", "replay", "conflict", "stale", "unknown"]
DEFERRED_VECTORS = {
    "OA-CANCEL-001": ["G4", "G8"],
    "OA-RESTORE-001": ["G8"],
}
G1_REUSE_VECTORS = frozenset({"ES-CANON-001", "ES-VERSION-001"})
EXPECTED_COUNTS = {
    "total": 23,
    "required": 21,
    "deferred": 2,
    "oa_total": 11,
    "oa_required": 9,
    "es_total": 12,
    "es_required": 12,
}
EVIDENCE_DIMENSIONS = ["assertions", "forbidden", "external_io", "writes"]
SAFE_INTEGER_LIMIT = 2**53 - 1

# GC-05/GC-08 implementation is allowed to mutate only this exact closeout-owned
# set plus the single guarded G2-bound root migration exception carried forward
# from v1.  The schema_v3 entry is intentionally a bounded glob because the
# composer-owned successor SQL family does not exist yet.  Every other entry is
# one exact path.
EXPECTED_PERMITTED_EDITS = [
    ("exact", "v29/migrations.py"),
    ("glob", "v29/exec/schema_v3*"),
    ("exact", "v29/exec/guarded_exec_manifest.json"),
    ("exact", "tools/compose_exec_schema.py"),
    ("exact", "v29/tests/test_g3_schema_v3.py"),
    ("exact", "v29/exec/ledger.py"),
    ("exact", "v29/exec/native/src/lib.rs"),
    ("exact", "v29/exec/native/src/pg_owner_ledger.rs"),
    ("exact", "v29/exec/native.py"),
    ("exact", "v29/tests/test_g3_native_owner.py"),
    ("exact", "v29/tests/test_g3_export_contract.py"),
    ("exact", "v29/exec/native/Cargo.toml"),
    ("exact", "v29/exec/native/Cargo.lock"),
    ("exact", "v29/exec/native/src/process_security.rs"),
    ("exact", "v29/exec/native/src/process_executor.rs"),
    ("exact", "v29/exec/process.py"),
    ("exact", "v29/tests/test_g3_process_wire.py"),
    ("exact", "v29/tests/test_g3_process_security.py"),
    ("exact", "v29/tests/test_g3_toolchain.py"),
    ("exact", "v29/exec/native/src/tool_result.rs"),
    ("exact", "v29/exec/tool_result.py"),
    ("exact", "v29/tests/test_g3_tool_result.py"),
    ("exact", "v29/g3_vector_runner.py"),
    ("exact", "v29/tests/test_g3_vector_runner.py"),
    ("exact", "v29/g3_evidence.py"),
    ("exact", "v29/tests/test_g3_evidence.py"),
    ("exact", "v29/exec/accept.py"),
    ("exact", "v29/tests/test_g3_accept.py"),
    ("exact", "tools/check_g3_regression.py"),
    ("exact", "v29/exec/migrations.py"),
    ("exact", "v29/tests/test_g3_registry.py"),
    ("exact", "v29/tests/test_contracts.py"),
    ("exact", "v29/tests/check_g3_d_g3_01_mutations.py"),
    ("exact", "v29/cordis/schema_v3_projection_base.sql"),
    ("exact", "v29/cordis/schema_v3_projection.sql"),
    ("exact", "v29/cordis/guarded_projection_manifest.json"),
    ("exact", "v29/cordis/migrations.py"),
    ("exact", "tools/compose_cordis_projection.py"),
    ("exact", "v29/runtime/cordis_sql_driver.py"),
    ("exact", "v29/runtime/settlement_projection.py"),
    ("exact", "v29/runtime/worker.py"),
    ("exact", "v29/tests/test_settlement_projection.py"),
]
EXPECTED_CORDIS_PROJECTION_CONTROLLED_EXCEPTIONS = [
    "v29/cordis/schema_v3_projection_base.sql",
    "v29/cordis/schema_v3_projection.sql",
    "v29/cordis/guarded_projection_manifest.json",
    "v29/cordis/migrations.py",
]
EXPECTED_CORDIS_PROJECTION_CONSTRAINTS = {
    "additive_projection_only": True,
    "must_call_existing_versioned_advance_writer": True,
    "direct_effects_table_writes_forbidden": True,
    "direct_runs_table_writes_forbidden": True,
    "frozen_cordis_schema_v1_v2_must_remain_unmodified": True,
    "g2_evidence_must_remain_unmodified": True,
}
GC08_ADVANCE_WRITER_SCOPED_PATHS = frozenset({
    "v29/runtime/cordis_sql_driver.py",
    "v29/runtime/settlement_projection.py",
    "v29/runtime/worker.py",
})
OA_EXPIRY_OP33_SCOPED_PATHS = frozenset({
    "v29/exec/native/src/lib.rs",
    "v29/exec/native/src/pg_owner_ledger.rs",
    "v29/exec/native.py",
    "v29/tests/test_g3_native_owner.py",
    "v29/tests/test_g3_export_contract.py",
})
EXPECTED_OA_EXPIRY_OP33_CONSTRAINTS = {
    "approval_checkpoint_only": True,
    "must_fail_closed_before_fixture_action": True,
    "permit_semantics_must_remain_unmodified": True,
    "custody_semantics_must_remain_unmodified": True,
    "clock_semantics_must_remain_unmodified": True,
}
GC06_PROCESS_SCOPED_PATHS = frozenset({
    "v29/exec/native/Cargo.toml",
    "v29/exec/native/Cargo.lock",
    "v29/exec/native/src/process_security.rs",
    "v29/exec/native/src/process_executor.rs",
    "v29/exec/process.py",
    "v29/tests/test_g3_process_wire.py",
    "v29/tests/test_g3_process_security.py",
})
GC06_TOOLCHAIN_SCOPED_PATHS = frozenset({
    "v29/tests/test_g3_toolchain.py",
})
GC07_TOOL_RESULT_SCOPED_PATHS = frozenset({
    "v29/exec/native/src/tool_result.rs",
    "v29/exec/tool_result.py",
    "v29/tests/test_g3_tool_result.py",
})
EXPECTED_GC06_PROCESS_CONSTRAINTS = {
    "vendored_process_invoke_executor_integration_only": True,
    "real_native_process_execution_only": True,
    "trusted_root_admission_required": True,
    "response_frame_validation_required": True,
    "generated_v25_sources_must_remain_unmodified": True,
    "permit_semantics_must_remain_unmodified": True,
    "custody_semantics_must_remain_unmodified": True,
    "clock_semantics_must_remain_unmodified": True,
}
EXPECTED_GC06_TOOLCHAIN_DEPENDENCY_CONSTRAINTS = {
    "v25_process_path_dependency_declaration_only": True,
    "lock_digest_update_allowed": True,
    "other_dependency_policy_must_not_be_relaxed": True,
}
EXPECTED_GC07_TOOL_RESULT_CONSTRAINTS = {
    "guard_local_append_fsync_only": True,
    "pg_pending_promotion_required": True,
    "settle_must_be_same_transaction": True,
    "crash_recovery_quarantine_required": True,
    "permit_semantics_must_remain_unmodified": True,
    "custody_semantics_must_remain_unmodified": True,
    "clock_semantics_must_remain_unmodified": True,
    "response_forgery_forbidden": True,
}
EXPECTED_FORBIDDEN_WRITE_PATTERNS = [
    "docs/designs/v29-g0/vectors/**",
    "v29/cordis/**",
    "v29/g1_vector_runner.py",
    "v29/tests/test_g1_*.py",
    "v29/g2_evidence.py",
    "v29/tests/test_g2_*.py",
    "v29/exec/schema_v1.sql",
    "v29/exec/schema_v2*",
]


class ContractValidationError(ValueError):
    """Raised when the successor contract or amendment manifest is not exact."""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractValidationError(f"cannot load JSON {path}: {exc}") from exc


def _validate_json_value(value: Any) -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if type(value) is int:
        if abs(value) > SAFE_INTEGER_LIMIT:
            raise ContractValidationError("vector JSON contains an unsafe integer")
        return
    if isinstance(value, float):
        raise ContractValidationError("vector JSON contains a floating-point number")
    if isinstance(value, list):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if type(key) is not str:
                raise ContractValidationError("vector JSON contains a non-string object key")
            _validate_json_value(item)
        return
    raise ContractValidationError(f"vector JSON contains unsupported type {type(value).__name__}")


def _canonical_json_bytes(value: Any) -> bytes:
    _validate_json_value(value)
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _g0_vector_digest(vector: dict[str, Any]) -> str:
    material = dict(vector)
    material.pop("vector_digest", None)
    return _sha256_bytes(b"v29.g0.vector.v1\0" + _canonical_json_bytes(material))


def _evidence_obligation_digest(value: Any) -> str:
    return _sha256_bytes(b"v29.g3.oa-es-evidence-obligation.v1\0" + _canonical_json_bytes(value))


def _permitted_edit_key(row: Any) -> tuple[str, str]:
    """Return the exact-match identity of one permitted-edit row, or fail closed."""
    if type(row) is not dict:
        raise ContractValidationError("permitted edit row is not an object")
    match = row.get("match")
    if match == "exact":
        value = row.get("path")
        if set(row) != {"match", "path", "protected_by", "reason"}:
            raise ContractValidationError("exact permitted edit has a missing or unknown field")
        if type(value) is not str or not value:
            raise ContractValidationError("exact permitted edit lacks exactly one path")
    elif match == "glob":
        value = row.get("path_pattern")
        if set(row) != {"match", "path_pattern", "protected_by", "reason"}:
            raise ContractValidationError("glob permitted edit has a missing or unknown field")
        if type(value) is not str or not value:
            raise ContractValidationError("glob permitted edit lacks exactly one path_pattern")
    else:
        raise ContractValidationError("permitted edit match must be exact or glob")
    if value.startswith("/") or ".." in value.split("/"):
        raise ContractValidationError(f"permitted edit path is not repository-relative: {value!r}")
    return (match, value)


def validate(root: str | Path, *, historical_pins: dict[str, str] | None = None) -> int:
    """Validate the contract/manifest pair below *root* and return the check count.

    ``historical_pins`` is used only by the historical v2 gate after an explicit
    successor amendment.  Each supplied path must still match v2's recorded
    digest exactly; the active v3 gate separately validates its live replacement.
    """
    root = Path(root)
    checks = 0

    def require(condition: bool, label: str) -> None:
        nonlocal checks
        checks += 1
        if not condition:
            raise ContractValidationError(label)

    def require_equal(actual: Any, expected: Any, label: str) -> None:
        require(actual == expected, f"{label}: expected {expected!r}, saw {actual!r}")

    contract_file = root / CONTRACT_PATH
    v1_file = root / V1_PATH
    manifest_file = root / MANIFEST_PATH
    require(contract_file.is_file(), "missing successor contract v2")
    require(v1_file.is_file(), "missing byte-preserved v1 contract")
    require(manifest_file.is_file(), "missing OA/ES freeze-amendment manifest")

    contract = _load_json(contract_file)
    manifest = _load_json(manifest_file)
    require(type(contract) is dict, "successor contract is not a JSON object")
    require(type(manifest) is dict, "amendment manifest is not a JSON object")
    require_equal(contract.get("schema"), CONTRACT_SCHEMA, "successor contract schema")
    require_equal(manifest.get("schema"), MANIFEST_SCHEMA, "amendment manifest schema")

    lineage = contract.get("successor_lineage")
    require(type(lineage) is dict, "contract v2 lacks successor lineage")
    require_equal(lineage.get("supersedes_path"), str(V1_PATH), "v1 lineage path")
    require_equal(lineage.get("supersedes_schema"), "v29-g3-contract-v1", "v1 lineage schema")
    actual_v1_sha = _sha256_file(v1_file)
    require(lineage.get("supersedes_sha256") == actual_v1_sha,
            f"v1 sha256 mismatch: recorded {lineage.get('supersedes_sha256')!r}, actual {actual_v1_sha!r}")
    require(lineage.get("v1_byte_preserved") is True, "v1 byte-preservation is not declared")
    require(lineage.get("v1_file_must_remain_byte_identical") is True,
            "v1 byte-identity enforcement is not declared")
    require(lineage.get("not_a_dp1_g2_cutover") is True,
            "contract v2 must not masquerade as the DP1 G2 cutover")
    require("competing v2" in str(lineage.get("dp1_compatibility", "")),
            "DP1 non-competition note is missing")
    require_equal(lineage.get("dp1_amendment_record_path"),
                  "docs/reviews/v29-g2-dp1-freeze-revision-2026-12-21.md",
                  "DP1 amendment-record path reservation")
    require_equal(lineage.get("dp1_amendment_record_status"),
                  "reserved_future_path_not_created_or_applied",
                  "DP1 amendment-record activation status")
    require("not activated" in str(lineage.get("active_g2_evidence_contract", "")),
            "contract must state that the DP1 G2 cutover is not active")

    # The successor must not use the amendment as a license to drift frozen inputs.
    forbidden = contract.get("forbidden_edits")
    require(type(forbidden) is list and len(forbidden) == 5,
            "contract v2 does not retain exactly five forbidden-edit pins")
    require_equal([row.get("path") for row in forbidden] if type(forbidden) is list else None,
                  ["v29/g2_evidence.py", "v29/cordis/schema_v1.sql", "v29/cordis/schema_v2.sql",
                   "v29/cordis/guarded_ddl_manifest.json", "v29/exec/schema_v1.sql"],
                  "forbidden-edit path order")
    if type(forbidden) is list:
        for row in forbidden:
            relative = row.get("path", "")
            path = root / relative
            require(path.is_file(), f"forbidden-edit file missing: {relative}")
            if historical_pins and relative in historical_pins:
                require(row.get("sha256") == historical_pins[relative],
                        f"historical forbidden-edit sha256 mismatch for {relative}")
            else:
                require(_sha256_file(path) == row.get("sha256"),
                        f"forbidden-edit sha256 mismatch for {relative}")
    policy = contract.get("closeout_write_policy")
    require(type(policy) is dict, "contract v2 lacks closeout write policy")
    require_equal(policy.get("permitted_edits_rule") if type(policy) is dict else None,
                  "exact_closeout_owned_set_no_additions_removals_or_substitutions",
                  "closeout permitted-edit rule")
    require_equal(policy.get("g2_bound_controlled_exceptions") if type(policy) is dict else None,
                  ["v29/migrations.py"], "G2-bound controlled migration exception")
    require_equal(policy.get("forbidden_frozen_surface_patterns") if type(policy) is dict else None,
                  EXPECTED_FORBIDDEN_WRITE_PATTERNS,
                  "closeout forbidden frozen-surface patterns")
    require_equal(policy.get("cordis_projection_controlled_exceptions") if type(policy) is dict else None,
                  EXPECTED_CORDIS_PROJECTION_CONTROLLED_EXCEPTIONS,
                  "Cordis projection controlled exception paths")
    require_equal(policy.get("cordis_projection_constraints") if type(policy) is dict else None,
                  EXPECTED_CORDIS_PROJECTION_CONSTRAINTS,
                  "Cordis projection advance-writer constraints")
    require_equal(policy.get("oa_expiry_op33_constraints") if type(policy) is dict else None,
                  EXPECTED_OA_EXPIRY_OP33_CONSTRAINTS,
                  "OA-EXPIRY-002 op33 approval-checkpoint constraints")
    require_equal(policy.get("gc06_process_constraints") if type(policy) is dict else None,
                  EXPECTED_GC06_PROCESS_CONSTRAINTS,
                  "GC-06 process executor constraints")
    require_equal(policy.get("gc06_toolchain_dependency_constraints") if type(policy) is dict else None,
                  EXPECTED_GC06_TOOLCHAIN_DEPENDENCY_CONSTRAINTS,
                  "GC-06 toolchain dependency constraints")
    require_equal(policy.get("gc07_tool_result_constraints") if type(policy) is dict else None,
                  EXPECTED_GC07_TOOL_RESULT_CONSTRAINTS,
                  "GC-07 ToolResultRecord lifecycle constraints")
    require("not execution credit" in str(policy.get("meaning", "")) if type(policy) is dict else False,
            "closeout write policy does not deny execution credit")
    require("single explicitly guarded G2-bound root migration exception" in str(policy.get("meaning", ""))
            if type(policy) is dict else False,
            "closeout write policy does not scope the root migration exception")
    require("existing/versioned advance writer" in str(policy.get("meaning", ""))
            if type(policy) is dict else False,
            "closeout write policy does not require the versioned advance writer")
    require("real native process execution" in str(policy.get("meaning", ""))
            and "response frame validation" in str(policy.get("meaning", ""))
            if type(policy) is dict else False,
            "closeout write policy does not scope GC-06 process execution")
    require("v25-process path dependency" in str(policy.get("meaning", ""))
            and "dependency policy must not be relaxed" in str(policy.get("meaning", ""))
            if type(policy) is dict else False,
            "closeout write policy does not scope GC-06 toolchain dependency declaration")
    require("guard-local append/fsync" in str(policy.get("meaning", ""))
            and "crash recovery/quarantine" in str(policy.get("meaning", ""))
            and "responses must not be forged" in str(policy.get("meaning", ""))
            if type(policy) is dict else False,
            "closeout write policy does not scope GC-07 ToolResultRecord durability")

    permitted = contract.get("permitted_edits")
    require(type(permitted) is list and len(permitted) == len(EXPECTED_PERMITTED_EDITS),
            "closeout permitted edit count mismatch")
    permitted_keys: list[tuple[str, str]] = []
    if type(permitted) is list:
        for row in permitted:
            key = _permitted_edit_key(row)
            if key[0] == "exact":
                matching_patterns = [
                    pattern for pattern in EXPECTED_FORBIDDEN_WRITE_PATTERNS
                    if fnmatch.fnmatchcase(key[1], pattern)
                ]
                if key[1] in EXPECTED_CORDIS_PROJECTION_CONTROLLED_EXCEPTIONS:
                    matching_patterns = [
                        pattern for pattern in matching_patterns
                        if pattern != "v29/cordis/**"
                    ]
                require(not matching_patterns,
                        f"closeout permitted edit intersects forbidden frozen surface: {key[1]}")
            require(type(row.get("protected_by")) is str and bool(row.get("protected_by")),
                    f"closeout permitted edit lacks protection command: {key[1]}")
            require(type(row.get("reason")) is str and bool(row.get("reason")),
                    f"closeout permitted edit lacks reason: {key[1]}")
            reason = str(row.get("reason", ""))
            if key[1] in GC08_ADVANCE_WRITER_SCOPED_PATHS:
                require("existing/versioned advance writer" in reason,
                        f"GC-08 projection edit does not require the versioned advance writer: {key[1]}")
                require("effects" in reason and "runs" in reason
                        and ("must not" in reason or "forbidden" in reason),
                        f"GC-08 projection edit does not forbid direct effects/runs writes: {key[1]}")
            if key[1] in OA_EXPIRY_OP33_SCOPED_PATHS:
                require("op33" in reason and "approval checkpoint" in reason,
                        f"OA-EXPIRY-002 edit is not scoped to the op33 approval checkpoint: {key[1]}")
                require("fail-closed" in reason or "fail closed" in reason,
                        f"OA-EXPIRY-002 edit does not require fail-closed behavior: {key[1]}")
                require("permit" in reason.lower() and "custody" in reason.lower()
                        and "clock" in reason.lower()
                        and ("must not" in reason or "must remain" in reason),
                        f"OA-EXPIRY-002 edit does not prohibit permit/custody/clock semantic drift: {key[1]}")
            if key[1] in GC06_PROCESS_SCOPED_PATHS:
                require("ProcessInvokeExecutor" in reason
                        and "real native process execution" in reason
                        and "trusted-root admission" in reason
                        and "response frame validation" in reason,
                        f"GC-06 process edit is not scoped to vendored ProcessInvokeExecutor execution: {key[1]}")
                lowered_reason = reason.lower()
                require("generated v25 sources" in lowered_reason
                        and "permit" in lowered_reason and "custody" in lowered_reason
                        and "clock" in lowered_reason
                        and ("must not" in lowered_reason or "must remain" in lowered_reason),
                        f"GC-06 process edit does not prohibit generated-v25/permit/custody/clock semantic drift: {key[1]}")
            if key[1] in GC06_TOOLCHAIN_SCOPED_PATHS:
                require("v25-process path dependency" in reason and "lock digest" in reason,
                        f"GC-06 toolchain edit is not scoped to v25-process dependency/lock-digest maintenance: {key[1]}")
                lowered_reason = reason.lower()
                require("dependency policy" in lowered_reason
                        and "must not be relaxed" in lowered_reason,
                        f"GC-06 toolchain edit does not prohibit other dependency-policy relaxation: {key[1]}")
            if key[1] in GC07_TOOL_RESULT_SCOPED_PATHS:
                require("guard-local append/fsync" in reason
                        and "PG pending promotion" in reason
                        and "same transaction" in reason
                        and "crash recovery/quarantine" in reason,
                        f"GC-07 tool-result edit is not scoped to durable ToolResultRecord lifecycle: {key[1]}")
                lowered_reason = reason.lower()
                require("permit" in lowered_reason and "custody" in lowered_reason
                        and "clock" in lowered_reason
                        and ("must not" in lowered_reason or "must remain" in lowered_reason),
                        f"GC-07 tool-result edit does not prohibit permit/custody/clock semantic drift: {key[1]}")
                require("must not forge responses" in lowered_reason,
                        f"GC-07 tool-result edit does not forbid forged responses: {key[1]}")
            permitted_keys.append(key)
    require_equal(permitted_keys, EXPECTED_PERMITTED_EDITS, "closeout permitted edit set")
    require_equal(contract.get("frozen_evidence", {}).get("g1", {}).get("execution_sha256"),
                  "f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978",
                  "G1 execution SHA preservation")

    vocab = contract.get("vocabularies")
    require(type(vocab) is dict, "contract v2 lacks layered vocabularies")
    require_equal(sorted(vocab), ["cordis_command", "exec_obligation_wire", "receipt_storage"],
                  "vocabulary layer set")

    cordis = vocab.get("cordis_command", {})
    require_equal(cordis.get("outcome_classes"), ["command", "claim", "success", "failure", "unknown"],
                  "Cordis command outcome-class vocabulary")
    require_equal(cordis.get("command_kinds"), ["command_install", "command_reconcile", "command_dispose"],
                  "Cordis command-kind vocabulary")
    require("tool_call" in (cordis.get("effect_kinds") or []), "Cordis effect vocabulary lacks tool_call")
    require_equal(cordis.get("terminal_outcome_labels"), ["succeeded", "failed", "not_sent", "unknown"],
                  "Cordis terminal outcome labels")

    wire = vocab.get("exec_obligation_wire", {})
    require_equal(wire.get("response_dispositions"), WIRE_DISPOSITIONS,
                  "exec wire disposition vocabulary")
    require(wire.get("closed") is True, "exec wire disposition set is not closed")
    require("invalid" not in (wire.get("response_dispositions") or []),
            "exec wire uses forbidden invalid disposition")
    require("claimed" not in (wire.get("response_dispositions") or []),
            "exec wire conflates claimed lifecycle state with a disposition")
    require("deferred" not in (wire.get("response_dispositions") or []),
            "exec wire conflates deferred vector status with a disposition")
    non_dispositions = wire.get("non_disposition_tokens", {})
    require_equal(sorted(non_dispositions), ["claimed", "deferred", "invalid"],
                  "non-disposition token declarations")
    methods = wire.get("methods", {})
    require_equal(len(methods.get("external_obligation_service") or []), 16,
                  "ExternalObligationService method count")
    require_equal(len(methods.get("ledger_port") or []), 7, "LedgerPort method count")
    require_equal(len(methods.get("owner_ledger_port") or []), 4, "OwnerLedgerPort method count")

    refusal = wire.get("zero_write_refusal_error_object", {})
    require(refusal.get("zero_write") is True, "refusal object is not declared zero-write")
    require(refusal.get("no_disposition") is True, "refusal object does not forbid disposition")
    require(refusal.get("invalid_disposition_forbidden") is True,
            "refusal object does not forbid invalid")
    require("disposition" in (refusal.get("forbidden_keys") or []),
            "refusal object does not list disposition as a forbidden key")
    require_equal(refusal.get("category_error_codes"), {
        "malformed": "invalid_args",
        "policy_mismatch": "policy_mismatch",
        "not_found_or_denied": "not_found_or_denied",
        "permission_denied": "permission_denied",
    }, "zero-write refusal category mapping")

    receipt = vocab.get("receipt_storage", {})
    require_equal(receipt.get("durably_stored_request_result_dispositions"), ["committed"],
                  "receipt storage durable disposition vocabulary")
    require_equal(receipt.get("derived_not_stored_dispositions"), ["replay", "conflict", "stale", "unknown"],
                  "receipt storage derived disposition vocabulary")
    require_equal(receipt.get("forbidden_legacy_storage_tokens"), ["claimed", "deferred", "invalid"],
                  "receipt storage forbidden legacy tokens")
    require(receipt.get("zero_write_refusals_have_no_row_and_no_disposition") is True,
            "receipt storage does not exclude zero-write refusal rows")

    replay = contract.get("replay_identity")
    require(type(replay) is dict, "contract v2 lacks replay identity")
    require_equal(replay.get("tuple"), ["session_user", "request_key", "method", "strict_canonical_payload"],
                  "replay identity tuple")
    require(replay.get("method_aware") is True, "replay identity is not method-aware")
    require(replay.get("method_aware_is_successor_semantics") is True,
            "method-aware replay is not identified as successor semantics")
    require(replay.get("principal_binding") == "session_user", "replay principal is not session_user")
    require(replay.get("jsonb_normalization_is_not_identity") is True,
            "replay identity does not reject jsonb normalization")

    strict = contract.get("strict_canonical_json")
    require(type(strict) is dict, "contract v2 lacks strict canonical JSON rules")
    require(strict.get("jsonb_normalization_must_not_mask_input_bytes") is True,
            "strict canonical rules do not prohibit jsonb masking")
    timing = str(strict.get("validation_timing", ""))
    require("before" in timing and "jsonb" in timing,
            "strict canonical validation is not required before digest/jsonb")
    rejections = set(strict.get("rejections") or [])
    for token in {
        "duplicate_object_keys", "object_keys_not_in_utf8_byte_order", "floating_point_numbers",
        "exponent_numbers", "unsafe_integers_outside_53_bit_safe_range",
        "alternate_or_unnecessary_escape_forms", "lone_surrogates", "noncanonical_bytes",
    }:
        require(token in rejections, f"strict canonical rejection missing {token}")

    mapping = contract.get("wire_result_mapping", {})
    require_equal(mapping.get("identity_conflict", {}).get("disposition"), "conflict",
                  "identity-conflict wire mapping")
    require_equal(mapping.get("stale_generation", {}).get("disposition"), "stale",
                  "stale-generation wire mapping")
    require_equal(mapping.get("illegal_state", {}).get("disposition"), "stale",
                  "illegal-state wire mapping")
    require_equal(mapping.get("unconfirmed_commit", {}).get("disposition"), "unknown",
                  "unconfirmed-commit wire mapping")
    require_equal(mapping.get("approval_invalid_after_admission", {}).get("disposition"), "committed",
                  "approval_invalid durable-result mapping")

    truth = contract.get("implementation_truth", {})
    require(truth.get("production_semantics_changed") is False,
            "contract must not claim production semantics changed")
    require(truth.get("vector_lanes_implemented") is False,
            "contract must not claim vector lanes implemented")
    require(truth.get("sql_changed") is False, "contract must not claim SQL changed")
    require(truth.get("current_sql_is_not_compliant_with_this_successor") is True,
            "contract must record current SQL non-compliance")
    require(len(truth.get("known_current_sql_divergences") or []) >= 4,
            "current SQL divergence list is incomplete")

    amendment_ref = contract.get("vector_freeze_amendment", {})
    require_equal(amendment_ref.get("path"), str(MANIFEST_PATH), "contract amendment path")
    require_equal(amendment_ref.get("schema"), MANIFEST_SCHEMA, "contract amendment schema")
    require_equal(amendment_ref.get("counts"), EXPECTED_COUNTS, "contract amendment count declaration")
    require_equal(amendment_ref.get("gc05_claim"), "in_progress_partial_not_pass",
                  "contract GC-05 status claim")

    require_equal(manifest.get("successor_contract"), {"path": str(CONTRACT_PATH), "schema": CONTRACT_SCHEMA},
                  "manifest successor contract ref")
    require_equal(manifest.get("counts"), EXPECTED_COUNTS, "manifest count declaration")
    require_equal(manifest.get("execution_truth", {}).get("gc05_claim"), "in_progress_partial_not_pass",
                  "manifest GC-05 status claim")
    require(manifest.get("execution_truth", {}).get("vector_lanes_implemented") is False,
            "manifest must not claim implemented lanes")
    require(manifest.get("execution_truth", {}).get("pass_claim_forbidden") is True,
            "manifest does not forbid a pass claim")

    source_freeze = manifest.get("source_freeze", {})
    require(source_freeze.get("g0_vectors_are_immutable") is True,
            "manifest does not declare G0 vectors immutable")
    g0_manifest_ref = source_freeze.get("g0_manifest", {})
    g0_manifest_file = root / G0_MANIFEST_PATH
    require_equal(g0_manifest_ref.get("path"), str(G0_MANIFEST_PATH), "G0 manifest path pin")
    require(g0_manifest_file.is_file(), "G0 vector manifest file missing")
    require(g0_manifest_ref.get("sha256") == _sha256_file(g0_manifest_file),
            "G0 manifest sha256 mismatch")
    g0_document = _load_json(g0_manifest_file)
    g0_file_rows = g0_document.get("files") if type(g0_document) is dict else None
    require(type(g0_file_rows) is list, "G0 manifest files are not a list")
    g0_file_sha = {
        row.get("path"): row.get("sha256")
        for row in (g0_file_rows or [])
        if type(row) is dict
    }
    g0_vector_rows = g0_document.get("vectors") if type(g0_document) is dict else None
    require(type(g0_vector_rows) is list, "G0 manifest vectors are not a list")
    g0_vector_index = {
        row.get("vector_id"): row
        for row in (g0_vector_rows or [])
        if type(row) is dict and type(row.get("vector_id")) is str
    }

    family_refs = source_freeze.get("family_files")
    require(type(family_refs) is list and len(family_refs) == 2,
            "manifest must pin exactly the ES and OA family files")
    family_ref_by_family = {row.get("family"): row for row in family_refs if type(row) is dict}
    source_vectors: dict[str, tuple[str, dict[str, Any]]] = {}
    actual_family_sha: dict[str, str] = {}
    for family, path in (("ES", ES_PATH), ("OA", OA_PATH)):
        file_path = root / path
        require(file_path.is_file(), f"family file missing: {path}")
        actual_sha = _sha256_file(file_path)
        actual_family_sha[family] = actual_sha
        ref = family_ref_by_family.get(family, {})
        require_equal(ref.get("path"), str(path), f"{family} family file path pin")
        require(ref.get("sha256") == actual_sha,
                f"family file sha256 mismatch for {family}: recorded {ref.get('sha256')!r}, actual {actual_sha!r}")
        require(g0_file_sha.get(str(path)) == actual_sha,
                f"family file sha256 mismatch for {family} against the frozen G0 manifest")
        document = _load_json(file_path)
        require_equal(document.get("family"), family, f"{family} family document family")
        vectors = document.get("vectors")
        require(type(vectors) is list, f"{family} family vectors are not a list")
        for vector in vectors:
            vid = vector.get("vector_id") if type(vector) is dict else None
            require(type(vid) is str and vid.startswith(family + "-"),
                    f"{family} family contains a malformed vector id")
            require(vid not in source_vectors, f"duplicate vector id in frozen source: {vid}")
            recomputed = _g0_vector_digest(vector)
            require(vector.get("vector_digest") == recomputed,
                    f"vector digest mismatch in frozen source for {vid}")
            g0_entry = g0_vector_index.get(vid)
            require(type(g0_entry) is dict, f"vector digest mismatch for {vid}: missing frozen G0 manifest entry")
            require(g0_entry.get("vector_digest") == recomputed,
                    f"vector digest mismatch for {vid} against the frozen G0 manifest")
            require_equal(g0_entry.get("file"), str(path), f"{vid} frozen G0 manifest family file")
            source_vectors[vid] = (family, vector)

    rows = manifest.get("vectors")
    require(type(rows) is list, "manifest vectors are not a list")
    if type(rows) is not list:
        rows = []
    ids = [row.get("vector_id") if type(row) is dict else None for row in rows]
    duplicate_ids = sorted({vid for vid in ids if type(vid) is str and ids.count(vid) > 1})
    require(not duplicate_ids, f"duplicate vector id in amendment manifest: {duplicate_ids[0] if duplicate_ids else ''}")

    row_by_id = {row.get("vector_id"): row for row in rows if type(row) is dict and type(row.get("vector_id")) is str}

    # Deferred rows are a first-class registration obligation.  Check them before the
    # generic exact-set test so deletion or silent reclassification cannot masquerade
    # as an ordinary missing row.
    for vid, targets in DEFERRED_VECTORS.items():
        row = row_by_id.get(vid)
        if row is None:
            raise ContractValidationError(f"deferred vector silently dropped or unmarked: {vid}")
        deferral = row.get("deferral")
        if not (
            row.get("g3_requirement") == "deferred"
            and type(deferral) is dict
            and deferral.get("status") == "not_applicable_for_g3"
            and deferral.get("deferred_to") == targets
            and deferral.get("must_not_be_silently_dropped") is True
            and row.get("binding") is None
        ):
            raise ContractValidationError(f"deferred vector silently dropped or unmarked: {vid}")
        checks += 1

    unknown = sorted(vid for vid in ids if type(vid) is str and vid not in source_vectors)
    require(not unknown, f"unknown vector id in amendment manifest: {unknown[0] if unknown else ''}")
    expected_ids = set(source_vectors)
    actual_ids = {vid for vid in ids if type(vid) is str}
    missing = sorted(expected_ids - actual_ids)
    require(not missing, f"missing vector id in amendment manifest: {missing[0] if missing else ''}")
    require(len(rows) == EXPECTED_COUNTS["total"], "amendment manifest does not contain exactly 23 rows")
    require(actual_ids == expected_ids, "amendment manifest vector ID set is not exact")

    lanes = manifest.get("lane_definitions")
    require(type(lanes) is dict, "manifest lane definitions are missing")

    required_count = deferred_count = oa_required = 0
    family_counts = {"ES": 0, "OA": 0}
    for row in rows:
        vid = row["vector_id"]
        family, source_vector = source_vectors[vid]
        family_counts[family] += 1
        require_equal(row.get("family"), family, f"{vid} family")
        expected_file = str(ES_PATH if family == "ES" else OA_PATH)
        require_equal(row.get("family_file"), expected_file, f"{vid} family file path")
        require(row.get("family_file_sha256") == actual_family_sha[family],
                f"family file sha256 mismatch for vector row {vid}")
        recomputed = _g0_vector_digest(source_vector)
        require(row.get("vector_digest") == recomputed,
                f"vector digest mismatch for {vid}: manifest {row.get('vector_digest')!r}, recomputed {recomputed!r}")
        require_equal(row.get("successor_contract_ref"),
                      {"path": str(CONTRACT_PATH), "schema": CONTRACT_SCHEMA},
                      f"{vid} successor contract ref")
        lane = row.get("planned_operation_lane")
        require(type(lane) is str and lane in lanes, f"{vid} planned operation lane is not defined")
        binding = row.get("binding")
        if row.get("g3_requirement") == "required":
            required_count += 1
            if family == "OA":
                oa_required += 1
            if type(binding) is not dict:
                raise ContractValidationError(f"required vector missing binding: {vid}")
            checks += 1
            require_equal(binding.get("operation_lane"), lane, f"{vid} binding lane")
            require_equal(binding.get("required_evidence_dimensions"), EVIDENCE_DIMENSIONS,
                          f"{vid} binding evidence dimensions")
            if vid in G1_REUSE_VECTORS:
                require_equal(binding.get("binding_type"), "g1_reuse", f"{vid} binding type")
                require_equal(binding.get("implementation_status"), "g1_passed_g3_reuse_planned",
                              f"{vid} G1 reuse implementation status")
                require_equal(binding.get("g1_operation_binding"),
                              source_vector.get("harness_input", {}).get("operation_binding"),
                              f"{vid} must reuse the exact G1 operation binding")
            else:
                require_equal(binding.get("binding_type"), "planned_g3_operation", f"{vid} binding type")
                require_equal(binding.get("implementation_status"), "planned_not_implemented",
                              f"{vid} planned implementation status")
                require(type(binding.get("planned_operation")) is str and bool(binding.get("planned_operation")),
                        f"{vid} planned operation is missing")
                require_equal(binding.get("planned_runner_identity"), "v29-g3-oa-es-vector-runner-v1",
                              f"{vid} planned runner identity")
            require(row.get("deferral") is None, f"required vector {vid} must not carry deferral metadata")
        elif row.get("g3_requirement") == "deferred":
            deferred_count += 1
            require(vid in DEFERRED_VECTORS, f"unexpected deferred vector {vid}")
        else:
            raise ContractValidationError(f"vector {vid} has unknown g3_requirement")

        obligation = row.get("evidence_obligation")
        require(type(obligation) is dict, f"{vid} evidence obligation is missing")
        expected = source_vector.get("expected", {})
        require(obligation.get("assertions_sha256") == _evidence_obligation_digest(expected.get("assertions")),
                f"{vid} assertion obligation digest mismatch")
        require(obligation.get("forbidden_sha256") == _evidence_obligation_digest(expected.get("forbidden")),
                f"{vid} forbidden obligation digest mismatch")
        require_equal(obligation.get("writes_expectation"), expected.get("writes"),
                      f"{vid} writes evidence obligation")
        require_equal(obligation.get("external_io_count_expectation"), expected.get("external_io_count"),
                      f"{vid} external-IO evidence obligation")
        require_equal(obligation.get("expected_disposition"), expected.get("disposition"),
                      f"{vid} disposition evidence obligation")
        require_equal(obligation.get("expected_error_code"), expected.get("error_code"),
                      f"{vid} error-code evidence obligation")
        require_equal(obligation.get("actual_evidence_status"), "not_executed_in_this_stage",
                      f"{vid} must not claim execution evidence")

    require_equal(required_count, EXPECTED_COUNTS["required"], "required vector count")
    require_equal(deferred_count, EXPECTED_COUNTS["deferred"], "deferred vector count")
    require_equal(oa_required, EXPECTED_COUNTS["oa_required"], "required OA vector count")
    require_equal(family_counts, {"ES": EXPECTED_COUNTS["es_total"], "OA": EXPECTED_COUNTS["oa_total"]},
                  "family vector counts")
    return checks


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    try:
        checks = validate(root)
    except ContractValidationError as exc:
        print(f"[failed] v29 g3 contract v2 validation: {exc}", file=sys.stderr)
        return 1
    print(f"[passed] v29 g3 contract v2 validation; cases={checks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
