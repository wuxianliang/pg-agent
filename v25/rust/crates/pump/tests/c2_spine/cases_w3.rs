#![allow(dead_code)]

//! W3 prepare-model and history/pins coverage packet.
//! Tables replay each shared-spine row under both single/fair ledger labels;
//! this is owner-level selection-input evidence only, not a C3 fair scheduler claim.

use std::fs;
use std::path::{Path, PathBuf};
use std::time::Duration;

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::{self, Admission, OwnerEpoch};
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret, build, build_history};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::RUN;

const OWNER: &str = "c2-w3-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const LEASE_SHORT: &str = "2000-01-01T00:00:01+00:00";
const DIGEST_ZERO: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w3","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w3-ok","reasoning_content":"w3 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_NOIO: &str = "c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial";
const TEST_PAYLOADS: &str =
    "c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus";
const TEST_ALREADY: &str = "c2_w3_already_prepared_reuses_durable_prepare_without_duplicate";
const TEST_RECOVERY: &str = "c2_w3_crash_recovery_prepared_and_started_do_not_reexecute";
const TEST_PINS: &str = "c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors";
const TEST_HISTORY: &str = "c2_w3_history_journal_table_replays_seed_append_and_tool_order";
const TEST_BUILD: &str = "c2_w3_provider_build_table_covers_presend_branches";
const TEST_CLOCK: &str = "c2_w3_prepare_lease_clock_boundary_exactness";
const TEST_PINS_RESIDUAL: &str = "c2_w3b_pins_fair_contract_residual_divergence_probes";
const TEST_PREPARE_RESIDUAL: &str = "c2_w3b_prepare_preflight_order_and_credential_boundary";
const TEST_W23_PREFLIGHT_BOUNDED: &str =
    "c2_w23_prepare_preflight_same_effect_bounded_recovery_witness";
const TEST_W23_NUMERIC_BUILD: &str =
    "c2_w23_numeric_build_canonicalization_same_effect_bounded_witness";

const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w3 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w3-evidence"));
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

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w3", name)
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w3 json encode"),
        PythonPolicy::default(),
    )
    .expect("w3 python json")
}

fn canonical_json(value: &PythonValue) -> Value {
    serde_json::from_slice(&value.canonical_bytes().expect("w3 canonical bytes"))
        .expect("w3 canonical json")
}

fn canonical_messages(messages: &[PythonValue]) -> Value {
    canonical_json(&PythonValue::array(messages.to_vec()))
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    hex(&Sha256::digest(
        py_json(request)
            .canonical_bytes()
            .expect("w3 request canonical"),
    ))
}

fn claim_json(attempt: u64, fence: u64) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":OWNER})
}

fn valid_start_request(cause: &str) -> Value {
    json!({
        "cause": cause,
        "input": {"messages": [
            {"role":"system","content":"w3 system seed"},
            {"role":"user","content":"w3 user seed"}
        ]},
        "reserve": {"tokens": 10000}
    })
}

fn steer_request() -> Value {
    json!({
        "cause":"steer",
        "instruction":"steer exactly once",
        "reserve":{"tokens":10000}
    })
}

fn respond_request() -> Value {
    json!({
        "cause":"respond",
        "response":{"z":2,"a":"一"},
        "reserve":{"tokens":10000}
    })
}

fn effect_row(effect: &str, request: &Value, run_id: Option<&str>, lease_until: &str) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":run_id,
            "scope_id":SCOPE,
            "kind":"model_call",
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":lease_until,
            "request":request
        }
    })
}

fn empty_pins_page() -> String {
    json!({"v":1,"items":[],"limit":64,"has_more":false,"next_cursor":null}).to_string()
}

fn pin_item(index: usize, key: &str, released: bool) -> Value {
    json!({
        "key":key,
        "pin_id":format!("00000000-0000-0000-0000-00000000{:04x}", 0x100 + index),
        "slot_id":"00000000-0000-0000-0000-0000000000a1",
        "descriptor":{
            "v":1,
            "tool":{
                "description":format!("{key} description"),
                "parameters":{"type":"object","properties":{}}
            }
        },
        "released_at":if released { json!("2000-01-01T00:00:00+00:00") } else { Value::Null },
        "consumer_type":"run",
        "consumer_epoch":1,
        "consumer_run_id":RUN,
        "created_by_effect":"00000000-0000-0000-0000-0000000000e0",
        "descriptor_digest":"00",
        "provider_fiber_id":"00000000-0000-0000-0000-0000000000a2",
        "released_by_effect":null,
        "provider_episode_id":"00000000-0000-0000-0000-0000000000a3",
        "provider_install_id":"00000000-0000-0000-0000-0000000000b1"
    })
}

fn pins_page(items: Vec<Value>, has_more: bool, next_cursor: Value) -> String {
    json!({"v":1,"items":items,"limit":64,"has_more":has_more,"next_cursor":next_cursor})
        .to_string()
}

fn pin_error_page() -> ResponsePlan {
    ResponsePlan::json(json!({"v":1,"error":{"code":"pins_read_failed"}}).to_string())
}

fn model_script(
    effect: &str,
    request: &Value,
    run_id: Option<&str>,
    lease_until: &str,
    pin_responses: Vec<ResponsePlan>,
    settle_status: &str,
) -> Script {
    let row = effect_row(effect, request, run_id, lease_until).to_string();
    let mut script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()));
    for response in pin_responses {
        script.push(Operation::ReadOther, response);
    }
    script
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
}

fn model_parts(root: &Path, credentials_present: bool) -> ModelOwnerParts {
    ModelOwnerParts {
        config: AdapterConfig {
            credentials_present,
            body_byte_ceiling: None,
            timeout_s: 30.0,
        },
        backend: Some(ModelBackend::Fake(FakeTransport::new(
            root,
            FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
        ))),
        secret: Some(Secret::new("c2-w3-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w3");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w3 fake pg connect");
    let journal = HostJournal::open(journal).expect("w3 journal open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w3 pump new")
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
        .expect("w3 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w3 claim conflict"),
    }
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w3 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w3 journal json"))
        .collect()
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row.get("effect_id").and_then(Value::as_str) == Some(effect))
        .collect()
}

fn payload_for(rows: &[Value], effect: &str, event: &str) -> Value {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some(event))
        .and_then(|row| row.get("payload").cloned())
        .unwrap_or_else(|| panic!("missing journal payload {event} for {effect}"))
}

fn event_types_for(rows: &[Value], effect: &str) -> Vec<String> {
    rows_for_effect(rows, effect)
        .into_iter()
        .filter_map(|row| {
            row.get("event_type")
                .and_then(Value::as_str)
                .map(str::to_owned)
        })
        .collect()
}

fn extended_events(
    observation: &crate::fake_pg::Observation,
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

fn operation_sequence(observation: &crate::fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(_, operation, _)| operation)
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn operation_count(observation: &crate::fake_pg::Observation, wanted: Operation) -> usize {
    operation_sequence(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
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

#[derive(Clone, Copy, PartialEq, Eq)]
enum AdapterMode {
    Absent,
    Fake,
    CredentialsAbsent,
}

struct FlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    read_other_params: Vec<Vec<Option<String>>>,
    stats: RoundStats,
    no_io: bool,
    transport_calls: usize,
}

fn run_model_flow(
    label: &str,
    effect: &str,
    request: &Value,
    run_id: Option<&str>,
    lease_until: &str,
    pin_responses: Vec<ResponsePlan>,
    settle_status: &str,
    adapter: AdapterMode,
) -> FlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_script(
        effect,
        request,
        run_id,
        lease_until,
        pin_responses,
        settle_status,
    );
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w3 fake pg start");
        let model = match adapter {
            AdapterMode::Absent => None,
            AdapterMode::Fake => Some(model_parts(&transport_root, true)),
            AdapterMode::CredentialsAbsent => Some(model_parts(&transport_root, false)),
        };
        let pump = connect_owner(&fake, &journal, model).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w3 prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("w3 run prepared");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    let capture = FlowCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        read_other_params: extended_events(&observation)
            .into_iter()
            .filter(|(_, operation, _)| *operation == Operation::ReadOther)
            .map(|(_, _, params)| params)
            .collect(),
        stats,
        no_io,
        transport_calls: child_dir_count(&transport_root),
    };
    cleanup(&root);
    capture
}

fn assert_model_noio(capture: &FlowCapture, effect: &str, expected_code: Option<&str>) {
    assert!(capture.no_io, "scenario must stop before external IO");
    assert_eq!(capture.transport_calls, 0, "no provider child may execute");
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
    assert_eq!(
        event_types_for(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let prepared = payload_for(&capture.rows, effect, "effect_prepared");
    if let Some(code) = expected_code {
        assert_eq!(
            prepared
                .pointer("/local_failure/code")
                .and_then(Value::as_str),
            Some(code),
            "prepared local failure code: {prepared}"
        );
    }
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    assert_eq!(
        capture.operations.last(),
        Some(&Operation::Settle),
        "no-io path must finish durably before exactly one settle"
    );
}

fn successful_pin_responses() -> Vec<ResponsePlan> {
    vec![ResponsePlan::json(empty_pins_page())]
}

fn seed_prepare_record(
    journal: &Path,
    effect: &str,
    request: &Value,
    run_id: Option<&str>,
    seed_messages: Value,
    appended_messages: Value,
) {
    let claim = claim_json(1, 1);
    let payload = json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "seed_messages":seed_messages,
        "appended_messages":appended_messages
    });
    let mut seeded = HostJournal::open(journal).expect("w3 seed journal open");
    seeded
        .append(
            "effect_prepared",
            effect,
            &request_digest(request),
            &py_json(&payload),
            run_id,
            Some(&py_json(&claim)),
        )
        .expect("w3 seed prepared append");
    seeded.close().expect("w3 seed journal close");
}

