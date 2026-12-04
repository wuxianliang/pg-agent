//! Native B3 registry/preflight/launcher invariants.  These tests use only
//! temporary fake artifacts; they perform no network, database, provider, or
//! private-draft access.

use pg_agent_pump::canonical::{CompactValue, PythonPolicy, PythonValue};
use pg_agent_pump::preflight::{FinalGate, prepare_execution, spawn_prepared};
use pg_agent_pump::process_io::{ProcessCompletion, ProcessFacts, ProcessSpec};
use pg_agent_pump::registry::{
    ApprovalSnapshot, ApprovedAdapter, ApprovedAdapterSpec, InstallKey,
    LEGACY_NODE_DECLARATION_JSON, LEGACY_NODE_DECLARATION_SHA256, RegistryEntry, RegistryRevision,
    load_approval_snapshot, sha256_hex,
};
use serde_json::{Value as J, json};
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::{CString, c_void};
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{MetadataExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

#[test]
fn legacy_node_declaration_bytes_and_digest_are_frozen() {
    assert_eq!(LEGACY_NODE_DECLARATION_JSON.len(), 87);
    assert_eq!(
        sha256_hex(LEGACY_NODE_DECLARATION_JSON.as_bytes()),
        LEGACY_NODE_DECLARATION_SHA256
    );
    assert_eq!(
        LEGACY_NODE_DECLARATION_SHA256,
        "06451360abe502b96b23115973a5797af50954909a9555a8d4e0a0a9fd9a60ec"
    );
}

static TEMP_SEQ: AtomicU64 = AtomicU64::new(0);

struct TempDir(PathBuf);
impl TempDir {
    fn new(label: &str) -> Self {
        let path = std::env::temp_dir().join(format!(
            "pgb3s3-{}-{}-{}",
            std::process::id(),
            label,
            TEMP_SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).expect("create unique private temp dir");
        fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
        Self(path)
    }
    fn path(&self) -> &Path {
        &self.0
    }
}
impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .unwrap()
        .to_path_buf()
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

fn write_private(path: &Path, bytes: &[u8], mode: u32) {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .expect("O_EXCL test write");
    file.write_all(bytes).unwrap();
    drop(file);
    fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
}

fn sha256_file(path: &Path) -> String {
    let mut file = fs::File::open(path).expect("hash input");
    let mut hasher = sha2::Sha256::default();
    let mut buffer = [0_u8; 65536];
    loop {
        let count = file.read(&mut buffer).unwrap();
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

fn compile_rust(source: &Path, output: &Path) {
    let result = Command::new(rustc_path())
        .arg("--edition=2024")
        .arg("-C")
        .arg("opt-level=2")
        .arg("-o")
        .arg(output)
        .arg(source)
        .output()
        .expect("rustc spawn");
    assert!(
        result.status.success(),
        "rustc failed for {}: {}",
        source.display(),
        String::from_utf8_lossy(&result.stderr)
    );
    fs::set_permissions(output, fs::Permissions::from_mode(0o700)).unwrap();
}

fn compile_source(dir: &Path, name: &str, text: &str) -> PathBuf {
    let source = dir.join(format!("{name}.rs"));
    let output = dir.join(name);
    write_private(&source, text.as_bytes(), 0o600);
    compile_rust(&source, &output);
    output
}

fn declaration_digest(language: &str, mode: &str, runtime_digest: &str) -> String {
    let raw = format!(
        "{{\"adapter\":\"v25.line-json\",\"artifact_mode\":\"{mode}\",\"bundle_policy\":\"single-file-v1\",\"language\":\"{language}\",\"protocol\":\"v24.line-json.v2\",\"runtime_digest\":\"{runtime_digest}\",\"version\":1}}"
    );
    let python = PythonValue::parse_utf8(raw.as_bytes(), PythonPolicy::default()).unwrap();
    let canonical = python.canonical_bytes().unwrap();
    let compact = CompactValue::parse(&canonical)
        .unwrap()
        .canonical_bytes()
        .unwrap();
    sha256_hex(&compact)
}

fn descriptor_source() -> (Vec<u8>, String) {
    let raw =
        br#"{"v":1,"tool":{"description":"b3 preflight fixture","parameters":{"type":"object"}}}"#
            .to_vec();
    let python = PythonValue::parse_utf8(&raw, PythonPolicy::default()).unwrap();
    let helper = python.legacy_pg_bytes().unwrap();
    let digest = sha256_hex(&helper);
    (raw, digest)
}

fn zeros64() -> String {
    "0".repeat(64)
}

fn adapter_entry(
    language: &str,
    runtime: &Path,
    artifact: &Path,
    cwd: &Path,
    artifact_digest: &str,
    adapter_digest: &str,
    allowlist: Vec<String>,
    timeout_ms: u64,
) -> RegistryEntry {
    let install = InstallKey::new(
        "b3-install",
        "1",
        &zeros64(),
        artifact_digest,
        adapter_digest,
    )
    .unwrap();
    let (descriptor_source, descriptor_digest) = descriptor_source();
    let adapter = ApprovedAdapter::new_checked(ApprovedAdapterSpec {
        adapter_id: "b3-adapter".into(),
        language: language.into(),
        install,
        descriptor_source,
        descriptor_digest,
        argv: [
            runtime.to_string_lossy().into_owned(),
            artifact.to_string_lossy().into_owned(),
        ],
        cwd: cwd.to_string_lossy().into_owned(),
        environment_allowlist: allowlist,
        tool_key: "b3.fixture".into(),
        timeout_ms,
        stdout_limit: 65536,
        stderr_limit: 16384,
    })
    .expect("approved adapter fixture");
    RegistryEntry::Adapter(adapter)
}

fn allow_gate() -> FinalGate {
    Box::new(|_| Ok(()))
}

fn block_on<T>(future: impl std::future::Future<Output = T>) -> T {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap()
        .block_on(future)
}

fn write_json_evidence(var: &str, value: J) {
    let Ok(path) = std::env::var(var) else { return };
    let path = PathBuf::from(path);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)
        .expect("evidence output must be O_EXCL");
    serde_json::to_writer_pretty(&mut file, &value).unwrap();
    file.write_all(b"\n").unwrap();
    drop(file);
    fs::set_permissions(path, fs::Permissions::from_mode(0o600)).unwrap();
}

const SLEEPER_ARTIFACT: &str = r#"
use std::os::unix::ffi::OsStrExt;
fn main() {
    let marker = std::path::PathBuf::from(MARKER_LITERAL);
    std::fs::write(marker, b"started").unwrap();
    let args: Vec<String> = std::env::args_os().map(|v| String::from_utf8_lossy(v.as_bytes()).into_owned()).collect();
    println!(
        "B3SELF pid={} argc={} argv0={} harmless={} secret={} pg={}",
        std::process::id(),
        args.len(),
        args.first().cloned().unwrap_or_default(),
        std::env::var_os("B3_HARMLESS").is_some(),
        std::env::var_os("B3_SECRET").is_some(),
        std::env::var_os("PGHOST").is_some()
    );
    std::thread::sleep(std::time::Duration::from_secs(30));
}
"#;

struct NativeFixture {
    _dir: TempDir,
    launcher: PathBuf,
    artifact: PathBuf,
    marker: PathBuf,
    runtime_digest: String,
    artifact_digest: String,
    adapter_digest: String,
}

fn native_fixture(label: &str) -> NativeFixture {
    let dir = TempDir::new(label);
    let launcher_source = root().join("v25/rust/crates/backend-launcher/src/main.rs");
    let launcher = dir.path().join("backend-launcher");
    compile_rust(&launcher_source, &launcher);
    let marker = dir.path().join("started.marker");
    let artifact_text = SLEEPER_ARTIFACT.replace(
        "MARKER_LITERAL",
        &format!("{:?}", marker.to_string_lossy().into_owned()),
    );
    let artifact = compile_source(dir.path(), "b3-artifact", &artifact_text);
    let runtime_digest = sha256_file(&launcher);
    let artifact_digest = sha256_file(&artifact);
    let adapter_digest = declaration_digest("rust", "executable", &runtime_digest);
    NativeFixture {
        _dir: dir,
        launcher,
        artifact,
        marker,
        runtime_digest,
        artifact_digest,
        adapter_digest,
    }
}

impl NativeFixture {
    fn entry(&self, allowlist: Vec<String>, timeout_ms: u64) -> RegistryEntry {
        adapter_entry(
            "rust",
            &self.launcher,
            &self.artifact,
            self._dir.path(),
            &self.artifact_digest,
            &self.adapter_digest,
            allowlist,
            timeout_ms,
        )
    }
}

struct LifecycleWitnessTarget {
    language: String,
    adapter_id: String,
    entry: RegistryEntry,
    runtime_digest: String,
    launcher: PathBuf,
    launcher_sha256: String,
    artifact: PathBuf,
    artifact_sha256: String,
    cwd: PathBuf,
}

struct LifecycleWitnessContext {
    record_path: PathBuf,
    record_sha256: String,
    registry_revision: String,
    approved_snapshot_sha256: String,
    targets: Vec<LifecycleWitnessTarget>,
}

fn entry_language(entry: &RegistryEntry) -> &str {
    match entry {
        RegistryEntry::Plugin(plugin) => &plugin.language,
        RegistryEntry::Adapter(adapter) => &adapter.language,
    }
}

fn entry_argv<'a>(entry: &'a RegistryEntry) -> &'a [String; 2] {
    match entry {
        RegistryEntry::Plugin(plugin) => &plugin.argv,
        RegistryEntry::Adapter(adapter) => &adapter.argv,
    }
}

fn entry_cwd<'a>(entry: &'a RegistryEntry) -> &'a str {
    match entry {
        RegistryEntry::Plugin(plugin) => &plugin.cwd,
        RegistryEntry::Adapter(adapter) => &adapter.cwd,
    }
}

