#![allow(dead_code)]

//! W9 no-IO recovery and execute-facts coverage packet.
//!
//! These integration rows use scripted FakePg, real journal files, and the
//! gate-fake child transport. They do not use network, PostgreSQL, or a real
//! provider. Single/fair ledger rows are shared-spine logical replays only.

use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, Stepped};
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectFacts, EffectKind, ExecutionReport, Idle, ModelBackend,
    OwnerStopCause, Pump,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{
    FakeChildBehavior, FakeFaultPlan, FakeScript, FakeTransport, FakeWrite,
};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::{DispatchOutcome, ExactInteger};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w9-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w9","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w9-ok","reasoning_content":"w9 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_EXECUTE: &str = "c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows";
const TEST_SECOND_EXECUTE: &str = "c2_w9_second_execute_consumed_input_behavioral_probe";
const TEST_RECOVERY: &str = "c2_w9_noio_recovery_windows_no_second_execution";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w9 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w9-evidence"));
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
        "case_id":ledger_case(family,"single",variant),
        "paired_case_id":ledger_case(family,"fair",variant),
        "status":"unbound",
        "blocker":blocker
    })
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w9", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w9 json encode"),
        PythonPolicy::default(),
    )
    .expect("w9 python json")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    hex(&Sha256::digest(
        py_json(request)
            .canonical_bytes()
            .expect("w9 canonical request"),
    ))
}

fn claim_json(attempt: u64, fence: u64) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":OWNER})
}

fn model_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"w9 behavior probe"}]},
        "reserve":{"tokens":10000}
    })
}

fn read_claimed_model(effect: &str, request: &Value) -> ResponsePlan {
    read_claimed_model_token(effect, 1, 1, request)
}

fn read_claimed_model_token(
    effect: &str,
    attempt: u64,
    fence: u64,
    request: &Value,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":null,
                "scope_id":SCOPE,
                "kind":"model_call",
                "status":"claimed",
                "attempt_no":attempt,
                "fence":fence,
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

fn terminal_model(effect: &str, status: &str, request: &Value, outcome: Value) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":null,
                "scope_id":SCOPE,
                "kind":"model_call",
                "status":status,
                "outcome":outcome,
                "request":request
            }
        })
        .to_string(),
    )
}

fn success_script(effect: &str, request: &Value, settle_status: &str) -> Script {
    let row = read_claimed_model(effect, request);
    Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, row.clone())
        .on(Operation::ReadEffect, row)
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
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
        secret: Some(Secret::new("c2-w9-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w9");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w9 db connect");
    let journal = HostJournal::open(journal).expect("w9 journal open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w9 pump new")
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
        .expect("w9 claim rpc");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w9 unexpected claim conflict"),
    }
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w9 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w9 journal json"))
        .collect()
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row["effect_id"].as_str() == Some(effect))
        .collect()
}

fn event_types_for(rows: &[Value], effect: &str) -> Vec<String> {
    rows_for_effect(rows, effect)
        .into_iter()
        .map(|row| {
            row["event_type"]
                .as_str()
                .expect("w9 event type")
                .to_owned()
        })
        .collect()
}

fn payload_for(rows: &[Value], effect: &str, event: &str) -> Value {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row["event_type"].as_str() == Some(event))
        .unwrap_or_else(|| panic!("missing {event} for {effect}"))["payload"]
        .clone()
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

fn model_facts_summary(facts: &EffectFacts) -> Value {
    match facts {
        EffectFacts::Model(outcome) => {
            let response = &outcome.transport_facts.response;
            json!({
                "model":true,
                "class":outcome.class.as_str(),
                "reason":outcome.reason.clone(),
                "transport_result":format!("{:?}",outcome.transport_facts.result),
                "uncertainty":format!("{:?}",outcome.transport_facts.uncertainty),
                "status":response.status,
                "raw_len":response.bytes.len(),
                "raw_hex":hex(&response.bytes),
                "complete_body":response.complete_body
            })
        }
        _ => json!({"model":false}),
    }
}

fn wall_ms_summary(wall_ms: &ExactInteger) -> Value {
    assert!(
        wall_ms >= &ExactInteger::from(0),
        "w9 execution wall_ms must be nonnegative"
    );
    json!({
        "observed":true,
        "exact_integer":true,
        "nonnegative":true,
        "raw_value_emitted":false
    })
}

