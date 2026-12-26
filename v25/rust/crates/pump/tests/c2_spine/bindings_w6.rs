use super::{BranchBinding, BranchBindingBasis, CaseBinding};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w6::{case}")
}

fn exact_case(case_id: String, test: &str, extra_required: &[&str]) -> CaseBinding {
    let primary = test_id(test);
    let mut required = vec![primary.clone()];
    for extra in extra_required {
        let extra = if extra.contains("::") {
            (*extra).to_owned()
        } else {
            test_id(extra)
        };
        if !required.contains(&extra) {
            required.push(extra);
        }
    }
    CaseBinding {
        case_id,
        test_id: primary,
        basis: "exact",
        required_test_ids: required,
    }
}

fn split_case(case_id: String, test: &str) -> CaseBinding {
    let primary = test_id(test);
    CaseBinding {
        case_id,
        test_id: primary.clone(),
        basis: "split",
        required_test_ids: vec![primary],
    }
}

fn behavioral_case(case_id: String, test: &str) -> CaseBinding {
    let primary = test_id(test);
    CaseBinding {
        case_id,
        test_id: primary.clone(),
        basis: "behavioral_equivalent",
        required_test_ids: vec![primary],
    }
}

fn branch(
    branch_id: &str,
    test: &str,
    basis: BranchBindingBasis,
    extra_required: &[&str],
) -> BranchBinding {
    let primary = test_id(test);
    let mut required = vec![primary.clone()];
    for extra in extra_required {
        let extra = if extra.contains("::") {
            (*extra).to_owned()
        } else {
            test_id(extra)
        };
        if !required.contains(&extra) {
            required.push(extra);
        }
    }
    BranchBinding {
        branch_id: branch_id.to_owned(),
        test_id: primary,
        basis,
        required_test_ids: required,
    }
}

const CLOCK_JOURNAL: &str = "c2_w6_resume_clock_and_journal_eligibility_table";
const RESUME_SCAN: &str = "c2_w6_resume_recover_prepared_scan_table";
const RESUME_FLOW: &str = "c2_w6_resume_owner_flow_ready_and_replacement_token";
const ORPHAN: &str = "c2_w6_orphan_state_and_recovery_db_table";
const RESUME_PROBES: &str = "c2_w6b_resume_host_only_and_digest_characterization";
const ORPHAN_PROBES: &str = "c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization";
const W16_RESIDUALS: &str = "c2_w16_od3_fail_closed_residuals_and_boundary_inventory";
const SELECTION_EQUIVALENCE: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";

const ENTRIES: [&str; 2] = ["single", "fair"];

const RESUME_SCAN_VARIANTS: [&str; 3] = ["empty", "scope_other", "terminal"];
const RESUME_CLOCK_VARIANTS: [&str; 4] = [
    "remaining_minus1",
    "remaining_equal",
    "remaining_plus1",
    "nonmodel_zero",
];
const RESUME_JOURNAL_VARIANTS: [&str; 2] = ["already_finished", "already_settled"];
const ORPHAN_VARIANTS: [&str; 5] = [
    "empty",
    "scope_mismatch",
    "unknown_effect",
    "interleaved_first_seen",
    "reader_domain_error",
];

fn resume_case_id(entry: &str, variant: &str) -> String {
    format!("C2.RESUME.{entry}_entry_shared_spine.{variant}")
}

