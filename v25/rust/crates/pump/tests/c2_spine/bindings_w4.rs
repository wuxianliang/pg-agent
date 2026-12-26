use super::{BranchBinding, BranchBindingBasis, CaseBinding};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w4::{case}")
}

fn exact_case(case_id: String, test: &str, extra_required: &[&str]) -> CaseBinding {
    let primary = test_id(test);
    let mut required = vec![primary.clone()];
    for extra in extra_required {
        let extra = test_id(extra);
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

const RESOURCE_PREPARE: &str = "c2_w4_resource_prepare_table_pre_start_noio_zero_spawn";
const RESOURCE_OUTCOME: &str = "c2_w4_resource_outcome_table_wire_shapes_and_inspect_boundaries";
const LEASE_MATH: &str = "c2_w4_lease_math_table_signed_db_time_rtt_age_requirements";
const LEASE_IDENTITY: &str = "c2_w4_lease_identity_table_token_epoch_and_unconstructible_sample";
#[allow(dead_code)]
const RESIDUAL_INGRESS: &str = "c2_w4b_residual_wire_ingress_divergence_probes";
const ENTRIES: [&str; 2] = ["single", "fair"];

const RESOURCE_PREPARE_VARIANTS: [&str; 5] = [
    "install_bad",
    "reservation_bad",
    "approval_failed",
    "artifact_failed",
    "preflight_failed",
];

const RESOURCE_OUTCOME_VARIANTS: [&str; 8] = [
    "success",
    "failure",
    "unknown",
    "inspect_bad_target",
    "inspect_bad_reservation",
    "inspect_known",
    "inspect_absent",
    "inspect_other_observed",
];

const LEASE_MATH_VARIANTS: [&str; 12] = [
    "wall_minus24h",
    "wall_plus24h",
    "rtt_consumed",
    "queue_wait",
    "fsync_wait",
    "invalid_server_time",
    "monotonic_regression",
    "fraction_1_0005",
    "fraction_1_001",
    "cap_boundary",
    "timeout_zero",
    "timeout_out_of_range",
];

const LEASE_IDENTITY_VARIANTS: [&str; 2] = ["token_changed", "epoch_changed"];

fn resource_case_id(entry: &str, variant: &str) -> String {
    format!("C2.RESOURCE.{entry}_entry_shared_spine.{variant}")
}

fn lease_case_id(entry: &str, variant: &str) -> String {
    format!("C2.LEASE.{entry}_entry_shared_spine.{variant}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ENTRIES {
        for variant in RESOURCE_PREPARE_VARIANTS {
            rows.push(exact_case(
                resource_case_id(entry, variant),
                RESOURCE_PREPARE,
                &[],
            ));
        }
        for variant in RESOURCE_OUTCOME_VARIANTS {
            rows.push(exact_case(
                resource_case_id(entry, variant),
                RESOURCE_OUTCOME,
                &[],
            ));
        }
        for variant in LEASE_MATH_VARIANTS {
            rows.push(exact_case(lease_case_id(entry, variant), LEASE_MATH, &[]));
        }
        for variant in LEASE_IDENTITY_VARIANTS {
            rows.push(exact_case(
                lease_case_id(entry, variant),
                LEASE_IDENTITY,
                &[LEASE_MATH],
            ));
        }
    }

    // Explicitly UNBOUND in W4 (12 ledger rows):
    // RESOURCE unsupported_kind, handler_absent, handler_exception;
    // LEASE timeout_bool, timeout_nonnumber, missing_sample (single/fair each).
    // W4b residual probes are evidence-only: unsupported_kind diverges as an
    // early owner invariant rather than Python unsupported_host_effect; nearest
    // absence paths diverge from resource_handler_absent; handler_exception and
    // missing_sample await owner-ruling waiver machinery; timeout dynamic-type
    // rows have no production Rust raw JSON/wire ingress. Compile/typestate
    // evidence is not closure.
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    for (line, kind) in [
        (289, "If"),
        (291, "Raise"),
        (295, "ExceptHandler"),
        (296, "Return"),
        (301, "ExceptHandler"),
        (302, "Return"),
        (304, "If"),
        (307, "If"),
        (311, "Return"),
        (312, "If"),
        (313, "Return"),
        (314, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/plugins.py:_resource:{line}:{kind}"),
            RESOURCE_OUTCOME,
            BranchBindingBasis::BehaviorEquivalence,
            &[RESOURCE_PREPARE],
        ));
    }

    for (line, kind) in [
        (323, "If"),
        (325, "Raise"),
        (329, "ExceptHandler"),
        (330, "Return"),
        (336, "ExceptHandler"),
        (337, "Return"),
        (340, "If"),
        (342, "If"),
        (343, "Return"),
        (344, "Return"),
        (350, "If"),
        (353, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/plugins.py:_inspect:{line}:{kind}"),
            RESOURCE_OUTCOME,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [(416, "If"), (417, "Return"), (418, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/plugins.py:_resource_failure:{line}:{kind}"),
            RESOURCE_OUTCOME,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [(1303, "If"), (1315, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_prepare_resource:{line}:{kind}"),
            RESOURCE_OUTCOME,
            BranchBindingBasis::BehaviorEquivalence,
            &[RESOURCE_PREPARE],
        ));
    }

    for (line, kind) in [
        (206, "If"),
        (209, "ExceptHandler"),
        (210, "Return"),
        (215, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/db.py:remaining_lease_ms:{line}:{kind}"),
            LEASE_MATH,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    rows.push(branch(
        "ORIGINAL:v24/host/db.py:lease_requirement_ms:262:Return",
        LEASE_MATH,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));

    for (line, kind) in [(206, "If"), (207, "Raise"), (208, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/deepseek.py:lease_ms:{line}:{kind}"),
            LEASE_MATH,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [(1093, "If"), (1094, "Return"), (1095, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_lease_for:{line}:{kind}"),
            LEASE_MATH,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [(1520, "If"), (1522, "Return")] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:lease_ok:{line}:{kind}"),
            LEASE_IDENTITY,
            BranchBindingBasis::BehaviorEquivalence,
            &[LEASE_MATH],
        ));
    }
    rows.push(branch(
        "ORIGINAL:v24/host/worker.py:lease_ok:1524:Return",
        LEASE_MATH,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));

    // Honestly UNBOUND branch rows in W4:
    // - _prepare_resource crash_after hook 1313/1314: Python test-hook path has
    //   no Rust owner counterpart.
    // - remaining_lease_ms 211/212 and 213: dynamic non-datetime input is type-only
    //   in Rust, and naive datetime acceptance intentionally differs from the
    //   timezone-required Rust parser.
    // - lease_ms 204/205: bool/non-number dynamic type rejection is compile/type
    //   enforcement in Rust and is not approved evidence.
    // - _inspect 351: the line-350 failure-class decision is behaviorally
    //   witnessed by a real child wire frame, but the line-351 return payload
    //   diverges: Rust carries adapter message text rather than Python's fixed
    //   inspect_failed reason.
    // - lease_ok 1515/1516 and 1518/1519: Rust claim/reread maps transport or
    //   non-claimed reread states to conflict/invariant before lease admission,
    //   not to the Python lease_ok false return path.
}
