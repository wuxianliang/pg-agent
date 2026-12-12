#!/usr/bin/env python3
"""Standalone V29 G1S-01 fixture conformance checks against the V25 port shape."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import DISPOSITIONS, RESPONSE_CLOSED_KEYS  # noqa: E402
from v29.exec import seam  # noqa: E402

CASES = 0
SPLIT_BY_CAUSE = "split_by_cause_not_a_wire_disposition"
NO_DISPOSITION_FAIL_CLOSED = "no_disposition_fail_closed"

EXPECTED_LEDGER_METHODS = frozenset({
    "claim",
    "commit_boundary",
    "revalidate",
    "settle",
    "reconcile_original",
    "reread_record",
    "reread_boundary",
})
EXPECTED_OWNER_METHODS = frozenset({
    "probe_visibility",
    "active_owner_incarnation",
    "reread_core_state",
    "record_outcome_receipt",
})
EXPECTED_SERVICE_METHODS = frozenset({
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
})
EXPECTED_LEDGER_PAYLOAD_KEYS = {
    "claim": frozenset({"record", "current_auth"}),
    "commit_boundary": frozenset({"permit"}),
    "revalidate": frozenset({"current_auth", "record"}),
    "settle": frozenset({"original_identity", "current_auth", "outcome", "outcome_digest"}),
    "reconcile_original": frozenset({"original_identity", "current_auth", "evidence"}),
    "reread_record": frozenset({"execution_id", "attempt"}),
    "reread_boundary": frozenset({"execution_id", "attempt"}),
}

RESULT_HOMES = {
    "ClaimResult.Claimed": ("committed", None),
    "ClaimResult.Invalid": (SPLIT_BY_CAUSE, None),
    "ClaimResult.Unknown": ("unknown", None),
    "BoundaryCommitResult.Committed": ("committed", None),
    "BoundaryCommitResult.Replay": ("replay", None),
    "BoundaryCommitResult.Conflict": ("conflict", None),
    "BoundaryCommitResult.Unknown": ("unknown", None),
    "RevalidateResult.Valid": ("committed", None),
    "RevalidateResult.Invalid": ("stale", None),
    "RevalidateResult.Unknown": ("unknown", None),
    "SettleResult.Committed": ("committed", None),
    "SettleResult.Replay": ("replay", None),
    "SettleResult.Conflict": ("conflict", None),
    "SettleResult.StaleOwner": ("stale", "stale_generation"),
    "SettleResult.Unknown": ("unknown", None),
    "ReconcileResult.Adopted": ("committed", None),
    "ReconcileResult.Debt": ("committed", None),
    "ReconcileResult.Conflict": ("conflict", None),
    "ReconcileResult.StaleOwner": ("stale", "stale_generation"),
    "ReconcileResult.Unknown": ("unknown", None),
    "PortError.VisibilityFailure": (NO_DISPOSITION_FAIL_CLOSED, None),
    "PortError.CorruptState": (NO_DISPOSITION_FAIL_CLOSED, None),
}


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def rust_block(text: str, declaration: str) -> str:
    start = text.index(declaration)
    opening = text.index("{", start)
    depth = 0
    for index in range(opening, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[opening + 1:index]
    raise AssertionError(declaration + " block is unclosed")


def rust_variants(block: str) -> set[str]:
    return set(re.findall(r"^\s*([A-Z][A-Za-z0-9_]*)\s*(?:\(|,|\{)", block, re.M))


def rust_methods(block: str) -> set[str]:
    return set(re.findall(r"fn\s+([A-Za-z0-9_]+)\s*\(", block))


def check_v25_public_shape() -> None:
    core_text = (ROOT / "v25/core/src/ports.rs").read_text(encoding="utf-8")
    owner_text = (ROOT / "v25/owner/src/owner.rs").read_text(encoding="utf-8")
    expected_variants = {
        "ClaimResult": {"Claimed", "Invalid", "Unknown"},
        "BoundaryCommitResult": {"Committed", "Replay", "Conflict", "Unknown"},
        "RevalidateResult": {"Valid", "Invalid", "Unknown"},
        "SettleResult": {"Committed", "Replay", "Conflict", "StaleOwner", "Unknown"},
        "ReconcileResult": {"Adopted", "Debt", "Conflict", "StaleOwner", "Unknown"},
        "PortError": {"VisibilityFailure", "CorruptState"},
    }
    for enum_name, expected in expected_variants.items():
        actual = rust_variants(rust_block(core_text, "pub enum " + enum_name))
        check(actual == expected, enum_name + " V25 public variants exact")
    ledger_methods = rust_methods(rust_block(core_text, "pub trait LedgerPort"))
    owner_methods = rust_methods(rust_block(owner_text, "pub trait OwnerLedgerPort"))
    check(ledger_methods == set(EXPECTED_LEDGER_METHODS), "V25 LedgerPort public methods exact")
    check(owner_methods == set(EXPECTED_OWNER_METHODS), "V25 OwnerLedgerPort public methods exact")


def check_adapter_shape() -> None:
    check_v25_public_shape()
    check(seam.LEDGER_PORT_METHODS == EXPECTED_LEDGER_METHODS, "LedgerPort method names match V25 public shape")
    check(seam.OWNER_LEDGER_PORT_METHODS == EXPECTED_OWNER_METHODS, "OwnerLedgerPort method names match V25 public shape")
    check(seam.EXTERNAL_OBLIGATION_SERVICE_METHODS == EXPECTED_SERVICE_METHODS, "ExternalObligationService closed method names match frozen seam")
    check(seam.SEAM_METHODS == EXPECTED_LEDGER_METHODS | EXPECTED_OWNER_METHODS | EXPECTED_SERVICE_METHODS, "seam method union exact")
    check(len(seam.SEAM_METHODS) == 27, "seam method count exact")
    check(seam.LEDGER_PORT_PAYLOAD_KEYS == EXPECTED_LEDGER_PAYLOAD_KEYS, "LedgerPort payload key shape exact")
    check(frozenset(seam.LEDGER_PORT_PAYLOAD_KEYS) == seam.LEDGER_PORT_METHODS, "every LedgerPort method has one payload shape")

    expected_outcomes = {
        "responded_ok": ("responded_ok", "succeeded"),
        "responded_error": ("responded_error", "failed"),
        "known_not_sent": ("known_not_sent", "not_sent"),
        "send_uncertain": ("send_uncertain", "unknown"),
    }
    check(seam.V25_OUTCOME_MAPPING == expected_outcomes, "V25 outcome wire/Cordis mapping exact")
    check(seam.SEAM_WRITE_ORDER == ("intent", "boundary", "execute", "evidence", "v25_settle", "cordis_settlement_projection"), "seam write order exact")
    check(DISPOSITIONS == frozenset({"committed", "replay", "conflict", "stale", "unknown"}), "seam disposition closed set exact")
    check("invalid" not in DISPOSITIONS, "no invalid disposition added")

    production_method_names = seam.LEDGER_PORT_METHODS | seam.OWNER_LEDGER_PORT_METHODS | seam.EXTERNAL_OBLIGATION_SERVICE_METHODS
    for method in sorted(production_method_names):
        check(not hasattr(seam.FixtureSeamPort, method), method + " not implemented as a production port method")


def check_result_mapping_totality() -> None:
    check(len(RESULT_HOMES) == 22, "all closed V25 result variants have a comparison row")
    special = {SPLIT_BY_CAUSE, NO_DISPOSITION_FAIL_CLOSED}
    for variant, (home, _error_code) in RESULT_HOMES.items():
        if home in special:
            check(home not in DISPOSITIONS, variant + " special home is not a wire disposition")
        else:
            check(home in DISPOSITIONS, variant + " maps inside closed seam disposition set")
    check(RESULT_HOMES["ClaimResult.Invalid"][0] == SPLIT_BY_CAUSE, "V25 Invalid is split by cause rather than collapsed")
    check(RESULT_HOMES["SettleResult.StaleOwner"] == ("stale", "stale_generation"), "settle stale owner maps to stale_generation")
    check(RESULT_HOMES["ReconcileResult.StaleOwner"] == ("stale", "stale_generation"), "reconcile stale owner maps to stale_generation")
    check(RESULT_HOMES["ReconcileResult.Debt"] == ("committed", None), "reconcile debt is a committed fact rather than an error")
    check(RESULT_HOMES["PortError.VisibilityFailure"] == (NO_DISPOSITION_FAIL_CLOSED, None), "visibility failure has no invented disposition")
    check(RESULT_HOMES["PortError.CorruptState"] == (NO_DISPOSITION_FAIL_CLOSED, None), "corrupt state has no invented disposition")
    check("invalid" not in {home for home, _ in RESULT_HOMES.values()}, "result mapping never invents invalid disposition")


def exercise_fixture_port():
    port = seam.FixtureSeamPort()
    create_request = {
        "v": 1,
        "request_key": "v25-conformance-create",
        "method": "create",
        "payload": {"seed": 1},
    }
    committed = port.submit_write("principal-a", create_request)
    before_replay = port.write_tally
    replay = port.submit_write("principal-a", create_request)
    replay_delta = port.write_tally.delta_since(before_replay)

    conflict_request = {
        "v": 1,
        "request_key": "v25-conformance-create",
        "method": "create",
        "payload": {"seed": 2},
    }
    before_conflict = port.write_tally
    conflict = port.submit_write("principal-a", conflict_request)
    conflict_delta = port.write_tally.delta_since(before_conflict)

    cas_commit_request = {
        "v": 1,
        "request_key": "v25-conformance-cas-commit",
        "method": "mark_executing",
        "expected_version": port.generation,
        "payload": {"transition": "fixture-only"},
    }
    cas_commit = port.submit_write("principal-a", cas_commit_request)

    stale_request = {
        "v": 1,
        "request_key": "v25-conformance-cas-stale",
        "method": "mark_executing",
        "expected_version": port.generation - 1,
        "payload": {"transition": "fixture-only"},
    }
    before_stale = port.write_tally
    stale = port.submit_write("principal-a", stale_request)
    stale_delta = port.write_tally.delta_since(before_stale)
    return port, {
        "committed": committed,
        "replay": replay,
        "conflict": conflict,
        "cas_commit": cas_commit,
        "stale": stale,
    }, {
        "replay": replay_delta,
        "conflict": conflict_delta,
        "stale": stale_delta,
    }


def check_fixture_failure_semantics() -> None:
    port, responses, deltas = exercise_fixture_port()
    for label, response in responses.items():
        check(seam.parse_response(seam.encode_response(response)) == response, label + " response conforms to closed envelope")
        check(type(response["ok"]) is bool, label + " ok boolean present")
        check("error" in response, label + " required error field present")

    check(responses["replay"]["disposition"] == "replay", "fixture replay failure semantics")
    check(responses["replay"]["receipt"] == responses["committed"]["receipt"], "fixture replay returns original receipt")
    check(deltas["replay"] == seam.FixtureWriteTally(), "fixture replay zero typed write delta")
    check(responses["conflict"]["disposition"] == "conflict", "fixture conflict failure semantics")
    check(responses["conflict"]["error"] is None, "fixture conflict has null error code")
    check(deltas["conflict"] == seam.FixtureWriteTally(), "fixture conflict zero typed write delta")
    check(port.receipt_for("principal-a", "v25-conformance-create") == responses["committed"]["receipt"], "fixture conflict preserves original receipt")
    check(responses["stale"]["disposition"] == "stale", "fixture stale failure semantics")
    check(responses["stale"]["error"] is not None and responses["stale"]["error"].get("code") == "stale_generation", "fixture stale error code exact")
    check(deltas["stale"] == seam.FixtureWriteTally(), "fixture stale zero typed write delta")
    for label, delta in deltas.items():
        check(isinstance(delta, seam.FixtureWriteTally), label + " write delta remains typed")
    check(port.retry_count == 0, "fixture retry_count zero")
    check(port.external_io_count == 0, "fixture external_io_count zero")

    cross_port = seam.FixtureSeamPort()
    cross_request = {
        "v": 1,
        "request_key": "v25-conformance-cross-principal",
        "method": "create",
        "payload": {"seed": 1},
    }
    first = cross_port.submit_write("principal-a", cross_request)
    other_principal = cross_port.submit_write("principal-b", cross_request)
    check(first["disposition"] == "committed", "cross-principal first write committed")
    check(other_principal["disposition"] == "committed", "same key/payload under another principal is not replay")
    check(other_principal["receipt"] != first["receipt"], "principal-scoped receipts remain distinct")


def check_adapter_gaps() -> None:
    types_text = (ROOT / "v25/core/src/types.rs").read_text(encoding="utf-8")
    permit_start = types_text.index("pub struct DispatchPermit")
    permit_end = types_text.index("impl fmt::Debug for DispatchPermit", permit_start)
    permit_block = types_text[permit_start:permit_end]
    check("Serialize" not in permit_block and "Deserialize" not in permit_block, "V25 DispatchPermit remains non-serializable")
    check(seam.LEDGER_PORT_PAYLOAD_KEYS["commit_boundary"] == frozenset({"permit"}), "commit_boundary payload shape names permit")
    check("permit" not in RESPONSE_CLOSED_KEYS, "single-use permit has no serialized response field")
    check(not hasattr(seam.FixtureSeamPort, "claim"), "fixture does not fabricate a serializable claim permit")
    check(not hasattr(seam.FixtureSeamPort, "commit_boundary"), "fixture does not fabricate commit_boundary production behavior")

    port, responses, _deltas = exercise_fixture_port()
    check(port.external_io_count == 0, "gap-check fixture remains external IO free")
    for label, response in responses.items():
        check(b'"permit"' not in seam.encode_response(response), label + " response serializes no permit material")

    check(RESULT_HOMES["ClaimResult.Invalid"][0] == SPLIT_BY_CAUSE, "V25 Invalid gap recorded as non-one-to-one")
    check(RESULT_HOMES["RevalidateResult.Invalid"][0] == "stale", "revalidate invalid failure has a cause-specific seam home")
    check(NO_DISPOSITION_FAIL_CLOSED not in DISPOSITIONS, "PortError gap does not become a disposition")
    check(SPLIT_BY_CAUSE not in DISPOSITIONS, "split marker does not become a disposition")


def run_checks() -> None:
    check_adapter_shape()
    check_result_mapping_totality()
    check_fixture_failure_semantics()
    check_adapter_gaps()


def main() -> int:
    run_checks()
    print(f"[passed] v29 V25 port fixture conformance checks; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
