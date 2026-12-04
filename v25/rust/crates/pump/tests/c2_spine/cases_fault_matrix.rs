#![allow(dead_code)]

//! Deterministic F0-F9 fault-matrix consumers for the C2 owner spine.
//!
//! This target executes only interleavings reachable through public owner and
//! gate-fake APIs. It uses the scripted Unix-socket PG peer and real
//! HostJournal files; it never opens network sockets, runs a real provider, or
//! exercises SQL semantics. The emitted coverage artifact is behavioral
//! evidence bookkeeping only, not an acceptance claim.

use crate::fake_pg;
use crate::support::run;

use std::collections::BTreeMap;
use std::fs;
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::{ConnectionRole, HostDb, gate as db_gate};
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, OwnerStop, OwnerStopCause, Pump,
};
use pg_agent_pump::journal::{HostJournal, gate as journal_gate};
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

const OWNER: &str = "c2-fault-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const EFFECT_DB0: &str = "10000000-0000-0000-0000-000000000001";
const EFFECT_DB1: &str = "10000000-0000-0000-0000-000000000002";
const EFFECT_DB3: &str = "10000000-0000-0000-0000-000000000003";
const EFFECT_DB8: &str = "10000000-0000-0000-0000-000000000008";
const EFFECT_JW2: &str = "20000000-0000-0000-0000-000000000002";
const EFFECT_JW4: &str = "20000000-0000-0000-0000-000000000004";
const EFFECT_JW7: &str = "20000000-0000-0000-0000-000000000007";
const EFFECT_JW9: &str = "20000000-0000-0000-0000-000000000009";
const EFFECT_JP0: &str = "30000000-0000-0000-0000-000000000000";
const EFFECT_STOP: &str = "40000000-0000-0000-0000-000000000000";
const EFFECT_RECOVERY: &str = "50000000-0000-0000-0000-000000000000";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_fault","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"fault-matrix-ok","reasoning_content":"fault matrix reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

static COVERAGE: Mutex<Option<BTreeMap<String, CoverageEntry>>> = Mutex::new(None);
static MATRIX: OnceLock<Value> = OnceLock::new();

#[derive(Clone, Debug)]
struct CoverageEntry {
    status: String,
    detail: String,
    tests: Vec<String>,
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("fault_matrix", name)
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn cleanup(root: &Path) {
    let _ = fs::remove_dir_all(root);
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("c2_fault_json_encode"),
        PythonPolicy::default(),
    )
    .expect("c2_fault_json_parse")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    let value = py_json(request);
    let canonical = value.canonical_bytes().expect("c2_fault_canonical_request");
    hex(&Sha256::digest(&canonical))
}

fn model_request() -> Value {
    json!({
        "cause": "start",
        "input": {"messages": [{"role": "user", "content": "fault matrix probe"}]},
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
        secret: Some(Secret::new("c2-fault-test-secret")),
        priced_at: At::Naive,
    }
}

fn success_script(effect: &str, request: &Value, settle: ResponsePlan) -> Script {
    Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(effect, OWNER, 1, 1, request),
        )
        .on(Operation::Settle, settle)
}

async fn connect_owner_with_journal(
    fake: &FakePg,
    journal: HostJournal,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2fault");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_fault_db_connect");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("c2_fault_pump_new")
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let journal = HostJournal::open(journal).expect("c2_fault_journal_open");
    connect_owner_with_journal(fake, journal, model).await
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
        .expect("c2_fault_claim");
    let claimed = match outcome {
        ClaimOutcome::Claimed(claimed) => claimed,
        ClaimOutcome::Conflict => panic!("c2_fault_claim_conflict"),
    };
    (pump, claimed)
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
    let mut seeded = HostJournal::open(journal).expect("c2_fault_seed_open");
    seeded
        .append(
            "dispatch_started",
            effect,
            &digest,
            &payload,
            None,
            Some(&claim),
        )
        .expect("c2_fault_seed_started");
    seeded.close().expect("c2_fault_seed_close");
}

