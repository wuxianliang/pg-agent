use crate::canonical::PythonValue;
use crate::dispatch::pending::{
    EffectFacts, ExecutionReport, ResourceFacts, ResourceInput, ResourceOutcomeClass,
};
use crate::line_json::{self, WireAnswer};
use crate::preflight::begin_spawn_admitted;
use crate::types::{DispatchOutcome, ExactInteger};

fn text(value: &str) -> PythonValue {
    PythonValue::from_text(value.chars().map(u32::from).collect()).expect("static text")
}

fn integer(value: i64) -> PythonValue {
    PythonValue::from_integer(value.to_string()).expect("small integer")
}

fn object(values: Vec<(&str, PythonValue)>) -> PythonValue {
    PythonValue::object(
        values
            .into_iter()
            .map(|(key, value)| (key.chars().map(u32::from).collect(), value))
            .collect(),
    )
    .expect("resource object")
}

fn unknown_result(kind: crate::dispatch::ResourceKind, reason: Option<&str>) -> PythonValue {
    let mut fields = vec![("v", integer(1))];
    if kind == crate::dispatch::ResourceKind::InspectResource {
        fields.push(("observed", text("unknown")));
    }
    if let Some(reason) = reason {
        fields.push(("reason", text(reason)));
    }
    object(fields)
}

fn failure_result(
    kind: crate::dispatch::ResourceKind,
    code: &str,
    message: Option<&str>,
) -> PythonValue {
    match kind {
        crate::dispatch::ResourceKind::HostPrepare => object(vec![
            ("v", integer(1)),
            ("prepared", PythonValue::bool(false)),
            ("reason", text(code)),
        ]),
        crate::dispatch::ResourceKind::HostRelease => object(vec![
            ("v", integer(1)),
            ("released", PythonValue::bool(false)),
            ("reason", text(code)),
        ]),
        crate::dispatch::ResourceKind::InspectResource => object(vec![
            ("v", integer(1)),
            ("observed", text("unknown")),
            ("reason", text(message.unwrap_or("inspect_failed"))),
        ]),
    }
}

fn resource_facts(
    input_kind: crate::dispatch::ResourceKind,
    outcome: DispatchOutcome<line_json::WireInvocation>,
) -> DispatchOutcome<EffectFacts> {
    match outcome {
        DispatchOutcome::Responded { facts, wall_ms } => {
            let (class, result, reason) = match facts.answer {
                WireAnswer::Success(value) => (ResourceOutcomeClass::Success, value, None),
                WireAnswer::KnownError { code, message } => {
                    let code = code.text().unwrap_or_else(|| "unknown".into());
                    let message = message.text();
                    (
                        ResourceOutcomeClass::Failure,
                        failure_result(input_kind, &code, message.as_deref()),
                        Some(code),
                    )
                }
                WireAnswer::Unknown(reason) => (
                    ResourceOutcomeClass::Unknown,
                    unknown_result(input_kind, Some(reason)),
                    Some(reason.to_owned()),
                ),
            };
            DispatchOutcome::Responded {
                facts: EffectFacts::Resource(ResourceFacts {
                    class,
                    kind: input_kind,
                    result,
                    reason,
                }),
                wall_ms,
            }
        }
        DispatchOutcome::KnownNotSent { reason, wall_ms } => {
            DispatchOutcome::KnownNotSent { reason, wall_ms }
        }
        DispatchOutcome::SendUncertain {
            reason,
            available_facts,
            wall_ms,
        } => {
            let available_facts = available_facts.map(|facts| {
                let (class, result, fact_reason) = match facts.answer {
                    WireAnswer::Success(value) => (ResourceOutcomeClass::Success, value, None),
                    WireAnswer::KnownError { code, .. } => {
                        let code = code.text().unwrap_or_else(|| "unknown".into());
                        (
                            ResourceOutcomeClass::Failure,
                            failure_result(input_kind, &code, None),
                            Some(code),
                        )
                    }
                    WireAnswer::Unknown(fact_reason) => (
                        ResourceOutcomeClass::Unknown,
                        unknown_result(input_kind, Some(fact_reason)),
                        Some(fact_reason.to_owned()),
                    ),
                };
                EffectFacts::Resource(ResourceFacts {
                    class,
                    kind: input_kind,
                    result,
                    reason: fact_reason,
                })
            });
            DispatchOutcome::SendUncertain {
                reason,
                available_facts,
                wall_ms,
            }
        }
    }
}

fn uncertain(reason: &str, wall_ms: u64) -> DispatchOutcome<EffectFacts> {
    DispatchOutcome::SendUncertain {
        reason: reason.to_owned(),
        available_facts: None,
        wall_ms: ExactInteger::from(wall_ms as i64),
    }
}

/// Execute one captured resource process input. The pre-spawn witness is the
/// same lease-bound admission shape as tool spawn; it never enters the task.
pub(crate) async fn execute(
    input: ResourceInput,
    admission: Option<crate::dispatch::ToolSpawnAdmission>,
    observation: Option<&crate::clock::LeaseObservation>,
    epoch: &crate::clock::OwnerEpoch,
) -> Result<ExecutionReport, crate::plugins::PluginExecutionError> {
    let kind = input.kind;
    let _captured_request = &input.request;
    let effect_id = input.effect_id.clone();
    let token = input.token.clone();
    let timeout_ms = input.timeout_ms;
    let protocol = input.protocol;
    let operation = input.operation;
    let policy = input.policy;
    let prepared = input.prepared;
    let (Some(admission), Some(observation)) = (admission, observation) else {
        return Err(crate::plugins::PluginExecutionError::MissingToolAdmission);
    };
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
            return Ok(ExecutionReport::new(DispatchOutcome::KnownNotSent {
                reason: rejection.reason(),
                wall_ms: ExactInteger::from(0),
            }));
        }
        Err(_) => {
            return Ok(ExecutionReport::new(uncertain("execution_panic", 0)));
        }
    };
    let task = tokio::spawn(async move {
        let completion = begin.join().await;
        let wall_ms = completion.wall_ms();
        match line_json::interpret_attempt(protocol, operation, completion, policy) {
            Ok(outcome) => resource_facts(kind, outcome),
            Err(_) => uncertain("wire_interpretation_failed", wall_ms),
        }
    });
    let outcome = match task.await {
        Err(error) if error.is_panic() => uncertain("execution_panic", 0),
        Err(_) => uncertain("execution_join_failed", 0),
        Ok(outcome) => outcome,
    };
    Ok(ExecutionReport::new(outcome))
}
