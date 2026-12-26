use super::{BranchBinding, BranchBindingBasis, CaseBinding};

const TEST_CONFLICTS: &str =
    "c2_spine::cases_w5::c2_w5_claim_error_and_deferred_conflicts_are_owner_level_skips";
const TEST_ENVELOPE: &str = "c2_spine::cases_w5::c2_w5_claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs";
const TEST_REREAD: &str = "c2_spine::cases_w5::c2_w5_claim_original_token_reread_table_covers_error_ready_and_replacement";
const TEST_RECEIPT: &str =
    "c2_spine::cases_w5::c2_w5_claim_commit_receipt_loss_is_uncertain_owner_stop_before_work";
const TEST_OWNER: &str = "c2_spine::cases_w5::c2_w5_owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch";
const TEST_WIRE_ENVELOPE: &str =
    "c2_spine::cases_wire::scripted_conflict_no_rows_malformed_and_disconnect_cases_are_distinct";
const TEST_WIRE_RECEIPT: &str =
    "c2_spine::cases_wire::commit_response_disconnect_is_uncertain_to_hostdb";
const TEST_FAULT_REREAD: &str =
    "c2_spine::cases_fault_matrix::fm_f1_db_error_original_token_reread_failures_stop_without_work";
const TEST_OWNER_SCOPE: &str =
    "c2_spine::cases_w5::c2_w5b_owner_scope_resource_divergence_and_same_scope_operation_probes";
const TEST_OWNER_BUSY: &str =
    "c2_spine::cases_w5::c2_w5b_owner_busy_second_writer_journal_exclusivity_probe";
const TEST_CLAIM_PREPARE_EXECUTE_SPLIT: &str =
    "c2_spine::cases_w5::c2_w5c_claim_prepare_execute_split_owner_flow";
const TEST_SELECTION_EQ: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";

fn exact(case_id: &str, test_id: &str, required: &[&str]) -> CaseBinding {
    CaseBinding {
        case_id: case_id.to_owned(),
        test_id: test_id.to_owned(),
        basis: "exact",
        required_test_ids: required.iter().map(|id| (*id).to_owned()).collect(),
    }
}

fn branch(
    branch_id: &str,
    test_id: &str,
    basis: BranchBindingBasis,
    required: &[&str],
) -> BranchBinding {
    BranchBinding {
        branch_id: branch_id.to_owned(),
        test_id: test_id.to_owned(),
        basis,
        required_test_ids: required.iter().map(|id| (*id).to_owned()).collect(),
    }
}

fn push_case_pair(
    rows: &mut Vec<CaseBinding>,
    family: &str,
    entry: &str,
    test: &str,
    required: &[&str],
) {
    for entry_mode in ["single", "fair"] {
        rows.push(exact(
            &format!("C2.{family}.{entry_mode}_entry_shared_spine.{entry}"),
            test,
            required,
        ));
    }
}

