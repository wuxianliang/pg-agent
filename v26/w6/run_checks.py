#!/usr/bin/env python3
"""Coordinator-owned W6 narrow layers and one-shot P4 gate.

Layer invocations are deliberately non-authoritative and never write summary or
handoff.  The unqualified invocation is the only authoritative gate entrypoint.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
import tomllib

from harness.common import ROOT, HarnessError, canonical_json_bytes, canonical_sha256, clean_env, load_json, pretty_json_text, repo_relative, scan_secrets, sha256_file, write_text_if_changed
from harness.comparator import evaluate_matrix
from harness.evidence import (
    CASE_STATE_COUNT,
    COMPARATOR_CELL_COUNT,
    CONTROL_GLOBAL_CELL_IDS,
    EVIDENCE_RECORD_COUNT,
    EVIDENCE_SCHEMA_PATH,
    HANDOFF_SCHEMA_PATH,
    SUMMARY_SCHEMA_PATH,
    TRAP_COMPARISON_BASIS,
    TRAP_EXPECTED_FACTS,
    EvidenceWriter,
    abi_xp_oracle,
    build_evidence_plan,
    build_handoff,
    build_summary,
    load_missing_measurements,
    reconcile_w6_accounting,
    validate_with_schema,
)
from harness.identity import IDENTITIES_PATH, FIXTURE_MANIFEST_PATH, derive_fixture_identities
from harness.identity_driver import verify_identities
from harness.matrix import run_primary_matrix, validate_matrix_job

W6 = ROOT / "v26" / "w6"
REGISTRY = ROOT / "v26" / "w6" / "registry.json"
PLAN = ROOT / "docs" / "plans" / "v26-w6-multilang-body-plan-2026-12-06.md"
LAYERS = ("preflight", "oracle", "build", "abi", "corpus", "integrate")
PROCESS_ENV = clean_env()
PROCESS_ENV.update({
    "PATH": "/opt/homebrew/bin:" + PROCESS_ENV.get("PATH", "/usr/bin:/bin"),
    "CARGO_NET_OFFLINE": "true",
    "RUSTUP_AUTO_INSTALL": "0",
    "RUSTUP_TOOLCHAIN": "1.96.0",
    "UV_OFFLINE": "1",
    "UV_PYTHON_DOWNLOADS": "never",
})


def require(condition: bool, message: str) -> None:
    if not condition:
        raise HarnessError(message)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scrubbed(value: Any) -> Any:
    from harness.common import scrub_absolute_paths
    return scrub_absolute_paths(value)


def command(argv: list[str], *, cwd: Path = ROOT, timeout: int = 300) -> dict[str, Any]:
    started = time.monotonic()
    try:
        done = subprocess.run(argv, cwd=cwd, env=PROCESS_ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        code = done.returncode
        stdout = done.stdout
        stderr = done.stderr
    except FileNotFoundError as exc:
        code, stdout, stderr = 127, b"", str(exc).encode()
    except subprocess.TimeoutExpired as exc:
        code = 124
        stdout = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or b"")
        stderr = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or b"").encode()
    record = {
        "argv": argv,
        "cwd": repo_relative(cwd),
        "exit_code": code,
        "duration_ms": round((time.monotonic() - started) * 1000, 3),
        "stdout_sha256": hashlib.sha256(stdout).hexdigest(),
        "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
        "stdout_preview": stdout[:800].decode("utf-8", errors="replace"),
        "stderr_preview": stderr[:800].decode("utf-8", errors="replace"),
    }
    require(code == 0, f"command failed ({code}): {' '.join(argv)}; see {record['stderr_preview']}")
    return record


def write_narrow_log(layer: str, run_id: str, checks: list[dict[str, Any]], facts: dict[str, Any]) -> Path:
    path = W6 / "narrow" / run_id / f"{layer}.json"
    payload = {
        "schema_version": "w6-narrow-layer-v1",
        "layer": layer,
        "run_id": run_id,
        "authoritative_gate": False,
        "result": "pass",
        "checks": checks,
        "facts": facts,
        "boundary_text": "narrow validation only; no summary/handoff and no production approval",
    }
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(pretty_json_text(scrubbed(payload)))
    os.chmod(path, 0o600)
    return path


def preflight() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks = []
    commands = {}
    for name, argv in (
        ("uv", ["/opt/homebrew/bin/uv", "--version"]),
        ("clang", ["/opt/homebrew/opt/llvm/bin/clang", "--version"]),
        ("clang++", ["/opt/homebrew/opt/llvm/bin/clang++", "--version"]),
        ("wasm-ld", ["/opt/homebrew/bin/wasm-ld", "--version"]),
        ("wasm-tools", ["/opt/homebrew/bin/wasm-tools", "--version"]),
        ("rust-targets", ["rustup", "target", "list", "--installed", "--toolchain", "1.96.0"]),
        ("swift", ["swift", "--version"]),
    ):
        rec = command(argv, timeout=30)
        checks.append(rec)
        commands[name] = rec
    require("0.11.26" in commands["uv"]["stdout_preview"], "locked Homebrew uv 0.11.26 required")
    for name in ("clang", "clang++", "wasm-ld"):
        require("23.1.6" in commands[name]["stdout_preview"], f"unexpected {name} version")
    require("1.263.0" in commands["wasm-tools"]["stdout_preview"], "wasm-tools 1.263 required")
    require("wasm32" not in commands["rust-targets"]["stdout_preview"], "recorded Rust host-only target state changed")
    swift_blocker = not Path("/tmp/swift-oss-6.3.2/usr/bin/swiftc").exists()
    require(swift_blocker, "required Swift blocker fact absent")
    parser = Path.home() / ".cargo/registry/src/rsproxy.cn-e3de039b2554c837/wasmparser-0.246.2/src/readers/component/canonicals.rs"
    require(parser.is_file(), "wasmparser 0.246.2 offline source cache absent")
    with (ROOT / "v26/w6/host/Cargo.lock").open("rb") as handle:
        lock = tomllib.load(handle)
    versions = {p["name"]: p["version"] for p in lock["package"]}
    require(versions.get("wasmtime") == "44.0.0", "wasmtime pin mismatch")
    require(versions.get("wasmparser") == "0.246.2", "wasmparser pin mismatch")
    facts = {
        "tools": {name: {"exit": rec["exit_code"], "version_preview": rec["stdout_preview"]} for name, rec in commands.items()},
        "runtime_features": json.loads(subprocess.run([str(ROOT / "v26/w6/host/target/debug/w6_host"), "runtime-features"], cwd=ROOT, env=PROCESS_ENV, stdout=subprocess.PIPE, check=True).stdout),
        "simd_artifacts": {},
        "rust_wasm32_absent": True,
        "swift_oss_compiler_absent": True,
        "swift_not_evaluated_as_available": True,
        "offline_environment": {k: PROCESS_ENV[k] for k in ("CARGO_NET_OFFLINE", "RUSTUP_AUTO_INSTALL", "UV_OFFLINE", "UV_PYTHON_DOWNLOADS")},
        "network_or_install_performed": False,
        "contract_wit_sha256": sha256_file(ROOT / "v26/contracts/wit/fiber.wit"),
        "plan_sha256": sha256_file(PLAN),
        "registry_sha256": sha256_file(REGISTRY),
        "parser_cache": "wasmparser-0.246.2 component API present",
        "uv_lock_is_not_modified_by_this_runner": True,
    }
    features = facts["runtime_features"]
    require(features["resolved_features"]["wasm_simd"] is True, "current gate engine lacks required SIMD128")
    require(features["host"]["arch"] == "aarch64" and features["host"]["cpu_brand"] == "Apple M2", "unexpected current SIMD qualification host tuple")
    require(features["host"]["arm_adv_simd"] == 1 and features["host"]["neon"] == 1, "current host lacks measured AdvSIMD/NEON")
    for lang in ("c17", "cpp20"):
        component = ROOT / f"v26/w6/artifacts/positive/{lang}/{lang}.component.wasm"
        instruction = json.loads(subprocess.run([str(ROOT / "v26/w6/host/target/debug/w6_host"), "artifact-features", "--component", str(component)], cwd=ROOT, env=PROCESS_ENV, stdout=subprocess.PIPE, check=True).stdout)
        require(instruction["requires_fixed_simd128"] is True, f"{lang} optimized artifact lacks intended SIMD qualification")
        require(instruction["requires_relaxed_simd"] is False and instruction["contains_float_operations"] is False, f"{lang} optimized artifact uses forbidden relaxed/float instructions")
        facts["simd_artifacts"][lang] = instruction
    facts["simd_qualification"] = {"current_host_only": True, "scalar_differential_covered_by_cargo_tests": True, "simd_disabled_rejection_covered_by_cargo_tests": True, "cranelift_selected_isa": "not_measured"}
    return checks, facts


def oracle_layer() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks = [command(["/opt/homebrew/bin/uv", "run", "--frozen", "python", "v26/w6/oracle/oracle.py", "self-test"], timeout=60)]
    checks.append(command(["/opt/homebrew/bin/uv", "run", "--frozen", "python", "v26/w6/corpus/gen_corpus.py", "--check"], timeout=120))
    checks.append(command(["/opt/homebrew/bin/uv", "run", "--frozen", "python", "v26/w6/abi_negatives/verify_determinism.py"], timeout=300))
    registry = load_json(REGISTRY)
    corpus = load_json(ROOT / "v26/w6/corpus/manifest.json")
    require(len(corpus["cases"]) == len(registry["corpus"]["cases"]) == 19, "frozen corpus case count mismatch")
    require(len(registry["cell_requiredness"]) == 61, "registry exact cell inventory changed")
    verify = command(["/opt/homebrew/bin/uv", "run", "--frozen", "python", "-m", "v26.w6.harness.identity_driver", "verify"], timeout=120)
    checks.append(verify)
    return checks, {"corpus_cases": 19, "registry_cells": 61, "identity_records": verify_identities()["verified_count"], "oracle_independent_of_guest_output": True}


def build_layer() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest = load_json(ROOT / "v26/w6/fixtures/build-manifest.json")
    repro = load_json(ROOT / "v26/w6/artifacts/positive/reproducibility.json")
    xbuild = load_json(ROOT / "v26/w6/artifacts/positive/xbuild/xbuild-evidence.json")
    audit = load_json(ROOT / "v26/w6/artifacts/positive/import-and-shape-audit.json")
    checks = []
    for lang in ("c17", "cpp20"):
        comp = ROOT / f"v26/w6/artifacts/positive/{lang}/{lang}.component.wasm"
        checks.append(command(["/opt/homebrew/bin/wasm-tools", "validate", str(comp)], timeout=30))
        wit = (ROOT / f"v26/w6/artifacts/positive/{lang}/{lang}.component-wit.txt").read_text()
        require("export step: func(input: list<u8>) -> result<list<u8>, string>;" in wit, f"shared ABI shape mismatch in {lang}")
        require(repro["frontends"][lang]["component"]["byte_equal"] is True, f"{lang} component is not reproducible")
    require(audit["all_audits_satisfied"] is True, "positive import/core ABI audit failed")
    require(manifest["allow_undefined_used"] is False, "allow-undefined was used")
    require(manifest["arena_realloc_contract"]["canonical_realloc_entered_before_step"] is True, "realloc trap construction not recorded")
    for key, value in xbuild.items():
        if isinstance(value, dict) and "satisfied" in value:
            require(value["satisfied"] is True, f"cross-frontend construct control failed: {key}")
    return checks, {"c17_component_sha256": sha256_file(ROOT / "v26/w6/artifacts/positive/c17/c17.component.wasm"), "cpp20_component_sha256": sha256_file(ROOT / "v26/w6/artifacts/positive/cpp20/cpp20.component.wasm"), "reproducible": True, "xbuild_controls": True, "cwasm_digest_note": "cwasm validated by Lane D host identities; not supplied by Lane A"}


def host_unit() -> list[dict[str, Any]]:
    rec = command(["cargo", "test", "--offline"], cwd=ROOT / "v26/w6/host", timeout=600)
    return [rec]


def execute_matrix() -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    result = run_primary_matrix(timeout=600)
    command_record = result.pop("_lane_d_command")
    cells = evaluate_matrix(result)
    registry = load_json(REGISTRY)
    require({c["cell_id"] for c in cells} == set(registry["cell_requiredness"]), "matrix emitted wrong cell inventory")
    return result, cells, [command_record]


def map_evidence(run_id: str, result: dict[str, Any], cells: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    registry = load_json(REGISTRY)
    identities = {r["fixture_id"]: r for r in load_json(ROOT / IDENTITIES_PATH)["records"]}
    plan = build_evidence_plan(run_id, registry, identities, result["entries"], cells)
    reconcile_w6_accounting(cells, plan["case_states"], plan["evidence_keys"])
    writer = EvidenceWriter(W6 / "evidence" / run_id, allow_coordinator_paths=True)
    digests: dict[str, str] = {}
    for record in plan["records"]:
        receipt = writer.write_json(record["filename"], record["evidence"], schema_path=EVIDENCE_SCHEMA_PATH)
        digests[record["key"]] = receipt["sha256"]
    accounting = reconcile_w6_accounting(cells, plan["case_states"], digests)
    return plan["case_states"], digests, accounting


def handoff_parts(result: dict[str, Any], cells: list[dict[str, Any]]) -> dict[str, Any]:
    registry = load_json(REGISTRY)
    engine = result["engine"]
    positives = []
    for lang in ("c17", "cpp20"):
        record = next(r for r in load_json(ROOT / IDENTITIES_PATH)["records"] if r["fixture_id"] == f"{lang}-positive")
        positives.append({"fixture_id": record["fixture_id"], "source_language": lang, "frontend": record["frontend"], "component_sha256": record["component_sha256"], "cwasm_digest": record["cwasm_digest"], "source_digest": record["source_digest"], "artifact_digest": record["artifact_digest"], "descriptor_digest": record["descriptor_digest"]})
    return {
        "positive_artifacts": positives,
        "engine_coordinates": engine,
        "corpus_coordinates": {"case_count": 19, "manifest_sha256": sha256_file(ROOT / "v26/w6/corpus/manifest.json"), "matrix_entry_count": len(result["entries"])},
        "supported_spike_invariants": [
            "C17 and C++20 source bodies share pgagent:fiber@0.1.0 zero-import step result ABI and execute in one wasmtime Engine instance",
            "actual byte/core/component ABI rejects legacy names, unknown exports, wrong types and async shapes before guest entry",
            "both frontends match the independent exact corpus oracle; semantic-negative control is detected",
        ],
        "open_spike_gaps": list(registry["preauthorized_missing"]),
    }


def authoritative_gate() -> dict[str, Any]:
    run_id = f"w6-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"
    log: list[dict[str, Any]] = []
    facts: dict[str, Any] = {}
    # Evaluate the preflight once for the authoritative run.
    p_checks, p_facts = preflight()
    facts["preflight"] = p_facts
    log.extend(p_checks)
    o_checks, o_facts = oracle_layer()
    log.extend(o_checks)
    facts["oracle"] = o_facts
    b_checks, b_facts = build_layer()
    log.extend(b_checks)
    facts["build"] = b_facts
    log.extend(host_unit())
    facts["host_unit"] = "cargo test --offline exit 0"
    result, cells, matrix_commands = execute_matrix()
    log.extend(matrix_commands)
    case_states, digests, accounting = map_evidence(run_id, result, cells)
    summary = build_summary(run_id=run_id, case_states=case_states, cells=cells, evidence_sha256=digests, missing_measurements=load_missing_measurements())
    writer = EvidenceWriter(W6 / "evidence" / run_id, allow_coordinator_paths=True)
    writer.write_json("summary.json", summary, schema_path=SUMMARY_SCHEMA_PATH)
    facts["matrix"] = {"entry_count": len(result["entries"]), "cell_count": len(cells), "engine": result["engine"]}
    facts["accounting"] = accounting
    facts["comparator_cell_states"] = accounting["comparator_cell_states"]
    facts["case_states"] = case_states
    facts["summary_result"] = summary["result"]
    log_path = W6 / "evidence" / run_id / "harness-log.json"
    log_payload = {"schema_version": "w6-harness-log-v1", "run_id": run_id, "commands": log, "facts": facts, "authorization_boundary": "spike_only_not_production"}
    with log_path.open("x", encoding="utf-8") as handle:
        handle.write(pretty_json_text(scrubbed(log_payload)))
    os.chmod(log_path, 0o600)
    if summary["result"] == "pass_green_spike_only":
        parts = handoff_parts(result, cells)
        handoff = build_handoff(run_id=run_id, summary=summary, **parts)
        handoff_writer = EvidenceWriter(W6 / "handoff", allow_coordinator_paths=True)
        handoff_writer.write_json("w6-to-w7.json", handoff, schema_path=HANDOFF_SCHEMA_PATH)
    return {"run_id": run_id, "result": summary["result"], "summary": summary, "entry_count": len(result["entries"]), "cell_count": len(cells)}


def narrow(layer: str) -> None:
    run_id = f"w6-narrow-{layer}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"
    if layer == "preflight":
        checks, facts = preflight()
    elif layer == "oracle":
        checks, facts = oracle_layer()
    elif layer == "build":
        checks, facts = build_layer()
    elif layer in ("abi", "corpus"):
        result, cells, commands = execute_matrix()
        checks = commands
        relevant = cells if layer == "abi" else [c for c in cells if c["cell_id"].startswith("W6-CORPUS-") or c["cell_id"] == "W6-SEM-01"]
        if layer == "abi":
            relevant = [c for c in relevant if c["cell_id"].startswith("W6-ABI-") or c["cell_id"].startswith("W6-CTL-")]
        facts = {"matrix_entry_count": len(result["entries"]), "relevant_cell_count": len(relevant), "unexpected_missing": [c["cell_id"] for c in relevant if c["state"] == "missing"], "fail_cells": [c["cell_id"] for c in relevant if c["state"] == "fail"], "engine": result["engine"]}
        require(not facts["unexpected_missing"] and not facts["fail_cells"], f"narrow {layer} has missing/fail cells: {facts}")
    elif layer == "integrate":
        checks = []
        facts = dry_integration()
    else:
        raise HarnessError(f"unknown layer {layer}")
    write_narrow_log(layer, run_id, checks, facts)
    print(f"LAYER PASS {layer}")


def _dry_digest(label: str) -> str:
    return hashlib.sha256(("v26-w6-dry-integration:" + label).encode("utf-8")).hexdigest()


def _dry_call(kind: str = "not_called", **updates: Any) -> dict[str, Any]:
    call = {
        "kind": kind,
        "output_sha256": None,
        "output_len": None,
        "output_bytes_ref": None,
        "error_sha256": None,
        "trap_variant": None,
        "fuel_consumed": 0,
        "canonical_realloc_entered": None,
        "step_entered": None,
    }
    call.update(updates)
    return call


def _dry_identity(fixture_id: str, lang: str) -> dict[str, Any]:
    return {
        "fixture_id": fixture_id,
        "frontend": {
            "lang": lang,
            "driver": "clang" if lang == "c17" else "clang++",
            "driver_version": "dry-integration-synthetic",
            "flags_sha256": _dry_digest(f"flags-{fixture_id}"),
        },
        "artifact_digest": _dry_digest(f"artifact-{fixture_id}"),
        "source_digest": _dry_digest(f"source-{fixture_id}"),
        "descriptor_digest": _dry_digest(f"descriptor-{fixture_id}"),
        "component_sha256": _dry_digest(f"component-{fixture_id}"),
        "cwasm_digest": _dry_digest(f"cwasm-{fixture_id}"),
    }


def _dry_host_result(case_id: str, *, fixture_id: str, lang: str = "c17", call: dict[str, Any] | None = None, guest_entered: bool | None = None) -> dict[str, Any]:
    identity = _dry_identity(fixture_id, lang)
    actual_call = call if call is not None else _dry_call()
    entered = (actual_call.get("kind") in {"ok", "guest_err", "trap"}) if guest_entered is None else guest_entered
    return {
        "schema_version": "w6-host-result-v1",
        "case_id": case_id,
        "fixture_id": fixture_id,
        "frontend": dict(identity["frontend"]),
        "identity": {key: identity[key] for key in ("artifact_digest", "source_digest", "descriptor_digest", "component_sha256", "cwasm_digest")},
        "stage": {"name": "guest_call", "outcome": "accepted", "class": None, "observed_abi_sha256": None},
        "lifecycle": {
            "store_created": entered,
            "instance_created": entered,
            "deserialize_attempted": True,
            "step_export_bound": entered,
            "guest_entered": entered,
            "store_id": f"dry-store-{case_id}",
            "instance_id": f"dry-instance-{case_id}",
        },
        "call": actual_call,
    }


def _dry_cell(cell_id: str, state: str, expected: dict[str, Any], observed: dict[str, Any]) -> dict[str, Any]:
    return {"cell_id": cell_id, "state": state, "expected": expected, "observed": observed, "reason": "dry integration synthetic comparator fixture"}


def _dry_corpus_call(case: dict[str, Any], lang: str) -> dict[str, Any]:
    expected = case["expected"]
    kind = expected["kind"]
    if kind == "err":
        return _dry_call("guest_err", error_sha256=hashlib.sha256(expected["error_string"].encode("utf-8")).hexdigest())
    if kind == "trap":
        return _dry_call("trap", trap_variant="unreachable", canonical_realloc_entered=True, step_entered=False)
    return _dry_call("ok", output_sha256=expected["markers"][lang]["output_sha256"], output_len=expected["output_length_bytes"])


def _dry_production_fixture(registry: dict[str, Any]) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    cells: list[dict[str, Any]] = []
    for case in registry["abi_negative_matrix"]["cases"]:
        for direction in ("GH", "HG"):
            spec = case["directions"][direction]
            cid = spec["cell_id"]
            reference_only = spec.get("requiredness") == "reference-only-not-applicable"
            state = "not-applicable" if reference_only else "pass"
            expected = spec.get("expected") or spec.get("expected_when_constructible") or {"static_not_applicable_id": spec.get("static_not_applicable_id")}
            cells.append(_dry_cell(cid, state, expected, {"synthetic": True}))
            if not reference_only:
                entries.append(_dry_host_result(cid, fixture_id=f"dry-{cid}", call=_dry_call(), guest_entered=False))
    for case in registry["wrong_language_shape_matrix"]["cases"]:
        cid = case["cell_id"]
        cells.append(_dry_cell(cid, "pass", case.get("expected") or {"synthetic": True}, {"synthetic": True}))
        entries.append(_dry_host_result(cid, fixture_id=f"dry-{cid}", call=_dry_call(), guest_entered=False))
    for case in registry["corpus"]["cases"]:
        cid = case["cell_id"]
        observed = {
            "frontends": {
                lang: {"state": "pass", "observed": {"synthetic": True}, "reason": "dry aggregate trace"}
                for lang in ("c17", "cpp20")
            },
            "normalized_cross_language_payload_comparison": {"comparable": False, "basis": "dry-integration"},
        }
        cells.append(_dry_cell(cid, "pass", case["expected"], observed))
        for lang in ("c17", "cpp20"):
            entry_id = f"W6-CORPUS-{case['case_id']}-{lang}"
            entries.append(_dry_host_result(entry_id, fixture_id=f"dry-{lang}-positive", lang=lang, call=_dry_corpus_call(case, lang)))
    correct_c04 = next(case for case in registry["corpus"]["cases"] if case["case_id"] == "C04")["expected"]["markers"]["c17"]["output_sha256"]
    mutant_sha = _dry_digest("semantic-mutant-output")
    require(mutant_sha != correct_c04, "dry semantic mutant digest collided with correct C04 digest")
    semantic_id = registry["semantic_negative"]["case_id"]
    cells.append(_dry_cell(
        semantic_id,
        "pass",
        {"oracle_comparison": "mismatch", "corpus_case_id": "C04", "correct_c17_oracle_output_sha256": correct_c04},
        {"output_sha256": mutant_sha},
    ))
    entries.append(_dry_host_result(f"{semantic_id}-C04", fixture_id="dry-semantic-control", call=_dry_call("ok", output_sha256=mutant_sha, output_len=1), guest_entered=True))
    for control_id in CONTROL_GLOBAL_CELL_IDS:
        cells.append(_dry_cell(control_id, "pass", {"synthetic": True}, {"synthetic": True}))
    return {"entries": entries, "cells": cells, "semantic_mutant_sha256": mutant_sha}


def dry_integration() -> dict[str, Any]:
    registry = load_json(REGISTRY)
    job = load_json(ROOT / "v26/w6/harness/generated/w6-primary-matrix-job.json")
    errors = validate_matrix_job(job)
    require(not errors, f"primary matrix job invalid: {errors}")
    identities = load_json(ROOT / IDENTITIES_PATH)
    validate_with_schema(identities, "v26/w6/schemas/identities.schema.json")
    validate_with_schema(registry, "v26/w6/schemas/registry.schema.json")
    runtime_manifest = load_json(ROOT / "v26/w6/host/runtime-manifest.json")
    validate_with_schema(runtime_manifest, "v26/w6/schemas/runtime-manifest.schema.json")
    evidence_dir = W6 / "evidence"
    evidence_listing_before = sorted(p.name for p in evidence_dir.iterdir()) if evidence_dir.exists() else []
    summary = build_summary(run_id="w6-dry-integration-not-a-run", case_states={"dry": "fail-closed"}, cells=[], evidence_sha256={})
    validate_with_schema(summary, SUMMARY_SCHEMA_PATH)
    require(summary["result"] == "fail", "dry empty matrix did not fail closed")
    _, feature_facts = preflight()

    fixture = _dry_production_fixture(registry)
    entries = fixture["entries"]
    cells = fixture["cells"]
    require(len(entries) == EVIDENCE_RECORD_COUNT - 3, f"dry host-backed entry inventory mismatch: {len(entries)}")
    require(len(cells) == COMPARATOR_CELL_COUNT, f"dry comparator inventory mismatch: {len(cells)}")
    identity_records = {r["fixture_id"]: r for r in identities["records"]}
    planner_run_id = "w6-19000101T000000Z-0x0"
    plan = build_evidence_plan(planner_run_id, registry, {"baseline-wat-control": identity_records["baseline-wat-control"]}, entries, cells)
    records = plan["records"]
    record_by_key = {record["key"]: record for record in records}
    require(len(records) == EVIDENCE_RECORD_COUNT and len(set(plan["evidence_keys"])) == EVIDENCE_RECORD_COUNT, "dry planner did not produce exactly 75 unique evidence records")
    require(len(plan["case_states"]) == CASE_STATE_COUNT, "dry planner did not produce exactly 56 case-state keys")
    for record in records:
        validate_with_schema(record["evidence"], EVIDENCE_SCHEMA_PATH)

    c01_c17 = record_by_key["W6-CORPUS-C01-c17"]["evidence"]
    c01_cpp = record_by_key["W6-CORPUS-C01-cpp20"]["evidence"]
    require(c01_c17["oracle"] is not c01_cpp["oracle"] and c01_c17["cells"][0] is not c01_cpp["cells"][0], "dry corpus frontend oracle/cell objects are shared")
    require(c01_c17["oracle"]["expected_sha256"] != c01_cpp["oracle"]["expected_sha256"], "dry C01 frontend marker digests are not distinct")
    c00_case = next(case for case in registry["corpus"]["cases"] if case["case_id"] == "C00")
    c00_error_sha = hashlib.sha256(c00_case["expected"]["error_string"].encode("utf-8")).hexdigest()
    c00_oracle = record_by_key["W6-CORPUS-C00-c17"]["evidence"]["oracle"]
    require(c00_oracle["kind"] == "err" and c00_oracle["comparison_basis"] == "error_string_utf8_sha256" and c00_oracle["error_string"] == c00_case["expected"]["error_string"] and c00_oracle["error_string_sha256"] == c00_error_sha and c00_oracle["expected_sha256"] == c00_error_sha and c00_oracle["comparison"] == "exact", "dry C00 typed error oracle mismatch")
    require("expected_length_bytes" not in c00_oracle and "observed_length_bytes" not in c00_oracle, "dry C00 oracle has forbidden length fields")
    c17_oracle = record_by_key["W6-CORPUS-C17-c17"]["evidence"]["oracle"]
    require(c17_oracle["kind"] == "trap" and c17_oracle["comparison_basis"] == TRAP_COMPARISON_BASIS and c17_oracle["expected_facts"] == TRAP_EXPECTED_FACTS and c17_oracle["expected_sha256"] == canonical_sha256(TRAP_EXPECTED_FACTS) and c17_oracle["comparison"] == "exact", "dry C17 canonical trap oracle mismatch")
    semantic_oracle = record_by_key["W6-SEM-01"]["evidence"]["oracle"]
    require(semantic_oracle["expected_comparison"] == "mismatch" and semantic_oracle["comparison"] == "mismatch" and semantic_oracle["observed_sha256"] == fixture["semantic_mutant_sha256"], "dry semantic derived comparison mismatch")
    abi_xp_records = [record["evidence"] for record in records if record["key"].startswith("W6-ABI-")]
    require(len(abi_xp_records) == 36 and all(set(record["oracle"]) == {"case_id", "expected_sha256", "observed_sha256", "comparison"} and record["oracle"] == abi_xp_oracle() for record in abi_xp_records), "dry ABI/XP records do not use the exact null oracle shape")

    accounting = reconcile_w6_accounting(cells, plan["case_states"], plan["evidence_keys"])
    digest_map = {key: _dry_digest(f"evidence-{key}") for key in plan["evidence_keys"]}
    accounting_with_digests = reconcile_w6_accounting(cells, plan["case_states"], digest_map)
    require(accounting == accounting_with_digests, "dry digest-form reconciliation changed accounting")
    require(accounting["comparator_cells"] == COMPARATOR_CELL_COUNT and accounting["case_state_keys"] == CASE_STATE_COUNT and accounting["per_case_evidence_records"] == EVIDENCE_RECORD_COUNT, "dry accounting counts mismatch")
    production_summary = build_summary(run_id=planner_run_id, case_states=plan["case_states"], cells=cells, evidence_sha256=digest_map)
    validate_with_schema(production_summary, SUMMARY_SCHEMA_PATH)
    require(production_summary["result"] == "pass_green_spike_only", "dry production-shaped summary is not green")
    require(production_summary["control_global_cell_states"] == accounting["control_global_cell_states"], "dry summary control map differs from accounting")
    empty_evidence_summary = build_summary(run_id=planner_run_id, case_states=plan["case_states"], cells=cells, evidence_sha256={})
    for field in ("required_missing", "unexpected_missing", "preauthorized_missing", "cell_counts"):
        require(production_summary[field] == empty_evidence_summary[field], f"dry summary {field} depended on evidence-file presence")

    positive_artifacts = []
    for lang in ("c17", "cpp20"):
        record = identity_records[f"{lang}-positive"]
        positive_artifacts.append({"fixture_id": record["fixture_id"], "source_language": lang, "frontend": record["frontend"], "component_sha256": record["component_sha256"], "cwasm_digest": record["cwasm_digest"], "source_digest": record["source_digest"], "artifact_digest": record["artifact_digest"], "descriptor_digest": record["descriptor_digest"]})
    handoff_kwargs = {
        "positive_artifacts": positive_artifacts,
        "engine_coordinates": runtime_manifest["values"],
        "corpus_coordinates": {"case_count": 19, "manifest_sha256": sha256_file(ROOT / "v26/w6/corpus/manifest.json"), "matrix_entry_count": len(job["entries"])},
        "supported_spike_invariants": [],
        "open_spike_gaps": list(registry["preauthorized_missing"]),
    }
    handoff = build_handoff(run_id=planner_run_id, summary=production_summary, **handoff_kwargs)
    validate_with_schema(handoff, HANDOFF_SCHEMA_PATH)
    non_green_summary = dict(production_summary)
    non_green_summary["result"] = "fail"
    try:
        build_handoff(run_id=planner_run_id, summary=non_green_summary, **handoff_kwargs)
    except HarnessError:
        pass
    else:
        raise HarnessError("dry handoff builder accepted a non-green summary")

    reduced_entries = [entry for entry in entries if entry["case_id"] != "W6-CORPUS-C01-c17"]
    try:
        build_evidence_plan(planner_run_id, registry, {"baseline-wat-control": identity_records["baseline-wat-control"]}, reduced_entries, cells)
    except HarnessError:
        pass
    else:
        raise HarnessError("dry planner accepted a missing required corpus frontend entry")
    evidence_listing_after = sorted(p.name for p in evidence_dir.iterdir()) if evidence_dir.exists() else []
    require(evidence_listing_after == evidence_listing_before, "dry integration changed the authoritative evidence directory inventory")

    return {
        "matrix_entries": len(job["entries"]),
        "registry_cells": len(registry["cell_requiredness"]),
        "identity_records": len(identities["records"]),
        "schemas_validated": ["identities", "registry", "runtime-manifest", "summary", "evidence-case", "handoff"],
        "no_evidence_written": True,
        "no_handoff_written": True,
        "summary_fails_closed": True,
        "preauthorized_missing_emission": summary["preauthorized_missing"],
        "runtime_features": feature_facts["runtime_features"],
        "simd_artifacts": feature_facts["simd_artifacts"],
        "production_planner_validation": {
            "records_schema_validated": len(records),
            "unique_evidence_keys": len(set(plan["evidence_keys"])),
            "case_state_keys": len(plan["case_states"]),
            "comparator_cells": len(cells),
            "accounting_counts": {"comparator_cells": accounting["comparator_cells"], "case_state_keys": accounting["case_state_keys"], "per_case_evidence_records": accounting["per_case_evidence_records"]},
            "fresh_frontend_oracles": True,
            "c00_typed_error_exact": True,
            "c17_trap_facts_exact": True,
            "semantic_derived_comparison": semantic_oracle["comparison"],
            "abi_xp_null_oracle_records": len(abi_xp_records),
            "missing_corpus_frontend_entry_raises_before_writer": True,
            "handoff_validated_and_discarded": True,
            "non_green_handoff_raises": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--layer", choices=LAYERS)
    args = parser.parse_args()
    if args.layer:
        narrow(args.layer)
        return 0
    result = authoritative_gate()
    print(json.dumps({k: v for k, v in result.items() if k != "summary"}, sort_keys=True))
    print(f"RESULT {'PASS' if result['result'] == 'pass_green_spike_only' else 'FAIL'}")
    return 0 if result["result"] == "pass_green_spike_only" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"W6 coordinator error: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
