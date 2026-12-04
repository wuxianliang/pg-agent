#![allow(dead_code)]

//! W22 TOKEN fair settle-response repair packet.
//!
//! These probes exercise the owner recovery/settlement ingress through FakePg.
//! They prove the Python fair `_fair_settle_response` contract for the two
//! authorized shared-spine rows; they are not C3 fair-scheduler evidence.

use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::{Idle, Pump};
use pg_agent_pump::journal::HostJournal;
use serde_json::{Value, json};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w22-token-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const RUN: &str = "00000000-0000-0000-0000-0000000000aa";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const DIGEST_ZERO: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const RECOVERY_NONCE: u32 = 0x0000_0022;

const TEST_REPLAY: &str = "c2_w22_token_fair_settle_replay_valid_recorded_once";
const TEST_MALFORMED: &str = "c2_w22_token_fair_malformed_response_fail_closed_matrix";

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w22 evidence object");
    object.insert(
        "format".into(),
        json!("v25-m1-c2-w22-token-settle-evidence"),
    );
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("token-repair", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w22 json encode"),
        PythonPolicy::default(),
    )
    .expect("w22 python json")
}

fn canonical_json_bytes(value: &Value) -> Vec<u8> {
    py_json(value)
        .canonical_bytes()
        .expect("w22 canonical json")
}

fn sha256_hex(raw: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    Sha256::digest(raw)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn claim_json(attempt: u64, fence: u64, owner: &str) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":owner})
}

fn effect_id(serial: usize) -> String {
    format!("00000000-0000-0000-0000-00000000{serial:04x}")
}

fn model_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[
            {"role":"system","content":"w22 system seed"},
            {"role":"user","content":"w22 user seed"}
        ]},
        "reserve":{"tokens":10000}
    })
}

fn outcome_success() -> Value {
    json!({
        "v":1,
        "class":"success",
        "claim":claim_json(1,1,OWNER),
        "body":{
            "kind":"model_call",
            "result":{
                "final":{"text":"w22 seeded result"},
                "usage":{"tokens":5,"wall_ms":0}
            }
        }
    })
}

fn effect_response(effect: &str, request: &Value) -> ResponsePlan {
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

fn host_payload(request: &Value, claim: &Value) -> Value {
    json!({
        "kind":"model_call",
        "request":request,
        "claim":claim
    })
}

fn model_prepare_payload(request: &Value, claim: &Value) -> Value {
    json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "seed_messages":[],
        "appended_messages":[]
    })
}

fn append_prepare(
    journal: &mut HostJournal,
    effect: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    journal
        .append(
            "effect_prepared",
            effect,
            digest,
            &py_json(&model_prepare_payload(request, claim)),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w22 seed effect_prepared");
}

fn append_start(
    journal: &mut HostJournal,
    effect: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    let mut payload = host_payload(request, claim);
    payload.as_object_mut().expect("w22 start payload").insert(
        "prepared".into(),
        json!({"model":"deepseek-flash","seeded":true}),
    );
    journal
        .append(
            "dispatch_started",
            effect,
            digest,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w22 seed dispatch_started");
}

fn finish_payload(request: &Value, claim: &Value, outcome: &Value) -> Value {
    json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "http_status":200,
        "raw_response_base64":"",
        "wall_ms":0,
        "mapping":{
            "final":{"text":"w22 seeded result"},
            "usage":{"tokens":5,"wall_ms":0}
        },
        "assistant_message":null,
        "tool_calls":null,
        "reason":null,
        "outcome":outcome
    })
}

