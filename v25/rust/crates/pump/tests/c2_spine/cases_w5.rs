#![allow(dead_code)]

//! W5 claim and owner coverage packet.
//! Single/fair rows are shared-spine logical replays. They are not evidence of
//! a C3 fair scheduler, concurrent round execution, or a live PostgreSQL server.

use std::fs;
use std::path::{Path, PathBuf};

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::OwnerEpoch;
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::{ModelOwnerParts, OwnerStopCause, Stepped};
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump, ResourceKind,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret, build};
use pg_agent_pump::types::{DispatchOutcome, RoundStats};
use serde_json::{Value, json};

use crate::fake_pg::{CommitAction, FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::{run, sha256_hex};
use crate::tool_fixture::{EntryProtocol, capture_fixture, py_json};

const OWNER: &str = "c2-w5-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const OTHER_SCOPE: &str = "00000000-0000-0000-0000-000000000002";
const EFFECT: &str = "00000000-0000-0000-0000-000000000501";
const OTHER_EFFECT: &str = "00000000-0000-0000-0000-000000000502";
const LEASE_FAR: &str = "2000-01-02T00:00:00+00:00";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_w5","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"w5-ok","reasoning_content":"w5 reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

const TEST_CONFLICTS: &str = "c2_w5_claim_error_and_deferred_conflicts_are_owner_level_skips";
const TEST_ENVELOPE: &str =
    "c2_w5_claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs";
const TEST_REREAD: &str =
    "c2_w5_claim_original_token_reread_table_covers_error_ready_and_replacement";
const TEST_RECEIPT: &str = "c2_w5_claim_commit_receipt_loss_is_uncertain_owner_stop_before_work";
const TEST_OWNER: &str =
    "c2_w5_owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch";
const TEST_OWNER_SCOPE: &str =
    "c2_w5b_owner_scope_resource_divergence_and_same_scope_operation_probes";
const TEST_OWNER_CAPTURE: &str =
    "c2_w5b_owner_capture_mutation_registry_replacement_reachability_probes";
const TEST_OWNER_BUSY: &str = "c2_w5b_owner_busy_second_writer_journal_exclusivity_probe";
const TEST_CLAIM_PREPARE_EXECUTE_SPLIT: &str = "c2_w5c_claim_prepare_execute_split_owner_flow";

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w5 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w5-evidence"));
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

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("w5", name)
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn cleanup(root: &Path) {
    crate::support::cleanup(root);
}

fn journal_rows(path: &Path) -> Vec<Value> {
    if !path.exists() {
        return Vec::new();
    }
    fs::read_to_string(path)
        .expect("w5 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w5 journal json"))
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

fn operation_names(operations: &[Operation]) -> Vec<String> {
    operations.iter().map(|op| format!("{op:?}")).collect()
}

fn claim_json(attempt: u64, fence: u64) -> Value {
    json!({"attempt":attempt,"fence":fence,"owner":OWNER})
}

fn claim_response(disposition: &str, claim: Value) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "disposition":disposition,
            "effect_id":EFFECT,
            "emitted":[],
            "revision":0,
            "claim":claim
        })
        .to_string(),
    )
}

fn claim_error(code: &str) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "error":{"code":code,"detail":{}}
        })
        .to_string(),
    )
}

fn effect_row(effect: &str, request: &Value) -> Value {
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
            "replay_policy":"no_replay",
            "request":request
        }
    })
}

fn simple_effect_row(effect: &str) -> String {
    effect_row(effect, &json!({})).to_string()
}

fn success_script(row: String) -> Script {
    Script::new()
        .with_server_micros(0)
        .on(
            Operation::Claim,
            claim_response("committed", claim_json(1, 1)),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadEffect, ResponsePlan::json(row))
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2w5");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w5 fake pg connect");
    let journal = HostJournal::open(journal).expect("w5 journal open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("w5 pump new")
}

fn selection(effect: &str) -> ClaimSelection {
    ClaimSelection {
        effect_id: effect.to_owned(),
        kind: EffectKind::Model,
        adapter_timeout_s: Some(30.0),
        resource_kind: None,
    }
}

fn claim_response_for(effect: &str, disposition: &str, claim: Value) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v":1,
            "disposition":disposition,
            "effect_id":effect,
            "emitted":[],
            "revision":0,
            "claim":claim
        })
        .to_string(),
    )
}

fn scoped_effect_row(effect: &str, scope: &str, kind: &str, request: &Value) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":null,
            "scope_id":scope,
            "kind":kind,
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":LEASE_FAR,
            "replay_policy":"no_replay",
            "request":request
        }
    })
}

fn resource_request_for(
    fixture: &crate::tool_fixture::ApprovedFixture,
    kind: ResourceKind,
) -> Value {
    match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => json!({
            "install_id":fixture.install_id,
            "reservation":"reservation-c2-w5b"
        }),
        ResourceKind::InspectResource => json!({
            "install_id":fixture.install_id,
            "target":"known",
            "target_reservation":"reservation-c2-w5b"
        }),
    }
}

fn resource_probe_script(
    fixture: &crate::tool_fixture::ApprovedFixture,
    effect: &str,
    kind: ResourceKind,
    scope: &str,
) -> Script {
    let request = resource_request_for(fixture, kind);
    let row = scoped_effect_row(effect, scope, kind.as_str(), &request).to_string();
    Script::new()
        .with_server_micros(0)
        .on(
            Operation::Claim,
            claim_response_for(effect, "committed", claim_json(1, 1)),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "succeeded"),
        )
}

fn child_dir_count(root: &Path) -> usize {
    if !root.exists() {
        return 0;
    }
    fs::read_dir(root)
        .expect("w5 transport root read")
        .filter(|entry| {
            entry
                .as_ref()
                .is_ok_and(|entry| entry.file_name().to_string_lossy().starts_with("child-"))
        })
        .count()
}

fn journal_events_for(rows: &[Value], effect: &str) -> Vec<String> {
    rows.iter()
        .filter(|row| {
            row.get("effect")
                .or_else(|| row.get("effect_id"))
                .and_then(Value::as_str)
                == Some(effect)
        })
        .filter_map(|row| {
            row.get("event_type")
                .or_else(|| row.get("event"))
                .and_then(Value::as_str)
                .map(str::to_owned)
        })
        .collect()
}

#[derive(Clone)]
struct ClaimProbe {
    outcome: String,
    stop_cause: Option<String>,
    stats: RoundStats,
    operations: Vec<Operation>,
    journal_count: usize,
    commit_injected: bool,
    claimed_token: Option<Value>,
}

