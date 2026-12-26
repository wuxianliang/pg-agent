use super::{BranchBinding, BranchBindingBasis, CaseBinding};

const PINS_CONTRACT: &str =
    "c2_spine::cases_r2_rejection::c2_r2_pins_page_contract_rejection_and_positive_controls";
const ZERO_EFFECT: &str =
    "c2_spine::cases_r2_rejection::c2_r2_pin_rejection_window_zero_effect_witness";
const W3_PINS: &str =
    "c2_spine::cases_w3::c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors";
const SELECTION_EQ: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";

fn case(case_id: &str, mut required_test_ids: Vec<String>) -> CaseBinding {
    assert!(
        required_test_ids.iter().any(|test| test == PINS_CONTRACT),
        "r2 repair case binding must include the pin contract test"
    );
    CaseBinding {
        case_id: case_id.to_owned(),
        test_id: PINS_CONTRACT.to_owned(),
        basis: "exact",
        required_test_ids: {
            required_test_ids.push(SELECTION_EQ.to_owned());
            required_test_ids.sort();
            required_test_ids.dedup();
            required_test_ids
        },
    }
}

fn worker_branch(line: u32, kind: &str) -> String {
    format!("ORIGINAL:v24/host/worker.py:_run_pins:{line}:{kind}")
}

fn branch(line: u32, kind: &str, extra_required: &[&str]) -> BranchBinding {
    let mut required = vec![PINS_CONTRACT.to_owned(), SELECTION_EQ.to_owned()];
    required.extend(extra_required.iter().map(|test| (*test).to_owned()));
    required.sort();
    required.dedup();
    BranchBinding {
        branch_id: worker_branch(line, kind),
        test_id: PINS_CONTRACT.to_owned(),
        basis: BranchBindingBasis::BehaviorEquivalence,
        required_test_ids: required,
    }
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    rows.push(case(
        "C2.HISTORY-PINS.fair_entry_shared_spine.fair_duplicate_pin",
        vec![PINS_CONTRACT.to_owned()],
    ));
    rows.push(case(
        "C2.HISTORY-PINS.fair_entry_shared_spine.fair_nonadvancing_cursor",
        vec![PINS_CONTRACT.to_owned(), ZERO_EFFECT.to_owned()],
    ));
    rows.push(case(
        "C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid",
        vec![PINS_CONTRACT.to_owned(), W3_PINS.to_owned()],
    ));

    // Explicitly not authored here:
    // - C2.HISTORY-PINS.single_entry_shared_spine.fair_duplicate_pin
    // - C2.HISTORY-PINS.single_entry_shared_spine.fair_nonadvancing_cursor
    // Exact non-fair Python _run_pins does not perform the fair-only ordering,
    // duplicate, or cursor-advance checks. The always-strict shared-spine repair
    // therefore needs an explicit owner amendment before those single-entry rows
    // can be closed honestly.
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    for (line, kind, extra) in [
        (1386, "ExceptHandler", &[][..]),
        (1387, "Raise", &[][..]),
        (1388, "If", &[][..]),
        (1389, "Raise", &[][..]),
        (1391, "If", &[ZERO_EFFECT][..]),
        (1393, "Raise", &[ZERO_EFFECT][..]),
    ] {
        rows.push(branch(line, kind, extra));
    }

    // Explicitly not authored:
    // - 1380 If: the Python branch is conditional on _fair_active, while the C2
    //   owner repair validates the shared consumer unconditionally. This packet
    //   does not claim that conditional mode-selection branch.
    // - 1401/1402/1403, 1407/1408, 1409/1410: exact Python cursor equality and
    //   ordering make these later defensive branches unreachable for canonical
    //   UUID pins. They remain open rather than being closed by divergence or
    //   merged-spine substitution.
}
