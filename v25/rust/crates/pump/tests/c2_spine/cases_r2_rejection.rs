#![allow(dead_code)]

//! W19 R2 pin-consumer rejection repair packet.
//!
//! These probes are shared-spine model-owner evidence. They validate the pin
//! page contract before item filtering/consumption or another paginated read.
//! They are not C3 fair-scheduler evidence and they do not close owner-residual
//! rows outside the narrowly authorized HISTORY-PINS repair.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::RoundStats;
use serde_json::{Value, json};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::RUN;

const OWNER: &str = "c2-r2-pins-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_r2","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"r2-ok","reasoning_content":"r2 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_PINS_CONTRACT: &str = "c2_r2_pins_page_contract_rejection_and_positive_controls";
const TEST_ZERO_EFFECT: &str = "c2_r2_pin_rejection_window_zero_effect_witness";
const TEST_W23_PIN_BOUNDED: &str =
    "c2_w23_pin_rejection_same_effect_bounded_recovery_witness";

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("r2 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w19-r2-pins-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("r2-pins", name)
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn uuid(suffix: u32) -> String {
    format!("00000000-0000-0000-0000-00000000{suffix:04x}")
}

fn valid_start_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[
            {"role":"system","content":"r2 system seed"},
            {"role":"user","content":"r2 user seed"}
        ]},
        "reserve":{"tokens":10000}
    })
}

fn effect_row(effect: &str, request: &Value) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":RUN,
            "scope_id":SCOPE,
            "kind":"model_call",
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":LEASE_FAR,
            "request":request
        }
    })
}

