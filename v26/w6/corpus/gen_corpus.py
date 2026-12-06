#!/usr/bin/env python3
"""Deterministic generator/checker for the frozen v26 W6 corpus.

The generator is stdlib-only.  Input constructors come mechanically from the
frozen registry; expected bytes are derived only through the independent
oracle implementation in v26/w6/oracle/oracle.py.  No guest output is read.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "w6-corpus-manifest-v1"
EXPECTED_CASE_COUNT = 19
GENERATOR_VERSION = "lane-c-deterministic-v1"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_oracle():
    oracle_path = Path(__file__).resolve().parent.parent / "oracle" / "oracle.py"
    spec = importlib.util.spec_from_file_location("w6_independent_oracle", oracle_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load independent oracle at {oracle_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def stream(seed: str, length: int) -> bytes:
    """SHA-256 counter mode: SHA256(seed || u32be(counter)) from counter 0."""
    seed_bytes = seed.encode("utf-8")
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(seed_bytes + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:length])


def construct_input(constructor: dict[str, Any]) -> bytes:
    kind = constructor.get("type")
    if kind == "empty":
        return b""
    if kind == "hex":
        return bytes.fromhex(constructor["hex"])
    if kind in {"ascii", "utf8"}:
        data = constructor["text"].encode("utf-8")
        if kind == "ascii":
            data.decode("ascii")
        return data
    if kind == "repeat":
        byte = int(constructor["byte_hex"], 16)
        return bytes([byte]) * int(constructor["count"])
    if kind == "stream":
        return stream(constructor["seed"], int(constructor["length"]))
    if kind == "concatenate_format_until_length_then_truncate":
        exact_length = int(constructor["exact_length"])
        minimum = int(constructor["minimum_length_before_truncate"])
        fmt = constructor["format"]
        if exact_length != minimum:
            raise ValueError("constructor exact_length and minimum_length_before_truncate differ")
        out = bytearray()
        index = 0
        while len(out) < minimum:
            out.extend((fmt % index).encode("ascii"))
            index += 1
        return bytes(out[:exact_length])
    raise ValueError(f"unknown corpus constructor type {kind!r}")


def expected_relpaths(case_id: str) -> dict[str, str]:
    return {
        "input": f"inputs/{case_id}.bin",
        "c17": f"expected/{case_id}.c17.bin",
        "cpp20": f"expected/{case_id}.cpp20.bin",
    }


def generate_in_memory(registry_path: Path) -> tuple[dict[str, Any], dict[str, bytes], list[dict[str, Any]]]:
    oracle = load_oracle()
    registry_bytes = registry_path.read_bytes()
    registry = json.loads(registry_bytes.decode("utf-8"))
    cases = registry.get("corpus", {}).get("cases", [])
    if len(cases) != EXPECTED_CASE_COUNT:
        raise ValueError(f"frozen registry must contain exactly {EXPECTED_CASE_COUNT} corpus cases, observed {len(cases)}")

    files: dict[str, bytes] = {}
    manifest_cases: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []

    for case in cases:
        case_id = case["case_id"]
        data = construct_input(case["constructor"])
        paths = expected_relpaths(case_id)
        files[paths["input"]] = data
        input_sha = sha256_hex(data)

        entry: dict[str, Any] = {
            "case_id": case_id,
            "cell_id": case.get("cell_id"),
            "constructor": case.get("constructor"),
            "input": {
                "path": paths["input"],
                "length_bytes": len(data),
                "sha256": input_sha,
            },
            "expected": {
                "kind": case.get("expected", {}).get("kind"),
                "derivation": "independent oracle from plan prose; no guest output read",
            },
        }

        registry_expected = case.get("expected", {})
        case_conflicts: list[str] = []
        if len(data) != case.get("input_length_bytes"):
            case_conflicts.append("input_length_bytes")
        if input_sha != case.get("input_sha256"):
            case_conflicts.append("input_sha256")

        if registry_expected.get("kind") == "err":
            evaluation = oracle.evaluate_bytes(data, "c17")
            if evaluation.kind != "err" or evaluation.error_string != registry_expected.get("error_string"):
                case_conflicts.append("error_expectation")
            entry["expected"].update(
                {
                    "error_string": registry_expected.get("error_string"),
                    "output_files": [],
                    "output_file_absence_rule": "err cases have no expected/*.bin output bytes",
                }
            )
        elif registry_expected.get("kind") == "trap":
            evaluation = oracle.evaluate_bytes(data, "c17")
            trap_checks = (
                evaluation.kind == "trap",
                evaluation.trap_variant == registry_expected.get("trap_variant"),
                evaluation.canonical_realloc_entered == registry_expected.get("canonical_realloc_entered"),
                evaluation.step_entered == registry_expected.get("step_entered"),
            )
            if not all(trap_checks):
                case_conflicts.append("trap_expectation")
            entry["expected"].update(
                {
                    "trap_variant": registry_expected.get("trap_variant"),
                    "canonical_realloc_entered": registry_expected.get("canonical_realloc_entered"),
                    "step_entered": registry_expected.get("step_entered"),
                    "must_not_be_classified_as": registry_expected.get("must_not_be_classified_as"),
                    "output_files": [],
                    "output_file_absence_rule": "trap cases have no expected/*.bin output bytes because the typed ABI does not return",
                }
            )
        elif registry_expected.get("kind") == "ok":
            outputs: dict[str, Any] = {}
            for frontend in ("c17", "cpp20"):
                evaluation = oracle.evaluate_bytes(data, frontend)
                if evaluation.kind != "ok" or evaluation.output is None:
                    case_conflicts.append(f"{frontend}.kind")
                    continue
                expected_bytes = evaluation.output
                rel = paths[frontend]
                files[rel] = expected_bytes
                digest = sha256_hex(expected_bytes)
                registry_marker = registry_expected.get("markers", {}).get(frontend, {})
                if evaluation.lines != registry_expected.get("lines"):
                    case_conflicts.append("lines")
                if evaluation.total != registry_expected.get("total"):
                    case_conflicts.append("total")
                if evaluation.max != registry_expected.get("max"):
                    case_conflicts.append("max")
                if len(expected_bytes) != registry_expected.get("output_length_bytes"):
                    case_conflicts.append("output_length_bytes")
                if oracle.MARKER_HEX[frontend] != registry_marker.get("marker_hex"):
                    case_conflicts.append(f"{frontend}.marker_hex")
                if digest != registry_marker.get("output_sha256"):
                    case_conflicts.append(f"{frontend}.output_sha256")
                outputs[frontend] = {
                    "path": rel,
                    "marker_hex": oracle.MARKER_HEX[frontend],
                    "length_bytes": len(expected_bytes),
                    "sha256": digest,
                }
            entry["expected"].update(
                {
                    "lines": registry_expected.get("lines"),
                    "total": registry_expected.get("total"),
                    "max": registry_expected.get("max"),
                    "output_length_bytes": registry_expected.get("output_length_bytes"),
                    "markers": outputs,
                    "output_files": [outputs["c17"]["path"], outputs["cpp20"]["path"]],
                }
            )
        else:
            case_conflicts.append("unknown expected.kind")

        if case_conflicts:
            conflicts.append({"case_id": case_id, "fields": sorted(set(case_conflicts))})
        manifest_cases.append(entry)

    c16a = next((c for c in manifest_cases if c["case_id"] == "C16a"), None)
    c16b = next((c for c in manifest_cases if c["case_id"] == "C16b"), None)
    c16_outputs_differ = bool(
        c16a
        and c16b
        and c16a["expected"].get("markers", {}).get("c17", {}).get("sha256")
        != c16b["expected"].get("markers", {}).get("c17", {}).get("sha256")
        and c16a["expected"].get("markers", {}).get("cpp20", {}).get("sha256")
        != c16b["expected"].get("markers", {}).get("cpp20", {}).get("sha256")
    )
    if not c16_outputs_differ:
        conflicts.append({"case_id": "C16a/C16b", "fields": ["outputs_must_differ"]})

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generator": {
            "path": "v26/w6/corpus/gen_corpus.py",
            "version": GENERATOR_VERSION,
            "oracle_path": "v26/w6/oracle/oracle.py",
            "python_random_used": False,
        },
        "registry_coordinate": {
            "path": "v26/w6/registry.json",
            "sha256": sha256_hex(registry_bytes),
        },
        "stream_definition": registry.get("corpus", {}).get("stream_definition"),
        "layout": {
            "inputs": "inputs/<CASE-ID>.bin for every frozen case, including empty C00 and trap case C17",
            "expected": "expected/<CASE-ID>.<frontend>.bin only for ok cases; err/trap expectations are machine-readable in this manifest and intentionally have no expected binary",
            "frontend_values": ["c17", "cpp20"],
            "case_id_filenames_preserve_case": True,
            "no_guest_output_source": True,
        },
        "oracle_sanity_vector": registry.get("corpus", {}).get("oracle_sanity_vector"),
        "comparison_requirements": registry.get("corpus", {}).get("comparison_requirements"),
        "case_count": len(manifest_cases),
        "cases": manifest_cases,
        "c16_semantic_sensitivity": {
            "c17_output_digests_differ": c16_outputs_differ,
            "cpp20_output_digests_differ": c16_outputs_differ,
        },
        "registry_digest_verification": {
            "all_cases_match_frozen_registry": not conflicts,
            "conflicts": conflicts,
        },
    }
    return manifest, files, conflicts


def write_file_if_needed(path: Path, data: bytes, *, force: bool) -> str:
    if path.exists():
        old = path.read_bytes()
        if old == data:
            return "unchanged"
        if not force:
            raise FileExistsError(f"{path} exists with different bytes; use --force to replace generated output")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    return "written" if not path.exists() else "replaced"


def write_output(out: Path, manifest: dict[str, Any], files: dict[str, bytes], *, force: bool) -> dict[str, Any]:
    actions: dict[str, str] = {}
    for rel, data in sorted(files.items()):
        path = out / rel
        existed = path.exists()
        old = path.read_bytes() if existed else None
        if old == data:
            actions[rel] = "unchanged"
            continue
        if existed and not force:
            raise FileExistsError(f"{path} exists with different bytes; use --force to replace generated output")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
        actions[rel] = "replaced" if existed else "written"

    manifest_bytes = canonical_json_bytes(manifest)
    manifest_path = out / "manifest.json"
    existed = manifest_path.exists()
    old = manifest_path.read_bytes() if existed else None
    if old == manifest_bytes:
        actions["manifest.json"] = "unchanged"
    else:
        if existed and not force:
            raise FileExistsError(f"{manifest_path} exists with different bytes; use --force to replace generated output")
        fd = os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(manifest_bytes)
        os.chmod(manifest_path, 0o600)
        actions["manifest.json"] = "replaced" if existed else "written"
    return actions


def expected_file_set(files: dict[str, bytes]) -> set[str]:
    return set(files) | {"manifest.json"}


def check_output(out: Path, manifest: dict[str, Any], files: dict[str, bytes]) -> dict[str, Any]:
    mismatches: list[dict[str, str]] = []
    for rel, data in sorted(files.items()):
        path = out / rel
        if not path.exists():
            mismatches.append({"path": rel, "reason": "missing"})
        elif path.read_bytes() != data:
            mismatches.append({"path": rel, "reason": "bytes_differ"})
    manifest_bytes = canonical_json_bytes(manifest)
    manifest_path = out / "manifest.json"
    if not manifest_path.exists():
        mismatches.append({"path": "manifest.json", "reason": "missing"})
    elif manifest_path.read_bytes() != manifest_bytes:
        mismatches.append({"path": "manifest.json", "reason": "bytes_differ"})

    unexpected: list[str] = []
    for subdir in ("inputs", "expected"):
        root = out / subdir
        if root.exists():
            for path in sorted(root.iterdir()):
                if path.is_file() and not path.name.endswith(".tmp"):
                    rel = path.relative_to(out).as_posix()
                    if rel not in expected_file_set(files):
                        unexpected.append(rel)
    ok = not mismatches and not unexpected
    return {
        "schema_version": "w6-corpus-check-v1",
        "result": "pass" if ok else "fail",
        "out": out.as_posix(),
        "case_count": manifest.get("case_count"),
        "registry_digest_verification": manifest.get("registry_digest_verification"),
        "mismatches": mismatches,
        "unexpected_files": unexpected,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="generate or check the frozen v26 W6 corpus")
    parser.add_argument("--registry", type=Path, default=Path(__file__).resolve().parent.parent / "registry.json")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--force", action="store_true", help="replace differing generated files")
    parser.add_argument("--check", action="store_true", help="compare current output with deterministic regeneration without writing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        manifest, files, conflicts = generate_in_memory(args.registry)
        if conflicts:
            print(json.dumps({
                "schema_version": "w6-corpus-generation-v1",
                "result": "conflict",
                "conflicts": conflicts,
            }, ensure_ascii=False, sort_keys=True, indent=2))
            return 3
        if args.check:
            result = check_output(args.out, manifest, files)
            print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
            return 0 if result["result"] == "pass" else 1
        actions = write_output(args.out, manifest, files, force=args.force)
        result = {
            "schema_version": "w6-corpus-generation-v1",
            "result": "pass",
            "out": args.out.as_posix(),
            "case_count": manifest["case_count"],
            "file_count_including_manifest": len(files) + 1,
            "actions": actions,
            "registry_digest_verification": manifest["registry_digest_verification"],
        }
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    except (OSError, ValueError, KeyError, RuntimeError, FileExistsError) as exc:
        print(json.dumps({
            "schema_version": "w6-corpus-generation-v1",
            "result": "error",
            "error": str(exc),
        }, ensure_ascii=False, sort_keys=True, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
