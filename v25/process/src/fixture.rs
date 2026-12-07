//! Offline fixture materialization helpers used only by tests/conformance.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use v25_core::digest::input_bytes_sha256_hex;
use v25_core::strict_json::{JsonObject, JsonValue, SafeInteger};
use v25_core::types::{ArtifactMode, ArtifactRef, BoundaryReceipt, ExecutionRecord, RetryPolicy};

use crate::artifact::{artifact_digest, build_runtime_identity};
use crate::descriptor::{ArgType, ArgsSchema, ProcessDescriptorV1, ProcessLimits};

pub const FIXTURE_BACKEND_SOURCE: &str = include_str!("../fixtures/invoke_fixture.py");

static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

pub struct FixtureLayout {
    root: PathBuf,
    pub cwd: String,
    pub argv0: String,
    pub artifact_path: String,
    pub descriptor: ProcessDescriptorV1,
    pub artifact_ref: ArtifactRef,
}

impl FixtureLayout {
    pub fn root(&self) -> &Path {
        &self.root
    }
}

impl Drop for FixtureLayout {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.root);
    }
}

pub fn python_interpreter() -> Option<String> {
    for candidate in [
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/usr/bin/python3",
    ] {
        if fs::metadata(candidate).is_ok() {
            let canonical = fs::canonicalize(candidate).ok()?;
            return canonical.to_str().map(str::to_owned);
        }
    }
    None
}

pub fn materialize_fixture() -> Result<FixtureLayout, String> {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|err| err.to_string())?
        .as_nanos();
    let root = std::env::temp_dir().join(format!(
        "v25-process-fixture-{}-{nanos}-{}",
        std::process::id(),
        NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir(&root).map_err(|err| format!("create fixture tempdir: {err}"))?;
    let root = fs::canonicalize(root).map_err(|err| format!("canonicalize tempdir: {err}"))?;
    let artifact = root.join("invoke_fixture.py");
    fs::write(&artifact, FIXTURE_BACKEND_SOURCE).map_err(|err| format!("write fixture: {err}"))?;
    let cwd_path = root.join("cwd");
    fs::create_dir(&cwd_path).map_err(|err| format!("create fixture cwd: {err}"))?;
    let artifact_path = fs::canonicalize(&artifact)
        .map_err(|err| format!("canonicalize fixture: {err}"))?
        .to_string_lossy()
        .into_owned();
    let argv0 = python_interpreter().ok_or("no absolute python3 interpreter found")?;
    let cwd = fs::canonicalize(&cwd_path)
        .map_err(|err| format!("canonicalize fixture cwd: {err}"))?
        .to_string_lossy()
        .into_owned();
    let env = BTreeMap::from([
        ("LANG".to_owned(), "C".to_owned()),
        ("PYTHONIOENCODING".to_owned(), "utf-8".to_owned()),
    ]);
    let args_schema = ArgsSchema::new(
        vec!["input".to_owned()],
        BTreeMap::from([("input".to_owned(), ArgType::Any)]),
    )
    .map_err(|err| err.to_string())?;
    let descriptor = ProcessDescriptorV1::new(
        ArtifactMode::Script,
        "e2-fixture-approval",
        "fixture.invoke",
        &argv0,
        &artifact_path,
        &cwd,
        env,
        ProcessLimits {
            timeout_ms: 350,
            stdout_bytes: 64 * 1024,
            stderr_bytes: 16 * 1024,
            max_action_deadline_ms: 300,
            cleanup_margin_ms: 300,
        },
        args_schema,
    )
    .map_err(|err| err.to_string())?;
    let artifact_bytes = fs::read(&artifact).map_err(|err| format!("read fixture: {err}"))?;
    let artifact_digest = artifact_digest(&artifact_bytes);
    let runtime =
        build_runtime_identity(&argv0, ArtifactMode::Script).map_err(|err| err.to_string())?;
    let artifact_ref = ArtifactRef::new(
        artifact_digest,
        ArtifactMode::Script,
        runtime.runtime_digest(),
        "e2-fixture-approval",
        descriptor.descriptor_digest(),
    )
    .map_err(|err| format!("artifact ref: {err}"))?;
    Ok(FixtureLayout {
        root,
        cwd,
        argv0,
        artifact_path,
        descriptor,
        artifact_ref,
    })
}

pub fn input_case(case: &str) -> JsonObject {
    JsonObject::from([(
        "input".to_owned(),
        JsonValue::Object(JsonObject::from([(
            "case".to_owned(),
            JsonValue::String(case.to_owned()),
        )])),
    )])
}

pub fn input_case_with_params(case: &str, params: JsonObject) -> JsonObject {
    JsonObject::from([(
        "input".to_owned(),
        JsonValue::Object(JsonObject::from([
            ("case".to_owned(), JsonValue::String(case.to_owned())),
            ("params".to_owned(), JsonValue::Object(params)),
        ])),
    )])
}

pub fn integer(value: u64) -> JsonValue {
    JsonValue::Integer(
        SafeInteger::new(i64::try_from(value).expect("small safe integer"))
            .expect("small safe integer"),
    )
}

pub fn record_and_boundary(
    layout: &FixtureLayout,
    execution_id: &str,
    input_bytes: &[u8],
) -> (ExecutionRecord, BoundaryReceipt) {
    let record = ExecutionRecord::new(
        execution_id,
        1,
        format!("idem-{execution_id}"),
        "fence-e2",
        "owner-e2",
        layout.artifact_ref.clone(),
        input_bytes_sha256_hex(input_bytes),
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    )
    .expect("fixture execution record");
    let boundary = BoundaryReceipt {
        boundary_id: format!("boundary-{execution_id}"),
        execution_id: execution_id.to_owned(),
        attempt: 1,
        ticket_digest: record.ticket_digest_hex(),
        fence: "fence-e2".to_owned(),
        committed_at_ms: 1,
        authorization_expiry_ms: 1u64
            .saturating_add(layout.descriptor.limits().max_action_deadline_ms),
    };
    (record, boundary)
}
