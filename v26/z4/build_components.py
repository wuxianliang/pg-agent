#!/usr/bin/env python3
"""Build/check the frozen Z4 component artifacts.

Z4 copies the fixed Z3 hello/trap/host-import component bytes unchanged.  This
script never rebuilds those Z3 inputs.  It builds only the new Z4 finite-work
and spin components with the same wasm-tools embed/new pipeline used by Z3,
then freezes all artifact digests in z4-digest-manifest.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

from shared.evidence import EvidenceLog, sha256_file, write_json
from shared.toolchain import ToolchainError, load_toolchain, offline_env

Z4_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z4_DIR.parents[1]
COMPONENT_DIR = Z4_DIR / "component"
FIXED_ARTIFACTS = COMPONENT_DIR / "artifacts"
Z3_BASELINE_MANIFEST = FIXED_ARTIFACTS / "digest-manifest.json"
Z4_MANIFEST = FIXED_ARTIFACTS / "z4-digest-manifest.json"
DEFAULT_EVIDENCE = Z4_DIR / "evidence" / "harness" / "component-build.json"

Z3_FIXED_COMPONENTS = (
    "z3-hello-component.wasm",
    "z3-trap-component.wasm",
    "z3-host-import-component.wasm",
)


class BuildFailure(RuntimeError):
    pass


def require_success(result: Any, label: str) -> None:
    if result.exit_code != 0:
        raise BuildFailure(
            f"{label} failed with exit {result.exit_code}: "
            f"{(result.stderr_text or result.stdout_text).strip()[:700]!r}"
        )


def file_entry(path: Path) -> dict[str, Any]:
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def spec_artifact_names(stem: str) -> tuple[str, ...]:
    return (
        f"{stem}-core.wasm",
        f"{stem}-embedded.wasm",
        f"{stem}-component.wasm",
        f"{stem}-print.txt",
        f"{stem}-wit.json",
    )


def artifact_inventory(directory: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.iterdir(), key=lambda p: p.name):
        if path.is_file() and path.name not in {"digest-manifest.json", "z4-digest-manifest.json"}:
            entries[path.name] = file_entry(path)
    return entries


def validate_world_shape(stem: str, wit_json: bytes, expected_world_fragment: str) -> dict[str, Any]:
    try:
        doc = json.loads(wit_json)
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"{stem} component WIT JSON is not valid JSON: {exc}") from exc
    worlds = doc.get("worlds", [])
    if len(worlds) != 1:
        raise BuildFailure(f"{stem} component world count mismatch: {len(worlds)}")
    world = worlds[0]
    world_name = str(world.get("name", ""))
    # wasm-tools intentionally reports the encoded component's top-level world
    # as `root`; the authoritative source-world check is the separate
    # `wasm-tools component targets <wit> <component>` command in build_one.
    if not world_name:
        raise BuildFailure(f"{stem} world name is empty")
    imports = world.get("imports")
    if imports not in ({}, None):
        raise BuildFailure(f"{stem} component must have zero imports: {imports!r}")
    exports = world.get("exports")
    if not isinstance(exports, dict) or set(exports) != {"probe"}:
        raise BuildFailure(f"{stem} component exports must be exactly {{probe}}: {exports!r}")
    function = exports["probe"].get("function", {})
    params = function.get("params")
    if not isinstance(params, list) or len(params) != 1 or params[0].get("name") != "input":
        raise BuildFailure(f"{stem} probe parameter shape mismatch: {params!r}")
    input_type = params[0].get("type")
    if function.get("result") != input_type:
        raise BuildFailure(f"{stem} probe input/result type indices differ: {function!r}")
    types = doc.get("types", [])
    if not isinstance(input_type, int) or input_type >= len(types):
        raise BuildFailure(f"{stem} probe type index is invalid: {input_type!r}")
    if types[input_type].get("kind") != {"list": "u8"}:
        raise BuildFailure(f"{stem} probe type must be list<u8>: {types[input_type]!r}")
    return {"world": world_name, "exports": {"probe": "func(input: list<u8>) -> list<u8>"}, "imports": []}


def normalized_work_unit(wat_path: Path) -> str:
    text = wat_path.read_text(encoding="utf-8")
    match = re.search(r"\(func \$work_unit.*?(?=\n\n  \(func \(export)", text, re.S)
    if not match:
        raise BuildFailure(f"missing $work_unit in {wat_path}")
    body = match.group(0)
    body = re.sub(r";;[^\n]*", "", body)
    body = re.sub(r"\s+", "", body)
    return body


def validate_loop_shape() -> None:
    finite = normalized_work_unit(COMPONENT_DIR / "z4-finite-work.wat")
    spin = normalized_work_unit(COMPONENT_DIR / "z4-spin.wat")
    if finite != spin:
        raise BuildFailure("finite-work/spin $work_unit bodies differ after whitespace/comment normalization")


def build_one(stem: str, directory: Path, evidence: EvidenceLog, wt: str, env: dict[str, str]) -> dict[str, Any]:
    wat = COMPONENT_DIR / f"{stem}.wat"
    wit = COMPONENT_DIR / f"{stem}.wit"
    core = directory / f"{stem}-core.wasm"
    embedded = directory / f"{stem}-embedded.wasm"
    component = directory / f"{stem}-component.wasm"
    print_path = directory / f"{stem}-print.txt"
    wit_json_path = directory / f"{stem}-wit.json"
    for path in (wat, wit):
        if not path.is_file():
            raise BuildFailure(f"missing Z4 component source: {path}")

    commands = [
        (f"{stem}: parse WAT", [wt, "parse", str(wat), "-o", str(core)]),
        (f"{stem}: validate core wasm", [wt, "validate", str(core)]),
        (f"{stem}: embed WIT metadata", [wt, "component", "embed", str(wit), str(core), "-o", str(embedded)]),
        (f"{stem}: validate embedded wasm", [wt, "validate", str(embedded)]),
        (f"{stem}: encode component", [wt, "component", "new", "--reject-legacy-names", str(embedded), "-o", str(component)]),
        (f"{stem}: validate component", [wt, "validate", str(component)]),
        (f"{stem}: check component targets world", [wt, "component", "targets", str(wit), str(component)]),
    ]
    for label, argv in commands:
        require_success(evidence.run(argv, cwd=REPO_ROOT, env=env, timeout=30), label)

    printed = evidence.run([wt, "print", str(component)], cwd=REPO_ROOT, env=env, timeout=30)
    require_success(printed, f"{stem}: print component")
    print_path.write_bytes(printed.stdout)
    wit_json = evidence.run([wt, "component", "wit", "--json", str(component)], cwd=REPO_ROOT, env=env, timeout=30)
    require_success(wit_json, f"{stem}: component WIT JSON")
    wit_json_path.write_bytes(wit_json.stdout)
    shape = validate_world_shape(stem, wit_json.stdout, stem)
    return {"component": str(component), "shape": shape}


def validate_finite_cli(component: Path, evidence: EvidenceLog, env: dict[str, str]) -> dict[str, Any]:
    input_bytes = [1, 0, 0, 0, 0, 0, 0, 0]
    invocation = "probe([" + ",".join(str(x) for x in input_bytes) + "])"
    result = evidence.run(["wasmtime", "run", "--invoke", invocation, str(component)], cwd=REPO_ROOT, env=env, timeout=30)
    require_success(result, "finite-work wasmtime CLI smoke")
    try:
        output = json.loads(result.stdout_text.strip())
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"finite-work CLI output is not a JSON byte list: {result.stdout_text.strip()!r}") from exc
    if output != input_bytes:
        raise BuildFailure(f"finite-work CLI smoke mismatch for one iteration: expected {input_bytes}, got {output}")
    return {"mode": "one-iteration", "invocation": invocation, "output": output}


def verify_fixed_z3_bytes() -> dict[str, Any]:
    if not Z3_BASELINE_MANIFEST.is_file():
        raise BuildFailure(f"missing copied Z3 baseline digest manifest: {Z3_BASELINE_MANIFEST}")
    baseline = json.loads(Z3_BASELINE_MANIFEST.read_text(encoding="utf-8"))
    rows: dict[str, Any] = {}
    ok = True
    for name in Z3_FIXED_COMPONENTS:
        path = FIXED_ARTIFACTS / name
        if not path.is_file():
            raise BuildFailure(f"missing copied fixed Z3 component artifact: {path}")
        expected = baseline.get("artifacts", {}).get(name, {})
        actual = file_entry(path)
        match = actual["sha256"] == expected.get("sha256") and actual["bytes"] == expected.get("bytes")
        rows[name] = {"expected": expected, "actual": actual, "match": match}
        ok = ok and match
    if not ok:
        raise BuildFailure("copied fixed Z3 component bytes do not match the copied Z3 baseline manifest")
    return {"baseline_manifest": file_entry(Z3_BASELINE_MANIFEST), "components": rows}


def build_z4_into(directory: Path, evidence: EvidenceLog, *, validate_cli: bool) -> dict[str, Any]:
    toolchain = load_toolchain(REPO_ROOT)
    env = offline_env()
    wt = toolchain.wasm_tools_executable
    version = evidence.run([wt, "--version"], cwd=REPO_ROOT, env=env, timeout=15)
    require_success(version, "wasm-tools --version")
    if version.stdout_text.strip() != toolchain.wasm_tools_expected_version_output:
        raise BuildFailure(
            f"wasm-tools drift: lockfile {toolchain.wasm_tools_expected_version_output!r}, actual {version.stdout_text.strip()!r}"
        )
    wasmtime_version = evidence.run(["wasmtime", "--version"], cwd=REPO_ROOT, env=env, timeout=15)
    require_success(wasmtime_version, "wasmtime --version")
    validate_loop_shape()
    directory.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "wasm_tools_version_output": version.stdout_text.strip(),
        "wasmtime_cli_version_output": wasmtime_version.stdout_text.strip(),
        "components": {},
    }
    for stem in ("z4-finite-work", "z4-spin"):
        result["components"][stem] = build_one(stem, directory, evidence, wt, env)
    if validate_cli:
        result["finite_cli"] = validate_finite_cli(directory / "z4-finite-work-component.wasm", evidence, env)
    result["artifacts"] = artifact_inventory(directory)
    return result


def write_manifest(build_facts: dict[str, Any]) -> None:
    fixed = verify_fixed_z3_bytes()
    components: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    semantics = {
        "z4-finite-work": "zero-import probe(input: list<u8>) -> list<u8>; input exactly 8 bytes little-endian u64 iteration count; output exactly 8 bytes little-endian u64 completed-iteration count",
        "z4-spin": "zero-import probe(input: list<u8>) -> list<u8>; same work-unit loop shape as finite-work but no normal return; pre-registered invocations use exactly empty input bytes",
    }
    for stem in ("z4-finite-work", "z4-spin"):
        artifact_names = list(spec_artifact_names(stem))
        components[stem] = {
            "wit": f"component/{stem}.wit",
            "wat": f"component/{stem}.wat",
            "semantics": semantics[stem],
            "shape": build_facts["components"][stem]["shape"],
            "artifact_names": artifact_names,
        }
        for suffix in ("wit", "wat"):
            path = COMPONENT_DIR / f"{stem}.{suffix}"
            sources[f"component/{stem}.{suffix}"] = file_entry(path)
    manifest = {
        "schema": "v26-z4-digest-manifest-v1",
        "status": "frozen-before-experiment-execution",
        "fixed_z3_inputs": {
            "copy_rule": "z3 hello/trap/host-import component bytes are copied byte-for-byte and never rebuilt by Z4",
            "baseline_manifest": fixed["baseline_manifest"],
            "verified_components": fixed["components"],
        },
        "z4_components": components,
        "z4_sources": sources,
        "toolchain": {
            "wasm_tools_version_output": build_facts["wasm_tools_version_output"],
            "wasmtime_cli_version_output": build_facts["wasmtime_cli_version_output"],
        },
        "finite_cli_validation": build_facts.get("finite_cli"),
        "artifacts": build_facts["artifacts"],
    }
    write_json(Z4_MANIFEST, manifest)


def check_frozen(fresh_facts: dict[str, Any]) -> dict[str, Any]:
    fixed = verify_fixed_z3_bytes()
    if not Z4_MANIFEST.is_file():
        raise BuildFailure(f"missing frozen Z4 digest manifest: {Z4_MANIFEST}")
    manifest = json.loads(Z4_MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != "v26-z4-digest-manifest-v1":
        raise BuildFailure(f"unsupported Z4 digest manifest schema: {manifest.get('schema')!r}")
    frozen_artifacts = manifest.get("artifacts", {})
    current_artifacts = artifact_inventory(FIXED_ARTIFACTS)
    mismatches: list[dict[str, Any]] = []
    for name, expected in sorted(frozen_artifacts.items()):
        current = current_artifacts.get(name)
        if current != expected:
            mismatches.append({"name": name, "manifest": expected, "current": current})
    for stem in ("z4-finite-work", "z4-spin"):
        for artifact_name in spec_artifact_names(stem):
            fresh = fresh_facts["artifacts"].get(artifact_name)
            frozen = frozen_artifacts.get(artifact_name)
            if fresh != frozen:
                mismatches.append({"name": artifact_name, "frozen": frozen, "fresh_rebuild": fresh})
    for rel, expected in manifest.get("z4_sources", {}).items():
        path = Z4_DIR / rel
        actual = file_entry(path) if path.is_file() else None
        if actual != expected:
            mismatches.append({"name": rel, "manifest": expected, "current": actual})
    if mismatches:
        raise BuildFailure("frozen artifact/source digest mismatch: " + json.dumps(mismatches, sort_keys=True)[:1200])
    return {
        "manifest": file_entry(Z4_MANIFEST),
        "fixed_z3": fixed,
        "artifact_count": len(current_artifacts),
        "frozen_artifact_count": len(frozen_artifacts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="build and freeze z4 finite/spin artifacts")
    mode.add_argument("--check", action="store_true", help="verify frozen artifacts and reproducible z4 rebuild (default)")
    parser.add_argument("--evidence-output", type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()
    write_mode = args.write
    evidence = EvidenceLog(
        "z4-component-write" if write_mode else "z4-component-check",
        repo_root=REPO_ROOT,
        metadata={"mode": "write" if write_mode else "check", "z4_components": ["z4-finite-work", "z4-spin"]},
    )
    try:
        if write_mode:
            facts = build_z4_into(FIXED_ARTIFACTS, evidence, validate_cli=True)
            write_manifest(facts)
            evidence.event("z4-component-artifacts-written", directory=str(FIXED_ARTIFACTS))
        else:
            verify_fixed_z3_bytes()
            validate_loop_shape()
            with tempfile.TemporaryDirectory(prefix="v26-z4-component-check-") as td:
                facts = build_z4_into(Path(td), evidence, validate_cli=True)
                checked = check_frozen(facts)
            evidence.event("z4-component-artifacts-check-passed", **checked)
    except (BuildFailure, ToolchainError, json.JSONDecodeError, OSError) as exc:
        evidence.data["pass"] = False
        evidence.event("component-build-failed", error=str(exc))
        evidence.write(args.evidence_output)
        print(f"RESULT FAIL: {exc}", file=sys.stderr)
        return 1
    evidence.data["pass"] = True
    evidence.write(args.evidence_output)
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
