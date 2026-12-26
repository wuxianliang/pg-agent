#![allow(dead_code)]

//! W6 resume and reconcile-orphan coverage packet.
//! Single/fair rows are shared-spine logical replays only; no C3 fair scheduler
//! is claimed.  Rows that expose missing Rust behavior are recorded as evidence
//! but deliberately left unbound in bindings_w6.rs.

use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Duration;

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::{Admission, OwnerEpoch, gate as clock_gate};
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump, ResourceKind,
};
use pg_agent_pump::journal::{HostJournal, JournalText};
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use pg_agent_pump::worker::{RecoveryValidation, journal_recovery_sets};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w6-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const OTHER_SCOPE: &str = "00000000-0000-0000-0000-000000000002";
const RUN: &str = "00000000-0000-0000-0000-0000000000aa";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const LEASE_PAST: &str = "1999-12-31T23:59:59+00:00";
const DIGEST_ZERO: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const RECOVERY_NONCE: u32 = 0x0000_0042;
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w6","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w6-ok","reasoning_content":"w6 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_CLOCK_JOURNAL: &str = "c2_w6_resume_clock_and_journal_eligibility_table";
const TEST_RESUME_SCAN: &str = "c2_w6_resume_recover_prepared_scan_table";
const TEST_RESUME_FLOW: &str = "c2_w6_resume_owner_flow_ready_and_replacement_token";
const TEST_ORPHAN: &str = "c2_w6_orphan_state_and_recovery_db_table";
const TEST_RESUME_PROBES: &str = "c2_w6b_resume_host_only_and_digest_characterization";
const TEST_ORPHAN_PROBES: &str =
    "c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization";
const TEST_W16_RESIDUALS: &str = "c2_w16_od3_fail_closed_residuals_and_boundary_inventory";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w6 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w6-evidence"));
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
    crate::support::scratch("w6", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w6 json encode"),
        PythonPolicy::default(),
    )
    .expect("w6 python json")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    hex(&Sha256::digest(
        py_json(request)
            .canonical_bytes()
            .expect("w6 request canonical"),
    ))
}

fn token() -> ClaimToken {
    ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("w6 claim token")
}

fn claim_json(attempt: u64, fence: u64) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":OWNER})
}

fn effect_id(serial: usize) -> String {
    format!("00000000-0000-0000-0000-00000000{serial:04x}")
}

fn valid_start_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[
            {"role":"system","content":"w6 system seed"},
            {"role":"user","content":"w6 user seed"}
        ]},
        "reserve":{"tokens":10000}
    })
}

fn simple_request() -> Value {
    json!({"action":"w6-fixture"})
}

fn effect_response(
    effect: &str,
    scope: &str,
    kind: &str,
    status: &str,
    lease_until: &str,
    request: &Value,
    replay_policy: &str,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":RUN,
                "scope_id":scope,
                "kind":kind,
                "status":status,
                "attempt_no":1,
                "fence":1,
                "claim_owner":OWNER,
                "lease_until":lease_until,
                "request":request,
                "replay_policy":replay_policy,
                "outcome":null
            }
        })
        .to_string(),
    )
}

fn terminal_effect_response(
    effect: &str,
    scope: &str,
    status: &str,
    request: &Value,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "effect":{
                "effect_id":effect,
                "run_id":RUN,
                "scope_id":scope,
                "kind":"model_call",
                "status":status,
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

fn host_payload(kind: &str, request: &Value, claim: &Value) -> Value {
    json!({"kind":kind,"request":request,"claim":claim})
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
    kind: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    let payload = if kind == "model_call" {
        model_prepare_payload(request, claim)
    } else {
        host_payload(kind, request, claim)
    };
    journal
        .append(
            "effect_prepared",
            effect,
            digest,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w6 seed effect_prepared");
}

fn append_start(
    journal: &mut HostJournal,
    effect: &str,
    kind: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    let mut payload = host_payload(kind, request, claim);
    if kind == "model_call" {
        payload
            .as_object_mut()
            .expect("w6 model start payload")
            .insert("prepared".into(), json!({}));
    }
    journal
        .append(
            "dispatch_started",
            effect,
            digest,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w6 seed dispatch_started");
}

fn append_compatible(
    journal: &mut HostJournal,
    event: &str,
    effect: &str,
    payload: Value,
    claim: &Value,
) {
    pg_agent_pump::journal::gate::append_compatible(
        journal,
        event,
        effect,
        DIGEST_ZERO,
        &py_json(&payload),
        Some(RUN),
        Some(&py_json(claim)),
    )
    .expect("w6 compatible journal seed");
}

fn seed_prepare(
    path: &Path,
    effect: &str,
    kind: &str,
    request: &Value,
    claim: &Value,
    digest: &str,
) {
    let mut journal = HostJournal::open(path).expect("w6 seed journal open");
    append_prepare(&mut journal, effect, kind, request, claim, digest);
    journal.close().expect("w6 seed journal close");
}

fn seed_started(path: &Path, effect: &str) {
    let request = simple_request();
    let claim = claim_json(1, 1);
    let mut journal = HostJournal::open(path).expect("w6 orphan seed open");
    append_start(
        &mut journal,
        effect,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    journal.close().expect("w6 orphan seed close");
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w6 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w6 journal json"))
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

fn payload_for(rows: &[Value], effect: &str, event: &str) -> Value {
    rows_for_effect(rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some(event))
        .and_then(|row| row.get("payload").cloned())
        .unwrap_or_else(|| panic!("missing journal payload {event} for {effect}"))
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

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w6");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w6 fake pg connect");
    let journal = HostJournal::open(journal).expect("w6 journal open");
    Pump::try_new_with_recovery_nonce(
        db,
        journal,
        model,
        None,
        PythonPolicy::default(),
        Some(RECOVERY_NONCE),
    )
    .expect("w6 pump connect")
}

struct RecoveryCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    validation: RecoveryValidation,
    stats: RoundStats,
    debt: BTreeSet<String>,
    keys: Vec<String>,
    read_effects: Vec<String>,
}

fn run_recovery_with_seed(
    label: &str,
    seed: impl FnOnce(&Path),
    read_responses: Vec<ResponsePlan>,
    recovery: ResponsePlan,
) -> RecoveryCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    seed(&journal);
    let mut script = Script::new().with_server_micros(0);
    for response in read_responses {
        script.push(Operation::ReadEffect, response);
    }
    script.push(Operation::Recover, recovery);
    let (observation, validation, stats, debt) = run(async {
        let fake = FakePg::start(script).expect("w6 fake start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w6 recover_once");
        let stats = pump.core().stats().clone();
        let debt = pump.core().debt_ids().clone();
        drop(pump);
        (fake.observation(), validation, stats, debt)
    });
    let rows = journal_rows(&journal);
    let operations = operation_sequence(&observation);
    let keys = recovery_keys(&observation);
    let read_effects = observation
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
        .collect();
    cleanup(&root);
    RecoveryCapture {
        rows,
        operations,
        validation,
        stats,
        debt,
        keys,
        read_effects,
    }
}

fn assert_recovery_order_and_key(capture: &RecoveryCapture) {
    assert_eq!(capture.operations.last(), Some(&Operation::Recover));
    assert_eq!(
        capture.keys,
        vec![format!("c2-recovery:{SCOPE}:1:{RECOVERY_NONCE:08x}")]
    );
    assert_eq!(capture.validation.commands.decimal(), "1");
}

fn c2_w6_resume_clock_and_journal_eligibility_table() {
    let mut rows = Vec::new();
    let epoch = OwnerEpoch::new();
    let claim = token();
    let mut clock_details = Vec::new();
    for (variant, remaining, required, expected) in [
        ("remaining_minus1", 5999, 6000, false),
        ("remaining_equal", 6000, 6000, false),
        ("remaining_plus1", 6001, 6000, true),
    ] {
        let (sample, now) = clock_gate::sample(
            epoch.clone(),
            "w6-resume-clock".to_owned(),
            claim.clone(),
            remaining * 1000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("w6 clock sample");
        let actual = sample
            .allows(
                &epoch,
                "w6-resume-clock",
                &claim,
                now,
                Admission::Resume,
                required,
            )
            .expect("w6 resume admission");
        assert_eq!(actual, expected);
        clock_details.push(json!({"variant":variant,"remaining_ms":remaining,"required_ms":required,"admit":actual,"operator":"strict_remaining_greater_than_required"}));
        for entry in ENTRY_MODES {
            rows.push(row_status(
                &ledger_case("RESUME", entry, variant),
                "behaviorally_proven_clock_level",
                json!({"remaining_ms":remaining,"required_ms":required,"admit":actual,"owner_flow_exact_timing_claimed":false,"shared_spine_entry_replay":entry}),
            ));
        }
    }

    let mut nonmodel = Vec::new();
    for remaining in [-1, 0, 1] {
        let (sample, now) = clock_gate::sample(
            epoch.clone(),
            "w6-nonmodel-zero".to_owned(),
            claim.clone(),
            remaining * 1000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("w6 nonmodel clock sample");
        let actual = sample
            .allows(
                &epoch,
                "w6-nonmodel-zero",
                &claim,
                now,
                Admission::Resume,
                0,
            )
            .expect("w6 nonmodel admission");
        assert_eq!(actual, remaining > 0);
        nonmodel.push(json!({"remaining_ms":remaining,"required_ms":0,"admit":actual}));
    }
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "nonmodel_zero"),
            "behaviorally_proven_clock_level",
            json!({"required_ms":0,"signed_remaining_rows":nonmodel,"strict_zero_boundary":true,"shared_spine_entry_replay":entry}),
        ));
    }

    let root = scratch("journal-eligibility");
    let journal_file = journal_path(&root);
    let request = simple_request();
    let claim_value = claim_json(1, 1);
    let finished = effect_id(0x101);
    let settled = effect_id(0x102);
    let live = effect_id(0x103);
    let unfinished = effect_id(0x104);
    let mut journal = HostJournal::open(&journal_file).expect("w6 eligibility journal");
    append_prepare(
        &mut journal,
        &finished,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    append_start(
        &mut journal,
        &finished,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    append_compatible(
        &mut journal,
        "dispatch_finished",
        &finished,
        json!({"kind":"host_prepare","request":request,"claim":claim_value,"outcome":{"class":"success","body":{"kind":"host_prepare","result":{"v":1}}},"resource_result":{"v":1},"reason":"seeded"}),
        &claim_value,
    );
    append_prepare(
        &mut journal,
        &settled,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    append_compatible(
        &mut journal,
        "settlement_committed",
        &settled,
        json!({"conflict":true,"reason":"database_terminal_no_dispatch"}),
        &claim_value,
    );
    append_prepare(
        &mut journal,
        &unfinished,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    append_start(
        &mut journal,
        &unfinished,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    append_prepare(
        &mut journal,
        &live,
        "host_prepare",
        &request,
        &claim_value,
        DIGEST_ZERO,
    );
    let sets = journal_recovery_sets(&journal);
    assert_eq!(sets.prepared_without_dispatch, vec![live.clone()]);
    assert_eq!(sets.unfinished_dispatches, vec![unfinished.clone()]);
    assert_eq!(sets.pending_settlements, vec![finished.clone()]);
    journal.close().expect("w6 eligibility close");

    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "already_finished"),
            "behaviorally_proven_journal_query",
            json!({"prepared_without_dispatch":sets.prepared_without_dispatch,"unfinished_control":sets.unfinished_dispatches,"excluded_effect":finished,"shared_spine_entry_replay":entry}),
        ));
        rows.push(row_status(
            &ledger_case("RESUME", entry, "already_settled"),
            "behaviorally_proven_journal_query",
            json!({"prepared_without_dispatch":sets.prepared_without_dispatch,"excluded_effect":settled,"shared_spine_entry_replay":entry}),
        ));
    }
    cleanup(&root);

    rows.push(unbound_row(
        "RESUME",
        "digest_mismatch",
        "OD-3 repaired the shared-spine digest check, but the ledger case remains owner-ruling scope rather than ordinary exact coverage because the legacy single Python path lacks the check",
    ));
    rows.push(unbound_row(
        "RESUME",
        "prepared_missing",
        "prepared_without_dispatch is derived from effect_prepared records, so a scanned id with a missing prepared record is not constructible through the immutable journal API",
    ));

    emit(
        TEST_CLOCK_JOURNAL,
        json!({
            "resume_rows":rows,
            "clock_rows":clock_details,
            "clock_boundary_note":"pure clock equality evidence only; no owner-flow exact timing is claimed",
            "journal_query_note":"the production frozen HostJournal recovery queries are reused directly",
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:889:If","run_label":"clock-table","observed":"strict remaining_ms > required_ms at minus1/equal/plus1 and signed nonmodel zero"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_prepared:596:If","run_label":"clock-table","observed":"same strict boundary replayed for merged-spine fair input"}
            ]
        }),
    );
}

