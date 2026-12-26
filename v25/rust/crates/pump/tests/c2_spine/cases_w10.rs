#![allow(dead_code)]

//! W10 durable + stats coverage packet.
//!
//! Single/fair rows are shared-spine logical replays only; no C3 fair
//! scheduler is claimed. Scheduler-only stats rows are emitted as explicit
//! evidence-only/unbound rows instead of being inferred from pure stats code.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, OwnerStopCause, Pump,
};
use pg_agent_pump::journal::{HostJournal, gate as journal_gate};
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::{ExactInteger, RoundStats, STATS_FIELDS};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::fake_pg::{self, FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;

const OWNER: &str = "c2-w10-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const DIGEST_ZERO: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w10","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w10-ok","reasoning_content":"w10 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_DURABLE: &str = "c2_w10_durable_owner_journal_fault_matrix";
const TEST_READBACK_OPEN: &str = "c2_w10_journal_open_corrupt_and_truncated_readback_fail_closed";
const TEST_STATS_PURE: &str = "c2_w10_stats_merge_reply_progress_shape_and_preservation";
const TEST_STATS_RECOVERY: &str = "c2_w10_stats_owner_recovery_not_settled_and_empty_sweep_facts";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w10 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w10-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    crate::evidence::emit_test_evidence(test, value);
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w10", name)
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("w10 json encode"),
        PythonPolicy::default(),
    )
    .expect("w10 python json")
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn request_digest(request: &Value) -> String {
    let canonical = py_json(request)
        .canonical_bytes()
        .expect("w10 canonical request");
    hex(&Sha256::digest(&canonical))
}

fn model_request() -> Value {
    json!({
        "cause": "start",
        "input": {"messages": [{"role": "user", "content": "w10 durable probe"}]},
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

fn success_model_script(effect: &str, request: &Value, settle: ResponsePlan) -> Script {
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
        secret: Some(Secret::new("c2-w10-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner_with_journal(
    fake: &FakePg,
    journal: HostJournal,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w10");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w10 db connect");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w10 pump new")
}

async fn connect_owner(fake: &FakePg, journal: &Path) -> Pump<Idle> {
    let journal = HostJournal::open(journal).expect("w10 journal open");
    connect_owner_with_journal(fake, journal, None).await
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
        .expect("w10 claim");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("w10 unexpected claim conflict"),
    }
}

fn extended_events(observation: &fake_pg::Observation) -> Vec<Operation> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended { operation, .. } => Some(operation),
            _ => None,
        })
        .copied()
        .collect()
}

