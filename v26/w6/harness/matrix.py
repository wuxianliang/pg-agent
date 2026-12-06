"""Lane D host-matrix job generation and read-only host client.

The primary matrix is always executed by one `w6_host matrix` process.  This
module only generates job JSON and invokes the existing Lane B binary; it never
modifies host code or treats a narrow smoke run as the authoritative gate.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
from typing import Any

from .common import ROOT, HarnessError, clean_env, load_json, pretty_json_text, sha256_bytes, sha256_file, write_text_if_changed
from .identity import EXPECTED_ABI_PATH, IDENTITIES_PATH, FIXTURE_MANIFEST_PATH, V_CASES, XP_CASES
from .runtime import require_valid_matrix_engine

HOST_BINARY = "v26/w6/host/target/debug/w6_host"
PRIMARY_JOB_PATH = "v26/w6/harness/generated/w6-primary-matrix-job.json"
HG_MUTATION_DIR = "v26/w6/harness/generated/expected-abi"
REPRESENTABLE_HG_CASES = ["V01", "V03", "V04", "V05", "V06", "V07", "V08", "V09", "V10", "V11", "V13"]
REFERENCE_ONLY_HG_CASES = {"V02": "W6-NA-V02-HG", "V12": "W6-NA-V12-HG", "V14": "W6-NA-V14-HG"}
RAW_ONLY_CASES = {"V11", "V14"}
CORPUS_CASES = ["C00", "C01", "C02", "C03", "C04", "C05", "C06", "C07", "C08", "C09", "C10", "C11", "C12", "C13", "C14", "C15", "C16a", "C16b", "C17"]


def fixture_index(fixture_manifest: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    manifest = fixture_manifest or load_json(ROOT / FIXTURE_MANIFEST_PATH)
    return {row["fixture_id"]: row for row in manifest["fixtures"]}


def load_expected_abi() -> dict[str, Any]:
    return load_json(ROOT / EXPECTED_ABI_PATH)


def hg_mutation_specs() -> dict[str, dict[str, Any]]:
    """Exact one-variable host-expectation mutations for representable H→G cells."""
    return {
        "V01": {"op": "replace", "path": ["exports", 0, "name"], "value": "STEP", "variable": "export name STEP"},
        "V03": {"op": "replace", "path": ["exports", 0, "params", 0, "name"], "value": "data", "variable": "param name data"},
        "V04": {"op": "replace", "path": ["exports", 0, "params", 0, "type"], "value": "list<s8>", "variable": "param element list<s8>"},
        "V05": {"op": "append", "path": ["exports", 0, "params"], "value": {"name": "extra", "type": "u8"}, "variable": "second param extra:u8"},
        "V06": {"op": "replace", "path": ["exports", 0, "results", 0, "type"], "value": "result<list<u32>,string>", "variable": "ok type list<u32>"},
        "V07": {"op": "replace", "path": ["exports", 0, "results", 0, "type"], "value": "result<list<u8>,list<u8>>", "variable": "err type list<u8>"},
        "V08": {"op": "replace", "path": ["exports", 0, "results", 0, "type"], "value": "result<_,string>", "variable": "ok omitted"},
        "V09": {"op": "replace", "path": ["exports", 0, "results", 0, "type"], "value": "result<list<u8>>", "variable": "err omitted"},
        "V10": {"op": "replace", "path": ["exports", 0, "results", 0, "type"], "value": "list<u8>", "variable": "bare list<u8> result"},
        "V11": {"op": "replace", "path": ["exports", 0, "async"], "value": True, "variable": "async export expectation true"},
        "V13": {"op": "replace", "path": ["abi_version"], "value": "w2-pgagent-fiber-step-v1", "variable": "descriptor abi_version w2 shape"},
    }


def _container_get(value: Any, path: list[Any]) -> Any:
    current = value
    for part in path:
        current = current[part]
    return current


def apply_hg_mutation(base: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    mutated = copy.deepcopy(base)
    path = spec["path"]
    if spec["op"] == "replace":
        parent = _container_get(mutated, path[:-1]) if len(path) > 1 else mutated
        parent[path[-1]] = copy.deepcopy(spec["value"])
    elif spec["op"] == "append":
        target = _container_get(mutated, path)
        if not isinstance(target, list):
            raise HarnessError(f"append mutation path is not a list: {path}")
        target.append(copy.deepcopy(spec["value"]))
    else:
        raise HarnessError(f"unknown mutation op {spec['op']}")
    return mutated


def logical_json_diffs(base: Any, mutated: Any, path: str = "$") -> list[str]:
    """Count direct JSON edit sites; an added object/list item is one logical edit."""
    if type(base) is not type(mutated):
        return [path]
    if isinstance(base, dict):
        diffs: list[str] = []
        base_keys = set(base)
        mutated_keys = set(mutated)
        for key in sorted(base_keys - mutated_keys):
            diffs.append(f"{path}.{key}<removed>")
        for key in sorted(mutated_keys - base_keys):
            diffs.append(f"{path}.{key}<added>")
        for key in sorted(base_keys & mutated_keys):
            diffs.extend(logical_json_diffs(base[key], mutated[key], f"{path}.{key}"))
        return diffs
    if isinstance(base, list):
        diffs = []
        shared = min(len(base), len(mutated))
        for index in range(shared):
            diffs.extend(logical_json_diffs(base[index], mutated[index], f"{path}[{index}]"))
        for index in range(shared, len(base)):
            diffs.append(f"{path}[{index}]<removed>")
        for index in range(shared, len(mutated)):
            diffs.append(f"{path}[{index}]<added>")
        return diffs
    return [] if base == mutated else [path]


def generate_hg_expected_abi_files() -> dict[str, dict[str, Any]]:
    base = load_expected_abi()
    out_dir = ROOT / HG_MUTATION_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict[str, Any]] = {}
    for case_id, spec in hg_mutation_specs().items():
        mutated = apply_hg_mutation(base, spec)
        diffs = logical_json_diffs(base, mutated)
        if len(diffs) != 1:
            raise HarnessError(f"{case_id} H->G mutation is not exactly one logical JSON variable: {diffs}")
        rel = f"{HG_MUTATION_DIR}/{case_id.lower()}-hg.expected-abi.json"
        write_text_if_changed(ROOT / rel, pretty_json_text(mutated))
        results[case_id] = {
            "path": rel,
            "sha256": sha256_file(ROOT / rel),
            "variable": spec["variable"],
            "logical_diffs": diffs,
        }
    forbidden = sorted(set(V_CASES) - set(REPRESENTABLE_HG_CASES))
    results["_validation"] = {
        "representable_cases": REPRESENTABLE_HG_CASES,
        "reference_only_not_generated": forbidden,
        "reference_only_ids": REFERENCE_ONLY_HG_CASES,
        "exactly_one_variable_validated": True,
    }
    return results


def _entry_base(case_id: str, fixture: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "case_id": case_id,
        "fixture_id": fixture["fixture_id"],
        "descriptor_path": fixture["descriptor_path"],
        "component_path": fixture["component_path"],
    }
    if fixture.get("cwasm_path"):
        entry["cwasm_path"] = fixture["cwasm_path"]
        entry["mode"] = "cwasm"
    else:
        entry["mode"] = "raw"
    return entry


def corpus_entry_case_id(corpus_case_id: str, lang: str) -> str:
    return f"W6-CORPUS-{corpus_case_id}-{lang}"


def build_primary_matrix_job(fixture_manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    fixtures = fixture_index(fixture_manifest)
    entries: list[dict[str, Any]] = []

    # G→H validator mutants.  Raw mode is used only when no cwasm can exist for
    # parser-stage artifacts (V11/V14); it is never an execution mode.
    for case_id in V_CASES:
        fixture = fixtures[case_id]
        entry = _entry_base(f"W6-ABI-{case_id}-GH", fixture)
        entries.append(entry)

    # Wrong-language/provenance pair cases.  XP07/XP08 are valid artifacts and
    # receive a harmless empty input so lifecycle evidence reaches step binding.
    for case_id in XP_CASES:
        fixture = fixtures[case_id]
        entry = _entry_base(f"W6-ABI-{case_id}", fixture)
        if case_id in {"XP07", "XP08"}:
            entry["input_path"] = "v26/w6/corpus/inputs/C00.bin"
        entries.append(entry)

    # H→G: baseline artifact plus exactly-one-variable mutated ExpectedAbi.
    mutation_files = generate_hg_expected_abi_files()
    for case_id in REPRESENTABLE_HG_CASES:
        fixture = fixtures["baseline-wat-control"]
        entry = _entry_base(f"W6-ABI-{case_id}-HG", fixture)
        entry["expected_abi_path"] = mutation_files[case_id]["path"]
        entry["allow_host_expectation_mutation"] = True
        entries.append(entry)

    # Corpus: both positive frontends, same job/process, every frozen input.
    for corpus_case in CORPUS_CASES:
        for lang in ("c17", "cpp20"):
            fixture = fixtures[f"{lang}-positive"]
            entry = _entry_base(corpus_entry_case_id(corpus_case, lang), fixture)
            entry["input_path"] = f"v26/w6/corpus/inputs/{corpus_case}.bin"
            entries.append(entry)

    # Semantic-negative control: ABI-valid artifact, C04, must mismatch oracle.
    sem = _entry_base("W6-SEM-01-C04", fixtures["W6-SEM-01"])
    sem["input_path"] = "v26/w6/corpus/inputs/C04.bin"
    entries.append(sem)

    return {
        "schema_version": "w6-host-matrix-job-v1",
        "identities_path": IDENTITIES_PATH,
        "expected_abi_path": EXPECTED_ABI_PATH,
        "allow_test_only_raw_decode": True,
        "allow_host_expectation_mutation": False,
        "lane_d_notes": {
            "raw_mode_entries_exactly": sorted(RAW_ONLY_CASES),
            "raw_mode_role": "test-only parser-stage negative path for V11/V14 matrix entries; raw mode may be part of the narrow/authoritative matrix solely for those negative parser-stage classifications, but is never positive execution, never a substitute for the primary positive cwasm path, and never a production path",
            "raw_mode_never_instantiates": True,
            "reference_only_hg_not_executed": REFERENCE_ONLY_HG_CASES,
            "corpus_entry_case_id_format": "W6-CORPUS-<corpus-case-id>-<c17|cpp20>",
            "xp07_xp08_input": "C00 empty input; pass is inferred from lifecycle.step_export_bound, not language credit",
        },
        "entries": entries,
    }


def write_primary_matrix_job() -> dict[str, Any]:
    job = build_primary_matrix_job()
    write_text_if_changed(ROOT / PRIMARY_JOB_PATH, pretty_json_text(job))
    return {"path": PRIMARY_JOB_PATH, "sha256": sha256_file(ROOT / PRIMARY_JOB_PATH), "job": job}


def expected_primary_entry_case_ids() -> list[str]:
    ids = [f"W6-ABI-{case}-GH" for case in V_CASES]
    ids += [f"W6-ABI-{case}" for case in XP_CASES]
    ids += [f"W6-ABI-{case}-HG" for case in REPRESENTABLE_HG_CASES]
    ids += [corpus_entry_case_id(case, lang) for case in CORPUS_CASES for lang in ("c17", "cpp20")]
    ids += ["W6-SEM-01-C04"]
    return ids


def validate_matrix_job(job: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entries = job.get("entries", [])
    expected_ids = expected_primary_entry_case_ids()
    actual_ids = [str(entry.get("case_id")) for entry in entries]
    duplicate_ids = sorted({case_id for case_id in actual_ids if actual_ids.count(case_id) > 1})
    if job.get("schema_version") != "w6-host-matrix-job-v1":
        errors.append("matrix job schema_version mismatch")
    if duplicate_ids:
        errors.append(f"matrix duplicate entry case ids: {duplicate_ids}")
    if set(actual_ids) != set(expected_ids):
        errors.append("matrix entry case-id set mismatch: " + repr({"missing": sorted(set(expected_ids) - set(actual_ids)), "extra": sorted(set(actual_ids) - set(expected_ids))}))
    if len(entries) != len(expected_ids):
        errors.append(f"matrix entry count actual={len(entries)} expected={len(expected_ids)}")
    raw_cases = sorted(entry.get("case_id") for entry in entries if entry.get("mode") == "raw")
    if raw_cases != ["W6-ABI-V11-GH", "W6-ABI-V14-GH"]:
        errors.append(f"raw mode entries mismatch: {raw_cases}")
    for entry in entries:
        if entry.get("mode") == "raw" and "cwasm_path" in entry:
            errors.append(f"raw entry unexpectedly has cwasm_path: {entry.get('case_id')}")
        mutation_allowed = entry.get("allow_host_expectation_mutation") is True
        should_allow = str(entry.get("case_id", "")).endswith("-HG")
        if mutation_allowed != should_allow:
            errors.append(f"host expectation mutation flag mismatch on {entry.get('case_id')}")
    for xp in ("XP07", "XP08"):
        matches = [entry for entry in entries if entry.get("case_id") == f"W6-ABI-{xp}"]
        if len(matches) != 1 or matches[0].get("input_path") != "v26/w6/corpus/inputs/C00.bin" or matches[0].get("mode") != "cwasm":
            errors.append(f"{xp} intended cwasm/C00 matrix entry missing")
    for corpus_case in CORPUS_CASES:
        for lang in ("c17", "cpp20"):
            cid = corpus_entry_case_id(corpus_case, lang)
            if not any(entry.get("case_id") == cid and entry.get("input_path") == f"v26/w6/corpus/inputs/{corpus_case}.bin" for entry in entries):
                errors.append(f"corpus entry missing {cid}")
    forbidden_hg = [entry.get("case_id") for entry in entries if str(entry.get("case_id", "")).endswith("-HG") and not any(str(entry.get("case_id")) == f"W6-ABI-{case}-HG" for case in REPRESENTABLE_HG_CASES)]
    if forbidden_hg:
        errors.append(f"reference-only H->G cells were fake-executed: {forbidden_hg}")
    return errors


def run_matrix_job(job_path: str, *, timeout: int = 180) -> dict[str, Any]:
    host = ROOT / HOST_BINARY
    if not host.exists():
        raise HarnessError(f"host binary missing: {HOST_BINARY}")
    command = [HOST_BINARY, "matrix", "--job", job_path]
    done = subprocess.run(
        command,
        cwd=ROOT,
        env=clean_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    try:
        result = json.loads(done.stdout)
    except Exception as exc:
        raise HarnessError(f"host matrix did not emit JSON; exit={done.returncode}; stderr={done.stderr[:300]!r}") from exc
    result["_lane_d_command"] = {"argv": command, "exit_code": done.returncode, "stdout_sha256": sha256_bytes(done.stdout), "stderr_sha256": sha256_bytes(done.stderr)}
    result["_lane_d_stderr_preview"] = done.stderr[:500].decode("utf-8", errors="replace")
    if done.returncode != 0:
        raise HarnessError(f"host matrix exited {done.returncode}: {result.get('same_engine_primary_matrix_assertion')}")
    validate_single_engine_result(result)
    return result


def validate_single_engine_result(result: dict[str, Any]) -> None:
    """Require one Engine plus independently recomputed runtime digests and fresh lifecycle uniqueness."""
    require_valid_matrix_engine(result)


def run_primary_matrix(*, timeout: int = 300) -> dict[str, Any]:
    job_info = write_primary_matrix_job()
    result = run_matrix_job(str(job_info["path"]), timeout=timeout)
    result["_lane_d_primary_job"] = {"path": job_info["path"], "sha256": job_info["sha256"]}
    return result


def build_smoke_matrix_job() -> dict[str, Any]:
    """Small non-authoritative Lane D smoke job; this is never the primary matrix."""
    fixtures = fixture_index()
    generate_hg_expected_abi_files()
    entries = []
    positive = _entry_base("SMOKE-C17-INSPECT", fixtures["c17-positive"])
    entries.append(positive)
    for xp in ("XP07", "XP08"):
        entry = _entry_base(f"SMOKE-{xp}-BIND", fixtures[xp])
        entry["input_path"] = "v26/w6/corpus/inputs/C00.bin"
        entries.append(entry)
    v10 = _entry_base("SMOKE-V10-GH", fixtures["V10"])
    entries.append(v10)
    v11 = _entry_base("SMOKE-V11-RAW", fixtures["V11"])
    entries.append(v11)
    hg = _entry_base("SMOKE-V13-HG", fixtures["baseline-wat-control"])
    hg["expected_abi_path"] = f"{HG_MUTATION_DIR}/v13-hg.expected-abi.json"
    hg["allow_host_expectation_mutation"] = True
    entries.append(hg)
    for lang in ("c17", "cpp20"):
        corpus = _entry_base(f"SMOKE-CORPUS-C01-{lang}", fixtures[f"{lang}-positive"])
        corpus["input_path"] = "v26/w6/corpus/inputs/C01.bin"
        entries.append(corpus)
    return {
        "schema_version": "w6-host-matrix-job-v1",
        "identities_path": IDENTITIES_PATH,
        "expected_abi_path": EXPECTED_ABI_PATH,
        "allow_test_only_raw_decode": True,
        "allow_host_expectation_mutation": False,
        "lane_d_notes": {"narrow_smoke_only": True, "not_primary_matrix": True},
        "entries": entries,
    }


def write_smoke_matrix_job() -> dict[str, Any]:
    rel = "v26/w6/harness/generated/w6-lane-d-smoke-matrix-job.json"
    job = build_smoke_matrix_job()
    write_text_if_changed(ROOT / rel, pretty_json_text(job))
    return {"path": rel, "sha256": sha256_file(ROOT / rel), "job": job}
