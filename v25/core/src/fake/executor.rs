//! Fake executor used by E1 conformance. It never spawns a process, opens a
//! socket, or contacts a provider; it only records whether the port was invoked
//! with a committed boundary and returns a preconfigured observation.

use crate::digest::sha256_hex;
use crate::ports::{ExecutionObservation, Executor, ExecutorRejection};
use crate::types::{
    BoundaryReceipt, CleanupMetadata, ExecutionObservationMetadata, ExecutionRecord,
    ExternalOutcome, ObservationField,
};

#[derive(Clone, Debug)]
pub struct FakeExecutor {
    outcome: ExternalOutcome,
    response_digest: Option<String>,
    exact_wire_bytes: Vec<u8>,
    invocation_count: u32,
}

impl FakeExecutor {
    pub fn new(outcome: ExternalOutcome, exact_wire_bytes: impl Into<Vec<u8>>) -> Self {
        Self {
            outcome,
            response_digest: None,
            exact_wire_bytes: exact_wire_bytes.into(),
            invocation_count: 0,
        }
    }

    pub fn with_response_digest(mut self, digest: impl Into<String>) -> Self {
        self.response_digest = Some(digest.into());
        self
    }

    pub fn invocation_count(&self) -> u32 {
        self.invocation_count
    }

    pub fn set_outcome(&mut self, outcome: ExternalOutcome) {
        self.outcome = outcome;
    }
}

fn metadata_for_outcome(outcome: ExternalOutcome) -> ExecutionObservationMetadata {
    match outcome {
        ExternalOutcome::KnownNotSent => ExecutionObservationMetadata::not_applicable(),
        ExternalOutcome::RespondedOk | ExternalOutcome::RespondedError => {
            ExecutionObservationMetadata {
                exit_code: ObservationField::NotApplicable,
                signal: ObservationField::NotApplicable,
                timed_out: ObservationField::Value(false),
                stderr_truncated: ObservationField::Value(false),
                cleanup_status: ObservationField::Value(CleanupMetadata::VerifiedClean),
                manual_debt: ObservationField::Value(false),
                residual_debt: ObservationField::Value(None),
            }
        }
        ExternalOutcome::SendUncertain => ExecutionObservationMetadata {
            exit_code: ObservationField::NotApplicable,
            signal: ObservationField::NotApplicable,
            timed_out: ObservationField::Value(false),
            stderr_truncated: ObservationField::Value(false),
            cleanup_status: ObservationField::Value(CleanupMetadata::Unproven),
            manual_debt: ObservationField::Value(true),
            residual_debt: ObservationField::Value(Some(
                "fake_send_uncertain_cleanup_unproven".to_owned(),
            )),
        },
    }
}

