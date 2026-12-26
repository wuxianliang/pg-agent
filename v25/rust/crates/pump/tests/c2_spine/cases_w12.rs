#![allow(dead_code)]

//! W12 TOOLLEASE ±1 owner-flow representatives, collapse witnesses, and spine evidence.
//! Local only: this file deliberately does not widen shared harness or product seams.

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::support::run;
use crate::tool_fixture::{
    ApprovedFixture, EntryProtocol, OWNER, PARENT_EFFECT, RUN, SCOPE, TIMEOUT_MS, TempDir,
    canonical_json_bytes, capture_fixture, seed_parent_finish,
};

use std::collections::BTreeMap;
use std::fs;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::Duration;

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::{Admission, ClockError, OwnerEpoch, gate, tool_requirement_ms};
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, Pump, ResourceKind};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::types::{ClaimToken, RoundStats};
use serde_json::{Value, json};

const SERVER_TIME: &str = "2000-01-01T00:00:00+00:00";
const LEASE_MINUS1: &str = "2000-01-01T00:00:09.999+00:00";
const LEASE_EQUAL: &str = "2000-01-01T00:00:10+00:00";
const LEASE_PLUS1_LITERAL: &str = "2000-01-01T00:00:10.001+00:00";
const LEASE_PLUS_CATEGORY: &str = "2000-01-01T00:00:15+00:00";
const PLUS_MARGIN_MS: i64 = 5000;
const PLUS_MIN_SLACK_MS: i64 = PLUS_MARGIN_MS / 2;
const CLOCK_TEST: &str = "c2_w12_clock_bracket_required_minus1_equal_plus1";
const IDENTITY_TEST: &str = "c2_w12_clock_identity_stale_token_epoch_generation";
const WITNESS_TEST: &str = "c2_w12_witness_collapse_records_machine_determinants";
const STABILITY_TEST: &str = "c2_w12_zz_stability_matrix_20_repetitions_controlled_load";
const PREFLIGHT_TEST: &str = "c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn";
const MARGIN_TEST: &str = "c2_w12_preflight_elapsed_margin_calibration";
const PARTITION_TEST: &str = "c2_w12_partition_witness_required_plus_category";
const AUTHORITY_TEST: &str = "c2_w12_authority_citations_f1_f2_f3";
const EXISTING_SELECTION_EQUIV: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const EXISTING_LANGUAGE_EQUIV: &str =
    "c2_spine::cases_toollease::c2_toollease_matrix_per_language_declaration_digest_artifact_mode";

fn emit(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("w12 evidence object");
    object.insert("format".into(), json!("v25-m1-c2-w12-toollease-evidence"));
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    if let Some(dir) = std::env::var_os("PG_AGENT_C2_SEED_DIR") {
        let path = Path::new(&dir).join(format!("{test}.json"));
        crate::support::write_private_new(&path, &crate::support::json_bytes(&value))
            .expect("w12 private evidence artifact must be O_EXCL");
    }
    crate::evidence::emit_test_evidence(test, value);
}

fn effect_row(
    effect: &str,
    kind: &str,
    request: Value,
    lease_until: &str,
    run_id: Option<&str>,
    pin_id: Option<&str>,
) -> Value {
    json!({"v":1,"effect":{
        "effect_id":effect,"run_id":run_id,"scope_id":SCOPE,"kind":kind,"status":"claimed",
        "attempt_no":1,"fence":1,"claim_owner":OWNER,"lease_until":lease_until,
        "request":request,"pin_id":pin_id,"parent_effect_id":PARENT_EFFECT,"ordinal":0
    }})
}

fn tool_script(fixture: &ApprovedFixture, effect: &str, lease_until: &str, settle: &str) -> Script {
    let row = effect_row(
        effect,
        "tool_call",
        fixture.tool_request(),
        lease_until,
        Some(RUN),
        Some(&fixture.pin_id),
    )
    .to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.pins_page()),
        )
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(Operation::Settle, Script::settle_committed(effect, settle))
}

fn resource_script(
    fixture: &ApprovedFixture,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    lease_until: &str,
    settle: &str,
) -> Script {
    let row = effect_row(effect, kind.as_str(), request, lease_until, None, None).to_string();
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(
            Operation::ReadOther,
            ResponsePlan::json(fixture.installs_page()),
        )
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(Operation::Settle, Script::settle_committed(effect, settle))
}