fn seed_started_record(journal: &Path, effect: &str, request: &Value, run_id: Option<&str>) {
    let claim = claim_json(1, 1);
    let payload = json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "prepared":{"model":"deepseek-flash","seeded":true}
    });
    let mut seeded = HostJournal::open(journal).expect("w3 started journal open");
    seeded
        .append(
            "dispatch_started",
            effect,
            &request_digest(request),
            &py_json(&payload),
            run_id,
            Some(&py_json(&claim)),
        )
        .expect("w3 seed started append");
    seeded.close().expect("w3 started journal close");
}

fn c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial() {
    let mut rows = Vec::new();
    let valid = valid_start_request("start");
    let scenarios = [
        (
            "adapter_absent",
            AdapterMode::Absent,
            successful_pin_responses(),
            LEASE_FAR,
            Some("adapter_absent"),
            valid.clone(),
        ),
        (
            "pins_unavailable",
            AdapterMode::Fake,
            vec![pin_error_page()],
            LEASE_FAR,
            Some("pins_unavailable"),
            valid.clone(),
        ),
        (
            "AdapterFailure",
            AdapterMode::Fake,
            successful_pin_responses(),
            LEASE_FAR,
            Some("build"),
            json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":0}}),
        ),
        (
            "lease_minus1",
            AdapterMode::Fake,
            successful_pin_responses(),
            LEASE_SHORT,
            None,
            valid.clone(),
        ),
    ];
    for (index, (variant, adapter, pins, lease, code, request)) in scenarios.into_iter().enumerate()
    {
        let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x2000 + index);
        let capture = run_model_flow(
            &format!("noio-{variant}"),
            &effect,
            &request,
            Some(RUN),
            lease,
            pins,
            "failed",
            adapter,
        );
        assert_model_noio(&capture, &effect, code);
        if variant == "AdapterFailure" {
            let prepared = payload_for(&capture.rows, &effect, "effect_prepared");
            assert_eq!(
                prepared
                    .pointer("/local_failure/detail")
                    .and_then(Value::as_str),
                Some("reserve_zero")
            );
        }
        if variant == "lease_minus1" {
            assert!(
                payload_for(&capture.rows, &effect, "effect_prepared")
                    .get("local_failure")
                    .is_none(),
                "lease denial follows the durable normal prepare payload in wave-B semantics"
            );
        }
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("PREPARE-MODEL", entry, variant),
                "behaviorally_proven",
                json!({
                    "shared_spine_entry_replay":entry,
                    "transport_calls":capture.transport_calls,
                    "operations":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
                    "no_io":capture.no_io
                }),
            ));
        }
    }

    let credential_probe_effect = "00000000-0000-0000-0000-0000000020ff";
    let credential_probe = run_model_flow(
        "credential-probe",
        credential_probe_effect,
        &valid,
        Some(RUN),
        LEASE_FAR,
        successful_pin_responses(),
        "failed",
        AdapterMode::CredentialsAbsent,
    );
    assert_model_noio(&credential_probe, credential_probe_effect, Some("build"));
    let prepared = payload_for(
        &credential_probe.rows,
        credential_probe_effect,
        "effect_prepared",
    );
    assert_eq!(
        prepared
            .pointer("/local_failure/detail")
            .and_then(Value::as_str),
        Some("credentials_absent")
    );

    emit(
        TEST_NOIO,
        json!({
            "prepare_noio_rows": rows,
            "credential_preflight_boundary_probe": {
                "status":"observed_blocker",
                "observed_outer_code":"build",
                "observed_detail":"credentials_absent",
                "blocker":"Rust has no separate model preflight seam; credential rejection is folded into provider::build after claim-time pin reads, so Python preflight ordering/reason cannot be honestly closed as preflight_rejected."
            },
            "build_unclassified_boundary_note":"Rust provider::build returns a closed KnownPreSendFailure enum and has no public unclassified exception path; build_unclassified_presend is not closed by classified AdapterFailure evidence."
        }),
    );
}

fn assert_successful_prepare(
    capture: &FlowCapture,
    effect: &str,
    request: &Value,
    expected_seed: Value,
    expected_appended: Value,
) {
    assert!(!capture.no_io, "valid scenario must enter dispatch");
    assert_eq!(
        capture.transport_calls, 1,
        "provider child must execute once"
    );
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
    assert_eq!(
        event_types_for(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let prepared = payload_for(&capture.rows, effect, "effect_prepared");
    assert_eq!(prepared["kind"], json!("model_call"));
    assert_eq!(prepared["request"], *request);
    assert_eq!(prepared["claim"]["attempt"], json!(1));
    assert_eq!(prepared["claim"]["fence"], json!(1));
    assert_eq!(prepared["claim"]["owner"], json!(OWNER));
    assert_eq!(prepared["seed_messages"], expected_seed);
    assert_eq!(prepared["appended_messages"], expected_appended);
    let started = payload_for(&capture.rows, effect, "dispatch_started");
    assert!(started.get("prepared").is_some());
}

fn pin_with_id(pin_id: &str, key: &str) -> Value {
    let mut item = pin_item(1, key, false);
    item["pin_id"] = json!(pin_id);
    item
}

fn pin_without_identity(key: &str) -> Value {
    let mut item = pin_item(1, key, false);
    item.as_object_mut().expect("pin object").remove("pin_id");
    item
}

fn cursor_value(pin_id: &str) -> Value {
    json!({"pin_id":pin_id})
}

fn read_other_afters(capture: &FlowCapture) -> Vec<Option<String>> {
    capture
        .read_other_params
        .iter()
        .map(|params| params.get(1).cloned().flatten())
        .collect()
}

fn operation_debug(capture: &FlowCapture) -> Vec<String> {
    capture
        .operations
        .iter()
        .map(|operation| format!("{operation:?}"))
        .collect()
}

fn capture_debug(capture: &FlowCapture) -> Value {
    json!({
        "operations":operation_debug(capture),
        "read_other_after_params":read_other_afters(capture),
        "read_other_count":capture.read_other_params.len(),
        "no_io":capture.no_io,
        "transport_calls":capture.transport_calls
    })
}

fn pin_probe(
    label: &str,
    serial: usize,
    pin_responses: Vec<ResponsePlan>,
    settle_status: &'static str,
) -> (String, FlowCapture) {
    let effect = format!("00000000-0000-0000-0000-00000000{:04x}", serial);
    let capture = run_model_flow(
        label,
        &effect,
        &valid_start_request("start"),
        Some(RUN),
        LEASE_FAR,
        pin_responses,
        settle_status,
        AdapterMode::Fake,
    );
    (effect, capture)
}

fn assert_pin_success(capture: &FlowCapture, effect: &str, expected_key_needles: &[&str]) -> Value {
    assert_successful_prepare(
        capture,
        effect,
        &valid_start_request("start"),
        json!([
            {"role":"system","content":"w3 system seed"},
            {"role":"user","content":"w3 user seed"}
        ]),
        json!([]),
    );
    let started = payload_for(&capture.rows, effect, "dispatch_started");
    let tools = started
        .pointer("/prepared/tools")
        .cloned()
        .unwrap_or_else(|| json!([]));
    let tools_text = tools.to_string();
    for needle in expected_key_needles {
        assert!(
            tools_text.contains(needle),
            "tool key {needle} missing from prepared tools {tools_text}"
        );
    }
    json!({
        "prepared_tools":tools,
        "expected_key_needles":expected_key_needles
    })
}

fn pair_rows_with_status(
    rows: &mut Vec<Value>,
    family: &str,
    variant: &str,
    status: &str,
    detail: Value,
) {
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case(family, entry, variant),
            status,
            json!({
                "shared_spine_entry_replay":entry,
                "detail":detail
            }),
        ));
    }
}

fn unbound_pair_rows(rows: &mut Vec<Value>, family: &str, variant: &str, detail: Value) {
    pair_rows_with_status(
        rows,
        family,
        variant,
        "evidence_only_divergent_unbound",
        detail,
    );
}

fn pin_repair_pair_rows(rows: &mut Vec<Value>, variant: &str, detail: Value) {
    for entry in ENTRY_MODES {
        let status = if entry == "single" {
            "open_exact_single_oracle_amendment_required"
        } else {
            "post_repair_behavioral_regression_control"
        };
        rows.push(row_status(
            &ledger_case("HISTORY-PINS", entry, variant),
            status,
            json!({
                "shared_spine_entry_replay":entry,
                "detail":detail
            }),
        ));
    }
}

