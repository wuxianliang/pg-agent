#![allow(dead_code)]

//! W8 token + error coverage packet.
//!
//! Single/fair rows are shared-spine logical replays only; no C3 fair
//! scheduler is claimed. Rows whose Python source condition requires dynamic
//! exception injection unavailable in the typed Rust owner are emitted as
//! evidence or explicit blockers but remain unbound in bindings_w8.rs.

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{
    FakeChildBehavior, FakeFaultPlan, FakeScript, FakeTransport, FakeWrite,
};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::ClaimToken;
use pg_agent_pump::worker::{
    DbClaimState, PendingSettlementEvidence, ReconcileDecision, RecoveryValidation,
    reconcile_original,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w8-owner";
const REPLACEMENT_OWNER: &str = "c2-w8-replacement";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const OTHER_SCOPE: &str = "00000000-0000-0000-0000-000000000002";
const RUN: &str = "00000000-0000-0000-0000-0000000000aa";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const DIGEST_ZERO: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const RECOVERY_NONCE: u32 = 0x0000_0048;
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w8","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w8-ok","reasoning_content":"w8 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_TOKEN_TABLE: &str = "c2_w8_token_reconcile_decision_table_exact_named_conditions";
const TEST_TOKEN_RECOVERY: &str = "c2_w8_token_reconcile_owner_flow_and_settle_response_table";
const TEST_ERROR_FLOW: &str = "c2_w8_error_owner_flow_classification_and_stop_table";
const W8B_TOKEN_TEST: &str = "c2_w8b_token_settle_response_waiver_and_divergence_table";
const W8B_MARKER_TEST: &str = "c2_w8b_settlement_marker_duplicate_public_recovery_probe";
const W8B_ERROR_TEST: &str = "c2_w8b_error_dynamic_exception_reachability_table";
const W8B_STABILITY_TEST: &str = "c2_w8b_zz_stability_residual_probes_20_repetitions";
const OD_SIGNOFF_PATH: &str =
    "prompt-exports/v25-m1-c2-g0-s0a-20261129-01/owner_od_residual_decisions_signoff.txt";
const OD_SIGNOFF_SHA256: &str = "2fd88ab06c16ed021ba9b640239d3e8056e05d1f94dd9b59101ac0d74cf29c3a";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w8 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w8-evidence"));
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

fn unbound_row(family: &str, variant: &str, blocker: &str) -> Value {
    json!({
        "case_id":format!("C2.{family}.single_entry_shared_spine.{variant}"),
        "paired_case_id":format!("C2.{family}.fair_entry_shared_spine.{variant}"),
        "status":"unbound",
        "blocker":blocker
    })
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w8", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w8 json encode"),
        PythonPolicy::default(),
    )
    .expect("w8 python json")
}

fn canonical_json_bytes(value: &Value) -> Vec<u8> {
    py_json(value).canonical_bytes().expect("w8 canonical json")
}

fn sha256_hex(raw: &[u8]) -> String {
    Sha256::digest(raw)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn claim_json(attempt: u64, fence: u64, owner: &str) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":owner})
}

fn claim_token(attempt: u64, fence: u64, owner: &str) -> ClaimToken {
    ClaimToken::new(
        (attempt as i64).into(),
        (fence as i64).into(),
        owner.to_owned(),
    )
    .expect("w8 claim token")
}

fn effect_id(serial: usize) -> String {
    format!("00000000-0000-0000-0000-00000000{serial:04x}")
}

fn model_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[
            {"role":"system","content":"w8 system seed"},
            {"role":"user","content":"w8 user seed"}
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
                "final":{"text":"w8 seeded result"},
                "usage":{"tokens":5,"wall_ms":0}
            }
        }
    })
}

fn outcome_different() -> Value {
    let mut outcome = outcome_success();
    outcome["body"]["result"]["final"]["text"] = json!("w8 different result");
    outcome
}

fn effect_response(
    effect: &str,
    scope: &str,
    status: &str,
    attempt: u64,
    fence: u64,
    owner: &str,
    request: &Value,
    outcome: Option<&Value>,
) -> ResponsePlan {
    let mut effect_json = json!({
        "effect_id":effect,
        "run_id":null,
        "scope_id":scope,
        "kind":"model_call",
        "status":status,
        "attempt_no":attempt,
        "fence":fence,
        "claim_owner":owner,
        "lease_until":LEASE_FAR,
        "request":request,
        "replay_policy":"automatic",
        "outcome":null
    });
    if let Some(outcome) = outcome {
        effect_json["outcome"] = outcome.clone();
    }
    ResponsePlan::json(json!({"v":1,"effect":effect_json}).to_string())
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
        .expect("w8 seed effect_prepared");
}

fn append_start(
    journal: &mut HostJournal,
    effect: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    let mut payload = host_payload(request, claim);
    payload.as_object_mut().expect("w8 start payload").insert(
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
        .expect("w8 seed dispatch_started");
}

fn finish_payload(request: &Value, claim: &Value, outcome: Option<&Value>) -> Value {
    let result = json!({
        "final":{"text":"w8 seeded result"},
        "usage":{"tokens":5,"wall_ms":0}
    });
    let mut payload = json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "http_status":200,
        "raw_response_base64":"",
        "wall_ms":0,
        "mapping":result,
        "assistant_message":null,
        "tool_calls":null,
        "reason":null
    });
    if let Some(outcome) = outcome {
        payload["outcome"] = outcome.clone();
    }
    payload
}

fn append_finish(
    journal: &mut HostJournal,
    effect: &str,
    request: &Value,
    claim: &Value,
    outcome: Option<&Value>,
) {
    let digest = sha256_hex(&canonical_json_bytes(request));
    let payload = py_json(&finish_payload(request, claim, outcome));
    if outcome.is_some() {
        journal
            .append(
                "dispatch_finished",
                effect,
                &digest,
                &payload,
                Some(RUN),
                Some(&py_json(claim)),
            )
            .expect("w8 seed dispatch_finished");
    } else {
        // The missing-outcome corruption probe is intentionally outside the
        // valid host payload shape. Use the gate-fake compatibility append to
        // seed the bytes; recovery must then fail closed instead of validating
        // the seed as a legitimate finish.
        pg_agent_pump::journal::gate::append_compatible(
            journal,
            "dispatch_finished",
            effect,
            &digest,
            &payload,
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w8 seed malformed dispatch_finished");
    }
}

fn append_settlement(journal: &mut HostJournal, effect: &str, request: &Value, claim: &Value) {
    let digest = sha256_hex(&canonical_json_bytes(request));
    pg_agent_pump::journal::gate::append_compatible(
        journal,
        "settlement_committed",
        effect,
        &digest,
        &py_json(&json!({"conflict":true,"reason":"seeded_duplicate_control"})),
        Some(RUN),
        Some(&py_json(claim)),
    )
    .expect("w8 seed settlement");
}

fn seed_finished_with_claim(path: &Path, effect: &str, include_outcome: bool, claim: &Value) {
    let request = model_request();
    let mut outcome = outcome_success();
    outcome["claim"] = claim.clone();
    let mut journal = HostJournal::open(path).expect("w8 seed journal open");
    append_prepare(&mut journal, effect, &request, claim, DIGEST_ZERO);
    append_start(&mut journal, effect, &request, claim, DIGEST_ZERO);
    append_finish(
        &mut journal,
        effect,
        &request,
        claim,
        include_outcome.then_some(&outcome),
    );
    journal.close().expect("w8 seed journal close");
}

fn seed_finished(path: &Path, effect: &str, include_outcome: bool) {
    seed_finished_with_claim(path, effect, include_outcome, &claim_json(1, 1, OWNER));
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w8 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w8 journal json"))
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

fn read_effects(observation: &crate::fake_pg::Observation) -> Vec<String> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                operation: Operation::ReadEffect,
                params,
                ..
            } => params.get(0).and_then(Option::as_deref).map(str::to_owned),
            _ => None,
        })
        .collect()
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w8");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w8 fake pg connect");
    let journal = HostJournal::open(journal).expect("w8 journal open");
    Pump::try_new_with_recovery_nonce(
        db,
        journal,
        model,
        None,
        PythonPolicy::default(),
        Some(RECOVERY_NONCE),
    )
    .expect("w8 pump connect")
}

struct RecoveryCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    validation: Option<RecoveryValidation>,
    debt: BTreeSet<String>,
    keys: Vec<String>,
    reads: Vec<String>,
    settle_count: usize,
    stop: Option<String>,
}

