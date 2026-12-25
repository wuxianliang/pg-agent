"""Command-line interface for offline foundation-v2 validation."""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import sys
from pathlib import Path

from v29.validation.artifact_keys import (
    SCOPE_MATRIX_KEY,
    SECTION10_KEY,
    assess_delimited_section_key,
    assess_embedded_step_key,
)
from v29.validation.fv2_core import (
    ACCEPTANCE_SCHEMA,
    C2_INPUT_BUNDLE_RULE_ID,
    C2_ORDINARY_REGRESSION_RUNNER_IDS,
    C2_OUTPUT_PATHS,
    C2_SCOPE_ID,
    EVIDENCE_SCHEMA,
    INDEX_SCHEMA,
    MANIFEST_SCHEMA,
    ROOT,
    PackagingInputError,
    SchemaResolutionError,
    JsonDocumentError,
    assemble_c2_input_bundle,
    assess_execution_evidence,
    canonical_domain_digest,
    compute_validator_implementation_digest,
    execute_authoritative_runner,
    fixed_digest_ref,
    load_c2_runner_inventory,
    load_json_document,
    load_local_schema_context,
    make_error,
    read_scoped_file_bytes,
    run_packaging_negative_matrix,
    sha256_bytes,
    validate_candidate_skeletons,
    validate_document,
    validate_document_file,
    validate_document_set,
    verify_c2_input_bundle_unchanged,
    write_json_oxcl,
    C3_SCOPE_ID,
    C3_INPUT_BUNDLE_RULE_ID,
    STATIC_VALIDATION_RESULT_DOMAIN,
    assemble_c3_input_bundle,
    verify_c3_input_bundle_unchanged,
    compute_c3_validator_implementation_digest,
    execute_c3_command,
    run_c3_packaging_negative_matrix,
    build_c3_historical_lineage,
    historical_lineage_digest,
    build_c3_vector_partition_state,
    validate_c3_vector_partition_state,
    build_c3_accepted_deviations,
    validate_c3_accepted_deviation_set,
    build_c3_scope_matrix_coverage,
    validate_c3_scope_matrix_coverage,
    load_c3_input_inventory,
    load_c3_scope_matrix_inventory,
    C4_SCOPE_ID,
    C4_INPUT_BUNDLE_RULE_ID,
    assemble_c4_input_bundle,
    verify_c4_input_bundle_unchanged,
    compute_c4_validator_implementation_digest,
    execute_c4_command,
    assess_c4_execution_evidence,
    run_c4_packaging_negative_matrix,
    C5_SCOPE_ID,
    C5_INPUT_BUNDLE_RULE_ID,
    assemble_c5_input_bundle,
    verify_c5_input_bundle_unchanged,
    compute_c5_validator_implementation_digest,
    execute_c5_command,
    assess_c5_execution_evidence,
    run_c5_packaging_negative_matrix,
)
from v29.validation.fv2_core import EXECUTION_RESULT_DOMAIN

SCHEMA_IDS = {
    "manifest": MANIFEST_SCHEMA,
    "evidence": EVIDENCE_SCHEMA,
    "acceptance": ACCEPTANCE_SCHEMA,
    "index": INDEX_SCHEMA,
}


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _schema_resolution_payload(exc: Exception) -> dict[str, object]:
    error = make_error(
        "schema_resolution_failed",
        "fv2-schema-family",
        "exact local in-memory schema registry",
        str(exc),
        "Local schema resolution failed closed; no remote resolution was attempted.",
        path="v29/validation/schemas",
        schema_id=None,
    )
    return {"valid": False, "credit_emitted": False, "errors": [error]}


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    paths = [Path(item).resolve() for item in args.artifacts]
    schema_id = SCHEMA_IDS.get(args.schema, args.schema) if args.schema else None
    results = [validate_document_file(path, schema_id, root=root) for path in paths]
    valid = all(item.valid for item in results)
    payload = {
        "valid": valid,
        "credit_emitted": False,
        "documents": [item.as_dict() for item in results],
    }
    if len(paths) > 1 and schema_id is None:
        try:
            schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
            items = []
            for path, result in zip(paths, results):
                if result.schema_id is not None:
                    items.append((load_json_document(path), result.schema_id, str(path)))
            if items:
                suite = validate_document_set(items, registry=registry, schema_documents=schema_documents, root=root)
                payload["direction_errors"] = suite["direction_errors"]
                valid = valid and not suite["direction_errors"]
                payload["valid"] = valid
        except (SchemaResolutionError, JsonDocumentError) as exc:
            payload["valid"] = False
            payload["errors"] = _schema_resolution_payload(exc)["errors"]
            valid = False
    _print(payload)
    return 0 if valid else 1


def cmd_validate_candidates(args: argparse.Namespace) -> int:
    try:
        payload = validate_candidate_skeletons(Path(args.root).resolve())
    except (SchemaResolutionError, JsonDocumentError) as exc:
        payload = _schema_resolution_payload(exc)
    _print(payload)
    return 0 if payload.get("valid") is True else 1


