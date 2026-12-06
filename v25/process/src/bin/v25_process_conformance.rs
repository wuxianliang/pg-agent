use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::process::ExitCode;
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use v25_core::conformance::{
    VectorDefinition, integer, load_vector_file, object, parse_artifact, read_artifact, string,
    validate_coverage, validate_manifest, validate_receipt, write_canonical_artifact,
};
use v25_core::digest::{input_bytes_sha256_hex, sha256_hex};
use v25_core::ports::Executor;
use v25_core::strict_json::{JsonObject, JsonValue};
use v25_core::types::{
    ArtifactMode, ArtifactRef, BoundaryReceipt, ExecutionRecord, ExternalOutcome, RetryPolicy,
};
use v25_process::classify::CleanupObservation;
use v25_process::descriptor::ProcessDescriptorV1;
use v25_process::fixture::{
    input_case, input_case_with_params, integer as fixture_integer, materialize_fixture,
    record_and_boundary,
};
use v25_process::frame::{InvokeRequest, InvokeResponse, decode_invoke_request};
use v25_process::profile::{ProcessExecutionReport, ProcessInvokeExecutor};

const DESIGN_PATH: &str = "docs/designs/v25-external-execution-core-design-2026-12-06.md";
const REQUIRED_INJECTION_POINTS: &[&str] = &[
    "descriptor.load",
    "descriptor.validate",
    "artifact.resolve",
    "artifact.verify",
    "runtime.verify",
    "argv.build",
    "env.build",
    "frame.encode",
    "spawn.before",
    "spawn.exec_error_pipe",
    "stdin.write",
    "stdout.read",
    "stderr.read",
    "deadline.wait",
    "child.exit",
    "child.reap",
    "process_group.kill",
    "cleanup.verify",
    "response.decode",
    "response.classify",
];

#[derive(Debug)]
struct Args {
    manifest: String,
    vectors: String,
    receipt_out: String,
    coverage_out: String,
    fault_report_out: String,
}

fn parse_args() -> Result<Args, String> {
    let mut milestone = None;
    let mut manifest = None;
    let mut vectors = None;
    let mut receipt_out = None;
    let mut coverage_out = None;
    let mut fault_report_out = None;
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let value = args
            .next()
            .ok_or_else(|| format!("missing value for {arg}"))?;
        match arg.as_str() {
            "--milestone" => milestone = Some(value),
            "--manifest" => manifest = Some(value),
            "--vectors" => vectors = Some(value),
            "--receipt-out" => receipt_out = Some(value),
            "--coverage-out" => coverage_out = Some(value),
            "--fault-report-out" => fault_report_out = Some(value),
            _ => return Err(format!("unknown argument {arg}")),
        }
    }
    if milestone.as_deref() != Some("E2") {
        return Err("--milestone E2 is required".to_owned());
    }
    Ok(Args {
        manifest: manifest.ok_or("--manifest is required")?,
        vectors: vectors.ok_or("--vectors is required")?,
        receipt_out: receipt_out.ok_or("--receipt-out is required")?,
        coverage_out: coverage_out.ok_or("--coverage-out is required")?,
        fault_report_out: fault_report_out
            .unwrap_or_else(|| "v25/process/conformance/e2_fault_injection_report.json".to_owned()),
    })
}

#[derive(Clone, Debug)]
struct Observed {
    final_outcome: &'static str,
    terminal_state: &'static str,
    external_io_count: u32,
    retry_count: u32,
    evidence_refs: Vec<String>,
}

fn observed(
    outcome: ExternalOutcome,
    external_io_count: u32,
    evidence: &[&str],
) -> Result<Observed, String> {
    Ok(Observed {
        final_outcome: outcome.as_str(),
        terminal_state: if external_io_count == 0 {
            "PRE_SPAWN"
        } else {
            "EXECUTED"
        },
        external_io_count,
        retry_count: 0,
        evidence_refs: evidence.iter().map(|item| (*item).to_owned()).collect(),
    })
}

fn observed_static(
    final_outcome: &'static str,
    terminal_state: &'static str,
    external_io_count: u32,
    evidence: &[&str],
) -> Result<Observed, String> {
    Ok(Observed {
        final_outcome,
        terminal_state,
        external_io_count,
        retry_count: 0,
        evidence_refs: evidence.iter().map(|item| (*item).to_owned()).collect(),
    })
}

fn observed_value(observed: &Observed) -> JsonValue {
    object(vec![
        (
            "external_io_count",
            integer(u64::from(observed.external_io_count)),
        ),
        ("final_outcome", string(observed.final_outcome)),
        ("retry_count", integer(u64::from(observed.retry_count))),
        ("terminal_state", string(observed.terminal_state)),
    ])
}

struct ProfileRun {
    observation: v25_core::ports::ExecutionObservation,
    report: ProcessExecutionReport,
}

fn execute_with_record(
    mut executor: ProcessInvokeExecutor,
    record: &ExecutionRecord,
    boundary: &BoundaryReceipt,
) -> Result<ProfileRun, String> {
    let observation = executor
        .execute(Some(boundary), record)
        .map_err(|err| format!("executor rejected committed boundary: {err:?}"))?;
    let report = executor
        .last_report()
        .cloned()
        .ok_or_else(|| "executor did not retain a process report".to_owned())?;
    Ok(ProfileRun {
        observation,
        report,
    })
}

fn run_args(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    args: JsonObject,
) -> Result<ProfileRun, String> {
    let executor =
        ProcessInvokeExecutor::new(layout.descriptor.clone(), format!("v25:{id}:1"), args)
            .map_err(|err| format!("executor construction failed: {err}"))?;
    let (record, boundary) = record_and_boundary(layout, id, executor.request_wire());
    execute_with_record(executor, &record, &boundary)
}

