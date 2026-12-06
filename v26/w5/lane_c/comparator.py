"""Independent four-state comparator for W5 authoritative cells.

Runners never return authoritative ``pass``/``fail`` status.  They return an
``observation_kind`` plus machine evidence; this comparator owns the only
mapping into the four authoritative states:

* observed violation -> ``fail``
* physically unbuildable probe -> ``missing``
* infrastructure error -> recorded in ``errors.infrastructure`` and never pass
* reference-only explicit boundary -> ``not_applicable``

The comparator also refuses to pass incomplete evidence, insufficient
iterations, or omitted paired variants.  It does not lower iteration counts.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from dataclasses import dataclass, field
from typing import Any, Mapping

from .inventory import CELL_STATUSES, GateCellSpec

OBSERVATION_KINDS = frozenset({"observed_pass", "observed_violation", "probe_unbuildable", "not_applicable"})


@dataclass(frozen=True)
class CellComparison:
    cell_id: str
    status: str
    reason: str
    evidence_ref: dict[str, Any] = field(default_factory=dict)
    missing_evidence_keys: tuple[str, ...] = ()
    missing_variants: tuple[str, ...] = ()
    iterations_observed: int = 0
    schema_errors: tuple[str, ...] = ()
    infrastructure_errors: tuple[str, ...] = ()
    runner_origin: str | None = None
    execution_state: str = "待实测"
    observation_kind: str = "no_runner"
    evidence: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in CELL_STATUSES:
            raise ValueError(f"invalid comparison status {self.status!r}")


def _iteration_count(value: Any) -> tuple[int, str | None]:
    if value is None:
        return 0, None
    if isinstance(value, bool):
        return 0, "iterations must not be boolean"
    if isinstance(value, int):
        if value < 0:
            return value, "iterations must not be negative"
        return value, None
    if isinstance(value, (list, tuple)):
        if any(item is None for item in value):
            return len(value), "iterations list contains null placeholder entries"
        return len(value), None
    return 0, f"iterations has unsupported type {type(value).__name__}"


def _normalise_error(value: Any) -> str:
    if isinstance(value, str):
        return value
    return repr(value)


def _evidence_value_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, bytes)):
        return bool(value.strip() if isinstance(value, str) else value)
    if isinstance(value, (Mapping, list, tuple, set, frozenset)):
        return bool(value)
    return True


def _missing_required_keys(spec: GateCellSpec, evidence: Mapping[str, Any]) -> tuple[str, ...]:
    missing: list[str] = []
    for key in spec.required_evidence_keys:
        if key not in evidence or not _evidence_value_present(evidence[key]):
            missing.append(key)
    return tuple(missing)


def _missing_required_variants(spec: GateCellSpec, variants: Any) -> tuple[str, ...]:
    if not spec.required_variants:
        return ()
    if not isinstance(variants, (list, tuple, set, frozenset)):
        return tuple(spec.required_variants)
    present = {str(item) for item in variants}
    return tuple(variant for variant in spec.required_variants if variant not in present)


def no_runner_comparison(spec: GateCellSpec, reason: str) -> CellComparison:
    return CellComparison(
        cell_id=spec.cell_id,
        status="missing",
        reason=reason,
        execution_state="待实测",
        observation_kind="no_runner",
    )


def compare_cell(spec: GateCellSpec, raw_observation: Mapping[str, Any] | None, *, runner_origin: str | None = None) -> CellComparison:
    """Independently assign one authoritative four-state result for ``spec``."""
    if raw_observation is None:
        return no_runner_comparison(spec, "no runner is registered for this authoritative cell")

    prefix = f"{spec.cell_id}: "
    schema_errors: list[str] = []
    infrastructure_errors: list[str] = []
    if not isinstance(raw_observation, Mapping):
        return CellComparison(
            cell_id=spec.cell_id,
            status="missing",
            reason="runner returned a non-object observation",
            schema_errors=(prefix + "runner observation is not a JSON object",),
            runner_origin=runner_origin,
            execution_state="待实测",
            observation_kind="invalid_observation",
        )

    for forbidden_field in ("status", "pass", "fail"):
        if forbidden_field in raw_observation:
            schema_errors.append(prefix + f"runner supplied forbidden authoritative field {forbidden_field!r}; use observation_kind")

    evidence_value = raw_observation.get("evidence", {})
    if isinstance(evidence_value, Mapping):
        evidence = evidence_value
    else:
        evidence = {}
        schema_errors.append(prefix + "evidence must be an object")

    evidence_ref_value = raw_observation.get("evidence_ref", {})
    if isinstance(evidence_ref_value, Mapping):
        evidence_ref = dict(evidence_ref_value)
    else:
        evidence_ref = {}
        schema_errors.append(prefix + "evidence_ref must be an object")

    iterations, iteration_error = _iteration_count(raw_observation.get("iterations", 0))
    if iteration_error:
        schema_errors.append(prefix + iteration_error)

    missing_keys = _missing_required_keys(spec, evidence)
    missing_variants = _missing_required_variants(spec, raw_observation.get("variants", ()))
    insufficient_iterations = iterations < spec.minimum_iterations

    infrastructure_value = raw_observation.get("infrastructure_error")
    infrastructure_error = _normalise_error(infrastructure_value) if infrastructure_value else None
    if infrastructure_error:
        infrastructure_errors.append(prefix + infrastructure_error)

    outcome = raw_observation.get("observation_kind")
    runner_reason = str(raw_observation.get("reason") or "").strip()
    violation = str(raw_observation.get("violation") or runner_reason or "observed violation").strip()

    if outcome not in OBSERVATION_KINDS:
        schema_errors.append(prefix + f"observation_kind must be one of {sorted(OBSERVATION_KINDS)}, got {outcome!r}")
        outcome = "invalid_observation"

    common = {
        "cell_id": spec.cell_id,
        "evidence_ref": evidence_ref,
        "missing_evidence_keys": missing_keys,
        "missing_variants": missing_variants,
        "iterations_observed": iterations,
        "schema_errors": tuple(schema_errors),
        "infrastructure_errors": tuple(infrastructure_errors),
        "runner_origin": runner_origin,
        "observation_kind": str(outcome),
        "evidence": dict(evidence),
    }

    if outcome == "observed_violation":
        # A real observed violation is fail even if supporting evidence is still
        # malformed; the schema/infra diagnostics remain separately visible and
        # can never be laundered into pass.
        return CellComparison(
            status="fail",
            reason=violation or "observed violation",
            execution_state="实际状态",
            **common,
        )

    if infrastructure_error:
        return CellComparison(
            status="missing",
            reason="infrastructure error prevented an authoritative measurement: " + infrastructure_error,
            execution_state="待实测",
            **common,
        )

    if outcome == "probe_unbuildable":
        return CellComparison(
            status="missing",
            reason=runner_reason or "probe is physically unbuildable under the available binding",
            execution_state="实际状态",
            **common,
        )

    if outcome == "not_applicable":
        not_applicable_reason = str(raw_observation.get("not_applicable_reason") or runner_reason).strip()
        if spec.obligation_class != "reference":
            schema_errors2 = tuple(schema_errors + [prefix + "required cell cannot be not_applicable"])
            return CellComparison(
                status="missing",
                reason="required authoritative cell cannot be marked not_applicable",
                execution_state="待实测",
                **{**common, "schema_errors": schema_errors2},
            )
        if not not_applicable_reason:
            schema_errors2 = tuple(schema_errors + [prefix + "reference not_applicable requires an explicit reason"])
            return CellComparison(
                status="missing",
                reason="reference cell lacks explicit not_applicable reason",
                execution_state="待实测",
                **{**common, "schema_errors": schema_errors2},
            )
        return CellComparison(
            status="not_applicable",
            reason=not_applicable_reason,
            execution_state="实际状态",
            **common,
        )

    if outcome != "observed_pass":
        return CellComparison(
            status="missing",
            reason="runner did not produce a valid observation_kind",
            execution_state="待实测",
            **common,
        )

    blockers: list[str] = []
    if not evidence_ref:
        blockers.append("empty runner evidence_ref")
    if missing_keys:
        blockers.append("missing required evidence keys: " + ",".join(missing_keys))
    if missing_variants:
        blockers.append("missing required variants: " + ",".join(missing_variants))
    if insufficient_iterations:
        blockers.append(f"insufficient iterations: observed {iterations}, required {spec.minimum_iterations}")
    if schema_errors:
        blockers.append("runner observation schema errors present")
    if blockers:
        return CellComparison(
            status="missing",
            reason="observed-pass claim is not independently acceptable: " + "; ".join(blockers),
            execution_state="实际状态",
            **common,
        )

    return CellComparison(
        status="pass",
        reason=runner_reason or "complete machine evidence observed with no violation",
        execution_state="实际状态",
        **common,
    )


def compare_many(raw_by_cell: Mapping[str, Mapping[str, Any] | None], specs: tuple[GateCellSpec, ...], *, origins: Mapping[str, str] | None = None) -> dict[str, CellComparison]:
    """Compare all inventory cells in authoritative order, preserving silence as missing."""
    comparisons: dict[str, CellComparison] = {}
    for spec in specs:
        comparisons[spec.cell_id] = compare_cell(spec, raw_by_cell.get(spec.cell_id), runner_origin=(origins or {}).get(spec.cell_id))
    return comparisons
