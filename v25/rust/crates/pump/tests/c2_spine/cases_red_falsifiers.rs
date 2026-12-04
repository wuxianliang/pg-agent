#![allow(dead_code)]

//! Oracle-directed C2 red falsifiers. These tests intentionally assert the
//! contract behavior before product fixes: a correct product passes them, and
//! an incorrect product fails with the behavioral mismatch.

use crate::fake_pg;
use crate::support::run;
use crate::tool_fixture;

use std::collections::BTreeMap;
use std::fs;
use std::future::Future;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::pin::Pin;
use std::task::{Context, Poll, RawWaker, RawWakerVTable, Waker};

use crate::fake_pg::{CommitAction, FakePg, Operation, ResponsePlan, Script, WireEvent};
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::{ConnectionRole, HostDb, RecoveryReport, gate as db_gate};
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, Stepped};
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, InFlight, ModelBackend, OwnerStop,
    OwnerStopCause, Pump, ResourceKind, StopHandle,
};
use pg_agent_pump::journal::{HostJournal, gate as journal_gate};
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, Registry, sha256_hex};
use pg_agent_pump::types::ExactInteger;
use pg_agent_pump::types::RoundStats;
use pg_agent_pump::worker::validate_recovery;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

const OWNER: &str = "c2-red-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const RUN: &str = "00000000-0000-0000-0000-0000000000aa";
const INSTALL: &str = "00000000-0000-0000-0000-0000000000bb";
const EFFECT_RESOURCE_PREPARE: &str = "81000000-0000-0000-0000-000000000001";
const EFFECT_RESOURCE_RELEASE: &str = "81000000-0000-0000-0000-000000000002";
const EFFECT_RESOURCE_MISMATCH: &str = "81000000-0000-0000-0000-000000000003";
const EFFECT_SETTLE_ERROR: &str = "82000000-0000-0000-0000-000000000001";
const EFFECT_SETTLE_DEFERRED: &str = "82000000-0000-0000-0000-000000000002";
const EFFECT_DUP_FINISH: &str = "83000000-0000-0000-0000-000000000001";
const EFFECT_STARTED_ONLY: &str = "83000000-0000-0000-0000-000000000002";
const EFFECT_PIN_ERROR: &str = "84000000-0000-0000-0000-000000000001";
const EFFECT_COMMIT_UNKNOWN: &str = "85000000-0000-0000-0000-000000000001";
const EFFECT_HOLD_A: &str = "86000000-0000-0000-0000-000000000001";
const EFFECT_HOLD_B: &str = "86000000-0000-0000-0000-000000000002";
const EFFECT_RECOVERY_ORDER: &str = "87000000-0000-0000-0000-000000000001";
const EFFECT_FSYNC_PREPARE: &str = "88000000-0000-0000-0000-000000000001";
const EFFECT_FSYNC_START: &str = "88000000-0000-0000-0000-000000000002";
const EFFECT_FSYNC_FINISH: &str = "88000000-0000-0000-0000-000000000003";
const EFFECT_FSYNC_SETTLEMENT: &str = "88000000-0000-0000-0000-000000000004";
const EFFECT_F5_MODEL_STOP: &str = "89000000-0000-0000-0000-000000000001";
const EFFECT_F5_MODEL_CRASH: &str = "89000000-0000-0000-0000-000000000002";
const EFFECT_F5_TOOL_STOP: &str = "89000000-0000-0000-0000-000000000003";
const EFFECT_F5_TOOL_CRASH: &str = "89000000-0000-0000-0000-000000000004";

const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_red","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"red-ok","reasoning_content":"red reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("red_falsifiers", name)
}

fn cleanup(root: &Path) {
    let _ = fs::remove_dir_all(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("c2_red_json_encode"),
        PythonPolicy::default(),
    )
    .expect("c2_red_json_parse")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    let value = py_json(request);
    let canonical = value.canonical_bytes().expect("c2_red_canonical_request");
    hex(&Sha256::digest(&canonical))
}

fn model_request() -> Value {
    json!({
        "cause": "start",
        "input": {"messages": [{"role": "user", "content": "red falsifier probe"}]},
        "reserve": {"tokens": 10000}
    })
}

fn resource_request(kind: ResourceKind) -> Value {
    json!({
        "install_id": INSTALL,
        "reservation": format!("v24:{}:red-falsifier", kind.as_str())
    })
}

fn read_model_effect(
    effect: &str,
    owner: &str,
    attempt: u64,
    fence: u64,
    request: &Value,
    run_id: Option<&str>,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v": 1,
            "effect": {
                "effect_id": effect,
                "run_id": run_id,
                "scope_id": SCOPE,
                "kind": "model_call",
                "status": "claimed",
                "attempt_no": attempt,
                "fence": fence,
                "claim_owner": owner,
                "lease_until": "2000-01-02T00:00:00+00:00",
                "request": request
            }
        })
        .to_string(),
    )
}

fn read_resource_effect(
    effect: &str,
    owner: &str,
    attempt: u64,
    fence: u64,
    kind: ResourceKind,
    request: &Value,
) -> ResponsePlan {
    ResponsePlan::json(read_resource_claimed_json(
        effect, owner, attempt, fence, kind, request,
    ))
}

fn read_resource_claimed_json(
    effect: &str,
    owner: &str,
    attempt: u64,
    fence: u64,
    kind: ResourceKind,
    request: &Value,
) -> String {
    json!({
        "v": 1,
        "effect": {
            "effect_id": effect,
            "run_id": null,
            "scope_id": SCOPE,
            "kind": kind.as_str(),
            "status": "claimed",
            "attempt_no": attempt,
            "fence": fence,
            "claim_owner": owner,
            "lease_until": "2000-01-02T00:00:00+00:00",
            "request": request
        }
    })
    .to_string()
}

fn read_resource_ready_json(effect: &str, kind: ResourceKind, request: &Value) -> String {
    json!({
        "v": 1,
        "effect": {
            "effect_id": effect,
            "run_id": null,
            "scope_id": SCOPE,
            "kind": kind.as_str(),
            "status": "ready",
            "attempt_no": 1,
            "fence": 1,
            "claim_owner": null,
            "lease_until": null,
            "request": request,
            "outcome": null
        }
    })
    .to_string()
}

fn empty_scope_installs() -> ResponsePlan {
    ResponsePlan::json(json!({"v":1,"items":[],"has_more":false,"next_cursor":null}).to_string())
}

fn run_pins_error() -> ResponsePlan {
    ResponsePlan::json(json!({"v":1,"error":{"code":"run_pins_failed"}}).to_string())
}

fn model_parts(root: &Path) -> ModelOwnerParts {
    ModelOwnerParts {
        config: AdapterConfig {
            credentials_present: true,
            body_byte_ceiling: None,
            timeout_s: 30.0,
        },
        backend: Some(ModelBackend::Fake(FakeTransport::new(
            root,
            FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
        ))),
        secret: Some(Secret::new("c2-red-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner_with_journal(
    fake: &FakePg,
    journal: HostJournal,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2red");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_red_db_connect");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("c2_red_pump_new")
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let journal = HostJournal::open(journal).expect("c2_red_journal_open");
    connect_owner_with_journal(fake, journal, model).await
}

async fn connect_owner_with_recovery_nonce(
    fake: &FakePg,
    journal: &Path,
    recovery_nonce: Option<u32>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2red");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_red_db_connect");
    let journal = HostJournal::open(journal).expect("c2_red_journal_open");
    Pump::try_new_with_recovery_nonce(
        db,
        journal,
        None,
        None,
        PythonPolicy::default(),
        recovery_nonce,
    )
    .expect("c2_red_pump_new")
}

async fn connect_owner_with_registry(
    fake: &FakePg,
    journal: &Path,
    registry: Registry,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2red");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_red_db_connect");
    let journal = HostJournal::open(journal).expect("c2_red_journal_open");
    Pump::try_new(db, journal, None, Some(registry), PythonPolicy::default())
        .expect("c2_red_pump_new")
}

async fn connect_owner_with_model_and_registry(
    fake: &FakePg,
    journal: &Path,
    model: ModelOwnerParts,
    registry: Registry,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2red");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_red_db_connect");
    let journal = HostJournal::open(journal).expect("c2_red_journal_open");
    Pump::try_new(
        db,
        journal,
        Some(model),
        Some(registry),
        PythonPolicy::default(),
    )
    .expect("c2_red_pump_new")
}

async fn claim_effect(
    pump: Pump<Idle>,
    effect: &str,
    kind: EffectKind,
    resource_kind: Option<ResourceKind>,
) -> Result<(Pump<Idle>, pg_agent_pump::dispatch::owner::ClaimedEffect), OwnerStop> {
    let (pump, outcome) = pump
        .claim_and_reread(ClaimSelection {
            effect_id: effect.to_owned(),
            kind,
            adapter_timeout_s: Some(30.0),
            resource_kind,
        })
        .await?;
    match outcome {
        ClaimOutcome::Claimed(claimed) => Ok((pump, claimed)),
        ClaimOutcome::Conflict => panic!("c2_red_claim_conflict"),
    }
}

async fn claim_model(
    pump: Pump<Idle>,
    effect: &str,
) -> (Pump<Idle>, pg_agent_pump::dispatch::owner::ClaimedEffect) {
    claim_effect(pump, effect, EffectKind::Model, None)
        .await
        .expect("c2_red_claim_model")
}

fn seed_model_finish(journal: &Path, effect: &str, attempt: u64, fence: u64, request: &Value) {
    let claim = json!({"attempt": attempt, "fence": fence, "owner": OWNER});
    let result = json!({
        "final": {"text": "seeded red result"},
        "usage": {"tokens": 5, "wall_ms": 0}
    });
    let outcome = json!({
        "v": 1,
        "class": "success",
        "claim": claim,
        "body": {"kind": "model_call", "result": result}
    });
    let payload = json!({
        "kind": "model_call",
        "request": request,
        "claim": claim,
        "outcome": outcome,
        "http_status": 200,
        "raw_response_base64": "",
        "wall_ms": 0,
        "mapping": result,
        "assistant_message": null,
        "tool_calls": null,
        "reason": null
    });
    let mut seeded = HostJournal::open(journal).expect("c2_red_seed_open");
    seeded
        .append(
            "dispatch_finished",
            effect,
            &request_digest(request),
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("c2_red_seed_finish");
    seeded.close().expect("c2_red_seed_close");
}

fn seed_model_dispatch_started(
    journal: &Path,
    effect: &str,
    attempt: u64,
    fence: u64,
    request: &Value,
) {
    let claim = json!({"attempt": attempt, "fence": fence, "owner": OWNER});
    let payload = json!({
        "kind": "model_call",
        "request": request,
        "claim": claim,
        "prepared": {"model": "deepseek-flash", "seeded": true}
    });
    let mut seeded = HostJournal::open(journal).expect("c2_red_seed_open");
    seeded
        .append(
            "dispatch_started",
            effect,
            &request_digest(request),
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("c2_red_seed_started");
    seeded.close().expect("c2_red_seed_close");
}

fn seed_resource_finish(
    journal: &Path,
    effect: &str,
    kind: ResourceKind,
    attempt: u64,
    fence: u64,
    request: &Value,
) {
    let claim = json!({"attempt": attempt, "fence": fence, "owner": OWNER});
    let result = json!({"v":1,"prepared":true});
    let outcome = json!({
        "v": 1,
        "class": "success",
        "claim": claim,
        "body": {"kind": kind.as_str(), "result": result}
    });
    let payload = json!({
        "kind": kind.as_str(),
        "request": request,
        "claim": claim,
        "outcome": outcome,
        "resource_result": result,
        "reason": null
    });
    let mut seeded = HostJournal::open(journal).expect("c2_red_seed_resource_open");
    seeded
        .append(
            "dispatch_finished",
            effect,
            &request_digest(request),
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("c2_red_seed_resource_finish");
    seeded.close().expect("c2_red_seed_resource_close");
}

fn journal_records(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("c2_red_journal_read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("c2_red_journal_json"))
        .collect()
}

fn effect_records(records: &[Value], effect: &str) -> Vec<Value> {
    records
        .iter()
        .filter(|record| record["effect_id"].as_str() == Some(effect))
        .cloned()
        .collect()
}

fn event_types(records: &[Value]) -> Vec<String> {
    records
        .iter()
        .map(|record| {
            record["event_type"]
                .as_str()
                .expect("c2_red_event_type")
                .to_owned()
        })
        .collect()
}

fn extended_events(
    observation: &fake_pg::Observation,
) -> Vec<(usize, Operation, Vec<Option<String>>)> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                index,
                operation,
                params,
                ..
            } => Some((*index, *operation, params.clone())),
            _ => None,
        })
        .collect()
}