async fn claim_probe_inner(
    label: &str,
    script: Script,
    commit_action: Option<CommitAction>,
) -> ClaimProbe {
    let root = scratch(label);
    let journal = journal_path(&root);
    let fake = FakePg::start(script).expect("w5 fake pg start");
    let pump = connect_owner(&fake, &journal, None).await;
    if let Some(action) = commit_action {
        fake.arm_commit(action);
    }
    let result = pump.claim_and_reread(selection(EFFECT)).await;
    let (outcome, stop_cause, stats, claimed_token) = match result {
        Ok((pump, ClaimOutcome::Conflict)) => (
            "conflict".to_owned(),
            None,
            pump.core().stats().clone(),
            None,
        ),
        Ok((pump, ClaimOutcome::Claimed(claimed))) => {
            let token = claimed.token().value();
            (
                "claimed".to_owned(),
                None,
                pump.core().stats().clone(),
                Some(token),
            )
        }
        Err(stop) => (
            "owner_stop".to_owned(),
            Some(format!("{:?}", stop.cause)),
            stop.partial_stats.as_ref().clone(),
            None,
        ),
    };
    let observation = fake.observation();
    let probe = ClaimProbe {
        outcome,
        stop_cause,
        stats,
        operations: operation_sequence(&observation),
        journal_count: journal_rows(&journal).len(),
        commit_injected: observation.events.iter().any(|event| {
            matches!(event, WireEvent::CommitInjected { action, .. } if Some(*action) == commit_action)
        }),
        claimed_token,
    };
    cleanup(&root);
    probe
}

fn claim_probe(label: &str, script: Script, commit_action: Option<CommitAction>) -> ClaimProbe {
    run(claim_probe_inner(label, script, commit_action))
}

fn probe_detail(probe: &ClaimProbe) -> Value {
    json!({
        "outcome":probe.outcome,
        "stop_cause":probe.stop_cause,
        "operations":operation_names(&probe.operations),
        "journal_rows":probe.journal_count,
        "stats":{
            "claimed":probe.stats.claimed.decimal(),
            "executed":probe.stats.executed.decimal(),
            "settled":probe.stats.settled.decimal(),
            "skipped":probe.stats.skipped.decimal(),
            "claim_conflicts":probe.stats.claim_conflicts.decimal(),
            "idle":probe.stats.idle
        },
        "commit_injected":probe.commit_injected,
        "claimed_token":probe.claimed_token
    })
}

fn both_entry_rows(
    family: &str,
    entry: &str,
    status: &str,
    detail: Value,
    blocker: Option<&str>,
) -> Vec<Value> {
    ["single", "fair"]
        .into_iter()
        .map(|entry_mode| {
            let case_id = ledger_case(family, entry_mode, entry);
            if let Some(blocker) = blocker {
                row_status(
                    &case_id,
                    "unbound",
                    json!({"blocker":blocker,"observed_supporting_evidence":detail.clone()}),
                )
            } else {
                row_status(&case_id, status, detail.clone())
            }
        })
        .collect()
}

fn expect_conflict(probe: &ClaimProbe, expected_ops: &[Operation], counted: bool) {
    assert_eq!(probe.outcome, "conflict");
    assert_eq!(probe.operations, expected_ops);
    assert_eq!(probe.journal_count, 0);
    if counted {
        assert_eq!(probe.stats.claim_conflicts.decimal(), "1");
        assert_eq!(probe.stats.skipped.decimal(), "1");
    } else {
        assert_eq!(probe.stats.claim_conflicts.decimal(), "0");
        assert_eq!(probe.stats.skipped.decimal(), "0");
    }
    assert_eq!(probe.stats.claimed.decimal(), "0");
}

fn expect_stop(probe: &ClaimProbe, cause: OwnerStopCause, expected_ops: &[Operation]) {
    assert_eq!(probe.outcome, "owner_stop");
    assert_eq!(probe.stop_cause, Some(format!("{cause:?}")));
    assert_eq!(probe.operations, expected_ops);
    assert_eq!(probe.journal_count, 0);
    assert!(probe.stats.executed.decimal() == "0");
    assert!(probe.stats.settled.decimal() == "0");
}

fn claim_error_and_deferred_conflicts_are_owner_level_skips() {
    let rows = [
        (
            "domain_error",
            claim_error("effect_id_conflict"),
            true,
            None,
        ),
        (
            "deferred",
            claim_response("deferred", Value::Null),
            true,
            None,
        ),
        ("invalid_args_race", claim_error("invalid_args"), true, None),
        (
            "stale_claim_changed",
            claim_error("stale_claim"),
            true,
            None,
        ),
        (
            "stale_claim_unexplained",
            claim_error("stale_claim"),
            true,
            None,
        ),
    ];
    let mut case_rows = Vec::new();
    let mut probes = Vec::new();
    for (entry, response, counted, blocker) in rows {
        let script = Script::new()
            .with_server_micros(0)
            .on(Operation::Claim, response);
        let probe = claim_probe(&format!("conflict-{entry}"), script, None);
        expect_conflict(&probe, &[Operation::Claim], counted);
        let mut detail = probe_detail(&probe);
        if matches!(
            entry,
            "invalid_args_race" | "stale_claim_changed" | "stale_claim_unexplained"
        ) {
            detail["merged_spine_disclosure"] = json!(
                "OQ-3A merged_spine binding: the wire error and owner-level conflict skip are machine-observed; Python post-error reread substates are not reconstructed or claimed. Selection-input equivalence is required from the separate single/fair owner-stub artifact."
            );
            detail["python_substate_reconstructed"] = json!(false);
        }
        case_rows.extend(both_entry_rows(
            "CLAIM",
            entry,
            "pass",
            detail.clone(),
            blocker,
        ));
        probes.push(json!({"entry":entry,"detail":detail}));
    }
    emit(
        TEST_CONFLICTS,
        json!({
            "entries":probes,
            "case_rows":case_rows,
            "phase_equivalence":"single/fair rows replay identical selection input through the same shared spine; no fair scheduler claim",
            "merged_spine_note":"post-error reread distinctions in the original fair helper are not invented"
        }),
    );
}

