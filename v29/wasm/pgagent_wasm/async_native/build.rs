//! Compile the PostgreSQL C shim for the G9-2 execution set.
//!
//! The shim is the only place that touches `PG_FUNCTION_ARGS`, `PG_TRY` and
//! `ereport`. It is compiled against the same PostgreSQL headers the node runs
//! on. Failing to find `pg_config` fails the build, so no binary can exist that
//! silently skips the guard.

use sha2::{Digest, Sha256};
use std::io::Read;
use std::path::PathBuf;
use std::process::Command;

fn pg_config() -> PathBuf {
    for key in ["PGRX_PG_CONFIG_PATH", "PG_CONFIG"] {
        if let Ok(value) = std::env::var(key) {
            if !value.trim().is_empty() {
                return PathBuf::from(value);
            }
        }
    }
    if Command::new("pg_config").arg("--version").output().is_ok() {
        return PathBuf::from("pg_config");
    }
    panic!("pgagent_async_native: pg_config not found; set PGRX_PG_CONFIG_PATH");
}

fn query(config: &PathBuf, flag: &str) -> String {
    let output = Command::new(config)
        .arg(flag)
        .output()
        .unwrap_or_else(|err| panic!("pgagent_async_native: pg_config {flag}: {err}"));
    assert!(
        output.status.success(),
        "pgagent_async_native: pg_config {flag} exited {}",
        output.status
    );
    String::from_utf8_lossy(&output.stdout).trim().to_string()
}

// Qualification images built offline from the exact declared fixture bytes.
// Build input selects a location, not content or authority. No runtime lookup
// by path or environment variable; an unbundled build admits no image.
const AOT_DIR: &str = "G9_ASYNC_SEALED_AOT_DIR";
const AOT_TARGET: &str = "aarch64-apple-darwin";
const AOT_PROFILE: &str = "v29-wasm-async-admission-profile-v1";
const AOT_ENGINE: &str = "905bbab6d7c204b94ccaaef4047cd3e285e2b149229f9e664d4653edfef429e1";
const AOT_PINS: &[(&str, &str, &str, usize)] = &[
    ("a", "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973", "d36cd429b98b853baed0a09c41b329656c49035185f7ef6e153a19b2af24fb30", 440696),
    ("b", "715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd", "8c9b617d17ce54c568548ddf95ba6dcb2ea2d06e922184d5b7fb615233e4b52d", 440696),
    ("c17", "bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad", "6c2e93a92e185e25708d6b72193f23ffb2bd07963a8932994bd74e7fe056d41f", 76824),
    ("moonbit", "581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d", "e00445ded6774c40f7c8ad4d4eef9c087e09d2592066f5743f8a1060179f11ed", 181032),
];

fn bundle_sealed_images() {
    println!("cargo:rerun-if-env-changed={AOT_DIR}");
    let out = PathBuf::from(std::env::var_os("OUT_DIR").expect("OUT_DIR"));
    let mut generated = String::from("const SEALED_IMAGES: &[SealedImage] = &[\n");
    if let Some(dir) = std::env::var_os(AOT_DIR) {
        assert_eq!(std::env::var("TARGET").as_deref(), Ok(AOT_TARGET), "sealed AOT target mismatch");
        let root = PathBuf::from(dir);
        assert!(root.is_absolute(), "sealed AOT requires an absolute build directory");
        for &(name, raw_sha, image_sha, size) in AOT_PINS {
            let file_name = format!("{name}.cwasm");
            let source = root.join(&file_name);
            println!("cargo:rerun-if-changed={}", source.display());
            let file = std::fs::File::open(source).expect("sealed AOT input absent");
            assert!(file.metadata().expect("sealed AOT metadata").is_file(), "sealed AOT input not a file");
            let mut bytes = Vec::with_capacity(size);
            file.take(size as u64 + 1).read_to_end(&mut bytes).expect("sealed AOT input unreadable");
            assert!(bytes.len() == size && format!("{:x}", Sha256::digest(&bytes)) == image_sha,
                    "sealed AOT input mismatch: {name}");
            std::fs::write(out.join(&file_name), bytes).expect("stage exact sealed AOT bytes");
            generated.push_str(&format!(
                "SealedImage {{ raw_sha: {raw_sha:?}, image_sha: {image_sha:?}, engine: {AOT_ENGINE:?}, profile: {AOT_PROFILE:?}, bytes: include_bytes!({file_name:?}) }},\n"
            ));
        }
    }
    generated.push_str("];\n");
    std::fs::write(out.join("sealed_images.rs"), generated).expect("emit sealed AOT table");
}

fn main() {
    bundle_sealed_images();
    let config = pg_config();
    let server_include = query(&config, "--includedir-server");
    let pg_include = query(&config, "--includedir");
    let mut build = cc::Build::new();
    build
        .file("src/async_guard.c")
        .include(&server_include)
        .include(&pg_include)
        .warnings(true)
        .flag_if_supported("-Werror=implicit-function-declaration");
    build.compile("pgagent_async_guard");
    // A cdylib exports only Rust `no_mangle` symbols by default; the C wrapper
    // and the module magic must stay externally visible for PostgreSQL.
    // PostgreSQL modules resolve backend symbols at load time; the module is
    // not linked against the server binary.
    println!("cargo:rustc-link-arg-cdylib=-Wl,-undefined,dynamic_lookup");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,__execute_async_step_native_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,_Pg_magic_func");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,_pg_finfo__execute_async_step_native_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,__read_async_exec_diag_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,_pg_finfo__read_async_exec_diag_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,__execute_async_child_step_native_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,_pg_finfo__execute_async_child_step_native_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,__execute_async_vector_probe_wrapper");
    println!("cargo:rustc-link-arg-cdylib=-Wl,-exported_symbol,_pg_finfo__execute_async_vector_probe_wrapper");
    println!("cargo:rustc-cdylib-link-arg=-Wl,-install_name,@rpath/libpgagent_async_native.dylib");
    println!("cargo:rerun-if-changed=src/async_guard.c");
    println!("cargo:rerun-if-env-changed=PGRX_PG_CONFIG_PATH");
    println!("cargo:rerun-if-env-changed=PG_CONFIG");
}
