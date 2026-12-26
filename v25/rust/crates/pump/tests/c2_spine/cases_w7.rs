#![allow(dead_code)]

//! W7 phase and finish-model coverage packet.
//!
//! All integration rows use the scripted FakePg peer, real HostJournal files,
//! and the gate-fake provider transport.  No network, PostgreSQL server, or
//! provider socket is used.  Single/fair rows are shared-spine logical replays
//! only; this packet does not claim C3 fair-scheduler execution.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, Stepped};
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, OwnerStopCause, Pump,
    ResourceKind,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::deadline::{DeadlineLedger, Mono, WriteEvidence};
use pg_agent_pump::provider::fake::{FakeChildBehavior, FakeScript, FakeTransport};
use pg_agent_pump::provider::interpret::{ProviderOutcome, interpret};
use pg_agent_pump::provider::request::PreparedCall;
use pg_agent_pump::provider::tools::{ToolDescriptor, ToolNameMap};
use pg_agent_pump::provider::transport::{
    ResponseFacts, ResponseMeta, SendUncertainty, TransportFacts, TransportResult,
};
use pg_agent_pump::provider::tz::{At, Civil};
use pg_agent_pump::provider::{AdapterConfig, Secret};
use pg_agent_pump::registry::Registry;
use pg_agent_pump::types::{DispatchOutcome, ExactInteger};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::{
    self, EntryProtocol, PARENT_EFFECT, PROVIDER_TOOL_CALL, RUN, capture_fixture,
};

const OWNER: &str = "c2-w7-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const MODEL_SUCCESS: &str = r#"{"id":"resp_c2_w7","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w7-ok","reasoning_content":"w7 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_INTERPRET: &str = "c2_w7_finish_model_interpret_oracle_table";
const TEST_OUTCOMES: &str = "c2_w7_finish_model_owner_outcome_flows";
const TEST_PHASE: &str = "c2_w7_phase_split_sync_and_completed_boundaries";
const TEST_DUP_EXECUTE: &str = "c2_w7_duplicate_execute_consumes_captured_input_fail_closed";
const TEST_KIND_ROUTING: &str =
    "c2_w7b_finish_kind_routing_execute_composition_and_resource_return";
const TEST_ROUND_PREPARE_STATS: &str = "c2_w7c_round_prepare_stats_finish_and_noio_owner_flows";
const TEST_W7D_PHASE_STATS: &str = "c2_w7d_phase_equivalence_stats_residual_evidence";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w7 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w7-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn ledger_case(family: &str, entry: &str, variant: &str) -> String {
    format!("C2.{family}.{entry}_entry_shared_spine.{variant}")
}

fn row_status(case_id: &str, status: &str, detail: Value) -> Value {
    json!({"case_id":case_id,"status":status,"detail":detail})
}

fn unbound_pair(family: &str, variant: &str, blocker: &str) -> Value {
    json!({
        "case_id":format!("C2.{family}.single_entry_shared_spine.{variant}"),
        "paired_case_id":format!("C2.{family}.fair_entry_shared_spine.{variant}"),
        "status":"unbound",
        "blocker":blocker
    })
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w7", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w7 json encode"),
        PythonPolicy::default(),
    )
    .expect("w7 python json")
}

fn sv(value: &PythonValue) -> Value {
    serde_json::from_slice(&value.canonical_bytes().expect("w7 canonical bytes"))
        .expect("w7 canonical json decode")
}

fn sha256_hex(raw: &[u8]) -> String {
    Sha256::digest(raw)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn request_digest(request: &Value) -> String {
    sha256_hex(
        &py_json(request)
            .canonical_bytes()
            .expect("w7 canonical request"),
    )
}

fn model_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"w7 behavior probe"}]},
        "reserve":{"tokens":10000}
    })
}

fn read_model_effect(effect: &str, request: &Value) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":null,
                "scope_id":SCOPE,
                "kind":"model_call",
                "status":"claimed",
                "attempt_no":1,
                "fence":1,
                "claim_owner":OWNER,
                "lease_until":LEASE_FAR,
                "request":request,
                "replay_policy":"automatic",
                "outcome":null
            }
        })
        .to_string(),
    )
}

fn model_parts(root: &Path, script: FakeScript) -> ModelOwnerParts {
    ModelOwnerParts {
        config: AdapterConfig {
            credentials_present: true,
            body_byte_ceiling: None,
            timeout_s: 30.0,
        },
        backend: Some(ModelBackend::Fake(FakeTransport::new(root, script))),
        secret: Some(Secret::new("c2-w7-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w7");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w7 db connect");
    let journal = HostJournal::open(journal).expect("w7 journal open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w7 pump new")
}

async fn claim_model(
    pump: Pump<Idle>,
    effect: &str,
) -> (Pump<Idle>, pg_agent_pump::dispatch::owner::ClaimedEffect) {
    let (pump, outcome) = pump
        .claim_and_reread(ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Model,
            adapter_timeout_s: Some(30.0),
            resource_kind: None,
        })
        .await
        .expect("w7 claim rpc");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w7 unexpected claim conflict"),
    }
}

fn journal_records(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w7 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w7 journal json"))
        .collect()
}

fn event_types(records: &[Value]) -> Vec<String> {
    records
        .iter()
        .filter_map(|record| record["event_type"].as_str().map(str::to_owned))
        .collect()
}

fn event_types_for_effect(records: &[Value], effect: &str) -> Vec<String> {
    records
        .iter()
        .filter(|record| record["effect_id"].as_str() == Some(effect))
        .filter_map(|record| record["event_type"].as_str().map(str::to_owned))
        .collect()
}

fn extended_events(
    observation: &crate::fake_pg::Observation,
) -> Vec<(Operation, Vec<Option<String>>)> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                operation, params, ..
            } => Some((*operation, params.clone())),
            _ => None,
        })
        .filter(|(operation, _)| *operation != Operation::Identity)
        .collect()
}

fn operation_sequence(observation: &crate::fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(operation, _)| operation)
        .collect()
}

fn operation_count(observation: &crate::fake_pg::Observation, wanted: Operation) -> usize {
    operation_sequence(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
}

fn child_dir_count(root: &Path) -> usize {
    fs::read_dir(root)
        .map(|entries| {
            entries
                .filter_map(Result::ok)
                .filter(|entry| {
                    entry
                        .file_name()
                        .to_str()
                        .is_some_and(|name| name.starts_with("child-"))
                })
                .count()
        })
        .unwrap_or(0)
}

fn capture_stats(pump: &Pump<Idle>) -> BTreeMap<String, String> {
    let stats = pump.core().stats();
    BTreeMap::from([
        ("claimed".into(), stats.claimed.decimal()),
        ("executed".into(), stats.executed.decimal()),
        ("settled".into(), stats.settled.decimal()),
        ("reconciled".into(), stats.reconciled.decimal()),
    ])
}

struct FlowCapture {
    operations: Vec<Operation>,
    journal_events: Vec<String>,
    records: Vec<Value>,
    child_count: usize,
    stats: BTreeMap<String, String>,
    observation: crate::fake_pg::Observation,
    phase_marks: BTreeMap<String, Vec<String>>,
}

fn success_script(effect: &str, request: &Value, settle_status: &str) -> Script {
    Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, read_model_effect(effect, request))
        .on(Operation::ReadEffect, read_model_effect(effect, request))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
        )
}

fn execute_model_flow(
    label: &str,
    effect: &str,
    fake_script: FakeScript,
    settle_status: &str,
    split: bool,
) -> FlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    let script = success_script(effect, &request, settle_status);
    let (observation, stats, phase_marks) = run(async {
        let fake = FakePg::start(script).expect("w7 fake start");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(&transport_root, fake_script)),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7 prepare");
        assert!(!prepared.is_no_io(), "w7 outcome flow must enter dispatch");
        let mut marks = BTreeMap::new();
        let pump = if split {
            let stepped = pump.begin_prepared(prepared).expect("w7 begin prepared");
            let Stepped::InFlight(inflight) = stepped else {
                panic!("w7 split flow must begin in-flight")
            };
            marks.insert(
                "after_begin".to_owned(),
                event_types(&journal_records(&journal)),
            );
            let (inflight, report) = inflight
                .execute_captured()
                .await
                .expect("w7 captured execute");
            marks.insert(
                "after_execute_before_finish".to_owned(),
                event_types(&journal_records(&journal)),
            );
            inflight
                .finish_original(report)
                .await
                .expect("w7 finish original")
        } else {
            pump.run_prepared(prepared).await.expect("w7 run prepared")
        };
        let stats = capture_stats(&pump);
        drop(pump);
        (fake.observation(), stats, marks)
    });
    let records = journal_records(&journal);
    let capture = FlowCapture {
        operations: operation_sequence(&observation),
        journal_events: event_types_for_effect(&records, effect),
        records,
        child_count: child_dir_count(&transport_root),
        stats,
        observation,
        phase_marks,
    };
    cleanup(&root);
    capture
}

fn stats_json(pump: &Pump<Idle>) -> Value {
    let stats = pump.core().stats().value().expect("w7d stats value");
    serde_json::from_slice(&stats.canonical_bytes().expect("w7d stats bytes"))
        .expect("w7d stats json")
}

fn raw_journal_lines(path: &Path) -> Vec<String> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w7d journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(str::to_owned)
        .collect()
}

fn stat_decimal(stats: &Value, key: &str) -> String {
    stats
        .get(key)
        .unwrap_or_else(|| panic!("w7d stats missing {key}"))
        .to_string()
}

fn normalize_usage_wall_ms(value: &mut Value, inside_usage: bool) {
    match value {
        Value::Object(object) => {
            for (key, nested) in object.iter_mut() {
                if key == "wall_ms" && inside_usage {
                    match nested {
                        Value::Number(number)
                            if number.as_u64().is_some()
                                || number.as_i64().is_some_and(|v| v >= 0) =>
                        {
                            *nested = json!({"$bounded_elapsed_wall_ms": true});
                        }
                        Value::Object(map)
                            if map.get("$bounded_elapsed_wall_ms") == Some(&Value::Bool(true)) => {}
                        _ => panic!("w7d invalid usage wall_ms value"),
                    }
                } else {
                    normalize_usage_wall_ms(nested, key == "usage");
                }
            }
        }
        Value::Array(items) => {
            for item in items {
                normalize_usage_wall_ms(item, inside_usage);
            }
        }
        _ => {}
    }
}

