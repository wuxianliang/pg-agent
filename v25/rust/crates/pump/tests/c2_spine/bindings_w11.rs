use super::CaseBinding;

const PORTS: &str = "c2_spine::cases_w11::c2_w11_ports_intent_ordering_and_zero_io_rejection";
const LOCAL: &str = "c2_spine::cases_w11::c2_w11_local_recovery_journal_db_terminal_state_matrix";
const PRESEEDED_FINISH: &str = "c2_spine::cases_red_falsifiers::preseeded_dispatch_finished_reconciles_without_second_execution_or_start";
const PRESEEDED_STARTED: &str = "c2_spine::cases_red_falsifiers::preseeded_dispatch_started_only_records_debt_without_reexecution";
const COMMIT_HOLD_A: &str = "c2_spine::cases_red_falsifiers::completion_hold_a_commit_acknowledged_before_idle_proof_then_releases";
const COMMIT_HOLD_B: &str = "c2_spine::cases_red_falsifiers::completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle";
const SETTLE_UNCERTAIN: &str = "c2_spine::cases_red_falsifiers::settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey";

fn binding(case_id: String, test_id: &str, basis: &'static str, required: &[&str]) -> CaseBinding {
    let mut required_test_ids = vec![test_id.to_owned()];
    for extra in required {
        if *extra != test_id && !required_test_ids.iter().any(|row| row == extra) {
            required_test_ids.push((*extra).to_owned());
        }
    }
    CaseBinding {
        case_id,
        test_id: test_id.to_owned(),
        basis,
        required_test_ids,
    }
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for variant in [
            "intent_full_args",
            "intent_before_result",
            "intent_rejected",
        ] {
            rows.push(binding(
                format!("C2.PORTS.{entry}.{variant}"),
                PORTS,
                "exact",
                &[],
            ));
        }
        // bypass_db_detected, bypass_spawn_detected, bypass_http_detected and
        // bypass_journal_detected remain unbound: owner_od4_pending.  The W11
        // static audit is emitted as evidence-only and is not a closure basis.

        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.prepared"),
            LOCAL,
            "split",
            &[],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.started"),
            LOCAL,
            "exact",
            &[PRESEEDED_STARTED],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.finished"),
            LOCAL,
            "exact",
            &[PRESEEDED_FINISH],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.settle_before_commit"),
            COMMIT_HOLD_A,
            "exact",
            &[COMMIT_HOLD_B],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.settle_commit_receipt_lost"),
            COMMIT_HOLD_B,
            "exact",
            &[SETTLE_UNCERTAIN],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.settlement_committed"),
            LOCAL,
            "exact",
            &[],
        ));
        rows.push(binding(
            format!("C2.LOCAL-RECOVERY.{entry}.token_replaced_each_window"),
            LOCAL,
            "split",
            &[COMMIT_HOLD_B],
        ));
    }
}

pub(super) fn append_branches(_rows: &mut Vec<super::BranchBinding>) {}
