#![allow(dead_code)]

//! C2 owner-flow behavioral integration tests. These tests use the scripted
//! Unix-socket PG peer and real HostJournal files; they never open network
//! sockets or exercise SQL semantics.

use crate::fake_pg;
use crate::support::run;

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, OwnerStopCause, Pump,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

const OWNER: &str = "c2-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const EFFECT_NOIO: &str = "11111111-1111-1111-1111-111111111111";
const EFFECT_SUCCESS: &str = "22222222-2222-2222-2222-222222222222";
const EFFECT_DUP_SAME: &str = "33333333-3333-3333-3333-333333333333";
const EFFECT_DUP_REPLACEMENT: &str = "44444444-4444-4444-4444-444444444444";
const EFFECT_RECOVERY_SAME: &str = "55555555-5555-5555-5555-555555555555";
const EFFECT_RECOVERY_REPLACEMENT: &str = "66666666-6666-6666-6666-666666666666";
const EFFECT_STOP: &str = "77777777-7777-7777-7777-777777777777";

const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_owner","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"owner-ok","reasoning_content":"owner reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("owner_flow", name)
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("c2_owner_json_encode"),
        PythonPolicy::default(),
    )
    .expect("c2_owner_json_parse")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    let value = py_json(request);
    let canonical = value.canonical_bytes().expect("c2_owner_canonical_request");
    hex(&Sha256::digest(&canonical))
}

fn model_request() -> Value {
    json!({
        "cause": "start",
        "input": {"messages": [{"role": "user", "content": "owner behavior probe"}]},
        "reserve": {"tokens": 10000}
    })
}

