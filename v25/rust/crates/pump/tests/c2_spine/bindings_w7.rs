use super::{BranchBinding, BranchBindingBasis, CaseBinding};

const INTERPRET: &str = "c2_spine::cases_w7::c2_w7_finish_model_interpret_oracle_table";
const OUTCOMES: &str = "c2_spine::cases_w7::c2_w7_finish_model_owner_outcome_flows";
const PHASE: &str = "c2_spine::cases_w7::c2_w7_phase_split_sync_and_completed_boundaries";
const DUP_EXECUTE: &str =
    "c2_spine::cases_w7::c2_w7_duplicate_execute_consumes_captured_input_fail_closed";
const KIND_ROUTING: &str =
    "c2_spine::cases_w7::c2_w7b_finish_kind_routing_execute_composition_and_resource_return";
const DUP_FINISH_OWNER: &str = "c2_spine::cases_owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish";
const W7D_PHASE_STATS: &str =
    "c2_spine::cases_w7::c2_w7d_phase_equivalence_stats_residual_evidence";
const FINISHED_CRASH_OWNER: &str = "c2_spine::cases_red_falsifiers::preseeded_dispatch_finished_reconciles_without_second_execution_or_start";
const W5_CONFLICTS: &str =
    "c2_spine::cases_w5::c2_w5_claim_error_and_deferred_conflicts_are_owner_level_skips";
const W5_ENVELOPE: &str = "c2_spine::cases_w5::c2_w5_claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs";
const W5C_SPLIT: &str = "c2_spine::cases_w5::c2_w5c_claim_prepare_execute_split_owner_flow";
const W6_RESUME: &str = "c2_spine::cases_w6::c2_w6_resume_owner_flow_ready_and_replacement_token";
const W9_EXECUTE: &str =
    "c2_spine::cases_w9::c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows";
const W9_RECOVERY: &str = "c2_spine::cases_w9::c2_w9_noio_recovery_windows_no_second_execution";

fn case(case_id: String, test_id: &str) -> CaseBinding {
    CaseBinding {
        case_id,
        test_id: test_id.to_owned(),
        basis: "exact",
        required_test_ids: vec![test_id.to_owned()],
    }
}

fn case_pair(rows: &mut Vec<CaseBinding>, family: &str, variant: &str, test_id: &str) {
    for entry in ["single", "fair"] {
        rows.push(case(
            format!("C2.{family}.{entry}_entry_shared_spine.{variant}"),
            test_id,
        ));
    }
}

fn case_pair_required(
    rows: &mut Vec<CaseBinding>,
    family: &str,
    variant: &str,
    test_id: &str,
    required: &[&str],
) {
    for entry in ["single", "fair"] {
        let mut required_test_ids = vec![test_id.to_owned()];
        for extra in required {
            if *extra != test_id {
                required_test_ids.push((*extra).to_owned());
            }
        }
        rows.push(CaseBinding {
            case_id: format!("C2.{family}.{entry}_entry_shared_spine.{variant}"),
            test_id: test_id.to_owned(),
            basis: "exact",
            required_test_ids,
        });
    }
}

fn branch(branch_id: &str, test_id: &str, basis: BranchBindingBasis) -> BranchBinding {
    branch_required(branch_id, test_id, basis, &[])
}

