#!/usr/bin/env python3
"""Standalone V29 G1S-01 seam checks; no database, provider, pytest, or network I/O."""
from __future__ import annotations

import ast
import builtins
import hashlib
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import (  # noqa: E402
    DISPOSITIONS,
    REQUEST_CLOSED_KEYS,
    REQUEST_OPTIONAL_KEYS,
    REQUEST_REQUIRED_KEYS,
    RESPONSE_CLOSED_KEYS,
    RESPONSE_OPTIONAL_KEYS,
    RESPONSE_REQUIRED_KEYS,
    SAFE_INTEGER_MAX,
    SAFE_INTEGER_MIN,
    canonical_digest,
    canonical_json_bytes,
    canonical_key_bytes,
    parse_canonical_json,
)
from v29.contracts.errors import ContractError, INVALID_ARGS  # noqa: E402
from v29.contracts.identity import derive_request_identity  # noqa: E402
from v29.exec import seam  # noqa: E402

CASES = 0
UUID_ZERO = "00000000-0000-0000-0000-000000000000"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def raised(exc_type, fn):
    try:
        fn()
    except exc_type as exc:
        return exc
    except Exception as exc:
        raise AssertionError(f"unexpected exception type: {type(exc).__name__}") from exc
    raise AssertionError("expected exception")


def expect_invalid_args(fn, label: str):
    exc = raised(ContractError, fn)
    error = exc.error_object()
    check(error.get("code") == INVALID_ARGS, label + " error.code invalid_args")
    check(error.get("retryable") is False, label + " invalid_args not retryable")
    return exc


def expect_contract_detail(fn, label: str, detail: str) -> None:
    exc = expect_invalid_args(fn, label)
    check(exc.detail == detail, label + " rejection reason")


def expect_invalid_wire_zero_writes(wire: bytes, label: str) -> None:
    attempts: list[str] = []

    def blocked(name):
        def inner(*_args, **_kwargs):
            attempts.append(name)
            raise RuntimeError(name + " blocked")
        return inner

    original_open = builtins.open
    original_os_open = os.open
    original_os_write = os.write
    original_socket = socket.socket
    original_create_connection = socket.create_connection
    builtins.open = blocked("open")
    os.open = blocked("os.open")
    os.write = blocked("os.write")
    socket.socket = blocked("socket.socket")
    socket.create_connection = blocked("socket.create_connection")
    try:
        error = expect_invalid_args(lambda: seam.parse_request(wire), label).error_object()
    finally:
        builtins.open = original_open
        os.open = original_os_open
        os.write = original_os_write
        socket.socket = original_socket
        socket.create_connection = original_create_connection
    check(attempts == [], label + " zero writes")
    check("disposition" not in error, label + " parser error invents no disposition")


def valid_request() -> dict:
    return {
        "v": 1,
        "request_key": "rk-1",
        "method": "claim",
        "obligation_id": UUID_ZERO,
        "expected_version": 0,
        "payload": {"current_auth": {}, "record": {}},
    }


def valid_response() -> dict:
    return {
        "v": 1,
        "ok": False,
        "disposition": "unknown",
        "error": {"code": "invalid_args", "retryable": False},
    }