fn read_model_effect(
    effect: &str,
    owner: &str,
    attempt: u64,
    fence: u64,
    request: &Value,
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
        secret: Some(Secret::new("c2-owner-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2owner");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_owner_db_connect");
    let journal = HostJournal::open(journal).expect("c2_owner_journal_open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("c2_owner_pump_new")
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
        .expect("c2_owner_claim");
    let claimed = match outcome {
        ClaimOutcome::Claimed(claimed) => claimed,
        ClaimOutcome::Conflict => panic!("c2_owner_claim_conflict"),
    };
    (pump, claimed)
}

fn seed_model_finish(journal: &Path, effect: &str, attempt: u64, fence: u64, request: &Value) {
    let claim = json!({"attempt": attempt, "fence": fence, "owner": OWNER});
    let result = json!({
        "final": {"text": "seeded owner result"},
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
    let payload = py_json(&payload);
    let claim = py_json(&claim);
    let digest = request_digest(request);
    let mut seeded = HostJournal::open(journal).expect("c2_owner_seed_open");
    seeded
        .append(
            "dispatch_finished",
            effect,
            &digest,
            &payload,
            None,
            Some(&claim),
        )
        .expect("c2_owner_seed_finish");
    seeded.close().expect("c2_owner_seed_close");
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
    let payload = py_json(&payload);
    let claim = py_json(&claim);
    let digest = request_digest(request);
    let mut seeded = HostJournal::open(journal).expect("c2_owner_seed_open");
    seeded
        .append(
            "dispatch_started",
            effect,
            &digest,
            &payload,
            None,
            Some(&claim),
        )
        .expect("c2_owner_seed_started");
    seeded.close().expect("c2_owner_seed_close");
}

fn journal_records(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("c2_owner_journal_read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("c2_owner_journal_json"))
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
                .expect("c2_owner_event_type")
                .to_owned()
        })
        .collect()
}

fn json_contains_string(value: &Value, wanted: &str) -> bool {
    match value {
        Value::String(actual) => actual == wanted,
        Value::Array(items) => items.iter().any(|item| json_contains_string(item, wanted)),
        Value::Object(fields) => fields
            .values()
            .any(|item| json_contains_string(item, wanted)),
        _ => false,
    }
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

fn assert_two_session_wire_shape(observation: &fake_pg::Observation) {
    assert_eq!(
        observation.connections.len(),
        2,
        "exactly control+service sessions"
    );
    assert_eq!(observation.max_active, 2);
    assert_ne!(
        observation.connections[0].pid,
        observation.connections[1].pid
    );
    assert!(
        observation
            .events
            .iter()
            .all(|event| !matches!(event, WireEvent::Ready { status: b'E', .. })),
        "successful owner scenarios must not enter failed transaction state: {:?}",
        observation.events
    );

    let mut open = BTreeMap::<usize, bool>::new();
    for event in &observation.events {
        match event {
            WireEvent::Simple { index, sql, .. } if sql == "BEGIN" => {
                open.insert(*index, true);
            }
            WireEvent::Simple { index, sql, .. } if sql == "COMMIT" || sql == "ROLLBACK" => {
                open.insert(*index, false);
            }
            WireEvent::Extended { index, .. } => {
                assert_eq!(
                    open.get(index).copied(),
                    Some(true),
                    "extended RPC outside transaction: {event:?}"
                );
            }
            _ => {}
        }
    }
    assert!(
        open.values().all(|inside| !inside),
        "all scripted RPC transactions must be closed: {open:?}"
    );

    for index in [1, 2] {
        let statuses = observation
            .events
            .iter()
            .filter_map(|event| match event {
                WireEvent::Ready {
                    index: at, status, ..
                } if *at == index => Some(*status),
                _ => None,
            })
            .collect::<Vec<_>>();
        assert_eq!(
            statuses.last(),
            Some(&b'I'),
            "connection {index} final tx status"
        );
    }
}

fn assert_owner_rpc_routing(observation: &fake_pg::Observation) {
    let mut routes = BTreeMap::<Operation, BTreeSet<usize>>::new();
    for (index, operation, _) in extended_events(observation) {
        if operation != Operation::Identity {
            routes.entry(operation).or_default().insert(index);
        }
    }
    for operation in [Operation::Claim, Operation::Settle] {
        if let Some(indices) = routes.get(&operation) {
            assert_eq!(
                indices,
                &BTreeSet::from([2]),
                "{operation:?} must use the service session"
            );
        }
    }
    for operation in [Operation::ReadEffect, Operation::Recover] {
        if let Some(indices) = routes.get(&operation) {
            assert_eq!(
                indices,
                &BTreeSet::from([1]),
                "{operation:?} must use the control session"
            );
        }
    }
}

fn non_identity_operations(observation: &fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(_, operation, _)| operation)
        .filter(|operation| *operation != Operation::Identity)
        .collect()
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

fn cleanup(root: &Path) {
    let _ = fs::remove_dir_all(root);
}
fn no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started() {
    let root = scratch("noio");
    let journal = journal_path(&root);
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_NOIO, OWNER, 1, 1, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_NOIO, OWNER, 1, 1, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_NOIO, "failed"),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_owner_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, claimed) = claim_model(pump, EFFECT_NOIO).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_owner_prepare_noio");
        assert!(
            prepared.is_no_io(),
            "missing model adapter must prepare as NoIo"
        );
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("c2_owner_noio_finish");
        assert_eq!(pump.core().stats().claimed.decimal(), "1");
        assert_eq!(pump.core().stats().executed.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
        fake.observation()
    });

    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Recover), 0);
    let extended = extended_events(&observation);
    let settle = extended
        .iter()
        .find(|(_, operation, _)| *operation == Operation::Settle)
        .expect("c2_owner_noio_settle_event");
    let settle_body: Value =
        serde_json::from_str(settle.2[1].as_deref().expect("c2_owner_noio_settle_body"))
            .expect("c2_owner_noio_settle_json");
    assert_eq!(settle_body["class"], json!("failure"));
    assert_eq!(settle_body["body"]["kind"], json!("model_call"));

    let records = journal_records(&journal);
    assert_eq!(
        event_types(&records),
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert!(
        !records
            .iter()
            .any(|record| record["event_type"] == "dispatch_started")
    );
    assert_eq!(records[0]["seq"].as_u64(), Some(1));
    assert_eq!(records[1]["seq"].as_u64(), Some(2));
    assert_eq!(records[2]["seq"].as_u64(), Some(3));
    assert_eq!(
        records[0]["payload"]["local_failure"]["code"].as_str(),
        Some("adapter_absent")
    );
    assert_eq!(records[1]["payload"]["no_io"].as_bool(), Some(true));
    assert_eq!(
        records[1]["payload"]["outcome"]["class"].as_str(),
        Some("failure")
    );
    assert_eq!(
        records[2]["payload"]["response"]["effect"]["status"].as_str(),
        Some("failed")
    );
    cleanup(&root);
}
fn successful_model_slice_journals_start_finish_and_settlement_in_order() {
    let root = scratch("success");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_SUCCESS, OWNER, 1, 1, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_SUCCESS, OWNER, 1, 1, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_SUCCESS, "succeeded"),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_owner_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, EFFECT_SUCCESS).await;
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("c2_owner_prepare_success");
        assert!(!prepared.is_no_io(), "valid fake model must enter dispatch");
        let pump = pump
            .run_prepared(prepared)
            .await
            .expect("c2_owner_success_finish");
        assert_eq!(pump.core().stats().claimed.decimal(), "1");
        assert_eq!(pump.core().stats().executed.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        assert_eq!(pump.core().stats().reconciled.decimal(), "0");
        drop(pump);
        fake.observation()
    });

    assert_eq!(
        child_dir_count(&transport_root),
        1,
        "gate-fake provider child must run once"
    );
    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    let settle = extended_events(&observation)
        .into_iter()
        .find(|(_, operation, _)| *operation == Operation::Settle)
        .expect("c2_owner_success_settle_event");
    let settle_body: Value = serde_json::from_str(
        settle.2[1]
            .as_deref()
            .expect("c2_owner_success_settle_body"),
    )
    .expect("c2_owner_success_settle_json");
    assert_eq!(settle_body["class"], json!("success"));
    assert!(json_contains_string(
        &settle_body["body"]["result"],
        "owner-ok"
    ));

    let records = journal_records(&journal);
    assert_eq!(
        event_types(&records),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert!(records[0]["payload"]["seed_messages"].is_array());
    assert!(records[1]["payload"]["prepared"].is_object());
    assert_eq!(records[2]["payload"]["http_status"].as_u64(), Some(200));
    assert_eq!(
        records[2]["payload"]["assistant_message"]["content"].as_str(),
        Some("owner-ok")
    );
    assert_eq!(
        records[2]["payload"]["outcome"]["class"].as_str(),
        Some("success")
    );
    assert!(
        !records[2]["payload"]["raw_response_base64"]
            .as_str()
            .unwrap_or_default()
            .is_empty()
    );
    assert_eq!(
        records[3]["payload"]["response"]["effect"]["status"].as_str(),
        Some("succeeded")
    );
    cleanup(&root);
}

