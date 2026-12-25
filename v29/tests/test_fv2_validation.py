#!/usr/bin/env python3
"""Standalone offline checks for foundation-v2 validation tooling.

No database, provider, pytest, package-manager, or network I/O.  Negative cases
use in-memory documents or temporary mutated copies; repository candidate
skeletons and historical evidence are never overwritten.
"""
from __future__ import annotations

import ast
import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator  # noqa: E402

from v29.validation.artifact_keys import (  # noqa: E402
    EMBEDDED_STEP5_KEY,
    SCOPE_MATRIX_KEY,
    SECTION10_KEY,
    assess_delimited_section_bytes,
    assess_delimited_section_key,
    assess_embedded_step,
    assess_embedded_step_key,
    extract_embedded_step_bytes,
    extract_python_string_assignment,
    sha256_bytes,
)
from v29.validation.fv2_core import (  # noqa: E402
    ACCEPTANCE_SCHEMA,
    EVIDENCE_SCHEMA,
    INDEX_SCHEMA,
    MANIFEST_SCHEMA,
    SCHEMA_FILES,
    SCHEMA_ROOT,
    SELF_DIGEST_FIELD,
    SchemaResolutionError,
    assemble_c2_input_bundle,
    canonical_domain_digest,
    load_json_document,
    run_packaging_negative_matrix,
    load_local_schema_context,
    load_schema_documents,
    validate_candidate_skeletons,
    validate_document,
    validate_document_file,
    validate_document_set,
    validate_schema_family,
)
from v29.validation import fv2_core as core  # noqa: E402
from v29.validation import fv2_validator as validator_cli  # noqa: E402

CASES = 0
ZERO_DIGEST = "0" * 64
ONE_DIGEST = "1" * 64

SCHEMA_DOCUMENTS, REGISTRY = load_local_schema_context(SCHEMA_ROOT)
ERROR_VALIDATOR = Draft202012Validator(SCHEMA_DOCUMENTS["fv2-validation-error-v1.schema.json"], registry=REGISTRY)
MANIFEST_SKELETON = load_json_document(ROOT / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json")
ACCEPTANCE_SKELETON = load_json_document(ROOT / "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json")
INDEX_SKELETON = load_json_document(ROOT / "v29/validation/candidate/recomputable-evidence-index.skeleton.json")
# In-memory correction-test adaptation only: the immutable c1 skeleton is never
# rewritten, but positive schema tests rebind current implementation-file digests
# to the corrected scoped implementation bytes.  The repository artifact itself is
# separately asserted to fail closed on this intentional drift.
for _binding in INDEX_SKELETON.get("artifact_bindings", []):
    if _binding.get("path") in {
        "v29/migrations.py",
        "v29/tests/test_contracts.py",
        "v29/tests/test_session.py",
    }:
        _actual_input_digest = sha256_bytes((ROOT / _binding["path"]).read_bytes())
        _binding["current_digest"]["value"] = _actual_input_digest
        _binding["expected_digest"]["value"] = _actual_input_digest
    elif _binding.get("path") == "v29/README.md":
        # Preserve the skeleton's intentionally stale expected digest while binding
        # its observed current bytes to the repository's latest README.
        _binding["current_digest"]["value"] = sha256_bytes((ROOT / "v29/README.md").read_bytes())


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def digest_ref(status: str = "placeholder_non_evidence", value: str | None = None, kind: str = "unspecified") -> dict[str, Any]:
    return {"algorithm": "sha256", "kind": kind, "status": status, "value": value}


def fixed_digest(value: str, kind: str = "raw_bytes") -> dict[str, Any]:
    return digest_ref("fixed", value, kind)


def validate(doc: Mapping[str, Any], schema_id: str, *, root: Path = ROOT):
    return validate_document(doc, schema_id, registry=REGISTRY, schema_documents=SCHEMA_DOCUMENTS, root=root)


def error_codes(result) -> set[str]:
    return {error.get("code") for error in result.errors}


def check_structured_errors(result, label: str) -> None:
    check(result.credit_emitted is False, label + ": credit flag is not false")
    check(bool(result.errors), label + ": no structured errors")
    for error in result.errors:
        json.dumps(error, ensure_ascii=False, sort_keys=True)
        check(error.get("credit_emitted") is False, label + ": nested error credit flag is not false")
        check(ERROR_VALIDATOR.is_valid(error), label + ": error object does not conform to validation-error schema")


def expect_document_error(document: Mapping[str, Any], schema_id: str, code: str, label: str):
    result = validate(document, schema_id)
    check(not result.valid, label + ": invalid document accepted")
    check(code in error_codes(result), label + f": expected {code}, got " + json.dumps(sorted(error_codes(result))))
    check_structured_errors(result, label)
    return result


def mutate_copy(document: Mapping[str, Any], mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    mutated = copy.deepcopy(document)
    mutate(mutated)
    return mutated


def minimal_evidence_document() -> dict[str, Any]:
    return {
        "schema_id": EVIDENCE_SCHEMA,
        "v": 1,
        "domain": "v29.foundation-v2.evidence.v1",
        "profile_id": "foundation-v2",
        "artifact_kind": "receipt",
        "artifact_status": "skeleton_non_evidence",
        "evidence_id": "fv2-validation-test-evidence",
        "manifest_ref": {
            "baseline_id": "v29-foundation-baseline-v2",
            "manifest_id": "v29-foundation-baseline-v2-manifest-candidate",
            "manifest_digest": digest_ref(),
        },
        "evidence_class": "static_validation",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False},
        "run": {
            "run_id": None,
            "started_at": None,
            "finished_at": None,
            "command": ["uv", "run", "--frozen", "python", "v29/tests/test_fv2_validation.py"],
            "target_class": "static_offline",
            "network_policy": "forbidden",
            "database_policy": "none",
        },
        "input_identity": {
            "git_commit": None,
            "git_tree": None,
            "worktree_digest": digest_ref(),
            "input_bundle_digest": digest_ref(),
        },
        "harness_identity": {
            "runner_id": None,
            "implementation_status": "not_applicable",
            "digest": digest_ref(),
            "availability": "not_applicable",
        },
        "result": {
            "verdict": "not_run",
            "counts": {},
            "claim_limits": ["not_owner_signoff", "not_gate_pass", "not_foundation_v2_credit", "not_g2_plus_credit"],
        },
        "artifact_bindings": [],
        "payload": {},
        "evidence_digest": digest_ref(),
    }


def check_schema_registry_fail_closed() -> None:
    documents = load_schema_documents()
    check(set(documents) == set(SCHEMA_FILES), "local schema registry does not contain exactly the repository schema files")
    check(validate_schema_family(documents) == [], "repository schema family does not meta-validate")

    def expect_load_failure(label: str, mutate: Callable[[Path], None]) -> None:
        with tempfile.TemporaryDirectory() as temp_name:
            temp_root = Path(temp_name)
            for filename in SCHEMA_FILES:
                shutil.copy2(SCHEMA_ROOT / filename, temp_root / filename)
            mutate(temp_root)
            try:
                load_local_schema_context(temp_root)
            except SchemaResolutionError as exc:
                check(bool(str(exc)), label + ": empty schema-resolution failure")
            else:
                raise AssertionError(label + ": absent local schema reference accepted")

    expect_load_failure("missing common schema", lambda temp_root: (temp_root / "fv2-common-v1.schema.json").unlink())

    def absent_local_ref(temp_root: Path) -> None:
        path = temp_root / "fv2-baseline-manifest-v1.schema.json"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("fv2-common-v1.schema.json#/$defs/nonempty_string", "absent-local.schema.json#/$defs/nonempty_string", 1), encoding="utf-8")

    expect_load_failure("absent relative schema reference", absent_local_ref)

    def remote_ref(temp_root: Path) -> None:
        path = temp_root / "fv2-baseline-manifest-v1.schema.json"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("fv2-common-v1.schema.json#/$defs/nonempty_string", "https://example.invalid/remote.schema.json#/$defs/nonempty_string", 1), encoding="utf-8")

    expect_load_failure("URL-shaped remote schema reference", remote_ref)

    def absent_local_fragment(temp_root: Path) -> None:
        path = temp_root / "fv2-baseline-manifest-v1.schema.json"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("fv2-common-v1.schema.json#/$defs/nonempty_string", "fv2-common-v1.schema.json#/$defs/absent_fragment", 1), encoding="utf-8")

    expect_load_failure("absent local schema fragment", absent_local_fragment)

    with tempfile.TemporaryDirectory() as temp_name:
        temp_repo = Path(temp_name)
        schema_dir = temp_repo / "v29/validation/schemas"
        schema_dir.mkdir(parents=True)
        for filename in SCHEMA_FILES:
            if filename != "fv2-common-v1.schema.json":
                shutil.copy2(SCHEMA_ROOT / filename, schema_dir / filename)
        result = validate_document_file(
            ROOT / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json",
            MANIFEST_SCHEMA,
            root=temp_repo,
        )
        check(not result.valid, "missing local schema registry entry accepted through document-file validation")
        check("schema_resolution_failed" in error_codes(result), "missing local schema registry entry did not produce schema_resolution_failed")
        check_structured_errors(result, "missing local schema registry entry")