fn run_recovery_probe(
    label: &str,
    _effect: &str,
    seed: impl FnOnce(&Path),
    read_response: ResponsePlan,
    settle_response: Option<ResponsePlan>,
) -> RecoveryCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    seed(&journal);
    let mut script = Script::new().with_server_micros(0);
    script.push(Operation::ReadEffect, read_response);
    if let Some(response) = settle_response {
        script.push(Operation::Settle, response);
    }
    script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    let (observation, result) = run(async {
        let fake = FakePg::start(script).expect("w8 fake start");
        let pump = connect_owner(&fake, &journal, None).await;
        let result = pump.recover_once(SCOPE).await;
        (fake.observation(), result)
    });
    let rows = journal_rows(&journal);
    let operations = operation_sequence(&observation);
    let keys = recovery_keys(&observation);
    let reads = read_effects(&observation);
    let settle_count = operation_count(&observation, Operation::Settle);
    cleanup(&root);
    match result {
        Ok((pump, validation)) => {
            let debt = pump.core().debt_ids().clone();
            drop(pump);
            RecoveryCapture {
                rows,
                operations,
                validation: Some(validation),
                debt,
                keys,
                reads,
                settle_count,
                stop: None,
            }
        }
        Err(stop) => RecoveryCapture {
            rows,
            operations,
            validation: None,
            debt: (*stop.debt_ids).clone(),
            keys,
            reads,
            settle_count,
            stop: Some(format!("{:?}", stop.cause)),
        },
    }
}

struct RecoveryRoundCapture {
    validation: Option<RecoveryValidation>,
    stop: Option<String>,
    debt: BTreeSet<String>,
}

struct MultiRecoveryCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    rounds: Vec<RecoveryRoundCapture>,
    keys: Vec<String>,
    reads: Vec<String>,
    settle_count: usize,
}

fn run_recovery_probe_rounds(
    label: &str,
    effect: &str,
    seed: impl FnOnce(&Path),
    settle_responses: Vec<ResponsePlan>,
) -> MultiRecoveryCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    seed(&journal);
    let round_count = settle_responses.len();
    assert!(
        round_count > 0,
        "W8b recovery probe needs at least one round"
    );
    let request = model_request();
    let read_response = effect_response(effect, SCOPE, "claimed", 1, 1, OWNER, &request, None);
    let mut script = Script::new().with_server_micros(0);
    for response in settle_responses {
        script.push(Operation::ReadEffect, read_response.clone());
        script.push(Operation::Settle, response);
        script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    }
    let (observation, rounds) = run(async {
        let fake = FakePg::start(script).expect("w8b fake start");
        let mut owner = Some(connect_owner(&fake, &journal, None).await);
        let mut rounds = Vec::new();
        for _ in 0..round_count {
            let pump = owner.take().expect("w8b owner unavailable");
            match pump.recover_once(SCOPE).await {
                Ok((pump, validation)) => {
                    let debt = pump.core().debt_ids().clone();
                    rounds.push(RecoveryRoundCapture {
                        validation: Some(validation),
                        stop: None,
                        debt,
                    });
                    owner = Some(pump);
                }
                Err(stop) => {
                    rounds.push(RecoveryRoundCapture {
                        validation: None,
                        stop: Some(format!("{:?}", stop.cause)),
                        debt: (*stop.debt_ids).clone(),
                    });
                    break;
                }
            }
        }
        (fake.observation(), rounds)
    });
    let capture = MultiRecoveryCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        rounds,
        keys: recovery_keys(&observation),
        reads: read_effects(&observation),
        settle_count: operation_count(&observation, Operation::Settle),
    };
    cleanup(&root);
    capture
}

fn settlement_marker_count(rows: &[Value], effect: &str) -> usize {
    rows.iter()
        .filter(|row| {
            row.get("effect_id").and_then(Value::as_str) == Some(effect)
                && row.get("event_type").and_then(Value::as_str) == Some("settlement_committed")
        })
        .count()
}

fn strict_settle_json(effect: &str, disposition: &str) -> ResponsePlan {
    ResponsePlan::json(
        json!({"v":1,"disposition":disposition,"effect_id":effect,"emitted":[],"revision":0})
            .to_string(),
    )
}