def cmd_check_non_file_keys(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    embedded = assess_embedded_step_key(root)
    section = assess_delimited_section_key(root, SECTION10_KEY, "docs/reviews/v29-g1-conformance.md")
    scope = assess_delimited_section_key(root, SCOPE_MATRIX_KEY, "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md")
    rows = {
        "v29/migrations.py#0005_runtime_projection": {
            "ok": embedded.ok,
            "digest": embedded.digest,
            "registry_digest": embedded.registry_digest,
            "expected_digest": embedded.expected_digest,
            "failures": [{"case": item.case, "code": item.code, "message": item.message} for item in embedded.failures],
        },
        SECTION10_KEY: {
            "ok": section.ok,
            "digest": section.digest,
            "marker_digest": section.marker_digest,
            "failures": [{"case": item.case, "code": item.code, "message": item.message} for item in section.failures],
        },
        SCOPE_MATRIX_KEY: {
            "ok": scope.ok,
            "digest": scope.digest,
            "marker_digest": scope.marker_digest,
            "failures": [{"case": item.case, "code": item.code, "message": item.message} for item in scope.failures],
        },
    }
    valid = all(row["ok"] for row in rows.values())
    _print({"valid": valid, "credit_emitted": False, "artifact_keys": rows})
    return 0 if valid else 1


def _self_digest(document: dict[str, object], schema_id: str) -> None:
    field = {MANIFEST_SCHEMA: "manifest_digest", ACCEPTANCE_SCHEMA: "package_digest"}[schema_id]
    material = {key: value for key, value in document.items() if key != field}
    digest = canonical_domain_digest(str(document["domain"]), material)
    document[field] = fixed_digest_ref(digest, "canonical_domain", "domain-separated canonical self digest recomputed during C-2 packaging")


def _unresolved(item_id: str, status: str, blocking: bool, statement: str) -> dict[str, object]:
    return {"id": item_id, "status": status, "blocking_for_foundation_v2_signoff": blocking, "statement": statement}


def _recompute_manifest_artifact_keys(root: Path, manifest: dict[str, object], generation_label: str = "C-2 packaging") -> None:
    for artifact in manifest["artifact_keys"]:
        key = artifact["key"]
        key_type = artifact["key_type"]
        if key_type == "file":
            value = sha256_bytes(read_scoped_file_bytes(root, key))
            artifact["digest"] = fixed_digest_ref(value, "raw_bytes", "raw file sha256 independently recomputed during " + generation_label)
        elif key_type == "delimited_section":
            path = key.split("#", 1)[0]
            assessment = assess_delimited_section_key(root, key, path)
            if not assessment.ok or assessment.digest is None:
                raise PackagingInputError("unrecomputable_input", "artifact_key_recompute_failed", "manifest delimited-section artifact key does not recompute cleanly")
            artifact["digest"] = fixed_digest_ref(assessment.digest, "raw_bytes", "delimited-section sha256 independently recomputed during " + generation_label)


def _input_bundle_artifact(assembly: dict[str, object]) -> dict[str, object]:
    return {
        "artifact_status": "wi2_input_bundle_packaging_manifest_non_evidence",
        "scope_id": C2_SCOPE_ID,
        "input_bundle_rule_id": C2_INPUT_BUNDLE_RULE_ID,
        "rule_document": {"path": assembly["rule_document_path"], "sha256": assembly["rule_document_sha256"]},
        "input_inventory": {"path": assembly["input_inventory_path"], "sha256": assembly["input_inventory_sha256"]},
        "scoped_worktree": assembly["scoped_worktree"],
        "input_bundle": assembly["input_bundle"],
        "environment_limitations": [
            "host OS, Python executable, uv executable, installed wheel contents, and external editable pgembed/PostgreSQL binaries are outside repository-relative scope",
            "this manifest binds scoped repository bytes and fixed external identities only; it is not evidence, signoff, gate pass, or credit",
        ],
        "credit_emitted": False,
    }


def _build_candidate_manifest(root: Path, assembly: dict[str, object], validator_subset: dict[str, object] | None = None) -> dict[str, object]:
    document = copy.deepcopy(load_json_document(root / "v29/validation/candidate/foundation-v2-candidate-manifest.skeleton.json"))
    document["artifact_status"] = "candidate"
    document["manifest_id"] = "v29-foundation-baseline-v2-manifest-candidate-c2-r1"
    document["created_at"] = None
    document["source_identity"]["worktree_digest"] = dict(assembly["scoped_worktree"]["digest_ref"])
    document["source_identity"]["input_bundle_digest"] = dict(assembly["input_bundle"]["digest_ref"])
    _recompute_manifest_artifact_keys(root, document)
    for ref in document["evidence_refs"]:
        path = ref.get("path")
        if type(path) is str:
            ref["digest"] = fixed_digest_ref(sha256_bytes(read_scoped_file_bytes(root, path)), "raw_bytes", "upstream evidence file sha256 independently recomputed during C-2 packaging")
    document["lineage"]["supersedes"] = []
    if validator_subset is None:
        validator_subset = compute_validator_implementation_digest(root)
    document["validator_identity"] = {
        "runner_id": "v29-fv2-validation-runner-v1",
        "implementation_status": "implemented",
        "validator_digest": fixed_digest_ref(validator_subset["digest"], "derived_set", "explicit validator implementation subset digest under v29.foundation-v2.scoped-worktree.v1; paths are recorded in the C-2 packaging manifest"),
    }
    document["unresolved_items"] = [
        _unresolved("foundation-v2-vector-partition", "blocking", True, "The final foundation-v2 vector partition/coverage payload is not frozen by this candidate revision."),
        _unresolved("historical-lineage-representation", "open", True, "foundation-v1 has no machine manifest in this schema family; the final historical lineage representation is deliberately not closed in C-2."),
        _unresolved("accepted-deviation-set", "open", True, "No foundation-v2 accepted-deviation set has been selected; inherited G1/G1-R deviations remain unclosed rather than silently accepted."),
        _unresolved("final-candidate-mechanism-revalidation", "blocking", True, "MIG-DRYRUN retry-1 is exact-input mechanism evidence only; final-candidate migration mechanism revalidation remains required and was not performed."),
        _unresolved("retry-1-harness-unavailable", "informational", False, "MIG-DRYRUN retry-1 harness_sha256 is fixed, but harness bytes are not in the tree, so exact retry-1 recomputation is unavailable."),
        _unresolved("readme-input-digest-drift", "open", True, "v29/README.md current sha256 differs from the old input-bundle digest recorded by C0; this recomputability drift must be represented rather than hidden."),
        _unresolved("signoff-supersession-schema-deferred", "open", False, "Future signoff and append-only supersession index machine schemas are semantically specified in the design document but not yet separate JSON Schema files."),
    ]
    _self_digest(document, MANIFEST_SCHEMA)
    return document


def _shell_words(command_shell: str) -> list[str]:
    return command_shell.split(" ")


def _regression_entry(ref_id: str, evidence: dict[str, object], evidence_path: str, note: str) -> dict[str, object]:
    result = evidence["canonical_result"]
    return {
        "ref_id": ref_id,
        "command": list(result["command"]["argv"]),
        "evidence_class": "current_regression",
        "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False},
        "artifact_digest": dict(evidence["canonical_result_digest"]),
        "availability": "fixed_current",
        "path": evidence_path,
        "note": note,
    }


def _build_acceptance_package(root: Path, assembly: dict[str, object], regression: dict[str, dict[str, object]], negative_matrix: dict[str, object], evidence_paths: dict[str, str]) -> dict[str, object]:
    document = copy.deepcopy(load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.skeleton.json"))
    document["artifact_status"] = "candidate_input"
    document["package_id"] = "g1r-mechanism-acceptance-input-candidate-c2-r1"
    document["g1r_input"]["worktree_digest"] = dict(assembly["scoped_worktree"]["digest_ref"])
    document["g1r_input"]["input_bundle_digest"] = dict(assembly["input_bundle"]["digest_ref"])

    embedded = assess_embedded_step_key(root)
    section = assess_delimited_section_key(root, SECTION10_KEY, "docs/reviews/v29-g1-conformance.md")
    if not embedded.ok or embedded.digest is None or not section.ok or section.digest is None:
        raise PackagingInputError("unrecomputable_input", "non_file_key_recompute_failed", "required non-file artifact keys do not recompute cleanly")
    negative_digest = dict(negative_matrix["digest_ref"])
    for entry in document["non_file_artifact_key_evidence"]:
        if entry["artifact_key"] == "v29/migrations.py#0005_runtime_projection":
            entry["artifact_digest"] = fixed_digest_ref(embedded.digest, "raw_bytes", "embedded step sha256 independently recomputed from STEP5_SQL and the frozen registry/profile pins")
        elif entry["artifact_key"] == SECTION10_KEY:
            entry["artifact_digest"] = fixed_digest_ref(section.digest, "raw_bytes", "section10 schema-text sha256 independently recomputed between singular BEGIN/END markers")
        entry["evidence_digest"] = dict(negative_digest)
        key_closure = negative_matrix["canonical_result"].get("non_file_key_closure", {}).get(entry["artifact_key"], {})
        entry["closure_status"] = "closed" if key_closure.get("closed") is True else "missing"

    historical_by_id = {entry.get("ref_id"): entry for entry in document["ordinary_regression_evidence"] if entry.get("availability") == "fixed_historical"}
    expected_historical_ids = ("g1r-v3-receipt-historical", "g1r-v3-coverage-historical")
    if sorted(historical_by_id) != sorted(expected_historical_ids):
        raise PackagingInputError("schema_shape_invalid", "historical_regression_identity_mismatch", "acceptance skeleton historical regression entries are missing, duplicated, or unexpected")
    historical = [copy.deepcopy(historical_by_id[ref_id]) for ref_id in expected_historical_ids]
    current = [
        _regression_entry("test-contracts-current-regression", regression["contracts-plus-ordinary-migration-acceptance"], evidence_paths["contracts-plus-ordinary-migration-acceptance"], "Actual authorized C-2 execution packaged as canonical ordinary-regression evidence; not final-candidate mechanism revalidation."),
        _regression_entry("test-g1-vector-runner-current-regression", regression["g1-vector-runner"], evidence_paths["g1-vector-runner"], "Actual authorized C-2 execution packaged as canonical ordinary-regression evidence; not final-candidate mechanism revalidation."),
        _regression_entry("test-session-g1-current-regression", regression["session-g1-default"], evidence_paths["session-g1-default"], "Actual authorized C-2 default G1 session-profile execution; structural/inert runtime shape only."),
        _regression_entry("test-session-g1r-current-regression", regression["session-g1-r-structural"], evidence_paths["session-g1-r-structural"], "Actual authorized C-2 G1-R session-profile execution using the source-supported --profile g1-r selector; structural checks only."),
    ]
    document["ordinary_regression_evidence"] = historical + current
    document["unresolved_items"] = [
        _unresolved("accepted-deviation-set", "open", True, "No foundation-v2 accepted-deviation set has been selected; inherited G1/G1-R deviations remain unclosed rather than silently accepted."),
        _unresolved("final-candidate-revalidation", "blocking", True, "MIG-DRYRUN retry-1 is exact-input mechanism evidence only and does not replace final-candidate validation."),
        _unresolved("full-scope-matrix-regression-package", "blocking", True, "C-2 packages the authorized ordinary regression commands actually run, but full scope-matrix packaging and final evidence-index reconciliation remain incomplete."),
        _unresolved("foundation-v2-vector-partition", "blocking", True, "The final foundation-v2 vector partition/coverage payload is not frozen by this candidate revision."),
    ]
    _self_digest(document, ACCEPTANCE_SCHEMA)
    return document


def _validate_c2_package_objects(root: Path, manifest: dict[str, object], acceptance: dict[str, object]) -> None:
    schema_documents, registry = load_local_schema_context(root / "v29/validation/schemas")
    results = [
        validate_document(manifest, MANIFEST_SCHEMA, registry=registry, schema_documents=schema_documents, root=root),
        validate_document(acceptance, ACCEPTANCE_SCHEMA, registry=registry, schema_documents=schema_documents, root=root),
    ]
    invalid = [result for result in results if not result.valid]
    if invalid:
        codes = sorted({error.get("code") for result in invalid for error in result.errors})
        raise PackagingInputError("schema_shape_invalid", "c2_package_validation_failed", "C-2 package object failed offline validation before writing: " + ",".join(codes))


def cmd_package_c2_candidate(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    try:
        for relative in C2_OUTPUT_PATHS:
            if (root / relative).exists() or (root / relative).is_symlink():
                raise PackagingInputError("unrecomputable_input", "output_exists", "refusing to overwrite existing C-2 output: " + relative)
        assembly = assemble_c2_input_bundle(root)
        runner_inventory, runner_inventory_sha256 = load_c2_runner_inventory(root)
        runners = {row["runner_id"]: row for row in runner_inventory["runners"]}
        missing = [runner_id for runner_id in C2_ORDINARY_REGRESSION_RUNNER_IDS if runner_id not in runners]
        if missing:
            raise PackagingInputError("schema_shape_invalid", "runner_inventory_incomplete", "runner inventory lacks required ordinary regression rows")
        validator_subset = compute_validator_implementation_digest(root)
        negative_matrix = run_packaging_negative_matrix(root, assembly, validator_subset)
        if not negative_matrix["canonical_result"]["all_cases_ok"]:
            raise PackagingInputError("schema_shape_invalid", "negative_matrix_failed", "packaging/validator negative matrix did not fail closed in every case")
        regression = {}
        evidence_paths = {}
        for runner_id in C2_ORDINARY_REGRESSION_RUNNER_IDS:
            evidence = execute_authoritative_runner(root, runners[runner_id], assembly, runner_inventory_sha256=runner_inventory_sha256)
            if evidence["canonical_result"]["exit_code"] != 0:
                raise PackagingInputError("schema_shape_invalid", "ordinary_regression_nonzero", "ordinary regression runner exited nonzero and cannot be packaged as pass evidence: " + runner_id)
            failures = assess_execution_evidence(evidence, expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
            if failures:
                raise PackagingInputError("schema_shape_invalid", "execution_evidence_invalid", "machine-packaged execution evidence failed canonical/binding validation: " + runner_id)
            regression[runner_id] = evidence
            evidence_paths[runner_id] = "v29/validation/candidate/c2-regression-evidence-" + runner_id + ".c2-r1.json"
        verify_c2_input_bundle_unchanged(root, assembly)
        input_bundle_doc = _input_bundle_artifact(assembly)
        negative_doc = {
            "artifact_status": "c2_packaging_validator_negative_matrix_evidence",
            "evidence_id": "c2-packaging-validator-negative-matrix",
            "credit_emitted": False,
            "input_binding": {"scope_id": C2_SCOPE_ID, "input_bundle_rule_id": C2_INPUT_BUNDLE_RULE_ID, "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"]},
            "canonical_result": negative_matrix["canonical_result"],
            "canonical_result_digest": negative_matrix["digest_ref"],
            "limitations": ["packaging/validator negatives only; migration mechanism negatives requiring final-candidate revalidation remain not_proven"],
            "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
        }
        manifest = _build_candidate_manifest(root, assembly, validator_subset)
        acceptance = _build_acceptance_package(root, assembly, regression, negative_matrix, evidence_paths)
        packaging_manifest = {
            "artifact_status": "wi2_packaging_manifest_non_evidence",
            "package_revision": "c2-r1",
            "scope_id": C2_SCOPE_ID,
            "input_bundle_rule_id": C2_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"],
            "input_bundle_digest": assembly["input_bundle"]["digest"],
            "validator_implementation": validator_subset,
            "candidate_manifest_digest": manifest["manifest_digest"],
            "acceptance_package_digest": acceptance["package_digest"],
            "negative_matrix_digest": negative_matrix["digest_ref"],
            "ordinary_regression": {runner_id: {"evidence_path": evidence_paths[runner_id], "canonical_result_digest": regression[runner_id]["canonical_result_digest"], "exit_code": regression[runner_id]["canonical_result"]["exit_code"], "command": regression[runner_id]["canonical_result"]["command"]["shell"]} for runner_id in sorted(regression)},
            "credit_emitted": False,
            "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
        }
        written = {}
        created_paths: list[Path] = []
        try:
            for runner_id, relative in evidence_paths.items():
                target = root / relative
                written[relative] = write_json_oxcl(target, regression[runner_id])
                created_paths.append(target)
            _validate_c2_package_objects(root, manifest, acceptance)
            verify_c2_input_bundle_unchanged(root, assembly)
            static_outputs = {
                "v29/validation/candidate/c2-input-bundle.c2-r1.json": input_bundle_doc,
                "v29/validation/candidate/c2-packaging-negative-matrix.c2-r1.json": negative_doc,
                "v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json": manifest,
                "v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json": acceptance,
            }
            for relative, document in static_outputs.items():
                target = root / relative
                written[relative] = write_json_oxcl(target, document)
                created_paths.append(target)
            verify_c2_input_bundle_unchanged(root, assembly)
            packaging_relative = "v29/validation/candidate/c2-packaging-manifest.c2-r1.json"
            packaging_target = root / packaging_relative
            written[packaging_relative] = write_json_oxcl(packaging_target, packaging_manifest)
            created_paths.append(packaging_target)
        except Exception:
            for target in reversed(created_paths):
                try:
                    target.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    pass
            raise
        _print({
            "valid": True,
            "credit_emitted": False,
            "worktree_digest": assembly["scoped_worktree"]["digest"],
            "input_bundle_digest": assembly["input_bundle"]["digest"],
            "candidate_manifest_digest": manifest["manifest_digest"]["value"],
            "acceptance_package_digest": acceptance["package_digest"]["value"],
            "ordinary_regression": {runner_id: {"exit_code": regression[runner_id]["canonical_result"]["exit_code"], "canonical_result_digest": regression[runner_id]["canonical_result_digest"]["value"]} for runner_id in sorted(regression)},
            "written_file_sha256": written,
        })
        return 0
    except PackagingInputError as exc:
        _print({"valid": False, "credit_emitted": False, "error": exc.as_dict()})
        return 1


def _c3_input_bundle_artifact(assembly: dict[str, object]) -> dict[str, object]:
    return {
        "artifact_status": "wi2_input_bundle_packaging_manifest_non_evidence",
        "scope_id": C3_SCOPE_ID,
        "input_bundle_rule_id": C3_INPUT_BUNDLE_RULE_ID,
        "rule_document": {"path": assembly["rule_document_path"], "sha256": assembly["rule_document_sha256"]},
        "design_input_sha256": assembly["design_input_sha256"],
        "input_inventory": {"path": assembly["input_inventory_path"], "sha256": assembly["input_inventory_sha256"]},
        "scoped_worktree": assembly["scoped_worktree"],
        "input_bundle": assembly["input_bundle"],
        "environment_limitations": [
            "host OS, Python executable, uv executable, installed wheel contents, and external pgembed/PostgreSQL binaries are outside repository-relative scope",
            "the c2 report and two c2 WI1 inventory files are positive-selected historical inputs; all c2/c3 outputs remain excluded",
        ],
        "credit_emitted": False,
    }


def _fixed_file_ref(root: Path, path: str, detail: str) -> dict[str, object]:
    return fixed_digest_ref(sha256_bytes(read_scoped_file_bytes(root, path, positive_exceptions=("docs/reviews/v29-fv2-candidate-packaging-session-c2-report-2026-12-17.md",))), "raw_bytes", detail)


def _self_digest_c3(document: dict[str, object], schema_id: str) -> None:
    field = {MANIFEST_SCHEMA: "manifest_digest", ACCEPTANCE_SCHEMA: "package_digest", INDEX_SCHEMA: "index_digest"}[schema_id]
    material = {key: value for key, value in document.items() if key != field}
    document[field] = fixed_digest_ref(canonical_domain_digest(str(document["domain"]), material), "canonical_domain", "domain-separated canonical self digest recomputed during c3 WI2 packaging")


def _refresh_c3_provenance(value: object) -> object:
    if isinstance(value, dict):
        return {key: _refresh_c3_provenance(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_refresh_c3_provenance(item) for item in value]
    if type(value) is str:
        replacements = {
            "during C-2 packaging": "during c3 WI2-r2 packaging",
            "during WI3 assembly": "during c3 WI2-r2 packaging",
            "during WI3": "during c3 WI2-r2 packaging",
            "C-2 packaging": "c3 WI2-r2 packaging",
            "C-2 package": "c3 WI2-r2 package",
        }
        for old, new in replacements.items():
            value = value.replace(old, new)
        return value
    return value


def _missing_digest(detail: str) -> dict[str, object]:
    return {"algorithm": "sha256", "kind": "raw_bytes", "status": "missing", "value": None, "detail": detail}


def _generated_file_digest_ref(root: Path, rel: str, detail: str) -> dict[str, object]:
    path = root / rel
    if not path.is_file() or path.is_symlink():
        return _missing_digest(detail + "; artifact missing")
    return fixed_digest_ref(sha256_bytes(path.read_bytes()), "raw_bytes", detail)


def _artifact_ref(name: str, digest: dict[str, object], path: str | None = None) -> dict[str, object]:
    row = {"name": name, "digest": digest}
    if path is not None:
        row["path"] = path
    return row


def _binding_file(root: Path, rel: str, *, state: str = "current", expected_value: str | None = None, expected_status: str = "fixed", note: str = "") -> dict[str, object]:
    current = sha256_bytes(read_scoped_file_bytes(root, rel))
    expected = expected_value or current
    return {
        "artifact_key": rel,
        "key_type": "file",
        "path": rel,
        "expected_digest": {"algorithm": "sha256", "kind": "raw_bytes", "status": expected_status, "value": expected, "detail": "expected digest bound by c3 WI2-r2 packaging"},
        "current_digest": fixed_digest_ref(current, "raw_bytes", "current raw file sha256 recomputed during c3 WI2-r2 packaging"),
        "binding_state": state,
        "recompute_rule": {"kind": "raw_file_sha256", "rule": "sha256 over exact current file bytes"},
        "note": note,
    }


def _binding_non_file(root: Path, key: str, path: str, key_type: str) -> dict[str, object]:
    if key_type == "embedded_step":
        assessment = assess_embedded_step_key(root)
        rule_kind = "embedded_step_digest"
        rule = "dedicated embedded-step extraction and frozen-registry digest comparison"
    else:
        assessment = assess_delimited_section_key(root, key, path)
        rule_kind = "delimited_section_sha256"
        rule = "sha256 over exact bytes between singular BEGIN/END markers, excluding marker lines"
    if not assessment.ok or assessment.digest is None:
        raise PackagingInputError("unrecomputable_input", "non_file_key_recompute_failed", "required non-file artifact key does not recompute cleanly for c3 evidence index")
    ref = fixed_digest_ref(assessment.digest, "raw_bytes", key_type + " digest independently recomputed during c3 WI2-r2 packaging")
    return {
        "artifact_key": key,
        "key_type": key_type,
        "path": path if key_type == "delimited_section" else None,
        "expected_digest": dict(ref),
        "current_digest": dict(ref),
        "binding_state": "current",
        "recompute_rule": {"kind": rule_kind, "rule": rule},
    }


def _credit(class_name: str, scope: str) -> dict[str, object]:
    return {"class": class_name, "scope": scope, "transferable_to_g2_plus": False}


def _index_entry(
    *,
    evidence_id: str,
    evidence_class: str,
    credit_class: str,
    credit_scope: str,
    artifact_refs: list[dict[str, object]],
    harness_id: str | None,
    harness_path: str | None,
    harness_digest: dict[str, object],
    harness_availability: str,
    test_id: str,
    command: list[str],
    recompute_kind: str,
    commands: list[list[str]],
    rules: list[str],
    database_policy: str,
    verdict: str,
    result_digest: dict[str, object],
    exit_code: int | None,
    state: str,
    limitations: list[str],
) -> dict[str, object]:
    harness = {"harness_id": harness_id, "digest": harness_digest, "availability": harness_availability}
    if harness_path is not None:
        harness["path"] = harness_path
    return {
        "evidence_id": evidence_id,
        "evidence_class": evidence_class,
        "credit": _credit(credit_class, credit_scope),
        "artifact_refs": artifact_refs,
        "harness_identity": harness,
        "test_identity": {"test_id": test_id, "command": command, "working_directory": "repository-root"},
        "recompute": {"kind": recompute_kind, "commands": commands, "rules": rules, "network_policy": "forbidden", "database_policy": database_policy},
        "result_binding": {"verdict": verdict, "digest": result_digest, "exit_code": exit_code},
        "recomputability_state": state,
        "limitations": limitations,
    }


def _build_c3_manifest(root: Path, assembly: dict[str, object], validator_subset: dict[str, object], lineage_digest_value: str) -> dict[str, object]:
    document = _refresh_c3_provenance(copy.deepcopy(load_json_document(root / "v29/validation/candidate/foundation-v2-candidate-manifest.c2-r1.json")))
    document["artifact_status"] = "candidate"
    document["manifest_id"] = "v29-foundation-baseline-v2-manifest-candidate-c3-wi2-r2"
    document["created_at"] = None
    document["source_identity"]["worktree_digest"] = dict(assembly["scoped_worktree"]["digest_ref"])
    document["source_identity"]["input_bundle_digest"] = dict(assembly["input_bundle"]["digest_ref"])
    _recompute_manifest_artifact_keys(root, document, "c3 WI2-r2 packaging")
    document["accepted_deviations"] = []
    document["lineage"]["supersedes"] = [{"baseline_id": "v29-foundation-baseline-v1", "reference_kind": "historical_baseline", "digest": fixed_digest_ref(lineage_digest_value, "canonical_domain", "derived historical lineage canonical digest; no original v1 machine manifest exists"), "note": "derived lineage representation only; private receipt/coverage bytes and paths are not copied"}]
    document["validator_identity"]["validator_digest"] = fixed_digest_ref(validator_subset["digest"], "derived_set", "explicit c3 validator implementation subset digest under v29.foundation-v2.scoped-worktree.v1; paths are recorded in the c3 WI2-r2 packaging manifest")
    document["unresolved_items"] = [
        _unresolved("foundation-v2-vector-partition", "blocking", True, "The final foundation-v2 vector partition and receipt/coverage payload remain explicitly missing/not_proven."),
        _unresolved("final-candidate-mechanism-revalidation", "blocking", True, "Final migration mechanism revalidation is implemented as a scoped harness input but remains not_attempted in WI2-r2."),
        _unresolved("ordinary-regression-evidence-is-prerequisite-only", "informational", False, "Ordinary/static evidence is prerequisite candidate input only and emits no gate credit."),
        _unresolved("environment-not-hermetic", "open", True, "Host OS, executables, installed wheels, and external PostgreSQL/pgembed binaries remain outside repository scope."),
        _unresolved("readme-input-digest-drift", "open", True, "v29/README.md current bytes differ from the old C0 input-bundle digest; the current scoped digest is bound and the old digest is stale historical provenance only."),
    ]
    _self_digest_c3(document, MANIFEST_SCHEMA)
    return document


def _build_c3_acceptance(root: Path, assembly: dict[str, object], ordinary: dict[str, dict[str, object]], evidence_paths: dict[str, str], negative_doc: dict[str, object]) -> dict[str, object]:
    document = _refresh_c3_provenance(copy.deepcopy(load_json_document(root / "v29/validation/candidate/g1r-mechanism-acceptance-input.c2-r1.json")))
    document["package_id"] = "g1r-mechanism-acceptance-input-candidate-c3-wi2-r2"
    document["g1r_input"]["worktree_digest"] = dict(assembly["scoped_worktree"]["digest_ref"])
    document["g1r_input"]["input_bundle_digest"] = dict(assembly["input_bundle"]["digest_ref"])
    document["accepted_deviations"] = []
    negative_digest = dict(negative_doc["canonical_matrix_digest"])
    if negative_digest.get("value") == "4f284acc457a045cc35919ac76ddb1c39f7984dc2e8dea28b090cd0da86e446f":
        raise PackagingInputError("stale_input_bundle", "stale_c2_negative_matrix_digest", "c2 negative-matrix digest cannot be used as c3 non-file-key evidence")
    negative_digest["detail"] = "c3 packaging/validator negative-matrix digest under v29.foundation-v2.packaging-negative-matrix.v1"
    for entry in document["non_file_artifact_key_evidence"]:
        entry["evidence_digest"] = dict(negative_digest)
    rows = []
    for row in document["ordinary_regression_evidence"]:
        if row.get("availability") == "fixed_historical":
            rows.append(row)
    mapping = {
        "test-contracts-current-regression": "contracts",
        "test-session-g1-current-regression": "session-g1-default",
        "test-session-g1r-current-regression": "session-g1-r-structural",
    }
    for ref_id, key in mapping.items():
        ev = ordinary[key]
        rows.append({"ref_id": ref_id, "command": list(ev["canonical_result"]["command"]["argv"]), "evidence_class": "current_regression", "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "artifact_digest": dict(ev["canonical_result_digest"]), "availability": "fixed_current", "path": evidence_paths[key], "note": "Actual c3-r2 ordinary regression execution packaged as prerequisite candidate-input evidence only; no gate credit."})
    vector = ordinary["g1-vector-runner"]
    rows.append({
        "ref_id": "test-g1-vector-runner-current-rerun-credit-none",
        "command": list(vector["canonical_result"]["command"]["argv"]),
        "evidence_class": "historical_regression",
        "credit": {"class": "none", "scope": "none", "transferable_to_g2_plus": False},
        "artifact_digest": dict(vector["canonical_result_digest"]),
        "availability": "fixed_current",
        "path": evidence_paths["g1-vector-runner"],
        "note": "Actual c3-r2 current rerun of the historical G1 vector runner; execution is bound exactly, but evidence_class and credit remain historical_regression/none.",
    })
    document["ordinary_regression_evidence"] = rows
    document["unresolved_items"] = [
        _unresolved("foundation-v2-vector-partition", "blocking", True, "The final vector partition and receipt/coverage payload remain explicitly missing/not_proven."),
        _unresolved("final-candidate-revalidation", "blocking", True, "Final migration mechanism revalidation remains not_attempted."),
        _unresolved("ordinary-evidence-prerequisite-only", "informational", False, "The four exact c3-r2 ordinary regression executions are prerequisite evidence only; none emits gate credit."),
    ]
    _self_digest_c3(document, ACCEPTANCE_SCHEMA)
    return document


def _build_c3_evidence_index(
    root: Path,
    assembly: dict[str, object],
    ordinary: dict[str, dict[str, object]],
    static_evidence: dict[str, dict[str, object]],
    evidence_paths: dict[str, str],
    machine_paths: dict[str, str],
) -> dict[str, object]:
    def raw_ref(path: str, name: str, detail: str) -> dict[str, object]:
        return _artifact_ref(name, _generated_file_digest_ref(root, path, detail), path)

    def scoped_ref(path: str, name: str, detail: str) -> dict[str, object]:
        return _artifact_ref(name, fixed_digest_ref(sha256_bytes(read_scoped_file_bytes(root, path)), "raw_bytes", detail), path)

    def harness_file(path: str) -> dict[str, object]:
        return fixed_digest_ref(sha256_bytes(read_scoped_file_bytes(root, path)), "raw_bytes", "raw sha256 of the c3-scoped runner or harness source")

    file_bindings = [
        "docs/designs/v29-g0/foundation-v2-candidate-artifact-schemas-2026-12-16.md",
        "docs/designs/v29-g0/foundation-v2-input-bundle-digest-rules-2026-12-17.md",
        "docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md",
        "docs/reviews/v29-fv2-candidate-prep-session-c1-report-2026-12-16.md",
        "docs/reviews/v29-g1-conformance.md",
        "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md",
        "v29/g1_vector_runner.py",
        "v29/migrations.py",
        "v29/tests/test_contracts.py",
        "v29/tests/test_fv2_validation.py",
        "v29/tests/test_g1_vector_runner.py",
        "v29/tests/test_session.py",
        "v29/tests/fv2_final_migration_revalidation_harness.py",
        "v29/validation/artifact_keys.py",
        "v29/validation/fv2_core.py",
        "v29/validation/fv2_validator.py",
        "v29/validation/schemas/fv2-baseline-manifest-v1.schema.json",
        "v29/validation/schemas/fv2-common-v1.schema.json",
        "v29/validation/schemas/fv2-evidence-v1.schema.json",
        "v29/validation/schemas/fv2-g1r-mechanism-acceptance-input-v1.schema.json",
        "v29/validation/schemas/fv2-historical-lineage-v1.schema.json",
        "v29/validation/schemas/fv2-owner-signoff-v1.schema.json",
        "v29/validation/schemas/fv2-recomputable-evidence-index-v1.schema.json",
        "v29/validation/schemas/fv2-supersession-index-entry-v1.schema.json",
        "v29/validation/schemas/fv2-validation-error-v1.schema.json",
    ]
    artifact_bindings = [_binding_file(root, rel) for rel in file_bindings]
    artifact_bindings.append(_binding_file(
        root,
        "v29/README.md",
        state="stale",
        expected_value="2c6c5b32c76f4712ee2b2a81c0ee2593a36790a87c2bef1c7ddb87cf507853df",
        expected_status="stale",
        note="Known recomputability drift: current scoped README bytes are bound; the old C0 input-bundle digest is stale historical provenance only, with no accepted deviation.",
    ))
    artifact_bindings.extend([
        _binding_non_file(root, "v29/migrations.py#0005_runtime_projection", "v29/migrations.py", "embedded_step"),
        _binding_non_file(root, SECTION10_KEY, "docs/reviews/v29-g1-conformance.md", "delimited_section"),
        _binding_non_file(root, SCOPE_MATRIX_KEY, "docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md", "delimited_section"),
    ])

    entries: list[dict[str, object]] = []
    ordinary_meta = {
        "contracts": ("v29/tests/test_contracts.py", "disposable_scratch_only", "current_regression", "candidate_input", "foundation-v2"),
        "g1-vector-runner": ("v29/tests/test_g1_vector_runner.py", "none", "historical_regression", "none", "none"),
        "session-g1-default": ("v29/tests/test_session.py", "none", "current_regression", "candidate_input", "foundation-v2"),
        "session-g1-r-structural": ("v29/tests/test_session.py", "none", "current_regression", "candidate_input", "foundation-v2"),
    }
    for key in sorted(ordinary):
        evidence = ordinary[key]
        result = evidence["canonical_result"]
        harness_path, db_policy, evidence_class, credit_class, credit_scope = ordinary_meta[key]
        entries.append(_index_entry(
            evidence_id=str(evidence["evidence_id"]),
            evidence_class=evidence_class,
            credit_class=credit_class,
            credit_scope=credit_scope,
            artifact_refs=[raw_ref(evidence_paths[key], "machine_packaged_execution_evidence_file", "raw sha256 of the c3-r2 machine-packaged execution evidence file")],
            harness_id=key,
            harness_path=harness_path,
            harness_digest=harness_file(harness_path),
            harness_availability="in_tree",
            test_id=key,
            command=list(result["command"]["argv"]),
            recompute_kind="command",
            commands=[list(result["command"]["argv"])],
            rules=["Rerunning after the same frozen c3 input produces new execution evidence; compare canonical result and input-binding digests rather than claiming byte replay."],
            database_policy=db_policy,
            verdict="pass",
            result_digest=dict(evidence["canonical_result_digest"]),
            exit_code=0,
            state="partially_recomputable",
            limitations=["ordinary c3 regression evidence is prerequisite candidate input only; it is not final migration mechanism revalidation, signoff, gate pass, or credit"] + (["historical G1 vector rerun carries credit none even though the current execution is bound"] if key == "g1-vector-runner" else []),
        ))

    static_meta = {
        "fv2-validation-regression": "v29/tests/test_fv2_validation.py",
        "non-file-keys-scope-matrix": "v29/validation/fv2_validator.py",
    }
    static_paths = {
        "fv2-validation-regression": machine_paths["static_fv2_validation"],
        "non-file-keys-scope-matrix": machine_paths["static_non_file"],
    }
    for key in sorted(static_evidence):
        evidence = static_evidence[key]
        result = evidence["canonical_result"]
        entries.append(_index_entry(
            evidence_id=str(evidence["evidence_id"]),
            evidence_class="static_validation",
            credit_class="candidate_input",
            credit_scope="foundation-v2",
            artifact_refs=[raw_ref(static_paths[key], "machine_packaged_static_validation_evidence_file", "raw sha256 of the c3-r2 static-validation evidence file")],
            harness_id=key,
            harness_path=static_meta[key],
            harness_digest=harness_file(static_meta[key]),
            harness_availability="in_tree",
            test_id=key,
            command=list(result["command"]["argv"]),
            recompute_kind="command",
            commands=[list(result["command"]["argv"])],
            rules=["Static validation is offline-only and uses the exact frozen c3 input binding; it does not execute migration final mode."],
            database_policy="none",
            verdict="pass",
            result_digest=dict(evidence["canonical_result_digest"]),
            exit_code=0,
            state="partially_recomputable",
            limitations=["static validation evidence is prerequisite candidate input only and does not prove the final acceptance aggregate"],
        ))

    machine_entries = [
        ("c3-input-bundle", machine_paths["input_bundle"], "exact c3 input-bundle assembly"),
        ("c3-packaging-negative-matrix", machine_paths["negative_matrix"], "c3 packaging fail-closed negative matrix"),
        ("c3-accepted-deviations-empty", machine_paths["accepted_deviations"], "explicit empty accepted-deviation set"),
        ("c3-historical-lineage-derived", machine_paths["historical_lineage"], "derived historical lineage representation"),
        ("c3-scope-matrix-coverage", machine_paths["scope_coverage"], "scope-matrix coverage map with exact c3 evidence bindings and explicit unresolved rows"),
    ]
    for evidence_id, path, label in machine_entries:
        digest = _generated_file_digest_ref(root, path, "raw sha256 of the " + label + " artifact")
        entries.append(_index_entry(
            evidence_id=evidence_id,
            evidence_class="candidate_evidence",
            credit_class="candidate_input",
            credit_scope="foundation-v2",
            artifact_refs=[_artifact_ref("machine_artifact_file", digest, path)],
            harness_id=None,
            harness_path=None,
            harness_digest=_missing_digest("not applicable; machine artifact is derived from pinned c3 inputs"),
            harness_availability="not_applicable",
            test_id=evidence_id,
            command=["uv", "run", "--offline", "--frozen", "python", "-m", "v29.validation.fv2_validator", "validate-c3-package", "--c3-revision", "r2"],
            recompute_kind="rule",
            commands=[],
            rules=["Recompute from the pinned c3 input inventory and scoped implementation inputs; generated output bytes are not part of the scoped input digest."],
            database_policy="none",
            verdict="not_proven",
            result_digest=digest,
            exit_code=None,
            state="partially_recomputable",
            limitations=["machine packaging artifact only; not evidence of final acceptance, signoff, gate pass, or credit"],
        ))

    vector_ref = raw_ref(machine_paths["vector_state"], "vector_partition_state_artifact", "raw sha256 of the explicit missing/not-proven vector state artifact")
    entries.append(_index_entry(
        evidence_id="foundation-v2-vector-partition",
        evidence_class="candidate_evidence",
        credit_class="candidate_input",
        credit_scope="foundation-v2",
        artifact_refs=[vector_ref],
        harness_id=None,
        harness_path=None,
        harness_digest=_missing_digest("not applicable; vector partition is missing rather than executed"),
        harness_availability="not_applicable",
        test_id="foundation-v2-vector-partition",
        command=[],
        recompute_kind="none",
        commands=[],
        rules=[],
        database_policy="none",
        verdict="not_proven",
        result_digest=_missing_digest("vector partition/receipt/coverage payload is missing"),
        exit_code=None,
        state="missing",
        limitations=["the exact vector universe/partition rule, receipt payload contract, coverage payload contract, validation separation rules, and c3-bound execution evidence are missing"],
    ))

    entries.append(_index_entry(
        evidence_id="c3-migration-mechanism-revalidation.c3-r2",
        evidence_class="mechanism_evidence",
        credit_class="candidate_input",
        credit_scope="foundation-v2",
        artifact_refs=[],
        harness_id="fv2-final-migration-mechanism-revalidation-c3-r1",
        harness_path="v29/tests/fv2_final_migration_revalidation_harness.py",
        harness_digest=harness_file("v29/tests/fv2_final_migration_revalidation_harness.py"),
        harness_availability="in_tree",
        test_id="final-migration-mechanism-revalidation",
        command=["uv", "run", "--offline", "--frozen", "python", "v29/tests/fv2_final_migration_revalidation_harness.py", "--run-c3-final"],
        recompute_kind="none",
        commands=[],
        rules=[],
        database_policy="disposable_scratch_only",
        verdict="not_run",
        result_digest=_missing_digest("final migration mechanism revalidation remains not_attempted in WI2-r2"),
        exit_code=None,
        state="not_attempted",
        limitations=["WI2 implements but does not execute final migration revalidation; scratch lifecycle, exact fixtures, cleanup, and target-class proof remain unexecuted"],
    ))

    report_digest = fixed_digest_ref(sha256_bytes(read_scoped_file_bytes(root, "docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md")), "raw_bytes", "retry-1 public report raw sha256 recomputed during c3 WI2-r2 packaging")
    entries.append(_index_entry(
        evidence_id="mig-dryrun-retry-1-historical-exact-input",
        evidence_class="mechanism_evidence",
        credit_class="candidate_input",
        credit_scope="foundation-v2",
        artifact_refs=[
            _artifact_ref("retry1_public_report", report_digest, "docs/reviews/v29-fb-mig-dryrun-retry-1-report-2026-12-16.md"),
            _artifact_ref("retry1_harness_external_digest", {"algorithm": "sha256", "kind": "raw_bytes", "status": "fixed", "value": "19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a", "detail": "external retry-1 harness digest; bytes are not in tree"}, None),
            _artifact_ref("retry1_raw_evidence_external_digest", {"algorithm": "sha256", "kind": "raw_bytes", "status": "fixed", "value": "7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9", "detail": "external retry-1 raw evidence digest; bytes are not in tree"}, None),
        ],
        harness_id="mig-dryrun-retry-1-harness",
        harness_path=None,
        harness_digest={"algorithm": "sha256", "kind": "raw_bytes", "status": "fixed", "value": "19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a", "detail": "external retry-1 harness digest; bytes unavailable"},
        harness_availability="bytes_not_in_tree",
        test_id="mig-dryrun-retry-1",
        command=[],
        recompute_kind="none",
        commands=[],
        rules=[],
        database_policy="disposable_scratch_only",
        verdict="pass",
        result_digest=report_digest,
        exit_code=None,
        state="unrecomputable",
        limitations=["retry-1 is exact-input historical mechanism evidence only", "harness bytes and raw evidence bytes are unavailable, so exact recomputation is impossible", "it is never final-candidate migration mechanism revalidation"],
    ))

    counts = {"stale": 0, "missing": 0, "unrecomputable": 0, "not_attempted": 0}
    for binding in artifact_bindings:
        state = binding.get("binding_state")
        if state in counts:
            counts[state] += 1
    for entry in entries:
        state = entry.get("recomputability_state")
        if state in counts:
            counts[state] += 1

    document = {
        "schema_id": INDEX_SCHEMA,
        "v": 1,
        "domain": "v29.foundation-v2.evidence-index.v1",
        "profile_id": "foundation-v2",
        "index_id": "foundation-v2-recomputable-evidence-index-candidate-c3-wi2-r2",
        "artifact_status": "candidate",
        "subject_identity": {
            "git_commit": None,
            "git_tree": None,
            "worktree_digest": dict(assembly["scoped_worktree"]["digest_ref"]),
            "input_bundle_digest": dict(assembly["input_bundle"]["digest_ref"]),
        },
        "artifact_bindings": artifact_bindings,
        "evidence_entries": entries,
        "stale_missing_unrecomputable_summary": counts,
        "downstream_references_allowed": False,
    }
    _self_digest_c3(document, INDEX_SCHEMA)
    return document


def c3_output_paths(revision: str = "r2") -> dict[str, str]:
    if revision != "r2":
        raise PackagingInputError("schema_shape_invalid", "unsupported_c3_revision", "this remediated implementation writes only the c3-r2/c3-wi2-r2 revision; c3-r1 artifacts are preserved and never regenerated")
    ev = ".c3-r2.json"
    pkg = ".c3-wi2-r2.json"
    return {
        "input_bundle": "v29/validation/candidate/c3-input-bundle" + ev,
        "negative_matrix": "v29/validation/candidate/c3-packaging-negative-matrix" + ev,
        "historical_lineage": "v29/validation/candidate/c3-historical-lineage" + ev,
        "vector_state": "v29/validation/candidate/c3-vector-partition-state" + ev,
        "accepted_deviations": "v29/validation/candidate/c3-accepted-deviations" + ev,
        "scope_coverage": "v29/validation/candidate/c3-scope-matrix-coverage" + ev,
        "static_fv2_validation": "v29/validation/candidate/c3-static-validation-evidence-fv2-validation-regression" + ev,
        "static_non_file": "v29/validation/candidate/c3-static-validation-evidence-non-file-keys-scope-matrix" + ev,
        "static_package_validation": "v29/validation/candidate/c3-static-validation-evidence-c3-package-validation" + ev,
        "ordinary_contracts": "v29/validation/candidate/c3-ordinary-regression-evidence-contracts" + ev,
        "ordinary_g1_vector": "v29/validation/candidate/c3-ordinary-regression-evidence-g1-vector-runner" + ev,
        "ordinary_session_default": "v29/validation/candidate/c3-ordinary-regression-evidence-session-g1-default" + ev,
        "ordinary_session_g1r": "v29/validation/candidate/c3-ordinary-regression-evidence-session-g1-r-structural" + ev,
        "candidate_manifest": "v29/validation/candidate/foundation-v2-candidate-manifest" + pkg,
        "acceptance_input": "v29/validation/candidate/g1r-mechanism-acceptance-input" + pkg,
        "evidence_index": "v29/validation/candidate/recomputable-evidence-index" + pkg,
        "packaging_manifest": "v29/validation/candidate/c3-packaging-manifest" + pkg,
    }


def c3_validation_input_paths(revision: str = "r2") -> list[str]:
    paths = c3_output_paths(revision)
    downstream = {"packaging_manifest", "static_package_validation"}
    return [paths[key] for key in sorted(paths) if key not in downstream]


def cmd_validate_c3_package(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    revision = getattr(args, "c3_revision", "r2")
    try:
        paths = c3_output_paths(revision)
    except PackagingInputError as exc:
        _print({"valid": False, "credit_emitted": False, "errors": [{"code": exc.code, "case": exc.case, "message": exc.message}], "checked_artifacts": 0, "revision": revision})
        return 1
    required = c3_validation_input_paths(revision)
    errors = []
    documents = {}
    for rel in required:
        path = root / rel
        if not path.is_file() or path.is_symlink():
            errors.append({"code": "missing_file", "path": rel})
            continue
        try:
            documents[rel] = load_json_document(path)
        except Exception as exc:
            errors.append({"code": "invalid_json", "path": rel, "error_class": type(exc).__name__})
    if not errors:
        inventory, _ = load_c3_input_inventory(root)
        rows, _ = load_c3_scope_matrix_inventory(root)
        errors += [{"code": "vector_shape", "case": x} for x in validate_c3_vector_partition_state(documents[paths["vector_state"]])]
        errors += [{"code": "accepted_deviation_shape", "case": x} for x in validate_c3_accepted_deviation_set(documents[paths["accepted_deviations"]])]
        errors += [{"code": "scope_matrix_shape", "case": x} for x in validate_c3_scope_matrix_coverage(documents[paths["scope_coverage"]], rows)]
        lineage = build_c3_historical_lineage()
        packaged = documents[paths["historical_lineage"]].get("lineage")
        if packaged != lineage:
            errors.append({"code": "historical_lineage_shape", "case": "content_mismatch"})

        schema_docs, registry = load_local_schema_context(root / "v29/validation/schemas")
        schema_results = {}
        for key, schema in [("candidate_manifest", MANIFEST_SCHEMA), ("acceptance_input", ACCEPTANCE_SCHEMA), ("evidence_index", INDEX_SCHEMA)]:
            rel = paths[key]
            result = validate_document(documents[rel], schema, registry=registry, schema_documents=schema_docs, root=root)
            schema_results[key] = result
            if not result.valid:
                rendered = []
                for error in result.errors:
                    if isinstance(error, dict):
                        rendered.append({"code": error.get("code"), "case": error.get("details", {}).get("case") if isinstance(error.get("details"), dict) else None})
                    else:
                        rendered.append({"code": getattr(error, "code", None), "case": None})
                errors.append({"code": "candidate_schema_invalid", "path": rel, "errors": rendered})

        negative_value = documents[paths["negative_matrix"]].get("canonical_matrix_digest", {}).get("value")
        acceptance = documents[paths["acceptance_input"]]
        nonfile_digests = [entry.get("evidence_digest", {}).get("value") for entry in acceptance.get("non_file_artifact_key_evidence", [])]
        if not nonfile_digests or any(value != negative_value for value in nonfile_digests):
            errors.append({"code": "stale_negative_matrix_digest", "case": "non_file_evidence_digest_mismatch"})
        if "4f284acc457a045cc35919ac76ddb1c39f7984dc2e8dea28b090cd0da86e446f" in nonfile_digests:
            errors.append({"code": "stale_negative_matrix_digest", "case": "stale_c2_digest_reused"})

        vector_rows = [row for row in acceptance.get("ordinary_regression_evidence", []) if row.get("ref_id") == "test-g1-vector-runner-current-rerun-credit-none"]
        if len(vector_rows) != 1 or vector_rows[0].get("availability") != "fixed_current" or vector_rows[0].get("evidence_class") != "historical_regression" or vector_rows[0].get("credit", {}).get("class") != "none":
            errors.append({"code": "g1_vector_credit_binding_invalid", "case": "fixed_current_historical_credit_none_required"})

        index_text = json.dumps(documents[paths["evidence_index"]], ensure_ascii=False, sort_keys=True)
        if ".c2-r1.json" in index_text:
            errors.append({"code": "stale_c2_artifact_reference", "case": "c2_output_in_c3_index"})
        provenance_text = json.dumps({key: documents[paths[key]] for key in ("candidate_manifest", "acceptance_input", "evidence_index")}, ensure_ascii=False, sort_keys=True)
        for stale_phrase in ("during WI3", "during C-2 packaging"):
            if stale_phrase in provenance_text:
                errors.append({"code": "false_provenance", "case": stale_phrase})

        for row in documents[paths["scope_coverage"]].get("rows", []):
            for ref in row.get("evidence_refs", []):
                ev_path = ref.get("path")
                if type(ev_path) is not str or ev_path not in documents:
                    errors.append({"code": "scope_coverage_evidence_binding", "case": "missing_evidence_artifact", "row": row.get("row_number")})
                    continue
                actual = documents[ev_path].get("canonical_result_digest", {}).get("value")
                if ref.get("canonical_result_digest") != actual:
                    errors.append({"code": "scope_coverage_evidence_binding", "case": "canonical_digest_mismatch", "row": row.get("row_number")})
    payload = {"valid": not errors, "credit_emitted": False, "errors": errors, "checked_artifacts": len(required), "revision": revision, "validation_boundary": "pre_downstream_packaging_manifest_and_self_evidence_non_circular"}
    _print(payload)
    return 0 if not errors else 1


def cmd_package_c3_candidate(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    revision = getattr(args, "c3_revision", "r2")
    try:
        paths = c3_output_paths(revision)
        for rel in paths.values():
            if (root / rel).exists() or (root / rel).is_symlink():
                raise PackagingInputError("unrecomputable_input", "output_exists", "refusing to overwrite existing c3 output: " + rel)
        assembly = assemble_c3_input_bundle(root)
        validator_subset = compute_c3_validator_implementation_digest(root)
        negative = run_c3_packaging_negative_matrix(root, assembly, validator_subset)
        if not negative["all_cases_passed"]:
            raise PackagingInputError("schema_shape_invalid", "negative_matrix_failed", "c3 packaging negative matrix did not fail closed in every case")
        inv, _ = load_c3_input_inventory(root)
        rows, _ = load_c3_scope_matrix_inventory(root)
        lineage = build_c3_historical_lineage()
        lineage_digest = historical_lineage_digest(lineage)

        static_specs = [
            ("fv2-validation-regression", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py", paths["static_fv2_validation"], ["v29/tests/test_fv2_validation.py", "v29/validation/fv2_core.py", "v29/validation/fv2_validator.py", "v29/validation/artifact_keys.py"]),
            ("non-file-keys-scope-matrix", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys", paths["static_non_file"], ["v29/validation/fv2_validator.py", "v29/validation/fv2_core.py", "v29/validation/artifact_keys.py", "v29/migrations.py"]),
        ]
        ordinary_specs = [
            ("contracts", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py", paths["ordinary_contracts"], "current_regression", ["v29/tests/test_contracts.py"]),
            ("g1-vector-runner", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py", paths["ordinary_g1_vector"], "historical_regression", ["v29/tests/test_g1_vector_runner.py", "v29/g1_vector_runner.py"]),
            ("session-g1-default", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py", paths["ordinary_session_default"], "current_regression", ["v29/tests/test_session.py", "v29/runtime/session.py"]),
            ("session-g1-r-structural", "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r", paths["ordinary_session_g1r"], "current_regression", ["v29/tests/test_session.py", "v29/runtime/session.py"]),
        ]
        static_evidence = {}
        ordinary = {}
        evidence_paths = {}
        for key, shell, rel, sources in static_specs:
            evidence = execute_c3_command(root, command_shell=shell, runner_id="fv2-" + key, evidence_id="c3-static-validation-" + key, evidence_class="static_validation", result_domain=STATIC_VALIDATION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=sources, database_policy="none")
            if evidence["canonical_result"]["exit_code"] != 0:
                raise PackagingInputError("schema_shape_invalid", "static_validation_nonzero", "static validation command exited nonzero: " + key)
            static_evidence[key] = evidence
        for key, shell, rel, cls, sources in ordinary_specs:
            evidence = execute_c3_command(root, command_shell=shell, runner_id="c3-ordinary-" + key, evidence_id="c3-ordinary-regression-" + key, evidence_class=cls, result_domain=EXECUTION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=sources, database_policy="disposable_scratch_only" if key == "contracts" else "none")
            if evidence["canonical_result"]["exit_code"] != 0:
                raise PackagingInputError("schema_shape_invalid", "ordinary_regression_nonzero", "ordinary regression command exited nonzero: " + key)
            ordinary[key] = evidence
            evidence_paths[key] = rel

        coverage_bindings = {}
        for key, evidence in static_evidence.items():
            rel = paths["static_fv2_validation"] if key == "fv2-validation-regression" else paths["static_non_file"]
            coverage_bindings[key] = {"evidence_id": evidence["evidence_id"], "path": rel, "canonical_result_digest": evidence["canonical_result_digest"]["value"]}
        for key, evidence in ordinary.items():
            coverage_bindings[key] = {"evidence_id": evidence["evidence_id"], "path": evidence_paths[key], "canonical_result_digest": evidence["canonical_result_digest"]["value"]}

        initial_outputs = {
            paths["input_bundle"]: _c3_input_bundle_artifact(assembly),
            paths["negative_matrix"]: negative,
            paths["historical_lineage"]: {"artifact_status": "c3_derived_historical_lineage_non_evidence", "lineage": lineage, "derived_lineage_digest": fixed_digest_ref(lineage_digest, "canonical_domain", "derived lineage digest; no original v1 machine manifest exists"), "credit_emitted": False},
            paths["vector_state"]: build_c3_vector_partition_state(inv),
            paths["accepted_deviations"]: build_c3_accepted_deviations(),
            paths["scope_coverage"]: build_c3_scope_matrix_coverage(rows, coverage_bindings, revision=revision),
        }
        for key, rel in (("fv2-validation-regression", paths["static_fv2_validation"]), ("non-file-keys-scope-matrix", paths["static_non_file"])):
            initial_outputs[rel] = static_evidence[key]
        for key, rel in evidence_paths.items():
            initial_outputs[rel] = ordinary[key]

        written = {}
        created: list[Path] = []
        try:
            for rel, document in initial_outputs.items():
                written[rel] = write_json_oxcl(root / rel, document)
                created.append(root / rel)
            verify_c3_input_bundle_unchanged(root, assembly)

            manifest = _build_c3_manifest(root, assembly, validator_subset, lineage_digest)
            acceptance = _build_c3_acceptance(root, assembly, ordinary, evidence_paths, negative)
            index = _build_c3_evidence_index(root, assembly, ordinary, static_evidence, evidence_paths, paths)

            schema_docs, registry = load_local_schema_context(root / "v29/validation/schemas")
            invalid = []
            for document, schema, label in ((manifest, MANIFEST_SCHEMA, "manifest"), (acceptance, ACCEPTANCE_SCHEMA, "acceptance"), (index, INDEX_SCHEMA, "evidence-index")):
                result = validate_document(document, schema, registry=registry, schema_documents=schema_docs, root=root)
                if not result.valid:
                    invalid.append(label + ":" + ",".join(sorted({error.get("code", "unknown") for error in result.errors if isinstance(error, dict)})))
            if invalid:
                raise PackagingInputError("schema_shape_invalid", "c3_preliminary_object_validation_failed", "preliminary c3 schema validation failed before writing: " + ";".join(invalid))

            preliminary_outputs = {
                paths["candidate_manifest"]: manifest,
                paths["acceptance_input"]: acceptance,
                paths["evidence_index"]: index,
            }
            for rel, document in preliminary_outputs.items():
                written[rel] = write_json_oxcl(root / rel, document)
                created.append(root / rel)
            verify_c3_input_bundle_unchanged(root, assembly)

            validation_shell = "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator validate-c3-package --c3-revision r2"
            package_evidence = execute_c3_command(root, command_shell=validation_shell, runner_id="fv2-c3-package-validation", evidence_id="c3-static-validation-c3-package-validation", evidence_class="static_validation", result_domain=STATIC_VALIDATION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=["v29/validation/fv2_validator.py", "v29/validation/fv2_core.py"], database_policy="none")
            if package_evidence["canonical_result"]["exit_code"] != 0:
                raise PackagingInputError("schema_shape_invalid", "c3_package_validation_failed", "explicit non-circular c3 package validation did not exit zero")
            written[paths["static_package_validation"]] = write_json_oxcl(root / paths["static_package_validation"], package_evidence)
            created.append(root / paths["static_package_validation"])
            verify_c3_input_bundle_unchanged(root, assembly)

            packaging_manifest = {
                "artifact_status": "wi2_packaging_manifest_non_evidence",
                "package_revision": "c3-wi2-r2",
                "scope_id": C3_SCOPE_ID,
                "input_bundle_rule_id": C3_INPUT_BUNDLE_RULE_ID,
                "worktree_digest": assembly["scoped_worktree"]["digest"],
                "input_bundle_digest": assembly["input_bundle"]["digest"],
                "validator_implementation": validator_subset,
                "negative_matrix_digest": negative["canonical_matrix_digest"],
                "candidate_manifest_digest": manifest["manifest_digest"],
                "acceptance_package_digest": acceptance["package_digest"],
                "evidence_index_digest": index["index_digest"],
                "machine_artifact_file_sha256": {rel: written[rel] for rel in sorted(written)},
                "ordinary_regression": {key: {"evidence_path": evidence_paths[key], "canonical_result_digest": ordinary[key]["canonical_result_digest"], "exit_code": ordinary[key]["canonical_result"]["exit_code"], "command": ordinary[key]["canonical_result"]["command"]["shell"]} for key in sorted(ordinary)},
                "static_validation": {
                    "fv2-validation-regression": {"evidence_path": paths["static_fv2_validation"], "canonical_result_digest": static_evidence["fv2-validation-regression"]["canonical_result_digest"], "exit_code": static_evidence["fv2-validation-regression"]["canonical_result"]["exit_code"]},
                    "non-file-keys-scope-matrix": {"evidence_path": paths["static_non_file"], "canonical_result_digest": static_evidence["non-file-keys-scope-matrix"]["canonical_result_digest"], "exit_code": static_evidence["non-file-keys-scope-matrix"]["canonical_result"]["exit_code"]},
                    "c3-package-validation": {"evidence_path": paths["static_package_validation"], "canonical_result_digest": package_evidence["canonical_result_digest"], "exit_code": package_evidence["canonical_result"]["exit_code"], "command": package_evidence["canonical_result"]["command"]["shell"]},
                },
                "validation_boundary": "validate-c3-package checks only pre-downstream package inputs; the packaging manifest and validation self-evidence are downstream and non-circularly excluded",
                "credit_emitted": False,
                "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
            }
            written[paths["packaging_manifest"]] = write_json_oxcl(root / paths["packaging_manifest"], packaging_manifest)
            created.append(root / paths["packaging_manifest"])
        except Exception:
            for target in reversed(created):
                try:
                    target.unlink()
                except OSError:
                    pass
            raise
        _print({
            "valid": True,
            "credit_emitted": False,
            "revision": revision,
            "worktree_digest": assembly["scoped_worktree"]["digest"],
            "input_bundle_digest": assembly["input_bundle"]["digest"],
            "validator_implementation_digest": validator_subset["digest"],
            "negative_matrix": negative["matrix"]["summary"],
            "written_file_sha256": written,
        })
        return 0
    except PackagingInputError as exc:
        _print({"valid": False, "credit_emitted": False, "revision": revision, "error": exc.as_dict()})
        return 1


C4_EVIDENCE_PATHS = {
    "contracts": "v29/validation/candidate/c4-ordinary-regression-evidence-contracts.c4-r2.json",
    "g1-vector-runner": "v29/validation/candidate/c4-ordinary-regression-evidence-g1-vector-runner.c4-r2.json",
    "session-g1-default": "v29/validation/candidate/c4-ordinary-regression-evidence-session-g1-default.c4-r2.json",
    "session-g1-r-structural": "v29/validation/candidate/c4-ordinary-regression-evidence-session-g1-r-structural.c4-r2.json",
    "static-fv2-validation": "v29/validation/candidate/c4-static-validation-evidence-fv2-validation-regression.c4-r2.json",
    "static-non-file": "v29/validation/candidate/c4-static-validation-evidence-non-file-keys-scope-matrix.c4-r2.json",
    "negative-matrix": "v29/validation/candidate/c4-packaging-negative-matrix.c4-r2.json",
    "input-bundle": "v29/validation/candidate/c4-input-bundle.c4-r2.json",
    "packaging-manifest": "v29/validation/candidate/c4-wi2-evidence-packaging-manifest.c4-r2.json",
    "implementation-freeze": "v29/validation/candidate/c4-wi2-implementation-freeze.c4-r2.json",
}

C4_COMMANDS = {
    "contracts": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py",
        "runner_id": "v29/tests/test_contracts.py",
        "evidence_id": "c4-ordinary-regression-contracts",
        "evidence_class": "current_regression",
        "database_policy": "disposable_scratch_only",
        "sources": ["v29/tests/test_contracts.py", "v29/migrations.py", "v29/environment_policy.py"],
    },
    "g1-vector-runner": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py",
        "runner_id": "v29/tests/test_g1_vector_runner.py",
        "evidence_id": "c4-ordinary-regression-g1-vector-runner",
        "evidence_class": "historical_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_g1_vector_runner.py", "v29/g1_vector_runner.py"],
    },
    "session-g1-default": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py",
        "runner_id": "v29/tests/test_session.py --profile g1",
        "evidence_id": "c4-ordinary-regression-session-g1-default",
        "evidence_class": "current_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_session.py", "v29/runtime/session.py"],
    },
    "session-g1-r-structural": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r",
        "runner_id": "v29/tests/test_session.py --profile g1-r",
        "evidence_id": "c4-ordinary-regression-session-g1-r-structural",
        "evidence_class": "current_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_session.py", "v29/runtime/session.py"],
    },
}

C4_STATIC_COMMANDS = {
    "static-fv2-validation": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py",
        "runner_id": "v29/tests/test_fv2_validation.py",
        "evidence_id": "c4-static-validation-fv2-validation-regression",
        "evidence_class": "static_validation",
        "database_policy": "none",
        "sources": ["v29/tests/test_fv2_validation.py", "v29/validation/fv2_core.py", "v29/validation/fv2_validator.py", "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json"],
    },
    "static-non-file": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys",
        "runner_id": "v29.validation.fv2_validator check-non-file-keys",
        "evidence_id": "c4-static-validation-non-file-keys-scope-matrix",
        "evidence_class": "static_validation",
        "database_policy": "none",
        "sources": ["v29/validation/fv2_validator.py", "v29/validation/artifact_keys.py", "v29/migrations.py"],
    },
}


def _c4_harness_and_fixture_digests(root: Path) -> dict[str, str]:
    harness_path = root / "v29/tests/fv2_final_migration_revalidation_harness.py"
    spec = importlib.util.spec_from_file_location("fv2_c4_harness_input_freeze", harness_path)
    if spec is None or spec.loader is None:
        raise PackagingInputError("missing_input", "c4_harness", "c4 harness cannot be loaded for fixture digest recomputation")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {
        "harness_sha256": sha256_bytes(harness_path.read_bytes()),
        "fixture_manifest_digest": module.fixture_manifest_digest(),
        "final_migration_schema_sha256": sha256_bytes((root / "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json").read_bytes()),
    }


def cmd_package_c4_wi2_evidence(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    created: list[Path] = []
    try:
        assembly = assemble_c4_input_bundle(root)
        validator_digest = compute_c4_validator_implementation_digest(root)
        implementation_digests = _c4_harness_and_fixture_digests(root)
        bundle_doc = {
            "artifact_status": "c4_wi2_input_bundle_identity", "v": 1, "scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "path_count": assembly["scoped_worktree"]["path_count"],
            "input_bundle_digest": assembly["input_bundle"]["digest"], "file_row_count": assembly["input_bundle"]["file_row_count"],
            "validator_implementation_digest": validator_digest["digest"], "identity": assembly["input_bundle"]["identity"],
            "credit_emitted": False, "non_claims": ["not final migration execution evidence", "not gate credit", "not vector/receipt/coverage closure"],
        }
        outputs: dict[str, str] = {}
        outputs["input-bundle"] = write_json_oxcl(root / C4_EVIDENCE_PATHS["input-bundle"], bundle_doc); created.append(root / C4_EVIDENCE_PATHS["input-bundle"])
        negative_matrix = run_c4_packaging_negative_matrix(root, assembly)
        outputs["negative-matrix"] = write_json_oxcl(root / C4_EVIDENCE_PATHS["negative-matrix"], negative_matrix); created.append(root / C4_EVIDENCE_PATHS["negative-matrix"])
        ordinary: dict[str, object] = {}
        for key, spec in C4_COMMANDS.items():
            evidence = execute_c4_command(root, command_shell=spec["shell"], runner_id=spec["runner_id"], evidence_id=spec["evidence_id"], evidence_class=spec["evidence_class"], result_domain=EXECUTION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=spec["sources"], database_policy=spec["database_policy"], timeout_seconds=1800, limitations=["ordinary regression evidence is prerequisite candidate input only and is not final migration mechanism revalidation"])
            failures = assess_c4_execution_evidence(evidence, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class=spec["evidence_class"], expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
            if failures:
                raise PackagingInputError("schema_shape_invalid", key, "c4 ordinary evidence self-assessment failed: " + ",".join(row["case"] for row in failures))
            ordinary[key] = evidence
            outputs[key] = write_json_oxcl(root / C4_EVIDENCE_PATHS[key], evidence); created.append(root / C4_EVIDENCE_PATHS[key])
        static_evidence: dict[str, object] = {}
        for key, spec in C4_STATIC_COMMANDS.items():
            evidence = execute_c4_command(root, command_shell=spec["shell"], runner_id=spec["runner_id"], evidence_id=spec["evidence_id"], evidence_class=spec["evidence_class"], result_domain=STATIC_VALIDATION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=spec["sources"], database_policy=spec["database_policy"], timeout_seconds=1800, limitations=["static validation evidence is offline shape/provenance validation only and is not migration execution evidence"])
            failures = assess_c4_execution_evidence(evidence, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class=spec["evidence_class"], expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
            if failures:
                raise PackagingInputError("schema_shape_invalid", key, "c4 static evidence self-assessment failed: " + ",".join(row["case"] for row in failures))
            static_evidence[key] = evidence
            outputs[key] = write_json_oxcl(root / C4_EVIDENCE_PATHS[key], evidence); created.append(root / C4_EVIDENCE_PATHS[key])
        verify_c4_input_bundle_unchanged(assembly, root)
        freeze_doc = {
            "artifact_status": "c4_wi2_implementation_freeze", "v": 1, "scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"],
            "implementation_freeze_state": "frozen_for_wi2_packaging", "final_migration_revalidation": "not_attempted_in_wi2",
            "implementation_input_digests": implementation_digests,
            "vector_universe_state": "missing", "vector_partition_state": "missing", "receipt_payload_contract_state": "missing", "coverage_payload_contract_state": "missing", "readme_row_10_state": "continued_not_closed",
            "credit_emitted": False, "non_claims": ["no signoff", "no gate pass", "no credit", "no migration authorization", "no final migration execution"],
        }
        outputs["implementation-freeze"] = write_json_oxcl(root / C4_EVIDENCE_PATHS["implementation-freeze"], freeze_doc); created.append(root / C4_EVIDENCE_PATHS["implementation-freeze"])
        manifest = {
            "artifact_status": "c4_wi2_evidence_packaging_manifest", "v": 1, "scope_id": C4_SCOPE_ID, "input_bundle_rule_id": C4_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"],
            "negative_matrix": {"path": C4_EVIDENCE_PATHS["negative-matrix"], "sha256": outputs["negative-matrix"], "case_count": negative_matrix["case_count"], "all_ok": negative_matrix["all_ok"]},
            "ordinary_regression": {key: {"path": C4_EVIDENCE_PATHS[key], "sha256": outputs[key], "command": ordinary[key]["canonical_result"]["command"]["shell"], "exit_code": ordinary[key]["canonical_result"]["exit_code"], "canonical_result_digest": ordinary[key]["canonical_result_digest"]} for key in sorted(ordinary)},
            "static_validation": {key: {"path": C4_EVIDENCE_PATHS[key], "sha256": outputs[key], "command": static_evidence[key]["canonical_result"]["command"]["shell"], "exit_code": static_evidence[key]["canonical_result"]["exit_code"], "canonical_result_digest": static_evidence[key]["canonical_result_digest"]} for key in sorted(static_evidence)},
            "implementation_freeze": {"path": C4_EVIDENCE_PATHS["implementation-freeze"], "sha256": outputs["implementation-freeze"]},
            "implementation_input_digests": implementation_digests,
            "input_bundle": {"path": C4_EVIDENCE_PATHS["input-bundle"], "sha256": outputs["input-bundle"]},
            "final_migration_revalidation_execution": "not_attempted_wi3_only", "credit_emitted": False,
            "limitations": ["host executables and external pgembed PostgreSQL tree are outside repository scoped bytes", "stderr remains digest-only environment noise", "ordinary/static evidence does not prove final migration mechanism", "environment scrub proof is internally self-consistent machine evidence emitted by the harness/packaging path, not independent third-party verification"],
            "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
        }
        outputs["packaging-manifest"] = write_json_oxcl(root / C4_EVIDENCE_PATHS["packaging-manifest"], manifest); created.append(root / C4_EVIDENCE_PATHS["packaging-manifest"])
        _print({"valid": True, "credit_emitted": False, "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"], "written_file_sha256": outputs, "negative_matrix_all_ok": negative_matrix["all_ok"]})
        return 0
    except PackagingInputError as exc:
        for target in reversed(created):
            try: target.unlink()
            except OSError: pass
        _print({"valid": False, "credit_emitted": False, "error": exc.as_dict()})
        return 1


C5_EVIDENCE_PATHS = {
    "contracts": "v29/validation/candidate/c5-ordinary-regression-evidence-contracts.c5-r1.json",
    "g1-vector-runner": "v29/validation/candidate/c5-ordinary-regression-evidence-g1-vector-runner.c5-r1.json",
    "session-g1-default": "v29/validation/candidate/c5-ordinary-regression-evidence-session-g1-default.c5-r1.json",
    "session-g1-r-structural": "v29/validation/candidate/c5-ordinary-regression-evidence-session-g1-r-structural.c5-r1.json",
    "static-fv2-validation": "v29/validation/candidate/c5-static-validation-evidence-fv2-validation-regression.c5-r1.json",
    "static-non-file": "v29/validation/candidate/c5-static-validation-evidence-non-file-keys-scope-matrix.c5-r1.json",
    "negative-matrix": "v29/validation/candidate/c5-packaging-negative-matrix.c5-r1.json",
    "input-bundle": "v29/validation/candidate/c5-input-bundle.c5-r1.json",
    "packaging-manifest": "v29/validation/candidate/c5-wi2-evidence-packaging-manifest.c5-r1.json",
    "implementation-freeze": "v29/validation/candidate/c5-wi2-implementation-freeze.c5-r1.json",
}

C5_COMMANDS = {
    "contracts": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_contracts.py",
        "runner_id": "v29/tests/test_contracts.py",
        "evidence_id": "c5-ordinary-regression-contracts",
        "evidence_class": "current_regression",
        "database_policy": "disposable_scratch_only",
        "sources": ["v29/tests/test_contracts.py", "v29/migrations.py", "v29/environment_policy.py"],
    },
    "g1-vector-runner": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_g1_vector_runner.py",
        "runner_id": "v29/tests/test_g1_vector_runner.py",
        "evidence_id": "c5-ordinary-regression-g1-vector-runner",
        "evidence_class": "historical_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_g1_vector_runner.py", "v29/g1_vector_runner.py"],
    },
    "session-g1-default": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py",
        "runner_id": "v29/tests/test_session.py --profile g1",
        "evidence_id": "c5-ordinary-regression-session-g1-default",
        "evidence_class": "current_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_session.py", "v29/runtime/session.py"],
    },
    "session-g1-r-structural": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_session.py --profile g1-r",
        "runner_id": "v29/tests/test_session.py --profile g1-r",
        "evidence_id": "c5-ordinary-regression-session-g1-r-structural",
        "evidence_class": "current_regression",
        "database_policy": "none",
        "sources": ["v29/tests/test_session.py", "v29/runtime/session.py"],
    },
}

