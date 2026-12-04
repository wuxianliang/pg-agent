use super::{BranchBinding, BranchBindingBasis, CaseBinding, exact};

fn test_id(case: &str) -> String {
    format!("c2_spine::cases_w3::{case}")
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
    branch_id: String,
    test: &str,
    basis: BranchBindingBasis,
    extra_required: &[&str],
) -> BranchBinding {
    let primary = test_id(test);
    let mut required = vec![primary.clone()];
    for extra in extra_required {
        let extra = test_id(extra);
        if !required.contains(&extra) {
            required.push(extra);
        }
    }
    BranchBinding {
        branch_id,
        test_id: primary,
        basis,
        required_test_ids: required,
    }
}

const NOIO: &str = "c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial";
const PAYLOADS: &str = "c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus";
const ALREADY: &str = "c2_w3_already_prepared_reuses_durable_prepare_without_duplicate";
const RECOVERY: &str = "c2_w3_crash_recovery_prepared_and_started_do_not_reexecute";
const PINS: &str = "c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors";
const HISTORY: &str = "c2_w3_history_journal_table_replays_seed_append_and_tool_order";
const BUILD: &str = "c2_w3_provider_build_table_covers_presend_branches";
const CLOCK: &str = "c2_w3_prepare_lease_clock_boundary_exactness";
const PREPARE_RESIDUAL: &str = "c2_w3b_prepare_preflight_order_and_credential_boundary";
const ENTRIES: [&str; 2] = ["single", "fair"];

fn prepare_case_id(entry: &str, variant: &str) -> String {
    format!("C2.PREPARE-MODEL.{entry}_entry_shared_spine.{variant}")
}

fn pins_case_id(entry: &str, variant: &str) -> String {
    format!("C2.HISTORY-PINS.{entry}_entry_shared_spine.{variant}")
}

pub(super) fn append_cases(rows: &mut Vec<CaseBinding>) {
    // Preserve the two pre-wave bindings that were already honestly executable.
    rows.push(exact(
        "C2.PREPARE-MODEL.single_entry_shared_spine.adapter_absent",
        "cases_owner_flow",
        "no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started",
    ));
    rows.push(exact(
        "C2.PREPARE-MODEL.single_entry_shared_spine.pins_unavailable",
        "cases_red_falsifiers",
        "run_pins_error_never_sends_a_silently_toolless_model_request",
    ));

    rows.push(exact_case(
        prepare_case_id("fair", "adapter_absent"),
        NOIO,
        &[],
    ));
    rows.push(exact_case(
        prepare_case_id("fair", "pins_unavailable"),
        PINS,
        &[],
    ));

    for entry in ENTRIES {
        rows.push(exact_case(
            prepare_case_id(entry, "AdapterFailure"),
            NOIO,
            &[],
        ));
        rows.push(exact_case(
            prepare_case_id(entry, "lease_minus1"),
            NOIO,
            &[CLOCK],
        ));
        rows.push(exact_case(
            prepare_case_id(entry, "lease_equal"),
            CLOCK,
            &[],
        ));
        rows.push(exact_case(
            prepare_case_id(entry, "already_prepared"),
            ALREADY,
            &[],
        ));
        for variant in [
            "start_seed",
            "spawn_seed",
            "steer_append",
            "respond_canonical_append",
        ] {
            rows.push(exact_case(prepare_case_id(entry, variant), PAYLOADS, &[]));
        }
        rows.push(exact_case(
            prepare_case_id(entry, "lease_plus1"),
            PAYLOADS,
            &[CLOCK],
        ));
        for variant in ["crash_after_prepared", "crash_after_started"] {
            rows.push(exact_case(prepare_case_id(entry, variant), RECOVERY, &[]));
        }
        for variant in [
            "pins_empty",
            "released_filter",
            "multipage",
            "pin_read_error",
        ] {
            rows.push(exact_case(pins_case_id(entry, variant), PINS, &[]));
        }
        if entry == "single" {
            rows.push(exact_case(pins_case_id(entry, "cursor_invalid"), PINS, &[]));
        }
        for variant in [
            "first_seed",
            "later_seed_ignored",
            "steer_respond",
            "reasoning_exact",
            "parent_ordinal_order",
            "missing_parent",
            "noio_no_fake_history",
        ] {
            rows.push(exact_case(pins_case_id(entry, variant), HISTORY, &[]));
        }
    }

    // Explicitly UNBOUND:
    // - preflight_rejected single/fair: Rust has no separate model preflight seam;
    //   credential absence is folded into provider::build after claim-time pin reads.
    // - build_unclassified_presend single/fair: Rust provider::build is a closed
    //   KnownPreSendFailure enum with no public unclassified exception path.
    // - fair_duplicate_pin/fair_nonadvancing_cursor single/fair: Rust read_run_pins
    //   does not implement the Python fair-only ordering/advance contract checks.
}

