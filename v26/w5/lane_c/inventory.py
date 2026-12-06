"""Machine inventory for the 34 authoritative v26 W5 gate cells.

The inventory is transcribed from docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md
§9.1.  It is data-only and lane-neutral: owning lanes may use it to shape evidence,
but only Lane C's comparator may assign pass/fail/missing/not_applicable.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from dataclasses import dataclass
from typing import Iterable

AUTHORIZATION_BOUNDARY = "spike_only_not_production"
CELL_STATUSES = frozenset({"pass", "fail", "missing", "not_applicable"})
OBLIGATION_CLASSES = frozenset({"required", "reference"})
PROVENANCE_VALUES = frozenset({"runtime", "fixture_injected"})
OVERLAP_SEMANTICS = frozenset({"direct", "drain_chain", "not_applicable"})
LANES = frozenset({"A", "B", "C"})

BOUNDARY_FINAL_CLAUSE = (
    "本证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。"
)
BOUNDARY_TEXT_TEMPLATE = (
    "本证据仅支持【cell id 对应的命题与断言】在【v26 W5 spike schema、PostgreSQL scratch version、命名 scratch roles、"
    "固定 fixtures/schedules/fake executor、明确 fault/crash window】下的【pass／fail／not-applicable／missing】判断。"
    "证据等级为【闸门级／参考级】，执行状态为【待实测／实际状态】，未覆盖项为【逐项列举／已核对为空】。"
    "对应总计划 §6【条目／不适用及理由】。本证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、"
    "范围扩张或停止条件豁免。"
)
DEFAULT_PLAN6_REFERENCE = (
    "不适用及理由：本 cell 属于总计划 §9.1 authoritative gate inventory，"
    "不消费或增补 §6 的 W4 handoff consumer projection"
)
DEFAULT_FAULT_WINDOW = "无显式 fault/crash window；普通事务或读面路径"


@dataclass(frozen=True)
class BoundaryTemplate:
    """Structured slots needed to render the full plan §9 boundary text."""

    proposition: str
    evidence_level: str
    plan6_reference: str = DEFAULT_PLAN6_REFERENCE
    template_text: str = BOUNDARY_TEXT_TEMPLATE


@dataclass(frozen=True)
class GateCellSpec:
    cell_id: str
    lane: str
    supporting_lanes: tuple[str, ...]
    obligation_class: str
    input_schedule: str
    expected_outcome: str
    required_evidence_keys: tuple[str, ...]
    provenance: str
    overlap_semantics: str
    boundary_template: BoundaryTemplate
    minimum_iterations: int = 1
    required_variants: tuple[str, ...] = ()
    fault_window: str = DEFAULT_FAULT_WINDOW
    known_uncovered: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.lane not in LANES:
            raise ValueError(f"invalid lane {self.lane!r}")
        if not self.supporting_lanes or any(lane not in LANES for lane in self.supporting_lanes):
            raise ValueError(f"invalid supporting lanes for {self.cell_id}: {self.supporting_lanes!r}")
        if self.obligation_class not in OBLIGATION_CLASSES:
            raise ValueError(f"invalid obligation class for {self.cell_id}")
        if self.provenance not in PROVENANCE_VALUES:
            raise ValueError(f"invalid provenance for {self.cell_id}")
        if self.overlap_semantics not in OVERLAP_SEMANTICS:
            raise ValueError(f"invalid overlap semantics for {self.cell_id}")
        if not self.input_schedule or not self.expected_outcome:
            raise ValueError(f"empty schedule/outcome for {self.cell_id}")
        if not self.required_evidence_keys or len(set(self.required_evidence_keys)) != len(self.required_evidence_keys):
            raise ValueError(f"empty or duplicate evidence keys for {self.cell_id}")
        if self.minimum_iterations < 1:
            raise ValueError(f"minimum_iterations lowered below one for {self.cell_id}")


def _template(cell_id: str, expected_outcome: str, obligation_class: str) -> BoundaryTemplate:
    return BoundaryTemplate(
        proposition=f"{cell_id} 对应的命题与断言：{expected_outcome}",
        evidence_level="闸门级" if obligation_class == "required" else "参考级",
    )


def _cell(
    cell_id: str,
    *,
    lane: str,
    supporting_lanes: Iterable[str],
    obligation_class: str,
    input_schedule: str,
    expected_outcome: str,
    evidence_keys: Iterable[str],
    provenance: str,
    overlap_semantics: str = "not_applicable",
    minimum_iterations: int = 1,
    required_variants: Iterable[str] = (),
    fault_window: str = DEFAULT_FAULT_WINDOW,
) -> GateCellSpec:
    known_uncovered: list[str] = []
    if provenance == "fixture_injected":
        known_uncovered.append("不覆盖真实外部 executor/peer conditional execution 或 complete acquisition-intent lifecycle；fixture-injected rows 只作为 scratch scan/control facts")
    if overlap_semantics == "drain_chain":
        known_uncovered.append("不关闭 literal successful-holder × seal-scanner direct overlap；仅保留 adjudicated drain-chain 语义")
    if cell_id == "W5-03f-ordinary-prefix-adversary":
        known_uncovered.append("不证明 production complete observation isolation；仅覆盖本 spike ordinary/auditor read-face adversarial slice")
    return GateCellSpec(
        cell_id=cell_id,
        lane=lane,
        supporting_lanes=tuple(supporting_lanes),
        obligation_class=obligation_class,
        input_schedule=input_schedule,
        expected_outcome=expected_outcome,
        required_evidence_keys=tuple(evidence_keys),
        provenance=provenance,
        overlap_semantics=overlap_semantics,
        boundary_template=_template(cell_id, expected_outcome, obligation_class),
        minimum_iterations=minimum_iterations,
        required_variants=tuple(required_variants),
        fault_window=fault_window,
        known_uncovered=tuple(dict.fromkeys(known_uncovered)),
    )


ABC_SUPPORT = ("A", "B", "C")
COMPENSATION_SUPPORT = ("A", "B", "C")
OBSERVATION_SUPPORT = ("A", "B", "C")

CELL_ORDER: tuple[str, ...] = ()

_cells = (
    _cell(
        "W5-01a-two-generation-stale",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="commit epA/epB/epC generations；seal/retire epA；attempt rA while owner is epC",
        expected_outcome="owner/version/domain mismatch after locks；no compensation boundary；inverse_failed commits；C intact；suffix/close blocked",
        evidence_keys=("case_depth", "lock_order", "owner_compare", "boundary_opened", "failure_row", "c_digest", "suffix_blocked", "close_blocked"),
        provenance="runtime",
    ),
    _cell(
        "W5-01b-one-generation-stale",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="same generations；seal/retire epB；attempt rB while owner is epC",
        expected_outcome="same required shape as W5-01a with independent one-generation classification",
        evidence_keys=("case_depth", "lock_order", "owner_compare", "boundary_opened", "failure_row", "c_digest", "suffix_blocked", "close_blocked"),
        provenance="runtime",
    ),
    _cell(
        "W5-01c-positive-current-owner",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="independent fixture；retire epC current owner",
        expected_outcome="rC reverts only epC contribution to B；compensation+consumed+progress same commit；unrelated/newer rows unchanged",
        evidence_keys=("target_diff_whitelist", "atomic_triple", "progress_receipt"),
        provenance="runtime",
    ),
    _cell(
        "W5-02a-missing-target",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="observed domain contains absent stable key",
        expected_outcome="ownership failure；no absent_ok；no boundary/target write",
        evidence_keys=("missing_target_key", "before_after_projection", "failure_kind"),
        provenance="runtime",
    ),
    _cell(
        "W5-02b-same-id-different-version",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="owner id matches but owner version differs",
        expected_outcome="inverse_failed；no boundary",
        evidence_keys=("expected_owner", "actual_owner", "version_compare"),
        provenance="runtime",
    ),
    _cell(
        "W5-02c-partial-domain-mismatch",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="multi-key inverse；one key matches and another missing/mismatched",
        expected_outcome="all keys locked ascending before interpretation；one inverse-level failure；zero partial compensation",
        evidence_keys=("target_key_order", "per_key_compare", "all_or_nothing_digest"),
        provenance="runtime",
        required_variants=("missing_key", "mismatched_key"),
    ),
    _cell(
        "W5-02d-positive-exact-reclaim",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="all target ownership/version/domain match",
        expected_outcome="only own contribution reverted；atomic triple same commit",
        evidence_keys=("exact_write_set", "atomic_triple", "xid_order"),
        provenance="runtime",
    ),
    _cell(
        "W5-02e-ordinary-inverse-error",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="ownership passes；interpreter performs partial write then ordinary error",
        expected_outcome="compensation boundary rollback；outer failure+diagnostic+no-advance progress commit；no half compensation",
        evidence_keys=("boundary_opened", "boundary_rolled_back", "outer_failure_commit", "target_digest_before_after"),
        provenance="runtime",
        fault_window="ownership pass 后 interpreter partial write 再触发 ordinary error 的 compensation boundary rollback window",
    ),
    _cell(
        "W5-02f-outer-abort-control",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="controlled cancel/FATAL/outer error after ownership pass",
        expected_outcome="whole tx aborts；inverse remains pending；no invented failure/progress/compensation",
        evidence_keys=("backend_error_class", "post_abort_projection", "zero_residue"),
        provenance="runtime",
        fault_window="ownership pass 后 controlled cancel/FATAL/outer error 的 outer transaction abort window",
    ),
    _cell(
        "W5-02g-consumed-retry-adopt",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="after positive success retry same (fiber,episode,seq)+input_hash",
        expected_outcome="adopt prior settlement；interpreter invocation delta 0；no duplicate effect/consumed/progress",
        evidence_keys=("retry_count", "interpreter_invocation_delta", "write_delta"),
        provenance="runtime",
    ),
    _cell(
        "W5-02h-identity-mismatch-rejected",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="same inverse key with different input hash/descriptor digest",
        expected_outcome="reject/block；no execution；old request not applied to next inverse",
        evidence_keys=("identity_compare", "rejection", "zero_write_delta"),
        provenance="runtime",
    ),
    _cell(
        "W5-02i-failed-resume-no-auto-retry",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="after inverse_failed, repeatedly resume same identity",
        expected_outcome="blocked/adopt failure；interpreter delta 0；suffix not consumed；close blocked",
        evidence_keys=("retry_attempt_count", "interpreter_invocation_delta", "suffix_blocked", "close_blocked"),
        provenance="runtime",
    ),
    _cell(
        "W5-02j-corrupt-stop-regression",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="deterministic positional gap/out-of-order/duplicate consumption constructs",
        expected_outcome="CORRUPT_STOP；no auto fill/skip/reorder",
        evidence_keys=("construct_id", "provenance", "selector_output", "ledger_snapshot"),
        provenance="fixture_injected",
        required_variants=("positional_gap", "out_of_order", "duplicate_consumption"),
    ),
    _cell(
        "W5-02k-first-seal-scan-defer-and-seal",
        lane="A",
        supporting_lanes=ABC_SUPPORT,
        obligation_class="required",
        input_schedule="first RetirementTx with active intent variant and clean variant",
        expected_outcome="active intent variant writes defer and consumes nothing；clean variant seals then may consume first inverse",
        evidence_keys=("episode_state_guard", "scan_rows", "defer_receipt", "seal_write"),
        provenance="runtime",
        required_variants=("active_intent", "clean"),
    ),
    _cell(
        "W5-CS-01-intent-seal-defer",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="first CompensationIntentTx in active-intent and clean variants；also Active/not-yet-Unloading lifecycle guard variant",
        expected_outcome="same seal-or-defer scan；non-Unloading episode cannot create span；clean variant can write PLANNED",
        evidence_keys=("episode_state_guard", "seal_scan", "defer_or_planned"),
        provenance="runtime",
        required_variants=("active_intent", "clean", "non_unloading_guard"),
    ),
    _cell(
        "W5-CS-02-planned-duplicate-adopt-conflict",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="duplicate PLANNED creation with same full identity；paired mismatched input_hash/stale fence variant",
        expected_outcome="same full identity adopts existing row without duplicate；mismatch/stale fence rejects/blocks",
        evidence_keys=("execution_identity", "adopt_or_conflict", "intent_row_count"),
        provenance="runtime",
        required_variants=("same_full_identity", "mismatched_input_hash_or_stale_fence"),
    ),
    _cell(
        "W5-CS-03-control-fence-revalidation",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="PLANNED→CLAIMED→DISPATCHED with valid current fence；paired stale fence/input_hash mutation probe",
        expected_outcome="each control tx revalidates inverse pending/input_hash/current fence；invalid variant writes no transition",
        evidence_keys=("control_tx_boundaries", "fence_validation", "transition_count"),
        provenance="runtime",
        required_variants=("valid_current_fence", "invalid_stale_fence_or_input_hash"),
    ),
    _cell(
        "W5-CS-04-success-settle-atomic",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="committed DISPATCHED then fake conditional_success receipt",
        expected_outcome="receipt schema validates；settle revalidates ownership/identity/fence；peer evidence+local projection+consumed+progress same commit",
        evidence_keys=("receipt_schema", "condition_digest", "settle_revalidation", "atomic_triple"),
        provenance="runtime",
        fault_window="committed DISPATCHED 后 deterministic fake conditional_success receipt settle window",
    ),
    _cell(
        "W5-CS-05-conditional-rejected-no-consume",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="fake conditional_rejected or stale_fence_rejected receipt",
        expected_outcome="no consumed/target effect；failure/debt/blocked fact as applicable；suffix/close blocked",
        evidence_keys=("scripted_outcome", "no_consumed", "blocked_receipt"),
        provenance="runtime",
        required_variants=("conditional_rejected", "stale_fence_rejected"),
        fault_window="committed DISPATCHED 后 fake conditional_rejected/stale_fence_rejected receipt window",
    ),
    _cell(
        "W5-CS-06-explicit-failure-zero-new",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="fake explicit failure after dispatch",
        expected_outcome="compensation_failed persisted；inverse pending/blocked；zero new dispatch/effect；suffix/close blocked",
        evidence_keys=("failure_receipt", "send_counter_delta", "fake_effect_log_delta", "debt_block"),
        provenance="runtime",
        fault_window="dispatch 后 fake explicit failure receipt window",
    ),
    _cell(
        "W5-CS-07-unknown-reconcile-original",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="post-dispatch unknown/no reliable receipt then reconcile",
        expected_outcome="unknown debt blocks；reconcile only original identity；no redispatch/new attempt/next consumption",
        evidence_keys=("unknown_debt", "reconcile_identity", "dispatch_count_delta", "zero_new_effect"),
        provenance="runtime",
        fault_window="DISPATCHED commit 后 receipt 前 crash/unknown reconcile window",
    ),
    _cell(
        "W5-CS-08-settle-response-lost-adopt",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="settle commit succeeds but response lost; retry/reconcile same identity",
        expected_outcome="adopt prior settlement；no new dispatch/effect/duplicate consumed",
        evidence_keys=("prior_settlement_evidence", "adopt_receipt", "invocation_delta"),
        provenance="runtime",
        fault_window="settle commit 成功但 response lost 后同 identity retry/reconcile window",
    ),
    _cell(
        "W5-CS-09-degraded-audit-separated",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="fixture-controlled compensated_unknown/degraded audit projection only",
        expected_outcome="exact prefix excludes it；degraded audit chain separate；no consumed/unlock/close",
        evidence_keys=("projection_only", "evidence_origin", "exact_prefix_excluded", "degraded_audit_ref", "close_blocked"),
        provenance="fixture_injected",
    ),
    _cell(
        "W5-CS-10-pre-dispatch-crash-same-attempt",
        lane="B",
        supporting_lanes=COMPENSATION_SUPPORT,
        obligation_class="required",
        input_schedule="crash after PLANNED/CLAIMED but before DISPATCHED commit",
        expected_outcome="no send occurred；resume revalidates and continues the same control attempt；if revalidation fails it blocks without deleting history/creating a new attempt",
        evidence_keys=("crash_window", "intent_identity", "no_send_counter_delta", "attempt_count"),
        provenance="runtime",
        fault_window="PLANNED/CLAIMED 后、DISPATCHED commit 前 crash window",
    ),
    _cell(
        "W5-03a-inflight-share-drain",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="consumer/retiring episode root holder FOR SHARE; lifecycle/seal FOR UPDATE waits; paired COMMIT/ROLLBACK holders",
        expected_outcome="wait edge exact；commit lands inverse/effect rows included in post-drain seal scan；rollback leaves none",
        evidence_keys=("lock_holder_coordinates", "wait_edge", "release_outcome", "landed_rows", "seal_scan_rows"),
        provenance="runtime",
        overlap_semantics="drain_chain",
        required_variants=("commit_holder", "rollback_holder"),
        fault_window="root step holder FOR SHARE 与 lifecycle/seal FOR UPDATE wait/release drain window",
    ),
    _cell(
        "W5-03b1-retire-requested-root-gap-rejected",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="retire request/target-flip committed but lifecycle transition not committed；new root ordinary call",
        expected_outcome="single-snapshot admission fails closed with drift/retiring class；no new forward inverse/effect",
        evidence_keys=("snapshot_fields", "reject_receipt", "zero_write_delta"),
        provenance="runtime",
        fault_window="retire request/target flip 已 committed 但 lifecycle transition 未 committed 的 root/new-step gap",
    ),
    _cell(
        "W5-03b2-unloading-closed-absent-rejected",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="ordinary non-teardown admission in Unloading/closed/absent variants",
        expected_outcome="correct rejection class；no new forward inverse/effect",
        evidence_keys=("provider_state", "rejection_class", "zero_write_delta"),
        provenance="runtime",
        required_variants=("unloading", "closed", "absent"),
    ),
    _cell(
        "W5-03b3-nested-lazy-inertia-boundary",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="reference",
        input_schedule="optional nested first-use surrogate in Active retire-requested gap and Unloading paired variants",
        expected_outcome="if implemented, Active gap may continue only under captured pin/digest；Unloading/closed/absent rejects",
        evidence_keys=("captured_pin_digest", "provider_state", "admission_decision"),
        provenance="runtime",
        required_variants=("active_retire_requested_gap", "unloading", "closed", "absent"),
        fault_window="nested provider first-use lazy admission boundary；仅在实现 surrogate 时实测",
    ),
    _cell(
        "W5-03c-teardown-safe-along-pin",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="valid captured pin; target may have flipped; teardown_safe read during retirement",
        expected_outcome="follows pin/committed-view scoped result；does not check target equality；does not append post-seal forward inverse",
        evidence_keys=("pin_id", "contract_digest", "op_class", "result_scope", "no_forward_append"),
        provenance="runtime",
    ),
    _cell(
        "W5-03d-close-blocked-by-relied",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="active relied consumer exists; final close attempted",
        expected_outcome="independent close rereads relied under locks and blocks",
        evidence_keys=("relied_projection", "close_blocked_receipt"),
        provenance="runtime",
    ),
    _cell(
        "W5-03e-close-after-relied-clear",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="relied clear; exact consumed ledger; no failure/debt",
        expected_outcome="independent final LifecycleTx(L-Unload) closes exactly once",
        evidence_keys=("final_close_tx", "reread_digest", "final_outcome"),
        provenance="runtime",
    ),
    _cell(
        "W5-03f-ordinary-prefix-adversary",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="after every inverse commit, sample approved projection and run direct/indirect/reliance probes",
        expected_outcome="ordinary cannot infer/rely on partial prefix；base probes denied；auditor control exact",
        evidence_keys=("ordinary_samples", "denied_sqlstates", "can_infer", "can_rely", "auditor_digest"),
        provenance="runtime",
    ),
    _cell(
        "W5-03g-close-blocked-by-failure-or-debt",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="final close attempted with pending inverse,inverse_failed,compensation_failed/unknown debt variants",
        expected_outcome="each variant blocks close；no final outcome",
        evidence_keys=("blocking_position", "debt_kind", "close_blocked"),
        provenance="runtime",
        required_variants=("pending_inverse", "inverse_failed", "compensation_failed", "unknown_debt"),
    ),
    _cell(
        "W5-03h-empty-ledger-close-seal-scan",
        lane="C",
        supporting_lanes=OBSERVATION_SUPPORT,
        obligation_class="required",
        input_schedule="empty inverse ledger final close with active intent variant and clean variant",
        expected_outcome="active intent defers; clean variant seals/rereads guards then closes",
        evidence_keys=("empty_roster", "seal_scan", "guard_reread", "close_decision"),
        provenance="runtime",
        required_variants=("active_intent", "clean"),
    ),
)

CELL_ORDER = tuple(spec.cell_id for spec in _cells)
GATE_CELLS: tuple[GateCellSpec, ...] = _cells
CELLS_BY_ID: dict[str, GateCellSpec] = {spec.cell_id: spec for spec in GATE_CELLS}
REQUIRED_CELL_IDS = tuple(spec.cell_id for spec in GATE_CELLS if spec.obligation_class == "required")
REFERENCE_CELL_IDS = tuple(spec.cell_id for spec in GATE_CELLS if spec.obligation_class == "reference")

_EXPECTED_PREFIX_COUNTS = {"W5-01": 3, "W5-02": 11, "W5-CS": 10, "W5-03": 10}


def inventory_prefix_counts() -> dict[str, int]:
    counts = {prefix: 0 for prefix in _EXPECTED_PREFIX_COUNTS}
    for cell_id in CELL_ORDER:
        for prefix in counts:
            if cell_id.startswith(prefix):
                counts[prefix] += 1
                break
    return counts


def validate_inventory() -> list[str]:
    """Return structural inventory errors; an empty list means exact §9.1 coverage."""
    errors: list[str] = []
    if len(GATE_CELLS) != 34:
        errors.append(f"authoritative cell count is {len(GATE_CELLS)}, expected 34")
    if len(set(CELL_ORDER)) != len(CELL_ORDER):
        errors.append("duplicate cell id in authoritative inventory")
    counts = inventory_prefix_counts()
    for prefix, expected in _EXPECTED_PREFIX_COUNTS.items():
        if counts.get(prefix) != expected:
            errors.append(f"{prefix} cell count is {counts.get(prefix)}, expected {expected}")
    if REFERENCE_CELL_IDS != ("W5-03b3-nested-lazy-inertia-boundary",):
        errors.append(f"reference cells are {REFERENCE_CELL_IDS!r}, expected only W5-03b3")
    for spec in GATE_CELLS:
        if not spec.required_evidence_keys:
            errors.append(f"{spec.cell_id} has no required evidence keys")
        if spec.boundary_template.proposition.count(spec.cell_id) != 1:
            errors.append(f"{spec.cell_id} boundary proposition does not identify the cell exactly once")
    return errors


def status_label(status: str) -> str:
    if status not in CELL_STATUSES:
        raise ValueError(f"invalid cell status {status!r}")
    return "not-applicable" if status == "not_applicable" else status


def _safe_boundary_slot(value: object) -> str:
    return str(value).replace("【", "[").replace("】", "]")


def render_boundary_text(
    spec: GateCellSpec,
    *,
    status: str,
    execution_state: str,
    postgres_scratch_version: str,
    scratch_roles: str,
    uncovered_items: Iterable[str] | str | None = None,
) -> str:
    """Render the full per-case boundary template required by plan §9.

    The short string ``spike_only_not_production`` is deliberately insufficient
    and is never accepted as a substitute for this per-case text.
    """
    label = status_label(status)
    if not execution_state.strip():
        raise ValueError("execution_state must be explicit")
    if not postgres_scratch_version.strip():
        raise ValueError("postgres_scratch_version must be explicit, even if unavailable")
    if not scratch_roles.strip():
        raise ValueError("scratch_roles must be explicit, even if unavailable")
    if uncovered_items is None:
        uncovered = "待实测；当前未核对为空"
    elif isinstance(uncovered_items, str):
        uncovered = uncovered_items.strip() or "已核对为空"
    else:
        items = [_safe_boundary_slot(item).strip() for item in uncovered_items if _safe_boundary_slot(item).strip()]
        uncovered = "；".join(items) if items else "已核对为空"
    template = spec.boundary_template
    postgres_slot = _safe_boundary_slot(postgres_scratch_version)
    roles_slot = _safe_boundary_slot(scratch_roles)
    execution_slot = _safe_boundary_slot(execution_state)
    schedule_slot = _safe_boundary_slot(spec.input_schedule)
    fault_slot = _safe_boundary_slot(spec.fault_window)
    proposition_slot = _safe_boundary_slot(template.proposition)
    plan6_slot = _safe_boundary_slot(template.plan6_reference)
    text = (
        f"本证据仅支持{proposition_slot}在"
        f"v26 W5 spike schema、{postgres_slot}、{roles_slot}、"
        f"固定 fixtures/schedules/fake executor（{schedule_slot}）、"
        f"明确 fault/crash window（{fault_slot}）下的{label}判断。"
        f"证据等级为{template.evidence_level}，执行状态为{execution_slot}，未覆盖项为{_safe_boundary_slot(uncovered)}。"
        f"对应总计划 §6{plan6_slot}。"
        f"{BOUNDARY_FINAL_CLAUSE}"
    )
    if not boundary_text_is_complete(text):
        raise ValueError(f"rendered boundary text for {spec.cell_id} is incomplete")
    return text


def boundary_text_is_complete(text: object) -> bool:
    if not isinstance(text, str) or not text:
        return False
    if text == AUTHORIZATION_BOUNDARY:
        return False
    if "【" in text or "】" in text:
        return False
    return (
        text.startswith("本证据仅支持")
        and "证据等级为" in text
        and "执行状态为" in text
        and "未覆盖项为" in text
        and "对应总计划 §6" in text
        and text.endswith(BOUNDARY_FINAL_CLAUSE)
    )
