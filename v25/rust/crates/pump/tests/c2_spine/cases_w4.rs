#![allow(dead_code)]

//! W4 resource and lease coverage packet.
//!
//! Resource rows are owner-spine FakePg evidence. Lease rows are deliberately
//! function-level clock evidence unless the public owner spine exposes the
//! exact behavior. Single/fair ledger rows are shared-spine logical replays;
//! no C3 scheduler execution is claimed.

use std::fs;
use std::path::Path;
use std::time::Duration;

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::{
    Admission, ClockError, OwnerEpoch, PgMicros, claim_lease_ms, gate, lease_requirement_ms,
    tool_requirement_ms, worker_requirement_ms,
};
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{
    ClaimOutcome, ClaimSelection, EffectKind, Idle, OwnerStopCause, Pump, ResourceKind,
};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, Registry, sha256_hex};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use serde_json::{Value, json};

use crate::fake_pg::{self, FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::{
    ApprovedFixture, EntryProtocol, OWNER, SCOPE, TIMEOUT_MS, TempDir, canonical_json_bytes,
    capture_fixture, declaration_value, hex_encode, sha256_file,
};

const LEASE_PLUS: &str = "2000-01-01T00:00:30+00:00";
const ENTRY_MODES: [&str; 2] = ["single", "fair"];
const EFFECT_BASE: &str = "00000000-0000-0000-0000-00000000";

const RESOURCE_PREPARE: &str = "c2_w4_resource_prepare_table_pre_start_noio_zero_spawn";
const RESOURCE_OUTCOME: &str = "c2_w4_resource_outcome_table_wire_shapes_and_inspect_boundaries";
const LEASE_MATH: &str = "c2_w4_lease_math_table_signed_db_time_rtt_age_requirements";
const LEASE_IDENTITY: &str = "c2_w4_lease_identity_table_token_epoch_and_unconstructible_sample";
const RESIDUAL_INGRESS: &str = "c2_w4b_residual_wire_ingress_divergence_probes";
const W23_RESOURCE_BOUNDED: &str =
    "c2_w23_resource_absence_same_effect_bounded_recovery_witness";

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w4 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w4-evidence"));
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
    row_status(
        &ledger_case(family, "single", variant),
        "unbound",
        json!({"blocker":blocker,"applies_to_entries":["single","fair"]}),
    )
}

fn effect_uuid(serial: usize) -> String {
    format!("{EFFECT_BASE}{serial:04x}")
}

fn effect_row(effect: &str, kind: &str, request: Value, lease_until: &str) -> Value {
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":null,
            "scope_id":SCOPE,
            "kind":kind,
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":lease_until,
            "request":request,
            "pin_id":null,
            "parent_effect_id":null,
            "ordinal":null
        }
    })
}

fn resource_script(
    fixture: Option<&ApprovedFixture>,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    installs_override: Option<String>,
) -> Script {
    let row = effect_row(effect, kind.as_str(), request, LEASE_PLUS).to_string();
    let installs = installs_override.unwrap_or_else(|| {
        fixture.map_or_else(
            || json!({"v":1,"items":[],"limit":64,"has_more":false,"next_cursor":null}).to_string(),
            ApprovedFixture::installs_page,
        )
    });
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, ResponsePlan::json(installs))
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(
            Operation::Settle,
            Script::settle_committed(effect, "failed"),
        )
        .on(Operation::Recover, Script::recovery_empty(SCOPE))
}

async fn connect_owner(fake: &FakePg, journal: &Path, registry: Option<Registry>) -> Pump<Idle> {
    let dsn = fake.dsn("c2w4");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w4 fake pg connect");
    let journal = HostJournal::open(journal).expect("w4 journal open");
    let model: Option<ModelOwnerParts> = None;
    Pump::try_new(db, journal, model, registry, PythonPolicy::default()).expect("w4 pump connect")
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w4 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w4 journal json"))
        .collect()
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
        .unwrap_or_else(|| panic!("missing journal payload {event} for {effect}"))
}

