//! v25-process-invoke-v1 implementation of the core Executor port.

use std::error::Error;
use std::fmt;

use v25_core::digest::{input_bytes_sha256_hex, sha256_hex};
use v25_core::ports::{ExecutionObservation, Executor, ExecutorRejection};
use v25_core::strict_json::JsonObject;
use v25_core::types::{BoundaryReceipt, ExecutionRecord, ExternalOutcome};

use crate::artifact::{verify_artifact, verify_artifact_ref_binding, verify_runtime};
use crate::classify::{
    CleanupObservation, ExitObservation, FrameObservation, ProcessClassification,
    ProcessRuntimeObservation, classify,
};
use crate::descriptor::ProcessDescriptorV1;
use crate::frame::{
    InvokeRequest, InvokeResponse, RESPONSE_MAX_BYTES, STDERR_RETAINED_BYTES, decode_response_frame,
};
use crate::spawn_unix::{OneShotError, OneShotSpec, SpawnFaultInjection, run_one_shot};

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ProfileError {
    message: String,
}

impl ProfileError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for ProfileError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.message)
    }
}

impl Error for ProfileError {}

#[derive(Clone, Debug)]
pub struct ProcessExecutionReport {
    pub classification: ProcessClassification,
    pub exit: Option<ExitObservation>,
    pub cleanup: Option<CleanupObservation>,
    pub stdout_limit_exceeded: bool,
    pub response: Option<InvokeResponse>,
    pub detail: String,
}

type FaultHook = Box<dyn Fn(&str) + Send>;

pub struct ProcessInvokeExecutor {
    descriptor: ProcessDescriptorV1,
    fault_hook: Option<FaultHook>,
    inject_cleanup_failure: bool,
    request: InvokeRequest,
    request_wire: Vec<u8>,
    input_bytes_sha256: String,
    wire_sha256: String,
    last_report: Option<ProcessExecutionReport>,
}

impl ProcessInvokeExecutor {
    pub fn new(
        descriptor: ProcessDescriptorV1,
        reservation: impl Into<String>,
        args: JsonObject,
    ) -> Result<Self, ProfileError> {
        let request = InvokeRequest::new(&descriptor, reservation, args)
            .map_err(|err| ProfileError::new(err.as_str()))?;
        let request_wire = request
            .encode()
            .map_err(|err| ProfileError::new(err.as_str()))?;
        let input_bytes_sha256 = input_bytes_sha256_hex(&request_wire);
        let wire_sha256 = sha256_hex(&request_wire);
        Ok(Self {
            descriptor,
            request,
            request_wire,
            input_bytes_sha256,
            wire_sha256,
            fault_hook: None,
            inject_cleanup_failure: false,
            last_report: None,
        })
    }

    pub fn descriptor(&self) -> &ProcessDescriptorV1 {
        &self.descriptor
    }

    pub fn request_wire(&self) -> &[u8] {
        &self.request_wire
    }

    pub fn input_bytes_sha256(&self) -> &str {
        &self.input_bytes_sha256
    }

    pub fn wire_sha256(&self) -> &str {
        &self.wire_sha256
    }

    pub fn last_report(&self) -> Option<&ProcessExecutionReport> {
        self.last_report.as_ref()
    }

    /// Install a synchronous conformance-only fault hook. The hook is never
    /// invoked with secrets and may only mutate fixture-owned filesystem state.
    pub fn set_fault_hook(&mut self, hook: FaultHook) {
        self.fault_hook = Some(hook);
    }

    /// Conformance-only deterministic cleanup.verify fault injection. Normal
    /// constructors leave this disabled; it never skips the real kill/reap or
    /// group verification work, it only makes the verification result unproven.
    pub fn inject_cleanup_verify_failure_for_conformance(&mut self) {
        self.inject_cleanup_failure = true;
    }

    fn inject_fault_hook(&self, point: &'static str) {
        if let Some(hook) = &self.fault_hook {
            hook(point);
        }
    }

