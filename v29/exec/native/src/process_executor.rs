//! V29 narrowing around the vendored v25 process executor.
//!
//! The vendored executor owns the one-shot spawn, verified-bytes handoff, exact
//! response-frame decoding, output caps, deadline, reap, and cleanup classification.
//! This module adds only the owner-entry binding required by V29: the exact approved
//! descriptor object and args object, the durable record digests, a second outbound
//! frame decode, strict trusted-root launch admission, and conservative report
//! validation before evidence is written. It contains no retry path.

use v25_core::digest::sha256_hex;
use v25_core::ports::{ExecutionObservation, Executor};
use v25_core::strict_json::JsonValue;
use v25_core::types::{
    ArtifactMode, CleanupMetadata, EvidenceRecord, ExecutionRecord, ObservationField,
};
use v25_process::descriptor::ProcessDescriptorV1;
use v25_process::frame::{
    InvokeResponse, RESPONSE_MAX_BYTES, decode_invoke_request, decode_response_frame,
};
use v25_process::profile::{ProcessExecutionReport, ProcessInvokeExecutor};

use crate::process_security::{
    LaunchPathKind, Refusal, TrustedRoot, admit_launch_path,
};

pub const FIXED_CHILD_PATH: &str = "/usr/bin:/bin";

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TrustedRootSpec {
    pub path: String,
    pub owner_uid: u32,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ProcessExecutorError {
    pub stage: &'static str,
    pub code: &'static str,
    pub detail: Option<String>,
}

impl ProcessExecutorError {
    fn new(stage: &'static str, code: &'static str) -> Self {
        Self { stage, code, detail: None }
    }

    fn with_detail(stage: &'static str, code: &'static str, detail: impl Into<String>) -> Self {
        Self { stage, code, detail: Some(detail.into()) }
    }
}

fn preparation_error(code: &'static str) -> ProcessExecutorError {
    ProcessExecutorError::new("process_invocation", code)
}

fn security_error(code: &'static str, refusal: Refusal) -> ProcessExecutorError {
    ProcessExecutorError::with_detail("process_security", code, refusal.code())
}

/// Parse the local execute-context trusted-root list without touching the filesystem.
///
/// Shape: `{"trusted_roots":[{"owner_uid":501,"path":"/absolute/root"}]}`.
/// The list is intentionally outside `process_invocation`: the invocation object is
/// part of the durable create-envelope replay identity, while local root admission is
/// host execution context.
pub fn parse_process_context(value: &JsonValue) -> Result<Vec<TrustedRootSpec>, ProcessExecutorError> {
    let JsonValue::Object(object) = value else {
        return Err(preparation_error("malformed_process_context"));
    };
    if object.len() != 1 {
        return Err(preparation_error("malformed_process_context"));
    }
    let Some(JsonValue::Array(items)) = object.get("trusted_roots") else {
        return Err(preparation_error("malformed_process_context"));
    };
    if items.is_empty() || items.len() > 32 {
        return Err(preparation_error("trusted_roots_missing"));
    }
    let mut roots = Vec::with_capacity(items.len());
    for item in items {
        let JsonValue::Object(root) = item else {
            return Err(preparation_error("malformed_trusted_root"));
        };
        if root.len() != 2 {
            return Err(preparation_error("malformed_trusted_root"));
        }
        let Some(JsonValue::String(path)) = root.get("path") else {
            return Err(preparation_error("malformed_trusted_root"));
        };
        let owner_uid = match root.get("owner_uid") {
            Some(JsonValue::Integer(value)) => {
                let integer = i64::from(*value);
                u32::try_from(integer).map_err(|_| preparation_error("malformed_trusted_root"))?
            }
            _ => return Err(preparation_error("malformed_trusted_root")),
        };
        if path.is_empty() || !path.starts_with('/') || path.contains('\0') {
            return Err(preparation_error("malformed_trusted_root"));
        }
        roots.push(TrustedRootSpec { path: path.clone(), owner_uid });
    }
    Ok(roots)
}

fn build_trusted_roots(specs: &[TrustedRootSpec]) -> Result<Vec<TrustedRoot>, ProcessExecutorError> {
    let mut roots = Vec::with_capacity(specs.len());
    for spec in specs {
        roots.push(
            TrustedRoot::new_strict(&spec.path, spec.owner_uid)
                .map_err(|refusal| security_error("trusted_root_invalid", refusal))?,
        );
    }
    Ok(roots)
}

/// A process invocation parsed from the internal create envelope and bound to the
/// durable execution record before any ledger or process side effect.
pub struct PreparedProcessInvocation {
    descriptor: ProcessDescriptorV1,
    executor: ProcessInvokeExecutor,
}

impl PreparedProcessInvocation {
    pub fn new(
        invocation: &JsonValue,
        record: &ExecutionRecord,
    ) -> Result<Self, ProcessExecutorError> {
        let JsonValue::Object(object) = invocation else {
            return Err(preparation_error("malformed_process_invocation"));
        };
        if object.len() != 2 {
            return Err(preparation_error("malformed_process_invocation"));
        }
        let (Some(descriptor_value), Some(JsonValue::Object(args))) =
            (object.get("descriptor"), object.get("args"))
        else {
            return Err(preparation_error("malformed_process_invocation"));
        };
        let descriptor = ProcessDescriptorV1::from_json_value(descriptor_value)
            .map_err(|_| preparation_error("malformed_descriptor"))?;
        if descriptor.canonical_value() != *descriptor_value {
            return Err(preparation_error("descriptor_not_canonical"));
        }
        if descriptor.artifact_mode() != ArtifactMode::Script {
            return Err(preparation_error("executable_mode_unsupported"));
        }
        descriptor
            .validate_args(args)
            .map_err(|_| preparation_error("args_schema_violation"))?;
        validate_hardened_environment(&descriptor)?;

        if descriptor.descriptor_digest() != record.artifact_ref().descriptor_digest() {
            return Err(preparation_error("descriptor_digest_mismatch"));
        }
        if descriptor.artifact_mode() != record.artifact_ref().artifact_mode()
            || descriptor.approval_id() != record.artifact_ref().approval_id()
        {
            return Err(preparation_error("artifact_ref_binding_mismatch"));
        }

        let reservation = format!("v25:{}:{}", record.execution_id(), record.attempt());
        let executor = ProcessInvokeExecutor::new(descriptor.clone(), reservation, args.clone())
            .map_err(|_| preparation_error("invoke_frame_invalid"))?;
        if executor.input_bytes_sha256() != record.input_bytes_sha256() {
            return Err(preparation_error("invoke_frame_digest_mismatch"));
        }
        let decoded = decode_invoke_request(executor.request_wire(), &descriptor)
            .map_err(|_| preparation_error("invoke_frame_invalid"))?;
        if decoded.reservation() != format!("v25:{}:{}", record.execution_id(), record.attempt())
            || decoded.tool() != descriptor.tool()
            || decoded.args() != args
        {
            return Err(preparation_error("invoke_frame_invalid"));
        }
        Ok(Self { descriptor, executor })
    }

    /// Validate host launch admission immediately before the external action edge,
    /// then invoke the vendored executor exactly once.
    pub fn execute_once(
        mut self,
        boundary: &v25_core::types::BoundaryReceipt,
        record: &ExecutionRecord,
        root_specs: &[TrustedRootSpec],
    ) -> Result<ProcessExecutionResult, ProcessExecutorError> {
        let roots = build_trusted_roots(root_specs)?;
        if roots.is_empty() {
            return Err(ProcessExecutorError::new("process_security", "trusted_roots_missing"));
        }
        admit_launch_path(self.descriptor.argv0(), LaunchPathKind::RegularFile, &roots)
            .map_err(|refusal| security_error("interpreter_not_admitted", refusal))?;
        admit_launch_path(self.descriptor.artifact_path(), LaunchPathKind::RegularFile, &roots)
            .map_err(|refusal| security_error("artifact_not_admitted", refusal))?;
        admit_launch_path(self.descriptor.cwd(), LaunchPathKind::Directory, &roots)
            .map_err(|refusal| security_error("cwd_not_admitted", refusal))?;

        let observation = self
            .executor
            .execute(Some(boundary), record)
            .map_err(|_| ProcessExecutorError::new("process_action", "executor_rejected"))?;
        let report = self
            .executor
            .last_report()
            .cloned()
            .ok_or_else(|| ProcessExecutorError::new("process_action", "process_report_missing"))?;
        validate_execution_report(&self.executor, &observation, &report)?;
        Ok(ProcessExecutionResult { observation, report })
    }
}

fn validate_hardened_environment(descriptor: &ProcessDescriptorV1) -> Result<(), ProcessExecutorError> {
    match descriptor.env().get("PATH") {
        Some(path) if path == FIXED_CHILD_PATH => {}
        _ => return Err(preparation_error("path_env_not_fixed")),
    }
    for key in descriptor.env().keys() {
        if v25_process::descriptor::is_forbidden_env_key(key) {
            return Err(preparation_error("forbidden_environment"));
        }
    }
    let interpreter = std::path::Path::new(descriptor.argv0())
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("");
    if matches!(interpreter, "sh" | "bash" | "dash" | "zsh" | "csh" | "tcsh" | "ksh") {
        return Err(preparation_error("shell_interpreter_forbidden"));
    }
    Ok(())
}

fn validate_execution_report(
    executor: &ProcessInvokeExecutor,
    observation: &ExecutionObservation,
    report: &ProcessExecutionReport,
) -> Result<(), ProcessExecutorError> {
    let invalid = || ProcessExecutorError::new("process_action", "process_response_unvalidated");
    if observation.retry_count != 0 || observation.external_io_count > 1 {
        return Err(invalid());
    }
    let expected_io_count = if observation.outcome == v25_core::types::ExternalOutcome::KnownNotSent { 0 } else { 1 };
    if observation.external_io_count != expected_io_count {
        return Err(invalid());
    }
    if observation.wire_sha256 != executor.wire_sha256() {
        return Err(invalid());
    }
    if let Some(digest) = &observation.response_digest {
        if report.stdout_limit_exceeded || report.stdout.len() > RESPONSE_MAX_BYTES {
            return Err(invalid());
        }
        let Ok(decoded) = decode_response_frame(&report.stdout) else {
            return Err(invalid());
        };
        if sha256_hex(&report.stdout) != *digest || report.response.as_ref() != Some(&decoded) {
            return Err(invalid());
        }
    } else if report.response.is_some() {
        return Err(invalid());
    }
    Ok(())
}

/// Canonical Cordis tool-result body projected from a validated process response.
///
/// The process wire frame remains the local exact evidence.  The durable PostgreSQL
/// ToolResultRecord instead carries the semantic tool outcome consumed by the frozen
/// settlement projection; this function is the single deterministic transformation
/// and never manufactures a response unless the vendored decoder already accepted
/// one.
pub fn tool_result_projection_bytes(response: &InvokeResponse) -> Vec<u8> {
    fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
        JsonValue::Object(entries.into_iter().map(|(key, value)| (key.to_owned(), value)).collect())
    }
    let result = match response {
        InvokeResponse::Success { value, .. } => object(vec![
            ("output", value.clone()),
            ("status", JsonValue::String("ok".to_owned())),
            ("usage", JsonValue::Null),
        ]),
        InvokeResponse::TypedError { code, message } => object(vec![
            ("output", object(vec![
                ("error", object(vec![
                    ("code", JsonValue::String(code.clone())),
                    ("message", JsonValue::String(message.clone())),
                ])),
            ])),
            ("status", JsonValue::String("error".to_owned())),
            ("usage", JsonValue::Null),
        ]),
    };
    object(vec![
        ("kind", JsonValue::String("tool_call".to_owned())),
        ("result", result),
    ]).canonical_bytes()
}