fn operation_counts(observation: &fake_pg::Observation) -> BTreeMap<Operation, usize> {
    let mut counts = BTreeMap::new();
    for (_, operation, _) in extended_events(observation) {
        *counts.entry(operation).or_insert(0) += 1;
    }
    counts
}

fn operation_count(observation: &fake_pg::Observation, wanted: Operation) -> usize {
    operation_counts(observation)
        .get(&wanted)
        .copied()
        .unwrap_or(0)
}

fn non_identity_operations(observation: &fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(_, operation, _)| operation)
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn settle_body(observation: &fake_pg::Observation) -> String {
    // Callers only invoke this after asserting that exactly one settle exists.
    let events = extended_events(observation);
    let event = events
        .iter()
        .find(|(_, operation, _)| *operation == Operation::Settle)
        .expect("c2_red_settle_event");
    event.2[1].clone().expect("c2_red_settle_body")
}

fn decode_embedded_str(text: &str) -> Option<Value> {
    let decoded = serde_json::from_str::<Value>(text).ok()?;
    match decoded {
        Value::Object(_) | Value::Array(_) => Some(decode_embedded_json(&decoded)),
        Value::String(inner) => decode_embedded_str(&inner),
        _ => None,
    }
}

fn decode_embedded_json(value: &Value) -> Value {
    match value {
        Value::String(text) => decode_embedded_str(text).unwrap_or_else(|| value.clone()),
        Value::Array(items) => Value::Array(items.iter().map(decode_embedded_json).collect()),
        Value::Object(fields) => Value::Object(
            fields
                .iter()
                .map(|(key, value)| (key.clone(), decode_embedded_json(value)))
                .collect(),
        ),
        _ => value.clone(),
    }
}

fn semantic_json(source: &str) -> Value {
    let value = serde_json::from_str::<Value>(source).expect("c2_red_semantic_json");
    decode_embedded_json(&value)
}

fn has_integer_field(value: &Value, wanted_key: &str, wanted: u64) -> bool {
    match value {
        Value::Object(fields) => fields.iter().any(|(key, value)| {
            (key == wanted_key && value.as_u64() == Some(wanted))
                || has_integer_field(value, wanted_key, wanted)
        }),
        Value::Array(items) => items
            .iter()
            .any(|value| has_integer_field(value, wanted_key, wanted)),
        _ => false,
    }
}

fn child_dir_count(root: &Path) -> usize {
    match fs::read_dir(root) {
        Ok(entries) => entries
            .filter_map(Result::ok)
            .filter(|entry| {
                entry
                    .file_name()
                    .to_str()
                    .is_some_and(|name| name.starts_with("child-"))
            })
            .count(),
        Err(_) => 0,
    }
}

fn success_model_script(effect: &str, request: &Value, settle: ResponsePlan) -> Script {
    Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, request, None),
        )
        .on(Operation::Settle, settle)
}

fn assert_resource_failure_shape(
    journal: &Path,
    observation: &fake_pg::Observation,
    effect: &str,
    kind: ResourceKind,
    started: bool,
    expected_reason: &str,
) {
    let records = effect_records(&journal_records(journal), effect);
    let types = event_types(&records);
    let expected_types = if started {
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed",
        ]
    } else {
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed",
        ]
    };
    assert_eq!(
        types, expected_types,
        "resource failure must preserve the started/pre-start journal boundary"
    );
    for record in &records {
        assert_eq!(record["claim"]["attempt"].as_u64(), Some(1));
        assert_eq!(record["claim"]["fence"].as_u64(), Some(1));
        assert_eq!(record["claim"]["owner"].as_str(), Some(OWNER));
    }
    let prepared = records
        .iter()
        .find(|record| record["event_type"] == "effect_prepared")
        .expect("resource effect_prepared");
    if !started {
        assert_eq!(
            prepared["payload"]["local_failure"]["code"].as_str(),
            Some(expected_reason),
            "pre-start resource NoIo must preserve the exact local failure code"
        );
    }
    let finish = records
        .iter()
        .find(|record| record["event_type"] == "dispatch_finished")
        .expect("resource dispatch_finished");
    if started {
        assert!(
            finish["payload"].get("no_io").is_none(),
            "post-started resource failure must use the ordinary finished shape"
        );
    } else {
        assert_eq!(
            finish["payload"]["no_io"].as_bool(),
            Some(true),
            "pre-start resource failure must use durable NoIo"
        );
    }
    assert_eq!(
        finish["payload"]["kind"].as_str(),
        Some(kind.as_str()),
        "dispatch_finished top-level resource kind"
    );
    assert_eq!(
        finish["payload"]["outcome"]["class"].as_str(),
        Some("failure"),
        "adapter-absent resource outcome class"
    );
    assert_eq!(
        finish["payload"]["outcome"]["body"]["kind"].as_str(),
        Some(kind.as_str()),
        "outcome body resource kind"
    );
    let result = &finish["payload"]["outcome"]["body"]["result"];
    let flag = match kind {
        ResourceKind::HostPrepare => "prepared",
        ResourceKind::HostRelease => "released",
        ResourceKind::InspectResource => "observed",
    };
    if kind == ResourceKind::InspectResource {
        assert_eq!(result[flag].as_str(), Some("unknown"));
    } else {
        assert_eq!(result[flag].as_bool(), Some(false));
        assert!(
            result.get("observed").is_none(),
            "host prepare/release failure must not be inspect-shaped: {result}"
        );
    }
    assert_eq!(
        result["reason"].as_str(),
        Some(expected_reason),
        "resource failure shape must carry the exact classified reason: {result}"
    );
    assert_eq!(operation_count(observation, Operation::Settle), 1);
    let body_source = settle_body(observation);
    let body = semantic_json(&body_source);
    assert_eq!(
        body["class"].as_str(),
        Some("failure"),
        "settle wire class must be failure: {body_source}"
    );
    assert_eq!(
        body["body"]["kind"].as_str(),
        Some(kind.as_str()),
        "settle wire kind must be the DB resource kind: {body_source}"
    );
    if kind != ResourceKind::InspectResource {
        assert_eq!(
            body["body"]["result"][flag].as_bool(),
            Some(false),
            "settle wire result must be failure-shaped: {body_source}"
        );
    }
}

fn resource_adapter_absent_case(effect: &str, kind: ResourceKind) {
    let root = scratch(kind.as_str());
    let journal = journal_path(&root);
    let request = resource_request(kind);
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_resource_effect(effect, OWNER, 1, 1, kind, &request),
        )
        .on(
            Operation::ReadEffect,
            read_resource_effect(effect, OWNER, 1, 1, kind, &request),
        )
        .on(Operation::ReadOther, empty_scope_installs())
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "failed"),
        );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, claimed) = claim_effect(pump, effect, EffectKind::Resource, Some(kind))
            .await
            .expect("c2_red_resource_claim");
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("c2_red_resource_prepare");
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("c2_red_resource_finish");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    assert_resource_failure_shape(&journal, &observation, effect, kind, false, "not_in_m1_c2");
    cleanup(&root);
}
fn resource_host_prepare_adapter_absent_preserves_kind_and_failure_shape() {
    resource_adapter_absent_case(EFFECT_RESOURCE_PREPARE, ResourceKind::HostPrepare);
}
fn resource_host_release_adapter_absent_preserves_kind_and_failure_shape() {
    resource_adapter_absent_case(EFFECT_RESOURCE_RELEASE, ResourceKind::HostRelease);
}
fn resource_selection_kind_mismatch_uses_db_kind_not_selection() {
    let root = scratch("resource-mismatch");
    let journal = journal_path(&root);
    let db_kind = ResourceKind::HostRelease;
    let request = resource_request(db_kind);
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_resource_effect(EFFECT_RESOURCE_MISMATCH, OWNER, 1, 1, db_kind, &request),
        )
        .on(
            Operation::ReadEffect,
            read_resource_effect(EFFECT_RESOURCE_MISMATCH, OWNER, 1, 1, db_kind, &request),
        )
        .on(Operation::ReadOther, empty_scope_installs())
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_RESOURCE_MISMATCH, "failed"),
        );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, claimed) = claim_effect(
            pump,
            EFFECT_RESOURCE_MISMATCH,
            EffectKind::Resource,
            Some(ResourceKind::HostPrepare),
        )
        .await
        .expect("c2_red_mismatch_claim");
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("c2_red_mismatch_prepare");
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("c2_red_mismatch_finish");
        drop(pump);
        fake.observation()
    });
    assert_resource_failure_shape(
        &journal,
        &observation,
        EFFECT_RESOURCE_MISMATCH,
        db_kind,
        false,
        "not_in_m1_c2",
    );
    cleanup(&root);
}

