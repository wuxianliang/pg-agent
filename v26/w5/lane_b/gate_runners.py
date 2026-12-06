"""Lane B W5 CompensationSpan gate runner integration.

This module is discovered by Lane C's gate skeleton as ``lane_b.gate_runners``.
It registers only inventory cells whose owning lane is ``B``.  Runners return
observations and machine evidence; they never return authoritative
``status``/``pass``/``fail`` fields or hard-assertion ``facts``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import traceback
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b import drivers  # noqa: E402
from v26.w5.lane_c.inventory import CELLS_BY_ID  # noqa: E402

LANE_B_ORIGIN = "lane_b:v26/w5/lane_b/gate_runners.py"
FIXTURE_CATALOG_REF = "v26/w5/fixtures/catalog.json"

Driver = Callable[[Any, Any, Any], dict[str, Any]]

DRIVERS: dict[str, Driver] = {
    "W5-CS-01-intent-seal-defer": drivers.drive_intent_seal_defer,
    "W5-CS-02-planned-duplicate-adopt-conflict": drivers.drive_duplicate_adopt_conflict,
    "W5-CS-03-control-fence-revalidation": drivers.drive_control_fence_revalidation,
    "W5-CS-04-success-settle-atomic": drivers.drive_success_settle_atomic,
    "W5-CS-05-conditional-rejected-no-consume": drivers.drive_conditional_rejected_no_consume,
    "W5-CS-06-explicit-failure-zero-new": drivers.drive_explicit_failure_zero_new,
    "W5-CS-07-unknown-reconcile-original": drivers.drive_unknown_reconcile_original,
    "W5-CS-08-settle-response-lost-adopt": drivers.drive_settle_response_lost_adopt,
    "W5-CS-09-degraded-audit-separated": drivers.drive_degraded_audit_separated,
    "W5-CS-10-pre-dispatch-crash-same-attempt": drivers.drive_pre_dispatch_crash_same_attempt,
}

VARIANTS: dict[str, tuple[str, ...]] = {
    "W5-CS-01-intent-seal-defer": ("active_intent", "clean", "non_unloading_guard"),
    "W5-CS-02-planned-duplicate-adopt-conflict": ("same_full_identity", "mismatched_input_hash_or_stale_fence"),
    "W5-CS-03-control-fence-revalidation": ("valid_current_fence", "invalid_stale_fence_or_input_hash"),
    "W5-CS-05-conditional-rejected-no-consume": ("conditional_rejected", "stale_fence_rejected"),
}

LANE_B_CELL_IDS = tuple(DRIVERS)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def evidence_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _register_scratch_connections(context: Mapping[str, Any], scratch: W5Scratch) -> None:
    register = context.get("register_connection") if isinstance(context, Mapping) else None
    if callable(register):
        for conn in scratch.connections:
            register(conn)


def _connect(scratch: W5Scratch, context: Mapping[str, Any], role: str, appname: str) -> Any:
    conn = scratch.connect(role, appname)
    register = context.get("register_connection") if isinstance(context, Mapping) else None
    if callable(register):
        register(conn)
    return conn


def _infrastructure_observation(cell_id: str, exc: BaseException) -> dict[str, Any]:
    return {
        "observation_kind": "probe_unbuildable",
        "reason": "Lane B runner infrastructure error before a complete measurement",
        "infrastructure_error": f"{type(exc).__name__}: {exc}",
        "evidence": {
            "cell_id": cell_id,
            "exception_type": type(exc).__name__,
            "exception": str(exc),
            "traceback_tail": traceback.format_exc(limit=8),
        },
        "evidence_ref": {
            "runner": LANE_B_ORIGIN,
            "cell_id": cell_id,
            "infrastructure_error": True,
        },
        "iterations": 0,
        "variants": [],
    }


def _run_driver_in_scratch(context: Mapping[str, Any], cell_id: str) -> dict[str, Any]:
    driver = DRIVERS[cell_id]
    short = cell_id.split("-")[1].lower().replace("cs", "cs")
    with W5Scratch(prefix=f"v26-w5b-gate-{short}-") as scratch:
        fixture = _connect(scratch, context, "w5_fixture", f"w5b_{short}_fixture")
        owner = _connect(scratch, context, "w5_owner", f"w5b_{short}_owner")
        auditor = _connect(scratch, context, "w5_auditor", f"w5b_{short}_auditor")
        evidence = driver(fixture, owner, auditor)
        _register_scratch_connections(context, scratch)
    return evidence


def make_runner(cell_id: str) -> Callable[[Mapping[str, Any]], Mapping[str, Any]]:
    if cell_id not in DRIVERS:
        raise ValueError(f"no Lane B driver for {cell_id!r}")
    if CELLS_BY_ID[cell_id].lane != "B":
        raise ValueError(f"refusing cross-lane runner construction for {cell_id}")

    def runner(context: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            evidence = _run_driver_in_scratch(context, cell_id)
        except Exception as exc:  # noqa: BLE001 - must remain infrastructure, never pass/fail evidence
            return _infrastructure_observation(cell_id, exc)

        failures = drivers.failed_checks(evidence)
        compensation_checks = evidence.pop("compensation_checks", [])
        expected_variants = list(VARIANTS.get(cell_id, ()))
        executed_variants = list(evidence.get("executed_variants") or [])
        if expected_variants:
            variants = executed_variants
            evidence["variant_reporting"] = {
                "expected_inventory_variants": expected_variants,
                "reported_from_executed_driver_evidence": True,
                "static_labels_used": False,
                "measurement_status": "complete" if executed_variants == expected_variants else "missing_or_reordered_executed_variant_evidence",
                "missing_executed_variants": [label for label in expected_variants if label not in executed_variants],
                "unexpected_executed_variants": [label for label in executed_variants if label not in expected_variants],
            }
        else:
            variants = []
            evidence["variant_reporting"] = {
                "expected_inventory_variants": [],
                "reported_from_executed_driver_evidence": True,
                "static_labels_used": False,
                "measurement_status": "not_applicable_no_inventory_variants",
                "missing_executed_variants": [],
                "unexpected_executed_variants": [],
            }
        if failures:
            evidence["failed_contract_checks"] = failures
        digest = evidence_sha256(evidence)
        observation_kind = "observed_pass" if not failures else "observed_violation"
        result: dict[str, Any] = {
            "observation_kind": observation_kind,
            "reason": (
                "Lane B deterministic CompensationSpan probe completed with all local contract checks satisfied"
                if not failures
                else "Lane B deterministic CompensationSpan probe observed a contract violation"
            ),
            "evidence": evidence,
            "evidence_ref": {
                "runner": LANE_B_ORIGIN,
                "cell_id": cell_id,
                "fixture_catalog": FIXTURE_CATALOG_REF,
                "evidence_sha256": digest,
                "scratch_boundary": "fresh copied PostgreSQL 18.4 scratch cluster over private Unix socket; no network or real provider",
                "evidence_origin_boundary": "fixture_injected inputs, committed w5cs/w5ep control facts, and fake_executor_spike receipts are separately labelled",
                "run_id": str(context.get("run_id", "")) if isinstance(context, Mapping) else "",
            },
            "iterations": 1,
            "variants": variants,
            "uncovered_items": [
                "不覆盖真实外部 executor/peer conditional execution、网络 provider、真实 crash/kill 或 production lifecycle；fake executor 是 deterministic in-process spike evidence"
            ],
        }
        if failures:
            result["violation"] = "contract checks failed: " + ",".join(str(row.get("id")) for row in failures)
        if compensation_checks:
            result["compensation_checks"] = compensation_checks
        return result

    return runner


def register_w5_runners(registry: Any, context: Mapping[str, Any]) -> None:
    """Register exactly the authoritative inventory cells owned by Lane B."""
    del context  # registration is static; execution receives the gate context later
    for cell_id in LANE_B_CELL_IDS:
        spec = CELLS_BY_ID[cell_id]
        if spec.lane != "B":
            raise ValueError(f"internal Lane B registration table includes non-B cell {cell_id}")
        registry.register(cell_id, make_runner(cell_id), origin=LANE_B_ORIGIN)


def registered_lane_b_cell_ids() -> tuple[str, ...]:
    return LANE_B_CELL_IDS