fn c2_w3b_pins_fair_contract_residual_divergence_probes() {
    let mut rows = Vec::new();
    let mut probes = Vec::new();

    let empty_effect_id = 0x7100;
    let (empty_effect, empty) = pin_probe(
        "w3b-pins-empty",
        empty_effect_id,
        vec![ResponsePlan::json(empty_pins_page())],
        "succeeded",
    );
    let empty_success = assert_pin_success(&empty, &empty_effect, &[]);
    assert_eq!(read_other_afters(&empty), vec![None]);
    probes.push(json!({
        "probe":"empty_success_control",
        "python_expectation":"empty fair page is valid; pagination terminates and build proceeds with no active tool pins",
        "rust_observed":capture_debug(&empty),
        "rust_success_evidence":empty_success
    }));

    let alpha_id = "00000000-0000-0000-0000-000000000101";
    let beta_id = "00000000-0000-0000-0000-000000000102";
    let alpha = pin_with_id(alpha_id, "tool.alpha");
    let beta = pin_with_id(beta_id, "tool.beta");
    let (ordered_effect, ordered) = pin_probe(
        "w3b-pins-ordered-pages",
        0x7101,
        vec![
            ResponsePlan::json(pins_page(vec![alpha], true, cursor_value(alpha_id))),
            ResponsePlan::json(pins_page(vec![beta], false, Value::Null)),
        ],
        "succeeded",
    );
    let ordered_success =
        assert_pin_success(&ordered, &ordered_effect, &["tool.alpha", "tool.beta"]);
    assert_eq!(
        read_other_afters(&ordered),
        vec![None, Some(alpha_id.to_owned())]
    );
    probes.push(json!({
        "probe":"ordered_multipage_success_control",
        "python_expectation":"strictly increasing pin identities, exact advancing cursor, valid page envelopes, and terminal page are valid",
        "rust_observed":capture_debug(&ordered),
        "rust_success_evidence":ordered_success
    }));

    let duplicate_a = pin_with_id("00000000-0000-0000-0000-000000000201", "tool.duplicate_a");
    let duplicate_b = pin_with_id("00000000-0000-0000-0000-000000000201", "tool.duplicate_b");
    let (duplicate_effect, duplicate) = pin_probe(
        "w3b-pins-duplicate-same-page",
        0x7102,
        vec![ResponsePlan::json(pins_page(
            vec![duplicate_a, duplicate_b],
            false,
            Value::Null,
        ))],
        "succeeded",
    );
    assert_model_noio(&duplicate, &duplicate_effect, Some("pins_unavailable"));
    assert_eq!(duplicate.read_other_params.len(), 1);
    let duplicate_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"duplicate_pin_identity_same_page",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1388:If","ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise"],
        "python_expectation":"fair _run_pins parses both UUID identities; the second identity is not greater than the first, so it raises HostContractError('host_run_pins unordered page') before provider IO",
        "rust_observed":capture_debug(&duplicate),
        "rust_rejection_evidence":duplicate_success,
        "post_repair_behavior":"W19 repaired Rust rejects the duplicate before provider IO; this probe is retained as a same-run regression control, not as open divergence evidence."
    }));

    let duplicate_page_id = "00000000-0000-0000-0000-000000000202";
    let duplicate_first = pin_with_id(duplicate_page_id, "tool.duplicate_first");
    let duplicate_second = pin_with_id(duplicate_page_id, "tool.duplicate_second");
    let (duplicate_pages_effect, duplicate_pages) = pin_probe(
        "w3b-pins-duplicate-across-pages",
        0x7103,
        vec![
            ResponsePlan::json(pins_page(
                vec![duplicate_first],
                true,
                cursor_value(duplicate_page_id),
            )),
            ResponsePlan::json(pins_page(vec![duplicate_second], false, Value::Null)),
        ],
        "succeeded",
    );
    assert_model_noio(
        &duplicate_pages,
        &duplicate_pages_effect,
        Some("pins_unavailable"),
    );
    assert_eq!(duplicate_pages.read_other_params.len(), 2);
    let duplicate_pages_success = json!({"rejected_before_provider_io":true,"read_pages":2});
    probes.push(json!({
        "probe":"duplicate_pin_identity_across_pages",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1388:If","ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise"],
        "python_expectation":"the first item on page two is not greater than the previous cursor UUID, so fair _run_pins raises HostContractError('host_run_pins unordered page') before the second page can contribute a tool",
        "rust_observed":capture_debug(&duplicate_pages),
        "rust_rejection_evidence":duplicate_pages_success,
        "post_repair_behavior":"W19 repaired Rust rejects cross-page duplicate ordering before provider IO and before another page read; this probe is retained as a same-run regression control."
    }));
    pin_repair_pair_rows(
        &mut rows,
        "fair_duplicate_pin",
        json!({
            "probes":["duplicate_pin_identity_same_page","duplicate_pin_identity_across_pages"],
            "classification":"POST_REPAIR_REGRESSION_CONTROL",
            "closure_disposition":"superseded by W19 ordinary repair bindings for the fair rows; exact single rows remain open pending amendment"
        }),
    );

    let high = pin_with_id("00000000-0000-0000-0000-000000000204", "tool.high");
    let low = pin_with_id("00000000-0000-0000-0000-000000000203", "tool.low");
    let (descending_effect, descending) = pin_probe(
        "w3b-pins-descending",
        0x7104,
        vec![ResponsePlan::json(pins_page(
            vec![high, low],
            false,
            Value::Null,
        ))],
        "succeeded",
    );
    assert_model_noio(&descending, &descending_effect, Some("pins_unavailable"));
    assert_eq!(descending.read_other_params.len(), 1);
    let descending_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"descending_pin_order_same_page",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1388:If","ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise"],
        "python_expectation":"fair validation requires strictly increasing UUID identities inside and across pages, so descending order raises HostContractError('host_run_pins unordered page')",
        "rust_observed":capture_debug(&descending),
        "rust_rejection_evidence":descending_success,
        "post_repair_behavior":"W19 repaired Rust rejects descending pin identities before provider IO."
    }));

    let malformed_identity = pin_with_id("not-a-uuid", "tool.malformed_identity");
    let (malformed_effect, malformed) = pin_probe(
        "w3b-pins-malformed-identity",
        0x7105,
        vec![ResponsePlan::json(pins_page(
            vec![malformed_identity],
            false,
            Value::Null,
        ))],
        "succeeded",
    );
    assert_model_noio(&malformed, &malformed_effect, Some("pins_unavailable"));
    assert_eq!(malformed.read_other_params.len(), 1);
    let malformed_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"malformed_pin_identity",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1386:ExceptHandler","ORIGINAL:v24/host/worker.py:_run_pins:1387:Raise"],
        "python_expectation":"uuid.UUID(str(pin_id)) raises ValueError, fair _run_pins catches it, and raises HostContractError('host_run_pins malformed pin identity')",
        "rust_observed":capture_debug(&malformed),
        "rust_rejection_evidence":malformed_success,
        "post_repair_behavior":"W19 repaired Rust rejects malformed pin identities before filtering or provider IO."
    }));

    let missing_identity = pin_without_identity("tool.missing_identity");
    let (missing_effect, missing) = pin_probe(
        "w3b-pins-missing-identity",
        0x7106,
        vec![ResponsePlan::json(pins_page(
            vec![missing_identity],
            false,
            Value::Null,
        ))],
        "succeeded",
    );
    assert_model_noio(&missing, &missing_effect, Some("pins_unavailable"));
    assert_eq!(missing.read_other_params.len(), 1);
    let missing_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"missing_pin_identity",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1386:ExceptHandler","ORIGINAL:v24/host/worker.py:_run_pins:1387:Raise"],
        "python_expectation":"missing pin_id raises KeyError inside fair validation and is converted to HostContractError('host_run_pins malformed pin identity')",
        "rust_observed":capture_debug(&missing),
        "rust_rejection_evidence":missing_success,
        "post_repair_behavior":"W19 repaired Rust rejects missing pin identities before filtering or provider IO."
    }));

    let mismatch_pin_id = "00000000-0000-0000-0000-000000000301";
    let mismatch_cursor_id = "00000000-0000-0000-0000-000000000302";
    let mismatch_pin = pin_with_id(mismatch_pin_id, "tool.cursor_mismatch");
    let (cursor_mismatch_effect, cursor_mismatch) = pin_probe(
        "w3b-pins-cursor-mismatch",
        0x7107,
        vec![
            ResponsePlan::json(pins_page(
                vec![mismatch_pin],
                true,
                cursor_value(mismatch_cursor_id),
            )),
            ResponsePlan::json(empty_pins_page()),
        ],
        "succeeded",
    );
    assert_model_noio(
        &cursor_mismatch,
        &cursor_mismatch_effect,
        Some("pins_unavailable"),
    );
    assert_eq!(cursor_mismatch.read_other_params.len(), 1);
    let cursor_mismatch_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"cursor_mismatch_accepted",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1391:If","ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise"],
        "python_expectation":"for a nonempty has_more page, exact fair validation requires next_cursor == {'pin_id': str(last_pin_uuid)}; a different UUID raises HostContractError('host_run_pins cursor mismatch') before another host read",
        "rust_observed":capture_debug(&cursor_mismatch),
        "rust_rejection_evidence":cursor_mismatch_success,
        "post_repair_behavior":"W19 repaired Rust rejects cursor mismatch before the second read or provider IO."
    }));

    let empty_more_cursor = "00000000-0000-0000-0000-000000000401";
    let (empty_more_effect, empty_more) = pin_probe(
        "w3b-pins-empty-more",
        0x7108,
        vec![
            ResponsePlan::json(pins_page(vec![], true, cursor_value(empty_more_cursor))),
            ResponsePlan::json(empty_pins_page()),
        ],
        "succeeded",
    );
    assert_model_noio(&empty_more, &empty_more_effect, Some("pins_unavailable"));
    assert_eq!(empty_more.read_other_params.len(), 1);
    let empty_more_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"empty_page_with_has_more",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1391:If","ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise"],
        "python_expectation":"has_more with an empty item page cannot produce the required last-pin cursor, so fair validation raises HostContractError('host_run_pins cursor mismatch')",
        "rust_observed":capture_debug(&empty_more),
        "rust_rejection_evidence":empty_more_success,
        "post_repair_behavior":"W19 repaired Rust rejects an empty advancing page before another read or provider IO."
    }));

    let invalid_cursor_pin_id = "00000000-0000-0000-0000-000000000501";
    let invalid_cursor_pin = pin_with_id(invalid_cursor_pin_id, "tool.invalid_uuid_cursor");
    let (invalid_cursor_effect, invalid_cursor) = pin_probe(
        "w3b-pins-invalid-uuid-cursor",
        0x7109,
        vec![
            ResponsePlan::json(pins_page(
                vec![invalid_cursor_pin],
                true,
                cursor_value("not-a-uuid"),
            )),
            ResponsePlan::json(empty_pins_page()),
        ],
        "succeeded",
    );
    assert_model_noio(
        &invalid_cursor,
        &invalid_cursor_effect,
        Some("pins_unavailable"),
    );
    assert_eq!(invalid_cursor.read_other_params.len(), 1);
    let invalid_cursor_success = json!({"rejected_before_provider_io":true,"read_pages":1});
    probes.push(json!({
        "probe":"non_uuid_cursor_accepted_as_opaque_text",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1407:ExceptHandler","ORIGINAL:v24/host/worker.py:_run_pins:1408:Raise"],
        "python_expectation":"exact Python cursor equality normally rejects this input earlier as cursor mismatch; the defensive UUID parse at lines 1407/1408 is unreachable for canonical previous UUIDs. There is therefore no Python behavioral trigger for Rust to reproduce.",
        "rust_observed":capture_debug(&invalid_cursor),
        "rust_rejection_evidence":invalid_cursor_success,
        "post_repair_behavior":"W19 repaired Rust rejects the noncanonical cursor as exact cursor mismatch before another read; Python defensive UUID-parse lines remain unreachable."
    }));

    let null_cursor_pin_id = "00000000-0000-0000-0000-000000000601";
    let null_cursor_pin = pin_with_id(null_cursor_pin_id, "tool.null_cursor");
    let (null_cursor_effect, null_cursor) = pin_probe(
        "w3b-pins-null-cursor",
        0x7110,
        vec![ResponsePlan::json(pins_page(
            vec![null_cursor_pin],
            true,
            Value::Null,
        ))],
        "succeeded",
    );
    assert_model_noio(&null_cursor, &null_cursor_effect, Some("pins_unavailable"));
    assert_eq!(null_cursor.read_other_params.len(), 1);
    probes.push(json!({
        "probe":"null_cursor_with_has_more",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1391:If","ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise","ORIGINAL:v24/host/worker.py:_run_pins:1402:If","ORIGINAL:v24/host/worker.py:_run_pins:1403:Raise"],
        "python_expectation":"the exact cursor-equality validation rejects the null cursor first as cursor mismatch; the later exact-shape check at lines 1402/1403 is defensive and unreachable after line 1391 for nonempty pages",
        "rust_observed":capture_debug(&null_cursor),
        "divergence":"Rust does not raise the Python owner contract error. Its local pin-read helper returns None, and prepare becomes durable no-io local failure detail pins_unavailable."
    }));

    let nonadvancing_item_id = "00000000-0000-0000-0000-000000000701";
    let nonadvancing_cursor_id = "00000000-0000-0000-0000-000000000700";
    let first_pin = pin_with_id(nonadvancing_cursor_id, "tool.nonadvancing_first");
    let repeated_pin = pin_with_id(nonadvancing_item_id, "tool.nonadvancing_repeated");
    let mut nonadvancing_pages = vec![ResponsePlan::json(pins_page(
        vec![first_pin],
        true,
        cursor_value(nonadvancing_cursor_id),
    ))];
    for _ in 0..1023 {
        nonadvancing_pages.push(ResponsePlan::json(pins_page(
            vec![repeated_pin.clone()],
            true,
            cursor_value(nonadvancing_cursor_id),
        )));
    }
    let (nonadvancing_effect, nonadvancing) = pin_probe(
        "w3b-pins-nonadvancing-loop",
        0x7111,
        nonadvancing_pages,
        "succeeded",
    );
    assert_model_noio(
        &nonadvancing,
        &nonadvancing_effect,
        Some("pins_unavailable"),
    );
    assert_eq!(nonadvancing.read_other_params.len(), 2);
    probes.push(json!({
        "probe":"nonadvancing_cursor_pagination_cap",
        "target_branches":["ORIGINAL:v24/host/worker.py:_run_pins:1409:If","ORIGINAL:v24/host/worker.py:_run_pins:1410:Raise"],
        "python_expectation":"the second page's required exact cursor is the advanced last pin identity; returning the old cursor is rejected earlier as cursor mismatch. The later did-not-advance defensive branch at lines 1409/1410 is unreachable after lines 1391-1393 and 1388/1389.",
        "rust_observed":capture_debug(&nonadvancing),
        "post_repair_behavior":"W19 repaired Rust rejects the nonadvancing valid-looking cursor at the second page before a third read; the 1024-page cap is no longer the rejection mechanism.",
        "read_after_params":read_other_afters(&nonadvancing)
    }));
    pin_repair_pair_rows(
        &mut rows,
        "fair_nonadvancing_cursor",
        json!({
            "probes":["nonadvancing_cursor_pagination_cap"],
            "classification":"POST_REPAIR_REGRESSION_CONTROL_PLUS_PYTHON_DEFENSIVE_BRANCH_REACHABILITY",
            "closure_disposition":"fair row superseded by W19 ordinary repair binding; exact single row remains open pending amendment; Python lines 1409/1410 remain defensive/unreachable after earlier exact cursor validation"
        }),
    );

    emit(
        TEST_PINS_RESIDUAL,
        json!({
            "pin_residual_case_rows":rows,
            "probes":probes,
            "python_exact_reachability_note":"In exact Python fair _run_pins, line 1391 requires next_cursor exactly equal to {'pin_id': str(previous)} where previous is the current page's last pin UUID. Consequently the later exact-shape, UUID-parse, and did-not-advance defensive checks at lines 1402/1403, 1407/1408, and 1409/1410 cannot fire for canonical UUID pins after the earlier equality/order validations. W3b does not use these unreachable defensive lines as closure targets.",
            "binding_disposition":"No pin branch or case is closed by this test. All pin validation differences are recorded as product divergence/reachability evidence because Rust does not implement fair-only strict page, identity, ordering, exact cursor equality, UUID, or advancement validation."
        }),
    );
}

