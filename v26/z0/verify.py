#!/usr/bin/env python3
"""v26-Z0 toolchain lockfile verifier.

Validation plus local scratch probes.  The verifier process itself does not
install, download, upgrade, or sync dependencies.  This is narrower than the
formal `uv run python v26/z0/verify.py` gate: uv may perform project lock/sync
work before Python enters this file.  The PostgreSQL probe creates and removes
only its own TemporaryDirectory scratch cluster.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = ROOT / "v26/toolchain-lock.toml"

REQUIRED_KEYS = (
    "postgresql",
    "wasm_tools",
    "rust",
    "pgrx",
    "wasmtime",
    "swift",
    "duckdb_sitting_duck",
    "python_uv",
)

PLAN_FILES = (
    "docs/plans/v26-z1a-wit-contract-plan-2026-12-03.md",
    "docs/plans/v26-z1b-core-schema-contract-plan-2026-12-03.md",
    "docs/plans/v26-z2-envelope-format-spike-plan-2026-12-03.md",
    "docs/plans/v26-z3-impl-language-spike-plan-2026-12-03.md",
    "docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md",
)

REQUIRED_LOCK_FIELDS = {
    "status",
    "version",
    "acquisition",
    "install_verification_command",
    "verification_output_summary",
    "consumers",
}

TOOL_VERSION_PATTERNS = (
    ("wasm-tools", r"\bwasm-tools[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("wit-bindgen", r"\bwit-bindgen[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("cargo-pgrx", r"\bcargo-pgrx[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("pgrx", r"(?<![\w-])pgrx[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("wasmtime", r"\bwasmtime(?:-c-api)?[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("rustc", r"\brustc[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("cargo", r"(?<![\w-])cargo[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("rust", r"(?<![\w-])rust[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("PostgreSQL", r"\b(?:postgresql|postgres)[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){0,2}\b|\bpg[\s:=@`*_（(\"]{0,6}v?\d{2}(?:\.\d+)?\b"),
    ("DuckDB", r"\bduckdb[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,3}\b"),
    ("sitting_duck", r"\bsitting_duck[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("Swift", r"\bswiftc?[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("Python", r"\bpython[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
    ("uv", r"(?<![\w-])uv[\s:=@`*_（(\"]{0,6}v?\d+(?:\.\d+){1,2}\b"),
)

REFERENCE_EXEMPTION_MARKER = "z0-toolchain-version-exempt"


@dataclass
class Probe:
    key: str
    ok: bool
    expected_status: str
    actual_status: str
    summary: str
    details: list[str] = field(default_factory=list)
    scratch_failure: bool = False


def compact(text: str, limit: int = 300) -> str:
    value = " ".join(text.strip().split())
    if len(value) > limit:
        return value[: limit - 1] + "…"
    return value


def safe_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        CARGO_NET_OFFLINE="true",
        RUSTUP_AUTO_INSTALL="0",
    )
    return env


def scrub_pg_env() -> dict[str, str]:
    return {key: value for key, value in safe_env().items() if not key.startswith("PG")}


def run(
    argv: list[str],
    *,
    cwd: Path = ROOT,
    timeout: int = 30,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    if env is None:
        env = safe_env()
    try:
        done = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return {
            "exit": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr,
            "text": done.stdout + done.stderr,
            "timeout": False,
            "error": None,
        }
    except FileNotFoundError as exc:
        return {"exit": 127, "stdout": "", "stderr": str(exc), "text": str(exc), "timeout": False, "error": "missing"}
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        err = (exc.stderr or "") if isinstance(exc.stderr, str) else ""
        return {"exit": 124, "stdout": out, "stderr": err, "text": out + err, "timeout": True, "error": "timeout"}


def equal_fact(problems: list[str], label: str, actual: Any, expected: Any) -> None:
    if actual != expected:
        problems.append(f"{label}: expected {expected!r}, got {actual!r}")


def contains_fact(problems: list[str], label: str, haystack: str, needle: str) -> None:
    if needle not in haystack:
        problems.append(f"{label}: missing fragment {needle!r}; output={compact(haystack)!r}")


def probe_result(key: str, cfg: dict[str, Any], actual_status: str, summary: str, problems: list[str], details: list[str]) -> Probe:
    expected = str(cfg.get("status", ""))
    return Probe(
        key=key,
        ok=not problems and actual_status == expected,
        expected_status=expected,
        actual_status=actual_status,
        summary=summary if not problems else f"{summary}; " + "; ".join(problems),
        details=details + [f"problem: {item}" for item in problems],
    )


def scratch_postgres(bin_dir: Path) -> tuple[bool, str, bool]:
    initdb = bin_dir / "initdb"
    pg_ctl = bin_dir / "pg_ctl"
    psql = bin_dir / "psql"
    pg_env = scrub_pg_env()
    cleanup_ok = True
    outcome_ok = False
    summary = "not run"
    with tempfile.TemporaryDirectory(prefix="v26-z0-pg-") as td:
        scratch = Path(td)
        data = scratch / "data"
        sock = scratch / "sock"
        sock.mkdir()
        port_probe = socket.socket()
        port_probe.bind(("127.0.0.1", 0))
        port = int(port_probe.getsockname()[1])
        port_probe.close()
        first = run([
            str(initdb), "-D", str(data), "--no-locale", "-E", "UTF8", "-U", "postgres"
        ], timeout=40, env=pg_env)
        if first["exit"] != 0:
            return False, "initdb failed: " + compact(first["text"]), cleanup_ok
        try:
            sock_sql = str(sock).replace("'", "''")
            with (data / "postgresql.conf").open("a", encoding="utf-8") as conf:
                conf.write("\nlisten_addresses = ''\n")
                conf.write(f"unix_socket_directories = '{sock_sql}'\n")
                conf.write(f"port = {port}\n")
            start = run([str(pg_ctl), "-w", "-t", "25", "-D", str(data), "-l", str(scratch / "postgres.log"), "start"], timeout=35, env=pg_env)
            if start["exit"] != 0:
                log = (scratch / "postgres.log").read_text(errors="replace") if (scratch / "postgres.log").exists() else ""
                summary = "pg_ctl start failed: " + compact(start["text"] + "\n" + log)
            elif not (data / "postmaster.pid").exists():
                summary = "postmaster.pid absent after pg_ctl start"
            else:
                query = run([
                    str(psql), "-h", str(sock), "-p", str(port), "-U", "postgres",
                    "-d", "postgres", "-XAtc", "select version()"
                ], timeout=20, env=pg_env)
                outcome_ok = query["exit"] == 0
                summary = compact(query["stdout"]) if outcome_ok else "psql select version failed: " + compact(query["text"])
        finally:
            stop_note = ""
            if (data / "postmaster.pid").exists():
                stop = run([str(pg_ctl), "-w", "-t", "15", "-D", str(data), "-m", "fast", "stop"], timeout=25, env=pg_env)
                if stop["exit"] != 0 and (data / "postmaster.pid").exists():
                    stop = run([str(pg_ctl), "-w", "-t", "10", "-D", str(data), "-m", "immediate", "stop"], timeout=20, env=pg_env)
                if stop["exit"] != 0 or (data / "postmaster.pid").exists():
                    cleanup_ok = False
                    stop_note = "scratch postmaster cleanup failed: " + compact(stop["text"])
            if stop_note:
                print("scratch-postgres-note: " + stop_note, file=sys.stderr)
    if not cleanup_ok:
        outcome_ok = False
        summary += "; scratch postmaster cleanup failed"
    return outcome_ok, summary, cleanup_ok

def check_postgresql(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    scratch_failure = False
    bin_dir = (ROOT / cfg["bin_dir"]).resolve()
    required = ["postgres", "initdb", "pg_ctl", "psql", "pg_config"]
    missing = [name for name in required if not (bin_dir / name).is_file() or not os.access(bin_dir / name, os.X_OK)]
    if missing:
        problems.append("missing executables: " + ",".join(missing))
        scratch_failure = True
    if not missing:
        server = run([str(bin_dir / "postgres"), "--version"])
        client = run([str(bin_dir / "psql"), "--version"])
        pgconf = run([str(bin_dir / "pg_config"), "--version"])
        configure = run([str(bin_dir / "pg_config"), "--configure"])
        equal_fact(problems, "postgres --version", server["stdout"].strip(), cfg["server_version_output"])
        equal_fact(problems, "psql --version", client["stdout"].strip(), cfg["client_version_output"])
        equal_fact(problems, "pg_config --version", pgconf["stdout"].strip(), cfg["pg_config_version_output"])
        for option in cfg["configure_options"]:
            contains_fact(problems, "pg_config --configure", configure["stdout"], option)
        details.append("configure options matched: " + ", ".join(cfg["configure_options"][:4]))
        for pg_cfg_arg, label in [("--includedir-server", "includedir-server"), ("--pgxs", "pgxs")]:
            value = run([str(bin_dir / "pg_config"), pg_cfg_arg], env=scrub_pg_env())
            path_text = value["stdout"].strip()
            exists = Path(path_text).is_dir() if pg_cfg_arg == "--includedir-server" else Path(path_text).is_file()
            if value["exit"] != 0 or not exists:
                problems.append(f"pg_config {label} missing or invalid: {path_text!r}")
            else:
                details.append(f"pg_config {label}: {path_text}")
        scratch_ok, scratch_summary, scratch_cleanup_ok = scratch_postgres(bin_dir)
        details.append("scratch: " + scratch_summary)
        if not scratch_ok:
            problems.append("scratch PostgreSQL probe failed")
            scratch_failure = True
        elif cfg["version"] not in scratch_summary:
            problems.append(f"scratch version output does not contain {cfg['version']!r}")
    status = "available" if not problems else "unavailable"
    summary = "PostgreSQL 18.4 scratch cluster verified" if not problems else "PostgreSQL verification failed"
    probe = probe_result("postgresql", cfg, status, summary, problems, details)
    probe.scratch_failure = scratch_failure
    return probe


def check_wasm_tools(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    exe = shutil.which(cfg["executable"])
    if not exe:
        problems.append(f"{cfg['executable']} not found on PATH")
    else:
        version = run([exe, "--version"])
        equal_fact(problems, "wasm-tools --version", version["stdout"].strip(), cfg["version_output"])
        details.append("version: " + compact(version["stdout"]))
        with tempfile.TemporaryDirectory(prefix="v26-z0-wat-") as td:
            wat = Path(td) / "empty.wat"
            wat.write_text("(module)\n", encoding="utf-8")
            validated = run([exe, "validate", str(wat)], timeout=10)
            if validated["exit"] != 0:
                problems.append("empty module validate failed: " + compact(validated["text"]))
            else:
                details.append("empty module validate exit 0")
    wit = cfg.get("wit_bindgen")
    if isinstance(wit, dict):
        wit_cli = shutil.which("wit-bindgen")
        equal_fact(problems, "wit-bindgen CLI presence", wit_cli is not None, bool(wit["cli_present"]))
        cargo_bin = Path.home() / ".cargo/bin/wit-bindgen"
        if cargo_bin.exists() and not bool(wit["cli_present"]):
            problems.append("unexpected ~/.cargo/bin/wit-bindgen present")
        cached = sorted(path.name.removeprefix("wit-bindgen-") for path in Path.home().glob(".cargo/registry/src/*/wit-bindgen-*") if path.is_dir() and not any(part in path.name for part in ["-core-", "-rust-"]))
        equal_fact(problems, "wit-bindgen cached crate versions", cached, sorted(wit["cached_crate_versions"]))
        details.append("wit-bindgen CLI absent as recorded; cached crates=" + ",".join(cached))
    status = "available" if not problems else "unavailable"
    return probe_result("wasm_tools", cfg, status, "wasm-tools validated", problems, details)


def rust_env() -> dict[str, str]:
    env = os.environ.copy()
    env["RUSTUP_AUTO_INSTALL"] = "0"
    return env


def check_rust(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    env = rust_env()
    rustc = run(["rustup", "run", cfg["toolchain"].split("-aarch64")[0], "rustc", "--version"], env=env)
    cargo = run(["rustup", "run", cfg["toolchain"].split("-aarch64")[0], "cargo", "--version"], env=env)
    targets = run(["rustup", "target", "list", "--installed", "--toolchain", cfg["toolchain"].split("-aarch64")[0]], env=env)
    equal_fact(problems, "rustc version", rustc["stdout"].strip(), cfg["rustc_version_output"])
    equal_fact(problems, "cargo version", cargo["stdout"].strip(), cfg["cargo_version_output"])
    actual_targets = sorted(line.strip() for line in targets["stdout"].splitlines() if line.strip())
    equal_fact(problems, "installed rust targets", actual_targets, sorted(cfg["installed_targets"]))
    details.append("rustc: " + compact(rustc["stdout"]))
    details.append("targets: " + ",".join(actual_targets))
    status = "available" if not problems else "unavailable"
    return probe_result("rust", cfg, status, "Rust 1.96.0 host toolchain verified", problems, details)


def check_pgrx(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    env = rust_env()
    version = run(["cargo", "pgrx", "--version"], env=env)
    first_line = version["stdout"].splitlines()[0] if version["stdout"].splitlines() else ""
    equal_fact(problems, "cargo pgrx --version", first_line, cfg["cargo_pgrx_version_output"])
    pg_config = run(["cargo", "pgrx", "info", "pg-config", "pg18"], env=env)
    pg_version = run(["cargo", "pgrx", "info", "version", "pg18"], env=env)
    expected_pg_config = str((ROOT / cfg["configured_pg_config"]).resolve())
    equal_fact(problems, "pgrx pg18 pg_config", pg_config["stdout"].strip(), expected_pg_config)
    equal_fact(problems, "pgrx pg18 version", pg_version["stdout"].strip(), cfg["configured_pg_version"])
    sources = sorted(Path.home().glob(f".cargo/registry/src/*/pgrx-{cfg['pgrx_crate_version']}/Cargo.toml"))
    if not sources:
        problems.append(f"pgrx-{cfg['pgrx_crate_version']} crate source cache absent")
    else:
        try:
            manifest = tomllib.loads(sources[0].read_text())
            equal_fact(problems, "cached pgrx crate version", manifest.get("package", {}).get("version"), cfg["pgrx_crate_version"])
        except Exception as exc:
            problems.append(f"cached pgrx manifest unreadable: {exc}")
    details.append("cargo-pgrx: " + first_line)
    details.append("pg18 pg_config: " + pg_config["stdout"].strip())
    status = "available" if not problems else "unavailable"
    return probe_result("pgrx", cfg, status, "cargo-pgrx 0.19.1 configured for pg18", problems, details)


def cargo_metadata_probe(crate_version: str, features: list[str], toolchain: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="v26-z0-cargo-meta-") as td:
        project = Path(td)
        feature_text = ", ".join(json.dumps(item) for item in features)
        (project / "Cargo.toml").write_text(
            "[package]\nname = \"z0-wasmtime-probe\"\nversion = \"0.0.0\"\nedition = \"2024\"\n\n"
            "[dependencies]\nwasmtime = { version = \"=" + crate_version + "\", default-features = false, features = [" + feature_text + "] }\n",
            encoding="utf-8",
        )
        (project / "src").mkdir()
        (project / "src/lib.rs").write_text("pub fn probe() {}\n", encoding="utf-8")
        env = os.environ.copy()
        env.update(CARGO_NET_OFFLINE="true", RUSTUP_AUTO_INSTALL="0", RUSTUP_TOOLCHAIN=toolchain)
        meta = run(["cargo", "metadata", "--offline", "--format-version", "1"], cwd=project, env=env, timeout=90)
        if meta["exit"] != 0:
            return False, "cargo metadata failed: " + compact(meta["text"])
        try:
            parsed = json.loads(meta["stdout"])
            found = any(pkg.get("name") == "wasmtime" and pkg.get("version") == crate_version for pkg in parsed.get("packages", []))
        except json.JSONDecodeError:
            found = False
        if not found:
            return False, "cargo metadata did not resolve wasmtime " + crate_version
        return True, "offline cargo metadata resolved wasmtime " + crate_version


def check_wasmtime(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    crate_cfg = cfg["crate"]
    capi_cfg = cfg["c_api"]
    crate_version = crate_cfg["version"]
    sources = sorted(Path.home().glob(f".cargo/registry/src/*/wasmtime-{crate_version}/Cargo.toml"))
    if not sources:
        problems.append(f"wasmtime-{crate_version} crate source cache absent")
    else:
        try:
            manifest = tomllib.loads(sources[0].read_text())
            equal_fact(problems, "cached wasmtime crate version", manifest.get("package", {}).get("version"), crate_version)
            equal_fact(problems, "cached wasmtime rust-version", manifest.get("package", {}).get("rust-version"), crate_cfg["rust_version_requirement"])
        except Exception as exc:
            problems.append(f"cached wasmtime manifest unreadable: {exc}")
    rust_toolchain = load_lock().get("rust", {}).get("toolchain", "1.96.0").split("-aarch64")[0]
    ok, meta_summary = cargo_metadata_probe(crate_version, list(crate_cfg["features"]), rust_toolchain)
    details.append(meta_summary)
    if not ok:
        problems.append("wasmtime crate offline metadata probe failed")

    prefix = Path(capi_cfg["prefix"])
    include = prefix / "include"
    lib = prefix / "lib"
    for required in [include / "wasmtime.h", lib / "libwasmtime.dylib"]:
        if not required.is_file():
            problems.append(f"missing C API artifact {required}")
    cli = run(["wasmtime", "--version"])
    equal_fact(problems, "wasmtime CLI version", cli["stdout"].strip(), capi_cfg["cli_version_output"])
    cc = shutil.which("cc")
    if not cc:
        problems.append("cc not found for C API compile probe")
    elif (include / "wasmtime.h").is_file() and (lib / "libwasmtime.dylib").is_file():
        code = r'''#include <wasmtime.h>
#include <stdio.h>
int main(void){
  wasm_config_t *c = wasm_config_new();
  wasmtime_config_consume_fuel_set(c, true);
  wasmtime_config_epoch_interruption_set(c, true);
  wasm_engine_t *e = wasm_engine_new_with_config(c);
  wasmtime_store_t *s = wasmtime_store_new(e, NULL, NULL);
  wasmtime_store_limiter(s, 1024, 1024, 1, 1, 1);
  wasmtime_context_t *cx = wasmtime_store_context(s);
  if (wasmtime_context_set_fuel(cx, 1000) != NULL) return 2;
  wasmtime_context_set_epoch_deadline(cx, 1);
  wasmtime_engine_increment_epoch(e);
  wasmtime_store_delete(s);
  wasm_engine_delete(e);
  puts("wasmtime-c-api fuel/epoch/limiter probe ok");
  return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="v26-z0-wasmtime-c-") as td:
            work = Path(td)
            source = work / "probe.c"
            exe = work / "probe"
            source.write_text(code, encoding="utf-8")
            compile_result = run([
                cc, str(source), "-I" + str(include), "-L" + str(lib),
                "-Wl,-rpath," + str(lib), "-lwasmtime", "-o", str(exe)
            ], timeout=40)
            if compile_result["exit"] != 0:
                problems.append("C API compile failed: " + compact(compile_result["text"]))
            else:
                executed = run([str(exe)], timeout=10)
                equal_fact(problems, "C API probe output", executed["stdout"].strip(), capi_cfg["compile_probe_output"])
                details.append("C API probe: " + compact(executed["stdout"]))
    status = "available" if not problems else "unavailable"
    return probe_result("wasmtime", cfg, status, "wasmtime crate metadata and C API probes verified", problems, details)


def check_swift(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    version = run(["swift", "--version"])
    stdout_lines = [line.strip() for line in version["stdout"].splitlines() if line.strip()]
    driver = version["stderr"].strip()
    first_line = ((driver + " ") if driver else "") + (stdout_lines[0] if stdout_lines else "")
    actual_version = first_line + ("; " + stdout_lines[1] if len(stdout_lines) > 1 else "")
    equal_fact(problems, "Apple Swift version", actual_version, cfg["apple_version_output"])
    details.append("swift: " + actual_version)

    sdk_list = run(["swift", "sdk", "list"])
    sdk_rows = {line.strip() for line in sdk_list["stdout"].splitlines() if line.strip()}
    for sdk in cfg["sdk_names"]:
        if sdk not in sdk_rows:
            problems.append(f"swift sdk list missing exact SDK row {sdk!r}; rows={sorted(sdk_rows)!r}")
    sdk_root = Path(cfg["sdk_root"]).expanduser()
    if not sdk_root.is_dir():
        problems.append(f"SDK root absent: {sdk_root}")
    else:
        artifact_root = sdk_root.parents[1]
        info_path = artifact_root / "info.json"
        if not info_path.is_file():
            problems.append(f"SDK info.json absent: {info_path}")
        else:
            try:
                info = json.loads(info_path.read_text())
                versions = {
                    artifact.get("version")
                    for artifact in info.get("artifacts", {}).values()
                    if isinstance(artifact, dict)
                }
                equal_fact(problems, "SDK artifact versions", versions, {cfg["sdk_artifact_version"]})
            except Exception as exc:
                problems.append(f"SDK info.json unreadable: {exc}")
    oss = Path(cfg["required_oss_swiftc"])
    equal_fact(problems, "required OSS swiftc presence", oss.is_file(), bool(cfg["required_oss_swiftc_present"]))

    if sdk_root.is_dir():
        with tempfile.TemporaryDirectory(prefix="v26-z0-swift-probe-") as td:
            work = Path(td)
            source = work / "probe.swift"
            source.write_text('@_cdecl("probe")\npublic func probe() -> Int32 { 1 }\n', encoding="utf-8")
            cmd = [
                "swiftc", "-target", "wasm32-unknown-wasip1",
                "-sdk", str(sdk_root / "WASI.sdk"),
                "-resource-dir", str(sdk_root / "swift.xctoolchain/usr/lib/swift"),
                "-enable-experimental-feature", "Embedded", "-wmo", "-parse-as-library",
                "-static-stdlib", "-O", "-c", str(source), "-o", str(work / "probe.o"),
            ]
            embedded = run(cmd, timeout=40)
            if embedded["exit"] == 0:
                problems.append("Apple swiftc Embedded wasm probe unexpectedly succeeded; lockfile is stale")
            else:
                contains_fact(problems, "Embedded wasm failure", embedded["text"], cfg["embedded_probe_error_fragment"])
                details.append("Embedded wasm expected failure: " + compact(embedded["stderr"], 180))
    status = "partial" if not problems else "mismatch"
    return probe_result("swift", cfg, status, "Apple Swift/SDK present; Embedded wasm unavailable as recorded", problems, details)


def duckdb_probe_script(extension_path: str) -> str:
    return f'''
import duckdb, json
extension_path = {extension_path!r}
con = duckdb.connect(":memory:", config={{"extension_directory": str(__import__("pathlib").Path(extension_path).parents[2]), "allow_unsigned_extensions": False}})
con.execute("LOAD sitting_duck")
version = con.execute("pragma version").fetchone()
rows = con.execute("select extension_name, loaded, installed, install_path from duckdb_extensions() where extension_name = 'sitting_duck'").fetchall()
count = con.execute("select count(*) from parse_ast_list_table('x = 1\\n','python')").fetchone()[0]
print(json.dumps({{"module": duckdb.__version__, "pragma": version, "rows": rows, "parse_count": count}}, sort_keys=True))
'''


def check_duckdb(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    duck_cfg = cfg["duckdb"]
    sd_cfg = cfg["sitting_duck"]
    python = ROOT / cfg["selected_python"]
    extension = Path(sd_cfg["extension_path"]).expanduser()
    if not python.is_file():
        problems.append(f"selected duckdb python absent: {python}")
    if not extension.is_file():
        problems.append(f"sitting_duck extension absent: {extension}")
    else:
        digest = hashlib.sha256(extension.read_bytes()).hexdigest()
        equal_fact(problems, "sitting_duck extension sha256", digest, sd_cfg["extension_sha256"])
        info = extension.with_suffix(extension.suffix + ".info")
        if not info.is_file():
            problems.append(f"sitting_duck info absent: {info}")
        elif sd_cfg["version"].encode() not in info.read_bytes():
            problems.append(f"sitting_duck info does not contain {sd_cfg['version']}")
    artifact_valid = not any("sitting_duck extension" in item or "sitting_duck info" in item for item in problems)
    if python.is_file() and extension.is_file() and artifact_valid:
        probe = run([str(python), "-c", duckdb_probe_script(str(extension))], timeout=30)
        if probe["exit"] != 0:
            problems.append("duckdb/sitting_duck runtime probe failed: " + compact(probe["text"]))
        else:
            try:
                payload = json.loads(probe["stdout"])
                pragma = payload.get("pragma") or []
                equal_fact(problems, "duckdb python package", payload.get("module"), duck_cfg["python_package_version"])
                equal_fact(problems, "duckdb engine", pragma[0] if len(pragma) > 0 else None, duck_cfg["engine_version"])
                equal_fact(problems, "duckdb engine source id", pragma[1] if len(pragma) > 1 else None, duck_cfg["engine_source_id"])
                rows = payload.get("rows") or []
                if not rows or not rows[0][1] or not rows[0][2]:
                    problems.append(f"sitting_duck metadata row not loaded+installed: {rows!r}")
                elif Path(str(rows[0][3])).expanduser() != extension:
                    problems.append(f"sitting_duck install_path mismatch: expected {str(extension)!r}, got {rows[0][3]!r}")
                if not isinstance(payload.get("parse_count"), int) or payload["parse_count"] <= 0:
                    problems.append(f"parse probe returned non-positive count: {payload.get('parse_count')!r}")
                details.append(f"duckdb={payload.get('module')} engine={pragma} parse_count={payload.get('parse_count')}")
            except json.JSONDecodeError:
                problems.append("duckdb probe emitted non-JSON output: " + compact(probe["stdout"]))
    status = "available" if not problems else "unavailable"
    return probe_result("duckdb_sitting_duck", cfg, status, "DuckDB 2.0.1 + sitting_duck v1.19.0 offline load verified", problems, details)


def uv_check_env() -> dict[str, str]:
    env = safe_env()
    for key in ["UV_NO_SYNC", "UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"]:
        env.pop(key, None)
    env["UV_FROZEN"] = "1"
    return env


def check_python_uv(cfg: dict[str, Any]) -> Probe:
    problems: list[str] = []
    details: list[str] = []
    version_file = (ROOT / ".python-version").read_text(encoding="utf-8").strip() if (ROOT / ".python-version").is_file() else None
    equal_fact(problems, ".python-version", version_file, cfg["python_version_file"])
    python = ROOT / cfg["python_executable"]
    if not python.is_file():
        problems.append(f"project python absent: {python}")
    else:
        pv = run([str(python), "--version"])
        equal_fact(problems, "project python version", pv["stdout"].strip(), cfg["python_version_output"])
        prefix = run([str(python), "-c", "import sys; print(sys.prefix)"])
        equal_fact(problems, "project python sys.prefix", prefix["stdout"].strip(), str(ROOT / ".venv"))
        details.append("python: " + pv["stdout"].strip() + " prefix=" + prefix["stdout"].strip())
    uv = run(["uv", "--version"])
    equal_fact(problems, "uv version", uv["stdout"].strip(), cfg["uv_version_output"])
    details.append("uv: " + uv["stdout"].strip())

    sync_check = run(["uv", "sync", "--check", "--frozen"], env=uv_check_env(), timeout=40)
    equal_fact(problems, "uv sync --check --frozen exit", sync_check["exit"], cfg["root_uv_sync_check_expected_exit"])
    contains_fact(problems, "uv sync --check --frozen output", sync_check["text"], cfg["root_uv_sync_check_expected_fragment"])
    details.append(f"uv sync check exit {sync_check['exit']}: " + compact(sync_check["text"], 180))
    status = "available" if not problems else "mismatch"
    return probe_result("python_uv", cfg, status, "Python/uv and root uv project harness verified", problems, details)

CHECKERS = {
    "postgresql": check_postgresql,
    "wasm_tools": check_wasm_tools,
    "rust": check_rust,
    "pgrx": check_pgrx,
    "wasmtime": check_wasmtime,
    "swift": check_swift,
    "duckdb_sitting_duck": check_duckdb,
    "python_uv": check_python_uv,
}


def schema_problems(lock: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for key in REQUIRED_KEYS:
        if key not in lock or not isinstance(lock[key], dict):
            problems.append(f"missing tool key {key}")
            continue
        missing = sorted(REQUIRED_LOCK_FIELDS - set(lock[key]))
        if missing:
            problems.append(f"{key} missing fields {missing}")
        if lock[key].get("status") not in {"available", "partial", "unavailable"}:
            problems.append(f"{key} invalid status {lock[key].get('status')!r}")
    return problems


def check_references() -> Probe:
    problems: list[str] = []
    details: list[str] = []
    for rel in PLAN_FILES:
        path = ROOT / rel
        if not path.is_file():
            problems.append(f"plan absent: {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        if "v26/toolchain-lock.toml" not in text:
            problems.append(f"{rel}: no reference to v26/toolchain-lock.toml")
        for lineno, line in enumerate(text.splitlines(), 1):
            if REFERENCE_EXEMPTION_MARKER in line:
                continue
            for label, pattern in TOOL_VERSION_PATTERNS:
                if re.search(pattern, line, flags=re.IGNORECASE):
                    problems.append(f"{rel}:{lineno}: hardcoded {label} version reference: {line.strip()}")
        details.append(f"scanned {rel}")
    return Probe(
        key="references",
        ok=not problems,
        expected_status="pass",
        actual_status="pass" if not problems else "fail",
        summary="downstream plan references point to lockfile; no targeted hardcoded toolchain versions" if not problems else "; ".join(problems),
        details=details + [f"problem: {item}" for item in problems],
    )


def run_checker(key: str, cfg: dict[str, Any]) -> Probe:
    try:
        return CHECKERS[key](cfg)
    except Exception as exc:
        return Probe(
            key=key,
            ok=False,
            expected_status=str(cfg.get("status", "unknown")),
            actual_status="error",
            summary=f"checker raised {type(exc).__name__}: {exc}",
        )


def load_lock() -> dict[str, Any]:
    with LOCK_PATH.open("rb") as handle:
        return tomllib.load(handle)


def print_probe(probe: Probe, *, verbose: bool = False) -> None:
    mark = "PASS" if probe.ok else "FAIL"
    print(f"[{probe.key}] {mark} expected={probe.expected_status} actual={probe.actual_status} — {probe.summary}")
    if verbose or not probe.ok:
        for detail in probe.details:
            print(f"  - {detail}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify v26 Z0 toolchain lockfile against local facts")
    parser.add_argument("--key", choices=REQUIRED_KEYS, help="verify one tool key only")
    parser.add_argument("--keys-only", action="store_true", help="skip downstream plan reference check")
    parser.add_argument("--check-references", action="store_true", help="run only downstream plan reference check")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--verbose", action="store_true", help="print all probe details")
    args = parser.parse_args(argv)

    try:
        lock = load_lock()
    except Exception as exc:
        print(f"LOCKFILE FAIL unreadable: {exc}")
        return 2

    probes: list[Probe] = []
    schema = schema_problems(lock)
    if schema:
        probes.append(Probe("coverage", False, "complete", "incomplete", "; ".join(schema)))

    if args.check_references:
        probes.append(check_references())
    elif args.key:
        if args.key in lock:
            probes.append(run_checker(args.key, lock[args.key]))
    else:
        for key in REQUIRED_KEYS:
            if key in lock and isinstance(lock[key], dict):
                probes.append(run_checker(key, lock[key]))
        if not args.keys_only:
            probes.append(check_references())

    ok = bool(probes) and all(probe.ok for probe in probes) and not schema
    postgres = next((probe for probe in probes if probe.key == "postgresql"), None)
    stop_triggered = postgres.scratch_failure if postgres is not None else None

    if args.json:
        print(json.dumps({
            "ok": ok,
            "lockfile": str(LOCK_PATH),
            "coverage_keys": list(REQUIRED_KEYS),
            "scratch_pg_stop_condition_triggered": stop_triggered,
            "probes": [probe.__dict__ for probe in probes],
        }, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if schema:
            print_probe(probes[0], verbose=True)
            remaining = probes[1:]
        else:
            print(f"[coverage] PASS {len(REQUIRED_KEYS)}/8 required tool keys present")
            remaining = probes
        for probe in remaining:
            print_probe(probe, verbose=args.verbose)
        if postgres is not None:
            state = "TRIGGERED" if stop_triggered else "not-triggered"
            print(f"[stop-condition] {state} scratch PostgreSQL availability")
        else:
            print("[stop-condition] not-run scratch PostgreSQL availability")
        print("RESULT", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
