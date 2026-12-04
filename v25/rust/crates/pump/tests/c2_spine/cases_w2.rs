#![allow(dead_code)]

//! W2 recovery-report and tool-parent-finish coverage packet.
//! Table rows are explicit ledger rows; the shared-spine single/fair pair is
//! replayed as two logical rows without claiming a C3 fair scheduler exists.

use std::fs;
use std::path::Path;

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::{HostDb, RecoveryReport, gate as db_gate};
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, Stepped};
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, Pump};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, Registry, sha256_hex};
use pg_agent_pump::schema::Value as SchemaValue;
use pg_agent_pump::tool_results::ToolDispatchResult;
use pg_agent_pump::types::{DispatchOutcome, RoundStats};
use pg_agent_pump::worker::validate_recovery;
use serde_json::{Value, json};

use crate::fake_pg::{CommitAction, FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::{
    self, EntryProtocol, OWNER, PARENT_EFFECT, PROVIDER_TOOL_CALL, RUN, SCOPE, TIMEOUT_MS, TempDir,
    canonical_json_bytes, capture_fixture, declaration_digest, hex_encode, legacy_pg_bytes,
    py_json, request_digest, seed_parent_finish, sha256_file, write_private,
};

const LEASE_PLUS: &str = "2000-01-01T00:00:30+00:00";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w2 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w2-evidence"));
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

fn effect_uuid(index: usize) -> String {
    format!("00000000-0000-0000-0000-00000000{index:04x}")
}

fn applied_row(index: usize) -> Value {
    json!({
        "effect_id": effect_uuid(index + 1),
        "kind": "tool_call",
        "action": "settle_unknown"
    })
}

fn skipped_row(index: usize) -> Value {
    json!({
        "effect_id": effect_uuid(index + 1),
        "reason": "manual"
    })
}

fn recovery_json(
    disposition: &str,
    scope: &str,
    applied: Value,
    skipped: Value,
    manual_debt: Value,
    has_more: Value,
) -> Value {
    json!({
        "v": 1,
        "disposition": disposition,
        "recovery": {
            "scope_id": scope,
            "applied": applied,
            "skipped": skipped,
            "manual_debt": manual_debt,
            "has_more": has_more
        }
    })
}

fn valid_recovery_json(applied: usize, skipped: usize, manual_debt: i64, has_more: bool) -> Value {
    recovery_json(
        "committed",
        SCOPE,
        json!((0..applied).map(applied_row).collect::<Vec<_>>()),
        json!((0..skipped).map(skipped_row).collect::<Vec<_>>()),
        json!(manual_debt),
        json!(has_more),
    )
}

fn replace_pointer(document: &mut Value, pointer: &str, value: Value) {
    *document
        .pointer_mut(pointer)
        .expect("w2 recovery mutation target") = value;
}

fn remove_pointer(document: &mut Value, pointer: &str) {
    let mut parts = pointer.trim_start_matches('/').split('/');
    let leaf = parts.next_back().expect("leaf");
    let parent_path = parts.collect::<Vec<_>>().join("/");
    let parent = if parent_path.is_empty() {
        document
    } else {
        document
            .pointer_mut(&format!("/{parent_path}"))
            .expect("parent")
    };
    parent.as_object_mut().expect("object parent").remove(leaf);
}

fn parse_reason(document: &Value) -> Result<(usize, usize, String, bool), String> {
    let parsed = py_json(document);
    match db_gate::recovery(&parsed, SCOPE) {
        Ok(report) => Ok((
            report.applied,
            report.skipped,
            report.manual_debt.decimal(),
            report.has_more,
        )),
        Err(error) => Err(error.reason().to_owned()),
    }
}

fn recovery_parse_table_covers_envelope_shape_rows_and_bounds() {
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        let valid0 = valid_recovery_json(0, 0, 0, false);
        let valid16 = valid_recovery_json(16, 0, 0, true);
        for (variant, document, expected) in [
            (
                "applied0",
                valid0.clone(),
                Ok((0, 0, "0".to_owned(), false)),
            ),
            (
                "applied16",
                valid16.clone(),
                Ok((16, 0, "0".to_owned(), true)),
            ),
            (
                "has_more_true",
                valid16.clone(),
                Ok((16, 0, "0".to_owned(), true)),
            ),
            (
                "has_more_false",
                valid0.clone(),
                Ok((0, 0, "0".to_owned(), false)),
            ),
        ] {
            let actual = parse_reason(&document);
            assert_eq!(actual, expected, "{variant} valid parse");
            rows.push(row_status(
                &ledger_case("RECOVERY-REPORT", entry, variant),
                "behaviorally_proven",
                json!({"observed":actual,"shared_spine_entry_replay":entry}),
            ));
        }

        let mut malformed = Vec::<(&str, Value, &str)>::new();
        let mut doc = valid_recovery_json(17, 0, 0, false);
        malformed.push(("applied17", doc.clone(), "db_recovery_bound"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/v", json!(2));
        malformed.push(("bad_version", doc.clone(), "db_recovery_envelope"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/v", json!("1"));
        malformed.push(("bad_version", doc.clone(), "db_recovery_envelope"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/disposition", json!("deferred"));
        malformed.push(("bad_disposition", doc.clone(), "db_recovery_disposition"));
        doc = valid0.clone();
        replace_pointer(
            &mut doc,
            "/recovery/scope_id",
            json!("00000000-0000-0000-0000-000000000099"),
        );
        malformed.push(("wrong_scope", doc.clone(), "db_recovery_scope"));
        doc = valid0.clone();
        remove_pointer(&mut doc, "/recovery");
        malformed.push(("missing_recovery", doc.clone(), "db_recovery_shape"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/recovery/applied", json!({}));
        malformed.push(("applied_not_array", doc.clone(), "db_recovery_applied"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/recovery/skipped", json!({}));
        malformed.push(("skipped_not_array", doc.clone(), "db_recovery_skipped"));
        doc = valid_recovery_json(1, 0, 0, false);
        doc.pointer_mut("/recovery/applied")
            .and_then(Value::as_array_mut)
            .expect("applied array")
            .push(applied_row(0));
        malformed.push(("duplicate_applied", doc.clone(), "db_recovery_duplicate"));
        doc = valid_recovery_json(1, 1, 0, false);
        malformed.push((
            "duplicate_cross_lists",
            doc.clone(),
            "db_recovery_duplicate",
        ));
        doc = valid_recovery_json(1, 0, 0, false);
        replace_pointer(
            &mut doc,
            "/recovery/applied/0/effect_id",
            json!("not-a-uuid"),
        );
        malformed.push(("bad_uuid", doc.clone(), "db_recovery_identity"));
        doc = valid_recovery_json(0, 1, 0, false);
        replace_pointer(
            &mut doc,
            "/recovery/skipped/0/effect_id",
            json!("not-a-uuid"),
        );
        malformed.push(("bad_uuid", doc.clone(), "db_recovery_skipped_identity"));
        doc = valid_recovery_json(1, 0, 0, false);
        replace_pointer(&mut doc, "/recovery/applied/0/kind", json!("bad_kind"));
        malformed.push(("bad_kind", doc.clone(), "db_recovery_row"));
        doc = valid_recovery_json(1, 0, 0, false);
        replace_pointer(&mut doc, "/recovery/applied/0/action", json!("bad_action"));
        malformed.push(("bad_action", doc.clone(), "db_recovery_row"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/recovery/manual_debt", json!(true));
        malformed.push(("manual_bool", doc.clone(), "db_recovery_manual"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/recovery/manual_debt", json!(-1));
        malformed.push(("manual_negative", doc.clone(), "db_recovery_manual"));
        doc = valid0.clone();
        replace_pointer(&mut doc, "/recovery/has_more", json!("true"));
        malformed.push(("has_more_nonbool", doc.clone(), "db_recovery_more"));
        doc = valid0.clone();
        remove_pointer(&mut doc, "/recovery");
        doc["error"] = json!({"code":"recovery_scope_domain"});
        malformed.push(("domain_error", doc.clone(), "db_recovery_domain"));
        doc = valid0.clone();
        remove_pointer(&mut doc, "/recovery");
        doc["error"] = json!({"code":null});
        malformed.push(("bad_version", doc.clone(), "db_recovery_error"));

        for (variant, document, expected_reason) in malformed {
            let actual = parse_reason(&document);
            assert_eq!(
                actual,
                Err(expected_reason.to_owned()),
                "{variant} must fail closed"
            );
            rows.push(row_status(
                &ledger_case("RECOVERY-REPORT", entry, variant),
                "malformed_behaviorally_proven",
                json!({"expected_reason":expected_reason,"shared_spine_entry_replay":entry}),
            ));
        }
    }
    emit(
        "c2_w2_recovery_parse_table_covers_envelope_shape_rows_and_bounds",
        json!({"recovery_rows":rows}),
    );
}

fn recovery_validate_bounds_manual_skipped_and_fail_closed() {
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        for (variant, applied, skipped, manual, has_more) in [
            ("applied0", 0usize, 0usize, 0i64, false),
            ("applied16", 16, 0, 0, true),
            ("has_more_true", 1, 0, 0, true),
            ("has_more_false", 1, 0, 0, false),
            ("manual_only", 0, 0, 3, false),
            ("skipped_only", 0, 2, 0, false),
        ] {
            let mut stats = RoundStats::default();
            stats.skipped = 7.into();
            stats.settled = 11.into();
            let before_skipped = stats.skipped.clone();
            let before_settled = stats.settled.clone();
            let report = RecoveryReport {
                applied,
                skipped,
                manual_debt: manual.into(),
                has_more,
            };
            let validation = validate_recovery(&report, &mut stats).expect("valid report");
            assert_eq!(validation.applied, (applied as i64).into());
            assert_eq!(validation.manual_debt, manual.into());
            assert_eq!(validation.has_more, has_more);
            assert_eq!(stats.recovery_commands, 1.into());
            assert_eq!(stats.recovered, 1.into());
            assert_eq!(stats.recovery_applied, (applied as i64).into());
            assert_eq!(stats.recovery_has_more, has_more);
            assert_eq!(stats.skipped, before_skipped);
            assert_eq!(stats.settled, before_settled);
            rows.push(row_status(
                &ledger_case("RECOVERY-REPORT", entry, variant),
                "behaviorally_proven",
                json!({
                    "applied":applied,"skipped":skipped,"manual_debt":manual,
                    "has_more":has_more,"settled":stats.settled.decimal(),
                    "stats_skipped":stats.skipped.decimal(),
                    "shared_spine_entry_replay":entry
                }),
            ));
        }

        let mut stats = RoundStats::default();
        let report = RecoveryReport {
            applied: 17,
            skipped: 0,
            manual_debt: 0.into(),
            has_more: false,
        };
        let error = validate_recovery(&report, &mut stats).expect_err("applied17 must fail closed");
        assert!(matches!(
            error,
            pg_agent_pump::dispatch::OwnerStopCause::RecoveryMalformed
        ));
        assert_eq!(stats.recovery_commands, 0.into());
        assert_eq!(stats.recovered, 0.into());
        rows.push(row_status(
            &ledger_case("RECOVERY-REPORT", entry, "applied17"),
            "malformed_behaviorally_proven",
            json!({"owner_stop":"RecoveryMalformed","stats_unmutated":true,"shared_spine_entry_replay":entry}),
        ));
    }
    emit(
        "c2_w2_recovery_validate_bounds_manual_skipped_and_fail_closed",
        json!({"recovery_rows":rows}),
    );
}

async fn connect_owner(fake: &FakePg, journal: &Path, registry: Option<Registry>) -> Pump<Idle> {
    let dsn = fake.dsn("c2w2");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w2 fake pg connect");
    let journal = HostJournal::open(journal).expect("w2 journal open");
    let model: Option<ModelOwnerParts> = None;
    Pump::try_new(db, journal, model, registry, PythonPolicy::default()).expect("w2 pump connect")
}

async fn connect_owner_nonce(fake: &FakePg, journal: &Path, nonce: Option<u32>) -> Pump<Idle> {
    let dsn = fake.dsn("c2w2");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w2 fake pg connect");
    let journal = HostJournal::open(journal).expect("w2 journal open");
    Pump::try_new_with_recovery_nonce(db, journal, None, None, PythonPolicy::default(), nonce)
        .expect("w2 nonce pump connect")
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w2 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w2 journal json"))
        .collect()
}

fn operation_sequence(observation: &crate::fake_pg::Observation) -> Vec<Operation> {
    observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended { operation, .. } => Some(*operation),
            _ => None,
        })
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn operation_count(observation: &crate::fake_pg::Observation, wanted: Operation) -> usize {
    operation_sequence(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
}

fn recovery_response(scope: &str, disposition: &str) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "disposition":disposition,
            "recovery":{"scope_id":scope,"applied":[],"skipped":[],"manual_debt":0,"has_more":false}
        })
        .to_string(),
    )
}

fn recovery_domain_counts_nothing_and_replay_shape_is_non_success() {
    let scratch = TempDir::new("w2-recovery-domain");
    let journal = scratch.path().join("host.journal");
    let script = Script::new().on(
        Operation::Recover,
        ResponsePlan::json(
            json!({"v":1,"disposition":"committed","error":{"code":"recovery_scope_domain"}})
                .to_string(),
        ),
    );
    let (observation, stats, validation, rows) = run(async {
        let fake = FakePg::start(script).expect("w2 fake start");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, validation) = pump
            .recover_once(SCOPE)
            .await
            .expect("domain recovery is a non-success outcome, not an owner stop");
        let stats = pump.core().stats().clone();
        drop(pump);
        (
            fake.observation(),
            stats,
            validation,
            journal_rows(&journal),
        )
    });
    assert_eq!(validation.commands, 0.into());
    assert_eq!(validation.applied, 0.into());
    assert_eq!(stats.recovery_commands, 0.into());
    assert_eq!(stats.recovered, 0.into());
    assert_eq!(stats.recovery_applied, 0.into());
    assert_eq!(stats.settled, 0.into());
    assert!(
        rows.is_empty(),
        "domain recovery must not append journal rows"
    );
    assert_eq!(operation_count(&observation, Operation::Recover), 1);
    let mut rows_out = Vec::new();
    for entry in ENTRY_MODES {
        rows_out.push(row_status(
            &ledger_case("RECOVERY-REPORT", entry, "domain_error"),
            "behaviorally_proven",
            json!({
                "owner_outcome":"domain_non_success_zero_validation",
                "journal_rows":0,
                "recovery_commands":stats.recovery_commands.decimal(),
                "shared_spine_entry_replay":entry
            }),
        ));
    }
    emit(
        "c2_w2_recovery_domain_counts_nothing_and_replay_shape_is_non_success",
        json!({"recovery_rows":rows_out}),
    );
}

fn recovery_receipt_lost_same_key_replays_once() {
    let scratch = TempDir::new("w2-recovery-replay");
    let journal = scratch.path().join("host.journal");
    let script = Script::new()
        .on(Operation::Recover, recovery_response(SCOPE, "committed"))
        .on(Operation::Recover, recovery_response(SCOPE, "replay"));
    let (observation, second_stats, second_validation) = run(async {
        let fake = FakePg::start(script).expect("w2 fake start");
        let first_pump = connect_owner_nonce(&fake, &journal, Some(0x0a0b0c0d)).await;
        fake.arm_commit(CommitAction::CloseAfterCommandComplete);
        let first = first_pump.recover_once(SCOPE).await;
        assert!(
            first.is_err(),
            "lost recovery commit receipt must not be counted as success"
        );

        let second_pump = connect_owner_nonce(&fake, &journal, Some(0x0a0b0c0d)).await;
        let (second_pump, validation) = second_pump
            .recover_once(SCOPE)
            .await
            .expect("same-key replay recovery");
        let stats = second_pump.core().stats().clone();
        drop(second_pump);
        (fake.observation(), stats, validation)
    });
    assert_eq!(second_validation.commands, 1.into());
    assert_eq!(second_validation.applied, 0.into());
    assert_eq!(second_stats.recovery_commands, 1.into());
    assert_eq!(second_stats.recovered, 1.into());
    assert_eq!(operation_count(&observation, Operation::Recover), 2);
    assert_eq!(operation_count(&observation, Operation::Settle), 0);
    let keys = observation
        .events
        .iter()
        .filter_map(|event| match event {
            WireEvent::Extended {
                operation: Operation::Recover,
                params,
                ..
            } => params.get(1).and_then(Option::as_deref),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert_eq!(keys.len(), 2);
    assert_eq!(keys[0], keys[1]);
    assert_eq!(
        keys[0],
        "c2-recovery:00000000-0000-0000-0000-000000000001:1:0a0b0c0d"
    );
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        rows.push(row_status(
            &ledger_case("RECOVERY-REPORT", entry, "receipt_lost_replay_same_key"),
            "behaviorally_proven",
            json!({
                "same_key":keys[0],"recovery_rpc_count":2,"settle_rpc_count":0,
                "successful_validation_count":second_stats.recovery_commands.decimal(),
                "shared_spine_entry_replay":entry
            }),
        ));
    }
    emit(
        "c2_w2_recovery_receipt_lost_same_key_replays_once",
        json!({"recovery_rows":rows}),
    );
}

#[derive(Clone)]
struct ParentSeed {
    parent_effect_id: Value,
    ordinal: Value,
    seed: ParentSeedKind,
}

#[derive(Clone)]
enum ParentSeedKind {
    None,
    AssistantPrimary,
    ExplicitFallback,
    MissingProviderId,
}

fn seed_parent_variant(journal: &Path, kind: &ParentSeedKind) {
    if matches!(kind, ParentSeedKind::None) {
        return;
    }
    let request = json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"seed c2 w2 parent"}]},
        "reserve":{"tokens":10000}
    });
    let claim = json!({"attempt":1,"fence":1,"owner":OWNER});
    let result = json!({"final":{"text":"seeded parent"},"usage":{"tokens":5,"wall_ms":0}});
    let outcome =
        json!({"v":1,"class":"success","claim":claim,"body":{"kind":"model_call","result":result}});
    let (assistant, explicit) = match kind {
        ParentSeedKind::AssistantPrimary => (
            json!({"role":"assistant","content":"","tool_calls":[{"id":"assistant-primary-call","name":"c2.fixture","arguments":"{}"}]}),
            json!([{"provider_id":"explicit-must-not-win","provider_name":"c2.fixture","arguments":"{}"}]),
        ),
        ParentSeedKind::ExplicitFallback => (
            Value::Null,
            json!([{"provider_id":"explicit-fallback-call","provider_name":"c2.fixture","arguments":"{}"}]),
        ),
        ParentSeedKind::MissingProviderId => (
            Value::Null,
            json!([{"provider_name":"c2.fixture","arguments":"{}"}]),
        ),
        ParentSeedKind::None => unreachable!(),
    };
    let payload = json!({
        "kind":"model_call","request":request,"claim":claim,"outcome":outcome,
        "http_status":200,"raw_response_base64":"","wall_ms":0,"mapping":result,
        "assistant_message":assistant,"tool_calls":explicit,"reason":null
    });
    let mut seeded = HostJournal::open(journal).expect("w2 parent seed open");
    seeded
        .append(
            "dispatch_finished",
            PARENT_EFFECT,
            &request_digest(&request),
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(&claim)),
        )
        .expect("w2 parent seed append");
    seeded.close().expect("w2 parent seed close");
}

fn tool_effect_row(
    effect: &str,
    request: &Value,
    parent_effect_id: Value,
    ordinal: Value,
) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":RUN,
            "scope_id":SCOPE,
            "kind":"tool_call",
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":LEASE_PLUS,
            "request":request,
            "pin_id":"00000000-0000-0000-0000-0000000000c1",
            "parent_effect_id":parent_effect_id,
            "ordinal":ordinal
        }
    })
}

