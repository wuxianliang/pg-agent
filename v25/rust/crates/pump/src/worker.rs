pub mod reconcile;
pub mod recovery;

use std::str::FromStr;
use std::time::Instant;

use bigdecimal::num_bigint::BigInt;

use crate::clock::{Admission, ClockError};
use crate::dispatch::{
    EffectKind, ExecutionInput, ExecutionReport, ToolAdmissionFailure, ToolSpawnAdmission,
};
use crate::plugins::{self, PluginExecutionError};
use crate::types::{DispatchOutcome, ExactInteger};

pub use reconcile::{
    DbClaimState, PendingSettlementEvidence, ReconcileDecision, reconcile_original,
};
pub use recovery::{
    JournalRecoverySets, RecoveryValidation, journal_recovery_sets, validate_recovery,
};

pub(crate) fn add_exact(target: &mut ExactInteger, delta: i64) {
    let current = BigInt::from_str(&target.decimal()).expect("exact stats integer");
    let next = current + BigInt::from(delta);
    *target = ExactInteger::parse(&next.to_string()).expect("exact stats integer");
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ExecuteAdmissionError {
    StopRequested,
    MissingLeaseObservation,
    MissingToolAdmission,
    LeaseIdentity(ClockError),
}

/// Shared captured execution entry. For tool work the owner-side lease witness
/// is created and consumed synchronously before the first await in this body.
pub(crate) async fn execute_captured(
    input: ExecutionInput,
    lease: Option<&crate::clock::LeaseObservation>,
    epoch: &crate::clock::OwnerEpoch,
    stop: crate::dispatch::StopHandle,
) -> Result<ExecutionReport, ExecuteAdmissionError> {
    if stop.requested() {
        return Err(ExecuteAdmissionError::StopRequested);
    }
    let tool_admission = match &input {
        ExecutionInput::Tool(tool) => {
            let lease = lease.ok_or(ExecuteAdmissionError::MissingLeaseObservation)?;
            match ToolSpawnAdmission::admit(
                lease,
                epoch,
                &tool.effect_id,
                &tool.token,
                Instant::now(),
                tool.timeout_ms,
            ) {
                Ok(admission) => Some(admission),
                Err(ToolAdmissionFailure::Insufficient { .. }) => {
                    return Ok(ExecutionReport::new(DispatchOutcome::KnownNotSent {
                        reason: "lease_insufficient".to_owned(),
                        wall_ms: ExactInteger::from(0),
                    }));
                }
                Err(ToolAdmissionFailure::Clock(error)) => {
                    return Err(ExecuteAdmissionError::LeaseIdentity(error));
                }
            }
        }
        ExecutionInput::Resource(resource) => {
            let lease = lease.ok_or(ExecuteAdmissionError::MissingLeaseObservation)?;
            match ToolSpawnAdmission::admit(
                lease,
                epoch,
                &resource.effect_id,
                &resource.token,
                Instant::now(),
                resource.timeout_ms,
            ) {
                Ok(admission) => Some(admission),
                Err(ToolAdmissionFailure::Insufficient { .. }) => {
                    return Ok(ExecutionReport::new(DispatchOutcome::KnownNotSent {
                        reason: "lease_insufficient".to_owned(),
                        wall_ms: ExactInteger::from(0),
                    }));
                }
                Err(ToolAdmissionFailure::Clock(error)) => {
                    return Err(ExecuteAdmissionError::LeaseIdentity(error));
                }
            }
        }
        ExecutionInput::Model(model) => {
            let lease = lease.ok_or(ExecuteAdmissionError::MissingLeaseObservation)?;
            let required_ms = i64::try_from(model.call.admission_required)
                .map_err(|_| ExecuteAdmissionError::LeaseIdentity(ClockError::Overflow))?;
            let admitted = lease
                .allows(
                    epoch,
                    model.permit.effect_id(),
                    &model.token,
                    Instant::now(),
                    Admission::LeaseOk,
                    required_ms,
                )
                .map_err(ExecuteAdmissionError::LeaseIdentity)?;
            if !admitted {
                return Ok(ExecutionReport::new(DispatchOutcome::KnownNotSent {
                    reason: "lease_insufficient".to_owned(),
                    wall_ms: ExactInteger::from(0),
                }));
            }
            None
        }
    };
    debug_assert_eq!(input.kind() != EffectKind::Model, tool_admission.is_some());
    if stop.requested() {
        return Err(ExecuteAdmissionError::StopRequested);
    }
    plugins::execute_input(input, tool_admission, lease, epoch)
        .await
        .map_err(|error| match error {
            PluginExecutionError::MissingToolAdmission
            | PluginExecutionError::ToolAdmissionMismatch => {
                ExecuteAdmissionError::MissingToolAdmission
            }
        })
}