pub struct ProcessExecutionResult {
    pub observation: ExecutionObservation,
    pub report: ProcessExecutionReport,
}

/// Evidence-facing scalar projection of a process report. It deliberately omits
/// stdout and every response body; only classification, metadata, and digests cross
/// this boundary.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ProcessEvidenceFacts {
    pub outcome: v25_core::types::ExternalOutcome,
    pub observation: String,
    pub response_digest: Option<String>,
    pub wire_sha256: String,
    pub exit_code: Option<i64>,
    pub signal: Option<String>,
    pub timed_out: Option<bool>,
    pub stderr_truncated: Option<bool>,
    pub cleanup_status: String,
    pub manual_debt: bool,
    pub residual_debt: Option<String>,
    pub external_io_count: u32,
}

fn optional_i64(field: &ObservationField<i64>) -> Option<i64> {
    match field {
        ObservationField::Value(value) => Some(*value),
        ObservationField::NotApplicable | ObservationField::Unknown => None,
    }
}

fn optional_string(field: &ObservationField<String>) -> Option<String> {
    match field {
        ObservationField::Value(value) => Some(value.clone()),
        ObservationField::NotApplicable | ObservationField::Unknown => None,
    }
}

fn optional_bool(field: &ObservationField<bool>) -> Option<bool> {
    match field {
        ObservationField::Value(value) => Some(*value),
        ObservationField::NotApplicable | ObservationField::Unknown => None,
    }
}