fn tool_script(
    fixture: &tool_fixture::ApprovedFixture,
    row: &Value,
    settle_status: &str,
    effect: &str,
) -> Script {
    let raw = row.to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(raw.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(raw))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
}

struct ToolFlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    no_io: bool,
    spawned: bool,
}

fn rows_for_effect<'a>(rows: &'a [Value], effect: &str) -> Vec<&'a Value> {
    rows.iter()
        .filter(|row| row.get("effect_id").and_then(Value::as_str) == Some(effect))
        .collect()
}

fn events_for_effect(rows: &[Value], effect: &str) -> Vec<String> {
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
        .unwrap_or_else(|| panic!("missing {event} for {effect}"))
}

fn run_tool_flow(
    fixture: &tool_fixture::ApprovedFixture,
    effect: &str,
    request: &Value,
    parent_effect_id: Value,
    ordinal: Value,
    seed: &ParentSeedKind,
    settle_status: &str,
) -> ToolFlowCapture {
    run_tool_flow_with_registry(
        fixture,
        effect,
        request,
        parent_effect_id,
        ordinal,
        seed,
        settle_status,
        Some(fixture.registry()),
    )
}

#[allow(clippy::too_many_arguments)]
fn run_tool_flow_with_registry(
    fixture: &tool_fixture::ApprovedFixture,
    effect: &str,
    request: &Value,
    parent_effect_id: Value,
    ordinal: Value,
    seed: &ParentSeedKind,
    settle_status: &str,
    registry: Option<Registry>,
) -> ToolFlowCapture {
    let scratch = TempDir::new("w2-tool-flow");
    let journal = scratch.path().join("host.journal");
    seed_parent_variant(&journal, seed);
    let row = tool_effect_row(effect, request, parent_effect_id, ordinal);
    let script = tool_script(fixture, &row, settle_status, effect);
    let _ = fs::remove_file(&fixture.artifacts.marker);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w2 fake start");
        let pump = connect_owner(&fake, &journal, registry).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Tool,
                adapter_timeout_s: None,
                resource_kind: None,
            })
            .await
            .expect("w2 tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w2 unexpected tool claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w2 tool prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("w2 tool run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    ToolFlowCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        stats,
        no_io,
        spawned: fixture.artifacts.marker.exists(),
    }
}

