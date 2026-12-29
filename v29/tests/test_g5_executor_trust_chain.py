#!/usr/bin/env python3
"""V29 G5 WP3 gate: in-process resolver and the pre-guest trust chain.

The native binding runs steps 1–10. Placeholder cwasm fails closed as
cwasm_invalid with entered 0. It does not instantiate a guest and it does
not write step_receipts. execute_step still masks a non-ok native result,
including this placeholder, to executor_unwired.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

import resolver_pin  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    admission_context_digest,
    admission_id,
    append_custom_section,
    build_envelope,
    inspect,
)
from v29.wasm.pgagent_wasm.approval import (  # noqa: E402
    approve_envelope,
    dumps,
    require_envelope,
    revoke_envelope,
)

CRATE = ROOT / "v29/wasm/pgagent_wasm"
WIT = CRATE / "contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
CONTRACT_PATH = CRATE / "contracts/pgagent-fiber-core-1.0.0-fiber/contract.json"
RUNTIME_MANIFEST = CRATE / "runtime_manifest.json"
CORPUS = ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus/components"
SAMPLE = CORPUS / "v29_core_impl_b.embedded.wasm"
SIGNATURE = CORPUS / "v29_core_signature_changed.embedded.wasm"
PACKAGE = ROOT / "v29/.scratch/g5-executor-wp1/package"
SCRATCH = ROOT / "v29/.scratch/g5-executor-wp3"
TARGET = SCRATCH / "target"
PG_CONFIG = "/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
RESOLVER_DIGEST = "b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507"
ENGINE_VERSION = "52.0.1"
CONTEXT = "cf9cdfa0535c9dff5d8f4a0af2b3a13320930c12fb48bd43b86a524e3942959b"
SURFACE = "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334"
ABI = CONTRACT_ID
POLICY = "ab" * 32
BUILDER = "builder.v1"
OTHER_BUILDER = "builder.v2"
FAKE_RESOLVER = "11" * 32
PROTECTED = (
    "v29/wasm/pgagent_wasm/sql/schema.sql",
    "v29/wasm/pgagent_wasm/ddl_manifest.json",
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json",
    "v29/wasm/pgagent_wasm/contracts",
    "v29/wasm/pgagent_wasm/resolver",
    "docs/designs/v29-g0/sql/0006_wasm.sql",
)
# The reviewed parser-v2 re-pin was committed after this G6 baseline. Post-commit
# gates must compare the committed range, not `git diff HEAD`, which is empty.
G6_BASELINE_COMMIT = "b1f63b71109324407304b884832416cab2990860"
# parser-v2 re-pins the admission surface to wasmparser/wit-parser 0.264.0 and
# wasm-tools 1.264.0. The protected-path assertion keeps its original meaning --
# "nothing outside the reviewed change set moved" -- by pinning the exact bytes
# of every re-pinned file and requiring the frozen step 14/15 bytes to stay put.
PROTECTED_REPIN_SHA256 = {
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
    # G7-1 host contract package (Create per design §13.4 G7 row). The host
    # world ships its own resolver binary (`resolver/src/bin/`), so the core
    # resolver source, binary digest and runtime manifest stay frozen.
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/contract.json":
        "0187eaf461505022b082194add0174a2271294a78bd6e65852c3b0bf21d67f48",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit":
        "8729f53b0fe657cfc93f653d069d34b52d88bdb77ea05e0c37c30ab1b6ef7775",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/provenance.md":
        "94a8d1ffd8db165fbb161b83a692906299cc1b3035300540de752e681eb13f36",
    "v29/wasm/pgagent_wasm/resolver/src/pgagent_component.rs":
        "0e8498eb540f257ca545c527c5a7146b98ac679630ffcef3edbd33dcb6885e12",
    # G7-1 host resolver binary: a second bin in the same crate, sharing the
    # reviewed declaration/JSON modules. Core `main.rs` bytes and the core
    # resolver digest are unchanged.
    "v29/wasm/pgagent_wasm/resolver/src/bin/pgagent_wasm_resolver.rs":
        "c191915f70efdc39d87b3924aa74e230e895d2b546b4bcc587a15eb28a14ccb1",
}
PROTECTED_FROZEN_SHA256 = {
    "v29/wasm/pgagent_wasm/sql/schema.sql":
        "c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6",
    "v29/wasm/pgagent_wasm/ddl_manifest.json":
        "b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50",
    "docs/designs/v29-g0/sql/0006_wasm.sql":
        "62af1d80fe3464459152d519d1154452ae43b7c7930d61a29f6b9cd42196ea7f",
}
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canon(document: dict) -> str:
    return json.dumps(document, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def domain_line(domain: str, body: str) -> str:
    return sha256((domain + "\n" + body).encode())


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


def budget_map(depth: int = 1, fuel: int = 1000, memory: int = 65536, tables: int = 16, limit: int = 1024) -> bytes:
    return cbor_map(
        {
            "depth": cbor_uint(depth),
            "fuel": cbor_uint(fuel),
            "input_bytes": cbor_uint(limit),
            "memory_bytes": cbor_uint(memory),
            "output_bytes": cbor_uint(limit),
            "table_elements": cbor_uint(tables),
        }
    )


def envelope(admission: str, logical: str, build: str, payload: bytes = b"v29", budget: bytes | None = None) -> bytes:
    return cbor_map(
        {
            "admission_id": cbor_text(admission),
            "budget": budget if budget is not None else budget_map(),
            "build_id": cbor_text(build),
            "input": cbor_bytes(payload),
            "logical_artifact_id": cbor_text(logical),
            "v": cbor_uint(1),
        }
    )


def native(connection, payload: bytes) -> dict:
    document = call_function(connection, "SELECT pgagent_wasm._execute_step_native(%s)", payload)
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        check(cursor.fetchone()[0] == 1, f"SELECT 1 after {document.get('reason_code')}")
        cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
        check(int(cursor.fetchone()[0]) == 0, f"receipt written on {document.get('reason_code')}")
    connection.commit()
    return document


def require_document(admission: str, info: dict, context: str) -> bytes:
    return require_envelope(
        admission,
        artifact_digest=info["artifact_digest"],
        surface_digest=SURFACE,
        admission_context_digest=context,
        expected_contract_id=CONTRACT_ID,
        expected_wit_source_digest=info_wit(),
        abi_coordinate=info["abi_coordinate"],
        section_digests=info["section_digests"],
    )


def info_wit() -> str:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    return contract["expected_wit_source_digest"]


def cas_put(root: Path, digest: str, payload: bytes) -> None:
    path = root / digest[:2] / digest
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.write_bytes(payload)
    os.chmod(path, 0o600)


def logical_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp3-" + name))


def build_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp3-build-" + name))


def attest_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g5-wp3-attest-" + name))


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


def toolchain_ready() -> bool:
    rustc = subprocess.run(["rustc", "+1.99.1", "--version"], check=False, capture_output=True, text=True)
    cargo = subprocess.run(["cargo", "+1.99.1", "--version"], check=False, capture_output=True, text=True)
    if rustc.returncode != 0 or "1.99.1" not in rustc.stdout:
        return False
    if cargo.returncode != 0 or not Path(PG_CONFIG).is_file():
        return False
    version = subprocess.run([PG_CONFIG, "--version"], check=False, capture_output=True, text=True)
    return version.returncode == 0 and "18.4" in version.stdout


def ensure_library() -> Path:
    built = TARGET / "release" / "libpgagent_wasm.dylib"
    sources = [CRATE / "Cargo.toml", CRATE / "Cargo.lock", RUNTIME_MANIFEST, *CRATE.joinpath("src").glob("*.rs")]
    fresh = built.is_file() and all(built.stat().st_mtime >= source.stat().st_mtime for source in sources)
    if not fresh:
        SCRATCH.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(SCRATCH, 0o700)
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
            [
                "cargo",
                "+1.99.1",
                "build",
                "--release",
                "--offline",
                "--locked",
                "--no-default-features",
                "--features",
                "pg18",
            ],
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
            tail = (completed.stderr or completed.stdout)[-2000:]
            raise RuntimeError(f"cargo build exit {completed.returncode}; tail {tail}")
    libraries = [path for path in PACKAGE.rglob("*") if path.name in {"pgagent_wasm.dylib", "pgagent_wasm.so"} and path.is_file()]
    check(len(libraries) == 1, f"package libraries {len(libraries)}")
    libraries[0].write_bytes(built.read_bytes())
    os.chmod(libraries[0], 0o600)
    return libraries[0]


def surface_harness() -> Path:
    """Compile src/resolver.rs outside the pgrx dylib.

    The extension dylib imports Postgres symbols, so a host process cannot
    dlopen it. This binary links only the resolver dependencies and calls
    the same canonical_payload the backend calls.
    """
    folder = SCRATCH / "surface-harness"
    source = folder / "src"
    source.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SCRATCH, 0o700)
    os.chmod(folder, 0o700)
    os.chmod(source, 0o700)
    resolver = (CRATE / "src" / "resolver.rs").resolve()
    cargo = """[package]