fn append_normal_settlement(path: &Path, effect: &str, request: &Value, claim: &Value, tag: &str) {
    let mut journal = HostJournal::open(path).expect("w8b settlement journal open");
    let digest = sha256_hex(&canonical_json_bytes(request));
    let payload = py_json(&json!({
        "outcome":{
            "class":"success",
            "body":{"kind":"model_call","result":{"tag":tag}}
        },
        "response":{"v":1,"disposition":"committed","effect_id":effect,"emitted":[],"revision":0}
    }));
    journal
        .append(
            "settlement_committed",
            effect,
            &digest,
            &payload,
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w8b public journal settlement append");
    journal.close().expect("w8b settlement journal close");
}

fn assert_multi_round_shape(capture: &MultiRecoveryCapture, rounds: usize) {
    let mut expected = Vec::new();
    for _ in 0..rounds {
        expected.extend([Operation::ReadEffect, Operation::Settle, Operation::Recover]);
    }
    assert_eq!(capture.operations, expected);
    assert_eq!(capture.rounds.len(), rounds);
    assert!(capture.rounds.iter().all(|round| round.stop.is_none()));
    assert!(capture.rounds.iter().all(|round| {
        round
            .validation
            .as_ref()
            .expect("w8b validation")
            .commands
            .decimal()
            == "1"
    }));
    assert_eq!(capture.settle_count, rounds);
    assert_eq!(capture.reads.len(), rounds);
    assert_eq!(
        capture.keys,
        (1..=rounds)
            .map(|round| format!("c2-recovery:{SCOPE}:{round}:{RECOVERY_NONCE:08x}"))
            .collect::<Vec<_>>()
    );
}

fn assert_recovery_order_and_key(capture: &RecoveryCapture) {
    assert_eq!(capture.operations.last(), Some(&Operation::Recover));
    assert_eq!(
        capture.keys,
        vec![format!("c2-recovery:{SCOPE}:1:{RECOVERY_NONCE:08x}")]
    );
    assert_eq!(
        capture
            .validation
            .as_ref()
            .expect("w8 validation")
            .commands
            .decimal(),
        "1"
    );
}

fn c2_w8_token_reconcile_decision_table_exact_named_conditions() {
    let journal_outcome = py_json(&outcome_success());
    let original = claim_token(2, 1, OWNER);
    let effect = effect_id(0x801);
    let mut rows = Vec::new();

    let unchanged = reconcile_original(&PendingSettlementEvidence {
        effect_id: effect.clone(),
        journal_outcome: journal_outcome.clone(),
        journal_claim: original.clone(),
        db_state: DbClaimState::Claimed {
            token: original.clone(),
        },
    });
    assert!(matches!(unchanged, ReconcileDecision::SettleOriginal));

    for (variant, token) in [
        ("attempt_changed", claim_token(3, 1, OWNER)),
        ("fence_changed", claim_token(2, 2, OWNER)),
        ("owner_changed", claim_token(2, 1, REPLACEMENT_OWNER)),
    ] {
        let decision = reconcile_original(&PendingSettlementEvidence {
            effect_id: effect.clone(),
            journal_outcome: journal_outcome.clone(),
            journal_claim: original.clone(),
            db_state: DbClaimState::Claimed { token },
        });
        match decision {
            ReconcileDecision::RecordConflict {
                reason,
                conflict,
                replacement,
            } => {
                assert_eq!(
                    reason,
                    pg_agent_pump::worker::reconcile::ReconcileConflictReason::ClaimTokenChanged
                );
                assert!(conflict);
                let replacement = replacement.expect("w8 replacement token");
                assert_ne!(replacement.claim(), &original);
                rows.push(json!({"variant":variant,"decision":"record_conflict","reason":"claim_token_changed","replacement_differs":true}));
            }
            other => panic!("w8 {variant} unexpected decision {other:?}"),
        }
    }

    for (variant, database_outcome, expected_conflict) in [
        ("terminal_equal", Some(py_json(&outcome_success())), false),
        (
            "terminal_different",
            Some(py_json(&outcome_different())),
            true,
        ),
    ] {
        let decision = reconcile_original(&PendingSettlementEvidence {
            effect_id: effect.clone(),
            journal_outcome: journal_outcome.clone(),
            journal_claim: original.clone(),
            db_state: DbClaimState::Terminal {
                status: "succeeded".to_owned(),
                outcome: database_outcome,
            },
        });
        match decision {
            ReconcileDecision::RecordConflict {
                reason,
                conflict,
                replacement,
            } => {
                assert_eq!(
                    reason,
                    pg_agent_pump::worker::reconcile::ReconcileConflictReason::DatabaseTerminal
                );
                assert_eq!(conflict, expected_conflict);
                assert!(replacement.is_none());
                rows.push(json!({"variant":variant,"decision":"record_conflict","reason":"database_terminal","conflict":conflict}));
            }
            other => panic!("w8 {variant} unexpected decision {other:?}"),
        }
    }

    let mut case_rows = Vec::new();
    for variant in [
        "unchanged_claim",
        "attempt_changed",
        "fence_changed",
        "owner_changed",
        "terminal_equal",
        "terminal_different",
    ] {
        for entry in ENTRY_MODES {
            case_rows.push(row_status(
                &ledger_case("TOKEN", entry, variant),
                "behaviorally_proven_decision_table",
                json!({"exact_named_condition":variant,"shared_spine_entry_replay":entry}),
            ));
        }
    }

    emit(
        TEST_TOKEN_TABLE,
        json!({
            "token_rows":case_rows,
            "decision_rows":rows,
            "boundary":"pure evidence-bound decision table only; owner-flow integration is proved separately"
        }),
    );
}

fn token_probe(
    variant: &str,
    serial: usize,
    scope: &str,
    status: &str,
    attempt: u64,
    fence: u64,
    owner: &str,
    database_outcome: Option<&Value>,
    original_attempt: u64,
    original_fence: u64,
) -> RecoveryCapture {
    let effect = effect_id(serial);
    let request = model_request();
    let response = effect_response(
        &effect,
        scope,
        status,
        attempt,
        fence,
        owner,
        &request,
        database_outcome,
    );
    // Use the strict fair settlement-response shape, not the looser legacy
    // helper shape: fair reconciliation validates effect_id, emitted and
    // revision before accepting a committed receipt.
    let settle = ResponsePlan::json(
        json!({"v":1,"disposition":"committed","effect_id":effect,"emitted":[],"revision":0})
            .to_string(),
    );
    run_recovery_probe(
        &format!("token-{variant}"),
        &effect,
        |path| {
            seed_finished_with_claim(
                path,
                &effect,
                true,
                &claim_json(original_attempt, original_fence, OWNER),
            )
        },
        response,
        Some(settle),
    )
}

fn c2_w8_token_reconcile_owner_flow_and_settle_response_table() {
    let mut rows = Vec::new();
    let request = model_request();
    let unchanged_effect = effect_id(0x811);
    let unchanged = token_probe(
        "unchanged",
        0x811,
        SCOPE,
        "claimed",
        1,
        1,
        OWNER,
        None,
        1,
        1,
    );
    assert_eq!(unchanged.settle_count, 1);
    assert_recovery_order_and_key(&unchanged);
    let payload =
        settlement_payload(&unchanged.rows, &unchanged_effect).expect("unchanged settlement");
    assert_eq!(payload["reconciled"], json!(true));
    assert!(payload.get("response").is_some());
    assert!(unchanged.stop.is_none());
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("TOKEN", entry, "unchanged_claim"),
            "behaviorally_proven_owner_flow",
            json!({"settle_rpc_count":1,"reconciled":true,"shared_spine_entry_replay":entry}),
        ));
    }

    for (variant, serial, attempt, fence, owner, original_attempt, original_fence) in [
        ("attempt_changed", 0x812usize, 2u64, 1u64, OWNER, 1u64, 1u64),
        ("fence_changed", 0x813, 2, 2, OWNER, 2, 1),
        ("owner_changed", 0x814, 1, 1, REPLACEMENT_OWNER, 1, 1),
    ] {
        let effect = effect_id(serial);
        let capture = token_probe(
            variant,
            serial,
            SCOPE,
            "claimed",
            attempt,
            fence,
            owner,
            None,
            original_attempt,
            original_fence,
        );
        assert_eq!(capture.settle_count, 0);
        assert_recovery_order_and_key(&capture);
        let payload = settlement_payload(&capture.rows, &effect).expect("replacement settlement");
        assert_eq!(payload["conflict"], json!(true));
        assert_eq!(payload["reason"], json!("claim_token_changed"));
        assert!(payload.get("stored_claim").is_some());
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("TOKEN", entry, variant),
                "behaviorally_proven_owner_flow",
                json!({"settle_rpc_count":0,"conflict":true,"reason":"claim_token_changed","shared_spine_entry_replay":entry}),
            ));
        }
    }

    for (variant, serial, database, expected_conflict) in [
        ("terminal_equal", 0x815usize, outcome_success(), false),
        ("terminal_different", 0x816, outcome_different(), true),
    ] {
        let effect = effect_id(serial);
        let capture = token_probe(
            variant,
            serial,
            SCOPE,
            "succeeded",
            1,
            1,
            OWNER,
            Some(&database),
            1,
            1,
        );
        assert_eq!(capture.settle_count, 0);
        assert_recovery_order_and_key(&capture);
        let payload = settlement_payload(&capture.rows, &effect).expect("terminal settlement");
        assert_eq!(payload["conflict"], json!(expected_conflict));
        assert_eq!(payload["reason"], json!("database_terminal"));
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("TOKEN", entry, variant),
                "behaviorally_proven_owner_flow",
                json!({"settle_rpc_count":0,"conflict":expected_conflict,"reason":"database_terminal","shared_spine_entry_replay":entry}),
            ));
        }
    }

    // Scope mismatch is not a ledger case by itself, but it observably exercises
    // the reconciliation scope guard used by the authored branch evidence.
    let scope_effect = effect_id(0x817);
    let scope_capture = token_probe(
        "scope-mismatch",
        0x817,
        OTHER_SCOPE,
        "claimed",
        1,
        1,
        OWNER,
        None,
        1,
        1,
    );
    assert_eq!(scope_capture.settle_count, 0);
    assert!(settlement_payload(&scope_capture.rows, &scope_effect).is_none());
    assert_recovery_order_and_key(&scope_capture);

    // A host_effect domain error is skipped before any settle attempt. This is
    // branch evidence for the single-entry reader-error guard, not a separate
    // token ledger case.
    let read_error_effect = effect_id(0x81d);
    let read_error = run_recovery_probe(
        "token-read-domain-error",
        &read_error_effect,
        |path| seed_finished(path, &read_error_effect, true),
        ResponsePlan::json(
            json!({"v":1,"error":{"code":"w8_read_domain","detail":{}}}).to_string(),
        ),
        Some(Script::settle_committed(&read_error_effect, "succeeded")),
    );
    assert_eq!(read_error.settle_count, 0);
    assert!(settlement_payload(&read_error.rows, &read_error_effect).is_none());
    assert_recovery_order_and_key(&read_error);

    // Settle response terminal rows. Receipt conflict and stale claim remain
    // retryable non-settlements. Other well-formed errors now fail closed like
    // fair Python instead of silently completing the recovery command.
    for (variant, serial, code) in [
        ("receipt_conflict", 0x818usize, "receipt_conflict"),
        ("stale_claim", 0x819, "stale_claim"),
        ("domain_error", 0x81a, "w8_domain_error"),
    ] {
        let effect = effect_id(serial);
        let read = effect_response(&effect, SCOPE, "claimed", 1, 1, OWNER, &request, None);
        let settle =
            ResponsePlan::json(json!({"v":1,"error":{"code":code,"detail":{}}}).to_string());
        let capture = run_recovery_probe(
            &format!("settle-{variant}"),
            &effect,
            |path| seed_finished(path, &effect, true),
            read,
            Some(settle),
        );
        assert_eq!(capture.settle_count, 1);
        assert!(settlement_payload(&capture.rows, &effect).is_none());
        if variant == "domain_error" {
            assert_eq!(
                capture.operations,
                vec![Operation::ReadEffect, Operation::Settle]
            );
            assert_eq!(capture.stop.as_deref(), Some("DbFailure"));
            assert!(capture.debt.contains(&effect));
            assert!(capture.keys.is_empty());
            rows.push(json!({
                "case_id":ledger_case("TOKEN","single",variant),
                "status":"evidence_only_not_bound",
                "observed":{"settle_rpc_count":1,"settlement_marker":false,"stop":"DbFailure","single_python":"continues without settlement or owner stop"},
                "blocker":"post-W22 shared Rust fails closed for fair equivalence; single-entry treatment requires W21 re-evaluation rather than silent closure"
            }));
            rows.push(json!({
                "case_id":ledger_case("TOKEN","fair",variant),
                "status":"evidence_only_not_bound",
                "observed":{"settle_rpc_count":1,"settlement_marker":false,"stop":"DbFailure","python_fair":"raises HostDBError"},
                "blocker":"behavior now matches the fair Python oracle, but W22 did not bind this separate row"
            }));
        } else {
            assert_recovery_order_and_key(&capture);
            for entry in ENTRY_MODES {
                rows.push(row_status(
                    &ledger_case("TOKEN", entry, variant),
                    "behaviorally_proven_owner_flow",
                    json!({"settle_rpc_count":1,"settlement_marker":false,"error_code":code,"shared_spine_entry_replay":entry}),
                ));
            }
        }
    }

    // Replay and malformed committed responses are post-W22 behavioral evidence,
    // not closure in this historical table. The ordinary W22 bindings own the
    // two fair rows; the paired single rows await W21 re-evaluation.
    for (variant, serial, response) in [
        (
            "settle_replay",
            0x81busize,
            json!({"v":1,"disposition":"replay","effect_id":effect_id(0x81b),"emitted":[],"revision":0}),
        ),
        (
            "malformed_response",
            0x81c,
            json!({"v":1,"disposition":"committed"}),
        ),
    ] {
        let effect = effect_id(serial);
        let read = effect_response(&effect, SCOPE, "claimed", 1, 1, OWNER, &request, None);
        let capture = run_recovery_probe(
            &format!("settle-{variant}"),
            &effect,
            |path| seed_finished(path, &effect, true),
            read,
            Some(ResponsePlan::json(response.to_string())),
        );
        assert_eq!(capture.settle_count, 1);
        let marker = settlement_payload(&capture.rows, &effect);
        rows.push(json!({
            "case_id":ledger_case("TOKEN","single",variant),
            "paired_case_id":ledger_case("TOKEN","fair",variant),
            "status":"evidence_only_not_bound",
            "observed":{"settle_rpc_count":capture.settle_count,"settlement_marker_present":marker.is_some(),"stop":capture.stop},
            "blocker":"post-W22 fair behavior is owned by the ordinary token_repair bindings; the paired single row requires W21 re-evaluation because single Python accepts any non-error settle response"
        }));
    }

    rows.push(unbound_row(
        "TOKEN",
        "settlement_marker_duplicate",
        "recover_once filters already-settled effects before reconciliation; no public owner-flow path in this packet re-enters settle_and_record with a preexisting settlement_committed marker, so the duplicate guard was not observably exercised",
    ));

    emit(
        TEST_TOKEN_RECOVERY,
        json!({
            "token_rows":rows,
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:909:If","run_label":"token-read-domain-error","observed":"host_effect error skips reconciliation before any settle RPC"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:912:If","run_label":"token-scope-mismatch","observed":"other-scope effect is skipped before finish reconciliation"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:919:If","run_label":"token-unchanged","observed":"claimed status enters the claimed reconciliation arm"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:923:If","run_label":"token-attempt_changed","observed":"changed claim token records conflict with zero old-token settle RPC"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:934:If","run_label":"settle-domain_error","observed":"settle error branch skips local settlement record"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_reconcile:949:Return","run_label":"token-unchanged","observed":"reconcile scan completes and recovery command commits"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:472:If","run_label":"token-scope-mismatch","observed":"merged-spine scope skip"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:479:If","run_label":"token-unchanged","observed":"same claim token enters original settle arm"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:483:If","run_label":"token-unchanged","observed":"successful committed settle response is accepted"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:496:Return","run_label":"token-unchanged","observed":"reconcile scan completes and returns progress"}
            ],
            "fake_pg_boundary":"host_effect/settle responses are scripted DB-contract responses; no live PostgreSQL semantics are claimed"
        }),
    );
}