fn parent_seed_for_variant(variant: &str) -> (Value, Value, ParentSeedKind) {
    match variant {
        "no_parent" => (Value::Null, Value::Null, ParentSeedKind::None),
        "bad_parent_id" => (
            json!("00000000-0000-0000-0000-000000000099"),
            json!(0),
            ParentSeedKind::None,
        ),
        "ordinal_bool" => (
            json!(PARENT_EFFECT),
            json!(true),
            ParentSeedKind::ExplicitFallback,
        ),
        "ordinal_nonint" => (
            json!(PARENT_EFFECT),
            json!(0.0),
            ParentSeedKind::ExplicitFallback,
        ),
        "negative_ordinal" => (
            json!(PARENT_EFFECT),
            json!(-1),
            ParentSeedKind::ExplicitFallback,
        ),
        "assistant_primary" => (
            json!(PARENT_EFFECT),
            json!(0),
            ParentSeedKind::AssistantPrimary,
        ),
        "explicit_fallback" => (
            json!(PARENT_EFFECT),
            json!(0),
            ParentSeedKind::ExplicitFallback,
        ),
        "missing_provider_id" => (
            json!(PARENT_EFFECT),
            json!(0),
            ParentSeedKind::MissingProviderId,
        ),
        other => panic!("unknown parent variant {other}"),
    }
}