impl Executor for FakeExecutor {
    fn execute(
        &mut self,
        boundary: Option<&BoundaryReceipt>,
        record: &ExecutionRecord,
    ) -> Result<ExecutionObservation, ExecutorRejection> {
        let Some(boundary) = boundary else {
            return Err(ExecutorRejection::MissingCommittedBoundary);
        };
        if boundary.execution_id != record.execution_id()
            || boundary.attempt != record.attempt()
            || boundary.ticket_digest != record.ticket_digest_hex()
        {
            return Err(ExecutorRejection::BoundaryExecutionMismatch);
        }
        self.invocation_count += 1;
        let external_io_count = match self.outcome {
            ExternalOutcome::KnownNotSent => 0,
            _ => 1,
        };
        Ok(ExecutionObservation {
            outcome: self.outcome,
            response_digest: self.response_digest.clone(),
            wire_sha256: sha256_hex(&self.exact_wire_bytes),
            external_io_count,
            retry_count: 0,
            metadata: metadata_for_outcome(self.outcome),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::digest::input_bytes_sha256_hex;
    use crate::strict_json::{JsonObject, JsonValue};
    use crate::types::{
        ArtifactMode, ArtifactRef, CleanupMetadata, ExecutionRecord, ObservationField, RetryPolicy,
    };

    fn record() -> ExecutionRecord {
        let digest = sha256_hex(b"x");
        let artifact = ArtifactRef::new(
            digest.clone(),
            ArtifactMode::Script,
            digest.clone(),
            "approval",
            digest,
        )
        .unwrap();
        ExecutionRecord::new(
            "exec",
            1,
            "idem",
            "fence",
            "owner",
            artifact,
            input_bytes_sha256_hex(b"wire"),
            JsonValue::Object(JsonObject::new()),
            JsonValue::Object(JsonObject::new()),
            RetryPolicy::v1(),
        )
        .unwrap()
    }

    fn boundary(record: &ExecutionRecord) -> BoundaryReceipt {
        BoundaryReceipt {
            boundary_id: "boundary".to_owned(),
            execution_id: record.execution_id().to_owned(),
            attempt: record.attempt(),
            ticket_digest: record.ticket_digest_hex(),
            fence: record.original_fence().to_owned(),
            committed_at_ms: 1,
            authorization_expiry_ms: 101,
        }
    }

    #[test]
    fn executor_rejects_missing_or_mismatched_boundary_without_io() {
        let record = record();
        let mut executor = FakeExecutor::new(ExternalOutcome::RespondedOk, b"wire".to_vec());
        assert_eq!(
            executor.execute(None, &record),
            Err(ExecutorRejection::MissingCommittedBoundary)
        );
        let mut bad = boundary(&record);
        bad.attempt = 2;
        assert_eq!(
            executor.execute(Some(&bad), &record),
            Err(ExecutorRejection::BoundaryExecutionMismatch)
        );
        assert_eq!(executor.invocation_count(), 0);
    }

    #[test]
    fn executor_valid_boundary_invokes_once_and_never_retries() {
        let record = record();
        let boundary = boundary(&record);
        let mut executor = FakeExecutor::new(ExternalOutcome::RespondedOk, b"wire".to_vec());
        let observation = executor.execute(Some(&boundary), &record).unwrap();
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(observation.retry_count, 0);
        assert_eq!(
            observation.metadata.exit_code,
            ObservationField::NotApplicable
        );
        assert_eq!(observation.metadata.signal, ObservationField::NotApplicable);
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.stderr_truncated,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::VerifiedClean)
        );
        assert_eq!(
            observation.metadata.manual_debt,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.residual_debt,
            ObservationField::Value(None)
        );
        assert_eq!(executor.invocation_count(), 1);
    }

    #[test]
    fn executor_known_not_sent_may_use_not_applicable_metadata() {
        let record = record();
        let boundary = boundary(&record);
        let mut executor = FakeExecutor::new(ExternalOutcome::KnownNotSent, b"wire".to_vec());
        let observation = executor.execute(Some(&boundary), &record).unwrap();
        assert_eq!(observation.external_io_count, 0);
        assert_eq!(
            observation.metadata,
            ExecutionObservationMetadata::not_applicable()
        );
    }

    #[test]
    fn executor_responded_error_uses_same_determinate_logical_metadata() {
        let record = record();
        let boundary = boundary(&record);
        let mut executor = FakeExecutor::new(ExternalOutcome::RespondedError, b"wire".to_vec());
        let observation = executor.execute(Some(&boundary), &record).unwrap();
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.stderr_truncated,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::VerifiedClean)
        );
    }

    #[test]
    fn executor_send_uncertain_does_not_claim_verified_clean() {
        let record = record();
        let boundary = boundary(&record);
        let mut executor = FakeExecutor::new(ExternalOutcome::SendUncertain, b"wire".to_vec());
        let observation = executor.execute(Some(&boundary), &record).unwrap();
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.stderr_truncated,
            ObservationField::Value(false)
        );
        assert_eq!(
            observation.metadata.cleanup_status,
            ObservationField::Value(CleanupMetadata::Unproven)
        );
        assert_eq!(
            observation.metadata.manual_debt,
            ObservationField::Value(true)
        );
        assert_eq!(
            observation.metadata.residual_debt,
            ObservationField::Value(Some("fake_send_uncertain_cleanup_unproven".to_owned()))
        );
    }
}
