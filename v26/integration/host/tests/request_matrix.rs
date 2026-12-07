use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use v26_integration_host::adapter::{
    execute_raw_request, repo_root_from_manifest, ExecutionControls, RegistryDocument,
    RegistryMutation, RegistryMutationKind, RegistryOverride,
};
use v26_integration_host::harness::{execute_batch, parse_harness_config_bytes};
use v26_integration_host::model::{
    parse_json_duplicate_rejecting, parse_json_object_duplicate_rejecting, validate_request_object,
    ExecuteStepResponse,
};
use w6_host::runtime::HostRuntime;

const C17_DIGEST: &str = "7d3b9b9a6163daa512a86e6f1d12361c17e8c83ece913d26b2e391d27894e66c";
const UNKNOWN_DIGEST: &str = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff";

fn repo_root() -> PathBuf {
    repo_root_from_manifest(Path::new(env!("CARGO_MANIFEST_DIR")))
}

fn runtime() -> &'static HostRuntime {
    static RT: OnceLock<HostRuntime> = OnceLock::new();
    RT.get_or_init(|| HostRuntime::new().expect("W6 runtime self-verifies"))
}

fn registry() -> RegistryDocument {
    RegistryDocument::read(repo_root().join("v26/integration/fixtures/registry.json"))
}

fn budget_json() -> Value {
    json!({
        "wall_clock_deadline": 1893456000000000i64,
        "fuel_limit": 500000000u64,
        "guest_memory_limit": 67108864u64,
        "table_limit": 1024u64,
        "host_sql_time_limit": 0u64,
        "host_sql_row_limit": 0u64,
        "host_sql_bytes_limit": 0u64,
        "input_bytes_limit": 1048576u64,
        "output_bytes_limit": 1048576u64,
        "compile_time_limit": 5000000u64,
        "instantiation_time_limit": 1000000u64,
        "serialization_bytes_limit": 1048576u64,
        "max_nesting_depth": 0u64
    })
}

fn request_json(digest: &str, input_hex: &str, attempt: u64) -> Value {
    json!({
        "schema_version": "v26-integration-execute-step-request-v1",
        "artifact_digest": digest,
        "abi_version": "w6-pgagent-fiber-step-result-v1",
        "input": input_hex,
        "execution_id": "00000000-0000-0000-0000-000000000001",
        "attempt": attempt,
        "budget_context": budget_json(),
        "capability_context": {"kind":"offline_empty_capability_set_v1","grants":[]}
    })
}

fn raw(value: &Value) -> Vec<u8> {
    serde_json::to_vec(value).unwrap()
}

fn execute(value: &Value) -> ExecuteStepResponse {
    execute_with_controls(value, &ExecutionControls::default())
}

fn execute_with_controls(value: &Value, controls: &ExecutionControls) -> ExecuteStepResponse {
    let root = repo_root();
    let registry = registry();
    execute_raw_request(runtime(), &registry, &raw(value), &root, controls)
        .expect("document is duplicate-free")
}

fn provenance_record() -> Value {
    json!({
        "before_state":"absent",
        "before_path":null,
        "before_sha256":null,
        "after_state":"injected",
        "after_path":null,
        "after_sha256":null
    })
}

fn harness_config_with_case(case: Value) -> Vec<u8> {
    serde_json::to_vec(&json!({
        "schema_version":"v26-integration-harness-config-v1",
        "run_id":"integration-test-run",
        "registry_path":"v26/integration/fixtures/registry.json",
        "override_root":"v26/integration/evidence/integration-test-run/fixtures",
        "cases":[case]
    }))
    .unwrap()
}

fn fault_case_with_valid_provenance() -> Value {
    json!({
        "case_id":"T01",
        "request_path":"v26/integration/.build/request-matrix-test/unused.json",
        "base_fixture_id":"c17-positive",
        "harness_only":true,
        "faults":{"preflight_duration_micros":0},
        "provenance":{
            "overrides":{},
            "faults":{"preflight_duration_micros":provenance_record()}
        }
    })
}