fn parent_resolution_table_reaches_exact_parent_or_no_io() {
    let fixture = capture_fixture("w2-parent", "python", EntryProtocol::V2Plugin);
    let variants = [
        "no_parent",
        "bad_parent_id",
        "ordinal_bool",
        "ordinal_nonint",
        "negative_ordinal",
        "assistant_primary",
        "explicit_fallback",
        "missing_provider_id",
    ];
    let valid = ["assistant_primary", "explicit_fallback"];
    let mut rows = Vec::new();
    let mut case_index = 0usize;
    for entry in ENTRY_MODES {
        for variant in variants {
            case_index += 1;
            let effect = format!("00000000-0000-0000-0000-{case_index:012x}");
            let (parent, ordinal, seed) = parent_seed_for_variant(variant);
            let expect_valid = valid.contains(&variant);
            let settle = if expect_valid { "succeeded" } else { "unknown" };
            let capture = run_tool_flow(
                &fixture,
                &effect,
                &fixture.tool_request(),
                parent,
                ordinal,
                &seed,
                settle,
            );
            assert_eq!(capture.stats.claimed.decimal(), "1");
            assert_eq!(capture.stats.executed.decimal(), "1");
            assert_eq!(capture.stats.settled.decimal(), "1");
            assert_eq!(
                capture.operations,
                vec![
                    Operation::Claim,
                    Operation::ReadEffect,
                    Operation::ReadOther,
                    Operation::ReadOther,
                    Operation::ReadEffect,
                    Operation::Settle,
                ]
            );
            let events = events_for_effect(&capture.rows, &effect);
            let mut provider_id = Value::Null;
            if expect_valid {
                assert!(!capture.no_io, "{variant} must dispatch");
                assert!(capture.spawned, "{variant} must spawn once");
                assert_eq!(
                    events,
                    vec![
                        "effect_prepared",
                        "dispatch_started",
                        "dispatch_finished",
                        "settlement_committed"
                    ]
                );
                let started = payload_for(&capture.rows, &effect, "dispatch_started");
                provider_id = started
                    .get("provider_tool_call_id")
                    .cloned()
                    .unwrap_or(Value::Null);
                let expected = if variant == "assistant_primary" {
                    "assistant-primary-call"
                } else {
                    "explicit-fallback-call"
                };
                assert_eq!(provider_id.as_str(), Some(expected));
                let finished = payload_for(&capture.rows, &effect, "dispatch_finished");
                assert_eq!(
                    finished.pointer("/outcome/class").and_then(Value::as_str),
                    Some("success")
                );
                assert_eq!(
                    finished.get("parent_effect_id").and_then(Value::as_str),
                    Some(PARENT_EFFECT)
                );
                assert_eq!(finished.get("ordinal").and_then(Value::as_i64), Some(0));
                assert_eq!(
                    finished
                        .pointer("/tool_message/tool_call_id")
                        .and_then(Value::as_str),
                    Some(expected)
                );
            } else {
                assert!(capture.no_io, "{variant} must be missing-parent NoIo");
                assert!(!capture.spawned, "{variant} must not spawn");
                assert_eq!(
                    events,
                    vec![
                        "effect_prepared",
                        "dispatch_finished",
                        "settlement_committed"
                    ]
                );
                let prepared = payload_for(&capture.rows, &effect, "effect_prepared");
                assert_eq!(
                    prepared
                        .pointer("/local_failure/code")
                        .and_then(Value::as_str),
                    Some("missing_parent")
                );
                assert_eq!(
                    prepared
                        .pointer("/local_failure/detail")
                        .and_then(Value::as_str),
                    Some("tool_call_id_missing")
                );
                let finished = payload_for(&capture.rows, &effect, "dispatch_finished");
                assert_eq!(finished.get("no_io").and_then(Value::as_bool), Some(true));
                assert_eq!(
                    finished.pointer("/outcome/class").and_then(Value::as_str),
                    Some("unknown")
                );
            }
            rows.push(row_status(
                &ledger_case("TOOL-PARENT-FINISH", entry, variant),
                "behaviorally_proven",
                json!({
                    "valid_parent":expect_valid,
                    "provider_tool_call_id":provider_id,
                    "journal_events":events,
                    "spawned":capture.spawned,
                    "shared_spine_entry_replay":entry
                }),
            ));
        }
    }
    emit(
        "c2_w2_parent_resolution_table_reaches_exact_parent_or_no_io",
        json!({"tool_parent_rows":rows}),
    );
}