fn c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus() {
    let mut rows = Vec::new();
    let scenarios = [
        ("start_seed", "start", valid_start_request("start"), false),
        ("spawn_seed", "spawn", valid_start_request("spawn"), false),
        ("steer_append", "steer", steer_request(), true),
        (
            "respond_canonical_append",
            "respond",
            respond_request(),
            true,
        ),
        ("lease_plus1", "start", valid_start_request("start"), false),
    ];
    for (index, (variant, cause, request, seed_history)) in scenarios.into_iter().enumerate() {
        let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x3000 + index);
        let root = scratch(&format!("payload-{variant}"));
        let journal = journal_path(&root);
        if seed_history {
            seed_prepare_record(
                &journal,
                "00000000-0000-0000-0000-000000003999",
                &valid_start_request("start"),
                Some(RUN),
                json!([{"role":"user","content":"durable history seed"}]),
                json!([]),
            );
        }
        let transport_root = root.join("transport");
        let script = model_script(
            &effect,
            &request,
            Some(RUN),
            LEASE_FAR,
            successful_pin_responses(),
            "succeeded",
        );
        let (observation, stats, no_io) = run(async {
            let fake = FakePg::start(script).expect("w3 payload fake start");
            let pump =
                connect_owner(&fake, &journal, Some(model_parts(&transport_root, true))).await;
            let (pump, claimed) = claim_model(pump, &effect).await;
            let (pump, prepared) = pump.prepare_effect(claimed).expect("w3 payload prepare");
            let no_io = prepared.is_no_io();
            let idle = pump.run_prepared(prepared).await.expect("w3 payload run");
            let stats = idle.core().stats().clone();
            drop(idle);
            (fake.observation(), stats, no_io)
        });
        let capture = FlowCapture {
            rows: journal_rows(&journal),
            operations: operation_sequence(&observation),
            read_other_params: extended_events(&observation)
                .into_iter()
                .filter(|(_, operation, _)| *operation == Operation::ReadOther)
                .map(|(_, _, params)| params)
                .collect(),
            stats,
            no_io,
            transport_calls: child_dir_count(&transport_root),
        };
        let (expected_seed, expected_appended) = match cause {
            "start" | "spawn" => (
                json!([
                    {"role":"system","content":"w3 system seed"},
                    {"role":"user","content":"w3 user seed"}
                ]),
                json!([]),
            ),
            "steer" => (
                Value::Null,
                json!([{"role":"user","content":"steer exactly once"}]),
            ),
            "respond" => (
                Value::Null,
                json!([{"role":"user","content":"{\"a\":\"一\",\"z\":2}"}]),
            ),
            _ => unreachable!(),
        };
        assert_successful_prepare(
            &capture,
            &effect,
            &request,
            expected_seed,
            expected_appended,
        );
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("PREPARE-MODEL", entry, variant),
                "behaviorally_proven",
                json!({
                    "shared_spine_entry_replay":entry,
                    "transport_calls":capture.transport_calls,
                    "operations":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>()
                }),
            ));
        }
        cleanup(&root);
    }
    emit(TEST_PAYLOADS, json!({"prepare_payload_rows":rows}));
}

