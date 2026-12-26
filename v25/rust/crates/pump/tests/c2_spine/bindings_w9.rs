use super::{BranchBinding, BranchBindingBasis, CaseBinding};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w9::{case}")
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
    BranchBinding {
        branch_id: branch_id.to_owned(),
        test_id: primary,
        basis,
        required_test_ids: required,
    }
}

const EXECUTE: &str = "c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows";
const SECOND_EXECUTE: &str = "c2_w9_second_execute_consumed_input_behavioral_probe";
const RECOVERY: &str = "c2_w9_noio_recovery_windows_no_second_execution";
const W3_NOIO: &str =
    "c2_spine::cases_w3::c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial";
const VECTOR_OWNER: &str =
    "c2_spine::cases_vector_delta::owner_noio_error_and_token_flows_are_behavioral";
const OWNER_ADAPTER: &str = "c2_spine::cases_owner_flow::no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started";

const ENTRIES: [&str; 2] = ["single", "fair"];

fn noio_case_id(entry: &str, variant: &str) -> String {
    format!("C2.NOIO.{entry}_entry_shared_spine.{variant}")
}

fn execute_case_id(entry: &str, variant: &str) -> String {
    format!("C2.EXECUTE-FACTS.{entry}_entry_shared_spine.{variant}")
}

fn worker_branch(function: &str, line: u32, kind: &str) -> String {
    format!("ORIGINAL:v24/host/worker.py:{function}:{line}:{kind}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ENTRIES {
        for (variant, primary, extra) in [
            ("adapter_absent", OWNER_ADAPTER, vec![W3_NOIO]),
            ("pins_unavailable", W3_NOIO, vec![]),
            ("build_presend", W3_NOIO, vec![VECTOR_OWNER]),
            ("lease_insufficient", W3_NOIO, vec![VECTOR_OWNER]),
        ] {
            rows.push(case_binding(
                noio_case_id(entry, variant),
                primary,
                "exact",
                &extra,
            ));
        }
        rows.push(case_binding(
            noio_case_id(entry, "missing_parent"),
            VECTOR_OWNER,
            "exact",
            &[],
        ));

        for variant in ["prepared_reply_lost", "prepared_eof_unexecuted"] {
            rows.push(case_binding(
                noio_case_id(entry, variant),
                RECOVERY,
                "behavioral_equivalent",
                &[],
            ));
        }
        for variant in ["finished_reply_lost", "settle_reply_lost"] {
            rows.push(case_binding(
                noio_case_id(entry, variant),
                RECOVERY,
                "behavioral_equivalent",
                &[],
            ));
        }
        rows.push(case_binding(
            noio_case_id(entry, "execute_wins"),
            RECOVERY,
            "behavioral_equivalent",
            &[],
        ));

        rows.push(case_binding(
            execute_case_id(entry, "responded"),
            EXECUTE,
            "exact",
            &[],
        ));
        for variant in ["ProviderRejected", "ProviderUncertain", "OSError"] {
            rows.push(case_binding(
                execute_case_id(entry, variant),
                EXECUTE,
                "behavioral_equivalent",
                &[],
            ));
        }
        rows.push(case_binding(
            execute_case_id(entry, "partial_raw"),
            EXECUTE,
            "exact",
            &[],
        ));
        rows.push(case_binding(
            execute_case_id(entry, "panic"),
            EXECUTE,
            "behavior_equivalence",
            &[],
        ));
        rows.push(case_binding(
            execute_case_id(entry, "unclassified_ValueError"),
            EXECUTE,
            "behavioral_equivalent",
            &[],
        ));
        rows.push(case_binding(
            execute_case_id(entry, "second_execute_rejected"),
            SECOND_EXECUTE,
            "behavioral_equivalent",
            &[],
        ));
    }

    // Deliberately unbound, with evidence emitted by EXECUTE:
    // - EXECUTE-FACTS bad_return and no_call: dynamic Python callable return/None
    //   shapes have no public integration-reachable Rust injection seam. The
    //   unclassified_ValueError rows are bound to the same OD-5 panic witness
    //   only at execute granularity, where Python itself collapses arbitrary
    //   non-ProviderRejected exceptions into send-uncertain.
    // Deliberately unbound, documented in the private W9 report:
    // - NOIO preflight single/fair: Python `_prepare_model` invokes the distinct
    //   model `adapter.preflight` hook before history/pins/build. Rust folds
    //   credential absence into typed build failure and has no public model
    //   preflight-result injection seam; W4 resource preflight is a different
    //   effect-kind path and is not equivalence evidence for this row.
    // - NOIO SIGKILL_no_memory_proof single/fair: the W9 drop/reopen probe did
    //   not lose meaningful owner memory and is evidence-only, not closure.
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    rows.push(branch(
        &worker_branch("execute_dispatch", 135, "ExceptHandler"),
        EXECUTE,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));
    rows.push(branch(
        &worker_branch("execute_dispatch", 138, "Return"),
        EXECUTE,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));
    rows.push(branch(
        &worker_branch("execute_dispatch", 140, "Return"),
        EXECUTE,
        BranchBindingBasis::ExactBehavior,
        &[],
    ));
    rows.push(branch(
        &worker_branch("_no_http_failure", 1464, "If"),
        W3_NOIO,
        BranchBindingBasis::BehaviorEquivalence,
        &[VECTOR_OWNER],
    ));
    rows.push(branch(
        &worker_branch("_no_http_failure", 1471, "Return"),
        W3_NOIO,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));
    rows.push(branch(
        &worker_branch("_no_http_unknown", 1475, "If"),
        VECTOR_OWNER,
        BranchBindingBasis::BehaviorEquivalence,
        &[W3_NOIO],
    ));
    rows.push(branch(
        &worker_branch("_no_http_unknown", 1482, "If"),
        VECTOR_OWNER,
        BranchBindingBasis::BehaviorEquivalence,
        &[W3_NOIO],
    ));
    rows.push(branch(
        &worker_branch("_no_http_unknown", 1489, "Return"),
        VECTOR_OWNER,
        BranchBindingBasis::BehaviorEquivalence,
        &[W3_NOIO],
    ));
}
