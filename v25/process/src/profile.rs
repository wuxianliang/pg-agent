//! v25-process-invoke-v1 implementation of the core Executor port.

use std::error::Error;
use std::fmt;

use v25_core::digest::{input_bytes_sha256_hex, sha256_hex};
use v25_core::ports::{ExecutionObservation, Executor, ExecutorRejection};
use v25_core::strict_json::JsonObject;
use v25_core::types::{
    BoundaryReceipt, ExecutionObservationMetadata, ExecutionRecord, ExternalOutcome,
};

use crate::artifact::{verify_artifact, verify_artifact_ref_binding, verify_runtime};
use crate::classify::{
    CleanupObservation, ExitObservation, FrameObservation, ProcessClassification,
    ProcessRuntimeObservation, classify, completed_metadata, io_after_spawn_metadata,
};
use crate::descriptor::ProcessDescriptorV1;
use crate::frame::{
    InvokeRequest, InvokeResponse, RESPONSE_MAX_BYTES, STDERR_RETAINED_BYTES, decode_response_frame,
};
use crate::spawn_unix::{
    OneShotError, OneShotSpec, SpawnFaultInjection, SpawnStageEvents, run_one_shot,
};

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
    pub response_decode_error: Option<String>,
    pub stdout: Vec<u8>,
    pub spawn_events: Option<SpawnStageEvents>,
    pub detail: String,
}