fn execution_report_summary(report: &ExecutionReport) -> Value {
    match &report.outcome {
        DispatchOutcome::Responded { facts, wall_ms } => json!({
            "disposition":"responded",
            "facts":model_facts_summary(facts),
            "wall_ms":wall_ms_summary(wall_ms)
        }),
        DispatchOutcome::KnownNotSent { reason, wall_ms } => json!({
            "disposition":"known_not_sent",
            "reason":reason,
            "wall_ms":wall_ms_summary(wall_ms)
        }),
        DispatchOutcome::SendUncertain {
            reason,
            available_facts,
            wall_ms,
        } => json!({
            "disposition":"send_uncertain",
            "reason":reason,
            "available_facts":available_facts.as_ref().map(model_facts_summary),
            "wall_ms":wall_ms_summary(wall_ms)
        }),
    }
}

struct ExecuteCapture {
    rows: Vec<Value>,
    events: Vec<String>,
    operations: Vec<Operation>,
    child_count: usize,
    observation: crate::fake_pg::Observation,
    report: Value,
}

fn execute_model_flow(
    label: &str,
    effect: &str,
    fake_script: FakeScript,
    settle_status: &str,
    transport_root_is_file: bool,
) -> ExecuteCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    if transport_root_is_file {
        fs::create_dir_all(&root).expect("w9 root create");
        fs::write(&transport_root, b"not a directory").expect("w9 transport file");
    }
    let request = model_request();
    let script = success_script(effect, &request, settle_status);
    let (observation, report) = run(async {
        let fake = FakePg::start(script).expect("w9 execute fake start");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(&transport_root, fake_script)),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w9 execute prepare");
        assert!(
            !prepared.is_no_io(),
            "execute-facts rows must enter dispatch"
        );
        let stepped = pump.begin_prepared(prepared).expect("w9 execute begin");
        let Stepped::InFlight(inflight) = stepped else {
            panic!("w9 execute-facts rows must begin in-flight")
        };
        let (inflight, execution_report) = inflight
            .execute_captured()
            .await
            .expect("w9 execute captured");
        let report = execution_report_summary(&execution_report);
        let pump = inflight
            .finish_original(execution_report)
            .await
            .expect("w9 execute finish");
        drop(pump);
        (fake.observation(), report)
    });
    let rows = journal_rows(&journal);
    let capture = ExecuteCapture {
        events: event_types_for(&rows, effect),
        rows,
        operations: operation_sequence(&observation),
        child_count: child_dir_count(&transport_root),
        observation,
        report,
    };
    cleanup(&root);
    capture
}