def check_closed_sets() -> None:
    check(REQUEST_REQUIRED_KEYS == frozenset({"v", "request_key", "method", "payload"}), "request required key set exact")
    check(REQUEST_OPTIONAL_KEYS == frozenset({"obligation_id", "expected_version"}), "request optional key set exact")
    check(REQUEST_CLOSED_KEYS == frozenset({"v", "request_key", "method", "payload", "obligation_id", "expected_version"}), "request closed key set exact")
    check(RESPONSE_REQUIRED_KEYS == frozenset({"v", "ok", "disposition", "error"}), "response required key set exact")
    check(RESPONSE_OPTIONAL_KEYS == frozenset({"obligation", "receipt"}), "response optional key set exact")
    check(RESPONSE_CLOSED_KEYS == frozenset({"v", "ok", "disposition", "obligation", "receipt", "error"}), "response closed key set exact")
    check(DISPOSITIONS == frozenset({"committed", "replay", "conflict", "stale", "unknown"}), "disposition set exact")
    check("invalid" not in DISPOSITIONS, "disposition invalid absent")

    ledger = {"claim", "commit_boundary", "revalidate", "settle", "reconcile_original", "reread_record", "reread_boundary"}
    owner = {"probe_visibility", "active_owner_incarnation", "reread_core_state", "record_outcome_receipt"}
    service = {
        "create",
        "mark_boundary_committed",
        "mark_executing",
        "mark_evidence_ready",
        "mark_settled",
        "mark_visibility_unknown",
        "mark_unknown",
        "start_compensation",
        "mark_compensated",
        "mark_compensation_failed",
        "mark_compensation_not_sent",
        "mark_not_sent",
        "resolve",
        "classify_visibility",
        "reconcile_orphan",
        "get",
    }
    check(seam.LEDGER_PORT_METHODS == frozenset(ledger), "LedgerPort method set exact")
    check(seam.OWNER_LEDGER_PORT_METHODS == frozenset(owner), "OwnerLedgerPort method set exact")
    check(seam.EXTERNAL_OBLIGATION_SERVICE_METHODS == frozenset(service), "ExternalObligationService method set exact")
    check(seam.SEAM_METHODS == frozenset(ledger | owner | service), "seam closed method set exact")
    check(len(seam.SEAM_METHODS) == 27, "seam closed method count")


def check_canonical_encoder() -> None:
    compact = canonical_json_bytes({"a": [1, True, None, "x"]})
    check(compact == b'{"a":[1,true,null,"x"]}', "compact canonical encoding")
    check(not compact.endswith(b"\n"), "canonical bytes have no trailing LF")

    escaped = canonical_json_bytes({"s": '"\\\n\x00é/😀'})
    expected_escaped = '{"s":"\\"\\\\\\u000a\\u0000é/😀"}'.encode("utf-8")
    check(escaped == expected_escaped, "single string escape form")
    check(b"\\n" not in escaped and b"\\/" not in escaped, "shorthand newline and slash escapes absent")

    boundary = canonical_json_bytes({"c": "\x1f \x7f"})
    expected_boundary = '{"c":"\\u001f \x7f"}'.encode("utf-8")
    check(boundary == expected_boundary, "control boundary escapes and space/DEL raw bytes")

    keyed = {"😀": 0, "～": 0, "€": 0, "é": 0, "z": 0, "a": 0}
    expected_keyed = '{"a":0,"z":0,"é":0,"€":0,"～":0,"😀":0}'.encode("utf-8")
    check(canonical_json_bytes(keyed) == expected_keyed, "object keys ordered by UTF-8 bytes")
    check(canonical_key_bytes("é") == "é".encode("utf-8"), "key ordering primitive uses UTF-8 bytes")

    check(canonical_json_bytes({"n": 0}) == b'{"n":0}', "zero integer encoding")
    check(canonical_json_bytes({"n": SAFE_INTEGER_MIN}) == b'{"n":-9007199254740991}', "safe integer minimum accepted")
    check(canonical_json_bytes({"n": SAFE_INTEGER_MAX}) == b'{"n":9007199254740991}', "safe integer maximum accepted")
    for integer in (SAFE_INTEGER_MIN - 1, SAFE_INTEGER_MAX + 1):
        expect_contract_detail(
            lambda integer=integer: canonical_json_bytes({"n": integer}),
            "unsafe integer encoder rejection",
            "unsafe integer rejected",
        )
    for number in (1.0, float("nan"), float("inf")):
        expect_contract_detail(
            lambda number=number: canonical_json_bytes({"n": number}),
            "float encoder rejection",
            "float rejected",
        )

    repeated_value = {"b": [{"x": "é"}, 1], "a": {"n": -7, "s": "text"}}
    first = canonical_json_bytes(repeated_value)
    second = canonical_json_bytes(repeated_value)
    check(first == second, "repeat encoding stable")
    check(canonical_digest(repeated_value) == hashlib.sha256(first).hexdigest(), "canonical digest stable")
    changed = {"b": [{"x": "é"}, 1], "a": {"n": -7, "s": "texu"}}
    check(canonical_digest(changed) != canonical_digest(repeated_value), "digest sensitive to byte change")


