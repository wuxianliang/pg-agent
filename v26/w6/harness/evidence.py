"""O_EXCL evidence writer and schema-shaped evidence/summary/handoff builders.

Lane D self-tests use TemporaryDirectory scratch space.  The writer refuses
coordinator-only v26/w6/evidence and v26/w6/handoff paths unless a future
coordinator explicitly opts in; this lane never opts in.
"""
from __future__ import annotations

from datetime import datetime, timezone
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import time
from typing import Any

from .common import (
    ROOT,
    HarnessError,
    SecretDetected,
    canonical_json_bytes,
    canonical_sha256,
    load_json,
    scan_secrets,
    scrub_absolute_paths,
    sha256_bytes,
)
from .identity import REGISTRY_PATH

EVIDENCE_SCHEMA_PATH = "v26/w6/schemas/evidence-case.schema.json"
SUMMARY_SCHEMA_PATH = "v26/w6/schemas/summary.schema.json"
HANDOFF_SCHEMA_PATH = "v26/w6/schemas/handoff.schema.json"
CONDITIONAL_MISSING_IDS = frozenset({"W6-MISS-01", "W6-MISS-02"})
FORBIDDEN_DEPENDENCIES = [
    "production_enablement",
    "q2_c1_implementation_approval",
    "contract_version_upgrade",
    "w7_release",
    "host_imports_or_wasi",
    "rust_or_swift_wasm_readiness",
    "independent_compiler_ecosystem_diversity",
    "postgresql_catalog_or_trust_chain_executor",
    "performance_or_latency_guarantee",
]

CONTROL_GLOBAL_CELL_IDS = (
    "W6-CTL-SAME-LANG",
    "W6-CTL-WAT",
    "same_engine_primary",
    "runtime_config_exact_match",
    "fuel_calibration",
)
COMPARATOR_CELL_COUNT = 61
CASE_STATE_COUNT = 56
EVIDENCE_RECORD_COUNT = 75
TRAP_COMPARISON_BASIS = "trap_fact_sha256"
TRAP_EXPECTED_FACTS = {
    "call_kind": "trap",
    "canonical_realloc_entered": True,
    "step_entered": False,
    "trap_variant": "unreachable",
}


def registry() -> dict[str, Any]:
    return load_json(ROOT / REGISTRY_PATH)