fn c2_w6_resume_recover_prepared_scan_table() {
    let mut rows = Vec::new();
    let request = valid_start_request();
    let digest = request_digest(&request);
    let claim = claim_json(1, 1);

    let empty = run_recovery_with_seed(
        "resume-empty",
        |_| {},
        vec![],
        Script::recovery_empty(SCOPE),
    );
    assert!(empty.read_effects.is_empty());
    assert!(empty.rows.is_empty());
    assert!(empty.debt.is_empty());
    assert_recovery_order_and_key(&empty);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "empty"),
            "behaviorally_proven",
            json!({"read_effect_count":0,"journal_rows":0,"recovery_key":empty.keys[0],"shared_spine_entry_replay":entry}),
        ));
    }

    let other = effect_id(0x201);
    let capture = run_recovery_with_seed(
        "resume-scope-other",
        |path| seed_prepare(path, &other, "model_call", &request, &claim, &digest),
        vec![terminal_effect_response(
            &other,
            OTHER_SCOPE,
            "claimed",
            &request,
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture.read_effects, vec![other.clone()]);
    assert_eq!(
        event_types_for(&capture.rows, &other),
        vec!["effect_prepared"]
    );
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "scope_other"),
            "behaviorally_proven",
            json!({"read_effect_count":1,"settlement_rows":0,"scope_filtered":true,"shared_spine_entry_replay":entry}),
        ));
    }

    let terminal = effect_id(0x202);
    let capture = run_recovery_with_seed(
        "resume-terminal",
        |path| seed_prepare(path, &terminal, "model_call", &request, &claim, &digest),
        vec![terminal_effect_response(
            &terminal,
            SCOPE,
            "succeeded",
            &request,
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture.read_effects, vec![terminal.clone()]);
    assert_eq!(
        event_types_for(&capture.rows, &terminal),
        vec!["effect_prepared", "settlement_committed"]
    );
    let settlement = payload_for(&capture.rows, &terminal, "settlement_committed");
    assert_eq!(settlement["conflict"], json!(true));
    assert_eq!(settlement["reason"], json!("database_terminal_no_dispatch"));
    assert_eq!(
        operation_count_sql(&capture.operations, Operation::Settle),
        0
    );
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "terminal"),
            "behaviorally_proven",
            json!({"conflict_reason":"database_terminal_no_dispatch","settle_rpc_count":0,"journal_events":["effect_prepared","settlement_committed"],"shared_spine_entry_replay":entry}),
        ));
    }

    let reader = effect_id(0x203);
    let capture = run_recovery_with_seed(
        "resume-reader-error",
        |path| seed_prepare(path, &reader, "model_call", &request, &claim, &digest),
        vec![ResponsePlan::json(
            json!({"v":1,"error":{"code":"reader_domain"}}).to_string(),
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture.read_effects, vec![reader.clone()]);
    assert_eq!(
        event_types_for(&capture.rows, &reader),
        vec!["effect_prepared"]
    );
    assert_recovery_order_and_key(&capture);

    emit(
        TEST_RESUME_SCAN,
        json!({
            "resume_rows":rows,
            "reader_error_evidence":{"effect":reader,"outcome":"scan_skipped_and_recovery_still_committed"},
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:858:If","run_label":"resume-reader-error","observed":"reader error skips candidate and recovery commits"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:861:If","run_label":"resume-scope-other","observed":"other-scope candidate skipped"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:868:If","run_label":"resume-terminal","observed":"terminal database state enters terminal reconciliation path"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:870:If","run_label":"resume-terminal","observed":"existing prepared record causes database_terminal_no_dispatch conflict journal append"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_prepared:575:If","run_label":"resume-scope-other","observed":"merged-spine scope skip"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_prepared:579:If","run_label":"resume-terminal","observed":"merged-spine terminal path"}
            ],
            "operation_order_note":"journal reconciliation reads precede the single command_recover RPC; recovery keys use scoped per-owner nonce sequence 1",
            "unconstructible":[{"digest_mismatch":"shared-spine OD-3 regression control lives in the owner-flow probe; the scan table itself does not exercise claim_and_reread"},{"prepared_missing":"journal query cannot produce a scanned id without a prepared record"}]
        }),
    );
}

