pub mod model;
pub mod resource;
pub mod tool;

pub use crate::dispatch::EffectKind;

use crate::clock::OwnerEpoch;
use crate::dispatch::{ExecutionInput, ExecutionReport, ToolSpawnAdmission};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PluginExecutionError {
    MissingToolAdmission,
    ToolAdmissionMismatch,
}

/// Closed three-arm dispatch. There is no trait-object plugin extension point
/// in C2; scheduler/policy extensibility remains outside this spine.
pub(crate) async fn execute_input(
    input: ExecutionInput,
    tool_admission: Option<ToolSpawnAdmission>,
    observation: Option<&crate::clock::LeaseObservation>,
    epoch: &OwnerEpoch,
) -> Result<ExecutionReport, PluginExecutionError> {
    match input {
        ExecutionInput::Model(input) => {
            match tokio::spawn(async move { model::execute(input).await }).await {
                Ok(report) => Ok(report),
                Err(error) if error.is_panic() => Ok(ExecutionReport::new(
                    crate::types::DispatchOutcome::SendUncertain {
                        reason: "execution_panic".to_owned(),
                        available_facts: None,
                        wall_ms: crate::types::ExactInteger::from(0),
                    },
                )),
                Err(_) => Ok(ExecutionReport::new(
                    crate::types::DispatchOutcome::SendUncertain {
                        reason: "execution_join_failed".to_owned(),
                        available_facts: None,
                        wall_ms: crate::types::ExactInteger::from(0),
                    },
                )),
            }
        }
        ExecutionInput::Tool(input) => {
            let admission = tool_admission.ok_or(PluginExecutionError::MissingToolAdmission)?;
            Ok(tool::execute(
                input,
                admission,
                observation.ok_or(PluginExecutionError::MissingToolAdmission)?,
                epoch,
            )
            .await)
        }
        ExecutionInput::Resource(input) => {
            resource::execute(input, tool_admission, observation, epoch).await
        }
    }
}