#[test]
fn duplicate_members_are_rejected_at_every_request_nesting_level() {
    let top = br#"{"schema_version":"x","schema_version":"x"}"#;
    let err = parse_json_duplicate_rejecting(top).unwrap_err();
    assert_eq!(err.kind, "duplicate_object_member");

    let nested_budget = br#"{"budget_context":{"fuel_limit":1,"fuel_limit":1}}"#;
    let err = parse_json_duplicate_rejecting(nested_budget).unwrap_err();
    assert_eq!(err.kind, "duplicate_object_member");

    let nested_capability = br#"{"capability_context":{"kind":"offline_empty_capability_set_v1","grants":[],"grants":[]}}"#;
    let err = parse_json_duplicate_rejecting(nested_capability).unwrap_err();
    assert_eq!(err.kind, "duplicate_object_member");

    let scalar_array = br#"[]"#;
    let err = parse_json_object_duplicate_rejecting(scalar_array).unwrap_err();
    assert_eq!(err.kind, "top_level_not_object");
}

#[test]
fn closed_request_validation_accepts_exact_seven_argument_shape() {
    let object =
        parse_json_object_duplicate_rejecting(&raw(&request_json(C17_DIGEST, "", 1))).unwrap();
    let validation = validate_request_object(&object, "00".repeat(64));
    assert!(
        validation.field_errors.is_empty(),
        "unexpected errors: {:?}",
        validation.field_errors
    );
    let request = validation.request.expect("valid request");
    assert_eq!(request.artifact_digest, C17_DIGEST);
    assert_eq!(request.attempt, 1);
    assert_eq!(request.budget.compile_time_limit, 5_000_000);
}

#[test]
fn closed_request_validation_rejects_unknown_missing_and_wrong_scalar_fields() {
    let mut value = request_json(C17_DIGEST, "", 1);
    value["extra"] = Value::Bool(true);
    value["artifact_digest"] = Value::String("ABC".into());
    value["abi_version"] = Value::String("w2-old".into());
    value["execution_id"] = Value::String("00000000-0000-0000-0000-00000000000G".into());
    value["attempt"] = Value::from(0);
    value["input"] = Value::String("AA".into());
    let object = parse_json_object_duplicate_rejecting(&raw(&value)).unwrap();
    let validation = validate_request_object(&object, "00".repeat(64));
    assert!(validation.request.is_none());
    let codes: Vec<&str> = validation
        .field_errors
        .iter()
        .map(|e| e.code.as_str())
        .collect();
    for code in [
        "unknown_field",
        "invalid_artifact_digest",
        "unsupported_abi_version",
        "invalid_execution_id",
        "invalid_attempt",
        "invalid_input_hex",
    ] {
        assert!(codes.contains(&code), "missing {code} in {codes:?}");
    }
    assert!(validation.echo.artifact_digest.is_none());
    assert!(validation.echo.abi_version.is_none());
    assert!(validation.echo.execution_id.is_none());
    assert!(validation.echo.attempt.is_none());
}

#[test]
fn budget_context_requires_exactly_13_typed_fields() {
    for field in [
        "wall_clock_deadline",
        "fuel_limit",
        "guest_memory_limit",
        "table_limit",
        "host_sql_time_limit",
        "host_sql_row_limit",
        "host_sql_bytes_limit",
        "input_bytes_limit",
        "output_bytes_limit",
        "compile_time_limit",
        "instantiation_time_limit",
        "serialization_bytes_limit",
        "max_nesting_depth",
    ] {
        let mut value = request_json(C17_DIGEST, "", 1);
        value["budget_context"]
            .as_object_mut()
            .unwrap()
            .remove(field);
        let object = parse_json_object_duplicate_rejecting(&raw(&value)).unwrap();
        let validation = validate_request_object(&object, "00".repeat(64));
        assert!(validation.request.is_none(), "missing {field} accepted");
        assert!(
            validation.field_errors.iter().any(|error| {
                error.code == "invalid_budget_context"
                    && error.path == format!("$.budget_context.{field}")
            }),
            "missing exact field error for {field}"
        );
    }

    let mut value = request_json(C17_DIGEST, "", 1);
    value["budget_context"]["extra"] = Value::from(0);
    value["budget_context"]["fuel_limit"] = Value::from(-1);
    value["budget_context"]["max_nesting_depth"] = Value::from(4_294_967_296u64);
    value["budget_context"]["wall_clock_deadline"] = Value::String("infinity".into());
    let object = parse_json_object_duplicate_rejecting(&raw(&value)).unwrap();
    let validation = validate_request_object(&object, "00".repeat(64));
    assert!(validation.request.is_none());
    assert!(validation
        .field_errors
        .iter()
        .any(|error| error.code == "unknown_field"));
    assert!(
        validation
            .field_errors
            .iter()
            .filter(|error| error.code == "invalid_budget_context")
            .count()
            >= 3
    );
}