fn assert_dispatch_finished(capture: &ExecuteCapture, effect: &str, class: &str) -> Value {
    assert_eq!(
        capture.events,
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
    let finish = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(finish["outcome"]["class"], json!(class));
    assert_eq!(operation_count(&capture.observation, Operation::Settle), 1);
    finish
}

fn c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows() {
    let mut rows = Vec::new();
    let effect = |serial: u64| format!("00000000-0000-0000-0000-00000000{serial:04x}");

    let responded_effect = effect(0x901);
    let responded = execute_model_flow(
        "execute-responded",
        &responded_effect,
        FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
        "succeeded",
        false,
    );
    let finish = assert_dispatch_finished(&responded, &responded_effect, "success");
    assert_eq!(responded.child_count, 1);
    assert_eq!(responded.report["disposition"], json!("responded"));
    assert_eq!(responded.report["facts"]["class"], json!("success"));
    assert_eq!(
        responded.report["facts"]["raw_hex"],
        json!(hex(MODEL_RESPONSE.as_bytes()))
    );
    assert_eq!(responded.report["facts"]["complete_body"], json!(true));
    assert_eq!(finish["assistant_message"]["content"], json!("w9-ok"));
    assert_eq!(
        finish["raw_response_base64"],
        json!(
            "eyJpZCI6InJlc3BfYzJfdzkiLCJtb2RlbCI6ImRlZXBzZWVrLWZsYXNoIiwiY2hvaWNlcyI6W3siZmluaXNoX3JlYXNvbiI6InN0b3AiLCJtZXNzYWdlIjp7InJvbGUiOiJhc3Npc3RhbnQiLCJjb250ZW50Ijoidzktb2siLCJyZWFzb25pbmdfY29udGVudCI6Inc5IHJlYXNvbmluZyJ9fV0sInVzYWdlIjp7InByb21wdF90b2tlbnMiOjMsImNvbXBsZXRpb25fdG9rZW5zIjoyfX0="
        ),
        "complete provider response bytes must be preserved exactly"
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "responded"),
            "behaviorally_proven",
            json!({"disposition":"responded","child_count":1,"facts":"complete provider response preserved","shared_spine_entry_replay":entry}),
        ));
    }

    let rejected_effect = effect(0x902);
    let mut zero_write = FakeScript::complete(200, Vec::new());
    zero_write.behavior = FakeChildBehavior::NoOutput;
    zero_write.write = FakeWrite::Zero;
    zero_write.consumes_stdin = false;
    let rejected = execute_model_flow(
        "execute-provider-rejected",
        &rejected_effect,
        zero_write,
        "failed",
        false,
    );
    let finish = assert_dispatch_finished(&rejected, &rejected_effect, "failure");
    assert_eq!(rejected.child_count, 1);
    assert_eq!(rejected.report["disposition"], json!("known_not_sent"));
    assert_eq!(finish["raw_response_base64"], json!(""));
    assert_eq!(finish["http_status"], Value::Null);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "ProviderRejected"),
            "behaviorally_proven",
            json!({"python_exception":"ProviderRejected","rust_observable":"known-not-sent zero-write transport outcome","disposition":"known-not-sent","response_bytes":0,"child_count":1,"basis_limit":"typed Rust observable; Python exception identity is not claimed","shared_spine_entry_replay":entry}),
        ));
    }

    let uncertain_effect = effect(0x903);
    let mut no_output = FakeScript::complete(200, Vec::new());
    no_output.behavior = FakeChildBehavior::NoOutput;
    let uncertain = execute_model_flow(
        "execute-provider-uncertain",
        &uncertain_effect,
        no_output,
        "unknown",
        false,
    );
    let finish = assert_dispatch_finished(&uncertain, &uncertain_effect, "unknown");
    assert_eq!(uncertain.child_count, 1);
    assert_eq!(uncertain.report["disposition"], json!("send_uncertain"));
    assert_eq!(uncertain.report["available_facts"]["raw_len"], json!(0));
    assert_eq!(finish["raw_response_base64"], json!(""));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "ProviderUncertain"),
            "behaviorally_proven",
            json!({"python_exception":"ProviderUncertain","rust_observable":"send-uncertain transport outcome","disposition":"send-uncertain","response_bytes":0,"child_count":1,"basis_limit":"typed Rust observable; Python exception identity is not claimed","shared_spine_entry_replay":entry}),
        ));
    }

    let os_effect = effect(0x904);
    let os_error = execute_model_flow(
        "execute-os-error",
        &os_effect,
        FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
        "unknown",
        true,
    );
    let finish = assert_dispatch_finished(&os_error, &os_effect, "unknown");
    assert_eq!(os_error.report["disposition"], json!("send_uncertain"));
    assert_eq!(os_error.report["available_facts"]["raw_len"], json!(0));
    assert_eq!(finish["reason"], json!("transport_error"));
    assert_eq!(finish["raw_response_base64"], json!(""));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "OSError"),
            "behaviorally_proven",
            json!({"python_exception":"OSError","rust_observable":"backend io error normalized as send-uncertain","reason":"transport_error","partial_facts_present":false,"basis_limit":"typed Rust io error; Python exception identity is not claimed","shared_spine_entry_replay":entry}),
        ));
    }

    let partial_effect = effect(0x905);
    let mut partial_script = FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    partial_script.stdout_prefix = Some(17);
    partial_script.behavior = FakeChildBehavior::NonzeroExit;
    partial_script.exit_code = 7;
    let partial = execute_model_flow(
        "execute-partial-raw",
        &partial_effect,
        partial_script,
        "unknown",
        false,
    );
    let finish = assert_dispatch_finished(&partial, &partial_effect, "unknown");
    assert_eq!(partial.child_count, 1);
    assert_eq!(partial.report["disposition"], json!("send_uncertain"));
    assert_eq!(partial.report["available_facts"]["raw_len"], json!(17));
    assert_eq!(
        partial.report["available_facts"]["raw_hex"],
        json!(hex(&MODEL_RESPONSE.as_bytes()[..17]))
    );
    assert_eq!(finish["reason"], json!("transport_error"));
    assert_eq!(
        finish["raw_response_base64"],
        json!("eyJpZCI6InJlc3BfYzJfdzk="),
        "exactly the 17-byte partial provider prefix must be retained"
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "partial_raw"),
            "behaviorally_proven",
            json!({"partial_bytes_exact_base64":"eyJpZCI6InJlc3BfYzJfdzk=","partial_len":17,"reason":"transport_error","shared_spine_entry_replay":entry}),
        ));
    }

    let panic_effect = effect(0x906);
    let mut panic_script = FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    panic_script.faults = FakeFaultPlan {
        panic_in_execute: true,
        ..FakeFaultPlan::default()
    };
    let panic_capture = execute_model_flow(
        "execute-panic-od5",
        &panic_effect,
        panic_script,
        "unknown",
        false,
    );
    let finish = assert_dispatch_finished(&panic_capture, &panic_effect, "unknown");
    assert_eq!(panic_capture.child_count, 1);
    assert_eq!(panic_capture.report["disposition"], json!("send_uncertain"));
    assert_eq!(panic_capture.report["reason"], json!("execution_panic"));
    assert_eq!(panic_capture.report["available_facts"], Value::Null);
    assert_eq!(finish["reason"], json!("execution_panic"));
    assert_eq!(finish["http_status"], Value::Null);
    assert_eq!(finish["raw_response_base64"], json!(""));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "panic"),
            "behaviorally_proven",
            json!({"rust_observable":"spawn_blocking JoinError panic classified as execution_panic","disposition":"send_uncertain","reason":"execution_panic","available_facts":null,"child_count":1,"execute_captured_count":1,"settle_count":1,"settlement_marker_count":1,"no_retry":true,"worker_survives":true,"panic_unwind_semantics":"host build uses panic=unwind; under panic=abort these rows would prove nothing about production","owner_signoff":"OD-5 gate-fake seam approved","shared_spine_entry_replay":entry}),
        ));
    }

    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "unclassified_ValueError"),
            "behaviorally_proven",
            json!({"python_source":"v24/host/worker.py:execute_dispatch:133-140 catches every Exception other than ProviderRejected as send-uncertain; ValueError is one member of that unclassified post-send/panic class","rust_witness":"OD-5 panic_in_execute panics after supervised child completion but before outcome facts are returned","disposition":"send_uncertain","reason":"execution_panic","available_facts":null,"child_count":1,"execute_captured_count":1,"settle_count":1,"settlement_marker_count":1,"no_retry":true,"worker_survives":true,"basis_limit":"behavioral equivalence for the unclassified exception class; Python ValueError identity itself is not claimed","shared_spine_entry_replay":entry}),
        ));
    }
    rows.push(unbound_pair(
        "EXECUTE-FACTS",
        "bad_return",
        "Python execute_dispatch returns `responded` even for a dynamically malformed callable return and `_finish_model` later fails while unpacking it; Rust TransportBackend/ExecutionReport are closed typed values with no public malformed-return injection path, so the exact Python ingress is absent",
    ));
    rows.push(unbound_pair(
        "EXECUTE-FACTS",
        "no_call",
        "Python PendingDispatch.call may be None and execute_dispatch then responds with value None; Rust ExecutionInput is a non-optional typed model/tool/resource input, so no runtime no-call ingress exists and compile/type evidence is not closure",
    ));
    rows.push(unbound_pair(
        "ERROR",
        "build_unknown_presend",
        "Python `_prepare_model` catches only AdapterFailure around adapter.build; unclassified dynamic build exceptions escape before effect_prepared/dispatch_started. Typed Rust provider::request::build exposes only controlled KnownPreSendFailure data outcomes and no exact dynamic exception ingress",
    ));
    rows.push(unbound_pair(
        "ERROR",
        "send_ValueError",
        "Python execute_dispatch would classify the exception send-uncertain, but `_finish_model` re-raises result.error and catches only ProviderRejected/ProviderUncertain/OSError, so ValueError escapes before dispatch_finished/settle. Rust panic-normalized unknown finish is a divergence witness, not exact closure, and no exact ValueError ingress exists",
    ));
    rows.push(unbound_pair(
        "ERROR",
        "bad_return",
        "Python dynamically unpacks status/raw/wall_ms in `_finish_model`; malformed callable returns raise TypeError/ValueError before dispatch_finished and are not caught. Typed Rust TransportBackend/ExecutionReport cannot carry those malformed in-process Python objects",
    ));
    rows.push(unbound_pair(
        "ERROR",
        "interpret_ValueError",
        "Real DeepSeek interpret is total for typed status/bytes/wall input and controlled malformed-wire unknowns are not dynamic exceptions; if a Python interpret ValueError occurred it would escape `_finish_model` before dispatch_finished. Rust has no exact dynamic interpret-exception ingress",
    ));

    emit(
        TEST_EXECUTE,
        json!({
            "execute_fact_rows":rows,
            "execution_reports":{
                "responded":responded.report,
                "ProviderRejected":rejected.report,
                "ProviderUncertain":uncertain.report,
                "OSError":os_error.report,
                "partial_raw":partial.report,
                "panic":panic_capture.report
            },
            "port_map":[
                {"python":"v24/host/worker.py:execute_dispatch:130-141","rust":"pg_agent_pump::dispatch::owner::Pump<InFlight>::execute_captured + plugins::model::execute","basis":"exact/behavioral_equivalent per row detail"},
                {"python":"v24/host/worker.py:_finish_model:1173-1217","rust":"pg_agent_pump::dispatch::owner::Pump<InFlight>::finish_original","basis":"exact owner finish/journal/settle facts"}
            ],
            "od5_seam":{"kind":"gate-fake fault plan only","panic":"execute path panic after supervised child completion before facts return","absent_without_gate_fake":"provider::fake module is cfg(feature=gate-fake)"},
            "dynamic_result_boundary":{
                "unclassified_ValueError":"closed only at EXECUTE-FACTS granularity: Python execute_dispatch itself classifies arbitrary callable exceptions as send-uncertain before owner finish semantics are involved",
                "bad_return":"unbound/no-ingress: the malformed object exists only as a Python in-process callable return; Rust typed TransportBackend/ExecutionReport cannot carry it",
                "no_call":"unbound/no-ingress: Python optional callable None has no Rust typed execution-input counterpart"
            },
            "related_branch_boundary":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_inline:729:If","status":"unbound_no_ingress","reason":"Python re-entrant synchronous host-callback guard; Rust typestate execution API has no arbitrary in-process re-entry callback surface"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_inline:730:Raise","status":"unbound_no_ingress","reason":"same re-entrant callback boundary; panic witness executes once and does not witness the guard arm"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_finish_model:1212:If","status":"unbound_no_ingress","reason":"Python crash_after=finished scripted test hook is not a public Rust owner/data ingress"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_finish_model:1213:Raise","status":"unbound_no_ingress","reason":"same scripted crash hook boundary"}
            ],
            "fake_boundary":"gate-fake child process only; no network/provider socket"
        }),
    );
}