fn c2_w3_already_prepared_reuses_durable_prepare_without_duplicate() {
    let effect = "00000000-0000-0000-0000-000000004000";
    let request = valid_start_request("start");
    let root = scratch("already-prepared");
    let journal = journal_path(&root);
    seed_prepare_record(
        &journal,
        effect,
        &request,
        Some(RUN),
        json!([{"role":"user","content":"durable first prepare"}]),
        json!([]),
    );
    let transport_root = root.join("transport");
    let script = model_script(
        effect,
        &request,
        Some(RUN),
        LEASE_FAR,
        successful_pin_responses(),
        "succeeded",
    );
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w3 already fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root, true))).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w3 already prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("w3 already run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    let rows = journal_rows(&journal);
    let events = event_types_for(&rows, effect);
    assert_eq!(
        events
            .iter()
            .filter(|event| event.as_str() == "effect_prepared")
            .count(),
        1,
        "already-prepared restart must not duplicate effect_prepared: {events:?}"
    );
    assert!(!no_io);
    assert_eq!(child_dir_count(&transport_root), 1);
    assert_eq!(stats.settled.decimal(), "1");
    let mut evidence_rows = Vec::new();
    for entry in ENTRY_MODES {
        evidence_rows.push(row_status(
            &ledger_case("PREPARE-MODEL", entry, "already_prepared"),
            "behaviorally_proven",
            json!({"shared_spine_entry_replay":entry,"effect_prepared_count":1}),
        ));
    }
    emit(
        TEST_ALREADY,
        json!({
            "already_prepared_rows":evidence_rows,
            "operations":operation_sequence(&observation).iter().map(|op| format!("{op:?}")).collect::<Vec<_>>()
        }),
    );
    cleanup(&root);
}

fn c2_w3_crash_recovery_prepared_and_started_do_not_reexecute() {
    let mut rows = Vec::new();

    let effect_prepared = "00000000-0000-0000-0000-000000004100";
    let request = valid_start_request("start");
    let root = scratch("crash-after-prepared");
    let journal = journal_path(&root);
    seed_prepare_record(
        &journal,
        effect_prepared,
        &request,
        Some(RUN),
        json!([{"role":"user","content":"pre-crash durable prepare"}]),
        json!([]),
    );
    let transport_root = root.join("transport");
    let script = model_script(
        effect_prepared,
        &request,
        Some(RUN),
        LEASE_FAR,
        successful_pin_responses(),
        "succeeded",
    );
    run(async {
        let fake = FakePg::start(script).expect("w3 crash prepared fake");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root, true))).await;
        let (pump, claimed) = claim_model(pump, effect_prepared).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w3 crash prepare");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w3 crash prepared run");
        drop(idle);
    });
    let prepared_rows = journal_rows(&journal);
    let prepared_events = event_types_for(&prepared_rows, effect_prepared);
    assert_eq!(
        prepared_events
            .iter()
            .filter(|event| event.as_str() == "effect_prepared")
            .count(),
        1
    );
    assert_eq!(
        prepared_events
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        1
    );
    assert_eq!(
        child_dir_count(&transport_root),
        1,
        "no duplicate provider execution"
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("PREPARE-MODEL", entry, "crash_after_prepared"),
            "behaviorally_proven",
            json!({"shared_spine_entry_replay":entry,"durable_state_equivalence":"seeded post-crash effect_prepared state; scripted crash hook itself is not claimed","effect_prepared_count":1,"dispatch_started_count":1,"provider_calls":1}),
        ));
    }
    cleanup(&root);

    let effect_started = "00000000-0000-0000-0000-000000004101";
    let root = scratch("crash-after-started");
    let journal = journal_path(&root);
    seed_prepare_record(
        &journal,
        effect_started,
        &request,
        Some(RUN),
        json!([{"role":"user","content":"pre-crash durable prepare"}]),
        json!([]),
    );
    seed_started_record(&journal, effect_started, &request, Some(RUN));
    let transport_root = root.join("transport");
    let script = model_script(
        effect_started,
        &request,
        Some(RUN),
        LEASE_FAR,
        successful_pin_responses(),
        "succeeded",
    );
    let (observation, stop) = run(async {
        let fake = FakePg::start(script).expect("w3 crash started fake");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root, true))).await;
        let (pump, claimed) = claim_model(pump, effect_started).await;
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
        "started debt must not reexecute"
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    let stop = stop.expect("started-without-finished must stop with debt");
    assert!(stop.debt_ids.contains(effect_started));
    let started_rows = journal_rows(&journal);
    let started_events = event_types_for(&started_rows, effect_started);
    assert_eq!(
        started_events
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        1
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("PREPARE-MODEL", entry, "crash_after_started"),
            "behaviorally_proven",
            json!({"shared_spine_entry_replay":entry,"durable_state_equivalence":"seeded post-crash dispatch_started state; scripted crash hook itself is not claimed","dispatch_started_count":1,"provider_calls":0,"settle_count":0}),
        ));
    }
    emit(TEST_RECOVERY, json!({"crash_recovery_rows":rows}));
    cleanup(&root);
}

fn c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors() {
    let mut rows = Vec::new();
    let valid = valid_start_request("start");
    let active_alpha = pin_item(4, "tool.alpha", false);
    let active_beta = pin_item(5, "tool.beta", false);
    let released = pin_item(3, "tool.released", true);
    let scenarios: Vec<(&str, Vec<ResponsePlan>, bool, usize, Option<&str>)> = vec![
        (
            "pins_empty",
            vec![ResponsePlan::json(empty_pins_page())],
            false,
            1,
            None,
        ),
        (
            "released_filter",
            vec![ResponsePlan::json(pins_page(
                vec![released.clone(), active_alpha.clone()],
                false,
                Value::Null,
            ))],
            false,
            1,
            Some("tool.alpha"),
        ),
        (
            "multipage",
            vec![
                ResponsePlan::json(pins_page(
                    vec![active_alpha.clone()],
                    true,
                    json!({"pin_id":active_alpha["pin_id"]}),
                )),
                ResponsePlan::json(pins_page(vec![active_beta.clone()], false, Value::Null)),
            ],
            false,
            1,
            Some("tool.beta"),
        ),
        ("pin_read_error", vec![pin_error_page()], true, 0, None),
        (
            "cursor_invalid",
            vec![ResponsePlan::json(pins_page(
                vec![active_alpha.clone()],
                true,
                Value::Null,
            ))],
            true,
            0,
            None,
        ),
    ];
    for (index, (variant, pin_responses, expect_no_io, expected_calls, expected_tool)) in
        scenarios.into_iter().enumerate()
    {
        let read_count = pin_responses.len();
        let effect = format!("00000000-0000-0000-0000-00000000{:04x}", 0x5000 + index);
        let capture = run_model_flow(
            &format!("pins-{variant}"),
            &effect,
            &valid,
            Some(RUN),
            LEASE_FAR,
            pin_responses,
            if expect_no_io { "failed" } else { "succeeded" },
            AdapterMode::Fake,
        );
        assert_eq!(
            capture.transport_calls, expected_calls,
            "{variant} provider calls"
        );
        assert_eq!(capture.no_io, expect_no_io, "{variant} no-io state");
        let read_other_count = capture
            .operations
            .iter()
            .filter(|operation| **operation == Operation::ReadOther)
            .count();
        assert_eq!(read_other_count, read_count, "{variant} pin page count");
        if expect_no_io {
            assert_model_noio(&capture, &effect, Some("pins_unavailable"));
        } else {
            let started = payload_for(&capture.rows, &effect, "dispatch_started");
            let tools = started
                .pointer("/prepared/tools")
                .cloned()
                .unwrap_or_else(|| json!([]));
            match variant {
                "pins_empty" => {
                    assert!(
                        started.pointer("/prepared/tools").is_none(),
                        "empty pin projection must omit the tools member: {started}"
                    );
                    assert_eq!(tools, json!([]));
                }
                "released_filter" => {
                    assert_eq!(tools.as_array().map(Vec::len), Some(1));
                    assert!(tools.to_string().contains("tool.alpha"));
                    assert!(!tools.to_string().contains("tool.released"));
                }
                "multipage" => {
                    assert_eq!(tools.as_array().map(Vec::len), Some(2));
                    let text = tools.to_string();
                    assert!(
                        text.find("tool.alpha").expect("alpha")
                            < text.find("tool.beta").expect("beta")
                    );
                }
                _ => {}
            }
            if let Some(expected) = expected_tool {
                assert!(tools.to_string().contains(expected));
            }
        }
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("HISTORY-PINS", entry, variant),
                "behaviorally_proven",
                json!({
                    "shared_spine_entry_replay":entry,
                    "read_pages":read_count,
                    "transport_calls":capture.transport_calls,
                    "no_io":capture.no_io
                }),
            ));
            if variant == "pin_read_error" {
                rows.push(row_status(
                    &ledger_case("PREPARE-MODEL", entry, "pins_unavailable"),
                    "behaviorally_proven",
                    json!({"shared_spine_entry_replay":entry,"same_observable_noio":"pins_unavailable"}),
                ));
            }
        }
    }
    emit(
        TEST_PINS,
        json!({
            "pins_rows":rows,
            "fair_ordering_blocker":"Rust read_run_pins has no fair-only duplicate/order/nonadvancing-cursor contract validation; those rows and their fair-only branch internals remain UNBOUND rather than substituting pins_unavailable or build duplicate-key behavior."
        }),
    );
}

