//! Build the PostgreSQL C guard shim for V29 G7-2.
//!
//! The shim is the only place that uses `PG_TRY`/`PG_CATCH`, an internal
//! subtransaction or SPI on the host-import path. It is compiled here with the
//! server headers of the PostgreSQL the extension is built against. The include
//! paths and the shim itself never reach a guest build: the wasm components are
//! produced by clang/wasm-tools and cargo in their own trees.
//!
//! This build script fails closed. If `pg_config` cannot be found or the C
//! shim cannot be compiled, the crate does not build, so no binary exists that
//! would silently answer host callbacks without a guard.

use std::path::{Path, PathBuf};
use std::process::Command;

use sha2::{Digest, Sha256};

fn pg_config_path() -> PathBuf {
    if let Ok(value) = std::env::var("PGRX_PG_CONFIG_PATH") {
        if !value.trim().is_empty() {
            return PathBuf::from(value);
        }
    }
    if let Ok(value) = std::env::var("PG_CONFIG") {
        if !value.trim().is_empty() {
            return PathBuf::from(value);
        }
    }
    // pgrx builds in this repository set PGRX_PG_CONFIG_PATH. The PATH lookup
    // keeps a plain `cargo build` working on a machine with PostgreSQL on PATH.
    if Command::new("pg_config").arg("--version").output().is_ok() {
        return PathBuf::from("pg_config");
    }
    panic!("pgagent_wasm: pg_config not found; set PGRX_PG_CONFIG_PATH for the C guard shim");
}

fn query(config: &Path, flag: &str) -> String {
    let output = Command::new(config)
        .arg(flag)
        .output()
        .unwrap_or_else(|err| panic!("pgagent_wasm: pg_config {flag} failed: {err}"));
    if !output.status.success() {
        panic!("pgagent_wasm: pg_config {flag} exited with {}", output.status);
    }
    let text = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if text.is_empty() {
        panic!("pgagent_wasm: pg_config {flag} returned no path");
    }
    text
}

fn collect_files(directory: &Path, out: &mut Vec<PathBuf>) {
    let mut entries: Vec<_> = std::fs::read_dir(directory)
        .unwrap_or_else(|err| panic!("pgagent_wasm: cannot read {}: {err}", directory.display()))
        .map(|entry| entry.expect("pgagent_wasm: invalid source directory entry").path())
        .collect();
    entries.sort();
    for path in entries {
        if path.is_dir() {
            collect_files(&path, out);
        } else if path.is_file() {
            out.push(path);
        }
    }
}

fn write_build_identity() {
    let crate_dir = PathBuf::from(std::env::var_os("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR"));
    let mut inputs = Vec::new();
    for name in ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs"] {
        let path = crate_dir.join(name);
        if path.is_file() {
            inputs.push(path);
        }
    }
    let source = crate_dir.join("src");
    let mut rust_files = Vec::new();
    collect_files(&source, &mut rust_files);
    inputs.extend(rust_files.into_iter().filter(|path| {
        path.extension().is_some_and(|extension| extension == "rs" || extension == "c")
    }));
    for name in [
        "expected_contract_manifest.json",
        "runtime_manifest.json",
        "host_expected_contract_manifest.json",
        "host_runtime_manifest.json",
        "host_import_ddl_manifest.json",
    ] {
        let path = crate_dir.join(name);
        if path.is_file() {
            inputs.push(path);
        }
    }
    collect_files(&crate_dir.join("contracts"), &mut inputs);
    inputs.sort_by(|left, right| {
        left.strip_prefix(&crate_dir).unwrap_or(left).cmp(right.strip_prefix(&crate_dir).unwrap_or(right))
    });
    let mut digest = Sha256::new();
    for path in inputs {
        let relative = path.strip_prefix(&crate_dir).expect("build input outside crate");
        digest.update(relative.to_string_lossy().as_bytes());
        digest.update([0]);
        digest.update(std::fs::read(&path).expect("pgagent_wasm: cannot read build identity input"));
        digest.update([0]);
    }
    let identity = format!("{:x}", digest.finalize());
    let out = PathBuf::from(std::env::var_os("OUT_DIR").expect("OUT_DIR"));
    std::fs::write(
        out.join("native_build_identity.rs"),
        format!("pub const NATIVE_BUILD_DIGEST: &str = \"{identity}\";\n"),
    )
    .expect("pgagent_wasm: cannot write native build identity");
}

fn main() {
    println!("cargo:rerun-if-changed=src/pg_guard.c");
    println!("cargo:rerun-if-changed=src");
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=host_runtime_manifest.json");
    println!("cargo:rerun-if-changed=host_expected_contract_manifest.json");
    println!("cargo:rerun-if-changed=host_import_ddl_manifest.json");
    println!("cargo:rerun-if-changed=expected_contract_manifest.json");
    println!("cargo:rerun-if-changed=runtime_manifest.json");
    println!("cargo:rerun-if-changed=contracts");
    println!("cargo:rerun-if-changed=Cargo.toml");
    println!("cargo:rerun-if-changed=Cargo.lock");
    println!("cargo:rerun-if-changed=rust-toolchain.toml");
    println!("cargo:rerun-if-env-changed=PGRX_PG_CONFIG_PATH");
    println!("cargo:rerun-if-env-changed=PG_CONFIG");
    write_build_identity();

    // Only the pg18 extension build carries the C guard. A host-side helper
    // that includes `runtime.rs` has no PostgreSQL and must not compile it.
    if std::env::var_os("CARGO_FEATURE_PG18").is_none() {
        return;
    }

    let config = pg_config_path();
    let server_include = query(&config, "--includedir-server");
    let common_include = query(&config, "--includedir");

    cc::Build::new()
        .file("src/pg_guard.c")
        .include(&server_include)
        .include(&common_include)
        .flag_if_supported("-Wno-unused-parameter")
        .flag_if_supported("-Wno-declaration-after-statement")
        .warnings(true)
        .compile("pgagent_wasm_pg_guard");

    println!("cargo:rerun-if-changed={server_include}");
}
