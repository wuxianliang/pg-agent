#!/usr/bin/env python3
"""V29 G5H H2a-01: v29-harness-envelope-v1 codec, closed schema, and digests.

Standalone pure-Python gate.  No database, provider, network, worker, or
third-party CBOR library is used.  Run with:

    uv run --frozen python v29/tests/test_harness_protocol.py
"""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import ExecutionResult  # noqa: E402

CASES = 0
_ABSENT = object()

ATTEMPT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPISODE_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
FIBER_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ARTIFACT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
BUILD_ID = "12345678-1234-4234-8234-123456789abc"
DIGEST_HEX = "0123456789abcdef" * 4

G5_NATIVE_REQUIRED_KEYS = frozenset({
    "v", "admission_id", "artifact_digest", "build_id", "input", "logical_artifact_id",
    "budget",
})
G5_NATIVE_OPTIONAL_KEYS = frozenset({
    "effect_id", "external_execution_id", "run_id",
})
G5_NATIVE_KEYS = G5_NATIVE_REQUIRED_KEYS | G5_NATIVE_OPTIONAL_KEYS


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_error(code: str, fn: Any, label: str) -> None:
    global CASES
    CASES += 1
    try:
        fn()
    except hp.HarnessProtocolError as exc:
        if exc.code != code:
            raise AssertionError(f"{label}: expected {code}, got {exc.code}: {exc.detail}") from exc
    except Exception as exc:  # noqa: BLE001 - the gate reports the wrong exception type
        raise AssertionError(
            f"{label}: expected HarnessProtocolError({code}), got {type(exc).__name__}: {exc}"
        ) from exc
    else:
        raise AssertionError(f"{label}: expected {code}, no error was raised")


def default_budget() -> dict[str, int]:
    return {
        "depth": 1,
        "fuel": 1_000_000_000,
        "input_bytes": 1_048_576,
        "memory_bytes": 16_777_216,
        "output_bytes": 1_048_576,
        "table_elements": 1_024,
    }


