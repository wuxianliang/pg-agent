//! Test-owned C2 tool/resource approved-source construction.
//!
//! Every mutable artifact used here is created in a private temporary directory
//! at runtime.  No tracked fixture file, network, live provider, or real PG is
//! part of this module.
#![allow(dead_code)]

use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;

use pg_agent_pump::canonical::{CompactValue, PythonPolicy, PythonValue};
use pg_agent_pump::journal::HostJournal;
use pg_agent_pump::registry::{ApprovalOrigin, ApprovedSource, InstallKey, Registry, sha256_hex};
use serde_json::{Value, json};

pub const OWNER: &str = "c2-toollease-owner";
pub const SCOPE: &str = "00000000-0000-0000-0000-000000000001";
pub const RUN: &str = "00000000-0000-0000-0000-0000000000f1";
pub const PARENT_EFFECT: &str = "00000000-0000-0000-0000-0000000000e0";
pub const PROVIDER_TOOL_CALL: &str = "provider-tool-call-c2";
pub const TOOL_KEY: &str = "c2.fixture";
pub const TIMEOUT_MS: i64 = 5000;

pub struct TempDir(PathBuf);

impl TempDir {
    pub fn new(label: &str) -> Self {
        Self(crate::support::scratch("toollease", label))
    }

    pub fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

pub fn write_private(path: &Path, bytes: &[u8], mode: u32) {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .expect("c2 fixture write must be O_EXCL");
    file.write_all(bytes).expect("c2 fixture write");
    drop(file);
    fs::set_permissions(path, fs::Permissions::from_mode(mode)).expect("c2 fixture mode");
}

pub fn sha256_file(path: &Path) -> String {
    let mut file = fs::File::open(path).expect("c2 fixture hash open");
    let mut hasher = sha2::Sha256::default();
    let mut buffer = [0u8; 65536];
    loop {
        let count = file.read(&mut buffer).expect("c2 fixture hash read");
        if count == 0 {
            break;
        }
        use sha2::Digest;
        hasher.update(&buffer[..count]);
    }
    use sha2::Digest;
    hasher
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

pub fn hex_encode(raw: &[u8]) -> String {
    raw.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub fn py_json(value: &Value) -> PythonValue {
    PythonValue::parse_utf8(
        &serde_json::to_vec(value).expect("c2 fixture json encode"),
        PythonPolicy::default(),
    )
    .expect("c2 fixture Python JSON parse")
}

pub fn canonical_json_bytes(value: &Value) -> Vec<u8> {
    py_json(value)
        .canonical_bytes()
        .expect("c2 fixture canonical bytes")
}

pub fn legacy_pg_bytes(value: &Value) -> Vec<u8> {
    py_json(value)
        .legacy_pg_bytes()
        .expect("c2 fixture legacy pg bytes")
}

pub fn request_digest(request: &Value) -> String {
    sha256_hex(&canonical_json_bytes(request))
}

fn rustc_path() -> PathBuf {
    if let Ok(path) = std::env::var("V25_B3_RUSTC") {
        return PathBuf::from(path);
    }
    let pinned =
        PathBuf::from("/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc");
    assert!(pinned.is_file(), "pinned rustc must exist");
    pinned
}

pub fn compile_rust(source: &Path, output: &Path) {
    let result = Command::new(rustc_path())
        .arg("--edition=2024")
        .arg("-C")
        .arg("opt-level=2")
        .arg("-o")
        .arg(output)
        .arg(source)
        .output()
        .expect("c2 fixture rustc spawn");
    assert!(
        result.status.success(),
        "rustc failed for {}: {}",
        source.display(),
        String::from_utf8_lossy(&result.stderr)
    );
    fs::set_permissions(output, fs::Permissions::from_mode(0o700))
        .expect("c2 fixture executable mode");
}

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .expect("workspace root")
        .to_path_buf()
}

fn compile_launcher(dir: &Path, label: &str) -> PathBuf {
    let launcher_source = root().join("v25/rust/crates/backend-launcher/src/main.rs");
    let launcher = dir.join(format!("{label}-runtime"));
    compile_rust(&launcher_source, &launcher);
    launcher
}

pub fn artifact_mode(language: &str) -> &'static str {
    match language {
        "python" | "javascript" | "typescript" => "script",
        "go" | "rust" | "swift" => "executable",
        other => panic!("unsupported c2 fixture language {other}"),
    }
}

pub fn declaration_value(language: &str, mode: &str, runtime_digest: &str) -> Value {
    json!({
        "adapter":"v25.line-json",
        "artifact_mode":mode,
        "bundle_policy":"single-file-v1",
        "language":language,
        "protocol":"v24.line-json.v2",
        "runtime_digest":runtime_digest,
        "version":1
    })
}

pub fn declaration_digest(language: &str, mode: &str, runtime_digest: &str) -> String {
    let canonical = canonical_json_bytes(&declaration_value(language, mode, runtime_digest));
    let compact = CompactValue::parse(&canonical)
        .and_then(|value| value.canonical_bytes())
        .expect("c2 fixture compact declaration");
    sha256_hex(&compact)
}

fn python_artifact_source(marker: &Path) -> String {
    let marker_literal = serde_json::to_string(&marker.to_string_lossy()).expect("marker json");
    format!(
        r##"import json
import sys

MARKER = {marker_literal}
raw = sys.stdin.read()
with open(MARKER, "w", encoding="utf-8") as marker:
    marker.write("spawned\n" + raw)
try:
    request = json.loads(raw)
except Exception:
    request = {{}}
operation = request.get("operation")
if request.get("v") == 1:
    inner = {{"status":"ok","output":{{"echo":"script"}},"usage":{{"wall_ms":0}}}}
    frame = {{"ok": True, "result": json.dumps(inner, separators=(",", ":"))}}
elif operation == "invoke":
    frame = {{"ok": True, "v": 2, "result": {{"value": {{"status":"ok","output":{{"echo":"script"}},"usage":{{"wall_ms":0}}}}}}}}
elif operation == "prepare":
    frame = {{"ok": True, "v": 2, "result": {{"prepared": True}}}}
elif operation == "release":
    frame = {{"ok": True, "v": 2, "result": {{"released": True}}}}
elif operation == "inspect":
    target = request.get("args", {{}}).get("target")
    observed = "known" if target == "known" else "absent" if target == "absent" else "other"
    frame = {{"ok": True, "v": 2, "result": {{"observed": observed}}}}
else:
    frame = {{"ok": True, "v": 2, "result": {{"prepared": True}}}}
sys.stdout.write(json.dumps(frame, separators=(",", ":")) + "\n")
"##
    )
}

fn rust_artifact_source(marker: &Path) -> String {
    let marker_literal = format!("{:?}", marker.to_string_lossy().into_owned());
    format!(
        r##"use std::io::Read;

fn json_escape(raw: &str) -> String {{
    raw.replace('\\', "\\\\").replace('"', "\\\"")
}}

fn main() {{
    let marker = {marker_literal};
    let mut raw = String::new();
    std::io::stdin().read_to_string(&mut raw).expect("fixture stdin");
    std::fs::write(marker, format!("spawned\n{{}}", raw)).expect("fixture marker");
    let compact: String = raw.chars().filter(|ch| !ch.is_whitespace()).collect();
    let frame = if compact.contains("\"v\":1") {{
        let inner = "{{\"status\":\"ok\",\"output\":{{\"echo\":\"executable\"}},\"usage\":{{\"wall_ms\":0}}}}";
        {{
            let mut frame = "{{\"ok\":true,\"result\":\"".to_owned();
            frame.push_str(&json_escape(inner));
            frame.push_str("\"}}");
            frame
        }}
    }} else if compact.contains("\"operation\":\"invoke\"") {{
        "{{\"ok\":true,\"v\":2,\"result\":{{\"value\":{{\"status\":\"ok\",\"output\":{{\"echo\":\"executable\"}},\"usage\":{{\"wall_ms\":0}}}}}}}}".to_owned()
    }} else if compact.contains("\"operation\":\"prepare\"") {{
        "{{\"ok\":true,\"v\":2,\"result\":{{\"prepared\":true}}}}".to_owned()
    }} else if compact.contains("\"operation\":\"release\"") {{
        "{{\"ok\":true,\"v\":2,\"result\":{{\"released\":true}}}}".to_owned()
    }} else if compact.contains("\"operation\":\"inspect\"") {{
        let observed = if compact.contains("\"target\":\"known\"") {{
            "known"
        }} else if compact.contains("\"target\":\"absent\"") {{
            "absent"
        }} else {{
            "other"
        }};
        {{
            let mut frame = "{{\"ok\":true,\"v\":2,\"result\":{{\"observed\":\"".to_owned();
            frame.push_str(observed);
            frame.push_str("\"}}}}");
            frame
        }}
    }} else {{
        "{{\"ok\":true,\"v\":2,\"result\":{{\"prepared\":true}}}}".to_owned()
    }};
    println!("{{}}", frame);
}}
"##
    )
}

pub struct ProcessArtifacts {
    pub runtime: PathBuf,
    pub artifact: PathBuf,
    pub marker: PathBuf,
    pub runtime_digest: String,
    pub artifact_digest: String,
}

pub fn create_script_artifacts(dir: &Path, label: &str) -> ProcessArtifacts {
    let runtime = dir.join("python3");
    let runtime_bytes = fs::read("/usr/bin/python3").expect("python3 runtime bytes");
    write_private(&runtime, &runtime_bytes, 0o700);
    let artifact = dir.join(format!("{label}-artifact.py"));
    let marker = dir.join(format!("{label}.marker"));
    write_private(&artifact, python_artifact_source(&marker).as_bytes(), 0o600);
    ProcessArtifacts {
        runtime_digest: sha256_file(&runtime),
        artifact_digest: sha256_file(&artifact),
        runtime,
        artifact,
        marker,
    }
}

pub fn create_executable_artifacts(dir: &Path, label: &str) -> ProcessArtifacts {
    let runtime = compile_launcher(dir, label);
    let artifact_source = dir.join(format!("{label}-artifact.rs"));
    let artifact = dir.join(format!("{label}-artifact"));
    let marker = dir.join(format!("{label}.marker"));
    write_private(
        &artifact_source,
        rust_artifact_source(&marker).as_bytes(),
        0o600,
    );
    compile_rust(&artifact_source, &artifact);
    ProcessArtifacts {
        runtime_digest: sha256_file(&runtime),
        artifact_digest: sha256_file(&artifact),
        runtime,
        artifact,
        marker,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EntryProtocol {
    V1Adapter,
    V2Plugin,
}

pub struct ApprovedFixture {
    pub root: TempDir,
    pub language: String,
    pub mode: &'static str,
    pub protocol: EntryProtocol,
    pub artifacts: ProcessArtifacts,
    pub adapter_digest: String,
    pub descriptor: Value,
    pub descriptor_digest: String,
    pub identity: String,
    pub version: String,
    pub manifest_digest: String,
    pub install_id: String,
    pub pin_id: String,
    pub adapter_id: String,
    pub tool_key: String,
    pub revision: String,
    pub source: ApprovedSource,
}

impl ApprovedFixture {
    pub fn install_key(&self) -> InstallKey {
        InstallKey::new(
            &self.identity,
            &self.version,
            &self.manifest_digest,
            &self.artifacts.artifact_digest,
            &self.adapter_digest,
        )
        .expect("c2 fixture install key")
    }

    pub fn registry(&self) -> Registry {
        Registry::initial(self.source.clone()).expect("c2 fixture registry")
    }

    pub fn cwd_string(&self) -> String {
        self.root.path().to_string_lossy().into_owned()
    }

    pub fn pins_page(&self) -> String {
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

    pub fn installs_page(&self) -> String {
        installs_page_for(
            &self.install_id,
            &self.identity,
            &self.version,
            &self.manifest_digest,
            &self.artifacts.artifact_digest,
            &self.adapter_digest,
        )
    }

    pub fn tool_request(&self) -> Value {
        json!({"key":self.tool_key,"args":{}})
    }
}

pub fn installs_page_for(
    install_id: &str,
    identity: &str,
    version: &str,
    manifest_digest: &str,
    artifact_digest: &str,
    adapter_digest: &str,
) -> String {
    json!({
        "v":1,
        "items":[{
            "install_id":install_id,
            "identity":identity,
            "version":version,
            "manifest_digest":manifest_digest,
            "artifact_digest":artifact_digest,
            "adapter_digest":adapter_digest
        }],
        "limit":64,
        "has_more":false,
        "next_cursor":null
    })
    .to_string()
}

pub fn empty_installs_page() -> String {
    json!({"v":1,"items":[],"limit":64,"has_more":false,"next_cursor":null}).to_string()
}

fn descriptor_v1(description: &str) -> (Value, String, String) {
    let parameters = json!({"type":"object","properties":{}});
    let descriptor = json!({
        "tool":{"description":description,"parameters":parameters.clone()},
        "v":1
    });
    let digest = sha256_hex(&legacy_pg_bytes(&descriptor));
    (
        descriptor,
        digest,
        hex_encode(&canonical_json_bytes(&parameters)),
    )
}

fn descriptor_v2(description: &str, key: &str) -> (Value, String, String, String) {
    let output_schema = json!({"additionalProperties":true,"type":"object"});
    let descriptor = json!({
        "v":2,
        "tool":{
            "annotations":{"destructive":false,"idempotent":true,"open_world":false,"read_only":true},
            "concurrency":"parallel",
            "description":description,
            "key":key,
            "limits":{
                "max_args_bytes":16384,
                "max_content_bytes":41984,
                "max_meta_bytes":4096,
                "max_value_bytes":40960,
                "timeout_ms":TIMEOUT_MS
            },
            "output_schema":output_schema,
            "parameters":{"additionalProperties":false,"properties":{},"type":"object"},
            "render":{
                "digest":"30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011",
                "id":"v24.text.plain",
                "version":1
            },
            "replay_class":"read_only"
        }
    });
    let raw = serde_json::to_vec(&descriptor).expect("v2 descriptor encode");
    let digest = sha256_hex(&legacy_pg_bytes(&descriptor));
    (
        descriptor,
        digest,
        hex_encode(&raw),
        hex_encode(&serde_json::to_vec(&output_schema).expect("output schema encode")),
    )
}

pub fn capture_fixture_with_mode(
    label: &str,
    language: &str,
    protocol: EntryProtocol,
    declaration_mode_override: Option<&str>,
) -> ApprovedFixture {
    let root = TempDir::new(label);
    let natural_mode = artifact_mode(language);
    let artifacts = if natural_mode == "script" {
        create_script_artifacts(root.path(), label)
    } else {
        create_executable_artifacts(root.path(), label)
    };
    let declaration_mode = declaration_mode_override.unwrap_or(natural_mode);
    let adapter_digest = declaration_digest(language, declaration_mode, &artifacts.runtime_digest);
    let identity = format!("c2.{label}.install");
    let version = "1".to_owned();
    let manifest_digest = sha256_hex(format!("c2-fixture-manifest-{label}").as_bytes());
    let install_id = "00000000-0000-0000-0000-0000000000b1".to_owned();
    let pin_id = "00000000-0000-0000-0000-0000000000c1".to_owned();
    let adapter_id = format!("c2-{label}-adapter");
    let tool_key = TOOL_KEY.to_owned();
    let cwd = root.path().to_string_lossy().into_owned();
    let argv = json!([
        artifacts.runtime.to_string_lossy(),
        artifacts.artifact.to_string_lossy()
    ]);
    match protocol {
        EntryProtocol::V1Adapter => {
            let description = format!("c2 {label} v1 fixture");
            let (descriptor, descriptor_digest, parameters_hex) = descriptor_v1(&description);
            let entry = json!({
                "adapter_digest":adapter_digest,
                "adapter_id":adapter_id,
                "argv":argv,
                "artifact_digest":artifacts.artifact_digest,
                "cwd":cwd,
                "description":description,
                "descriptor_digest":descriptor_digest,
                "entry_kind":"ApprovedAdapter",
                "environment_allowlist":[],
                "identity":identity,
                "language":language,
                "manifest_digest":manifest_digest,
                "parameters_hex":parameters_hex,
                "stderr_limit":16384,
                "stdout_limit":65536,
                "timeout_ms":TIMEOUT_MS,
                "tool_key":tool_key,
                "version":version
            });
            return capture_fixture_finish(
                root,
                language,
                natural_mode,
                protocol,
                artifacts,
                adapter_digest,
                descriptor,
                descriptor_digest,
                identity,
                version,
                manifest_digest,
                install_id,
                pin_id,
                adapter_id,
                tool_key,
                entry,
                declaration_mode,
                label,
            );
        }
        EntryProtocol::V2Plugin => {
            let description = format!("c2 {label} v2 fixture");
            let (descriptor, descriptor_digest, descriptor_hex, output_schema_hex) =
                descriptor_v2(&description, &tool_key);
            let descriptor_for_entry = descriptor.clone();
            let entry = json!({
                "adapter_digest":adapter_digest,
                "adapter_id":adapter_id,
                "argv":argv,
                "artifact_digest":artifacts.artifact_digest,
                "cwd":cwd,
                "entry_kind":"ApprovedPlugin",
                "environment_allowlist":[],
                "identity":identity,
                "language":language,
                "manifest_digest":manifest_digest,
                "protocol":2,
                "stderr_limit":16384,
                "stdout_limit":65536,
                "timeout_cap_ms":TIMEOUT_MS,
                "timeout_ms":TIMEOUT_MS,
                "tools":[{
                    "descriptor_digest":descriptor_digest,
                    "descriptor_hex":descriptor_hex,
                    "key":tool_key,
                    "output_schema_hex":output_schema_hex,
                    "render":{
                        "digest":"30ff1803fc2a2ec0f375da475a08f23c99e83e0ddf8c32502c26bc82a026a011",
                        "id":"v24.text.plain",
                        "version":1
                    },
                    "timeout_ms":TIMEOUT_MS
                }],
                "version":version,
                "workspace_root":cwd
            });
            return capture_fixture_finish(
                root,
                language,
                natural_mode,
                protocol,
                artifacts,
                adapter_digest,
                descriptor_for_entry,
                descriptor_digest,
                identity,
                version,
                manifest_digest,
                install_id,
                pin_id,
                adapter_id,
                tool_key,
                entry,
                declaration_mode,
                label,
            );
        }
    };
}

#[allow(clippy::too_many_arguments)]
fn capture_fixture_finish(
    root: TempDir,
    language: &str,
    natural_mode: &'static str,
    protocol: EntryProtocol,
    artifacts: ProcessArtifacts,
    adapter_digest: String,
    descriptor: Value,
    descriptor_digest: String,
    identity: String,
    version: String,
    manifest_digest: String,
    install_id: String,
    pin_id: String,
    adapter_id: String,
    tool_key: String,
    entry: Value,
    declaration_mode: &str,
    label: &str,
) -> ApprovedFixture {
    let revision = format!("c2-tool-fixture-{label}");
    let declaration = declaration_value(language, declaration_mode, &artifacts.runtime_digest);
    let document = json!({
        "entries":[{
            "entry":entry,
            "execution":{
                "declaration":declaration,
                "runtime_digest":artifacts.runtime_digest
            }
        }],
        "revision":revision,
        "v":1
    });
    let raw = canonical_json_bytes(&document);
    let digest = sha256_hex(&raw);
    let source = ApprovedSource::capture(raw, &digest, &revision, ApprovalOrigin::Bootstrap)
        .expect("c2 fixture approved source");
    if declaration_mode == natural_mode {
        Registry::initial(source.clone()).expect("c2 fixture registry validation");
    }
    ApprovedFixture {
        root,
        language: language.to_owned(),
        mode: natural_mode,
        protocol,
        artifacts,
        adapter_digest,
        descriptor,
        descriptor_digest,
        identity,
        version,
        manifest_digest,
        install_id,
        pin_id,
        adapter_id,
        tool_key,
        revision,
        source,
    }
}

pub fn capture_fixture(label: &str, language: &str, protocol: EntryProtocol) -> ApprovedFixture {
    capture_fixture_with_mode(label, language, protocol, None)
}

pub fn seed_parent_finish(journal: &Path, owner: &str) {
    let request = json!({
        "cause":"start",
        "input":{"messages":[{"role":"user","content":"seed c2 tool parent"}]},
        "reserve":{"tokens":10000}
    });
    let claim = json!({"attempt":1,"fence":1,"owner":owner});
    let result = json!({
        "final":{"text":"seeded parent finish"},
        "usage":{"tokens":5,"wall_ms":0}
    });
    let outcome = json!({
        "v":1,
        "class":"success",
        "claim":claim,
        "body":{"kind":"model_call","result":result}
    });
    let payload = json!({
        "kind":"model_call",
        "request":request,
        "claim":claim,
        "outcome":outcome,
        "http_status":200,
        "raw_response_base64":"",
        "wall_ms":0,
        "mapping":result,
        "assistant_message":null,
        "tool_calls":[{"provider_id":PROVIDER_TOOL_CALL}],
        "reason":null
    });
    let digest = request_digest(&request);
    let mut seeded = HostJournal::open(journal).expect("c2 parent seed open");
    seeded
        .append(
            "dispatch_finished",
            PARENT_EFFECT,
            &digest,
            &py_json(&payload),
            Some(RUN),
            Some(&py_json(&claim)),
        )
        .expect("c2 parent seed append");
    seeded.close().expect("c2 parent seed close");
}