#[test]
fn capability_context_is_closed_to_the_empty_offline_set() {
    for mutation in [
        json!({"kind":"offline_empty_capability_set_v1","grants":[],"handle":"forge"}),
        json!({"kind":"offline_empty_capability_set_v1","grants":["read"]}),
        json!({"kind":"wrong","grants":[]}),
        json!({"kind":"offline_empty_capability_set_v1"}),
    ] {
        let mut value = request_json(C17_DIGEST, "", 1);
        value["capability_context"] = mutation;
        let object = parse_json_object_duplicate_rejecting(&raw(&value)).unwrap();
        let validation = validate_request_object(&object, "00".repeat(64));
        assert!(validation.request.is_none());
        assert!(validation
            .field_errors
            .iter()
            .any(|error| error.code == "unsupported_capability_context"));
    }
}

#[test]
fn positive_c17_returns_complete_512_byte_output_without_w6_preview_truncation() {
    let input = "00".repeat(496);
    let response = execute(&request_json(C17_DIGEST, &input, 1));
    assert_eq!(response.outcome.plane, "ok");
    let output = response.output.expect("ok output");
    assert_eq!(output.length, 512);
    assert_eq!(output.data.len(), 1024);
    assert_eq!(
        output.sha256,
        "63b45f289504e3eaf74610e734266b5f8d32c1a9028835432236c7a692585d39"
    );
    assert!(output.data.starts_with("43313700"));
    assert_eq!(response.lifecycle.guest_call_attempted, true);
    assert_eq!(
        response.receipt_observation.persistent_receipt_written,
        false
    );
    assert_eq!(response.receipt_observation.projection_emitted, false);
}

#[test]
fn empty_input_at_zero_input_limit_is_guest_error_not_shape_error() {
    let mut value = request_json(C17_DIGEST, "", 1);
    value["budget_context"]["input_bytes_limit"] = Value::from(0u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "guest_err");
    assert_eq!(response.input_observation.unwrap().length, 0);
    assert_eq!(
        response.guest_error.unwrap().sha256,
        v26_integration_host::model::sha256_hex(b"empty input")
    );
    assert_eq!(response.lifecycle.guest_call_attempted, true);
}

#[test]
fn zero_fuel_is_accepted_then_typed_local_budget_at_instance_or_call() {
    let mut value = request_json(C17_DIGEST, "00", 1);
    value["budget_context"]["fuel_limit"] = Value::from(0u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(response.outcome.resource.as_deref(), Some("fuel_limit"));
    assert!(matches!(
        response.outcome.stage.as_str(),
        "instance_create" | "guest_call"
    ));
    if response.outcome.stage == "instance_create" {
        assert!(!response.lifecycle.instance_created);
        assert!(!response.lifecycle.guest_call_attempted);
        assert_eq!(response.raw_guest_outcome, "not_attempted");
    } else {
        assert!(response.lifecycle.instance_created);
        assert!(response.lifecycle.guest_call_attempted);
        assert_eq!(response.raw_guest_outcome, "trap");
    }
}

#[test]
fn fuel_two_exhausts_during_guest_call_and_retains_trap_raw_outcome() {
    let mut value = request_json(C17_DIGEST, "00", 1);
    value["budget_context"]["fuel_limit"] = Value::from(2u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(response.outcome.stage, "guest_call");
    assert_eq!(
        response.outcome.class.as_deref(),
        Some("local_limit_exhausted")
    );
    assert_eq!(response.outcome.resource.as_deref(), Some("fuel_limit"));
    assert!(response.lifecycle.instance_created);
    assert!(response.lifecycle.step_export_bound);
    assert!(response.lifecycle.guest_call_attempted);
    assert_eq!(response.raw_guest_outcome, "trap");
    assert_eq!(
        response.budget_observation.usage.fuel_accounting_status,
        "ok"
    );
    assert_eq!(response.budget_observation.usage.fuel_remaining, Some(0));
    assert!(response.output.is_none());
}

#[test]
fn admission_budget_rejections_precede_artifact_load() {
    let mut expired = request_json(UNKNOWN_DIGEST, "", 1);
    expired["budget_context"]["wall_clock_deadline"] = Value::from(0i64);
    let response = execute(&expired);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("wall_clock_deadline")
    );
    assert!(response.observation_integrity.component_sha256.is_none());

    let mut oversized = request_json(UNKNOWN_DIGEST, "0000", 1);
    oversized["budget_context"]["input_bytes_limit"] = Value::from(1u64);
    let response = execute(&oversized);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("input_bytes_limit")
    );
    assert!(response.observation_integrity.component_sha256.is_none());

    let mut compile_zero = request_json(UNKNOWN_DIGEST, "", 1);
    compile_zero["budget_context"]["compile_time_limit"] = Value::from(0u64);
    let response = execute(&compile_zero);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("compile_time_limit")
    );
    assert!(!response.lifecycle.expected_abi_bound);
}