fn run_case(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
) -> Result<ProfileRun, String> {
    run_args(layout, id, input_case(case))
}

fn run_case_params(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
    params: JsonObject,
) -> Result<ProfileRun, String> {
    run_args(layout, id, input_case_with_params(case, params))
}

fn ensure(condition: bool, message: impl Into<String>) -> Result<(), String> {
    if condition {
        Ok(())
    } else {
        Err(message.into())
    }
}

fn assert_common(
    run: &ProfileRun,
    outcome: ExternalOutcome,
    external_io_count: u32,
) -> Result<(), String> {
    ensure(
        run.observation.outcome == outcome,
        format!(
            "outcome mismatch actual={} expected={}",
            run.observation.outcome.as_str(),
            outcome.as_str()
        ),
    )?;
    ensure(
        run.observation.external_io_count == external_io_count,
        "external_io_count mismatch",
    )?;
    ensure(run.observation.retry_count == 0, "retry_count nonzero")?;
    Ok(())
}

fn assert_uncertain(
    layout: &v25_process::fixture::FixtureLayout,
    vector_id: &str,
    case: &str,
) -> Result<(), String> {
    let run = run_case(layout, &format!("{vector_id}-{case}"), case)?;
    assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
    Ok(())
}

fn assert_not_sent_run(run: &ProfileRun, context: &str) -> Result<(), String> {
    assert_common(run, ExternalOutcome::KnownNotSent, 0)?;
    ensure(
        run.observation.response_digest.is_none(),
        format!("{context} produced response digest"),
    )
}

fn stderr_params(bytes: u64) -> JsonObject {
    JsonObject::from([("stderr_bytes".to_owned(), fixture_integer(bytes))])
}

fn execute_custom_record(
    _layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    descriptor: ProcessDescriptorV1,
    artifact_ref: ArtifactRef,
) -> Result<ProfileRun, String> {
    let executor =
        ProcessInvokeExecutor::new(descriptor, format!("v25:{id}:1"), input_case("success"))
            .map_err(|err| format!("executor construction failed: {err}"))?;
    let record = ExecutionRecord::new(
        id,
        1,
        format!("idem-{id}"),
        "fence-e2",
        "owner-e2",
        artifact_ref,
        input_bytes_sha256_hex(executor.request_wire()),
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    )
    .map_err(|err| format!("record invalid: {err}"))?;
    let boundary = BoundaryReceipt {
        boundary_id: format!("boundary-{id}"),
        execution_id: id.to_owned(),
        attempt: 1,
        ticket_digest: record.ticket_digest_hex(),
        fence: "fence-e2".to_owned(),
        committed_at_ms: 1,
    };
    execute_with_record(executor, &record, &boundary)
}

fn tampered_descriptor(
    layout: &v25_process::fixture::FixtureLayout,
    mutation: &str,
) -> Result<ProcessDescriptorV1, String> {
    let descriptor = &layout.descriptor;
    let mut argv0 = descriptor.argv0().to_owned();
    let mut artifact_path = descriptor.artifact_path().to_owned();
    let mut cwd = descriptor.cwd().to_owned();
    let mut env = descriptor.env().clone();
    match mutation {
        "argv0" => argv0 = "/bin/sh".to_owned(),
        "artifact_path" => artifact_path = "/tmp/v25-not-approved-artifact".to_owned(),
        "cwd" => cwd = "/tmp".to_owned(),
        "env" => {
            env.insert("SAFE_EXTRA".to_owned(), "tampered".to_owned());
        }
        _ => return Err(format!("unknown mutation {mutation}")),
    }
    ProcessDescriptorV1::new(
        descriptor.artifact_mode(),
        descriptor.approval_id(),
        descriptor.tool(),
        argv0,
        artifact_path,
        cwd,
        env,
        descriptor.limits(),
        descriptor.args_schema().clone(),
    )
    .map_err(|err| format!("tampered descriptor unexpectedly invalid: {err}"))
}

