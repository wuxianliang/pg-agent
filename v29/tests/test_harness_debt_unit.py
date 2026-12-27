#!/usr/bin/env python3
"""V29 G5H H4-00 unit tests for the cleanup debt port.

Pure Python/stdlib only: no database, no network, no provider.  Covers request
construction, canonical encoding, deterministic evidence digests, response
parsing, refusal reasons, port error mapping and the DebtPort protocol shape.
"""
from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.runtime import harness_debt as hd  # noqa: E402
from v29.runtime import harness_teardown as ht  # noqa: E402

CASES = 0
DIGEST = "a" * 64
UUID_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
UUID_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
UUID_C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
DEBT_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _expect_error(label: str, token: str, fn) -> hd.HarnessDebtError:
    try:
        fn()
    except hd.HarnessDebtError as exc:
        check(token in exc.reason, f"{label}: expected {token}, got {exc.reason}: {exc}")
        return exc
    else:
        raise AssertionError(label + " was accepted")


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _item(**overrides) -> dict:
    item = {
        "episode_id": UUID_A,
        "fiber_id": UUID_B,
        "effect_id": None,
        "contribution_id": None,
        "contribution_seq": None,
    }
    item.update(overrides)
    return item


def _response(**overrides) -> dict:
    response = {
        "v": 1,
        "disposition": "created",
        "debt_id": DEBT_ID,
        "reason": None,
    }
    response.update(overrides)
    return response


def _teardown_item():
    return ht.TeardownItem(
        pin_id=UUID_C,
        contribution_id=UUID_C,
        fiber_id=UUID_B,
        episode_id=UUID_A,
        episode_epoch=2,
        contract_digest=DIGEST,
        descriptor_digest=DIGEST,
        seq=4,
        key="slot:model:stack",
        origin_effect_id=UUID_C,
        event_binding=None,
    )


def check_static() -> None:
    check(hd.REQUEST_VERSION == 1, "request version is 1")
    check(hd.SQL_FUNCTION == "v29_cordis.harness_record_cleanup_debt", "SQL function constant")
    check(hd.SQL_FUNCTION_SIGNATURE == "v29_cordis.harness_record_cleanup_debt(bytea)", "SQL signature")
    check(hd.SQL_SELECT == "SELECT v29_cordis.harness_record_cleanup_debt(%s::bytea)", "SQL literal select")
    check(hd.SQL_REASON_CODES == frozenset({"teardown_failed", "cleanup_unknown"}), "SQL reason code set")
    check(hd.REASON_ALIASES["apply_failed"] == "teardown_failed", "apply_failed alias")
    check(hd.REASON_ALIASES["postcondition_failed"] == "teardown_failed", "postcondition_failed alias")
    check(hd.REASON_ALIASES["cleanup_unknown"] == "cleanup_unknown", "cleanup_unknown alias")
    check(len(hd.REQUEST_KEYS) == 8, "request key count")
    check(hd.RESPONSE_KEYS == frozenset({"v", "disposition", "debt_id", "reason"}), "response keys")
    check(hd.RESPONSE_DISPOSITIONS == frozenset({"created", "existing", "refused"}), "response dispositions")
    check("invalid_request" in hd.REFUSAL_REASONS, "invalid_request refusal reason")
    check("episode_not_found" in hd.REFUSAL_REASONS, "episode_not_found refusal reason")
    check("fiber_mismatch" in hd.REFUSAL_REASONS, "fiber_mismatch refusal reason")
    check("episode_not_closing" in hd.REFUSAL_REASONS, "episode_not_closing refusal reason")
    check("contribution_not_found" in hd.REFUSAL_REASONS, "contribution_not_found refusal reason")
    check("contribution_mismatch" in hd.REFUSAL_REASONS, "contribution_mismatch refusal reason")
    check("effect_not_found" in hd.REFUSAL_REASONS, "effect_not_found refusal reason")
    check("effect_mismatch" in hd.REFUSAL_REASONS, "effect_mismatch refusal reason")
    check("run_mismatch" in hd.REFUSAL_REASONS, "run_mismatch refusal reason")
    check("debt_conflict" in hd.REFUSAL_REASONS, "debt_conflict refusal reason")