async fn connect_owner(fake: &FakePg, journal: &Path, fixture: &ApprovedFixture) -> Pump<Idle> {
    let dsn = fake.dsn("c2w12");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("w12 fake pg connect");
    let journal = HostJournal::open(journal).expect("w12 journal open");
    let model: Option<ModelOwnerParts> = None;
    Pump::try_new(
        db,
        journal,
        model,
        Some(fixture.registry()),
        PythonPolicy::default(),
    )
    .expect("w12 pump connect")
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("w12 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("w12 journal json"))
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
        .unwrap_or_else(|| panic!("missing {event} for {effect}"))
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

struct FlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    no_io: bool,
}

fn run_tool_flow(
    fixture: &ApprovedFixture,
    effect: &str,
    lease_until: &str,
    settle: &str,
) -> FlowCapture {
    let scratch = TempDir::new("w12-tool-flow");
    let journal_path = scratch.path().join("host.journal");
    seed_parent_finish(&journal_path, OWNER);
    let script = tool_script(fixture, effect, lease_until, settle);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w12 fake pg start");
        let owner = connect_owner(&fake, &journal_path, fixture).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w12 tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w12 tool claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w12 tool prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("w12 tool run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    FlowCapture {
        rows: journal_rows(&journal_path),
        operations: operation_sequence(&observation),
        stats,
        no_io,
    }
}

fn run_resource_flow(
    fixture: &ApprovedFixture,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    lease_until: &str,
    settle: &str,
) -> FlowCapture {
    let scratch = TempDir::new("w12-resource-flow");
    let journal_path = scratch.path().join("host.journal");
    let script = resource_script(fixture, effect, kind, request, lease_until, settle);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("w12 fake pg start");
        let owner = connect_owner(&fake, &journal_path, fixture).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Resource,
            adapter_timeout_s: None,
            resource_kind: Some(kind),
        };
        let (owner, outcome) = owner
            .claim_and_reread(selection)
            .await
            .expect("w12 resource claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("w12 resource claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("w12 resource prepare");
        let no_io = prepared.is_no_io();
        let idle = owner
            .run_prepared(prepared)
            .await
            .expect("w12 resource run");
        let stats = idle.core().stats().clone();
        drop(idle);
        (fake.observation(), stats, no_io)
    });
    FlowCapture {
        rows: journal_rows(&journal_path),
        operations: operation_sequence(&observation),
        stats,
        no_io,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Mode {
    V1Invoke,
    V2Invoke,
    Prepare,
    Release,
    Inspect,
}
impl Mode {
    const ALL: [Self; 5] = [
        Self::V1Invoke,
        Self::V2Invoke,
        Self::Prepare,
        Self::Release,
        Self::Inspect,
    ];
    fn row(self) -> &'static str {
        match self {
            Self::V1Invoke => "v1_invoke",
            Self::V2Invoke => "v2_invoke",
            Self::Prepare => "prepare",
            Self::Release => "release",
            Self::Inspect => "inspect",
        }
    }
    fn protocol(self) -> EntryProtocol {
        match self {
            Self::V1Invoke => EntryProtocol::V1Adapter,
            _ => EntryProtocol::V2Plugin,
        }
    }
    fn resource_kind(self) -> Option<ResourceKind> {
        match self {
            Self::V1Invoke | Self::V2Invoke => None,
            Self::Prepare => Some(ResourceKind::HostPrepare),
            Self::Release => Some(ResourceKind::HostRelease),
            Self::Inspect => Some(ResourceKind::InspectResource),
        }
    }
    fn operation(self) -> &'static str {
        match self {
            Self::V1Invoke | Self::V2Invoke => "invoke",
            Self::Prepare => "prepare",
            Self::Release => "release",
            Self::Inspect => "inspect",
        }
    }
    fn invoke(self) -> bool {
        matches!(self, Self::V1Invoke | Self::V2Invoke)
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Class {
    Script,
    Executable,
}
impl Class {
    const ALL: [Self; 2] = [Self::Script, Self::Executable];
    fn row(self) -> &'static str {
        match self {
            Self::Script => "script",
            Self::Executable => "executable",
        }
    }
    fn language(self) -> &'static str {
        match self {
            Self::Script => "python",
            Self::Executable => "rust",
        }
    }
}
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Boundary {
    Minus1,
    Plus1,
}
impl Boundary {
    const ALL: [Self; 2] = [Self::Minus1, Self::Plus1];
    fn row(self) -> &'static str {
        match self {
            Self::Minus1 => "required-1",
            Self::Plus1 => "required+1",
        }
    }
    fn id(self) -> &'static str {
        match self {
            Self::Minus1 => "required_minus1",
            Self::Plus1 => "required_plus1",
        }
    }
    fn lease(self) -> &'static str {
        match self {
            Self::Minus1 => LEASE_MINUS1,
            Self::Plus1 => LEASE_PLUS_CATEGORY,
        }
    }
    fn construction_offset_ms(self) -> i64 {
        match self {
            Self::Minus1 => -1,
            Self::Plus1 => PLUS_MARGIN_MS,
        }
    }
    fn label_delta_ms(self) -> i64 {
        match self {
            Self::Minus1 => -1,
            Self::Plus1 => 1,
        }
    }
    fn settle(self) -> &'static str {
        match self {
            Self::Minus1 => "failed",
            Self::Plus1 => "succeeded",
        }
    }
}