fn run_vector(vector: &VectorDefinition) -> Result<Observed, String> {
    let id = vector.vector_id.as_str();
    let layout = materialize_fixture()?;
    match id {
        "E2-WIRE-001" => {
            let run = run_case(&layout, id, "success")?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                run.observation.response_digest.is_some(),
                "success response digest missing",
            )?;
            ensure(
                run.report.cleanup == Some(CleanupObservation::VerifiedClean),
                "success cleanup not verified",
            )?;
            observed(
                run.observation.outcome,
                run.observation.external_io_count,
                &["process:success-frame"],
            )
        }
        "E2-WIRE-002" => {
            let run = run_case(&layout, id, "typed_error")?;
            assert_common(&run, ExternalOutcome::RespondedError, 1)?;
            observed(
                run.observation.outcome,
                run.observation.external_io_count,
                &["process:typed-error-frame"],
            )
        }
        "E2-WIRE-003" => {
            let run = run_case(&layout, id, "success")?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            match run.report.response {
                Some(InvokeResponse::Success { wall_ms: None, .. }) => {}
                _ => return Err("meta omission was not preserved as absent".to_owned()),
            }
            observed(run.observation.outcome, 1, &["process:meta-absent"])
        }
        "E2-WIRE-004" => {
            let params = JsonObject::from([("wall_ms".to_owned(), fixture_integer(7))]);
            let run = run_case_params(&layout, id, "meta_wall", params)?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            match run.report.response {
                Some(InvokeResponse::Success {
                    wall_ms: Some(7), ..
                }) => {}
                _ => return Err("wall_ms was not decoded as safe integer".to_owned()),
            }
            observed(run.observation.outcome, 1, &["process:meta-wall-ms"])
        }
        "E2-WIRE-005" => {
            for case in [
                "meta_unknown",
                "meta_nonobject",
                "meta_negative",
                "meta_float",
            ] {
                assert_uncertain(&layout, id, case)?;
            }
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:meta-negative-suite"],
            )
        }
        "E2-WIRE-006" => {
            for case in ["eof", "half_frame", "omit_lf", "extra_frame", "extra_blank"] {
                assert_uncertain(&layout, id, case)?;
            }
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:frame-shape-negatives"],
            )
        }
        "E2-WIRE-007" => {
            for case in [
                "bad_utf8",
                "bom",
                "malformed_json",
                "non_object",
                "wrong_v",
                "ok_nonbool",
                "top_mismatch",
            ] {
                assert_uncertain(&layout, id, case)?;
            }
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:malformed-frame-suite"],
            )
        }
        "E2-WIRE-008" => {
            for case in [
                "duplicate_key",
                "float",
                "unsafe_integer",
                "negative_zero",
                "nan",
                "infinity",
                "lone_surrogate",
            ] {
                assert_uncertain(&layout, id, case)?;
            }
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:strict-json-negatives"],
            )
        }
        "E2-WIRE-009" => {
            for case in [
                "exceed_depth",
                "exceed_object_keys",
                "exceed_total_keys",
                "exceed_stdout",
            ] {
                assert_uncertain(&layout, id, case)?;
            }
            let large = "x".repeat(1024 * 1024);
            let args = JsonObject::from([(
                "input".to_owned(),
                JsonValue::Object(JsonObject::from([(
                    "case".to_owned(),
                    JsonValue::String(large),
                )])),
            )]);
            ensure(
                ProcessInvokeExecutor::new(layout.descriptor.clone(), format!("v25:{id}:1"), args)
                    .is_err(),
                "oversize request was not rejected pre-spawn",
            )?;
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:strict-cap-suite"],
            )
        }
        "E2-WIRE-010" => {
            ensure(
                InvokeRequest::new(&layout.descriptor, "bad reservation", input_case("success"))
                    .is_err(),
                "invalid reservation accepted",
            )?;
            let mut extra_args = input_case("success");
            extra_args.insert("extra".to_owned(), JsonValue::Null);
            ensure(
                InvokeRequest::new(&layout.descriptor, "v25:x:1", extra_args).is_err(),
                "args extra key accepted",
            )?;
            ensure(
                ProcessDescriptorV1::new(
                    layout.descriptor.artifact_mode(),
                    layout.descriptor.approval_id(),
                    "agent.spawn",
                    layout.descriptor.argv0(),
                    layout.descriptor.artifact_path(),
                    layout.descriptor.cwd(),
                    layout.descriptor.env().clone(),
                    layout.descriptor.limits(),
                    layout.descriptor.args_schema().clone(),
                )
                .is_err(),
                "reserved tool accepted",
            )?;
            ensure(
                ProcessDescriptorV1::new(
                    layout.descriptor.artifact_mode(),
                    layout.descriptor.approval_id(),
                    "BadTool",
                    layout.descriptor.argv0(),
                    layout.descriptor.artifact_path(),
                    layout.descriptor.cwd(),
                    layout.descriptor.env().clone(),
                    layout.descriptor.limits(),
                    layout.descriptor.args_schema().clone(),
                )
                .is_err(),
                "tool regex violation accepted",
            )?;
            let valid_wire = InvokeRequest::new(
                &layout.descriptor,
                format!("v25:{id}:1"),
                input_case("success"),
            )
            .map_err(|err| format!("valid request construction failed: {err}"))?
            .encode()
            .map_err(|err| format!("valid request encode failed: {err}"))?;
            let wrong_tool_wire = valid_wire
                .iter()
                .map(|byte| *byte as char)
                .collect::<String>()
                .replace("fixture.invoke", "fixture_invoce");
            ensure(
                wrong_tool_wire.len() == valid_wire.len()
                    && decode_invoke_request(wrong_tool_wire.as_bytes(), &layout.descriptor)
                        .is_err(),
                "request tool mismatch accepted",
            )?;
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["process:profile-closure-invalid"],
            )
        }
        "E2-CLASS-001" => {
            let run = run_case_params(&layout, id, "success", stderr_params(128))?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                !run.report.classification.stderr_truncated,
                "small stderr incorrectly truncated",
            )?;
            observed(run.observation.outcome, 1, &["process:stderr-small"])
        }
        "E2-CLASS-002" => {
            let success = run_case_params(&layout, id, "success", stderr_params(20_000))?;
            assert_common(&success, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                success.report.classification.stderr_truncated,
                "success stderr truncation missing",
            )?;
            let error = run_case_params(&layout, id, "stderr_error", stderr_params(20_000))?;
            assert_common(&error, ExternalOutcome::RespondedError, 1)?;
            ensure(
                error.report.classification.stderr_truncated,
                "typed-error stderr truncation missing",
            )?;
            observed(
                success.observation.outcome,
                1,
                &["process:stderr-truncated"],
            )
        }
        "E2-CLASS-003" => {
            let run = run_case(&layout, id, "exceed_stdout")?;
            assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
            ensure(run.report.stdout_limit_exceeded, "stdout cap not observed")?;
            ensure(
                run.report.cleanup == Some(CleanupObservation::VerifiedClean),
                "stdout over-cap cleanup failed",
            )?;
            observed(run.observation.outcome, 1, &["process:stdout-over-cap"])
        }
        "E2-CLASS-004" => {
            for case in ["timeout", "signal", "exit_1", "exit_2"] {
                assert_uncertain(&layout, id, case)?;
            }
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:lifecycle-uncertain"],
            )
        }
        "E2-CLASS-005" => {
            fs::remove_dir_all(&layout.cwd).map_err(|err| format!("remove cwd: {err}"))?;
            let run = run_case(&layout, id, "success")?;
            assert_not_sent_run(&run, "spawn failure")?;
            ensure(
                run.report.detail.contains("spawn") || run.report.detail.contains("exec"),
                "spawn failure detail missing proof context",
            )?;
            observed(run.observation.outcome, 0, &["process:spawn-not-started"])
        }
        "E2-CLASS-006" => {
            fs::write(&layout.artifact_path, b"print('tampered')\n")
                .map_err(|err| format!("tamper artifact: {err}"))?;
            let run = run_case(&layout, id, "success")?;
            assert_not_sent_run(&run, "preflight failure")?;
            observed(
                run.observation.outcome,
                0,
                &["process:preflight-artifact-refusal"],
            )
        }
        "E2-CLASS-007" => {
            let mut executor = ProcessInvokeExecutor::new(
                layout.descriptor.clone(),
                format!("v25:{id}:1"),
                input_case("cleanup_fail"),
            )
            .map_err(|err| format!("executor construction failed: {err}"))?;
            executor.inject_cleanup_verify_failure_for_conformance();
            let (record, boundary) = record_and_boundary(&layout, id, executor.request_wire());
            let run = execute_with_record(executor, &record, &boundary)?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                run.report.classification.residual_debt || run.report.classification.manual_debt,
                "cleanup failure did not create debt",
            )?;
            ensure(
                run.observation.response_digest.is_some(),
                "complete response digest missing despite cleanup debt",
            )?;
            thread::sleep(Duration::from_millis(1200));
            observed(
                run.observation.outcome,
                1,
                &["process:responded-with-cleanup-debt"],
            )
        }
        "E2-CLASS-008" => {
            let run = run_case(&layout, id, "eof")?;
            assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                run.report.cleanup == Some(CleanupObservation::VerifiedClean),
                "clean process did not verify cleanup",
            )?;
            observed(
                run.observation.outcome,
                1,
                &["process:clean-missing-response"],
            )
        }
        "E2-CLASS-009" => {
            let run = run_case(&layout, id, "hold_pipe_open")?;
            assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                run.report.exit == Some(v25_process::classify::ExitObservation::Timeout),
                "pipe-holding descendant did not force timeout",
            )?;
            ensure(
                run.report.cleanup == Some(CleanupObservation::VerifiedClean),
                format!(
                    "process group cleanup not verified: {:?}",
                    run.report.cleanup
                ),
            )?;
            observed(run.observation.outcome, 1, &["process:pipe-eof-not-forged"])
        }
        "E2-CLASS-010" => {
            let run = run_case(&layout, id, "timeout")?;
            assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                run.observation.retry_count == 0 && run.observation.external_io_count == 1,
                "unknown caused retry or second external IO",
            )?;
            observed(run.observation.outcome, 1, &["process:unknown-zero-retry"])
        }
        "E2-ART-001" => {
            fs::write(&layout.artifact_path, b"# one bit changed\n")
                .map_err(|err| format!("tamper artifact: {err}"))?;
            let run = run_case(&layout, id, "success")?;
            assert_not_sent_run(&run, "artifact digest mismatch")?;
            observed(
                run.observation.outcome,
                0,
                &["artifact:byte-tamper-refused"],
            )
        }
        "E2-ART-002" => {
            let bad_ref = ArtifactRef::new(
                layout.artifact_ref.artifact_digest(),
                ArtifactMode::Script,
                "0".repeat(64),
                layout.artifact_ref.approval_id(),
                layout.artifact_ref.descriptor_digest(),
            )
            .map_err(|err| format!("bad runtime ref invalid: {err}"))?;
            let run = execute_custom_record(&layout, id, layout.descriptor.clone(), bad_ref)?;
            assert_not_sent_run(&run, "runtime digest mismatch")?;
            observed(
                run.observation.outcome,
                0,
                &["artifact:runtime-tamper-refused"],
            )
        }
        "E2-ART-003" => {
            for mutation in ["argv0", "artifact_path", "cwd", "env"] {
                let descriptor = tampered_descriptor(&layout, mutation)?;
                let run = execute_custom_record(
                    &layout,
                    &format!("{id}-{mutation}"),
                    descriptor,
                    layout.artifact_ref.clone(),
                )?;
                assert_not_sent_run(&run, mutation)?;
            }
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["artifact:descriptor-binding-tamper"],
            )
        }
        "E2-ART-004" => {
            let path = layout.artifact_path.clone();
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            let mut executor = ProcessInvokeExecutor::new(
                layout.descriptor.clone(),
                format!("v25:{id}:1"),
                input_case("success"),
            )
            .map_err(|err| format!("executor construction failed: {err}"))?;
            executor.set_fault_hook(Box::new(move |point| {
                if point == "artifact.verify" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                    let _ = fs::write(&path, b"this is not valid python after replacement\n");
                }
            }));
            let (record, boundary) = record_and_boundary(&layout, id, executor.request_wire());
            let run = execute_with_record(executor, &record, &boundary)?;
            assert_not_sent_run(&run, "replacement after verify")?;
            ensure(
                fired.load(Ordering::SeqCst),
                "replacement fault did not fire",
            )?;
            observed(
                run.observation.outcome,
                0,
                &["artifact:replacement-window-fail-closed"],
            )
        }
        "E2-ART-005" => {
            for bad_argv in ["python3", "relative/python3", "/tmp/../python3"] {
                ensure(
                    ProcessDescriptorV1::new(
                        layout.descriptor.artifact_mode(),
                        layout.descriptor.approval_id(),
                        layout.descriptor.tool(),
                        bad_argv,
                        layout.descriptor.artifact_path(),
                        layout.descriptor.cwd(),
                        layout.descriptor.env().clone(),
                        layout.descriptor.limits(),
                        layout.descriptor.args_schema().clone(),
                    )
                    .is_err(),
                    format!("bad argv accepted: {bad_argv}"),
                )?;
            }
            let mut env = layout.descriptor.env().clone();
            env.insert("BAD".to_owned(), "a\0b".to_owned());
            ensure(
                ProcessDescriptorV1::new(
                    layout.descriptor.artifact_mode(),
                    layout.descriptor.approval_id(),
                    layout.descriptor.tool(),
                    layout.descriptor.argv0(),
                    layout.descriptor.artifact_path(),
                    layout.descriptor.cwd(),
                    env,
                    layout.descriptor.limits(),
                    layout.descriptor.args_schema().clone(),
                )
                .is_err(),
                "NUL env value accepted",
            )?;
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["artifact:path-nul-invalid"],
            )
        }
        "E2-ART-006" => {
            for key in ["PGUSER", "DEEPSEEK_API_KEY", "AUTH_TOKEN", "MY_SECRET"] {
                let mut env = layout.descriptor.env().clone();
                env.insert(key.to_owned(), "redacted-test".to_owned());
                ensure(
                    ProcessDescriptorV1::new(
                        layout.descriptor.artifact_mode(),
                        layout.descriptor.approval_id(),
                        layout.descriptor.tool(),
                        layout.descriptor.argv0(),
                        layout.descriptor.artifact_path(),
                        layout.descriptor.cwd(),
                        env,
                        layout.descriptor.limits(),
                        layout.descriptor.args_schema().clone(),
                    )
                    .is_err(),
                    format!("forbidden env accepted: {key}"),
                )?;
            }
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["artifact:forbidden-env-invalid"],
            )
        }
        "E2-ART-007" => {
            let probe = layout.root().join("fd-probe");
            fs::write(&probe, b"probe").map_err(|err| format!("write probe: {err}"))?;
            let probe_cstring = std::ffi::CString::new(probe.to_string_lossy().as_bytes())
                .map_err(|_| "probe cstring".to_owned())?;
            let fd = unsafe { libc::open(probe_cstring.as_ptr(), libc::O_RDONLY) };
            ensure(fd >= 0, "cannot open probe fd")?;
            let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
            ensure(flags >= 0, "cannot read probe fd flags")?;
            ensure(
                unsafe { libc::fcntl(fd, libc::F_SETFD, flags & !libc::FD_CLOEXEC) } == 0,
                "cannot clear probe cloexec",
            )?;
            let mut env = layout.descriptor.env().clone();
            env.insert("PROBE_FD".to_owned(), fd.to_string());
            let descriptor = ProcessDescriptorV1::new(
                layout.descriptor.artifact_mode(),
                layout.descriptor.approval_id(),
                layout.descriptor.tool(),
                layout.descriptor.argv0(),
                layout.descriptor.artifact_path(),
                layout.descriptor.cwd(),
                env,
                layout.descriptor.limits(),
                layout.descriptor.args_schema().clone(),
            )
            .map_err(|err| format!("fd probe descriptor invalid: {err}"))?;
            let artifact_ref = ArtifactRef::new(
                layout.artifact_ref.artifact_digest(),
                ArtifactMode::Script,
                layout.artifact_ref.runtime_digest(),
                layout.artifact_ref.approval_id(),
                descriptor.descriptor_digest(),
            )
            .map_err(|err| format!("fd probe artifact ref invalid: {err}"))?;
            let executor = ProcessInvokeExecutor::new(
                descriptor,
                format!("v25:{id}:1"),
                input_case("probe_fd"),
            )
            .map_err(|err| format!("fd probe executor invalid: {err}"))?;
            let record = ExecutionRecord::new(
                id,
                1,
                format!("idem-{id}"),
                "fence-e2",
                "owner-e2",
                artifact_ref,
                input_bytes_sha256_hex(executor.request_wire()),
                JsonValue::Object(JsonObject::new()),
                JsonValue::Object(JsonObject::new()),
                RetryPolicy::v1(),
            )
            .map_err(|err| format!("fd probe record invalid: {err}"))?;
            let boundary = BoundaryReceipt {
                boundary_id: format!("boundary-{id}"),
                execution_id: id.to_owned(),
                attempt: 1,
                ticket_digest: record.ticket_digest_hex(),
                fence: "fence-e2".to_owned(),
                committed_at_ms: 1,
            };
            let run = execute_with_record(executor, &record, &boundary);
            unsafe { libc::close(fd) };
            let run = run?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            let clean = match run.report.response {
                Some(InvokeResponse::Success {
                    value: JsonValue::Object(value),
                    ..
                }) => value.get("inherited_probe_fd") == Some(&JsonValue::Bool(false)),
                _ => false,
            };
            ensure(clean, "extra non-CLOEXEC fd survived exec")?;
            observed(run.observation.outcome, 1, &["artifact:extra-fd-closed"])
        }
        "E2-ART-008" => {
            let descriptor = ProcessDescriptorV1::new(
                ArtifactMode::Executable,
                layout.descriptor.approval_id(),
                layout.descriptor.tool(),
                layout.descriptor.argv0(),
                layout.descriptor.artifact_path(),
                layout.descriptor.cwd(),
                layout.descriptor.env().clone(),
                layout.descriptor.limits(),
                layout.descriptor.args_schema().clone(),
            )
            .map_err(|err| format!("executable descriptor invalid: {err}"))?;
            let artifact_ref = ArtifactRef::new(
                layout.artifact_ref.artifact_digest(),
                ArtifactMode::Executable,
                "0".repeat(64),
                layout.artifact_ref.approval_id(),
                descriptor.descriptor_digest(),
            )
            .map_err(|err| format!("executable artifact ref invalid: {err}"))?;
            let run = execute_custom_record(&layout, id, descriptor, artifact_ref)?;
            assert_not_sent_run(&run, "executable unsupported")?;
            ensure(
                run.report.detail.contains("executable mode unsupported"),
                "executable mode did not fail closed with explicit unsupported detail",
            )?;
            observed(
                run.observation.outcome,
                0,
                &["artifact:executable-fail-closed"],
            )
        }
        "E2-ART-009" => {
            let descriptor = &layout.descriptor;
            let canonical = descriptor.canonical_bytes();
            let reparsed = ProcessDescriptorV1::from_json_bytes(&canonical)
                .map_err(|err| format!("canonical descriptor did not reparse: {err}"))?;
            ensure(
                reparsed.descriptor_digest() == descriptor.descriptor_digest(),
                "canonical reparse digest unstable",
            )?;
            let descriptor_value = reparsed.canonical_value();
            let mut missing_profile = descriptor_value.clone();
            if let JsonValue::Object(object) = &mut missing_profile {
                object.remove("profile");
            }
            ensure(
                ProcessDescriptorV1::from_json_value(&missing_profile).is_err(),
                "missing profile accepted",
            )?;
            let mut wrong_profile = descriptor_value.clone();
            if let JsonValue::Object(object) = &mut wrong_profile {
                object.insert("profile".to_owned(), string("wrong"));
            }
            ensure(
                ProcessDescriptorV1::from_json_value(&wrong_profile).is_err(),
                "wrong profile accepted",
            )?;
            let mut extra_key = descriptor_value.clone();
            if let JsonValue::Object(object) = &mut extra_key {
                object.insert("extra".to_owned(), JsonValue::Null);
            }
            ensure(
                ProcessDescriptorV1::from_json_value(&extra_key).is_err(),
                "extra descriptor key accepted",
            )?;
            let mut timeout_changed = reparsed.canonical_value();
            if let JsonValue::Object(object) = &mut timeout_changed {
                let limits = object
                    .get_mut("limits")
                    .and_then(|value| match value {
                        JsonValue::Object(limits) => Some(limits),
                        _ => None,
                    })
                    .ok_or("limits missing")?;
                limits.insert("timeout_ms".to_owned(), integer(351));
            }
            let changed_descriptor = ProcessDescriptorV1::from_json_value(&timeout_changed)
                .map_err(|err| format!("timeout mutation unexpectedly invalid: {err}"))?;
            ensure(
                changed_descriptor.descriptor_digest() != descriptor.descriptor_digest(),
                "1ms timeout mutation did not change digest",
            )?;
            let mut env_changed = reparsed.canonical_value();
            if let JsonValue::Object(object) = &mut env_changed
                && let Some(JsonValue::Object(env)) = object.get_mut("env")
            {
                env.insert("LANG".to_owned(), string("C.UTF-8"));
            }
            let env_descriptor = ProcessDescriptorV1::from_json_value(&env_changed)
                .map_err(|err| format!("env mutation unexpectedly invalid: {err}"))?;
            ensure(
                env_descriptor.descriptor_digest() != descriptor.descriptor_digest(),
                "env mutation did not change digest",
            )?;
            let mut args_changed = reparsed.canonical_value();
            if let JsonValue::Object(object) = &mut args_changed
                && let Some(JsonValue::Object(args_schema)) = object.get_mut("args_schema")
                && let Some(JsonValue::Object(properties)) = args_schema.get_mut("properties")
            {
                properties.insert("extra".to_owned(), string("string"));
            }
            let args_descriptor = ProcessDescriptorV1::from_json_value(&args_changed)
                .map_err(|err| format!("args schema mutation unexpectedly invalid: {err}"))?;
            ensure(
                args_descriptor.descriptor_digest() != descriptor.descriptor_digest(),
                "args_schema mutation did not change digest",
            )?;
            let unsafe_integer = br#"{"timeout_ms":9007199254740992}"#;
            ensure(
                ProcessDescriptorV1::from_json_bytes(unsafe_integer).is_err(),
                "unsafe integer accepted",
            )?;
            let lone_surrogate = br#"{"profile":"\ud800"}"#;
            ensure(
                ProcessDescriptorV1::from_json_bytes(lone_surrogate).is_err(),
                "lone surrogate accepted",
            )?;
            let duplicate =
                br#"{"profile":"v25-process-invoke-v1","profile":"v25-process-invoke-v1"}"#;
            ensure(
                ProcessDescriptorV1::from_json_bytes(duplicate).is_err(),
                "duplicate descriptor key accepted",
            )?;
            let float_json = canonical
                .iter()
                .map(|byte| *byte as char)
                .collect::<String>()
                .replace("\"timeout_ms\":350", "\"timeout_ms\":350.0");
            ensure(
                ProcessDescriptorV1::from_json_bytes(float_json.as_bytes()).is_err(),
                "float timeout accepted",
            )?;
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["artifact:descriptor-canonical-negatives"],
            )
        }
        other => Err(format!("no runner implementation for vector {other}")),
    }
}