C5_STATIC_COMMANDS = {
    "static-fv2-validation": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python v29/tests/test_fv2_validation.py",
        "runner_id": "v29/tests/test_fv2_validation.py",
        "evidence_id": "c5-static-validation-fv2-validation-regression",
        "evidence_class": "static_validation",
        "database_policy": "none",
        "sources": ["v29/tests/test_fv2_validation.py", "v29/validation/fv2_core.py", "v29/validation/fv2_validator.py", "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json"],
    },
    "static-non-file": {
        "shell": "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python -m v29.validation.fv2_validator check-non-file-keys",
        "runner_id": "v29.validation.fv2_validator check-non-file-keys",
        "evidence_id": "c5-static-validation-non-file-keys-scope-matrix",
        "evidence_class": "static_validation",
        "database_policy": "none",
        "sources": ["v29/validation/fv2_validator.py", "v29/validation/artifact_keys.py", "v29/migrations.py"],
    },
}


def _c5_harness_and_fixture_digests(root: Path) -> dict[str, str]:
    harness_path = root / "v29/tests/fv2_final_migration_revalidation_harness.py"
    spec = importlib.util.spec_from_file_location("fv2_c5_harness_input_freeze", harness_path)
    if spec is None or spec.loader is None:
        raise PackagingInputError("missing_input", "c5_harness", "c5 harness cannot be loaded for fixture digest recomputation")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {
        "harness_sha256": sha256_bytes(harness_path.read_bytes()),
        "fixture_manifest_digest": module.fixture_manifest_digest(),
        "final_migration_schema_sha256": sha256_bytes((root / "v29/validation/schemas/fv2-final-migration-revalidation-v1.schema.json").read_bytes()),
    }


