#![cfg(feature = "gate-fake")]

#[path = "c2_spine/bindings.rs"]
mod bindings;
#[path = "c2_spine/cases_toollease.rs"]
mod cases_toollease;
#[path = "c2_spine/evidence.rs"]
mod evidence;
#[path = "c2_spine/fake_pg.rs"]
mod fake_pg;
#[path = "c2_spine/owner_rulings.rs"]
mod owner_rulings;
#[path = "c2_spine/support.rs"]
mod support;
#[path = "c2_spine/tool_fixture.rs"]
mod tool_fixture;

#[test]
#[ignore = "debug mirror; c2_spine driver is authoritative"]
fn mirror() {
    evidence::run_module_filtered("toollease", cases_toollease::CASES);
}
