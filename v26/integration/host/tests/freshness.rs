use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use v26_integration_host::adapter::{
    execute_raw_request, repo_root_from_manifest, ExecutionControls, RegistryDocument,
};
use v26_integration_host::budget::AdapterStoreState;
use v26_integration_host::model::{hex_decode_lower, ExecuteStepResponse};
use w6_host::abi::ExpectedAbi;
use w6_host::runtime::{preflight_component, DecodeMode, HostRuntime, PreflightInput};
use wasmtime::component::{Instance, Linker, TypedFunc};
use wasmtime::Store;

const FRESHNESS_DIGEST: &str = "9e2aa3872d641b425413de6a148dced6a642d3e1eac07cb921c07ff329fe80c2";
const INITIAL_OUTPUT_HEX: &str = "4652533100000000577ec151010100006d";
const MEASURE_HEX: &str = "6d";
const TRAP_HEX: &str = "74";
const NEGATIVE_CONTROL_LABEL: &str = "negative_control_not_execution_authorization";

fn repo_root() -> PathBuf {
    repo_root_from_manifest(Path::new(env!("CARGO_MANIFEST_DIR")))
}

fn runtime() -> &'static HostRuntime {
    static RT: OnceLock<HostRuntime> = OnceLock::new();
    RT.get_or_init(|| HostRuntime::new().expect("W6 runtime self-verifies"))
}

fn registry() -> RegistryDocument {
    RegistryDocument::read(repo_root().join("v26/integration/fixtures/registry.json"))
}

fn request_json(input_hex: &str, attempt: u64) -> Value {
    json!({
        "schema_version":"v26-integration-execute-step-request-v1",
        "artifact_digest":FRESHNESS_DIGEST,
        "abi_version":"w6-pgagent-fiber-step-result-v1",
        "input":input_hex,
        "execution_id":"00000000-0000-0000-0000-0000000000f5",
        "attempt":attempt,
        "budget_context":{
            "wall_clock_deadline":1893456000000000i64,
            "fuel_limit":500000000u64,
            "guest_memory_limit":67108864u64,
            "table_limit":1024u64,
            "host_sql_time_limit":0u64,
            "host_sql_row_limit":0u64,
            "host_sql_bytes_limit":0u64,
            "input_bytes_limit":1048576u64,
            "output_bytes_limit":1048576u64,
            "compile_time_limit":5000000u64,
            "instantiation_time_limit":1000000u64,
            "serialization_bytes_limit":1048576u64,
            "max_nesting_depth":0u64
        },
        "capability_context":{"kind":"offline_empty_capability_set_v1","grants":[]}
    })
}

fn execute(value: &Value, controls: &ExecutionControls) -> ExecuteStepResponse {
    let root = repo_root();
    let registry = registry();
    let raw = serde_json::to_vec(value).unwrap();
    execute_raw_request(runtime(), &registry, &raw, &root, controls).unwrap()
}

fn initial_output(response: &ExecuteStepResponse) -> String {
    assert_eq!(
        response.outcome.plane, "ok",
        "unexpected outcome: {:?}",
        response.outcome
    );
    response.output.as_ref().expect("ok output").data.clone()
}

fn fresh_measure(attempt: u64) -> ExecuteStepResponse {
    execute(
        &request_json(MEASURE_HEX, attempt),
        &ExecutionControls::default(),
    )
}

#[test]
fn p11_ok_freshness_repeated_measure_returns_initial_state_with_fresh_ids() {
    let first = fresh_measure(1);
    let second = fresh_measure(2);
    assert_eq!(initial_output(&first), INITIAL_OUTPUT_HEX);
    assert_eq!(initial_output(&second), INITIAL_OUTPUT_HEX);
    assert_ne!(first.lifecycle.store_id, second.lifecycle.store_id);
    assert_ne!(first.lifecycle.instance_id, second.lifecycle.instance_id);
    assert!(first.lifecycle.guest_call_attempted);
    assert!(second.lifecycle.guest_call_attempted);
}

#[test]
fn p12_guest_error_freshness_final_measure_returns_initial_state() {
    let first = fresh_measure(1);
    assert_eq!(initial_output(&first), INITIAL_OUTPUT_HEX);
    let guest = execute(&request_json("", 2), &ExecutionControls::default());
    assert_eq!(guest.outcome.plane, "guest_err");
    assert_eq!(guest.raw_guest_outcome, "guest_err");
    assert!(guest.lifecycle.guest_call_attempted);
    let third = fresh_measure(3);
    assert_eq!(initial_output(&third), INITIAL_OUTPUT_HEX);
    assert_ne!(first.lifecycle.instance_id, third.lifecycle.instance_id);
}