fn pin_item(pin_id: Value, key: &str, released: bool) -> Value {
    json!({
        "key":key,
        "pin_id":pin_id,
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

fn pin_without_identity(key: &str) -> Value {
    let mut item = pin_item(json!(uuid(0x0199)), key, false);
    item.as_object_mut().expect("pin object").remove("pin_id");
    item
}

fn pins_page(items: Vec<Value>, has_more: bool, next_cursor: Value) -> String {
    json!({"v":1,"items":items,"limit":64,"has_more":has_more,"next_cursor":next_cursor})
        .to_string()
}

fn empty_terminal_page() -> String {
    pins_page(vec![], false, Value::Null)
}

fn cursor(pin_id: &str) -> Value {
    json!({"pin_id":pin_id})
}

fn model_script(effect: &str, pin_responses: Vec<ResponsePlan>, settle_status: &str) -> Script {
    let request = valid_start_request();
    let row = effect_row(effect, &request).to_string();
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
        secret: Some(Secret::new("c2-r2-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(fake: &FakePg, journal: &Path, transport_root: &Path) -> Pump<Idle> {
    let dsn = fake.dsn("c2r2pins");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("r2 fake pg connect");
    let journal = HostJournal::open(journal).expect("r2 journal open");
    Pump::try_new(
        db,
        journal,
        Some(model_parts(transport_root)),
        None,
        PythonPolicy::default(),
    )
    .expect("r2 pump new")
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
        .expect("r2 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("r2 claim conflict"),
    }
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("r2 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("r2 journal json"))
        .collect()
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row.get("effect_id").and_then(Value::as_str) == Some(effect))
        .collect()
}

fn payload_opt(rows: &[Value], effect: &str, event: &str) -> Option<Value> {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some(event))
        .and_then(|row| row.get("payload").cloned())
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

fn operation_count(operations: &[Operation], wanted: Operation) -> usize {
    operations
        .iter()
        .filter(|operation| **operation == wanted)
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
    pin_responses: Vec<ResponsePlan>,
    settle_status: &str,
) -> FlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_script(effect, pin_responses, settle_status);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("r2 fake pg start");
        let pump = connect_owner(&fake, &journal, &transport_root).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("r2 prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("r2 run prepared");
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

struct ClaimOnlyCapture {
    operations: Vec<Operation>,
    read_other_params: Vec<Vec<Option<String>>>,
    journal_row_count: usize,
    transport_calls: usize,
}

fn run_model_claim_only(
    label: &str,
    effect: &str,
    pin_responses: Vec<ResponsePlan>,
) -> ClaimOnlyCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_script(effect, pin_responses, "failed");
    let observation = run(async {
        let fake = FakePg::start(script).expect("r2 claim-only fake pg start");
        let pump = connect_owner(&fake, &journal, &transport_root).await;
        let (pump, _claimed) = claim_model(pump, effect).await;
        drop(pump);
        fake.observation()
    });
    let capture = ClaimOnlyCapture {
        operations: operation_sequence(&observation),
        read_other_params: extended_events(&observation)
            .into_iter()
            .filter(|(_, operation, _)| *operation == Operation::ReadOther)
            .map(|(_, _, params)| params)
            .collect(),
        journal_row_count: journal_rows(&journal).len(),
        transport_calls: child_dir_count(&transport_root),
    };
    cleanup(&root);
    capture
}

fn read_other_afters(read_other_params: &[Vec<Option<String>>]) -> Vec<Option<String>> {
    read_other_params
        .iter()
        .map(|params| params.get(1).cloned().flatten())
        .collect()
}

fn operation_debug(operations: &[Operation]) -> Vec<String> {
    operations
        .iter()
        .map(|operation| format!("{operation:?}"))
        .collect()
}

fn flow_debug(capture: &FlowCapture) -> Value {
    json!({
        "operations":operation_debug(&capture.operations),
        "read_other_after_params":read_other_afters(&capture.read_other_params),
        "read_other_count":capture.read_other_params.len(),
        "no_io":capture.no_io,
        "transport_calls":capture.transport_calls,
        "executed":capture.stats.executed.decimal(),
        "settled":capture.stats.settled.decimal()
    })
}

fn check_positive_capture(
    capture: &FlowCapture,
    effect: &str,
    expected_after: &str,
) -> Vec<String> {
    let mut errors = Vec::new();
    if capture.no_io {
        errors.push("positive valid multipage control unexpectedly became no-io".to_owned());
    }
    if capture.transport_calls != 1 {
        errors.push(format!(
            "positive control must make exactly one provider call, saw {}",
            capture.transport_calls
        ));
    }
    if capture.read_other_params.len() != 2 {
        errors.push(format!(
            "positive control must read exactly two pin pages, saw {}",
            capture.read_other_params.len()
        ));
    }
    let afters = read_other_afters(&capture.read_other_params);
    if afters != vec![None, Some(expected_after.to_owned())] {
        errors.push(format!(
            "positive control cursor progression mismatch: {afters:?}"
        ));
    }
    if event_types_for(&capture.rows, effect)
        != vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed",
        ]
    {
        errors.push(format!(
            "positive control journal sequence mismatch: {:?}",
            event_types_for(&capture.rows, effect)
        ));
    }
    if let Some(started) = payload_opt(&capture.rows, effect, "dispatch_started") {
        let tools = started
            .pointer("/prepared/tools")
            .cloned()
            .unwrap_or_else(|| json!([]));
        let text = tools.to_string();
        if !text.contains("tool.alpha") || !text.contains("tool.gamma") {
            errors.push(format!("active pins missing from prepared tools: {text}"));
        }
        if text.contains("tool.released") {
            errors.push(format!("released pin leaked into prepared tools: {text}"));
        }
    } else {
        errors.push("positive control is missing dispatch_started payload".to_owned());
    }
    errors
}

fn check_rejected_capture(
    capture: &FlowCapture,
    effect: &str,
    expected_read_pages: usize,
) -> Vec<String> {
    let mut errors = Vec::new();
    if !capture.no_io {
        errors.push("invalid page was not rejected before provider IO".to_owned());
    }
    if capture.transport_calls != 0 {
        errors.push(format!(
            "rejected page caused {} provider calls",
            capture.transport_calls
        ));
    }
    if capture.read_other_params.len() != expected_read_pages {
        errors.push(format!(
            "rejected page read-count mismatch: expected {expected_read_pages}, saw {}",
            capture.read_other_params.len()
        ));
    }
    if operation_count(&capture.operations, Operation::Claim) != 1 {
        errors.push(format!(
            "expected exactly the original claim, saw {} claim operations",
            operation_count(&capture.operations, Operation::Claim)
        ));
    }
    if operation_count(&capture.operations, Operation::Settle) != 1 {
        errors.push(format!(
            "expected exactly one later original-token no-io settle, saw {}",
            operation_count(&capture.operations, Operation::Settle)
        ));
    }
    let events = event_types_for(&capture.rows, effect);
    if events
        != vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed",
        ]
    {
        errors.push(format!(
            "rejected no-io journal sequence mismatch: {events:?}"
        ));
    }
    if payload_opt(&capture.rows, effect, "dispatch_started").is_some() {
        errors.push("rejected page wrote dispatch_started".to_owned());
    }
    if let Some(prepared) = payload_opt(&capture.rows, effect, "effect_prepared") {
        if prepared
            .pointer("/local_failure/code")
            .and_then(Value::as_str)
            != Some("pins_unavailable")
        {
            errors.push(format!(
                "rejected page local failure code mismatch: {prepared}"
            ));
        }
    } else {
        errors.push("rejected page is missing effect_prepared no-io payload".to_owned());
    }
    errors
}

struct NegativeScenario {
    variant: &'static str,
    expected_read_pages: usize,
    pin_responses: Vec<ResponsePlan>,
    target_case: &'static str,
    target_branches: Vec<&'static str>,
    python_expectation: &'static str,
}

fn c2_r2_pins_page_contract_rejection_and_positive_controls() {
    let mut errors = Vec::new();
    let mut positive_rows = Vec::new();
    let mut negative_rows = Vec::new();
    let mut scenario_passed = BTreeMap::<&'static str, bool>::new();

    let alpha_id = uuid(0x0100);
    let released_id = uuid(0x0101);
    let gamma_id = uuid(0x0102);
    let positive_pages = vec![
        ResponsePlan::json(pins_page(
            vec![
                pin_item(json!(alpha_id), "tool.alpha", false),
                pin_item(json!(released_id.clone()), "tool.released", true),
            ],
            true,
            cursor(&released_id),
        )),
        ResponsePlan::json(pins_page(
            vec![pin_item(json!(gamma_id), "tool.gamma", false)],
            false,
            Value::Null,
        )),
    ];
    let positive_effect = uuid(0x8000);
    let positive = run_model_flow(
        "positive-multipage-released-filter",
        &positive_effect,
        positive_pages,
        "succeeded",
    );
    let positive_errors = check_positive_capture(&positive, &positive_effect, &released_id);
    scenario_passed.insert(
        "positive_multipage_released_filter",
        positive_errors.is_empty(),
    );
    positive_rows.push(json!({
        "variant":"positive_multipage_released_filter",
        "passed":positive_errors.is_empty(),
        "errors":positive_errors.clone(),
        "observed":flow_debug(&positive),
        "oracle_expectation":"strictly ordered UUID pins validate before filtering; the released pin participates in ordering/cursor validation but is filtered from tools; exact cursor progression advances into the second read; valid pages reach provider IO exactly once"
    }));
    for error in &positive_errors {
        errors.push(format!("positive_multipage_released_filter: {error}"));
    }

    let duplicate_id = uuid(0x0201);
    let duplicate_across_id = uuid(0x0202);
    let descending_high = uuid(0x0204);
    let descending_low = uuid(0x0203);
    let mismatch_pin = uuid(0x0301);
    let mismatch_cursor = uuid(0x0302);
    let empty_more_cursor = uuid(0x0401);
    let malformed_cursor_pin = uuid(0x0501);
    let null_cursor_pin = uuid(0x0601);
    let nonadvance_first = uuid(0x0700);
    let nonadvance_second = uuid(0x0701);

    let negative_scenarios = vec![
        NegativeScenario {
            variant: "duplicate_within_page",
            expected_read_pages: 1,
            pin_responses: vec![ResponsePlan::json(pins_page(
                vec![
                    pin_item(json!(duplicate_id.clone()), "tool.duplicate_a", false),
                    pin_item(json!(duplicate_id.clone()), "tool.duplicate_b", false),
                ],
                false,
                Value::Null,
            ))],
            target_case: "fair_duplicate_pin",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1388:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise",
            ],
            python_expectation: "strictly increasing UUID validation rejects the second equal identity before either item is consumed",
        },
        NegativeScenario {
            variant: "duplicate_across_pages",
            expected_read_pages: 2,
            pin_responses: vec![
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(duplicate_across_id.clone()),
                        "tool.duplicate_first",
                        false,
                    )],
                    true,
                    cursor(&duplicate_across_id),
                )),
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(duplicate_across_id.clone()),
                        "tool.duplicate_second",
                        false,
                    )],
                    false,
                    Value::Null,
                )),
            ],
            target_case: "fair_duplicate_pin",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1388:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise",
            ],
            python_expectation: "cross-page ordering rejects the first item on page two because it is not greater than the prior cursor UUID",
        },
        NegativeScenario {
            variant: "descending_within_page",
            expected_read_pages: 1,
            pin_responses: vec![ResponsePlan::json(pins_page(
                vec![
                    pin_item(json!(descending_high.clone()), "tool.high", false),
                    pin_item(json!(descending_low.clone()), "tool.low", false),
                ],
                false,
                Value::Null,
            ))],
            target_case: "fair_duplicate_pin",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1388:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1389:Raise",
            ],
            python_expectation: "ordered UUID validation rejects descending pin identities before consumption",
        },
        NegativeScenario {
            variant: "released_malformed_identity_validated_before_filter",
            expected_read_pages: 1,
            pin_responses: vec![ResponsePlan::json(pins_page(
                vec![pin_item(
                    json!("not-a-uuid"),
                    "tool.released_malformed",
                    true,
                )],
                false,
                Value::Null,
            ))],
            target_case: "fair_duplicate_pin",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1386:ExceptHandler",
                "ORIGINAL:v24/host/worker.py:_run_pins:1387:Raise",
            ],
            python_expectation: "every item identity, including a released pin that will later be filtered, is parsed as a UUID before filtering or consumption",
        },
        NegativeScenario {
            variant: "missing_identity_validated_before_filter",
            expected_read_pages: 1,
            pin_responses: vec![ResponsePlan::json(pins_page(
                vec![pin_without_identity("tool.missing_identity")],
                false,
                Value::Null,
            ))],
            target_case: "fair_duplicate_pin",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1386:ExceptHandler",
                "ORIGINAL:v24/host/worker.py:_run_pins:1387:Raise",
            ],
            python_expectation: "a missing pin_id is malformed identity evidence and must not silently enter the active-pin path",
        },
        NegativeScenario {
            variant: "nonadvancing_valid_looking_cursor",
            expected_read_pages: 2,
            pin_responses: vec![
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(nonadvance_first.clone()),
                        "tool.nonadvancing_first",
                        false,
                    )],
                    true,
                    cursor(&nonadvance_first),
                )),
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(nonadvance_second.clone()),
                        "tool.nonadvancing_second",
                        false,
                    )],
                    true,
                    cursor(&nonadvance_first),
                )),
                ResponsePlan::json(empty_terminal_page()),
            ],
            target_case: "fair_nonadvancing_cursor",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1391:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise",
            ],
            python_expectation: "the second page's exact cursor must equal its own last row; returning the prior valid-looking cursor is rejected before a third read rather than by the 1024-page cap",
        },
        NegativeScenario {
            variant: "malformed_cursor_shape_extra_key",
            expected_read_pages: 1,
            pin_responses: vec![
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(malformed_cursor_pin.clone()),
                        "tool.cursor_shape",
                        false,
                    )],
                    true,
                    json!({"pin_id":malformed_cursor_pin,"extra":1}),
                )),
                ResponsePlan::json(empty_terminal_page()),
            ],
            target_case: "cursor_invalid",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1391:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise",
            ],
            python_expectation: "the exact cursor object {'pin_id': canonical_last_uuid} admits no extra keys; equality validation rejects before another read",
        },
        NegativeScenario {
            variant: "cursor_mismatch_to_last_row",
            expected_read_pages: 1,
            pin_responses: vec![
                ResponsePlan::json(pins_page(
                    vec![pin_item(
                        json!(mismatch_pin.clone()),
                        "tool.cursor_mismatch",
                        false,
                    )],
                    true,
                    cursor(&mismatch_cursor),
                )),
                ResponsePlan::json(empty_terminal_page()),
            ],
            target_case: "cursor_invalid",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1391:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise",
            ],
            python_expectation: "next_cursor.pin_id must match the last row of the current page exactly; a different valid UUID is rejected before another read",
        },
        NegativeScenario {
            variant: "empty_advancing_page",
            expected_read_pages: 1,
            pin_responses: vec![
                ResponsePlan::json(pins_page(vec![], true, cursor(&empty_more_cursor))),
                ResponsePlan::json(empty_terminal_page()),
            ],
            target_case: "cursor_invalid",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1391:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise",
            ],
            python_expectation: "an empty has_more page cannot satisfy the required last-row cursor and is rejected before another read",
        },
        NegativeScenario {
            variant: "null_cursor_with_has_more",
            expected_read_pages: 1,
            pin_responses: vec![ResponsePlan::json(pins_page(
                vec![pin_item(
                    json!(null_cursor_pin.clone()),
                    "tool.null_cursor",
                    false,
                )],
                true,
                Value::Null,
            ))],
            target_case: "cursor_invalid",
            target_branches: vec![
                "ORIGINAL:v24/host/worker.py:_run_pins:1391:If",
                "ORIGINAL:v24/host/worker.py:_run_pins:1393:Raise",
            ],
            python_expectation: "null is not the exact last-row cursor object; exact equality rejects it as cursor mismatch before another read",
        },
    ];

    for (index, scenario) in negative_scenarios.into_iter().enumerate() {
        let effect = uuid(0x8100 + index as u32);
        let capture = run_model_flow(
            &format!("negative-{}", scenario.variant),
            &effect,
            scenario.pin_responses,
            "failed",
        );
        let scenario_errors =
            check_rejected_capture(&capture, &effect, scenario.expected_read_pages);
        scenario_passed.insert(scenario.variant, scenario_errors.is_empty());
        for error in &scenario_errors {
            errors.push(format!("{}: {error}", scenario.variant));
        }
        negative_rows.push(json!({
            "variant":scenario.variant,
            "target_case":scenario.target_case,
            "target_branches":scenario.target_branches,
            "passed":scenario_errors.is_empty(),
            "errors":scenario_errors,
            "python_expectation":scenario.python_expectation,
            "observed":flow_debug(&capture),
            "effect_boundary":"the strict rejection decision occurs inside the pin consumer before item consumption or another page read; the durable pins_unavailable no-io rows and one original-token settle shown here are later bookkeeping, not part of the rejection window"
        }));
    }

    let duplicate_closed = scenario_passed.get("duplicate_within_page") == Some(&true)
        && scenario_passed.get("duplicate_across_pages") == Some(&true)
        && scenario_passed.get("descending_within_page") == Some(&true);
    let malformed_closed =
        scenario_passed.get("released_malformed_identity_validated_before_filter") == Some(&true)
            && scenario_passed.get("missing_identity_validated_before_filter") == Some(&true);
    let nonadvancing_closed =
        scenario_passed.get("nonadvancing_valid_looking_cursor") == Some(&true);
    let cursor_invalid_closed = scenario_passed.get("malformed_cursor_shape_extra_key")
        == Some(&true)
        && scenario_passed.get("cursor_mismatch_to_last_row") == Some(&true)
        && scenario_passed.get("empty_advancing_page") == Some(&true)
        && scenario_passed.get("null_cursor_with_has_more") == Some(&true);

    let case_rows = json!([
        {
            "case_id":"C2.HISTORY-PINS.fair_entry_shared_spine.fair_duplicate_pin",
            "status":if duplicate_closed && malformed_closed { "behaviorally_proven" } else { "evidence_only_red_or_open" },
            "probes":["duplicate_within_page","duplicate_across_pages","descending_within_page","released_malformed_identity_validated_before_filter","missing_identity_validated_before_filter"]
        },
        {
            "case_id":"C2.HISTORY-PINS.fair_entry_shared_spine.fair_nonadvancing_cursor",
            "status":if nonadvancing_closed { "behaviorally_proven" } else { "evidence_only_red_or_open" },
            "probes":["nonadvancing_valid_looking_cursor"]
        },
        {
            "case_id":"C2.HISTORY-PINS.fair_entry_shared_spine.cursor_invalid",
            "status":if cursor_invalid_closed { "behaviorally_proven" } else { "evidence_only_red_or_open" },
            "probes":["malformed_cursor_shape_extra_key","cursor_mismatch_to_last_row","empty_advancing_page","null_cursor_with_has_more"]
        },
        {
            "case_id":"C2.HISTORY-PINS.single_entry_shared_spine.fair_duplicate_pin",
            "status":"open_exact_single_entry_oracle_requires_amendment",
            "detail":"exact non-fair Python _run_pins does not perform fair duplicate/order validation; always-strict repair cannot honestly close this row without owner amendment"
        },
        {
            "case_id":"C2.HISTORY-PINS.single_entry_shared_spine.fair_nonadvancing_cursor",
            "status":"open_exact_single_entry_oracle_requires_amendment",
            "detail":"exact non-fair Python _run_pins does not perform fair cursor advancement validation; always-strict repair cannot honestly close this row without owner amendment"
        }
    ]);

    emit(
        TEST_PINS_CONTRACT,
        json!({
            "positive_controls":positive_rows,
            "negative_controls":negative_rows,
            "case_rows":case_rows,
            "red_first_expectation":"pre-repair Rust accepts or paginates the invalid shapes; this test emits its observations before asserting so the red artifact is retained",
            "single_entry_scope_note":"Both shared-spine entry labels replay the same Rust owner seam. Exact Python validation is fair-only; therefore single-entry fair_duplicate_pin and fair_nonadvancing_cursor remain open rather than being silently closed by an always-strict merged contract.",
            "defensive_branch_note":"Python lines 1402/1403, 1407/1408, and 1409/1410 remain defensive/unreachable after exact cursor equality and ordering; this packet does not bind them.",
            "noio_boundary_note":"A rejection is a local pins_unavailable outcome in this owner spine. The zero-effect requirement applies to the detection/rejection window; separately delimited later NoIo bookkeeping is effect_prepared/dispatch_finished/settlement_committed with the original token."
        }),
    );
    assert!(
        errors.is_empty(),
        "pin page contract red-first failures: {}",
        errors.join("; ")
    );
}

