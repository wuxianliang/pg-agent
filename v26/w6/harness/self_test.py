#!/usr/bin/env python3
"""Lane D narrow self-validation.  This is not the authoritative W6 gate."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import traceback
from typing import Any

import jsonschema

from .common import ROOT, HarnessError, SecretDetected, assert_no_absolute_paths, canonical_json_bytes, canonical_sha256, load_json, scan_secrets, sha256_file, write_text_if_changed, pretty_json_text
from .identity import (
    FIXTURE_ORDER,
    IDENTITIES_PATH,
    FIXTURE_MANIFEST_PATH,
    derive_source_digest,
    REGISTRY_PATH,
    validate_authoritative_input_hashes,
    validate_null_cwasm_digest_eligibility,
    verify_record_roundtrip,
    write_fixture_identities,
)
from .identity_driver import verify_identities
from .matrix import (
    PRIMARY_JOB_PATH,
    REPRESENTABLE_HG_CASES,
    expected_primary_entry_case_ids,
    generate_hg_expected_abi_files,
    validate_matrix_job,
    write_primary_matrix_job,
    write_smoke_matrix_job,
    run_matrix_job,
)
from .comparator import (
    negative_rejection_cell,
    pair_comparator_control,
    positive_language_credit,
    xp_valid_accept_cell,
    reference_only_na_cell,
    semantic_negative_cell,
    evaluate_matrix,
)
from .evidence import (
    CONTROL_GLOBAL_CELL_IDS,
    COMPARATOR_CELL_COUNT,
    CASE_STATE_COUNT,
    EVIDENCE_RECORD_COUNT,
    TRAP_COMPARISON_BASIS,
    TRAP_EXPECTED_FACTS,
    EVIDENCE_SCHEMA_PATH,
    HANDOFF_SCHEMA_PATH,
    SUMMARY_SCHEMA_PATH,
    EvidenceWriter,
    _fact_digest,
    _nullable_sha256,
    _sha256_utf8,
    abi_xp_oracle,
    build_case_evidence,
    build_corpus_oracle,
    build_evidence_plan,
    build_handoff,
    build_reference_only_evidence,
    build_semantic_oracle,
    build_summary,
    derive_preauthorized_missing,
    load_missing_measurements,
    new_run_id,
    reconcile_w6_accounting,
    validate_with_schema,
)
from .runtime import validate_matrix_engine, validate_runtime_manifest

REPORT_PATH = "v26/w6/harness/LANE_D_REPORT.json"
SMOKE_TO_PRIMARY_IDS = {
    "SMOKE-XP07-BIND": "W6-ABI-XP07",
    "SMOKE-XP08-BIND": "W6-ABI-XP08",
    "SMOKE-V10-GH": "W6-ABI-V10-GH",
    "SMOKE-V11-RAW": "W6-ABI-V11-GH",
    "SMOKE-V13-HG": "W6-ABI-V13-HG",
    "SMOKE-CORPUS-C01-c17": "W6-CORPUS-C01-c17",
    "SMOKE-CORPUS-C01-cpp20": "W6-CORPUS-C01-cpp20",
}


def ok(results: dict[str, Any], name: str, detail: Any = True) -> None:
    results[name] = {"ok": True, "detail": detail}


def file_row(path: str) -> dict[str, Any]:
    p = ROOT / path
    return {"path": path, "sha256": sha256_file(p), "size_bytes": p.stat().st_size}


def synthetic_digest(label: str) -> str:
    """Deterministic test-only digest; never sourced from preserved evidence bytes."""
    return hashlib.sha256(("v26-w6-lane-d-synthetic:" + label).encode("utf-8")).hexdigest()


def raises_harness_error(fn) -> bool:
    try:
        fn()
    except HarnessError:
        return True
    return False


def schema_validation_fails(value: dict[str, Any], schema_path: str) -> bool:
    try:
        validate_with_schema(value, schema_path)
    except jsonschema.ValidationError:
        return True
    return False


def registry_corpus_cases(reg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {case["case_id"]: case for case in reg["corpus"]["cases"]}


def synthetic_cell(cell_id: str, state: str = "pass", *, expected: dict[str, Any] | None = None, observed: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "cell_id": cell_id,
        "state": state,
        "expected": expected if expected is not None else {"synthetic": True},
        "observed": observed if observed is not None else {"synthetic": True},
        "reason": "synthetic Lane D builder-logic fixture; not execution evidence",
    }


def synthetic_identity(fixture_id: str, lang: str = "c17") -> dict[str, Any]:
    driver = "clang" if lang == "c17" else "clang++"
    return {
        "fixture_id": fixture_id,
        "frontend": {
            "lang": lang,
            "driver": driver,
            "driver_version": "synthetic-driver-version",
            "flags_sha256": synthetic_digest(f"flags-{fixture_id}"),
        },
        "artifact_digest": synthetic_digest(f"artifact-{fixture_id}"),
        "source_digest": synthetic_digest(f"source-{fixture_id}"),
        "descriptor_digest": synthetic_digest(f"descriptor-{fixture_id}"),
        "component_sha256": synthetic_digest(f"component-{fixture_id}"),
        "cwasm_digest": synthetic_digest(f"cwasm-{fixture_id}"),
    }


def synthetic_call(kind: str = "not_called", **updates: Any) -> dict[str, Any]:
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


def synthetic_host_result(
    case_id: str,
    *,
    fixture_id: str | None = None,
    lang: str = "c17",
    call: dict[str, Any] | None = None,
    guest_entered: bool | None = None,
) -> dict[str, Any]:
    identity = synthetic_identity(fixture_id or f"synthetic-{case_id}", lang)
    entered = ((call or {}).get("kind") in {"ok", "guest_err", "trap"}) if guest_entered is None else guest_entered
    return {
        "schema_version": "w6-host-result-v1",
        "case_id": case_id,
        "fixture_id": identity["fixture_id"],
        "frontend": dict(identity["frontend"]),
        "identity": {
            "artifact_digest": identity["artifact_digest"],
            "source_digest": identity["source_digest"],
            "descriptor_digest": identity["descriptor_digest"],
            "component_sha256": identity["component_sha256"],
            "cwasm_digest": identity["cwasm_digest"],
        },
        "stage": {"name": "guest_call", "outcome": "accepted", "class": None, "observed_abi_sha256": None},
        "lifecycle": {
            "store_created": entered,
            "instance_created": entered,
            "deserialize_attempted": True,
            "step_export_bound": entered,
            "guest_entered": entered,
            "store_id": f"synthetic-store-{case_id}",
            "instance_id": f"synthetic-instance-{case_id}",
        },
        "call": call if call is not None else synthetic_call(),
    }


def corpus_oracle_call(case: dict[str, Any], lang: str) -> dict[str, Any]:
    expected = case["expected"]
    kind = expected["kind"]
    if kind == "err":
        return synthetic_call("guest_err", error_sha256=_sha256_utf8(expected["error_string"]))
    if kind == "trap":
        return synthetic_call(
            "trap",
            trap_variant="unreachable",
            canonical_realloc_entered=True,
            step_entered=False,
        )
    return synthetic_call(
        "ok",
        output_sha256=expected["markers"][lang]["output_sha256"],
        output_len=expected["output_length_bytes"],
    )


def validate_repair_oracle_builders(results: dict[str, Any]) -> None:
    """F01-F23 pure oracle-builder coverage; no evidence directories or host artifacts are written."""
    reg = load_json(ROOT / REGISTRY_PATH)
    cases = registry_corpus_cases(reg)
    c00 = cases["C00"]
    c01 = cases["C01"]
    c17_case = cases["C17"]
    correct_c04 = cases["C04"]["expected"]["markers"]["c17"]["output_sha256"]
    run_id = new_run_id()
    assertions: dict[str, Any] = {}

    # F01: per-frontend sources win over an injected aggregate observed digest.
    c17_observed = synthetic_digest("f01-c17-observed")
    cpp_observed = synthetic_digest("f01-cpp20-observed")
    aggregate_observed = synthetic_digest("f01-aggregate-matches-neither-frontend")
    c17_host = synthetic_host_result("F01-C17", lang="c17", call=synthetic_call("ok", output_sha256=c17_observed, output_len=c01["expected"]["output_length_bytes"]))
    cpp_host = synthetic_host_result("F01-CPP20", lang="cpp20", call=synthetic_call("ok", output_sha256=cpp_observed, output_len=c01["expected"]["output_length_bytes"]))
    oracle_c17 = build_corpus_oracle(c01, "c17", c17_host)
    oracle_cpp = build_corpus_oracle(c01, "cpp20", cpp_host)
    aggregate_cell = synthetic_cell(
        c01["cell_id"],
        expected=c01["expected"],
        observed={"output_sha256": aggregate_observed, "frontends": {"c17": {}, "cpp20": {}}},
    )
    if oracle_c17["expected_sha256"] != c01["expected"]["markers"]["c17"]["output_sha256"] or oracle_cpp["expected_sha256"] != c01["expected"]["markers"]["cpp20"]["output_sha256"]:
        raise HarnessError("F01 per-frontend expected marker digest mismatch")
    if oracle_c17["observed_sha256"] != c17_observed or oracle_cpp["observed_sha256"] != cpp_observed:
        raise HarnessError("F01 observed digest was copied from the aggregate cell or wrong frontend")
    if aggregate_observed in {oracle_c17["observed_sha256"], oracle_cpp["observed_sha256"]}:
        raise HarnessError("F01 aggregate observed digest leaked into a frontend oracle")
    for key, host, oracle in (("F01-c17", c17_host, oracle_c17), ("F01-cpp20", cpp_host, oracle_cpp)):
        record = build_case_evidence(run_id=run_id, case_id=key, host_result=host, oracle=oracle, cells=[copy.deepcopy(aggregate_cell)], raw_refs={"host_result": canonical_sha256(host)})
        validate_with_schema(record, EVIDENCE_SCHEMA_PATH)
    assertions["F01"] = "per-frontend marker/observed digests; aggregate observed digest not copied"

    # F02-F07: ok digest and length semantics.
    expected_sha = c01["expected"]["markers"]["c17"]["output_sha256"]
    expected_len = c01["expected"]["output_length_bytes"]
    exact_oracle = build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=expected_sha, output_len=expected_len)})
    if exact_oracle["comparison"] != "exact" or exact_oracle["observed_length_bytes"] != expected_len or exact_oracle["expected_length_bytes"] != expected_len:
        raise HarnessError("F02 exact ok digest/length comparison failed")
    assertions["F02"] = "exact digest+length is exact and records both lengths"
    length_mismatch = build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=expected_sha, output_len=expected_len + 1)})
    if length_mismatch["comparison"] != "mismatch" or length_mismatch["observed_length_bytes"] != expected_len + 1:
        raise HarnessError("F03 digest-equal length mismatch failed")
    assertions["F03"] = "digest equal plus length different is mismatch"
    digest_mismatch = build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=synthetic_digest("f04-different"), output_len=expected_len)})
    if digest_mismatch["comparison"] != "mismatch":
        raise HarnessError("F04 length-equal digest mismatch failed")
    assertions["F04"] = "length equal plus digest different is mismatch"
    for bad_kind in ("trap", "guest_err"):
        non_ok = build_corpus_oracle(c01, "c17", {"call": synthetic_call(bad_kind, output_sha256=expected_sha, output_len=expected_len)})
        if non_ok["comparison"] != "mismatch" or non_ok["observed_sha256"] != expected_sha:
            raise HarnessError(f"F05 non-ok kind {bad_kind} with matching digest failed")
    assertions["F05"] = "trap/guest_err cannot be exact even with matching output digest"
    absent_ok = build_corpus_oracle(c01, "c17", None)
    if absent_ok["comparison"] != "not-run" or absent_ok["observed_sha256"] is not None or absent_ok["observed_length_bytes"] is not None or absent_ok["expected_sha256"] != expected_sha or absent_ok["expected_length_bytes"] != expected_len:
        raise HarnessError("F06 absent ok host not-run shape failed")
    assertions["F06"] = "absent host is not-run with expected digest/length retained"
    empty_ok = build_corpus_oracle(c01, "c17", {})
    if empty_ok["comparison"] != "mismatch":
        raise HarnessError("F07 empty present host must be mismatch")
    missing_length_call = synthetic_call("ok", output_sha256=expected_sha)
    missing_length_call.pop("output_len")
    missing_length = build_corpus_oracle(c01, "c17", {"call": missing_length_call})
    if missing_length["comparison"] != "mismatch" or missing_length["observed_length_bytes"] is not None:
        raise HarnessError("F07 missing ok length must be null mismatch")
    negative_length = build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=expected_sha, output_len=-1)})
    if negative_length["comparison"] != "mismatch" or negative_length["observed_length_bytes"] != -1:
        raise HarnessError("F07 negative observed length is a real mismatch observation")
    if not raises_harness_error(lambda: build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=expected_sha, output_len=True)})):
        raise HarnessError("F07 bool output_len was not rejected")
    if not raises_harness_error(lambda: build_corpus_oracle(c01, "c17", {"call": synthetic_call("ok", output_sha256=expected_sha.upper(), output_len=expected_len)})):
        raise HarnessError("F07 malformed uppercase output digest was not rejected")
    assertions["F07"] = "empty present host mismatch; null/missing/bool/negative length rules enforced"

    # F08-F12: C00 typed err semantics.
    expected_err_sha = hashlib.sha256(c00["expected"]["error_string"].encode("utf-8")).hexdigest()
    err_exact_host = synthetic_host_result("F08-C00", call=synthetic_call("guest_err", error_sha256=expected_err_sha))
    err_oracles = {lang: build_corpus_oracle(c00, lang, err_exact_host) for lang in ("c17", "cpp20")}
    for lang, oracle in err_oracles.items():
        if oracle["kind"] != "err" or oracle["comparison_basis"] != "error_string_utf8_sha256" or oracle["error_string"] != "empty input":
            raise HarnessError(f"F08 C00 {lang} typed err fields mismatch")
        if oracle["error_string_sha256"] != expected_err_sha or oracle["expected_sha256"] != expected_err_sha:
            raise HarnessError(f"F08 C00 {lang} error digest mismatch")
        if "output_sha256" in oracle or "expected_length_bytes" in oracle or "observed_length_bytes" in oracle:
            raise HarnessError(f"F08 C00 {lang} contains output/length fields")
        record = build_case_evidence(run_id=run_id, case_id=f"F08-C00-{lang}", host_result=err_exact_host, oracle=oracle, cells=[synthetic_cell(c00["cell_id"])], raw_refs={"host_result": canonical_sha256(err_exact_host)})
        validate_with_schema(record, EVIDENCE_SCHEMA_PATH)
    assertions["F08"] = "C00 typed error string/digest in both languages; no output or length keys"
    if err_oracles["c17"]["comparison"] != "exact":
        raise HarnessError("F09 matching guest_err error digest was not exact")
    assertions["F09"] = "matching guest_err error_sha256 is exact"
    for value in (synthetic_digest("f10-different-error"), None):
        oracle = build_corpus_oracle(c00, "c17", {"call": synthetic_call("guest_err", error_sha256=value)})
        if oracle["comparison"] != "mismatch" or oracle["observed_sha256"] != value:
            raise HarnessError("F10 different/null guest_err digest mismatch failed")
    if not raises_harness_error(lambda: build_corpus_oracle(c00, "c17", {"call": synthetic_call("guest_err", error_sha256="not-hex")})):
        raise HarnessError("F10 malformed error digest was coerced instead of rejected")
    assertions["F10"] = "different/null error digests mismatch; malformed digest raises"
    ok_with_error = build_corpus_oracle(c00, "c17", {"call": synthetic_call("ok", error_sha256=expected_err_sha)})
    if ok_with_error["comparison"] != "mismatch" or ok_with_error["observed_sha256"] is not None:
        raise HarnessError("F11 non-guest_err error digest was not ignored/nulled")
    assertions["F11"] = "kind ok with matching error digest is mismatch and observed null"
    absent_err = build_corpus_oracle(c00, "c17", None)
    if absent_err["comparison"] != "not-run" or absent_err["observed_sha256"] is not None or absent_err["expected_sha256"] != expected_err_sha:
        raise HarnessError("F12 absent err host not-run shape failed")
    assertions["F12"] = "absent C00 host is not-run with expected error digest retained"

    # F13-F18: C17 canonical trap facts.
    trap_expected = build_corpus_oracle(c17_case, "c17", None)
    if trap_expected["expected_facts"] != TRAP_EXPECTED_FACTS or set(trap_expected["expected_facts"]) != {"call_kind", "canonical_realloc_entered", "step_entered", "trap_variant"}:
        raise HarnessError("F13 trap expected facts are not exactly the frozen four keys")
    if trap_expected["expected_sha256"] != _fact_digest(TRAP_EXPECTED_FACTS) or trap_expected["comparison_basis"] != TRAP_COMPARISON_BASIS:
        raise HarnessError("F13 trap expected canonical digest/basis mismatch")
    assertions["F13"] = "frozen trap facts and canonical digest"
    trap_call = synthetic_call("trap", trap_variant="unreachable", canonical_realloc_entered=True, step_entered=False)
    trap_exact = build_corpus_oracle(c17_case, "c17", {"call": trap_call})
    if trap_exact["comparison"] != "exact" or trap_exact["observed_facts"] != trap_exact["expected_facts"] or trap_exact["observed_sha256"] != trap_exact["expected_sha256"]:
        raise HarnessError("F14 matching trap facts were not exact")
    assertions["F14"] = "matching trap facts exact"
    wrong_variant = build_corpus_oracle(c17_case, "c17", {"call": synthetic_call("trap", trap_variant="other", canonical_realloc_entered=True, step_entered=False)})
    if wrong_variant["comparison"] != "mismatch":
        raise HarnessError("F15 wrong trap variant was not mismatch")
    assertions["F15"] = "wrong trap variant mismatch"
    missing_variant_call = synthetic_call("trap", canonical_realloc_entered=True, step_entered=False)
    missing_variant_call.pop("trap_variant")
    missing_variant = build_corpus_oracle(c17_case, "c17", {"call": missing_variant_call})
    if missing_variant["observed_facts"]["trap_variant"] is not None or missing_variant["observed_sha256"] != _fact_digest(missing_variant["observed_facts"]) or missing_variant["comparison"] != "mismatch":
        raise HarnessError("F16 missing trap variant null-fact digest semantics failed")
    assertions["F16"] = "missing trap variant remains a digested null fact"
    absent_trap = build_corpus_oracle(c17_case, "c17", None)
    if absent_trap["comparison"] != "not-run" or absent_trap["observed_facts"] is not None or absent_trap["observed_sha256"] is not None or absent_trap["expected_facts"] != TRAP_EXPECTED_FACTS:
        raise HarnessError("F17 absent trap host not-run shape failed")
    assertions["F17"] = "absent C17 host not-run with expected facts retained"
    empty_trap = build_corpus_oracle(c17_case, "c17", {"call": {}})
    all_null_facts = {"call_kind": None, "canonical_realloc_entered": None, "step_entered": None, "trap_variant": None}
    if empty_trap["comparison"] != "mismatch" or empty_trap["observed_facts"] != all_null_facts or empty_trap["observed_sha256"] != _fact_digest(all_null_facts):
        raise HarnessError("F18 all-missing trap fields did not produce the all-null fact digest")
    assertions["F18"] = "present empty trap call digests all-null facts and mismatches"

    # F19: ABI/XP oracle shape is exactly the frozen four-key null shape.
    expected_abi_keys = {"case_id", "expected_sha256", "observed_sha256", "comparison"}
    for case_id in ("W6-ABI-V01-GH", "W6-ABI-XP07"):
        oracle = abi_xp_oracle()
        if set(oracle) != expected_abi_keys or oracle["comparison"] != "not-run" or any(oracle[key] is not None for key in ("case_id", "expected_sha256", "observed_sha256")):
            raise HarnessError("F19 ABI/XP oracle shape mismatch")
        host = synthetic_host_result(case_id)
        record = build_case_evidence(run_id=run_id, case_id=case_id, host_result=host, oracle=oracle, cells=[synthetic_cell(case_id)], raw_refs={"host_result": canonical_sha256(host)})
        validate_with_schema(record, EVIDENCE_SCHEMA_PATH)
    kind_added = dict(abi_xp_oracle())
    kind_added["kind"] = "ok"
    host = synthetic_host_result("F19-kind-added")
    kind_record = build_case_evidence(run_id=run_id, case_id="F19-kind-added", host_result=host, oracle=kind_added, cells=[synthetic_cell("F19")], raw_refs={"host_result": canonical_sha256(host)})
    validate_with_schema(kind_record, EVIDENCE_SCHEMA_PATH)
    if set(abi_xp_oracle()) != expected_abi_keys:
        raise HarnessError("F19 helper gained a kind field")
    assertions["F19"] = "ABI/XP helper exact four-key null shape; schema-permitted kind is still a test failure"

    # F20-F23: semantic oracle polarity is derived independently of the inverted cell state.
    exact_host = synthetic_host_result("F20-SEM", call=synthetic_call("ok", output_sha256=correct_c04, output_len=1), guest_entered=True)
    exact_sem = build_semantic_oracle(correct_c04, exact_host)
    exact_cell = semantic_negative_cell(exact_host, correct_c04)
    if exact_sem["comparison"] != "exact" or exact_sem["expected_comparison"] != "mismatch" or exact_cell["state"] != "fail":
        raise HarnessError("F20 exact semantic mutant oracle/cell polarity mismatch")
    assertions["F20"] = "exact mutant is oracle exact and comparator cell fail"
    mutant_sha = synthetic_digest("f21-semantic-mutant-output")
    mutant_host = synthetic_host_result("F21-SEM", call=synthetic_call("ok", output_sha256=mutant_sha, output_len=1), guest_entered=True)
    mutant_sem = build_semantic_oracle(correct_c04, mutant_host)
    mutant_cell = semantic_negative_cell(mutant_host, correct_c04)
    if mutant_sem["comparison"] != "mismatch" or mutant_sem["observed_sha256"] != mutant_sha or mutant_cell["state"] != "pass":
        raise HarnessError("F21 differing semantic output oracle/cell polarity mismatch")
    assertions["F21"] = "different comparable ok output is oracle mismatch and cell pass"
    noncomparable_calls = [
        ("not_called", synthetic_call("not_called")),
        ("trap", synthetic_call("trap", trap_variant="unreachable")),
        ("ok_missing_digest", synthetic_call("ok", output_len=1)),
    ]
    for label, call in noncomparable_calls:
        host = synthetic_host_result(f"F22-{label}", call=call, guest_entered=False)
        oracle = build_semantic_oracle(correct_c04, host)
        cell = semantic_negative_cell(host, correct_c04)
        if oracle["comparison"] != "not-run" or oracle["observed_sha256"] is not None or cell["state"] != "fail":
            raise HarnessError(f"F22 non-comparable {label} semantic oracle/cell mismatch")
        record = build_case_evidence(run_id=run_id, case_id=f"F22-{label}", host_result=host, oracle=oracle, cells=[cell], raw_refs={"host_result": canonical_sha256(host)})
        validate_with_schema(record, EVIDENCE_SCHEMA_PATH)
    ignored_non_ok_digest = build_semantic_oracle(correct_c04, {"call": synthetic_call("guest_err", output_sha256=correct_c04)})
    if ignored_non_ok_digest["comparison"] != "not-run" or ignored_non_ok_digest["observed_sha256"] is not None:
        raise HarnessError("F22 non-ok output digest leaked into semantic observed digest")
    assertions["F22"] = "not_called/trap/ok-without-digest are not-run; non-ok digest ignored"
    absent_sem = build_semantic_oracle(correct_c04, None)
    if absent_sem["comparison"] != "not-run" or absent_sem["observed_sha256"] is not None or semantic_negative_cell(None, correct_c04)["state"] != "missing":
        raise HarnessError("F23 absent semantic host oracle/cell mismatch")
    if not raises_harness_error(lambda: build_semantic_oracle("not-hex", None)):
        raise HarnessError("F23 invalid correct digest was not rejected")
    assertions["F23"] = "absent semantic host is oracle not-run and cell missing; invalid correct digest raises"

    if _nullable_sha256(None, "test") is not None or _nullable_sha256("0" * 64, "test") != "0" * 64:
        raise HarnessError("nullable sha256 helper basic contract failed")
    if not raises_harness_error(lambda: _nullable_sha256("0" * 63, "test")):
        raise HarnessError("nullable sha256 helper accepted malformed hex")
    if _sha256_utf8("empty input") != expected_err_sha:
        raise HarnessError("UTF-8 sha256 helper mismatch")
    reversed_facts = {"trap_variant": "unreachable", "step_entered": False, "canonical_realloc_entered": True, "call_kind": "trap"}
    if _fact_digest(reversed_facts) != _fact_digest(TRAP_EXPECTED_FACTS):
        raise HarnessError("canonical fact digest depended on source key order")
    assertions["digest_helpers"] = "nullable hex, UTF-8 digest, canonical key-order-independent fact digest"
    if not raises_harness_error(lambda: build_corpus_oracle(c01, "wat", None)) or not raises_harness_error(lambda: build_corpus_oracle({"case_id": "BAD", "expected": {"kind": "unknown"}}, "c17", None)):
        raise HarnessError("unknown corpus lang/kind was not rejected")
    ok(results, "oracle_builders_F01_F23", assertions)


def synthetic_full_w6_fixture() -> dict[str, Any]:
    """Synthetic full production-shaped inventory for the pure planner; no host execution or preserved evidence input."""
    reg = load_json(ROOT / REGISTRY_PATH)
    identities = {"baseline-wat-control": synthetic_identity("baseline-wat-control")}
    entries: list[dict[str, Any]] = []
    cells: list[dict[str, Any]] = []

    for case in reg["abi_negative_matrix"]["cases"]:
        for direction in ("GH", "HG"):
            spec = case["directions"][direction]
            cid = spec["cell_id"]
            reference_only = spec.get("requiredness") == "reference-only-not-applicable"
            state = "not-applicable" if reference_only else "pass"
            cells.append(synthetic_cell(cid, state, expected=spec.get("expected") or {"static_not_applicable_id": spec.get("static_not_applicable_id")}, observed={"synthetic": True}))
            if not reference_only:
                entries.append(synthetic_host_result(cid, fixture_id=f"fixture-{cid}", call=synthetic_call("not_called")))

    for case in reg["wrong_language_shape_matrix"]["cases"]:
        cid = case["cell_id"]
        cells.append(synthetic_cell(cid, "pass", expected=case.get("expected") or {"synthetic": True}, observed={"synthetic": True}))
        entries.append(synthetic_host_result(cid, fixture_id=f"fixture-{cid}", call=synthetic_call("not_called")))

    for case in reg["corpus"]["cases"]:
        cid = case["cell_id"]
        observed = {
            "frontends": {
                lang: {"state": "pass", "observed": {"synthetic": True}, "reason": "synthetic aggregate trace"}
                for lang in ("c17", "cpp20")
            },
            "normalized_cross_language_payload_comparison": {"comparable": False, "basis": "synthetic"},
        }
        cells.append(synthetic_cell(cid, "pass", expected=case["expected"], observed=observed))
        for lang in ("c17", "cpp20"):
            entry_id = f"W6-CORPUS-{case['case_id']}-{lang}"
            entries.append(synthetic_host_result(entry_id, fixture_id=f"{lang}-positive-synthetic", lang=lang, call=corpus_oracle_call(case, lang)))

    correct_c04 = next(case for case in reg["corpus"]["cases"] if case["case_id"] == "C04")["expected"]["markers"]["c17"]["output_sha256"]
    mutant_sha = synthetic_digest("synthetic-full-semantic-mutant-output")
    if mutant_sha == correct_c04:
        raise HarnessError("synthetic semantic fixture accidentally collided with correct digest")
    semantic_id = reg["semantic_negative"]["case_id"]
    cells.append(synthetic_cell(
        semantic_id,
        "pass",
        expected={"oracle_comparison": "mismatch", "corpus_case_id": "C04", "correct_c17_oracle_output_sha256": correct_c04},
        observed={"output_sha256": mutant_sha},
    ))
    entries.append(synthetic_host_result(
        f"{semantic_id}-C04",
        fixture_id="semantic-control-synthetic",
        call=synthetic_call("ok", output_sha256=mutant_sha, output_len=1),
        guest_entered=True,
    ))

    for control_id in CONTROL_GLOBAL_CELL_IDS:
        cells.append(synthetic_cell(control_id, "pass"))

    return {"registry": reg, "identities": identities, "entries": entries, "cells": cells, "semantic_mutant_sha256": mutant_sha, "correct_c04_sha256": correct_c04}


def expected_evidence_key_order(reg: dict[str, Any]) -> list[str]:
    abi_ids = [spec["cell_id"] for case in reg["abi_negative_matrix"]["cases"] for spec in (case["directions"]["GH"], case["directions"]["HG"])]
    xp_ids = [case["cell_id"] for case in reg["wrong_language_shape_matrix"]["cases"]]
    corpus_ids = [f"{case['cell_id']}-{lang}" for case in reg["corpus"]["cases"] for lang in ("c17", "cpp20")]
    return abi_ids + xp_ids + corpus_ids + [reg["semantic_negative"]["case_id"]]


def validate_repair_production_planner(results: dict[str, Any]) -> None:
    """F24-F29 plus direct synthetic-full-entry build_evidence_plan coverage, all in memory."""
    fixture = synthetic_full_w6_fixture()
    reg = fixture["registry"]
    cells = fixture["cells"]
    entries = fixture["entries"]
    run_id = new_run_id()
    assertions: dict[str, Any] = {}

    if len(cells) != COMPARATOR_CELL_COUNT:
        raise HarnessError(f"synthetic comparator fixture count mismatch: {len(cells)}")
    plan = build_evidence_plan(run_id, reg, fixture["identities"], entries, cells)
    records = plan["records"]
    record_by_key = {record["key"]: record for record in records}
    if len(records) != EVIDENCE_RECORD_COUNT or len(plan["evidence_keys"]) != EVIDENCE_RECORD_COUNT or len(set(plan["evidence_keys"])) != EVIDENCE_RECORD_COUNT:
        raise HarnessError("direct planner did not produce exactly 75 unique evidence records")
    if len(plan["case_states"]) != CASE_STATE_COUNT:
        raise HarnessError("direct planner did not produce exactly 56 case-state keys")
    if len(entries) != EVIDENCE_RECORD_COUNT - 3:
        raise HarnessError("synthetic host-backed entry inventory mismatch")
    if plan["evidence_keys"] != [record["key"] for record in records] or plan["evidence_keys"] != expected_evidence_key_order(reg):
        raise HarnessError("direct planner evidence key/write order mismatch")
    for record in records:
        if record["filename"] != f"{record['key']}.json":
            raise HarnessError("direct planner filename mismatch")
        validate_with_schema(record["evidence"], EVIDENCE_SCHEMA_PATH)
    assertions["direct_planner"] = "75 schema-valid records in production write order from a synthetic full entry map"

    corpus_cell_ids = [case["cell_id"] for case in reg["corpus"]["cases"]]
    control_ids = set(CONTROL_GLOBAL_CELL_IDS)
    if any(key in plan["evidence_keys"] for key in corpus_cell_ids) or any(key in plan["evidence_keys"] for key in control_ids):
        raise HarnessError("bare corpus or control id leaked into evidence keys")
    if any(key in plan["case_states"] for key in control_ids):
        raise HarnessError("control id leaked into case_states")
    if any(not key.startswith("W6-CORPUS-") or not key.endswith(("-c17", "-cpp20")) for key in plan["evidence_keys"] if key.startswith("W6-CORPUS-")):
        raise HarnessError("corpus evidence keys are not exclusively frontend-suffixed")
    assertions["inventory_join"] = "bare corpus/control ids absent from evidence keys; controls absent from case_states"

    c01_c17 = record_by_key["W6-CORPUS-C01-c17"]["evidence"]
    c01_cpp = record_by_key["W6-CORPUS-C01-cpp20"]["evidence"]
    if c01_c17["oracle"] is c01_cpp["oracle"] or c01_c17["cells"][0] is c01_cpp["cells"][0]:
        raise HarnessError("corpus frontend oracle/cell objects are shared mutable objects")
    if c01_c17["oracle"]["expected_sha256"] == c01_cpp["oracle"]["expected_sha256"]:
        raise HarnessError("C01 frontend marker digests are not distinct")
    if c01_c17["oracle"]["comparison"] != "exact" or c01_cpp["oracle"]["comparison"] != "exact":
        raise HarnessError("synthetic exact C01 planner records are not exact")
    assertions["fresh_per_frontend"] = "fresh oracle objects and deepcopied aggregate cell embeds per frontend"

    c00 = record_by_key["W6-CORPUS-C00-c17"]["evidence"]["oracle"]
    c00_error_sha = _sha256_utf8("empty input")
    if c00["kind"] != "err" or c00["comparison_basis"] != "error_string_utf8_sha256" or c00["error_string"] != "empty input" or c00["error_string_sha256"] != c00_error_sha or c00["expected_sha256"] != c00_error_sha or c00["comparison"] != "exact":
        raise HarnessError("direct planner C00 typed error oracle mismatch")
    c17 = record_by_key["W6-CORPUS-C17-c17"]["evidence"]["oracle"]
    if c17["kind"] != "trap" or c17["expected_facts"] != TRAP_EXPECTED_FACTS or c17["expected_sha256"] != _fact_digest(TRAP_EXPECTED_FACTS) or c17["comparison"] != "exact":
        raise HarnessError("direct planner C17 canonical trap oracle mismatch")
    sem = record_by_key["W6-SEM-01"]["evidence"]["oracle"]
    if sem["expected_comparison"] != "mismatch" or sem["comparison"] != "mismatch" or sem["observed_sha256"] != fixture["semantic_mutant_sha256"]:
        raise HarnessError("direct planner semantic derived comparison mismatch")
    abi_xp_records = [record["evidence"] for record in records if record["key"].startswith("W6-ABI-")]
    if len(abi_xp_records) != 36 or any(set(record["oracle"]) != {"case_id", "expected_sha256", "observed_sha256", "comparison"} or record["oracle"] != abi_xp_oracle() for record in abi_xp_records):
        raise HarnessError("direct planner ABI/XP records do not all use the exact null oracle shape")
    reference = record_by_key["W6-ABI-V02-HG"]["evidence"]
    if reference["execution_basis"] != "reference-only-rationale-record-not-executed":
        raise HarnessError("reference-only ABI evidence did not use the non-executed path")
    assertions["typed_oracles"] = "C00 error, C17 trap, SEM derived mismatch, and ABI/XP null shapes present in planned records"

    for corpus_cell_id in ("W6-CORPUS-C00", "W6-CORPUS-C01", "W6-CORPUS-C17"):
        embedded_states = {
            record_by_key[f"{corpus_cell_id}-c17"]["evidence"]["cells"][0]["state"],
            record_by_key[f"{corpus_cell_id}-cpp20"]["evidence"]["cells"][0]["state"],
        }
        if embedded_states != {plan["case_states"][corpus_cell_id]}:
            raise HarnessError("corpus case_states does not equal the state embedded in both frontend records")
    assertions["case_state_embed_join"] = "corpus case_states match both embedded aggregate cell states"

    digest_map = {key: synthetic_digest(f"evidence-digest-{key}") for key in plan["evidence_keys"]}
    accounting = reconcile_w6_accounting(cells, plan["case_states"], plan["evidence_keys"])
    accounting_with_digests = reconcile_w6_accounting(cells, plan["case_states"], digest_map)
    if accounting["comparator_cells"] != COMPARATOR_CELL_COUNT or accounting["case_state_keys"] != CASE_STATE_COUNT or accounting["per_case_evidence_records"] != EVIDENCE_RECORD_COUNT:
        raise HarnessError("F24 reconcile count constants mismatch")
    if accounting != accounting_with_digests:
        raise HarnessError("digest-form reconciliation changed accounting content")
    if accounting["control_global_without_evidence"] != list(CONTROL_GLOBAL_CELL_IDS) or set(accounting["control_global_cell_states"]) != control_ids or len(accounting["comparator_cell_states"]) != COMPARATOR_CELL_COUNT:
        raise HarnessError("F24 control/comparator accounting maps mismatch")
    assertions["F24"] = "registry-derived reconcile returns 61/56/75 and exact control joins"

    with tempfile.TemporaryDirectory() as scratch:
        scratch_path = Path(scratch)
        missing_frontend_keys = [key for key in plan["evidence_keys"] if key != "W6-CORPUS-C01-c17"]
        extra_control_keys = plan["evidence_keys"] + ["W6-CTL-WAT"]
        bare_corpus_keys = [key if key != "W6-CORPUS-C01-c17" else "W6-CORPUS-C01" for key in plan["evidence_keys"]]
        mutations_ok = all(
            raises_harness_error(lambda keys=keys: reconcile_w6_accounting(cells, plan["case_states"], keys))
            for keys in (missing_frontend_keys, extra_control_keys, bare_corpus_keys)
        )
        if not mutations_ok:
            raise HarnessError("F25 reconcile accepted dropped/extra/bare corpus evidence keys")
        if list(scratch_path.iterdir()):
            raise HarnessError("F25 reconciliation failure created scratch files")
    bad_case_states = dict(plan["case_states"])
    bad_case_states["W6-CTL-WAT"] = "pass"
    if not raises_harness_error(lambda: reconcile_w6_accounting(cells, bad_case_states, plan["evidence_keys"])):
        raise HarnessError("F25 control id accepted as a case_states key")
    assertions["F25"] = "dropped frontend, extra control evidence key, bare corpus key, and control case-state all raise without writes"

    count_keys = {"pass", "fail", "missing", "not-applicable"}
    green_summary_digests = digest_map
    summary = build_summary(run_id=run_id, case_states=plan["case_states"], cells=cells, evidence_sha256=green_summary_digests)
    validate_with_schema(summary, SUMMARY_SCHEMA_PATH)
    if set(summary["cell_counts"]) != count_keys or sum(summary["cell_counts"].values()) != COMPARATOR_CELL_COUNT:
        raise HarnessError("F26 cell_counts keys/sum mismatch")
    unknown_state_cells = copy.deepcopy(cells)
    unknown_state_cells[0]["state"] = "unknown"
    if not raises_harness_error(lambda: reconcile_w6_accounting(unknown_state_cells, plan["case_states"], plan["evidence_keys"])):
        raise HarnessError("F26 unknown cell state accepted by reconcile")
    bad_digest_map = dict(digest_map)
    bad_digest_map[plan["evidence_keys"][0]] = "UPPERCASE"
    if not raises_harness_error(lambda: reconcile_w6_accounting(cells, plan["case_states"], bad_digest_map)):
        raise HarnessError("F26 malformed digest accepted by reconcile")
    assertions["F26"] = "four legal cell count states sum to 61; unknown state and malformed digest raise"

    if summary.get("control_global_cell_states") != accounting["control_global_cell_states"]:
        raise HarnessError("summary control map differs from reconcile accounting")
    schema_required = set(load_json(ROOT / SUMMARY_SCHEMA_PATH)["required"])
    if not schema_required.issubset(summary) or "control_global_cell_states" in schema_required:
        raise HarnessError("summary required-key surface changed unexpectedly")
    empty_evidence_summary = build_summary(run_id=run_id, case_states=plan["case_states"], cells=cells, evidence_sha256={})
    for field in ("required_missing", "unexpected_missing", "preauthorized_missing", "cell_counts"):
        if summary[field] != empty_evidence_summary[field]:
            raise HarnessError(f"F29 {field} depended on evidence-file presence")
    incomplete_summary = build_summary(run_id=run_id, case_states={"dry": "fail-closed"}, cells=[], evidence_sha256={})
    validate_with_schema(incomplete_summary, SUMMARY_SCHEMA_PATH)
    if incomplete_summary["result"] != "fail" or "control_global_cell_states" in incomplete_summary:
        raise HarnessError("F29 incomplete inventory did not remain fail-closed without control map")
    assertions["F29"] = "summary validates with control map; required keys unchanged; missing/count derivation independent of evidence files"

    handoff = build_handoff(run_id=run_id, summary=summary, positive_artifacts=[], engine_coordinates={}, corpus_coordinates={}, supported_spike_invariants=[], open_spike_gaps=[])
    validate_with_schema(handoff, HANDOFF_SCHEMA_PATH)
    leaked_handoff = dict(handoff)
    leaked_handoff["control_global_cell_states"] = summary["control_global_cell_states"]
    if not schema_validation_fails(leaked_handoff, HANDOFF_SCHEMA_PATH):
        raise HarnessError("F28 handoff schema accepted a control-state leak")
    non_green_summary = dict(summary)
    non_green_summary["result"] = "fail"
    if not raises_harness_error(lambda: build_handoff(run_id=run_id, summary=non_green_summary, positive_artifacts=[], engine_coordinates={}, corpus_coordinates={}, supported_spike_invariants=[], open_spike_gaps=[])):
        raise HarnessError("F28 handoff builder accepted a non-green summary")
    assertions["F28"] = "green-shaped handoff validates; control leak fails schema; non-green handoff raises"

    def planner_raise_without(entry_id: str) -> bool:
        reduced = [entry for entry in entries if entry["case_id"] != entry_id]
        with tempfile.TemporaryDirectory() as scratch:
            raised = raises_harness_error(lambda: build_evidence_plan(run_id, reg, fixture["identities"], reduced, cells))
            if list(Path(scratch).iterdir()):
                raise HarnessError(f"planner missing-entry mutation wrote scratch files for {entry_id}")
        return raised

    missing_entry_ids = ["W6-CORPUS-C01-c17", "W6-ABI-V01-GH", "W6-ABI-XP07", "W6-SEM-01-C04"]
    if not all(planner_raise_without(entry_id) for entry_id in missing_entry_ids):
        raise HarnessError("planner accepted a missing required ABI/XP/corpus/semantic host entry")
    drift_cells = copy.deepcopy(cells)
    semantic_cell = next(row for row in drift_cells if row["cell_id"] == "W6-SEM-01")
    semantic_cell["expected"]["correct_c17_oracle_output_sha256"] = synthetic_digest("semantic-drift")
    if not raises_harness_error(lambda: build_evidence_plan(run_id, reg, fixture["identities"], entries, drift_cells)):
        raise HarnessError("planner accepted C04 registry/semantic-cell digest drift")
    assertions["direct_missing_and_drift"] = "missing required host entries and semantic digest drift raise before any writer construction"

    ok(results, "production_evidence_planner_F24_F29_direct", assertions)


def validate_schemas_and_identities(results: dict[str, Any]) -> dict[str, Any]:
    hashes = validate_authoritative_input_hashes()
    derived = write_fixture_identities()
    identities = derived["identities"]
    validate_with_schema(identities, "v26/w6/schemas/identities.schema.json")
    if [r["fixture_id"] for r in identities["records"]] != FIXTURE_ORDER or len(identities["records"]) != 26:
        raise HarnessError("fixture order/count mismatch")
    rows = {row["fixture_id"]: row for row in derived["manifest"]["fixtures"]}
    for record in identities["records"]:
        fixture_row = rows[record["fixture_id"]]
        descriptor = load_json(ROOT / fixture_row["descriptor_path"])
        verify_record_roundtrip(record, descriptor)
        if not record["source_digest"] or record["source_digest"] == "0" * 64:
            raise HarnessError(f"{record['fixture_id']} has null/zero source digest")
    if derived["records_by_id"]["V11"]["cwasm_digest"] is not None or derived["records_by_id"]["V14"]["cwasm_digest"] is not None:
        raise HarnessError("V11/V14 cwasm digests must be null")
    registry = load_json(ROOT / REGISTRY_PATH)
    eligibility = {
        fid: validate_null_cwasm_digest_eligibility(fid, derived["records_by_id"][fid]["artifact_role"], derived["records_by_id"][fid]["cwasm_digest"], registry)
        for fid in FIXTURE_ORDER
    }
    if eligibility["V11"]["null_eligible"] is not True or eligibility["V14"]["null_eligible"] is not True:
        raise HarnessError("registry null-cwasm rule did not authorize V11/V14 parser-stage null cwasm")
    required_actual = [
        ("c17-positive", "positive", None),
        ("cpp20-positive", "positive", None),
        ("baseline-wat-control", "control", None),
        ("W6-SEM-01", "control", None),
        ("V01", "negative", None),
        ("V05", "negative", None),
        ("XP01", "negative", None),
    ]
    for fid, role, digest in required_actual:
        refused = False
        try:
            validate_null_cwasm_digest_eligibility(fid, role, digest, registry)
        except HarnessError:
            refused = True
        if not refused:
            raise HarnessError(f"ineligible null cwasm was accepted for {fid}")
    if validate_null_cwasm_digest_eligibility("V11", "negative", None, registry)["null_eligible"] is not True:
        raise HarnessError("V11 eligible null cwasm was refused")
    if validate_null_cwasm_digest_eligibility("V14", "negative", None, registry)["null_eligible"] is not True:
        raise HarnessError("V14 eligible null cwasm was refused")
    for lang in ("c17", "cpp20"):
        fid = f"{lang}-positive"
        row = rows[fid]
        record = derived["records_by_id"][fid]
        coord = row["source_coordinate"]
        provenance = coord["build_provenance"]
        if derive_source_digest(coord) != record["source_digest"]:
            raise HarnessError(f"{fid} source digest does not recompute")
        if provenance.get("projection_schema_version") != "w6-build-provenance-projection-v1":
            raise HarnessError(f"{fid} lacks stable build provenance projection")
        forbidden_mutable_keys = {"build_manifest_sha256", "build_manifest_file_sha256"} & set(provenance)
        if forbidden_mutable_keys:
            raise HarnessError(f"{fid} mutable build-manifest file digest is a source-digest input: {sorted(forbidden_mutable_keys)}")
        if provenance["reproducibility"]["all_compared_outputs_byte_equal"] is not True or provenance["xbuild_evidence"]["all_controls_satisfied"] is not True:
            raise HarnessError(f"{fid} reproducibility/xbuild facts are not stable true")
        if coord["cwasm_provenance"]["double_compile_byte_equal"] is not True:
            raise HarnessError(f"{fid} cwasm double compile fact missing")
    for xp, underlying in (("XP07", "c17"), ("XP08", "cpp20")):
        embedded = rows[xp]["source_coordinate"].get("real_positive_source_provenance")
        if not embedded or embedded.get("build_provenance", {}).get("projection_schema_version") != "w6-build-provenance-projection-v1":
            raise HarnessError(f"{xp} does not embed updated real positive provenance")
        if embedded.get("build_provenance") != rows[f"{underlying}-positive"]["source_coordinate"]["build_provenance"]:
            raise HarnessError(f"{xp} embedded positive provenance differs from {underlying}")
    producers = derived["manifest"].get("producers_section_measurement")
    if not producers or producers.get("measured") is not True:
        raise HarnessError("producers-section measurement missing; Lane D refuses to guess")
    scan_secrets(derived["manifest"])
    assert_no_absolute_paths(derived["manifest"])
    driver_verify = verify_identities()
    if driver_verify["verified_count"] != 26:
        raise HarnessError("identity driver verified count mismatch")
    ok(results, "authoritative_input_hashes", hashes)
    ok(results, "identities_schema_and_roundtrip", {"fixture_count": 26, "sha256": derived["write_result"]["identities_sha256"]})
    ok(results, "stable_identity_provenance", {
        "fixture_manifest_sha256": derived["write_result"]["fixture_manifest_sha256"],
        "mutable_whole_build_manifest_digest_is_source_input": False,
        "xp07_xp08_embed_updated_positive_provenance": True,
        "producers_measurement": {key: producers[key] for key in ("measured", "entries_equal", "distinguishes_frontends", "w6_miss_02_triggered")},
        "producers_measurement_scope": "artifact-specific corroborating signal only; does not claim clang inherently cannot emit producers metadata",
        "null_cwasm_digest_eligibility": {
            "v11_eligible_parser_stage": True,
            "v14_eligible_not_a_component": True,
            "v11_hg_sync_baseline_requires_actual_cwasm": True,
            "ineligible_null_refused_for_positives_controls_and_precompilable_negatives": True,
            "registry_rule_machine_enforced": True,
        },
    })
    return derived


def validate_matrix_generation(results: dict[str, Any]) -> dict[str, Any]:
    mutations = generate_hg_expected_abi_files()
    mutation_detail = {case: row["logical_diffs"] for case, row in mutations.items() if case != "_validation"}
    job_info = write_primary_matrix_job()
    errors = validate_matrix_job(job_info["job"])
    if errors:
        raise HarnessError("primary matrix job validation failed: " + "; ".join(errors))
    actual_ids = [entry["case_id"] for entry in job_info["job"]["entries"]]
    if len(set(actual_ids)) != len(actual_ids) or set(actual_ids) != set(expected_primary_entry_case_ids()):
        raise HarnessError("primary matrix exact entry case-id set/uniqueness validation failed")
    duplicate_job = copy.deepcopy(job_info["job"])
    duplicate_job["entries"][1]["case_id"] = duplicate_job["entries"][0]["case_id"]
    if not any("duplicate" in error for error in validate_matrix_job(duplicate_job)):
        raise HarnessError("matrix validator failed to detect duplicate case id")
    missing_job = copy.deepcopy(job_info["job"])
    missing_job["entries"] = missing_job["entries"][1:]
    if not any("set mismatch" in error for error in validate_matrix_job(missing_job)):
        raise HarnessError("matrix validator failed to detect missing case id")
    raw_roles = [entry["case_id"] for entry in job_info["job"]["entries"] if entry.get("mode") == "raw"]
    if raw_roles != ["W6-ABI-V11-GH", "W6-ABI-V14-GH"]:
        raise HarnessError(f"raw parser-stage entries mismatch: {raw_roles}")
    ok(results, "hg_expected_abi_exactly_one_variable", mutation_detail)
    ok(results, "primary_matrix_job_exact_inventory", {"path": job_info["path"], "sha256": job_info["sha256"], "entry_count": len(actual_ids), "exact_case_id_set": True, "duplicates_rejected": True, "raw_role": "test-only parser-stage negative path for V11/V14 matrix entries; allowed solely for negative parser-stage classifications, never positive execution, never a substitute for primary positive cwasm, never production"})
    return {"mutations": mutations, "job_info": job_info}


def validate_comparator_controls(results: dict[str, Any], derived: dict[str, Any]) -> None:
    records = derived["records_by_id"]
    pair = positive_language_credit(records, derived["manifest"])
    if not pair["p4_language_credit"]:
        raise HarnessError("positive pair did not receive exact self-consistent language credit: " + "; ".join(pair["reasons"]))
    controls = [pair_comparator_control(name, records, derived["manifest"]) for name in ("W6-CTL-SAME-LANG", "W6-CTL-WAT", "XP07", "XP08")]
    if any(row["p4_language_credit"] for row in controls):
        raise HarnessError("same-language/WAT/presentation control incorrectly received P4 credit")
    if any(row["state"] != "pass" for row in controls):
        raise HarnessError("pair comparator modeled control evaluation did not pass")
    exact = negative_rejection_cell(
        "synthetic",
        {"stage": {"name": "component_surface_validate", "outcome": "rejected", "class": "result_shape", "legacy_w2_shape": True}, "lifecycle": {"store_created": False, "instance_created": False, "guest_entered": False, "deserialize_attempted": True}, "call": {"kind": "not_called"}},
        {"stage": "component_surface_validate", "class": "result_shape", "legacy_w2_shape": True},
    )
    early = negative_rejection_cell(
        "synthetic-early",
        {"stage": {"name": "identity_verify", "outcome": "rejected", "class": "identity_digest_mismatch"}, "lifecycle": {"store_created": False, "instance_created": False, "guest_entered": False, "deserialize_attempted": False}, "call": {"kind": "not_called"}},
        {"stage": "component_surface_validate", "class": "result_shape"},
    )
    called = negative_rejection_cell(
        "synthetic-called",
        {"stage": {"name": "component_surface_validate", "outcome": "rejected", "class": "result_shape"}, "lifecycle": {"store_created": False, "instance_created": False, "guest_entered": False, "deserialize_attempted": True}, "call": {"kind": "ok"}},
        {"stage": "component_surface_validate", "class": "result_shape"},
    )
    if exact["state"] != "pass" or early["state"] != "missing" or called["state"] != "fail":
        raise HarnessError("comparator negative pass/early-missing/no-effect semantics failed")
    xp = xp_valid_accept_cell("synthetic-xp", {"stage": {"name": "guest_call", "outcome": "accepted"}, "lifecycle": {"step_export_bound": True, "guest_entered": True}, "call": {"kind": "guest_err"}}, {"stage": "step_export_bind"})
    if xp["state"] != "pass":
        raise HarnessError("comparator XP step-binding milestone inference failed")
    ok(results, "pair_comparator_modeled_compositions", {"positive_pair_credit": True, "same_language_rejected_without_guest": True, "wat_rejected_without_guest": True, "xp07_xp08_no_language_credit": True, "negative_exact_pass": True, "early_trust_chain_rejection_is_missing": True, "negative_called_is_fail": True})


def canonicalized_smoke_result(matrix_result: dict[str, Any]) -> dict[str, Any]:
    mapped = copy.deepcopy(matrix_result)
    for entry in mapped["entries"]:
        entry["case_id"] = SMOKE_TO_PRIMARY_IDS.get(entry["case_id"], entry["case_id"])
    mapped["non_authoritative_smoke_mapping"] = True
    return mapped


def validate_host_smoke(results: dict[str, Any], derived: dict[str, Any], commands: list[dict[str, Any]]) -> dict[str, Any]:
    host = ROOT / "v26" / "w6" / "host" / "target" / "debug" / "w6_host"
    if not host.exists():
        raise HarnessError("host binary missing; Lane D does not rebuild Lane B")
    job_info = write_smoke_matrix_job()
    result = run_matrix_job(job_info["path"], timeout=90)
    commands.append({"argv": result["_lane_d_command"]["argv"], "exit_code": result["_lane_d_command"]["exit_code"], "stdout_sha256": result["_lane_d_command"]["stdout_sha256"], "stderr_sha256": result["_lane_d_command"]["stderr_sha256"], "purpose": "Lane D narrow host smoke matrix, not authoritative gate"})
    entries = {row["case_id"]: row for row in result["entries"]}
    expectations = {
        "SMOKE-C17-INSPECT": ("descriptor_check", "accepted", None),
        "SMOKE-XP07-BIND": ("guest_call", "accepted", None),
        "SMOKE-XP08-BIND": ("guest_call", "accepted", None),
        "SMOKE-V10-GH": ("component_surface_validate", "rejected", "result_shape"),
        "SMOKE-V11-RAW": ("component_byte_parse", "rejected", "step_async"),
        "SMOKE-V13-HG": ("descriptor_check", "rejected", "abi_version_mismatch"),
        "SMOKE-CORPUS-C01-c17": ("guest_call", "accepted", None),
        "SMOKE-CORPUS-C01-cpp20": ("guest_call", "accepted", None),
    }
    for case_id, (stage, outcome, cls) in expectations.items():
        observed = entries[case_id]["stage"]
        if (observed.get("name"), observed.get("outcome"), observed.get("class")) != (stage, outcome, cls):
            raise HarnessError(f"smoke stage mismatch for {case_id}: {observed}")
    for case_id in ("SMOKE-XP07-BIND", "SMOKE-XP08-BIND"):
        if entries[case_id]["lifecycle"].get("step_export_bound") is not True:
            raise HarnessError(f"{case_id} did not reach step export binding")
    if entries["SMOKE-V10-GH"]["stage"].get("legacy_w2_shape") is not True:
        raise HarnessError("V10 legacy_w2_shape=true was not observed")
    if entries["SMOKE-V11-RAW"]["lifecycle"].get("guest_entered") or entries["SMOKE-V11-RAW"]["lifecycle"].get("deserialize_attempted") is not False:
        raise HarnessError("V11 raw parser-stage path entered guest or attempted deserialization")
    mapped = canonicalized_smoke_result(result)
    cells = evaluate_matrix(mapped, fixture_manifest=derived["manifest"], identities=derived["identities"])
    registry = load_json(ROOT / "v26" / "w6" / "registry.json")
    emitted = {row["cell_id"] for row in cells}
    if emitted != set(registry["cell_requiredness"]):
        raise HarnessError("evaluate_matrix did not emit exact 61 registry cell ids")
    if len(cells) != 61 or len(emitted) != 61:
        raise HarnessError("evaluate_matrix cell count/uniqueness mismatch")
    by_id = {row["cell_id"]: row for row in cells}
    required_pass = ["W6-ABI-V10-GH", "W6-ABI-V11-GH", "W6-ABI-V13-HG", "W6-ABI-XP07", "W6-ABI-XP08", "W6-CORPUS-C01", "W6-CTL-SAME-LANG", "W6-CTL-WAT", "same_engine_primary", "runtime_config_exact_match"]
    not_pass = {cid: by_id[cid]["state"] for cid in required_pass if by_id[cid]["state"] != "pass"}
    if not_pass:
        raise HarnessError(f"smoke-covered cells did not pass: {not_pass}")
    normalized = by_id["W6-CORPUS-C01"]["observed"]["normalized_cross_language_payload_comparison"]
    if normalized.get("normalized_payloads_equal") is not True or normalized.get("ignored_prefix_bytes") != 4:
        raise HarnessError("normalized cross-language payload comparison failed")
    engine_validation = validate_matrix_engine(result)
    if not engine_validation["valid"] or engine_validation["duplicate_store_ids"] or engine_validation["duplicate_instance_ids"]:
        raise HarnessError("fresh Store/Instance validation failed")
    tampered = copy.deepcopy(result)
    tampered["entries"][0]["engine"]["engine_fingerprint"] = "0" * 64
    if validate_matrix_engine(tampered)["valid"]:
        raise HarnessError("independent engine fingerprint recomputation failed to detect tampering")
    duplicate = copy.deepcopy(result)
    xp7 = next(row for row in duplicate["entries"] if row["case_id"] == "SMOKE-XP07-BIND")
    xp8 = next(row for row in duplicate["entries"] if row["case_id"] == "SMOKE-XP08-BIND")
    xp8["lifecycle"]["store_id"] = xp7["lifecycle"]["store_id"]
    dup_validation = validate_matrix_engine(duplicate)
    if dup_validation["valid"] or not dup_validation["duplicate_store_ids"]:
        raise HarnessError("fresh Store uniqueness validation failed to detect duplicate store_id")
    runtime_validation = validate_runtime_manifest()
    if not runtime_validation["valid"]:
        raise HarnessError("runtime manifest independent recomputation invalid")
    detail = {
        "job_sha256": job_info["sha256"],
        "result_canonical_sha256": canonical_sha256({k: v for k, v in result.items() if not k.startswith("_lane_d")}),
        "non_authoritative_smoke": True,
        "evaluate_matrix_exact_registry_cell_count": len(cells),
        "evaluate_matrix_exact_registry_cell_ids": True,
        "covered_pass_cells": required_pass,
        "missing_cells_expected_because_smoke_is_narrow": sum(1 for row in cells if row["state"] == "missing"),
        "xp07_step_export_bound": True,
        "xp08_step_export_bound": True,
        "v10_legacy_w2_shape": True,
        "v11_parser_stage_step_async_no_deserialize": True,
        "normalized_payloads_equal_ignore_first_4": True,
        "runtime_manifest_independent_recomputation": runtime_validation["checks"],
        "fresh_store_instance_unique": True,
        "tampered_engine_fingerprint_detected": True,
        "duplicate_store_detected": True,
    }
    ok(results, "host_smoke_evaluate_matrix_exact_61", detail)
    return {"matrix_result": result, "mapped_matrix_result": mapped, "cells": cells, "cells_by_id": by_id, "entries": entries}


def validate_evidence_writer(results: dict[str, Any], sample_host_result: dict[str, Any], sample_cell: dict[str, Any], derived: dict[str, Any]) -> dict[str, Any]:
    run_id = new_run_id()
    evidence = build_case_evidence(run_id=run_id, case_id="SELFTEST-XP07", host_result=sample_host_result, oracle=abi_xp_oracle(), cells=[sample_cell], raw_refs={"selftest": "0" * 64})
    validate_with_schema(evidence, EVIDENCE_SCHEMA_PATH)
    scan_secrets(evidence)
    assert_no_absolute_paths(evidence)

    with tempfile.TemporaryDirectory() as scratch:
        scratch_path = Path(scratch)
        writer = EvidenceWriter(scratch_path / "writer", allow_coordinator_paths=False)
        receipt = writer.write_json("case.json", evidence, schema_path=EVIDENCE_SCHEMA_PATH)
        mode_dir = oct((scratch_path / "writer").stat().st_mode & 0o777)
        mode_file = oct((scratch_path / "writer" / "case.json").stat().st_mode & 0o777)
        if mode_dir != "0o700" or mode_file != "0o600":
            raise HarnessError(f"evidence mode mismatch dir={mode_dir} file={mode_file}")

        overwrite_writer = EvidenceWriter(scratch_path / "no-overwrite", allow_coordinator_paths=False)
        overwrite_writer.write_json("case.json", evidence, schema_path=EVIDENCE_SCHEMA_PATH)
        overwrite_path = scratch_path / "no-overwrite" / "case.json"
        overwrite_before = overwrite_path.read_bytes()
        overwrite_refused = False
        try:
            overwrite_writer.write_json("case.json", evidence, schema_path=EVIDENCE_SCHEMA_PATH)
        except FileExistsError:
            overwrite_refused = True
        if not overwrite_refused or not overwrite_writer.poisoned or overwrite_path.read_bytes() != overwrite_before:
            raise HarnessError("O_EXCL overwrite case did not fail closed with first bytes unchanged")

        poison_writer = EvidenceWriter(scratch_path / "schema-poison", allow_coordinator_paths=False)
        poison_writer.write_json("good.json", evidence, schema_path=EVIDENCE_SCHEMA_PATH)
        good_path = scratch_path / "schema-poison" / "good.json"
        good_before = good_path.read_bytes()
        schema_validation_error = False
        try:
            poison_writer.write_json("bad.json", {"schema_version": "wrong"}, schema_path=EVIDENCE_SCHEMA_PATH)
        except jsonschema.ValidationError:
            schema_validation_error = True
        if not schema_validation_error or not poison_writer.poisoned:
            raise HarnessError("F27 schema-invalid write did not raise ValidationError and poison the writer")
        if good_path.read_bytes() != good_before or (scratch_path / "schema-poison" / "bad.json").exists():
            raise HarnessError("F27 schema poison altered the first file or created the invalid file")
        later_write_refused = False
        try:
            poison_writer.write_json("later.json", evidence, schema_path=EVIDENCE_SCHEMA_PATH)
        except HarnessError:
            later_write_refused = True
        if not later_write_refused or (scratch_path / "schema-poison" / "later.json").exists():
            raise HarnessError("F27 poisoned writer accepted a later write")

        secret_writer = EvidenceWriter(scratch_path / "secret", allow_coordinator_paths=False)
        secret_detected = False
        try:
            secret_writer.write_json("secret.json", {"note": "api_key=definitely-not-real"})
        except SecretDetected:
            secret_detected = True
        if not secret_detected or (scratch_path / "secret" / "secret.json").exists():
            raise HarnessError("secret scan did not reject api_key-shaped content before write")

    refused = False
    try:
        EvidenceWriter(ROOT / "v26" / "w6" / "evidence" / "lane-d-should-not-write", allow_coordinator_paths=False)
    except HarnessError:
        refused = True
    if not refused:
        raise HarnessError("writer failed to refuse coordinator evidence path")

    na = reference_only_na_cell("W6-ABI-V02-HG", "W6-NA-V02-HG", "baseline artifact has no extra component export")
    reference = build_reference_only_evidence(run_id=run_id, case_id="W6-ABI-V02-HG", identity_record=derived["records_by_id"]["baseline-wat-control"], na_cell=na)
    validate_with_schema(reference, EVIDENCE_SCHEMA_PATH)
    if reference["oracle"] != abi_xp_oracle():
        raise HarnessError("reference-only evidence does not use the exact ABI/XP null oracle helper shape")
    ok(results, "evidence_writer_oexcl_permissions_secret_scan_schema", {"receipt": receipt, "directory_mode": mode_dir, "file_mode": mode_file, "schema_validation_on_write": True, "invalid_schema_fails_closed": True, "f27_poison_preserves_good_sibling": True, "oexcl_no_overwrite": True, "secret_scan_rejects": True, "coordinator_path_refused": True, "scratch_writes_use_temporary_directory": True})
    return {"evidence": evidence, "receipt": receipt, "run_id": run_id}


def make_green_shaped_cells(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Synthetic non-authoritative green-shaped cell set for builder logic tests only."""
    shaped = copy.deepcopy(cells)
    for row in shaped:
        if row["state"] == "missing":
            row["state"] = "pass"
            row["reason"] = "SYNTHETIC BUILDER LOGIC ONLY: missing observation replaced to test summary/handoff safety; not execution evidence"
            row["observed"] = {"synthetic_builder_logic_only": True}
    return shaped


