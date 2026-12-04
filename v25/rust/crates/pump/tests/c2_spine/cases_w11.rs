#![allow(dead_code)]

//! W11 ports + local recovery coverage packet.
//!
//! Single/fair rows are shared-spine logical replays only; no C3 fair
//! scheduler is claimed. Static bypass audit rows are evidence-only because
//! OD-4 has not accepted static-source audit as closure evidence.

use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, Stepped};
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w11-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w11","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w11-ok","reasoning_content":"w11 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_PORTS: &str = "c2_w11_ports_intent_ordering_and_zero_io_rejection";
const TEST_STATIC: &str = "c2_w11_ports_static_bypass_audit_evidence_only";
const TEST_LOCAL: &str = "c2_w11_local_recovery_journal_db_terminal_state_matrix";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w11 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w11-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w11", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w11 json encode"),
        PythonPolicy::default(),
    )
    .expect("w11 python json")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    let canonical = py_json(request)
        .canonical_bytes()
        .expect("w11 canonical request");
    hex(&Sha256::digest(&canonical))
}

fn claim_json(attempt: u64, fence: u64) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":OWNER})
}

fn valid_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"w11 exact intent probe"}]},
        "reserve":{"tokens":10000}
    })
}

fn invalid_request() -> Value {
    json!({"cause":"start","input":{},"reserve":{"tokens":10000}})
}

fn model_response() -> Value {
    serde_json::from_str(MODEL_RESPONSE).expect("w11 model response json")
}

fn read_claimed_model(effect: &str, attempt: u64, fence: u64, request: &Value) -> ResponsePlan {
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
                "request":request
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

fn success_script(effect: &str, attempt: u64, fence: u64, request: &Value) -> Script {
    let row = read_claimed_model(effect, attempt, fence, request);
    Script::new()
        .on(
            Operation::Claim,
            Script::claim_success(OWNER, attempt, fence),
        )
        .on(Operation::ReadEffect, row.clone())
        .on(Operation::ReadEffect, row)
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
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
        secret: Some(Secret::new("c2-w11-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner_with_journal(
    fake: &FakePg,
    journal: HostJournal,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w11");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w11 db connect");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w11 pump new")
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let journal = HostJournal::open(journal).expect("w11 journal open");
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
        .expect("w11 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w11 unexpected claim conflict"),
    }
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w11 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w11 journal json"))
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
                .expect("w11 event type")
                .to_owned()
        })
        .collect()
}

fn payload_for(rows: &[Value], effect: &str, event: &str) -> Value {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row["event_type"].as_str() == Some(event))
        .expect("w11 payload row")["payload"]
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
        .collect()
}