fn jstr<'a>(value: &'a J, key: &str) -> &'a str {
    value[key]
        .as_str()
        .expect("string field in lifecycle witness input")
}

fn load_lifecycle_witness_context(record_path: &Path) -> LifecycleWitnessContext {
    let record_raw = fs::read(record_path).expect("lifecycle witness build record bytes");
    let record: J =
        serde_json::from_slice(&record_raw).expect("lifecycle witness build record JSON");
    let snapshot_raw =
        fs::read(jstr(&record, "approval_snapshot_path")).expect("approved snapshot bytes");
    let bootstrap_raw =
        fs::read(jstr(&record, "bootstrap_approval_path")).expect("bootstrap approval bytes");
    let bootstrap =
        match load_approval_snapshot(&bootstrap_raw).expect("bootstrap approval admission") {
            ApprovalSnapshot::BootstrapMatrix(matrix) => matrix,
            _ => panic!("wrong bootstrap shape for lifecycle witness"),
        };
    assert_eq!(bootstrap.cases.len(), 1);
    let approved_source = bootstrap
        .cases
        .into_iter()
        .next()
        .expect("one bootstrap case")
        .snapshot
        .expect("accepted B3 snapshot source");
    assert_eq!(approved_source.bytes(), snapshot_raw.as_slice());
    assert_eq!(sha256_hex(&snapshot_raw), approved_source.digest());
    assert_eq!(
        jstr(&record["attestation"], "approved_snapshot_sha256"),
        approved_source.digest()
    );
    let revision =
        RegistryRevision::validate(approved_source.clone()).expect("approved registry revision");
    let snapshot_json: J = serde_json::from_slice(&snapshot_raw).expect("approved snapshot JSON");
    let snapshot_entries = snapshot_json["entries"]
        .as_array()
        .expect("snapshot entries array");
    let language_rows = record["languages"]
        .as_array()
        .expect("build-record language rows");
    let mut targets = Vec::new();
    for language in ["go", "rust", "swift"] {
        let row = language_rows
            .iter()
            .find(|row| row["language"].as_str() == Some(language))
            .expect("native lifecycle row");
        assert_eq!(row["mode"].as_str(), Some("executable"));
        let artifact_sha256 = jstr(&row["artifact"], "sha256").to_owned();
        let launcher_sha256 = jstr(&row["runtime"], "sha256").to_owned();
        assert_eq!(launcher_sha256, jstr(&record["launcher"], "sha256"));
        let artifact = PathBuf::from(jstr(&row["artifact"], "resolved"));
        let launcher = PathBuf::from(jstr(&row["runtime"], "resolved"));
        let cwd = PathBuf::from(jstr(row, "cwd"));
        assert_eq!(sha256_file(&artifact), artifact_sha256);
        assert_eq!(sha256_file(&launcher), launcher_sha256);
        let adapter_id = format!("b3-{language}");
        let snapshot_item = snapshot_entries
            .iter()
            .find(|item| item["entry"]["adapter_id"].as_str() == Some(adapter_id.as_str()))
            .expect("snapshot item for native adapter");
        let runtime_digest = jstr(&snapshot_item["execution"], "runtime_digest").to_owned();
        assert_eq!(runtime_digest, launcher_sha256);
        let entry = revision
            .by_id(&adapter_id)
            .expect("registry entry for native adapter")
            .clone();
        assert_eq!(entry_language(&entry), language);
        assert_eq!(entry.install_key().artifact_digest, artifact_sha256);
        let argv = entry_argv(&entry);
        assert_eq!(
            Path::new(&argv[0])
                .canonicalize()
                .expect("entry launcher canonical"),
            launcher
                .canonicalize()
                .expect("build-record launcher canonical")
        );
        assert_eq!(
            Path::new(&argv[1])
                .canonicalize()
                .expect("entry artifact canonical"),
            artifact
                .canonicalize()
                .expect("build-record artifact canonical")
        );
        assert_eq!(
            Path::new(entry_cwd(&entry))
                .canonicalize()
                .expect("entry cwd canonical"),
            cwd.canonicalize().expect("build-record cwd canonical")
        );
        targets.push(LifecycleWitnessTarget {
            language: language.to_owned(),
            adapter_id,
            entry,
            runtime_digest,
            launcher,
            launcher_sha256,
            artifact,
            artifact_sha256,
            cwd,
        });
    }
    LifecycleWitnessContext {
        record_path: record_path.to_path_buf(),
        record_sha256: sha256_file(record_path),
        registry_revision: revision.revision().to_owned(),
        approved_snapshot_sha256: approved_source.digest().to_owned(),
        targets,
    }
}

fn lifecycle_witness_context() -> Option<LifecycleWitnessContext> {
    let Ok(record_path) = std::env::var("V25_B3_WITNESS_BUILD_RECORD") else {
        return None;
    };
    if record_path.is_empty() {
        return None;
    }
    Some(load_lifecycle_witness_context(Path::new(&record_path)))
}

fn ordinary_invoke_request() -> Vec<u8> {
    b"{\"operation\":\"invoke\",\"tool\":\"fixture\",\"arguments\":{}}\n".to_vec()
}

fn rejection_parts(
    result: pg_agent_pump::preflight::Result<pg_agent_pump::preflight::PreparedExecution>,
) -> (String, String) {
    match result {
        Err(error) => (error.stage().to_owned(), error.reason().to_owned()),
        Ok(_) => panic!("must reject"),
    }
}

#[test]
fn b3_preflight_fixed_shape_and_environment_scrub() {
    let fixture = native_fixture("shape");
    let allowlist = vec![
        "B3_HARMLESS".to_owned(),
        "B3_SECRET".to_owned(),
        "PGHOST".to_owned(),
        "PROVIDER_API_KEY".to_owned(),
        "DYLD_INSERT_LIBRARIES".to_owned(),
        "V24_WORKSPACE_ROOT".to_owned(),
    ];
    let entry = fixture.entry(allowlist, 5000);
    let mut source = BTreeMap::new();
    source.insert("B3_HARMLESS".to_owned(), "present".to_owned());
    source.insert(
        "B3_SECRET".to_owned(),
        "prefix-supersecret-suffix".to_owned(),
    );
    source.insert("PGHOST".to_owned(), "db.invalid".to_owned());
    source.insert("PROVIDER_API_KEY".to_owned(), "redacted".to_owned());
    source.insert(
        "DYLD_INSERT_LIBRARIES".to_owned(),
        "/tmp/inject.dylib".to_owned(),
    );
    source.insert("V24_WORKSPACE_ROOT".to_owned(), "/elsewhere".to_owned());
    let gate_calls = Arc::new(AtomicUsize::new(0));
    let observed = gate_calls.clone();
    let gate: FinalGate = Box::new(move |view| {
        observed.fetch_add(1, Ordering::SeqCst);
        assert_eq!(view.argv().len(), 2);
        Ok(())
    });
    let prepared = prepare_execution(
        &entry,
        &fixture.runtime_digest,
        &source,
        &[b"supersecret".to_vec()],
        b"stdin".to_vec(),
        gate,
    )
    .expect("valid preflight");
    assert_eq!(
        gate_calls.load(Ordering::SeqCst),
        0,
        "final gate is spawn-time only"
    );
    let view = prepared.process_spec_view();
    assert_eq!(view.argv().len(), 2);
    assert_eq!(
        view.argv()[0],
        fixture.launcher.canonicalize().unwrap().to_string_lossy()
    );
    assert_eq!(
        view.argv()[1],
        fixture.artifact.canonicalize().unwrap().to_string_lossy()
    );
    assert_eq!(view.cwd(), fixture._dir.path().canonicalize().unwrap());
    assert_eq!(view.stdin_len(), 5);
    assert_eq!(
        view.env().get("B3_HARMLESS").map(String::as_str),
        Some("present")
    );
    assert!(
        view.env().get("B3_SECRET").is_none(),
        "known secret stripped"
    );
    assert!(view.env().get("PGHOST").is_none(), "PG* stripped");
    assert!(
        view.env().get("PROVIDER_API_KEY").is_none(),
        "provider key stripped"
    );
    assert!(
        view.env().get("DYLD_INSERT_LIBRARIES").is_none(),
        "dyld injection stripped"
    );
    assert_eq!(
        view.env().get("V24_WORKSPACE_ROOT").map(String::as_str),
        Some("/elsewhere"),
        "B3 does not inject or override it; explicit allowlist pass-through remains caller-approved"
    );
    assert_eq!(prepared.runtime_identity().sha256(), fixture.runtime_digest);
    assert_eq!(
        prepared.artifact_identity().sha256(),
        fixture.artifact_digest
    );
    write_json_evidence(
        "V25_B3_SHAPE_OUT",
        json!({
            "artifact":"b3_preflight_positive_shape",
            "argv_len": view.argv().len(),
            "argv0_is_canonical_launcher": view.argv()[0] == fixture.launcher.canonicalize().unwrap().to_string_lossy(),
            "argv1_is_canonical_artifact": view.argv()[1] == fixture.artifact.canonicalize().unwrap().to_string_lossy(),
            "cwd_is_canonical": view.cwd() == fixture._dir.path().canonicalize().unwrap(),
            "stdin_len": view.stdin_len(),
            "env": view.env(),
            "final_gate_calls_during_prepare": gate_calls.load(Ordering::SeqCst),
            "runtime_sha256": prepared.runtime_identity().sha256(),
            "artifact_sha256": prepared.artifact_identity().sha256(),
            "v24_workspace_root_policy": "historical_only_no_injection_no_override"
        }),
    );
    drop(prepared);
}