fn append_finish(
    journal: &mut HostJournal,
    effect: &str,
    request: &Value,
    claim: &Value,
    outcome: &Value,
) {
    let digest = sha256_hex(&canonical_json_bytes(request));
    journal
        .append(
            "dispatch_finished",
            effect,
            &digest,
            &py_json(&finish_payload(request, claim, outcome)),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w22 seed dispatch_finished");
}

fn seed_finished(path: &Path, effect: &str) {
    let request = model_request();
    let claim = claim_json(1, 1, OWNER);
    let outcome = outcome_success();
    let mut journal = HostJournal::open(path).expect("w22 seed journal open");
    append_prepare(&mut journal, effect, &request, &claim, DIGEST_ZERO);
    append_start(&mut journal, effect, &request, &claim, DIGEST_ZERO);
    append_finish(&mut journal, effect, &request, &claim, &outcome);
    journal.close().expect("w22 seed journal close");
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w22 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w22 journal json"))
        .collect()
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row.get("effect_id").and_then(Value::as_str) == Some(effect))
        .collect()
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

fn settlement_marker_count(rows: &[Value], effect: &str) -> usize {
    rows_for_effect(rows, effect)
        .into_iter()
        .filter(|row| row.get("event_type").and_then(Value::as_str) == Some("settlement_committed"))
        .count()
}

fn settlement_payload(rows: &[Value], effect: &str) -> Option<Value> {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some("settlement_committed"))
        .and_then(|row| row.get("payload").cloned())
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

fn recovery_keys(observation: &crate::fake_pg::Observation) -> Vec<String> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                operation: Operation::Recover,
                params,
                ..
            } => params.get(1).and_then(Option::as_deref).map(str::to_owned),
            _ => None,
        })
        .collect()
}

async fn connect_owner(fake: &FakePg, journal: &Path) -> Pump<Idle> {
    let dsn = fake.dsn("c2w22token");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w22 fake pg connect");
    let journal = HostJournal::open(journal).expect("w22 journal open");
    Pump::try_new_with_recovery_nonce(
        db,
        journal,
        None,
        None,
        PythonPolicy::default(),
        Some(RECOVERY_NONCE),
    )
    .expect("w22 pump connect")
}

#[derive(Clone, Debug)]
struct RoundCapture {
    stop: Option<String>,
    debt: Vec<String>,
    commands: Option<String>,
}

struct ProbeCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    rounds: Vec<RoundCapture>,
    keys: Vec<String>,
    read_count: usize,
    settle_count: usize,
    recover_count: usize,
}

fn round_outcome(
    result: Result<
        (Pump<Idle>, pg_agent_pump::worker::RecoveryValidation),
        pg_agent_pump::dispatch::owner::OwnerStop,
    >,
) -> (Option<Pump<Idle>>, RoundCapture) {
    match result {
        Ok((pump, validation)) => {
            let debt = pump.core().debt_ids().iter().cloned().collect::<Vec<_>>();
            (
                Some(pump),
                RoundCapture {
                    stop: None,
                    debt,
                    commands: Some(validation.commands.decimal().to_owned()),
                },
            )
        }
        Err(stop) => (
            None,
            RoundCapture {
                stop: Some(format!("{:?}", stop.cause)),
                debt: stop.debt_ids.iter().cloned().collect(),
                commands: None,
            },
        ),
    }
}

fn finish_capture(
    root: &Path,
    observation: &crate::fake_pg::Observation,
    rounds: Vec<RoundCapture>,
) -> ProbeCapture {
    let capture = ProbeCapture {
        rows: journal_rows(&journal_path(root)),
        operations: operation_sequence(observation),
        rounds,
        keys: recovery_keys(observation),
        read_count: operation_count(observation, Operation::ReadEffect),
        settle_count: operation_count(observation, Operation::Settle),
        recover_count: operation_count(observation, Operation::Recover),
    };
    cleanup(root);
    capture
}

fn run_single_probe(label: &str, effect: &str, settle_response: ResponsePlan) -> ProbeCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    seed_finished(&journal, effect);
    let request = model_request();
    let mut script = Script::new().with_server_micros(0);
    script.push(Operation::ReadEffect, effect_response(effect, &request));
    script.push(Operation::Settle, settle_response);
    script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    let (observation, rounds) = run(async {
        let fake = FakePg::start(script).expect("w22 fake start");
        let pump = connect_owner(&fake, &journal).await;
        let (_pump, round) = round_outcome(pump.recover_once(SCOPE).await);
        (fake.observation(), vec![round])
    });
    finish_capture(&root, &observation, rounds)
}

