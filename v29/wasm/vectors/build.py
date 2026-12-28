#!/usr/bin/env python3
"""V29 G6-1-04: deterministic generator for the formal G6 vector corpus.

The generator writes exactly three files into ``--out-dir``:

* ``golden.json``       — frozen G6 dispatch semantics, positive request/response
  vectors plus one valid canonical response example per closed disposition;
* ``abi-negative.json`` — Host request/response codec+schema negatives, guest
  semantics negatives, and declarative G5 ABI/resource boundary cases;
* ``manifest.json``     — corpus metadata, file digests, counts, required case
  ids, limits, and the explicit non-claims.

Every CBOR byte string, digest, and count is derived from the authoritative
``v29.runtime.harness_protocol`` codec and from
``v29.contracts.envelope.canonical_json_bytes``.  There are no timestamps,
random values, network calls, database connections, or external dependencies,
so two independent runs must be byte identical.

Frozen semantics reference: ``docs/designs/v29-g6-guest-contract-2026-12-28.md``
section 4.6 (deterministic dispatch: ``call.input`` is exactly 8-byte big-endian
unsigned N, ``0 <= N <= Uint53``; success output is the canonical S1 JSON
``{"output":{"value":N},"status":"ok","usage":null}``; the response envelope
omits ``usage``).

Usage::

    uv run --frozen python v29/wasm/vectors/build.py
    uv run --frozen python v29/wasm/vectors/build.py --out-dir /tmp/g6-vectors
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:  # ``python v29/wasm/vectors/build.py`` has no repo root on sys.path
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
import v29.runtime.harness_protocol as hp  # noqa: E402

# ---------------------------------------------------------------------------
# Corpus identity and frozen baseline metadata (no volatile values)
# ---------------------------------------------------------------------------

SCHEMA_GOLDEN = "v29-g6-vectors-golden-v1"
SCHEMA_ABI_NEGATIVE = "v29-g6-vectors-abi-negative-v1"
SCHEMA_MANIFEST = "v29-g6-vectors-manifest-v1"
SCHEMA_PROBES = "v29-g6-vectors-probes-v1"
SCHEMA_VERSION = 1
REVISION = 2
CORPUS_ID = "v29-g6-vectors-v1"
TASK_ID = "G6-1-04"
PROBE_SEMANTICS_ID = "g6-formal-probe-ops-v1"
PROBE_GUEST_LANGUAGES = ("c17", "rust", "moonbit")
PROBE_UNKNOWN_OP = "g6.unknown"
PROBE_TRAP_OP = "g6.trap"
PROBE_DENIED_OP = "g6.denied"
PROBE_UNKNOWN_DETAIL = "guest step outcome could not be determined"
PROBE_DENIED_DETAIL = "guest step denied"
REVISION2_BASELINE = {
    "contract_revision": 2,
    "engine": {"name": "wasmtime", "version": "52.0.1"},
    "g5_profile": {
        "name": "g5h",
        "versions": [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25],
        "unknown_probe": 26,
    },
}

SOURCE_HEAD = "b1f63b71109324407304b884832416cab2990860"
CONTRACT_FREEZE_HEAD = "ffc4eb47a9e9c855b8b24ab9cb4bf595d03c08a1"
PLAN_DOC = "docs/plans/v29-g6-deep-plan-2026-12-28.md"
CONTRACT_DOC = "docs/designs/v29-g6-guest-contract-2026-12-28.md"
AUDIT_DOC = "docs/reviews/v29-g6-baseline-audit.md"

SEMANTICS_ID = "g6-dispatch-u53-v1"
DISPOSITION_SEMANTICS_ID = "g6-response-disposition-example-v1"
SEMANTICS_IDS = (SEMANTICS_ID, DISPOSITION_SEMANTICS_ID)

G5H_VERSIONS = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
                19, 20, 21, 22, 23, 24)
UNKNOWN_PROBE = 25
ENGINE_NAME = "wasmtime"
ENGINE_VERSION = "52.0.1"
G5_COMPONENT_LIMIT = 65_536

DISPATCH_KEY = "slot:tools:main"
DISPATCH_OP = "invoke"
UNSUPPORTED_OP = "g6.unsupported"
BUDGET = {
    "depth": 1,
    "fuel": 10_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 16_777_216,
    "output_bytes": 1_048_576,
    "table_elements": 1_024,
}

# The artifact identity is fixed: every vector addresses the same logical
# artifact and build, exactly like a real dispatch lane.
LOGICAL_ARTIFACT_ID = "6f1d0f6e-3c2b-5a4a-9a1e-2b7c9d0e4f10"
BUILD_ID = "9b2e4c11-7a3d-5f68-8c02-1d4e6f809132"

#: Required golden N coverage (guest contract section 4.6).
REQUIRED_N = (0, 1, 42, 255, 256, 65_535, 4_294_967_295, hp.UINT53_MAX)

#: Required negative layers and declarative boundary dimensions.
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

#: Closed reject classes, each grounded in the current G5 source tree.  The
#: standalone gate re-reads ``evidence_refs`` and requires the literal string.
G5_REJECT_CLASSES = frozenset({
    "binary_size_limit",
    "imports_mismatch",
    "exports_mismatch",
    "memory_exceeded",
    "table_exceeded",
    "fuel_exhausted",
    "input_too_large",
    "output_too_large",
    "depth_exceeded",
})

LIMITS = {
    "component_bytes": G5_COMPONENT_LIMIT,
    "depth": hp.BUDGET_DEPTH,
    "document_bytes": hp.MAX_DOCUMENT_BYTES,
    "fuel": hp.MAX_FUEL,
    "input_bytes": hp.MAX_INPUT_BYTES,
    "memory_bytes": hp.MAX_MEMORY_BYTES,
    "output_bytes": hp.MAX_OUTPUT_BYTES,
    "state_bytes": hp.MAX_STATE_BYTES,
    "table_elements": hp.MAX_TABLE_ELEMENTS,
}

ABI = {
    "abi_version": hp.S1_ABI_VERSION,
    "contract_id": "pgagent:fiber-core@1.0.0#fiber",
    "export": "step: func(input: list<u8>) -> result<list<u8>, string>",
    "guest_input": "complete canonical v29-harness-envelope-v1 request CBOR",
    "guest_output": "complete canonical v29-harness-envelope-v1 response CBOR",
    "package": "pgagent:fiber-core",
    "version": "1.0.0",
    "world": "fiber",
}

PROTOCOL = {
    "canonical_json_module": "v29.contracts.envelope",
    "cbor_decoder": "v29.runtime.harness_protocol.decode_cbor",
    "cbor_encoder": "v29.runtime.harness_protocol.encode_cbor",
    "cbor_profile_id": hp.CBOR_PROFILE_ID,
    "codec_module": "v29.runtime.harness_protocol",
    "digest_domains": sorted(hp.DIGEST_DOMAINS),
    "dispositions": sorted(hp.DISPOSITIONS),
    "envelope_version": hp.ENVELOPE_VERSION,
    "output_schema_version": hp.OUTPUT_SCHEMA_VERSION,
    "protocol_id": hp.PROTOCOL_ID,
    "request_kinds": sorted(hp.REQUEST_KINDS),
    "response_keys": sorted(hp.RESPONSE_KEYS),
    "response_required_keys": sorted(hp.RESPONSE_REQUIRED_KEYS),
    "uint53_max": hp.UINT53_MAX,
}

BASELINE = {
    "contract_freeze_head": CONTRACT_FREEZE_HEAD,
    "engine": {
        "coordinate_source": AUDIT_DOC,
        "name": ENGINE_NAME,
        "version": ENGINE_VERSION,
    },
    "g5_profile": {
        "name": "g5h",
        "unknown_probe": UNKNOWN_PROBE,
        "versions": list(G5H_VERSIONS),
    },
    "source_head": SOURCE_HEAD,
}

FROZEN_SEMANTICS = {
    "business_output_json": '{"output":{"value":N},"status":"ok","usage":null}',
    "contract_reference": CONTRACT_DOC + " section 4.6",
    "guest_error_codes": {
        disposition: sorted(codes)
        for disposition, codes in sorted(hp.GUEST_ERROR_CODES_BY_DISPOSITION.items())
    },
    "input_encoding": "call.input is exactly 8 bytes, big-endian unsigned integer N",
    "input_range": {"max": hp.UINT53_MAX, "min": 0},
    "response_envelope": {
        "disposition": "ok",
        "usage": "omitted",
        "v": hp.ENVELOPE_VERSION,
    },
    "semantics_id": SEMANTICS_ID,
    "unsupported_op_response": {"disposition": "refused", "error_code": "unsupported_operation"},
    "invalid_input_response": {"disposition": "error", "error_code": "invalid_input"},
    "business_output": "canonical S1 JSON, UTF-8, compact, sorted keys, no trailing LF",
}

STATEMENTS = [
    "旧 preflight vectors（scratch/g6-preflight/vectors、preflight-step-v1、input || b\":g6\"）只作 schema 与分类方法的 seed only；本 corpus 的 request/response 字节、business JSON 与 digest 全部重新生成，且不复制任何旧 component 二进制。",
    "本 corpus 是 G6-1-04 vector contract lock（not G6 PASS），不是 G6 PASS、不是 live G5 证据、不是 C17/Rust/MoonBit 语言树证据，不激活 production。",
    "ABI/resource 边界只声明 expected layer 与 reject class；verification_state=declared_not_live 明确表示未做 live G5 执行，因此不得读作 live PASS。",
    "manifest 只对 golden.json 与 abi-negative.json 计算 SHA-256，因此没有 self-referential digest；manifest 自身不进入任何 digest。",
    "生成器不使用时间戳、随机数、网络或数据库；两轮独立生成必须字节一致（G6Vectors_Locked 与 TwoRoundGenVerify_Identical 的最小机器前提）。",
]

NOT_CLAIMED = [
    "g6_pass",
    "language_tree_evidence",
    "live_g5_evidence",
    "live_language_guest_semantics",
    "production_activation",
]

# ---------------------------------------------------------------------------
# Small deterministic helpers
# ---------------------------------------------------------------------------


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _uuid(name: str) -> str:
    """Deterministic, version-stable UUID text (no randomness)."""

    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g6-vectors/" + name))


def _blob(raw: bytes, *, include_hex: bool = False) -> dict[str, Any]:
    blob: dict[str, Any] = {
        "data": base64.b64encode(raw).decode("ascii"),
        "encoding": "base64",
        "length": len(raw),
        "sha256": _sha256(raw),
    }
    if include_hex:
        blob["hex"] = raw.hex()
    return blob


def _json_bytes(value: Any) -> bytes:
    """Strict deterministic JSON: sorted keys, two-space indent, trailing LF."""

    text = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")


def _business_json(n: int) -> bytes:
    """Canonical S1 business output for the frozen dispatch semantics.

    The frozen text form is asserted against the repository canonical-JSON
    encoder so a drift in either side fails generation instead of shipping a
    weaker vector.
    """

    raw = canonical_json_bytes({"output": {"value": n}, "status": "ok", "usage": None})
    frozen = ('{"output":{"value":%d},"status":"ok","usage":null}' % n).encode("utf-8")
    if raw != frozen:
        raise AssertionError("canonical S1 JSON drifted: %r != %r" % (raw, frozen))
    if raw.endswith(b"\n"):
        raise AssertionError("canonical S1 JSON must not end with LF")
    return raw


# ---------------------------------------------------------------------------
# Harness envelope-v1 request/response construction
# ---------------------------------------------------------------------------


def _dispatch_request(
    case_id: str,
    input_bytes: bytes,
    *,
    op: str = DISPATCH_OP,
    budget: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build the closed Harness request shape used by the Host gateway."""

    return {
        "v": hp.ENVELOPE_VERSION,
        "kind": "dispatch",
        "harness": {
            "abi_version": hp.S1_ABI_VERSION,
            "build_id": BUILD_ID,
            "logical_artifact_id": LOGICAL_ARTIFACT_ID,
        },
        "assoc": {
            "attempt": 1,
            "effect_id": _uuid(case_id + "/effect"),
            "episode_id": _uuid(case_id + "/episode"),
            "fence": 1,
            "fiber_id": _uuid(case_id + "/fiber"),
            "harness_attempt_id": _uuid(case_id + "/attempt"),
        },
        "call": {
            "budget": dict(budget or BUDGET),
            "input": input_bytes,
            "key": DISPATCH_KEY,
            "op": op,
        },
        "expect": {"output_schema_version": hp.OUTPUT_SCHEMA_VERSION},
    }