fn operation_count_sql(operations: &[Operation], wanted: Operation) -> usize {
    operations
        .iter()
        .filter(|operation| **operation == wanted)
        .count()
}

fn empty_pins_page() -> ResponsePlan {
    ResponsePlan::json(
        json!({"v":1,"items":[],"limit":64,"has_more":false,"next_cursor":null}).to_string(),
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
        secret: Some(Secret::new("c2-w6-test-secret")),
        priced_at: At::Naive,
    }
}

fn claimed_effect_row(effect: &str, request: &Value, attempt: u64, fence: u64) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":RUN,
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
}

fn model_flow_script(effect: &str, request: &Value, attempt: u64, fence: u64) -> Script {
    let row = claimed_effect_row(effect, request, attempt, fence).to_string();
    Script::new()
        .with_server_micros(0)
        .on(
            Operation::Claim,
            Script::claim_success(OWNER, attempt, fence),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, empty_pins_page())
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        )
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
        .expect("w6 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w6 unexpected claim conflict"),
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

struct ModelFlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    transport_calls: usize,
    settle_bodies: Vec<String>,
}

fn run_model_resume_flow(
    label: &str,
    effect: &str,
    seed_attempt: u64,
    seed_fence: u64,
    current_attempt: u64,
    current_fence: u64,
) -> ModelFlowCapture {
    run_model_resume_flow_with_digest(
        label,
        effect,
        seed_attempt,
        seed_fence,
        current_attempt,
        current_fence,
        None,
    )
}

fn run_model_resume_flow_with_digest(
    label: &str,
    effect: &str,
    seed_attempt: u64,
    seed_fence: u64,
    current_attempt: u64,
    current_fence: u64,
    seed_digest: Option<&str>,
) -> ModelFlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = valid_start_request();
    let correct_digest = request_digest(&request);
    let digest = seed_digest.unwrap_or(&correct_digest);
    seed_prepare(
        &journal,
        effect,
        "model_call",
        &request,
        &claim_json(seed_attempt, seed_fence),
        digest,
    );
    let script = model_flow_script(effect, &request, current_attempt, current_fence);
    let (observation, stats) = run(async {
        let fake = FakePg::start(script).expect("w6 flow fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, claimed) = claim_model(pump, effect).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w6 prepare");
        let idle = pump.run_prepared(prepared).await.expect("w6 run prepared");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats)
    });
    let settle_bodies = observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                operation: Operation::Settle,
                params,
                ..
            } => params.get(1).and_then(Option::as_deref).map(str::to_owned),
            _ => None,
        })
        .collect();
    let capture = ModelFlowCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        stats,
        transport_calls: child_dir_count(&transport_root),
        settle_bodies,
    };
    cleanup(&root);
    capture
}

struct DigestClaimCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    transport_calls: usize,
    outcome: String,
    stop_cause: Option<String>,
    stats: RoundStats,
    journal_sha256_before: String,
    journal_sha256_after: String,
}

fn run_digest_mismatch_claim_probe(
    label: &str,
    effect: &str,
    seed_digest: &str,
) -> DigestClaimCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = valid_start_request();
    seed_prepare(
        &journal,
        effect,
        "model_call",
        &request,
        &claim_json(1, 1),
        seed_digest,
    );
    let script = model_flow_script(effect, &request, 1, 1);
    let journal_sha256_before = crate::support::sha256_file(&journal);
    let (observation, outcome, stop_cause, stats) = run(async {
        let fake = FakePg::start(script).expect("w6 digest fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let result = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await;
        match result {
            Ok((pump, outcome)) => {
                let outcome = match outcome {
                    ClaimOutcome::Claimed(_) => "claimed",
                    ClaimOutcome::Conflict => "conflict",
                };
                let stats = pump.core().stats().clone();
                drop(pump);
                (fake.observation(), outcome.to_owned(), None, stats)
            }
            Err(stop) => (
                fake.observation(),
                "stopped".to_owned(),
                Some(format!("{:?}", stop.cause)),
                stop.partial_stats.as_ref().clone(),
            ),
        }
    });
    let journal_sha256_after = crate::support::sha256_file(&journal);
    let capture = DigestClaimCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        transport_calls: child_dir_count(&transport_root),
        outcome,
        stop_cause,
        stats,
        journal_sha256_before,
        journal_sha256_after,
    };
    cleanup(&root);
    capture
}

fn assert_model_resume_flow(capture: &ModelFlowCapture, effect: &str, attempt: u64, fence: u64) {
    assert_eq!(capture.transport_calls, 1, "exactly one provider execution");
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
    let events = event_types_for(&capture.rows, effect);
    assert_eq!(
        events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let started = rows_for_effect(&capture.rows, effect)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some("dispatch_started"))
        .expect("dispatch started row");
    assert_eq!(started["claim"]["attempt"], json!(attempt));
    assert_eq!(started["claim"]["fence"], json!(fence));
    assert_eq!(capture.settle_bodies.len(), 1);
    assert!(capture.settle_bodies[0].contains(&format!("\"attempt\":{attempt}")));
    assert!(capture.settle_bodies[0].contains(&format!("\"fence\":{fence}")));
    assert_eq!(capture.operations.last(), Some(&Operation::Settle));
}

fn c2_w6_resume_owner_flow_ready_and_replacement_token() {
    let mut rows = Vec::new();
    let ready = effect_id(0x301);
    let capture = run_model_resume_flow("resume-ready", &ready, 1, 1, 1, 1);
    assert_model_resume_flow(&capture, &ready, 1, 1);
    let prepared_count = event_types_for(&capture.rows, &ready)
        .into_iter()
        .filter(|event| event == "effect_prepared")
        .count();
    assert_eq!(
        prepared_count, 1,
        "durable prepared record is reused, not duplicated"
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "ready"),
            "behaviorally_proven_split_spine",
            json!({"provider_executions":1,"effect_prepared_count":1,"claim_token":{"attempt":1,"fence":1},"port_map":"split: Rust C2 claim_and_reread→prepare_effect→run_prepared resume spine only; automatic candidate selection/order is C3 scheduler input; C2 owns the journal query/resume spine, and no scan or scheduler equivalence is claimed","shared_spine_entry_replay":entry}),
        ));
    }

    let replacement = effect_id(0x302);
    let capture = run_model_resume_flow("resume-replacement", &replacement, 1, 1, 2, 2);
    assert_model_resume_flow(&capture, &replacement, 2, 2);
    let prepared = rows_for_effect(&capture.rows, &replacement)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some("effect_prepared"))
        .expect("prepared row");
    assert_eq!(prepared["claim"]["attempt"], json!(1));
    assert!(!capture.settle_bodies[0].contains("\"attempt\":1"));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "replacement_token"),
            "behaviorally_proven_split_spine",
            json!({"seeded_claim_attempt":1,"executed_claim_attempt":2,"old_token_settle_count":0,"provider_executions":1,"port_map":"split: Rust C2 resume spine executes under the reread replacement token; automatic candidate selection/order is C3 scheduler input; C2 owns the journal query/resume spine, and no scan or scheduler equivalence is claimed","shared_spine_entry_replay":entry}),
        ));
    }
    rows.push(unbound_row(
        "RESUME",
        "host_only_business",
        "the Rust owner API has no host_only resume scanner or HOST_KINDS filter; generic recovery does not implement that Python mode",
    ));
    emit(
        TEST_RESUME_FLOW,
        json!({
            "resume_rows":rows,
            "port_map":[
                {"python":"v24/host/worker.py:_resume_prepared:866-899","rust":"pg_agent_pump::dispatch::owner::Pump<Idle>::claim_and_reread/prepare_effect/run_prepared","basis":"split","note":"resume execution half only; automatic prepared-candidate selection/order is scheduler input outside C2, so no scan or scheduler equivalence is claimed"},
                {"python":"v24/host/worker.py:_fair_prepared:587-600","rust":"same shared owner spine with explicit ClaimSelection","basis":"split","note":"shared-spine logical replay only; no C3 fair scheduler, scan order, or candidate-selection equivalence is claimed"}
            ],
            "plan_boundary":[
                {"ref":"docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md:9","observed":"single/fair scheduler only supplies selection input; RR/cursor/streak/paging remain C3"},
                {"ref":"docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:485-489","observed":"scheduler only selects; worker supplies shared claim/prepare/execute/finish/reconcile/recover spine"}
            ],
            "prepared_claim_token_disclosure":{
                "machine_observation":"the replacement probe seeds effect_prepared claim attempt/fence 1/1, while the reread current token is 2/2; Rust reuses the durable prepared content and executes/settles under token 2/2",
                "python_branch_reference":"v24/host/worker.py:_resume_prepared:881 and _fair_prepared:592 require prepared.claim == current token and otherwise continue without executing",
                "binding_disposition":"those token-mismatch branch rows remain unbound as an unrepaired behavioral divergence; the split case binding covers only the explicit-selection Rust spine and does not claim Python scan/token-filter equivalence"
            }
        }),
    );
}

