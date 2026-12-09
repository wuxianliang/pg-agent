#!/usr/bin/env python3
"""Standalone V28 M1 closed-contract gate; no database or network I/O."""
from __future__ import annotations

import base64
import copy
import dataclasses
import hashlib
import json
import operator
import socket
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v28.contracts as c  # noqa: E402
import v28.domain.state_machine as sm  # noqa: E402

CASES = 0
U1 = "00000000-0000-0000-0000-000000000001"
U2 = "00000000-0000-0000-0000-000000000002"
U3 = "00000000-0000-0000-0000-000000000003"
H1 = hashlib.sha256(b"one").hexdigest()
H2 = hashlib.sha256(b"two").hexdigest()
COMMIT = "a" * 40
NOW = "2026-12-09T00:00:00.000000Z"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def raises(exc, fn) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def path_spec(path: str = "src/a", kind: str = "prefix", repo: str = U1):
    return c.PathSpec.from_mapping({"repo_id": repo, "path": path, "path_kind": kind})


def gate_input() -> c.GateInput:
    return c.GateInput.from_mapping({
        "card_id": U1, "card_revision": 1, "spec_revision_id": U2,
        "spec_content_hash": H1, "repo_id": U3, "base_commit": COMMIT,
        "head_commit": "b" * 40, "acceptance_commands_digest": H2,
        "evidence": [
            {"evidence_id": U2, "artifact_hash": H2},
            {"evidence_id": U1, "artifact_hash": H1},
        ],
        "gate_definition_id": U3, "gate_version": 1, "predicate_digest": H1,
    })


def minimal_write(verb: str) -> c.ClosedDTO:
    if verb == "epic_pause":
        return c.EpicPauseRequest.from_mapping({
            "request_key": "rk", "epic_id": U1,
            "expected_epic_revision": 1, "reason": "pause",
        })
    if verb == "card_ready":
        return c.CardReadyRequest.from_mapping({
            "request_key": "rk", "card_id": U1, "expected_card_revision": 1,
        })
    if verb == "card_claim":
        return c.CardClaimRequest.from_mapping({
            "request_key": "rk", "card_id": U1, "expected_card_revision": 1,
            "claim_id": U2, "owner_agent": "agent-a", "lease_ms": None,
        })
    if verb == "dispatch_submit":
        return c.DispatchSubmitRequest.from_mapping({
            "request_key": "rk", "dispatch_id": U1,
            "expected_dispatch_owner_fence": 1,
        })
    raise AssertionError(verb)