fn run_replay_twice_probe(effect: &str, settle_response: ResponsePlan) -> ProbeCapture {
    let root = scratch("replay-valid-twice");
    let journal = journal_path(&root);
    seed_finished(&journal, effect);
    let request = model_request();
    let mut script = Script::new().with_server_micros(0);
    for _ in 0..2 {
        script.push(Operation::ReadEffect, effect_response(effect, &request));
        script.push(Operation::Settle, settle_response.clone());
        script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    }
    let (observation, rounds) = run(async {
        let fake = FakePg::start(script).expect("w22 replay fake start");
        let pump = connect_owner(&fake, &journal).await;
        let (first_pump, first) = round_outcome(pump.recover_once(SCOPE).await);
        let mut rounds = vec![first];
        if let Some(pump) = first_pump {
            let (_pump, second) = round_outcome(pump.recover_once(SCOPE).await);
            rounds.push(second);
        }
        (fake.observation(), rounds)
    });
    finish_capture(&root, &observation, rounds)
}

fn ops_debug(capture: &ProbeCapture) -> Vec<String> {
    capture
        .operations
        .iter()
        .map(|operation| format!("{operation:?}"))
        .collect()
}

fn round_summaries(capture: &ProbeCapture) -> Vec<Value> {
    capture
        .rounds
        .iter()
        .map(|round| {
            json!({
                "stop":round.stop,
                "debt":round.debt,
                "commands":round.commands,
            })
        })
        .collect()
}

fn c2_w22_token_fair_settle_replay_valid_recorded_once() {
    let mut failures = Vec::new();
    let replay_effect = effect_id(0x2201);
    let replay_receipt = json!({
        "v":1,
        "disposition":"replay",
        "effect_id":replay_effect,
        "emitted":[{"ordinal":0,"kind":"model_call","note":"original receipt row"}],
        "revision":7
    });
    let replay = run_replay_twice_probe(
        &replay_effect,
        ResponsePlan::json(replay_receipt.to_string()),
    );
    let replay_events = event_types_for(&replay.rows, &replay_effect);
    let replay_markers = settlement_marker_count(&replay.rows, &replay_effect);
    let replay_payload = settlement_payload(&replay.rows, &replay_effect);
    let expected_ops = vec![
        Operation::ReadEffect,
        Operation::Settle,
        Operation::Recover,
        Operation::Recover,
    ];
    let replay_ok = replay.operations == expected_ops
        && replay.rounds.len() == 2
        && replay
            .rounds
            .iter()
            .all(|round| round.stop.is_none() && round.commands.as_deref() == Some("1"))
        && replay.read_count == 1
        && replay.settle_count == 1
        && replay.recover_count == 2
        && replay_markers == 1
        && replay_events
            .iter()
            .filter(|event| event.as_str() == "settlement_committed")
            .count()
            == 1
        && replay_payload
            .as_ref()
            .and_then(|payload| payload.get("response"))
            .is_some_and(|response| {
                response.get("disposition").and_then(Value::as_str) == Some("replay")
                    && response.get("revision").and_then(Value::as_i64) == Some(7)
                    && response
                        .get("emitted")
                        .and_then(Value::as_array)
                        .is_some_and(|emitted| emitted.len() == 1)
            });
    if !replay_ok {
        failures.push(json!({
            "probe":"valid_same_receipt_replay_recorded_once",
            "operations":ops_debug(&replay),
            "rounds":round_summaries(&replay),
            "settlement_markers":replay_markers,
            "read_count":replay.read_count,
            "settle_count":replay.settle_count,
            "recover_count":replay.recover_count,
        }));
    }

    let mut retryable_rows = Vec::new();
    for (probe, serial, code) in [
        (
            "receipt_conflict_not_settled",
            0x2202usize,
            "receipt_conflict",
        ),
        ("stale_claim_not_settled", 0x2203, "stale_claim"),
    ] {
        let effect = effect_id(serial);
        let capture = run_single_probe(
            probe,
            &effect,
            ResponsePlan::json(json!({"v":1,"error":{"code":code,"detail":{}}}).to_string()),
        );
        let events = event_types_for(&capture.rows, &effect);
        let markers = settlement_marker_count(&capture.rows, &effect);
        let expected = vec![Operation::ReadEffect, Operation::Settle, Operation::Recover];
        let ok = capture.operations == expected
            && capture.rounds.len() == 1
            && capture.rounds[0].stop.is_none()
            && capture.rounds[0].commands.as_deref() == Some("1")
            && markers == 0
            && events.iter().any(|event| event == "dispatch_finished")
            && capture.recover_count == 1;
        retryable_rows.push(json!({
            "probe":probe,
            "error_code":code,
            "operations":ops_debug(&capture),
            "rounds":round_summaries(&capture),
            "settlement_markers":markers,
            "dispatch_finished_pending":markers == 0 && events.iter().any(|event| event == "dispatch_finished"),
        }));
        if !ok {
            failures.push(json!({"probe":probe,"operations":ops_debug(&capture),"rounds":round_summaries(&capture),"settlement_markers":markers}));
        }
    }

    let result = if failures.is_empty() { "pass" } else { "fail" };
    emit(
        TEST_REPLAY,
        json!({
            "result":result,
            "python_oracle":{
                "function":"v24/host/worker.py:_fair_settle_response",
                "lines":"633-643",
                "exact_semantics":"v is exactly int 1; receipt_conflict/stale_claim return not-settled; valid committed/replay success envelopes are accepted; replay has no receipt-content comparison"
            },
            "replay_probe":{
                "response":replay_receipt,
                "operations":ops_debug(&replay),
                "rounds":round_summaries(&replay),
                "settlement_markers":replay_markers,
                "read_count":replay.read_count,
                "settle_count":replay.settle_count,
                "recover_count":replay.recover_count,
                "nonempty_emitted_and_nonzero_revision_accepted":true,
                "second_recovery_replays_no_business_settle":true
            },
            "retryable_error_probes":retryable_rows,
            "failures":failures,
        }),
    );
    assert!(
        failures.is_empty(),
        "W22 fair settle replay/red retryable contract failed: {failures:?}"
    );
}