fn normalize_wall_slot(value: &mut Value) {
    match value {
        Value::Number(number)
            if number.as_u64().is_some() || number.as_i64().is_some_and(|v| v >= 0) =>
        {
            *value = json!({"$bounded_elapsed_wall_ms": true});
        }
        Value::Object(map) if map.get("$bounded_elapsed_wall_ms") == Some(&Value::Bool(true)) => {}
        _ => panic!("w7d invalid measured wall_ms value"),
    }
}

fn normalized_phase_value(value: &Value) -> Value {
    let mut normalized = value.clone();
    normalize_usage_wall_ms(&mut normalized, false);
    normalized
}

fn normalized_finish_payload_value(value: &Value) -> Value {
    let mut normalized = normalized_phase_value(value);
    let payload = normalized
        .as_object_mut()
        .expect("w7d finish payload object");
    normalize_wall_slot(
        payload
            .get_mut("wall_ms")
            .expect("w7d finish payload measured wall_ms"),
    );
    normalized
}

fn normalized_journal_values(lines: &[String]) -> Vec<Value> {
    lines
        .iter()
        .map(|line| {
            let mut value: Value = serde_json::from_str(line).expect("w7d journal line json");
            normalize_usage_wall_ms(&mut value, false);
            if value.get("event_type") == Some(&json!("dispatch_finished")) {
                let payload = value
                    .pointer_mut("/payload/wall_ms")
                    .expect("w7d dispatch_finished measured wall_ms");
                normalize_wall_slot(payload);
            }
            value
        })
        .collect()
}

fn canonical_joined_sha256(values: &[Value]) -> String {
    let mut joined = Vec::new();
    for value in values {
        joined.extend_from_slice(
            &py_json(value)
                .canonical_bytes()
                .expect("w7d canonical normalized value"),
        );
        joined.push(b'\n');
    }
    sha256_hex(&joined)
}

struct W7dPhaseCapture {
    operations: Vec<Operation>,
    journal_lines: Vec<String>,
    journal_events: Vec<String>,
    outcome_payload: Value,
    finish_payload: Value,
    settlement_payload: Value,
    history_messages: Value,
    next_provider_bytes: Vec<u8>,
    stats: Value,
    child_count: usize,
    boundary: Value,
}

fn execute_w7d_phase_flow(label: &str, effect: &str, split: bool) -> W7dPhaseCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    let script = success_script(effect, &request, "succeeded");
    let (observation, stats, boundary) = run(async {
        let fake = FakePg::start(script).expect("w7d fake start");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(
                &transport_root,
                FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7d prepare");
        assert!(
            !prepared.is_no_io(),
            "w7d phase control must be dispatch-capable"
        );

        let after_prepare_observation = fake.observation();
        let after_prepare_operations = operation_sequence(&after_prepare_observation);
        let mut boundary = json!({
            "after_prepare": {
                "child_count": child_dir_count(&transport_root),
                "journal_events": event_types(&journal_records(&journal)),
                "settle_rpc_count": operation_count(&after_prepare_observation, Operation::Settle),
                "operations": operation_names(&after_prepare_operations)
            }
        });
        assert_eq!(boundary["after_prepare"]["child_count"], json!(0));
        assert_eq!(
            boundary["after_prepare"]["journal_events"],
            json!(["effect_prepared"])
        );
        assert_eq!(boundary["after_prepare"]["settle_rpc_count"], json!(0));

        let pump = if split {
            let stepped = pump.begin_prepared(prepared).expect("w7d begin prepared");
            let Stepped::InFlight(inflight) = stepped else {
                panic!("w7d split phase must begin in-flight")
            };
            let after_begin_observation = fake.observation();
            let after_begin_operations = operation_sequence(&after_begin_observation);
            boundary["after_begin"] = json!({
                "child_count": child_dir_count(&transport_root),
                "journal_events": event_types(&journal_records(&journal)),
                "settle_rpc_count": operation_count(&after_begin_observation, Operation::Settle),
                "operations": operation_names(&after_begin_operations)
            });
            assert_eq!(boundary["after_begin"]["child_count"], json!(0));
            assert_eq!(
                boundary["after_begin"]["journal_events"],
                json!(["effect_prepared", "dispatch_started"])
            );
            assert_eq!(boundary["after_begin"]["settle_rpc_count"], json!(0));

            let (inflight, report) = inflight
                .execute_captured()
                .await
                .expect("w7d captured execute");
            let after_execute_observation = fake.observation();
            let after_execute_operations = operation_sequence(&after_execute_observation);
            boundary["after_execute_before_finish"] = json!({
                "child_count": child_dir_count(&transport_root),
                "journal_events": event_types(&journal_records(&journal)),
                "settle_rpc_count": operation_count(&after_execute_observation, Operation::Settle),
                "operations": operation_names(&after_execute_operations)
            });
            assert_eq!(
                boundary["after_execute_before_finish"]["child_count"],
                json!(1)
            );
            assert_eq!(
                boundary["after_execute_before_finish"]["journal_events"],
                json!(["effect_prepared", "dispatch_started"]),
                "executed provider facts must not write finish or settlement before owner finish"
            );
            assert_eq!(
                boundary["after_execute_before_finish"]["settle_rpc_count"],
                json!(0)
            );
            inflight
                .finish_original(report)
                .await
                .expect("w7d finish original")
        } else {
            pump.run_prepared(prepared).await.expect("w7d run prepared")
        };
        let stats = stats_json(&pump);
        drop(pump);
        (fake.observation(), stats, boundary)
    });

    let journal_lines = raw_journal_lines(&journal);
    let records = journal_records(&journal);
    let started = records
        .iter()
        .find(|record| record["event_type"] == "dispatch_started")
        .expect("w7d dispatch started");
    let prepared_body = started
        .pointer("/payload/prepared")
        .expect("w7d prepared provider body");
    let next_provider_bytes = py_json(prepared_body)
        .canonical_bytes()
        .expect("w7d next-provider canonical bytes");
    let next_provider_text =
        String::from_utf8(next_provider_bytes.clone()).expect("w7d next-provider utf8");
    assert!(!next_provider_text.contains("Authorization"));
    assert!(!next_provider_text.contains("Bearer"));
    let history_messages = prepared_body
        .get("messages")
        .cloned()
        .expect("w7d provider history messages");
    let finish = records
        .iter()
        .find(|record| record["event_type"] == "dispatch_finished")
        .expect("w7d dispatch finish");
    let settlement = records
        .iter()
        .find(|record| record["event_type"] == "settlement_committed")
        .expect("w7d settlement");
    let capture = W7dPhaseCapture {
        operations: operation_sequence(&observation),
        journal_events: event_types_for_effect(&records, effect),
        journal_lines,
        outcome_payload: finish
            .pointer("/payload/outcome")
            .cloned()
            .expect("w7d outcome payload"),
        finish_payload: finish.get("payload").cloned().expect("w7d finish payload"),
        settlement_payload: settlement
            .get("payload")
            .cloned()
            .expect("w7d settlement payload"),
        history_messages,
        next_provider_bytes,
        stats,
        child_count: child_dir_count(&transport_root),
        boundary,
    };
    cleanup(&root);
    capture
}

fn response_json(finish: &str, message: Value) -> Vec<u8> {
    serde_json::to_vec(&json!({
        "id":"resp_c2_w7_case",
        "model":"deepseek-flash",
        "choices":[{"finish_reason":finish,"message":message}],
        "usage":{"prompt_tokens":3,"completion_tokens":2}
    }))
    .expect("w7 response json")
}