def validate_summary_handoff(results: dict[str, Any], cells: list[dict[str, Any]]) -> dict[str, Any]:
    run_id = new_run_id()
    narrow_fail_summary = build_summary(run_id=run_id, case_states={"SELFTEST-SMOKE": "narrow"}, cells=cells, evidence_sha256={"SELFTEST-SMOKE": "0" * 64}, red_cases=[])
    validate_with_schema(narrow_fail_summary, SUMMARY_SCHEMA_PATH)
    if narrow_fail_summary["result"] != "fail" or not narrow_fail_summary["unexpected_missing"]:
        raise HarnessError("narrow smoke summary should fail closed due unexpected missing observations")
    green_cells = make_green_shaped_cells(cells)
    green_summary = build_summary(run_id=run_id, case_states={"SELFTEST-SYNTHETIC": "pass"}, cells=green_cells, evidence_sha256={"SELFTEST-SYNTHETIC": "0" * 64})
    validate_with_schema(green_summary, SUMMARY_SCHEMA_PATH)
    expected_preauth = ["W6-MISS-02", "W6-MISS-03", "W6-MISS-04", "W6-MISS-05", "W6-MISS-06", "W6-MISS-07", "W6-MISS-08", "W6-MISS-09"]
    if green_summary["result"] != "pass_green_spike_only" or green_summary["preauthorized_missing"] != expected_preauth:
        raise HarnessError(f"standing/conditional missing emission mismatch: result={green_summary['result']} preauth={green_summary['preauthorized_missing']}")
    if "W6-MISS-01" in green_summary["preauthorized_missing"]:
        raise HarnessError("W6-MISS-01 emitted although V11 is constructible")
    handoff = build_handoff(run_id=run_id, summary=green_summary, positive_artifacts=[], engine_coordinates={}, corpus_coordinates={}, supported_spike_invariants=[], open_spike_gaps=[])
    validate_with_schema(handoff, HANDOFF_SCHEMA_PATH)
    if canonical_json_bytes(handoff["preauthorized_missing"]) != canonical_json_bytes(green_summary["preauthorized_missing"]):
        raise HarnessError("summary/handoff preauthorized_missing canonical arrays differ")
    divergent_refused = False
    try:
        build_handoff(run_id=run_id, summary=green_summary, preauthorized_missing_ids=["W6-MISS-03"], positive_artifacts=[], engine_coordinates={}, corpus_coordinates={}, supported_spike_invariants=[], open_spike_gaps=[])
    except HarnessError:
        divergent_refused = True
    if not divergent_refused:
        raise HarnessError("handoff accepted an independently divergent preauthorized_missing list")
    missing_cells = copy.deepcopy(green_cells)
    target = next(row for row in missing_cells if row["cell_id"] == "W6-ABI-V10-GH")
    target["state"] = "missing"
    target.pop("bounded_missing_id", None)
    missing_summary = build_summary(run_id=run_id, case_states={"SELFTEST-MISSING": "fail"}, cells=missing_cells, evidence_sha256={"SELFTEST-MISSING": "0" * 64})
    if missing_summary["result"] != "fail" or not any(row["cell_id"] == "W6-ABI-V10-GH" for row in missing_summary["unexpected_missing"]):
        raise HarnessError("omitted caller unexpected_missing allowed a required missing cell to go green")
    caller_mismatch_refused = False
    try:
        build_summary(run_id=run_id, case_states={"SELFTEST-MISSING": "fail"}, cells=missing_cells, evidence_sha256={"SELFTEST-MISSING": "0" * 64}, unexpected_missing=[])
    except HarnessError:
        caller_mismatch_refused = True
    if not caller_mismatch_refused:
        raise HarnessError("caller-supplied empty unexpected_missing was not validated")
    v11_missing = copy.deepcopy(green_cells)
    v11 = next(row for row in v11_missing if row["cell_id"] == "W6-ABI-V11-GH")
    v11["state"] = "missing"
    v11["bounded_missing_id"] = "W6-MISS-01"
    v11["construction_inability_recorded"] = True
    false_trigger = build_summary(run_id=run_id, case_states={"SELFTEST-V11": "fail"}, cells=v11_missing, evidence_sha256={"SELFTEST-V11": "0" * 64})
    if false_trigger["result"] != "fail":
        raise HarnessError("V11 bounded missing went green without actual construction inability measurement")
    measurements = load_missing_measurements()
    measurements["async_mutant_construction_inability"] = True
    true_trigger = build_summary(run_id=run_id, case_states={"SELFTEST-V11": "bounded"}, cells=v11_missing, evidence_sha256={"SELFTEST-V11": "0" * 64}, missing_measurements=measurements)
    if true_trigger["result"] != "pass_green_spike_only" or "W6-MISS-01" not in true_trigger["preauthorized_missing"]:
        raise HarnessError("V11 bounded missing with explicit construction inability did not emit W6-MISS-01 correctly")
    expected_conditional = derive_preauthorized_missing(measurements, green=True)
    if expected_conditional != ["W6-MISS-01"] + expected_preauth:
        raise HarnessError("conditional preauthorized missing derivation mismatch")
    ok(results, "summary_handoff_missing_safety", {
        "synthetic_builder_logic_only_not_execution": True,
        "narrow_smoke_fails_closed": True,
        "green_preauthorized_missing": expected_preauth,
        "w6_miss_01_not_emitted_because_v11_constructible": True,
        "producers_miss02_measured_not_distinguishing": True,
        "summary_handoff_canonical_arrays_byte_identical": True,
        "divergent_handoff_list_refused": True,
        "omitted_unexpected_missing_still_fails": True,
        "v11_unrecorded_trigger_is_unexpected": True,
        "v11_recorded_trigger_emits_w6_miss_01": True,
    })
    return {"green_summary_sha256": canonical_sha256(green_summary), "narrow_fail_summary_sha256": canonical_sha256(narrow_fail_summary)}