def check_canonical_parser() -> None:
    value = {"a": "\n", "b": "é", "c": [1, None, False], "😀": {"z": 0}}
    wire = canonical_json_bytes(value)
    check(parse_canonical_json(wire) == value, "canonical parser roundtrip")
    check(parse_canonical_json(b'{"a":"\\u000a"}') == {"a": "\n"}, "canonical control escape accepted")
    check(parse_canonical_json(canonical_json_bytes({"a": "😀"})) == {"a": "😀"}, "raw UTF-8 scalar accepted")

    noncanonical = [
        b'{ "a":1}',
        b'{"a":1}\n',
        b'{"b":1,"a":2}',
        b'{"a":"\\/"}',
        b'{"a":"\\n"}',
        b'{"a":"\\u00e9"}',
        b'{"a":"\\u000A"}',
        b'{"a":-0}',
    ]
    for raw in noncanonical:
        expect_contract_detail(
            lambda raw=raw: parse_canonical_json(raw),
            "noncanonical whitespace order escapes and negative zero rejection",
            "non-canonical JSON bytes",
        )

    for raw in (b'{"a":1,"a":2}', b'{"a":{"b":1,"b":2}}'):
        expect_contract_detail(
            lambda raw=raw: parse_canonical_json(raw),
            "duplicate key rejection",
            "duplicate object key",
        )
    for raw in (b'{"n":1.0}', b'{"n":1e0}', b'{"n":-1E+2}'):
        expect_contract_detail(
            lambda raw=raw: parse_canonical_json(raw),
            "float and exponent number rejection",
            "float or exponent number rejected",
        )
    unsafe_positive = b'{"n":' + str(SAFE_INTEGER_MAX + 1).encode("ascii") + b'}'
    unsafe_negative = b'{"n":' + str(-(SAFE_INTEGER_MAX + 1)).encode("ascii") + b'}'
    for raw in (unsafe_positive, unsafe_negative):
        expect_contract_detail(
            lambda raw=raw: parse_canonical_json(raw),
            "unsafe integer parser rejection",
            "unsafe integer rejected",
        )

    huge_integer = b'{"n":' + b"9" * 5000 + b'}'
    expect_contract_detail(
        lambda: parse_canonical_json(huge_integer),
        "oversized integer literal rejection stays contractual",
        "unsafe integer rejected",
    )
    deep_wire = b"[" * 1500 + b"]" * 1500
    deep_error = expect_invalid_args(lambda: parse_canonical_json(deep_wire), "deep wire nesting rejection stays contractual")
    check(deep_error.detail in {"invalid JSON", "nesting too deep"}, "deep wire nesting rejection reason")
    deep_value: list = []
    current = deep_value
    for _ in range(1500):
        child: list = []
        current.append(child)
        current = child
    deep_encode_error = expect_invalid_args(lambda: canonical_json_bytes(deep_value), "deep Python value rejection stays contractual")
    check(deep_encode_error.detail == "nesting too deep", "deep Python value rejection reason")

    expect_contract_detail(
        lambda: canonical_json_bytes({"bad": "\ud800"}),
        "lone surrogate encoder rejection",
        "lone surrogate rejected",
    )
    expect_contract_detail(
        lambda: parse_canonical_json(b'{"a":"\\ud800"}'),
        "lone surrogate parser rejection",
        "lone surrogate rejected",
    )
    expect_contract_detail(
        lambda: parse_canonical_json(b'{"a":"\\ud83d\\ude00"}'),
        "surrogate-pair substitution rejection",
        "non-canonical JSON bytes",
    )
    expect_contract_detail(
        lambda: parse_canonical_json(b'{"a":"\xff"}'),
        "invalid UTF-8 rejection",
        "invalid UTF-8",
    )

    expect_contract_detail(
        lambda: canonical_json_bytes({1: "x"}),
        "non-string object key rejection",
        "object key is not a string",
    )
    cyclic: list = []
    cyclic.append(cyclic)
    expect_contract_detail(
        lambda: canonical_json_bytes(cyclic),
        "cyclic value rejection",
        "cyclic JSON value rejected",
    )
    for bad in (("tuple",), b"bytes"):
        expect_contract_detail(
            lambda bad=bad: canonical_json_bytes({"bad": bad}),
            "unsupported JSON value rejection",
            "unsupported JSON value",
        )
    expect_contract_detail(
        lambda: parse_canonical_json("not-bytes"),
        "non-bytes parser input rejection",
        "canonical JSON input must be bytes",
    )