#[test]
fn p13_trap_freshness_measure_after_trap_returns_initial_state() {
    let trapped = execute(&request_json(TRAP_HEX, 1), &ExecutionControls::default());
    assert_eq!(
        trapped.outcome.plane, "trap",
        "unexpected outcome: {:?}",
        trapped.outcome
    );
    assert_eq!(trapped.raw_guest_outcome, "trap");
    assert!(trapped.lifecycle.guest_call_attempted);
    assert!(trapped.trap_observation.is_some());
    let next = fresh_measure(2);
    assert_eq!(initial_output(&next), INITIAL_OUTPUT_HEX);
    assert_ne!(trapped.lifecycle.instance_id, next.lifecycle.instance_id);
}

#[test]
fn p14_output_budget_freshness_next_measure_returns_initial_state() {
    let mut capped = request_json(MEASURE_HEX, 1);
    capped["budget_context"]["output_bytes_limit"] = Value::from(0u64);
    let first = execute(&capped, &ExecutionControls::default());
    assert_eq!(first.outcome.plane, "local_budget");
    assert_eq!(
        first.outcome.resource.as_deref(),
        Some("output_bytes_limit")
    );
    assert_eq!(first.raw_guest_outcome, "ok");
    assert!(first.output.is_none());
    let next = fresh_measure(2);
    assert_eq!(initial_output(&next), INITIAL_OUTPUT_HEX);
}

#[test]
fn p15_post_call_host_error_freshness_next_measure_returns_initial_state() {
    let mut faulted = ExecutionControls::default();
    faulted.faults.post_call_fuel_accounting_failure =
        Some("freshness post-call accounting fault".into());
    let first = execute(&request_json(MEASURE_HEX, 1), &faulted);
    assert_eq!(first.outcome.plane, "host_error");
    assert_eq!(first.outcome.stage, "fuel_accounting");
    assert_eq!(first.raw_guest_outcome, "ok");
    assert!(first.lifecycle.guest_call_attempted);
    assert!(first.output.is_none());
    let next = execute(&request_json(MEASURE_HEX, 2), &ExecutionControls::default());
    assert_eq!(initial_output(&next), INITIAL_OUTPUT_HEX);
    assert_ne!(first.lifecycle.instance_id, next.lifecycle.instance_id);
}

#[test]
fn p15_post_call_response_serialization_fault_is_also_host_error_freshness_branch() {
    let mut faulted = ExecutionControls::default();
    faulted.faults.post_call_response_serialization_failure =
        Some("freshness serialization fault".into());
    let first = execute(&request_json(MEASURE_HEX, 1), &faulted);
    assert_eq!(first.outcome.plane, "host_error");
    assert_eq!(first.outcome.stage, "response_serialization");
    assert_eq!(first.raw_guest_outcome, "ok");
    assert!(first.output.is_none());
    let next = fresh_measure(2);
    assert_eq!(initial_output(&next), INITIAL_OUTPUT_HEX);
}

fn freshness_entry() -> v26_integration_host::adapter::RegistryEntry {
    let document = registry();
    let registry = document.registry.as_ref().expect("registry parses");
    registry
        .matches_for_digest(FRESHNESS_DIGEST)
        .first()
        .copied()
        .expect("freshness entry")
        .clone()
}

type StepFunc = TypedFunc<(Vec<u8>,), (Result<Vec<u8>, String>,)>;

struct ReuseProbe {
    store: Store<AdapterStoreState>,
    _instance: Instance,
    func: StepFunc,
}

#[derive(Debug)]
enum StepObservation {
    Ok(Vec<u8>),
    GuestErr(String),
    Trap(String),
}

impl ReuseProbe {
    fn call(&mut self, input_hex: &str) -> StepObservation {
        let input = hex_decode_lower(input_hex).unwrap();
        match self.func.call(&mut self.store, (input,)) {
            Ok((Ok(output),)) => StepObservation::Ok(output),
            Ok((Err(error),)) => StepObservation::GuestErr(error),
            Err(error) => StepObservation::Trap(error.to_string()),
        }
    }
}

