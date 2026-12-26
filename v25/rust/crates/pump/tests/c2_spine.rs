#![cfg(feature = "gate-fake")]

#[path = "c2_spine/bindings.rs"]
mod bindings;
#[path = "c2_spine/cases_fault_matrix.rs"]
mod cases_fault_matrix;
#[path = "c2_spine/cases_owner_flow.rs"]
mod cases_owner_flow;
#[path = "c2_spine/cases_owner_residual.rs"]
mod cases_owner_residual;
#[path = "c2_spine/cases_owner_rulings.rs"]
mod cases_owner_rulings;
#[path = "c2_spine/cases_r2_rejection.rs"]
mod cases_r2_rejection;
#[path = "c2_spine/cases_red_falsifiers.rs"]
mod cases_red_falsifiers;
#[path = "c2_spine/cases_token_repair.rs"]
mod cases_token_repair;
#[path = "c2_spine/cases_toollease.rs"]
mod cases_toollease;
#[path = "c2_spine/cases_units.rs"]
mod cases_units;
#[path = "c2_spine/cases_vector_delta.rs"]
mod cases_vector_delta;
#[path = "c2_spine/cases_w1.rs"]
mod cases_w1;
#[path = "c2_spine/cases_w10.rs"]
mod cases_w10;
#[path = "c2_spine/cases_w11.rs"]
mod cases_w11;
#[path = "c2_spine/cases_w12.rs"]
mod cases_w12;
#[path = "c2_spine/cases_w13.rs"]
mod cases_w13;
#[path = "c2_spine/cases_w2.rs"]
mod cases_w2;
#[path = "c2_spine/cases_w3.rs"]
mod cases_w3;
#[path = "c2_spine/cases_w4.rs"]
mod cases_w4;
#[path = "c2_spine/cases_w5.rs"]
mod cases_w5;
#[path = "c2_spine/cases_w6.rs"]
mod cases_w6;
#[path = "c2_spine/cases_w7.rs"]
mod cases_w7;
#[path = "c2_spine/cases_w8.rs"]
mod cases_w8;
#[path = "c2_spine/cases_w9.rs"]
mod cases_w9;
#[path = "c2_spine/cases_wire.rs"]
mod cases_wire;
#[path = "c2_spine/evidence.rs"]
mod evidence;
#[path = "c2_spine/fake_pg.rs"]
mod fake_pg;
#[path = "c2_spine/owner_rulings.rs"]
mod owner_rulings;
#[path = "c2_spine/replacement_l3_receipt.rs"]
mod replacement_l3_receipt;
#[path = "c2_spine/support.rs"]
mod support;
#[path = "c2_spine/tool_fixture.rs"]
mod tool_fixture;

use std::time::Instant;

fn run_module_cases(
    module: &str,
    cases: &'static [evidence::Case],
    reverse: bool,
    outcomes: &mut Vec<evidence::CaseOutcome>,
) {
    let mut ordered = cases.iter().collect::<Vec<_>>();
    ordered.sort_by(|left, right| left.test_id.cmp(right.test_id));
    if reverse {
        ordered.reverse();
    }
    println!(
        "c2 driver module {module}: {} cases{}",
        ordered.len(),
        if reverse { " reverse" } else { "" }
    );
    for case in ordered {
        println!("c2 driver case {}", case.test_id);
        outcomes.push(evidence::run_case(case));
    }
}

#[test]
fn c2_authoritative_aggregation_driver() {
    let started = Instant::now();
    evidence::install_collector();
    let seed = support::seed();
    let reverse = seed == 25;
    let mut outcomes = Vec::new();
    run_module_cases("units", cases_units::CASES, reverse, &mut outcomes);
    run_module_cases("wire", cases_wire::CASES, reverse, &mut outcomes);
    run_module_cases(
        "owner_flow",
        cases_owner_flow::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "r2_repairs",
        cases_r2_rejection::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "token_repair",
        cases_token_repair::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "vector_delta",
        cases_vector_delta::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "fault_matrix",
        cases_fault_matrix::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "red_falsifiers",
        cases_red_falsifiers::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases("toollease", cases_toollease::CASES, reverse, &mut outcomes);
    run_module_cases("w1", cases_w1::CASES, reverse, &mut outcomes);
    run_module_cases("w2", cases_w2::CASES, reverse, &mut outcomes);
    run_module_cases("w3", cases_w3::CASES, reverse, &mut outcomes);
    run_module_cases("w4", cases_w4::CASES, reverse, &mut outcomes);
    run_module_cases("w5", cases_w5::CASES, reverse, &mut outcomes);
    run_module_cases("w6", cases_w6::CASES, reverse, &mut outcomes);
    run_module_cases("w7", cases_w7::CASES, reverse, &mut outcomes);
    run_module_cases("w8", cases_w8::CASES, reverse, &mut outcomes);
    run_module_cases("w9", cases_w9::CASES, reverse, &mut outcomes);
    run_module_cases("w10", cases_w10::CASES, reverse, &mut outcomes);
    run_module_cases("w11", cases_w11::CASES, reverse, &mut outcomes);
    run_module_cases("w12", cases_w12::CASES, reverse, &mut outcomes);
    run_module_cases("w13", cases_w13::CASES, reverse, &mut outcomes);
    run_module_cases(
        "owner_rulings",
        cases_owner_rulings::CASES,
        reverse,
        &mut outcomes,
    );
    run_module_cases(
        "owner_residual",
        cases_owner_residual::CASES,
        reverse,
        &mut outcomes,
    );

    if let Some(seed_dir) = std::env::var_os("PG_AGENT_C2_SEED_DIR") {
        let seed_dir = std::path::PathBuf::from(seed_dir);
        let closure = evidence::generate_closure(&seed_dir, &outcomes);
        let wall_seconds = started.elapsed().as_secs_f64();
        evidence::write_driver_result(&seed_dir, seed, wall_seconds, &outcomes, &closure);
    }

    let failed = outcomes
        .iter()
        .filter(|outcome| outcome.status != "pass")
        .map(|outcome| outcome.test_id.clone())
        .collect::<Vec<_>>();
    assert!(
        failed.is_empty(),
        "c2 authoritative driver case failures (artifact already written when PG_AGENT_C2_SEED_DIR is set): {failed:?}"
    );
}

#[test]
#[ignore = "debug mirror; c2_spine driver is authoritative"]
fn token_repair_mirror() {
    evidence::run_module_filtered("token_repair", cases_token_repair::CASES);
}

#[test]
#[ignore = "debug mirror; c2_spine driver is authoritative"]
fn owner_residual_mirror() {
    evidence::run_module_filtered("owner_residual", cases_owner_residual::CASES);
}

#[test]
#[ignore = "subprocess carrier for the non-UTF8 environment probe"]
fn non_utf8_environment_probe_child() {
    cases_red_falsifiers::non_utf8_environment_probe_child();
}

#[test]
#[ignore = "subprocess carrier for the R5 no-PostgreSQL mechanics probe"]
fn r5_mechanics_probe_child() {
    cases_owner_residual::r5_mechanics_probe_child();
}