fn c2_w9_second_execute_consumed_input_behavioral_probe() {
    let effect = "00000000-0000-0000-0000-0000000009f1";
    let root = scratch("second-execute");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let row = read_claimed_model(effect, &request);
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, row.clone())
        .on(Operation::ReadEffect, row);
    let (observation, child_count, events, cause) = run(async {
        let fake = FakePg::start(script).expect("w9 second execute fake");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(
                &transport_root,
                FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("w9 second execute prepare");
        let stepped = pump
            .begin_prepared(prepared)
            .expect("w9 second execute begin");
        let Stepped::InFlight(inflight) = stepped else {
            panic!("w9 second execute must begin in-flight")
        };
        let (inflight, _report) = inflight
            .execute_captured()
            .await
            .expect("w9 first captured execute");
        let stop = match inflight.execute_captured().await {
            Ok(_) => panic!("w9 second captured execute must fail closed"),
            Err(stop) => stop,
        };
        assert_eq!(stop.cause, OwnerStopCause::InvariantViolation);
        assert!(stop.debt_ids.contains(effect));
        (
            fake.observation(),
            child_dir_count(&transport_root),
            event_types_for(&journal_rows(&journal), effect),
            format!("{:?}", stop.cause),
        )
    });
    assert_eq!(
        child_count, 1,
        "only first execute reaches the provider child"
    );
    assert_eq!(events, vec!["effect_prepared", "dispatch_started"]);
    assert_eq!(
        operation_sequence(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ],
        "second execute must not add DB operations"
    );
    cleanup(&root);

    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("EXECUTE-FACTS", entry, "second_execute_rejected"),
            "behaviorally_proven",
            json!({"basis":"behavioral_equivalent under Oracle residual P-5; not compile/type evidence","first_child_count":1,"second_cause":cause,"second_incremental_db_operations":0,"second_incremental_journal_events":0,"shared_spine_entry_replay":entry}),
        ));
    }
    emit(
        TEST_SECOND_EXECUTE,
        json!({
            "second_execute_rows":rows,
            "python_port":"v24/host/worker.py:_inline:729-735 duplicate/reentrant execute guard has zero child/DB/journal side effects",
            "rust_port":"execute_captured consumes its linear input; second call fails closed before child/DB/journal work"
        }),
    );
}