def make_request(
    kind: str = "dispatch",
    *,
    op: str | None = None,
    state: Any = _ABSENT,
    run: bool = False,
    s3: bool = False,
    artifact: str | None = None,
    build_id: Any = _ABSENT,
    call_input: bytes = b"{}",
    budget_overrides: dict[str, Any] | None = None,
    harness_overrides: dict[str, Any] | None = None,
    assoc_overrides: dict[str, Any] | None = None,
    call_overrides: dict[str, Any] | None = None,
    expect_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if op is None:
        op = {
            "dispatch": "echo",
            "inverse": "delete_row",
            "teardown": "teardown",
            "observe": "observe",
        }[kind]
    if s3:
        harness: dict[str, Any] = {
            "logical_artifact_id": artifact if artifact is not None else DIGEST_HEX,
            "abi_version": hp.S3_ABI_VERSION,
        }
    else:
        harness = {
            "logical_artifact_id": artifact if artifact is not None else ARTIFACT_ID,
            "abi_version": hp.S1_ABI_VERSION,
            "build_id": BUILD_ID,
        }
    if build_id is not _ABSENT:
        if build_id is None:
            harness.pop("build_id", None)
        else:
            harness["build_id"] = build_id
    if harness_overrides:
        harness.update(harness_overrides)
    assoc: dict[str, Any] = {
        "harness_attempt_id": ATTEMPT_ID,
        "effect_id": EFFECT_ID,
        "episode_id": EPISODE_ID,
        "fiber_id": FIBER_ID,
        "attempt": 1,
        "fence": 0,
    }
    if run:
        assoc["run_id"] = RUN_ID
        assoc["generation"] = 0
    if assoc_overrides:
        assoc.update(assoc_overrides)
    budget = default_budget()
    if budget_overrides:
        budget.update(budget_overrides)
    call: dict[str, Any] = {
        "key": "tool.echo",
        "op": op,
        "input": call_input,
        "budget": budget,
    }
    if call_overrides:
        call.update(call_overrides)
    expect: dict[str, Any] = {"output_schema_version": 1}
    if expect_overrides:
        expect.update(expect_overrides)
    request: dict[str, Any] = {
        "v": 1,
        "kind": kind,
        "harness": harness,
        "assoc": assoc,
        "call": call,
        "expect": expect,
    }
    if state is not _ABSENT:
        request["state"] = state
    return request


def make_response(
    disposition: str = "ok",
    *,
    kind: str = "dispatch",
    output: Any = _ABSENT,
    state: Any = _ABSENT,
    error: Any = _ABSENT,
    usage: Any = _ABSENT,
    inverse_hint: Any = _ABSENT,
) -> dict[str, Any]:
    response: dict[str, Any] = {"v": 1, "disposition": disposition}
    if disposition == "ok" and output is _ABSENT:
        output = b"" if kind in ("inverse", "teardown") else b"ok"
    if output is not _ABSENT:
        response["output"] = output
    if disposition != "ok" and error is _ABSENT:
        error = {
            "code": {
                "error": "handler_failed",
                "refused": "operation_refused",
                "unknown": "outcome_unknown",
            }[disposition],
            "detail": "guest detail",
        }
    if error is not _ABSENT:
        response["error"] = error
    if state is not _ABSENT:
        response["state"] = state
    if usage is not _ABSENT:
        response["usage"] = usage
    if inverse_hint is not _ABSENT:
        response["inverse_hint"] = inverse_hint
    return response


def request_at_document_size(target: int) -> tuple[dict[str, Any], bytes]:
    request = make_request()
    request["call"]["input"] = b""
    base = len(hp.encode_request(request))
    # An empty bstr header is 1 byte; a >65535-byte bstr header is 5 bytes.
    input_len = target - base - 4
    request["call"]["input"] = b"x" * input_len
    raw = hp.encode_request(request)
    if len(raw) != target:
        raise AssertionError(f"constructed request size {len(raw)} != {target}")
    return request, raw


def response_at_document_size(target: int) -> tuple[dict[str, Any], bytes]:
    response = make_response("ok", kind="dispatch", output=b"")
    base = len(hp.encode_response(response, kind="dispatch"))
    output_len = target - base - 4
    response["output"] = b"y" * output_len
    raw = hp.encode_response(response, kind="dispatch")
    if len(raw) != target:
        raise AssertionError(f"constructed response size {len(raw)} != {target}")
    return response, raw


def request_with_budget_fixed_point(input_len: int = 16) -> tuple[dict[str, Any], int]:
    request = make_request()
    request["call"]["input"] = b"x" * input_len
    request["call"]["budget"]["input_bytes"] = hp.MAX_INPUT_BYTES
    for _ in range(16):
        length = len(hp.encode_cbor(request))
        if request["call"]["budget"]["input_bytes"] == length:
            return request, length
        request["call"]["budget"]["input_bytes"] = length
    raise AssertionError("budget fixed point did not converge")


# ---------------------------------------------------------------------------
# Positive request/response/codec cases
# ---------------------------------------------------------------------------


def test_positive_requests() -> None:
    request = make_request()
    raw = hp.encode_request(request)
    decoded = hp.decode_request(raw)
    check(decoded == request, "minimal dispatch round-trip")
    check(raw == hp.encode_request(decoded), "dispatch canonical re-encode stability")
    check(hp.validate_request(request) == request, "dispatch validate_request returns document")
    check(isinstance(raw, bytes) and raw[0] == 0xA6, "dispatch is a six-key CBOR map")

    with_state = make_request(state={"revision": 3, "bytes": b"abc"})
    raw_state = hp.encode_request(with_state)
    check(hp.decode_request(raw_state) == with_state, "dispatch with state round-trip")
    check(hp.validate_request(with_state)["state"]["revision"] == 3, "state revision preserved")

    observe = make_request("observe")
    check(hp.decode_request(hp.encode_request(observe)) == observe, "observe request round-trip")
    inverse_delete = make_request("inverse", op="delete_row")
    check(hp.decode_request(hp.encode_request(inverse_delete)) == inverse_delete,
          "inverse delete_row request round-trip")
    inverse_child = make_request("inverse", op="dispose_child")
    check(hp.decode_request(hp.encode_request(inverse_child)) == inverse_child,
          "inverse dispose_child request round-trip")
    teardown = make_request("teardown")
    check(hp.decode_request(hp.encode_request(teardown)) == teardown, "teardown request round-trip")

    s3_digest = make_request(s3=True)
    check(hp.decode_request(hp.encode_request(s3_digest)) == s3_digest, "S3 digest identity round-trip")
    s3_uuid = make_request(s3=True, artifact=ARTIFACT_ID)
    check(hp.decode_request(hp.encode_request(s3_uuid)) == s3_uuid, "S3 UUID identity round-trip")

    run_request = make_request(run=True)
    check(hp.decode_request(hp.encode_request(run_request)) == run_request, "run/generation round-trip")
    fence_request = make_request(assoc_overrides={"attempt": 7, "fence": 7})
    check(hp.decode_request(hp.encode_request(fence_request)) == fence_request, "fence == attempt accepted")
    zero_fence = make_request(assoc_overrides={"attempt": 1, "fence": 0})
    check(hp.decode_request(hp.encode_request(zero_fence)) == zero_fence, "fence 0 accepted")

    dispatch_any_op = make_request("dispatch", op="not_frozen_but_nonempty")
    check(hp.validate_request(dispatch_any_op)["call"]["op"] == "not_frozen_but_nonempty",
          "dispatch op is delegated to the gateway")
    empty_payload = make_request(call_input=b"")
    check(hp.decode_request(hp.encode_request(empty_payload)) == empty_payload, "empty call.input accepted")
    empty_state = make_request(state={"revision": 0, "bytes": b""})
    check(hp.decode_request(hp.encode_request(empty_state)) == empty_state, "empty state bytes accepted")

    max_key = make_request(call_overrides={"key": "k" * 256})
    check(hp.decode_request(hp.encode_request(max_key)) == max_key, "256-byte KeyText accepted")
    max_op = make_request(call_overrides={"op": "o" * 128})
    check(hp.decode_request(hp.encode_request(max_op)) == max_op, "128-byte dispatch OpText accepted")
    max_revision = make_request(state={"revision": hp.UINT53_MAX, "bytes": b""})
    check(hp.decode_request(hp.encode_request(max_revision)) == max_revision, "Uint53 max state revision accepted")
    max_generation = make_request(run=True, assoc_overrides={"generation": hp.UINT53_MAX})
    check(hp.decode_request(hp.encode_request(max_generation)) == max_generation,
          "Uint53 max generation accepted")
    max_attempt = make_request(assoc_overrides={"attempt": hp.UINT53_MAX, "fence": hp.UINT53_MAX})
    check(hp.decode_request(hp.encode_request(max_attempt)) == max_attempt, "Positive53 max attempt accepted")
    max_state = make_request(state={"revision": 0, "bytes": b"s" * hp.MAX_STATE_BYTES})
    check(hp.decode_request(hp.encode_request(max_state)) == max_state, "65536-byte state accepted")
    max_detail = make_response(
        "error", kind="dispatch",
        error={"code": "handler_failed", "detail": "d" * 1024},
    )
    check(hp.validate_response(max_detail, kind="dispatch") == max_detail, "1024-byte DetailText accepted")


def test_positive_responses() -> None:
    full = make_response(
        "ok", kind="dispatch", output=b"result", state={"revision": 2, "bytes": b"next"},
        usage={"fuel_consumed": 42, "wall_ms": 9}, inverse_hint={"op": "delete_row"},
    )
    raw = hp.encode_response(full, kind="dispatch", request_state_revision=2)
    check(hp.decode_response(raw, kind="dispatch", request_state_revision=2) == full,
          "full dispatch response round-trip")
    check(hp.validate_response(full, kind="dispatch") == full, "full dispatch validate_response")

    error = make_response("error", kind="dispatch", usage={"fuel_consumed": 1, "wall_ms": 2})
    check(hp.decode_response(hp.encode_response(error, kind="dispatch"), kind="dispatch") == error,
          "error response round-trip")
    unknown = make_response("unknown", kind="observe", usage={"fuel_consumed": 0, "wall_ms": 0})
    check(hp.decode_response(hp.encode_response(unknown, kind="observe"), kind="observe") == unknown,
          "unknown response round-trip")
    refused = make_response("refused", kind="teardown")
    check(hp.decode_response(hp.encode_response(refused, kind="teardown"), kind="teardown") == refused,
          "refused response round-trip")

    observe_ok = make_response("ok", kind="observe", output=b"observed")
    check(hp.decode_response(hp.encode_response(observe_ok, kind="observe"), kind="observe") == observe_ok,
          "observe ok response round-trip")
    inverse_ok = make_response("ok", kind="inverse", output=b"")
    check(hp.decode_response(hp.encode_response(inverse_ok, kind="inverse"), kind="inverse") == inverse_ok,
          "inverse ok zero-length output round-trip")
    teardown_ok = make_response("ok", kind="teardown", output=b"")
    check(hp.decode_response(hp.encode_response(teardown_ok, kind="teardown"), kind="teardown") == teardown_ok,
          "teardown ok zero-length output round-trip")
    empty_output = make_response("ok", kind="dispatch", output=b"")
    check(hp.decode_response(hp.encode_response(empty_output, kind="dispatch"), kind="dispatch") == empty_output,
          "dispatch empty output accepted")
    no_usage = make_response("ok", kind="dispatch")
    check("usage" not in hp.validate_response(no_usage, kind="dispatch"), "usage is optional")

    # validate_* component helpers are directly usable.
    check(hp.validate_harness(make_request()["harness"])["abi_version"] == hp.S1_ABI_VERSION,
          "validate_harness direct")
    check(hp.validate_assoc(make_request()["assoc"])["attempt"] == 1, "validate_assoc direct")
    check(hp.validate_call(make_request()["call"], kind="dispatch")["key"] == "tool.echo",
          "validate_call direct")
    check(hp.validate_budget(default_budget())["depth"] == 1, "validate_budget direct")
    check(hp.validate_state({"revision": 0, "bytes": b""})["revision"] == 0, "validate_state direct")
    check(hp.validate_expect({"output_schema_version": 1})["output_schema_version"] == 1,
          "validate_expect direct")
    check(hp.validate_usage({"fuel_consumed": 0, "wall_ms": 0})["wall_ms"] == 0, "validate_usage direct")
    check(hp.validate_error({"code": "handler_failed", "detail": ""},
                            disposition="error", kind="dispatch")["code"] == "handler_failed",
          "validate_error direct")
    check(hp.validate_inverse_hint({"op": "dispose_child"})["op"] == "dispose_child",
          "validate_inverse_hint direct")
    check(hp.validate_kind("observe") == "observe", "validate_kind direct")
    check(hp.validate_version(1) == 1, "validate_version direct")
    check(hp.validate_disposition("refused") == "refused", "validate_disposition direct")


def test_positive_cbor() -> None:
    nested = {
        "z": [1, "two", b"three", True, False, {"b": 2, "a": 1}],
        "a": b"",
        "m": {"longer-key": 7, "k": 8},
    }
    raw = hp.encode_cbor(nested)
    check(hp.decode_cbor(raw) == nested, "nested CBOR round-trip")
    check(hp.encode_cbor(hp.decode_cbor(raw)) == raw, "CBOR re-encode stability")
    check(hp.encode_cbor({"b": 1, "a": 2}) == hp.encode_cbor({"a": 2, "b": 1}),
          "encoder map ordering is insertion independent")
    check(hp.encode_cbor({"b": 1, "a": 2}) == bytes.fromhex("a2616102616201"),
          "encoder emits RFC 8949 deterministic map order")
    check(hp.encode_cbor(hp.CborMap([("b", 1), ("a", 2)])) == hp.encode_cbor({"a": 2, "b": 1}),
          "CborMap is sorted deterministically")
    check(hp.decode_cbor(bytes.fromhex("a2616101616202")) == {"a": 1, "b": 2},
          "decoder accepts canonical key order")
    check(hp.decode_cbor(b"\x80") == [], "empty array decodes")
    check(hp.decode_cbor(b"\xa0") == {}, "empty map decodes generically")
    check(hp.decode_cbor(b"\xf4") is False and hp.decode_cbor(b"\xf5") is True,
          "boolean items decode")
    check(hp.decode_cbor(b"\x1b" + (2**64 - 1).to_bytes(8, "big")) == 2**64 - 1,
          "uint64 max decodes")
    check(hp.decode_cbor(b"\x5a\x00\x01\x00\x00" + b"x" * 65536) == b"x" * 65536,
          "large byte string decodes")
    check(hp.encode_cbor(bytearray(b"abc")) == hp.encode_cbor(b"abc"), "bytearray encodes as bytes")


# ---------------------------------------------------------------------------
# ENV-01 .. ENV-30 (HC section 15.1)
# ---------------------------------------------------------------------------


def test_env_01_to_07_codec() -> None:
    # ENV-01: empty or truncated CBOR.
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b""), "ENV-01 empty document")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x61"), "ENV-01 truncated map")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x5a\x00\x01\x00\x00abc"),
                 "ENV-01 truncated byte string")
    expect_error("malformed_cbor", lambda: hp.decode_request(b"\xa1"), "ENV-01 truncated request")

    # ENV-02: duplicate keys at top level and nested.
    expect_error("duplicate_key", lambda: hp.decode_cbor(b"\xa2\x61v\x01\x61v\x01"),
                 "ENV-02 top-level duplicate key")
    expect_error("duplicate_key", lambda: hp.decode_cbor(b"\xa1\x61a\xa2\x61b\x01\x61b\x01"),
                 "ENV-02 nested duplicate key")
    expect_error("duplicate_key", lambda: hp.decode_cbor(b"\xa2\x61a\x01\x61a\x02"),
                 "ENV-02 duplicate key wins over value")

    # ENV-03: non-shortest integer or length.
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x18\x01"),
                 "ENV-03 non-shortest uint")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x78\x01a"),
                 "ENV-03 non-shortest text length")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x18\x17"),
                 "ENV-03 non-shortest uint 23")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x79\x00\x20" + b"a" * 32),
                 "ENV-03 non-shortest 2-byte length")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\xb8\x01\x61a\x01"),
                 "ENV-03 non-shortest map length")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x98\x01\x00"),
                 "ENV-03 non-shortest array length")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x1a\x00\x00\x00\x01"),
                 "ENV-03 non-shortest 4-byte uint")
    expect_error("noncanonical_cbor",
                 lambda: hp.decode_cbor(b"\x1b" + (1).to_bytes(8, "big")),
                 "ENV-03 non-shortest 8-byte uint")

    # ENV-04: non-canonical key order.
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\xa2\x61b\x01\x61a\x02"),
                 "ENV-04 reversed key order")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\xa2\x62aa\x01\x61b\x02"),
                 "ENV-04 length-first key order")
    check(hp.decode_cbor(b"\xa2\x61b\x01\x62aa\x01") == {"b": 1, "aa": 1},
          "ENV-04 canonical length order accepted")

    # ENV-05: indefinite-length items.
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x7f\xff"),
                 "ENV-05 indefinite text")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x9f\xff"),
                 "ENV-05 indefinite array")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\xbf\xff"),
                 "ENV-05 indefinite map")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x5f\xff"),
                 "ENV-05 indefinite bytes")

    # ENV-06: trailing bytes.
    expect_error("trailing_bytes", lambda: hp.decode_cbor(hp.encode_cbor({"v": 1}) + b"\x00"),
                 "ENV-06 trailing zero byte")
    expect_error("trailing_bytes", lambda: hp.decode_cbor(b"\x01\x02"),
                 "ENV-06 trailing second item")
    expect_error("trailing_bytes",
                 lambda: hp.decode_request(hp.encode_request(make_request()) + b"\x00"),
                 "ENV-06 trailing byte after request")

    # ENV-07: invalid UTF-8 or illegal CBOR item.
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x61\xff"),
                 "ENV-07 invalid UTF-8 text")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x61\xff\x01"),
                 "ENV-07 invalid UTF-8 map key")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x62\xc0\x80"),
                 "ENV-07 overlong UTF-8")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x63\xed\xa0\x80"),
                 "ENV-07 UTF-8 surrogate")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x62\xe2\x82"),
                 "ENV-07 truncated UTF-8")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x1c"),
                 "ENV-07 reserved additional info")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xf9\x00\x00"),
                 "ENV-07 half float")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xfa\x00\x00\x00\x00"),
                 "ENV-07 single float")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xfb" + b"\x00" * 8),
                 "ENV-07 double float")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xc0\x00"),
                 "ENV-07 tag")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xf7"),
                 "ENV-07 undefined simple value")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xe0"),
                 "ENV-07 simple value 0")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xff"),
                 "ENV-07 break")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x01\x02"),
                 "ENV-07 non-text map key")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x82\x01"),
                 "ENV-07 truncated array")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x61a"),
                 "ENV-07 truncated map")


