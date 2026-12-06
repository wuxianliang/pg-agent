#!/usr/bin/env python3
"""Narrow negative semantic regressions for C2 fact/write-surface derivations.

NON_AUTHORITATIVE_NARROW_TEST; not a gate; no authoritative evidence/handoff writes.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_c.facts import FACT_DERIVATION_VERSION, derive_gate_facts  # noqa: E402

NOTES: list[str] = []
CHECKS = 0


def note(case: str, assertion: str, details: dict | None = None) -> None:
    global CHECKS
    payload = {"script": "test_c2_negative_semantics", "case": case, "assertion": assertion, "status": "pass", "details": details or {}}
    print("NON_AUTHORITATIVE_NARROW_TEST " + json.dumps(payload, sort_keys=True))
    NOTES.append(case)
    CHECKS += 1


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def fingerprint(statement: str, seq: int, backend_pid: int = 1234, result_status: str = "SELECT 1", command_status: str = "SELECT 1") -> dict:
    return {
        "sequence": seq,
        "api": "exec",
        "user": "u",
        "role": "w5_owner",
        "session_user": "u",
        "current_user": "w5_owner",
        "application_name": "narrow",
        "backend_pid": backend_pid,
        "transaction_status_before": "idle",
        "transaction_status_after": "in_transaction",
        "result_status": result_status,
        "sqlstate": "",
        "command_status": command_status,
        "error_message": "",
        "statement_text": statement,
        "statement_text_truncated": False,
        "statement_text_limit": 240,
        "statement_length": len(statement),
        "statement_sha256": hashlib.sha256(statement.encode()).hexdigest(),
        "classification": {"first_keyword": statement.split(None, 1)[0].upper(), "statement_class": "unclassified", "transaction_control": None, "dml_kind": None, "is_select": statement.upper().startswith("SELECT"), "is_function_call": "(" in statement},
    }


def main() -> None:
    complete_audit = {"audit_complete": True, "unauthorized_committed_rows": [], "unapproved_write_surfaces": [], "unexplained_committed_rows": []}
    empty_audit = {"audit_complete": False, "unauthorized_committed_rows": [], "unapproved_write_surfaces": [], "unexplained_committed_rows": [], "limitations": ["coverage unavailable"]}

    # Multi-source omission: only W5-02k exists; CS-01 is absent, so seal exactness is omitted.
    seal_only = {"W5-02k-first-seal-scan-defer-and-seal": {"evidence": {"episode_state_guard": [{"variant": "active_intent", "outcome": "DEFER_UNTIL_SEALED", "scan_rows": []}, {"variant": "clean", "outcome": "INVERSE_CONSUMED", "seal_write": True, "scan_rows": []}]}}}
    out = derive_gate_facts(raw_by_cell=seal_only, write_surface_audit=complete_audit)
    derivation = out["derivations"]["retirement.seal_scan_exact"]
    require(derivation["coverage_complete"] is False and derivation["emitted"] is False and "retirement.seal_scan_exact" not in out["facts"].get("retirement", {}), "single-source seal evidence must be omitted, not pass")
    note("missing_required_source_omits_seal", "zero coverage cannot omit required cells or collapse into pass", {"missing": derivation["missing_source_cells"]})

    # Non-empty but semantically wrong evidence for all fence cells is an affirmative false, never bool(e)==True.
    fence_cells = ["W5-CS-02-planned-duplicate-adopt-conflict", "W5-CS-03-control-fence-revalidation", "W5-CS-04-success-settle-atomic", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt"]
    raw = {cell: {"evidence": {"unrelated_nonempty": True}} for cell in fence_cells}
    out = derive_gate_facts(raw_by_cell=raw, write_surface_audit=complete_audit)
    require(out["facts"].get("compensation", {}).get("identity_fence_revalidation_exact") is False, "nonempty evidence must not prove fence revalidation")
    note("fence_nonempty_is_not_proof", "fence facts cannot be bool(evidence); wrong nonempty evidence is false")

    # Atomic limitation text and SQL self-report are not independent same-transaction proof.
    positive_cells = ["W5-01c-positive-current-owner", "W5-01d-positive-after-prior-failure", "W5-02a-positive-after-unknown-retry", "W5-02d-positive-exact-reclaim"]
    raw = {}
    for cell in positive_cells:
        fiber = "F" + cell
        raw[cell] = {"evidence": {
            "atomic_triple_system_columns": {"same_xmin_all_four_writes": True, "xmin_matches_owner": True},
            "atomic_visibility": {"post_commit_visibility_all_four_writes": True},
            "inverse_ledger_row": {"fiber_id": fiber, "episode_id": "E" + cell, "inverse_seq": 1},
            "claim_limitation": "same outer transaction cannot be directly observed",
        }}
    raw["W5-CS-04-success-settle-atomic"] = {"evidence": {"atomic_triple": {"same_top_level_transaction": True}, "settle_transaction_boundary_evidence": {"same_transaction_xid": True, "measurement_status": "measured"}, "claim_limitation": "limitation text"}}
    out = derive_gate_facts(raw_by_cell=raw, write_surface_audit=empty_audit)
    require(out["facts"].get("retirement", {}).get("atomic_triple_exact") is not True, "atomic exactness must not pass by limitation text/self-report")
    note("atomic_limitation_text_not_proof", "atomic exactness requires independent BEGIN/function/COMMIT or txid evidence", {"emitted": out["derivations"]["retirement.atomic_triple_exact"]["emitted"]})

    # Close commit_ok outcomes alone cannot establish independent transactions.
    close_raw = {
        "W5-03e-close-after-relied-clear": {"evidence": {"first_close_result": {"outcome": "CLOSE_COMMITTED", "commit_ok": True}, "second_close_result": {"outcome": "ADOPT_FINAL_CLOSE", "commit_ok": True}}},
        "W5-03h-empty-ledger-close-seal-scan": {"evidence": {"variant_details": {"clean": {"close_result": {"outcome": "CLOSE_COMMITTED"}}, "active_intent": {"close_result": {"outcome": "DEFER_UNTIL_SEALED"}}}}},
    }
    out = derive_gate_facts(raw_by_cell=close_raw, write_surface_audit=empty_audit)
    require(out["facts"].get("close", {}).get("independent_tx_exact") is not True, "close exactness must not pass from commit_ok alone")
    note("close_commit_ok_not_proof", "close exactness requires independent committed transaction-boundary evidence")

    # Missing CS10 means both zero-new coverage facts stay absent even if CS05-CS08 are nonempty.
    zero_cells = ["W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt"]
    raw = {cell: {"evidence": {"zero_new_effect": {"before": {"row_digests": {"effect_target": "x", "inverse_ledger": "y", "compensation_local_projection": "z"}}, "after": {"row_digests": {"effect_target": "x", "inverse_ledger": "y", "compensation_local_projection": "z"}}}, "new_dispatch_count": 0}} for cell in zero_cells}
    out = derive_gate_facts(raw_by_cell=raw, write_surface_audit=complete_audit)
    require("zero_new_effect_count" not in out["facts"].get("compensation", {}) and "zero_new_dispatch_count" not in out["facts"].get("compensation", {}), "zero-new facts must omit when CS10 coverage is absent")
    note("zero_new_requires_cs10", "zero coverage cannot omit required CS05/06/07/08/10 cells")

    # Nonempty CS06 evidence without a zero-effect measurement still cannot be covered by other cells.
    raw_partial = dict(raw)
    raw_partial["W5-CS-06-explicit-failure-zero-new"] = {"evidence": {"unrelated_nonempty": True, "new_dispatch_count": 0}}
    raw_partial["W5-CS-10-pre-dispatch-crash-same-attempt"] = {"evidence": {"before_crash_auditor_snapshot": {"row_digests": {}}, "crash_after_auditor_snapshot": {"row_digests": {}}, "revalidation_failure": {"before_crash_auditor_snapshot": {"row_digests": {}}, "after_failure_auditor_snapshot": {"row_digests": {}}}}}
    out = derive_gate_facts(raw_by_cell=raw_partial, write_surface_audit=complete_audit)
    comp = out["facts"].get("compensation", {})
    require("new_effect_after_failure_or_unknown_count" not in comp and "new_dispatch_after_failure_or_unknown_count" not in comp, "one cell/window without measured zero evidence must make coverage incomplete")
    note("zero_effect_requires_per_cell_measurement", "nonempty evidence is not measured zero-effect coverage for a required cell")

    # Statement fingerprints use the Lane A key names, not a mismatched legacy key.
    fp = fingerprint("SELECT 1", 1)
    require("statement_text_truncated" in fp and fp["statement_text_truncated"] is False and isinstance(fp["backend_pid"], int), "test fixture statement shape mismatch")
    note("statement_shape_keys_exact", "negative fixture uses per-statement backend pid and statement_text_truncated key")

    # Static regression guard: multi-source derivations retain explicit per-cell keys in this implementation.
    source = Path("v26/w5/lane_c/facts.py").read_text()
    for cells_text in [
        '"W5-02k-first-seal-scan-defer-and-seal": {',
        '"W5-CS-01-intent-seal-defer": {',
        '"W5-CS-05-conditional-rejected-no-consume"',
        '"W5-CS-06-explicit-failure-zero-new"',
        '"W5-03d-close-blocked-by-relied": {',
        '"W5-03e-close-after-relied-clear": {',
    ]:
        require(cells_text in source, "explicit per-cell rule key missing from facts.py source")
    derive_versions = sorted(set(re.findall(r'derivation_version\s*=\s*"[a-z0-9\-]+"|DERIVATION_VERSION\s*=\s*"[a-z0-9\-]+"', source)))
    require(FACT_DERIVATION_VERSION == "w5-fact-derivation-c2-v1" and derive_versions, "derivation version missing")
    note("explicit_rule_keys_present", "static negative guard catches removal of per-cell semantic rule keys")

    summary = {"script": "test_c2_negative_semantics", "status": "pass", "checks": CHECKS, "not_a_gate": True, "authoritative_evidence_written": False, "boundary": "spike_only_not_production", "failures": []}
    print("NON_AUTHORITATIVE_NARROW_TEST " + json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
