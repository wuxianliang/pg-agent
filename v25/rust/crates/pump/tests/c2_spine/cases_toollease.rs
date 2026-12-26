#![allow(dead_code)]

//! C2 owner-spine tool/resource behavioral representatives.
//!
//! These tests intentionally cover behavior classes rather than performing 180
//! literal spawns. Their stable names are the many-to-one binding targets used
//! by the matrix coverage test at the end of this file.

use crate::fake_pg;
use crate::support::run;

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::Path;
use std::time::Duration;

use pg_agent_pump::canonical::PythonPolicy;
use pg_agent_pump::clock::{Admission, OwnerEpoch, gate};
use pg_agent_pump::db::HostDb;
use pg_agent_pump::dispatch::owner::ModelOwnerParts;
use pg_agent_pump::dispatch::{ClaimOutcome, ClaimSelection, EffectKind, Idle, Pump, ResourceKind};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{Registry, sha256_hex};
use pg_agent_pump::types::{ClaimToken, RoundStats};
use serde_json::{Value, json};

use crate::fake_pg::{FakePg, Operation, ResponsePlan, Script, WireEvent};
use crate::tool_fixture::{
    ApprovedFixture, EntryProtocol, OWNER, PARENT_EFFECT, PROVIDER_TOOL_CALL, RUN, SCOPE,
    TIMEOUT_MS, TempDir, artifact_mode, canonical_json_bytes, capture_fixture,
    capture_fixture_with_mode, declaration_digest, empty_installs_page, seed_parent_finish,
};

const LEASE_PLUS: &str = "2000-01-01T00:00:30+00:00";
const LEASE_MINUS: &str = "2000-01-01T00:00:05+00:00";
const TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE: &str = "not_constructible_exact_equality_multi_admission";
const TEST_ID_SELECTION_EQUIVALENCE: &str =
    "c2_toollease_matrix_selection_equivalence_single_fair_owner_stub";
const TEST_ID_LANGUAGE_EQUIVALENCE: &str =
    "c2_toollease_matrix_per_language_declaration_digest_artifact_mode";
const TEST_ID_V1_RESOURCE_NEGATIVE: &str =
    "c2_toollease_matrix_v1_resource_operations_final_gate_operation_zero_spawn";
const TEST_ID_RESOURCE_SHAPES: &str =
    "c2_resource_prepare_release_inspect_v2_success_shapes_and_other_rejection";

fn emit_evidence(test: &str, mut value: Value) {
    let object = value.as_object_mut().expect("toollease evidence object");
    object.insert(
        "format".into(),
        json!("v25-m1-c2-toollease-matrix-evidence"),
    );
    object.insert("v".into(), json!(1));
    object.insert("test".into(), json!(test));
    object.entry("result").or_insert_with(|| json!("pass"));
    object.entry("open").or_insert_with(|| json!([]));
    object.entry("not_covered").or_insert_with(|| json!([]));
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
    json!({
        "v":1,
        "effect":{
            "effect_id":effect,
            "run_id":run_id,
            "scope_id":SCOPE,
            "kind":kind,
            "status":"claimed",
            "attempt_no":1,
            "fence":1,
            "claim_owner":OWNER,
            "lease_until":lease_until,
            "request":request,
            "pin_id":pin_id,
            "parent_effect_id":PARENT_EFFECT,
            "ordinal":0
        }
    })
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
    fixture: Option<&ApprovedFixture>,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    lease_until: &str,
    settle: &str,
) -> Script {
    let row = effect_row(effect, kind.as_str(), request, lease_until, None, None).to_string();
    let installs = fixture.map_or_else(empty_installs_page, ApprovedFixture::installs_page);
    Script::new()
        .with_server_micros(0)
        .on(Operation::Claim, Script::claim_success(OWNER, 1, 1))
        .on(Operation::ReadEffect, ResponsePlan::json(row.clone()))
        .on(Operation::ReadOther, ResponsePlan::json(installs))
        .on(Operation::ReadEffect, ResponsePlan::json(row))
        .on(Operation::Settle, Script::settle_committed(effect, settle))
}

async fn connect_owner(fake: &FakePg, journal: &Path, registry: Option<Registry>) -> Pump<Idle> {
    let dsn = fake.dsn("c2toollease");
    let db = HostDb::connect(&dsn, &dsn, fake.dir(), OwnerEpoch::new())
        .await
        .expect("c2 fake pg connect");
    let journal = HostJournal::open(journal).expect("c2 journal open");
    let model: Option<ModelOwnerParts> = None;
    Pump::try_new(db, journal, model, registry, PythonPolicy::default()).expect("c2 pump connect")
}

fn journal_rows(path: &Path) -> Vec<Value> {
    fs::read_to_string(path)
        .expect("c2 journal read")
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| serde_json::from_str(line).expect("journal raw json"))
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

struct FlowCapture {
    rows: Vec<Value>,
    operations: Vec<Operation>,
    stats: RoundStats,
    no_io: bool,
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

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum MatrixMode {
    V1Invoke,
    V2Invoke,
    Prepare,
    Release,
    Inspect,
}

impl MatrixMode {
    const ALL: [Self; 5] = [
        Self::V1Invoke,
        Self::V2Invoke,
        Self::Prepare,
        Self::Release,
        Self::Inspect,
    ];

    fn row_name(self) -> &'static str {
        match self {
            Self::V1Invoke => "v1_invoke",
            Self::V2Invoke => "v2_invoke",
            Self::Prepare => "prepare",
            Self::Release => "release",
            Self::Inspect => "inspect",
        }
    }

