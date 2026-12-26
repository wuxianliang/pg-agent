use super::{BranchBinding, CaseBinding};

fn w12_test(case: &str) -> String {
    format!("c2_spine::cases_w12::{case}")
}

fn w13_test(case: &str) -> String {
    format!("c2_spine::cases_w13::{case}")
}

fn toollease_test(case: &str) -> String {
    format!("c2_spine::cases_toollease::{case}")
}

const CLOCK_MATRIX_W13: &str = "c2_w13_clock_matrix_required_per_key_bracket";
const WITNESS_W13: &str = "c2_w13_required_collapse_witness_machine_determinants";
const CLOCK_W12: &str = "c2_w12_clock_bracket_required_minus1_equal_plus1";
const AUTHORITY_W12: &str = "c2_w12_authority_citations_f1_f2_f3";
const PARTITION_W12: &str = "c2_w12_partition_witness_required_plus_category";
const WITNESS_W12: &str = "c2_w12_witness_collapse_records_machine_determinants";
const STABILITY_W12: &str = "c2_w12_zz_stability_matrix_20_repetitions_controlled_load";
const SELECTION_EQ: &str = "c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const LANGUAGE_EQ: &str = "c2_toollease_matrix_per_language_declaration_digest_artifact_mode";

fn artifact_class(language: &str) -> &'static str {
    match language {
        "python" | "javascript" | "typescript" => "script",
        "go" | "rust" | "swift" => "executable",
        _ => unreachable!("unknown TOOLLEASE matrix language"),
    }
}

fn matrix_rep(mode: &str, class: &str, boundary: &str) -> String {
    let boundary = if boundary == "required-1" {
        "required_minus1"
    } else {
        "required_plus1"
    };
    format!("c2_w12_matrix_{mode}_{class}_{boundary}")
}

fn required_ids_for_exact_row(mode: &str, class: &str) -> Vec<String> {
    vec![
        w13_test(CLOCK_MATRIX_W13),
        w13_test(WITNESS_W13),
        w12_test(CLOCK_W12),
        w12_test(&matrix_rep(mode, class, "required-1")),
        w12_test(&matrix_rep(mode, class, "required+1")),
        w12_test(WITNESS_W12),
        w12_test(STABILITY_W12),
        w12_test(AUTHORITY_W12),
        w12_test(PARTITION_W12),
        toollease_test(SELECTION_EQ),
        toollease_test(LANGUAGE_EQ),
    ]
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    // OQ-2A closes exact `.required` rows only as clock-level equality plus a
    // strict owner-flow below/above bracket.  The per-key clock artifact is
    // table-driven and row-level; W12 supplies the owner-flow representatives
    // and stability/partition/authority evidence.  The exact-row witness maps
    // every member key to those same-key bracket rows under OQ-6A.  No binding
    // here uses or depends on `preflight_elapsed_crosses_boundary`, and none
    // claims owner-flow `remaining == R`.
    for selection in ["single", "fair"] {
        for mode in ["v1_invoke", "v2_invoke", "prepare", "release", "inspect"] {
            for language in ["python", "javascript", "typescript", "go", "rust", "swift"] {
                let class = artifact_class(language);
                rows.push(CaseBinding {
                    case_id: format!("C2.TOOLLEASE.MATRIX.{selection}.{mode}.{language}.required"),
                    test_id: w13_test(CLOCK_MATRIX_W13),
                    basis: "clock_equality_plus_owner_flow_bracket",
                    required_test_ids: required_ids_for_exact_row(mode, class),
                });
            }
        }
    }
}

pub(super) fn append_branches(_rows: &mut Vec<BranchBinding>) {}