fn operation_count(observation: &fake_pg::Observation, wanted: Operation) -> usize {
    extended_events(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
}

fn non_identity_operations(observation: &fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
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

fn journal_records(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w10 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w10 journal json"))
        .collect()
}

fn event_types_for(records: &[Value], effect: &str) -> Vec<String> {
    records
        .iter()
        .filter(|record| record["effect_id"].as_str() == Some(effect))
        .map(|record| {
            record["event_type"]
                .as_str()
                .expect("w10 event type")
                .to_owned()
        })
        .collect()
}

fn durable_fault_case(
    serial: usize,
    fault_label: &str,
    operation: &'static str,
    action: journal_gate::Action,
    occurrence: usize,
    stage: &str,
) -> Value {
    let effect = format!("aa100000-0000-0000-0000-00000000{serial:04x}");
    let root = scratch(&format!("durable-{fault_label}-{stage}-{serial}"));
    let journal = journal_path(&root);
    let transport_root = root.join("transport");
    let request = model_request();
    let script = success_model_script(
        &effect,
        &request,
        Script::settle_committed(&effect, "succeeded"),
    );
    let observation = run(async {
        let fake = FakePg::start(script).expect("w10 fake start");
        let probe = journal_gate::Probe::new();
        probe
            .inject(operation, occurrence, action)
            .expect("w10 journal fault injection");
        let journal_obj =
            journal_gate::open(&journal, probe.clone()).expect("w10 gate journal open");
        let pump =
            connect_owner_with_journal(&fake, journal_obj, Some(model_parts(&transport_root)))
                .await;
        let (pump, claimed) = claim_model(pump, &effect).await;
        let stop = match pump.prepare_effect(claimed) {
            Err(stop) => stop,
            Ok((pump, prepared)) => match pump.run_prepared(prepared).await {
                Err(stop) => stop,
                Ok(_) => panic!("w10 journal {fault_label} failure at {stage} must stop owner"),
            },
        };
        assert_eq!(stop.cause, OwnerStopCause::JournalPoisoned);
        let expected_debt = if matches!(stage, "started" | "finished") {
            vec![effect.clone()]
        } else {
            Vec::new()
        };
        assert_eq!(
            stop.debt_ids.iter().cloned().collect::<Vec<_>>(),
            expected_debt,
            "wrong debt for {fault_label}/{stage}"
        );
        let trace = probe
            .trace()
            .into_iter()
            .filter(|row| row.operation == operation && row.occurrence == occurrence)
            .map(|row| {
                json!({
                    "operation": row.operation,
                    "occurrence": row.occurrence,
                    "action": format!("{:?}", row.action),
                    "performed": row.performed,
                    "injected": row.injected,
                    "success": row.success
                })
            })
            .collect::<Vec<_>>();
        assert_eq!(
            trace.len(),
            1,
            "injected fault point must be reached exactly once"
        );
        (fake.observation(), trace)
    });
    let (observation, trace) = observation;
    let expected_children = usize::from(matches!(stage, "finished" | "committed"));
    assert_eq!(child_dir_count(&transport_root), expected_children);
    assert_eq!(
        operation_count(&observation, Operation::Settle),
        usize::from(stage == "committed")
    );
    let expected_ops = match stage {
        "prepared" | "started" | "finished" => vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
        ],
        "committed" => vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
            Operation::Settle,
        ],
        _ => panic!("unknown durable stage {stage}"),
    };
    assert_eq!(non_identity_operations(&observation), expected_ops);
    let file_events = event_types_for(&journal_records(&journal), &effect);
    let result = json!({
        "effect_id": effect,
        "fault_label": fault_label,
        "journal_operation": operation,
        "occurrence": occurrence,
        "stage": stage,
        "owner_stop": "JournalPoisoned",
        "debt_conserved": matches!(stage, "started" | "finished"),
        "child_dirs": expected_children,
        "settle_rpc_count": operation_count(&observation, Operation::Settle),
        "non_identity_operations": expected_ops.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
        "fault_trace": trace,
        "journal_file_events": file_events,
    });
    cleanup(&root);
    result
}

fn c2_w10_durable_owner_journal_fault_matrix() {
    let mut rows = Vec::new();
    let stages = [
        ("prepared", 1usize),
        ("started", 2usize),
        ("finished", 3usize),
        ("committed", 4usize),
    ];
    let mut serial = 1usize;
    for (fault_label, operation, action) in [
        ("append_write_failure", "write", journal_gate::Action::Fail),
        (
            "append_fsync_failure",
            "append_fsync",
            journal_gate::Action::Fail,
        ),
        (
            "append_readback_corrupt",
            "read_back",
            journal_gate::Action::Corrupt,
        ),
        (
            "append_readback_truncated",
            "read_back",
            journal_gate::Action::Short,
        ),
    ] {
        for (stage, occurrence) in stages {
            rows.push(durable_fault_case(
                serial,
                fault_label,
                operation,
                action,
                occurrence,
                stage,
            ));
            serial += 1;
        }
    }
    assert_eq!(rows.len(), 16);
    for row in &rows {
        assert_eq!(row["owner_stop"], json!("JournalPoisoned"));
        assert_eq!(row["fault_trace"][0]["injected"], json!(true));
    }
    let mut coverage = BTreeMap::new();
    for row in &rows {
        let stage = row["stage"].as_str().expect("stage");
        let fault = row["fault_label"].as_str().expect("fault");
        coverage.insert(format!("{fault}:{stage}"), true);
    }
    emit(
        TEST_DURABLE,
        json!({
            "durable_rows": rows,
            "covered_fault_stage_pairs": coverage.keys().collect::<Vec<_>>(),
            "single_fair_note": "both ledger entry rows are shared-spine logical replays of the same owner behavior; no C3 fair scheduler is claimed",
            "distinction_note": "write failure, fsync failure, and readback corruption/truncation are separate injected journal operations; DB commit uncertainty is covered only by the separate required settle tests",
        }),
    );
}