fn utc_now() -> (String, String) {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs() as i64;
    let days = secs.div_euclid(86_400);
    let sod = secs.rem_euclid(86_400);
    let hour = sod / 3600;
    let minute = (sod % 3600) / 60;
    let second = sod % 60;
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let mut year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = mp + if mp < 10 { 3 } else { -9 };
    if month <= 2 {
        year += 1;
    }
    (
        format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z"),
        format!("{year:04}{month:02}{day:02}T{hour:02}{minute:02}{second:02}Z"),
    )
}

fn json_strings(values: &[String]) -> JsonValue {
    JsonValue::Array(values.iter().map(|value| string(value)).collect())
}

fn build_e2_manifest(
    design_bytes: &[u8],
    vector_path: &str,
    vector_bytes: &[u8],
    vectors: &[VectorDefinition],
) -> JsonValue {
    let mut requirements = BTreeSet::new();
    for vector in vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    object(vec![
        (
            "coverage_requirements",
            JsonValue::Array(requirements.iter().map(|item| string(item)).collect()),
        ),
        (
            "design",
            object(vec![
                ("path", string(DESIGN_PATH)),
                ("sha256", string(&sha256_hex(design_bytes))),
            ]),
        ),
        ("milestone", string("E2")),
        (
            "schema_version",
            string(v25_core::conformance::MANIFEST_SCHEMA_VERSION),
        ),
        (
            "vector_file",
            object(vec![
                ("path", string(vector_path)),
                ("sha256", string(&sha256_hex(vector_bytes))),
            ]),
        ),
        (
            "vectors",
            JsonValue::Array(
                vectors
                    .iter()
                    .map(|vector| vector.manifest_entry.clone())
                    .collect(),
            ),
        ),
    ])
}