fn operation_sequence(observation: &fake_pg::Observation) -> Vec<Operation> {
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

fn operation_count(observation: &fake_pg::Observation, wanted: Operation) -> usize {
    operation_sequence(observation)
        .into_iter()
        .filter(|operation| *operation == wanted)
        .count()
}

struct ResourceFlow {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    no_io: bool,
    marker_exists: bool,
}

fn run_resource_flow(
    fixture: Option<&ApprovedFixture>,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    installs_override: Option<String>,
) -> ResourceFlow {
    let scratch = TempDir::new(&format!("w4-resource-{effect}"));
    let journal_path = scratch.path().join("host.journal");
    let script = resource_script(fixture, effect, kind, request, installs_override);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w4 fake pg start");
        let owner = connect_owner(
            &fake,
            &journal_path,
            fixture.map(|fixture| fixture.registry()),
        )
        .await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(kind),
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w4 resource claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w4 resource claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w4 resource prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("w4 resource run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    ResourceFlow {
        rows: journal_rows(&journal_path),
        operations: operation_sequence(&observation),
        stats,
        no_io,
        marker_exists: fixture.is_some_and(|fixture| fixture.artifacts.marker.exists()),
    }
}

fn assert_noio_flow(flow: &ResourceFlow, effect: &str, code: &str, detail: &str) -> Value {
    assert!(flow.no_io, "expected pre-start NoIo for {effect}");
    assert_eq!(flow.stats.claimed.decimal(), "1");
    assert_eq!(flow.stats.executed.decimal(), "1");
    assert_eq!(flow.stats.settled.decimal(), "1");
    assert!(!flow.marker_exists, "NoIo row must not spawn");
    assert_eq!(
        events_for_effect(&flow.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(flow.operations.last(), Some(&Operation::Settle));
    let finished = payload_for(&flow.rows, effect, "dispatch_finished");
    assert_eq!(finished.get("no_io").and_then(Value::as_bool), Some(true));
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    let reason = finished
        .pointer("/outcome/body/result/reason")
        .and_then(Value::as_str);
    assert_eq!(reason, Some(code), "NoIo outcome reason for {effect}");
    let prepared = payload_for(&flow.rows, effect, "effect_prepared");
    let local_failure_exposed = prepared.get("local_failure").is_some();
    json!({
        "no_io":true,
        "code":code,
        "expected_internal_detail":detail,
        "detail_observation":"resource preparation writes the ordinary effect_prepared payload before derive/preflight failure; the public journal exposes the exact NoIo reason but not the internal detail for registry-present resource rows",
        "local_failure_exposed_in_effect_prepared":local_failure_exposed,
        "operations":flow.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
        "journal_events":events_for_effect(&flow.rows,effect),
        "zero_spawn":true
    })
}

fn assert_wire_flow(
    flow: &ResourceFlow,
    effect: &str,
    class: &str,
    result_checks: &[(&str, Value)],
) -> Value {
    assert!(
        !flow.no_io,
        "expected dispatching resource flow for {effect}"
    );
    assert!(flow.marker_exists, "resource wire row must spawn");
    assert_eq!(flow.stats.executed.decimal(), "1");
    assert_eq!(flow.stats.settled.decimal(), "1");
    assert_eq!(
        events_for_effect(&flow.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    assert_eq!(flow.operations.last(), Some(&Operation::Settle));
    let finished = payload_for(&flow.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some(class)
    );
    for (pointer, expected) in result_checks {
        assert_eq!(
            finished.pointer(pointer),
            Some(expected),
            "wire result {pointer}"
        );
    }
    json!({
        "no_io":false,
        "class":class,
        "operations":flow.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
        "journal_events":events_for_effect(&flow.rows,effect),
        "spawned":true
    })
}

fn evidence_pair(rows: &mut Vec<Value>, family: &str, variant: &str, status: &str, detail: Value) {
    for entry in ENTRY_MODES {
        let mut detail = detail.clone();
        detail["shared_spine_entry_replay"] = json!(entry);
        rows.push(row_status(
            &ledger_case(family, entry, variant),
            status,
            detail,
        ));
    }
}

fn empty_installs_page() -> String {
    json!({"v":1,"items":[],"limit":64,"has_more":false,"next_cursor":null}).to_string()
}

struct ClaimProbe {
    outcome: String,
    stop_cause: Option<String>,
    operations: Vec<Operation>,
    journal_rows: Vec<Value>,
    input_sha256: String,
    input_len: usize,
}

fn run_resource_claim_probe(effect: &str, kind: &str, lease_until: Value) -> ClaimProbe {
    let scratch = TempDir::new(&format!("w4b-claim-{effect}"));
    let journal_path = scratch.path().join("host.journal");
    let mut row = effect_row(effect, kind, json!({}), LEASE_PLUS);
    row["effect"]["lease_until"] = lease_until;
    let raw = row.to_string();
    let input_sha256 = sha256_hex(raw.as_bytes());
    let input_len = raw.len();
    let script = Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(raw.clone()))
        .on(Operation::ReadEffect, ResponsePlan::json(raw));
    let (observation, outcome, stop_cause) = run(async {
        let fake = FakePg::start(script).expect("w4b fake pg start");
        let owner = connect_owner(&fake, &journal_path, None).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(ResourceKind::HostPrepare),
        };
        match owner.claim_and_reread(selection).await {
            Ok((_owner, ClaimOutcome::Claimed(_))) => {
                (fake.observation(), "claimed".to_owned(), None)
            }
            Ok((_owner, ClaimOutcome::Conflict)) => {
                (fake.observation(), "conflict".to_owned(), None)
            }
            Err(stop) => (
                fake.observation(),
                "owner_stop".to_owned(),
                Some(format!("{:?}", stop.cause)),
            ),
        }
    });
    ClaimProbe {
        outcome,
        stop_cause,
        operations: operation_sequence(&observation),
        journal_rows: journal_rows(&journal_path),
        input_sha256,
        input_len,
    }
}

fn claim_probe_json(probe: &ClaimProbe) -> Value {
    json!({
        "outcome":probe.outcome,
        "stop_cause":probe.stop_cause,
        "operations":probe.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
        "journal_event_count":probe.journal_rows.len(),
        "input_sha256":probe.input_sha256,
        "input_len":probe.input_len
    })
}

fn normal_resource_request(
    fixture: &ApprovedFixture,
    kind: ResourceKind,
    target: Option<&str>,
) -> Value {
    match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => json!({
            "install_id":fixture.install_id,
            "reservation":"reservation-c2-w4"
        }),
        ResourceKind::InspectResource => json!({
            "install_id":fixture.install_id,
            "target":target.expect("inspect target"),
            "target_reservation":"reservation-c2-w4"
        }),
    }
}

fn malformed_installs_page(fixture: &ApprovedFixture) -> String {
    json!({
        "v":1,
        "items":[{"install_id":fixture.install_id,"identity":null}],
        "limit":64,
        "has_more":false,
        "next_cursor":null
    })
    .to_string()
}

fn wrong_artifact_installs_page(fixture: &ApprovedFixture) -> String {
    json!({
        "v":1,
        "items":[{
            "install_id":fixture.install_id,
            "identity":fixture.identity,
            "version":fixture.version,
            "manifest_digest":fixture.manifest_digest,
            "artifact_digest":"0000000000000000000000000000000000000000000000000000000000000000",
            "adapter_digest":fixture.adapter_digest
        }],
        "limit":64,
        "has_more":false,
        "next_cursor":null
    })
    .to_string()
}

fn artifact_source(marker_literal: &str, mode: &str) -> String {
    match mode {
        "failure" => format!(
            r##"import json
import sys
MARKER = {marker_literal}
raw = sys.stdin.read()
with open(MARKER, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
frame = {{"ok": False, "v": 2, "error": {{"code":"tool_denied","message":"denied by w4 fixture"}}}}
sys.stdout.write(json.dumps(frame, separators=(",", ":")) + "\n")
sys.exit(3)
"##
        ),
        "unknown" => format!(
            r##"import sys
MARKER = {marker_literal}
raw = sys.stdin.read()
with open(MARKER, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
sys.stdout.write("not-json")
"##
        ),
        _ => panic!("unsupported w4 scripted artifact mode"),
    }
}

fn capture_scripted_fixture(label: &str, mode: &str) -> ApprovedFixture {
    let base = capture_fixture(label, "python", EntryProtocol::V2Plugin);
    let source = artifact_source(
        &serde_json::to_string(&base.artifacts.marker.to_string_lossy()).expect("marker json"),
        mode,
    );
    fs::write(&base.artifacts.artifact, source.as_bytes()).expect("w4 artifact rewrite");
    let artifact_digest = sha256_file(&base.artifacts.artifact);
    let descriptor_hex =
        hex_encode(&serde_json::to_vec(&base.descriptor).expect("descriptor json"));
    let output_schema = base
        .descriptor
        .pointer("/tool/output_schema")
        .expect("v2 output schema")
        .clone();
    let output_schema_hex =
        hex_encode(&serde_json::to_vec(&output_schema).expect("output schema json"));
    let cwd = base.cwd_string();
    let argv = json!([
        base.artifacts.runtime.to_string_lossy(),
        base.artifacts.artifact.to_string_lossy()
    ]);
    let entry = json!({
        "adapter_digest":base.adapter_digest,
        "adapter_id":base.adapter_id,
        "argv":argv,
        "artifact_digest":artifact_digest,
        "cwd":cwd,
        "entry_kind":"ApprovedPlugin",
        "environment_allowlist":[],
        "identity":base.identity,
        "language":base.language,
        "manifest_digest":base.manifest_digest,
        "protocol":2,
        "stderr_limit":16384,
        "stdout_limit":65536,
        "timeout_cap_ms":TIMEOUT_MS,
        "timeout_ms":TIMEOUT_MS,
        "tools":[{
            "descriptor_digest":base.descriptor_digest,
            "descriptor_hex":descriptor_hex,
            "key":base.tool_key,
            "output_schema_hex":output_schema_hex,
            "render":{
                "digest":"30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011",
                "id":"v24.text.plain",
                "version":1
            },
            "timeout_ms":TIMEOUT_MS
        }],
        "version":base.version,
        "workspace_root":cwd
    });
    let declaration = declaration_value("python", "script", &base.artifacts.runtime_digest);
    let document = json!({
        "entries":[{
            "entry":entry,
            "execution":{
                "declaration":declaration,
                "runtime_digest":base.artifacts.runtime_digest
            }
        }],
        "revision":format!("c2-w4-{label}"),
        "v":1
    });
    let raw = canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    let revision = format!("c2-w4-{label}");
    let source = ApprovedSource::capture(raw, &digest, &revision, ApprovalOrigin::Bootstrap)
        .expect("w4 custom approved source");
    Registry::initial(source.clone()).expect("w4 custom registry");
    let mut process_artifacts = base.artifacts;
    process_artifacts.artifact_digest = artifact_digest;
    ApprovedFixture {
        root: base.root,
        language: base.language,
        mode: base.mode,
        protocol: base.protocol,
        artifacts: process_artifacts,
        adapter_digest: base.adapter_digest,
        descriptor: base.descriptor,
        descriptor_digest: base.descriptor_digest,
        identity: base.identity,
        version: base.version,
        manifest_digest: base.manifest_digest,
        install_id: base.install_id,
        pin_id: base.pin_id,
        adapter_id: base.adapter_id,
        tool_key: base.tool_key,
        revision,
        source,
    }
}

fn resource_prepare_table_pre_start_noio_zero_spawn() {
    let mut rows = Vec::new();
    let mut serial = 0x200usize;
    for entry in ENTRY_MODES {
        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-prepare-install-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            Some(malformed_installs_page(&fixture)),
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "install_bad"),
            "behaviorally_proven",
            assert_noio_flow(&flow, &effect, "preflight", "install_shape"),
        ));

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-prepare-reservation-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let mut request = normal_resource_request(&fixture, ResourceKind::HostPrepare, None);
        request["reservation"] = json!("");
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            request,
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "reservation_bad"),
            "behaviorally_proven",
            assert_noio_flow(&flow, &effect, "preflight", "reservation_invalid"),
        ));

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-prepare-approval-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            Some(wrong_artifact_installs_page(&fixture)),
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "approval_failed"),
            "behaviorally_proven",
            assert_noio_flow(&flow, &effect, "adapter_absent", "adapter_not_approved"),
        ));

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-prepare-artifact-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        fs::write(&fixture.artifacts.artifact, b"# mutated after approval\n")
            .expect("w4 artifact mutation");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "artifact_failed"),
            "behaviorally_proven",
            assert_noio_flow(&flow, &effect, "preflight", "artifact_digest_mismatch"),
        ));

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-prepare-preflight-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        fs::remove_file(&fixture.artifacts.artifact).expect("w4 owned scratch artifact remove");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "preflight_failed"),
            "behaviorally_proven",
            assert_noio_flow(&flow, &effect, "preflight", "artifact_missing"),
        ));
    }
    rows.push(unbound_row(
        "RESOURCE",
        "unsupported_kind",
        "A W4b raw FakePg probe shows an unsupported database kind is rejected as OwnerStop InvariantViolation during claim reread before any journal or settle, whereas Python reaches the resource handler after dispatch_started and settles failure/unsupported_host_effect. This stage/outcome divergence is evidence only, not closure.",
    ));
    rows.push(unbound_row(
        "RESOURCE",
        "handler_absent",
        "W4b nearest-absence probes settle pre-start NoIo failure/not_in_m1_c2 or adapter_absent without dispatch_started, whereas Python handler absence reaches post-start unknown/resource_handler_absent. This stage/outcome divergence is evidence only, not closure.",
    ));
    rows.push(unbound_row(
        "RESOURCE",
        "handler_exception",
        "OD-H reclassifies the Python in-process host-callback exception architecture, but shared owner-waiver evidence machinery does not exist yet. Rust typed line-json/process failures are not the callback exception path; left unbound pending W0micro3 evidence requirements.",
    ));
    emit(
        RESOURCE_PREPARE,
        json!({
            "resource_rows":rows,
            "scope_note":"Pre-start NoIo rows are owner-spine behavior-equivalence evidence; unsupported kind and Python host-handler absence/exception remain honestly unbound.",
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false
        }),
    );
}

