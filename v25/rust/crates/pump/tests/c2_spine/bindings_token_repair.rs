use super::{BranchBinding, CaseBinding};

const REPLAY_TEST: &str =
    "c2_spine::cases_token_repair::c2_w22_token_fair_settle_replay_valid_recorded_once";
const MALFORMED_TEST: &str =
    "c2_spine::cases_token_repair::c2_w22_token_fair_malformed_response_fail_closed_matrix";

fn exact(case_id: &str, test_id: &str) -> CaseBinding {
    CaseBinding {
        case_id: case_id.to_owned(),
        test_id: test_id.to_owned(),
        basis: "exact",
        required_test_ids: vec![test_id.to_owned()],
    }
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    rows.push(exact(
        "C2.TOKEN.fair_entry_shared_spine.settle_replay",
        REPLAY_TEST,
    ));
    rows.push(exact(
        "C2.TOKEN.fair_entry_shared_spine.malformed_response",
        MALFORMED_TEST,
    ));
}

pub(super) fn append_branches(_rows: &mut Vec<BranchBinding>) {
    // W22 is scoped to the two ordinary fair case rows only. Existing
    // `_fair_settle_response` branch bindings are left for the W21 reconciliation
    // because the owner.rs source pins and stale OD-8 premise are still blocked.
}
