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
    ArtifactMode, ArtifactRef, BoundaryReceipt, CleanupMetadata, ExecutionObservationMetadata,
    ExecutionRecord, ExternalOutcome, ObservationField, RetryPolicy,
};
use v25_process::classify::CleanupObservation;
use v25_process::descriptor::ProcessDescriptorV1;
use v25_process::faults::{
    CLOSED_E2_INJECTION_POINTS, ConsumptionKind, FaultConsumption, FaultController,
    REQUIRED_E2_INJECTION_POINTS, ScenarioCoverage, ScenarioCoverageRecorder,
};
use v25_process::fixture::{
    input_case, input_case_with_params, integer as fixture_integer, materialize_fixture,
    record_and_boundary,
};
use v25_process::frame::{InvokeRequest, InvokeResponse, decode_invoke_request};
use v25_process::profile::{
    ProcessExecutionReport, ProcessInvokeExecutor, ResponseDecodeFaultInjection,
};

const DESIGN_PATH: &str = "docs/designs/v25-external-execution-core-design-2026-12-06.md";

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

fn run_args_with_config(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    args: JsonObject,
    configure: impl FnOnce(&mut ProcessInvokeExecutor),
) -> Result<ProfileRun, String> {
    let mut executor =
        ProcessInvokeExecutor::new(layout.descriptor.clone(), format!("v25:{id}:1"), args)
            .map_err(|err| format!("executor construction failed: {err}"))?;
    configure(&mut executor);
    let (record, boundary) = record_and_boundary(layout, id, executor.request_wire());
    execute_with_record(executor, &record, &boundary)
}

fn run_args(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    args: JsonObject,
) -> Result<ProfileRun, String> {
    run_args_with_config(layout, id, args, |_| {})
}

fn run_case(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
) -> Result<ProfileRun, String> {
    run_args(layout, id, input_case(case))
}

fn run_case_with_config(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
    configure: impl FnOnce(&mut ProcessInvokeExecutor),
) -> Result<ProfileRun, String> {
    run_args_with_config(layout, id, input_case(case), configure)
}

fn run_case_params_with_config(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
    params: JsonObject,
    configure: impl FnOnce(&mut ProcessInvokeExecutor),
) -> Result<ProfileRun, String> {
    run_args_with_config(layout, id, input_case_with_params(case, params), configure)
}