fn cleanup_status(field: &ObservationField<CleanupMetadata>) -> String {
    match field {
        ObservationField::Value(CleanupMetadata::VerifiedClean) => "verified_clean",
        ObservationField::Value(CleanupMetadata::Failed) => "failed",
        ObservationField::Value(CleanupMetadata::Unproven) => "unproven",
        ObservationField::NotApplicable => "not_applicable",
        ObservationField::Unknown => "unknown",
    }
    .to_owned()
}

pub fn evidence_facts(result: &ProcessExecutionResult) -> ProcessEvidenceFacts {
    let metadata = &result.observation.metadata;
    let classification = result.report.classification;
    let residual_debt = match &metadata.residual_debt {
        ObservationField::Value(value) => value.clone(),
        ObservationField::NotApplicable | ObservationField::Unknown => {
            if classification.residual_debt {
                Some(classification.reason.to_owned())
            } else {
                None
            }
        }
    };
    ProcessEvidenceFacts {
        outcome: result.observation.outcome,
        observation: classification.reason.to_owned(),
        response_digest: result.observation.response_digest.clone(),
        wire_sha256: result.observation.wire_sha256.clone(),
        exit_code: optional_i64(&metadata.exit_code),
        signal: optional_string(&metadata.signal),
        timed_out: optional_bool(&metadata.timed_out),
        stderr_truncated: optional_bool(&metadata.stderr_truncated),
        cleanup_status: cleanup_status(&metadata.cleanup_status),
        manual_debt: classification.manual_debt,
        residual_debt,
        external_io_count: result.observation.external_io_count,
    }
}