_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _nullable_sha256(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and _HEX64_RE.fullmatch(value):
        return value
    raise HarnessError(f"{field} must be lowercase 64-hex or null")


def _required_sha256(value: Any, field: str) -> str:
    result = _nullable_sha256(value, field)
    if result is None:
        raise HarnessError(f"{field} must be lowercase 64-hex")
    return result


def _sha256_utf8(text: str) -> str:
    if not isinstance(text, str):
        raise HarnessError("error_string must be a string")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fact_digest(facts: dict[str, Any]) -> str:
    return canonical_sha256(facts)


def _nullable_length(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise HarnessError(f"{field} must be an integer length or null")
    return value


def _required_length(value: Any, field: str) -> int:
    result = _nullable_length(value, field)
    if result is None:
        raise HarnessError(f"{field} must be an integer length")
    return result


def _host_call(host_result: dict[str, Any] | None) -> dict[str, Any] | None:
    if host_result is None:
        return None
    if not isinstance(host_result, dict):
        raise HarnessError("host_result must be a dict or None")
    call = host_result.get("call") or {}
    if not isinstance(call, dict):
        raise HarnessError("host_result.call must be a dict when present")
    return call


def boundary_text() -> str:
    return registry()["evidence_contract"]["boundary_text"]


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"w6-{stamp}-{os.getpid()}x{time.time_ns() % 1_000_000_000}"


def preauthorized_missing_vocabulary(reg: dict[str, Any] | None = None) -> list[str]:
    reg = reg or registry()
    return list(reg["handoff_contract"]["preauthorized_missing_id_vocabulary"])


def standing_scope_gap_ids(reg: dict[str, Any] | None = None) -> list[str]:
    """Registry-derived standing gaps: vocabulary minus the two conditional IDs."""
    return sorted(set(preauthorized_missing_vocabulary(reg)) - set(CONDITIONAL_MISSING_IDS))


def canonical_preauthorized_missing(recorded_ids: list[str] | tuple[str, ...], reg: dict[str, Any] | None = None) -> list[str]:
    vocabulary = preauthorized_missing_vocabulary(reg)
    unknown = sorted(set(recorded_ids) - set(vocabulary))
    if unknown:
        raise HarnessError(f"unregistered preauthorized missing ids: {unknown}")
    return sorted(set(recorded_ids))


def producers_not_distinguishing(measurement: dict[str, Any] | None) -> bool:
    """Absence/indistinguishability both count as not distinguishing frontends."""
    if not measurement or measurement.get("measured") is not True:
        return True
    return measurement.get("distinguishes_frontends") is not True


def derive_preauthorized_missing(missing_measurements: dict[str, Any], *, green: bool, reg: dict[str, Any] | None = None) -> list[str]:
    """Apply the registry handoff emission rule from one same source.

    W6-MISS-03..09 are standing scope gaps emitted on green.  W6-MISS-01 is
    conditional on actual async-mutant construction inability.  W6-MISS-02 is
    conditional on an explicit producers-section measurement that is absent or
    does not distinguish frontends.
    """
    vocabulary = set(preauthorized_missing_vocabulary(reg))
    ids: set[str] = set()
    if green:
        ids.update(standing_scope_gap_ids(reg))
    if missing_measurements.get("async_mutant_construction_inability") is True:
        ids.add("W6-MISS-01")
    producers = missing_measurements.get("producers_section_measurement") or missing_measurements.get("producers_section")
    if producers_not_distinguishing(producers):
        ids.add("W6-MISS-02")
    unknown = ids - vocabulary
    if unknown:
        raise HarnessError(f"internal unregistered preauthorized ids: {sorted(unknown)}")
    return sorted(ids)


def load_missing_measurements(fixture_manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    from .identity import FIXTURE_MANIFEST_PATH

    manifest = fixture_manifest or load_json(ROOT / FIXTURE_MANIFEST_PATH)
    producers = manifest.get("producers_section_measurement")
    return {
        "async_mutant_construction_inability": False,
        "async_mutant_construction_basis": "V11 async mutant artifact is present and constructible; W6-MISS-01 is not emitted",
        "producers_section_measurement": producers,
        "producers_section_basis": (producers or {}).get("measurement_basis") if producers else "producers measurement absent; absence counts as not distinguishing",
    }


def analyze_cells_against_registry(cells: list[dict[str, Any]], reg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fail-closed missing/state classification; never trusts caller omission."""
    reg = reg or registry()
    requiredness = reg["cell_requiredness"]
    expected_ids = set(requiredness)
    actual_ids = [str(item.get("cell_id")) for item in cells]
    actual_set = set(actual_ids)
    duplicate_ids = sorted({cid for cid in actual_ids if actual_ids.count(cid) > 1})
    missing_inventory = sorted(expected_ids - actual_set)
    extra_inventory = sorted(actual_set - expected_ids)
    counts: dict[str, int] = {"pass": 0, "fail": 0, "missing": 0, "not-applicable": 0}
    fail_cells = []
    missing_cells = []
    bounded_required_missing = []
    unexpected_missing = []
    invalid_states = []
    for item in cells:
        cid = item.get("cell_id")
        state = item.get("state")
        counts[state] = counts.get(state, 0) + 1
        spec = requiredness.get(cid)
        if spec is None:
            invalid_states.append({"cell_id": cid, "state": state, "problem": "unknown cell"})
            continue
        if state not in spec["allowed_states"]:
            invalid_states.append({"cell_id": cid, "state": state, "problem": "state outside registry allowed_states"})
        if state == "fail":
            fail_cells.append(cid)
        if state == "missing":
            missing_cells.append(cid)
            bounded = spec.get("bounded_missing_id")
            explicit_trigger = (
                bounded
                and item.get("bounded_missing_id") == bounded
                and item.get("construction_inability_recorded") is True
            )
            if explicit_trigger:
                bounded_required_missing.append({"cell_id": cid, "bounded_missing_id": bounded})
            else:
                unexpected_missing.append({"cell_id": cid, "missing_classification": spec.get("missing_classification"), "reason": "missing cell lacks explicit valid bounded/preauthorized trigger metadata"})
    exact_inventory = not duplicate_ids and not missing_inventory and not extra_inventory
    return {
        "exact_inventory": exact_inventory,
        "duplicate_cell_ids": duplicate_ids,
        "missing_registry_cell_ids": missing_inventory,
        "extra_cell_ids": extra_inventory,
        "cell_counts": counts,
        "fail_cells": fail_cells,
        "missing_cells": missing_cells,
        "bounded_required_missing": bounded_required_missing,
        "valid_bounded_missing_ids": sorted({row["bounded_missing_id"] for row in bounded_required_missing}),
        "unexpected_missing": unexpected_missing,
        "invalid_states": invalid_states,
    }


def validate_with_schema(value: dict[str, Any], schema_path: str) -> None:
    import jsonschema

    schema = load_json(ROOT / schema_path)
    jsonschema.validate(value, schema)


class EvidenceWriter:
    """Append-only JSON writer.  A failed write/scan permanently poisons the writer."""

    def __init__(self, directory: Path, *, allow_coordinator_paths: bool = False):
        resolved = directory.resolve()
        protected = [ROOT / "v26" / "w6" / "evidence", ROOT / "v26" / "w6" / "handoff"]
        if not allow_coordinator_paths and any(resolved == base or base in resolved.parents for base in protected):
            raise HarnessError("Lane D writer refusal: coordinator evidence/handoff paths are outside Lane D write authority")
        self.directory = resolved
        self.poisoned = False
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        current = self.directory
        while current != ROOT and ROOT in current.parents:
            os.chmod(current, 0o700)
            if current == self.directory.parent:
                break
            current = current.parent
        os.chmod(self.directory, 0o700)

    def write_json(self, name: str, value: dict[str, Any], *, schema_path: str | None = None) -> dict[str, Any]:
        if self.poisoned:
            raise HarnessError("evidence writer is poisoned")
        try:
            if schema_path is not None:
                validate_with_schema(value, schema_path)
            rel = PurePosixPath(name)
            if rel.is_absolute() or not rel.parts or any(part in {"..", "."} for part in rel.parts):
                raise HarnessError("invalid evidence relative name")
            scrubbed = scrub_absolute_paths(value)
            scan_secrets(scrubbed)
            payload = canonical_json_bytes(scrubbed)
            scan_secrets(payload)
            target = self.directory / Path(*rel.parts)
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(target.parent, 0o700)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(target, flags, 0o600)
            try:
                with os.fdopen(fd, "wb") as handle:
                    fd = -1
                    os.fchmod(handle.fileno(), 0o600)
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
            finally:
                if fd >= 0:
                    os.close(fd)
            return {"path": name, "sha256": sha256_bytes(payload), "size_bytes": len(payload), "mode": "0600", "write_mode": "O_EXCL"}
        except BaseException:
            self.poisoned = True
            raise


def empty_byte_inspection(reason: str) -> dict[str, Any]:
    return {
        "target_core_count": None,
        "lift_graph_sha256": None,
        "module_index": None,
        "instance_index": None,
        "core_func_index": None,
        "canonical_options": [],
        "main_imports_sha256": None,
        "nonmain_modules_sha256": None,
        "exports_sha256": None,
        "legacy_names_found": [],
        "unknown_exports_found": [],
        "availability": reason,
    }


def null_engine(reason: str) -> dict[str, Any]:
    return {
        "engine_id": None,
        "pid": None,
        "start_token": None,
        "config_source_sha256": None,
        "wasmtime": "44.0.0",
        "engine_fingerprint": None,
        "compiler_options_digest": None,
        "same_engine_group": None,
        "engine_new_count": None,
        "availability": reason,
    }


def abi_xp_oracle() -> dict[str, Any]:
    return {"case_id": None, "expected_sha256": None, "observed_sha256": None, "comparison": "not-run"}


def _corpus_case_parts(case: dict[str, Any], lang: str) -> tuple[str, dict[str, Any], str]:
    if lang not in {"c17", "cpp20"}:
        raise HarnessError(f"unknown corpus frontend language: {lang}")
    if not isinstance(case, dict):
        raise HarnessError("corpus case must be a dict")
    case_id = case.get("case_id")
    expected = case.get("expected")
    if not isinstance(case_id, str) or not case_id:
        raise HarnessError("corpus case_id must be a non-empty string")
    if not isinstance(expected, dict):
        raise HarnessError(f"corpus case {case_id} expected object missing")
    kind = expected.get("kind")
    if kind not in {"ok", "err", "trap"}:
        raise HarnessError(f"unknown corpus kind for {case_id}: {kind}")
    return case_id, expected, kind


def build_corpus_oracle(case: dict[str, Any], lang: str, host_result: dict[str, Any] | None) -> dict[str, Any]:
    """Build the per-kind, per-frontend evidence oracle without using aggregate cell state."""
    case_id, expected, kind = _corpus_case_parts(case, lang)
    call = _host_call(host_result)
    present = host_result is not None

    if kind == "ok":
        markers = expected.get("markers")
        marker = markers.get(lang) if isinstance(markers, dict) else None
        if not isinstance(marker, dict):
            raise HarnessError(f"corpus case {case_id} lacks marker for {lang}")
        expected_sha256 = _required_sha256(marker.get("output_sha256"), f"{case_id}.{lang}.expected.output_sha256")
        expected_length = _required_length(expected.get("output_length_bytes"), f"{case_id}.expected.output_length_bytes")
        observed_sha256 = None
        observed_length = None
        comparison = "not-run"
        if present:
            assert call is not None
            observed_sha256 = _nullable_sha256(call.get("output_sha256"), f"{case_id}.{lang}.call.output_sha256")
            observed_length = _nullable_length(call.get("output_len"), f"{case_id}.{lang}.call.output_len") if "output_len" in call else None
            exact = (
                call.get("kind") == "ok"
                and observed_sha256 is not None
                and observed_sha256 == expected_sha256
                and observed_length is not None
                and observed_length == expected_length
            )
            comparison = "exact" if exact else "mismatch"
        return {
            "case_id": case_id,
            "kind": "ok",
            "comparison_basis": "output_sha256",
            "expected_sha256": expected_sha256,
            "observed_sha256": observed_sha256,
            "expected_length_bytes": expected_length,
            "observed_length_bytes": observed_length,
            "comparison": comparison,
        }

    if kind == "err":
        error_string = expected.get("error_string")
        if error_string is None:
            raise HarnessError(f"corpus case {case_id} err expectation lacks error_string")
        error_string_sha256 = _sha256_utf8(error_string)
        observed_sha256 = None
        comparison = "not-run"
        if present:
            assert call is not None
            if call.get("error_sha256") is not None:
                _nullable_sha256(call.get("error_sha256"), f"{case_id}.{lang}.call.error_sha256")
            if call.get("kind") == "guest_err":
                observed_sha256 = _nullable_sha256(call.get("error_sha256"), f"{case_id}.{lang}.call.error_sha256")
            exact = call.get("kind") == "guest_err" and observed_sha256 == error_string_sha256
            comparison = "exact" if exact else "mismatch"
        return {
            "case_id": case_id,
            "kind": "err",
            "comparison_basis": "error_string_utf8_sha256",
            "error_string": error_string,
            "error_string_sha256": error_string_sha256,
            "expected_sha256": error_string_sha256,
            "observed_sha256": observed_sha256,
            "comparison": comparison,
        }

    expected_facts = dict(TRAP_EXPECTED_FACTS)
    expected_sha256 = _fact_digest(expected_facts)
    observed_facts = None
    observed_sha256 = None
    comparison = "not-run"
    if present:
        assert call is not None
        observed_facts = {
            "call_kind": call.get("kind"),
            "canonical_realloc_entered": call.get("canonical_realloc_entered"),
            "step_entered": call.get("step_entered"),
            "trap_variant": call.get("trap_variant"),
        }
        observed_sha256 = _fact_digest(observed_facts)
        exact = observed_facts == expected_facts and observed_sha256 == expected_sha256
        comparison = "exact" if exact else "mismatch"
    return {
        "case_id": case_id,
        "kind": "trap",
        "comparison_basis": TRAP_COMPARISON_BASIS,
        "expected_sha256": expected_sha256,
        "observed_sha256": observed_sha256,
        "expected_facts": expected_facts,
        "observed_facts": observed_facts,
        "comparison": comparison,
    }


def build_semantic_oracle(correct_sha256: str, host_result: dict[str, Any] | None) -> dict[str, Any]:
    correct = _required_sha256(correct_sha256, "semantic correct_sha256")
    call = _host_call(host_result)
    observed_sha256 = None
    comparison = "not-run"
    if host_result is not None:
        assert call is not None
        output_sha256 = _nullable_sha256(call.get("output_sha256"), "semantic call.output_sha256")
        comparable = call.get("kind") == "ok" and output_sha256 is not None
        if comparable:
            observed_sha256 = output_sha256
            comparison = "exact" if output_sha256 == correct else "mismatch"
    return {
        "case_id": "C04",
        "kind": "ok",
        "comparison_basis": "output_sha256",
        "expected_comparison": "mismatch",
        "expected_sha256": correct,
        "observed_sha256": observed_sha256,
        "comparison": comparison,
    }


def build_case_evidence(
    *,
    run_id: str,
    case_id: str,
    host_result: dict[str, Any],
    oracle: dict[str, Any] | None,
    cells: list[dict[str, Any]],
    raw_refs: dict[str, str] | None = None,
    attempt_kind: str = "valid",
    supersedes_run_id: str | None = None,
) -> dict[str, Any]:
    """Map an actual host result faithfully into the evidence-case shape."""
    stage = dict(host_result.get("stage") or {"name": "host_input", "outcome": "error", "class": "host_input_error"})
    byte_inspection = host_result.get("byte_inspection") or empty_byte_inspection("not-produced-by-host-for-this-stage")
    engine = host_result.get("engine") or null_engine("not-produced-by-host-for-this-entry")
    lifecycle = host_result.get("lifecycle") or {
        "store_id": None,
        "instance_id": None,
        "deserialize_attempted": False,
        "guest_entered": False,
        "availability": "not-produced-by-host-for-this-entry",
    }
    call = host_result.get("call") or {"kind": "not_called", "output_sha256": None, "output_bytes_ref": None, "error_sha256": None, "trap_variant": None, "fuel_consumed": None}
    oracle_value = oracle or abi_xp_oracle()
    evidence = {
        "schema_version": "w6-evidence-v1",
        "run_id": run_id,
        "case_id": case_id,
        "attempt_kind": attempt_kind,
        "supersedes_run_id": supersedes_run_id,
        "frontend": host_result.get("frontend") or {},
        "identity": host_result.get("identity") or {},
        "stage": stage,
        "byte_inspection": byte_inspection,
        "engine": engine,
        "lifecycle": lifecycle,
        "call": call,
        "oracle": oracle_value,
        "cells": cells,
        "raw_refs": raw_refs or {},
        "authorization_boundary": "spike_only_not_production",
        "boundary_text": boundary_text(),
        "execution_basis": "actual-host-result",
    }
    return scrub_absolute_paths(evidence)


def build_reference_only_evidence(
    *,
    run_id: str,
    case_id: str,
    identity_record: dict[str, Any],
    na_cell: dict[str, Any],
    attempt_kind: str = "valid",
) -> dict[str, Any]:
    """Unambiguous non-executed rationale record for registry-static NA cells."""
    evidence = {
        "schema_version": "w6-evidence-v1",
        "run_id": run_id,
        "case_id": case_id,
        "attempt_kind": attempt_kind,
        "supersedes_run_id": None,
        "frontend": identity_record["frontend"],
        "identity": {
            "artifact_digest": identity_record["artifact_digest"],
            "source_digest": identity_record["source_digest"],
            "descriptor_digest": identity_record["descriptor_digest"],
            "component_sha256": identity_record["component_sha256"],
            "cwasm_digest": identity_record["cwasm_digest"],
        },
        "stage": {"name": "reference_only_not_executed", "outcome": "not-applicable", "class": None, "observed_abi_sha256": None},
        "byte_inspection": empty_byte_inspection("reference-only-not-executed"),
        "engine": null_engine("reference-only-not-executed"),
        "lifecycle": {"store_id": None, "instance_id": None, "deserialize_attempted": False, "guest_entered": False},
        "call": {"kind": "not_called", "output_sha256": None, "output_bytes_ref": None, "error_sha256": None, "trap_variant": None, "fuel_consumed": None},
        "oracle": abi_xp_oracle(),
        "cells": [na_cell],
        "raw_refs": {},
        "authorization_boundary": "spike_only_not_production",
        "boundary_text": boundary_text(),
        "execution_basis": "reference-only-rationale-record-not-executed",
    }
    return scrub_absolute_paths(evidence)


def _w6_inventory(reg: dict[str, Any]) -> dict[str, Any]:
    """Derive the W6 id inventory from the registry, hardcoding only the five control ids."""
    try:
        abi_ids: list[str] = []
        reference_only_abi: set[str] = set()
        for case in reg["abi_negative_matrix"]["cases"]:
            for direction in ("GH", "HG"):
                spec = case["directions"][direction]
                cid = spec["cell_id"]
                abi_ids.append(cid)
                if spec.get("requiredness") == "reference-only-not-applicable":
                    reference_only_abi.add(cid)
        xp_ids = [case["cell_id"] for case in reg["wrong_language_shape_matrix"]["cases"]]
        corpus_ids = [case["cell_id"] for case in reg["corpus"]["cases"]]
        semantic_id = reg["semantic_negative"]["case_id"]
    except (KeyError, TypeError) as exc:
        raise HarnessError("registry does not expose the required W6 cell inventory") from exc
    control_ids = list(CONTROL_GLOBAL_CELL_IDS)
    all_cell_ids = abi_ids + xp_ids + corpus_ids + [semantic_id] + control_ids
    case_state_ids = abi_ids + xp_ids + corpus_ids + [semantic_id]
    evidence_ids = abi_ids + xp_ids + [f"{cid}-{lang}" for cid in corpus_ids for lang in ("c17", "cpp20")] + [semantic_id]
    if len(all_cell_ids) != len(set(all_cell_ids)):
        raise HarnessError("registry-derived W6 cell inventory contains duplicate ids")
    requiredness = reg.get("cell_requiredness")
    if not isinstance(requiredness, dict) or set(requiredness) != set(all_cell_ids):
        raise HarnessError("registry-derived W6 cell inventory does not match cell_requiredness")
    if len(all_cell_ids) != COMPARATOR_CELL_COUNT or len(case_state_ids) != CASE_STATE_COUNT or len(evidence_ids) != EVIDENCE_RECORD_COUNT:
        raise HarnessError(
            "registry-derived W6 inventory count mismatch: "
            + repr({"cells": len(all_cell_ids), "case_states": len(case_state_ids), "evidence": len(evidence_ids)})
        )
    return {
        "abi_ids": abi_ids,
        "xp_ids": xp_ids,
        "corpus_ids": corpus_ids,
        "semantic_id": semantic_id,
        "control_ids": control_ids,
        "all_cell_ids": all_cell_ids,
        "case_state_ids": case_state_ids,
        "evidence_ids": evidence_ids,
        "reference_only_abi": reference_only_abi,
    }


def reconcile_w6_accounting(
    cells: list[dict[str, Any]],
    case_states: dict[str, str],
    evidence_keys: dict[str, str] | list[str],
) -> dict[str, Any]:
    """Reconcile the 61 comparator cells, 56 case-state keys, and 75 evidence keys."""
    inv = _w6_inventory(registry())
    if not isinstance(cells, list):
        raise HarnessError("W6 accounting rule 1: cells must be a list")
    cell_ids: list[str] = []
    states: dict[str, str] = {}
    for item in cells:
        if not isinstance(item, dict) or not isinstance(item.get("cell_id"), str):
            raise HarnessError("W6 accounting rule 1: every cell must have a string cell_id")
        cell_ids.append(item["cell_id"])
        states[item["cell_id"]] = item.get("state")
    duplicate_ids = sorted({cid for cid in cell_ids if cell_ids.count(cid) > 1})
    expected_cell_set = set(inv["all_cell_ids"])
    actual_cell_set = set(cell_ids)
    if len(cell_ids) != COMPARATOR_CELL_COUNT or len(actual_cell_set) != COMPARATOR_CELL_COUNT or actual_cell_set != expected_cell_set:
        raise HarnessError(
            "W6 accounting rule 1 cell inventory mismatch: "
            + repr({"duplicates": duplicate_ids, "missing": sorted(expected_cell_set - actual_cell_set), "extra": sorted(actual_cell_set - expected_cell_set), "count": len(cell_ids)})
        )

    legal_states = {"pass", "fail", "missing", "not-applicable"}
    invalid_states = {cid: states[cid] for cid in inv["all_cell_ids"] if states[cid] not in legal_states}
    if invalid_states:
        raise HarnessError(f"W6 accounting rule 2 invalid cell states: {invalid_states}")

    if not isinstance(case_states, dict):
        raise HarnessError("W6 accounting rule 3: case_states must be a dict")
    invalid_case_keys = sorted(repr(key) for key in case_states if not isinstance(key, str))
    if invalid_case_keys:
        raise HarnessError(f"W6 accounting rule 3 non-string case-state keys: {invalid_case_keys}")
    expected_case_set = set(inv["case_state_ids"])
    actual_case_set = set(case_states)
    if actual_case_set != expected_case_set:
        raise HarnessError(
            "W6 accounting rule 3 case-state key mismatch: "
            + repr({"missing": sorted(expected_case_set - actual_case_set), "extra": sorted(actual_case_set - expected_case_set), "count": len(actual_case_set)})
        )
    mismatched_states = sorted(cid for cid in inv["case_state_ids"] if case_states[cid] != states[cid])
    if mismatched_states:
        raise HarnessError(f"W6 accounting rule 3 case/cell state mismatches: {mismatched_states}")

    if isinstance(evidence_keys, dict):
        actual_evidence_keys = list(evidence_keys.keys())
        digest_values = evidence_keys
    elif isinstance(evidence_keys, list):
        actual_evidence_keys = list(evidence_keys)
        digest_values = None
    else:
        raise HarnessError("W6 accounting rule 4: evidence_keys must be a list or digest dict")
    invalid_evidence_keys = sorted(repr(key) for key in actual_evidence_keys if not isinstance(key, str))
    if invalid_evidence_keys:
        raise HarnessError(f"W6 accounting rule 4 non-string evidence keys: {invalid_evidence_keys}")
    duplicate_evidence = sorted({key for key in actual_evidence_keys if actual_evidence_keys.count(key) > 1})
    expected_evidence_set = set(inv["evidence_ids"])
    actual_evidence_set = set(actual_evidence_keys)
    if len(actual_evidence_keys) != EVIDENCE_RECORD_COUNT or actual_evidence_set != expected_evidence_set:
        raise HarnessError(
            "W6 accounting rule 4 evidence-key inventory mismatch: "
            + repr({"duplicates": duplicate_evidence, "missing": sorted(expected_evidence_set - actual_evidence_set), "extra": sorted(actual_evidence_set - expected_evidence_set), "count": len(actual_evidence_keys)})
        )
    if duplicate_evidence:
        raise HarnessError(f"W6 accounting rule 4 duplicate evidence keys: {duplicate_evidence}")
    if digest_values is not None:
        bad_digests = sorted(key for key, value in digest_values.items() if not (isinstance(value, str) and _HEX64_RE.fullmatch(value)))
        if bad_digests:
            raise HarnessError(f"W6 accounting rule 5 malformed evidence digests: {bad_digests}")

    comparator_states = {cid: states[cid] for cid in inv["all_cell_ids"]}
    control_states = {cid: states[cid] for cid in CONTROL_GLOBAL_CELL_IDS}
    return {
        "comparator_cells": COMPARATOR_CELL_COUNT,
        "case_state_keys": CASE_STATE_COUNT,
        "per_case_evidence_records": EVIDENCE_RECORD_COUNT,
        "control_global_without_evidence": list(CONTROL_GLOBAL_CELL_IDS),
        "control_global_cell_states": control_states,
        "comparator_cell_states": comparator_states,
    }


def build_evidence_plan(
    run_id: str,
    registry: dict[str, Any],
    identities: dict[str, dict[str, Any]],
    entries: list[dict[str, Any]],
    cells: list[dict[str, Any]],
) -> dict[str, Any]:
    """Pure production evidence-mapping seam: construct all payloads before any writer exists."""
    inv = _w6_inventory(registry)
    if not isinstance(entries, list):
        raise HarnessError("matrix entries must be a list")
    if not isinstance(cells, list):
        raise HarnessError("comparator cells must be a list")
    if not isinstance(identities, dict):
        raise HarnessError("identities must be a fixture-id map")

    by_case: dict[str, dict[str, Any]] = {}
    duplicate_entries = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("case_id"), str):
            raise HarnessError("every matrix entry must be a dict with a string case_id")
        case_key = entry["case_id"]
        if case_key in by_case:
            duplicate_entries.append(case_key)
        by_case[case_key] = entry
    if duplicate_entries:
        raise HarnessError(f"duplicate matrix entries: {sorted(duplicate_entries)}")

    by_cell: dict[str, dict[str, Any]] = {}
    duplicate_cells = []
    for item in cells:
        if not isinstance(item, dict) or not isinstance(item.get("cell_id"), str):
            raise HarnessError("every comparator cell must be a dict with a string cell_id")
        cid = item["cell_id"]
        if cid in by_cell:
            duplicate_cells.append(cid)
        by_cell[cid] = item
    if duplicate_cells:
        raise HarnessError(f"duplicate comparator cells: {sorted(duplicate_cells)}")

    def cell_for(cid: str) -> dict[str, Any]:
        found = by_cell.get(cid)
        if found is None:
            raise HarnessError(f"required comparator cell absent before evidence write: {cid}")
        if "state" not in found:
            raise HarnessError(f"required comparator cell lacks state before evidence write: {cid}")
        return found

    def host_for(entry_id: str) -> dict[str, Any]:
        found = by_case.get(entry_id)
        if found is None:
            raise HarnessError(f"required host entry absent before evidence write: {entry_id}")
        return found

    records: list[dict[str, Any]] = []
    case_states: dict[str, str] = {}
    evidence_keys: list[str] = []

    def append_record(key: str, evidence: dict[str, Any], state: str) -> None:
        records.append({"key": key, "filename": f"{key}.json", "evidence": evidence})
        evidence_keys.append(key)
        case_states[key] = state

    for case in registry["abi_negative_matrix"]["cases"]:
        for direction in ("GH", "HG"):
            spec = case["directions"][direction]
            cid = spec["cell_id"]
            comparator_cell = cell_for(cid)
            if spec.get("requiredness") == "reference-only-not-applicable":
                identity_record = identities.get("baseline-wat-control")
                if not isinstance(identity_record, dict):
                    raise HarnessError("baseline-wat-control identity missing before reference-only evidence write")
                evidence = build_reference_only_evidence(
                    run_id=run_id,
                    case_id=cid,
                    identity_record=identity_record,
                    na_cell=copy.deepcopy(comparator_cell),
                )
            else:
                host_result = host_for(cid)
                evidence = build_case_evidence(
                    run_id=run_id,
                    case_id=cid,
                    host_result=host_result,
                    oracle=abi_xp_oracle(),
                    cells=[copy.deepcopy(comparator_cell)],
                    raw_refs={"host_result": canonical_sha256(host_result)},
                )
            append_record(cid, evidence, comparator_cell["state"])

    for case in registry["wrong_language_shape_matrix"]["cases"]:
        cid = case["cell_id"]
        comparator_cell = cell_for(cid)
        host_result = host_for(cid)
        evidence = build_case_evidence(
            run_id=run_id,
            case_id=cid,
            host_result=host_result,
            oracle=abi_xp_oracle(),
            cells=[copy.deepcopy(comparator_cell)],
            raw_refs={"host_result": canonical_sha256(host_result)},
        )
        append_record(cid, evidence, comparator_cell["state"])

    corpus_cases = {case["case_id"]: case for case in registry["corpus"]["cases"]}
    for case in registry["corpus"]["cases"]:
        corpus_case_id = case["case_id"]
        cid = case["cell_id"]
        comparator_cell = cell_for(cid)
        for lang in ("c17", "cpp20"):
            entry_id = f"W6-CORPUS-{corpus_case_id}-{lang}"
            host_result = host_for(entry_id)
            oracle = build_corpus_oracle(case, lang, host_result)
            key = f"{cid}-{lang}"
            evidence = build_case_evidence(
                run_id=run_id,
                case_id=key,
                host_result=host_result,
                oracle=oracle,
                cells=[copy.deepcopy(comparator_cell)],
                raw_refs={"host_result": canonical_sha256(host_result)},
            )
            records.append({"key": key, "filename": f"{key}.json", "evidence": evidence})
            evidence_keys.append(key)
        case_states[cid] = comparator_cell["state"]

    semantic_id = inv["semantic_id"]
    comparator_cell = cell_for(semantic_id)
    correct_case = corpus_cases.get("C04")
    if correct_case is None:
        raise HarnessError("registry corpus case C04 missing before semantic evidence write")
    correct_sha256 = _required_sha256(correct_case["expected"]["markers"]["c17"]["output_sha256"], "C04 c17 oracle marker")
    cell_correct = ((comparator_cell.get("expected") or {}).get("correct_c17_oracle_output_sha256"))
    if cell_correct != correct_sha256:
        raise HarnessError("C04 registry marker differs from semantic cell expected digest before evidence write")
    semantic_entry_id = f"{semantic_id}-C04"
    host_result = host_for(semantic_entry_id)
    oracle = build_semantic_oracle(correct_sha256, host_result)
    evidence = build_case_evidence(
        run_id=run_id,
        case_id=semantic_id,
        host_result=host_result,
        oracle=oracle,
        cells=[copy.deepcopy(comparator_cell)],
        raw_refs={"host_result": canonical_sha256(host_result)},
    )
    append_record(semantic_id, evidence, comparator_cell["state"])

    return {"records": records, "case_states": case_states, "evidence_keys": evidence_keys}


def build_summary(
    *,
    run_id: str,
    case_states: dict[str, str],
    cells: list[dict[str, Any]],
    evidence_sha256: dict[str, str],
    preauthorized_missing_ids: list[str] | None = None,
    required_missing: list[Any] | None = None,
    unexpected_missing: list[Any] | None = None,
    red_cases: list[str] | None = None,
    missing_measurements: dict[str, Any] | None = None,
    run_lineage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a fail-closed summary from exact registry cell inventory.

    Caller-supplied missing/red lists are validation inputs only; omissions cannot
    make the result green because the lists are independently derived here.
    """
    reg = registry()
    analysis = analyze_cells_against_registry(cells, reg)
    measurements = load_missing_measurements() if missing_measurements is None else missing_measurements
    bounded = list(analysis["bounded_required_missing"])
    unexpected = list(analysis["unexpected_missing"])
    # A V11 bounded-missing claim is valid only when async construction inability
    # is actually recorded in the measurement source.  Since the current V11
    # artifact is constructible, such a claim is otherwise unexpected.
    if any(row["bounded_missing_id"] == "W6-MISS-01" for row in bounded):
        if measurements.get("async_mutant_construction_inability") is True:
            measurements = dict(measurements)
            measurements["async_mutant_construction_inability"] = True
        else:
            unexpected.extend({"cell_id": row["cell_id"], "missing_classification": "preauthorized_trigger_not_actually_recorded", "reason": "W6-MISS-01 metadata present but construction inability measurement is false"} for row in bounded if row["bounded_missing_id"] == "W6-MISS-01")
            bounded = [row for row in bounded if row["bounded_missing_id"] != "W6-MISS-01"]
    derived_required = sorted((row for row in bounded), key=lambda row: row["cell_id"])
    derived_unexpected = sorted((row for row in unexpected), key=lambda row: row["cell_id"])
    derived_red = sorted(set((red_cases or [])) | set(analysis["fail_cells"]))
    if required_missing is not None and required_missing != derived_required:
        raise HarnessError(f"caller required_missing disagrees with registry-derived value: derived={derived_required} supplied={required_missing}")
    if unexpected_missing is not None and unexpected_missing != derived_unexpected:
        raise HarnessError(f"caller unexpected_missing disagrees with registry-derived value: derived={derived_unexpected} supplied={unexpected_missing}")
    inventory_error = not analysis["exact_inventory"]
    green_candidate = (
        not inventory_error
        and not analysis["invalid_states"]
        and not derived_red
        and not derived_unexpected
    )
    preauth = derive_preauthorized_missing(measurements, green=green_candidate, reg=reg)
    if preauthorized_missing_ids is not None and canonical_preauthorized_missing(preauthorized_missing_ids, reg) != preauth:
        raise HarnessError(f"caller preauthorized_missing_ids disagree with same-source registry emission: derived={preauth} supplied={preauthorized_missing_ids}")
    result = "pass_green_spike_only" if green_candidate else "fail"
    summary = {
        "schema_version": "w6-summary-v1",
        "result": result,
        "case_states": case_states,
        "cell_counts": analysis["cell_counts"],
        "required_missing": derived_required,
        "preauthorized_missing": preauth,
        "unexpected_missing": derived_unexpected,
        "evidence_sha256": evidence_sha256,
        "run_lineage": run_lineage or {"run_id": run_id, "attempt_kind": "valid", "supersedes_run_id": None},
        "red_cases": derived_red,
        "authorization_boundary": "spike_only_not_production",
        "missing_analysis": {
            "exact_inventory": analysis["exact_inventory"],
            "duplicate_cell_ids": analysis["duplicate_cell_ids"],
            "missing_registry_cell_ids": analysis["missing_registry_cell_ids"],
            "extra_cell_ids": analysis["extra_cell_ids"],
            "invalid_states": analysis["invalid_states"],
        },
        "missing_measurements": measurements,
    }
    if analysis["exact_inventory"]:
        cell_states = {str(item.get("cell_id")): item.get("state") for item in cells}
        summary["control_global_cell_states"] = {cid: cell_states[cid] for cid in CONTROL_GLOBAL_CELL_IDS}
    return summary


def build_handoff(
    *,
    run_id: str,
    summary: dict[str, Any],
    preauthorized_missing_ids: list[str] | None = None,
    positive_artifacts: list[dict[str, Any]],
    engine_coordinates: dict[str, Any],
    corpus_coordinates: dict[str, Any],
    supported_spike_invariants: list[str],
    open_spike_gaps: list[dict[str, Any]],
) -> dict[str, Any]:
    if summary.get("result") != "pass_green_spike_only":
        raise HarnessError("handoff builder refuses non-green summary")
    summary_preauth = canonical_preauthorized_missing(summary.get("preauthorized_missing", []))
    if preauthorized_missing_ids is not None and canonical_preauthorized_missing(preauthorized_missing_ids) != summary_preauth:
        raise HarnessError("independent handoff preauthorized list diverges from summary; refusing write")
    handoff_preauth = list(summary_preauth)
    if canonical_json_bytes(handoff_preauth) != canonical_json_bytes(summary.get("preauthorized_missing", [])):
        raise HarnessError("handoff/summary preauthorized_missing canonical arrays differ")
    return {
        "schema_version": "w6-to-w7-v1",
        "run_id": run_id,
        "gate_result": "pass_green_spike_only",
        "summary_sha256": canonical_sha256(summary),
        "authorization_boundary": "spike_only_not_production",
        "supported_spike_invariants": supported_spike_invariants,
        "preauthorized_missing": handoff_preauth,
        "forbidden_dependencies": list(FORBIDDEN_DEPENDENCIES),
        "positive_artifacts": positive_artifacts,
        "engine_coordinates": engine_coordinates,
        "corpus_coordinates": corpus_coordinates,
        "open_spike_gaps": open_spike_gaps,
    }
