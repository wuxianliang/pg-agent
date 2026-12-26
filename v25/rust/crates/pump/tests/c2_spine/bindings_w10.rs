use super::{BranchBinding, BranchBindingBasis, CaseBinding};

const DURABLE_MATRIX: &str = "c2_spine::cases_w10::c2_w10_durable_owner_journal_fault_matrix";
const READBACK_OPEN: &str =
    "c2_spine::cases_w10::c2_w10_journal_open_corrupt_and_truncated_readback_fail_closed";
const STATS_PURE: &str =
    "c2_spine::cases_w10::c2_w10_stats_merge_reply_progress_shape_and_preservation";
const STATS_RECOVERY: &str =
    "c2_spine::cases_w10::c2_w10_stats_owner_recovery_not_settled_and_empty_sweep_facts";

const SETTLE_UNCERTAIN: &str = "c2_spine::cases_red_falsifiers::settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey";
const COMMIT_HOLD_A: &str = "c2_spine::cases_red_falsifiers::completion_hold_a_commit_acknowledged_before_idle_proof_then_releases";
const COMMIT_HOLD_B: &str = "c2_spine::cases_red_falsifiers::completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle";
const NOIO_OWNER: &str = "c2_spine::cases_owner_flow::no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started";
const W8_SETTLE_RESPONSES: &str =
    "c2_spine::cases_w8::c2_w8_token_reconcile_owner_flow_and_settle_response_table";

fn binding(case_id: String, test_id: &str, required: &[&str]) -> CaseBinding {
    let mut required_test_ids = vec![test_id.to_owned()];
    for extra in required {
        if *extra != test_id {
            required_test_ids.push((*extra).to_owned());
        }
    }
    CaseBinding {
        case_id,
        test_id: test_id.to_owned(),
        basis: "exact",
        required_test_ids,
    }
}

fn branch(
    branch_id: &str,
    test_id: &str,
    basis: BranchBindingBasis,
    required: &[&str],
) -> BranchBinding {
    let mut required_test_ids = vec![test_id.to_owned()];
    for extra in required {
        if *extra != test_id {
            required_test_ids.push((*extra).to_owned());
        }
    }
    BranchBinding {
        branch_id: branch_id.to_owned(),
        test_id: test_id.to_owned(),
        basis,
        required_test_ids,
    }
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for stage in ["prepared", "started", "finished", "committed"] {
            for variant in ["append", "fsync"] {
                rows.push(binding(
                    format!("C2.DURABLE.{entry}.{stage}_{variant}"),
                    DURABLE_MATRIX,
                    &[],
                ));
            }
            rows.push(binding(
                format!("C2.DURABLE.{entry}.{stage}_readback"),
                DURABLE_MATRIX,
                &[READBACK_OPEN],
            ));
        }
        rows.push(binding(
            format!("C2.DURABLE.{entry}.settle_before_commit"),
            COMMIT_HOLD_A,
            &[COMMIT_HOLD_B],
        ));
        rows.push(binding(
            format!("C2.DURABLE.{entry}.settle_commit_reply_lost"),
            SETTLE_UNCERTAIN,
            &[COMMIT_HOLD_B],
        ));

        for variant in [
            "all20",
            "merge_counts",
            "merge_last_reply_none",
            "merge_last_reply_present",
            "progress_formula",
            "stop_reason_preserved",
        ] {
            rows.push(binding(
                format!("C2.STATS.{entry}.{variant}"),
                STATS_PURE,
                &[],
            ));
        }
        rows.push(binding(
            format!("C2.STATS.{entry}.recover_not_settled"),
            STATS_RECOVERY,
            &[],
        ));
        // Deliberately unbound in this packet:
        // - empty_sweep_no_action_progress: exact Python action-progress is
        //   fair-loop pass behavior absent from the Rust C2 owner surface;
        // - manual_ids_union_sort: exact union is multi-scope scheduler
        //   aggregation absent from the Rust C2 owner surface.
    }
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:merge:76:If",
        STATS_PURE,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:progress:81:Return",
        STATS_PURE,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));

    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_settle:1493:If",
        NOIO_OWNER,
        BranchBindingBasis::MergedSpine,
        &[],
    ));
    for (line, kind, primary) in [
        (1503, "If", W8_SETTLE_RESPONSES),
        (1506, "Return", W8_SETTLE_RESPONSES),
        (1510, "Return", COMMIT_HOLD_A),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_settle:{line}:{kind}"),
            primary,
            BranchBindingBasis::BehaviorEquivalence,
            &[SETTLE_UNCERTAIN, COMMIT_HOLD_B],
        ));
    }

    // Deliberately unbound in this packet:
    // - _settle 1501/1502: those branches implement the fair-only settlement
    //   response envelope validation; W8 already records the merged Rust
    //   committed-disposition check as observable divergence, not closure;
    // - all ten _fair_visit STATS branches: no Rust C2 input surface can
    //   construct the fair scheduler's scan/reconcile/resume/orphan state;
    // - _fair_count 712/715/719 and _count_finished 820: these Python helpers
    //   update scheduler-loop stats and last_reply state, which is not the
    //   same obligation as pure RoundStats.merge and has no direct Rust owner
    //   counterpart in this packet.
}
