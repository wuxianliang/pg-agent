use super::{BranchBinding, CaseBinding};

fn w12_test(case: &str) -> String {
    format!("c2_spine::cases_w12::{case}")
}
fn toollease_test(case: &str) -> String {
    format!("c2_spine::cases_toollease::{case}")
}

const CLOCK: &str = "c2_w12_clock_bracket_required_minus1_equal_plus1";
const IDENTITY: &str = "c2_w12_clock_identity_stale_token_epoch_generation";
const PREFLIGHT: &str = "c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn";
const MARGIN: &str = "c2_w12_preflight_elapsed_margin_calibration";
const AUTHORITY: &str = "c2_w12_authority_citations_f1_f2_f3";
const PARTITION: &str = "c2_w12_partition_witness_required_plus_category";
const WITNESS: &str = "c2_w12_witness_collapse_records_machine_determinants";
const STABILITY: &str = "c2_w12_zz_stability_matrix_20_repetitions_controlled_load";
const SELECTION_EQ: &str = "c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const LANGUAGE_EQ: &str = "c2_toollease_matrix_per_language_declaration_digest_artifact_mode";

fn matrix_rep(mode: &str, class: &str, boundary: &str) -> String {
    let boundary = if boundary == "required-1" {
        "required_minus1"
    } else {
        "required_plus1"
    };
    format!("c2_w12_matrix_{mode}_{class}_{boundary}")
}

fn matrix_required(rep: &str, plus: bool) -> Vec<String> {
    let mut rows = vec![
        w12_test(rep),
        w12_test(WITNESS),
        w12_test(STABILITY),
        w12_test(CLOCK),
        w12_test(AUTHORITY),
        toollease_test(SELECTION_EQ),
        toollease_test(LANGUAGE_EQ),
    ];
    if plus {
        rows.push(w12_test(PARTITION));
    }
    rows
}

fn push_case(
    rows: &mut Vec<CaseBinding>,
    case_id: String,
    primary: String,
    basis: &'static str,
    required: Vec<String>,
) {
    rows.push(CaseBinding {
        case_id,
        test_id: primary,
        basis,
        required_test_ids: required,
    });
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    // Oracle-adjudicated label semantics: `.required±1` is a strict comparison
    // category at the fresh-now gate, not a literal lease offset at capture.
    // Below rows use literal R-1ms at claim.  Above rows use R+5000ms at claim
    // (minimum 1s and >10x the measured conservative flow upper bound), with a
    // mandatory partition witness showing R+1 and R+M take the same branch for
    // every lease comparison on this owner path.  The evidence explicitly does
    // not claim remaining == R+1 at any owner-flow gate.
    for selection in ["single", "fair"] {
        for mode in ["v1_invoke", "v2_invoke", "prepare", "release", "inspect"] {
            for language in ["python", "javascript", "typescript", "go", "rust", "swift"] {
                let class = match language {
                    "python" | "javascript" | "typescript" => "script",
                    "go" | "rust" | "swift" => "executable",
                    _ => unreachable!(),
                };
                for boundary in ["required-1", "required+1"] {
                    let rep = matrix_rep(mode, class, boundary);
                    push_case(
                        rows,
                        format!("C2.TOOLLEASE.MATRIX.{selection}.{mode}.{language}.{boundary}"),
                        w12_test(&rep),
                        "representative_many_to_one",
                        matrix_required(&rep, boundary == "required+1"),
                    );
                }
            }
        }
    }

    for entry in ["single", "fair"] {
        let minus = matrix_rep("v1_invoke", "script", "required-1");
        push_case(
            rows,
            format!("C2.TOOLLEASE.{entry}_entry_shared_spine.required_minus1"),
            w12_test(&minus),
            "exact",
            matrix_required(&minus, false),
        );
        let plus = matrix_rep("v1_invoke", "script", "required+1");
        push_case(
            rows,
            format!("C2.TOOLLEASE.{entry}_entry_shared_spine.required_plus1"),
            w12_test(&plus),
            "exact",
            matrix_required(&plus, true),
        );
        // Spine equality is clock-level equality plus the strict owner-flow
        // bracket.  This does not close any W13 MATRIX `.required` row.
        let mut equality_required = vec![
            w12_test(CLOCK),
            w12_test(&minus),
            w12_test(&plus),
            w12_test(PARTITION),
            w12_test(STABILITY),
            w12_test(AUTHORITY),
        ];
        equality_required.dedup();
        push_case(
            rows,
            format!("C2.TOOLLEASE.{entry}_entry_shared_spine.required_equal"),
            w12_test(CLOCK),
            "clock_equality_plus_owner_flow_bracket",
            equality_required,
        );
        for variant in ["stale_token", "stale_epoch"] {
            push_case(
                rows,
                format!("C2.TOOLLEASE.{entry}_entry_shared_spine.{variant}"),
                w12_test(IDENTITY),
                "exact",
                vec![w12_test(IDENTITY)],
            );
        }
        // Distinct row: capture/admit passes with literal R+1ms, elapsed time
        // crosses below R, and spawn-immediate refuses.  It is deliberately not
        // evidence for `.required+1` and does not require that case.
        push_case(
            rows,
            format!("C2.TOOLLEASE.{entry}_entry_shared_spine.preflight_elapsed_crosses_boundary"),
            w12_test(PREFLIGHT),
            "exact",
            vec![
                w12_test(PREFLIGHT),
                w12_test(MARGIN),
                w12_test(STABILITY),
                toollease_test(SELECTION_EQ),
            ],
        );
    }

    // Explicitly UNBOUND in W12: single/fair `.missing_sample`.  The missing
    // linear admission witness/typestate is sealed inside the owner internals;
    // no public behavioral path can execute a tool/resource without it.
}

pub(super) fn append_branches(_rows: &mut Vec<BranchBinding>) {
    // No W12 branch bindings are added.  Four `_prepare_tool` branch obligations
    // are already closed by W2 and duplicate IDs are rejected.  The remaining
    // line-1246/1247 Python branches are the `crash_after == "started"` test
    // fault hook and its raise; there is no Rust public runtime seam that can
    // crash after dispatch_started but before return without editing product or
    // shared harness code.
}