fn claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs() {
    let mut case_rows = Vec::new();
    let mut entries = Vec::new();

    let committed = claim_probe(
        "envelope-committed",
        success_script(simple_effect_row(EFFECT)),
        None,
    );
    assert_eq!(committed.outcome, "claimed");
    assert_eq!(
        committed.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ]
    );
    assert_eq!(committed.stats.claimed.decimal(), "1");
    assert_eq!(committed.journal_count, 0);
    let detail = probe_detail(&committed);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "committed_same_token",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"committed_same_token","detail":detail}));

    let malformed = claim_probe(
        "envelope-malformed",
        Script::new()
            .with_server_micros(0)
            .on(Operation::Claim, ResponsePlan::malformed_jsonb()),
        None,
    );
    expect_stop(
        &malformed,
        OwnerStopCause::ProtocolUnknown,
        &[Operation::Claim],
    );
    let detail = probe_detail(&malformed);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "malformed_envelope",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"malformed_envelope","detail":detail}));

    let mismatch_response = ResponsePlan::json(
        json!({
            "v":1,
            "disposition":"committed",
            "effect_id":OTHER_EFFECT,
            "emitted":[],
            "revision":0,
            "claim":claim_json(1,1)
        })
        .to_string(),
    );
    let mismatched = claim_probe(
        "envelope-claim-effect-mismatch",
        Script::new()
            .with_server_micros(0)
            .on(Operation::Claim, mismatch_response)
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(simple_effect_row(EFFECT)),
            )
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(simple_effect_row(EFFECT)),
            ),
        None,
    );
    expect_stop(
        &mismatched,
        OwnerStopCause::InvariantViolation,
        &[Operation::Claim],
    );
    let detail = probe_detail(&mismatched);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "effect_id_mismatch",
        "pass",
        detail.clone(),
        Some(
            "OD-3 repaired target behavior: the shared spine rejects the strict fair-path claim-envelope identity mismatch before reread, journal writes, or execution; the legacy single Python path lacks this check, so the original divergence record is preserved in the OD-3 repair report",
        ),
    ));
    entries.push(json!({"entry":"effect_id_mismatch_claim_response","detail":detail}));

    let nontext_response = ResponsePlan::json(
        json!({
            "v":1,
            "disposition":"committed",
            "effect_id":{"unexpected":"object"},
            "emitted":[],
            "revision":0,
            "claim":claim_json(1,1)
        })
        .to_string(),
    );
    let nontext = claim_probe(
        "envelope-claim-effect-nontext",
        Script::new()
            .with_server_micros(0)
            .on(Operation::Claim, nontext_response)
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(simple_effect_row(EFFECT)),
            )
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(simple_effect_row(EFFECT)),
            ),
        None,
    );
    expect_stop(
        &nontext,
        OwnerStopCause::InvariantViolation,
        &[Operation::Claim],
    );
    entries.push(json!({
        "entry":"effect_id_present_nontext_negative_control",
        "detail":probe_detail(&nontext),
        "observed":"present non-text effect_id is not equal to the selected UUID text and fails closed before reread"
    }));

    for (entry, response, python_strict_behavior) in [
        (
            "deferred_with_token",
            json!({
                "v":1,
                "disposition":"deferred",
                "effect_id":EFFECT,
                "emitted":[],
                "revision":0,
                "claim":claim_json(1,1)
            }),
            "strict fair Python raises HostContractError for deferred-with-token",
        ),
        (
            "unknown_disposition",
            json!({
                "v":1,
                "disposition":"indeterminate",
                "effect_id":EFFECT,
                "emitted":[],
                "revision":0,
                "claim":claim_json(1,1)
            }),
            "strict fair Python raises HostContractError for an unknown claim disposition",
        ),
    ] {
        let probe = claim_probe(
            &format!("envelope-{entry}"),
            Script::new()
                .with_server_micros(0)
                .on(Operation::Claim, ResponsePlan::json(response.to_string())),
            None,
        );
        expect_conflict(&probe, &[Operation::Claim], true);
        entries.push(json!({
            "entry":entry,
            "detail":probe_detail(&probe),
            "python_strict_behavior":python_strict_behavior,
            "rust_observed":"ordinary owner-level conflict skip before reread or work",
            "binding_disposition":"evidence_only_not_bound; Rust merges this malformed strict-fair envelope into the normal non-committed conflict path rather than raising the Python contract error"
        }));
    }

    let bad_bool = claim_probe(
        "envelope-token-bool",
        Script::new()
            .with_server_micros(0)
            .on(Operation::Claim, claim_response("committed", json!(true))),
        None,
    );
    expect_stop(
        &bad_bool,
        OwnerStopCause::InvariantViolation,
        &[Operation::Claim],
    );
    let detail = probe_detail(&bad_bool);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "bad_token_bool",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"bad_token_bool","detail":detail}));

    let bad_fence = claim_probe(
        "envelope-bad-fence",
        Script::new().with_server_micros(0).on(
            Operation::Claim,
            claim_response("committed", claim_json(1, 2)),
        ),
        None,
    );
    expect_stop(
        &bad_fence,
        OwnerStopCause::InvariantViolation,
        &[Operation::Claim],
    );
    let detail = probe_detail(&bad_fence);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "bad_fence",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"bad_fence","detail":detail}));

    emit(
        TEST_ENVELOPE,
        json!({
            "entries":entries,
            "case_rows":case_rows,
            "token_validation":"attempt/fence/owner are parsed as a closed three-key exact integer object; malformed and relation-invalid claims stop before any reread or work",
            "effect_id_disclosure":"OD-3 repaired target behavior: present wrong-text and present non-text claim-response effect_id values are fail-closed before reread; original W5b divergence evidence is preserved in the OD-3 repair report",
            "strict_fair_envelope_residuals":"deferred-with-token and unknown-disposition inputs are characterized but not bound because the Rust shared spine returns ordinary conflict while strict fair Python raises HostContractError"
        }),
    );
}