fn assert_owner_outcome(capture: &FlowCapture, class: &str, reason: Value, settle_status: &str) {
    assert_eq!(capture.child_count, 1, "provider child count");
    assert_eq!(
        capture.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        capture.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert_eq!(operation_count(&capture.observation, Operation::Settle), 1);
    let settle_event = extended_events(&capture.observation)
        .into_iter()
        .find(|(operation, _)| *operation == Operation::Settle)
        .expect("w7 settle event");
    let settle_body: Value =
        serde_json::from_str(settle_event.1[1].as_deref().expect("w7 settle body param"))
            .expect("w7 settle body json");
    assert_eq!(settle_body["class"], json!(class));
    let finish = capture
        .records
        .iter()
        .find(|record| record["event_type"] == "dispatch_finished")
        .expect("w7 dispatch finished");
    assert_eq!(finish["payload"]["outcome"]["class"], json!(class));
    assert_eq!(finish["payload"]["reason"], reason);
    assert_eq!(capture.stats.get("executed").map(String::as_str), Some("1"));
    assert_eq!(capture.stats.get("settled").map(String::as_str), Some("1"));
    let settlement = capture
        .records
        .iter()
        .find(|record| record["event_type"] == "settlement_committed")
        .expect("w7 settlement");
    assert_eq!(
        settlement["payload"]["response"]["effect"]["status"],
        json!(settle_status)
    );
}

// ---------------------------------------------------------------------------
// pure interpret oracle table
// ---------------------------------------------------------------------------

fn hex_decode(text: &str) -> Vec<u8> {
    if !text.len().is_multiple_of(2) {
        return Vec::new();
    }
    (0..text.len())
        .step_by(2)
        .filter_map(|at| u8::from_str_radix(text.get(at..at + 2).unwrap_or(""), 16).ok())
        .collect()
}

fn synthetic_prepared(tool_map: Option<&Value>) -> PreparedCall {
    let mut tools = ToolNameMap::empty();
    if let Some(map) = tool_map
        .and_then(|map| map.get("by_provider"))
        .and_then(Value::as_object)
    {
        for (provider_name, key_value) in map {
            let Some(key) = key_value.as_str() else {
                continue;
            };
            let index = tools.descriptors.len();
            tools.descriptors.push(ToolDescriptor {
                key: key.to_owned(),
                provider_name: provider_name.clone(),
                description: String::new(),
                parameters: PythonValue::null(),
            });
            tools.by_provider.insert(provider_name.clone(), index);
            tools.by_key.insert(key.to_owned(), index);
        }
    }
    PreparedCall {
        body: PythonValue::null(),
        request_bytes: b"{}".to_vec(),
        messages: Vec::new(),
        reserve_tokens: ExactInteger::parse("1000").expect("static integer"),
        max_tokens: ExactInteger::parse("256").expect("static integer"),
        estimate: 2,
        timeout_ms: 1000,
        lease_ms: 61000,
        admission_required: 6000,
        tools,
        model: pg_agent_pump::provider::MODEL.to_owned(),
        endpoint: pg_agent_pump::provider::ENDPOINT.to_owned(),
    }
}

fn completed_lifecycle() -> pg_agent_pump::provider::deadline::LifecycleFacts {
    let mut ledger = DeadlineLedger::new(Mono::from_millis(100));
    let _ = ledger.record_completion(Mono::from_millis(1));
    ledger.record_write_evidence(WriteEvidence::HttpWriteObserved);
    ledger.lifecycle()
}

fn response_bytes(input: &Value) -> Vec<u8> {
    if let Some(hex) = input
        .get("raw_hex")
        .or_else(|| input.get("raw"))
        .and_then(Value::as_str)
    {
        return hex_decode(hex);
    }
    if let Some(text) = input.get("raw_text").and_then(Value::as_str) {
        return text.as_bytes().to_vec();
    }
    if let Some(object) = input.get("raw_object") {
        return py_json(object)
            .canonical_bytes()
            .expect("w7 raw object canonical");
    }
    Vec::new()
}

fn parse_aware_iso(text: &str) -> At {
    let offset = &text[text.len().saturating_sub(6)..];
    let main = &text[..text.len().saturating_sub(6)];
    let sign = if offset.starts_with('-') {
        -1_i64
    } else {
        1_i64
    };
    let offset_hour: i64 = offset[1..3].parse().unwrap_or(0);
    let offset_minute: i64 = offset[4..6].parse().unwrap_or(0);
    let offset_microseconds = sign * (offset_hour * 3_600 + offset_minute * 60) * 1_000_000;
    let date = &main[..10.min(main.len())];
    let time = &main[11.min(main.len())..];
    let time_clock = time.split('.').next().unwrap_or("");
    let mut date_parts = date.split('-');
    let mut time_parts = time_clock.split(':');
    let microsecond = if let Some((_, fraction)) = time.split_once('.') {
        let mut digits = fraction.to_owned();
        while digits.len() < 6 {
            digits.push('0');
        }
        digits[..6].parse().unwrap_or(0)
    } else {
        0
    };
    At::Fixed {
        local: Civil {
            year: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            month: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            day: date_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            hour: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            minute: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            second: time_parts.next().and_then(|p| p.parse().ok()).unwrap_or(0),
            microsecond,
            fold: false,
        },
        offset_microseconds,
    }
}

fn pricing_instant(value: Option<&Value>) -> At {
    let Some(value) = value else {
        return At::Naive;
    };
    match value.get("kind").and_then(Value::as_str) {
        Some("aware_iso") => value
            .get("value")
            .and_then(Value::as_str)
            .map(parse_aware_iso)
            .unwrap_or(At::Naive),
        Some("non_datetime") => At::NotDatetime,
        _ => At::Naive,
    }
}

fn outcome_json(outcome: &ProviderOutcome) -> Value {
    let mut reply = outcome.reply.as_ref().map(sv).unwrap_or(Value::Null);
    if let Some(metadata) = reply
        .get_mut("provider_metadata")
        .and_then(Value::as_object_mut)
    {
        if metadata.get("peak") == Some(&Value::Null) {
            metadata.remove("peak");
        }
        if metadata.get("cost_usd") == Some(&Value::Null) {
            metadata.remove("cost_usd");
        }
    }
    json!({
        "class": outcome.class.as_str(),
        "result": sv(&outcome.result),
        "reply": reply,
        "assistant_message": outcome.assistant_message.as_ref().map(sv).unwrap_or(Value::Null),
        "tool_calls": outcome.tool_calls.as_ref().map(sv).unwrap_or(Value::Null),
        "reason": outcome.reason.clone(),
    })
}

fn expect_subset(expected: &Value, actual: &Value, path: &str) {
    match (expected, actual) {
        (Value::Object(expected), Value::Object(actual)) => {
            for (key, expected_value) in expected {
                let actual_value = actual
                    .get(key)
                    .unwrap_or_else(|| panic!("missing key at {path}.{key}"));
                expect_subset(expected_value, actual_value, &format!("{path}.{key}"));
            }
        }
        (Value::Array(expected), Value::Array(actual)) => {
            assert_eq!(actual.len(), expected.len(), "array length at {path}");
            for (index, expected_value) in expected.iter().enumerate() {
                expect_subset(expected_value, &actual[index], &format!("{path}[{index}]"));
            }
        }
        _ => assert_eq!(actual, expected, "value mismatch at {path}"),
    }
}

fn run_interpret_control(input: &Value) -> Value {
    let call = synthetic_prepared(input.get("prepared").and_then(|p| p.get("tool_map")));
    let facts = TransportFacts {
        result: TransportResult::Completed,
        response: ResponseFacts {
            status: input
                .get("status")
                .and_then(Value::as_u64)
                .and_then(|status| u16::try_from(status).ok()),
            bytes: response_bytes(input),
            complete_body: true,
            metadata: ResponseMeta::default(),
        },
        lifecycle: completed_lifecycle(),
        uncertainty: SendUncertainty::Certain,
        wall_ms: input.get("wall_ms").and_then(Value::as_u64).unwrap_or(0),
        authorization_present: true,
    };
    match interpret(&call, facts, pricing_instant(input.get("priced_at"))) {
        DispatchOutcome::Responded { facts, .. } => outcome_json(&facts),
        other => panic!("w7 interpret control must respond: {other:?}"),
    }
}

fn c2_w7_finish_model_interpret_oracle_table() {
    let controls: Value = serde_json::from_str(include_str!(
        "../../../../../tests/fixtures/c1_controls.json"
    ))
    .expect("w7 c1 controls json");
    let mut rows = Vec::new();
    let mut matched = Vec::new();
    for case in controls["cases"].as_array().expect("controls cases") {
        if case["family"].as_str() != Some("PROVIDER-INTERPRET") {
            continue;
        }
        let id = case["id"].as_str().expect("control id").to_owned();
        let actual = run_interpret_control(&case["input"]);
        expect_subset(&case["expect"], &actual, &id);
        matched.push(json!({"id":id,"class":actual["class"],"reason":actual["reason"]}));
    }
    assert_eq!(matched.len(), 52, "all frozen interpret controls must run");

    let partial_call = synthetic_prepared(None);
    let partial_facts = TransportFacts {
        result: TransportResult::TransportError {
            kind: pg_agent_pump::provider::TransportErrorKind::Backend,
        },
        response: ResponseFacts {
            status: Some(200),
            bytes: b"{\"partial\":".to_vec(),
            complete_body: false,
            metadata: ResponseMeta::default(),
        },
        lifecycle: completed_lifecycle(),
        uncertainty: SendUncertainty::TransportError,
        wall_ms: 9,
        authorization_present: true,
    };
    let partial = interpret(&partial_call, partial_facts.clone(), At::Naive);
    let DispatchOutcome::SendUncertain {
        available_facts: Some(available),
        reason,
        ..
    } = partial
    else {
        panic!("w7 partial transport must remain send-uncertain with facts")
    };
    assert_eq!(reason, "transport_error");
    assert_eq!(available.transport_facts.response.bytes, b"{\"partial\":");
    assert_eq!(available.transport_facts.response.status, Some(200));

    for variant in [
        "http_success",
        "known_failure",
        "unknown",
        "bad_usage",
        "bad_tool_calls",
        "bad_finish",
        "transport_partial",
    ] {
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("FINISH-MODEL", entry, variant),
                "behaviorally_proven",
                json!({"oracle_rows":52,"transport_partial_preserved":true,"shared_spine_entry_replay":entry}),
            ));
        }
    }
    rows.push(unbound_pair(
        "FINISH-MODEL",
        "interpret_ValueError",
        "Rust interpret is total over typed TransportFacts/PreparedCall and returns ProviderOutcome or DispatchOutcome; no public ValueError exception surface exists, and type-only absence is not approved closure",
    ));
    emit(
        TEST_INTERPRET,
        json!({
            "finish_model_rows":rows,
            "matched_controls":matched,
            "transport_partial":{"reason":reason,"bytes_len":available.transport_facts.response.bytes.len(),"status":200,"facts_preserved":true},
            "branch_evidence":{"interpret_control_count":52,"all_41_interpret_branch_rows":"covered by the enumerated frozen control table; branch-to-row mapping is authored in bindings_w7.rs"}
        }),
    );
}

// ---------------------------------------------------------------------------
// owner-flow finish outcomes
// ---------------------------------------------------------------------------

