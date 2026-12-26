#![allow(dead_code)]

use std::fs;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

use sha2::{Digest, Sha256};

static NEXT_SCRATCH: AtomicUsize = AtomicUsize::new(0);

pub fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(4)
        .expect("workspace root")
        .to_path_buf()
}

pub fn seed() -> u64 {
    std::env::var("PG_AGENT_C2_SEED")
        .ok()
        .and_then(|raw| raw.parse().ok())
        .unwrap_or(0)
}

pub fn run<F: std::future::Future>(future: F) -> F::Output {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("c2 shared current-thread runtime")
        .block_on(future)
}

pub fn scratch(module: &str, name: &str) -> PathBuf {
    let serial = NEXT_SCRATCH.fetch_add(1, Ordering::Relaxed);
    let root = std::env::temp_dir().join(format!(
        "c2-{module}-{name}-{}-{serial}",
        std::process::id()
    ));
    fs::create_dir(&root).expect("c2 shared scratch create");
    fs::set_permissions(&root, fs::Permissions::from_mode(0o700)).expect("c2 shared scratch mode");
    root
}

pub fn cleanup(root: &Path) {
    let _ = fs::remove_dir_all(root);
}

pub fn sha256_hex(raw: &[u8]) -> String {
    Sha256::digest(raw)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

pub fn sha256_file(path: &Path) -> String {
    sha256_hex(&fs::read(path).expect("c2 sha256 file read"))
}

pub fn write_private_new(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    use std::io::Write;

    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
        let _ = fs::set_permissions(parent, fs::Permissions::from_mode(0o700));
    }
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    fs::set_permissions(path, fs::Permissions::from_mode(0o600))?;
    Ok(())
}

pub fn json_bytes(value: &serde_json::Value) -> Vec<u8> {
    serde_json::to_vec_pretty(value).expect("c2 json encode")
}

pub fn canonical_json_bytes(value: &serde_json::Value) -> Vec<u8> {
    serde_json::to_vec(value).expect("c2 canonical json encode")
}


pub fn run_python_oracle(module: &str, label: &str, script: &str) -> serde_json::Value {
    let root = scratch(module, label);
    let package = root.join("psycopg2");
    fs::create_dir(&package).expect("python oracle stub package");
    fs::write(
        package.join("__init__.py"),
        "class Error(Exception): pass\nclass DatabaseError(Error): pass\ndef connect(*args, **kwargs): raise RuntimeError('stub psycopg2 connect unavailable')\n",
    )
    .expect("python oracle stub init");
    fs::write(
        package.join("extensions.py"),
        "TRANSACTION_STATUS_IDLE = 0\n",
    )
    .expect("python oracle stub extensions");
    fs::write(
        package.join("extras.py"),
        "class Json:\n    def __init__(self, value): self.value = value\n",
    )
    .expect("python oracle stub extras");
    let script_path = root.join("oracle_probe.py");
    fs::write(&script_path, script).expect("python oracle script write");
    let repo = repo_root();
    let path = std::env::var("PATH").unwrap_or_else(|_| "/usr/bin:/bin".to_owned());
    let output = std::process::Command::new("python3")
        .arg(&script_path)
        .current_dir(&repo)
        .env_clear()
        .env("PATH", path)
        .env("PYTHONPATH", &root)
        .output()
        .expect("python oracle process spawn");
    let stdout = String::from_utf8_lossy(&output.stdout).to_owned();
    let stderr = String::from_utf8_lossy(&output.stderr).to_owned();
    if !output.status.success() {
        panic!("python oracle {label} failed status={:?}: {stderr}\nstdout={stdout}", output.status.code());
    }
    cleanup(&root);
    serde_json::from_str(&stdout)
        .unwrap_or_else(|error| panic!("python oracle {label} json parse: {error}; stdout={stdout}; stderr={stderr}"))
}