struct OutcomeFixture {
    root: TempDir,
    source: ApprovedSource,
    descriptor: Value,
    descriptor_digest: String,
    adapter_digest: String,
    manifest_digest: String,
    artifacts: tool_fixture::ProcessArtifacts,
    tool_key: String,
    pin_id: String,
    install_id: String,
}

fn outcome_fixture() -> OutcomeFixture {
    let root = TempDir::new("w2-outcome-fixture");
    let runtime = root.path().join("python3");
    let runtime_bytes = fs::read("/usr/bin/python3").expect("python runtime bytes");
    write_private(&runtime, &runtime_bytes, 0o700);
    let artifact = root.path().join("outcome-artifact.py");
    let marker = root.path().join("outcome.marker");
    let marker_literal = serde_json::to_string(&marker.to_string_lossy()).expect("marker json");
    let source = format!(
        r##"import json
import sys
MARKER = {marker_literal}
raw = sys.stdin.read()
with open(MARKER, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
request = json.loads(raw)
mode = request.get("args", {{}}).get("mode", "success")
if mode == "success":
    inner = {{"status":"ok","output":{{"echo":"outcome-success"}},"usage":{{"wall_ms":0}}}}
    sys.stdout.write(json.dumps({{"ok": True, "result": json.dumps(inner, separators=(",", ":"))}}, separators=(",", ":")) + "\n")
elif mode == "failure":
    sys.stdout.write(json.dumps({{"ok": False, "error": "known_failure", "message": "fixture known failure"}}, separators=(",", ":")) + "\n")
    sys.exit(3)
elif mode == "stdout_limit":
    sys.stdout.write("x" * 70000)
else:
    sys.stdout.write("not-json\n")
"##
    );
    write_private(&artifact, source.as_bytes(), 0o600);
    let artifacts = tool_fixture::ProcessArtifacts {
        runtime_digest: sha256_file(&runtime),
        artifact_digest: sha256_file(&artifact),
        runtime,
        artifact,
        marker,
    };
    let adapter_digest = declaration_digest("python", "script", &artifacts.runtime_digest);
    let tool_key = tool_fixture::TOOL_KEY.to_owned();
    let parameters = json!({
        "type":"object",
        "additionalProperties":false,
        "properties":{"mode":{"type":"string","enum":["success","failure","unknown","stdout_limit"]}},
        "required":["mode"]
    });
    let descriptor = json!({
        "tool":{"description":"c2 w2 outcome fixture","parameters":parameters},
        "v":1
    });
    let descriptor_digest = sha256_hex(&legacy_pg_bytes(&descriptor));
    let parameters_hex = hex_encode(&canonical_json_bytes(&parameters));
    let identity = "c2.w2.outcome.install";
    let version = "1";
    let manifest_digest = sha256_hex(b"c2-w2-outcome-manifest");
    let manifest_digest_owned = manifest_digest.clone();
    let install_id = "00000000-0000-0000-0000-0000000000b2".to_owned();
    let pin_id = "00000000-0000-0000-0000-0000000000c1".to_owned();
    let argv = json!([
        artifacts.runtime.to_string_lossy(),
        artifacts.artifact.to_string_lossy()
    ]);
    let entry = json!({
        "adapter_digest":adapter_digest,
        "adapter_id":"c2-w2-outcome-adapter",
        "argv":argv,
        "artifact_digest":artifacts.artifact_digest,
        "cwd":root.path().to_string_lossy(),
        "description":"c2 w2 outcome fixture",
        "descriptor_digest":descriptor_digest,
        "entry_kind":"ApprovedAdapter",
        "environment_allowlist":[],
        "identity":identity,
        "language":"python",
        "manifest_digest":manifest_digest,
        "parameters_hex":parameters_hex,
        "stderr_limit":16384,
        "stdout_limit":65536,
        "timeout_ms":TIMEOUT_MS,
        "tool_key":tool_key,
        "version":version
    });
    let declaration =
        tool_fixture::declaration_value("python", "script", &artifacts.runtime_digest);
    let document = json!({
        "entries":[{"entry":entry,"execution":{"declaration":declaration,"runtime_digest":artifacts.runtime_digest}}],
        "revision":"c2-w2-outcome-revision",
        "v":1
    });
    let raw = canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    let source = ApprovedSource::capture(
        raw,
        &digest,
        "c2-w2-outcome-revision",
        ApprovalOrigin::Bootstrap,
    )
    .expect("w2 outcome approved source");
    OutcomeFixture {
        root,
        source,
        descriptor,
        descriptor_digest,
        adapter_digest,
        manifest_digest: manifest_digest_owned,
        artifacts,
        tool_key,
        pin_id,
        install_id,
    }
}

impl OutcomeFixture {
    fn request(&self, mode: &str) -> Value {
        json!({"key":self.tool_key,"args":{"mode":mode}})
    }

    fn pins_page(&self) -> String {
        json!({
            "v":1,
            "items":[{
                "key":self.tool_key,
                "pin_id":self.pin_id,
                "slot_id":"00000000-0000-0000-0000-0000000000a1",
                "descriptor":self.descriptor,
                "released_at":null,
                "consumer_type":"run",
                "consumer_epoch":1,
                "consumer_run_id":RUN,
                "created_by_effect":PARENT_EFFECT,
                "descriptor_digest":self.descriptor_digest,
                "provider_fiber_id":"00000000-0000-0000-0000-0000000000a2",
                "released_by_effect":null,
                "provider_episode_id":"00000000-0000-0000-0000-0000000000a3",
                "provider_install_id":self.install_id
            }],
            "limit":64,
            "has_more":false,
            "next_cursor":null
        })
        .to_string()
    }

    fn installs_page(&self) -> String {
        json!({
            "v":1,
            "items":[{
                "install_id":self.install_id,
                "identity":"c2.w2.outcome.install",
                "version":"1",
                "manifest_digest":self.manifest_digest,
                "artifact_digest":self.artifacts.artifact_digest,
                "adapter_digest":self.adapter_digest
            }],
            "limit":64,
            "has_more":false,
            "next_cursor":null
        })
        .to_string()
    }
}

fn outcome_tool_script(
    fixture: &OutcomeFixture,
    row: &Value,
    settle_status: &str,
    effect: &str,
) -> Script {
    let raw = row.to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(raw.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(raw))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, settle_status),
        )
}

fn run_outcome_flow(
    fixture: &OutcomeFixture,
    effect: &str,
    request: &Value,
    settle_status: &str,
) -> ToolFlowCapture {
    let scratch = TempDir::new("w2-outcome-flow");
    let journal = scratch.path().join("host.journal");
    seed_parent_finish(&journal, OWNER);
    let row = tool_effect_row(effect, request, json!(PARENT_EFFECT), json!(0));
    let script = outcome_tool_script(fixture, &row, settle_status, effect);
    let _ = fs::remove_file(&fixture.artifacts.marker);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w2 fake start");
        let pump = connect_owner(
            &fake,
            &journal,
            Some(Registry::initial(fixture.source.clone()).expect("w2 outcome registry clone")),
        )
        .await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Tool,
                adapter_timeout_s: None,
                resource_kind: None,
            })
            .await
            .expect("w2 outcome claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w2 outcome claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w2 outcome prepare");
        let no_io = prepared.is_no_io();
        let idle = pump.run_prepared(prepared).await.expect("w2 outcome run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    ToolFlowCapture {
        rows: journal_rows(&journal),
        operations: operation_sequence(&observation),
        stats,
        no_io,
        spawned: fixture.artifacts.marker.exists(),
    }
}