fn claim_original_token_reread_table_covers_error_ready_and_replacement() {
    let mut case_rows = Vec::new();
    let mut entries = Vec::new();
    let valid = simple_effect_row(EFFECT);

    let error_probe = claim_probe(
        "reread-db-error",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(
                Operation::ReadEffect,
                ResponsePlan::db_error("XX000", "w5 reread db error"),
            ),
        None,
    );
    expect_stop(
        &error_probe,
        OwnerStopCause::DbFailure,
        &[Operation::Claim, Operation::ReadEffect],
    );
    let detail = probe_detail(&error_probe);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "reread_error",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"reread_error_initial_db_error","detail":detail}));

    let mut ready_value = effect_row(EFFECT, &json!({}));
    ready_value["effect"]["status"] = json!("ready");
    let initial_ready = claim_probe(
        "reread-initial-ready",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(ready_value.to_string()),
            ),
        None,
    );
    expect_conflict(
        &initial_ready,
        &[Operation::Claim, Operation::ReadEffect],
        false,
    );
    let detail = probe_detail(&initial_ready);
    entries.push(json!({"entry":"reread_ready_initial","detail":detail.clone()}));

    let final_ready = claim_probe(
        "reread-final-ready",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(Operation::ReadEffect, ResponsePlan::json(valid.clone()))
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(ready_value.to_string()),
            ),
        None,
    );
    expect_conflict(
        &final_ready,
        &[
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
        ],
        false,
    );
    let detail = probe_detail(&final_ready);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "reread_ready",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"reread_ready_final","detail":detail}));

    let mut replaced_value = effect_row(EFFECT, &json!({}));
    replaced_value["effect"]["attempt_no"] = json!(2);
    let initial_replaced = claim_probe(
        "reread-initial-replaced",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(replaced_value.to_string()),
            ),
        None,
    );
    expect_conflict(
        &initial_replaced,
        &[Operation::Claim, Operation::ReadEffect],
        false,
    );
    let detail = probe_detail(&initial_replaced);
    entries.push(json!({"entry":"reread_replaced_initial","detail":detail.clone()}));

    let final_replaced = claim_probe(
        "reread-final-replaced",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(Operation::ReadEffect, ResponsePlan::json(valid.clone()))
            .on(
                Operation::ReadEffect,
                ResponsePlan::json(replaced_value.to_string()),
            ),
        None,
    );
    expect_conflict(
        &final_replaced,
        &[
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
        ],
        false,
    );
    let detail = probe_detail(&final_replaced);
    case_rows.extend(both_entry_rows(
        "CLAIM",
        "reread_replaced",
        "pass",
        detail.clone(),
        None,
    ));
    entries.push(json!({"entry":"reread_replaced_final","detail":detail}));

    let wrong_identity = simple_effect_row(OTHER_EFFECT);
    let identity_probe = claim_probe(
        "reread-final-effect-mismatch",
        Script::new()
            .with_server_micros(0)
            .on(
                Operation::Claim,
                claim_response("committed", claim_json(1, 1)),
            )
            .on(Operation::ReadEffect, ResponsePlan::json(valid))
            .on(Operation::ReadEffect, ResponsePlan::json(wrong_identity)),
        None,
    );
    expect_stop(
        &identity_probe,
        OwnerStopCause::InvariantViolation,
        &[
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect,
        ],
    );
    entries.push(json!({
        "entry":"reread_final_effect_id_mismatch_supporting_negative_control",
        "detail":probe_detail(&identity_probe)
    }));

    emit(
        TEST_REREAD,
        json!({
            "entries":entries,
            "case_rows":case_rows,
            "operation_order":"claim is followed by the original-token reread and, when the first reread remains valid, one final reread before any preparation or journal write",
            "conflict_stats_note":"reread conflicts are normal owner-level conflicts in the Rust shared spine but are not double-counted in skipped/claim_conflicts because no successful claim admission occurred"
        }),
    );
}

fn claim_commit_receipt_loss_is_uncertain_owner_stop_before_work() {
    let probe = claim_probe(
        "commit-receipt-lost",
        Script::new().with_server_micros(0).on(
            Operation::Claim,
            claim_response("committed", claim_json(1, 1)),
        ),
        Some(CommitAction::CloseAfterCommandComplete),
    );
    expect_stop(&probe, OwnerStopCause::ProtocolUnknown, &[Operation::Claim]);
    assert!(probe.commit_injected);
    let detail = probe_detail(&probe);
    let case_rows = both_entry_rows(
        "CLAIM",
        "claim_commit_receipt_lost",
        "pass",
        detail.clone(),
        None,
    );
    emit(
        TEST_RECEIPT,
        json!({
            "entry":detail,
            "case_rows":case_rows,
            "uncertainty":"the fake server closes after COMMIT CommandComplete but before ReadyForQuery, so the owner cannot prove whether the claim receipt committed; fail-closed owner stop occurs before any reread, preparation, journal write, or external IO"
        }),
    );
}

fn valid_model_request() -> Value {
    json!({
        "cause":"start",
        "input":{"messages":[
            {"role":"system","content":"w5 system seed"},
            {"role":"user","content":"w5 user seed"}
        ]},
        "reserve":{"tokens":10000}
    })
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
        secret: Some(Secret::new("c2-w5-test-secret")),
        priced_at: At::Naive,
    }
}