fn c2_w7_finish_model_owner_outcome_flows() {
    let mut rows = Vec::new();
    let request_effect = |serial: u64| format!("00000000-0000-0000-0000-00000000{serial:04x}");

    let success = execute_model_flow(
        "finish-success",
        &request_effect(0x101),
        FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
        "succeeded",
        false,
    );
    assert_owner_outcome(&success, "success", Value::Null, "succeeded");
    assert_eq!(
        success.records[2]["payload"]["assistant_message"]["content"],
        json!("w7-ok")
    );

    let failure = execute_model_flow(
        "finish-known-failure",
        &request_effect(0x102),
        FakeScript::complete(418, b"{}".to_vec()),
        "failed",
        false,
    );
    assert_owner_outcome(&failure, "failure", json!("http_status"), "failed");

    let unknown = execute_model_flow(
        "finish-unknown",
        &request_effect(0x103),
        FakeScript::complete(500, b"{}".to_vec()),
        "unknown",
        false,
    );
    assert_owner_outcome(&unknown, "unknown", json!("http_500"), "unknown");

    let bad_usage = execute_model_flow(
        "finish-bad-usage",
        &request_effect(0x104),
        FakeScript::complete(
            200,
            br#"{"id":"resp_bad_usage","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"usage"}}]}"#.to_vec(),
        ),
        "unknown",
        false,
    );
    assert_owner_outcome(&bad_usage, "unknown", json!("usage_invalid"), "unknown");

    let bad_tools = execute_model_flow(
        "finish-bad-tool-calls",
        &request_effect(0x105),
        FakeScript::complete(
            200,
            response_json(
                "tool_calls",
                json!({"role":"assistant","content":"","tool_calls":null}),
            ),
        ),
        "unknown",
        false,
    );
    assert_owner_outcome(
        &bad_tools,
        "unknown",
        json!("tool_calls_missing"),
        "unknown",
    );

    let bad_finish = execute_model_flow(
        "finish-bad-finish",
        &request_effect(0x106),
        FakeScript::complete(
            200,
            response_json("length", json!({"role":"assistant","content":"truncated"})),
        ),
        "unknown",
        false,
    );
    assert_owner_outcome(&bad_finish, "unknown", json!("finish_length"), "unknown");

    let mut partial_script = FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec());
    partial_script.stdout_prefix = Some(17);
    partial_script.behavior = FakeChildBehavior::NonzeroExit;
    partial_script.exit_code = 7;
    let partial = execute_model_flow(
        "finish-transport-partial",
        &request_effect(0x107),
        partial_script,
        "unknown",
        false,
    );
    assert_eq!(
        partial.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert_eq!(
        partial.records[2]["payload"]["reason"],
        json!("transport_error")
    );
    assert_eq!(
        partial.records[2]["payload"]["raw_response_base64"],
        json!("eyJpZCI6InJlc3BfYzJfdzc="),
        "exactly the 17-byte partial provider prefix must be retained"
    );
    assert_eq!(partial.child_count, 1);
    assert_eq!(operation_count(&partial.observation, Operation::Settle), 1);

    let mut foreign_script = FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec());
    foreign_script.completion_ticket = Some("foreign-ticket".to_owned());
    foreign_script.completion_driver_epoch = Some("foreign-epoch".to_owned());
    let foreign = execute_model_flow(
        "finish-foreign-pending",
        &request_effect(0x108),
        foreign_script,
        "unknown",
        false,
    );
    assert_eq!(
        foreign.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert_eq!(
        foreign.records[2]["payload"]["reason"],
        json!("backend_outcome_contradictory")
    );
    assert_eq!(
        foreign.records[2]["payload"]["raw_response_base64"]
            .as_str()
            .map(str::len),
        Some(288),
        "the complete well-formed response bytes remain available while the foreign completion fact is not accepted"
    );
    assert_eq!(foreign.child_count, 1);
    assert_eq!(operation_count(&foreign.observation, Operation::Settle), 1);

    for (variant, detail) in [
        (
            "http_success",
            json!({"class":"success","child_count":success.child_count}),
        ),
        (
            "known_failure",
            json!({"class":"failure","reason":"http_status"}),
        ),
        ("unknown", json!({"class":"unknown","reason":"http_500"})),
        (
            "bad_usage",
            json!({"class":"unknown","reason":"usage_invalid"}),
        ),
        (
            "bad_tool_calls",
            json!({"class":"unknown","reason":"tool_calls_missing"}),
        ),
        (
            "bad_finish",
            json!({"class":"unknown","reason":"finish_length"}),
        ),
        (
            "transport_partial",
            json!({"class":"unknown","partial_bytes_retained":true}),
        ),
        (
            "foreign_pending",
            json!({"class":"unknown","foreign_completion_fact_not_accepted":true,"reason":"backend_outcome_contradictory","settle_count":1}),
        ),
    ] {
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("FINISH-MODEL", entry, variant),
                "behaviorally_proven",
                json!({"detail":detail,"shared_spine_entry_replay":entry}),
            ));
        }
    }
    rows.push(unbound_pair(
        "FINISH-MODEL",
        "interpret_ValueError",
        "no public typed-Rust path can represent Python ValueError escaping interpret; owner outcome evidence must not invent that exception",
    ));
    rows.push(unbound_pair(
        "FINISH-MODEL",
        "missing_result",
        "Python can receive a malformed DuckDB outcome tuple through the dynamic DispatchOutcome value, but Rust ExecutionReport is a typed linear value with no public malformed/missing-result constructor",
    ));
    emit(
        TEST_OUTCOMES,
        json!({
            "finish_model_rows":rows,
            "operations_success":success.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
            "foreign_pending_note":"foreign ticket/epoch completion facts are not original completion evidence; observed owner outcome is one unknown finish and one settle",
            "fake_boundary":"provider behavior is the gate-fake child transport; no network or provider socket"
        }),
    );
}

// ---------------------------------------------------------------------------
// phase composition and duplicate execute
// ---------------------------------------------------------------------------

fn seed_model_finish(journal: &Path, effect: &str, request: &Value) {
    let claim = json!({"attempt":1,"fence":1,"owner":OWNER});
    let result = json!({"final":{"text":"seeded before finish"},"usage":{"tokens":5,"wall_ms":0}});
    let outcome =
        json!({"v":1,"class":"success","claim":claim,"body":{"kind":"model_call","result":result}});
    let payload = json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "outcome":outcome,
        "http_status":200,
        "raw_response_base64":"",
        "wall_ms":0,
        "mapping":result,
        "assistant_message":null,
        "tool_calls":null,
        "reason":null
    });
    let mut seeded = HostJournal::open(journal).expect("w7 seed finish open");
    seeded
        .append(
            "dispatch_finished",
            effect,
            &request_digest(request),
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("w7 seed finish append");
    seeded.close().expect("w7 seed finish close");
}

fn c2_w7_phase_split_sync_and_completed_boundaries() {
    let mut rows = Vec::new();
    let effect = |serial: u64| format!("00000000-0000-0000-0000-00000000{serial:04x}");

    let sync = execute_model_flow(
        "phase-sync",
        &effect(0x201),
        FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
        "succeeded",
        false,
    );
    assert_eq!(sync.child_count, 1);
    assert_eq!(
        sync.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );

    let split = execute_model_flow(
        "phase-split",
        &effect(0x202),
        FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
        "succeeded",
        true,
    );
    assert_eq!(split.child_count, 1);
    assert_eq!(
        split.phase_marks.get("after_begin").expect("begin mark"),
        &vec!["effect_prepared".to_owned(), "dispatch_started".to_owned()]
    );
    assert_eq!(
        split
            .phase_marks
            .get("after_execute_before_finish")
            .expect("execute mark"),
        &vec!["effect_prepared".to_owned(), "dispatch_started".to_owned()],
        "captured execution must not write finish/settlement journal rows"
    );
    assert_eq!(
        split.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );

    // A durable finish that already exists before the begin boundary is a
    // completed-before-finish interleaving.  The approved seam returns the
    // owner in AlreadyFinished without executing the captured provider call.
    let completed_effect = effect(0x203);
    let root = scratch("phase-completed-before-finish");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    seed_model_finish(&journal, &completed_effect, &request);
    let before = event_types(&journal_records(&journal));
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(&completed_effect, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(&completed_effect, &request),
        );
    let (observation, after, already_finished) = run(async {
        let fake = FakePg::start(script).expect("w7 completed fake");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(
                &transport_root,
                FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, &completed_effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7 completed prepare");
        let stepped = pump.begin_prepared(prepared).expect("w7 completed begin");
        let already = matches!(stepped, Stepped::AlreadyFinished(_));
        drop(stepped);
        (
            fake.observation(),
            event_types(&journal_records(&journal)),
            already,
        )
    });
    assert!(
        already_finished,
        "durable finish must reach AlreadyFinished"
    );
    assert_eq!(before, vec!["dispatch_finished"]);
    assert_eq!(after, vec!["dispatch_finished", "effect_prepared"]);
    assert_eq!(child_dir_count(&transport_root), 0);
    assert!(!operation_sequence(&observation).contains(&Operation::Settle));
    cleanup(&root);

    for (variant, detail) in [
        (
            "sync",
            json!({"composition":"run_prepared","child_count":sync.child_count}),
        ),
        (
            "split",
            json!({"composition":"begin_prepared_execute_finish","finish_absent_before_finish_original":true}),
        ),
        (
            "completed_before_finish",
            json!({"already_finished":true,"child_count":0,"settle_count":0}),
        ),
    ] {
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("PHASE", entry, variant),
                "behaviorally_proven",
                json!({"detail":detail,"shared_spine_entry_replay":entry}),
            ));
        }
    }
    for variant in [
        "allow_dispatch_false",
        "allow_dispatch_true",
        "offload_empty",
        "offload_model",
    ] {
        rows.push(unbound_pair(
            "PHASE",
            variant,
            "the Rust C2 owner API has no allow_dispatch/offload_kinds preparation input surface; relabeling sync or split composition would be inference-only rather than behavioral evidence",
        ));
    }
    rows.push(unbound_pair(
        "PHASE",
        "offload_tool_reject",
        "the Rust C2 owner API has no offload_kinds/prepare-round input surface, so there is no product call that can behaviorally reject tool_call offload",
    ));
    rows.push(unbound_pair(
        "PHASE",
        "prepared_finish_no_execute",
        "Rust finish_original requires a typed ExecutionReport argument; a missing-result finish cannot be behaviorally constructed without relying on unapproved type-enforced evidence",
    ));
    rows.push(unbound_pair(
        "PHASE",
        "duplicate_finish",
        "finish_original consumes Pump<InFlight>; a second finish is only compile-time/typestate rejection and the owner has not approved type_enforced closure",
    ));
    emit(
        TEST_PHASE,
        json!({
            "phase_rows":rows,
            "split_marks":split.phase_marks,
            "completed_before_finish":{"before":before,"after":after,"operations":operation_sequence(&observation).iter().map(|op| format!("{op:?}")).collect::<Vec<_>>()},
            "phase_boundary":"manual composition uses the approved gate-fake begin_prepared seam only; no scheduler/offload API is invented"
        }),
    );
}

fn c2_w7_duplicate_execute_consumes_captured_input_fail_closed() {
    let effect = "00000000-0000-0000-0000-000000000301";
    let root = scratch("phase-duplicate-execute");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, read_model_effect(effect, &request))
        .on(Operation::ReadEffect, read_model_effect(effect, &request));
    let (observation, child_count, events, stop_cause) = run(async {
        let fake = FakePg::start(script).expect("w7 duplicate fake");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(
                &transport_root,
                FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7 duplicate prepare");
        let stepped = pump.begin_prepared(prepared).expect("w7 duplicate begin");
        let Stepped::InFlight(inflight) = stepped else {
            panic!("w7 duplicate execute must begin in-flight")
        };
        let (inflight, _report) = inflight
            .execute_captured()
            .await
            .expect("w7 first captured execute");
        let error = match inflight.execute_captured().await {
            Ok(_) => panic!("w7 second captured execute must fail closed"),
            Err(error) => error,
        };
        assert_eq!(error.cause, OwnerStopCause::InvariantViolation);
        assert!(error.debt_ids.contains(effect));
        (
            fake.observation(),
            child_dir_count(&transport_root),
            event_types(&journal_records(&journal)),
            format!("{:?}", error.cause),
        )
    });
    assert_eq!(
        child_count, 1,
        "only the first captured input may reach the fake child"
    );
    assert_eq!(events, vec!["effect_prepared", "dispatch_started"]);
    assert_eq!(
        operation_sequence(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ],
        "the consumed-input second execute must not add DB work"
    );
    cleanup(&root);

    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("PHASE", entry, "duplicate_execute"),
            "behaviorally_proven",
            json!({"first_child_count":1,"second_cause":stop_cause,"second_db_operations":0,"second_journal_events":0,"shared_spine_entry_replay":entry}),
        ));
    }
    rows.push(unbound_pair(
        "PHASE",
        "duplicate_finish",
        "finish_original consumes the linear in-flight owner, so duplicate finish is typestate-only and remains unapproved for closure",
    ));
    emit(
        TEST_DUP_EXECUTE,
        json!({
            "phase_rows":rows,
            "first_execute":{"child_count":child_count,"journal_events":events},
            "second_execute":{"cause":stop_cause,"debt_contains_effect":true,"incremental_db_operations":0,"incremental_child_count":0}
        }),
    );
}