fn c2_r2_pin_rejection_window_zero_effect_witness() {
    let first = uuid(0x0700);
    let second = uuid(0x0701);
    let effect = uuid(0x8200);
    let capture = run_model_claim_only(
        "zero-effect-nonadvancing-window",
        &effect,
        vec![
            ResponsePlan::json(pins_page(
                vec![pin_item(
                    json!(first.clone()),
                    "tool.nonadvancing_first",
                    false,
                )],
                true,
                cursor(&first),
            )),
            ResponsePlan::json(pins_page(
                vec![pin_item(json!(second), "tool.nonadvancing_second", false)],
                true,
                cursor(&first),
            )),
            ResponsePlan::json(empty_terminal_page()),
        ],
    );
    let mut errors = Vec::new();
    if capture.read_other_params.len() != 2 {
        errors.push(format!(
            "rejection at page two must prevent the third read; saw {} reads",
            capture.read_other_params.len()
        ));
    }
    if operation_count(&capture.operations, Operation::Claim) != 1 {
        errors.push(format!(
            "witness must contain only the pre-detection original claim; saw {} claims",
            operation_count(&capture.operations, Operation::Claim)
        ));
    }
    if operation_count(&capture.operations, Operation::Settle) != 0 {
        errors.push(format!(
            "claim-only rejection window must contain no settle; saw {}",
            operation_count(&capture.operations, Operation::Settle)
        ));
    }
    if capture.journal_row_count != 0 {
        errors.push(format!(
            "claim-only rejection window must contain no journal write; saw {} rows",
            capture.journal_row_count
        ));
    }
    if capture.transport_calls != 0 {
        errors.push(format!(
            "claim-only rejection window must contain no provider call; saw {}",
            capture.transport_calls
        ));
    }
    emit(
        TEST_ZERO_EFFECT,
        json!({
            "witness":"nonadvancing valid-looking cursor rejected at second page before a third read",
            "passed":errors.is_empty(),
            "errors":errors.clone(),
            "observed":{
                "operations":operation_debug(&capture.operations),
                "read_other_after_params":read_other_afters(&capture.read_other_params),
                "read_other_count":capture.read_other_params.len(),
                "journal_row_count":capture.journal_row_count,
                "transport_calls":capture.transport_calls,
                "claim_count":operation_count(&capture.operations, Operation::Claim),
                "settle_count":operation_count(&capture.operations, Operation::Settle)
            },
            "claim_already_happened":true,
            "zero_effect_window":"after detection inside read_run_pins and before prepare/NoIo bookkeeping there is no additional claim, lease/token mutation, journal write, provider call, or settle",
            "later_bookkeeping_delimiter":"this claim-only witness intentionally stops before prepare; separate full-flow controls in the companion test delimit the later pins_unavailable NoIo journal rows and original-token settle"
        }),
    );
    assert!(
        errors.is_empty(),
        "pin rejection zero-effect witness failures: {}",
        errors.join("; ")
    );
}