fn journal_records(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("c2_fault_journal_read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("c2_fault_journal_json"))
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
                .expect("c2_fault_event_type")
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

fn matrix() -> &'static Value {
    MATRIX.get_or_init(|| {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../../tests/fixtures/c2_spine/fault_matrix.json");
        serde_json::from_slice(&fs::read(path).expect("fault_matrix_read"))
            .expect("fault_matrix_json")
    })
}

fn default_coverage() -> BTreeMap<String, CoverageEntry> {
    let mut entries = BTreeMap::new();
    for cell in matrix()["cells"].as_array().expect("fault_matrix_cells") {
        let id = cell["id"]
            .as_str()
            .expect("fault_matrix_cell_id")
            .to_owned();
        let na = cell["applicability"].as_str() == Some("na");
        entries.insert(
            id,
            CoverageEntry {
                status: if na { "na" } else { "not_constructible" }.to_owned(),
                detail: if na {
                    cell["na_reason"]
                        .as_str()
                        .unwrap_or("matrix NA without reason")
                        .to_owned()
                } else {
                    "meaningful matrix cell not executed by this test target".to_owned()
                },
                tests: Vec::new(),
            },
        );
    }
    for scenario in matrix()["named_scenarios"]
        .as_array()
        .expect("fault_matrix_named_scenarios")
    {
        let id = scenario["id"].as_str().expect("scenario id").to_owned();
        let na = scenario["applicability"].as_str() == Some("na");
        entries.insert(
            id,
            CoverageEntry {
                status: if na { "na" } else { "not_constructible" }.to_owned(),
                detail: if na {
                    scenario["na_reason"]
                        .as_str()
                        .unwrap_or("matrix NA without reason")
                        .to_owned()
                } else {
                    "meaningful named scenario not executed by this test target".to_owned()
                },
                tests: Vec::new(),
            },
        );
    }
    entries
}

fn write_coverage(entries: &BTreeMap<String, CoverageEntry>) {
    let mut counts = BTreeMap::<String, usize>::new();
    for entry in entries.values() {
        *counts.entry(entry.status.clone()).or_insert(0) += 1;
    }
    let cells = entries
        .iter()
        .map(|(id, entry)| {
            json!({
                "id": id,
                "status": entry.status,
                "detail": entry.detail,
                "tests": entry.tests,
            })
        })
        .collect::<Vec<_>>();
    let artifact = json!({
        "format": "pg-agent-c2-fault-matrix-coverage-v1",
        "matrix_format": matrix()["format"].as_str().unwrap_or("unknown"),
        "matrix_cell_count": matrix()["cells"].as_array().map_or(0, Vec::len),
        "acceptance_claim": false,
        "counts": counts,
        "cells": cells,
    });
    crate::evidence::emit_section_evidence(
        "fault_matrix_coverage",
        "c2-fault-matrix-coverage.json",
        artifact,
    );
}

fn record_cell(id: &str, status: &str, detail: impl Into<String>, test_name: &str) {
    let mut guard = COVERAGE
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    let entries = guard.get_or_insert_with(default_coverage);
    let entry = entries
        .entry(id.to_owned())
        .or_insert_with(|| CoverageEntry {
            status: "not_constructible".to_owned(),
            detail: "auxiliary scenario not present in matrix".to_owned(),
            tests: Vec::new(),
        });
    entry.status = status.to_owned();
    entry.detail = detail.into();
    if !entry.tests.iter().any(|name| name == test_name) {
        entry.tests.push(test_name.to_owned());
        entry.tests.sort();
    }
    write_coverage(entries);
}

fn panic_text(payload: &(dyn std::any::Any + Send)) -> String {
    if let Some(text) = payload.downcast_ref::<&str>() {
        (*text).to_owned()
    } else if let Some(text) = payload.downcast_ref::<String>() {
        text.clone()
    } else {
        "non-string panic".to_owned()
    }
}

fn run_cell(id: &str, test_name: &str, detail: &str, body: impl FnOnce()) {
    let result = catch_unwind(AssertUnwindSafe(body));
    match result {
        Ok(()) => record_cell(id, "pass", detail, test_name),
        Err(payload) => {
            let text = panic_text(&*payload);
            record_cell(id, "fail", format!("{detail}; panic: {text}"), test_name);
            resume_unwind(payload);
        }
    }
}

trait ExpectOwnerStop<T> {
    fn expect_owner_stop(self, message: &str) -> OwnerStop;
}

impl<T> ExpectOwnerStop<T> for Result<T, OwnerStop> {
    fn expect_owner_stop(self, message: &str) -> OwnerStop {
        match self {
            Ok(_) => panic!("{message}"),
            Err(stop) => stop,
        }
    }
}

fn expected_ops_for_stage(stage: &str) -> Vec<Operation> {
    match stage {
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
        _ => panic!("unknown stage {stage}"),
    }
}

fn validate_journal_write_stop(
    stop: &OwnerStop,
    effect: &str,
    expect_debt: bool,
    root: &Path,
    journal: &Path,
    transport_root: &Path,
    observation: &fake_pg::Observation,
    expected_events: &[&str],
    stage: &str,
) {
    assert_eq!(
        stop.cause,
        OwnerStopCause::JournalPoisoned,
        "journal write failure must stop as JournalPoisoned"
    );
    let expected_debt = if expect_debt {
        vec![effect.to_owned()]
    } else {
        Vec::new()
    };
    assert_eq!(
        stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
        expected_debt,
        "journal write failure debt ids"
    );
    let events = event_types(&effect_records(&journal_records(journal), effect));
    assert_eq!(
        events,
        expected_events
            .iter()
            .map(|event| (*event).to_owned())
            .collect::<Vec<_>>(),
        "valid journal events before failed append"
    );
    let expected_children = usize::from(matches!(stage, "finish" | "settlement"));
    assert_eq!(child_dir_count(transport_root), expected_children);
    assert_eq!(
        operation_count(observation, Operation::Settle),
        usize::from(stage == "settlement"),
        "settle RPC count"
    );
    assert_eq!(
        non_identity_operations(observation),
        expected_ops_for_stage(stage)
    );
    cleanup(root);
}

fn matrix_na_count() -> usize {
    matrix()["cells"]
        .as_array()
        .expect("fault_matrix_cells")
        .iter()
        .filter(|cell| cell["applicability"].as_str() == Some("na"))
        .count()
        + matrix()["named_scenarios"]
            .as_array()
            .expect("fault_matrix_named")
            .iter()
            .filter(|scenario| scenario["applicability"].as_str() == Some("na"))
            .count()
}

async fn f0_claim_failure(plan: ResponsePlan, expected: OwnerStopCause) {
    let root = scratch("f0claim");
    let journal = journal_path(&root);
    let script = Script::new().on(Operation::Claim, plan);
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, None).await;
    let stop = pump
        .claim_and_reread(ClaimSelection {
            effect_id: EFFECT_DB0.to_owned(),
            kind: EffectKind::Model,
            adapter_timeout_s: Some(30.0),
            resource_kind: None,
        })
        .await
        .expect_owner_stop("F0 claim wire failure must stop the owner");
    let observation = fake.observation();
    assert_eq!(
        stop.cause,
        expected,
        "F0 cause mismatch; operations={:?} wire={:?}",
        non_identity_operations(&observation),
        observation.events
    );
    assert!(stop.debt_ids.is_empty());
    assert_eq!(
        non_identity_operations(&observation),
        vec![Operation::Claim]
    );
    assert!(journal_records(&journal).is_empty());
    cleanup(&root);
}

