#!/usr/bin/env python3
"""Offline E4a V24 neutral/fixture seam conformance checker.

This checker is deliberately dependency-free. It validates strict JSON manually,
checks the ten closed E4A-SEAM fixture vectors, evaluates the neutral seam
mapping rules, runs in-memory negative mutations, and writes canonical
manifest/receipt/coverage artifacts. It performs no database, network, provider,
V24 worker, or plugin I/O.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

MANIFEST_SCHEMA_VERSION = "v25-conformance-manifest-v1"
RECEIPT_SCHEMA_VERSION = "v25-conformance-receipt-v1"
COVERAGE_SCHEMA_VERSION = "v25-conformance-coverage-v1"
VECTOR_DIGEST_DOMAIN = b"v25.vector.v1\0"
DESIGN_PATH = "docs/designs/v25-external-execution-core-design-2026-12-06.md"
PLAN_REF = "docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md#e4a"
REQUIREMENT_ID = "R-SEAM-V24"
MILESTONE = "E4a"

EXPECTED_VECTOR_IDS = tuple(f"E4A-SEAM-{index:03d}" for index in range(1, 11))
EXPECTED_VECTOR_ID_SET = frozenset(EXPECTED_VECTOR_IDS)
VECTOR_ID_RE = re.compile(r"^E[1234][AB]?-[A-Z0-9]+-[0-9]{3}$")
RUN_ID_RE = re.compile(r"^E[1234][AB]?-[0-9]{8}T[0-9]{6}Z-[a-z0-9][a-z0-9-]{0,63}$")
RFC3339_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
REQUIREMENT_RE = re.compile(r"^R-[A-Z0-9]+(?:-[A-Z0-9]+)*$")
SAFE_INTEGER_MAX = 9_007_199_254_740_991
SAFE_INTEGER_MIN = -SAFE_INTEGER_MAX

MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_JSON_DEPTH = 128
MAX_OBJECT_KEYS = 4096
MAX_TOTAL_KEYS = 65_536

OUTCOME_MAPPINGS = {
    "responded_ok": ("responded_ok", "success"),
    "responded_error": ("responded_error", "failure"),
    "send_uncertain": ("uncertain", "unknown"),
    "known_not_sent": ("not_sent", "no_uniform_precise_terminal"),
}

FINAL_OUTCOMES = {
    "E4A-SEAM-001": "responded_ok",
    "E4A-SEAM-002": "responded_error",
    "E4A-SEAM-003": "uncertain",
    "E4A-SEAM-004": "not_sent",
    "E4A-SEAM-005": "responded_ok",
    "E4A-SEAM-006": "responded_ok",
    "E4A-SEAM-007": "unsupported",
    "E4A-SEAM-008": "unsupported",
    "E4A-SEAM-009": "neutral",
    "E4A-SEAM-010": "unsupported",
}

VECTOR_RULES = {
    "E4A-SEAM-001": ("outcome_mapping",),
    "E4A-SEAM-002": ("outcome_mapping",),
    "E4A-SEAM-003": ("outcome_mapping",),
    "E4A-SEAM-004": ("outcome_mapping",),
    "E4A-SEAM-005": ("debt_orthogonal",),
    "E4A-SEAM-006": ("outcome_mapping", "stderr_difference"),
    "E4A-SEAM-007": ("meta_cases",),
    "E4A-SEAM-008": ("operation_support",),
    "E4A-SEAM-009": ("frame_args",),
    "E4A-SEAM-010": ("adapter_gap",),
}

SECRET_MARKERS = (
    "begin private key",
    "bearer ",
    "sk-",
    "xoxb-",
    "deepseek_api_key",
    "openai_api_key",
    "pgpassword",
    "authorization\":",
)


class CheckFailure(Exception):
    """A bounded checker rejection. The text must not contain raw secrets."""


def fail(context: str, detail: str) -> None:
    raise CheckFailure(f"{context}: {detail}")


def is_json_int(value: Any) -> bool:
    return type(value) is int and SAFE_INTEGER_MIN <= value <= SAFE_INTEGER_MAX


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def vector_digest_hex(canonical_entry_bytes: bytes) -> str:
    return hashlib.sha256(VECTOR_DIGEST_DOMAIN + canonical_entry_bytes).hexdigest()


def validate_string_text(value: str, context: str) -> None:
    for char in value:
        codepoint = ord(char)
        if 0xD800 <= codepoint <= 0xDFFF:
            fail(context, "lone surrogate is not valid strict JSON text")


def validate_json_bounds(value: Any, context: str) -> None:
    total_keys = 0

    def walk(item: Any, depth: int, item_context: str) -> None:
        nonlocal total_keys
        if isinstance(item, dict):
            if depth > MAX_JSON_DEPTH:
                fail(item_context, "depth limit exceeded")
            if len(item) > MAX_OBJECT_KEYS:
                fail(item_context, "object key limit exceeded")
            total_keys += len(item)
            if total_keys > MAX_TOTAL_KEYS:
                fail(item_context, "total key limit exceeded")
            for key, child in item.items():
                if type(key) is not str:
                    fail(item_context, "object key is not a string")
                validate_string_text(key, f"{item_context}.key")
                walk(child, depth + 1, item_context)
        elif isinstance(item, list):
            if depth > MAX_JSON_DEPTH:
                fail(item_context, "depth limit exceeded")
            for child in item:
                walk(child, depth + 1, item_context)
        elif type(item) is str:
            validate_string_text(item, item_context)
        elif type(item) is int:
            if not is_json_int(item):
                fail(item_context, "integer outside safe integer range")
        elif item is None or type(item) is bool:
            return
        else:
            fail(item_context, f"unsupported JSON value type {type(item).__name__}")

    walk(value, 1, context)


def parse_strict_json(data: bytes, context: str) -> Any:
    if len(data) > MAX_JSON_BYTES:
        fail(context, "byte limit exceeded")
    if data.startswith(b"\xef\xbb\xbf"):
        fail(context, "byte order mark")
    if not data:
        fail(context, "empty input")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        fail(context, "invalid utf-8")

    def parse_integer(raw: str) -> int:
        if raw == "-0":
            raise ValueError("negative zero")
        value = int(raw, 10)
        if not is_json_int(value):
            raise ValueError("unsafe integer")
        return value

    def reject_float(raw: str) -> None:
        raise ValueError(f"float or exponent rejected: {raw}")

    def reject_constant(raw: str) -> None:
        raise ValueError(f"invalid constant rejected: {raw}")

    def object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        keys = [key for key, _ in pairs]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate object key")
        return dict(pairs)

    try:
        value = json.loads(
            text,
            parse_int=parse_integer,
            parse_float=reject_float,
            parse_constant=reject_constant,
            object_pairs_hook=object_without_duplicates,
        )
    except (json.JSONDecodeError, ValueError, RecursionError) as exc:
        fail(context, f"strict JSON invalid ({exc.__class__.__name__})")
    validate_json_bounds(value, context)
    return value


def escape_canonical_string(value: str) -> str:
    output = ['"']
    hex_digits = "0123456789abcdef"
    for char in value:
        codepoint = ord(char)
        if char == '"':
            output.append('\\"')
        elif char == "\\":
            output.append("\\\\")
        elif char == "\b":
            output.append("\\b")
        elif char == "\t":
            output.append("\\t")
        elif char == "\n":
            output.append("\\n")
        elif char == "\f":
            output.append("\\f")
        elif char == "\r":
            output.append("\\r")
        elif codepoint < 0x20:
            output.append("\\u00" + hex_digits[codepoint >> 4] + hex_digits[codepoint & 0x0F])
        elif 0xD800 <= codepoint <= 0xDFFF:
            fail("canonical JSON", "lone surrogate")
        else:
            output.append(char)
    output.append('"')
    return "".join(output)


def canonical_json_text(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if type(value) is int:
        if not is_json_int(value):
            fail("canonical JSON", "integer outside safe integer range")
        return str(value)
    if type(value) is str:
        return escape_canonical_string(value)
    if isinstance(value, list):
        return "[" + ",".join(canonical_json_text(item) for item in value) + "]"
    if isinstance(value, dict):
        pieces = []
        for key in sorted(value.keys()):
            if type(key) is not str:
                fail("canonical JSON", "object key is not a string")
            pieces.append(escape_canonical_string(key) + ":" + canonical_json_text(value[key]))
        return "{" + ",".join(pieces) + "}"
    fail("canonical JSON", f"unsupported JSON value type {type(value).__name__}")


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json_text(value).encode("utf-8")


def reject_sensitive_markers(data: bytes, context: str) -> None:
    lowered = data.decode("utf-8", errors="ignore").lower()
    for marker in SECRET_MARKERS:
        if marker in lowered:
            fail(context, "forbidden secret/provider marker")


def read_file_bytes(path: str | Path, context: str) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        fail(context, f"cannot read {path}: {exc.__class__.__name__}")


def write_canonical_artifact(path: str | Path, value: Any) -> bytes:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(target.parent, 0o700)
    except OSError:
        pass
    data = canonical_json_bytes(value)
    reject_sensitive_markers(data, "conformance artifact")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(target, flags, 0o600)
    try:
        os.write(fd, data)
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    mode = stat.S_IMODE(target.stat().st_mode)
    if mode != 0o600:
        fail("artifact security", f"{target} mode is {mode:o}, expected 600")
    return data


def exact_keys(value: dict[str, Any], expected: set[str], context: str) -> None:
    actual = set(value.keys())
    if actual != expected:
        fail(context, f"key closure mismatch actual={sorted(actual)} expected={sorted(expected)}")


def require_object(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        fail(context, "must be an object")
    return value


def require_array(value: Any, context: str) -> list[Any]:
    if not isinstance(value, list):
        fail(context, "must be an array")
    return value


def require_string(value: Any, context: str) -> str:
    if type(value) is not str:
        fail(context, "must be a string")
    validate_string_text(value, context)
    return value


def require_bool(value: Any, context: str) -> bool:
    if type(value) is not bool:
        fail(context, "must be a boolean")
    return value


def require_non_negative_int(value: Any, context: str) -> int:
    if type(value) is not int or not (0 <= value <= SAFE_INTEGER_MAX):
        fail(context, "must be a non-negative safe integer")
    return value


def require_hex64(value: Any, context: str) -> str:
    text = require_string(value, context)
    if not HEX64_RE.fullmatch(text):
        fail(context, "must be lowercase hex64")
    return text


def string_array(value: Any, context: str, non_empty: bool = False) -> list[str]:
    items = require_array(value, context)
    if non_empty and not items:
        fail(context, "must be non-empty")
    return [require_string(item, f"{context}[{index}]") for index, item in enumerate(items)]


def no_duplicate_strings(items: list[str], context: str) -> None:
    if len(set(items)) != len(items):
        fail(context, "contains duplicate strings")


def validate_path_digest(value: Any, context: str, expected_bytes: bytes | None = None) -> tuple[str, str]:
    obj = require_object(value, context)
    exact_keys(obj, {"path", "sha256"}, context)
    path = require_string(obj.get("path"), f"{context}.path")
    digest = require_hex64(obj.get("sha256"), f"{context}.sha256")
    if not path:
        fail(f"{context}.path", "must be non-empty")
    if expected_bytes is not None:
        actual = sha256_hex(expected_bytes)
        if digest != actual:
            fail(context, f"sha256 mismatch pinned={digest} actual={actual}")
    return path, digest


def vector_without_digest(entry: dict[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(entry)
    copied.pop("vector_digest", None)
    return copied


def compute_vector_digest(entry: dict[str, Any]) -> str:
    return vector_digest_hex(canonical_json_bytes(vector_without_digest(entry)))


def validate_faults(value: Any, context: str) -> None:
    faults = require_array(value, context)
    for index, fault in enumerate(faults):
        fault_context = f"{context}[{index}]"
        obj = require_object(fault, fault_context)
        exact_keys(obj, {"at", "action", "args"}, fault_context)
        require_string(obj.get("at"), f"{fault_context}.at")
        require_string(obj.get("action"), f"{fault_context}.action")
        require_object(obj.get("args"), f"{fault_context}.args")


def validate_vector_entry(entry: Any, context: str, require_digest: bool = True) -> dict[str, Any]:
    obj = require_object(entry, context)
    expected_keys = {
        "vector_id",
        "title",
        "kind",
        "harness",
        "requirement_ids",
        "faults",
        "expected",
    }
    if require_digest:
        expected_keys.add("vector_digest")
    elif "vector_digest" in obj:
        expected_keys.add("vector_digest")
    exact_keys(obj, expected_keys, context)

    vector_id = require_string(obj.get("vector_id"), f"{context}.vector_id")
    if not VECTOR_ID_RE.fullmatch(vector_id):
        fail(f"{context}.vector_id", "does not match closed vector id shape")
    title = require_string(obj.get("title"), f"{context}.title")
    title_bytes = len(title.encode("utf-8"))
    if not (1 <= title_bytes <= 160) or any(ord(char) < 0x20 or ord(char) == 0x7F for char in title):
        fail(f"{context}.title", "must be 1..160 UTF-8 bytes without control characters")
    kind = require_string(obj.get("kind"), f"{context}.kind")
    if kind not in {"positive", "negative", "fault", "recovery", "seam"}:
        fail(f"{context}.kind", "invalid kind")
    harness = require_string(obj.get("harness"), f"{context}.harness")
    if harness not in {"core_fake", "process_fixture", "owner_crash", "v24_neutral_fixture", "v26_gate_review"}:
        fail(f"{context}.harness", "invalid harness")
    requirement_ids = string_array(obj.get("requirement_ids"), f"{context}.requirement_ids", True)
    no_duplicate_strings(requirement_ids, f"{context}.requirement_ids")
    for requirement in requirement_ids:
        if not REQUIREMENT_RE.fullmatch(requirement):
            fail(f"{context}.requirement_ids", f"invalid requirement id {requirement}")
    validate_faults(obj.get("faults"), f"{context}.faults")

    expected = require_object(obj.get("expected"), f"{context}.expected")
    for key in ("final_outcome", "terminal_state", "external_io_count", "retry_count"):
        if key not in expected:
            fail(f"{context}.expected", f"missing required key {key}")
    require_string(expected.get("final_outcome"), f"{context}.expected.final_outcome")
    require_string(expected.get("terminal_state"), f"{context}.expected.terminal_state")
    require_non_negative_int(expected.get("external_io_count"), f"{context}.expected.external_io_count")
    require_non_negative_int(expected.get("retry_count"), f"{context}.expected.retry_count")

    computed = compute_vector_digest(obj)
    embedded = obj.get("vector_digest")
    if require_digest or embedded is not None:
        embedded_text = require_hex64(embedded, f"{context}.vector_digest")
        if embedded_text != computed:
            fail(f"{context}.vector_digest", f"digest mismatch embedded={embedded_text} computed={computed}")
    return obj


def load_vector_file(data: bytes) -> list[dict[str, Any]]:
    value = parse_strict_json(data, "vector file")
    entries = require_array(value, "vector file")
    if not entries:
        fail("vector file", "must be a non-empty array")
    vectors = [validate_vector_entry(entry, f"vector[{index}]") for index, entry in enumerate(entries)]
    ids = [vector["vector_id"] for vector in vectors]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        fail("vector file", "entries must be sorted by vector_id UTF-8 byte order and unique")
    return vectors


def validate_closed_vector_set(vectors: list[dict[str, Any]]) -> None:
    actual = {vector["vector_id"] for vector in vectors}
    if actual != EXPECTED_VECTOR_ID_SET:
        missing = sorted(EXPECTED_VECTOR_ID_SET - actual)
        unexpected = sorted(actual - EXPECTED_VECTOR_ID_SET)
        fail("vector closed set", f"missing={missing} unexpected={unexpected}")
    if len(vectors) != len(EXPECTED_VECTOR_IDS):
        fail("vector closed set", "must contain exactly ten E4A-SEAM vectors")


def validate_manifest(value: Any, design_bytes: bytes, vector_bytes: bytes, vectors: list[dict[str, Any]]) -> None:
    obj = require_object(value, "manifest")
    exact_keys(obj, {"schema_version", "milestone", "design", "vector_file", "vectors", "coverage_requirements"}, "manifest")
    if require_string(obj.get("schema_version"), "manifest.schema_version") != MANIFEST_SCHEMA_VERSION:
        fail("manifest.schema_version", "mismatch")
    if require_string(obj.get("milestone"), "manifest.milestone") != MILESTONE:
        fail("manifest.milestone", "must be E4a")
    validate_path_digest(obj.get("design"), "manifest.design", design_bytes)
    validate_path_digest(obj.get("vector_file"), "manifest.vector_file", vector_bytes)
    requirements = string_array(obj.get("coverage_requirements"), "manifest.coverage_requirements", True)
    no_duplicate_strings(requirements, "manifest.coverage_requirements")
    if requirements != [REQUIREMENT_ID]:
        fail("manifest.coverage_requirements", "E4a must cover exactly R-SEAM-V24")
    entries = require_array(obj.get("vectors"), "manifest.vectors")
    if len(entries) != len(vectors):
        fail("manifest.vectors", "count does not match pinned vector file")
    validated_entries = [validate_vector_entry(entry, f"manifest vector[{index}]") for index, entry in enumerate(entries)]
    if validated_entries != vectors:
        fail("manifest.vectors", "content does not match pinned vector file")
    validate_closed_vector_set(validated_entries)


def validate_receipt(value: Any, manifest_bytes: bytes, vector_bytes: bytes) -> None:
    obj = require_object(value, "receipt")
    exact_keys(
        obj,
        {
            "schema_version",
            "milestone",
            "run_id",
            "started_at",
            "finished_at",
            "manifest",
            "vector_file",
            "command",
            "environment",
            "counts",
            "results",
            "verdict",
            "redaction",
        },
        "receipt",
    )
    if require_string(obj.get("schema_version"), "receipt.schema_version") != RECEIPT_SCHEMA_VERSION:
        fail("receipt.schema_version", "mismatch")
    if require_string(obj.get("milestone"), "receipt.milestone") != MILESTONE:
        fail("receipt.milestone", "must be E4a")
    run_id = require_string(obj.get("run_id"), "receipt.run_id")
    if not RUN_ID_RE.fullmatch(run_id):
        fail("receipt.run_id", "invalid closed run id shape")
    for key in ("started_at", "finished_at"):
        timestamp = require_string(obj.get(key), f"receipt.{key}")
        if not RFC3339_UTC_RE.fullmatch(timestamp):
            fail(f"receipt.{key}", "must be fixed RFC3339 UTC Z shape")
    validate_path_digest(obj.get("manifest"), "receipt.manifest", manifest_bytes)
    validate_path_digest(obj.get("vector_file"), "receipt.vector_file", vector_bytes)
    command = string_array(obj.get("command"), "receipt.command", True)
    if any(not part for part in command):
        fail("receipt.command", "entries must be non-empty")

    environment = require_object(obj.get("environment"), "receipt.environment")
    env_keys = set(environment.keys())
    if not {"os", "arch", "rustc", "cargo"}.issubset(env_keys) or not env_keys.issubset({"os", "arch", "rustc", "cargo", "python"}):
        fail("receipt.environment", "key closure invalid")
    for key, item in environment.items():
        require_string(item, f"receipt.environment.{key}")

    counts = require_object(obj.get("counts"), "receipt.counts")
    exact_keys(counts, {"total", "pass", "fail", "missing", "not_applicable"}, "receipt.counts")
    count_values = {key: require_non_negative_int(counts.get(key), f"receipt.counts.{key}") for key in counts}
    if count_values["total"] != count_values["pass"] + count_values["fail"] + count_values["missing"] + count_values["not_applicable"]:
        fail("receipt.counts", "total must equal status sum")

    results = require_array(obj.get("results"), "receipt.results")
    if len(results) != count_values["total"]:
        fail("receipt.results", "length must equal counts.total")
    result_ids: list[str] = []
    all_pass = True
    for index, result in enumerate(results):
        context = f"receipt result[{index}]"
        result_obj = require_object(result, context)
        exact_keys(result_obj, {"vector_id", "status", "elapsed_ms", "external_io_count", "retry_count", "evidence_refs", "error"}, context)
        vector_id = require_string(result_obj.get("vector_id"), f"{context}.vector_id")
        if not VECTOR_ID_RE.fullmatch(vector_id):
            fail(f"{context}.vector_id", "invalid")
        status = require_string(result_obj.get("status"), f"{context}.status")
        if status not in {"pass", "fail", "missing", "not_applicable"}:
            fail(f"{context}.status", "invalid")
        if status != "pass":
            all_pass = False
        require_non_negative_int(result_obj.get("elapsed_ms"), f"{context}.elapsed_ms")
        external_io_count = require_non_negative_int(result_obj.get("external_io_count"), f"{context}.external_io_count")
        retry_count = require_non_negative_int(result_obj.get("retry_count"), f"{context}.retry_count")
        if external_io_count != 0 or retry_count != 0:
            fail(context, "E4a static seam results must have zero external io and zero retries")
        string_array(result_obj.get("evidence_refs"), f"{context}.evidence_refs")
        error = result_obj.get("error")
        if error is not None:
            error_text = require_string(error, f"{context}.error")
            if len(error_text) > 256 or any(ord(char) < 0x20 for char in error_text):
                fail(f"{context}.error", "must be bounded safe classification")
        result_ids.append(vector_id)
    if result_ids != sorted(result_ids) or len(set(result_ids)) != len(result_ids):
        fail("receipt.results", "must be sorted and unique")
    if set(result_ids) != EXPECTED_VECTOR_ID_SET:
        fail("receipt.results", "must cover exactly the E4A-SEAM closed vector set")
    verdict = require_string(obj.get("verdict"), "receipt.verdict")
    if verdict not in {"pass_green", "fail", "incomplete"}:
        fail("receipt.verdict", "invalid")
    if verdict == "pass_green" and not (count_values["fail"] == 0 and count_values["missing"] == 0 and all_pass):
        fail("receipt.verdict", "pass_green requires zero fail/missing and all results pass")

    redaction = require_object(obj.get("redaction"), "receipt.redaction")
    exact_keys(redaction, {"secrets", "provider_content", "raw_prompt"}, "receipt.redaction")
    for key in ("secrets", "provider_content", "raw_prompt"):
        if redaction.get(key) != "excluded":
            fail("receipt.redaction", "constants invalid")


def validate_coverage(value: Any, manifest_bytes: bytes, receipt_bytes: bytes) -> None:
    obj = require_object(value, "coverage")
    exact_keys(obj, {"schema_version", "milestone", "manifest", "receipt", "rows", "totals", "verdict"}, "coverage")
    if require_string(obj.get("schema_version"), "coverage.schema_version") != COVERAGE_SCHEMA_VERSION:
        fail("coverage.schema_version", "mismatch")
    if require_string(obj.get("milestone"), "coverage.milestone") != MILESTONE:
        fail("coverage.milestone", "must be E4a")
    validate_path_digest(obj.get("manifest"), "coverage.manifest", manifest_bytes)
    validate_path_digest(obj.get("receipt"), "coverage.receipt", receipt_bytes)
    rows = require_array(obj.get("rows"), "coverage.rows")
    if not rows:
        fail("coverage.rows", "must be non-empty")
    covered = missing = not_applicable = 0
    row_requirements: list[str] = []
    for index, row in enumerate(rows):
        context = f"coverage row[{index}]"
        row_obj = require_object(row, context)
        exact_keys(row_obj, {"requirement_id", "design_ref", "vector_ids", "status", "evidence_refs", "notes"}, context)
        requirement_id = require_string(row_obj.get("requirement_id"), f"{context}.requirement_id")
        if not REQUIREMENT_RE.fullmatch(requirement_id):
            fail(f"{context}.requirement_id", "invalid")
        row_requirements.append(requirement_id)
        require_string(row_obj.get("design_ref"), f"{context}.design_ref")
        vector_ids = string_array(row_obj.get("vector_ids"), f"{context}.vector_ids")
        no_duplicate_strings(vector_ids, f"{context}.vector_ids")
        status = require_string(row_obj.get("status"), f"{context}.status")
        if status == "covered":
            if not vector_ids:
                fail(context, "covered row requires at least one vector id")
            covered += 1
        elif status == "missing":
            missing += 1
        elif status == "not_applicable":
            not_applicable += 1
        else:
            fail(f"{context}.status", "invalid")
        string_array(row_obj.get("evidence_refs"), f"{context}.evidence_refs")
        notes = require_string(row_obj.get("notes"), f"{context}.notes")
        if len(notes.encode("utf-8")) > 512:
            fail(f"{context}.notes", "exceeds 512 UTF-8 bytes")
    if row_requirements != sorted(row_requirements) or len(set(row_requirements)) != len(row_requirements):
        fail("coverage.rows", "must be sorted and unique")
    totals = require_object(obj.get("totals"), "coverage.totals")
    exact_keys(totals, {"covered", "missing", "not_applicable"}, "coverage.totals")
    if (
        require_non_negative_int(totals.get("covered"), "coverage.totals.covered") != covered
        or require_non_negative_int(totals.get("missing"), "coverage.totals.missing") != missing
        or require_non_negative_int(totals.get("not_applicable"), "coverage.totals.not_applicable") != not_applicable
    ):
        fail("coverage.totals", "do not match rows")
    verdict = require_string(obj.get("verdict"), "coverage.verdict")
    if verdict not in {"complete", "incomplete"}:
        fail("coverage.verdict", "invalid")
    if verdict == "complete" and missing != 0:
        fail("coverage.verdict", "complete cannot have missing rows")
    if row_requirements != [REQUIREMENT_ID]:
        fail("coverage.rows", "E4a must contain exactly the R-SEAM-V24 row")
    row_obj = require_object(rows[0], "coverage row[0]")
    if set(row_obj.get("vector_ids", [])) != EXPECTED_VECTOR_ID_SET or row_obj.get("status") != "covered":
        fail("coverage.rows", "R-SEAM-V24 must be covered by all ten passing seam vectors")


def require_exact_value(actual: Any, expected: Any, context: str) -> None:
    if actual != expected:
        fail(context, f"expected {expected!r} actual {actual!r}")


def validate_string_set(actual: Any, required: set[str], context: str) -> None:
    items = string_array(actual, context, True)
    no_duplicate_strings(items, context)
    if set(items) != required:
        fail(context, f"required={sorted(required)} actual={sorted(items)}")


def validate_outcome_mapping(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.outcome_mapping"
    exact_keys(
        assertion,
        {"rule", "v25_outcome", "neutral_outcome", "v24_logical_class", "mapping_class", "preconditions", "forbidden_inferences"},
        context,
    )
    v25_outcome = require_string(assertion.get("v25_outcome"), f"{context}.v25_outcome")
    if v25_outcome not in OUTCOME_MAPPINGS:
        fail(f"{context}.v25_outcome", "outside closed V25 outcome set")
    expected_neutral, expected_v24 = OUTCOME_MAPPINGS[v25_outcome]
    require_exact_value(require_string(assertion.get("neutral_outcome"), f"{context}.neutral_outcome"), expected_neutral, f"{context}.neutral_outcome")
    require_exact_value(require_string(assertion.get("v24_logical_class"), f"{context}.v24_logical_class"), expected_v24, f"{context}.v24_logical_class")
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "neutral", f"{context}.mapping_class")
    preconditions = string_array(assertion.get("preconditions"), f"{context}.preconditions", True)
    no_duplicate_strings(preconditions, f"{context}.preconditions")
    forbidden = string_array(assertion.get("forbidden_inferences"), f"{context}.forbidden_inferences", True)
    no_duplicate_strings(forbidden, f"{context}.forbidden_inferences")
    required_forbidden = {
        "no_physical_v24_effect_or_table_reuse",
        "no_byte_parity_or_shadow_compatibility",
        "no_ui_or_provider_compatibility",
    }
    if not required_forbidden.issubset(set(forbidden)):
        fail(f"{context}.forbidden_inferences", "missing mandatory physical/parity isolation inferences")
    if v25_outcome == "send_uncertain" and "cannot_infer_external_action_did_not_happen" not in forbidden:
        fail(f"{context}.forbidden_inferences", "send_uncertain must forbid inferring non-occurrence")
    if v25_outcome == "known_not_sent" and "cannot_map_to_success_failure_or_unknown" not in forbidden:
        fail(f"{context}.forbidden_inferences", "known_not_sent must forbid silent outcome collapse")


def validate_debt_orthogonal(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.debt_orthogonal"
    exact_keys(assertion, {"rule", "base_v25_outcome", "neutral_outcome", "manual_debt", "residual_debt", "mapping_class"}, context)
    base = require_string(assertion.get("base_v25_outcome"), f"{context}.base_v25_outcome")
    require_exact_value(base, "responded_ok", f"{context}.base_v25_outcome")
    require_exact_value(require_string(assertion.get("neutral_outcome"), f"{context}.neutral_outcome"), "responded_ok", f"{context}.neutral_outcome")
    require_exact_value(require_bool(assertion.get("manual_debt"), f"{context}.manual_debt"), True, f"{context}.manual_debt")
    require_exact_value(require_bool(assertion.get("residual_debt"), f"{context}.residual_debt"), True, f"{context}.residual_debt")
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "neutral", f"{context}.mapping_class")


def validate_stderr_difference(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.stderr_difference"
    exact_keys(
        assertion,
        {"rule", "same_observation", "v24_classification", "v25_classification", "v25_valid_response", "mapping_class", "required_annotation"},
        context,
    )
    require_exact_value(require_bool(assertion.get("same_observation"), f"{context}.same_observation"), True, f"{context}.same_observation")
    require_exact_value(require_string(assertion.get("v24_classification"), f"{context}.v24_classification"), "unknown", f"{context}.v24_classification")
    require_exact_value(require_string(assertion.get("v25_classification"), f"{context}.v25_classification"), "responded_ok", f"{context}.v25_classification")
    require_exact_value(require_bool(assertion.get("v25_valid_response"), f"{context}.v25_valid_response"), True, f"{context}.v25_valid_response")
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "unsupported", f"{context}.mapping_class")
    require_exact_value(require_string(assertion.get("required_annotation"), f"{context}.required_annotation"), "stderr_truncated", f"{context}.required_annotation")


def v24_transport_meta_accepts(meta: Any) -> bool:
    return isinstance(meta, dict)


def v25_profile_meta_accepts(meta: Any) -> bool:
    if not isinstance(meta, dict):
        return False
    if not meta:
        return True
    if set(meta.keys()) != {"wall_ms"}:
        return False
    value = meta["wall_ms"]
    return type(value) is int and 0 <= value <= SAFE_INTEGER_MAX


def validate_meta_cases(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.meta_cases"
    exact_keys(assertion, {"rule", "mapping_class", "subset_direction", "cases"}, context)
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "unsupported", f"{context}.mapping_class")
    require_exact_value(
        require_string(assertion.get("subset_direction"), f"{context}.subset_direction"),
        "v25_valid_meta_is_v24_transport_compatible_one_way",
        f"{context}.subset_direction",
    )
    cases = require_array(assertion.get("cases"), f"{context}.cases")
    if len(cases) < 4:
        fail(f"{context}.cases", "must include positive and negative meta cases")
    names: set[str] = set()
    saw_exact_subset_positive = False
    saw_incompatible_object = False
    for index, case in enumerate(cases):
        case_context = f"{context}.cases[{index}]"
        case_obj = require_object(case, case_context)
        exact_keys(case_obj, {"name", "meta", "v24_transport_accepts", "v25_profile_accepts"}, case_context)
        name = require_string(case_obj.get("name"), f"{case_context}.name")
        if name in names:
            fail(f"{case_context}.name", "duplicate")
        names.add(name)
        meta = case_obj.get("meta")
        expected_v24 = v24_transport_meta_accepts(meta)
        expected_v25 = v25_profile_meta_accepts(meta)
        require_exact_value(require_bool(case_obj.get("v24_transport_accepts"), f"{case_context}.v24_transport_accepts"), expected_v24, f"{case_context}.v24_transport_accepts")
        require_exact_value(require_bool(case_obj.get("v25_profile_accepts"), f"{case_context}.v25_profile_accepts"), expected_v25, f"{case_context}.v25_profile_accepts")
        if expected_v24 and expected_v25:
            saw_exact_subset_positive = True
        if expected_v24 and not expected_v25:
            saw_incompatible_object = True
    if not saw_exact_subset_positive or not saw_incompatible_object:
        fail(f"{context}.cases", "must demonstrate both exact one-way subset and incompatible object-meta")


def validate_operation_support(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.operation_support"
    exact_keys(assertion, {"rule", "mapping_class", "implicit_downgrade", "operations"}, context)
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "unsupported", f"{context}.mapping_class")
    require_exact_value(require_bool(assertion.get("implicit_downgrade"), f"{context}.implicit_downgrade"), False, f"{context}.implicit_downgrade")
    operations = require_array(assertion.get("operations"), f"{context}.operations")
    if len(operations) != 3:
        fail(f"{context}.operations", "must cover prepare/release/inspect exactly")
    actual_operations: list[str] = []
    for index, operation in enumerate(operations):
        operation_context = f"{context}.operations[{index}]"
        obj = require_object(operation, operation_context)
        exact_keys(obj, {"operation", "v24_supported", "v25_supported", "downgraded_to"}, operation_context)
        name = require_string(obj.get("operation"), f"{operation_context}.operation")
        actual_operations.append(name)
        require_exact_value(require_bool(obj.get("v24_supported"), f"{operation_context}.v24_supported"), True, f"{operation_context}.v24_supported")
        require_exact_value(require_bool(obj.get("v25_supported"), f"{operation_context}.v25_supported"), False, f"{operation_context}.v25_supported")
        if obj.get("downgraded_to") is not None:
            fail(f"{operation_context}.downgraded_to", "must be null; implicit downgrade is forbidden")
    require_exact_value(actual_operations, ["prepare", "release", "inspect"], f"{context}.operations")


def validate_frame_args(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.frame_args"
    exact_keys(
        assertion,
        {"rule", "v24_invoke_keys", "v25_invoke_keys", "key_closure_mapping", "args_mapping", "v24_args_rule", "v25_args_rule", "semantic_loss"},
        context,
    )
    expected_keys = ["v", "operation", "reservation", "tool", "args"]
    require_exact_value(string_array(assertion.get("v24_invoke_keys"), f"{context}.v24_invoke_keys", True), expected_keys, f"{context}.v24_invoke_keys")
    require_exact_value(string_array(assertion.get("v25_invoke_keys"), f"{context}.v25_invoke_keys", True), expected_keys, f"{context}.v25_invoke_keys")
    require_exact_value(require_string(assertion.get("key_closure_mapping"), f"{context}.key_closure_mapping"), "exact", f"{context}.key_closure_mapping")
    require_exact_value(require_string(assertion.get("args_mapping"), f"{context}.args_mapping"), "neutral", f"{context}.args_mapping")
    require_exact_value(require_string(assertion.get("v24_args_rule"), f"{context}.v24_args_rule"), "object_unconstrained_at_transport", f"{context}.v24_args_rule")
    require_exact_value(require_string(assertion.get("v25_args_rule"), f"{context}.v25_args_rule"), "descriptor_closed_input_required", f"{context}.v25_args_rule")
    validate_string_set(
        assertion.get("semantic_loss"),
        {
            "v24_args_arbitrary_object_not_v25_compatible",
            "v25_input_key_reserved_and_descriptor_closed",
            "v24_semantic_canonical_digest_not_v25_exact_wire_digest",
            "no_byte_parity",
        },
        f"{context}.semantic_loss",
    )


def validate_adapter_gap(assertion: dict[str, Any], vector_id: str) -> None:
    context = f"{vector_id}.adapter_gap"
    exact_keys(
        assertion,
        {"rule", "mapping_class", "v24_claim_token_fields", "v25_permit_fields", "v24_effect_states", "one_to_one_physical_mapping", "gap", "forbidden_inferences"},
        context,
    )
    require_exact_value(require_string(assertion.get("mapping_class"), f"{context}.mapping_class"), "unsupported", f"{context}.mapping_class")
    require_exact_value(
        string_array(assertion.get("v24_claim_token_fields"), f"{context}.v24_claim_token_fields", True),
        ["attempt", "fence", "owner"],
        f"{context}.v24_claim_token_fields",
    )
    require_exact_value(
        string_array(assertion.get("v25_permit_fields"), f"{context}.v25_permit_fields", True),
        ["record_digest", "captured_fence", "authorization_expiry", "consumed_boundary_id", "permit_id"],
        f"{context}.v25_permit_fields",
    )
    require_exact_value(
        string_array(assertion.get("v24_effect_states"), f"{context}.v24_effect_states", True),
        ["ready", "claimed", "succeeded", "failed", "unknown", "cancelled"],
        f"{context}.v24_effect_states",
    )
    require_exact_value(require_bool(assertion.get("one_to_one_physical_mapping"), f"{context}.one_to_one_physical_mapping"), False, f"{context}.one_to_one_physical_mapping")
    gap = require_string(assertion.get("gap"), f"{context}.gap")
    if "single-use" not in gap or "physical" not in gap:
        fail(f"{context}.gap", "must name single-use permit and physical mapping gap")
    validate_string_set(
        assertion.get("forbidden_inferences"),
        {
            "no_v24_effect_table_reuse",
            "no_claim_token_as_dispatch_permit",
            "no_dispatch_permit_serialization_or_restart_recovery",
            "no_worker_rewire",
            "no_production_adapter",
        },
        f"{context}.forbidden_inferences",
    )


def validate_seam_assertion(assertion: Any, vector_id: str) -> str:
    obj = require_object(assertion, f"{vector_id}.seam_assertion")
    rule = require_string(obj.get("rule"), f"{vector_id}.seam_assertion.rule")
    if rule == "outcome_mapping":
        validate_outcome_mapping(obj, vector_id)
    elif rule == "debt_orthogonal":
        validate_debt_orthogonal(obj, vector_id)
    elif rule == "stderr_difference":
        validate_stderr_difference(obj, vector_id)
    elif rule == "meta_cases":
        validate_meta_cases(obj, vector_id)
    elif rule == "operation_support":
        validate_operation_support(obj, vector_id)
    elif rule == "frame_args":
        validate_frame_args(obj, vector_id)
    elif rule == "adapter_gap":
        validate_adapter_gap(obj, vector_id)
    else:
        fail(f"{vector_id}.seam_assertion.rule", f"unknown rule {rule}")
    return rule


def validate_vector_semantics(vector: dict[str, Any]) -> None:
    vector_id = vector["vector_id"]
    context = f"{vector_id}.expected"
    expected = require_object(vector.get("expected"), context)
    exact_keys(expected, {"final_outcome", "terminal_state", "external_io_count", "retry_count", "seam_assertions"}, context)
    require_exact_value(expected.get("final_outcome"), FINAL_OUTCOMES[vector_id], f"{context}.final_outcome")
    require_exact_value(expected.get("terminal_state"), "SEAM_EVALUATED", f"{context}.terminal_state")
    require_exact_value(expected.get("external_io_count"), 0, f"{context}.external_io_count")
    require_exact_value(expected.get("retry_count"), 0, f"{context}.retry_count")
    assertions = require_array(expected.get("seam_assertions"), f"{context}.seam_assertions")
    actual_rules = [validate_seam_assertion(assertion, vector_id) for assertion in assertions]
    require_exact_value(actual_rules, list(VECTOR_RULES[vector_id]), f"{context}.seam_assertions")
    if vector_id in {"E4A-SEAM-001", "E4A-SEAM-002", "E4A-SEAM-003", "E4A-SEAM-004", "E4A-SEAM-006"}:
        outcome_assertion = assertions[0]
        expected_v25 = {
            "E4A-SEAM-001": "responded_ok",
            "E4A-SEAM-002": "responded_error",
            "E4A-SEAM-003": "send_uncertain",
            "E4A-SEAM-004": "known_not_sent",
            "E4A-SEAM-006": "responded_ok",
        }[vector_id]
        require_exact_value(outcome_assertion.get("v25_outcome"), expected_v25, f"{vector_id}.outcome_mapping.v25_outcome")


def validate_all_vector_semantics(vectors: list[dict[str, Any]]) -> None:
    validate_closed_vector_set(vectors)
    for vector in vectors:
        validate_vector_semantics(vector)


def with_fresh_vector_digest(entry: dict[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(entry)
    copied.pop("vector_digest", None)
    validate_vector_entry(copied, "vector template", require_digest=False)
    copied["vector_digest"] = compute_vector_digest(copied)
    validate_vector_entry(copied, "vector template")
    return copied


def refresh_vector_digests(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    refreshed = []
    for entry in vectors:
        copied = copy.deepcopy(entry)
        copied.pop("vector_digest", None)
        copied["vector_digest"] = compute_vector_digest(copied)
        refreshed.append(copied)
    return refreshed


def find_vector(vectors: list[dict[str, Any]], vector_id: str) -> dict[str, Any]:
    for vector in vectors:
        if vector["vector_id"] == vector_id:
            return vector
    raise KeyError(vector_id)


def mutation_wrong_outcome(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-001")["expected"]["seam_assertions"][0]["neutral_outcome"] = "uncertain"
    return refresh_vector_digests(mutated)


def mutation_known_not_sent_success(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-004")["expected"]["seam_assertions"][0]["v24_logical_class"] = "success"
    return refresh_vector_digests(mutated)


def mutation_debt_as_outcome(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-005")["expected"]["seam_assertions"][0]["neutral_outcome"] = "manual_debt"
    return refresh_vector_digests(mutated)


def mutation_stderr_forces_unknown(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-006")["expected"]["seam_assertions"][1]["v25_classification"] = "unknown"
    return refresh_vector_digests(mutated)


def mutation_meta_extra_key_accepted(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    cases = find_vector(mutated, "E4A-SEAM-007")["expected"]["seam_assertions"][0]["cases"]
    for case in cases:
        if case["name"] == "extra_key":
            case["v25_profile_accepts"] = True
    return refresh_vector_digests(mutated)


def mutation_prepare_downgraded(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    assertion = find_vector(mutated, "E4A-SEAM-008")["expected"]["seam_assertions"][0]
    assertion["operations"][0]["downgraded_to"] = "invoke"
    return refresh_vector_digests(mutated)


def mutation_args_input_optional(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-009")["expected"]["seam_assertions"][0]["v25_args_rule"] = "input_optional"
    return refresh_vector_digests(mutated)


def mutation_adapter_one_to_one(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-010")["expected"]["seam_assertions"][0]["one_to_one_physical_mapping"] = True
    return refresh_vector_digests(mutated)


def mutation_digest_tampered(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = copy.deepcopy(vectors)
    vector = find_vector(mutated, "E4A-SEAM-001")
    vector["vector_digest"] = "0" * 64
    return mutated


def mutation_vector_closed_set_broken(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mutated = refresh_vector_digests(vectors)
    find_vector(mutated, "E4A-SEAM-010")["vector_id"] = "E4A-SEAM-011"
    return refresh_vector_digests(mutated)


NEGATIVE_MUTATIONS: tuple[tuple[str, Callable[[list[dict[str, Any]]], list[dict[str, Any]]], str], ...] = (
    ("wrong_outcome_mapping", mutation_wrong_outcome, "semantic"),
    ("known_not_sent_mapped_to_success", mutation_known_not_sent_success, "semantic"),
    ("debt_treated_as_outcome", mutation_debt_as_outcome, "semantic"),
    ("stderr_truncation_forces_unknown", mutation_stderr_forces_unknown, "semantic"),
    ("v24_object_meta_widening_accepted", mutation_meta_extra_key_accepted, "semantic"),
    ("prepare_implicitly_downgraded", mutation_prepare_downgraded, "semantic"),
    ("v25_args_input_optional", mutation_args_input_optional, "semantic"),
    ("physical_adapter_one_to_one", mutation_adapter_one_to_one, "semantic"),
    ("vector_digest_tampered", mutation_digest_tampered, "structural"),
    ("closed_vector_set_broken", mutation_vector_closed_set_broken, "semantic"),
)


def error_classification(exc: BaseException) -> str:
    if isinstance(exc, CheckFailure):
        text = str(exc)
        return text.split(":", 1)[0][:120] or "check_failure"
    return exc.__class__.__name__[:120]


def validate_structural_vectors(vectors: list[dict[str, Any]]) -> None:
    for index, entry in enumerate(vectors):
        validate_vector_entry(entry, f"negative vector[{index}]")
    ids = [vector["vector_id"] for vector in vectors]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        fail("negative vectors", "entries must be sorted and unique")


def run_negative_checks(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for name, mutate, mode in NEGATIVE_MUTATIONS:
        try:
            mutated = mutate(vectors)
            if mode == "structural":
                validate_structural_vectors(mutated)
            else:
                validate_structural_vectors(mutated)
                validate_all_vector_semantics(mutated)
        except Exception as exc:  # deliberately bounded: mutation must be rejected
            results.append(
                {
                    "case": name,
                    "classification": error_classification(exc),
                    "expected": "reject",
                    "observed": "rejected",
                    "status": "pass",
                }
            )
        else:
            results.append(
                {
                    "case": name,
                    "classification": "mutation_accepted",
                    "expected": "reject",
                    "observed": "accepted",
                    "status": "fail",
                }
            )
    return results


def command_version(command: str) -> str:
    try:
        completed = subprocess.run(
            [command, "--version"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=2,
        )
        if completed.returncode == 0 and completed.stdout.strip():
            return completed.stdout.splitlines()[0].strip()[:120]
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "unavailable"


def environment_object() -> dict[str, str]:
    return {
        "os": platform.system().lower() or sys.platform,
        "arch": platform.machine() or "unknown",
        "rustc": command_version("rustc"),
        "cargo": command_version("cargo"),
        "python": platform.python_version(),
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_manifest(design_bytes: bytes, vector_bytes: bytes, vectors: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "milestone": MILESTONE,
        "design": {"path": DESIGN_PATH, "sha256": sha256_hex(design_bytes)},
        "vector_file": {"path": "v25/seam-v24/fixtures/v24_neutral_vectors.json", "sha256": sha256_hex(vector_bytes)},
        "vectors": copy.deepcopy(vectors),
        "coverage_requirements": [REQUIREMENT_ID],
    }


def build_receipt(
    started_at: str,
    finished_at: str,
    command: list[str],
    manifest_bytes: bytes,
    vector_bytes: bytes,
    results: list[dict[str, Any]],
    verdict: str,
) -> dict[str, Any]:
    counts = {"total": len(results), "pass": 0, "fail": 0, "missing": 0, "not_applicable": 0}
    for result in results:
        counts[result["status"]] += 1
    timestamp_for_run = started_at.replace("-", "").replace(":", "")
    run_id = f"E4A-{timestamp_for_run}-seam-static"
    return {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "milestone": MILESTONE,
        "run_id": run_id,
        "started_at": started_at,
        "finished_at": finished_at,
        "manifest": {"path": "v25/seam-v24/conformance/e4a_manifest.json", "sha256": sha256_hex(manifest_bytes)},
        "vector_file": {"path": "v25/seam-v24/fixtures/v24_neutral_vectors.json", "sha256": sha256_hex(vector_bytes)},
        "command": command,
        "environment": environment_object(),
        "counts": counts,
        "results": results,
        "verdict": verdict,
        "redaction": {"secrets": "excluded", "provider_content": "excluded", "raw_prompt": "excluded"},
    }


def build_coverage(manifest_bytes: bytes, receipt_bytes: bytes) -> dict[str, Any]:
    return {
        "schema_version": COVERAGE_SCHEMA_VERSION,
        "milestone": MILESTONE,
        "manifest": {"path": "v25/seam-v24/conformance/e4a_manifest.json", "sha256": sha256_hex(manifest_bytes)},
        "receipt": {"path": "v25/seam-v24/conformance/e4a_receipt.json", "sha256": sha256_hex(receipt_bytes)},
        "rows": [
            {
                "requirement_id": REQUIREMENT_ID,
                "design_ref": PLAN_REF,
                "vector_ids": list(EXPECTED_VECTOR_IDS),
                "status": "covered",
                "evidence_refs": [
                    "v25/seam-v24/conformance/e4a_receipt.json",
                    "v25/seam-v24/conformance/e4a_negative_evidence.json",
                ],
                "notes": "Ten offline v24_neutral_fixture vectors cover logical outcomes, debt orthogonality, stderr/meta differences, invoke-only limits, frame/args differences, and claim/permit adapter gap. No external IO or retries.",
            }
        ],
        "totals": {"covered": 1, "missing": 0, "not_applicable": 0},
        "verdict": "complete",
    }


def parse_cli_args(argv: list[str]) -> dict[str, str]:
    required = {"--vectors", "--manifest", "--receipt-out", "--coverage-out", "--negative-out"}
    values: dict[str, str] = {}
    index = 0
    while index < len(argv):
        key = argv[index]
        if key not in required:
            fail("cli", f"unknown argument {key}")
        if index + 1 >= len(argv):
            fail("cli", f"missing value for {key}")
        values[key] = argv[index + 1]
        index += 2
    missing = sorted(key for key in required if key not in values)
    if missing:
        fail("cli", f"missing required arguments {missing}")
    return values


def evaluate_positive_vectors(vectors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for vector in vectors:
        started = time.monotonic()
        error = None
        status = "pass"
        try:
            validate_vector_semantics(vector)
        except CheckFailure as exc:
            status = "fail"
            error = error_classification(exc)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        results.append(
            {
                "vector_id": vector["vector_id"],
                "status": status,
                "elapsed_ms": elapsed_ms,
                "external_io_count": 0,
                "retry_count": 0,
                "evidence_refs": [
                    "v25/seam-v24/fixtures/v24_neutral_vectors.json",
                    "v25/seam-v24/conformance/e4a_negative_evidence.json",
                ],
                "error": error,
            }
        )
    return results


def main(argv: list[str]) -> int:
    try:
        args = parse_cli_args(argv)
        started_at = utc_now()
        vector_path = args["--vectors"]
        expected_paths = {
            "--vectors": "v25/seam-v24/fixtures/v24_neutral_vectors.json",
            "--manifest": "v25/seam-v24/conformance/e4a_manifest.json",
            "--receipt-out": "v25/seam-v24/conformance/e4a_receipt.json",
            "--coverage-out": "v25/seam-v24/conformance/e4a_coverage.json",
            "--negative-out": "v25/seam-v24/conformance/e4a_negative_evidence.json",
        }
        for option, expected_path in expected_paths.items():
            if args[option] != expected_path:
                fail("cli", f"{option} must be the pinned E4a path {expected_path}")
        vector_bytes = read_file_bytes(vector_path, "vector file")
        reject_sensitive_markers(vector_bytes, "vector file")
        vectors = load_vector_file(vector_bytes)
        validate_all_vector_semantics(vectors)

        negative_results = run_negative_checks(vectors)
        negative_value = {
            "schema_version": "v25-e4a-negative-evidence-v1",
            "milestone": MILESTONE,
            "vector_file": {"path": vector_path, "sha256": sha256_hex(vector_bytes)},
            "cases": negative_results,
            "counts": {
                "total": len(negative_results),
                "pass": sum(1 for item in negative_results if item["status"] == "pass"),
                "fail": sum(1 for item in negative_results if item["status"] == "fail"),
            },
            "verdict": "pass" if all(item["status"] == "pass" for item in negative_results) else "fail",
            "redaction": {"secrets": "excluded", "provider_content": "excluded", "raw_prompt": "excluded"},
        }
        write_canonical_artifact(args["--negative-out"], negative_value)
        if negative_value["verdict"] != "pass":
            print("E4A seam negative mutation checks failed", file=sys.stderr)
            return 1

        positive_results = evaluate_positive_vectors(vectors)
        verdict = "pass_green" if all(result["status"] == "pass" for result in positive_results) else "fail"

        design_bytes = read_file_bytes(DESIGN_PATH, "design")
        manifest = build_manifest(design_bytes, vector_bytes, vectors)
        manifest_bytes = write_canonical_artifact(args["--manifest"], manifest)
        parsed_manifest = parse_strict_json(manifest_bytes, "manifest")
        validate_manifest(parsed_manifest, design_bytes, vector_bytes, vectors)

        finished_at = utc_now()
        command = ["python3"] + sys.argv
        receipt = build_receipt(started_at, finished_at, command, manifest_bytes, vector_bytes, positive_results, verdict)
        receipt_bytes = write_canonical_artifact(args["--receipt-out"], receipt)
        parsed_receipt = parse_strict_json(receipt_bytes, "receipt")
        validate_receipt(parsed_receipt, manifest_bytes, vector_bytes)

        coverage = build_coverage(manifest_bytes, receipt_bytes)
        coverage_bytes = write_canonical_artifact(args["--coverage-out"], coverage)
        parsed_coverage = parse_strict_json(coverage_bytes, "coverage")
        validate_coverage(parsed_coverage, manifest_bytes, receipt_bytes)

        if verdict != "pass_green":
            print("E4A seam positive vector checks failed", file=sys.stderr)
            return 1
        print(
            "E4A seam pass_green vectors=10/10 negative_mutations=10/10 "
            "coverage=R-SEAM-V24 external_io=0 retries=0"
        )
        return 0
    except CheckFailure as exc:
        print(f"E4A seam check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