async fn run_duplicate_finish_case(
    effect: &str,
    journal: &Path,
    transport_root: &Path,
    replacement: bool,
) -> fake_pg::Observation {
    let request = model_request();
    let first_read = read_model_effect(effect, OWNER, 1, 1, &request);
    let second_read = read_model_effect(effect, OWNER, 1, 1, &request);
    let duplicate_read = if replacement {
        read_model_effect(effect, OWNER, 2, 1, &request)
    } else {
        read_model_effect(effect, OWNER, 1, 1, &request)
    };
    let mut script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, first_read)
        .on(Operation::ReadEffect, second_read)
        .on(Operation::ReadEffect, duplicate_read)
        .on(Operation::Recover, Script::recovery_empty(SCOPE));
    if !replacement {
        script.push(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        );
    }

    let fake = FakePg::start(script).expect("c2_owner_fake_start");
    let pump = connect_owner(&fake, journal, Some(model_parts(transport_root))).await;
    let (pump, claimed) = claim_model(pump, effect).await;
    let (pump, prepared) = pump
        .prepare_effect(claimed)
        .expect("c2_owner_prepare_duplicate");
    assert!(!prepared.is_no_io());
    let pump = pump
        .run_prepared(prepared)
        .await
        .expect("c2_owner_duplicate_finish");
    let (pump, validation) = pump
        .recover_once(SCOPE)
        .await
        .expect("c2_owner_duplicate_recovery");
    assert_eq!(validation.commands.decimal(), "1");
    drop(pump);
    fake.observation()
}
fn duplicate_finish_same_token_replays_one_original_settle_without_second_finish() {
    let root = scratch("duplicate-same");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_DUP_SAME, 1, 1, &request);
    seed_model_finish(&journal, EFFECT_DUP_SAME, 1, 1, &request);

    let observation = run(run_duplicate_finish_case(
        EFFECT_DUP_SAME,
        &journal,
        &transport_root,
        false,
    ));

    assert_eq!(
        child_dir_count(&transport_root),
        0,
        "durable started+finished seed must not re-enter provider transport"
    );
    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle,
            Operation::Recover,
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    assert_eq!(operation_count(&observation, Operation::Recover), 1);
    let settle = extended_events(&observation)
        .into_iter()
        .find(|(_, operation, _)| *operation == Operation::Settle)
        .expect("c2_owner_duplicate_settle");
    let body: Value = serde_json::from_str(
        settle.2[1]
            .as_deref()
            .expect("c2_owner_duplicate_settle_body"),
    )
    .expect("c2_owner_duplicate_settle_json");
    assert_eq!(body["claim"]["attempt"], json!(1));
    assert_eq!(body["claim"]["owner"], json!(OWNER));

    let records = effect_records(&journal_records(&journal), EFFECT_DUP_SAME);
    let types = event_types(&records);
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_finished")
            .count(),
        1,
        "duplicate finish must not append a second dispatch_finished: {types:?}"
    );
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        1,
        "the seeded started record must be the only dispatch_started: {types:?}"
    );
    assert!(types.contains(&"effect_prepared".to_owned()));
    assert!(types.contains(&"settlement_committed".to_owned()));
    let settlement = records
        .iter()
        .find(|record| record["event_type"] == "settlement_committed")
        .expect("c2_owner_duplicate_settlement_record");
    assert_eq!(settlement["payload"]["reconciled"].as_bool(), Some(true));
    assert!(settlement["payload"]["response"].is_object());
    assert!(settlement["payload"]["conflict"].is_null());
    cleanup(&root);
}
fn duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token() {
    let root = scratch("duplicate-replacement");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_DUP_REPLACEMENT, 1, 1, &request);
    seed_model_finish(&journal, EFFECT_DUP_REPLACEMENT, 1, 1, &request);

    let observation = run(run_duplicate_finish_case(
        EFFECT_DUP_REPLACEMENT,
        &journal,
        &transport_root,
        true,
    ));

    assert_eq!(
        child_dir_count(&transport_root),
        0,
        "durable started+finished seed must not re-enter provider transport"
    );
    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Recover,
        ]
    );
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        0,
        "replacement token must cause zero old-token settle RPCs"
    );
    assert_eq!(operation_count(&observation, Operation::Recover), 1);

    let records = effect_records(&journal_records(&journal), EFFECT_DUP_REPLACEMENT);
    let types = event_types(&records);
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_finished")
            .count(),
        1
    );
    assert_eq!(
        types
            .iter()
            .filter(|event| event.as_str() == "dispatch_started")
            .count(),
        1,
        "the seeded started record must be the only dispatch_started: {types:?}"
    );
    let settlements = records
        .iter()
        .filter(|record| record["event_type"] == "settlement_committed")
        .collect::<Vec<_>>();
    assert_eq!(
        settlements.len(),
        1,
        "recovery must not duplicate conflict journaling"
    );
    let settlement = settlements[0];
    assert_eq!(settlement["payload"]["conflict"].as_bool(), Some(true));
    assert_eq!(
        settlement["payload"]["reason"].as_str(),
        Some("claim_token_changed")
    );
    assert!(settlement["payload"]["response"].is_null());
    assert_eq!(
        settlement["payload"]["stored_claim"]["attempt"].as_u64(),
        Some(1)
    );
    assert_eq!(settlement["claim"]["attempt"].as_u64(), Some(1));
    cleanup(&root);
}
fn recovery_replays_same_token_and_records_replacement_conflict_exactly_once() {
    let root = scratch("recovery-reconcile");
    let journal = journal_path(&root);
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_RECOVERY_SAME, 8, 7, &request);
    seed_model_finish(&journal, EFFECT_RECOVERY_SAME, 8, 7, &request);
    seed_model_dispatch_started(&journal, EFFECT_RECOVERY_REPLACEMENT, 8, 7, &request);
    seed_model_finish(&journal, EFFECT_RECOVERY_REPLACEMENT, 8, 7, &request);
    let script = Script::new()
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_RECOVERY_SAME, OWNER, 8, 7, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_RECOVERY_REPLACEMENT, OWNER, 9, 7, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_RECOVERY_SAME, "succeeded"),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_owner_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = match pump.recover_once(SCOPE).await {
            Ok(recovered) => recovered,
            Err(stop) => panic!(
                "c2_owner_recovery_reconcile: {stop:?}; operations={:?}",
                non_identity_operations(&fake.observation())
            ),
        };
        assert_eq!(validation.commands.decimal(), "1");
        assert_eq!(validation.applied.decimal(), "0");
        assert!(!validation.has_more);
        assert_eq!(pump.core().stats().recovery_commands.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        assert_eq!(pump.core().stats().reconciled.decimal(), "1");
        drop(pump);
        fake.observation()
    });

    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::ReadEffect,
            Operation::Settle,
            Operation::ReadEffect,
            Operation::Recover
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    let settle = extended_events(&observation)
        .into_iter()
        .find(|(_, operation, _)| *operation == Operation::Settle)
        .expect("c2_owner_recovery_settle");
    let body: Value = serde_json::from_str(
        settle.2[1]
            .as_deref()
            .expect("c2_owner_recovery_settle_body"),
    )
    .expect("c2_owner_recovery_settle_json");
    assert_eq!(body["claim"]["attempt"], json!(8));
    assert_eq!(body["claim"]["fence"], json!(7));
    assert_ne!(body["claim"]["attempt"], json!(9));

    let records = journal_records(&journal);
    let same = effect_records(&records, EFFECT_RECOVERY_SAME);
    let replacement = effect_records(&records, EFFECT_RECOVERY_REPLACEMENT);
    let same_settlement = same
        .iter()
        .find(|record| record["event_type"] == "settlement_committed")
        .expect("c2_owner_recovery_same_settlement");
    assert_eq!(
        same_settlement["payload"]["reconciled"].as_bool(),
        Some(true)
    );
    assert!(same_settlement["payload"]["response"].is_object());
    let replacement_settlements = replacement
        .iter()
        .filter(|record| record["event_type"] == "settlement_committed")
        .collect::<Vec<_>>();
    assert_eq!(replacement_settlements.len(), 1);
    assert_eq!(
        replacement_settlements[0]["payload"]["conflict"].as_bool(),
        Some(true)
    );
    assert_eq!(
        replacement_settlements[0]["payload"]["reason"].as_str(),
        Some("claim_token_changed")
    );
    assert!(replacement_settlements[0]["payload"]["response"].is_null());
    assert_eq!(
        replacement_settlements[0]["claim"]["attempt"].as_u64(),
        Some(8)
    );
    cleanup(&root);
}
fn f3_stop_before_dispatch_started_requires_empty_debt_and_no_external_io() {
    let root = scratch("stop-before-start");
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_STOP, OWNER, 1, 1, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_STOP, OWNER, 1, 1, &request),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_owner_fake_start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let stop = pump.stop_handle();
        let (pump, claimed) = claim_model(pump, EFFECT_STOP).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_owner_prepare_stop");
        assert!(!prepared.is_no_io());
        stop.request_stop();
        let error = match pump.run_prepared(prepared).await {
            Ok(_) => panic!("c2_owner_stop_before_start_must_fail"),
            Err(error) => error,
        };
        assert_eq!(error.cause, OwnerStopCause::StopRequested);
        assert!(
            error.debt_ids.is_empty(),
            "no started dispatch means no effect debt"
        );
        fake.observation()
    });

    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    assert_eq!(child_dir_count(&transport_root), 0);
    let records = effect_records(&journal_records(&journal), EFFECT_STOP);
    assert_eq!(event_types(&records), vec!["effect_prepared"]);
    cleanup(&root);
}
fn recovery_unfinished_dispatch_records_exact_effect_debt_without_new_external_io() {
    let root = scratch("recovery-debt");
    let journal = journal_path(&root);
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_STOP, 3, 4, &request);
    let script = Script::new()
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_STOP, OWNER, 3, 4, &request),
        );

    let observation = run(async {
        let fake = FakePg::start(script).expect("c2_owner_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let stop = pump.stop_handle();
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("c2_owner_recovery_debt");
        assert_eq!(validation.commands.decimal(), "1");
        stop.request_stop();
        let error = match pump
            .claim_and_reread(ClaimSelection {
                effect_id: EFFECT_SUCCESS.to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await
        {
            Ok(_) => panic!("c2_owner_recovery_stop_must_fail"),
            Err(error) => error,
        };
        assert_eq!(error.cause, OwnerStopCause::StopRequested);
        assert!(
            error.debt_ids.contains(EFFECT_STOP),
            "recovery must carry the exact unfinished effect debt, got {:?}",
            error.debt_ids
        );
        assert_eq!(error.debt_ids.len(), 1);
        fake.observation()
    });

    assert_two_session_wire_shape(&observation);
    assert_owner_rpc_routing(&observation);
    assert_eq!(
        non_identity_operations(&observation),
        vec![Operation::ReadEffect, Operation::Recover]
    );
    assert_eq!(operation_count(&observation, Operation::Claim), 0);
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    let records = effect_records(&journal_records(&journal), EFFECT_STOP);
    assert_eq!(event_types(&records), vec!["dispatch_started"]);
    cleanup(&root);
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "owner_flow",
        "no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started",
        "c2_spine::cases_owner_flow::no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started",
        no_io_adapter_absent_prepares_finishes_and_settles_without_dispatch_started,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "successful_model_slice_journals_start_finish_and_settlement_in_order",
        "c2_spine::cases_owner_flow::successful_model_slice_journals_start_finish_and_settlement_in_order",
        successful_model_slice_journals_start_finish_and_settlement_in_order,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "duplicate_finish_same_token_replays_one_original_settle_without_second_finish",
        "c2_spine::cases_owner_flow::duplicate_finish_same_token_replays_one_original_settle_without_second_finish",
        duplicate_finish_same_token_replays_one_original_settle_without_second_finish,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token",
        "c2_spine::cases_owner_flow::duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token",
        duplicate_finish_replacement_token_records_conflict_and_never_settles_old_token,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "recovery_replays_same_token_and_records_replacement_conflict_exactly_once",
        "c2_spine::cases_owner_flow::recovery_replays_same_token_and_records_replacement_conflict_exactly_once",
        recovery_replays_same_token_and_records_replacement_conflict_exactly_once,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "f3_stop_before_dispatch_started_requires_empty_debt_and_no_external_io",
        "c2_spine::cases_owner_flow::f3_stop_before_dispatch_started_requires_empty_debt_and_no_external_io",
        f3_stop_before_dispatch_started_requires_empty_debt_and_no_external_io,
    ),
    crate::evidence::Case::new(
        "owner_flow",
        "recovery_unfinished_dispatch_records_exact_effect_debt_without_new_external_io",
        "c2_spine::cases_owner_flow::recovery_unfinished_dispatch_records_exact_effect_debt_without_new_external_io",
        recovery_unfinished_dispatch_records_exact_effect_debt_without_new_external_io,
    ),
];
