use crate::abi::{validate_component_surface, ExpectedAbi};
use crate::byte_inspect::{
    evidence_json, inspect_target_core_abi, parse_component_bytes, ByteInspection,
};
use crate::identity::{identity_json, verify_identity, IdentityRecord};
use crate::manifest::{runtime_coordinates, RuntimeCoordinates};
use crate::runtime_config;
use crate::util::{bounded_preview, sha256_hex};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicUsize, Ordering};
use wasmtime::component::{Component, Linker};
use wasmtime::{Engine, Store, StoreLimits, StoreLimitsBuilder, Trap};

pub const FUEL_LIMIT: u64 = 500_000_000;
pub const STORE_MEMORY_BYTES: usize = 64 * 1024 * 1024;
pub const STORE_TABLE_ELEMENTS: usize = 1024;
static ENGINE_NEW_COUNT: AtomicUsize = AtomicUsize::new(0);
static LIFECYCLE_COUNTER: AtomicUsize = AtomicUsize::new(0);

#[derive(Clone, Debug)]
pub struct HostFailure {
    pub stage: &'static str,
    pub class: String,
    pub detail: String,
    pub legacy_w2_shape: bool,
}

impl HostFailure {
    fn new(
        stage: &'static str,
        class: impl Into<String>,
        detail: impl Into<String>,
    ) -> HostFailure {
        HostFailure {
            stage,
            class: class.into(),
            detail: detail.into(),
            legacy_w2_shape: false,
        }
    }
}

pub struct HostRuntime {
    pub engine: Engine,
    pub engine_id: String,
    pub pid: u32,
    pub start_token: String,
    pub coordinates: RuntimeCoordinates,
}

#[cfg(target_os = "macos")]
fn monotonic_token() -> String {
    unsafe extern "C" {
        fn mach_absolute_time() -> u64;
    }
    format!("machmono{:x}", unsafe { mach_absolute_time() })
}

#[cfg(not(target_os = "macos"))]
fn monotonic_token() -> String {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    format!("clock{:x}", nanos)
}

impl HostRuntime {
    pub fn new() -> Result<Self, String> {
        let coordinates = runtime_coordinates()?;
        let engine = runtime_config::new_engine()
            .map_err(|e| format!("wasmtime Engine construction failed: {e}"))?;
        ENGINE_NEW_COUNT.fetch_add(1, Ordering::SeqCst);
        let pid = std::process::id();
        let start_token = monotonic_token();
        Ok(HostRuntime {
            engine,
            engine_id: format!("w6eng-p{pid}-b{start_token}"),
            pid,
            start_token,
            coordinates,
        })
    }

    pub fn engine_new_count() -> usize {
        ENGINE_NEW_COUNT.load(Ordering::SeqCst)
    }

    pub fn assert_primary_matrix_exactly_one_engine(&self) -> Result<(), String> {
        let count = Self::engine_new_count();
        if count == 1 {
            Ok(())
        } else {
            Err(format!(
                "primary matrix engine_new_count must be exactly 1, observed {count}"
            ))
        }
    }