fn claim_prepare_execute_split_owner_flow() {
    let evidence = run(async {
        let root = scratch("claim-prepare-only-half");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let fake = FakePg::start(success_script(row)).expect("w5c prepare-only fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, outcome) = pump
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5c prepare-only claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5c prepare-only claim conflict"),
        };
        let (pump, prepared) = pump
            .prepare_effect(claimed)
            .expect("w5c prepare-only prepare");
        assert!(
            !prepared.is_no_io(),
            "prepare-only control must reach a dispatch-capable prepared state"
        );
        drop(prepared);
        drop(pump);
        let prepare_operations = operation_sequence(&fake.observation());
        let prepare_rows = journal_rows(&journal);
        let prepare_events = journal_events_for(&prepare_rows, EFFECT);
        assert_eq!(
            prepare_operations,
            vec![
                Operation::Claim,
                Operation::ReadEffect,
                Operation::ReadEffect
            ]
        );
        assert_eq!(prepare_events, vec!["effect_prepared"]);
        assert_eq!(child_dir_count(&transport_root), 0);
        let prepare_only = json!({
            "ordered_db_operations":operation_names(&prepare_operations),
            "journal_events":prepare_events,
            "journal_write_count":prepare_rows.len(),
            "provider_child_count":child_dir_count(&transport_root),
            "settle_rpc_count":prepare_operations.iter().filter(|operation| **operation == Operation::Settle).count(),
            "observed":"claim+reread followed by durable prepare only; no dispatch_started, execution, or settlement"
        });
        cleanup(&root);

        let root = scratch("claim-execute-half");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let script = success_script(row).on(
            Operation::Settle,
            Script::settle_committed(EFFECT, "succeeded"),
        );
        let fake = FakePg::start(script).expect("w5c execute fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, outcome) = pump
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5c execute claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5c execute claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w5c execute prepare");
        let idle = pump
            .run_prepared(prepared)
            .await
            .expect("w5c execute run prepared");
        let stats = idle.core().stats().clone();
        drop(idle);
        let execute_operations = operation_sequence(&fake.observation());
        let execute_rows = journal_rows(&journal);
        let execute_events = journal_events_for(&execute_rows, EFFECT);
        assert_eq!(
            execute_operations,
            vec![
                Operation::Claim,
                Operation::ReadEffect,
                Operation::ReadEffect,
                Operation::Settle,
            ]
        );
        assert_eq!(
            execute_events,
            vec![
                "effect_prepared",
                "dispatch_started",
                "dispatch_finished",
                "settlement_committed"
            ]
        );
        assert_eq!(child_dir_count(&transport_root), 1);
        assert_eq!(stats.executed.decimal(), "1");
        assert_eq!(stats.settled.decimal(), "1");
        let execute = json!({
            "ordered_db_operations":operation_names(&execute_operations),
            "journal_events":execute_events,
            "journal_write_count":execute_rows.len(),
            "provider_child_count":child_dir_count(&transport_root),
            "executed":stats.executed.decimal(),
            "settled":stats.settled.decimal(),
            "observed":"the same prepared state continues into exactly one execution and one settlement; settle is the final DB operation"
        });
        cleanup(&root);
        json!({"prepare_only_half":prepare_only,"execute_half":execute})
    });

    emit(
        TEST_CLAIM_PREPARE_EXECUTE_SPLIT,
        json!({
            "owner_flow":evidence,
            "branch_evidence":[
                {"branch_id":"ORIGINAL:v24/host/worker.py:_claim_and_execute:1068:If","observed":"the Rust shared spine splits the legacy combined helper into an explicit prepare step and an optional continuation; both halves are represented"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_claim_and_execute:1069:Return","observed":"prepare-only half durably writes effect_prepared with zero child execution and zero settlement"},
                {"branch_id":"ORIGINAL:v24/host/worker.py:_claim_and_execute:1070:Return","observed":"execute half continues the prepared input into exactly one execution and one settlement"}
            ],
            "port_map":"behavior_equivalence for the legacy combined claim/prepare/execute helper's local success returns only; no scheduler scan, claim replay SQL producer behavior, or fair ordering is claimed"
        }),
    );
}

fn owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch() {
    let evidence = run(async {
        let root = scratch("owner-inflight-model");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let script = success_script(row);
        let fake = FakePg::start(script).expect("w5 owner fake start");
        let pump = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (pump, outcome) = pump
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5 owner claim result");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5 owner claim conflict"),
        };
        let (pump, prepared) = pump.prepare_effect(claimed).expect("w5 owner prepare");
        let inflight = match pump.begin_prepared(prepared).expect("w5 owner begin") {
            Stepped::InFlight(inflight) => inflight,
            Stepped::NoIo(..) => panic!("w5 owner row unexpectedly NoIo"),
            Stepped::AlreadyFinished(..) => panic!("w5 owner row unexpectedly finished"),
        };
        let ops_after_begin = operation_sequence(&fake.observation());
        let rows_after_begin = journal_rows(&journal).len();
        assert_eq!(
            ops_after_begin,
            vec![
                Operation::Claim,
                Operation::ReadEffect,
                Operation::ReadEffect
            ]
        );
        assert_eq!(rows_after_begin, 2);

        let (inflight, report) = inflight
            .execute_captured()
            .await
            .expect("w5 first captured execution");
        assert!(matches!(report.outcome, DispatchOutcome::Responded { .. }));
        let ops_after_execute = operation_sequence(&fake.observation());
        let rows_after_execute = journal_rows(&journal).len();
        assert_eq!(ops_after_execute, ops_after_begin);
        assert_eq!(rows_after_execute, rows_after_begin);
        let child_count_after_first = fs::read_dir(&transport_root)
            .expect("w5 transport root read")
            .filter(|entry| {
                entry
                    .as_ref()
                    .is_ok_and(|entry| entry.file_name().to_string_lossy().starts_with("child-"))
            })
            .count();

        let second = inflight.execute_captured().await;
        let stop = match second {
            Err(stop) => stop,
            Ok(_) => panic!("w5 second captured execution must not reuse consumed input"),
        };
        assert_eq!(stop.cause, OwnerStopCause::InvariantViolation);
        let child_count_after_second = fs::read_dir(&transport_root)
            .expect("w5 transport root reread")
            .filter(|entry| {
                entry
                    .as_ref()
                    .is_ok_and(|entry| entry.file_name().to_string_lossy().starts_with("child-"))
            })
            .count();
        assert_eq!(child_count_after_second, child_count_after_first);
        let final_ops = operation_sequence(&fake.observation());
        let final_rows = journal_rows(&journal).len();
        assert_eq!(final_ops, ops_after_begin);
        assert_eq!(final_rows, rows_after_begin);
        let evidence = json!({
            "operations_after_begin":operation_names(&ops_after_begin),
            "journal_rows_after_begin":rows_after_begin,
            "first_execution":"responded",
            "db_operations_during_captured_execution":ops_after_execute.len() - ops_after_begin.len(),
            "journal_rows_during_captured_execution":rows_after_execute - rows_after_begin,
            "child_process_dirs_after_first":child_count_after_first,
            "child_process_dirs_after_second":child_count_after_second,
            "second_execution_stop":format!("{:?}", stop.cause),
            "second_execution_debt_ids":stop.debt_ids.len(),
            "operations_after_second":operation_names(&final_ops),
            "journal_rows_after_second":final_rows
        });
        cleanup(&root);
        evidence
    });

    let owner_blockers = [
        (
            "detached_db_denied",
            "capability denial is typestate/ownership-shaped; zero DB operations during one captured execution is supporting evidence, not an approved negative capability proof",
        ),
        (
            "detached_journal_denied",
            "capability denial is typestate/ownership-shaped; zero journal rows during one captured execution is supporting evidence, not an approved negative capability proof",
        ),
        (
            "detached_registry_denied",
            "no behaviorally exact registry-capability misuse can be expressed through the sealed execution input in this owner-flow seam",
        ),
        (
            "inline_reentrant_reject",
            "the Rust spine has no inline reentrant callback path; the consumed-input second-execution stop is not the same control-flow event",
        ),
    ];
    let mut case_rows = Vec::new();
    for (entry, blocker) in owner_blockers {
        case_rows.extend(both_entry_rows(
            "OWNER",
            entry,
            "unbound",
            evidence.clone(),
            Some(blocker),
        ));
    }
    case_rows.sort_by_key(|row| row["case_id"].as_str().unwrap_or("").to_owned());

    emit(
        TEST_OWNER,
        json!({
            "owner_flow":evidence,
            "case_rows":case_rows,
            "f5_seam":"begin_prepared was used only to reach the approved in-flight state; no seam semantics were widened",
            "detached_io_observation":"captured model execution performed zero DB operations and zero journal appends before finish_original; this is recorded as supporting evidence for isolation rows but not used as type-enforced closure",
            "consumed_input_negative_control":"the first captured execution consumed the single ExecutionInput; a second execute_captured on the still-in-flight owner fails closed before any second child process, DB RPC, journal append, or finish. W5b separate runtime probes account for same-scope, busy/second-owner, cross-scope, immutable-input, and registry rows; this artifact no longer marks those rows unbound."
        }),
    );
}