fn push_basis_case_pair(
    rows: &mut Vec<CaseBinding>,
    family: &str,
    entry: &str,
    test: &str,
    basis: &'static str,
    required: &[&str],
) {
    for entry_mode in ["single", "fair"] {
        rows.push(CaseBinding {
            case_id: format!("C2.{family}.{entry_mode}_entry_shared_spine.{entry}"),
            test_id: test.to_owned(),
            basis,
            required_test_ids: required.iter().map(|id| (*id).to_owned()).collect(),
        });
    }
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    push_case_pair(
        rows,
        "CLAIM",
        "committed_same_token",
        TEST_ENVELOPE,
        &[TEST_ENVELOPE],
    );
    push_case_pair(rows, "CLAIM", "deferred", TEST_CONFLICTS, &[TEST_CONFLICTS]);
    push_case_pair(
        rows,
        "CLAIM",
        "domain_error",
        TEST_CONFLICTS,
        &[TEST_CONFLICTS],
    );
    push_case_pair(
        rows,
        "CLAIM",
        "malformed_envelope",
        TEST_ENVELOPE,
        &[TEST_ENVELOPE, TEST_WIRE_ENVELOPE],
    );
    push_case_pair(
        rows,
        "CLAIM",
        "bad_token_bool",
        TEST_ENVELOPE,
        &[TEST_ENVELOPE],
    );
    push_case_pair(rows, "CLAIM", "bad_fence", TEST_ENVELOPE, &[TEST_ENVELOPE]);
    push_case_pair(
        rows,
        "CLAIM",
        "reread_error",
        TEST_REREAD,
        &[TEST_REREAD, TEST_FAULT_REREAD],
    );
    push_case_pair(rows, "CLAIM", "reread_ready", TEST_REREAD, &[TEST_REREAD]);
    push_case_pair(
        rows,
        "CLAIM",
        "reread_replaced",
        TEST_REREAD,
        &[TEST_REREAD],
    );
    push_case_pair(
        rows,
        "CLAIM",
        "claim_commit_receipt_lost",
        TEST_RECEIPT,
        &[TEST_RECEIPT, TEST_WIRE_RECEIPT],
    );
    for entry in [
        "invalid_args_race",
        "stale_claim_changed",
        "stale_claim_unexplained",
    ] {
        push_basis_case_pair(
            rows,
            "CLAIM",
            entry,
            TEST_CONFLICTS,
            "merged_spine",
            &[TEST_CONFLICTS, TEST_SELECTION_EQ],
        );
    }
    push_basis_case_pair(
        rows,
        "OWNER",
        "same_scope_no_reads",
        TEST_OWNER_SCOPE,
        "behavioral_equivalent",
        &[TEST_OWNER_SCOPE, TEST_SELECTION_EQ],
    );
    for entry in [
        "busy_fair_reject",
        "second_model_reject",
        "second_tool_reject",
    ] {
        push_basis_case_pair(
            rows,
            "OWNER",
            entry,
            TEST_OWNER_BUSY,
            "behavioral_equivalent",
            &[TEST_OWNER_BUSY, TEST_OWNER, TEST_SELECTION_EQ],
        );
    }
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    use BranchBindingBasis::{BehaviorEquivalence, MergedSpine};

    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_effect_token:365:Return",
        TEST_ENVELOPE,
        BehaviorEquivalence,
        &[TEST_ENVELOPE],
    ));
    for suffix in ["370:If", "375:Raise", "376:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_token:{suffix}"),
            TEST_ENVELOPE,
            MergedSpine,
            &[TEST_ENVELOPE],
        ));
    }
    for suffix in ["547:If", "550:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_claim:{suffix}"),
            TEST_CONFLICTS,
            MergedSpine,
            &[TEST_CONFLICTS, TEST_ENVELOPE],
        ));
    }
    for suffix in ["545:If", "546:Raise"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_claim:{suffix}"),
            TEST_ENVELOPE,
            MergedSpine,
            &[TEST_ENVELOPE, TEST_SELECTION_EQ],
        ));
    }
    for suffix in ["555:If", "556:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_claim:{suffix}"),
            TEST_REREAD,
            MergedSpine,
            &[TEST_REREAD, TEST_ENVELOPE],
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_fair_claim:559:Return",
        TEST_ENVELOPE,
        MergedSpine,
        &[TEST_ENVELOPE],
    ));
    for suffix in ["1051:If", "1052:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_claim_and_execute:{suffix}"),
            TEST_CONFLICTS,
            BehaviorEquivalence,
            &[TEST_CONFLICTS, TEST_ENVELOPE],
        ));
    }
    for suffix in ["1053:If", "1054:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_claim_and_execute:{suffix}"),
            TEST_CONFLICTS,
            BehaviorEquivalence,
            &[TEST_CONFLICTS, TEST_ENVELOPE],
        ));
    }
    for suffix in ["1062:If", "1065:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_claim_and_execute:{suffix}"),
            TEST_REREAD,
            BehaviorEquivalence,
            &[TEST_REREAD, TEST_ENVELOPE],
        ));
    }
    for suffix in ["1068:If", "1069:Return", "1070:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_claim_and_execute:{suffix}"),
            TEST_CLAIM_PREPARE_EXECUTE_SPLIT,
            BehaviorEquivalence,
            &[TEST_CLAIM_PREPARE_EXECUTE_SPLIT],
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_inline:733:Return",
        TEST_OWNER,
        BehaviorEquivalence,
        &[TEST_OWNER],
    ));
}