fn matrix_test_name(mode: Mode, class: Class, boundary: Boundary) -> String {
    format!(
        "c2_w12_matrix_{}_{}_{}",
        mode.row(),
        class.row(),
        boundary.id()
    )
}
fn matrix_index(mode: Mode, class: Class, boundary: Boundary) -> usize {
    let m = Mode::ALL.iter().position(|x| *x == mode).unwrap();
    let c = Class::ALL.iter().position(|x| *x == class).unwrap();
    let b = Boundary::ALL.iter().position(|x| *x == boundary).unwrap();
    m * 4 + c * 2 + b
}
fn matrix_effect(mode: Mode, class: Class, boundary: Boundary) -> String {
    format!(
        "00000000-0000-0000-0000-00000000{:04x}",
        0x1000 + matrix_index(mode, class, boundary)
    )
}
fn resource_request(fixture: &ApprovedFixture, kind: ResourceKind, target: Option<&str>) -> Value {
    match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => {
            json!({"install_id":fixture.install_id,"reservation":"reservation-c2-w12"})
        }
        ResourceKind::InspectResource => {
            json!({"install_id":fixture.install_id,"target":target.expect("inspect target"),"target_reservation":"reservation-c2-w12"})
        }
    }
}
fn assert_once(capture: &FlowCapture) {
    assert_eq!(capture.stats.claimed.decimal(), "1");
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
}
fn assert_minus(mode: Mode, capture: &FlowCapture, fixture: &ApprovedFixture, effect: &str) {
    assert!(
        !capture.no_io,
        "post-start spawn gate is not pre-start NoIo"
    );
    assert!(
        !fixture.artifacts.marker.exists(),
        "required-1 must not spawn"
    );
    assert_once(capture);
    let expected_ops = if mode.invoke() {
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle,
        ]
    } else {
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle,
        ]
    };
    assert_eq!(capture.operations, expected_ops);
    assert_eq!(
        events_for_effect(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.get("reason").and_then(Value::as_str),
        Some("lease_insufficient")
    );
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    let path = if mode.invoke() {
        "/outcome/body/result/output/code"
    } else {
        "/outcome/body/result/reason"
    };
    assert_eq!(
        finished.pointer(path).and_then(Value::as_str),
        Some("lease_insufficient")
    );
}
fn assert_plus(
    mode: Mode,
    class: Class,
    capture: &FlowCapture,
    fixture: &ApprovedFixture,
    effect: &str,
) {
    assert!(!capture.no_io);
    assert!(
        fixture.artifacts.marker.exists(),
        "required+1 must spawn exactly once"
    );
    assert_once(capture);
    assert_eq!(
        events_for_effect(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("success")
    );
    let marker = fs::read_to_string(&fixture.artifacts.marker).expect("spawn marker");
    assert!(marker.starts_with("spawned\n"));
    if mode.invoke() {
        let base = if fixture.protocol == EntryProtocol::V2Plugin {
            "/outcome/body/result/value"
        } else {
            "/outcome/body/result"
        };
        assert_eq!(
            finished
                .pointer(&format!("{base}/status"))
                .and_then(Value::as_str),
            Some("ok")
        );
        assert_eq!(
            finished
                .pointer(&format!("{base}/output/echo"))
                .and_then(Value::as_str),
            Some(class.row())
        );
        assert!(
            marker.contains("\"operation\":\"invoke\""),
            "invoke marker: {marker}"
        );
        assert!(
            marker.contains(if mode == Mode::V1Invoke {
                "\"v\":1"
            } else {
                "\"v\":2"
            }),
            "protocol marker: {marker}"
        );
    } else {
        let (key, expected) = match mode {
            Mode::Prepare => ("prepared", json!(true)),
            Mode::Release => ("released", json!(true)),
            Mode::Inspect => ("observed", json!("known")),
            _ => unreachable!(),
        };
        assert_eq!(
            finished
                .pointer("/outcome/body/result")
                .and_then(Value::as_object)
                .and_then(|x| x.get(key)),
            Some(&expected)
        );
        assert!(
            marker.contains(&format!("\"operation\":\"{}\"", mode.operation())),
            "resource marker: {marker}"
        );
    }
}

fn execute_matrix_with_fixture(
    fixture: &ApprovedFixture,
    mode: Mode,
    class: Class,
    boundary: Boundary,
) -> Value {
    if fixture.artifacts.marker.exists() {
        fs::remove_file(&fixture.artifacts.marker).expect("reset spawn marker");
    }
    let effect = matrix_effect(mode, class, boundary);
    let started = std::time::Instant::now();
    let capture = if mode.invoke() {
        run_tool_flow(fixture, &effect, boundary.lease(), boundary.settle())
    } else {
        let kind = mode.resource_kind().expect("resource mode");
        let target = (mode == Mode::Inspect).then_some("known");
        run_resource_flow(
            fixture,
            &effect,
            kind,
            resource_request(fixture, kind, target),
            boundary.lease(),
            boundary.settle(),
        )
    };
    let flow_wall_ms_exact_upper = ((started.elapsed().as_nanos() + 999_999) / 1_000_000) as i64;
    let flow_wall_ms_upper_bound = ((flow_wall_ms_exact_upper + 499) / 500) * 500;
    match boundary {
        Boundary::Minus1 => assert_minus(mode, &capture, fixture, &effect),
        Boundary::Plus1 => assert_plus(mode, class, &capture, fixture, &effect),
    }
    let slack_lower_bound =
        (boundary == Boundary::Plus1).then(|| PLUS_MARGIN_MS - flow_wall_ms_upper_bound);
    if let Some(slack) = slack_lower_bound {
        assert!(
            slack >= PLUS_MIN_SLACK_MS,
            "conservative required+1 slack lower bound {slack}ms is below {}ms",
            PLUS_MIN_SLACK_MS
        );
    }
    json!({
        "mode":mode.row(),"artifact_class":class.row(),"language_executed":class.language(),"boundary":boundary.row(),
        "label_semantics":"comparison_category_at_gate",
        "boundary_label_delta_ms":boundary.label_delta_ms(),
        "construction":{"lease_offset_at_claim_ms":boundary.construction_offset_ms(),"lease_until":boundary.lease(),"database_server_time":SERVER_TIME,"required_ms":tool_requirement_ms(TIMEOUT_MS).expect("requirement"),"timeout_ms":TIMEOUT_MS},
        "spawn_count":if fixture.artifacts.marker.exists(){1}else{0},
        "journal_event_sequence":events_for_effect(&capture.rows,&effect),
        "db_operation_sequence":capture.operations.iter().map(|op| format!("{op:?}")).collect::<Vec<_>>(),
        "stats":{"claimed":capture.stats.claimed.decimal(),"executed":capture.stats.executed.decimal(),"settled":capture.stats.settled.decimal()},
        "flow_wall_ms_upper_bound":flow_wall_ms_upper_bound,"measurement_bucket_ms":500,
        "spawn_gate_slack_ms_conservative_lower_bound":slack_lower_bound,
        "clock_honesty":"±1 labels are strict comparison categories at the fresh-now gate. Below rows use literal R-1ms at claim. Above rows use R+5000ms at claim with a partition witness; numeric R±1/R equality is clock-level evidence only.",
        "not_claimed":if boundary==Boundary::Plus1{"remaining == R+1 at any owner-flow gate"}else{"capture/admit/spawn admission for a below-requirement lease"}
    })
}
fn execute_matrix_case(test: &str, mode: Mode, class: Class, boundary: Boundary) {
    let fixture = capture_fixture(
        &format!("w12-{}-{}-{}", mode.row(), class.row(), boundary.id()),
        class.language(),
        mode.protocol(),
    );
    let evidence = execute_matrix_with_fixture(&fixture, mode, class, boundary);
    emit(test, json!({"matrix_case":evidence}));
}

macro_rules! matrix_case {
    ($name:ident,$mode:expr,$class:expr,$boundary:expr) => {
        fn $name() {
            execute_matrix_case(stringify!($name), $mode, $class, $boundary);
        }
    };
}
matrix_case!(
    c2_w12_matrix_v1_invoke_script_required_minus1,
    Mode::V1Invoke,
    Class::Script,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_v1_invoke_script_required_plus1,
    Mode::V1Invoke,
    Class::Script,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_v1_invoke_executable_required_minus1,
    Mode::V1Invoke,
    Class::Executable,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_v1_invoke_executable_required_plus1,
    Mode::V1Invoke,
    Class::Executable,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_v2_invoke_script_required_minus1,
    Mode::V2Invoke,
    Class::Script,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_v2_invoke_script_required_plus1,
    Mode::V2Invoke,
    Class::Script,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_v2_invoke_executable_required_minus1,
    Mode::V2Invoke,
    Class::Executable,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_v2_invoke_executable_required_plus1,
    Mode::V2Invoke,
    Class::Executable,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_prepare_script_required_minus1,
    Mode::Prepare,
    Class::Script,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_prepare_script_required_plus1,
    Mode::Prepare,
    Class::Script,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_prepare_executable_required_minus1,
    Mode::Prepare,
    Class::Executable,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_prepare_executable_required_plus1,
    Mode::Prepare,
    Class::Executable,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_release_script_required_minus1,
    Mode::Release,
    Class::Script,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_release_script_required_plus1,
    Mode::Release,
    Class::Script,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_release_executable_required_minus1,
    Mode::Release,
    Class::Executable,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_release_executable_required_plus1,
    Mode::Release,
    Class::Executable,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_inspect_script_required_minus1,
    Mode::Inspect,
    Class::Script,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_inspect_script_required_plus1,
    Mode::Inspect,
    Class::Script,
    Boundary::Plus1
);
matrix_case!(
    c2_w12_matrix_inspect_executable_required_minus1,
    Mode::Inspect,
    Class::Executable,
    Boundary::Minus1
);
matrix_case!(
    c2_w12_matrix_inspect_executable_required_plus1,
    Mode::Inspect,
    Class::Executable,
    Boundary::Plus1
);

fn c2_w12_clock_bracket_required_minus1_equal_plus1() {
    let required = tool_requirement_ms(TIMEOUT_MS).expect("requirement");
    assert_eq!(required, 10_000);
    let epoch = OwnerEpoch::new();
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("token");
    let effect = "w12-clock-effect";
    let mut rows = Vec::new();
    for (name, lease_micros, expected) in [
        ("required_minus1", 9_999_000i64, false),
        ("required_equal", 10_000_000i64, true),
        ("required_plus1", 10_001_000i64, true),
    ] {
        let (sample, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            token.clone(),
            lease_micros,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("clock sample");
        let admitted = sample
            .allows(&epoch, effect, &token, now, Admission::ToolSpawn, required)
            .expect("clock admission");
        assert_eq!(admitted, expected);
        rows.push(json!({"boundary":name,"lease_micros":lease_micros,"server_micros":0,"rtt":"zero gate construction","age":"zero gate construction","remaining_ms":sample.remaining_ms(&epoch,effect,&token,now).expect("remaining"),"required_ms":required,"admitted":admitted}));
    }
    let (crossing, cross_now) = gate::sample(
        epoch.clone(),
        effect.to_owned(),
        token.clone(),
        10_001_000,
        0,
        Duration::ZERO,
        Duration::from_millis(2),
    )
    .expect("crossing sample");
    assert!(
        !crossing
            .allows(
                &epoch,
                effect,
                &token,
                cross_now,
                Admission::ToolSpawn,
                required
            )
            .expect("crossing admission")
    );
    rows.push(json!({"boundary":"preflight_elapsed_crosses_boundary_clock_projection","lease_micros":10_001_000,"age_ms":2,"remaining_ms":crossing.remaining_ms(&epoch,effect,&token,cross_now).expect("crossing remaining"),"required_ms":required,"admitted":false,"evidence_level":"clock arithmetic only; not bound as owner-flow preflight proof"}));
    emit(
        CLOCK_TEST,
        json!({"clock_bracket":{"rows":rows,"operator":"ToolSpawn admits remaining_ms >= required_ms; equality therefore admits in the current D-TOOLLEASE semantics","honest_level":"clock-level equality/bracket evidence, not owner-flow equality"}}),
    );
}

fn c2_w12_clock_identity_stale_token_epoch_generation() {
    let epoch = OwnerEpoch::new();
    let effect = "w12-identity-effect";
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("token");
    let (sample, now) = gate::sample(
        epoch.clone(),
        effect.to_owned(),
        token.clone(),
        10_001_000,
        0,
        Duration::ZERO,
        Duration::ZERO,
    )
    .expect("sample");
    let stale_token = ClaimToken::new(2.into(), 1.into(), OWNER.to_owned()).expect("stale token");
    assert_eq!(
        sample.allows(
            &epoch,
            effect,
            &stale_token,
            now,
            Admission::ToolSpawn,
            10_000
        ),
        Err(ClockError::DifferentToken)
    );
    assert_eq!(
        sample.allows(
            &OwnerEpoch::new(),
            effect,
            &token,
            now,
            Admission::ToolSpawn,
            10_000
        ),
        Err(ClockError::DifferentEpoch)
    );
    gate::invalidate(&sample);
    assert_eq!(
        sample.allows(&epoch, effect, &token, now, Admission::ToolSpawn, 10_000),
        Err(ClockError::StaleReader)
    );
    emit(
        IDENTITY_TEST,
        json!({"identity":{"stale_token":"DifferentToken","stale_epoch":"DifferentEpoch","stale_generation":"StaleReader","zero_spawn":true,"evidence_level":"public clock identity boundary; no process spawn path is entered"}}),
    );
}

fn class_languages(class: Class) -> &'static [&'static str] {
    match class {
        Class::Script => &["python", "javascript", "typescript"],
        Class::Executable => &["go", "rust", "swift"],
    }
}
fn witness_records() -> Vec<Value> {
    let mut records = Vec::new();
    let required = tool_requirement_ms(TIMEOUT_MS).expect("requirement");
    for mode in Mode::ALL {
        for class in Class::ALL {
            for boundary in Boundary::ALL {
                let mut members = Vec::new();
                for selection in ["single", "fair"] {
                    for language in class_languages(class) {
                        members.push(format!(
                            "C2.TOOLLEASE.MATRIX.{selection}.{}.{language}.{}",
                            mode.row(),
                            boundary.row()
                        ));
                    }
                }
                let representative = format!(
                    "C2.TOOLLEASE.MATRIX.single.{}.{}.{}",
                    mode.row(),
                    class.language(),
                    boundary.row()
                );
                records.push(json!({
            "group_id":format!("w12.{}.{}.{}",mode.row(),class.row(),boundary.id()),
            "representative_key":representative,
            "member_keys":members,
            "determinant":{
                "selection_inputs":["single","fair"],"selection_execution":"owner-level ClaimSelection has no single/fair marker; collapse evidence is owner-boundary equivalence, not C3 scheduling",
                "mode":mode.row(),"operation":mode.operation(),"effect_kind":if mode.invoke(){"tool_call"}else{mode.resource_kind().expect("resource").as_str()},
                "protocol":if mode.protocol()==EntryProtocol::V1Adapter{"v1"}else{"v2"},"artifact_class":class.row(),"member_languages":class_languages(class),
                "representative_language":class.language(),"timeout_ms":TIMEOUT_MS,"required_ms":required,
                "boundary":boundary.row(),"label_semantics":"comparison_category_at_gate","boundary_label_delta_ms":boundary.label_delta_ms(),"construction_offset_at_claim_ms":boundary.construction_offset_ms(),"lease_until":boundary.lease(),"database_server_time":SERVER_TIME,
                "clock_path":"lease-server full-RPC-conservative remainder minus monotonic elapsed; spawn-immediate Admission::ToolSpawn"
            },
            "equal":true,
            "machine_evidence":{"representative_test":matrix_test_name(mode,class,boundary),"selection_equivalence_test":EXISTING_SELECTION_EQUIV,"language_equivalence_test":EXISTING_LANGUAGE_EQUIV,"stability_test":STABILITY_TEST}
        }));
            }
        }
    }
    records
}
fn c2_w12_witness_collapse_records_machine_determinants() {
    let records = witness_records();
    assert_eq!(records.len(), 20);
    assert_eq!(
        records
            .iter()
            .map(|r| r["member_keys"].as_array().unwrap().len())
            .sum::<usize>(),
        120
    );
    let canonical = canonical_json_bytes(&Value::Array(records.clone()));
    emit(
        WITNESS_TEST,
        json!({"collapse_witnesses":records,"witness_count":20,"covered_member_count":120,"canonical_sha256":crate::support::sha256_hex(&canonical)}),
    );
}

fn execute_preflight_crossing_with_fixture(fixture: &ApprovedFixture) -> Value {
    if fixture.artifacts.marker.exists() {
        fs::remove_file(&fixture.artifacts.marker).expect("reset preflight marker");
    }
    let effect = "00000000-0000-0000-0000-000000000f12";
    let capture = run_tool_flow(fixture, effect, LEASE_PLUS1_LITERAL, "failed");
    assert_minus(Mode::V1Invoke, &capture, fixture, effect);
    json!({
        "spine_variant":"preflight_elapsed_crosses_boundary",
        "input_boundary":"required+1 nominal database-server lease",
        "lease_until":LEASE_PLUS1_LITERAL,"database_server_time":SERVER_TIME,"required_ms":tool_requirement_ms(TIMEOUT_MS).expect("requirement"),
        "owner_flow_result":"lease_insufficient before spawn","spawn_count":0,
        "journal_event_sequence":events_for_effect(&capture.rows,effect),
        "honesty":"exact public owner-flow evidence that real monotonic elapsed time crosses the +1ms boundary; this does not prove a successful required+1 admission"
    })
}
fn c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn() {
    let fixture = capture_fixture("w12-preflight-crossing", "python", EntryProtocol::V1Adapter);
    let row = execute_preflight_crossing_with_fixture(&fixture);
    emit(
        PREFLIGHT_TEST,
        json!({"preflight_elapsed_crosses_boundary":row}),
    );
}

fn c2_w12_preflight_elapsed_margin_calibration() {
    let fixture = capture_fixture("w12-margin-probe", "python", EntryProtocol::V1Adapter);
    let margins = [
        (1, "2000-01-01T00:00:10.001+00:00"),
        (2, "2000-01-01T00:00:10.002+00:00"),
        (3, "2000-01-01T00:00:10.003+00:00"),
        (5, "2000-01-01T00:00:10.005+00:00"),
    ];
    let mut rows = Vec::new();
    for (margin, lease) in margins {
        if fixture.artifacts.marker.exists() {
            fs::remove_file(&fixture.artifacts.marker).expect("reset margin marker");
        }
        let effect = "00000000-0000-0000-0000-000000000eee";
        let capture = run_tool_flow(&fixture, effect, lease, "succeeded");
        let spawned = fixture.artifacts.marker.exists();
        let finished = payload_for(&capture.rows, effect, "dispatch_finished");
        rows.push(json!({"nominal_margin_ms":margin,"lease_until":lease,"spawned":spawned,"finish_reason":finished.get("reason").cloned().unwrap_or(Value::Null),"result_reason":finished.pointer("/outcome/body/result/output/code").cloned().unwrap_or(Value::Null)}));
    }
    assert!(
        rows.iter().all(|row| row["spawned"] == json!(false)),
        "required+1 through +5ms must currently cross below requirement before spawn"
    );
    emit(
        MARGIN_TEST,
        json!({"constructibility_margin_probe":{"required_ms":tool_requirement_ms(TIMEOUT_MS).expect("requirement"),"rows":rows,"interpretation":"preflight_elapsed_crosses_boundary calibration only: nominal +1 through +5ms cross below requirement before spawn; this is distinct from categorical .required+1 owner-flow evidence and is never used as a blocker or substitute for it"}}),
    );
}

fn c2_w12_authority_citations_f1_f2_f3() {
    let root = crate::support::repo_root();
    let plugins = fs::read_to_string(root.join("v24/host/plugins.py")).expect("plugins source");
    let worker = fs::read_to_string(root.join("v24/host/worker.py")).expect("worker source");
    let db = fs::read_to_string(root.join("v24/host/db.py")).expect("db source");
    assert!(plugins.contains("remaining = self.db.remaining_lease_ms(lease_until)"));
    assert!(plugins.contains("remaining < tool.timeout_ms + 5000"));
    assert!(db.contains("def remaining_lease_ms(lease_until) -> int:"));
    assert!(db.contains("datetime.now(timezone.utc)"));
    assert!(worker.contains("self.journal.append(\n                \"effect_prepared\""));
    assert!(worker.contains("self.journal.append(\n            \"dispatch_started\""));
    let ledger_raw = fs::read(root.join("v25/tests/fixtures/c2_spine/obligation_ledger.json"))
        .expect("ledger read");
    let ledger: Value = serde_json::from_slice(&ledger_raw).expect("ledger json");
    let mut row_shapes = Vec::new();
    for id in [
        "C2.TOOLLEASE.MATRIX.single.v1_invoke.python.required-1",
        "C2.TOOLLEASE.MATRIX.single.v1_invoke.python.required+1",
        "C2.TOOLLEASE.single_entry_shared_spine.required_minus1",
        "C2.TOOLLEASE.single_entry_shared_spine.required_plus1",
    ] {
        let row = ledger["entries"]
            .as_array()
            .expect("entries")
            .iter()
            .find(|row| row["id"] == id)
            .expect("ledger row");
        let keys = row
            .as_object()
            .expect("row object")
            .keys()
            .cloned()
            .collect::<Vec<_>>();
        assert!(!keys.iter().any(|key| key == "predicate"
            || key == "remaining"
            || key == "remaining_ms"
            || key == "expected_remaining_at_gate"));
        row_shapes.push(json!({"id":id,"keys":keys,"literal_remaining_at_gate_present":false,"source_ref":row["source_ref"]}));
    }
    let delta_raw =
        fs::read(root.join("v25/vectors/v5/deltas/D-TOOLLEASE.json")).expect("D-TOOLLEASE read");
    let delta: Value = serde_json::from_slice(&delta_raw).expect("D-TOOLLEASE json");
    let cases = delta
        .pointer("/trace/v2/cases")
        .and_then(Value::as_array)
        .expect("delta cases");
    assert_eq!(cases[0]["remaining"], json!(9999));
    assert_eq!(cases[0]["spawn_count"], json!(0));
    assert_eq!(cases[1]["remaining"], json!(10000));
    assert_eq!(cases[1]["spawn_count"], json!(1));
    assert_eq!(cases[2]["remaining"], json!(10001));
    assert_eq!(cases[2]["spawn_count"], json!(1));
    emit(
        AUTHORITY_TEST,
        json!({"authority_citations":{
            "F1_python_operator_and_fresh_now":{"file":"v24/host/plugins.py","lines":"164-179","operator":"refuse when type(remaining) is not int or remaining < tool.timeout_ms + 5000; equality admits","fresh_now":"plugins.py line 170 calls HostDB.remaining_lease_ms immediately before line_json.run at line 178; db.py lines 204-215 implement that helper using datetime.now(timezone.utc) at line 215","fresh_now_implementation":{"file":"v24/host/db.py","lines":"204-215","expression":"int((lease_until - datetime.now(timezone.utc)).total_seconds() * 1000)"}},
            "F2_frozen_ledgership":{"file":"v25/tests/fixtures/c2_spine/obligation_ledger.json","rows":row_shapes,"conclusion":"frozen ledger rows carry IDs/source references/status only; they do not state literal remaining-at-gate predicates. D-TOOLLEASE supplies numeric comparison-site vectors but does not amend matrix rows into literal owner-flow timing rows."},
            "F2_delta_numeric_vectors":{"file":"v25/vectors/v5/deltas/D-TOOLLEASE.json","cases":cases,"role":"clock/comparison-site numeric ±1/equality evidence, not owner-flow exact timing"},
            "F3_python_durable_work_before_spawn":{"file":"v24/host/worker.py","lines":"1235-1244","fact":"effect_prepared and dispatch_started journal appends occur before the tool handler reaches plugins.py lease/spawn gate"},
            "owner_ruling":"OQ-2A permits clock equality combined with strict owner-flow above/below evidence; it does not authorize fake owner-flow exact timing"
        }}),
    );
}

fn c2_w12_partition_witness_required_plus_category() {
    let required = tool_requirement_ms(TIMEOUT_MS).expect("requirement");
    let epoch = OwnerEpoch::new();
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("token");
    let effect = "w12-partition-effect";
    let mut samples = Vec::new();
    for offset in [1i64, PLUS_MARGIN_MS] {
        let lease_micros = (required + offset) * 1000;
        let (sample, now) = gate::sample(
            epoch.clone(),
            effect.to_owned(),
            token.clone(),
            lease_micros,
            0,
            Duration::ZERO,
            Duration::ZERO,
        )
        .expect("partition sample");
        assert!(
            sample
                .allows(&epoch, effect, &token, now, Admission::ToolSpawn, required)
                .expect("partition admission")
        );
        samples.push(json!({"offset_ms":offset,"remaining_ms":sample.remaining_ms(&epoch,effect,&token,now).expect("remaining"),"required_ms":required,"toolspawn_partition":"strictly_above_admits"}));
    }
    emit(
        PARTITION_TEST,
        json!({"partition_witness":{
            "label_semantics":"comparison_category_at_gate",
            "comparisons":[
                {"site":"capture/admit before first await","citation":"v25/rust/crates/pump/src/worker.rs:51-64 (tool) and 73-86 (resource)","comparison":"ToolSpawnAdmission::admit uses Admission::ToolSpawn with required_ms","r_plus_1_partition":"strictly_above_admits","r_plus_m_partition":"strictly_above_admits"},
                {"site":"spawn-immediate preflight verification","citation":"v25/rust/crates/pump/src/preflight.rs:752-760","comparison":"verify_now re-runs the same Admission::ToolSpawn required_ms check at fresh Instant::now","r_plus_1_partition":"strictly_above_admits","r_plus_m_partition":"strictly_above_admits"},
                {"site":"owner capture identity read","citation":"v25/rust/crates/pump/src/dispatch/pending.rs:121-130","comparison":"remaining_ms is recorded as identity evidence but does not branch or cap long leases","r_plus_1_partition":"same_no_branch","r_plus_m_partition":"same_no_branch"}
            ],
            "absent_extra_partitions":"no renewal threshold, long-lease cap, or max-lease branch exists on this owner tool/resource path in the inspected dispatch/pending/worker/preflight/clock surface",
            "clock_samples":samples,
            "M_ms":PLUS_MARGIN_MS,
            "not_claimed":"remaining == R+1 at any owner-flow gate; the owner-flow row proves only the strict-above category"
        }}),
    );
}

struct CpuLoad {
    stop: Arc<AtomicBool>,
    join: Option<thread::JoinHandle<()>>,
}
impl CpuLoad {
    fn start() -> Self {
        let stop = Arc::new(AtomicBool::new(false));
        let flag = Arc::clone(&stop);
        let join = thread::spawn(move || {
            let mut x = 0u64;
            while !flag.load(Ordering::Relaxed) {
                for i in 0..1024u64 {
                    x = x.wrapping_mul(1664525).wrapping_add(i);
                }
                thread::yield_now();
            }
            std::hint::black_box(x);
        });
        Self {
            stop,
            join: Some(join),
        }
    }
}
impl Drop for CpuLoad {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if let Some(join) = self.join.take() {
            let _ = join.join();
        }
    }
}

