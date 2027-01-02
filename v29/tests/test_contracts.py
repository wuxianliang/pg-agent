#!/usr/bin/env python3
"""Standalone V29 G1 contract/receipt/coverage checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
import re
import sys
import tempfile
import types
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
from v29.g1_vector_runner import (  # noqa: E402
    CLOSED_VECTOR_IDS,
    RUNNER_IDENTITY,
    VECTOR_CASES,
    compute_es_canon_golden_binding,
    empty_vector_execution,
    load_vector_contract,
    refresh_vector_execution,
    runner_sha256,
    vector_execution_digest,
    vector_result_digest,
)

CASES = 0
STATIC_CONTRACT_CASES = 400

SCHEMA_ID_RECEIPT = "v29-g1-receipt-v1"
SCHEMA_ID_COVERAGE = "v29-g1-coverage-v1"
SCHEMA_ID_RECEIPT_V2 = "v29-g1-receipt-v2"
SCHEMA_ID_COVERAGE_V2 = "v29-g1-coverage-v2"
SCHEMA_ID_RECEIPT_V3 = "v29-g1-receipt-v3"
SCHEMA_ID_COVERAGE_V3 = "v29-g1-coverage-v3"
RECEIPT_DOMAIN_V2 = b"v29.g1.receipt.v2"
COVERAGE_DOMAIN_V2 = b"v29.g1.coverage.v2"
RECEIPT_DOMAIN_V3 = b"v29.g1.receipt.v3"
COVERAGE_DOMAIN_V3 = b"v29.g1.coverage.v3"
CLEANUP_DOMAIN_V2 = b"v29.g1.cleanup-proof.v2"
RECEIPT_DOMAIN = b"v29.g1.receipt.v1"
COVERAGE_DOMAIN = b"v29.g1.coverage.v1"
GATE = "G1"
G1R_COMMAND = ["uv", "run", "--frozen", "python", "-m", "v29.migrations", "accept", "--profile", "g1-r"]

SOURCE_MANIFEST_SHA256 = "667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080"
MAPPING_DRAFT_SHA256 = "2075b8c2a64904800cea6eacaa88631c59cbcf336914e65bea14577e5950fc4f"
FREEZE_INDEX_PATH = "docs/reviews/v29-g0-reference-freeze.md"
FREEZE_INDEX_SHA256 = "94711e900dd40f1854ccff42a5fad1fba5930140b22c6a7075cb4baf8b07fc07"
VALIDATOR_SHA256 = "6d86548f73543c3d60c6c7eb4f1b425a6d0d18bb370ba462401366aa3eeb952e"
VALIDATION_SUMMARY_SHA256 = "72f2dad39857f33655b3fbd3bb3d23a274caead4fef989cff469ae07d2856e93"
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
    1: "b27175ed665dbfc5fd54ca1c37c69d1cdb50b2cbe16c8333acdd694825f799ea",
    2: "b7f11f7fc4f0b801cb638b824526cb13530b717643ce172a0ead2d552e93bb7d",
    3: "e2856474f9f6414e9f51c955d52bea3c30255873e6e3df152f7b646cdd67fad4",
    4: "84a98d9c2bf930a8127771dc43f898a626f7d6bf1ee28d688e4fd906559b53ab",
    5: "5c7a05af039f45b7479682665143e050a2b11d9dd6e9697ecb85aaf5d3ed241c",
}
REFERENCE_PATH_BY_VERSION = {
    1: "docs/designs/v29-g0/sql/0001_cordis_base.sql",
    2: "docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql",
    3: "docs/designs/v29-g0/sql/0003_exec_base.sql",
    4: "docs/designs/v29-g0/sql/0004_exec_runtime.sql",
    5: "docs/designs/v29-g0/sql/0005_runtime_projection.sql",
}
G1_STUB_BODY_PIN_SHA256 = "ca214b6421b48126bfe9fe54c09494b87301220d7d696567ddef6ab7374ba87f"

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
    require(postgres["server_version_num"] == 180004, "server_version_num is not exactly 180004")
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


RECEIPT_REQUIRED_KEYS_V2 = RECEIPT_REQUIRED_KEYS | frozenset({"vector_execution", "cleanup_proof", "strict_acl_evidence"})
COVERAGE_REQUIRED_KEYS_V2 = COVERAGE_REQUIRED_KEYS | frozenset({
    "run_id", "artifact_digests", "freeze_baseline", "runner_execution", "cleanup_proof", "strict_acl_evidence",
})
COVERAGE_ROW_KEYS_V2 = COVERAGE_ROW_KEYS | frozenset({"vector_digest", "runner_identity", "vector_result_digest"})
VECTOR_EXECUTION_KEYS = frozenset({
    "runner_identity", "runner_sha256", "execution_status", "executed_vector_ids", "results",
    "vector_digests", "es_canon_golden", "execution_digest",
})
VECTOR_RESULT_KEYS = frozenset({"vector_id", "vector_digest", "result", "cases", "evidence", "result_digest"})
GOLDEN_BINDING_KEYS = frozenset({"request_sha256", "response_sha256", "golden_sha256"})
CLEANUP_PROOF_KEYS = frozenset({"accept_entries", "vector_entries", "scratch_destroyed", "proof_digest"})
CLEANUP_ENTRY_KEYS = frozenset({"case", "proof"})
CLEANUP_ENTRY_PROOF_KEYS = frozenset({"pg_ctl_returncode", "postmaster_pid_absent", "root_removed", "destroyed"})
STRICT_ACL_KEYS = frozenset({
    "strict_ok", "default_acl_observation_sha256", "global_function_rows_exact",
    "table_probes_without_public", "function_probes_without_public", "probe_cleanup_expected",
    "probe_cleanup_absent", "fresh_session_probe_absent", "object_grants_exact", "object_grants_expected",
})
EXECUTABLE_FILE_DIGEST_PATHS = (
    "v29/migrations.py",
    "v29/correction_g1_default_acl.py",
    "v29/cordis/schema_v1.sql",
    "v29/exec/schema_v1.sql",
    "v29/g1_vector_runner.py",
    "v29/contracts/envelope.py",
    "v29/contracts/errors.py",
    "v29/contracts/identity.py",
    "v29/exec/seam.py",
    "v29/tests/test_contracts.py",
    "v29/tests/test_forward_correction.py",
    "v29/tests/test_g1_vector_runner.py",
    "v29/tests/test_seam.py",
)


def _cleanup_entry_valid(entry: Any) -> bool:
    if type(entry) is not dict or set(entry) != set(CLEANUP_ENTRY_KEYS):
        return False
    proof = entry.get("proof")
    return type(entry.get("case")) is str and type(proof) is dict and set(proof) == set(CLEANUP_ENTRY_PROOF_KEYS) and (
        proof.get("pg_ctl_returncode") == 0
        and proof.get("postmaster_pid_absent") is True
        and proof.get("root_removed") is True
        and proof.get("destroyed") is True
    )


def _validate_artifact_digests_v2(value: Any) -> None:
    require(type(value) is dict and value, "artifact_digests missing")
    require(SECTION10_SCHEMA_ARTIFACT_KEY in value, "artifact digests missing section 10 schema digest")
    for path, digest in value.items():
        require(type(path) is str and not path.startswith("/") and ".." not in path.split("/"), "artifact digest path invalid")
        require_sha256(digest, "artifact digest")
    for path in EXECUTABLE_FILE_DIGEST_PATHS:
        require(path in value, "candidate executable digest missing " + path)
        actual = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        require(value[path] == actual, "stale candidate executable bytes bound for " + path)


def _validate_cleanup_proof(document: Any, require_complete: bool) -> None:
    require_keys(document, CLEANUP_PROOF_KEYS, frozenset(), "cleanup proof")
    accept_entries = document["accept_entries"]
    vector_entries = document["vector_entries"]
    require(type(accept_entries) is list and type(vector_entries) is list, "cleanup entries are not arrays")
    require(all(type(entry) is dict and set(entry) == set(CLEANUP_ENTRY_KEYS) for entry in accept_entries + vector_entries), "cleanup entry shape invalid")
    for entry in accept_entries + vector_entries:
        proof = entry["proof"]
        require(type(proof) is dict and set(proof) == set(CLEANUP_ENTRY_PROOF_KEYS), "cleanup proof entry keys invalid")
        require(type(proof["pg_ctl_returncode"]) is int or proof["pg_ctl_returncode"] is None, "cleanup return code invalid")
        for key in ("postmaster_pid_absent", "root_removed", "destroyed"):
            require(type(proof[key]) is bool, "cleanup proof boolean invalid")
    expected_destroyed = bool(accept_entries + vector_entries) and all(_cleanup_entry_valid(entry) for entry in accept_entries + vector_entries)
    require(document["scratch_destroyed"] is expected_destroyed, "cleanup scratch_destroyed does not match proof entries")
    require(document["proof_digest"] == domain_digest(CLEANUP_DOMAIN_V2, document, "proof_digest"), "cleanup proof digest mismatch")
    if require_complete:
        require(len(accept_entries) == 9 and len(vector_entries) == 9, "pass cleanup proof does not cover accept and vector scratch clusters")
        require(document["scratch_destroyed"] is True, "pass cleanup proof incomplete")


def _validate_strict_acl(document: Any, require_pass: bool) -> None:
    require_keys(document, STRICT_ACL_KEYS, frozenset(), "strict ACL evidence")
    require(type(document["strict_ok"]) is bool, "strict ACL flag invalid")
    digest = document["default_acl_observation_sha256"]
    require(digest is None or (type(digest) is str and SHA256_RE.fullmatch(digest) is not None), "strict ACL digest invalid")
    for key in STRICT_ACL_KEYS - {"strict_ok", "default_acl_observation_sha256"}:
        require(type(document[key]) is int, "strict ACL count invalid")
    if require_pass:
        require(document["strict_ok"] is True, "pass artifact lacks strict ACL pass evidence")
        require_sha256(document["default_acl_observation_sha256"], "pass strict ACL digest")
        require(document["global_function_rows_exact"] == 4, "global function ACL rows not exactly four")
        require(document["table_probes_without_public"] == 4, "table ACL probe count mismatch")
        require(document["function_probes_without_public"] == 4, "function ACL probe count mismatch")
        require(document["probe_cleanup_expected"] == 8, "ACL probe cleanup expected count mismatch")
        require(document["probe_cleanup_absent"] == 8, "ACL probe cleanup absent count mismatch")
        require(document["fresh_session_probe_absent"] == 8, "fresh-session ACL probe absence count mismatch")
        require(document["object_grants_exact"] > 0 and document["object_grants_exact"] == document["object_grants_expected"], "object grant exactness evidence mismatch")


def validate_vector_execution_v2(document: Any) -> None:
    require_keys(document, VECTOR_EXECUTION_KEYS, frozenset(), "vector execution")
    require(document["runner_identity"] == RUNNER_IDENTITY, "wrong runner identity")
    require(document["runner_sha256"] == runner_sha256(), "stale runner executable digest")
    require(document["execution_status"] in {"executed", "not_run", "failed"}, "unknown vector execution status")
    executed = document["executed_vector_ids"]
    require(type(executed) is list and all(item in CLOSED_VECTOR_IDS for item in executed), "executed vector id outside closed set")
    require(len(executed) == len(set(executed)), "duplicate executed vector id")
    if document["execution_status"] == "executed":
        require(tuple(executed) == CLOSED_VECTOR_IDS, "executed vector set is not exactly the five closed IDs")
    contract = load_vector_contract()
    require(document["vector_digests"] == contract["vector_digests"], "vector digest binding mismatch")
    require(document["es_canon_golden"] == contract["golden_binding"], "ES golden byte binding mismatch")
    results = document["results"]
    require(type(results) is list and len(results) == 5, "vector result row count is not exactly five")
    ids = [row.get("vector_id") if type(row) is dict else None for row in results]
    require(tuple(ids) == CLOSED_VECTOR_IDS, "vector result IDs are not exactly the ordered closed set")
    for row in results:
        require_keys(row, VECTOR_RESULT_KEYS, frozenset(), "vector result")
        vector_id = row["vector_id"]
        require(row["vector_digest"] == contract["vector_digests"][vector_id], "vector result digest binding mismatch")
        require(row["result"] in {"pass", "fail", "not_run"}, "unknown vector result")
        require(type(row["cases"]) is dict and set(row["cases"]) == set(VECTOR_CASES[vector_id]), "vector result case keys mismatch")
        require(all(value in {"pass", "fail", "not_run"} for value in row["cases"].values()), "vector result case value invalid")
        require(type(row["evidence"]) is dict, "vector result evidence is not an object")
        case_values = list(row["cases"].values())
        if row["result"] == "pass":
            require(all(value == "pass" for value in case_values), "pass vector has a non-pass case")
        elif row["result"] == "not_run":
            require(all(value == "not_run" for value in case_values), "not_run vector has executed cases")
        else:
            require(any(value == "fail" for value in case_values), "fail vector lacks a failing case")
        require(row["result_digest"] == vector_result_digest(row), "vector result digest mismatch")
    require(document["execution_digest"] == vector_execution_digest(document), "vector execution digest mismatch")


def validate_receipt_v2(document: Any) -> None:
    require_keys(document, RECEIPT_REQUIRED_KEYS_V2, RECEIPT_OPTIONAL_KEYS, "receipt")
    scan_forbidden_document_content(document, "receipt")
    require(document["schema_id"] == SCHEMA_ID_RECEIPT_V2 and document["v"] == 2 and document["gate"] == GATE, "receipt identity invalid")
    require(document["verdict"] in RECEIPT_VERDICTS, "unknown receipt verdict")
    require(UUID_RE.fullmatch(str(document["run_id"])) is not None, "receipt run_id invalid")
    require(document["command"] == G1_COMMAND, "receipt command mismatch")
    vectors = document["vectors"]
    require_keys(vectors, VECTORS_KEYS, frozenset(), "vectors")
    require(vectors["total"] == 48 and vectors["g1_in_scope"] == 5 and vectors["g1_partial"] == 8 and vectors["later_gate"] == 35, "vector partition mismatch")
    validate_vector_execution_v2(document["vector_execution"])
    results = document["vector_execution"]["results"]
    passed = sum(row["result"] == "pass" for row in results)
    failed = sum(row["result"] == "fail" for row in results)
    require(vectors["pass"] == passed, "receipt vectors.pass does not match closed-vector results")
    require(vectors["fail"] == failed, "receipt vectors.fail does not match closed-vector results")
    require(vectors["live"] == len(document["vector_execution"]["executed_vector_ids"]), "receipt live count mismatch")
    require(passed <= 5, "non-closed vector pass credit present")
    _validate_artifact_digests_v2(document["artifact_digests"])
    freeze = document["freeze_baseline"]
    require_keys(freeze, FREEZE_BASELINE_KEYS, frozenset(), "freeze baseline")
    require(freeze["freeze_index_path"] == FREEZE_INDEX_PATH, "freeze index path mismatch")
    require(freeze["freeze_index_sha256"] == FREEZE_INDEX_SHA256, "freeze index digest mismatch")
    require(freeze["validator_sha256"] == VALIDATOR_SHA256, "validator digest mismatch")
    require(freeze["validation_summary_sha256"] == VALIDATION_SUMMARY_SHA256, "validation summary digest mismatch")
    require(freeze["inventory_match"] is True and freeze["accepted_open_deviations"] == ACCEPTED_OPEN_DEVIATIONS, "freeze baseline mismatch")
    _validate_cleanup_proof(document["cleanup_proof"], document["verdict"] == "pass_green")
    _validate_strict_acl(document["strict_acl_evidence"], document["verdict"] == "pass_green")
    require(document["external_io_count"] == 0 and document["retry_count"] == 0, "external IO or retry count nonzero")
    postgres = document["postgres"]
    require_keys(postgres, POSTGRES_KEYS, frozenset(), "postgres")
    require(postgres["server_version_num"] == 180004, "server_version_num is not exactly 180004")
    require(postgres["dsn_recorded"] is False and postgres["connection"] == "unix_socket_scratch", "postgres connection evidence invalid")
    migrations = document["migrations"]
    require_keys(migrations, MIGRATIONS_KEYS, frozenset(), "migrations")
    require(migrations["order"] == MIGRATION_ORDER and migrations["applied_versions"] == APPLIED_VERSIONS and migrations["deferred_steps"] == DEFERRED_STEPS, "migration chain binding mismatch")
    require(migrations["six_step_chain_complete"] is False and migrations["loaded_reference_as_is"] is False, "deferred/reference semantics invalid")
    require(migrations["unknown_higher_version"] is False and migrations["partial_marker"] is False and migrations["digest_mismatch"] is False, "ledger contamination flags true")
    require(len(migrations["steps"]) == 5, "migration step evidence count mismatch")
    require_keys(document["static_checks"], STATIC_CHECKS_KEYS, frozenset(), "static checks")
    require(all(value == "pass" for value in document["static_checks"].values()), "static check evidence not pass")
    require_keys(document["live_checks"], LIVE_CHECKS_KEYS, frozenset(), "live checks")
    require(all(value in {"pass", "fail"} for value in document["live_checks"].values()), "live check value invalid")
    if document["verdict"] == "pass_green":
        require(passed == 5 and failed == 0 and vectors["live"] == 5, "pass_green without exactly five passing closed vectors")
        require(document["vector_execution"]["execution_status"] == "executed", "pass_green without closed-vector execution")
        require(all(value == "pass" for value in document["live_checks"].values()), "pass_green with failing live check")
        require(postgres["scratch_destroyed"] is True, "pass_green without scratch destruction")
    require(document["receipt_digest"] == domain_digest(RECEIPT_DOMAIN_V2, document, "receipt_digest"), "receipt digest mismatch")


def validate_coverage_v2(document: Any, manifest: Mapping[str, Any] | None = None) -> None:
    require_keys(document, COVERAGE_REQUIRED_KEYS_V2, frozenset(), "coverage")
    scan_forbidden_document_content(document, "coverage")
    require(document["schema_id"] == SCHEMA_ID_COVERAGE_V2 and document["v"] == 2 and document["gate"] == GATE, "coverage identity invalid")
    require(document["verdict"] in {"closed_vectors_pass", "incomplete", "fail"}, "coverage verdict outside v2 closed set")
    require(document["vector_execution"] in {"closed_set_executed", "not_run"}, "coverage vector execution value invalid")
    require(UUID_RE.fullmatch(str(document["run_id"])) is not None, "coverage run_id invalid")
    validate_vector_execution_v2(document["runner_execution"])
    _validate_artifact_digests_v2(document["artifact_digests"])
    _validate_cleanup_proof(document["cleanup_proof"], document["verdict"] == "closed_vectors_pass")
    _validate_strict_acl(document["strict_acl_evidence"], document["verdict"] == "closed_vectors_pass")
    require(document["source_manifest_sha256"] == SOURCE_MANIFEST_SHA256 and document["mapping_draft_sha256"] == MAPPING_DRAFT_SHA256, "coverage source digest mismatch")
    require(document["g1_in_scope"] == G1_IN_SCOPE and document["g1_partial"] == G1_PARTIAL and document["later_gate"] == LATER_GATE, "coverage partition arrays mismatch")
    rows = document["rows"]
    require(type(rows) is list and len(rows) == 48, "coverage row count mismatch")
    ids = [row.get("vector_id") if type(row) is dict else None for row in rows]
    require(len(ids) == len(set(ids)), "duplicate coverage vector result row")
    manifest = manifest or manifest_data()
    mirror = {row["vector_id"]: row["vector_digest"] for row in manifest["vectors"]}
    result_by_id = {row["vector_id"]: row for row in document["runner_execution"]["results"]}
    require(set(ids) == set(mirror), "coverage rows do not match manifest vector inventory")
    for row in rows:
        require_keys(row, COVERAGE_ROW_KEYS_V2, frozenset(), "coverage row")
        vector_id = row["vector_id"]
        expected_class = "g1_in_scope" if vector_id in G1_IN_SCOPE else "g1_partial" if vector_id in G1_PARTIAL else "later_gate"
        require(row["class"] == expected_class, "coverage row class mismatch")
        require(row["check_result"] in CHECK_RESULTS and row["vector_result"] in {"pass", "fail", "not_run"}, "coverage row result invalid")
        require(row["manifest_future_gates"] == next(item["future_gates"] for item in manifest["vectors"] if item["vector_id"] == vector_id), "coverage future gates mismatch")
        if vector_id in G1_IN_SCOPE:
            result = result_by_id[vector_id]
            require(row["vector_digest"] == mirror[vector_id] == result["vector_digest"], "closed coverage row vector digest mismatch")
            require(row["runner_identity"] == RUNNER_IDENTITY, "closed coverage row runner mismatch")
            require(row["vector_result"] == result["result"], "coverage row does not match runner result")
            if result["result"] in {"pass", "fail"}:
                require(row["vector_result_digest"] == result["result_digest"], "coverage result digest mismatch")
            else:
                require(row["vector_result_digest"] is None, "not_run coverage row has result digest")
        else:
            require(row["vector_result"] == "not_run", "partial or later vector counted as executed")
            require(row["runner_identity"] is None and row["vector_result_digest"] is None, "partial or later vector has runner credit")
    require(document["covered"] == [] and document["missing"] == [] and document["not_applicable"] == [] and document["static_only"] == [] and document["pending_mapping"] == [], "coverage transfer arrays nonempty")
    blocking = [row for row in rows if row["blocking_for_g1_check"] is True]
    closed_rows = [row for row in rows if row["class"] == "g1_in_scope"]
    if any(row["check_result"] == "fail" for row in blocking):
        expected = "fail"
    elif document["runner_execution"]["execution_status"] == "failed" or any(row["vector_result"] == "fail" for row in closed_rows):
        expected = "fail"
    elif any(row["check_result"] != "pass" for row in blocking) or document["runner_execution"]["execution_status"] != "executed" or any(row["vector_result"] != "pass" for row in closed_rows):
        expected = "incomplete"
    else:
        expected = "closed_vectors_pass"
    require(document["verdict"] == expected, "coverage verdict is not derived from blocking checks and closed-vector results")
    require(document["vector_execution"] == ("closed_set_executed" if document["runner_execution"]["execution_status"] == "executed" else "not_run"), "coverage vector execution summary mismatch")
    require(document["coverage_digest"] == domain_digest(COVERAGE_DOMAIN_V2, document, "coverage_digest"), "coverage digest mismatch")


def validate_receipt_coverage_consistency_v2(receipt: Mapping[str, Any], coverage: Mapping[str, Any]) -> None:
    require(receipt["run_id"] == coverage["run_id"], "receipt coverage run_id mismatch")
    require(receipt["artifact_digests"] == coverage["artifact_digests"], "receipt coverage executable digest binding mismatch")
    require(receipt["freeze_baseline"] == coverage["freeze_baseline"], "receipt coverage freeze binding mismatch")
    require(receipt["vector_execution"] == coverage["runner_execution"], "receipt coverage runner evidence mismatch")
    require(receipt["cleanup_proof"] == coverage["cleanup_proof"], "receipt coverage cleanup proof mismatch")
    require(receipt["strict_acl_evidence"] == coverage["strict_acl_evidence"], "receipt coverage ACL evidence mismatch")
    vectors = receipt["vectors"]
    require(vectors["g1_in_scope"] == len(coverage["g1_in_scope"]) == 5, "in-scope count mismatch")
    require(vectors["g1_partial"] == len(coverage["g1_partial"]) == 8, "partial count mismatch")
    require(vectors["later_gate"] == len(coverage["later_gate"]) == 35, "later count mismatch")
    require((receipt["verdict"] == "pass_green") == (coverage["verdict"] == "closed_vectors_pass"), "receipt/coverage pass verdicts inconsistent")


def _receipt_v2_view_from_v3(document: Mapping[str, Any]) -> dict[str, Any]:
    view = copy.deepcopy(dict(document))
    view["schema_id"] = SCHEMA_ID_RECEIPT_V2
    view["v"] = 2
    view["command"] = list(G1_COMMAND)
    view.pop("profile", None)
    view["receipt_digest"] = domain_digest(RECEIPT_DOMAIN_V2, view, "receipt_digest")
    return view


def _coverage_v2_view_from_v3(document: Mapping[str, Any]) -> dict[str, Any]:
    view = copy.deepcopy(dict(document))
    view["schema_id"] = SCHEMA_ID_COVERAGE_V2
    view["v"] = 2
    view.pop("profile", None)
    view["coverage_digest"] = domain_digest(COVERAGE_DOMAIN_V2, view, "coverage_digest")
    return view


def validate_receipt_v3(document: Any) -> None:
    require(type(document) is dict, "receipt is not an object")
    require(document.get("schema_id") == SCHEMA_ID_RECEIPT_V3 and document.get("v") == 3, "v3 receipt identity invalid")
    require(document.get("profile") == "g1-r", "v3 receipt profile invalid")
    require(document.get("command") == G1R_COMMAND, "v3 receipt command mismatch")
    require(document.get("receipt_digest") == domain_digest(RECEIPT_DOMAIN_V3, document, "receipt_digest"), "v3 receipt digest mismatch")
    if document.get("verdict") == "pass_green":
        from v29.migrations import G1_EXECUTABLE_SHA256_BY_VERSION

        migrations = document.get("migrations")
        require(type(migrations) is dict, "v3 pass_green migrations evidence missing")
        require(migrations.get("ledger_rows") == 5, "v3 pass_green ledger row count mismatch")
        require(migrations.get("applied_versions") == APPLIED_VERSIONS, "v3 pass_green applied versions mismatch")
        steps = migrations.get("steps")
        require(type(steps) is list and len(steps) == 5, "v3 pass_green step count mismatch")
        for expected_version, step in enumerate(steps, 1):
            require_keys(step, MIGRATION_STEP_KEYS, frozenset(), "v3 pass_green step")
            require(step["version"] == expected_version, "v3 pass_green step order mismatch")
            require(step["name"] == MIGRATION_ORDER[expected_version - 1], "v3 pass_green step name mismatch")
            require(step["marker_matches_executable"] is True, "v3 pass_green marker binding mismatch")
            require_sha256(step["executable_sha256"], "v3 pass_green executable digest")
            require_sha256(step["marker_digest"], "v3 pass_green marker digest")
            require(step["executable_sha256"] == G1_EXECUTABLE_SHA256_BY_VERSION[expected_version], "v3 pass_green executable digest differs from signed G1 baseline")
            require(step["marker_digest"] == step["executable_sha256"], "v3 pass_green marker digest mismatch")
    validate_receipt_v2(_receipt_v2_view_from_v3(document))


def validate_coverage_v3(document: Any, manifest: Mapping[str, Any] | None = None) -> None:
    require(type(document) is dict, "coverage is not an object")
    require(document.get("schema_id") == SCHEMA_ID_COVERAGE_V3 and document.get("v") == 3, "v3 coverage identity invalid")
    require(document.get("profile") == "g1-r", "v3 coverage profile invalid")
    require(document.get("coverage_digest") == domain_digest(COVERAGE_DOMAIN_V3, document, "coverage_digest"), "v3 coverage digest mismatch")
    validate_coverage_v2(_coverage_v2_view_from_v3(document), manifest)


def validate_receipt_coverage_consistency_v3(receipt: Mapping[str, Any], coverage: Mapping[str, Any]) -> None:
    require(receipt.get("profile") == coverage.get("profile") == "g1-r", "v3 receipt coverage profile mismatch")
    validate_receipt_coverage_consistency_v2(_receipt_v2_view_from_v3(receipt), _coverage_v2_view_from_v3(coverage))


def valid_receipt_v3() -> dict[str, Any]:
    from v29.migrations import G1_EXECUTABLE_SHA256_BY_VERSION

    document = valid_receipt_v2()
    for step in document["migrations"]["steps"]:
        digest = G1_EXECUTABLE_SHA256_BY_VERSION[step["version"]]
        step["executable_sha256"] = digest
        step["marker_digest"] = digest
    document["schema_id"] = SCHEMA_ID_RECEIPT_V3
    document["v"] = 3
    document["profile"] = "g1-r"
    document["command"] = list(G1R_COMMAND)
    document["receipt_digest"] = domain_digest(RECEIPT_DOMAIN_V3, document, "receipt_digest")
    return document


def valid_coverage_v3(run_id: str | None = None, vector_execution: dict[str, Any] | None = None) -> dict[str, Any]:
    document = valid_coverage_v2(run_id=run_id, vector_execution=vector_execution)
    document["schema_id"] = SCHEMA_ID_COVERAGE_V3
    document["v"] = 3
    document["profile"] = "g1-r"
    document["coverage_digest"] = domain_digest(COVERAGE_DOMAIN_V3, document, "coverage_digest")
    return document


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



def actual_executable_digests() -> dict[str, str]:
    result = {
        "v29/migrations.py#0005_runtime_projection": fixture_digest("step5-fragment"),
        SECTION10_SCHEMA_ARTIFACT_KEY: fixture_digest("section10-schema-text"),
    }
    for path in EXECUTABLE_FILE_DIGEST_PATHS:
        result[path] = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    return result


def valid_cleanup_proof_v2() -> dict[str, Any]:
    def entries(prefix: str) -> list[dict[str, Any]]:
        return [
            {
                "case": f"{prefix}-{index}",
                "proof": {"pg_ctl_returncode": 0, "postmaster_pid_absent": True, "root_removed": True, "destroyed": True},
            }
            for index in range(9)
        ]
    document = {"accept_entries": entries("accept"), "vector_entries": entries("vector")}
    document["scratch_destroyed"] = True
    document["proof_digest"] = domain_digest(CLEANUP_DOMAIN_V2, document, "proof_digest")
    return document


def valid_strict_acl_v2() -> dict[str, Any]:
    return {
        "strict_ok": True,
        "default_acl_observation_sha256": fixture_digest("default-acl-observation"),
        "global_function_rows_exact": 4,
        "table_probes_without_public": 4,
        "function_probes_without_public": 4,
        "probe_cleanup_expected": 8,
        "probe_cleanup_absent": 8,
        "fresh_session_probe_absent": 8,
        "object_grants_exact": 12,
        "object_grants_expected": 12,
    }


def valid_vector_execution_v2() -> dict[str, Any]:
    document = empty_vector_execution(status="executed")
    document["executed_vector_ids"] = list(CLOSED_VECTOR_IDS)
    for result in document["results"]:
        result["result"] = "pass"
        result["cases"] = {case: "pass" for case in result["cases"]}
        result["evidence"] = {"synthetic_contract_fixture": True}
    refresh_vector_execution(document)
    return document


def valid_receipt_v2() -> dict[str, Any]:
    document = valid_receipt()
    vector_execution = valid_vector_execution_v2()
    document["schema_id"] = SCHEMA_ID_RECEIPT_V2
    document["v"] = 2
    document["vectors"]["pass"] = 5
    document["vectors"]["fail"] = 0
    document["vectors"]["live"] = 5
    document["vector_execution"] = vector_execution
    document["cleanup_proof"] = valid_cleanup_proof_v2()
    document["strict_acl_evidence"] = valid_strict_acl_v2()
    document["artifact_digests"] = actual_executable_digests()
    document["notes"] = "Closed-vector evidence only; pass_green is not final G1 gate approval or owner signoff."
    document["receipt_digest"] = domain_digest(RECEIPT_DOMAIN_V2, document, "receipt_digest")
    return document


def valid_coverage_v2(run_id: str | None = None, vector_execution: dict[str, Any] | None = None) -> dict[str, Any]:
    vector_execution = vector_execution or valid_vector_execution_v2()
    document = valid_coverage("pass")
    results = {row["vector_id"]: row for row in vector_execution["results"]}
    for row in document["rows"]:
        vector_id = row["vector_id"]
        if vector_id in G1_IN_SCOPE:
            result = results[vector_id]
            row["vector_result"] = result["result"]
            row["vector_digest"] = result["vector_digest"]
            row["runner_identity"] = RUNNER_IDENTITY
            row["vector_result_digest"] = result["result_digest"]
        else:
            row["vector_result"] = "not_run"
            row["vector_digest"] = None
            row["runner_identity"] = None
            row["vector_result_digest"] = None
    document["schema_id"] = SCHEMA_ID_COVERAGE_V2
    document["v"] = 2
    document["run_id"] = run_id or "11111111-1111-4111-8111-111111111111"
    document["verdict"] = "closed_vectors_pass"
    document["vector_execution"] = "closed_set_executed"
    document["runner_execution"] = copy.deepcopy(vector_execution)
    document["artifact_digests"] = actual_executable_digests()
    document["freeze_baseline"] = {
        "freeze_index_path": FREEZE_INDEX_PATH,
        "freeze_index_sha256": FREEZE_INDEX_SHA256,
        "validator_sha256": VALIDATOR_SHA256,
        "validation_summary_sha256": VALIDATION_SUMMARY_SHA256,
        "inventory_match": True,
        "accepted_open_deviations": list(ACCEPTED_OPEN_DEVIATIONS),
    }
    document["cleanup_proof"] = valid_cleanup_proof_v2()
    document["strict_acl_evidence"] = valid_strict_acl_v2()
    document["coverage_digest"] = domain_digest(COVERAGE_DOMAIN_V2, document, "coverage_digest")
    return document


def mutate_receipt_v2(receipt: dict[str, Any], edit: Callable[[dict[str, Any]], None], refresh_execution: bool = True) -> dict[str, Any]:
    changed = copy.deepcopy(receipt)
    edit(changed)
    if refresh_execution:
        refresh_vector_execution(changed["vector_execution"])
    return redigest(changed, RECEIPT_DOMAIN_V2, "receipt_digest")


def mutate_coverage_v2(coverage: dict[str, Any], edit: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    changed = copy.deepcopy(coverage)
    edit(changed)
    return redigest(changed, COVERAGE_DOMAIN_V2, "coverage_digest")


def stale_artifact_digest_edit(path: str) -> Callable[[dict[str, Any]], None]:
    def edit(doc: dict[str, Any]) -> None:
        doc["artifact_digests"][path] = "0" * 64

    return edit


def check_positive_documents_v2() -> tuple[dict[str, Any], dict[str, Any]]:
    receipt = valid_receipt_v2()
    coverage = valid_coverage_v2(receipt["run_id"], receipt["vector_execution"])
    validate_receipt_v2(receipt)
    validate_coverage_v2(coverage)
    validate_receipt_coverage_consistency_v2(receipt, coverage)
    check(True, "synthetic valid v2 receipt and coverage accepted")
    return receipt, coverage


def check_positive_documents_v3() -> tuple[dict[str, Any], dict[str, Any]]:
    receipt = valid_receipt_v3()
    coverage = valid_coverage_v3(receipt["run_id"], receipt["vector_execution"])
    validate_receipt_v3(receipt)
    validate_coverage_v3(coverage)
    validate_receipt_coverage_consistency_v3(receipt, coverage)
    check(True, "synthetic valid v3 G1-R receipt and coverage accepted")
    expect_rejection("v3 receipt under v2 domain rejected", lambda: validate_receipt_v3(redigest(copy.deepcopy(receipt), RECEIPT_DOMAIN_V2, "receipt_digest")))
    expect_rejection("v3 coverage under v2 domain rejected", lambda: validate_coverage_v3(redigest(copy.deepcopy(coverage), COVERAGE_DOMAIN_V2, "coverage_digest")))
    expect_rejection("v3 wrong profile rejected", lambda: validate_receipt_v3(mutate(receipt, lambda doc: doc.__setitem__("profile", "g1"), "receipt_digest", RECEIPT_DOMAIN_V3)))
    expect_rejection("v3 pass_green ledger row mismatch rejected", lambda: validate_receipt_v3(mutate(receipt, lambda doc: doc["migrations"].__setitem__("ledger_rows", 4), "receipt_digest", RECEIPT_DOMAIN_V3)))
    expect_rejection("v3 pass_green marker digest mismatch rejected", lambda: validate_receipt_v3(mutate(receipt, lambda doc: doc["migrations"]["steps"][0].__setitem__("marker_digest", "0" * 64), "receipt_digest", RECEIPT_DOMAIN_V3)))

    def missing_step_digests(doc):
        doc["migrations"]["steps"][0].pop("marker_digest")
        doc["migrations"]["steps"][0].pop("executable_sha256")

    def forged_step_digests(doc):
        doc["migrations"]["steps"][0]["marker_digest"] = "0" * 64
        doc["migrations"]["steps"][0]["executable_sha256"] = "0" * 64

    expect_rejection("v3 pass_green missing step digests rejected", lambda: validate_receipt_v3(mutate(receipt, missing_step_digests, "receipt_digest", RECEIPT_DOMAIN_V3)))
    expect_rejection("v3 pass_green forged step digests rejected", lambda: validate_receipt_v3(mutate(receipt, forged_step_digests, "receipt_digest", RECEIPT_DOMAIN_V3)))
    expect_rejection("v2 schema in v3 validator rejected", lambda: validate_receipt_v3(valid_receipt_v2()))
    return receipt, coverage


def check_artifact_digest_file_binding_sync() -> None:
    from v29.migrations import _artifact_digests, _load_step_registry  # noqa: E402

    artifact_digests = _artifact_digests(_load_step_registry(profile="g1"))
    non_file_keys = {"v29/migrations.py#0005_runtime_projection", SECTION10_SCHEMA_ARTIFACT_KEY}
    file_paths = tuple(key for key in artifact_digests if key not in non_file_keys)
    check(file_paths == EXECUTABLE_FILE_DIGEST_PATHS, "migrations artifact digest file bindings exactly match contract validator")


def check_migration_registry_baseline() -> None:
    import v29.migrations as migrations  # noqa: E402

    registry = migrations._load_step_registry(profile="g1")
    check(tuple(sorted(registry.steps)) == (1, 2, 3, 4, 5), "frozen G1 registry profile remains exactly versions 1 through 5")
    check(
        {version: registry.steps[version].digest for version in registry.steps} == migrations.G1_EXECUTABLE_SHA256_BY_VERSION,
        "registry executable digests equal the signed G1 baseline",
    )
    check(
        {version: registry.steps[version].name for version in registry.steps}
        == {version: migrations.STEP_NAMES[version] for version in range(1, 6)},
        "registry executable names equal the catalog names",
    )
    check(registry.declarations[1].schema_filename == "schema_v1.sql", "version 1 declaration carries schema_v1 filename")
    check(registry.declarations[1].domain == "cordis" and registry.declarations[1].depends_on == (), "version 1 declaration carries domain and empty dependency data")
    check(registry.declarations[4].domain == "exec" and registry.declarations[4].depends_on == (3,), "version 4 declaration carries exec dependency data")
    check(registry.declarations[5].schema_filename is None and registry.declarations[5].registrar == "embedded:v29.migrations", "version 5 declaration explicitly records the embedded artifact")
    check(migrations.MIGRATION_CATALOG[6].step_name == "0006_wasm", "catalog keeps 0006 wasm reserved")
    check(migrations.MIGRATION_CATALOG[6].sparse and migrations.MIGRATION_CATALOG[6].deferred, "catalog keeps 0006 sparse deferred semantics")
    check(migrations.MIGRATION_CATALOG[7].step_name == "0007_cordis_kernel", "catalog recognizes future sparse Cordis kernel version")
    check(migrations.MIGRATION_CATALOG[7].depends_on == (1, 2, 3, 4, 5), "catalog version 7 depends on the G1 versions and not on deferred 0006")
    check(6 not in registry.steps and 7 not in registry.steps, "frozen G1 registry profile does not manufacture sparse future SQL")
    check(migrations._application_order(registry) == (1, 2, 3, 4, 5), "default topological application order remains 1 through 5")


def sparse_migration_declarations() -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    from v29.cordis.migrations import MigrationStep as CordisMigrationStep  # noqa: E402
    from v29.exec.migrations import MigrationStep as ExecMigrationStep  # noqa: E402

    cordis_steps = (
        CordisMigrationStep(
            version=7,
            step_name="0007_cordis_kernel",
            schema_filename="schema_v2.sql",
            domain="cordis",
            depends_on=(1, 2, 3, 4, 5),
        ),
        CordisMigrationStep(
            version=1,
            step_name="0001_cordis_base",
            schema_filename="schema_v1.sql",
            domain="cordis",
            depends_on=(),
        ),
        CordisMigrationStep(
            version=2,
            step_name="0002_cordis_lifecycle",
            schema_filename="schema_v1.sql",
            domain="cordis",
            depends_on=(1,),
        ),
    )
    exec_steps = (
        ExecMigrationStep(
            version=3,
            step_name="0003_exec_base",
            schema_filename="schema_v1.sql",
            domain="exec",
            depends_on=(2,),
        ),
        ExecMigrationStep(
            version=4,
            step_name="0004_exec_runtime",
            schema_filename="schema_v1.sql",
            domain="exec",
            depends_on=(3,),
        ),
    )
    return cordis_steps, exec_steps


SPARSE_V7_SCHEMA = """-- v29-migration-step: 0007_cordis_kernel
CREATE TABLE v29_cordis.sparse_kernel_probe (
  sparse_probe_id integer NOT NULL
);
-- v29-migration-step-end: 0007_cordis_kernel
"""


def write_fake_sparse_registrars(
    root: Path,
    cordis_steps: tuple[Any, ...] | None = None,
    exec_steps: tuple[Any, ...] | None = None,
    *,
    write_schema_v2: bool = True,
    runtime_steps: tuple[Any, ...] | None = None,
) -> dict[str, Any]:
    default_cordis_steps, default_exec_steps = sparse_migration_declarations()
    cordis_steps = default_cordis_steps if cordis_steps is None else cordis_steps
    exec_steps = default_exec_steps if exec_steps is None else exec_steps
    cordis_dir = root / "cordis"
    exec_dir = root / "exec"
    cordis_dir.mkdir()
    exec_dir.mkdir()
    (cordis_dir / "schema_v1.sql").write_bytes((ROOT / "v29/cordis/schema_v1.sql").read_bytes())
    (exec_dir / "schema_v1.sql").write_bytes((ROOT / "v29/exec/schema_v1.sql").read_bytes())
    if write_schema_v2:
        (cordis_dir / "schema_v2.sql").write_text(SPARSE_V7_SCHEMA, encoding="utf-8")
    (cordis_dir / "migrations.py").write_text("", encoding="utf-8")
    (exec_dir / "migrations.py").write_text("", encoding="utf-8")
    runtime_dir = root / "runtime"
    if runtime_steps is not None:
        runtime_dir.mkdir()
        (runtime_dir / "schema_v1.sql").write_bytes((ROOT / "v29/runtime/schema_v1.sql").read_bytes())
        (runtime_dir / "schema_v2_ready.sql").write_bytes((ROOT / "v29/runtime/schema_v2_ready.sql").read_bytes())
        (runtime_dir / "migrations.py").write_text("", encoding="utf-8")

    def module(module_name: str, path: Path, steps: tuple[Any, ...]):
        value = types.ModuleType(module_name)
        value.__file__ = str(path)
        value.MIGRATION_STEPS = steps
        return value

    modules = {
        "v29.cordis.migrations": module("v29.cordis.migrations", cordis_dir / "migrations.py", cordis_steps),
        "v29.exec.migrations": module("v29.exec.migrations", exec_dir / "migrations.py", exec_steps),
    }
    if runtime_steps is not None:
        modules["v29.runtime.migrations"] = module(
            "v29.runtime.migrations", runtime_dir / "migrations.py", runtime_steps
        )
    return modules


def check_sparse_migration_registry_policy() -> None:
    import v29.migrations as migrations  # noqa: E402

    class FakeSparseCursor:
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
            for version, step in connection.registry.steps.items():
                if sql == step.buffer:
                    connection.apply_objects(version)
                    self.one = None
                    self.many = []
                    return
            normalized = " ".join(sql.split())
            upper = normalized.upper()
            self.one = None
            self.many = []
            if upper.startswith("SELECT PG_ADVISORY_XACT_LOCK") or upper.startswith("SET LOCAL"):
                return
            if upper.startswith("SELECT TO_REGCLASS"):
                if not isinstance(params, tuple) or len(params) != 1:
                    raise AssertionError("to_regclass query parameters malformed")
                relation = str(params[0])
                present = connection.ledger_exists if relation == "v29_migrations.schema_migrations" else ("table", relation) in connection.objects
                self.one = (relation,) if present else (None,)
                return
            if upper.startswith("SELECT TO_REGPROCEDURE"):
                if not isinstance(params, tuple) or len(params) != 1:
                    raise AssertionError("to_regprocedure query parameters malformed")
                function = str(params[0])
                if function.endswith("(bytea)"):
                    function = function[:-len("(bytea)")]
                self.one = (function,) if ("function", function) in connection.objects else (None,)
                return
            if "FROM PG_NAMESPACE" in upper:
                if isinstance(params, tuple) and len(params) == 1:
                    schema = str(params[0])
                else:
                    match = re.search(r"(?i)nspname\s*=\s*'([^']+)'", sql)
                    if match is None:
                        raise AssertionError("namespace existence query shape unrecognized")
                    schema = match.group(1)
                self.one = (("schema", schema) in connection.objects,)
                return
            if "FROM PG_ROLES" in upper:
                if isinstance(params, tuple) and len(params) == 1:
                    role = str(params[0])
                else:
                    match = re.search(r"(?i)rolname\s*=\s*'([^']+)'", sql)
                    if match is None:
                        raise AssertionError("role existence query shape unrecognized")
                    role = match.group(1)
                self.one = (("role", role) in connection.objects,)
                return
            if upper.startswith("INSERT INTO V29_MIGRATIONS.SCHEMA_MIGRATIONS"):
                if not isinstance(params, tuple) or len(params) != 3:
                    raise AssertionError("marker insert parameters malformed")
                connection.rows.append((int(params[0]), str(params[1]), str(params[2])))
                return
            if upper.startswith("SELECT DIGEST FROM V29_MIGRATIONS.SCHEMA_MIGRATIONS WHERE VERSION"):
                version = int(params[0])
                row = next((row for row in connection.rows if row[0] == version), None)
                self.one = (row[2],) if row is not None else None
                return
            if upper.startswith("SELECT VERSION, NAME, DIGEST FROM V29_MIGRATIONS.SCHEMA_MIGRATIONS"):
                self.many = sorted(connection.rows)
                return
            raise AssertionError("unexpected SQL in fake sparse migration connection: " + normalized)

        def fetchone(self):
            return self.one

        def fetchall(self):
            return list(self.many)

    class FakeSparseConnection:
        def __init__(self, registry):
            self.registry = registry
            self.rows = []
            self.objects = set()
            self.ledger_exists = False
            self.rollback_calls = 0

        def __enter__(self):
            return self

        def __exit__(self, _exc_type, _exc, _traceback):
            return False

        def cursor(self):
            return FakeSparseCursor(self)

        def rollback(self):
            self.rollback_calls += 1

        def close(self):
            return None

        def apply_objects(self, version):
            objects = migrations._object_names(self.registry.steps[version])
            for schema in objects["schemas"]:
                self.objects.add(("schema", schema))
            for role in objects["roles"]:
                self.objects.add(("role", role))
            for table in objects["tables"]:
                self.objects.add(("table", table))
            for function in objects["functions"]:
                self.objects.add(("function", function))
            if ("table", "v29_migrations.schema_migrations") in self.objects:
                self.ledger_exists = True

    def marker_rows(registry, versions):
        return [(version, registry.steps[version].name, registry.steps[version].digest) for version in versions]

    def expect_config_rejection(label: str, token: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except migrations.MigrationConfigurationError as exc:
            check(token in str(exc), label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    def expect_apply_rejection(label: str, reason: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except migrations.MigrationApplyError as exc:
            check(exc.reason == reason, label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        registry = migrations._load_step_registry(registrar_modules=write_fake_sparse_registrars(root))
        check(tuple(sorted(registry.steps)) == (1, 2, 3, 4, 5, 7), "fake sparse registrar registers versions 1 through 5 plus 7")
        frozen_root = root / "frozen-g1"
        frozen_root.mkdir()
        frozen_registry = migrations._load_step_registry(
            registrar_modules=write_fake_sparse_registrars(frozen_root),
            profile="g1",
        )
        check(tuple(sorted(frozen_registry.steps)) == (1, 2, 3, 4, 5), "frozen G1 registry profile ignores sparse version 7")
        check(
            {version: step.digest for version, step in migrations._g1_registry_view(registry).steps.items()}
            == {version: step.digest for version, step in frozen_registry.steps.items()},
            "frozen registry view filters a live sparse registry to signed G1 step digests",
        )
        check(registry.declarations[7].schema_filename == "schema_v2.sql", "sparse version 7 declaration uses its own schema filename")
        check(registry.declarations[7].domain == "cordis" and registry.declarations[7].depends_on == (1, 2, 3, 4, 5), "sparse version 7 declaration carries domain and dependency data")
        check(migrations._application_order(registry) == (1, 2, 3, 4, 5, 7), "sparse application order is topological rather than registrar order")

        from dataclasses import replace

        deferred_v6_sql = "CREATE TABLE v29_cordis.deferred_wasm_probe (id integer);"
        deferred_v6 = migrations.ExecutableStep(
            6,
            "0006_wasm",
            deferred_v6_sql,
            hashlib.sha256(deferred_v6_sql.encode("utf-8")).hexdigest(),
            "in-memory#0006_wasm",
        )
        registry_with_deferred_v6 = replace(registry, steps={**registry.steps, 6: deferred_v6})
        check(
            migrations._application_order(registry_with_deferred_v6) == (1, 2, 3, 4, 5, 7),
            "deferred 0006 is not auto-applied and does not block sparse version 7",
        )

        connection = FakeSparseConnection(registry)
        applied = migrations._apply_registered_steps(connection, registry)
        check(applied == [1, 2, 3, 4, 5, 7], "fake sparse registry applies versions 1 through 5 plus 7")
        check([row[0] for row in sorted(connection.rows)] == [1, 2, 3, 4, 5, 7], "fake sparse ledger records exactly the applied sparse chain")
        validated_rows = migrations._validate_ledger(connection.cursor(), registry)
        check([row[0] for row in validated_rows] == [1, 2, 3, 4, 5, 7], "sparse ledger validation accepts a complete dependency-satisfied chain")

        base_cordis, base_exec = sparse_migration_declarations()
        step7 = base_cordis[0]
        step1 = base_cordis[1]
        variant_counter = [0]

        def next_variant_root() -> Path:
            variant_counter[0] += 1
            path = root / f"variant-{variant_counter[0]}"
            path.mkdir()
            return path

        def load_with(cordis_steps=None, *, write_schema_v2=True, profile="current", runtime_steps=None):
            return migrations._load_step_registry(
                registrar_modules=write_fake_sparse_registrars(
                    next_variant_root(),
                    base_cordis if cordis_steps is None else cordis_steps,
                    base_exec,
                    write_schema_v2=write_schema_v2,
                    runtime_steps=runtime_steps,
                ),
                profile=profile,
            )

        # Versions 13 through 33 are real steps; the probe uses a version no catalog names.
        expect_config_rejection(
            "unknown registrar version 37 rejected in current profile",
            "unknown version 37",
            lambda: load_with((step7._replace(version=37),) + base_cordis[1:]),
        )
        expect_config_rejection(
            "unknown registrar version 37 rejected in frozen G1 profile",
            "unknown version 37",
            lambda: load_with((step7._replace(version=37),) + base_cordis[1:], profile="g1"),
        )
        expect_config_rejection(
            "unknown sparse step name rejected",
            "step name mismatch",
            lambda: load_with((step7._replace(step_name="0007_wrong_name"),) + base_cordis[1:]),
        )
        expect_config_rejection(
            "unknown sparse schema filename rejected",
            "unknown schema file",
            lambda: load_with((step7._replace(schema_filename="schema_v3.sql"),) + base_cordis[1:]),
        )
        expect_config_rejection(
            "schema filename path escape rejected",
            "escapes or normalizes",
            lambda: load_with((step7._replace(schema_filename="../schema_v2.sql"),) + base_cordis[1:]),
        )
        expect_config_rejection(
            "duplicate registrar version rejected",
            "repeats migration version",
            lambda: load_with(base_cordis + (step1,)),
        )
        expect_config_rejection(
            "sparse dependency declaration missing version 5 rejected",
            "dependency declaration mismatch",
            lambda: load_with((step7._replace(depends_on=(1, 2, 3, 4)),) + base_cordis[1:]),
        )
        expect_config_rejection(
            "required migration declaration missing rejected",
            "missing declarations",
            lambda: load_with((base_cordis[0], base_cordis[1])),
        )
        expect_config_rejection(
            "missing sparse schema file rejected",
            "missing executable SQL path",
            lambda: load_with(write_schema_v2=False),
        )

        symlink_root = next_variant_root()
        symlink_modules = write_fake_sparse_registrars(symlink_root)
        schema_v2 = symlink_root / "cordis" / "schema_v2.sql"
        schema_v2.unlink()
        schema_v2.symlink_to(symlink_root / "cordis" / "schema_v1.sql")
        expect_config_rejection(
            "symlinked sparse schema file rejected",
            "symlink executable SQL path refused",
            lambda: migrations._load_step_registry(registrar_modules=symlink_modules),
        )

        unknown_version = max(migrations.MIGRATION_CATALOG) + 1
        check(unknown_version == 37, "unknown version is max(catalog)+1 == 37")

        unknown_probe = FakeSparseConnection(registry)
        unknown_probe.ledger_exists = True
        unknown_probe.rows = [(37, "0037_unknown", "0" * 64)]
        expect_apply_rejection(
            "ledger version 27 remains unknown and rejected",
            "unknown_higher_version",
            lambda: migrations._validate_ledger(unknown_probe.cursor(), registry),
        )

        duplicate_probe = FakeSparseConnection(registry)
        duplicate_probe.ledger_exists = True
        valid_rows = marker_rows(registry, (1, 2, 3, 4, 5, 7))
        duplicate_probe.rows = valid_rows + [valid_rows[-1]]
        expect_apply_rejection(
            "duplicate ledger version rejected",
            "partial_marker",
            lambda: migrations._validate_ledger(duplicate_probe.cursor(), registry),
        )

        dependency_probe = FakeSparseConnection(registry)
        dependency_probe.ledger_exists = True
        dependency_probe.rows = marker_rows(registry, (7,))
        expect_apply_rejection(
            "sparse ledger marker without dependency markers rejected",
            "missing_dependency",
            lambda: migrations._validate_ledger(dependency_probe.cursor(), registry),
        )

        object_missing_probe = FakeSparseConnection(registry)
        object_missing_probe.ledger_exists = True
        object_missing_probe.rows = marker_rows(registry, (1,))
        expect_apply_rejection(
            "ledger marker without objects rejected",
            "object_missing",
            lambda: migrations._validate_ledger(object_missing_probe.cursor(), registry),
        )

        object_without_marker_probe = FakeSparseConnection(registry)
        object_without_marker_probe.apply_objects(1)
        object_without_marker_probe.rows = []
        expect_apply_rejection(
            "objects without ledger marker rejected",
            "object_without_marker",
            lambda: migrations._validate_ledger(object_without_marker_probe.cursor(), registry),
        )


def check_g4r_successor_ready_policy() -> None:
    from dataclasses import replace

    import v29.migrations as migrations  # noqa: E402
    from v29.runtime.migrations import MigrationStep as RuntimeMigrationStep  # noqa: E402

    required = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13)
    check(migrations.G4R_REQUIRED_VERSIONS == required, "G4R required versions are the complete G4V2 chain plus 13")
    check(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g4r"] == required, "g4r registry profile required versions exact")
    check(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g4r"] == frozenset(required), "g4r registry profile allowed versions exact")
    check(6 not in required, "g4r keeps the version 6 reserved hole unregistered")
    check(migrations.MIGRATION_CATALOG[13].step_name == "0013_runtime_successor_ready", "catalog knows version 13 step name")
    check(migrations.MIGRATION_CATALOG[13].domain == "runtime", "catalog version 13 belongs to runtime")
    check(migrations.MIGRATION_CATALOG[13].depends_on == (9, 11, 12), "catalog version 13 depends on 9, 11 and 12")
    check(migrations.MIGRATION_CATALOG[13].schema_filenames == ("schema_v2_ready.sql",), "catalog version 13 schema file exact")
    check(migrations.MIGRATION_CATALOG[13].g1_required is False, "version 13 does not become a G1 requirement")
    check(13 not in migrations.G1_REQUIRED_VERSIONS, "G1 required versions remain exactly 1 through 5")

    g4r = migrations._load_step_registry(profile="g4r")
    check(tuple(sorted(g4r.steps)) == required, "g4r profile registers the complete G4V2 chain plus 13")
    check(migrations._application_order(g4r) == required, "g4r application order is the required version sequence")
    g4v2 = migrations._load_step_registry(profile="g4v2")
    check(tuple(sorted(g4v2.steps)) == migrations.G4V2_REQUIRED_VERSIONS, "g4v2 profile keeps its frozen version set")
    check(13 not in g4v2.steps, "legal version 13 is filtered out of the g4v2 profile")
    g4 = migrations._load_step_registry(profile="g4")
    check(13 not in g4.steps and 12 not in g4.steps, "legal version 13 is filtered out of the g4 profile")
    current = migrations._load_step_registry()
    if 26 in current.steps:
        check(
            13 in current.steps
            and 14 in current.steps
            and 15 in current.steps
            and 16 in current.steps
            and 17 in current.steps
            and 18 in current.steps
            and 19 in current.steps
            and 20 in current.steps
            and 21 in current.steps
            and 22 in current.steps
            and 23 in current.steps
            and 24 in current.steps
            and 25 in current.steps
            and tuple(sorted(current.steps))
            == tuple(sorted(set(migrations.G7_REQUIRED_VERSIONS) | {29, 30, 31, 32, 33, 34, 35, 36}))
            and current.declarations[14].domain == "wasm"
            and current.declarations[15].domain == "wasm"
            and current.declarations[15].depends_on == (14,)
            and current.declarations[17].domain == "cordis"
            and current.declarations[17].depends_on == (7, 9, 13)
            and current.declarations[18].domain == "cordis"
            and current.declarations[18].depends_on == (7, 12, 13, 16, 17)
            and current.declarations[19].domain == "cordis"
            and current.declarations[19].depends_on == (7, 13, 18)
            and current.declarations[20].domain == "cordis"
            and current.declarations[20].depends_on == (7, 13, 19)
            and current.declarations[25].domain == "wasm"
            and current.declarations[25].depends_on == (14,)
            and current.declarations[26].domain == "wasm"
            and current.declarations[26].depends_on == (15, 22, 23, 24, 25),
            "current profile discovers version 13 through the G7 host import step 26 plus the G8-S additions",
        )
    elif 19 in current.steps:
        check(
            13 in current.steps
            and 14 in current.steps
            and 15 in current.steps
            and 16 in current.steps
            and 17 in current.steps
            and 18 in current.steps
            and 19 in current.steps
            and 20 in current.steps
            and tuple(sorted(current.steps)) == migrations.G5H_REQUIRED_VERSIONS
            and current.declarations[14].domain == "wasm"
            and current.declarations[15].domain == "wasm"
            and current.declarations[15].depends_on == (14,)
            and current.declarations[17].domain == "cordis"
            and current.declarations[17].depends_on == (7, 9, 13)
            and current.declarations[18].domain == "cordis"
            and current.declarations[18].depends_on == (7, 12, 13, 16, 17)
            and current.declarations[19].domain == "cordis"
            and current.declarations[19].depends_on == (7, 13, 18)
            and current.declarations[20].domain == "cordis"
            and current.declarations[20].depends_on == (7, 13, 19),
            "current profile discovers version 13, wasm admission 14, executor 15, association 16, streams 17, harness 18, episode snapshots 19, and cleanup debt 20",
        )
    elif 18 in current.steps:
        check(
            13 in current.steps
            and 14 in current.steps
            and 15 in current.steps
            and 16 in current.steps
            and 17 in current.steps
            and tuple(sorted(current.steps)) == migrations.G5H_REQUIRED_VERSIONS
            and current.declarations[14].domain == "wasm"
            and current.declarations[15].domain == "wasm"
            and current.declarations[15].depends_on == (14,)
            and current.declarations[17].domain == "cordis"
            and current.declarations[17].depends_on == (7, 9, 13)
            and current.declarations[18].domain == "cordis"
            and current.declarations[18].depends_on == (7, 12, 13, 16, 17),
            "current profile discovers version 13, wasm admission 14, executor 15, association 16, streams 17, and harness 18",
        )
    elif 17 in current.steps:
        check(
            13 in current.steps
            and 14 in current.steps
            and 15 in current.steps
            and 16 in current.steps
            and tuple(sorted(current.steps)) == migrations.G8S_REQUIRED_VERSIONS
            and current.declarations[14].domain == "wasm"
            and current.declarations[15].domain == "wasm"
            and current.declarations[15].depends_on == (14,)
            and current.declarations[17].domain == "cordis"
            and current.declarations[17].depends_on == (7, 9, 13),
            "current profile discovers version 13, wasm admission 14, executor 15, association 16, and streams 17",
        )
    elif 14 in current.steps:
        check(
            13 in current.steps
            and 15 in current.steps
            and tuple(sorted(current.steps)) == migrations.G5_REQUIRED_VERSIONS
            and current.declarations[14].domain == "wasm"
            and current.declarations[15].domain == "wasm"
            and current.declarations[15].depends_on == (14,),
            "current profile discovers version 13, wasm admission 14, and executor 15",
        )
    else:
        check(
            13 in current.steps and tuple(sorted(current.steps)) == required,
            "current profile discovers version 13 through the real registrar",
        )
    import contextlib
    import io

    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        accept_code = migrations.accept("g4r")
    check(accept_code == 2 and "usage:" in stderr_buffer.getvalue(), "g4r is not an accept profile")

    migrations._check_profile_registration("g4r", set(required))
    check(True, "g4r profile registration accepts the complete required chain")
    for missing_version in (9, 11, 12, 13):
        try:
            migrations._check_profile_registration("g4r", set(required) - {missing_version})
        except migrations.MigrationConfigurationError as exc:
            check(str(missing_version) in str(exc), f"g4r profile rejects missing version {missing_version}")
        else:
            raise AssertionError(f"g4r profile accepted a chain missing version {missing_version}")
    try:
        migrations._check_profile_registration("g4r", set(required) | {6})
    except migrations.MigrationConfigurationError as exc:
        check("reserved-hole" in str(exc), "g4r profile rejects inserting reserved hole version 6")
    else:
        raise AssertionError("g4r profile accepted reserved-hole version 6")

    step13 = g4r.steps[13]
    migrations._validate_g4r_guarded_step(step13)
    check(True, "real step 13 passes the G4R guarded validator")
    manifest = migrations._load_g4r_guarded_ready_manifest()
    check(manifest["step_sha256"] == migrations.G4R_GUARDED_STEP_SHA256, "G4R manifest pin equals the fixed guard constant")
    check(manifest["step_sha256"] == migrations._sha256_text(step13.buffer), "G4R manifest pin covers the real step buffer")
    check(manifest["step_sha256"] == step13.digest, "G4R step digest equals the fixed manifest pin")
    check(len(manifest["functions"]) == 3, "G4R manifest declares exactly three functions")
    check(migrations._declared_stub_names().isdisjoint(migrations.G4R_REPLACEMENT_FUNCTIONS), "step 13 replacements are not added to global stub names")
    excluded = migrations._g4r_excluded_object_functions(13)
    check(excluded == migrations.G4R_REPLACEMENT_FUNCTIONS, "unmarked step 13 excludes only its two step-9 replacements")
    unmarked_objects = migrations._object_names(step13, migrations._declared_stub_names() | excluded)
    check(
        unmarked_objects["functions"] == ("v29_cordis.g4_report_execution_debt",),
        "unmarked step 13 still probes the new execution-debt writer",
    )

    def expect_apply_rejection(label: str, reason: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except migrations.MigrationApplyError as exc:
            check(exc.reason == reason, label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    def expect_guard_rejection(label: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except migrations.MigrationApplyError as exc:
            check(exc.reason == "guard_artifact_invalid", label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    def expect_config_rejection(label: str, token: str, fn: Callable[[], object]) -> None:
        try:
            fn()
        except migrations.MigrationConfigurationError as exc:
            check(token in str(exc), label)
            return
        except Exception as exc:
            raise AssertionError(label + " raised unexpected " + type(exc).__name__) from exc
        raise AssertionError(label + " was not rejected")

    changed_digest = replace(step13, digest="0" * 64)
    expect_guard_rejection("guarded G4R step digest mismatch rejected", lambda: migrations._validate_g4r_guarded_step(changed_digest))
    tampered_buffer = step13.buffer.replace("'delivery',", "", 1)
    expect_guard_rejection(
        "guarded G4R step with changed bytes rejected",
        lambda: migrations._validate_g4r_guarded_step(
            replace(step13, buffer=tampered_buffer, digest=hashlib.sha256(tampered_buffer.encode("utf-8")).hexdigest())
        ),
    )
    extra_function_buffer = step13.buffer + "CREATE FUNCTION v29_cordis.g4_extra_probe() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$;\n"
    check(extra_function_buffer != step13.buffer, "extra function fixture mutates the step buffer")
    expect_guard_rejection(
        "guarded G4R step with an extra function rejected",
        lambda: migrations._validate_g4r_guarded_step(
            replace(step13, buffer=extra_function_buffer, digest=hashlib.sha256(extra_function_buffer.encode("utf-8")).hexdigest())
        ),
    )
    extra_grant_buffer = step13.buffer.replace(
        "GRANT EXECUTE ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) TO v29_operator;",
        "GRANT EXECUTE ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) TO v29_operator;\n"
        "GRANT EXECUTE ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) TO v29_runtime;",
        1,
    )
    expect_guard_rejection(
        "guarded G4R step with an extra grant rejected",
        lambda: migrations._validate_g4r_guarded_step(
            replace(step13, buffer=extra_grant_buffer, digest=hashlib.sha256(extra_grant_buffer.encode("utf-8")).hexdigest())
        ),
    )
    statements = [migrations._normalize_sql(item) for item in migrations._split_sql_statements(step13.buffer)]
    statements = [item for item in statements if item]
    expect_guard_rejection(
        "guarded G4R statement sequence rejects an extra function statement",
        lambda: migrations._g4r_validate_statement_sequence(
            manifest,
            statements[:5] + ["CREATE FUNCTION v29_cordis.g4_extra_probe() RETURNS integer LANGUAGE sql AS $$ SELECT 1 $$"] + statements[5:],
        ),
    )
    expect_guard_rejection(
        "guarded G4R statement sequence rejects an extra grant statement",
        lambda: migrations._g4r_validate_statement_sequence(
            manifest, statements + ["GRANT EXECUTE ON FUNCTION v29_cordis.g4_report_execution_debt(uuid, uuid, text, text) TO v29_runtime"]
        ),
    )
    stripped_buffer = "GRANT EXECUTE ON FUNCTION v29_cordis.barrier_stage(uuid, text) TO v29_runtime;"
    stripped_step = migrations.ExecutableStep(
        13,
        "0013_runtime_successor_ready",
        stripped_buffer,
        hashlib.sha256(stripped_buffer.encode("utf-8")).hexdigest(),
        "in-memory#0013_runtime_successor_ready",
    )
    expect_guard_rejection("function-stripped step 13 still hits the unconditional guard", lambda: migrations._validate_g4r_guarded_step(stripped_step))

    root = Path(tempfile.mkdtemp(prefix="g4r-fake-"))
    base_cordis, base_exec = sparse_migration_declarations()
    step9_decl = RuntimeMigrationStep(9, "0009_runtime_agent_run", "schema_v1.sql", "runtime", (5, 7, 8))
    step13_decl = RuntimeMigrationStep(13, "0013_runtime_successor_ready", "schema_v2_ready.sql", "runtime", (9, 11, 12))
    variant_counter = [0]

    def next_root() -> Path:
        variant_counter[0] += 1
        path = root / f"variant-{variant_counter[0]}"
        path.mkdir()
        return path

    def load_runtime(runtime_steps, profile="current"):
        return migrations._load_step_registry(
            registrar_modules=write_fake_sparse_registrars(
                next_root(), base_cordis, base_exec, runtime_steps=runtime_steps
            ),
            profile=profile,
        )

    expect_config_rejection(
        "version 13 wrong domain rejected",
        "domain mismatch",
        lambda: load_runtime((step9_decl, step13_decl._replace(domain="cordis"))),
    )
    expect_config_rejection(
        "version 13 wrong schema filename rejected",
        "unknown schema file",
        lambda: load_runtime((step9_decl, step13_decl._replace(schema_filename="schema_v1.sql"))),
    )
    expect_config_rejection(
        "version 13 wrong step name rejected",
        "step name mismatch",
        lambda: load_runtime((step9_decl, step13_decl._replace(step_name="0013_wrong_name"))),
    )
    expect_config_rejection(
        "version 13 wrong dependency declaration rejected",
        "dependency declaration mismatch",
        lambda: load_runtime((step9_decl, step13_decl._replace(depends_on=(9, 11)))),
    )
    expect_config_rejection(
        "duplicate version 13 declaration rejected",
        "repeats migration version",
        lambda: load_runtime((step9_decl, step13_decl, step13_decl)),
    )
    expect_config_rejection(
        "version 13 declared without its 9/11/12 dependencies rejected",
        "depends on missing versions",
        lambda: load_runtime((step13_decl,)),
    )
    expect_config_rejection(
        "g4r profile registry missing version 9 rejected",
        "missing declarations for required migration versions",
        lambda: load_runtime((step13_decl,), profile="g4r"),
    )

    g4r_specs = migrations._g4r_step_function_specs(
        step13.buffer, manifest
    )
    writer_spec = g4r_specs["v29_cordis.g4_report_execution_debt"]
    good_catalog = {
        "owner": writer_spec["owner"],
        "security_definer": writer_spec["security_definer"],
        "provolatile": writer_spec["volatility"],
        "proconfig": ["search_path=pg_catalog, v29_cordis, pg_temp"],
        "identity_arguments": writer_spec["identity_arguments"],
        "returns": writer_spec["returns"],
        "prosrc": writer_spec["prosrc"],
        "acl": [
            ("v29_cordis_executor", "EXECUTE", False, "v29_cordis_executor"),
            ("v29_operator", "EXECUTE", False, "v29_cordis_executor"),
        ],
    }
    check(migrations._g4r_function_matches_catalog(good_catalog, writer_spec), "writer catalog row matching the guarded step is accepted")
    drift_cases = (
        ("wrong owner", {**good_catalog, "owner": "v29_runtime"}),
        ("wrong security mode", {**good_catalog, "security_definer": False}),
        ("wrong volatility", {**good_catalog, "provolatile": "s"}),
        ("wrong search_path", {**good_catalog, "proconfig": ["search_path=v29_cordis, pg_catalog"]}),
        ("wrong body", {**good_catalog, "prosrc": writer_spec["prosrc"].replace("v29_operator", "v29_runtime")}),
        ("public execute", {**good_catalog, "acl": good_catalog["acl"] + [("PUBLIC", "EXECUTE", False, "v29_cordis_executor")]}),
        ("extra grantee", {**good_catalog, "acl": good_catalog["acl"] + [("v29_runtime", "EXECUTE", False, "v29_cordis_executor")]}),
        ("missing grantee", {**good_catalog, "acl": good_catalog["acl"][:1]}),
        ("grant option", {**good_catalog, "acl": [("v29_operator", "EXECUTE", True, "v29_cordis_executor")]}),
    )
    for drift_label, drift_catalog in drift_cases:
        check(
            not migrations._g4r_function_matches_catalog(drift_catalog, writer_spec),
            f"marked step 13 re-verification rejects {drift_label}",
        )

    old_profile_registry = migrations._load_step_registry(profile="g4v2")
    ledger_rows = [
        (version, old_profile_registry.steps[version].name, old_profile_registry.steps[version].digest)
        for version in migrations.G4V2_REQUIRED_VERSIONS
    ] + [(13, "0013_runtime_successor_ready", step13.digest)]

    class _LedgerOnlyCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, sql, params=None):
            self._sql = " ".join(sql.split()).upper()

        def fetchone(self):
            if self._sql.startswith("SELECT TO_REGCLASS"):
                return ("v29_migrations.schema_migrations",)
            return None

        def fetchall(self):
            if self._sql.startswith("SELECT VERSION, NAME, DIGEST"):
                return sorted(ledger_rows)
            return []

    expect_apply_rejection(
        "ledger containing legal version 13 on the old g4v2 chain reports missing_registrar",
        "missing_registrar",
        lambda: migrations._validate_ledger(_LedgerOnlyCursor(), old_profile_registry),
    )

    original_manifest_path = migrations.G4R_GUARDED_READY_MANIFEST_PATH
    duplicate_manifest = root / "duplicate_manifest.json"
    raw_manifest = original_manifest_path.read_text(encoding="utf-8")
    duplicate_manifest.write_text(raw_manifest.replace('"version": 13,', '"version": 13, "version": 13,', 1), encoding="utf-8")
    try:
        migrations.G4R_GUARDED_READY_MANIFEST_PATH = duplicate_manifest
        expect_config_rejection(
            "G4R manifest duplicate JSON key rejected",
            "repeats a JSON key",
            lambda: migrations._load_g4r_guarded_ready_manifest(),
        )
    finally:
        migrations.G4R_GUARDED_READY_MANIFEST_PATH = original_manifest_path


def check_versioned_stub_policy() -> None:
    from dataclasses import replace

    import v29.migrations as migrations  # noqa: E402

    registry = migrations._load_step_registry(profile="g1")
    policy = migrations.G1_FAIL_CLOSED_STUB_POLICY
    check(policy.versions == (1, 2, 3, 4), "G1 stub policy is explicitly versioned to steps 1 through 4")
    items = []
    for version, bound_names in policy.function_bindings:
        statements = migrations._split_sql_statements(registry.steps[version].buffer)
        functions = [statement for statement in statements if migrations._normalize_sql(statement).upper().startswith("CREATE FUNCTION ")]
        check(len(functions) == len(bound_names), "stub policy function count matches its version binding")
        for statement in functions:
            name = migrations._function_name(statement)
            tag, body = migrations._function_body(statement)
            expected_body = (
                "\nBEGIN\n"
                f"  RAISE EXCEPTION '{policy.exception_prefix}: %', '{name}'\n"
                f"    USING ERRCODE = '{policy.error_code}';\n"
                "END;\n"
            )
            check(tag == policy.dollar_quote_tag, "legacy stub dollar quote unchanged")
            check(body == expected_body, "legacy stub body bytes unchanged for " + name)
            items.append((name, tag, body))
    check(len(items) == 34 and len({item[0] for item in items}) == 34, "exactly 34 unique legacy stub bodies pinned")
    material = "".join(name + "\0" + tag + "\0" + body + "\0" for name, tag, body in sorted(items))
    check(hashlib.sha256(material.encode("utf-8")).hexdigest() == G1_STUB_BODY_PIN_SHA256, "aggregate legacy stub body pin unchanged")

    future_body = "CREATE FUNCTION v29_cordis.sparse_future_implemented(bytea) RETURNS bytea LANGUAGE sql AS $future$ SELECT input; $future$"
    future_step = migrations.ExecutableStep(
        7,
        "0007_cordis_kernel",
        future_body,
        hashlib.sha256(future_body.encode("utf-8")).hexdigest(),
        "in-memory#0007_cordis_kernel",
    )
    future_registry = replace(registry, steps={**registry.steps, 7: future_step})
    stats: dict[str, int] = {}
    migrations._check_stub_shape(future_registry, stats)
    check(stats["stub_functions"] == 34 and stats["stub_dollar_quote_policy"] == 34, "future sparse step is not constrained by the legacy 34-stub policy")


def check_receipt_rejections_v2(receipt: dict[str, Any]) -> None:
    expect_rejection("v2 wrong runner identity rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, lambda doc: doc["vector_execution"].__setitem__("runner_identity", "stale-runner"))))
    expect_rejection("v2 stale runner digest rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, lambda doc: doc["vector_execution"].__setitem__("runner_sha256", "0" * 64))))

    def duplicate_result(doc):
        doc["vector_execution"]["results"][1] = copy.deepcopy(doc["vector_execution"]["results"][0])
    expect_rejection("v2 duplicate vector result rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, duplicate_result)))

    def nonclosed_pass(doc):
        row = doc["vector_execution"]["results"][0]
        row["vector_id"] = "RR-003"
    expect_rejection("v2 pass for non-closed vector rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, nonclosed_pass)))

    def receipt_stale_artifact_check(path: str) -> Callable[[], None]:
        return lambda: validate_receipt_v2(mutate_receipt_v2(receipt, stale_artifact_digest_edit(path)))

    for artifact_path in EXECUTABLE_FILE_DIGEST_PATHS:
        expect_rejection(
            "v2 receipt stale artifact digest rejected " + artifact_path,
            receipt_stale_artifact_check(artifact_path),
        )
    wrong_digest = copy.deepcopy(receipt)
    wrong_digest["receipt_digest"] = "0" * 64
    expect_rejection("v2 receipt digest mismatch rejected", lambda: validate_receipt_v2(wrong_digest))
    coverage_domain = mutate_receipt_v2(receipt, lambda doc: None, False)
    coverage_domain["receipt_digest"] = domain_digest(COVERAGE_DOMAIN_V2, coverage_domain, "receipt_digest")
    expect_rejection("v2 receipt digest under coverage domain rejected", lambda: validate_receipt_v2(coverage_domain))
    expect_rejection("v2 altered ES golden binding rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, lambda doc: doc["vector_execution"]["es_canon_golden"].__setitem__("golden_sha256", "0" * 64))))
    expect_rejection("v2 cleanup proof missing rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, lambda doc: doc["cleanup_proof"].__setitem__("vector_entries", []), False)))

    def empty_cleanup_proof(doc):
        proof = doc["cleanup_proof"]
        proof["accept_entries"] = []
        proof["vector_entries"] = []
        proof["scratch_destroyed"] = True
        proof["proof_digest"] = domain_digest(CLEANUP_DOMAIN_V2, proof, "proof_digest")
    expect_rejection("v2 vacuous empty cleanup proof rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, empty_cleanup_proof, False)))
    expect_rejection("v2 strict ACL evidence weakened rejected", lambda: validate_receipt_v2(mutate_receipt_v2(receipt, lambda doc: doc["strict_acl_evidence"].__setitem__("strict_ok", False), False)))
    expect_rejection("v1 schema in v2 validator rejected", lambda: validate_receipt_v2(valid_receipt()))
    forged = mutate_receipt_v2(receipt, lambda doc: (doc["vectors"].__setitem__("pass", 5), doc["vector_execution"]["results"][0]["cases"].__setitem__(next(iter(doc["vector_execution"]["results"][0]["cases"])), "fail")))
    expect_rejection("v2 forged pass with failing case rejected", lambda: validate_receipt_v2(forged))


def check_coverage_rejections_v2(coverage: dict[str, Any]) -> None:
    expect_rejection("v2 missing coverage row rejected", lambda: validate_coverage_v2(mutate_coverage_v2(coverage, lambda doc: doc["rows"].pop())))
    expect_rejection("v2 duplicate coverage row rejected", lambda: validate_coverage_v2(mutate_coverage_v2(coverage, lambda doc: doc["rows"].__setitem__(-1, copy.deepcopy(doc["rows"][0])))))
    expect_rejection("v2 non-closed coverage pass rejected", lambda: validate_coverage_v2(mutate_coverage_v2(coverage, lambda doc: next(row for row in doc["rows"] if row["vector_id"] == "RR-003").__setitem__("vector_result", "pass"))))
    expect_rejection("v2 closed-vector result weakened rejected", lambda: validate_coverage_v2(mutate_coverage_v2(coverage, lambda doc: next(row for row in doc["rows"] if row["vector_id"] == "AM-MIG-001").__setitem__("vector_result", "not_run"))))

    def coverage_stale_artifact_check(path: str) -> Callable[[], None]:
        return lambda: validate_coverage_v2(mutate_coverage_v2(coverage, stale_artifact_digest_edit(path)))

    for artifact_path in EXECUTABLE_FILE_DIGEST_PATHS:
        expect_rejection(
            "v2 coverage stale artifact digest rejected " + artifact_path,
            coverage_stale_artifact_check(artifact_path),
        )
    wrong_digest = copy.deepcopy(coverage)
    wrong_digest["coverage_digest"] = "0" * 64
    expect_rejection("v2 coverage digest mismatch rejected", lambda: validate_coverage_v2(wrong_digest))
    expect_rejection("v1 coverage schema in v2 validator rejected", lambda: validate_coverage_v2(valid_coverage()))


def check_cross_rejections_v2(receipt: dict[str, Any], coverage: dict[str, Any]) -> None:
    mismatched = copy.deepcopy(coverage)
    mismatched["runner_execution"]["runner_sha256"] = "0" * 64
    refresh_vector_execution(mismatched["runner_execution"])
    redigest(mismatched, COVERAGE_DOMAIN_V2, "coverage_digest")
    expect_rejection("v2 receipt coverage runner binding mismatch rejected", lambda: validate_receipt_coverage_consistency_v2(receipt, mismatched))
    mismatched_rows = copy.deepcopy(receipt)
    mismatched_rows["vectors"]["pass"] = 4
    redigest(mismatched_rows, RECEIPT_DOMAIN_V2, "receipt_digest")
    expect_rejection("v2 forged receipt count rejected by receipt validator", lambda: validate_receipt_v2(mismatched_rows))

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
    for wrong_num in (180003, 180005, 190000):
        expect_rejection(
            "server_version_num other than exactly 180004 rejected",
            lambda wrong_num=wrong_num: validate_receipt(mutate(
                receipt,
                lambda doc: doc["postgres"].__setitem__("server_version_num", wrong_num),
                "receipt_digest",
                RECEIPT_DOMAIN,
            )),
        )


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
            normalized = " ".join(sql.split())
            if normalized.startswith("SELECT rolname, oid FROM pg_roles WHERE rolname = ANY"):
                if not isinstance(params, tuple) or len(params) != 1 or not isinstance(params[0], list):
                    raise AssertionError("default ACL role inventory query parameters malformed")
                self.one = None
                self.many = [(role, connection.role_oids[role]) for role in sorted(connection.role_oids) if role in params[0]]
                return
            if "FROM pg_default_acl d" in normalized:
                if params is not None:
                    raise AssertionError("default ACL catalog query unexpectedly parameterized")
                self.one = None
                self.many = list(connection.default_acl_rows)
                return
            if normalized.startswith("SELECT EXISTS"):
                if not isinstance(params, tuple) or len(params) != 2:
                    raise AssertionError("probe existence query parameters malformed")
                schema, probe_name = params
                if "FROM pg_class c" in normalized:
                    object_type = "table"
                elif "FROM pg_proc p" in normalized:
                    object_type = "function"
                else:
                    raise AssertionError("probe existence query object type unrecognized")
                key = (schema, object_type, probe_name)
                self.one = (key in connection.preexisting_probe_objects or key in connection.created_probe_objects,)
                return
            if normalized.startswith("SELECT oid FROM pg_roles WHERE rolname ="):
                if not isinstance(params, tuple) or len(params) != 1:
                    raise AssertionError("role lookup parameters malformed")
                role = params[0]
                connection.pending_role = role
                self.one = (connection.role_oids[role],) if role in connection.role_oids else None
                return
            if sql.startswith("SET ROLE "):
                if connection.pending_role is None or sql != 'SET ROLE "' + connection.pending_role + '"':
                    raise AssertionError("SET ROLE does not match the probed role")
                connection.current_role = connection.pending_role
                return
            if sql.startswith("CREATE TABLE ") or sql.startswith("CREATE FUNCTION "):
                if connection.current_role is None:
                    raise AssertionError("probe creation occurred before SET ROLE")
                object_type = "table" if sql.startswith("CREATE TABLE ") else "function"
                schema = expected_pairs[connection.current_role]
                probe_name = "v29_g1_acl_probe_table" if object_type == "table" else "v29_g1_acl_probe_function"
                if f'"{schema}"."{probe_name}"' not in sql:
                    raise AssertionError("probe creation SQL does not use the contracted schema/name")
                key = (schema, object_type, probe_name)
                if key in connection.preexisting_probe_objects or key in connection.created_probe_objects:
                    raise AssertionError("probe creation reused an existing object")
                connection.created_probe_objects.add(key)
                connection.current_object_type = object_type
                return
            if "aclexplode" in normalized and ("FROM pg_class c" in normalized or "FROM pg_proc p" in normalized):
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
                connection.pending_role = None
                connection.current_object_type = None
                return
            raise AssertionError("unexpected SQL in fake ACL validation: " + normalized)

        def fetchone(self):
            return self.one

        def fetchall(self):
            return list(self.many)

    class FakeAclConnection:
        def __init__(self, rows_by_probe, default_acl_rows, preexisting_probe_objects=(), rollback_retains=()):
            self.rows_by_probe = rows_by_probe
            self.default_acl_rows = list(default_acl_rows)
            self.role_oids = {role: 17001 + index for index, role in enumerate(sorted(expected_pairs))}
            self.preexisting_probe_objects = set(preexisting_probe_objects)
            self.created_probe_objects = set()
            self.rollback_retains = set(rollback_retains)
            self.pending_role = None
            self.current_role = None
            self.current_object_type = None
            self.cursor_calls = 0
            self.rollback_calls = 0

        def cursor(self):
            self.cursor_calls += 1
            return FakeAclCursor(self)

        def rollback(self):
            self.rollback_calls += 1
            self.created_probe_objects = {key for key in self.created_probe_objects if key in self.rollback_retains}
            self.pending_role = None
            self.current_role = None
            self.current_object_type = None

    def probe_key(role: str, object_type: str):
        return (expected_pairs[role], object_type, "v29_g1_acl_probe_" + object_type)

    def owner_acl_rows(role: str, object_type: str):
        owner_oid = 17001 + sorted(expected_pairs).index(role)
        owner_privileges = (
            ["EXECUTE"]
            if object_type == "function"
            else ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "MAINTAIN"]
        )
        return [(role, owner_oid, privilege, False, owner_oid) for privilege in owner_privileges]

    def clean_probe_rows():
        rows = {}
        for role in expected_pairs:
            rows[(role, "function")] = owner_acl_rows(role, "function")
            rows[(role, "table")] = owner_acl_rows(role, "table")
        return rows

    def valid_global_catalog_rows():
        rows = []
        for index, role in enumerate(sorted(expected_pairs)):
            owner_oid = 17001 + sorted(expected_pairs).index(role)
            rows.append((role, owner_oid, 18001 + index, 0, None, "f", owner_oid, "EXECUTE", False, owner_oid))
        return rows

    def schema_oid(role: str) -> int:
        return 19001 + sorted(expected_pairs).index(role)

    def schema_local_catalog_rows(public_execute: bool = False):
        rows = []
        for index, role in enumerate(sorted(expected_pairs)):
            owner_oid = 17001 + sorted(expected_pairs).index(role)
            schema = expected_pairs[role]
            if public_execute:
                rows.append((role, owner_oid, 18101 + index, schema_oid(role), schema, "f", 0, "EXECUTE", False, owner_oid))
            else:
                rows.append((role, owner_oid, 18101 + index, schema_oid(role), schema, "f", owner_oid, "EXECUTE", False, owner_oid))
        return rows

    def run_validation(catalog_rows, rows_by_probe, inventory_entries, preexisting=(), rollback_retains=(), allow_historical=False):
        connection = FakeAclConnection(rows_by_probe, catalog_rows, preexisting, rollback_retains)
        result = LiveValidationResult()
        ok = migrations._validate_default_acl_revokes(
            connection,
            {"default_acl_revokes": inventory_entries},
            result,
            allow_historical_schema_local_rows=allow_historical,
        )
        return ok, connection, result

    schema_table_entry = _parse_default_acl_revoke(
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs "
        "REVOKE ALL ON TABLES FROM PUBLIC"
    )
    check(schema_table_entry == DefaultAclRevoke("v29_runtime", "v29_obs", "table"), "schema-scoped table default ACL parse exact")
    global_function_entry = _parse_default_acl_revoke(
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime "
        "REVOKE ALL ON FUNCTIONS FROM PUBLIC"
    )
    check(global_function_entry == DefaultAclRevoke("v29_runtime", None, "function"), "global function default ACL parse exact")
    check(global_function_entry.schema is None and global_function_entry.scope == "global", "global inventory record uses None schema")

    legacy = _expected_default_acl_inventory("schema")
    current = _expected_default_acl_inventory("global")
    registry = _load_step_registry()
    live_inventory = _expected_live_inventory(registry)
    check(live_inventory["default_acl_revokes"] == current, "current executable inventory is exactly the global-function generation")
    check(len(current) == 8, "current default ACL inventory has eight declarations")
    check(sum(1 for row in current if row.schema is None and row.object_type == "function") == 4, "current inventory has four global function rows")
    check(sum(1 for row in current if row.schema is not None and row.object_type == "table") == 4, "current inventory keeps four schema table rows")
    check(all(row.schema is not None for row in legacy), "legacy synthetic inventory remains schema scoped for negative construction")
    check(_validated_default_acl_inventory(current) == current, "current inventory validation accepts exactly the global function shape")
    expect_config_rejection("legacy schema-scoped function inventory rejected", lambda: _validated_default_acl_inventory(legacy))

    malformed_shapes = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON FUNCTIONS FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime REVOKE ALL ON TABLES FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime REVOKE ALL ON FUNCTIONS FROM v29_readonly",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs GRANT ALL ON TABLES TO PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON SEQUENCES FROM PUBLIC",
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON TABLES FROM PUBLIC extra",
    )
    for bad_shape in malformed_shapes:
        expect_config_rejection(
            "malformed or wrong-generation default ACL shape rejected",
            lambda bad_shape=bad_shape: _parse_default_acl_revoke(bad_shape),
        )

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

    runtime_function_revoke = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime\n"
        "  REVOKE ALL ON FUNCTIONS FROM PUBLIC;"
    )
    runtime_schema_function_revoke = (
        "ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs\n"
        "  REVOKE ALL ON FUNCTIONS FROM PUBLIC;"
    )
    wrong_generation_registry = registry_with_replacement(5, runtime_function_revoke, runtime_schema_function_revoke)
    expect_config_rejection(
        "schema-local function revoke in executable buffer rejected",
        lambda: _expected_live_inventory(wrong_generation_registry),
    )
    missing_function_registry = registry_with_replacement(5, runtime_function_revoke + "\n", "")
    expect_config_rejection(
        "missing global function revoke in executable buffer rejected",
        lambda: _expected_live_inventory(missing_function_registry),
    )

    cordis_table = DefaultAclRevoke("v29_cordis_executor", "v29_cordis", "table")
    cordis_schema_function = DefaultAclRevoke("v29_cordis_executor", "v29_cordis", "function")
    cordis_global_function = DefaultAclRevoke("v29_cordis_executor", None, "function")
    duplicated = list(current) + [cordis_table]
    expect_config_rejection("duplicate default ACL declaration rejected", lambda: _validated_default_acl_inventory(duplicated))

    wrong_role_inventory = set(current)
    wrong_role_inventory.remove(cordis_table)
    wrong_role_inventory.add(DefaultAclRevoke("v29_readonly", "v29_cordis", "table"))
    expect_config_rejection("wrong default ACL role rejected", lambda: _validated_default_acl_inventory(wrong_role_inventory))

    wrong_scope_inventory = set(current)
    wrong_scope_inventory.remove(cordis_table)
    wrong_scope_inventory.add(DefaultAclRevoke("v29_cordis_executor", "v29_exec", "table"))
    expect_config_rejection("wrong default ACL declaration schema rejected", lambda: _validated_default_acl_inventory(wrong_scope_inventory))

    wrong_object_inventory = set(current)
    wrong_object_inventory.add(DefaultAclRevoke("v29_runtime", None, "sequence"))
    expect_config_rejection("default ACL object type outside table/function rejected", lambda: _validated_default_acl_inventory(wrong_object_inventory))
    malformed_record_inventory = list(current) + [DefaultAclRevoke("v29_runtime", None, [])]
    expect_config_rejection("malformed default ACL inventory record rejected", lambda: _validated_default_acl_inventory(malformed_record_inventory))
    mapping_record_inventory = [
        {"v29_cordis_executor": "role", "v29_cordis": "schema", "table": "object_type"} if row == cordis_table else row
        for row in current
    ]
    expect_config_rejection("mapping default ACL inventory record rejected rather than key-unpacked", lambda: _validated_default_acl_inventory(mapping_record_inventory))

    mixed_inventory = set(current)
    mixed_inventory.remove(cordis_global_function)
    mixed_inventory.add(cordis_schema_function)
    expect_config_rejection("mixed schema/global function inventory rejected", lambda: _validated_default_acl_inventory(mixed_inventory))

    incomplete_inventory = set(current)
    incomplete_inventory.remove(cordis_global_function)
    expect_config_rejection("incomplete global default ACL inventory rejected", lambda: _validated_default_acl_inventory(incomplete_inventory))

    plan = _default_acl_validation_plan({"default_acl_revokes": current})
    check(len(plan.global_configuration_checks) == 4, "current plan separates four per-role global configuration checks")
    check(
        sorted((check_row.role, check_row.object_type, check_row.expected_defaclnamespace, check_row.expected_defaclobjtype) for check_row in plan.global_configuration_checks)
        == sorted((role, "function", 0, "f") for role in expected_pairs),
        "current global configuration checks require defaclnamespace zero and function object type",
    )
    check(len(plan.creation_probes) == 8, "current plan keeps eight creation probes")
    function_probes = [probe for probe in plan.creation_probes if probe.object_type == "function"]
    table_probes = [probe for probe in plan.creation_probes if probe.object_type == "table"]
    check(len(function_probes) == 4 and len(table_probes) == 4, "current probe object type partition exact")
    check(all(probe.declaration_schema is None for probe in function_probes), "function declarations remain globally scoped")
    check(all(probe.probe_schema == expected_pairs[probe.role] for probe in function_probes), "function probes use explicit role/schema bindings rather than declaration scope")
    check(all(probe.probe_schema_source == "default_acl_probe_binding" for probe in function_probes), "function probe schema source exact")
    check(all(probe.probe_schema_provenance == expected_provenance[probe.role] for probe in function_probes), "function probe provenance exact")
    check(all(probe.declaration_schema == expected_pairs[probe.role] for probe in table_probes), "table declarations remain schema scoped")
    check(all(probe.probe_schema == probe.declaration_schema for probe in table_probes), "table probes use declaration schema")
    check(_default_acl_live_probe_plan({"default_acl_revokes": current}) == plan, "current live probe plan enables strict validation")
    expect_config_rejection("legacy inventory cannot construct a current live probe plan", lambda: _default_acl_live_probe_plan({"default_acl_revokes": legacy}))

    ok, positive_connection, positive_result = run_validation(valid_global_catalog_rows(), clean_probe_rows(), current)
    check(ok is True, "strict global default ACL validation accepts exact synthetic catalog and probes")
    check(positive_result.failures == [], "positive strict ACL validation records no failures")
    check(positive_result.stats["default_acl_global_rows_exact"] == 4, "positive validation exact global row count")
    check(positive_result.stats["default_acl_table_probes_without_public"] == 4, "positive validation table probe count")
    check(positive_result.stats["default_acl_function_probes_without_public"] == 4, "positive validation function probe count")
    check(positive_result.stats["default_acl_probe_cleanup_expected"] == 8, "positive validation records eight rollback cleanup obligations")
    check(positive_result.stats["default_acl_probe_cleanup_absent"] == 8, "positive validation proves eight rollback absences")
    check(len(positive_result.stats["default_acl_probe_identities"]) == 8, "positive validation records probe identities before rollback")
    check(positive_connection.cursor_calls >= 8, "positive fake probe used database cursors")

    missing_rows = [row for row in valid_global_catalog_rows() if row[0] != "v29_cordis_executor"]
    missing_ok, _missing_connection, missing_result = run_validation(missing_rows, clean_probe_rows(), current)
    check(missing_ok is False, "missing global function default catalog row fails closed")
    check(missing_result.stats["default_acl_global_rows_exact"] == 3, "missing global row exact count is three")
    check(any("global function default ACL row missing v29_cordis_executor" in failure for failure in missing_result.failures), "missing global row failure is recorded")

    wrong_role_rows = []
    for row in valid_global_catalog_rows():
        if row[0] == "v29_cordis_executor":
            wrong_role_rows.append(("v29_readonly", 17999, row[2], row[3], row[4], row[5], 17999, row[7], row[8], 17999))
        else:
            wrong_role_rows.append(row)
    wrong_role_ok, _wrong_role_connection, wrong_role_result = run_validation(wrong_role_rows, clean_probe_rows(), current)
    check(wrong_role_ok is False, "wrong-role global default catalog row cannot satisfy the contracted role")
    check(any("row missing v29_cordis_executor" in failure for failure in wrong_role_result.failures), "wrong-role catalog negative records missing contracted row")

    wrong_namespace_rows = []
    for row in valid_global_catalog_rows():
        if row[0] == "v29_cordis_executor":
            wrong_namespace_rows.append((row[0], row[1], row[2], schema_oid(row[0]), "v29_cordis", row[5], row[6], row[7], row[8], row[9]))
        else:
            wrong_namespace_rows.append(row)
    wrong_namespace_ok, _wrong_namespace_connection, wrong_namespace_result = run_validation(wrong_namespace_rows, clean_probe_rows(), current)
    check(wrong_namespace_ok is False, "wrong defaclnamespace cannot satisfy the global row requirement")
    check(any("row missing v29_cordis_executor" in failure for failure in wrong_namespace_result.failures), "wrong namespace records missing global row")
    check(any("schema-local function default ACL row remains" in failure for failure in wrong_namespace_result.failures), "wrong namespace schema-local residue is rejected in current generation")

    wrong_objtype_rows = []
    for row in valid_global_catalog_rows():
        if row[0] == "v29_cordis_executor":
            wrong_objtype_rows.append((row[0], row[1], row[2], row[3], row[4], "r", row[6], "SELECT", row[8], row[9]))
        else:
            wrong_objtype_rows.append(row)
    wrong_objtype_ok, _wrong_objtype_connection, wrong_objtype_result = run_validation(wrong_objtype_rows, clean_probe_rows(), current)
    check(wrong_objtype_ok is False, "wrong defaclobjtype cannot satisfy the function row requirement")
    check(any("row missing v29_cordis_executor" in failure for failure in wrong_objtype_result.failures), "wrong objtype records missing function row")
    check(any("unexpected global default ACL row" in failure for failure in wrong_objtype_result.failures), "wrong global objtype is rejected")

    schema_only_ok, _schema_only_connection, schema_only_result = run_validation(schema_local_catalog_rows(), clean_probe_rows(), current)
    check(schema_only_ok is False, "schema-local function rows alone are insufficient")
    check(schema_only_result.stats["default_acl_global_rows_exact"] == 0, "schema-local-only inventory has no exact global rows")
    check(schema_only_result.stats["default_acl_schema_local_rows_seen"] == 4, "schema-local rows are inspected rather than ignored")

    public_schema_rows = valid_global_catalog_rows() + [schema_local_catalog_rows(public_execute=True)[1]]
    public_schema_ok, _public_schema_connection, public_schema_result = run_validation(public_schema_rows, clean_probe_rows(), current, allow_historical=True)
    check(public_schema_ok is False, "schema-local PUBLIC EXECUTE grant defeats the global revoke even when historical rows are tolerated")
    check(public_schema_result.stats["default_acl_schema_local_rows_with_defeating_grants"] == 1, "schema-local defeating grant count exact")
    check(any("grants defeat revocation" in failure for failure in public_schema_result.failures), "schema-local defeating grant failure is recorded")

    invalid_global_rows = []
    for row in valid_global_catalog_rows():
        if row[0] == "v29_cordis_executor":
            invalid_global_rows.append((row[0], row[1], row[2], row[3], row[4], row[5], 0, row[7], row[8], row[9]))
        else:
            invalid_global_rows.append(row)
    invalid_global_ok, _invalid_global_connection, invalid_global_result = run_validation(invalid_global_rows, clean_probe_rows(), current)
    check(invalid_global_ok is False, "correctly keyed global catalog row with PUBLIC grant fails closed")
    check(invalid_global_result.stats["default_acl_global_rows_exact"] == 3, "invalid global ACL content is not counted exact")
    check(any("global function default ACL row invalid v29_cordis_executor" in failure for failure in invalid_global_result.failures), "invalid global ACL content failure is recorded")

    harmless_schema_rows = valid_global_catalog_rows() + schema_local_catalog_rows()
    harmless_schema_ok, _harmless_schema_connection, harmless_schema_result = run_validation(harmless_schema_rows, clean_probe_rows(), current)
    check(harmless_schema_ok is False, "even non-granting schema-local function rows are insufficient and rejected in the current generation")
    check(harmless_schema_result.stats["default_acl_schema_local_rows_with_defeating_grants"] == 0, "harmless schema-local negative isolates row presence rather than defeating grants")
    check(any("schema-local function default ACL row remains" in failure for failure in harmless_schema_result.failures), "harmless schema-local row presence failure is recorded")

    legacy_waiver_text = "## 4.1 G1-DEFAULT-ACL-001\n- **Status:** `accepted_g1_deviation`"
    check("G1-DEFAULT-ACL-001" in legacy_waiver_text and "accepted_g1_deviation" in legacy_waiver_text, "old Markdown deviation acceptance fixture is present for the negative proof")
    check(not hasattr(migrations, "_g1_default_acl_deviation_accepted"), "runner no longer exposes the Markdown deviation lookup")
    public_probe_rows = clean_probe_rows()
    for role in expected_pairs:
        owner_oid = 17001 + sorted(expected_pairs).index(role)
        public_probe_rows[(role, "function")].append((role, 0, "EXECUTE", False, owner_oid))
    setattr(migrations, "_g1_default_acl_deviation_accepted", lambda: True)
    try:
        public_ok, _public_connection, public_result = run_validation(valid_global_catalog_rows(), public_probe_rows, current)
    finally:
        delattr(migrations, "_g1_default_acl_deviation_accepted")
    check(public_ok is False, "old Markdown deviation acceptance never excuses PUBLIC EXECUTE on a function probe")
    check(public_result.stats["default_acl_function_probes_without_public"] == 0, "Markdown-negative function probes all retain PUBLIC")
    check(public_result.stats["default_acl_probe_failures"] == 4, "Markdown-negative PUBLIC failure count exact")
    check(any("PUBLIC privilege remains" in failure for failure in public_result.failures), "Markdown-negative PUBLIC failure is recorded")
    check("default_acl_function_accepted_deviations" not in public_result.stats, "strict stats do not expose accepted function deviations")
    check("default_acl_deviation_accepted" not in public_result.stats, "strict stats do not expose Markdown waiver state")

    unexpected_probe_rows = clean_probe_rows()
    role = "v29_exec_owner"
    owner_oid = 17001 + sorted(expected_pairs).index(role)
    unexpected_probe_rows[(role, "function")].append((role, 17998, "EXECUTE", False, owner_oid))
    unexpected_ok, _unexpected_connection, unexpected_result = run_validation(valid_global_catalog_rows(), unexpected_probe_rows, current)
    check(unexpected_ok is False, "unexpected non-owner probe grantee fails closed")
    check(any("unexpected non-owner grantee" in failure for failure in unexpected_result.failures), "unexpected probe grantee failure is recorded")

    grant_option_rows = clean_probe_rows()
    first = grant_option_rows[(role, "function")][0]
    grant_option_rows[(role, "function")][0] = (first[0], first[1], first[2], True, first[4])
    grant_option_ok, _grant_option_connection, grant_option_result = run_validation(valid_global_catalog_rows(), grant_option_rows, current)
    check(grant_option_ok is False, "probe grant option fails closed")
    check(any("grant option present" in failure for failure in grant_option_result.failures), "probe grant option failure is recorded")

    wrong_grantor_rows = clean_probe_rows()
    first = wrong_grantor_rows[(role, "function")][0]
    wrong_grantor_rows[(role, "function")][0] = (first[0], first[1], first[2], first[3], 17997)
    wrong_grantor_ok, _wrong_grantor_connection, wrong_grantor_result = run_validation(valid_global_catalog_rows(), wrong_grantor_rows, current)
    check(wrong_grantor_ok is False, "wrong probe grantor fails closed")
    check(any("grantor mismatch" in failure for failure in wrong_grantor_result.failures), "wrong probe grantor failure is recorded")

    collision_ok, _collision_connection, collision_result = run_validation(
        valid_global_catalog_rows(),
        clean_probe_rows(),
        current,
        preexisting={probe_key("v29_runtime", "function")},
    )
    check(collision_ok is False, "preexisting probe object is failure and never reused")
    check(any("preexisting_probe_object" in failure for failure in collision_result.failures), "probe collision failure is recorded")

    retained_ok, _retained_connection, retained_result = run_validation(
        valid_global_catalog_rows(),
        clean_probe_rows(),
        current,
        rollback_retains={probe_key("v29_runtime", "function")},
    )
    check(retained_ok is False, "rollback cleanup uncertainty fails closed")
    check(any("rollback cleanup proof missing" in failure for failure in retained_result.failures), "rollback cleanup failure is recorded")

    fresh_absent_connection = FakeAclConnection({}, [])
    fresh_absent_result = LiveValidationResult()
    check(migrations._confirm_default_acl_probe_absence(fresh_absent_connection, fresh_absent_result) is True, "fresh-session probe absence proof accepts eight absent objects")
    check(fresh_absent_result.stats["default_acl_probe_fresh_session_absent"] == 8, "fresh-session positive absence count exact")
    fresh_present_connection = FakeAclConnection({}, [], preexisting_probe_objects={probe_key("v29_runtime", "function")})
    fresh_present_result = LiveValidationResult()
    check(migrations._confirm_default_acl_probe_absence(fresh_present_connection, fresh_present_result) is False, "fresh-session probe object presence independently fails closed")
    check(fresh_present_result.stats["default_acl_probe_fresh_session_absent"] == 7, "fresh-session negative absence count exact")
    check(any("present in fresh session" in failure for failure in fresh_present_result.failures), "fresh-session presence failure is recorded")


def check_write_private_json_symlink_parent_rejected() -> None:
    import shutil
    import tempfile

    from v29.migrations import MigrationConfigurationError, _write_private_json  # noqa: E402

    scratch_root = ROOT / "v29" / ".scratch"
    created_scratch_root = False
    temporary_root: Path | None = None
    try:
        if not scratch_root.exists():
            scratch_root.mkdir(mode=0o700)
            created_scratch_root = True
        temporary_root = Path(tempfile.mkdtemp(prefix="rp07r-write-private-json-", dir=scratch_root))
        real_parent = temporary_root / "real-parent"
        real_parent.mkdir()
        linked_parent = temporary_root / "linked-parent"
        linked_parent.symlink_to(real_parent, target_is_directory=True)
        target = linked_parent / "receipt.json"
        try:
            _write_private_json(target, {"static_probe": True})
        except MigrationConfigurationError as exc:
            check("symlink" in str(exc), "private JSON write through symlinked parent rejected")
        except Exception as exc:
            raise AssertionError("private JSON symlink negative raised unexpected " + type(exc).__name__) from exc
        else:
            raise AssertionError("private JSON write through symlinked parent was not rejected")
        check(not (real_parent / "receipt.json").exists(), "private JSON symlink negative did not write through parent")
    finally:
        if temporary_root is not None:
            shutil.rmtree(temporary_root)
        if created_scratch_root:
            scratch_root.rmdir()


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
    version_source = ast.get_source_segment(source, version_function) or ""
    check("version_num != 180004" in version_source, "live server evidence requires exactly server_version_num 180004")
    check("180000 <= version_num <= 189999" not in version_source, "live server evidence does not accept merely any PostgreSQL 18.x")

    validator_function = functions.get("_validate_actual_artifact_documents")
    check(validator_function is not None, "actual artifact validator helper exists")
    required_validators = {"validate_receipt_v2", "validate_coverage_v2", "validate_receipt_coverage_consistency_v2"}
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
    receipt2, coverage2 = check_positive_documents_v2()
    check_positive_documents_v3()
    check_artifact_digest_file_binding_sync()
    check_migration_registry_baseline()
    check_sparse_migration_registry_policy()
    check_g4r_successor_ready_policy()
    check_versioned_stub_policy()
    check_receipt_rejections_v2(receipt2)
    check_coverage_rejections_v2(coverage2)
    check_cross_rejections_v2(receipt2, coverage2)
    check_server_version_document_shape(receipt)
    check_receipt_rejections(receipt)
    check_coverage_rejections(coverage)
    check_cross_rejections(receipt, coverage)
    check_default_acl_inventory_structure()
    check_write_private_json_symlink_parent_rejected()
    check_module_inertness()
    check_accept_actual_artifact_wiring()
    if CASES != STATIC_CONTRACT_CASES:
        raise AssertionError(
            f"static contract case count {CASES} differs from the fixed expectation {STATIC_CONTRACT_CASES}"
        )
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
