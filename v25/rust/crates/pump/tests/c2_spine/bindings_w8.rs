use super::{BranchBinding, BranchBindingBasis, CaseBinding};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w8::{case}")
}

fn case_binding(
    case_id: String,
    test: &str,
    basis: &'static str,
    extra_required: &[&str],
) -> CaseBinding {
    let primary = if test.contains("::") {
        test.to_owned()
    } else {
        test_id(test)
    };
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
        basis,
        required_test_ids: required,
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

const TOKEN_TABLE: &str = "c2_w8_token_reconcile_decision_table_exact_named_conditions";
const TOKEN_RECOVERY: &str = "c2_w8_token_reconcile_owner_flow_and_settle_response_table";
const ERROR_FLOW: &str = "c2_w8_error_owner_flow_classification_and_stop_table";
const W8B_TOKEN: &str = "c2_w8b_token_settle_response_waiver_and_divergence_table";
const W8B_MARKER: &str = "c2_w8b_settlement_marker_duplicate_public_recovery_probe";
const SELECTION_EQUIVALENCE: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const JOURNAL_WRITE_STOP: &str = "c2_spine::cases_red_falsifiers::journal_append_write_failure_dispatch_finished_conserves_debt_before_settle";
const JOURNAL_FSYNC_STOP: &str = "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_dispatch_finished_conserves_debt_before_settle";
const DB_COMMIT_UNCERTAIN: &str = "c2_spine::cases_red_falsifiers::settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey";

const ENTRIES: [&str; 2] = ["single", "fair"];
const TOKEN_DECISION_VARIANTS: [&str; 6] = [
    "unchanged_claim",
    "attempt_changed",
    "fence_changed",
    "owner_changed",
    "terminal_equal",
    "terminal_different",
];
const TOKEN_SETTLE_ERROR_VARIANTS: [&str; 2] = ["receipt_conflict", "stale_claim"];

fn token_case_id(entry: &str, variant: &str) -> String {
    format!("C2.TOKEN.{entry}_entry_shared_spine.{variant}")
}

fn error_case_id(entry: &str, variant: &str) -> String {
    format!("C2.ERROR.{entry}_entry_shared_spine.{variant}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ENTRIES {
        for variant in TOKEN_DECISION_VARIANTS {
            rows.push(case_binding(
                token_case_id(entry, variant),
                TOKEN_RECOVERY,
                "exact",
                &[TOKEN_TABLE],
            ));
        }
        for variant in TOKEN_SETTLE_ERROR_VARIANTS {
            rows.push(case_binding(
                token_case_id(entry, variant),
                TOKEN_RECOVERY,
                "exact",
                &[],
            ));
        }

        rows.push(case_binding(
            error_case_id(entry, "build_known"),
            ERROR_FLOW,
            "exact",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "send_rejected_proven"),
            ERROR_FLOW,
            "behavior_equivalence",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "send_uncertain"),
            ERROR_FLOW,
            "exact",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "owner_invariant"),
            ERROR_FLOW,
            "exact",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "task_panic"),
            ERROR_FLOW,
            "behavior_equivalence",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "late_duplicate_facts"),
            ERROR_FLOW,
            "behavior_equivalence",
            &[],
        ));
        rows.push(case_binding(
            error_case_id(entry, "journal_OSError"),
            JOURNAL_WRITE_STOP,
            "exact",
            &[JOURNAL_FSYNC_STOP],
        ));
        rows.push(case_binding(
            error_case_id(entry, "db_commit_uncertain"),
            DB_COMMIT_UNCERTAIN,
            "exact",
            &[],
        ));
    }

    // A domain settle error is exact only for the single-entry worker. The
    // three owner-authorized OD-8 rows (single settle_replay, single
    // malformed_response, and fair domain_error) are deliberately not plain
    // behavior-equivalence bindings here: W0micro3b migrates them to the
    // owner-ruling sidecar as waived stricter-Rust rows anchored to W8B_TOKEN.
    rows.push(case_binding(
        token_case_id("single", "domain_error"),
        TOKEN_RECOVERY,
        "exact",
        &[],
    ));

    // W15 case-level no-mutation closure: the public recovery path filters an
    // already-settled effect before reconciliation, performs zero ReadEffect or
    // Settle operations, and appends zero additional settlement markers even
    // when duplicate valid markers were seeded outside the owner path.  This
    // closes only the case rows' externally visible behavior.  The internal
    // _record_settlement guard arm remains unbound below.
    rows.push(case_binding(
        token_case_id("single", "settlement_marker_duplicate"),
        W8B_MARKER,
        "behavior_equivalence",
        &[],
    ));
    rows.push(case_binding(
        token_case_id("fair", "settlement_marker_duplicate"),
        W8B_MARKER,
        "merged_spine",
        &[],
    ));

    // Deliberately unbound in this packet:
    // - TOKEN fair settle_replay and fair malformed_response.  W15 proves the
    //   missing-disposition malformed rejection edge without mutation, but the
    //   case rows remain mixed-direction divergent: strict replay is accepted
    //   by Python fair and rejected by Rust, while a committed malformed
    //   missing-effect-id response is accepted by Rust and rejected by Python.
    // - ERROR build_unknown_presend, send_ValueError, bad_return, and
    //   interpret_ValueError. OD-5 task_panic and late_duplicate_facts are
    //   bound to the gate-fake behavioral evidence above.
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    // Single-entry _reconcile branches whose exact input conditions are
    // observable through recover_once owner-flow evidence. In-flight recovery
    // is sealed away by the typestate API, missing-finish pending settlement is
    // journal-inconsistent, and both remain unbound rather than type-closed.
    for (line, kind) in [
        (909, "If"),
        (912, "If"),
        (919, "If"),
        (923, "If"),
        (934, "If"),
        (949, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_reconcile:{line}:{kind}"),
            TOKEN_RECOVERY,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // Fair-entry reconcile rows are merged-spine evidence only. The selection
    // equivalence stub is machine evidence that the owner-level selection
    // inputs are identical under single/fair labels; no C3 scheduler claim is
    // made.
    for (line, kind, test) in [
        (472, "If", TOKEN_RECOVERY),
        (475, "If", ERROR_FLOW),
        (476, "Raise", ERROR_FLOW),
        (479, "If", TOKEN_RECOVERY),
        (483, "If", TOKEN_RECOVERY),
        (496, "Return", TOKEN_RECOVERY),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_reconcile:{line}:{kind}"),
            test,
            BranchBindingBasis::MergedSpine,
            &[SELECTION_EQUIVALENCE],
        ));
    }

    // W8c T0 ordinary closures reused from the existing passing owner-flow
    // settlement table.  The strict committed control exercises the valid
    // response validation/accept return; receipt_conflict and stale_claim
    // exercise the exact retryable-error false return.  These bindings do not
    // close replay or malformed-response rows: fair replay is accepted by
    // Python but rejected by Rust, and fair malformed response is a
    // mixed-direction divergence outside OD-8.
    for (line, kind) in [(634, "If"), (636, "Return"), (638, "If"), (643, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_settle_response:{line}:{kind}"),
            TOKEN_RECOVERY,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }
    for (line, kind) in [(1501, "If"), (1502, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_settle:{line}:{kind}"),
            TOKEN_RECOVERY,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // W15 merged-spine edge closure reuses the same-run W8b public recovery
    // probe: a malformed non-error settlement response missing disposition is
    // rejected before any durable journal write, callback, lease mutation,
    // token mutation, or settlement marker.  The strict committed positive
    // control in that same probe proves the harness observes an accepted
    // settlement.  This is only the line-642 rejection edge; the broad fair
    // malformed_response case remains unbound because other malformed shapes
    // diverge in both directions.
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_fair_settle_response:642:Raise",
        W8B_TOKEN,
        BranchBindingBasis::MergedSpine,
        &[],
    ));

    // Unbound in this packet:
    // - _record_settlement 952/953: the public recovery path filters settled
    //   effects before reconciliation, so no constructible same-run owner ingress
    //   observably re-enters the duplicate-marker guard arm even though the
    //   externally visible no-duplicate case behavior is closed above.
    // - _reconcile 906/915: no public in-flight recovery call and no
    //   journal-consistent pending settlement without dispatch_finished;
    // - _fair_reconcile has no additional rows beyond the six target lines.
}