// ---- macOS witness FFI -----------------------------------------------------

const POSIX_SPAWN_START_SUSPENDED: i16 = 0x0080;
const PROC_PIDTBSDINFO: i32 = 3;
const CTL_KERN: i32 = 1;
const KERN_PROCARGS2: i32 = 49;
const SIGTERM: i32 = 15;
const SIGCONT: i32 = 19;
const SIGKILL: i32 = 9;

#[repr(C)]
#[derive(Clone, Copy)]
struct ProcBsdInfo {
    pbi_flags: u32,
    pbi_status: u32,
    pbi_xstatus: u32,
    pbi_pid: u32,
    pbi_ppid: u32,
    pbi_uid: u32,
    pbi_gid: u32,
    pbi_ruid: u32,
    pbi_rgid: u32,
    pbi_svuid: u32,
    pbi_svgid: u32,
    rfu_1: u32,
    pbi_comm: [u8; 16],
    pbi_name: [u8; 32],
    pbi_nfiles: u32,
    pbi_pgid: u32,
    pbi_pjobc: u32,
    e_tdev: u32,
    e_tpgid: u32,
    pbi_nice: i32,
    pbi_start_tvsec: u64,
    pbi_start_tvusec: u64,
}

unsafe extern "C" {
    fn posix_spawnattr_init(attr: *mut *mut c_void) -> i32;
    fn posix_spawnattr_destroy(attr: *mut *mut c_void) -> i32;
    fn posix_spawnattr_getflags(attr: *const *mut c_void, flags: *mut i16) -> i32;
    fn posix_spawnattr_setflags(attr: *mut *mut c_void, flags: i16) -> i32;
    fn posix_spawn_file_actions_init(actions: *mut *mut c_void) -> i32;
    fn posix_spawn_file_actions_destroy(actions: *mut *mut c_void) -> i32;
    fn posix_spawn_file_actions_adddup2(actions: *mut *mut c_void, fd: i32, newfd: i32) -> i32;
    fn posix_spawn_file_actions_addclose(actions: *mut *mut c_void, fd: i32) -> i32;
    fn posix_spawn(
        pid: *mut i32,
        path: *const std::ffi::c_char,
        file_actions: *const c_void,
        attrp: *const *mut c_void,
        argv: *const *const std::ffi::c_char,
        envp: *const *const std::ffi::c_char,
    ) -> i32;
    fn pipe(fds: *mut i32) -> i32;
    fn proc_pidpath(pid: i32, buffer: *mut std::ffi::c_char, bufsize: u32) -> i32;
    fn proc_pidinfo(pid: i32, flavor: i32, arg: u64, buffer: *mut c_void, bufsize: i32) -> i32;
    fn proc_listchildpids(ppid: i32, buffer: *mut c_void, bufsize: i32) -> i32;
    fn proc_listpgrppids(pgid: i32, buffer: *mut c_void, bufsize: i32) -> i32;
    fn sysctl(
        name: *mut i32,
        namelen: u32,
        oldp: *mut c_void,
        oldlenp: *mut usize,
        newp: *const c_void,
        newlen: usize,
    ) -> i32;
    fn kill(pid: i32, sig: i32) -> i32;
    fn waitpid(pid: i32, status: *mut i32, options: i32) -> i32;
}

fn cstring_path(path: &Path) -> CString {
    CString::new(path.as_os_str().as_bytes()).expect("path without NUL")
}

fn pipe_pair() -> Result<(OwnedFd, OwnedFd), String> {
    let mut fds = [-1_i32; 2];
    if unsafe { pipe(fds.as_mut_ptr()) } != 0 {
        return Err("pipe".into());
    }
    unsafe { Ok((OwnedFd::from_raw_fd(fds[0]), OwnedFd::from_raw_fd(fds[1]))) }
}

fn write_all_fd(fd: &OwnedFd, bytes: &[u8]) -> Result<(), String> {
    let mut written = 0_usize;
    while written < bytes.len() {
        let count = rustix::io::write(
            unsafe { rustix::fd::BorrowedFd::borrow_raw(fd.as_raw_fd()) },
            &bytes[written..],
        )
        .map_err(|error| format!("pipe write: {error}"))?;
        if count == 0 {
            return Err("pipe write zero".into());
        }
        written += count;
    }
    Ok(())
}

unsafe fn spawn_suspended(
    program: &Path,
    argv_strings: &[String],
    env_strings: &[String],
    stdin_input: Option<&[u8]>,
) -> Result<i32, String> {
    let mut stdin_reader = None;
    let mut devnull = None;
    let mut stdin_reader_fd = -1_i32;
    let mut devnull_fd = -1_i32;
    if let Some(input) = stdin_input {
        let (reader, writer) = pipe_pair()?;
        write_all_fd(&writer, input)?;
        drop(writer);
        stdin_reader_fd = reader.as_raw_fd();
        stdin_reader = Some(reader);
        let null_file = OpenOptions::new()
            .read(true)
            .write(true)
            .open("/dev/null")
            .map_err(|error| format!("open /dev/null: {error}"))?;
        devnull_fd = null_file.as_raw_fd();
        devnull = Some(null_file);
    }

    let mut attr: *mut c_void = std::ptr::null_mut();
    if unsafe { posix_spawnattr_init(&mut attr) } != 0 {
        return Err("posix_spawnattr_init".into());
    }
    let use_actions = stdin_input.is_some();
    let mut actions: *mut c_void = std::ptr::null_mut();
    if use_actions && unsafe { posix_spawn_file_actions_init(&mut actions) } != 0 {
        unsafe { posix_spawnattr_destroy(&mut attr) };
        return Err("posix_spawn_file_actions_init".into());
    }
    let result = (|| {
        let mut flags = 0_i16;
        if unsafe { posix_spawnattr_getflags(&attr, &mut flags) } != 0 {
            return Err("posix_spawnattr_getflags".into());
        }
        if unsafe { posix_spawnattr_setflags(&mut attr, flags | POSIX_SPAWN_START_SUSPENDED) } != 0
        {
            return Err("posix_spawnattr_setflags".into());
        }
        if use_actions {
            for (fd, newfd, label) in [
                (stdin_reader_fd, 0, "stdin dup2"),
                (devnull_fd, 1, "stdout dup2"),
                (devnull_fd, 2, "stderr dup2"),
            ] {
                if unsafe { posix_spawn_file_actions_adddup2(&mut actions, fd, newfd) } != 0 {
                    return Err(format!("posix_spawn_file_actions_adddup2 {label}"));
                }
            }
            for (fd, label) in [
                (stdin_reader_fd, "stdin close"),
                (devnull_fd, "devnull close"),
            ] {
                if unsafe { posix_spawn_file_actions_addclose(&mut actions, fd) } != 0 {
                    return Err(format!("posix_spawn_file_actions_addclose {label}"));
                }
            }
        }
        let program_c = cstring_path(program);
        let args_c: Vec<CString> = argv_strings
            .iter()
            .map(|arg| CString::new(arg.as_str()).expect("argv without NUL"))
            .collect();
        let mut argv: Vec<*const std::ffi::c_char> =
            args_c.iter().map(|arg| arg.as_ptr()).collect();
        argv.push(std::ptr::null());
        let envs_c: Vec<CString> = env_strings
            .iter()
            .map(|item| CString::new(item.as_str()).expect("environment without NUL"))
            .collect();
        let mut envp: Vec<*const std::ffi::c_char> =
            envs_c.iter().map(|item| item.as_ptr()).collect();
        envp.push(std::ptr::null());
        let mut pid = 0_i32;
        let rc = unsafe {
            posix_spawn(
                &mut pid,
                program_c.as_ptr(),
                if use_actions {
                    (&actions) as *const *mut c_void as *const c_void
                } else {
                    std::ptr::null()
                },
                &attr,
                argv.as_ptr(),
                envp.as_ptr(),
            )
        };
        if rc != 0 {
            return Err(format!("posix_spawn rc={rc}"));
        }
        Ok(pid)
    })();
    if use_actions {
        unsafe { posix_spawn_file_actions_destroy(&mut actions) };
    }
    unsafe { posix_spawnattr_destroy(&mut attr) };
    drop(stdin_reader);
    drop(devnull);
    result
}

fn image_record(pid: i32) -> Result<(PathBuf, PathBuf, u64, u64), String> {
    let mut buffer = vec![0_u8; 4096];
    let rc = unsafe { proc_pidpath(pid, buffer.as_mut_ptr().cast(), buffer.len() as u32) };
    if rc <= 0 {
        return Err(format!("proc_pidpath rc={rc}"));
    }
    let end = buffer
        .iter()
        .position(|byte| *byte == 0)
        .unwrap_or(buffer.len());
    let raw = PathBuf::from(String::from_utf8_lossy(&buffer[..end]).into_owned());
    let real =
        fs::canonicalize(&raw).map_err(|error| format!("canonicalize process image: {error}"))?;
    let metadata = fs::metadata(&real).map_err(|error| format!("stat process image: {error}"))?;
    Ok((raw, real, metadata.dev(), metadata.ino()))
}

fn expected_image(path: &Path) -> (PathBuf, u64, u64) {
    let real = path.canonicalize().expect("expected image canonical");
    let metadata = fs::metadata(&real).expect("expected image metadata");
    (real, metadata.dev(), metadata.ino())
}

