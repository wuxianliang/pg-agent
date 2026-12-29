#!/usr/bin/env python3
"""V29 G5 WP4 gate: fresh guest instances, empty imports, and hard budgets.

The test process compiles an echo WAT with wasm-tools 1.264.0 into scratch.
Firewall, cancel, and FATAL cases stay out of this gate.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

import resolver_pin  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    PROFILE_ID,
    SCHEMA_ID,
    admission_context_digest,
    admission_id,
    append_custom_section,
    build_envelope,
    inspect,
)
from v29.wasm.pgagent_wasm.approval import dumps, revoke_envelope  # noqa: E402

CRATE = ROOT / "v29/wasm/pgagent_wasm"
WIT = CRATE / "contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
CONTRACT_PATH = CRATE / "contracts/pgagent-fiber-core-1.0.0-fiber/contract.json"
RUNTIME_MANIFEST = CRATE / "runtime_manifest.json"
PACKAGE = ROOT / "v29/.scratch/g5-executor-wp1/package"
SCRATCH = ROOT / "v29/.scratch/g5-executor-wp4"
TARGET = SCRATCH / "target"
PG_CONFIG = "/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
RESOLVER_DIGEST = "b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507"
CONTEXT = "cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b"
SURFACE = "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334"
ABI = CONTRACT_ID
POLICY = "ab" * 32
BUILDER = "builder.v1"
BYTE_CEILING = 1024 * 1024
MEMORY_CEILING = 16 * 1024 * 1024
TABLE_CEILING = 1024
FROZEN = (
    "v29/wasm/pgagent_wasm/sql/schema.sql",
    "v29/wasm/pgagent_wasm/ddl_manifest.json",
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json",
    "v29/wasm/pgagent_wasm/contracts",
    "v29/wasm/pgagent_wasm/resolver",
    "v29/wasm/pgagent_wasm/src/resolver.rs",
    "docs/designs/v29-g0/sql/0006_wasm.sql",
)
# The reviewed parser-v2 re-pin was committed after this G6 baseline. Post-commit
# gates must compare the committed range, not `git diff HEAD`, which is empty.
G6_BASELINE_COMMIT = "b1f63b71109324407304b884832416cab2990860"
# parser-v2 re-pins the admission surface to wasmparser/wit-parser 0.264.0 and
# wasm-tools 1.264.0. The frozen-path assertion keeps its original meaning --
# "nothing outside the reviewed change set moved" -- by pinning the exact bytes
# of every re-pinned file and requiring the frozen step 14/15 bytes to stay put.
FROZEN_REPIN_SHA256 = {
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json":
        "ffcf32d0b0c40b0e89ca980b247f6a6ff49fb61ef84254532b4db438a2224b29",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/contract.json":
        "07cf4ba82306aa1eacda34b7c3371765d85856d55167d959a96abb6866c61918",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/provenance.md":
        "5aca572466f750f52424f0bc79a8cb7d4de3373c1edc268fe13c10a48934ad32",
    "v29/wasm/pgagent_wasm/resolver/Cargo.lock":
        "6951380de873fd3d656cf51922e21a5aaf50ba968dd22e2c3952794117409c1d",
    "v29/wasm/pgagent_wasm/resolver/Cargo.toml":
        "d9a05f8372173a47385beca73a274bb58d64af7e38c1b2a0c568ad2e9b6d27a2",
    "v29/wasm/pgagent_wasm/resolver/build.py":
        "685210e71c1c7b9737d56b3bdadfe10b18844ab93683c61a17cc196a6c61ebbf",
    "v29/wasm/pgagent_wasm/resolver/build.rs":
        "29e39dcdd7f88c3f8f0c0cf4a7071798f5d382a6247d7aa6b3b1c7f497ab99de",
    "v29/wasm/pgagent_wasm/resolver/resolver_pin.py":
        "de94bc54f50bc023fcafc094ac4ded6d2e06cf0f80c5ef39b610217fabaa8a9f",
    "v29/wasm/pgagent_wasm/resolver/src/main.rs":
        "cf231c19c6bcd20466177b33b46d769d981d0c10b2ee4abefebaa2c786cc72ea",
    "v29/wasm/pgagent_wasm/resolver/src/pgagent_component.rs":
        "0e8498eb540f257ca545c527c5a7146b98ac679630ffcef3edbd33dcb6885e12",
    "v29/wasm/pgagent_wasm/src/resolver.rs":
        "d248d100110819ae25a81442094cf08ae42aad9d71f559df86ae0811e499deb5",
    # G7-1: additive host world and independent host resolver binary. Core
    # resolver bytes/digests and all previous frozen entries stay unchanged.
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/contract.json":
        "0187eaf461505022b082194add0174a2271294a78bd6e65852c3b0bf21d67f48",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit":
        "8729f53b0fe657cfc93f653d069d34b52d88bdb77ea05e0c37c30ab1b6ef7775",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/provenance.md":
        "94a8d1ffd8db165fbb161b83a692906299cc1b3035300540de752e681eb13f36",
    "v29/wasm/pgagent_wasm/resolver/src/bin/pgagent_wasm_resolver.rs":
        "c191915f70efdc39d87b3924aa74e230e895d2b546b4bcc587a15eb28a14ccb1",
}
FROZEN_UNCHANGED_SHA256 = {
    "v29/wasm/pgagent_wasm/sql/schema.sql":
        "c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6",
    "v29/wasm/pgagent_wasm/ddl_manifest.json":
        "b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50",
    "docs/designs/v29-g0/sql/0006_wasm.sql":
        "62af1d80fe3464459152d519d1154452ae43b7c7930d61a29f6b9cd42196ea7f",
}
CASES = 0
RECEIPT_ROWS = 0

ECHO_WAT = """(module
  (type (func (param i32 i32) (result i32)))
  (type (func (param i32)))
  (type (func (param i32 i32 i32 i32) (result i32)))
  (type (func))
  (memory (export "cm32p2_memory") 1 1)
  (global $bump (mut i32) (i32.const 8192))
  (global $saved (mut i32) (i32.const 0))
  (func (export "cm32p2||step") (param $ptr i32) (param $len i32) (result i32)
    (local $i i32)
    (if (i32.eqz (global.get $saved))
      (then
        (global.set $saved (local.get $len))
        (loop $copy
          (if (i32.lt_u (local.get $i) (local.get $len))
            (then
              (i32.store8
                (i32.add (i32.const 32) (local.get $i))
                (i32.load8_u (i32.add (local.get $ptr) (local.get $i))))
              (local.set $i (i32.add (local.get $i) (i32.const 1)))
              (br $copy))))))
    (i32.store8 (i32.const 0) (i32.const 0))
    (i32.store (i32.const 4) (i32.const 32))
    (i32.store (i32.const 8) (global.get $saved))
    (i32.const 0))
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_realloc") (param $old i32) (param $old_size i32) (param $align i32) (param $new i32) (result i32)
    (local $ptr i32)
    (if (i32.eqz (local.get $new))
      (then (return (i32.const 0))))
    (local.set $ptr
      (i32.and
        (i32.add (global.get $bump) (i32.sub (local.get $align) (i32.const 1)))
        (i32.xor (i32.sub (local.get $align) (i32.const 1)) (i32.const -1))))
    (global.set $bump (i32.add (local.get $ptr) (local.get $new)))
    (local.get $ptr))
  (func (export "cm32p2_initialize"))
)
"""

FUEL_WAT = """(module
  (memory (export "cm32p2_memory") 1 1)
  (global $bump (mut i32) (i32.const 8192))
  (func (export "cm32p2||step") (param i32 i32) (result i32)
    (loop $spin
      (i32.store (i32.const 64) (i32.add (i32.load (i32.const 64)) (i32.const 1)))
      (br $spin))
    i32.const 0)
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_realloc") (param i32 i32 i32 i32) (result i32)
    i32.const 1024)
  (func (export "cm32p2_initialize"))
)
"""

MEMORY_WAT = """(module
  (memory (export "cm32p2_memory") 257 257)
  (func (export "cm32p2||step") (param i32 i32) (result i32)
    i32.const 0)
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_realloc") (param i32 i32 i32 i32) (result i32)
    i32.const 0)
  (func (export "cm32p2_initialize"))
)
"""

TABLE_WAT = """(module
  (memory (export "cm32p2_memory") 1 1)
  (table 1025 1025 funcref)
  (func (export "cm32p2||step") (param i32 i32) (result i32)
    i32.const 0)
  (func (export "cm32p2||step_post") (param i32))
  (func (export "cm32p2_realloc") (param i32 i32 i32 i32) (result i32)
    i32.const 0)
  (func (export "cm32p2_initialize"))
)
"""

IMPORT_WAT = """(component
  (import "wasi:clocks/monotonic-clock@0.2.0" (func $now (result u64)))
)
"""

UNKNOWN_WAT = """(component
  (core module $M
    (func (export "f") (result i32)
      i32.const 1)
  )
  (core instance $I (instantiate $M))
  (func (export "other") (result u32)
    (canon lift (core func $I "f")))
)
"""


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def framed_surface(payload: bytes) -> str:
    return sha256(b"v29-wasm-admission-profile-v1/surface\x00" + payload)


def parse_response(payload: object) -> dict:
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, bytes):
        text = payload.decode()
    elif isinstance(payload, str):
        text = payload
    else:
        raise AssertionError(f"response type {type(payload).__name__}")
    document = json.loads(text)
    if not isinstance(document, dict) or text != dumps(document).decode():
        raise AssertionError(f"response is not canonical: {text!r}")
    return document


def call_function(connection, sql: str, payload: bytes) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(sql, (payload,))
        raw = cursor.fetchone()[0]
    connection.commit()
    return parse_response(raw)


def cbor_head(major: int, length: int) -> bytes:
    base = major << 5
    if length < 24:
        return bytes([base | length])
    if length < 256:
        return bytes([base | 24, length])
    if length < 65536:
        return bytes([base | 25]) + length.to_bytes(2, "big")
    if length < 2**32:
        return bytes([base | 26]) + length.to_bytes(4, "big")
    return bytes([base | 27]) + length.to_bytes(8, "big")


def cbor_uint(value: int) -> bytes:
    return cbor_head(0, value)


def cbor_bytes(value: bytes) -> bytes:
    return cbor_head(2, len(value)) + value


def cbor_text(value: str) -> bytes:
    raw = value.encode()
    return cbor_head(3, len(raw)) + raw


def cbor_map(items: dict[str, bytes]) -> bytes:
    pairs = sorted(((cbor_text(key), encoded) for key, encoded in items.items()), key=lambda item: item[0])
    out = cbor_head(5, len(pairs))
    for key, encoded in pairs:
        out += key + encoded
    return out


def budget_map(
    depth: int = 1,
    fuel: int = 10_000_000,
    memory: int = 65536,
    tables: int = TABLE_CEILING,
    limit: int = 1024,
    output: int | None = None,
) -> bytes:
    return cbor_map(
        {
            "depth": cbor_uint(depth),
            "fuel": cbor_uint(fuel),
            "input_bytes": cbor_uint(limit),
            "memory_bytes": cbor_uint(memory),
            "output_bytes": cbor_uint(limit if output is None else output),
            "table_elements": cbor_uint(tables),
        }
    )


def envelope(admission: str, logical: str, build: str, payload: bytes = b"v29", budget: bytes | None = None, extra: dict[str, bytes] | None = None) -> bytes:
    items = {
        "admission_id": cbor_text(admission),
        "budget": budget if budget is not None else budget_map(),
        "build_id": cbor_text(build),
        "input": cbor_bytes(payload),
        "logical_artifact_id": cbor_text(logical),
        "v": cbor_uint(1),
    }
    if extra:
        items.update(extra)
    return cbor_map(items)


def select_one(connection, label: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        check(cursor.fetchone()[0] == 1, f"SELECT 1 after {label}")
    connection.commit()


def receipt_count(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
        count = int(cursor.fetchone()[0])
    connection.commit()
    return count


def expects_receipt(document: dict) -> bool:
    return document.get("disposition") == "ok" or document.get("outcome") in {"trap", "denied"}


def native(connection, payload: bytes) -> dict:
    global RECEIPT_ROWS
    before = receipt_count(connection)
    document = call_function(connection, "SELECT pgagent_wasm._execute_step_native(%s)", payload)
    label = document.get("reason_code", document.get("disposition"))
    select_one(connection, str(label))
    after = receipt_count(connection)
    if expects_receipt(document):
        check(after == before + 1, f"receipt missing on {label}")
        RECEIPT_ROWS += 1
    else:
        check(after == before, f"receipt written on {label}")
    check(after == RECEIPT_ROWS, f"receipt total {after} on {label}")
    return document


def cas_put(root: Path, digest: str, payload: bytes) -> None:
    path = root / digest[:2] / digest
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.write_bytes(payload)
    os.chmod(path, 0o600)
    check((path.parent.stat().st_mode & 0o777) == 0o700, f"cas dir mode {digest[:2]}")
    check((path.stat().st_mode & 0o777) == 0o600, f"cas file mode {digest[:8]}")


def logical_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp4-" + name))


def build_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp4-build-" + name))


def attest_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp4-attest-" + name))


def declaration() -> bytes:
    return json.dumps(
        {
            "capabilities": [],
            "component": {"package": "pgagent:fiber-core", "version": "1.0.0", "world": "fiber"},
            "exports": ["step"],
            "imports": [],
            "profile": PROFILE_ID,
            "schema": SCHEMA_ID,
            "schema_version": 1,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode()


def wasm_tools(*args: str) -> None:
    completed = subprocess.run(["wasm-tools", *args], check=False, capture_output=True, text=True)
    if completed.returncode != 0:
        raise RuntimeError(f"wasm-tools {' '.join(args)} exit {completed.returncode}; {(completed.stderr or completed.stdout)[-2000:]}")


def compile_core(folder: Path, name: str, wat: str, declare: bool) -> bytes:
    wat_path = folder / f"{name}.wat"
    core = folder / f"{name}.core.wasm"
    embedded = folder / f"{name}.embedded.wasm"
    component = folder / f"{name}.wasm"
    wat_path.write_text(wat, encoding="utf-8")
    os.chmod(wat_path, 0o600)
    wasm_tools("parse", str(wat_path), "-o", str(core))
    wasm_tools("component", "embed", "--world", "fiber", str(WIT), str(core), "-o", str(embedded))
    wasm_tools("component", "new", "--reject-legacy-names", str(embedded), "-o", str(component))
    raw = component.read_bytes()
    if declare:
        raw = append_custom_section(raw, "pgagent:component", declaration())
        declared = folder / f"{name}.declared.wasm"
        declared.write_bytes(raw)
        os.chmod(declared, 0o600)
    for path in (core, embedded, component):
        if path.is_file():
            os.chmod(path, 0o600)
    return raw


def compile_component_text(folder: Path, name: str, wat: str) -> bytes:
    wat_path = folder / f"{name}.wat"
    component = folder / f"{name}.wasm"
    wat_path.write_text(wat, encoding="utf-8")
    os.chmod(wat_path, 0o600)
    wasm_tools("parse", str(wat_path), "-o", str(component))
    os.chmod(component, 0o600)
    return component.read_bytes()


def output_of(document: dict) -> bytes:
    check(document.get("disposition") == "ok", f"not ok {document}")
    raw = document.get("output_b64")
    check(isinstance(raw, str), f"output missing {document}")
    return base64.b64decode(raw)


def ensure_private(path: Path) -> None:
    SCRATCH.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SCRATCH, 0o700)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def toolchain_ready() -> bool:
    rustc = subprocess.run(["rustc", "+1.99.1", "--version"], check=False, capture_output=True, text=True)
    cargo = subprocess.run(["cargo", "+1.99.1", "--version"], check=False, capture_output=True, text=True)
    tools = subprocess.run(["wasm-tools", "--version"], check=False, capture_output=True, text=True)
    if rustc.returncode != 0 or "1.99.1" not in rustc.stdout:
        return False
    if cargo.returncode != 0 or tools.returncode != 0 or "1.264.0" not in tools.stdout:
        return False
    if not Path(PG_CONFIG).is_file():
        return False
    version = subprocess.run([PG_CONFIG, "--version"], check=False, capture_output=True, text=True)
    return version.returncode == 0 and "18.4" in version.stdout


def ensure_library() -> Path:
    built = TARGET / "release" / "libpgagent_wasm.dylib"
    sources = [CRATE / "Cargo.toml", CRATE / "Cargo.lock", RUNTIME_MANIFEST, *CRATE.joinpath("src").glob("*.rs")]
    fresh = built.is_file() and all(built.stat().st_mtime >= source.stat().st_mtime for source in sources if source.is_file())
    if not fresh:
        ensure_private(TARGET)
        env = os.environ.copy()
        env.update(
            {
                "RUSTUP_TOOLCHAIN": "1.99.1",
                "CARGO_NET_OFFLINE": "true",
                "CLANG_NO_DEFAULT_CONFIG": "1",
                "CARGO_INCREMENTAL": "0",
                "CARGO_TARGET_DIR": str(TARGET),
                "RUSTFLAGS": "-Clink-arg=-Wl,-undefined,dynamic_lookup",
                "PGRX_PG_CONFIG_PATH": PG_CONFIG,
            }
        )
        completed = subprocess.run(
            ["cargo", "+1.99.1", "build", "--release", "--offline", "--locked", "--no-default-features", "--features", "pg18"],
            cwd=CRATE,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        log = SCRATCH / "cargo-build.log"
        log.write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
        os.chmod(log, 0o600)
        if completed.returncode != 0 or not built.is_file():
            raise RuntimeError(f"cargo build exit {completed.returncode}; {(completed.stderr or completed.stdout)[-2000:]}")
    return built


def ensure_helper() -> Path:
    folder = SCRATCH / "cwasm-helper"
    source = folder / "src"
    ensure_private(folder)
    source.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(source, 0o700)
    runtime = (CRATE / "src" / "runtime.rs").resolve()
    cargo = """[package]
