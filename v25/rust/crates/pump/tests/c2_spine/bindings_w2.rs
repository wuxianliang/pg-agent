use super::{BranchBinding, BranchBindingBasis, CaseBinding};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w2::{case}")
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

const RECOVERY_PARSE: &str = "c2_w2_recovery_parse_table_covers_envelope_shape_rows_and_bounds";
const RECOVERY_VALIDATE: &str = "c2_w2_recovery_validate_bounds_manual_skipped_and_fail_closed";
const RECOVERY_DOMAIN: &str =
    "c2_w2_recovery_domain_counts_nothing_and_replay_shape_is_non_success";
const RECOVERY_REPLAY: &str = "c2_w2_recovery_receipt_lost_same_key_replays_once";
const PARENT_RESOLUTION: &str = "c2_w2_parent_resolution_table_reaches_exact_parent_or_no_io";
const FINISH_TOOL: &str = "c2_w2_finish_tool_success_failure_unknown_shapes_settle_once";
const W2C_TOOL_ERROR: &str = "c2_w2c_finish_tool_error_routing_prepare_execute_finish_boundary";
const SELECTION_EQUIVALENCE: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const RESOURCE_OUTCOME: &str =
    "c2_spine::cases_w4::c2_w4_resource_outcome_table_wire_shapes_and_inspect_boundaries";

const ENTRIES: [&str; 2] = ["single", "fair"];

const RECOVERY_VALIDATE_VARIANTS: [&str; 7] = [
    "applied0",
    "applied16",
    "applied17",
    "has_more_true",
    "has_more_false",
    "manual_only",
    "skipped_only",
];

const RECOVERY_PARSE_VARIANTS: [&str; 14] = [
    "bad_version",
    "bad_disposition",
    "wrong_scope",
    "missing_recovery",
    "applied_not_array",
    "skipped_not_array",
    "duplicate_applied",
    "duplicate_cross_lists",
    "bad_uuid",
    "bad_kind",
    "bad_action",
    "manual_bool",
    "manual_negative",
    "has_more_nonbool",
];

const PARENT_VARIANTS: [&str; 8] = [
    "no_parent",
    "bad_parent_id",
    "ordinal_bool",
    "ordinal_nonint",
    "negative_ordinal",
    "assistant_primary",
    "explicit_fallback",
    "missing_provider_id",
];

const FINISH_VARIANTS: [&str; 3] = ["tool_success", "tool_failure", "tool_unknown"];

fn recovery_case_id(entry: &str, variant: &str) -> String {
    format!("C2.RECOVERY-REPORT.{entry}_entry_shared_spine.{variant}")
}