fn seed_valid_prepare(path: &Path, effect: &str) {
    let claim = json!({"attempt":1,"fence":1,"owner":OWNER});
    let payload = json!({
        "kind":"model_call",
        "request":{},
        "claim":claim,
        "seed_messages":null,
        "appended_messages":[]
    });
    let mut journal = HostJournal::open(path).expect("w10 seed journal open");
    journal
        .append(
            "effect_prepared",
            effect,
            DIGEST_ZERO,
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("w10 seed effect_prepared");
    journal.close().expect("w10 seed journal close");
}

fn c2_w10_journal_open_corrupt_and_truncated_readback_fail_closed() {
    let effect = "aa200000-0000-0000-0000-000000000001";

    let corrupt_root = scratch("open-corrupt");
    let corrupt_journal = journal_path(&corrupt_root);
    seed_valid_prepare(&corrupt_journal, effect);
    let mut bytes = fs::read(&corrupt_journal).expect("w10 corrupt read");
    assert_eq!(bytes[0], b'{');
    bytes[0] = b'!';
    fs::write(&corrupt_journal, bytes).expect("w10 corrupt write");
    let corrupt_error = match HostJournal::open(&corrupt_journal) {
        Ok(_) => panic!("corrupt journal must fail closed"),
        Err(error) => error,
    };
    assert_eq!(corrupt_error.class, "JournalCorrupt");
    assert_eq!(corrupt_error.reason, "journal_corrupt");
    cleanup(&corrupt_root);

    let truncated_root = scratch("open-truncated-tail");
    let truncated_journal = journal_path(&truncated_root);
    seed_valid_prepare(&truncated_journal, effect);
    let partial = br#"{"v":1,"seq":2,"event_type":"settlement_committed""#;
    use std::io::Write;
    let mut file = fs::OpenOptions::new()
        .append(true)
        .open(&truncated_journal)
        .expect("w10 truncate probe append open");
    file.write_all(partial).expect("w10 partial tail write");
    file.sync_all().expect("w10 partial tail sync");
    drop(file);
    let journal =
        HostJournal::open(&truncated_journal).expect("truncated incomplete tail must be dropped");
    assert_eq!(journal.sequence(), 1);
    assert!(!journal.has(
        "settlement_committed",
        &pg_agent_pump::journal::JournalText::from_text(effect)
    ));
    assert!(journal.has(
        "effect_prepared",
        &pg_agent_pump::journal::JournalText::from_text(effect)
    ));
    drop(journal);
    let lines = journal_records(&truncated_journal);
    assert_eq!(lines.len(), 1);
    assert_eq!(lines[0]["event_type"], json!("effect_prepared"));
    cleanup(&truncated_root);

    emit(
        TEST_READBACK_OPEN,
        json!({
            "corrupt_open": {"class":"JournalCorrupt","reason":"journal_corrupt","failed_closed":true},
            "truncated_tail_open": {"loaded_sequence":1,"forged_settlement_records":0,"valid_prepare_preserved":true},
            "note":"the incomplete tail is physically truncated by HostJournal open and never becomes a recovery or settlement fact",
        }),
    );
}

fn reply_value(text: &str) -> PythonValue {
    py_json(&json!({"text": text, "usage": {"tokens": 1}}))
}

fn c2_w10_stats_merge_reply_progress_shape_and_preservation() {
    assert_eq!(STATS_FIELDS.len(), 20);
    let mut unique = STATS_FIELDS.to_vec();
    unique.sort_unstable();
    unique.dedup();
    assert_eq!(unique.len(), 20);

    let mut base = RoundStats::default();
    base.rounds = 3.into();
    base.scope_visits = 2.into();
    base.new_opportunities = 5.into();
    base.pending_work = true;
    base.stop_reason = Some("blocked_no_progress".into());
    base.manual_debt_ids.insert("z-effect".into());
    base.manual_debt_ids.insert("a-effect".into());
    base.last_reply = Some(reply_value("left"));

    let mut increment = RoundStats::default();
    increment.claimed = 2.into();
    increment.executed = 3.into();
    increment.settled = 4.into();
    increment.reconciled = 5.into();
    increment.recovered = 6.into();
    increment.skipped = 7.into();
    increment.rounds = 99.into();
    increment.scope_visits = 88.into();
    increment.new_opportunities = 77.into();
    increment.pending_work = false;
    increment.stop_reason = Some("must_not_replace".into());
    increment.last_reply = Some(reply_value("right"));
    increment.manual_debt_ids.insert("other-effect".into());

    let mut merged = base.clone();
    merged.merge(&increment);
    assert_eq!(merged.claimed, 2.into());
    assert_eq!(merged.executed, 3.into());
    assert_eq!(merged.settled, 4.into());
    assert_eq!(merged.reconciled, 5.into());
    assert_eq!(merged.recovered, 6.into());
    assert_eq!(merged.skipped, 7.into());
    assert_eq!(merged.progress(), ExactInteger::from(20));
    assert_eq!(merged.rounds, base.rounds);
    assert_eq!(merged.scope_visits, base.scope_visits);
    assert_eq!(merged.new_opportunities, base.new_opportunities);
    assert_eq!(merged.pending_work, base.pending_work);
    assert_eq!(merged.stop_reason.as_deref(), Some("blocked_no_progress"));
    assert_eq!(
        merged.manual_debt_ids.iter().cloned().collect::<Vec<_>>(),
        vec!["a-effect".to_owned(), "z-effect".to_owned()],
        "the owned set representation is sorted; merge itself must not union debt ids"
    );
    assert_eq!(merged.last_reply, Some(reply_value("right")));

    let mut none_merge = base.clone();
    let mut no_reply = RoundStats::default();
    no_reply.claimed = 1.into();
    none_merge.merge(&no_reply);
    assert_eq!(none_merge.last_reply, Some(reply_value("left")));
    assert_eq!(none_merge.claimed, 1.into());

    let mut empty = RoundStats::default();
    empty.merge(&no_reply);
    assert_eq!(empty.last_reply, None);

    let stats_value = merged.value().expect("w10 stats value");
    assert_eq!(stats_value.object_len(), Some(20));
    for key in STATS_FIELDS {
        assert!(
            stats_value.member(key).is_some(),
            "missing stats field {key}"
        );
    }

    emit(
        TEST_STATS_PURE,
        json!({
            "stats_fields": STATS_FIELDS,
            "merge_counts": {"claimed":2,"executed":3,"settled":4,"reconciled":5,"recovered":6,"skipped":7},
            "progress_formula": "claimed+executed+settled+reconciled+recovered",
            "progress_value": merged.progress().decimal(),
            "last_reply_none_preserves_left": true,
            "last_reply_present_replaces_left": true,
            "stop_reason_preserved": "blocked_no_progress",
            "manual_debt_ids_sorted_representation": ["a-effect","z-effect"],
            "manual_union_note": "RoundStats.merge intentionally does not union debt ids; no Rust multi-scope producer surface exists in this packet",
        }),
    );
}

fn c2_w10_stats_owner_recovery_not_settled_and_empty_sweep_facts() {
    let root = scratch("stats-recovery");
    let journal = journal_path(&root);
    let script = Script::new().on(Operation::Recover, Script::recovery_empty(SCOPE));
    let observation = run(async {
        let fake = FakePg::start(script).expect("w10 stats fake start");
        let pump = connect_owner(&fake, &journal).await;
        let before = pump.core().stats().clone();
        let (pump, validation) = pump.recover_once(SCOPE).await.expect("w10 empty recovery");
        assert_eq!(validation.commands, 1.into());
        assert_eq!(validation.applied, 0.into());
        assert!(!validation.has_more);
        let stats = pump.core().stats();
        assert_eq!(stats.recovery_commands, 1.into());
        assert_eq!(stats.recovered, 1.into());
        assert_eq!(stats.recovery_applied, 0.into());
        assert_eq!(stats.settled, before.settled);
        assert_eq!(stats.claimed, before.claimed);
        assert_eq!(stats.executed, before.executed);
        assert_eq!(stats.manual_debt_ids.len(), 0);
        assert_eq!(operation_count(&fake.observation(), Operation::Recover), 1);
        assert_eq!(operation_count(&fake.observation(), Operation::Settle), 0);
        (
            fake.observation(),
            stats.clone(),
            before.progress(),
            stats.progress(),
        )
    });
    let (observation, stats, before_progress, after_progress) = observation;
    assert_eq!(operation_count(&observation, Operation::Recover), 1);
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    emit(
        TEST_STATS_RECOVERY,
        json!({
            "recover_not_settled": true,
            "recovery_commands": stats.recovery_commands.decimal(),
            "recovered": stats.recovered.decimal(),
            "recovery_applied": stats.recovery_applied.decimal(),
            "settled": stats.settled.decimal(),
            "settle_rpc_count": 0,
            "empty_sweep_observed": {
                "applied_zero": true,
                "before_progress": before_progress.decimal(),
                "after_progress": after_progress.decimal(),
                "roundstats_progress_increases_because_recovered_is_command_count": before_progress != after_progress,
                "fair_action_progress_surface": "absent_in_rust_c2_owner"
            },
            "unbound_rows": [
                {"case_id":"C2.STATS.single_entry_shared_spine.empty_sweep_no_action_progress","paired_case_id":"C2.STATS.fair_entry_shared_spine.empty_sweep_no_action_progress","reason":"the exact Python fair action-progress boolean is scheduler behavior; Rust C2 exposes RoundStats progress only, and recovered command counting changes it"},
                {"case_id":"C2.STATS.single_entry_shared_spine.manual_ids_union_sort","paired_case_id":"C2.STATS.fair_entry_shared_spine.manual_ids_union_sort","reason":"the exact union is multi-scope scheduler aggregation; no Rust C2 producer surface exists"}
            ]
        }),
    );
    cleanup(&root);
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w10",
        TEST_DURABLE,
        "c2_spine::cases_w10::c2_w10_durable_owner_journal_fault_matrix",
        c2_w10_durable_owner_journal_fault_matrix,
    ),
    crate::evidence::Case::new(
        "w10",
        TEST_READBACK_OPEN,
        "c2_spine::cases_w10::c2_w10_journal_open_corrupt_and_truncated_readback_fail_closed",
        c2_w10_journal_open_corrupt_and_truncated_readback_fail_closed,
    ),
    crate::evidence::Case::new(
        "w10",
        TEST_STATS_PURE,
        "c2_spine::cases_w10::c2_w10_stats_merge_reply_progress_shape_and_preservation",
        c2_w10_stats_merge_reply_progress_shape_and_preservation,
    ),
    crate::evidence::Case::new(
        "w10",
        TEST_STATS_RECOVERY,
        "c2_spine::cases_w10::c2_w10_stats_owner_recovery_not_settled_and_empty_sweep_facts",
        c2_w10_stats_owner_recovery_not_settled_and_empty_sweep_facts,
    ),
];
