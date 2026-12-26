//! Derive the parser coordinate from the locked dependency graph.
//!
//! The resolver must never self-report a parser coordinate that differs from
//! the crates it was actually compiled with. Cargo.lock is the build input;
//! a mismatch fails the build instead of producing a mislabelled binary.

use std::env;
use std::fs;
use std::path::PathBuf;

use sha2::{Digest, Sha256};

const WASMPARSER: &str = "0.263.0";
const WIT_PARSER: &str = "0.263.0";
const WASM_TOOLS: &str = "1.263.0";

fn package_version(lock: &str, package: &str) -> Option<String> {
    let mut name: Option<&str> = None;
    let mut version: Option<&str> = None;
    let finish = |name: Option<&str>, version: Option<&str>, wanted: &str| -> Option<String> {
        if name == Some(wanted) {
            version.map(str::to_string)
        } else {
            None
        }
    };
    for raw in lock.lines() {
        let line = raw.trim();
        if line == "[[package]]" {
            if let Some(found) = finish(name, version, package) {
                return Some(found);
            }
            name = None;
            version = None;
            continue;
        }
        if let Some(value) = line.strip_prefix("name = ") {
            name = Some(value.trim_matches('"'));
        } else if let Some(value) = line.strip_prefix("version = ") {
            version = Some(value.trim_matches('"'));
        }
    }
    finish(name, version, package)
}

fn sha256_hex(payload: &[u8]) -> String {
    let mut digest = Sha256::new();
    digest.update(payload);
    digest
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn main() {
    println!("cargo:rerun-if-changed=Cargo.lock");
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR"));
    let lock_path = manifest_dir.join("Cargo.lock");
    let lock_bytes = fs::read(&lock_path).expect("Cargo.lock must be readable");
    let lock_text = String::from_utf8(lock_bytes.clone()).expect("Cargo.lock must be UTF-8");

    let wasmparser = package_version(&lock_text, "wasmparser")
        .expect("wasmparser must be present in Cargo.lock");
    let wit_parser = package_version(&lock_text, "wit-parser")
        .expect("wit-parser must be present in Cargo.lock");

    assert_eq!(
        wasmparser, WASMPARSER,
        "Cargo.lock wasmparser must equal the pinned singleton version {WASMPARSER}"
    );
    assert_eq!(
        wit_parser, WIT_PARSER,
        "Cargo.lock wit-parser must equal the pinned singleton version {WIT_PARSER}"
    );

    let coordinate = format!(
        "wasmparser-{wasmparser}+wit-parser-{wit_parser}+wasm-tools-{WASM_TOOLS}"
    );
    println!("cargo:rustc-env=V29_WASMPARSER_VERSION={wasmparser}");
    println!("cargo:rustc-env=V29_WIT_PARSER_VERSION={wit_parser}");
    println!("cargo:rustc-env=V29_PARSER_COORDINATE={coordinate}");
    println!("cargo:rustc-env=V29_CARGO_LOCK_SHA256={}", sha256_hex(&lock_bytes));
}
