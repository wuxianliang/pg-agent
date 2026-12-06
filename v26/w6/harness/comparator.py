"""Strict four-state comparator for the W6 spike matrix.

Cell IDs emitted by evaluate_matrix are exactly registry["cell_requiredness"]
keys; corpus cells aggregate both positive frontends rather than inventing
per-frontend registry cells.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .common import ROOT, HarnessError, load_json, sha256_file
from .identity import REGISTRY_PATH, FIXTURE_MANIFEST_PATH, IDENTITIES_PATH, derive_source_digest
from .matrix import CORPUS_CASES, corpus_entry_case_id
from .runtime import validate_matrix_engine, validate_runtime_manifest

STATES = frozenset({"pass", "fail", "missing", "not-applicable"})
PIPELINE_ORDER = {
    "host_input": -1,
    "identity_verify": 0,
    "component_byte_parse": 1,
    "core_abi_inspect": 2,
    "component_decode_or_deserialize": 3,
    "component_surface_validate": 4,
    "descriptor_check": 5,
    "store_create": 6,
    "instance_create": 7,
    "step_export_bind": 8,
    "guest_call": 9,
}


def cell(cell_id: str, state: str, expected: Any, observed: Any, reason: str, **extra: Any) -> dict[str, Any]:
    if state not in STATES:
        raise HarnessError(f"invalid comparator state {state}")
    out = {"cell_id": cell_id, "state": state, "expected": expected, "observed": observed, "reason": reason}
    out.update(extra)
    return out


def stage_observation(result: dict[str, Any] | None) -> dict[str, Any]:
    if not result:
        return {"present": False}
    stage = result.get("stage") or {}
    lifecycle = result.get("lifecycle") or {}
    return {
        "present": True,
        "stage": stage.get("name"),
        "outcome": stage.get("outcome"),
        "class": stage.get("class"),
        "legacy_w2_shape": stage.get("legacy_w2_shape"),
        "store_created": lifecycle.get("store_created"),
        "instance_created": lifecycle.get("instance_created"),
        "deserialize_attempted": lifecycle.get("deserialize_attempted"),
        "step_export_bound": lifecycle.get("step_export_bound"),
        "guest_entered": lifecycle.get("guest_entered"),
        "store_id": lifecycle.get("store_id"),
        "instance_id": lifecycle.get("instance_id"),
        "call_kind": (result.get("call") or {}).get("kind"),
    }


def negative_rejection_cell(
    cell_id: str,
    result: dict[str, Any] | None,
    expected: dict[str, Any],
    *,
    construction_inability: bool = False,
    bounded_missing_id: str | None = None,
) -> dict[str, Any]:
    """Negative pass means exact stage+class and no decode/store/instance/guest effect."""
    observed = stage_observation(result)
    if not result:
        extra = {}
        reason = "required host observation absent"
        if construction_inability and bounded_missing_id:
            extra["bounded_missing_id"] = bounded_missing_id
            extra["construction_inability_recorded"] = True
            reason = "async mutant construction inability is explicitly recorded; bounded missing only"
        else:
            extra["construction_inability_recorded"] = False
        return cell(cell_id, "missing", expected, observed, reason, **extra)
    exp_stage = expected.get("stage")
    exp_class = expected.get("class")
    actual_stage = observed["stage"]
    actual_index = PIPELINE_ORDER.get(actual_stage, 99)
    expected_index = PIPELINE_ORDER.get(exp_stage, 99)
    if actual_stage == "host_input":
        return cell(cell_id, "missing", expected, observed, "host input error prevented the required ABI observation", construction_inability_recorded=False)
    if actual_index < expected_index:
        return cell(cell_id, "missing", expected, observed, "earlier trust-chain rejection prevented the frozen ABI observation; this is missing, not pass", construction_inability_recorded=False)
    if actual_index > expected_index or (observed["outcome"] == "accepted" and actual_stage != exp_stage):
        return cell(cell_id, "fail", expected, observed, "artifact progressed beyond the frozen rejection stage")
    if observed["class"] != exp_class:
        return cell(cell_id, "fail", expected, observed, "rejection class differs from frozen expectation")
    if "legacy_w2_shape" in expected and observed.get("legacy_w2_shape") is not expected["legacy_w2_shape"]:
        return cell(cell_id, "fail", expected, observed, "legacy_w2_shape marker differs from frozen expectation")
    no_effect_failures = []
    if observed.get("call_kind") != "not_called":
        no_effect_failures.append("call.kind is not not_called")
    if observed.get("store_created") or observed.get("instance_created") or observed.get("guest_entered"):
        no_effect_failures.append("Store/Instance/guest effect present")
    # Parser-stage negatives (notably V11/V14 raw-test-only paths) must not even
    # attempt cwasm decode/deserialization.  Later cwasm validation stages may
    # legitimately deserialize while still being forbidden from creating Store,
    # Instance, or guest effects.
    if exp_stage == "component_byte_parse" and observed.get("deserialize_attempted") is not False:
        no_effect_failures.append("deserialize_attempted is not explicitly false for parser-stage negative")
    if no_effect_failures:
        return cell(cell_id, "fail", expected, observed, "negative rejection no-effect assertion failed: " + "; ".join(no_effect_failures))
    return cell(cell_id, "pass", expected, observed, "exact stage/class rejection observed; call.kind=not_called and no Store, Instance, or guest entry/effect; parser-stage deserialize prohibition satisfied where applicable")


def xp_valid_accept_cell(cell_id: str, result: dict[str, Any] | None, expected: dict[str, Any]) -> dict[str, Any]:
    observed = stage_observation(result)
    if not result:
        return cell(cell_id, "missing", expected, observed, "required XP host observation absent")
    if observed.get("step_export_bound") is True:
        return cell(cell_id, "pass", expected, observed, "valid ABI/load reached step export binding; presentation lane receives no language credit")
    return cell(cell_id, "fail", expected, observed, "valid artifact failed before step export binding; loader may be testing lane labels rather than ABI shape")


def reference_only_na_cell(cell_id: str, static_id: str, rationale: str) -> dict[str, Any]:
    return cell(
        cell_id,
        "not-applicable",
        {"static_not_applicable_id": static_id, "execution": "reference-only"},
        {"executed": False, "rationale_record_only": True},
        rationale + "; explicitly not executed and not negative coverage",
    )


def corpus_cell(cell_id: str, result: dict[str, Any] | None, corpus_case: dict[str, Any], lang: str) -> dict[str, Any]:
    """Per-frontend exact oracle subcomparison used inside the aggregate registry corpus cell."""
    expected = corpus_case["expected"]
    observed = stage_observation(result)
    call = (result or {}).get("call") or {}
    observed.update({
        "output_sha256": call.get("output_sha256"),
        "output_len": call.get("output_len"),
        "output_hex": call.get("output_hex"),
        "output_hex_truncated": call.get("output_hex_truncated"),
        "error_sha256": call.get("error_sha256"),
        "trap_variant": call.get("trap_variant"),
        "canonical_realloc_entered": call.get("canonical_realloc_entered"),
        "step_entered": call.get("step_entered"),
    })
    if not result:
        return cell(cell_id, "missing", expected, observed, "corpus host observation absent")
    kind = expected.get("kind")
    if kind == "err":
        expected_error_sha = hashlib.sha256(expected["error_string"].encode("utf-8")).hexdigest()
        if call.get("kind") == "guest_err" and call.get("error_sha256") == expected_error_sha:
            return cell(cell_id, "pass", expected, observed, "exact guest err expectation observed")
        return cell(cell_id, "fail", expected, observed, "guest err expectation mismatch")
    if kind == "ok":
        expected_sha = expected["markers"][lang]["output_sha256"]
        expected_len = expected["output_length_bytes"]
        if call.get("kind") != "ok":
            return cell(cell_id, "fail", expected, observed, "positive corpus case did not return ok")
        if call.get("output_sha256") == expected_sha and call.get("output_len") == expected_len:
            return cell(cell_id, "pass", expected, observed, "exact oracle output digest and length observed")
        return cell(cell_id, "fail", expected, observed, "oracle exact output digest/length mismatch")
    if kind == "trap":
        if (
            call.get("kind") == "trap"
            and call.get("trap_variant") == expected.get("trap_variant")
            and call.get("canonical_realloc_entered") is expected.get("canonical_realloc_entered")
            and call.get("step_entered") is expected.get("step_entered")
        ):
            return cell(cell_id, "pass", expected, observed, "deliberate C17 trap expectation observed exactly")
        return cell(cell_id, "fail", expected, observed, "trap variant/realloc/step-entry expectation mismatch")
    return cell(cell_id, "fail", expected, observed, f"unknown corpus expected kind {kind}")


def _actual_output_suffix_comparison(c17_result: dict[str, Any], cpp_result: dict[str, Any]) -> dict[str, Any] | None:
    c17_call = c17_result.get("call") or {}
    cpp_call = cpp_result.get("call") or {}
    if c17_call.get("output_hex_truncated") or cpp_call.get("output_hex_truncated"):
        return None
    c17_hex = c17_call.get("output_hex")
    cpp_hex = cpp_call.get("output_hex")
    if not c17_hex or not cpp_hex:
        return None
    try:
        c17_bytes = bytes.fromhex(c17_hex)
        cpp_bytes = bytes.fromhex(cpp_hex)
    except ValueError:
        return {"basis": "actual-inline-output", "comparable": False, "reason": "output_hex is not valid hex"}
    return {
        "basis": "actual-inline-output",
        "comparable": True,
        "ignored_prefix_bytes": 4,
        "c17_suffix_sha256": hashlib.sha256(c17_bytes[4:]).hexdigest(),
        "cpp20_suffix_sha256": hashlib.sha256(cpp_bytes[4:]).hexdigest(),
        "normalized_payloads_equal": c17_bytes[4:] == cpp_bytes[4:],
    }


def normalized_cross_language_comparison(case_id: str, c17_result: dict[str, Any], cpp_result: dict[str, Any], exact_c17_pass: bool, exact_cpp_pass: bool) -> dict[str, Any]:
    direct = _actual_output_suffix_comparison(c17_result, cpp_result)
    if direct is not None:
        return direct
    if not (exact_c17_pass and exact_cpp_pass):
        return {"basis": "unavailable", "comparable": False, "reason": "exact oracle pass is absent for at least one frontend, so oracle-backed normalization is not justified"}
    c17_path = ROOT / "v26" / "w6" / "corpus" / "expected" / f"{case_id}.c17.bin"
    cpp_path = ROOT / "v26" / "w6" / "corpus" / "expected" / f"{case_id}.cpp20.bin"
    if not c17_path.exists() or not cpp_path.exists():
        return {"basis": "oracle-expected-files", "comparable": False, "reason": "oracle expected output file absent"}
    c17_bytes = c17_path.read_bytes()
    cpp_bytes = cpp_path.read_bytes()
    return {
        "basis": "oracle-expected-files-after-actual-exact-digest-match",
        "comparable": True,
        "ignored_prefix_bytes": 4,
        "c17_suffix_sha256": hashlib.sha256(c17_bytes[4:]).hexdigest(),
        "cpp20_suffix_sha256": hashlib.sha256(cpp_bytes[4:]).hexdigest(),
        "normalized_payloads_equal": c17_bytes[4:] == cpp_bytes[4:],
        "c17_expected_file_sha256": hashlib.sha256(c17_bytes).hexdigest(),
        "cpp20_expected_file_sha256": hashlib.sha256(cpp_bytes).hexdigest(),
    }


def aggregate_corpus_cell(
    corpus_case: dict[str, Any],
    c17_result: dict[str, Any] | None,
    cpp_result: dict[str, Any] | None,
    *,
    c16_counterpart: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cell_id = corpus_case["cell_id"]
    subcells = {
        "c17": corpus_cell(cell_id + "#c17-subobservation", c17_result, corpus_case, "c17"),
        "cpp20": corpus_cell(cell_id + "#cpp20-subobservation", cpp_result, corpus_case, "cpp20"),
    }
    states = {lang: sub["state"] for lang, sub in subcells.items()}
    exact_passes = {lang: states[lang] == "pass" for lang in states}
    kind = corpus_case["expected"].get("kind")
    if kind == "ok" and c17_result and cpp_result:
        normalized = normalized_cross_language_comparison(corpus_case["case_id"], c17_result, cpp_result, exact_passes["c17"], exact_passes["cpp20"])
    else:
        normalized = {"basis": "not-applicable", "comparable": False, "reason": f"corpus kind {kind} has no pair of ok payload outputs"}
    observed = {
        "frontends": {lang: {"state": subcells[lang]["state"], "observed": subcells[lang]["observed"], "reason": subcells[lang]["reason"]} for lang in ("c17", "cpp20")},
        "normalized_cross_language_payload_comparison": normalized,
    }
    if c16_counterpart is not None:
        observed["c16_semantic_sensitivity"] = c16_counterpart
    if "fail" in states.values():
        return cell(cell_id, "fail", corpus_case["expected"], observed, "at least one frontend contradicts the exact frozen oracle expectation")
    if "missing" in states.values():
        return cell(cell_id, "missing", corpus_case["expected"], observed, "required frontend corpus observation absent")
    if states == {"c17": "pass", "cpp20": "pass"}:
        if normalized.get("comparable") and normalized.get("normalized_payloads_equal") is not True:
            return cell(cell_id, "fail", corpus_case["expected"], observed, "exact oracle digests passed but normalized cross-language payloads differ after ignoring exactly first 4 marker bytes")
        return cell(cell_id, "pass", corpus_case["expected"], observed, "both c17 and cpp20 exact oracle expectations pass; normalized comparison ignores exactly first 4 marker bytes")
    return cell(cell_id, "fail", corpus_case["expected"], observed, "unexpected aggregate frontend comparator states")


def semantic_negative_cell(result: dict[str, Any] | None, correct_c17_sha256: str) -> dict[str, Any]:
    expected = {"oracle_comparison": "mismatch", "corpus_case_id": "C04", "correct_c17_oracle_output_sha256": correct_c17_sha256}
    observed = stage_observation(result)
    call = (result or {}).get("call") or {}
    observed["output_sha256"] = call.get("output_sha256")
    if not result:
        return cell("W6-SEM-01", "missing", expected, observed, "semantic-negative host observation absent")
    if observed.get("guest_entered") is not True or call.get("kind") != "ok":
        return cell("W6-SEM-01", "fail", expected, observed, "semantic-negative was rejected before an allowed guest call")
    if call.get("output_sha256") == correct_c17_sha256:
        return cell("W6-SEM-01", "fail", expected, observed, "semantic-negative exactly matched oracle; comparator/oracle lacks distinguishing power")
    return cell("W6-SEM-01", "pass", expected, observed, "ABI accepted, guest call occurred, and oracle exact-byte digest mismatch was detected")


def same_engine_cell(matrix_result: dict[str, Any] | None) -> dict[str, Any]:
    expected = {"engine_new_count": 1, "same_coordinates": True, "fresh_store_instance_per_call": True}
    if not matrix_result:
        return cell("same_engine_primary", "missing", expected, None, "primary matrix result absent")
    validation = validate_matrix_engine(matrix_result)
    observed = {key: validation[key] for key in (
        "engine_new_count", "same_engine_primary_matrix_assertion", "missing_engine_entries", "coordinate_mismatches",
        "independent_fingerprint_mismatches", "called_entries", "missing_fresh_lifecycle_entries", "duplicate_store_ids",
        "duplicate_instance_ids", "store_id_count", "instance_id_count",
    )}
    observed["runtime_manifest_independent_recomputation_valid"] = validation["runtime_manifest_independent_recomputation"]["valid"]
    if validation["valid"]:
        return cell("same_engine_primary", "pass", expected, observed, "one process created exactly one Engine; coordinates and independent digests match; every actual call has unique fresh Store/Instance IDs")
    return cell("same_engine_primary", "fail", expected, observed, "same-Engine, independent digest, or fresh Store/Instance requirement contradicted")


def runtime_config_cell(matrix_result: dict[str, Any] | None) -> dict[str, Any]:
    validation = validate_runtime_manifest()
    manifest = validation["manifest"]
    observed_engine = ((matrix_result or {}).get("engine") or {})
    expected = {"runtime_config_source_path": "v26/w2/pgrx/src/runtime_config.rs", "config_source_sha256": manifest["inputs"]["config_source_sha256"], "engine_fingerprint": manifest["values"]["engine_fingerprint"], "compiler_options_digest": manifest["values"]["compiler_options_digest"]}
    observed = {"config_source_sha256": observed_engine.get("config_source_sha256"), "engine_fingerprint": observed_engine.get("engine_fingerprint"), "compiler_options_digest": observed_engine.get("compiler_options_digest"), "independent_recomputation": validation["recomputed"], "manifest_checks": validation["checks"]}
    if not matrix_result:
        return cell("runtime_config_exact_match", "missing", expected, observed, "matrix result absent")
    matches = all(observed.get(key) == expected[key] for key in ("config_source_sha256", "engine_fingerprint", "compiler_options_digest"))
    if matches and validation["valid"]:
        return cell("runtime_config_exact_match", "pass", expected, observed, "matrix coordinates match independently recomputed runtime manifest formulas and exact W2 config source bytes")
    return cell("runtime_config_exact_match", "fail", expected, observed, "matrix runtime coordinates differ from independent Python recomputation")


def fuel_calibration_cell(matrix_result: dict[str, Any] | None) -> dict[str, Any]:
    limit = 500_000_000
    threshold = limit // 10
    expected = {"fuel_limit": limit, "maximum_non_deliberate_trap_fuel_consumed_at_most": threshold, "silent_recalibration": False}
    if not matrix_result:
        return cell("fuel_calibration", "missing", expected, None, "matrix result absent")
    values = []
    missing = []
    for entry in matrix_result.get("entries", []):
        case_id = str(entry.get("case_id", ""))
        if not case_id.startswith("W6-CORPUS-") or case_id.startswith("W6-CORPUS-C17-"):
            continue
        fuel = ((entry.get("call") or {}).get("fuel_consumed"))
        if fuel is None:
            missing.append(case_id)
        else:
            values.append({"case_id": case_id, "fuel_consumed": fuel})
    maximum = max((row["fuel_consumed"] for row in values), default=None)
    observed = {"maximum_fuel_consumed": maximum, "missing_entries": missing, "per_case": values}
    if missing or maximum is None:
        return cell("fuel_calibration", "missing", expected, observed, "non-trapping corpus fuel observation incomplete")
    if maximum <= threshold:
        return cell("fuel_calibration", "pass", expected, observed, "maximum non-deliberately-trapping fuel consumption is within frozen one-tenth threshold")
    return cell("fuel_calibration", "fail", expected, observed, "valid observation exceeds frozen one-tenth threshold; recalibration is forbidden")


def positive_language_credit(records_by_id: dict[str, dict[str, Any]], fixture_manifest: dict[str, Any]) -> dict[str, Any]:
    fixtures = {row["fixture_id"]: row for row in fixture_manifest["fixtures"]}
    build_manifest = load_json(ROOT / "v26" / "w6" / "fixtures" / "build-manifest.json")
    reasons = []
    for lang, driver in (("c17", "clang"), ("cpp20", "clang++")):
        fid = f"{lang}-positive"
        record = records_by_id.get(fid)
        row = fixtures.get(fid)
        if not record or not row:
            reasons.append(f"{fid} missing")
            continue
        coord = row.get("source_coordinate") or {}
        if derive_source_digest(coord) != record.get("source_digest"):
            reasons.append(f"{fid} source_digest does not recompute from fixture source coordinate")
        if record["artifact_role"] != "positive" or record["source_lane"] != lang or record["presentation_lane"] != lang:
            reasons.append(f"{fid} lane/role not self-consistent")
        frontend = record["frontend"]
        lane_a_flags = build_manifest["source_inputs"][lang]["compile_flags_sha256"]
        if frontend["lang"] != lang or frontend["driver"] != driver:
            reasons.append(f"{fid} frontend mismatch")
        if frontend.get("flags_sha256") != lane_a_flags or coord.get("compile_flags_sha256") != lane_a_flags:
            reasons.append(f"{fid} compile_flags_sha256 mismatch")
        paths = sorted(source.get("path") for source in coord.get("sources", []))
        expected_paths = sorted([f"v26/w6/bodies/{lang}/body.{'c' if lang == 'c17' else 'cc'}", f"v26/w6/bodies/{lang}/glue.{'c' if lang == 'c17' else 'cc'}"])
        if paths != expected_paths:
            reasons.append(f"{fid} source paths mismatch")
        provenance = coord.get("build_provenance") or {}
        if provenance.get("projection_schema_version") != "w6-build-provenance-projection-v1":
            reasons.append(f"{fid} stable build provenance projection missing")
        if "build_manifest_sha256" in provenance or "build_manifest_file_sha256" in provenance:
            reasons.append(f"{fid} mutable whole build-manifest digest is still a source-digest input")
        if (provenance.get("reproducibility") or {}).get("double_build_byte_equal") is not True:
            reasons.append(f"{fid} double_build_byte_equal is not true")
        if (provenance.get("xbuild_evidence") or {}).get("all_controls_satisfied") is not True:
            reasons.append(f"{fid} xbuild controls are not satisfied")
        if (coord.get("cwasm_provenance") or {}).get("double_compile_byte_equal") is not True:
            reasons.append(f"{fid} cwasm double_compile_byte_equal is not true")
        if not record.get("source_digest") or not record.get("artifact_digest"):
            reasons.append(f"{fid} digest missing")
    c17 = records_by_id.get("c17-positive") or {}
    cpp = records_by_id.get("cpp20-positive") or {}
    if c17.get("component_sha256") == cpp.get("component_sha256"):
        reasons.append("positive component digests are not distinct")
    if c17.get("artifact_digest") == cpp.get("artifact_digest"):
        reasons.append("positive artifact digests are not distinct")
    credit = not reasons
    return {
        "p4_language_credit": credit,
        "credit_languages": ["c17", "cpp20"] if credit else [],
        "reasons": reasons or ["two self-consistent positive artifacts recompute source digests and have exact c17/cpp20 frontend, compile flags, build provenance, double-build, cwasm double-compile, and artifact digests"],
        "spike_boundary": "source-language heterogeneity within one LLVM/Clang family only; no toolchain-independence credit",
    }


def evaluate_pair_composition(composition: dict[str, Any], records_by_id: dict[str, dict[str, Any]], fixture_manifest: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a modeled pair composition; no guest entry is needed for negative credit controls."""
    kind = composition["kind"]
    positive = positive_language_credit(records_by_id, fixture_manifest)
    if kind == "positive-c17-cpp20":
        return {"composition": composition, "p4_language_credit": positive["p4_language_credit"], "guest_entry_required": True, "details": positive}
    if kind == "same-language":
        credit = False
        reason = "both sides are the same language/driver, so the pair cannot evidence cross-language implementation"
    elif kind == "wat-control":
        credit = False
        reason = "WAT control is hand-authored ABI control, not a second positive language frontend"
    elif kind == "presentation-substitution":
        credit = False
        reason = "XP07/XP08 artifacts may load, but presentation-lane substitution is not self-consistent positive source provenance"
    else:
        raise HarnessError(f"unknown pair composition kind {kind}")
    return {
        "composition": composition,
        "p4_language_credit": credit,
        "guest_entry_required": False,
        "rejected_as_p4_evidence_without_guest_entry": not credit,
        "positive_pair_reference": positive,
        "reason": reason,
    }