def _encode_request(case_id: str, input_bytes: bytes, **kwargs: Any) -> tuple[dict[str, Any], bytes]:
    doc = _dispatch_request(case_id, input_bytes, **kwargs)
    raw = hp.encode_request(doc)
    return hp.decode_request(raw), raw


def _encode_ok_response(n: int) -> tuple[dict[str, Any], bytes]:
    doc = {"v": hp.ENVELOPE_VERSION, "disposition": "ok", "output": _business_json(n)}
    raw = hp.encode_response(doc, kind="dispatch")
    return hp.decode_response(raw, kind="dispatch"), raw


def _encode_guest_response(
    disposition: str, error_code: str, detail: str
) -> tuple[dict[str, Any], bytes]:
    doc = {
        "v": hp.ENVELOPE_VERSION,
        "disposition": disposition,
        "error": {"code": error_code, "detail": detail},
    }
    raw = hp.encode_response(doc, kind="dispatch")
    return hp.decode_response(raw, kind="dispatch"), raw


def _digests(request: bytes, response: bytes, input_bytes: bytes | None = None,
             output: bytes | None = None) -> dict[str, str]:
    digests = {
        "request": hp.request_digest(request),
        "response": hp.response_digest(response),
    }
    if input_bytes is not None:
        digests["input"] = hp.input_digest(input_bytes)
    if output is not None:
        digests["output"] = hp.output_digest(output)
    return digests