def check_identity() -> None:
    request = valid_request()
    same_payload_different_order = valid_request()
    same_payload_different_order["payload"] = {"record": {}, "current_auth": {}}
    identity = derive_request_identity("principal-a", request)
    same_identity = derive_request_identity("principal-a", same_payload_different_order)
    check(identity == same_identity, "identity uses canonical payload bytes")
    changed_payload = valid_request()
    changed_payload["payload"] = {"current_auth": {}, "record": {"x": 1}}
    check(identity != derive_request_identity("principal-a", changed_payload), "identity changes with payload bytes")
    check(identity != derive_request_identity("principal-b", request), "identity includes principal")


def check_envelope_roundtrips() -> None:
    request = valid_request()
    request_wire = seam.encode_request(request)
    check(request_wire == canonical_json_bytes(request), "request encoding canonical")
    check(seam.parse_request(request_wire) == request, "request parser roundtrip")

    minimal_request = {"v": 1, "request_key": "rk-min", "method": "get", "payload": {}}
    check(seam.parse_request(seam.encode_request(minimal_request)) == minimal_request, "optional request fields may be absent")

    response = valid_response()
    response_wire = seam.encode_response(response)
    check(response_wire == canonical_json_bytes(response), "response encoding canonical")
    check(seam.parse_response(response_wire) == response, "response parser roundtrip")

    null_error_response = {"v": 1, "ok": True, "disposition": "committed", "error": None}
    check(seam.parse_response(seam.encode_response(null_error_response)) == null_error_response, "explicit null error roundtrip")
    for disposition in ("committed", "replay", "conflict", "stale", "unknown"):
        disposition_response = {"v": 1, "ok": True, "disposition": disposition, "error": None}
        wire = seam.encode_response(disposition_response)
        check(seam.parse_response(wire) == disposition_response, disposition + " response roundtrip")

    bad_method = valid_request()
    bad_method["method"] = "acquire"
    expect_contract_detail(
        lambda: seam.encode_request(bad_method),
        "encode unknown method rejection",
        "unknown method",
    )
    bad_uuid = valid_request()
    bad_uuid["obligation_id"] = "not-a-uuid"
    expect_contract_detail(
        lambda: seam.encode_request(bad_uuid),
        "encode obligation UUID rejection",
        "obligation_id is not a UUID string",
    )
    bad_disposition = valid_response()
    bad_disposition["disposition"] = "invalid"
    expect_contract_detail(
        lambda: seam.encode_response(bad_disposition),
        "encode invalid disposition rejection",
        "unknown disposition",
    )