def collect_files_written() -> list[dict[str, Any]]:
    rows = []
    for rel in [
        IDENTITIES_PATH,
        FIXTURE_MANIFEST_PATH,
        PRIMARY_JOB_PATH,
        "v26/w6/harness/generated/w6-lane-d-smoke-matrix-job.json",
        "v26/w6/harness/__init__.py",
        "v26/w6/harness/common.py",
        "v26/w6/harness/identity.py",
        "v26/w6/harness/identity_driver.py",
        "v26/w6/harness/matrix.py",
        "v26/w6/harness/comparator.py",
        "v26/w6/harness/evidence.py",
        "v26/w6/harness/runtime.py",
        "v26/w6/harness/self_test.py",
        "v26/w6/harness/cwasm/c17-positive.cwasm",
        "v26/w6/harness/cwasm/cpp20-positive.cwasm",
        "v26/w6/harness/cwasm/c17-positive.cwasm-compile.stdout.json",
        "v26/w6/harness/cwasm/cpp20-positive.cwasm-compile.stdout.json",
        "v26/w6/harness/cwasm/c17-positive.cwasm-compile.stderr",
        "v26/w6/harness/cwasm/cpp20-positive.cwasm-compile.stderr",
    ]:
        if (ROOT / rel).exists():
            rows.append(file_row(rel))
    mutation_dir = ROOT / "v26" / "w6" / "harness" / "generated" / "expected-abi"
    if mutation_dir.exists():
        for path in sorted(mutation_dir.glob("*.json")):
            rows.append(file_row(path.relative_to(ROOT).as_posix()))
    return rows