fn append_journal_payload(
    journal: &Path,
    event: &str,
    effect: &str,
    mut payload: Value,
    run_id: Option<&str>,
) {
    if event == "effect_prepared" {
        payload
            .as_object_mut()
            .expect("prepared payload object")
            .entry("request")
            .or_insert_with(|| json!({"cause":"start"}));
        payload
            .as_object_mut()
            .expect("prepared payload object")
            .entry("claim")
            .or_insert_with(|| claim_json(1, 1));
    } else if event == "dispatch_finished" && payload["kind"] == json!("model_call") {
        let object = payload.as_object_mut().expect("model finish object");
        object
            .entry("request")
            .or_insert_with(|| json!({"cause":"start"}));
        object.entry("claim").or_insert_with(|| claim_json(1, 1));
        object
            .entry("outcome")
            .or_insert_with(|| json!({"class":"success"}));
        object.entry("http_status").or_insert_with(|| json!(200));
        object
            .entry("raw_response_base64")
            .or_insert_with(|| json!(""));
        object.entry("wall_ms").or_insert_with(|| json!(0));
        object.entry("mapping").or_insert_with(|| json!({}));
        object.entry("tool_calls").or_insert_with(|| json!([]));
        object.entry("reason").or_insert_with(|| Value::Null);
    } else if event == "dispatch_finished" && payload["kind"] == json!("tool_call") {
        let object = payload.as_object_mut().expect("tool finish object");
        object
            .entry("request")
            .or_insert_with(|| json!({"tool_call_id":"seeded"}));
        object.entry("claim").or_insert_with(|| claim_json(1, 1));
        object
            .entry("outcome")
            .or_insert_with(|| json!({"class":"success"}));
        object
            .entry("tool_result")
            .or_insert_with(|| json!({"status":"ok","output":{"value":1},"usage":{}}));
        object.entry("reason").or_insert_with(|| Value::Null);
    }
    let mut host = HostJournal::open(journal).expect("w3 history journal open");
    host.append(event, effect, DIGEST_ZERO, &py_json(&payload), run_id, None)
        .expect("w3 history append");
    host.close().expect("w3 history journal close");
}

