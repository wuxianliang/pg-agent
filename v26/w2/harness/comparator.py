"""Machine comparator and case-evidence writer for the v26 W2 gate matrix.

The comparator is deliberately strict about the four-state vocabulary.  Absent
observations are `missing`; contradictory observations are `fail`.  A required
`missing`, `fail`, or `not-applicable` cell makes the gate red.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from .cbor_commitment import OUTPUT_COMMITMENT_CONTRACT, spot_check_result_hash
from .evidence import sha256_bytes, utc_now, write_json
from .probe_contract import (
    MEMORY_INITIAL,
    fresh_initial_facts,
    parse_probe_output,
    ProbeContractError,
    write_readback_facts,
)

STATES = frozenset({"pass", "fail", "not-applicable", "missing"})
BOUNDARY_TEXT = (
    "本证据仅支持 W2/P1 在指定版本、夹具、角色、调度及故障窗口下的对应四态判断；"
    "不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。"
)

CASE_SPECS: dict[str, dict[str, Any]] = {
    "W2-POS-01": {
        "kind": "positive",
        "level": "gate",
        "required": [
            "chain_order_exact",
            "zero_import_closed_world",
            "digest_actual_matches_declared",
            "fresh_creation",
            "guest_write_readback",
            "receipt_coordinates_exact",
            "output_commitment_spot_check",
        ],
    },
    "W2-ZI-01": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "zero_import_closed_world", "guest_entry_absent", "receipt_zero_delta"],
    },
    "W2-01A": {"kind": "adversarial", "level": "gate", "required": ["ddl_write_rejection", "catalog_zero_delta"]},
    "W2-01B": {
        "kind": "adversarial",
        "level": "gate",
        "required": [
            "chain_order_exact",
            "digest_actual_matches_declared",
            "deserialize_not_attempted",
            "guest_entry_absent",
            "receipt_zero_delta",
        ],
    },
    "W2-02A": {"kind": "adversarial", "level": "gate", "required": ["ddl_write_rejection", "catalog_zero_delta"]},
    "W2-02B": {
        "kind": "adversarial",
        "level": "gate",
        "required": [
            "chain_order_exact",
            "digest_actual_matches_declared",
            "deserialize_not_attempted",
            "guest_entry_absent",
            "receipt_zero_delta",
        ],
    },
    "W2-02C": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "attestation_rejection", "ddl_write_rejection", "guest_entry_absent", "receipt_zero_delta"],
    },
    "W2-03A": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "build_coordinate_rejection", "deserialize_not_attempted", "guest_entry_absent", "receipt_zero_delta"],
    },
    "W2-03B": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "build_coordinate_rejection", "deserialize_not_attempted", "guest_entry_absent", "receipt_zero_delta"],
    },
    "W2-03C": {
        "kind": "adversarial",
        "level": "reference",
        "required": ["chain_order_exact", "deserialize_fail_closed", "guest_entry_absent", "receipt_zero_delta"],
    },
    "W2-04A": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "fresh_creation", "guest_initial", "guest_write_readback", "guest_inherited_markers", "receipt_coordinates_exact"],
    },
    "W2-04B": {
        "kind": "adversarial",
        "level": "gate",
        "required": ["chain_order_exact", "fresh_creation", "guest_initial", "guest_write_readback", "guest_inherited_markers", "receipt_coordinates_exact", "rollback_zero_residual"],
    },
    "W2-04C": {
        "kind": "positive",
        "level": "reference",
        "required": ["chain_order_exact", "fresh_creation", "guest_initial", "guest_write_readback", "guest_inherited_markers"],
    },
    "W2-04D": {
        "kind": "control",
        "level": "gate",
        "required": ["sensitivity_control", "guest_initial", "guest_write_readback", "control_boundary"],
    },
}

CASE_ORDER = list(CASE_SPECS)

LOADER_PHASE_ORDER = {
    "artifact_source_verify": 10,
    "approval_resolve": 20,
    "build_coordinate_verify": 30,
    "cwasm_bytes_verify": 31,
    "attestation_verify": 40,
    "cwasm_deserialize": 50,
    "abi_validate": 60,
    "store_create_begin": 70,
    "store_create_end": 71,
    "instance_create_begin": 72,
    "instance_create_end": 73,
    "guest_enter": 74,
    "guest_exit": 75,
    "instance_drop_begin": 76,
    "store_drop_begin": 77,
    "instance_drop_end": 78,
    "store_drop_end": 79,
}

CORE_LIFECYCLE_PHASES = [
    "store_create_begin",
    "store_create_end",
    "instance_create_begin",
    "instance_create_end",
    "guest_enter",
    "guest_exit",
    "instance_drop_begin",
    "store_drop_begin",
    "instance_drop_end",
    "store_drop_end",
]

RECEIPT_COORDINATE_KEYS = [
    "artifact_digest",
    "source_digest",
    "cwasm_digest",
    "engine_fingerprint",
    "compiler_options_digest",
    "approval_id",
    "build_attestation_id",
    "abi_version",
]


class ComparatorError(ValueError):
    pass


def cell(state: str, expected: Any, observed: Any, reason: str, *, required: bool = True) -> dict[str, Any]:
    if state not in STATES:
        raise ComparatorError(f"invalid cell state {state!r}")
    return {
        "state": state,
        "required": required,
        "expected": expected,
        "observed": observed,
        "reason": reason,
    }


def passfail(value: bool | None, expected: Any, observed: Any, pass_reason: str, fail_reason: str, missing_reason: str) -> dict[str, Any]:
    if value is None:
        return cell("missing", expected, observed, missing_reason)
    if value:
        return cell("pass", expected, observed, pass_reason)
    return cell("fail", expected, observed, fail_reason)


def first_invocation(observation: dict[str, Any]) -> dict[str, Any] | None:
    invocations = observation.get("invocations")
    return invocations[0] if isinstance(invocations, list) and invocations else None


def result_of(invocation: dict[str, Any] | None) -> dict[str, Any]:
    if not invocation:
        return {}
    result = invocation.get("result")
    return result if isinstance(result, dict) else {}


def events_of(invocation: dict[str, Any] | None) -> list[dict[str, Any]]:
    events = result_of(invocation).get("events")
    return [event for event in events if isinstance(event, dict)] if isinstance(events, list) else []


def phase_list(events: Iterable[dict[str, Any]]) -> list[str]:
    return [str(event.get("phase")) for event in events if event.get("phase") is not None]


def chain_order_value(invocation: dict[str, Any] | None, *, positive: bool, expected_failure_stage: str | None = None) -> tuple[bool | None, dict[str, Any]]:
    """Compare Lane-B event shape with the plan order.

    Lane B reports trust-chain stages in `stage` (for example
    artifact_source_verify) and lifecycle subphases in `phase` (for example
    store_create_begin).  Both are part of the causal evidence; neither may be
    collapsed into the other.
    """
    result = result_of(invocation)
    events = events_of(invocation)
    event_names = [f"{event.get('stage')}/{event.get('phase')}" for event in events]
    stages = [str(event.get("stage")) for event in events if event.get("stage") is not None]
    phases = phase_list(events)
    observed = {
        "events": event_names,
        "status": result.get("status"),
        "failure_stage": result.get("failure_stage"),
        "deserialize_attempted": result.get("deserialize_attempted"),
        "guest_entered": result.get("guest_entered"),
    }
    if not invocation or not events:
        return None, observed

    positions: list[int] = []
    for event in events:
        stage = str(event.get("stage") or "")
        phase = str(event.get("phase") or "")
        if stage in {"artifact_source_verify", "approval_resolve", "build_coordinate_verify", "cwasm_bytes_verify", "attestation_verify", "cwasm_deserialize", "abi_validate"}:
            positions.append(LOADER_PHASE_ORDER[stage])
        elif stage in {"admission", "cache_validate", "store_create", "instance_create", "step_export_bind", "guest_call", "instance_drop", "store_drop", "receipt_write"}:
            # These are valid Lane B refinement stages.  Their detailed phases
            # are ordered separately by lifecycle_analysis/receipt checks.
            continue
        elif phase in {"cache_validate_hit", "cache_validate_miss", "trap_observed"}:
            continue
    if positions != sorted(positions):
        return False, {**observed, "problem": "event stage/lifecycle order is not nondecreasing in the §4.1 chain order"}

    if positive:
        required_stages = [
            "artifact_source_verify",
            "approval_resolve",
            "build_coordinate_verify",
            "cwasm_bytes_verify",
            "attestation_verify",
            "cwasm_deserialize",
            "abi_validate",
        ]
        missing_stages = [stage for stage in required_stages if stage not in stages and stage != "cwasm_deserialize"]
        deserialize_covered = "cwasm_deserialize" in stages or any(
            event.get("stage") == "cache_validate" and event.get("phase") in {"cache_validate_hit", "cache_validate_miss"}
            for event in events
        )
        if not deserialize_covered:
            missing_stages.append("cwasm_deserialize/cache_validate")
        if missing_stages:
            return None, {**observed, "missing_loader_stages": missing_stages}
        return result.get("guest_entered") is True, observed

    if expected_failure_stage is not None:
        if result.get("failure_stage") != expected_failure_stage:
            return False, {**observed, "problem": f"failure_stage is not {expected_failure_stage}"}
        failure_order = LOADER_PHASE_ORDER[expected_failure_stage]
        later = []
        for event in events:
            stage = str(event.get("stage") or "")
            phase = str(event.get("phase") or "")
            order = LOADER_PHASE_ORDER.get(stage, LOADER_PHASE_ORDER.get(phase, -1))
            if order > failure_order:
                later.append(f"{stage}/{phase}")
        if later:
            return False, {**observed, "events_after_failure": later}
    return True, observed

def chain_cell(invocation: dict[str, Any] | None, *, positive: bool, expected_failure_stage: str | None = None) -> dict[str, Any]:
    value, observed = chain_order_value(invocation, positive=positive, expected_failure_stage=expected_failure_stage)
    expected = "A→B→C→D→deserialize→ABI order" if positive else f"stop at {expected_failure_stage} without later phases"
    return passfail(
        value,
        expected,
        observed,
        "observed loader/lifecycle phases satisfy the required causal order",
        "observed phases violate the required order or terminal failure stage",
        "loader/lifecycle event evidence is absent or incomplete",
    )


def receipt_zero_delta_cell(invocation: dict[str, Any] | None) -> dict[str, Any]:
    observed = {
        "before": invocation.get("receipt_before_count") if invocation else None,
        "after": invocation.get("receipt_after_count") if invocation else None,
        "delta": invocation.get("receipt_delta") if invocation else None,
    }
    value = None if not invocation or observed["delta"] is None else observed["delta"] == 0
    return passfail(value, 0, observed, "step_receipt count delta is exactly zero", "step_receipt count changed despite pre-guest rejection", "receipt count delta was not observed")


def guest_entry_absent_cell(invocation: dict[str, Any] | None) -> dict[str, Any]:
    events = events_of(invocation)
    observed = {
        "guest_entered": result_of(invocation).get("guest_entered"),
        "guest_enter_events": sum(1 for event in events if event.get("phase") == "guest_enter"),
        "store_create_begin_events": sum(1 for event in events if event.get("phase") == "store_create_begin"),
    }
    if not invocation or result_of(invocation).get("guest_entered") is None:
        return cell("missing", False, observed, "guest_entered was not reported by the executor result")
    value = result_of(invocation).get("guest_entered") is False and observed["guest_enter_events"] == 0 and observed["store_create_begin_events"] == 0
    return passfail(value, "no Store creation or guest entry", observed, "no Store/Instance lifecycle or guest entry occurred", "Store creation or guest entry occurred after a pre-guest rejection", "guest entry evidence is incomplete")


def deserialize_not_attempted_cell(invocation: dict[str, Any] | None) -> dict[str, Any]:
    value = result_of(invocation).get("deserialize_attempted")
    observed = {"deserialize_attempted": value, "failure_stage": result_of(invocation).get("failure_stage")}
    if value is None:
        return cell("missing", False, observed, "deserialize_attempted was not reported")
    return passfail(value is False, False, observed, "deserialization was not attempted before the trust-chain rejection", "deserialization was attempted despite an earlier rejection", "deserialize_attempted was not reported")


def digest_mismatch_cell(invocation: dict[str, Any] | None, *, positive: bool) -> dict[str, Any]:
    validated = result_of(invocation).get("validated") if isinstance(result_of(invocation).get("validated"), dict) else {}
    comparisons = {}
    for key in ("source", "cwasm"):
        declared = validated.get(f"{key}_digest") or validated.get(f"{key}_digest_declared") or validated.get(f"declared_{key}_digest")
        actual = validated.get(f"{key}_digest_actual") or validated.get(f"actual_{key}_digest")
        if declared is not None or actual is not None:
            comparisons[key] = {"declared": declared, "actual": actual, "match": declared == actual if declared and actual else None}
    observed = {"validated_digest_comparisons": comparisons, "failure_stage": result_of(invocation).get("failure_stage")}
    relevant = [row for row in comparisons.values() if row["match"] is not None]
    if not relevant:
        return cell("missing", "positive match / negative mismatch", observed, "declared/actual digest comparison was not reported")
    if positive:
        value = all(row["match"] is True for row in relevant)
    else:
        value = any(row["match"] is False for row in relevant) and result_of(invocation).get("status") in {"load_rejected", "error", "rejected"}
    return passfail(value, "positive digests match; tamper negative mismatches and is rejected", observed, "digest comparison has the required positive/negative outcome", "actual bytes matched declared bytes in a tamper case or the case was not rejected", "digest comparison evidence is incomplete")


def zero_import_cell(invocation: dict[str, Any] | None, *, negative: bool) -> dict[str, Any]:
    result = result_of(invocation)
    validated = result.get("validated") if isinstance(result.get("validated"), dict) else {}
    abi_events = [event for event in events_of(invocation) if event.get("stage") == "abi_validate"]
    abi_end = next((event for event in reversed(abi_events) if event.get("phase") == "abi_validate_end"), {})
    import_count = validated.get("abi_import_count", abi_end.get("import_count"))
    export_count = validated.get("abi_export_count", abi_end.get("export_count"))
    observed = {
        "import_count": import_count,
        "export_count": export_count,
        "failure_stage": result.get("failure_stage"),
        "failure_class": result.get("failure_class"),
        "imports_digest_list": abi_end.get("imports_digest_list"),
        "exports_digest_list": abi_end.get("exports_digest_list"),
        "inventory_digest": validated.get("abi_inventory_digest"),
        "status": result.get("status"),
    }
    if import_count is None or export_count is None:
        return cell("missing", "closed-world import/export inventory", observed, "component import/export inventory was not reported")
    if negative:
        value = result.get("failure_stage") == "abi_validate" and (import_count != 0 or export_count != 1)
        expected = "an import or unknown export is rejected exactly at abi_validate"
    else:
        value = import_count == 0 and export_count == 1 and result.get("guest_entered") is True
        expected = "zero imports and exactly one step export; positive enters guest"
    return passfail(value, expected, observed, "zero-import closed-world observation matches the case", "closed-world inventory or rejection stage is wrong", "closed-world inventory evidence is missing")

def lifecycle_analysis(invocations: list[dict[str, Any]]) -> dict[str, Any]:
    per_invocation: list[dict[str, Any]] = []
    seen_pairs: set[tuple[Any, Any]] = set()
    duplicate_pairs: list[tuple[Any, Any]] = []
    complete = True
    ordering_ok = True
    for invocation in invocations:
        events = events_of(invocation)
        phases = phase_list(events)
        missing_phases = [phase for phase in CORE_LIFECYCLE_PHASES if phase not in phases]
        store_ids = {event.get("store_id") for event in events if event.get("store_id") is not None}
        instance_ids = {event.get("instance_id") for event in events if event.get("instance_id") is not None}
        pair = (next(iter(store_ids), None), next(iter(instance_ids), None))
        if len(store_ids) != 1 or len(instance_ids) != 1:
            complete = False
        elif pair in seen_pairs:
            duplicate_pairs.append(pair)
        else:
            seen_pairs.add(pair)
        positions = [phases.index(phase) for phase in CORE_LIFECYCLE_PHASES if phase in phases]
        first = {phase: phases.index(phase) for phase in CORE_LIFECYCLE_PHASES if phase in phases}
        required_pairs = [
            ("store_create_begin", "store_create_end"),
            ("store_create_end", "instance_create_begin"),
            ("instance_create_begin", "instance_create_end"),
            ("instance_create_end", "guest_enter"),
            ("guest_enter", "guest_exit"),
            ("guest_exit", "instance_drop_begin"),
            ("instance_drop_begin", "instance_drop_end"),
            ("instance_drop_end", "store_drop_end"),
            ("store_drop_begin", "store_drop_end"),
        ]
        # Lane B closes the instance while store-drop logging has already begun:
        # instance_drop_begin, store_drop_begin, instance_drop_end, store_drop_end.
        # That nesting is acceptable evidence as long as the causal pairs above hold.
        if any(a in first and b in first and not first[a] < first[b] for a, b in required_pairs):
            ordering_ok = False
        if missing_phases:
            complete = False
        per_invocation.append(
            {
                "label": invocation.get("label"),
                "execution_id": invocation.get("execution_id"),
                "attempt": invocation.get("attempt"),
                "store_ids": sorted(store_ids, key=str),
                "instance_ids": sorted(instance_ids, key=str),
                "missing_phases": missing_phases,
                "phase_positions": positions,
            }
        )
    return {
        "per_invocation": per_invocation,
        "duplicate_store_instance_pairs": [list(pair) for pair in duplicate_pairs],
        "complete": complete and bool(invocations),
        "ordering_ok": ordering_ok,
        "unique_pair_count": len(seen_pairs),
    }


def fresh_creation_cell(invocations: list[dict[str, Any]]) -> dict[str, Any]:
    analysis = lifecycle_analysis(invocations)
    if not invocations or not analysis["complete"]:
        return cell("missing", "one complete fresh Store/Instance lifecycle per invocation", analysis, "required lifecycle events or IDs are absent")
    value = analysis["ordering_ok"] and not analysis["duplicate_store_instance_pairs"] and analysis["unique_pair_count"] == len(invocations)
    return passfail(value, "new unique Store/Instance pair for every invocation", analysis, "each invocation has a complete unique Store/Instance lifecycle", "Store/Instance IDs were duplicated or lifecycle ordering is wrong", "lifecycle evidence is incomplete")


def parse_invocation_probe(invocation: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    cached = invocation.get("probe")
    if isinstance(cached, dict):
        return cached, None
    output_hex = result_of(invocation).get("output_hex")
    if not isinstance(output_hex, str) or not output_hex:
        return None, "output_hex absent"
    try:
        return parse_probe_output(bytes.fromhex(output_hex)), None
    except (ValueError, ProbeContractError) as exc:
        return None, f"probe output parse error: {exc}"


def all_probes(invocations: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    probes: list[dict[str, Any]] = []
    errors: list[str] = []
    for invocation in invocations:
        probe, error = parse_invocation_probe(invocation)
        if probe is None:
            errors.append(f"{invocation.get('label')}: {error}")
        else:
            probes.append(probe)
    return probes, errors


def guest_write_readback_cell(invocations: list[dict[str, Any]]) -> dict[str, Any]:
    probes, errors = all_probes(invocations)
    details = []
    complete = len(probes) == len(invocations) and bool(invocations)
    all_ok = True
    for invocation, probe in zip(invocations, probes):
        marker_hex = invocation.get("marker8_hex")
        if not isinstance(marker_hex, str):
            complete = False
            continue
        facts = write_readback_facts(probe, bytes.fromhex(marker_hex))
        details.append({"label": invocation.get("label"), **facts})
        all_ok = all_ok and all(value for key, value in facts.items() if key != "expected")
    observed = {"details": details, "parse_errors": errors}
    if not complete:
        return cell("missing", "exact per-invocation marker write/readback", observed, "probe output or marker input is absent/unparseable")
    return passfail(all_ok, "write/readback equals marker for memory/global/table/handle", observed, "all four categories write and read back the current marker/tag exactly", "at least one category did not write/read back the current marker/tag", "probe output evidence is missing")


def guest_initial_cell(invocations: list[dict[str, Any]], *, expect_inherited: bool = False, control_inherited: bool | None = True) -> dict[str, Any]:
    probes, errors = all_probes(invocations)
    if control_inherited is False and not expect_inherited:
        return cell(
            "missing",
            "fresh initial state",
            {"control_inherited": control_inherited, "parse_errors": errors},
            "known-reuse control did not prove probe sensitivity, so candidate fresh-state assertions are downgraded to missing",
        )
    details = []
    complete = len(probes) == len(invocations) and bool(invocations)
    ok = True
    for index, (invocation, probe) in enumerate(zip(invocations, probes)):
        if expect_inherited and index > 0:
            prior_probe = probes[index - 1]
            inherited = {
                "memory_initial_matches_prior_write": probe["memory_initial_hex"] == prior_probe["memory_written_hex"],
                "global_initial_matches_prior_write": probe["global_initial"] == prior_probe["global_written"],
                "table_initial_matches_prior_tag": probe["table_initial_tag"] == prior_probe["table_written_tag"],
                "handle_initial_matches_prior_tag": probe["handle_initial_tag"] == prior_probe["handle_written_tag"],
            }
            row_ok = all(inherited.values())
            details.append({"label": invocation.get("label"), **inherited})
        else:
            facts = fresh_initial_facts(probe)
            row_ok = all(facts.values())
            details.append({"label": invocation.get("label"), **facts})
        ok = ok and row_ok
    observed = {"details": details, "parse_errors": errors, "expect_inherited": expect_inherited}
    if not complete:
        return cell("missing", "fixed fresh initial values / control inherited values", observed, "probe output is absent or unparseable")
    return passfail(ok, "initial values match the fresh/reuse expectation", observed, "initial values match the case expectation", "initial values contradict the fresh/reuse expectation", "probe initial-state evidence is missing")


def guest_inherited_markers_cell(invocations: list[dict[str, Any]], *, control_inherited: bool | None = True) -> dict[str, Any]:
    if control_inherited is False:
        return cell("missing", "no inherited markers in candidate fresh path", {"control_inherited": False}, "known-reuse control did not prove probe sensitivity")
    probes, errors = all_probes(invocations)
    if len(probes) != len(invocations) or len(probes) < 2:
        return cell("missing", "at least two parseable probe outputs", {"parse_errors": errors}, "not enough probe outputs to compare inheritance")
    prior_memory: list[str] = [probes[0]["memory_written_hex"]]
    prior_global: list[int] = [probes[0]["global_written"]]
    rows = []
    ok = True
    for index, probe in enumerate(probes):
        if index == 0:
            continue
        row = {
            "index": index,
            "memory_initial_in_prior_markers": probe["memory_initial_hex"] in prior_memory,
            "global_initial_in_prior_markers": probe["global_initial"] in prior_global,
            "table_initial_nonzero": probe["table_initial_tag"] != 0,
            "handle_initial_nonzero": probe["handle_initial_tag"] != 0,
        }
        row_ok = not any(value for key, value in row.items() if key != "index")
        ok = ok and row_ok
        rows.append(row)
        prior_memory.append(probe["memory_written_hex"])
        prior_global.append(probe["global_written"])
    return passfail(ok, "no prior marker or nonzero table/handle initial tag in candidate fresh path", {"rows": rows, "parse_errors": errors}, "no inherited marker/state was observed", "a prior marker or nonzero instance-private initial tag was observed", "inheritance comparison evidence is incomplete")


def normalize_validated_coordinates(result: dict[str, Any]) -> dict[str, Any]:
    validated = result.get("validated") if isinstance(result.get("validated"), dict) else {}
    row = dict(validated)
    aliases = {
        "artifact_digest": ("artifact_digest_requested",),
        "source_digest": ("source_digest_actual", "source_digest_declared"),
        "cwasm_digest": ("cwasm_digest_actual", "cwasm_digest_declared"),
        "engine_fingerprint": ("catalog_engine_fingerprint", "runtime_engine_fingerprint"),
        "compiler_options_digest": ("catalog_compiler_options_digest", "runtime_compiler_options_digest"),
        "build_attestation_id": ("attestation_id",),
        "abi_version": ("abi_version_actual", "abi_version_expected"),
    }
    for canonical, candidates in aliases.items():
        if canonical not in row:
            for candidate in candidates:
                if candidate in row:
                    row[canonical] = row[candidate]
                    break
    return row


def receipt_coordinates_cell(invocations: list[dict[str, Any]]) -> dict[str, Any]:
    receipt_invocations = [invocation for invocation in invocations if invocation.get("expect_receipt", True)]
    rows = []
    complete = bool(receipt_invocations)
    ok = True
    for invocation in receipt_invocations:
        result = result_of(invocation)
        validated = normalize_validated_coordinates(result)
        receipt = invocation.get("receipt_projection")
        mismatches = []
        missing = []
        if not isinstance(receipt, dict):
            complete = False
            missing.append("receipt_projection")
        else:
            for key in RECEIPT_COORDINATE_KEYS:
                if key not in validated or key not in receipt:
                    missing.append(key)
                    continue
                if validated[key] != receipt[key]:
                    mismatches.append({"key": key, "validated": validated[key], "receipt": receipt[key]})
            if receipt.get("output_commitment_contract") != OUTPUT_COMMITMENT_CONTRACT:
                mismatches.append({"key": "output_commitment_contract", "expected": OUTPUT_COMMITMENT_CONTRACT, "receipt": receipt.get("output_commitment_contract")})
        rows.append({"label": invocation.get("label"), "mismatches": mismatches, "missing_keys": missing, "receipt_count": invocation.get("receipt_count_for_attempt")})
        ok = ok and not mismatches and not missing and invocation.get("receipt_count_for_attempt") == 1
        if missing:
            complete = False
    observed = {"rows": rows, "coordinate_keys": RECEIPT_COORDINATE_KEYS, "skipped_no_receipt_expected": [inv.get("label") for inv in invocations if not inv.get("expect_receipt", True)]}
    if not complete:
        return cell("missing", "one receipt whose coordinates equal the validated chain tuple", observed, "receipt projection or validated coordinates are incomplete")
    return passfail(ok, "receipt coordinates exactly match validated trust-chain tuple", observed, "all receipt coordinates match", "at least one receipt coordinate mismatches or receipt count is not one", "receipt coordinate evidence is incomplete")


def output_commitment_cell(invocations: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    complete = bool(invocations)
    ok = True
    for invocation in invocations:
        output_hex = result_of(invocation).get("output_hex")
        receipt = invocation.get("receipt_projection")
        if not output_hex or not isinstance(receipt, dict) or not receipt.get("output_hash"):
            complete = False
            rows.append({"label": invocation.get("label"), "problem": "output_hex or receipt output_hash absent"})
            continue
        check = spot_check_result_hash(bytes.fromhex(output_hex), str(receipt["output_hash"]))
        check["contract_matches_receipt"] = receipt.get("output_commitment_contract") == OUTPUT_COMMITMENT_CONTRACT
        rows.append({"label": invocation.get("label"), **check})
        ok = ok and check["match"] and check["contract_matches_receipt"] and check["not_raw_output_sha256"]
    if not complete:
        return cell("missing", "independent canonical-CBOR output_hash spot check", {"rows": rows}, "output bytes or receipt hash is absent")
    return passfail(ok, "SHA-256 over exact canonical CBOR §7.3 preimage equals receipt output_hash", {"rows": rows}, "independent Python canonical-CBOR recomputation matches receipt output_hash", "recomputed canonical-CBOR output_hash does not match receipt or contract enum", "output commitment spot-check evidence is incomplete")


def failure_stage_cell(assertion: str, invocation: dict[str, Any] | None, expected_stage: str, reason_name: str) -> dict[str, Any]:
    result = result_of(invocation)
    observed = {"status": result.get("status"), "failure_stage": result.get("failure_stage"), "failure_class": result.get("failure_class")}
    if not invocation or result.get("failure_stage") is None:
        return cell("missing", expected_stage, observed, f"{reason_name} failure stage was not reported")
    value = result.get("failure_stage") == expected_stage and result.get("guest_entered") is False
    return passfail(value, expected_stage, observed, f"rejection occurred exactly at {expected_stage}", f"rejection stage was not {expected_stage}", f"{reason_name} evidence is incomplete").copy() | {"assertion_hint": assertion}


def ddl_write_rejection_cell(observation: dict[str, Any], *, expected_constraint: str | None, expected_sqlstate: str | None = None) -> dict[str, Any]:
    rows = observation.get("ddl_results")
    observed = {"ddl_results": rows, "expected_constraint": expected_constraint, "expected_sqlstate": expected_sqlstate}
    if not isinstance(rows, list) or not rows:
        return cell("missing", "DDL rejection SQLSTATE/constraint", observed, "DDL fixture application result is absent")
    matched = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        error_text = str(row.get("error_message") or row.get("stderr") or "")
        constraint_ok = expected_constraint is None or expected_constraint in error_text or row.get("constraint_name") == expected_constraint
        sqlstate_ok = expected_sqlstate is None or row.get("sqlstate") == expected_sqlstate
        if constraint_ok and sqlstate_ok and not row.get("ok", False):
            matched.append(row)
    value = bool(matched)
    return passfail(value, {"constraint": expected_constraint, "sqlstate": expected_sqlstate}, observed, "DDL rejected the tamper at the expected write-time constraint", "no matching DDL rejection was observed", "DDL fixture evidence is missing")


def catalog_zero_delta_cell(observation: dict[str, Any]) -> dict[str, Any]:
    observed = observation.get("catalog_counts")
    if not isinstance(observed, dict) or "before" not in observed or "after" not in observed:
        return cell("missing", "catalog row-count zero delta", observed, "catalog before/after counts are absent")
    value = observed["before"] == observed["after"]
    return passfail(value, "catalog row counts unchanged by rejected DDL fixture", observed, "catalog row counts are unchanged", "catalog row counts changed despite rejection", "catalog count evidence is missing")


def rollback_zero_residual_cell(observation: dict[str, Any]) -> dict[str, Any]:
    observed = {
        "rollback_ok": observation.get("rollback_ok"),
        "attempt1_receipt_rows_after_rollback": observation.get("attempt1_receipt_rows_after_rollback"),
    }
    if observed["rollback_ok"] is None or observed["attempt1_receipt_rows_after_rollback"] is None:
        return cell("missing", "rollback ok and zero receipt rows remain for rolled-back attempt", observed, "rollback or post-rollback receipt count evidence is absent")
    value = observed["rollback_ok"] is True and observed["attempt1_receipt_rows_after_rollback"] == 0
    return passfail(value, "rollback ok and zero residual receipt rows", observed, "attempt1 rollback succeeded and left zero receipt rows", "rolled-back attempt left receipt residue or rollback failed", "rollback evidence is incomplete")


def control_boundary_cell(observation: dict[str, Any]) -> dict[str, Any]:
    control = observation.get("control") if isinstance(observation.get("control"), dict) else {}
    observed = {
        "reuse_flag": control.get("reuse_flag") or control.get("reuse"),
        "writes_receipt": control.get("writes_receipt"),
        "uses_candidate_execute_step": control.get("uses_candidate_execute_step"),
    }
    if observed["reuse_flag"] is None:
        return cell("missing", "explicit known-reuse control boundary", observed, "control reuse flag is absent")
    value = observed["reuse_flag"] is True and observed["writes_receipt"] is not True and observed["uses_candidate_execute_step"] is not True
    return passfail(value, "reuse=true, no receipt, not candidate execute_step", observed, "known-reuse control is explicitly outside the candidate fresh path and writes no receipt", "control boundary flags are wrong", "control boundary evidence is incomplete")


def sensitivity_control_cell(observation: dict[str, Any]) -> dict[str, Any]:
    control_invocations = observation.get("invocations")
    if not isinstance(control_invocations, list) or len(control_invocations) < 2:
        return cell("missing", "two outputs from the same reused Store/Instance", {"invocations": control_invocations}, "known-reuse control did not produce two probe outputs")
    first, second = control_invocations[0], control_invocations[1]
    p1, e1 = parse_invocation_probe(first)
    p2, e2 = parse_invocation_probe(second)
    if p1 is None or p2 is None:
        return cell("missing", "two parseable control probe outputs", {"errors": [e1, e2]}, "control probe output is absent or unparseable")
    comparisons = {
        "memory": p2["memory_initial_hex"] == p1["memory_written_hex"],
        "global": p2["global_initial"] == p1["global_written"],
        "table": p2["table_initial_tag"] == p1["table_written_tag"] and p2["table_initial_tag"] != 0,
        "handle": p2["handle_initial_tag"] == p1["handle_written_tag"] and p2["handle_initial_tag"] != 0,
    }
    inherited = all(comparisons.values())
    observed = {"comparisons": comparisons, "inherited": inherited, "reuse_flag": observation.get("control", {}).get("reuse_flag") or observation.get("control", {}).get("reuse")}
    return passfail(inherited, "inherited=true in the explicit known-reuse control", observed, "known-reuse control detected inherited state in all exposed categories", "known-reuse control failed to detect inherited state; probe sensitivity is not established", "control inheritance evidence is incomplete")


def positive_like_cells(observation: dict[str, Any], *, include_commitment: bool) -> dict[str, dict[str, Any]]:
    invocations = observation.get("invocations") if isinstance(observation.get("invocations"), list) else []
    first = first_invocation(observation)
    cells = {
        "chain_order_exact": chain_cell(first, positive=True),
        "zero_import_closed_world": zero_import_cell(first, negative=False),
        "digest_actual_matches_declared": digest_mismatch_cell(first, positive=True),
        "fresh_creation": fresh_creation_cell(invocations),
        "guest_write_readback": guest_write_readback_cell(invocations),
        "receipt_coordinates_exact": receipt_coordinates_cell(invocations),
    }
    if include_commitment:
        cells["output_commitment_spot_check"] = output_commitment_cell(invocations)
    return cells


def compare_case(case_id: str, observation: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if case_id not in CASE_SPECS:
        raise ComparatorError(f"unknown W2 case id {case_id!r}")
    invocations = observation.get("invocations") if isinstance(observation.get("invocations"), list) else []
    first = first_invocation(observation)
    control_inherited = observation.get("control_inherited")

    if case_id == "W2-POS-01":
        return positive_like_cells(observation, include_commitment=True)
    if case_id == "W2-ZI-01":
        return {
            "chain_order_exact": chain_cell(first, positive=False, expected_failure_stage="abi_validate"),
            "zero_import_closed_world": zero_import_cell(first, negative=True),
            "guest_entry_absent": guest_entry_absent_cell(first),
            "receipt_zero_delta": receipt_zero_delta_cell(first),
        }
    if case_id in {"W2-01A", "W2-02A"}:
        expected_constraint = "artifact_source_blob_digest_match" if case_id == "W2-01A" else "artifact_build_cwasm_blob_digest_match"
        return {
            "ddl_write_rejection": ddl_write_rejection_cell(observation, expected_constraint=expected_constraint, expected_sqlstate="23514"),
            "catalog_zero_delta": catalog_zero_delta_cell(observation),
        }
    if case_id in {"W2-01B", "W2-02B"}:
        expected_stage = "artifact_source_verify" if case_id == "W2-01B" else "cwasm_bytes_verify"
        return {
            "chain_order_exact": chain_cell(first, positive=False, expected_failure_stage=expected_stage),
            "digest_actual_matches_declared": digest_mismatch_cell(first, positive=False),
            "deserialize_not_attempted": deserialize_not_attempted_cell(first),
            "guest_entry_absent": guest_entry_absent_cell(first),
            "receipt_zero_delta": receipt_zero_delta_cell(first),
        }
    if case_id == "W2-02C":
        return {
            "chain_order_exact": chain_cell(first, positive=False, expected_failure_stage="attestation_verify"),
            "attestation_rejection": failure_stage_cell("attestation_rejection", first, "attestation_verify", "attestation"),
            "ddl_write_rejection": ddl_write_rejection_cell(observation, expected_constraint=None, expected_sqlstate="23503"),
            "guest_entry_absent": guest_entry_absent_cell(first),
            "receipt_zero_delta": receipt_zero_delta_cell(first),
        }
    if case_id in {"W2-03A", "W2-03B"}:
        return {
            "chain_order_exact": chain_cell(first, positive=False, expected_failure_stage="build_coordinate_verify"),
            "build_coordinate_rejection": failure_stage_cell("build_coordinate_rejection", first, "build_coordinate_verify", "build coordinate"),
            "deserialize_not_attempted": deserialize_not_attempted_cell(first),
            "guest_entry_absent": guest_entry_absent_cell(first),
            "receipt_zero_delta": receipt_zero_delta_cell(first),
        }
    if case_id == "W2-03C":
        return {
            "chain_order_exact": chain_cell(first, positive=False, expected_failure_stage="cwasm_deserialize"),
            "deserialize_fail_closed": failure_stage_cell("deserialize_fail_closed", first, "cwasm_deserialize", "deserialize"),
            "guest_entry_absent": guest_entry_absent_cell(first),
            "receipt_zero_delta": receipt_zero_delta_cell(first),
        }
    if case_id in {"W2-04A", "W2-04B", "W2-04C"}:
        cells = {
            "chain_order_exact": chain_cell(first, positive=True),
            "fresh_creation": fresh_creation_cell(invocations),
            "guest_initial": guest_initial_cell(invocations, expect_inherited=False, control_inherited=control_inherited),
            "guest_write_readback": guest_write_readback_cell(invocations),
            "guest_inherited_markers": guest_inherited_markers_cell(invocations, control_inherited=control_inherited),
        }
        if case_id in {"W2-04A", "W2-04B"}:
            cells["receipt_coordinates_exact"] = receipt_coordinates_cell(invocations)
        if case_id == "W2-04B":
            cells["rollback_zero_residual"] = rollback_zero_residual_cell(observation)
        return cells
    if case_id == "W2-04D":
        return {
            "sensitivity_control": sensitivity_control_cell(observation),
            "guest_initial": guest_initial_cell(invocations, expect_inherited=True),
            "guest_write_readback": guest_write_readback_cell(invocations),
            "control_boundary": control_boundary_cell(observation),
        }
    raise ComparatorError(f"comparator not implemented for {case_id}")


def apply_required_states(case_id: str, cells: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    required = CASE_SPECS[case_id]["required"]
    result = dict(cells)
    for assertion in required:
        if assertion not in result:
            result[assertion] = cell("missing", "required comparator cell", None, "comparator did not produce this required cell")
    for assertion, row in result.items():
        row["required"] = assertion in required
        if row.get("state") not in STATES:
            raise ComparatorError(f"invalid state in {case_id}/{assertion}: {row.get('state')!r}")
    return result


def case_red(case_id: str, cells: dict[str, dict[str, Any]]) -> bool:
    required = set(CASE_SPECS[case_id]["required"])
    return any(assertion in required and row.get("state") != "pass" for assertion, row in cells.items())


def make_case_document(run_id: str, case_id: str, observation: dict[str, Any], *, inputs: dict[str, Any] | None = None, artifacts: dict[str, Any] | None = None) -> dict[str, Any]:
    compared = compare_case(case_id, observation)
    cells = apply_required_states(case_id, compared)
    spec = CASE_SPECS[case_id]
    return {
        "schema": "v26-w2-case-evidence-v1",
        "run_id": run_id,
        "case_id": case_id,
        "kind": spec["kind"],
        "level": spec["level"],
        "created_at": utc_now(),
        "inputs": inputs or {},
        "observations": observation,
        "cells": cells,
        "cell_counts": {state: sum(1 for row in cells.values() if row["state"] == state) for state in sorted(STATES)},
        "case_red": case_red(case_id, cells),
        "boundary_text": BOUNDARY_TEXT,
        "artifacts": artifacts or {},
    }


def missing_observation(reason: str, **extra: Any) -> dict[str, Any]:
    return {"executed": False, "missing_reason": reason, "invocations": [], **extra}


def make_missing_case_document(run_id: str, case_id: str, reason: str, *, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    return make_case_document(run_id, case_id, missing_observation(reason), inputs=inputs)


def write_case_document(run_dir: Path, document: dict[str, Any]) -> Path:
    path = run_dir / f"{document['case_id']}.json"
    write_json(path, document)
    return path


def summarize_case_documents(run_id: str, documents: list[dict[str, Any]], *, environment: dict[str, Any] | None = None, fixture_integrity: dict[str, Any] | None = None) -> dict[str, Any]:
    rows = []
    red_cases = []
    counts = {state: 0 for state in sorted(STATES)}
    for doc in documents:
        cells = doc["cells"]
        row_counts = {state: sum(1 for row in cells.values() if row["state"] == state) for state in sorted(STATES)}
        for state, count in row_counts.items():
            counts[state] += count
        red = bool(doc.get("case_red"))
        rows.append({"case_id": doc["case_id"], "level": doc["level"], "kind": doc["kind"], "case_red": red, "cell_counts": row_counts, "path": f"{doc['case_id']}.json"})
        if red:
            red_cases.append(doc["case_id"])
    return {
        "schema": "v26-w2-summary-v1",
        "run_id": run_id,
        "created_at": utc_now(),
        "environment": environment or {},
        "fixture_integrity": fixture_integrity or {},
        "cases": rows,
        "cell_counts": counts,
        "red_cases": red_cases,
        "pass": not red_cases,
        "red_rule": "any required cell whose state is fail, missing, or not-applicable makes the case and gate red",
        "boundary_text": BOUNDARY_TEXT,
    }


def validate_case_document(document: dict[str, Any]) -> None:
    if document.get("schema") != "v26-w2-case-evidence-v1":
        raise ComparatorError(f"bad case schema {document.get('schema')!r}")
    if document.get("boundary_text") != BOUNDARY_TEXT:
        raise ComparatorError("boundary_text mismatch")
    for assertion, row in document.get("cells", {}).items():
        if row.get("state") not in STATES:
            raise ComparatorError(f"invalid four-state cell {assertion}: {row.get('state')!r}")
    encoded = json.dumps(document, ensure_ascii=False, sort_keys=True).encode("utf-8")
    if not encoded:
        raise ComparatorError("empty case document")
    document["document_sha256"] = sha256_bytes(encoded)