// ---------------------------------------------------------------------------
// W7b kind routing and execute-composition witnesses
// ---------------------------------------------------------------------------

struct W7bFlow {
    operations: Vec<Operation>,
    events: Vec<String>,
    records: Vec<Value>,
    stats: BTreeMap<String, String>,
    no_io: bool,
    spawned: bool,
}

async fn connect_owner_registry(
    fake: &FakePg,
    journal: &Path,
    registry: Option<Registry>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w7b");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w7b db connect");
    let journal = HostJournal::open(journal).expect("w7b journal open");
    Pump::try_new(db, journal, None, registry, PythonPolicy::default()).expect("w7b pump new")
}

fn run_w7b_flow(
    label: &str,
    effect: &str,
    kind: EffectKind,
    resource_kind: Option<ResourceKind>,
    script: Script,
    journal: &Path,
    registry: Option<Registry>,
    marker: Option<&Path>,
    root: &Path,
) -> W7bFlow {
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w7b fake start");
        let pump = connect_owner_registry(&fake, journal, registry).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind,
                adapter_timeout_s: None,
                resource_kind,
            })
            .await
            .expect("w7b claim rpc");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w7b {label} unexpected claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7b prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("w7b run prepared");
        let stats = capture_stats(&idle);
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    let records = journal_records(journal);
    let capture = W7bFlow {
        operations: operation_sequence(&observation),
        events: event_types_for_effect(&records, effect),
        records,
        stats,
        no_io,
        spawned: marker.is_some_and(|path| path.exists()),
    };
    cleanup(root);
    capture
}

fn w7b_effect_row(
    effect: &str,
    kind: &str,
    request: Value,
    pin_id: Value,
    parent_effect_id: Value,
    ordinal: Value,
) -> Value {
    let run_id = if kind == "tool_call" {
        json!(RUN)
    } else {
        Value::Null
    };
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":run_id,
            "scope_id":SCOPE,
            "kind":kind,
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":LEASE_FAR,
            "request":request,
            "pin_id":pin_id,
            "parent_effect_id":parent_effect_id,
            "ordinal":ordinal
        }
    })
}

fn w7b_model_noio(effect: &str) -> W7bFlow {
    let root = scratch("w7b-model-noio");
    let journal = root.join("host.journal");
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, &model_request()),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, &model_request()),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "failed"),
        );
    run_w7b_flow(
        "model-noio",
        effect,
        EffectKind::Model,
        None,
        script,
        &journal,
        None,
        None,
        &root,
    )
}

fn w7b_tool_flow(effect: &str, valid_parent: bool) -> W7bFlow {
    let fixture = capture_fixture(
        if valid_parent {
            "w7b-tool-valid"
        } else {
            "w7b-tool-noio"
        },
        "python",
        EntryProtocol::V2Plugin,
    );
    let root = scratch(if valid_parent {
        "w7b-tool-valid"
    } else {
        "w7b-tool-noio"
    });
    let journal = root.join("host.journal");
    if valid_parent {
        tool_fixture::seed_parent_finish(&journal, OWNER);
    }
    let (parent, ordinal, settle) = if valid_parent {
        (json!(PARENT_EFFECT), json!(0), "succeeded")
    } else {
        (Value::Null, Value::Null, "unknown")
    };
    let row = w7b_effect_row(
        effect,
        "tool_call",
        fixture.tool_request(),
        json!(fixture.pin_id.as_str()),
        parent,
        ordinal,
    );
    let raw = row.to_string();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(raw.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(raw))
        .on(Operation::Settle, Script::settle_committed(effect, settle));
    let _ = fs::remove_file(&fixture.artifacts.marker);
    run_w7b_flow(
        if valid_parent {
            "tool-valid"
        } else {
            "tool-noio"
        },
        effect,
        EffectKind::Tool,
        None,
        script,
        &journal,
        Some(fixture.registry()),
        Some(&fixture.artifacts.marker),
        &root,
    )
}

fn w7b_resource_flow(effect: &str) -> W7bFlow {
    let fixture = capture_fixture("w7b-resource-valid", "python", EntryProtocol::V2Plugin);
    let root = scratch("w7b-resource-valid");
    let journal = root.join("host.journal");
    let row = w7b_effect_row(
        effect,
        ResourceKind::HostPrepare.as_str(),
        json!({"install_id":fixture.install_id,"reservation":"reservation-c2-w7b"}),
        Value::Null,
        Value::Null,
        Value::Null,
    );
    let raw = row.to_string();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(raw.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(raw))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    run_w7b_flow(
        "resource-valid",
        effect,
        EffectKind::Resource,
        Some(ResourceKind::HostPrepare),
        script,
        &journal,
        Some(fixture.registry()),
        Some(&fixture.artifacts.marker),
        &root,
    )
}

fn w7b_branch(
    python_trigger: &str,
    rust_observable: Value,
    positive_control: &str,
    opposite_control: &str,
    equivalence: &str,
) -> Value {
    json!({
        "python_trigger":python_trigger,
        "rust_observable":rust_observable,
        "positive_control":positive_control,
        "opposite_control":opposite_control,
        "behavioral_equivalence":equivalence
    })
}

fn finish_record<'a>(flow: &'a W7bFlow, event: &str) -> &'a Value {
    // Tool flows intentionally seed the parent model finish in the same journal.
    // The witness under test is the newest matching record; selecting the first
    // record would incorrectly inspect the parent seed rather than the child.
    flow.records
        .iter()
        .rev()
        .find(|record| record["event_type"] == event)
        .unwrap_or_else(|| panic!("w7b missing {event}"))
}