fn c2_w3_history_journal_table_replays_seed_append_and_tool_order() {
    let root = scratch("history-table");
    let journal = journal_path(&root);
    let assistant_effect = "00000000-0000-0000-0000-000000006001";
    let reasoning = "exact reasoning 一\nwith whitespace  ";
    let assistant = json!({
        "role":"assistant",
        "content":null,
        "reasoning_content":reasoning,
        "tool_calls":[
            {"id":"call-0","name":"tool.alpha","arguments":"{}"},
            {"id":"call-1","name":"tool.beta","arguments":"{}"}
        ]
    });
    append_journal_payload(
        &journal,
        "effect_prepared",
        "00000000-0000-0000-0000-000000006000",
        json!({"kind":"model_call","seed_messages":[{"role":"system","content":"first seed"}],"appended_messages":[{"role":"user","content":"steer text"}]}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "effect_prepared",
        "00000000-0000-0000-0000-00000000600f",
        json!({"kind":"model_call","seed_messages":[{"role":"system","content":"later ignored seed"}],"appended_messages":[{"role":"user","content":"{\"a\":1}"}]}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        assistant_effect,
        json!({"kind":"model_call","assistant_message":assistant}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        "00000000-0000-0000-0000-000000006002",
        json!({"kind":"tool_call","parent_effect_id":assistant_effect,"ordinal":1,"tool_message":{"role":"tool","tool_call_id":"call-1","content":"second"}}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        "00000000-0000-0000-0000-000000006003",
        json!({"kind":"tool_call","parent_effect_id":assistant_effect,"ordinal":0,"tool_message":{"role":"tool","tool_call_id":"call-0","content":"first"}}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        "00000000-0000-0000-0000-000000006004",
        json!({"kind":"tool_call","parent_effect_id":"00000000-0000-0000-0000-00000000ffff","ordinal":0,"tool_message":{"role":"tool","tool_call_id":"orphan","content":"orphan dropped"}}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        "00000000-0000-0000-0000-000000006005",
        json!({"kind":"tool_call","parent_effect_id":null,"ordinal":0,"tool_message":{"role":"tool","tool_call_id":"invalid","content":"invalid dropped"}}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "dispatch_finished",
        "00000000-0000-0000-0000-000000006006",
        json!({"kind":"model_call","assistant_message":null}),
        Some(RUN),
    );
    append_journal_payload(
        &journal,
        "effect_prepared",
        "00000000-0000-0000-0000-000000006007",
        json!({"kind":"model_call","local_failure":{"code":"adapter_absent","detail":null}}),
        Some(RUN),
    );

    let host = HostJournal::open(&journal).expect("w3 history reopen");
    let records = host.records_for_run(&pg_agent_pump::journal::JournalText::from_text(RUN));
    let history = build_history(&records);
    let actual = canonical_messages(&history);
    let expected = json!([
        {"role":"system","content":"first seed"},
        {"role":"user","content":"steer text"},
        {"role":"user","content":"{\"a\":1}"},
        assistant,
        {"role":"tool","tool_call_id":"call-0","content":"first"},
        {"role":"tool","tool_call_id":"call-1","content":"second"}
    ]);
    assert_eq!(actual, expected, "exact journal history projection");
    assert_eq!(actual[3]["reasoning_content"], json!(reasoning));
    assert!(!actual.to_string().contains("orphan dropped"));
    assert!(!actual.to_string().contains("invalid dropped"));
    assert!(!actual.to_string().contains("adapter_absent"));
    drop(host);

    let mut rows = Vec::new();
    for variant in [
        "first_seed",
        "later_seed_ignored",
        "steer_respond",
        "reasoning_exact",
        "parent_ordinal_order",
        "missing_parent",
        "noio_no_fake_history",
    ] {
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("HISTORY-PINS", entry, variant),
                "behaviorally_proven",
                json!({"shared_spine_entry_replay":entry,"history_len":actual.as_array().map(Vec::len)}),
            ));
        }
    }
    emit(
        TEST_HISTORY,
        json!({"history_rows":rows,"exact_history":actual}),
    );
    cleanup(&root);
}

fn c2_w3b_prepare_preflight_order_and_credential_boundary() {
    let valid_request = valid_start_request("start");
    let valid_effect = build_effect(valid_request.clone());
    let pins = build_pins();
    let absent_config = build_config(false, None);
    let present_config = build_config(true, None);

    let absent_error = build(&valid_effect, &[], &pins, &absent_config)
        .expect_err("credential-absent control must fail before send");
    assert_eq!(absent_error.reason(), "credentials_absent");
    let present = build(&valid_effect, &[], &pins, &present_config)
        .expect("credential-present positive control with otherwise fixed valid inputs");
    let present_body = canonical_json(&present.body);
    assert_eq!(present_body["model"], json!("deepseek-flash"));
    assert!(present_body.get("tools").is_some());
    assert_eq!(present.timeout_ms, 30_000);
    assert_eq!(present.lease_ms, 90_000);

    let invalid_effect = py_json(&json!({"request":null}));
    let absent_invalid_error = build(&invalid_effect, &[], &pins, &absent_config)
        .expect_err("credential check precedes request-shape validation");
    assert_eq!(absent_invalid_error.reason(), "credentials_absent");
    let present_invalid_error = build(&invalid_effect, &[], &pins, &present_config).expect_err(
        "credential-present invalid request control must fail after the credential gate",
    );
    assert_eq!(present_invalid_error.reason(), "request_invalid");

    let preflight_branch_evidence = json!({
        "binding_scope":"pure v24/host/deepseek.py preflight credential-presence decision only",
        "python_exact_lines":{
            "198":"if not self._api_key:",
            "199":"return detail('credentials_absent')",
            "200":"return None"
        },
        "rust_equivalent_observable":"provider::build returns KnownPreSendFailure::CredentialsAbsent for credentials_present=false and passes the credential gate for credentials_present=true before any provider transport exists",
        "fixed_controls":{
            "timeout_s":30.0,
            "history":"empty fixed array",
            "pins":"same fixed valid active tool pin",
            "request":"same valid start request for absent/present opposite rows"
        },
        "opposite_rows":{
            "credentials_absent":{
                "credentials_present":false,
                "observed_error":"credentials_absent"
            },
            "credential_gate_passes":{
                "credentials_present":true,
                "observed_model":present_body["model"],
                "observed_timeout_ms":present.timeout_ms,
                "observed_lease_ms":present.lease_ms,
                "claim":"only the credential gate passes; whole-build success is not part of the Python preflight claim"
            }
        },
        "ordering_controls":{
            "absent_plus_invalid_request":"credentials_absent",
            "present_plus_invalid_request":"request_invalid",
            "note":"these controls isolate the credential gate inside build; they do not bind timeout-vs-credential ordering"
        },
        "explicit_exclusions":[
            "no claim about derivation of credentials_present from raw secret strings, including Python empty-string truthiness",
            "no claim that Rust has a separate structural preflight seam",
            "no claim about worker-level PREPARE-MODEL.preflight_rejected ordering or _prepare_model lines 1118/1119",
            "no claim about Python DeepSeekAdapter.build's separate credential check",
            "no compile-only, seam-existence, or type-enforcement evidence"
        ]
    });

    let mut ordering_probes = Vec::new();
    let probe_noio = |label: &str,
                      serial: usize,
                      request: Value,
                      adapter_mode: AdapterMode,
                      pin_responses: Vec<ResponsePlan>,
                      expected_code: &str,
                      expected_detail: Option<&str>| {
        let effect = format!("00000000-0000-0000-0000-00000000{:04x}", serial);
        let capture = run_model_flow(
            label,
            &effect,
            &request,
            Some(RUN),
            LEASE_FAR,
            pin_responses,
            "succeeded",
            adapter_mode,
        );
        assert_model_noio(&capture, &effect, Some(expected_code));
        if let Some(detail) = expected_detail {
            let prepared = payload_for(&capture.rows, &effect, "effect_prepared");
            assert_eq!(
                prepared
                    .pointer("/local_failure/detail")
                    .and_then(Value::as_str),
                Some(detail),
                "{label}: exact local failure detail"
            );
        }
        assert_eq!(
            capture.read_other_params.len(),
            1,
            "{label}: Rust claim-time reread must issue exactly one scripted pin page read"
        );
        assert!(
            capture.operations.contains(&Operation::ReadOther),
            "{label}: pin host read missing from operation trace"
        );
        json!({
            "probe":label,
            "expected_local_failure_code":expected_code,
            "expected_local_failure_detail":expected_detail,
            "rust_observed":capture_debug(&capture),
            "journal_events":event_types_for(&capture.rows, &effect)
        })
    };

    ordering_probes.push(probe_noio(
        "w3b-order-adapter-absent",
        0x7200,
        valid_start_request("start"),
        AdapterMode::Absent,
        successful_pin_responses(),
        "adapter_absent",
        None,
    ));
    ordering_probes.push(probe_noio(
        "w3b-order-credential-absent",
        0x7201,
        valid_start_request("start"),
        AdapterMode::CredentialsAbsent,
        successful_pin_responses(),
        "build",
        Some("credentials_absent"),
    ));
    ordering_probes.push(probe_noio(
        "w3b-order-malformed-request-reserve-zero",
        0x7202,
        json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":0}}),
        AdapterMode::Fake,
        successful_pin_responses(),
        "build",
        Some("reserve_zero"),
    ));
    ordering_probes.push(probe_noio(
        "w3b-order-pins-error",
        0x7203,
        valid_start_request("start"),
        AdapterMode::Fake,
        vec![pin_error_page()],
        "pins_unavailable",
        None,
    ));

    let mut residual_rows = Vec::new();
    unbound_pair_rows(
        &mut residual_rows,
        "PREPARE-MODEL",
        "preflight_rejected",
        json!({
            "classification":"PRODUCT_DIVERGENCE",
            "python_exact":"adapter.preflight() runs in _prepare_model before history/pins are read; a credentials_absent preflight result returns no-io failure reason credentials_absent with no HostRead::RunPins operation",
            "rust_exact":"read_run_pins is part of claim_and_reread before prepare_model/provider build; the credential-absent probe above still records one HostRead::RunPins operation before the durable build no-io result",
            "closure_disposition":"worker-level preflight cases and _prepare_model lines 1118/1119 remain unbound"
        }),
    );
    unbound_pair_rows(
        &mut residual_rows,
        "PREPARE-MODEL",
        "build_unclassified_presend",
        json!({
            "classification":"NO_PUBLIC_INGRESS_PRODUCT_DIVERGENCE",
            "python_exact":"an arbitrary non-HostContractError exception escaping DeepSeekAdapter.build is classified as build_unclassified_presend",
            "rust_exact":"provider::build has a closed KnownPreSendFailure result type and no public arbitrary-exception input or panic-as-normal-failure path; compile/type facts are recorded only as divergence context, not closure evidence",
            "closure_disposition":"build_unclassified_presend cases remain unbound"
        }),
    );

    emit(
        TEST_PREPARE_RESIDUAL,
        json!({
            "preflight_branch_evidence":preflight_branch_evidence,
            "owner_ordering_probes":ordering_probes,
            "worker_level_residual_rows":residual_rows,
            "crash_hook_residuals":[
                {
                    "branches":["ORIGINAL:v24/host/worker.py:_prepare_model:1149:If","ORIGINAL:v24/host/worker.py:_prepare_model:1150:Raise"],
                    "python_trigger":"crash_after == 'prepared' after appending effect_prepared and before the lease boundary",
                    "rust_observation":"the public owner/prepare API has no crash_after script input or post-journal crash hook seam; W3's durable post-crash recovery probe is a positive state-recovery control but is not evidence for the scripted crash branch"
                },
                {
                    "branches":["ORIGINAL:v24/host/worker.py:_prepare_model:1164:If","ORIGINAL:v24/host/worker.py:_prepare_model:1165:Raise"],
                    "python_trigger":"crash_after == 'started' after appending dispatch_started and before returning the prepared effect",
                    "rust_observation":"the public owner/prepare API has no crash_after script input or post-dispatch-start crash hook seam; W3's durable started recovery probe is a positive state-recovery control but is not evidence for the scripted crash branch"
                }
            ],
            "lease_type_validation_residual":{
                "branches":["ORIGINAL:v24/host/deepseek.py:lease_ms:204:If","ORIGINAL:v24/host/deepseek.py:lease_ms:205:Raise"],
                "python_exact":"bool, str, bytes, and other non-number timeout values raise TypeError('timeout_s must be a number') before numeric finite/range validation",
                "rust_ingress":"AdapterConfig.timeout_s is constructed as f64 in Rust; no deserialization/config loader path in the packet-visible Rust owner/provider ingress supplies a non-number dynamic value to claim_lease_ms",
                "closure_disposition":"unbound no-ingress; type enforcement is not used as closure evidence"
            },
            "binding_disposition":"Only ORIGINAL:v24/host/deepseek.py:preflight branches 198/199/200 are candidates for behavior_equivalence binding from this test. Worker preflight, crash-hook, unclassified-build, pin-validation, and lease type-validation rows remain unbound."
        }),
    );
}

fn build_effect(request: Value) -> PythonValue {
    py_json(&json!({"request":request}))
}

fn build_config(credentials: bool, ceiling: Option<u64>) -> AdapterConfig {
    AdapterConfig {
        credentials_present: credentials,
        body_byte_ceiling: ceiling,
        timeout_s: 30.0,
    }
}

fn build_pins() -> Vec<PythonValue> {
    vec![py_json(&pin_item(1, "tool.alpha", false))]
}

fn c2_w3_provider_build_table_covers_presend_branches() {
    let valid_request = valid_start_request("start");
    let valid_effect = build_effect(valid_request.clone());
    let pins = build_pins();
    let mut rows = Vec::new();
    let mut check_error = |name: &str,
                           effect: &PythonValue,
                           pins: &[PythonValue],
                           config: &AdapterConfig,
                           expected: &str| {
        let error = build(effect, &[], pins, config).expect_err(&format!("{name} must fail"));
        assert_eq!(error.reason(), expected, "{name} exact pre-send reason");
        rows.push(json!({"row":name,"error":expected}));
    };

    check_error(
        "credentials_absent",
        &valid_effect,
        &[],
        &build_config(false, None),
        "credentials_absent",
    );
    check_error(
        "request_not_dict",
        &py_json(&json!({"request":null})),
        &[],
        &build_config(true, None),
        "request_invalid",
    );
    check_error(
        "cause_invalid",
        &build_effect(json!({"cause":"bad","reserve":{"tokens":10000}})),
        &[],
        &build_config(true, None),
        "request_invalid",
    );
    check_error(
        "reserve_zero",
        &build_effect(
            json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":0}}),
        ),
        &[],
        &build_config(true, None),
        "reserve_zero",
    );
    check_error(
        "body_too_large",
        &valid_effect,
        &[],
        &build_config(true, Some(1)),
        "body_too_large",
    );
    check_error(
        "max_output_tokens_invalid",
        &build_effect(
            json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}],"max_output_tokens":true},"reserve":{"tokens":10000}}),
        ),
        &[],
        &build_config(true, None),
        "max_output_tokens_invalid",
    );
    check_error(
        "reserve_insufficient_no_ceiling",
        &build_effect(
            json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":10}}),
        ),
        &[],
        &build_config(true, None),
        "reserve_insufficient",
    );

    let success = build(&valid_effect, &[], &pins, &build_config(true, None))
        .expect("valid build with tools");
    let success_body = canonical_json(&success.body);
    assert_eq!(success_body["model"], json!("deepseek-flash"));
    assert!(
        success_body.get("tools").is_some(),
        "non-empty pins must project tools"
    );
    assert_eq!(success.max_tokens.decimal(), "256");
    let empty_success = build(&valid_effect, &[], &[], &build_config(true, None))
        .expect("valid build without tools");
    assert!(canonical_json(&empty_success.body).get("tools").is_none());
    let clamped = build(
        &build_effect(json!({"cause":"start","input":{"messages":[{"role":"user","content":"x"}]},"reserve":{"tokens":10}})),
        &[],
        &[],
        &build_config(true, Some(100_000)),
    )
    .expect("positive ceiling changes reserve exhaustion into bounded clamp");
    assert_eq!(clamped.max_tokens.decimal(), "10");
    rows.push(json!({"row":"success_tools_present","tools":true,"max_tokens":success.max_tokens.decimal()}));
    rows.push(json!({"row":"success_tools_absent","tools":false}));
    rows.push(json!({"row":"reserve_insufficient_with_ceiling_clamped","max_tokens":clamped.max_tokens.decimal()}));

    emit(
        TEST_BUILD,
        json!({
            "provider_build_rows":rows,
            "behavioral_coverage_note":"Table exercises both accepting and rejecting paths for credentials, request/cause/reserve validation, tool projection, body ceiling, default/invalid output cap, reserve exhaustion, ceiling clamp, and successful return. preflight remains unbound as a separate seam."
        }),
    );
}