fn settle_envelope_case(effect: &str, response: ResponsePlan) {
    let root = scratch("settle-envelope");
    let journal = journal_path(&root);
    let request = model_request();
    let script = success_model_script(effect, &request, response);
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_prepare_noio");
        assert!(prepared.is_no_io());
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("settle domain/non-committed envelope must leave a normal pending settlement");
        assert_eq!(pump.core().stats().executed.decimal(), "1");
        assert_eq!(
            pump.core().stats().settled.decimal(),
            "0",
            "a non-committed settle envelope must not be counted as settled"
        );
        drop(pump);
    });
    let types = event_types(&effect_records(&journal_records(&journal), effect));
    assert!(
        !types.iter().any(|event| event == "settlement_committed"),
        "non-committed settle envelope must not be journaled as committed: {types:?}"
    );
    cleanup(&root);
}
fn settle_error_envelope_is_not_journaled_or_counted_as_committed() {
    settle_envelope_case(
        EFFECT_SETTLE_ERROR,
        ResponsePlan::json(json!({"v":1,"error":{"code":"stale_claim","detail":{}}}).to_string()),
    );
}
fn settle_non_committed_envelope_is_not_journaled_or_counted_as_committed() {
    let effect = EFFECT_SETTLE_DEFERRED;
    let root = scratch("settle-envelope");
    let journal = journal_path(&root);
    let request = model_request();
    let response = ResponsePlan::json(
        json!({
            "v":1,
            "disposition":"deferred",
            "effect_id":effect,
            "emitted":[],
            "revision":0,
            "claim":null
        })
        .to_string(),
    );
    let script = success_model_script(effect, &request, response);
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_prepare_noio");
        assert!(prepared.is_no_io());
        let stop = match pump.run_prepared(prepared).await {
            Ok(_) => panic!("unknown settle disposition must fail closed"),
            Err(stop) => stop,
        };
        assert_eq!(stop.cause, OwnerStopCause::InvariantViolation);
        assert!(stop.debt_ids.contains(effect));
        assert_eq!(stop.partial_stats.executed.decimal(), "1");
        assert_eq!(stop.partial_stats.settled.decimal(), "0");
    });
    let types = event_types(&effect_records(&journal_records(&journal), effect));
    assert!(
        !types.iter().any(|event| event == "settlement_committed"),
        "unknown settle disposition must not be journaled as committed: {types:?}"
    );
    cleanup(&root);
}
fn preseeded_dispatch_finished_reconciles_without_second_execution_or_start() {
    let root = scratch("preseeded-finish");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    seed_model_finish(&journal, EFFECT_DUP_FINISH, 1, 1, &request);
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_DUP_FINISH, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_DUP_FINISH, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_DUP_FINISH, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_DUP_FINISH, "succeeded"),
        );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, EFFECT_DUP_FINISH).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_dup_prepare");
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("c2_red_dup_finish_reconcile");
        assert_eq!(pump.core().stats().executed.decimal(), "0");
        assert_eq!(pump.core().stats().reconciled.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    assert_eq!(
        child_dir_count(&transport_root),
        0,
        "preseeded dispatch_finished must reconcile without any provider transport call"
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    let records = effect_records(&journal_records(&journal), EFFECT_DUP_FINISH);
    let types = event_types(&records);
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        0,
        "no dispatch_started may be added when a finish is already durable: {types:?}"
    );
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_finished")
            .count(),
        1
    );
    cleanup(&root);
}
fn preseeded_dispatch_started_only_records_debt_without_reexecution() {
    let root = scratch("started-only");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_STARTED_ONLY, 1, 1, &request);
    let script = success_model_script(
        EFFECT_STARTED_ONLY,
        &request,
        Script::settle_committed(EFFECT_STARTED_ONLY, "succeeded"),
    );
    let (observation, stop) = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, EFFECT_STARTED_ONLY).await;
        let stop = match pump.prepare_effect(claimed) {
            Err(stop) => Some(stop),
            Ok((pump, prepared)) => match pump.run_prepared(prepared).await {
                Err(stop) => Some(stop),
                Ok(_) => None,
            },
        };
        (fake.observation(), stop)
    });
    assert_eq!(
        child_dir_count(&transport_root),
        0,
        "started-without-finished must not re-enter provider transport"
    );
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        0,
        "no outcome exists to settle for started-without-finished"
    );
    let records = effect_records(&journal_records(&journal), EFFECT_STARTED_ONLY);
    let types = event_types(&records);
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        1,
        "a second dispatch_started must not be appended: {types:?}"
    );
    let stop = stop.expect("started-without-finished must produce OwnerStop carrying debt");
    assert!(
        stop.debt_ids.contains(EFFECT_STARTED_ONLY),
        " OwnerStop must carry the exact in-flight effect debt, got {:?}",
        stop.debt_ids
    );
    cleanup(&root);
}
fn run_pins_error_never_sends_a_silently_toolless_model_request() {
    let root = scratch("pins-error");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_PIN_ERROR, OWNER, 1, 1, &request, Some(RUN)),
        )
        .on(Operation::ReadOther, run_pins_error())
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_PIN_ERROR, OWNER, 1, 1, &request, Some(RUN)),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_PIN_ERROR, "failed"),
        );
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        match claim_effect(pump, EFFECT_PIN_ERROR, EffectKind::Model, None).await {
            Err(_) => {}
            Ok((pump, claimed)) => {
                if let Ok((pump, prepared)) = pump.prepare_effect(claimed) {
                    let _ = pump.run_prepared(prepared).await;
                }
            }
        }
    });
    assert_eq!(
        child_dir_count(&transport_root),
        0,
        "run-pins read failure must not be converted into a silent toolless provider send"
    );
    let types = event_types(&effect_records(
        &journal_records(&journal),
        EFFECT_PIN_ERROR,
    ));
    assert!(
        !types.iter().any(|event| event == "dispatch_started"),
        "run-pins failure must stop before dispatch_started or become NoIo: {types:?}"
    );
    cleanup(&root);
}
fn validate_recovery_does_not_own_c3_pending_skipped_or_idle_fields() {
    let mut stats = RoundStats::default();
    stats.skipped = 7.into();
    stats.idle = false;
    stats.pending_work = false;
    let before = stats.clone();
    let report = RecoveryReport {
        applied: 1,
        skipped: 2,
        manual_debt: 3.into(),
        has_more: false,
    };
    let validation = validate_recovery(&report, &mut stats).expect("valid recovery report");
    assert_eq!(validation.manual_debt, 3.into());
    assert_eq!(
        stats.skipped, before.skipped,
        "validate_recovery must not own skipped"
    );
    assert_eq!(
        stats.idle, before.idle,
        "validate_recovery must not own idle"
    );
    assert_eq!(
        stats.pending_work, before.pending_work,
        "validate_recovery must not manufacture pending_work from manual_debt"
    );
}
fn recover_once_manual_debt_does_not_fabricate_binding_gap_or_pending_work() {
    let root = scratch("recovery-manual-debt");
    let journal = journal_path(&root);
    let script = Script::new().on(
        Operation::Recover,
        Script::recovery_report(SCOPE, json!([]), json!([]), 2, false),
    );
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("c2_red_manual_debt_recovery");
        assert_eq!(validation.manual_debt, 2.into());
        assert!(
            pump.core().stats().manual_debt_ids.is_empty(),
            "manual debt count does not expose effect ids; no binding_gap id may be fabricated: {:?}",
            pump.core().stats().manual_debt_ids
        );
        assert!(!pump.core().stats().pending_work);
        assert_eq!(pump.core().stats().skipped.decimal(), "0");
        assert!(pump.core().stats().idle);
    });
    cleanup(&root);
}
fn settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey() {
    let root = scratch("commit-unknown");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_model_script(
        EFFECT_COMMIT_UNKNOWN,
        &request,
        Script::settle_committed(EFFECT_COMMIT_UNKNOWN, "succeeded"),
    );
    let (observation, stop) = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, EFFECT_COMMIT_UNKNOWN).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_commit_prepare");
        fake.arm_commit(CommitAction::CloseAfterCommandComplete);
        let stop = match pump.run_prepared(prepared).await {
            Ok(_) => panic!("settle commit uncertainty must stop the owner"),
            Err(stop) => stop,
        };
        (fake.observation(), stop)
    });
    assert_eq!(stop.cause, OwnerStopCause::ProtocolUnknown);
    assert_eq!(
        stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
        vec![EFFECT_COMMIT_UNKNOWN.to_owned()]
    );
    assert_eq!(stop.partial_stats.settled.decimal(), "0");
    assert_eq!(operation_count(&observation, Operation::Claim), 1);
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    let body_source = settle_body(&observation);
    let body = semantic_json(&body_source);
    assert_eq!(body["claim"]["attempt"].as_u64(), Some(1));
    assert_eq!(body["claim"]["fence"].as_u64(), Some(1));
    assert_eq!(body["claim"]["owner"].as_str(), Some(OWNER));
    assert!(
        !has_integer_field(&body, "attempt", 2),
        "settle must not be re-keyed: {body_source}"
    );
    assert!(observation.events.iter().any(|event| matches!(
        event,
        WireEvent::CommitInjected {
            action: CommitAction::CloseAfterCommandComplete,
            ..
        }
    )));
    let types = event_types(&effect_records(
        &journal_records(&journal),
        EFFECT_COMMIT_UNKNOWN,
    ));
    assert!(!types.iter().any(|event| event == "settlement_committed"));
    cleanup(&root);
}

fn noop_raw_waker() -> RawWaker {
    unsafe fn clone(_: *const ()) -> RawWaker {
        noop_raw_waker()
    }
    unsafe fn wake(_: *const ()) {}
    unsafe fn wake_by_ref(_: *const ()) {}
    unsafe fn drop(_: *const ()) {}
    static VTABLE: RawWakerVTable = RawWakerVTable::new(clone, wake, wake_by_ref, drop);
    RawWaker::new(std::ptr::null(), &VTABLE)
}

fn noop_waker() -> Waker {
    unsafe { Waker::from_raw(noop_raw_waker()) }
}

enum Driven<T> {
    Completed(T),
    Barrier,
    TimedOut,
}

async fn drive_until_completion_barrier<F: Future>(
    mut future: Pin<&mut F>,
    controller: &db_gate::Controller,
) -> Driven<F::Output> {
    let waker = noop_waker();
    let mut context = Context::from_waker(&waker);
    for _ in 0..10_000 {
        if controller.barrier() == Some("completion") {
            return Driven::Barrier;
        }
        if let Poll::Ready(output) = future.as_mut().poll(&mut context) {
            return Driven::Completed(output);
        }
        tokio::task::yield_now().await;
    }
    Driven::TimedOut
}

fn hold_script(effect: &str, request: &Value) -> Script {
    Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_resource_effect(effect, OWNER, 1, 1, ResourceKind::HostPrepare, request),
        )
        .on(
            Operation::ReadEffect,
            read_resource_effect(effect, OWNER, 1, 1, ResourceKind::HostPrepare, request),
        )
        .on(Operation::ReadOther, empty_scope_installs())
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "unknown"),
        )
}

fn seeded_parent_terminal_read() -> ResponsePlan {
    let request = json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"seed c2 tool parent"}]},
        "reserve":{"tokens":10000}
    });
    let claim = json!({"attempt":1,"fence":1,"owner":OWNER});
    let result = json!({
        "final":{"text":"seeded parent finish"},
        "usage":{"tokens":5,"wall_ms":0}
    });
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":tool_fixture::PARENT_EFFECT,
                "run_id":tool_fixture::RUN,
                "scope_id":SCOPE,
                "kind":"model_call",
                "status":"succeeded",
                "outcome":{
                    "v":1,
                    "class":"success",
                    "claim":claim,
                    "body":{"kind":"model_call","result":result}
                },
                "request":request
            }
        })
        .to_string(),
    )
}

fn tool_hold_script(
    fixture: &tool_fixture::ApprovedFixture,
    effect: &str,
    request: &Value,
) -> Script {
    let row = tool_effect_row(effect, request.clone(), "2000-01-01T00:00:30+00:00").to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        )
}