fn outcome_value(claim: &Value, result: &Value) -> Value {
    json!({
        "v":1,
        "class":"success",
        "claim":claim,
        "body":{"kind":"model_call","result":result}
    })
}

fn result_value() -> Value {
    json!({"text":"w9 seeded result","usage":{"tokens":5,"wall_ms":0}})
}

fn seed_journal(path: &Path, effect: &str, request: &Value, claim: &Value, stage: &str) {
    let digest = request_digest(request);
    let result = result_value();
    let outcome = outcome_value(claim, &result);
    let mut journal = HostJournal::open(path).expect("w9 seed journal open");
    journal
        .append(
            "effect_prepared",
            effect,
            &digest,
            &py_json(&json!({
                "kind":"model_call",
                "request":request,
                "claim":claim,
                "seed_messages":request["input"]["messages"].clone(),
                "appended_messages":[]
            })),
            None,
            Some(&py_json(claim)),
        )
        .expect("w9 seed prepared");
    if matches!(stage, "started" | "finished" | "settled") {
        journal
            .append(
                "dispatch_started",
                effect,
                &digest,
                &py_json(&json!({
                    "kind":"model_call",
                    "request":request,
                    "claim":claim,
                    "prepared":{"model":"deepseek-flash","seeded":true}
                })),
                None,
                Some(&py_json(claim)),
            )
            .expect("w9 seed started");
    }
    if matches!(stage, "finished" | "settled") {
        journal
            .append(
                "dispatch_finished",
                effect,
                &digest,
                &py_json(&json!({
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
                })),
                None,
                Some(&py_json(claim)),
            )
            .expect("w9 seed finished");
    }
    journal.close().expect("w9 seed journal close");
}

