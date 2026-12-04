#!/usr/bin/env python3
"""v26-Z1a WIT contract and canonical-ABI probe harness.

Spike/contract regression harness only; this is not production engine code.
It uses the versions recorded in v26/toolchain-lock.toml and does not install,
download, upgrade, or invoke wit-bindgen.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = Path("v26/toolchain-lock.toml")
WIT_PATH = Path("v26/contracts/wit/fiber.wit")
WIT_README = Path("v26/contracts/wit/README.md")
RESERVED_PATH = Path("v26/contracts/wit/reserved-keywords.txt")
ABI_LOCK = Path("v26/contracts/abi-lock-v0.md")
PROBE_DIR = Path("v26/z1a/probes")
ARTIFACTS = PROBE_DIR / "artifacts"
STEP_WAT = PROBE_DIR / "step_probe.wat"
HOST_C = PROBE_DIR / "host_probe.c"
CORE_WASM = ARTIFACTS / "step-core.wasm"
EMBEDDED_WASM = ARTIFACTS / "step-embedded.wasm"
COMPONENT_WASM = ARTIFACTS / "step-component.wasm"
HOST_BIN = ARTIFACTS / "host_probe"
HOST_JSON = ARTIFACTS / "host-probe.json"
FIBER_WIT_JSON = ARTIFACTS / "fiber-wit-json.json"
COMPONENT_WIT_JSON = ARTIFACTS / "component-wit-json.json"
COMPONENT_PRINT = ARTIFACTS / "component-print.txt"
DUMMY_CORE_WAT = ARTIFACTS / "dummy-core.wat"
CLOSED_SCHEMA_JSON = ARTIFACTS / "closed-schema-probes.json"
BUILD_LOG_JSON = ARTIFACTS / "build-log.json"
DIGEST_MANIFEST_JSON = ARTIFACTS / "digest-manifest.json"

MANDATORY_RESERVED = {"fiber_ref", "episode", "pin", "ledger", "route", "target"}
EXPECTED_INPUT_HEX = "41424300ff"
EXPECTED_ERROR = "empty input"


class CheckFailure(Exception):
    pass


class CommandLog:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    def add(self, argv: list[str], exit_code: int, stdout: bytes, stderr: bytes) -> None:
        self.entries.append(
            {
                "argv": argv,
                "exit": exit_code,
                "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
                "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
                "stdout_preview": compact_bytes(stdout),
                "stderr_preview": compact_bytes(stderr),
            }
        )


COMMANDS = CommandLog()


def compact_bytes(data: bytes, limit: int = 240) -> str:
    text = data.decode("utf-8", errors="replace")
    text = " ".join(text.strip().split())
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def rel(path: Path) -> str:
    return path.as_posix()


def run_cmd(
    argv: list[str],
    *,
    stdout_path: Path | None = None,
    expect: int | None = 0,
    timeout: int = 30,
) -> subprocess.CompletedProcess[bytes]:
    try:
        done = subprocess.run(
            argv,
            cwd=ROOT,
            env={**os.environ, "CARGO_NET_OFFLINE": "true", "RUSTUP_AUTO_INSTALL": "0"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise CheckFailure(f"missing executable for command {argv[0]!r}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise CheckFailure(f"command timeout after {timeout}s: {argv!r}") from exc
    COMMANDS.add(argv, done.returncode, done.stdout, done.stderr)
    if stdout_path is not None:
        (ROOT / stdout_path).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / stdout_path).write_bytes(done.stdout)
    if expect is not None and done.returncode != expect:
        raise CheckFailure(
            "command exit mismatch: "
            + " ".join(argv)
            + f" expected {expect}, got {done.returncode}; stderr={compact_bytes(done.stderr)!r}"
        )
    return done


def sha256_file(path: Path) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def write_json(path: Path, value: Any) -> None:
    (ROOT / path).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_lock() -> dict[str, Any]:
    try:
        with (ROOT / LOCK_PATH).open("rb") as handle:
            return tomllib.load(handle)
    except Exception as exc:
        raise CheckFailure(f"cannot read toolchain lockfile {rel(LOCK_PATH)}: {exc}") from exc


def locked_tools(lock: dict[str, Any]) -> dict[str, Any]:
    try:
        wasm_tools = lock["wasm_tools"]
        wit_bindgen = wasm_tools["wit_bindgen"]
        wasmtime_c = lock["wasmtime"]["c_api"]
    except KeyError as exc:
        raise CheckFailure(f"toolchain lockfile missing required key: {exc}") from exc
    if wasm_tools.get("status") != "available":
        raise CheckFailure("lockfile wasm_tools status is not available")
    if wit_bindgen.get("cli_present") is not False or wit_bindgen.get("status") != "unavailable":
        raise CheckFailure("lockfile no longer records wit-bindgen CLI unavailable; review probe path before rerunning")
    prefix = Path(str(wasmtime_c.get("prefix", "")))
    if not prefix.is_absolute() or not (prefix / "include").is_dir() or not (prefix / "lib").is_dir():
        raise CheckFailure(f"lockfile wasmtime.c_api prefix invalid or incomplete: {prefix}")
    if not any((prefix / "lib").glob("libwasmtime.*")):
        raise CheckFailure(f"lockfile wasmtime.c_api prefix has no libwasmtime library: {prefix / 'lib'}")
    clang = shutil.which("clang")
    if clang is None:
        raise CheckFailure("clang is required for the local C host probe but is absent from PATH")
    return {
        "wasm_tools_executable": str(wasm_tools.get("executable", "wasm-tools")),
        "wasm_tools_version_output": str(wasm_tools.get("version_output", "")),
        "wasmtime_prefix": prefix,
        "wasmtime_cli_version_output": str(wasmtime_c.get("cli_version_output", "")),
        "clang": clang,
        "clang_expected_fragment": clang_fragment_from_lock(lock),
    }


def clang_fragment_from_lock(lock: dict[str, Any]) -> str | None:
    supporting = str(lock.get("swift", {}).get("supporting_tools", ""))
    match = re.search(r"Homebrew clang (\d+(?:\.\d+)*)", supporting)
    if not match:
        return None
    return f"Homebrew clang version {match.group(1)}"


def check_tool_versions(tools: dict[str, Any]) -> None:
    wt = run_cmd([tools["wasm_tools_executable"], "--version"])
    actual_wt = wt.stdout.decode("utf-8", errors="replace").strip()
    if actual_wt != tools["wasm_tools_version_output"]:
        raise CheckFailure(
            f"wasm-tools version drift: lockfile {tools['wasm_tools_version_output']!r}, actual {actual_wt!r}"
        )
    wt_cli = run_cmd(["wasmtime", "--version"])
    actual_wasmtime = wt_cli.stdout.decode("utf-8", errors="replace").strip()
    if actual_wasmtime != tools["wasmtime_cli_version_output"]:
        raise CheckFailure(
            f"wasmtime CLI drift: lockfile {tools['wasmtime_cli_version_output']!r}, actual {actual_wasmtime!r}"
        )
    clangv = run_cmd([tools["clang"], "--version"])
    first_line = clangv.stdout.decode("utf-8", errors="replace").splitlines()[0]
    expected = tools["clang_expected_fragment"]
    if expected is not None and expected not in first_line:
        raise CheckFailure(f"clang drift: lockfile supporting_tools implies {expected!r}, actual {first_line!r}")


def declaration_symbols(wit_doc: dict[str, Any]):
    """Yield WIT declaration identifiers only, deliberately excluding docs/comments."""
    for package in wit_doc.get("packages", []):
        if isinstance(package.get("name"), str):
            yield package["name"]
        for key in list(package.get("interfaces", {})) + list(package.get("worlds", {})):
            if isinstance(key, str):
                yield key
    for world in wit_doc.get("worlds", []):
        if isinstance(world.get("name"), str):
            yield world["name"]
        for direction in ("imports", "exports"):
            entries = world.get(direction, {})
            if not isinstance(entries, dict):
                continue
            for key, value in entries.items():
                if isinstance(key, str):
                    yield key
                function = value.get("function", {}) if isinstance(value, dict) else {}
                if isinstance(function.get("name"), str):
                    yield function["name"]
                for param in function.get("params", []):
                    if isinstance(param.get("name"), str):
                        yield param["name"]
    for interface in wit_doc.get("interfaces", []):
        if isinstance(interface.get("name"), str):
            yield interface["name"]
        functions = interface.get("functions", {})
        if isinstance(functions, dict):
            for key, function in functions.items():
                if isinstance(key, str):
                    yield key
                if isinstance(function, dict):
                    if isinstance(function.get("name"), str):
                        yield function["name"]
                    for param in function.get("params", []):
                        if isinstance(param.get("name"), str):
                            yield param["name"]
    for type_entry in wit_doc.get("types", []):
        if isinstance(type_entry.get("name"), str):
            yield type_entry["name"]


def normalized_symbol(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def load_reserved_words() -> list[str]:
    words: list[str] = []
    for line in (ROOT / RESERVED_PATH).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        words.append(stripped)
    if not words:
        raise CheckFailure("reserved-keywords.txt is empty")
    normalized = {normalized_symbol(word) for word in words}
    missing = {normalized_symbol(word) for word in MANDATORY_RESERVED} - normalized
    if missing:
        raise CheckFailure("reserved-keywords.txt missing mandatory entries: " + ",".join(sorted(missing)))
    return words


def parse_wit_json(tools: dict[str, Any]) -> dict[str, Any]:
    done = run_cmd(
        [tools["wasm_tools_executable"], "component", "wit", "--json", rel(WIT_PATH)],
        stdout_path=FIBER_WIT_JSON,
    )
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"wasm-tools did not emit valid WIT JSON: {exc}") from exc


def check_world_shape(wit_doc: dict[str, Any]) -> None:
    packages = wit_doc.get("packages", [])
    worlds = wit_doc.get("worlds", [])
    if len(packages) != 1 or packages[0].get("name") != "pgagent:fiber@0.1.0":
        raise CheckFailure(f"fiber.wit package mismatch: {packages!r}")
    if len(worlds) != 1 or worlds[0].get("name") != "fiber":
        raise CheckFailure(f"fiber.wit world mismatch: {worlds!r}")
    world = worlds[0]
    imports = world.get("imports")
    exports = world.get("exports")
    if imports != {}:
        raise CheckFailure(f"fiber.wit imports must be exactly zero, got {imports!r}")
    if not isinstance(exports, dict) or set(exports) != {"step"}:
        raise CheckFailure(f"fiber.wit exports must be exactly {{step}}, got {exports!r}")
    function = exports["step"].get("function", {})
    params = function.get("params", [])
    types = wit_doc.get("types", [])
    if len(params) != 1 or params[0].get("name") != "input":
        raise CheckFailure(f"step params mismatch: {params!r}")
    try:
        input_type = types[params[0]["type"]]
        result_type = types[function["result"]]
    except (KeyError, IndexError, TypeError) as exc:
        raise CheckFailure("step type references cannot be resolved in WIT JSON") from exc
    if input_type.get("kind") != {"list": "u8"}:
        raise CheckFailure(f"step input type mismatch: {input_type!r}")
    if result_type.get("kind", {}).get("result", {}).get("ok") != params[0]["type"]:
        raise CheckFailure(f"step ok type is not the same list<u8> type index: {result_type!r}")
    if result_type.get("kind", {}).get("result", {}).get("err") != "string":
        raise CheckFailure(f"step err type is not string: {result_type!r}")
    if wit_doc.get("interfaces") != []:
        raise CheckFailure(f"fiber.wit must not declare interfaces outside the world: {wit_doc.get('interfaces')!r}")
    named_types = [entry.get("name") for entry in types if entry.get("name") is not None]
    if named_types:
        raise CheckFailure(f"fiber.wit must not declare named types in v0.1.0: {named_types!r}")


def check_reserved_words(wit_doc: dict[str, Any]) -> None:
    words = load_reserved_words()
    violations: list[str] = []
    symbols = sorted(set(declaration_symbols(wit_doc)))
    for symbol in symbols:
        nsym = normalized_symbol(symbol)
        for word in words:
            nword = normalized_symbol(word)
            if nword and nword in nsym:
                violations.append(f"{word!r} in declaration symbol {symbol!r}")
    if violations:
        raise CheckFailure("reserved keyword violation: " + "; ".join(violations))


def build_component(tools: dict[str, Any]) -> None:
    (ROOT / ARTIFACTS).mkdir(parents=True, exist_ok=True)
    wt = tools["wasm_tools_executable"]
    run_cmd([wt, "parse", rel(STEP_WAT), "-o", rel(CORE_WASM)])
    run_cmd([wt, "validate", rel(CORE_WASM)])
    run_cmd([wt, "component", "embed", rel(WIT_PATH), rel(CORE_WASM), "-o", rel(EMBEDDED_WASM)])
    run_cmd([wt, "validate", rel(EMBEDDED_WASM)])
    run_cmd([wt, "component", "new", "--reject-legacy-names", rel(EMBEDDED_WASM), "-o", rel(COMPONENT_WASM)])
    run_cmd([wt, "validate", rel(COMPONENT_WASM)])
    run_cmd([wt, "component", "targets", rel(WIT_PATH), rel(COMPONENT_WASM)])
    run_cmd([wt, "print", rel(COMPONENT_WASM)], stdout_path=COMPONENT_PRINT)
    run_cmd([wt, "component", "wit", "--json", rel(COMPONENT_WASM)], stdout_path=COMPONENT_WIT_JSON)
    run_cmd([wt, "component", "embed", "--dummy", rel(WIT_PATH), "-t"], stdout_path=DUMMY_CORE_WAT)

    dummy = (ROOT / DUMMY_CORE_WAT).read_text(encoding="utf-8")
    for needle in ["cm32p2||step", "cm32p2_realloc", "cm32p2_memory", "(param i32 i32) (result i32)"]:
        if needle not in dummy:
            raise CheckFailure(f"dummy core template missing {needle!r}")
    printed = (ROOT / COMPONENT_PRINT).read_text(encoding="utf-8")
    for needle in ["canon lift", "cm32p2||step", "cm32p2_realloc", "string-encoding=utf8", "post-return"]:
        if needle not in printed:
            raise CheckFailure(f"component print missing {needle!r}")


def check_component_digest_and_shape() -> None:
    abi_text = (ROOT / ABI_LOCK).read_text(encoding="utf-8")
    match = re.search(r"z1a-component-sha256:([0-9a-f]{64})", abi_text)
    if not match:
        raise CheckFailure("abi-lock-v0.md missing z1a-component-sha256 machine marker")
    actual = sha256_file(COMPONENT_WASM)
    if actual != match.group(1):
        raise CheckFailure(f"probe component digest drift: abi-lock {match.group(1)}, actual {actual}")
    try:
        component_doc = json.loads((ROOT / COMPONENT_WIT_JSON).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"component WIT JSON unreadable: {exc}") from exc
    worlds = component_doc.get("worlds", [])
    if len(worlds) != 1:
        raise CheckFailure(f"probe component world count mismatch: {len(worlds)}")
    world = worlds[0]
    if world.get("imports") != {}:
        raise CheckFailure(f"probe component imports must be zero: {world.get('imports')!r}")
    exports = world.get("exports")
    if not isinstance(exports, dict) or set(exports) != {"step"}:
        raise CheckFailure(f"probe component exports must be exactly {{step}}: {exports!r}")


def compile_and_run_host_probe(tools: dict[str, Any]) -> None:
    prefix: Path = tools["wasmtime_prefix"]
    run_cmd(
        [
            tools["clang"],
            "-std=c11",
            "-Wall",
            "-Wextra",
            f"-I{prefix / 'include'}",
            rel(HOST_C),
            f"-L{prefix / 'lib'}",
            f"-Wl,-rpath,{prefix / 'lib'}",
            "-lwasmtime",
            "-o",
            rel(HOST_BIN),
        ],
        timeout=60,
    )
    run_cmd([rel(HOST_BIN), rel(COMPONENT_WASM), rel(HOST_JSON)])
    try:
        evidence = json.loads((ROOT / HOST_JSON).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"host probe did not emit valid JSON: {exc}") from exc
    ok = evidence.get("ok_case", {})
    empty = evidence.get("empty_case", {})
    expectations = {
        "input_hex": EXPECTED_INPUT_HEX,
        "payload_len": 37,
        "magic_hex": "5a314148",
        "in_len": 5,
        "realloc_count": 1,
        "realloc_align": 1,
        "realloc_new_len": 5,
        "echo_hex": EXPECTED_INPUT_HEX,
    }
    for key, expected in expectations.items():
        if ok.get(key) != expected:
            raise CheckFailure(f"host probe ok_case.{key}: expected {expected!r}, got {ok.get(key)!r}")
    if ok.get("result_is_ok") is not True:
        raise CheckFailure("host probe ok_case did not lift result::ok")
    if ok.get("realloc_ptr") != ok.get("in_ptr"):
        raise CheckFailure(
            f"host probe input pointer mismatch: realloc_ptr={ok.get('realloc_ptr')!r}, in_ptr={ok.get('in_ptr')!r}"
        )
    ret_ptr = ok.get("ret_ptr")
    if not isinstance(ret_ptr, int) or ret_ptr == 0 or ret_ptr % 4 != 0 or ret_ptr == ok.get("in_ptr"):
        raise CheckFailure(f"host probe ret_ptr is not a distinct 4-aligned callee allocation: {ret_ptr!r}")
    if empty.get("result_is_ok") is not False or empty.get("error_string") != EXPECTED_ERROR:
        raise CheckFailure(f"host probe empty_case mismatch: {empty!r}")


def closed_schema_probes(tools: dict[str, Any]) -> None:
    wt = tools["wasm_tools_executable"]
    report: dict[str, Any] = {}
    for name in ["extra-export", "extra-import"]:
        wit = PROBE_DIR / f"{name}.wit"
        embedded = ARTIFACTS / f"{name}-embedded.wasm"
        component = ARTIFACTS / f"{name}-component.wasm"
        run_cmd([wt, "component", "embed", "--dummy", rel(wit), "-o", rel(embedded)])
        run_cmd([wt, "component", "new", "--reject-legacy-names", rel(embedded), "-o", rel(component)])
        wit_json = run_cmd([wt, "component", "wit", "--json", rel(component)])
        doc = json.loads(wit_json.stdout)
        world = doc["worlds"][0]
        target = run_cmd(
            [wt, "component", "targets", rel(WIT_PATH), rel(component)],
            expect=None,
        )
        report[name.replace("-", "_")] = {
            "component_export_count": len(world.get("exports", {})),
            "component_import_count": len(world.get("imports", {})),
            "targets_exit": target.returncode,
            "targets_stderr_preview": compact_bytes(target.stderr),
        }
    extra_export = report["extra_export"]
    extra_import = report["extra_import"]
    if extra_export["component_export_count"] != 2 or extra_export["component_import_count"] != 0:
        raise CheckFailure(f"extra-export probe shape mismatch: {extra_export!r}")
    if extra_import["component_export_count"] != 1 or extra_import["component_import_count"] != 1:
        raise CheckFailure(f"extra-import probe shape mismatch: {extra_import!r}")
    if extra_export["targets_exit"] != 0:
        raise CheckFailure("locked wasm-tools no longer conforms extra-export component as compatible; inspect closed-schema evidence")
    if extra_import["targets_exit"] != 1 or "missing import named `extra`" not in extra_import["targets_stderr_preview"]:
        raise CheckFailure(f"extra-import target failure is not the expected unknown-import rejection: {extra_import!r}")
    report["interpretation"] = (
        "component targets answers world conformance, not exact closed-schema equality: "
        "an extra export remains conformant while an extra import is rejected. Production artifact loading "
        "must therefore perform a separate exact export/import surface comparison in C1."
    )
    write_json(CLOSED_SCHEMA_JSON, report)


def extract_digest_inputs(abi_text: str) -> list[Path]:
    match = re.search(
        r"<!--\s*z1a-digest-inputs:begin\s*-->(.*?)<!--\s*z1a-digest-inputs:end\s*-->",
        abi_text,
        flags=re.DOTALL,
    )
    if not match:
        raise CheckFailure("abi-lock-v0.md missing z1a-digest-inputs machine block")
    paths = [Path(item) for item in re.findall(r"`((?:v26|docs)/[^`]+)`", match.group(1))]
    if not paths:
        raise CheckFailure("abi-lock digest input block contains no paths")
    required = {
        WIT_PATH,
        WIT_README,
        RESERVED_PATH,
        ABI_LOCK,
        Path("v26/z1a/run_checks.py"),
        STEP_WAT,
        HOST_C,
        PROBE_DIR / "extra-export.wit",
        PROBE_DIR / "extra-import.wit",
        CORE_WASM,
        EMBEDDED_WASM,
        COMPONENT_WASM,
        ARTIFACTS / "extra-export-embedded.wasm",
        ARTIFACTS / "extra-export-component.wasm",
        ARTIFACTS / "extra-import-embedded.wasm",
        ARTIFACTS / "extra-import-component.wasm",
        COMPONENT_PRINT,
        FIBER_WIT_JSON,
        COMPONENT_WIT_JSON,
        DUMMY_CORE_WAT,
        HOST_JSON,
        CLOSED_SCHEMA_JSON,
        BUILD_LOG_JSON,
        LOCK_PATH,
    }
    missing_from_list = required - set(paths)
    if missing_from_list:
        raise CheckFailure("abi-lock digest input set missing required paths: " + ", ".join(rel(p) for p in sorted(missing_from_list)))
    missing_files = [path for path in paths if not (ROOT / path).is_file()]
    if missing_files:
        raise CheckFailure("digest input files absent: " + ", ".join(rel(p) for p in missing_files))
    return paths


def check_abi_lock_structure() -> list[Path]:
    abi_text = (ROOT / ABI_LOCK).read_text(encoding="utf-8")
    if "**v0-draft**" not in abi_text:
        raise CheckFailure("abi-lock-v0.md missing v0-draft seal")
    if "规范约束" not in abi_text or "实测观察" not in abi_text:
        raise CheckFailure("abi-lock-v0.md missing 规范约束/实测观察 columns")
    section_match = re.search(r"## ABI 逐项锁定表(.*?)(?=\n## )", abi_text, flags=re.DOTALL)
    if not section_match:
        raise CheckFailure("abi-lock-v0.md missing ABI 逐项锁定表 section")
    rows = [line for line in section_match.group(1).splitlines() if line.startswith("|")]
    data_rows = [line for line in rows if not re.match(r"^\|\s*-", line) and "事项" not in line]
    if len(data_rows) < 8:
        raise CheckFailure(f"ABI lock table has too few rows: {len(data_rows)}")
    for line in data_rows:
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if len(cells) != 3 or any(not cell for cell in cells):
            raise CheckFailure(f"ABI lock row does not have exactly three non-empty cells after markdown escaping: {line[:100]}")
    return extract_digest_inputs(abi_text)


def write_build_log(tools: dict[str, Any]) -> None:
    artifact_paths = [
        CORE_WASM,
        EMBEDDED_WASM,
        COMPONENT_WASM,
        COMPONENT_PRINT,
        FIBER_WIT_JSON,
        COMPONENT_WIT_JSON,
        DUMMY_CORE_WAT,
        HOST_JSON,
        CLOSED_SCHEMA_JSON,
    ]
    artifacts = {rel(path): sha256_file(path) for path in artifact_paths if (ROOT / path).is_file()}
    write_json(
        BUILD_LOG_JSON,
        {
            "commands": COMMANDS.entries,
            "artifact_sha256": artifacts,
            "tool_versions": {
                "wasm_tools": tools["wasm_tools_version_output"],
                "wasmtime_c_api_cli": tools["wasmtime_cli_version_output"],
                "clang_path": tools["clang"],
            },
        },
    )


def digest_input_bytes(path: Path) -> bytes:
    data = (ROOT / path).read_bytes()
    if path.suffix == ".wasm":
        return data
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CheckFailure(f"digest input text file is not valid UTF-8: {rel(path)}") from exc
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def write_digest_manifest(inputs: list[Path]) -> None:
    entries = []
    aggregate = hashlib.sha256()
    for path in inputs:
        data = digest_input_bytes(path)
        digest = hashlib.sha256(data).hexdigest()
        entries.append({"path": rel(path), "bytes": len(data), "sha256": digest})
        aggregate.update(rel(path).encode("utf-8"))
        aggregate.update(b"\0")
        aggregate.update(bytes.fromhex(digest))
        aggregate.update(b"\n")
    write_json(
        DIGEST_MANIFEST_JSON,
        {
            "algorithm": "sha256",
            "aggregate_sha256": aggregate.hexdigest(),
            "inputs": entries,
            "note": "digest input set is declared in v26/contracts/abi-lock-v0.md; this manifest is generated output and is not part of its own input set",
        },
    )


def main() -> int:
    try:
        lock = load_lock()
        tools = locked_tools(lock)
        (ROOT / ARTIFACTS).mkdir(parents=True, exist_ok=True)
        check_tool_versions(tools)
        wit_doc = parse_wit_json(tools)
        check_world_shape(wit_doc)
        check_reserved_words(wit_doc)
        build_component(tools)
        check_component_digest_and_shape()
        compile_and_run_host_probe(tools)
        closed_schema_probes(tools)
        write_build_log(tools)
        digest_inputs = check_abi_lock_structure()
        write_digest_manifest(digest_inputs)
    except CheckFailure as exc:
        print(f"Z1A FAIL {exc}")
        return 1
    except Exception as exc:
        print(f"Z1A ERROR {type(exc).__name__}: {exc}")
        return 2

    print("[wasm-tools] PASS exact locked version")
    print("[fiber.wit] PASS parseable; package/world/signature exact; exports=1 imports=0")
    print("[reserved-keywords] PASS no contract declaration symbol contains a reserved word")
    print("[abi-probe] PASS standard32/cm32p2 component built without wit-bindgen; runtime ABI observations match")
    print("[abi-lock] PASS v0-draft, two-column table, digest input set complete")
    print(f"[digest] PASS sha256 manifest written to {rel(DIGEST_MANIFEST_JSON)}")
    print("Z1A PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