async fn controlled_pump(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
    registry: Option<Registry>,
) -> (Pump<Idle>, db_gate::Controller) {
    let dsn = fake.dsn("c2red");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_red_db_connect");
    let service = db_gate::controller(&db, ConnectionRole::Service);
    let journal_obj = HostJournal::open(journal).expect("c2_red_journal_open");
    let pump = Pump::try_new(db, journal_obj, model, registry, PythonPolicy::default())
        .expect("c2_red_controlled_pump");
    (pump, service)
}
fn completion_hold_a_commit_acknowledged_before_idle_proof_then_releases() {
    let root = scratch("hold-a");
    let journal = journal_path(&root);
    tool_fixture::seed_parent_finish(&journal, OWNER);
    let fixture = tool_fixture::capture_fixture(
        "hold-a-tool",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let request = fixture.tool_request();
    let registry = fixture.registry();
    let script = tool_hold_script(&fixture, EFFECT_HOLD_A, &request);
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let (pump, service) = controlled_pump(&fake, &journal, None, Some(registry)).await;
        let (pump, claimed) = claim_effect(pump, EFFECT_HOLD_A, EffectKind::Tool, None)
            .await
            .expect("c2_red_hold_claim");
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_hold_prepare");
        service.fault(db_gate::Fault::HoldCompletion(true));
        let mut running = Box::pin(pump.run_prepared(prepared));
        match drive_until_completion_barrier(running.as_mut(), &service).await {
            Driven::Completed(_) => {
                panic!("owner completed while service COMMIT completion was held")
            }
            Driven::Barrier => {}
            Driven::TimedOut => panic!("service never reached the held COMMIT completion boundary"),
        }
        assert_eq!(operation_count(&fake.observation(), Operation::Settle), 1);
        let before = event_types(&effect_records(&journal_records(&journal), EFFECT_HOLD_A));
        assert!(before.iter().any(|event| event == "dispatch_finished"));
        assert!(
            !before.iter().any(|event| event == "settlement_committed"),
            "settlement must not be recorded before the post-COMMIT IDLE proof: {before:?}"
        );
        service.fault(db_gate::Fault::HoldCompletion(false));
        let pump = running.await.expect("held owner must finish after release");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        let after = event_types(&effect_records(&journal_records(&journal), EFFECT_HOLD_A));
        assert!(after.iter().any(|event| event == "settlement_committed"));
        assert_eq!(operation_count(&fake.observation(), Operation::Settle), 1);
    });
    cleanup(&root);
}
fn completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle() {
    let root = scratch("hold-b");
    let journal = journal_path(&root);
    tool_fixture::seed_parent_finish(&journal, OWNER);
    let fixture = tool_fixture::capture_fixture(
        "hold-b-tool",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let request = fixture.tool_request();
    let registry = fixture.registry();
    let script = tool_hold_script(&fixture, EFFECT_HOLD_B, &request)
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(Operation::ReadEffect, seeded_parent_terminal_read())
        .on(
            Operation::ReadEffect,
            ResponsePlan::terminal_from_settle(
                EFFECT_HOLD_B,
                SCOPE,
                Some(RUN.to_owned()),
                "tool_call",
                &request,
            ),
        );
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let (pump, service) = controlled_pump(&fake, &journal, None, Some(registry)).await;
        let (pump, claimed) = claim_effect(pump, EFFECT_HOLD_B, EffectKind::Tool, None)
            .await
            .expect("c2_red_hold_b_claim");
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_red_hold_b_prepare");
        service.fault(db_gate::Fault::HoldCompletion(true));
        let mut running = Box::pin(pump.run_prepared(prepared));
        match drive_until_completion_barrier(running.as_mut(), &service).await {
            Driven::Completed(_) => {
                panic!("owner completed while service COMMIT completion was held")
            }
            Driven::Barrier => {}
            Driven::TimedOut => panic!("service never reached the held COMMIT completion boundary"),
        }
        let settles_before_drop = operation_count(&fake.observation(), Operation::Settle);
        assert_eq!(settles_before_drop, 1);
        assert!(
            !event_types(&effect_records(&journal_records(&journal), EFFECT_HOLD_B))
                .iter()
                .any(|event| event == "settlement_committed")
        );
        drop(running);

        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = match pump.recover_once(SCOPE).await {
            Ok(recovered) => recovered,
            Err(stop) => panic!(
                "completion-held committed settle must reconcile on recovery: {stop:?}; operations={:?}; events={:?}",
                non_identity_operations(&fake.observation()),
                fake.observation().events
            ),
        };
        assert_eq!(validation.commands.decimal(), "1");
        drop(pump);
        assert_eq!(
            operation_count(&fake.observation(), Operation::Settle),
            settles_before_drop,
            "recovery must not emit a second settle RPC for an already committed original settle"
        );
        let records = effect_records(&journal_records(&journal), EFFECT_HOLD_B);
        let settlement = records
            .iter()
            .find(|record| record["event_type"] == "settlement_committed")
            .expect("recovery must close the pending settlement locally");
        let observation = fake.observation();
        let body = settle_body(&observation);
        assert_eq!(
            settlement["payload"]["conflict"].as_bool(),
            Some(false),
            "terminal outcome equality mismatch; settle body={body}; settlement={}",
            settlement["payload"]
        );
        assert_eq!(
            settlement["payload"]["reason"].as_str(),
            Some("database_terminal")
        );
    });
    cleanup(&root);
}

fn journal_append_failure_case(
    effect: &str,
    gate_operation: &'static str,
    occurrence: usize,
    stage: &str,
    expect_debt: bool,
) {
    let root = scratch(&format!("journal-{gate_operation}-{occurrence}"));
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_model_script(
        effect,
        &request,
        Script::settle_committed(effect, "succeeded"),
    );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let probe = journal_gate::Probe::new();
        probe
            .inject(gate_operation, occurrence, journal_gate::Action::Fail)
            .expect("c2_red_append_inject");
        let journal_obj = journal_gate::open(&journal, probe).expect("c2_red_gate_journal_open");
        let pump =
            connect_owner_with_journal(&fake, journal_obj, Some(model_parts(&transport_root)))
                .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let stop = match pump.prepare_effect(claimed) {
            Err(stop) => stop,
            Ok((pump, prepared)) => match pump.run_prepared(prepared).await {
                Err(stop) => stop,
                Ok(_) => panic!("append_fsync failure must stop the owner"),
            },
        };
        assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
        let expected_debt = if expect_debt {
            vec![effect.to_owned()]
        } else {
            Vec::new()
        };
        assert_eq!(
            stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
            expected_debt
        );
        fake.observation()
    });
    let expected_children = usize::from(matches!(stage, "finish" | "settlement"));
    assert_eq!(child_dir_count(&transport_root), expected_children);
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        usize::from(stage == "settlement")
    );
    let expected_ops = match stage {
        "prepare" | "start" | "finish" => vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
        ],
        "settlement" => vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle,
        ],
        _ => panic!("unknown fsync stage {stage}"),
    };
    assert_eq!(non_identity_operations(&observation), expected_ops);
    cleanup(&root);
}
fn journal_append_fsync_failure_effect_prepared_stops_before_external_io() {
    journal_append_failure_case(EFFECT_FSYNC_PREPARE, "append_fsync", 1, "prepare", false);
}
fn journal_append_fsync_failure_dispatch_started_conserves_unknown_debt() {
    journal_append_failure_case(EFFECT_FSYNC_START, "append_fsync", 2, "start", true);
}
fn journal_append_fsync_failure_dispatch_finished_conserves_debt_before_settle() {
    journal_append_failure_case(EFFECT_FSYNC_FINISH, "append_fsync", 3, "finish", true);
}
fn journal_append_fsync_failure_settlement_committed_follows_successful_settle() {
    journal_append_failure_case(
        EFFECT_FSYNC_SETTLEMENT,
        "append_fsync",
        4,
        "settlement",
        false,
    );
}
fn journal_append_write_failure_effect_prepared_stops_before_external_io() {
    journal_append_failure_case(
        "88000000-0000-0000-0000-000000000011",
        "write",
        1,
        "prepare",
        false,
    );
}
fn journal_append_write_failure_dispatch_started_conserves_unknown_debt() {
    journal_append_failure_case(
        "88000000-0000-0000-0000-000000000012",
        "write",
        2,
        "start",
        true,
    );
}
fn journal_append_write_failure_dispatch_finished_conserves_debt_before_settle() {
    journal_append_failure_case(
        "88000000-0000-0000-0000-000000000013",
        "write",
        3,
        "finish",
        true,
    );
}
fn journal_append_write_failure_settlement_committed_follows_successful_settle() {
    journal_append_failure_case(
        "88000000-0000-0000-0000-000000000014",
        "write",
        4,
        "settlement",
        false,
    );
}

fn reconcile_settlement_append_failure_case(gate_operation: &'static str) {
    let root = scratch(&format!("reconcile-{gate_operation}"));
    let journal = journal_path(&root);
    let effect = "89000000-0000-0000-0000-000000000001";
    let request = model_request();
    seed_model_finish(&journal, effect, 1, 1, &request);
    let script = Script::new()
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let probe = journal_gate::Probe::new();
        probe
            .inject(gate_operation, 1, journal_gate::Action::Fail)
            .expect("c2_red_reconcile_append_inject");
        let journal_obj = journal_gate::open(&journal, probe).expect("c2_red_gate_journal_open");
        let pump = connect_owner_with_journal(&fake, journal_obj, None).await;
        let stop = match pump.recover_once(SCOPE).await {
            Ok(_) => panic!("reconcile settlement append failure must stop the owner"),
            Err(stop) => stop,
        };
        assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
        assert!(
            stop.debt_ids.is_empty(),
            "the settle RPC committed before the reconcile append; DB-terminal evidence is not owner debt: {:?}",
            stop.debt_ids
        );
        fake.observation()
    });
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    cleanup(&root);
}
fn journal_append_write_failure_reconcile_settlement_follows_successful_settle() {
    reconcile_settlement_append_failure_case("write");
}
fn journal_append_fsync_failure_reconcile_settlement_follows_successful_settle() {
    reconcile_settlement_append_failure_case("append_fsync");
}

fn reconcile_conflict_append_failure_case(gate_operation: &'static str) {
    let root = scratch(&format!("reconcile-conflict-{gate_operation}"));
    let journal = journal_path(&root);
    let effect = "89000000-0000-0000-0000-000000000002";
    let request = model_request();
    seed_model_finish(&journal, effect, 1, 1, &request);
    let terminal_outcome = json!({
        "v":1,
        "class":"success",
        "claim":{"attempt":1,"fence":1,"owner":OWNER},
        "body":{
            "kind":"model_call",
            "result":{"final":{"text":"database diverged"},"usage":{"tokens":5,"wall_ms":0}}
        }
    });
    let terminal_read = ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":null,
                "scope_id":SCOPE,
                "kind":"model_call",
                "status":"succeeded",
                "outcome":terminal_outcome,
                "request":request
            }
        })
        .to_string(),
    );
    let script = Script::new()
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(Operation::ReadEffect, terminal_read);
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let probe = journal_gate::Probe::new();
        probe
            .inject(gate_operation, 1, journal_gate::Action::Fail)
            .expect("c2_red_conflict_append_inject");
        let journal_obj = journal_gate::open(&journal, probe).expect("c2_red_gate_journal_open");
        let pump = connect_owner_with_journal(&fake, journal_obj, None).await;
        let stop = match pump.recover_once(SCOPE).await {
            Ok(_) => panic!("reconcile conflict append failure must stop the owner"),
            Err(stop) => stop,
        };
        assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
        assert!(
            stop.debt_ids.is_empty(),
            "a terminal database outcome is local conflict evidence, not provider-completion debt: {:?}",
            stop.debt_ids
        );
        fake.observation()
    });
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        0,
        "a divergent terminal outcome must record conflict locally without an old-token settle"
    );
    cleanup(&root);
}
fn journal_append_write_failure_reconcile_conflict_is_fail_closed() {
    reconcile_conflict_append_failure_case("write");
}
fn journal_append_fsync_failure_reconcile_conflict_is_fail_closed() {
    reconcile_conflict_append_failure_case("append_fsync");
}

fn recovery_report_json(applied: Value, skipped: Value) -> String {
    json!({
        "v":1,
        "disposition":"committed",
        "recovery":{
            "scope_id":SCOPE,
            "applied":applied,
            "skipped":skipped,
            "manual_debt":0,
            "has_more":false
        }
    })
    .to_string()
}
fn recovery_reconcile_decision_uses_pre_recovery_db_state_before_command() {
    let root = scratch("recovery-order");
    let journal = journal_path(&root);
    let request = resource_request(ResourceKind::HostPrepare);
    seed_resource_finish(
        &journal,
        EFFECT_RECOVERY_ORDER,
        ResourceKind::HostPrepare,
        1,
        1,
        &request,
    );
    let claimed = read_resource_claimed_json(
        EFFECT_RECOVERY_ORDER,
        OWNER,
        1,
        1,
        ResourceKind::HostPrepare,
        &request,
    );
    let ready =
        read_resource_ready_json(EFFECT_RECOVERY_ORDER, ResourceKind::HostPrepare, &request);
    let applied_reset = recovery_report_json(
        json!([{
            "effect_id": EFFECT_RECOVERY_ORDER,
            "kind": "host_prepare",
            "action": "reset_ready",
            "reason": "lease_expired"
        }]),
        json!([]),
    );
    let skipped_after_settle = recovery_report_json(
        json!([]),
        json!([{"effect_id": EFFECT_RECOVERY_ORDER, "reason": "not_claimed"}]),
    );
    let script = Script::new()
        .on(
            Operation::ReadEffect,
            ResponsePlan::json_after_operation(Operation::Recover, claimed, ready),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_RECOVERY_ORDER, "succeeded"),
        )
        .on(
            Operation::Recover,
            ResponsePlan::json_after_operation(
                Operation::Settle,
                applied_reset,
                skipped_after_settle,
            ),
        );
    let (observation, recovered) = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let recovered = pump.recover_once(SCOPE).await;
        (fake.observation(), recovered)
    });
    assert_eq!(
        non_identity_operations(&observation),
        vec![Operation::ReadEffect, Operation::Settle, Operation::Recover],
        "journal reconcile must consume the pre-recovery DB claim state before command recovery can requeue it"
    );
    let (pump, validation) =
        recovered.expect("pre-recovery same-token pending settlement must reconcile");
    assert_eq!(validation.applied.decimal(), "0");
    assert_eq!(pump.core().stats().settled.decimal(), "1");
    assert_eq!(pump.core().stats().reconciled.decimal(), "1");
    let records = effect_records(&journal_records(&journal), EFFECT_RECOVERY_ORDER);
    let settlement = records
        .iter()
        .find(|record| record["event_type"] == "settlement_committed")
        .expect("pre-recovery pending settlement must be settled");
    assert_eq!(settlement["payload"]["reconciled"].as_bool(), Some(true));
    cleanup(&root);
}

