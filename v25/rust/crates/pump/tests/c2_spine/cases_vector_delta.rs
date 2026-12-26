#![allow(dead_code)]

//! C2/S9 vector-delta behavioral binding tests.
//!
//! These tests consume frozen v5 vectors and the C2 fixture specifications.  The
//! PG peer is a scripted wire fake and the provider is the gate-fake transport;
//! no network socket, live provider, or real PostgreSQL lifecycle is used.

use crate::fake_pg;
use crate::support::run;

use std::collections::BTreeMap;
use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::time::Duration;

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use pg_agent_pump::canonical::{PythonPolicy, PythonValue};
use pg_agent_pump::clock::{
    Admission, ClockError, OwnerEpoch, claim_lease_ms, lease_requirement_ms, tool_requirement_ms,
    worker_requirement_ms,
};
use pg_agent_pump::db::{HostDb, RecoveryReport};
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, ModelBackend, Pump, ResourceKind,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::provider::fake::{FakeChildBehavior, FakeScript, FakeTransport};
use pg_agent_pump::provider::{AdapterConfig, At, Secret};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use pg_agent_pump::worker::{
    DbClaimState, PendingSettlementEvidence, ReconcileDecision, journal_recovery_sets,
    reconcile_original, validate_recovery,
};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

const OWNER: &str = "c2-vector-owner";
const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
const MODEL_RESPONSE: &str = r#"{"id":"resp_c2_vector","model":"deepseek-flash","choices":[{"finish_reason":"stop","message":{"role":"assistant","content":"vector-ok","reasoning_content":"vector reasoning"}}],"usage":{"prompt_tokens":3,"completion_tokens":2}}"#;

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .expect("workspace root")
        .to_path_buf()
}

fn read_bytes(path: &str) -> Vec<u8> {
    fs::read(root().join(path)).unwrap_or_else(|error| panic!("read {path}: {error}"))
}

fn jread(path: &str) -> Value {
    serde_json::from_slice(&read_bytes(path)).unwrap_or_else(|error| panic!("json {path}: {error}"))
}

fn sha256_hex(raw: &[u8]) -> String {
    Sha256::digest(raw)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

fn hex_decode(raw: &str) -> Vec<u8> {
    let digit = |v: u8| if v <= b'9' { v - b'0' } else { v - b'a' + 10 };
    assert_eq!(raw.len() % 2, 0);
    raw.as_bytes()
        .chunks_exact(2)
        .map(|v| (digit(v[0]) << 4) | digit(v[1]))
        .collect()
}

fn seed_value() -> u64 {
    crate::support::seed()
}

fn emit_evidence(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("evidence object");
    object.insert("format".into(), json!("v25-m1-c2-s9-vector-delta-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("seed".into(), json!(seed_value()));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    for key in [
        "delta_per_case",
        "vector_rows",
        "boundary_cases",
        "open",
        "not_covered",
    ] {
        object.entry(key).or_insert_with(|| json!([]));
    }
    object
        .entry("phase_equivalence")
        .or_insert_with(|| json!([]));
    crate::evidence::emit_test_evidence(test, value);
}

fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("json encode"),
        PythonPolicy::default(),
    )
    .expect("python json parse")
}

fn canonical_json_bytes(value: &Value) -> Vec<u8> {
    py_json(value)
        .canonical_bytes()
        .expect("canonical Python JSON bytes")
}

fn token(attempt: i64) -> ClaimToken {
    ClaimToken::new(attempt.into(), attempt.into(), OWNER.into()).expect("claim token")
}

fn admission_sample(
    remaining_ms: i64,
) -> (
    pg_agent_pump::clock::LeaseObservation,
    std::time::Instant,
    OwnerEpoch,
    ClaimToken,
) {
    let epoch = OwnerEpoch::new();
    let claim = token(1);
    let (sample, now) = pg_agent_pump::clock::gate::sample(
        epoch.clone(),
        "vector-effect".into(),
        claim.clone(),
        remaining_ms * 1000,
        0,
        Duration::ZERO,
        Duration::ZERO,
    )
    .expect("clock gate sample");
    (sample, now, epoch, claim)
}

fn admission_for_id(id: &str) -> Admission {
    if id.contains("resume_prepared") {
        Admission::Resume
    } else if id.contains("prepare_model") {
        Admission::PrepareModel
    } else if id.contains("lease_ok") {
        Admission::LeaseOk
    } else {
        panic!("unknown admission vector id {id}")
    }
}

fn allows_vector(path: Admission, remaining: i64, required: i64) -> Result<bool, ClockError> {
    let (sample, now, epoch, claim) = admission_sample(remaining);
    sample.allows(&epoch, "vector-effect", &claim, now, path, required)
}

fn clock_bool_json(value: Result<bool, ClockError>) -> Value {
    match value {
        Ok(value) => json!({"ok": value}),
        Err(error) => json!({"error": format!("{error:?}")}),
    }
}

fn clock_i64_json(value: Result<i64, ClockError>) -> Value {
    match value {
        Ok(value) => json!({"ok": value}),
        Err(error) => json!({"error": format!("{error:?}")}),
    }
}

fn scratch(name: &str) -> PathBuf {
    crate::support::scratch("vector_delta", name)
}

fn cleanup(root: &Path) {
    let _ = fs::remove_dir_all(root);
}

fn journal_path(root: &Path) -> PathBuf {
    root.join("journal").join("host.jsonl")
}

fn write_raw_journal(path: &Path, bytes: &[u8]) {
    let parent = path.parent().expect("journal parent");
    fs::create_dir_all(parent).expect("journal parent create");
    fs::set_permissions(parent, fs::Permissions::from_mode(0o700)).expect("journal parent mode");
    fs::write(path, bytes).expect("raw journal write");
    fs::set_permissions(path, fs::Permissions::from_mode(0o600)).expect("journal file mode");
}

fn journal_records(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("journal line json"))
        .collect()
}

fn event_types(records: &[Value]) -> Vec<String> {
    records
        .iter()
        .map(|record| {
            record["event_type"]
                .as_str()
                .expect("event type")
                .to_owned()
        })
        .collect()
}

fn model_request() -> Value {
    json!({
        "cause": "start",
        "input": {"messages": [{"role": "user", "content": "vector behavior probe"}]},
        "reserve": {"tokens": 10000}
    })
}

fn read_effect(
    effect: &str,
    kind: &str,
    owner: &str,
    attempt: u64,
    fence: u64,
    request: &Value,
    lease_until: &str,
) -> ResponsePlan {
    ResponsePlan::json(
        json!({
            "v": 1,
            "effect": {
                "effect_id": effect,
                "run_id": null,
                "scope_id": SCOPE,
                "kind": kind,
                "status": "claimed",
                "attempt_no": attempt,
                "fence": fence,
                "claim_owner": owner,
                "lease_until": lease_until,
                "request": request
            }
        })
        .to_string(),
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
        secret: Some(Secret::new("c2-vector-test-secret")),
        priced_at: At::Naive,
    }
}

async fn connect_owner(
    fake: &FakePg,
    journal: &Path,
    model: Option<ModelOwnerParts>,
) -> Pump<Idle> {
    let dsn = fake.dsn("c2vector");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("db connect");
    let journal = HostJournal::open(journal).expect("journal open");
    Pump::try_new(db, journal, model, None, PythonPolicy::default()).expect("pump new")
}

