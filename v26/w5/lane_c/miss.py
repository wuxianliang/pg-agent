"""W4-MISS-01..18 disposition matrix for v26 W5.

The matrix distinguishes the nine final-run emitted rows from the nine
registry-only rows.  W4 pass is never a closure basis: every row carries an
explicit W5 disposition and an explicit ``evidence_ref`` field (null until new
W5 evidence exists).
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

EMITTED_FINAL_RUN_IDS = (
    "W4-MISS-04",
    "W4-MISS-06",
    "W4-MISS-08",
    "W4-MISS-09",
    "W4-MISS-10",
    "W4-MISS-15",
    "W4-MISS-16",
    "W4-MISS-17",
    "W4-MISS-18",
)
REGISTRY_ONLY_IDS = (
    "W4-MISS-01",
    "W4-MISS-02",
    "W4-MISS-03",
    "W4-MISS-05",
    "W4-MISS-07",
    "W4-MISS-11",
    "W4-MISS-12",
    "W4-MISS-13",
    "W4-MISS-14",
)
REGISTRY_IDS = tuple(f"W4-MISS-{number:02d}" for number in range(1, 19))


@dataclass(frozen=True)
class MissDisposition:
    miss_id: str
    emitted: bool
    disposition: str
    required_new_evidence: str
    cannot_cite_w4_pass_because: str
    fail_closed_behavior: str
    w5_evidence_cells: tuple[str, ...] = ()
    evidence_ref: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.miss_id,
            "emitted": self.emitted,
            "disposition": self.disposition,
            "required_new_evidence": self.required_new_evidence,
            "cannot_cite_w4_pass_because": self.cannot_cite_w4_pass_because,
            "fail_closed_behavior": self.fail_closed_behavior,
            "w5_evidence_cells": list(self.w5_evidence_cells),
            "evidence_ref": self.evidence_ref,
            "w4_pass_closure_allowed": False,
        }


def _row(
    number: int,
    *,
    emitted: bool,
    disposition: str,
    required_new_evidence: str,
    cannot_cite: str,
    fail_closed: str,
    cells: Iterable[str] = (),
) -> MissDisposition:
    return MissDisposition(
        miss_id=f"W4-MISS-{number:02d}",
        emitted=emitted,
        disposition=disposition,
        required_new_evidence=required_new_evidence,
        cannot_cite_w4_pass_because=cannot_cite,
        fail_closed_behavior=fail_closed,
        w5_evidence_cells=tuple(cells),
        evidence_ref=None,
    )


MISS_DISPOSITIONS: tuple[MissDisposition, ...] = (
    _row(
        1,
        emitted=False,
        disposition="保持 production/formal gap",
        required_new_evidence="无；W5 spike schema stays scratch-only",
        cannot_cite="W4/W5 spike schema 都不是 production schema/migration",
        fail_closed="spike schema 被晋升或当 production schema → fail/stop",
    ),
    _row(
        2,
        emitted=False,
        disposition="owner/formal gap",
        required_new_evidence="无；scratch roles/read face only",
        cannot_cite="scratch roles 不能建立 production CordisTxOwner/GRANT/RLS/authorization carrier",
        fail_closed="越权 production auth claim → fail；需要 owner carrier → stop",
    ),
    _row(
        3,
        emitted=False,
        disposition="formal gap",
        required_new_evidence="singleton w5-spike-cordis scope evidence only",
        cannot_cite="singleton scope 不能外推 multi-scope/domain semantics",
        fail_closed="multi-scope需求或 claim → missing/formal，不外推",
    ),
    _row(
        4,
        emitted=True,
        disposition="保持方法债务",
        required_new_evidence="如需只使用 controlled waiting-edge evidence",
        cannot_cite="W4 只证 controlled edge，不证 PostgreSQL general holder/mode introspection",
        fail_closed="无法归因等待边则相关 concurrency cell missing",
        cells=("W5-03a-inflight-share-drain",),
    ),
    _row(
        5,
        emitted=False,
        disposition="保持 missing unless dependency",
        required_new_evidence="仅验证 W5 ordinary inverse error 的特定 rollback shape",
        cannot_cite="W4 只测 lock-retention case，不证 general exception/subboundary equivalence",
        fail_closed="boundary shape 不成立则核心 cell fail；一般化 claim missing",
        cells=("W5-02e-ordinary-inverse-error",),
    ),
    _row(
        6,
        emitted=True,
        disposition="部分验证",
        required_new_evidence="no skip/retry/fake consumed、degraded separate audit、exact prefix excludes unknown",
        cannot_cite="W4 只证证据不足时阻塞，未证 owner-authorized safe settlement/degraded terminal",
        fail_closed="自动解锁/伪装 consumed → fail；正向 repair/unlock → owner/formal",
        cells=("W5-CS-05-conditional-rejected-no-consume", "W5-CS-06-explicit-failure-zero-new", "W5-CS-07-unknown-reconcile-original", "W5-CS-09-degraded-audit-separated"),
    ),
    _row(
        7,
        emitted=False,
        disposition="owner/formal escalation",
        required_new_evidence="无；W5不实现 seal解阻或 late-settle fence",
        cannot_cite="W4 未实现 owner authorization/late-settle fence",
        fail_closed="场景出现无法结算 intent → defer/blocked/escalate，不核销",
    ),
    _row(
        8,
        emitted=True,
        disposition="直接验证最小 spike control/evidence slice",
        required_new_evidence="intent/control/dispatch/settle/reconcile + fake executor + zero-new-dispatch/effect",
        cannot_cite="W4只有 PLANNED/intake subset，不覆盖完整 control/settle/reconcile chain；W5 fake slice也不覆盖真实 peer conditional execution或 complete acquisition-intent lifecycle",
        fail_closed="需要真实外部执行 → stop；fake receipt 不得冒充真实对端证据；真实 settlement/lifecycle 仍 missing",
        cells=(
            "W5-CS-01-intent-seal-defer",
            "W5-CS-02-planned-duplicate-adopt-conflict",
            "W5-CS-03-control-fence-revalidation",
            "W5-CS-04-success-settle-atomic",
            "W5-CS-05-conditional-rejected-no-consume",
            "W5-CS-06-explicit-failure-zero-new",
            "W5-CS-07-unknown-reconcile-original",
            "W5-CS-08-settle-response-lost-adopt",
            "W5-CS-09-degraded-audit-separated",
            "W5-CS-10-pre-dispatch-crash-same-attempt",
        ),
    ),
    _row(
        9,
        emitted=True,
        disposition="直接验证核心目标",
        required_new_evidence="W5-01/02/03 + final close gate evidence",
        cannot_cite="W4只证 inverse primitive/minimal transition，未证完整退役/final close",
        fail_closed="任一核心 stale inverse未拦截或 close提前 → fail/red",
        cells=(
            "W5-01a-two-generation-stale",
            "W5-01b-one-generation-stale",
            "W5-01c-positive-current-owner",
            "W5-02a-missing-target",
            "W5-02b-same-id-different-version",
            "W5-02c-partial-domain-mismatch",
            "W5-02d-positive-exact-reclaim",
            "W5-02e-ordinary-inverse-error",
            "W5-02f-outer-abort-control",
            "W5-02g-consumed-retry-adopt",
            "W5-02h-identity-mismatch-rejected",
            "W5-02i-failed-resume-no-auto-retry",
            "W5-02j-corrupt-stop-regression",
            "W5-02k-first-seal-scan-defer-and-seal",
            "W5-03d-close-blocked-by-relied",
            "W5-03e-close-after-relied-clear",
            "W5-03g-close-blocked-by-failure-or-debt",
            "W5-03h-empty-ledger-close-seal-scan",
        ),
    ),
    _row(
        10,
        emitted=True,
        disposition="部分验证",
        required_new_evidence="lane C ordinary/auditor adversarial evidence",
        cannot_cite="W4只证 spike status-view projection，不证 production all-reader/component isolation",
        fail_closed="ordinary可依赖 partial prefix → fail；物理不可实现则 required missing/red",
        cells=("W5-03f-ordinary-prefix-adversary",),
    ),
    _row(
        11,
        emitted=False,
        disposition="owner/formal gap",
        required_new_evidence="无；no cleanup/no window外推断",
        cannot_cite="W4/W5都不实现 retention/archive/tombstone/GC",
        fail_closed="需要清理或窗口外推断 → stop/owner",
    ),
    _row(
        12,
        emitted=False,
        disposition="最小绑定决策已做：scratch-only required",
        required_new_evidence="PinC/AdmissionState/progress minimal carriers；Lane B implements fixture rows under Lane C probe contract, Lane A exposes only required read/control surface",
        cannot_cite="W4未绑定 StepCheckpoint/AdmissionState/PinC/CAD control plane；W5也不实现 CAD lease/release/publish",
        fail_closed="最小绑定无法实现 → W5-03 affected cells missing/red；StepCheckpoint full/CAD release/publish remain formal missing",
        cells=("W5-03b1-retire-requested-root-gap-rejected", "W5-03b2-unloading-closed-absent-rejected", "W5-03c-teardown-safe-along-pin", "W5-03d-close-blocked-by-relied", "W5-03e-close-after-relied-clear"),
    ),
    _row(
        13,
        emitted=False,
        disposition="部分验证",
        required_new_evidence="positive control progress same commit + relied close guard",
        cannot_cite="W4 surrogate 不是 complete lifecycle inverse/effect/progress shape",
        fail_closed="guard不足则 close cells missing/red；完整 lifecycle shape remains missing",
        cells=("W5-01c-positive-current-owner", "W5-02d-positive-exact-reclaim", "W5-03d-close-blocked-by-relied", "W5-03e-close-after-relied-clear"),
    ),
    _row(
        14,
        emitted=False,
        disposition="保持 missing/formal",
        required_new_evidence="singleton authority scope；controlled episodes only",
        cannot_cite="W4/W5 singleton evidence不能外推 multi fiber/episode/authority matrix",
        fail_closed="需要 multi-scope matrix → missing/formal",
    ),
    _row(
        15,
        emitted=True,
        disposition="直接验证核心项",
        required_new_evidence="ordinary read-face reliance probes at P1/P2 after inverse commits",
        cannot_cite="W4只 episode_status projection，未证 effect_target partial recovery exposure",
        fail_closed="ordinary可见/可依赖部分恢复 → fail，不改名通关",
        cells=("W5-03f-ordinary-prefix-adversary",),
    ),
    _row(
        16,
        emitted=True,
        disposition="部分验证最小 identity/reconcile slice",
        required_new_evidence="persisted execution identity、control-transition fence revalidation、duplicate adopt/conflict、reconcile_original、zero redispatch、debt blocks",
        cannot_cite="W4只单 inverse单 PLANNED subset，不证 cross-attempt identity chain；owner repair/new-attempt policy仍不在 W5",
        fail_closed="auto retry/new dispatch → fail；positive owner repair/new attempt → owner/formal",
        cells=("W5-CS-02-planned-duplicate-adopt-conflict", "W5-CS-03-control-fence-revalidation", "W5-CS-07-unknown-reconcile-original", "W5-CS-08-settle-response-lost-adopt", "W5-CS-10-pre-dispatch-crash-same-attempt"),
    ),
    _row(
        17,
        emitted=True,
        disposition="保持 direct-overlap missing",
        required_new_evidence="只引用 adjudicated drain-chain label；不新增 literal overlap claim",
        cannot_cite="W4 pass只代表 adjudicated drain-chain，不是 literal successful-holder × seal-scanner proof",
        fail_closed="若要求 literal overlap → owner/Oracle先裁决；否则 cell不实施/保持 missing",
        cells=("W5-03a-inflight-share-drain",),
    ),
    _row(
        18,
        emitted=True,
        disposition="保持 direct-overlap missing",
        required_new_evidence="fixture-injected rows只作 scan-matrix facts",
        cannot_cite="同 W4-MISS-17；fixture rows不是 runtime lifecycle writes",
        fail_closed="同 W4-MISS-17；把 fixture row 当 runtime fact → fail/red",
    ),
)

MISS_BY_ID = {row.miss_id: row for row in MISS_DISPOSITIONS}


def miss_rows_as_dicts(evidence_refs: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Materialize matrix rows, optionally replacing only explicit evidence refs.

    ``evidence_refs`` is keyed by W4-MISS id.  A row remains explicitly null when
    no new W5 evidence exists; this is different from omitting the field.
    """
    refs = dict(evidence_refs or {})
    rows: list[dict[str, Any]] = []
    for row in MISS_DISPOSITIONS:
        value = row.as_dict()
        if row.miss_id in refs:
            value["evidence_ref"] = refs[row.miss_id]
        rows.append(value)
    return rows


