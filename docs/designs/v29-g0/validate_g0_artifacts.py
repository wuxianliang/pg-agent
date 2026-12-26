#!/usr/bin/env python3
"""Static machine validation for the V29 G0 freeze-candidate artifacts.

This script does not execute SQL, open a database, run migrations, run vectors,
or perform network IO. It validates only files and static artifact claims.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
G0 = ROOT / "docs/designs/v29-g0"
VECTORS = G0 / "vectors"
SQL = G0 / "sql"
FREEZE = ROOT / "docs/reviews/v29-g0-reference-freeze.md"
DEFAULT_SUMMARY = G0 / "validation-summary.json"

CONTRACT_DOCS = [
    "docs/designs/v29-exec-seam-v1.md",
    "docs/designs/v29-obligation-api-v1.md",
    "docs/designs/v29-authority-matrix.md",
    "docs/designs/v29-threat-model.md",
    "docs/designs/v29-retention-restore.md",
]
REVIEW_DOCS = [
    "docs/reviews/v29-reference-asset-map.md",
    "docs/reviews/v29-g0-conformance.md",
    "docs/reviews/v29-g0-deviation-ledger.md",
]
VECTOR_FAMILY_FILES = ["am.json", "es.json", "oa.json", "rr.json", "tm.json"]
VECTOR_JSON_FILES = ["manifest.json"] + VECTOR_FAMILY_FILES + [
    "schema/v29-g0-vector-file-v1.schema.json",
    "schema/v29-g0-vector-manifest-v1.schema.json",
]
SQL_FILES = [
    "README.md",
    "0001_cordis_base.sql",
    "0002_cordis_lifecycle.sql",
    "0003_exec_base.sql",
    "0004_exec_runtime.sql",
    "0005_runtime_projection.sql",
    "0006_wasm.sql",
    "security_definer_api.sql",
]
MIGRATION_SQL_FILES = SQL_FILES[1:-1]
INTERNAL_HELPERS = {
    "v29_cordis.allocate_event_global_seq",
    "v29_exec.restore_epoch_record_check",
}

CBOR_PROFILE = "docs/designs/v29-g0/v29-cbor-profile-v1.md"
CBOR_VECTOR_DIR = "docs/designs/v29-g0/vectors/v29-cbor-profile-v1"
CBOR_VECTOR_MANIFEST = CBOR_VECTOR_DIR + "/manifest.json"
CBOR_CORPUS_FILES = [
    "corpus/README.md",
    "corpus/equivalent/envelope.json",
    "corpus/error-categories.json",
    "corpus/negative/envelope.json",
    "corpus/negative/profile.json",
    "corpus/positive/envelope.json",
    "corpus/positive/profile.json",
]
CBOR_VECTOR_FILES = [
    CBOR_VECTOR_DIR + "/README.md",
    *[CBOR_VECTOR_DIR + "/" + path for path in CBOR_CORPUS_FILES],
    CBOR_VECTOR_DIR + "/fixtures/synthetic-envelope-v1.md",
    CBOR_VECTOR_DIR + "/oracle/reference.py",
    CBOR_VECTOR_DIR + "/rust/Cargo.lock",
    CBOR_VECTOR_DIR + "/rust/Cargo.toml",
    CBOR_VECTOR_DIR + "/rust/src/cbor.rs",
    CBOR_VECTOR_DIR + "/rust/src/main.rs",
    CBOR_VECTOR_DIR + "/rust/src/sha256.rs",
]
CBOR_PROFILE_BYTES = 15244
CBOR_PROFILE_SHA256 = "6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7"
CBOR_CORPUS_DIGEST = "2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f"
CBOR_CASE_COUNTS = {
    "positive_profile": 57,
    "positive_envelope": 3,
    "positive_total": 60,
    "negative_profile": 106,
    "negative_envelope": 33,
    "negative_total": 139,
    "total_cases": 199,
    "manual_cases": 174,
    "constructed_cases": 25,
    "equivalent_groups": 1,
    "equivalent_members": 2,
    "non_equivalent_pairs": 1,
    "rejected_counterexamples": 3,
}
CBOR_ERROR_CATEGORY_COUNT = 22
CBOR_TEST_DRIVER = "v29/tests/test_g5_cbor_profile.py"

CLOSED_G1_VECTOR_IDS = [
    "AM-MIG-001",
    "AM-MIG-002",
    "AM-SEARCHPATH-001",
    "ES-CANON-001",
    "ES-VERSION-001",
]
CLOSED_G1_VECTOR_ID_SET = frozenset(CLOSED_G1_VECTOR_IDS)
G1_PARTIAL_VECTOR_IDS = [
    "AM-CROSSLAYER-001", "AM-ROLE-001", "AM-WRITER-001", "ES-CONFLICT-001",
    "ES-REPLAY-001", "ES-STALE-001", "RR-003", "TM-GATE-001",
]
LATER_GATE_VECTOR_IDS = [
    "ES-BOUNDARY-001", "ES-CLAIM-CAS-001", "ES-OUTCOME-001", "ES-RETRY-001", "ES-RETRY-002",
    "ES-RETRY-003", "ES-UNKNOWN-001", "OA-ADMIT-001", "OA-ADMIT-REPLAY-001", "OA-APPROVAL-001",
    "OA-CANCEL-001", "OA-CLAIM-CAS-001", "OA-CLAIMED-NO-BOUNDARY-001", "OA-COMP-NOTSENT-001",
    "OA-EXPIRY-001", "OA-EXPIRY-002", "OA-RESTORE-001", "OA-VISIBILITY-001", "RR-001", "RR-002",
    "RR-004", "RR-005", "RR-006", "RR-007", "TM-CURSOR-001", "TM-GATE-002", "TM-HOST-001",
    "TM-HOST-002", "TM-PROC-001", "TM-PROC-002", "TM-PROC-003", "TM-RESTORE-001", "TM-UID-001",
    "TM-WASM-001", "TM-WASM-002",
]
G1_VECTOR_RUNNER = "v29-g1-vector-runner-v1"
EXPECTED_OPERATION_BY_VECTOR = {
    "AM-MIG-001": "migration_ledger_negative_matrix",
    "AM-MIG-002": "inspect_step5_runtime_projection_catalog",
    "AM-SEARCHPATH-001": "compare_frozen_proconfig_then_caller_injection_probe",
    "ES-CANON-001": "canonicalize_request_response_twice_and_compare_golden",
    "ES-VERSION-001": "feed_production_envelope_parser_closed_matrix",
}
EXPECTED_CANONICAL_NEGATIVE_HEX = {
    "duplicate_keys": "7b2261223a312c2261223a327d",
    "float": "7b2261223a312e357d",
    "exponent": "7b2261223a3165307d",
    "lone_surrogate": "7b2261223a225c7544383030227d",
    "unsafe_integer": "7b2261223a393030373139393235343734303939327d",
    "key_order": "7b2262223a312c2261223a327d",
    "escaping": "7b2261223a225c2f227d",
}
ID_RE = re.compile(r"\b(?:ES|OA|AM|TM|RR)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b")
SAFE_INT_LIMIT = 2**53 - 1


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(path.read_bytes())


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_json_value(value, path="$"):
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        if abs(value) > SAFE_INT_LIMIT:
            raise ValueError(f"{path}: integer outside safe JSON range")
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"{path}: non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            validate_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path}: non-string object key")
            validate_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"{path}: unsupported JSON value type {type(value).__name__}")


def canonical_json_bytes(value):
    validate_json_value(value)
    text = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def vector_digest(vector):
    material = dict(vector)
    material.pop("vector_digest", None)
    return sha256_bytes(b"v29.g0.vector.v1\0" + canonical_json_bytes(material))


def seam_validate_json_value(value, path="$"):
    """Validate the independent seam canonical JSON value rules from frozen contract text."""
    if value is None or type(value) is bool:
        return
    if type(value) is int:
        if not -(2**53 - 1) <= value <= 2**53 - 1:
            raise ValueError(f"{path}: unsafe integer")
        return
    if type(value) is float:
        raise ValueError(f"{path}: float rejected")
    if type(value) is str:
        if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
            raise ValueError(f"{path}: lone surrogate rejected")
        return
    if type(value) is list:
        for index, item in enumerate(value):
            seam_validate_json_value(item, f"{path}[{index}]")
        return
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError(f"{path}: object key is not a string")
            if any(0xD800 <= ord(char) <= 0xDFFF for char in key):
                raise ValueError(f"{path}: object key has a lone surrogate")
            seam_validate_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"{path}: unsupported JSON value type {type(value).__name__}")


def seam_encode_string(value):
    pieces = ['"']
    for char in value:
        codepoint = ord(char)
        if char == '"':
            pieces.append('\\"')
        elif char == "\\":
            pieces.append('\\\\')
        elif codepoint <= 0x1F:
            pieces.append(f"\\u{codepoint:04x}")
        else:
            pieces.append(char)
    pieces.append('"')
    return "".join(pieces)


def seam_encode_json_value(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if type(value) is str:
        return seam_encode_string(value)
    if type(value) is list:
        return "[" + ",".join(seam_encode_json_value(item) for item in value) + "]"
    if type(value) is dict:
        items = sorted(value.items(), key=lambda pair: pair[0].encode("utf-8"))
        return "{" + ",".join(
            seam_encode_string(key) + ":" + seam_encode_json_value(item) for key, item in items
        ) + "}"
    raise ValueError(f"unsupported JSON value type {type(value).__name__}")


def seam_canonical_json_bytes_independent(value):
    """Independently recompute seam canonical bytes; this is not production or runner code."""
    seam_validate_json_value(value)
    return seam_encode_json_value(value).encode("utf-8")


def extract_reference_search_path_literals():
    """Extract per-function frozen search_path literals from security_definer_api.sql."""
    path = SQL / "security_definer_api.sql"
    lines = path.read_text(encoding="utf-8").splitlines()
    functions = {}
    current = None
    for line_number, line in enumerate(lines, 1):
        create = re.match(r"CREATE FUNCTION\s+([^\s(]+)\s*\(", line)
        if create:
            current = create.group(1)
            continue
        if current is not None:
            search = re.match(r"\s*SET search_path\s*=\s*(.*?)\s*$", line)
            if search:
                functions[current] = {
                    "literal": " ".join(search.group(1).split()),
                    "source_line": line_number,
                }
    return functions


def validate_operation_binding(vector_id, harness):
    problems = []
    binding = harness.get("operation_binding")
    if type(binding) is not dict:
        return [{"vector_id": vector_id, "problem": "missing operation_binding object"}]
    if binding.get("runner_identity") != G1_VECTOR_RUNNER:
        problems.append({"vector_id": vector_id, "problem": "operation_binding runner_identity mismatch"})
    if binding.get("operation") != EXPECTED_OPERATION_BY_VECTOR[vector_id]:
        problems.append({"vector_id": vector_id, "problem": "operation_binding operation mismatch"})
    if type(binding.get("binding_id")) is not str or not binding["binding_id"]:
        problems.append({"vector_id": vector_id, "problem": "operation_binding binding_id missing"})
    for key in ("cases", "required_invariants"):
        value = binding.get(key)
        if type(value) is not list or not value or any(type(item) is not str or not item for item in value):
            problems.append({"vector_id": vector_id, "problem": f"operation_binding {key} is not a non-empty string list"})
    return problems


def validate_canonical_golden(harness):
    problems = []
    golden = harness.get("golden")
    if type(golden) is not dict:
        return [{"vector_id": "ES-CANON-001", "problem": "missing golden object"}]
    raw_by_label = {}
    for label in ("request", "response"):
        fixture = golden.get(f"fixture_{label}")
        hex_key = f"{label}_hex"
        digest_key = f"{label}_sha256"
        hex_value = golden.get(hex_key)
        if type(hex_value) is not str:
            problems.append({"vector_id": "ES-CANON-001", "problem": f"{hex_key} missing"})
            continue
        try:
            raw = bytes.fromhex(hex_value)
        except ValueError:
            problems.append({"vector_id": "ES-CANON-001", "problem": f"{hex_key} is not valid hex"})
            continue
        raw_by_label[label] = raw
        if not raw or raw.endswith(b"\n"):
            problems.append({"vector_id": "ES-CANON-001", "problem": f"{label} golden bytes are empty or terminal-LF contaminated"})
        if sha256_bytes(raw) != golden.get(digest_key):
            problems.append({"vector_id": "ES-CANON-001", "problem": f"{digest_key} does not match exact golden bytes"})
        try:
            recomputed = seam_canonical_json_bytes_independent(fixture)
        except Exception as exc:
            problems.append({"vector_id": "ES-CANON-001", "problem": f"fixture_{label} cannot be independently canonicalized: {exc}"})
        else:
            if recomputed != raw:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"{hex_key} does not match independent recomputation"})
    if golden.get("terminal_lf") is not False:
        problems.append({"vector_id": "ES-CANON-001", "problem": "terminal_lf is not false"})

    negatives = golden.get("negative_inputs")
    if type(negatives) is not list:
        problems.append({"vector_id": "ES-CANON-001", "problem": "negative_inputs missing"})
    else:
        by_name = {}
        for entry in negatives:
            if type(entry) is not dict:
                problems.append({"vector_id": "ES-CANON-001", "problem": "negative input entry is not an object"})
                continue
            name = entry.get("name")
            by_name[name] = entry
            hex_value = entry.get("input_hex")
            if type(hex_value) is not str:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"negative input {name} input_hex missing"})
                continue
            try:
                bytes.fromhex(hex_value)
            except ValueError:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"negative input {name} input_hex invalid"})
            if type(entry.get("required_result")) is not str or not entry["required_result"]:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"negative input {name} required_result missing"})
        expected_names = set(EXPECTED_CANONICAL_NEGATIVE_HEX) | {"terminal_lf_appended"}
        if set(by_name) != expected_names or len(by_name) != len(negatives):
            problems.append({"vector_id": "ES-CANON-001", "problem": "negative input names do not exactly match the required matrix"})
        for name, expected_hex in EXPECTED_CANONICAL_NEGATIVE_HEX.items():
            if by_name.get(name, {}).get("input_hex") != expected_hex:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"negative input {name} bytes mismatch"})
        terminal = by_name.get("terminal_lf_appended", {}).get("input_hex")
        if "request" in raw_by_label and terminal != (raw_by_label["request"] + b"\x0a").hex():
            problems.append({"vector_id": "ES-CANON-001", "problem": "terminal_lf_appended is not exactly golden request bytes plus LF"})

    provenance = golden.get("provenance")
    if type(provenance) is not dict:
        problems.append({"vector_id": "ES-CANON-001", "problem": "golden provenance missing"})
    else:
        if provenance.get("authority") != "frozen_contract_independent_derivation":
            problems.append({"vector_id": "ES-CANON-001", "problem": "golden provenance authority mismatch"})
        source_paths = {
            item.get("path")
            for item in provenance.get("source_documents", [])
            if type(item) is dict
        }
        if source_paths != {"docs/designs/v29-exec-seam-v1.md", "docs/designs/v29-multilang-cordis-agent-2026-12-09.md"}:
            problems.append({"vector_id": "ES-CANON-001", "problem": "golden provenance source document set mismatch"})
        excluded = set(provenance.get("not_derived_from", []))
        if not {"runner_output", "test_output", "production_encoder_output"}.issubset(excluded):
            problems.append({"vector_id": "ES-CANON-001", "problem": "golden provenance does not exclude runner/test/production-output authority"})
        for key in ("derivation", "independent_recompute", "owner_review_status"):
            if type(provenance.get(key)) is not str or not provenance[key]:
                problems.append({"vector_id": "ES-CANON-001", "problem": f"golden provenance {key} missing"})
    return problems


def validate_search_path_pin(harness):
    problems = []
    pin = harness.get("search_path_pin")
    if type(pin) is not dict:
        return [{"vector_id": "AM-SEARCHPATH-001", "problem": "missing search_path_pin object"}]
    source = pin.get("source")
    if type(source) is not dict:
        problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin source missing"})
    else:
        if source.get("path") != "docs/designs/v29-g0/sql/security_definer_api.sql":
            problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin source path mismatch"})
        actual_sha = sha256_file(SQL / "security_definer_api.sql")
        if source.get("sha256") != actual_sha:
            problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin source sha256 mismatch"})
        if type(source.get("extraction_rule")) is not str or not source["extraction_rule"]:
            problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin extraction_rule missing"})

    embedded = {}
    groups = pin.get("literals")
    if type(groups) is not list:
        problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin literals missing"})
    else:
        for group in groups:
            if type(group) is not dict:
                problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin literal group is not an object"})
                continue
            literal = group.get("literal")
            if type(literal) is not str or not literal or re.search(r"\bpublic\b", literal, re.IGNORECASE):
                problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin literal missing or contains public"})
                continue
            if group.get("proconfig") != "search_path=" + literal:
                problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin proconfig normal form mismatch"})
            functions = group.get("functions")
            if type(functions) is not list:
                problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin functions missing"})
                continue
            for item in functions:
                if type(item) is not dict or type(item.get("name")) is not str or type(item.get("source_line")) is not int:
                    problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path_pin function entry malformed"})
                    continue
                if item["name"] in embedded:
                    problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": f"duplicate search_path_pin function {item['name']}"})
                embedded[item["name"]] = {"literal": literal, "source_line": item["source_line"]}
    actual = extract_reference_search_path_literals()
    if len(actual) != 34:
        problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "frozen reference extraction did not produce 34 functions"})
    if embedded != actual:
        problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "embedded search_path map does not exactly match independent frozen-SQL extraction"})
    provenance = pin.get("provenance")
    if type(provenance) is not dict:
        problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path provenance missing"})
    else:
        if provenance.get("authority") != "frozen_sql_static_extraction":
            problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path provenance authority mismatch"})
        if not {"installed_database", "runner_output", "test_output"}.issubset(set(provenance.get("not_derived_from", []))):
            problems.append({"vector_id": "AM-SEARCHPATH-001", "problem": "search_path provenance does not exclude installed/runner/test authority"})
    return problems


def rel(path):
    return path.relative_to(ROOT).as_posix()


def check_json_artifacts():
    parsed = {}
    details = []
    ok = True
    for name in VECTOR_JSON_FILES:
        path = VECTORS / name
        try:
            value = load_json(path)
            canonical = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            deterministic = path.read_text(encoding="utf-8") == canonical
            parsed[name] = value
            details.append({"path": rel(path), "valid_json": True, "deterministic_encoding": deterministic})
            ok = ok and deterministic
        except Exception as exc:
            details.append({"path": rel(path), "valid_json": False, "error": str(exc)})
            ok = False
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{len(parsed)}/{len(VECTOR_JSON_FILES)} JSON artifacts parse; deterministic encoding required",
        "details": details,
    }, parsed


def check_manifest_file_digests(manifest):
    entries = manifest.get("files", [])
    details = []
    ok = len(entries) == 8
    for entry in entries:
        path = ROOT / entry.get("path", "")
        exists = path.is_file()
        actual = sha256_file(path) if exists else None
        match = exists and actual == entry.get("sha256")
        details.append({"path": entry.get("path"), "exists": exists, "sha256": actual, "matches_manifest": match})
        ok = ok and match
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{sum(1 for d in details if d['matches_manifest'])}/8 manifest-listed file digests match",
        "details": details,
    }


def check_vector_coverage(manifest, families):
    source_ids = set()
    source_counts = {}
    for doc in CONTRACT_DOCS:
        text = (ROOT / doc).read_text(encoding="utf-8")
        ids = set(ID_RE.findall(text))
        source_counts[doc] = len(ids)
        source_ids.update(ids)

    declared = manifest.get("declared_ids", [])
    declared_set = set(declared)
    vector_ids = []
    family_details = {}
    for name, family in families.items():
        ids = [vector.get("vector_id") for vector in family.get("vectors", [])]
        vector_ids.extend(ids)
        family_details[name] = {"count": len(ids), "vector_ids": ids}
    vector_set = set(vector_ids)
    exclusions = manifest.get("exclusions", [])
    duplicate_ids = sorted({item for item in vector_ids if vector_ids.count(item) > 1})
    ok = (
        len(source_ids) == 48
        and len(declared) == len(declared_set) == 48
        and len(vector_ids) == len(vector_set) == 48
        and source_ids == declared_set == vector_set
        and exclusions == []
        and not duplicate_ids
    )
    return {
        "status": "pass" if ok else "fail",
        "summary": (
            f"source contracts {len(source_ids)}/48, manifest declared {len(declared_set)}/48, "
            f"family entries {len(vector_set)}/48; exclusions {len(exclusions)}"
        ),
        "source_counts": source_counts,
        "duplicate_family_ids": duplicate_ids,
        "missing_from_family": sorted(declared_set - vector_set),
        "unexpected_in_family": sorted(vector_set - declared_set),
        "missing_from_manifest": sorted(source_ids - declared_set),
        "unexpected_in_manifest": sorted(declared_set - source_ids),
        "family_details": family_details,
    }


def check_vector_digests_and_invariants(manifest, families):
    total = 0
    digest_matches = 0
    invariant_failures = []
    encoding_failures = []
    executable_ids = []
    family_digests = {}
    for name, family in families.items():
        if family.get("artifact_class") != "contract_candidate" or family.get("runner") is not None:
            invariant_failures.append({"file": name, "problem": "family wrapper is not candidate/runner-null"})
        for vector in family.get("vectors", []):
            total += 1
            vid = vector.get("vector_id")
            try:
                actual = vector_digest(vector)
                if actual == vector.get("vector_digest"):
                    digest_matches += 1
                else:
                    encoding_failures.append({"vector_id": vid, "expected": vector.get("vector_digest"), "actual": actual})
            except Exception as exc:
                encoding_failures.append({"vector_id": vid, "error": str(exc)})
            family_digests[vid] = vector.get("vector_digest")
            if vector.get("artifact_class") != "contract_candidate":
                invariant_failures.append({"vector_id": vid, "problem": "artifact_class is not contract_candidate"})

            harness = vector.get("harness_input", {})
            if vid in CLOSED_G1_VECTOR_ID_SET:
                executable_ids.append(vid)
                if vector.get("executable") is not True:
                    invariant_failures.append({"vector_id": vid, "problem": "closed vector executable is not true"})
                if vector.get("runner") != G1_VECTOR_RUNNER:
                    invariant_failures.append({"vector_id": vid, "problem": "closed vector runner identity mismatch"})
                if harness.get("status") != "executable" or harness.get("runner") != G1_VECTOR_RUNNER:
                    invariant_failures.append({"vector_id": vid, "problem": "closed vector harness_input does not have executable runner shape"})
                expected_bytes_pinned = vid == "ES-CANON-001"
                if harness.get("bytes_pinned") is not expected_bytes_pinned:
                    invariant_failures.append({"vector_id": vid, "problem": "closed vector bytes_pinned flag mismatch"})
                invariant_failures.extend(validate_operation_binding(vid, harness))
                if vid == "ES-CANON-001":
                    invariant_failures.extend(validate_canonical_golden(harness))
                elif harness.get("golden") is not None:
                    invariant_failures.append({"vector_id": vid, "problem": "unexpected golden object outside ES-CANON-001"})
                if vid == "AM-SEARCHPATH-001":
                    invariant_failures.extend(validate_search_path_pin(harness))
                elif harness.get("search_path_pin") is not None:
                    invariant_failures.append({"vector_id": vid, "problem": "unexpected search_path_pin outside AM-SEARCHPATH-001"})
            else:
                if vector.get("executable") is not False:
                    invariant_failures.append({"vector_id": vid, "problem": "non-closed vector executable is not false"})
                if vector.get("runner") is not None:
                    invariant_failures.append({"vector_id": vid, "problem": "non-closed vector runner is not null"})
                if type(harness) is not dict or set(harness) != {"bytes_pinned", "runner", "status"}:
                    invariant_failures.append({"vector_id": vid, "problem": "non-closed vector harness_input does not have exactly the old closed shape"})
                elif harness.get("status") != "not_executable" or harness.get("runner") is not None or harness.get("bytes_pinned") is not False:
                    invariant_failures.append({"vector_id": vid, "problem": "non-closed vector harness_input does not fail closed as not_executable"})

    if sorted(executable_ids) != sorted(CLOSED_G1_VECTOR_IDS) or len(executable_ids) != 5:
        invariant_failures.append({"problem": "executable vector ID set is not exactly the five authorized G1 closed IDs", "actual": sorted(executable_ids)})

    manifest_rows = manifest.get("vectors", [])
    manifest_digest_rows = {}
    for row in manifest_rows:
        if type(row) is dict and type(row.get("vector_id")) is str:
            manifest_digest_rows[row["vector_id"]] = row.get("vector_digest")
    if set(manifest_digest_rows) != set(family_digests):
        invariant_failures.append({"file": "manifest.json", "problem": "manifest vector mirror ID set differs from family vector IDs"})
    else:
        for vid, digest in sorted(family_digests.items()):
            if manifest_digest_rows.get(vid) != digest:
                invariant_failures.append({"file": "manifest.json", "vector_id": vid, "problem": "manifest mirror vector_digest drift"})

    consumption = manifest.get("consumption", {})
    if consumption.get("g1_closed_executable_ids") != CLOSED_G1_VECTOR_IDS:
        invariant_failures.append({"file": "manifest.json", "problem": "consumption closed executable ID list mismatch"})
    classification = consumption.get("g1_classification", {})
    if classification.get("g1_in_scope") != CLOSED_G1_VECTOR_IDS:
        invariant_failures.append({"file": "manifest.json", "problem": "g1_in_scope classification mismatch"})
    if classification.get("g1_partial") != G1_PARTIAL_VECTOR_IDS:
        invariant_failures.append({"file": "manifest.json", "problem": "g1_partial classification mismatch"})
    if classification.get("later_gate") != LATER_GATE_VECTOR_IDS:
        invariant_failures.append({"file": "manifest.json", "problem": "later_gate classification mismatch"})
    counts = classification.get("counts", {})
    if counts != {"g1_in_scope": 5, "g1_partial": 8, "later_gate": 35}:
        invariant_failures.append({"file": "manifest.json", "problem": "5/8/35 classification counts mismatch"})
    consumption_text = json.dumps(consumption, ensure_ascii=False, sort_keys=True)
    if "Refuse any result that sets executable to true" in consumption_text:
        invariant_failures.append({"file": "manifest.json", "problem": "stale consumption rule forbids all executable entries"})

    gap_ids = {gap.get("id") for gap in manifest.get("gaps", []) if type(gap) is dict}
    for forbidden in ("NO-GOLDEN-BYTES", "SEARCH-PATH-LITERAL-UNPINNED", "NO-V29-RUNNER"):
        if forbidden in gap_ids:
            invariant_failures.append({"file": "manifest.json", "problem": f"stale gap {forbidden} still present"})
    if "G1-RUNNER-SCOPE-LIMITED" not in gap_ids:
        invariant_failures.append({"file": "manifest.json", "problem": "scoped G1 runner limitation statement missing"})
    if "W9-NOT-A-THEOREM" not in gap_ids:
        invariant_failures.append({"file": "manifest.json", "problem": "W9-NOT-A-THEOREM was changed or removed"})

    manifest_ok = manifest.get("owner_signed") is False and manifest.get("runner") is None
    if not manifest_ok:
        invariant_failures.append({"file": "manifest.json", "problem": "owner_signed is not false or runner is not null"})
    ok = total == 48 and digest_matches == 48 and not invariant_failures
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{digest_matches}/48 vector digests match; executable closed set {len(executable_ids)}/5; {len(invariant_failures)} candidate-invariant failures",
        "digest_failures": encoding_failures,
        "invariant_failures": invariant_failures,
        "executable_vector_ids": sorted(executable_ids),
        "classification_counts": {
            "g1_in_scope": len(CLOSED_G1_VECTOR_IDS),
            "g1_partial": len(G1_PARTIAL_VECTOR_IDS),
            "later_gate": len(LATER_GATE_VECTOR_IDS),
        },
    }


def check_vector_schema_contract(schema):
    """Statically require the amended vector schema to declare the exact RP-05 shapes."""
    failures = []
    vector = schema.get("$defs", {}).get("vector", {})
    properties = vector.get("properties", {})
    branches = vector.get("allOf", [])
    if not isinstance(branches, list) or len(branches) < 3:
        failures.append({"problem": "vector schema does not have closed-set and vector-specific conditional branches"})
        branches = []
    closed_branch = branches[0] if branches else {}
    closed_if = closed_branch.get("if", {}).get("properties", {}).get("vector_id", {})
    if closed_if.get("enum") != CLOSED_G1_VECTOR_IDS:
        failures.append({"problem": "vector schema closed-set enum mismatch"})
    then_props = closed_branch.get("then", {}).get("properties", {})
    else_props = closed_branch.get("else", {}).get("properties", {})
    if then_props.get("executable", {}).get("const") is not True or then_props.get("runner", {}).get("const") != G1_VECTOR_RUNNER:
        failures.append({"problem": "vector schema executable branch does not require exact runner shape"})
    harness_then = then_props.get("harness_input", {}).get("properties", {})
    if harness_then.get("status", {}).get("const") != "executable" or harness_then.get("runner", {}).get("const") != G1_VECTOR_RUNNER:
        failures.append({"problem": "vector schema executable branch does not require executable harness shape"})
    if else_props.get("executable", {}).get("const") is not False or else_props.get("runner", {}).get("type") != "null":
        failures.append({"problem": "vector schema non-executable branch does not require null runner"})
    harness_else = else_props.get("harness_input", {}).get("properties", {})
    if harness_else.get("status", {}).get("const") != "not_executable" or harness_else.get("runner", {}).get("type") != "null" or harness_else.get("bytes_pinned", {}).get("const") is not False:
        failures.append({"problem": "vector schema non-executable branch does not require old harness shape"})

    harness = properties.get("harness_input", {})
    variants = harness.get("anyOf", [])
    if not isinstance(variants, list) or len(variants) != 2:
        failures.append({"problem": "harness_input schema does not have exactly two shape variants"})
        variants = []
    nonexec = None
    executable = None
    for variant in variants:
        status = variant.get("properties", {}).get("status", {}).get("const")
        if status == "not_executable":
            nonexec = variant
        elif status == "executable":
            executable = variant
    if nonexec is None or executable is None:
        failures.append({"problem": "harness_input schema variants cannot be identified by status"})
    else:
        if nonexec.get("additionalProperties") is not False or set(nonexec.get("properties", {})) != {"bytes_pinned", "runner", "status"}:
            failures.append({"problem": "non-executable harness variant is not exactly the old closed shape"})
        if set(nonexec.get("required", [])) != {"bytes_pinned", "runner", "status"}:
            failures.append({"problem": "non-executable harness required keys mismatch"})
        if executable.get("additionalProperties") is not False:
            failures.append({"problem": "executable harness variant is not closed additionalProperties=false"})
        if set(executable.get("required", [])) != {"bytes_pinned", "operation_binding", "runner", "status"}:
            failures.append({"problem": "executable harness required keys mismatch"})
        executable_props = executable.get("properties", {})
        if executable_props.get("runner", {}).get("const") != G1_VECTOR_RUNNER or executable_props.get("status", {}).get("const") != "executable":
            failures.append({"problem": "executable harness variant runner/status constants mismatch"})
        if "golden" not in executable_props or "search_path_pin" not in executable_props or "operation_binding" not in executable_props:
            failures.append({"problem": "executable harness variant lacks operation/golden/search-path schema properties"})

    def branch_for(vector_id):
        for branch in branches[1:]:
            if branch.get("if", {}).get("properties", {}).get("vector_id", {}).get("const") == vector_id:
                return branch.get("then", {})
        return {}
    canon_required = branch_for("ES-CANON-001").get("properties", {}).get("harness_input", {}).get("required", [])
    if "golden" not in canon_required:
        failures.append({"problem": "ES-CANON-001 schema branch does not require golden"})
    search_required = branch_for("AM-SEARCHPATH-001").get("properties", {}).get("harness_input", {}).get("required", [])
    if "search_path_pin" not in search_required:
        failures.append({"problem": "AM-SEARCHPATH-001 schema branch does not require search_path_pin"})

    return {
        "status": "pass" if not failures else "fail",
        "summary": f"vector schema executable/non-executable contract check; {len(failures)} failures",
        "failures": failures,
    }


def check_cbor_profile_artifacts():
    """Static closure checks for the frozen CBOR profile and its vector tree.

    This check recomputes digests from repository bytes and inspects the manifest
    and corpus counts. It does not execute the Python/Rust implementations; that
    is the job of v29/tests/test_g5_cbor_profile.py.
    """
    failures = []
    details = {}

    profile_path = ROOT / CBOR_PROFILE
    if not profile_path.is_file():
        return {
            "status": "fail",
            "summary": "CBOR profile artifact is missing",
            "failures": [f"missing_profile:{CBOR_PROFILE}"],
            "details": details,
        }
    profile_bytes = profile_path.read_bytes()
    profile_digest = sha256_bytes(profile_bytes)
    details["profile"] = {
        "path": CBOR_PROFILE,
        "bytes": len(profile_bytes),
        "sha256": profile_digest,
    }
    if len(profile_bytes) != CBOR_PROFILE_BYTES:
        failures.append(f"profile_bytes:{len(profile_bytes)}!={CBOR_PROFILE_BYTES}")
    if profile_digest != CBOR_PROFILE_SHA256:
        failures.append(f"profile_sha256:{profile_digest}!={CBOR_PROFILE_SHA256}")
    if profile_bytes.startswith(b"\xef\xbb\xbf"):
        failures.append("profile_has_utf8_bom")
    if b"\r" in profile_bytes:
        failures.append("profile_has_cr")
    if not profile_bytes.endswith(b"\n"):
        failures.append("profile_missing_final_lf")
    try:
        profile_text = profile_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        profile_text = ""
        failures.append("profile_not_utf8")
    if "v29-cbor-profile-v1" not in profile_text:
        failures.append("profile_id_missing")
    for token in ("1,048,576", "65,536", "32"):
        if token not in profile_text:
            failures.append(f"profile_limit_token_missing:{token}")

    manifest_path = ROOT / CBOR_VECTOR_MANIFEST
    if not manifest_path.is_file():
        failures.append(f"missing_manifest:{CBOR_VECTOR_MANIFEST}")
        return {
            "status": "fail",
            "summary": "CBOR profile manifest is missing",
            "failures": failures,
            "details": details,
        }
    try:
        manifest = load_json(manifest_path)
    except Exception as exc:
        failures.append(f"manifest_unreadable:{exc}")
        return {
            "status": "fail",
            "summary": "CBOR profile manifest is unreadable",
            "failures": failures,
            "details": details,
        }

    manifest_text = manifest_path.read_text(encoding="utf-8")
    deterministic = manifest_text == (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    details["manifest"] = {
        "path": CBOR_VECTOR_MANIFEST,
        "sha256": sha256_file(manifest_path),
        "deterministic_encoding": deterministic,
    }
    if not deterministic:
        failures.append("manifest_not_deterministic_json")
    if manifest.get("schema_id") != "v29-cbor-profile-vectors-manifest-v1":
        failures.append("manifest_schema_id_mismatch")
    if manifest.get("profile_id") != "v29-cbor-profile-v1":
        failures.append("manifest_profile_id_mismatch")
    if manifest.get("status") != "g0_candidate_frozen_not_signed":
        failures.append("manifest_status_mismatch")
    if manifest.get("test_driver") != CBOR_TEST_DRIVER:
        failures.append("manifest_test_driver_mismatch")
    if not (ROOT / CBOR_TEST_DRIVER).is_file():
        failures.append(f"missing_test_driver:{CBOR_TEST_DRIVER}")

    contract = manifest.get("contract", {})
    if contract.get("path") != CBOR_PROFILE:
        failures.append("manifest_contract_path_mismatch")
    if contract.get("bytes") != CBOR_PROFILE_BYTES:
        failures.append("manifest_contract_bytes_mismatch")
    if contract.get("sha256") != CBOR_PROFILE_SHA256:
        failures.append("manifest_contract_sha256_mismatch")
    if contract.get("source_candidate_sha256") != CBOR_PROFILE_SHA256:
        failures.append("manifest_source_candidate_sha256_mismatch")
    if contract.get("source_candidate_path") != (
        "v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md"
    ):
        failures.append("manifest_source_candidate_path_mismatch")

    envelope = manifest.get("synthetic_envelope", {})
    envelope_path = envelope.get("path")
    expected_envelope_path = CBOR_VECTOR_DIR + "/fixtures/synthetic-envelope-v1.md"
    if envelope_path != expected_envelope_path:
        failures.append("manifest_synthetic_envelope_path_mismatch")
    elif not (ROOT / envelope_path).is_file():
        failures.append(f"missing_synthetic_envelope:{envelope_path}")
    elif envelope.get("sha256") != sha256_file(ROOT / envelope_path):
        failures.append("manifest_synthetic_envelope_sha256_mismatch")
    envelope_status = str(envelope.get("status", ""))
    if "test-only" not in envelope_status or "not a V29 envelope definition" not in envelope_status:
        failures.append("manifest_synthetic_envelope_not_marked_test_only")

    entries = manifest.get("files", [])
    listed = {}
    if type(entries) is not list:
        failures.append("manifest_files_not_list")
        entries = []
    for entry in entries:
        if type(entry) is not dict:
            failures.append("manifest_file_entry_not_object")
            continue
        path = entry.get("path")
        if type(path) is not str:
            failures.append("manifest_file_path_not_string")
            continue
        if path in listed:
            failures.append(f"duplicate_manifest_file:{path}")
        listed[path] = entry
    expected_files = set(CBOR_VECTOR_FILES)
    if set(listed) != expected_files:
        failures.append("manifest_file_set_mismatch")
        details["manifest_missing_files"] = sorted(expected_files - set(listed))
        details["manifest_unexpected_files"] = sorted(set(listed) - expected_files)
    if len(entries) != len(CBOR_VECTOR_FILES):
        failures.append(f"manifest_file_count:{len(entries)}!={len(CBOR_VECTOR_FILES)}")
    if CBOR_VECTOR_MANIFEST in listed:
        failures.append("manifest_hashes_itself")
    for path in sorted(expected_files):
        entry = listed.get(path)
        if entry is None:
            continue
        file_path = ROOT / path
        if not file_path.is_file():
            failures.append(f"missing_manifest_file:{path}")
            continue
        actual_sha = sha256_file(file_path)
        actual_bytes = file_path.stat().st_size
        if entry.get("sha256") != actual_sha:
            failures.append(f"manifest_file_sha256_mismatch:{path}")
        if entry.get("bytes") != actual_bytes:
            failures.append(f"manifest_file_bytes_mismatch:{path}")

    corpus = manifest.get("corpus", {})
    if corpus.get("digest") != CBOR_CORPUS_DIGEST:
        failures.append("manifest_corpus_digest_mismatch")
    if corpus.get("source_spike_digest") != CBOR_CORPUS_DIGEST:
        failures.append("manifest_source_spike_corpus_digest_mismatch")
    corpus_root = ROOT / CBOR_VECTOR_DIR / "corpus"
    actual_corpus_files = sorted(
        path for path in corpus_root.rglob("*") if path.is_file()
    )
    actual_corpus_rel = [
        path.relative_to(ROOT / CBOR_VECTOR_DIR).as_posix()
        for path in actual_corpus_files
    ]
    if actual_corpus_rel != CBOR_CORPUS_FILES:
        failures.append("corpus_file_set_mismatch")
    chunks = []
    for relative in actual_corpus_rel:
        path = ROOT / CBOR_VECTOR_DIR / relative
        chunks.append(f"{relative}\0{sha256_file(path)}\n".encode("utf-8"))
    recomputed_corpus_digest = sha256_bytes(b"".join(chunks))
    details["corpus"] = {
        "digest": recomputed_corpus_digest,
        "files": len(actual_corpus_rel),
    }
    if recomputed_corpus_digest != CBOR_CORPUS_DIGEST:
        failures.append(
            f"corpus_digest:{recomputed_corpus_digest}!={CBOR_CORPUS_DIGEST}"
        )
    corpus_entries = corpus.get("files", [])
    corpus_listed = {}
    if type(corpus_entries) is not list:
        failures.append("corpus_files_not_list")
        corpus_entries = []
    for entry in corpus_entries:
        if type(entry) is not dict or type(entry.get("path")) is not str:
            failures.append("corpus_file_entry_malformed")
            continue
        corpus_listed[entry["path"]] = entry
    if set(corpus_listed) != set(CBOR_CORPUS_FILES) or len(corpus_entries) != len(CBOR_CORPUS_FILES):
        failures.append("manifest_corpus_file_set_mismatch")
    for relative in CBOR_CORPUS_FILES:
        entry = corpus_listed.get(relative)
        if entry is None:
            continue
        path = ROOT / CBOR_VECTOR_DIR / relative
        if not path.is_file():
            failures.append(f"missing_corpus_file:{relative}")
            continue
        if entry.get("sha256") != sha256_file(path):
            failures.append(f"manifest_corpus_sha256_mismatch:{relative}")
        if entry.get("bytes") != path.stat().st_size:
            failures.append(f"manifest_corpus_bytes_mismatch:{relative}")

    try:
        positive_profile = load_json(corpus_root / "positive" / "profile.json")["cases"]
        positive_envelope = load_json(corpus_root / "positive" / "envelope.json")["cases"]
        negative_profile = load_json(corpus_root / "negative" / "profile.json")["cases"]
        negative_envelope = load_json(corpus_root / "negative" / "envelope.json")["cases"]
        equivalent = load_json(corpus_root / "equivalent" / "envelope.json")
        error_categories = load_json(corpus_root / "error-categories.json")["categories"]
    except Exception as exc:
        failures.append(f"corpus_json_unreadable:{exc}")
    else:
        all_cases = (
            positive_profile
            + positive_envelope
            + negative_profile
            + negative_envelope
        )
        counts = {
            "positive_profile": len(positive_profile),
            "positive_envelope": len(positive_envelope),
            "positive_total": len(positive_profile) + len(positive_envelope),
            "negative_profile": len(negative_profile),
            "negative_envelope": len(negative_envelope),
            "negative_total": len(negative_profile) + len(negative_envelope),
            "total_cases": len(all_cases),
            "manual_cases": sum(1 for case in all_cases if case.get("provenance") == "manual"),
            "constructed_cases": sum(
                1 for case in all_cases if case.get("provenance") == "constructed_independent"
            ),
            "equivalent_groups": len(equivalent.get("groups", [])),
            "equivalent_members": sum(
                len(group.get("members", [])) for group in equivalent.get("groups", [])
            ),
            "non_equivalent_pairs": len(equivalent.get("non_equivalent_pairs", [])),
            "rejected_counterexamples": len(equivalent.get("rejected_counterexamples", [])),
        }
        details["case_counts"] = counts
        if counts != CBOR_CASE_COUNTS:
            failures.append("corpus_case_counts_mismatch")
        if manifest.get("case_counts") != counts:
            failures.append("manifest_case_counts_mismatch")
        if len(error_categories) != CBOR_ERROR_CATEGORY_COUNT:
            failures.append(
                f"error_category_count:{len(error_categories)}!={CBOR_ERROR_CATEGORY_COUNT}"
            )
        category_codes = {
            category.get("code")
            for category in error_categories
            if type(category) is dict
        }
        negative_codes = {
            case.get("expected_error")
            for case in negative_profile + negative_envelope
            if type(case) is dict
        }
        if category_codes != negative_codes:
            failures.append("negative_error_category_coverage_mismatch")

    implementations = manifest.get("implementations", {})
    if implementations.get("python_reference", {}).get("path") != "oracle/reference.py":
        failures.append("manifest_python_reference_path_mismatch")
    if implementations.get("rust_host_style", {}).get("crate_manifest") != "rust/Cargo.toml":
        failures.append("manifest_rust_host_style_path_mismatch")

    ok = not failures
    return {
        "status": "pass" if ok else "fail",
        "summary": (
            f"CBOR profile {len(profile_bytes)} bytes / {profile_digest[:12]}…; "
            f"corpus {len(actual_corpus_rel)} files / {recomputed_corpus_digest[:12]}…; "
            f"{len(entries)} manifest files; {len(failures)} failures"
        ),
        "failures": failures,
        "details": details,
    }


def indexed_artifacts():
    artifacts = []
    for path in CONTRACT_DOCS + REVIEW_DOCS:
        artifacts.append(path)
    artifacts.append("docs/designs/v29-g0/vectors/manifest.json")
    for entry in [
        "docs/designs/v29-g0/vectors/README.md",
        "docs/designs/v29-g0/vectors/am.json",
        "docs/designs/v29-g0/vectors/es.json",
        "docs/designs/v29-g0/vectors/oa.json",
        "docs/designs/v29-g0/vectors/rr.json",
        "docs/designs/v29-g0/vectors/schema/v29-g0-vector-file-v1.schema.json",
        "docs/designs/v29-g0/vectors/schema/v29-g0-vector-manifest-v1.schema.json",
        "docs/designs/v29-g0/vectors/tm.json",
    ]:
        artifacts.append(entry)
    for name in SQL_FILES:
        artifacts.append(f"docs/designs/v29-g0/sql/{name}")
    artifacts.append(CBOR_PROFILE)
    artifacts.append(CBOR_VECTOR_MANIFEST)
    artifacts.extend(CBOR_VECTOR_FILES)
    return artifacts


def check_freeze_index():
    ok = FREEZE.is_file()
    rows = []
    if ok:
        text = FREEZE.read_text(encoding="utf-8")
        for path, digest in re.findall(r"\| `(docs/[^`]+)` \| `([0-9a-f]{64})` \|", text):
            rows.append((path, digest))
    required = indexed_artifacts()
    required_set = set(required)
    indexed_set = {path for path, _ in rows}
    details = []
    all_match = True
    for path, expected in rows:
        file_path = ROOT / path
        exists = file_path.is_file()
        actual = sha256_file(file_path) if exists else None
        match = exists and actual == expected
        all_match = all_match and match
        details.append({"path": path, "exists": exists, "indexed_sha256": expected, "actual_sha256": actual, "matches": match})
    freeze_self_indexed = rel(FREEZE) in indexed_set
    ok = (
        ok
        and indexed_set == required_set
        and len(rows) == len(required)
        and all_match
        and not freeze_self_indexed
    )
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{sum(1 for d in details if d['matches'])}/{len(required)} required indexed artifact digests match; freeze index self-indexed={freeze_self_indexed}",
        "missing_from_index": sorted(required_set - indexed_set),
        "unexpected_in_index": sorted(indexed_set - required_set),
        "details": details,
    }


def function_blocks(text):
    pattern = re.compile(
        r"^CREATE FUNCTION\s+([A-Za-z0-9_.]+)\s*\(\s*request_canonical\s+bytea\s*\)\s*"
        r"RETURNS\s+bytea\s*(.*?)(?=^CREATE FUNCTION\s+|^COMMIT;\s*$)",
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    return [(match.group(1), match.group(2)) for match in pattern.finditer(text)]


def check_sql_artifacts():
    details = {}
    ok = True
    for name in SQL_FILES:
        path = SQL / name
        exists = path.is_file()
        details[name] = {"exists": exists}
        ok = ok and exists
    if not ok:
        return {"status": "fail", "summary": "required SQL artifact files are missing", "details": details}

    migration_facts = {}
    for name in MIGRATION_SQL_FILES:
        text = (SQL / name).read_text(encoding="utf-8")
        create_tables = len(re.findall(r"(?im)^CREATE TABLE\s+", text))
        owner_tables = len(re.findall(r"(?im)^ALTER TABLE\s+.+?\s+OWNER TO\s+", text))
        facts = {
            "warning_header": "candidate / not owner-approved" in text[:500] and "NOT an executable G1 migration" in text[:500],
            "begin_count": len(re.findall(r"(?im)^BEGIN;\s*$", text)),
            "commit_count": len(re.findall(r"(?im)^COMMIT;\s*$", text)),
            "create_table_count": create_tables,
            "alter_table_owner_count": owner_tables,
            "create_function_count": len(re.findall(r"(?im)^\s*CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+", text)),
            "create_or_replace_count": len(re.findall(r"(?i)CREATE\s+OR\s+REPLACE", text)),
            "table_owner_counts_match": create_tables == owner_tables,
        }
        facts["static_shape_ok"] = (
            facts["warning_header"]
            and facts["begin_count"] == 1
            and facts["commit_count"] == 1
            and facts["create_function_count"] == 0
            and facts["create_or_replace_count"] == 0
            and facts["table_owner_counts_match"]
        )
        migration_facts[name] = facts
        ok = ok and facts["static_shape_ok"]

    security_text = (SQL / "security_definer_api.sql").read_text(encoding="utf-8")
    blocks = function_blocks(security_text)
    names = [name for name, _ in blocks]
    public = sorted(set(names) - INTERNAL_HELPERS)
    helpers = sorted(set(names) & INTERNAL_HELPERS)
    function_failures = []
    for name, block in blocks:
        required_fragments = [
            "SECURITY DEFINER",
            "SET search_path",
            f"ALTER FUNCTION {name}(bytea) OWNER TO",
            f"REVOKE ALL ON FUNCTION {name}(bytea) FROM PUBLIC",
            "v29 G0 contract reference only",
        ]
        for fragment in required_fragments:
            if fragment not in block:
                function_failures.append({"function": name, "missing": fragment})
        search_match = re.search(r"SET\s+search_path\s*=\s*([^\n]+)", block, re.IGNORECASE)
        search_value = search_match.group(1).strip() if search_match else ""
        if not search_value or re.search(r"\bpublic\b", search_value, re.IGNORECASE):
            function_failures.append({"function": name, "bad_search_path": search_value})
        grant_count = len(re.findall(rf"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+{re.escape(name)}\(bytea\)\s+TO\s+", block, re.IGNORECASE))
        if name in INTERNAL_HELPERS and grant_count != 0:
            function_failures.append({"function": name, "problem": "internal helper has public GRANT EXECUTE"})
        if name not in INTERNAL_HELPERS and grant_count == 0:
            function_failures.append({"function": name, "problem": "public API entrypoint has no GRANT EXECUTE"})

    all_sql = "\n".join((SQL / name).read_text(encoding="utf-8") for name in SQL_FILES if name.endswith(".sql"))
    exec_lifecycle_fk_problems = []
    for migration_name in MIGRATION_SQL_FILES:
        migration_text = (SQL / migration_name).read_text(encoding="utf-8")
        for table_match in re.finditer(r"(?ims)^CREATE TABLE\s+(v29_exec\.[^\s(]+)\s*\(.*?^\);", migration_text):
            table_name, table_body = table_match.group(1), table_match.group(0)
            for referenced in re.findall(r"REFERENCES\s+(v29_cordis\.(?:effects|runs|episodes|fibers))\b", table_body, re.IGNORECASE):
                exec_lifecycle_fk_problems.append({"table": table_name, "references": referenced, "file": migration_name})
    forbidden_facts = {
        "create_schema_v29_session": bool(re.search(r"(?i)CREATE\s+SCHEMA\s+v29_session\b", all_sql)),
        "fakeledger_object_definition": bool(re.search(r"(?im)^CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*fakeledger", all_sql)),
        "exec_to_cordis_lifecycle_foreign_keys": exec_lifecycle_fk_problems,
        "permit_object_definition": bool(re.search(r"(?im)^CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*permit", all_sql)),
    }
    security_facts = {
        "create_function_total": len(blocks),
        "public_api_entrypoints": len(public),
        "internal_helpers": helpers,
        "helper_names_exact": helpers == sorted(INTERNAL_HELPERS),
        "all_functions_bytea_envelope_shape": len(blocks) == len(re.findall(r"(?im)^CREATE FUNCTION\s+", security_text)),
        "function_failures": function_failures,
    }
    security_ok = (
        len(blocks) == 34
        and len(public) == 32
        and helpers == sorted(INTERNAL_HELPERS)
        and not function_failures
        and security_facts["all_functions_bytea_envelope_shape"]
    )
    forbidden_ok = not any(forbidden_facts.values())
    ok = ok and security_ok and forbidden_ok
    details.update({
        "migrations": migration_facts,
        "security_definer_api": security_facts,
        "forbidden_shape_facts": forbidden_facts,
    })
    return {
        "status": "pass" if ok else "fail",
        "summary": (
            f"security_definer_api.sql has {len(blocks)} CREATE FUNCTION statements: "
            f"{len(public)} public API entrypoints plus {len(helpers)} internal helpers; static migration checks "
            + ("pass" if ok else "fail")
        ),
        "details": details,
    }


def collect_digests():
    result = {"contracts": {}, "reviews": {}, "vectors": {}, "sql": {}}
    for path in CONTRACT_DOCS:
        result["contracts"][path] = sha256_file(ROOT / path)
    for path in REVIEW_DOCS:
        result["reviews"][path] = sha256_file(ROOT / path)
    for path in [VECTORS / "manifest.json"] + [VECTORS / name for name in ["README.md"] + VECTOR_FAMILY_FILES] + [VECTORS / "schema/v29-g0-vector-file-v1.schema.json", VECTORS / "schema/v29-g0-vector-manifest-v1.schema.json"]:
        result["vectors"][rel(path)] = sha256_file(path)
    for name in SQL_FILES:
        path = SQL / name
        result["sql"][rel(path)] = sha256_file(path)
    result["cbor_profile"] = {CBOR_PROFILE: sha256_file(ROOT / CBOR_PROFILE)}
    result["cbor_vectors"] = {CBOR_VECTOR_MANIFEST: sha256_file(ROOT / CBOR_VECTOR_MANIFEST)}
    for path in CBOR_VECTOR_FILES:
        result["cbor_vectors"][path] = sha256_file(ROOT / path)
    result["freeze_index_excluded_from_freeze_inventory"] = {
        "path": rel(FREEZE),
        "sha256": sha256_file(FREEZE) if FREEZE.is_file() else None,
    }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-summary", action="store_true", help=f"write {DEFAULT_SUMMARY}")
    parser.add_argument("--summary-path", default=str(DEFAULT_SUMMARY))
    args = parser.parse_args()

    json_check, parsed_json = check_json_artifacts()
    manifest = parsed_json.get("manifest.json", {})
    families = {name: parsed_json.get(name, {}) for name in VECTOR_FAMILY_FILES}
    checks = {
        "json_validity_and_encoding": json_check,
        "manifest_file_digests": check_manifest_file_digests(manifest),
        "vector_coverage": check_vector_coverage(manifest, families),
        "vector_digests_and_invariants": check_vector_digests_and_invariants(manifest, families),
        "vector_schema_contract": check_vector_schema_contract(parsed_json.get("schema/v29-g0-vector-file-v1.schema.json", {})),
        "freeze_index_digests": check_freeze_index(),
        "cbor_profile_artifacts": check_cbor_profile_artifacts(),
        "sql_static_artifacts": check_sql_artifacts(),
    }
    overall = all(check["status"] == "pass" for check in checks.values())
    summary = {
        "schema_version": "v29-g0-validation-v1",
        "artifact_class": "validation_support_not_freeze_contract",
        "owner_signed": False,
        "overall_status": "pass" if overall else "fail",
        "command": "python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary",
        "scope": [
            "JSON syntax and deterministic encoding",
            "manifest-listed file existence and SHA-256 digests",
            "vector-ID coverage against the five contract documents",
            "per-vector SHA-256 digests, exact five-entry executable closed-set invariants, golden provenance, non-executable invariants for the other 43 entries, and vector schema contract consistency",
            "freeze-index artifact coverage and SHA-256 digests, with the freeze index excluded from itself",
            "CBOR profile contract digest, vector manifest file/corpus digests, 199-case corpus counts, error-category coverage, and the test-only synthetic-envelope declaration",
            "static SQL file existence, migration-shape, SECURITY DEFINER, privilege, and forbidden-shape checks",
        ],
        "not_validated": [
            "PostgreSQL parsing or execution of SQL",
            "migration execution",
            "runtime vector execution or gate pass",
            "CBOR corpus execution against the Python/Rust implementations (covered by v29/tests/test_g5_cbor_profile.py)",
            "owner approval",
            "vendored V25 per-file digest closure",
        ],
        "checks": checks,
        "digests": collect_digests(),
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.write_summary:
        path = Path(args.summary_path)
        path.write_text(text, encoding="utf-8")
    print(f"overall_status={summary['overall_status']}")
    for name, check in checks.items():
        print(f"{name}: {check['status']}: {check['summary']}")
    if args.write_summary:
        print(f"summary_path={Path(args.summary_path).relative_to(ROOT).as_posix()}")
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