fn lease_timestamp(required_seconds: u64, extra_micros: u64) -> String {
    let total_micros = required_seconds * 1_000_000 + extra_micros;
    let seconds = total_micros / 1_000_000;
    let micros = total_micros % 1_000_000;
    format!("2000-01-01T00:00:{seconds:02}.{micros:06}+00:00")
}

fn read_model_effect_with_lease(
    effect: &str,
    owner: &str,
    request: &Value,
    lease_until: &str,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v": 1,
            "effect": {
                "effect_id": effect,
                "run_id": null,
                "scope_id": SCOPE,
                "kind": "model_call",
                "status": "claimed",
                "attempt_no": 1,
                "fence": 1,
                "claim_owner": owner,
                "lease_until": lease_until,
                "request": request
            }
        })
        .to_string(),
    )
}

fn model_script_with_lease(effect: &str, request: &Value, lease_until: &str) -> Script {
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect_with_lease(effect, OWNER, request, lease_until),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect_with_lease(effect, OWNER, request, lease_until),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "failed"),
        )
}
fn model_post_started_pre_send_lease_recheck_turns_expired_send_into_zero_io_finish() {
    let required_seconds = 35;
    let probe_micros: Vec<u64> = (0..=4_000_u64)
        .step_by(25)
        .chain((4_250..=12_000_u64).step_by(250))
        .collect();
    let mut observed = None;
    for extra in probe_micros.iter().copied() {
        let root = scratch(&format!("model-lease-{extra}"));
        let journal = journal_path(&root);
        let transport_root = root.join("transport");
        let effect = "8a000000-0000-0000-0000-000000000001";
        let request = model_request();
        let lease = lease_timestamp(required_seconds, extra);
        let script = model_script_with_lease(effect, &request, &lease);
        let outcome = run(async {
            let fake = FakePg::start(script).expect("c2_red_fake_start");
            let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
            let (pump, claimed) = claim_model(pump, effect).await;
            let (pump, prepared) = pump
                .prepare_effect(claimed)
                .expect("c2_red_model_lease_prepare");
            if prepared.is_no_io() {
                return None;
            }
            let idle = pump
                .run_prepared(prepared)
                .await
                .expect("post-started lease insufficiency must be a normal zero-IO finish");
            let stats = idle.core().stats().clone();
            let debt = idle.core().debt_ids().clone();
            drop(idle);
            Some((stats, debt, fake.observation()))
        });
        let Some((stats, debt, observation)) = outcome else {
            cleanup(&root);
            continue;
        };
        let records = effect_records(&journal_records(&journal), effect);
        let types = event_types(&records);
        if !types.iter().any(|event| event == "dispatch_started") {
            cleanup(&root);
            continue;
        }
        if child_dir_count(&transport_root) == 0 {
            assert_eq!(
                types,
                vec![
                    "effect_prepared",
                    "dispatch_started",
                    "dispatch_finished",
                    "settlement_committed"
                ],
                "post-started lease rejection must use the ordinary started/finished journal shape"
            );
            for record in &records {
                assert_eq!(record["claim"]["attempt"].as_u64(), Some(1));
                assert_eq!(record["claim"]["fence"].as_u64(), Some(1));
                assert_eq!(record["claim"]["owner"].as_str(), Some(OWNER));
            }
            let prepared = records
                .iter()
                .find(|record| record["event_type"] == "effect_prepared")
                .expect("lease outcome must retain effect_prepared");
            assert_eq!(
                prepared["payload"]["appended_messages"]
                    .as_array()
                    .map(Vec::len),
                Some(0),
                "the zero-IO lease path must not append model history"
            );
            let finish = records
                .iter()
                .find(|record| record["event_type"] == "dispatch_finished")
                .expect("started zero-io lease outcome must finish ordinarily");
            assert!(
                finish["payload"].get("no_io").is_none(),
                "known-not-sent after dispatch_started must use the ordinary finished shape, not NoIo: {}",
                finish["payload"]
            );
            assert_eq!(
                finish["payload"]["outcome"]["class"].as_str(),
                Some("failure")
            );
            assert_eq!(
                finish["payload"]["reason"].as_str(),
                Some("lease_insufficient")
            );
            assert!(
                finish["payload"]["outcome"]["body"]["result"]["text"].is_null(),
                "model KnownNotSent must retain the exact empty model-failure body"
            );
            assert_eq!(
                finish["payload"]["outcome"]["body"]["result"]["usage"]["tokens"].as_u64(),
                Some(0)
            );
            assert_eq!(stats.settled.decimal(), "1");
            assert_eq!(
                operation_count(&observation, Operation::Settle),
                1,
                "post-started lease failure must issue exactly one settle RPC"
            );
            assert!(
                !debt.contains(effect),
                "ordinary KnownNotSent failure must settle exactly once without owner debt"
            );
            observed = Some(types);
            cleanup(&root);
            break;
        }
        cleanup(&root);
    }
    assert!(
        observed.is_some(),
        "no post-started zero-provider lease_insufficient case was observed; the model arm lacks a post-journal/pre-send lease recheck"
    );
}

fn model_missing_component_case(component: &'static str) {
    let root = scratch(&format!("model-missing-{component}"));
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let effect = if component == "backend" {
        "8b000000-0000-0000-0000-000000000001"
    } else {
        "8b000000-0000-0000-0000-000000000002"
    };
    let request = model_request();
    let script = success_model_script(effect, &request, Script::settle_committed(effect, "failed"));
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let mut parts = model_parts(&transport_root);
        if component == "backend" {
            parts.backend = None;
        } else {
            parts.secret = None;
        }
        let pump = connect_owner(&fake, &journal, Some(parts)).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("missing model backend/secret is adapter_absent NoIo, not an owner invariant");
        assert!(prepared.is_no_io());
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("adapter_absent NoIo must finish and settle");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
    });
    assert_eq!(child_dir_count(&transport_root), 0);
    let records = effect_records(&journal_records(&journal), effect);
    let prepared = records
        .iter()
        .find(|record| record["event_type"] == "effect_prepared")
        .expect("adapter_absent effect_prepared");
    assert_eq!(
        prepared["payload"]["local_failure"]["code"].as_str(),
        Some("adapter_absent")
    );
    assert!(
        !event_types(&records)
            .iter()
            .any(|event| event == "dispatch_started"),
        "missing backend/secret must remain pre-start NoIo"
    );
    cleanup(&root);
}
fn model_missing_backend_is_adapter_absent_noio_not_invariant() {
    model_missing_component_case("backend");
}
fn model_missing_secret_is_adapter_absent_noio_not_invariant() {
    model_missing_component_case("secret");
}
fn recovery_domain_envelope_counts_nothing_stops_nothing_and_next_claim_succeeds() {
    let root = scratch("recovery-domain");
    let journal = journal_path(&root);
    let effect = "87000000-0000-0000-0000-000000000002";
    let request = model_request();
    let domain = ResponsePlan::json(
        json!({
            "v":1,
            "disposition":"committed",
            "error":{"code":"recovery_scope_domain"}
        })
        .to_string(),
    );
    let script = Script::new()
        .on(Operation::Recover, domain)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        );
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("domain recovery is a non-success response, not owner stop");
        assert_eq!(validation.commands.decimal(), "0");
        assert_eq!(validation.applied.decimal(), "0");
        assert_eq!(validation.manual_debt.decimal(), "0");
        assert!(!validation.has_more);
        assert_eq!(
            pump.core().stats(),
            &RoundStats::default(),
            "domain recovery must not increment success, debt, fair, or spine counters"
        );
        assert!(
            pump.core().debt_ids().is_empty(),
            "domain recovery must not create manual debt"
        );
        let (pump, _claimed) = claim_model(pump, effect).await;
        assert_eq!(
            pump.core().stats().claimed.decimal(),
            "1",
            "the next claim after a domain response must proceed normally"
        );
        drop(pump);
        fake.observation()
    });
    assert_eq!(
        operation_count(&observation, Operation::Recover),
        1,
        "domain recovery must not be retried"
    );
    assert!(
        journal_records(&journal).is_empty(),
        "domain recovery must not append journal records"
    );
    let mut commit_idleproofs = 0;
    for (position, event) in observation.events.iter().enumerate() {
        if !matches!(event, WireEvent::Simple { sql, .. } if sql == "COMMIT") {
            continue;
        }
        commit_idleproofs += 1;
        let connection_index = match event {
            WireEvent::Simple { index, .. } => *index,
            _ => unreachable!(),
        };
        assert!(
            observation.events[position + 1..]
                .iter()
                .any(|later| matches!(
                    later,
                    WireEvent::Ready { index, status: b'I', .. } if *index == connection_index
                )),
            "every COMMIT must be followed by IDLE on the same connection: {:?}",
            observation.events
        );
    }
    assert!(
        commit_idleproofs >= 4,
        "domain recovery and the next claim/reread must visibly end in COMMIT+IDLE"
    );
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Recover,
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ]
    );
    cleanup(&root);
}

fn recovery_key_parts(key: &str) -> Vec<&str> {
    key.split(':').collect()
}

fn assert_recovery_key_shape(key: &str, scope: &str, seq: u64) {
    let parts = recovery_key_parts(key);
    assert_eq!(
        parts.len(),
        4,
        "recovery key must have four colon-separated parts: {key}"
    );
    assert_eq!(parts[0], "c2-recovery");
    assert_eq!(parts[1], scope);
    assert_eq!(parts[2], seq.to_string());
    assert_eq!(
        parts[3].len(),
        8,
        "nonce must be exactly 8 hex chars: {key}"
    );
    assert!(
        parts[3]
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte)),
        "nonce must be lowercase hexadecimal: {key}"
    );
    assert!(
        !key.contains("owner-"),
        "pid owner component must be absent: {key}"
    );
    assert!(
        !key.contains("db-"),
        "backend pid component must be absent: {key}"
    );
}