name = "wp3_surface_diff"
version = "0.1.0"
edition = "2024"
publish = false

[dependencies]
serde_json = "=1.0.157"
sha2 = "=0.10.9"
wasmparser = { version = "=0.264.0", features = ["component-model", "validate", "simd", "features"] }
wit-parser = { version = "=0.264.0", features = ["decoding", "serde"] }
"""
    main = (
        "#[path = \""
        + resolver.as_posix()
        + "\"]\nmod resolver;\n\n"
        + "fn main() {\n"
        + "    let mut args = std::env::args().skip(1);\n"
        + "    let input = args.next().expect(\"input\");\n"
        + "    let output = args.next().expect(\"output\");\n"
        + "    let bytes = std::fs::read(&input).expect(\"read\");\n"
        + "    match resolver::canonical_payload(&bytes) {\n"
        + "        Ok(payload) => std::fs::write(&output, payload).expect(\"write\"),\n"
        + "        Err(err) => {\n"
        + "            eprintln!(\"{} {}\", err.code, err.detail);\n"
        + "            std::process::exit(3);\n"
        + "        }\n"
        + "    }\n"
        + "}\n"
    )
    cargo_path = folder / "Cargo.toml"
    main_path = source / "main.rs"
    if cargo_path.read_text(encoding="utf-8") != cargo if cargo_path.is_file() else True:
        cargo_path.write_text(cargo, encoding="utf-8")
    if main_path.read_text(encoding="utf-8") != main if main_path.is_file() else True:
        main_path.write_text(main, encoding="utf-8")
    os.chmod(cargo_path, 0o600)
    os.chmod(main_path, 0o600)
    binary = folder / "target" / "release" / "wp3_surface_diff"
    fresh = binary.is_file() and binary.stat().st_mtime >= resolver.stat().st_mtime and binary.stat().st_mtime >= main_path.stat().st_mtime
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
            raise RuntimeError(f"surface harness lock exit {locked.returncode}; {(locked.stderr or locked.stdout)[-2000:]}")
    completed = subprocess.run(
        ["cargo", "+1.99.1", "build", "--release", "--offline", "--locked"],
        cwd=folder,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    log = SCRATCH / "surface-harness-build.log"
    log.write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
    os.chmod(log, 0o600)
    if completed.returncode != 0 or not binary.is_file():
        raise RuntimeError(f"surface harness build exit {completed.returncode}; {(completed.stderr or completed.stdout)[-2000:]}")
    os.chmod(binary, 0o700)
    return binary


def in_process_surface(binary: Path, payload: bytes, name: str) -> bytes:
    folder = SCRATCH / "surface"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    component = folder / f"{name}.in.wasm"
    canonical = folder / f"{name}.in.payload"
    component.write_bytes(payload)
    os.chmod(component, 0o600)
    completed = subprocess.run(
        [str(binary), str(component), str(canonical)],
        check=False,
        capture_output=True,
    )
    if completed.returncode != 0 or not canonical.is_file():
        detail = (completed.stderr or completed.stdout).decode(errors="replace")[-500:]
        raise AssertionError(f"in-process surface {name} rc={completed.returncode} {detail}")
    os.chmod(canonical, 0o600)
    return canonical.read_bytes()


def pinned_surface(binary: Path, payload: bytes, name: str) -> bytes:
    folder = SCRATCH / "surface"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    component = folder / f"{name}.wasm"
    canonical = folder / f"{name}.payload"
    component.write_bytes(payload)
    os.chmod(component, 0o600)
    rc, _document, _completed = resolver_pin.resolve(
        binary,
        component,
        WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_canonical=canonical,
    )
    check(rc == 0 and canonical.is_file(), f"pinned resolver surface {name} rc={rc}")
    os.chmod(canonical, 0o600)
    return canonical.read_bytes()


def manifest_exact() -> dict:
    document = json.loads(RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    body = {key: value for key, value in document.items() if key not in {"engine_fingerprint", "compiler_options_digest", "manifest_digest"}}
    engine = domain_line("v29-g5-engine-fingerprint-v1", canon({"abi": body["abi"], "ceilings": body["ceilings"], "engine": body["engine"]}))
    compiler = domain_line("v29-g5-compiler-options-v1", canon({"compiler": body["compiler"]}))
    digest = domain_line("v29-g5-runtime-manifest-v1", canon(body))
    check(document["schema"] == "v29-g5-runtime-manifest-v1", "runtime manifest schema")
    check(document["resolver_digest"] == RESOLVER_DIGEST, "runtime manifest resolver pin")
    check(document["parser_coordinate"] == PARSER, "runtime manifest parser pin")
    check(document["abi"] == ABI, "runtime manifest abi")
    check(document["engine"]["name"] == "wasmtime" and document["engine"]["version"] == ENGINE_VERSION, "runtime manifest engine")
    check(document["engine"]["epoch_interruption"] == "on" and document["engine"]["wasi"] == "off", "runtime manifest switches")
    check(document["compiler"]["name"] == "cranelift", "runtime manifest compiler")
    check(document["engine_fingerprint"] == engine, "engine fingerprint exact")
    check(document["compiler_options_digest"] == compiler, "compiler options digest exact")
    check(document["manifest_digest"] == digest, "manifest digest exact")
    check("non_production" not in RUNTIME_MANIFEST.read_text(encoding="utf-8"), "runtime manifest keeps a v26 marker")
    return document


def arm(connection, cas: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("LOAD 'pgagent_wasm'")
        cursor.execute("SELECT current_setting('pgagent_wasm.cas_root', true)")
        current = cursor.fetchone()[0]
    connection.commit()
    check(current == cas, f"cas root GUC is {current!r}")


def insert_artifact(cursor, logical: str, admission: str, artifact_digest: str, cas_digest: str) -> None:
    descriptor = b"v29-g5-wp3-descriptor"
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
    evidence = sha256(b"v29-g5-wp3-evidence")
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


def main() -> int:
    global CASES
    CASES = 0
    if sys.argv[1:]:
        print("usage: test_g5_executor_trust_chain.py", file=sys.stderr)
        return 2
    if not toolchain_ready():
        print("toolchain_incomplete", file=sys.stderr)
        return 2
    changed: set[str] = set()
    for command in (
        ["git", "diff", "--name-only", G6_BASELINE_COMMIT, "HEAD", "--", *PROTECTED],
        ["git", "diff", "--name-only", "HEAD", "--", *PROTECTED],
    ):
        diff = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        check(diff.returncode == 0, "the protected-path diff could not be read")
        changed.update(line.strip() for line in diff.stdout.splitlines() if line.strip())
    check(changed == set(PROTECTED_REPIN_SHA256), f"protected path change set drifted: {sorted(changed)}")
    for relative, digest in PROTECTED_REPIN_SHA256.items():
        check(sha256((ROOT / relative).read_bytes()) == digest, f"re-pinned protected bytes drifted: {relative}")
    for relative, digest in PROTECTED_FROZEN_SHA256.items():
        check(sha256((ROOT / relative).read_bytes()) == digest, f"frozen protected bytes drifted: {relative}")
    lib_rs = (CRATE / "src" / "lib.rs").read_text(encoding="utf-8")
    trust = (CRATE / "src" / "trust_chain.rs").read_text(encoding="utf-8")
    check("wasmtime::" not in lib_rs and "Instance::" not in lib_rs, "lib.rs instantiates a guest")
    check("wasmtime::" not in trust and "Instance::" not in trust and "Linker::" not in trust, "trust chain instantiates a guest")
    check("GUEST_ENTRIES.load" in trust and "fetch_add" not in trust and "GUEST_ENTRIES.store" not in trust, "guest counter is written")
    check(SAMPLE.is_file() and SIGNATURE.is_file(), "surface fixtures are present")
    manifest = manifest_exact()
    tree = subprocess.run(
        ["cargo", "+1.99.1", "tree", "-p", "pgagent_wasm", "--offline", "--locked", "--prefix", "none"],
        cwd=CRATE,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "CARGO_NET_OFFLINE": "true", "RUSTUP_TOOLCHAIN": "1.99.1"},
    )
    tree_text = tree.stdout + tree.stderr
    # parser-v2: direct wasmparser/wit-parser now share the Wasmtime 52 generation,
    # so the graph must carry exactly one wasmparser and one wit-parser version and
    # no 0.263 generation may survive anywhere in the tree.
    check("wasmparser v0.264.0" in tree_text, f"wasmparser 0.264 generation missing: {tree_text}")
    check("wasmparser v0.263.0" not in tree_text, f"a stale wasmparser 0.263 generation remains: {tree_text}")
    check("wit-parser v0.264.0" in tree_text, f"wit-parser 0.264 generation missing: {tree_text}")
    check("wit-parser v0.263.0" not in tree_text, f"a stale wit-parser 0.263 generation remains: {tree_text}")
    library = ensure_library()
    binary = resolver_pin.pinned_resolver_binary()
    check(sha256(binary.read_bytes()) == RESOLVER_DIGEST, "pinned resolver binary digest")
    harness = surface_harness()
    sample = SAMPLE.read_bytes()
    augmented = append_custom_section(sample, "pgagent:note", b"wp3-augment")
    check(in_process_surface(harness, sample, "sample") == pinned_surface(binary, sample, "sample"), "sample surface bytes differ")
    check(in_process_surface(harness, augmented, "augmented") == pinned_surface(binary, augmented, "augmented"), "augmented surface bytes differ")

    success = sample
    success_info = inspect(success)
    check(success_info["artifact_digest"] == sha256(success), "success artifact digest")
    check(len(success) <= 65536, "success component exceeds the byte ceiling")
    variants = {
        "resolver": append_custom_section(sample, "pgagent:note", b"resolver-digest"),
        "unbound": append_custom_section(sample, "pgagent:note", b"binding-absent"),
        "builder": append_custom_section(sample, "pgagent:note", b"builder-mismatch"),
        "engine": append_custom_section(sample, "pgagent:note", b"engine-fingerprint"),
        "cwasm": append_custom_section(sample, "pgagent:note", b"cwasm-digest"),
        "approval": append_custom_section(sample, "pgagent:note", b"approval-id"),
    }
    for name, payload in variants.items():
        check(sha256(payload) != success_info["artifact_digest"], f"{name} bytes collide with success")

    scratch_cas = SCRATCH / "cas"
    scratch_cas.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SCRATCH, 0o700)
    os.chmod(scratch_cas, 0o700)
    migrations.SCRATCH_ROOT = SCRATCH
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-executor-trust-chain")
    loader = None
    try:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        check((cluster.root.stat().st_mode & 0o777) == 0o700, "scratch cluster root mode")
        staged = cluster.install_dir / "lib" / "postgresql" / "pgagent_wasm.dylib"
        check(staged.is_file() and (staged.stat().st_mode & 0o777) == 0o600, "staged library mode")
        check(staged.read_bytes() == library.read_bytes(), "staged library is not the WP3 build")
        registry = migrations._load_step_registry(profile="g5")
        bootstrap = cluster.connect()
        version, version_num = migrations._check_server_version(bootstrap)
        check(version_num == 180004, f"server version {version}")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"applied chain {applied}")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.requests")
            requests_before = int(cursor.fetchone()[0])
            database = cluster.database
            check(database.startswith("v29_g1_") and database.replace("_", "").isalnum(), f"database name {database}")
            cursor.execute("ALTER DATABASE " + database + " SET pgagent_wasm.cas_root = %s", (str(scratch_cas),))
        bootstrap.commit()
        bootstrap.close()
        bootstrap = cluster.connect()
        arm(bootstrap, str(scratch_cas))

        loader_login = "v29t_" + uuid.uuid4().hex[:12]
        migration_login = "v29t_" + uuid.uuid4().hex[:12]
        with bootstrap.cursor() as cursor:
            for login, group in ((loader_login, "v29_loader_admin"), (migration_login, "v29_migration_admin")):
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
                cursor.execute("GRANT " + group + " TO " + login)
        bootstrap.commit()
        migration = cluster.connect(login=migration_login)
        try:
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
        finally:
            migration.close()
        check(registered["disposition"] == "committed", f"contract register {registered}")
        check(admission_context_digest() == CONTEXT, "admission context pin")
        check(contract["expected_surface_digest"] == SURFACE, "surface pin")
        loader = cluster.connect(login=loader_login)

        def admit(name: str, payload: bytes, resolver_digest: str) -> tuple[dict, str]:
            info = inspect(payload)
            response = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(payload, surface_digest=SURFACE, resolver_digest=resolver_digest),
            )
            expected = str(admission_id(CONTEXT, info["artifact_digest"], CONTRACT_ID))
            check(response["disposition"] == "committed" and response["admission_id"] == expected, f"admit {name} {response}")
            cas_put(scratch_cas, info["artifact_digest"], payload)
            return info, expected

        success_info, success_admission = admit("success", success, RESOLVER_DIGEST)
        admitted = {name: admit(name, payload, RESOLVER_DIGEST) for name, payload in variants.items() if name != "resolver"}
        resolver_info, resolver_admission = admit("resolver", variants["resolver"], FAKE_RESOLVER)

        cwasm_bytes = b"v29-g5-wp3-cwasm"
        cwasm_digest = sha256(cwasm_bytes)
        cas_put(scratch_cas, cwasm_digest, cwasm_bytes)
        engine = manifest["engine_fingerprint"]
        compiler = manifest["compiler_options_digest"]
        other_engine = "cd" * 32
        check(other_engine != engine, "engine substitute collided")

        def approve_bound(name: str, info: dict, admission: str, builder: str) -> str:
            logical = logical_id(name)
            response = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
                execution_envelope(admission, variants.get(name, success), logical, builder),
            )
            check(response["disposition"] == "committed", f"approve {name} {response}")
            return logical, response["approval_id"]

        success_logical, success_approval = approve_bound("success", success_info, success_admission, BUILDER)
        builder_logical, builder_approval = approve_bound("builder", admitted["builder"][0], admitted["builder"][1], BUILDER)
        engine_logical, engine_approval = approve_bound("engine", admitted["engine"][0], admitted["engine"][1], BUILDER)
        cwasm_logical, cwasm_approval = approve_bound("cwasm", admitted["cwasm"][0], admitted["cwasm"][1], BUILDER)
        approval_logical, approval_real = approve_bound("approval", admitted["approval"][0], admitted["approval"][1], BUILDER)
        unbound_logical = logical_id("unbound")
        unbound_response = call_function(
            loader,
            "SELECT v29_cordis.wasm_artifact_approve(%s)",
            approve_envelope(admitted["unbound"][1], variants["unbound"], SURFACE),
        )
        check(unbound_response["disposition"] == "committed", f"plain approve {unbound_response}")
        unbound_approval = unbound_response["approval_id"]

        flipped_preimage = success + b"flip-preimage"
        flipped = bytearray(flipped_preimage)
        flipped[-1] ^= 0x01
        flipped_digest = sha256(flipped_preimage)
        cas_put(scratch_cas, flipped_digest, bytes(flipped))
        check(sha256(bytes(flipped)) != flipped_digest, "flipped bytes still hash to the claimed digest")
        signature = SIGNATURE.read_bytes()
        signature_digest = sha256(signature)
        cas_put(scratch_cas, signature_digest, signature)
        bad_cwasm = b"v29-g5-wp3-cwasm-bad"
        bad_cwasm_digest = sha256(b"v29-g5-wp3-cwasm-good-record")
        cas_put(scratch_cas, bad_cwasm_digest, bad_cwasm)
        check(sha256(bad_cwasm) != bad_cwasm_digest, "cwasm mismatch file matches its digest")

        with bootstrap.cursor() as cursor:
            insert_artifact(cursor, logical_id("flipped"), success_admission, success_info["artifact_digest"], flipped_digest)
            insert_artifact(cursor, logical_id("signature"), success_admission, success_info["artifact_digest"], signature_digest)
            insert_artifact(cursor, logical_id("resolver"), resolver_admission, resolver_info["artifact_digest"], resolver_info["artifact_digest"])
            rows = [
                ("success", success_logical, success_admission, success_info, success_approval, BUILDER, engine, compiler, cwasm_digest),
                ("unbound", unbound_logical, admitted["unbound"][1], admitted["unbound"][0], unbound_approval, BUILDER, engine, compiler, cwasm_digest),
                ("builder", builder_logical, admitted["builder"][1], admitted["builder"][0], builder_approval, OTHER_BUILDER, engine, compiler, cwasm_digest),
                ("engine", engine_logical, admitted["engine"][1], admitted["engine"][0], engine_approval, BUILDER, other_engine, compiler, cwasm_digest),
                ("cwasm", cwasm_logical, admitted["cwasm"][1], admitted["cwasm"][0], cwasm_approval, BUILDER, engine, compiler, bad_cwasm_digest),
                ("approval", approval_logical, admitted["approval"][1], admitted["approval"][0], str(uuid.uuid4()), BUILDER, engine, compiler, cwasm_digest),
            ]
            for name, logical, admission, info, approval, builder, eng, comp, cwasm in rows:
                insert_artifact(cursor, logical, admission, info["artifact_digest"], info["artifact_digest"])
                build = insert_build(cursor, name, logical, eng, comp, cwasm)
                insert_attestation(cursor, name, build, logical, cwasm, approval, builder)
        bootstrap.commit()
        builds = {}
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT build_id::text, logical_artifact_id::text FROM pgagent_wasm.artifact_build")
            for build, logical in cursor.fetchall():
                builds[logical] = build
        check(len(builds) == 6, f"build rows {len(builds)}")

        def run_case(name: str, logical: str, admission: str) -> dict:
            return native(bootstrap, envelope(admission, logical, builds.get(logical, build_id(name))))

        flipped_result = native(bootstrap, envelope(success_admission, logical_id("flipped"), build_id("flipped")))
        check(flipped_result["reason_code"] == "cas_digest_mismatch", f"flipped nibble {flipped_result}")
        signature_result = native(bootstrap, envelope(success_admission, logical_id("signature"), build_id("signature")))
        check(signature_result["reason_code"] == "expected_contract_mismatch", f"signature {signature_result}")
        resolver_result = run_case("resolver", logical_id("resolver"), resolver_admission)
        check(resolver_result["reason_code"] == "resolver_digest_mismatch", f"resolver digest {resolver_result}")
        unbound_result = run_case("unbound", unbound_logical, admitted["unbound"][1])
        check(unbound_result["reason_code"] == "binding_absent", f"missing binding {unbound_result}")
        builder_result = run_case("builder", builder_logical, admitted["builder"][1])
        check(builder_result["reason_code"] == "builder_mismatch", f"builder {builder_result}")
        engine_result = run_case("engine", engine_logical, admitted["engine"][1])
        check(engine_result["reason_code"] == "engine_fingerprint_mismatch", f"engine {engine_result}")
        cwasm_result = run_case("cwasm", cwasm_logical, admitted["cwasm"][1])
        check(cwasm_result["reason_code"] == "cwasm_digest_mismatch", f"cwasm {cwasm_result}")
        approval_result = run_case("approval", approval_logical, admitted["approval"][1])
        check(approval_result["reason_code"] == "approval_id_mismatch", f"approval id {approval_result}")

        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals")
            approvals_before = int(cursor.fetchone()[0])
        success_payload = envelope(success_admission, success_logical, builds[success_logical])
        first = native(bootstrap, success_payload)
        check(first["disposition"] == "refused" and first["reason_code"] == "cwasm_invalid" and first["entered"] == 0, f"success {first}")
        second = native(bootstrap, success_payload)
        check(second["reason_code"] == "cwasm_invalid" and second["entered"] == 0, f"replay {second}")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals")
            approvals_after = int(cursor.fetchone()[0])
        check(approvals_after == approvals_before, f"replay created an approval {approvals_before} -> {approvals_after}")

        masked = call_function(bootstrap, "SELECT pgagent_wasm.execute_step(%s)", b"\x00")
        check(masked["reason_code"] == "executor_unwired", f"execute_step mask {masked}")
        bare = native(bootstrap, b"\x00")
        check(bare["reason_code"] == "malformed_envelope", f"bare native {bare}")

        old_context = CONTEXT[:-1] + ("0" if CONTEXT[-1] != "0" else "1")
        old = call_function(
            bootstrap,
            "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
            require_document(success_admission, success_info, old_context),
        )
        check(old["verdict"] == "denied" and old["reason_code"] == "admission_digest_mismatch", f"old context {old}")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT 1")
            check(cursor.fetchone()[0] == 1, "SELECT 1 after old context")
        bootstrap.commit()
        try:
            with bootstrap.cursor() as cursor:
                cursor.execute("UPDATE pgagent_wasm.artifact_admissions SET admitted_by = admitted_by")
            raise AssertionError("admission update succeeded")
        except Exception as exc:
            code = getattr(exc, "pgcode", None)
            check(code == "55000", f"admission update sqlstate={code} {exc}")
            bootstrap.rollback()
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT 1")
            check(cursor.fetchone()[0] == 1, "SELECT 1 after admission update")
        bootstrap.commit()

        for handle in (loader, bootstrap):
            handle.close()
        loader = None
        restart(cluster)
        bootstrap = cluster.connect()
        arm(bootstrap, str(scratch_cas))
        loader = cluster.connect(login=loader_login)
        required = call_function(
            bootstrap,
            "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
            require_document(success_admission, success_info, CONTEXT),
        )
        check(required["verdict"] == "approved" and required["approval_id"] == success_approval, f"restart require {required}")
        restarted = native(bootstrap, success_payload)
        check(restarted["reason_code"] == "cwasm_invalid" and restarted["entered"] == 0, f"restart execute {restarted}")
        revoked = call_function(loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(success_approval))
        check(revoked["disposition"] == "committed", f"revoke {revoked}")
        denied = native(bootstrap, success_payload)
        check(denied["reason_code"] == "approval_absent", f"revoke execute {denied}")
        with bootstrap.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
            check(int(cursor.fetchone()[0]) == 0, "receipt after revoke")
            cursor.execute("SELECT count(*) FROM v29_cordis.requests")
            check(int(cursor.fetchone()[0]) == requests_before, "trust chain wrote v29_cordis.requests")
            cursor.execute("SELECT 1")
            check(cursor.fetchone()[0] == 1, "SELECT 1 after revoke")
        bootstrap.commit()
        loader.close()
        bootstrap.close()
        loader = None
    finally:
        if loader is not None:
            loader.close()
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 executor trust chain; cases={CASES}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 executor trust chain; cases={CASES}; error={exc}", file=sys.stderr)
        raise