def check_request_mapping() -> None:
    raw = hd.build_cleanup_debt_request(_item(), "teardown_failed")
    payload = json.loads(raw.decode("utf-8"))
    check(isinstance(raw, bytes), "request is bytes")
    check(raw == _canonical(payload), "request is canonical JSON")
    check(set(payload) == hd.REQUEST_KEYS, "request keys are closed")
    check(payload["v"] == 1, "request v is 1")
    check(payload["episode_id"] == UUID_A, "episode_id mapped")
    check(payload["fiber_id"] == UUID_B, "fiber_id mapped")
    check(payload["effect_id"] is None, "null effect_id preserved")
    check(payload["contribution_id"] is None, "null contribution_id preserved")
    check(payload["contribution_seq"] is None, "null contribution_seq preserved")
    check(payload["reason_code"] == "teardown_failed", "reason_code mapped")
    check(isinstance(payload["evidence_digest"], str) and len(payload["evidence_digest"]) == 64, "evidence digest is 64 hex")
    check(payload["evidence_digest"] == hd.cleanup_debt_evidence_digest(_item(), "teardown_failed"), "evidence digest deterministic")
    check(hd.build_cleanup_debt_request(_item(), "teardown_failed") == raw, "same item gives same request")

    # TeardownItem dataclass mapping.
    item = _teardown_item()
    raw_item = hd.build_cleanup_debt_request(item, "postcondition_failed")
    mapped = json.loads(raw_item.decode("utf-8"))
    check(mapped["episode_id"] == UUID_A, "TeardownItem episode mapped")
    check(mapped["fiber_id"] == UUID_B, "TeardownItem fiber mapped")
    check(mapped["effect_id"] == UUID_C, "TeardownItem origin_effect_id mapped to effect_id")
    check(mapped["contribution_id"] == UUID_C, "TeardownItem contribution_id mapped")
    check(mapped["contribution_seq"] == 4, "TeardownItem seq mapped to contribution_seq")
    check(mapped["reason_code"] == "teardown_failed", "TeardownItem alias mapped")
    check(
        mapped["evidence_digest"] == hd.cleanup_debt_evidence_digest(item, "postcondition_failed"),
        "TeardownItem evidence digest deterministic",
    )
    check(isinstance(hd.cleanup_debt_evidence_digest(item, "postcondition_failed"), str), "TeardownItem digest is text")

    # Explicit evidence digest is used verbatim.
    explicit = hd.build_cleanup_debt_request(_item(evidence_digest=DIGEST), "cleanup_unknown")
    explicit_payload = json.loads(explicit.decode("utf-8"))
    check(explicit_payload["evidence_digest"] == DIGEST, "explicit evidence digest used")
    check(explicit_payload["reason_code"] == "cleanup_unknown", "cleanup_unknown reason mapped")

    # Event binding fallback for effect id.
    binding_item = _item(
        origin_effect_id=None,
        event_binding={"effect_id": UUID_C},
    )
    binding_payload = json.loads(hd.build_cleanup_debt_request(binding_item, "teardown_failed").decode())
    check(binding_payload["effect_id"] == UUID_C, "event_binding effect_id fallback")
    binding_obj = _item(event_binding=type("B", (), {"effect_id": UUID_C})())
    binding_obj_payload = json.loads(hd.build_cleanup_debt_request(binding_obj, "teardown_failed").decode())
    check(binding_obj_payload["effect_id"] == UUID_C, "binding object effect_id fallback")

    # Mapping with effect_id and contribution fields.
    full = _item(
        effect_id=UUID_C,
        contribution_id=UUID_C,
        contribution_seq=7,
        pin_id=UUID_C,
        episode_epoch=1,
        contract_digest=DIGEST,
        descriptor_digest=DIGEST,
        key="k",
    )
    full_payload = json.loads(hd.build_cleanup_debt_request(full, "teardown_failed").decode())
    check(full_payload["effect_id"] == UUID_C, "effect_id mapped from mapping")
    check(full_payload["contribution_id"] == UUID_C, "contribution_id mapped from mapping")
    check(full_payload["contribution_seq"] == 7, "contribution_seq mapped from mapping")
    check(
        hd.cleanup_debt_evidence_digest(full, "teardown_failed")
        != hd.cleanup_debt_evidence_digest(_item(effect_id=UUID_C, contribution_id=UUID_C, contribution_seq=7), "teardown_failed"),
        "evidence digest includes pin evidence fields",
    )

    # Reason alias equivalence.
    check(
        hd.build_cleanup_debt_request(_item(), "apply_failed")
        == hd.build_cleanup_debt_request(_item(), "teardown_failed"),
        "apply_failed and teardown_failed produce the same request",
    )
    check(
        hd.build_cleanup_debt_request(_item(), "postcondition_failed")
        == hd.build_cleanup_debt_request(_item(), "teardown_failed"),
        "postcondition_failed and teardown_failed produce the same request",
    )

    # Deterministic differences.
    base = hd.build_cleanup_debt_request(_item(), "teardown_failed")
    variants = [
        hd.build_cleanup_debt_request(_item(episode_id=UUID_B), "teardown_failed"),
        hd.build_cleanup_debt_request(_item(fiber_id=UUID_A), "teardown_failed"),
        hd.build_cleanup_debt_request(_item(effect_id=UUID_C), "teardown_failed"),
        hd.build_cleanup_debt_request(_item(contribution_id=UUID_C), "teardown_failed"),
        hd.build_cleanup_debt_request(_item(contribution_seq=1), "teardown_failed"),
        hd.build_cleanup_debt_request(_item(), "cleanup_unknown"),
    ]
    check(all(variant != base for variant in variants), "each key field changes the request")
    check(len(set(variants)) == len(variants), "distinct key fields give distinct requests")
    check(
        hd.build_cleanup_debt_request(_item(contribution_id=""), "teardown_failed")
        == hd.build_cleanup_debt_request(_item(), "teardown_failed"),
        "empty contribution_id normalizes to null",
    )


