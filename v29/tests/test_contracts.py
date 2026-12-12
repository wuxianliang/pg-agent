#!/usr/bin/env python3
"""Standalone V29 G1 contract/receipt/coverage checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import (  # noqa: E402
    DISPOSITIONS,
    REQUEST_CLOSED_KEYS,
    RESPONSE_CLOSED_KEYS,
    canonical_json_bytes,
    parse_canonical_json,
)
from v29.contracts.errors import ContractError  # noqa: E402
from v29.contracts.identity import derive_request_identity  # noqa: E402

CASES = 0

SCHEMA_ID_RECEIPT = "v29-g1-receipt-v1"
SCHEMA_ID_COVERAGE = "v29-g1-coverage-v1"
RECEIPT_DOMAIN = b"v29.g1.receipt.v1"
COVERAGE_DOMAIN = b"v29.g1.coverage.v1"
GATE = "G1"

SOURCE_MANIFEST_SHA256 = "84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb"
MAPPING_DRAFT_SHA256 = "2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f"
FREEZE_INDEX_PATH = "docs/reviews/v29-g0-reference-freeze.md"
FREEZE_INDEX_SHA256 = "190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c"
VALIDATOR_SHA256 = "130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd"
VALIDATION_SUMMARY_SHA256 = "e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1"
SECTION10_SCHEMA_ARTIFACT_KEY = "docs/reviews/v29-g1-conformance.md#section10-schema-text"

MIGRATION_ORDER = [
    "0001_cordis_base",
    "0002_cordis_lifecycle",
    "0003_exec_base",
    "0004_exec_runtime",
    "0005_runtime_projection",
    "0006_wasm",
]
APPLIED_VERSIONS = [1, 2, 3, 4, 5]
DEFERRED_STEPS = ["0006_wasm"]
ACCEPTED_OPEN_DEVIATIONS = ["D2", "D4", "D5", "D6", "D7", "D8", "D9", "D10"]
G1_COMMAND = ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept"]

G1_IN_SCOPE = [
    "AM-MIG-001",
    "AM-MIG-002",
    "AM-SEARCHPATH-001",
    "ES-CANON-001",
    "ES-VERSION-001",
]
G1_PARTIAL = [
    "AM-CROSSLAYER-001",
    "AM-ROLE-001",
    "AM-WRITER-001",
    "ES-CONFLICT-001",
    "ES-REPLAY-001",
    "ES-STALE-001",
    "RR-003",
    "TM-GATE-001",
]
LATER_GATE = [
    "ES-BOUNDARY-001", "ES-CLAIM-CAS-001", "ES-OUTCOME-001", "ES-RETRY-001", "ES-RETRY-002",
    "ES-RETRY-003", "ES-UNKNOWN-001", "OA-ADMIT-001", "OA-ADMIT-REPLAY-001", "OA-APPROVAL-001",
    "OA-CANCEL-001", "OA-CLAIM-CAS-001", "OA-CLAIMED-NO-BOUNDARY-001", "OA-COMP-NOTSENT-001",
    "OA-EXPIRY-001", "OA-EXPIRY-002", "OA-RESTORE-001", "OA-VISIBILITY-001", "RR-001", "RR-002",
    "RR-004", "RR-005", "RR-006", "RR-007", "TM-CURSOR-001", "TM-GATE-002", "TM-HOST-001",
    "TM-HOST-002", "TM-PROC-001", "TM-PROC-002", "TM-PROC-003", "TM-RESTORE-001", "TM-UID-001",
    "TM-WASM-001", "TM-WASM-002",
]

REFERENCE_SHA256_BY_VERSION = {
    1: "21caab1836d303f2986a2cbd73888f026390bbb69610f8b2dfd176fc4cd70209",
    2: "b7f11f7fc4f0b801cb638b824526cb13530b717643ce172a0ead2d552e93bb7d",
    3: "babb69a1754826ab5f070a3b45f191ea185ea2a4362a3e3ddf3ecedcb961d699",
    4: "84a98d9c2bf930a8127771dc43f898a626f7d6bf1ee28d688e4fd906559b53ab",
    5: "6079a7d538b829ef2f2d3a14fdc5ad8b6e6af649641e5ffedf416045e6bf5d1e",
}
REFERENCE_PATH_BY_VERSION = {
    1: "docs/designs/v29-g0/sql/0001_cordis_base.sql",
    2: "docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql",
    3: "docs/designs/v29-g0/sql/0003_exec_base.sql",
    4: "docs/designs/v29-g0/sql/0004_exec_runtime.sql",
    5: "docs/designs/v29-g0/sql/0005_runtime_projection.sql",
}

RECEIPT_REQUIRED_KEYS = frozenset({
    "schema_id", "v", "gate", "run_id", "started_at", "finished_at", "command", "verdict",
    "vectors", "external_io_count", "retry_count", "artifact_digests", "receipt_digest",
    "freeze_baseline", "postgres", "migrations", "static_checks", "live_checks", "deviations",
    "deviation_effects",
})
RECEIPT_OPTIONAL_KEYS = frozenset({"notes"})
VECTORS_KEYS = frozenset({
    "total", "pass", "fail", "missing", "not_applicable", "g1_in_scope", "g1_partial",
    "later_gate", "static_only", "live", "pending_mapping",
})
FREEZE_BASELINE_KEYS = frozenset({
    "freeze_index_path", "freeze_index_sha256", "validator_sha256", "validation_summary_sha256",
    "inventory_match", "accepted_open_deviations",
})
POSTGRES_KEYS = frozenset({
    "server_version", "server_version_num", "major_ok", "connection", "database_name_prefix",
    "apply_principal", "dsn_recorded", "scratch_destroyed",
})
MIGRATIONS_KEYS = frozenset({
    "order", "applied_versions", "deferred_steps", "six_step_chain_complete", "loaded_reference_as_is",
    "begin_commit_owned_by_runner", "ledger_rows", "unknown_higher_version", "partial_marker",
    "digest_mismatch", "steps",
})
MIGRATION_STEP_KEYS = frozenset({
    "version", "name", "reference_path", "reference_sha256", "executable_path", "executable_sha256",
    "marker_digest", "marker_matches_executable", "function_body_policy", "applied", "catalog_check",
})
STATIC_CHECKS_KEYS = frozenset({"g0_validate_g0_artifacts", "executable_derivation", "forbidden_shapes", "symlink_escape"})
LIVE_CHECKS_KEYS = frozenset({
    "parse_and_apply", "replay_idempotent", "am_mig_001", "am_mig_002", "search_path_proconfig",
    "stub_not_reference_sentinel",
})
DEVIATION_EFFECT_KEYS = frozenset({"id", "g1_effect", "blocks_vector_pass"})

COVERAGE_REQUIRED_KEYS = frozenset({
    "schema_id", "v", "gate", "verdict", "vector_execution", "source_manifest_sha256",
    "mapping_draft_sha256", "rows", "g1_in_scope", "g1_partial", "later_gate", "covered",
    "missing", "not_applicable", "static_only", "pending_mapping", "coverage_digest",
})
COVERAGE_ROW_KEYS = frozenset({
    "vector_id", "class", "manifest_future_gates", "evidence", "check_result", "vector_result",
    "blocking_for_g1_check",
})

RECEIPT_VERDICTS = frozenset({"pass_green", "fail_red", "not_run"})
COVERAGE_VERDICTS = frozenset({"checks_recorded", "incomplete", "fail"})
CHECK_RESULTS = frozenset({"pass", "fail", "not_run"})
APPLIED_RESULTS = frozenset({"applied", "replayed", "deferred", "failed"})
CLASSES = frozenset({"g1_in_scope", "g1_partial", "later_gate"})
DEVIATION_EFFECTS = frozenset({"non_blocking_for_skeleton", "blocking_for_live_half", "blocking_for_vector_pass"})
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
RFC3339_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
SNAKE_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
GATE_RE = re.compile(r"^G[0-8]$")


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def reject(detail: str) -> None:
    raise AssertionError(detail)


def require(value: bool, detail: str) -> None:
    if not value:
        reject(detail)


def require_keys(value: Any, keys: frozenset[str], optional: frozenset[str], label: str) -> None:
    require(type(value) is dict, label + " is not an object")
    actual = set(value)
    closed = set(keys) | set(optional)
    require(not (actual - closed), label + " has unknown field")
    require(not (set(keys) - actual), label + " missing required field")


def require_sha256(value: Any, label: str) -> None:
    require(type(value) is str and SHA256_RE.fullmatch(value) is not None, label + " is not lowercase sha256 hex")


def domain_digest(domain: bytes, document: Mapping[str, Any], excluded_key: str) -> str:
    without_digest = {key: value for key, value in document.items() if key != excluded_key}
    return hashlib.sha256(domain + b"\x00" + canonical_json_bytes(without_digest)).hexdigest()


def scan_forbidden_document_content(document: Mapping[str, Any], label: str) -> None:
    text = canonical_json_bytes(document).decode("utf-8").lower()
    forbidden = (
        "postgresql://",
        "postgres://",
        "host=",
        "hostaddr",
        "service=",
        '"password"',
        "authorization",
        "bearer ",
        "api_key",
        "api-key",
        "sk-",
        "prompt",
        "reasoning",
        ".s.pgsql",
        "v29/.scratch",
        "/private/tmp/",
        "/var/folders/",
        '"port":',
        '"dsn":',
    )
    for token in forbidden:
        require(token not in text, label + " contains forbidden secret/connection material")


def manifest_data() -> dict[str, Any]:
    path = ROOT / "docs/designs/v29-g0/vectors/manifest.json"
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == SOURCE_MANIFEST_SHA256, "manifest digest mismatch")
    data = json.loads(raw.decode("utf-8"))
    require(data.get("owner_signed") is False, "manifest owner_signed must remain false")
    require(data.get("runner") is None, "manifest runner must remain null")
    require(len(data.get("declared_ids", [])) == 48, "manifest does not declare 48 IDs")
    return data


def manifest_future_gates(manifest: Mapping[str, Any]) -> dict[str, list[str]]:
    return {str(row["vector_id"]): list(row.get("future_gates", [])) for row in manifest.get("vectors", [])}


def validate_receipt(document: Any) -> None:
    require_keys(document, RECEIPT_REQUIRED_KEYS, RECEIPT_OPTIONAL_KEYS, "receipt")
    require(document["schema_id"] == SCHEMA_ID_RECEIPT, "receipt schema_id mismatch")
    require(document["v"] == 1, "receipt v mismatch")
    require(document["gate"] == GATE, "receipt gate mismatch")
    require(type(document["run_id"]) is str and UUID_RE.fullmatch(document["run_id"]) is not None, "run_id is not UUID text")
    require(type(document["started_at"]) is str and RFC3339_Z_RE.fullmatch(document["started_at"]) is not None, "started_at is not rfc3339 Z")
    require(type(document["finished_at"]) is str and RFC3339_Z_RE.fullmatch(document["finished_at"]) is not None, "finished_at is not rfc3339 Z")
    require(document["command"] == G1_COMMAND, "receipt command mismatch")
    require(document["verdict"] in RECEIPT_VERDICTS, "receipt verdict outside closed set")

    vectors = document["vectors"]
    require_keys(vectors, VECTORS_KEYS, frozenset(), "receipt.vectors")
    for key, value in vectors.items():
        require(type(value) is int and value >= 0, "receipt.vectors." + key + " is not a nonnegative integer")
    require(vectors["total"] == 48, "vectors.total is not 48")
    require(vectors["pass"] == 0, "vectors.pass must remain 0")
    require(vectors["g1_in_scope"] == 5, "vectors.g1_in_scope is not 5")
    require(vectors["g1_partial"] == 8, "vectors.g1_partial is not 8")
    require(vectors["later_gate"] == 35, "vectors.later_gate is not 35")
    require(vectors["missing"] == 0, "vectors.missing must be 0 in the G1 partition")
    require(vectors["not_applicable"] == 0, "vectors.not_applicable must be 0")
    require(vectors["static_only"] == 0, "vectors.static_only must be 0")
    require(vectors["pending_mapping"] == 0, "vectors.pending_mapping must be 0")

    require(document["external_io_count"] == 0, "external_io_count is not 0")
    require(document["retry_count"] == 0, "retry_count is not 0")

    artifact_digests = document["artifact_digests"]
    require(type(artifact_digests) is dict and artifact_digests, "artifact_digests is empty or not an object")
    require(SECTION10_SCHEMA_ARTIFACT_KEY in artifact_digests, "section 10 schema text artifact digest missing")
    for path, digest in artifact_digests.items():
        require(type(path) is str and path and not path.startswith("/") and ".." not in path.split("/"), "artifact digest path is not relative")
        require(not path.startswith("v29/.scratch/"), "artifact digest path enters scratch")
        require_sha256(digest, "artifact digest")

    freeze = document["freeze_baseline"]
    require_keys(freeze, FREEZE_BASELINE_KEYS, frozenset(), "receipt.freeze_baseline")
    require(freeze["freeze_index_path"] == FREEZE_INDEX_PATH, "freeze index path mismatch")
    require(freeze["freeze_index_sha256"] == FREEZE_INDEX_SHA256, "freeze index digest mismatch")
    require(freeze["validator_sha256"] == VALIDATOR_SHA256, "validator digest mismatch")
    require(freeze["validation_summary_sha256"] == VALIDATION_SUMMARY_SHA256, "validation summary digest mismatch")
    require(type(freeze["inventory_match"]) is bool, "inventory_match is not boolean")
    require(freeze["accepted_open_deviations"] == ACCEPTED_OPEN_DEVIATIONS, "accepted open deviations mismatch")

    postgres = document["postgres"]
    require_keys(postgres, POSTGRES_KEYS, frozenset(), "receipt.postgres")
    require(type(postgres["server_version"]) is str and postgres["server_version"].startswith("PostgreSQL 18"), "server_version is not PostgreSQL 18 text")
    require(type(postgres["server_version_num"]) is int, "server_version_num is not integer")
    require(type(postgres["major_ok"]) is bool, "major_ok is not boolean")
    require(postgres["major_ok"] == (180000 <= postgres["server_version_num"] <= 189999), "major_ok disagrees with server_version_num")
    require(postgres["connection"] == "unix_socket_scratch", "postgres.connection mismatch")
    require(postgres["database_name_prefix"] == "v29_g1_", "database name prefix mismatch")
    require(postgres["apply_principal"] == "scratch_superuser", "apply principal mismatch")
    require(postgres["dsn_recorded"] is False, "dsn_recorded is not constant false")
    require(type(postgres["scratch_destroyed"]) is bool, "scratch_destroyed is not boolean")

    migrations = document["migrations"]
    require_keys(migrations, MIGRATIONS_KEYS, frozenset(), "receipt.migrations")
    require(migrations["order"] == MIGRATION_ORDER, "migration order mismatch")
    require(migrations["applied_versions"] == APPLIED_VERSIONS, "applied versions are not the 1..5 prefix")
    require(migrations["deferred_steps"] == DEFERRED_STEPS, "deferred steps are not exactly 0006_wasm")
    require(type(migrations["six_step_chain_complete"]) is bool, "six_step_chain_complete is not boolean")
    require(type(migrations["loaded_reference_as_is"]) is bool, "loaded_reference_as_is is not boolean")
    require(migrations["begin_commit_owned_by_runner"] is True, "runner does not own BEGIN/COMMIT")
    require(type(migrations["ledger_rows"]) is int, "ledger_rows is not integer")
    require(type(migrations["unknown_higher_version"]) is bool, "unknown_higher_version is not boolean")
    require(type(migrations["partial_marker"]) is bool, "partial_marker is not boolean")
    require(type(migrations["digest_mismatch"]) is bool, "digest_mismatch is not boolean")
    require(type(migrations["steps"]) is list and migrations["steps"], "migration steps missing")
    for index, step in enumerate(migrations["steps"]):
        require_keys(step, MIGRATION_STEP_KEYS, frozenset(), "migration step")
        require(type(step["version"]) is int and 1 <= step["version"] <= 6, "migration step version outside 1..6")
        require(step["name"] == MIGRATION_ORDER[step["version"] - 1], "migration step name mismatch")
        if step["version"] in REFERENCE_PATH_BY_VERSION:
            require(step["reference_path"] == REFERENCE_PATH_BY_VERSION[step["version"]], "migration step reference path mismatch")
            require(step["reference_sha256"] == REFERENCE_SHA256_BY_VERSION[step["version"]], "migration step reference digest mismatch")
        require_sha256(step["executable_sha256"], "migration executable digest")
        require_sha256(step["marker_digest"], "migration marker digest")
        require(type(step["executable_path"]) is str and bool(step["executable_path"]), "migration executable path empty")
        require(not step["executable_path"].startswith("docs/designs/v29-g0/sql"), "migration executable path is a reference SQL path")
        require(type(step["marker_matches_executable"]) is bool, "marker_matches_executable is not boolean")
        require((step["marker_digest"] == step["executable_sha256"]) == step["marker_matches_executable"], "marker/executable equality flag mismatch")
        require(type(step["function_body_policy"]) is str and bool(step["function_body_policy"]), "function_body_policy empty")
        require(step["applied"] in APPLIED_RESULTS, "migration applied outside closed set")
        require(step["catalog_check"] in CHECK_RESULTS, "migration catalog_check outside closed set")
        require(not (index and step["version"] <= migrations["steps"][index - 1]["version"]), "migration steps not ordered")

    static_checks = document["static_checks"]
    require_keys(static_checks, STATIC_CHECKS_KEYS, frozenset(), "receipt.static_checks")
    require(all(value in CHECK_RESULTS for value in static_checks.values()), "static check value outside closed set")
    live_checks = document["live_checks"]
    require_keys(live_checks, LIVE_CHECKS_KEYS, frozenset(), "receipt.live_checks")
    require(all(value in CHECK_RESULTS for value in live_checks.values()), "live check value outside closed set")

    require(document["deviations"] == ACCEPTED_OPEN_DEVIATIONS, "receipt deviations mismatch")
    require(type(document["deviation_effects"]) is list, "deviation_effects is not a list")
    for effect in document["deviation_effects"]:
        require_keys(effect, DEVIATION_EFFECT_KEYS, frozenset(), "deviation effect")
        require(effect["id"] in ACCEPTED_OPEN_DEVIATIONS, "deviation effect id outside accepted set")
        require(effect["g1_effect"] in DEVIATION_EFFECTS, "deviation effect outside closed set")
        require(type(effect["blocks_vector_pass"]) is bool, "blocks_vector_pass is not boolean")
    if "notes" in document:
        require(type(document["notes"]) is str, "notes is not a string")

    require_sha256(document["receipt_digest"], "receipt_digest")
    require(document["receipt_digest"] == domain_digest(RECEIPT_DOMAIN, document, "receipt_digest"), "receipt_digest domain-separated digest mismatch")

    if document["verdict"] == "pass_green":
        require(all(value == "pass" for value in static_checks.values()), "pass_green requires every static check pass")
        require(all(value == "pass" for value in live_checks.values()), "pass_green requires every live check pass")
        require(freeze["inventory_match"] is True, "pass_green requires inventory_match true")
        require(migrations["loaded_reference_as_is"] is False, "pass_green requires loaded_reference_as_is false")
        require(migrations["six_step_chain_complete"] is False, "pass_green requires six_step_chain_complete false")
        require(migrations["ledger_rows"] == 5, "pass_green requires five ledger rows")
        require(migrations["unknown_higher_version"] is False, "pass_green requires no unknown higher version")
        require(migrations["partial_marker"] is False, "pass_green requires no partial marker")
        require(migrations["digest_mismatch"] is False, "pass_green requires no digest mismatch")
        require(postgres["major_ok"] is True, "pass_green requires PostgreSQL major 18")
        require(postgres["scratch_destroyed"] is True, "pass_green requires scratch destroyed")
        require(sorted(step["version"] for step in migrations["steps"]) == APPLIED_VERSIONS, "pass_green requires step entries for applied versions 1..5")
        require(all(step["marker_matches_executable"] is True for step in migrations["steps"]), "pass_green requires marker/executable digests match")
    scan_forbidden_document_content(document, "receipt")


def validate_coverage(document: Any, manifest: Mapping[str, Any] | None = None) -> None:
    if manifest is None:
        manifest = manifest_data()
    require_keys(document, COVERAGE_REQUIRED_KEYS, frozenset(), "coverage")
    require(document["schema_id"] == SCHEMA_ID_COVERAGE, "coverage schema_id mismatch")
    require(document["v"] == 1, "coverage v mismatch")
    require(document["gate"] == GATE, "coverage gate mismatch")
    require(document["verdict"] in COVERAGE_VERDICTS, "coverage verdict outside closed set")
    require(document["vector_execution"] == "not_run", "coverage vector_execution is not not_run")
    require(document["source_manifest_sha256"] == SOURCE_MANIFEST_SHA256, "source manifest digest mismatch")
    require(document["mapping_draft_sha256"] == MAPPING_DRAFT_SHA256, "mapping draft digest mismatch")

    manifest_ids = list(manifest["declared_ids"])
    manifest_id_set = set(manifest_ids)
    require(len(manifest_ids) == 48 and len(manifest_id_set) == 48, "manifest declared IDs are not 48 unique IDs")
    partition_keys = ("g1_in_scope", "g1_partial", "later_gate", "covered", "missing", "not_applicable", "static_only", "pending_mapping")
    concatenated: list[str] = []
    for key in partition_keys:
        value = document[key]
        require(type(value) is list and all(type(item) is str for item in value), "coverage." + key + " is not a string array")
        concatenated.extend(value)
    require(len(concatenated) == len(set(concatenated)), "coverage partition contains a duplicate ID")
    require(set(concatenated) == manifest_id_set, "coverage partition does not contain each manifest ID exactly once")
    require(len(document["g1_in_scope"]) == 5, "coverage g1_in_scope count is not 5")
    require(len(document["g1_partial"]) == 8, "coverage g1_partial count is not 8")
    require(len(document["later_gate"]) == 35, "coverage later_gate count is not 35 or is empty")
    require(set(document["g1_in_scope"]) == set(G1_IN_SCOPE), "coverage g1_in_scope partition mismatch")
    require(set(document["g1_partial"]) == set(G1_PARTIAL), "coverage g1_partial partition mismatch")
    require(set(document["later_gate"]) == set(LATER_GATE), "coverage later_gate partition mismatch")
    require(document["covered"] == [], "coverage covered must stay empty in G1")
    require(document["missing"] == [], "coverage missing must stay empty for this G1 partition")
    require(document["not_applicable"] == [], "coverage not_applicable must stay empty")
    require(document["static_only"] == [], "coverage static_only must stay empty")
    require(document["pending_mapping"] == [], "coverage pending_mapping must stay empty for this G1 partition")

    future_gates = manifest_future_gates(manifest)
    rows = document["rows"]
    require(type(rows) is list and len(rows) == 48, "coverage rows count is not 48")
    row_ids: list[str] = []
    blocking_results: list[str] = []
    for row in rows:
        require_keys(row, COVERAGE_ROW_KEYS, frozenset(), "coverage row")
        vector_id = row["vector_id"]
        require(vector_id in manifest_id_set, "coverage row vector_id outside manifest")
        row_ids.append(vector_id)
        require(row["class"] in CLASSES, "coverage row class outside closed set")
        if vector_id in G1_IN_SCOPE:
            require(row["class"] == "g1_in_scope", "in-scope row class mismatch")
            require(row["blocking_for_g1_check"] is True, "in-scope row is not blocking")
        elif vector_id in G1_PARTIAL:
            require(row["class"] == "g1_partial", "partial row class mismatch")
            require(row["blocking_for_g1_check"] is True, "partial row is not blocking")
        else:
            require(row["class"] == "later_gate", "later row class mismatch")
            require(row["blocking_for_g1_check"] is False, "later row must not block G1")
        require(row["manifest_future_gates"] == future_gates.get(vector_id), "coverage row future gates not copied from manifest")
        require(all(type(gate) is str and GATE_RE.fullmatch(gate) for gate in row["manifest_future_gates"]), "coverage row future gate malformed")
        require(type(row["evidence"]) is str and SNAKE_RE.fullmatch(row["evidence"]) is not None, "coverage row evidence is not snake_case")
        require(row["check_result"] in CHECK_RESULTS, "coverage row check_result outside closed set")
        require(row["vector_result"] == "not_run", "coverage row vector_result must stay not_run")
        require(type(row["blocking_for_g1_check"]) is bool, "blocking_for_g1_check is not boolean")
        if row["blocking_for_g1_check"]:
            blocking_results.append(row["check_result"])
    require(len(row_ids) == len(set(row_ids)) == 48, "coverage rows do not contain 48 unique IDs")
    require(set(row_ids) == manifest_id_set, "coverage rows do not match manifest IDs")

    if any(result == "fail" for result in blocking_results):
        expected_verdict = "fail"
    elif any(result == "not_run" for result in blocking_results):
        expected_verdict = "incomplete"
    elif all(result == "pass" for result in blocking_results) and document["vector_execution"] == "not_run":
        expected_verdict = "checks_recorded"
    else:
        expected_verdict = "incomplete"
    require(document["verdict"] == expected_verdict, "coverage verdict does not follow blocking-check table")

    require_sha256(document["coverage_digest"], "coverage_digest")
    require(document["coverage_digest"] == domain_digest(COVERAGE_DOMAIN, document, "coverage_digest"), "coverage_digest domain-separated digest mismatch")
    scan_forbidden_document_content(document, "coverage")


def validate_receipt_coverage_consistency(receipt: Mapping[str, Any], coverage: Mapping[str, Any]) -> None:
    vectors = receipt["vectors"]
    require(vectors["total"] == 48, "receipt/coverage total mismatch")
    require(vectors["g1_in_scope"] == len(coverage["g1_in_scope"]), "receipt/coverage in-scope count mismatch")
    require(vectors["g1_partial"] == len(coverage["g1_partial"]), "receipt/coverage partial count mismatch")
    require(vectors["later_gate"] == len(coverage["later_gate"]), "receipt/coverage later count mismatch")
    require(vectors["missing"] == len(coverage["missing"]), "receipt/coverage missing count mismatch")
    require(vectors["not_applicable"] == len(coverage["not_applicable"]), "receipt/coverage not_applicable count mismatch")
    require(vectors["static_only"] == len(coverage["static_only"]), "receipt/coverage static_only count mismatch")
    require(vectors["pending_mapping"] == len(coverage["pending_mapping"]), "receipt/coverage pending_mapping count mismatch")


def fixture_digest(label: str) -> str:
    return hashlib.sha256(("v29-g1-synthetic-" + label).encode("ascii")).hexdigest()


def valid_receipt() -> dict[str, Any]:
    steps = []
    for version in APPLIED_VERSIONS:
        executable_digest = fixture_digest(f"executable-step-{version}")
        steps.append({
            "version": version,
            "name": MIGRATION_ORDER[version - 1],
            "reference_path": REFERENCE_PATH_BY_VERSION[version],
            "reference_sha256": REFERENCE_SHA256_BY_VERSION[version],
            "executable_path": "v29/migrations.py#0005_runtime_projection" if version == 5 else (
                "v29/cordis/schema_v1.sql#" + MIGRATION_ORDER[version - 1] if version <= 2 else "v29/exec/schema_v1.sql#" + MIGRATION_ORDER[version - 1]
            ),
            "executable_sha256": executable_digest,
            "marker_digest": executable_digest,
            "marker_matches_executable": True,
            "function_body_policy": "none" if version == 5 else "g1_fail_closed_stub",
            "applied": "applied",
            "catalog_check": "pass",
        })
    document = {
        "schema_id": SCHEMA_ID_RECEIPT,
        "v": 1,
        "gate": GATE,
        "run_id": "00000000-0000-4000-8000-000000000001",
        "started_at": "2026-12-12T00:00:00Z",
        "finished_at": "2026-12-12T00:00:05Z",
        "command": list(G1_COMMAND),
        "verdict": "pass_green",
        "vectors": {
            "total": 48,
            "pass": 0,
            "fail": 0,
            "missing": 0,
            "not_applicable": 0,
            "g1_in_scope": 5,
            "g1_partial": 8,
            "later_gate": 35,
            "static_only": 0,
            "live": 0,
            "pending_mapping": 0,
        },
        "external_io_count": 0,
        "retry_count": 0,
        "artifact_digests": {
            "v29/migrations.py": fixture_digest("migrations-py"),
            "v29/cordis/schema_v1.sql": fixture_digest("cordis-schema"),
            "v29/exec/schema_v1.sql": fixture_digest("exec-schema"),
            SECTION10_SCHEMA_ARTIFACT_KEY: fixture_digest("section10-schema-text"),
        },
        "freeze_baseline": {
            "freeze_index_path": FREEZE_INDEX_PATH,
            "freeze_index_sha256": FREEZE_INDEX_SHA256,
            "validator_sha256": VALIDATOR_SHA256,
            "validation_summary_sha256": VALIDATION_SUMMARY_SHA256,
            "inventory_match": True,
            "accepted_open_deviations": list(ACCEPTED_OPEN_DEVIATIONS),
        },
        "postgres": {
            "server_version": "PostgreSQL 18.4",
            "server_version_num": 180004,
            "major_ok": True,
            "connection": "unix_socket_scratch",
            "database_name_prefix": "v29_g1_",
            "apply_principal": "scratch_superuser",
            "dsn_recorded": False,
            "scratch_destroyed": True,
        },
        "migrations": {
            "order": list(MIGRATION_ORDER),
            "applied_versions": list(APPLIED_VERSIONS),
            "deferred_steps": list(DEFERRED_STEPS),
            "six_step_chain_complete": False,
            "loaded_reference_as_is": False,
            "begin_commit_owned_by_runner": True,
            "ledger_rows": 5,
            "unknown_higher_version": False,
            "partial_marker": False,
            "digest_mismatch": False,
            "steps": steps,
        },
        "static_checks": {
            "g0_validate_g0_artifacts": "pass",
            "executable_derivation": "pass",
            "forbidden_shapes": "pass",
            "symlink_escape": "pass",
        },
        "live_checks": {
            "parse_and_apply": "pass",
            "replay_idempotent": "pass",
            "am_mig_001": "pass",
            "am_mig_002": "pass",
            "search_path_proconfig": "pass",
            "stub_not_reference_sentinel": "pass",
        },
        "deviations": list(ACCEPTED_OPEN_DEVIATIONS),
        "deviation_effects": [
            {"id": "D2", "g1_effect": "non_blocking_for_skeleton", "blocks_vector_pass": True},
            {"id": "D10", "g1_effect": "blocking_for_live_half", "blocks_vector_pass": False},
        ],
        "notes": "Skeleton checks only. vectors.pass is 0; pass_green is not a G1 gate signature.",
    }
    document["receipt_digest"] = domain_digest(RECEIPT_DOMAIN, document, "receipt_digest")
    return document


def coverage_evidence(vector_id: str) -> str:
    return {
        "AM-MIG-001": "live_negative_scratch",
        "AM-MIG-002": "live_step5_catalog",
        "AM-SEARCHPATH-001": "live_proconfig",
        "ES-CANON-001": "contract_rule_checks",
        "ES-VERSION-001": "parser_closed_surface",
        "AM-CROSSLAYER-001": "static_matrix",
        "AM-ROLE-001": "static_grant",
        "AM-WRITER-001": "static_grant",
        "ES-CONFLICT-001": "fixture_port",
        "ES-REPLAY-001": "fixture_port",
        "ES-STALE-001": "fixture_port",
        "RR-003": "port_fail_closed",
        "TM-GATE-001": "static_source",
    }.get(vector_id, "none")


def valid_coverage(blocking_result: str = "pass") -> dict[str, Any]:
    manifest = manifest_data()
    gates = manifest_future_gates(manifest)
    rows = []
    for vector_id in manifest["declared_ids"]:
        if vector_id in G1_IN_SCOPE:
            row_class = "g1_in_scope"
            blocking = True
            result = blocking_result
        elif vector_id in G1_PARTIAL:
            row_class = "g1_partial"
            blocking = True
            result = blocking_result
        else:
            row_class = "later_gate"
            blocking = False
            result = "not_run"
        rows.append({
            "vector_id": vector_id,
            "class": row_class,
            "manifest_future_gates": gates[vector_id],
            "evidence": coverage_evidence(vector_id),
            "check_result": result,
            "vector_result": "not_run",
            "blocking_for_g1_check": blocking,
        })
    if blocking_result == "pass":
        verdict = "checks_recorded"
    elif blocking_result == "fail":
        verdict = "fail"
    else:
        verdict = "incomplete"
    document = {
        "schema_id": SCHEMA_ID_COVERAGE,
        "v": 1,
        "gate": GATE,
        "verdict": verdict,
        "vector_execution": "not_run",
        "source_manifest_sha256": SOURCE_MANIFEST_SHA256,
        "mapping_draft_sha256": MAPPING_DRAFT_SHA256,
        "rows": rows,
        "g1_in_scope": list(G1_IN_SCOPE),
        "g1_partial": list(G1_PARTIAL),
        "later_gate": list(LATER_GATE),
        "covered": [],
        "missing": [],
        "not_applicable": [],
        "static_only": [],
        "pending_mapping": [],
    }
    document["coverage_digest"] = domain_digest(COVERAGE_DOMAIN, document, "coverage_digest")
    return document


def redigest(document: dict[str, Any], domain: bytes, key: str) -> dict[str, Any]:
    document[key] = domain_digest(domain, document, key)
    return document


def expect_rejection(label: str, fn: Callable[[], None]) -> None:
    try:
        fn()
    except AssertionError:
        check(True, label)
        return
    except Exception as exc:
        raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
    raise AssertionError(label + " was not rejected")


def mutate(document: dict[str, Any], edit: Callable[[dict[str, Any]], None], digest_key: str, domain: bytes) -> dict[str, Any]:
    changed = copy.deepcopy(document)
    edit(changed)
    return redigest(changed, domain, digest_key)


def check_envelope_and_identity_rules() -> None:
    payload = {"z": 1, "a": {"b": True}}
    request = {"request_key": "rk-contracts", "payload": payload}
    identity = derive_request_identity("principal-a", request)
    check(identity.principal == "principal-a", "identity principal exact")
    check(identity.request_key == "rk-contracts", "identity request key exact")
    check(identity.payload_canonical_bytes == canonical_json_bytes(payload), "identity payload canonical bytes exact")
    reordered = {"request_key": "rk-contracts", "payload": {"a": {"b": True}, "z": 1}}
    check(derive_request_identity("principal-a", reordered).payload_canonical_bytes == identity.payload_canonical_bytes, "identity stable across payload key order")
    for bad_principal, bad_request in ((None, request), ("principal-a", {"request_key": "rk-contracts", "payload": []})):
        try:
            derive_request_identity(bad_principal, bad_request)
        except ContractError:
            check(True, "malformed identity rejected")
        else:
            raise AssertionError("malformed identity was accepted")
    check("invalid" not in DISPOSITIONS, "disposition invalid absent")
    check("payload" in REQUEST_CLOSED_KEYS and "receipt" in RESPONSE_CLOSED_KEYS, "envelope closed keys remain present")
    value = {"b": [1, None, False], "a": "text"}
    check(parse_canonical_json(canonical_json_bytes(value)) == value, "canonical JSON roundtrip")
    for raw in (b'{ "a":1}', b'{"a":1.0}', b'{"a":1e0}', b'{"a":1,"a":2}'):
        try:
            parse_canonical_json(raw)
        except ContractError:
            check(True, "noncanonical JSON rejected")
        else:
            raise AssertionError("noncanonical JSON accepted")


def check_positive_documents() -> tuple[dict[str, Any], dict[str, Any]]:
    receipt = valid_receipt()
    coverage = valid_coverage()
    validate_receipt(receipt)
    validate_coverage(coverage)
    validate_receipt_coverage_consistency(receipt, coverage)
    check(True, "synthetic valid receipt and coverage accepted")

    incomplete = valid_coverage("not_run")
    validate_coverage(incomplete)
    failed = valid_coverage("fail")
    validate_coverage(failed)
    check(incomplete["verdict"] == "incomplete" and failed["verdict"] == "fail", "coverage verdict table positive variants")
    return receipt, coverage


def check_server_version_document_shape(receipt: dict[str, Any]) -> None:
    expect_rejection(
        "short server_version rejected",
        lambda: validate_receipt(mutate(
            receipt,
            lambda doc: doc["postgres"].__setitem__("server_version", "18.4"),
            "receipt_digest",
            RECEIPT_DOMAIN,
        )),
    )
    full_version = mutate(
        receipt,
        lambda doc: doc["postgres"].__setitem__(
            "server_version",
            "PostgreSQL 18.4 on x86_64-apple-darwin25, compiled by clang",
        ),
        "receipt_digest",
        RECEIPT_DOMAIN,
    )
    validate_receipt(full_version)
    check(True, "full PostgreSQL server_version text accepted")


def check_receipt_rejections(receipt: dict[str, Any]) -> None:
    expect_rejection("vectors.pass > 0 rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["vectors"].__setitem__("pass", 1), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("receipt extra key rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc.__setitem__("extra", True), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("receipt missing key rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc.pop("gate"), "receipt_digest", RECEIPT_DOMAIN)))
    wrong_digest = copy.deepcopy(receipt)
    wrong_digest["receipt_digest"] = "0" * 64
    expect_rejection("receipt wrong digest rejected", lambda: validate_receipt(wrong_digest))
    coverage_domain = mutate(receipt, lambda doc: None, "receipt_digest", COVERAGE_DOMAIN)
    expect_rejection("receipt digest under coverage domain rejected", lambda: validate_receipt(coverage_domain))
    expect_rejection("dsn_recorded true rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["postgres"].__setitem__("dsn_recorded", True), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("secret DSN text rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc.__setitem__("notes", "postgresql://example"), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("loaded reference as-is rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["migrations"].__setitem__("loaded_reference_as_is", True), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("pass_green with non-pass static check rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["static_checks"].__setitem__("executable_derivation", "not_run"), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("absolute artifact path rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["artifact_digests"].__setitem__("/tmp/artifact", fixture_digest("bad-path")), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("missing section 10 schema digest rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["artifact_digests"].pop(SECTION10_SCHEMA_ARTIFACT_KEY), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("non-hex section 10 schema digest rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["artifact_digests"].__setitem__(SECTION10_SCHEMA_ARTIFACT_KEY, "z" * 64), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("six-step completion rejected for pass_green", lambda: validate_receipt(mutate(receipt, lambda doc: doc["migrations"].__setitem__("six_step_chain_complete", True), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("unknown receipt verdict rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc.__setitem__("verdict", "complete"), "receipt_digest", RECEIPT_DOMAIN)))
    expect_rejection("uppercase digest rejected", lambda: validate_receipt(mutate(receipt, lambda doc: doc["artifact_digests"].__setitem__("v29/migrations.py", "A" * 64), "receipt_digest", RECEIPT_DOMAIN)))


def check_coverage_rejections(coverage: dict[str, Any]) -> None:
    expect_rejection("coverage verdict complete rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc.__setitem__("verdict", "complete"), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("empty later_gate rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc.__setitem__("later_gate", []), "coverage_digest", COVERAGE_DOMAIN)))
    wrong_digest = copy.deepcopy(coverage)
    wrong_digest["coverage_digest"] = "0" * 64
    expect_rejection("coverage wrong digest rejected", lambda: validate_coverage(wrong_digest))
    receipt_domain = mutate(coverage, lambda doc: None, "coverage_digest", RECEIPT_DOMAIN)
    expect_rejection("coverage digest under receipt domain rejected", lambda: validate_coverage(receipt_domain))
    expect_rejection("coverage extra key rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc.__setitem__("extra", True), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("row class mismatch rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc["rows"][0].__setitem__("class", "later_gate"), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("missing coverage row rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc["rows"].pop(), "coverage_digest", COVERAGE_DOMAIN)))

    inconsistent_not_run = valid_coverage("pass")
    inconsistent_not_run["rows"][0]["check_result"] = "not_run"
    redigest(inconsistent_not_run, COVERAGE_DOMAIN, "coverage_digest")
    expect_rejection("blocking not_run cannot be checks_recorded", lambda: validate_coverage(inconsistent_not_run))

    inconsistent_fail = valid_coverage("pass")
    inconsistent_fail["rows"][0]["check_result"] = "fail"
    redigest(inconsistent_fail, COVERAGE_DOMAIN, "coverage_digest")
    expect_rejection("blocking fail cannot be checks_recorded", lambda: validate_coverage(inconsistent_fail))

    expect_rejection("vector_result pass rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc["rows"][0].__setitem__("vector_result", "pass"), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("covered IDs rejected", lambda: validate_coverage(mutate(coverage, lambda doc: (doc.__setitem__("covered", [doc["later_gate"].pop()])), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("future gate mismatch rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc["rows"][0].__setitem__("manifest_future_gates", ["G8"]), "coverage_digest", COVERAGE_DOMAIN)))
    expect_rejection("malformed evidence rejected", lambda: validate_coverage(mutate(coverage, lambda doc: doc["rows"][0].__setitem__("evidence", "not snake case"), "coverage_digest", COVERAGE_DOMAIN)))


def check_cross_rejections(receipt: dict[str, Any], coverage: dict[str, Any]) -> None:
    wrong_counts = copy.deepcopy(receipt)
    wrong_counts["vectors"]["g1_partial"] = 7
    redigest(wrong_counts, RECEIPT_DOMAIN, "receipt_digest")
    expect_rejection("receipt coverage count mismatch rejected", lambda: validate_receipt_coverage_consistency(wrong_counts, coverage))


def check_default_acl_inventory_structure() -> None:
    from dataclasses import replace

    import v29.migrations as migrations  # noqa: E402
    from v29.migrations import (  # noqa: E402
        DEFAULT_ACL_PROBE_BINDINGS,
        DefaultAclRevoke,
        LiveValidationResult,
        MigrationApplyError,
        MigrationConfigurationError,
        _default_acl_live_probe_plan,
        _default_acl_validation_plan,
        _expected_default_acl_inventory,
        _expected_live_inventory,
        _load_step_registry,
        _parse_default_acl_revoke,
        _validated_default_acl_inventory,
    )

    def expect_config_rejection(label: str, fn: Callable[[], object]) -> MigrationConfigurationError:
        try:
            fn()
        except MigrationConfigurationError as exc:
            check(True, label)
            return exc
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    def expect_apply_rejection(label: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except MigrationApplyError as exc:
            check(exc.reason == "catalog_validation_unsupported", label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    class GuardConnection:
        def cursor(self):
            raise AssertionError("future global live validation used a database cursor")

        def rollback(self):
            raise AssertionError("future global live validation used database rollback")

    class FakeAclCursor:
        def __init__(self, connection):
            self.connection = connection
            self.one = None
            self.many = []

        def __enter__(self):
            return self

        def __exit__(self, _exc_type, _exc, _traceback):
            return False

        def execute(self, sql, params=None):
            connection = self.connection
            if sql.startswith("SELECT oid FROM pg_roles"):
                if not isinstance(params, tuple) or len(params) != 1:
                    raise AssertionError("role lookup parameters malformed")
                role = params[0]
                connection.current_role = role
                self.one = (connection.role_oids[role],) if role in connection.role_oids else None
                return
            if sql.startswith("SET ROLE "):
                if connection.current_role is None or sql != 'SET ROLE "' + connection.current_role + '"':
                    raise AssertionError("SET ROLE does not match the probed role")
                return
            if sql.startswith("CREATE TABLE "):
                connection.current_object_type = "table"
                return
            if sql.startswith("CREATE FUNCTION "):
                connection.current_object_type = "function"
                return
            if "aclexplode" in sql:
                if connection.current_role is None or connection.current_object_type is None:
                    raise AssertionError("ACL query occurred before role and probe creation")
                if not isinstance(params, tuple) or len(params) != 2:
                    raise AssertionError("ACL query parameters malformed")
                schema, probe_name = params
                if schema != expected_pairs[connection.current_role]:
                    raise AssertionError("ACL query schema does not use the contracted probe binding")
                expected_probe_name = "v29_g1_acl_probe_table" if connection.current_object_type == "table" else "v29_g1_acl_probe_function"
                if probe_name != expected_probe_name:
                    raise AssertionError("ACL query probe name mismatch")
                key = (connection.current_role, connection.current_object_type)
                if key not in connection.rows_by_probe:
                    raise AssertionError("no scripted ACL rows for probe")
                self.many = list(connection.rows_by_probe[key])
                return
            if sql == "RESET ROLE":
                if connection.current_role is None:
                    raise AssertionError("RESET ROLE without SET ROLE")
                connection.current_role = None
                connection.current_object_type = None
                return
            raise AssertionError("unexpected SQL in fake ACL probe: " + sql.split(None, 1)[0])

        def fetchone(self):
            return self.one

        def fetchall(self):
            return list(self.many)

    class FakeAclConnection:
        def __init__(self, rows_by_probe):
            self.rows_by_probe = rows_by_probe
            self.role_oids = {role: 17001 + index for index, role in enumerate(sorted(expected_pairs))}
            self.current_role = None
            self.current_object_type = None
            self.cursor_calls = 0
            self.rollback_calls = 0

        def cursor(self):
            self.cursor_calls += 1
            return FakeAclCursor(self)

        def rollback(self):
            self.rollback_calls += 1

    def owner_acl_rows(role: str, object_type: str, public_privileges=()):
        owner_oid = 17001 + sorted(expected_pairs).index(role)
        owner_privileges = (
            ["EXECUTE"]
            if object_type == "function"
            else ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "MAINTAIN"]
        )
        rows = [(role, owner_oid, privilege) for privilege in owner_privileges]
        rows.extend((role, 0, privilege) for privilege in public_privileges)
        return rows

    def legacy_acl_rows(function_public: bool = False, table_public_role: str | None = None):
        rows = {}
        for role in expected_pairs:
            rows[(role, "function")] = owner_acl_rows(role, "function", ("EXECUTE",) if function_public else ())
            rows[(role, "table")] = owner_acl_rows(role, "table", ("SELECT",) if role == table_public_role else ())
        return rows

    def with_deviation_lookup(value: bool, fn: Callable[[], object]) -> object:
        original = migrations._g1_default_acl_deviation_accepted
        migrations._g1_default_acl_deviation_accepted = lambda: value
        try:
            return fn()
        finally:
            migrations._g1_default_acl_deviation_accepted = original

    expected_pairs = {
        "v29_cordis_executor": "v29_cordis",
        "v29_migration_admin": "v29_migrations",
        "v29_exec_owner": "v29_exec",
        "v29_runtime": "v29_obs",
    }
    expected_provenance = {
        "v29_cordis_executor": "docs/designs/v29-g0/sql/0001_cordis_base.sql: CREATE SCHEMA v29_cordis AUTHORIZATION v29_cordis_executor",
        "v29_migration_admin": "docs/designs/v29-g0/sql/0001_cordis_base.sql: CREATE SCHEMA v29_migrations AUTHORIZATION v29_migration_admin",
        "v29_exec_owner": "docs/designs/v29-g0/sql/0003_exec_base.sql: CREATE SCHEMA v29_exec AUTHORIZATION v29_exec_owner",
        "v29_runtime": "docs/designs/v29-g0/sql/0005_runtime_projection.sql: CREATE SCHEMA v29_obs AUTHORIZATION v29_runtime",
    }
    check(len(DEFAULT_ACL_PROBE_BINDINGS) == 4, "default ACL probe binding count exact")
    check({binding.role: binding.schema for binding in DEFAULT_ACL_PROBE_BINDINGS} == expected_pairs, "default ACL probe binding pairs exact")
    check({binding.role: binding.provenance for binding in DEFAULT_ACL_PROBE_BINDINGS} == expected_provenance, "default ACL probe binding provenance exact")

    schema_entry = _parse_default_acl_revoke(
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs "
        "REVOKE ALL ON FUNCTIONS FROM PUBLIC"
    )
    check(schema_entry == DefaultAclRevoke("v29_runtime", "v29_obs", "function"), "schema-scoped default ACL parse exact")
    check(schema_entry.schema == "v29_obs" and schema_entry.scope == "schema", "schema-scoped inventory record keeps schema string")
    global_entry = _parse_default_acl_revoke(
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime "
        "REVOKE ALL ON FUNCTIONS FROM PUBLIC"
    )
    check(global_entry == DefaultAclRevoke("v29_runtime", None, "function"), "global default ACL parse exact")
    check(global_entry.schema is None and global_entry.scope == "global", "global inventory record uses None schema")

    legacy = _expected_default_acl_inventory("schema")
    future = _expected_default_acl_inventory("global")
    registry = _load_step_registry()
    live_inventory = _expected_live_inventory(registry)
    check(live_inventory["default_acl_revokes"] == legacy, "current executable inventory remains complete legacy schema-scoped set")
    check(len(legacy) == 8, "legacy default ACL inventory has eight declarations")
    check(sum(1 for row in legacy if row.object_type == "table") == 4, "legacy inventory has four table declarations")
    check(sum(1 for row in legacy if row.object_type == "function") == 4, "legacy inventory has four function declarations")
    check(all(row.schema is not None for row in legacy), "legacy inventory has no global rows")
    check(len(future) == 8, "future default ACL inventory has eight declarations")
    check(sum(1 for row in future if row.schema is None and row.object_type == "function") == 4, "future inventory has four global function rows")
    check(sum(1 for row in future if row.schema is not None and row.object_type == "table") == 4, "future inventory keeps four schema table rows")
    check(_validated_default_acl_inventory(legacy) == legacy, "legacy inventory validation accepts old freeze shape")
    check(_validated_default_acl_inventory(future) == future, "future inventory validation accepts global function shape")

    def registry_with_step_buffer(version: int, buffer: str) -> object:
        steps = dict(registry.steps)
        steps[version] = replace(
            steps[version],
            buffer=buffer,
            digest=hashlib.sha256(buffer.encode("utf-8")).hexdigest(),
        )
        return replace(registry, steps=steps)

    def registry_with_replacement(version: int, old: str, new: str) -> object:
        step = registry.steps[version]
        check(step.buffer.count(old) == 1, "in-memory default ACL mutation anchor is unique")
        return registry_with_step_buffer(version, step.buffer.replace(old, new, 1))

    runtime_table_revoke = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs\n"
        "  REVOKE ALL ON TABLES FROM PUBLIC;"
    )
    duplicate_registry = registry_with_replacement(
        5,
        runtime_table_revoke,
        runtime_table_revoke + "\n" + runtime_table_revoke,
    )
    duplicate_error = expect_config_rejection(
        "duplicated declaration in executable buffer rejected during inventory derivation",
        lambda: _expected_live_inventory(duplicate_registry),
    )
    check("duplicate default ACL declaration" in str(duplicate_error), "inventory derivation preserves duplicates for rejection")

    global_table_revoke = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime\n"
        "  REVOKE ALL ON TABLES FROM PUBLIC;"
    )
    missing_schema_registry = registry_with_replacement(5, runtime_table_revoke, global_table_revoke)
    missing_schema_error = expect_config_rejection(
        "missing IN SCHEMA in executable buffer rejected during inventory derivation",
        lambda: _expected_live_inventory(missing_schema_registry),
    )
    check("object type is not function" in str(missing_schema_error), "global table cannot substitute for the required schema table row")

    cordis_table = DefaultAclRevoke("v29_cordis_executor", "v29_cordis", "table")
    cordis_schema_function = DefaultAclRevoke("v29_cordis_executor", "v29_cordis", "function")
    cordis_global_function = DefaultAclRevoke("v29_cordis_executor", None, "function")
    duplicated = list(legacy) + [cordis_table]
    expect_config_rejection("duplicate default ACL declaration rejected", lambda: _validated_default_acl_inventory(duplicated))

    wrong_role_inventory = set(legacy)
    wrong_role_inventory.remove(cordis_table)
    wrong_role_inventory.add(DefaultAclRevoke("v29_readonly", "v29_cordis", "table"))
    expect_config_rejection("wrong default ACL role rejected", lambda: _validated_default_acl_inventory(wrong_role_inventory))

    wrong_scope_inventory = set(legacy)
    wrong_scope_inventory.remove(cordis_table)
    wrong_scope_inventory.add(DefaultAclRevoke("v29_cordis_executor", "v29_exec", "table"))
    expect_config_rejection("wrong default ACL declaration schema rejected", lambda: _validated_default_acl_inventory(wrong_scope_inventory))

    missing_in_schema_entry = _parse_default_acl_revoke(
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime "
        "REVOKE ALL ON TABLES FROM PUBLIC"
    )
    check(missing_in_schema_entry.schema is None and missing_in_schema_entry.object_type == "table", "missing IN SCHEMA parses as a global table candidate rather than a schema row")
    global_table_inventory = set(future)
    global_table_inventory.add(missing_in_schema_entry)
    expect_config_rejection("missing IN SCHEMA table declaration rejected as wrong object type", lambda: _validated_default_acl_inventory(global_table_inventory))

    wrong_object_inventory = set(future)
    wrong_object_inventory.add(DefaultAclRevoke("v29_runtime", None, "sequence"))
    expect_config_rejection("default ACL object type outside table/function rejected", lambda: _validated_default_acl_inventory(wrong_object_inventory))
    malformed_record_inventory = list(future) + [DefaultAclRevoke("v29_runtime", None, [])]
    expect_config_rejection("malformed default ACL inventory record rejected", lambda: _validated_default_acl_inventory(malformed_record_inventory))

    mixed_inventory = set(future)
    mixed_inventory.remove(cordis_global_function)
    mixed_inventory.add(cordis_schema_function)
    expect_config_rejection("mixed schema/global function inventory rejected", lambda: _validated_default_acl_inventory(mixed_inventory))

    incomplete_inventory = set(future)
    incomplete_inventory.remove(cordis_global_function)
    expect_config_rejection("incomplete global default ACL inventory rejected", lambda: _validated_default_acl_inventory(incomplete_inventory))

    malformed_shapes = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime REVOKE ALL ON FUNCTIONS FROM v29_readonly",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs GRANT ALL ON TABLES TO PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON SEQUENCES FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON FUNCTIONS FROM PUBLIC extra",
    )
    for bad_shape in malformed_shapes:
        expect_config_rejection(
            "malformed default ACL shape rejected",
            lambda bad_shape=bad_shape: _parse_default_acl_revoke(bad_shape),
        )

    legacy_plan = _default_acl_validation_plan({"default_acl_revokes": legacy})
    check(len(legacy_plan.global_configuration_checks) == 0, "legacy plan has no global configuration checks")
    check(len(legacy_plan.creation_probes) == 8, "legacy plan keeps eight creation probes")
    check(
        [(probe.role, probe.probe_schema, probe.object_type) for probe in legacy_plan.creation_probes]
        == sorted((row.role, row.schema, row.object_type) for row in legacy),
        "legacy creation probe order and schema binding preserve current behavior",
    )
    check(all(probe.declaration_schema == probe.probe_schema for probe in legacy_plan.creation_probes), "legacy probe schemas come from declaration scope")
    check(all(probe.probe_schema_source == "declaration_scope" for probe in legacy_plan.creation_probes), "legacy probe schema source exact")
    check(_default_acl_live_probe_plan({"default_acl_revokes": legacy}) == legacy_plan, "legacy live probe plan remains enabled")

    future_plan = _default_acl_validation_plan({"default_acl_revokes": future})
    check(len(future_plan.global_configuration_checks) == 4, "future plan separates four per-role global configuration checks")
    check(
        sorted((check_row.role, check_row.object_type, check_row.expected_defaclnamespace, check_row.expected_defaclobjtype) for check_row in future_plan.global_configuration_checks)
        == sorted((role, "function", 0, "f") for role in expected_pairs),
        "future global configuration checks require defaclnamespace zero and function object type",
    )
    check(len(future_plan.creation_probes) == 8, "future plan keeps eight creation probes")
    function_probes = [probe for probe in future_plan.creation_probes if probe.object_type == "function"]
    table_probes = [probe for probe in future_plan.creation_probes if probe.object_type == "table"]
    check(len(function_probes) == 4 and len(table_probes) == 4, "future probe object type partition exact")
    check(all(probe.declaration_schema is None for probe in function_probes), "future function declarations remain globally scoped")
    check(all(probe.probe_schema == expected_pairs[probe.role] for probe in function_probes), "future function probes use explicit role/schema bindings rather than declaration scope")
    check(all(probe.probe_schema_source == "default_acl_probe_binding" for probe in function_probes), "future function probe schema source exact")
    check(all(probe.probe_schema_provenance == expected_provenance[probe.role] for probe in function_probes), "future function probe provenance exact")
    check(all(probe.declaration_schema == expected_pairs[probe.role] for probe in table_probes), "future table declarations remain schema scoped")
    check(all(probe.probe_schema == probe.declaration_schema for probe in table_probes), "future table probes use declaration schema")
    expect_apply_rejection(
        "future global live probe plan fails closed before strict catalog enforcement",
        lambda: _default_acl_live_probe_plan({"default_acl_revokes": future}),
    )

    original_deviation_lookup = migrations._g1_default_acl_deviation_accepted

    def forbidden_deviation_lookup():
        raise AssertionError("future global live validation read the deviation ledger before rejection")

    migrations._g1_default_acl_deviation_accepted = forbidden_deviation_lookup
    try:
        try:
            migrations._validate_default_acl_revokes(
                GuardConnection(),
                {"default_acl_revokes": future},
                LiveValidationResult(),
            )
        except MigrationApplyError as exc:
            check(exc.reason == "catalog_validation_unsupported", "future global live validation rejects before connection or waiver access")
        else:
            raise AssertionError("future global live validation was not rejected")
    finally:
        migrations._g1_default_acl_deviation_accepted = original_deviation_lookup

    accepted_connection = FakeAclConnection(legacy_acl_rows(function_public=True))
    accepted_result = LiveValidationResult()
    accepted_ok = with_deviation_lookup(
        True,
        lambda: migrations._validate_default_acl_revokes(
            accepted_connection,
            {"default_acl_revokes": legacy},
            accepted_result,
        ),
    )
    check(accepted_ok is True, "schema-scoped function PUBLIC EXECUTE is excused only with the accepted waiver")
    check(accepted_connection.cursor_calls == 8, "legacy fake probe used exactly eight cursors")
    check(accepted_result.failures == [], "accepted-waiver legacy probe records no failures")
    check(accepted_result.stats["default_acl_table_probes_without_public"] == 4, "accepted-waiver legacy table probes pass")
    check(accepted_result.stats["default_acl_function_probes_without_public"] == 0, "accepted-waiver legacy function probes still carry PUBLIC")
    check(accepted_result.stats["default_acl_function_accepted_deviations"] == 4, "accepted waiver covers exactly four schema function probes")
    check(accepted_result.stats["default_acl_probe_failures"] == 0, "accepted-waiver legacy probe failure count exact")

    unaccepted_connection = FakeAclConnection(legacy_acl_rows(function_public=True))
    unaccepted_result = LiveValidationResult()
    unaccepted_ok = with_deviation_lookup(
        False,
        lambda: migrations._validate_default_acl_revokes(
            unaccepted_connection,
            {"default_acl_revokes": legacy},
            unaccepted_result,
        ),
    )
    check(unaccepted_ok is False, "schema-scoped function PUBLIC EXECUTE fails without the waiver")
    check(unaccepted_result.stats["default_acl_function_accepted_deviations"] == 0, "no function deviations accepted without waiver")
    check(unaccepted_result.stats["default_acl_probe_failures"] == 4, "unaccepted function PUBLIC failure count exact")
    check(any("PUBLIC privilege remains" in failure for failure in unaccepted_result.failures), "unaccepted function PUBLIC failure is recorded")

    table_public_connection = FakeAclConnection(legacy_acl_rows(table_public_role="v29_exec_owner"))
    table_public_result = LiveValidationResult()
    table_public_ok = with_deviation_lookup(
        True,
        lambda: migrations._validate_default_acl_revokes(
            table_public_connection,
            {"default_acl_revokes": legacy},
            table_public_result,
        ),
    )
    check(table_public_ok is False, "PUBLIC privilege on a probe table remains failure even with waiver")
    check(table_public_result.stats["default_acl_table_probes_without_public"] == 3, "table PUBLIC failure count isolates the three clean tables")
    check(table_public_result.stats["default_acl_function_probes_without_public"] == 4, "table negative leaves clean function probes passing")
    check(table_public_result.stats["default_acl_function_accepted_deviations"] == 0, "table negative accepts no function deviation")
    check(table_public_result.stats["default_acl_probe_failures"] == 1, "table PUBLIC probe failure count exact")
    check(
        "v29_exec_owner:v29_exec:table=public_present" in table_public_result.stats["default_acl_probe_details"],
        "table PUBLIC failure detail identifies the affected probe",
    )


def check_module_inertness() -> None:
    source = Path(__file__).read_text(encoding="utf-8")
    check(not re.search(r"^\s*(import|from)\s+psycopg2\b", source, re.MULTILINE), "contract test must not import the database driver")
    tree = ast.parse(source)
    bare_top_level_calls = [
        node for node in tree.body
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
    ]
    check(bare_top_level_calls == [], "module import must not invoke acceptance")
    check('if __name__ == "__main__":' in source, "live acceptance remains guarded by script entry")


def check_accept_actual_artifact_wiring() -> None:
    source = (ROOT / "v29/migrations.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }

    top_level_contract_import = any(
        (
            isinstance(node, ast.ImportFrom)
            and node.module == "v29.tests.test_contracts"
        )
        or (
            isinstance(node, ast.Import)
            and any(alias.name == "v29.tests.test_contracts" for alias in node.names)
        )
        for node in tree.body
    )
    check(not top_level_contract_import, "contract validators must not be module-level migrations imports")

    version_function = functions.get("_check_server_version")
    check(version_function is not None, "server version probe exists")
    queries = []
    for node in ast.walk(version_function):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "execute"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            queries.append(node.args[0].value)
    check("SELECT version()" in queries, "server version text comes from SELECT version()")
    check("SHOW server_version" not in queries, "short SHOW server_version text is not used")
    check("SHOW server_version_num" in queries, "server_version_num still comes from SHOW server_version_num")

    validator_function = functions.get("_validate_actual_artifact_documents")
    check(validator_function is not None, "actual artifact validator helper exists")
    required_validators = {"validate_receipt", "validate_coverage", "validate_receipt_coverage_consistency"}
    imported_validators = set()
    called_validators = set()
    for node in ast.walk(validator_function):
        if isinstance(node, ast.ImportFrom) and node.module == "v29.tests.test_contracts":
            imported_validators.update(alias.name for alias in node.names)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            called_validators.add(node.func.id)
    check(required_validators <= imported_validators, "actual artifact validators are lazily imported")
    check(required_validators <= called_validators, "all three actual artifact validators are called")

    accept_function = functions.get("accept")
    check(accept_function is not None, "accept entry exists")
    validation_calls = []
    write_calls = []
    for node in ast.walk(accept_function):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id == "_validate_actual_artifact_documents":
            validation_calls.append(node)
        if node.func.id == "_write_private_json":
            write_calls.append(node)
    validates_actual_objects = any(
        len(node.args) == 2
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "receipt"
        and isinstance(node.args[1], ast.Name)
        and node.args[1].id == "coverage"
        for node in validation_calls
    )
    check(validates_actual_objects, "accept validates the actual in-memory receipt and coverage")
    check(bool(write_calls), "accept writes artifact documents")
    check(
        bool(validation_calls) and bool(write_calls) and min(node.lineno for node in validation_calls) < min(node.lineno for node in write_calls),
        "actual artifact validation is wired before artifact writes",
    )


def _check_static_contracts() -> None:
    global CASES
    CASES = 0
    check_envelope_and_identity_rules()
    receipt, coverage = check_positive_documents()
    check_server_version_document_shape(receipt)
    check_receipt_rejections(receipt)
    check_coverage_rejections(coverage)
    check_cross_rejections(receipt, coverage)
    check_default_acl_inventory_structure()
    check_module_inertness()
    check_accept_actual_artifact_wiring()
    print(
        "[passed] v29 contract schema static checks; "
        f"cases={CASES}; coverage_rows=48; partition=5/8/35; vectors_pass=0"
    )


def main() -> int:
    """Run static checks, then the later live acceptance entry when this script itself is run."""
    _check_static_contracts()
    from v29.migrations import accept

    return accept()


if __name__ == "__main__":
    raise SystemExit(main())
