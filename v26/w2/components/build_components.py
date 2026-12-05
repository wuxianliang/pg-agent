#!/usr/bin/env python3
"""Build/check the frozen v26 W2 probe components.

The positive probe is a handwritten full component so its resource type and
canonical resource intrinsics remain component-internal.  Negative probes use
the smaller z3/z4-style embed/new pipeline where that is sufficient.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from typing import Any

COMPONENTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = COMPONENTS_DIR.parents[2]
ARTIFACTS_DIR = COMPONENTS_DIR / "artifacts"
CONTRACT_PATH = COMPONENTS_DIR / "probe-contract.json"
HANDLE_EXPERIMENT_PATH = COMPONENTS_DIR / "handle-experiments" / "internal-resource-smoke.json"

ABI_VERSION = "w2-pgagent-fiber-step-v1"
STEP_SHAPE = "step: func(input: list<u8>) -> list<u8>"
POSITIVE_STEM = "w2-state-probe"
HOST_NEGATIVE_STEM = "w2-host-import-negative"
UNKNOWN_EXPORT_STEM = "w2-unknown-export-negative"

POSITIVE_SMOKE_INPUT = [1, 2, 3, 4, 5, 6, 7, 8, 9]


class BuildFailure(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def compact(data: bytes, limit: int = 600) -> str:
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
        stderr = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or b"").encode() if isinstance(exc.stderr, str) else (exc.stderr or b"")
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


def load_wit_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"invalid component WIT inventory JSON {path}: {exc}") from exc


def surface_inventory(wit_doc: dict[str, Any]) -> dict[str, Any]:
    worlds = wit_doc.get("worlds")
    if not isinstance(worlds, list) or len(worlds) != 1:
        raise BuildFailure(f"component world count is not exactly one: {worlds!r}")
    world = worlds[0]
    return {
        "imports": world.get("imports"),
        "exports": world.get("exports"),
        "types": wit_doc.get("types"),
    }


def validate_step_shape(wit_doc: dict[str, Any], *, expected_imports: list[str], expected_exports: list[str], stem: str) -> dict[str, Any]:
    surface = surface_inventory(wit_doc)
    imports = surface["imports"]
    exports = surface["exports"]
    if not isinstance(imports, dict) or sorted(imports) != sorted(expected_imports):
        raise BuildFailure(f"{stem} imports mismatch: expected {expected_imports!r}, actual {imports!r}")
    if not isinstance(exports, dict) or sorted(exports) != sorted(expected_exports):
        raise BuildFailure(f"{stem} exports mismatch: expected {expected_exports!r}, actual {sorted(exports) if isinstance(exports, dict) else exports!r}")
    step = exports.get("step", {}).get("function", {})
    params = step.get("params")
    if not isinstance(params, list) or len(params) != 1 or params[0].get("name") != "input":
        raise BuildFailure(f"{stem} step parameter shape mismatch: {params!r}")
    input_type = params[0].get("type")
    if step.get("result") != input_type:
        raise BuildFailure(f"{stem} step input/result type index mismatch: {step!r}")
    types = wit_doc.get("types", [])
    if not isinstance(input_type, int) or input_type >= len(types) or types[input_type].get("kind") != {"list": "u8"}:
        raise BuildFailure(f"{stem} step type is not list<u8> -> list<u8>: input_type={input_type!r}, types={types!r}")
    return {
        "imports": sorted(imports),
        "exports": sorted(exports),
        "step": STEP_SHAPE,
        "inventory_sha256": canonical_digest(surface),
    }


def positive_expected_output(input_bytes: list[int]) -> list[int]:
    if len(input_bytes) != 9 or input_bytes[0] != 1:
        raise ValueError("positive smoke input violates the 9-byte probe contract")
    marker = input_bytes[1:9]
    selector = input_bytes[1] & 1
    table_tag = 0xB1 if selector else 0xA1
    handle_tag = 0xC2 if selector else 0xC1

    def u32le(value: int) -> list[int]:
        return list(value.to_bytes(4, "little"))

    return (
        list(b"W2P1")
        + [1, 0x0F]
        + list(b"W2INIT00")
        + marker
        + marker
        + u32le(0)
        + marker[:4]
        + marker[:4]
        + u32le(0)
        + u32le(table_tag)
        + u32le(table_tag)
        + u32le(0)
        + u32le(handle_tag)
        + u32le(handle_tag)
    )


def parse_wasmtime_byte_list(result: subprocess.CompletedProcess[bytes], label: str) -> list[int]:
    try:
        value = json.loads(result.stdout.decode("utf-8").strip())
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"{label} did not emit a JSON byte list: {result.stdout[:300]!r}") from exc
    if not isinstance(value, list) or any(not isinstance(x, int) or x < 0 or x > 255 for x in value):
        raise BuildFailure(f"{label} emitted a non-u8 JSON value: {value!r}")
    return value


def write_command_output(path: Path, result: subprocess.CompletedProcess[bytes], label: str) -> None:
    require_success(result, label)
    path.write_bytes(result.stdout)


def positive_commands(outdir: Path) -> list[list[str]]:
    wat = "v26/w2/components/w2-state-probe.component.wat"
    wit = "v26/w2/components/w2-state-probe.wit"
    component = str(outdir / "w2-state-probe.component.wasm")
    print_path = str(outdir / "w2-state-probe-print.txt")
    wit_json = str(outdir / "w2-state-probe-wit.json")
    return [
        ["wasm-tools", "parse", wat, "-o", component],
        ["wasm-tools", "validate", component],
        ["wasm-tools", "component", "targets", wit, component],
        ["wasm-tools", "print", component],
        ["wasm-tools", "component", "wit", "--json", component],
    ]


def negative_commands(stem: str, outdir: Path) -> list[list[str]]:
    wat = f"v26/w2/components/{stem}.wat"
    wit = f"v26/w2/components/{stem}.wit"
    core = str(outdir / f"{stem}-core.wasm")
    embedded = str(outdir / f"{stem}-embedded.wasm")
    component = str(outdir / f"{stem}.component.wasm")
    return [
        ["wasm-tools", "parse", wat, "-o", core],
        ["wasm-tools", "validate", core],
        ["wasm-tools", "component", "embed", wit, core, "-o", embedded],
        ["wasm-tools", "validate", embedded],
        ["wasm-tools", "component", "new", "--reject-legacy-names", embedded, "-o", component],
        ["wasm-tools", "validate", component],
        ["wasm-tools", "component", "targets", wit, component],
        ["wasm-tools", "print", component],
        ["wasm-tools", "component", "wit", "--json", component],
    ]


def build_positive(outdir: Path, log: list[dict[str, Any]]) -> dict[str, Any]:
    component = outdir / "w2-state-probe.component.wasm"
    print_path = outdir / "w2-state-probe-print.txt"
    wit_json_path = outdir / "w2-state-probe-wit.json"
    parse, validate, targets, print_cmd, wit_cmd = positive_commands(outdir)
    require_success(run_command(parse, log), "positive: parse handwritten full component")
    require_success(run_command(validate, log), "positive: validate component")
    require_success(run_command(targets, log), "positive: component targets pinned WIT world")
    printed = run_command(print_cmd, log)
    write_command_output(print_path, printed, "positive: print component")
    wit_json = run_command(wit_cmd, log)
    write_command_output(wit_json_path, wit_json, "positive: component WIT JSON")
    wit_doc = load_wit_json(wit_json_path)
    inventory = validate_step_shape(wit_doc, expected_imports=[], expected_exports=["step"], stem=POSITIVE_STEM)

    invocation = "step([" + ",".join(str(x) for x in POSITIVE_SMOKE_INPUT) + "])"
    smoke = run_command(["wasmtime", "run", "--invoke", invocation, str(component)], log)
    require_success(smoke, "positive: wasmtime step smoke")
    output = parse_wasmtime_byte_list(smoke, "positive wasmtime step smoke")
    expected = positive_expected_output(POSITIVE_SMOKE_INPUT)
    if output != expected:
        raise BuildFailure(f"positive probe output mismatch: expected {expected}, actual {output}")
    if len(output) != 66:
        raise BuildFailure(f"positive probe output length is not 66: {len(output)}")

    print_text = print_path.read_text(encoding="utf-8")
    # wasm-tools print inserts index comments such as (;0;) into identifiers.
    # Strip only those machine-added index comments before checking the exact
    # hand-written intrinsic shape.
    normalized_print = re.sub(r"\s+", " ", re.sub(r"\(;\d+;\)", "", print_text))
    required_fragments = [
        "(type $w2_handle_resource (resource (rep i32)))",
        "(core func $w2_handle_new (canon resource.new $w2_handle_resource))",
        "(core func $w2_handle_rep (canon resource.rep $w2_handle_resource))",
        "(core func $w2_handle_drop (canon resource.drop $w2_handle_resource))",
    ]
    missing_fragments = [fragment for fragment in required_fragments if fragment not in normalized_print]
    if missing_fragments:
        raise BuildFailure(f"positive printed component lacks internal resource intrinsic fragments: {missing_fragments!r}")

    return {
        "artifact": component.name,
        "inventory": inventory,
        "cli_smoke": {
            "invocation": invocation,
            "input": POSITIVE_SMOKE_INPUT,
            "output": output,
            "output_hex": bytes(output).hex(),
        },
        "internal_resource_evidence": {
            "required_print_fragments_present": True,
            "fragments": required_fragments,
            "initial_handle_tag_u32": int.from_bytes(bytes(output[54:58]), "little"),
            "written_handle_tag_u32": int.from_bytes(bytes(output[58:62]), "little"),
            "readback_handle_tag_u32": int.from_bytes(bytes(output[62:66]), "little"),
        },
    }


def build_negative(stem: str, outdir: Path, log: list[dict[str, Any]]) -> dict[str, Any]:
    core = outdir / f"{stem}-core.wasm"
    embedded = outdir / f"{stem}-embedded.wasm"
    component = outdir / f"{stem}.component.wasm"
    print_path = outdir / f"{stem}-print.txt"
    wit_json_path = outdir / f"{stem}-wit.json"
    commands = negative_commands(stem, outdir)
    parse, validate_core, embed, validate_embedded, encode, validate_component, targets, print_cmd, wit_cmd = commands
    require_success(run_command(parse, log), f"{stem}: parse WAT")
    require_success(run_command(validate_core, log), f"{stem}: validate core wasm")
    require_success(run_command(embed, log), f"{stem}: embed WIT metadata")
    require_success(run_command(validate_embedded, log), f"{stem}: validate embedded wasm")
    require_success(run_command(encode, log), f"{stem}: encode component")
    require_success(run_command(validate_component, log), f"{stem}: validate component")
    require_success(run_command(targets, log), f"{stem}: component targets WIT world")
    printed = run_command(print_cmd, log)
    write_command_output(print_path, printed, f"{stem}: print component")
    wit_json = run_command(wit_cmd, log)
    write_command_output(wit_json_path, wit_json, f"{stem}: component WIT JSON")
    wit_doc = load_wit_json(wit_json_path)
    if stem == HOST_NEGATIVE_STEM:
        inventory = validate_step_shape(wit_doc, expected_imports=["host-trigger"], expected_exports=["step"], stem=stem)
        invocation = "step([1,2,3])"
        missing = run_command(["wasmtime", "run", "--invoke", invocation, str(component)], log)
        if missing.returncode == 0:
            raise BuildFailure("host-import negative unexpectedly ran without a host import implementation")
        combined = (missing.stdout + b"\n" + missing.stderr).decode("utf-8", errors="replace").lower()
        if "host-trigger" not in combined and "implementation" not in combined:
            raise BuildFailure(f"host-import negative failure did not identify the missing import: {combined[:500]!r}")
        cli = {"invocation": invocation, "expectedly_failed": True, "exit_code": missing.returncode}
    elif stem == UNKNOWN_EXPORT_STEM:
        inventory = validate_step_shape(wit_doc, expected_imports=[], expected_exports=["step", "unknown-extra"], stem=stem)
        invocation = "step([1,2,3])"
        smoke = run_command(["wasmtime", "run", "--invoke", invocation, str(component)], log)
        require_success(smoke, "unknown-export negative step smoke")
        output = parse_wasmtime_byte_list(smoke, "unknown-export negative step smoke")
        if output != [1, 2, 3]:
            raise BuildFailure(f"unknown-export negative echo mismatch: {output!r}")
        cli = {"invocation": invocation, "output": output}
    else:
        raise BuildFailure(f"unknown negative stem: {stem}")
    return {"artifact": component.name, "inventory": inventory, "cli_smoke": cli}


def all_artifact_entries(outdir: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for path in sorted(outdir.iterdir(), key=lambda p: p.name):
        if path.is_file():
            entries[path.name] = artifact_entry(path)
    return entries


def source_entries() -> dict[str, dict[str, Any]]:
    names = [
        "w2-state-probe.component.wat",
        "w2-state-probe.wit",
        "w2-host-import-negative.wat",
        "w2-host-import-negative.wit",
        "w2-unknown-export-negative.wat",
        "w2-unknown-export-negative.wit",
    ]
    result: dict[str, dict[str, Any]] = {}
    for name in names:
        path = COMPONENTS_DIR / name
        if not path.is_file():
            raise BuildFailure(f"missing probe source: {path}")
        result[f"v26/w2/components/{name}"] = artifact_entry(path)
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
    if wt_text != "wasm-tools 1.263.0":
        raise BuildFailure(f"wasm-tools version drift: expected 'wasm-tools 1.263.0', actual {wt_text!r}")

    components = {
        "positive-state-probe": build_positive(outdir, log),
        "host-import-negative": build_negative(HOST_NEGATIVE_STEM, outdir, log),
        "unknown-export-negative": build_negative(UNKNOWN_EXPORT_STEM, outdir, log),
    }
    return {
        "tool_versions": {
            "wasm_tools": wt_text,
            "wasmtime_cli": wasmtime_text,
        },
        "components": components,
        "artifacts": all_artifact_entries(outdir),
        "command_log": log,
    }


def immutable_layout() -> dict[str, Any]:
    return {
        "abi_version": ABI_VERSION,
        "input": {
            "length_bytes": 9,
            "fields": [
                {"offset": 0, "bytes": 1, "name": "mode", "value": "0x01", "meaning": "state_probe"},
                {"offset": 1, "bytes": 8, "name": "marker8", "value": "sha256(run_id || '|' || case_id || '|' || execution_id || '|' || attempt || '|' || step_label)[0..8]"},
            ],
            "malformed_input_behavior": "trap; probes are only valid for the exact fixture shape",
        },
        "output": {
            "length_bytes": 66,
            "endianness": "little-endian for all u32 scalar fields",
            "fields": [
                {"offset": 0, "bytes": 4, "name": "magic", "value": "W2P1"},
                {"offset": 4, "bytes": 1, "name": "version", "value": 1},
                {"offset": 5, "bytes": 1, "name": "category_mask", "bits": {"0": "memory", "1": "global", "2": "table", "3": "handle"}},
                {"offset": 6, "bytes": 8, "name": "memory_initial", "fresh_expected_hex": "5732494e49543030"},
                {"offset": 14, "bytes": 8, "name": "memory_written", "value": "marker8"},
                {"offset": 22, "bytes": 8, "name": "memory_readback", "value": "marker8"},
                {"offset": 30, "bytes": 4, "name": "global_initial", "fresh_expected": 0},
                {"offset": 34, "bytes": 4, "name": "global_written", "value": "input[1] | input[2]<<8 | input[3]<<16 | input[4]<<24"},
                {"offset": 38, "bytes": 4, "name": "global_readback", "value": "global_written"},
                {"offset": 42, "bytes": 4, "name": "table_initial_tag", "fresh_expected": 0},
                {"offset": 46, "bytes": 4, "name": "table_written_tag", "value": "0x000000a1 when input[1] bit0 is 0; 0x000000b1 when input[1] bit0 is 1"},
                {"offset": 50, "bytes": 4, "name": "table_readback_tag", "value": "table_written_tag"},
                {"offset": 54, "bytes": 4, "name": "handle_initial_tag", "fresh_expected": 0},
                {"offset": 58, "bytes": 4, "name": "handle_written_tag", "value": "0x000000c1 when input[1] bit0 is 0; 0x000000c2 when input[1] bit0 is 1"},
                {"offset": 62, "bytes": 4, "name": "handle_readback_tag", "value": "handle_written_tag"},
            ],
        },
    }


def write_contract_and_handle_evidence(facts: dict[str, Any]) -> None:
    positive = facts["components"]["positive-state-probe"]
    handle = positive["internal_resource_evidence"]
    handle_doc = {
        "schema": "v26-w2-handle-feasibility-v1",
        "conclusion": "feasible-zero-host-import-internal-component-resource",
        "measured_state_category": "component-model resource table entry representation, private to the component instance",
        "not_a_fake_substitute": "mutable guest globals/table entries are not used as the measured handle value; one global stores only the resource-table index needed to find the handle across calls",
        "shape": {
            "component_imports": positive["inventory"]["imports"],
            "component_exports": positive["inventory"]["exports"],
            "exported_step": STEP_SHAPE,
            "resource_type_exported": False,
            "host_import_required": False,
        },
        "mechanism": [
            "(type $w2_handle_resource (resource (rep i32)))",
            "(core func $w2_handle_new (canon resource.new $w2_handle_resource))",
            "(core func $w2_handle_rep (canon resource.rep $w2_handle_resource))",
            "(core func $w2_handle_drop (canon resource.drop $w2_handle_resource))",
            "core probe instantiation receives an internal core instance exporting those canonical intrinsic functions",
        ],
        "runtime_smoke": positive["cli_smoke"],
        "observed_handle_tags": {
            "initial": handle["initial_handle_tag_u32"],
            "written": handle["written_handle_tag_u32"],
            "readback": handle["readback_handle_tag_u32"],
        },
        "limits": [
            "wasmtime CLI smoke creates one fresh component instance; cross-call inheritance is intentionally left to the W2 known-reuse control and executor harness",
            "the probe deliberately does not drop the created resource inside step because doing so would erase the cross-call signal under test; instance destruction owns cleanup",
        ],
    }
    write_json(HANDLE_EXPERIMENT_PATH, handle_doc)

    artifacts = facts["artifacts"]
    contract = {
        "schema": "v26-w2-probe-contract-v1",
        "created_by": "v26/w2/components/build_components.py --write",
        "boundary": "spike-local W2 probe contract only; not a production ABI or production pgwasm approval",
        "abi_version": ABI_VERSION,
        "export_shape": STEP_SHAPE,
        "immutable_layout": immutable_layout(),
        "handle_feasibility": handle_doc,
        "components": facts["components"],
        "sources": source_entries(),
        "artifacts": artifacts,
        "tool_versions": facts["tool_versions"],
        "build_commands": {
            "positive-state-probe": positive_commands(ARTIFACTS_DIR),
            "host-import-negative": negative_commands(HOST_NEGATIVE_STEM, ARTIFACTS_DIR),
            "unknown-export-negative": negative_commands(UNKNOWN_EXPORT_STEM, ARTIFACTS_DIR),
        },
        "reproducibility_check": "uv run --frozen python v26/w2/components/build_components.py --check",
    }
    write_json(CONTRACT_PATH, contract)


def compare_frozen(fresh: dict[str, Any]) -> None:
    if not CONTRACT_PATH.is_file():
        raise BuildFailure(f"missing frozen probe contract: {CONTRACT_PATH}")
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    if contract.get("schema") != "v26-w2-probe-contract-v1":
        raise BuildFailure(f"unsupported probe contract schema: {contract.get('schema')!r}")
    mismatches: list[dict[str, Any]] = []
    frozen_artifacts = contract.get("artifacts", {})
    current_artifacts = all_artifact_entries(ARTIFACTS_DIR)
    if set(current_artifacts) != set(frozen_artifacts):
        mismatches.append({"kind": "artifact-set", "current": sorted(current_artifacts), "frozen": sorted(frozen_artifacts)})
    for name in sorted(set(current_artifacts) & set(frozen_artifacts)):
        if current_artifacts[name] != frozen_artifacts[name]:
            mismatches.append({"kind": "artifact-digest", "name": name, "current": current_artifacts[name], "frozen": frozen_artifacts[name]})
        fresh_entry = fresh["artifacts"].get(name)
        if fresh_entry != frozen_artifacts[name]:
            mismatches.append({"kind": "reproducibility-digest", "name": name, "fresh": fresh_entry, "frozen": frozen_artifacts[name]})
    frozen_sources = contract.get("sources", {})
    actual_sources = source_entries()
    if actual_sources != frozen_sources:
        mismatches.append({"kind": "source-digests", "current": actual_sources, "frozen": frozen_sources})
    if mismatches:
        raise BuildFailure("frozen probe artifact/source mismatch: " + json.dumps(mismatches, sort_keys=True)[:1600])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="build and freeze artifacts plus probe-contract.json")
    mode.add_argument("--check", action="store_true", help="rebuild in a temporary directory and compare frozen artifacts (default)")
    args = parser.parse_args()
    try:
        if args.write:
            facts = build_all(ARTIFACTS_DIR)
            write_contract_and_handle_evidence(facts)
        else:
            compare_input_facts = None
            with tempfile.TemporaryDirectory(prefix="v26-w2-component-check-") as td:
                fresh = build_all(Path(td))
                compare_input_facts = fresh
            compare_frozen(compare_input_facts)
    except (BuildFailure, OSError, json.JSONDecodeError) as exc:
        print(f"RESULT FAIL: {exc}", file=sys.stderr)
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