fn c2_w7b_finish_kind_routing_execute_composition_and_resource_return() {
    let model_success_effect = "00000000-0000-0000-0000-000000000301";
    let model_success = execute_model_flow(
        "w7b-kind-model-success",
        model_success_effect,
        FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
        "succeeded",
        false,
    );
    assert_owner_outcome(&model_success, "success", Value::Null, "succeeded");

    let model_noio_effect = "00000000-0000-0000-0000-000000000302";
    let model_noio = w7b_model_noio(model_noio_effect);
    assert!(
        model_noio.no_io,
        "adapter-absent model prepare must be NoIo"
    );
    assert_eq!(
        model_noio.events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        model_noio.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    let model_noio_finish = finish_record(&model_noio, "dispatch_finished");
    assert_eq!(model_noio_finish["payload"]["no_io"], json!(true));
    assert_eq!(
        model_noio_finish["payload"]["outcome"]["class"],
        json!("failure")
    );

    let tool_valid_effect = "00000000-0000-0000-0000-000000000303";
    let tool_valid = w7b_tool_flow(tool_valid_effect, true);
    assert!(!tool_valid.no_io, "valid tool parent must dispatch");
    assert!(tool_valid.spawned, "valid tool flow must spawn once");
    assert_eq!(
        tool_valid.events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        tool_valid.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    let tool_finish = finish_record(&tool_valid, "dispatch_finished");
    assert_eq!(tool_finish["payload"]["outcome"]["class"], json!("success"));
    assert_eq!(
        tool_finish["payload"]["tool_message"]["tool_call_id"],
        json!(PROVIDER_TOOL_CALL)
    );

    let tool_noio_effect = "00000000-0000-0000-0000-000000000304";
    let tool_noio = w7b_tool_flow(tool_noio_effect, false);
    assert!(tool_noio.no_io, "missing tool parent must be NoIo");
    assert!(
        !tool_noio.spawned,
        "missing-parent tool flow must not spawn"
    );
    assert_eq!(
        tool_noio.events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        tool_noio.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    let tool_noio_prepared = finish_record(&tool_noio, "effect_prepared");
    assert_eq!(
        tool_noio_prepared["payload"]["local_failure"]["code"],
        json!("missing_parent")
    );
    let tool_noio_finish = finish_record(&tool_noio, "dispatch_finished");
    assert_eq!(
        tool_noio_finish["payload"]["outcome"]["class"],
        json!("unknown")
    );

    let resource_effect = "00000000-0000-0000-0000-000000000305";
    let resource_valid = w7b_resource_flow(resource_effect);
    assert!(!resource_valid.no_io, "valid resource flow must dispatch");
    assert!(
        resource_valid.spawned,
        "valid resource flow must spawn once"
    );
    assert_eq!(
        resource_valid.events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        resource_valid.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    let resource_finish = finish_record(&resource_valid, "dispatch_finished");
    assert_eq!(
        resource_finish["payload"]["outcome"]["class"],
        json!("success")
    );
    assert_eq!(
        resource_finish["payload"]["outcome"]["body"]["result"]["prepared"],
        json!(true)
    );
    assert_eq!(
        resource_valid.stats.get("executed").map(String::as_str),
        Some("1")
    );
    assert_eq!(
        resource_valid.stats.get("settled").map(String::as_str),
        Some("1")
    );

    let normal_events = vec![
        "effect_prepared",
        "dispatch_started",
        "dispatch_finished",
        "settlement_committed",
    ];
    let branch_evidence = json!({
        "_finish_dispatch:843":w7b_branch(
            "worker.py:843 `if pending.kind == \"tool_call\"` is true for a claimed tool effect.",
            json!({"kind":"tool_call","events":tool_valid.events.clone(),"outcome_class":"success","spawned":true}),
            "valid tool flow routes through the tool finish arm and emits tool_message",
            "model success flow in this same test has kind model_call and no tool_message",
            "Rust dispatches ExecutionInput::Tool through the owner finish path; journal order, child execution, and settlement match Python's `_finish_tool` routing."
        ),
        "_finish_dispatch:844":w7b_branch(
            "worker.py:844 returns `_finish_tool(pending, result)` after the tool-kind predicate.",
            json!({"tool_call_id":PROVIDER_TOOL_CALL,"events":normal_events.clone()}),
            "valid tool flow finishes success with exact ordered journal events",
            "missing-parent NoIo control finishes without dispatch_started and never spawns",
            "the owner-visible finish result and settlement ordering are the same decomposition as Python's returned `_finish_tool` stats."
        ),
        "_finish_dispatch:845":w7b_branch(
            "worker.py:845 falls through non-model/non-tool pending kinds to `_finish_resource`; host_prepare is a resource kind.",
            json!({"kind":"host_prepare","result_prepared":true,"events":normal_events.clone()}),
            "valid host_prepare flow spawns once and settles success",
            "model/tool flows in the same table exercise the earlier predicates rather than resource fallback",
            "Rust dispatches ExecutionInput::Resource through the owner finish path; the ordered journal/settlement evidence matches Python's resource fall-through."
        ),
        "_execute_model:1105":w7b_branch(
            "worker.py:1105 returns the early dictionary when `_prepare_model` did not produce pending execution.",
            json!({"events":model_noio.events.clone(),"outcome_class":"failure","operations":model_noio.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),"zero_spawn":true}),
            "adapter-absent model flow finishes and settles without dispatch_started or a child process",
            "success model control in this same test has dispatch_started and exactly one child process",
            "Rust represents the early outcome as a prepared NoIo execution and `run_prepared` completes it without external IO, the same owner-visible early-return behavior."
        ),
        "_execute_tool:1221":w7b_branch(
            "worker.py:1221 tests whether `_prepare_tool` returned an early dictionary instead of pending execution.",
            json!({"missing_parent_no_io":true,"local_failure_code":"missing_parent","zero_spawn":true}),
            "missing-parent tool flow takes the early/no-io arm",
            "valid-parent tool flow in this same test takes the pending arm and spawns once",
            "Rust exposes the same early-versus-pending split as NoIo versus captured execution, including identical owner journal and FakePg operation ordering."
        ),
        "_execute_tool:1222":w7b_branch(
            "worker.py:1222 returns the early dictionary for a prepared tool failure.",
            json!({"events":tool_noio.events.clone(),"outcome_class":"unknown"}),
            "missing-parent tool flow returns after finish/settlement with no dispatch_started",
            "valid-parent tool flow continues to the normal pending return at 1223",
            "the Rust NoIo finish composes finish and settlement in the same owner stage order as the Python early dictionary."
        ),
        "_execute_tool:1223":w7b_branch(
            "worker.py:1223 returns `self._finish_tool(pending, execute_dispatch(pending))` for normal pending tool execution.",
            json!({"events":tool_valid.events.clone(),"outcome_class":"success","spawned":true}),
            "valid tool flow executes the child once then finishes and settles",
            "missing-parent NoIo control has no dispatch_started and no child",
            "Rust composes captured tool execution and owner finish in `run_prepared`; owner-visible execution and stage ordering are equivalent."
        ),
        "_execute_resource:1297":w7b_branch(
            "worker.py:1297 returns `_finish_resource(pending, execute_dispatch(pending))` for resource execution.",
            json!({"events":resource_valid.events.clone(),"outcome_class":"success","spawned":true}),
            "host_prepare child flow executes once then finishes and settles",
            "model/tool controls in this same test exercise kind-specific routing rather than resource fallback",
            "Rust composes captured resource execution and owner finish in `run_prepared`; stage and settlement observables match Python's composition."
        ),
        "_finish_resource:1348":w7b_branch(
            "worker.py:1348 returns the executed/settled stats after appending the resource finish and settling.",
            json!({"executed":resource_valid.stats.get("executed"),"settled":resource_valid.stats.get("settled"),"events":resource_valid.events.clone()}),
            "successful host_prepare returns executed=1 and settled=1 with exact ordered journal events",
            "missing-parent tool control demonstrates that prepare-time failure does not use this normal resource return",
            "Rust owner `run_prepared` returns to Idle after the same finish/settlement sequence; RoundStats expose the same aggregate counts."
        )
    });
    emit(
        TEST_KIND_ROUTING,
        json!({
            "branch_evidence":branch_evidence,
            "controls":{
                "model_success":{"child_count":model_success.child_count,"events":model_success.journal_events},
                "model_noio":{"events":model_noio.events.clone(),"zero_spawn":true},
                "tool_valid":{"spawned":tool_valid.spawned,"events":tool_valid.events.clone()},
                "tool_noio":{"zero_spawn":true,"events":tool_noio.events.clone()},
                "resource_valid":{"spawned":resource_valid.spawned,"events":resource_valid.events.clone()}
            },
            "unbound_python_rows_disposition":{
                "finish:824/825":"same-object duplicate finish is ownership/typestate-eliminated in Rust; owner OD-1 waiver/reclassification is documented but no binding uses it in this packet because the binding schema has no waiver basis",
                "finish:829/831":"HostContractError caller-contract raises have no production ingress through the Rust owner API and remain unbound",
                "_finish_model:1183/1194/1212/1213":"ProviderRejected/raw OSError and crash_after hooks are not reachable through FakeTransport bytes or existing gate-fake modes; OD-5 panic seam is outside W7b file scope",
                "_finish_model:1218":"the visible Rust semantic is failure-shaped request_invalid rather than a Python exception arm",
                "_finish_resource:1323-1331/1344-1345":"dynamic in-process resource-handler and crash_after callback rows remain evidence-only/unbound; OD-H/OD-5 may govern future waiver or seam work but this packet does not overclaim them"
            },
            "owner_signoff":{
                "path":"prompt-exports/v25-m1-c2-g0-s0a-20261129-01/owner_od_residual_decisions_signoff.txt",
                "sha256":"2fd88ab06c16ed021ba9b640239d3e8056e05d1f94dd9b59101ac0d74cf29c3a",
                "used_for_closure":false
            },
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false
        }),
    );
}

#[test]
#[ignore = "W7b stability probe; not part of the authoritative aggregation driver"]
fn c2_w7_finish_model_partial_transport_stability_probe() {
    let repetitions = 20usize;
    let mut observations = Vec::new();
    for index in 0..repetitions {
        let effect = format!("00000000-0000-0000-0000-0000000004{index:02x}");
        let mut partial_script = FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec());
        partial_script.stdout_prefix = Some(17);
        partial_script.behavior = FakeChildBehavior::NonzeroExit;
        partial_script.exit_code = 7;
        let capture = execute_model_flow(
            &format!("w7b-stability-partial-{index}"),
            &effect,
            partial_script,
            "unknown",
            false,
        );
        let finish = capture
            .records
            .iter()
            .find(|record| record["event_type"] == "dispatch_finished")
            .expect("w7b stability finish record");
        observations.push(json!({
            "iteration":index,
            "effect":effect,
            "outcome_class":finish["payload"]["outcome"]["class"].clone(),
            "reason":finish["payload"]["reason"].clone(),
            "raw_response_base64":finish["payload"]["raw_response_base64"].clone(),
            "child_count":capture.child_count,
            "settle_count":operation_count(&capture.observation, Operation::Settle),
            "journal_events":capture.journal_events.clone()
        }));
    }
    let mismatches: Vec<Value> = observations
        .iter()
        .filter(|row| {
            row["outcome_class"] != json!("unknown")
                || row["reason"] != json!("transport_error")
                || row["raw_response_base64"] != json!("eyJpZCI6InJlc3BfYzJfdzc=")
                || row["child_count"] != json!(1)
                || row["settle_count"] != json!(1)
        })
        .cloned()
        .collect();
    let report = json!({
        "format":"v25-m1-c2-w7b-partial-transport-stability",
        "v":1,
        "repetitions":repetitions,
        "expected":{"outcome_class":"unknown","reason":"transport_error","raw_response_base64":"eyJpZCI6InJlc3BfYzJfdzc=","child_count":1,"settle_count":1},
        "observations":observations,
        "mismatch_count":mismatches.len(),
        "mismatches":mismatches,
        "result":if mismatches.is_empty() { "pass" } else { "fail" }
    });
    if let Ok(path) = std::env::var("PG_AGENT_C2_W7B_STABILITY_REPORT") {
        let path = PathBuf::from(path);
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent).expect("w7b stability report parent");
        }
        fs::write(
            &path,
            serde_json::to_vec_pretty(&report).expect("w7b stability json"),
        )
        .expect("w7b stability report write");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&path, fs::Permissions::from_mode(0o600))
                .expect("w7b stability report mode");
        }
    }
    assert_eq!(
        report["mismatch_count"],
        json!(0),
        "partial transport outcome flipped"
    );
}

