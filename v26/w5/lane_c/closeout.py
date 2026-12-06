"""Green-closeout handoff construction for the authoritative W5 gate."""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from typing import Any, Mapping

from .inventory import AUTHORIZATION_BOUNDARY
from .miss import miss_rows_as_dicts
from .pins import EXPECTED_FORBIDDEN_DEPENDENCIES, PINNED_W4_HANDOFF_SHA256, PINNED_W4_RUN_ID, PINNED_W4_SUMMARY_SHA256
from .schema import HANDOFF_SCHEMA

_ASSERTION_GROUPS = {
    "retirement": {
        "inverse_intake_seal_exact", "retirement_lock_order_exact", "abc_stale_inverse_all_blocked", "new_version_effect_preserved",
        "positive_inverse_reclaims_only_own_contribution", "inverse_success_atomic", "ownership_failure_rows_exact",
        "ordinary_inverse_error_boundary_exact", "outer_abort_zero_residue", "retirement_retry_identity_exact",
        "inverse_failed_not_auto_retried_or_skipped", "corrupt_stop_regression_exact", "close_guard_relied_exact", "final_close_independent_tx_exact",
    },
    "inverse": {
        "positive_inverse_reclaims_only_own_contribution", "inverse_success_atomic", "ownership_failure_rows_exact",
        "ordinary_inverse_error_boundary_exact", "outer_abort_zero_residue", "retirement_retry_identity_exact",
        "inverse_failed_not_auto_retried_or_skipped", "corrupt_stop_regression_exact",
    },
    "compensation": {
        "compensation_control_tx_boundaries_exact", "compensation_identity_fence_revalidation_exact", "external_settle_revalidation_exact",
        "degraded_evidence_separate_and_not_exact_prefix", "zero_new_dispatch_after_failure_or_unknown",
        "zero_new_effect_after_failure_or_unknown", "compensation_debt_blocks_suffix_and_close",
    },
    "observation": {
        "inflight_landed_before_seal_exact", "teardown_safe_along_pin_exact", "post_seal_no_forward_inverse_append_empty",
        "ordinary_readers_cannot_rely_on_partial_prefix", "authority_auditor_projection_exact", "post_commit_observer_exact",
    },
    "admission": {"ordinary_admission_fail_closed_exact"},
}


def _group_state(name: str, assertions: Mapping[str, Any]) -> str:
    names = _ASSERTION_GROUPS[name]
    rows = [assertions.get(row) for row in names]
    if rows and all(isinstance(row, Mapping) and row.get("state") == "pass" for row in rows):
        return "pass"
    if any(isinstance(row, Mapping) and row.get("state") == "fail" for row in rows):
        return "fail"
    return "missing"


def build_w5_handoff_document(
    *,
    run_id: str,
    summary: Mapping[str, Any],
    write_surface_audit: Mapping[str, Any],
    evidence_hashes: Mapping[str, str],
) -> dict[str, Any]:
    """Build the green-only handoff document; caller validates before writing.

    ``evidence_hashes`` must already be restricted to summary and per-cell
    artifacts.  Index and handoff hashes are deliberately impossible here.
    """
    assertions = summary.get("hard_assertions") if isinstance(summary.get("hard_assertions"), Mapping) else {}
    groups = {}
    for group, names in _ASSERTION_GROUPS.items():
        state = _group_state(group, assertions)
        rows = [assertions.get(name) for name in sorted(names) if isinstance(assertions.get(name), Mapping)]
        groups[group] = {
            "state": state,
            "assertion_count": len(rows),
            "pass_count": sum(1 for row in rows if row.get("state") == "pass"),
            "fail_count": sum(1 for row in rows if row.get("state") == "fail"),
            "missing_count": sum(1 for row in rows if row.get("state") == "missing"),
        }
    return {
        "schema_version": HANDOFF_SCHEMA,
        "run_id": run_id,
        "result": "pass_green_spike_only",
        "boundary": AUTHORIZATION_BOUNDARY,
        "w4_pins": {
            "run_id": PINNED_W4_RUN_ID,
            "summary_sha256": PINNED_W4_SUMMARY_SHA256,
            "handoff_sha256": PINNED_W4_HANDOFF_SHA256,
        },
        "write_surface_closure": {
            "unauthorized_committed_rows": list(write_surface_audit.get("unauthorized_committed_rows", [])),
            "unapproved_write_surfaces": list(write_surface_audit.get("unapproved_write_surfaces", [])),
            "unexplained_committed_rows": list(write_surface_audit.get("unexplained_committed_rows", [])),
            "audit_complete": write_surface_audit.get("audit_complete") is True,
            "audit_version": write_surface_audit.get("audit_version"),
        },
        "hard_assertion_summaries": groups,
        "missing_dispositions": miss_rows_as_dicts(),
        "forbidden_dependencies": list(EXPECTED_FORBIDDEN_DEPENDENCIES),
        "direct_overlap_labels": {
            "W4-MISS-17": "drain_chain_only",
            "W4-MISS-18": "missing/unadjudicated",
        },
        "evidence_hashes": dict(evidence_hashes),
    }


def handoff_evidence_hashes(files: Mapping[str, str]) -> dict[str, str]:
    """Restrict hashes to summary.json and per-cell artifacts, as required."""
    return {path: digest for path, digest in files.items() if path == "summary.json" or path.startswith("cells/")}
