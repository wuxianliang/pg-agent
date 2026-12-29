#!/usr/bin/env python3
"""Contract matrix for the G2 M9 successor binding, R/C lane split, and 22 rows.

Pure: reads the published v3 binding, the v3 scope and the candidate tree,
re-enumerates the selector, re-derives every digest, and derives the 22 rows
for the R-only and the R+C gate sets.  No database, no network, no provider.
"""
from __future__ import annotations

import copy
import hashlib
import json
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.g2_cross_coverage as v1
import v29.g2_cross_coverage_v2 as cc
from v29.environment_policy import child_environment

CASES = 0
CASE_IDS: list[str] = []

# Explicit per-row expectation, independent of any module constant.
EXPECTED_RC_ROWS = {
    "G2-NC-01": "not_applicable", "G2-NC-02": "not_applicable", "G2-NC-03": "not_applicable",
    "G2-NC-04": "not_applicable", "G2-NC-05": "not_applicable", "G2-NC-06": "not_applicable",
    "G2-NC-07": "not_applicable",
    "G2-COMMAND-API": "pass", "G2-PIN-COEFFECT": "pass", "G2-INVERSE-TEARDOWN": "pass",
    "G2-EVENT-MODES": "pass", "G2-LIFECYCLE-DEBT": "pass", "G2-SCANNER-DRIVER": "pass",
    "G2-CONCURRENCY-BYPASS": "pass", "G2-RECEIPT-COVERAGE": "pass", "G2-PORT-PROTOCOLS": "pass",
    "G2-PARK-SUCCESSOR-READY": "pass", "G2-PARK-SUCCESSOR-CREATION": "pass",
    "G2-PARK-DELIVERY-COMPLETION": "not_run", "G2-PARK-DEBT-MATRIX": "not_run",
    "G2-PARK-EXTERNAL-INVERSE": "not_run", "G2-PARK-FRESH-INSTALL": "not_run",
}
EXPECTED_R_ONLY_ROWS = {**EXPECTED_RC_ROWS, "G2-PARK-SUCCESSOR-CREATION": "partial"}
# Each deferred park keeps exactly these open conditions; nothing is closed by R or C.
EXPECTED_PARK_CONDITIONS = {
    "G2-PARK-DELIVERY-COMPLETION": [
        "park_delivery_completion.rc_completion_matrix",
        "park_delivery_completion.rc_declaration_authority",
        "park_delivery_completion.rc_terminal_not_delivery",
    ],
    "G2-PARK-DEBT-MATRIX": [
        "park_debt_matrix.rc_outstanding_failure_concurrency_windows",
        "park_debt_matrix.rc_outstanding_kind_state_matrix",
        "park_debt_matrix.rc_outstanding_producer_writers",
    ],
    "G2-PARK-EXTERNAL-INVERSE": [
        "park_external_inverse.rc_crash_windows",
        "park_external_inverse.rc_identity_model",
        "park_external_inverse.rc_transaction_boundary",
    ],
    "G2-PARK-FRESH-INSTALL": [
        "park_fresh_install.rc_admission_policy_approval",
        "park_fresh_install.rc_overlay_execution_binding",
    ],
}


def _tally(rows):
    out = {"pass": 0, "partial": 0, "not_run": 0, "not_applicable": 0}
    for value in rows.values():
        out[value] += 1
    return out





def check(ok: bool, label: str) -> None:
    global CASES
    CASES += 1
    CASE_IDS.append(label)
    if not ok:
        raise AssertionError(label)


def rejects(callback, label: str) -> None:
    try:
        callback()
    except Exception:
        check(True, label)
    else:
        check(False, label + " was accepted")


def git(argv, timeout=120):
    """Runner shaped like the production one: (argv, timeout) -> LocalCommandResult."""
    return v1.run_bounded_process(tuple(argv), cwd=ROOT, env=child_environment()[0], timeout_seconds=timeout)


def git_bytes(argv) -> bytes:
    result = git(tuple(argv))
    if result.exit_code != 0:
        raise SystemExit("git failed: " + " ".join(argv))
    return result.output


PUBLISHED_BINDING_PATH = cc.PUBLISHED_BINDING_PATH


def load_binding():
    return v1.parse_strict_json_bytes((ROOT / cc.SUCCESSOR_BINDING_PATH).read_bytes(), "successor binding")


def load_scope():
    return json.loads((ROOT / cc.SUCCESSOR_SCOPE_PATH).read_text())


def fixture():
    """Trusted input for the two successor plans, built only from published bytes."""
    matrix = cc.parse_matrix_rows_g2((ROOT / cc.MATRIX_PATH).read_text())
    scope = load_scope()
    binding = load_binding()
    base = cc.BaseFact(
        "11111111-1111-4111-8111-111111111111", "a" * 64, "b" * 64, 8, 2585, "incomplete",
        dict(zip([r.row_id for r in matrix.rows],
                 v1.derive_matrix_results_g2(matrix, v1.green_gate_results_g2(), receipt_ready=True))), "c" * 64)
    source = {"head": binding["candidate"]["head"], "head_tree_digest": binding["candidate"]["head_tree_digest"],
              "tracked_source_digest": "1" * 64,
              "working_tree_drift": list(binding["candidate"]["dependency_drift_paths"]),
              "binding_set_digest": binding["binding_set_digest"],
              "candidate_source_digest": binding["candidate_source_digest"], "implementation_sha256": "2" * 64}

    def plan(r_only: bool):
        return cc.successor_run_plan(binding, r_only=r_only)

    def gates(a_plan):
        out = []
        for spec in a_plan.gate_specs:
            entry_sha = ("3" * 64 if spec.gate == cc.M8R_GATE
                         else cc.M8C_SCRIPT_SHA256 if spec.gate == cc.M8C_GATE else "d" * 64)
            out.append(cc.GateFact(spec.gate, spec.mode, spec.profile, spec.cases, 0, spec.terminal,
                                   cc.expected_lanes_for_gate(scope, spec.gate), spec.entry_path,
                                   entry_sha, binding["binding_set_digest"]))
        return tuple(out)

    def trusted(r_only: bool):
        a_plan = plan(r_only)
        return cc.TrustedInput(matrix, scope, "33333333-3333-4333-8333-333333333333",
                               "2026-12-28T00:00:00Z", "2026-12-28T00:30:00Z", source, base,
                               gates(a_plan), a_plan)

    return matrix, scope, binding, trusted