fn c2_w23_pin_rejection_same_effect_bounded_recovery_witness() {
    let first = uuid(0x0700);
    let second = uuid(0x0701);
    let effect = uuid(0x8300);
    let root = scratch("w23-pin-bounded");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_script(
        &effect,
        vec![
            ResponsePlan::json(pins_page(
                vec![pin_item(json!(first.clone()), "tool.nonadvancing_first", false)],
                true,
                cursor(&first),
            )),
            ResponsePlan::json(pins_page(
                vec![pin_item(json!(second), "tool.nonadvancing_second", false)],
                true,
                cursor(&first),
            )),
            ResponsePlan::json(empty_terminal_page()),
        ],
        "failed",
    );
    let capture = run(async {
        let fake = FakePg::start(script).expect("w23 pin bounded fake pg");
        let pump = connect_owner(&fake, &journal, &transport_root).await;
        let (pump, claimed) = claim_model(pump, &effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w23 pin prepare");
        assert!(prepared.is_no_io(), "strict pin rejection must become pre-start NoIo");
        let idle = pump.run_prepared(prepared).await.expect("w23 pin noio run");
        let before = fake.observation();
        let before_journal_rows = journal_rows(&journal).len();
        let before_ops = operation_sequence(&before);
        let before_claims = operation_count(&before_ops, Operation::Claim);
        let before_settles = operation_count(&before_ops, Operation::Settle);
        let before_read_other = operation_count(&before_ops, Operation::ReadOther);
        let (idle, validation) = idle
            .recover_once(SCOPE)
            .await
            .expect("w23 pin bounded recovery");
        let after = fake.observation();
        let stats = idle.core().stats().clone();
        drop(idle);
        (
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
    let (after, before_journal_rows, before_claims, before_settles, before_read_other, recovery_commands, recovery_applied, stats) = capture;
    let rows = journal_rows(&journal);
    let after_ops = operation_sequence(&after);
    assert_eq!(before_claims, 1);
    assert_eq!(before_settles, 1);
    assert_eq!(before_read_other, 2, "rejection at page two must prevent a third page read");
    assert_eq!(operation_count(&after_ops, Operation::Claim), before_claims);
    assert_eq!(operation_count(&after_ops, Operation::Settle), before_settles);
    assert_eq!(operation_count(&after_ops, Operation::ReadOther), before_read_other);
    assert_eq!(operation_count(&after_ops, Operation::Recover), 1);
    assert_eq!(rows.len(), before_journal_rows);
    assert_eq!(recovery_commands, "1");
    assert_eq!(recovery_applied, "0");
    assert_eq!(child_dir_count(&transport_root), 0, "no provider child may execute");
    assert_eq!(stats.settled.decimal(), "1");
    emit(
        TEST_W23_PIN_BOUNDED,
        json!({
            "effect_id":effect,
            "scenario":"nonadvancing valid-looking cursor strict pin rejection followed by same-effect owner recovery scan",
            "pre_recovery":{"claim_count":before_claims,"settle_count":before_settles,"read_other_count":before_read_other,"journal_row_count":before_journal_rows},
            "post_recovery":{"claim_count":operation_count(&after_ops,Operation::Claim),"settle_count":operation_count(&after_ops,Operation::Settle),"read_other_count":operation_count(&after_ops,Operation::ReadOther),"recover_count":operation_count(&after_ops,Operation::Recover),"journal_row_count":rows.len(),"recovery_commands":recovery_commands,"recovery_applied":recovery_applied},
            "journal_event_count":rows.len(),
            "child_dir_count":child_dir_count(&transport_root),
            "bounded_next_round":"same terminal effect is not reprocessed; one explicit owner recovery round emits only Recover and no duplicate claim/settle/pin-read/provider/child effect",
            "zero_effect_boundary":"the first claim/read is ordinary ingress outside zero-effect; after strict rejection there is no dispatch_started, child/provider/network effect, external mutation, successful settlement, or unbounded reprocessing"
        }),
    );
    cleanup(&root);
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "r2_repairs",
        TEST_PINS_CONTRACT,
        "c2_spine::cases_r2_rejection::c2_r2_pins_page_contract_rejection_and_positive_controls",
        c2_r2_pins_page_contract_rejection_and_positive_controls,
    ),
    crate::evidence::Case::new(
        "r2_repairs",
        TEST_ZERO_EFFECT,
        "c2_spine::cases_r2_rejection::c2_r2_pin_rejection_window_zero_effect_witness",
        c2_r2_pin_rejection_window_zero_effect_witness,
    ),
    crate::evidence::Case::new(
        "r2_repairs",
        TEST_W23_PIN_BOUNDED,
        "c2_spine::cases_r2_rejection::c2_w23_pin_rejection_same_effect_bounded_recovery_witness",
        c2_w23_pin_rejection_same_effect_bounded_recovery_witness,
    ),
];