fn finish_tool_success_failure_unknown_shapes_settle_once() {
    let fixture = outcome_fixture();
    let mut rows = Vec::new();
    let mut index = 0usize;
    for entry in ENTRY_MODES {
        for (variant, mode, settle, expected_class, expected_code) in [
            ("tool_success", "success", "succeeded", "success", None),
            (
                "tool_failure",
                "failure",
                "failed",
                "failure",
                Some("known_failure"),
            ),
            (
                "tool_unknown",
                "unknown",
                "unknown",
                "unknown",
                Some("bad_frame"),
            ),
        ] {
            index += 1;
            let effect = format!("00000000-0000-0000-0000-{index:012x}");
            let capture = run_outcome_flow(&fixture, &effect, &fixture.request(mode), settle);
            if capture.no_io {
                let prepared = payload_for(&capture.rows, &effect, "effect_prepared");
                panic!("{variant} unexpected no_io: {prepared}");
            }
            assert!(
                capture.spawned,
                "{variant} must reach the approved tool process"
            );
            assert_eq!(capture.stats.claimed.decimal(), "1");
            assert_eq!(capture.stats.executed.decimal(), "1");
            assert_eq!(capture.stats.settled.decimal(), "1");
            assert_eq!(
                events_for_effect(&capture.rows, &effect),
                vec![
                    "effect_prepared",
                    "dispatch_started",
                    "dispatch_finished",
                    "settlement_committed"
                ]
            );
            let finished = payload_for(&capture.rows, &effect, "dispatch_finished");
            assert_eq!(
                finished.pointer("/outcome/class").and_then(Value::as_str),
                Some(expected_class)
            );
            assert_eq!(
                finished
                    .pointer("/tool_message/tool_call_id")
                    .and_then(Value::as_str),
                Some(PROVIDER_TOOL_CALL)
            );
            assert_eq!(
                finished.get("parent_effect_id").and_then(Value::as_str),
                Some(PARENT_EFFECT)
            );
            assert_eq!(finished.get("ordinal").and_then(Value::as_i64), Some(0));
            if let Some(code) = expected_code {
                assert_eq!(
                    finished
                        .pointer("/outcome/body/result/output/code")
                        .and_then(Value::as_str),
                    Some(code)
                );
            } else {
                assert_eq!(
                    finished
                        .pointer("/outcome/body/result/status")
                        .and_then(Value::as_str),
                    Some("ok")
                );
                assert_eq!(
                    finished
                        .pointer("/outcome/body/result/output/echo")
                        .and_then(Value::as_str),
                    Some("outcome-success")
                );
            }
            let settle_count = capture
                .operations
                .iter()
                .filter(|operation| **operation == Operation::Settle)
                .count();
            assert_eq!(settle_count, 1);
            rows.push(row_status(
                &ledger_case("TOOL-PARENT-FINISH", entry, variant),
                "behaviorally_proven",
                json!({
                    "wire_mode":mode,
                    "outcome_class":expected_class,
                    "result_code":expected_code,
                    "settle_count":settle_count,
                    "shared_spine_entry_replay":entry
                }),
            ));
        }
    }
    emit(
        "c2_w2_finish_tool_success_failure_unknown_shapes_settle_once",
        json!({"tool_finish_rows":rows}),
    );
}

fn schema_text(text: &str) -> SchemaValue {
    SchemaValue::text(text.chars().map(u32::from).collect()).expect("schema text")
}

fn schema_result(status: &str, output: SchemaValue) -> SchemaValue {
    SchemaValue::object(vec![
        ("status", schema_text(status)),
        ("output", output),
        (
            "usage",
            SchemaValue::object(vec![("wall_ms", SchemaValue::integer(0))]).expect("usage"),
        ),
    ])
    .expect("schema result")
}

fn success_output() -> SchemaValue {
    SchemaValue::object(vec![
        ("value", SchemaValue::object(vec![]).expect("value")),
        (
            "content",
            SchemaValue::list(vec![
                SchemaValue::object(vec![
                    ("type", schema_text("text")),
                    ("text", schema_text("ok")),
                ])
                .expect("content block"),
            ])
            .expect("content"),
        ),
    ])
    .expect("success output")
}

fn tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes() {
    let success_class = schema_text("success");
    let valid_result = schema_result("ok", success_output());
    let model_text = schema_text("model visible text");
    let accepted =
        ToolDispatchResult::validate(success_class.view(), valid_result.view(), model_text.view())
            .expect("valid success triple");
    assert_eq!(accepted.class(), "success");

    let non_string_text = SchemaValue::integer(1);
    let rejected = ToolDispatchResult::validate(
        success_class.view(),
        valid_result.view(),
        non_string_text.view(),
    );
    assert!(rejected.is_err(), "non-string model_text must reject");

    let missing_usage = SchemaValue::object(vec![
        ("status", schema_text("ok")),
        ("output", success_output()),
    ])
    .expect("missing usage result");
    let bad_return = ToolDispatchResult::validate(
        success_class.view(),
        missing_usage.view(),
        model_text.view(),
    );
    assert!(bad_return.is_err(), "malformed result shape must reject");

    emit(
        "c2_w2_tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes",
        json!({
            "tool_dispatch_validation":{
                "valid_triple_accepted":true,
                "non_string_model_text_rejected":true,
                "malformed_result_rejected":true,
                "boundary_note":"This is only the public normalized ToolDispatchResult validation boundary. Python dynamic tuple/dict handler-shape dispatch and host handler absence/exception are not represented by the Rust public owner/tool flow and are not closed by this test."
            }
        }),
    );
}

fn w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio() {
    let fixture = capture_fixture("w2b-tool-absent", "python", EntryProtocol::V1Adapter);
    let effect = "00000000-0000-0000-0000-0000000002b1";
    let capture = run_tool_flow_with_registry(
        &fixture,
        effect,
        &fixture.tool_request(),
        json!(PARENT_EFFECT),
        json!(0),
        &ParentSeedKind::AssistantPrimary,
        "committed",
        None,
    );
    let events = events_for_effect(&capture.rows, effect);
    assert_eq!(
        events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ],
        "absent-tool nearest path must be pre-start NoIo settlement"
    );
    assert!(capture.no_io, "absent-tool nearest path is NoIo");
    assert!(!capture.spawned, "absent-tool nearest path must not spawn");
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/output/code")
            .and_then(Value::as_str),
        Some("adapter_absent")
    );

    emit(
        "c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio",
        json!({
            "w2b_residual_probe":{
                "python_row":"C2.TOOL-PARENT-FINISH.*.handler_absent",
                "python_observable":"post-start unknown outcome with result.output.code=tool_handler_absent and a tool_message carrying no content",
                "rust_nearest_observable":"pre-start NoIo failure with result.output.code=adapter_absent, no dispatch_started, no child process, and no tool_message",
                "events":events,
                "spawned":capture.spawned,
                "no_io":capture.no_io,
                "classification":"divergent_evidence_only_not_closure",
                "closure_denied":"Python handler absence is an in-process post-start callback absence; the nearest Rust absence is an owner pre-start adapter absence. This witness must not close handler_absent or _finish_tool:1257."
            }
        }),
    );
}