def pair_comparator_control(control_id: str, records_by_id: dict[str, dict[str, Any]], fixture_manifest: dict[str, Any]) -> dict[str, Any]:
    if control_id == "W6-CTL-SAME-LANG":
        model = evaluate_pair_composition({"kind": "same-language", "left": "c17-positive", "right": "c17-positive"}, records_by_id, fixture_manifest)
        ok = model["p4_language_credit"] is False and model["guest_entry_required"] is False
        return {"control_id": control_id, "state": "pass" if ok else "fail", "p4_language_credit": False, "guest_entry_required": False, "model": model, "reason": "same-language pair is rejected as P4 evidence without guest entry" if ok else "same-language model was not rejected correctly"}
    if control_id == "W6-CTL-WAT":
        model = evaluate_pair_composition({"kind": "wat-control", "left": "c17-positive", "right": "baseline-wat-control"}, records_by_id, fixture_manifest)
        ok = model["p4_language_credit"] is False and model["guest_entry_required"] is False
        return {"control_id": control_id, "state": "pass" if ok else "fail", "p4_language_credit": False, "guest_entry_required": False, "model": model, "reason": "C17+WAT control is rejected as P4 evidence without guest entry" if ok else "WAT control model was not rejected correctly"}
    if control_id in {"XP07", "XP08"}:
        model = evaluate_pair_composition({"kind": "presentation-substitution", "positive_pair": ["c17-positive", "cpp20-positive"], "substitution": control_id}, records_by_id, fixture_manifest)
        ok = model["p4_language_credit"] is False
        return {"control_id": control_id, "state": "pass" if ok else "fail", "p4_language_credit": False, "guest_entry_required": True, "model": model, "reason": "presentation-lane substitution may load but receives no language credit"}
    if control_id == "positive-pair":
        outcome = positive_language_credit(records_by_id, fixture_manifest)
        return {"control_id": control_id, "state": "pass" if outcome["p4_language_credit"] else "fail", **outcome}
    raise HarnessError(f"unknown pair comparator control {control_id}")