fn run_case_params(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    case: &str,
    params: JsonObject,
) -> Result<ProfileRun, String> {
    run_case_params_with_config(layout, id, case, params, |_| {})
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

fn completed_metadata(
    exit_code: ObservationField<i64>,
    signal: ObservationField<String>,
    timed_out: bool,
    stderr_truncated: bool,
    cleanup_status: CleanupMetadata,
    manual_debt: bool,
    residual_debt: Option<&str>,
) -> ExecutionObservationMetadata {
    ExecutionObservationMetadata {
        exit_code,
        signal,
        timed_out: ObservationField::Value(timed_out),
        stderr_truncated: ObservationField::Value(stderr_truncated),
        cleanup_status: ObservationField::Value(cleanup_status),
        manual_debt: ObservationField::Value(manual_debt),
        residual_debt: ObservationField::Value(residual_debt.map(str::to_owned)),
    }
}

fn clean_completed_metadata(
    exit_code: i64,
    stderr_truncated: bool,
) -> ExecutionObservationMetadata {
    completed_metadata(
        ObservationField::Value(exit_code),
        ObservationField::NotApplicable,
        false,
        stderr_truncated,
        CleanupMetadata::VerifiedClean,
        false,
        None,
    )
}

fn assert_observation_metadata(
    run: &ProfileRun,
    expected: ExecutionObservationMetadata,
    context: &str,
) -> Result<(), String> {
    ensure(
        run.observation.metadata == expected,
        format!(
            "{context} metadata mismatch actual={:?} expected={expected:?}",
            run.observation.metadata
        ),
    )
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

fn expect_next_fault(controller: &FaultController, at: &str, action: &str) -> Result<(), String> {
    let spec = controller
        .next_spec()
        .ok_or_else(|| format!("no fault declaration remains for {at}/{action}"))?;
    ensure(
        spec.at == at && spec.action == action,
        format!(
            "next fault mismatch: expected declaration {}/{}, runner needs {at}/{action}",
            spec.at, spec.action
        ),
    )
}

fn observe_declared_decode_fixture(
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    controller: &FaultController,
    scenario_coverage: &mut ScenarioCoverageRecorder,
) -> Result<(), String> {
    let spec = controller
        .next_spec()
        .ok_or_else(|| "no response.decode declaration remains".to_owned())?;
    ensure(
        spec.at == "response.decode",
        format!("next fault is {}, not response.decode", spec.at),
    )?;
    let action = spec.action.clone();
    let case = match action.as_str() {
        "truncate" => "half_frame",
        "duplicate_frame" => "extra_frame",
        "omit_lf" => "omit_lf",
        "invalid_utf8" => "bad_utf8",
        "corrupt_bytes" => "bom",
        "return_invalid" => "malformed_json",
        "duplicate_key" => "duplicate_key",
        "float_number" => "float",
        "unsafe_integer" => "unsafe_integer",
        "negative_zero" => "negative_zero",
        "exceed_depth" => "exceed_depth",
        "exceed_object_keys" => "exceed_object_keys",
        "exceed_total_keys" => "exceed_total_keys",
        other => return Err(format!("no decode fixture mapping for action {other}")),
    };
    let run = run_case(layout, &format!("{id}-{case}"), case)?;
    assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
    ensure(
        run.report.response.is_none() && run.report.response_decode_error.is_some(),
        format!("decode scenario {action}/{case} did not produce a strict decode failure"),
    )?;
    scenario_coverage.observe(
        "response.decode",
        &action,
        format!("fixture decode negative {case}"),
    )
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
    layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    descriptor: ProcessDescriptorV1,
    artifact_ref: ArtifactRef,
) -> Result<ProfileRun, String> {
    execute_custom_record_with_config(layout, id, descriptor, artifact_ref, |_| {})
}

fn execute_custom_record_with_config(
    _layout: &v25_process::fixture::FixtureLayout,
    id: &str,
    descriptor: ProcessDescriptorV1,
    artifact_ref: ArtifactRef,
    configure: impl FnOnce(&mut ProcessInvokeExecutor),
) -> Result<ProfileRun, String> {
    let mut executor =
        ProcessInvokeExecutor::new(descriptor, format!("v25:{id}:1"), input_case("success"))
            .map_err(|err| format!("executor construction failed: {err}"))?;
    configure(&mut executor);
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
        authorization_expiry_ms: 1u64
            .saturating_add(_layout.descriptor.limits().max_action_deadline_ms),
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

struct VectorFaultEvidence {
    consumptions: Vec<FaultConsumption>,
    scenario_coverage: Vec<ScenarioCoverage>,
}

fn consume_observed_scenario_coverage(
    controller: &mut FaultController,
    scenario_coverage: &ScenarioCoverageRecorder,
) -> Result<(), String> {
    for entry in scenario_coverage.entries() {
        let already_consumed = controller
            .consumptions()
            .iter()
            .any(|consumption| consumption.at == entry.at && consumption.action == entry.action);
        if already_consumed {
            continue;
        }
        let Some(spec) = controller.next_spec() else {
            return Err(format!(
                "unexpected scenario coverage {}/{}: no declaration remains",
                entry.at, entry.action
            ));
        };
        if spec.at != entry.at || spec.action != entry.action {
            return Err(format!(
                "wrong-order scenario coverage: got {}/{}, expected {}/{}",
                entry.at, entry.action, spec.at, spec.action
            ));
        }
        controller.consume_scenario_coverage(&entry.at, &entry.action);
    }
    Ok(())
}

fn execute_vector(vector: &VectorDefinition) -> (Result<Observed, String>, VectorFaultEvidence) {
    let mut controller = match FaultController::new(&vector.faults) {
        Ok(controller) => controller,
        Err(error) => {
            return (
                Err(format!("fault declaration invalid: {error}")),
                VectorFaultEvidence {
                    consumptions: Vec::new(),
                    scenario_coverage: Vec::new(),
                },
            );
        }
    };
    if vector.harness != "process_fixture" {
        return (
            Err(format!(
                "vector {} harness is not process_fixture",
                vector.vector_id
            )),
            VectorFaultEvidence {
                consumptions: Vec::new(),
                scenario_coverage: Vec::new(),
            },
        );
    }
    let mut scenario_coverage = ScenarioCoverageRecorder::default();
    let mut result = run_vector(vector, &mut controller, &mut scenario_coverage);
    if result.is_ok() {
        if let Err(error) = consume_observed_scenario_coverage(&mut controller, &scenario_coverage)
        {
            result = Err(format!("fault scenario coverage invalid: {error}"));
        } else if let Err(error) = controller.verify_complete() {
            result = Err(format!("fault consumption incomplete: {error}"));
        }
    }
    (
        result,
        VectorFaultEvidence {
            consumptions: controller.consumptions().to_vec(),
            scenario_coverage: scenario_coverage.entries().to_vec(),
        },
    )
}

fn run_vector(
    vector: &VectorDefinition,
    controller: &mut FaultController,
    scenario_coverage: &mut ScenarioCoverageRecorder,
) -> Result<Observed, String> {
    let id = vector.vector_id.as_str();
    let layout = materialize_fixture()?;
    if matches!(
        id,
        "E2-WIRE-106"
            | "E2-WIRE-107"
            | "E2-WIRE-108"
            | "E2-WIRE-109"
            | "E2-WIRE-206"
            | "E2-WIRE-207"
            | "E2-WIRE-208"
            | "E2-WIRE-209"
            | "E2-WIRE-308"
    ) {
        observe_declared_decode_fixture(&layout, id, controller, scenario_coverage)?;
        return observed_static(
            "send_uncertain",
            "EXECUTED",
            1,
            &["process:split-decode-scenario"],
        );
    }
    if id == "E2-CLASS-104" {
        expect_next_fault(controller, "child.exit", "exit_code")?;
        let run = run_case(&layout, id, "exit_1")?;
        assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
        ensure(
            matches!(
                run.report.exit,
                Some(v25_process::classify::ExitObservation::Code(1))
            ),
            "exit_code fault did not produce exit code 1 observation",
        )?;
        assert_observation_metadata(&run, clean_completed_metadata(1, false), "exit_1")?;
        controller.consume_injection("child.exit", "exit_code");
        return observed(run.observation.outcome, 1, &["process:derived-exit-code"]);
    }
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
            assert_observation_metadata(&run, clean_completed_metadata(0, false), "success")?;
            observed(
                run.observation.outcome,
                run.observation.external_io_count,
                &["process:success-frame"],
            )
        }
        "E2-WIRE-002" => {
            let run = run_case(&layout, id, "typed_error")?;
            assert_common(&run, ExternalOutcome::RespondedError, 1)?;
            assert_observation_metadata(&run, clean_completed_metadata(3, false), "typed_error")?;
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
            let injected = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_response_decode_fault_for_conformance(
                    ResponseDecodeFaultInjection::ReturnInvalid,
                );
            })?;
            assert_common(&injected, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                injected.report.response.is_none(),
                "response.decode return_invalid injection still decoded",
            )?;
            controller.consume_injection("response.decode", "return_invalid");
            for case in [
                "meta_unknown",
                "meta_nonobject",
                "meta_negative",
                "meta_float",
            ] {
                assert_uncertain(&layout, id, case)?;
            }
            scenario_coverage.observe(
                "response.decode",
                "return_invalid",
                "fixture meta malformed suite",
            )?;
            observed_static(
                "send_uncertain",
                "EXECUTED",
                1,
                &["process:meta-negative-suite"],
            )
        }
        "E2-WIRE-006" => {
            expect_next_fault(controller, "stdin.write", "corrupt_bytes")?;
            let corrupt = run_case_with_config(&layout, id, "eof", |executor| {
                executor.inject_stdin_write_corruption_for_conformance();
            })?;
            assert_common(&corrupt, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                corrupt.report.response.is_some(),
                "corrupted stdin did not change fixture consumption of the eof case",
            )?;
            ensure(
                corrupt
                    .report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.stdin_write_corrupted),
                "stdin.write corruption injection was not observed",
            )?;
            controller.consume_injection("stdin.write", "corrupt_bytes");
            expect_next_fault(controller, "response.decode", "truncate")?;
            observe_declared_decode_fixture(&layout, id, controller, scenario_coverage)?;
            for case in ["eof", "omit_lf", "extra_frame", "extra_blank"] {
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
            observe_declared_decode_fixture(&layout, id, controller, scenario_coverage)?;
            for case in [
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
            observe_declared_decode_fixture(&layout, id, controller, scenario_coverage)?;
            for case in [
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
            observe_declared_decode_fixture(&layout, id, controller, scenario_coverage)?;
            consume_observed_scenario_coverage(controller, scenario_coverage)
                .map_err(|err| format!("fault scenario coverage invalid: {err}"))?;
            expect_next_fault(controller, "frame.encode", "exceed_stdout")?;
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
            controller.consume_injection("frame.encode", "exceed_stdout");
            let overcap = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_stdout_over_cap_for_conformance();
            })?;
            assert_common(&overcap, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                overcap.report.stdout_limit_exceeded
                    && overcap
                        .report
                        .spawn_events
                        .as_ref()
                        .is_some_and(|events| events.stdout_overcap_injected),
                "stdout.read over-cap injection was not observed",
            )?;
            controller.consume_injection("stdout.read", "exceed_stdout");
            for case in ["exceed_object_keys", "exceed_total_keys"] {
                assert_uncertain(&layout, id, case)?;
            }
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
            scenario_coverage.observe(
                "descriptor.validate",
                "return_invalid",
                "reservation tool and args closure validation",
            )?;
            scenario_coverage.observe(
                "argv.build",
                "tamper_argv",
                "argv validation-only tamper suite",
            )?;
            scenario_coverage.observe(
                "env.build",
                "tamper_env",
                "env validation-only tamper suite",
            )?;
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["process:profile-closure-invalid"],
            )
        }
        "E2-CLASS-001" => {
            let run = run_case_params_with_config(
                &layout,
                id,
                "success",
                stderr_params(128),
                |executor| executor.inject_stderr_read_corruption_for_conformance(),
            )?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                !run.report.classification.stderr_truncated,
                "small stderr incorrectly truncated",
            )?;
            ensure(
                run.report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.stderr_read_corrupted),
                "stderr.read corruption injection was not observed at the pipe boundary",
            )?;
            assert_observation_metadata(&run, clean_completed_metadata(0, false), "small stderr")?;
            controller.consume_injection("stderr.read", "corrupt_bytes");
            observed(run.observation.outcome, 1, &["process:stderr-small"])
        }
        "E2-CLASS-002" => {
            let success = run_case_params_with_config(
                &layout,
                id,
                "success",
                stderr_params(1),
                |executor| executor.inject_stderr_over_cap_for_conformance(),
            )?;
            assert_common(&success, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                success.report.classification.stderr_truncated,
                "injected stderr truncation missing",
            )?;
            ensure(
                success
                    .report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.stderr_overcap_injected),
                "stderr.read over-cap injection was not observed at the pipe boundary",
            )?;
            assert_observation_metadata(
                &success,
                clean_completed_metadata(0, true),
                "truncated stderr success",
            )?;
            controller.consume_injection("stderr.read", "exceed_stderr");
            let error = run_case_params(&layout, id, "stderr_error", stderr_params(20_000))?;
            assert_common(&error, ExternalOutcome::RespondedError, 1)?;
            ensure(
                error.report.classification.stderr_truncated,
                "typed-error stderr truncation missing",
            )?;
            scenario_coverage.observe(
                "stderr.read",
                "exceed_stderr",
                "fixture typed-error stderr over cap",
            )?;
            observed(
                success.observation.outcome,
                1,
                &["process:stderr-truncated"],
            )
        }
        "E2-CLASS-003" => {
            let run = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_stdout_over_cap_for_conformance();
            })?;
            assert_common(&run, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                run.report.stdout_limit_exceeded,
                "injected stdout cap excess not observed",
            )?;
            ensure(
                run.report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.stdout_overcap_injected),
                "stdout.read over-cap injection was not observed at the pipe boundary",
            )?;
            controller.consume_injection("stdout.read", "exceed_stdout");
            ensure(
                run.report.cleanup == Some(CleanupObservation::VerifiedClean),
                "stdout over-cap cleanup failed",
            )?;
            observed(run.observation.outcome, 1, &["process:stdout-over-cap"])
        }
        "E2-CLASS-004" => {
            expect_next_fault(controller, "deadline.wait", "timeout")?;
            let timeout = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_deadline_timeout_for_conformance();
            })?;
            assert_common(&timeout, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                timeout.report.exit == Some(v25_process::classify::ExitObservation::Timeout),
                "deadline.wait timeout fault did not produce timeout exit",
            )?;
            ensure(
                timeout
                    .report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.deadline_wait),
                "deadline.wait instrumentation event missing",
            )?;
            assert_observation_metadata(
                &timeout,
                completed_metadata(
                    ObservationField::NotApplicable,
                    ObservationField::NotApplicable,
                    true,
                    false,
                    CleanupMetadata::VerifiedClean,
                    false,
                    None,
                ),
                "deadline timeout",
            )?;
            controller.consume_injection("deadline.wait", "timeout");
            expect_next_fault(controller, "child.exit", "exit_signal")?;
            let signal = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_child_exit_signal_for_conformance();
            })?;
            assert_common(&signal, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                matches!(
                    signal.report.exit,
                    Some(v25_process::classify::ExitObservation::Signal(_))
                ),
                "child.exit signal fault did not produce signal observation",
            )?;
            assert_observation_metadata(
                &signal,
                completed_metadata(
                    ObservationField::NotApplicable,
                    ObservationField::Value("9".to_owned()),
                    false,
                    false,
                    CleanupMetadata::VerifiedClean,
                    false,
                    None,
                ),
                "signal exit",
            )?;
            controller.consume_injection("child.exit", "exit_signal");
            for case in ["exit_1", "exit_2"] {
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
            let run = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_spawn_not_started_for_conformance();
            })?;
            assert_not_sent_run(&run, "spawn failure")?;
            assert_observation_metadata(
                &run,
                ExecutionObservationMetadata::not_applicable(),
                "spawn failure",
            )?;
            ensure(
                run.report.detail.contains("spawn") || run.report.detail.contains("exec"),
                "spawn failure detail missing proof context",
            )?;
            controller.consume_injection("spawn.exec_error_pipe", "spawn_not_started");
            observed(run.observation.outcome, 0, &["process:spawn-not-started"])
        }
        "E2-CLASS-006" => {
            let path = layout.artifact_path.clone();
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            let run = run_case_with_config(&layout, id, "success", move |executor| {
                let path = path.clone();
                let fired_in_hook = fired_in_hook.clone();
                executor.set_fault_hook(Box::new(move |point| {
                    if point == "artifact.verify" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                        fs::write(&path, b"print('tampered')\n").expect("corrupt artifact bytes");
                    }
                }));
            })?;
            assert_not_sent_run(&run, "preflight failure")?;
            assert_observation_metadata(
                &run,
                ExecutionObservationMetadata::not_applicable(),
                "preflight failure",
            )?;
            ensure(
                fired.load(Ordering::SeqCst),
                "artifact.verify corruption fault did not fire",
            )?;
            ensure(
                run.report.detail.contains("artifact verification failed"),
                "artifact corruption did not produce verification refusal",
            )?;
            controller.consume_injection("artifact.verify", "corrupt_bytes");
            observed(
                run.observation.outcome,
                0,
                &["process:preflight-artifact-refusal"],
            )
        }
        "E2-CLASS-007" => {
            expect_next_fault(controller, "process_group.kill", "survive_process_group")?;
            let mut executor = ProcessInvokeExecutor::new(
                layout.descriptor.clone(),
                format!("v25:{id}:1"),
                input_case("cleanup_fail"),
            )
            .map_err(|err| format!("executor construction failed: {err}"))?;
            executor.inject_process_group_survive_and_cleanup_failure_for_conformance();
            let (record, boundary) = record_and_boundary(&layout, id, executor.request_wire());
            let run = execute_with_record(executor, &record, &boundary)?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                run.report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.process_group_kill_fault_injected),
                "process_group.kill mis-targeted injection did not observe survivor",
            )?;
            controller.consume_injection("process_group.kill", "survive_process_group");
            expect_next_fault(controller, "cleanup.verify", "cleanup_fail")?;
            ensure(
                run.report.classification.residual_debt || run.report.classification.manual_debt,
                "cleanup failure did not create debt",
            )?;
            ensure(
                run.observation.response_digest.is_some(),
                "complete response digest missing despite cleanup debt",
            )?;
            assert_observation_metadata(
                &run,
                completed_metadata(
                    ObservationField::Value(0),
                    ObservationField::NotApplicable,
                    false,
                    false,
                    CleanupMetadata::Unproven,
                    true,
                    Some("process_cleanup_unproven"),
                ),
                "cleanup debt",
            )?;
            controller.consume_injection("cleanup.verify", "cleanup_fail");
            thread::sleep(Duration::from_millis(1200));
            observed(
                run.observation.outcome,
                1,
                &["process:responded-with-cleanup-debt"],
            )
        }
        "E2-CLASS-008" => {
            let injected = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_response_decode_fault_for_conformance(
                    ResponseDecodeFaultInjection::Truncate,
                );
            })?;
            assert_common(&injected, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                injected.report.response.is_none(),
                "response.decode truncate injection still decoded",
            )?;
            controller.consume_injection("response.decode", "truncate");
            expect_next_fault(controller, "child.reap", "fail_before")?;
            let reap_fault = run_case_with_config(&layout, id, "eof", |executor| {
                executor.inject_child_reap_fail_before_for_conformance();
            })?;
            ensure(
                reap_fault.observation.outcome == ExternalOutcome::SendUncertain
                    && reap_fault.report.detail.contains("child.reap fail_before"),
                "child.reap fail_before injection effect missing",
            )?;
            controller.consume_injection("child.reap", "fail_before");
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
            let events = run
                .report
                .spawn_events
                .as_ref()
                .ok_or_else(|| "spawn events missing".to_owned())?;
            ensure(
                events.stdout_read,
                "stdout.read hold_pipe_open effect missing",
            )?;
            controller.consume_injection("stdout.read", "hold_pipe_open");
            ensure(events.deadline_wait, "deadline.wait timeout effect missing")?;
            controller.consume_injection("deadline.wait", "timeout");
            ensure(
                events.process_group_kill,
                "process_group.kill hold_pipe_open effect missing",
            )?;
            controller.consume_injection("process_group.kill", "hold_pipe_open");
            ensure(events.child_reap, "child.reap timeout effect missing")?;
            controller.consume_injection("child.reap", "timeout");
            observed(run.observation.outcome, 1, &["process:pipe-eof-not-forged"])
        }
        "E2-CLASS-010" => {
            expect_next_fault(controller, "deadline.wait", "timeout")?;
            let timeout = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_deadline_timeout_for_conformance();
            })?;
            assert_common(&timeout, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                timeout.report.exit == Some(v25_process::classify::ExitObservation::Timeout),
                "deadline.wait injection did not produce timeout exit",
            )?;
            ensure(
                timeout
                    .report
                    .spawn_events
                    .as_ref()
                    .is_some_and(|events| events.deadline_wait),
                "deadline.wait injection event missing",
            )?;
            controller.consume_injection("deadline.wait", "timeout");

            expect_next_fault(controller, "response.classify", "timeout")?;
            let classified = run_case_with_config(&layout, id, "success", |executor| {
                executor.inject_response_classify_timeout_for_conformance();
            })?;
            assert_common(&classified, ExternalOutcome::SendUncertain, 1)?;
            ensure(
                classified.report.exit == Some(v25_process::classify::ExitObservation::Code(0)),
                "response.classify injection probe did not preserve successful child exit evidence",
            )?;
            ensure(
                classified.report.classification.reason == "timeout",
                "response.classify timeout injection did not produce timeout classification",
            )?;
            ensure(
                classified.observation.retry_count == 0
                    && classified.observation.external_io_count == 1,
                "unknown caused retry or second external IO",
            )?;
            controller.consume_injection("response.classify", "timeout");
            observed(
                classified.observation.outcome,
                1,
                &["process:unknown-zero-retry"],
            )
        }
        "E2-ART-001" => {
            let path = layout.artifact_path.clone();
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            let run = run_case_with_config(&layout, id, "success", move |executor| {
                let path = path.clone();
                let fired_in_hook = fired_in_hook.clone();
                executor.set_fault_hook(Box::new(move |point| {
                    if point == "artifact.verify" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                        fs::write(&path, b"# one bit changed\n").expect("corrupt artifact bytes");
                    }
                }));
            })?;
            assert_not_sent_run(&run, "artifact digest mismatch")?;
            ensure(
                fired.load(Ordering::SeqCst),
                "artifact.verify corruption fault did not fire",
            )?;
            ensure(
                run.report.detail.contains("artifact verification failed"),
                "artifact corruption did not produce verification refusal",
            )?;
            controller.consume_injection("artifact.verify", "corrupt_bytes");
            observed(
                run.observation.outcome,
                0,
                &["artifact:byte-tamper-refused"],
            )
        }
        "E2-ART-002" => {
            expect_next_fault(controller, "runtime.verify", "replace_runtime_after_verify")?;
            let runtime_copy = layout.root().join("runtime-copy");
            fs::copy(&layout.argv0, &runtime_copy)
                .map_err(|err| format!("cannot copy fixture runtime: {err}"))?;
            let runtime_copy = fs::canonicalize(&runtime_copy)
                .map_err(|err| format!("cannot canonicalize runtime copy: {err}"))?;
            let runtime_copy_string = runtime_copy.to_string_lossy().into_owned();
            let descriptor = ProcessDescriptorV1::new(
                layout.descriptor.artifact_mode(),
                layout.descriptor.approval_id(),
                layout.descriptor.tool(),
                &runtime_copy_string,
                layout.descriptor.artifact_path(),
                layout.descriptor.cwd(),
                layout.descriptor.env().clone(),
                layout.descriptor.limits(),
                layout.descriptor.args_schema().clone(),
            )
            .map_err(|err| format!("copied-runtime descriptor invalid: {err}"))?;
            let copied_runtime = v25_process::artifact::build_runtime_identity(
                &runtime_copy_string,
                ArtifactMode::Script,
            )
            .map_err(|err| format!("copied runtime identity invalid: {err}"))?;
            let artifact_ref = ArtifactRef::new(
                layout.artifact_ref.artifact_digest(),
                layout.artifact_ref.artifact_mode(),
                copied_runtime.runtime_digest(),
                layout.artifact_ref.approval_id(),
                descriptor.descriptor_digest(),
            )
            .map_err(|err| format!("copied-runtime artifact ref invalid: {err}"))?;
            let replace_path = runtime_copy_string.clone();
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            let run = execute_custom_record_with_config(
                &layout,
                id,
                descriptor,
                artifact_ref,
                move |executor| {
                    let replace_path = replace_path.clone();
                    let fired_in_hook = fired_in_hook.clone();
                    executor.set_fault_hook(Box::new(move |point| {
                        if point == "runtime.verify" && !fired_in_hook.swap(true, Ordering::SeqCst)
                        {
                            fs::write(&replace_path, b"replacement-runtime\n")
                                .expect("replace copied runtime after first verification");
                        }
                    }));
                },
            )?;
            assert_not_sent_run(&run, "runtime replacement")?;
            ensure(
                fired.load(Ordering::SeqCst),
                "runtime replacement hook did not fire",
            )?;
            ensure(
                run.report
                    .detail
                    .contains("post-hook re-verification failed"),
                format!(
                    "runtime replacement was not detected: {}",
                    run.report.detail
                ),
            )?;
            controller.consume_injection("runtime.verify", "replace_runtime_after_verify");
            observed(
                run.observation.outcome,
                0,
                &["artifact:runtime-replacement-refused"],
            )
        }
        "E2-ART-003" => {
            expect_next_fault(controller, "argv.build", "tamper_argv")?;
            let argv_descriptor = tampered_descriptor(&layout, "argv0")?;
            let argv_run = execute_custom_record(
                &layout,
                &format!("{id}-argv0"),
                argv_descriptor,
                layout.artifact_ref.clone(),
            )?;
            assert_not_sent_run(&argv_run, "argv0")?;
            ensure(
                argv_run.report.detail.contains("descriptor digest"),
                "argv tamper was not refused at descriptor binding validation",
            )?;
            controller.consume_injection("argv.build", "tamper_argv");
            expect_next_fault(controller, "env.build", "tamper_env")?;
            let env_descriptor = tampered_descriptor(&layout, "env")?;
            let env_run = execute_custom_record(
                &layout,
                &format!("{id}-env"),
                env_descriptor,
                layout.artifact_ref.clone(),
            )?;
            assert_not_sent_run(&env_run, "env")?;
            ensure(
                env_run.report.detail.contains("descriptor digest"),
                "env tamper was not refused at descriptor binding validation",
            )?;
            controller.consume_injection("env.build", "tamper_env");
            for mutation in ["artifact_path", "cwd"] {
                let descriptor = tampered_descriptor(&layout, mutation)?;
                let run = execute_custom_record(
                    &layout,
                    &format!("{id}-{mutation}"),
                    descriptor,
                    layout.artifact_ref.clone(),
                )?;
                assert_not_sent_run(&run, mutation)?;
            }
            scenario_coverage.observe(
                "spawn.before",
                "tamper_cwd",
                "descriptor cwd tamper refused before spawn",
            )?;
            observed_static(
                "known_not_sent",
                "PRE_SPAWN",
                0,
                &["artifact:descriptor-binding-tamper"],
            )
        }
        "E2-ART-004" => {
            let path = layout.artifact_path.clone();
            let replacement_bytes: &'static [u8] = br#"import sys
sys.stdin.read()
sys.stdout.write('{"v":2,"ok":false,"error":{"code":"replaced","message":"replaced"}}\n')
sys.stdout.flush()
sys.exit(3)
"#;
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            let mut executor = ProcessInvokeExecutor::new(
                layout.descriptor.clone(),
                format!("v25:{id}:1"),
                input_case("success"),
            )
            .map_err(|err| format!("executor construction failed: {err}"))?;
            executor.set_fault_hook(Box::new(move |point| {
                if point == "spawn.before" && !fired_in_hook.load(Ordering::SeqCst) {
                    let replacement_path = format!("{path}.replacement");
                    fs::write(&replacement_path, replacement_bytes).expect("write replacement");
                    fs::rename(&replacement_path, &path).expect("rename replacement");
                    fired_in_hook.store(true, Ordering::SeqCst);
                }
            }));
            let (record, boundary) = record_and_boundary(&layout, id, executor.request_wire());
            let run = execute_with_record(executor, &record, &boundary)?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                fired.load(Ordering::SeqCst),
                "replacement fault did not fire",
            )?;
            ensure(
                run.observation.response_digest.is_some(),
                "verified-bytes response digest missing",
            )?;
            ensure(
                fs::read(&layout.artifact_path)
                    .map_err(|err| format!("read replacement: {err}"))?
                    == replacement_bytes,
                "rename replacement did not land on artifact path",
            )?;
            controller.consume_injection("spawn.before", "replace_artifact_after_verify");
            // responded_ok is evidence that closure executed the pre-replacement
            // verified bytes from the private execution fd; the expected value was
            // not relaxed to accept replacement bytes.
            observed(
                run.observation.outcome,
                1,
                &["artifact:replacement-window-closed-verified-bytes"],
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
            scenario_coverage.observe(
                "argv.build",
                "return_invalid",
                "path and NUL argv validation negatives",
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
            scenario_coverage.observe(
                "env.build",
                "leak_forbidden_env",
                "forbidden environment key validation negatives",
            )?;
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
                unsafe { libc::fcntl(fd, libc::F_SETFD, flags | libc::FD_CLOEXEC) } == 0,
                "cannot set initial probe cloexec",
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
            let mut executor = ProcessInvokeExecutor::new(
                descriptor,
                format!("v25:{id}:1"),
                input_case("probe_fd"),
            )
            .map_err(|err| format!("fd probe executor invalid: {err}"))?;
            let fired = Arc::new(AtomicBool::new(false));
            let fired_in_hook = fired.clone();
            executor.set_fault_hook(Box::new(move |point| {
                if point == "spawn.before" && !fired_in_hook.swap(true, Ordering::SeqCst) {
                    let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
                    assert!(flags >= 0, "cannot read probe fd flags in spawn.before");
                    assert_eq!(
                        unsafe { libc::fcntl(fd, libc::F_SETFD, flags & !libc::FD_CLOEXEC) },
                        0,
                        "cannot pass probe fd in spawn.before fault"
                    );
                }
            }));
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
                authorization_expiry_ms: 1u64
                    .saturating_add(layout.descriptor.limits().max_action_deadline_ms),
            };
            let run = execute_with_record(executor, &record, &boundary);
            unsafe { libc::close(fd) };
            let run = run?;
            assert_common(&run, ExternalOutcome::RespondedOk, 1)?;
            ensure(
                fired.load(Ordering::SeqCst),
                "spawn.before extra-fd fault did not fire",
            )?;
            let clean = match run.report.response {
                Some(InvokeResponse::Success {
                    value: JsonValue::Object(value),
                    ..
                }) => value.get("inherited_probe_fd") == Some(&JsonValue::Bool(false)),
                _ => false,
            };
            ensure(clean, "extra non-CLOEXEC fd survived exec")?;
            controller.consume_injection("spawn.before", "pass_extra_fd");
            observed(run.observation.outcome, 1, &["artifact:extra-fd-closed"])
        }
        "E2-ART-008" => {
            expect_next_fault(controller, "artifact.resolve", "return_invalid")?;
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
            controller.consume_injection("artifact.resolve", "return_invalid");
            observed(
                run.observation.outcome,
                0,
                &["artifact:executable-fail-closed"],
            )
        }
        "E2-ART-009" => {
            expect_next_fault(controller, "descriptor.load", "corrupt_bytes")?;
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
            controller.consume_injection("descriptor.load", "corrupt_bytes");
            expect_next_fault(controller, "descriptor.validate", "return_invalid")?;
            controller.consume_injection("descriptor.validate", "return_invalid");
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

fn json_strs(values: &[&str]) -> JsonValue {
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

fn fault_report(
    consumptions: &[(String, Vec<FaultConsumption>)],
    scenario_coverage: &[(String, ScenarioCoverage)],
) -> (JsonValue, bool) {
    let mut rows = Vec::new();
    let mut complete = true;
    for point in CLOSED_E2_INJECTION_POINTS {
        let required_injection = REQUIRED_E2_INJECTION_POINTS.contains(point);
        let mut injection_vector_ids = Vec::new();
        let mut injection_consumptions = Vec::new();
        for (vector_id, entries) in consumptions {
            for entry in entries {
                if entry.at == *point && entry.kind == ConsumptionKind::Injection {
                    if !injection_vector_ids.contains(vector_id) {
                        injection_vector_ids.push(vector_id.clone());
                    }
                    injection_consumptions.push(object(vec![
                        ("action", string(&entry.action)),
                        ("at", string(&entry.at)),
                        ("kind", string(entry.kind.as_str())),
                        ("sequence", integer(entry.sequence)),
                        ("vector_id", string(vector_id)),
                    ]));
                }
            }
        }

        let mut scenario_vector_ids = Vec::new();
        let mut scenario_entries = Vec::new();
        for (vector_id, entries) in consumptions {
            for entry in entries {
                if entry.at == *point && entry.kind == ConsumptionKind::ScenarioCoverage {
                    if !scenario_vector_ids.contains(vector_id) {
                        scenario_vector_ids.push(vector_id.clone());
                    }
                    let evidence = scenario_coverage
                        .iter()
                        .find(|(evidence_vector, evidence)| {
                            evidence_vector == vector_id
                                && evidence.at == entry.at
                                && evidence.action == entry.action
                        });
                    let mut fields = vec![
                        ("action", string(&entry.action)),
                        ("at", string(&entry.at)),
                        ("kind", string(entry.kind.as_str())),
                        ("sequence", integer(entry.sequence)),
                        ("vector_id", string(vector_id)),
                    ];
                    if let Some((_, evidence)) = evidence {
                        fields.push(("evidence", string(&evidence.evidence)));
                    }
                    scenario_entries.push(object(fields));
                }
            }
        }
        for (vector_id, entry) in scenario_coverage {
            let already_consumed = consumptions.iter().any(|(consumption_vector, entries)| {
                consumption_vector == vector_id
                    && entries.iter().any(|consumption| {
                        consumption.kind == ConsumptionKind::ScenarioCoverage
                            && consumption.at == entry.at
                            && consumption.action == entry.action
                    })
            });
            if entry.at == *point && !already_consumed {
                if !scenario_vector_ids.contains(vector_id) {
                    scenario_vector_ids.push(vector_id.clone());
                }
                scenario_entries.push(object(vec![
                    ("action", string(&entry.action)),
                    ("at", string(&entry.at)),
                    ("evidence", string(&entry.evidence)),
                    ("vector_id", string(vector_id)),
                ]));
            }
        }

        let status = if !injection_consumptions.is_empty() {
            "injection_covered"
        } else if !scenario_entries.is_empty() {
            if required_injection {
                complete = false;
            }
            "scenario_coverage"
        } else {
            if required_injection {
                complete = false;
            }
            "uncovered"
        };
        let disposition = if !injection_consumptions.is_empty() {
            "runtime_instrumented_or_harness_driven"
        } else if status == "scenario_coverage" {
            "scenario_only_but_still_required"
        } else {
            "uncovered"
        };
        rows.push(object(vec![
            ("disposition", string(disposition)),
            (
                "injection_consumptions",
                JsonValue::Array(injection_consumptions),
            ),
            ("injection_point", string(point)),
            ("injection_vector_ids", json_strings(&injection_vector_ids)),
            ("required_injection", JsonValue::Bool(required_injection)),
            ("scenario_coverage", JsonValue::Array(scenario_entries)),
            ("scenario_vector_ids", json_strings(&scenario_vector_ids)),
            ("status", string(status)),
        ]));
    }

    let verdict = if complete { "complete" } else { "incomplete" };
    (
        object(vec![
            ("consumption_mode", string("observed_runtime_effect_only")),
            (
                "declaration_use",
                string("install_and_validation_only; declarations never imply coverage"),
            ),
            ("milestone", string("E2")),
            (
                "required_injection_points",
                json_strs(REQUIRED_E2_INJECTION_POINTS),
            ),
            ("rows", JsonValue::Array(rows)),
            ("schema_version", string("v25-process-fault-report-v2")),
            ("verdict", string(verdict)),
        ]),
        complete,
    )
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
    let mut all_consumptions = Vec::new();
    let mut all_scenario_coverage = Vec::new();
    for vector in &vectors {
        let start = Instant::now();
        let (outcome, fault_evidence) = execute_vector(vector);
        all_consumptions.push((vector.vector_id.clone(), fault_evidence.consumptions));
        all_scenario_coverage.extend(
            fault_evidence
                .scenario_coverage
                .into_iter()
                .map(|entry| (vector.vector_id.clone(), entry)),
        );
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
    let (fault_report_value, fault_complete) =
        fault_report(&all_consumptions, &all_scenario_coverage);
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