#[test]
fn unknown_digest_is_admission_reject_before_component_read() {
    let response = execute(&request_json(UNKNOWN_DIGEST, "", 1));
    assert_eq!(response.outcome.plane, "admission_reject");
    assert_eq!(response.outcome.stage, "registry_resolve");
    assert_eq!(
        response.outcome.class.as_deref(),
        Some("unknown_artifact_digest")
    );
    assert!(response.observation_integrity.component_sha256.is_none());
    assert!(!response.lifecycle.expected_abi_bound);
}

#[test]
fn output_cap_suppresses_bytes_but_retains_raw_hash_length_and_outcome() {
    let mut value = request_json(C17_DIGEST, "00", 1);
    value["budget_context"]["output_bytes_limit"] = Value::from(0u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(response.outcome.stage, "response_admission");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("output_bytes_limit")
    );
    assert_eq!(response.raw_guest_outcome, "ok");
    assert!(response.output.is_none());
    assert_eq!(response.budget_observation.usage.output_bytes, Some(17));
    assert!(response.budget_observation.usage.output_sha256.is_some());
}

#[test]
fn post_call_fuel_accounting_fault_is_host_error_with_raw_outcome_retained() {
    let mut controls = ExecutionControls::default();
    controls.faults.post_call_fuel_accounting_failure =
        Some("test injected accounting failure".into());
    let response = execute_with_controls(&request_json(C17_DIGEST, "00", 1), &controls);
    assert_eq!(response.outcome.plane, "host_error");
    assert_eq!(response.outcome.stage, "fuel_accounting");
    assert_eq!(response.raw_guest_outcome, "ok");
    assert!(response.output.is_none());
    assert_eq!(
        response.budget_observation.usage.fuel_accounting_status,
        "failed"
    );
}

#[test]
fn memory_limiter_denial_is_local_budget_not_host_or_guest_error() {
    let mut value = request_json(C17_DIGEST, "00", 1);
    value["budget_context"]["guest_memory_limit"] = Value::from(1024 * 1024u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(response.outcome.stage, "instance_create");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("guest_memory_limit")
    );
    assert!(response.lifecycle.store_created);
    assert!(!response.lifecycle.instance_created);
    assert!(!response.lifecycle.guest_call_attempted);
    let limiter = response
        .budget_observation
        .limiter
        .expect("limiter observation");
    assert_eq!(limiter.memory_denials, 1);
    let denial = limiter.denial.expect("typed limiter denial");
    assert_eq!(denial.resource, "guest_memory_limit");
    assert_eq!(denial.stage, "instance_create");
}

#[test]
fn successful_response_serialization_cap_suppresses_output_and_preserves_measurements() {
    let mut value = request_json(C17_DIGEST, "00", 1);
    value["budget_context"]["serialization_bytes_limit"] = Value::from(4000u64);
    let response = execute(&value);
    assert_eq!(response.outcome.plane, "local_budget");
    assert_eq!(response.outcome.stage, "response_admission");
    assert_eq!(
        response.outcome.resource.as_deref(),
        Some("serialization_bytes_limit")
    );
    assert_eq!(response.raw_guest_outcome, "ok");
    assert!(response.output.is_none());
    assert!(
        response
            .budget_observation
            .usage
            .successful_response_serialization_bytes
            .unwrap_or(0)
            > 4000
    );
    assert!(response.budget_observation.usage.output_sha256.is_some());
}