# ---------------------------------------------------------------------------
# Golden corpus
# ---------------------------------------------------------------------------

GOLDEN_N = (
    (0, ["8_byte_binary", "zero"]),
    (1, ["8_byte_binary", "one"]),
    (42, ["8_byte_binary"]),
    (255, ["8_byte_binary", "ff_byte_present", "uint8_max"]),
    (256, ["8_byte_binary", "uint8_boundary"]),
    (65_535, ["8_byte_binary", "ff_byte_present", "uint16_max"]),
    (4_294_967_295, ["8_byte_binary", "ff_byte_present", "uint32_max"]),
    (hp.UINT53_MAX, ["8_byte_binary", "ff_byte_present", "uint53_max"]),
)
REPEAT_N = 7
REPEAT_COUNT = 3
GOLDEN_REQUIRED_TAGS = (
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


def _golden_case(n: int, tags: Sequence[str], *, repeat_count: int = 1) -> dict[str, Any]:
    case_id = (
        "GOLD-REPEAT-N-%016d" % n if repeat_count > 1 else "GOLD-DISPATCH-N-%016d" % n
    )
    input_bytes = n.to_bytes(8, "big")
    request_doc, request_bytes = _encode_request(case_id, input_bytes)
    response_doc, response_bytes = _encode_ok_response(n)
    business = response_doc["output"]

    if request_doc["call"]["input"] != input_bytes:
        raise AssertionError("%s: request input round-trip drifted" % case_id)

    return {
        "category": "dispatch_ok",
        "digests": _digests(request_bytes, response_bytes, input_bytes, business),
        "expected": {
            "business_output": {
                **_blob(business),
                "canonical_json": True,
                "utf8": business.decode("utf-8"),
            },
            "disposition": "ok",
            "error": "absent",
            "kind": "dispatch",
            "layer": "guest",
            "repeat_stable": repeat_count > 1,
            "response_keys": sorted(response_doc),
            "usage": "omitted",
            "v25_label": hp.DISPOSITION_TO_V25["ok"],
        },
        "id": case_id,
        "input": _blob(input_bytes, include_hex=True),
        "n": n,
        "repeat_count": repeat_count,
        "request": _blob(request_bytes),
        "response": _blob(response_bytes),
        "semantics": SEMANTICS_ID,
        "tags": list(tags),
    }


def _disposition_examples() -> list[dict[str, Any]]:
    """One valid canonical response example per closed disposition.

    ``ok``/``error``/``refused`` are producible by the frozen baseline guest;
    ``unknown`` is a closed-set encoding example only, because the frozen
    deterministic dispatch semantics define no unknown path.
    """

    examples: list[dict[str, Any]] = []

    def add(
        example_id: str,
        *,
        case_id: str,
        input_bytes: bytes,
        op: str,
        disposition: str,
        error_code: str | None,
        detail: str,
        baseline_producible: bool,
        notes: str,
    ) -> None:
        request_doc, request_bytes = _encode_request(case_id, input_bytes, op=op)
        if disposition == "ok":
            response_doc, response_bytes = _encode_ok_response(
                int.from_bytes(input_bytes, "big")
            )
        else:
            assert error_code is not None
            response_doc, response_bytes = _encode_guest_response(
                disposition, error_code, detail
            )
        expected: dict[str, Any] = {
            "baseline_producible": baseline_producible,
            "disposition": disposition,
            "error_code": error_code,
            "layer": "guest",
            "response_keys": sorted(response_doc),
            "usage": "omitted",
            "v25_label": hp.DISPOSITION_TO_V25[disposition],
        }
        if disposition == "ok":
            expected["business_output"] = _blob(response_doc["output"])
        example = {
            "category": "response_disposition",
            "digests": _digests(
                request_bytes,
                response_bytes,
                request_doc["call"]["input"],
                response_doc.get("output"),
            ),
            "expected": expected,
            "id": example_id,
            "notes": notes,
            "request": _blob(request_bytes),
            "response": _blob(response_bytes),
            "semantics": SEMANTICS_ID if baseline_producible else DISPOSITION_SEMANTICS_ID,
        }
        examples.append(example)

    add(
        "DISP-OK-01",
        case_id="DISP-OK-01",
        input_bytes=(42).to_bytes(8, "big"),
        op=DISPATCH_OP,
        disposition="ok",
        error_code=None,
        detail="",
        baseline_producible=True,
        notes="Frozen dispatch success: disposition ok, business output is the canonical S1 JSON for N=42, usage omitted.",
    )
    add(
        "DISP-ERROR-01",
        case_id="DISP-ERROR-01",
        input_bytes=b"\x00\x00\x00\x00\x00\x00\x2a",
        op=DISPATCH_OP,
        disposition="error",
        error_code="invalid_input",
        detail="call.input must be exactly 8 bytes",
        baseline_producible=True,
        notes="Guest-level invalid input: a 7-byte call.input yields error/invalid_input, never a Host error code.",
    )
    add(
        "DISP-REFUSED-01",
        case_id="DISP-REFUSED-01",
        input_bytes=(42).to_bytes(8, "big"),
        op=UNSUPPORTED_OP,
        disposition="refused",
        error_code="unsupported_operation",
        detail="operation is not supported by the G6 baseline guest",
        baseline_producible=True,
        notes="Guest-level unsupported op: an unknown dispatch op yields refused/unsupported_operation.",
    )
    add(
        "DISP-UNKNOWN-01",
        case_id="DISP-UNKNOWN-01",
        input_bytes=(42).to_bytes(8, "big"),
        op=DISPATCH_OP,
        disposition="unknown",
        error_code="outcome_unknown",
        detail="outcome unknown",
        baseline_producible=False,
        notes="Closed-set encoding example only: the frozen deterministic dispatch guest must not return unknown for this request; this vector locks the canonical unknown encoding and its V25 label.",
    )
    return examples


def build_golden() -> dict[str, Any]:
    cases = [_golden_case(n, tags) for n, tags in GOLDEN_N]
    cases.append(_golden_case(REPEAT_N, ["8_byte_binary", "repeat"], repeat_count=REPEAT_COUNT))
    examples = _disposition_examples()
    tag_counts: dict[str, int] = {}
    for case in cases:
        for tag in case["tags"]:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    return {
        "abi": ABI,
        "baseline": BASELINE,
        "cases": cases,
        "corpus_id": CORPUS_ID,
        "counts": {
            "cases": len(cases),
            "disposition_examples": len(examples),
            "tags": dict(sorted(tag_counts.items())),
        },
        "disposition_examples": examples,
        "limits": LIMITS,
        "protocol": PROTOCOL,
        "required_dispositions": sorted(hp.DISPOSITIONS),
        "required_n": list(REQUIRED_N),
        "required_tags": list(GOLDEN_REQUIRED_TAGS),
        "schema": SCHEMA_GOLDEN,
        "schema_version": SCHEMA_VERSION,
        "semantics": FROZEN_SEMANTICS,
    }


# ---------------------------------------------------------------------------
# ABI-negative corpus
# ---------------------------------------------------------------------------


class _Delete:
    """Sentinel used by the request-mutation helper to drop a field."""

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return "<delete>"


_DELETE = _Delete()


def _host_request_case(
    case_id: str,
    *,
    layer: str,
    error_class: str,
    error_code: str,
    request_bytes: bytes,
    mutation: str,
    description: str,
) -> dict[str, Any]:
    return {
        "category": layer,
        "description": description,
        "error_class": error_class,
        "expected": {
            "error_code": error_code,
            "error_layer": layer,
            "outcome": "rejected",
        },
        "id": case_id,
        "layer": layer,
        "mutation": mutation,
        "request": _blob(request_bytes),
        "verification": {
            "assertion": "HarnessProtocolError.code == expected.error_code",
            "method": "v29.runtime.harness_protocol.decode_request",
        },
        "verification_state": "verified_offline",
    }


def _guest_case(
    case_id: str,
    *,
    dimension: str,
    description: str,
    request_bytes: bytes,
    disposition: str,
    error_code: str,
    detail: str,
    response_bytes: bytes,
) -> dict[str, Any]:
    return {
        "category": "guest",
        "description": description,
        "dimension": dimension,
        "expected": {
            "disposition": disposition,
            "error_code": error_code,
            "error_layer": "guest",
            "host_request_accepted": True,
            "outcome": "guest_response",
            "response": _blob(response_bytes),
            "v25_label": hp.DISPOSITION_TO_V25[disposition],
        },
        "id": case_id,
        "layer": "guest",
        "request": _blob(request_bytes),
        "verification": {
            "live_execution": False,
            "method": "declared guest semantics (contract section 4.6) plus offline response-codec validation",
        },
        "verification_state": "declared_not_live",
    }


def _response_case(
    case_id: str,
    *,
    layer: str,
    error_class: str,
    error_code: str,
    response_bytes: bytes,
    mutation: str,
    description: str,
    codec_canonical: bool,
) -> dict[str, Any]:
    return {
        "category": layer,
        "description": description,
        "error_class": error_class,
        "expected": {
            "decode_kind": "dispatch",
            "error_code": error_code,
            "error_layer": layer,
            "outcome": "rejected",
        },
        "id": case_id,
        "layer": layer,
        "mutation": mutation,
        "response": _blob(response_bytes),
        "verification": {
            "codec_canonical": codec_canonical,
            "method": "v29.runtime.harness_protocol.decode_response(data, kind='dispatch')",
        },
        "verification_state": "verified_offline",
    }


def _declarative_case(
    case_id: str,
    *,
    dimension: str,
    layer: str,
    reject_class: str,
    limit: Mapping[str, Any],
    description: str,
    notes: str,
    evidence_refs: Sequence[str],
) -> dict[str, Any]:
    if reject_class not in G5_REJECT_CLASSES:
        raise AssertionError("unknown G5 reject class: %s" % reject_class)
    return {
        "category": "abi_boundary",
        "description": description,
        "dimension": dimension,
        "evidence_refs": list(evidence_refs),
        "expected": {
            "outcome": "rejected",
            "reject_class": reject_class,
            "reject_stage": layer,
        },
        "id": case_id,
        "layer": layer,
        "limit": dict(limit),
        "notes": notes,
        "verification": {
            "artifact_bytes_included": False,
            "live_execution": False,
            "method": "declaration_only",
        },
        "verification_state": "declared_not_live",
    }


def _request_negatives() -> list[dict[str, Any]]:
    _doc, base = _encode_request("NEG-REQUEST-BASE", (42).to_bytes(8, "big"))
    pair = hp.encode_cbor({"v": 1})
    if pair[0] != 0xA1 or base[0] != 0xA6:
        raise AssertionError("unexpected canonical map headers for request mutations")
    count = base[0] & 0x1F
    duplicated = bytes([0xA0 | (count + 1)]) + pair[1:] + base[1:]
    noncanonical = bytes([0xB8, count]) + base[1:]

    def mutated(**changes: Any) -> bytes:
        doc = hp.decode_cbor(base)
        for path, value in changes.items():
            keys = path.split("__")
            target: Any = doc
            for key in keys[:-1]:
                target = target[key]
            if value is _DELETE:
                del target[keys[-1]]
            else:
                target[keys[-1]] = value
        return hp.encode_cbor(doc)

    return [
        _host_request_case(
            "NEG-HOST-REQ-CODEC-MALFORMED-01",
            layer="host_request_codec",
            error_class="codec",
            error_code="malformed_cbor",
            request_bytes=base[:20],
            mutation="truncate the canonical request inside the top-level map",
            description="A truncated request document is malformed CBOR and must never be best-effort parsed.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-CODEC-NONCANONICAL-01",
            layer="host_request_codec",
            error_class="codec",
            error_code="noncanonical_cbor",
            request_bytes=noncanonical,
            mutation="top-level map header re-encoded with a non-shortest one-byte length",
            description="A non-shortest top-level map length violates the deterministic CBOR profile.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-CODEC-DUPLICATE-01",
            layer="host_request_codec",
            error_class="codec",
            error_code="duplicate_key",
            request_bytes=duplicated,
            mutation="duplicate the first top-level key/value pair",
            description="Duplicate keys are rejected at every map level, including the request root.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-CODEC-TRAILING-01",
            layer="host_request_codec",
            error_class="codec",
            error_code="trailing_bytes",
            request_bytes=base + b"\x00",
            mutation="append one zero byte after the canonical request item",
            description="Trailing bytes after the single canonical request item are rejected.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-SCHEMA-UNKNOWN-FIELD-01",
            layer="host_request_schema",
            error_class="schema",
            error_code="unknown_field",
            request_bytes=mutated(principal="host"),
            mutation="add an undeclared top-level field",
            description="The request schema is closed; an extra top-level field is rejected, never silently ignored.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-SCHEMA-MISSING-FIELD-01",
            layer="host_request_schema",
            error_class="schema",
            error_code="missing_field",
            request_bytes=mutated(expect=_DELETE),
            mutation="drop the required top-level expect field",
            description="Every required top-level field must be present.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-SCHEMA-INVALID-TYPE-01",
            layer="host_request_schema",
            error_class="schema",
            error_code="invalid_type",
            request_bytes=mutated(v="1"),
            mutation="encode the version field as text instead of an unsigned integer",
            description="Field types are closed: a text version is invalid_type, not a coerced integer.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-SCHEMA-INVALID-VALUE-01",
            layer="host_request_schema",
            error_class="schema",
            error_code="invalid_value",
            request_bytes=mutated(assoc__fence=2, assoc__attempt=1),
            mutation="set assoc.fence greater than assoc.attempt",
            description="Cross-field invariants are enforced: fence must not exceed attempt.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-SCHEMA-UNSUPPORTED-VERSION-01",
            layer="host_request_schema",
            error_class="schema",
            error_code="unsupported_version",
            request_bytes=mutated(v=2),
            mutation="set the envelope version to 2",
            description="Only envelope version 1 is supported; there is no downgrade or negotiation path.",
        ),
        _host_request_case(
            "NEG-HOST-REQ-RESOURCE-INPUT-BUDGET-01",
            layer="host_request_schema",
            error_class="resource",
            error_code="input_too_large",
            request_bytes=mutated(call__budget={"depth": 1, "fuel": 10_000_000,
                                                "input_bytes": 8, "memory_bytes": 16_777_216,
                                                "output_bytes": 1_048_576, "table_elements": 1_024}),
            mutation="declare budget.input_bytes = 8 for a larger canonical request document",
            description="The canonical request document must fit budget.input_bytes; the size check is per layer.",
        ),
    ]


def _guest_negatives() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    def add(case_id: str, *, dimension: str, input_bytes: bytes, op: str,
            disposition: str, error_code: str, detail: str, description: str) -> None:
        _doc, request_bytes = _encode_request(case_id, input_bytes, op=op)
        _response_doc, response_bytes = _encode_guest_response(disposition, error_code, detail)
        cases.append(
            _guest_case(
                case_id,
                dimension=dimension,
                description=description,
                request_bytes=request_bytes,
                disposition=disposition,
                error_code=error_code,
                detail=detail,
                response_bytes=response_bytes,
            )
        )

    add(
        "NEG-GUEST-INPUT-LEN-7-01",
        dimension="call_input_length",
        input_bytes=b"\x00\x00\x00\x00\x00\x00\x2a",
        op=DISPATCH_OP,
        disposition="error",
        error_code="invalid_input",
        detail="call.input must be exactly 8 bytes",
        description="A 7-byte call.input is a valid envelope but an invalid guest input.",
    )
    add(
        "NEG-GUEST-INPUT-LEN-9-01",
        dimension="call_input_length",
        input_bytes=(42).to_bytes(9, "big"),
        op=DISPATCH_OP,
        disposition="error",
        error_code="invalid_input",
        detail="call.input must be exactly 8 bytes",
        description="A 9-byte call.input is a valid envelope but an invalid guest input.",
    )
    add(
        "NEG-GUEST-INPUT-OVER-UINT53-01",
        dimension="call_input_range",
        input_bytes=(2**53).to_bytes(8, "big"),
        op=DISPATCH_OP,
        disposition="error",
        error_code="invalid_input",
        detail="call.input exceeds Uint53",
        description="N = 2^53 is exactly 8 bytes and still above the frozen Uint53 bound.",
    )
    add(
        "NEG-GUEST-UNSUPPORTED-OP-01",
        dimension="call_op",
        input_bytes=(42).to_bytes(8, "big"),
        op=UNSUPPORTED_OP,
        disposition="refused",
        error_code="unsupported_operation",
        detail="operation is not supported by the G6 baseline guest",
        description="An unknown dispatch op is refused by the guest, not reclassified as a Host error.",
    )
    return cases


def _response_negatives() -> list[dict[str, Any]]:
    business = _business_json(42)
    ok_doc = {"v": hp.ENVELOPE_VERSION, "disposition": "ok", "output": business}
    ok_bytes = hp.encode_response(ok_doc, kind="dispatch")

    def encoded(value: Any) -> bytes:
        return hp.encode_cbor(value)

    return [
        _response_case(
            "NEG-HOST-RESP-CODEC-TRAILING-01",
            layer="host_response_codec",
            error_class="codec",
            error_code="trailing_bytes",
            response_bytes=ok_bytes + b"\x00",
            mutation="append one zero byte after the canonical response item",
            description="A canonical response with trailing bytes is rejected by the response decoder.",
            codec_canonical=False,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-DISPOSITION-INVALID-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_value",
            response_bytes=encoded({"v": 1, "disposition": "done", "output": business}),
            mutation="set disposition to an out-of-set value",
            description="Only ok/error/refused/unknown are admissible dispositions.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-DISPOSITION-MISSING-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="missing_field",
            response_bytes=encoded({"v": 1, "output": business}),
            mutation="drop the required disposition field",
            description="disposition is required on every response.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-UNKNOWN-FIELD-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="unknown_field",
            response_bytes=encoded(
                {"v": 1, "disposition": "ok", "output": business, "principal": "host"}
            ),
            mutation="add an undeclared response field",
            description="The response schema is closed; authority fields such as principal are forbidden.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-OK-WITHOUT-OUTPUT-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_response",
            response_bytes=encoded({"v": 1, "disposition": "ok"}),
            mutation="drop the output field from an ok response",
            description="An ok disposition must carry output.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-ERROR-WITHOUT-ERROR-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_response",
            response_bytes=encoded({"v": 1, "disposition": "error"}),
            mutation="drop the error field from a non-ok response",
            description="Every non-ok disposition must carry error.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-ERROR-WITH-OUTPUT-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_response",
            response_bytes=encoded(
                {"v": 1, "disposition": "error", "output": business,
                 "error": {"code": "invalid_input", "detail": "bad input"}}
            ),
            mutation="add output to an error response",
            description="A non-ok disposition must not carry output (or state or inverse_hint).",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-WRONG-ERROR-CODE-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_response",
            response_bytes=encoded(
                {"v": 1, "disposition": "error",
                 "error": {"code": "unsupported_operation", "detail": "wrong bucket"}}
            ),
            mutation="use a refused-only guest error code for an error disposition",
            description="Guest error codes are closed per disposition; error may not borrow unsupported_operation.",
            codec_canonical=True,
        ),
        _response_case(
            "NEG-HOST-RESP-SCHEMA-WRONG-ERROR-KIND-01",
            layer="host_response_schema",
            error_class="schema",
            error_code="invalid_response",
            response_bytes=encoded(
                {"v": 1, "disposition": "error",
                 "error": {"code": "teardown_failed", "detail": "wrong kind"}}
            ),
            mutation="return teardown_failed while decoding with kind=dispatch",
            description="teardown_failed is only admissible for teardown; kind attribution is checked.",
            codec_canonical=True,
        ),
    ]


def _declarative_cases() -> list[dict[str, Any]]:
    admission_ref = "v29/wasm/pgagent_wasm/admission.py"
    firewall_ref = "v29/wasm/pgagent_wasm/src/firewall.rs"
    executor_ref = "v29/wasm/pgagent_wasm/src/executor.rs"
    trust_ref = "v29/wasm/pgagent_wasm/src/trust_chain.rs"

    def numeric(name: str, ceiling: int, observed: int, unit: str) -> dict[str, Any]:
        return {
            "ceiling": ceiling,
            "comparison": ">",
            "name": name,
            "observed": observed,
            "relation": "above_ceiling",
            "unit": unit,
        }

    return [
        _declarative_case(
            "DECL-ABI-COMPONENT-BYTES-01",
            dimension="component_bytes",
            layer="g5_admission",
            reject_class="binary_size_limit",
            limit=numeric("component_bytes", G5_COMPONENT_LIMIT, G5_COMPONENT_LIMIT + 1, "bytes"),
            description="A component larger than 65,536 bytes must be rejected at G5 admission.",
            notes="Declarative boundary only: no component binary is stored in this corpus. The ceiling is shared by admission and the resolver.",
            evidence_refs=[admission_ref],
        ),
        _declarative_case(
            "DECL-ABI-IMPORT-HOST-01",
            dimension="host_import",
            layer="g5_admission",
            reject_class="imports_mismatch",
            limit={"ceiling": 0, "comparison": ">=1", "name": "imports", "observed": 1,
                   "relation": "present_forbidden", "unit": "imports"},
            description="A component that imports any Host function must be rejected at G5 admission.",
            notes="Zero imports is a hard G5 requirement; the executor additionally classifies a residual import as import_refused.",
            evidence_refs=[admission_ref],
        ),
        _declarative_case(
            "DECL-ABI-IMPORT-WASI-01",
            dimension="wasi_import",
            layer="g5_admission",
            reject_class="imports_mismatch",
            limit={"ceiling": 0, "comparison": ">=1", "name": "wasi_imports", "observed": 1,
                   "relation": "present_forbidden", "unit": "imports"},
            description="A component that imports WASI must be rejected at G5 admission; WASI stays off for G6.",
            notes="A WASI import is an import like any other: admission rejects it, and the executor never enables WASI.",
            evidence_refs=[admission_ref],
        ),
        _declarative_case(
            "DECL-ABI-MISSING-STEP-EXPORT-01",
            dimension="step_export",
            layer="g5_admission",
            reject_class="exports_mismatch",
            limit={"ceiling": 1, "comparison": "<1", "name": "step_exports", "observed": 0,
                   "relation": "below_required", "unit": "exports"},
            description="A component without the single step export must be rejected at G5 admission.",
            notes="The declaration must export exactly step; the executor separately refuses an unknown export set as unknown_export.",
            evidence_refs=[admission_ref],
        ),
        _declarative_case(
            "DECL-RES-MEMORY-01",
            dimension="memory_bytes",
            layer="g5_executor",
            reject_class="memory_exceeded",
            limit=numeric("memory_bytes", hp.MAX_MEMORY_BYTES, hp.MAX_MEMORY_BYTES + 1, "bytes"),
            description="Guest linear memory above 16 MiB must be denied by the executor resource limiter.",
            notes="A budget.memory_bytes above 16 MiB is clamped to the ceiling before execution, so the real rejection is a denied memory growth (memory_exceeded trap), not a budget-field refusal.",
            evidence_refs=[firewall_ref],
        ),
        _declarative_case(
            "DECL-RES-TABLE-01",
            dimension="table_elements",
            layer="g5_executor",
            reject_class="table_exceeded",
            limit=numeric("table_elements", hp.MAX_TABLE_ELEMENTS, hp.MAX_TABLE_ELEMENTS + 1, "elements"),
            description="A guest table above 1,024 elements must be denied by the executor resource limiter.",
            notes="Like memory, an oversized table_elements budget is clamped; the rejection is a denied table growth (table_exceeded trap).",
            evidence_refs=[firewall_ref],
        ),
        _declarative_case(
            "DECL-RES-FUEL-01",
            dimension="fuel_consumed",
            layer="g5_executor",
            reject_class="fuel_exhausted",
            limit=numeric("fuel_consumed", hp.MAX_FUEL, hp.MAX_FUEL + 1, "fuel"),
            description="Exhausting the 1,000,000,000 fuel ceiling must terminate the guest as fuel_exhausted.",
            notes="Fuel above the ceiling is clamped; the observable rejection is running out of fuel, classified as fuel_exhausted.",
            evidence_refs=[firewall_ref],
        ),
        _declarative_case(
            "DECL-RES-INPUT-01",
            dimension="input_bytes",
            layer="g5_executor",
            reject_class="input_too_large",
            limit=numeric("input_bytes", hp.MAX_INPUT_BYTES, hp.MAX_INPUT_BYTES + 1, "bytes"),
            description="Guest input above 1 MiB must be refused before the guest runs.",
            notes="The L2 Host codec rejects an oversized request document even earlier; the G5 executor refuses the envelope input with input_too_large.",
            evidence_refs=[executor_ref, trust_ref],
        ),
        _declarative_case(
            "DECL-RES-OUTPUT-01",
            dimension="output_bytes",
            layer="g5_executor",
            reject_class="output_too_large",
            limit=numeric("output_bytes", hp.MAX_OUTPUT_BYTES, hp.MAX_OUTPUT_BYTES + 1, "bytes"),
            description="Guest output above 1 MiB must be denied, never truncated.",
            notes="The executor compares the guest output length with budget.output_bytes and the byte ceiling, then denies with output_too_large.",
            evidence_refs=[executor_ref],
        ),
        _declarative_case(
            "DECL-RES-SERIALIZATION-01",
            dimension="serialization_bytes",
            layer="g5_executor",
            reject_class="input_too_large",
            limit=numeric("serialization_bytes", hp.MAX_DOCUMENT_BYTES, hp.MAX_DOCUMENT_BYTES + 1, "bytes"),
            description="A serialized envelope above 1 MiB must never reach the guest.",
            notes="Each layer checks its own 1 MiB serialization bound: the L2 Host codec rejects an oversized request/response document as document_too_large, and the G5 executor refuses an oversized envelope input as input_too_large. Both are declared, neither is executed here.",
            evidence_refs=[executor_ref, trust_ref],
        ),
        _declarative_case(
            "DECL-RES-DEPTH-01",
            dimension="depth",
            layer="g5_executor",
            reject_class="depth_exceeded",
            limit=numeric("depth", hp.BUDGET_DEPTH, hp.BUDGET_DEPTH + 1, "depth"),
            description="A depth budget above 1 must be rejected; G6 does not widen the nesting budget.",
            notes="The L2 request schema rejects depth != 1 earlier as invalid_value, so a depth>1 envelope never reaches G5 through the L2 path; the G5 trust chain independently rejects depth>1 as depth_exceeded.",
            evidence_refs=[executor_ref, trust_ref],
        ),
    ]


def build_abi_negative() -> dict[str, Any]:
    cases = _request_negatives() + _guest_negatives() + _response_negatives()
    cases += _declarative_cases()
    layer_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    state_counts: dict[str, int] = {}
    for case in cases:
        layer_counts[case["layer"]] = layer_counts.get(case["layer"], 0) + 1
        category_counts[case["category"]] = category_counts.get(case["category"], 0) + 1
        state = case["verification_state"]
        state_counts[state] = state_counts.get(state, 0) + 1
    return {
        "abi": ABI,
        "baseline": BASELINE,
        "cases": cases,
        "corpus_id": CORPUS_ID,
        "counts": {
            "by_category": dict(sorted(category_counts.items())),
            "by_layer": dict(sorted(layer_counts.items())),
            "by_verification_state": dict(sorted(state_counts.items())),
            "cases": len(cases),
        },
        "layers": list(REQUIRED_NEGATIVE_LAYERS),
        "limits": LIMITS,
        "protocol": PROTOCOL,
        "required_boundary_dimensions": list(REQUIRED_BOUNDARY_DIMENSIONS),
        "required_layers": list(REQUIRED_NEGATIVE_LAYERS),
        "schema": SCHEMA_ABI_NEGATIVE,
        "schema_version": SCHEMA_VERSION,
        "g5_reject_classes": sorted(G5_REJECT_CLASSES),
    }


# ---------------------------------------------------------------------------
# Revision 2 formal-tree probe definitions
# ---------------------------------------------------------------------------


def _probe_case(
    case_id: str,
    *,
    op: str,
    expected_abi: str,
    host_result: str,
    effect_status: str,
    terminal_event: str,
    terminal_reason_code: str,
    driver_decision: str,
    error_code: str | None,
    duplicate: Mapping[str, Any],
    disposition: str | None = None,
    response_bytes: bytes | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    _doc, request_bytes = _encode_request(case_id, (42).to_bytes(8, "big"), op=op)
    expected: dict[str, Any] = {
        "abi": expected_abi,
        "driver_decision": driver_decision,
        "duplicate": dict(duplicate),
        "effect_status": effect_status,
        "execute_calls": 1,
        "host_result": host_result,
        "receipts_delta": 1,
        "settlement": "withheld",
        "terminal_event": terminal_event,
        "terminal_reason_code": terminal_reason_code,
        "t2_commits": 1,
        "layer": "guest",
        "guest_languages": list(PROBE_GUEST_LANGUAGES),
    }
    if disposition is not None:
        expected["disposition"] = disposition
        expected["error_code"] = error_code
        expected["v25_label"] = hp.DISPOSITION_TO_V25[disposition]
    elif error_code is not None:
        expected["error_code"] = error_code
    if detail is not None:
        expected["error_text"] = detail
    if response_bytes is not None:
        response_doc = hp.decode_response(response_bytes, kind="dispatch")
        expected["response"] = _blob(response_bytes)
        expected["response_keys"] = sorted(response_doc)
    return {
        "category": "guest_probe",
        "digests": {"request": hp.request_digest(request_bytes)},
        "expected": expected,
        "id": case_id,
        "layer": "guest",
        "notes": {
            PROBE_UNKNOWN_OP: "Deterministic envelope unknown response from the formal guest; Host maps to send_uncertain / harness.unknown / effect unknown.",
            PROBE_TRAP_OP: "Formal guest traps at the canonical ABI boundary; G5 reports trap and Host maps to responded_error / guest_trap.",
            PROBE_DENIED_OP: "Formal guest returns canonical ABI Err; G5 reports denied and Host maps to responded_error / guest_denied.",
        }[op],
        "op": op,
        "request": _blob(request_bytes),
        "semantics": PROBE_SEMANTICS_ID,
        "verification_state": "defined_not_live",
    }


def _probe_duplicate(decision: str, disposition: str, error_code: str | None = None,
                     debt_reason: str | None = None, replayed: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {
        "decision": decision,
        "disposition": disposition,
        "execute_calls": 0,
        "replayed": replayed,
    }
    if error_code is not None:
        result["error_code"] = error_code
    if debt_reason is not None:
        result["debt_reason"] = debt_reason
    return result


def build_probes() -> dict[str, Any]:
    _unknown_doc, unknown_response = _encode_guest_response(
        "unknown", "outcome_unknown", PROBE_UNKNOWN_DETAIL
    )
    cases = [
        _probe_case(
            "PROBE-GUEST-UNKNOWN-01",
            op=PROBE_UNKNOWN_OP,
            expected_abi="ok",
            host_result="send_uncertain",
            effect_status="unknown",
            terminal_event="harness.unknown",
            terminal_reason_code="execution_uncertain",
            driver_decision="stop_recovery",
            error_code="outcome_unknown",
            disposition="unknown",
            response_bytes=unknown_response,
            duplicate=_probe_duplicate(
                "unknown", "send_uncertain", debt_reason="attempt_unknown", replayed=False
            ),
        ),
        _probe_case(
            "PROBE-GUEST-TRAP-01",
            op=PROBE_TRAP_OP,
            expected_abi="trap",
            host_result="responded_error",
            effect_status="failed",
            terminal_event="harness.settled",
            terminal_reason_code="guest_trap",
            driver_decision="continue",
            error_code="guest_trap",
            duplicate=_probe_duplicate(
                "replay", "responded_error", error_code="guest_trap", replayed=True
            ),
        ),
        _probe_case(
            "PROBE-GUEST-DENIED-01",
            op=PROBE_DENIED_OP,
            expected_abi="err",
            host_result="responded_error",
            effect_status="failed",
            terminal_event="harness.settled",
            terminal_reason_code="guest_denied",
            driver_decision="continue",
            error_code="guest_denied",
            detail=PROBE_DENIED_DETAIL,
            duplicate=_probe_duplicate(
                "replay", "responded_error", error_code="guest_denied", replayed=True
            ),
        ),
    ]
    return {
        "baseline": BASELINE,
        "cases": cases,
        "contract_reference": CONTRACT_DOC + " section 4.6.1",
        "corpus_id": CORPUS_ID,
        "counts": {"cases": len(cases)},
        "guest_languages": list(PROBE_GUEST_LANGUAGES),
        "revision": REVISION,
        "required_case_ids": sorted(case["id"] for case in cases),
        "revision2_baseline": REVISION2_BASELINE,
        "schema": SCHEMA_PROBES,
        "schema_version": SCHEMA_VERSION,
        "semantics_id": PROBE_SEMANTICS_ID,
        "statement": "Revision 2 adds deterministic formal-tree probe definitions. The original golden DISP-UNKNOWN-01 baseline_producible=false remains historical; these probe ops are test-semantics only and are not production handler operations.",
    }


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def _collect_case_ids(payload: Mapping[str, Any]) -> list[str]:
    return sorted(case["id"] for case in payload["cases"])


def build_manifest(
    golden: Mapping[str, Any],
    abi_negative: Mapping[str, Any],
    probes: Mapping[str, Any],
    golden_bytes: bytes,
    abi_negative_bytes: bytes,
    probes_bytes: bytes,
) -> dict[str, Any]:
    golden_ids = _collect_case_ids(golden)
    example_ids = sorted(item["id"] for item in golden["disposition_examples"])
    abi_ids = _collect_case_ids(abi_negative)
    probe_ids = _collect_case_ids(probes)
    return {
        "abi": ABI,
        "baseline": BASELINE,
        "corpus_id": CORPUS_ID,
        "counts": {
            "abi_negative": {
                "by_category": abi_negative["counts"]["by_category"],
                "by_layer": abi_negative["counts"]["by_layer"],
                "by_verification_state": abi_negative["counts"]["by_verification_state"],
                "cases": len(abi_ids),
            },
            "golden": {
                "cases": len(golden_ids),
                "disposition_examples": len(example_ids),
                "tags": golden["counts"]["tags"],
            },
            "probes": {"cases": len(probe_ids)},
            "total_vectors": len(golden_ids) + len(example_ids) + len(abi_ids) + len(probe_ids),
        },
        "contract_revision": REVISION,
        "files": [
            {
                "case_count": len(abi_ids),
                "length": len(abi_negative_bytes),
                "path": "abi-negative.json",
                "sha256": _sha256(abi_negative_bytes),
            },
            {
                "case_count": len(golden_ids),
                "disposition_example_count": len(example_ids),
                "length": len(golden_bytes),
                "path": "golden.json",
                "sha256": _sha256(golden_bytes),
            },
            {
                "case_count": len(probe_ids),
                "length": len(probes_bytes),
                "path": "probes.json",
                "sha256": _sha256(probes_bytes),
            },
        ],
        "generator": {
            "path": "build.py",
            "sha256": _sha256(Path(__file__).read_bytes()),
        },
        "limits": LIMITS,
        "not_claimed": list(NOT_CLAIMED),
        "probe_semantics_id": PROBE_SEMANTICS_ID,
        "protocol": PROTOCOL,
        "revision2_baseline": REVISION2_BASELINE,
        "required_boundary_dimensions": list(REQUIRED_BOUNDARY_DIMENSIONS),
        "required_case_ids": {
            "abi_negative": abi_ids,
            "disposition_examples": example_ids,
            "golden": golden_ids,
            "probes": probe_ids,
        },
        "required_dispositions": sorted(hp.DISPOSITIONS),
        "required_golden_n": list(REQUIRED_N),
        "required_golden_tags": list(GOLDEN_REQUIRED_TAGS),
        "required_negative_layers": list(REQUIRED_NEGATIVE_LAYERS),
        "revision": REVISION,
        "schema": SCHEMA_MANIFEST,
        "schema_version": SCHEMA_VERSION,
        "semantics": FROZEN_SEMANTICS,
        "statements": list(STATEMENTS),
        "task": TASK_ID,
        "verification": {
            "determinism": "two independent generation rounds must be byte identical",
            "generated_files": ["abi-negative.json", "golden.json", "manifest.json", "probes.json"],
            "live_engine_invoked": False,
            "live_g5_execution": False,
            "manifest_self_digest": "absent by design (no self-referential digest)",
            "network_or_database": False,
            "timestamp_or_randomness": False,
        },
    }


# ---------------------------------------------------------------------------
# Self-check before writing
# ---------------------------------------------------------------------------


def _self_check(golden: Mapping[str, Any], abi_negative: Mapping[str, Any]) -> None:
    cases = golden["cases"]
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids):
        raise AssertionError("golden case ids are not unique")

    recovered = sorted(case["n"] for case in cases if case["repeat_count"] == 1)
    if recovered != sorted(REQUIRED_N):
        raise AssertionError("required N coverage drifted: %r" % (recovered,))

    if not any(case["repeat_count"] >= 3 for case in cases):
        raise AssertionError("missing repeated-call golden case")

    outputs = {case["n"]: case["digests"]["output"] for case in cases}
    if len(set(outputs.values())) != len(outputs):
        raise AssertionError("distinct N must produce distinct business outputs")

    tags = {tag for case in cases for tag in case["tags"]}
    missing_tags = sorted(set(GOLDEN_REQUIRED_TAGS) - tags)
    if missing_tags:
        raise AssertionError("missing golden tags: %r" % (missing_tags,))

    dispositions = [item["expected"]["disposition"] for item in golden["disposition_examples"]]
    if sorted(dispositions) != sorted(hp.DISPOSITIONS):
        raise AssertionError("disposition examples do not cover the closed set")

    negative_ids = [case["id"] for case in abi_negative["cases"]]
    if len(set(negative_ids)) != len(negative_ids):
        raise AssertionError("abi-negative case ids are not unique")
    layers = {case["layer"] for case in abi_negative["cases"]}
    if set(REQUIRED_NEGATIVE_LAYERS) - layers:
        raise AssertionError("missing negative layers: %r" % (sorted(set(REQUIRED_NEGATIVE_LAYERS) - layers),))
    dimensions = {case.get("dimension") for case in abi_negative["cases"]}
    if set(REQUIRED_BOUNDARY_DIMENSIONS) - dimensions:
        raise AssertionError(
            "missing boundary dimensions: %r"
            % (sorted(set(REQUIRED_BOUNDARY_DIMENSIONS) - dimensions),)
        )
    for case in abi_negative["cases"]:
        if case["verification_state"] not in {"verified_offline", "declared_not_live"}:
            raise AssertionError("unexpected verification_state: %r" % (case["verification_state"],))
        if case["layer"] in {"g5_admission", "g5_executor"}:
            if case["verification_state"] != "declared_not_live":
                raise AssertionError("declarative case must not claim live verification")
            if case["expected"]["reject_class"] not in G5_REJECT_CLASSES:
                raise AssertionError("unknown reject class")
        if case["expected"].get("outcome") not in {"rejected", "guest_response"}:
            raise AssertionError("unexpected expected.outcome")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

GENERATED_FILES = ("abi-negative.json", "golden.json", "manifest.json", "probes.json")


def generate(out_dir: Path) -> tuple[bytes, bytes, bytes, bytes]:
    golden = build_golden()
    abi_negative = build_abi_negative()
    probes = build_probes()
    _self_check(golden, abi_negative)

    golden_bytes = _json_bytes(golden)
    abi_negative_bytes = _json_bytes(abi_negative)
    probes_bytes = _json_bytes(probes)
    manifest = build_manifest(
        golden, abi_negative, probes, golden_bytes, abi_negative_bytes, probes_bytes
    )
    manifest_bytes = _json_bytes(manifest)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "golden.json").write_bytes(golden_bytes)
    (out_dir / "abi-negative.json").write_bytes(abi_negative_bytes)
    (out_dir / "probes.json").write_bytes(probes_bytes)
    (out_dir / "manifest.json").write_bytes(manifest_bytes)
    return golden_bytes, abi_negative_bytes, probes_bytes, manifest_bytes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the deterministic V29 G6 vector corpus (G6-1-04)."
    )
    parser.add_argument(
        "--out-dir",
        default=str(Path(__file__).resolve().parent),
        help="output directory (default: the v29/wasm/vectors directory)",
    )
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir).expanduser().resolve()
    golden_bytes, abi_negative_bytes, probes_bytes, manifest_bytes = generate(out_dir)
    golden = json.loads(golden_bytes.decode("utf-8"))
    abi_negative = json.loads(abi_negative_bytes.decode("utf-8"))
    probes = json.loads(probes_bytes.decode("utf-8"))
    print(
        "[built] v29 g6 vectors; golden_cases={gc}; disposition_examples={dc}; "
        "abi_negative={nc}; probes={pc}; out_dir={out}".format(
            gc=len(golden["cases"]),
            dc=len(golden["disposition_examples"]),
            nc=len(abi_negative["cases"]),
            pc=len(probes["cases"]),
            out=out_dir,
        )
    )
    print(
        "[built] sha256 golden.json={g} abi-negative.json={a} probes.json={p} manifest.json={m}".format(
            g=_sha256(golden_bytes),
            a=_sha256(abi_negative_bytes),
            p=_sha256(probes_bytes),
            m=_sha256(manifest_bytes),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