fn unsupported_kind_claim_probe() -> Value {
    let effect = effect_id(0x313);
    let root = scratch("resume-unsupported-kind");
    let journal_file = journal_path(&root);
    let request = simple_request();
    let claim = claim_json(1, 1);
    let mut journal = HostJournal::open(&journal_file).expect("w6 unsupported seed open");
    append_compatible(
        &mut journal,
        "effect_prepared",
        &effect,
        json!({"kind":"fiber_reconcile","request":request,"claim":claim}),
        &claim,
    );
    journal.close().expect("w6 unsupported seed close");
    let script = Script::new().with_server_micros(0).on(
        Operation::Claim,
        ResponsePlan::json(json!({"v":1,"error":{"code":"invalid_args","detail":{}}}).to_string()),
    );
    let (observation, outcome, stats) = run(async {
        let fake = FakePg::start(script).expect("w6 unsupported fake start");
        let pump = connect_owner(&fake, &journal_file, None).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.clone(),
                kind: EffectKind::Resource,
                adapter_timeout_s: None,
                resource_kind: Some(ResourceKind::HostPrepare),
            })
            .await
            .expect("w6 unsupported claim result");
        let outcome = match outcome {
            ClaimOutcome::Claimed(_) => "claimed",
            ClaimOutcome::Conflict => "conflict",
        };
        let stats = pump.core().stats().clone();
        drop(pump);
        (fake.observation(), outcome, stats)
    });
    let rows = journal_rows(&journal_file);
    let events = event_types_for(&rows, &effect);
    let operations = operation_sequence(&observation);
    cleanup(&root);
    json!({
        "effect":effect,
        "seeded_prepared_kind":"fiber_reconcile",
        "scripted_claim_error":"invalid_args",
        "outcome":outcome,
        "operations":operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
        "journal_events":events,
        "executed":stats.executed.decimal(),
        "settled":stats.settled.decimal(),
        "note":"fiber_reconcile is schema-known but non-claimable in the Python SQL contract; this probes only owner-level invalid_args claim-error→Conflict mapping, not kind dispatch or scheduler filtering"
    })
}

fn c2_w6b_resume_host_only_and_digest_characterization() {
    let mut rows = Vec::new();

    let host_business = effect_id(0x311);
    let capture = run_model_resume_flow("resume-host-only-business", &host_business, 1, 1, 1, 1);
    assert_model_resume_flow(&capture, &host_business, 1, 1);
    let host_events = event_types_for(&capture.rows, &host_business);
    let unsupported_probe = unsupported_kind_claim_probe();
    assert_eq!(unsupported_probe["outcome"], json!("conflict"));
    assert_eq!(unsupported_probe["operations"], json!(["Claim"]));
    assert_eq!(
        unsupported_probe["journal_events"],
        json!(["effect_prepared"])
    );
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "host_only_business"),
            "evidence_only_not_bound",
            json!({
                "python_required_behavior":"with host_only=true, model_call is business work and is skipped before claim/execute with zero additional durable side effects",
                "rust_probe_shape":"the Rust C2 API has no host_only scheduler input, so an explicitly selected prepared business effect was supplied to the spine; a schema-known unsupported kind was also probed through the realistic invalid_args claim shape",
                "rust_observed":{"provider_executions":capture.transport_calls,"journal_events":host_events,"settle_rpc_count":capture.settle_bodies.len()},
                "unsupported_kind_probe":unsupported_probe,
                "durable_side_effect_equality":false,
                "not_bound_reason":"Python skip and Rust explicit-selection execution do not have the same durable side effects; no product repair is implied because host-only candidate filtering is scheduler-side",
                "shared_spine_entry_replay":entry
            }),
        ));
    }

    let mismatch = effect_id(0x312);
    let correct = request_digest(&valid_start_request());
    assert_ne!(correct, DIGEST_ZERO);
    let capture = run_digest_mismatch_claim_probe("resume-digest-mismatch", &mismatch, DIGEST_ZERO);
    assert_eq!(capture.outcome, "stopped");
    assert_eq!(capture.stop_cause.as_deref(), Some("JournalCorrupt"));
    assert_eq!(
        capture.transport_calls, 0,
        "digest corruption stops before provider IO"
    );
    assert_eq!(
        capture.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect
        ]
    );
    assert_eq!(
        event_types_for(&capture.rows, &mismatch),
        vec!["effect_prepared"]
    );
    let prepared = rows_for_effect(&capture.rows, &mismatch)
        .into_iter()
        .find(|row| row.get("event_type").and_then(Value::as_str) == Some("effect_prepared"))
        .expect("digest mismatch prepared row");
    assert_eq!(prepared["request_digest"], json!(DIGEST_ZERO));
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RESUME", entry, "digest_mismatch"),
            "pass",
            json!({
                "python_required_behavior":"raise JournalCorrupt when the durable prepared request_digest differs from request_digest(effect[\"request\"])",
                "seeded_durable_digest":DIGEST_ZERO,
                "reread_request_digest":correct,
                "rust_observed":{"stop_cause":capture.stop_cause,"provider_executions":capture.transport_calls,"journal_events":event_types_for(&capture.rows, &mismatch),"ordered_db_operations":capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>()},
                "pre_repair_divergence":"W6b observed Rust reuse the mismatched durable prepared record and execute/settle once; that original divergence record is preserved in the OD-3 repair report",
                "repaired_behavior":"OD-3 target behavior is fail-closed JournalCorrupt before preparation reuse, journal writes, or provider IO; the legacy single Python path lacks this check, so closure remains for the owner-ruling/repair packet rather than an ordinary exact Python binding",
                "shared_spine_entry_replay":entry
            }),
        ));
    }

    emit(
        TEST_RESUME_PROBES,
        json!({
            "resume_rows":rows,
            "port_map":[
                {"python":"v24/host/worker.py:_resume_prepared:863-864","rust":"no Rust host_only scheduler input; explicit ClaimSelection spine probe","basis":"evidence_only_not_bound","note":"Python business skip and Rust execution differ in durable side effects"},
                {"python":"v24/host/worker.py:_fair_prepared:585-586 strict shared behavior; _resume_prepared:891-894 legacy single lacks compare","rust":"claim_and_reread fails closed JournalCorrupt before prepare_effect/run_prepared can reuse a mismatched record","basis":"pass_unbound_pending_owner_ruling_closure","note":"OD-3 product repair; original W6b divergence preserved in repair report"}
            ],
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_prepared:585:If","observed":"durable prepared digest DIGEST_ZERO differs from the reread request digest and the owner stops JournalCorrupt before reuse/provider/execution/settlement"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_prepared:586:Raise","observed":"the same probe witnesses the fail-closed journal-corruption arm with ordered DB operations [Claim, ReadEffect, ReadOther, ReadEffect] and no new journal row"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_resume_prepared:863:If","observed":"host_only remains scheduler input absent from Rust; explicitly selected business model execution is evidence only and is not bound"}
            ]
        }),
    );
}

struct W16ClaimCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    transport_calls: usize,
    outcome: String,
    stop_cause: Option<String>,
    stats: RoundStats,
}

fn w16_stats_json(stats: &RoundStats) -> Value {
    json!({
        "claimed":stats.claimed.decimal(),
        "executed":stats.executed.decimal(),
        "settled":stats.settled.decimal(),
        "skipped":stats.skipped.decimal(),
        "claim_conflicts":stats.claim_conflicts.decimal()
    })
}

fn run_w16_claim_probe(label: &str, effect: &str, script: Script) -> W16ClaimCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let (observation, outcome, stop_cause, stats) = run(async {
        let fake = FakePg::start(script).expect("w16 fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let result = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await;
        match result {
            Ok((pump, outcome)) => {
                let outcome = match outcome {
                    ClaimOutcome::Claimed(_) => "claimed",
                    ClaimOutcome::Conflict => "conflict",
                };
                let stats = pump.core().stats().clone();
                drop(pump);
                (fake.observation(), outcome.to_owned(), None, stats)
            }
            Err(stop) => (
                fake.observation(),
                "stopped".to_owned(),
                Some(format!("{:?}", stop.cause)),
                stop.partial_stats.as_ref().clone(),
            ),
        }
    });
    let capture = W16ClaimCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        transport_calls: child_dir_count(&transport_root),
        outcome,
        stop_cause,
        stats,
    };
    cleanup(&root);
    capture
}