def test_env_08_to_16_schema() -> None:
    # ENV-08: unknown fields at top level and nested.
    request = make_request()
    request["principal"] = "guest"
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 top-level unknown field")
    request = make_request(harness_overrides={"profile": "s1"})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 harness unknown field")
    request = make_request(assoc_overrides={"principal": "guest"})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 assoc unknown field")
    request = make_request(call_overrides={"handler": "echo"})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 call unknown field")
    request = make_request(budget_overrides={"unused": 0})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 budget unknown field")
    request = make_request(expect_overrides={"extra": 1})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-08 expect unknown field")
    expect_error("unknown_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "ok", "output": b"x", "extra": 1},
                                              kind="dispatch"),
                 "ENV-08 response unknown field")
    expect_error("unknown_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "error",
                                               "error": {"code": "handler_failed", "detail": "", "x": 1}},
                                              kind="dispatch"),
                 "ENV-08 error unknown field")
    expect_error("unknown_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "ok", "output": b"x",
                                               "usage": {"fuel_consumed": 0, "wall_ms": 0, "x": 1}},
                                              kind="dispatch"),
                 "ENV-08 usage unknown field")

    # ENV-09: missing required fields.
    request = make_request()
    del request["call"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing call")
    request = make_request()
    del request["v"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing v")
    request = make_request()
    del request["harness"]["abi_version"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing abi_version")
    request = make_request(build_id=None)
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 S1 missing build_id")
    request = make_request()
    del request["assoc"]["effect_id"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing effect_id")
    request = make_request()
    del request["call"]["budget"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing budget")
    request = make_request()
    del request["call"]["budget"]["fuel"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing budget.fuel")
    request = make_request(state={"revision": 0, "bytes": b""})
    del request["state"]["revision"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing state.revision")
    request = make_request()
    del request["expect"]["output_schema_version"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-09 missing output schema version")
    expect_error("missing_field",
                 lambda: hp.validate_response({"disposition": "ok", "output": b"x"}, kind="dispatch"),
                 "ENV-09 response missing v")
    expect_error("missing_field",
                 lambda: hp.validate_response({"v": 1}, kind="dispatch"),
                 "ENV-09 response missing disposition")
    expect_error("missing_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "ok", "output": b"x",
                                               "state": {"revision": 0}}, kind="dispatch"),
                 "ENV-09 response state missing bytes")
    expect_error("missing_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "error",
                                               "error": {"code": "handler_failed"}}, kind="dispatch"),
                 "ENV-09 error missing detail")
    expect_error("missing_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "ok", "output": b"x",
                                               "usage": {"fuel_consumed": 0}}, kind="dispatch"),
                 "ENV-09 usage missing wall_ms")

    # ENV-10: uint replaced by bool, string, or negative.
    request = make_request()
    request["v"] = True
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 bool v")
    request = make_request(assoc_overrides={"attempt": "1"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 string attempt")
    request = make_request()
    request["v"] = -1
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 negative v")
    expect_error("invalid_type", lambda: hp.decode_cbor(b"\x20"), "ENV-10 negative CBOR integer")
    request = make_request()
    request["v"] = "1"
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 string v")
    request = make_request(budget_overrides={"fuel": True})
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 bool budget fuel")
    request = make_request(state={"revision": -1, "bytes": b""})
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 negative state revision")
    expect_error("invalid_type", lambda: hp.decode_cbor(b"\xf6"), "ENV-10 CBOR null")
    request = make_request(state=None)
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-10 explicit null state")

    # ENV-11: unsupported version / output schema.
    request = make_request()
    request["v"] = 0
    expect_error("unsupported_version", lambda: hp.validate_request(request), "ENV-11 v=0")
    request = make_request()
    request["v"] = 2
    expect_error("unsupported_version", lambda: hp.validate_request(request), "ENV-11 v=2")
    request = make_request(expect_overrides={"output_schema_version": 2})
    expect_error("unsupported_version", lambda: hp.validate_request(request), "ENV-11 output schema 2")
    request = make_request(expect_overrides={"output_schema_version": 0})
    expect_error("unsupported_version", lambda: hp.validate_request(request), "ENV-11 output schema 0")
    expect_error("unsupported_version",
                 lambda: hp.validate_response({"v": 0, "disposition": "ok", "output": b"x"}, kind="dispatch"),
                 "ENV-11 response v=0")
    expect_error("unsupported_version",
                 lambda: hp.validate_response({"v": 2, "disposition": "ok", "output": b"x"}, kind="dispatch"),
                 "ENV-11 response v=2")
    request = make_request()
    request["v"] = 2
    raw = hp.encode_cbor(request)
    expect_error("unsupported_version", lambda: hp.decode_request(raw), "ENV-11 decoded v=2")

    # ENV-12: unknown kind / case changes.
    for bad_kind in ("DISPATCH", "cancel", "", "dispatch "):
        request = make_request()
        request["kind"] = bad_kind
        expect_error("invalid_kind", lambda request=request: hp.validate_request(request),
                     f"ENV-12 kind {bad_kind!r}")
    request = make_request()
    request["kind"] = 1
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-12 non-text kind")

    # ENV-13: op/kind mismatch.  The frozen dispatch handler set is admission.
    request = make_request("inverse", op="teardown")
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-13 inverse op teardown")
    request = make_request("inverse", op="handler")
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-13 inverse unknown op")
    request = make_request("teardown", op="delete_row")
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-13 teardown op delete_row")
    request = make_request("observe", op="teardown")
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-13 observe op teardown")
    dispatch_delegated = make_request("dispatch", op="teardown")
    check(hp.validate_request(dispatch_delegated)["call"]["op"] == "teardown",
          "ENV-13 dispatch op is delegated to gateway admission")
    check("operation_not_allowed" in hp.ADMISSION_ERROR_CODES,
          "ENV-13 operation_not_allowed constant exists for admission")
    request = make_request("dispatch", op="")
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-13 empty dispatch op")

    # ENV-14: malformed UUID/digest/text.
    request = make_request(assoc_overrides={"effect_id": EFFECT_ID.upper()})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 uppercase UUID")
    request = make_request(assoc_overrides={"effect_id": f"urn:uuid:{EFFECT_ID}"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 URN UUID")
    request = make_request(assoc_overrides={"effect_id": "{" + EFFECT_ID + "}"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 braced UUID")
    request = make_request(s3=True, artifact="0" * 63)
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 short digest")
    request = make_request(s3=True, artifact="0" * 65)
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 long digest")
    request = make_request(s3=True, artifact=DIGEST_HEX.upper())
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 uppercase digest")
    request = make_request(call_overrides={"key": "bad\x00key"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 control character key")
    request = make_request(call_overrides={"key": " tool"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 leading whitespace key")
    request = make_request(call_overrides={"key": "tool "})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 trailing whitespace key")
    request = make_request(call_overrides={"key": ""})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 empty key")
    request = make_request(call_overrides={"key": "k" * 257})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 overlong key")
    request = make_request(call_overrides={"op": "o" * 129})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 overlong dispatch op")
    request = make_request(harness_overrides={"abi_version": "pgagent:other@1#fiber"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 unknown ABI")
    request = make_request(s3=True, artifact=ARTIFACT_ID, build_id=BUILD_ID)
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 S3 build_id forbidden")
    request = make_request(artifact=DIGEST_HEX)
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 S1 digest artifact")
    request = make_request(assoc_overrides={"effect_id": hp.ZERO_UUID})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 zero effect UUID")
    expect_error("invalid_value",
                 lambda: hp.validate_response({"v": 1, "disposition": "error",
                                               "error": {"code": "handler_failed", "detail": "d" * 1025}},
                                              kind="dispatch"),
                 "ENV-14 overlong detail")
    request = make_request(call_overrides={"key": "tool\techo"})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-14 tab in key")
    check(hp.validate_request(make_request(call_overrides={"key": "tool echo"}))["call"]["key"] == "tool echo",
          "ENV-14 internal whitespace in key accepted")

    # ENV-15: run_id/generation pairing.
    request = make_request(assoc_overrides={"run_id": RUN_ID})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-15 run_id alone")
    request = make_request(assoc_overrides={"generation": 0})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-15 generation alone")
    check(hp.validate_request(make_request(run=True))["assoc"]["generation"] == 0,
          "ENV-15 run_id/generation pair accepted")
    check("run_id" not in hp.validate_request(make_request())["assoc"],
          "ENV-15 run_id/generation both absent accepted")

    # ENV-16: fence/attempt constraints.
    request = make_request(assoc_overrides={"attempt": 2, "fence": 3})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-16 fence > attempt")
    request = make_request(assoc_overrides={"attempt": 0, "fence": 0})
    expect_error("invalid_value", lambda: hp.validate_request(request), "ENV-16 attempt 0")
    check(hp.validate_request(make_request(assoc_overrides={"attempt": 2, "fence": 2}))["assoc"]["fence"] == 2,
          "ENV-16 fence == attempt accepted")
    check(hp.validate_request(make_request(assoc_overrides={"attempt": 1, "fence": 0}))["assoc"]["fence"] == 0,
          "ENV-16 zero fence accepted")


def test_env_17_to_20_resources() -> None:
    # ENV-17: document/depth/node limits with limit-1/limit/limit+1 controls.
    for target in (hp.MAX_DOCUMENT_BYTES - 1, hp.MAX_DOCUMENT_BYTES):
        request, raw = request_at_document_size(target)
        check(len(raw) == target, f"ENV-17 request document at limit {target}")
        check(hp.decode_request(raw)["call"]["input"] == request["call"]["input"],
              f"ENV-17 request document accepted at {target}")
    expect_error("document_too_large",
                 lambda: hp.decode_cbor(b"\x5a\x00\x10\x00\x00" + b"x" * 1_048_572),
                 "ENV-17 document 1 MiB + 1")
    for target in (hp.MAX_DOCUMENT_BYTES - 1, hp.MAX_DOCUMENT_BYTES):
        response, raw = response_at_document_size(target)
        check(len(raw) == target, f"ENV-17 response document at limit {target}")
        check(hp.decode_response(raw, kind="dispatch")["output"] == response["output"],
              f"ENV-17 response document accepted at {target}")
    request = make_request(call_input=b"x" * (hp.MAX_DOCUMENT_BYTES + 1))
    expect_error("document_too_large", lambda: hp.encode_request(request),
                 "ENV-17 request input over document limit")
    expect_error("document_too_large",
                 lambda: hp.encode_cbor(b"x" * (hp.MAX_DOCUMENT_BYTES + 1)),
                 "ENV-17 encoded bytes over document limit")
    check(len(hp.encode_cbor(b"x" * 1_048_571)) == hp.MAX_DOCUMENT_BYTES,
          "ENV-17 encoded bytes at document limit")
    check(len(hp.encode_cbor(b"x" * 1_048_570)) == hp.MAX_DOCUMENT_BYTES - 1,
          "ENV-17 encoded bytes below document limit")

    # Depth controls: 31/32 accepted, 33 rejected.
    for depth in (31, 32):
        raw = b"\x81" * depth + b"\x00"
        decoded = hp.decode_cbor(raw)
        check(isinstance(decoded, list), f"ENV-17 depth {depth} accepted")
    expect_error("depth_exceeded", lambda: hp.decode_cbor(b"\x81" * 33 + b"\x00"),
                 "ENV-17 depth 33")
    for depth in (31, 32):
        value: Any = 0
        for _ in range(depth):
            value = [value]
        check(hp.decode_cbor(hp.encode_cbor(value)) is not None, f"ENV-17 encoded depth {depth} accepted")
    value = 0
    for _ in range(33):
        value = [value]
    expect_error("depth_exceeded", lambda: hp.encode_cbor(value), "ENV-17 encoded depth 33")

    # Node controls: array 65534/65535 accepted, 65536 rejected.
    for count in (65_534, 65_535):
        raw = b"\x99" + count.to_bytes(2, "big") + b"\x00" * count
        check(len(hp.decode_cbor(raw)) == count, f"ENV-17 node array {count} accepted")
    raw = b"\x9a" + (65_536).to_bytes(4, "big") + b"\x00" * 65_536
    expect_error("node_limit_exceeded", lambda: hp.decode_cbor(raw), "ENV-17 nodes 65537")
    expect_error("node_limit_exceeded", lambda: hp.encode_cbor([0] * 65_536),
                 "ENV-17 encoded nodes 65537")

    # ENV-18: inner Harness envelope at limit is accepted; the outer G5 native
    # envelope ceiling is a Host/G5 admission check, not implemented here.
    request, raw = request_at_document_size(hp.MAX_DOCUMENT_BYTES)
    check(len(raw) == hp.MAX_DOCUMENT_BYTES and hp.decode_request(raw) == request,
          "ENV-18 inner Harness envelope at 1 MiB accepted")
    check(not hasattr(hp, "decode_native_envelope") and not hasattr(hp, "encode_native_envelope"),
          "ENV-18 outer G5 native codec is intentionally not in this module")
    check(hp.MAX_DOCUMENT_BYTES == 1_048_576, "ENV-18 outer layer remains a separate check")

    # ENV-19: state size and state budget.
    for size in (hp.MAX_STATE_BYTES - 1, hp.MAX_STATE_BYTES):
        request = make_request(state={"revision": 0, "bytes": b"s" * size})
        check(len(hp.validate_request(request)["state"]["bytes"]) == size,
              f"ENV-19 state {size} accepted")
    request = make_request(state={"revision": 0, "bytes": b"s" * (hp.MAX_STATE_BYTES + 1)})
    expect_error("state_too_large", lambda: hp.validate_request(request), "ENV-19 state 65537")
    request = make_request(state={"revision": 0, "bytes": b"s" * 5_000},
                           budget_overrides={"input_bytes": 4_000})
    expect_error("budget_exceeded", lambda: hp.validate_request(request),
                 "ENV-19 state exceeds frozen budget")
    request = make_request(state={"revision": 0, "bytes": b"s" * 4_001},
                           budget_overrides={"input_bytes": 4_000})
    expect_error("budget_exceeded", lambda: hp.validate_request(request),
                 "ENV-19 state just over budget")
    request = make_request(state={"revision": 0, "bytes": b""})
    check(hp.validate_request(request)["state"]["bytes"] == b"", "ENV-19 empty state accepted")

    # ENV-20: budget closed keys and ranges.
    request = make_request(budget_overrides={"unknown": 1})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-20 budget unknown key")
    request = make_request()
    del request["call"]["budget"]["fuel"]
    expect_error("missing_field", lambda: hp.validate_request(request), "ENV-20 budget missing fuel")
    for field, value in (
        ("fuel", hp.MAX_FUEL + 1),
        ("input_bytes", hp.MAX_INPUT_BYTES + 1),
        ("memory_bytes", hp.MAX_MEMORY_BYTES + 1),
        ("output_bytes", hp.MAX_OUTPUT_BYTES + 1),
        ("table_elements", hp.MAX_TABLE_ELEMENTS + 1),
    ):
        request = make_request(budget_overrides={field: value})
        expect_error("budget_exceeded", lambda request=request: hp.validate_request(request),
                     f"ENV-20 budget {field} over max")
    for field, value in (
        ("depth", 0), ("depth", 2), ("fuel", 0), ("input_bytes", 0),
        ("memory_bytes", 0), ("output_bytes", 0),
    ):
        request = make_request(budget_overrides={field: value})
        expect_error("invalid_value", lambda request=request: hp.validate_request(request),
                     f"ENV-20 budget {field}={value}")
    for field, value in (("fuel", 1), ("input_bytes", 1), ("memory_bytes", 1), ("output_bytes", 1),
                         ("table_elements", 0)):
        request = make_request(budget_overrides={field: value})
        if field == "input_bytes":
            # input_bytes=1 is schema-valid but no non-empty canonical request
            # can fit in 1 byte; the request-level check is therefore always
            # input_too_large (documented unreachable acceptance case).
            check(hp.validate_budget(request["call"]["budget"])[field] == value,
                  "ENV-20 budget input_bytes minimum schema accepted")
            expect_error("input_too_large", lambda request=request: hp.validate_request(request),
                         "ENV-20 budget input_bytes minimum unreachable for a request")
        else:
            check(hp.validate_request(request)["call"]["budget"][field] == value,
                  f"ENV-20 budget {field} minimum accepted")
    for field, value in (("fuel", hp.MAX_FUEL), ("input_bytes", hp.MAX_INPUT_BYTES),
                         ("memory_bytes", hp.MAX_MEMORY_BYTES), ("output_bytes", hp.MAX_OUTPUT_BYTES),
                         ("table_elements", hp.MAX_TABLE_ELEMENTS)):
        request = make_request(budget_overrides={field: value})
        check(hp.validate_request(request)["call"]["budget"][field] == value,
              f"ENV-20 budget {field} maximum accepted")
    for field in ("fuel", "input_bytes", "memory_bytes", "output_bytes", "table_elements", "depth"):
        request = make_request(budget_overrides={field: True})
        expect_error("invalid_type", lambda request=request: hp.validate_request(request),
                     f"ENV-20 budget {field} bool")
    request = make_request(budget_overrides={"fuel": -1})
    expect_error("invalid_type", lambda: hp.validate_request(request), "ENV-20 budget negative")


def test_env_21_to_26_response() -> None:
    # ENV-21: ok missing output / error carrying output.
    response = make_response("ok")
    del response["output"]
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-21 ok missing output")
    response = make_response("error", output=b"bad")
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-21 error carrying output")
    response = make_response("ok", error={"code": "handler_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-21 ok carrying error")
    for disposition in ("refused", "unknown"):
        response = make_response(disposition, output=b"bad")
        expect_error("invalid_response", lambda response=response: hp.validate_response(response, kind="dispatch"),
                     f"ENV-21 {disposition} carrying output")
    response = make_response("error")
    del response["error"]
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-21 error missing error")
    check(hp.validate_response(make_response("ok", output=b""), kind="dispatch")["output"] == b"",
          "ENV-21 ok empty output accepted")

    # ENV-22: non-success response carrying state.
    for disposition in ("error", "unknown", "refused"):
        response = make_response(disposition, state={"revision": 0, "bytes": b"x"})
        expect_error("invalid_response",
                     lambda response=response: hp.validate_response(response, kind="dispatch"),
                     f"ENV-22 {disposition} carrying state")
    check(hp.validate_response(make_response("ok", state={"revision": 0, "bytes": b"x"}), kind="dispatch")
          ["state"]["revision"] == 0, "ENV-22 dispatch ok state accepted")
    for kind in ("observe", "inverse", "teardown"):
        response = make_response("ok", kind=kind, state={"revision": 0, "bytes": b"x"})
        expect_error("invalid_response",
                     lambda response=response, kind=kind: hp.validate_response(response, kind=kind),
                     f"ENV-22 {kind} state forbidden")

    # ENV-23: observe returning state or inverse_hint.
    response = make_response("ok", kind="observe", state={"revision": 0, "bytes": b"x"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="observe"),
                 "ENV-23 observe state")
    response = make_response("ok", kind="observe", inverse_hint={"op": "delete_row"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="observe"),
                 "ENV-23 observe inverse_hint")
    response = make_response("error", kind="observe", state={"revision": 0, "bytes": b"x"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="observe"),
                 "ENV-23 observe error state")
    check(hp.validate_response(make_response("ok", kind="observe", output=b"obs"), kind="observe")
          ["output"] == b"obs", "ENV-23 observe output accepted")
    check(hp.validate_response(make_response("error", kind="observe"), kind="observe")["disposition"] == "error",
          "ENV-23 observe error without state accepted")

    # ENV-24: unknown guest error.code and kind restrictions.
    response = make_response("error", error={"code": "stale_claim", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-24 Host authority code")
    response = make_response("error", error={"code": "unsupported_operation", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-24 code from wrong disposition")
    response = make_response("refused", error={"code": "handler_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-24 refused wrong code")
    response = make_response("unknown", error={"code": "invalid_input", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-24 unknown wrong code")
    response = make_response("error", error={"code": "inverse_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-24 inverse_failed on dispatch")
    check(hp.validate_response(make_response("error", kind="inverse",
                                             error={"code": "inverse_failed", "detail": ""}),
                               kind="inverse")["error"]["code"] == "inverse_failed",
          "ENV-24 inverse_failed on inverse accepted")
    check(hp.validate_response(make_response("error", kind="teardown",
                                             error={"code": "teardown_failed", "detail": ""}),
                               kind="teardown")["error"]["code"] == "teardown_failed",
          "ENV-24 teardown_failed on teardown accepted")
    response = make_response("error", kind="inverse", error={"code": "teardown_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="inverse"),
                 "ENV-24 teardown_failed on inverse")
    response = make_response("error", kind="teardown", error={"code": "inverse_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="teardown"),
                 "ENV-24 inverse_failed on teardown")
    response = make_response("error", kind="observe", error={"code": "inverse_failed", "detail": ""})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="observe"),
                 "ENV-24 inverse_failed on observe")
    for kind in ("dispatch", "inverse", "teardown", "observe"):
        for code in ("handler_failed", "invalid_input", "invalid_state"):
            response = make_response("error", kind=kind, error={"code": code, "detail": ""})
            check(hp.validate_response(response, kind=kind)["error"]["code"] == code,
                  f"ENV-24 {code} on {kind} accepted")
    for code in ("unsupported_operation", "unsupported_schema", "state_required", "operation_refused"):
        response = make_response("refused", error={"code": code, "detail": ""})
        check(hp.validate_response(response, kind="dispatch")["error"]["code"] == code,
              f"ENV-24 refused {code} accepted")
    for code in ("outcome_unknown", "result_unavailable"):
        response = make_response("unknown", error={"code": code, "detail": ""})
        check(hp.validate_response(response, kind="dispatch")["error"]["code"] == code,
              f"ENV-24 unknown {code} accepted")

    # ENV-25: invalid inverse_hint / extra target parameters.
    response = make_response("ok", inverse_hint={"op": "delete_row", "target": "x"})
    expect_error("invalid_inverse_hint", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 extra inverse_hint key")
    response = make_response("ok", inverse_hint={"op": "drop_table"})
    expect_error("invalid_inverse_hint", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 bad inverse_hint op")
    response = make_response("ok", inverse_hint={})
    expect_error("invalid_inverse_hint", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 missing inverse_hint op")
    response = make_response("ok", inverse_hint=b"delete_row")
    expect_error("invalid_inverse_hint", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 non-map inverse_hint")
    response = make_response("ok", inverse_hint={"op": 1})
    expect_error("invalid_inverse_hint", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 non-text inverse_hint op")
    for op in ("delete_row", "dispose_child"):
        response = make_response("ok", inverse_hint={"op": op})
        check(hp.validate_response(response, kind="dispatch")["inverse_hint"]["op"] == op,
              f"ENV-25 inverse_hint {op} accepted")
    response = make_response("ok", kind="observe", inverse_hint={"op": "delete_row"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="observe"),
                 "ENV-25 inverse_hint on observe")
    response = make_response("error", inverse_hint={"op": "delete_row"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="dispatch"),
                 "ENV-25 inverse_hint on error")
    response = make_response("ok", kind="inverse", inverse_hint={"op": "delete_row"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="inverse"),
                 "ENV-25 inverse_hint on inverse")
    response = make_response("ok", kind="teardown", inverse_hint={"op": "delete_row"})
    expect_error("invalid_response", lambda: hp.validate_response(response, kind="teardown"),
                 "ENV-25 inverse_hint on teardown")

    # ENV-26: guest injection of authority fields.
    for field in ("principal", "permit", "producer_id", "offset", "request_key",
                  "claim_owner", "global_seq"):
        request = make_request()
        request[field] = "x"
        expect_error("unknown_field", lambda request=request: hp.validate_request(request),
                     f"ENV-26 injected {field}")
    request = make_request(assoc_overrides={"principal": "guest"})
    expect_error("unknown_field", lambda: hp.validate_request(request), "ENV-26 nested assoc principal")
    expect_error("unknown_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "ok", "output": b"x",
                                               "principal": "guest"}, kind="dispatch"),
                 "ENV-26 response principal")
    expect_error("unknown_field",
                 lambda: hp.validate_response({"v": 1, "disposition": "error",
                                               "error": {"code": "handler_failed", "detail": "",
                                                         "permit": "x"}}, kind="dispatch"),
                 "ENV-26 error permit")


def test_env_27_to_30_layers() -> None:
    # ENV-27: a G5 native envelope sent to the Harness decoder is rejected.
    native = {
        "v": 1,
        "admission_id": ATTEMPT_ID,
        "artifact_digest": DIGEST_HEX,
        "build_id": BUILD_ID,
        "input": b"guest input",
        "logical_artifact_id": ARTIFACT_ID,
        "budget": default_budget(),
        "effect_id": EFFECT_ID,
        "run_id": RUN_ID,
    }
    native_raw = hp.encode_cbor(native)
    expect_error("unknown_field", lambda: hp.decode_request(native_raw),
                 "ENV-27 G5 native envelope to Harness decoder")
    check("admission_id" not in hp.REQUEST_KEYS and "kind" not in G5_NATIVE_KEYS,
          "ENV-27 Harness and G5 native key sets remain distinct")

    # ENV-28: a Harness envelope sent to the G5 native decoder must retain the
    # G5 rejection.  The G5 native decoder is not part of this module; this
    # case checks the closed-schema boundary that makes the rejection possible.
    harness_doc = make_request()
    check(G5_NATIVE_REQUIRED_KEYS <= set(native) <= G5_NATIVE_KEYS,
          "ENV-28 G5 native envelope shape is closed")
    check(not (G5_NATIVE_REQUIRED_KEYS <= set(harness_doc) <= G5_NATIVE_KEYS),
          "ENV-28 Harness envelope is not a G5 native envelope")
    check(any(key not in G5_NATIVE_KEYS for key in harness_doc),
          "ENV-28 Harness envelope carries G5-native unknown fields")
    check(not hasattr(hp, "decode_native_envelope"),
          "ENV-28 native decoder remains outside this module")

    # ENV-29: well-formed but forged associations are an admission-layer check.
    fake_a = make_request(assoc_overrides={"effect_id": "10000000-0000-4000-8000-000000000001",
                                           "run_id": RUN_ID, "generation": 0})
    fake_b = make_request(assoc_overrides={"effect_id": "20000000-0000-4000-8000-000000000002",
                                           "run_id": RUN_ID, "generation": 1})
    check(hp.validate_request(fake_a)["assoc"]["effect_id"] != hp.validate_request(fake_b)["assoc"]["effect_id"],
          "ENV-29 protocol accepts structurally valid but unverified associations")
    check("association_unverified" in hp.ADMISSION_ERROR_CODES,
          "ENV-29 association_unverified constant exists for admission")
    check("association_unverified" not in hp.CODEC_ERROR_CODES
          and "association_unverified" not in hp.SCHEMA_ERROR_CODES
          and "association_unverified" not in hp.RESOURCE_ERROR_CODES,
          "ENV-29 admission code is not raised by codec/schema/resource layers")

    # ENV-30: business output schema validation is an output-layer hook.
    response = make_response("ok", output=b"not-a-json-object")
    expect_error("output_schema_mismatch",
                 lambda: hp.validate_response(
                     response, kind="dispatch",
                     output_validator=lambda output, kind: output == b"{}",
                 ),
                 "ENV-30 output validator rejects")
    good = make_response("ok", output=b"{}")
    check(hp.validate_response(good, kind="dispatch",
                               output_validator=lambda output, kind: output == b"{}")["output"] == b"{}",
          "ENV-30 output validator accepts")
    expect_error("output_schema_mismatch",
                 lambda: hp.encode_response(
                     response, kind="dispatch",
                     output_validator=lambda output, kind: False,
                 ),
                 "ENV-30 encode_response output validator rejects")
    expect_error("output_schema_mismatch",
                 lambda: hp.decode_response(
                     hp.encode_response(response, kind="dispatch"), kind="dispatch",
                     output_validator=lambda output, kind: False,
                 ),
                 "ENV-30 decode_response output validator rejects")
    check("output_schema_mismatch" in hp.OUTPUT_ERROR_CODES,
          "ENV-30 output_schema_mismatch constant exists for output validation")
    check(hp.validate_response(response, kind="dispatch")["output"] == b"not-a-json-object",
          "ENV-30 protocol alone leaves business schema to the caller")


# ---------------------------------------------------------------------------
# Response disposition conditional matrix
# ---------------------------------------------------------------------------


def test_disposition_matrix() -> None:
    kinds = ("dispatch", "observe", "inverse", "teardown")
    dispositions = ("ok", "error", "unknown", "refused")
    for kind in kinds:
        for disposition in dispositions:
            response = make_response(disposition, kind=kind)
            check(hp.validate_response(response, kind=kind) == response,
                  f"matrix {kind}/{disposition} base valid")
            with_usage = make_response(disposition, kind=kind,
                                       usage={"fuel_consumed": 1, "wall_ms": 2})
            check(hp.validate_response(with_usage, kind=kind) == with_usage,
                  f"matrix {kind}/{disposition} usage valid")

    for kind in kinds:
        response = make_response("ok", kind=kind)
        del response["output"]
        expect_error("invalid_response", lambda response=response, kind=kind:
                     hp.validate_response(response, kind=kind),
                     f"matrix {kind}/ok missing output")
        response = make_response("ok", kind=kind, error={"code": "handler_failed", "detail": ""})
        expect_error("invalid_response", lambda response=response, kind=kind:
                     hp.validate_response(response, kind=kind),
                     f"matrix {kind}/ok carrying error")
        state = {"revision": 0, "bytes": b"s"}
        response = make_response("ok", kind=kind, state=state)
        if kind == "dispatch":
            check(hp.validate_response(response, kind=kind)["state"] == state,
                  "matrix dispatch/ok state valid")
        else:
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/ok state forbidden")
        hint = {"op": "delete_row"}
        response = make_response("ok", kind=kind, inverse_hint=hint)
        if kind == "dispatch":
            check(hp.validate_response(response, kind=kind)["inverse_hint"] == hint,
                  "matrix dispatch/ok inverse_hint valid")
        else:
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/ok inverse_hint forbidden")

    for kind in kinds:
        for disposition in ("error", "unknown", "refused"):
            response = make_response(disposition, kind=kind, output=b"x")
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} output forbidden")
            response = make_response(disposition, kind=kind, state={"revision": 0, "bytes": b""})
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} state forbidden")
            response = make_response(disposition, kind=kind, inverse_hint={"op": "delete_row"})
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} inverse_hint forbidden")
            response = make_response(disposition, kind=kind)
            del response["error"]
            expect_error("invalid_response", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} missing error")

    # usage shape errors are disposition independent.
    for kind in kinds:
        for disposition in dispositions:
            response = make_response(disposition, kind=kind, usage={"fuel_consumed": 1})
            expect_error("missing_field", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} usage missing wall_ms")
            response = make_response(disposition, kind=kind,
                                     usage={"fuel_consumed": 1, "wall_ms": 2, "extra": 3})
            expect_error("unknown_field", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} usage extra field")
            response = make_response(disposition, kind=kind, usage={"fuel_consumed": -1, "wall_ms": 0})
            expect_error("invalid_type", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} usage negative")
            response = make_response(disposition, kind=kind,
                                     usage={"fuel_consumed": hp.UINT53_MAX + 1, "wall_ms": 0})
            expect_error("invalid_value", lambda response=response, kind=kind:
                         hp.validate_response(response, kind=kind),
                         f"matrix {kind}/{disposition} usage overflow")


# ---------------------------------------------------------------------------
# Resource boundary controls (limit-1 / limit / limit+1)
# ---------------------------------------------------------------------------


def test_resource_boundaries() -> None:
    # Document size controls were exercised in ENV-17; here we exercise the
    # remaining budget/resource boundaries explicitly.
    request, budget_value = request_with_budget_fixed_point()
    check(hp.validate_request(request)["call"]["budget"]["input_bytes"] == budget_value,
          "budget input_bytes at exact document size accepted")
    under = copy.deepcopy(request)
    under["call"]["budget"]["input_bytes"] = budget_value - 1
    expect_error("input_too_large", lambda: hp.validate_request(under),
                 "budget input_bytes limit-1 rejected")
    over = copy.deepcopy(request)
    over["call"]["budget"]["input_bytes"] = budget_value + 1
    check(hp.validate_request(over)["call"]["budget"]["input_bytes"] == budget_value + 1,
          "budget input_bytes limit+1 accepted")

    request = make_request(call_input=b"x" * 100, budget_overrides={"input_bytes": 50})
    expect_error("input_too_large", lambda: hp.validate_request(request),
                 "call.input exceeds budget.input_bytes")
    request = make_request(call_input=b"", budget_overrides={"input_bytes": 1})
    expect_error("input_too_large", lambda: hp.validate_request(request),
                 "encoded request exceeds minimal budget.input_bytes")
    request = make_request(state={"revision": 0, "bytes": b"s" * 100},
                           budget_overrides={"input_bytes": 50})
    expect_error("budget_exceeded", lambda: hp.validate_request(request),
                 "state exceeds budget.input_bytes")

    response = make_response("ok", kind="dispatch", output=b"ok")
    raw = hp.encode_response(response, kind="dispatch")
    raw_len = len(raw)
    check(hp.validate_response(response, kind="dispatch", output_budget=raw_len) == response,
          "output_budget at response document size accepted")
    expect_error("output_too_large",
                 lambda: hp.validate_response(response, kind="dispatch", output_budget=raw_len - 1),
                 "output_budget limit-1 rejected")
    check(hp.validate_response(response, kind="dispatch", output_budget=raw_len + 1) == response,
          "output_budget limit+1 accepted")
    expect_error("invalid_value",
                 lambda: hp.validate_response(response, kind="dispatch", output_budget=0),
                 "output_budget 0 invalid")
    expect_error("invalid_value",
                 lambda: hp.validate_response(response, kind="dispatch",
                                              output_budget=hp.MAX_OUTPUT_BYTES + 1),
                 "output_budget over max invalid")
    expect_error("output_too_large",
                 lambda: hp.decode_response(raw, kind="dispatch", output_budget=raw_len - 1),
                 "decode_response output_budget limit-1 rejected")
    expect_error("output_too_large",
                 lambda: hp.encode_response(response, kind="dispatch", output_budget=raw_len - 1),
                 "encode_response output_budget limit-1 rejected")

    # Response document size limit-1 / limit / limit+1.
    for target in (hp.MAX_DOCUMENT_BYTES - 1, hp.MAX_DOCUMENT_BYTES):
        response, raw = response_at_document_size(target)
        check(len(raw) == target, f"response document size {target} constructed")
        check(hp.decode_response(raw, kind="dispatch") == response,
              f"response document size {target} accepted")
    base_response = make_response("ok", kind="dispatch", output=b"")
    base_len = len(hp.encode_response(base_response, kind="dispatch"))
    over_response = make_response(
        "ok", kind="dispatch",
        output=b"y" * (hp.MAX_DOCUMENT_BYTES - base_len - 4 + 1),
    )
    expect_error("document_too_large", lambda: hp.encode_response(over_response, kind="dispatch"),
                 "response document limit+1 rejected")

    # State/revision/attempt boundary values.
    for size in (hp.MAX_STATE_BYTES - 1, hp.MAX_STATE_BYTES):
        check(len(hp.validate_state({"revision": 0, "bytes": b"s" * size})["bytes"]) == size,
              f"state size {size} accepted")
    expect_error("state_too_large",
                 lambda: hp.validate_state({"revision": 0, "bytes": b"s" * (hp.MAX_STATE_BYTES + 1)}),
                 "state size limit+1 rejected")
    check(hp.validate_uint53(hp.UINT53_MAX) == hp.UINT53_MAX, "Uint53 max accepted")
    expect_error("invalid_value", lambda: hp.validate_uint53(hp.UINT53_MAX + 1),
                 "Uint53 limit+1 rejected")
    expect_error("invalid_type", lambda: hp.validate_uint53(-1), "Uint53 negative rejected")
    expect_error("invalid_type", lambda: hp.validate_uint53(True), "Uint53 bool rejected")
    expect_error("invalid_type", lambda: hp.validate_uint53("1"), "Uint53 string rejected")
    expect_error("invalid_type", lambda: hp.validate_uint53(1.0), "Uint53 float rejected")
    check(hp.validate_positive53(1) == 1, "Positive53 min accepted")
    check(hp.validate_positive53(hp.UINT53_MAX) == hp.UINT53_MAX, "Positive53 max accepted")
    expect_error("invalid_value", lambda: hp.validate_positive53(0), "Positive53 zero rejected")
    expect_error("invalid_value", lambda: hp.validate_positive53(hp.UINT53_MAX + 1),
                 "Positive53 limit+1 rejected")
    expect_error("invalid_type", lambda: hp.validate_positive53(-1), "Positive53 negative rejected")


# ---------------------------------------------------------------------------
# CBOR negative/encoding edge cases beyond the ENV matrix
# ---------------------------------------------------------------------------


def test_cbor_edges() -> None:
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x19\x00\x18"),
                 "non-shortest 2-byte uint 24")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x1a\x00\x00\x01\x00"),
                 "non-shortest 4-byte uint 256")
    expect_error("noncanonical_cbor",
                 lambda: hp.decode_cbor(b"\x1b" + (65536).to_bytes(8, "big")),
                 "non-shortest 8-byte uint 65536")
    expect_error("noncanonical_cbor", lambda: hp.decode_cbor(b"\x38\x01"),
                 "non-shortest negative integer")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x1f"),
                 "major 0 additional info 31")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x3f"),
                 "major 1 additional info 31")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xdc\x00"),
                 "tag with reserved additional info")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xf8\x20"),
                 "simple value with one-byte argument")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xfa\x00\x00\x00\x00"),
                 "float 32 again")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x5a\x00\x01\x00\x00" + b"x" * 100),
                 "truncated large byte string")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\x82\x00"),
                 "truncated array")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x61a"),
                 "truncated map value")

    expect_error("invalid_type", lambda: hp.encode_cbor(None), "encoder rejects null")
    expect_error("invalid_type", lambda: hp.encode_cbor(1.5), "encoder rejects float")
    expect_error("invalid_type", lambda: hp.encode_cbor(-1), "encoder rejects negative int")
    expect_error("invalid_value", lambda: hp.encode_cbor(2**64), "encoder rejects uint64 overflow")
    expect_error("invalid_type", lambda: hp.encode_cbor({1: "x"}), "encoder rejects non-text key")
    expect_error("invalid_type", lambda: hp.encode_cbor({True: "x"}), "encoder rejects bool key")
    expect_error("duplicate_key", lambda: hp.encode_cbor(hp.CborMap([("a", 1), ("a", 2)])),
                 "encoder rejects duplicate keys")
    expect_error("invalid_type", lambda: hp.encode_cbor(hp.CborMap([("a", 1), ("b",)])),
                 "encoder rejects malformed map pair")
    expect_error("invalid_type", lambda: hp.encode_cbor({"a": object()}),
                 "encoder rejects unsupported nested value")
    expect_error("invalid_type", lambda: hp.decode_cbor("not bytes"), "decoder rejects text input")
    expect_error("invalid_type", lambda: hp.decode_cbor(b"\x20"),
                 "decoder rejects negative value")
    check(hp.decode_cbor(memoryview(b"\x01")) == 1, "decoder accepts memoryview bytes")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\xf4\x01"),
                 "decoder rejects bool map key")
    expect_error("malformed_cbor", lambda: hp.decode_cbor(b"\xa1\x40\x01"),
                 "decoder rejects bytes map key")
    check(hp.decode_cbor(b"\x78\x18" + b"a" * 24) == "a" * 24,
          "decoder accepts 1-byte length 24")
    check(hp.decode_cbor(b"\x79\x01\x00" + b"a" * 256) == "a" * 256,
          "decoder accepts 2-byte length 256")
    expect_error("trailing_bytes", lambda: hp.decode_cbor(b"\x01\x02\x03"),
                 "decoder rejects three trailing items")
    expect_error("trailing_bytes", lambda: hp.decode_cbor(b"\xa1\x61a\x01\x00"),
                 "decoder rejects trailing zero after map")


# ---------------------------------------------------------------------------
# Digest domains
# ---------------------------------------------------------------------------


def test_digests() -> None:
    vectors = {
        "request": "88844a18e35965f96bc1b6a55f62e47efb968abecb8e8fafdadac4f332a9c71c",
        "response": "67ad541d145d58fe057b8b4f973ddbfbe328b9304e3022a7f0cca43efe028124",
        "input": "edc8bcfd16937ccd10b6d29548d2be02cacaa3493647fe3ac14a10519efa8b7b",
        "output": "7eedf11bbc0c4dd0a96c85e65f85fb38c745e7233b02b24e09334134b0a3a890",
        "state": "478350d0fcdbbb48ae055a13575b7d21639e4ade8d88aa2ace0f5275ecaa0b3d",
        "binding": "b8d6c9caa78c5bd962752dedc926b23e286f7ec7b9986e724a99571280d092e5",
        "budget": "a533705ec011e2cf715bc1c61a32d0b433da0bb2fca7b5985ebf0bbdfa569ae1",
        "snapshot-binding": "071ec57c8512b61991e27aed52578529d61abd4928a067dc3a4d414b7238e20c",
    }
    for domain, expected in vectors.items():
        check(hp.domain_digest(domain, b"abc") == expected, f"digest vector {domain}")
        check(len(expected) == 64 and expected == expected.lower(), f"digest vector lowercase {domain}")
    check(len(set(vectors.values())) == 8, "same bytes produce distinct digests per domain")
    check(hp.domain_digest("request", b"abc") != hp.domain_digest("response", b"abc"),
          "request/response domain separation")
    check(hp.domain_digest("input", b"abc") != hp.domain_digest("output", b"abc"),
          "input/output domain separation")
    check(hp.domain_digest("state", b"abc") != hp.domain_digest("binding", b"abc"),
          "state/binding domain separation")
    check(hp.domain_digest("budget", b"abc") != hp.domain_digest("snapshot-binding", b"abc"),
          "budget/snapshot-binding domain separation")
    expect_error("invalid_value", lambda: hp.domain_digest("unknown", b"abc"),
                 "unknown digest domain")
    expect_error("invalid_type", lambda: hp.domain_digest("request", "abc"),
                 "digest data must be bytes")

    check(hp.request_digest(b"abc") == vectors["request"], "request_digest helper")
    check(hp.response_digest(b"abc") == vectors["response"], "response_digest helper")
    check(hp.input_digest(b"abc") == vectors["input"], "input_digest helper")
    check(hp.output_digest(b"abc") == vectors["output"], "output_digest helper")
    check(hp.state_digest(b"abc") == vectors["state"], "state_digest helper")
    check(hp.binding_digest(b"abc") == vectors["binding"], "binding_digest bytes helper")
    check(hp.budget_digest(b"abc") == vectors["budget"], "budget_digest bytes helper")
    check(hp.snapshot_binding_digest(b"abc") == vectors["snapshot-binding"],
          "snapshot_binding_digest bytes helper")

    check(hp.binding_digest({"a": 1, "b": "x"}) ==
          "3e6b9e8a0173dfa6a861c415c4898319a90ce31b4cf9780bdbd90e3f6595c678",
          "binding_digest mapping canonical JSON vector")
    check(hp.binding_digest({"b": "x", "a": 1}) == hp.binding_digest({"a": 1, "b": "x"}),
          "binding_digest mapping key order independent")
    check(hp.binding_digest(canonical_json_bytes({"a": 1, "b": "x"})) ==
          hp.binding_digest({"a": 1, "b": "x"}),
          "binding_digest mapping equals canonical JSON bytes")
    small_budget = {
        "depth": 1, "fuel": 1000, "input_bytes": 100,
        "memory_bytes": 1024, "output_bytes": 100, "table_elements": 2,
    }
    check(hp.budget_digest(small_budget) ==
          "a0be9bfecde8265d16d3144b66aa5a4c9386ab5cd3829afeb008531abd12abb8",
          "budget_digest mapping canonical JSON vector")
    check(hp.snapshot_binding_digest({"fiber_id": "f", "episode_id": "e"}) ==
          "8e3d3257d9951cca2c0f0c2dce4a32d8229dc7431d3901e11ec37604631c8c4b",
          "snapshot_binding_digest mapping canonical JSON vector")
    expect_error("invalid_value", lambda: hp.binding_digest({"a": 1.5}),
                 "binding_digest rejects float canonical JSON")
    expect_error("invalid_type", lambda: hp.binding_digest(1),
                 "binding_digest rejects non-bytes non-mapping")
    expect_error("invalid_type", lambda: hp.budget_digest(1),
                 "budget_digest rejects non-bytes non-mapping")
    expect_error("invalid_type", lambda: hp.snapshot_binding_digest(1),
                 "snapshot_binding_digest rejects non-bytes non-mapping")

    request_raw = hp.encode_request(make_request())
    response_raw = hp.encode_response(make_response(), kind="dispatch")
    check(hp.request_digest(request_raw) == hashlib.sha256(
        b"v29.harness.request.v1\0" + request_raw).hexdigest(),
        "request_digest matches domain prefix + encoded request")
    check(hp.response_digest(response_raw) == hashlib.sha256(
        b"v29.harness.response.v1\0" + response_raw).hexdigest(),
        "response_digest matches domain prefix + encoded response")
    check(hp.input_digest(b"") == hashlib.sha256(
        b"v29.harness.input.v1\0").hexdigest(),
        "input_digest includes empty bytes")
    check(hp.output_digest(b"") == hashlib.sha256(
        b"v29.harness.output.v1\0").hexdigest(),
        "output_digest includes empty output")
    check(hp.state_digest(b"") == hashlib.sha256(
        b"v29.harness.state.v1\0").hexdigest(),
        "state_digest includes empty state")
    check(hp.request_digest(b"abc") != hp.response_digest(b"abc"),
          "request and response digests never substitute")
    check(hp.input_digest(b"abc") != hp.request_digest(b"abc"),
          "input digest never substitutes for request digest")


# ---------------------------------------------------------------------------
# Disposition -> V25 mapping and ExecutionResult helper
# ---------------------------------------------------------------------------


def test_execution_result_mapping() -> None:
    check(hp.DISPOSITION_TO_V25["ok"] == "responded_ok", "ok maps to responded_ok")
    check(hp.DISPOSITION_TO_V25["error"] == "responded_error", "error maps to responded_error")
    check(hp.DISPOSITION_TO_V25["refused"] == "responded_error", "refused maps to responded_error")
    check(hp.DISPOSITION_TO_V25["unknown"] == "send_uncertain", "unknown maps to send_uncertain")
    check(hp.DISPOSITION_TO_V25["known_not_sent"] == "known_not_sent",
          "Host known_not_sent label is preserved")
    check(hp.DISPOSITION_TO_V25["send_uncertain"] == "send_uncertain",
          "Host send_uncertain label is preserved")
    for disposition, expected in (
        ("ok", "responded_ok"), ("error", "responded_error"), ("refused", "responded_error"),
        ("unknown", "send_uncertain"), ("known_not_sent", "known_not_sent"),
        ("send_uncertain", "send_uncertain"),
    ):
        check(hp.disposition_to_v25(disposition) == expected,
              f"disposition_to_v25 {disposition}")
    expect_error("invalid_value", lambda: hp.disposition_to_v25("cancelled"),
                 "disposition_to_v25 rejects unknown disposition")
    check(hp.V25_LABELS == frozenset({
        "responded_ok", "responded_error", "known_not_sent", "send_uncertain",
    }), "V25 four-label set is closed")

    ok_response = make_response("ok", output=b"result", usage={"fuel_consumed": 5, "wall_ms": 7})
    result = hp.to_execution_result(ok_response, kind="dispatch")
    check(isinstance(result, ExecutionResult), "to_execution_result returns ExecutionResult")
    check(result.disposition == "responded_ok", "ok result label")
    check(result.value is None, "ok result never receives raw output bytes by default")
    check(result.error is None and result.cleanup == "complete", "ok result error/cleanup")
    check(result.wall_ms == 7, "usage.wall_ms propagates to ExecutionResult")
    custom = hp.to_execution_result(ok_response, kind="dispatch", value={"decoded": True})
    check(custom.value == {"decoded": True}, "custom decoded value override")
    decoded = hp.to_execution_result(
        ok_response, kind="dispatch",
        output_decoder=lambda output, kind: {"decoded": output.decode("utf-8"), "kind": kind},
    )
    check(decoded.value == {"decoded": "result", "kind": "dispatch"},
          "output_decoder callback produces the business value")
    expect_error("invalid_value",
                 lambda: hp.to_execution_result(
                     ok_response, kind="dispatch", value={"x": 1},
                     output_decoder=lambda output, kind: {"y": 2},
                 ),
                 "value and output_decoder are mutually exclusive")
    custom_wall = hp.to_execution_result(ok_response, kind="dispatch", wall_ms=11)
    check(custom_wall.wall_ms == 11, "explicit wall_ms override")

    error_response = make_response("error", error={"code": "handler_failed", "detail": "boom"})
    error_result = hp.to_execution_result(error_response, kind="dispatch")
    check(error_result.disposition == "responded_error", "error result label")
    check(error_result.error == {"code": "handler_failed", "detail": "boom"},
          "error result error mapping")
    check(error_result.value is None, "error result value is None")

    refused_response = make_response("refused", error={"code": "operation_refused", "detail": ""})
    refused_result = hp.to_execution_result(refused_response, kind="dispatch")
    check(refused_result.disposition == "responded_error", "refused result label")
    check(refused_result.error == {"code": "operation_refused", "detail": ""},
          "refused result error mapping")

    unknown_response = make_response("unknown", error={"code": "outcome_unknown", "detail": ""})
    unknown_result = hp.to_execution_result(unknown_response, kind="dispatch")
    check(unknown_result.disposition == "send_uncertain", "unknown result label")
    check(unknown_result.cleanup == "unknown", "unknown result conservative cleanup")
    check(unknown_result.residual_debt == {"reason": "harness_unknown"},
          "unknown result conservative residual debt")
    unknown_custom = hp.to_execution_result(
        unknown_response, kind="dispatch", cleanup="pending",
        residual_debt={"reason": "custom"},
    )
    check(unknown_custom.cleanup == "pending" and unknown_custom.residual_debt == {"reason": "custom"},
          "unknown result explicit cleanup/debt override")
    unknown_wall = hp.to_execution_result(
        unknown_response, kind="dispatch", wall_ms=13,
    )
    check(unknown_wall.wall_ms == 13, "explicit wall_ms override on unknown")

    expect_error("invalid_value",
                 lambda: hp.to_execution_result(ok_response, kind="dispatch", cleanup="bogus"),
                 "to_execution_result validates cleanup")
    expect_error("invalid_response",
                 lambda: hp.to_execution_result({"v": 1, "disposition": "ok"}, kind="dispatch"),
                 "to_execution_result validates response")
    expect_error("invalid_response",
                 lambda: hp.to_execution_result(
                     make_response("ok", kind="observe", state={"revision": 0, "bytes": b""}),
                     kind="observe",
                 ),
                 "to_execution_result rejects observe state")


# ---------------------------------------------------------------------------
# Additional schema type/shape edges
# ---------------------------------------------------------------------------


def test_schema_type_edges() -> None:
    # Top-level shape and required fields.
    expect_error("invalid_type", lambda: hp.validate_request([]), "request non-map")
    expect_error("missing_field", lambda: hp.validate_request({}), "request empty map")
    expect_error("invalid_type", lambda: hp.validate_response([]), "response non-map")
    expect_error("missing_field", lambda: hp.validate_response({}), "response empty map")

    # Request nested type errors.
    request = make_request()
    request["harness"] = b"x"
    expect_error("invalid_type", lambda: hp.validate_request(request), "harness non-map")
    request = make_request(harness_overrides={"logical_artifact_id": 1})
    expect_error("invalid_type", lambda: hp.validate_request(request), "artifact non-text")
    request = make_request(s3=True, artifact=1)
    expect_error("invalid_type", lambda: hp.validate_request(request), "S3 artifact non-text")
    request = make_request(build_id=1)
    expect_error("invalid_type", lambda: hp.validate_request(request), "build_id non-text")
    request = make_request(assoc_overrides={"attempt": True})
    expect_error("invalid_type", lambda: hp.validate_request(request), "attempt bool")
    request = make_request(assoc_overrides={"fence": "0"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "fence string")
    request = make_request(assoc_overrides={"run_id": 1, "generation": 0})
    expect_error("invalid_type", lambda: hp.validate_request(request), "run_id non-text")
    request = make_request(run=True, assoc_overrides={"generation": "0"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "generation string")
    request = make_request()
    request["assoc"] = b"x"
    expect_error("invalid_type", lambda: hp.validate_request(request), "assoc non-map")
    request = make_request()
    request["call"] = b"x"
    expect_error("invalid_type", lambda: hp.validate_request(request), "call non-map")
    request = make_request(call_overrides={"key": 1})
    expect_error("invalid_type", lambda: hp.validate_request(request), "key non-text")
    request = make_request(call_overrides={"op": 1})
    expect_error("invalid_type", lambda: hp.validate_request(request), "op non-text")
    request = make_request(call_overrides={"input": "not-bytes"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "input non-bytes")
    request = make_request(call_overrides={"budget": b"x"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "budget non-map")
    request = make_request()
    request["expect"] = b"x"
    expect_error("invalid_type", lambda: hp.validate_request(request), "expect non-map")
    request = make_request(expect_overrides={"output_schema_version": True})
    expect_error("invalid_type", lambda: hp.validate_request(request), "expect bool")
    request = make_request(expect_overrides={"output_schema_version": -1})
    expect_error("invalid_type", lambda: hp.validate_request(request), "expect negative")
    request = make_request(state={"revision": 0, "bytes": "not-bytes"})
    expect_error("invalid_type", lambda: hp.validate_request(request), "state bytes non-bytes")
    request = make_request(state={"revision": 0, "bytes": b"", "extra": 1})
    expect_error("unknown_field", lambda: hp.validate_request(request), "state extra field")
    request = make_request(state={"revision": 0})
    expect_error("missing_field", lambda: hp.validate_request(request), "state missing bytes")
    request = make_request()
    request["state"] = b"x"
    expect_error("invalid_type", lambda: hp.validate_request(request), "state non-map")

    # Response nested type/value errors.
    response = make_response("ok", output="not-bytes")
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response output non-bytes")
    response = make_response("error", error={"code": 1, "detail": ""})
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "error code non-text")
    response = make_response("error", error={"code": "handler_failed", "detail": 1})
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "error detail non-text")
    response = make_response("error", error=b"x")
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "error non-map")
    response = make_response("ok", usage=b"x")
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "usage non-map")
    response = make_response("ok", usage={"fuel_consumed": "1", "wall_ms": 0})
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "usage non-int")
    response = make_response("ok", state=b"x")
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state non-map")
    response = make_response("ok", state={"revision": 0, "bytes": b"x", "extra": 1})
    expect_error("unknown_field", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state extra field")
    response = make_response("ok", state={"revision": 0})
    expect_error("missing_field", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state missing bytes")
    response = make_response("ok", state={"revision": 0, "bytes": b"s" * (hp.MAX_STATE_BYTES + 1)})
    expect_error("state_too_large", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state too large")
    response = make_response("ok", state={"revision": hp.UINT53_MAX + 1, "bytes": b""})
    expect_error("invalid_value", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state revision overflow")
    response = make_response("ok", state={"revision": 5, "bytes": b""})
    check(hp.validate_response(response, kind="dispatch", request_state_revision=5) == response,
          "response state revision matches request")
    expect_error("invalid_response",
                 lambda: hp.validate_response(response, kind="dispatch", request_state_revision=4),
                 "response state revision mismatch")
    response = make_response("ok", state={"revision": -1, "bytes": b""})
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response state negative revision")

    # Response disposition type/value.
    response = make_response("ok")
    response["disposition"] = "OK"
    expect_error("invalid_value", lambda: hp.validate_response(response, kind="dispatch"),
                 "response disposition case")
    response = make_response("ok")
    response["disposition"] = 1
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response disposition non-text")
    response = make_response("ok")
    response["v"] = True
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response v bool")
    response = make_response("ok")
    response["v"] = "1"
    expect_error("invalid_type", lambda: hp.validate_response(response, kind="dispatch"),
                 "response v string")

    # Inverse/teardown success output must be empty.
    for kind in ("inverse", "teardown"):
        response = make_response("ok", kind=kind, output=b"nonempty")
        expect_error("invalid_response",
                     lambda response=response, kind=kind: hp.validate_response(response, kind=kind),
                     f"{kind} nonempty success output")
    check(hp.validate_response(make_response("ok", kind="dispatch", output=b"nonempty"),
                               kind="dispatch")["output"] == b"nonempty",
          "dispatch nonempty output accepted")
    check(hp.validate_response(make_response("ok", kind="observe", output=b"nonempty"),
                               kind="observe")["output"] == b"nonempty",
          "observe nonempty output accepted")

    # HC sections 5.1-5.6 do not put inverse/teardown origin fields in the
    # guest request; they belong to the Host binding object (HC 6.4) and event
    # payloads (HC 8.3).  The closed request schema therefore rejects them.
    for field, value in (
        ("origin_effect_id", EFFECT_ID),
        ("contribution_id", ARTIFACT_ID),
        ("contribution_seq", 1),
        ("inverse_digest", DIGEST_HEX),
    ):
        request = make_request("inverse", assoc_overrides={field: value})
        expect_error("unknown_field", lambda request=request: hp.validate_request(request),
                     f"request assoc does not accept {field}")
    binding_object = {
        "v": 1,
        "origin_effect_id": EFFECT_ID,
        "contribution_id": ARTIFACT_ID,
        "contribution_seq": 1,
        "inverse_digest": DIGEST_HEX,
    }
    check(hp.binding_digest(binding_object) == hp.domain_digest(
        "binding", canonical_json_bytes(binding_object)),
        "binding_digest accepts origin fields in the Host binding object")

    # Scalar helper direct edges.
    check(hp.validate_uuid_text(EFFECT_ID) == EFFECT_ID, "UUID helper accepts lowercase")
    expect_error("invalid_value", lambda: hp.validate_uuid_text(hp.ZERO_UUID, nonzero=True),
                 "UUID helper rejects zero when requested")
    check(hp.validate_uuid_text(hp.ZERO_UUID) == hp.ZERO_UUID,
          "UUID helper allows zero by default")
    check(hp.validate_digest_hex(DIGEST_HEX) == DIGEST_HEX, "digest helper accepts lowercase hex")
    expect_error("invalid_value", lambda: hp.validate_digest_hex(DIGEST_HEX.upper()),
                 "digest helper rejects uppercase")
    check(hp.validate_detail_text("") == "", "detail helper accepts empty")
    expect_error("invalid_value", lambda: hp.validate_detail_text("d" * 1025),
                 "detail helper rejects overlong")
    expect_error("state_too_large",
                 lambda: hp.validate_state_bytes(b"s" * (hp.MAX_STATE_BYTES + 1)),
                 "state bytes helper rejects overlong")
    expect_error("document_too_large",
                 lambda: hp.validate_payload_bytes(b"x" * (hp.MAX_DOCUMENT_BYTES + 1)),
                 "payload helper rejects over document limit")
    expect_error("invalid_value", lambda: hp.validate_abi_text("other-abi"),
                 "ABI helper rejects unknown ABI")
    expect_error("invalid_value", lambda: hp.validate_key_text(" leading"),
                 "KeyText helper rejects leading whitespace")
    expect_error("invalid_value", lambda: hp.validate_op_text(""), "OpText helper rejects empty")


# ---------------------------------------------------------------------------
# Constants, closed sets, and import discipline
# ---------------------------------------------------------------------------


def test_constants_and_boundaries() -> None:
    check(hp.PROTOCOL_ID == "v29-harness-envelope-v1", "protocol id")
    check(hp.CBOR_PROFILE_ID == "v29-cbor-profile-v1", "CBOR profile id")
    check(hp.REQUEST_KINDS == frozenset({"dispatch", "inverse", "teardown", "observe"}),
          "request kind closed set")
    check(hp.DISPOSITIONS == frozenset({"ok", "error", "unknown", "refused"}),
          "guest disposition closed set")
    check(hp.INVERSE_OPS == frozenset({"delete_row", "dispose_child"}), "closed inverse ops")
    check(hp.KIND_OPS["teardown"] == frozenset({"teardown"}), "teardown op closed set")
    check(hp.KIND_OPS["observe"] == frozenset({"observe"}), "observe op closed set")
    check("dispatch" not in hp.KIND_OPS, "dispatch handler ops are not frozen in protocol")
    check(hp.ABI_VERSIONS == frozenset({hp.S1_ABI_VERSION, hp.S3_ABI_VERSION}), "ABI closed set")
    check(hp.BUDGET_KEYS == frozenset({
        "depth", "fuel", "input_bytes", "memory_bytes", "output_bytes", "table_elements",
    }), "budget six-key closed set")
    check(hp.MAX_DOCUMENT_BYTES == 1_048_576, "document limit constant")
    check(hp.MAX_DEPTH == 32 and hp.MAX_NODES == 65_536, "CBOR limits constants")
    check(hp.MAX_STATE_BYTES == 65_536, "state limit constant")
    check(hp.UINT53_MAX == 9_007_199_254_740_991, "Uint53 max constant")

    code_sets = [
        hp.CODEC_ERROR_CODES, hp.SCHEMA_ERROR_CODES, hp.RESOURCE_ERROR_CODES,
        hp.ADMISSION_ERROR_CODES, hp.OUTPUT_ERROR_CODES, hp.GUEST_ERROR_CODES,
        hp.AUTHORITY_ERROR_CODES, hp.EXECUTION_ERROR_CODES,
    ]
    for index, left in enumerate(code_sets):
        for right in code_sets[index + 1:]:
            check(left.isdisjoint(right), "error-code categories are disjoint")
    check(hp.ALL_ERROR_CODES == frozenset().union(*code_sets), "ALL_ERROR_CODES is the union")
    check(hp.CODEC_ERROR_CODES == frozenset({
        "malformed_cbor", "noncanonical_cbor", "duplicate_key", "trailing_bytes",
    }), "codec error closed set")
    check(hp.SCHEMA_ERROR_CODES == frozenset({
        "unknown_field", "missing_field", "invalid_type", "invalid_value",
        "unsupported_version", "invalid_kind",
    }), "schema error closed set")
    check(hp.RESOURCE_ERROR_CODES == frozenset({
        "document_too_large", "depth_exceeded", "node_limit_exceeded",
        "input_too_large", "output_too_large", "state_too_large", "budget_exceeded",
    }), "resource error closed set")
    check(hp.ADMISSION_ERROR_CODES == frozenset({
        "association_unverified", "pin_mismatch", "artifact_mismatch",
        "operation_not_allowed", "profile_not_admitted",
    }), "admission error closed set")
    check(hp.OUTPUT_ERROR_CODES == frozenset({
        "invalid_response", "output_schema_mismatch", "invalid_inverse_hint",
    }), "output error closed set")
    check("known_not_sent" not in hp.DISPOSITIONS and "send_uncertain" not in hp.DISPOSITIONS,
          "Host/V25 labels are not guest dispositions")
    check(hp.DIGEST_DOMAINS == frozenset({
        "request", "response", "input", "output", "state", "binding", "budget",
        "snapshot-binding",
    }), "digest domain closed set")
    check(hp.DIGEST_DOMAIN_PREFIXES["request"] == b"v29.harness.request.v1\0",
          "request digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["response"] == b"v29.harness.response.v1\0",
          "response digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["input"] == b"v29.harness.input.v1\0",
          "input digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["output"] == b"v29.harness.output.v1\0",
          "output digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["state"] == b"v29.harness.state.v1\0",
          "state digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["binding"] == b"v29.harness.binding.v1\0",
          "binding digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["budget"] == b"v29.harness.budget.v1\0",
          "budget digest prefix")
    check(hp.DIGEST_DOMAIN_PREFIXES["snapshot-binding"] ==
          b"v29.harness.snapshot-binding.v1\0", "snapshot-binding digest prefix")

    # The module is pure Python and does not import a CBOR library or worker.
    source = Path(hp.__file__).read_text(encoding="utf-8")
    for forbidden in ("import cbor2", "from cbor2", "import cbor", "from cbor",
                      "v29.runtime.worker", "import sqlite3", "import psycopg"):
        check(forbidden not in source, f"module has no forbidden dependency: {forbidden}")
    check("from v29.runtime.gateway import" in source,
          "module reuses the existing ExecutionResult boundary")


def main() -> int:
    test_positive_requests()
    test_positive_responses()
    test_positive_cbor()
    test_env_01_to_07_codec()
    test_env_08_to_16_schema()
    test_env_17_to_20_resources()
    test_env_21_to_26_response()
    test_env_27_to_30_layers()
    test_disposition_matrix()
    test_resource_boundaries()
    test_cbor_edges()
    test_digests()
    test_execution_result_mapping()
    test_schema_type_edges()
    test_constants_and_boundaries()
    if CASES < 120:
        raise AssertionError(f"expected at least 120 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