def check_request_errors() -> None:
    for label, item, reason in (
        ("None item", None, "teardown_failed"),
        ("missing episode", {"fiber_id": UUID_B}, "teardown_failed"),
        ("missing fiber", {"episode_id": UUID_A}, "teardown_failed"),
        ("uppercase episode", _item(episode_id=UUID_A.upper()), "teardown_failed"),
        ("bad episode", _item(episode_id="bad"), "teardown_failed"),
        ("bad fiber", _item(fiber_id="bad"), "teardown_failed"),
        ("bad effect", _item(effect_id="bad"), "teardown_failed"),
        ("bad contribution", _item(contribution_id="bad"), "teardown_failed"),
        ("bad origin effect", _item(origin_effect_id="bad"), "teardown_failed"),
        ("negative seq", _item(contribution_seq=-1), "teardown_failed"),
        ("overflow seq", _item(contribution_seq=2_147_483_648), "teardown_failed"),
        ("string seq", _item(contribution_seq="3"), "teardown_failed"),
        ("bool seq", _item(contribution_seq=True), "teardown_failed"),
        ("float seq", _item(contribution_seq=3.0), "teardown_failed"),
        ("bad explicit evidence", _item(evidence_digest="bad"), "teardown_failed"),
        ("uppercase explicit evidence", _item(evidence_digest=DIGEST.upper()), "teardown_failed"),
        ("other reason", _item(), "other"),
        ("empty reason", _item(), ""),
        ("None reason", _item(), None),
        ("number reason", _item(), 1),
        ("bytes reason", _item(), b"teardown_failed"),
    ):
        _expect_error(label, "invalid_item" if label != "other reason" and "reason" not in label else "invalid_reason", lambda item=item, reason=reason: hd.build_cleanup_debt_request(item, reason))

    _expect_error("cleanup evidence invalid item", "invalid_item", lambda: hd.cleanup_debt_evidence_digest(None, "teardown_failed"))
    _expect_error("cleanup evidence bad reason", "invalid_reason", lambda: hd.cleanup_debt_evidence_digest(_item(), "bad"))


def check_response_parsing() -> None:
    created = _response()
    parsed = hd.parse_cleanup_debt_response(_canonical(created))
    check(parsed == created, "created response parsed")
    check(hd.parse_cleanup_debt_response(created) == created, "mapping response parsed")
    check(hd.parse_cleanup_debt_response(_canonical(created).decode("utf-8")) == created, "text response parsed")
    existing = _response(disposition="existing")
    check(hd.parse_cleanup_debt_response(_canonical(existing)) == existing, "existing response parsed")
    for reason in sorted(hd.REFUSAL_REASONS):
        refused = _response(disposition="refused", debt_id=None, reason=reason)
        check(hd.parse_cleanup_debt_response(_canonical(refused)) == refused, f"refused {reason} parsed")

    for label, raw in (
        ("None response", None),
        ("integer response", 1),
        ("list response", []),
        ("malformed bytes", b"{"),
        ("non-canonical bytes", _canonical(created).replace(b",", b", ", 1)),
        ("non-object response", b"[]"),
    ):
        _expect_error(label, "invalid_response", lambda raw=raw: hd.parse_cleanup_debt_response(raw))

    bad_responses = [
        ("missing key", {"v": 1, "disposition": "created", "debt_id": DEBT_ID}),
        ("extra key", {**_response(), "run_id": UUID_C}),
        ("wrong version", _response(v=2)),
        ("string version", _response(v="1")),
        ("unknown disposition", _response(disposition="replay")),
        ("missing disposition", {"v": 1, "debt_id": DEBT_ID, "reason": None}),
        ("created null debt", _response(debt_id=None)),
        ("created uppercase debt", _response(debt_id=DEBT_ID.upper())),
        ("created bad debt", _response(debt_id="bad")),
        ("created reason", _response(reason="episode_not_found")),
        ("existing null debt", _response(disposition="existing", debt_id=None)),
        ("refused debt id", _response(disposition="refused", debt_id=DEBT_ID, reason="invalid_request")),
        ("refused null reason", _response(disposition="refused", debt_id=None, reason=None)),
        ("refused unknown reason", _response(disposition="refused", debt_id=None, reason="other")),
        ("refused numeric reason", _response(disposition="refused", debt_id=None, reason=1)),
        ("reason wrong type", _response(reason=1)),
        ("debt id wrong type", _response(debt_id=1)),
    ]
    for label, response in bad_responses:
        _expect_error(label, "invalid_response", lambda response=response: hd.parse_cleanup_debt_response(_canonical(response)))


