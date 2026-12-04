#!/usr/bin/env python3
"""Build or check the fixed Z3 shared test components.

Candidates consume the component artifacts as fixed inputs. They do not rebuild
them and they do not depend on Z1a paths.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import tempfile
from typing import Any

from shared.evidence import EvidenceLog, sha256_file, write_json
from shared.toolchain import ToolchainError, load_toolchain, offline_env

Z3_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z3_DIR.parents[1]
COMPONENT_DIR = Z3_DIR / "component"
FIXED_ARTIFACTS = COMPONENT_DIR / "artifacts"
DEFAULT_EVIDENCE = Z3_DIR / "evidence" / "component-build.json"


@dataclass(frozen=True)
class ComponentSpec:
    key: str
    stem: str
    world: str
    expected_imports: tuple[str, ...]
    behavior: str
    cli_mode: str

    @property
    def wit_path(self) -> Path:
        return COMPONENT_DIR / f"{self.stem}.wit"

    @property
    def wat_path(self) -> Path:
        return COMPONENT_DIR / f"{self.stem}.wat"


COMPONENT_SPECS = (
    ComponentSpec(
        key="hello",
        stem="z3-hello",
        world="z3:probe/hello@0.1.0",
        expected_imports=(),
        behavior="output bytes are ASCII 'z3-hello:' followed by the exact input bytes",
        cli_mode="success",
    ),
    ComponentSpec(
        key="trap",
        stem="z3-trap",
        world="z3:probe-trap/trap@0.1.0",
        expected_imports=(),
        behavior="probe traps unconditionally after canonical-ABI input lifting and never returns output",
        cli_mode="trap",
    ),
    ComponentSpec(
        key="host-import",
        stem="z3-host-import",
        world="z3:host-probe/hosted@0.1.0",
        expected_imports=("trigger-error",),
        behavior=(
            "probe calls imported trigger-error first; if it returns normally, output bytes are "
            "ASCII 'z3-hello:' followed by the exact input bytes"
        ),
        cli_mode="missing-import",
    ),
)


def spec_artifact_names(spec: ComponentSpec) -> tuple[str, ...]:
    return (
        f"{spec.stem}-core.wasm",
        f"{spec.stem}-embedded.wasm",
        f"{spec.stem}-component.wasm",
        f"{spec.stem}-print.txt",
        f"{spec.stem}-wit.json",
    )


ALL_ARTIFACT_NAMES = tuple(name for spec in COMPONENT_SPECS for name in spec_artifact_names(spec))


class BuildFailure(RuntimeError):
    pass


def require_success(result: Any, label: str) -> None:
    if result.exit_code != 0:
        raise BuildFailure(
            f"{label} failed with exit {result.exit_code}: "
            f"{(result.stderr_text or result.stdout_text).strip()[:500]!r}"
        )


def artifact_digests(directory: Path) -> dict[str, dict[str, Any]]:
    entries: dict[str, dict[str, Any]] = {}
    for name in ALL_ARTIFACT_NAMES:
        path = directory / name
        if not path.is_file():
            raise BuildFailure(f"missing component artifact: {path}")
        entries[name] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
    return entries


def validate_world_shape(spec: ComponentSpec, wit_json: bytes) -> None:
    try:
        doc = json.loads(wit_json)
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"{spec.key} component WIT JSON is not valid JSON: {exc}") from exc
    worlds = doc.get("worlds", [])
    if len(worlds) != 1:
        raise BuildFailure(f"{spec.key} component world count mismatch: {len(worlds)}")
    world = worlds[0]

    imports = world.get("imports")
    if not isinstance(imports, dict) or set(imports) != set(spec.expected_imports):
        raise BuildFailure(
            f"{spec.key} component imports mismatch: expected {sorted(spec.expected_imports)!r}, "
            f"actual {sorted(imports) if isinstance(imports, dict) else imports!r}"
        )
    if "trigger-error" in spec.expected_imports:
        trigger = imports.get("trigger-error", {}).get("function", {})
        if trigger.get("params") != [] or "result" in trigger:
            raise BuildFailure(f"host-import trigger-error shape mismatch: {trigger!r}")

    exports = world.get("exports")
    if not isinstance(exports, dict) or set(exports) != {"probe"}:
        raise BuildFailure(f"{spec.key} component exports must be exactly {{probe}}: {exports!r}")
    function = exports["probe"].get("function", {})
    params = function.get("params")
    if not isinstance(params, list) or len(params) != 1 or params[0].get("name") != "input":
        raise BuildFailure(f"{spec.key} probe parameter shape mismatch: {params!r}")
    input_type = params[0].get("type")
    if function.get("result") != input_type:
        raise BuildFailure(f"{spec.key} probe input/result type indices differ: {function!r}")
    types = doc.get("types", [])
    if not isinstance(input_type, int) or input_type >= len(types):
        raise BuildFailure(f"{spec.key} probe type index is invalid: {input_type!r}")
    if types[input_type].get("kind") != {"list": "u8"}:
        raise BuildFailure(f"{spec.key} probe type must be list<u8>: {types[input_type]!r}")


def validate_cli_contract(spec: ComponentSpec, component: Path, evidence: EvidenceLog, env: dict[str, str]) -> dict[str, Any]:
    hello_prefix = list(b"z3-hello:")
    details: dict[str, Any] = {"mode": spec.cli_mode}

    if spec.cli_mode == "success":
        behavior_cases = [
            ("empty", [], hello_prefix),
            ("binary-mixed", [65, 66, 67, 0, 255], hello_prefix + [65, 66, 67, 0, 255]),
        ]
        behavior_results: dict[str, list[int]] = {}
        for case_name, input_bytes, expected_output in behavior_cases:
            wave_input = "[" + ",".join(str(byte) for byte in input_bytes) + "]"
            invocation = f"probe({wave_input})"
            invoked = evidence.run(
                ["wasmtime", "run", "--invoke", invocation, str(component)],
                cwd=REPO_ROOT,
                env=env,
                timeout=30,
            )
            require_success(invoked, f"{spec.key} component behavior case {case_name}")
            try:
                actual_output = json.loads(invoked.stdout_text.strip())
            except json.JSONDecodeError as exc:
                raise BuildFailure(
                    f"{spec.key} component behavior case {case_name} did not emit a JSON-compatible byte list: "
                    f"{invoked.stdout_text.strip()!r}"
                ) from exc
            if actual_output != expected_output:
                raise BuildFailure(
                    f"{spec.key} component behavior case {case_name} mismatch: "
                    f"expected {expected_output}, actual {actual_output}"
                )
            behavior_results[case_name] = actual_output
        details["cases"] = behavior_results
        return details

    if spec.cli_mode == "trap":
        input_bytes = [65, 66, 67, 0, 255]
        expected_fragments = ("unreachable", "trap")
    elif spec.cli_mode == "missing-import":
        input_bytes = []
        expected_fragments = ("trigger-error", "implementation")
    else:
        raise BuildFailure(f"unknown CLI validation mode: {spec.cli_mode}")

    wave_input = "[" + ",".join(str(byte) for byte in input_bytes) + "]"
    invocation = f"probe({wave_input})"
    invoked = evidence.run(
        ["wasmtime", "run", "--invoke", invocation, str(component)],
        cwd=REPO_ROOT,
        env=env,
        timeout=30,
    )
    details["invocation"] = invocation
    details["exit_code"] = invoked.exit_code
    if invoked.exit_code == 0:
        raise BuildFailure(f"{spec.key} CLI invocation unexpectedly succeeded: {invoked.stdout_text.strip()!r}")
    combined = (invoked.stdout_text + "\n" + invoked.stderr_text).lower()
    missing = [fragment for fragment in expected_fragments if fragment not in combined]
    if missing:
        raise BuildFailure(
            f"{spec.key} CLI negative evidence missing fragments {missing!r}: "
            f"{invoked.stderr_text.strip()[:500]!r}"
        )
    details["matched_fragments"] = list(expected_fragments)
    return details


def build_spec(spec: ComponentSpec, directory: Path, evidence: EvidenceLog, wt: str, env: dict[str, str]) -> dict[str, Any]:
    core = directory / f"{spec.stem}-core.wasm"
    embedded = directory / f"{spec.stem}-embedded.wasm"
    component = directory / f"{spec.stem}-component.wasm"
    print_path = directory / f"{spec.stem}-print.txt"
    wit_json_path = directory / f"{spec.stem}-wit.json"

    commands = [
        (f"{spec.key}: parse WAT", [wt, "parse", str(spec.wat_path), "-o", str(core)]),
        (f"{spec.key}: validate core wasm", [wt, "validate", str(core)]),
        (f"{spec.key}: embed WIT metadata", [wt, "component", "embed", str(spec.wit_path), str(core), "-o", str(embedded)]),
        (f"{spec.key}: validate embedded wasm", [wt, "validate", str(embedded)]),
        (f"{spec.key}: encode component", [wt, "component", "new", "--reject-legacy-names", str(embedded), "-o", str(component)]),
        (f"{spec.key}: validate component", [wt, "validate", str(component)]),
        (f"{spec.key}: check component targets world", [wt, "component", "targets", str(spec.wit_path), str(component)]),
    ]
    for label, argv in commands:
        require_success(evidence.run(argv, cwd=REPO_ROOT, env=env, timeout=30), label)

    printed = evidence.run([wt, "print", str(component)], cwd=REPO_ROOT, env=env, timeout=30)
    require_success(printed, f"{spec.key}: print component")
    print_path.write_bytes(printed.stdout)

    wit_json = evidence.run([wt, "component", "wit", "--json", str(component)], cwd=REPO_ROOT, env=env, timeout=30)
    require_success(wit_json, f"{spec.key}: component WIT JSON")
    wit_json_path.write_bytes(wit_json.stdout)
    validate_world_shape(spec, wit_json.stdout)

    cli_details = validate_cli_contract(spec, component, evidence, env)
    evidence.event("component-contract-validated", component=spec.key, cli=cli_details)

    for artifact in (core, embedded, component, print_path, wit_json_path):
        evidence.artifact(artifact, role=f"{spec.key}-component-artifact", repo_root=REPO_ROOT)
    return {
        "component": str(component),
        "cli": cli_details,
    }


def build_into(directory: Path, evidence: EvidenceLog) -> dict[str, Any]:
    toolchain = load_toolchain(REPO_ROOT)
    env = offline_env()
    wt = toolchain.wasm_tools_executable

    version = evidence.run([wt, "--version"], cwd=REPO_ROOT, env=offline_env(), timeout=15)
    require_success(version, "wasm-tools --version")
    actual_version = version.stdout_text.strip()
    if actual_version != toolchain.wasm_tools_expected_version_output:
        raise BuildFailure(
            "wasm-tools version drift: "
            f"lockfile {toolchain.wasm_tools_expected_version_output!r}, actual {actual_version!r}"
        )

    wasmtime_version = evidence.run(["wasmtime", "--version"], cwd=REPO_ROOT, env=offline_env(), timeout=15)
    require_success(wasmtime_version, "wasmtime --version")
    actual_wasmtime_version = wasmtime_version.stdout_text.strip()
    if actual_wasmtime_version != toolchain.wasmtime_cli_expected_version_output:
        raise BuildFailure(
            "wasmtime CLI drift: "
            f"lockfile {toolchain.wasmtime_cli_expected_version_output!r}, actual {actual_wasmtime_version!r}"
        )

    directory.mkdir(parents=True, exist_ok=True)
    component_results = {spec.key: build_spec(spec, directory, evidence, wt, env) for spec in COMPONENT_SPECS}
    return {
        "wasm_tools_version_output": actual_version,
        "wasmtime_cli_version_output": actual_wasmtime_version,
        "components": component_results,
        "artifacts": artifact_digests(directory),
    }


def write_manifest(directory: Path, build_facts: dict[str, Any]) -> None:
    components: dict[str, Any] = {}
    sources: dict[str, Any] = {}
    for spec in COMPONENT_SPECS:
        components[spec.key] = {
            "wit": f"component/{spec.stem}.wit",
            "wat": f"component/{spec.stem}.wat",
            "world": spec.world,
            "imports": list(spec.expected_imports),
            "exports": {"probe": "func(input: list<u8>) -> list<u8>"},
            "behavior": spec.behavior,
            "cli_validation": build_facts["components"][spec.key]["cli"],
            "artifact_names": list(spec_artifact_names(spec)),
        }
        for suffix, path in (("wit", spec.wit_path), ("wat", spec.wat_path)):
            rel = f"component/{spec.stem}.{suffix}"
            sources[rel] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}

    manifest = {
        "schema": "v26-z3-component-manifest-v2",
        "components": components,
        "sources": sources,
        "toolchain": {
            "wasm_tools_executable": load_toolchain(REPO_ROOT).wasm_tools_executable,
            "wasm_tools_version_output": build_facts["wasm_tools_version_output"],
            "wasmtime_cli_version_output": build_facts["wasmtime_cli_version_output"],
        },
        "artifacts": build_facts["artifacts"],
    }
    write_json(directory / "digest-manifest.json", manifest)


def check_against_fixed(fresh_facts: dict[str, Any]) -> None:
    manifest_path = FIXED_ARTIFACTS / "digest-manifest.json"
    if not manifest_path.is_file():
        raise BuildFailure(f"missing fixed digest manifest: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BuildFailure(f"fixed digest manifest is invalid JSON: {exc}") from exc
    if manifest.get("schema") != "v26-z3-component-manifest-v2":
        raise BuildFailure(f"unsupported digest manifest schema: {manifest.get('schema')!r}")

    expected_sources = manifest.get("sources", {})
    actual_source_paths = {f"component/{spec.stem}.wit" for spec in COMPONENT_SPECS} | {
        f"component/{spec.stem}.wat" for spec in COMPONENT_SPECS
    }
    if set(expected_sources) != actual_source_paths:
        raise BuildFailure(
            f"manifest source set mismatch: expected {sorted(expected_sources)!r}, required {sorted(actual_source_paths)!r}"
        )
    for source_path in sorted(actual_source_paths):
        actual = sha256_file(REPO_ROOT / "v26/z3" / source_path)
        expected = expected_sources.get(source_path, {}).get("sha256")
        if actual != expected:
            raise BuildFailure(f"source digest drift for {source_path}: expected {expected}, actual {actual}")

    fixed = artifact_digests(FIXED_ARTIFACTS)
    manifest_artifacts = manifest.get("artifacts", {})
    if set(manifest_artifacts) != set(ALL_ARTIFACT_NAMES):
        raise BuildFailure(
            f"manifest artifact set mismatch: expected {sorted(manifest_artifacts)!r}, required {sorted(ALL_ARTIFACT_NAMES)!r}"
        )
    for name, fixed_entry in fixed.items():
        expected = manifest_artifacts.get(name, {}).get("sha256")
        if fixed_entry["sha256"] != expected:
            raise BuildFailure(
                f"fixed artifact/manifest digest mismatch for {name}: expected {expected}, actual {fixed_entry['sha256']}"
            )
        fresh = fresh_facts["artifacts"][name]["sha256"]
        if fresh != fixed_entry["sha256"]:
            raise BuildFailure(
                f"component build is not reproducible for {name}: fixed {fixed_entry['sha256']}, fresh {fresh}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="intentionally regenerate fixed artifacts in component/artifacts")
    mode.add_argument("--check", action="store_true", help="rebuild in a temporary directory and compare with fixed artifacts (default)")
    parser.add_argument("--evidence-output", type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()

    write_mode = args.write
    evidence = EvidenceLog(
        "z3-component-write" if write_mode else "z3-component-check",
        repo_root=REPO_ROOT,
        metadata={"mode": "write" if write_mode else "check", "components": [spec.key for spec in COMPONENT_SPECS]},
    )
    try:
        if write_mode:
            facts = build_into(FIXED_ARTIFACTS, evidence)
            write_manifest(FIXED_ARTIFACTS, facts)
            evidence.event("component-artifacts-written", directory=str(FIXED_ARTIFACTS), components=[spec.key for spec in COMPONENT_SPECS])
        else:
            with tempfile.TemporaryDirectory(prefix="v26-z3-component-check-") as td:
                fresh_dir = Path(td)
                facts = build_into(fresh_dir, evidence)
                check_against_fixed(facts)
            evidence.event("component-artifacts-check-passed", directory=str(FIXED_ARTIFACTS), components=[spec.key for spec in COMPONENT_SPECS])
    except (BuildFailure, ToolchainError) as exc:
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