#[test]
fn harness_only_duplicate_and_escaping_registry_mutations_fail_closed_before_read() {
    let mut duplicate = ExecutionControls::default();
    duplicate.run_id = Some("integration-test-run".into());
    duplicate.override_root = Some("v26/integration/evidence/integration-test-run/fixtures".into());
    duplicate.registry_override = Some(RegistryOverride {
        mutation: Some(RegistryMutation {
            kind: RegistryMutationKind::DuplicateDigest,
            field: None,
            path: None,
        }),
        ..RegistryOverride::default()
    });
    let response = execute_with_controls(&request_json(C17_DIGEST, "00", 1), &duplicate);
    assert_eq!(response.outcome.plane, "host_error");
    assert_eq!(response.outcome.stage, "registry_resolve");
    assert_eq!(
        response.outcome.class.as_deref(),
        Some("registry_integrity")
    );
    assert!(response.observation_integrity.component_sha256.is_none());

    let mut escaping = ExecutionControls::default();
    escaping.run_id = Some("integration-test-run".into());
    escaping.override_root = Some("v26/integration/evidence/integration-test-run/fixtures".into());
    escaping.registry_override = Some(RegistryOverride {
        mutation: Some(RegistryMutation {
            kind: RegistryMutationKind::AbsolutePath,
            field: Some("component_path".into()),
            path: Some("/etc/passwd".into()),
        }),
        ..RegistryOverride::default()
    });
    let response = execute_with_controls(&request_json(C17_DIGEST, "00", 1), &escaping);
    assert_eq!(response.outcome.plane, "host_error");
    assert_eq!(
        response.outcome.class.as_deref(),
        Some("registry_integrity")
    );
    assert!(response.observation_integrity.component_sha256.is_none());
}

#[test]
fn adapter_rejects_foreign_or_missing_run_override_root_before_override_read() {
    for (run_id, root, expected_detail) in [
        (
            Some("integration-test-run"),
            "v26/integration/evidence/foreign-run/fixtures",
            "run-id segment does not match",
        ),
        (
            None,
            "v26/integration/evidence/integration-test-run/fixtures",
            "requires a nonempty ExecutionControls run_id",
        ),
    ] {
        let mut controls = ExecutionControls::default();
        controls.run_id = run_id.map(str::to_string);
        controls.override_root = Some(root.into());
        controls.registry_override = Some(RegistryOverride {
            component_path: Some(format!("{root}/replacement.component.wasm")),
            ..RegistryOverride::default()
        });
        let response = execute_with_controls(&request_json(C17_DIGEST, "00", 1), &controls);
        assert_eq!(response.outcome.plane, "host_error");
        assert_eq!(response.outcome.stage, "registry_resolve");
        assert_eq!(
            response.outcome.class.as_deref(),
            Some("registry_integrity")
        );
        assert!(response
            .outcome
            .detail_preview
            .as_deref()
            .expect("run-binding detail")
            .contains(expected_detail));
        assert!(response.observation_integrity.identities_sha256.is_none());
        assert!(response.observation_integrity.component_sha256.is_none());
    }
}

#[test]
fn harness_config_rejects_foreign_override_root_before_batch() {
    let plain_case = json!({
        "case_id":"T01",
        "request_path":"v26/integration/.build/request-matrix-test/unused.json",
        "base_fixture_id":"c17-positive",
        "harness_only":true
    });
    let mut config: Value = serde_json::from_slice(&harness_config_with_case(plain_case)).unwrap();
    config["override_root"] = Value::String("v26/integration/evidence/foreign-run/fixtures".into());
    let err = parse_harness_config_bytes(&serde_json::to_vec(&config).unwrap()).unwrap_err();
    assert!(
        err.detail.contains("override_root"),
        "unexpected error: {}",
        err.detail
    );
}

#[test]
fn harness_config_provenance_is_required_closed_and_exactly_covering() {
    let valid = fault_case_with_valid_provenance();
    parse_harness_config_bytes(&harness_config_with_case(valid.clone()))
        .expect("valid fault provenance parses");

    let mut missing = valid.clone();
    missing.as_object_mut().unwrap().remove("provenance");

    let mut unknown_side = valid.clone();
    unknown_side["provenance"]["extra"] = Value::Bool(true);

    let mut missing_side = valid.clone();
    missing_side["provenance"]
        .as_object_mut()
        .unwrap()
        .remove("faults");

    let mut coverage_gap = valid.clone();
    coverage_gap["provenance"]["faults"]
        .as_object_mut()
        .unwrap()
        .remove("preflight_duration_micros");

    let mut record_extra_key = valid.clone();
    record_extra_key["provenance"]["faults"]["preflight_duration_micros"]["extra"] =
        Value::Bool(true);

    let mut uppercase_hash = valid.clone();
    uppercase_hash["provenance"]["faults"]["preflight_duration_micros"]["before_sha256"] =
        Value::String("A".repeat(64));

    let mut empty_state = valid.clone();
    empty_state["provenance"]["faults"]["preflight_duration_micros"]["before_state"] =
        Value::String(String::new());

    let mut wrong_path_type = valid.clone();
    wrong_path_type["provenance"]["faults"]["preflight_duration_micros"]["before_path"] =
        Value::from(0);

    for (label, bad, expected) in [
        ("missing provenance", missing, "provenance is required"),
        ("unknown provenance key", unknown_side, "unknown key"),
        (
            "missing faults object",
            missing_side,
            "exactly overrides and faults",
        ),
        ("fault coverage gap", coverage_gap, "exactly cover"),
        ("record unknown key", record_extra_key, "unknown key"),
        ("uppercase hash", uppercase_hash, "64 lowercase hex"),
        ("empty state", empty_state, "nonempty string"),
        ("wrong path type", wrong_path_type, "string or null"),
    ] {
        let err = parse_harness_config_bytes(&harness_config_with_case(bad)).unwrap_err();
        assert!(
            err.detail.contains(expected),
            "{label}: expected {expected:?} in {}",
            err.detail
        );
    }
}