fn resource_outcome_table_wire_shapes_and_inspect_boundaries() {
    let mut rows = Vec::new();
    let mut branch_scenarios = Vec::new();
    let mut serial = 0x300usize;
    for entry in ENTRY_MODES {
        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-outcome-success-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "success"),
            "behaviorally_proven",
            assert_wire_flow(
                &flow,
                &effect,
                "success",
                &[("/outcome/body/result/prepared", json!(true))],
            ),
        ));

        serial += 1;
        let fixture = capture_scripted_fixture(&format!("w4-outcome-failure-{entry}"), "failure");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "failure"),
            "behaviorally_proven",
            assert_wire_flow(
                &flow,
                &effect,
                "failure",
                &[
                    ("/outcome/body/result/prepared", json!(false)),
                    ("/outcome/body/result/reason", json!("tool_denied")),
                ],
            ),
        ));

        serial += 1;
        let fixture = capture_scripted_fixture(&format!("w4-outcome-unknown-{entry}"), "unknown");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostPrepare,
            normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "unknown"),
            "behaviorally_proven",
            assert_wire_flow(
                &flow,
                &effect,
                "unknown",
                &[("/outcome/body/result/reason", json!("bad_frame"))],
            ),
        ));

        for (variant, target, target_reservation) in [
            (
                "inspect_bad_target",
                Value::Null,
                json!("reservation-c2-w4"),
            ),
            ("inspect_bad_reservation", json!("known"), Value::Null),
        ] {
            serial += 1;
            let fixture = capture_fixture(
                &format!("w4-{variant}-{entry}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let effect = effect_uuid(serial);
            let mut request = json!({"install_id":fixture.install_id});
            request["target"] = target;
            request["target_reservation"] = target_reservation;
            let flow = run_resource_flow(
                Some(&fixture),
                &effect,
                ResourceKind::InspectResource,
                request,
                None,
            );
            rows.push(row_status(
                &ledger_case("RESOURCE", entry, variant),
                "behaviorally_proven",
                assert_noio_flow(&flow, &effect, "preflight", "inspect_request_invalid"),
            ));
        }

        for (variant, target, expected) in [
            ("inspect_known", "known", json!("known")),
            ("inspect_absent", "absent", json!("absent")),
        ] {
            serial += 1;
            let fixture = capture_fixture(
                &format!("w4-{variant}-{entry}"),
                "python",
                EntryProtocol::V2Plugin,
            );
            let effect = effect_uuid(serial);
            let flow = run_resource_flow(
                Some(&fixture),
                &effect,
                ResourceKind::InspectResource,
                normal_resource_request(&fixture, ResourceKind::InspectResource, Some(target)),
                None,
            );
            rows.push(row_status(
                &ledger_case("RESOURCE", entry, variant),
                "behaviorally_proven",
                assert_wire_flow(
                    &flow,
                    &effect,
                    "success",
                    &[("/outcome/body/result/observed", expected)],
                ),
            ));
        }

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-inspect-other-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::InspectResource,
            normal_resource_request(&fixture, ResourceKind::InspectResource, Some("other")),
            None,
        );
        rows.push(row_status(
            &ledger_case("RESOURCE", entry, "inspect_other_observed"),
            "behaviorally_proven",
            assert_wire_flow(
                &flow,
                &effect,
                "unknown",
                &[
                    ("/outcome/body/result/observed", json!("unknown")),
                    ("/outcome/body/result/reason", json!("bad_frame")),
                ],
            ),
        ));

        // Branch-only release success/failure scenarios.  They are not extra
        // ledger cases; they make the host_prepare/host_release arms of the
        // resource outcome and failure-shape branches explicit.
        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-release-success-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostRelease,
            normal_resource_request(&fixture, ResourceKind::HostRelease, None),
            None,
        );
        branch_scenarios.push(json!({"scenario":"release_success","evidence":assert_wire_flow(&flow,&effect,"success",&[("/outcome/body/result/released",json!(true))])}));

        serial += 1;
        let fixture = capture_scripted_fixture(&format!("w4-release-failure-{entry}"), "failure");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::HostRelease,
            normal_resource_request(&fixture, ResourceKind::HostRelease, None),
            None,
        );
        branch_scenarios.push(json!({"scenario":"release_failure","evidence":assert_wire_flow(&flow,&effect,"failure",&[("/outcome/body/result/released",json!(false)),("/outcome/body/result/reason",json!("tool_denied"))])}));

        // Branch-only inspect adapter-approval and preflight failure scenarios.
        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-inspect-approval-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::InspectResource,
            normal_resource_request(&fixture, ResourceKind::InspectResource, Some("known")),
            Some(wrong_artifact_installs_page(&fixture)),
        );
        branch_scenarios.push(json!({"scenario":"inspect_adapter_not_approved","evidence":assert_noio_flow(&flow,&effect,"adapter_absent","adapter_not_approved")}));

        serial += 1;
        let fixture = capture_fixture(
            &format!("w4-inspect-preflight-{entry}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        fs::remove_file(&fixture.artifacts.artifact).expect("w4 owned inspect artifact remove");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::InspectResource,
            normal_resource_request(&fixture, ResourceKind::InspectResource, Some("known")),
            None,
        );
        branch_scenarios.push(json!({"scenario":"inspect_preflight_missing","evidence":assert_noio_flow(&flow,&effect,"preflight","artifact_missing")}));

        serial += 1;
        let fixture =
            capture_scripted_fixture(&format!("w4-inspect-wire-failure-{entry}"), "failure");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::InspectResource,
            normal_resource_request(&fixture, ResourceKind::InspectResource, Some("known")),
            None,
        );
        branch_scenarios.push(json!({"scenario":"inspect_wire_failure","evidence":assert_wire_flow(&flow,&effect,"failure",&[("/outcome/body/result/observed",json!("unknown")),("/outcome/body/result/reason",json!("denied by w4 fixture"))])}));

        serial += 1;
        let fixture =
            capture_scripted_fixture(&format!("w4-inspect-wire-unknown-{entry}"), "unknown");
        let effect = effect_uuid(serial);
        let flow = run_resource_flow(
            Some(&fixture),
            &effect,
            ResourceKind::InspectResource,
            normal_resource_request(&fixture, ResourceKind::InspectResource, Some("known")),
            None,
        );
        branch_scenarios.push(json!({"scenario":"inspect_wire_unknown","evidence":assert_wire_flow(&flow,&effect,"unknown",&[("/outcome/body/result/observed",json!("unknown")),("/outcome/body/result/reason",json!("bad_frame"))])}));
    }
    emit(
        RESOURCE_OUTCOME,
        json!({
            "resource_rows":rows,
            "inspect_branch_scenarios":branch_scenarios,
            "inspect_failure_if_branch_equivalence":{
                "branch_id":"ORIGINAL:v24/host/plugins.py:_inspect:350:If",
                "trigger":"scripted child inspect frame with class failure",
                "python_condition":"invocation.class_name == 'failure'",
                "rust_observable":"OutcomeClass::Failure with observed=unknown after the same child-frame stage",
                "positive_control":"inspect_wire_failure",
                "opposite_controls":["inspect_known success","inspect_wire_unknown unknown"],
                "equivalence_limit":"decision arm only; line 351 return payload remains divergent because Rust preserves the adapter message text rather than Python's fixed inspect_failed reason"
            },
            "scope_note":"Wire outcomes are real child-process line-json executions against FakePg owner flow. Inspect invalid-target/reservation rows use missing dynamically typed fields, the constructible subset of the Python validation branch. Inspect wire failure exposes a Rust/Python reason divergence (message text rather than inspect_failed): the line-350 failure-class decision is bound, while the line-351 fixed-reason return remains evidence-only divergence.",
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false
        }),
    );
}