fn c2_w3_prepare_lease_clock_boundary_exactness() {
    let epoch = OwnerEpoch::new();
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("w3 clock token");
    let required = clock::worker_requirement_ms(30.0).expect("w3 worker requirement");
    assert_eq!(required, 35_000);
    let mut rows = Vec::new();
    for (variant, remaining, expected) in [
        ("lease_minus1", required - 1, false),
        ("lease_equal", required, true),
        ("lease_plus1", required + 1, true),
    ] {
        let (sample, now) = clock::gate::sample(
            epoch.clone(),
            "w3-lease-effect".into(),
            token.clone(),
            remaining * 1000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("w3 clock sample");
        assert_eq!(
            sample.remaining_ms(&epoch, "w3-lease-effect", &token, now),
            Ok(i128::from(remaining))
        );
        assert_eq!(
            sample
                .allows(
                    &epoch,
                    "w3-lease-effect",
                    &token,
                    now,
                    Admission::PrepareModel,
                    required,
                )
                .expect("w3 clock allows"),
            expected,
            "{variant} exact PrepareModel boundary"
        );
        rows.push(json!({"variant":variant,"remaining_ms":remaining,"required_ms":required,"allows":expected,"evidence_level":"pure_clock_exact"}));
    }
    emit(
        TEST_CLOCK,
        json!({
            "lease_clock_rows":rows,
            "disclosure":"Equality is exact only at the pure clock/function boundary. No owner-flow exact timing is claimed; owner-flow evidence separately covers clear insufficient denial and generous-lease dispatch."
        }),
    );
}


fn c2_w23_prepare_preflight_same_effect_bounded_recovery_witness() {
    let effect = "00000000-0000-0000-0000-000000000323";
    let request = valid_start_request("start");
    let root = scratch("w23-preflight-bounded");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_script(
        effect,
        &request,
        Some(RUN),
        LEASE_FAR,
        successful_pin_responses(),
        "failed",
    );
    let capture = run(async {
        let fake = FakePg::start(script).expect("w23 preflight bounded fake pg");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(&transport_root, false)),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w23 preflight prepare");
        assert!(prepared.is_no_io(), "credential absence must remain pre-start NoIo");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w23 preflight noio run");
        let before = fake.observation();
        let before_journal_rows = journal_rows(&journal).len();
        let before_claims = operation_count(&before, Operation::Claim);
        let before_settles = operation_count(&before, Operation::Settle);
        let before_read_other = operation_count(&before, Operation::ReadOther);
        let (idle, validation) = idle
            .recover_once(SCOPE)
            .await
            .expect("w23 preflight bounded recovery");
        let after = fake.observation();
        let stats = idle.core().stats().clone();
        drop(idle);
        (
            before,
            after,
            before_journal_rows,
            before_claims,
            before_settles,
            before_read_other,
            validation.commands.decimal(),
            validation.applied.decimal(),
            stats,
        )
    });
    let (
        before,
        after,
        before_journal_rows,
        before_claims,
        before_settles,
        before_read_other,
        recovery_commands,
        recovery_applied,
        stats,
    ) = capture;
    let after_journal_rows = journal_rows(&journal).len();
    assert_eq!(before_claims, 1);
    assert_eq!(before_settles, 1);
    assert_eq!(operation_count(&after, Operation::Claim), before_claims);
    assert_eq!(operation_count(&after, Operation::Settle), before_settles);
    assert_eq!(operation_count(&after, Operation::ReadOther), before_read_other);
    assert_eq!(operation_count(&after, Operation::Recover), 1);
    assert_eq!(after_journal_rows, before_journal_rows);
    assert_eq!(recovery_commands, "1", "one explicit recovery scan must be exactly one bounded recovery command");
    assert_eq!(recovery_applied, "0", "empty recovery must not apply/reprocess the settled effect");
    assert_eq!(child_dir_count(&transport_root), 0, "no provider child may execute");
    assert_eq!(stats.settled.decimal(), "1");
    let rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&rows, effect),
        vec!["effect_prepared", "dispatch_finished", "settlement_committed"]
    );
    let finished = payload_for(&rows, effect, "dispatch_finished");
    assert_eq!(finished.pointer("/outcome/class").and_then(Value::as_str), Some("failure"));
    emit(
        TEST_W23_PREFLIGHT_BOUNDED,
        json!({
            "effect_id":effect,
            "scenario":"credentials_absent preflight/build local failure followed by same-effect owner recovery scan",
            "pre_recovery":{"claim_count":before_claims,"settle_count":before_settles,"read_other_count":before_read_other,"journal_row_count":before_journal_rows},
            "post_recovery":{"claim_count":operation_count(&after,Operation::Claim),"settle_count":operation_count(&after,Operation::Settle),"read_other_count":operation_count(&after,Operation::ReadOther),"recover_count":operation_count(&after,Operation::Recover),"journal_row_count":after_journal_rows,"recovery_commands":recovery_commands,"recovery_applied":recovery_applied},
            "journal_events":event_types_for(&rows,effect),
            "child_dir_count":child_dir_count(&transport_root),
            "bounded_next_round":"same terminal effect is not reprocessed; one explicit owner recovery round emits only Recover and no duplicate claim/settle/provider/child effect",
            "ordering_divergence":"Rust read_run_pins occurs during claim/reread before provider build; Python adapter.preflight precedes history/pins. This divergence is disclosed rather than hidden."
        }),
    );
    cleanup(&root);
}


fn c2_w23_numeric_build_canonicalization_same_effect_bounded_witness() {
    let effect = "00000000-0000-0000-0000-000000000324";
    let root = scratch("w23-numeric-build-bounded");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let normal_row = effect_row(effect, &respond_request(), Some(RUN), LEASE_FAR).to_string();
    let numeric_row = normal_row.replace("\"z\":2", "\"z\":1e999");
    assert_ne!(
        numeric_row, normal_row,
        "raw wire fixture must replace the response z numeric lexeme with 1e999"
    );
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(numeric_row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(empty_pins_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(numeric_row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "failed"),
        );
    let (observation, stop_cause) = run(async {
        let fake = FakePg::start(script).expect("w23 numeric build fake pg");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(&transport_root, true)),
        )
        .await;
        let result = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await;
        match result {
            Ok((_pump, outcome)) => panic!("numeric canonicalization unexpectedly claimed; Rust must reject pre-start"),
            Err(stop) => (fake.observation(), format!("{:?}", stop.cause)),
        }
    });
    let rows = journal_rows(&journal);
    assert_eq!(stop_cause, "InvariantViolation");
    assert!(rows.is_empty(), "owner-stop rejection must precede journal writes: {rows:?}");
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    assert_eq!(operation_count(&observation, Operation::Recover), 0);
    assert_eq!(child_dir_count(&transport_root), 0, "no provider child may execute");
    emit(
        TEST_W23_NUMERIC_BUILD,
        json!({
            "effect_id":effect,
            "scenario":"PostgreSQL/JSON ordinary wire ingress with numeric literal 1e999 inside request.response.z",
            "input_lexeme":"1e999",
            "sensitivity_control":"finite numeric z=2 ordinary respond input is covered by c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus / respond_canonical_append and canonicalizes successfully",
            "python_oracle_static":"Python static oracle: input expression request.response.z=1e999; json.loads materializes float inf; at v24/host/deepseek.py:_messages:291 the respond branch calls _canonical(response); v24/host/deepseek.py:_canonical:113-115 uses json.dumps(..., allow_nan=False), raising ValueError (Out of range float values are not JSON compliant) before effect_prepared/provider send",
            "rust_observable":"OwnerStop InvariantViolation during ordinary claim/reread decode/type validation before effect_prepared, dispatch_started, settle, journal write, provider child, or network effect",
            "owner_stop":stop_cause,
            "operations":operation_sequence(&observation).iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
            "journal_event_count":rows.len(),
            "settle_count":operation_count(&observation,Operation::Settle),
            "child_dir_count":child_dir_count(&transport_root),
            "bounded_next_round":"owner-stop is terminal before any journal/dispatch/settle effect; no second owner round occurs and no further external effect is possible in that stopped owner"
        }),
    );
    cleanup(&root);
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w3",
        TEST_NOIO,
        "c2_spine::cases_w3::c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial",
        c2_w3_prepare_noio_table_covers_adapter_pins_build_and_lease_denial,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_PAYLOADS,
        "c2_spine::cases_w3::c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus",
        c2_w3_prepare_payloads_and_success_paths_cover_seed_append_and_lease_plus,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_ALREADY,
        "c2_spine::cases_w3::c2_w3_already_prepared_reuses_durable_prepare_without_duplicate",
        c2_w3_already_prepared_reuses_durable_prepare_without_duplicate,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_RECOVERY,
        "c2_spine::cases_w3::c2_w3_crash_recovery_prepared_and_started_do_not_reexecute",
        c2_w3_crash_recovery_prepared_and_started_do_not_reexecute,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_PINS,
        "c2_spine::cases_w3::c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors",
        c2_w3_pins_pages_table_covers_empty_released_multipage_and_bad_cursors,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_HISTORY,
        "c2_spine::cases_w3::c2_w3_history_journal_table_replays_seed_append_and_tool_order",
        c2_w3_history_journal_table_replays_seed_append_and_tool_order,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_BUILD,
        "c2_spine::cases_w3::c2_w3_provider_build_table_covers_presend_branches",
        c2_w3_provider_build_table_covers_presend_branches,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_CLOCK,
        "c2_spine::cases_w3::c2_w3_prepare_lease_clock_boundary_exactness",
        c2_w3_prepare_lease_clock_boundary_exactness,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_PINS_RESIDUAL,
        "c2_spine::cases_w3::c2_w3b_pins_fair_contract_residual_divergence_probes",
        c2_w3b_pins_fair_contract_residual_divergence_probes,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_PREPARE_RESIDUAL,
        "c2_spine::cases_w3::c2_w3b_prepare_preflight_order_and_credential_boundary",
        c2_w3b_prepare_preflight_order_and_credential_boundary,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_W23_PREFLIGHT_BOUNDED,
        "c2_spine::cases_w3::c2_w23_prepare_preflight_same_effect_bounded_recovery_witness",
        c2_w23_prepare_preflight_same_effect_bounded_recovery_witness,
    ),
    crate::evidence::Case::new(
        "w3",
        TEST_W23_NUMERIC_BUILD,
        "c2_spine::cases_w3::c2_w23_numeric_build_canonicalization_same_effect_bounded_witness",
        c2_w23_numeric_build_canonicalization_same_effect_bounded_witness,
    ),
];