def _pair_control_cell(control_id: str, records: dict[str, dict[str, Any]], manifest: dict[str, Any]) -> dict[str, Any]:
    outcome = pair_comparator_control(control_id, records, manifest)
    positive = pair_comparator_control("positive-pair", records, manifest)
    xp07 = pair_comparator_control("XP07", records, manifest)
    xp08 = pair_comparator_control("XP08", records, manifest)
    observed = {"control_evaluation": outcome, "positive_pair_acceptance": positive, "xp07_no_credit": xp07, "xp08_no_credit": xp08}
    controls_ok = positive.get("p4_language_credit") is True and xp07.get("p4_language_credit") is False and xp08.get("p4_language_credit") is False
    ok = outcome["state"] == "pass" and controls_ok
    return cell(control_id, "pass" if ok else "fail", {"p4_language_credit": False, "guest_entry_required": False}, observed, outcome["reason"] + "; positive pair and XP no-credit logic also evaluated")


def evaluate_matrix(matrix_result: dict[str, Any], registry: dict[str, Any] | None = None, fixture_manifest: dict[str, Any] | None = None, identities: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    registry = registry or load_json(ROOT / REGISTRY_PATH)
    fixture_manifest = fixture_manifest or load_json(ROOT / FIXTURE_MANIFEST_PATH)
    identities = identities or load_json(ROOT / IDENTITIES_PATH)
    records = {record["fixture_id"]: record for record in identities["records"]}
    entries = {str(entry.get("case_id")): entry for entry in matrix_result.get("entries", [])}
    cells: list[dict[str, Any]] = []
    for case in registry["abi_negative_matrix"]["cases"]:
        case_id = case["case_id"]
        for direction in ("GH", "HG"):
            spec = case["directions"][direction]
            cid = spec["cell_id"]
            if spec["requiredness"] == "reference-only-not-applicable":
                cells.append(reference_only_na_cell(cid, spec["static_not_applicable_id"], spec["rationale"]))
                continue
            expected = spec.get("expected") or spec.get("expected_when_constructible")
            cells.append(negative_rejection_cell(cid, entries.get(cid), expected, construction_inability=False, bounded_missing_id=(spec.get("bounded_missing_id") or registry["cell_requiredness"][cid].get("bounded_missing_id"))))
    for case in registry["wrong_language_shape_matrix"]["cases"]:
        cid = case["cell_id"]
        if case["case_id"] in {"XP07", "XP08"}:
            cells.append(xp_valid_accept_cell(cid, entries.get(cid), case["expected"]))
        else:
            cells.append(negative_rejection_cell(cid, entries.get(cid), case["expected"]))
    corpus_by_id = {case["case_id"]: case for case in registry["corpus"]["cases"]}
    def digest_for(case_name: str, lang: str) -> str | None:
        return (((entries.get(corpus_entry_case_id(case_name, lang)) or {}).get("call") or {}).get("output_sha256"))
    for corpus_case in CORPUS_CASES:
        c16 = None
        if corpus_case in {"C16a", "C16b"}:
            other = "C16b" if corpus_case == "C16a" else "C16a"
            c16 = {
                "counterpart_case_id": other,
                "c17_counterpart_output_sha256": digest_for(other, "c17"),
                "cpp20_counterpart_output_sha256": digest_for(other, "cpp20"),
                "c17_digest_differs_from_counterpart": digest_for(corpus_case, "c17") != digest_for(other, "c17") if digest_for(corpus_case, "c17") and digest_for(other, "c17") else None,
                "cpp20_digest_differs_from_counterpart": digest_for(corpus_case, "cpp20") != digest_for(other, "cpp20") if digest_for(corpus_case, "cpp20") and digest_for(other, "cpp20") else None,
            }
        cells.append(aggregate_corpus_cell(corpus_by_id[corpus_case], entries.get(corpus_entry_case_id(corpus_case, "c17")), entries.get(corpus_entry_case_id(corpus_case, "cpp20")), c16_counterpart=c16))
    correct_c17 = corpus_by_id["C04"]["expected"]["markers"]["c17"]["output_sha256"]
    cells.append(semantic_negative_cell(entries.get("W6-SEM-01-C04"), correct_c17))
    cells.append(_pair_control_cell("W6-CTL-SAME-LANG", records, fixture_manifest))
    cells.append(_pair_control_cell("W6-CTL-WAT", records, fixture_manifest))
    cells.extend([same_engine_cell(matrix_result), runtime_config_cell(matrix_result), fuel_calibration_cell(matrix_result)])
    emitted = {item["cell_id"] for item in cells}
    required = set(registry["cell_requiredness"].keys())
    if emitted != required:
        raise HarnessError("evaluate_matrix emitted cell inventory mismatch: " + repr({"missing": sorted(required - emitted), "extra": sorted(emitted - required), "emitted_count": len(emitted), "required_count": len(required)}))
    if len(emitted) != len(cells):
        raise HarnessError("evaluate_matrix emitted duplicate cell ids")
    for item in cells:
        allowed = registry["cell_requiredness"][item["cell_id"]]["allowed_states"]
        if item["state"] not in allowed:
            raise HarnessError(f"cell {item['cell_id']} state {item['state']} outside registry allowed states {allowed}")
    return cells