fn recovery_request_key_is_scoped_and_owner_nonced_across_owner_instances() {
    let root = scratch("recovery-key-scope");
    let journal = journal_path(&root);
    let scope2_compact_upper = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    let scope2 = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
    let mut script = Script::new();
    script.push(
        Operation::Recover,
        ResponsePlan::json(
            json!({
                "v":1,
                "disposition":"committed",
                "error":{"code":"domain_before_seq_progression"}
            })
            .to_string(),
        ),
    );
    for _ in 0..2 {
        script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    }
    script.push(Operation::Recover, Script::recovery_empty(scope2));
    script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner_with_recovery_nonce(&fake, &journal, Some(0x0a0b0c0d)).await;
        let (pump, _) = pump
            .recover_once(SCOPE)
            .await
            .expect("first fixed-nonce recovery");
        let (pump, _) = pump
            .recover_once(SCOPE)
            .await
            .expect("second fixed-nonce recovery");
        drop(pump);

        let pump = connect_owner_with_recovery_nonce(&fake, &journal, Some(0x01020304)).await;
        let (pump, _) = pump
            .recover_once(SCOPE)
            .await
            .expect("second owner recovery");
        drop(pump);

        let pump = connect_owner_with_recovery_nonce(&fake, &journal, Some(0x0a0b0c0d)).await;
        let (pump, _) = pump
            .recover_once(scope2_compact_upper)
            .await
            .expect("different-scope recovery");
        drop(pump);

        let pump = connect_owner_with_recovery_nonce(&fake, &journal, None).await;
        let (pump, _) = pump.recover_once(SCOPE).await.expect("os-nonce recovery");
        drop(pump);
        fake.observation()
    });
    let keys: Vec<String> = extended_events(&observation)
        .into_iter()
        .filter(|(_, operation, _)| *operation == Operation::Recover)
        .map(|(_, _, params)| params[1].clone().expect("recovery request key"))
        .collect();
    assert_eq!(keys.len(), 5, "expected five recovery commands: {keys:?}");
    assert_eq!(keys[0], format!("c2-recovery:{SCOPE}:1:0a0b0c0d"));
    assert_eq!(keys[1], format!("c2-recovery:{SCOPE}:2:0a0b0c0d"));
    assert_eq!(keys[2], format!("c2-recovery:{SCOPE}:1:01020304"));
    assert_ne!(
        keys[0], keys[2],
        "owner nonce must distinguish same pids+seq keys"
    );
    assert_eq!(keys[3], format!("c2-recovery:{scope2}:1:0a0b0c0d"));
    assert_ne!(keys[0], keys[3], "scope must be part of the recovery key");
    assert_recovery_key_shape(&keys[4], SCOPE, 1);

    let same_pid_keys = run(async {
        let mut script_a = Script::new();
        script_a.push(Operation::Recover, Script::recovery_empty(SCOPE));
        let fake_a = FakePg::start(script_a).expect("c2_red_fake_a_start");
        let pump = connect_owner_with_recovery_nonce(&fake_a, &journal, Some(0x0a0b0c0d)).await;
        let (pump, _) = pump.recover_once(SCOPE).await.expect("same-pid nonce a");
        drop(pump);

        let mut script_b = Script::new();
        script_b.push(Operation::Recover, Script::recovery_empty(SCOPE));
        let fake_b = FakePg::start(script_b).expect("c2_red_fake_b_start");
        let pump = connect_owner_with_recovery_nonce(&fake_b, &journal, Some(0x01020304)).await;
        let (pump, _) = pump.recover_once(SCOPE).await.expect("same-pid nonce b");
        drop(pump);
        (fake_a.observation(), fake_b.observation())
    });
    let (observation_a, observation_b) = same_pid_keys;
    let pids_a = observation_a
        .connections
        .iter()
        .map(|connection| connection.pid)
        .collect::<Vec<_>>();
    let pids_b = observation_b
        .connections
        .iter()
        .map(|connection| connection.pid)
        .collect::<Vec<_>>();
    assert_eq!(
        pids_a, pids_b,
        "fresh fake backend instances must reproduce identical backend pid sets"
    );
    let key_a = extended_events(&observation_a)
        .into_iter()
        .find(|(_, operation, _)| *operation == Operation::Recover)
        .and_then(|(_, _, params)| params[1].clone())
        .expect("same-pid recovery key a");
    let key_b = extended_events(&observation_b)
        .into_iter()
        .find(|(_, operation, _)| *operation == Operation::Recover)
        .and_then(|(_, _, params)| params[1].clone())
        .expect("same-pid recovery key b");
    assert_eq!(key_a, format!("c2-recovery:{SCOPE}:1:0a0b0c0d"));
    assert_eq!(key_b, format!("c2-recovery:{SCOPE}:1:01020304"));
    assert_ne!(
        key_a, key_b,
        "identical fake backend pids and sequence must still differ by owner nonce"
    );
    cleanup(&root);
}

fn recovery_stats_addition_preserves_arbitrary_precision_overflow_boundary() {
    let mut stats = RoundStats::default();
    stats.recovered = ExactInteger::parse("170141183460469231731687303715884105727")
        .expect("i128 max exact integer");
    let report = RecoveryReport {
        applied: 0,
        skipped: 0,
        manual_debt: 0.into(),
        has_more: false,
    };
    validate_recovery(&report, &mut stats).expect("valid recovery report");
    assert_eq!(
        stats.recovered.decimal(),
        "170141183460469231731687303715884105728",
        "exact stats must not reset to zero when i128 parsing overflows"
    );
}

struct MixedTimeoutToolFixture {
    fixture: tool_fixture::ApprovedFixture,
    registry: Registry,
    pins_page: String,
}