fn run_w16_effect_id_mismatch_probe() -> (String, String, W16ClaimCapture) {
    let effect = effect_id(0x501);
    let response_effect = effect_id(0x502);
    let request = valid_start_request();
    let row = claimed_effect_row(&effect, &request, 1, 1).to_string();
    let mismatch_response = ResponsePlan::json(
        json!({
            "v":1,
            "disposition":"committed",
            "effect_id":response_effect,
            "emitted":[],
            "revision":0,
            "claim":claim_json(1,1)
        })
        .to_string(),
    );
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, mismatch_response)
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, empty_pins_page())
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(&effect, "succeeded"),
        );
    let capture = run_w16_claim_probe("w16-claim-effect-mismatch", &effect, script);
    (effect, response_effect, capture)
}

fn w16_prepared_missing_wire_control() -> (String, W16ClaimCapture) {
    let effect = effect_id(0x511);
    let request = valid_start_request();
    let script = model_flow_script(&effect, &request, 1, 1);
    let capture = run_w16_claim_probe("w16-prepared-missing-wire-control", &effect, script);
    (effect, capture)
}

fn w16_prepared_missing_journal_inventory() -> Value {
    let root = scratch("w16-prepared-missing-journal-inventory");
    let journal_file = journal_path(&root);
    let request = simple_request();
    let claim = claim_json(1, 1);
    let started_without_prepare = effect_id(0x512);
    let prepared_control = effect_id(0x513);
    let mut journal = HostJournal::open(&journal_file).expect("w16 inventory journal");
    let empty_sets = journal_recovery_sets(&journal);
    append_start(
        &mut journal,
        &started_without_prepare,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    let started_only_sets = journal_recovery_sets(&journal);
    append_prepare(
        &mut journal,
        &prepared_control,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    let prepared_visible_sets = journal_recovery_sets(&journal);
    let selected_ids = prepared_visible_sets.prepared_without_dispatch.clone();
    let every_selected_id_has_prepared_record = selected_ids.iter().all(|effect| {
        journal
            .last("effect_prepared", &JournalText::from_text(effect))
            .is_some()
    });
    append_start(
        &mut journal,
        &prepared_control,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    let started_prepared_sets = journal_recovery_sets(&journal);
    journal.close().expect("w16 inventory close");
    cleanup(&root);
    json!({
        "empty_sets":{
            "prepared_without_dispatch":empty_sets.prepared_without_dispatch,
            "unfinished_dispatches":empty_sets.unfinished_dispatches,
            "pending_settlements":empty_sets.pending_settlements
        },
        "started_without_prepare":started_without_prepare,
        "started_only_sets":{
            "prepared_without_dispatch":started_only_sets.prepared_without_dispatch,
            "unfinished_dispatches":started_only_sets.unfinished_dispatches,
            "pending_settlements":started_only_sets.pending_settlements
        },
        "prepared_control":prepared_control,
        "prepared_visible_sets":{
            "prepared_without_dispatch":prepared_visible_sets.prepared_without_dispatch,
            "unfinished_dispatches":prepared_visible_sets.unfinished_dispatches,
            "pending_settlements":prepared_visible_sets.pending_settlements
        },
        "every_selected_id_has_prepared_record":every_selected_id_has_prepared_record,
        "started_prepared_sets":{
            "prepared_without_dispatch":started_prepared_sets.prepared_without_dispatch,
            "unfinished_dispatches":started_prepared_sets.unfinished_dispatches,
            "pending_settlements":started_prepared_sets.pending_settlements
        }
    })
}

fn w16_inflight_state_reachability() -> Value {
    let effect = effect_id(0x521);
    let request = valid_start_request();
    let root = scratch("w16-inflight-reachability");
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let script = model_flow_script(&effect, &request, 1, 1);
    let (observation, events) = run(async {
        let fake = FakePg::start(script).expect("w16 inflight fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.clone(),
                kind: EffectKind::Model,
                adapter_timeout_s: Some(30.0),
                resource_kind: None,
            })
            .await
            .expect("w16 inflight claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w16 inflight claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w16 inflight prepare");
        let inflight = match pump.begin_prepared(prepared).expect("w16 inflight begin") {
            pg_agent_pump::dispatch::owner::Stepped::InFlight(inflight) => inflight,
            pg_agent_pump::dispatch::owner::Stepped::NoIo(..) => {
                panic!("w16 inflight unexpectedly NoIo")
            }
            pg_agent_pump::dispatch::owner::Stepped::AlreadyFinished(..) => {
                panic!("w16 inflight unexpectedly finished")
            }
        };
        drop(inflight);
        (
            fake.observation(),
            event_types_for(&journal_rows(&journal), &effect),
        )
    });
    let operations = operation_sequence(&observation);
    let transport_calls = child_dir_count(&transport_root);
    cleanup(&root);
    json!({
        "effect":effect,
        "inflight_state_reached":true,
        "ordered_db_operations":operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
        "journal_events":events,
        "provider_child_count_before_captured_execute":transport_calls,
        "public_api_inventory":[
            {"surface":"ClaimSelection","scope_input_present":false,"fields":["effect_id","kind","adapter_timeout_s","resource_kind"]},
            {"surface":"Pump<Idle>::claim_and_reread","available_state":"Idle","consumes_idle_owner":true},
            {"surface":"Pump<InFlight>","publicly_visible_owner_methods":["context","execute_captured","finish_original"],"claim_prepare_or_inline_resource_surface":false},
            {"surface":"Pump<Idle>::run_prepared","scope_input_present":false,"inline_host_routing_input_present":false}
        ],
        "boundary_use":"runtime reachability plus API inventory only; it is not type-enforced closure evidence"
    })
}

fn c2_w16_od3_fail_closed_residuals_and_boundary_inventory() {
    let mut case_rows = Vec::new();

    let (effect, response_effect, effect_capture) = run_w16_effect_id_mismatch_probe();
    assert_eq!(effect_capture.outcome, "stopped");
    assert_eq!(
        effect_capture.stop_cause.as_deref(),
        Some("InvariantViolation")
    );
    assert_eq!(effect_capture.operations, vec![Operation::Claim]);
    assert!(effect_capture.rows.is_empty());
    assert_eq!(effect_capture.transport_calls, 0);
    assert_eq!(effect_capture.stats.claimed.decimal(), "0");
    assert_eq!(effect_capture.stats.executed.decimal(), "0");
    assert_eq!(effect_capture.stats.settled.decimal(), "0");
    assert_eq!(effect_capture.stats.skipped.decimal(), "0");
    assert_eq!(effect_capture.stats.claim_conflicts.decimal(), "0");

    let mismatch = effect_id(0x522);
    let correct = request_digest(&valid_start_request());
    let digest_capture =
        run_digest_mismatch_claim_probe("w16-resume-digest-mismatch", &mismatch, DIGEST_ZERO);
    assert_eq!(digest_capture.outcome, "stopped");
    assert_eq!(digest_capture.stop_cause.as_deref(), Some("JournalCorrupt"));
    assert_eq!(digest_capture.transport_calls, 0);
    assert_eq!(
        digest_capture.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect
        ]
    );
    assert_eq!(
        event_types_for(&digest_capture.rows, &mismatch),
        vec!["effect_prepared"]
    );
    assert_eq!(digest_capture.rows.len(), 1);
    assert_eq!(
        digest_capture.journal_sha256_before,
        digest_capture.journal_sha256_after
    );
    assert_eq!(digest_capture.stats.claimed.decimal(), "0");
    assert_eq!(digest_capture.stats.executed.decimal(), "0");
    assert_eq!(digest_capture.stats.settled.decimal(), "0");
    assert_eq!(digest_capture.stats.skipped.decimal(), "0");
    assert_eq!(digest_capture.stats.claim_conflicts.decimal(), "0");

    let journal_inventory = w16_prepared_missing_journal_inventory();
    assert_eq!(
        journal_inventory["empty_sets"]["prepared_without_dispatch"],
        json!([])
    );
    assert_eq!(
        journal_inventory["started_only_sets"]["prepared_without_dispatch"],
        json!([])
    );
    assert_eq!(
        journal_inventory["prepared_visible_sets"]["prepared_without_dispatch"],
        json!([effect_id(0x513)])
    );
    assert_eq!(
        journal_inventory["every_selected_id_has_prepared_record"],
        json!(true)
    );
    assert_eq!(
        journal_inventory["started_prepared_sets"]["prepared_without_dispatch"],
        json!([])
    );

    let (wire_control_effect, wire_control) = w16_prepared_missing_wire_control();
    assert_eq!(wire_control.outcome, "claimed");
    assert_eq!(
        wire_control.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect
        ]
    );
    assert!(wire_control.rows.is_empty());
    assert_eq!(wire_control.transport_calls, 0);
    assert_eq!(wire_control.stats.claimed.decimal(), "1");
    assert_eq!(wire_control.stats.executed.decimal(), "0");
    assert_eq!(wire_control.stats.settled.decimal(), "0");

    let inflight_inventory = w16_inflight_state_reachability();
    assert_eq!(inflight_inventory["inflight_state_reached"], json!(true));
    assert_eq!(
        inflight_inventory["provider_child_count_before_captured_execute"],
        json!(0)
    );

    for entry in ENTRY_MODES {
        case_rows.push(row_status(
            &ledger_case("CLAIM", entry, "effect_id_mismatch"),
            "pass_owner_r4_behavioral_fail_closed",
            json!({
                "selected_effect_id":effect,
                "claim_response_effect_id":response_effect,
                "stop_cause":effect_capture.stop_cause,
                "ordered_db_operations":effect_capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "journal_row_count":effect_capture.rows.len(),
                "provider_child_count":effect_capture.transport_calls,
                "stats":w16_stats_json(&effect_capture.stats),
                "externally_visible_mutation_after_detection":false,
                "owner_r4_disposition":"fail-closed OwnerStop semantics approved as satisfying the row; ordinary behavioral evidence is bound here",
                "shared_spine_entry_replay":entry
            }),
        ));
        case_rows.push(row_status(
            &ledger_case("RESUME", entry, "digest_mismatch"),
            "pass_owner_r4_behavioral_fail_closed",
            json!({
                "effect_id":mismatch,
                "seeded_durable_digest":DIGEST_ZERO,
                "reread_request_digest":correct,
                "stop_cause":digest_capture.stop_cause,
                "ordered_db_operations":digest_capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "journal_events":event_types_for(&digest_capture.rows, &mismatch),
                "journal_sha256_before":digest_capture.journal_sha256_before,
                "journal_sha256_after":digest_capture.journal_sha256_after,
                "journal_bytes_unchanged_after_seed":digest_capture.journal_sha256_before == digest_capture.journal_sha256_after,
                "provider_child_count":digest_capture.transport_calls,
                "stats":w16_stats_json(&digest_capture.stats),
                "execution_effect_count":0,
                "settlement_count":0,
                "externally_visible_mutation_after_detection":false,
                "owner_r4_disposition":"fail-closed JournalCorrupt semantics approved as satisfying the row; ordinary behavioral evidence is bound here",
                "shared_spine_entry_replay":entry
            }),
        ));
        case_rows.push(row_status(
            &ledger_case("RESUME", entry, "prepared_missing"),
            "unbound",
            json!({
                "journal_inventory":journal_inventory,
                "wire_control_effect_id":wire_control_effect,
                "wire_control_observed":{
                    "outcome":wire_control.outcome,
                    "ordered_db_operations":wire_control.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                    "journal_row_count":wire_control.rows.len(),
                    "provider_child_count":wire_control.transport_calls,
                    "stats":w16_stats_json(&wire_control.stats)
                },
                "blocker":"journal_recovery_sets.prepared_without_dispatch is derived only from immutable in-memory effect_prepared records; every returned candidate necessarily has a prepared record. An empty journal plus a claimed fake-DB row is constructible but is ordinary explicit claim admission, not resume prepared_missing. Constructing the row requires the separate L3/live-PostgreSQL scanner/reconciliation semantics or a mutation of scanned journal state that the public C2 API does not expose.",
                "owner_ruling_input_needed":"R5/L3 integration must state whether DB-authoritative prepared scan state can represent a missing journal prepared record and must supply same-run journal/recovery evidence; compile/type impossibility is not used as closure",
                "shared_spine_entry_replay":entry
            }),
        ));
        for variant in [
            "other_scope_prepare",
            "other_scope_release",
            "other_scope_inspect",
        ] {
            case_rows.push(row_status(
                &ledger_case("OWNER", entry, variant),
                "unbound",
                json!({
                    "inflight_inventory":inflight_inventory,
                    "blocker":"the required state is same-owner other-scope host-class inline routing while another dispatch is in flight. Rust reaches Pump<InFlight>, but the public in-flight owner surface exposes only context/execute_captured/finish_original; claim_and_reread is on Pump<Idle>, ClaimSelection has no owner-scope input, and there is no public inline host-routing surface. The constructible no-inflight cross-scope resource behavior is characterized by the same-run W5 scope probe but does not construct the required inflight state.",
                    "owner_ruling_input_needed":"a scheduler-scope plus InFlight claim/inline typestate design decision or owner waiver; compile/type impossibility is inventory evidence only and is not closure",
                    "shared_spine_entry_replay":entry
                }),
            ));
        }
    }

    emit(
        TEST_W16_RESIDUALS,
        json!({
            "case_rows":case_rows,
            "r4_signoff_sha256":"70ce13e1525bbc369eea1a1acf638a9122dca2d23c51737096fedfdc7f02093d",
            "residual_source_sha256":"8458ae8d88ec8a84342e472a990083e3523cd71ead250cccbeb98d81f7cd1940",
            "effect_id_fail_closed":{
                "selected_effect_id":effect,
                "claim_response_effect_id":response_effect,
                "ordered_db_operations":effect_capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "journal_row_count":effect_capture.rows.len(),
                "provider_child_count":effect_capture.transport_calls,
                "stats":w16_stats_json(&effect_capture.stats)
            },
            "digest_fail_closed":{
                "effect_id":mismatch,
                "seeded_durable_digest":DIGEST_ZERO,
                "reread_request_digest":correct,
                "ordered_db_operations":digest_capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "journal_events":event_types_for(&digest_capture.rows, &mismatch),
                "journal_sha256_before":digest_capture.journal_sha256_before,
                "journal_sha256_after":digest_capture.journal_sha256_after,
                "provider_child_count":digest_capture.transport_calls,
                "stats":w16_stats_json(&digest_capture.stats)
            },
            "prepared_missing_boundary":{
                "journal_inventory":journal_inventory,
                "wire_control_effect_id":wire_control_effect,
                "wire_control_operations":wire_control.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "unbound":true
            },
            "other_scope_boundary":{
                "inflight_inventory":inflight_inventory,
                "unbound":true
            }
        }),
    );
}