fn proc_bsdinfo(pid: i32) -> Result<ProcBsdInfo, String> {
    assert_eq!(std::mem::size_of::<ProcBsdInfo>(), 136);
    let mut info: ProcBsdInfo = unsafe { std::mem::zeroed() };
    let rc = unsafe {
        proc_pidinfo(
            pid,
            PROC_PIDTBSDINFO,
            0,
            (&mut info as *mut ProcBsdInfo).cast(),
            std::mem::size_of::<ProcBsdInfo>() as i32,
        )
    };
    if rc != std::mem::size_of::<ProcBsdInfo>() as i32 {
        return Err(format!("proc_pidinfo rc={rc}"));
    }
    Ok(info)
}

fn list_pids(which: i32, group: bool) -> Result<Vec<i32>, String> {
    let mut buffer = [0_i32; 512];
    let rc = unsafe {
        if group {
            proc_listpgrppids(
                which,
                buffer.as_mut_ptr().cast(),
                std::mem::size_of_val(&buffer) as i32,
            )
        } else {
            proc_listchildpids(
                which,
                buffer.as_mut_ptr().cast(),
                std::mem::size_of_val(&buffer) as i32,
            )
        }
    };
    if rc < 0 {
        return Err(format!("proc list rc={rc}"));
    }
    // macOS proc_listchildpids/proc_listpgrppids return a PID count, not a byte count.
    let count = rc as usize;
    Ok(buffer[..count.min(buffer.len())]
        .iter()
        .copied()
        .filter(|pid| *pid != 0)
        .collect())
}

fn kern_procargs2(pid: i32) -> Result<(usize, Vec<String>), String> {
    let mut mib = [CTL_KERN, KERN_PROCARGS2, pid];
    let mut size = 0_usize;
    if unsafe {
        sysctl(
            mib.as_mut_ptr(),
            3,
            std::ptr::null_mut(),
            &mut size,
            std::ptr::null(),
            0,
        )
    } != 0
    {
        return Err("KERN_PROCARGS2 size".into());
    }
    let mut buffer = vec![0_u8; size];
    if unsafe {
        sysctl(
            mib.as_mut_ptr(),
            3,
            buffer.as_mut_ptr().cast(),
            &mut size,
            std::ptr::null(),
            0,
        )
    } != 0
    {
        return Err("KERN_PROCARGS2 read".into());
    }
    buffer.truncate(size);
    if buffer.len() < 4 {
        return Err("KERN_PROCARGS2 short".into());
    }
    let argc = i32::from_ne_bytes(buffer[..4].try_into().unwrap()) as usize;
    let mut pos = 4;
    let exec_end = buffer[pos..]
        .iter()
        .position(|byte| *byte == 0)
        .ok_or_else(|| "KERN_PROCARGS2 executable unterminated".to_owned())?
        + pos;
    pos = exec_end + 1;
    while pos < buffer.len() && buffer[pos] == 0 {
        pos += 1;
    }
    let mut argv = Vec::new();
    for _ in 0..argc {
        let end = buffer[pos..]
            .iter()
            .position(|byte| *byte == 0)
            .ok_or_else(|| "KERN_PROCARGS2 argv unterminated".to_owned())?
            + pos;
        argv.push(String::from_utf8_lossy(&buffer[pos..end]).into_owned());
        pos = end + 1;
    }
    Ok((argc, argv))
}

fn terminate_one(pid: i32) {
    unsafe {
        kill(pid, SIGTERM);
        kill(pid, SIGCONT);
        kill(pid, SIGKILL);
        let mut status = 0_i32;
        waitpid(pid, &mut status, 0);
    }
}

fn cleanup_fixture_group(main_pid: i32, pgid: Option<i32>, images: &[PathBuf]) -> J {
    let mut targets = BTreeSet::new();
    targets.insert(main_pid);
    if let Some(pgid) = pgid {
        if let Ok(members) = list_pids(pgid, true) {
            for member in members {
                if member == std::process::id() as i32 {
                    continue;
                }
                if let Ok((_, real, _, _)) = image_record(member) {
                    if images.iter().any(|image| {
                        let (expected, _, _) = expected_image(image);
                        real == expected
                    }) {
                        targets.insert(member);
                    }
                }
            }
        }
    }
    for target in &targets {
        if *target != main_pid {
            unsafe {
                kill(*target, SIGTERM);
                kill(*target, SIGCONT);
                kill(*target, SIGKILL);
            }
        }
    }
    terminate_one(main_pid);
    json!({"target_count": targets.len(), "targets": targets.into_iter().collect::<Vec<_>>()})
}

fn image_is(path: &Path, pid: i32) -> bool {
    let Ok((_, real, dev, ino)) = image_record(pid) else {
        return false;
    };
    let (expected, expected_dev, expected_ino) = expected_image(path);
    real == expected && dev == expected_dev && ino == expected_ino
}

fn child_image_pids(path: &Path) -> Vec<i32> {
    list_pids(std::process::id() as i32, false)
        .unwrap_or_default()
        .into_iter()
        .filter(|pid| image_is(path, *pid))
        .collect()
}

fn launcher_images_in_group(pgid: i32, launcher: &Path) -> Result<(usize, Vec<i32>), String> {
    let members = list_pids(pgid, true)?;
    let launchers = members
        .iter()
        .copied()
        .filter(|pid| image_is(launcher, *pid))
        .collect();
    Ok((members.len(), launchers))
}

fn witness_exec_case(
    name: &str,
    spawn_path: &Path,
    spawn_argv: &[String],
    spawn_env: &[String],
    expected_launcher: &Path,
    expected_artifact: &Path,
    stdin_input: Option<&[u8]>,
) -> J {
    let start = Instant::now();
    let mut row = json!({
        "case": name,
        "spawn_path": spawn_path,
        "argv": spawn_argv,
        "environment_len": spawn_env.len(),
        "ordinary_tool_stdin_sha256": stdin_input.map(sha256_hex),
        "ordinary_tool_stdin_len": stdin_input.map(|input| input.len()),
    });
    let pid = match unsafe { spawn_suspended(spawn_path, spawn_argv, spawn_env, stdin_input) } {
        Ok(pid) => pid,
        Err(error) => {
            row["error"] = json!(error);
            return row;
        }
    };
    row["pid"] = json!(pid);
    let pre_image = image_record(pid);
    let pre_info = proc_bsdinfo(pid);
    let pre_matches = pre_image.is_ok() && image_is(expected_launcher, pid);
    row["pre_image"] = json!(pre_image.as_ref().map(|v| format!("{}", v.1.display())));
    row["pre_matches_expected_launcher"] = json!(pre_matches);
    if !pre_matches {
        row["detection"] = json!("pre_image_mismatch");
        row["exec_transition_success"] = json!(false);
        row["cleanup"] = cleanup_fixture_group(
            pid,
            None,
            &[spawn_path.to_path_buf(), expected_artifact.to_path_buf()],
        );
        return row;
    }
    let pre_start = pre_info
        .ok()
        .map(|info| (info.pbi_start_tvsec, info.pbi_start_tvusec, info.pbi_pgid));
    unsafe { kill(pid, SIGCONT) };
    let deadline = Instant::now() + Duration::from_secs(5);
    let mut post: Option<(i32, (u64, u64, u32))> = None;
    let mut fork_detected = false;
    while Instant::now() < deadline {
        if image_is(expected_artifact, pid) {
            if let Ok(info) = proc_bsdinfo(pid) {
                if let Some((sec, usec, _)) = pre_start {
                    if info.pbi_start_tvsec == sec && info.pbi_start_tvusec == usec {
                        post = Some((
                            pid,
                            (info.pbi_start_tvsec, info.pbi_start_tvusec, info.pbi_pgid),
                        ));
                        break;
                    }
                }
            }
        }
        if let Ok(info) = proc_bsdinfo(pid) {
            if image_is(expected_launcher, pid) {
                if let Ok(members) = list_pids(info.pbi_pgid as i32, true) {
                    if members
                        .iter()
                        .any(|member| *member != pid && image_is(expected_artifact, *member))
                    {
                        fork_detected = true;
                        row["fork_artifact_members"] = json!(
                            members
                                .iter()
                                .copied()
                                .filter(
                                    |member| *member != pid && image_is(expected_artifact, *member)
                                )
                                .collect::<Vec<_>>()
                        );
                        break;
                    }
                }
            }
        }
        std::thread::sleep(Duration::from_millis(5));
    }
    let mut pgid = None;
    if fork_detected {
        row["detection"] = json!("fork_not_exec_detected");
        row["exec_transition_success"] = json!(false);
        if let Ok(info) = proc_bsdinfo(pid) {
            pgid = Some(info.pbi_pgid as i32);
        }
    } else if let Some((_, (_, _, group))) = post {
        pgid = Some(group as i32);
        let args = kern_procargs2(pid);
        let launcher_members = launcher_images_in_group(group as i32, expected_launcher);
        row["post_matches_artifact"] = json!(true);
        row["same_pid"] = json!(true);
        row["same_start_timestamp"] = json!(true);
        row["kern_procargs2"] = json!(
            args.as_ref()
                .map(|(argc, argv)| json!({"argc": argc, "argv": argv}))
        );
        row["argv_equals_artifact_only"] = json!(
            args.as_ref()
                .map(|(_, argv)| argv
                    == &vec![
                        expected_artifact
                            .canonicalize()
                            .unwrap()
                            .to_string_lossy()
                            .into_owned()
                    ])
                .unwrap_or(false)
        );
        let launcher_count = launcher_members
            .as_ref()
            .map(|(_, members)| members.len())
            .ok();
        let launcher_absent =
            matches!(launcher_members, Ok((count, ref members)) if count > 0 && members.is_empty());
        row["process_group_launcher_image_count"] = json!(launcher_count);
        row["process_group_census_visible"] = json!(launcher_absent || launcher_count.is_some());
        row["exec_transition_success"] = json!(
            args.as_ref()
                .map(|(_, argv)| argv
                    == &vec![
                        expected_artifact
                            .canonicalize()
                            .unwrap()
                            .to_string_lossy()
                            .into_owned()
                    ])
                .unwrap_or(false)
                && launcher_absent
        );
    } else {
        row["detection"] = json!("post_image_timeout");
        row["exec_transition_success"] = json!(false);
    }
    row["cleanup"] = cleanup_fixture_group(
        pid,
        pgid,
        &[
            expected_launcher.to_path_buf(),
            expected_artifact.to_path_buf(),
        ],
    );
    row["elapsed_ms"] = json!(start.elapsed().as_millis());
    row
}

