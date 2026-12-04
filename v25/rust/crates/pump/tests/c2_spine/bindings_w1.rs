use super::{BranchBinding, BranchBindingBasis, CaseBinding, exact};

const APPROVAL_READ: &str = "c2_spine::cases_w1::c2_w1_plugin_approval_request_read_table";
const REGISTRY_MUTATION: &str =
    "c2_spine::cases_w1::c2_w1_plugin_approval_registry_and_mutation_table";
const VALIDATOR: &str = "c2_spine::cases_w1::c2_w1_plugin_v2_result_validator_table";
const WIRE: &str = "c2_spine::cases_w1::c2_w1_plugin_v2_wire_execution_table";
const RESOURCE: &str = "c2_spine::cases_w1::c2_w1_resource_handler_shape_table";
const V1_SUCCESS: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_v1_invoke_script_required_plus1_reaches_spawn";
const V2_LEASE_MINUS1: &str = "c2_spine::cases_toollease::c2_toollease_matrix_v2_invoke_script_required_minus1_capture_stage_no_io_zero_spawn";

fn w1_case(case_id: String, case: &str) -> CaseBinding {
    exact(&case_id, "cases_w1", case)
}

fn branch(
    rows: &mut Vec<BranchBinding>,
    function: &str,
    node: &str,
    test_id: &str,
    required: &[&str],
) {
    rows.push(BranchBinding {
        branch_id: format!("ORIGINAL:v24/host/plugins.py:{function}:{node}"),
        test_id: test_id.to_owned(),
        basis: BranchBindingBasis::BehaviorEquivalence,
        required_test_ids: required.iter().map(|id| (*id).to_owned()).collect(),
    });
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    for entry in ["single_entry_shared_spine", "fair_entry_shared_spine"] {
        for variant in [
            "bad_request",
            "bad_key",
            "bad_args",
            "pin_missing",
            "pin_read_error",
            "pin_not_found",
            "pin_bad_cursor",
            "install_id_bad",
            "install_read_error",
            "install_not_found",
            "install_bad_cursor",
        ] {
            rows.push(w1_case(
                format!("C2.PLUGIN-APPROVAL.{entry}.{variant}"),
                "c2_w1_plugin_approval_request_read_table",
            ));
        }
        for variant in [
            "five_field_mismatch",
            "descriptor_mismatch",
            "digest_mismatch",
            "key_mismatch",
            "artifact_mutation",
            "runtime_mutation",
            "resource_failure_blocks",
        ] {
            rows.push(w1_case(
                format!("C2.PLUGIN-APPROVAL.{entry}.{variant}"),
                "c2_w1_plugin_approval_registry_and_mutation_table",
            ));
        }
        rows.push(CaseBinding {
            case_id: format!("C2.PLUGIN-APPROVAL.{entry}.approval_revision_mutation"),
            test_id: REGISTRY_MUTATION.to_owned(),
            basis: "behavioral_equivalent",
            required_test_ids: vec![REGISTRY_MUTATION.to_owned()],
        });
        for variant in [
            "args_codec_error",
            "args_budget_over",
            "argument_schema",
            "value_codec_error",
            "value_over",
            "output_schema",
            "invalid_content",
            "measure_error",
            "content_over",
            "meta_over",
            "path_invalid",
            "builtin_meta",
            "page_error",
            "renderer_unapproved",
            "render_failed",
            "fallback_message",
        ] {
            rows.push(w1_case(
                format!("C2.PLUGIN-V2-RESULT.{entry}.{variant}"),
                "c2_w1_plugin_v2_result_validator_table",
            ));
        }
        for variant in [
            "workspace_invalid",
            "preflight_rejected",
            "wire_unknown",
            "wire_failure",
            "wire_success",
        ] {
            rows.push(w1_case(
                format!("C2.PLUGIN-V2-RESULT.{entry}.{variant}"),
                "c2_w1_plugin_v2_wire_execution_table",
            ));
        }
    }
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    for node in [
        "380:If",
        "381:Raise",
        "384:If",
        "388:If",
        "389:Raise",
        "391:If",
        "393:If",
        "394:Raise",
        "396:If",
        "397:Raise",
    ] {
        branch(rows, "_pin", node, APPROVAL_READ, &[APPROVAL_READ]);
    }
    branch(rows, "_pin", "392:Return", WIRE, &[APPROVAL_READ, WIRE]);

    for node in [
        "357:If",
        "358:Raise",
        "361:If",
        "366:If",
        "367:Raise",
        "371:If",
        "372:Raise",
        "374:If",
        "375:Raise",
    ] {
        branch(rows, "_install", node, APPROVAL_READ, &[APPROVAL_READ]);
    }
    branch(rows, "_install", "369:If", WIRE, &[APPROVAL_READ, WIRE]);
    branch(rows, "_install", "370:Return", WIRE, &[APPROVAL_READ, WIRE]);

    branch(rows, "_tool", "105:If", APPROVAL_READ, &[APPROVAL_READ]);
    branch(rows, "_tool", "106:Raise", APPROVAL_READ, &[APPROVAL_READ]);
    branch(rows, "_tool", "110:If", WIRE, &[WIRE, V1_SUCCESS]);
    branch(rows, "_tool", "111:Return", WIRE, &[WIRE]);
    branch(rows, "_tool", "112:Return", V1_SUCCESS, &[V1_SUCCESS]);

    branch(rows, "tool_handler", "86:Return", WIRE, &[WIRE]);
    branch(
        rows,
        "tool_handler",
        "87:ExceptHandler",
        APPROVAL_READ,
        &[APPROVAL_READ],
    );
    branch(
        rows,
        "tool_handler",
        "89:Return",
        APPROVAL_READ,
        &[APPROVAL_READ],
    );

    branch(
        rows,
        "_tool_v1",
        "117:If",
        REGISTRY_MUTATION,
        &[REGISTRY_MUTATION],
    );
    branch(
        rows,
        "_tool_v1",
        "118:Raise",
        REGISTRY_MUTATION,
        &[REGISTRY_MUTATION],
    );
    branch(rows, "_tool_v1", "123:If", V1_SUCCESS, &[V1_SUCCESS]);
    branch(rows, "_tool_v1", "124:Return", V1_SUCCESS, &[V1_SUCCESS]);
    branch(rows, "_tool_v1", "129:If", WIRE, &[WIRE]);
    branch(rows, "_tool_v1", "130:Return", WIRE, &[WIRE]);
    branch(rows, "_tool_v1", "135:Return", WIRE, &[WIRE]);

    for (node, test, required) in [
        ("144:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("145:Return", VALIDATOR, &[VALIDATOR][..]),
        ("148:If", VALIDATOR, &[VALIDATOR][..]),
        ("149:Return", VALIDATOR, &[VALIDATOR][..]),
        ("154:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("155:Return", VALIDATOR, &[VALIDATOR][..]),
        ("159:If", WIRE, &[WIRE][..]),
        ("161:Return", WIRE, &[WIRE][..]),
        ("173:If", V2_LEASE_MINUS1, &[V2_LEASE_MINUS1][..]),
        ("174:Return", V2_LEASE_MINUS1, &[V2_LEASE_MINUS1][..]),
        ("182:If", WIRE, &[WIRE][..]),
        ("183:Return", WIRE, &[WIRE][..]),
        ("184:If", WIRE, &[WIRE][..]),
        ("187:Return", WIRE, &[WIRE][..]),
        ("194:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("195:Return", VALIDATOR, &[VALIDATOR][..]),
        ("198:If", VALIDATOR, &[VALIDATOR][..]),
        ("199:Return", VALIDATOR, &[VALIDATOR][..]),
        ("204:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("205:Return", VALIDATOR, &[VALIDATOR][..]),
        ("210:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("211:Return", VALIDATOR, &[VALIDATOR][..]),
        ("216:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("219:Return", VALIDATOR, &[VALIDATOR][..]),
        ("222:ExceptHandler", VALIDATOR, &[VALIDATOR][..]),
        ("223:Return", VALIDATOR, &[VALIDATOR][..]),
        ("226:If", VALIDATOR, &[VALIDATOR][..]),
        ("228:Return", VALIDATOR, &[VALIDATOR][..]),
        ("231:Return", WIRE, &[WIRE, VALIDATOR][..]),
        ("232:ExceptHandler", WIRE, &[WIRE, APPROVAL_READ][..]),
        ("234:Return", WIRE, &[WIRE, APPROVAL_READ][..]),
    ] {
        branch(rows, "_tool_v2", node, test, required);
    }

    branch(
        rows,
        "_v2_failure",
        "244:Return",
        VALIDATOR,
        &[VALIDATOR, WIRE],
    );
    branch(rows, "_v2_unknown", "254:Return", WIRE, &[VALIDATOR, WIRE]);
    branch(rows, "_v2_success", "263:Return", WIRE, &[VALIDATOR, WIRE]);

    branch(rows, "_instance_failure", "272:If", VALIDATOR, &[VALIDATOR]);
    branch(
        rows,
        "_instance_failure",
        "278:Return",
        VALIDATOR,
        &[VALIDATOR],
    );
    branch(
        rows,
        "_instance_failure",
        "279:ExceptHandler",
        VALIDATOR,
        &[VALIDATOR],
    );
    branch(
        rows,
        "_instance_failure",
        "280:Return",
        VALIDATOR,
        &[VALIDATOR],
    );

    branch(rows, "resource_handler", "93:If", RESOURCE, &[RESOURCE]);
    branch(rows, "resource_handler", "94:Return", RESOURCE, &[RESOURCE]);
    branch(rows, "resource_handler", "95:If", RESOURCE, &[RESOURCE]);
    branch(rows, "resource_handler", "96:Return", RESOURCE, &[RESOURCE]);
}