fn append_finish_success(journal: &mut HostJournal, effect: &str, request: &Value, claim: &Value) {
    let outcome = json!({"v":1,"class":"success","claim":claim,"body":{"kind":"host_prepare","result":{"v":1}}});
    let payload = json!({
        "kind":"host_prepare",
        "request":request,
        "claim":claim,
        "outcome":outcome,
        "resource_result":{"v":1},
        "reason":null
    });
    journal
        .append(
            "dispatch_finished",
            effect,
            DIGEST_ZERO,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w6 realistic dispatch_finished");
}

fn append_settlement_success(journal: &mut HostJournal, effect: &str, claim: &Value) {
    let outcome = json!({"v":1,"class":"success","claim":claim,"body":{"kind":"host_prepare","result":{"v":1}}});
    let payload = json!({
        "outcome":outcome,
        "response":{"v":1,"disposition":"committed","effect":{"effect_id":effect,"status":"succeeded"}}
    });
    journal
        .append(
            "settlement_committed",
            effect,
            DIGEST_ZERO,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(claim)),
        )
        .expect("w6 realistic settlement_committed");
}

fn seed_realistic_settled(path: &Path, effect: &str) {
    let request = simple_request();
    let claim = claim_json(1, 1);
    let mut journal = HostJournal::open(path).expect("w6 realistic seed open");
    append_prepare(
        &mut journal,
        effect,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    append_start(
        &mut journal,
        effect,
        "host_prepare",
        &request,
        &claim,
        DIGEST_ZERO,
    );
    append_finish_success(&mut journal, effect, &request, &claim);
    append_settlement_success(&mut journal, effect, &claim);
    journal.close().expect("w6 realistic seed close");
}

fn rewrite_started_claim(path: &Path, effect: &str, replacement: Value) -> Value {
    let input = fs::read_to_string(path).expect("w6 corrupt-probe journal read");
    let mut matched = 0usize;
    let mut lines = Vec::new();
    for line in input.lines().filter(|line| !line.is_empty()) {
        let mut row: Value = serde_json::from_str(line).expect("w6 corrupt-probe source json");
        if row.get("event_type").and_then(Value::as_str) == Some("dispatch_started")
            && row.get("effect_id").and_then(Value::as_str) == Some(effect)
        {
            matched += 1;
            row["claim"] = replacement.clone();
        }
        lines.push(serde_json::to_string(&row).expect("w6 corrupt-probe rewrite json"));
    }
    assert_eq!(
        matched, 1,
        "exactly one dispatch_started claim must be mutated"
    );
    fs::write(path, format!("{}\n", lines.join("\n"))).expect("w6 corrupt-probe journal write");
    json!({"matched_rows":matched,"replacement_claim":replacement})
}

fn c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization() {
    let mut rows = Vec::new();

    let settled = effect_id(0x411);
    let capture = run_recovery_with_seed(
        "orphan-realistic-settled",
        |path| seed_realistic_settled(path, &settled),
        vec![effect_response(
            &settled,
            SCOPE,
            "host_prepare",
            "succeeded",
            LEASE_FAR,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert!(
        capture.read_effects.is_empty(),
        "realistic settled effect must be excluded before owner reads"
    );
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECONCILE-ORPHAN", entry, "settled_filter"),
            "behaviorally_proven",
            json!({"seed_sequence":["effect_prepared","dispatch_started","dispatch_finished","settlement_committed"],"read_effect_count":capture.read_effects.len(),"debt_count":capture.debt.len(),"excluded_exactly":true,"causal_note":"both Python and Rust unfinished-dispatch journal queries exclude dispatch_finished before any settlement check; this closes the realistic case-level recovery behavior but does not isolate or close branch _fair_orphan:501","shared_spine_entry_replay":entry}),
        ));
    }

    let nonobject = effect_id(0x412);
    let root = scratch("orphan-corrupt-claim-nonobject");
    let journal_file = journal_path(&root);
    seed_started(&journal_file, &nonobject);
    let mutation = rewrite_started_claim(&journal_file, &nonobject, json!([]));
    let nonobject_open = match HostJournal::open(&journal_file) {
        Ok(mut journal) => {
            let close = journal.close().is_ok();
            json!({"open_accepted":true,"close_ok":close})
        }
        Err(error) => json!({"open_accepted":false,"class":error.class,"reason":error.reason}),
    };
    cleanup(&root);
    assert_eq!(nonobject_open["open_accepted"], json!(false));
    assert_eq!(nonobject_open["class"], json!("JournalCorrupt"));
    assert_eq!(nonobject_open["reason"], json!("journal_corrupt"));

    let invalid = effect_id(0x413);
    let invalid_claim = json!({"attempt":"bad","fence":1,"owner":OWNER});
    let capture_invalid = run_recovery_with_seed(
        "orphan-corrupt-claim-invalid-object",
        |path| {
            seed_started(path, &invalid);
            rewrite_started_claim(path, &invalid, invalid_claim.clone());
        },
        vec![effect_response(
            &invalid,
            SCOPE,
            "host_prepare",
            "claimed",
            LEASE_PAST,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture_invalid.read_effects, vec![invalid.clone()]);
    assert!(capture_invalid.debt.contains(&invalid));
    assert_recovery_order_and_key(&capture_invalid);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECONCILE-ORPHAN", entry, "corrupt_claim"),
            "evidence_only_not_bound",
            json!({
                "python_required_behavior":"invalid original dispatch claim raises JournalCorrupt/fails closed",
                "nonobject_claim_open":nonobject_open,
                "invalid_object_claim":{"claim":invalid_claim,"open_and_recovery_accepted":true,"read_effect_count":capture_invalid.read_effects.len(),"debt_contains_effect":capture_invalid.debt.contains(&invalid)},
                "product_gap":"observed semantic claim-object corruption with a string attempt is accepted; journal load validates object-ness, and unfinished-dispatch recovery does not validate the token fields",
                "shared_spine_entry_replay":entry
            }),
        ));
    }

    emit(
        TEST_ORPHAN_PROBES,
        json!({
            "orphan_rows":rows,
            "corrupt_claim_probe":{"mutation_nonobject":mutation,"invalid_object_claim":invalid_claim},
            "port_map":[
                {"python":"v24/host/worker.py:_fair_orphan:501-503 plus journal.unfinished_dispatches","rust":"HostJournal::unfinished_dispatches + recover_once journal reconciliation","basis":"exact","note":"realistic finished+settled sequence is excluded before any owner read"},
                {"python":"v24/host/worker.py:_fair_close_orphan:400-412","rust":"HostJournal::open/recover_once unfinished-dispatch path","basis":"evidence_only_not_bound","note":"non-object claim fails closed at open, but semantic object corruption is accepted"}
            ]
        }),
    );
}