fn c2_w12_zz_stability_matrix_20_repetitions_controlled_load() {
    let mut fixtures = BTreeMap::new();
    for mode in Mode::ALL {
        for class in Class::ALL {
            fixtures.insert(
                (mode, class),
                capture_fixture(
                    &format!("w12-stability-{}-{}", mode.row(), class.row()),
                    class.language(),
                    mode.protocol(),
                ),
            );
        }
    }
    let preflight_fixture = capture_fixture(
        "w12-stability-preflight",
        "python",
        EntryProtocol::V1Adapter,
    );
    let mut rows = Vec::new();
    let mut failures = Vec::new();
    let mut max_plus_flow_upper = 0i64;
    let mut min_plus_slack_lower = i64::MAX;
    for repetition in 0..20usize {
        let load = (repetition % 2 == 1).then(CpuLoad::start);
        for mode in Mode::ALL {
            for class in Class::ALL {
                for boundary in Boundary::ALL {
                    let fixture = fixtures.get(&(mode, class)).expect("fixture");
                    let outcome = catch_unwind(AssertUnwindSafe(|| {
                        execute_matrix_with_fixture(fixture, mode, class, boundary)
                    }));
                    let group = format!("{}.{}.{}", mode.row(), class.row(), boundary.id());
                    match outcome {
                        Ok(evidence) => {
                            if boundary == Boundary::Plus1 {
                                max_plus_flow_upper = max_plus_flow_upper.max(
                                    evidence["flow_wall_ms_upper_bound"]
                                        .as_i64()
                                        .expect("plus flow upper"),
                                );
                                min_plus_slack_lower = min_plus_slack_lower.min(
                                    evidence["spawn_gate_slack_ms_conservative_lower_bound"]
                                        .as_i64()
                                        .expect("plus slack lower"),
                                );
                            }
                            rows.push(json!({"repetition":repetition,"load":load.is_some(),"group":group,"result":"pass","spawn_count":evidence["spawn_count"],"flow_wall_ms_upper_bound":evidence["flow_wall_ms_upper_bound"],"spawn_gate_slack_ms_conservative_lower_bound":evidence["spawn_gate_slack_ms_conservative_lower_bound"]}))
                        }
                        Err(_) => {
                            let key = format!("{repetition}.{group}");
                            failures.push(key.clone());
                            rows.push(json!({"repetition":repetition,"load":load.is_some(),"group":group,"result":"fail","failure_key":key}));
                        }
                    }
                }
            }
        }
        let outcome = catch_unwind(AssertUnwindSafe(|| {
            execute_preflight_crossing_with_fixture(&preflight_fixture)
        }));
        match outcome { Ok(_)=>rows.push(json!({"repetition":repetition,"load":load.is_some(),"group":"spine.preflight_elapsed_crosses_boundary","result":"pass","spawn_count":0})),
            Err(_)=>{let key=format!("{repetition}.spine.preflight_elapsed_crosses_boundary"); failures.push(key.clone()); rows.push(json!({"repetition":repetition,"load":load.is_some(),"group":"spine.preflight_elapsed_crosses_boundary","result":"fail","failure_key":key})); }
        }
        drop(load);
    }
    let pass = rows.iter().filter(|row| row["result"] == "pass").count();
    let fail = rows.len() - pass;
    assert!(
        max_plus_flow_upper * 10 <= PLUS_MARGIN_MS,
        "plus margin must be at least 10x max conservative flow upper bound: max {max_plus_flow_upper}ms M {PLUS_MARGIN_MS}ms"
    );
    assert!(
        min_plus_slack_lower >= PLUS_MIN_SLACK_MS,
        "minimum conservative slack lower bound {min_plus_slack_lower}ms below {}ms",
        PLUS_MIN_SLACK_MS
    );
    emit(
        STABILITY_TEST,
        json!({"stability":{"repetitions":20,"groups_per_repetition":21,"total_runs":rows.len(),"pass":pass,"fail":fail,"outcome_flips":fail,"zero_outcome_flips":fail==0,"max_plus_flow_wall_ms_upper_bound":max_plus_flow_upper,"min_plus_spawn_gate_slack_ms_conservative_lower_bound":min_plus_slack_lower,"M_ms":PLUS_MARGIN_MS,"M_at_least_10x_max_observed_upper":max_plus_flow_upper*10<=PLUS_MARGIN_MS,"slack_floor_ms":PLUS_MIN_SLACK_MS,"slack_measurement_honesty":"lower bound uses total owner-flow wall time as an upper bound on capture-to-spawn elapsed because preflight discards exact ToolAdmissionFacts; it is conservative and not represented as exact gate slack","scope":"all categorical required±1 matrix representatives plus preflight_elapsed_crosses_boundary; strict-above rows use R+5000ms construction with conservative slack floor","load_simulation":"one CPU-bound sibling thread on odd repetitions; this is controlled CPU load, not a claim of production normal load","rows":rows,"failures":failures}}),
    );
    assert!(
        failures.is_empty(),
        "W12 stability outcome flips: {failures:?}"
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "w12",
        CLOCK_TEST,
        "c2_spine::cases_w12::c2_w12_clock_bracket_required_minus1_equal_plus1",
        c2_w12_clock_bracket_required_minus1_equal_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        IDENTITY_TEST,
        "c2_spine::cases_w12::c2_w12_clock_identity_stale_token_epoch_generation",
        c2_w12_clock_identity_stale_token_epoch_generation,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v1_invoke_script_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_v1_invoke_script_required_minus1",
        c2_w12_matrix_v1_invoke_script_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v1_invoke_executable_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_v1_invoke_executable_required_minus1",
        c2_w12_matrix_v1_invoke_executable_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v2_invoke_script_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_v2_invoke_script_required_minus1",
        c2_w12_matrix_v2_invoke_script_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v2_invoke_executable_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_v2_invoke_executable_required_minus1",
        c2_w12_matrix_v2_invoke_executable_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_prepare_script_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_prepare_script_required_minus1",
        c2_w12_matrix_prepare_script_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_prepare_executable_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_prepare_executable_required_minus1",
        c2_w12_matrix_prepare_executable_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_release_script_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_release_script_required_minus1",
        c2_w12_matrix_release_script_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_release_executable_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_release_executable_required_minus1",
        c2_w12_matrix_release_executable_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_inspect_script_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_inspect_script_required_minus1",
        c2_w12_matrix_inspect_script_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_inspect_executable_required_minus1",
        "c2_spine::cases_w12::c2_w12_matrix_inspect_executable_required_minus1",
        c2_w12_matrix_inspect_executable_required_minus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v1_invoke_script_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_v1_invoke_script_required_plus1",
        c2_w12_matrix_v1_invoke_script_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v1_invoke_executable_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_v1_invoke_executable_required_plus1",
        c2_w12_matrix_v1_invoke_executable_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v2_invoke_script_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_v2_invoke_script_required_plus1",
        c2_w12_matrix_v2_invoke_script_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_v2_invoke_executable_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_v2_invoke_executable_required_plus1",
        c2_w12_matrix_v2_invoke_executable_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_prepare_script_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_prepare_script_required_plus1",
        c2_w12_matrix_prepare_script_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_prepare_executable_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_prepare_executable_required_plus1",
        c2_w12_matrix_prepare_executable_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_release_script_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_release_script_required_plus1",
        c2_w12_matrix_release_script_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_release_executable_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_release_executable_required_plus1",
        c2_w12_matrix_release_executable_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_inspect_script_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_inspect_script_required_plus1",
        c2_w12_matrix_inspect_script_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        "c2_w12_matrix_inspect_executable_required_plus1",
        "c2_spine::cases_w12::c2_w12_matrix_inspect_executable_required_plus1",
        c2_w12_matrix_inspect_executable_required_plus1,
    ),
    crate::evidence::Case::new(
        "w12",
        AUTHORITY_TEST,
        "c2_spine::cases_w12::c2_w12_authority_citations_f1_f2_f3",
        c2_w12_authority_citations_f1_f2_f3,
    ),
    crate::evidence::Case::new(
        "w12",
        PARTITION_TEST,
        "c2_spine::cases_w12::c2_w12_partition_witness_required_plus_category",
        c2_w12_partition_witness_required_plus_category,
    ),
    crate::evidence::Case::new(
        "w12",
        PREFLIGHT_TEST,
        "c2_spine::cases_w12::c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn",
        c2_w12_spine_preflight_elapsed_crosses_boundary_zero_spawn,
    ),
    crate::evidence::Case::new(
        "w12",
        MARGIN_TEST,
        "c2_spine::cases_w12::c2_w12_preflight_elapsed_margin_calibration",
        c2_w12_preflight_elapsed_margin_calibration,
    ),
    crate::evidence::Case::new(
        "w12",
        WITNESS_TEST,
        "c2_spine::cases_w12::c2_w12_witness_collapse_records_machine_determinants",
        c2_w12_witness_collapse_records_machine_determinants,
    ),
    crate::evidence::Case::new(
        "w12",
        STABILITY_TEST,
        "c2_spine::cases_w12::c2_w12_zz_stability_matrix_20_repetitions_controlled_load",
        c2_w12_zz_stability_matrix_20_repetitions_controlled_load,
    ),
];