    fn not_sent(
        &mut self,
        detail: impl Into<String>,
        observation_variant: ProcessRuntimeObservation,
    ) -> ExecutionObservation {
        let classification = classify(observation_variant);
        self.last_report = Some(ProcessExecutionReport {
            classification,
            exit: None,
            cleanup: None,
            stdout_limit_exceeded: false,
            response: None,
            detail: detail.into(),
        });
        ExecutionObservation {
            outcome: classification.outcome,
            response_digest: None,
            wire_sha256: self.wire_sha256.clone(),
            external_io_count: 0,
            retry_count: 0,
        }
    }

    fn preflight(&self, record: &ExecutionRecord) -> Result<(), String> {
        verify_artifact_ref_binding(&self.descriptor, record.artifact_ref())
            .map_err(|err| format!("artifact ref binding invalid: {err}"))?;
        if record.input_bytes_sha256() != self.input_bytes_sha256 {
            return Err("record input digest does not match exact invoke wire bytes".to_owned());
        }
        if self.descriptor.artifact_mode() == v25_core::types::ArtifactMode::Executable {
            return Err(
                "executable mode unsupported: verified-fd replacement-window closure is not implemented"
                    .to_owned(),
            );
        }
        let artifact = verify_artifact(
            self.descriptor.artifact_path(),
            record.artifact_ref().artifact_digest(),
        )
        .map_err(|err| format!("artifact verification failed: {err}"))?;
        if artifact.path() != self.descriptor.artifact_path() {
            return Err("artifact canonical path does not match descriptor".to_owned());
        }
        self.inject_fault_hook("artifact.verify");
        let runtime = verify_runtime(
            self.descriptor.argv0(),
            self.descriptor.artifact_mode(),
            record.artifact_ref().runtime_digest(),
        )
        .map_err(|err| format!("runtime verification failed: {err}"))?;
        if runtime.argv0() != self.descriptor.argv0() {
            return Err("runtime canonical path does not match descriptor".to_owned());
        }
        self.inject_fault_hook("runtime.verify");
        // The second artifact read is deliberately immediately adjacent to
        // spawn. It detects controlled replacement after artifact.verify in
        // the conformance harness and keeps the residual window minimal. It
        // is not used as evidence that a replacement already executed.
        verify_artifact(
            self.descriptor.artifact_path(),
            record.artifact_ref().artifact_digest(),
        )
        .map_err(|err| format!("artifact pre-spawn re-verification failed: {err}"))?;
        Ok(())
    }
}

impl Executor for ProcessInvokeExecutor {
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
        let expected_reservation = format!("v25:{}:{}", record.execution_id(), record.attempt());
        if self.request.reservation() != expected_reservation {
            return Err(ExecutorRejection::BoundaryExecutionMismatch);
        }
        if let Err(detail) = self.preflight(record) {
            return Ok(self.not_sent(detail, ProcessRuntimeObservation::PreSpawnInvalid));
        }

        let stdout_cap = self
            .descriptor
            .limits()
            .stdout_bytes
            .min(RESPONSE_MAX_BYTES as u64) as usize;
        let stderr_cap = self
            .descriptor
            .limits()
            .stderr_bytes
            .min(STDERR_RETAINED_BYTES as u64) as usize;
        let spec = OneShotSpec {
            argv0: self.descriptor.argv0().to_owned(),
            artifact_path: self.descriptor.artifact_path().to_owned(),
            cwd: self.descriptor.cwd().to_owned(),
            env: self.descriptor.env().clone(),
            request_wire: self.request_wire.clone(),
            timeout_ms: self.descriptor.limits().timeout_ms,
            stdout_cap,
            stderr_cap,
            cleanup_margin_ms: self.descriptor.limits().cleanup_margin_ms,
            fault_injection: if self.inject_cleanup_failure {
                SpawnFaultInjection::CleanupVerifyUnproven
            } else {
                SpawnFaultInjection::None
            },
        };