def check_version_fail_closure() -> None:
    unknown_field = valid_request()
    unknown_field["extra"] = 1
    expect_invalid_wire_zero_writes(canonical_json_bytes(unknown_field), "unknown request field")

    higher_version = valid_request()
    higher_version["v"] = 2
    expect_invalid_wire_zero_writes(canonical_json_bytes(higher_version), "unknown higher version")

    zero_version = valid_request()
    zero_version["v"] = 0
    expect_invalid_wire_zero_writes(canonical_json_bytes(zero_version), "version other than one")

    bool_version = valid_request()
    bool_version["v"] = True
    expect_invalid_wire_zero_writes(canonical_json_bytes(bool_version), "boolean version")

    unknown_method = valid_request()
    unknown_method["method"] = "acquire"
    expect_invalid_wire_zero_writes(canonical_json_bytes(unknown_method), "unknown method")

    missing_method = valid_request()
    del missing_method["method"]
    expect_invalid_wire_zero_writes(canonical_json_bytes(missing_method), "missing method")

    bad_uuid = valid_request()
    bad_uuid["obligation_id"] = "not-a-uuid"
    expect_invalid_wire_zero_writes(canonical_json_bytes(bad_uuid), "non-UUID obligation_id")

    wrong_types = (
        ("request_key", None),
        ("method", 1),
        ("payload", []),
        ("expected_version", True),
    )
    for field, bad_value in wrong_types:
        bad_request = valid_request()
        bad_request[field] = bad_value
        expect_invalid_wire_zero_writes(canonical_json_bytes(bad_request), "wrong typed " + field)

    bad_response = valid_response()
    bad_response["extra"] = 1
    expect_invalid_args(lambda: seam.parse_response(canonical_json_bytes(bad_response)), "unknown response field")

    invalid_disposition = valid_response()
    invalid_disposition["disposition"] = "invalid"
    expect_invalid_args(lambda: seam.parse_response(canonical_json_bytes(invalid_disposition)), "invalid disposition")

    missing_response_disposition = valid_response()
    del missing_response_disposition["disposition"]
    expect_invalid_args(lambda: seam.parse_response(canonical_json_bytes(missing_response_disposition)), "missing response disposition")

    missing_response_error = valid_response()
    del missing_response_error["error"]
    expect_invalid_args(lambda: seam.parse_response(canonical_json_bytes(missing_response_error)), "missing response error")

    for bad_version in (2, True):
        bad_response_version = valid_response()
        bad_response_version["v"] = bad_version
        expect_invalid_args(lambda bad_response_version=bad_response_version: seam.parse_response(canonical_json_bytes(bad_response_version)), "response version rejection")

    missing_ok = valid_response()
    del missing_ok["ok"]
    expect_invalid_args(lambda: seam.parse_response(canonical_json_bytes(missing_ok)), "missing response ok")

    wrong_response_types = (
        ("ok", 1),
        ("obligation", None),
        ("receipt", []),
    )
    for field, bad_value in wrong_response_types:
        bad_response_type = valid_response()
        bad_response_type[field] = bad_value
        expect_invalid_args(lambda bad_response_type=bad_response_type: seam.parse_response(canonical_json_bytes(bad_response_type)), "wrong typed response " + field)

    for bad_error in ({"code": "invalid_args"}, {"code": "invalid_args", "retryable": "false"}, {"code": "invalid_args", "retryable": False, "extra": 1}):
        bad_error_response = valid_response()
        bad_error_response["error"] = bad_error
        expect_invalid_args(lambda bad_error_response=bad_error_response: seam.parse_response(canonical_json_bytes(bad_error_response)), "malformed error object")


def check_version_compatibility_semantics() -> None:
    expected = {
        "seam_version": 1,
        "v25_core_digest": "1" * 64,
        "cordis_schema_versions": [1, 2, 3, 4, 5, 6],
    }
    actual = {
        "seam_version": 1,
        "v25_core_digest": "1" * 64,
        "cordis_schema_versions": [1, 2, 3, 4, 5, 6],
    }
    check(seam.validate_version_compatibility(actual, expected) is actual, "exact compatibility triple accepted")
    for label, edit, detail in (
        ("seam version mismatch", lambda value: value.__setitem__("seam_version", 2), "unsupported seam version"),
        ("core digest mismatch", lambda value: value.__setitem__("v25_core_digest", "2" * 64), "v25 core digest mismatch"),
        ("schema mismatch", lambda value: value.__setitem__("cordis_schema_versions", [1, 2, 3, 4, 5]), "cordis schema mismatch"),
    ):
        mutated = dict(actual)
        edit(mutated)
        expect_contract_detail(
            lambda mutated=mutated: seam.validate_version_compatibility(mutated, expected),
            label,
            detail,
        )
    for malformed in (
        {"seam_version": 1, "v25_core_digest": "1" * 64},
        {"seam_version": 1, "v25_core_digest": "1" * 64, "cordis_schema_versions": [1, 1]},
        {"seam_version": 1, "v25_core_digest": "1" * 63, "cordis_schema_versions": [1]},
    ):
        expect_invalid_args(lambda malformed=malformed: seam.validate_version_compatibility(malformed, expected), "malformed compatibility triple")

    check(seam.validate_envelope_version_bump(1, 1, "none") is True, "unchanged envelope surface may retain version")
    for change in ("additive_optional_field", "closed_surface"):
        expect_contract_detail(
            lambda change=change: seam.validate_envelope_version_bump(1, 1, change),
            change + " without bump rejection",
            "envelope surface change requires version bump",
        )
        check(seam.validate_envelope_version_bump(1, 2, change) is True, change + " requires and allows a declared bump")
    expect_contract_detail(
        lambda: seam.validate_envelope_version_bump(2, 1, "none"),
        "envelope version regression rejection",
        "envelope version regression",
    )
    bumped = valid_request()
    bumped["v"] = 2
    expect_invalid_wire_zero_writes(canonical_json_bytes(bumped), "declared v2 surface remains closed to v1 parser")