#[test]
fn harness_config_provenance_covers_registry_mutation_key() {
    let mut case = json!({
        "case_id":"T01",
        "request_path":"v26/integration/.build/request-matrix-test/unused.json",
        "base_fixture_id":"c17-positive",
        "harness_only":true,
        "overrides":{"registry_mutation":{"kind":"duplicate_digest"}},
        "provenance":{
            "overrides":{"registry_mutation":provenance_record()},
            "faults":{}
        }
    });
    case["provenance"]["overrides"]["registry_mutation"]["before_path"] =
        Value::String("v26/integration/fixtures/registry.json".into());
    case["provenance"]["overrides"]["registry_mutation"]["before_sha256"] =
        Value::String("0".repeat(64));
    parse_harness_config_bytes(&harness_config_with_case(case.clone()))
        .expect("registry mutation provenance parses");

    let mut coverage_gap = case;
    coverage_gap["provenance"]["overrides"]
        .as_object_mut()
        .unwrap()
        .remove("registry_mutation");
    let err = parse_harness_config_bytes(&harness_config_with_case(coverage_gap)).unwrap_err();
    assert!(
        err.detail.contains("exactly cover"),
        "unexpected error: {}",
        err.detail
    );
}

#[test]
fn harness_config_is_closed_and_batch_uses_one_runtime_for_cases() {
    let scratch = repo_root().join("v26/integration/.build/request-matrix-test");
    fs::create_dir_all(&scratch).unwrap();
    let rel1 = "v26/integration/.build/request-matrix-test/r1.json";
    let rel2 = "v26/integration/.build/request-matrix-test/r2.json";
    fs::write(
        repo_root().join(rel1),
        raw(&request_json(C17_DIGEST, "00", 1)),
    )
    .unwrap();
    fs::write(
        repo_root().join(rel2),
        raw(&request_json(C17_DIGEST, "0000", 2)),
    )
    .unwrap();
    let config_text = serde_json::to_vec(&json!({
        "schema_version":"v26-integration-harness-config-v1",
        "run_id":"integration-test-run",
        "registry_path":"v26/integration/fixtures/registry.json",
        "override_root":"v26/integration/evidence/integration-test-run/fixtures",
        "cases":[
            {"case_id":"T01","request_path":rel1,"base_fixture_id":"c17-positive","harness_only":true},
            {"case_id":"T02","request_path":rel2,"base_fixture_id":"c17-positive","harness_only":true,"faults":{"preflight_duration_micros":0},"provenance":{"overrides":{},"faults":{"preflight_duration_micros":{"before_state":"absent","before_path":null,"before_sha256":null,"after_state":"injected","after_path":null,"after_sha256":null}}}}
        ]
    })).unwrap();
    let config = parse_harness_config_bytes(&config_text).expect("closed harness config parses");
    let batch = execute_batch(&config, &repo_root()).expect("batch executes");
    assert_eq!(batch.schema_version, "v26-integration-batch-response-v1");
    assert_eq!(batch.case_count, 2);
    assert!(batch.engine_new_count >= 1);
    let engine = batch.runtime_evidence.runtime.engine_id.clone();
    assert!(batch
        .cases
        .iter()
        .all(|case| case.response.runtime_evidence.engine_id == engine));
    assert_ne!(
        batch.cases[0].response.lifecycle.store_id,
        batch.cases[1].response.lifecycle.store_id
    );
    assert!(batch
        .cases
        .iter()
        .all(|case| case.response.outcome.plane == "ok"));

    let mut bad = serde_json::from_slice::<Value>(&config_text).unwrap();
    bad["cases"][0]["raw_mode"] = Value::Bool(true);
    assert!(parse_harness_config_bytes(&serde_json::to_vec(&bad).unwrap()).is_err());
}