fn non_identity_operations(observation: &crate::fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(operation, _)| operation)
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn operation_count(observation: &crate::fake_pg::Observation, wanted: Operation) -> usize {
    non_identity_operations(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
}

fn params_contain(
    observation: &crate::fake_pg::Observation,
    wanted: Operation,
    needle: &str,
) -> bool {
    extended_events(observation)
        .into_iter()
        .filter(|(operation, _)| *operation == wanted)
        .any(|(_, params)| params.iter().flatten().any(|param| param.contains(needle)))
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

fn c2_w11_ports_intent_ordering_and_zero_io_rejection() {
    let mut rows = Vec::new();
    let effect = "bb110000-0000-0000-0000-000000000001";
    let root = scratch("ports-intent-success");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = valid_request();
    let script = success_script(effect, 1, 1, &request);
    let observation = run(async {
        let fake = FakePg::start(script).expect("w11 ports fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w11 ports prepare");
        let inflight = match pump.begin_prepared(prepared).expect("w11 begin prepared") {
            Stepped::InFlight(inflight) => inflight,
            _ => panic!("w11 success intent must enter in-flight state"),
        };
        let pre_rows = journal_rows(&journal);
        assert_eq!(
            event_types_for(&pre_rows, effect),
            vec!["effect_prepared", "dispatch_started"]
        );
        assert_eq!(
            child_dir_count(&transport_root),
            0,
            "complete intent must exist before any provider process spawn"
        );
        let prepared_payload = payload_for(&pre_rows, effect, "effect_prepared");
        assert_eq!(prepared_payload["kind"], json!("model_call"));
        assert_eq!(prepared_payload["request"], request);
        assert_eq!(prepared_payload["claim"], claim_json(1, 1));
        assert_eq!(
            prepared_payload["seed_messages"],
            request["input"]["messages"].clone()
        );
        assert_eq!(prepared_payload["appended_messages"], json!([]));
        let started_payload = payload_for(&pre_rows, effect, "dispatch_started");
        assert_eq!(started_payload["kind"], json!("model_call"));
        assert_eq!(started_payload["request"], request);
        assert_eq!(started_payload["claim"], claim_json(1, 1));
        let prepared_body =
            serde_json::to_string(&started_payload["prepared"]).expect("w11 prepared body encode");
        assert!(prepared_body.contains("deepseek-flash"));
        assert!(prepared_body.contains("w11 exact intent probe"));
        assert!(prepared_body.contains("256"));
        let (inflight, report) = inflight
            .execute_captured()
            .await
            .expect("w11 execute captured");
        assert!(report.wall_ms().decimal().parse::<i64>().expect("wall int") >= 0);
        assert_eq!(child_dir_count(&transport_root), 1);
        let idle = inflight
            .finish_original(report)
            .await
            .expect("w11 finish original");
        assert_eq!(idle.core().stats().executed.decimal(), "1");
        assert_eq!(idle.core().stats().settled.decimal(), "1");
        drop(idle);
        fake.observation()
    });
    assert_eq!(
        non_identity_operations(&observation),
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert!(params_contain(&observation, Operation::Claim, effect));
    assert!(params_contain(
        &observation,
        Operation::Claim,
        "\"class\":\"claim\""
    ));
    assert!(params_contain(&observation, Operation::Settle, effect));
    assert!(params_contain(
        &observation,
        Operation::Settle,
        "\"attempt\":1"
    ));
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    let final_rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&final_rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(json!({
            "case_id":format!("C2.PORTS.{entry}_entry_shared_spine.intent_full_args"),
            "status":"behaviorally_proven",
            "evidence":{"journal_intent_events":["effect_prepared","dispatch_started"],"complete_args":{"model":true,"messages":true,"reserve":true,"claim":true,"effect_id_in_claim_rpc":true,"claim_in_settle_rpc":true},"shared_spine_entry_replay":entry}
        }));
        rows.push(json!({
            "case_id":format!("C2.PORTS.{entry}_entry_shared_spine.intent_before_result"),
            "status":"behaviorally_proven",
            "evidence":{"pre_execute_child_processes":0,"post_execute_child_processes":1,"intent_before_provider_result":true,"db_intent_logged_before_response_by_fakepg":true,"shared_spine_entry_replay":entry}
        }));
    }

    let rejected = "bb110000-0000-0000-0000-000000000002";
    let root = scratch("ports-intent-rejected");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let bad = invalid_request();
    let script = success_script(rejected, 1, 1, &bad);
    let observation = run(async {
        let fake = FakePg::start(script).expect("w11 rejected fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, rejected).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w11 rejected prepare");
        let (pump, plan) = match pump.begin_prepared(prepared).expect("w11 rejected begin") {
            Stepped::NoIo(owner, plan) => (owner, plan),
            _ => panic!("malformed provider intent must be rejected before dispatch"),
        };
        assert_eq!(child_dir_count(&transport_root), 0);
        let pump = pump.run_prepared(plan).await.expect("w11 rejected finish");
        assert_eq!(pump.core().stats().executed.decimal(), "1");
        assert_eq!(pump.core().stats().settled.decimal(), "1");
        drop(pump);
        fake.observation()
    });
    assert_eq!(child_dir_count(&transport_root), 0);
    assert_eq!(
        event_types_for(&journal_rows(&journal), rejected),
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(operation_count(&observation, Operation::Settle), 1);
    cleanup(&root);
    for entry in ENTRY_MODES {
        rows.push(json!({
            "case_id":format!("C2.PORTS.{entry}_entry_shared_spine.intent_rejected"),
            "status":"behaviorally_proven",
            "evidence":{"provider_processes":0,"dispatch_started_count":0,"local_failure_settled_once":true,"actual_effect_io_zero":true,"shared_spine_entry_replay":entry}
        }));
    }

    emit(TEST_PORTS, json!({"port_rows":rows}));
}

fn static_scan_forbidden(source: &str) -> Value {
    let checks = [
        (
            "direct_tokio_postgres_connect",
            source.contains("tokio_postgres::connect"),
        ),
        (
            "direct_process_command",
            source.contains("std::process::Command") || source.contains("tokio::process::Command"),
        ),
        (
            "direct_http_client",
            source.contains("ureq::") || source.contains("TcpStream::connect"),
        ),
        ("direct_journal_open", source.contains("HostJournal::open")),
    ];
    json!(
        checks
            .iter()
            .map(|(name, hit)| json!({"check":name,"hit":hit}))
            .collect::<Vec<_>>()
    )
}

fn c2_w11_ports_static_bypass_audit_evidence_only() {
    let root = crate::support::repo_root();
    let paths = [
        "v25/rust/crates/pump/src/dispatch/owner.rs",
        "v25/rust/crates/pump/src/plugins.rs",
        "v25/rust/crates/pump/src/plugins/model.rs",
        "v25/rust/crates/pump/src/plugins/tool.rs",
        "v25/rust/crates/pump/src/plugins/resource.rs",
        "v25/rust/crates/pump/src/worker.rs",
    ];
    let mut files = Vec::new();
    for relative in paths {
        let full = root.join(relative);
        let bytes = fs::read(&full).expect("w11 static audit source read");
        let source = String::from_utf8_lossy(&bytes);
        files.push(json!({
            "path":relative,
            "sha256":crate::support::sha256_hex(&bytes),
            "bytes":bytes.len(),
            "scan":static_scan_forbidden(&source)
        }));
    }
    let positive_control = static_scan_forbidden(
        "tokio_postgres::connect std::process::Command ureq::HostJournal::open",
    );
    assert!(
        positive_control
            .as_array()
            .expect("positive array")
            .iter()
            .all(|row| row["hit"] == json!(true))
    );
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        for variant in [
            "bypass_db_detected",
            "bypass_spawn_detected",
            "bypass_http_detected",
            "bypass_journal_detected",
        ] {
            rows.push(json!({
                "case_id":format!("C2.PORTS.{entry}_entry_shared_spine.{variant}"),
                "status":"evidence_only_not_bound",
                "blocker":"owner_od4_pending",
                "reason":"OD-4 has not accepted static-source audit plus positive-control mutation as closure evidence; this scan is retained only as supporting evidence",
                "shared_spine_entry_replay":entry
            }));
        }
    }
    emit(
        TEST_STATIC,
        json!({
            "static_audit_files":files,
            "positive_control_mutation":positive_control,
            "positive_control_detects_all_four_classes":true,
            "unbound_rows":rows,
            "closure_boundary":"not bound; owner_od4_pending"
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

fn seed_journal(path: &Path, effect: &str, request: &Value, claim: &Value, stage: &str) {
    let digest = request_digest(request);
    let result = json!({"text":"w11 seeded result","usage":{"tokens":5,"wall_ms":0}});
    let outcome = outcome_value(claim, &result);
    let mut journal = HostJournal::open(path).expect("w11 seed journal open");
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
        .expect("w11 seed prepare");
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
            .expect("w11 seed started");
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
            .expect("w11 seed finished");
    }
    if stage == "settled" {
        journal
            .append(
                "settlement_committed",
                effect,
                &digest,
                &py_json(&json!({
                    "outcome":outcome,
                    "response":{"v":1,"disposition":"committed","effect":{"effect_id":effect,"status":"succeeded"}}
                })),
                None,
                Some(&py_json(claim)),
            )
            .expect("w11 seed settlement");
    }
    journal.close().expect("w11 seed close");
}

struct RecoveryCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    debt: Vec<String>,
    recovered: String,
    reconciled: String,
    settled: String,
}

fn run_recovery(label: &str, effect: &str, stage: &str, script: Script) -> RecoveryCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let request = valid_request();
    seed_journal(&journal, effect, &request, &claim_json(1, 1), stage);
    let capture = run(async {
        let fake = FakePg::start(script).expect("w11 recovery fake start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w11 recover once");
        assert_eq!(validation.commands.decimal(), "1");
        let stats = pump.core().stats().clone();
        let debt = pump.core().debt_ids().iter().cloned().collect::<Vec<_>>();
        drop(pump);
        (
            journal_rows(&journal),
            non_identity_operations(&fake.observation()),
            debt,
            stats,
        )
    });
    cleanup(&root);
    RecoveryCapture {
        rows: capture.0,
        operations: capture.1,
        debt: capture.2,
        recovered: capture.3.recovered.decimal(),
        reconciled: capture.3.reconciled.decimal(),
        settled: capture.3.settled.decimal(),
    }
}

fn count_ops(ops: &[Operation], wanted: Operation) -> usize {
    ops.iter().filter(|operation| **operation == wanted).count()
}

fn c2_w11_local_recovery_journal_db_terminal_state_matrix() {
    let request = valid_request();
    let outcome = outcome_value(
        &claim_json(1, 1),
        &json!({"text":"w11 seeded result","usage":{"tokens":5,"wall_ms":0}}),
    );
    let mut rows = Vec::new();

    let prepared_terminal = "bb120000-0000-0000-0000-000000000001";
    let capture = run_recovery(
        "local-prepared-terminal",
        prepared_terminal,
        "prepared",
        Script::new()
            .on(
                Operation::ReadEffect,
                terminal_model(prepared_terminal, "succeeded", &request, outcome.clone()),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, prepared_terminal),
        vec!["effect_prepared", "settlement_committed"]
    );
    let settlement = payload_for(&capture.rows, prepared_terminal, "settlement_committed");
    assert_eq!(settlement["conflict"], json!(true));
    assert_eq!(settlement["reason"], json!("database_terminal_no_dispatch"));
    assert_eq!(
        capture.operations,
        vec![Operation::ReadEffect, Operation::Recover]
    );
    assert_eq!(count_ops(&capture.operations, Operation::Settle), 0);
    rows.push(json!({"variant":"prepared_terminal","action":"database_terminal_no_dispatch_conflict","settle_rpc_count":0,"execute_count":0}));

    let prepared_replacement = "bb120000-0000-0000-0000-000000000002";
    let capture = run_recovery(
        "local-prepared-replacement",
        prepared_replacement,
        "prepared",
        Script::new()
            .on(
                Operation::ReadEffect,
                read_claimed_model(prepared_replacement, 2, 2, &request),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, prepared_replacement),
        vec!["effect_prepared"]
    );
    assert_eq!(
        capture.operations,
        vec![Operation::ReadEffect, Operation::Recover]
    );
    assert!(capture.debt.is_empty());
    rows.push(json!({"variant":"prepared_replacement_claim","action":"no_old_token_execute_or_settle","settle_rpc_count":0,"execute_count":0}));

    let started = "bb120000-0000-0000-0000-000000000003";
    let capture = run_recovery(
        "local-started-debt",
        started,
        "started",
        Script::new()
            .on(
                Operation::ReadEffect,
                read_claimed_model(started, 1, 1, &request),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, started),
        vec!["effect_prepared", "dispatch_started"]
    );
    assert_eq!(capture.debt, vec![started.to_owned()]);
    assert_eq!(
        capture.operations,
        vec![Operation::ReadEffect, Operation::Recover]
    );
    assert_eq!(count_ops(&capture.operations, Operation::Settle), 0);
    rows.push(json!({"variant":"started_claimed","action":"exact_unknown_debt_no_send_no_settle","debt":[started],"settle_rpc_count":0,"execute_count":0}));

    let finished = "bb120000-0000-0000-0000-000000000004";
    let capture = run_recovery(
        "local-finished-original",
        finished,
        "finished",
        Script::new()
            .on(
                Operation::ReadEffect,
                read_claimed_model(finished, 1, 1, &request),
            )
            .on(
                Operation::Settle,
                Script::settle_committed(finished, "succeeded"),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, finished),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        capture.operations,
        vec![Operation::ReadEffect, Operation::Settle, Operation::Recover]
    );
    assert_eq!(capture.reconciled, "1");
    assert_eq!(capture.settled, "1");
    let settlement = payload_for(&capture.rows, finished, "settlement_committed");
    assert_eq!(settlement["reconciled"], json!(true));
    rows.push(json!({"variant":"finished_same_original_token","action":"settle_original_once_no_second_execute","settle_rpc_count":1,"execute_count":0,"reconciled":1}));

    let replacement = "bb120000-0000-0000-0000-000000000005";
    let capture = run_recovery(
        "local-finished-replacement",
        replacement,
        "finished",
        Script::new()
            .on(
                Operation::ReadEffect,
                read_claimed_model(replacement, 2, 2, &request),
            )
            .on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, replacement),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        capture.operations,
        vec![Operation::ReadEffect, Operation::Recover]
    );
    let settlement = payload_for(&capture.rows, replacement, "settlement_committed");
    assert_eq!(settlement["conflict"], json!(true));
    assert_eq!(settlement["reason"], json!("claim_token_changed"));
    assert!(settlement.get("stored_claim").is_some());
    rows.push(json!({"variant":"finished_replacement_token","action":"claim_token_changed_conflict_no_old_token_settle","settle_rpc_count":0,"execute_count":0}));

    let settled = "bb120000-0000-0000-0000-000000000006";
    let capture = run_recovery(
        "local-settlement-committed",
        settled,
        "settled",
        Script::new().on(Operation::Recover, Script::recovery_empty(SCOPE)),
    );
    assert_eq!(
        event_types_for(&capture.rows, settled),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(capture.operations, vec![Operation::Recover]);
    assert_eq!(count_ops(&capture.operations, Operation::Settle), 0);
    rows.push(json!({"variant":"settlement_already_committed","action":"no_duplicate_business_successor","settle_rpc_count":0,"execute_count":0}));

    let execute_effect = "bb120000-0000-0000-0000-000000000007";
    let root = scratch("local-prepared-replacement-executes");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    seed_journal(
        &journal,
        execute_effect,
        &request,
        &claim_json(1, 1),
        "prepared",
    );
    let script = success_script(execute_effect, 2, 2, &request);
    let observation = run(async {
        let fake = FakePg::start(script).expect("w11 replacement flow fake");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, execute_effect).await;
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("w11 replacement prepare");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w11 replacement run");
        assert_eq!(idle.core().stats().executed.decimal(), "1");
        assert_eq!(idle.core().stats().settled.decimal(), "1");
        drop(idle);
        fake.observation()
    });
    assert_eq!(child_dir_count(&transport_root), 1);
    let execute_rows = journal_rows(&journal);
    assert_eq!(
        event_types_for(&execute_rows, execute_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        event_types_for(&execute_rows, execute_effect)
            .into_iter()
            .filter(|event| event == "effect_prepared")
            .count(),
        1
    );
    assert!(
        extended_events(&observation)
            .into_iter()
            .any(|(operation, params)| {
                operation == Operation::Settle
                    && params
                        .iter()
                        .flatten()
                        .any(|param| param.contains("\"attempt\":2"))
            })
    );
    cleanup(&root);
    rows.push(json!({"variant":"prepared_replacement_token_selected_by_owner_input","action":"stale_prepared_reused_once_replacement_token_executes_once","provider_execute_count":1,"settle_rpc_count":1,"old_token_settle_count":0,"selection_boundary":"explicit C2 ClaimSelection; scheduler scan equivalence is not claimed"}));

    let mut case_rows = Vec::new();
    for entry in ENTRY_MODES {
        for variant in [
            "prepared",
            "started",
            "finished",
            "settlement_committed",
            "token_replaced_each_window",
        ] {
            case_rows.push(json!({
                "case_id":format!("C2.LOCAL-RECOVERY.{entry}_entry_shared_spine.{variant}"),
                "status":"behaviorally_proven",
                "basis_note":if matches!(variant,"prepared"|"token_replaced_each_window"){"split: C2 owner/journal behavior only; scheduler scan equivalence not claimed"}else{"exact Rust owner/journal behavior"},
                "shared_spine_entry_replay":entry
            }));
        }
        for variant in ["settle_before_commit", "settle_commit_receipt_lost"] {
            case_rows.push(json!({
                "case_id":format!("C2.LOCAL-RECOVERY.{entry}_entry_shared_spine.{variant}"),
                "status":"behaviorally_proven_by_existing_same_run_commit_boundary_tests",
                "shared_spine_entry_replay":entry
            }));
        }
    }

    emit(
        TEST_LOCAL,
        json!({
            "recovery_rows":rows,
            "case_rows":case_rows,
            "sql_boundary_note":"FakePg supplies DB states; this evidence proves Rust owner/journal consumption and reconciliation only, never SQL-side producer classification",
            "od2_note":"expired/live/manual orphan classification remains owner decision OD-2 and is not claimed here"
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w11",
        TEST_PORTS,
        "c2_spine::cases_w11::c2_w11_ports_intent_ordering_and_zero_io_rejection",
        c2_w11_ports_intent_ordering_and_zero_io_rejection,
    ),
    crate::evidence::Case::new(
        "w11",
        TEST_STATIC,
        "c2_spine::cases_w11::c2_w11_ports_static_bypass_audit_evidence_only",
        c2_w11_ports_static_bypass_audit_evidence_only,
    ),
    crate::evidence::Case::new(
        "w11",
        TEST_LOCAL,
        "c2_spine::cases_w11::c2_w11_local_recovery_journal_db_terminal_state_matrix",
        c2_w11_local_recovery_journal_db_terminal_state_matrix,
    ),
];
