use crate::dispatch::pending::{EffectFacts, ExecutionReport, ModelInput};
use crate::provider::{interpret_with_post_clock, send_with_clock, system_monotonic_clock};
use crate::types::{DispatchOutcome, ExactInteger};

fn map_model_outcome(
    outcome: DispatchOutcome<crate::provider::ProviderOutcome>,
) -> DispatchOutcome<EffectFacts> {
    match outcome {
        DispatchOutcome::Responded { facts, wall_ms } => DispatchOutcome::Responded {
            facts: EffectFacts::Model(facts),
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
            available_facts: available_facts.map(EffectFacts::Model),
            wall_ms,
        },
    }
}

fn join_failure(reason: &str) -> ExecutionReport {
    ExecutionReport::new(DispatchOutcome::SendUncertain {
        reason: reason.to_owned(),
        available_facts: None,
        wall_ms: ExactInteger::from(0),
    })
}

/// Execute one captured model input. The synchronous C1 send is deliberately
/// isolated in spawn_blocking; interpretation then uses the returned live guard
/// at the InterpretPost boundary.
pub(crate) async fn execute(input: ModelInput) -> ExecutionReport {
    let ModelInput {
        permit,
        token: _token,
        call,
        cx,
        capability,
        priced_at,
    } = input;
    let _permit = permit;
    let send = tokio::task::spawn_blocking(move || {
        let mut cx = cx;
        let mut clock = system_monotonic_clock();
        let mut capability = capability.lock();
        let Some(capability) = capability.as_mut() else {
            panic!("model_capability_absent");
        };
        let (call, facts) = send_with_clock(
            call,
            &mut cx,
            &mut capability.backend,
            &capability.secret,
            &mut clock,
        );
        (call, facts, cx)
    });
    let (call, facts, mut cx) = match send.await {
        Ok(returned) => returned,
        Err(error) if error.is_panic() => return join_failure("execution_panic"),
        Err(_) => return join_failure("execution_join_failed"),
    };
    let mut clock = system_monotonic_clock();
    let interpret_facts = facts.clone();
    let outcome = match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        interpret_with_post_clock(&call, interpret_facts, priced_at, &mut cx, &mut clock)
    })) {
        Ok(outcome) => outcome,
        Err(_) => DispatchOutcome::SendUncertain {
            reason: "execution_panic".to_owned(),
            available_facts: Some(crate::provider::ProviderOutcome {
                class: crate::provider::ProviderOutcomeClass::Unknown,
                result: crate::canonical::PythonValue::object(vec![(
                    "text".chars().map(u32::from).collect(),
                    crate::canonical::PythonValue::null(),
                )])
                .expect("static outcome"),
                reply: None,
                assistant_message: None,
                tool_calls: None,
                reason: Some("execution_panic".to_owned()),
                transport_facts: facts.clone(),
            }),
            wall_ms: ExactInteger::from(facts.wall_ms as i64),
        },
    };
    ExecutionReport::new(map_model_outcome(outcome))
}
