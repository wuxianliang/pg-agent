//! Host-mediated A -> invoke -> B composition. There is no guest import/callback.
use crate::ledger::{
    commit_effect_receipt, ArtifactIdentity, BodyBInputOverride, Envelope, Generation, Receipt,
    StepEvidence, OUTPUT_COMMITMENT_CONTRACT,
};
use crate::model::{
    canonical_json, sha256_hex, ChainRequest, Error, PinSnapshot, AUTHORIZATION_BOUNDARY,
    W7_RESPONSE_SCHEMA,
};
use crate::pin;
use serde::Serialize;
use std::collections::BTreeMap;
use std::path::{Component, Path, PathBuf};
use v26_integration_host::model::{
    ExecuteStepResponse, EXPECTED_ABI_VERSION, REQUEST_SCHEMA_VERSION,
};
use v26_integration_host::{execute_raw_request, ExecutionControls, RegistryDocument};
use w6_host::runtime::{preflight_component, DecodeMode, HostRuntime, PreflightInput};

#[derive(Clone, Debug, Serialize)]
pub struct StepResponse {
    pub role: String,
    pub response: ExecuteStepResponse,
}

#[derive(Clone, Debug, Serialize)]
pub struct ChainResponse {
    pub case_id: String,
    pub request_sha256: String,
    pub status: String,
    pub plane: String,
    pub stage: String,
    pub class: Option<String>,
    pub resource: Option<String>,
    pub detail_sha256: Option<String>,
    pub input_sha256: String,
    pub output_sha256: Option<String>,
    pub output_hex: Option<String>,
    pub raw_guest_outcome: String,
    pub lifecycle: Lifecycle,
    pub steps: Vec<StepResponse>,
    pub runtime_evidence: serde_json::Value,
    pub receipt_observation: ReceiptObservation,
    pub envelope: Option<Envelope>,
    pub receipt: Option<Receipt>,
    pub replay_valid: Option<bool>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Lifecycle {
    pub store_ids: Vec<String>,
    pub instance_ids: Vec<String>,
    pub unique_store_ids: bool,
    pub unique_instance_ids: bool,
    pub engine_new_count: usize,
    pub engine_id: String,
    pub pid: u32,
    pub start_token: String,
    pub host_imports: bool,
    pub invocation_mode: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct ReceiptObservation {
    pub status: String,
    pub persistent_receipt_written: bool,
    pub effect_count: u32,
    pub receipt_count: u32,
    pub atomic_commit: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchResponse {
    pub schema_version: String,
    pub authorization_boundary: String,
    pub run_id: Option<String>,
    pub runtime_evidence: serde_json::Value,
    pub engine_new_count: usize,
    pub cases: Vec<ChainResponse>,
}

pub struct BatchInput {
    pub run_id: Option<String>,
    pub repo_root: PathBuf,
    pub registry_path: String,
    /// Host authority, deliberately separate from request bytes.
    pub cases: Vec<(ChainRequest, PinSnapshot)>,
}

fn runtime_json(runtime: &HostRuntime) -> serde_json::Value {
    serde_json::json!({"engine_id":runtime.engine_id,"pid":runtime.pid,"start_token":runtime.start_token,
        "engine_new_count":HostRuntime::engine_new_count(),"config_source_sha256":runtime.coordinates.config_source_sha256,
        "w6_spike_engine_fingerprint":runtime.coordinates.engine_fingerprint,"w6_spike_compiler_options_digest":runtime.coordinates.compiler_options_digest,
        "identity_scope":"w6_fixture_only","canonical_status":"missing","host_imports":false})
}

fn safe_repo_path(root: &Path, rel: &str) -> Result<PathBuf, Error> {
    let mut parts = Vec::new();
    for component in Path::new(rel).components() {
        match component {
            Component::Normal(p) => parts.push(p.to_string_lossy().to_string()),
            Component::CurDir => {}
            _ => {
                return Err(Error::new(
                    "registry_path_escape",
                    format!("unsafe registry path {rel}"),
                )
                .stage("artifact_admission"))
            }
        }
    }
    let allowed = ["v26/w6", "v26/w7/fixtures", "v26/integration/fixtures"];
    let text = parts.join("/");
    if !allowed
        .iter()
        .any(|prefix| text.starts_with(&format!("{prefix}/")))
    {
        return Err(Error::new(
            "registry_path_escape",
            "artifact path is outside immutable W6/W7 fixture roots",
        )
        .stage("artifact_admission"));
    }
    let mut path = root.to_path_buf();
    for part in parts {
        path.push(part);
    }
    Ok(path)
}

fn read_fixture(root: &Path, rel: &str) -> Result<Vec<u8>, Error> {
    let path = safe_repo_path(root, rel)?;
    std::fs::read(&path).map_err(|e| {
        Error::new("fixture_io_error", format!("{rel}: {e}")).stage("artifact_admission")
    })
}

fn registry_for(root: &Path, registry_path: &str) -> Result<RegistryDocument, Error> {
    // Registry itself is host configuration, but still reject parent/absolute paths.
    safe_repo_path(root, registry_path)?;
    Ok(RegistryDocument::read(root.join(registry_path)))
}

fn artifact_identity(
    runtime: &HostRuntime,
    registry: &RegistryDocument,
    repo_root: &Path,
    digest: &str,
    role: &str,
) -> Result<ArtifactIdentity, Error> {
    let entries = registry
        .registry
        .as_ref()
        .map_err(|e| Error::new(e.class.clone(), e.detail.clone()).stage("artifact_admission"))?;
    if !entries.duplicate_digests.is_empty() || !entries.duplicate_fixture_ids.is_empty() {
        return Err(
            Error::new("registry_integrity", "duplicate registry identity")
                .stage("artifact_admission"),
        );
    }
    let matches = entries.matches_for_digest(digest);
    if matches.len() != 1 {
        return Err(Error::new(
            "unknown_artifact_digest",
            format!("artifact {role} must resolve exactly once"),
        )
        .stage("artifact_admission"));
    }
    let entry = matches[0];
    let identities_bytes = read_fixture(repo_root, &entry.identities_path)?;
    let identities: serde_json::Value =
        v26_integration_host::model::parse_json_duplicate_rejecting(&identities_bytes).map_err(
            |e| Error::new("fixture_json_integrity", e.to_string()).stage("artifact_admission"),
        )?;
    let identity = w6_host::identity::select_identity(&identities, &entry.identity_fixture_id)
        .map_err(|e| {
            Error::new("registry_integrity", format!("{}: {}", e.class, e.detail))
                .stage("artifact_admission")
        })?;
    let descriptor_bytes = read_fixture(repo_root, &entry.descriptor_path)?;
    let descriptor = v26_integration_host::model::parse_json_duplicate_rejecting(&descriptor_bytes)
        .map_err(|e| {
            Error::new("fixture_json_integrity", e.to_string()).stage("artifact_admission")
        })?;
    let expected_bytes = read_fixture(repo_root, &entry.expected_abi_path)?;
    let expected_sha = sha256_hex(&expected_bytes);
    w6_host::cli_support::verify_expected_abi_binding(runtime, &expected_sha, false, false)
        .map_err(|e| Error::new("expected_abi_digest_mismatch", e).stage("artifact_admission"))?;
    let expected = w6_host::abi::ExpectedAbi::parse(
        &v26_integration_host::model::parse_json_duplicate_rejecting(&expected_bytes).map_err(
            |e| Error::new("fixture_json_integrity", e.to_string()).stage("artifact_admission"),
        )?,
    )
    .map_err(|e| Error::new("expected_abi_parse_error", e).stage("artifact_admission"))?;
    let component = read_fixture(repo_root, &entry.component_path)?;
    let cwasm = match &entry.cwasm_path {
        Some(p) => Some(read_fixture(repo_root, p)?),
        None => None,
    };
    let identity_json = identities
        .get("records")
        .and_then(serde_json::Value::as_array)
        .and_then(|records| {
            records.iter().find(|r| {
                r.get("fixture_id").and_then(serde_json::Value::as_str)
                    == Some(entry.identity_fixture_id.as_str())
            })
        })
        .cloned()
        .ok_or_else(|| {
            Error::new("registry_integrity", "selected identity record missing")
                .stage("artifact_admission")
        })?;
    let embedded_identity = entry
        .consumed_coordinates
        .get("identity_record")
        .cloned()
        .ok_or_else(|| {
            Error::new(
                "registry_integrity",
                "registry consumed_coordinates.identity_record missing",
            )
            .stage("artifact_admission")
        })?;
    let selected_identity_hash =
        sha256_hex(&canonical_json(&identity_json).map_err(|e| Error::new("commitment_error", e))?);
    let embedded_identity_hash = sha256_hex(
        &canonical_json(&embedded_identity).map_err(|e| Error::new("commitment_error", e))?,
    );
    if selected_identity_hash != embedded_identity_hash || identity.artifact_digest != digest {
        return Err(Error::new(
            "artifact_identity_mismatch",
            "identity/component bytes do not match registry digest",
        )
        .stage("artifact_admission"));
    }
    let outcome = preflight_component(
        runtime,
        PreflightInput {
            case_id: format!("chain-{role}"),
            fixture_id: entry.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi: expected,
            component_bytes: &component,
            cwasm_bytes: cwasm.as_deref(),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    if let Some(failure) = outcome.failure {
        return Err(Error::new(failure.class, failure.detail).stage(failure.stage));
    }
    Ok(ArtifactIdentity {
        role: role.into(),
        artifact_digest: digest.into(),
        fixture_id: entry.fixture_id.clone(),
        identity_record_sha256: sha256_hex(
            &canonical_json(&identity_json).map_err(|e| Error::new("commitment_error", e))?,
        ),
        component_sha256: sha256_hex(&component),
        cwasm_sha256: cwasm.as_ref().map(|b| sha256_hex(b)),
    })
}

fn integration_request(
    request: &ChainRequest,
    digest: &str,
    input: &[u8],
) -> Result<Vec<u8>, Error> {
    let value = serde_json::json!({"schema_version":REQUEST_SCHEMA_VERSION,"artifact_digest":digest,"abi_version":EXPECTED_ABI_VERSION,
        "input":v26_integration_host::model::hex_encode(input),"execution_id":request.execution_id,"attempt":request.attempt,
        "budget_context":request.budget,"capability_context":{"kind":"offline_empty_capability_set_v1","grants":[]}});
    canonical_json(&value)
        .map_err(|e| Error::new("request_construction_error", e).stage("step_bind"))
}

fn execute_step(
    runtime: &HostRuntime,
    registry: &RegistryDocument,
    repo_root: &Path,
    case_id: &str,
    role: &str,
    request: &ChainRequest,
    digest: &str,
    input: &[u8],
) -> Result<ExecuteStepResponse, Error> {
    let raw = integration_request(request, digest, input)?;
    // Integration owns fresh Store/Instance, one typed call, raw Ok/Err/Trap classification.
    execute_raw_request(
        runtime,
        registry,
        &raw,
        repo_root,
        &ExecutionControls {
            case_id: Some(format!("{case_id}/{role}")),
            run_id: None,
            override_root: None,
            ..Default::default()
        },
    )
    .map_err(|e| Error::new("request_document_failure", e.to_string()).stage("request_validation"))
}

fn failure_response(
    runtime: &HostRuntime,
    request: &ChainRequest,
    error: Error,
    steps: Vec<StepResponse>,
    receipt: Option<Receipt>,
    envelope: Option<Envelope>,
) -> ChainResponse {
    let mut stores = Vec::new();
    let mut instances = Vec::new();
    for step in &steps {
        if let Some(id) = &step.response.lifecycle.store_id {
            stores.push(id.clone());
        }
        if let Some(id) = &step.response.lifecycle.instance_id {
            instances.push(id.clone());
        }
    }
    let raw = steps
        .last()
        .map(|s| s.response.raw_guest_outcome.clone())
        .unwrap_or_else(|| "not_attempted".into());
    ChainResponse {
        case_id: request.case_id.clone(),
        request_sha256: request.request_sha256.clone(),
        status: "rejected".into(),
        plane: error.stage.clone(),
        stage: error.stage,
        class: Some(error.code),
        resource: None,
        detail_sha256: Some(sha256_hex(error.detail.as_bytes())),
        input_sha256: sha256_hex(&request.input),
        output_sha256: None,
        output_hex: None,
        raw_guest_outcome: raw,
        lifecycle: Lifecycle {
            unique_store_ids: unique(&stores),
            unique_instance_ids: unique(&instances),
            store_ids: stores,
            instance_ids: instances,
            engine_new_count: HostRuntime::engine_new_count(),
            engine_id: runtime.engine_id.clone(),
            pid: runtime.pid,
            start_token: runtime.start_token.clone(),
            host_imports: false,
            invocation_mode: "host_mediated".into(),
        },
        steps,
        runtime_evidence: runtime_json(runtime),
        receipt_observation: ReceiptObservation {
            status: "not_written_chain_rejected".into(),
            persistent_receipt_written: false,
            effect_count: 0,
            receipt_count: 0,
            atomic_commit: false,
        },
        envelope,
        receipt,
        replay_valid: None,
    }
}

fn unique(ids: &[String]) -> bool {
    let set: std::collections::BTreeSet<_> = ids.iter().collect();
    set.len() == ids.len()
}

fn output_from(response: &ExecuteStepResponse) -> Result<Vec<u8>, Error> {
    let out = response.output.as_ref().ok_or_else(|| {
        Error::new(
            "raw_outcome_not_ok",
            "successful chain step has no raw Ok output",
        )
        .stage("raw_outcome_classification")
    })?;
    v26_integration_host::model::hex_decode_lower(&out.data).map_err(|_| {
        Error::new("invalid_output_hex", "host output encoding invalid")
            .stage("raw_outcome_classification")
    })
}

fn step_evidence(
    role: &str,
    input: &[u8],
    output: &[u8],
    response: &ExecuteStepResponse,
) -> StepEvidence {
    StepEvidence {
        role: role.into(),
        store_id: response
            .lifecycle
            .store_id
            .clone()
            .unwrap_or_else(|| "missing".into()),
        instance_id: response
            .lifecycle
            .instance_id
            .clone()
            .unwrap_or_else(|| "missing".into()),
        input_hex: v26_integration_host::model::hex_encode(input),
        input_sha256: sha256_hex(input),
        input_length: input.len() as u64,
        output_hex: v26_integration_host::model::hex_encode(output),
        output_sha256: sha256_hex(output),
        output_length: output.len() as u64,
        raw_guest_outcome: response.raw_guest_outcome.clone(),
    }
}

fn validate_artifact_pair(digest_a: &str, digest_b: &str) -> Result<(), Error> {
    if digest_a == digest_b {
        return Err(Error::new(
            "artifact_identity_mismatch",
            "body A and body B must use distinct language artifacts",
        )
        .stage("artifact_admission"));
    }
    Ok(())
}

/// Execute one chain. The caller owns the in-memory ledger or SQL adapter.
pub fn execute_chain_case(
    runtime: &HostRuntime,
    registry: &RegistryDocument,
    repo_root: &Path,
    request: &ChainRequest,
    authority: &PinSnapshot,
) -> Result<ChainResponse, Error> {
    pin::validate_pin(request, authority)?;
    validate_artifact_pair(&request.artifact_digest_a, &request.artifact_digest_b)?;
    let artifact_a = artifact_identity(
        runtime,
        registry,
        repo_root,
        &request.artifact_digest_a,
        "A",
    )?;
    let artifact_b = artifact_identity(
        runtime,
        registry,
        repo_root,
        &request.artifact_digest_b,
        "B",
    )?;
    let step_a = execute_step(
        runtime,
        registry,
        repo_root,
        &request.case_id,
        "A",
        request,
        &request.artifact_digest_a,
        &request.input,
    )?;
    let mut steps = vec![StepResponse {
        role: "A".into(),
        response: step_a,
    }];
    if steps[0].response.raw_guest_outcome != "ok" {
        return Ok(failure_response(
            runtime,
            request,
            Error::new(
                "raw_outcome_not_ok",
                "body A raw outcome is not Ok; B was not invoked",
            )
            .stage("raw_outcome_classification"),
            steps,
            None,
            None,
        ));
    }
    let output_a = match output_from(&steps[0].response) {
        Ok(o) => o,
        Err(e) => return Ok(failure_response(runtime, request, e, steps, None, None)),
    };
    let body_b_input = request
        .body_b_input_override
        .as_deref()
        .unwrap_or(&output_a);
    let step_b = execute_step(
        runtime,
        registry,
        repo_root,
        &request.case_id,
        "B",
        request,
        &request.artifact_digest_b,
        body_b_input,
    )?;
    steps.push(StepResponse {
        role: "B".into(),
        response: step_b,
    });
    if steps[1].response.raw_guest_outcome != "ok" {
        return Ok(failure_response(
            runtime,
            request,
            Error::new(
                "raw_outcome_not_ok",
                "body B raw outcome is not Ok; no effect committed",
            )
            .stage("raw_outcome_classification"),
            steps,
            None,
            None,
        ));
    }
    let output_b = match output_from(&steps[1].response) {
        Ok(o) => o,
        Err(e) => return Ok(failure_response(runtime, request, e, steps, None, None)),
    };
    let chain_contract_digest = pin::chain_contract_digest(request)?;
    let body_b_input_override =
        request
            .body_b_input_override
            .as_ref()
            .map(|input| BodyBInputOverride {
                request_field: "body_b_input_override_hex".into(),
                input_hex: v26_integration_host::model::hex_encode(input),
                input_sha256: sha256_hex(input),
                input_length: input.len() as u64,
                a_output_sha256: sha256_hex(&output_a),
            });
    let step_evidence = vec![
        step_evidence("A", &request.input, &output_a, &steps[0].response),
        step_evidence("B", body_b_input, &output_b, &steps[1].response),
    ];
    let outcome_hash = sha256_hex(&canonical_json(&serde_json::json!({"schema_version":"v26-w7-outcome-v1","output_sha256":sha256_hex(&output_b),"steps":[sha256_hex(&output_a),sha256_hex(&output_b)]})).map_err(|e| Error::new("commitment_error", e).stage("output_commitment"))?);
    let envelope = Envelope {
        schema_version: crate::model::W7_ENVELOPE_SCHEMA.into(),
        authorization_boundary: AUTHORIZATION_BOUNDARY.into(),
        execution_id: request.execution_id.clone(),
        attempt: request.attempt,
        pin: request.pin.clone(),
        chain_contract_digest,
        generation: Generation {
            pin_epoch: request.pin.epoch,
            attempt: request.attempt,
        },
        artifacts: vec![artifact_a, artifact_b],
        body_b_input_override,
        steps: step_evidence,
        output_commitment_contract: OUTPUT_COMMITMENT_CONTRACT.into(),
        output_sha256: sha256_hex(&output_b),
        outcome_hash,
        flags: crate::ledger::SPIKE_ONLY_FLAGS
            .iter()
            .map(|s| s.to_string())
            .collect(),
    };
    let mut ledger = BTreeMap::new();
    let receipt = match commit_effect_receipt(&mut ledger, &envelope, |_, _| Ok(())) {
        Ok(r) => r,
        Err(e) => return Ok(failure_response(runtime, request, e, steps, None, None)),
    };
    let replay = crate::ledger::validate_replay(&receipt, &envelope);
    let store_ids: Vec<_> = steps
        .iter()
        .filter_map(|s| s.response.lifecycle.store_id.clone())
        .collect();
    let instance_ids: Vec<_> = steps
        .iter()
        .filter_map(|s| s.response.lifecycle.instance_id.clone())
        .collect();
    let response = ChainResponse {
        case_id: request.case_id.clone(),
        request_sha256: request.request_sha256.clone(),
        status: "committed".into(),
        plane: "ok".into(),
        stage: "replay_projection".into(),
        class: None,
        resource: None,
        detail_sha256: None,
        input_sha256: sha256_hex(&request.input),
        output_sha256: Some(sha256_hex(&output_b)),
        output_hex: Some(v26_integration_host::model::hex_encode(&output_b)),
        raw_guest_outcome: "ok".into(),
        lifecycle: Lifecycle {
            unique_store_ids: unique(&store_ids),
            unique_instance_ids: unique(&instance_ids),
            store_ids,
            instance_ids,
            engine_new_count: HostRuntime::engine_new_count(),
            engine_id: runtime.engine_id.clone(),
            pid: runtime.pid,
            start_token: runtime.start_token.clone(),
            host_imports: false,
            invocation_mode: "host_mediated".into(),
        },
        steps,
        runtime_evidence: runtime_json(runtime),
        receipt_observation: ReceiptObservation {
            status: "committed".into(),
            persistent_receipt_written: false,
            effect_count: 1,
            receipt_count: 1,
            atomic_commit: true,
        },
        envelope: Some(envelope),
        receipt: Some(receipt),
        replay_valid: Some(replay.valid),
    };
    Ok(response)
}

pub fn execute_chain_batch(input: &BatchInput) -> Result<BatchResponse, Error> {
    let runtime = HostRuntime::new()
        .map_err(|e| Error::new("engine_initialization_error", e).stage("engine_create"))?;
    let registry = registry_for(&input.repo_root, &input.registry_path)?;
    let mut responses = Vec::new();
    // Exactly-once applies to committed effects, not failed attempts. A trap or
    // budget rejection leaves this set unchanged so a fresh attempt may proceed.
    let mut committed_execution_ids = std::collections::BTreeSet::new();
    for (request, authority) in &input.cases {
        if committed_execution_ids.contains(&request.execution_id) {
            responses.push(failure_response(
                &runtime,
                request,
                Error::new(
                    "duplicate_execution_id",
                    "execution_id already has a committed effect in this batch",
                )
                .stage("effect_commit"),
                vec![],
                None,
                None,
            ));
            continue;
        }
        match execute_chain_case(&runtime, &registry, &input.repo_root, request, authority) {
            Ok(response) => {
                if response.status == "committed" && response.receipt.is_some() {
                    committed_execution_ids.insert(request.execution_id.clone());
                }
                responses.push(response);
            }
            Err(error) => responses.push(failure_response(
                &runtime,
                request,
                error,
                vec![],
                None,
                None,
            )),
        }
    }
    Ok(BatchResponse {
        schema_version: W7_RESPONSE_SCHEMA.into(),
        authorization_boundary: AUTHORIZATION_BOUNDARY.into(),
        run_id: input.run_id.clone(),
        runtime_evidence: runtime_json(&runtime),
        engine_new_count: HostRuntime::engine_new_count(),
        cases: responses,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn identical_artifacts_rejected_before_guest_admission() {
        let error = validate_artifact_pair(&"a".repeat(64), &"a".repeat(64)).unwrap_err();
        assert_eq!(error.code, "artifact_identity_mismatch");
        assert_eq!(error.stage, "artifact_admission");
        assert!(validate_artifact_pair(&"a".repeat(64), &"b".repeat(64)).is_ok());
    }
    #[test]
    fn path_escape_rejected() {
        assert!(safe_repo_path(Path::new("."), "../w6/x").is_err());
        assert!(safe_repo_path(Path::new("."), "/etc/passwd").is_err());
        assert!(safe_repo_path(Path::new("."), "v26/w6/artifacts/x").is_ok());
    }

    #[test]
    fn fresh_attempt_after_trap_then_duplicate_after_commit() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let digest_a = "7d3b9b9a6163daa512a86e6f1d12361c17e8c83ece913d26b2e391d27894e66c";
        let digest_b = "2c964a42c98c40088938fd8e9fecaea915384b10e21b4bbb102995184eb2ccfb";
        let pin = PinSnapshot {
            pin_id: "freshness-pin".into(),
            provider_fiber: "fiber".into(),
            provider_episode: "episode".into(),
            contract_digest: "1".repeat(64),
            artifact_digest: pin::chain_artifact_set_digest(digest_a, digest_b).unwrap(),
            epoch: 1,
            status: "active".into(),
        };
        let budget = v26_integration_host::model::BudgetContext {
            wall_clock_deadline: i64::MAX,
            fuel_limit: 1_000_000_000,
            guest_memory_limit: 64 * 1024 * 1024,
            table_limit: 1024,
            host_sql_time_limit: 0,
            host_sql_row_limit: 0,
            host_sql_bytes_limit: 0,
            input_bytes_limit: 20 * 1024 * 1024,
            output_bytes_limit: 1024 * 1024,
            compile_time_limit: u64::MAX,
            instantiation_time_limit: 1_000_000,
            serialization_bytes_limit: 100 * 1024 * 1024,
            max_nesting_depth: 0,
        };
        let trapped = ChainRequest {
            case_id: "trap".into(),
            execution_id: "00000000-0000-0000-0000-0000000000f3".into(),
            attempt: 1,
            input_hex: String::new(),
            input: vec![65; 16_777_200],
            body_b_input_override: None,
            artifact_digest_a: digest_a.into(),
            artifact_digest_b: digest_b.into(),
            budget: budget.clone(),
            pin: pin.clone(),
            request_sha256: "0".repeat(64),
        };
        let mut fresh = trapped.clone();
        fresh.case_id = "fresh".into();
        fresh.attempt = 2;
        fresh.input = b"abc".to_vec();
        fresh.input_hex = "616263".into();
        let mut duplicate = fresh.clone();
        duplicate.case_id = "duplicate".into();
        duplicate.attempt = 3;
        let input = BatchInput {
            run_id: Some("fresh-after-trap".into()),
            repo_root: root,
            registry_path: "v26/integration/fixtures/registry.json".into(),
            cases: vec![
                (trapped, pin.clone()),
                (fresh, pin.clone()),
                (duplicate, pin),
            ],
        };
        let response = execute_chain_batch(&input).unwrap();
        assert_eq!(response.cases[0].raw_guest_outcome, "trap");
        assert_eq!(response.cases[0].status, "rejected");
        assert_eq!(response.cases[1].status, "committed");
        assert_eq!(response.cases[1].receipt_observation.effect_count, 1);
        assert_eq!(
            response.cases[2].class.as_deref(),
            Some("duplicate_execution_id")
        );
        assert_eq!(
            response.cases[2].steps.len(),
            0,
            "duplicate must fail before guests"
        );
        assert_eq!(
            response.cases[1].lifecycle.engine_id,
            response.cases[0].lifecycle.engine_id
        );
    }

    /// Deliberately unsafe reuse probe: negative control, never execution authorization.
    #[test]
    fn known_reuse_negative_control_detects_inherited_state() {
        use v26_integration_host::model::hex_decode_lower;
        use w6_host::runtime::{DecodeMode, HostRuntime, PreflightInput};
        use wasmtime::component::Linker;
        use wasmtime::Store;
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let registry = RegistryDocument::read(root.join("v26/integration/fixtures/registry.json"));
        let entries = registry.registry.as_ref().expect("registry parses");
        let entry = entries
            .matches_for_digest("9e2aa3872d641b425413de6a148dced6a642d3e1eac07cb921c07ff329fe80c2")
            .first()
            .copied()
            .expect("W6 freshness artifact");
        let identities: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join(&entry.identities_path)).unwrap())
                .unwrap();
        let identity =
            w6_host::identity::select_identity(&identities, &entry.identity_fixture_id).unwrap();
        let descriptor: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join(&entry.descriptor_path)).unwrap())
                .unwrap();
        let expected: serde_json::Value =
            serde_json::from_slice(&std::fs::read(root.join(&entry.expected_abi_path)).unwrap())
                .unwrap();
        let expected_abi = w6_host::abi::ExpectedAbi::parse(&expected).unwrap();
        let component = std::fs::read(root.join(&entry.component_path)).unwrap();
        let cwasm = std::fs::read(root.join(entry.cwasm_path.as_ref().unwrap())).unwrap();
        let runtime = HostRuntime::new().unwrap();
        let loaded = preflight_component(
            &runtime,
            PreflightInput {
                case_id: "negative_control_not_execution_authorization".into(),
                fixture_id: entry.fixture_id.clone(),
                identity,
                descriptor,
                expected_abi,
                component_bytes: &component,
                cwasm_bytes: Some(&cwasm),
                decode_mode: DecodeMode::CwasmBound,
            },
        );
        assert!(loaded.failure.is_none(), "{:?}", loaded.failure);
        let prepared = loaded.prepared.unwrap();
        let mut store = Store::new(&runtime.engine, ());
        store.set_fuel(500_000_000).unwrap();
        let linker = Linker::<()>::new(&runtime.engine);
        let instance = linker.instantiate(&mut store, &prepared.component).unwrap();
        let func = instance
            .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
            .unwrap();
        let first = func
            .call(&mut store, (hex_decode_lower("6d").unwrap(),))
            .unwrap()
            .0
            .unwrap();
        let second = func
            .call(&mut store, (hex_decode_lower("6d").unwrap(),))
            .unwrap()
            .0
            .unwrap();
        let counter = |bytes: &[u8]| u32::from_le_bytes(bytes[4..8].try_into().unwrap());
        let sentinel = |bytes: &[u8]| u32::from_le_bytes(bytes[8..12].try_into().unwrap());
        assert_eq!(&first[..4], b"FRS1");
        assert_eq!(counter(&first), 0);
        assert_eq!(sentinel(&first), 0x51c17e57);
        assert_eq!(counter(&second), 1, "reuse must expose inherited counter");
        assert_eq!(
            sentinel(&second),
            0x51c17e57u32.rotate_left(5) ^ 0x5a5a5a5a,
            "reuse must expose inherited sentinel"
        );
        assert_ne!(counter(&first), counter(&second));
        assert_ne!(sentinel(&first), sentinel(&second));
    }
}