    fn artifact_protocol(self) -> EntryProtocol {
        match self {
            Self::V1Invoke => EntryProtocol::V1Adapter,
            Self::V2Invoke | Self::Prepare | Self::Release | Self::Inspect => {
                EntryProtocol::V2Plugin
            }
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

    fn operation_name(self) -> &'static str {
        match self {
            Self::V1Invoke | Self::V2Invoke => "invoke",
            Self::Prepare => "prepare",
            Self::Release => "release",
            Self::Inspect => "inspect",
        }
    }

    fn is_invoke(self) -> bool {
        matches!(self, Self::V1Invoke | Self::V2Invoke)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum MatrixClass {
    Script,
    Executable,
}

impl MatrixClass {
    const ALL: [Self; 2] = [Self::Script, Self::Executable];

    fn as_str(self) -> &'static str {
        match self {
            Self::Script => "script",
            Self::Executable => "executable",
        }
    }

    fn representative_language(self) -> &'static str {
        match self {
            Self::Script => "python",
            Self::Executable => "rust",
        }
    }

    fn from_language(language: &str) -> Self {
        match artifact_mode(language) {
            "script" => Self::Script,
            "executable" => Self::Executable,
            other => panic!("unknown artifact class {other}"),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum MatrixBoundary {
    RequiredMinus1,
    RequiredPlus1,
}

impl MatrixBoundary {
    const ALL: [Self; 2] = [Self::RequiredMinus1, Self::RequiredPlus1];

    fn row_name(self) -> &'static str {
        match self {
            Self::RequiredMinus1 => "required-1",
            Self::RequiredPlus1 => "required+1",
        }
    }

    fn id_name(self) -> &'static str {
        match self {
            Self::RequiredMinus1 => "required_minus1",
            Self::RequiredPlus1 => "required_plus1",
        }
    }

    fn lease(self) -> &'static str {
        match self {
            Self::RequiredMinus1 => LEASE_MINUS,
            Self::RequiredPlus1 => LEASE_PLUS,
        }
    }

    fn margin_name(self) -> &'static str {
        match self {
            Self::RequiredMinus1 => "margin_below_required",
            Self::RequiredPlus1 => "margin_above_required",
        }
    }

    fn outcome_suffix(self) -> &'static str {
        match self {
            Self::RequiredMinus1 => "capture_stage_no_io_zero_spawn",
            Self::RequiredPlus1 => "reaches_spawn",
        }
    }
}

fn matrix_test_id(mode: MatrixMode, class: MatrixClass, boundary: MatrixBoundary) -> String {
    format!(
        "c2_toollease_matrix_{}_{}_{}_{}",
        mode.row_name(),
        class.as_str(),
        boundary.id_name(),
        boundary.outcome_suffix()
    )
}

fn matrix_case_index(mode: MatrixMode, class: MatrixClass, boundary: MatrixBoundary) -> usize {
    let mode = MatrixMode::ALL
        .iter()
        .position(|item| *item == mode)
        .expect("mode");
    let class = MatrixClass::ALL
        .iter()
        .position(|item| *item == class)
        .expect("class");
    let boundary = MatrixBoundary::ALL
        .iter()
        .position(|item| *item == boundary)
        .expect("boundary");
    mode * 4 + class * 2 + boundary
}

fn matrix_effect_id(mode: MatrixMode, class: MatrixClass, boundary: MatrixBoundary) -> String {
    format!(
        "00000000-0000-0000-0000-00000000{:04x}",
        matrix_case_index(mode, class, boundary)
    )
}

fn expected_tool_operations() -> Vec<Operation> {
    vec![
        Operation::Claim,
        Operation::ReadEffect,
        Operation::ReadOther,
        Operation::ReadOther,
        Operation::ReadEffect,
        Operation::Settle,
    ]
}

fn expected_resource_operations() -> Vec<Operation> {
    vec![
        Operation::Claim,
        Operation::ReadEffect,
        Operation::ReadOther,
        Operation::ReadEffect,
        Operation::Settle,
    ]
}

fn assert_claim_execute_settle_once(capture: &FlowCapture) {
    assert_eq!(capture.stats.claimed.decimal(), "1");
    assert_eq!(capture.stats.executed.decimal(), "1");
    assert_eq!(capture.stats.settled.decimal(), "1");
}

fn flow_comparable(capture: &FlowCapture, fixture: &ApprovedFixture, effect: &str) -> Value {
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    json!({
        "format":"v25-c2-toollease-flow-comparable",
        "v":1,
        "db_operation_sequence":capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
        "journal_event_sequence":events_for_effect(&capture.rows, effect),
        "external_io_attempt_count":if fixture.artifacts.marker.exists() { 1 } else { 0 },
        "no_io":capture.no_io,
        "outcome_class":finished.pointer("/outcome/class").and_then(Value::as_str),
        "stats":{
            "claimed":capture.stats.claimed.decimal(),
            "executed":capture.stats.executed.decimal(),
            "settled":capture.stats.settled.decimal()
        }
    })
}