fn run_outcome_flow_decomposed(
    fixture: &OutcomeFixture,
    effect: &str,
    request: &Value,
    settle_status: &str,
) -> (ToolFlowCapture, Value) {
    let scratch = TempDir::new("w2c-outcome-decomposed");
    let journal = scratch.path().join("host.journal");
    seed_parent_finish(&journal, OWNER);
    let row = tool_effect_row(effect, request, json!(PARENT_EFFECT), json!(0));
    let script = outcome_tool_script(fixture, &row, settle_status, effect);
    let _ = fs::remove_file(&fixture.artifacts.marker);
    let (observation, stats, no_io, report_summary, spawned_before_execute, events_before_execute) =
        run(async {
            let fake = FakePg::start(script).expect("w2c fake start");
            let pump = connect_owner(
                &fake,
                &journal,
                Some(Registry::initial(fixture.source.clone()).expect("w2c registry clone")),
            )
            .await;
            let (pump, outcome) = pump
                .claim_and_reread(ClaimSelection {
                    effect_id: effect.to_owned(),
                    kind: EffectKind::Tool,
                    adapter_timeout_s: None,
                    resource_kind: None,
                })
                .await
                .expect("w2c claim");
            let claimed = match outcome {
                ClaimOutcome::Claimed(claimed) => claimed,
                ClaimOutcome::Conflict => panic!("w2c claim conflict"),
            };
            let (pump, prepared) = pump.prepare_effect(claimed).expect("w2c prepare");
            let no_io = prepared.is_no_io();
            assert!(
                !no_io,
                "w2c valid-parent tool row must prepare for dispatch"
            );
            let stepped = pump.begin_prepared(prepared).expect("w2c begin");
            let Stepped::InFlight(inflight) = stepped else {
                panic!("w2c valid-parent tool row must enter in-flight")
            };
            let spawned_before_execute = fixture.artifacts.marker.exists();
            let events_before_execute = events_for_effect(&journal_rows(&journal), effect);
            let (inflight, report) = inflight.execute_captured().await.expect("w2c execute");
            let report_summary = match &report.outcome {
                DispatchOutcome::Responded { .. } => json!({"disposition":"responded"}),
                DispatchOutcome::KnownNotSent { reason, .. } => {
                    json!({"disposition":"known_not_sent","reason":reason})
                }
                DispatchOutcome::SendUncertain {
                    reason,
                    available_facts,
                    ..
                } => json!({
                    "disposition":"send_uncertain",
                    "reason":reason,
                    "available_facts_present":available_facts.is_some()
                }),
            };
            let idle = inflight.finish_original(report).await.expect("w2c finish");
            let stats = idle.core().stats().clone();
            drop(idle);
            (
                fake.observation(),
                stats,
                no_io,
                report_summary,
                spawned_before_execute,
                events_before_execute,
            )
        });
    (
        ToolFlowCapture {
            rows: journal_rows(&journal),
            operations: operation_sequence(&observation),
            stats,
            no_io,
            spawned: fixture.artifacts.marker.exists(),
        },
        json!({
            "execution_report":report_summary,
            "spawned_before_execute":spawned_before_execute,
            "events_before_execute":events_before_execute
        }),
    )
}

fn w2c_finish_tool_error_routing_prepare_execute_finish_boundary() {
    let fixture = outcome_fixture();
    let effect = "00000000-0000-0000-0000-0000000002c1";
    let (capture, boundary) = run_outcome_flow_decomposed(
        &fixture,
        effect,
        &fixture.request("stdout_limit"),
        "unknown",
    );
    assert!(!capture.no_io, "stdout-limit row must dispatch");
    assert!(!boundary["spawned_before_execute"].as_bool().unwrap());
    assert_eq!(
        boundary["events_before_execute"],
        json!(["effect_prepared", "dispatch_started"]),
        "prepare/begin boundary must be exactly prepared then started before child execution"
    );
    assert!(
        capture.spawned,
        "stdout-limit row must spawn during execute"
    );
    assert_eq!(
        boundary["execution_report"],
        json!({"disposition":"send_uncertain","reason":"stdout_limit","available_facts_present":true})
    );
    assert_eq!(
        events_for_effect(&capture.rows, effect),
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
            Operation::ReadOther,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle
        ]
    );
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("unknown")
    );
    assert_eq!(
        finished.get("reason").and_then(Value::as_str),
        Some("stdout_limit")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/output/code")
            .and_then(Value::as_str),
        Some("stdout_limit")
    );
    assert_eq!(
        finished
            .pointer("/tool_message/tool_call_id")
            .and_then(Value::as_str),
        Some(PROVIDER_TOOL_CALL)
    );

    let control_effect = "00000000-0000-0000-0000-0000000002c2";
    let control = run_outcome_flow(
        &fixture,
        control_effect,
        &fixture.request("success"),
        "succeeded",
    );
    assert!(!control.no_io);
    assert!(control.spawned);
    assert_eq!(
        events_for_effect(&control.rows, control_effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );

    emit(
        "c2_w2c_finish_tool_error_routing_prepare_execute_finish_boundary",
        json!({
            "w2c_tool_error_routing":{
                "python_trigger":"v24/host/worker.py:_finish_tool:1263-1267 routes a non-responded execution outcome into the finish error path before durable finish/settlement",
                "rust_observable":"typed send_uncertain stdout_limit execution outcome reaches finish_original through real owner child-process ingress",
                "boundary":boundary,
                "finish":{"class":"unknown","reason":"stdout_limit","result_code":"stdout_limit","tool_call_id":PROVIDER_TOOL_CALL},
                "events":events_for_effect(&capture.rows,effect),
                "operations":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
                "positive_control":{"effect":control_effect,"spawned":control.spawned,"events":events_for_effect(&control.rows,control_effect)},
                "basis_limit":"typed Rust execution outcome; Python exception identity and host-callback rows are not claimed",
                "not_closed":"_finish_tool fair re-raise 1268/1269, crash_after finished 1289/1290, handler-absent/host-callback dynamic rows, and prepare crash_after started rows"
            }
        }),
    );
}


