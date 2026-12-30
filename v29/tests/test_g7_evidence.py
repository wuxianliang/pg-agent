#!/usr/bin/env python3
"""Detached V29 G7-5 evidence validator and host-import receipt capturer.

Validation requires an explicit transferable bundle selected with
``--evidence-root`` or ``G7_EVIDENCE_ROOT``. Missing roots, logs, receipts or
artifacts are ``NOT_RUN`` (exit 2), never a FileNotFoundError. Invalid bytes,
counts, versions, registry state, candidate identity or hashes fail (exit 1).

``--capture-host-import`` runs the ordinary host-import gate, then writes its
result only after process exit. The detached receipt is not an execution record
and is never generated or validated by ``test_host_import.py`` itself.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v29.contracts.envelope import canonical_digest  # noqa: E402

CHECKS = 0
EXPECTED_HEAD = "df1b811ea5cc07f3551903165b314a137c26a651"
EXPECTED_WRITE_SET = sorted([
    "docs/reviews/v29-g7-5-integrated-delivery-2026-12-30.md",
    "docs/reviews/v29-g7-conformance-matrix.md",
    "docs/reviews/v29-g7-deviation-ledger.md",
    "v29/tests/test_g7_evidence.py",
    "v29/tests/test_g7_integrated.py",
    "v29/tests/test_host_import.py",
    "v29/wasm/vectors/g7-final.json",
    "v29/wasm/vectors/g7-manifest.json",
])
CLEANUP_NOT_APPLICABLE = {
    "cargo-metadata", "cargo-build", "contracts", "expected-contract",
    "resolver-clean-rebuild", "g5-cbor-profile", "g5-executor-role-audit",
    "packaging-staging", "multilang", "harness-runtime-composition",
    "harness-runtime-identity", "harness-runtime-decision", "harness-runtime-worker",
    "harness-attempts", "g7-core-host-differential",
}
EXPECTED_RECORD_IDS = {
    "integrated", "cargo-metadata", "cargo-build", "contracts", "expected-contract",
    "resolver-clean-rebuild", "g5-registry", "g5-admission", "g5-role-audit",
    "g5-approval", "g5-trust-chain-matrix", "g5-cbor-profile",
    "g5-executor-registry", "g5-executor-role-audit", "g5-executor-trust-chain",
    "g5-executor-budget", "g5-executor-firewall", "wasm-executor",
    "g3-g4-integration", "packaging-staging", "multilang", "multilang-live",
    "harness-lifecycle", "harness-dispatch-live", "harness-runtime-composition",
    "harness-runtime-identity", "harness-runtime-decision", "harness-runtime-worker",
    "harness-runtime-smoke-live", "harness-attempts", "harness-attempts-live",
    "g7-reentry", "g7-capability", "g7-query", "g7-host-admission",
    "g7-registry", "g7-core-host-differential",
    "registry-r1-g5", "registry-r1-g8s", "registry-r1-g5h", "registry-r1-g7",
    "registry-r2-g5", "registry-r2-g8s", "registry-r2-g5h", "registry-r2-g7",
    "harness-registry",
}
SIMPLE = {
    "contracts": "v29 contract schema static checks",
    "expected-contract": "v29 g5 expected contract",
    "g5-registry": "v29 g5 admission trust chain",
    "g5-admission": "v29 g5 admission",
    "g5-role-audit": "v29 g5 role audit",
    "g5-approval": "v29 g5 approval",
    "g5-trust-chain-matrix": "v29 g5 trust chain",
    "g5-cbor-profile": "v29 g5 cbor profile",
    "g5-executor-registry": "v29 g5 executor registry",
    "g5-executor-role-audit": "v29 g5 executor role audit",
    "g5-executor-trust-chain": "v29 g5 executor trust chain",
    "g5-executor-budget": "v29 g5 executor budget",
    "g5-executor-firewall": "v29 g5 executor firewall",
    "g3-g4-integration": "v29 g5 g3 g4 integration",
    "packaging-staging": "v29 g5 packaging staging",
    "harness-lifecycle": "v29 g5h lifecycle live",
    "harness-runtime-smoke-live": "v29 g5h runtime smoke; lane=wat",
    "harness-attempts": "v29 g5h r1-01 attempt admission unit",
    "harness-attempts-live": "v29 g5h r1-01 attempt admission live",
    "g7-registry": "v29 g7 host import registry",
    "harness-registry": "v29 g5h harness registry",
}
PASS_CASES = {
    "harness-runtime-composition", "harness-runtime-identity",
    "harness-runtime-decision", "harness-runtime-worker",
}
TOTAL_CHECKS = {
    "integrated": "test_g7_integrated",
    "g7-reentry": "test_reentry",
    "g7-capability": "test_g7_capability",
    "g7-query": "test_g7_query",
}
REGISTRY_APPLIED = {
    "g5": [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25],
    "g8s": [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 25],
    "g5h": [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25],
    "g7": [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28],
}
NATIVE = {
    "wasmtime": "52.0.1", "wasmparser": "0.264.0",
    "wit-parser": "0.264.0", "wasm-tools": "1.264.0",
}
EXPECTED_WORKER_COMPOSITION = {
    "child_host_invokes": 1,
    "driver": "G2 T02 SessionAPI + SqlDriver + RuntimeWorker.drive",
    "final_status": "terminal_success",
    "host_roots": 1,
    "model_dispatches": 2,
    "query_logs": 2,
    "same_backend": True,
    "same_snapshot": True,
    "single_open_binding": True,
    "tool_dispatches": 1,
    "tool_outcome_digest_verified": True,
}


class EvidenceNotRun(RuntimeError):
    pass


class EvidenceFailure(RuntimeError):
    pass


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise EvidenceFailure(label)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise EvidenceNotRun(f"missing_json:{path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceFailure(f"invalid_json:{path}:{exc}") from exc
    if not isinstance(value, dict):
        raise EvidenceFailure(f"json_not_object:{path}")
    return value


def bundle_file(root: Path, relative: str) -> Path:
    rel = Path(relative)
    check(not rel.is_absolute() and ".." not in rel.parts, f"unsafe_bundle_path:{relative}")
    candidate = (root / rel).resolve()
    check(candidate == root or root in candidate.parents, f"bundle_path_escape:{relative}")
    return candidate


def read_bundle(root: Path, relative: str) -> bytes:
    path = bundle_file(root, relative)
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise EvidenceNotRun(f"missing_evidence:{relative}") from exc
    except OSError as exc:
        raise EvidenceFailure(f"read_evidence_failed:{relative}:{exc}") from exc


def not_run_value(text: str) -> int:
    explicit = re.findall(r"\bnot_run=(\d+)\b", text)
    if explicit:
        return int(explicit[-1])
    if "NOT_RUN" in text:
        raise EvidenceFailure("unexpected_not_run_in_final_log")
    return 0


def simple_result(text: str, label: str) -> dict:
    matches = re.findall(r"^\[passed\] " + re.escape(label) + r"; cases=(\d+)(?:;[^\n]*)?$",
                         text, re.MULTILINE)
    if len(matches) != 1:
        raise EvidenceFailure(f"parse_simple:{label}:matches={len(matches)}")
    return {"checks": int(matches[0]), "not_run": not_run_value(text), "exit": 0, "facts": {}}


def parse_record(record: dict, raw: bytes) -> dict:
    rid = record["id"]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EvidenceFailure(f"non_utf8_log:{rid}") from exc
    if rid in SIMPLE:
        return simple_result(text, SIMPLE[rid])
    if rid in PASS_CASES:
        matches = re.findall(r"^PASS: (\d+) cases$", text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure(f"parse_pass_cases:{rid}")
        return {"checks": int(matches[0]), "not_run": not_run_value(text), "exit": 0, "facts": {}}
    if rid == "integrated":
        name = TOTAL_CHECKS[rid]
        summaries = re.findall(r"^" + re.escape(name) + r": total checks=(\d+) not_run=(\d+)$",
                               text, re.MULTILINE)
        if len(summaries) != 1:
            raise EvidenceFailure("parse_integrated_summary")
        composition = re.findall(
            r"I01 .*?host_roots=(\d+) child_host_invokes=(\d+) query_logs=(\d+) same_backend=(true|false)",
            text, re.MULTILINE)
        if len(composition) != 1:
            raise EvidenceFailure("parse_integrated_composition")
        host_roots, child_invokes, query_logs, same_backend = composition[0]
        return {
            "checks": int(summaries[0][0]), "not_run": int(summaries[0][1]), "exit": 0,
            "facts": {"host_roots": int(host_roots), "child_host_invokes": int(child_invokes),
                      "query_logs": int(query_logs), "same_backend": same_backend == "true"},
        }
    if rid in TOTAL_CHECKS:
        name = TOTAL_CHECKS[rid]
        matches = re.findall(r"^" + re.escape(name) + r": total checks=(\d+) not_run=(\d+)$",
                             text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure(f"parse_total_checks:{rid}")
        return {"checks": int(matches[0][0]), "not_run": int(matches[0][1]), "exit": 0, "facts": {}}
    if rid == "multilang":
        matches = re.findall(r"^\[passed\] v29 g6 vectors;[^\n]*\bchecks=(\d+); two_round=identical$",
                             text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure("parse_multilang_checks")
        languages = set(re.findall(r"\b(c17|moonbit|rust)=golden/", text))
        return {"checks": int(matches[0]), "not_run": not_run_value(text), "exit": 0,
                "facts": {"two_round": "identical", "languages": sorted(languages)}}
    if rid == "multilang-live":
        matches = re.findall(r"^\[passed\] v29 g6 live; languages=(\d+); checks=(\d+);", text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure("parse_multilang_live")
        return {"checks": int(matches[0][1]), "not_run": not_run_value(text), "exit": 0,
                "facts": {"languages": int(matches[0][0])}}
    if rid == "resolver-clean-rebuild":
        base = simple_result(text, "v29 g5 resolver pin")
        digest = re.findall(r"resolver_sha256=([0-9a-f]{64})", text)
        surface = re.findall(r"expected_surface_digest=([0-9a-f]{64})", text)
        if len(digest) != 1 or len(surface) != 1:
            raise EvidenceFailure("parse_resolver_digests")
        base["facts"] = {"resolver_sha256": digest[0], "expected_surface_digest": surface[0]}
        return base
    if rid == "g7-core-host-differential":
        matches = re.findall(r"^\[passed\] v29 g7 core host differential; components=(\d+); comparisons=(\d+); mismatches=(\d+)$",
                             text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure("parse_core_host_differential")
        components, comparisons, mismatches = (int(value) for value in matches[0])
        return {"checks": comparisons, "not_run": not_run_value(text), "exit": 0,
                "facts": {"components": components, "comparisons": comparisons, "mismatches": mismatches}}
    if rid == "harness-dispatch-live":
        matches = re.findall(r"^\[result\] exit=(\d+) pass=(\d+) fail=(\d+) blocked=(\d+)$",
                             text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure("parse_harness_dispatch_live")
        exit_code, passed, failed, blocked = (int(value) for value in matches[0])
        return {"checks": passed, "not_run": not_run_value(text), "exit": exit_code,
                "facts": {"fail": failed, "blocked": blocked}}
    if rid == "g7-host-admission":
        matches = re.findall(r"^\[passed\] v29 g7 host admission; admission=([0-9a-f-]+); approval=([0-9a-f-]+); cleanup=(\w+)$",
                             text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure("parse_g7_host_admission")
        return {"checks": None, "not_run": not_run_value(text), "exit": 0,
                "facts": {"admission": matches[0][0], "approval": matches[0][1], "cleanup": matches[0][2]}}
    if rid == "wasm-executor":
        firewall = simple_result(text, "v29 g5 executor firewall")
        budget = simple_result(text, "v29 g5 executor budget")
        return {"checks": budget["checks"], "not_run": not_run_value(text), "exit": 0,
                "facts": {"firewall": firewall["checks"], "budget": budget["checks"]}}
    if rid.startswith("registry-r"):
        profile = record["profile"]
        pattern = (r"^" + re.escape(profile) + r"_accept=pass applied=([0-9,]+)"
                   r"(?: probe=(\d+))? cleanup=(\w+) started=(\S+)$")
        matches = re.findall(pattern, text, re.MULTILINE)
        if len(matches) != 1:
            raise EvidenceFailure(f"parse_registry_accept:{rid}")
        applied, probe, cleanup, started = matches[0]
        return {"checks": None, "not_run": not_run_value(text), "exit": 0,
                "facts": {"applied": [int(value) for value in applied.split(",")],
                          "probe": int(probe) if probe else None,
                          "cleanup": cleanup, "started": started}}
    if rid == "cargo-metadata":
        try:
            document = json.loads(text)
            packages = document["packages"]
            versions = {name: next(item["version"] for item in packages if item["name"] == name)
                        for name in ("wasmtime", "wasmparser", "wit-parser")}
        except (ValueError, KeyError, StopIteration, TypeError) as exc:
            raise EvidenceFailure(f"parse_cargo_metadata:{exc}") from exc
        return {"checks": None, "not_run": 0, "exit": 0, "facts": {"native": versions}}
    if rid == "cargo-build":
        if not re.search(r"^    Finished `release` profile \[optimized\].*$", text, re.MULTILINE):
            raise EvidenceFailure("parse_cargo_build_finished")
        return {"checks": None, "not_run": not_run_value(text), "exit": 0, "facts": {}}
    raise EvidenceFailure(f"no_fixed_parser:{rid}")


def validate_record_invariants(record: dict, parsed: dict) -> None:
    """Mandatory semantics, independent of record/final/manifest agreement."""
    rid = record["id"]
    check(record["exit"] == 0 and parsed["exit"] == 0, f"{rid}:exit_must_be_zero")
    check(record["not_run"] == 0 and parsed["not_run"] == 0,
          f"{rid}:not_run_must_be_zero")
    expected_cleanup = "not_applicable" if rid in CLEANUP_NOT_APPLICABLE else "pass"
    check(record["cleanup"] == expected_cleanup, f"{rid}:cleanup_class")
    facts = parsed["facts"]
    if rid == "integrated":
        check(facts["host_roots"] == 1 and facts["child_host_invokes"] == 1
              and facts["query_logs"] == 2 and facts["same_backend"] is True,
              "integrated_composition_facts")
    elif rid == "g7-host-admission":
        check(facts["cleanup"] == "pass" == record["cleanup"],
              "host_admission_cleanup_must_pass")
    elif rid == "harness-dispatch-live":
        check(facts["fail"] == 0 and facts["blocked"] == 0,
              "dispatch_fail_and_blocked_must_be_zero")
    elif rid == "cargo-metadata":
        check(facts["native"] == record["native"],
              "native_versions_must_equal_record_exactly")
        for name, version in facts["native"].items():
            check(version == NATIVE[name], f"native_version_drift:{name}:{version}")
    elif rid == "g7-core-host-differential":
        expected = {
            "components": record["components"],
            "comparisons": record["comparisons"],
            "mismatches": record["mismatches"],
        }
        check(facts == expected, "differential_facts_must_equal_record_exactly")
        check(facts["mismatches"] == 0, "differential_mismatches_must_be_zero")
    elif rid.startswith("registry-r"):
        check(facts["cleanup"] == "pass", "registry_cleanup_must_pass")
    elif rid == "resolver-clean-rebuild":
        check(facts["resolver_sha256"] == record["resolver_sha256"],
              "resolver_digest_must_equal_record")


def validate_native_artifact(root: Path, record: dict, final: dict, manifest: dict) -> None:
    expected = record["native_build"]
    raw = read_bundle(root, "artifacts/libpgagent_wasm.dylib")
    check(sha_bytes(raw) == expected["sha256"], "native_artifact_sha256")
    check(len(raw) == expected["size_bytes"], "native_artifact_size")
    for document, name in ((final["execution"]["native_build"], "final"),
                           (manifest["execution"]["native_build"], "manifest")):
        check(document == expected, f"native_build_metadata:{name}")


def validate_candidate(final: dict, manifest: dict) -> None:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                          capture_output=True, check=True).stdout.strip()
    check(manifest["candidate"]["base_commit_full"] == EXPECTED_HEAD,
          "candidate_base_head")
    ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", EXPECTED_HEAD, head],
                              cwd=ROOT, capture_output=True)
    check(ancestry.returncode == 0, "candidate_base_is_ancestor_of_current_head")
    check(manifest["candidate"]["base_commit"] == "df1b811e", "candidate_short_head")
    check(final["worker_composition"] == EXPECTED_WORKER_COMPOSITION,
          "worker_composition_exact")
    file_paths = [entry["path"] for entry in manifest["files"]]
    check(len(file_paths) == len(set(file_paths)) == 51, "manifest_file_set_51")
    for entry in manifest["files"]:
        raw = (ROOT / entry["path"]).read_bytes()
        check(sha_bytes(raw) == entry["sha256"], f"manifest_file_sha256:{entry['path']}")
    expected = manifest["candidate"]["write_set"]
    tracked = subprocess.run(["git", "diff", "--name-only", "-z", EXPECTED_HEAD], cwd=ROOT,
                             text=True, capture_output=True, check=True).stdout
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "-z"], cwd=ROOT,
                               text=True, capture_output=True, check=True).stdout
    # Other long-lived untracked work in this repository is not part of G7-5.
    # Reject every tracked out-of-scope change, but only count expected new files
    # from the untracked set instead of treating unrelated work as candidate drift.
    paths = sorted(
        [path for path in tracked.split("\0") if path]
        + [path for path in untracked.split("\0") if path in expected]
    )
    check(paths == expected == EXPECTED_WRITE_SET == final["candidate"]["write_set"],
          f"exact_7_plus_1_write_set:{paths}")
    check("v29/tests/test_g7_evidence.py" in {entry["path"] for entry in manifest["files"]},
          "detached_validator_is_digest_bound_input")
    entries = sorted(manifest["files"], key=lambda entry: entry["path"])
    digest = hashlib.sha256()
    for entry in entries:
        if entry["path"] == "v29/wasm/vectors/g7-final.json":
            continue
        digest.update(entry["path"].encode())
        digest.update(b"\x00")
        digest.update((ROOT / entry["path"]).read_bytes())
        digest.update(b"\x00")
    expected_excludes = ["v29/wasm/vectors/g7-final.json", "v29/wasm/vectors/g7-manifest.json"]
    check(manifest["candidate"]["input_digest_excludes"] == expected_excludes,
          "generated_indexes_excluded_from_candidate_digest")
    check(digest.hexdigest() == manifest["candidate"]["input_digest"]
          == final["candidate"]["input_digest"], "candidate_input_digest")


def validate_detached_receipt(root: Path, final: dict, manifest: dict) -> None:
    receipt_path = bundle_file(root, "receipts/host-import.json")
    receipt = load_json(receipt_path)
    expected = final["detached_receipts"]["host_import"]
    check(receipt["command_id"] == expected["command_id"] == "host-import",
          "detached_receipt_command_id")
    check(receipt["argv"] == expected["argv"], "detached_receipt_argv")
    check(len(receipt["argv"]) == 2
          and receipt["argv"][0] == "/Users/wxl/Projects/pg-agent/.venv/bin/python"
          and receipt["argv"][1] == "v29/tests/test_host_import.py",
          "detached_receipt_exact_argv")
    check(receipt["log"] == expected["log"] == "logs/g7-5-host-import-detached.log",
          "detached_receipt_log_correspondence")
    raw = read_bundle(root, receipt["log"])
    text = raw.decode("utf-8")
    matches = re.findall(r"^test_host_import: checks=(\d+) not_run=(\d+)$", text, re.MULTILINE)
    check(len(matches) == 1, "detached_host_import_summary_parse")
    checks, not_run = (int(value) for value in matches[0])
    check(receipt["schema"] == "v29-g7-detached-receipt-v1", "detached_receipt_schema")
    check(receipt["generated_after_exit"] is True, "detached_receipt_generated_after_exit")
    check(receipt["exit"] == expected["exit"] == 0, "detached_receipt_exit")
    check(checks == receipt["checks"] == expected["checks"], "detached_receipt_checks_three_way")
    check(not_run == receipt["not_run"] == expected["not_run"] == 0,
          "detached_receipt_not_run_three_way")
    digest = sha_bytes(raw)
    check(digest == receipt["log_sha256"] == expected["log_sha256"],
          "detached_receipt_log_sha256")
    check(sha_bytes(receipt_path.read_bytes()) == expected["receipt_sha256"],
          "detached_receipt_file_sha256")
    check(manifest["execution"]["detached_host_import"] == expected,
          "detached_receipt_manifest_agrees")


def mutation_controls(root: Path, final: dict) -> None:
    """Ten in-memory attacks on the mandatory invariants; every one must fail."""
    records = {record["id"]: record for record in final["execution_records"]}

    def changed_text(rid: str, old: str, new: str) -> bytes:
        text = read_bundle(root, records[rid]["log"]).decode("utf-8")
        check(old in text, f"mutation_input_missing:{rid}")
        return text.replace(old, new, 1).encode("utf-8")

    cases = [
        ("checks_zero_not_run_four", "integrated",
         changed_text("integrated", "total checks=121 not_run=0", "total checks=0 not_run=4")),
        ("cleanup_fail", "g7-host-admission",
         changed_text("g7-host-admission", "cleanup=pass", "cleanup=fail")),
        ("dispatch_fail_one", "harness-dispatch-live",
         changed_text("harness-dispatch-live", "fail=0 blocked=0", "fail=1 blocked=0")),
        ("components_and_mismatches_drift", "g7-core-host-differential",
         changed_text("g7-core-host-differential", "components=145", "components=144").replace(
             b"mismatches=0", b"mismatches=1", 1)),
    ]
    document = json.loads(read_bundle(root, records["cargo-metadata"]["log"]).decode("utf-8"))
    for package in document["packages"]:
        if package["name"] == "wasmtime":
            package["version"] = "52.0.0"
            break
    cases.append(("native_version_drift", "cargo-metadata", json.dumps(document).encode("utf-8")))
    check(len(cases) == 5, "mutation_case_count")
    for label, rid, raw in cases:
        try:
            parsed = parse_record(records[rid], raw)
            validate_record_invariants(records[rid], parsed)
        except EvidenceFailure:
            check(True, f"mutation_rejected:{label}")
            print(f"MUTATION_REJECTED {label}")
        else:
            raise EvidenceFailure(f"mutation_not_rejected:{label}")

    def reject_extra(label, operation) -> None:
        try:
            operation()
        except EvidenceFailure:
            check(True, f"mutation_rejected:{label}")
            print(f"MUTATION_REJECTED {label}")
        else:
            raise EvidenceFailure(f"mutation_not_rejected:{label}")

    manifest = load_json(ROOT / "v29/wasm/vectors/g7-manifest.json")
    bad_manifest = copy.deepcopy(manifest)
    bad_manifest["files"][0]["sha256"] = "0" * 64
    reject_extra("manifest_file_sha_drift", lambda: validate_candidate(final, bad_manifest))

    bad_final = copy.deepcopy(final)
    bad_final["worker_composition"]["tool_outcome_digest_verified"] = False
    reject_extra("worker_composition_flag_flip", lambda: validate_candidate(bad_final, manifest))

    bad_integrated = copy.deepcopy(records["integrated"])
    bad_integrated["cleanup"] = "fail"
    integrated_raw = read_bundle(root, records["integrated"]["log"])
    reject_extra(
        "integrated_cleanup_fail",
        lambda: validate_record_invariants(bad_integrated, parse_record(records["integrated"], integrated_raw)),
    )
    reclassified = copy.deepcopy(records["integrated"])
    reclassified["lane"] = "regression"
    reclassified["cleanup"] = "not_applicable"
    reject_extra(
        "lane_reclassification_cleanup_bypass",
        lambda: validate_record_invariants(reclassified, parse_record(records["integrated"], integrated_raw)),
    )

    reused = copy.deepcopy(final["execution_records"])
    parsed_registry = {}
    for record in reused:
        if record["id"].startswith("registry-r"):
            parsed_registry[record["id"]] = parse_record(record, read_bundle(root, record["log"]))
    for profile in REGISTRY_APPLIED:
        first = next(record for record in reused if record["id"] == f"registry-r1-{profile}")
        second = next(record for record in reused if record["id"] == f"registry-r2-{profile}")
        second["log"] = first["log"]
        second["log_sha256"] = first["log_sha256"]
    reject_extra("registry_round_log_reuse", lambda: validate_registry_rounds(reused, parsed_registry))


def validate_registry_rounds(records: list[dict], parsed_by_id: dict[str, dict]) -> None:
    by_id = {record["id"]: record for record in records}
    for profile in REGISTRY_APPLIED:
        first_id, second_id = f"registry-r1-{profile}", f"registry-r2-{profile}"
        first, second = by_id[first_id], by_id[second_id]
        check(first["log"] != second["log"], f"{profile}:rounds_use_distinct_logs")
        check(first["log_sha256"] != second["log_sha256"], f"{profile}:rounds_use_distinct_hashes")
        first_started = parsed_by_id[first_id]["facts"]["started"]
        second_started = parsed_by_id[second_id]["facts"]["started"]
        check(first_started < second_started, f"{profile}:rounds_are_ordered_in_time")


def validate(root: Path) -> None:
    final = load_json(ROOT / "v29/wasm/vectors/g7-final.json")
    manifest = load_json(ROOT / "v29/wasm/vectors/g7-manifest.json")
    records = final["execution_records"]
    check(len(records) == len(EXPECTED_RECORD_IDS) == 46, "ordinary_record_count_46")
    check({record["id"] for record in records} == EXPECTED_RECORD_IDS,
          "ordinary_record_ids_exact")
    check("host-import-final" not in {record["id"] for record in records},
          "host_import_is_not_self_referential_record")
    record_digest = canonical_digest(records)
    check(record_digest == final["execution_record_digest"]
          == manifest["execution"]["records"]["digest"], "execution_record_digest")
    check(manifest["execution"]["records"]["count"] == len(records), "manifest_record_count")
    parsed_by_id: dict[str, dict] = {}
    for record in records:
        rid = record["id"]
        raw = read_bundle(root, record["log"])
        check(sha_bytes(raw) == record["log_sha256"], f"{rid}:log_sha256")
        parsed = parse_record(record, raw)
        parsed_by_id[rid] = parsed
        validate_record_invariants(record, parsed)
        for field in ("checks", "not_run", "exit"):
            expected = record[field]
            check(parsed[field] == expected, f"{rid}:parsed_{field}_vs_record")
            check(final["execution"][f"command_{field}"][rid] == expected,
                  f"{rid}:record_{field}_vs_final")
            check(manifest["execution"][f"command_{field}"][rid] == expected,
                  f"{rid}:record_{field}_vs_manifest")
        check(record["cleanup"] == final["execution"]["command_cleanup"][rid]
              == manifest["execution"]["command_cleanup"][rid], f"{rid}:cleanup_three_way")
        facts = parsed["facts"]
        if rid == "integrated":
            for document in (final, manifest):
                summary = document["execution"]["integrated"]
                check(parsed["checks"] == summary["checks"], "integrated_summary_checks")
                check(parsed["not_run"] == summary["not_run"] == 0,
                      "integrated_summary_not_run")
                check(parsed["exit"] == summary["exit"] == 0,
                      "integrated_summary_exit")
            composition = final["worker_composition"]
            for field in ("host_roots", "child_host_invokes", "query_logs", "same_backend"):
                check(facts[field] == composition[field], f"integrated_composition:{field}")
        elif rid == "cargo-metadata":
            check(facts["native"] == {name: NATIVE[name] for name in facts["native"]},
                  "cargo_native_versions")
            for document in (final, manifest):
                check(document["native"] == NATIVE, "native_versions_three_way")
        elif rid.startswith("registry-r"):
            profile = record["profile"]
            expected = {"applied": REGISTRY_APPLIED[profile],
                        "probe": 29 if profile in {"g7", "g8s", "g5h"} else None,
                        "cleanup": "pass"}
            check(facts["applied"] == expected["applied"] == record["applied"],
                  f"{rid}:applied_three_way")
            check(facts["probe"] == expected["probe"] == record["probe"],
                  f"{rid}:probe_three_way")
            check(facts["cleanup"] == expected["cleanup"] == record["cleanup"],
                  f"{rid}:cleanup_parsed")
            for document in (final, manifest):
                check(document["execution"]["registry_profiles"][profile]["applied"] == expected["applied"],
                      f"{rid}:manifest_applied")
                check(document["execution"]["registry_profiles"][profile]["probe"] == expected["probe"],
                      f"{rid}:manifest_probe")
                check(document["execution"]["registry_profiles"][profile]["cleanup"] == "pass",
                      f"{rid}:manifest_cleanup")
        elif rid == "g7-core-host-differential":
            for document in (final, manifest):
                expected = document["core_host_differential"] if document is final else document["execution"]["core_host_differential"]
                check(facts["components"] == expected["components"], "differential_components")
                check(facts["comparisons"] == expected["comparisons"], "differential_comparisons")
                check(facts["mismatches"] == expected["mismatches"], "differential_mismatches")
        elif rid == "resolver-clean-rebuild":
            check(facts["resolver_sha256"] == record["resolver_sha256"]
                  == manifest["resolver"]["core_binary_sha256"], "resolver_sha256_three_way")
            check(facts["expected_surface_digest"] == manifest["core_expected_surface_digest"]
                  == "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334",
                  "resolver_surface_digest")
        elif rid == "wasm-executor":
            for document in (final, manifest):
                check(document["execution"]["command_facts"][rid] == facts,
                      "wasm_executor_two_gate_counts")
        elif rid == "multilang":
            for document in (final, manifest):
                check(document["execution"]["g6_harness"]["two_round"] == facts["two_round"],
                      "multilang_two_round")
                check(document["execution"]["g6_harness"]["languages"] == facts["languages"],
                      "multilang_languages")
        elif rid == "multilang-live":
            for document in (final, manifest):
                check(document["execution"]["g6_harness"]["live_languages"] == facts["languages"],
                      "multilang_live_languages")
        elif rid == "cargo-build":
            validate_native_artifact(root, record, final, manifest)
    validate_registry_rounds(records, parsed_by_id)
    validate_detached_receipt(root, final, manifest)
    validate_candidate(final, manifest)
    mutation_controls(root, final)


def _exclusive_write(path: Path, raw: bytes) -> None:
    created = False
    try:
        with path.open("xb") as handle:
            created = True
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        if created:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        raise


def capture_host_import(root: Path) -> int:
    logs = root / "logs"
    receipts = root / "receipts"
    logs.mkdir(parents=True, exist_ok=True)
    receipts.mkdir(parents=True, exist_ok=True)
    log_path = logs / "g7-5-host-import-detached.log"
    receipt_path = receipts / "host-import.json"
    if log_path.exists() or receipt_path.exists():
        print("FAILED capture_refuses_overwrite", file=sys.stderr)
        return 1
    argv = [sys.executable, "v29/tests/test_host_import.py"]
    completed = subprocess.run(argv, cwd=ROOT, capture_output=True)
    raw = completed.stdout + completed.stderr
    text = raw.decode("utf-8", errors="replace")
    matches = re.findall(r"^test_host_import: checks=(\d+) not_run=(\d+)$", text, re.MULTILINE)
    if len(matches) != 1:
        print("FAILED capture_summary_parse; no evidence written", file=sys.stderr)
        return 1
    checks, not_run = (int(value) for value in matches[0])
    if completed.returncode != 0:
        print(f"FAILED capture_exit_{completed.returncode}; no evidence written", file=sys.stderr)
        return completed.returncode
    if not_run != 0:
        print(f"NOT_RUN capture_not_run_{not_run}; no evidence written")
        return 2
    receipt = {
        "schema": "v29-g7-detached-receipt-v1",
        "command_id": "host-import",
        "argv": argv,
        "exit": 0,
        "checks": checks,
        "not_run": 0,
        "generated_after_exit": True,
        "log": "logs/g7-5-host-import-detached.log",
        "log_sha256": sha_bytes(raw),
    }
    created = []
    try:
        _exclusive_write(log_path, raw)
        created.append(log_path)
        _exclusive_write(receipt_path, (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode())
        created.append(receipt_path)
    except Exception:
        for path in created:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
        raise
    print(f"test_g7_evidence_capture: exit=0 checks={checks} not_run=0 receipt={receipt_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", default=os.environ.get("G7_EVIDENCE_ROOT"))
    parser.add_argument("--capture-host-import", action="store_true")
    args = parser.parse_args()
    if not args.evidence_root:
        print("NOT_RUN evidence_root_unset: use --evidence-root or G7_EVIDENCE_ROOT")
        print("test_g7_evidence: checks=0 not_run=1")
        return 2
    root = Path(args.evidence_root).expanduser().resolve()
    if args.capture_host_import:
        return capture_host_import(root)
    try:
        if args.capture_host_import:
            return capture_host_import(root)
        if not root.is_dir() or not (root / "logs").is_dir():
            print(f"NOT_RUN evidence_root_invalid: {root}")
            print("test_g7_evidence: checks=0 not_run=1")
            return 2
        validate(root)
    except EvidenceNotRun as exc:
        print(f"NOT_RUN {exc}")
        print(f"test_g7_evidence: checks={CHECKS} not_run=1")
        return 2
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"NOT_RUN environment_unavailable: {type(exc).__name__}: {exc}")
        print(f"test_g7_evidence: checks={CHECKS} not_run=1")
        return 2
    except (EvidenceFailure, KeyError, ValueError, TypeError) as exc:
        print(f"FAILED {type(exc).__name__}: {exc}", file=sys.stderr)
        print(f"test_g7_evidence: checks={CHECKS} not_run=0", file=sys.stderr)
        return 1
    print(f"test_g7_evidence: checks={CHECKS} not_run=0 records=46 detached_receipts=1 mutations_rejected=10")
    return 0


if __name__ == "__main__":
    sys.exit(main())