fn model_parts(root: &Path, script: FakeScript) -> ModelOwnerParts {
    ModelOwnerParts {
        config: AdapterConfig {
            credentials_present: true,
            body_byte_ceiling: None,
            timeout_s: 30.0,
        },
        backend: Some(ModelBackend::Fake(FakeTransport::new(root, script))),
        secret: Some(Secret::new("c2-w8-test-secret")),
        priced_at: At::Naive,
    }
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
        .expect("w8 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w8 unexpected claim conflict"),
    }
}

fn read_effect_for_flow(effect: &str, request: &Value) -> ResponsePlan {
    effect_response(effect, SCOPE, "claimed", 1, 1, OWNER, request, None)
}

struct FlowCapture {
    operations: Vec<Operation>,
    journal_events: Vec<String>,
    records: Vec<Value>,
    child_count: usize,
    settle_count: usize,
    stats: BTreeMap<String, String>,
    observation: crate::fake_pg::Observation,
    completion_replay_witness: Option<Value>,
}

fn completion_replay_witness(root: &Path) -> Option<Value> {
    let path = root.join("od5-completion-replay.json");
    fs::read_to_string(path)
        .ok()
        .map(|raw| serde_json::from_str(&raw).expect("w8 completion replay witness json"))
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

fn execute_model_flow(
    label: &str,
    effect: &str,
    request: Value,
    script: Option<FakeScript>,
    settle_status: &'static str,
) -> FlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let pg_script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_effect_for_flow(effect, &request),
        )
        .on(
            Operation::ReadEffect,
            read_effect_for_flow(effect, &request),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
        );
    let model = script.map(|fake_script| model_parts(&transport_root, fake_script));
    let (observation, stats) = run(async {
        let fake = FakePg::start(pg_script).expect("w8 flow fake start");
        let pump = connect_owner(&fake, &journal, model).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w8 prepare");
        let pump = pump.run_prepared(prepared).await.expect("w8 run prepared");
        let stats = capture_stats(&pump);
        drop(pump);
        (fake.observation(), stats)
    });
    let records = journal_rows(&journal);
    let journal_events = records
        .iter()
        .filter_map(|row| row["event_type"].as_str().map(str::to_owned))
        .collect();
    let capture = FlowCapture {
        operations: operation_sequence(&observation),
        journal_events,
        records,
        child_count: child_dir_count(&transport_root),
        settle_count: operation_count(&observation, Operation::Settle),
        stats,
        observation,
        completion_replay_witness: completion_replay_witness(&transport_root),
    };
    cleanup(&root);
    capture
}

fn run_recovery_result_probe(
    label: &str,
    effect: &str,
    include_outcome: bool,
) -> (RecoveryCapture, Vec<String>) {
    let read = effect_response(
        &effect,
        SCOPE,
        "claimed",
        1,
        1,
        OWNER,
        &model_request(),
        None,
    );
    let capture = run_recovery_probe(
        label,
        &effect,
        |path| seed_finished(path, &effect, include_outcome),
        read,
        Some(Script::settle_committed(&effect, "succeeded")),
    );
    let events = event_types_for(&capture.rows, &effect);
    (capture, events)
}