fn owner_scope_resource_divergence_and_same_scope_operation_probes() {
    let evidence = run(async {
        let mut resource_rows = Vec::new();
        for (index, kind, operation_name) in [
            (0, ResourceKind::HostPrepare, "prepare"),
            (1, ResourceKind::HostRelease, "release"),
            (2, ResourceKind::InspectResource, "inspect"),
        ] {
            let fixture = capture_fixture(
                &format!("w5b-scope-{index}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let effect = format!("00000000-0000-0000-0000-0000000006{index:02x}");
            let root = scratch(&format!("owner-scope-{operation_name}"));
            let journal = journal_path(&root);
            let script = resource_probe_script(&fixture, &effect, kind, OTHER_SCOPE);
            let fake = FakePg::start(script).expect("w5b resource fake start");
            let dsn = fake.dsn("c2w5bscope");
            let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
                .await
                .expect("w5b resource fake connect");
            let host_journal = HostJournal::open(&journal).expect("w5b resource journal");
            let owner = Pump::try_new(
                db,
                host_journal,
                None,
                Some(fixture.registry()),
                PythonPolicy::default(),
            )
            .expect("w5b resource owner");
            let selection = ClaimSelection {
                effect_id: effect.clone(),
                kind: EffectKind::Resource,
                adapter_timeout_s: None,
                resource_kind: Some(kind),
            };
            let (owner, outcome) = owner
                .claim_and_reread(selection)
                .await
                .expect("w5b resource claim result");
            let claimed = match outcome {
                ClaimOutcome::Claimed(claimed) => claimed,
                ClaimOutcome::Conflict => panic!("w5b resource claim conflict"),
            };
            let (owner, prepared) = owner.prepare_effect(claimed).expect("w5b resource prepare");
            assert!(
                !prepared.is_no_io(),
                "w5b cross-scope probe must reach dispatch before characterization"
            );
            let idle = owner
                .run_prepared(prepared)
                .await
                .expect("w5b resource run");
            drop(idle);
            let operations = operation_sequence(&fake.observation());
            let rows = journal_rows(&journal);
            let events = journal_events_for(&rows, &effect);
            assert_eq!(
                operations,
                vec![
                    Operation::Claim,
                    Operation::ReadEffect,
                    Operation::ReadOther,
                    Operation::ReadEffect,
                    Operation::Settle,
                ]
            );
            assert_eq!(
                events,
                vec![
                    "effect_prepared",
                    "dispatch_started",
                    "dispatch_finished",
                    "settlement_committed"
                ]
            );
            let marker = fs::read_to_string(&fixture.artifacts.marker)
                .expect("w5b cross-scope resource spawn marker");
            assert!(
                marker.contains(&format!("\"operation\":\"{operation_name}\"")),
                "w5b marker must record exact resource operation: {marker}"
            );
            resource_rows.push(json!({
                "row":format!("other_scope_{operation_name}"),
                "owner_scope":SCOPE,
                "effect_row_scope":OTHER_SCOPE,
                "original_w5b_python_required_claim":"skip/no-op before durable journal or external spawn for out-of-scope work",
                "corrected_python_semantics":"with no inflight dispatch host_only=false, so Python does not reject or skip an other-scope resource; the row's required state is other-scope host-class inline routing while another dispatch is in flight",
                "rust_observed":"proceeded across scopes under explicit ClaimSelection; this reachable no-inflight behavior is consistent with Python but does not evidence the required inflight inline-routing state",
                "db_operation_sequence":operation_names(&operations),
                "journal_event_sequence":events,
                "journal_write_count":rows.len(),
                "spawned":true,
                "spawn_operation_frame_present":true,
                "settle_status":"succeeded",
                "characterization":"probe_shape_corrected_not_a_product_divergence; inflight_inline_design_gap_evidence_only_not_bound"
            }));
            cleanup(&root);
        }

        let root = scratch("owner-same-scope-operations");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let fake = FakePg::start(success_script(row)).expect("w5b same-scope fake start");
        let owner = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (owner, outcome) = owner
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5b same-scope claim result");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5b same-scope claim conflict"),
        };
        let (owner, prepared) = owner
            .prepare_effect(claimed)
            .expect("w5b same-scope prepare");
        let inflight = match owner
            .begin_prepared(prepared)
            .expect("w5b same-scope begin")
        {
            Stepped::InFlight(inflight) => inflight,
            Stepped::NoIo(..) => panic!("w5b same-scope unexpectedly NoIo"),
            Stepped::AlreadyFinished(..) => panic!("w5b same-scope unexpectedly finished"),
        };
        let operations = operation_sequence(&fake.observation());
        let rows = journal_rows(&journal);
        let events = journal_events_for(&rows, EFFECT);
        assert_eq!(
            operations,
            vec![
                Operation::Claim,
                Operation::ReadEffect,
                Operation::ReadEffect
            ]
        );
        assert_eq!(events, vec!["effect_prepared", "dispatch_started"]);
        assert_eq!(rows.len(), 2);
        let same_scope = json!({
            "row":"same_scope_no_reads",
            "owner_scope":SCOPE,
            "effect_row_scope":SCOPE,
            "ordered_db_operation_sequence":operation_names(&operations),
            "journal_event_sequence":events,
            "journal_write_count":rows.len(),
            "inflight_state_reached":true,
            "selection_scope_disclosure":"ClaimSelection has no owner-scope field; the fixture declares owner scope S and the selected row scope S. This probe validates the exact owner-flow operation sequence, not scheduler scan semantics."
        });
        drop(inflight);
        cleanup(&root);
        json!({"resource_rows":resource_rows,"same_scope":same_scope})
    });

    let mut case_rows = Vec::new();
    for entry in [
        "other_scope_prepare",
        "other_scope_release",
        "other_scope_inspect",
    ] {
        let detail = evidence["resource_rows"]
            .as_array()
            .expect("w5b resource rows")
            .iter()
            .find(|row| row.get("row").and_then(Value::as_str) == Some(entry))
            .cloned()
            .expect("w5b resource row detail");
        case_rows.extend(both_entry_rows(
            "OWNER",
            entry,
            "unbound",
            detail,
            Some("The original W5b divergence probe did not construct Python's required inflight state. Correct owner semantics are other-scope host-class inline routing only while another dispatch is in flight; Rust has no scheduler-scope input or InFlight claim/inline typestate, so this remains a design gap rather than an OD-3 minimal product repair."),
        ));
    }
    case_rows.extend(both_entry_rows(
        "OWNER",
        "same_scope_no_reads",
        "pass",
        evidence["same_scope"].clone(),
        None,
    ));
    case_rows.sort_by_key(|row| row["case_id"].as_str().unwrap_or("").to_owned());
    emit(
        TEST_OWNER_SCOPE,
        json!({
            "probe":"P-1 plus ordered same-scope operation characterization",
            "scope_divergences":evidence["resource_rows"].clone(),
            "same_scope_probe":evidence["same_scope"].clone(),
            "case_rows":case_rows,
            "not_claimed":"No scheduler scan, owner-scope input, InFlight claim, or concurrent fair scheduler is implemented or claimed. Cross-scope rows remain unbound as a typestate/scheduler-boundary design gap; the corrected no-inflight probe is not a divergence."
        }),
    );
}