fn mixed_timeout_tool_fixture() -> MixedTimeoutToolFixture {
    let fixture = tool_fixture::capture_fixture(
        "mixed-timeout",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let mut descriptor = fixture.descriptor.clone();
    descriptor["tool"]["limits"]["timeout_ms"] = json!(1000);
    let descriptor_digest = sha256_hex(&tool_fixture::legacy_pg_bytes(&descriptor));
    let descriptor_hex = tool_fixture::hex_encode(
        &serde_json::to_vec(&descriptor).expect("mixed timeout descriptor encode"),
    );
    let mut document: Value =
        serde_json::from_slice(fixture.source.bytes()).expect("approved source json");
    {
        let tool = &mut document["entries"][0]["entry"]["tools"][0];
        tool["timeout_ms"] = json!(1000);
        tool["descriptor_digest"] = json!(descriptor_digest);
        tool["descriptor_hex"] = json!(descriptor_hex);
    }
    let revision = "c2-mixed-timeout-tool-fixture";
    document["revision"] = json!(revision);
    let raw = tool_fixture::canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    let source = ApprovedSource::capture(raw, &digest, revision, ApprovalOrigin::Bootstrap)
        .expect("mixed timeout approved source");
    let registry = Registry::initial(source).expect("mixed timeout registry");
    let mut pins: Value = serde_json::from_str(&fixture.pins_page()).expect("pins json");
    pins["items"][0]["descriptor"] = descriptor;
    pins["items"][0]["descriptor_digest"] = json!(descriptor_digest);
    MixedTimeoutToolFixture {
        fixture,
        registry,
        pins_page: pins.to_string(),
    }
}

fn tool_effect_row(effect: &str, request: Value, lease_until: &str) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":RUN,
            "scope_id":SCOPE,
            "kind":"tool_call",
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":lease_until,
            "request":request,
            "pin_id":"00000000-0000-0000-0000-0000000000c1",
            "parent_effect_id":"00000000-0000-0000-0000-0000000000e0",
            "ordinal":0
        }
    })
}
fn v2_per_tool_timeout_overrides_plugin_default_for_invoke_lease_and_execution() {
    let mixed = mixed_timeout_tool_fixture();
    let root = scratch("tool-per-tool-timeout");
    let journal = journal_path(&root);
    tool_fixture::seed_parent_finish(&journal, OWNER);
    let effect = "8c000000-0000-0000-0000-000000000001";
    let row = tool_effect_row(
        effect,
        mixed.fixture.tool_request(),
        // Eight seconds is sufficient for the approved per-tool 1000ms timeout
        // (6000ms requirement) but insufficient for the plugin default 5000ms
        // timeout (10000ms requirement).
        "2000-01-01T00:00:08+00:00",
    )
    .to_string();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(mixed.pins_page.clone()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(mixed.fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner_with_registry(&fake, &journal, mixed.registry).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (pump, outcome) = pump.claim_and_reread(selection).await.expect("tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("tool claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("tool prepare");
        assert!(
            !prepared.is_no_io(),
            "per-tool v2 timeout, not the plugin default, must govern invoke lease admission"
        );
        assert_eq!(
            prepared.gate_tool_timeout_facts(),
            Some((1000, 1000)),
            "the exact child ProcessSpec timeout and captured lease input must both be the per-tool override"
        );
        assert_eq!(
            pg_agent_pump::clock::tool_requirement_ms(1000).expect("override lease requirement"),
            6000,
            "the exact invoke lease requirement must be timeout_ms+5000 for the override"
        );
        assert_ne!(
            pg_agent_pump::clock::tool_requirement_ms(1000).expect("override lease requirement"),
            pg_agent_pump::clock::tool_requirement_ms(5000).expect("default lease requirement"),
            "the test fixture must keep override and plugin-default requirements distinct"
        );
        let pump = pump.run_prepared(prepared).await.expect("tool run");
        assert_eq!(pump.core().stats().executed.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
    });
    assert!(
        mixed.fixture.artifacts.marker.is_file(),
        "per-tool admission must reach the actual v2 invoke process"
    );
    let records = effect_records(&journal_records(&journal), effect);
    assert!(
        event_types(&records)
            .iter()
            .any(|event| event == "dispatch_started"),
        "per-tool timeout must affect the real execution entry configuration"
    );
    cleanup(&root);
}

struct SecretProbeToolFixture {
    fixture: tool_fixture::ApprovedFixture,
    registry: Registry,
    pins_page: String,
    installs_page: String,
}

fn secret_probe_tool_fixture() -> SecretProbeToolFixture {
    let fixture = tool_fixture::capture_fixture(
        "secret-probe",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let artifact = fixture.root.path().join("secret-probe-custom.py");
    let marker = fixture.root.path().join("secret-probe.marker");
    let source = format!(
        r##"import json
import os
import sys
raw = sys.stdin.read()
with open({marker:?}, "w") as fh:
    fh.write(os.environ.get("PATH", "absent"))
frame = {{"ok": True, "v": 2, "result": {{"value": {{"status":"ok","output":{{"echo":"done"}},"usage":{{"wall_ms":0}}}}}}}}
sys.stdout.write(json.dumps(frame, separators=(",", ":")) + "\n")
"##,
        marker = marker.to_string_lossy()
    );
    tool_fixture::write_private(&artifact, source.as_bytes(), 0o600);
    let artifact_digest = tool_fixture::sha256_file(&artifact);
    let mut document: Value =
        serde_json::from_slice(fixture.source.bytes()).expect("approved source json");
    {
        let entry = &mut document["entries"][0]["entry"];
        entry["argv"] = json!([
            fixture.artifacts.runtime.to_string_lossy(),
            artifact.to_string_lossy()
        ]);
        entry["artifact_digest"] = json!(artifact_digest);
        entry["environment_allowlist"] = json!(["PATH"]);
    }
    let revision = "c2-secret-probe-tool-fixture";
    document["revision"] = json!(revision);
    let raw = tool_fixture::canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    let source = ApprovedSource::capture(raw, &digest, revision, ApprovalOrigin::Bootstrap)
        .expect("secret probe approved source");
    let registry = Registry::initial(source).expect("secret probe registry");
    let installs_page = tool_fixture::installs_page_for(
        &fixture.install_id,
        &fixture.identity,
        &fixture.version,
        &fixture.manifest_digest,
        &artifact_digest,
        &fixture.adapter_digest,
    );
    SecretProbeToolFixture {
        pins_page: fixture.pins_page(),
        fixture,
        registry,
        installs_page,
    }
}
fn run_secret_probe_case(label: &str, secret_text: &str) -> String {
    let probe = secret_probe_tool_fixture();
    let root = scratch(&format!("tool-secret-scrub-{label}"));
    let journal = journal_path(&root);
    tool_fixture::seed_parent_finish(&journal, OWNER);
    let effect = "8d000000-0000-0000-0000-000000000001";
    let row = tool_effect_row(
        effect,
        probe.fixture.tool_request(),
        "2000-01-01T00:00:30+00:00",
    )
    .to_string();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(probe.pins_page.clone()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(probe.installs_page.clone()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    let transport_root = root.join("transport");
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let mut model = model_parts(&transport_root);
        model.secret = Some(Secret::new(secret_text));
        let pump =
            connect_owner_with_model_and_registry(&fake, &journal, model, probe.registry).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (pump, outcome) = pump.claim_and_reread(selection).await.expect("tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("tool claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("tool prepare");
        assert!(!prepared.is_no_io());
        let pump = pump.run_prepared(prepared).await.expect("tool run");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
    });
    let observed = fs::read_to_string(probe.fixture.root.path().join("secret-probe.marker"))
        .expect("secret probe marker");
    cleanup(&root);
    observed
}

fn provider_secret_is_a_known_secret_for_tool_environment_scrubbing() {
    let path = std::env::var("PATH").expect("PATH required for secret scrub probe");
    let secret_text: String = path.chars().take(8).collect();
    assert_eq!(
        secret_text.chars().count(),
        8,
        "PATH must provide eight Unicode scalar values for the scrub probe"
    );
    assert!(path.contains(&secret_text));
    let observed = run_secret_probe_case("redacted", &secret_text);
    assert_eq!(
        observed, "absent",
        "an allowlisted environment value carrying the provider secret must be scrubbed"
    );
    let empty_observed = run_secret_probe_case("empty", "");
    assert_eq!(
        empty_observed, path,
        "an empty provider secret must be excluded rather than scrubbing every environment value"
    );
}

fn run_basic_tool_flow(
    label: &str,
    effect: &str,
    fixture: &tool_fixture::ApprovedFixture,
    registry: Registry,
    journal: &Path,
) {
    tool_fixture::seed_parent_finish(journal, OWNER);
    let row =
        tool_effect_row(effect, fixture.tool_request(), "2000-01-01T00:00:30+00:00").to_string();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner_with_registry(&fake, journal, registry).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (pump, outcome) = pump.claim_and_reread(selection).await.expect("tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("tool claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("tool prepare");
        assert!(!prepared.is_no_io(), "{label} must prepare for dispatch");
        let pump = pump.run_prepared(prepared).await.expect("tool run");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
    });
}
pub fn non_utf8_environment_probe_child() {
    let fixture = tool_fixture::capture_fixture(
        "nonutf8-child",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let registry = fixture.registry();
    let root = scratch("nonutf8-child");
    let journal = journal_path(&root);
    run_basic_tool_flow(
        "non-UTF8 child tool flow",
        "8e000000-0000-0000-0000-000000000001",
        &fixture,
        registry,
        &journal,
    );
    cleanup(&root);
}
fn non_utf8_process_environment_is_filtered_not_panicked() {
    let exe = std::env::current_exe().expect("current test executable");
    let output = std::process::Command::new(exe)
        .env(
            std::ffi::OsStr::from_bytes(b"C2_NONUTF8_PROBE"),
            std::ffi::OsStr::from_bytes(b"\xff"),
        )
        .arg("non_utf8_environment_probe_child")
        .arg("--exact")
        .arg("--nocapture")
        .arg("--ignored")
        .output()
        .expect("spawn non-UTF8 child probe");
    assert!(
        output.status.success(),
        "child tool preparation must filter non-UTF8 environment instead of panicking; status={:?}\nstdout={}\nstderr={}",
        output.status.code(),
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

fn seed_settled_parent_finish(journal: &Path) {
    tool_fixture::seed_parent_finish(journal, OWNER);
    let finish = journal_records(journal)
        .into_iter()
        .find(|record| {
            record["effect_id"].as_str() == Some(tool_fixture::PARENT_EFFECT)
                && record["event_type"].as_str() == Some("dispatch_finished")
        })
        .expect("f5 settled parent finish seed");
    let response = json!({
        "v": 1,
        "disposition": "committed",
        "effect": {
            "effect_id": tool_fixture::PARENT_EFFECT,
            "status": "succeeded"
        }
    });
    let payload = json!({
        "outcome": finish["payload"]["outcome"].clone(),
        "response": response,
    });
    let digest = finish["request_digest"]
        .as_str()
        .expect("f5 parent digest")
        .to_owned();
    let claim = py_json(&finish["claim"]);
    let mut seeded = HostJournal::open(journal).expect("f5 parent settlement seed open");
    seeded
        .append(
            "settlement_committed",
            tool_fixture::PARENT_EFFECT,
            &digest,
            &py_json(&payload),
            finish["run_id"].as_str(),
            Some(&claim),
        )
        .expect("f5 parent settlement seed append");
    seeded.close().expect("f5 parent settlement seed close");
}

fn expect_f5_inflight(stepped: Stepped) -> Pump<InFlight> {
    match stepped {
        Stepped::InFlight(inflight) => inflight,
        Stepped::NoIo(..) => panic!("f5 dispatch preparation must not be NoIo"),
        Stepped::AlreadyFinished(_) => panic!("f5 dispatch preparation must not be pre-finished"),
    }
}

fn assert_f5_started_only(journal: &Path, effect: &str) {
    let records = effect_records(&journal_records(journal), effect);
    assert_eq!(
        event_types(&records),
        vec!["effect_prepared", "dispatch_started"],
        "F5 boundary must have exactly one durable start and no finish"
    );
}

fn assert_f5_model_zero_io(
    observation: &fake_pg::Observation,
    transport_root: &Path,
    journal: &Path,
    effect: &str,
    mut tail: Vec<Operation>,
) {
    let mut expected = vec![
        Operation::Claim,
        Operation::ReadEffect,
        Operation::ReadEffect,
    ];
    expected.append(&mut tail);
    assert_eq!(non_identity_operations(observation), expected);
    assert_eq!(operation_count(observation, Operation::Settle), 0);
    assert!(
        !transport_root.exists(),
        "provider transport root must not exist before execution admission"
    );
    assert_eq!(child_dir_count(transport_root), 0);
    assert_f5_started_only(journal, effect);
}

fn f5_model_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io() {
    let root = scratch("f5-model-stop");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let effect = EFFECT_F5_MODEL_STOP;
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let stop = pump.stop_handle();
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("f5 model prepare");
        assert!(!prepared.is_no_io());
        let inflight = expect_f5_inflight(
            pump.begin_prepared(prepared)
                .expect("f5 model begin_prepared"),
        );
        assert_f5_started_only(&journal, effect);
        stop.request_stop();
        let error = match inflight.execute_captured().await {
            Ok(_) => panic!("f5 model execute_captured must stop before admission"),
            Err(error) => error,
        };
        assert_eq!(error.cause, OwnerStopCause::StopRequested);
        assert_eq!(error.debt_ids.len(), 1);
        assert!(
            error.debt_ids.contains(effect),
            "F5 stop debt must be exactly the started effect"
        );
        fake.observation()
    });

    assert_f5_model_zero_io(&observation, &transport_root, &journal, effect, Vec::new());
    cleanup(&root);
}

fn f5_model_crash_after_dispatch_started_recovers_debt_without_reexecution() {
    let root = scratch("f5-model-crash");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let effect = EFFECT_F5_MODEL_CRASH;
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, &request, None),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE));

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("f5 model prepare");
        assert!(!prepared.is_no_io());
        let inflight = expect_f5_inflight(
            pump.begin_prepared(prepared)
                .expect("f5 model begin_prepared"),
        );
        assert_f5_started_only(&journal, effect);
        drop(inflight);

        let recovered = connect_owner(&fake, &journal, None).await;
        let (recovered, validation) = recovered
            .recover_once(SCOPE)
            .await
            .expect("f5 model crash recovery");
        assert_eq!(validation.commands.decimal(), "1");
        assert_eq!(validation.applied.decimal(), "0");
        assert_eq!(validation.manual_debt.decimal(), "0");
        assert!(!validation.has_more);
        assert_eq!(recovered.core().debt_ids().len(), 1);
        assert!(
            recovered.core().debt_ids().contains(effect),
            "fresh owner recovery must carry exactly the crashed started effect"
        );
        drop(recovered);
        fake.observation()
    });

    assert_eq!(
        observation.connections.len(),
        4,
        "crash-equivalent must use a fresh owner with fresh control+service sessions"
    );
    assert_eq!(operation_count(&observation, Operation::Claim), 1);
    assert_eq!(operation_count(&observation, Operation::Recover), 1);
    assert_f5_model_zero_io(
        &observation,
        &transport_root,
        &journal,
        effect,
        vec![Operation::ReadEffect, Operation::Recover],
    );
    cleanup(&root);
}

fn f5_tool_script(effect: &str, fixture: &tool_fixture::ApprovedFixture, crash: bool) -> Script {
    let row =
        tool_effect_row(effect, fixture.tool_request(), "2000-01-01T00:00:30+00:00").to_string();
    let mut script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()));
    if crash {
        script = script
            .on(Operation::ReadEffect, ResponsePlan::json(row))
            .on(Operation::Recover, Script::recovery_empty(SCOPE));
    }
    script
}

async fn claim_prepare_begin_tool(
    fake: &FakePg,
    journal: &Path,
    transport_root: &Path,
    fixture: &tool_fixture::ApprovedFixture,
    effect: &str,
) -> (StopHandle, Pump<InFlight>) {
    let pump = connect_owner_with_model_and_registry(
        fake,
        journal,
        model_parts(transport_root),
        fixture.registry(),
    )
    .await;
    let stop = pump.stop_handle();
    let (pump, claimed) = claim_effect(pump, effect, EffectKind::Tool, None)
        .await
        .expect("f5 tool claim");
    let (pump, prepared) = pump.prepare_effect(claimed).expect("f5 tool prepare");
    assert!(!prepared.is_no_io());
    let inflight = expect_f5_inflight(
        pump.begin_prepared(prepared)
            .expect("f5 tool begin_prepared"),
    );
    (stop, inflight)
}

fn assert_f5_tool_zero_io(
    observation: &fake_pg::Observation,
    transport_root: &Path,
    fixture: &tool_fixture::ApprovedFixture,
    journal: &Path,
    effect: &str,
    crash: bool,
) {
    let mut expected = vec![
        Operation::Claim,
        Operation::ReadEffect,
        Operation::ReadOther,
        Operation::ReadOther,
        Operation::ReadEffect,
    ];
    if crash {
        expected.extend([Operation::ReadEffect, Operation::Recover]);
    }
    assert_eq!(non_identity_operations(observation), expected);
    assert_eq!(operation_count(observation, Operation::Settle), 0);
    assert!(
        !transport_root.exists(),
        "tool F5 must not enter provider transport"
    );
    assert_eq!(child_dir_count(transport_root), 0);
    assert!(
        !fixture.artifacts.marker.exists(),
        "tool child process must not spawn before execution admission"
    );
    assert_f5_started_only(journal, effect);
}

fn f5_tool_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io() {
    let fixture = tool_fixture::capture_fixture(
        "f5-tool-stop",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let root = scratch("f5-tool-stop");
    let journal = journal_path(&root);
    seed_settled_parent_finish(&journal);
    let transport_root = root.join("fake-transport");
    let effect = EFFECT_F5_TOOL_STOP;
    let script = f5_tool_script(effect, &fixture, false);

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let (stop, inflight) =
            claim_prepare_begin_tool(&fake, &journal, &transport_root, &fixture, effect).await;
        assert_f5_started_only(&journal, effect);
        stop.request_stop();
        let error = match inflight.execute_captured().await {
            Ok(_) => panic!("f5 tool execute_captured must stop before admission"),
            Err(error) => error,
        };
        assert_eq!(error.cause, OwnerStopCause::StopRequested);
        assert_eq!(error.debt_ids.len(), 1);
        assert!(
            error.debt_ids.contains(effect),
            "F5 tool stop debt must be exactly the started effect"
        );
        fake.observation()
    });

    assert_f5_tool_zero_io(
        &observation,
        &transport_root,
        &fixture,
        &journal,
        effect,
        false,
    );
    cleanup(&root);
}