fn residual_wire_ingress_divergence_probes() {
    let mut rows = Vec::new();
    let mut probe_details = Vec::new();

    let unsupported_effect = effect_uuid(0x401);
    let unsupported = run_resource_claim_probe(
        &unsupported_effect,
        "unsupported_resource",
        json!(LEASE_PLUS),
    );
    assert_eq!(unsupported.outcome, "owner_stop");
    assert_eq!(
        unsupported.stop_cause.as_deref(),
        Some(format!("{:?}", OwnerStopCause::InvariantViolation).as_str())
    );
    assert_eq!(
        unsupported.operations,
        vec![Operation::Claim, Operation::ReadEffect]
    );
    assert!(unsupported.journal_rows.is_empty());
    let unsupported_detail = json!({
        "classification":"DIVERGENT",
        "probe":"unsupported_db_kind_fake_pg_wire",
        "python_input_expr":"v24/host/plugins.py:resource_handler effect.get('kind') is neither inspect_resource nor host_prepare/host_release",
        "python_observable":"failure result {observed:unknown, reason:unsupported_host_effect}; Python owner has already written effect_prepared and dispatch_started, then settles that failure",
        "rust_observable":"OwnerStop InvariantViolation during initial claim reread kind validation before effect_prepared, dispatch_started, settle, or journal write",
        "rust_stage":"claim/reread owner invariant",
        "python_stage":"resource handler after dispatch_started",
        "observed":claim_probe_json(&unsupported),
        "binding_decision":"evidence only; stage and durable outcome do not match, so unsupported_kind remains unbound"
    });
    evidence_pair(
        &mut rows,
        "RESOURCE",
        "unsupported_kind",
        "evidence_only_divergent_unbound",
        unsupported_detail.clone(),
    );
    probe_details.push(json!({"probe":"unsupported_kind","detail":unsupported_detail}));

    let control_effect = effect_uuid(0x402);
    let control = run_resource_claim_probe(&control_effect, "host_prepare", json!(LEASE_PLUS));
    assert_eq!(control.outcome, "claimed");
    assert_eq!(
        control.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadEffect
        ]
    );
    probe_details.push(json!({
        "probe":"supported_kind_decode_control",
        "observed":claim_probe_json(&control),
        "scope":"decode/admission control only; complete supported owner flows are covered by the pre-existing W4 resource harnesses"
    }));

    let no_registry_effect = effect_uuid(0x410);
    let no_registry_request = json!({
        "install_id":"install-absent",
        "reservation":"v24:host_prepare:reservation-c2-w4b"
    });
    let no_registry_flow = run_resource_flow(
        None,
        &no_registry_effect,
        ResourceKind::HostPrepare,
        no_registry_request,
        None,
    );
    let no_registry_evidence = assert_noio_flow(
        &no_registry_flow,
        &no_registry_effect,
        "not_in_m1_c2",
        "registry_absent",
    );

    let fixture = capture_fixture("w4b-absent-install", "python", EntryProtocol::V2Plugin);
    let absent_install_effect = effect_uuid(0x411);
    let absent_install_flow = run_resource_flow(
        Some(&fixture),
        &absent_install_effect,
        ResourceKind::HostPrepare,
        normal_resource_request(&fixture, ResourceKind::HostPrepare, None),
        Some(empty_installs_page()),
    );
    let absent_install_evidence = assert_noio_flow(
        &absent_install_flow,
        &absent_install_effect,
        "adapter_absent",
        "install_not_found",
    );
    let handler_absent_detail = json!({
        "classification":"DIVERGENT",
        "python_input_expr":"v24/host/worker.py:_prepare_resource supplies pending.call=None exactly when the in-process HostWorker.resource_handler callback is None",
        "python_observable":"after effect_prepared and dispatch_started, _finish_resource produces class unknown, result {observed:unknown}, reason resource_handler_absent, then settles",
        "nearest_rust_probes":[
            {"probe":"registry_absent","observed":no_registry_evidence},
            {"probe":"install_or_backend_absent","observed":absent_install_evidence}
        ],
        "rust_observable_summary":"nearest Rust absence paths are pre-start NoIo failures (not_in_m1_c2 or adapter_absent) with no dispatch_started and with failure rather than unknown/resource_handler_absent",
        "binding_decision":"evidence only; neither nearest absence probe matches Python resource_handler_absent durable outcome or stage"
    });
    evidence_pair(
        &mut rows,
        "RESOURCE",
        "handler_absent",
        "evidence_only_divergent_unbound",
        handler_absent_detail.clone(),
    );
    probe_details
        .push(json!({"probe":"handler_absent_nearest_absence","detail":handler_absent_detail}));

    evidence_pair(
        &mut rows,
        "RESOURCE",
        "handler_exception",
        "evidence_only_od_h_future_waiver_unbound",
        json!({
            "classification":"OD-H_HOST_CALLBACK_RECLASSIFICATION_PENDING",
            "python_exact_expression":"v24/host/worker.py:_finish_resource raises outcome_result.error and, in non-fair mode, converts it to unknown/resource_executor_error",
            "rust_boundary":"Rust resource execution is a typed child-process frame/Result boundary with no arbitrary Python callable ingress",
            "future_waiver_evidence_requirements":["python_callsite_inventory H1-H3","rust_boundary_inventory H4","nearest typed-error context test or no_rust_analog proof H5","owner_ruling_scope row allowlist","same-run artifact hashes and dual-seed passing test ids"],
            "binding_decision":"left unbound; owner ruling OD-H authorizes only a future disposition and is not evidence"
        }),
    );

    for (label, lease_until, python_observable, branch_ids) in [
        (
            "nontext_null",
            Value::Null,
            "non-string/non-datetime input reaches db.py:211-212 and returns 0",
            vec![
                "ORIGINAL:v24/host/db.py:remaining_lease_ms:211:If",
                "ORIGINAL:v24/host/db.py:remaining_lease_ms:212:Return",
            ],
        ),
        (
            "nontext_bool",
            json!(true),
            "non-string/non-datetime input reaches db.py:211-212 and returns 0",
            vec![
                "ORIGINAL:v24/host/db.py:remaining_lease_ms:211:If",
                "ORIGINAL:v24/host/db.py:remaining_lease_ms:212:Return",
            ],
        ),
        (
            "naive_datetime_string",
            json!("2000-01-02T00:00:00"),
            "naive ISO datetime reaches db.py:213-214 and is interpreted as UTC rather than rejected",
            vec!["ORIGINAL:v24/host/db.py:remaining_lease_ms:213:If"],
        ),
    ] {
        let serial = match label {
            "nontext_null" => 0x420usize,
            "nontext_bool" => 0x421,
            _ => 0x422,
        };
        let effect = effect_uuid(serial);
        let probe = run_resource_claim_probe(&effect, "host_prepare", lease_until.clone());
        assert_eq!(probe.outcome, "owner_stop");
        assert_eq!(
            probe.stop_cause.as_deref(),
            Some(format!("{:?}", OwnerStopCause::InvariantViolation).as_str())
        );
        assert_eq!(
            probe.operations,
            vec![
                Operation::Claim,
                Operation::ReadEffect,
                Operation::ReadEffect
            ]
        );
        assert!(probe.journal_rows.is_empty());
        probe_details.push(json!({
            "probe":label,
            "branch_ids":branch_ids,
            "ingress":"fake_pg.read_effect raw JSON effect.lease_until",
            "input":lease_until,
            "python_observable":python_observable,
            "rust_observable":"OwnerStop InvariantViolation at second reread lease decode before effect_prepared/dispatch/settle",
            "observed":claim_probe_json(&probe),
            "classification":"DIVERGENT",
            "binding_decision":"evidence only; Python scalar-helper result/continuation is not the Rust owner-stop observable"
        }));
    }

    let timeout_ingress = json!({
        "classification":"NO_INGRESS",
        "python_producer":"DeepSeekAdapter timeout_s is constructor/configuration state; the worker reads adapter.timeout_s, not a DB/request timeout field",
        "python_bool_semantics":"DeepSeekAdapter.__init__ and lease_ms explicitly reject bool before the numeric isinstance check; Python isinstance(True,int) is true, but isinstance(True,bool) makes the guard reject it. db.lease_requirement_ms and worker.lease_ok arithmetic would treat True as 1 if invoked directly, but production model paths pass the validated adapter.timeout_s.",
        "python_nonnumber_semantics":"DeepSeekAdapter.__init__ and lease_ms reject non-(int,float) with ValueError('timeout_s'); direct arithmetic in lease_requirement_ms/lease_ok would raise TypeError for a string, but that direct dynamic call is not a production DB/wire ingress.",
        "rust_boundary":"AdapterConfig.timeout_s is typed f64 and ClaimSelection.adapter_timeout_s is typed Option<f64>; neither is serde-decoded from DB/wire/request data. owner.rs states selection input is not lease authority, and claim/admission use owner model configuration. Effect request JSON is never read as timeout_s.",
        "existing_runtime_negative_controls":"LEASE_MATH already proves representable invalid f64 values zero, NaN, infinity, and >239 are rejected; bool/nonnumber are not representable at the production Rust boundary",
        "binding_decision":"NO_INGRESS, not type-enforced closure; timeout_bool and timeout_nonnumber remain unbound"
    });
    evidence_pair(
        &mut rows,
        "LEASE",
        "timeout_bool",
        "evidence_only_no_ingress_unbound",
        timeout_ingress.clone(),
    );
    evidence_pair(
        &mut rows,
        "LEASE",
        "timeout_nonnumber",
        "evidence_only_no_ingress_unbound",
        timeout_ingress.clone(),
    );

    evidence_pair(
        &mut rows,
        "LEASE",
        "missing_sample",
        "evidence_only_od1_future_waiver_unbound",
        json!({
            "classification":"OD-1_TYPESTATE_RECLASSIFICATION_PENDING",
            "runtime_context":"successful resource/tool dispatch construction in the existing W4/W12 harnesses passes through LeaseSample capture and final admission; no public input can represent a dispatch missing that linear witness",
            "future_waiver_evidence_requirements":["public_surface_inventory with no public constructor/Clone/Deserialize/interior mutability","ingress_negative_control for wire/journal/DB replay and concurrent callers","inventory checker sensitivity fixture","Python oracle expectation hash","owner_ruling_scope row allowlist"],
            "binding_decision":"left unbound; compile/typestate alone is not evidence and shared waiver machinery is future W0micro3 work"
        }),
    );

    emit(
        RESIDUAL_INGRESS,
        json!({
            "residual_rows":rows,
            "probe_details":probe_details,
            "timeout_ingress":timeout_ingress,
            "toollease_missing_sample_note":"TOOLLEASE missing_sample is not represented in W4 case bindings; it has the same OD-1 future evidence requirements and receives no W4b closure",
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false,
            "no_acceptance_claim":true
        }),
    );
}