def check_port() -> None:
    calls = []

    def execute(request):
        calls.append(request)
        return _canonical(_response())

    port = hd.CleanupDebtPort(execute)
    check(isinstance(port, ht.DebtPort), "CleanupDebtPort satisfies the DebtPort protocol")
    check(port.record(_item(), "teardown_failed") == DEBT_ID, "created response returns debt_id")
    check(len(calls) == 1, "execute called once")
    check(calls[0] == hd.build_cleanup_debt_request(_item(), "teardown_failed"), "execute receives canonical request")
    check(port.record(_item(), "apply_failed") == DEBT_ID, "alias accepted by port")

    existing_calls = []

    def execute_existing(request):
        existing_calls.append(request)
        return _canonical(_response(disposition="existing"))

    existing_port = hd.CleanupDebtPort(execute_existing)
    check(existing_port.record(_item(), "cleanup_unknown") == DEBT_ID, "existing response returns debt_id")
    check(len(existing_calls) == 1, "existing execute called once")

    refused_port = hd.CleanupDebtPort(lambda request: _canonical(_response(disposition="refused", debt_id=None, reason="episode_not_found")))
    exc = _expect_error("refused port", "episode_not_found", lambda: refused_port.record(_item(), "teardown_failed"))
    check(exc.reason == "episode_not_found", "refused error reason")
    check("episode_not_found" in str(exc), "refused error text")

    _expect_error("invalid port", "invalid_port", lambda: hd.CleanupDebtPort(None))
    _expect_error("invalid port int", "invalid_port", lambda: hd.CleanupDebtPort(1))

    def boom(request):
        raise RuntimeError("db down")

    boom_port = hd.CleanupDebtPort(boom)
    boom_exc = _expect_error("execute failure", "execute_failed", lambda: boom_port.record(_item(), "teardown_failed"))
    check(boom_exc.reason == "execute_failed", "execute failure reason")
    check("RuntimeError" in str(boom_exc), "execute failure detail")

    bad_port = hd.CleanupDebtPort(lambda request: b"not-json")
    _expect_error("bad response", "invalid_response", lambda: bad_port.record(_item(), "teardown_failed"))

    bad_uuid_port = hd.CleanupDebtPort(lambda request: _canonical(_response(debt_id="not-a-uuid")))
    _expect_error("bad debt id response", "invalid_response", lambda: bad_uuid_port.record(_item(), "teardown_failed"))

    not_called = []

    def should_not_run(request):
        not_called.append(request)
        return _canonical(_response())

    guard_port = hd.CleanupDebtPort(should_not_run)
    _expect_error("invalid reason before execute", "invalid_reason", lambda: guard_port.record(_item(), "other"))
    _expect_error("invalid item before execute", "invalid_item", lambda: guard_port.record({"episode_id": UUID_A}, "teardown_failed"))
    check(not_called == [], "port validates before executing")

    err = hd.HarnessDebtError("invalid_item", "detail")
    check(err.reason == "invalid_item", "error reason attribute")
    check(err.detail == "detail", "error detail attribute")
    check(str(err) == "invalid_item: detail", "error string includes detail")
    check(str(hd.HarnessDebtError("invalid_item")) == "invalid_item", "error string without detail")


def main() -> int:
    check_static()
    check_request_mapping()
    check_request_errors()
    check_response_parsing()
    check_port()
    print(f"[passed] v29 g5h cleanup debt unit; cases={CASES}; live=false")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h cleanup debt unit; cases={CASES}; error={exc}", file=sys.stderr)
        raise