fn f5_tool_crash_after_dispatch_started_recovers_debt_without_reexecution() {
    let fixture = tool_fixture::capture_fixture(
        "f5-tool-crash",
        "python",
        tool_fixture::EntryProtocol::V2Plugin,
    );
    let root = scratch("f5-tool-crash");
    let journal = journal_path(&root);
    seed_settled_parent_finish(&journal);
    let transport_root = root.join("fake-transport");
    let effect = EFFECT_F5_TOOL_CRASH;
    let script = f5_tool_script(effect, &fixture, true);

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_red_fake_start");
        let (_stop, inflight) =
            claim_prepare_begin_tool(&fake, &journal, &transport_root, &fixture, effect).await;
        assert_f5_started_only(&journal, effect);
        drop(inflight);

        let recovered = connect_owner(&fake, &journal, None).await;
        let (recovered, validation) = recovered
            .recover_once(SCOPE)
            .await
            .expect("f5 tool crash recovery");
        assert_eq!(validation.commands.decimal(), "1");
        assert_eq!(validation.applied.decimal(), "0");
        assert_eq!(validation.manual_debt.decimal(), "0");
        assert!(!validation.has_more);
        assert_eq!(recovered.core().debt_ids().len(), 1);
        assert!(
            recovered.core().debt_ids().contains(effect),
            "fresh owner recovery must carry exactly the crashed started tool effect"
        );
        drop(recovered);
        fake.observation()
    });

    assert_eq!(
        observation.connections.len(),
        4,
        "tool crash-equivalent must use a fresh owner with fresh control+service sessions"
    );
    assert_eq!(operation_count(&observation, Operation::Claim), 1);
    assert_eq!(operation_count(&observation, Operation::Recover), 1);
    assert_f5_tool_zero_io(
        &observation,
        &transport_root,
        &fixture,
        &journal,
        effect,
        true,
    );
    cleanup(&root);
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "red_falsifiers",
        "resource_host_prepare_adapter_absent_preserves_kind_and_failure_shape",
        "c2_spine::cases_red_falsifiers::resource_host_prepare_adapter_absent_preserves_kind_and_failure_shape",
        resource_host_prepare_adapter_absent_preserves_kind_and_failure_shape,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "resource_host_release_adapter_absent_preserves_kind_and_failure_shape",
        "c2_spine::cases_red_falsifiers::resource_host_release_adapter_absent_preserves_kind_and_failure_shape",
        resource_host_release_adapter_absent_preserves_kind_and_failure_shape,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "resource_selection_kind_mismatch_uses_db_kind_not_selection",
        "c2_spine::cases_red_falsifiers::resource_selection_kind_mismatch_uses_db_kind_not_selection",
        resource_selection_kind_mismatch_uses_db_kind_not_selection,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "settle_error_envelope_is_not_journaled_or_counted_as_committed",
        "c2_spine::cases_red_falsifiers::settle_error_envelope_is_not_journaled_or_counted_as_committed",
        settle_error_envelope_is_not_journaled_or_counted_as_committed,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "settle_non_committed_envelope_is_not_journaled_or_counted_as_committed",
        "c2_spine::cases_red_falsifiers::settle_non_committed_envelope_is_not_journaled_or_counted_as_committed",
        settle_non_committed_envelope_is_not_journaled_or_counted_as_committed,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "preseeded_dispatch_finished_reconciles_without_second_execution_or_start",
        "c2_spine::cases_red_falsifiers::preseeded_dispatch_finished_reconciles_without_second_execution_or_start",
        preseeded_dispatch_finished_reconciles_without_second_execution_or_start,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "preseeded_dispatch_started_only_records_debt_without_reexecution",
        "c2_spine::cases_red_falsifiers::preseeded_dispatch_started_only_records_debt_without_reexecution",
        preseeded_dispatch_started_only_records_debt_without_reexecution,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "f5_model_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io",
        "c2_spine::cases_red_falsifiers::f5_model_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io",
        f5_model_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "f5_model_crash_after_dispatch_started_recovers_debt_without_reexecution",
        "c2_spine::cases_red_falsifiers::f5_model_crash_after_dispatch_started_recovers_debt_without_reexecution",
        f5_model_crash_after_dispatch_started_recovers_debt_without_reexecution,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "f5_tool_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io",
        "c2_spine::cases_red_falsifiers::f5_tool_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io",
        f5_tool_stop_after_dispatch_started_before_execute_has_exact_debt_and_zero_io,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "f5_tool_crash_after_dispatch_started_recovers_debt_without_reexecution",
        "c2_spine::cases_red_falsifiers::f5_tool_crash_after_dispatch_started_recovers_debt_without_reexecution",
        f5_tool_crash_after_dispatch_started_recovers_debt_without_reexecution,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "run_pins_error_never_sends_a_silently_toolless_model_request",
        "c2_spine::cases_red_falsifiers::run_pins_error_never_sends_a_silently_toolless_model_request",
        run_pins_error_never_sends_a_silently_toolless_model_request,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "validate_recovery_does_not_own_c3_pending_skipped_or_idle_fields",
        "c2_spine::cases_red_falsifiers::validate_recovery_does_not_own_c3_pending_skipped_or_idle_fields",
        validate_recovery_does_not_own_c3_pending_skipped_or_idle_fields,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "recover_once_manual_debt_does_not_fabricate_binding_gap_or_pending_work",
        "c2_spine::cases_red_falsifiers::recover_once_manual_debt_does_not_fabricate_binding_gap_or_pending_work",
        recover_once_manual_debt_does_not_fabricate_binding_gap_or_pending_work,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey",
        "c2_spine::cases_red_falsifiers::settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey",
        settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "completion_hold_a_commit_acknowledged_before_idle_proof_then_releases",
        "c2_spine::cases_red_falsifiers::completion_hold_a_commit_acknowledged_before_idle_proof_then_releases",
        completion_hold_a_commit_acknowledged_before_idle_proof_then_releases,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle",
        "c2_spine::cases_red_falsifiers::completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle",
        completion_hold_b_drop_at_commit_boundary_recovers_without_second_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_effect_prepared_stops_before_external_io",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_effect_prepared_stops_before_external_io",
        journal_append_fsync_failure_effect_prepared_stops_before_external_io,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_dispatch_started_conserves_unknown_debt",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_dispatch_started_conserves_unknown_debt",
        journal_append_fsync_failure_dispatch_started_conserves_unknown_debt,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_dispatch_finished_conserves_debt_before_settle",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_dispatch_finished_conserves_debt_before_settle",
        journal_append_fsync_failure_dispatch_finished_conserves_debt_before_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_settlement_committed_follows_successful_settle",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_settlement_committed_follows_successful_settle",
        journal_append_fsync_failure_settlement_committed_follows_successful_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_effect_prepared_stops_before_external_io",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_effect_prepared_stops_before_external_io",
        journal_append_write_failure_effect_prepared_stops_before_external_io,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_dispatch_started_conserves_unknown_debt",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_dispatch_started_conserves_unknown_debt",
        journal_append_write_failure_dispatch_started_conserves_unknown_debt,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_dispatch_finished_conserves_debt_before_settle",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_dispatch_finished_conserves_debt_before_settle",
        journal_append_write_failure_dispatch_finished_conserves_debt_before_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_settlement_committed_follows_successful_settle",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_settlement_committed_follows_successful_settle",
        journal_append_write_failure_settlement_committed_follows_successful_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_reconcile_settlement_follows_successful_settle",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_reconcile_settlement_follows_successful_settle",
        journal_append_write_failure_reconcile_settlement_follows_successful_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_reconcile_settlement_follows_successful_settle",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_reconcile_settlement_follows_successful_settle",
        journal_append_fsync_failure_reconcile_settlement_follows_successful_settle,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_write_failure_reconcile_conflict_is_fail_closed",
        "c2_spine::cases_red_falsifiers::journal_append_write_failure_reconcile_conflict_is_fail_closed",
        journal_append_write_failure_reconcile_conflict_is_fail_closed,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "journal_append_fsync_failure_reconcile_conflict_is_fail_closed",
        "c2_spine::cases_red_falsifiers::journal_append_fsync_failure_reconcile_conflict_is_fail_closed",
        journal_append_fsync_failure_reconcile_conflict_is_fail_closed,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "recovery_reconcile_decision_uses_pre_recovery_db_state_before_command",
        "c2_spine::cases_red_falsifiers::recovery_reconcile_decision_uses_pre_recovery_db_state_before_command",
        recovery_reconcile_decision_uses_pre_recovery_db_state_before_command,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "model_post_started_pre_send_lease_recheck_turns_expired_send_into_zero_io_finish",
        "c2_spine::cases_red_falsifiers::model_post_started_pre_send_lease_recheck_turns_expired_send_into_zero_io_finish",
        model_post_started_pre_send_lease_recheck_turns_expired_send_into_zero_io_finish,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "model_missing_backend_is_adapter_absent_noio_not_invariant",
        "c2_spine::cases_red_falsifiers::model_missing_backend_is_adapter_absent_noio_not_invariant",
        model_missing_backend_is_adapter_absent_noio_not_invariant,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "model_missing_secret_is_adapter_absent_noio_not_invariant",
        "c2_spine::cases_red_falsifiers::model_missing_secret_is_adapter_absent_noio_not_invariant",
        model_missing_secret_is_adapter_absent_noio_not_invariant,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "recovery_domain_envelope_counts_nothing_stops_nothing_and_next_claim_succeeds",
        "c2_spine::cases_red_falsifiers::recovery_domain_envelope_counts_nothing_stops_nothing_and_next_claim_succeeds",
        recovery_domain_envelope_counts_nothing_stops_nothing_and_next_claim_succeeds,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "recovery_request_key_is_scoped_and_owner_nonced_across_owner_instances",
        "c2_spine::cases_red_falsifiers::recovery_request_key_is_scoped_and_owner_nonced_across_owner_instances",
        recovery_request_key_is_scoped_and_owner_nonced_across_owner_instances,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "recovery_stats_addition_preserves_arbitrary_precision_overflow_boundary",
        "c2_spine::cases_red_falsifiers::recovery_stats_addition_preserves_arbitrary_precision_overflow_boundary",
        recovery_stats_addition_preserves_arbitrary_precision_overflow_boundary,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "v2_per_tool_timeout_overrides_plugin_default_for_invoke_lease_and_execution",
        "c2_spine::cases_red_falsifiers::v2_per_tool_timeout_overrides_plugin_default_for_invoke_lease_and_execution",
        v2_per_tool_timeout_overrides_plugin_default_for_invoke_lease_and_execution,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "provider_secret_is_a_known_secret_for_tool_environment_scrubbing",
        "c2_spine::cases_red_falsifiers::provider_secret_is_a_known_secret_for_tool_environment_scrubbing",
        provider_secret_is_a_known_secret_for_tool_environment_scrubbing,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "non_utf8_environment_probe_child",
        "c2_spine::cases_red_falsifiers::non_utf8_environment_probe_child",
        non_utf8_environment_probe_child,
    ),
    crate::evidence::Case::new(
        "red_falsifiers",
        "non_utf8_process_environment_is_filtered_not_panicked",
        "c2_spine::cases_red_falsifiers::non_utf8_process_environment_is_filtered_not_panicked",
        non_utf8_process_environment_is_filtered_not_panicked,
    ),
];