def check_candidate_skeletons_positive() -> None:
    payload = validate_candidate_skeletons(ROOT)
    # WI2 intentionally changes v29/migrations.py.  The immutable c1 skeleton is not
    # rewritten; validation must therefore report exactly that digest drift instead
    # of silently accepting either the historical skeleton or the modified input.
    check(payload["schema_family_valid"] is True, "schema family invalid during candidate validation")
    check(payload["credit_emitted"] is False, "candidate validation emitted credit")
    check(len(payload["documents"]) == 3, "candidate validation did not cover exactly three skeletons")
    check(all(document["valid"] for document in payload["documents"] if document["schema_id"] != INDEX_SCHEMA), "manifest/acceptance candidate skeleton invalid")
    acceptance = next(document for document in payload["documents"] if document["schema_id"] == ACCEPTANCE_SCHEMA)
    check(acceptance["details"]["acceptance_aggregate"]["aggregate_input_state"] == "not_proven", "acceptance skeleton aggregate is not explicitly not_proven")
    index = next(document for document in payload["documents"] if document["schema_id"] == INDEX_SCHEMA)
    check(not index["valid"] and {error["code"] for error in index["errors"]} == {"digest_mismatch"}, "immutable c1 index skeleton did not fail closed on intentional scoped implementation drift")
    check(index["details"]["state_counts"] == {"missing": 3, "not_attempted": 0, "stale": 1, "unrecomputable": 1}, "evidence-index explicit state counts mismatch")


def copy_candidate_validation_tree(temp_repo: Path) -> None:
    relative_files = [
        "v29/validation/schemas/fv2-baseline-manifest-v1.schema.json",
        "v29/validation/schemas/fv2-common-v1.schema.json",
        "v29/validation/schemas/fv2-evidence-v1.schema.json",
        "v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json",
        "v29/validation/schemas/fv2-recomputable-evidence-index-v1.schema.json",
        "v29/validation/schemas/fv2-validation-error-v1.schema.json",
        "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json",
        "v29/validation/schemas/fv2-historical-lineage-v1.schema.json",
        "v29/validation/schemas/fv2-owner-signoff-v1.schema.json",
        "v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json",
        "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json",
        "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json",
        "v29/validation/candidate/recomputable-evidence-index.skeleton.json",
        "docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md",
        "docs/reviews/v29-g1-conformance.md",
        "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md",
        "v29/README.md",
        "v29/migrations.py",
        "v29/g1_vector_runner.py",
        "v29/tests/test_contracts.py",
        "v29/tests/test_g1_vector_runner.py",
        "v29/tests/test_session.py",
    ]
    for relative in relative_files:
        destination = temp_repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, destination)