fn c2_w8_error_owner_flow_classification_and_stop_table() {
    let mut rows = Vec::new();

    // Controlled local build failure: the owner writes the exact no-IO failure
    // outcome without dispatch_started, child transport, or retry.
    let build = execute_model_flow(
        "error-build-known",
        &effect_id(0x821),
        json!({}),
        Some(FakeScript::complete(
            200,
            MODEL_RESPONSE.as_bytes().to_vec(),
        )),
        "failed",
    );
    assert_eq!(build.child_count, 0);
    assert_eq!(build.settle_count, 1);
    assert_eq!(
        build.journal_events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        build.records[0]["payload"]["local_failure"]["code"],
        json!("build")
    );
    assert_eq!(build.records[1]["payload"]["no_io"], json!(true));
    assert_eq!(
        build.records[1]["payload"]["outcome"]["class"],
        json!("failure")
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "build_known"),
            "behaviorally_proven_owner_flow",
            json!({"dispatch_started":false,"child_count":0,"class":"failure","no_io":true,"settle_count":1,"shared_spine_entry_replay":entry}),
        ));
    }

    // Proven zero-write/no-response send: exact KnownNotSent behavior after the
    // durable started record; it is ordinary failure evidence, never unknown.
    let mut zero_write = FakeScript::complete(200, Vec::new());
    zero_write.behavior = FakeChildBehavior::NoOutput;
    zero_write.write = FakeWrite::Zero;
    zero_write.consumes_stdin = false;
    let rejected = execute_model_flow(
        "error-send-rejected-proven",
        &effect_id(0x822),
        model_request(),
        Some(zero_write),
        "failed",
    );
    assert_eq!(rejected.child_count, 1);
    assert_eq!(rejected.settle_count, 1);
    assert_eq!(
        rejected.records[2]["payload"]["outcome"]["class"],
        json!("failure")
    );
    assert!(rejected.records[2]["payload"].get("no_io").is_none());
    assert_eq!(rejected.stats["settled"], "1");
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "send_rejected_proven"),
            "behaviorally_proven_owner_flow",
            json!({"dispatch_started":true,"zero_write_proven":true,"class":"failure","settle_count":1,"shared_spine_entry_replay":entry}),
        ));
    }

    // Transport uncertainty: no output after a full write is send-uncertain
    // behavior, classified once as unknown, settled once, and not retried.
    let mut no_output = FakeScript::complete(200, Vec::new());
    no_output.behavior = FakeChildBehavior::NoOutput;
    let uncertain = execute_model_flow(
        "error-send-uncertain",
        &effect_id(0x823),
        model_request(),
        Some(no_output),
        "unknown",
    );
    assert_eq!(uncertain.child_count, 1);
    assert_eq!(uncertain.settle_count, 1);
    assert_eq!(
        uncertain.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert_eq!(uncertain.stats["settled"], "1");
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "send_uncertain"),
            "behaviorally_proven_owner_flow",
            json!({"dispatch_started":true,"class":"unknown","no_retry":true,"settle_count":1,"shared_spine_entry_replay":entry}),
        ));
    }

    // Foreign completion facts are not original facts: the owner observes one
    // unknown finish and one settle rather than accepting duplicate/late facts.
    let mut foreign = FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    foreign.completion_ticket = Some("foreign-ticket".to_owned());
    foreign.completion_driver_epoch = Some("foreign-epoch".to_owned());
    let foreign_capture = execute_model_flow(
        "error-late-duplicate-facts",
        &effect_id(0x824),
        model_request(),
        Some(foreign),
        "unknown",
    );
    assert_eq!(foreign_capture.child_count, 1);
    assert_eq!(foreign_capture.settle_count, 1);
    assert_eq!(
        foreign_capture.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    let foreign_completion_control = json!({
        "foreign_completion_fact_ignored":true,
        "class":"unknown",
        "settle_count":foreign_capture.settle_count,
        "role":"different-facts control for the OD-5 authenticated duplicate rows"
    });

    // OD-5 controlled panic in the gate-fake execute path: the child executes
    // once, the panic unwinds the blocking task before facts are returned, and
    // the owner still finishes once as send-uncertain/unknown and settles once.
    let mut panic_script = FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    panic_script.faults = FakeFaultPlan {
        panic_in_execute: true,
        ..FakeFaultPlan::default()
    };
    let panic_capture = execute_model_flow(
        "error-task-panic-od5",
        &effect_id(0x826),
        model_request(),
        Some(panic_script),
        "unknown",
    );
    assert_eq!(panic_capture.child_count, 1);
    assert_eq!(panic_capture.settle_count, 1);
    assert_eq!(
        panic_capture.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        panic_capture.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert_eq!(
        panic_capture.records[2]["payload"]["reason"],
        json!("execution_panic")
    );
    assert_eq!(panic_capture.stats["settled"], "1");
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "task_panic"),
            "behaviorally_proven_owner_flow",
            json!({"dispatch_started":true,"child_count":1,"execute_captured_count":1,"panic_contained_by_join":true,"class":"unknown","reason":"execution_panic","settle_count":1,"settlement_marker_count":1,"no_retry":true,"worker_survives":true,"panic_unwind_semantics":"host build uses panic=unwind; under panic=abort these rows would prove nothing about production","owner_signoff":"OD-5 gate-fake seam approved","shared_spine_entry_replay":entry}),
        ));
    }

    // OD-5 late duplicate authenticated completion facts use the original
    // ticket/epoch pair. The first timely fact is immutable, so duplicates do
    // not change the outcome, do not re-execute, and do not double-settle. The
    // separate foreign-ticket/epoch probe above is the different-facts control.
    let mut duplicate_script = FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    duplicate_script.faults = FakeFaultPlan {
        duplicate_authenticated_completions: 2,
        duplicate_completion_late: true,
        ..FakeFaultPlan::default()
    };
    let duplicate_capture = execute_model_flow(
        "error-late-duplicate-authenticated-facts-od5",
        &effect_id(0x827),
        model_request(),
        Some(duplicate_script),
        "succeeded",
    );
    assert_eq!(duplicate_capture.child_count, 1);
    assert_eq!(duplicate_capture.settle_count, 1);
    assert_eq!(
        duplicate_capture.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        duplicate_capture.records[2]["payload"]["outcome"]["class"],
        json!("success")
    );
    let witness = duplicate_capture
        .completion_replay_witness
        .as_ref()
        .expect("od5 duplicate completion replay witness");
    assert_eq!(witness["replays_recorded"], json!(2));
    assert_eq!(
        witness["events"].as_array().expect("witness events").len(),
        2
    );
    for event in witness["events"].as_array().expect("witness events") {
        assert_eq!(event["authenticated"], json!(true));
        assert_eq!(event["unchanged"], json!(true));
        assert_eq!(event["before"], event["after"]);
        assert_eq!(event["before"]["kind"], json!("timely"));
    }
    let duplicate_witness_summary = json!({
        "replays_recorded":witness["replays_recorded"].clone(),
        "event_count":witness["events"].as_array().expect("witness events").len(),
        "all_authenticated":true,
        "all_unchanged":true,
        "before_kind":"timely",
        "after_kind":"timely",
        "raw_monotonic_timestamps_emitted":false
    });
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "late_duplicate_facts"),
            "behaviorally_proven_owner_flow",
            json!({"dispatch_started":true,"child_count":1,"execute_captured_count":1,"authenticated_duplicate_count":2,"late_duplicate":true,"completion_fact_unchanged":true,"class":"success","settle_count":1,"settlement_marker_count":1,"no_retry":true,"different_facts_control":"foreign ticket/epoch probe remains unknown","owner_signoff":"OD-5 gate-fake seam approved","shared_spine_entry_replay":entry}),
        ));
    }

    // Malformed/missing durable outcome is an owner invariant failure. This is
    // the exact fail-stop owner behavior; no settlement is forged.
    let invariant_effect = effect_id(0x825);
    let (invariant, invariant_events) =
        run_recovery_result_probe("error-owner-invariant", &invariant_effect, false);
    assert_eq!(invariant.stop.as_deref(), Some("InvariantViolation"));
    assert_eq!(invariant.settle_count, 0);
    assert!(settlement_payload(&invariant.rows, &invariant_effect).is_none());
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "owner_invariant"),
            "behaviorally_proven_owner_flow",
            json!({"owner_stop":"InvariantViolation","settle_count":0,"settlement_marker":false,"shared_spine_entry_replay":entry}),
        ));
    }

    rows.push(unbound_row(
        "ERROR",
        "build_unknown_presend",
        "the exact Python condition is an unclassified pre-send build exception; the public typed Rust adapter exposes controlled build failures only and no exception-injection seam",
    ));
    rows.push(unbound_row(
        "ERROR",
        "send_ValueError",
        "the exact Python condition is ValueError escaping send before dispatch_finished; no public fake transport/adapter seam can inject that typed-Python exception into the Rust owner",
    ));
    rows.push(unbound_row(
        "ERROR",
        "bad_return",
        "Python tuple/type malformed adapter returns are dynamic TypeErrors; Rust adapter returns are typed and no public malformed-return injection exists; type-enforced closure is not approved",
    ));
    rows.push(unbound_row(
        "ERROR",
        "interpret_ValueError",
        "malformed provider bytes are classified unknown by both adapters and are not the named ValueError escape; no public interpret exception-injection seam exists",
    ));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("ERROR", entry, "journal_OSError"),
            "behaviorally_proven_required_external_test",
            json!({"required_test":"c2_spine::cases_red_falsifiers::journal_append_write_failure_dispatch_finished_conserves_debt_before_settle","owner_stop":"JournalPoisoned","debt_conserved":true,"shared_spine_entry_replay":entry}),
        ));
        rows.push(row_status(
            &ledger_case("ERROR", entry, "db_commit_uncertain"),
            "behaviorally_proven_required_external_test",
            json!({"required_test":"c2_spine::cases_red_falsifiers::settle_commit_uncertainty_is_protocol_unknown_exact_debt_and_no_rekey","owner_stop":"ProtocolUnknown","debt_conserved":true,"shared_spine_entry_replay":entry}),
        ));
    }

    emit(
        TEST_ERROR_FLOW,
        json!({
            "error_rows":rows,
            "foreign_completion_control":foreign_completion_control,
            "duplicate_completion_replay_witness":duplicate_witness_summary,
            "od5_seam":{"kind":"gate-fake fault plan only","panic":"execute path panic after supervised child completion before facts return","duplicate_facts":"authenticated original ticket/epoch replay witness","absent_without_gate_fake":"provider::fake module is cfg(feature=gate-fake)"},
            "owner_invariant_events":invariant_events,
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:475:If","run_label":"error-owner-invariant","observed":"missing durable outcome takes the corruption guard"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_reconcile:476:Raise","run_label":"error-owner-invariant","observed":"owner stops with OwnerInvariant and no settlement is forged"}
            ],
            "fake_boundary":"provider evidence uses the gate-fake child transport; no network/provider socket is used"
        }),
    );
}

