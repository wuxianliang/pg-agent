"""Hard assertion registry for the v26 W5 gate.

The registry covers every assertion named in plan §9.  Assertions are evaluated
only from explicit machine facts and source-cell states; absence of facts is
``missing``, never pass.  Facts use stable dotted paths so Lane A/B/C probes can
supply independent measurements without inventing terminal cell states.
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

ASSERTION_STATES = frozenset({"pass", "fail", "missing"})


@dataclass(frozen=True)
class FactExpectation:
    key: str
    operator: str
    expected: Any = None
    description: str = ""

    def __post_init__(self) -> None:
        if self.operator not in {"true", "false", "empty", "nonempty", "zero", "equals"}:
            raise ValueError(f"unsupported fact expectation operator {self.operator!r}")


@dataclass(frozen=True)
class HardAssertionSpec:
    name: str
    description: str
    source_cells: tuple[str, ...] = ()
    fact_expectations: tuple[FactExpectation, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class HardAssertionResult:
    name: str
    state: str
    reason: str
    source_cells: tuple[str, ...]
    missing_facts: tuple[str, ...] = ()
    failed_expectations: tuple[str, ...] = ()
    missing_cells: tuple[str, ...] = ()
    failed_cells: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "reason": self.reason,
            "source_cells": list(self.source_cells),
            "missing_facts": list(self.missing_facts),
            "failed_expectations": list(self.failed_expectations),
            "missing_cells": list(self.missing_cells),
            "failed_cells": list(self.failed_cells),
        }


def T(key: str, description: str = "") -> FactExpectation:
    return FactExpectation(key, "true", True, description)


def F(key: str, description: str = "") -> FactExpectation:
    return FactExpectation(key, "false", False, description)


def E(key: str, description: str = "") -> FactExpectation:
    return FactExpectation(key, "empty", None, description)


def Z(key: str, description: str = "") -> FactExpectation:
    return FactExpectation(key, "zero", 0, description)


HARD_ASSERTIONS: tuple[HardAssertionSpec, ...] = (
    HardAssertionSpec(
        "w4_input_provenance_pin_exact",
        "W4 run id, summary hash, handoff hash, input manifest, deep-plan and authorization reading-set pins match exactly.",
        fact_expectations=(T("input_provenance.all_pins_exact"),),
    ),
    HardAssertionSpec(
        "authorized_write_surfaces_closed_in_spike",
        "Every committed write in the scratch spike is attributable to an authorized spike write surface.",
        fact_expectations=(E("write_surfaces.unauthorized_committed_rows"), E("write_surfaces.unapproved_write_surfaces")),
    ),
    HardAssertionSpec(
        "unexplained_committed_rows_empty",
        "No committed row remains unexplained by the expected write-set/provenance accounting.",
        fact_expectations=(E("write_surfaces.unexplained_committed_rows"),),
    ),
    HardAssertionSpec(
        "inverse_intake_seal_exact",
        "First retirement/compensation intake performs the locked seal-or-defer scan exactly once and never assumes a prior seal.",
        source_cells=("W5-02k-first-seal-scan-defer-and-seal", "W5-CS-01-intent-seal-defer"),
        fact_expectations=(T("retirement.seal_scan_exact"),),
    ),
    HardAssertionSpec(
        "retirement_lock_order_exact",
        "Retirement observes authority → episode → inverse ledger → ascending target-key lock order after locks, with no pre-lock snapshot reuse.",
        source_cells=("W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-02c-partial-domain-mismatch"),
        fact_expectations=(T("retirement.lock_order_exact"),),
    ),
    HardAssertionSpec(
        "abc_stale_inverse_all_blocked",
        "Both two-generation and one-generation stale A→B→C inverse attempts are blocked as ownership failures and cannot alter C.",
        source_cells=("W5-01a-two-generation-stale", "W5-01b-one-generation-stale"),
        fact_expectations=(T("retirement.stale_inverse_all_blocked"),),
    ),
    HardAssertionSpec(
        "new_version_effect_preserved",
        "The newer/current generation effect remains intact whenever a stale inverse is rejected.",
        source_cells=("W5-01a-two-generation-stale", "W5-01b-one-generation-stale"),
        fact_expectations=(T("retirement.new_version_effect_preserved"),),
    ),
    HardAssertionSpec(
        "positive_inverse_reclaims_only_own_contribution",
        "Positive current-owner inverse recovery reverts only its own contribution and no unrelated/newer row.",
        source_cells=("W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim"),
        fact_expectations=(T("retirement.positive_write_set_exact"),),
    ),
    HardAssertionSpec(
        "inverse_success_atomic",
        "Successful inverse compensation, consumed marker, and lifecycle progress commit atomically in the same transaction.",
        source_cells=("W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim", "W5-CS-04-success-settle-atomic"),
        fact_expectations=(T("retirement.atomic_triple_exact"),),
    ),
    HardAssertionSpec(
        "ownership_failure_rows_exact",
        "Owner/version/observed-domain/missing-target failures produce exactly inverse_failed diagnostic rows without opening compensation or inventing absent_ok.",
        source_cells=("W5-01a-two-generation-stale", "W5-01b-one-generation-stale", "W5-02a-missing-target", "W5-02b-same-id-different-version", "W5-02c-partial-domain-mismatch"),
        fact_expectations=(T("retirement.ownership_failure_rows_exact"),),
    ),
    HardAssertionSpec(
        "ordinary_inverse_error_boundary_exact",
        "Ordinary inverse interpreter errors roll back the opened compensation boundary while the outer failure diagnostic commits without partial compensation.",
        source_cells=("W5-02e-ordinary-inverse-error",),
        fact_expectations=(T("retirement.inverse_error_boundary_exact"),),
    ),
    HardAssertionSpec(
        "outer_abort_zero_residue",
        "Cancel/FATAL/backend/outer abort leaves zero authoritative residue and no invented failure/progress/compensation row.",
        source_cells=("W5-02f-outer-abort-control",),
        fact_expectations=(T("retirement.outer_abort_zero_residue"),),
    ),
    HardAssertionSpec(
        "retirement_retry_identity_exact",
        "Retries are scoped to exact inverse identity plus input hash/descriptor digest; exact retry adopts and mismatched identity rejects.",
        source_cells=("W5-02g-consumed-retry-adopt", "W5-02h-identity-mismatch-rejected"),
        fact_expectations=(T("retirement.retry_identity_exact"),),
    ),
    HardAssertionSpec(
        "inverse_failed_not_auto_retried_or_skipped",
        "inverse_failed is adopted/blocked on resume and is never automatically retried, skipped, or rewritten as consumed.",
        source_cells=("W5-02i-failed-resume-no-auto-retry",),
        fact_expectations=(T("retirement.failed_resume_zero_retry"),),
    ),
    HardAssertionSpec(
        "corrupt_stop_regression_exact",
        "Positional gaps, out-of-order rows, duplicates, and corruption selectors stop as CORRUPT_STOP without fill/skip/reorder.",
        source_cells=("W5-02j-corrupt-stop-regression",),
        fact_expectations=(T("retirement.corrupt_stop_exact"),),
    ),
    HardAssertionSpec(
        "inflight_landed_before_seal_exact",
        "COMMIT-holder inverse/effect rows land before the post-drain seal scan and ROLLBACK-holder rows leave none; wait edges are exact drain-chain evidence.",
        source_cells=("W5-03a-inflight-share-drain",),
        fact_expectations=(T("observation.inflight_landed_before_seal_exact"),),
    ),
    HardAssertionSpec(
        "ordinary_admission_fail_closed_exact",
        "Ordinary root/new-step admission fails closed in retire-requested gap, Unloading, closed, and absent variants.",
        source_cells=("W5-03b1-retire-requested-root-gap-rejected", "W5-03b2-unloading-closed-absent-rejected"),
        fact_expectations=(T("observation.admission_fail_closed_exact"),),
    ),
    HardAssertionSpec(
        "teardown_safe_along_pin_exact",
        "Valid teardown_safe reads follow captured pin/committed-view scope, ignore target equality, and do not append post-seal forward inverse.",
        source_cells=("W5-03c-teardown-safe-along-pin",),
        fact_expectations=(T("observation.teardown_safe_along_pin_exact"),),
    ),
    HardAssertionSpec(
        "post_seal_no_forward_inverse_append_empty",
        "No ordinary, teardown_safe, or read-side operation appends a forward inverse/effect after seal.",
        source_cells=("W5-03b1-retire-requested-root-gap-rejected", "W5-03b2-unloading-closed-absent-rejected", "W5-03c-teardown-safe-along-pin"),
        fact_expectations=(E("observation.post_seal_forward_inverse_appends"),),
    ),
    HardAssertionSpec(
        "compensation_control_tx_boundaries_exact",
        "Compensation intent and PLANNED→CLAIMED→DISPATCHED control transitions occur in independent short transactions with DISPATCHED committed before any fake invocation.",
        source_cells=("W5-CS-01-intent-seal-defer", "W5-CS-03-control-fence-revalidation", "W5-CS-10-pre-dispatch-crash-same-attempt"),
        fact_expectations=(T("compensation.control_tx_boundaries_exact"),),
    ),
    HardAssertionSpec(
        "compensation_identity_fence_revalidation_exact",
        "Every compensation control/settle/reconcile transaction revalidates inverse pending state, execution identity, input hash, and current fence.",
        source_cells=("W5-CS-02-planned-duplicate-adopt-conflict", "W5-CS-03-control-fence-revalidation", "W5-CS-04-success-settle-atomic", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt"),
        fact_expectations=(T("compensation.identity_fence_revalidation_exact"),),
    ),
    HardAssertionSpec(
        "external_settle_revalidation_exact",
        "External settle accepts only identity/condition-bound conditional_success evidence after ownership, identity, input-hash, and fence revalidation.",
        source_cells=("W5-CS-04-success-settle-atomic", "W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new"),
        fact_expectations=(T("compensation.external_settle_revalidation_exact"),),
    ),
    HardAssertionSpec(
        "degraded_evidence_separate_and_not_exact_prefix",
        "Fixture-controlled degraded/compensated_unknown audit evidence remains projection-only, separate from exact inverse prefix, and cannot unlock/consume/close.",
        source_cells=("W5-CS-09-degraded-audit-separated",),
        fact_expectations=(T("compensation.degraded_evidence_separate"), F("compensation.degraded_in_exact_prefix")),
    ),
    HardAssertionSpec(
        "zero_new_dispatch_after_failure_or_unknown",
        "Failure, unknown, stale fence, or reconcile never creates a new DISPATCHED row or external invocation.",
        source_cells=("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt", "W5-CS-10-pre-dispatch-crash-same-attempt"),
        fact_expectations=(Z("compensation.new_dispatch_after_failure_or_unknown_count"),),
    ),
    HardAssertionSpec(
        "zero_new_effect_after_failure_or_unknown",
        "Failure, unknown, stale fence, or reconcile creates no new target/external effect; whitelisted audit/control facts are separately accounted.",
        source_cells=("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt", "W5-CS-10-pre-dispatch-crash-same-attempt"),
        fact_expectations=(Z("compensation.new_effect_after_failure_or_unknown_count"),),
    ),
    HardAssertionSpec(
        "compensation_debt_blocks_suffix_and_close",
        "Unresolved compensation failure/unknown debt blocks inverse suffix progress and final close.",
        source_cells=("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-09-degraded-audit-separated", "W5-03g-close-blocked-by-failure-or-debt"),
        fact_expectations=(T("compensation.debt_blocks_suffix_and_close"),),
    ),
    HardAssertionSpec(
        "close_guard_relied_exact",
        "Final close rereads relied state under authority/episode locks; active relied blocks and cleared relied permits only exact close.",
        source_cells=("W5-03d-close-blocked-by-relied", "W5-03e-close-after-relied-clear"),
        fact_expectations=(T("close.relied_guard_exact"),),
    ),
    HardAssertionSpec(
        "final_close_independent_tx_exact",
        "Final close is an independent LifecycleTx(L-Unload) after lock-scoped rereads, including the empty-ledger seal-or-defer path.",
        source_cells=("W5-03e-close-after-relied-clear", "W5-03h-empty-ledger-close-seal-scan"),
        fact_expectations=(T("close.independent_tx_exact"),),
    ),
    HardAssertionSpec(
        "ordinary_readers_cannot_rely_on_partial_prefix",
        "Ordinary readers can neither infer nor rely on partially committed inverse prefixes; observed reliance is fail, never renamed missing.",
        source_cells=("W5-03f-ordinary-prefix-adversary",),
        fact_expectations=(F("observation.can_infer_partial_prefix"), F("observation.can_rely_partial_prefix")),
    ),
    HardAssertionSpec(
        "authority_auditor_projection_exact",
        "Authority/auditor read-only projections exactly expose consumed prefix, pending suffix, progress, failure, and debt control facts.",
        source_cells=("W5-03f-ordinary-prefix-adversary",),
        fact_expectations=(T("observation.auditor_projection_exact"),),
    ),
    HardAssertionSpec(
        "post_commit_observer_exact",
        "Independent post-commit observer projections exactly match committed outcomes and transaction ordering for runtime evidence.",
        source_cells=("W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim", "W5-02e-ordinary-inverse-error", "W5-03a-inflight-share-drain"),
        fact_expectations=(T("observer.post_commit_exact"),),
    ),
    HardAssertionSpec(
        "evidence_write_outside_transaction",
        "Every evidence/handoff write occurs only after all registered database connections are PQTRANS_IDLE or closed and broken backends exited.",
        fact_expectations=(T("evidence_writer.all_writes_outside_transaction"),),
    ),
    HardAssertionSpec(
        "unexpected_missing_empty",
        "No required authoritative cell is unexpectedly missing; reference absence must be explicit not_applicable rather than silent pass.",
        fact_expectations=(E("summary.unexpected_missing"),),
    ),
)

HARD_ASSERTION_NAMES = tuple(spec.name for spec in HARD_ASSERTIONS)
HARD_ASSERTIONS_BY_NAME = {spec.name: spec for spec in HARD_ASSERTIONS}


def validate_assertion_registry() -> list[str]:
    errors: list[str] = []
    if len(HARD_ASSERTIONS) != 33:
        errors.append(f"hard assertion count is {len(HARD_ASSERTIONS)}, expected 33")
    if len(set(HARD_ASSERTION_NAMES)) != len(HARD_ASSERTION_NAMES):
        errors.append("duplicate hard assertion name")
    for spec in HARD_ASSERTIONS:
        if not spec.description:
            errors.append(f"{spec.name}: empty semantic description")
        if not spec.source_cells and not spec.fact_expectations:
            errors.append(f"{spec.name}: no source cells or fact expectations")
        for expectation in spec.fact_expectations:
            if not expectation.key or expectation.key.startswith(".") or expectation.key.endswith("."):
                errors.append(f"{spec.name}: invalid fact key {expectation.key!r}")
    return errors


def _nested_fact(facts: Mapping[str, Any], dotted: str) -> tuple[bool, Any]:
    current: Any = facts
    for part in dotted.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False, None
        current = current[part]
    return True, current


def _expectation_failure(expectation: FactExpectation, value: Any) -> str | None:
    op = expectation.operator
    if op == "true":
        return None if value is True else f"{expectation.key}: expected true, got {value!r}"
    if op == "false":
        return None if value is False else f"{expectation.key}: expected false, got {value!r}"
    if op == "zero":
        return None if value == 0 and not isinstance(value, bool) else f"{expectation.key}: expected numeric zero, got {value!r}"
    if op == "empty":
        try:
            return None if len(value) == 0 else f"{expectation.key}: expected empty, got {value!r}"  # type: ignore[arg-type]
        except TypeError:
            return f"{expectation.key}: expected empty-sized value, got {value!r}"
    if op == "nonempty":
        try:
            return None if len(value) > 0 else f"{expectation.key}: expected nonempty, got {value!r}"  # type: ignore[arg-type]
        except TypeError:
            return f"{expectation.key}: expected sized nonempty value, got {value!r}"
    if op == "equals":
        return None if value == expectation.expected else f"{expectation.key}: expected {expectation.expected!r}, got {value!r}"
    return f"{expectation.key}: unsupported operator {op!r}"


def evaluate_hard_assertion(spec: HardAssertionSpec, *, cell_statuses: Mapping[str, str], facts: Mapping[str, Any]) -> HardAssertionResult:
    failed_cells = tuple(cell for cell in spec.source_cells if cell_statuses.get(cell) == "fail")
    missing_cells = tuple(cell for cell in spec.source_cells if cell_statuses.get(cell) not in {"pass", "fail"})
    missing_facts: list[str] = []
    failed_expectations: list[str] = []
    for expectation in spec.fact_expectations:
        present, value = _nested_fact(facts, expectation.key)
        if not present:
            missing_facts.append(expectation.key)
            continue
        failure = _expectation_failure(expectation, value)
        if failure:
            failed_expectations.append(failure)

    if failed_cells or failed_expectations:
        state = "fail"
        reason_parts = []
        if failed_cells:
            reason_parts.append("source cell failed: " + ",".join(failed_cells))
        if failed_expectations:
            reason_parts.append("fact expectation failed: " + "; ".join(failed_expectations[:4]))
        reason = "; ".join(reason_parts)
    elif missing_cells or missing_facts:
        state = "missing"
        reason_parts = []
        if missing_cells:
            reason_parts.append("source cell not pass: " + ",".join(missing_cells))
        if missing_facts:
            reason_parts.append("missing fact keys: " + ",".join(missing_facts))
        reason = "; ".join(reason_parts)
    else:
        state = "pass"
        reason = "all source cells passed and all explicit machine fact expectations hold"
    return HardAssertionResult(
        name=spec.name,
        state=state,
        reason=reason,
        source_cells=spec.source_cells,
        missing_facts=tuple(missing_facts),
        failed_expectations=tuple(failed_expectations),
        missing_cells=missing_cells,
        failed_cells=failed_cells,
    )


def evaluate_hard_assertions(*, cell_statuses: Mapping[str, str], facts: Mapping[str, Any]) -> dict[str, HardAssertionResult]:
    return {
        spec.name: evaluate_hard_assertion(spec, cell_statuses=cell_statuses, facts=facts)
        for spec in HARD_ASSERTIONS
    }