fn owner_capture_mutation_registry_replacement_reachability_probes() {
    let evidence = run(async {
        let config = AdapterConfig {
            credentials_present: true,
            body_byte_ceiling: None,
            timeout_s: 30.0,
        };
        let effect_input = py_json(&json!({"request":valid_model_request()}));
        let expected_call =
            build(&effect_input, &[], &[], &config).expect("w5b pre-capture model request build");
        let expected_sha = sha256_hex(&expected_call.request_bytes);
        let expected_len = expected_call.request_bytes.len();

        let root = scratch("owner-capture-mutation");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let fake = FakePg::start(success_script(row)).expect("w5b capture fake start");
        let owner = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (owner, outcome) = owner
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5b capture claim result");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5b capture claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w5b capture prepare");
        let inflight = match owner.begin_prepared(prepared).expect("w5b capture begin") {
            Stepped::InFlight(inflight) => inflight,
            Stepped::NoIo(..) => panic!("w5b capture unexpectedly NoIo"),
            Stepped::AlreadyFinished(..) => panic!("w5b capture unexpectedly finished"),
        };
        let rows_before = journal_rows(&journal);
        let started_payload = rows_before
            .iter()
            .find(|row| {
                row.get("event_type").and_then(Value::as_str) == Some("dispatch_started")
                    && row.get("effect_id").and_then(Value::as_str) == Some(EFFECT)
            })
            .and_then(|row| row.get("payload").cloned())
            .expect("w5b dispatch_started payload");
        let prepared_body = started_payload
            .get("prepared")
            .cloned()
            .expect("w5b prepared body in dispatch_started");
        let prepared_body_bytes = py_json(&prepared_body)
            .canonical_bytes()
            .expect("w5b prepared body canonical bytes");
        let prepared_body_sha = sha256_hex(&prepared_body_bytes);
        assert_eq!(prepared_body_sha, expected_sha);
        assert_eq!(prepared_body_bytes.len(), expected_len);

        let original_journal_bytes = fs::read(&journal).expect("w5b journal bytes before mutation");
        let mut mutated = original_journal_bytes.clone();
        if mutated.is_empty() {
            mutated.push(b'X');
        } else {
            mutated[0] ^= 0x01;
        }
        fs::write(&journal, &mutated).expect("w5b external journal mutation");
        assert_ne!(
            fs::read(&journal).expect("w5b mutated journal read"),
            original_journal_bytes
        );
        let ops_before_execute = operation_sequence(&fake.observation());
        let child_count_before = child_dir_count(&transport_root);
        let (inflight, report) = inflight
            .execute_captured()
            .await
            .expect("w5b execute after journal mutation");
        assert!(matches!(report.outcome, DispatchOutcome::Responded { .. }));
        let ops_after_execute = operation_sequence(&fake.observation());
        let child_count_after = child_dir_count(&transport_root);
        assert_eq!(ops_after_execute, ops_before_execute);
        assert_eq!(child_count_after, child_count_before + 1);
        drop(inflight);
        cleanup(&root);
        json!({
            "pre_mutation_capture_sha256":expected_sha,
            "pre_mutation_capture_len":expected_len,
            "dispatch_started_prepared_body_sha256":prepared_body_sha,
            "dispatch_started_prepared_body_len":prepared_body_bytes.len(),
            "pre_mutation_capture_equals_durable_capture":true,
            "journal_mutation_reachable_at_filesystem":true,
            "journal_mutation_is_owner_api_input":false,
            "post_mutation_execution_outcome":"responded",
            "db_operations_during_execution":0,
            "child_process_dirs_before_execute":child_count_before,
            "child_process_dirs_after_execute":child_count_after,
            "exact_executed_bytes_observable":false,
            "exact_executed_bytes_blocker":"FakeTransport clones PreparedCall.request_bytes into the child stdin writer but does not record those bytes in an artifact or TransportFacts; success with FakeWrite::Full proves a nonzero full write, not byte equality. No approved owner mutation handle exists for the reread row or registry.",
            "registry_replacement_between_prepare_and_begin_handle":false,
            "registry_replacement_inflight_handle":false,
            "registry_replacement_blocker":"Registry is moved into Pump; Pump<Idle>/Pump<InFlight> expose no registry mutable or replace handle. The captured revision is an immutable Arc snapshot. Typestate evidence is not closure."
        })
    });

    let mut case_rows = Vec::new();
    case_rows.extend(both_entry_rows(
        "OWNER",
        "immutable_input",
        "unbound",
        evidence.clone(),
        Some("Evidence-only blocker: the filesystem journal mutation did not affect execution, but FakeTransport does not record exact executed request bytes and no approved mutation handle exists for the reread row or registry; exact byte equality is not observable."),
    ));
    case_rows.extend(both_entry_rows(
        "OWNER",
        "registry_replacement_busy_reject",
        "unbound",
        evidence.clone(),
        Some("owner_od1_pending: no reachable registry replacement handle exists between prepare/begin or while in flight; typestate/API absence is not runtime closure."),
    ));
    case_rows.extend(both_entry_rows(
        "PLUGIN-APPROVAL",
        "approval_revision_mutation",
        "unbound",
        evidence.clone(),
        Some("owner_od1_pending: approval revision mutation cannot be driven through the sealed owner registry handle; this packet makes no product edit or artificial seam."),
    ));
    case_rows.sort_by_key(|row| row["case_id"].as_str().unwrap_or("").to_owned());
    emit(
        TEST_OWNER_CAPTURE,
        json!({
            "probe":"P-2/P-3 reachability characterization",
            "capture_probe":evidence,
            "case_rows":case_rows,
            "not_claimed":"No exact immutable-input closure, registry replacement closure, approval mutation closure, or product repair is claimed."
        }),
    );
}