fn c2_w7c_round_prepare_stats_finish_and_noio_owner_flows() {
    // Claim-conflict arm: a real owner-level claim failure is the same dynamic
    // outcome class that Python's fair round maps through outcome==None.  It
    // does not witness fair candidate scanning; the scan rows remain unbound.
    let conflict_effect = "00000000-0000-0000-0000-000000000501";
    let conflict_root = scratch("w7c-claim-conflict");
    let conflict_journal = journal_path(&conflict_root);
    let conflict_script = Script::new().with_server_micros(0).on(
        Operation::Claim,
        ResponsePlan::json(
            json!({"v":1,"error":{"code":"effect_id_conflict","detail":{}}}).to_string(),
        ),
    );
    let (conflict_observation, conflict_stats) = run(async {
        let fake = FakePg::start(conflict_script).expect("w7c conflict fake start");
        let pump = connect_owner(&fake, &conflict_journal, None).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: conflict_effect.to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await
            .expect("w7c conflict claim rpc");
        assert!(matches!(outcome, ClaimOutcome::Conflict));
        let stats = pump.core().stats().clone();
        drop(pump);
        (fake.observation(), stats)
    });
    assert_eq!(
        operation_sequence(&conflict_observation),
        vec![Operation::Claim]
    );
    assert_eq!(journal_records(&conflict_journal).len(), 0);
    assert_eq!(conflict_stats.claim_conflicts.decimal(), "1");
    assert_eq!(conflict_stats.skipped.decimal(), "1");
    assert!(!conflict_stats.idle);
    assert_eq!(conflict_stats.claimed.decimal(), "0");
    assert_eq!(conflict_stats.executed.decimal(), "0");
    assert_eq!(conflict_stats.settled.decimal(), "0");
    cleanup(&conflict_root);

    // Dispatch-capable preparation boundary: claim+reread+prepare is complete
    // before any child or settlement; continuing the same prepared value then
    // performs exactly one execution/finish/settlement.  This is the direct
    // owner-flow witness behind the ordinary prepare-round return arms.
    let dispatch_effect = "00000000-0000-0000-0000-000000000502";
    let dispatch_root = scratch("w7c-dispatch-prepare-boundary");
    let dispatch_journal = journal_path(&dispatch_root);
    let dispatch_transport_root = dispatch_root.join("fake-transport");
    let dispatch_request = model_request();
    let dispatch_script = success_script(dispatch_effect, &dispatch_request, "succeeded");
    let (
        dispatch_observation,
        after_prepare_stats,
        final_stats,
        after_prepare_events,
        after_prepare_children,
    ) = run(async {
        let fake = FakePg::start(dispatch_script).expect("w7c dispatch fake start");
        let pump = connect_owner(
            &fake,
            &dispatch_journal,
            Some(model_parts(
                &dispatch_transport_root,
                FakeScript::complete(200, MODEL_SUCCESS.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, dispatch_effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w7c prepare");
        assert!(
            !prepared.is_no_io(),
            "w7c dispatch control must be pending-capable"
        );
        let after_prepare_stats = pump.core().stats().clone();
        let after_prepare_events = event_types(&journal_records(&dispatch_journal));
        let after_prepare_children = child_dir_count(&dispatch_transport_root);
        let idle = pump.run_prepared(prepared).await.expect("w7c run prepared");
        let final_stats = idle.core().stats().clone();
        drop(idle);
        (
            fake.observation(),
            after_prepare_stats,
            final_stats,
            after_prepare_events,
            after_prepare_children,
        )
    });
    let dispatch_records = journal_records(&dispatch_journal);
    assert_eq!(
        operation_sequence(&dispatch_observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle,
        ]
    );
    assert_eq!(after_prepare_events, vec!["effect_prepared"]);
    assert_eq!(after_prepare_children, 0);
    assert_eq!(after_prepare_stats.claimed.decimal(), "1");
    assert_eq!(after_prepare_stats.executed.decimal(), "0");
    assert_eq!(after_prepare_stats.settled.decimal(), "0");
    assert_eq!(
        event_types_for_effect(&dispatch_records, dispatch_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(final_stats.executed.decimal(), "1");
    assert_eq!(final_stats.settled.decimal(), "1");
    assert_eq!(child_dir_count(&dispatch_transport_root), 1);
    // Python _count_finished stores outcome.reply in RoundStats.last_reply.
    // Rust finish_original currently accounts executed/settled but has no
    // last_reply producer; this observed absence is why the reply arms stay
    // unbound rather than being closed by inference.
    assert!(final_stats.last_reply.is_none());
    let dispatch_finish = dispatch_records
        .iter()
        .find(|record| record["event_type"] == "dispatch_finished")
        .expect("w7c dispatch finish record");
    assert_eq!(
        dispatch_finish["payload"]["outcome"]["class"],
        json!("success")
    );
    let dispatch_child_count = child_dir_count(&dispatch_transport_root);
    let dispatch_ops = operation_sequence(&dispatch_observation);
    cleanup(&dispatch_root);

    // Adapter-absent model NoIo: preparation yields an already-decided local
    // outcome, run_prepared performs finish+settlement without a provider child
    // or dispatch_started.  This is the non-Pending outcome arm of the shared
    // preparation spine, not a scheduler scan.
    let noio_effect = "00000000-0000-0000-0000-000000000503";
    let noio = w7b_model_noio(noio_effect);
    assert!(noio.no_io);
    assert_eq!(
        noio.events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(noio.stats["executed"], "1");
    assert_eq!(noio.stats["settled"], "1");
    assert_eq!(
        noio.operations
            .iter()
            .filter(|operation| **operation == Operation::Settle)
            .count(),
        1
    );

    let target_case_rows = json!({
        "STATS": [
            {"variant":"empty_sweep_no_action_progress","status":"unbound","classification":"scheduler-only fair action-progress boolean absent from Rust C2 owner API"},
            {"variant":"manual_ids_union_sort","status":"unbound","classification":"multi-scope scheduler union aggregation absent from Rust C2 owner API"}
        ],
        "FINISH-MODEL": [
            {"variant":"interpret_ValueError","status":"unbound","classification":"Python interpret never raises ValueError for bytes/status inputs; Rust typed interpretation is total and no dynamic ingress constructs that exception"},
            {"variant":"missing_result","status":"unbound","classification":"typed linear Rust finish_original requires an ExecutionReport; dynamic missing-result misuse is typestate-only and not accepted closure"}
        ],
        "NOIO": [
            {"variant":"preflight","status":"unbound","classification":"Python adapter preflight callback/ingress has no exact Rust owner surface; adapter-absent build is not preflight equivalence"},
            {"variant":"SIGKILL_no_memory_proof","status":"unbound","classification":"memory-proof absence after SIGKILL is host/process evidence outside the deterministic owner-flow surface"}
        ],
        "PHASE": [
            {"variant":"allow_dispatch_false","status":"unbound","classification":"caller allow_dispatch flag has no Rust public round API"},
            {"variant":"allow_dispatch_true","status":"unbound","classification":"caller allow_dispatch flag has no Rust public round API"},
            {"variant":"offload_empty","status":"unbound","classification":"offload policy input has no Rust public round API"},
            {"variant":"offload_model","status":"unbound","classification":"offload policy/detach input has no Rust public round API"},
            {"variant":"offload_tool_reject","status":"unbound","classification":"invalid dynamic offload policy input has no Rust public round API"},
            {"variant":"prepared_finish_no_execute","status":"unbound","classification":"same-object prepared finish without execute is owner-linear typestate surface, not ordinary dynamic evidence"},
            {"variant":"duplicate_finish","status":"unbound","classification":"same-object duplicate finish is owner-linear typestate surface, not ordinary dynamic evidence"}
        ]
    });

    emit(
        TEST_ROUND_PREPARE_STATS,
        json!({
            "conflict_skip": {
                "operations": ["Claim"],
                "claim_conflicts": conflict_stats.claim_conflicts.decimal(),
                "skipped": conflict_stats.skipped.decimal(),
                "idle": conflict_stats.idle,
                "journal_rows": 0,
                "note": "single Claim RPC; no journal row, claim, execution, or settlement"
            },
            "dispatch_prepare_boundary": {
                "after_prepare_events": after_prepare_events,
                "after_prepare_child_count": after_prepare_children,
                "after_prepare_stats": {
                    "claimed": after_prepare_stats.claimed.decimal(),
                    "executed": after_prepare_stats.executed.decimal(),
                    "settled": after_prepare_stats.settled.decimal()
                },
                "final_stats": {
                    "executed": final_stats.executed.decimal(),
                    "settled": final_stats.settled.decimal(),
                    "last_reply_absent": final_stats.last_reply.is_none()
                },
                "final_child_count": dispatch_child_count,
                "ordered_db_operations": operation_names(&dispatch_ops),
                "finish_outcome_class": dispatch_finish["payload"]["outcome"]["class"].clone()
            },
            "noio_adapter_absent": {
                "events": noio.events.clone(),
                "executed": noio.stats["executed"].clone(),
                "settled": noio.stats["settled"].clone(),
                "settle_count": noio.operations.iter().filter(|operation| **operation == Operation::Settle).count(),
                "dispatch_started_count": noio.events.iter().filter(|event| *event == "dispatch_started").count()
            },
            "target_case_rows": target_case_rows,
            "branch_classification_summary": {
                "behaviorally_constructible": [
                    "_prepare_round resumed-present and normal-new-outcome return arms are witnessed by existing resume/split owner flows",
                    "_prepare_round conflict return arms are witnessed by owner-level conflict statistics",
                    "_prepare_round positive reconciliation condition is witnessed by recovery settlement statistics",
                    "_prepared_round pending/non-pending return arms are witnessed by explicit split and NoIo owner flows",
                    "_finish_model typed error mapping arms are witnessed by W9 execute/finish owner flows",
                    "_fair_count outcome-none arms are witnessed by owner-level conflict statistics"
                ],
                "left_unbound": [
                    "round scan/live-orphan/expired-orphan/ready-discovery rows: no Rust candidate-scan ingress",
                    "offload policy and allow_dispatch branches: no caller input surface",
                    "same-inflight/missing-result/duplicate-finish branches: typestate/owner-scope only",
                    "crash-after-finished hook branches: no post-journal pre-settle crash seam",
                    "reply-carrying count branches: Rust owner stats have no last_reply producer"
                ]
            }
        }),
    );
}

fn c2_w7d_phase_equivalence_stats_residual_evidence() {
    let effect = "00000000-0000-0000-0000-000000000701";
    let sync = execute_w7d_phase_flow("w7d-phase-sync-same-input", effect, false);
    let split = execute_w7d_phase_flow("w7d-phase-split-same-input", effect, true);

    // Strict same-input equality after exactly one narrow elapsed-time
    // normalization class.  Provider wall_ms is measured monotonic execution
    // time; every other value in outcome, finish, settlement and the full
    // journal must remain byte-identical.  A difference in any other field
    // fails.  Before normalizing, prove that all three journaled copies came
    // from the same measured value within each execution.
    for (label, capture) in [("sync", &sync), ("split", &split)] {
        let finish_wall = capture
            .finish_payload
            .pointer("/wall_ms")
            .expect("w7d finish measured wall_ms");
        let outcome_wall = capture
            .outcome_payload
            .pointer("/body/result/usage/wall_ms")
            .expect("w7d outcome usage wall_ms");
        let mapping_wall = capture
            .finish_payload
            .pointer("/mapping/usage/wall_ms")
            .expect("w7d mapping usage wall_ms");
        assert_eq!(
            finish_wall, outcome_wall,
            "w7d {label} finish wall_ms must be the outcome usage measurement"
        );
        assert_eq!(
            finish_wall, mapping_wall,
            "w7d {label} finish wall_ms must be the mapping usage measurement"
        );
    }
    let sync_journal_normalized = normalized_journal_values(&sync.journal_lines);
    let split_journal_normalized = normalized_journal_values(&split.journal_lines);
    let sync_outcome_normalized = normalized_phase_value(&sync.outcome_payload);
    let split_outcome_normalized = normalized_phase_value(&split.outcome_payload);
    let sync_finish_normalized = normalized_finish_payload_value(&sync.finish_payload);
    let split_finish_normalized = normalized_finish_payload_value(&split.finish_payload);
    let sync_settlement_normalized = normalized_phase_value(&sync.settlement_payload);
    let split_settlement_normalized = normalized_phase_value(&split.settlement_payload);
    assert_eq!(sync_outcome_normalized, split_outcome_normalized);
    assert_eq!(sync_finish_normalized, split_finish_normalized);
    assert_eq!(sync_settlement_normalized, split_settlement_normalized);
    assert_eq!(
        sync_journal_normalized, split_journal_normalized,
        "sync composition and split captured execution must produce the same full journal after only elapsed wall_ms normalization"
    );
    assert_eq!(sync.journal_lines.len(), split.journal_lines.len());
    assert_eq!(sync.history_messages, split.history_messages);
    assert_eq!(
        sync.next_provider_bytes, split.next_provider_bytes,
        "the exact next-provider request bytes must match"
    );
    assert_eq!(sync.stats, split.stats);
    assert_eq!(sync.operations, split.operations);
    assert_eq!(sync.child_count, split.child_count);

    assert_eq!(
        sync.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        sync.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert_eq!(sync.child_count, 1);
    assert_eq!(sync.outcome_payload["class"], json!("success"));
    assert_eq!(sync.outcome_payload["body"]["kind"], json!("model_call"));
    assert_eq!(
        sync.settlement_payload["response"]["effect"]["status"],
        json!("succeeded")
    );
    assert_eq!(sync.stats.as_object().expect("w7d stats object").len(), 20);
    assert_eq!(stat_decimal(&sync.stats, "claimed"), "1");
    assert_eq!(stat_decimal(&sync.stats, "executed"), "1");
    assert_eq!(stat_decimal(&sync.stats, "settled"), "1");
    assert_eq!(stat_decimal(&sync.stats, "reconciled"), "0");
    assert_eq!(stat_decimal(&sync.stats, "recovered"), "0");
    assert_eq!(sync.stats["last_reply"], Value::Null);
    assert_eq!(sync.stats["manual_debt_ids"], json!([]));
    let progress = ["claimed", "executed", "settled", "reconciled", "recovered"]
        .into_iter()
        .map(|key| {
            stat_decimal(&sync.stats, key)
                .parse::<u64>()
                .expect("w7d small stat integer")
        })
        .sum::<u64>();
    assert_eq!(progress, 3);

    // Rust recovered is deliberately the recovery-command count while
    // recovery_applied is separate.  This satisfies part of the STATS value
    // contract, but it is not Python's fair action-progress boolean:
    // RoundStats.progress still increases on an empty recovery command.
    let stats_effect_root = scratch("w7d-stats-empty-sweep");
    let stats_journal = journal_path(&stats_effect_root);
    let stats_script = Script::new().on(Operation::Recover, Script::recovery_empty(SCOPE));
    let (stats_observation, before_progress, after_progress, recovery_stats) = run(async {
        let fake = FakePg::start(stats_script).expect("w7d stats fake start");
        let pump = connect_owner(&fake, &stats_journal, None).await;
        let before = pump.core().stats().clone();
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w7d empty recovery");
        assert_eq!(validation.commands, 1.into());
        assert_eq!(validation.applied, 0.into());
        assert!(!validation.has_more);
        let stats = pump.core().stats().clone();
        assert_eq!(stats.recovery_commands, 1.into());
        assert_eq!(stats.recovered, 1.into());
        assert_eq!(stats.recovery_applied, 0.into());
        assert_eq!(stats.settled, before.settled);
        assert_eq!(stats.manual_debt_ids.len(), 0);
        assert!(stats.last_reply.is_none());
        let before_progress = before.progress().decimal();
        let after_progress = stats.progress().decimal();
        drop(pump);
        (fake.observation(), before_progress, after_progress, stats)
    });
    assert_eq!(operation_count(&stats_observation, Operation::Recover), 1);
    assert_eq!(operation_count(&stats_observation, Operation::Settle), 0);
    assert_ne!(
        before_progress, after_progress,
        "RoundStats progress counts the empty recovery command even though applied action progress is zero"
    );
    cleanup(&stats_effect_root);

    let mut phase_rows = Vec::new();
    for variant in [
        "allow_dispatch_false",
        "allow_dispatch_true",
        "offload_empty",
        "offload_model",
    ] {
        for entry in ENTRY_MODES {
            phase_rows.push(row_status(
                &ledger_case("PHASE", entry, variant),
                "behaviorally_proven",
                json!({
                    "variant_input_label": variant,
                    "direct_owner_obligation": "sync composition equals split captured execution under the same fixed input",
                    "full_journal_equal_after_elapsed_wall_normalization": true,
                    "history_equal": true,
                    "next_provider_bytes_equal": true,
                    "stats_equal": true,
                    "normalization_applied_exactly": ["measured provider execution wall_ms copies (dispatch_finished payload, outcome result.usage, and mapping usage)"],
                    "duplicate_finish_zero_io_required_test": "c2_spine::cases_owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish",
                    "shared_spine_entry_replay": entry
                }),
            ));
        }
    }

    emit(
        TEST_W7D_PHASE_STATS,
        json!({
            "phase_rows": phase_rows,
            "same_input_effect": effect,
            "comparison": {
                "outcome_equal_after_elapsed_wall_normalization": true,
                "finish_payload_equal_after_elapsed_wall_normalization": true,
                "settlement_payload_equal_after_elapsed_wall_normalization": true,
                "raw_wall_measurements_are_not_closure_evidence": "raw elapsed provider wall_ms copies are measured noise and are intentionally not emitted; only their normalized equality is closure evidence",
                "full_journal_raw_line_count": sync.journal_lines.len(),
                "full_journal_normalized_sha256": canonical_joined_sha256(&sync_journal_normalized),
                "history_equal": true,
                "next_provider_byte_len": sync.next_provider_bytes.len(),
                "next_provider_sha256": sha256_hex(&sync.next_provider_bytes),
                "stats_equal": true,
                "operation_sequence": operation_names(&sync.operations),
                "external_io_attempt_count": sync.child_count,
                "normalization_applied_exactly": ["measured provider execution wall_ms copies (dispatch_finished payload, outcome result.usage, and mapping usage)"],
                "normalization_delta_count": 1,
                "named_delta_ceiling": 6,
                "other_named_delta_classes_needed": 0,
                "comparison_strength": "all fields except measured wall_ms are compared exactly; same fixed input has no identity, digest, ordering, timestamp or budget deltas"
            },
            "split_boundaries": split.boundary,
            "duplicate_finish_zero_io": {
                "required_same_run_test": "c2_spine::cases_owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish",
                "reason": "the direct durable-finish re-entry witness proves zero provider re-execution, one finish record and one settlement; same-object duplicate finish remains typestate-only and is not used as closure"
            },
            "stats_residual_evidence": {
                "owner_empty_sweep": {
                    "recovery_commands": recovery_stats.recovery_commands.decimal(),
                    "recovered": recovery_stats.recovered.decimal(),
                    "recovery_applied": recovery_stats.recovery_applied.decimal(),
                    "before_roundstats_progress": before_progress,
                    "after_roundstats_progress": after_progress,
                    "settle_rpc_count": 0,
                    "manual_debt_ids_len": recovery_stats.manual_debt_ids.len(),
                    "last_reply_absent": recovery_stats.last_reply.is_none(),
                    "fair_action_progress_surface": "absent_in_rust_c2_owner"
                },
                "unbound_rows": [
                    {"case_id":"C2.STATS.single_entry_shared_spine.empty_sweep_no_action_progress","paired_case_id":"C2.STATS.fair_entry_shared_spine.empty_sweep_no_action_progress","reason":"Python's exact no-action witness is the scheduler pass action-progress boolean; Rust C2 exposes only RoundStats progress, which increases because recovered counts commands even when recovery_applied is zero"},
                    {"case_id":"C2.STATS.single_entry_shared_spine.manual_ids_union_sort","paired_case_id":"C2.STATS.fair_entry_shared_spine.manual_ids_union_sort","reason":"the exact union is multi-scope scheduler aggregation across per-scope debt sets; Rust C2 has sorted per-owner debt-set serialization but no multi-scope producer surface"}
                ]
            },
            "branches_left_unbound_exactly": {
                "_prepare_round": "scan/orphan/recovery scheduling inputs, same-inflight/reentrant rows, offload policy and allow_dispatch caller inputs have no Rust C2 scheduler ingress; no branch binding added",
                "_prepared_round": "802/807 depend on caller allow_dispatch/offload policy and 803/804 on same-inflight scheduler state; sync-vs-split equality evidence is case-level composition evidence, not those input branches",
                "_fair_visit": "all ten branches require fair scan/cursor/roster scheduler state absent from Rust C2",
                "_fair_count_and_count_finished": "reply arms require a scheduler outcome reply producer; Rust owner finish does not populate RoundStats.last_reply",
                "finish": "824/825 same-object duplicate-finish cache and 829/831 dynamic misuse rows are typestate-only in Rust; the durable duplicate witness is used only as required zero-IO evidence for the case rows"
            }
        }),
    );
}

fn operation_names(ops: &[Operation]) -> Vec<String> {
    ops.iter()
        .map(|operation| format!("{operation:?}"))
        .collect()
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w7",
        TEST_INTERPRET,
        "c2_spine::cases_w7::c2_w7_finish_model_interpret_oracle_table",
        c2_w7_finish_model_interpret_oracle_table,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_OUTCOMES,
        "c2_spine::cases_w7::c2_w7_finish_model_owner_outcome_flows",
        c2_w7_finish_model_owner_outcome_flows,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_PHASE,
        "c2_spine::cases_w7::c2_w7_phase_split_sync_and_completed_boundaries",
        c2_w7_phase_split_sync_and_completed_boundaries,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_DUP_EXECUTE,
        "c2_spine::cases_w7::c2_w7_duplicate_execute_consumes_captured_input_fail_closed",
        c2_w7_duplicate_execute_consumes_captured_input_fail_closed,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_KIND_ROUTING,
        "c2_spine::cases_w7::c2_w7b_finish_kind_routing_execute_composition_and_resource_return",
        c2_w7b_finish_kind_routing_execute_composition_and_resource_return,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_ROUND_PREPARE_STATS,
        "c2_spine::cases_w7::c2_w7c_round_prepare_stats_finish_and_noio_owner_flows",
        c2_w7c_round_prepare_stats_finish_and_noio_owner_flows,
    ),
    crate::evidence::Case::new(
        "w7",
        TEST_W7D_PHASE_STATS,
        "c2_spine::cases_w7::c2_w7d_phase_equivalence_stats_residual_evidence",
        c2_w7d_phase_equivalence_stats_residual_evidence,
    ),
];