fn c2_w6_orphan_state_and_recovery_db_table() {
    let mut rows = Vec::new();

    let empty = run_recovery_with_seed(
        "orphan-empty",
        |_| {},
        vec![],
        Script::recovery_empty(SCOPE),
    );
    assert!(empty.rows.is_empty());
    assert!(empty.debt.is_empty());
    assert_recovery_order_and_key(&empty);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECONCILE-ORPHAN", entry, "empty"),
            "behaviorally_proven",
            json!({"read_effect_count":0,"debt_count":0,"shared_spine_entry_replay":entry}),
        ));
    }

    let other = effect_id(0x401);
    let capture = run_recovery_with_seed(
        "orphan-scope-mismatch",
        |path| seed_started(path, &other),
        vec![effect_response(
            &other,
            OTHER_SCOPE,
            "host_prepare",
            "claimed",
            LEASE_FAR,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture.read_effects, vec![other.clone()]);
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECONCILE-ORPHAN", entry, "scope_mismatch"),
            "behaviorally_proven",
            json!({"debt_count":0,"scope_filtered":true,"shared_spine_entry_replay":entry}),
        ));
    }

    let unknown = effect_id(0x402);
    let capture = run_recovery_with_seed(
        "orphan-unknown-effect",
        |path| seed_started(path, &unknown),
        vec![ResponsePlan::json(json!({"v":1}).to_string())],
        Script::recovery_empty(SCOPE),
    );
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECONCILE-ORPHAN", entry, "unknown_effect"),
            "behaviorally_proven",
            json!({"debt_count":0,"missing_effect_skipped":true,"shared_spine_entry_replay":entry}),
        ));
    }

    let live = effect_id(0x403);
    let capture = run_recovery_with_seed(
        "orphan-live",
        |path| seed_started(path, &live),
        vec![effect_response(
            &live,
            SCOPE,
            "host_prepare",
            "claimed",
            LEASE_FAR,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert!(capture.debt.contains(&live));
    assert_eq!(capture.validation.applied.decimal(), "0");
    assert!(!capture.operations.contains(&Operation::Settle));
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(&ledger_case("RECONCILE-ORPHAN", entry, "live_orphan"), "evidence_only_not_bound", json!({"debt_contains_effect":true,"lease_input":"live","separate_settle_rpc_count":0,"not_bound_reason":"Rust recovery does not evaluate the lease or expose the Python live/expired tuple","shared_spine_entry_replay":entry})));
    }

    let manual = effect_id(0x404);
    let skipped_manual = json!([{"effect_id":manual,"reason":"manual"}]);
    let capture = run_recovery_with_seed(
        "orphan-manual",
        |path| seed_started(path, &manual),
        vec![effect_response(
            &manual,
            SCOPE,
            "host_prepare",
            "claimed",
            LEASE_PAST,
            &simple_request(),
            "manual",
        )],
        Script::recovery_report(SCOPE, json!([]), skipped_manual, 1, false),
    );
    assert!(capture.debt.contains(&manual));
    assert_eq!(capture.validation.applied.decimal(), "0");
    assert_eq!(capture.validation.manual_debt.decimal(), "1");
    assert!(!capture.operations.contains(&Operation::Settle));
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(&ledger_case("RECONCILE-ORPHAN", entry, "manual_orphan"), "evidence_only_not_bound", json!({"manual_debt":1,"applied":0,"debt_contains_effect":true,"separate_settle_rpc_count":0,"db_peer_classification":"scripted FakePg recovery contract row, not SQL semantics or owner classification","not_bound_reason":"the manual classification is supplied by the scripted report and is not computed by Rust owner recovery","shared_spine_entry_replay":entry})));
    }

    let expired = effect_id(0x405);
    let applied = json!([{"effect_id":expired,"kind":"host_prepare","action":"settle_unknown"}]);
    let capture = run_recovery_with_seed(
        "orphan-expired",
        |path| seed_started(path, &expired),
        vec![effect_response(
            &expired,
            SCOPE,
            "host_prepare",
            "claimed",
            LEASE_PAST,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_report(SCOPE, applied, json!([]), 0, false),
    );
    assert!(capture.debt.contains(&expired));
    assert_eq!(capture.validation.applied.decimal(), "1");
    assert_eq!(capture.stats.recovery_applied.decimal(), "1");
    assert!(!capture.operations.contains(&Operation::Settle));
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(&ledger_case("RECONCILE-ORPHAN", entry, "expired_orphan"), "evidence_only_not_bound", json!({"applied":1,"manual_debt":0,"debt_contains_effect":true,"separate_settle_rpc_count":0,"db_peer_classification":"scripted FakePg recovery contract row, not SQL semantics or owner lease classification","not_bound_reason":"the expired classification/applied action is supplied by the scripted report and Rust owner recovery does not evaluate the lease","shared_spine_entry_replay":entry})));
    }

    let reader = effect_id(0x406);
    let capture = run_recovery_with_seed(
        "orphan-reader-domain",
        |path| seed_started(path, &reader),
        vec![ResponsePlan::json(
            json!({"v":1,"error":{"code":"orphan_reader_domain"}}).to_string(),
        )],
        Script::recovery_empty(SCOPE),
    );
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(&ledger_case("RECONCILE-ORPHAN", entry, "reader_domain_error"), "behaviorally_proven", json!({"debt_count":0,"reader_error_skipped":true,"recovery_still_committed":true,"shared_spine_entry_replay":entry})));
    }

    let first = effect_id(0x407);
    let second = effect_id(0x408);
    let capture = run_recovery_with_seed(
        "orphan-interleaved",
        |path| {
            let mut journal = HostJournal::open(path).expect("w6 interleaved journal");
            let request = simple_request();
            let claim = claim_json(1, 1);
            append_start(
                &mut journal,
                &first,
                "host_prepare",
                &request,
                &claim,
                DIGEST_ZERO,
            );
            append_start(
                &mut journal,
                &second,
                "host_prepare",
                &request,
                &claim,
                DIGEST_ZERO,
            );
            append_start(
                &mut journal,
                &first,
                "host_prepare",
                &request,
                &claim,
                DIGEST_ZERO,
            );
            journal.close().expect("w6 interleaved close");
        },
        vec![
            effect_response(
                &first,
                SCOPE,
                "host_prepare",
                "claimed",
                LEASE_FAR,
                &simple_request(),
                "automatic",
            ),
            effect_response(
                &second,
                SCOPE,
                "host_prepare",
                "claimed",
                LEASE_FAR,
                &simple_request(),
                "automatic",
            ),
        ],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture.read_effects, vec![first.clone(), second.clone()]);
    assert!(capture.debt.contains(&first));
    assert!(capture.debt.contains(&second));
    assert_recovery_order_and_key(&capture);
    for entry in ENTRY_MODES {
        rows.push(row_status(&ledger_case("RECONCILE-ORPHAN", entry, "interleaved_first_seen"), "behaviorally_proven", json!({"read_order":capture.read_effects,"first_seen_deduped":true,"shared_spine_entry_replay":entry})));
    }

    let terminal = effect_id(0x409);
    let capture = run_recovery_with_seed(
        "orphan-terminal-no-outcome",
        |path| seed_started(path, &terminal),
        vec![effect_response(
            &terminal,
            SCOPE,
            "host_prepare",
            "succeeded",
            LEASE_FAR,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(
        event_types_for(&capture.rows, &terminal),
        vec!["dispatch_started"]
    );
    assert!(capture.debt.is_empty());
    assert_recovery_order_and_key(&capture);

    let settled = effect_id(0x40a);
    let capture_settled = run_recovery_with_seed(
        "orphan-settled-filter",
        |path| {
            let mut journal = HostJournal::open(path).expect("w6 settled seed");
            let request = simple_request();
            let claim = claim_json(1, 1);
            append_start(
                &mut journal,
                &settled,
                "host_prepare",
                &request,
                &claim,
                DIGEST_ZERO,
            );
            append_compatible(
                &mut journal,
                "settlement_committed",
                &settled,
                json!({"conflict":true,"reason":"database_terminal_no_outcome","database_status":"unknown"}),
                &claim,
            );
            journal.close().expect("w6 settled close");
        },
        vec![effect_response(
            &settled,
            SCOPE,
            "host_prepare",
            "claimed",
            LEASE_PAST,
            &simple_request(),
            "automatic",
        )],
        Script::recovery_empty(SCOPE),
    );
    assert_eq!(capture_settled.read_effects, vec![settled.clone()]);
    assert!(capture_settled.debt.contains(&settled));
    assert_recovery_order_and_key(&capture_settled);

    rows.push(unbound_row("RECONCILE-ORPHAN", "inflight_skip", "recover_once is defined only on Pump<Idle>; no public in-flight recovery call exists, and type-enforced closure is not approved"));
    rows.push(unbound_row("RECONCILE-ORPHAN", "terminal_no_outcome", "Rust reconcile_journal_recovery reads terminal unfinished dispatches but has no fair_close_orphan settlement writer; observed journal remains dispatch_started-only"));
    rows.push(unbound_row("RECONCILE-ORPHAN", "corrupt_claim", "Rust unfinished-dispatch recovery never parses or validates the started claim object; W6b shows non-object claims fail closed at open while a semantically invalid object claim is accepted"));

    emit(
        TEST_ORPHAN,
        json!({
            "orphan_rows":rows,
            "terminal_no_outcome_observed_divergence":{"effect":terminal,"journal_events":event_types_for(&capture.rows, &terminal),"debt_count":capture.debt.len()},
            "settled_filter_incomplete_sequence_divergence":{"effect":settled,"read_effect_count":capture_settled.read_effects.len(),"debt_contains_effect":capture_settled.debt.contains(&settled),"note":"started+settlement without dispatch_finished is not the authoritative realistic sequence; W6b probes the finished+settled sequence separately"},
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_orphan_state:970:If","run_label":"orphan-reader-domain","observed":"reader error skipped without debt"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_orphan_state:973:If","run_label":"orphan-scope-mismatch","observed":"other-scope unfinished dispatch skipped"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_orphan_state:975:If","run_label":"orphan-terminal-no-outcome","observed":"non-claimed terminal status produces no orphan debt"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_close_orphan:395:If","run_label":"orphan-live","observed":"nonterminal claimed status takes the negative close guard"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_close_orphan:399:Return","run_label":"orphan-live","observed":"no terminal close settlement is written for nonterminal status"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_orphan:504:If","run_label":"orphan-scope-mismatch","observed":"merged-spine scope skip"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_fair_orphan:507:If","run_label":"orphan-live","observed":"claimed status reaches owner debt outcome"}
            ],
            "recovery_nonce_key_shape":format!("c2-recovery:{SCOPE}:1:{RECOVERY_NONCE:08x}"),
            "fake_pg_boundary":"recovery applied/skipped/manual rows are scripted DB-contract responses, not live PostgreSQL semantics"
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w6",
        "c2_w6_resume_clock_and_journal_eligibility_table",
        "c2_spine::cases_w6::c2_w6_resume_clock_and_journal_eligibility_table",
        c2_w6_resume_clock_and_journal_eligibility_table,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w6_resume_recover_prepared_scan_table",
        "c2_spine::cases_w6::c2_w6_resume_recover_prepared_scan_table",
        c2_w6_resume_recover_prepared_scan_table,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w6_resume_owner_flow_ready_and_replacement_token",
        "c2_spine::cases_w6::c2_w6_resume_owner_flow_ready_and_replacement_token",
        c2_w6_resume_owner_flow_ready_and_replacement_token,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w6b_resume_host_only_and_digest_characterization",
        "c2_spine::cases_w6::c2_w6b_resume_host_only_and_digest_characterization",
        c2_w6b_resume_host_only_and_digest_characterization,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w6_orphan_state_and_recovery_db_table",
        "c2_spine::cases_w6::c2_w6_orphan_state_and_recovery_db_table",
        c2_w6_orphan_state_and_recovery_db_table,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization",
        "c2_spine::cases_w6::c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization",
        c2_w6b_orphan_realistic_settled_and_corrupt_claim_characterization,
    ),
    crate::evidence::Case::new(
        "w6",
        "c2_w16_od3_fail_closed_residuals_and_boundary_inventory",
        "c2_spine::cases_w6::c2_w16_od3_fail_closed_residuals_and_boundary_inventory",
        c2_w16_od3_fail_closed_residuals_and_boundary_inventory,
    ),
];