fn tool_parent_case_id(entry: &str, variant: &str) -> String {
    format!("C2.TOOL-PARENT-FINISH.{entry}_entry_shared_spine.{variant}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ENTRIES {
        for variant in RECOVERY_VALIDATE_VARIANTS {
            rows.push(exact_case(
                recovery_case_id(entry, variant),
                RECOVERY_VALIDATE,
                &[RECOVERY_PARSE],
            ));
        }
        for variant in RECOVERY_PARSE_VARIANTS {
            rows.push(exact_case(
                recovery_case_id(entry, variant),
                RECOVERY_PARSE,
                &[],
            ));
        }
        rows.push(exact_case(
            recovery_case_id(entry, "domain_error"),
            RECOVERY_DOMAIN,
            &[RECOVERY_PARSE],
        ));
        rows.push(exact_case(
            recovery_case_id(entry, "receipt_lost_replay_same_key"),
            RECOVERY_REPLAY,
            &[],
        ));
        for variant in PARENT_VARIANTS {
            rows.push(exact_case(
                tool_parent_case_id(entry, variant),
                PARENT_RESOLUTION,
                &[],
            ));
        }
        for variant in FINISH_VARIANTS {
            rows.push(exact_case(
                tool_parent_case_id(entry, variant),
                FINISH_TOOL,
                &[],
            ));
        }
    }

    // Explicitly left UNBOUND in W2 (7 variants x single/fair = 14 rows):
    // handler_absent, tuple2, dict, dict_model_text, model_text_nonstring,
    // handler_bad_return, handler_exception.  The Rust public owner/tool flow
    // has no Python host-tool-handler callback shape dispatcher.  The public
    // ToolDispatchResult validator is only a normalized-result boundary and is
    // not evidence for those dynamic Python handler shapes.
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    for (line, kind) in [
        (1008, "If"),
        (1013, "If"),
        (1014, "Return"),
        (1015, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_recover:{line}:{kind}"),
            RECOVERY_DOMAIN,
            BranchBindingBasis::BehaviorEquivalence,
            &[RECOVERY_REPLAY, RECOVERY_VALIDATE],
        ));
    }

    for (line, kind) in [
        (275, "If"),
        (276, "Raise"),
        (277, "If"),
        (278, "If"),
        (279, "Raise"),
        (280, "Raise"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_envelope:{line}:{kind}"),
            RECOVERY_PARSE,
            BranchBindingBasis::MergedSpine,
            &[RECOVERY_DOMAIN, SELECTION_EQUIVALENCE],
        ));
    }

    for (line, kind) in [
        (609, "If"),
        (618, "Raise"),
        (621, "If"),
        (623, "Raise"),
        (626, "ExceptHandler"),
        (627, "Raise"),
        (628, "If"),
        (629, "Raise"),
        (631, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_fair_recover:{line}:{kind}"),
            RECOVERY_PARSE,
            BranchBindingBasis::MergedSpine,
            &[RECOVERY_VALIDATE, RECOVERY_DOMAIN, SELECTION_EQUIVALENCE],
        ));
    }

    for (line, kind) in [
        (1353, "If"),
        (1355, "Return"),
        (1357, "If"),
        (1358, "Return"),
        (1361, "If"),
        (1362, "Return"),
        (1364, "If"),
        (1366, "If"),
        (1367, "Return"),
        (1370, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_parent_tool_call:{line}:{kind}"),
            PARENT_RESOLUTION,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [
        (1230, "If"),
        (1231, "Return"),
        (1235, "If"),
        (1248, "Return"),
    ] {
        rows.push(branch(
            &format!("ORIGINAL:v24/host/worker.py:_prepare_tool:{line}:{kind}"),
            PARENT_RESOLUTION,
            BranchBindingBasis::BehaviorEquivalence,
            &[FINISH_TOOL],
        ));
    }

    for branch_id in [
        "ORIGINAL:v24/host/worker.py:_finish_tool:1257:If",
        "ORIGINAL:v24/host/worker.py:_finish_tool:1263:If",
        "ORIGINAL:v24/host/worker.py:_finish_tool:1293:Return",
    ] {
        rows.push(branch(
            branch_id,
            FINISH_TOOL,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // W2c ordinary error-routing evidence: a real owner child-process ingress
    // produces a typed send-uncertain stdout-limit outcome, which finish_original
    // routes through exactly one durable finish and settlement.  This closes the
    // non-fair error-routing decision/exception-handler rows only; it does not
    // claim Python exception identity, host-callback shape rows, fair re-raise,
    // or crash-hook behavior.
    for branch_id in [
        "ORIGINAL:v24/host/worker.py:_finish_tool:1264:Raise",
        "ORIGINAL:v24/host/worker.py:_finish_tool:1267:ExceptHandler",
    ] {
        rows.push(branch(
            branch_id,
            W2C_TOOL_ERROR,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for branch_id in [
        "ORIGINAL:v24/host/worker.py:_finish_resource:1323:If",
        "ORIGINAL:v24/host/worker.py:_finish_resource:1325:If",
    ] {
        rows.push(branch(
            branch_id,
            RESOURCE_OUTCOME,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // Explicitly not authored in W2:
    // - _fair_settle_response 634/636/638/642/643: settlement-response token
    //   semantics are outside this packet's implemented behavioral evidence.
    // - _call_tool_handler 1529..1539: Python host-handler tuple/dict dynamic
    //   shape dispatch has no public Rust equivalent; ToolDispatchResult is a
    //   normalized-result validator only and is not used as substitute evidence.
    // - _prepare_tool 1246/1247: the Python scripted crash-after-started hook is
    //   not a public Rust owner behavior seam in this packet.
    // - _finish_tool 1268/1269/1289/1290 and _finish_resource
    //   1326/1329/1330/1331/1344/1345: host-exception/fair-reraise and scripted
    //   crash-after-finished branches are not observably constructible through
    //   the public Rust owner/tool/resource flow. The 1257/1263 and 1323/1325
    //   normal-outcome guards are bound only to ordinary owner-flow outcomes;
    //   their absent-handler true arms remain divergent evidence-only.  The
    //   non-fair tool error-routing rows 1264/1267 are bound only to the typed
    //   stdout-limit owner ingress above, not to host-callback exceptions.
}