/// Test/helper projection used by the owner action slot when it fills an EvidenceRecord.
pub fn apply_process_facts(evidence: &mut EvidenceRecord, facts: &ProcessEvidenceFacts) {
    evidence.observation = facts.observation.clone();
    evidence.response_digest = facts.response_digest.clone();
    evidence.wire_sha256 = facts.wire_sha256.clone();
    evidence.exit_code = facts.exit_code;
    evidence.signal = facts.signal.clone();
    evidence.timed_out = facts.timed_out;
    evidence.stderr_truncated = facts.stderr_truncated;
    evidence.cleanup_status = facts.cleanup_status.clone();
    evidence.manual_debt = facts.manual_debt;
    evidence.residual_debt = facts.residual_debt.clone();
}

#[cfg(test)]
mod tests {
    use super::*;
    use v25_process::fixture::{input_case, materialize_fixture, record_and_boundary};

    fn execute_fixture_with(
        configure: impl FnOnce(&mut ProcessInvokeExecutor),
    ) -> ProcessExecutionResult {
        let layout = materialize_fixture().expect("fixture");
        let execution_id = "exec-gc06-wrapper-unit";
        let mut executor = ProcessInvokeExecutor::new(
            layout.descriptor.clone(),
            format!("v25:{execution_id}:1"),
            input_case("success"),
        )
        .expect("executor");
        configure(&mut executor);
        let (record, boundary) = record_and_boundary(&layout, execution_id, executor.request_wire());
        let observation = executor.execute(Some(&boundary), &record).expect("execute");
        let report = executor.last_report().cloned().expect("report");
        validate_execution_report(&executor, &observation, &report).expect("validated report");
        ProcessExecutionResult { observation, report }
    }

    #[test]
    fn cleanup_failure_is_projected_as_manual_residual_debt() {
        let result = execute_fixture_with(|executor| {
            executor.inject_cleanup_verify_failure_for_conformance();
        });
        let facts = evidence_facts(&result);
        assert_eq!(facts.outcome, v25_core::types::ExternalOutcome::RespondedOk);
        assert_eq!(facts.cleanup_status, "unproven");
        assert!(facts.manual_debt);
        assert_eq!(facts.residual_debt.as_deref(), Some("process_cleanup_unproven"));
        assert!(facts.response_digest.is_some());
    }

    #[test]
    fn semantic_tool_result_projection_is_deterministic() {
        let success = InvokeResponse::Success {
            value: JsonValue::String("ok".to_owned()),
            wall_ms: Some(7),
        };
        assert_eq!(
            tool_result_projection_bytes(&success),
            br#"{"kind":"tool_call","result":{"output":"ok","status":"ok","usage":null}}"#.as_slice(),
        );
        let error = InvokeResponse::TypedError {
            code: "typed_error".to_owned(),
            message: "bounded".to_owned(),
        };
        assert_eq!(
            tool_result_projection_bytes(&error),
            br#"{"kind":"tool_call","result":{"output":{"error":{"code":"typed_error","message":"bounded"}},"status":"error","usage":null}}"#.as_slice(),
        );
    }

    #[test]
    fn spawn_not_started_is_projected_as_zero_io_known_not_sent() {
        let result = execute_fixture_with(|executor| {
            executor.inject_spawn_not_started_for_conformance();
        });
        let facts = evidence_facts(&result);
        assert_eq!(facts.outcome, v25_core::types::ExternalOutcome::KnownNotSent);
        assert_eq!(facts.observation, "spawn_not_started");
        assert_eq!(facts.external_io_count, 0);
        assert!(facts.response_digest.is_none());
        assert!(!facts.manual_debt);
    }
}
