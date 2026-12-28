#!/usr/bin/env python3
"""V29 G6-1-04 standalone gate: formal vector corpus + deterministic generation.

Run from the repository root (exit code 0 = PASS)::

    uv run --frozen python v29/tests/test_multilang.py

The gate loads ``v29/wasm/vectors/{manifest,golden,abi-negative}.json`` and
validates the frozen corpus, then builds the formal C17 and Rust language trees
offline and probes their components with the PATH-resolved wasmtime CLI (51.0.0 at authoring; offline probe only, not the G5 live engine 52.0.1). No database
or network is used:

1. manifest/schema identity, baseline metadata, limits, counts, required ids;
2. stable unique case ids and the required golden N / tag / disposition coverage;
3. every blob's base64, length, and SHA-256, plus the request/response/input/
   output domain digests;
4. canonical CBOR through the real ``v29.runtime.harness_protocol`` codec and
   exact request/response round-trip equality;
5. the canonical S1 business JSON bytes for every success case;
6. closed response fields, dispositions, guest error-code buckets, and layer
   attribution;
7. Host request negatives by catching ``HarnessProtocolError`` and asserting the
   declared closed error code; Host response negatives the same way after
   proving the bytes are canonical CBOR;
8. guest negatives by proving the Host codec accepts the request (so the
   rejection is attributed to the guest layer) and that the declared response is
   a valid canonical envelope with the declared disposition/error code;
9. declarative G5 ABI/resource boundaries as declarations only: closed layer,
   ``declared_not_live`` state, numeric limit direction, and ``reject_class``
   literal grounded in the referenced G5 source files;
10. two-round deterministic generation in two ``TemporaryDirectory`` outputs,
    byte-for-byte and SHA-256 identical, equal to the committed corpus, with the
    committed files unchanged afterwards;
11. G6-2 formal C17/Rust trees: two clean builds, component size/import/export
    checks, and exact guest response bytes for every golden and guest-negative
    vector via the offline wasmtime component probe.

No ``preflight-step-v1`` or raw-step semantics may appear in the corpus itself.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
import v29.runtime.harness_protocol as hp  # noqa: E402

VECTORS = ROOT / "v29" / "wasm" / "vectors"
GENERATOR = VECTORS / "build.py"
GOLDEN_PATH = VECTORS / "golden.json"
ABI_NEGATIVE_PATH = VECTORS / "abi-negative.json"
PROBES_PATH = VECTORS / "probes.json"
MANIFEST_PATH = VECTORS / "manifest.json"
GENERATED_FILES = ("abi-negative.json", "golden.json", "manifest.json", "probes.json")

SCHEMA_GOLDEN = "v29-g6-vectors-golden-v1"
SCHEMA_ABI_NEGATIVE = "v29-g6-vectors-abi-negative-v1"
SCHEMA_MANIFEST = "v29-g6-vectors-manifest-v1"
SCHEMA_PROBES = "v29-g6-vectors-probes-v1"
SCHEMA_VERSION = 1
CORPUS_ID = "v29-g6-vectors-v1"
TASK_ID = "G6-1-04"
SEMANTICS_ID = "g6-dispatch-u53-v1"
DISPOSITION_SEMANTICS_ID = "g6-response-disposition-example-v1"
PROBE_SEMANTICS_ID = "g6-formal-probe-ops-v1"
PROBE_CASE_IDS = (
    "PROBE-GUEST-DENIED-01",
    "PROBE-GUEST-TRAP-01",
    "PROBE-GUEST-UNKNOWN-01",
)
PROBE_OPS = {
    "PROBE-GUEST-UNKNOWN-01": "g6.unknown",
    "PROBE-GUEST-TRAP-01": "g6.trap",
    "PROBE-GUEST-DENIED-01": "g6.denied",
}

REQUIRED_N = (0, 1, 42, 255, 256, 65_535, 4_294_967_295, hp.UINT53_MAX)
REQUIRED_TAGS = (
    "8_byte_binary",
    "ff_byte_present",
    "one",
    "repeat",
    "uint8_boundary",
    "uint8_max",
    "uint16_max",
    "uint32_max",
    "uint53_max",
    "zero",
)
REQUIRED_NEGATIVE_LAYERS = (
    "host_request_codec",
    "host_request_schema",
    "guest",
    "host_response_codec",
    "host_response_schema",
    "g5_admission",
    "g5_executor",
)
REQUIRED_BOUNDARY_DIMENSIONS = (
    "component_bytes",
    "host_import",
    "wasi_import",
    "step_export",
    "memory_bytes",
    "table_elements",
    "fuel_consumed",
    "input_bytes",
    "output_bytes",
    "serialization_bytes",
    "depth",
)
DECLARATIVE_LAYERS = frozenset({"g5_admission", "g5_executor"})
HOST_REQUEST_LAYERS = frozenset({"host_request_codec", "host_request_schema"})
HOST_RESPONSE_LAYERS = frozenset({"host_response_codec", "host_response_schema"})
VERIFICATION_STATES = frozenset({"verified_offline", "declared_not_live"})
FORBIDDEN_CORPUS_TEXT = (
    "preflight-step-v1",
    "preflight",
    ":g6",
    "raw_step",
    "raw-step",
    "input ||",
    "step(bytes)",
)
G5_SOURCE_PREFIX = "v29/wasm/pgagent_wasm/"
G5_SOURCE_SUFFIXES = (".py", ".rs")

CHECKS = 0
FAILURES: list[str] = []


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------


def check(condition: Any, label: str) -> bool:
    global CHECKS
    CHECKS += 1
    if not condition:
        FAILURES.append(label)
        return False
    return True


def check_equal(actual: Any, expected: Any, label: str) -> bool:
    global CHECKS
    CHECKS += 1
    if actual != expected:
        FAILURES.append("%s: %r != %r" % (label, actual, expected))
        return False
    return True


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def check_protocol_error(fn: Callable[[], Any], expected_code: str, label: str) -> None:
    """Require ``HarnessProtocolError`` with exactly the declared closed code."""

    global CHECKS
    CHECKS += 1
    try:
        fn()
    except hp.HarnessProtocolError as exc:
        if exc.code != expected_code:
            FAILURES.append("%s: raised %s, expected %s" % (label, exc.code, expected_code))
    except Exception as exc:  # noqa: BLE001 - the gate must classify the failure
        FAILURES.append(
            "%s: unexpected %s: %s" % (label, type(exc).__name__, exc)
        )
    else:
        FAILURES.append("%s: no HarnessProtocolError (expected %s)" % (label, expected_code))


def decode_blob(blob: Mapping[str, Any], label: str, *, with_hex: bool = False) -> bytes:
    """Validate one base64 blob (encoding, padding, length, sha256, optional hex)."""

    check(isinstance(blob, Mapping), label + ": blob is a mapping")
    if not isinstance(blob, Mapping):
        return b""
    check_equal(blob.get("encoding"), "base64", label + ": encoding")
    data = blob.get("data")
    if not check(isinstance(data, str), label + ": data is text"):
        return b""
    try:
        raw = base64.b64decode(data.encode("ascii"), validate=True)
    except Exception as exc:  # noqa: BLE001
        FAILURES.append("%s: invalid base64 (%s)" % (label, exc))
        return b""
    check_equal(base64.b64encode(raw).decode("ascii"), data, label + ": canonical base64")
    check_equal(blob.get("length"), len(raw), label + ": length")
    check_equal(blob.get("sha256"), sha256(raw), label + ": sha256")
    if with_hex:
        check_equal(blob.get("hex"), raw.hex(), label + ": hex")
    return raw


def decode_json_blob(blob: Mapping[str, Any], label: str) -> bytes:
    return decode_blob(blob, label)


def iter_keys(value: Any) -> Iterable[str]:
    if isinstance(value, Mapping):
        for key, item in value.items():
            yield key
            yield from iter_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_keys(item)


def is_lower_hex(text: Any, length: int) -> bool:
    return isinstance(text, str) and re.fullmatch("[0-9a-f]{%d}" % length, text) is not None


def is_uuid(text: Any) -> bool:
    if not isinstance(text, str):
        return False
    try:
        hp.validate_uuid_text(text)
    except hp.HarnessProtocolError:
        return False
    return True


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def load_document(path: Path, label: str) -> tuple[dict[str, Any], bytes, str]:
    global CHECKS
    check(path.is_file(), label + ": file exists")
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    check(text.endswith("\n"), label + ": trailing newline")
    payload = json.loads(text)
    # Strict deterministic JSON: sorted keys, two-space indent, UTF-8, one LF.
    roundtrip = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    check_equal(roundtrip, raw, label + ": deterministic JSON formatting")
    CHECKS += 1
    volatile = sorted(
        {
            key
            for key in iter_keys(payload)
            if key in {"generated_on", "generated_at", "timestamp", "created_at", "time"}
        }
    )
    if volatile:
        FAILURES.append("%s: volatile metadata keys %r" % (label, volatile))
    return payload, raw, text


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def check_manifest(
    manifest: Mapping[str, Any],
    golden: Mapping[str, Any],
    abi_negative: Mapping[str, Any],
    probes: Mapping[str, Any],
    raw_documents: Mapping[str, bytes],
) -> None:
    check_equal(manifest.get("schema"), SCHEMA_MANIFEST, "manifest: schema")
    check_equal(manifest.get("schema_version"), SCHEMA_VERSION, "manifest: schema_version")
    check_equal(manifest.get("corpus_id"), CORPUS_ID, "manifest: corpus_id")
    check_equal(manifest.get("task"), TASK_ID, "manifest: task")

    baseline = manifest.get("baseline", {})
    check(is_lower_hex(baseline.get("source_head"), 40), "manifest: baseline source_head")
    check(is_lower_hex(baseline.get("contract_freeze_head"), 40), "manifest: contract freeze head")
    g5_profile = baseline.get("g5_profile", {})
    expected_versions = sorted({1, 2, 3, 4, 5} | set(range(7, 25)))
    check_equal(g5_profile.get("versions"), expected_versions, "manifest: g5h versions")
    check_equal(g5_profile.get("unknown_probe"), 25, "manifest: g5h probe")
    check_equal(g5_profile.get("name"), "g5h", "manifest: g5h profile name")
    engine = baseline.get("engine", {})
    check_equal(engine.get("name"), "wasmtime", "manifest: engine name")
    check_equal(engine.get("version"), "52.0.1", "manifest: engine version")

    protocol = manifest.get("protocol", {})
    check_equal(protocol.get("protocol_id"), hp.PROTOCOL_ID, "manifest: protocol id")
    check_equal(protocol.get("cbor_profile_id"), hp.CBOR_PROFILE_ID, "manifest: cbor profile")
    check_equal(protocol.get("envelope_version"), hp.ENVELOPE_VERSION, "manifest: envelope version")
    check_equal(
        protocol.get("output_schema_version"), hp.OUTPUT_SCHEMA_VERSION,
        "manifest: output schema version",
    )
    check_equal(protocol.get("dispositions"), sorted(hp.DISPOSITIONS), "manifest: dispositions")
    check_equal(protocol.get("request_kinds"), sorted(hp.REQUEST_KINDS), "manifest: request kinds")
    check_equal(protocol.get("response_keys"), sorted(hp.RESPONSE_KEYS), "manifest: response keys")
    check_equal(
        protocol.get("response_required_keys"), sorted(hp.RESPONSE_REQUIRED_KEYS),
        "manifest: response required keys",
    )
    check_equal(protocol.get("uint53_max"), hp.UINT53_MAX, "manifest: uint53 max")

    check_equal(manifest.get("abi", {}).get("abi_version"), hp.S1_ABI_VERSION, "manifest: abi version")

    limits = manifest.get("limits", {})
    check_equal(limits.get("component_bytes"), 65_536, "manifest: component limit")
    check_equal(limits.get("memory_bytes"), hp.MAX_MEMORY_BYTES, "manifest: memory limit")
    check_equal(limits.get("table_elements"), hp.MAX_TABLE_ELEMENTS, "manifest: table limit")
    check_equal(limits.get("fuel"), hp.MAX_FUEL, "manifest: fuel limit")
    check_equal(limits.get("input_bytes"), hp.MAX_INPUT_BYTES, "manifest: input limit")
    check_equal(limits.get("output_bytes"), hp.MAX_OUTPUT_BYTES, "manifest: output limit")
    check_equal(limits.get("document_bytes"), hp.MAX_DOCUMENT_BYTES, "manifest: document limit")
    check_equal(limits.get("state_bytes"), hp.MAX_STATE_BYTES, "manifest: state limit")
    check_equal(limits.get("depth"), hp.BUDGET_DEPTH, "manifest: depth limit")

    # Files: only the two digested corpus files, and no self-referential digest.
    files = manifest.get("files", [])
    check(isinstance(files, list), "manifest: files is a list")
    paths = sorted(item.get("path") for item in files if isinstance(item, Mapping))
    check_equal(
        paths, ["abi-negative.json", "golden.json", "probes.json"],
        "manifest: digested file set",
    )
    check("manifest.json" not in paths, "manifest: no self-referential digest")
    for item in files:
        if not isinstance(item, Mapping):
            continue
        path = str(item.get("path"))
        raw = raw_documents.get(path)
        if not check(raw is not None, "manifest: digest for known file %s" % path):
            continue
        check_equal(item.get("length"), len(raw), "manifest: %s length" % path)
        check_equal(item.get("sha256"), sha256(raw), "manifest: %s sha256" % path)
    check_equal(
        sha256(GENERATOR.read_bytes()), manifest.get("generator", {}).get("sha256"),
        "manifest: generator sha256",
    )

    # Required case ids must be exactly the cases present in the corpus files.
    required = manifest.get("required_case_ids", {})
    golden_ids = sorted(case["id"] for case in golden["cases"])
    example_ids = sorted(item["id"] for item in golden["disposition_examples"])
    abi_ids = sorted(case["id"] for case in abi_negative["cases"])
    probe_ids = sorted(case["id"] for case in probes["cases"])
    check_equal(manifest.get("revision"), 2, "manifest: revision")
    check_equal(manifest.get("contract_revision"), 2, "manifest: contract revision")
    check_equal(
        manifest.get("probe_semantics_id"), PROBE_SEMANTICS_ID,
        "manifest: probe semantics id",
    )
    check_equal(required.get("golden"), golden_ids, "manifest: required golden ids")
    check_equal(required.get("disposition_examples"), example_ids, "manifest: required example ids")
    check_equal(required.get("abi_negative"), abi_ids, "manifest: required abi ids")
    check_equal(required.get("probes"), probe_ids, "manifest: required probe ids")
    check_equal(manifest.get("required_golden_n"), list(REQUIRED_N), "manifest: required N")
    check_equal(
        manifest.get("required_golden_tags"), list(REQUIRED_TAGS), "manifest: required tags"
    )
    check_equal(
        manifest.get("required_negative_layers"), list(REQUIRED_NEGATIVE_LAYERS),
        "manifest: required negative layers",
    )
    check_equal(
        manifest.get("required_boundary_dimensions"), list(REQUIRED_BOUNDARY_DIMENSIONS),
        "manifest: required boundary dimensions",
    )
    check_equal(
        manifest.get("required_dispositions"), sorted(hp.DISPOSITIONS),
        "manifest: required dispositions",
    )

    # Counts must be recomputable from the corpus files.
    counts = manifest.get("counts", {})
    golden_counts = counts.get("golden", {})
    abi_counts = counts.get("abi_negative", {})
    check_equal(golden_counts.get("cases"), len(golden_ids), "manifest: golden case count")
    check_equal(
        golden_counts.get("disposition_examples"), len(example_ids),
        "manifest: disposition example count",
    )
    check_equal(abi_counts.get("cases"), len(abi_ids), "manifest: abi case count")
    check_equal(
        counts.get("total_vectors"),
        len(golden_ids) + len(example_ids) + len(abi_ids) + len(probe_ids),
        "manifest: total vectors",
    )
    check_equal(
        counts.get("probes", {}).get("cases"), len(probe_ids),
        "manifest: probe case count",
    )
    by_layer: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_state: dict[str, int] = {}
    tag_counts: dict[str, int] = {}
    for case in abi_negative["cases"]:
        by_layer[case["layer"]] = by_layer.get(case["layer"], 0) + 1
        by_category[case["category"]] = by_category.get(case["category"], 0) + 1
        state = case["verification_state"]
        by_state[state] = by_state.get(state, 0) + 1
    for case in golden["cases"]:
        for tag in case["tags"]:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    check_equal(abi_counts.get("by_layer"), dict(sorted(by_layer.items())), "manifest: layer counts")
    check_equal(
        abi_counts.get("by_category"), dict(sorted(by_category.items())),
        "manifest: category counts",
    )
    check_equal(
        abi_counts.get("by_verification_state"), dict(sorted(by_state.items())),
        "manifest: verification state counts",
    )
    check_equal(golden_counts.get("tags"), dict(sorted(tag_counts.items())), "manifest: tag counts")

    # Explicit non-claims and the seed-only statement.
    statements = " ".join(str(item) for item in manifest.get("statements", []))
    for anchor in ("seed only", "not G6 PASS", "declared_not_live", "self-referential digest"):
        check(anchor in statements, "manifest: statement anchor %r" % anchor)
    not_claimed = set(manifest.get("not_claimed", []))
    for token in (
        "g6_pass",
        "live_g5_evidence",
        "language_tree_evidence",
        "production_activation",
    ):
        check(token in not_claimed, "manifest: not_claimed %s" % token)
    verification = manifest.get("verification", {})
    check_equal(verification.get("live_g5_execution"), False, "manifest: no live G5 claim")
    check_equal(verification.get("live_engine_invoked"), False, "manifest: no live engine claim")
    check_equal(verification.get("network_or_database"), False, "manifest: no network or database")
    check_equal(
        verification.get("timestamp_or_randomness"), False, "manifest: no timestamps or randomness"
    )
    check_equal(
        verification.get("generated_files"), list(GENERATED_FILES), "manifest: generated files"
    )
    check_equal(
        manifest.get("semantics", {}).get("semantics_id"), SEMANTICS_ID,
        "manifest: semantics id",
    )
    check_equal(
        golden.get("semantics", {}).get("semantics_id"), SEMANTICS_ID,
        "golden: semantics id",
    )


# ---------------------------------------------------------------------------
# Golden cases
# ---------------------------------------------------------------------------


def check_golden(golden: Mapping[str, Any], raw_text: str) -> None:
    check_equal(golden.get("schema"), SCHEMA_GOLDEN, "golden: schema")
    check_equal(golden.get("schema_version"), SCHEMA_VERSION, "golden: schema_version")
    check_equal(golden.get("corpus_id"), CORPUS_ID, "golden: corpus_id")
    check_equal(golden.get("abi", {}).get("abi_version"), hp.S1_ABI_VERSION, "golden: abi version")
    check_equal(golden.get("limits", {}).get("memory_bytes"), hp.MAX_MEMORY_BYTES, "golden: limits")
    check_equal(golden.get("required_n"), list(REQUIRED_N), "golden: required N")
    for forbidden in FORBIDDEN_CORPUS_TEXT:
        check(forbidden not in raw_text, "golden: forbidden text %r" % forbidden)

    cases = golden.get("cases", [])
    check(isinstance(cases, list) and bool(cases), "golden: cases present")
    ids: list[str] = []
    n_by_case: dict[str, int] = {}
    output_by_n: dict[int, str] = {}
    response_digests: list[str] = []
    repeat_cases: list[Mapping[str, Any]] = []
    seen_ff = False

    for case in cases:
        case_id = case.get("id")
        label = "golden[%s]" % case_id
        check(isinstance(case_id, str) and case_id.startswith("GOLD-"), label + ": id prefix")
        ids.append(str(case_id))
        check_equal(case.get("category"), "dispatch_ok", label + ": category")
        check_equal(case.get("semantics"), SEMANTICS_ID, label + ": semantics")

        n = case.get("n")
        check(isinstance(n, int) and 0 <= n <= hp.UINT53_MAX, label + ": n range")
        n_by_case[str(case_id)] = n
        tags = case.get("tags")
        check(isinstance(tags, list) and bool(tags), label + ": tags")
        repeat_count = case.get("repeat_count")
        check(isinstance(repeat_count, int) and repeat_count >= 1, label + ": repeat_count")

        # input = exact 8-byte big-endian N
        input_bytes = decode_blob(case.get("input", {}), label + " input", with_hex=True)
        check_equal(len(input_bytes), 8, label + ": input is 8 bytes")
        check_equal(input_bytes, int(n).to_bytes(8, "big"), label + ": input encodes N")
        check(b"\x00" in input_bytes, label + ": input contains 0x00")
        if b"\xff" in input_bytes:
            seen_ff = True

        # request: real codec decode, canonical re-encode, schema expectations
        request_bytes = decode_json_blob(case.get("request", {}), label + " request")
        request_doc = hp.decode_request(request_bytes)
        check_equal(hp.encode_request(request_doc), request_bytes, label + ": request round-trip")
        check_equal(request_doc.get("v"), hp.ENVELOPE_VERSION, label + ": request v")
        check_equal(request_doc.get("kind"), "dispatch", label + ": request kind")
        check_equal(
            request_doc.get("harness", {}).get("abi_version"), hp.S1_ABI_VERSION,
            label + ": request abi",
        )
        check(
            is_uuid(request_doc.get("harness", {}).get("logical_artifact_id")),
            label + ": logical_artifact_id",
        )
        check(
            is_uuid(request_doc.get("harness", {}).get("build_id")),
            label + ": build_id",
        )
        check_equal(request_doc.get("call", {}).get("input"), input_bytes, label + ": call.input")
        check_equal(request_doc.get("call", {}).get("op"), "invoke", label + ": call.op")
        check_equal(
            request_doc.get("call", {}).get("key"), "slot:tools:main", label + ": call.key",
        )
        check_equal(
            set(request_doc.get("call", {}).get("budget", {})), set(hp.BUDGET_KEYS),
            label + ": budget keys",
        )
        check_equal(
            request_doc.get("expect"), {"output_schema_version": hp.OUTPUT_SCHEMA_VERSION},
            label + ": expect",
        )

        # response: real codec decode, canonical re-encode, closed ok fields
        response_bytes = decode_json_blob(case.get("response", {}), label + " response")
        response_doc = hp.decode_response(response_bytes, kind="dispatch")
        check_equal(
            hp.encode_response(response_doc, kind="dispatch"), response_bytes,
            label + ": response round-trip",
        )
        check_equal(response_doc.get("disposition"), "ok", label + ": disposition")
        check("output" in response_doc, label + ": ok carries output")
        for forbidden_key in ("error", "state", "inverse_hint", "usage"):
            check(forbidden_key not in response_doc, label + ": no %s" % forbidden_key)
        check(
            set(response_doc) <= hp.RESPONSE_KEYS, label + ": response fields are closed",
        )
        expected = case.get("expected", {})
        check_equal(
            sorted(response_doc), list(expected.get("response_keys", [])),
            label + ": declared response keys",
        )
        check_equal(expected.get("usage"), "omitted", label + ": usage omitted")
        check_equal(expected.get("error"), "absent", label + ": error absent")
        check_equal(expected.get("layer"), "guest", label + ": layer attribution")
        check_equal(expected.get("kind"), "dispatch", label + ": expected kind")
        check_equal(expected.get("disposition"), "ok", label + ": expected disposition")
        check_equal(
            expected.get("v25_label"), hp.DISPOSITION_TO_V25["ok"], label + ": v25 label",
        )
        check_equal(
            expected.get("repeat_stable"), repeat_count > 1, label + ": repeat_stable flag",
        )

        # business output: canonical S1 JSON bytes
        business = response_doc.get("output")
        frozen = ('{"output":{"value":%d},"status":"ok","usage":null}' % int(n)).encode("utf-8")
        check_equal(business, frozen, label + ": business bytes")
        check(isinstance(business, bytes) and not business.endswith(b"\n"), label + ": no trailing LF")
        decoded = json.loads(business.decode("utf-8"))
        check_equal(
            decoded, {"output": {"value": int(n)}, "status": "ok", "usage": None},
            label + ": business value",
        )
        check_equal(canonical_json_bytes(decoded), business, label + ": canonical JSON bytes")
        declared_business = expected.get("business_output", {})
        check_equal(
            decode_blob(declared_business, label + " business"), business,
            label + ": declared business bytes",
        )
        check_equal(
            declared_business.get("utf8"), business.decode("utf-8"), label + ": declared business text"
        )
        check_equal(declared_business.get("canonical_json"), True, label + ": canonical flag")

        # digests recomputed from real protocol helpers
        digests = case.get("digests", {})
        check_equal(
            digests.get("request"), hp.request_digest(request_bytes), label + ": request digest"
        )
        check_equal(
            digests.get("response"), hp.response_digest(response_bytes), label + ": response digest"
        )
        check_equal(digests.get("input"), hp.input_digest(input_bytes), label + ": input digest")
        check_equal(digests.get("output"), hp.output_digest(business), label + ": output digest")

        # repeated-call stability against the real codec
        if repeat_count > 1:
            repeat_cases.append(case)
            for round_index in range(repeat_count):
                rebuilt = hp.encode_response(
                    hp.decode_response(response_bytes, kind="dispatch"), kind="dispatch"
                )
                check_equal(
                    rebuilt, response_bytes,
                    label + ": stable repeat %d" % round_index,
                )

        if int(n) not in output_by_n:
            output_by_n[int(n)] = digests.get("output")
        response_digests.append(str(digests.get("response")))

    check_equal(len(ids), 9, "golden: case count")
    check_equal(len(set(ids)), len(ids), "golden: unique ids")
    check(bool(repeat_cases), "golden: repeated-call case present")
    check(
        any(case["repeat_count"] >= 3 for case in repeat_cases),
        "golden: repeat_count >= 3",
    )
    check(seen_ff, "golden: 0xff byte coverage")

    single_cases = sorted(
        n_by_case[case_id] for case_id, case in zip(ids, cases) if case["repeat_count"] == 1
    )
    check_equal(single_cases, list(REQUIRED_N), "golden: required N coverage")
    check_equal(len(set(output_by_n.values())), len(output_by_n), "golden: distinct outputs")
    check_equal(len(set(response_digests)), len(response_digests), "golden: distinct responses")
    max_case_input = hp.UINT53_MAX.to_bytes(8, "big")
    check(
        any(decode_blob(case["input"], "coverage") == max_case_input for case in cases),
        "golden: Uint53 max 8-byte input",
    )

    tags = {tag for case in cases for tag in case["tags"]}
    missing = sorted(set(REQUIRED_TAGS) - tags)
    check_equal(missing, [], "golden: required tag coverage")
    check_equal(golden.get("counts", {}).get("cases"), len(cases), "golden: declared case count")


def check_dispositions(golden: Mapping[str, Any]) -> None:
    examples = golden.get("disposition_examples", [])
    check_equal(len(examples), 4, "dispositions: count")
    seen: list[str] = []
    producible: dict[str, bool] = {}
    for example in examples:
        example_id = example.get("id")
        label = "disposition[%s]" % example_id
        check(isinstance(example_id, str) and example_id.startswith("DISP-"), label + ": id")
        expected = example.get("expected", {})
        disposition = expected.get("disposition")
        seen.append(str(disposition))
        producible[str(disposition)] = bool(expected.get("baseline_producible"))
        check(disposition in hp.DISPOSITIONS, label + ": closed disposition")
        check_equal(expected.get("layer"), "guest", label + ": layer")
        check_equal(expected.get("usage"), "omitted", label + ": usage")
        check_equal(
            expected.get("v25_label"), hp.DISPOSITION_TO_V25.get(str(disposition)),
            label + ": v25 label",
        )
        check_equal(example.get("category"), "response_disposition", label + ": category")
        expected_semantics = (
            SEMANTICS_ID if expected.get("baseline_producible") else DISPOSITION_SEMANTICS_ID
        )
        check_equal(example.get("semantics"), expected_semantics, label + ": semantics")

        request_bytes = decode_blob(example.get("request", {}), label + " request")
        request_doc = hp.decode_request(request_bytes)
        check_equal(hp.encode_request(request_doc), request_bytes, label + ": request round-trip")
        response_bytes = decode_blob(example.get("response", {}), label + " response")
        response_doc = hp.decode_response(response_bytes, kind="dispatch")
        check_equal(
            hp.encode_response(response_doc, kind="dispatch"), response_bytes,
            label + ": response round-trip",
        )
        check_equal(response_doc.get("disposition"), disposition, label + ": decoded disposition")
        check(
            set(response_doc) <= hp.RESPONSE_KEYS, label + ": response fields closed"
        )
        check_equal(
            sorted(response_doc), list(expected.get("response_keys", [])),
            label + ": declared response keys",
        )

        digests = example.get("digests", {})
        check_equal(
            digests.get("request"), hp.request_digest(request_bytes), label + ": request digest"
        )
        check_equal(
            digests.get("response"), hp.response_digest(response_bytes), label + ": response digest"
        )
        check_equal(
            digests.get("input"), hp.input_digest(request_doc["call"]["input"]),
            label + ": input digest",
        )

        if disposition == "ok":
            check("output" in response_doc, label + ": ok output")
            check("error" not in response_doc, label + ": ok has no error")
            n = int.from_bytes(request_doc["call"]["input"], "big")
            frozen = ('{"output":{"value":%d},"status":"ok","usage":null}' % n).encode("utf-8")
            check_equal(response_doc.get("output"), frozen, label + ": ok business bytes")
            check_equal(
                digests.get("output"), hp.output_digest(frozen), label + ": ok output digest"
            )
            check_equal(
                decode_blob(expected.get("business_output", {}), label + " business"),
                frozen,
                label + ": declared business bytes",
            )
            check_equal(expected.get("error_code"), None, label + ": ok error_code")
        else:
            check("output" not in response_doc, label + ": non-ok has no output")
            for forbidden_key in ("state", "inverse_hint"):
                check(forbidden_key not in response_doc, label + ": non-ok has no %s" % forbidden_key)
            error = response_doc.get("error", {})
            check_equal(set(error), set(hp.ERROR_KEYS), label + ": error keys")
            allowed = hp.GUEST_ERROR_CODES_BY_DISPOSITION[str(disposition)]
            check(
                error.get("code") in allowed,
                label + ": error code in disposition bucket",
            )
            check_equal(expected.get("error_code"), error.get("code"), label + ": declared code")
            check(
                isinstance(error.get("detail"), str) and bool(error.get("detail")),
                label + ": sanitized detail text",
            )
            check("output" not in digests, label + ": non-ok has no output digest")

    check_equal(sorted(seen), sorted(hp.DISPOSITIONS), "dispositions: closed set coverage")
    check_equal(producible, {"ok": True, "error": True, "refused": True, "unknown": False},
                "dispositions: baseline producibility")


# ---------------------------------------------------------------------------
# Revision 2 formal-tree probe definitions
# ---------------------------------------------------------------------------


def check_probes(probes: Mapping[str, Any], raw_text: str) -> None:
    check_equal(probes.get("schema"), SCHEMA_PROBES, "probes: schema")
    check_equal(probes.get("schema_version"), SCHEMA_VERSION, "probes: schema_version")
    check_equal(probes.get("revision"), 2, "probes: revision")
    check_equal(probes.get("corpus_id"), CORPUS_ID, "probes: corpus_id")
    check_equal(probes.get("semantics_id"), PROBE_SEMANTICS_ID, "probes: semantics id")
    check_equal(
        probes.get("guest_languages"), ["c17", "rust", "moonbit"],
        "probes: required guest languages",
    )
    for forbidden in FORBIDDEN_CORPUS_TEXT:
        check(forbidden not in raw_text, "probes: forbidden text %r" % forbidden)
    cases = probes.get("cases", [])
    check(isinstance(cases, list), "probes: cases list")
    ids = sorted(str(case.get("id")) for case in cases)
    check_equal(ids, list(PROBE_CASE_IDS), "probes: required ids")
    check_equal(probes.get("required_case_ids"), list(PROBE_CASE_IDS), "probes: required ids")
    check_equal(probes.get("counts", {}).get("cases"), len(cases), "probes: case count")
    for case in cases:
        case_id = case.get("id")
        label = "probe[%s]" % case_id
        op = PROBE_OPS.get(str(case_id))
        check(op is not None, label + ": known case")
        check_equal(case.get("category"), "guest_probe", label + ": category")
        check_equal(case.get("layer"), "guest", label + ": layer")
        check_equal(case.get("op"), op, label + ": op")
        check_equal(case.get("semantics"), PROBE_SEMANTICS_ID, label + ": semantics")
        check_equal(case.get("verification_state"), "defined_not_live", label + ": state")
        request_bytes = decode_blob(case.get("request", {}), label + " request")
        request_doc = hp.decode_request(request_bytes)
        check_equal(hp.encode_request(request_doc), request_bytes, label + ": request round-trip")
        check_equal(request_doc.get("call", {}).get("op"), op, label + ": request op")
        check_equal(request_doc.get("call", {}).get("input"), (42).to_bytes(8, "big"), label + ": input")
        expected = case.get("expected", {})
        check_equal(expected.get("layer"), "guest", label + ": expected layer")
        check_equal(
            expected.get("guest_languages"), ["c17", "rust", "moonbit"],
            label + ": expected guests",
        )
        check_equal(expected.get("settlement"), "withheld", label + ": settlement")
        check_equal(expected.get("execute_calls"), 1, label + ": execute_calls")
        check_equal(expected.get("receipts_delta"), 1, label + ": receipts_delta")
        check_equal(expected.get("t2_commits"), 1, label + ": t2_commits")
        abi = expected.get("abi")
        check(abi in {"ok", "trap", "err"}, label + ": abi kind")
        if case_id == "PROBE-GUEST-UNKNOWN-01":
            check_equal(abi, "ok", label + ": abi")
            check_equal(expected.get("host_result"), "send_uncertain", label + ": host result")
            check_equal(expected.get("disposition"), "unknown", label + ": disposition")
            check_equal(expected.get("error_code"), "outcome_unknown", label + ": error code")
            check_equal(expected.get("effect_status"), "unknown", label + ": effect")
            check_equal(expected.get("terminal_event"), "harness.unknown", label + ": terminal")
            check_equal(expected.get("driver_decision"), "stop_recovery", label + ": decision")
            response_bytes = decode_blob(expected.get("response", {}), label + " response")
            response_doc = hp.decode_response(response_bytes, kind="dispatch")
            check_equal(
                hp.encode_response(response_doc, kind="dispatch"), response_bytes,
                label + ": response round-trip",
            )
            check_equal(response_doc.get("disposition"), "unknown", label + ": response disposition")
            check_equal(
                response_doc.get("error", {}).get("code"), "outcome_unknown",
                label + ": response code",
            )
        else:
            check("response" not in expected, label + ": no guest response")
            check_equal(
                expected.get("host_result"), "responded_error", label + ": host result",
            )
            check_equal(expected.get("effect_status"), "failed", label + ": effect")
            check_equal(expected.get("terminal_event"), "harness.settled", label + ": terminal")
            check_equal(expected.get("driver_decision"), "continue", label + ": decision")
            check_equal(
                expected.get("terminal_reason_code"), expected.get("error_code"),
                label + ": terminal reason",
            )
            expected_abi = "trap" if case_id == "PROBE-GUEST-TRAP-01" else "err"
            expected_code = "guest_trap" if case_id == "PROBE-GUEST-TRAP-01" else "guest_denied"
            check_equal(abi, expected_abi, label + ": abi")
            check_equal(expected.get("error_code"), expected_code, label + ": error code")
        duplicate = expected.get("duplicate", {})
        check_equal(duplicate.get("execute_calls"), 0, label + ": duplicate no execute")
    check_equal(len(set(ids)), len(ids), "probes: unique ids")


# ---------------------------------------------------------------------------
# ABI negatives
# ---------------------------------------------------------------------------


def _check_declarative_case(case: Mapping[str, Any]) -> None:
    case_id = case.get("id")
    label = "declarative[%s]" % case_id
    layer = case.get("layer")
    check(layer in DECLARATIVE_LAYERS, label + ": layer")
    check_equal(case.get("category"), "abi_boundary", label + ": category")
    check_equal(case.get("verification_state"), "declared_not_live", label + ": declared state")
    verification = case.get("verification", {})
    check_equal(verification.get("method"), "declaration_only", label + ": verification method")
    check_equal(verification.get("live_execution"), False, label + ": no live execution")
    check_equal(
        verification.get("artifact_bytes_included"), False, label + ": no artifact bytes",
    )
    check("artifact" not in case, label + ": no component artifact")
    check("response" not in case, label + ": no fabricated response")

    expected = case.get("expected", {})
    reject_class = expected.get("reject_class")
    check(isinstance(reject_class, str) and bool(reject_class), label + ": reject class")
    check_equal(expected.get("reject_stage"), layer, label + ": reject stage")
    check_equal(expected.get("outcome"), "rejected", label + ": outcome")

    limit = case.get("limit", {})
    relation = limit.get("relation")
    ceiling = limit.get("ceiling")
    observed = limit.get("observed")
    check(isinstance(ceiling, int) and isinstance(observed, int), label + ": numeric limit")
    check(isinstance(limit.get("name"), str) and bool(limit.get("name")), label + ": limit name")
    check(isinstance(limit.get("unit"), str) and bool(limit.get("unit")), label + ": limit unit")
    if relation == "above_ceiling":
        check(observed > ceiling, label + ": observed above ceiling")
    elif relation == "below_required":
        check(observed < ceiling, label + ": observed below requirement")
    elif relation == "present_forbidden":
        check(ceiling == 0 and observed >= 1, label + ": forbidden presence")
    else:
        FAILURES.append("%s: unknown limit relation %r" % (label, relation))
        CHECKS += 1

    evidence_refs = case.get("evidence_refs")
    check(isinstance(evidence_refs, list) and bool(evidence_refs), label + ": evidence refs")
    if not isinstance(evidence_refs, list):
        evidence_refs = []
    grounded = False
    for ref in evidence_refs:
        check(isinstance(ref, str), label + ": evidence ref is text")
        if not isinstance(ref, str):
            continue
        path = Path(ref)
        check(not path.is_absolute(), label + ": evidence ref is repo-relative")
        check(ref.startswith(G5_SOURCE_PREFIX), label + ": evidence ref inside G5 sources")
        check(ref.endswith(G5_SOURCE_SUFFIXES), label + ": evidence ref is G5 source code")
        source = ROOT / ref
        if check(source.is_file(), "%s: evidence ref exists (%s)" % (label, ref)):
            if isinstance(reject_class, str) and reject_class in source.read_text(encoding="utf-8"):
                grounded = True
    check(grounded, label + ": reject class literal grounded in G5 source")


def check_abi_negative(abi_negative: Mapping[str, Any], raw_text: str) -> None:
    check_equal(abi_negative.get("schema"), SCHEMA_ABI_NEGATIVE, "abi_negative: schema")
    check_equal(abi_negative.get("schema_version"), SCHEMA_VERSION, "abi_negative: schema_version")
    check_equal(abi_negative.get("corpus_id"), CORPUS_ID, "abi_negative: corpus_id")
    check_equal(
        abi_negative.get("layers"), list(REQUIRED_NEGATIVE_LAYERS), "abi_negative: layers"
    )
    check_equal(
        abi_negative.get("required_boundary_dimensions"), list(REQUIRED_BOUNDARY_DIMENSIONS),
        "abi_negative: boundary dimensions",
    )
    for forbidden in FORBIDDEN_CORPUS_TEXT:
        check(forbidden not in raw_text, "abi_negative: forbidden text %r" % forbidden)

    cases = abi_negative.get("cases", [])
    check(isinstance(cases, list) and bool(cases), "abi_negative: cases present")
    ids: list[str] = []
    layers: dict[str, int] = {}
    dimensions: set[str] = set()
    request_error_codes: set[str] = set()
    response_error_codes: set[str] = set()
    guest_error_codes: set[str] = set()

    for case in cases:
        case_id = case.get("id")
        label = "abi[%s]" % case_id
        check(
            isinstance(case_id, str) and case_id.startswith(("NEG-", "DECL-")),
            label + ": id prefix",
        )
        ids.append(str(case_id))
        layer = case.get("layer")
        layers[str(layer)] = layers.get(str(layer), 0) + 1
        if case.get("dimension"):
            dimensions.add(str(case.get("dimension")))
        check(layer in REQUIRED_NEGATIVE_LAYERS, label + ": closed layer")
        state = case.get("verification_state")
        check(state in VERIFICATION_STATES, label + ": verification state")
        expected = case.get("expected", {})
        if case.get("category") == "abi_boundary":
            check_equal(layer in DECLARATIVE_LAYERS, True, label + ": boundary layer")
            _check_declarative_case(case)
            continue
        check_equal(expected.get("error_layer"), layer, label + ": error layer attribution")
        check_equal(case.get("category"), layer, label + ": category equals layer")

        if layer in HOST_REQUEST_LAYERS:
            expected_code = expected.get("error_code")
            check(expected_code in hp.ALL_ERROR_CODES, label + ": closed error code")
            request_error_codes.add(str(expected_code))
            request_bytes = decode_blob(case.get("request", {}), label + " request")
            check_protocol_error(
                lambda raw=request_bytes: hp.decode_request(raw),
                str(expected_code),
                label + ": request rejection",
            )
            check_equal(
                case.get("verification_state"), "verified_offline", label + ": offline state",
            )
            check_equal(expected.get("outcome"), "rejected", label + ": outcome")
        elif layer == "guest":
            expected_code = expected.get("error_code")
            guest_error_codes.add(str(expected_code))
            check_equal(expected.get("host_request_accepted"), True, label + ": host accepts request")
            request_bytes = decode_blob(case.get("request", {}), label + " request")
            request_doc = hp.decode_request(request_bytes)
            check_equal(
                hp.encode_request(request_doc), request_bytes, label + ": request round-trip"
            )
            disposition = expected.get("disposition")
            check(disposition in hp.DISPOSITIONS, label + ": declared disposition is closed")
            check(
                expected_code
                in hp.GUEST_ERROR_CODES_BY_DISPOSITION.get(str(disposition), frozenset()),
                label + ": guest error code bucket",
            )
            check_equal(
                expected.get("v25_label"), hp.DISPOSITION_TO_V25.get(str(disposition)),
                label + ": v25 label",
            )
            response_bytes = decode_blob(expected.get("response", {}), label + " response")
            response_doc = hp.decode_response(response_bytes, kind="dispatch")
            check_equal(
                hp.encode_response(response_doc, kind="dispatch"), response_bytes,
                label + ": response round-trip",
            )
            check_equal(response_doc.get("disposition"), disposition, label + ": decoded disposition")
            check_equal(
                response_doc.get("error", {}).get("code"), expected_code, label + ": decoded code"
            )
            check_equal(expected.get("outcome"), "guest_response", label + ": outcome")
            check_equal(
                case.get("verification_state"), "declared_not_live",
                label + ": guest semantics are not live-verified",
            )
        elif layer in HOST_RESPONSE_LAYERS:
            expected_code = expected.get("error_code")
            response_error_codes.add(str(expected_code))
            response_bytes = decode_blob(case.get("response", {}), label + " response")
            verification = case.get("verification", {})
            codec_canonical = verification.get("codec_canonical")
            check_equal(isinstance(codec_canonical, bool), True, label + ": codec_canonical flag")
            if codec_canonical is True:
                check_equal(
                    hp.encode_cbor(hp.decode_cbor(response_bytes)), response_bytes,
                    label + ": response bytes are canonical CBOR",
                )
            else:
                check_protocol_error(
                    lambda raw=response_bytes: hp.decode_cbor(raw),
                    str(expected_code),
                    label + ": response codec rejection",
                )
            check_protocol_error(
                lambda raw=response_bytes: hp.decode_response(raw, kind="dispatch"),
                str(expected_code),
                label + ": response schema rejection",
            )
            check_equal(
                case.get("verification_state"), "verified_offline", label + ": offline state",
            )
            check_equal(expected.get("decode_kind"), "dispatch", label + ": decode kind")
        else:  # pragma: no cover - closed layer set already checked
            FAILURES.append("%s: unhandled layer %r" % (label, layer))
            CHECKS += 1

    check_equal(len(set(ids)), len(ids), "abi_negative: unique ids")
    check_equal(sorted(layers), sorted(REQUIRED_NEGATIVE_LAYERS), "abi_negative: layer coverage")
    check_equal(
        sorted(set(REQUIRED_BOUNDARY_DIMENSIONS) - dimensions), [],
        "abi_negative: boundary dimension coverage",
    )

    # Independent kind coverage (does not trust the declared counts).
    for required_code in (
        "malformed_cbor",
        "noncanonical_cbor",
        "duplicate_key",
        "trailing_bytes",
        "unknown_field",
        "missing_field",
        "invalid_type",
        "invalid_value",
        "unsupported_version",
        "input_too_large",
    ):
        check(
            required_code in request_error_codes,
            "abi_negative: request coverage %s" % required_code,
        )
    for required_code in ("invalid_response", "invalid_value", "missing_field", "unknown_field",
                          "trailing_bytes"):
        check(
            required_code in response_error_codes,
            "abi_negative: response coverage %s" % required_code,
        )
    check_equal(
        sorted(guest_error_codes), ["invalid_input", "unsupported_operation"],
        "abi_negative: guest error coverage",
    )
    length_dimensions = [
        case for case in cases if case.get("dimension") == "call_input_length"
    ]
    check_equal(len(length_dimensions), 2, "abi_negative: 7-byte and 9-byte inputs")
    for case in length_dimensions:
        request_bytes = decode_blob(case["request"], "length coverage")
        request_doc = hp.decode_request(request_bytes)
        check_equal(
            len(request_doc["call"]["input"]), 7 if "LEN-7" in case["id"] else 9,
            "abi_negative: %s input length" % case["id"],
        )
    check_equal(
        abi_negative.get("counts", {}).get("cases"), len(cases), "abi_negative: declared count"
    )
    # No fake PASS anywhere in the negative corpus.
    for case in cases:
        check(
            case.get("expected", {}).get("outcome") in {"rejected", "guest_response"},
            "abi_negative[%s]: no PASS outcome" % case.get("id"),
        )


# ---------------------------------------------------------------------------
# Two-round deterministic generation
# ---------------------------------------------------------------------------


def check_two_round_generation(committed: Mapping[str, bytes]) -> None:
    """Generate twice into TemporaryDirectory outputs and compare everything."""

    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    before = {name: committed[name] for name in GENERATED_FILES}

    with tempfile.TemporaryDirectory(prefix="g6-vectors-round-1-") as tmp1:
        with tempfile.TemporaryDirectory(prefix="g6-vectors-round-2-") as tmp2:
            round_one = Path(tmp1) / "out"
            round_two = Path(tmp2) / "out"
            outputs: list[Path] = []
            for index, out_dir in enumerate((round_one, round_two), start=1):
                proc = subprocess.run(
                    [sys.executable, "-B", str(GENERATOR), "--out-dir", str(out_dir)],
                    cwd=str(ROOT),
                    env=env,
                    capture_output=True,
                    text=True,
                )
                check_equal(
                    proc.returncode,
                    0,
                    "generation round %d exit code (stderr=%r)" % (index, proc.stderr[-400:]),
                )
                check(out_dir.is_dir(), "generation round %d produced an output dir" % index)
                produced = (
                    sorted(item.name for item in out_dir.iterdir()) if out_dir.is_dir() else []
                )
                check_equal(produced, list(GENERATED_FILES), "generation round %d file set" % index)
                outputs.append(out_dir)

            for name in GENERATED_FILES:
                first = (outputs[0] / name).read_bytes() if (outputs[0] / name).is_file() else b""
                second = (outputs[1] / name).read_bytes() if (outputs[1] / name).is_file() else b""
                check_equal(first, second, "two-round byte identity: %s" % name)
                check_equal(sha256(first), sha256(second), "two-round sha256: %s" % name)
                check_equal(first, before[name], "committed corpus matches generation: %s" % name)
                check_equal(
                    sha256(first), sha256(before[name]),
                    "committed sha256 matches generation: %s" % name,
                )

    # The gate only reads the committed corpus: nothing may change on disk.
    for name in GENERATED_FILES:
        check_equal(
            (VECTORS / name).read_bytes(), before[name],
            "committed corpus unchanged: %s" % name,
        )


# ---------------------------------------------------------------------------
# G6-2 formal C17/Rust language trees
# ---------------------------------------------------------------------------

FORMAL_LANGUAGES = ("c17", "rust", "moonbit")
FORMAL_TREE_ROOT = ROOT / "v29" / "wasm" / "languages"
FORMAL_BUILD_SCRIPTS = {
    "c17": "build.sh",
    "rust": "build.sh",
    "moonbit": "build_harness.sh",
}
FORMAL_LOCK_PATHS = {
    "c17": "toolchain.lock",
    "rust": "toolchain.lock",
    "moonbit": "harness/toolchain.lock",
}
G5_CONTRACT_WIT = (
    ROOT / "v29" / "wasm" / "pgagent_wasm" / "contracts"
    / "pgagent-fiber-core-1.0.0-fiber" / "expected.wit"
)
FORMAL_COMPONENT_LIMIT = 65536
MOONBIT_H5C_SHA256 = {
    "guest/moon.mod": "f14e5d222f669d6b2e21e1d2e25878764d8edcbcb1a09f2b2c9667de194fd926",
    "guest/impl/impl.mbt": "56b1492d89f6b41ad53f1067bac8cce1fd42373120672dfd0d9b5efbd9c7d145",
    "guest/impl/bindings.mbt": "3327fad1bcd5f440b4cad312e322a63a1c9d6da90a6b1b622beedddfee31b576",
    "guest/impl/moon.pkg": "eeec1c5d76938e4aa1c8a36e449262225c14fdabe35387d22120a2623b329fd0",
    "guest/gen/cabi/cabi.mbt": "274ff31c3c001dde42ecd4feb8ca77c506166db6293fb9cf0b235fb846b5adf4",
    "guest/gen/cabi/moon.pkg": "df846f78d1152b2296c4031db57f30dbab86c14cd1a4d514611c10e4be423a1b",
    "patches/0001-cabi-allocator.patch": "3a4dabcbb3ba70ef0455143c6ebd89db9db3c9371bd39d5318369e1bcf745700",
    "patches/0002-cabi-post-step.patch": "7304a71e433560b2cc502ea9605108f2ad89b3a7418feeba63999dc6b1c423db",
    "build.sh": "c741260faf21374e7d68bf592742a80c596f64457b36acf8e99181ea71686c3b",
    "toolchain.lock": "759c2922c09c4d09f871ec45cab7adc907e556bcdf8761fb52e4b8fe72cdc2f5",
    "README.md": "1c354ba2a497fa0a718e0311a279274723062df1a7b121feafa46f7621015f06",
    "recheck.sh": "f21350282c59e5d2733fcacab58dda69a3b84ad918d45417d96ba9eba63708cb",
    "wit/expected.wit": "03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90",
}


def _formal_build(language: str, out_dir: Path) -> Path | None:
    tree = FORMAL_TREE_ROOT / language
    script = tree / FORMAL_BUILD_SCRIPTS[language]
    check(script.is_file() and os.access(script, os.X_OK), f"{language}: build.sh is executable")
    check((tree / FORMAL_LOCK_PATHS[language]).is_file(), f"{language}: toolchain lock exists")
    check(not any(tree.rglob("*.wasm")), f"{language}: no generated wasm committed in the tree")
    env = os.environ.copy()
    env["OUT_DIR"] = str(out_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        ["bash", str(script)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
    )
    if completed.returncode != 0:
        check(
            False,
            f"{language}: build.sh failed rc={completed.returncode}: "
            f"{(completed.stderr or completed.stdout)[-1200:]}",
        )
        return None
    return Path(out_dir)


def _formal_tool(argv: list[Any], label: str) -> str | None:
    completed = subprocess.run(
        [str(item) for item in argv],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if completed.returncode != 0:
        check(
            False,
            f"{label}: rc={completed.returncode}: "
            f"{(completed.stderr or completed.stdout)[-1200:]}",
        )
        return None
    return completed.stdout


def _wasmtime_step(wasmtime: str, component: Path, request: bytes) -> subprocess.CompletedProcess[str]:
    invoke = "step([{}])".format(",".join(str(byte) for byte in request))
    return subprocess.run(
        [wasmtime, "run", "--invoke", invoke, str(component)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )


def _invoke_guest(wasmtime: str, component: Path, request: bytes) -> bytes | None:
    completed = _wasmtime_step(wasmtime, component, request)
    if completed.returncode != 0:
        check(
            False,
            f"wasmtime step failed rc={completed.returncode}: "
            f"{(completed.stderr or completed.stdout)[-800:]}",
        )
        return None
    text = (completed.stdout or "").strip()
    match = re.fullmatch(r"ok\(\[(.*)\]\)", text, re.S)
    if match is None:
        check(False, f"wasmtime step returned unexpected shape: {text[:200]!r}")
        return None
    body = match.group(1).strip()
    if not body:
        return b""
    try:
        values = [int(part) for part in re.findall(r"\d+", body)]
        return bytes(values)
    except ValueError:
        check(False, f"wasmtime step returned unparsable bytes: {text[:200]!r}")
        return None


def check_moonbit_h5c_preserved() -> None:
    tree = FORMAL_TREE_ROOT / "moonbit"
    for relative, expected in MOONBIT_H5C_SHA256.items():
        path = tree / relative
        check(path.is_file(), f"moonbit H5c file exists: {relative}")
        if path.is_file():
            check_equal(sha256(path.read_bytes()), expected, f"moonbit H5c bytes unchanged: {relative}")
    cabi = (tree / "harness/guest/gen/cabi/cabi.mbt").read_text(encoding="utf-8")
    impl = (tree / "harness/guest/impl/impl.mbt").read_text(encoding="utf-8")
    check("i32.const 8 i32.add call $moonbit.gc.malloc" in cabi, "moonbit C1 allocator marker 1")
    check("local.get 0 call $moonbit.init_array8" in cabi, "moonbit C1 allocator marker 2")
    check('#export_name("cabi_post_step")' in impl, "moonbit C2 post-return marker 1")
    check("pub fn cabi_post_step" in impl, "moonbit C2 post-return marker 2")
    check("@cabi.cabi_reset()" in impl, "moonbit C2 post-return marker 3")


def check_formal_tree(
    language: str,
    golden: Mapping[str, Any],
    abi_negative: Mapping[str, Any],
    probes: Mapping[str, Any],
) -> dict[str, Any]:
    tree = FORMAL_TREE_ROOT / language
    result: dict[str, Any] = {"language": language, "golden": 0, "guest_negative": 0}
    check(tree.is_dir(), f"{language}: language tree exists")
    with tempfile.TemporaryDirectory(prefix=f"g6-{language}-a-") as first, \
            tempfile.TemporaryDirectory(prefix=f"g6-{language}-b-") as second:
        built_first = _formal_build(language, Path(first))
        built_second = _formal_build(language, Path(second))
        if built_first is None or built_second is None:
            return result
        names = ("core.wasm", "component.wasm", "declared.wasm", "build.json")
        for name in names:
            left = Path(first) / name
            right = Path(second) / name
            check(left.is_file() and right.is_file(), f"{language}: build emits {name}")
            if left.is_file() and right.is_file():
                check_equal(left.read_bytes(), right.read_bytes(), f"{language}: two-round identical {name}")
        declared = Path(first) / "declared.wasm"
        if not declared.is_file():
            return result
        metadata = json.loads((Path(first) / "build.json").read_text(encoding="utf-8"))
        check_equal(metadata.get("language"), language, f"{language}: build metadata language")
        check(bool(metadata.get("toolchain")), f"{language}: build metadata records toolchain")
        check(
            bool(metadata.get("gates", {}).get("two_round_digest_match")),
            f"{language}: build metadata records two-round digest match",
        )
        artifacts = metadata.get("artifacts", {})
        for key in ("core", "component", "declared"):
            entry = artifacts.get(key)
            check(isinstance(entry, Mapping), f"{language}: build metadata has {key}")
            if not isinstance(entry, Mapping):
                continue
            relative = entry.get("file") or entry.get("path")
            check(isinstance(relative, str), f"{language}: build metadata names {key}")
            if not isinstance(relative, str):
                continue
            artifact = Path(first) / relative
            check(artifact.is_file(), f"{language}: build emits {relative}")
            if artifact.is_file():
                raw = artifact.read_bytes()
                check_equal(len(raw), entry.get("bytes"), f"{language}: {key} size matches metadata")
                check_equal(sha256(raw), entry.get("sha256"), f"{language}: {key} digest matches metadata")
        size = declared.stat().st_size
        check(size <= FORMAL_COMPONENT_LIMIT, f"{language}: declared component within 65536 B ({size})")
        wasm_tools = shutil.which("wasm-tools")
        check(wasm_tools is not None, f"{language}: wasm-tools is available")
        if wasm_tools is None:
            return result
        check(
            _formal_tool([wasm_tools, "validate", declared], f"{language}: wasm-tools validate") is not None,
            f"{language}: declared component validates",
        )
        check(
            _formal_tool(
                [wasm_tools, "component", "targets", G5_CONTRACT_WIT, "--world", "fiber", declared],
                f"{language}: component targets",
            ) is not None,
            f"{language}: component targets the frozen fiber world",
        )
        printed = _formal_tool([wasm_tools, "print", declared], f"{language}: wasm-tools print")
        if printed is not None:
            check("(import " not in printed, f"{language}: component has zero imports")
        wit = _formal_tool([wasm_tools, "component", "wit", declared], f"{language}: component wit")
        if wit is not None:
            check(
                "export step: func(input: list<u8>) -> result<list<u8>, string>;" in wit,
                f"{language}: component exports exact step signature",
            )
            if language == "moonbit" and printed is not None:
                check(
                    "(post-return $cabi_post_step)" in printed,
                    "moonbit: component wires cabi_post_step post-return",
                )
        wasmtime = shutil.which("wasmtime")
        check(wasmtime is not None, f"{language}: wasmtime CLI is available")
        if wasmtime is None:
            return result
        for case in golden["cases"]:
            request = base64.b64decode(case["request"]["data"], validate=True)
            expected = base64.b64decode(case["response"]["data"], validate=True)
            repeat = max(1, int(case.get("repeat_count", 1) or 1))
            for run in range(repeat):
                actual = _invoke_guest(wasmtime, declared, request)
                if actual is not None:
                    check_equal(actual, expected, f"{language}: golden {case['id']} run {run + 1}")
            result["golden"] += 1
        for case in abi_negative["cases"]:
            if case.get("layer") != "guest":
                continue
            request = base64.b64decode(case["request"]["data"], validate=True)
            expected = base64.b64decode(case["expected"]["response"]["data"], validate=True)
            actual = _invoke_guest(wasmtime, declared, request)
            if actual is not None:
                check_equal(actual, expected, f"{language}: guest negative {case['id']}")
            result["guest_negative"] += 1
        for case in probes["cases"]:
            request = base64.b64decode(case["request"]["data"], validate=True)
            if case["id"] == "PROBE-GUEST-UNKNOWN-01":
                expected = base64.b64decode(case["expected"]["response"]["data"], validate=True)
                actual = _invoke_guest(wasmtime, declared, request)
                if actual is not None:
                    check_equal(actual, expected, f"{language}: probe {case['id']}")
            elif case["id"] == "PROBE-GUEST-TRAP-01":
                completed = _wasmtime_step(wasmtime, declared, request)
                check_equal(completed.returncode != 0, True, f"{language}: probe trap rc")
                check(
                    "wasm trap" in (completed.stderr or ""),
                    f"{language}: probe trap diagnostic: {(completed.stderr or '')[-400:]}",
                )
            elif case["id"] == "PROBE-GUEST-DENIED-01":
                completed = _wasmtime_step(wasmtime, declared, request)
                check_equal(completed.returncode, 0, f"{language}: probe denied rc")
                check_equal(
                    (completed.stdout or "").strip(), 'err("guest step denied")',
                    f"{language}: probe denied ABI result",
                )
            result["probes"] = result.get("probes", 0) + 1
    return result


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def run() -> dict[str, Any]:
    golden, golden_raw, golden_text = load_document(GOLDEN_PATH, "golden.json")
    abi_negative, abi_raw, abi_text = load_document(ABI_NEGATIVE_PATH, "abi-negative.json")
    probes, probes_raw, probes_text = load_document(PROBES_PATH, "probes.json")
    manifest, manifest_raw, _manifest_text = load_document(MANIFEST_PATH, "manifest.json")

    raw_documents = {
        "golden.json": golden_raw,
        "abi-negative.json": abi_raw,
        "probes.json": probes_raw,
    }
    committed = {
        "golden.json": golden_raw,
        "abi-negative.json": abi_raw,
        "manifest.json": manifest_raw,
        "probes.json": probes_raw,
    }

    check_manifest(manifest, golden, abi_negative, probes, raw_documents)
    check_golden(golden, golden_text)
    check_dispositions(golden)
    check_probes(probes, probes_text)
    check_abi_negative(abi_negative, abi_text)
    check_two_round_generation(committed)
    check_moonbit_h5c_preserved()
    formal = {
        language: check_formal_tree(language, golden, abi_negative, probes)
        for language in FORMAL_LANGUAGES
    }

    return {
        "total": manifest["counts"]["total_vectors"],
        "golden": len(golden["cases"]),
        "dispositions": len(golden["disposition_examples"]),
        "probes": len(probes["cases"]),
        "abi_negative": len(abi_negative["cases"]),
        "negative_layers": len(manifest["required_negative_layers"]),
        "declared": abi_negative["counts"]["by_verification_state"].get("declared_not_live", 0),
        "formal_trees": formal,
    }


def main() -> int:
    summary: dict[str, Any] | None = None
    try:
        summary = run()
    except Exception as exc:  # noqa: BLE001 - the gate fails closed with a code
        FAILURES.append("unexpected %s: %s" % (type(exc).__name__, exc))
        traceback.print_exc()

    if FAILURES or summary is None:
        print("[failed] v29 g6 vectors; checks=%d; failures=%d" % (CHECKS, len(FAILURES)))
        for item in FAILURES[:40]:
            print("  - %s" % item)
        if len(FAILURES) > 40:
            print("  ... %d more" % (len(FAILURES) - 40))
        return 1

    print(
        "[passed] v29 g6 vectors; cases={total}; golden={golden}; dispositions={dispositions}; "
        "abi_negative={abi_negative}; probes={probes}; negative_layers={negative_layers}; "
        "not_live={declared}; checks={checks}; two_round=identical".format(
            checks=CHECKS, **summary
        )
    )
    formal = summary.get("formal_trees", {})
    if formal:
        print(
            "[passed] v29 g6 formal trees; "
            + "; ".join(
                f"{language}=golden/{item['golden']}/guest-negative/{item['guest_negative']}/probes/{item.get('probes', 0)}"
                for language, item in sorted(formal.items())
            )
            + f"; checks={CHECKS}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