fn fault_report(vectors: &[VectorDefinition]) -> Result<(JsonValue, bool), String> {
    let mut by_point: BTreeMap<String, Vec<String>> = REQUIRED_INJECTION_POINTS
        .iter()
        .map(|point| ((*point).to_owned(), Vec::new()))
        .collect();
    for vector in vectors {
        for fault in &vector.faults {
            let JsonValue::Object(fault_object) = fault else {
                return Err("fault is not object".to_owned());
            };
            let Some(JsonValue::String(point)) = fault_object.get("at") else {
                return Err("fault missing at".to_owned());
            };
            let Some(list) = by_point.get_mut(point) else {
                return Err(format!("unknown injection point {point}"));
            };
            if !list.contains(&vector.vector_id) {
                list.push(vector.vector_id.clone());
            }
        }
    }
    let mut complete = true;
    let rows = by_point
        .into_iter()
        .map(|(point, vector_ids)| {
            if vector_ids.is_empty() {
                complete = false;
            }
            object(vec![
                ("injection_point", string(&point)),
                (
                    "status",
                    string(if vector_ids.is_empty() {
                        "unused"
                    } else {
                        "covered"
                    }),
                ),
                ("vector_ids", json_strings(&vector_ids)),
            ])
        })
        .collect();
    Ok((
        object(vec![
            ("milestone", string("E2")),
            ("rows", JsonValue::Array(rows)),
            ("schema_version", string("v25-process-fault-report-v1")),
            (
                "verdict",
                string(if complete { "complete" } else { "incomplete" }),
            ),
        ]),
        complete,
    ))
}