async fn f1_read_failure(plan: ResponsePlan, expected: OwnerStopCause) {
    let root = scratch("f1read");
    let journal = journal_path(&root);
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, plan);
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, None).await;
    let stop = pump
        .claim_and_reread(ClaimSelection {
            effect_id: EFFECT_DB1.to_owned(),
            kind: EffectKind::Model,
            adapter_timeout_s: Some(30.0),
            resource_kind: None,
        })
        .await
        .expect_owner_stop("F1 original-token reread failure must stop the owner");
    assert_eq!(stop.cause, expected);
    assert!(stop.debt_ids.is_empty());
    let observation = fake.observation();
    assert_eq!(
        non_identity_operations(&observation),
        vec![Operation::Claim, Operation::ReadEffect]
    );
    assert!(journal_records(&journal).is_empty());
    cleanup(&root);
}

async fn f3_idle_abort(expected: OwnerStopCause) {
    let root = scratch("f3idle");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_DB3, OWNER, 1, 1, &request),
        )
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_DB3, OWNER, 1, 1, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(EFFECT_DB3, "succeeded"),
        );
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let dsn = fake.dsn("c2fault");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2_fault_db_connect");
    let control = db_gate::controller(&db, ConnectionRole::Control);
    let journal_obj = HostJournal::open(&journal).expect("c2_fault_journal_open");
    let pump = Pump::try_new(
        db,
        journal_obj,
        Some(model_parts(&transport_root)),
        None,
        PythonPolicy::default(),
    )
    .expect("c2_fault_pump_new");
    let (pump, claimed) = claim_model(pump, EFFECT_DB3).await;
    let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_fault_f3_prepare");
    control.fault(db_gate::Fault::Abort);
    let stop = pump
        .run_prepared(prepared)
        .await
        .expect_owner_stop("F3 pre-dispatch IDLE failure must stop the owner");
    assert_eq!(stop.cause, expected);
    assert!(stop.debt_ids.is_empty());
    let observation = fake.observation();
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
    assert_eq!(
        event_types(&effect_records(&journal_records(&journal), EFFECT_DB3)),
        vec!["effect_prepared".to_owned()]
    );
    cleanup(&root);
}

async fn f8_settle_failure(plan: ResponsePlan, expected: OwnerStopCause) {
    let root = scratch("f8settle");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_script(EFFECT_DB8, &request, plan);
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
    let (pump, claimed) = claim_model(pump, EFFECT_DB8).await;
    let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_fault_f8_prepare");
    let stop = pump
        .run_prepared(prepared)
        .await
        .expect_owner_stop("F8 settle wire failure must stop the owner");
    assert_eq!(stop.cause, expected);
    let observation = fake.observation();
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    assert_eq!(child_dir_count(&transport_root), 1);
    assert_eq!(
        event_types(&effect_records(&journal_records(&journal), EFFECT_DB8)),
        vec![
            "effect_prepared".to_owned(),
            "dispatch_started".to_owned(),
            "dispatch_finished".to_owned()
        ]
    );
    assert_eq!(
        stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
        vec![EFFECT_DB8.to_owned()],
        "post-start settle uncertainty/failure must preserve the unfinished original-token debt"
    );
    cleanup(&root);
}

