use std::collections::BTreeMap;

use crate::canonical::PythonPolicy;
use crate::dispatch::pending::{EffectFacts, ExecutionReport, ToolInput, ToolSpawnAdmission};
use crate::line_json::{self, Operation, Protocol};
use crate::preflight::{FinalGate, PreflightRejection, begin_spawn_admitted, prepare_execution};
use crate::process_io::{STDERR_LIMIT, STDOUT_LIMIT};
use crate::registry::RegistryEntry;
use crate::types::{DispatchOutcome, ExactInteger};

/// Approved immutable input to B3 preflight. This is deliberately not a
/// PreparedExecution: the linear prepared value can only be produced inside
/// this module after preflight.
pub struct ToolExecutionSpec {
    pub(crate) entry: RegistryEntry,
    pub(crate) runtime_digest: String,
    pub(crate) source_env: BTreeMap<String, String>,
    pub(crate) known_secret_values: Vec<Vec<u8>>,
    pub(crate) stdin: Vec<u8>,
    pub(crate) protocol: Protocol,
    pub(crate) operation: Operation,
    pub(crate) policy: PythonPolicy,
}

/// Closed immutable facts available to the final gate. In particular this
/// cannot capture a LeaseObservation, owner handle, DB handle, or admission.
#[derive(Clone, Copy)]
pub(crate) struct FinalGateFacts {
    operation: Operation,
    protocol: Protocol,
    stdin_len: usize,
}

impl FinalGateFacts {
    fn check(&self, view: &crate::preflight::ProcessSpecView<'_>) -> Result<(), &'static str> {
        if view.stdin_len() != self.stdin_len {
            return Err("final_gate_stdin_changed");
        }
        if view.argv().is_empty()
            || view
                .argv()
                .iter()
                .any(|part| part.is_empty() || !std::path::Path::new(part).is_absolute())
        {
            return Err("final_gate_argv");
        }
        if !view.cwd().is_absolute() {
            return Err("final_gate_cwd");
        }
        if view.timeout_ms() == 0 || view.timeout_ms() > 300_000 {
            return Err("final_gate_timeout");
        }
        if view.stdout_limit() != STDOUT_LIMIT || view.stderr_limit() != STDERR_LIMIT {
            return Err("final_gate_output_limit");
        }
        match (self.protocol, self.operation) {
            (Protocol::LegacyV1 | Protocol::LineJsonV2, Operation::Invoke)
            | (
                Protocol::LineJsonV2,
                Operation::Prepare | Operation::Release | Operation::Inspect,
            ) => Ok(()),
            _ => Err("final_gate_operation"),
        }
    }
}

pub(crate) fn prepare_tool(
    spec: ToolExecutionSpec,
    effect_id: String,
    token: crate::types::ClaimToken,
) -> Result<ToolInput, PreflightRejection> {
    let facts = FinalGateFacts {
        operation: spec.operation,
        protocol: spec.protocol,
        stdin_len: spec.stdin.len(),
    };
    let final_gate: FinalGate = Box::new(move |view| facts.check(view));
    let prepared = prepare_execution(
        &spec.entry,
        &spec.runtime_digest,
        &spec.source_env,
        &spec.known_secret_values,
        spec.stdin,
        final_gate,
    )?;
    let timeout_ms = prepared.process_spec_view().timeout_ms() as i64;
    Ok(ToolInput::new(
        effect_id,
        token,
        prepared,
        spec.protocol,
        spec.operation,
        spec.policy,
        timeout_ms,
    ))
}

fn exact_wall_ms(wall_ms: u64) -> ExactInteger {
    ExactInteger::from(wall_ms as i64)
}

fn map_tool_outcome(
    outcome: DispatchOutcome<line_json::WireInvocation>,
) -> DispatchOutcome<EffectFacts> {
    match outcome {
        DispatchOutcome::Responded { facts, wall_ms } => DispatchOutcome::Responded {
            facts: EffectFacts::Tool(facts),
            wall_ms,
        },
        DispatchOutcome::KnownNotSent { reason, wall_ms } => {
            DispatchOutcome::KnownNotSent { reason, wall_ms }
        }
        DispatchOutcome::SendUncertain {
            reason,
            available_facts,
            wall_ms,
        } => DispatchOutcome::SendUncertain {
            reason,
            available_facts: available_facts.map(EffectFacts::Tool),
            wall_ms,
        },
    }
}

fn uncertain(reason: &str, wall_ms: u64) -> DispatchOutcome<EffectFacts> {
    DispatchOutcome::SendUncertain {
        reason: reason.to_owned(),
        available_facts: None,
        wall_ms: exact_wall_ms(wall_ms),
    }
}

/// Consume the non-Send admission synchronously before the first await in the
/// spawned execution task is even created. The witness never enters the task.
pub(crate) async fn execute(
    input: ToolInput,
    admission: ToolSpawnAdmission,
    observation: &crate::clock::LeaseObservation,
    epoch: &crate::clock::OwnerEpoch,
) -> ExecutionReport {
    let token = input.token.clone();
    let timeout_ms = input.timeout_ms;
    let effect_id = input.effect_id.clone();
    let protocol = input.protocol;
    let operation = input.operation;
    let policy = input.policy;
    let prepared = input.prepared;
    let begin = match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        begin_spawn_admitted(
            prepared,
            admission,
            observation,
            &effect_id,
            &token,
            epoch,
            timeout_ms,
        )
    })) {
        Ok(Ok(begin)) => begin,
        Ok(Err(rejection)) => {
            return ExecutionReport::new(DispatchOutcome::KnownNotSent {
                reason: rejection.reason().to_owned(),
                wall_ms: ExactInteger::from(0),
            });
        }
        Err(_) => {
            return ExecutionReport::new(uncertain("execution_panic", 0));
        }
    };
    let task = tokio::spawn(async move {
        let completion = begin.join().await;
        let wall_ms = completion.wall_ms();
        match line_json::interpret_attempt(protocol, operation, completion, policy) {
            Ok(outcome) => map_tool_outcome(outcome),
            Err(_) => uncertain("wire_interpretation_failed", wall_ms),
        }
    });
    let outcome = match task.await {
        Err(error) if error.is_panic() => uncertain("execution_panic", 0),
        Err(_) => uncertain("execution_join_failed", 0),
        Ok(outcome) => outcome,
    };
    ExecutionReport::new(outcome)
}