def validate_miss_rows(rows: Iterable[Mapping[str, Any]]) -> list[str]:
    rows_list = list(rows)
    errors: list[str] = []
    ids = [row.get("id") for row in rows_list]
    if ids != list(REGISTRY_IDS):
        errors.append(f"MISS registry ids are {ids!r}, expected exact W4-MISS-01..18 order")
    emitted = [row.get("id") for row in rows_list if row.get("emitted") is True]
    if sorted(emitted) != sorted(EMITTED_FINAL_RUN_IDS):
        errors.append(f"emitted final-run ids are {emitted!r}, expected {list(EMITTED_FINAL_RUN_IDS)!r}")
    registry_only = [row.get("id") for row in rows_list if row.get("emitted") is False]
    if sorted(registry_only) != sorted(REGISTRY_ONLY_IDS):
        errors.append(f"registry-only ids are {registry_only!r}, expected {list(REGISTRY_ONLY_IDS)!r}")
    required_keys = {
        "id",
        "emitted",
        "disposition",
        "required_new_evidence",
        "cannot_cite_w4_pass_because",
        "fail_closed_behavior",
        "evidence_ref",
        "w4_pass_closure_allowed",
    }
    for index, row in enumerate(rows_list):
        missing_keys = sorted(required_keys - set(row))
        if missing_keys:
            errors.append(f"MISS row {index} missing explicit keys: {missing_keys}")
        for key in ("disposition", "required_new_evidence", "cannot_cite_w4_pass_because", "fail_closed_behavior"):
            if not str(row.get(key) or "").strip():
                errors.append(f"MISS row {row.get('id', index)} has empty {key}")
        if row.get("w4_pass_closure_allowed") is not False:
            errors.append(f"MISS row {row.get('id', index)} does not explicitly forbid W4-pass closure")
        expected = MISS_BY_ID.get(str(row.get("id")))
        if expected is not None:
            expected_dict = expected.as_dict()
            for key in ("emitted", "disposition", "required_new_evidence", "cannot_cite_w4_pass_because", "fail_closed_behavior", "w5_evidence_cells", "w4_pass_closure_allowed"):
                if row.get(key) != expected_dict[key]:
                    errors.append(f"MISS row {row.get('id')} field {key} does not match the authoritative disposition matrix")
        disposition = str(row.get("disposition") or "").lower()
        if "closed by w4" in disposition or "w4 pass closes" in disposition:
            errors.append(f"MISS row {row.get('id', index)} illegally uses W4 pass as closure")
    return errors


def validate_miss_registry() -> list[str]:
    return validate_miss_rows(miss_rows_as_dicts())
