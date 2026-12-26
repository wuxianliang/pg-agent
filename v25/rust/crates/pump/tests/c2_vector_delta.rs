#![cfg(feature = "gate-fake")]

#[path = "c2_spine/bindings.rs"]
mod bindings;
#[path = "c2_spine/cases_vector_delta.rs"]
mod cases_vector_delta;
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
    evidence::run_module_filtered("vector_delta", cases_vector_delta::CASES);
}