name = "wp4_cwasm"
version = "0.1.0"
edition = "2024"
publish = false

[dependencies]
wasmtime = { version = "=52.0.1", default-features = false, features = ["runtime", "cranelift", "component-model"] }
"""
    main = (
        "#[path = \"" + runtime.as_posix() + "\"]\nmod runtime;\n\n"
        "fn main() {\n"
        "    let mut args = std::env::args().skip(1);\n"
        "    let input = args.next().expect(\"input\");\n"
        "    let output = args.next().expect(\"output\");\n"
        "    let bytes = std::fs::read(&input).expect(\"read\");\n"
        "    match runtime::compile_component(&bytes) {\n"
        "        Ok(cwasm) => std::fs::write(&output, cwasm).expect(\"write\"),\n"
        "        Err(err) => {\n"
        "            eprintln!(\"{err}\");\n"
        "            std::process::exit(3);\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    cargo_path = folder / "Cargo.toml"
    main_path = source / "main.rs"
    if not cargo_path.is_file() or cargo_path.read_text(encoding="utf-8") != cargo:
        cargo_path.write_text(cargo, encoding="utf-8")
    if not main_path.is_file() or main_path.read_text(encoding="utf-8") != main:
        main_path.write_text(main, encoding="utf-8")
    os.chmod(cargo_path, 0o600)
    os.chmod(main_path, 0o600)
    binary = folder / "target" / "release" / "wp4_cwasm"
    fresh = binary.is_file() and binary.stat().st_mtime >= runtime.stat().st_mtime and binary.stat().st_mtime >= main_path.stat().st_mtime
    if fresh:
        return binary
    env = os.environ.copy()
    env.update({"RUSTUP_TOOLCHAIN": "1.99.1", "CARGO_NET_OFFLINE": "true", "CARGO_INCREMENTAL": "0"})
    if not (folder / "Cargo.lock").is_file():
        locked = subprocess.run(
            ["cargo", "+1.99.1", "generate-lockfile", "--offline"],
            cwd=folder,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        if locked.returncode != 0:
            raise RuntimeError(f"cwasm helper lock exit {locked.returncode}; {(locked.stderr or locked.stdout)[-2000:]}")
        os.chmod(folder / "Cargo.lock", 0o600)
    completed = subprocess.run(
        ["cargo", "+1.99.1", "build", "--release", "--offline", "--locked"],
        cwd=folder,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    log = SCRATCH / "cwasm-helper-build.log"
    log.write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
    os.chmod(log, 0o600)
    if completed.returncode != 0 or not binary.is_file():
        raise RuntimeError(f"cwasm helper build exit {completed.returncode}; {(completed.stderr or completed.stdout)[-2000:]}")
    os.chmod(binary, 0o700)
    return binary


def precompile(helper: Path, component: bytes, name: str) -> bytes:
    folder = SCRATCH / "guests"
    ensure_private(folder)
    source = folder / f"{name}.component.wasm"
    output = folder / f"{name}.cwasm"
    source.write_bytes(component)
    os.chmod(source, 0o600)
    completed = subprocess.run([str(helper), str(source), str(output)], check=False, capture_output=True)
    if completed.returncode != 0 or not output.is_file():
        detail = (completed.stderr or completed.stdout).decode(errors="replace")[-800:]
        raise AssertionError(f"precompile {name} rc={completed.returncode} {detail}")
    os.chmod(output, 0o600)
    return output.read_bytes()


def surface_digest(component: bytes) -> str:
    folder = SCRATCH / "guests"
    ensure_private(folder)
    binary = resolver_pin.pinned_resolver_binary()
    check(sha256(binary.read_bytes()) == RESOLVER_DIGEST, "pinned resolver binary digest")
    path = folder / "echo.surface.wasm"
    canonical = folder / "echo.surface.payload"
    path.write_bytes(component)
    os.chmod(path, 0o600)
    rc, _document, completed = resolver_pin.resolve(
        binary,
        path,
        WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_canonical=canonical,
    )
    check(rc == 0 and canonical.is_file(), f"echo surface rc={rc} {(completed.stderr or '')[-400:]}")
    os.chmod(canonical, 0o600)
    return framed_surface(canonical.read_bytes())


def restart(cluster: migrations.ScratchCluster) -> None:
    pg_ctl = str(cluster.install_dir / "bin" / "pg_ctl")
    migrations._run_copied_binary([pg_ctl, "-D", str(cluster.data_dir), "-m", "fast", "-w", "stop"], timeout=30)
    migrations._run_copied_binary(
        [
            pg_ctl,
            "-D",
            str(cluster.data_dir),
            "-l",
            str(cluster.root / "postgres.log"),
            "-o",
            f"-k {cluster.socket_dir} -c listen_addresses='' -p {cluster.port}",
            "-w",
            "start",
        ],
        timeout=90,
    )
    check((cluster.data_dir / "postmaster.pid").is_file(), "postmaster.pid is absent after restart")


def arm(connection, cas: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("LOAD 'pgagent_wasm'")
        cursor.execute("SELECT current_setting('pgagent_wasm.cas_root', true)")
        current = cursor.fetchone()[0]
    connection.commit()
    check(current == cas, f"cas root GUC is {current!r}")


def insert_artifact(cursor, logical: str, admission: str, artifact_digest: str, cas_digest: str) -> None:
    descriptor = b"v29-g5-wp4-descriptor"
    cursor.execute(
        """
        INSERT INTO pgagent_wasm.artifact (
          logical_artifact_id, admission_id, artifact_digest, descriptor_bytes, descriptor_digest,
          abi_coordinate, world, language, build_policy_digest, build_policy_version, cas_digest
        ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, 'fiber', 'rust', %s, 'v1', %s)
        """,
        (logical, admission, artifact_digest, descriptor, sha256(descriptor), ABI, POLICY, cas_digest),
    )


def insert_build(cursor, name: str, logical: str, engine: str, compiler: str, cwasm_digest: str) -> str:
    build = build_id(name)
    cursor.execute(
        """
        INSERT INTO pgagent_wasm.artifact_build (
          build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest,
          cwasm_digest, build_status, cas_digest
        ) VALUES (%s::uuid, %s::uuid, %s, %s, %s, 'sealed', %s)
        """,
        (build, logical, engine, compiler, cwasm_digest, cwasm_digest),
    )
    return build


def insert_attestation(cursor, name: str, build: str, logical: str, cwasm_digest: str, approval: str, builder: str) -> None:
    evidence = sha256(b"v29-g5-wp4-evidence")
    cursor.execute(
        """
        INSERT INTO pgagent_wasm.artifact_build_attestation (
          attestation_id, build_id, logical_artifact_id, cwasm_digest, approval_id, builder_identity, evidence_digest
        ) VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s::uuid, %s, %s)
        """,
        (attest_id(name), build, logical, cwasm_digest, approval, builder, evidence),
    )


def execution_envelope(admission: str, artifact: bytes, logical: str, builder: str) -> bytes:
    return dumps(
        {
            "admission_id": admission,
            "approved_builder_identity": builder,
            "artifact_b64": base64.b64encode(artifact).decode("ascii"),
            "build_policy_digest": POLICY,
            "build_policy_version": "v1",
            "logical_artifact_id": logical,
            "surface_digest": SURFACE,
            "v": 1,
        }
    )


def refused(document: dict, reason: str, entered: int) -> None:
    check(document.get("disposition") == "refused", f"{reason} disposition {document}")
    check(document.get("reason_code") == reason, f"{reason} got {document}")
    check(document.get("entered") == entered, f"{reason} entered {document}")
    check("output_b64" not in document, f"{reason} returned output {document}")


def stage_library(cluster: migrations.ScratchCluster, library: Path) -> None:
    migrations._stage_g5_executor_extension(cluster.install_dir)
    lib_dir = cluster.install_dir / "lib" / "postgresql"
    staged = [path for path in lib_dir.glob("pgagent_wasm.*") if path.suffix in {".dylib", ".so"} and path.is_file()]
    check(len(staged) == 1, f"staged libraries {len(staged)}")
    staged[0].write_bytes(library.read_bytes())
    os.chmod(staged[0], 0o600)
    check(staged[0].read_bytes() == library.read_bytes(), "staged library bytes")
    check((staged[0].stat().st_mode & 0o777) == 0o600, "staged library mode")


def static_sources() -> None:
    lib_rs = (CRATE / "src" / "lib.rs").read_text(encoding="utf-8")
    trust = (CRATE / "src" / "trust_chain.rs").read_text(encoding="utf-8")
    runtime = (CRATE / "src" / "runtime.rs").read_text(encoding="utf-8")
    executor = (CRATE / "src" / "executor.rs").read_text(encoding="utf-8")
    budget = (CRATE / "src" / "budget.rs").read_text(encoding="utf-8")
    check("wasmtime::" not in lib_rs and "Instance::" not in lib_rs, "lib.rs names the guest runtime")
    check("wasmtime::" not in trust and "Instance::" not in trust and "Linker::" not in trust, "trust chain instantiates")
    check("GUEST_ENTRIES.load" in trust and "fetch_add" not in trust and "GUEST_ENTRIES.store" not in trust, "trust chain writes the guest counter")
    check("epoch_interruption(true)" in runtime and "consume_fuel(true)" in runtime, "runtime switches")
    check("signals_based_traps(false)" in runtime and "macos_use_mach_ports(false)" in runtime, "signal traps stay off")
    check("Linker::<HostState>::new" in executor and "wasi" not in executor.lower(), "linker is not empty or links WASI")
    check("step_receipt_append" not in executor and "catch_unwind" not in executor, "executor writes a receipt or catches a fatal")
    check("1_000_000_000" in budget and "65_536" in budget and "DEPTH_CEILING: u64 = 1" in budget, "budget ceilings")
    for name in ("lib.rs", "trust_chain.rs", "runtime.rs", "executor.rs", "budget.rs", "firewall.rs", "receipt.rs"):
        check("catch_unwind" not in (CRATE / "src" / name).read_text(encoding="utf-8"), f"catch_unwind in {name}")


def apply_wp5_scratch() -> None:
    """Point this process at a WP5 scratch root when the driver sets one."""
    global SCRATCH, TARGET
    scratch = os.environ.get("G5_WP5_SCRATCH")
    if not scratch:
        return
    SCRATCH = Path(scratch)
    target = os.environ.get("G5_WP5_TARGET")
    TARGET = Path(target) if target else SCRATCH / "target"


def main(*, embedded: bool = False) -> int:
    global CASES, RECEIPT_ROWS
    CASES = 0
    RECEIPT_ROWS = 0
    apply_wp5_scratch()
    if not embedded and sys.argv[1:]:
        print("usage: test_g5_executor_budget.py", file=sys.stderr)
        return 2
    if not toolchain_ready():
        print("toolchain_incomplete", file=sys.stderr)
        return 2
    changed: set[str] = set()
    for command in (
        ["git", "diff", "--name-only", G6_BASELINE_COMMIT, "HEAD", "--", *FROZEN],
        ["git", "diff", "--name-only", "HEAD", "--", *FROZEN],
    ):
        diff = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        check(diff.returncode == 0, "the frozen-path diff could not be read")
        changed.update(line.strip() for line in diff.stdout.splitlines() if line.strip())
    check(changed == set(FROZEN_REPIN_SHA256), f"frozen path change set drifted: {sorted(changed)}")
    for relative, digest in FROZEN_REPIN_SHA256.items():
        check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
              f"re-pinned frozen bytes drifted: {relative}")
    for relative, digest in FROZEN_UNCHANGED_SHA256.items():
        check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
              f"frozen bytes drifted: {relative}")
    static_sources()
    package_libs = [path for path in PACKAGE.rglob("*") if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file()]
    check(len(package_libs) == 1, f"package libraries {len(package_libs)}")
    package_before = package_libs[0].read_bytes()
    library = ensure_library()
    helper = ensure_helper()
    guest_dir = SCRATCH / "guests"
    ensure_private(guest_dir)
    echo = compile_core(guest_dir, "echo", ECHO_WAT, True)
    check(len(echo) <= 65536, "echo exceeds the component ceiling")
    check(surface_digest(echo) == SURFACE, "echo surface digest")
    check(admission_context_digest() == CONTEXT, "admission context pin")
    info = inspect(echo)
    check(info["abi_coordinate"] == ABI, f"echo abi {info['abi_coordinate']}")
    variants = {
        "fuel": compile_core(guest_dir, "fuel", FUEL_WAT, False),
        "memory": compile_core(guest_dir, "memory", MEMORY_WAT, False),
        "table": compile_core(guest_dir, "table", TABLE_WAT, False),
        "import": compile_component_text(guest_dir, "import", IMPORT_WAT),
        "unknown": compile_component_text(guest_dir, "unknown", UNKNOWN_WAT),
    }
    cwasm = {name: precompile(helper, payload, name) for name, payload in {"echo": echo, **variants}.items()}
    manifest = json.loads(RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    check(manifest["engine"]["epoch_interruption"] == "on" and manifest["engine"]["fuel"] == "on" and manifest["engine"]["wasi"] == "off", "runtime manifest switches")
    engine = manifest["engine_fingerprint"]
    compiler = manifest["compiler_options_digest"]

    scratch_cas = SCRATCH / "cas"
    ensure_private(scratch_cas)
    migrations.SCRATCH_ROOT = SCRATCH
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-executor-budget")
    handles = []
    try:
        stage_library(cluster, library)
        check((cluster.root.stat().st_mode & 0o777) == 0o700, "scratch cluster root mode")
        registry = migrations._load_step_registry(profile="g5")
        bootstrap = cluster.connect()
        handles.append(bootstrap)
        version, version_num = migrations._check_server_version(bootstrap)
        check(version_num == 180004, f"server version {version}")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"applied chain {applied}")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.requests")
            requests_before = int(cursor.fetchone()[0])
            database = cluster.database
            cursor.execute("ALTER DATABASE " + database + " SET pgagent_wasm.cas_root = %s", (str(scratch_cas),))
        bootstrap.commit()
        bootstrap.close()
        handles.remove(bootstrap)
        bootstrap = cluster.connect()
        handles.append(bootstrap)
        arm(bootstrap, str(scratch_cas))

        loader_login = "v29t_" + uuid.uuid4().hex[:12]
        migration_login = "v29t_" + uuid.uuid4().hex[:12]
        executor_login = "v29t_" + uuid.uuid4().hex[:12]
        with bootstrap.cursor() as cursor:
            for login, group in (
                (loader_login, "v29_loader_admin"),
                (migration_login, "v29_migration_admin"),
                (executor_login, "v29_wasm_executor"),
            ):
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
                cursor.execute("GRANT " + group + " TO " + login)
        bootstrap.commit()
        migration = cluster.connect(login=migration_login)
        handles.append(migration)
        contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
        registered = call_function(
            migration,
            "SELECT pgagent_wasm.expected_contract_register(%s)",
            dumps(
                {
                    "contract_document_digest": sha256(CONTRACT_PATH.read_bytes()),
                    "contract_id": CONTRACT_ID,
                    "expected_surface_digest": contract["expected_surface_digest"],
                    "expected_wit_source_digest": contract["expected_wit_source_digest"],
                    "package": "pgagent:fiber-core",
                    "parser_coordinate": PARSER,
                    "surface_model_version": 1,
                    "v": 1,
                    "version": "1.0.0",
                    "world": "fiber",
                }
            ),
        )
        check(registered["disposition"] == "committed", f"contract register {registered}")
        check(contract["expected_surface_digest"] == SURFACE, "surface pin")
        loader = cluster.connect(login=loader_login)
        handles.append(loader)
        admitted = call_function(
            loader,
            "SELECT pgagent_wasm.artifact_admit(%s)",
            build_envelope(echo, surface_digest=SURFACE, resolver_digest=RESOLVER_DIGEST),
        )
        expected_admission = str(admission_id(CONTEXT, info["artifact_digest"], CONTRACT_ID))
        check(admitted["disposition"] == "committed" and admitted["admission_id"] == expected_admission, f"admit {admitted}")
        cas_put(scratch_cas, info["artifact_digest"], echo)
        logical = logical_id("echo")
        approved = call_function(
            loader,
            "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
            execution_envelope(expected_admission, echo, logical, BUILDER),
        )
        check(approved["disposition"] == "committed", f"approve {approved}")
        approval = approved["approval_id"]
        digests = {name: sha256(payload) for name, payload in cwasm.items()}
        for name, payload in cwasm.items():
            cas_put(scratch_cas, digests[name], payload)
        oversized = b"\x00" * 65537
        oversized_digest = sha256(oversized)
        cas_put(scratch_cas, oversized_digest, oversized)
        check(len(oversized) == 65537, "oversized length")
        with bootstrap.cursor() as cursor:
            insert_artifact(cursor, logical, expected_admission, info["artifact_digest"], info["artifact_digest"])
            insert_artifact(cursor, logical_id("oversized"), expected_admission, info["artifact_digest"], oversized_digest)
            for name in ("echo", "fuel", "memory", "table", "import", "unknown"):
                build = insert_build(cursor, name, logical, engine, compiler, digests[name])
                insert_attestation(cursor, name, build, logical, digests[name], approval, BUILDER)
        bootstrap.commit()
        builds = {}
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT build_id::text FROM pgagent_wasm.artifact_build")
            rows = [row[0] for row in cursor.fetchall()]
        check(len(rows) == 6, f"build rows {len(rows)}")
        for name in ("echo", "fuel", "memory", "table", "import", "unknown"):
            builds[name] = build_id(name)
            check(builds[name] in rows, f"missing build {name}")

        def run_native(name: str, payload: bytes, budget: bytes | None = None, admission: str = expected_admission, logical_name: str = logical) -> dict:
            return native(bootstrap, envelope(admission, logical_name, builds.get(name, build_id(name)), payload, budget))

        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            backend_pid = int(cursor.fetchone()[0])
            cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals")
            approvals_before = int(cursor.fetchone()[0])
        first = run_native("echo", b"one")
        check(output_of(first) == b"one", f"echo one {first}")
        check(first["entered"] == 1, f"echo entered {first}")
        check(first["backend_pid"] == backend_pid, f"backend pid {first} != {backend_pid}")
        check(len(first["step_execution_id"]) == 36, f"step id {first}")
        second = run_native("echo", b"two")
        check(output_of(second) == b"two", f"fresh instance saw the first memory {second}")
        check(first["step_execution_id"] != second["step_execution_id"], "replay reused a step id")
        replay = run_native("echo", b"two")
        check(output_of(replay) == b"two", f"replay output {replay}")
        check(replay["step_execution_id"] not in {first["step_execution_id"], second["step_execution_id"]}, "third id collided")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals")
            approvals_after = int(cursor.fetchone()[0])
            cursor.execute("SELECT state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s::uuid", (approval,))
            state = cursor.fetchone()[0]
        check(approvals_after == approvals_before, "success created an approval")
        check(state == "active", f"approval state {state}")
        check(receipt_count(bootstrap) == RECEIPT_ROWS, "receipt after success")

        executor = cluster.connect(login=executor_login)
        handles.append(executor)
        stepped = call_function(executor, "SELECT pgagent_wasm.execute_step(%s)", envelope(expected_admission, logical, builds["echo"], b"step"))
        check(output_of(stepped) == b"step", f"execute_step output {stepped}")
        with executor.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            executor_pid = int(cursor.fetchone()[0])
        check(stepped["backend_pid"] == executor_pid, f"execute_step pid {stepped} != {executor_pid}")
        select_one(executor, "execute_step success")
        RECEIPT_ROWS += 1
        check(receipt_count(bootstrap) == RECEIPT_ROWS, "receipt after execute_step success")
        masked = call_function(executor, "SELECT pgagent_wasm.execute_step(%s)", b"\x00")
        check(masked["reason_code"] == "executor_unwired", f"execute_step mask {masked}")
        select_one(executor, "execute_step mask")

        imported = run_native("import", b"wasi")
        refused(imported, "import_refused", 0)
        unknown = run_native("unknown", b"other")
        refused(unknown, "unknown_export", 0)
        fueled = run_native("fuel", b"spin", budget_map(fuel=5_000_000, memory=MEMORY_CEILING))
        refused(fueled, "fuel_exhausted", 1)
        memoried = run_native("memory", b"mem", budget_map(memory=MEMORY_CEILING))
        refused(memoried, "memory_exceeded", 0)
        tabled = run_native("table", b"tab", budget_map(memory=MEMORY_CEILING, tables=TABLE_CEILING))
        refused(tabled, "table_exceeded", 0)
        over_input = run_native("echo", b"12345678", budget_map(limit=4))
        refused(over_input, "input_too_large", 0)
        huge = run_native("echo", b"\x01" * (BYTE_CEILING + 1), budget_map(limit=BYTE_CEILING, memory=MEMORY_CEILING))
        refused(huge, "malformed_envelope", 0)
        overflow = run_native("echo", b"abcd", budget_map(output=3))
        refused(overflow, "output_too_large", 1)
        check(b"YWJjZA==" not in json.dumps(overflow).encode(), "oversized output was returned")
        deep = run_native("echo", b"deep", budget_map(depth=2))
        refused(deep, "depth_exceeded", 0)
        oversized_result = native(
            bootstrap,
            envelope(expected_admission, logical_id("oversized"), build_id("oversized"), b"big"),
        )
        refused(oversized_result, "component_too_large", 0)
        pathed = native(
            bootstrap,
            envelope(expected_admission, logical, builds["echo"], b"path", extra={"path": cbor_text(str(scratch_cas))}),
        )
        refused(pathed, "malformed_envelope", 0)
        raw_path = native(bootstrap, str(scratch_cas).encode())
        refused(raw_path, "malformed_envelope", 0)
        for document in (imported, unknown, fueled, memoried, tabled, over_input, huge, overflow, deep, oversized_result, pathed, raw_path, masked):
            check(str(scratch_cas) not in json.dumps(document), f"path leaked in {document}")

        results: dict[str, tuple] = {}
        errors: list[BaseException] = []

        def worker(name: str, payload: bytes) -> None:
            connection = cluster.connect(login=executor_login)
            try:
                document = call_function(
                    connection,
                    "SELECT pgagent_wasm.execute_step(%s)",
                    envelope(expected_admission, logical, builds["echo"], payload),
                )
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = int(cursor.fetchone()[0])
                    cursor.execute("SELECT 1")
                    one = cursor.fetchone()[0]
                connection.commit()
                results[name] = (document, pid, one, payload)
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                connection.close()

        threads = [
            threading.Thread(target=worker, args=("alpha", b"alpha")),
            threading.Thread(target=worker, args=("beta", b"beta")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        check(not errors and all(not thread.is_alive() for thread in threads), f"concurrent workers {errors}")
        check(set(results) == {"alpha", "beta"}, f"concurrent results {results.keys()}")
        for name, (document, pid, one, payload) in results.items():
            check(output_of(document) == payload, f"concurrent crossed {name} {document}")
            check(document["backend_pid"] == pid, f"concurrent pid {name}")
            check(one == 1, f"concurrent SELECT 1 {name}")
            check(document["step_execution_id"] not in {first["step_execution_id"], second["step_execution_id"]}, "concurrent id collided")
        check(results["alpha"][0]["step_execution_id"] != results["beta"][0]["step_execution_id"], "concurrent ids matched")
        RECEIPT_ROWS += 2
        check(receipt_count(bootstrap) == RECEIPT_ROWS, "receipt after concurrent execute")

        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT set_config('pgagent_wasm.cas_root', '', false)")
        bootstrap.commit()
        unset = native(bootstrap, envelope(expected_admission, logical, builds["echo"], b"unset"))
        refused(unset, "cas_root_unset", 0)
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT set_config('pgagent_wasm.cas_root', %s, false)", (str(scratch_cas),))
        bootstrap.commit()
        restored = run_native("echo", b"restored")
        check(output_of(restored) == b"restored", f"restored cas {restored}")

        for handle in list(handles):
            handle.close()
        handles.clear()
        restart(cluster)
        bootstrap = cluster.connect()
        handles.append(bootstrap)
        arm(bootstrap, str(scratch_cas))
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s::uuid", (approval,))
            restarted_state = cursor.fetchone()[0]
        check(restarted_state == "active", f"restart dropped the approval {restarted_state}")
        restarted = run_native("echo", b"after-restart")
        check(output_of(restarted) == b"after-restart", f"restart echo {restarted}")
        check(restarted["backend_pid"] != backend_pid, "restart kept the old backend pid")

        loader = cluster.connect(login=loader_login)
        handles.append(loader)
        revoked = call_function(loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(approval))
        check(revoked["disposition"] == "committed", f"revoke {revoked}")
        denied = run_native("echo", b"revoked")
        refused(denied, "approval_absent", 0)
        executor = cluster.connect(login=executor_login)
        handles.append(executor)
        denied_step = call_function(executor, "SELECT pgagent_wasm.execute_step(%s)", envelope(expected_admission, logical, builds["echo"], b"revoked"))
        check(denied_step["reason_code"] == "executor_unwired", f"revoked execute_step {denied_step}")
        select_one(executor, "revoke")
        check(receipt_count(bootstrap) == RECEIPT_ROWS, "receipt after revoke")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.requests")
            requests_after = int(cursor.fetchone()[0])
        check(requests_after == requests_before, "executor wrote v29_cordis.requests")
        check(package_libs[0].read_bytes() == package_before, "wp1 package library was overwritten")
    finally:
        for handle in handles:
            handle.close()
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 executor budget; cases={CASES}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g5 executor budget; cases={CASES}; {exc}", file=sys.stderr)
        sys.exit(1)
