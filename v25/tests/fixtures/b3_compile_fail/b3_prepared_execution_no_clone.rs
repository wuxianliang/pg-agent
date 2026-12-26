//! B3 compile-fail fixture: linear PreparedExecution must not implement Clone.
use pg_agent_pump::preflight::PreparedExecution;

fn require_clone<T: Clone>() {}

pub fn prepared_execution_cannot_be_cloned() {
    require_clone::<PreparedExecution>();
}
