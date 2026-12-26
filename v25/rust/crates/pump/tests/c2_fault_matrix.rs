#![cfg(feature = "gate-fake")]

#[path = "c2_spine/bindings.rs"]
mod bindings;
#[path = "c2_spine/cases_fault_matrix.rs"]
mod cases_fault_matrix;
#[path = "c2_spine/evidence.rs"]
mod evidence;
#[path = "c2_spine/fake_pg.rs"]
mod fake_pg;
#[path = "c2_spine/owner_rulings.rs"]
mod owner_rulings;
#[path = "c2_spine/support.rs"]
mod support;

#[test]
#[ignore = "debug mirror; c2_spine driver is authoritative"]
fn mirror() {
    evidence::run_module_filtered("fault_matrix", cases_fault_matrix::CASES);
}