fn token() -> ClaimToken {
    ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("w4 claim token")
}

fn sample(
    delta_us: i64,
    rtt: Duration,
    age: Duration,
) -> (pg_agent_pump::clock::LeaseObservation, std::time::Instant) {
    gate::sample(
        OwnerEpoch::new(),
        "w4-lease-effect".to_owned(),
        token(),
        delta_us,
        0,
        rtt,
        age,
    )
    .expect("w4 lease sample")
}

fn lease_row(entry: &str, variant: &str, detail: Value) -> Value {
    row_status(
        &ledger_case("LEASE", entry, variant),
        "behaviorally_proven",
        detail,
    )
}

fn lease_math_table_signed_db_time_rtt_age_requirements() {
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        let (minus, now) = sample(-86_400_000_000, Duration::ZERO, Duration::ZERO);
        let remaining = minus
            .remaining_ms(&OwnerEpoch::new(), "wrong", &token(), now)
            .unwrap_err();
        assert_eq!(remaining, ClockError::DifferentEpoch);
        let epoch = OwnerEpoch::new();
        let effect = "w4-lease-effect";
        let tok = token();
        let (minus, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            tok.clone(),
            -86_400_000_000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("minus sample");
        let signed = minus
            .remaining_ms(&epoch, effect, &tok, now)
            .expect("signed minus remaining");
        assert_eq!(signed, -86_400_000);
        assert!(
            !minus
                .allows(&epoch, effect, &tok, now, Admission::LeaseOk, 0)
                .expect("minus admission")
        );
        rows.push(lease_row(
            entry,
            "wall_minus24h",
            json!({
                "lease_minus_server_ms":-86_400_000,
                "remaining_ms":signed,
                "signed_negative_preserved":true,
                "clamped":false
            }),
        ));

        let (plus, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            tok.clone(),
            86_400_000_000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("plus sample");
        let signed = plus
            .remaining_ms(&epoch, effect, &tok, now)
            .expect("plus remaining");
        assert_eq!(signed, 86_400_000);
        rows.push(lease_row(
            entry,
            "wall_plus24h",
            json!({
                "lease_minus_server_ms":86_400_000,
                "remaining_ms":signed,
                "positive_signed_preserved":true
            }),
        ));

        let (observed, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            tok.clone(),
            10_000_000,
            0,
            Duration::from_millis(3),
            Duration::ZERO,
        )
        .expect("rtt sample");
        assert_eq!(observed.full_rpc_micros(), 3_000);
        assert_eq!(observed.remaining_at_receive_micros(), 9_997_000);
        assert_eq!(
            observed
                .remaining_ms(&epoch, effect, &tok, now)
                .expect("rtt remaining"),
            9_997
        );
        rows.push(lease_row(
            entry,
            "rtt_consumed",
            json!({
                "full_rpc_micros":3_000,"remaining_at_receive_micros":9_997_000,"remaining_ms":9_997
            }),
        ));

        for (variant, age_ms, expected) in
            [("queue_wait", 2, 9_995i128), ("fsync_wait", 4, 9_993i128)]
        {
            let (observed, now) = gate::sample(
                epoch.clone(),
                effect.to_owned(),
                tok.clone(),
                10_000_000,
                0,
                Duration::from_millis(3),
                Duration::from_millis(age_ms),
            )
            .expect("aged sample");
            let remaining = observed
                .remaining_ms(&epoch, effect, &tok, now)
                .expect("aged remaining");
            assert_eq!(remaining, expected);
            rows.push(lease_row(entry, variant, json!({
                "synthetic_post_receive_age_ms":age_ms,
                "remaining_ms":remaining,
                "note":"clock evidence proves all post-receive waiting consumes the same lease lower bound; it does not attribute the wait to a live scheduler or fsync"
            })));
        }

        assert_eq!(
            PgMicros::from_binary(&i64::MAX.to_be_bytes()),
            Err(ClockError::InvalidTime)
        );
        assert_eq!(
            PgMicros::from_json_timestamp("not-a-postgresql-timestamp"),
            Err(ClockError::InvalidTime)
        );
        rows.push(lease_row(
            entry,
            "invalid_server_time",
            json!({
                "binary_out_of_range":"InvalidTime",
                "json_timestamp_invalid":"InvalidTime",
                "fail_closed":true
            }),
        ));

        assert_eq!(
            gate::reversed(OwnerEpoch::new(), token()),
            Err(ClockError::MonotonicOrder)
        );
        rows.push(lease_row(
            entry,
            "monotonic_regression",
            json!({"error":"MonotonicOrder"}),
        ));

        for (variant, seconds, lease_required, worker_required) in [
            ("fraction_1_0005", 1.0005, 6_001i64, 6_000i64),
            ("fraction_1_001", 1.001, 6_001i64, 6_000i64),
        ] {
            assert_eq!(
                lease_requirement_ms(seconds).expect("lease requirement"),
                lease_required
            );
            assert_eq!(
                worker_requirement_ms(seconds).expect("worker requirement"),
                worker_required
            );
            rows.push(lease_row(
                entry,
                variant,
                json!({
                    "timeout_s":seconds,
                    "lease_requirement_ms":lease_required,
                    "worker_requirement_ms":worker_required,
                    "lease_ceil_worker_trunc":true
                }),
            ));
        }

        assert_eq!(
            claim_lease_ms(true, Some(239.0)).expect("239 lease"),
            299_000
        );
        assert_eq!(
            lease_requirement_ms(239.999).expect("lease requirement upper vector"),
            244_999
        );
        assert_eq!(claim_lease_ms(true, None).expect("default lease"), 30_000);
        assert_eq!(
            claim_lease_ms(false, Some(120.0)).expect("nonmodel lease"),
            30_000
        );
        rows.push(lease_row(entry, "cap_boundary", json!({
            "timeout_239_ms":299_000,
            "lease_requirement_239_999_ms":244_999,
            "claim_cap_note":"300000 cap is unreachable inside the valid DeepSeek timeout domain; 239.0 is the exact upper boundary",
            "default_ms":30_000
        })));

        assert_eq!(
            claim_lease_ms(true, Some(0.0)),
            Err(ClockError::InvalidTimeout)
        );
        assert_eq!(lease_requirement_ms(0.0), Err(ClockError::InvalidTimeout));
        assert_eq!(worker_requirement_ms(0.0), Err(ClockError::InvalidTimeout));
        assert_eq!(tool_requirement_ms(0), Err(ClockError::InvalidTimeout));
        rows.push(lease_row(entry, "timeout_zero", json!({
            "claim":"InvalidTimeout","lease_requirement":"InvalidTimeout","worker_requirement":"InvalidTimeout","tool_requirement":"InvalidTimeout"
        })));

        assert_eq!(
            claim_lease_ms(true, Some(239.000001)),
            Err(ClockError::InvalidTimeout)
        );
        assert_eq!(
            claim_lease_ms(true, Some(f64::NAN)),
            Err(ClockError::InvalidTimeout)
        );
        assert_eq!(
            claim_lease_ms(true, Some(f64::INFINITY)),
            Err(ClockError::InvalidTimeout)
        );
        assert_eq!(
            tool_requirement_ms(300_001),
            Err(ClockError::InvalidTimeout)
        );
        rows.push(lease_row(
            entry,
            "timeout_out_of_range",
            json!({
                "claim_239_000001":"InvalidTimeout",
                "claim_nan":"InvalidTimeout",
                "claim_infinity":"InvalidTimeout",
                "tool_300001":"InvalidTimeout"
            }),
        ));
    }
    rows.push(unbound_row(
        "LEASE",
        "timeout_bool",
        "No production Rust raw JSON/wire ingress carries timeout_s as a dynamic bool: adapter config and selection are typed f64/Option<f64>, selection is not lease authority, and request JSON is not read as timeout. NO_INGRESS evidence only; compile/type enforcement is not closure.",
    ));
    rows.push(unbound_row(
        "LEASE",
        "timeout_nonnumber",
        "No production Rust raw JSON/wire ingress carries timeout_s as a dynamic non-number: adapter config and selection are typed f64/Option<f64>, selection is not lease authority, and request JSON is not read as timeout. NO_INGRESS evidence only; compile/type enforcement is not closure.",
    ));
    emit(
        LEASE_MATH,
        json!({
            "lease_rows":rows,
            "u5_signed_negative_semantics":"preserved, never clamped",
            "wall_clock_read":false,
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false
        }),
    );
}

fn lease_identity_table_token_epoch_and_unconstructible_sample() {
    let mut rows = Vec::new();
    for entry in ENTRY_MODES {
        let epoch = OwnerEpoch::new();
        let effect = "w4-identity-effect";
        let original = token();
        let (observation, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            original.clone(),
            10_000_000,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("identity sample");
        let changed = ClaimToken::new(2.into(), 1.into(), OWNER.to_owned()).expect("changed token");
        assert_eq!(
            observation.remaining_ms(&epoch, effect, &changed, now),
            Err(ClockError::DifferentToken)
        );
        assert_eq!(
            observation.allows(&epoch, effect, &changed, now, Admission::LeaseOk, 0),
            Err(ClockError::DifferentToken)
        );
        rows.push(lease_row(
            entry,
            "token_changed",
            json!({
                "error":"DifferentToken",
                "zero_spawn":true,
                "evidence_level":"public clock identity boundary"
            }),
        ));
        assert_eq!(
            observation.remaining_ms(&OwnerEpoch::new(), effect, &original, now),
            Err(ClockError::DifferentEpoch)
        );
        rows.push(lease_row(
            entry,
            "epoch_changed",
            json!({
                "error":"DifferentEpoch",
                "zero_spawn":true,
                "evidence_level":"public clock identity boundary"
            }),
        ));
    }
    rows.push(unbound_row(
        "LEASE",
        "missing_sample",
        "LeaseSample/ResourceInput are sealed owner typestate. W4b records runtime context only; OD-1 waiver/reclassification requires future public-surface inventory, ingress negative controls, checker sensitivity, and owner-scope machinery. Compile-only/typestate evidence is not closure.",
    ));
    emit(
        LEASE_IDENTITY,
        json!({
            "lease_rows":rows,
            "identity_boundary":"exact owner epoch/effect/token/generation checked before any remaining-time arithmetic",
            "shared_spine_entry_replay":true,
            "c3_scheduler_claimed":false
        }),
    );
}


fn c2_w23_resource_absence_same_effect_bounded_recovery_witness() {
    let fixture = capture_fixture("w23-resource-bounded", "python", EntryProtocol::V2Plugin);
    let effect = effect_uuid(0x523);
    let journal_scratch = TempDir::new("w23-resource-bounded");
    let journal_path = journal_scratch.path().join("host.journal");
    let request = normal_resource_request(&fixture, ResourceKind::HostPrepare, None);
    let script = resource_script(
        Some(&fixture),
        &effect,
        ResourceKind::HostPrepare,
        request,
        Some(empty_installs_page()),
    );
    let _ = fs::remove_file(&fixture.artifacts.marker);
    let capture = run(async {
        let fake = FakePg::start(script).expect("w23 resource bounded fake pg");
        let owner = connect_owner(&fake, &journal_path, Some(fixture.registry())).await;
        let selection = ClaimSelection {
            effect_id: effect.clone(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(ResourceKind::HostPrepare),
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w23 resource bounded claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w23 resource bounded claim conflict"),
        };
        let (owner, prepared) = owner
            .prepare_effect(claimed)
            .expect("w23 resource bounded prepare");
        assert!(prepared.is_no_io(), "absent install/backend must remain pre-start NoIo");
        let idle = owner
            .run_prepared(prepared)
            .await
            .expect("w23 resource bounded noio run");
        let before = fake.observation();
        let before_journal_rows = journal_rows(&journal_path).len();
        let before_claims = operation_count(&before, Operation::Claim);
        let before_settles = operation_count(&before, Operation::Settle);
        let before_read_other = operation_count(&before, Operation::ReadOther);
        let (idle, validation) = idle
            .recover_once(SCOPE)
            .await
            .expect("w23 resource bounded recovery");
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
    let rows = journal_rows(&journal_path);
    assert_eq!(before_claims, 1);
    assert_eq!(before_settles, 1);
    assert_eq!(operation_count(&after, Operation::Claim), before_claims);
    assert_eq!(operation_count(&after, Operation::Settle), before_settles);
    assert_eq!(operation_count(&after, Operation::ReadOther), before_read_other);
    assert_eq!(operation_count(&after, Operation::Recover), 1);
    assert_eq!(rows.len(), before_journal_rows);
    assert_eq!(recovery_commands, "1");
    assert_eq!(recovery_applied, "0");
    assert!(!fixture.artifacts.marker.exists(), "NoIo row must not spawn the resource child");
    assert_eq!(stats.settled.decimal(), "1");
    assert_eq!(
        events_for_effect(&rows, &effect),
        vec!["effect_prepared", "dispatch_finished", "settlement_committed"]
    );
    let finished = payload_for(&rows, &effect, "dispatch_finished");
    assert_eq!(finished.pointer("/outcome/class").and_then(Value::as_str), Some("failure"));
    emit(
        W23_RESOURCE_BOUNDED,
        json!({
            "effect_id":effect,
            "scenario":"install/backend absent pre-start NoIo followed by same-effect owner recovery scan",
            "pre_recovery":{"claim_count":before_claims,"settle_count":before_settles,"read_other_count":before_read_other,"journal_row_count":before_journal_rows},
            "post_recovery":{"claim_count":operation_count(&after,Operation::Claim),"settle_count":operation_count(&after,Operation::Settle),"read_other_count":operation_count(&after,Operation::ReadOther),"recover_count":operation_count(&after,Operation::Recover),"journal_row_count":rows.len(),"recovery_commands":recovery_commands,"recovery_applied":recovery_applied},
            "journal_events":events_for_effect(&rows,&effect),
            "child_spawned":fixture.artifacts.marker.exists(),
            "bounded_next_round":"same terminal effect is not reprocessed; one explicit owner recovery round emits only Recover and no duplicate claim/settle/child effect",
            "python_divergence":"exact Python handler absence is post-start unknown/resource_handler_absent; authorized Rust absence witness is pre-start fail-closed adapter_absent and that divergence is disclosed"
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w4",
        RESOURCE_PREPARE,
        "c2_spine::cases_w4::c2_w4_resource_prepare_table_pre_start_noio_zero_spawn",
        resource_prepare_table_pre_start_noio_zero_spawn,
    ),
    crate::evidence::Case::new(
        "w4",
        RESOURCE_OUTCOME,
        "c2_spine::cases_w4::c2_w4_resource_outcome_table_wire_shapes_and_inspect_boundaries",
        resource_outcome_table_wire_shapes_and_inspect_boundaries,
    ),
    crate::evidence::Case::new(
        "w4",
        LEASE_MATH,
        "c2_spine::cases_w4::c2_w4_lease_math_table_signed_db_time_rtt_age_requirements",
        lease_math_table_signed_db_time_rtt_age_requirements,
    ),
    crate::evidence::Case::new(
        "w4",
        RESIDUAL_INGRESS,
        "c2_spine::cases_w4::c2_w4b_residual_wire_ingress_divergence_probes",
        residual_wire_ingress_divergence_probes,
    ),
    crate::evidence::Case::new(
        "w4",
        W23_RESOURCE_BOUNDED,
        "c2_spine::cases_w4::c2_w23_resource_absence_same_effect_bounded_recovery_witness",
        c2_w23_resource_absence_same_effect_bounded_recovery_witness,
    ),
    crate::evidence::Case::new(
        "w4",
        LEASE_IDENTITY,
        "c2_spine::cases_w4::c2_w4_lease_identity_table_token_epoch_and_unconstructible_sample",
        lease_identity_table_token_epoch_and_unconstructible_sample,
    ),
];