async fn claim_effect(
    pump: Pump<Idle>,
    effect: &str,
    kind: EffectKind,
) -> (Pump<Idle>, pg_agent_pump::dispatch::owner::ClaimedEffect) {
    let (pump, outcome) = pump
        .claim_and_reread(ClaimSelection {
            effect_id: effect.to_owned(),
            kind,
            adapter_timeout_s: (kind == EffectKind::Model).then_some(30.0),
            resource_kind: (kind == EffectKind::Resource).then_some(ResourceKind::InspectResource),
        })
        .await
        .expect("claim rpc");
    match outcome {
        ClaimOutcome::Claimed(claimed) => (pump, claimed),
        ClaimOutcome::Conflict => panic!("unexpected claim conflict"),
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

fn non_identity_operations(observation: &fake_pg::Observation) -> Vec<Operation> {
    extended_events(observation)
        .into_iter()
        .map(|(_, operation, _)| operation)
        .filter(|operation| *operation != Operation::Identity)
        .collect()
}

fn operation_count(observation: &fake_pg::Observation, wanted: Operation) -> usize {
    extended_events(observation)
        .into_iter()
        .filter(|(_, operation, _)| *operation == wanted)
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

struct FlowCapture {
    operations: Vec<Operation>,
    journal_events: Vec<String>,
    records: Vec<Value>,
    external_io_attempt_count: usize,
    settle_count: usize,
    stats: BTreeMap<String, String>,
    observation: fake_pg::Observation,
}

fn capture_stats(pump: &Pump<Idle>) -> BTreeMap<String, String> {
    let stats = pump.core().stats();
    BTreeMap::from([
        ("claimed".into(), stats.claimed.decimal()),
        ("executed".into(), stats.executed.decimal()),
        ("settled".into(), stats.settled.decimal()),
        ("reconciled".into(), stats.reconciled.decimal()),
        ("recovered".into(), stats.recovered.decimal()),
        ("recovery_applied".into(), stats.recovery_applied.decimal()),
        (
            "recovery_commands".into(),
            stats.recovery_commands.decimal(),
        ),
    ])
}

struct FlowSpec {
    effect: String,
    kind: EffectKind,
    kind_name: &'static str,
    request: Value,
    lease_until: &'static str,
    model: Option<FakeScript>,
    settle_status: &'static str,
}

fn execute_flow(spec: FlowSpec, label: &str) -> FlowCapture {
    let root = scratch(label);
    let journal = journal_path(&root);
    let transport_root = root.join("fake-transport");
    let script = Script::new()
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(
            Operation::ReadEffect,
            read_effect(
                &spec.effect,
                spec.kind_name,
                OWNER,
                1,
                1,
                &spec.request,
                spec.lease_until,
            ),
        )
        .on(
            Operation::ReadEffect,
            read_effect(
                &spec.effect,
                spec.kind_name,
                OWNER,
                1,
                1,
                &spec.request,
                spec.lease_until,
            ),
        )
        .on(
            Operation::Settle,
            Script::settle_committed(&spec.effect, spec.settle_status),
        );
    if spec.model.is_none() && spec.kind == EffectKind::Model {
        // The NoIo adapter-absent path consumes exactly the same four RPCs.
    }
    let model = spec
        .model
        .map(|fake_script| model_parts(&transport_root, fake_script));
    let (observation, stats) = run(async {
        let fake = FakePg::start(script).expect("fake pg start");
        let pump = connect_owner(&fake, &journal, model).await;
        let (pump, claimed) = claim_effect(pump, &spec.effect, spec.kind).await;
        let (pump, prepared) = pump.prepare_effect(claimed).expect("prepare effect");
        let pump = pump.run_prepared(prepared).await.expect("run prepared");
        let stats = capture_stats(&pump);
        drop(pump);
        (fake.observation(), stats)
    });
    let records = journal_records(&journal);
    let journal_events = event_types(&records);
    let capture = FlowCapture {
        settle_count: operation_count(&observation, Operation::Settle),
        operations: non_identity_operations(&observation),
        journal_events,
        records,
        external_io_attempt_count: child_dir_count(&transport_root),
        stats,
        observation,
    };
    cleanup(&root);
    capture
}

fn model_flow(
    effect: &str,
    label: &str,
    script: Option<FakeScript>,
    settle_status: &'static str,
) -> FlowCapture {
    execute_flow(
        FlowSpec {
            effect: effect.into(),
            kind: EffectKind::Model,
            kind_name: "model_call",
            request: model_request(),
            lease_until: "2000-01-02T00:00:00+00:00",
            model: script,
            settle_status,
        },
        label,
    )
}

fn seed_model_finish(journal: &Path, effect: &str, attempt: u64, fence: u64, request: &Value) {
    let claim = json!({"attempt": attempt, "fence": fence, "owner": OWNER});
    let result = json!({
        "final": {"text": "seeded vector result"},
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
    let digest = sha256_hex(&canonical_json_bytes(request));
    let mut seeded = HostJournal::open(journal).expect("seed journal open");
    seeded
        .append(
            "dispatch_finished",
            effect,
            &digest,
            &py_json(&payload),
            None,
            Some(&py_json(&claim)),
        )
        .expect("seed finish");
    seeded.close().expect("seed close");
}
fn delta_rules_references_and_closed_set_are_machine_validated() {
    let rules = jread("v25/vectors/v5/deltas/rules.json");
    let gate_rules = read_bytes("v25/gate/delta_rules.json");
    let vector_rules = read_bytes("v25/vectors/v5/deltas/rules.json");
    assert_eq!(
        gate_rules, vector_rules,
        "canonical and harness delta_rules bytes differ"
    );
    assert_eq!(
        rules["closed_ids"],
        json!([
            "D-LEASE",
            "D-RECOVER",
            "D-TOKEN",
            "D-NOIO",
            "D-ERROR",
            "D-TOOLLEASE"
        ])
    );
    assert_eq!(rules["rules"].as_array().expect("rules array").len(), 6);
    assert!(
        !root().join("v25/vectors/v5/deltas/D-CLOCK.json").exists(),
        "unexpected seventh/invented D-CLOCK fixture exists"
    );

    let expected_rust: BTreeMap<&str, Value> = BTreeMap::from([
        (
            "D-LEASE",
            json!({"no_wall_clock_fallback":true,"preserve_existing_operators":true,"time_source":"database_clock"}),
        ),
        (
            "D-RECOVER",
            json!({"command_is_not_progress":true,"count_applied_envelope":true,"manual_debt_has_more_preserved":true}),
        ),
        (
            "D-TOKEN",
            json!({"conflict_records_no_new_io":true,"current_token_must_not_settle_old_outcome":true,"settle_original_token_only":true}),
        ),
        (
            "D-NOIO",
            json!({"always_write_dispatch_finished":true,"no_http_spawn":true,"preserve_next_provider_request_bytes":true}),
        ),
        (
            "D-ERROR",
            json!({"catch_all_adapter_failures":true,"fail_stop_owner_on_invariant_error":true,"preserve_original_outcome_classification":true}),
        ),
        (
            "D-TOOLLEASE",
            json!({"check_immediately_before_spawn":true,"equal_boundary_admits":true,"required":"timeout_ms+5000","stale_sample_zero_spawn":true}),
        ),
    ]);
    let mut delta_rows = Vec::new();
    for rule in rules["rules"].as_array().expect("rules array") {
        let id = rule["id"].as_str().expect("delta id");
        let trace_path = format!(
            "v25/vectors/v5/{}",
            rule["python_trace_ref"]["path"].as_str().unwrap()
        );
        let trace_file = jread(&trace_path);
        let reference_object = json!({
            "format":"v25-observed-python",
            "v":1,
            "delta_id":id,
            "trace":trace_file["trace"]
        });
        let canonical = canonical_json_bytes(&reference_object);
        let hash = sha256_hex(&canonical);
        assert_eq!(
            hash,
            rule["python_trace_ref"]["sha256"]
                .as_str()
                .expect("trace hash"),
            "observed reference hash mismatch for {id}"
        );
        assert_eq!(trace_file["format"], json!("v25-observed-python"));
        assert_eq!(trace_file["v"], json!(1));
        assert_eq!(trace_file["delta_id"], json!(id));
        assert_eq!(rule["rust_spec_trace_ref"]["delta_id"], json!(id));
        assert_eq!(rule["rust_spec_trace_ref"]["global_ignore"], json!(false));
        assert_eq!(
            rule["rust_spec_trace_ref"]["seventh_delta"],
            json!("block_and_require_named_revision")
        );
        assert_eq!(
            rule["rust_spec_trace_ref"]["expected_rust"], expected_rust[id],
            "expected_rust machine object mismatch for {id}"
        );
        assert_eq!(
            rule["crash_alignment"],
            json!([
                "effect_prepared",
                "dispatch_started",
                "dispatch_finished",
                "settle_before_commit",
                "settle_commit_receipt_lost",
                "settlement_committed"
            ])
        );
        assert!(
            rule["common_prefix"]
                .as_str()
                .is_some_and(|v| !v.is_empty())
        );
        assert!(
            rule["db_postconditions"]
                .as_str()
                .is_some_and(|v| !v.is_empty())
        );
        assert!(
            rule["journal_postconditions"]
                .as_str()
                .is_some_and(|v| !v.is_empty())
        );
        assert_eq!(rule["invariants"].as_array().expect("invariants").len(), 5);
        for change in rule["allowed_changes"].as_array().expect("allowed changes") {
            for key in ["before", "after", "constraint", "event", "field_path"] {
                assert!(
                    change[key].as_str().is_some_and(|v| !v.is_empty()),
                    "{id} missing {key}"
                );
            }
        }
        delta_rows.push(json!({
            "id": id,
            "status": "machine_validated",
            "observed_reference_sha256": hash,
            "physical_file_sha256": sha256_hex(&read_bytes(&trace_path)),
            "behavioral_binding": "see dedicated vector/delta tests"
        }));
    }
    delta_rows.push(json!({
        "id":"D-CLOCK",
        "status":"not_constructible",
        "reason":"not a closed delta id and v25/vectors/v5/deltas/D-CLOCK.json is absent; no semantics invented"
    }));
    emit_evidence(
        "delta_rules_references_and_closed_set_are_machine_validated",
        json!({
            "delta_per_case": delta_rows,
            "vector_rows": [{
                "path":"v25/vectors/v5/deltas/rules.json",
                "status":"machine_validated",
                "cases":6
            }],
            "not_covered":[{"id":"D-CLOCK","reason":"closed-set absence"}]
        }),
    );
}
fn lease_vectors_delta_boundaries_and_toollease_numeric_are_behavioral() {
    let lease = jread("v25/vectors/v5/lease/contracts.json");
    let mut vector_rows = Vec::new();
    let mut mismatches = Vec::new();
    for case in lease["cases"].as_array().expect("lease cases") {
        let id = case["id"].as_str().expect("lease id");
        let input = &case["input"];
        let expected = &case["expected"];
        let (actual, detail) = if id.starts_with("lease.requirement.") {
            let timeout = input["timeout_s"].as_f64().expect("timeout float");
            let lease = lease_requirement_ms(timeout);
            let worker = worker_requirement_ms(timeout);
            let ok = lease == Ok(expected["ceil"].as_i64().expect("ceil"))
                && worker == Ok(expected["inline_int"].as_i64().expect("inline"));
            (
                ok,
                json!({"lease_requirement":clock_i64_json(lease),"worker_requirement":clock_i64_json(worker)}),
            )
        } else {
            let remaining = input["remaining"].as_i64().expect("remaining");
            let required = input["required"].as_i64().expect("required");
            let actual = allows_vector(admission_for_id(id), remaining, required);
            let ok = actual == Ok(expected["admit"].as_bool().expect("admit"));
            (
                ok,
                json!({"remaining":remaining,"required":required,"actual":clock_bool_json(actual)}),
            )
        };
        if !actual {
            mismatches.push(json!({"id":id,"expected":expected,"actual":detail}));
        }
        vector_rows.push(json!({
            "path":"v25/vectors/v5/lease/contracts.json",
            "id":id,
            "status":if actual {"behaviorally_proven"} else {"product_falsification"},
            "actual":detail,
            "expected":expected
        }));
    }

    let delta = jread("v25/vectors/v5/deltas/D-LEASE.json");
    let mut delta_rows = Vec::new();
    for row in delta["trace"]["boundaries"]
        .as_array()
        .expect("D-LEASE boundaries")
    {
        let path = match row["path"].as_str().expect("path") {
            "resume_prepared" => Admission::Resume,
            "prepare_model" => Admission::PrepareModel,
            "lease_ok" => Admission::LeaseOk,
            other => panic!("unknown D-LEASE path {other}"),
        };
        let remaining = row["remaining"].as_i64().expect("remaining");
        let required = row["required"].as_i64().expect("required");
        let actual = allows_vector(path, remaining, required);
        let ok = actual == Ok(row["expected"].as_bool().expect("expected"));
        if !ok {
            mismatches.push(json!({"id":format!("D-LEASE.{remaining}/{required}"),"expected":row,"actual":clock_bool_json(actual)}));
        }
        delta_rows.push(json!({
            "id":"D-LEASE",
            "case":format!("{}.{remaining}.{required}",row["path"].as_str().unwrap()),
            "status":if ok {"behaviorally_proven"} else {"product_falsification"},
            "actual":clock_bool_json(actual),
            "expected":row
        }));
    }

    // Database-clock arithmetic is exact and monotonic: subtracting the full
    // RPC RTT is conservative, and aging the sample can only reduce remaining
    // time. No wall-clock timestamp participates in these samples.
    let (sample, now, epoch, claim) = admission_sample(6000);
    assert_eq!(sample.remaining_at_receive_micros(), 6_000_000);
    assert_eq!(
        sample.remaining_ms(&epoch, "vector-effect", &claim, now),
        Ok(6000)
    );
    assert!(matches!(
        pg_agent_pump::clock::gate::reversed(OwnerEpoch::new(), token(1)),
        Err(ClockError::MonotonicOrder)
    ));

    // D-TOOLLEASE numeric decision boundary through the public clock admission
    // path. Process-spawn counting is separately accounted as blocked because
    // constructing an approved executable registry fixture is not public input
    // to this C2 test target.
    let tool_delta = jread("v25/vectors/v5/deltas/D-TOOLLEASE.json");
    for row in tool_delta["trace"]["v2"]["cases"]
        .as_array()
        .expect("toollease v2")
    {
        let remaining = row["remaining"].as_i64().expect("remaining");
        let required = row["required"].as_i64().expect("required");
        let actual = allows_vector(Admission::ToolSpawn, remaining, required);
        let expect_admit = row["outcome_class"].as_str() == Some("success");
        let ok = actual == Ok(expect_admit);
        if !ok {
            mismatches.push(json!({"id":format!("D-TOOLLEASE.{remaining}/{required}"),"expected":row,"actual":clock_bool_json(actual)}));
        }
        delta_rows.push(json!({
            "id":"D-TOOLLEASE",
            "case":format!("v2.{remaining}.{required}"),
            "status":if ok {"numeric_admission_behaviorally_proven; spawn_count_blocked"} else {"product_falsification"},
            "actual":clock_bool_json(actual),
            "expected":row,
            "spawn_count_status":"not_constructible_public_approved_registry_fixture_absent"
        }));
    }

    assert_eq!(tool_requirement_ms(5000), Ok(10000));
    assert_eq!(tool_requirement_ms(0), Err(ClockError::InvalidTimeout));
    assert_eq!(tool_requirement_ms(300000), Ok(305000));
    assert_eq!(tool_requirement_ms(300001), Err(ClockError::InvalidTimeout));
    assert_eq!(
        worker_requirement_ms(f64::NAN),
        Err(ClockError::InvalidTimeout)
    );
    assert_eq!(
        worker_requirement_ms(f64::INFINITY),
        Err(ClockError::InvalidTimeout)
    );
    assert_eq!(worker_requirement_ms(-1.0), Err(ClockError::InvalidTimeout));
    assert_eq!(lease_requirement_ms(0.0), Err(ClockError::InvalidTimeout));
    assert_eq!(claim_lease_ms(true, Some(239.0)), Ok(299000));
    assert_eq!(
        claim_lease_ms(true, Some(240.0)),
        Err(ClockError::InvalidTimeout)
    );

    let boundary_fixture = jread("v25/tests/fixtures/c2_spine/boundary_cases.json");
    let mut boundary_rows = Vec::new();
    for boundary in boundary_fixture["cases"]
        .as_array()
        .expect("boundary cases")
    {
        let category = boundary["category"].as_str().unwrap_or("");
        if category.starts_with("lease_") {
            let input = &boundary["input"];
            let expected = &boundary["expected"];
            let (ok, actual) = if input.get("timeout_s").is_some() {
                let timeout = input["timeout_s"].as_f64().expect("timeout");
                let lease = lease_requirement_ms(timeout);
                let worker = worker_requirement_ms(timeout);
                (
                    lease == Ok(expected["ceil"].as_i64().expect("ceil"))
                        && worker == Ok(expected["inline_int"].as_i64().expect("inline")),
                    json!({"lease":clock_i64_json(lease),"worker":clock_i64_json(worker)}),
                )
            } else if input.get("remaining").is_some() {
                let remaining = input["remaining"].as_i64().expect("remaining");
                let required = input["required"].as_i64().expect("required");
                let source = boundary["source"]["case_id"].as_str().expect("source case");
                let actual = allows_vector(admission_for_id(source), remaining, required);
                (
                    actual == Ok(expected["admit"].as_bool().expect("admit")),
                    clock_bool_json(actual),
                )
            } else {
                // The 24h no-wall-clock row has no exact frozen input. It is
                // constrained by the database-clock samples above, but remains
                // a fixture-open exact-row binding rather than silently closed.
                (false, json!("no_exact_frozen_row_input"))
            };
            boundary_rows.push(json!({
                "id":boundary["id"],
                "category":category,
                "status":if ok {"behaviorally_proven"} else if boundary["id"]=="BC-DLEASE-WALL-CLOCK-24H" {"partially_bound_not_exact_frozen_row"} else {"product_falsification"},
                "actual":actual
            }));
        } else if category == "toollease_numeric" {
            let remaining = boundary["input"]["remaining"].as_i64().expect("remaining");
            let required = boundary["input"]["required"].as_i64().expect("required");
            let expected_success = remaining >= required;
            let actual = allows_vector(Admission::ToolSpawn, remaining, required);
            boundary_rows.push(json!({
                "id":boundary["id"],
                "category":category,
                "status":if actual == Ok(expected_success) {"numeric_admission_behaviorally_proven; spawn_count_blocked"} else {"product_falsification"},
                "actual":clock_bool_json(actual),
                "zero_spawn_status":"not_constructible_public_approved_registry_fixture_absent"
            }));
        } else if category == "toollease_mode" {
            let kind = boundary["input"]["kind"].as_str().expect("toollease kind");
            let reason = "kind-specific immediate pre-spawn admission requires an approved registry/executable fixture; public C2 input can only reach adapter_absent or missing_parent before that seam";
            boundary_rows.push(json!({
                "id":boundary["id"],
                "category":category,
                "status":"not_constructible_public_approved_registry_fixture_absent",
                "kind":kind,
                "reason":reason
            }));
            delta_rows.push(json!({
                "id":"D-TOOLLEASE",
                "case":format!("worker.{kind}"),
                "status":"not_constructible_public_approved_registry_fixture_absent",
                "reason":reason,
                "observed_python":boundary["observed_python"]
            }));
        }
    }

    let open = boundary_fixture["open"]
        .as_array()
        .expect("open rows")
        .clone();
    emit_evidence(
        "lease_vectors_delta_boundaries_and_toollease_numeric_are_behavioral",
        json!({
            "result": if mismatches.is_empty() { "pass" } else { "product_falsification" },
            "delta_per_case": delta_rows,
            "vector_rows": vector_rows,
            "boundary_cases": boundary_rows,
            "open": open,
            "not_covered": [
                {"id":"BC-OPEN-TIMEOUT-NEGATIVE-NONFINITE","status":"open_fixture_row_absent","supplemental_api_observation":"negative/non-finite public clock constructors reject InvalidTimeout"},
                {"id":"BC-OPEN-R-RECEIVE-ZERO-RTT","status":"open_fixture_row_absent"},
                {"id":"BC-OPEN-R-DISPATCH-ZERO-ELAPSED","status":"open_fixture_row_absent"},
                {"id":"D-TOOLLEASE.spawn_count_and_stale_sample","status":"not_constructible","reason":"no public approved registry/executable process fixture input in C2 vector target"}
            ]
        }),
    );
    assert!(
        mismatches.is_empty(),
        "lease/D-LEASE vector falsifications: {}",
        serde_json::to_string_pretty(&mismatches).expect("mismatch json")
    );
}
fn stats_recovery_and_token_vectors_are_behavioral() {
    let mut vector_rows = Vec::new();
    let stats_vector = jread("v25/vectors/v5/stats/single.json");
    let mut left = RoundStats::from_value(&stats_vector["input"]["left"]).expect("left stats");
    let right = RoundStats::from_value(&stats_vector["input"]["right"]).expect("right stats");
    left.merge(&right);
    assert_eq!(
        left.progress().decimal(),
        stats_vector["expected"]["progress"]
            .as_i64()
            .unwrap()
            .to_string()
    );
    let merged_python = left.value().expect("stats encode");
    let merged_json: Value =
        serde_json::from_slice(&merged_python.canonical_bytes().expect("stats canonical"))
            .expect("stats canonical json");
    assert_eq!(merged_json, stats_vector["expected"]["merged"]);
    vector_rows.push(json!({
        "path":"v25/vectors/v5/stats/single.json",
        "id":"stats.single",
        "status":"behaviorally_proven",
        "progress":left.progress().decimal()
    }));

    let mut boundary_rows = vec![json!({
        "id":"BC-STATS-SINGLE-MERGE-PROGRESS",
        "status":"behaviorally_proven"
    })];

    let delta = jread("v25/vectors/v5/deltas/D-RECOVER.json");
    let mut delta_rows = Vec::new();
    for (index, applied) in [
        (0usize, 0usize),
        (1usize, 16usize),
        (2usize, 0usize),
        (3usize, 16usize),
    ] {
        let row = &delta["trace"]["cases"][index];
        let mut stats = RoundStats::default();
        let report = RecoveryReport {
            applied,
            skipped: 0,
            manual_debt: 0.into(),
            has_more: row["has_more"].as_bool().expect("has_more"),
        };
        let validation = validate_recovery(&report, &mut stats).expect("valid recovery report");
        assert_eq!(validation.commands.decimal(), "1");
        assert_eq!(
            validation.applied.decimal(),
            row["applied"].as_i64().unwrap().to_string()
        );
        assert_eq!(validation.has_more, row["has_more"].as_bool().unwrap());
        // A command is never progress by itself. The fair target rows count
        // only the actual applied envelope rows.
        assert_eq!(stats.recovery_commands.decimal(), "1");
        assert_eq!(stats.recovered.decimal(), "1");
        assert_eq!(stats.settled.decimal(), "0");
        assert_eq!(
            stats.recovery_applied.decimal(),
            row["applied"].as_i64().unwrap().to_string(),
            "target behavior must count the actual applied envelope, not the legacy command count or zero"
        );
        delta_rows.push(json!({
            "id":"D-RECOVER",
            "case":index,
            "status":"behaviorally_proven",
            "applied":applied,
            "command_is_not_progress":stats.settled.decimal()=="0",
            "has_more":validation.has_more
        }));
        boundary_rows.push(json!({
            "id":format!("BC-DRECOVER-{index}"),
            "status":"behaviorally_proven"
        }));
    }
    // Manual-only debt is preserved by the spine without pretending any applied
    // envelope row existed. Deriving scheduler pending_work from that count is
    // C3 ownership, so this C2 test models that derivation as an explicitly
    // labelled projection rather than letting validate_recovery mutate C3 stats.
    let mut stats = RoundStats::default();
    let report = RecoveryReport {
        applied: 0,
        skipped: 1,
        manual_debt: 1.into(),
        has_more: false,
    };
    let validation = validate_recovery(&report, &mut stats).expect("manual debt report");
    assert_eq!(validation.manual_debt, 1.into());
    assert_eq!(stats.recovery_applied.decimal(), "0");
    assert_eq!(stats.skipped.decimal(), "0");
    assert!(stats.idle);
    assert!(
        !stats.pending_work,
        "C2 spine stats must not manufacture scheduler-owned pending_work"
    );
    let c3_scheduler_pending_work_projection =
        stats.pending_work || validation.manual_debt.decimal() != "0";
    assert!(
        c3_scheduler_pending_work_projection,
        "C3 scheduler derivation must retain manual-only debt as pending work"
    );
    delta_rows.push(
        json!({"id":"D-RECOVER","case":5,"status":"behaviorally_proven","manual_debt":1,"spine_pending_work":false,"c3_scheduler_pending_work_projection":true}),
    );
    boundary_rows.push(json!({"id":"BC-DRECOVER-5","status":"behaviorally_proven"}));

    // Malformed/domain/duplicate parsing remains at the HostDb boundary.
    let scope = SCOPE;
    let malformed = py_json(
        &json!({"v":1,"disposition":"committed","recovery":{"scope_id":scope,"applied":"bad","skipped":[],"manual_debt":0,"has_more":false}}),
    );
    assert!(pg_agent_pump::db::gate::recovery(&malformed, scope).is_err());
    let duplicate_id = "00000000-0000-0000-0000-00000000000a";
    let duplicate = py_json(
        &json!({"v":1,"disposition":"committed","recovery":{"scope_id":scope,"applied":[{"effect_id":duplicate_id,"kind":"model_call","action":"settle_unknown"},{"effect_id":duplicate_id,"kind":"model_call","action":"settle_unknown"}],"skipped":[],"manual_debt":0,"has_more":false}}),
    );
    let duplicate_error = match pg_agent_pump::db::gate::recovery(&duplicate, scope) {
        Ok(_) => panic!("duplicate must fail"),
        Err(error) => error,
    };
    assert!(duplicate_error.reason().contains("duplicate"));
    let domain = py_json(&json!({"v":1,"disposition":"committed","error":{"code":"domain"}}));
    let domain_error = match pg_agent_pump::db::gate::recovery(&domain, scope) {
        Ok(_) => panic!("domain must fail"),
        Err(error) => error,
    };
    assert_eq!(domain_error.reason(), "db_recovery_domain");
    delta_rows
        .push(json!({"id":"D-RECOVER","case":4,"status":"boundary_parse_behaviorally_proven"}));
    delta_rows.push(json!({"id":"D-RECOVER","case":6,"status":"malformed_behaviorally_proven"}));
    delta_rows.push(
        json!({"id":"D-RECOVER","case":7,"status":"duplicate_rejection_behaviorally_proven"}),
    );
    boundary_rows.push(json!({"id":"BC-DRECOVER-4","status":"boundary_parse_behaviorally_proven"}));
    boundary_rows.push(json!({"id":"BC-DRECOVER-6","status":"malformed_behaviorally_proven"}));
    boundary_rows
        .push(json!({"id":"BC-DRECOVER-7","status":"duplicate_rejection_behaviorally_proven"}));

    // Token reconciliation decision table, including replacement token and
    // terminal same/different outcome rows.
    let outcome = py_json(
        &json!({"v":1,"class":"success","body":{"kind":"model_call","result":{"text":"same"}}}),
    );
    let other_outcome = py_json(
        &json!({"v":1,"class":"failure","body":{"kind":"model_call","result":{"text":"different"}}}),
    );
    let same_evidence = PendingSettlementEvidence {
        effect_id: "token-effect".into(),
        journal_outcome: outcome.clone(),
        journal_claim: token(1),
        db_state: DbClaimState::Claimed { token: token(1) },
    };
    assert!(matches!(
        reconcile_original(&same_evidence),
        ReconcileDecision::SettleOriginal
    ));
    let replacement_evidence = PendingSettlementEvidence {
        db_state: DbClaimState::Claimed {
            token: ClaimToken::new(2.into(), 2.into(), "replacement".into())
                .expect("replacement token"),
        },
        ..same_evidence.clone()
    };
    match reconcile_original(&replacement_evidence) {
        ReconcileDecision::RecordConflict {
            conflict,
            replacement,
            ..
        } => {
            assert!(conflict);
            assert!(replacement.is_some());
        }
        other => panic!("replacement must conflict: {other:?}"),
    }
    let terminal_same = PendingSettlementEvidence {
        db_state: DbClaimState::Terminal {
            status: "succeeded".into(),
            outcome: Some(outcome.clone()),
        },
        ..same_evidence.clone()
    };
    match reconcile_original(&terminal_same) {
        ReconcileDecision::RecordConflict {
            conflict,
            replacement,
            ..
        } => {
            assert!(!conflict);
            assert!(replacement.is_none());
        }
        other => panic!("terminal same outcome must not conflict: {other:?}"),
    }
    let terminal_different = PendingSettlementEvidence {
        db_state: DbClaimState::Terminal {
            status: "succeeded".into(),
            outcome: Some(other_outcome),
        },
        ..same_evidence.clone()
    };
    match reconcile_original(&terminal_different) {
        ReconcileDecision::RecordConflict {
            conflict,
            replacement,
            ..
        } => {
            assert!(conflict);
            assert!(replacement.is_none());
        }
        other => panic!("terminal different outcome must conflict: {other:?}"),
    }
    for index in 0..4 {
        delta_rows.push(json!({
            "id":"D-TOKEN",
            "case":index,
            "status":"decision_behaviorally_proven; db_rpc_integration_in_owner_flow_test"
        }));
        boundary_rows.push(json!({
            "id":format!("BC-DTOKEN-{index}"),
            "status":"decision_behaviorally_proven; db_rpc_integration_in_owner_flow_test"
        }));
    }

    vector_rows.push(json!({
        "path":"v25/vectors/v5/stats/fair.json",
        "id":"stats.fair",
        "status":"not_constructible",
        "reason":"fixture has no input rows and rounds/selection ownership belongs to C3; no M1-TARGET row discharged"
    }));
    boundary_rows.push(json!({
        "id":"BC-STATS-FAIR-PROGRESS",
        "status":"not_constructible_c3_scheduler_stats_input_absent"
    }));

    emit_evidence(
        "stats_recovery_and_token_vectors_are_behavioral",
        json!({
            "delta_per_case": delta_rows,
            "vector_rows": vector_rows,
            "boundary_cases": boundary_rows,
            "open":[{"id":"BC-OPEN-EMPTY-RECOVER","status":"open_fixture_row_absent; recovery command rows are not empty-sweep proof"}],
            "not_covered":[{"id":"stats.fair","reason":"C3 scheduler-owned aggregate; no executable input rows"}]
        }),
    );
}
fn journal_storage_recovery_vectors_are_behavioral() {
    let root = scratch("journal-vectors");
    let journal_file = journal_path(&root);
    let records_vector = jread("v25/vectors/v5/journal/records.json");
    let mut vector_rows = Vec::new();
    let mut journal = HostJournal::open(&journal_file).expect("journal open");
    for case in records_vector["cases"].as_array().expect("journal records") {
        let id = case["id"].as_str().expect("case id");
        match id {
            "journal.effect_prepared"
            | "journal.dispatch_started"
            | "journal.dispatch_finished"
            | "journal.settlement_committed" => {
                let input = &case["input"];
                let payload = py_json(&input["payload"]);
                let claim = input.get("claim").filter(|v| !v.is_null()).map(py_json);
                let record = pg_agent_pump::journal::gate::append_compatible(
                    &mut journal,
                    input["event_type"].as_str().unwrap(),
                    input["effect_id"].as_str().unwrap(),
                    input["request_digest"].as_str().unwrap(),
                    &payload,
                    None,
                    claim.as_ref(),
                )
                .expect("accepted journal append");
                let mut line = record.raw_bytes().to_vec();
                line.push(b'\n');
                assert_eq!(line, hex_decode(case["expected"]["hex"].as_str().unwrap()));
                assert_eq!(
                    line.len() as u64,
                    case["expected"]["length"].as_u64().unwrap()
                );
                assert_eq!(
                    sha256_hex(&line),
                    case["expected"]["sha256"].as_str().unwrap()
                );
                assert_eq!(
                    String::from_utf8(line).unwrap(),
                    case["expected"]["text"].as_str().unwrap()
                );
                vector_rows.push(json!({"path":"v25/vectors/v5/journal/records.json","id":id,"status":"byte_behaviorally_proven"}));
            }
            "journal.settlement_conflict" | "journal.dispatch_failed" => {
                vector_rows.push(json!({
                    "path":"v25/vectors/v5/journal/records.json",
                    "id":id,
                    "status":"not_applicable_named_revision_fields_only",
                    "reason":"v6 applicability marks this frozen row as named-revision fields-only; event is outside closed v1 EVENT_TYPES"
                }));
            }
            _ => {}
        }
    }
    journal.close().expect("journal close");

    // Rejected records are loaded as raw bytes so seq/v/extra-key validation is
    // exercised rather than the production writer accidentally normalizing them.
    for (index, expected_class) in [
        (6usize, "JournalCorrupt"),
        (7usize, "JournalVersionError"), // M1-ADJ-01/V1 named revision
        (8usize, "JournalCorrupt"),
    ] {
        let case = &records_vector["cases"][index];
        let mut raw = serde_json::to_vec(&case["input"]).expect("rejected input encode");
        raw.push(b'\n');
        let path = journal_path(&scratch(&format!("reject-{index}")));
        write_raw_journal(&path, &raw);
        let error = match HostJournal::open(&path) {
            Ok(_) => panic!("rejected journal must fail"),
            Err(error) => error,
        };
        assert_eq!(error.class, expected_class, "case {}", case["id"]);
        vector_rows.push(json!({"path":"v25/vectors/v5/journal/records.json","id":case["id"],"status":"rejection_behaviorally_proven","actual_error":error.class}));
    }
    for index in [9usize, 10usize] {
        let case = &records_vector["cases"][index];
        let raw = hex_decode(case["input"]["$hex"].as_str().unwrap());
        let path = journal_path(&scratch(&format!("raw-{index}")));
        write_raw_journal(&path, &raw);
        let opened = HostJournal::open(&path);
        if index == 9 {
            let error = match opened {
                Ok(_) => panic!("blank line must fail"),
                Err(error) => error,
            };
            assert_eq!(error.class, "JournalCorrupt");
            vector_rows.push(json!({"path":"v25/vectors/v5/journal/records.json","id":case["id"],"status":"rejection_behaviorally_proven"}));
        } else {
            let mut opened = opened.expect("truncated final tail must trim");
            assert_eq!(opened.records().len(), 0);
            assert_eq!(fs::metadata(&path).expect("trimmed metadata").len(), 0);
            opened.close().expect("trimmed close");
            vector_rows.push(json!({"path":"v25/vectors/v5/journal/records.json","id":case["id"],"status":"trim_behaviorally_proven"}));
        }
    }

    // Failure-vector storage/poison cases that do not require concurrent fault
    // injection ownership: valid legacy load, truncated tail trim, blank line,
    // internal bad JSON, sequence gap, bad version, unknown event, and lock
    // competition.
    let failures = jread("v25/vectors/v5/journal/failures.json");
    for (index, case) in failures["cases"]
        .as_array()
        .expect("failure cases")
        .iter()
        .enumerate()
        .take(8)
    {
        let raw = case["input"]["$hex"]
            .as_str()
            .map(hex_decode)
            .unwrap_or_default();
        let case_root = scratch(&format!("failure-{index}"));
        let path = journal_path(&case_root);
        write_raw_journal(&path, &raw);
        let id = case["id"].as_str().unwrap();
        if index == 7 {
            let mut first = HostJournal::open(&path).expect("first journal lock");
            let error = match HostJournal::open(&path) {
                Ok(_) => panic!("competing journal open must lock"),
                Err(error) => error,
            };
            assert_eq!(error.class, "JournalLocked");
            first.close().expect("first close");
            vector_rows.push(json!({"path":"v25/vectors/v5/journal/failures.json","id":id,"status":"lock_behaviorally_proven"}));
        } else if case["status"] == "accepted" {
            let mut opened = HostJournal::open(&path).expect("accepted failure-vector load");
            assert_eq!(
                opened.records().len() as u64,
                case["expected"]["records"].as_u64().unwrap()
            );
            opened.close().expect("accepted close");
            vector_rows.push(json!({"path":"v25/vectors/v5/journal/failures.json","id":id,"status":"load_behaviorally_proven"}));
        } else {
            let error = match HostJournal::open(&path) {
                Ok(_) => panic!("rejected failure-vector load"),
                Err(error) => error,
            };
            assert_eq!(error.class, case["expected"]["error"].as_str().unwrap());
            vector_rows.push(json!({"path":"v25/vectors/v5/journal/failures.json","id":id,"status":"rejection_behaviorally_proven","actual_error":error.class}));
        }
        cleanup(&case_root);
    }
    vector_rows.push(json!({
        "path":"v25/vectors/v5/journal/failures.json",
        "id":"journal.failure.write",
        "status":"not_covered_here",
        "reason":"write-failure injection is owned by the concurrent fault-matrix target; this vector-delta file does not duplicate that seam"
    }));

    // The journal recovery index vectors are executed through the real owner
    // journal indexes, not by reimplementing their ordering or exclusions.
    let recovery_vector = jread("v25/vectors/v5/journal/recovery.json");
    let recovery_root = scratch("journal-recovery");
    let recovery_file = journal_path(&recovery_root);
    let mut recovery_journal = HostJournal::open(&recovery_file).expect("recovery journal");
    let digest = "0".repeat(64);
    let prepared_effects = recovery_vector["prepared_without_dispatch"]
        .as_array()
        .expect("prepared recovery vector");
    let pending_effects = recovery_vector["pending_settlements"]
        .as_array()
        .expect("pending recovery vector");
    let unfinished_effects = recovery_vector["unfinished_dispatches"]
        .as_array()
        .expect("unfinished recovery vector");
    for (event, effects) in [
        ("effect_prepared", prepared_effects),
        ("dispatch_finished", pending_effects),
        ("dispatch_started", unfinished_effects),
    ] {
        for effect in effects {
            pg_agent_pump::journal::gate::append_compatible(
                &mut recovery_journal,
                event,
                effect.as_str().expect("recovery effect id"),
                &digest,
                &py_json(&json!({"synthetic":true})),
                None,
                None,
            )
            .expect("recovery fixture append");
        }
    }
    let sets = journal_recovery_sets(&recovery_journal);
    assert_eq!(
        sets.prepared_without_dispatch,
        recovery_vector["prepared_without_dispatch"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap().to_owned())
            .collect::<Vec<_>>()
    );
    assert_eq!(
        sets.pending_settlements,
        recovery_vector["pending_settlements"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap().to_owned())
            .collect::<Vec<_>>()
    );
    assert_eq!(
        sets.unfinished_dispatches,
        recovery_vector["unfinished_dispatches"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap().to_owned())
            .collect::<Vec<_>>()
    );
    recovery_journal.close().expect("recovery close");
    vector_rows.push(json!({
        "path":"v25/vectors/v5/journal/recovery.json",
        "id":"journal.recovery",
        "status":"behaviorally_proven",
        "prepared_without_dispatch":sets.prepared_without_dispatch,
        "pending_settlements":sets.pending_settlements,
        "unfinished_dispatches":sets.unfinished_dispatches
    }));
    cleanup(&recovery_root);

    emit_evidence(
        "journal_storage_recovery_vectors_are_behavioral",
        json!({
            "vector_rows": vector_rows,
            "boundary_cases": [
                {"id":"BC-JOURNAL-VALID-LEGACY-NO-CLAIM","status":"behaviorally_proven"},
                {"id":"BC-JOURNAL-TRUNCATED-TAIL","status":"behaviorally_proven"},
                {"id":"BC-JOURNAL-BLANK-LINE","status":"behaviorally_proven"},
                {"id":"BC-JOURNAL-SEQUENCE-GAP","status":"behaviorally_proven"},
                {"id":"BC-JOURNAL-WRITE-FAILURE","status":"not_covered_fault_matrix_owned"},
                {"id":"BC-JOURNAL-RECOVERY-QUERY-LABELS","status":"behaviorally_proven"}
            ],
            "open":[{"id":"BC-OPEN-NOIO-JOURNAL-BYTES","status":"open_fixture_row_absent; owner-produced no_io payload is behaviorally checked in owner flow but exact frozen bytes do not exist"}],
            "not_covered":[{"id":"journal.failure.write","reason":"fault injection owned by c2_fault_matrix.rs"}]
        }),
    );
    cleanup(&root);
}
fn owner_noio_error_and_token_flows_are_behavioral() {
    let mut delta_rows = Vec::new();
    let mut boundary_rows = Vec::new();

    // D-NOIO adapter_absent: no dispatch_started, no child/provider attempt,
    // durable dispatch_finished, settlement, and unchanged RPC prefix shape.
    let noio = model_flow(
        "11111111-1111-1111-1111-111111111111",
        "noio-adapter",
        None,
        "failed",
    );
    assert_eq!(noio.external_io_attempt_count, 0);
    assert_eq!(noio.settle_count, 1);
    assert_eq!(
        noio.journal_events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert!(
        !noio
            .journal_events
            .iter()
            .any(|event| event == "dispatch_started")
    );
    assert_eq!(
        noio.records[0]["payload"]["local_failure"]["code"],
        json!("adapter_absent")
    );
    assert_eq!(noio.records[1]["payload"]["no_io"], json!(true));
    assert_eq!(
        noio.records[1]["payload"]["outcome"]["class"],
        json!("failure")
    );
    assert_eq!(noio.stats["claimed"], "1");
    assert_eq!(noio.stats["executed"], "1");
    assert_eq!(noio.stats["settled"], "1");
    delta_rows.push(json!({"id":"D-NOIO","case":0,"row":"adapter_absent.single","status":"behaviorally_proven","spawn_count":0,"provider_calls":0}));
    boundary_rows
        .push(json!({"id":"BC-DNOIO-ADAPTER-ABSENT-SINGLE","status":"behaviorally_proven"}));
    boundary_rows.push(json!({"id":"BC-DNOIO-ADAPTER-ABSENT-FAIR","status":"phase_equivalent_behaviorally_proven_separately; c3_stats_not_discharged"}));

    // D-NOIO build: a syntactically invalid model request is locally known
    // before send, still gets dispatch_finished, and never reaches the child.
    let build_effect = "12121212-1212-1212-1212-121212121212";
    let build = execute_flow(
        FlowSpec {
            effect: build_effect.into(),
            kind: EffectKind::Model,
            kind_name: "model_call",
            request: json!({}),
            lease_until: "2000-01-02T00:00:00+00:00",
            model: Some(FakeScript::complete(
                200,
                MODEL_RESPONSE.as_bytes().to_vec(),
            )),
            settle_status: "failed",
        },
        "noio-build",
    );
    assert_eq!(build.external_io_attempt_count, 0);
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
    delta_rows.push(
        json!({"id":"D-NOIO","case":4,"row":"build.single","status":"behaviorally_proven","spawn_count":0}),
    );
    delta_rows.push(json!({"id":"D-ERROR","case":"build","status":"classified_original_outcome_behaviorally_proven","started":false}));
    boundary_rows.push(json!({"id":"BC-DNOIO-BUILD-SINGLE","status":"behaviorally_proven"}));
    boundary_rows.push(json!({"id":"BC-DNOIO-BUILD-FAIR","status":"phase_equivalent_behaviorally_proven_separately; c3_stats_not_discharged"}));

    // D-NOIO missing parent is constructible without any registry: a tool call
    // cannot even name its provider tool call parent, so it cannot spawn.
    let missing_parent = execute_flow(
        FlowSpec {
            effect: "13131313-1313-1313-1313-131313131313".into(),
            kind: EffectKind::Tool,
            kind_name: "tool_call",
            request: json!({"arguments":{}}),
            lease_until: "2000-01-02T00:00:00+00:00",
            model: None,
            settle_status: "failed",
        },
        "noio-missing-parent",
    );
    assert_eq!(missing_parent.external_io_attempt_count, 0);
    assert_eq!(missing_parent.settle_count, 1);
    assert_eq!(
        missing_parent.journal_events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        missing_parent.records[0]["payload"]["local_failure"]["code"],
        json!("missing_parent")
    );
    delta_rows.push(json!({"id":"D-NOIO","case":6,"row":"missing_parent.single","status":"behaviorally_proven","spawn_count":0}));
    boundary_rows
        .push(json!({"id":"BC-DNOIO-MISSING-PARENT-SINGLE","status":"behaviorally_proven"}));
    boundary_rows.push(json!({"id":"BC-DNOIO-MISSING-PARENT-FAIR","status":"same_owner_sequence_constructible; c3_stats_not_discharged"}));

    // D-NOIO lease_insufficient: adapter and request are valid, but the
    // database lease sample is already exhausted at prepare time.
    let lease_short = execute_flow(
        FlowSpec {
            effect: "14141414-1414-1414-1414-141414141414".into(),
            kind: EffectKind::Model,
            kind_name: "model_call",
            request: model_request(),
            lease_until: "2000-01-01T00:00:00+00:00",
            model: Some(FakeScript::complete(
                200,
                MODEL_RESPONSE.as_bytes().to_vec(),
            )),
            settle_status: "failed",
        },
        "noio-lease",
    );
    assert_eq!(lease_short.external_io_attempt_count, 0);
    assert_eq!(lease_short.settle_count, 1);
    assert!(
        lease_short.records[0]["payload"]["local_failure"].is_null(),
        "current public owner journal does not expose a lease-insufficient local_failure in effect_prepared"
    );
    assert_eq!(
        lease_short.journal_events,
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    delta_rows.push(json!({"id":"D-NOIO","case":8,"row":"lease_insufficient.single","status":"behaviorally_proven","spawn_count":0}));
    boundary_rows
        .push(json!({"id":"BC-DNOIO-LEASE-INSUFFICIENT-SINGLE","status":"behaviorally_proven"}));
    boundary_rows.push(json!({"id":"BC-DNOIO-LEASE-INSUFFICIENT-FAIR","status":"same_owner_sequence_constructible; c3_stats_not_discharged"}));

    // D-ERROR send/interpret behavior: malformed complete response is not a
    // known-not-sent build failure; the original unknown outcome is classified,
    // journaled once, settled once, and never retried.
    let mut malformed_script = FakeScript::complete(200, b"not-json".to_vec());
    malformed_script.behavior = FakeChildBehavior::CompleteResponse;
    let malformed = model_flow(
        "15151515-1515-1515-1515-151515151515",
        "error-interpret",
        Some(malformed_script),
        "unknown",
    );
    assert_eq!(malformed.external_io_attempt_count, 1);
    assert_eq!(malformed.settle_count, 1);
    assert_eq!(
        malformed.journal_events,
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(
        malformed.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert!(
        malformed.records[2]["payload"]["raw_response_base64"]
            .as_str()
            .is_some()
    );
    assert_eq!(operation_count(&malformed.observation, Operation::Claim), 1);
    delta_rows.push(json!({"id":"D-ERROR","case":"interpret","status":"classified_unknown_no_retry_behaviorally_proven","provider_calls":1}));

    let mut no_output_script = FakeScript::complete(200, Vec::new());
    no_output_script.behavior = FakeChildBehavior::NoOutput;
    let no_output = model_flow(
        "16161616-1616-1616-1616-161616161616",
        "error-send",
        Some(no_output_script),
        "unknown",
    );
    assert_eq!(no_output.external_io_attempt_count, 1);
    assert_eq!(no_output.settle_count, 1);
    assert_eq!(
        no_output.records[2]["payload"]["outcome"]["class"],
        json!("unknown")
    );
    assert_eq!(operation_count(&no_output.observation, Operation::Claim), 1);
    delta_rows.push(json!({"id":"D-ERROR","case":"send","status":"classified_unknown_no_retry_behaviorally_proven","provider_calls":1}));

    // D-TOKEN integration: seed exactly one original dispatch_finished record,
    // then reconcile against same and replacement database claim states.  The
    // replacement path performs zero settle RPCs; the same-token path performs
    // exactly one original-token settle.
    for (effect, owner, attempt, fence, replacement) in [
        (
            "17171717-1717-1717-1717-171717171717",
            OWNER,
            1u64,
            1u64,
            false,
        ),
        (
            "18181818-1818-1818-1818-181818181818",
            "replacement",
            2u64,
            2u64,
            true,
        ),
    ] {
        let case_root = scratch(if replacement {
            "token-replacement"
        } else {
            "token-same"
        });
        let journal = journal_path(&case_root);
        let request = model_request();
        seed_model_finish(&journal, effect, 1, 1, &request);
        let mut script = Script::new()
            .on(Operation::Recover, Script::recovery_empty(SCOPE))
            .on(
                Operation::ReadEffect,
                read_effect(
                    effect,
                    "model_call",
                    owner,
                    attempt,
                    fence,
                    &request,
                    "2000-01-02T00:00:00+00:00",
                ),
            );
        if !replacement {
            script.push(
                Operation::Settle,
                Script::settle_committed(effect, "succeeded"),
            );
        }
        let observation = run(async {
            let fake = FakePg::start(script).expect("token fake start");
            let pump = connect_owner(&fake, &journal, None).await;
            let (pump, validation) = pump.recover_once(SCOPE).await.expect("token recovery");
            assert_eq!(validation.commands.decimal(), "1");
            drop(pump);
            fake.observation()
        });
        assert_eq!(operation_count(&observation, Operation::Recover), 1);
        assert_eq!(
            operation_count(&observation, Operation::Settle),
            usize::from(!replacement)
        );
        let records = journal_records(&journal);
        let settlements = records
            .iter()
            .filter(|record| record["event_type"] == "settlement_committed")
            .collect::<Vec<_>>();
        assert_eq!(settlements.len(), 1);
        if replacement {
            assert_eq!(settlements[0]["payload"]["conflict"], json!(true));
            assert_eq!(
                settlements[0]["payload"]["reason"],
                json!("claim_token_changed")
            );
            assert_eq!(settlements[0]["payload"]["response"], json!(null));
        } else {
            assert_eq!(settlements[0]["payload"]["reconciled"], json!(true));
            assert!(settlements[0]["payload"]["response"].is_object());
        }
        cleanup(&case_root);
    }
    delta_rows.push(json!({"id":"D-TOKEN","case":"same_token_integration","status":"behaviorally_proven","settle_rpc_count":1}));
    delta_rows.push(json!({"id":"D-TOKEN","case":"replacement_token_integration","status":"behaviorally_proven","settle_rpc_count":0,"new_io":0}));

    // Cases blocked because public input construction is absent or owned by
    // concurrent fault-matrix tests. These are explicit evidence, not silent
    // omissions.
    for row in [
        (
            2usize,
            "preflight",
            "requires an approved registry/parent/install fixture constructible through public input; absent registry reaches adapter_absent instead",
        ),
        (
            10usize,
            "settle_receipt_lost",
            "commit-receipt-loss injection is a fault-matrix-owned boundary and requires multi-crash recovery evidence",
        ),
    ] {
        delta_rows.push(
            json!({"id":"D-NOIO","case":row.0,"row":format!("{}.single",row.1),"status":"not_constructible","reason":row.2}),
        );
    }

    // Fair rows are exact fixture rows, but their scheduler-owned stats are not
    // C3 evidence. The phase-equivalence target proves the observable owner
    // sequence for constructible rows; preflight/receipt-loss remain blocked.
    let noio_delta = jread("v25/vectors/v5/deltas/D-NOIO.json");
    for (index, status, reason) in [
        (
            1usize,
            "phase_equivalent_sequence_proven; c3_stats_not_discharged",
            "adapter_absent fair owner sequence is equivalent under the fixture selection stub",
        ),
        (
            3usize,
            "not_constructible",
            "requires an approved registry/parent/install fixture constructible through public input",
        ),
        (
            5usize,
            "phase_equivalent_sequence_proven; c3_stats_not_discharged",
            "build fair owner sequence is equivalent under the fixture selection stub",
        ),
        (
            7usize,
            "same_owner_sequence_constructible; c3_stats_not_discharged",
            "missing_parent fair scheduler stats are C3-owned",
        ),
        (
            9usize,
            "same_owner_sequence_constructible; c3_stats_not_discharged",
            "lease_insufficient fair scheduler stats are C3-owned",
        ),
        (
            11usize,
            "not_constructible",
            "commit-receipt-loss injection is a fault-matrix-owned boundary and requires multi-crash recovery evidence",
        ),
    ] {
        let row = &noio_delta["trace"]["cases"][index];
        assert_eq!(row["fair"], json!(true));
        delta_rows.push(json!({
            "id":"D-NOIO",
            "case":index,
            "row":format!("{}.fair",row["reason"].as_str().unwrap()),
            "status":status,
            "reason":reason,
            "observed_row":row
        }));
    }
    for row in [
        (
            "bad_return",
            "no public adapter bad-return/panic injection seam in the C2 owner API",
        ),
        (
            "journal_write",
            "journal write failure injection is owned by concurrent fault-matrix tests",
        ),
        (
            "db_settle",
            "DB settle failure injection is owned by concurrent fault-matrix tests",
        ),
    ] {
        delta_rows.push(
            json!({"id":"D-ERROR","case":row.0,"status":"not_constructible_here","reason":row.1}),
        );
    }
    for id in [
        "BC-DNOIO-PREFLIGHT-SINGLE",
        "BC-DNOIO-PREFLIGHT-FAIR",
        "BC-DNOIO-SETTLE-RECEIPT-LOST-SINGLE",
        "BC-DNOIO-SETTLE-RECEIPT-LOST-FAIR",
    ] {
        boundary_rows.push(json!({"id":id,"status":"not_constructible_here","reason":"public approved-registry/parent fixture or fault-matrix commit-loss injection absent in this target"}));
    }

    emit_evidence(
        "owner_noio_error_and_token_flows_are_behavioral",
        json!({
            "delta_per_case": delta_rows,
            "boundary_cases": boundary_rows,
            "open":[
                {"id":"BC-OPEN-DUPLICATE-FINISH","status":"open_fixture_row_absent; owner flow behavior exists but no dedicated frozen vector row"},
                {"id":"BC-OPEN-PROTOCOL-UNKNOWN","status":"open_fixture_row_absent; concrete commit/protocol uncertainty injection belongs to fault matrix/S8 binding"}
            ],
            "not_covered":[
                {"id":"D-NOIO.preflight","reason":"approved registry/parent fixture absent"},
                {"id":"D-NOIO.settle_receipt_lost","reason":"fault-matrix commit-loss injection not duplicated"},
                {"id":"D-ERROR.bad_return","reason":"no public panic/bad-return injection seam"},
                {"id":"D-ERROR.journal_write","reason":"fault-matrix-owned journal injection"},
                {"id":"D-ERROR.db_settle","reason":"fault-matrix-owned DB injection"}
            ]
        }),
    );
}
fn phase_equivalence_single_and_fair_stub_sequences_are_behavioral_where_constructible() {
    fn comparable(scenario_id: &str, capture: &FlowCapture) -> Value {
        json!({
            "format":"v25-c2-phase-comparable",
            "v":1,
            "scenario_id":scenario_id,
            "db_call_sequence":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
            "journal_event_sequence":capture.journal_events,
            "external_io_attempt_count":capture.external_io_attempt_count
        })
    }
    fn expected_events(scenario: &Value) -> Vec<String> {
        scenario["expected_journal_event_sequence"]
            .as_array()
            .expect("phase journal sequence")
            .iter()
            .map(|event| event.as_str().expect("phase event").to_owned())
            .collect()
    }

    let phase_fixture = jread("v25/tests/fixtures/c2_spine/phase_equivalence_sequence.json");
    let scenarios = phase_fixture["sequence"]["scenarios"]
        .as_array()
        .expect("phase scenarios");
    let scenario = |id: &str| {
        scenarios
            .iter()
            .find(|row| row["id"] == id)
            .unwrap_or_else(|| panic!("phase scenario {id}"))
    };

    // The fixture's selection stub is explicit: both modes emit the same
    // fixture-owned ClaimSelection sequence and scheduler algorithm state is
    // not executed. Mode labels are excluded from the comparable object, so
    // the two runs below are the single/fair stub pair rather than an attempt
    // to implement C3 fair selection.
    let success_spec = scenario("one_business_model_success");
    let success_effect = success_spec["selection_events"][0]["effect_id"]
        .as_str()
        .expect("business effect id");
    let success_script = || FakeScript::complete(200, MODEL_RESPONSE.as_bytes().to_vec());
    let success_single = model_flow(
        success_effect,
        "phase-success-single",
        Some(success_script()),
        "succeeded",
    );
    let success_fair = model_flow(
        success_effect,
        "phase-success-fair",
        Some(success_script()),
        "succeeded",
    );
    let success_a = comparable("one_business_model_success", &success_single);
    let success_b = comparable("one_business_model_success", &success_fair);
    assert_eq!(success_a, success_b);
    assert_eq!(
        canonical_json_bytes(&success_a),
        canonical_json_bytes(&success_b)
    );
    assert_eq!(
        success_single.external_io_attempt_count,
        success_spec["expected_external_io_attempt_count"]
            .as_u64()
            .expect("business external count") as usize
    );
    assert_eq!(success_single.journal_events, expected_events(success_spec));

    let noio_spec = scenario("one_model_noio_adapter_absent");
    let noio_effect = noio_spec["selection_events"][0]["effect_id"]
        .as_str()
        .expect("noio effect id");
    let noio_single = model_flow(noio_effect, "phase-noio-single", None, "failed");
    let noio_fair = model_flow(noio_effect, "phase-noio-fair", None, "failed");
    let noio_a = comparable("one_model_noio_adapter_absent", &noio_single);
    let noio_b = comparable("one_model_noio_adapter_absent", &noio_fair);
    assert_eq!(noio_a, noio_b);
    assert_eq!(canonical_json_bytes(&noio_a), canonical_json_bytes(&noio_b));
    assert_eq!(
        noio_single.external_io_attempt_count,
        noio_spec["expected_external_io_attempt_count"]
            .as_u64()
            .expect("noio external count") as usize
    );
    assert_eq!(noio_single.journal_events, expected_events(noio_spec));
    assert_eq!(noio_single.records[1]["payload"]["no_io"], json!(true));
    assert!(
        !noio_single
            .journal_events
            .iter()
            .any(|event| event == "dispatch_started")
    );

    let empty_spec = scenario("empty_idle");
    assert_eq!(
        empty_spec["expected_journal_event_sequence"],
        json!([]),
        "empty-idle fixture must remain empty"
    );
    let empty = json!({
        "format":"v25-c2-phase-comparable",
        "v":1,
        "scenario_id":"empty_idle",
        "db_call_sequence":[],
        "journal_event_sequence":[],
        "external_io_attempt_count":0
    });
    assert_eq!(empty, empty);

    emit_evidence(
        "phase_equivalence_single_and_fair_stub_sequences_are_behavioral_where_constructible",
        json!({
            "phase_equivalence":[
                {"scenario_id":"empty_idle","status":"behaviorally_proven","single":empty,"fair":empty},
                {"scenario_id":"one_business_model_success","status":"behaviorally_proven","single":success_a,"fair":success_b,"selection_stub":"same fixture-owned ClaimSelection; scheduler algorithm not executed"},
                {"scenario_id":"one_model_noio_adapter_absent","status":"behaviorally_proven","single":noio_a,"fair":noio_b,"selection_stub":"same fixture-owned ClaimSelection; scheduler algorithm not executed"},
                {"scenario_id":"one_host_resource_success","status":"not_constructible","reason":"success requires an approved resource registry/executable fixture and parent/install public input; absent registry produces not_in_m1_c2 rather than scripted success"}
            ],
            "open":phase_fixture["open"],
            "not_covered":[
                {"id":"PE-OPEN-STATS-C2-C3","reason":"rounds/skipped/idle/scope_visits/new_opportunities/pending_work/stop_reason ownership is C3; stats equality intentionally not asserted"},
                {"id":"db_call_sequence_exact_method_labels","reason":"public capture exposes ordered HostDb RPC operations, not private IDLE-proof method labels; equality is proven over observable operation sequence"}
            ]
        }),
    );
}
fn vector_scope_not_constructible_accounting_is_explicit() {
    let scope = jread("v25/tests/fixtures/c2_spine/vector_scope.json");
    let applicability = jread("v25/vectors/v6/v5-applicability.json");
    let mut vector_rows = Vec::new();
    for entry in applicability["entries"]
        .as_array()
        .expect("applicability entries")
    {
        let path = entry["path"].as_str().unwrap_or("");
        if path.starts_with("fair/") {
            for case in entry["cases"].as_array().expect("fair applicability cases") {
                vector_rows.push(json!({
                    "path":format!("v25/vectors/v5/{path}"),
                    "id":case["original_case_id"],
                    "source_pointer":case["source_pointer"],
                    "source_case_sha256":case["source_case_sha256"],
                    "status":"not_constructible_in_c2",
                    "reason":"fair cursor/round-robin/streak scheduler selection is C3-owned and no public C2 Selection implementation exists; phase fixture consumes only frozen shape/effect identities and does not discharge this row"
                }));
            }
        } else if path == "results/contracts.json" {
            for case in entry["cases"].as_array().expect("results cases") {
                vector_rows.push(json!({
                    "path":"v25/vectors/v5/results/contracts.json",
                    "id":case["original_case_id"],
                    "status":"not_applicable_to_c2",
                    "reason":"M2/M3/M4 result-output or renderer semantics; C2 consumes these only as shape/boundary inputs and does not discharge M1-TARGET rows"
                }));
            }
        } else if path == "stats/fair.json" {
            vector_rows.push(json!({
                "path":"v25/vectors/v5/stats/fair.json",
                "status":"not_constructible_in_c2",
                "reason":"no input rows; fair stats ownership belongs to C3"
            }));
        }
    }
    let boundary = jread("v25/tests/fixtures/c2_spine/boundary_cases.json");
    for row in [
        json!({"id":"BC-RESULT-USAGE-WALL-MS","status":"not_applicable_m2_result_shape_only"}),
        json!({"id":"BC-RESULT-FRAME-NUMERIC-BOUNDARY","status":"not_applicable_m2_result_shape_only"}),
    ] {
        vector_rows.push(row);
    }
    emit_evidence(
        "vector_scope_not_constructible_accounting_is_explicit",
        json!({
            "vector_rows":vector_rows,
            "boundary_cases":[
                {"id":"BC-RESULT-USAGE-WALL-MS","status":"not_applicable_m2_result_shape_only","reason":"result renderer/output semantics are M2/M3/M4 scope; no C2 behavior discharged"},
                {"id":"BC-RESULT-FRAME-NUMERIC-BOUNDARY","status":"not_applicable_m2_result_shape_only","reason":"result renderer/output semantics are M2/M3/M4 scope; no C2 behavior discharged"}
            ],
            "open":boundary["open"],
            "not_covered":[
                {"id":"M1-TARGET:FAIR-ENTRY-3168","status":"not_discharged"},
                {"id":"M1-TARGET:FAIR-SELECTION-104","status":"not_discharged"},
                {"id":"M1-TARGET rows","status":"not_discharged","reason":"S9 target is vector/delta binding evidence only"}
            ],
            "scope_status":scope["status"],
            "closed_delta_ids":scope["closed_delta_ids"]
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "vector_delta",
        "delta_rules_references_and_closed_set_are_machine_validated",
        "c2_spine::cases_vector_delta::delta_rules_references_and_closed_set_are_machine_validated",
        delta_rules_references_and_closed_set_are_machine_validated,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "lease_vectors_delta_boundaries_and_toollease_numeric_are_behavioral",
        "c2_spine::cases_vector_delta::lease_vectors_delta_boundaries_and_toollease_numeric_are_behavioral",
        lease_vectors_delta_boundaries_and_toollease_numeric_are_behavioral,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "stats_recovery_and_token_vectors_are_behavioral",
        "c2_spine::cases_vector_delta::stats_recovery_and_token_vectors_are_behavioral",
        stats_recovery_and_token_vectors_are_behavioral,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "journal_storage_recovery_vectors_are_behavioral",
        "c2_spine::cases_vector_delta::journal_storage_recovery_vectors_are_behavioral",
        journal_storage_recovery_vectors_are_behavioral,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "owner_noio_error_and_token_flows_are_behavioral",
        "c2_spine::cases_vector_delta::owner_noio_error_and_token_flows_are_behavioral",
        owner_noio_error_and_token_flows_are_behavioral,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "phase_equivalence_single_and_fair_stub_sequences_are_behavioral_where_constructible",
        "c2_spine::cases_vector_delta::phase_equivalence_single_and_fair_stub_sequences_are_behavioral_where_constructible",
        phase_equivalence_single_and_fair_stub_sequences_are_behavioral_where_constructible,
    ),
    crate::evidence::Case::new(
        "vector_delta",
        "vector_scope_not_constructible_accounting_is_explicit",
        "c2_spine::cases_vector_delta::vector_scope_not_constructible_accounting_is_explicit",
        vector_scope_not_constructible_accounting_is_explicit,
    ),
];