fn assert_spawn_gate_ordinary_finish_zero_spawn(
    mode: MatrixMode,
    capture: &FlowCapture,
    fixture: &ApprovedFixture,
    effect: &str,
) {
    assert!(
        !capture.no_io,
        "insufficient spawn lease must enter dispatch; there is no pre-start refusal case"
    );
    assert!(
        !fixture.artifacts.marker.exists(),
        "spawn-immediate lease rejection must not spawn the artifact"
    );
    assert_claim_execute_settle_once(capture);
    let expected_operations = if mode.is_invoke() {
        expected_tool_operations()
    } else {
        expected_resource_operations()
    };
    assert_eq!(capture.operations, expected_operations);
    assert_eq!(
        events_for_effect(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let prepared = payload_for(&capture.rows, effect, "effect_prepared");
    assert!(
        prepared.get("local_failure").is_none(),
        "spawn-immediate lease rejection must not rewrite prepared as a local failure"
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert!(
        finished.get("no_io").is_none(),
        "post-started lease rejection must use ordinary finished without no_io"
    );
    assert_eq!(
        finished.get("reason").and_then(Value::as_str),
        Some("lease_insufficient")
    );
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    let reason_path = if mode.is_invoke() {
        "/outcome/body/result/output/code"
    } else {
        "/outcome/body/result/reason"
    };
    assert_eq!(
        finished.pointer(reason_path).and_then(Value::as_str),
        Some("lease_insufficient")
    );
}

fn assert_required_plus_success(
    mode: MatrixMode,
    class: MatrixClass,
    capture: &FlowCapture,
    fixture: &ApprovedFixture,
    effect: &str,
) {
    assert!(!capture.no_io, "sufficient lease must enter dispatch");
    assert!(
        fixture.artifacts.marker.exists(),
        "sufficient lease must reach the external process"
    );
    if mode.is_invoke() {
        let echo = class.as_str();
        assert_tool_success(capture, fixture, effect, echo);
        let marker = fs::read_to_string(&fixture.artifacts.marker).expect("spawn marker");
        let expected_version = if mode == MatrixMode::V1Invoke {
            "\"v\":1"
        } else {
            "\"v\":2"
        };
        assert!(
            marker.contains(expected_version),
            "{} must contain {expected_version}: {marker}",
            matrix_test_id(mode, class, MatrixBoundary::RequiredPlus1)
        );
    } else {
        assert_claim_execute_settle_once(capture);
        let (result_key, expected) = match mode {
            MatrixMode::Prepare => ("prepared", json!(true)),
            MatrixMode::Release => ("released", json!(true)),
            MatrixMode::Inspect => ("observed", json!("known")),
            MatrixMode::V1Invoke | MatrixMode::V2Invoke => unreachable!(),
        };
        assert_resource_success(
            capture,
            fixture,
            effect,
            mode.operation_name(),
            result_key,
            expected,
        );
        let marker = fs::read_to_string(&fixture.artifacts.marker).expect("resource spawn marker");
        assert!(
            marker.contains("\"v\":2"),
            "resource matrix representatives must use line-json v2: {marker}"
        );
    }
}

fn run_matrix_case(
    test_id: &str,
    mode: MatrixMode,
    class: MatrixClass,
    boundary: MatrixBoundary,
) -> Value {
    assert_eq!(test_id, matrix_test_id(mode, class, boundary));
    let language = class.representative_language();
    let protocol = mode.artifact_protocol();
    let fixture = capture_fixture(
        &format!(
            "matrix-{}-{}-{}",
            mode.row_name(),
            class.as_str(),
            boundary.id_name()
        ),
        language,
        protocol,
    );
    let effect = matrix_effect_id(mode, class, boundary);
    let capture = if mode.is_invoke() {
        run_tool_flow(&fixture, &effect, boundary.lease())
    } else {
        let kind = mode.resource_kind().expect("resource mode");
        let target = (mode == MatrixMode::Inspect).then_some("known");
        run_resource_flow(
            Some(&fixture),
            &effect,
            kind,
            resource_request(&fixture, kind, target),
            boundary.lease(),
        )
    };
    match boundary {
        MatrixBoundary::RequiredMinus1 => {
            assert_spawn_gate_ordinary_finish_zero_spawn(mode, &capture, &fixture, &effect)
        }
        MatrixBoundary::RequiredPlus1 => {
            assert_required_plus_success(mode, class, &capture, &fixture, &effect)
        }
    }
    let evidence = json!({
        "matrix_case":{
            "mode":mode.row_name(),
            "artifact_class":class.as_str(),
            "language_executed":language,
            "boundary":boundary.row_name(),
            "boundary_execution":boundary.margin_name(),
            "lease_until":boundary.lease(),
            "database_server_time":"2000-01-01T00:00:00+00:00",
            "required_ms":TIMEOUT_MS + 5000,
            "clock_exact_test":TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE,
            "protocol":if protocol == EntryProtocol::V1Adapter { "v1" } else { "v2" }
        },
        "comparable":flow_comparable(&capture, &fixture, &effect)
    });
    emit_evidence(test_id, evidence.clone());
    evidence
}

macro_rules! matrix_case_test {
    ($name:ident, $mode:expr, $class:expr, $boundary:expr) => {
        fn $name() {
            let _ = run_matrix_case(stringify!($name), $mode, $class, $boundary);
        }
    };
}

matrix_case_test!(
    c2_toollease_matrix_v1_invoke_script_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::V1Invoke,
    MatrixClass::Script,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_v1_invoke_script_required_plus1_reaches_spawn,
    MatrixMode::V1Invoke,
    MatrixClass::Script,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_v1_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::V1Invoke,
    MatrixClass::Executable,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_v1_invoke_executable_required_plus1_reaches_spawn,
    MatrixMode::V1Invoke,
    MatrixClass::Executable,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_v2_invoke_script_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::V2Invoke,
    MatrixClass::Script,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_v2_invoke_script_required_plus1_reaches_spawn,
    MatrixMode::V2Invoke,
    MatrixClass::Script,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_v2_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::V2Invoke,
    MatrixClass::Executable,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_v2_invoke_executable_required_plus1_reaches_spawn,
    MatrixMode::V2Invoke,
    MatrixClass::Executable,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_prepare_script_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Prepare,
    MatrixClass::Script,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_prepare_script_required_plus1_reaches_spawn,
    MatrixMode::Prepare,
    MatrixClass::Script,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_prepare_executable_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Prepare,
    MatrixClass::Executable,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_prepare_executable_required_plus1_reaches_spawn,
    MatrixMode::Prepare,
    MatrixClass::Executable,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_release_script_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Release,
    MatrixClass::Script,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_release_script_required_plus1_reaches_spawn,
    MatrixMode::Release,
    MatrixClass::Script,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_release_executable_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Release,
    MatrixClass::Executable,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_release_executable_required_plus1_reaches_spawn,
    MatrixMode::Release,
    MatrixClass::Executable,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_inspect_script_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Inspect,
    MatrixClass::Script,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_inspect_script_required_plus1_reaches_spawn,
    MatrixMode::Inspect,
    MatrixClass::Script,
    MatrixBoundary::RequiredPlus1
);
matrix_case_test!(
    c2_toollease_matrix_inspect_executable_required_minus1_capture_stage_no_io_zero_spawn,
    MatrixMode::Inspect,
    MatrixClass::Executable,
    MatrixBoundary::RequiredMinus1
);
matrix_case_test!(
    c2_toollease_matrix_inspect_executable_required_plus1_reaches_spawn,
    MatrixMode::Inspect,
    MatrixClass::Executable,
    MatrixBoundary::RequiredPlus1
);
fn c2_toollease_matrix_selection_equivalence_single_fair_owner_stub() {
    let effect = "00000000-0000-0000-0000-0000000000e1";
    let run_selection = |selection: &str| {
        let fixture = capture_fixture(
            &format!("selection-{selection}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let capture = run_tool_flow(&fixture, effect, LEASE_PLUS);
        assert_required_plus_success(
            MatrixMode::V2Invoke,
            MatrixClass::Script,
            &capture,
            &fixture,
            effect,
        );
        flow_comparable(&capture, &fixture, effect)
    };
    let single = run_selection("single");
    let fair = run_selection("fair");
    assert_eq!(single, fair);
    assert_eq!(canonical_json_bytes(&single), canonical_json_bytes(&fair));

    emit_evidence(
        TEST_ID_SELECTION_EQUIVALENCE,
        json!({
            "selection_equivalence":{
                "status":"behaviorally_proven_at_owner_selection_boundary",
                "single":single,
                "fair":fair,
                "selection_stub":"same explicit owner-level ClaimSelection replayed under fixture labels single and fair",
                "claim_selection_fields":["effect_id","kind","adapter_timeout_s","resource_kind"],
                "claim_selection_selection_marker_present":false,
                "fair_scheduler_algorithm_executed":false,
                "scheduler_algorithm_ownership":"C3"
            },
            "open":[
                {
                    "id":"C2-TOOLLEASE-FAIR-SELECTION-ALGORITHM-NOT-REPRESENTABLE",
                    "reason":"ClaimSelection has no single/fair marker and the C2 owner API consumes an already-selected effect; true fair cursor/round-robin/streak selection is C3-owned. This test is the lawful owner-level selection stub equivalence evidence, not a fair scheduler implementation."
                }
            ]
        }),
    );
}

fn run_tool_flow(fixture: &ApprovedFixture, effect: &str, lease_until: &str) -> FlowCapture {
    let scratch = TempDir::new("tool-flow");
    let journal_path = scratch.path().join("host.journal");
    seed_parent_finish(&journal_path, OWNER);
    let settle = if lease_until == LEASE_MINUS {
        "failed"
    } else {
        "succeeded"
    };
    let script = tool_script(fixture, effect, lease_until, settle);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("c2 fake pg start");
        let owner = connect_owner(&fake, &journal_path, Some(fixture.registry())).await;
        let selection = ClaimSelection {
            effect_id: effect.to_owned(),
            kind: EffectKind::Tool,
            adapter_timeout_s: None,
            resource_kind: None,
        };
        let (owner, outcome) = owner.claim_and_reread(selection).await.expect("tool claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("tool claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("tool prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("tool run");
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
    fixture: Option<&ApprovedFixture>,
    effect: &str,
    kind: ResourceKind,
    request: Value,
    lease_until: &str,
) -> FlowCapture {
    let scratch = TempDir::new("resource-flow");
    let journal_path = scratch.path().join("host.journal");
    let settle = if lease_until == LEASE_MINUS {
        "failed"
    } else {
        match kind {
            ResourceKind::InspectResource => {
                if request.get("target").and_then(Value::as_str) == Some("other") {
                    "unknown"
                } else {
                    "succeeded"
                }
            }
            _ => "succeeded",
        }
    };
    let script = resource_script(fixture, effect, kind, request, lease_until, settle);
    let (observation, stats, no_io) = run(async {
        let fake = FakePg::start(script).expect("c2 fake pg start");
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
            .expect("resource claim");
        let claimed = match outcome {
            ClaimOutcome::Claimed(claimed) => claimed,
            ClaimOutcome::Conflict => panic!("resource claim conflict"),
        };
        let (owner, prepared) = owner.prepare_effect(claimed).expect("resource prepare");
        let no_io = prepared.is_no_io();
        let idle = owner.run_prepared(prepared).await.expect("resource run");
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

fn assert_tool_success(capture: &FlowCapture, fixture: &ApprovedFixture, effect: &str, echo: &str) {
    assert!(
        !capture.no_io,
        "successful tool representative must dispatch"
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
    assert_eq!(
        events_for_effect(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_started",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let started = payload_for(&capture.rows, effect, "dispatch_started");
    assert_eq!(
        started.get("provider_tool_call_id").and_then(Value::as_str),
        Some(PROVIDER_TOOL_CALL)
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("success")
    );
    let result_base = if fixture.protocol == EntryProtocol::V2Plugin {
        "/outcome/body/result/value"
    } else {
        "/outcome/body/result"
    };
    assert_eq!(
        finished
            .pointer(&format!("{result_base}/status"))
            .and_then(Value::as_str),
        Some("ok")
    );
    assert_eq!(
        finished
            .pointer(&format!("{result_base}/output/echo"))
            .and_then(Value::as_str),
        Some(echo)
    );
    let marker = fs::read_to_string(&fixture.artifacts.marker)
        .expect("successful tool representative must have external spawn marker");
    assert!(
        marker.starts_with("spawned\n"),
        "marker must be artifact-written"
    );
    assert!(
        marker.contains("\"operation\":\"invoke\""),
        "marker must capture the exact spawned invoke frame: {marker}"
    );
}
fn not_constructible_exact_equality_multi_admission() {
    let required = pg_agent_pump::clock::tool_requirement_ms(TIMEOUT_MS).expect("tool requirement");
    assert_eq!(required, 10_000);
    let epoch = OwnerEpoch::new();
    let token = ClaimToken::new(1.into(), 1.into(), OWNER.to_owned()).expect("claim token");
    let effect = "clock-exact-effect";
    let (exact, exact_now) = gate::sample(
        epoch.clone(),
        effect.to_owned(),
        token.clone(),
        10_000_000,
        0,
        Duration::ZERO,
        Duration::ZERO,
    )
    .expect("exact clock sample");
    assert!(
        exact
            .allows(
                &epoch,
                effect,
                &token,
                exact_now,
                Admission::ToolSpawn,
                required
            )
            .expect("exact admission"),
        "single instantaneous numeric equality admits one sample"
    );
    assert_eq!(
        exact
            .remaining_ms(&epoch, effect, &token, exact_now)
            .expect("exact remaining"),
        10_000
    );

    let aged_now = gate::received(&exact)
        .checked_add(Duration::from_millis(1))
        .expect("aged instant");
    assert!(
        !exact
            .allows(
                &epoch,
                effect,
                &token,
                aged_now,
                Admission::ToolSpawn,
                required
            )
            .expect("aged admission"),
        "the next independent whole-millisecond admission no longer satisfies equality"
    );
    assert_eq!(
        exact
            .remaining_ms(&epoch, effect, &token, aged_now)
            .expect("aged remaining"),
        9_999
    );
}
fn c2_toollease_matrix_v1_resource_operations_final_gate_operation_zero_spawn() {
    let mut rows = Vec::new();
    for class in MatrixClass::ALL {
        let fixture = capture_fixture(
            &format!("v1-resource-negative-{}", class.as_str()),
            class.representative_language(),
            EntryProtocol::V1Adapter,
        );
        for (mode_index, mode) in [
            MatrixMode::Prepare,
            MatrixMode::Release,
            MatrixMode::Inspect,
        ]
        .into_iter()
        .enumerate()
        {
            let kind = mode.resource_kind().expect("resource mode");
            let class_index = if class == MatrixClass::Script { 0 } else { 1 };
            let effect = format!("00000000-0000-0000-0000-0000000004{class_index}{mode_index}");
            let target = (mode == MatrixMode::Inspect).then_some("known");
            let capture = run_resource_flow(
                Some(&fixture),
                &effect,
                kind,
                resource_request(&fixture, kind, target),
                LEASE_PLUS,
            );
            assert!(
                !capture.no_io,
                "v1 {} reaches the dispatch typestate before the pre-spawn final gate",
                mode.operation_name()
            );
            assert!(
                !fixture.artifacts.marker.exists(),
                "v1 {} {} must not spawn",
                mode.operation_name(),
                class.as_str()
            );
            assert_eq!(capture.operations, expected_resource_operations());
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
                Some("failure")
            );
            assert_eq!(
                finished
                    .pointer("/outcome/body/result/reason")
                    .and_then(Value::as_str),
                Some("final_gate_operation")
            );
            assert_eq!(
                finished.get("reason").and_then(Value::as_str),
                Some("final_gate_operation")
            );
            rows.push(json!({
                "mode":mode.row_name(),
                "artifact_class":class.as_str(),
                "language_executed":class.representative_language(),
                "protocol":"v1",
                "observable_failure":"final_gate_operation",
                "spawn_count":0,
                "capture_stage_no_io":capture.no_io,
                "db_operation_sequence":capture.operations.iter().map(|operation| format!("{operation:?}")).collect::<Vec<_>>(),
                "journal_event_sequence":events_for_effect(&capture.rows, &effect)
            }));
        }
    }
    emit_evidence(
        TEST_ID_V1_RESOURCE_NEGATIVE,
        json!({
            "construction_negative":{
                "status":"behaviorally_proven",
                "rule":"final gate admits LegacyV1 invoke only; prepare/release/inspect are LineJsonV2-only resource operations",
                "exact_observable_failure":"dispatch_started without external spawn, outcome class failure, resource reason final_gate_operation",
                "valid_v1_invoke_control_tests":[
                    matrix_test_id(MatrixMode::V1Invoke, MatrixClass::Script, MatrixBoundary::RequiredPlus1),
                    matrix_test_id(MatrixMode::V1Invoke, MatrixClass::Executable, MatrixBoundary::RequiredPlus1)
                ],
                "rows":rows
            }
        }),
    );
}

fn resource_request(fixture: &ApprovedFixture, kind: ResourceKind, target: Option<&str>) -> Value {
    match kind {
        ResourceKind::HostPrepare | ResourceKind::HostRelease => json!({
            "install_id":fixture.install_id,
            "reservation":"reservation-c2"
        }),
        ResourceKind::InspectResource => json!({
            "install_id":fixture.install_id,
            "target":target.expect("inspect target"),
            "target_reservation":"reservation-c2"
        }),
    }
}

fn assert_resource_success(
    capture: &FlowCapture,
    fixture: &ApprovedFixture,
    effect: &str,
    operation: &str,
    result_key: &str,
    expected: Value,
) {
    assert!(
        !capture.no_io,
        "resource success representative must dispatch"
    );
    assert_eq!(
        capture.operations,
        vec![
            Operation::Claim,
            Operation::ReadEffect,
            Operation::ReadOther,
            Operation::ReadEffect,
            Operation::Settle,
        ]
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
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("success")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result")
            .and_then(Value::as_object)
            .and_then(|result| result.get(result_key)),
        Some(&expected)
    );
    let marker = fs::read_to_string(&fixture.artifacts.marker).expect("resource spawn marker");
    assert!(
        marker.contains(&format!("\"operation\":\"{operation}\"")),
        "resource marker must capture operation {operation}: {marker}"
    );
}
fn c2_resource_prepare_release_inspect_v2_success_shapes_and_other_rejection() {
    let cases = [
        (
            "prepare",
            ResourceKind::HostPrepare,
            None,
            "prepared",
            json!(true),
            "succeeded",
        ),
        (
            "release",
            ResourceKind::HostRelease,
            None,
            "released",
            json!(true),
            "succeeded",
        ),
        (
            "inspect",
            ResourceKind::InspectResource,
            Some("known"),
            "observed",
            json!("known"),
            "succeeded",
        ),
        (
            "inspect",
            ResourceKind::InspectResource,
            Some("absent"),
            "observed",
            json!("absent"),
            "succeeded",
        ),
    ];
    for (index, (operation, kind, target, result_key, expected, _settle)) in
        cases.iter().enumerate()
    {
        let fixture = capture_fixture(
            &format!("resource-{index}"),
            "python",
            EntryProtocol::V2Plugin,
        );
        let effect = format!("00000000-0000-0000-0000-0000000001{index:02x}");
        let capture = run_resource_flow(
            Some(&fixture),
            &effect,
            *kind,
            resource_request(&fixture, *kind, *target),
            LEASE_PLUS,
        );
        assert_resource_success(
            &capture,
            &fixture,
            &effect,
            operation,
            result_key,
            expected.clone(),
        );
    }

    let fixture = capture_fixture("resource-other", "python", EntryProtocol::V2Plugin);
    let effect = "00000000-0000-0000-0000-0000000001ff";
    let capture = run_resource_flow(
        Some(&fixture),
        effect,
        ResourceKind::InspectResource,
        resource_request(&fixture, ResourceKind::InspectResource, Some("other")),
        LEASE_PLUS,
    );
    assert!(!capture.no_io);
    assert!(
        fixture.artifacts.marker.exists(),
        "other inspection must spawn"
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("unknown")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/observed")
            .and_then(Value::as_str),
        Some("unknown")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/reason")
            .and_then(Value::as_str),
        Some("bad_frame")
    );
}
fn c2_resource_no_registry_absent_backend_not_in_m1_c2() {
    let effect = "00000000-0000-0000-0000-0000000002aa";
    let request = json!({
        "install_id":"00000000-0000-0000-0000-0000000000b1",
        "reservation":"reservation-c2"
    });
    let capture = run_resource_flow(None, effect, ResourceKind::HostPrepare, request, LEASE_PLUS);
    assert!(
        capture.no_io,
        "absent registry/backend is known before start and must be pre-start NoIo"
    );
    assert_eq!(
        events_for_effect(&capture.rows, effect),
        vec![
            "effect_prepared",
            "dispatch_finished",
            "settlement_committed"
        ]
    );
    let prepared = payload_for(&capture.rows, effect, "effect_prepared");
    assert_eq!(
        prepared
            .pointer("/local_failure/code")
            .and_then(Value::as_str),
        Some("not_in_m1_c2")
    );
    let finished = payload_for(&capture.rows, effect, "dispatch_finished");
    assert_eq!(finished.get("no_io").and_then(Value::as_bool), Some(true));
    assert_eq!(
        finished.pointer("/outcome/class").and_then(Value::as_str),
        Some("failure")
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/prepared")
            .and_then(Value::as_bool),
        Some(false)
    );
    assert_eq!(
        finished
            .pointer("/outcome/body/result/reason")
            .and_then(Value::as_str),
        Some("not_in_m1_c2")
    );
}
fn c2_toollease_matrix_per_language_declaration_digest_artifact_mode() {
    let languages = ["python", "javascript", "typescript", "go", "rust", "swift"];
    let mut class_baselines: BTreeMap<&str, Value> = BTreeMap::new();
    let mut rows = Vec::new();
    for language in languages {
        let fixture = capture_fixture(
            &format!("meta-{language}"),
            language,
            EntryProtocol::V2Plugin,
        );
        let expected_mode = artifact_mode(language);
        assert_eq!(fixture.mode, expected_mode);
        assert_eq!(
            fixture.adapter_digest,
            declaration_digest(language, expected_mode, &fixture.artifacts.runtime_digest)
        );
        let registry = fixture.registry();
        let revision = registry.capture();
        assert!(
            revision.lookup_install(&fixture.install_key()).is_ok(),
            "correct {language}/{expected_mode} declaration must validate"
        );
        let raw: Value = serde_json::from_slice(fixture.source.bytes()).expect("source json");
        assert_eq!(
            raw.pointer("/entries/0/execution/declaration/artifact_mode")
                .and_then(Value::as_str),
            Some(expected_mode)
        );
        assert_eq!(
            raw.pointer("/entries/0/execution/declaration/language")
                .and_then(Value::as_str),
            Some(language)
        );

        let wrong_mode = if expected_mode == "script" {
            "executable"
        } else {
            "script"
        };
        let wrong = capture_fixture_with_mode(
            &format!("meta-wrong-{language}"),
            language,
            EntryProtocol::V2Plugin,
            Some(wrong_mode),
        );
        assert!(
            Registry::initial(wrong.source.clone()).is_err(),
            "wrong {language}/{wrong_mode} declaration must be rejected"
        );

        let class = MatrixClass::from_language(language);
        let effect = "00000000-0000-0000-0000-0000000000e2";
        let capture = run_tool_flow(&fixture, effect, LEASE_PLUS);
        assert_required_plus_success(MatrixMode::V2Invoke, class, &capture, &fixture, effect);
        let comparable = flow_comparable(&capture, &fixture, effect);
        if let Some(baseline) = class_baselines.get(expected_mode) {
            assert_eq!(
                baseline, &comparable,
                "{language}/{expected_mode} spine-visible owner result differs from class baseline"
            );
            assert_eq!(
                canonical_json_bytes(baseline),
                canonical_json_bytes(&comparable),
                "{language}/{expected_mode} canonical comparable differs from class baseline"
            );
        } else {
            class_baselines.insert(expected_mode, comparable.clone());
        }
        rows.push(json!({
            "language":language,
            "artifact_mode":expected_mode,
            "declaration_digest":fixture.adapter_digest,
            "artifact_digest":fixture.artifacts.artifact_digest,
            "runtime_digest":fixture.artifacts.runtime_digest,
            "registry_validation":"pass",
            "wrong_mode_declaration_rejected":wrong_mode,
            "spine_visible":comparable
        }));
    }
    assert_eq!(
        class_baselines.keys().copied().collect::<BTreeSet<_>>(),
        BTreeSet::from(["script", "executable"])
    );
    emit_evidence(
        TEST_ID_LANGUAGE_EQUIVALENCE,
        json!({
            "language_class_equivalence":{
                "status":"behaviorally_proven",
                "class_partition":{
                    "script":["python","javascript","typescript"],
                    "executable":["go","rust","swift"]
                },
                "rows":rows,
                "class_baselines":class_baselines
            }
        }),
    );
}

fn matrix_mode_from_row(mode: &str) -> MatrixMode {
    match mode {
        "v1_invoke" => MatrixMode::V1Invoke,
        "v2_invoke" => MatrixMode::V2Invoke,
        "prepare" => MatrixMode::Prepare,
        "release" => MatrixMode::Release,
        "inspect" => MatrixMode::Inspect,
        other => panic!("unknown matrix mode {other}"),
    }
}

fn matrix_boundary_from_row(boundary: &str) -> Option<MatrixBoundary> {
    match boundary {
        "required-1" => Some(MatrixBoundary::RequiredMinus1),
        "required+1" => Some(MatrixBoundary::RequiredPlus1),
        "required" => None,
        other => panic!("unknown matrix boundary {other}"),
    }
}

fn matrix_binding_rows() -> Vec<Value> {
    let selections = ["single", "fair"];
    let modes = ["v1_invoke", "v2_invoke", "prepare", "release", "inspect"];
    let languages = ["python", "javascript", "typescript", "go", "rust", "swift"];
    let boundaries = ["required-1", "required", "required+1"];
    let mut rows = Vec::new();
    for selection in selections {
        for mode in modes {
            let matrix_mode = matrix_mode_from_row(mode);
            for language in languages {
                let class = MatrixClass::from_language(language);
                for boundary in boundaries {
                    let row_id =
                        format!("C2.TOOLLEASE.MATRIX.{selection}.{mode}.{language}.{boundary}");
                    if boundary == "required" {
                        rows.push(json!({
                            "case_id":row_id,
                            "status":"UNBOUND",
                            "test_id":null,
                            "represented":false,
                            "closure_candidate":false,
                            "basis":null,
                            "open_reason":"not_constructible_exact_equality_multi_admission",
                            "axes":{
                                "selection":{"row":selection,"executed":null,"equivalence_test":null},
                                "language":{"row":language,"executed":null,"class":class.as_str(),"equivalence_test":null},
                                "mode":{"row":mode,"executed":null},
                                "boundary":{"row":boundary,"executed":null,"clock_exact_test":TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE}
                            },
                            "reason":"exact owner-flow equality is not deterministically constructible across capture/admit/spawn admissions; the clock-level operator test is evidence but not a closure waiver for this row"
                        }));
                    } else {
                        let matrix_boundary = matrix_boundary_from_row(boundary)
                            .expect("±1 matrix boundary must parse");
                        let representative = matrix_test_id(matrix_mode, class, matrix_boundary);
                        rows.push(json!({
                            "case_id":row_id,
                            "status":"REPRESENTATIVE_BINDING",
                            "test_id":representative,
                            "represented":true,
                            "closure_candidate":true,
                            "basis":"representative_many_to_one",
                            "axes":{
                                "selection":{
                                    "row":selection,
                                    "executed":"single",
                                    "equivalence_test":TEST_ID_SELECTION_EQUIVALENCE,
                                    "representation":"owner_level_selection_stub_not_scheduler_algorithm"
                                },
                                "language":{
                                    "row":language,
                                    "executed":class.representative_language(),
                                    "class":class.as_str(),
                                    "equivalence_test":TEST_ID_LANGUAGE_EQUIVALENCE
                                },
                                "mode":{"row":mode,"executed":mode},
                                "boundary":{
                                    "row":boundary,
                                    "executed":matrix_boundary.margin_name(),
                                    "clock_exact_test":TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE
                                }
                            },
                            "same_run_requirements":[
                                representative,
                                TEST_ID_SELECTION_EQUIVALENCE,
                                TEST_ID_LANGUAGE_EQUIVALENCE,
                                TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE
                            ]
                        }));
                    }
                }
            }
        }
    }
    rows
}
fn c2_toollease_matrix_180_row_representative_binding_is_explicit() {
    let rows = matrix_binding_rows();
    assert_eq!(rows.len(), 180);
    let mut exact_unbound = 0usize;
    let mut represented = 0usize;
    let mut representative_ids = BTreeSet::new();
    let mut exact_row_ids = Vec::new();

    for row in &rows {
        let case_id = row["case_id"].as_str().expect("matrix case id");
        let parts = case_id.split('.').collect::<Vec<_>>();
        assert_eq!(
            parts.len(),
            7,
            "matrix row shape must stay exact: {case_id}"
        );
        assert_eq!(parts[0], "C2");
        assert_eq!(parts[1], "TOOLLEASE");
        assert_eq!(parts[2], "MATRIX");
        let selection = parts[3];
        assert!(matches!(selection, "single" | "fair"));
        let mode = parts[4];
        let matrix_mode = matrix_mode_from_row(mode);
        let language = parts[5];
        let class = MatrixClass::from_language(language);
        let boundary = parts[6];

        if boundary == "required" {
            exact_unbound += 1;
            exact_row_ids.push(case_id.to_owned());
            assert_eq!(row["status"], json!("UNBOUND"));
            assert_eq!(row["test_id"], Value::Null);
            assert_eq!(row["represented"], json!(false));
            assert_eq!(row["closure_candidate"], json!(false));
            assert_eq!(row["basis"], Value::Null);
            assert_eq!(
                row["open_reason"],
                json!("not_constructible_exact_equality_multi_admission")
            );
            continue;
        }

        represented += 1;
        let matrix_boundary = matrix_boundary_from_row(boundary).expect("±1 row");
        let expected_id = matrix_test_id(matrix_mode, class, matrix_boundary);
        assert_eq!(row["status"], json!("REPRESENTATIVE_BINDING"));
        assert_eq!(row["test_id"], json!(expected_id));
        assert_eq!(row["represented"], json!(true));
        assert_eq!(row["closure_candidate"], json!(true));
        assert_eq!(row["basis"], json!("representative_many_to_one"));
        assert_eq!(row["axes"]["mode"]["row"], json!(mode));
        assert_eq!(row["axes"]["mode"]["executed"], json!(mode));
        assert_eq!(row["axes"]["boundary"]["row"], json!(boundary));
        assert_eq!(
            row["axes"]["boundary"]["executed"],
            json!(matrix_boundary.margin_name())
        );
        assert_eq!(
            row["axes"]["boundary"]["clock_exact_test"],
            json!(TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE)
        );
        assert_eq!(row["axes"]["language"]["row"], json!(language));
        assert_eq!(
            row["axes"]["language"]["executed"],
            json!(class.representative_language())
        );
        assert_eq!(row["axes"]["language"]["class"], json!(class.as_str()));
        assert_eq!(
            row["axes"]["language"]["equivalence_test"],
            json!(TEST_ID_LANGUAGE_EQUIVALENCE)
        );
        assert_eq!(row["axes"]["selection"]["row"], json!(selection));
        assert_eq!(row["axes"]["selection"]["executed"], json!("single"));
        assert_eq!(
            row["axes"]["selection"]["equivalence_test"],
            json!(TEST_ID_SELECTION_EQUIVALENCE)
        );
        let requirements = row["same_run_requirements"]
            .as_array()
            .expect("same-run requirements");
        for required in [
            expected_id.clone(),
            TEST_ID_SELECTION_EQUIVALENCE.to_owned(),
            TEST_ID_LANGUAGE_EQUIVALENCE.to_owned(),
            TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE.to_owned(),
        ] {
            assert!(
                requirements
                    .iter()
                    .any(|item| item.as_str() == Some(&required)),
                "{case_id} missing same-run requirement {required}"
            );
        }
        assert_ne!(
            expected_id, TEST_ID_RESOURCE_SHAPES,
            "resource shape survey must not be a matrix representative"
        );
        representative_ids.insert(expected_id);
    }

    assert_eq!(exact_unbound, 60);
    assert_eq!(represented, 120);
    assert_eq!(
        representative_ids.len(),
        20,
        "mode × class × boundary representatives must not collapse"
    );
    for mode in MatrixMode::ALL {
        for boundary in MatrixBoundary::ALL {
            let pair = MatrixClass::ALL
                .iter()
                .map(|class| matrix_test_id(mode, *class, boundary))
                .collect::<BTreeSet<_>>();
            assert_eq!(
                pair.len(),
                2,
                "{} {} collapsed script and executable representatives",
                mode.row_name(),
                boundary.row_name()
            );
            for id in pair {
                assert!(
                    representative_ids.contains(&id),
                    "binding table missing {id}"
                );
            }
        }
    }

    let rows_value = Value::Array(rows.clone());
    let digest = sha256_hex(&canonical_json_bytes(&rows_value));
    emit_evidence(
        "c2_toollease_matrix_180_row_representative_binding_is_explicit",
        json!({
            "binding":{
                "basis":"representative_many_to_one",
                "row_count":180,
                "representative_binding_count":120,
                "exact_required_unbound_count":60,
                "representative_test_count":20,
                "sha256":digest,
                "rows":rows
            },
            "equivalence_tests":{
                "selection":TEST_ID_SELECTION_EQUIVALENCE,
                "language":TEST_ID_LANGUAGE_EQUIVALENCE,
                "clock_exact":TEST_ID_EQUALITY_NOT_CONSTRUCTIBLE,
                "v1_resource_construction_negative":TEST_ID_V1_RESOURCE_NEGATIVE
            },
            "open":[
                {
                    "id":"C2-TOOLLEASE-EXACT-REQUIRED-ROWS-UNBOUND",
                    "count":60,
                    "rows":exact_row_ids,
                    "reason":"exact owner-flow equality is not constructible without an owner ruling or injectable-now seam; rows remain UNBOUND"
                },
                {
                    "id":"C2-TOOLLEASE-FAIR-SELECTION-ALGORITHM-NOT-REPRESENTABLE",
                    "reason":"ClaimSelection has no single/fair marker; selection collapse evidence is the owner-level stub equivalence test and does not implement C3 fair scheduling"
                }
            ]
        }),
    );
}

pub const CASES: &[crate::evidence::Case] = &[
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v1_invoke_script_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v1_invoke_script_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_v1_invoke_script_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v1_invoke_script_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v1_invoke_script_required_plus1_reaches_spawn",
        c2_toollease_matrix_v1_invoke_script_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v1_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v1_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_v1_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v1_invoke_executable_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v1_invoke_executable_required_plus1_reaches_spawn",
        c2_toollease_matrix_v1_invoke_executable_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v2_invoke_script_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v2_invoke_script_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_v2_invoke_script_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v2_invoke_script_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v2_invoke_script_required_plus1_reaches_spawn",
        c2_toollease_matrix_v2_invoke_script_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v2_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v2_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_v2_invoke_executable_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v2_invoke_executable_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v2_invoke_executable_required_plus1_reaches_spawn",
        c2_toollease_matrix_v2_invoke_executable_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_prepare_script_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_prepare_script_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_prepare_script_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_prepare_script_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_prepare_script_required_plus1_reaches_spawn",
        c2_toollease_matrix_prepare_script_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_prepare_executable_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_prepare_executable_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_prepare_executable_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_prepare_executable_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_prepare_executable_required_plus1_reaches_spawn",
        c2_toollease_matrix_prepare_executable_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_release_script_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_release_script_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_release_script_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_release_script_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_release_script_required_plus1_reaches_spawn",
        c2_toollease_matrix_release_script_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_release_executable_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_release_executable_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_release_executable_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_release_executable_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_release_executable_required_plus1_reaches_spawn",
        c2_toollease_matrix_release_executable_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_inspect_script_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_inspect_script_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_inspect_script_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_inspect_script_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_inspect_script_required_plus1_reaches_spawn",
        c2_toollease_matrix_inspect_script_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_inspect_executable_required_minus1_capture_stage_no_io_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_inspect_executable_required_minus1_capture_stage_no_io_zero_spawn",
        c2_toollease_matrix_inspect_executable_required_minus1_capture_stage_no_io_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_inspect_executable_required_plus1_reaches_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_inspect_executable_required_plus1_reaches_spawn",
        c2_toollease_matrix_inspect_executable_required_plus1_reaches_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_selection_equivalence_single_fair_owner_stub",
        "c2_spine::cases_toollease::c2_toollease_matrix_selection_equivalence_single_fair_owner_stub",
        c2_toollease_matrix_selection_equivalence_single_fair_owner_stub,
    ),
    crate::evidence::Case::new(
        "toollease",
        "not_constructible_exact_equality_multi_admission",
        "c2_spine::cases_toollease::not_constructible_exact_equality_multi_admission",
        not_constructible_exact_equality_multi_admission,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_v1_resource_operations_final_gate_operation_zero_spawn",
        "c2_spine::cases_toollease::c2_toollease_matrix_v1_resource_operations_final_gate_operation_zero_spawn",
        c2_toollease_matrix_v1_resource_operations_final_gate_operation_zero_spawn,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_resource_prepare_release_inspect_v2_success_shapes_and_other_rejection",
        "c2_spine::cases_toollease::c2_resource_prepare_release_inspect_v2_success_shapes_and_other_rejection",
        c2_resource_prepare_release_inspect_v2_success_shapes_and_other_rejection,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_resource_no_registry_absent_backend_not_in_m1_c2",
        "c2_spine::cases_toollease::c2_resource_no_registry_absent_backend_not_in_m1_c2",
        c2_resource_no_registry_absent_backend_not_in_m1_c2,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_per_language_declaration_digest_artifact_mode",
        "c2_spine::cases_toollease::c2_toollease_matrix_per_language_declaration_digest_artifact_mode",
        c2_toollease_matrix_per_language_declaration_digest_artifact_mode,
    ),
    crate::evidence::Case::new(
        "toollease",
        "c2_toollease_matrix_180_row_representative_binding_is_explicit",
        "c2_spine::cases_toollease::c2_toollease_matrix_180_row_representative_binding_is_explicit",
        c2_toollease_matrix_180_row_representative_binding_is_explicit,
    ),
];
