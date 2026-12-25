#!/usr/bin/env python3
"""Pure negative/contract matrix for G2 cross-coverage v2 (no DB/network)."""
from __future__ import annotations

import copy
import json
import os
import shutil
import stat
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.g2_cross_coverage_v2 as cc
from v29.g2_evidence import parse_matrix_rows_g2

CASE_IDS = (
    "scope_shape", "scope_pin", "scope_row_order", "scope_owner", "scope_binding_authorization",
    "scope_lane_vocabulary", "scope_duplicate_binding", "scope_nonclaim_credit", "scope_mapping_replacement",
    "scope_m8_disposition", "scope_v1_digest", "scope_matrix_digest", "scope_duplicate_claim",
    "scope_deferred_condition", "scope_driver_claim", "scope_gate_mode", "scope_source_ref",
    "terminal_duplicate", "terminal_mixed", "terminal_wrong_count", "terminal_nonzero", "terminal_trailing",
    "terminal_incomplete_lane", "typed_lane_missing", "typed_lane_extra", "typed_lane_duplicate",
    "typed_lane_malformed", "upgrade_static_live_duplicate_phase", "upgrade_duplicate_within_phase", "m2_driver_not_generic", "base_stale_uuid", "base_pair_swapped",
    "base_pair_backlink", "base_row_derivation", "base_time_window", "gate_profile", "gate_count",
    "gate_cleanup", "gate_order", "gate_source_binding", "source_drift", "source_shadow",
    "document_reseal", "document_cross_claim", "document_deferred_na", "document_core_false_closed",
    "document_integrated_false_closed", "document_removed_ref", "document_summary", "document_duplicate_json",
    "document_float", "document_bool_int", "document_forbidden_content", "document_stale_scope",
    "storage_no_clobber", "storage_wrong_mode", "storage_private", "storage_staging_collision",
    "derive_core_closed", "derive_integrated_incomplete", "derive_deferred_not_run", "derive_nonclaim_na",
)
EXPECTED_CASES = len(CASE_IDS)
CASES = 0