async fn journal_write_case(
    effect: &str,
    occurrence: usize,
    expected_events: &[&str],
    stage: &str,
    expect_debt: bool,
) {
    let root = scratch(&format!("journal-write-{occurrence}"));
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_script(
        effect,
        &request,
        Script::settle_committed(effect, "succeeded"),
    );
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let probe = journal_gate::Probe::new();
    probe
        .inject("write", occurrence, journal_gate::Action::Fail)
        .expect("c2_fault_journal_inject");
    let journal_obj = journal_gate::open(&journal, probe).expect("c2_fault_gate_journal_open");
    let pump =
        connect_owner_with_journal(&fake, journal_obj, Some(model_parts(&transport_root))).await;
    let (pump, claimed) = claim_model(pump, effect).await;
    let stop = match pump.prepare_effect(claimed) {
        Err(stop) => stop,
        Ok((pump, prepared)) => pump
            .run_prepared(prepared)
            .await
            .expect_owner_stop("journal write failure must stop the owner"),
    };
    let observation = fake.observation();
    validate_journal_write_stop(
        &stop,
        effect,
        expect_debt,
        &root,
        &journal,
        &transport_root,
        &observation,
        expected_events,
        stage,
    );
}
fn fm_f0_db_error_claim_wire_failures_stop_without_work() {
    run_cell(
        "FM-F0-DB-ERROR",
        "fm_f0_db_error_claim_wire_failures_stop_without_work",
        "claim db_error/no_rows stop before journal or external IO",
        || {
            for plan in [
                ResponsePlan::db_error("55P02", "claim lock failure"),
                ResponsePlan::no_rows(),
            ] {
                run(f0_claim_failure(plan, OwnerStopCause::DbFailure));
            }
        },
    );
}
fn fm_f0_protocol_unknown_claim_disconnect_stops_without_work() {
    run_cell(
        "FM-F0-PROTOCOL-UNKNOWN",
        "fm_f0_protocol_unknown_claim_disconnect_stops_without_work",
        "claim disconnect/malformed jsonb stops before journal or external IO",
        || {
            for plan in [
                ResponsePlan::disconnect_before_response(),
                ResponsePlan::malformed_jsonb(),
            ] {
                run(f0_claim_failure(plan, OwnerStopCause::ProtocolUnknown));
            }
        },
    );
}
fn fm_f1_db_error_original_token_reread_failures_stop_without_work() {
    run_cell(
        "FM-F1-DB-ERROR",
        "fm_f1_db_error_original_token_reread_failures_stop_without_work",
        "first original-token reread db_error/no_rows stop before prepare",
        || {
            for plan in [
                ResponsePlan::db_error("55P02", "read lock failure"),
                ResponsePlan::no_rows(),
            ] {
                run(f1_read_failure(plan, OwnerStopCause::DbFailure));
            }
        },
    );
}
fn fm_f1_protocol_unknown_original_token_reread_disconnect_stops_without_work() {
    run_cell(
        "FM-F1-PROTOCOL-UNKNOWN",
        "fm_f1_protocol_unknown_original_token_reread_disconnect_stops_without_work",
        "first original-token reread disconnect/malformed jsonb stops before prepare",
        || {
            for plan in [
                ResponsePlan::disconnect_before_response(),
                ResponsePlan::malformed_jsonb(),
            ] {
                run(f1_read_failure(plan, OwnerStopCause::ProtocolUnknown));
            }
        },
    );
}
fn fm_f3_db_error_pre_dispatch_idle_driver_failure_stops_before_start() {
    run_cell(
        "FM-F3-DB-ERROR",
        "fm_f3_db_error_pre_dispatch_idle_driver_failure_stops_before_start",
        "control driver abort at pre-dispatch IDLE proof prevents dispatch_started and external IO",
        || run(f3_idle_abort(OwnerStopCause::DbFailure)),
    );
}
fn fm_f8_db_error_settle_failure_after_successful_dispatch_preserves_debt() {
    run_cell(
        "FM-F8-DB-ERROR",
        "fm_f8_db_error_settle_failure_after_successful_dispatch_preserves_debt",
        "settle SQL error after dispatch_finished must preserve original-token debt",
        || {
            run(f8_settle_failure(
                ResponsePlan::db_error("55P02", "settle lock failure"),
                OwnerStopCause::DbFailure,
            ));
        },
    );
}
fn fm_f8_protocol_unknown_settle_disconnect_after_successful_dispatch_preserves_debt() {
    run_cell(
        "FM-F8-PROTOCOL-UNKNOWN",
        "fm_f8_protocol_unknown_settle_disconnect_after_successful_dispatch_preserves_debt",
        "settle disconnect before response after dispatch_finished must preserve original-token debt",
        || {
            run(f8_settle_failure(
                ResponsePlan::disconnect_before_response(),
                OwnerStopCause::ProtocolUnknown,
            ));
        },
    );
}
fn fm_f2_journal_write_failure_effect_prepared_stops_before_external_io() {
    run_cell(
        "FM-F2-JOURNAL-WRITE-FAILURE",
        "fm_f2_journal_write_failure_effect_prepared_stops_before_external_io",
        "write failure appending effect_prepared poisons the journal before dispatch",
        || run(journal_write_case(EFFECT_JW2, 1, &[], "prepare", false)),
    );
}
fn fm_f4_journal_write_failure_dispatch_started_conserves_unknown_debt() {
    run_cell(
        "FM-F4-JOURNAL-WRITE-FAILURE",
        "fm_f4_journal_write_failure_dispatch_started_conserves_unknown_debt",
        "write failure appending dispatch_started leaves conservative unknown debt",
        || {
            run(journal_write_case(
                EFFECT_JW4,
                2,
                &["effect_prepared"],
                "start",
                true,
            ))
        },
    );
}
fn fm_f7_journal_write_failure_dispatch_finished_conserves_debt_before_settle() {
    run_cell(
        "FM-F7-JOURNAL-WRITE-FAILURE",
        "fm_f7_journal_write_failure_dispatch_finished_conserves_debt_before_settle",
        "write failure appending dispatch_finished prevents settle and preserves debt",
        || {
            run(journal_write_case(
                EFFECT_JW7,
                3,
                &["effect_prepared", "dispatch_started"],
                "finish",
                true,
            ))
        },
    );
}
fn fm_f9_journal_write_failure_settlement_committed_after_successful_settle() {
    run_cell(
        "FM-F9-JOURNAL-WRITE-FAILURE",
        "fm_f9_journal_write_failure_settlement_committed_after_successful_settle",
        "write failure appending settlement_committed happens only after successful settle and leaves no debt",
        || {
            run(journal_write_case(
                EFFECT_JW9,
                4,
                &["effect_prepared", "dispatch_started", "dispatch_finished"],
                "settlement",
                false,
            ))
        },
    );
}