    pub fn engine_json(&self) -> Value {
        json!({
            "engine_id": self.engine_id,
            "pid": self.pid,
            "start_token": self.start_token,
            "config_source_sha256": self.coordinates.config_source_sha256,
            "wasmtime": "44.0.0",
            "engine_fingerprint": self.coordinates.engine_fingerprint,
            "compiler_options_digest": self.coordinates.compiler_options_digest,
            "same_engine_group": "primary-1",
            "engine_new_count": Self::engine_new_count(),
        })
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DecodeMode {
    CwasmBound,
    RawTestOnly,
}

pub struct PreflightInput<'a> {
    pub case_id: String,
    pub fixture_id: String,
    pub identity: IdentityRecord,
    pub descriptor: Value,
    pub expected_abi: ExpectedAbi,
    pub component_bytes: &'a [u8],
    pub cwasm_bytes: Option<&'a [u8]>,
    pub decode_mode: DecodeMode,
}

pub struct PreparedLoad {
    pub component: Component,
    pub inspection: Option<ByteInspection>,
    pub report: Value,
    pub decode_mode: DecodeMode,
}

pub struct LoadOutcome {
    pub prepared: Option<PreparedLoad>,
    pub report: Value,
    pub failure: Option<HostFailure>,
}

fn base_report(case_id: &str, fixture_id: &str, runtime: &HostRuntime) -> Value {
    json!({
        "schema_version": "w6-host-result-v1",
        "case_id": case_id,
        "fixture_id": fixture_id,
        "stage": {"name": "identity_verify", "outcome": "not-run", "class": null},
        "engine": runtime.engine_json(),
        "lifecycle": {
            "store_created": false,
            "instance_created": false,
            "deserialize_attempted": false,
            "step_export_bound": false,
            "guest_entered": false,
            "canonical_realloc_entered": null,
            "step_entered": null,
            "trap_frames": [],
            "trap_frames_sha256": null,
            "trap_frame_derivation": "not-run",
            "store_id": null,
            "instance_id": null
        },
        "call": {"kind": "not_called", "output_sha256": null, "output_bytes_ref": null, "error_sha256": null, "trap_variant": null, "fuel_consumed": null},
        "authorization_boundary": "spike_only_not_production"
    })
}

fn finish_report(
    mut report: Value,
    stage: &'static str,
    failure: Option<HostFailure>,
    inspection: Option<&ByteInspection>,
    identity: &IdentityRecord,
) -> Value {
    if let Some(failure) = failure {
        report["stage"] = json!({
            "name": failure.stage,
            "outcome": "rejected",
            "class": failure.class,
            "legacy_w2_shape": failure.legacy_w2_shape,
            "observed_abi_sha256": null,
            "error_sha256": sha256_hex(failure.detail.as_bytes()),
            "error_preview": bounded_preview(&failure.detail, 160),
        });
    } else {
        report["stage"] = json!({"name": stage, "outcome": "accepted", "class": null, "observed_abi_sha256": null});
    }
    if let Some(inspection) = inspection {
        report["byte_inspection"] = evidence_json(inspection);
    }
    report["identity"] = identity_json(identity);
    report["identity"]["source_digest"] = json!(identity.source_digest);
    report["frontend"] = json!({"lang": identity.frontend.lang, "driver": identity.frontend.driver, "driver_version": identity.frontend.driver_version, "flags_sha256": identity.frontend.flags_sha256});
    report
}

pub fn preflight_component(runtime: &HostRuntime, input: PreflightInput<'_>) -> LoadOutcome {
    let mut report = base_report(&input.case_id, &input.fixture_id, runtime);
    if let Err(e) = verify_identity(
        &input.identity,
        &input.descriptor,
        input.component_bytes,
        input.cwasm_bytes,
    ) {
        let failure = HostFailure::new("identity_verify", e.class, e.detail);
        report = finish_report(
            report,
            "identity_verify",
            Some(failure.clone()),
            None,
            &input.identity,
        );
        return LoadOutcome {
            prepared: None,
            report,
            failure: Some(failure),
        };
    }

    let expected_async = input
        .expected_abi
        .primary_export()
        .map(|e| e.async_)
        .unwrap_or(false);
    let mut inspection = match parse_component_bytes(input.component_bytes, expected_async) {
        Ok(inspection) => inspection,
        Err(e) => {
            let failure = HostFailure::new("component_byte_parse", e.class, e.detail);
            report = finish_report(
                report,
                "component_byte_parse",
                Some(failure.clone()),
                None,
                &input.identity,
            );
            return LoadOutcome {
                prepared: None,
                report,
                failure: Some(failure),
            };
        }
    };
    if let Err(e) = inspect_target_core_abi(&mut inspection, &input.expected_abi) {
        let failure = HostFailure::new("core_abi_inspect", e.class, e.detail);
        report = finish_report(
            report,
            "core_abi_inspect",
            Some(failure.clone()),
            Some(&inspection),
            &input.identity,
        );
        return LoadOutcome {
            prepared: None,
            report,
            failure: Some(failure),
        };
    }

    report["lifecycle"]["deserialize_attempted"] =
        json!(input.decode_mode == DecodeMode::CwasmBound);
    let component = match input.decode_mode {
        DecodeMode::RawTestOnly => match Component::new(&runtime.engine, input.component_bytes) {
            Ok(component) => component,
            Err(e) => {
                let failure = HostFailure::new(
                    "component_decode_or_deserialize",
                    "component_decode_error",
                    e.to_string(),
                );
                report = finish_report(
                    report,
                    "component_decode_or_deserialize",
                    Some(failure.clone()),
                    Some(&inspection),
                    &input.identity,
                );
                return LoadOutcome {
                    prepared: None,
                    report,
                    failure: Some(failure),
                };
            }
        },
        DecodeMode::CwasmBound => {
            let precompiled = match runtime.engine.precompile_component(input.component_bytes) {
                Ok(bytes) => bytes,
                Err(e) => {
                    let failure = HostFailure::new(
                        "component_decode_or_deserialize",
                        "component_decode_error",
                        e.to_string(),
                    );
                    report = finish_report(
                        report,
                        "component_decode_or_deserialize",
                        Some(failure.clone()),
                        Some(&inspection),
                        &input.identity,
                    );
                    return LoadOutcome {
                        prepared: None,
                        report,
                        failure: Some(failure),
                    };
                }
            };
            let fresh_digest = sha256_hex(&precompiled);
            let approved = input.identity.cwasm_digest.as_deref().unwrap_or("");
            if approved.is_empty() || fresh_digest != approved {
                let failure = HostFailure::new(
                    "component_decode_or_deserialize",
                    "cwasm_component_binding_mismatch",
                    format!("fresh cwasm digest {fresh_digest} does not match approved identity digest {approved}"),
                );
                report = finish_report(
                    report,
                    "component_decode_or_deserialize",
                    Some(failure.clone()),
                    Some(&inspection),
                    &input.identity,
                );
                return LoadOutcome {
                    prepared: None,
                    report,
                    failure: Some(failure),
                };
            }
            let Some(cwasm) = input.cwasm_bytes else {
                let failure = HostFailure::new(
                    "component_decode_or_deserialize",
                    "cwasm_component_binding_mismatch",
                    "cwasm bytes missing",
                );
                report = finish_report(
                    report,
                    "component_decode_or_deserialize",
                    Some(failure.clone()),
                    Some(&inspection),
                    &input.identity,
                );
                return LoadOutcome {
                    prepared: None,
                    report,
                    failure: Some(failure),
                };
            };
            if sha256_hex(cwasm) != fresh_digest {
                let failure = HostFailure::new("component_decode_or_deserialize", "cwasm_component_binding_mismatch", "supplied cwasm bytes differ from freshly precompiled inspected component bytes");
                report = finish_report(
                    report,
                    "component_decode_or_deserialize",
                    Some(failure.clone()),
                    Some(&inspection),
                    &input.identity,
                );
                return LoadOutcome {
                    prepared: None,
                    report,
                    failure: Some(failure),
                };
            }
            // SAFETY: the bytes are byte-identical to the cwasm just produced by
            // this same Engine from the exact freshly inspected component bytes.
            match unsafe { Component::deserialize(&runtime.engine, cwasm) } {
                Ok(component) => component,
                Err(e) => {
                    let failure = HostFailure::new(
                        "component_decode_or_deserialize",
                        "component_deserialize_error",
                        e.to_string(),
                    );
                    report = finish_report(
                        report,
                        "component_decode_or_deserialize",
                        Some(failure.clone()),
                        Some(&inspection),
                        &input.identity,
                    );
                    return LoadOutcome {
                        prepared: None,
                        report,
                        failure: Some(failure),
                    };
                }
            }
        }
    };

    if let Err(e) = validate_component_surface(&component, &runtime.engine, &input.expected_abi) {
        let mut failure = HostFailure::new("component_surface_validate", e.class, e.detail);
        failure.legacy_w2_shape = e.legacy_w2_shape;
        report = finish_report(
            report,
            "component_surface_validate",
            Some(failure.clone()),
            Some(&inspection),
            &input.identity,
        );
        return LoadOutcome {
            prepared: None,
            report,
            failure: Some(failure),
        };
    }

    let descriptor_abi = input
        .descriptor
        .get("abi_version")
        .and_then(Value::as_str)
        .unwrap_or("");
    if descriptor_abi != input.expected_abi.abi_version {
        let failure = HostFailure::new(
            "descriptor_check",
            "abi_version_mismatch",
            format!(
                "descriptor abi_version={descriptor_abi} expected={}",
                input.expected_abi.abi_version
            ),
        );
        report = finish_report(
            report,
            "descriptor_check",
            Some(failure.clone()),
            Some(&inspection),
            &input.identity,
        );
        return LoadOutcome {
            prepared: None,
            report,
            failure: Some(failure),
        };
    }
    let descriptor_profile = input
        .descriptor
        .get("profile")
        .and_then(Value::as_str)
        .unwrap_or("");
    if descriptor_profile != input.expected_abi.profile {
        let failure = HostFailure::new(
            "descriptor_check",
            "profile_mismatch",
            format!(
                "descriptor profile={descriptor_profile} expected={}",
                input.expected_abi.profile
            ),
        );
        report = finish_report(
            report,
            "descriptor_check",
            Some(failure.clone()),
            Some(&inspection),
            &input.identity,
        );
        return LoadOutcome {
            prepared: None,
            report,
            failure: Some(failure),
        };
    }

    report = finish_report(
        report,
        "descriptor_check",
        None,
        Some(&inspection),
        &input.identity,
    );
    let prepared = PreparedLoad {
        component,
        inspection: Some(inspection),
        report: report.clone(),
        decode_mode: input.decode_mode,
    };
    LoadOutcome {
        prepared: Some(prepared),
        report,
        failure: None,
    }
}

struct StoreState {
    limits: StoreLimits,
}

fn trap_variant(error: &wasmtime::Error) -> Option<String> {
    error.downcast_ref::<Trap>().map(|trap| {
        match trap {
            Trap::UnreachableCodeReached => "unreachable",
            Trap::OutOfFuel => "out_of_fuel",
            Trap::StackOverflow => "stack_overflow",
            Trap::MemoryOutOfBounds => "memory_out_of_bounds",
            other => return format!("{other:?}").to_ascii_lowercase(),
        }
        .to_string()
    })
}

const MAX_INLINE_OUTPUT_BYTES: usize = 256;

fn inline_output_evidence(output: &[u8]) -> (&'static str, Option<String>, bool) {
    if output.len() <= MAX_INLINE_OUTPUT_BYTES {
        ("inline-hex", Some(crate::util::hex_encode(output)), false)
    } else {
        (
            "bounded-inline-hex-prefix",
            Some(crate::util::hex_encode(&output[..MAX_INLINE_OUTPUT_BYTES])),
            true,
        )
    }
}

fn export_func_index(inspection: &ByteInspection, export_name: &str) -> Option<u32> {
    let step = inspection.step_lift.as_ref()?;
    let module = inspection.modules.get(step.target_inline_module)?;
    module
        .exports
        .iter()
        .find(|export| export.name == export_name && export.kind == "func")
        .map(|export| export.index)
}

fn trap_frame_evidence(
    error: &wasmtime::Error,
    inspection: Option<&ByteInspection>,
) -> (Value, Value, Value, Value) {
    let Some(backtrace) = error.downcast_ref::<wasmtime::WasmBacktrace>() else {
        return (
            Value::Null,
            Value::Null,
            json!([]),
            json!("unavailable_no_wasm_backtrace"),
        );
    };
    let frames: Vec<Value> = backtrace
        .frames()
        .iter()
        .take(8)
        .map(|frame| {
            let target_module = frame.module().get_export("cm32p2_realloc").is_some()
                && frame.module().get_export("cm32p2||step").is_some();
            json!({
                "func_index": frame.func_index(),
                "func_name": frame.func_name(),
                "module_offset": frame.module_offset(),
                "target_module": target_module,
            })
        })
        .collect();
    let Some(inspection) = inspection else {
        return (
            Value::Null,
            Value::Null,
            json!(frames),
            json!("missing_byte_inspection"),
        );
    };
    let realloc_index = export_func_index(inspection, "cm32p2_realloc");
    let step_index = export_func_index(inspection, "cm32p2||step");
    let target_indices: Vec<u32> = backtrace
        .frames()
        .iter()
        .filter(|frame| {
            frame.module().get_export("cm32p2_realloc").is_some()
                && frame.module().get_export("cm32p2||step").is_some()
        })
        .map(|frame| frame.func_index())
        .collect();
    let realloc_entered = realloc_index.map(|index| target_indices.contains(&index));
    let step_entered = step_index.map(|index| target_indices.contains(&index));
    let status = if realloc_index.is_some() && step_index.is_some() {
        "exact_target_frame_indices"
    } else {
        "missing_target_export_index"
    };
    (
        realloc_entered.map(Value::from).unwrap_or(Value::Null),
        step_entered.map(Value::from).unwrap_or(Value::Null),
        json!(frames),
        json!(status),
    )
}

pub fn invoke_prepared(
    runtime: &HostRuntime,
    prepared: &PreparedLoad,
    input_bytes: &[u8],
) -> Value {
    let mut report = prepared.report.clone();
    if prepared.decode_mode == DecodeMode::RawTestOnly {
        report["execution"] = json!({
            "requested": true,
            "performed": false,
            "blocked_reason": "raw_test_only_never_instantiates"
        });
        report["call"]["kind"] = json!("not_called");
        return report;
    }
    let state = StoreState {
        limits: StoreLimitsBuilder::new()
            .memory_size(STORE_MEMORY_BYTES)
            .table_elements(STORE_TABLE_ELEMENTS)
            .build(),
    };
    let mut store = Store::new(&runtime.engine, state);
    store.limiter(|state| &mut state.limits);
    report["lifecycle"]["store_created"] = json!(true);
    let lifecycle_id = LIFECYCLE_COUNTER.fetch_add(1, Ordering::SeqCst);
    report["lifecycle"]["store_id"] = json!(format!("store-p{}-{}", runtime.pid, lifecycle_id));
    if let Err(e) = store.set_fuel(FUEL_LIMIT) {
        report["stage"] = json!({"name":"store_create","outcome":"rejected","class":"store_configure_error","error_sha256":sha256_hex(e.to_string().as_bytes())});
        return report;
    }
    let linker = Linker::<StoreState>::new(&runtime.engine);
    let instance = match linker.instantiate(&mut store, &prepared.component) {
        Ok(instance) => instance,
        Err(e) => {
            report["stage"] = json!({"name":"instance_create","outcome":"rejected","class":"instantiation_error","error_sha256":sha256_hex(e.to_string().as_bytes()),"error_preview":bounded_preview(&e.to_string(),160)});
            report["call"]["trap_variant"] = json!(trap_variant(&e));
            return report;
        }
    };
    report["lifecycle"]["instance_created"] = json!(true);
    report["lifecycle"]["instance_id"] =
        json!(format!("instance-p{}-{}", runtime.pid, lifecycle_id));
    let func = match instance
        .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
    {
        Ok(func) => func,
        Err(e) => {
            report["stage"] = json!({"name":"step_export_bind","outcome":"rejected","class":"typed_binding_error","error_sha256":sha256_hex(e.to_string().as_bytes()),"error_preview":bounded_preview(&e.to_string(),160)});
            return report;
        }
    };
    report["lifecycle"]["step_export_bound"] = json!(true);
    report["lifecycle"]["guest_entered"] = json!(true);
    match func.call(&mut store, (input_bytes.to_vec(),)) {
        Ok((Ok(output),)) => {
            let fuel_consumed = FUEL_LIMIT.saturating_sub(store.get_fuel().unwrap_or(FUEL_LIMIT));
            let (output_ref, output_hex, output_truncated) = inline_output_evidence(&output);
            report["call"] = json!({"kind":"ok","output_sha256":sha256_hex(&output),"output_len":output.len(),"output_bytes_ref":output_ref,"output_hex":output_hex,"output_hex_truncated":output_truncated,"error_sha256":null,"trap_variant":null,"fuel_consumed":fuel_consumed,"fuel_calibration_threshold":FUEL_LIMIT/10,"fuel_calibration_status":if fuel_consumed <= FUEL_LIMIT/10 { "pass" } else { "fail" },"canonical_realloc_entered":null,"step_entered":null});
            report["stage"] = json!({"name":"guest_call","outcome":"accepted","class":null,"observed_abi_sha256":null});
        }
        Ok((Err(guest_error),)) => {
            let fuel_consumed = FUEL_LIMIT.saturating_sub(store.get_fuel().unwrap_or(FUEL_LIMIT));
            report["call"] = json!({"kind":"guest_err","output_sha256":null,"output_len":null,"output_bytes_ref":null,"error_sha256":sha256_hex(guest_error.as_bytes()),"error_preview":bounded_preview(&guest_error,160),"trap_variant":null,"fuel_consumed":fuel_consumed,"fuel_calibration_threshold":FUEL_LIMIT/10,"fuel_calibration_status":if fuel_consumed <= FUEL_LIMIT/10 { "pass" } else { "fail" },"canonical_realloc_entered":null,"step_entered":null});
            report["stage"] = json!({"name":"guest_call","outcome":"accepted","class":null,"observed_abi_sha256":null});
        }
        Err(e) => {
            let variant = trap_variant(&e);
            let fuel_consumed = FUEL_LIMIT.saturating_sub(store.get_fuel().unwrap_or(FUEL_LIMIT));
            let (realloc_entered, step_entered, trap_frames, frame_derivation) =
                trap_frame_evidence(&e, prepared.inspection.as_ref());
            report["call"] = json!({"kind":"trap","output_sha256":null,"output_len":null,"output_bytes_ref":null,"error_sha256":sha256_hex(e.to_string().as_bytes()),"error_preview":bounded_preview(&e.to_string(),160),"trap_variant":variant,"fuel_consumed":fuel_consumed,"fuel_calibration_threshold":FUEL_LIMIT/10,"fuel_calibration_status":"not_applicable_trapped","canonical_realloc_entered":realloc_entered,"step_entered":step_entered});
            report["lifecycle"]["canonical_realloc_entered"] = realloc_entered;
            report["lifecycle"]["step_entered"] = step_entered;
            report["lifecycle"]["trap_frames"] = trap_frames.clone();
            report["lifecycle"]["trap_frames_sha256"] =
                json!(crate::util::canonical_sha256(&trap_frames));
            report["lifecycle"]["trap_frame_derivation"] = frame_derivation;
            report["stage"] = json!({"name":"guest_call","outcome":"accepted","class":null,"observed_abi_sha256":null});
        }
    }
    report["engine"] = runtime.engine_json();
    report
}
