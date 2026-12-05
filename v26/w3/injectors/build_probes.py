#!/usr/bin/env python3
"""Build/check the frozen v26 W3 Lane A fault-injection probes.

This script is offline and stdlib-only. It uses the already installed local
wasm-tools and wasmtime executables; it never installs dependencies and never
opens network connections.

--write intentionally regenerates artifacts/, artifacts/digest-manifest.json,
and fault-catalog.json. --check rebuilds in a temporary directory and compares
bytes, source digests, component inventories, strict schema behavior, and the
fixed catalog without modifying them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Any

INJECTORS_DIR = Path(__file__).resolve().parent
REPO_ROOT = INJECTORS_DIR.parents[2]
PROBES_DIR = INJECTORS_DIR / "probes"
ARTIFACTS_DIR = INJECTORS_DIR / "artifacts"
DIGEST_MANIFEST_PATH = ARTIFACTS_DIR / "digest-manifest.json"
CATALOG_PATH = INJECTORS_DIR / "fault-catalog.json"
FAULT_SCHEMA_PATH = INJECTORS_DIR / "fault-spec.schema.json"

ABI_VERSION = "w3-pgagent-fiber-step-v1"
STEP_SHAPE = "step: func(input: list<u8>) -> list<u8>"
HOST_IMPORT_SHAPE = "trigger-error: func()"
EXPECTED_WASM_TOOLS = "wasm-tools 1.263.0"
EXPECTED_WASMTIME_CLI = "wasmtime 51.0.0 (32656dc48 2026-11-20)"

FAULT_KINDS = [
    "none",
    "guest_trap",
    "protected_pg_error",
    "outer_pg_error",
    "cancel_barrier",
    "fuel_exhaustion",
    "budget_cap",
    "classification_barrier",
]

EVENT_NAMES = {
    "admission_begin",
    "admission_end",
    "budget_validated",
    "artifact_validated",
    "compile_begin",
    "compile_end",
    "instantiate_begin",
    "instantiate_end",
    "fuel_armed",
    "epoch_deadline_armed",
    "guest_entered",
    "fault_armed",
    "fault_hit",
    "host_boundary_enter",
    "pg_try_enter",
    "subxact_begin",
    "sqlstate_captured",
    "pg_catch_enter",
    "subxact_rollback_begin",
    "subxact_rollback_end",
    "stable_error_copy_end",
    "trap_observed",
    "cancel_pending_observed",
    "classification",
    "instance_drop_begin",
    "store_drop_begin",
    "instance_drop_end",
    "store_drop_end",
}


@dataclass(frozen=True)
class ProbeSpec:
    key: str
    stem: str
    expected_imports: tuple[str, ...]
    cli_mode: str
    behavior: str
    input_contract: dict[str, Any]
    output_contract: dict[str, Any]

    @property
    def wat_path(self) -> Path:
        return PROBES_DIR / f"{self.stem}.wat"

    @property
    def wit_path(self) -> Path:
        return PROBES_DIR / f"{self.stem}.wit"

    @property
    def component_name(self) -> str:
        return f"{self.stem}.component.wasm"


ECHO_INPUT_CONTRACT = {
    "shape": "arbitrary list<u8>",
    "hex_examples": ["", "41424300ff"],
}
ECHO_OUTPUT_CONTRACT = {
    "shape": "exact echo of input bytes",
    "length_rule": "len(output) == len(input)",
}
ARBITRARY_INPUT_CONTRACT = {
    "shape": "arbitrary list<u8>; bytes are only used to exercise canonical input lifting",
}
NO_OUTPUT_CONTRACT = {
    "shape": "no normal output; the invocation traps or otherwise does not return normally",
}

PROBE_SPECS = (
    ProbeSpec(
        key="echo-control",
        stem="w3-echo-control",
        expected_imports=(),
        cli_mode="echo",
        behavior="zero-import success control; output bytes are exactly the input bytes",
        input_contract=ECHO_INPUT_CONTRACT,
        output_contract=ECHO_OUTPUT_CONTRACT,
    ),
    ProbeSpec(
        key="guest-trap",
        stem="w3-guest-trap",
        expected_imports=(),
        cli_mode="trap",
        behavior="zero-import probe traps unconditionally after canonical-ABI input lifting",
        input_contract=ARBITRARY_INPUT_CONTRACT,
        output_contract=NO_OUTPUT_CONTRACT,
    ),
    ProbeSpec(
        key="spin",
        stem="w3-spin",
        expected_imports=(),
        cli_mode="spin-malformed-input",
        behavior=(
            "zero-import non-returning spin probe; input must be empty and the guest loop has no normal return edge"
        ),
        input_contract={
            "shape": "exactly empty list<u8>",
            "hex": "",
            "malformed_input_behavior": "guest trap before entering the spin loop",
        },
        output_contract=NO_OUTPUT_CONTRACT,
    ),
    ProbeSpec(
        key="memory-growth",
        stem="w3-memory-growth",
        expected_imports=(),
        cli_mode="memory-growth",
        behavior=(
            "zero-import probe performs one memory.grow(delta_pages) request; growth failure traps instead of "
            "becoming a business return"
        ),
        input_contract={
            "shape": "exactly 4 bytes: little-endian u32 delta_pages",
            "range": "0 <= delta_pages <= 16",
            "example_one_page_hex": "01000000",
        },
        output_contract={
            "shape": "exactly 8 bytes: u32le old memory pages followed by u32le new memory pages",
            "success_example_input_hex": "01000000",
            "success_example_output_hex": "0100000002000000",
        },
    ),
    ProbeSpec(
        key="table-growth",
        stem="w3-table-growth",
        expected_imports=(),
        cli_mode="table-growth",
        behavior=(
            "zero-import probe performs one table.grow(delta_elements) request on a private funcref table; "
            "growth failure traps instead of becoming a business return"
        ),
        input_contract={
            "shape": "exactly 4 bytes: little-endian u32 delta_elements",
            "range": "0 <= delta_elements <= 1024",
            "example_two_elements_hex": "02000000",
        },
        output_contract={
            "shape": "exactly 8 bytes: u32le old table elements followed by u32le new table elements",
            "success_example_input_hex": "02000000",
            "success_example_output_hex": "0100000003000000",
        },
    ),
    ProbeSpec(
        key="host-boundary",
        stem="w3-host-boundary",
        expected_imports=("trigger-error",),
        cli_mode="missing-import",
        behavior=(
            "test-only host-boundary probe calls trigger-error first; if the import returns normally, output "
            "bytes are exactly the input bytes"
        ),
        input_contract=ECHO_INPUT_CONTRACT,
        output_contract={
            "shape": "exact echo of input bytes if trigger-error returns normally; no output if it raises/traps",
        },
    ),
)

SPEC_BY_KEY = {spec.key: spec for spec in PROBE_SPECS}


def spec_artifact_names(spec: ProbeSpec) -> tuple[str, ...]:
    return (
        f"{spec.stem}-core.wasm",
        f"{spec.stem}-embedded.wasm",
        spec.component_name,
        f"{spec.stem}-print.txt",
        f"{spec.stem}-wit.json",
    )


ALL_ARTIFACT_NAMES = tuple(name for spec in PROBE_SPECS for name in spec_artifact_names(spec))
ALLOWED_ARTIFACT_FILENAMES = set(ALL_ARTIFACT_NAMES) | {"digest-manifest.json"}


class BuildFailure(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def compact(data: bytes, limit: int = 500) -> str:
    text = " ".join(data.decode("utf-8", errors="replace").strip().split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def offline_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        CARGO_NET_OFFLINE="true",
        RUSTUP_AUTO_INSTALL="0",
    )
    return env


def run_command(argv: list[str], log: list[dict[str, Any]], *, timeout: float = 30) -> subprocess.CompletedProcess[bytes]:
    started = time.monotonic()
    try:
        done = subprocess.run(
            argv,
            cwd=REPO_ROOT,
            env=offline_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        exit_code = done.returncode
        stdout = done.stdout
        stderr = done.stderr
        error = None
    except FileNotFoundError as exc:
        exit_code = 127
        stdout = b""
        stderr = str(exc).encode()
        error = "missing-executable"
    except subprocess.TimeoutExpired as exc:
        exit_code = 124
        stdout = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or b"")
        stderr = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or b"")
        error = "timeout"
    record = {
        "argv": list(argv),
        "cwd": str(REPO_ROOT),
        "exit_code": exit_code,
        "duration_ms": round((time.monotonic() - started) * 1000, 3),
        "stdout_sha256": sha256_bytes(stdout),
        "stderr_sha256": sha256_bytes(stderr),
        "stdout_preview": compact(stdout),
        "stderr_preview": compact(stderr),
    }
    if error:
        record["error"] = error
    log.append(record)
    return subprocess.CompletedProcess(argv, exit_code, stdout, stderr)


def require_success(result: subprocess.CompletedProcess[bytes], label: str) -> None:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise BuildFailure(f"{label} failed with exit {result.returncode}: {detail[:700]!r}")


def artifact_entry(path: Path) -> dict[str, Any]:
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(encoded)


def repo_rel(path: Path) -> str:
    return str(path.relative_to(REPO_ROOT))


def command_entry(argv: list[str], stdout_to: str | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {"argv": list(argv)}
    if stdout_to is not None:
        entry["stdout_to"] = stdout_to
    return entry


def build_commands(spec: ProbeSpec, artifact_dir: str) -> list[dict[str, Any]]:
    wat = repo_rel(spec.wat_path)
    wit = repo_rel(spec.wit_path)
    core = f"{artifact_dir}/{spec.stem}-core.wasm"
    embedded = f"{artifact_dir}/{spec.stem}-embedded.wasm"
    component = f"{artifact_dir}/{spec.component_name}"
    print_path = f"{artifact_dir}/{spec.stem}-print.txt"
    wit_json = f"{artifact_dir}/{spec.stem}-wit.json"
    return [
        command_entry(["wasm-tools", "parse", wat, "-o", core]),
        command_entry(["wasm-tools", "validate", core]),
        command_entry(["wasm-tools", "component", "embed", wit, core, "-o", embedded]),
        command_entry(["wasm-tools", "validate", embedded]),
        command_entry(["wasm-tools", "component", "new", "--reject-legacy-names", embedded, "-o", component]),
        command_entry(["wasm-tools", "validate", component]),
        command_entry(["wasm-tools", "component", "targets", wit, component]),
        command_entry(["wasm-tools", "print", component], stdout_to=print_path),
        command_entry(["wasm-tools", "component", "wit", "--json", component], stdout_to=wit_json),
    ]


def fixed_build_commands(spec: ProbeSpec) -> list[dict[str, Any]]:
    return build_commands(spec, "v26/w3/injectors/artifacts")


def load_wit_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"invalid component WIT inventory JSON {path}: {exc}") from exc


def surface_inventory(wit_doc: dict[str, Any], stem: str) -> dict[str, Any]:
    worlds = wit_doc.get("worlds")
    if not isinstance(worlds, list) or len(worlds) != 1:
        raise BuildFailure(f"{stem} component world count is not exactly one: {worlds!r}")
    world = worlds[0]
    return {
        "imports": world.get("imports"),
        "exports": world.get("exports"),
        "types": wit_doc.get("types"),
    }


def validate_step_shape(wit_doc: dict[str, Any], spec: ProbeSpec) -> dict[str, Any]:
    surface = surface_inventory(wit_doc, spec.stem)
    imports = surface["imports"]
    exports = surface["exports"]
    if not isinstance(imports, dict) or sorted(imports) != sorted(spec.expected_imports):
        raise BuildFailure(
            f"{spec.stem} imports mismatch: expected {list(spec.expected_imports)!r}, actual {imports!r}"
        )
    if "trigger-error" in spec.expected_imports:
        trigger = imports.get("trigger-error", {}).get("function", {})
        if trigger.get("params") != [] or "result" in trigger:
            raise BuildFailure(f"{spec.stem} trigger-error import shape mismatch: {trigger!r}")
    if not isinstance(exports, dict) or sorted(exports) != ["step"]:
        raise BuildFailure(
            f"{spec.stem} exports mismatch: expected exactly ['step'], actual "
            f"{sorted(exports) if isinstance(exports, dict) else exports!r}"
        )
    step = exports.get("step", {}).get("function", {})
    params = step.get("params")
    if not isinstance(params, list) or len(params) != 1 or params[0].get("name") != "input":
        raise BuildFailure(f"{spec.stem} step parameter shape mismatch: {params!r}")
    input_type = params[0].get("type")
    if step.get("result") != input_type:
        raise BuildFailure(f"{spec.stem} step input/result type index mismatch: {step!r}")
    types = wit_doc.get("types", [])
    if not isinstance(input_type, int) or input_type >= len(types) or types[input_type].get("kind") != {"list": "u8"}:
        raise BuildFailure(f"{spec.stem} step type is not list<u8> -> list<u8>: input_type={input_type!r}")
    return {
        "imports": sorted(imports),
        "exports": sorted(exports),
        "step": STEP_SHAPE,
        "inventory_sha256": canonical_digest(surface),
    }


def parse_wasmtime_byte_list(result: subprocess.CompletedProcess[bytes], label: str) -> list[int]:
    try:
        value = json.loads(result.stdout.decode("utf-8").strip())
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"{label} did not emit a JSON byte list: {result.stdout[:300]!r}") from exc
    if not isinstance(value, list) or any(not isinstance(x, int) or x < 0 or x > 255 for x in value):
        raise BuildFailure(f"{label} emitted a non-u8 JSON value: {value!r}")
    return value


def invoke_step(
    component: Path,
    input_bytes: list[int],
    log: list[dict[str, Any]],
    *,
    timeout: float = 30,
) -> subprocess.CompletedProcess[bytes]:
    invocation = "step([" + ",".join(str(byte) for byte in input_bytes) + "])"
    return run_command(["wasmtime", "run", "--invoke", invocation, str(component)], log, timeout=timeout)


def validate_cli_contract(spec: ProbeSpec, component: Path, log: list[dict[str, Any]]) -> dict[str, Any]:
    if spec.cli_mode == "echo":
        cases: dict[str, dict[str, Any]] = {}
        for case_name, input_bytes in (
            ("empty", []),
            ("binary-mixed", [65, 66, 67, 0, 255]),
        ):
            invoked = invoke_step(component, input_bytes, log)
            require_success(invoked, f"{spec.key} echo smoke {case_name}")
            output = parse_wasmtime_byte_list(invoked, f"{spec.key} echo smoke {case_name}")
            if output != input_bytes:
                raise BuildFailure(f"{spec.key} echo mismatch for {case_name}: input={input_bytes!r}, output={output!r}")
            cases[case_name] = {"input": input_bytes, "output": output}
        return {"mode": spec.cli_mode, "cases": cases}

    if spec.cli_mode == "memory-growth":
        input_bytes = [1, 0, 0, 0]
        expected = [1, 0, 0, 0, 2, 0, 0, 0]
        invoked = invoke_step(component, input_bytes, log)
        require_success(invoked, f"{spec.key} memory-growth smoke")
        output = parse_wasmtime_byte_list(invoked, f"{spec.key} memory-growth smoke")
        if output != expected:
            raise BuildFailure(f"{spec.key} memory-growth output mismatch: expected {expected}, actual {output}")
        return {"mode": spec.cli_mode, "input": input_bytes, "output": output}

    if spec.cli_mode == "table-growth":
        input_bytes = [2, 0, 0, 0]
        expected = [1, 0, 0, 0, 3, 0, 0, 0]
        invoked = invoke_step(component, input_bytes, log)
        require_success(invoked, f"{spec.key} table-growth smoke")
        output = parse_wasmtime_byte_list(invoked, f"{spec.key} table-growth smoke")
        if output != expected:
            raise BuildFailure(f"{spec.key} table-growth output mismatch: expected {expected}, actual {output}")
        return {"mode": spec.cli_mode, "input": input_bytes, "output": output}

    if spec.cli_mode == "spin-malformed-input":
        malformed_input = [1]
        malformed = invoke_step(component, malformed_input, log)
        if malformed.returncode == 0:
            raise BuildFailure(f"{spec.key} malformed-input invocation unexpectedly succeeded: {malformed.stdout[:300]!r}")
        combined = (malformed.stdout + b"\n" + malformed.stderr).decode("utf-8", errors="replace").lower()
        missing = [fragment for fragment in ("unreachable", "trap") if fragment not in combined]
        if missing:
            raise BuildFailure(
                f"{spec.key} malformed-input negative evidence missing fragments {missing!r}: "
                f"{malformed.stderr.decode('utf-8', errors='replace')[:500]!r}"
            )

        nonreturning = invoke_step(component, [], log, timeout=1.0)
        if nonreturning.returncode != 124 or log[-1].get("error") != "timeout":
            raise BuildFailure(
                f"{spec.key} empty-input invocation did not stay running until the smoke timeout: "
                f"exit={nonreturning.returncode}, stdout={nonreturning.stdout[:200]!r}, "
                f"stderr={nonreturning.stderr[:300]!r}"
            )
        return {
            "mode": spec.cli_mode,
            "malformed_input": {
                "input": malformed_input,
                "expectedly_failed": True,
                "exit_code": malformed.returncode,
                "matched_fragments": ["unreachable", "trap"],
            },
            "empty_input_nonreturning_smoke": {
                "input": [],
                "timeout_ms": 1000,
                "observed": "timeout",
            },
        }

    if spec.cli_mode == "trap":
        input_bytes = [65, 66, 67, 0, 255]
        expected_fragments = ("unreachable", "trap")
    elif spec.cli_mode == "missing-import":
        input_bytes = []
        expected_fragments = ("trigger-error", "implementation")
    else:
        raise BuildFailure(f"unknown CLI validation mode for {spec.key}: {spec.cli_mode}")

    invoked = invoke_step(component, input_bytes, log)
    if invoked.returncode == 0:
        raise BuildFailure(f"{spec.key} negative CLI invocation unexpectedly succeeded: {invoked.stdout[:300]!r}")
    combined = (invoked.stdout + b"\n" + invoked.stderr).decode("utf-8", errors="replace").lower()
    missing = [fragment for fragment in expected_fragments if fragment not in combined]
    if missing:
        raise BuildFailure(
            f"{spec.key} negative CLI evidence missing fragments {missing!r}: "
            f"{invoked.stderr.decode('utf-8', errors='replace')[:500]!r}"
        )
    return {
        "mode": spec.cli_mode,
        "input": input_bytes,
        "expectedly_failed": True,
        "exit_code": invoked.returncode,
        "matched_fragments": list(expected_fragments),
    }


def validate_printed_shape(spec: ProbeSpec, print_path: Path) -> None:
    text = print_path.read_text(encoding="utf-8")
    required: dict[str, tuple[str, ...]] = {
        "spin": ("loop", "i64.rotr"),
        "memory-growth": ("memory.grow",),
        "table-growth": ("table.grow", "table.size"),
        "host-boundary": ("trigger-error",),
    }
    missing = [fragment for fragment in required.get(spec.key, ()) if fragment not in text]
    if missing:
        raise BuildFailure(f"{spec.key} printed component lacks expected fragments {missing!r}")


def write_command_output(path: Path, result: subprocess.CompletedProcess[bytes], label: str) -> None:
    require_success(result, label)
    path.write_bytes(result.stdout)


def build_spec(spec: ProbeSpec, outdir: Path, log: list[dict[str, Any]]) -> dict[str, Any]:
    commands = build_commands(spec, str(outdir))
    for index, entry in enumerate(commands):
        argv = entry["argv"]
        label = f"{spec.key}: command[{index}] {' '.join(argv[:3])}"
        result = run_command(argv, log)
        if "stdout_to" in entry:
            write_command_output(Path(entry["stdout_to"]), result, label)
        else:
            require_success(result, label)

    print_path = outdir / f"{spec.stem}-print.txt"
    wit_json_path = outdir / f"{spec.stem}-wit.json"
    validate_printed_shape(spec, print_path)
    inventory = validate_step_shape(load_wit_json(wit_json_path), spec)
    cli = validate_cli_contract(spec, outdir / spec.component_name, log)
    return {
        "stem": spec.stem,
        "artifact": spec.component_name,
        "behavior": spec.behavior,
        "inventory": inventory,
        "cli_validation": cli,
    }


def artifact_entries(directory: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for name in ALL_ARTIFACT_NAMES:
        path = directory / name
        if not path.is_file():
            raise BuildFailure(f"missing generated artifact: {path}")
        entries[name] = artifact_entry(path)
    return entries


def unexpected_artifact_files(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    return sorted(path.name for path in directory.iterdir() if path.is_file() and path.name not in ALLOWED_ARTIFACT_FILENAMES)


def source_entries() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for spec in PROBE_SPECS:
        for path in (spec.wat_path, spec.wit_path):
            if not path.is_file():
                raise BuildFailure(f"missing probe source: {path}")
            result[repo_rel(path)] = artifact_entry(path)
    return result


def build_all(outdir: Path) -> dict[str, Any]:
    outdir.mkdir(parents=True, exist_ok=True)
    log: list[dict[str, Any]] = []
    wt_version = run_command(["wasm-tools", "--version"], log)
    require_success(wt_version, "wasm-tools --version")
    wasmtime_version = run_command(["wasmtime", "--version"], log)
    require_success(wasmtime_version, "wasmtime --version")
    wt_text = wt_version.stdout.decode().strip()
    wasmtime_text = wasmtime_version.stdout.decode().strip()
    if wt_text != EXPECTED_WASM_TOOLS:
        raise BuildFailure(f"wasm-tools version drift: expected {EXPECTED_WASM_TOOLS!r}, actual {wt_text!r}")
    if wasmtime_text != EXPECTED_WASMTIME_CLI:
        raise BuildFailure(f"wasmtime CLI drift: expected {EXPECTED_WASMTIME_CLI!r}, actual {wasmtime_text!r}")

    components = {spec.key: build_spec(spec, outdir, log) for spec in PROBE_SPECS}
    return {
        "tool_versions": {
            "wasm_tools": wt_text,
            "wasmtime_cli": wasmtime_text,
        },
        "executor_runtime_compatibility": {
            "required_by_frozen_interface": "wasmtime 44",
            "lane_a_status": "unverified",
            "reason": "Lane A artifact smoke uses the available local wasmtime CLI 51.0.0; wasmtime-44 executor compatibility is Lane B runtime evidence, not a Lane A claim",
        },
        "components": components,
        "artifacts": artifact_entries(outdir),
    }


def manifest_document(facts: dict[str, Any]) -> dict[str, Any]:
    sources = source_entries()
    components: dict[str, Any] = {}
    for spec in PROBE_SPECS:
        component_facts = facts["components"][spec.key]
        component_file = spec.component_name
        component_digest = facts["artifacts"][component_file]["sha256"]
        components[spec.key] = {
            "stem": spec.stem,
            "artifact": component_file,
            "artifact_digest": component_digest,
            "component_sha256": component_digest,
            "abi_version": ABI_VERSION,
            "spike_only": True,
            "imports": list(spec.expected_imports),
            "exports": ["step"],
            "export_shape": STEP_SHAPE,
            "behavior": spec.behavior,
            "input_contract": spec.input_contract,
            "output_contract": spec.output_contract,
            "inventory": component_facts["inventory"],
            "cli_validation": component_facts["cli_validation"],
            "source_files": [repo_rel(spec.wat_path), repo_rel(spec.wit_path)],
        }
    return {
        "schema_version": "w3-injector-digest-manifest-v1",
        "created_by": "v26/w3/injectors/build_probes.py --write",
        "authorization_boundary": "spike_only_not_production",
        "abi_version": ABI_VERSION,
        "export_shape": STEP_SHAPE,
        "artifact_digest_formula": {
            "algorithm": "sha256",
            "input": "exact bytes of the generated *.component.wasm file",
            "artifact_digest_equals_component_sha256": True,
        },
        "tool_versions": facts["tool_versions"],
        "executor_runtime_compatibility": facts["executor_runtime_compatibility"],
        "sources": sources,
        "artifacts": facts["artifacts"],
        "components": components,
        "build_commands": {spec.key: fixed_build_commands(spec) for spec in PROBE_SPECS},
        "reproducibility_check": "uv run --frozen python v26/w3/injectors/build_probes.py --check",
    }


def load_fault_schema() -> dict[str, Any]:
    try:
        return json.loads(FAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"fault-spec schema is invalid JSON: {exc}") from exc


def schema_type_errors(expected: str, value: Any) -> bool:
    if expected == "object":
        return not isinstance(value, dict)
    if expected == "array":
        return not isinstance(value, list)
    if expected == "string":
        return not isinstance(value, str)
    if expected == "boolean":
        return not isinstance(value, bool)
    if expected == "integer":
        return not isinstance(value, int) or isinstance(value, bool)
    if expected == "number":
        return not isinstance(value, (int, float)) or isinstance(value, bool)
    if expected == "null":
        return value is not None
    return False


def resolve_local_ref(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        raise BuildFailure(f"unsupported non-local JSON Schema ref: {ref!r}")
    current: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or part not in current:
            raise BuildFailure(f"unresolvable JSON Schema ref: {ref!r}")
        current = current[part]
    if not isinstance(current, dict):
        raise BuildFailure(f"JSON Schema ref does not resolve to an object schema: {ref!r}")
    return current


def json_schema_value_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if type(left) is not type(right):
        numeric = isinstance(left, (int, float)) and isinstance(right, (int, float))
        if not numeric:
            return False
    return left == right


def jsonschema_subset_errors(schema: dict[str, Any], value: Any, root: dict[str, Any], path: str = "$") -> list[str]:
    if "$ref" in schema:
        return jsonschema_subset_errors(resolve_local_ref(schema, root), value, root, path)

    errors: list[str] = []
    expected_type = schema.get("type")
    if isinstance(expected_type, str) and schema_type_errors(expected_type, value):
        return [f"{path}: expected type {expected_type}"]

    if "const" in schema and not json_schema_value_equal(value, schema["const"]):
        errors.append(f"{path}: expected const {schema['const']!r}, actual {value!r}")
    if "enum" in schema and not any(json_schema_value_equal(value, candidate) for candidate in schema["enum"]):
        errors.append(f"{path}: expected one of {schema['enum']!r}, actual {value!r}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: {value!r} below minimum {schema['minimum']!r}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: {value!r} above maximum {schema['maximum']!r}")

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for required_key in schema.get("required", []):
                if required_key not in value:
                    errors.append(f"{path}: missing required key {required_key!r}")
            for key, item in value.items():
                if key in properties and isinstance(properties[key], dict):
                    errors.extend(jsonschema_subset_errors(properties[key], item, root, f"{path}.{key}"))
                elif schema.get("additionalProperties") is False:
                    errors.append(f"{path}: unknown additional key {key!r}")

    for subschema in schema.get("allOf", []):
        if isinstance(subschema, dict):
            errors.extend(jsonschema_subset_errors(subschema, value, root, path))

    if "oneOf" in schema:
        matches = 0
        for subschema in schema["oneOf"]:
            if isinstance(subschema, dict) and not jsonschema_subset_errors(subschema, value, root, path):
                matches += 1
        if matches != 1:
            errors.append(f"{path}: expected exactly one oneOf branch to match, got {matches}")

    if "if" in schema and isinstance(schema["if"], dict):
        if not jsonschema_subset_errors(schema["if"], value, root, path):
            then = schema.get("then")
            if isinstance(then, dict):
                errors.extend(jsonschema_subset_errors(then, value, root, path))

    return errors


def validate_fault_spec_schema() -> None:
    schema = load_fault_schema()
    if schema.get("type") != "object" or schema.get("additionalProperties") is not False:
        raise BuildFailure("fault-spec schema root must be a closed object")
    kinds = schema.get("properties", {}).get("kind", {}).get("enum")
    if kinds != FAULT_KINDS:
        raise BuildFailure(f"fault kind enum mismatch: expected {FAULT_KINDS!r}, actual {kinds!r}")
    expected_refs = {
        "none": "#/$defs/empty_params",
        "guest_trap": "#/$defs/empty_params",
        "protected_pg_error": "#/$defs/protected_pg_error_params",
        "outer_pg_error": "#/$defs/outer_pg_error_params",
        "cancel_barrier": "#/$defs/cancel_barrier_params",
        "fuel_exhaustion": "#/$defs/empty_params",
        "budget_cap": "#/$defs/budget_cap_params",
        "classification_barrier": "#/$defs/classification_barrier_params",
    }
    actual_refs: dict[str, str] = {}
    for branch in schema.get("allOf", []):
        kind = branch.get("if", {}).get("properties", {}).get("kind", {}).get("const")
        ref = branch.get("then", {}).get("properties", {}).get("params", {}).get("$ref")
        if isinstance(kind, str):
            actual_refs[kind] = ref
    if actual_refs != expected_refs:
        raise BuildFailure(f"fault kind params $ref wiring mismatch: expected {expected_refs!r}, actual {actual_refs!r}")

    valid_examples = [
        {"kind": "none", "spike_only": True, "params": {}},
        {"kind": "guest_trap", "spike_only": True, "params": {}},
        {"kind": "protected_pg_error", "spike_only": True, "params": {"host_action": "division_by_zero"}},
        {"kind": "outer_pg_error", "spike_only": True, "params": {"outer_action": "raise_after_cleanup"}},
        {"kind": "cancel_barrier", "spike_only": True, "params": {"cancel_channel": "explicit_pg_cancel"}},
        {"kind": "cancel_barrier", "spike_only": True, "params": {"cancel_channel": "statement_timeout"}},
        {"kind": "fuel_exhaustion", "spike_only": True, "params": {}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "guest_memory_limit"}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "host_sql_row_limit", "host_rows": 17}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "host_sql_time_limit", "host_delay_ms": 20}},
        {
            "kind": "budget_cap",
            "spike_only": True,
            "params": {"cap_field": "wall_clock_deadline", "deadline_construct": "finite_coarse_epoch"},
        },
        {
            "kind": "classification_barrier",
            "spike_only": True,
            "params": {"barrier": "after_trap_before_classification", "trap_source": "fuel", "hold_ms": 25},
        },
    ]
    for example in valid_examples:
        errors = jsonschema_subset_errors(schema, example, schema)
        if errors:
            raise BuildFailure(f"valid fault_spec example rejected: {example!r}: {errors!r}")

    invalid_examples = [
        {"kind": "none", "spike_only": True, "params": {}, "unknown": True},
        {"kind": "none", "spike_only": False, "params": {}},
        {"kind": "none", "spike_only": 1, "params": {}},
        {"kind": "not_a_fault", "spike_only": True, "params": {}},
        {"kind": "none", "spike_only": True, "params": {"unexpected": 1}},
        {"kind": "guest_trap", "spike_only": True, "params": {"unexpected": 1}},
        {"kind": "protected_pg_error", "spike_only": True, "params": {}},
        {"kind": "protected_pg_error", "spike_only": True, "params": {"host_action": "division_by_zero", "extra": 1}},
        {"kind": "outer_pg_error", "spike_only": True, "params": {}},
        {"kind": "cancel_barrier", "spike_only": True, "params": {"cancel_channel": "unknown"}},
        {"kind": "fuel_exhaustion", "spike_only": True, "params": {"fuel_limit": 1}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "host_sql_row_limit"}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "host_sql_row_limit", "host_rows": 17, "extra": 1}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "wall_clock_deadline"}},
        {"kind": "budget_cap", "spike_only": True, "params": {"cap_field": "not_a_budget_field"}},
        {
            "kind": "classification_barrier",
            "spike_only": True,
            "params": {"barrier": "after_trap_before_classification", "trap_source": "fuel", "hold_ms": 2001},
        },
    ]
    for example in invalid_examples:
        errors = jsonschema_subset_errors(schema, example, schema)
        if not errors:
            raise BuildFailure(f"invalid fault_spec example unexpectedly accepted: {example!r}")


def schema_file_entry() -> dict[str, Any]:
    return {
        "path": repo_rel(FAULT_SCHEMA_PATH),
        "sha256": sha256_file(FAULT_SCHEMA_PATH),
        "bytes": FAULT_SCHEMA_PATH.stat().st_size,
    }


def fault_binding(manifest: dict[str, Any], artifact_id: str, purpose: str) -> dict[str, Any]:
    artifact = manifest["components"][artifact_id]
    spec = SPEC_BY_KEY[artifact_id]
    return {
        "purpose": purpose,
        "artifact_id": artifact_id,
        "artifact_path": f"v26/w3/injectors/artifacts/{spec.component_name}",
        "artifact_digest": artifact["artifact_digest"],
        "component_sha256": artifact["component_sha256"],
        "source_digests": {
            repo_rel(spec.wat_path): manifest["sources"][repo_rel(spec.wat_path)],
            repo_rel(spec.wit_path): manifest["sources"][repo_rel(spec.wit_path)],
        },
    }


def fault_tool_binding(manifest: dict[str, Any], artifact_ids: list[str]) -> dict[str, Any]:
    return {
        "tool_versions": manifest["tool_versions"],
        "build_commands": {artifact_id: manifest["build_commands"][artifact_id] for artifact_id in artifact_ids},
    }


def budget_construct(
    manifest: dict[str, Any],
    artifact_id: str,
    cap_field: str,
    construction: str,
    expected_first_failing_stage: str | None,
    guest_entered_expected: bool | None,
    note: str,
    *,
    deadline_construct: str | None = None,
    expected_hit_events: list[str] | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "cap_field": cap_field,
        "artifact_id": artifact_id,
        "artifact_digest": manifest["components"][artifact_id]["artifact_digest"],
        "construction": construction,
        "expected_first_failing_stage": expected_first_failing_stage,
        "guest_entered_expected": guest_entered_expected,
        "expected_hit_events": expected_hit_events or [],
        "note": note,
    }
    if deadline_construct is not None:
        result["deadline_construct"] = deadline_construct
    return result


def catalog_document(manifest: dict[str, Any]) -> dict[str, Any]:
    schema = load_fault_schema()
    defs = schema.get("$defs", {})
    empty = defs.get("empty_params")
    protected = defs.get("protected_pg_error_params")
    outer = defs.get("outer_pg_error_params")
    cancel = defs.get("cancel_barrier_params")
    budget = defs.get("budget_cap_params")
    classification = defs.get("classification_barrier_params")
    if not all(isinstance(x, dict) for x in (empty, protected, outer, cancel, budget, classification)):
        raise BuildFailure("fault-spec schema is missing one or more required $defs")

    artifacts: dict[str, Any] = {}
    for spec in PROBE_SPECS:
        component = manifest["components"][spec.key]
        artifacts[spec.key] = {
            "path": f"v26/w3/injectors/artifacts/{spec.component_name}",
            "artifact_digest": component["artifact_digest"],
            "component_sha256": component["component_sha256"],
            "bytes": manifest["artifacts"][spec.component_name]["bytes"],
            "abi_version": ABI_VERSION,
            "spike_only": True,
            "imports": list(spec.expected_imports),
            "exports": ["step"],
            "export_shape": STEP_SHAPE,
            "behavior": spec.behavior,
            "input_contract": spec.input_contract,
            "output_contract": spec.output_contract,
            "source_digests": {
                repo_rel(spec.wat_path): manifest["sources"][repo_rel(spec.wat_path)],
                repo_rel(spec.wit_path): manifest["sources"][repo_rel(spec.wit_path)],
            },
            "build_commands": manifest["build_commands"][spec.key],
            "tool_versions": manifest["tool_versions"],
        }

    def entry(
        strict_schema: dict[str, Any],
        bindings: list[dict[str, Any]],
        expected_hit_events: list[str],
        hit_confirmation: str,
        extra: dict[str, Any] | None = None,
        required_event_order: list[str] | None = None,
    ) -> dict[str, Any]:
        artifact_ids = sorted({binding["artifact_id"] for binding in bindings})
        result: dict[str, Any] = {
            "spike_only": True,
            "strict_params_schema": strict_schema,
            "artifact_bindings": bindings,
            "expected_hit_events": expected_hit_events,
            "required_event_order": required_event_order or [],
            "hit_confirmation": hit_confirmation,
        }
        result.update(fault_tool_binding(manifest, artifact_ids))
        if extra:
            result.update(extra)
        return result

    fault_kinds = {
        "none": entry(
            empty,
            [fault_binding(manifest, "echo-control", "zero-import success/echo control")],
            [],
            "success control has no fault hit; absence of fault_hit is expected and normal output must equal input",
        ),
        "guest_trap": entry(
            empty,
            [fault_binding(manifest, "guest-trap", "unconditional zero-import guest trap")],
            ["guest_entered", "fault_armed", "fault_hit", "trap_observed"],
            "hit events are an unordered required subset; required_event_order carries the frozen causal order; no output bytes",
            required_event_order=["guest_entered", "fault_armed", "fault_hit", "trap_observed"],
        ),
        "protected_pg_error": entry(
            protected,
            [fault_binding(manifest, "host-boundary", "guest-triggered test-only protected host boundary")],
            [
                "guest_entered",
                "host_boundary_enter",
                "pg_try_enter",
                "subxact_begin",
                "sqlstate_captured",
                "pg_catch_enter",
                "subxact_rollback_begin",
                "subxact_rollback_end",
                "stable_error_copy_end",
            ],
            "the imported trigger-error call is the hit point; Lane B must preserve the source SQLSTATE and roll back the internal subtransaction",
            required_event_order=[
                "guest_entered",
                "host_boundary_enter",
                "pg_try_enter",
                "subxact_begin",
                "sqlstate_captured",
                "pg_catch_enter",
                "subxact_rollback_begin",
                "subxact_rollback_end",
                "stable_error_copy_end",
            ],
        ),
        "outer_pg_error": entry(
            outer,
            [fault_binding(manifest, "echo-control", "ordinary zero-import execution before test-only outer error injection")],
            ["fault_hit"],
            "the fault is executor-owned and occurs only after outer-boundary cleanup; expected outer SQLSTATE is raw, never a typed error",
        ),
        "cancel_barrier": entry(
            cancel,
            [fault_binding(manifest, "spin", "long-running zero-import spin target for explicit cancel or statement timeout")],
            ["guest_entered", "cancel_pending_observed", "classification"],
            "hit requires backend-visible cancel/timeout observation after guest entry; a successful pg_cancel_backend send alone is not a hit",
            required_event_order=["guest_entered", "cancel_pending_observed", "classification"],
        ),
        "fuel_exhaustion": entry(
            empty,
            [fault_binding(manifest, "spin", "long-running zero-import spin target for deterministic fuel exhaustion")],
            ["fuel_armed", "guest_entered", "trap_observed", "classification"],
            "fuel_armed must record the exact finite limit; metering metadata or trap detail must support fuel exhaustion classification",
            required_event_order=["fuel_armed", "guest_entered", "trap_observed", "classification"],
        ),
        "budget_cap": entry(
            budget,
            [
                fault_binding(manifest, "echo-control", "fixed small component for input/output/serialization/compile/instantiation cap constructs"),
                fault_binding(manifest, "spin", "continuous execution target for finite wall-clock deadline constructs"),
                fault_binding(manifest, "memory-growth", "guest linear-memory growth cap construct"),
                fault_binding(manifest, "table-growth", "guest table growth cap construct"),
                fault_binding(manifest, "host-boundary", "test-only host SQL time/rows/bytes cap constructs"),
            ],
            ["fault_hit", "classification"],
            "hit confirmation is construct-specific; evidence must record declared cap, actual measurement/unit, first failing stage, and fail-closed result",
            extra={
                "constructs": [
                    budget_construct(
                        manifest,
                        "spin",
                        "wall_clock_deadline",
                        "constructible",
                        "guest_execution",
                        True,
                        "finite deadline uses the non-returning spin probe; interruption remains coarse, nondeterministic, and best-effort",
                        deadline_construct="finite_coarse_epoch",
                        expected_hit_events=["fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "spin",
                        "wall_clock_deadline",
                        "admission_rejection",
                        "admission",
                        False,
                        "invalid or nonfinite deadline is rejected before guest entry; no hard-wall-clock request encoding exists",
                        deadline_construct="invalid_nonfinite",
                        expected_hit_events=["fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "memory-growth",
                        "guest_memory_limit",
                        "constructible",
                        "guest_execution",
                        True,
                        "probe input requests 64KiB pages; ResourceLimiter rejection must be classified as budget exhaustion by Lane B",
                        expected_hit_events=["fault_hit", "trap_observed", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "table-growth",
                        "table_limit",
                        "constructible",
                        "guest_execution",
                        True,
                        "probe input requests funcref table elements; ResourceLimiter rejection must be classified as budget exhaustion by Lane B",
                        expected_hit_events=["fault_hit", "trap_observed", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "host-boundary",
                        "host_sql_time_limit",
                        "constructible",
                        "host_sql",
                        True,
                        "host_delay_ms in strict params controls the test-only boundary delay; production host SQL semantics remain missing",
                        expected_hit_events=["host_boundary_enter", "fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "host-boundary",
                        "host_sql_row_limit",
                        "constructible",
                        "host_sql",
                        True,
                        "host_rows in strict params controls generate_series row count in the test-only boundary",
                        expected_hit_events=["host_boundary_enter", "fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "host-boundary",
                        "host_sql_bytes_limit",
                        "constructible",
                        "host_sql",
                        True,
                        "host_bytes in strict params controls returned byte volume in the test-only boundary",
                        expected_hit_events=["host_boundary_enter", "fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "input_bytes_limit",
                        "admission_rejection",
                        "admission",
                        False,
                        "input byte length is cap plus one; no guest entry is expected",
                        expected_hit_events=["fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "output_bytes_limit",
                        "constructible",
                        "output",
                        True,
                        "echo output byte length is cap plus one; output encode/return must fail closed",
                        expected_hit_events=["fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "compile_time_limit",
                        "unmeasured",
                        "compile",
                        False,
                        "fixed artifact plus a positive tiny compile cap is the intended shape, but deterministic construction remains unmeasured and must not be scored pass from artifact evidence alone",
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "instantiation_time_limit",
                        "unmeasured",
                        "instantiation",
                        False,
                        "fixed artifact plus a positive tiny instantiation cap is the intended shape, but deterministic construction remains unmeasured and must not be scored pass from artifact evidence alone",
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "serialization_bytes_limit",
                        "constructible",
                        "serialization",
                        True,
                        "canonical serialization byte count exceeds the cap; no receipt/log side channel may bypass it",
                        expected_hit_events=["fault_hit", "classification"],
                    ),
                    budget_construct(
                        manifest,
                        "echo-control",
                        "max_nesting_depth",
                        "not_applicable",
                        None,
                        None,
                        "nested/reentry is P0 closed and the frozen w3_execute_step shape has no nested-request field; score not-applicable with plan authority rather than pass",
                    ),
                ]
            },
        ),
        "classification_barrier": entry(
            classification,
            [fault_binding(manifest, "spin", "long-running target for controlled trap-to-classification barrier overlap")],
            ["trap_observed", "cancel_pending_observed", "classification"],
            "hit requires a controlled overlap in which cancel becomes pending after trap observation but before final classification; inability to construct it is missing, not pass",
            required_event_order=["trap_observed", "cancel_pending_observed", "classification"],
        ),
    }

    return {
        "schema_version": "w3-fault-catalog-v1",
        "created_by": "v26/w3/injectors/build_probes.py --write",
        "authorization_boundary": "spike_only_not_production",
        "abi_version": ABI_VERSION,
        "export_shape": STEP_SHAPE,
        "closed_fault_kinds": FAULT_KINDS,
        "fault_spec_schema": schema_file_entry(),
        "inventory_validation": {
            "zero_import_artifact_ids": [spec.key for spec in PROBE_SPECS if not spec.expected_imports],
            "one_test_import_artifact_ids": [spec.key for spec in PROBE_SPECS if spec.expected_imports],
            "test_only_import": HOST_IMPORT_SHAPE,
            "required_export": STEP_SHAPE,
            "validation_method": "wasm-tools component wit --json world inventory must match these exact import/export sets",
        },
        "artifact_digest_formula": {
            "algorithm": "sha256",
            "input": "exact bytes of the generated *.component.wasm file",
            "artifact_digest_equals_component_sha256": True,
            "formula": "artifact_digest = sha256(component_bytes)",
        },
        "tool_versions": manifest["tool_versions"],
        "executor_runtime_compatibility": manifest["executor_runtime_compatibility"],
        "expected_hit_events_semantics": "unordered required subset of backend-local hit-confirmation event names; not a complete lifecycle event set. required_event_order is the ordered causal subset when a fault kind freezes one. Additional admission/compile/instantiation/teardown events may still be required by the plan.",
        "construction_status_meaning": {
            "constructible": "artifact/input shape is sufficient for Lane B/C to attempt the deterministic hit; pass still requires executor and harness evidence",
            "admission_rejection": "deterministic pre-execution rejection; no guest entry is expected",
            "unmeasured": "deterministic construction is unproven/待实测; artifact evidence alone must never be scored pass",
            "not_applicable": "the frozen interface has no machine construction for this cell; score not-applicable with explicit plan authority rather than pass",
        },
        "build": {
            "script": "v26/w3/injectors/build_probes.py",
            "write_command": "uv run --frozen python v26/w3/injectors/build_probes.py --write",
            "check_command": "uv run --frozen python v26/w3/injectors/build_probes.py --check",
            "offline": True,
            "network_access": "none",
            "dependency_installation": "none",
        },
        "artifacts": artifacts,
        "fault_kinds": fault_kinds,
    }


def validate_catalog(catalog: dict[str, Any], manifest: dict[str, Any]) -> None:
    if catalog.get("schema_version") != "w3-fault-catalog-v1":
        raise BuildFailure(f"unsupported fault catalog schema: {catalog.get('schema_version')!r}")
    if catalog.get("abi_version") != ABI_VERSION or catalog.get("export_shape") != STEP_SHAPE:
        raise BuildFailure("fault catalog ABI/export shape mismatch")
    if catalog.get("closed_fault_kinds") != FAULT_KINDS:
        raise BuildFailure("fault catalog closed fault kind list mismatch")
    formula = catalog.get("artifact_digest_formula", {})
    if formula.get("algorithm") != "sha256" or formula.get("artifact_digest_equals_component_sha256") is not True:
        raise BuildFailure("fault catalog artifact digest formula is not sha256(component bytes)")
    if catalog.get("tool_versions") != manifest.get("tool_versions"):
        raise BuildFailure("fault catalog tool versions do not match digest manifest")
    inventory_validation = catalog.get("inventory_validation")
    expected_inventory_validation = {
        "zero_import_artifact_ids": [spec.key for spec in PROBE_SPECS if not spec.expected_imports],
        "one_test_import_artifact_ids": [spec.key for spec in PROBE_SPECS if spec.expected_imports],
        "test_only_import": HOST_IMPORT_SHAPE,
        "required_export": STEP_SHAPE,
        "validation_method": "wasm-tools component wit --json world inventory must match these exact import/export sets",
    }
    if inventory_validation != expected_inventory_validation:
        raise BuildFailure("fault catalog zero-import/one-test-import inventory validation metadata mismatch")

    artifacts = catalog.get("artifacts")
    if not isinstance(artifacts, dict) or sorted(artifacts) != sorted(SPEC_BY_KEY):
        raise BuildFailure(f"fault catalog artifact set mismatch: {sorted(artifacts) if isinstance(artifacts, dict) else artifacts!r}")
    for key, spec in SPEC_BY_KEY.items():
        entry = artifacts[key]
        component = manifest["components"][key]
        if entry.get("artifact_digest") != component["artifact_digest"]:
            raise BuildFailure(f"catalog artifact digest mismatch for {key}")
        if entry.get("component_sha256") != component["artifact_digest"]:
            raise BuildFailure(f"catalog component sha256 mismatch for {key}")
        if entry.get("artifact_digest") != manifest["artifacts"][spec.component_name]["sha256"]:
            raise BuildFailure(f"catalog/manifest component byte digest mismatch for {key}")
        if entry.get("imports") != list(spec.expected_imports) or entry.get("exports") != ["step"]:
            raise BuildFailure(f"catalog import/export inventory mismatch for {key}")
        if entry.get("spike_only") is not True:
            raise BuildFailure(f"catalog artifact {key} is not marked spike_only")
        if entry.get("build_commands") != manifest["build_commands"][key]:
            raise BuildFailure(f"catalog build commands mismatch for {key}")
        if entry.get("tool_versions") != manifest["tool_versions"]:
            raise BuildFailure(f"catalog artifact tool versions mismatch for {key}")
        expected_sources = {
            repo_rel(spec.wat_path): manifest["sources"][repo_rel(spec.wat_path)],
            repo_rel(spec.wit_path): manifest["sources"][repo_rel(spec.wit_path)],
        }
        if entry.get("source_digests") != expected_sources:
            raise BuildFailure(f"catalog source digest mismatch for {key}")

    schema = load_fault_schema()
    defs = schema["$defs"]
    expected_schema_by_kind = {
        "none": defs["empty_params"],
        "guest_trap": defs["empty_params"],
        "protected_pg_error": defs["protected_pg_error_params"],
        "outer_pg_error": defs["outer_pg_error_params"],
        "cancel_barrier": defs["cancel_barrier_params"],
        "fuel_exhaustion": defs["empty_params"],
        "budget_cap": defs["budget_cap_params"],
        "classification_barrier": defs["classification_barrier_params"],
    }
    fault_kinds = catalog.get("fault_kinds")
    if not isinstance(fault_kinds, dict) or sorted(fault_kinds) != sorted(FAULT_KINDS):
        raise BuildFailure("fault catalog fault_kinds set mismatch")
    for kind in FAULT_KINDS:
        fault = fault_kinds[kind]
        if fault.get("spike_only") is not True:
            raise BuildFailure(f"fault kind {kind} is not marked spike_only")
        if fault.get("strict_params_schema") != expected_schema_by_kind[kind]:
            raise BuildFailure(f"fault kind {kind} strict params schema drifted from fault-spec.schema.json")
        events = fault.get("expected_hit_events")
        if not isinstance(events, list) or any(event not in EVENT_NAMES for event in events):
            raise BuildFailure(f"fault kind {kind} has unknown expected hit events: {events!r}")
        bindings = fault.get("artifact_bindings")
        if not isinstance(bindings, list) or not bindings:
            raise BuildFailure(f"fault kind {kind} has no artifact binding")
        for binding in bindings:
            artifact_id = binding.get("artifact_id")
            if artifact_id not in SPEC_BY_KEY:
                raise BuildFailure(f"fault kind {kind} references unknown artifact {artifact_id!r}")
            expected_digest = manifest["components"][artifact_id]["artifact_digest"]
            if binding.get("artifact_digest") != expected_digest:
                raise BuildFailure(f"fault kind {kind} binding digest mismatch for artifact {artifact_id}")
            if binding.get("component_sha256") != expected_digest:
                raise BuildFailure(f"fault kind {kind} binding component sha256 mismatch for artifact {artifact_id}")
            spec = SPEC_BY_KEY[artifact_id]
            expected_sources = {
                repo_rel(spec.wat_path): manifest["sources"][repo_rel(spec.wat_path)],
                repo_rel(spec.wit_path): manifest["sources"][repo_rel(spec.wit_path)],
            }
            if binding.get("source_digests") != expected_sources:
                raise BuildFailure(f"fault kind {kind} binding source digests mismatch for artifact {artifact_id}")
        if fault.get("tool_versions") != manifest["tool_versions"]:
            raise BuildFailure(f"fault kind {kind} tool versions mismatch")
        commands = fault.get("build_commands")
        if not isinstance(commands, dict):
            raise BuildFailure(f"fault kind {kind} build commands are missing or not an object")
        for artifact_id in {binding["artifact_id"] for binding in bindings}:
            if commands.get(artifact_id) != manifest["build_commands"][artifact_id]:
                raise BuildFailure(f"fault kind {kind} build commands mismatch for artifact {artifact_id}")


def compare_fixed(fresh_facts: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    if not DIGEST_MANIFEST_PATH.is_file():
        raise BuildFailure(f"missing fixed digest manifest: {DIGEST_MANIFEST_PATH}")
    try:
        fixed_manifest = json.loads(DIGEST_MANIFEST_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"fixed digest manifest is invalid JSON: {exc}") from exc
    if fixed_manifest.get("schema_version") != "w3-injector-digest-manifest-v1":
        raise BuildFailure(f"unsupported digest manifest schema: {fixed_manifest.get('schema_version')!r}")

    fresh_manifest = manifest_document(fresh_facts)
    mismatches: list[dict[str, Any]] = []

    if source_entries() != fixed_manifest.get("sources"):
        mismatches.append({"kind": "source-digests"})
    if artifact_entries(ARTIFACTS_DIR) != fixed_manifest.get("artifacts"):
        mismatches.append({"kind": "fixed-artifact-digests"})
    if fresh_facts["artifacts"] != fixed_manifest.get("artifacts"):
        mismatches.append({"kind": "reproduced-artifact-digests"})
    unexpected = unexpected_artifact_files(ARTIFACTS_DIR)
    if unexpected:
        mismatches.append({"kind": "unexpected-artifact-files", "files": unexpected})

    for spec in PROBE_SPECS:
        fresh_inventory = fresh_facts["components"][spec.key]["inventory"]
        fixed_inventory = fixed_manifest.get("components", {}).get(spec.key, {}).get("inventory")
        if fresh_inventory != fixed_inventory:
            mismatches.append({"kind": "component-inventory", "artifact_id": spec.key})
        fresh_cli = fresh_facts["components"][spec.key]["cli_validation"]
        fixed_cli = fixed_manifest.get("components", {}).get(spec.key, {}).get("cli_validation")
        if fresh_cli != fixed_cli:
            mismatches.append({"kind": "cli-validation", "artifact_id": spec.key})

    if not CATALOG_PATH.is_file():
        raise BuildFailure(f"missing fixed fault catalog: {CATALOG_PATH}")
    try:
        fixed_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"fixed fault catalog is invalid JSON: {exc}") from exc
    fresh_catalog = catalog_document(fresh_manifest)
    if fixed_catalog != fresh_catalog:
        mismatches.append({"kind": "fault-catalog-content"})
    validate_catalog(fixed_catalog, fixed_manifest)

    if mismatches:
        raise BuildFailure("frozen injector mismatch: " + json.dumps(mismatches, sort_keys=True))
    return fixed_manifest, fixed_catalog


def write_fixed(facts: dict[str, Any]) -> None:
    manifest = manifest_document(facts)
    write_json(DIGEST_MANIFEST_PATH, manifest)
    catalog = catalog_document(manifest)
    write_json(CATALOG_PATH, catalog)
    validate_catalog(catalog, manifest)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="build and freeze artifacts, digest manifest, and fault catalog")
    mode.add_argument("--check", action="store_true", help="rebuild in a temporary directory and compare fixed artifacts (default)")
    args = parser.parse_args()

    try:
        validate_fault_spec_schema()
        if args.write:
            facts = build_all(ARTIFACTS_DIR)
            write_fixed(facts)
        else:
            with tempfile.TemporaryDirectory(prefix="v26-w3-injector-check-") as td:
                fresh_facts = build_all(Path(td))
            compare_fixed(fresh_facts)
    except (BuildFailure, OSError, json.JSONDecodeError) as exc:
        print(f"RESULT FAIL: {exc}", file=sys.stderr)
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
