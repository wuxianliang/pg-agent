#![cfg(feature = "gate-fake")]

#[path = "c2_spine/bindings.rs"]
mod bindings;
#[path = "c2_spine/cases_red_falsifiers.rs"]
mod cases_red_falsifiers;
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
    evidence::run_module_filtered("red_falsifiers", cases_red_falsifiers::CASES);
}

#[test]
#[ignore = "subprocess carrier for the non-UTF8 environment probe"]
fn non_utf8_environment_probe_child() {
    cases_red_falsifiers::non_utf8_environment_probe_child();
}