fn valid_usage_response(completion: Value) -> Vec<u8> {
    json!({"id":"resp_w8b","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w8b malformed interpret probe"}}],"usage":{"prompt_tokens":3,"completion_tokens":completion}}).to_string().into_bytes()
}

fn malformed_build_request() -> Value {
    let mut request = model_request();
    request["reserve"]["tokens"] = json!(true);
    request
}

fn assert_malformed_build_control(effect: &str) -> Value {
    let capture = execute_model_flow(
        "error-w8b-build-malformed",
        effect,
        malformed_build_request(),
        Some(FakeScript::complete(
            200,
            MODEL_RESPONSE.as_bytes().to_vec(),
        )),
        "failed",
    );
    assert_eq!(capture.child_count, 0);
    assert_eq!(capture.settle_count, 1);
    assert_eq!(
        capture.journal_events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let prepared = capture.records[0]["payload"].clone();
    assert_eq!(prepared["local_failure"]["code"], json!("build"));
    assert_eq!(prepared["local_failure"]["detail"], json!("reserve_zero"));
    let finish = capture.records[1]["payload"].clone();
    assert_eq!(finish["no_io"], json!(true));
    assert_eq!(finish["outcome"]["class"], json!("failure"));
    json!({"child_count":capture.child_count,"settle_count":capture.settle_count,"events":capture.journal_events,"local_failure":prepared["local_failure"].clone(),"settled_class":finish["outcome"]["class"].clone()})
}

fn malformed_usage_script() -> FakeScript {
    FakeScript::complete(200, valid_usage_response(json!(true)))
}

fn assert_malformed_interpret_control(effect: &str) -> Value {
    let capture = execute_model_flow(
        "error-w8b-interpret-usage",
        effect,
        model_request(),
        Some(malformed_usage_script()),
        "unknown",
    );
    assert_eq!(capture.child_count, 1);
    assert_eq!(capture.settle_count, 1);
    assert_eq!(
        capture.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let finish = capture.records[2]["payload"].clone();
    assert_eq!(finish["reason"], json!("usage_invalid"));
    assert_eq!(finish["outcome"]["class"], json!("unknown"));
    json!({"child_count":capture.child_count,"settle_count":capture.settle_count,"events":capture.journal_events,"reason":finish["reason"].clone(),"settled_class":finish["outcome"]["class"].clone()})
}

fn c2_w8b_token_settle_response_waiver_and_divergence_table() {
    let od8 = json!({
        "path":OD_SIGNOFF_PATH,
        "sha256":OD_SIGNOFF_SHA256,
        "decision":"OD-8 A waived historical stricter Rust behavior; W22 re-evaluates that now-stale premise",
        "exact_scope":"the historical waiver named single settle replay/malformed response and fair domain_error only; W22 does not close any row by waiver",
        "assertions":"not weakened; every probe asserts the post-repair Rust operation order, return/stop state, settlement-marker count, and recovery behavior"
    });
    let mut probes = Vec::new();

    let control_effect = effect_id(0x8b01);
    let control = run_recovery_probe_rounds(
        "token-w8b-control-committed",
        &control_effect,
        |path| seed_finished(path, &control_effect, true),
        vec![strict_settle_json(&control_effect, "committed")],
    );
    assert_multi_round_shape(&control, 1);
    assert_eq!(settlement_marker_count(&control.rows, &control_effect), 1);
    probes.push(json!({"probe":"control_strict_committed","rust":{"stop":null,"return":"Ok(commands=1)","settlement_markers":1,"operations":["ReadEffect","Settle","Recover"]},"python_fair":"accepts strict committed response and returns True"}));

    let replay_effect = effect_id(0x8b02);
    let replay_response = strict_settle_json(&replay_effect, "replay");
    let replay = run_recovery_probe_rounds(
        "token-w8b-replay-twice",
        &replay_effect,
        |path| seed_finished(path, &replay_effect, true),
        vec![replay_response.clone(), replay_response],
    );
    assert_eq!(
        replay.operations,
        vec![
            Operation::ReadEffect,
            Operation::Settle,
            Operation::Recover,
            Operation::Recover
        ]
    );
    assert_eq!(replay.rounds.len(), 2);
    assert!(replay.rounds.iter().all(|round| round.stop.is_none()));
    assert!(replay.rounds.iter().all(|round| {
        round
            .validation
            .as_ref()
            .expect("w8b replay validation")
            .commands
            .decimal()
            == "1"
    }));
    assert_eq!(replay.settle_count, 1);
    assert_eq!(replay.reads.len(), 1);
    assert_eq!(
        replay.keys,
        vec![
            format!("c2-recovery:{SCOPE}:1:{RECOVERY_NONCE:08x}"),
            format!("c2-recovery:{SCOPE}:2:{RECOVERY_NONCE:08x}")
        ]
    );
    assert_eq!(settlement_marker_count(&replay.rows, &replay_effect), 1);
    assert!(replay.rounds.iter().all(|round| round.debt.is_empty()));
    let replay_completion = json!({"settlement_marker_present":true,"second_public_recovery_business_settle_rpc_observed":false});
    probes.push(json!({
        "probe":"strict_replay_twice",
        "scripted_response":{"v":1,"disposition":"replay","effect_id":"exact","emitted":[],"revision":0},
        "python":{"single":"v24/host/worker.py:_reconcile treats any non-error settle response as success and appends settlement_committed","fair":"v24/host/worker.py:_fair_settle_response explicitly accepts well-formed replay and returns True"},
        "rust_post_w22":{"stop":null,"return":"Ok(commands=1) on both rounds","settlement_markers":1,"operations":["ReadEffect","Settle","Recover","Recover"],"replay_completion":replay_completion},
        "liveness_contract":{"citation":"v24/sql/30_advance.sql:274-279","text":"when the stored effect is terminal and the receipt digest matches, v24.advance returns disposition replay; accepting replay allows local recovery to complete the settlement marker","result":"W22 behavior now matches the fair Python oracle"}
    }));

    let malformed_effect = effect_id(0x8b03);
    let missing_disposition = ResponsePlan::json(
        json!({"v":1,"effect_id":malformed_effect,"emitted":[],"revision":0}).to_string(),
    );
    let malformed = run_recovery_probe_rounds(
        "token-w8b-malformed-missing-disposition",
        &malformed_effect,
        |path| seed_finished(path, &malformed_effect, true),
        vec![missing_disposition.clone(), missing_disposition],
    );
    assert_eq!(
        malformed.operations,
        vec![Operation::ReadEffect, Operation::Settle]
    );
    assert_eq!(malformed.rounds.len(), 1);
    assert_eq!(
        malformed.rounds[0].stop.as_deref(),
        Some("InvariantViolation")
    );
    assert!(malformed.rounds[0].debt.contains(&malformed_effect));
    assert_eq!(malformed.settle_count, 1);
    assert!(malformed.keys.is_empty());
    assert_eq!(
        settlement_marker_count(&malformed.rows, &malformed_effect),
        0
    );
    probes.push(json!({
        "probe":"malformed_missing_disposition_twice",
        "python":{"single":"single _reconcile only checks is_error(response); a non-error response missing disposition is still recorded as settled","fair":"_fair_settle_response rejects missing/invalid disposition with HostContractError before settlement"},
        "rust_post_w22":{"stop":"InvariantViolation","settlement_markers":0,"settle_rpc_count":malformed.settle_count,"operations":["ReadEffect","Settle"],"recovery_command_not_reached":true}
    }));

    let domain_effect = effect_id(0x8b04);
    let domain_response = ResponsePlan::json(
        json!({"v":1,"error":{"v":1,"code":"w8b_domain_error","message":"scripted domain error","retryable":false}}).to_string(),
    );
    let domain = run_recovery_probe_rounds(
        "token-w8b-domain-error-twice",
        &domain_effect,
        |path| seed_finished(path, &domain_effect, true),
        vec![domain_response.clone(), domain_response],
    );
    assert_eq!(
        domain.operations,
        vec![Operation::ReadEffect, Operation::Settle]
    );
    assert_eq!(domain.rounds.len(), 1);
    assert_eq!(domain.rounds[0].stop.as_deref(), Some("DbFailure"));
    assert!(domain.rounds[0].debt.contains(&domain_effect));
    assert_eq!(domain.settle_count, 1);
    assert!(domain.keys.is_empty());
    assert_eq!(settlement_marker_count(&domain.rows, &domain_effect), 0);
    probes.push(json!({
        "probe":"fair_domain_error_twice",
        "python":{"fair":"_fair_envelope raises HostDBError for a well-formed non-receipt/stale error, so Python does not silently continue","single":"single _reconcile sees is_error(response) and continues without settlement"},
        "rust_post_w22":{"stop":"DbFailure","settlement_markers":0,"settle_rpc_count":domain.settle_count,"operations":["ReadEffect","Settle"],"recovery_command_not_reached":true}
    }));

    let loose_effect = effect_id(0x8b05);
    let missing_id = ResponsePlan::json(
        json!({"v":1,"disposition":"committed","emitted":[],"revision":0}).to_string(),
    );
    let loose = run_recovery_probe_rounds(
        "token-w8b-fair-malformed-committed-missing-effect-id",
        &loose_effect,
        |path| seed_finished(path, &loose_effect, true),
        vec![missing_id],
    );
    assert_eq!(
        loose.operations,
        vec![Operation::ReadEffect, Operation::Settle]
    );
    assert_eq!(loose.rounds.len(), 1);
    assert_eq!(loose.rounds[0].stop.as_deref(), Some("InvariantViolation"));
    assert!(loose.rounds[0].debt.contains(&loose_effect));
    assert!(loose.keys.is_empty());
    assert_eq!(settlement_marker_count(&loose.rows, &loose_effect), 0);
    probes.push(json!({
        "probe":"fair_malformed_committed_missing_effect_id",
        "python":{"fair":"raises HostContractError because effect_id is required when supplied shape is validated; no settlement marker is recorded"},
        "rust_post_w22":{"stop":"InvariantViolation","settlement_markers":0,"operations":["ReadEffect","Settle"],"recovery_command_not_reached":true},
        "classification":"W22 repaired the prior opposite-direction divergence; malformed committed responses fail closed without settlement"
    }));

    let rows = vec![
        row_status(
            &ledger_case("TOKEN", "single", "settle_replay"),
            "evidence_only_unbound",
            json!({"probe":"strict_replay_twice","post_w22_behavior":"Python single/fair and repaired Rust all accept valid replay and record settlement once","stale_waiver_premise":"the former OD-8 premise that Rust is stricter for replay is no longer true","not_closed":"W22 is scoped to the fair rows; the single row is left for W21 re-evaluation","signoff":od8}),
        ),
        row_status(
            &ledger_case("TOKEN", "single", "malformed_response"),
            "evidence_only_unbound",
            json!({"probe":"malformed_missing_disposition_twice","post_w22_behavior":"single Python records a non-error malformed response, while repaired Rust fails closed with InvariantViolation and no marker","waiver_reevaluation":"the old combined OD-8 waiver cannot be reused silently because replay converged while malformed remains stricter in a different fail-closed form","not_closed":"no waiver closure is asserted here","signoff":od8}),
        ),
        row_status(
            &ledger_case("TOKEN", "fair", "domain_error"),
            "evidence_only_unbound",
            json!({"probe":"fair_domain_error_twice","post_w22_behavior":"repaired Rust fails closed with DbFailure and no marker, matching fair Python's non-silent error path","not_closed":"W22 did not bind this separate row; W21 must reconcile it against final owner.rs","signoff":od8}),
        ),
        row_status(
            &ledger_case("TOKEN", "fair", "settle_replay"),
            "evidence_only_unbound",
            json!({"probe":"strict_replay_twice","post_w22_behavior":"repaired Rust accepts valid replay and records settlement once, matching fair Python","ordinary_closure_evidence":"bindings_token_repair binds the separate W22 public-ingress probe; this historical table remains evidence-only","signoff":od8}),
        ),
        row_status(
            &ledger_case("TOKEN", "fair", "malformed_response"),
            "evidence_only_unbound",
            json!({"probes":["malformed_missing_disposition_twice","fair_malformed_committed_missing_effect_id"],"post_w22_behavior":"repaired Rust rejects malformed classes before recovery and records no settlement, matching fair Python","ordinary_closure_evidence":"bindings_token_repair binds the separate W22 negative matrix; this historical table remains evidence-only","signoff":od8}),
        ),
    ];

    emit(
        W8B_TOKEN_TEST,
        json!({
            "w8b_token_rows":rows,
            "probes":probes,
            "owner_signoff":od8,
            "od8_waiver_reevaluation":"W22 invalidates the replay half of the old stricter-Rust premise; malformed single-entry behavior still diverges in the stricter direction and must be re-evaluated explicitly rather than closed silently",
            "frozen_settle_contract_liveness_check":{"read_only":true,"citation":"v24/sql/30_advance.sql:274-279","result":"same-receipt terminal retry is a replay response; repaired Rust accepts it and completes settlement once"}
        }),
    );
}

fn c2_w8b_settlement_marker_duplicate_public_recovery_probe() {
    let effect = effect_id(0x8b10);
    let root = scratch("token-w8b-marker-public-recovery");
    let journal = journal_path(&root);
    seed_finished(&journal, &effect, true);
    let request = model_request();
    let claim = claim_json(1, 1, OWNER);
    append_normal_settlement(&journal, &effect, &request, &claim, "first");
    append_normal_settlement(
        &journal,
        &effect,
        &request,
        &claim,
        "duplicate-public-append",
    );
    assert_eq!(settlement_marker_count(&journal_rows(&journal), &effect), 2);

    let mut script = Script::new().with_server_micros(0);
    script.push(Operation::Recover, Script::recovery_empty(SCOPE));
    let (observation, validation) = run(async {
        let fake = FakePg::start(script).expect("w8b marker fake start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w8b marker recovery");
        assert!(pump.core().debt_ids().is_empty());
        (fake.observation(), validation)
    });
    let operations = operation_sequence(&observation);
    assert_eq!(operations, vec![Operation::Recover]);
    assert_eq!(validation.commands.decimal(), "1");
    let rows = journal_rows(&journal);
    assert_eq!(settlement_marker_count(&rows, &effect), 2);
    cleanup(&root);

    emit(
        W8B_MARKER_TEST,
        json!({
            "settlement_marker_rows":[
                row_status(&ledger_case("TOKEN", "single", "settlement_marker_duplicate"), "evidence_only_unbound", json!({"public_append_observation":"two valid settlement_committed records can be appended through HostJournal::append; this bypasses owner reconciliation and is not used as proof of the Python guard","public_recovery_observation":"journal pending_settlements excludes the effect before recovery, so the public recovery path issues zero ReadEffect and zero Settle operations","python_guard":"v24/host/worker.py:_record_settlement checks journal.has('settlement_committed', effect_id) before append","guard_arm_not_reached":"no constructible same-run owner ingress was found; rows remain owner-decision evidence"})),
                row_status(&ledger_case("TOKEN", "fair", "settlement_marker_duplicate"), "evidence_only_unbound", json!({"same_shared_spine_evidence":"public recovery filter witnessed; Python guard arm not witnessed","owner_decision_required":true}))
            ],
            "observed":{"operations":["Recover"],"read_effect_count":operation_count(&observation,Operation::ReadEffect),"settle_count":operation_count(&observation,Operation::Settle),"settlement_markers_after_duplicate_public_append":2,"recovery_commands":validation.commands.decimal()},
            "not_closure":"the probe witnesses journal filtering/idempotence only; it does not close _record_settlement's duplicate-marker guard arm"
        }),
    );
}

fn c2_w8b_error_dynamic_exception_reachability_table() {
    let build_effect = effect_id(0x8b20);
    let build = assert_malformed_build_control(&build_effect);
    let interpret_effect = effect_id(0x8b21);
    let interpret = assert_malformed_interpret_control(&interpret_effect);

    let rows = vec![
        row_status(
            &ledger_case("ERROR", "single", "build_unknown_presend"),
            "evidence_only_no_ingress",
            json!({"runtime_control":build,"python_exact_expression":"v24/host/deepseek.py build validates reserve tokens with isinstance/int/bool checks and raises AdapterFailure('build','reserve_zero') before send","result":"raw production-shaped JSON ingress with reserve.tokens=true is classified as controlled build failure, not an unknown dynamic exception","shared_fair_replay":"same owner result is evidence for the fair row but neither row is closed"}),
        ),
        row_status(
            &ledger_case("ERROR", "single", "send_ValueError"),
            "evidence_only_no_ingress",
            json!({"python_exact_expression":"v24/host/deepseek.py send serializes _canonical(prepared.body) inside send, but build has already canonicalized the same body while constructing PreparedCall and no owner path mutates it before send","rust_boundary":"Rust request_bytes are produced during provider build; there is no later serialization stage where a ValueError-equivalent can arise","production_ingress":"PostgreSQL/jsonb and canonical journal ingress cannot carry NaN/infinity or noncanonical Python objects needed for that exception","not_closed":true}),
        ),
        row_status(
            &ledger_case("ERROR", "single", "interpret_ValueError"),
            "evidence_only_controlled_unknown_not_exception",
            json!({"runtime_control":interpret,"python_exact_expression":"v24/host/deepseek.py interpret checks usage value types and returns outcome unknown/usage_invalid instead of raising ValueError","result":"raw provider bytes carrying JSON true for completion_tokens reach interpretation and settle unknown/usage_invalid exactly; no dynamic exception escapes","shared_fair_replay":"same owner result is evidence for the fair row but neither row is closed"}),
        ),
        row_status(
            &ledger_case("ERROR", "single", "bad_return"),
            "evidence_only_type_boundary_no_public_injection",
            json!({"python_exact_expression":"v24/host/deepseek.py interpret returns dict; worker treats non-dict/invalid shaped return as bad dynamic behavior only in Python","rust_boundary":"provider interpret returns a typed ProviderOutcome enum; FakeTransport cannot return a malformed typed outcome","not_closed":"no public/gate-fake ingress exists in the authorized file scope"}),
        ),
        row_status(
            &ledger_case("ERROR", "single", "task_panic"),
            "closed_by_od5_behavioral_test",
            json!({"required_test":TEST_ERROR_FLOW,"rust_mapping":"v25/rust/crates/pump/src/plugins/model.rs:65-68 maps spawn_blocking JoinError panic to execution_panic and lines 72-92 catch interpret panic","owner_signoff":"OD-5 gate-fake seam approved","not_closed_here":"W8b itself predates the seam and does not count as independent closure evidence"}),
        ),
        row_status(
            &ledger_case("ERROR", "single", "late_duplicate_facts"),
            "closed_by_od5_behavioral_test",
            json!({"required_test":TEST_ERROR_FLOW,"owner_signoff":"OD-5 gate-fake seam approved","not_closed_here":"W8b itself predates the seam and does not count as independent closure evidence"}),
        ),
    ];

    emit(
        W8B_ERROR_TEST,
        json!({
            "error_rows":rows,
            "runtime_probes":{"build_malformed_reserve_bool":build,"interpret_usage_bool":interpret},
            "python_inspection":{
                "build":"v24/host/deepseek.py:223-224 reserve validation raises classified AdapterFailure; worker _prepare_model converts AdapterFailure to controlled no-HTTP failure",
                "send":"v24/host/deepseek.py:417 re-canonicalizes an already immutable body; no production mutation/ingress was found",
                "interpret":"v24/host/deepseek.py:461-469 usage type failures return unknown/usage_invalid rather than raising ValueError"
            },
            "fake_boundary":"provider bytes use the gate-fake child transport; no network/provider socket is used"
        }),
    );
}

fn c2_w8b_zz_stability_residual_probes_20_repetitions() {
    let mut failures = Vec::new();
    for repetition in 0..20 {
        let label = format!("w8b-stability-{repetition}");
        let replay_effect = effect_id(0x8c00 + repetition);
        let response = strict_settle_json(&replay_effect, "replay");
        let recovery = std::panic::catch_unwind(|| {
            let capture = run_recovery_probe_rounds(
                &format!("{label}-replay"),
                &replay_effect,
                |path| seed_finished(path, &replay_effect, true),
                vec![response.clone()],
            );
            assert_multi_round_shape(&capture, 1);
            assert_eq!(settlement_marker_count(&capture.rows, &replay_effect), 1);
        });
        if recovery.is_err() {
            failures.push(json!({"repetition":repetition,"probe":"replay_recovery"}));
        }
        let build_effect = effect_id(0x8c20 + repetition);
        if std::panic::catch_unwind(|| {
            assert_malformed_build_control(&build_effect);
        })
        .is_err()
        {
            failures.push(json!({"repetition":repetition,"probe":"build_malformed_reserve_bool"}));
        }
        let interpret_effect = effect_id(0x8c40 + repetition);
        if std::panic::catch_unwind(|| {
            assert_malformed_interpret_control(&interpret_effect);
        })
        .is_err()
        {
            failures.push(json!({"repetition":repetition,"probe":"interpret_usage_bool"}));
        }
    }
    emit(
        W8B_STABILITY_TEST,
        json!({"stability":{"repetitions":20,"probes_per_repetition":3,"total_runs":60,"zero_outcome_flips":failures.is_empty(),"failures":failures,"scope":"deterministic FakePg/public-recovery, malformed no-IO build, and gate-fake provider-byte interpretation controls"}}),
    );
    assert!(
        failures.is_empty(),
        "W8b stability outcome flips: {failures:?}"
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w8",
        TEST_TOKEN_TABLE,
        "c2_spine::cases_w8::c2_w8_token_reconcile_decision_table_exact_named_conditions",
        c2_w8_token_reconcile_decision_table_exact_named_conditions,
    ),
    crate::evidence::Case::new(
        "w8",
        TEST_TOKEN_RECOVERY,
        "c2_spine::cases_w8::c2_w8_token_reconcile_owner_flow_and_settle_response_table",
        c2_w8_token_reconcile_owner_flow_and_settle_response_table,
    ),
    crate::evidence::Case::new(
        "w8",
        TEST_ERROR_FLOW,
        "c2_spine::cases_w8::c2_w8_error_owner_flow_classification_and_stop_table",
        c2_w8_error_owner_flow_classification_and_stop_table,
    ),
    crate::evidence::Case::new(
        "w8",
        W8B_TOKEN_TEST,
        "c2_spine::cases_w8::c2_w8b_token_settle_response_waiver_and_divergence_table",
        c2_w8b_token_settle_response_waiver_and_divergence_table,
    ),
    crate::evidence::Case::new(
        "w8",
        W8B_MARKER_TEST,
        "c2_spine::cases_w8::c2_w8b_settlement_marker_duplicate_public_recovery_probe",
        c2_w8b_settlement_marker_duplicate_public_recovery_probe,
    ),
    crate::evidence::Case::new(
        "w8",
        W8B_ERROR_TEST,
        "c2_spine::cases_w8::c2_w8b_error_dynamic_exception_reachability_table",
        c2_w8b_error_dynamic_exception_reachability_table,
    ),
    crate::evidence::Case::new(
        "w8",
        W8B_STABILITY_TEST,
        "c2_spine::cases_w8::c2_w8b_zz_stability_residual_probes_20_repetitions",
        c2_w8b_zz_stability_residual_probes_20_repetitions,
    ),
];