fn orphan_case_id(entry: &str, variant: &str) -> String {
    format!("C2.RECONCILE-ORPHAN.{entry}_entry_shared_spine.{variant}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ENTRIES {
        for variant in RESUME_SCAN_VARIANTS {
            rows.push(exact_case(resume_case_id(entry, variant), RESUME_SCAN, &[]));
        }
        for variant in RESUME_CLOCK_VARIANTS {
            rows.push(exact_case(
                resume_case_id(entry, variant),
                CLOCK_JOURNAL,
                &[],
            ));
        }
        for variant in RESUME_JOURNAL_VARIANTS {
            rows.push(exact_case(
                resume_case_id(entry, variant),
                CLOCK_JOURNAL,
                &[],
            ));
        }
        for variant in ORPHAN_VARIANTS {
            rows.push(exact_case(orphan_case_id(entry, variant), ORPHAN, &[]));
        }
        // Oracle W6b split rebinds: these prove only the C2 claim/prepare/
        // execute/settle resume spine after a candidate has been selected.
        // Automatic candidate choice/order, the host_only filter, and C3 fair
        // scheduling input are explicitly outside the claimed port.
        rows.push(split_case(resume_case_id(entry, "ready"), RESUME_FLOW));
        rows.push(split_case(
            resume_case_id(entry, "replacement_token"),
            RESUME_FLOW,
        ));
        rows.push(exact_case(
            orphan_case_id(entry, "settled_filter"),
            ORPHAN_PROBES,
            &[],
        ));
        rows.push(behavioral_case(
            format!("C2.CLAIM.{entry}_entry_shared_spine.effect_id_mismatch"),
            W16_RESIDUALS,
        ));
        rows.push(behavioral_case(
            format!("C2.RESUME.{entry}_entry_shared_spine.digest_mismatch"),
            W16_RESIDUALS,
        ));
    }
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    // _resume_prepared: only scan/filter/terminal/lease branches that are
    // observably represented by Rust journal reconciliation or the ported
    // strict resume lease predicate are bound. Digest comparison, replacement-
    // token matching, missing-prepared corruption, host-only mode, automatic
    // ready-resume selection, and Python internal outcome-shape returns remain
    // unbound.
    for (line, kind, test) in [
        (858, "If", RESUME_SCAN),
        (861, "If", RESUME_SCAN),
        (868, "If", RESUME_SCAN),
        (870, "If", RESUME_SCAN),
        (889, "If", CLOCK_JOURNAL),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_resume_prepared:{line}:{kind}"),
            test,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // _fair_prepared rows are merged-spine evidence only. The required
    // selection-equivalence stub proves identical owner-level ClaimSelection
    // input under single/fair labels; it does not claim a C3 fair scheduler.
    for (line, kind, test) in [
        (575, "If", RESUME_SCAN),
        (579, "If", RESUME_SCAN),
        (585, "If", RESUME_PROBES),
        (586, "Raise", RESUME_PROBES),
        (596, "If", CLOCK_JOURNAL),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_prepared:{line}:{kind}"),
            test,
            BranchBindingBasis::MergedSpine,
            &[SELECTION_EQUIVALENCE],
        ));
    }

    // _orphan_state negative/error filters observable in recover_once.
    for (line, kind) in [(970, "If"), (973, "If"), (975, "If")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_orphan_state:{line}:{kind}"),
            ORPHAN,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // _fair_orphan merged-spine filters that are observable in the merged Rust
    // owner scan. In-flight, settled-filter, lease/manual classification, and
    // tuple return rows remain unbound.
    for (line, kind) in [(504, "If"), (507, "If")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_orphan:{line}:{kind}"),
            ORPHAN,
            BranchBindingBasis::MergedSpine,
            &[SELECTION_EQUIVALENCE],
        ));
    }

    // Entirely unbound in this packet:
    // - all ten _expired_claims branches: no Rust host_effects pagination loop;
    // - _orphan_state 967/978/982: no in-flight recover_once, no remaining-lease
    //   evaluation, and no Python live/expired tuple return surface;
    // - all _fair_close_orphan branches: negative no-close observations are not
    //   sufficient evidence for a missing Rust close-orphan function;
    // - _fair_orphan 501/508/510/512 where the merged Rust scan observably
    //   diverges or lacks the Python return surface;
    // - ready/replacement resume flow branches: their case rows are split-bound
    //   at the explicit-selection spine boundary, but BranchBindingBasis has no
    //   split variant and automatic candidate selection/order remains outside
    //   the port.
}
