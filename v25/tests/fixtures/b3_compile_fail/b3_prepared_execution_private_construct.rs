//! B3 compile-fail fixture: PreparedExecution cannot be constructed outside preflight.
use pg_agent_pump::preflight::PreparedExecution;

pub fn prepared_execution_cannot_be_constructed_directly() {
    let _prepared = PreparedExecution { inner: loop {} };
}