fn owner_busy_second_writer_journal_exclusivity_probe() {
    let evidence = run(async {
        let root = scratch("owner-busy-second-writer");
        let transport_root = root.join("transport");
        let journal = journal_path(&root);
        let row = effect_row(EFFECT, &valid_model_request()).to_string();
        let fake = FakePg::start(success_script(row)).expect("w5b busy fake start");
        let owner = connect_owner(&fake, &journal, Some(model_parts(&transport_root))).await;
        let (owner, outcome) = owner
            .claim_and_reread(selection(EFFECT))
            .await
            .expect("w5b busy claim result");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w5b busy claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w5b busy prepare");
        let inflight = match owner.begin_prepared(prepared).expect("w5b busy begin") {
            Stepped::InFlight(inflight) => inflight,
            Stepped::NoIo(..) => panic!("w5b busy unexpectedly NoIo"),
            Stepped::AlreadyFinished(..) => panic!("w5b busy unexpectedly finished"),
        };
        let ops_before_second = operation_sequence(&fake.observation());
        let rows_before_second = journal_rows(&journal);
        let child_count_before = child_dir_count(&transport_root);
        let second_open = HostJournal::open(&journal);
        let error = match second_open {
            Ok(_) => panic!("w5b second writer must be rejected by exclusive journal lock"),
            Err(error) => error,
        };
        assert_eq!(error.class, "JournalLocked");
        assert_eq!(error.reason, "journal_locked");
        let ops_after_second = operation_sequence(&fake.observation());
        let rows_after_second = journal_rows(&journal);
        let child_count_after = child_dir_count(&transport_root);
        assert_eq!(ops_after_second, ops_before_second);
        assert_eq!(rows_after_second.len(), rows_before_second.len());
        assert_eq!(child_count_after, child_count_before);
        drop(inflight);
        cleanup(&root);
        json!({
            "first_owner_state":"in_flight_model",
            "first_owner_scope":SCOPE,
            "second_writer_target":"same_journal_path_same_scope_owner_construction",
            "typed_runtime_error_class":error.class,
            "typed_runtime_error_reason":error.reason,
            "journal_writes_before_second_open":rows_before_second.len(),
            "journal_writes_after_second_open":rows_after_second.len(),
            "additional_journal_writes":rows_after_second.len() - rows_before_second.len(),
            "ordered_db_operations_before_second_open":operation_names(&ops_before_second),
            "ordered_db_operations_after_second_open":operation_names(&ops_after_second),
            "additional_db_operations":ops_after_second.len() - ops_before_second.len(),
            "child_process_dirs_before":child_count_before,
            "child_process_dirs_after":child_count_after,
            "additional_spawns":child_count_after - child_count_before,
            "port_map":"behavioral_equivalent: one in-flight dispatch per journal/scope is enforced by exclusive HostJournal ownership before a second owner can write or spawn; this is owner-writer exclusivity evidence, not C3 fair scheduler evidence."
        })
    });

    let mut case_rows = Vec::new();
    for entry in [
        "busy_fair_reject",
        "second_model_reject",
        "second_tool_reject",
    ] {
        case_rows.extend(both_entry_rows(
            "OWNER",
            entry,
            "pass",
            evidence.clone(),
            None,
        ));
    }
    case_rows.sort_by_key(|row| row["case_id"].as_str().unwrap_or("").to_owned());
    emit(
        TEST_OWNER_BUSY,
        json!({
            "probe":"P-4 busy/second-writer runtime characterization",
            "busy_probe":evidence,
            "case_rows":case_rows,
            "not_claimed":"No concurrent fair scheduler, distinct second model selection, or distinct second tool selection is claimed. The machine evidence is typed journal-exclusivity rejection before any second-owner write or spawn."
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w5",
        "claim_error_and_deferred_conflicts_are_owner_level_skips",
        "c2_spine::cases_w5::c2_w5_claim_error_and_deferred_conflicts_are_owner_level_skips",
        claim_error_and_deferred_conflicts_are_owner_level_skips,
    ),
    crate::evidence::Case::new(
        "w5",
        "claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs",
        "c2_spine::cases_w5::c2_w5_claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs",
        claim_envelope_validation_table_covers_success_and_exact_fail_closed_inputs,
    ),
    crate::evidence::Case::new(
        "w5",
        "claim_original_token_reread_table_covers_error_ready_and_replacement",
        "c2_spine::cases_w5::c2_w5_claim_original_token_reread_table_covers_error_ready_and_replacement",
        claim_original_token_reread_table_covers_error_ready_and_replacement,
    ),
    crate::evidence::Case::new(
        "w5",
        "claim_commit_receipt_loss_is_uncertain_owner_stop_before_work",
        "c2_spine::cases_w5::c2_w5_claim_commit_receipt_loss_is_uncertain_owner_stop_before_work",
        claim_commit_receipt_loss_is_uncertain_owner_stop_before_work,
    ),
    crate::evidence::Case::new(
        "w5",
        "owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch",
        "c2_spine::cases_w5::c2_w5_owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch",
        owner_inflight_execution_input_is_consumed_before_a_second_model_dispatch,
    ),
    crate::evidence::Case::new(
        "w5",
        "claim_prepare_execute_split_owner_flow",
        "c2_spine::cases_w5::c2_w5c_claim_prepare_execute_split_owner_flow",
        claim_prepare_execute_split_owner_flow,
    ),
    crate::evidence::Case::new(
        "w5",
        "owner_scope_resource_divergence_and_same_scope_operation_probes",
        "c2_spine::cases_w5::c2_w5b_owner_scope_resource_divergence_and_same_scope_operation_probes",
        owner_scope_resource_divergence_and_same_scope_operation_probes,
    ),
    crate::evidence::Case::new(
        "w5",
        "owner_capture_mutation_registry_replacement_reachability_probes",
        "c2_spine::cases_w5::c2_w5b_owner_capture_mutation_registry_replacement_reachability_probes",
        owner_capture_mutation_registry_replacement_reachability_probes,
    ),
    crate::evidence::Case::new(
        "w5",
        "owner_busy_second_writer_journal_exclusivity_probe",
        "c2_spine::cases_w5::c2_w5b_owner_busy_second_writer_journal_exclusivity_probe",
        owner_busy_second_writer_journal_exclusivity_probe,
    ),
];