def check_fixture_port_slices() -> None:
    port = seam.FixtureSeamPort()
    create_request = {
        "v": 1,
        "request_key": "fixture-create-1",
        "method": "create",
        "payload": {"seed": 1},
    }
    first = port.submit_write("principal-a", create_request)
    check(first["disposition"] == "committed", "fixture initial write committed")
    check(first["error"] is None, "fixture initial write error null")
    check(port.write_tally == seam.FixtureWriteTally(receipt_writes=1, state_migrations=1), "fixture initial typed write tally")
    check(port.generation == 1, "fixture initial generation")

    before_replay = port.write_tally
    snapshot_before_replay = port.state_snapshot()
    replay = port.submit_write("principal-a", create_request)
    replay_delta = port.write_tally.delta_since(before_replay)
    check(replay["disposition"] == "replay", "fixture replay disposition")
    check(replay["receipt"] == first["receipt"], "fixture replay returns original receipt")
    check(replay_delta == seam.FixtureWriteTally(), "fixture replay zero typed writes")
    check(port.state_snapshot() == snapshot_before_replay, "fixture replay state snapshot unchanged")
    check(port.retry_count == 0, "fixture replay retry_count zero")
    check(port.external_io_count == 0, "fixture replay external_io_count zero")

    cross_method_replay_request = {
        "v": 1,
        "request_key": "fixture-create-1",
        "method": "mark_executing",
        "expected_version": port.generation,
        "payload": {"seed": 1},
    }
    before_cross_method_replay = port.write_tally
    snapshot_before_cross_method_replay = port.state_snapshot()
    cross_method_replay = port.submit_write("principal-a", cross_method_replay_request)
    cross_method_replay_delta = port.write_tally.delta_since(before_cross_method_replay)
    check(cross_method_replay["disposition"] == "replay", "fixture cross-method replay disposition")
    check(cross_method_replay["receipt"] == first["receipt"], "fixture cross-method replay returns original receipt")
    check(cross_method_replay["receipt"].get("method") == "create", "fixture cross-method replay keeps original receipt method")
    check(cross_method_replay_delta == seam.FixtureWriteTally(), "fixture cross-method replay zero typed writes")
    check(port.state_snapshot() == snapshot_before_cross_method_replay, "fixture cross-method replay state snapshot unchanged")
    check(port.retry_count == 0, "fixture cross-method replay retry_count zero")
    check(port.external_io_count == 0, "fixture cross-method replay external_io_count zero")

    changed_payload = {
        "v": 1,
        "request_key": "fixture-create-1",
        "method": "create",
        "payload": {"seed": 2},
    }
    before_conflict = port.write_tally
    snapshot_before_conflict = port.state_snapshot()
    conflict = port.submit_write("principal-a", changed_payload)
    conflict_delta = port.write_tally.delta_since(before_conflict)
    check(conflict["disposition"] == "conflict", "fixture conflict disposition")
    check(conflict["error"] is None, "fixture conflict error code stays null")
    check(conflict_delta == seam.FixtureWriteTally(), "fixture conflict zero typed writes")
    check(port.state_snapshot() == snapshot_before_conflict, "fixture conflict state snapshot unchanged")
    check(port.receipt_for("principal-a", "fixture-create-1") == first["receipt"], "fixture conflict preserves original receipt")
    check(port.retry_count == 0 and port.external_io_count == 0, "fixture conflict retry/external IO zero")

    cas_commit_request = {
        "v": 1,
        "request_key": "fixture-cas-commit",
        "method": "mark_executing",
        "expected_version": port.generation,
        "payload": {"transition": "fixture-only"},
    }
    cas_commit = port.submit_write("principal-a", cas_commit_request)
    check(cas_commit["disposition"] == "committed", "fixture current-generation CAS committed")
    check(port.generation == 2, "fixture CAS generation advanced")

    stale_request = {
        "v": 1,
        "request_key": "fixture-cas-stale",
        "method": "mark_executing",
        "expected_version": port.generation - 1,
        "payload": {"transition": "fixture-only"},
    }
    before_stale = port.write_tally
    snapshot_before_stale = port.state_snapshot()
    stale = port.submit_write("principal-a", stale_request)
    stale_delta = port.write_tally.delta_since(before_stale)
    check(stale["disposition"] == "stale", "fixture stale disposition")
    check(stale["error"] is not None and stale["error"].get("code") == "stale_generation", "fixture stale_generation error")
    check(stale_delta == seam.FixtureWriteTally(), "fixture stale zero typed writes")
    check(port.state_snapshot() == snapshot_before_stale, "fixture stale state snapshot unchanged")
    check(port.generation == 2, "fixture stale generation unchanged")
    check(port.retry_count == 0 and port.external_io_count == 0, "fixture stale retry/external IO zero")
    check(isinstance(stale_delta, seam.FixtureWriteTally), "fixture write delta typed")

    cross_port = seam.FixtureSeamPort()
    cross_replay_seed = {
        "v": 1,
        "request_key": "fixture-cross-replay",
        "method": "create",
        "payload": {"seed": 1},
    }
    cross_first = cross_port.submit_write("principal-a", cross_replay_seed)
    cross_same_payload = cross_port.submit_write("principal-b", cross_replay_seed)
    check(cross_first["disposition"] == "committed", "cross-principal initial write committed")
    check(cross_same_payload["disposition"] == "committed", "same key/payload under different principal is not replay")
    check(cross_same_payload["receipt"] != cross_first["receipt"], "cross-principal receipts are distinct")
    check(cross_same_payload["receipt"].get("principal") == "principal-b", "cross-principal receipt principal exact")

    cross_conflict_seed = {
        "v": 1,
        "request_key": "fixture-cross-conflict",
        "method": "create",
        "payload": {"seed": 1},
    }
    cross_port.submit_write("principal-a", cross_conflict_seed)
    cross_changed = dict(cross_conflict_seed)
    cross_changed["payload"] = {"seed": 2}
    cross_changed_response = cross_port.submit_write("principal-b", cross_changed)
    check(cross_changed_response["disposition"] == "committed", "different principal with changed payload is not principal-a conflict")
    check(cross_changed_response["receipt"].get("principal") == "principal-b", "different-principal write receipt principal exact")


def check_no_io_imports() -> None:
    forbidden = {"psycopg", "psycopg2", "pgembed", "duckdb", "sqlite3", "socket", "urllib", "requests", "subprocess"}
    for relative in (
        "v29/__init__.py",
        "v29/contracts/__init__.py",
        "v29/contracts/errors.py",
        "v29/contracts/envelope.py",
        "v29/contracts/identity.py",
        "v29/exec/__init__.py",
        "v29/exec/seam.py",
        "v29/exec/obligation.py",
    ):
        tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        check(not (imported & forbidden), relative + " no database/network/process imports")


def run_checks() -> None:
    check_closed_sets()
    check_canonical_encoder()
    check_canonical_parser()
    check_identity()
    check_envelope_roundtrips()
    check_version_fail_closure()
    check_version_compatibility_semantics()
    check_fixture_port_slices()
    check_no_io_imports()


def main() -> int:
    run_checks()
    print(f"[passed] v29 seam checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