        self.inject_fault_hook("spawn.before");
        let outcome = match run_one_shot(&spec) {
            Ok(outcome) => outcome,
            Err(OneShotError::SpawnNotStarted(detail)) => {
                return Ok(self.not_sent(detail, ProcessRuntimeObservation::SpawnNotStarted));
            }
            Err(OneShotError::IoAfterSpawn(detail)) => {
                let classification = ProcessClassification {
                    outcome: ExternalOutcome::SendUncertain,
                    manual_debt: true,
                    residual_debt: true,
                    stderr_truncated: false,
                    reason: "io_after_spawn",
                };
                self.last_report = Some(ProcessExecutionReport {
                    classification,
                    exit: None,
                    cleanup: Some(CleanupObservation::Unproven),
                    stdout_limit_exceeded: false,
                    response: None,
                    detail,
                });
                return Ok(ExecutionObservation {
                    outcome: ExternalOutcome::SendUncertain,
                    response_digest: None,
                    wire_sha256: self.wire_sha256.clone(),
                    external_io_count: 1,
                    retry_count: 0,
                });
            }
        };

        self.inject_fault_hook("response.decode");
        let decoded = decode_response_frame(&outcome.stdout).ok();
        let frame = match decoded {
            Some(InvokeResponse::Success { .. }) => FrameObservation::ValidSuccess,
            Some(InvokeResponse::TypedError { .. }) => FrameObservation::ValidError,
            None => FrameObservation::InvalidOrMissing,
        };
        self.inject_fault_hook("response.classify");
        let classification = classify(ProcessRuntimeObservation::Completed {
            exit: outcome.exit,
            frame,
            stdout_limit_exceeded: outcome.stdout_limit_exceeded,
            stderr_truncated: outcome.stderr_truncated,
            cleanup: outcome.cleanup,
        });
        let response_digest = if matches!(
            frame,
            FrameObservation::ValidSuccess | FrameObservation::ValidError
        ) {
            Some(sha256_hex(&outcome.stdout))
        } else {
            None
        };
        self.last_report = Some(ProcessExecutionReport {
            classification,
            exit: Some(outcome.exit),
            cleanup: Some(outcome.cleanup),
            stdout_limit_exceeded: outcome.stdout_limit_exceeded,
            response: decoded,
            detail: classification.reason.to_owned(),
        });
        Ok(ExecutionObservation {
            outcome: classification.outcome,
            response_digest,
            wire_sha256: self.wire_sha256.clone(),
            external_io_count: 1,
            retry_count: 0,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fixture::{input_case, materialize_fixture, record_and_boundary};
    use v25_core::types::ExternalOutcome;

    fn executor_for(
        layout: &crate::fixture::FixtureLayout,
        execution_id: &str,
        case: &str,
    ) -> ProcessInvokeExecutor {
        ProcessInvokeExecutor::new(
            layout.descriptor.clone(),
            format!("v25:{execution_id}:1"),
            input_case(case),
        )
        .expect("executor")
    }

    #[test]
    fn profile_success_is_responded_once_and_clean() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-success";
        let mut executor = executor_for(&layout, execution_id, "success");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::RespondedOk);
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(observation.retry_count, 0);
        assert!(observation.response_digest.is_some());
        let report = executor.last_report().expect("report");
        assert_eq!(report.classification.reason, "responded");
        assert_eq!(report.cleanup, Some(CleanupObservation::VerifiedClean));
    }

    #[test]
    fn profile_typed_error_is_responded() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-error";
        let mut executor = executor_for(&layout, execution_id, "typed_error");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::RespondedError);
        let report = executor.last_report().expect("report");
        assert_eq!(report.classification.reason, "responded");
    }

    #[test]
    fn profile_missing_frame_is_uncertain() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-eof";
        let mut executor = executor_for(&layout, execution_id, "eof");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert!(observation.response_digest.is_none());
    }

    #[test]
    fn profile_rejects_missing_or_mismatched_boundary_without_io() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-boundary";
        let mut executor = executor_for(&layout, execution_id, "success");
        let (record, _boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        assert_eq!(
            executor.execute(None, &record),
            Err(ExecutorRejection::MissingCommittedBoundary)
        );
        let wrong_boundary = BoundaryReceipt {
            boundary_id: "wrong".to_owned(),
            execution_id: execution_id.to_owned(),
            attempt: 1,
            ticket_digest: "0".repeat(64),
            fence: "fence-e2".to_owned(),
            committed_at_ms: 1,
        };
        assert_eq!(
            executor.execute(Some(&wrong_boundary), &record),
            Err(ExecutorRejection::BoundaryExecutionMismatch)
        );
    }
}