const FORK_MUTANT: &str = r#"
use std::os::unix::process::CommandExt;
fn main() {
    let artifact = std::env::args_os().nth(1).expect("artifact operand");
    let mut child = std::process::Command::new(&artifact).arg0(&artifact).spawn().expect("mutant child");
    let _ = child.wait();
}
"#;

fn parse_invoke_meta(stdout: &[u8]) -> Option<J> {
    let value: J = serde_json::from_slice(stdout).ok()?;
    if value["ok"] != J::Bool(true) || value["v"] != json!(2) {
        return None;
    }
    let result = &value["result"];
    if result["value"]["text"] != json!("invoke:fixture")
        || result["value"]["truncated"] != J::Bool(false)
        || result["value"]["spill_path"] != json!("")
    {
        return None;
    }
    Some(result["meta"].clone())
}

fn json_string_array(value: &J) -> Option<Vec<String>> {
    value
        .as_array()?
        .iter()
        .map(|item| item.as_str().map(str::to_owned))
        .collect()
}

fn witness_lifecycle_target(target: &LifecycleWitnessTarget, input: &[u8], include_w2a: bool) -> J {
    let source_env = BTreeMap::new();
    let secrets: Vec<Vec<u8>> = Vec::new();
    let launcher_string = target
        .launcher
        .canonicalize()
        .unwrap()
        .to_string_lossy()
        .into_owned();
    let artifact_string = target
        .artifact
        .canonicalize()
        .unwrap()
        .to_string_lossy()
        .into_owned();
    let expected_argv = vec![launcher_string.clone(), artifact_string.clone()];
    let input_len = input.len();
    let gate_calls = Arc::new(AtomicUsize::new(0));
    let observed = gate_calls.clone();
    let gate: FinalGate = Box::new(move |view| {
        observed.fetch_add(1, Ordering::SeqCst);
        if view.argv() == expected_argv.as_slice() && view.stdin_len() == input_len {
            Ok(())
        } else {
            Err("lifecycle_witness_final_gate_shape")
        }
    });
    let prepared = prepare_execution(
        &target.entry,
        &target.runtime_digest,
        &source_env,
        &secrets,
        input.to_vec(),
        gate,
    )
    .expect("lifecycle witness preflight");
    let spec_argv = prepared.process_spec_view().argv().to_vec();
    let spec_env = prepared
        .process_spec_view()
        .env()
        .iter()
        .map(|(key, value)| format!("{key}={value}"))
        .collect::<Vec<_>>();
    let w2a = include_w2a.then(|| {
        witness_exec_case(
            "B3-EXEC-WITNESS-POSITIVE",
            Path::new(&spec_argv[0]),
            &spec_argv,
            &spec_env,
            &target.launcher,
            &target.artifact,
            Some(input),
        )
    });

    let artifact = target.artifact.clone();
    let launcher = target.launcher.clone();
    let thread = std::thread::spawn(move || block_on(spawn_prepared(prepared)));
    let Some((witness_pid, kernel_argc, kernel_argv, witness_pgid)) =
        witness_spawned_artifact(&artifact, Duration::from_millis(1700))
    else {
        let completion = thread.join().expect("spawn thread");
        match completion {
            Ok(done) => {
                panic!("spawned lifecycle artifact image not witnessed; completion={done:?}")
            }
            Err(error) => panic!(
                "spawned lifecycle artifact image not witnessed; refusal stage={} reason={}",
                error.stage(),
                error.reason()
            ),
        }
    };
    let live_group_census = launcher_images_in_group(witness_pgid, &launcher);
    let completion = thread
        .join()
        .expect("spawn thread")
        .expect("lifecycle witness spawn completion");
    let facts = match completion {
        ProcessCompletion::Exited(facts) => facts,
        other => panic!("lifecycle witness invoke did not exit cleanly: {other:?}"),
    };
    let pgid = facts.pgid.expect("process_io pgid");
    let (group_member_count, group_launchers) =
        live_group_census.expect("live process-group census");
    let meta = parse_invoke_meta(&facts.stdout);
    let self_report = meta.clone().unwrap_or(J::Null);
    let self_argv = meta
        .as_ref()
        .and_then(|value| value.get("argv"))
        .and_then(json_string_array);
    let self_report_pid_equal = match (facts.pid, self_report["pid"].as_u64()) {
        (Some(pid), Some(reported)) => pid as u64 == reported,
        _ => false,
    };
    let kernel_argv_exact = kernel_argv == vec![artifact_string.clone()];
    let self_argv_exact = self_argv.as_ref() == Some(&vec![artifact_string.clone()]);
    let w1_equal = facts.pid.map(|pid| pid as i32) == Some(witness_pid);
    let final_gate_count = gate_calls.load(Ordering::SeqCst);
    let measured_artifact_sha256 = sha256_file(&target.artifact);
    let artifact_sha_exact = measured_artifact_sha256 == target.artifact_sha256;
    let ordinary_invoke_result_exact = meta.is_some();
    let process_group_launcher_absent = group_launchers.is_empty();
    let exec_transition_success = w1_equal
        && kernel_argc == 1
        && kernel_argv_exact
        && self_report_pid_equal
        && self_argv_exact
        && ordinary_invoke_result_exact
        && process_group_launcher_absent
        && final_gate_count == 1
        && artifact_sha_exact;

    json!({
        "language": target.language,
        "adapter_id": target.adapter_id,
        "artifact_path": target.artifact,
        "artifact_sha256": target.artifact_sha256,
        "lifecycle_artifact_sha256": target.artifact_sha256,
        "measured_artifact_sha256": measured_artifact_sha256,
        "artifact_sha_exact": artifact_sha_exact,
        "same_sha_as_lifecycle": artifact_sha_exact,
        "launcher_sha256": target.launcher_sha256,
        "ordinary_tool_surface": {
            "operation": "invoke",
            "tool": "fixture",
            "arguments": {},
            "stdin_sha256": sha256_hex(input),
            "stdin_len": input.len(),
            "witness_hold_ms": 1800,
            "special_argv_or_env_used": false,
        },
        "process_spec": {
            "argv": spec_argv,
            "environment_len": spec_env.len(),
        },
        "w2a": w2a,
        "w1": {
            "process_io_pid": facts.pid,
            "witness_pid": witness_pid,
            "self_reported_pid": self_report["pid"].clone(),
            "equal": w1_equal,
            "self_report_equal": self_report_pid_equal,
        },
        "w2b": {
            "post_image_matches_artifact": true,
            "same_pid": w1_equal,
            "pgid": pgid,
            "witness_pgid": witness_pgid,
            "pgid_equal": pgid as i32 == witness_pgid,
            "live_group_member_count": group_member_count,
            "launcher_image_count_in_process_group": group_launchers.len(),
            "launcher_image_pids": group_launchers,
            "process_group_launcher_absent": process_group_launcher_absent,
            "kernel_argc": kernel_argc,
            "kernel_argv": kernel_argv,
            "kernel_argv_equals_artifact_only": kernel_argv_exact,
            "ordinary_invoke_result_exact": ordinary_invoke_result_exact,
            "final_gate_calls": final_gate_count,
            "completion": {
                "exited": true,
                "spawn_called": facts.spawn_called,
                "timed_out": facts.timed_out,
                "cleanup_complete": facts.cleanup.complete,
                "group_gone": facts.cleanup.group_gone,
                "stdin_written": facts.stdin_written,
                "stdout_sha256": sha256_hex(&facts.stdout),
                "stderr_len": facts.stderr.len(),
                "wall_ms": facts.wall_ms,
            },
            "exec_transition_success": exec_transition_success,
        },
        "w3": {
            "kernel_argc": kernel_argc,
            "kernel_argv_equals_artifact_only": kernel_argv_exact,
            "self_report": self_report,
            "self_report_argc_one": self_report["argc"].as_u64() == Some(1),
            "self_report_argv_equals_artifact_only": self_argv_exact,
        },
        "exec_transition_success": exec_transition_success,
    })
}