fn poisoned_journal(journal: &Path) -> HostJournal {
    let probe = journal_gate::Probe::new();
    probe
        .inject("write", 1, journal_gate::Action::Fail)
        .expect("c2_fault_prepoison_inject");
    let mut host = journal_gate::open(journal, probe).expect("c2_fault_prepoison_open");
    let payload = py_json(&json!({"kind":"host_prepare","request":{},"claim":{}}));
    let result = host.append(
        "effect_prepared",
        EFFECT_JP0,
        &"0".repeat(64),
        &payload,
        None,
        None,
    );
    assert!(result.is_err(), "pre-poison append must fail");
    assert!(host.poisoned(), "pre-poison append must poison journal");
    host
}
fn fm_f0_journal_poison_before_claim_admits_no_db_work() {
    run_cell(
        "FM-F0-JOURNAL-POISON",
        "fm_f0_journal_poison_before_claim_admits_no_db_work",
        "initially poisoned journal must stop the owner before claim/reread",
        || {
            let root = scratch("f0-poison");
            let journal = journal_path(&root);
            let host = poisoned_journal(&journal);
            let request = model_request();
            let script = Script::new()
                .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
                .on(
                    Operation::ReadEffect,
                    read_model_effect(EFFECT_JP0, OWNER, 1, 1, &request),
                )
                .on(
                    Operation::ReadEffect,
                    read_model_effect(EFFECT_JP0, OWNER, 1, 1, &request),
                );
            run(async {
                let fake = FakePg::start(script).expect("c2_fault_fake_start");
                let dsn = fake.dsn("c2fault");
                let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
                    .await
                    .expect("c2_fault_db_connect");
                match Pump::try_new(db, host, None, None, PythonPolicy::default()) {
                    Err(stop) => {
                        assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
                        assert!(stop.debt_ids.is_empty());
                    }
                    Ok(pump) => match pump
                        .claim_and_reread(ClaimSelection {
                            effect_id: EFFECT_JP0.to_owned(),
                            kind: EffectKind::Model,
                            adapter_timeout_s: Some(30.0),
                            resource_kind: None,
                        })
                        .await
                    {
                        Err(stop) => {
                            assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
                            assert!(stop.debt_ids.is_empty());
                        }
                        Ok((_pump, _outcome)) => {
                            let observation = fake.observation();
                            panic!(
                                "FM-F0-JOURNAL-POISON mismatch: owner continued with a successful claim outcome and DB operations {:?} despite an initially poisoned journal",
                                non_identity_operations(&observation)
                            );
                        }
                    },
                }
                let observation = fake.observation();
                assert!(
                    non_identity_operations(&observation).is_empty(),
                    "poisoned journal must admit no DB work: {:?}",
                    non_identity_operations(&observation)
                );
            });
            cleanup(&root);
        },
    );
}

async fn stop_before_claim_case() {
    let root = scratch("stop-f0");
    let journal = journal_path(&root);
    let fake = FakePg::start(Script::new()).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, None).await;
    let handle = pump.stop_handle();
    handle.request_stop();
    let stop = pump
        .claim_and_reread(ClaimSelection {
            effect_id: EFFECT_STOP.to_owned(),
            kind: EffectKind::Model,
            adapter_timeout_s: Some(30.0),
            resource_kind: None,
        })
        .await
        .expect_owner_stop("stop before claim must stop owner");
    assert_eq!(stop.cause, OwnerStopCause::StopRequested);
    assert!(stop.debt_ids.is_empty());
    assert!(non_identity_operations(&fake.observation()).is_empty());
    assert!(journal_records(&journal).is_empty());
    cleanup(&root);
}

async fn stop_before_prepare_case() {
    let root = scratch("stop-f2");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_script(
        EFFECT_STOP,
        &request,
        Script::settle_committed(EFFECT_STOP, "succeeded"),
    );
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
    let handle = pump.stop_handle();
    let (pump, claimed) = claim_model(pump, EFFECT_STOP).await;
    handle.request_stop();
    let stop = pump
        .prepare_effect(claimed)
        .expect_owner_stop("stop after reread before prepare must stop owner");
    assert_eq!(stop.cause, OwnerStopCause::StopRequested);
    assert!(stop.debt_ids.is_empty());
    let observation = fake.observation();
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ]
    );
    assert!(journal_records(&journal).is_empty());
    assert_eq!(child_dir_count(&transport_root), 0);
    cleanup(&root);
}