fn run() -> Result<bool, String> {
    let args = parse_args()?;
    let vector_bytes = read_artifact(&args.vectors).map_err(|err| err.to_string())?;
    let vectors = load_vector_file(&vector_bytes).map_err(|err| err.to_string())?;
    let design_bytes = read_artifact(DESIGN_PATH).map_err(|err| err.to_string())?;
    let manifest = build_e2_manifest(&design_bytes, &args.vectors, &vector_bytes, &vectors);
    write_canonical_artifact(&args.manifest, &manifest).map_err(|err| err.to_string())?;
    let manifest_bytes = read_artifact(&args.manifest).map_err(|err| err.to_string())?;
    let parsed_manifest =
        parse_artifact(&manifest_bytes, "manifest").map_err(|err| err.to_string())?;
    validate_manifest(&parsed_manifest, &design_bytes, &vector_bytes, &vectors)
        .map_err(|err| err.to_string())?;

    let (started_at, compact) = utc_now();
    let run_id = format!("E2-{compact}-local");
    let mut results = Vec::new();
    let mut pass = 0u64;
    let mut fail = 0u64;
    for vector in &vectors {
        let start = Instant::now();
        let outcome = run_vector(vector);
        let elapsed = start.elapsed().as_millis() as u64;
        let (status, error_text, external_io_count, retry_count, evidence_refs) = match outcome {
            Ok(observed) => {
                let expected = JsonValue::Object(vector.expected.clone());
                if observed_value(&observed) == expected {
                    pass += 1;
                    (
                        "pass",
                        JsonValue::Null,
                        observed.external_io_count,
                        observed.retry_count,
                        observed.evidence_refs,
                    )
                } else {
                    fail += 1;
                    (
                        "fail",
                        string("expected_mismatch"),
                        observed.external_io_count,
                        observed.retry_count,
                        observed.evidence_refs,
                    )
                }
            }
            Err(err) => {
                fail += 1;
                (
                    "fail",
                    string(
                        &format!("infrastructure_or_assertion:{}", err.replace('\n', " "))
                            .chars()
                            .take(240)
                            .collect::<String>(),
                    ),
                    0,
                    0,
                    Vec::new(),
                )
            }
        };
        results.push(object(vec![
            ("elapsed_ms", integer(elapsed)),
            ("error", error_text),
            ("evidence_refs", json_strings(&evidence_refs)),
            ("external_io_count", integer(u64::from(external_io_count))),
            ("retry_count", integer(u64::from(retry_count))),
            ("status", string(status)),
            ("vector_id", string(&vector.vector_id)),
        ]));
    }

    let total = vectors.len() as u64;
    let verdict = if fail == 0 { "pass_green" } else { "fail" };
    let (finished_at, _) = utc_now();
    let command = JsonValue::Array(std::env::args().map(|arg| string(&arg)).collect::<Vec<_>>());
    let receipt = object(vec![
        ("command", command),
        (
            "counts",
            object(vec![
                ("fail", integer(fail)),
                ("missing", integer(0)),
                ("not_applicable", integer(0)),
                ("pass", integer(pass)),
                ("total", integer(total)),
            ]),
        ),
        (
            "environment",
            object(vec![
                ("arch", string(std::env::consts::ARCH)),
                ("cargo", string("cargo 1.96.0")),
                ("os", string(std::env::consts::OS)),
                ("python", string("python3 absolute-fixture")),
                ("rustc", string("rustc 1.96.0")),
            ]),
        ),
        ("finished_at", string(&finished_at)),
        (
            "manifest",
            object(vec![
                ("path", string(&args.manifest)),
                ("sha256", string(&sha256_hex(&manifest_bytes))),
            ]),
        ),
        ("milestone", string("E2")),
        (
            "redaction",
            object(vec![
                ("provider_content", string("excluded")),
                ("raw_prompt", string("excluded")),
                ("secrets", string("excluded")),
            ]),
        ),
        ("results", JsonValue::Array(results.clone())),
        ("run_id", string(&run_id)),
        (
            "schema_version",
            string(v25_core::conformance::RECEIPT_SCHEMA_VERSION),
        ),
        ("started_at", string(&started_at)),
        (
            "vector_file",
            object(vec![
                ("path", string(&args.vectors)),
                ("sha256", string(&sha256_hex(&vector_bytes))),
            ]),
        ),
        ("verdict", string(verdict)),
    ]);
    write_canonical_artifact(&args.receipt_out, &receipt).map_err(|err| err.to_string())?;
    let receipt_bytes = read_artifact(&args.receipt_out).map_err(|err| err.to_string())?;
    validate_receipt(&receipt, &manifest_bytes, &vector_bytes).map_err(|err| err.to_string())?;

    let mut rows = Vec::new();
    let result_status_by_id = results
        .iter()
        .filter_map(|result| {
            let JsonValue::Object(object) = result else {
                return None;
            };
            match (object.get("vector_id"), object.get("status")) {
                (Some(JsonValue::String(id)), Some(JsonValue::String(status))) => {
                    Some((id.clone(), status.clone()))
                }
                _ => None,
            }
        })
        .collect::<BTreeMap<_, _>>();
    let mut requirements = BTreeSet::new();
    for vector in &vectors {
        for requirement in &vector.requirement_ids {
            requirements.insert(requirement.clone());
        }
    }
    let mut covered = 0u64;
    for requirement in requirements {
        let vector_ids = vectors
            .iter()
            .filter(|vector| {
                vector.requirement_ids.contains(&requirement)
                    && result_status_by_id
                        .get(&vector.vector_id)
                        .is_some_and(|status| status == "pass")
            })
            .map(|vector| vector.vector_id.clone())
            .collect::<Vec<_>>();
        let status = if vector_ids.is_empty() {
            "missing"
        } else {
            "covered"
        };
        if status == "covered" {
            covered += 1;
        }
        rows.push(object(vec![
            (
                "design_ref",
                string("docs/designs/v25-external-execution-core-design-2026-12-06.md#11"),
            ),
            ("evidence_refs", json_strings(&vector_ids)),
            (
                "notes",
                string("E2 process_fixture vectors; offline tempdir fixtures only."),
            ),
            ("requirement_id", string(&requirement)),
            ("status", string(status)),
            ("vector_ids", json_strings(&vector_ids)),
        ]));
    }
    let missing = rows.len() as u64 - covered;
    let (fault_report_value, fault_complete) = fault_report(&vectors)?;
    write_canonical_artifact(&args.fault_report_out, &fault_report_value)
        .map_err(|err| err.to_string())?;
    let coverage_verdict = if missing == 0 && fail == 0 && fault_complete {
        "complete"
    } else {
        "incomplete"
    };
    let coverage = object(vec![
        (
            "manifest",
            object(vec![
                ("path", string(&args.manifest)),
                ("sha256", string(&sha256_hex(&manifest_bytes))),
            ]),
        ),
        ("milestone", string("E2")),
        (
            "receipt",
            object(vec![
                ("path", string(&args.receipt_out)),
                ("sha256", string(&sha256_hex(&receipt_bytes))),
            ]),
        ),
        ("rows", JsonValue::Array(rows)),
        (
            "schema_version",
            string(v25_core::conformance::COVERAGE_SCHEMA_VERSION),
        ),
        (
            "totals",
            object(vec![
                ("covered", integer(covered)),
                ("missing", integer(missing)),
                ("not_applicable", integer(0)),
            ]),
        ),
        ("verdict", string(coverage_verdict)),
    ]);
    write_canonical_artifact(&args.coverage_out, &coverage).map_err(|err| err.to_string())?;
    validate_coverage(&coverage).map_err(|err| err.to_string())?;
    Ok(fail == 0 && coverage_verdict == "complete")
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => {
            println!("E2 conformance verdict=pass_green coverage=complete");
            ExitCode::SUCCESS
        }
        Ok(false) => {
            eprintln!("E2 conformance verdict=fail");
            ExitCode::from(1)
        }
        Err(err) => {
            eprintln!("E2 conformance infrastructure_error={err}");
            ExitCode::from(2)
        }
    }
}