#[test]
fn b3_exec_witness_positive_and_named_negatives() {
    if std::env::consts::OS != "macos" {
        eprintln!("macOS witness test skipped on this platform");
        return;
    }
    let Some(context) = lifecycle_witness_context() else {
        eprintln!(
            "V25_B3_WITNESS_BUILD_RECORD absent; lifecycle-bound exec witness not requested in this cargo context"
        );
        return;
    };
    let input = ordinary_invoke_request();
    let mut natives = Vec::new();
    for target in &context.targets {
        natives.push(witness_lifecycle_target(target, &input, true));
    }
    let negative_target = context
        .targets
        .iter()
        .find(|target| target.language == "rust")
        .expect("rust lifecycle witness target");
    let negative_dir = TempDir::new("exec-negatives");
    let mutant = compile_source(negative_dir.path(), "fork-mutant", FORK_MUTANT);
    let empty_env: Vec<String> = Vec::new();
    let artifact_arg = negative_target
        .artifact
        .canonicalize()
        .unwrap()
        .to_string_lossy()
        .into_owned();
    let direct = witness_exec_case(
        "B3-NEG-EXEC-DIRECT-SPAWN",
        &negative_target.artifact,
        &[artifact_arg.clone()],
        &empty_env,
        &negative_target.launcher,
        &negative_target.artifact,
        Some(&input),
    );
    let mutant_arg = mutant
        .canonicalize()
        .unwrap()
        .to_string_lossy()
        .into_owned();
    let mutant_row = witness_exec_case(
        "B3-MUT-LAUNCHER-FORK-NOT-EXEC",
        &mutant,
        &[mutant_arg, artifact_arg],
        &empty_env,
        &mutant,
        &negative_target.artifact,
        Some(&input),
    );

    let positive_all = natives.iter().all(|row| {
        row["w2a"]["exec_transition_success"] == J::Bool(true)
            && row["w2b"]["exec_transition_success"] == J::Bool(true)
    });
    let argv_all = natives.iter().all(|row| {
        row["w2a"]["argv_equals_artifact_only"] == J::Bool(true)
            && row["w2b"]["kernel_argv_equals_artifact_only"] == J::Bool(true)
            && row["w3"]["self_report_argv_equals_artifact_only"] == J::Bool(true)
    });
    let mut by_sha = serde_json::Map::new();
    let mut artifact_shas = serde_json::Map::new();
    for (index, row) in natives.iter().enumerate() {
        let sha = row["lifecycle_artifact_sha256"]
            .as_str()
            .unwrap()
            .to_owned();
        by_sha.insert(
            sha.clone(),
            json!({"language": row["language"], "row_index": index}),
        );
        artifact_shas.insert(row["language"].as_str().unwrap().to_owned(), json!(sha));
    }
    let evidence = json!({
        "artifact": "b3_exec_witness",
        "format": "v25-b3-exec-witness-per-language-v1",
        "milestone_acceptance": false,
        "build_record": {
            "path": context.record_path,
            "sha256": context.record_sha256,
        },
        "registry_revision": context.registry_revision,
        "approved_snapshot_sha256": context.approved_snapshot_sha256,
        "fixture": {
            "launcher_sha256": negative_target.launcher_sha256,
            "artifact_sha256_by_language": artifact_shas,
            "mutant_sha256": sha256_file(&mutant),
            "negative_control_language": "rust",
            "ordinary_tool_surface": {
                "operation": "invoke",
                "tool": "fixture",
                "arguments": {},
                "stdin_sha256": sha256_hex(&input),
                "witness_hold_ms": 1800,
                "special_argv_or_env_used": false,
            },
        },
        "mechanisms": ["posix_spawn+POSIX_SPAWN_START_SUSPENDED", "proc_pidpath", "PROC_PIDTBSDINFO", "proc_listchildpids", "proc_listpgrppids", "KERN_PROCARGS2"],
        "positive": {
            "case": "B3-EXEC-WITNESS-POSITIVE",
            "exec_transition_success": positive_all,
            "argv_equals_artifact_only": argv_all,
            "language_count": natives.len(),
            "languages": natives.iter().map(|row| row["language"].clone()).collect::<Vec<_>>(),
        },
        "natives": natives,
        "natives_by_lifecycle_artifact_sha256": by_sha,
        "direct_spawn_negative": direct,
        "fork_mutant_negative": mutant_row,
    });
    write_json_evidence("V25_B3_EXEC_WITNESS_OUT", evidence.clone());
    assert_eq!(
        natives.len(),
        3,
        "one lifecycle-artifact witness for each of Go, Rust, Swift"
    );
    assert!(
        positive_all,
        "all per-language W2a/W2B positive transitions must pass"
    );
    assert!(
        argv_all,
        "all per-language kernel and self-report argv rows must be artifact-only"
    );
    assert_eq!(
        evidence["direct_spawn_negative"]["detection"],
        json!("pre_image_mismatch")
    );
    assert_eq!(
        evidence["fork_mutant_negative"]["detection"],
        json!("fork_not_exec_detected")
    );
}

const ENV_FD_ARTIFACT: &str = r#"
unsafe extern "C" { fn fcntl(fd: i32, cmd: i32) -> i32; }
const F_GETFD: i32 = 1;
fn main() {
    let fd = std::env::var("B3_SENTINEL_FD").unwrap().parse::<i32>().unwrap();
    let inherited = unsafe { fcntl(fd, F_GETFD) } >= 0;
    println!(
        "{{\"harmless\":{},\"innocuous_secret_present\":{},\"pg_present\":{},\"sentinel_fd_inherited\":{},\"sentinel_fd\":{}}}",
        std::env::var_os("HARMLESS").is_some(),
        std::env::var_os("INNOCUOUS_NAME").is_some(),
        std::env::var_os("PGHOST").is_some(),
        inherited,
        fd
    );
}
"#;

fn facts_from(completion: ProcessCompletion) -> ProcessFacts {
    match completion {
        ProcessCompletion::Exited(facts) => facts,
        other => panic!("env/fd probe did not exit cleanly: {other:?}"),
    }
}

fn run_env_fd_positive_preflight(launcher: &Path, artifact: &Path, cwd: &Path) -> J {
    let sentinel = std::fs::File::open("/dev/null").expect("sentinel open");
    rustix::io::fcntl_setfd(&sentinel, rustix::io::FdFlags::empty())
        .expect("clear sentinel CLOEXEC");
    let raw = sentinel.as_raw_fd();
    let source_env = BTreeMap::from([
        ("HARMLESS".to_owned(), "ok".to_owned()),
        ("B3_SENTINEL_FD".to_owned(), raw.to_string()),
        ("INNOCUOUS_NAME".to_owned(), "top-secret".to_owned()),
        ("PGHOST".to_owned(), "must-not-pass".to_owned()),
    ]);
    let runtime_digest = sha256_file(launcher);
    let artifact_digest = sha256_file(artifact);
    let adapter_digest = declaration_digest("rust", "executable", &runtime_digest);
    let entry = adapter_entry(
        "rust",
        launcher,
        artifact,
        cwd,
        &artifact_digest,
        &adapter_digest,
        vec![
            "HARMLESS".into(),
            "B3_SENTINEL_FD".into(),
            "INNOCUOUS_NAME".into(),
            "PGHOST".into(),
        ],
        2000,
    );
    let prepared = prepare_execution(
        &entry,
        &runtime_digest,
        &source_env,
        &[b"top-secret".to_vec()],
        Vec::new(),
        allow_gate(),
    )
    .expect("env/fd positive preflight must prepare");
    assert_eq!(prepared.process_spec_view().excluded_fd_count(), 0);
    let completion = block_on(spawn_prepared(prepared)).expect("env/fd spawn recheck must pass");
    let facts = facts_from(completion);
    let child: J = serde_json::from_slice(&facts.stdout).expect("env/fd probe JSON");
    json!({
        "path":"prepare_execution_plus_spawn_prepared",
        "sentinel_registered_in_excluded_fds": false,
        "child": child,
        "returncode": facts.returncode,
        "cleanup_complete": facts.cleanup.complete,
        "stdout_sha256": sha256_hex(&facts.stdout),
    })
}

fn run_env_fd_case(
    launcher: &Path,
    artifact: &Path,
    cwd: &Path,
    register_sentinel: bool,
    declare_secret: bool,
) -> J {
    let sentinel = std::fs::File::open("/dev/null").expect("sentinel open");
    rustix::io::fcntl_setfd(&sentinel, rustix::io::FdFlags::empty())
        .expect("clear sentinel CLOEXEC");
    let raw = sentinel.as_raw_fd();
    let env = BTreeMap::from([
        ("HARMLESS".to_owned(), "ok".to_owned()),
        ("B3_SENTINEL_FD".to_owned(), raw.to_string()),
        ("INNOCUOUS_NAME".to_owned(), "top-secret".to_owned()),
        ("PGHOST".to_owned(), "must-not-pass".to_owned()),
    ]);
    let mut spec = ProcessSpec::bounded(
        vec![
            launcher
                .canonicalize()
                .unwrap()
                .to_string_lossy()
                .into_owned(),
            artifact
                .canonicalize()
                .unwrap()
                .to_string_lossy()
                .into_owned(),
        ],
        cwd.canonicalize().unwrap(),
        env,
        Vec::new(),
    );
    spec.timeout_ms = 2000;
    spec.close_all_inherited_fds = false;
    if declare_secret {
        spec.known_secret_values = vec![b"top-secret".to_vec()];
    }
    if register_sentinel {
        spec.excluded_fds = vec![sentinel.into()];
    }
    let completion = block_on(pg_agent_pump::process_io::run_once(
        spec,
        pg_agent_pump::process_io::CancelSignal::default(),
    ));
    let facts = facts_from(completion);
    let child: J = serde_json::from_slice(&facts.stdout).expect("env/fd probe JSON");
    json!({
        "register_sentinel": register_sentinel,
        "declare_secret": declare_secret,
        "child": child,
        "returncode": facts.returncode,
        "spawn_called": facts.spawn_called,
        "cleanup_complete": facts.cleanup.complete,
        "stdout_sha256": sha256_hex(&facts.stdout),
    })
}