type FaultHook = Box<dyn Fn(&str) + Send>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResponseDecodeFaultInjection {
    ReturnInvalid,
    Truncate,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ResponseClassifyFaultInjection {
    Timeout,
}

pub struct ProcessInvokeExecutor {
    descriptor: ProcessDescriptorV1,
    fault_hook: Option<FaultHook>,
    spawn_fault_injection: SpawnFaultInjection,
    response_decode_fault: Option<ResponseDecodeFaultInjection>,
    response_classify_fault: Option<ResponseClassifyFaultInjection>,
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
            spawn_fault_injection: SpawnFaultInjection::None,
            response_decode_fault: None,
            response_classify_fault: None,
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
        self.spawn_fault_injection = SpawnFaultInjection::CleanupVerifyUnproven;
    }

    /// Conformance-only combined process_group.kill/cleanup.verify injection.
    /// The first group kill is deliberately mis-targeted so a fixture descendant
    /// observably survives it; a correct kill is still performed immediately as
    /// cleanup, and cleanup verification is then forced to Unproven after the
    /// real verification work.
    pub fn inject_process_group_survive_and_cleanup_failure_for_conformance(&mut self) {
        self.spawn_fault_injection =
            SpawnFaultInjection::ProcessGroupKillFailOnceAndCleanupVerifyUnproven;
    }

    /// Conformance-only stdout.read injection which amplifies real child output
    /// at the pipe-read boundary until the configured stdout cap is exceeded.
    pub fn inject_stdout_over_cap_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::StdoutOverCap;
    }

    /// Conformance-only stderr.read injection which amplifies real child output
    /// at the pipe-read boundary until the configured stderr cap is exceeded.
    pub fn inject_stderr_over_cap_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::StderrOverCap;
    }

    /// Conformance-only spawn exec-error-pipe fault. The target is never started.
    pub fn inject_spawn_not_started_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::SpawnNotStarted;
    }

    /// Conformance-only stdin.write byte corruption at the pipe-write boundary.
    pub fn inject_stdin_write_corruption_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::CorruptStdinWrite;
    }

    /// Conformance-only stderr.read byte corruption at the pipe-read boundary.
    pub fn inject_stderr_read_corruption_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::CorruptStderrRead;
    }

    /// Conformance-only child.reap fail_before fault. Cleanup still reaps the
    /// real child internally so the injection cannot leak a zombie.
    pub fn inject_child_reap_fail_before_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::FailBeforeReap;
    }

    /// Conformance-only deadline.wait timeout injection: the action deadline is
    /// forced to expire inside the runtime pump rather than merely selecting a
    /// fixture case.
    pub fn inject_deadline_timeout_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::ForceTimeout;
    }

    /// Conformance-only child.exit signal injection: the real child process
    /// group is signalled after spawn and the resulting signal exit is observed.
    pub fn inject_child_exit_signal_for_conformance(&mut self) {
        self.spawn_fault_injection = SpawnFaultInjection::KillChildSignal;
    }

    /// Conformance-only response.decode byte fault. The mutation is applied to
    /// the exact bytes after process cleanup and immediately before strict
    /// response decoding; normal constructors leave it disabled.
    pub fn inject_response_decode_fault_for_conformance(
        &mut self,
        fault: ResponseDecodeFaultInjection,
    ) {
        self.response_decode_fault = Some(fault);
    }

    /// Conformance-only response.classify timeout injection. The exact runtime
    /// classification input is mutated at the response.classify boundary; the
    /// child process itself is allowed to exit successfully so a timeout
    /// classification is attributable to the injection rather than fixture
    /// semantics.
    pub fn inject_response_classify_timeout_for_conformance(&mut self) {
        self.response_classify_fault = Some(ResponseClassifyFaultInjection::Timeout);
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
            response_decode_error: None,
            stdout: Vec::new(),
            spawn_events: None,
            detail: detail.into(),
        });
        ExecutionObservation {
            outcome: classification.outcome,
            response_digest: None,
            wire_sha256: self.wire_sha256.clone(),
            external_io_count: 0,
            retry_count: 0,
            metadata: ExecutionObservationMetadata::not_applicable(),
        }
    }

    fn preflight(&self, record: &ExecutionRecord) -> Result<Vec<u8>, String> {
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
        self.inject_fault_hook("artifact.verify");
        let artifact = verify_artifact(
            self.descriptor.artifact_path(),
            record.artifact_ref().artifact_digest(),
        )
        .map_err(|err| format!("artifact verification failed: {err}"))?;
        if artifact.path() != self.descriptor.artifact_path() {
            return Err("artifact canonical path does not match descriptor".to_owned());
        }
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
        // A synchronous conformance hook may replace the fixture runtime after
        // the first verification. Re-verifying here detects that deterministic
        // replacement before spawn. This shrinks but does not eliminate the
        // documented runtime path replacement race.
        let runtime = verify_runtime(
            self.descriptor.argv0(),
            self.descriptor.artifact_mode(),
            record.artifact_ref().runtime_digest(),
        )
        .map_err(|err| format!("runtime post-hook re-verification failed: {err}"))?;
        if runtime.argv0() != self.descriptor.argv0() {
            return Err("runtime canonical path does not match descriptor".to_owned());
        }
        Ok(artifact.into_bytes())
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
        let verified_artifact_bytes = match self.preflight(record) {
            Ok(bytes) => bytes,
            Err(detail) => {
                return Ok(self.not_sent(detail, ProcessRuntimeObservation::PreSpawnInvalid));
            }
        };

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
            verified_artifact_bytes,
            cwd: self.descriptor.cwd().to_owned(),
            env: self.descriptor.env().clone(),
            request_wire: self.request_wire.clone(),
            timeout_ms: self.descriptor.limits().timeout_ms,
            stdout_cap,
            stderr_cap,
            cleanup_margin_ms: self.descriptor.limits().cleanup_margin_ms,
            fault_injection: self.spawn_fault_injection,
        };

        self.inject_fault_hook("spawn.before");
        let outcome = match run_one_shot(&spec) {
            Ok(outcome) => outcome,
            Err(OneShotError::SpawnNotStarted(detail)) => {
                return Ok(self.not_sent(detail, ProcessRuntimeObservation::SpawnNotStarted));
            }
            Err(OneShotError::IoAfterSpawn(detail)) => {
                let runtime_observation = ProcessRuntimeObservation::IoAfterSpawn;
                let classification = classify(runtime_observation);
                self.last_report = Some(ProcessExecutionReport {
                    classification,
                    exit: None,
                    cleanup: Some(CleanupObservation::Unproven),
                    stdout_limit_exceeded: false,
                    response: None,
                    response_decode_error: None,
                    stdout: Vec::new(),
                    spawn_events: None,
                    detail,
                });
                return Ok(ExecutionObservation {
                    outcome: ExternalOutcome::SendUncertain,
                    response_digest: None,
                    wire_sha256: self.wire_sha256.clone(),
                    external_io_count: 1,
                    retry_count: 0,
                    metadata: io_after_spawn_metadata(),
                });
            }
        };

        self.inject_fault_hook("response.decode");
        let mut response_wire = outcome.stdout.clone();
        if let Some(fault) = self.response_decode_fault {
            match fault {
                ResponseDecodeFaultInjection::ReturnInvalid => {
                    if response_wire.is_empty() {
                        response_wire.extend_from_slice(b"invalid\n");
                    } else {
                        response_wire[0] = b'!';
                    }
                }
                ResponseDecodeFaultInjection::Truncate => {
                    let truncated_len = response_wire.len() / 2;
                    response_wire.truncate(truncated_len);
                }
            }
        }
        let decoded_result = decode_response_frame(&response_wire);
        let response_decode_error = decoded_result.as_ref().err().map(ToString::to_string);
        let decoded = decoded_result.ok();
        let frame = match decoded {
            Some(InvokeResponse::Success { .. }) => FrameObservation::ValidSuccess,
            Some(InvokeResponse::TypedError { .. }) => FrameObservation::ValidError,
            None => FrameObservation::InvalidOrMissing,
        };
        self.inject_fault_hook("response.classify");
        let runtime_observation =
            if self.response_classify_fault == Some(ResponseClassifyFaultInjection::Timeout) {
                ProcessRuntimeObservation::Completed {
                    exit: ExitObservation::Timeout,
                    frame,
                    stdout_limit_exceeded: outcome.stdout_limit_exceeded,
                    stderr_truncated: outcome.stderr_truncated,
                    cleanup: outcome.cleanup,
                }
            } else {
                ProcessRuntimeObservation::Completed {
                    exit: outcome.exit,
                    frame,
                    stdout_limit_exceeded: outcome.stdout_limit_exceeded,
                    stderr_truncated: outcome.stderr_truncated,
                    cleanup: outcome.cleanup,
                }
            };
        let classification = classify(runtime_observation);
        let metadata = completed_metadata(
            outcome.exit,
            outcome.stderr_truncated,
            outcome.cleanup,
            classification,
        );
        let response_digest = if matches!(
            frame,
            FrameObservation::ValidSuccess | FrameObservation::ValidError
        ) {
            Some(sha256_hex(&response_wire))
        } else {
            None
        };
        self.last_report = Some(ProcessExecutionReport {
            classification,
            exit: Some(outcome.exit),
            cleanup: Some(outcome.cleanup),
            stdout_limit_exceeded: outcome.stdout_limit_exceeded,
            response: decoded,
            response_decode_error,
            stdout: outcome.stdout.clone(),
            spawn_events: Some(outcome.events.clone()),
            detail: classification.reason.to_owned(),
        });
        Ok(ExecutionObservation {
            outcome: classification.outcome,
            response_digest,
            wire_sha256: self.wire_sha256.clone(),
            external_io_count: 1,
            retry_count: 0,
            metadata,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fixture::{
        input_case, input_case_with_params, materialize_fixture, record_and_boundary,
    };
    use std::fs;
    use std::os::unix::fs::MetadataExt;
    use std::sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    };
    use v25_core::types::{
        CleanupMetadata, ExecutionObservationMetadata, ExternalOutcome, ObservationField,
    };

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

    const REPLACEMENT_SCRIPT: &[u8] = br#"import sys
sys.stdin.read()
sys.stdout.write('{"v":2,"ok":false,"error":{"code":"replaced","message":"replaced"}}\n')
sys.stdout.flush()
sys.exit(3)
"#;

    fn execute_with_spawn_hook(
        layout: &crate::fixture::FixtureLayout,
        execution_id: &str,
        hook: impl Fn(&str) + Send + 'static,
    ) -> (
        v25_core::ports::ExecutionObservation,
        ProcessExecutionReport,
    ) {
        let mut executor = executor_for(layout, execution_id, "success");
        executor.set_fault_hook(Box::new(hook));
        let (record, boundary) = record_and_boundary(layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        let report = executor.last_report().cloned().expect("report");
        (observation, report)
    }

    fn assert_verified_bytes_executed(
        observation: &v25_core::ports::ExecutionObservation,
        report: &ProcessExecutionReport,
    ) {
        assert_eq!(observation.outcome, ExternalOutcome::RespondedOk);
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(observation.retry_count, 0);
        assert!(observation.response_digest.is_some());
        assert_eq!(report.classification.reason, "responded");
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
        assert_eq!(observation.metadata.exit_code, ObservationField::Value(0));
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
    }

    #[test]
    fn pre_spawn_invalid_metadata_is_not_applicable() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-pre-spawn-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        let (record, boundary) = record_and_boundary(&layout, execution_id, b"wrong wire\n");
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::KnownNotSent);
        assert_eq!(observation.external_io_count, 0);
        assert_eq!(
            observation.metadata,
            ExecutionObservationMetadata::not_applicable()
        );
    }

    #[test]
    fn spawn_not_started_metadata_is_not_applicable() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-spawn-not-started-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_spawn_not_started_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::KnownNotSent);
        assert_eq!(observation.external_io_count, 0);
        assert_eq!(
            observation.metadata,
            ExecutionObservationMetadata::not_applicable()
        );
    }

    #[test]
    fn io_after_spawn_metadata_is_unknown_and_debted() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-io-after-spawn-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_child_reap_fail_before_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(observation.external_io_count, 1);
        assert_eq!(observation.metadata.exit_code, ObservationField::Unknown);
        assert_eq!(observation.metadata.signal, ObservationField::Unknown);
        assert_eq!(observation.metadata.timed_out, ObservationField::Unknown);
        assert_eq!(
            observation.metadata.stderr_truncated,
            ObservationField::Unknown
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
            ObservationField::Value(Some("io_after_spawn".to_owned()))
        );
    }

    #[test]
    fn deadline_timeout_metadata_marks_timeout_without_exit_status() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-timeout-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_deadline_timeout_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(true)
        );
        assert_eq!(
            observation.metadata.exit_code,
            ObservationField::NotApplicable
        );
        assert_eq!(observation.metadata.signal, ObservationField::NotApplicable);
    }

    #[test]
    fn response_classify_injection_does_not_fabricate_process_metadata() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-classify-injection-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_response_classify_timeout_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(observation.metadata.exit_code, ObservationField::Value(0));
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
    }

    #[test]
    fn nonzero_exit_metadata_is_propagated() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-exit-metadata";
        let mut executor = executor_for(&layout, execution_id, "exit_1");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(observation.metadata.exit_code, ObservationField::Value(1));
        assert_eq!(observation.metadata.signal, ObservationField::NotApplicable);
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
    }

    #[test]
    fn signal_metadata_is_propagated() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-signal-metadata";
        let mut executor = executor_for(&layout, execution_id, "signal");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        assert_eq!(
            observation.metadata.exit_code,
            ObservationField::NotApplicable
        );
        assert_eq!(
            observation.metadata.signal,
            ObservationField::Value(libc::SIGTERM.to_string())
        );
        assert_eq!(
            observation.metadata.timed_out,
            ObservationField::Value(false)
        );
    }

    #[test]
    fn stderr_truncation_metadata_is_propagated() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-stderr-metadata";
        let mut executor = ProcessInvokeExecutor::new(
            layout.descriptor.clone(),
            format!("v25:{execution_id}:1"),
            input_case_with_params(
                "success",
                JsonObject::from([(
                    "stderr_bytes".to_owned(),
                    v25_core::strict_json::JsonValue::Integer(
                        v25_core::strict_json::SafeInteger::new(20_000).expect("safe integer"),
                    ),
                )]),
            ),
        )
        .expect("executor");
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::RespondedOk);
        assert_eq!(
            observation.metadata.stderr_truncated,
            ObservationField::Value(true)
        );
    }

    #[test]
    fn cleanup_debt_metadata_is_propagated_without_reclassifying_response() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-cleanup-metadata";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_cleanup_verify_failure_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::RespondedOk);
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
            ObservationField::Value(Some("process_cleanup_unproven".to_owned()))
        );
    }

    #[test]
    fn post_verify_rename_replacement_executes_verified_bytes() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-rename-replacement";
        let artifact_path = layout.artifact_path.clone();
        let hook_path = artifact_path.clone();
        let original_ino = fs::metadata(&artifact_path)
            .expect("artifact metadata")
            .ino();
        let fired = Arc::new(AtomicBool::new(false));
        let fired_in_hook = fired.clone();
        let (observation, report) = execute_with_spawn_hook(&layout, execution_id, move |point| {
            if point == "spawn.before" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                let replacement_path = format!("{hook_path}.replacement");
                fs::write(&replacement_path, REPLACEMENT_SCRIPT).expect("write replacement");
                fs::rename(&replacement_path, &hook_path).expect("rename replacement");
            }
        });
        assert!(fired.load(Ordering::SeqCst));
        assert_verified_bytes_executed(&observation, &report);
        assert_eq!(
            fs::read(&artifact_path).expect("read replaced artifact"),
            REPLACEMENT_SCRIPT
        );
        assert_ne!(
            fs::metadata(&artifact_path)
                .expect("artifact metadata")
                .ino(),
            original_ino
        );
    }

    #[test]
    fn post_verify_in_place_modification_executes_verified_bytes() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-in-place-modification";
        let artifact_path = layout.artifact_path.clone();
        let hook_path = artifact_path.clone();
        let original_ino = fs::metadata(&artifact_path)
            .expect("artifact metadata")
            .ino();
        let fired = Arc::new(AtomicBool::new(false));
        let fired_in_hook = fired.clone();
        let (observation, report) = execute_with_spawn_hook(&layout, execution_id, move |point| {
            if point == "spawn.before" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                fs::write(&hook_path, REPLACEMENT_SCRIPT).expect("in-place modification");
            }
        });
        assert!(fired.load(Ordering::SeqCst));
        assert_verified_bytes_executed(&observation, &report);
        assert_eq!(
            fs::read(&artifact_path).expect("read modified artifact"),
            REPLACEMENT_SCRIPT
        );
        assert_eq!(
            fs::metadata(&artifact_path)
                .expect("artifact metadata")
                .ino(),
            original_ino
        );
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
    fn response_classify_timeout_injection_preserves_child_exit_evidence() {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-profile-classify-timeout-injection";
        let mut executor = executor_for(&layout, execution_id, "success");
        executor.inject_response_classify_timeout_for_conformance();
        let (record, boundary) =
            record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        assert_eq!(observation.outcome, ExternalOutcome::SendUncertain);
        let report = executor.last_report().expect("report");
        assert_eq!(report.exit, Some(ExitObservation::Code(0)));
        assert_eq!(report.classification.reason, "timeout");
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
            authorization_expiry_ms: 1u64
                .saturating_add(layout.descriptor.limits().max_action_deadline_ms),
        };
        assert_eq!(
            executor.execute(Some(&wrong_boundary), &record),
            Err(ExecutorRejection::BoundaryExecutionMismatch)
        );
    }
}