def main() -> int:
    matrix, scope, binding, trusted = fixture()
    current_head = git_bytes(("git", "rev-parse", "HEAD")).decode("ascii").strip()
    if binding["candidate"]["head"] != current_head:
        print(
            "[not_run] v29 g2 successor binding; reason=head_changed; "
            f"binding={cc.SUCCESSOR_BINDING_PATH}; binding_head={binding['candidate']['head']}; "
            f"current_head={current_head}; cases=0"
        )
        return 0

    # ---- 1. frozen v2 pins survive this revision -------------------------
    check(len(matrix.rows) == 22, "matrix_22_rows")
    check(len([r for r in scope["rows"] if r["scope"] == "core"]) == 9, "nine_core_rows")
    check(len([r for r in scope["rows"] if r["requirement"] == "deferred"]) == 4, "four_deferred_parks")
    check(len([r for r in scope["rows"] if r["scope"] == "non_claim"]) == 7, "seven_non_claims")
    v2_scope = v1.parse_strict_json_bytes((ROOT / cc.SCOPE_PATH).read_bytes(), "scope v2")
    check(cc.scope_digest(v2_scope) == cc.EXPECTED_SCOPE_DIGEST, "v2_scope_pin_unchanged")
    check(cc.scope_digest(scope, cc.SCOPE_DOMAIN_V3) == cc.EXPECTED_SCOPE_V3_DIGEST, "v3_scope_pin")
    check(scope["schema_id"] == cc.SCHEMA_ID_SCOPE_V3 and scope["v"] == 3, "v3_scope_identity")
    check(cc.SCHEMA_ID_CROSS_COVERAGE_V3 == "v29-g2-cross-coverage-v3", "v3_result_schema_id")
    check(cc.V2_PLAN.document_schema_id == "v29-g2-cross-coverage-v2", "v2_result_schema_id_restored")
    check(cc.V2_PLAN.scope_schema_id == "v29-g2-core-scope-v2", "v2_scope_schema_id")
    check(cc.scope_digest(scope, cc.SCOPE_DOMAIN_V3) == cc.EXPECTED_SCOPE_V3_DIGEST, "v3_scope_digest_in_v3_domain")
    check(cc.scope_digest(scope, cc.SCOPE_DOMAIN_V2) != cc.EXPECTED_SCOPE_V3_DIGEST, "v3_scope_not_digested_in_v2_domain")
    check(binding["scope_manifest_digest"] == cc.EXPECTED_SCOPE_V3_DIGEST, "binding_records_scope_manifest_digest")
    check(binding["schema_id"] == cc.SUCCESSOR_BINDING_SCHEMA_ID and binding["v"] == 3, "v3_binding_identity")

    # ---- 2. the binding still describes this tree ------------------------
    cc.validate_successor_binding(binding)
    check(True, "binding_structure")
    tracked = cc._git_paths(git_bytes(("git", "ls-files", "-z")))
    dependencies, self_records = cc.enumerate_binding_records(ROOT, tracked, cc.SUCCESSOR_CANDIDATE_SOURCE_PATHS)
    check([dict(r) for r in dependencies] == [dict(r) for r in binding["dependencies"]], "selector_reenumeration")
    check([dict(r) for r in self_records] == [dict(r) for r in binding["candidate_self_records"]], "self_records_reenumeration")
    check(v1.binding_set_digest_from_records(dependencies) == binding["binding_set_digest"], "binding_set_rederived")
    check(v1.candidate_source_digest_from_records(self_records) == binding["candidate_source_digest"], "candidate_digest_rederived")
    check(len(binding["dependencies"]) >= 570, "selector_covers_new_tree")
    dependency_paths = {r["path"]: r["sha256"] for r in dependencies}
    untracked = {r["path"]: r["sha256"] for r in binding["candidate"]["untracked_artifact_records"]}
    m8c_tracked = cc.M8C_ENTRY_PATH in dependency_paths
    m8c_untracked = cc.M8C_ENTRY_PATH in untracked
    check(m8c_tracked != m8c_untracked, "m8c_script_exactly_one_of_tracked_or_untracked")
    if m8c_tracked:
        check(dependency_paths[cc.M8C_ENTRY_PATH] == cc.M8C_SCRIPT_SHA256,
              "m8c_script_bound_as_tracked_dependency")
    else:
        check(untracked[cc.M8C_ENTRY_PATH] == cc.M8C_SCRIPT_SHA256,
              "m8c_script_bound_as_untracked_artifact")
    check(cc.M8R_ENTRY_PATH in {r["path"] for r in dependencies}, "m8r_script_is_tracked_dependency")
    check({r["path"]: r["sha256"] for r in dependencies}[cc.M8R_ENTRY_PATH] == cc.M8R_ENTRY_SHA256, "m8r_script_pin")
    check(cc.SUCCESSOR_SCOPE_PATH in [r["path"] for r in self_records], "v3_scope_is_bound")
    check(cc.SUCCESSOR_BINDING_PATH not in binding["candidate"]["untracked_relevant_paths"],
          "binding_cannot_bind_its_own_bytes")
    check(cc.SOURCE_BINDINGS_PATH not in binding["candidate"]["untracked_relevant_paths"],
          "v2_binding_also_excluded")
    check(cc.candidate_untracked_paths(git) == list(binding["candidate"]["untracked_relevant_paths"]),
          "untracked_inventory_reenumerates")
    # Self-produced artifacts and environment packaging can never invalidate the pin.
    inventory = binding["candidate"]["untracked_relevant_paths"]
    check(cc.A1_DELIVERY_RECORD_PATH not in inventory, "delivery_record_cannot_bind_itself")
    check(cc.CARGO_ENV_PACKAGING_PATH not in inventory, "cargo_packaging_is_not_candidate_input")
    # The exclusions are a function of the published binding path, so re-pointing
    # SUCCESSOR_BINDING_PATH at a new revision cannot forget to exclude it.
    # compare against the frozenset frozen at import: the dev loop re-points the
    # module attribute afterwards, which must not change the published recipe.
    check(cc.CANDIDATE_ARTIFACT_EXCLUSIONS == cc.successor_binding_exclusions(PUBLISHED_BINDING_PATH),
          "exclusion_recipe_matches_current_binding")
    check(PUBLISHED_BINDING_PATH in cc.CANDIDATE_ARTIFACT_EXCLUSIONS, "current_binding_is_excluded")
    check("docs/reviews/v29-g2-source-bindings-v2.json" in cc.CANDIDATE_ARTIFACT_EXCLUSIONS,
          "v2_binding_is_excluded")
    check(cc.CARGO_ENV_PACKAGING_PATH in cc.CANDIDATE_ARTIFACT_EXCLUSIONS, "cargo_packaging_is_excluded")
    check(cc.A1_DELIVERY_RECORD_PATH in cc.CANDIDATE_ARTIFACT_EXCLUSIONS, "delivery_record_is_excluded")
    check(cc.G2_CLOSURE_RESULT_PATH in cc.CANDIDATE_ARTIFACT_EXCLUSIONS, "closure_result_is_excluded")
    check(all(path in cc.CANDIDATE_ARTIFACT_EXCLUSIONS for path in cc.SUCCESSOR_CANDIDATE_SOURCE_PATHS),
          "self_record_paths_are_not_untracked_inputs")
    check(not cc.is_candidate_untracked("docs/reviews/v29-g2-source-bindings-v3-final-r4.json"),
          "predecessor_binding_is_not_candidate_input")
    check(not cc.is_candidate_untracked("v29/tests/.DS_Store"), "ds_store_is_not_candidate_input")
    check(cc.candidate_worktree_drift_paths([
        "docs/reviews/v29-g2-source-bindings-v3-final-r14.json", "v29/README.md"
    ]) == ["v29/README.md"], "binding_artifacts_do_not_change_drift_inventory")
    check(not cc.CANDIDATE_REQUIRED_UNTRACKED, "scope_may_move_between_tracked_and_untracked")
    check(len(cc.CANDIDATE_ARTIFACT_EXCLUSIONS) == 9, "exclusion_set_has_nine_members")
    rejects(lambda: cc.validate_successor_binding({**binding, "candidate": {
        **binding["candidate"], "untracked_relevant_paths": inventory + [cc.CARGO_ENV_PACKAGING_PATH]}}),
        "reject_packaging_promoted_to_candidate_input")
    drift = cc.candidate_worktree_drift_paths(
        cc._git_paths(git_bytes(("git", "diff", "--name-only", "-z", "HEAD", "--", "."))))
    check(drift == list(binding["candidate"]["worktree_drift_paths"]), "candidate_drift_recorded_exactly")
    check(drift, "candidate_records_its_own_tracked_drift")
    dependency_paths = {record["path"] for record in dependencies}
    check([p for p in drift if p in dependency_paths] == list(binding["candidate"]["dependency_drift_paths"]),
          "dependency_drift_derives_from_raw_drift")
    check(set(binding["candidate"]["dependency_drift_paths"]) <= set(drift), "dependency_drift_is_a_subset")

    # ---- 3. predecessors still reproduce their own digests ----------------
    c005 = cc.enumerate_git_revision_records(git, cc.C00581A3_COMMIT)
    check(len(c005) == 265, "c00581a3_selector_count")
    check(v1.binding_set_digest_from_records(c005)
          == "819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03", "c00581a3_digest")
    check(cc.compare_record_sets(dependencies, c005, "c00581a3") == binding["comparison"]["versus_c00581a3"],
          "comparison_vs_c00581a3")
    committed_v2 = cc.read_committed_binding_records(ROOT)
    check(cc.compare_record_sets(dependencies, committed_v2, "b9d0156") == binding["comparison"]["versus_b9d0156"],
          "comparison_vs_b9d0156")

    # ---- 4. R/C lane partition: 32 + 7 = 39, typed and disjoint ----------
    check(len(cc.M8R_LANE_IDS) == 32, "m8r_lane_count")
    check(len(cc.M8C_LANE_IDS) == 7, "m8c_lane_count")
    check(len(set(cc.M8R_LANE_IDS) | set(cc.M8C_LANE_IDS)) == 39, "lane_union_39")
    check(not set(cc.M8R_LANE_IDS) & set(cc.M8C_LANE_IDS), "lane_disjoint")
    check(len([x for x in cc.M8R_LANE_IDS if x.startswith("ready.")]) == 28, "m8r_28_debt_cells")
    check(len({".".join(x.split(".")[1:3]) for x in cc.M8R_LANE_IDS if x.startswith("ready.")}) == 28,
          "m8r_7_kinds_x_4_states")
    check(len([x for x in cc.M8R_LANE_IDS if x.startswith("debt_barrier.")]) == 4, "m8r_4_competition_cells")
    check(len([x for x in cc.M8C_LANE_IDS if x.startswith("dual_steer.")]) == 3, "m8c_3_dual_steer")
    check(len([x for x in cc.M8C_LANE_IDS if x.startswith("steer_order.")]) == 4, "m8c_4_steer_order")
    check(cc.expected_lanes_for_gate(scope, cc.M8R_GATE) == tuple(sorted(cc.M8R_LANE_IDS)), "scope_binds_32_r_lanes")
    check(cc.expected_lanes_for_gate(scope, cc.M8C_GATE) == tuple(sorted(cc.M8C_LANE_IDS)), "scope_binds_7_c_lanes")
    check(cc.validate_lane_partition(cc.M8R_LANE_IDS, cc.M8C_LANE_IDS) is None, "lane_partition_accepts_fixed")
    rejects(lambda: cc.validate_lane_partition(cc.M8R_LANE_IDS, cc.M8R_LANE_IDS[:7]), "reject_c_lanes_are_not_r")
    rejects(lambda: cc.validate_lane_partition(cc.M8R_LANE_IDS[:-1], cc.M8C_LANE_IDS), "reject_r_short_of_32")
    rejects(lambda: cc.validate_lane_partition(cc.M8R_LANE_IDS + cc.M8C_LANE_IDS[:1], cc.M8C_LANE_IDS),
            "reject_c_lane_inside_r")
    rejects(lambda: cc.validate_lane_partition(cc.M8R_LANE_IDS, cc.M8C_LANE_IDS[:-1]), "reject_c_short_of_7")

    # ---- 5. the successor rows bind only their own halves ----------------
    ready_row = [r for r in scope["rows"] if r["row_id"] == "G2-PARK-SUCCESSOR-READY"][0]
    creation_row = [r for r in scope["rows"] if r["row_id"] == "G2-PARK-SUCCESSOR-CREATION"][0]
    check({b["gate"] for b in ready_row["evidence_bindings"]} == {"terminal_barrier", cc.M8R_GATE}, "ready_row_gates")
    check({b["gate"] for b in creation_row["evidence_bindings"]} == {"terminal_barrier", cc.M8C_GATE},
          "creation_row_gates")
    check(len([b for b in ready_row["evidence_bindings"] if b["gate"] == cc.M8R_GATE]) == 32, "ready_row_32_bindings")
    check(len([b for b in creation_row["evidence_bindings"] if b["gate"] == cc.M8C_GATE]) == 7,
          "creation_row_7_bindings")
    check(not [b for b in ready_row["evidence_bindings"] if b["gate"] == cc.M8C_GATE], "ready_row_no_c_binding")
    check(not [b for b in creation_row["evidence_bindings"] if b["gate"] == cc.M8R_GATE], "creation_row_no_r_binding")
    v2_rows = {r["row_id"]: r for r in v2_scope["rows"]}
    changed = [r["row_id"] for r in scope["rows"] if r != v2_rows[r["row_id"]]]
    check(sorted(changed) == ["G2-PARK-SUCCESSOR-CREATION", "G2-PARK-SUCCESSOR-READY"], "only_successor_rows_changed")

    # ---- 6. 22-row derivation against an explicit, independent row table --
    # The expectation is written out per row here on purpose: changing the
    # derivation logic together with a shared constant cannot make this pass.
    rc = cc.derive_document(trusted(False))
    observed = {row["row_id"]: row["assessed_result"] for row in rc["rows"]}
    check(observed == EXPECTED_RC_ROWS, "r_plus_c_row_results")
    check(list(observed) == list(EXPECTED_RC_ROWS), "row_order_is_matrix_order")
    check(rc["assessed_summary"] == _tally(EXPECTED_RC_ROWS), "r_plus_c_summary_from_table")
    check(rc["core_verdict"] == "closed", "r_plus_c_core_closed")
    check(rc["integrated_verdict"] == "incomplete", "r_plus_c_integrated_incomplete")
    check(len(rc["gates"]) == 18, "eighteen_gates_recorded")
    refs = {row["row_id"]: len(row["evidence_refs"]) for row in rc["rows"]}
    check(refs["G2-PARK-SUCCESSOR-READY"] == 35, "ready_row_ref_count")
    check(refs["G2-PARK-SUCCESSOR-CREATION"] == 10, "creation_row_ref_count")
    check({row["row_id"]: sorted(row["remaining_condition_ids"]) for row in rc["rows"] if row["assessed_result"] == "not_run"}
          == EXPECTED_PARK_CONDITIONS, "parks_keep_their_conditions")
    check(all(row["unmet_claim_ids"] for row in rc["rows"] if row["assessed_result"] == "not_run"), "parks_keep_unmet")
    check(all(not row["evidence_refs"] for row in rc["rows"] if row["scope"] == "non_claim"), "non_claims_carry_no_refs")

    r_only = cc.derive_document(trusted(True))
    check({row["row_id"]: row["assessed_result"] for row in r_only["rows"]} == EXPECTED_R_ONLY_ROWS,
          "r_only_row_results")
    check([row["row_id"] for row in r_only["rows"] if row["assessed_result"] == "partial"]
          == ["G2-PARK-SUCCESSOR-CREATION"], "r_only_leaves_creation_partial")
    check(len(r_only["gates"]) == 17, "seventeen_gates_recorded_r_only")
    check(rc["document_digest"] != r_only["document_digest"], "r_and_rc_documents_differ")

    # ---- 6b. digests recomputed from raw records, not from the document --
    check(cc.scope_digest(scope, cc.SCOPE_DOMAIN_V3) == v1.domain_digest_value_g2(cc.SCOPE_DOMAIN_V3, scope),
          "scope_digest_recomputed")
    check(rc["scope_manifest_digest"] == cc.scope_digest(scope, cc.SCOPE_DOMAIN_V3),
          "document_echoes_scope_digest")
    check(v1.binding_set_digest_from_records(dependencies) == rc["source"]["binding_set_digest"],
          "binding_set_recomputed")
    check(v1.candidate_source_digest_from_records(self_records) == rc["source"]["candidate_source_digest"],
          "candidate_digest_recomputed")
    sample = [g for g in rc["gates"] if g["gate"] == cc.M8R_GATE][0]
    check(sample["terminal_digest"] == cc.terminal_digest(cc.M8R_GATE, "live", "g4r", cc.M8R_TERMINAL),
          "terminal_digest_recomputed")
    check(sample["lane_digest"] == cc.lanes_digest(tuple(sorted(cc.M8R_LANE_IDS))), "lane_digest_recomputed")
    check(rc["document_digest"] == cc.document_digest({**rc, "document_digest": "0" * 64}, cc.CROSS_DOMAIN_V3),
          "document_digest_recomputed")
    check(rc["schema_id"] == cc.SCHEMA_ID_CROSS_COVERAGE_V3, "result_schema_is_v3")
    check(r_only["schema_id"] == cc.SCHEMA_ID_CROSS_COVERAGE_V3, "r_only_result_schema_is_v3")

    # ---- 7. negatives on the published binding ---------------------------
    rejects(lambda: cc.validate_successor_binding({**binding, "schema_id": "v29-g2-source-bindings-v2"}),
            "reject_wrong_schema")
    rejects(lambda: cc.validate_successor_binding({**binding, "v": 2}), "reject_wrong_version")
    rejects(lambda: cc.validate_successor_binding({**binding, "binding_set_digest": "0" * 64}),
            "reject_binding_digest")
    rejects(lambda: cc.validate_successor_binding({**binding, "manifest_digest": "0" * 64}), "reject_manifest_digest")
    tampered = copy.deepcopy(binding)
    tampered["dependencies"][0]["sha256"] = "1" * 64
    rejects(lambda: cc.validate_successor_binding(tampered), "reject_tampered_dependency")
    reordered = copy.deepcopy(binding)
    reordered["dependencies"] = list(reversed(reordered["dependencies"]))
    rejects(lambda: cc.validate_successor_binding(reordered), "reject_reordered_dependencies")
    dropped = copy.deepcopy(binding)
    dropped["dependencies"] = dropped["dependencies"][1:]
    rejects(lambda: cc.validate_successor_binding(dropped), "reject_dropped_dependency")
    extra = copy.deepcopy(binding)
    extra["dependencies"] = sorted(extra["dependencies"] + [{
        "path": "v29/g2_cross_coverage_v1_absent.json", "type": "file", "mode": "0o644", "size": 1,
        "sha256": "2" * 64}], key=lambda record: record["path"])
    rejects(lambda: cc.validate_successor_binding(extra), "reject_unselected_extra_dependency")
    mode_swapped = copy.deepcopy(binding)
    mode_swapped["dependencies"][0]["mode"] = "0o600"
    rejects(lambda: cc.validate_successor_binding(mode_swapped), "reject_mode_tamper")
    bad_audit = copy.deepcopy(binding)
    bad_audit["mode_audit"]["differ_count"] += 1
    rejects(lambda: cc.validate_successor_binding(bad_audit), "reject_mode_audit_count")
    bad_self = copy.deepcopy(binding)
    bad_self["candidate_self_records"] = list(reversed(bad_self["candidate_self_records"]))
    rejects(lambda: cc.validate_successor_binding(bad_self), "reject_self_record_order")
    bad_scope_self = copy.deepcopy(binding)
    bad_scope_self["candidate_self_records"] = [r for r in bad_scope_self["candidate_self_records"]
                                                if r["path"] != cc.SUCCESSOR_SCOPE_PATH]
    rejects(lambda: cc.validate_successor_binding(bad_scope_self), "reject_scope_record_dropped")
    rejects(lambda: cc.validate_successor_binding({**binding, "selector": {
        **binding["selector"], "prefixes": binding["selector"]["prefixes"] + ["docs/reviews/"]}}),
        "reject_selector_echo_drift")

    # ---- 8. source drift and candidate drift are surfaced ---------------
    c005_ref = cc.enumerate_git_revision_records(git, cc.C00581A3_COMMIT)
    b9_ref = cc.read_committed_binding_records(ROOT)

    def refreshed(document):
        return cc.refresh_successor_binding(document, dependencies, self_records, cc.git_tree_modes(git),
                                            c005_ref, b9_ref)

    rebuilt, drift_paths = refreshed(binding)
    check(drift_paths == [], "refresh_reports_no_drift")
    # with the real predecessors the rebuild is byte-identical, so the manifest
    # is a real fingerprint and not a block of empty reference data
    check(rebuilt["manifest_digest"] == binding["manifest_digest"], "refresh_rebuilds_identical_manifest")
    check(rebuilt["predecessors"] == binding["predecessors"], "refresh_keeps_predecessors")
    check(rebuilt["comparison"] == binding["comparison"], "refresh_keeps_comparison")
    # refresh rebuilds without the c00581a3 reference set, so compare the record-derived digests.
    check(rebuilt["binding_set_digest"] == binding["binding_set_digest"], "refresh_binding_set_idempotent")
    moved = copy.deepcopy(binding)
    moved["dependencies"][5]["size"] += 1
    check(refreshed(moved)[1] != [], "refresh_detects_dependency_drift")
    moved_self = copy.deepcopy(binding)
    moved_self["candidate_self_records"][-1]["sha256"] = "4" * 64
    check(refreshed(moved_self)[1] != [], "refresh_detects_self_record_drift")
    # an empty predecessor set must NOT be able to masquerade as the same manifest
    empty_refs = cc.refresh_successor_binding(binding, dependencies, self_records, cc.git_tree_modes(git), (), ())
    check(empty_refs[0]["manifest_digest"] != binding["manifest_digest"], "empty_predecessors_change_manifest")

    def drifted_trusted(**changes):
        base_trusted = trusted(False)
        source = {**base_trusted.source, **changes}
        return cc.TrustedInput(base_trusted.matrix, base_trusted.scope, base_trusted.run_id,
                               base_trusted.started_at, base_trusted.finished_at, source,
                               base_trusted.base, base_trusted.gates, base_trusted.plan)

    # exact recorded drift: neither a missing nor an extra dependency may pass
    rejects(lambda: cc.validate_trusted(drifted_trusted(working_tree_drift=[])), "reject_empty_drift")
    check(cc.validate_trusted(drifted_trusted(
        working_tree_drift=list(binding["candidate"]["dependency_drift_paths"]))) is None,
        "accept_exact_recorded_dependency_drift")
    rejects(lambda: cc.validate_trusted(drifted_trusted(
        working_tree_drift=list(binding["candidate"]["dependency_drift_paths"]) + ["v29/cordis/schema_v2.sql"])),
        "reject_unrecorded_dependency_drift")
    rejects(lambda: cc.validate_trusted(drifted_trusted(
        working_tree_drift=list(binding["candidate"]["dependency_drift_paths"])[:-1])),
        "reject_missing_recorded_dependency_drift")
    rejects(lambda: cc.validate_trusted(drifted_trusted(
        working_tree_drift=list(binding["candidate"]["worktree_drift_paths"]))),
        "reject_raw_worktree_drift_as_dependency_drift")
    rejects(lambda: cc.validate_trusted(drifted_trusted(candidate_source_digest="5" * 64)),
            "reject_candidate_digest_drift")
    rejects(lambda: cc.validate_trusted(drifted_trusted(binding_set_digest="6" * 64)), "reject_binding_set_drift")

    # ---- 9. static-as-live, cross-C theft, wrong profile, cleanup ------
    spec_r = cc.SUCCESSOR_SPEC_BY_GATE[cc.M8R_GATE]
    spec_c = cc.SUCCESSOR_SPEC_BY_GATE[cc.M8C_GATE]
    check((spec_r.profile, spec_r.cases, spec_r.live) == ("g4r", 32, True), "m8r_spec_identity")
    check((spec_c.profile, spec_c.cases, spec_c.live) == ("g4r", 7, True), "m8c_spec_identity")
    check(spec_c.tracked_entry is False and spec_r.tracked_entry is True, "entry_tracking_flags")
    good_r = "".join(f"[lane] {lane} pass\n" for lane in cc.M8R_LANE_IDS) + cc.M8R_TERMINAL
    check(cc.classify_gate_output(spec_r, 0, good_r, cc.expected_lanes_for_gate(scope, cc.M8R_GATE))
          == (32, cc.M8R_TERMINAL), "m8r_terminal_accepts")
    # a perfect terminal with a non-zero exit is still a failure: the runner must
    # feed the real exit code, which these negatives pin from both sides.
    rejects(lambda: cc.classify_gate_output(spec_r, 1, good_r, cc.expected_lanes_for_gate(scope, cc.M8R_GATE)),
            "reject_r_terminal_with_nonzero_exit")
    good_c_exit = "".join(f"[lane] {lane} pass\n" for lane in cc.M8C_LANE_IDS) + cc.M8C_TERMINAL
    rejects(lambda: cc.classify_gate_output(spec_c, 2, good_c_exit,
                                            cc.expected_lanes_for_gate(scope, cc.M8C_GATE)),
            "reject_c_terminal_with_nonzero_exit")
    rejects(lambda: cc.classify_gate_output(spec_r, 0, cc.M8R_STATIC_TERMINAL,
                                            cc.expected_lanes_for_gate(scope, cc.M8R_GATE)), "reject_static_as_live_r")
    rejects(lambda: cc.classify_gate_output(spec_r, 0, good_r.replace("lanes=32", "lanes=28"),
                                            cc.expected_lanes_for_gate(scope, cc.M8R_GATE)),
            "reject_r_wrong_lane_denominator")
    rejects(lambda: cc.classify_gate_output(spec_r, 0, good_r.replace("cleanup=pass", "cleanup=fail"),
                                            cc.expected_lanes_for_gate(scope, cc.M8R_GATE)), "reject_r_cleanup_fail")
    rejects(lambda: cc.classify_gate_output(spec_r, 0, good_r.replace("[lane] ready.delivery.open pass\n", ""),
                                            cc.expected_lanes_for_gate(scope, cc.M8R_GATE)), "reject_r_missing_lane")
    rejects(lambda: cc.classify_gate_output(spec_r, 0, good_r + "[lane] dual_steer.different_keys pass\n",
                                            cc.expected_lanes_for_gate(scope, cc.M8R_GATE)),
            "reject_c_marker_inside_r_gate")
    good_c = "".join(f"[lane] {lane} pass\n" for lane in cc.M8C_LANE_IDS) + cc.M8C_TERMINAL
    check(cc.classify_gate_output(spec_c, 0, good_c, cc.expected_lanes_for_gate(scope, cc.M8C_GATE))
          == (7, cc.M8C_TERMINAL), "m8c_terminal_accepts")
    rejects(lambda: cc.classify_gate_output(spec_c, 0, cc.M8C_STATIC_TERMINAL,
                                            cc.expected_lanes_for_gate(scope, cc.M8C_GATE)),
            "reject_static_as_live_c")
    rejects(lambda: cc.classify_gate_output(spec_c, 0, good_c.replace("cleanup=pass", "cleanup=fail"),
                                            cc.expected_lanes_for_gate(scope, cc.M8C_GATE)), "reject_c_cleanup_fail")
    rejects(lambda: cc.classify_gate_output(spec_c, 0, good_c + "[lane] ready.delivery.open pass\n",
                                            cc.expected_lanes_for_gate(scope, cc.M8C_GATE)),
            "reject_r_marker_inside_c_gate")

    good_c_full = (good_c.rstrip("\n") + "\n" + cc.M8C_EVIDENCE_LINE + "\n" + cc.M8C_TERMINAL + "\n")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full.replace("checks=868", "checks=867")),
            "reject_m8c_check_count")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full.replace("static_cases=56", "static_cases=0")),
            "reject_m8c_static_case_count")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full.replace("clusters_created=1", "clusters_created=2")),
            "reject_m8c_two_clusters")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full.replace("clusters_destroyed=1", "clusters_destroyed=0")),
            "reject_m8c_missing_destroy")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full.replace("cleanup=pass", "cleanup=fail")),
            "reject_m8c_cleanup_fail")
    rejects(lambda: cc.assert_m8c_evidence(good_c), "reject_m8c_missing_evidence_line")
    rejects(lambda: cc.assert_m8c_evidence(good_c_full + cc.M8C_EVIDENCE_LINE + "\n"),
            "reject_m8c_duplicate_evidence_line")
    check(cc.assert_m8c_evidence(good_c_full) is None, "m8c_evidence_accepts")
    check(cc.assert_m8c_static_terminal(cc.M8C_STATIC_TERMINAL + "\n") is None, "m8c_static_accepts")
    rejects(lambda: cc.assert_m8c_static_terminal(cc.M8C_STATIC_TERMINAL + "\n[lane] dual_steer.different_keys pass\n"),
            "reject_m8c_static_with_lane")
    rejects(lambda: cc.assert_m8c_script_bytes((ROOT / cc.M8C_ENTRY_PATH).read_bytes() + b"\n# drift\n"),
            "reject_m8c_script_byte_drift")
    check(cc.assert_m8c_script_bytes((ROOT / cc.M8C_ENTRY_PATH).read_bytes()) is None, "m8c_script_bytes_accept")

    # --- C1: the production chain is verified against v29.migrations, not the declaration
    check(cc.assert_m8c_production_chain() is None, "m8c_production_chain_accepts")
    saved_applied, saved_profile = cc.M8C_APPLIED, cc.M8C_PROFILE
    try:
        cc.M8C_APPLIED = tuple(sorted(set(saved_applied) - {13}))
        rejects(lambda: cc.assert_m8c_production_chain(), "reject_m8c_applied_chain_drift")
        cc.M8C_APPLIED = saved_applied
        cc.M8C_PROFILE = "g4v2"
        rejects(lambda: cc.assert_m8c_production_chain(), "reject_m8c_profile_not_production")
    finally:
        cc.M8C_APPLIED, cc.M8C_PROFILE = saved_applied, saved_profile
    check(cc.assert_m8c_production_chain() is None, "m8c_production_chain_restored")
    rejects(lambda: cc.assert_m8c_script_identity(
        (ROOT / cc.M8C_ENTRY_PATH).read_bytes().replace(b'a2-m8c-fresh', b'a2-m8c-other')),
        "reject_m8c_cluster_label_drift")
    rejects(lambda: cc.assert_m8c_script_identity(
        (ROOT / cc.M8C_ENTRY_PATH).read_bytes().replace(b'g2-m8c-successor-creation', b'g2-m8c-other')),
        "reject_m8c_gate_label_drift")

    declared = {
        "entry_path": cc.M8C_ENTRY_PATH,
        "argv": cc.PYTHON_INTERNAL + " " + cc.M8C_ENTRY_PATH + " --live",
        "terminal": cc.M8C_TERMINAL, "static_terminal": cc.M8C_STATIC_TERMINAL, "profile": cc.M8C_PROFILE,
        "applied": list(cc.M8C_APPLIED), "checks": cc.M8C_CHECKS, "static_cases": cc.M8C_STATIC_CASES,
        "atomicity_subtest": cc.M8C_ATOMICITY_SUBTEST, "cluster_label": cc.M8C_CLUSTER_LABEL,
        "script_sha256": cc.M8C_SCRIPT_SHA256, "lanes": list(cc.M8C_LANE_IDS),
    }
    check(cc.validate_m8c_declaration(declared) is None, "m8c_declaration_accepts")
    rejects(lambda: cc.validate_m8c_declaration({**declared, "lanes": list(cc.M8C_LANE_IDS) + ["ready.delivery.open"]}),
            "reject_m8c_borrowing_ready_lane")
    rejects(lambda: cc.validate_m8c_declaration({**declared, "checks": 867}), "reject_m8c_count_drift")
    rejects(lambda: cc.validate_m8c_declaration({**declared, "profile": "g4v2"}), "reject_m8c_profile_drift")
    rejects(lambda: cc.validate_m8c_declaration({**declared, "terminal": cc.M8C_STATIC_TERMINAL}),
            "reject_m8c_static_as_live")
    rejects(lambda: cc.validate_m8c_declaration({**declared, "argv": "python2 " + cc.M8C_ENTRY_PATH + " --live"}),
            "reject_m8c_argv_drift")

    # ---- 10. gate profile/terminal/count tampering breaks the derivation
    def retimed(index: int, **changes):
        base_trusted = trusted(False)
        gates = list(base_trusted.gates)
        gates[index] = cc.GateFact(**{**gates[index].__dict__, **changes})
        return cc.TrustedInput(base_trusted.matrix, base_trusted.scope, base_trusted.run_id,
                               base_trusted.started_at, base_trusted.finished_at, base_trusted.source,
                               base_trusted.base, tuple(gates), base_trusted.plan)

    r_index = list(cc.SUCCESSOR_GATE_SPECS).index(spec_r)
    c_index = list(cc.SUCCESSOR_GATE_SPECS).index(spec_c)
    rejects(lambda: cc.validate_trusted(retimed(r_index, profile="g4v2")), "reject_r_wrong_profile")
    rejects(lambda: cc.validate_trusted(retimed(c_index, profile="g4v2")), "reject_c_wrong_profile")
    rejects(lambda: cc.validate_trusted(retimed(r_index, cases=28)), "reject_r_case_count_drift")
    rejects(lambda: cc.validate_trusted(retimed(c_index, terminal_line=cc.M8C_STATIC_TERMINAL)),
            "reject_c_static_terminal_in_facts")
    rejects(lambda: cc.validate_trusted(retimed(r_index, lanes=tuple(sorted(cc.M8R_LANE_IDS))[:31])),
            "reject_r_lane_shortfall")
    rejects(lambda: cc.validate_trusted(retimed(r_index, binding_set_digest="7" * 64)), "reject_gate_binding_drift")
    # The successor gates carry their own entry pins: an R fact cannot borrow the M8-C script digest.
    check(cc.validate_trusted(retimed(r_index)) is None, "accept_r_fact_as_recorded")
    rejects(lambda: cc.validate_trusted(retimed(r_index, entry_sha256=cc.M8C_SCRIPT_SHA256,
                                                entry_path=cc.M8C_ENTRY_PATH)),
            "reject_r_entry_from_c")
    rejects(lambda: cc.derive_document(trusted(False).__class__(
        trusted(False).matrix, trusted(False).scope, trusted(False).run_id, trusted(False).started_at,
        trusted(False).finished_at, trusted(False).source, trusted(False).base,
        tuple(g for g in trusted(False).gates if g.gate != cc.M8C_GATE), successor_run_plan_rc())),
        "reject_r_c_plan_without_c_gate")

    # the superseded v3 binding is history: it must stay byte-identical and unread by the runner
    check(cc.SUPERSEDED_SUCCESSOR_BINDING_PATH != cc.SUCCESSOR_BINDING_PATH, "superseded_path_is_distinct")
    superseded = ROOT / cc.SUPERSEDED_SUCCESSOR_BINDING_PATH
    check(superseded.is_file(), "superseded_binding_retained")
    check(cc.SUPERSEDED_SUCCESSOR_BINDING_PATH not in cc.CANDIDATE_ARTIFACT_EXCLUSIONS,
          "superseded_binding_is_not_excluded_from_history")
    # --- C2: real untracked TOCTOU. The guard reads bytes, so a size-preserving
    # rewrite of scope v3 must be caught even though the path list is unchanged.
    scope_bytes = (ROOT / cc.SUCCESSOR_SCOPE_PATH).read_bytes()
    tampered = scope_bytes.replace(b'"v": 3', b'"v": 4', 1)
    check(len(tampered) == len(scope_bytes), "tamper_is_size_preserving")
    check(tampered != scope_bytes, "tamper_changes_bytes")
    scratch_copy = ROOT / "v29/.scratch/toc-tou-scope.json"
    scratch_copy.parent.mkdir(parents=True, exist_ok=True)
    try:
        scratch_copy.write_bytes(scope_bytes)
        check(cc.untracked_artifact_record(ROOT, "v29/.scratch/toc-tou-scope.json")["size"] == len(scope_bytes),
              "toc_record_reads_size")
        scratch_copy.write_bytes(tampered)
        after = cc.untracked_artifact_record(ROOT, "v29/.scratch/toc-tou-scope.json")
        check(after["sha256"] != hashlib.sha256(scope_bytes).hexdigest(), "toc_record_detects_rewrite")
        check(after["size"] == len(scope_bytes), "toc_rewrite_is_size_preserving")
    finally:
        scratch_copy.unlink(missing_ok=True)

    def tampered_untracked(**changes):
        current = copy.deepcopy(binding)
        current["candidate"]["untracked_artifact_records"][0].update(changes)
        return current

    rejects(lambda: cc.validate_successor_binding(tampered_untracked(size=1)), "reject_untracked_size_tamper")
    rejects(lambda: cc.validate_successor_binding(tampered_untracked(sha256="9" * 64)),
            "reject_untracked_digest_tamper")
    rejects(lambda: cc.validate_successor_binding(tampered_untracked(type="link")),
            "reject_untracked_type_tamper")

    # --- untracked scope: only G2 candidate paths, everything else is left out
    check(all(cc.is_candidate_untracked(p) for p in binding["candidate"]["untracked_relevant_paths"]),
          "inventory_paths_are_in_scope")
    for outsider in (".egm/state.json", "docs/reviews/v29-g5-note.md", "v29/runtime/scratch.txt",
                     "notes/random.md", "v24/ui/app.py"):
        check(not cc.is_candidate_untracked(outsider), "out_of_scope_excluded:" + outsider)
    for insider in ("v29/tests/anything.py", "docs/reviews/v29-g2-x.json",
                    "docs/reviews/v29-a1-x.md", "docs/reviews/v29-a2-x.md"):
        check(cc.is_candidate_untracked(insider), "in_scope_admitted:" + insider)

    # --- C3: v1_scope_digest is recomputed from the real v1 manifest
    v1_scope = v1.parse_strict_json_bytes((ROOT / cc.SCOPE_V1_PATH).read_bytes(), "scope v1")
    check(v1.domain_digest_value_g2(v1.SCOPE_DOMAIN_V1, v1_scope) == scope["v1_scope_digest"],
          "v1_scope_digest_recomputed")
    rejects(lambda: cc.validate_scope({**scope, "v1_scope_digest": "0" * 64}, matrix,
                                      cc.successor_scope_plan()), "reject_v1_scope_digest")

    # --- C4: result schema id is part of the document contract
    rejects(lambda: cc.validate_document({**rc, "schema_id": cc.SCHEMA_ID_SCOPE_V3}, trusted(False)),
            "reject_result_schema_is_scope_schema")
    rejects(lambda: cc.validate_document({**rc, "schema_id": "v29-g2-cross-coverage-v2"}, trusted(False)),
            "reject_result_schema_v2_in_v3_run")
    check(cc.validate_document(rc, trusted(False)) is None, "result_schema_v3_accepts")

    # --- structure errors are not swallowed by the evidence handler
    check(issubclass(v1.G2CrossStructureError, v1.G2EvidenceError), "structure_is_an_evidence_subclass")
    import inspect
    source = inspect.getsource(cc.run_successor_cli)
    check(source.index("except v1.G2CrossStructureError") < source.index("except v1.G2EvidenceError"),
          "structure_handler_precedes_evidence_handler")
    emit_source = inspect.getsource(cc.emit_successor_binding_cli)
    check(emit_source.index("except v1.G2CrossStructureError") < emit_source.index("except v1.G2EvidenceError"),
          "emit_structure_handler_precedes_evidence_handler")

    # --- atomic binding publish: staging + readback, existing file never clobbered
    import tempfile
    with tempfile.TemporaryDirectory(dir=ROOT / "v29/.scratch") as tmp:
        target = Path(tmp) / "binding.json"
        cc.write_successor_binding(target, binding)
        check(target.read_bytes() == cc.canonical_json_bytes(binding), "binding_publish_writes_canonical_bytes")
        check(stat.S_IMODE(target.stat().st_mode) == 0o600, "binding_publish_is_0600")
        check(not (Path(tmp) / "binding.json.staging").exists(), "binding_publish_leaves_no_staging")
        rejects(lambda: cc.write_successor_binding(target, binding), "binding_publish_never_clobbers")
        check(target.read_bytes() == cc.canonical_json_bytes(binding), "binding_publish_keeps_original_bytes")

    check(CASES >= 90, "case floor")
    print(f"[passed] v29 g2 successor binding; cases={CASES}; binding=" + cc.SUCCESSOR_BINDING_PATH
          + f"; deps={len(binding['dependencies'])}; r_lanes=32; c_lanes=7; r_plus_c=11/0/4/7; r_only=10/1/4/7")
    return 0


def successor_run_plan_rc():
    return cc.successor_run_plan(load_binding(), r_only=False)


if __name__ == "__main__":
    raise SystemExit(main())