#[test]
fn b3_env_fd_sentinel_positive_and_negative_injection() {
    let fixture = native_fixture("envfd");
    let artifact = compile_source(fixture._dir.path(), "env-fd-probe", ENV_FD_ARTIFACT);
    let positive = run_env_fd_positive_preflight(&fixture.launcher, &artifact, fixture._dir.path());
    let negative = run_env_fd_case(
        &fixture.launcher,
        &artifact,
        fixture._dir.path(),
        false,
        false,
    );
    let pos = &positive["child"];
    let neg = &negative["child"];
    let positive_pass = pos["harmless"] == J::Bool(true)
        && pos["innocuous_secret_present"] == J::Bool(false)
        && pos["pg_present"] == J::Bool(false)
        && pos["sentinel_fd_inherited"] == J::Bool(false);
    let negative_detected = neg["sentinel_fd_inherited"] == J::Bool(true)
        && neg["innocuous_secret_present"] == J::Bool(true);
    let evidence = json!({
        "artifact":"b3_env_fd_sentinel_control",
        "positive": positive,
        "positive_pass": positive_pass,
        "negative_injection": {
            "id":"unregistered_sentinel_and_undeclared_secret",
            "row": negative,
            "leak_detected": negative_detected,
        },
        "secret_values_printed": false,
        "notes":"INNOCUOUS_NAME intentionally carries a known secret value; evidence records presence booleans only, never the value.",
    });
    write_json_evidence("V25_B3_ENV_FD_OUT", evidence);
    assert!(positive_pass, "ENV-FD positive control failed");
    assert!(
        negative_detected,
        "ENV-FD negative injection did not leak as required"
    );
}

fn parse_self_report(stdout: &[u8]) -> BTreeMap<String, String> {
    let text = String::from_utf8_lossy(stdout);
    let mut out = BTreeMap::new();
    for line in text.lines().filter(|line| line.starts_with("B3SELF ")) {
        for item in line.trim_start_matches("B3SELF ").split_whitespace() {
            if let Some((key, value)) = item.split_once('=') {
                out.insert(key.to_owned(), value.to_owned());
            }
        }
    }
    out
}

fn witness_spawned_artifact(
    artifact: &Path,
    timeout: Duration,
) -> Option<(i32, usize, Vec<String>, i32)> {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        for pid in child_image_pids(artifact) {
            if let Ok((argc, argv)) = kern_procargs2(pid) {
                if let Ok(info) = proc_bsdinfo(pid) {
                    return Some((pid, argc, argv, info.pbi_pgid as i32));
                }
            }
        }
        std::thread::sleep(Duration::from_millis(2));
    }
    None
}

#[test]
fn b3_spawn_prepared_w1_w3_w2b_env_and_final_gate() {
    if std::env::consts::OS != "macos" {
        eprintln!("macOS witness test skipped on this platform");
        return;
    }
    let Some(context) = lifecycle_witness_context() else {
        eprintln!(
            "V25_B3_WITNESS_BUILD_RECORD absent; lifecycle-bound spawn witness not requested in this cargo context"
        );
        return;
    };
    let input = ordinary_invoke_request();
    let rows = context
        .targets
        .iter()
        .map(|target| witness_lifecycle_target(target, &input, false))
        .collect::<Vec<_>>();
    let all_pass = rows
        .iter()
        .all(|row| row["w2b"]["exec_transition_success"] == J::Bool(true));
    write_json_evidence(
        "V25_B3_SPAWN_OUT",
        json!({
            "artifact": "b3_spawn_prepared_w2b",
            "format": "v25-b3-spawn-prepared-per-language-v1",
            "milestone_acceptance": false,
            "build_record_sha256": context.record_sha256,
            "registry_revision": context.registry_revision,
            "approved_snapshot_sha256": context.approved_snapshot_sha256,
            "natives": rows,
            "all_per_language_w1_w2b_w3_pass": all_pass,
        }),
    );
    assert_eq!(context.targets.len(), 3);
    assert!(
        all_pass,
        "spawn_prepared W1/W2b/W3 failed for at least one native lifecycle artifact"
    );
}

#[test]
fn b3_preflight_denials_and_rechecks_are_zero_spawn() {
    let mut rows = Vec::new();
    let fixture = native_fixture("deny");

    // Initial artifact digest mismatch.
    let bad = adapter_entry(
        "rust",
        &fixture.launcher,
        &fixture.artifact,
        fixture._dir.path(),
        &zeros64(),
        &fixture.adapter_digest,
        Vec::new(),
        5000,
    );
    let result = prepare_execution(
        &bad,
        &fixture.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    );
    let (stage, reason) = rejection_parts(result);
    rows.push(json!({"case":"artifact_digest_mismatch","stage":stage,"reason":reason}));

    // Missing artifact is a stat-stage denial.
    let missing = fixture._dir.path().join("missing-artifact");
    let bad = adapter_entry(
        "rust",
        &fixture.launcher,
        &missing,
        fixture._dir.path(),
        &zeros64(),
        &fixture.adapter_digest,
        Vec::new(),
        5000,
    );
    let (stage, reason) = rejection_parts(prepare_execution(
        &bad,
        &fixture.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    ));
    rows.push(json!({"case":"artifact_missing","stage":stage,"reason":reason}));

    // Artifact outside the approved cwd is containment denial.
    let outside_dir = TempDir::new("outside-cwd");
    let outside = compile_source(
        outside_dir.path(),
        "outside-artifact",
        &SLEEPER_ARTIFACT.replace(
            "MARKER_LITERAL",
            &format!("{:?}", outside_dir.path().join("m").to_string_lossy()),
        ),
    );
    let outside_digest = sha256_file(&outside);
    let bad = adapter_entry(
        "rust",
        &fixture.launcher,
        &outside,
        fixture._dir.path(),
        &outside_digest,
        &fixture.adapter_digest,
        Vec::new(),
        5000,
    );
    let (stage, reason) = rejection_parts(prepare_execution(
        &bad,
        &fixture.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    ));
    rows.push(json!({"case":"artifact_outside_cwd","stage":stage,"reason":reason}));

    // Executable-mode artifacts must be native images.  A shell script is
    // exactly pinned as bytes, but its interpreter would be outside both the
    // pinned script runtime and the minimal launcher runtime.
    let scripted = fixture._dir.path().join("scripted-artifact");
    fs::write(&scripted, "#!/bin/sh\nexit 0\n").unwrap();
    fs::set_permissions(&scripted, fs::Permissions::from_mode(0o700)).unwrap();
    let scripted_digest = sha256_file(&scripted);
    let bad = adapter_entry(
        "rust",
        &fixture.launcher,
        &scripted,
        fixture._dir.path(),
        &scripted_digest,
        &fixture.adapter_digest,
        Vec::new(),
        5000,
    );
    let (stage, reason) = rejection_parts(prepare_execution(
        &bad,
        &fixture.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    ));
    rows.push(json!({"case":"artifact_not_native","stage":stage,"reason":reason}));

    // Runtime owner-exec denial.
    let noexec = fixture._dir.path().join("launcher-noexec");
    fs::copy(&fixture.launcher, &noexec).unwrap();
    fs::set_permissions(&noexec, fs::Permissions::from_mode(0o600)).unwrap();
    let noexec_digest = sha256_file(&noexec);
    let adapter_digest = declaration_digest("rust", "executable", &noexec_digest);
    let bad = adapter_entry(
        "rust",
        &noexec,
        &fixture.artifact,
        fixture._dir.path(),
        &fixture.artifact_digest,
        &adapter_digest,
        Vec::new(),
        5000,
    );
    let (stage, reason) = rejection_parts(prepare_execution(
        &bad,
        &noexec_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    ));
    rows.push(json!({"case":"runtime_owner_exec","stage":stage,"reason":reason}));

    // Setuid/setgid runtime denial.
    let setid = fixture._dir.path().join("launcher-setid");
    fs::copy(&fixture.launcher, &setid).unwrap();
    fs::set_permissions(&setid, fs::Permissions::from_mode(0o4755)).unwrap();
    let setid_digest = sha256_file(&setid);
    let adapter_digest = declaration_digest("rust", "executable", &setid_digest);
    let bad = adapter_entry(
        "rust",
        &setid,
        &fixture.artifact,
        fixture._dir.path(),
        &fixture.artifact_digest,
        &adapter_digest,
        Vec::new(),
        5000,
    );
    let setid_mode = fs::metadata(&setid).unwrap().mode();
    assert_ne!(
        setid_mode & 0o6000,
        0,
        "setid fixture bit must exist under harness sandbox: {setid_mode:o}"
    );
    match prepare_execution(&bad, &setid_digest, &BTreeMap::new(), &[], Vec::new(), allow_gate()) {
        Ok(_) => panic!("setid admission accepted with mode {setid_mode:o}"),
        Err(error) => rows.push(json!({"case":"runtime_setid","stage":error.stage(),"reason":error.reason(),"mode":format!("{setid_mode:o}")})),
    }

    // Final gate refusal consumes the permit without any process spawn.
    let entry = fixture.entry(Vec::new(), 5000);
    let prepared = prepare_execution(
        &entry,
        &fixture.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        Box::new(|_| Err("gate_refused")),
    )
    .unwrap();
    let result = block_on(spawn_prepared(prepared));
    let error = result.expect_err("final gate must refuse");
    let no_child_after_gate = child_image_pids(&fixture.artifact).is_empty();
    rows.push(json!({"case":"final_gate_refusal","stage":error.stage(),"reason":error.reason(),"marker_absent":!fixture.marker.exists(),"child_artifact_image_absent":no_child_after_gate}));
    assert!(!fixture.marker.exists());
    assert!(no_child_after_gate);

    // Artifact mutation after prepare is a spawn-time recheck denial.
    let fixture2 = native_fixture("mutate-artifact");
    let entry = fixture2.entry(Vec::new(), 5000);
    let prepared = prepare_execution(
        &entry,
        &fixture2.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    )
    .unwrap();
    OpenOptions::new()
        .append(true)
        .open(&fixture2.artifact)
        .unwrap()
        .write_all(b"mutated")
        .unwrap();
    let result = block_on(spawn_prepared(prepared));
    let error = result.expect_err("artifact mutation must refuse");
    rows.push(json!({"case":"artifact_mutated_after_prepare","stage":error.stage(),"reason":error.reason(),"marker_absent":!fixture2.marker.exists(),"child_artifact_image_absent":child_image_pids(&fixture2.artifact).is_empty()}));
    assert!(!fixture2.marker.exists());

    // Runtime mutation after prepare is a spawn-time recheck denial.
    let fixture3 = native_fixture("mutate-runtime");
    let entry = fixture3.entry(Vec::new(), 5000);
    let prepared = prepare_execution(
        &entry,
        &fixture3.runtime_digest,
        &BTreeMap::new(),
        &[],
        Vec::new(),
        allow_gate(),
    )
    .unwrap();
    OpenOptions::new()
        .append(true)
        .open(&fixture3.launcher)
        .unwrap()
        .write_all(b"x")
        .unwrap();
    let result = block_on(spawn_prepared(prepared));
    let error = result.expect_err("runtime mutation must refuse");
    rows.push(json!({"case":"runtime_mutated_after_prepare","stage":error.stage(),"reason":error.reason(),"marker_absent":!fixture3.marker.exists(),"child_artifact_image_absent":child_image_pids(&fixture3.artifact).is_empty()}));
    assert!(!fixture3.marker.exists());

    let evidence = json!({"artifact":"b3_preflight_zero_spawn","rows":rows});
    write_json_evidence("V25_B3_PREFLIGHT_OUT", evidence.clone());
    let rows = evidence["rows"].as_array().unwrap();
    let expect = |case: &str, stage: &str, reason: &str| {
        let row = rows.iter().find(|row| row["case"] == case).unwrap();
        assert_eq!(row["stage"], json!(stage), "{case} stage");
        assert_eq!(row["reason"], json!(reason), "{case} reason");
    };
    expect(
        "artifact_digest_mismatch",
        "preflight_validate",
        "artifact_digest_mismatch",
    );
    expect("artifact_missing", "preflight_stat", "artifact_missing");
    expect(
        "artifact_outside_cwd",
        "preflight_validate",
        "artifact_outside_cwd",
    );
    expect(
        "artifact_not_native",
        "preflight_validate",
        "artifact_not_native",
    );
    expect(
        "runtime_owner_exec",
        "preflight_validate",
        "runtime_owner_exec_required",
    );
    expect(
        "runtime_setid",
        "preflight_validate",
        "runtime_setid_forbidden",
    );
    expect("final_gate_refusal", "final_gate", "gate_refused");
    expect(
        "artifact_mutated_after_prepare",
        "spawn_recheck",
        "artifact_digest_mismatch",
    );
    expect(
        "runtime_mutated_after_prepare",
        "spawn_recheck",
        "runtime_digest_mismatch",
    );
}