fn branch_required(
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
    for variant in [
        "http_success",
        "known_failure",
        "unknown",
        "bad_usage",
        "bad_tool_calls",
        "bad_finish",
        "transport_partial",
        "foreign_pending",
    ] {
        case_pair(rows, "FINISH-MODEL", variant, OUTCOMES);
    }
    case_pair(rows, "FINISH-MODEL", "duplicate_finish", DUP_FINISH_OWNER);
    case_pair(rows, "FINISH-MODEL", "finished_crash", FINISHED_CRASH_OWNER);

    for variant in ["sync", "split", "completed_before_finish"] {
        case_pair(rows, "PHASE", variant, PHASE);
    }
    case_pair(rows, "PHASE", "duplicate_execute", DUP_EXECUTE);
    // W7d ordinary residual rows: their exact proposed expectation is the
    // direct-owner sync/split invariant, not a scheduler-flag alias.  The
    // durable duplicate-finish owner witness is required for the zero-IO
    // duplicate-finish part of that shared expectation.  This does not close
    // the allow_dispatch/offload scheduler input branches.
    for variant in [
        "allow_dispatch_false",
        "allow_dispatch_true",
        "offload_empty",
        "offload_model",
    ] {
        case_pair_required(rows, "PHASE", variant, W7D_PHASE_STATS, &[DUP_FINISH_OWNER]);
    }
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    use BranchBindingBasis::BehaviorEquivalence;

    // The frozen C1 provider-interpret table executes the complete Rust
    // interpretation decision tree for both success and failure/unknown
    // outcomes.  These are behavior-equivalence closures of Python branch
    // points, not type or inference evidence.
    for suffix in [
        "438:If",
        "440:If",
        "442:If",
        "444:If",
        "450:If",
        "452:If",
        "455:If",
        "461:If",
        "465:If",
        "470:If",
        "473:If",
        "482:If",
        "495:If",
        "497:If",
        "499:If",
        "516:If",
        "519:Return",
        "439:Return",
        "441:Return",
        "443:Return",
        "445:Return",
        "448:ExceptHandler",
        "451:Return",
        "453:Return",
        "457:Return",
        "462:Return",
        "466:Return",
        "471:Return",
        "496:Return",
        "498:Return",
        "501:If",
        "503:If",
        "505:If",
        "508:If",
        "511:If",
        "513:Return",
        "518:Return",
        "449:Return",
        "502:Return",
        "504:Return",
        "506:Return",
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/deepseek.py:interpret:{suffix}"),
            INTERPRET,
            BehaviorEquivalence,
        ));
    }

    // Manual begin/execute/finish composition exercises the shared finish
    // phase with a present execution result.  Missing-result, duplicate-finish,
    // and foreign-report contract raises remain unbound because Rust exposes
    // only typed linear inputs for those surfaces.
    for suffix in ["827:If", "828:If", "830:If", "834:If", "838:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:finish:{suffix}"),
            PHASE,
            BehaviorEquivalence,
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:run_once:726:Return",
        PHASE,
        BehaviorEquivalence,
    ));
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:prepare:739:Return",
        PHASE,
        BehaviorEquivalence,
    ));

    // Model dispatch selection and execution-to-finish flow are directly
    // observed through owner journal and settlement evidence.
    for suffix in ["841:If", "842:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_finish_dispatch:{suffix}"),
            OUTCOMES,
            BehaviorEquivalence,
        ));
    }
    for suffix in ["1104:If", "1106:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_execute_model:{suffix}"),
            OUTCOMES,
            BehaviorEquivalence,
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_execute_model:1105:Return",
        KIND_ROUTING,
        BehaviorEquivalence,
    ));

    // W7b kind-routing witnesses use real owner flows for all three dispatch
    // kinds.  Tool/resource witnesses execute approved local fixture children
    // against FakePg; the model success witness is the positive control and
    // the adapter-absent/missing-parent NoIo flows are opposite controls.
    for suffix in ["843:If", "844:Return", "845:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_finish_dispatch:{suffix}"),
            KIND_ROUTING,
            BehaviorEquivalence,
        ));
    }
    for suffix in ["1221:If", "1222:Return", "1223:Return"] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_execute_tool:{suffix}"),
            KIND_ROUTING,
            BehaviorEquivalence,
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_execute_resource:1297:Return",
        KIND_ROUTING,
        BehaviorEquivalence,
    ));
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:_finish_resource:1348:Return",
        KIND_ROUTING,
        BehaviorEquivalence,
    ));

    // Finish-model normal return and uncertainty/error equivalence are
    // exercised by the owner outcome table.  The crash-after-finished rows are
    // represented by the durable crash-window recovery test: a finish record
    // exists without settlement and recovery settles/reports without a second
    // execution.  Python's dynamic missing-result raise is intentionally not
    // closed by type evidence.
    for (suffix, test_id) in [("1178:If", OUTCOMES), ("1216:Return", OUTCOMES)] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_finish_model:{suffix}"),
            test_id,
            BehaviorEquivalence,
        ));
    }

    // W7c T0 binding-only closures.  Every primary witness below already
    // existed in the same authoritative aggregation before this packet.  The
    // new W7c owner-flow probe corroborates these facts but is deliberately
    // not required for closure, so these remain T0 reuse rather than evidence
    // manufactured after the fact.
    for suffix in [
        "1179:Raise",
        "1183:ExceptHandler",
        "1189:ExceptHandler",
        "1194:ExceptHandler",
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_finish_model:{suffix}"),
            W9_EXECUTE,
            BehaviorEquivalence,
        ));
    }
    // The dynamic typed error/finish paths are behaviorally witnessed.  The
    // crash_after == finished hook remains unbound: durable recovery controls
    // reproduce the state but not the Python crash-hook conditional.
    for suffix in ["712:If", "715:Return"] {
        rows.push(branch_required(
            &format!("ORIGINAL:v24/host/worker.py:_fair_count:{suffix}"),
            W5_CONFLICTS,
            BehaviorEquivalence,
            &[W5_ENVELOPE],
        ));
    }
    // Owner-level conflict statistics are real dynamic evidence for the
    // outcome==None counting arm.  The positive reply arm is not closed: Rust
    // owner finish currently has no RoundStats.last_reply producer.
    for (suffix, test_id) in [
        ("797:If", W5C_SPLIT),
        ("811:Return", W5C_SPLIT),
        ("814:Return", KIND_ROUTING),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_prepared_round:{suffix}"),
            test_id,
            BehaviorEquivalence,
        ));
    }
    // Explicit owner prepare/run composition covers the pending and immediate
    // NoIo outcomes.  Offload, allow_dispatch and same-inflight rows remain
    // unbound because those scheduler/caller inputs do not exist in Rust C2.
    for (suffix, test_id) in [
        ("756:If", W9_RECOVERY),
        ("761:If", W6_RESUME),
        ("766:Return", W6_RESUME),
        ("791:Return", W5C_SPLIT),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_prepare_round:{suffix}"),
            test_id,
            BehaviorEquivalence,
        ));
    }
    for suffix in ["787:If", "790:Return"] {
        rows.push(branch_required(
            &format!("ORIGINAL:v24/host/worker.py:_prepare_round:{suffix}"),
            W5_CONFLICTS,
            BehaviorEquivalence,
            &[W5_ENVELOPE],
        ));
    }
    // Not bound in W7c, by exact group:
    // - _prepare_round 745/746/747/748 same-inflight or reentrant host rows;
    //   750/751 offload policy; 772/775/776/783/784 scan/orphan/ready rows;
    //   762/765 resume-skip product-divergence surface; 779 recovery-idle
    //   product-divergence surface.
    // - _prepared_round 802/807 offload/allow_dispatch inputs and 803/804
    //   same-inflight typestate rows.
    // - finish 824/825/829/831 dynamic misuse/linearity rows.
    // - _fair_visit: scheduler scan/cursor/inflight rows have no C2 ingress.
    // - _fair_count:719 and _count_finished:820 reply arms: Rust owner stats
    //   have no last_reply producer.
}