fn c2_w9_noio_recovery_windows_no_second_execution() {
    let mut rows = Vec::new();
    let request = model_request();
    let effect = |serial: u64| format!("00000000-0000-0000-0000-00000000{serial:04x}");

    let prepared_effect = effect(0x9a1);
    let root = scratch("recovery-prepared-reentry");
    let journal = journal_path(&root);
    seed_journal(
        &journal,
        &prepared_effect,
        &request,
        &claim_json(1, 1),
        "prepared",
    );
    let transport_root = root.join("transport");
    let script = success_script(&prepared_effect, &request, "succeeded");
    run(async {
        let fake = FakePg::start(script).expect("w9 prepared recovery fake");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(model_parts(
                &transport_root,
                FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec()),
            )),
        )
        .await;
        let (pump, claimed) = claim_model(pump, &prepared_effect).await;
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("w9 prepared recovery prepare");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w9 prepared recovery run");
        drop(idle);
    });
    let prepared_rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&prepared_rows, &prepared_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        child_dir_count(&transport_root),
        1,
        "prepared recovery executes once, not twice"
    );
    cleanup(&root);
    for entry in ENTRY_MODES {
        for variant in ["prepared_reply_lost", "prepared_eof_unexecuted"] {
            rows.push(row_status(
                &ledger_case("NOIO", entry, variant),
                "behaviorally_proven",
                json!({"basis":"behavioral_equivalent durable post-crash state; reply-loss and EOF cause bytes are not retained by Python either","execute_count":1,"effect_prepared_count":1,"dispatch_started_count":1,"journal_state":"hand-seeded through HostJournal","fabricated_model_history":false,"shared_spine_entry_replay":entry}),
            ));
        }
    }

    let finished_effect = effect(0x9a2);
    let root = scratch("recovery-finished-settle");
    let journal = journal_path(&root);
    seed_journal(
        &journal,
        &finished_effect,
        &request,
        &claim_json(1, 1),
        "finished",
    );
    let script = Script::new()
        .on(
            Operation::ReadEffect,
            read_claimed_model(&finished_effect, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(&finished_effect, "succeeded"),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE));
    let observation = run(async {
        let fake = FakePg::start(script).expect("w9 finished recovery fake");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w9 finished recover");
        assert_eq!(validation.commands.decimal(), "1");
        assert_eq!(pump.core().stats().reconciled.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    let finished_rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&finished_rows, &finished_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    assert_eq!(operation_count(&observation, Operation::Claim), 0);
    assert_eq!(
        payload_for(&finished_rows, &finished_effect, "settlement_committed")["reconciled"],
        json!(true)
    );
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("NOIO", entry, "finished_reply_lost"),
            "behaviorally_proven",
            json!({"settle_rpc_count":1,"journal_state":"hand-seeded through HostJournal","fabricated_model_history":false,"shared_spine_entry_replay":entry}),
        ));
    }

    let terminal_effect = effect(0x9a3);
    let root = scratch("recovery-settle-reply-terminal");
    let journal = journal_path(&root);
    let claim = claim_json(1, 1);
    seed_journal(&journal, &terminal_effect, &request, &claim, "finished");
    let outcome = outcome_value(&claim, &result_value());
    let script = Script::new()
        .on(
            Operation::ReadEffect,
            terminal_model(&terminal_effect, "succeeded", &request, outcome),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE));
    let observation = run(async {
        let fake = FakePg::start(script).expect("w9 settle reply recovery fake");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("w9 settle reply recover");
        assert_eq!(validation.commands.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    let terminal_rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&terminal_rows, &terminal_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        0,
        "terminal committed outcome must not be rekeyed or settle twice"
    );
    let settlement = payload_for(&terminal_rows, &terminal_effect, "settlement_committed");
    assert_eq!(settlement["conflict"], json!(false));
    assert_eq!(settlement["reason"], json!("database_terminal"));
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("NOIO", entry, "settle_reply_lost"),
            "behaviorally_proven",
            json!({"settle_rpc_count":0,"terminal_same_outcome":true,"no_rekey":true,"journal_state":"hand-seeded through HostJournal","fabricated_model_history":false,"shared_spine_entry_replay":entry}),
        ));
    }

    let started_effect = effect(0x9a4);
    let root = scratch("recovery-started-execute-wins");
    let journal = journal_path(&root);
    seed_journal(
        &journal,
        &started_effect,
        &request,
        &claim_json(1, 1),
        "started",
    );
    let script = Script::new()
        .on(
            Operation::ReadEffect,
            read_claimed_model(&started_effect, &request),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE));
    let (observation, debt) = run(async {
        let fake = FakePg::start(script).expect("w9 execute wins fake");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("w9 execute wins recover");
        assert_eq!(validation.commands.decimal(), "1");
        let debt = pump.core().debt_ids().iter().cloned().collect::<Vec<_>>();
        drop(pump);
        (fake.observation(), debt)
    });
    assert_eq!(debt, vec![started_effect.to_owned()]);
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    assert_eq!(
        event_types_for(&journal_rows(&journal), &started_effect),
        vec!["effect_prepared", "dispatch_started"]
    );
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("NOIO", entry, "execute_wins"),
            "behaviorally_proven",
            json!({"basis":"Oracle residual P-7 post-race journal-state probe; concurrent Python race itself is not claimed","started_path_debt":true,"settle_count":0,"journal_state":"hand-seeded through HostJournal","shared_spine_entry_replay":entry}),
        ));
    }

    let sigkill_effect = effect(0x9a5);
    let root = scratch("recovery-drop-reopen-no-memory");
    let journal = journal_path(&root);
    seed_journal(
        &journal,
        &sigkill_effect,
        &request,
        &claim_json(1, 1),
        "finished",
    );
    let script = Script::new()
        .on(
            Operation::ReadEffect,
            read_claimed_model(&sigkill_effect, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(&sigkill_effect, "succeeded"),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE));
    let observation = run(async {
        let fake = FakePg::start(script).expect("w9 sigkill fake");
        let pump = connect_owner(&fake, &journal, None).await;
        drop(pump);
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("w9 drop reopen recover");
        assert_eq!(validation.commands.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    assert_eq!(
        event_types_for(&journal_rows(&journal), &sigkill_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("NOIO", entry, "SIGKILL_no_memory_proof"),
            "evidence_only_not_bound",
            json!({"blocker":"drop occurred before the owner acquired meaningful memory, so the probe cannot prove memory independence; it also cannot prove kernel SIGKILL behavior, sudden power loss, or crash-consistency of an interrupted write","settle_count":1,"shared_spine_entry_replay":entry}),
        ));
    }

    emit(
        TEST_RECOVERY,
        json!({
            "noio_recovery_rows":rows,
            "python_port":"v24/host/worker.py recovery follows durable journal order; prepared+started means execute won and must not re-execute",
            "drop_reopen_limit":"SIGKILL_no_memory_proof is evidence-only/not bound: the drop happened before meaningful owner memory existed and is not kernel-kill proof",
            "unbound_prepare_rows":[
                unbound_pair(
                    "NOIO",
                    "preflight",
                    "Python `_prepare_model` uses a distinct model adapter.preflight hook before history/pins/build; Rust folds credential absence into typed build failure and exposes no public preflight-result injection seam"
                )
            ],
            "prepare_model_dynamic_rows":[
                unbound_pair(
                    "PREPARE-MODEL",
                    "build_unclassified_presend",
                    "Python `_prepare_model` catches only AdapterFailure around adapter.build; an unclassified ValueError escapes before effect_prepared/dispatch_started. Rust provider::request::build returns a closed KnownPreSendFailure enum for data errors and exposes no public arbitrary-exception injection seam, so the exact dynamic Python ingress is absent"
                )
            ],
            "prepare_model_branch_boundary":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1118:If","status":"unbound_not_witnessed","reason":"Rust has no distinct adapter.preflight result hook; credential absence is folded into typed build failure and pin/history ordering diverges"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1119:Return","status":"unbound_not_witnessed","reason":"same preflight boundary"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1149:If","status":"unbound_no_ingress","reason":"Python crash_after=prepared scripted test hook is not a public Rust owner/data ingress"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1150:Raise","status":"unbound_no_ingress","reason":"same scripted crash hook boundary"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1164:If","status":"unbound_no_ingress","reason":"Python crash_after=started scripted test hook is not a public Rust owner/data ingress"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_prepare_model:1165:Raise","status":"unbound_no_ingress","reason":"same scripted crash hook boundary"}
            ],
            "hand_seeded_journal_state":true,
            "fabricated_model_history":false
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w9",
        TEST_EXECUTE,
        "c2_spine::cases_w9::c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows",
        c2_w9_execute_facts_outcome_facts_and_unbound_exception_rows,
    ),
    crate::evidence::Case::new(
        "w9",
        TEST_SECOND_EXECUTE,
        "c2_spine::cases_w9::c2_w9_second_execute_consumed_input_behavioral_probe",
        c2_w9_second_execute_consumed_input_behavioral_probe,
    ),
    crate::evidence::Case::new(
        "w9",
        TEST_RECOVERY,
        "c2_spine::cases_w9::c2_w9_noio_recovery_windows_no_second_execution",
        c2_w9_noio_recovery_windows_no_second_execution,
    ),
];