fn pump_rlibs() -> (Vec<PathBuf>, PathBuf) {
    let exe = std::env::current_exe().unwrap();
    let deps = exe.parent().unwrap().to_path_buf();
    let mut matches: Vec<PathBuf> = fs::read_dir(&deps)
        .unwrap()
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .filter(|path| {
            let name = path.file_name().unwrap().to_string_lossy();
            name.starts_with("libpg_agent_pump-") && name.ends_with(".rlib")
        })
        .collect();
    matches.sort();
    assert!(
        !matches.is_empty(),
        "at least one current pump rlib in private target deps"
    );
    (matches, deps)
}

struct CompileProbe {
    rlib: String,
    success: bool,
    error_codes: Vec<String>,
    stderr: String,
    stderr_sha256: String,
}

fn compile_fixture_source(source: &Path, out_dir: &Path) -> Vec<CompileProbe> {
    let (rlibs, deps) = pump_rlibs();
    let mut probes = Vec::new();
    for rlib in rlibs {
        let rlib_name = rlib.file_name().unwrap().to_string_lossy().into_owned();
        let probe_out = out_dir.join(format!("extern-{rlib_name}"));
        fs::create_dir_all(&probe_out).unwrap();
        let output = Command::new(rustc_path())
            .arg("--crate-type")
            .arg("lib")
            .arg("--emit=metadata")
            .arg("--edition=2024")
            .arg("--error-format=json")
            .arg("--cfg")
            .arg("feature=\"gate-fake\"")
            .arg("--extern")
            .arg(format!("pg_agent_pump={}", rlib.display()))
            .arg("-L")
            .arg(format!("dependency={}", deps.display()))
            .arg("--out-dir")
            .arg(&probe_out)
            .arg(source)
            .output()
            .expect("rustc fixture spawn");
        let stderr = String::from_utf8_lossy(&output.stderr).into_owned();
        let mut codes = Vec::new();
        for line in stderr.lines() {
            if let Ok(value) = serde_json::from_str::<J>(line) {
                if value.get("level").and_then(J::as_str) == Some("error") {
                    if let Some(code) = value
                        .get("code")
                        .and_then(|code| code.get("code"))
                        .and_then(J::as_str)
                    {
                        codes.push(code.to_owned());
                    }
                }
            }
        }
        probes.push(CompileProbe {
            rlib: rlib_name,
            success: output.status.success(),
            error_codes: codes,
            stderr_sha256: sha256_hex(stderr.as_bytes()),
            stderr,
        });
    }
    probes
}

#[test]
fn b3_compile_fail_negative_fixtures_have_exact_codes() {
    let dir = TempDir::new("compile-fail");
    let fixtures = root().join("v25/tests/fixtures/b3_compile_fail");
    let positive_source = dir.path().join("positive.rs");
    write_private(
        &positive_source,
        br#"use pg_agent_pump::preflight::PreparedExecution;
fn inspect(_: Option<&PreparedExecution>) {}
#[derive(Clone)]
struct Positive;
fn require_clone<T: Clone>() {}
pub fn positive_control() {
    inspect(None);
    require_clone::<Positive>();
}
"#,
        0o600,
    );
    let positive = compile_fixture_source(&positive_source, dir.path());
    assert!(
        !positive.is_empty(),
        "positive control needs at least one extern probe"
    );
    for probe in &positive {
        assert!(
            probe.success,
            "positive control must compile against {}: {}",
            probe.rlib, probe.stderr
        );
        assert!(
            probe.error_codes.is_empty(),
            "positive uncoded errors against {}",
            probe.rlib
        );
    }

    let mut rows = Vec::new();
    for (file, expected) in [
        ("b3_prepared_execution_no_clone.rs", "E0277"),
        ("b3_prepared_execution_private_construct.rs", "E0451"),
    ] {
        let probes = compile_fixture_source(&fixtures.join(file), dir.path());
        rows.push(json!({
            "fixture": file,
            "expected_error_code": expected,
            "extern_probes": probes.iter().map(|probe| json!({
                "rlib": probe.rlib,
                "success": probe.success,
                "error_codes": probe.error_codes,
                "stderr_sha256": probe.stderr_sha256,
            })).collect::<Vec<_>>(),
        }));
    }
    let evidence = json!({
        "artifact":"b3_compile_fail",
        "rustc": rustc_path(),
        "edition":"2024",
        "crate_type":"lib",
        "emit":"metadata",
        "feature":"gate-fake",
        "extern_profile_policy":"all libpg_agent_pump rlib profiles present in the private target are probed; outcomes must be uniform",
        "positive_control":{
            "extern_probes": positive.iter().map(|probe| json!({
                "rlib": probe.rlib,
                "compiled": probe.success,
                "error_codes": probe.error_codes,
                "stderr_sha256": probe.stderr_sha256,
            })).collect::<Vec<_>>(),
        },
        "negatives": rows,
    });
    write_json_evidence("V25_B3_COMPILE_FAIL_OUT", evidence.clone());
    for row in evidence["negatives"].as_array().unwrap() {
        let expected = row["expected_error_code"].as_str().unwrap();
        let probes = row["extern_probes"].as_array().unwrap();
        assert!(!probes.is_empty(), "negative fixture needs extern probes");
        for probe in probes {
            assert_eq!(
                probe["success"],
                json!(false),
                "{} probe {:?}",
                row["fixture"],
                probe["rlib"]
            );
            assert_eq!(
                probe["error_codes"],
                json!([expected]),
                "{} probe {:?}",
                row["fixture"],
                probe["rlib"]
            );
        }
    }
}

fn collect_rs_files(dir: &Path, out: &mut Vec<PathBuf>) {
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        if path.is_dir() {
            collect_rs_files(&path, out);
        } else if path.extension().and_then(|v| v.to_str()) == Some("rs") {
            out.push(path);
        }
    }
}

#[test]
fn b3_static_callsite_and_construction_audit() {
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut files = Vec::new();
    collect_rs_files(&src, &mut files);
    let mut violations = Vec::new();
    let mut preflight_run_once = 0_usize;
    for path in &files {
        let text = fs::read_to_string(path).unwrap();
        let name = path.file_name().unwrap().to_string_lossy();
        if name == "preflight.rs" {
            preflight_run_once += text.matches("run_once(").count();
        } else if name != "process_io.rs" && text.contains("run_once(") {
            violations.push(format!(
                "run_once outside approved files: {}",
                path.display()
            ));
        }
        if name != "preflight.rs" && text.contains("PreparedExecution {") {
            violations.push(format!(
                "PreparedExecution literal outside preflight: {}",
                path.display()
            ));
        }
    }
    assert_eq!(
        preflight_run_once, 1,
        "preflight must contain exactly one run_once handoff"
    );
    assert!(violations.is_empty(), "{violations:?}");
}