def cmd_package_c5_wi2_evidence(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    created: list[Path] = []
    try:
        assembly = assemble_c5_input_bundle(root)
        validator_digest = compute_c5_validator_implementation_digest(root)
        implementation_digests = _c5_harness_and_fixture_digests(root)
        bundle_doc = {
            "artifact_status": "c5_wi2_input_bundle_identity", "v": 1, "scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "path_count": assembly["scoped_worktree"]["path_count"],
            "input_bundle_digest": assembly["input_bundle"]["digest"], "file_row_count": assembly["input_bundle"]["file_row_count"],
            "validator_implementation_digest": validator_digest["digest"], "identity": assembly["input_bundle"]["identity"],
            "credit_emitted": False, "non_claims": ["not final migration execution evidence", "not gate credit", "not vector/receipt/coverage closure"],
        }
        outputs: dict[str, str] = {}
        outputs["input-bundle"] = write_json_oxcl(root / C5_EVIDENCE_PATHS["input-bundle"], bundle_doc); created.append(root / C5_EVIDENCE_PATHS["input-bundle"])
        negative_matrix = run_c5_packaging_negative_matrix(root, assembly)
        outputs["negative-matrix"] = write_json_oxcl(root / C5_EVIDENCE_PATHS["negative-matrix"], negative_matrix); created.append(root / C5_EVIDENCE_PATHS["negative-matrix"])
        ordinary: dict[str, object] = {}
        for key, spec in C5_COMMANDS.items():
            evidence = execute_c5_command(root, command_shell=spec["shell"], runner_id=spec["runner_id"], evidence_id=spec["evidence_id"], evidence_class=spec["evidence_class"], result_domain=EXECUTION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=spec["sources"], database_policy=spec["database_policy"], timeout_seconds=1800, limitations=["ordinary regression evidence is prerequisite candidate input only and is not final migration mechanism revalidation"])
            failures = assess_c5_execution_evidence(evidence, expected_domain=EXECUTION_RESULT_DOMAIN, expected_evidence_class=spec["evidence_class"], expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
            if failures:
                raise PackagingInputError("schema_shape_invalid", key, "c5 ordinary evidence self-assessment failed: " + ",".join(row["case"] for row in failures))
            ordinary[key] = evidence
            outputs[key] = write_json_oxcl(root / C5_EVIDENCE_PATHS[key], evidence); created.append(root / C5_EVIDENCE_PATHS[key])
        static_evidence: dict[str, object] = {}
        for key, spec in C5_STATIC_COMMANDS.items():
            evidence = execute_c5_command(root, command_shell=spec["shell"], runner_id=spec["runner_id"], evidence_id=spec["evidence_id"], evidence_class=spec["evidence_class"], result_domain=STATIC_VALIDATION_RESULT_DOMAIN, assembly=assembly, runner_source_paths=spec["sources"], database_policy=spec["database_policy"], timeout_seconds=1800, limitations=["static validation evidence is offline shape/provenance validation only and is not migration execution evidence"])
            failures = assess_c5_execution_evidence(evidence, expected_domain=STATIC_VALIDATION_RESULT_DOMAIN, expected_evidence_class=spec["evidence_class"], expected_worktree_digest=assembly["scoped_worktree"]["digest"], expected_input_bundle_digest=assembly["input_bundle"]["digest"])
            if failures:
                raise PackagingInputError("schema_shape_invalid", key, "c5 static evidence self-assessment failed: " + ",".join(row["case"] for row in failures))
            static_evidence[key] = evidence
            outputs[key] = write_json_oxcl(root / C5_EVIDENCE_PATHS[key], evidence); created.append(root / C5_EVIDENCE_PATHS[key])
        verify_c5_input_bundle_unchanged(assembly, root)
        freeze_doc = {
            "artifact_status": "c5_wi2_implementation_freeze", "v": 1, "scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"],
            "implementation_freeze_state": "frozen_for_wi2_packaging", "final_migration_revalidation": "not_attempted_in_wi2",
            "implementation_input_digests": implementation_digests,
            "vector_universe_state": "missing", "vector_partition_state": "missing", "receipt_payload_contract_state": "missing", "coverage_payload_contract_state": "missing", "readme_row_10_state": "continued_not_closed",
            "credit_emitted": False, "non_claims": ["no signoff", "no gate pass", "no credit", "no migration authorization", "no final migration execution"],
        }
        outputs["implementation-freeze"] = write_json_oxcl(root / C5_EVIDENCE_PATHS["implementation-freeze"], freeze_doc); created.append(root / C5_EVIDENCE_PATHS["implementation-freeze"])
        manifest = {
            "artifact_status": "c5_wi2_evidence_packaging_manifest", "v": 1, "scope_id": C5_SCOPE_ID, "input_bundle_rule_id": C5_INPUT_BUNDLE_RULE_ID,
            "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"],
            "negative_matrix": {"path": C5_EVIDENCE_PATHS["negative-matrix"], "sha256": outputs["negative-matrix"], "case_count": negative_matrix["case_count"], "all_ok": negative_matrix["all_ok"]},
            "ordinary_regression": {key: {"path": C5_EVIDENCE_PATHS[key], "sha256": outputs[key], "command": ordinary[key]["canonical_result"]["command"]["shell"], "exit_code": ordinary[key]["canonical_result"]["exit_code"], "canonical_result_digest": ordinary[key]["canonical_result_digest"]} for key in sorted(ordinary)},
            "static_validation": {key: {"path": C5_EVIDENCE_PATHS[key], "sha256": outputs[key], "command": static_evidence[key]["canonical_result"]["command"]["shell"], "exit_code": static_evidence[key]["canonical_result"]["exit_code"], "canonical_result_digest": static_evidence[key]["canonical_result_digest"]} for key in sorted(static_evidence)},
            "implementation_freeze": {"path": C5_EVIDENCE_PATHS["implementation-freeze"], "sha256": outputs["implementation-freeze"]},
            "implementation_input_digests": implementation_digests,
            "input_bundle": {"path": C5_EVIDENCE_PATHS["input-bundle"], "sha256": outputs["input-bundle"]},
            "final_migration_revalidation_execution": "not_attempted_wi3_only", "credit_emitted": False,
            "limitations": ["host executables and external pgembed PostgreSQL tree are outside repository scoped bytes", "stderr remains digest-only environment noise", "ordinary/static evidence does not prove final migration mechanism", "environment scrub proof is internally self-consistent machine evidence emitted by the harness/packaging path, not independent third-party verification"],
            "non_claims": ["not owner signoff", "not gate pass", "not foundation-v2 credit", "not G2+ credit", "not migration authorization", "not final-candidate migration mechanism revalidation"],
        }
        outputs["packaging-manifest"] = write_json_oxcl(root / C5_EVIDENCE_PATHS["packaging-manifest"], manifest); created.append(root / C5_EVIDENCE_PATHS["packaging-manifest"])
        _print({"valid": True, "credit_emitted": False, "worktree_digest": assembly["scoped_worktree"]["digest"], "input_bundle_digest": assembly["input_bundle"]["digest"], "validator_implementation_digest": validator_digest["digest"], "written_file_sha256": outputs, "negative_matrix_all_ok": negative_matrix["all_ok"]})
        return 0
    except PackagingInputError as exc:
        for target in reversed(created):
            try: target.unlink()
            except OSError: pass
        _print({"valid": False, "credit_emitted": False, "error": exc.as_dict()})
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="offline foundation-v2 candidate validator")
    parser.add_argument("--root", default=str(ROOT), help="repository root (default: current checkout root)")
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="validate artifact JSON file(s)")
    validate.add_argument("artifacts", nargs="+", help="artifact JSON path(s)")
    validate.add_argument("--schema", choices=[*SCHEMA_IDS, *SCHEMA_IDS.values()], help="expected schema when schema_id inference is insufficient or intentionally wrong")
    validate.set_defaults(func=cmd_validate)
    candidates = subparsers.add_parser("validate-candidates", help="validate the three Session C-1 candidate skeletons as a set")
    candidates.set_defaults(func=cmd_validate_candidates)
    non_file = subparsers.add_parser("check-non-file-keys", help="recompute the locally defined embedded-step and delimited-section artifact keys")
    non_file.set_defaults(func=cmd_check_non_file_keys)
    package_c2 = subparsers.add_parser("package-c2-candidate", help="assemble the Session C-2 WI2 candidate package and machine-packaged ordinary regression evidence")
    package_c2.set_defaults(func=cmd_package_c2_candidate)
    package_c3 = subparsers.add_parser("package-c3-candidate", help="assemble the Session C-3 WI2-r2 scoped package and machine-packaged ordinary/static evidence")
    package_c3.add_argument("--c3-revision", required=True, choices=["r2"], help="explicit output revision; r1 artifacts are preserved and never regenerated")
    package_c3.set_defaults(func=cmd_package_c3_candidate)
    validate_c3 = subparsers.add_parser("validate-c3-package", help="validate written Session C-3 machine package objects without remote schema resolution")
    validate_c3.add_argument("--c3-revision", required=True, choices=["r2"], help="explicit package revision to validate")
    validate_c3.set_defaults(func=cmd_validate_c3_package)
    package_c4 = subparsers.add_parser("package-c4-wi2-evidence", help="assemble append-only Session C-4 WI2 ordinary/static evidence without migration execution")
    package_c4.set_defaults(func=cmd_package_c4_wi2_evidence)
    package_c5 = subparsers.add_parser("package-c5-wi2-evidence", help="assemble append-only Session C-5 WI2 ordinary/static evidence without migration execution")
    package_c5.set_defaults(func=cmd_package_c5_wi2_evidence)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