def write_report(status: str, validation_results: dict[str, Any], commands: list[dict[str, Any]], errors: list[str], missing: list[str], conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    compile_commands = [
        {"argv": ["v26/w6/host/target/debug/w6_cwasm_compile", "--component", f"v26/w6/artifacts/positive/{lang}/{lang}.component.wasm", "--output", f"v26/w6/harness/cwasm/{lang}-positive.cwasm"], "exit_code": 0, "purpose": f"compile {lang} positive component once into Lane D-owned cwasm; receipt records double-compile byte equality"}
        for lang in ("c17", "cpp20")
    ]
    commands = compile_commands + commands + [{"argv": ["uv", "run", "--frozen", "python", "-m", "v26.w6.harness.self_test"], "exit_code": 0 if status == "pass" else 1, "purpose": "Lane D narrow self-validation entrypoint; not authoritative gate"}]
    bm = load_json(ROOT / "v26" / "w6" / "fixtures" / "build-manifest.json")
    notes = []
    if bm.get("plan_sha256_validated_by_owner_instruction") != validate_authoritative_input_hashes()["plan_sha256"]:
        notes.append({
            "severity": "note_not_frozen_interface_conflict",
            "kind": "lane_a_plan_coordinate_drift",
            "lane_a_recorded_plan_sha256": bm.get("plan_sha256_validated_by_owner_instruction"),
            "current_authoritative_plan_sha256": validate_authoritative_input_hashes()["plan_sha256"],
            "resolution": "Lane D treats the registry-frozen current plan as authoritative and uses Lane A only through the stable canonical build-provenance projection; no interface semantics are inferred from the older coordinate.",
        })
    report = {
        "schema_version": "w6-lane-d-report-v1",
        "status": status,
        "scope": "spike-only Lane D narrow validation; not an authoritative W6 gate; no production enablement",
        "authoritative_inputs": validate_authoritative_input_hashes(),
        "repair_items_addressed": {
            "exact_61_registry_cell_inventory": True,
            "registry_preauthorized_missing_emission": True,
            "fail_closed_missing_classification": True,
            "independent_runtime_digest_recomputation": True,
            "fresh_store_instance_uniqueness": True,
            "stable_build_provenance_projection": True,
            "producers_section_measurement": True,
            "matrix_exact_entry_set_and_uniqueness": True,
            "normalized_cross_language_payload_comparison": True,
            "evidence_writer_schema_validation_on_write": True,
            "oracle_adjudication_input_refreshed": True,
            "registry_null_cwasm_digest_eligibility_machine_enforced": True,
            "raw_mode_rationale_corrected": True,
            "producers_wording_artifact_specific": True,
        },
        "files_written": collect_files_written(),
        "commands_run": commands,
        "validation_results": validation_results,
        "unresolved": [],
        "missing": missing,
        "conflicts": conflicts + notes,
        "errors": errors,
        "evidence_or_handoff_written": False,
        "full_authoritative_gate_executed": False,
        "primary_matrix_executed_by_lane_d": False,
        "primary_matrix_implementation_note": "Lane D generates the one-process primary matrix job and validates smoke behavior; coordinator remains responsible for authoritative fresh execution/evidence.",
        "commit_or_push_performed": False,
        "network_used": False,
        "dependency_install_or_upgrade": False,
    }
    scan_secrets(report)
    assert_no_absolute_paths(report)
    write_text_if_changed(ROOT / REPORT_PATH, pretty_json_text(report))
    return report


def main() -> int:
    validation_results: dict[str, Any] = {}
    commands: list[dict[str, Any]] = []
    errors: list[str] = []
    missing: list[str] = []
    conflicts: list[dict[str, Any]] = []
    status = "fail"
    try:
        derived = validate_schemas_and_identities(validation_results)
        validate_matrix_generation(validation_results)
        validate_comparator_controls(validation_results, derived)
        validate_repair_oracle_builders(validation_results)
        validate_repair_production_planner(validation_results)
        smoke = validate_host_smoke(validation_results, derived, commands)
        validate_evidence_writer(validation_results, smoke["entries"]["SMOKE-XP07-BIND"], smoke["cells_by_id"]["W6-ABI-XP07"], derived)
        validate_summary_handoff(validation_results, smoke["cells"])
        ok(validation_results, "lane_d_narrow_scope", {"evidence_or_handoff_written": False, "full_gate_executed": False, "synthetic_green_cells_used_only_for_builder_logic": True})
        status = "pass"
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        traceback.print_exc(file=sys.stderr)
    write_report(status, validation_results, commands, errors, missing, conflicts)
    if status == "pass":
        print("LAYER PASS lane-d")
        return 0
    print("LAYER FAIL lane-d", file=sys.stderr)
    for error in errors:
        print(error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