fn reuse_probe() -> ReuseProbe {
    // This is deliberately labeled negative_control_not_execution_authorization.
    // It bypasses the adapter entrypoint and reuses one Instance solely to prove
    // that the freshness body can expose inherited linear-memory state.
    assert_eq!(
        NEGATIVE_CONTROL_LABEL,
        "negative_control_not_execution_authorization"
    );
    let root = repo_root();
    let entry = freshness_entry();
    let identities: Value =
        serde_json::from_slice(&fs::read(root.join(&entry.identities_path)).unwrap()).unwrap();
    let identity =
        w6_host::identity::select_identity(&identities, &entry.identity_fixture_id).unwrap();
    let descriptor: Value =
        serde_json::from_slice(&fs::read(root.join(&entry.descriptor_path)).unwrap()).unwrap();
    let expected_value: Value =
        serde_json::from_slice(&fs::read(root.join(&entry.expected_abi_path)).unwrap()).unwrap();
    let expected_abi = ExpectedAbi::parse(&expected_value).unwrap();
    let component = fs::read(root.join(&entry.component_path)).unwrap();
    let cwasm = fs::read(root.join(entry.cwasm_path.as_ref().unwrap())).unwrap();
    let outcome = preflight_component(
        runtime(),
        PreflightInput {
            case_id: NEGATIVE_CONTROL_LABEL.into(),
            fixture_id: entry.fixture_id.clone(),
            identity,
            descriptor,
            expected_abi,
            component_bytes: &component,
            cwasm_bytes: Some(&cwasm),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    assert!(
        outcome.failure.is_none(),
        "preflight failed: {:?}",
        outcome.failure
    );
    let prepared = outcome.prepared.expect("prepared freshness component");
    let mut store = Store::new(
        &runtime().engine,
        AdapterStoreState::new(64 * 1024 * 1024, 1024, None),
    );
    store.limiter(|state| state);
    store.set_fuel(500_000_000).unwrap();
    let linker = Linker::<AdapterStoreState>::new(&runtime().engine);
    let instance = linker.instantiate(&mut store, &prepared.component).unwrap();
    let func = instance
        .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
        .unwrap();
    ReuseProbe {
        store,
        _instance: instance,
        func,
    }
}

fn assert_negative_control_label() {
    assert_eq!(
        NEGATIVE_CONTROL_LABEL,
        "negative_control_not_execution_authorization"
    );
}

fn measure_ok(probe: &mut ReuseProbe) -> Vec<u8> {
    match probe.call(MEASURE_HEX) {
        StepObservation::Ok(output) => output,
        other => panic!("measure must return raw ok in reuse control: {other:?}"),
    }
}

fn expect_empty_input_guest_err(probe: &mut ReuseProbe) {
    match probe.call("") {
        StepObservation::GuestErr(error) => assert_eq!(error, "empty input"),
        other => panic!("empty input must return the stock guest error: {other:?}"),
    }
}

fn expect_trap_command(probe: &mut ReuseProbe) {
    match probe.call(TRAP_HEX) {
        StepObservation::Trap(detail) => assert!(!detail.is_empty()),
        other => panic!("trap command must trap in reuse control: {other:?}"),
    }
}

fn counter_and_sentinel(output: &[u8]) -> (u32, u32) {
    assert!(output.len() >= 16, "freshness output is too short");
    assert_eq!(&output[..4], b"FRS1");
    let counter = u32::from_le_bytes(output[4..8].try_into().unwrap());
    let sentinel = u32::from_le_bytes(output[8..12].try_into().unwrap());
    (counter, sentinel)
}

fn next_sentinel(value: u32) -> u32 {
    value.rotate_left(5) ^ 0x5a5a5a5a
}

fn assert_initial_measure(output: &[u8]) {
    assert_eq!(output, hex_decode_lower(INITIAL_OUTPUT_HEX).unwrap());
    let (counter, sentinel) = counter_and_sentinel(output);
    assert_eq!(counter, 0);
    assert_eq!(sentinel, 0x51c17e57);
}

fn assert_single_inherited_mutation(output: &[u8]) {
    let (counter, sentinel) = counter_and_sentinel(output);
    assert_eq!(counter, 1, "reuse must expose the inherited counter");
    assert_eq!(
        sentinel,
        next_sentinel(0x51c17e57),
        "reuse must expose the inherited sentinel"
    );
    assert_ne!(counter, 0);
    assert_ne!(sentinel, 0x51c17e57);
}

#[test]
fn known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_ok(
) {
    assert_negative_control_label();
    let mut probe = reuse_probe();
    let first = measure_ok(&mut probe);
    assert_initial_measure(&first);
    let second = measure_ok(&mut probe);
    assert_single_inherited_mutation(&second);
}

#[test]
fn known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_guest_err(
) {
    assert_negative_control_label();
    let mut probe = reuse_probe();
    let first = measure_ok(&mut probe);
    assert_initial_measure(&first);
    expect_empty_input_guest_err(&mut probe);
    let second = measure_ok(&mut probe);
    assert_single_inherited_mutation(&second);
}

#[test]
fn known_reuse_control_negative_control_not_execution_authorization_detects_inherited_memory_after_trap(
) {
    assert_negative_control_label();
    let mut probe = reuse_probe();
    let first = measure_ok(&mut probe);
    assert_initial_measure(&first);
    let second = measure_ok(&mut probe);
    assert_single_inherited_mutation(&second);
    expect_trap_command(&mut probe);
    match probe.call(MEASURE_HEX) {
        StepObservation::Trap(detail) => {
            assert!(detail.contains("cannot enter component instance"));
        }
        other => panic!("post-trap re-entry must remain closed in the reuse control: {other:?}"),
    }
}