fn success_response(effect: &str) -> Value {
    json!({
        "v":1,
        "disposition":"committed",
        "effect_id":effect,
        "emitted":[],
        "revision":0
    })
}

fn c2_w22_token_fair_malformed_response_fail_closed_matrix() {
    let correct_effect = effect_id(0x2300);
    let mut wrong_v_two = success_response(correct_effect.as_str());
    wrong_v_two["v"] = json!(2);
    let mut wrong_v_bool = success_response(correct_effect.as_str());
    wrong_v_bool["v"] = json!(true);
    let mut wrong_v_float = success_response(correct_effect.as_str());
    wrong_v_float["v"] = json!(1.0);
    let mut wrong_v_string = success_response(correct_effect.as_str());
    wrong_v_string["v"] = json!("1");
    let mut missing_emitted = success_response(correct_effect.as_str());
    missing_emitted
        .as_object_mut()
        .expect("response object")
        .remove("emitted");
    let mut non_list_emitted = success_response(correct_effect.as_str());
    non_list_emitted["emitted"] = json!({});
    let mut missing_revision = success_response(correct_effect.as_str());
    missing_revision
        .as_object_mut()
        .expect("response object")
        .remove("revision");
    let mut bool_revision = success_response(correct_effect.as_str());
    bool_revision["revision"] = json!(true);
    let mut float_revision = success_response(correct_effect.as_str());
    float_revision["revision"] = json!(0.0);
    let mut string_revision = success_response(correct_effect.as_str());
    string_revision["revision"] = json!("0");
    let mut wrong_effect = success_response(correct_effect.as_str());
    wrong_effect["effect_id"] = json!(effect_id(0x23ff));
    let mut unknown_disposition = success_response(correct_effect.as_str());
    unknown_disposition["disposition"] = json!("deferred");

    let malformed_cases = vec![
        ("wrong_v_integer_two", wrong_v_two, "InvariantViolation"),
        ("wrong_v_bool", wrong_v_bool, "InvariantViolation"),
        ("wrong_v_float", wrong_v_float, "InvariantViolation"),
        ("wrong_v_string", wrong_v_string, "InvariantViolation"),
        ("missing_emitted", missing_emitted, "InvariantViolation"),
        ("non_list_emitted", non_list_emitted, "InvariantViolation"),
        ("missing_revision", missing_revision, "InvariantViolation"),
        ("bool_revision", bool_revision, "InvariantViolation"),
        ("float_revision", float_revision, "InvariantViolation"),
        ("string_revision", string_revision, "InvariantViolation"),
        ("wrong_effect_id", wrong_effect, "InvariantViolation"),
        (
            "unknown_disposition",
            unknown_disposition,
            "InvariantViolation",
        ),
        (
            "error_without_code",
            json!({"v":1,"error":{"detail":{}}}),
            "InvariantViolation",
        ),
        (
            "error_non_object",
            json!({"v":1,"error":true}),
            "InvariantViolation",
        ),
        (
            "other_error_well_formed",
            json!({"v":1,"error":{"code":"spawn_key_conflict","detail":{}}}),
            "DbFailure",
        ),
    ];

    let mut rows = Vec::new();
    let mut failures = Vec::new();
    for (index, (probe, response, expected_cause)) in malformed_cases.into_iter().enumerate() {
        let effect = effect_id(0x2300 + index);
        let mut response = response;
        if let Some(object) = response.as_object_mut()
            && object.contains_key("effect_id")
            && probe != "wrong_effect_id"
        {
            object.insert("effect_id".into(), json!(effect));
        }
        let capture = run_single_probe(probe, &effect, ResponsePlan::json(response.to_string()));
        let events = event_types_for(&capture.rows, &effect);
        let markers = settlement_marker_count(&capture.rows, &effect);
        let expected_ops = vec![Operation::ReadEffect, Operation::Settle];
        let stop_matches =
            capture.rounds.len() == 1 && capture.rounds[0].stop.as_deref() == Some(expected_cause);
        let ok = capture.operations == expected_ops
            && stop_matches
            && capture.settle_count == 1
            && capture.recover_count == 0
            && markers == 0
            && events.iter().any(|event| event == "dispatch_finished");
        rows.push(json!({
            "probe":probe,
            "response":response,
            "expected_cause":expected_cause,
            "operations":ops_debug(&capture),
            "rounds":round_summaries(&capture),
            "settlement_markers":markers,
            "settle_count":capture.settle_count,
            "recover_count":capture.recover_count,
            "dispatch_finished_pending":markers == 0 && events.iter().any(|event| event == "dispatch_finished"),
        }));
        if !ok {
            failures.push(json!({
                "probe":probe,
                "expected_cause":expected_cause,
                "operations":ops_debug(&capture),
                "rounds":round_summaries(&capture),
                "settlement_markers":markers,
                "settle_count":capture.settle_count,
                "recover_count":capture.recover_count,
            }));
        }
    }

    let result = if failures.is_empty() { "pass" } else { "fail" };
    emit(
        TEST_MALFORMED,
        json!({
            "result":result,
            "python_oracle":{
                "function":"v24/host/worker.py:_fair_settle_response plus _fair_envelope",
                "lines":"274-280 and 633-643",
                "exact_semantics":"wrong/non-integer v, malformed error, unknown disposition, wrong effect_id, missing/non-list emitted, or non-integer revision raises before settlement; any well-formed error other than receipt_conflict/stale_claim raises as a database error"
            },
            "negative_rows":rows,
            "required_negative_classes":[
                "wrong v",
                "missing/non-list emitted",
                "bool/float/string revision",
                "wrong effect_id",
                "unknown disposition",
                "error without code"
            ],
            "failures":failures,
        }),
    );
    assert!(
        failures.is_empty(),
        "W22 malformed fair settle response contract failed: {failures:?}"
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "token_repair",
        TEST_REPLAY,
        "c2_spine::cases_token_repair::c2_w22_token_fair_settle_replay_valid_recorded_once",
        c2_w22_token_fair_settle_replay_valid_recorded_once,
    ),
    crate::evidence::Case::new(
        "token_repair",
        TEST_MALFORMED,
        "c2_spine::cases_token_repair::c2_w22_token_fair_malformed_response_fail_closed_matrix",
        c2_w22_token_fair_malformed_response_fail_closed_matrix,
    ),
];