async fn stop_after_prepare_case() {
    let root = scratch("stop-f3");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_script(
        EFFECT_STOP,
        &request,
        Script::settle_committed(EFFECT_STOP, "succeeded"),
    );
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
    let handle = pump.stop_handle();
    let (pump, claimed) = claim_model(pump, EFFECT_STOP).await;
    let (pump, prepared) = pump.prepare_effect(claimed).expect("c2_fault_stop_prepare");
    handle.request_stop();
    let stop = pump
        .run_prepared(prepared)
        .await
        .expect_owner_stop("stop after prepare before dispatch must stop owner");
    assert_eq!(stop.cause, OwnerStopCause::StopRequested);
    assert!(stop.debt_ids.is_empty());
    let observation = fake.observation();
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
    assert_eq!(
        event_types(&effect_records(&journal_records(&journal), EFFECT_STOP)),
        vec!["effect_prepared".to_owned()]
    );
    cleanup(&root);
}
fn fm_f0_stop_request_before_claim_admits_no_work() {
    run_cell(
        "FM-F0-STOP-REQUEST",
        "fm_f0_stop_request_before_claim_admits_no_work",
        "stop before claim admits no DB/journal/external work",
        || run(stop_before_claim_case()),
    );
}
fn fm_f2_stop_request_after_original_token_reread_blocks_prepare() {
    run_cell(
        "FM-F2-STOP-REQUEST",
        "fm_f2_stop_request_after_original_token_reread_blocks_prepare",
        "stop after committed claim/reread blocks effect_prepared and external IO",
        || run(stop_before_prepare_case()),
    );
}
fn fm_f3_stop_request_after_prepare_blocks_dispatch_start() {
    run_cell(
        "FM-F3-STOP-REQUEST",
        "fm_f3_stop_request_after_prepare_blocks_dispatch_start",
        "stop after prepare blocks IDLE/dispatch_started/external IO/settle",
        || run(stop_after_prepare_case()),
    );
}
fn fm_f5_named_admission_blocker_and_recovery_debt_shape_probe() {
    for id in [
        "FM-F5-STOP-NEVER-ADMITTED",
        "FM-F5-STOP-AFTER-EXECUTE-ADMISSION",
    ] {
        record_cell(
            id,
            "not_constructible",
            "public API seals begin/execute/finish inside run_prepared and PendingDispatch construction is not public; no deterministic stop point exists after durable dispatch_started before execute admission without sleeps/races. The auxiliary recovery probe in this test only checks debt shape; it does not execute the cell.",
            "fm_f5_named_admission_blocker_and_recovery_debt_shape_probe",
        );
    }

    let root = scratch("f5-recovery-debt");
    let journal = journal_path(&root);
    let request = model_request();
    seed_model_dispatch_started(&journal, EFFECT_RECOVERY, 7, 11, &request);
    let script = Script::new()
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
        .on(
            Operation::ReadEffect,
            read_model_effect(EFFECT_RECOVERY, OWNER, 7, 11, &request),
        );
    run(async {
        let fake = FakePg::start(script).expect("c2_fault_fake_start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("c2_fault_recovery_reconcile");
        assert_eq!(validation.commands.decimal(), "1");
        let handle = pump.stop_handle();
        handle.request_stop();
        let stop = pump
            .claim_and_reread(ClaimSelection {
                effect_id: "ffffffff-ffff-ffff-ffff-ffffffffffff".to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await
            .expect_owner_stop("stop after recovery must stop before new claim");
        assert_eq!(stop.cause, OwnerStopCause::StopRequested);
        assert_eq!(
            stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
            vec![EFFECT_RECOVERY.to_owned()],
            "recoverable in-flight original-token debt shape"
        );
        assert_eq!(operation_count(&fake.observation(), Operation::Settle), 0);
    });
    cleanup(&root);
}
fn fm_f0_claim_conflict_is_normal_conflict_not_owner_fault() {
    run_cell(
        "AUX-FM-F0-CLAIM-CONFLICT",
        "fm_f0_claim_conflict_is_normal_conflict_not_owner_fault",
        "auxiliary claim-operation edge: claim_conflict is a normal conflict outcome, not a fault-matrix failure cell",
        || {
            let root = scratch("claim-conflict");
            let journal = journal_path(&root);
            let script = Script::new().on(Operation::Claim, Script::claim_conflict());
            run(async {
                let fake = FakePg::start(script).expect("c2_fault_fake_start");
                let pump = connect_owner(&fake, &journal, None).await;
                let (pump, outcome) = pump
                    .claim_and_reread(ClaimSelection {
                        effect_id: EFFECT_DB0.to_owned(),
                        kind: EffectKind::Model,
                        adapter_timeout_s: Some(30.0),
                        resource_kind: None,
                    })
                    .await
                    .expect("claim conflict is not an owner stop");
                match outcome {
                    ClaimOutcome::Conflict => {}
                    ClaimOutcome::Claimed(_) => panic!("claim conflict probe unexpectedly claimed"),
                }
                drop(pump);
                assert_eq!(
                    non_identity_operations(&fake.observation()),
                    vec![Operation::Claim]
                );
                assert!(journal_records(&journal).is_empty());
            });
            cleanup(&root);
        },
    );
}

async fn recover_failure(plan: ResponsePlan, expected: OwnerStopCause) {
    let root = scratch("recover-failure");
    let journal = journal_path(&root);
    let script = Script::new().on(Operation::Recover, plan);
    let fake = FakePg::start(script).expect("c2_fault_fake_start");
    let pump = connect_owner(&fake, &journal, None).await;
    let stop = pump
        .recover_once(SCOPE)
        .await
        .expect_owner_stop("recover wire failure must stop owner");
    assert_eq!(stop.cause, expected);
    assert!(stop.debt_ids.is_empty());
    assert_eq!(
        non_identity_operations(&fake.observation()),
        vec![Operation::Recover]
    );
    assert!(journal_records(&journal).is_empty());
    cleanup(&root);
}
fn fm_f8_recovery_db_wire_failures_stop_before_reconciliation() {
    run_cell(
        "AUX-FM-F8-RECOVERY-DB-ERROR",
        "fm_f8_recovery_db_wire_failures_stop_before_reconciliation",
        "auxiliary recovery edge for post-start debt handling: recover db_error/no_rows stop before reconcile",
        || {
            for plan in [
                ResponsePlan::db_error("55P02", "recover lock failure"),
                ResponsePlan::no_rows(),
            ] {
                run(recover_failure(plan, OwnerStopCause::DbFailure));
            }
        },
    );
}
fn fm_f8_recovery_protocol_unknown_disconnect_stops_before_reconciliation() {
    run_cell(
        "AUX-FM-F8-RECOVERY-PROTOCOL-UNKNOWN",
        "fm_f8_recovery_protocol_unknown_disconnect_stops_before_reconciliation",
        "auxiliary recovery edge for post-start debt handling: recover disconnect/malformed jsonb is protocol-unknown",
        || {
            for plan in [
                ResponsePlan::disconnect_before_response(),
                ResponsePlan::malformed_jsonb(),
            ] {
                run(recover_failure(plan, OwnerStopCause::ProtocolUnknown));
            }
        },
    );
}
fn fault_matrix_na_cells_are_machine_classified_not_behavior_passes() {
    assert_eq!(matrix_na_count(), 25, "fault matrix NA inventory changed");
    for cell in matrix()["cells"].as_array().expect("fault_matrix_cells") {
        if cell["applicability"].as_str() == Some("na") {
            record_cell(
                cell["id"].as_str().expect("cell id"),
                "na",
                cell["na_reason"].as_str().expect("cell na reason"),
                "fault_matrix_na_cells_are_machine_classified_not_behavior_passes",
            );
        }
    }
    for scenario in matrix()["named_scenarios"]
        .as_array()
        .expect("fault_matrix_named")
    {
        if scenario["applicability"].as_str() == Some("na") {
            record_cell(
                scenario["id"].as_str().expect("scenario id"),
                "na",
                scenario["na_reason"].as_str().expect("scenario na reason"),
                "fault_matrix_na_cells_are_machine_classified_not_behavior_passes",
            );
        }
    }
}
fn deterministic_public_api_blockers_are_recorded_not_faked() {
    let test = "deterministic_public_api_blockers_are_recorded_not_faked";
    let blockers = [
        (
            "FM-F3-PROTOCOL-UNKNOWN",
            "the final original-token reread COMMIT is sealed inside claim_and_reread and the pre-dispatch IDLE proof is sealed inside run_prepared; inserting wire/driver uncertainty exactly after that commit but before the IDLE proof would require a product seam or a timing race. Fault::Abort is instead a known local driver failure and is used only for FM-F3-DB-ERROR",
        ),
        (
            "FM-F9-DB-ERROR",
            "settle_and_record composes settle RPC, post-settle IDLE proof, and settlement append with no public hook after a successful COMMIT response but before the post-settle IDLE proof; CommitAction close is settle uncertainty (F8), not post-commit F9",
        ),
        (
            "FM-F9-PROTOCOL-UNKNOWN",
            "same composed settle_and_record boundary as FM-F9-DB-ERROR; current fake PG cannot inject a deterministic driver/protocol fault between commit completion and the IDLE proof without a race",
        ),
        (
            "FM-F1-STOP-REQUEST",
            "claim_and_reread is one composed public operation; there is no ownership-safe public boundary after committed claim but before the first original-token reread",
        ),
        (
            "FM-F4-STOP-REQUEST",
            "run_prepared is composed and PreparedEffect is sealed; no public boundary exists after pre-dispatch IDLE proof but before the dispatch_started append",
        ),
        (
            "FM-F5-STOP-REQUEST",
            "run_prepared is composed and PendingDispatch construction is crate-private; no deterministic boundary exists after durable dispatch_started before execute admission or after admission",
        ),
        (
            "FM-F6-STOP-REQUEST",
            "no public boundary exists while external IO is in flight; observing artifacts and then calling stop would be a race",
        ),
        (
            "FM-F7-STOP-REQUEST",
            "no public boundary exists after external IO completion but before durable dispatch_finished",
        ),
        (
            "FM-F8-STOP-REQUEST",
            "no public boundary exists after durable dispatch_finished but before settle RPC",
        ),
        (
            "FM-F9-STOP-REQUEST",
            "no public boundary exists after settle commit but before settlement_committed append/post-settle proof",
        ),
        (
            "FM-F6-PLUGIN-PANIC",
            "the public gate-fake provider script models child/write/completion behavior but exposes no deterministic Rust execution-task panic injection; public adapter configuration cannot remove model capability after admission",
        ),
    ];
    for (id, detail) in blockers {
        record_cell(id, "not_constructible", detail, test);
    }
    for point in ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9"] {
        record_cell(
            &format!("FM-{point}-JOURNAL-POISON"),
            "not_constructible",
            "journal is owned inside Pump and poison transitions cannot be introduced at these exact internal boundaries without an intervening journal operation or product test seam; F0 is the only exact initially-poisoned boundary public API can construct",
            test,
        );
    }
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f0_db_error_claim_wire_failures_stop_without_work",
        "c2_spine::cases_fault_matrix::fm_f0_db_error_claim_wire_failures_stop_without_work",
        fm_f0_db_error_claim_wire_failures_stop_without_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f0_protocol_unknown_claim_disconnect_stops_without_work",
        "c2_spine::cases_fault_matrix::fm_f0_protocol_unknown_claim_disconnect_stops_without_work",
        fm_f0_protocol_unknown_claim_disconnect_stops_without_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f1_db_error_original_token_reread_failures_stop_without_work",
        "c2_spine::cases_fault_matrix::fm_f1_db_error_original_token_reread_failures_stop_without_work",
        fm_f1_db_error_original_token_reread_failures_stop_without_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f1_protocol_unknown_original_token_reread_disconnect_stops_without_work",
        "c2_spine::cases_fault_matrix::fm_f1_protocol_unknown_original_token_reread_disconnect_stops_without_work",
        fm_f1_protocol_unknown_original_token_reread_disconnect_stops_without_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f3_db_error_pre_dispatch_idle_driver_failure_stops_before_start",
        "c2_spine::cases_fault_matrix::fm_f3_db_error_pre_dispatch_idle_driver_failure_stops_before_start",
        fm_f3_db_error_pre_dispatch_idle_driver_failure_stops_before_start,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f8_db_error_settle_failure_after_successful_dispatch_preserves_debt",
        "c2_spine::cases_fault_matrix::fm_f8_db_error_settle_failure_after_successful_dispatch_preserves_debt",
        fm_f8_db_error_settle_failure_after_successful_dispatch_preserves_debt,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f8_protocol_unknown_settle_disconnect_after_successful_dispatch_preserves_debt",
        "c2_spine::cases_fault_matrix::fm_f8_protocol_unknown_settle_disconnect_after_successful_dispatch_preserves_debt",
        fm_f8_protocol_unknown_settle_disconnect_after_successful_dispatch_preserves_debt,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f2_journal_write_failure_effect_prepared_stops_before_external_io",
        "c2_spine::cases_fault_matrix::fm_f2_journal_write_failure_effect_prepared_stops_before_external_io",
        fm_f2_journal_write_failure_effect_prepared_stops_before_external_io,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f4_journal_write_failure_dispatch_started_conserves_unknown_debt",
        "c2_spine::cases_fault_matrix::fm_f4_journal_write_failure_dispatch_started_conserves_unknown_debt",
        fm_f4_journal_write_failure_dispatch_started_conserves_unknown_debt,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f7_journal_write_failure_dispatch_finished_conserves_debt_before_settle",
        "c2_spine::cases_fault_matrix::fm_f7_journal_write_failure_dispatch_finished_conserves_debt_before_settle",
        fm_f7_journal_write_failure_dispatch_finished_conserves_debt_before_settle,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f9_journal_write_failure_settlement_committed_after_successful_settle",
        "c2_spine::cases_fault_matrix::fm_f9_journal_write_failure_settlement_committed_after_successful_settle",
        fm_f9_journal_write_failure_settlement_committed_after_successful_settle,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f0_journal_poison_before_claim_admits_no_db_work",
        "c2_spine::cases_fault_matrix::fm_f0_journal_poison_before_claim_admits_no_db_work",
        fm_f0_journal_poison_before_claim_admits_no_db_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f0_stop_request_before_claim_admits_no_work",
        "c2_spine::cases_fault_matrix::fm_f0_stop_request_before_claim_admits_no_work",
        fm_f0_stop_request_before_claim_admits_no_work,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f2_stop_request_after_original_token_reread_blocks_prepare",
        "c2_spine::cases_fault_matrix::fm_f2_stop_request_after_original_token_reread_blocks_prepare",
        fm_f2_stop_request_after_original_token_reread_blocks_prepare,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f3_stop_request_after_prepare_blocks_dispatch_start",
        "c2_spine::cases_fault_matrix::fm_f3_stop_request_after_prepare_blocks_dispatch_start",
        fm_f3_stop_request_after_prepare_blocks_dispatch_start,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f5_named_admission_blocker_and_recovery_debt_shape_probe",
        "c2_spine::cases_fault_matrix::fm_f5_named_admission_blocker_and_recovery_debt_shape_probe",
        fm_f5_named_admission_blocker_and_recovery_debt_shape_probe,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f0_claim_conflict_is_normal_conflict_not_owner_fault",
        "c2_spine::cases_fault_matrix::fm_f0_claim_conflict_is_normal_conflict_not_owner_fault",
        fm_f0_claim_conflict_is_normal_conflict_not_owner_fault,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f8_recovery_db_wire_failures_stop_before_reconciliation",
        "c2_spine::cases_fault_matrix::fm_f8_recovery_db_wire_failures_stop_before_reconciliation",
        fm_f8_recovery_db_wire_failures_stop_before_reconciliation,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fm_f8_recovery_protocol_unknown_disconnect_stops_before_reconciliation",
        "c2_spine::cases_fault_matrix::fm_f8_recovery_protocol_unknown_disconnect_stops_before_reconciliation",
        fm_f8_recovery_protocol_unknown_disconnect_stops_before_reconciliation,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "fault_matrix_na_cells_are_machine_classified_not_behavior_passes",
        "c2_spine::cases_fault_matrix::fault_matrix_na_cells_are_machine_classified_not_behavior_passes",
        fault_matrix_na_cells_are_machine_classified_not_behavior_passes,
    ),
    crate::evidence::Case::new(
        "fault_matrix",
        "deterministic_public_api_blockers_are_recorded_not_faked",
        "c2_spine::cases_fault_matrix::deterministic_public_api_blockers_are_recorded_not_faked",
        deterministic_public_api_blockers_are_recorded_not_faked,
    ),
];