fn c2_w23_tool_absence_same_effect_bounded_recovery_witness() {
    let fixture = capture_fixture("w23-tool-bounded", "python", EntryProtocol::V1Adapter);
    let effect = "00000000-0000-0000-0000-000000000523";
    let scratch = TempDir::new("w23-tool-bounded");
    let journal = scratch.path().join("host.journal");
    seed_parent_variant(&journal, &ParentSeedKind::AssistantPrimary);
    let parent_request = json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"seed c2 w2 parent"}]},
        "reserve":{"tokens":10000}
    });
    let parent_claim = json!({"attempt":1,"fence":1,"owner":OWNER});
    let parent_settlement = py_json(&json!({
        "outcome":{"class":"success","body":{"kind":"model_call","result":{"final":{"text":"seeded parent"},"usage":{"tokens":5,"wall_ms":0}}}},
        "response":{"v":1,"disposition":"committed","effect_id":PARENT_EFFECT,"emitted":[],"revision":0}
    }));
    let mut seeded = HostJournal::open(&journal).expect("w23 parent settlement open");
    seeded
        .append(
            "settlement_committed",
            PARENT_EFFECT,
            &request_digest(&parent_request),
            &parent_settlement,
            Some(RUN),
            Some(&py_json(&parent_claim)),
        )
        .expect("w23 parent settlement append");
    seeded.close().expect("w23 parent settlement close");
    let row = tool_effect_row(
        effect,
        &fixture.tool_request(),
        json!(PARENT_EFFECT),
        json!(0),
    );
    let script = tool_script(&fixture, &row, "committed", effect);
    let _ = fs::remove_file(&fixture.artifacts.marker);
    let capture = run(async {
        let fake = FakePg::start(script).expect("w23 tool bounded fake pg");
        let pump = connect_owner(&fake, &journal, None).await;
        let (pump, outcome) = pump
            .claim_and_reread(ClaimSelection {
                effect_id: effect.to_owned(),
                kind: EffectKind::Tool,
                adapter_timeout_s: None,
                resource_kind: None,
            })
            .await
            .expect("w23 tool bounded claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w23 tool bounded claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w23 tool bounded prepare");
        assert!(prepared.is_no_io(), "absent tool adapter must remain pre-start NoIo");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w23 tool bounded noio run");
        let before = fake.observation();
        let before_journal_rows = journal_rows(&journal).len();
        let before_claims = operation_count(&before, Operation::Claim);
        let before_settles = operation_count(&before, Operation::Settle);
        let before_read_other = operation_count(&before, Operation::ReadOther);
        let (idle, validation) = idle
            .recover_once(SCOPE)
            .await
            .expect("w23 tool bounded recovery");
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
    assert_eq!(before_claims, 1);
    assert_eq!(before_settles, 1);
    assert_eq!(operation_count(&after, Operation::Claim), before_claims);
    assert_eq!(operation_count(&after, Operation::Settle), before_settles);
    assert_eq!(operation_count(&after, Operation::ReadOther), before_read_other);
    assert_eq!(operation_count(&after, Operation::Recover), 1);
    assert_eq!(rows.len(), before_journal_rows);
    assert_eq!(recovery_commands, "1");
    assert_eq!(recovery_applied, "0");
    assert!(!fixture.artifacts.marker.exists(), "NoIo row must not spawn the tool child");
    assert_eq!(stats.settled.decimal(), "1");
    let events = events_for_effect(&rows, effect);
    assert_eq!(
        events,
        vec!["effect_prepared", "dispatch_finished", "settlement_committed"]
    );
    let finished = payload_for(&rows, effect, "dispatch_finished");
    assert_eq!(finished.pointer("/outcome/class").and_then(Value::as_str), Some("failure"));
    emit(
        "c2_w23_tool_absence_same_effect_bounded_recovery_witness",
        json!({
            "effect_id":effect,
            "scenario":"adapter absent pre-start NoIo followed by same-effect owner recovery scan",
            "pre_recovery":{"claim_count":before_claims,"settle_count":before_settles,"read_other_count":before_read_other,"journal_row_count":before_journal_rows},
            "post_recovery":{"claim_count":operation_count(&after,Operation::Claim),"settle_count":operation_count(&after,Operation::Settle),"read_other_count":operation_count(&after,Operation::ReadOther),"recover_count":operation_count(&after,Operation::Recover),"journal_row_count":rows.len(),"recovery_commands":recovery_commands,"recovery_applied":recovery_applied},
            "journal_events":events,
            "child_spawned":fixture.artifacts.marker.exists(),
            "bounded_next_round":"same terminal effect is not reprocessed; one explicit owner recovery round emits only Recover and no duplicate claim/settle/child effect",
            "python_divergence":"exact Python tool handler absence is post-start unknown/tool_handler_absent; authorized Rust absence witness is pre-start adapter_absent and that divergence is disclosed"
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w2",
        "c2_w2_recovery_parse_table_covers_envelope_shape_rows_and_bounds",
        "c2_spine::cases_w2::c2_w2_recovery_parse_table_covers_envelope_shape_rows_and_bounds",
        recovery_parse_table_covers_envelope_shape_rows_and_bounds,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_recovery_validate_bounds_manual_skipped_and_fail_closed",
        "c2_spine::cases_w2::c2_w2_recovery_validate_bounds_manual_skipped_and_fail_closed",
        recovery_validate_bounds_manual_skipped_and_fail_closed,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_recovery_domain_counts_nothing_and_replay_shape_is_non_success",
        "c2_spine::cases_w2::c2_w2_recovery_domain_counts_nothing_and_replay_shape_is_non_success",
        recovery_domain_counts_nothing_and_replay_shape_is_non_success,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_recovery_receipt_lost_same_key_replays_once",
        "c2_spine::cases_w2::c2_w2_recovery_receipt_lost_same_key_replays_once",
        recovery_receipt_lost_same_key_replays_once,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_parent_resolution_table_reaches_exact_parent_or_no_io",
        "c2_spine::cases_w2::c2_w2_parent_resolution_table_reaches_exact_parent_or_no_io",
        parent_resolution_table_reaches_exact_parent_or_no_io,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_finish_tool_success_failure_unknown_shapes_settle_once",
        "c2_spine::cases_w2::c2_w2_finish_tool_success_failure_unknown_shapes_settle_once",
        finish_tool_success_failure_unknown_shapes_settle_once,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2_tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes",
        "c2_spine::cases_w2::c2_w2_tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes",
        tool_dispatch_result_validation_boundary_accepts_and_rejects_exact_shapes,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio",
        "c2_spine::cases_w2::c2_w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio",
        w2b_tool_handler_absent_nearest_rust_path_is_prestart_noio,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w23_tool_absence_same_effect_bounded_recovery_witness",
        "c2_spine::cases_w2::c2_w23_tool_absence_same_effect_bounded_recovery_witness",
        c2_w23_tool_absence_same_effect_bounded_recovery_witness,
    ),
    crate::evidence::Case::new(
        "w2",
        "c2_w2c_finish_tool_error_routing_prepare_execute_finish_boundary",
        "c2_spine::cases_w2::c2_w2c_finish_tool_error_routing_prepare_execute_finish_boundary",
        w2c_finish_tool_error_routing_prepare_execute_finish_boundary,
    ),
];