fn worker_branch(function: &str, line: u32, kind: &str) -> String {
    format!("ORIGINAL:v24/host/worker.py:{function}:{line}:{kind}")
}

fn deepseek_branch(function: &str, line: u32, kind: &str) -> String {
    format!("ORIGINAL:v24/host/deepseek.py:{function}:{line}:{kind}")
}

pub(super) fn append_branches(rows: &mut Vec<BranchBinding>) {
    rows.push(branch(
        worker_branch("_pending", 1087, "Return"),
        PAYLOADS,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));
    rows.push(branch(
        worker_branch("_base_payload", 1100, "Return"),
        PAYLOADS,
        BranchBindingBasis::BehaviorEquivalence,
        &[],
    ));

    for (line, kind, test, extra) in [
        (1113, "If", NOIO, &[PAYLOADS][..]),
        (1114, "Return", NOIO, &[PAYLOADS][..]),
        (1125, "If", PINS, &[][..]),
        (1126, "Return", PINS, &[][..]),
        (1131, "ExceptHandler", NOIO, &[PAYLOADS][..]),
        (1132, "Return", NOIO, &[PAYLOADS][..]),
        (1138, "If", PAYLOADS, &[][..]),
        (1140, "If", PAYLOADS, &[][..]),
        (1142, "If", ALREADY, &[PAYLOADS][..]),
        (1154, "If", NOIO, &[CLOCK, PAYLOADS][..]),
        (1155, "Return", NOIO, &[CLOCK, PAYLOADS][..]),
        (1169, "Return", PAYLOADS, &[][..]),
    ] {
        rows.push(branch(
            worker_branch("_prepare_model", line, kind),
            test,
            BranchBindingBasis::BehaviorEquivalence,
            extra,
        ));
    }

    for (line, kind) in [
        (1376, "If"),
        (1394, "If"),
        (1395, "Return"),
        (1398, "If"),
        (1399, "Return"),
        (1412, "If"),
        (1413, "Return"),
    ] {
        rows.push(branch(
            worker_branch("_run_pins", line, kind),
            PINS,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [
        (1427, "If"),
        (1428, "If"),
        (1431, "If"),
        (1434, "If"),
        (1435, "If"),
        (1440, "If"),
        (1444, "If"),
        (1449, "If"),
        (1456, "Return"),
    ] {
        rows.push(branch(
            worker_branch("_history", line, kind),
            HISTORY,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [(198, "If"), (199, "Return"), (200, "Return")] {
        rows.push(branch(
            deepseek_branch("preflight", line, kind),
            PREPARE_RESIDUAL,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    for (line, kind) in [
        (213, "If"),
        (214, "Raise"),
        (216, "If"),
        (217, "Raise"),
        (219, "If"),
        (220, "Raise"),
        (223, "If"),
        (224, "Raise"),
        (231, "If"),
        (236, "If"),
        (237, "Raise"),
        (240, "If"),
        (242, "If"),
        (243, "Raise"),
        (247, "If"),
        (248, "If"),
        (249, "Raise"),
        (252, "Return"),
    ] {
        rows.push(branch(
            deepseek_branch("build", line, kind),
            BUILD,
            BranchBindingBasis::BehaviorEquivalence,
            &[],
        ));
    }

    // Explicitly not authored:
    // - _prepare_model 1118/1119: no separate Rust preflight seam or equivalent
    //   pre-pin ordering exists. DeepSeek preflight 198/199/200 are bound above
    //   only as the pure credential-presence decision, not worker ordering.
    // - _prepare_model 1149/1150/1164/1165: Python scripted crash-after hooks are
    //   not public Rust owner seams; recovery-state tests do not execute those hooks.
    // - _run_pins fair-only 1380/1386/1387/1388/1389/1391/1393/1401/1402/1403/
    //   1407/1408/1409/1410: Rust has no fair ordering/duplicate/cursor-advance
    //   validation behavior to observe.
}