def run_checks() -> None:
    # Closed enums reject values and cannot gain members through mutation.
    expected = {
        c.CardState: {"proposed", "ready", "claimed", "in_progress", "review", "done", "blocked", "deferred", "dropped", "moved"},
        c.ClaimState: {"active", "quiescing", "released", "expired", "revoked"},
        c.GateStatus: {"pending", "passed", "failed", "waived", "stale"},
        c.IntentState: {"created", "submitting", "submitted", "observed", "closed", "unknown", "cancelled"},
        c.QuotaState: {"held", "spent", "released", "expired"},
        c.EvidenceKind: {"command", "test", "review", "git_merge", "snapshot", "dispatch", "quiescence"},
        c.Disposition: {"committed", "replay", "conflict", "stale", "invalid", "rejected", "unknown"},
    }
    for enum_type, values in expected.items():
        check({item.value for item in enum_type} == values, enum_type.__name__ + " exact set")
        check(raises(ValueError, lambda enum_type=enum_type: enum_type("open-ended")), enum_type.__name__ + " closed")
        check(not hasattr(enum_type, "EXTRA"), enum_type.__name__ + " member set closed")
    check(c.CardState.READY == "ready", "string enum wire value")

    # UUID, principal, scalar and time validators.
    check(c.check_uuid(U1) == U1, "canonical UUID")
    for bad in ("ABCDEFAB-0000-0000-0000-000000000001", U1.replace("-", ""), "not-a-uuid", 1, None):
        check(raises(ValueError, lambda bad=bad: c.check_uuid(bad)), "invalid UUID rejected")
    check(c.check_principal(U1) == U1, "application principal")
    check(raises(ValueError, lambda: c.check_principal(c.INTERNAL_PRINCIPAL)), "reserved principal public rejection")
    check(c.check_principal(c.INTERNAL_PRINCIPAL, public=False) == c.INTERNAL_PRINCIPAL, "internal receipt principal")
    for bad in (True, False, 1.0, "1", -1, 2**63):
        check(raises(ValueError, lambda bad=bad: c.check_int(bad)), "integer strictness")
    check(c.check_positive(1) == 1, "positive")
    check(c.check_signed_int32(-(2**31)) == -(2**31), "signed int32 minimum")
    check(raises(ValueError, lambda: c.check_signed_int32(2**31)), "signed int32 maximum")
    check(c.check_time(NOW) == NOW, "canonical time")
    for bad in ("2026-12-09T00:00:00Z", "2026-12-09T00:00:00.000000+00:00", "2026-02-30T00:00:00.000000Z"):
        check(raises(ValueError, lambda bad=bad: c.check_time(bad)), "invalid time")
    check(c.check_lease(None) == 2_700_000, "default lease")
    for bad in (0, 86_400_001, True):
        check(raises(ValueError, lambda bad=bad: c.check_lease(bad)), "lease range")

    # Strict Base64 and content digest rules.
    check(c.check_bytes("") == "", "empty bytes canonical")
    check(c.check_bytes("AP8=") == "AP8=", "binary bytes canonical")
    check(c.decode_bytes("AP8=") == b"\x00\xff", "binary bytes decode")
    for bad in ("AP9=", "AP8", " AP8=", "AP8=\n", "====ap8="):
        check(raises(ValueError, lambda bad=bad: c.check_bytes(bad)), "noncanonical base64 rejected")
    check(c.sha256_bytes(b"") == hashlib.sha256(b"").hexdigest(), "content digest")

    # Strict JSON parsing rejects duplicate/empty keys, NUL, nonfinite and bad UTF-8.
    for raw in (b'{"a":1,"a":2}', b'{"":1}', b'{"a":"\x00"}', b'{"a":NaN}', b'{"a":Infinity}', b'"\xff"'):
        check(raises(ValueError, lambda raw=raw: c.decode_canonical_json(raw)), "strict JSON negative vector")
    parsed = c.decode_canonical_json(b'{"z":[1,null,true],"a":"\xc3\xa9"}')
    check(c.canonical_json_bytes(parsed) == b'{"a":"\xc3\xa9","z":[1,null,true]}', "strict parser canonical output")
    for bad in ({"a": float("nan")}, {"a": float("inf")}, {"a": "\x00"}, {"": 1}):
        check(raises(ValueError, lambda bad=bad: c.freeze_json(bad)), "freeze JSON negative vector")
    check(raises(ValueError, lambda: c.canonical_json_bytes({"a": "\x00"})), "canonical bytes reject NUL")

    # Independent canonical golden (not produced by the implementation helper).
    value = {"z": [None, True, "é"], "a": {"b": 2}}
    expected_bytes = '{"a":{"b":2},"z":[null,true,"é"]}'.encode("utf-8")
    check(c.canonical_json_bytes(value) == expected_bytes, "canonical golden bytes")
    check(c.canonical_digest(value) == hashlib.sha256(expected_bytes).hexdigest(), "canonical golden digest")
    check(c.canonical_json_bytes({"é": 1}) != c.canonical_json_bytes({"e\u0301": 1}), "no Unicode normalization")
    frozen = c.check_json_object({"nested": {"items": [1, 2]}})
    check(isinstance(frozen, c.FrozenMap), "opaque object frozen")
    check(raises(TypeError, lambda: operator.setitem(frozen, "x", 1)), "mapping immutable")
    check(raises(TypeError, lambda: operator.setitem(frozen["nested"], "x", 1)), "nested mapping immutable")
    check(raises(TypeError, lambda: operator.setitem(frozen["nested"]["items"], 0, 9)), "nested list immutable")
    thawed = c.thaw_json(frozen)
    thawed["nested"]["items"].append(3)
    check(frozen["nested"]["items"] == (1, 2), "thaw mutation isolated")

    # Path normalization, segment conflicts, duplicate and glob rejection.
    check(path_spec("src//./a/").path == "src/a", "path normalization")
    check(c.paths_conflict(path_spec("src/a"), path_spec("src/a/b", "exact")), "prefix descendant conflict")
    check(not c.paths_conflict(path_spec("src/a"), path_spec("src/ab", "exact")), "segment boundary disjoint")
    check(c.paths_conflict(path_spec("src/a", "exact"), path_spec("src/a", "exact")), "exact equality conflict")
    check(not c.paths_conflict(path_spec("src/a", repo=U1), path_spec("src/a", repo=U2)), "cross repo disjoint")
    for bad in ("/src/a", "", ".", "src/../a", "src\\a", "src/*", "src/?", "src/[a]"):
        check(raises(ValueError, lambda bad=bad: path_spec(bad)), "invalid path rejected")

    # Every public DTO is closed, deeply frozen and has the correct request-key surface.
    check(set(c.PUBLIC_REQUEST_TYPES) == set(c.PUBLIC_VERBS), "public registry exact")
    check(set(c.INTERNAL_REQUEST_TYPES) == set(c.INTERNAL_VERBS), "internal registry exact")
    check(not (set(c.PUBLIC_VERBS) & set(c.INTERNAL_VERBS)), "public/internal disjoint")
    check(set(c.MINIMUM_ROLES) == set(c.PUBLIC_VERBS), "role admission covers public verbs")
    for verb, request_type in c.PUBLIC_REQUEST_TYPES.items():
        check(issubclass(request_type, c.ClosedDTO), verb + " closed DTO")
        check(dataclasses.is_dataclass(request_type), verb + " dataclass")
        check(request_type.__dataclass_params__.frozen, verb + " frozen")
        names = set(request_type.field_names())
        check(("request_key" in names) == (verb in c.WRITE_VERBS), verb + " request key surface")
        check(verb not in c.INTERNAL_VERBS, verb + " no internal route")
    for verb in c.INTERNAL_VERBS:
        check(raises(ValueError, lambda verb=verb: c.decode_public_request(verb, {})), verb + " public rejection")
    check(raises(ValueError, lambda: c.public_request_type("not_a_verb")), "unknown verb rejected")

    # Result schemas are closed for every public verb and internal phase.
    check(set(c.RESULT_KEYS) == set(c.PUBLIC_VERBS) | set(c.INTERNAL_VERBS), "result registry exact")
    for verb, keys in c.RESULT_KEYS.items():
        check(isinstance(keys, frozenset), verb + " result keys frozen")
        row = {key: None for key in keys}
        check(set(c.validate_result(verb, row)) == keys, verb + " exact result keys accepted")
        check(raises(ValueError, lambda verb=verb, row=row: c.validate_result(verb, dict(row, unexpected=True))), verb + " extra result key rejected")
        missing = dict(row)
        missing.pop(next(iter(missing)))
        check(raises(ValueError, lambda verb=verb, missing=missing: c.validate_result(verb, missing)), verb + " missing result key rejected")
    check(raises(ValueError, lambda: c.validate_result("not_a_verb", {})), "unknown result verb rejected")
    ready_result = {"card_id": U1, "epic_id": U2, "revision": 2, "status": "ready"}
    envelope = c.WireEnvelope(1, "card_ready", "rk", True, c.Disposition.COMMITTED, ready_result, None)
    check(envelope.result == ready_result, "wire envelope closed result")
    check(raises(ValueError, lambda: c.WireEnvelope(1, "card_ready", "rk", True, "committed", dict(ready_result, extra=1), None)), "wire envelope extra result key rejected")
    check(raises(ValueError, lambda: c.WireEnvelope(1, "card_ready", "rk", True, "committed", {"card_id": U1}, None)), "wire envelope missing result key rejected")
    check(raises(ValueError, lambda: c.WireEnvelope(1, "card_ready", "rk", True, "committed", None, None)), "wire envelope success requires result")
    error = c.Error(c.ErrorCode.INVALID_STATE, False)
    check(raises(ValueError, lambda: c.WireEnvelope(1, "card_ready", "rk", False, "invalid", ready_result, error)), "wire envelope error cannot carry result")
    internal_result = {"proof_digest": H1, "observed_at": NOW}
    check(c.WireEnvelope(1, "debt_proof_record", "internal", True, "committed", internal_result, None).result == internal_result, "internal phase result schema")

    # V27 error codes are exactly the pinned V27 closed set.
    check(set(c.V27Error("unknown", True).code for _ in range(1)) == {"unknown"}, "V27 error DTO")
    for code in c.V27_ERROR_CODES:
        check(c.V27Error(code, False).code == code, "V27 error code " + code)
    check(raises(ValueError, lambda: c.V27Error("not_a_v27_code", False)), "unknown V27 error code rejected")
    check(raises(ValueError, lambda: c.V27Error("unknown", 1)), "V27 error retryable bool")

    # Representative immutable DTO and closed mapping behavior.
    request = minimal_write("card_claim")
    check(request.lease_ms == 2_700_000, "null lease normalized")
    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(request, "card_id", U2)), "DTO frozen")
    row = request.to_mapping()
    check(c.CardClaimRequest.from_mapping(row) == request, "DTO round trip")
    extra = dict(row, actor_principal=U2)
    check(raises(ValueError, lambda: c.CardClaimRequest.from_mapping(extra)), "unknown field rejected")
    missing = dict(row)
    del missing["lease_ms"]
    check(raises(ValueError, lambda: c.CardClaimRequest.from_mapping(missing)), "missing nullable key rejected")
    bad = dict(row, expected_card_revision=True)
    check(raises(ValueError, lambda: c.CardClaimRequest.from_mapping(bad)), "bool-as-int rejected")
    bad = dict(row, card_id="ABCDEFAB-0000-0000-0000-000000000001")
    check(raises(ValueError, lambda: c.CardClaimRequest.from_mapping(bad)), "uppercase UUID rejected")
    cloned = copy.deepcopy(request)
    check(cloned == request, "deepcopy stable")

    # Nested DTO arrays remain ordered and duplicate paths/gates are rejected.
    create = c.CardCreateRequest.from_mapping({
        "request_key": "rk", "card_id": U1, "epic_id": U2,
        "expected_epic_revision": 1, "spec_revision_id": U3,
        "title": "title", "stage": "implementation", "lane": "default",
        "kind": "implementation", "severity": "normal", "priority": -1,
        "acceptance_commands": [{"argv": ["uv", "run", "python", "x.py"]}],
        "owns_paths": [{"repo_id": U1, "path": "src/a", "path_kind": "prefix"}],
        "required_gates": [{"gate_definition_id": U2, "version": 1}],
    })
    check(create.acceptance_commands[0].argv == ("uv", "run", "python", "x.py"), "argv ordered tuple")
    for field in ("owns_paths", "required_gates"):
        bad = create.to_mapping()
        bad[field] = bad[field] * 2
        check(raises(ValueError, lambda bad=bad: c.CardCreateRequest.from_mapping(bad)), field + " duplicate rejected")
    bad = create.to_mapping()
    bad["acceptance_commands"] = [{"argv": []}]
    check(raises(ValueError, lambda: c.CardCreateRequest.from_mapping(bad)), "empty argv rejected")

    # GateInput exact canonical bytes and ordered evidence.
    gate = gate_input()
    check(c.dto_digest(gate) == hashlib.sha256(c.dto_canonical_bytes(gate)).hexdigest(), "GateInput digest")
    check([pair.evidence_id for pair in gate.evidence] == [U2, U1], "GateInput evidence order preserved")
    reordered = gate.to_mapping()
    reordered["evidence"].reverse()
    check(c.dto_digest(c.GateInput.from_mapping(reordered)) != c.dto_digest(gate), "evidence order changes digest")
    same = gate.to_mapping()
    same = dict(reversed(list(same.items())))
    check(c.dto_digest(c.GateInput.from_mapping(same)) == c.dto_digest(gate), "object key order irrelevant")
    commands = (c.AcceptanceCommand(("uv", "run", "python", "x.py")),)
    check(c.acceptance_commands_digest(commands) == hashlib.sha256(b'[{"argv":["uv","run","python","x.py"]}]').hexdigest(), "acceptance command digest")

    # StoredStart validates deterministic identity and exact seven-field preimage.
    catalog = {"tools": []}
    input_value = c.DispatchInput((c.StartMessage("user", "hello"),))
    budget_value = c.Budget(1, 10, 0, 1000)
    start_preimage = {
        "principal": U1, "client_session_key": "v28:" + U2,
        "input": input_value.to_mapping(), "budget": budget_value.to_mapping(),
        "request_key": "v27-key", "endpoint": "endpoint-a", "catalog": catalog,
    }
    stored = c.StoredStart(
        1, U1, "v28:" + U2, c.derive_session_id("v28:" + U2), "v27-key",
        "endpoint-a", input_value, budget_value, catalog, U3, None,
        c.canonical_digest(catalog), c.canonical_digest(start_preimage),
    )
    check(set(c.start_request_value(stored)) == {"principal", "client_session_key", "input", "budget", "request_key", "endpoint", "catalog"}, "seven-field start preimage")
    check(stored.start_request_digest == c.canonical_digest(c.start_request_value(stored)), "StoredStart digest")
    check(raises(ValueError, lambda: dataclasses.replace(stored, session_id=U1)), "bad deterministic session rejected")
    check(raises(ValueError, lambda: dataclasses.replace(stored, catalog_digest=H1)), "bad catalog digest rejected")
    check(raises(ValueError, lambda: c.DispatchInput(())), "empty messages rejected")

    # Canonical write envelope excludes request_key; replay/conflict are pure.
    first = minimal_write("epic_pause")
    second = dataclasses.replace(first, request_key="other")
    payload = c.canonical_write_bytes("epic_pause", first)
    expected_payload = b'{"request":{"epic_id":"00000000-0000-0000-0000-000000000001","expected_epic_revision":1,"reason":"pause"},"v":1,"verb":"epic_pause"}'
    check(payload == expected_payload, "write canonical golden")
    check(c.canonical_write_bytes("epic_pause", second) == payload, "request key excluded from payload")
    check(c.canonical_write_digest("epic_pause", first) == hashlib.sha256(payload).hexdigest(), "write digest")
    check(c.receipt_disposition(payload, payload) is c.Disposition.REPLAY, "same key same bytes replay")
    changed = dataclasses.replace(first, reason="different")
    check(c.receipt_disposition(payload, c.canonical_write_bytes("epic_pause", changed)) is c.Disposition.CONFLICT, "same key changed bytes conflict")
    check(c.receipt_disposition(None, payload) is c.Disposition.COMMITTED, "first write")
    check(c.receipt_disposition(payload, payload, current_visible=False) is c.Disposition.COMMITTED, "invisible saved receipt fails closed")

    # Evidence locator and command facts are closed/fail-closed.
    evidence = {
        "evidence_id": U1, "card_id": U1, "kind": "review", "artifact_hash": H1,
        "artifact_blob_hash": None, "external_uri": "git:object", "producer_dispatch_id": None,
        "producer_run_id": None, "producer_effect_id": None, "command_digest": None,
        "worktree_ref": None, "base_commit": None, "head_commit": None, "exit_code": None,
        "output_hash": None, "git_head": None, "quiescence_payload": None,
    }
    check(c.EvidenceInput.from_mapping(evidence).external_uri == "git:object", "external evidence locator")
    bad = dict(evidence, artifact_blob_hash=H1)
    check(raises(ValueError, lambda: c.EvidenceInput.from_mapping(bad)), "two locators rejected")
    bad = dict(evidence, external_uri=None)
    check(raises(ValueError, lambda: c.EvidenceInput.from_mapping(bad)), "zero locators rejected")
    bad = dict(evidence, kind="command")
    check(raises(ValueError, lambda: c.EvidenceInput.from_mapping(bad)), "incomplete command facts rejected")

    # Pure eligibility never needs a table and paused wins over all other inputs.
    base = {
        "card_id": U1, "expected_card_revision": 1, "actual_card_revision": 1,
        "epic_state": "active", "expected_epic_revision": 1, "actual_epic_revision": 1,
        "card_state": c.CardState.CLAIMED, "claim_state": c.ClaimState.ACTIVE,
        "claim_epoch": 1, "expected_claim_epoch": 1,
        "lease_expires_at": "2026-12-09T00:45:00.000000Z", "now": NOW,
        "spec_approved": True, "gate_eligible": True, "paths_clear": True,
        "workspace_verified": True, "required_capabilities": ("python",),
        "available_capabilities": ("python", "git"), "healthy": True,
        "active_intent": False, "quota_limit_units": 1, "quota_used_units": 0,
        "required_evidence_kinds": (c.EvidenceKind.TEST,),
    }
    eligible = sm.evaluate_dispatch(sm.EligibilityInput(**base))
    check(eligible.eligible and eligible.reservation_amount == 1 and eligible.next_action == "create", "eligible decision")
    paused = sm.evaluate_dispatch(sm.EligibilityInput(**dict(base, epic_state="paused")))
    check(not paused.eligible and paused.reason_code is c.ErrorCode.EPIC_PAUSED and paused.reservation_amount == 0, "paused no-spend")
    for patch, code in (
        ({"expected_card_revision": 2}, c.ErrorCode.STALE_REVISION),
        ({"claim_state": c.ClaimState.QUIESCING}, c.ErrorCode.STALE_EPOCH),
        ({"lease_expires_at": NOW}, c.ErrorCode.STALE_EPOCH),
        ({"spec_approved": False}, c.ErrorCode.INVALID_STATE),
        ({"gate_eligible": False}, c.ErrorCode.GATE_UNSATISFIED),
        ({"paths_clear": False}, c.ErrorCode.PATH_CONFLICT),
        ({"workspace_verified": False}, c.ErrorCode.INVALID_STATE),
        ({"available_capabilities": ()}, c.ErrorCode.INVALID_STATE),
        ({"healthy": False}, c.ErrorCode.INVALID_STATE),
        ({"active_intent": True}, c.ErrorCode.DISPATCH_ACTIVE),
        ({"quota_used_units": 1}, c.ErrorCode.QUOTA_EXCEEDED),
    ):
        result = sm.evaluate_dispatch(sm.EligibilityInput(**dict(base, **patch)))
        check(not result.eligible and result.reason_code is code, "eligibility negative " + code.value)

    # Production source remains pure: no transport/storage/execution imports.
    import ast
    for relative in ("v28/contracts.py", "v28/domain/state_machine.py"):
        tree = ast.parse((ROOT / relative).read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        check(not (imported & {"psycopg", "psycopg2", "pgembed", "socket", "urllib", "requests", "subprocess"}), relative + " no IO imports")


def main() -> int:
    original_socket = socket.socket
    original_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise RuntimeError("network access blocked by V28 contract tripwire")

    socket.socket = blocked
    socket.create_connection = blocked
    urllib.request.urlopen = blocked
    try:
        run_checks()
    finally:
        socket.socket = original_socket
        socket.create_connection = original_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v28 M1 contracts; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