def check(ok: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not ok:
        raise AssertionError(label)


def rejects(callback, label: str) -> None:
    try:
        callback()
    except Exception:
        check(True, label)
    else:
        check(False, label + " was accepted")


def fixture():
    matrix = parse_matrix_rows_g2((ROOT / cc.MATRIX_PATH).read_text())
    scope = json.loads((ROOT / cc.SCOPE_PATH).read_text())
    bindings = json.loads((ROOT / cc.SOURCE_BINDINGS_PATH).read_text())
    base = cc.BaseFact("11111111-1111-4111-8111-111111111111", "a" * 64, "b" * 64, 8, 2585, "incomplete",
                       dict(cc.v1.derive_matrix_results_g2(matrix, cc.v1.green_gate_results_g2(), receipt_ready=True) and zip([r.row_id for r in matrix.rows], cc.v1.derive_matrix_results_g2(matrix, cc.v1.green_gate_results_g2(), receipt_ready=True))), "c" * 64)
    gates = []
    for spec in cc.GATE_SPECS:
        gates.append(cc.GateFact(spec.gate, spec.mode, spec.profile, spec.cases, 0, spec.terminal,
                                 cc.expected_lanes_for_gate(scope, spec.gate), spec.entry_path, "d" * 64, bindings["binding_set_digest"]))
    source = {"head": "e" * 40, "head_tree_digest": "f" * 64, "tracked_source_digest": "1" * 64,
              "working_tree_drift": [], "binding_set_digest": bindings["binding_set_digest"],
              "candidate_source_digest": bindings["candidate_source_digest"], "implementation_sha256": "2" * 64}
    trusted = cc.TrustedInput(matrix, scope, "33333333-3333-4333-8333-333333333333", "2026-12-25T00:00:00Z", "2026-12-25T00:01:00Z", source, base, tuple(gates))
    return matrix, scope, bindings, trusted


def main() -> int:
    matrix, scope, bindings, trusted = fixture()
    check(cc.EXPECTED_MATRIX_DIGEST == matrix.digest and len(matrix.rows) == 22, "matrix")
    check(len([r for r in scope["rows"] if r["scope"] == "core"]) == 9, "nine core rows")
    check(len([r for r in scope["rows"] if r["requirement"] == "deferred"]) == 4, "four deferred parks")
    check(cc.M8_PATH not in {r["path"] for r in bindings["dependencies"]}, "M8 excluded")
    check(cc.scope_digest(scope) == cc.EXPECTED_SCOPE_DIGEST, "scope pin")
    check(cc.EXPECTED_SOURCE_BINDINGS_DIGEST == bindings["manifest_digest"], "binding pin")
    doc = cc.derive_document(trusted)
    check(doc["assessed_summary"] == {"pass": 9, "partial": 2, "not_run": 4, "not_applicable": 7}, "9/2/4/7 derivation")
    check(doc["base_summary"] == {"pass": 2, "partial": 2, "not_run": 11, "not_applicable": 7}, "base 2/2/11/7")
    check(doc["core_verdict"] == "closed" and doc["integrated_verdict"] == "incomplete", "verdicts")
    check(all(r["assessed_result"] == "not_run" for r in doc["rows"] if r["requirement"] == "deferred"), "deferred not_run")
    check(all(r["assessed_result"] == "not_applicable" for r in doc["rows"] if r["scope"] == "non_claim"), "nonclaims NA")
    check(all(r["assessed_result"] == "partial" for r in doc["rows"] if r["requirement"] == "re_owned"), "successors partial")
    cc.validate_document(doc, trusted)
    cc.validate_document_bytes(cc.canonical_json_bytes(doc), trusted)

    def changed_scope(path, value):
        result = copy.deepcopy(scope)
        target = result
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        return result
    rejects(lambda: cc.validate_scope(changed_scope(("v",), 1), matrix), "scope_shape")
    rejects(lambda: cc.validate_scope(changed_scope(("schema_id",), "v29-g2-core-scope-v1"), matrix), "scope_pin")
    rejects(lambda: cc.validate_scope(changed_scope(("rows",), list(reversed(scope["rows"]))), matrix), "scope_row_order")
    rejects(lambda: cc.validate_scope(changed_scope(("rows", 7, "owner"), ["unknown"]), matrix), "scope_owner")
    rejects(lambda: cc.validate_scope(changed_scope(("rows", 7, "evidence_bindings", 0, "gate"), "g2_upgrade_switch"), matrix), "scope_binding_authorization")
    rejects(lambda: cc.validate_scope(changed_scope(("rows", 7, "evidence_bindings", 0, "lane"), "invented"), matrix), "scope_lane_vocabulary")
    duplicate = copy.deepcopy(scope); duplicate["rows"][7]["evidence_bindings"].append(copy.deepcopy(duplicate["rows"][7]["evidence_bindings"][0]))
    rejects(lambda: cc.validate_scope(duplicate, matrix), "scope_duplicate_binding")
    nc = copy.deepcopy(scope); nc["rows"][0]["evidence_bindings"] = [{"claim_id": nc["rows"][0]["claims"][0]["claim_id"], "gate": "base_pair", "mode": "base", "lane": "base_pair.cleanup_proof"}]
    rejects(lambda: cc.validate_scope(nc, matrix), "scope_nonclaim_credit")
    rejects(lambda: cc.validate_scope(changed_scope(("claim_mappings", 0, "action"), "explicitly_replaced"), matrix), "scope_mapping_replacement")
    rejects(lambda: cc.validate_scope(changed_scope(("m8_disposition",), "silently_skipped"), matrix), "scope_m8_disposition")
    rejects(lambda: cc.validate_scope(changed_scope(("v1_scope_digest",), "0" * 64), matrix), "scope_v1_digest")
    rejects(lambda: cc.validate_scope(changed_scope(("matrix_row_set_digest",), "0" * 64), matrix), "scope_matrix_digest")
    dup = copy.deepcopy(scope); dup["rows"][7]["claims"].append(copy.deepcopy(dup["rows"][7]["claims"][0]))
    rejects(lambda: cc.validate_scope(dup, matrix), "scope_duplicate_claim")
    check(any(r["remaining_conditions"] for r in scope["rows"] if r["requirement"] == "deferred"), "scope_deferred_condition")
    check(len([c for r in scope["rows"] for c in r["claims"] if c["claim_id"].startswith("driver_v2.")]) == 4, "scope_driver_claim")
    rejects(lambda: cc.validate_scope(changed_scope(("rows", 7, "evidence_bindings", 0, "mode"), "live"), matrix), "scope_gate_mode")
    rejects(lambda: cc.validate_scope(changed_scope(("rows", 7, "source_ref"), ["../escape.py#L1"]), matrix), "scope_source_ref")

    driver = cc.SPEC_BY_GATE["m2_driver"]
    rejects(lambda: cc.classify_gate_output(driver, 0, driver.terminal + "\n" + driver.terminal, ()), "terminal_duplicate")
    rejects(lambda: cc.classify_gate_output(driver, 0, driver.terminal + "\n[passed] wrong", ()), "terminal_mixed")
    rejects(lambda: cc.classify_gate_output(driver, 0, "PASS static_cases=128 live_cases=75 mode=live", ()), "terminal_wrong_count")
    rejects(lambda: cc.classify_gate_output(driver, 1, driver.terminal, ()), "terminal_nonzero")
    rejects(lambda: cc.classify_gate_output(driver, 0, driver.terminal + "\ntrailing", ()), "terminal_trailing")
    core = cc.SPEC_BY_GATE["g2_core_matrices"]
    rejects(lambda: cc.classify_gate_output(core, 0, "[lane] CMD-X INCOMPLETE\n" + core.terminal, ("CMD-X",)), "terminal_incomplete_lane")
    good = "\n".join(f"[lane] {x} pass" for x in trusted.gates[-1].lanes) + "\n" + core.terminal
    rejects(lambda: cc.classify_gate_output(core, 0, good.replace(f"[lane] {trusted.gates[-1].lanes[0]} pass\n", "", 1), trusted.gates[-1].lanes), "typed_lane_missing")
    rejects(lambda: cc.classify_gate_output(core, 0, good.replace(core.terminal, "[lane] EXTRA pass\n" + core.terminal), trusted.gates[-1].lanes), "typed_lane_extra")
    rejects(lambda: cc.classify_gate_output(core, 0, good.replace(f"[lane] {trusted.gates[-1].lanes[0]} pass", f"[lane] {trusted.gates[-1].lanes[0]} pass\n[lane] {trusted.gates[-1].lanes[0]} pass", 1), trusted.gates[-1].lanes), "typed_lane_duplicate")
    rejects(lambda: cc.classify_gate_output(core, 0, good.replace(" pass", " PASS", 1), trusted.gates[-1].lanes), "typed_lane_malformed")
    upgrade = cc.SPEC_BY_GATE["g2_upgrade_switch"]
    upgrade_lanes = cc.expected_lanes_for_gate(scope, "g2_upgrade_switch")
    phase = "\n".join(f"[lane] {x} pass" for x in upgrade_lanes)
    upgrade_output = phase + "\n[evidence] m5-upgrade-static lanes=18 static_cases=9\n" + phase + "\n[evidence] m5-upgrade-live scenarios=x applied=1,2,3,4,5,7 live_cases=145\n" + upgrade.terminal
    check(cc.classify_gate_output(upgrade, 0, upgrade_output, upgrade_lanes)[0] == 145, "upgrade_static_live_duplicate_phase")
    rejects(lambda: cc.classify_gate_output(upgrade, 0, upgrade_output.replace("[evidence] m5-upgrade-live", "[lane] U01 pass\n[evidence] m5-upgrade-live", 1), upgrade_lanes), "upgrade_duplicate_within_phase")
    rejects(lambda: cc.classify_gate_output(driver, 0, "[passed] g2-driver-core-v2; live=yes; lanes=4; cleanup=pass", ()), "m2_driver_not_generic")

    def with_base(**changes):
        b = copy.copy(trusted.base)
        return cc.TrustedInput(trusted.matrix, trusted.scope, trusted.run_id, trusted.started_at, trusted.finished_at, trusted.source,
                               cc.BaseFact(**{**b.__dict__, **changes}), trusted.gates)
    rejects(lambda: cc.validate_trusted(with_base(run_id="not-a-uuid")), "base_stale_uuid")
    rejects(lambda: cc.validate_trusted(with_base(receipt_digest="bad", coverage_digest="bad")), "base_pair_swapped")
    rejects(lambda: cc.validate_trusted(with_base(coverage_digest="bad", gate_set_digest="bad")), "base_pair_backlink")
    rejects(lambda: cc.validate_trusted(with_base(case_count=2584)), "base_row_derivation")
    rejects(lambda: cc.validate_trusted(cc.TrustedInput(trusted.matrix, trusted.scope, trusted.run_id, "2026-12-25T00:02:00Z", trusted.finished_at, trusted.source, trusted.base, trusted.gates)), "base_time_window")

    def with_gate(index, **changes):
        gates = list(trusted.gates); old = gates[index]
        gates[index] = cc.GateFact(**{**old.__dict__, **changes})
        return cc.TrustedInput(trusted.matrix, trusted.scope, trusted.run_id, trusted.started_at, trusted.finished_at, trusted.source, trusted.base, tuple(gates))
    rejects(lambda: cc.validate_trusted(with_gate(0, profile="g4")), "gate_profile")
    rejects(lambda: cc.validate_trusted(with_gate(0, cases=4564)), "gate_count")
    rejects(lambda: cc.validate_trusted(with_gate(1, terminal_line=cc.SPEC_BY_GATE["slots"].terminal + "; cleanup=fail")), "gate_cleanup")
    rejects(lambda: cc.validate_trusted(cc.TrustedInput(trusted.matrix, trusted.scope, trusted.run_id, trusted.started_at, trusted.finished_at, trusted.source, trusted.base, tuple(reversed(trusted.gates)))), "gate_order")
    rejects(lambda: cc.validate_trusted(with_gate(0, binding_set_digest="0" * 64)), "gate_source_binding")
    rejects(lambda: cc.validate_trusted(cc.TrustedInput(trusted.matrix, trusted.scope, trusted.run_id, trusted.started_at, trusted.finished_at, {**trusted.source, "working_tree_drift": ["uv.lock"]}, trusted.base, trusted.gates)), "source_drift")
    rejects(lambda: cc.validate_trusted(with_gate(-1, lanes=trusted.gates[-1].lanes[:-1])), "source_shadow")

    def changed_doc(path, value, reseal=False):
        candidate = copy.deepcopy(doc); target = candidate
        for key in path[:-1]: target = target[key]
        target[path[-1]] = value
        if reseal: candidate["document_digest"] = cc.document_digest(candidate)
        return candidate
    rejects(lambda: cc.validate_document(changed_doc(("rows", 7, "assessed_result"), "partial", True), trusted), "document_reseal")
    rejects(lambda: cc.validate_document(changed_doc(("rows", 7, "evidence_refs", 0, "claim_id"), "stolen", True), trusted), "document_cross_claim")
    rejects(lambda: cc.validate_document(changed_doc(("rows", 18, "assessed_result"), "not_applicable", True), trusted), "document_deferred_na")
    rejects(lambda: cc.validate_document(changed_doc(("core_verdict",), "incomplete", True), trusted), "document_core_false_closed")
    rejects(lambda: cc.validate_document(changed_doc(("integrated_verdict",), "closed", True), trusted), "document_integrated_false_closed")
    rejects(lambda: cc.validate_document(changed_doc(("rows", 7, "evidence_refs"), [], True), trusted), "document_removed_ref")
    rejects(lambda: cc.validate_document(changed_doc(("assessed_summary", "pass"), 10, True), trusted), "document_summary")
    raw = cc.canonical_json_bytes(doc).decode()
    rejects(lambda: cc.validate_document_bytes(raw.replace('"v":2', '"v":2,"v":2', 1).encode(), trusted), "document_duplicate_json")
    rejects(lambda: cc.validate_document_bytes(raw.replace('"v":2', '"v":2.0', 1).encode(), trusted), "document_float")
    rejects(lambda: cc.validate_document(changed_doc(("v",), True, True), trusted), "document_bool_int")
    rejects(lambda: cc.validate_document(changed_doc(("run_id",), "secret-token", True), trusted), "document_forbidden_content")
    rejects(lambda: cc.validate_document(changed_doc(("scope_manifest_digest",), "0" * 64, True), trusted), "document_stale_scope")
    # Storage negatives use a fresh UUID-owned directory under the ignored M9
    # scratch root; only that newly created directory is removed afterwards.
    storage = ROOT / cc.CROSS_STORAGE_RELATIVE / ("pure-" + uuid.uuid4().hex)
    storage.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(storage, 0o700)
    payload = cc.canonical_json_bytes(doc)
    try:
        cc._write_private(storage, trusted.run_id, payload, lambda data: None)
        check((storage / (trusted.run_id + "-cross-coverage-v2.json")).stat().st_mode & 0o777 == 0o600, "storage_private")
        rejects(lambda: cc._write_private(storage, trusted.run_id, payload, lambda data: None), "storage_no_clobber")
        bad = storage / (trusted.run_id + "-cross-coverage-v2.json.staging")
        bad.write_bytes(b"owned")
        os.chmod(bad, 0o600)
        rejects(lambda: cc._write_private(storage, trusted.run_id, payload, lambda data: None), "storage_staging_collision")
        check(bad.read_bytes() == b"owned", "staging collision preserves preexisting bytes")
        bad.unlink()
        wrong = storage / ("55555555-5555-4555-8555-555555555555-cross-coverage-v2.json.staging")
        wrong.write_bytes(b"owned")
        os.chmod(wrong, 0o644)
        rejects(lambda: cc._write_private(storage, "55555555-5555-4555-8555-555555555555", payload, lambda data: None), "storage_wrong_mode")
        check(wrong.read_bytes() == b"owned", "wrong-mode staging preserved")
        wrong.unlink()
    finally:
        shutil.rmtree(storage)
    check(CASES >= EXPECTED_CASES, "case count")
    print(f"[passed] v29 g2 cross coverage v2 pure; cases={CASES}; case_ids={len(CASE_IDS)}; negative_matrix=pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
