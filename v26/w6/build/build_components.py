#!/usr/bin/env python3
"""Lane A offline positive-component builder for v26 W6.

This script is narrow implementation evidence only. It is not the W6 gate and
never writes coordinator evidence, handoff, or a RESULT PASS/FAIL line.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
W6 = ROOT / "v26" / "w6"
BUILD = W6 / "build"
REPRO_WORK = BUILD / "reproducibility-work"
TMPDIR = BUILD / "tmp"
ARTIFACTS = W6 / "artifacts" / "positive"
FIXTURES = W6 / "fixtures"
WIT = Path("v26/contracts/wit/fiber.wit")
EXPECTED_ABI = Path("v26/w6/abi/expected_abi.json")
REGISTRY = Path("v26/w6/registry.json")
MANIFEST = FIXTURES / "build-manifest.json"
TOOLCHAIN_JSON = BUILD / "toolchain.json"

CLANG = Path("/opt/homebrew/opt/llvm/bin/clang")
CLANGXX = Path("/opt/homebrew/opt/llvm/bin/clang++")
WASM_LD = Path("/opt/homebrew/bin/wasm-ld")
WASM_TOOLS = Path("/opt/homebrew/bin/wasm-tools")

CHILD_ENV = {
    "LC_ALL": "C",
    "PATH": "/opt/homebrew/bin:/usr/bin:/bin",
    "TMPDIR": str(TMPDIR),
}
ENV_ALLOWLIST = sorted(CHILD_ENV)

COMMON_COMPILE_FLAGS = [
    "--target=wasm32-unknown-unknown",
    "-O2",
    "-ffreestanding",
    "-nostdlib",
    "-fno-stack-protector",
    "-g0",
    f"-ffile-prefix-map={ROOT}=.",
    "-Wall",
    "-Wextra",
    "-Werror",
]
CPP_FLAGS = [
    "-fno-exceptions",
    "-fno-rtti",
    "-fno-threadsafe-statics",
    "-nostdinc++",
    "-Wglobal-constructors",
]
LINK_FLAGS = [
    "--no-entry",
    "--export-memory=cm32p2_memory",
    "--strip-all",
    "--initial-heap=16777216",
]
ARENA_SIZE_BYTES = 16 * 1024 * 1024
OVERSIZED_CASE_INPUT_BYTES = ARENA_SIZE_BYTES + 1

FRONTENDS: dict[str, dict[str, Any]] = {
    "c17": {
        "tool": CLANG,
        "driver": "clang",
        "language_flags": ["-x", "c", "-std=c17"],
        "glue": Path("v26/w6/bodies/c17/glue.c"),
        "body": Path("v26/w6/bodies/c17/body.c"),
        "extra_flags": [],
    },
    "cpp20": {
        "tool": CLANGXX,
        "driver": "clang++",
        "language_flags": ["-x", "c++", "-std=c++20"],
        "glue": Path("v26/w6/bodies/cpp20/glue.cc"),
        "body": Path("v26/w6/bodies/cpp20/body.cc"),
        "extra_flags": CPP_FLAGS,
    },
}

EXPECTED_CORE_EXPORTS = {
    "cm32p2||step": (["i32", "i32"], ["i32"]),
    "cm32p2_realloc": (["i32", "i32", "i32", "i32"], ["i32"]),
    "cm32p2||step_post": (["i32"], []),
    "cm32p2_initialize": ([], []),
}
LEGACY_NAMES = {"memory", "cabi_realloc", "step"}


class BuildFailure(Exception):
    pass


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def file_entry(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"path": rel(path), "missing": True}
    return {
        "path": rel(path),
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }


def canonical_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json_bytes(obj))


def preview_bytes(data: bytes, limit: int = 1600) -> str:
    text = data.decode("utf-8", errors="replace")
    if len(text) > limit:
        return text[:limit] + f"...<truncated {len(text) - limit} chars>"
    return text


def run_cmd(
    records: list[dict[str, Any]],
    command_id: str,
    argv: list[str],
    *,
    inputs: list[Path] | None = None,
    outputs: list[Path] | None = None,
    stdout_path: Path | None = None,
    stderr_path: Path | None = None,
    expect: int | str | None = 0,
    timeout: int = 120,
) -> dict[str, Any]:
    inputs = inputs or []
    outputs = outputs or []
    try:
        proc = subprocess.run(
            argv,
            cwd=str(ROOT),
            env=CHILD_ENV,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        timeout_hit = False
        returncode = proc.returncode
        stdout = proc.stdout
        stderr = proc.stderr
    except subprocess.TimeoutExpired as exc:
        timeout_hit = True
        returncode = None
        stdout = exc.stdout or b""
        stderr = (exc.stderr or b"") + f"<timeout after {timeout}s>".encode("utf-8")

    if stdout_path is not None:
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.write_bytes(stdout)
    if stderr_path is not None:
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        stderr_path.write_bytes(stderr)

    if expect is None:
        expectation_met = not timeout_hit
        expectation = "completed_without_timeout"
    elif expect == "nonzero":
        expectation_met = (not timeout_hit) and returncode not in (None, 0)
        expectation = "nonzero_exit"
    else:
        expectation_met = (not timeout_hit) and returncode == expect
        expectation = f"exit_{expect}"

    record = {
        "id": command_id,
        "argv": argv,
        "cwd": str(ROOT),
        "env_allowlist": ENV_ALLOWLIST,
        "env": {key: CHILD_ENV[key] for key in ENV_ALLOWLIST},
        "exit_code": returncode,
        "timeout": timeout_hit,
        "expectation": expectation,
        "expectation_met": expectation_met,
        "stdout_sha256": sha256_bytes(stdout),
        "stderr_sha256": sha256_bytes(stderr),
        "stdout_preview": preview_bytes(stdout),
        "stderr_preview": preview_bytes(stderr),
        "inputs": [file_entry(path) for path in inputs],
        "outputs": [file_entry(path) for path in outputs],
    }
    records.append(record)
    return record


def require_command(record: dict[str, Any]) -> None:
    if not record["expectation_met"]:
        raise BuildFailure(
            f"command {record['id']} failed expectation {record['expectation']}: "
            f"exit={record['exit_code']} stderr={record['stderr_preview']}"
        )


def remove_tree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


def prepare_directories() -> None:
    remove_tree(REPRO_WORK)
    remove_tree(TMPDIR)
    for name in ["c17", "cpp20", "xbuild"]:
        remove_tree(ARTIFACTS / name)
    REPRO_WORK.mkdir(parents=True, exist_ok=True)
    TMPDIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    FIXTURES.mkdir(parents=True, exist_ok=True)


def require_tools() -> None:
    for tool in [CLANG, CLANGXX, WASM_LD, WASM_TOOLS]:
        if not tool.is_file():
            raise BuildFailure(f"required tool is absent: {tool}")
        mode = tool.stat().st_mode
        if not (mode & stat.S_IXUSR):
            raise BuildFailure(f"required tool is not executable: {tool}")
    for path in [WIT, EXPECTED_ABI, REGISTRY]:
        if not (ROOT / path).is_file():
            raise BuildFailure(f"required frozen input is absent: {path}")
    for spec in FRONTENDS.values():
        for key in ["glue", "body"]:
            if not (ROOT / spec[key]).is_file():
                raise BuildFailure(f"required source is absent: {spec[key]}")


def collect_tool_versions(records: list[dict[str, Any]]) -> dict[str, Any]:
    specs = [
        ("clang", CLANG, "Homebrew clang version 23.1.6"),
        ("clang++", CLANGXX, "Homebrew clang version 23.1.6"),
        ("wasm-ld", WASM_LD, "Homebrew LLD 23.1.6"),
        ("wasm-tools", WASM_TOOLS, "wasm-tools 1.263.0"),
    ]
    tools: dict[str, Any] = {}
    for name, path, expected_first_line in specs:
        command_id = f"tool-version.{name}"
        record = run_cmd(records, command_id, [str(path), "--version"])
        require_command(record)
        first_line = record["stdout_preview"].splitlines()[0] if record["stdout_preview"].splitlines() else ""
        exact_match = first_line == expected_first_line or first_line.startswith(expected_first_line + " ")
        tools[name] = {
            "path": str(path),
            "resolved_path": str(path.resolve()),
            "version_command_id": command_id,
            "version_first_line": first_line,
            "version_stdout_sha256": record["stdout_sha256"],
            "version_stderr_sha256": record["stderr_sha256"],
            "expected_version_first_line": expected_first_line,
            "exact_version_observed": exact_match,
        }
        if not exact_match:
            raise BuildFailure(f"{name} version mismatch: expected {expected_first_line!r}, observed {first_line!r}")
    return tools


def write_toolchain_json(tools: dict[str, Any]) -> None:
    payload = {
        "schema_version": "w6-build-toolchain-v1",
        "boundary": "lane_a_measured_toolchain_facts_only; clang/wasm-ld are not independent W6 lockfile entries",
        "contract_wit": file_entry(ROOT / WIT),
        "expected_abi": file_entry(ROOT / EXPECTED_ABI),
        "registry": file_entry(ROOT / REGISTRY),
        "tools": tools,
        "offline": True,
        "network_used": False,
        "tool_install_or_upgrade": False,
    }
    write_json(TOOLCHAIN_JSON, payload)


def ordered_compile_flags(language_flags: list[str], extra_flags: list[str]) -> list[str]:
    return COMMON_COMPILE_FLAGS[:1] + language_flags + COMMON_COMPILE_FLAGS[1:] + extra_flags


def compile_flags(frontend: str) -> list[str]:
    spec = FRONTENDS[frontend]
    return ordered_compile_flags(spec["language_flags"], spec["extra_flags"])


def compile_argv(frontend: str, source: Path, output: Path) -> list[str]:
    spec = FRONTENDS[frontend]
    return [str(spec["tool"])] + compile_flags(frontend) + ["-c", source.as_posix(), "-o", output.as_posix()]


def build_frontend_once(records: list[dict[str, Any]], frontend: str, pass_name: str) -> dict[str, Path]:
    spec = FRONTENDS[frontend]
    base = REPRO_WORK / frontend / pass_name
    base.mkdir(parents=True, exist_ok=True)
    paths = {
        "glue_object": base / "glue.o",
        "body_object": base / "body.o",
        "core": base / f"{frontend}.core.wasm",
        "embedded": base / f"{frontend}.embedded.wasm",
        "component": base / f"{frontend}.component.wasm",
        "core_print": base / f"{frontend}.core.print.txt",
        "component_print": base / f"{frontend}.component.print.txt",
        "component_wit_txt": base / f"{frontend}.component-wit.txt",
        "component_wit_json": base / f"{frontend}.component-wit.json",
    }

    for stem, source_key, object_key in [
        ("glue", "glue", "glue_object"),
        ("body", "body", "body_object"),
    ]:
        source = ROOT / spec[source_key]
        output = paths[object_key]
        argv = compile_argv(frontend, spec[source_key], Path(output.relative_to(ROOT)))
        record = run_cmd(
            records,
            f"{frontend}.{pass_name}.compile.{stem}",
            argv,
            inputs=[source],
            outputs=[output],
        )
        require_command(record)

    link_inputs = [paths["glue_object"], paths["body_object"]]
    argv = [
        str(WASM_LD),
        *LINK_FLAGS,
        rel(paths["glue_object"]),
        rel(paths["body_object"]),
        "-o",
        rel(paths["core"]),
    ]
    record = run_cmd(records, f"{frontend}.{pass_name}.link.core", argv, inputs=link_inputs, outputs=[paths["core"]])
    require_command(record)

    wasm_tools_steps: list[tuple[str, list[str], list[Path], list[Path], Path | None]] = [
        (
            "validate.core",
            [str(WASM_TOOLS), "validate", rel(paths["core"])],
            [paths["core"]],
            [],
            None,
        ),
        (
            "component.embed",
            [str(WASM_TOOLS), "component", "embed", WIT.as_posix(), rel(paths["core"]), "-o", rel(paths["embedded"])],
            [ROOT / WIT, paths["core"]],
            [paths["embedded"]],
            None,
        ),
        (
            "validate.embedded",
            [str(WASM_TOOLS), "validate", rel(paths["embedded"])],
            [paths["embedded"]],
            [],
            None,
        ),
        (
            "component.new",
            [str(WASM_TOOLS), "component", "new", "--reject-legacy-names", rel(paths["embedded"]), "-o", rel(paths["component"])],
            [paths["embedded"]],
            [paths["component"]],
            None,
        ),
        (
            "validate.component",
            [str(WASM_TOOLS), "validate", rel(paths["component"])],
            [paths["component"]],
            [],
            None,
        ),
        (
            "print.core",
            [str(WASM_TOOLS), "print", rel(paths["core"])],
            [paths["core"]],
            [paths["core_print"]],
            paths["core_print"],
        ),
        (
            "print.component",
            [str(WASM_TOOLS), "print", rel(paths["component"])],
            [paths["component"]],
            [paths["component_print"]],
            paths["component_print"],
        ),
        (
            "component.wit.text",
            [str(WASM_TOOLS), "component", "wit", rel(paths["component"])],
            [paths["component"]],
            [paths["component_wit_txt"]],
            paths["component_wit_txt"],
        ),
        (
            "component.wit.json",
            [str(WASM_TOOLS), "component", "wit", "--json", rel(paths["component"])],
            [paths["component"]],
            [paths["component_wit_json"]],
            paths["component_wit_json"],
        ),
    ]
    for step_name, step_argv, inputs, outputs, stdout_path in wasm_tools_steps:
        record = run_cmd(
            records,
            f"{frontend}.{pass_name}.{step_name}",
            step_argv,
            inputs=inputs,
            outputs=outputs,
            stdout_path=stdout_path,
        )
        require_command(record)
    return paths


def parse_core_types(core_print: str) -> dict[int, tuple[list[str], list[str]]]:
    types: dict[int, tuple[list[str], list[str]]] = {}
    for line in core_print.splitlines():
        match = re.match(r"\s*\(type \(;(\d+);\) \(func(.*)\)\)\s*$", line)
        if not match:
            continue
        type_index = int(match.group(1))
        body = match.group(2)
        params: list[str] = []
        results: list[str] = []
        for param_group in re.findall(r"\(param\s+([^)]*)\)", body):
            params.extend(param_group.split())
        for result_group in re.findall(r"\(result\s+([^)]*)\)", body):
            results.extend(result_group.split())
        types[type_index] = (params, results)
    return types


def audit_core_print(frontend: str, print_path: Path) -> dict[str, Any]:
    text = print_path.read_text(encoding="utf-8")
    types = parse_core_types(text)
    func_types: dict[int, int] = {}
    for line in text.splitlines():
        match = re.match(r"\s*\(func \(;(\d+);\) \(type (\d+)\)", line)
        if match:
            func_types[int(match.group(1))] = int(match.group(2))

    exports: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        match = re.match(r'\s*\(export "([^"]+)" \((func|memory) (\d+)\)\)', line)
        if not match:
            continue
        name, kind, index_text = match.groups()
        index = int(index_text)
        entry: dict[str, Any] = {"kind": kind, "index": index}
        if kind == "func":
            type_index = func_types.get(index)
            entry["type_index"] = type_index
            if type_index in types:
                params, results = types[type_index]
                entry["params"] = params
                entry["results"] = results
        exports[name] = entry

    import_count = len(re.findall(r"\(import\s", text))
    memory_match = re.search(r"\(memory \(;\d+;\) (\d+)(?:\s+(\d+))?\)", text)
    memory_min_pages = int(memory_match.group(1)) if memory_match else None
    memory_max_pages = int(memory_match.group(2)) if memory_match and memory_match.group(2) else None

    missing: list[str] = []
    signature_mismatches: list[dict[str, Any]] = []
    for name, (params, results) in EXPECTED_CORE_EXPORTS.items():
        entry = exports.get(name)
        if entry is None:
            missing.append(name)
            continue
        observed = (entry.get("params"), entry.get("results"))
        if entry.get("kind") != "func" or observed != (params, results):
            signature_mismatches.append(
                {"name": name, "expected": {"params": params, "results": results}, "observed": entry}
            )
    memory_entries = [name for name, entry in exports.items() if entry["kind"] == "memory"]
    exact_export_set = set(exports) == set(EXPECTED_CORE_EXPORTS) | {"cm32p2_memory"}
    legacy_found = sorted(LEGACY_NAMES & set(exports))
    unknown_found = sorted(set(exports) - (set(EXPECTED_CORE_EXPORTS) | {"cm32p2_memory"}))
    unreachable_count = len(re.findall(r"^\s*unreachable\s*$", text, flags=re.MULTILINE))
    capacity_constant_count = text.count(f"i32.const {ARENA_SIZE_BYTES}")
    oversize_boundary_constant_count = text.count(f"i32.const {OVERSIZED_CASE_INPUT_BYTES}")
    arena_realloc_static_evidence = {
        "logical_arena_size_bytes": ARENA_SIZE_BYTES,
        "frozen_oversized_input_len_bytes": OVERSIZED_CASE_INPUT_BYTES,
        "link_initial_heap_bytes": ARENA_SIZE_BYTES,
        "arena_capacity_constant_count_in_core_print": capacity_constant_count,
        "oversize_boundary_constant_count_in_core_print": oversize_boundary_constant_count,
        "unreachable_opcode_count_in_core_print": unreachable_count,
        "mechanism": "cm32p2_realloc enters the guest allocator before step; allocation beyond the logical 16 MiB arena executes the compiled unreachable trap path",
        "satisfied": capacity_constant_count > 0 and oversize_boundary_constant_count > 0 and unreachable_count > 0,
    }
    cxx_runtime_tokens_found = sorted(
        token for token in ["__cxa", "__wasm_call_ctors", "typeinfo", "vtable for"] if token in text
    )
    runtime_dependency_static_evidence = {
        "start_section_present_in_core_print": bool(re.search(r"^\s*\(start\s", text, flags=re.MULTILINE)),
        "cxx_runtime_or_constructor_tokens_found_in_core_print": cxx_runtime_tokens_found,
        "zero_imports_means_no_libc_or_cxx_runtime_import": import_count == 0,
        "satisfied": not cxx_runtime_tokens_found
        and not re.search(r"^\s*\(start\s", text, flags=re.MULTILINE)
        and import_count == 0,
    }
    satisfied = (
        import_count == 0
        and not missing
        and not signature_mismatches
        and memory_entries == ["cm32p2_memory"]
        and exact_export_set
        and not legacy_found
        and not unknown_found
        and arena_realloc_static_evidence["satisfied"]
        and runtime_dependency_static_evidence["satisfied"]
    )
    return {
        "frontend": frontend,
        "print_path": rel(print_path),
        "print_sha256": sha256_file(print_path),
        "core_import_count": import_count,
        "exports": exports,
        "memory_min_pages": memory_min_pages,
        "memory_max_pages": memory_max_pages,
        "missing_canonical_exports": missing,
        "signature_mismatches": signature_mismatches,
        "legacy_names_found": legacy_found,
        "unknown_exports_found": unknown_found,
        "exact_core_export_set": exact_export_set,
        "arena_realloc_static_evidence": arena_realloc_static_evidence,
        "runtime_dependency_static_evidence": runtime_dependency_static_evidence,
        "satisfied": satisfied,
    }


def audit_component(frontend: str, component_print_path: Path, wit_json_path: Path) -> dict[str, Any]:
    print_text = component_print_path.read_text(encoding="utf-8")
    wit_text = wit_json_path.read_text(encoding="utf-8")
    doc = json.loads(wit_text)
    worlds = doc.get("worlds", [])
    world = worlds[0] if worlds else {}
    imports = world.get("imports")
    exports = world.get("exports")
    step = exports.get("step", {}).get("function", {}) if isinstance(exports, dict) else {}
    types = doc.get("types", [])

    shape_errors: list[str] = []
    if len(worlds) != 1:
        shape_errors.append(f"world_count={len(worlds)}")
    if imports != {}:
        shape_errors.append("component_imports_nonzero")
    if not isinstance(exports, dict) or set(exports) != {"step"}:
        shape_errors.append("component_exports_not_exactly_step")
    params = step.get("params")
    if not isinstance(params, list) or len(params) != 1 or params[0].get("name") != "input":
        shape_errors.append("step_params_not_single_input")
    else:
        param_type = params[0].get("type")
        param_kind = types[param_type].get("kind") if isinstance(param_type, int) and param_type < len(types) else None
        if param_kind != {"list": "u8"}:
            shape_errors.append("step_input_not_list_u8")
    result_type = step.get("result")
    result_kind = types[result_type].get("kind") if isinstance(result_type, int) and result_type < len(types) else None
    if not isinstance(result_kind, dict) or "result" not in result_kind:
        shape_errors.append("step_result_not_result_type")
    else:
        result = result_kind["result"]
        ok_index = result.get("ok")
        ok_kind = types[ok_index].get("kind") if isinstance(ok_index, int) and ok_index < len(types) else None
        if ok_kind != {"list": "u8"} or result.get("err") != "string":
            shape_errors.append("step_result_not_result_list_u8_string")
    if step.get("async") is True:
        shape_errors.append("step_async_true")

    canon_lines = [line.strip() for line in print_text.splitlines() if "canon lift" in line and "$step" in line]
    canon_line = canon_lines[0] if canon_lines else ""
    canonical_options = []
    if "(memory " in canon_line:
        canonical_options.append("memory")
    if "(realloc " in canon_line:
        canonical_options.append("realloc")
    if "(post-return " in canon_line:
        canonical_options.append("post_return")
    if "string-encoding=utf8" in canon_line:
        encoding = "utf8-explicit-in-print"
        canonical_options.append("utf8")
    elif "string-encoding=utf16" in canon_line or "string-encoding=compact-utf16" in canon_line:
        encoding = "non-utf8"
    else:
        encoding = "utf8-implicit-no-encoding-token"
    canonical_options_satisfied = (
        encoding in {"utf8-explicit-in-print", "utf8-implicit-no-encoding-token"}
        and "memory" in canonical_options
        and "realloc" in canonical_options
        and "post_return" in canonical_options
    )

    satisfied = not shape_errors and canonical_options_satisfied
    return {
        "frontend": frontend,
        "component_print_path": rel(component_print_path),
        "component_print_sha256": sha256_file(component_print_path),
        "component_wit_json_path": rel(wit_json_path),
        "component_wit_json_sha256": sha256_file(wit_json_path),
        "component_imports": imports,
        "component_export_names": sorted(exports) if isinstance(exports, dict) else None,
        "step_type_shape": step,
        "shape_errors": shape_errors,
        "canon_lift_line": canon_line,
        "canonical_options_observed": canonical_options,
        "resolved_string_encoding": encoding,
        "canonical_options_satisfied": canonical_options_satisfied,
        "satisfied": satisfied,
    }


def compare_reproducibility(all_paths: dict[str, dict[str, dict[str, Path]]]) -> dict[str, Any]:
    comparisons: dict[str, Any] = {}
    all_equal = True
    item_names = [
        ("glue_object", "glue object"),
        ("body_object", "body object"),
        ("core", "core wasm"),
        ("embedded", "embedded wasm"),
        ("component", "component wasm"),
        ("core_print", "core print"),
        ("component_print", "component print"),
        ("component_wit_txt", "component wit text"),
        ("component_wit_json", "component wit json"),
    ]
    for frontend in sorted(all_paths):
        frontend_items: dict[str, Any] = {}
        for key, label in item_names:
            p1 = all_paths[frontend]["pass1"][key]
            p2 = all_paths[frontend]["pass2"][key]
            h1 = sha256_file(p1)
            h2 = sha256_file(p2)
            equal = h1 == h2
            all_equal = all_equal and equal
            frontend_items[key] = {
                "label": label,
                "pass1_path": rel(p1),
                "pass1_sha256": h1,
                "pass2_path": rel(p2),
                "pass2_sha256": h2,
                "byte_equal": equal,
            }
        comparisons[frontend] = frontend_items
    return {
        "schema_version": "w6-build-reproducibility-v1",
        "method": "each frontend was built independently in reproducibility-work/pass1 and reproducibility-work/pass2 with identical argv shape but distinct output directories",
        "cwasm": {
            "status": "not_produced_in_lane_a",
            "gate_impact": "required_missing_until_lane_b_w6_cwasm_compile_exists",
            "reason": "cwasm compilation is explicitly a Lane B host/runtime responsibility using the same wasmtime Engine configuration; Lane A does not implement or invoke that host crate",
        },
        "frontends": comparisons,
        "all_compared_outputs_byte_equal": all_equal,
    }


def copy_positive_artifacts(all_paths: dict[str, dict[str, dict[str, Path]]]) -> dict[str, Any]:
    copied: dict[str, Any] = {}
    artifact_keys = [
        ("core", ".core.wasm"),
        ("embedded", ".embedded.wasm"),
        ("component", ".component.wasm"),
        ("core_print", ".core.print.txt"),
        ("component_print", ".component.print.txt"),
        ("component_wit_txt", ".component-wit.txt"),
        ("component_wit_json", ".component-wit.json"),
    ]
    for frontend in sorted(all_paths):
        target_dir = ARTIFACTS / frontend
        target_dir.mkdir(parents=True, exist_ok=True)
        frontend_out: dict[str, Any] = {}
        for key, suffix in artifact_keys:
            source = all_paths[frontend]["pass1"][key]
            target = target_dir / f"{frontend}{suffix}"
            shutil.copyfile(source, target)
            frontend_out[key] = file_entry(target)
        copied[frontend] = frontend_out
    return copied


def find_single_line(source: Path, needle: str) -> int:
    lines = (ROOT / source).read_text(encoding="utf-8").splitlines()
    matches = [index + 1 for index, line in enumerate(lines) if needle in line]
    if len(matches) != 1:
        raise BuildFailure(f"expected exactly one designated construct {needle!r} in {source}, found {matches}")
    return matches[0]


def first_diagnostic(stderr_text: str) -> dict[str, Any] | None:
    for line in stderr_text.splitlines():
        match = re.match(r"([^:\n]+):(\d+):(\d+):\s+(?:fatal\s+)?error:\s*(.*)$", line)
        if match:
            return {
                "path": match.group(1),
                "line": int(match.group(2)),
                "column": int(match.group(3)),
                "message": match.group(4),
                "raw_line": line,
            }
    return None


def run_xbuild_controls(records: list[dict[str, Any]]) -> dict[str, Any]:
    outdir = ARTIFACTS / "xbuild"
    outdir.mkdir(parents=True, exist_ok=True)

    c17_body = FRONTENDS["c17"]["body"]
    cpp_body = FRONTENDS["cpp20"]["body"]
    c17_line = find_single_line(c17_body, "u8 *marker = c17_marker_storage();")
    cpp_namespace_line = find_single_line(cpp_body, "namespace w6cpp_body {")
    cpp_consteval_line = find_single_line(cpp_body, "consteval u32 output_prefix_bytes()")

    controls = [
        {
            "id": "c17_body_rejected_as_cpp20",
            "frontend_driver": "clang++",
            "source": c17_body,
            "designated_construct": "implicit void* to u8* conversion is valid C17 but ill-formed in C++20",
            "designated_line": c17_line,
            "argv": [str(CLANGXX)] + ordered_compile_flags(["-x", "c++", "-std=c++20"], CPP_FLAGS) + [
                "-c", c17_body.as_posix(), "-o", (REPRO_WORK / "xbuild" / "c17-body-as-cpp20.o").relative_to(ROOT).as_posix()
            ],
        },
        {
            "id": "cpp20_body_rejected_as_c17",
            "frontend_driver": "clang",
            "source": cpp_body,
            "designated_construct": "namespace is C++-only and must be the first C17 diagnostic",
            "designated_line": cpp_namespace_line,
            "argv": [str(CLANG)] + ordered_compile_flags(["-x", "c", "-std=c17"], []) + [
                "-c", cpp_body.as_posix(), "-o", (REPRO_WORK / "xbuild" / "cpp20-body-as-c17.o").relative_to(ROOT).as_posix()
            ],
        },
        {
            "id": "cpp20_std_floor",
            "frontend_driver": "clang++",
            "source": cpp_body,
            "designated_construct": "consteval requires C++20 and must be the first C++17 diagnostic",
            "designated_line": cpp_consteval_line,
            "argv": [str(CLANGXX)] + ordered_compile_flags(["-x", "c++", "-std=c++17"], CPP_FLAGS) + [
                "-c", cpp_body.as_posix(), "-o", (REPRO_WORK / "xbuild" / "cpp20-body-as-cpp17.o").relative_to(ROOT).as_posix()
            ],
        },
    ]

    results: dict[str, Any] = {}
    all_satisfied = True
    (REPRO_WORK / "xbuild").mkdir(parents=True, exist_ok=True)
    for control in controls:
        control_id = control["id"]
        stdout_path = outdir / f"{control_id}.stdout.txt"
        stderr_path = outdir / f"{control_id}.stderr.txt"
        record = run_cmd(
            records,
            f"xbuild.{control_id}",
            control["argv"],
            inputs=[ROOT / control["source"]],
            outputs=[],
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            expect=None,
        )
        stderr_text = record["stderr_preview"]
        # The manifest preview is bounded; use the preserved evidence file for exact parsing.
        full_stderr = stderr_path.read_text(encoding="utf-8", errors="replace")
        diagnostic = first_diagnostic(full_stderr)
        nonzero = record["exit_code"] not in (None, 0) and not record["timeout"]
        line_match = bool(diagnostic and diagnostic["line"] == control["designated_line"])
        satisfied = nonzero and line_match
        all_satisfied = all_satisfied and satisfied
        results[control_id] = {
            "argv": control["argv"],
            "source": control["source"].as_posix(),
            "designated_construct": control["designated_construct"],
            "designated_line": control["designated_line"],
            "exit_code": record["exit_code"],
            "nonzero_exit": nonzero,
            "first_diagnostic": diagnostic,
            "first_diagnostic_line_matches_designated_construct": line_match,
            "stdout_evidence": file_entry(stdout_path),
            "stderr_evidence": file_entry(stderr_path),
            "satisfied": satisfied,
        }
    return {
        "schema_version": "w6-build-xbuild-evidence-v1",
        "boundary": "build-layer frontend non-interchangeability controls only; component ABI erases source-language identity",
        "controls": results,
        "all_controls_satisfied": all_satisfied,
    }


def write_json_and_entry(path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    write_json(path, payload)
    return file_entry(path)


def artifact_independence(copied: dict[str, Any]) -> dict[str, Any]:
    pairs = []
    for artifact_key in ["core", "embedded", "component"]:
        c17_hash = copied["c17"][artifact_key]["sha256"]
        cpp_hash = copied["cpp20"][artifact_key]["sha256"]
        pairs.append({"artifact": artifact_key, "c17_sha256": c17_hash, "cpp20_sha256": cpp_hash, "distinct": c17_hash != cpp_hash})
    return {
        "artifact_digest_pairs": pairs,
        "all_component_bytes_distinct": all(item["distinct"] for item in pairs),
        "independence_note": "distinct bytes are necessary provenance evidence but are not language-credit evidence by themselves",
    }


def build_success(records: list[dict[str, Any]], context: dict[str, Any]) -> None:
    prepare_directories()
    require_tools()
    tools = collect_tool_versions(records)
    context["tools"] = tools
    write_toolchain_json(tools)
    context["toolchain_json"] = file_entry(TOOLCHAIN_JSON)

    all_paths: dict[str, dict[str, dict[str, Path]]] = {}
    for frontend in sorted(FRONTENDS):
        all_paths[frontend] = {}
        for pass_name in ["pass1", "pass2"]:
            all_paths[frontend][pass_name] = build_frontend_once(records, frontend, pass_name)
    context["build_passes"] = {
        frontend: {
            pass_name: {key: file_entry(path) for key, path in paths.items()}
            for pass_name, paths in passes.items()
        }
        for frontend, passes in all_paths.items()
    }

    reproducibility = compare_reproducibility(all_paths)
    reproducibility_path = ARTIFACTS / "reproducibility.json"
    context["reproducibility_file"] = write_json_and_entry(reproducibility_path, reproducibility)
    context["reproducibility"] = reproducibility
    if not reproducibility["all_compared_outputs_byte_equal"]:
        raise BuildFailure("double-build byte equality failed for at least one compared output")

    audits: dict[str, Any] = {}
    for frontend in sorted(all_paths):
        pass1 = all_paths[frontend]["pass1"]
        core_audit = audit_core_print(frontend, pass1["core_print"])
        component_audit = audit_component(frontend, pass1["component_print"], pass1["component_wit_json"])
        audits[frontend] = {"core": core_audit, "component": component_audit}
    audit_payload = {
        "schema_version": "w6-build-import-shape-audit-v1",
        "boundary": "build-layer corroboration only; runtime byte-level lift-graph inspection is Lane B/coordinator responsibility",
        "frontends": audits,
        "all_audits_satisfied": all(
            audits[frontend]["core"]["satisfied"] and audits[frontend]["component"]["satisfied"] for frontend in audits
        ),
    }
    audit_path = ARTIFACTS / "import-and-shape-audit.json"
    context["audit_file"] = write_json_and_entry(audit_path, audit_payload)
    context["audit"] = audit_payload
    if not audit_payload["all_audits_satisfied"]:
        raise BuildFailure("core/component import-shape audit failed")

    copied = copy_positive_artifacts(all_paths)
    context["positive_artifacts"] = copied
    independence = artifact_independence(copied)
    context["artifact_independence"] = independence
    if not independence["all_component_bytes_distinct"]:
        raise BuildFailure("C17 and C++20 positive artifact bytes are unexpectedly identical")

    xbuild = run_xbuild_controls(records)
    xbuild_path = ARTIFACTS / "xbuild" / "xbuild-evidence.json"
    context["xbuild_file"] = write_json_and_entry(xbuild_path, xbuild)
    context["xbuild"] = xbuild
    if not xbuild["all_controls_satisfied"]:
        raise BuildFailure("at least one cross-frontend compile failure control was not satisfied")

    context["completion_status"] = "lane_a_positive_build_evidence_generated__narrow_only_not_gate"
    context["unresolved"] = [
        {
            "item": "cwasm_double_compile",
            "classification": "required_missing_at_integration_until_lane_b_exists",
            "reason": "cwasm compilation requires the Lane B w6_cwasm_compile binary and same wasmtime Engine configuration; no host lane exists in this Lane-A-only workspace slice",
            "preauthorized_missing_id": None,
            "missing_scope_note": "not one of the registry W6-MISS-* bounded gaps; it must be resolved by Lane B/integration before any authoritative W6 gate",
        }
    ]


def make_manifest(records: list[dict[str, Any]], context: dict[str, Any], error: str | None) -> dict[str, Any]:
    return {
        "schema_version": "w6-build-manifest-v1",
        "lane": "A frontend/build",
        "work_item": "WI-A",
        "boundary": "spike_only_not_production; narrow Lane A build evidence only; not an authoritative W6 gate result",
        "plan_path": "docs/plans/v26-w6-multilang-body-plan-2026-12-06.md",
        "plan_sha256_validated_by_owner_instruction": "b3ecd0d4126dbfb5d5225b4a5fe0cb64d56f193c0170ffd4c335c3243909ce24",
        "registry": file_entry(ROOT / REGISTRY),
        "expected_abi": file_entry(ROOT / EXPECTED_ABI),
        "contract_wit": file_entry(ROOT / WIT),
        "toolchain_json": context.get("toolchain_json"),
        "tools": context.get("tools"),
        "source_inputs": {
            frontend: {
                "glue": file_entry(ROOT / FRONTENDS[frontend]["glue"]),
                "body": file_entry(ROOT / FRONTENDS[frontend]["body"]),
                "compile_flags": compile_flags(frontend),
                "compile_flags_sha256": sha256_bytes(canonical_json_bytes(compile_flags(frontend))),
            }
            for frontend in sorted(FRONTENDS)
        },
        "link_flags": LINK_FLAGS,
        "link_flags_sha256": sha256_bytes(canonical_json_bytes(LINK_FLAGS)),
        "arena_realloc_contract": {
            "logical_arena_size_bytes": ARENA_SIZE_BYTES,
            "link_initial_heap_bytes": ARENA_SIZE_BYTES,
            "frozen_oversized_input_len_bytes": OVERSIZED_CASE_INPUT_BYTES,
            "oversized_case_id": "C17",
            "expected_trap_variant": "unreachable",
            "canonical_realloc_entered_before_step": True,
            "step_entered_for_oversized_input": False,
            "implementation": "guest glue uses wasm-ld __heap_base plus a logical 16 MiB bump arena; cm32p2_realloc executes __builtin_trap when allocation exceeds that arena",
        },
        "build_passes": context.get("build_passes"),
        "positive_artifacts": context.get("positive_artifacts"),
        "artifact_independence": context.get("artifact_independence"),
        "reproducibility_file": context.get("reproducibility_file"),
        "import_and_shape_audit_file": context.get("audit_file"),
        "xbuild_evidence_file": context.get("xbuild_file"),
        "command_records": records,
        "env_allowlist": ENV_ALLOWLIST,
        "env": {key: CHILD_ENV[key] for key in ENV_ALLOWLIST},
        "offline": True,
        "network_used": False,
        "tool_install_or_upgrade": False,
        "allow_undefined_used": False,
        "component_new_reject_legacy_names_used": True,
        "completion_status": context.get("completion_status", "failed_before_lane_a_completion"),
        "error": error,
        "unresolved": context.get("unresolved", []),
    }


def main() -> int:
    records: list[dict[str, Any]] = []
    context: dict[str, Any] = {}
    error: str | None = None
    try:
        build_success(records, context)
    except Exception as exc:  # manifest must preserve the precise failed step when possible
        error = f"{type(exc).__name__}: {exc}"
        if "unresolved" not in context:
            context["unresolved"] = []
        if not any(item.get("item") == "cwasm_double_compile" for item in context["unresolved"] if isinstance(item, dict)):
            context["unresolved"].append(
                {
                    "item": "cwasm_double_compile",
                    "classification": "required_missing_at_integration_until_lane_b_exists",
                    "reason": "not reached or not producible in this Lane-A-only build slice",
                    "preauthorized_missing_id": None,
                    "missing_scope_note": "not one of the registry W6-MISS-* bounded gaps; it must be resolved by Lane B/integration before any authoritative W6 gate",
                }
            )

    manifest = make_manifest(records, context, error)
    write_json(MANIFEST, manifest)
    if error is not None:
        print(f"BUILD_MANIFEST_WRITTEN v26/w6/fixtures/build-manifest.json")
        print(f"BUILD_INCOMPLETE {error}")
        return 1
    print("BUILD_MANIFEST_WRITTEN v26/w6/fixtures/build-manifest.json")
    print("POSITIVE_COMPONENTS v26/w6/artifacts/positive/c17/c17.component.wasm v26/w6/artifacts/positive/cpp20/cpp20.component.wasm")
    print("LANE_A_NARROW_BUILD_EVIDENCE_COMPLETE not_authoritative_gate")
    return 0


if __name__ == "__main__":
    sys.exit(main())