def check_candidate_role_binding() -> None:
    with tempfile.TemporaryDirectory() as temp_name:
        temp_repo = Path(temp_name)
        copy_candidate_validation_tree(temp_repo)
        acceptance_bytes = (temp_repo / "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json").read_bytes()
        (temp_repo / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json").write_bytes(acceptance_bytes)
        payload = validate_candidate_skeletons(temp_repo)
        check(payload["valid"] is False, "candidate-set role substitution accepted")
        check(any("wrong_schema" in {error.get("code") for error in document.get("errors", [])} for document in payload["documents"]), "candidate-set role substitution did not produce wrong_schema")
        check(payload["credit_emitted"] is False, "candidate-set role substitution emitted credit")

    with tempfile.TemporaryDirectory() as temp_name:
        temp_repo = Path(temp_name)
        copy_candidate_validation_tree(temp_repo)
        manifest_path = temp_repo / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["artifact_status"] = "candidate"
        manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        payload = validate_candidate_skeletons(temp_repo)
        check(payload["valid"] is False, "non-skeleton candidate command input accepted")
        check(any("schema_shape_invalid" in {error.get("code") for error in document.get("errors", [])} for document in payload["documents"]), "non-skeleton candidate command input did not produce schema_shape_invalid")


def check_malformed_values_fail_closed() -> None:
    for bad_value in ([], {}, None):
        document = minimal_evidence_document()
        document["evidence_class"] = bad_value
        expect_document_error(document, EVIDENCE_SCHEMA, "unrecognized_evidence_class", "malformed evidence_class " + type(bad_value).__name__)

        document = minimal_evidence_document()
        document["schema_id"] = bad_value
        expect_document_error(document, EVIDENCE_SCHEMA, "wrong_schema", "malformed schema_id " + type(bad_value).__name__)

        document = minimal_evidence_document()
        document["evidence_digest"]["status"] = bad_value
        result = validate(document, EVIDENCE_SCHEMA)
        check(not result.valid, "malformed digest status accepted: " + type(bad_value).__name__)
        check(bool(result.errors), "malformed digest status produced no structured error")
        check_structured_errors(result, "malformed digest status " + type(bad_value).__name__)

    for bad_value in ([], {}, None):
        evidence = minimal_evidence_document()
        evidence["manifest_ref"] = bad_value
        fix_self_digest(evidence, EVIDENCE_SCHEMA)
        suite = validate_document_set(
            [(evidence, EVIDENCE_SCHEMA, "malformed-manifest-ref")],
            registry=REGISTRY,
            schema_documents=SCHEMA_DOCUMENTS,
            root=ROOT,
        )
        check(suite["valid"] is False, "malformed manifest_ref accepted: " + type(bad_value).__name__)
        check(suite["credit_emitted"] is False, "malformed manifest_ref emitted credit")
        check(all(document["credit_emitted"] is False for document in suite["documents"]), "malformed manifest_ref document credit flag mismatch")
        check(all(bool(document["errors"]) for document in suite["documents"]), "malformed manifest_ref produced no structured document error")
        check(all(ERROR_VALIDATOR.is_valid(error) for document in suite["documents"] for error in document["errors"]), "malformed manifest_ref produced a non-conforming error object")


def check_sensitive_diagnostics_redacted() -> None:
    sentinel = "sk-SENSITIVE_SENTINEL-postgresql://user:password@example.invalid/db"
    document = minimal_evidence_document()
    document["schema_id"] = sentinel
    document["evidence_id"] = sentinel
    result = validate(document, EVIDENCE_SCHEMA)
    check(not result.valid, "sensitive wrong-schema input accepted")
    serialized = json.dumps(result.as_dict(), ensure_ascii=False, sort_keys=True)
    check(sentinel not in serialized, "sensitive sentinel echoed in validation result")
    check("SENSITIVE_SENTINEL" not in serialized, "sensitive sentinel fragment echoed in validation result")
    suite = validate_document_set(
        [(document, EVIDENCE_SCHEMA, "sensitive-wrong-schema")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    serialized_suite = json.dumps(suite, ensure_ascii=False, sort_keys=True)
    check(sentinel not in serialized_suite and "SENSITIVE_SENTINEL" not in serialized_suite, "sensitive sentinel echoed in document-set response")

    document = minimal_evidence_document()
    document["evidence_id"] = sentinel
    result = validate(document, EVIDENCE_SCHEMA)
    check(not result.valid, "sensitive evidence id accepted")
    serialized = json.dumps(result.as_dict(), ensure_ascii=False, sort_keys=True)
    check(sentinel not in serialized and "SENSITIVE_SENTINEL" not in serialized, "sensitive evidence id echoed in validation result")


def check_static_identity_negatives() -> None:
    for document, schema_id, name in (
        (MANIFEST_SKELETON, MANIFEST_SCHEMA, "manifest"),
        (minimal_evidence_document(), EVIDENCE_SCHEMA, "evidence profile"),
    ):
        positive = validate(document, schema_id)
        check(positive.valid, name + " positive document rejected: " + json.dumps(positive.as_dict(), sort_keys=True)[:2000])
        for field, value, code in (
            ("schema_id", "wrong-schema", "wrong_schema"),
            ("v", "1", "wrong_schema_version"),
            ("domain", "wrong.domain", "wrong_domain"),
            ("profile_id", "wrong-profile", "wrong_profile"),
        ):
            mutated = mutate_copy(document, lambda doc, field=field, value=value: doc.__setitem__(field, value))
            expect_document_error(mutated, schema_id, code, name + " wrong " + field)

    result = validate(minimal_evidence_document(), EVIDENCE_SCHEMA)
    check(result.valid, "minimal fv2 evidence profile positive rejected")
    wrong_version = mutate_copy(minimal_evidence_document(), lambda doc: doc.__setitem__("v", 2))
    expect_document_error(wrong_version, EVIDENCE_SCHEMA, "wrong_schema_version", "evidence integer wrong schema version")


def check_credit_matrix() -> None:
    valid_rows = (
        ("historical_regression", "none", "none"),
        ("current_regression", "candidate_input", "foundation-v2"),
        ("mechanism_evidence", "candidate_input", "foundation-v2"),
        ("static_validation", "candidate_input", "foundation-v2"),
        ("candidate_evidence", "candidate_input", "foundation-v2"),
    )
    for evidence_class, credit_class, scope in valid_rows:
        document = minimal_evidence_document()
        document["evidence_class"] = evidence_class
        document["credit"] = {"class": credit_class, "scope": scope, "transferable_to_g2_plus": False}
        result = validate(document, EVIDENCE_SCHEMA)
        check(result.valid, evidence_class + " valid credit matrix row rejected")

    bad_historical = minimal_evidence_document()
    bad_historical["evidence_class"] = "historical_regression"
    bad_historical["credit"] = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    expect_document_error(bad_historical, EVIDENCE_SCHEMA, "wrong_credit_class", "historical regression carrying candidate credit")

    bad_scope = minimal_evidence_document()
    bad_scope["evidence_class"] = "current_regression"
    bad_scope["credit"] = {"class": "candidate_input", "scope": "none", "transferable_to_g2_plus": False}
    expect_document_error(bad_scope, EVIDENCE_SCHEMA, "wrong_credit_class", "candidate-input evidence with wrong credit scope")

    unknown_evidence = minimal_evidence_document()
    unknown_evidence["evidence_class"] = "unknown_evidence"
    expect_document_error(unknown_evidence, EVIDENCE_SCHEMA, "unrecognized_evidence_class", "unknown evidence class")

    unknown_credit = minimal_evidence_document()
    unknown_credit["credit"]["class"] = "unknown_credit"
    expect_document_error(unknown_credit, EVIDENCE_SCHEMA, "unrecognized_credit_class", "unknown credit class")

    transferable = minimal_evidence_document()
    transferable["credit"]["transferable_to_g2_plus"] = True
    expect_document_error(transferable, EVIDENCE_SCHEMA, "wrong_credit_class", "G2+ transfer flag enabled")

    reserved = minimal_evidence_document()
    reserved["evidence_class"] = "current_gate_credit"
    reserved["credit"] = {"class": "current_gate_credit", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    expect_document_error(reserved, EVIDENCE_SCHEMA, "wrong_credit_class", "reserved current_gate_credit label in non-final evidence")

    acceptance = copy.deepcopy(ACCEPTANCE_SKELETON)
    acceptance["ordinary_regression_evidence"][0]["evidence_class"] = "mystery_class"
    expect_document_error(acceptance, ACCEPTANCE_SCHEMA, "unrecognized_evidence_class", "unknown evidence class in acceptance input")

    index = copy.deepcopy(INDEX_SKELETON)
    index["evidence_entries"][0]["evidence_class"] = "current_gate_credit"
    index["evidence_entries"][0]["credit"] = {"class": "current_gate_credit", "scope": "foundation-v2", "transferable_to_g2_plus": False}
    expect_document_error(index, INDEX_SCHEMA, "wrong_credit_class", "current_gate_credit embedded in pre-signoff evidence index")


def embedded_reference_parts() -> tuple[bytes, bytes, str]:
    source_bytes = (ROOT / "v29/migrations.py").read_bytes()
    source_text = source_bytes.decode("utf-8")
    step_source, failure = extract_python_string_assignment(source_text, "STEP5_SQL")
    check(failure is None and step_source is not None, "STEP5_SQL constant unavailable for embedded-step test")
    step_bytes, failures = extract_embedded_step_bytes(step_source or "")
    check(not failures and step_bytes is not None, "embedded step bytes unavailable for embedded-step test")
    positive = assess_embedded_step_key(ROOT)
    check(positive.ok and positive.expected_digest is not None, "live embedded-step assessment is not clean")
    return source_bytes, step_bytes, positive.expected_digest


def check_embedded_step_key_matrix() -> None:
    source_bytes, step_bytes, pin = embedded_reference_parts()
    registry_digest = sha256_bytes(step_bytes)
    positive = assess_embedded_step(
        source_bytes,
        expected_pin=pin,
        registry_present=True,
        registry_digest=registry_digest,
        registry_buffer=step_bytes,
        supplied_artifact_digest=registry_digest,
    )
    check(positive.ok, "embedded-step positive recomputation rejected: " + json.dumps([x.case for x in positive.failures]))

    def cases(assessment) -> set[str]:
        return {failure.case for failure in assessment.failures}

    missing_source = source_bytes.replace(b"-- v29-migration-step: 0005_runtime_projection", b"-- v29-migration-step: renamed_step", 1)
    missing = assess_embedded_step(missing_source, expected_pin=pin, registry_present=True, registry_digest=registry_digest, registry_buffer=step_bytes)
    check(not missing.ok and "registry_step_missing" in cases(missing), "embedded-step missing key negative not detected")

    altered = source_bytes.replace(b"CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime;", b"CREATE SCHEMA v29_obs_altered AUTHORIZATION v29_runtime;", 1)
    mismatch = assess_embedded_step(altered, expected_pin=pin, registry_present=True, registry_digest=registry_digest, registry_buffer=step_bytes)
    check(not mismatch.ok and "digest_mismatch" in cases(mismatch), "embedded-step digest mismatch negative not detected")

    file_digest = sha256_bytes(source_bytes)
    substituted = assess_embedded_step(source_bytes, expected_pin=pin, registry_present=True, registry_digest=registry_digest, registry_buffer=step_bytes, supplied_artifact_digest=file_digest)
    check(not substituted.ok and "ordinary_file_sha256_substituted" in cases(substituted), "ordinary file sha256 accepted as embedded-step digest")

    absent_registry = assess_embedded_step(source_bytes, expected_pin=pin, registry_present=False, registry_digest=None, registry_buffer=None)
    check(not absent_registry.ok and "registry_step_missing" in cases(absent_registry), "embedded-step missing registry step not detected")

    replaced_registry = assess_embedded_step(source_bytes, expected_pin=pin, registry_present=True, registry_digest=ZERO_DIGEST, registry_buffer=step_bytes)
    check(not replaced_registry.ok and "registry_step_replaced" in cases(replaced_registry), "embedded-step replaced registry digest not detected")

    uppercase = assess_embedded_step(source_bytes, expected_pin=pin, registry_present=True, registry_digest=registry_digest, registry_buffer=step_bytes, supplied_artifact_digest=registry_digest.upper())
    check(not uppercase.ok and "malformed_digest" in cases(uppercase), "uppercase embedded-step digest not rejected")

    nonhex = assess_embedded_step(source_bytes, expected_pin=pin, registry_present=True, registry_digest=registry_digest, registry_buffer=step_bytes, supplied_artifact_digest="z" * 64)
    check(not nonhex.ok and "malformed_digest" in cases(nonhex), "non-hex embedded-step digest not rejected")


def section10_mutations(data: bytes) -> dict[str, bytes]:
    lines = data.splitlines(keepends=True)
    begin_index = next(index for index, line in enumerate(lines) if line.startswith(b"<!-- BEGIN AUTHORITATIVE SECTION 10 SCHEMA TEXT"))
    end_index = next(index for index, line in enumerate(lines) if line == b"<!-- END AUTHORITATIVE SECTION 10 SCHEMA TEXT -->\n")
    body = b"".join(lines[begin_index + 1:end_index])
    mutated_body = b"X" + body[1:]
    reversed_lines = list(lines)
    reversed_lines[begin_index], reversed_lines[end_index] = reversed_lines[end_index], reversed_lines[begin_index]
    return {
        "begin_marker_missing": b"".join(lines[:begin_index] + lines[begin_index + 1:]),
        "end_marker_missing": b"".join(lines[:end_index] + lines[end_index + 1:]),
        "duplicate_markers": b"".join(lines[:begin_index + 1] + [lines[begin_index]] + lines[begin_index + 1:]),
        "end_marker_precedes_begin": b"".join(reversed_lines),
        "empty_body": lines[begin_index] + lines[end_index],
        "marker_digest_mismatch": b"".join(lines[:begin_index + 1]) + mutated_body + b"".join(lines[end_index:]),
    }


def check_delimited_section_key_matrix() -> None:
    data = (ROOT / "docs/reviews/v29-g1-conformance.md").read_bytes()
    positive = assess_delimited_section_bytes(SECTION10_KEY, data, sha256_bytes(b""))
    check(not positive.ok, "empty digest unexpectedly accepted as section10 digest")
    positive = assess_delimited_section_key(ROOT, SECTION10_KEY, "docs/reviews/v29-g1-conformance.md")
    check(positive.ok, "section10 positive recomputation rejected: " + json.dumps([x.case for x in positive.failures]))
    check(positive.digest == positive.marker_digest, "section10 recomputed digest differs from marker digest")

    for case, mutated in section10_mutations(data).items():
        assessment = assess_delimited_section_bytes(SECTION10_KEY, mutated)
        check(not assessment.ok and case in {failure.case for failure in assessment.failures}, "section10 negative not detected: " + case)

    file_digest = sha256_bytes(data)
    substituted = assess_delimited_section_bytes(SECTION10_KEY, data, file_digest)
    check(not substituted.ok and "whole_file_digest_substituted" in {failure.case for failure in substituted.failures}, "whole-file digest accepted as section10 digest")

    as_file = assess_delimited_section_key(ROOT, SECTION10_KEY, SECTION10_KEY)
    check(not as_file.ok and "key_read_as_file" in {failure.case for failure in as_file.failures}, "section10 key read as ordinary file path not rejected")

    scope_data = (ROOT / "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md").read_bytes()
    scope_positive = assess_delimited_section_key(ROOT, SCOPE_MATRIX_KEY, "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md")
    check(scope_positive.ok, "scope-matrix positive recomputation rejected")
    lines = scope_data.splitlines(keepends=True)
    begin_index = next(index for index, line in enumerate(lines) if line == b"```markdown\n")
    end_index = next(index for index, line in enumerate(lines) if index > begin_index and line == b"```\n")
    body = b"".join(lines[begin_index + 1:end_index])
    scope_cases = {
        "begin_marker_missing": b"".join(lines[:begin_index] + lines[begin_index + 1:]),
        "end_marker_missing": b"".join(lines[:end_index] + lines[end_index + 1:]),
        "duplicate_markers": b"".join(lines[:begin_index + 1] + [lines[begin_index]] + lines[begin_index + 1:]),
        "empty_body": lines[begin_index] + lines[end_index],
        "marker_digest_mismatch": b"".join(lines[:begin_index + 1]) + b"X" + body[1:] + b"".join(lines[end_index:]),
    }
    for case, mutated in scope_cases.items():
        assessment = assess_delimited_section_bytes(SCOPE_MATRIX_KEY, mutated)
        check(not assessment.ok and case in {failure.case for failure in assessment.failures}, "scope-matrix negative not detected: " + case)
    scope_file_substituted = assess_delimited_section_bytes(SCOPE_MATRIX_KEY, scope_data, sha256_bytes(scope_data))
    check(not scope_file_substituted.ok and "whole_file_digest_substituted" in {failure.case for failure in scope_file_substituted.failures}, "whole-file digest accepted as scope-matrix digest")


def check_manifest_non_file_key_validation() -> None:
    def raw_file_rule(document: dict[str, Any]) -> None:
        for artifact in document["artifact_keys"]:
            if artifact["key"] == SECTION10_KEY:
                artifact["recompute_rule"]["kind"] = "raw_file_sha256"
                return
        raise AssertionError("section10 key absent from manifest skeleton")

    result = expect_document_error(mutate_copy(MANIFEST_SKELETON, raw_file_rule), MANIFEST_SCHEMA, "non_file_key_read_as_file", "manifest non-file key using raw-file rule")
    check(result.credit_emitted is False, "manifest non-file key negative emitted credit")


def acceptance_mutated(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    return mutate_copy(ACCEPTANCE_SKELETON, mutate)


def check_acceptance_package_validation() -> None:
    positive = validate(ACCEPTANCE_SKELETON, ACCEPTANCE_SCHEMA)
    check(positive.valid, "acceptance skeleton rejected: " + json.dumps(positive.as_dict(), sort_keys=True)[:2000])
    check(positive.details["acceptance_aggregate"]["aggregate_input_state"] == "not_proven", "acceptance skeleton aggregate not not_proven")

    def remove_exclusion(document: dict[str, Any]) -> None:
        document["exclusions"] = [item for item in document["exclusions"] if item["code"] != "not_g2_plus_credit"]

    expect_document_error(acceptance_mutated(remove_exclusion), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "acceptance missing required exclusion")

    def rename_embedded_entry(document: dict[str, Any]) -> None:
        for entry in document["non_file_artifact_key_evidence"]:
            if entry["artifact_key"] == EMBEDDED_STEP5_KEY:
                entry["artifact_key"] = "v29/migrations.py#missing_step"
                return

    expect_document_error(acceptance_mutated(rename_embedded_entry), ACCEPTANCE_SCHEMA, "missing_digest_reference", "acceptance missing embedded-step evidence entry")

    def add_unknown_key(document: dict[str, Any]) -> None:
        extra = copy.deepcopy(document["non_file_artifact_key_evidence"][0])
        extra["artifact_key"] = "docs/reviews/other.md#unknown"
        document["non_file_artifact_key_evidence"].append(extra)

    expect_document_error(acceptance_mutated(add_unknown_key), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "acceptance unknown non-file key")

    def alter_negative_matrix(document: dict[str, Any]) -> None:
        for entry in document["non_file_artifact_key_evidence"]:
            if entry["artifact_key"] == SECTION10_KEY:
                entry["required_negative_cases"] = entry["required_negative_cases"][:-1]

    expect_document_error(acceptance_mutated(alter_negative_matrix), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "acceptance altered section10 negative matrix")

    def substitute_section_file_digest(document: dict[str, Any]) -> None:
        file_digest = sha256_bytes((ROOT / "docs/reviews/v29-g1-conformance.md").read_bytes())
        for entry in document["non_file_artifact_key_evidence"]:
            if entry["artifact_key"] == SECTION10_KEY:
                entry["artifact_digest"] = fixed_digest(file_digest)

    expect_document_error(acceptance_mutated(substitute_section_file_digest), ACCEPTANCE_SCHEMA, "digest_mismatch", "acceptance whole-file digest substituted for section digest")

    def substitute_embedded_file_digest(document: dict[str, Any]) -> None:
        file_digest = sha256_bytes((ROOT / "v29/migrations.py").read_bytes())
        for entry in document["non_file_artifact_key_evidence"]:
            if entry["artifact_key"] == EMBEDDED_STEP5_KEY:
                entry["artifact_digest"] = fixed_digest(file_digest)

    expect_document_error(acceptance_mutated(substitute_embedded_file_digest), ACCEPTANCE_SCHEMA, "digest_mismatch", "acceptance whole-file digest substituted for embedded-step digest")

    def close_key_without_digests(document: dict[str, Any]) -> None:
        for entry in document["non_file_artifact_key_evidence"]:
            if entry["artifact_key"] == EMBEDDED_STEP5_KEY:
                entry["closure_status"] = "closed"
                return

    expect_document_error(acceptance_mutated(close_key_without_digests), ACCEPTANCE_SCHEMA, "missing_digest_reference", "closed non-file-key entry lacks fixed digests")

    def wrong_scope_digest(document: dict[str, Any]) -> None:
        document["scope_matrix"]["canonical_digest"]["value"] = ZERO_DIGEST

    expect_document_error(acceptance_mutated(wrong_scope_digest), ACCEPTANCE_SCHEMA, "digest_mismatch", "acceptance wrong canonical scope digest")

    def wrong_snapshot_file_digest(document: dict[str, Any]) -> None:
        document["scope_matrix"]["snapshot_file_digest"]["value"] = ZERO_DIGEST

    expect_document_error(acceptance_mutated(wrong_snapshot_file_digest), ACCEPTANCE_SCHEMA, "digest_mismatch", "acceptance wrong current scope snapshot file digest")

    def wrong_report_digest(document: dict[str, Any]) -> None:
        document["mig_dryrun"]["public_report_digest"]["value"] = ZERO_DIGEST

    expect_document_error(acceptance_mutated(wrong_report_digest), ACCEPTANCE_SCHEMA, "digest_mismatch", "acceptance wrong retry report digest")

    def inconsistent_regression_availability(document: dict[str, Any]) -> None:
        for entry in document["ordinary_regression_evidence"]:
            if entry["availability"] == "missing_current":
                entry["artifact_digest"] = fixed_digest(ZERO_DIGEST)
                return

    expect_document_error(acceptance_mutated(inconsistent_regression_availability), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "missing-current regression evidence carrying fixed digest")

    def fixed_historical_without_digest(document: dict[str, Any]) -> None:
        for entry in document["ordinary_regression_evidence"]:
            if entry["availability"] == "fixed_historical":
                entry["artifact_digest"] = digest_ref("missing")
                return

    expect_document_error(acceptance_mutated(fixed_historical_without_digest), ACCEPTANCE_SCHEMA, "missing_digest_reference", "fixed-historical regression evidence lacks fixed digest")

    def false_statement(document: dict[str, Any]) -> None:
        document["statements"]["not_g2_plus_credit"] = False

    expect_document_error(acceptance_mutated(false_statement), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "acceptance false non-credit statement")

    def placeholder_in_candidate(document: dict[str, Any]) -> None:
        document["artifact_status"] = "candidate_input"

    expect_document_error(acceptance_mutated(placeholder_in_candidate), ACCEPTANCE_SCHEMA, "placeholder_in_evidence", "placeholder digest in non-skeleton acceptance input")


def index_mutated(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    return mutate_copy(INDEX_SKELETON, mutate)


def check_recomputable_index_validation() -> None:
    positive = validate(INDEX_SKELETON, INDEX_SCHEMA)
    check(positive.valid, "evidence-index skeleton rejected: " + json.dumps(positive.as_dict(), sort_keys=True)[:2000])
    check(positive.details["state_counts"]["stale"] == 1, "evidence-index explicit stale state absent")
    check(positive.details["state_counts"]["missing"] == 3, "evidence-index explicit missing state count mismatch")
    check(positive.details["state_counts"]["unrecomputable"] == 1, "evidence-index explicit unrecomputable state absent")

    def stale_equal(document: dict[str, Any]) -> None:
        binding = document["artifact_bindings"][0]
        check(binding["artifact_key"] == "v29/README.md", "test fixture mutation targeted wrong binding")
        binding["expected_digest"]["value"] = binding["current_digest"]["value"]

    expect_document_error(index_mutated(stale_equal), INDEX_SCHEMA, "digest_mismatch", "stale binding with equal expected/current digests")

    def wrong_current_file(document: dict[str, Any]) -> None:
        for binding in document["artifact_bindings"]:
            if binding["artifact_key"] == "v29/tests/test_contracts.py":
                binding["current_digest"]["value"] = ZERO_DIGEST

    expect_document_error(index_mutated(wrong_current_file), INDEX_SCHEMA, "digest_mismatch", "current file binding not matching local recomputation")

    def missing_with_result(document: dict[str, Any]) -> None:
        for entry in document["evidence_entries"]:
            if entry["recomputability_state"] == "missing":
                entry["result_binding"]["digest"] = fixed_digest(ZERO_DIGEST)
                return

    expect_document_error(index_mutated(missing_with_result), INDEX_SCHEMA, "schema_shape_invalid", "missing evidence state carrying fixed result digest")

    def recomputable_without_result(document: dict[str, Any]) -> None:
        for entry in document["evidence_entries"]:
            if entry["evidence_id"] == "ordinary-current-regression":
                entry["recomputability_state"] = "recomputable"
                entry["result_binding"]["digest"] = digest_ref()
                return

    expect_document_error(index_mutated(recomputable_without_result), INDEX_SCHEMA, "unrecomputable_input", "recomputable evidence lacks fixed result binding")

    def unrecomputable_without_limitation(document: dict[str, Any]) -> None:
        for entry in document["evidence_entries"]:
            if entry["recomputability_state"] == "unrecomputable":
                entry["limitations"] = []
                entry["harness_identity"]["availability"] = "in_tree"
                return

    expect_document_error(index_mutated(unrecomputable_without_limitation), INDEX_SCHEMA, "unrecomputable_input", "unrecomputable in-tree evidence lacks limitation")

    def wrong_summary(document: dict[str, Any]) -> None:
        document["stale_missing_unrecomputable_summary"]["missing"] = 99

    expect_document_error(index_mutated(wrong_summary), INDEX_SCHEMA, "schema_shape_invalid", "evidence-index summary count mismatch")

    def downstream_reference(document: dict[str, Any]) -> None:
        document["evidence_entries"][0]["artifact_refs"].append({"name": "future-signoff-artifact", "path": None, "digest": digest_ref()})

    expect_document_error(index_mutated(downstream_reference), INDEX_SCHEMA, "digest_cycle", "pre-signoff index references downstream signoff")

    def non_file_as_path(document: dict[str, Any]) -> None:
        for binding in document["artifact_bindings"]:
            if binding["artifact_key"] == SECTION10_KEY:
                binding["path"] = SECTION10_KEY
                return

    expect_document_error(index_mutated(non_file_as_path), INDEX_SCHEMA, "non_file_key_read_as_file", "evidence-index non-file key treated as ordinary path")

    def non_file_raw_file_rule(document: dict[str, Any]) -> None:
        for binding in document["artifact_bindings"]:
            if binding["artifact_key"] == SECTION10_KEY:
                binding["recompute_rule"]["kind"] = "raw_file_sha256"
                return

    expect_document_error(index_mutated(non_file_raw_file_rule), INDEX_SCHEMA, "non_file_key_read_as_file", "evidence-index non-file key using raw-file recomputation")

    def embedded_wrong_rule(document: dict[str, Any]) -> None:
        for binding in document["artifact_bindings"]:
            if binding["artifact_key"] == EMBEDDED_STEP5_KEY:
                binding["recompute_rule"]["kind"] = "delimited_section_sha256"
                return

    expect_document_error(index_mutated(embedded_wrong_rule), INDEX_SCHEMA, "schema_shape_invalid", "evidence-index embedded key using wrong recomputation rule")


    def not_attempted_with_result(document: dict[str, Any]) -> None:
        for entry in document["evidence_entries"]:
            if entry["evidence_id"] == "ordinary-current-regression":
                entry["recomputability_state"] = "not_attempted"
                entry["result_binding"]["digest"] = fixed_digest(ZERO_DIGEST)
                document["stale_missing_unrecomputable_summary"]["missing"] -= 1
                document["stale_missing_unrecomputable_summary"]["not_attempted"] += 1
                return

    expect_document_error(index_mutated(not_attempted_with_result), INDEX_SCHEMA, "schema_shape_invalid", "not-attempted evidence state carrying fixed result digest")

    def recomputable_without_rule(document: dict[str, Any]) -> None:
        for entry in document["evidence_entries"]:
            if entry["evidence_id"] == "ordinary-current-regression":
                entry["recomputability_state"] = "recomputable"
                entry["result_binding"]["digest"] = fixed_digest(ZERO_DIGEST)
                entry["recompute"]["kind"] = "none"
                entry["recompute"]["commands"] = []
                entry["recompute"]["rules"] = []
                document["stale_missing_unrecomputable_summary"]["missing"] -= 1
                return

    expect_document_error(index_mutated(recomputable_without_rule), INDEX_SCHEMA, "unrecomputable_input", "recomputable evidence has no recompute command or rule")


def isolated_index_for_key(artifact_key: str) -> dict[str, Any]:
    document = copy.deepcopy(INDEX_SKELETON)
    document["artifact_bindings"] = [binding for binding in document["artifact_bindings"] if binding["artifact_key"] == artifact_key]
    check(len(document["artifact_bindings"]) == 1, "isolated index fixture did not find requested binding")
    document["evidence_entries"] = []
    document["stale_missing_unrecomputable_summary"] = {"missing": 0, "not_attempted": 0, "stale": 0, "unrecomputable": 0}
    return document


def check_index_assessment_failure_propagation() -> None:
    data = (ROOT / "docs/reviews/v29-g1-conformance.md").read_bytes()
    mutated = section10_mutations(data)["marker_digest_mismatch"]
    with tempfile.TemporaryDirectory() as temp_name:
        temp_repo = Path(temp_name)
        target = temp_repo / "docs/reviews/v29-g1-conformance.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(mutated)
        document = isolated_index_for_key(SECTION10_KEY)
        result = validate(document, INDEX_SCHEMA, root=temp_repo)
        check(not result.valid, "index accepted current section binding despite marker digest verification failure")
        check("digest_mismatch" in error_codes(result), "index did not propagate section marker digest_mismatch; got " + json.dumps(sorted(error_codes(result))))
        check_structured_errors(result, "index section assessment failure propagation")

    positive_document = isolated_index_for_key(SECTION10_KEY)
    positive = validate(positive_document, INDEX_SCHEMA)
    check(positive.valid, "isolated positive section index binding rejected: " + json.dumps(positive.as_dict(), sort_keys=True)[:2000])


def check_embedded_step_alternate_root_fail_closed() -> None:
    positive = assess_embedded_step_key(ROOT)
    check(positive.ok, "embedded-step assessment rejected for the repository root")

    with tempfile.TemporaryDirectory() as temp_name:
        temp_repo = Path(temp_name)
        target = temp_repo / "v29/migrations.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "v29/migrations.py", target)
        assessment = assess_embedded_step_key(temp_repo)
        check(not assessment.ok, "alternate root embedded-step assessment mixed imported registry from another checkout")
        check("registry_root_mismatch" in {failure.case for failure in assessment.failures}, "alternate root did not produce registry_root_mismatch")

        document = isolated_index_for_key(EMBEDDED_STEP5_KEY)
        binding = document["artifact_bindings"][0]
        binding["binding_state"] = "current"
        embedded_digest = positive.digest
        binding["current_digest"] = fixed_digest(embedded_digest)
        binding["expected_digest"] = fixed_digest(embedded_digest)
        result = validate(document, INDEX_SCHEMA, root=temp_repo)
        check(not result.valid, "index accepted alternate-root embedded-step binding verified against another checkout")
        check("unrecomputable_input" in error_codes(result), "alternate-root embedded-step index failure did not propagate as unrecomputable_input; got " + json.dumps(sorted(error_codes(result))))
        check_structured_errors(result, "alternate-root embedded-step index failure")


def fix_self_digest(document: dict[str, Any], schema_id: str) -> None:
    field = SELF_DIGEST_FIELD[schema_id]
    material = {key: value for key, value in document.items() if key != field}
    value = canonical_domain_digest(document["domain"], material)
    document[field] = {"algorithm": "sha256", "kind": "canonical_domain", "status": "fixed", "value": value}


def check_digest_direction_and_cycles() -> None:
    bad_self_digest = copy.deepcopy(MANIFEST_SKELETON)
    bad_self_digest["manifest_digest"] = {"algorithm": "sha256", "kind": "canonical_domain", "status": "fixed", "value": ZERO_DIGEST}
    expect_document_error(bad_self_digest, MANIFEST_SCHEMA, "digest_mismatch", "manifest self digest does not match canonical recomputation")

    bad_self_digest_kind = copy.deepcopy(MANIFEST_SKELETON)
    bad_self_digest_kind["manifest_digest"] = {"algorithm": "sha256", "kind": "raw_bytes", "status": "fixed", "value": ZERO_DIGEST}
    expect_document_error(bad_self_digest_kind, MANIFEST_SCHEMA, "digest_mismatch", "manifest self digest uses wrong digest kind")

    manifest = copy.deepcopy(MANIFEST_SKELETON)
    fix_self_digest(manifest, MANIFEST_SCHEMA)
    evidence = minimal_evidence_document()
    evidence["manifest_ref"]["manifest_digest"] = fixed_digest(manifest["manifest_digest"]["value"], "canonical_domain")
    fix_self_digest(evidence, EVIDENCE_SCHEMA)
    suite = validate_document_set(
        [(manifest, MANIFEST_SCHEMA, "in-memory-manifest"), (evidence, EVIDENCE_SCHEMA, "in-memory-evidence")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(suite["valid"] is True, "acyclic manifest/evidence digest direction rejected: " + json.dumps(suite, sort_keys=True)[:2500])
    check(not suite["direction_errors"], "acyclic manifest/evidence produced direction errors")
    check(suite["digest_graph"]["nodes"] == 2, "digest graph did not contain both positive artifacts")

    mismatched_identity = copy.deepcopy(evidence)
    mismatched_identity["manifest_ref"]["manifest_id"] = "fv2-validation-test-manifest"
    identity_suite = validate_document_set(
        [(copy.deepcopy(manifest), MANIFEST_SCHEMA, "in-memory-manifest"), (mismatched_identity, EVIDENCE_SCHEMA, "in-memory-mismatched-evidence")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(identity_suite["valid"] is False, "mismatched manifest identity with matching digest accepted")
    check(any(error["code"] == "digest_mismatch" for error in identity_suite["direction_errors"]), "mismatched manifest identity did not produce digest_mismatch")

    wrong_target_kind = copy.deepcopy(evidence)
    wrong_target_kind["evidence_id"] = "fv2-validation-test-evidence-wrong-target"
    wrong_target_kind["manifest_ref"]["manifest_digest"] = fixed_digest(evidence["evidence_digest"]["value"], "canonical_domain")
    fix_self_digest(wrong_target_kind, EVIDENCE_SCHEMA)
    wrong_kind_suite = validate_document_set(
        [(copy.deepcopy(manifest), MANIFEST_SCHEMA, "in-memory-manifest"), (copy.deepcopy(evidence), EVIDENCE_SCHEMA, "in-memory-evidence"), (wrong_target_kind, EVIDENCE_SCHEMA, "in-memory-wrong-target-evidence")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(wrong_kind_suite["valid"] is False, "evidence manifest_ref resolving to non-manifest artifact accepted")
    check(any(error["code"] == "digest_cycle" for error in wrong_kind_suite["direction_errors"]), "wrong-target-kind digest binding did not produce digest_cycle")

    unresolved_reference = copy.deepcopy(evidence)
    unresolved_reference["manifest_ref"]["manifest_digest"] = fixed_digest(ZERO_DIGEST, "canonical_domain")
    fix_self_digest(unresolved_reference, EVIDENCE_SCHEMA)
    unresolved_suite = validate_document_set(
        [(copy.deepcopy(manifest), MANIFEST_SCHEMA, "in-memory-manifest"), (unresolved_reference, EVIDENCE_SCHEMA, "in-memory-unresolved-evidence")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(unresolved_suite["valid"] is False, "unresolved fixed manifest digest accepted in document set")
    check(any(error["code"] == "missing_digest_reference" for error in unresolved_suite["direction_errors"]), "unresolved fixed manifest digest did not produce missing_digest_reference")

    cyclic_manifest = copy.deepcopy(manifest)
    cyclic_manifest["evidence_refs"].append({
        "ref_id": "artificial-cycle-test-ref",
        "artifact_kind": "validation_result",
        "direction": "upstream_input",
        "digest": fixed_digest(evidence["evidence_digest"]["value"], "canonical_domain"),
        "evidence_class": "candidate_evidence",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False},
        "note": "deliberate in-memory negative; not evidence",
    })
    cyclic_suite = validate_document_set(
        [(cyclic_manifest, MANIFEST_SCHEMA, "in-memory-cyclic-manifest"), (copy.deepcopy(evidence), EVIDENCE_SCHEMA, "in-memory-evidence")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(cyclic_suite["valid"] is False, "manifest/evidence digest cycle accepted")
    check(any(error["code"] == "digest_cycle" for error in cyclic_suite["direction_errors"]), "manifest/evidence digest cycle did not produce digest_cycle")
    check(cyclic_suite["credit_emitted"] is False, "digest-cycle validation emitted credit")

    self_referencing = copy.deepcopy(evidence)
    self_referencing["manifest_ref"]["manifest_digest"] = fixed_digest(evidence["evidence_digest"]["value"], "canonical_domain")
    self_suite = validate_document_set(
        [(copy.deepcopy(evidence), EVIDENCE_SCHEMA, "in-memory-evidence"), (self_referencing, EVIDENCE_SCHEMA, "in-memory-self-reference")],
        registry=REGISTRY,
        schema_documents=SCHEMA_DOCUMENTS,
        root=ROOT,
    )
    check(any(error["code"] == "digest_cycle" for error in self_suite["direction_errors"]), "artifact self-reference did not produce digest_cycle")


def check_forbidden_content_and_placeholder_closure() -> None:
    forbidden = minimal_evidence_document()
    forbidden["payload"]["note"] = "host=example.invalid dbname=example"
    expect_document_error(forbidden, EVIDENCE_SCHEMA, "forbidden_content", "DSN-like content in evidence payload")

    forbidden_key = minimal_evidence_document()
    forbidden_key["password"] = "not-a-real-secret-test-marker"
    expect_document_error(forbidden_key, EVIDENCE_SCHEMA, "forbidden_content", "password-shaped key in evidence document")

    final_with_placeholder = minimal_evidence_document()
    final_with_placeholder["artifact_status"] = "candidate_evidence"
    expect_document_error(final_with_placeholder, EVIDENCE_SCHEMA, "placeholder_in_evidence", "placeholder digest in non-skeleton evidence")

    malformed = minimal_evidence_document()
    malformed["manifest_ref"]["manifest_digest"] = fixed_digest("A" * 64)
    expect_document_error(malformed, EVIDENCE_SCHEMA, "digest_mismatch", "uppercase digest reference")


def check_c2_scoped_input_packaging_matrix() -> None:
    assembly = assemble_c2_input_bundle(ROOT)
    matrix = run_packaging_negative_matrix(ROOT, assembly)
    result = matrix["canonical_result"]
    check(result["all_cases_ok"] is True, "C-2 packaging negative matrix has a failing case")
    expected_cases = {
        "scoped-ordering-invariance",
        "scoped-content-mutation-invalidates-binding",
        "scoped-missing-input-fail-closed",
        "scoped-excluded-generated-scratch-private-input-fail-closed",
        "scoped-path-escape-and-duplicate-fail-closed",
        "scoped-symlink-fail-closed",
        "domain-substitution-fail-closed",
        "input-bundle-ordering-invariance",
        "input-bundle-missing-scoped-entry-fail-closed",
        "input-bundle-duplicate-input-id-fail-closed",
        "input-bundle-placeholder-as-real-fail-closed",
        "validator-placeholder-as-real-digest-fail-closed",
        "artifact-evidence-digest-swapping-fail-closed",
        "unknown-and-duplicate-non-file-keys-fail-closed",
        "wrong-candidate-binding-fail-closed",
        "nonzero-exit-represented-as-success-fail-closed",
        "historical-evidence-as-current-fail-closed",
    }
    actual_cases = {case["case_id"] for case in result["cases"]}
    check(expected_cases <= actual_cases, "C-2 packaging negative matrix omits required fail-closed cases")
    check(result["migration_mechanism_negative_state"] == "not_proven_final_candidate_revalidation_required", "migration mechanism negatives were not preserved as not_proven")
    closure = result.get("non_file_key_closure", {})
    check(closure.get("v29/migrations.py#0005_runtime_projection", {}).get("closed") is True, "embedded-step packaging negative closure incomplete")
    check(closure.get("docs/reviews/v29-g1-conformance.md#section10-schema-text", {}).get("closed") is True, "section10 packaging negative closure incomplete")

    def fixed_current_missing_digest(document: dict[str, Any]) -> None:
        for entry in document["ordinary_regression_evidence"]:
            if entry["availability"] == "missing_current":
                entry["availability"] = "fixed_current"
                entry["artifact_digest"] = digest_ref("missing")
                return

    expect_document_error(acceptance_mutated(fixed_current_missing_digest), ACCEPTANCE_SCHEMA, "missing_digest_reference", "fixed-current regression evidence lacks fixed digest")

    def fixed_historical_as_current(document: dict[str, Any]) -> None:
        entry = document["ordinary_regression_evidence"][0]
        entry["evidence_class"] = "current_regression"
        entry["credit"] = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}

    expect_document_error(acceptance_mutated(fixed_historical_as_current), ACCEPTANCE_SCHEMA, "schema_shape_invalid", "historical evidence relabeled as current regression")


def check_offline_module_surface() -> None:
    forbidden_roots = {"aiohttp", "asyncpg", "http", "httpx", "openai", "requests", "socket", "ssl", "urllib3"}
    for relative in ("v29/validation/artifact_keys.py", "v29/validation/fv2_core.py", "v29/validation/fv2_validator.py"):
        tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".", 1)[0])
        check(not (imported & forbidden_roots), relative + " imports a network-capable module forbidden for this offline validator")


def check_c3_scoped_input_schema_and_harness_matrix() -> None:
    assembly = core.assemble_c3_input_bundle(ROOT)
    check(len(assembly["scoped_paths"]) == 89, "c3 scoped input set is not exactly 89 paths")
    check(assembly["scoped_worktree"]["scope_id"] == core.C3_SCOPE_ID, "c3 scoped scope id mismatch")
    check(assembly["input_bundle"]["identity"]["rule_id"] == core.C3_INPUT_BUNDLE_RULE_ID, "c3 input bundle rule id mismatch")
    check(core.C2_SCOPE_ID in core.C2_STALE_CURRENT_IDENTITIES, "stale c2 scope id not in fail-closed identity set")
    try:
        core.reject_stale_c2_identity(core.C2_SCOPE_ID)
    except core.PackagingInputError as exc:
        check(exc.case == "stale_c2_identity", "stale c2 scope id not rejected with exact case")
    else:
        raise AssertionError("stale c2 scope id accepted as current c3 identity")
    try:
        core.validate_scoped_path_allowed("../outside")
    except core.PackagingInputError as exc:
        check(exc.case in {"path_escape", "path_normalization_invalid"}, "c3 path escape rejection case mismatch")
    else:
        raise AssertionError("c3 path escape accepted")
    matrix = core.run_c3_packaging_negative_matrix(ROOT, assembly, core.compute_c3_validator_implementation_digest(ROOT))
    check(matrix["all_cases_passed"] is True, "c3 packaging negative matrix has a failing case")
    check(matrix["matrix"]["summary"]["total_cases"] == len(matrix["matrix"]["cases"]), "c3 negative matrix count mismatch")
    lineage = core.build_c3_historical_lineage()
    check(validate(lineage, core.HISTORICAL_LINEAGE_SCHEMA).valid, "positive derived historical lineage schema validation failed")
    bad_lineage = copy.deepcopy(lineage); bad_lineage["representation_kind"] = "original_machine_manifest"
    check(not validate(bad_lineage, core.HISTORICAL_LINEAGE_SCHEMA).valid, "historical lineage original-manifest shape was not rejected")
    owner_positive = core.minimal_owner_signoff_positive()
    check(validate(owner_positive, core.OWNER_SIGNOFF_SCHEMA).valid, "positive owner-signoff schema fixture failed")
    owner_bad = copy.deepcopy(owner_positive); owner_bad["credit_emitted"] = True
    check(not validate(owner_bad, core.OWNER_SIGNOFF_SCHEMA).valid, "owner-signoff credit true was not rejected")
    supersession_positive = core.minimal_supersession_positive(1)
    check(validate(supersession_positive, core.SUPERSESSION_ENTRY_SCHEMA).valid, "positive supersession schema fixture failed")
    supersession_bad = core.minimal_supersession_positive(2); supersession_bad["previous_entry_digest"] = None
    check(not validate(supersession_bad, core.SUPERSESSION_ENTRY_SCHEMA).valid, "supersession non-first null previous digest was not rejected")
    inv, _ = core.load_c3_input_inventory(ROOT)
    vector_bad = core.build_c3_vector_partition_state(inv); vector_bad["vector_partition"] = {"kind_counts": [5, 8, 35]}
    check("vector_payload_invented" in core.validate_c3_vector_partition_state(vector_bad), "invented vector partition was not rejected")
    deviations_bad = core.build_c3_accepted_deviations(); deviations_bad["accepted_deviations"] = [{"deviation_id": "G1R-DEV-01"}]
    check("accepted_deviation_set_not_empty" in core.validate_c3_accepted_deviation_set(deviations_bad), "nonempty inherited deviation set was not rejected")
    rows, _ = core.load_c3_scope_matrix_inventory(ROOT)
    coverage = core.build_c3_scope_matrix_coverage(rows)
    check(core.validate_c3_scope_matrix_coverage(coverage, rows) == [], "positive c3 scope-matrix coverage shape failed")
    harness_path = ROOT / "v29/tests/fv2_final_migration_revalidation_harness.py"
    text = harness_path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(harness_path))
    check("--run-c5-final" in text and "make_missing_dependency_registry" in text and "MIG-C5-NEG-OBJECT-WITHOUT-MARKER" in text, "c5-corrected migration harness does not expose/implement the required final mode and fixture cases")
    check("central_catalog_mutation" in text and "omit version 1" in text and "delete only the version-1 ledger marker" in text, "c5-corrected migration harness fixture fidelity text/logic is missing")
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".", 1)[0])
    check(not (imported & {"requests", "httpx", "urllib3", "openai"}), "c5-corrected migration harness imports network-capable provider modules")


def _synthetic_c3_evidence(evidence_id: str, argv: list[str]) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "canonical_result": {
            "command": {"argv": argv, "shell": " ".join(argv)},
            "exit_code": 0,
        },
        "canonical_result_digest": fixed_digest(ZERO_DIGEST, "canonical_domain"),
    }


def check_c3_remediation_regression_behaviors() -> None:
    # Non-circular validation boundary: package validation covers exactly the
    # pre-downstream inputs and never requires the packaging manifest or its own evidence.
    input_paths = validator_cli.c3_validation_input_paths("r2")
    all_paths = validator_cli.c3_output_paths("r2")
    check(len(input_paths) == 15, "c3 non-circular validation input count is not 15")
    check(all_paths["packaging_manifest"] not in input_paths, "c3 validation circularly requires packaging manifest")
    check(all_paths["static_package_validation"] not in input_paths, "c3 validation circularly requires its own evidence")
    check(all(path.endswith(".c3-r2.json") or path.endswith(".c3-wi2-r2.json") for path in all_paths.values()), "c3-r2 revision naming mismatch")

    # The c2 negative-matrix digest is stale even when embedded in a structurally fixed digest ref.
    stale_negative = {"canonical_matrix_digest": fixed_digest("4f284acc457a045cc35919ac76ddb1c39f7984dc2e8dea28b090cd0da86e446f", "canonical_domain")}
    try:
        validator_cli._build_c3_acceptance(ROOT, {"scoped_worktree": {"digest_ref": fixed_digest(ZERO_DIGEST, "derived_set")}, "input_bundle": {"digest_ref": fixed_digest(ONE_DIGEST, "derived_set")}}, {}, {}, stale_negative)
    except core.PackagingInputError as exc:
        check(exc.case == "stale_c2_negative_matrix_digest", "stale c2 negative digest not rejected with exact case")
    else:
        raise AssertionError("stale c2 negative-matrix digest accepted in c3 acceptance builder")

    refreshed = validator_cli._refresh_c3_provenance({"detail": "recomputed during C-2 packaging and during WI3 assembly"})
    check("C-2 packaging" not in refreshed["detail"] and "WI3" not in refreshed["detail"], "c3 provenance refresh leaves stale C-2/WI3 recomputation prose")

    # Scope coverage binds exact ordinary/static evidence where it exists but keeps final/missing rows unproven.
    rows, _ = core.load_c3_scope_matrix_inventory(ROOT)
    fake_evidence = {
        "contracts": {"evidence_id": "c3-ordinary-regression-contracts", "path": "contracts.json", "canonical_result_digest": ZERO_DIGEST},
        "g1-vector-runner": {"evidence_id": "c3-ordinary-regression-g1-vector-runner", "path": "vector.json", "canonical_result_digest": ONE_DIGEST},
        "session-g1-default": {"evidence_id": "c3-ordinary-regression-session-g1-default", "path": "session.json", "canonical_result_digest": ZERO_DIGEST},
        "session-g1-r-structural": {"evidence_id": "c3-ordinary-regression-session-g1-r-structural", "path": "session-g1r.json", "canonical_result_digest": ONE_DIGEST},
        "fv2-validation-regression": {"evidence_id": "c3-static-validation-fv2-validation-regression", "path": "static.json", "canonical_result_digest": ZERO_DIGEST},
    }
    coverage = core.build_c3_scope_matrix_coverage(rows, fake_evidence, revision="r2")
    by_row = {row["row_number"]: row for row in coverage["rows"]}
    check(by_row[4]["proof_state"] == "prerequisite_evidence_bound_not_credit" and by_row[4]["evidence_refs"], "scope row 4 does not bind ordinary evidence")
    check(by_row[8]["credit"]["class"] == "none" and by_row[8]["proof_state"] == "prerequisite_evidence_bound_not_credit", "scope row 8 vector rerun does not remain credit-none")
    check(by_row[1]["closure_state"].startswith("not_attempted") and by_row[1]["proof_state"] == "not_proven", "scope row 1 final migration state overclaimed")
    check(coverage["aggregate_state"] == "not_proven", "scope coverage aggregate is not honestly not_proven")

    # A c3 fixed_current historical_regression rerun is valid only with exact credit-none
    # in both the acceptance row and referenced evidence. Credit-bearing relabeling fails.
    base_acceptance = load_json_document(ROOT / "v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json")
    source_evidence = load_json_document(ROOT / "v29/validation/candidate/c2-regression-evidence-g1-vector-runner.c2-r1.json")
    temp_rel = "v29/tests/.tmp-c3-historical-vector-evidence.json"
    temp_path = ROOT / temp_rel
    if temp_path.exists():
        raise AssertionError("temporary c3 evidence test path already exists")
    try:
        historical_record = copy.deepcopy(source_evidence)
        historical_record["evidence_class"] = "historical_regression"
        historical_record["credit"] = {"class": "none", "scope": "none", "transferable_to_g2_plus": False}
        temp_path.write_text(json.dumps(historical_record, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        positive = copy.deepcopy(base_acceptance)
        positive["package_id"] = "g1r-mechanism-acceptance-input-candidate-c3-test"
        for entry in positive["ordinary_regression_evidence"]:
            if entry.get("ref_id") == "test-g1-vector-runner-current-regression":
                entry["evidence_class"] = "historical_regression"
                entry["credit"] = {"class": "none", "scope": "none", "transferable_to_g2_plus": False}
                entry["path"] = temp_rel
        validator_cli._self_digest_c3(positive, ACCEPTANCE_SCHEMA)
        positive_result = validate(positive, ACCEPTANCE_SCHEMA)
        check(positive_result.valid, "fixed_current historical_regression credit-none c3 rerun positive rejected: " + json.dumps([e.get("code") for e in positive_result.errors], sort_keys=True))
        negative = copy.deepcopy(positive)
        for entry in negative["ordinary_regression_evidence"]:
            if entry.get("ref_id") == "test-g1-vector-runner-current-regression":
                entry["credit"] = {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}
        validator_cli._self_digest_c3(negative, ACCEPTANCE_SCHEMA)
        negative_result = validate(negative, ACCEPTANCE_SCHEMA)
        check(not negative_result.valid, "historical regression rerun with credit-bearing acceptance row was not rejected")
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass

    # Build a c3-specific index from synthetic evidence metadata and validate its internal counts/schema.
    ordinary = {
        "contracts": _synthetic_c3_evidence("c3-ordinary-regression-contracts", ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_contracts.py"]),
        "g1-vector-runner": _synthetic_c3_evidence("c3-ordinary-regression-g1-vector-runner", ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_g1_vector_runner.py"]),
        "session-g1-default": _synthetic_c3_evidence("c3-ordinary-regression-session-g1-default", ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_session.py"]),
        "session-g1-r-structural": _synthetic_c3_evidence("c3-ordinary-regression-session-g1-r-structural", ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_session.py", "--profile", "g1-r"]),
    }
    static_evidence = {
        "fv2-validation-regression": _synthetic_c3_evidence("c3-static-validation-fv2-validation-regression", ["uv", "run", "--offline", "--frozen", "python", "v29/tests/test_fv2_validation.py"]),
        "non-file-keys-scope-matrix": _synthetic_c3_evidence("c3-static-validation-non-file-keys-scope-matrix", ["uv", "run", "--offline", "--frozen", "python", "-m", "v29.validation.fv2_validator", "check-non-file-keys"]),
    }
    assembly = core.assemble_c3_input_bundle(ROOT)
    synthetic_paths = {key: "missing-" + key + ".json" for key in ordinary}
    index = validator_cli._build_c3_evidence_index(ROOT, assembly, ordinary, static_evidence, synthetic_paths, all_paths)
    index_result = validate(index, INDEX_SCHEMA)
    check(index_result.valid, "c3-specific evidence index does not validate: " + json.dumps([e.get("code") for e in index_result.errors], sort_keys=True))
    expected_counts = {"stale": 1, "missing": 1, "unrecomputable": 1, "not_attempted": 1}
    check(index["stale_missing_unrecomputable_summary"] == expected_counts, "c3 evidence-index summary counts inconsistent")
    check(".c2-r1.json" not in json.dumps(index, sort_keys=True), "c3 evidence index contains c2 output artifact paths")
    check("during WI3" not in json.dumps(index, sort_keys=True) and "during C-2 packaging" not in json.dumps(index, sort_keys=True), "c3 evidence index contains false stale provenance")

    # Harness static safety properties: actual ScratchCluster socket path preflight,
    # raw evidence retained in report root, target confirmation after connection/version check.
    harness_text = (ROOT / "v29/tests/fv2_final_migration_revalidation_harness.py").read_text(encoding="utf-8")
    check("migrations._scratch_root_name(run_id, label)" in harness_text and ".s.PGSQL.65535" in harness_text, "harness does not preflight actual future ScratchCluster socket path")
    check("report_root / \"cluster/socket" not in harness_text, "harness still measures wrong report-root socket path")
    check("shutil.rmtree(report_root)" not in harness_text, "harness deletes the private raw-evidence report root")
    check("raw_evidence_retained" in harness_text and "raw_evidence_mode" in harness_text, "harness does not record raw evidence retention/mode")
    check(harness_text.index("migrations._check_server_version(connection)") < harness_text.index("lifecycle[\"started_target_confirmed\"] = True"), "harness confirms target before server-version/socket connection validation")


def check_c5_correction_schema_and_negative_matrix() -> None:
    """Offline c5 WI2 fail-closed checks; no database or final migration execution."""
    positive = core.synthetic_c5_final_migration_positive(ROOT)
    positive_result = core.validate_final_migration_document(positive, root=ROOT)
    check(positive_result.valid, "synthetic c5 final migration schema fixture rejected: " + json.dumps([e.get("code") for e in positive_result.errors], sort_keys=True))
    check(positive["exact_case_outcomes"] and all(isinstance(row["applied_versions"], list) for row in positive["exact_case_outcomes"]), "c5 positive fixture does not keep applied_versions as arrays")
    check(positive["schema_binding"]["schema_path"] == core.FINAL_MIGRATION_SCHEMA_PATH, "c5 final migration companion schema binding incorrect")

    # Direct fail-closed examples for the c5-specific classes, independent of the aggregate matrix.
    mutated = copy.deepcopy(positive)
    mutated["exact_case_outcomes"][0]["applied_versions"] = None
    mutated = core._refresh_c5_fixture(mutated)
    check(not core.validate_final_migration_document(mutated, root=ROOT).valid, "null applied_versions was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["input_binding"]["scope_id"] = core.C3_SCOPE_ID
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "stale_input_bundle" for error in result.errors), "c3 scope digest/identity reused as c5 identity was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["run"]["run_id"] = "c3-wi3-r1"
    mutated["canonical_result"]["run_id"] = "c3-wi3-r1"
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "stale_input_bundle" for error in result.errors), "c3 final run-id reuse was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["environment_scrub_proof"]["enforcement_state"] = "not_enforced"
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "environment_scrub_violation" for error in result.errors), "unscrubbed-as-scrubbed environment state was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["cleanup"]["clusters_destroyed"] = 6
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "cleanup_misrepresentation" for error in result.errors), "cleanup imbalance represented as balanced was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["command"]["exit_code"] = 1
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "outcome_misrepresentation" for error in result.errors), "nonzero exit represented as pass was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["outcome"]["overall"] = "not_proven"
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "outcome_misrepresentation" for error in result.errors), "not-proven represented as pass was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["input_binding"]["worktree_digest"] = {"algorithm": "sha256", "kind": "derived_set", "status": "placeholder_non_evidence", "value": None}
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "placeholder_in_evidence" for error in result.errors), "placeholder digest represented as real was not rejected")

    mutated = copy.deepcopy(positive)
    mutated["exact_case_outcomes"][1]["unintended_durable_write"]["count"] = 97
    mutated["exact_case_outcomes"][1]["unintended_durable_write"]["measurement_method"] = "pre-fixture comparison counted deliberate fixture setup writes"
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "outcome_misrepresentation" for error in result.errors), "fixture setup writes miscounted as unintended replay writes were not rejected")
    mutated = copy.deepcopy(positive)
    mutated["exact_case_outcomes"][1]["state_after"]["digest"] = "4" * 64
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "outcome_misrepresentation" for error in result.errors), "fixture/after digest inequality with zero write count was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["exact_case_outcomes"][0]["unintended_durable_write"] = {"state": "measured", "count": 0, "measurement_baseline": "fixture_baseline", "measurement_method": "success-derived fabricated positive APPLY count"}
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "outcome_misrepresentation" for error in result.errors), "fabricated positive APPLY write measurement was not rejected")
    mutated = copy.deepcopy(positive)
    mutated["input_binding"]["post_run_worktree_digest"]["detail"] = "different object metadata, same fixed digest value"
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(result.valid, "digest-value equality was incorrectly rejected because whole digest-reference objects differ: " + json.dumps([e.get("code") for e in result.errors], sort_keys=True))
    mutated = copy.deepcopy(positive)
    mutated["input_binding"]["post_run_worktree_digest"]["value"] = "8" * 64
    mutated = core._refresh_c5_fixture(mutated)
    result = core.validate_final_migration_document(mutated, root=ROOT)
    check(any(error["code"] == "stale_input_bundle" for error in result.errors), "pre/post digest-value mismatch was not rejected")

    assembly = core.assemble_c5_input_bundle(ROOT)
    check(assembly["scoped_worktree"]["digest"] != "4116f2040325642f935752175cbd7b09dd9babad68634ff9ff313966fe30c269", "c5 scoped digest collided with historical c3 scoped digest")
    check(assembly["input_bundle"]["digest"] != "11cd27ca5e0ed1ce2d7fbe791f1135ddb187f3c099e1156c0c696aa37ff6bae3", "c5 input bundle digest collided with historical c3 input digest")
    matrix = core.run_c5_packaging_negative_matrix(ROOT, assembly)
    check(matrix["all_ok"], "c5 packaging negative matrix failures: " + json.dumps([case for case in matrix["cases"] if not case["ok"]], sort_keys=True)[:4000])
    required_case_ids = {
        "c5-final-c3-digest-as-current", "c5-final-run-id-reuse", "c5-final-unscrubbed-as-scrubbed",
        "c5-final-applied-versions-missing", "c5-final-applied-versions-null", "c5-final-applied-versions-non-list",
        "c5-final-cleanup-imbalance-as-balanced", "c5-final-nonzero-exit-as-success", "c5-final-not-proven-as-pass",
        "c5-final-historical-retry-as-final", "c5-final-placeholder-as-real-digest", "c5-ordinary-wrong-candidate-binding",
        "c5-migration-evidence-mislabeled-ordinary", "c5-acceptance-final-in-mig-dryrun", "c5-acceptance-missing-final-schema-binding",
    }
    check(required_case_ids.issubset({case["case_id"] for case in matrix["cases"]}), "c5 negative matrix does not cover all required failure classes")

    harness_text = (ROOT / "v29/tests/fv2_final_migration_revalidation_harness.py").read_text(encoding="utf-8")
    check("--run-c5-final" in harness_text and "--run-c4-final" not in harness_text and "--run-c3-final" not in harness_text, "c5 harness does not use a fresh non-c3/c4 execution flag")
    check("with cluster.connect" not in harness_text, "c5 harness still uses nested connection transaction context")
    check("unintended_writes = 0 if case_pass else 1" not in harness_text and "fixture_baseline" in harness_text and "positive APPLY write attribution is not measured" in harness_text, "c5 harness lacks post-fixture measurement/not-measured APPLY accounting")
    check("scrub_process_environment()" in harness_text, "c5 harness does not scrub process environment before connections/children")
    migrations_text = (ROOT / "v29/migrations.py").read_text(encoding="utf-8")
    check("_verify_copied_postgresql_toolchain" in migrations_text, "copied PostgreSQL toolchain verification is absent")
    env, proof = core.child_environment({"PATH": "/bin", "PGHOST": "example", "MY_API_KEY": "example"})
    check("PGHOST" not in env and "MY_API_KEY" not in env and proof["forbidden_surviving_count"] == 0, "shared environment policy does not remove forbidden key classes")


def main() -> int:
    check_offline_module_surface()
    check_schema_registry_fail_closed()
    check_candidate_skeletons_positive()
    check_candidate_role_binding()
    check_malformed_values_fail_closed()
    check_sensitive_diagnostics_redacted()
    check_static_identity_negatives()
    check_credit_matrix()
    check_embedded_step_key_matrix()
    check_embedded_step_alternate_root_fail_closed()
    check_delimited_section_key_matrix()
    check_manifest_non_file_key_validation()
    check_acceptance_package_validation()
    check_recomputable_index_validation()
    check_index_assessment_failure_propagation()
    check_digest_direction_and_cycles()
    check_forbidden_content_and_placeholder_closure()
    check_c2_scoped_input_packaging_matrix()
    check_c3_scoped_input_schema_and_harness_matrix()
    check_c3_remediation_regression_behaviors()
    check_c5_correction_schema_and_negative_matrix()
    print(f"[passed] v29 fv2 offline validation checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
