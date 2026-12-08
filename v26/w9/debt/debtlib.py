#!/usr/bin/env python3
"""Reusable offline support for W9 Lane C integration-debt finalization.

Stdlib only. The module consumes Lane A source pins and Lane B registers as
inputs; it never rescans upstream evidence trees and never turns debt questions
into production design answers.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEBT_IDS = ["D1", "D2", "D3", "D4", "D5"]
AUTHORIZATION_BOUNDARY = "spike_only_not_production"
ADDENDUM_HEADING = "## 2026-12-08 W9 finalization addendum"
NON_AUTHORIZATION = (
    "This entry is a question/decision register only. It grants no implementation, "
    "production, owner-gate, release, dependency-installation, or upstream-rerun authority."
)

W5_ADDENDUM_QUESTIONS = [
    {
        "id": "W5-ADD-Q1",
        "statement_original": "handoff/evidence registry 是否 run-scoped immutable 或 append-only；",
        "statement_normalized": "run-scoped immutable versus singleton handoff/evidence registries",
        "related_debt_ids": ["D1", "D4"],
    },
    {
        "id": "W5-ADD-Q2",
        "statement_original": "W4 这种 runtime-produced roster 与 fixture-based corruption variants 在 schema 中如何显式分型；",
        "statement_normalized": "fixture-injected versus runtime-produced evidence typing",
        "related_debt_ids": ["D1", "D2", "D4"],
    },
    {
        "id": "W5-ADD-Q3",
        "statement_original": "`effect_version` 等 identity fields 是否必须在 post-commit observer projection 中自包含；",
        "statement_normalized": "self-contained identity fields in observer projections",
        "related_debt_ids": ["D2"],
    },
    {
        "id": "W5-ADD-Q4",
        "statement_original": "lock-tier evidence status/evidence_ref 的严格 machine schema 是什么。",
        "statement_normalized": "strict lock-tier evidence status/evidence_ref machine schemas",
        "related_debt_ids": ["D1", "D2", "D4"],
    },
]

ORIGINAL_QUESTIONS = {
    "D1": [
        "`pg_cordis` 的 fiber/episode 与 `v24.runs` 是同一身份还是两张表？",
        "effect 的第一写入者是 `advance`，还是 `pg_cordis` 的逆账本写入函数？两者冲突时谁先？",
        "`advance` 是否仍是唯一写口？若不是，新的单权威写入点如何机检（防止旁路）？",
        "组合事务与账本事务是同一个 PG 事务，还是嵌套？",
    ],
    "D2": [
        "`step_receipt` 与 v24 effect receipt 是同一记录的两个视图，还是两条独立记录？",
        "wasm 步在事务内成功、但外层 effect 最终 unknown/abort 时，receipt 如何标记？",
        "审计时以哪一套为准？另一套是派生还是并列？",
        "`output_hash` / `output_commitment_contract`（Z2 裁决）如何与 v24 journal 的既有字段对齐？",
    ],
    "D3": [
        "回调注册的特权通道是什么（`SECURITY DEFINER`？独立扩展？安装期脚本？）；",
        "不可伪造上下文令牌（backend-local）如何传递，SQL 函数名为何不能作为授权凭据；",
        "嵌套调用的 capability 传播与预算收窄，在哪一层强制；",
        "回调失败/超时与 `pgwasm` 防火墙的交互（C3 的错误分类如何穿透回调边界）。",
    ],
    "D4": [
        "L3 是**薄驱动**（model loop + process body 派发 + scheduler）还是**保留硬核**（v25 的三态/fencing/恢复全套）？",
        "若是薄驱动，`owner_epoch` / `fencing` / `deadline` 归 L2 还是 L3？一个 fiber 同时有 wasm 步与 process 步时，谁持有 `owner_epoch`？",
        "`v25/rust` 的复用边界：wire/launcher/registry 可复用，parity 机器不可复用——正式版是否还有 parity 需求？",
        "被 GitHub 大小限制卡住的 `m1-*` 分支与 bundle，正式版如何处置（历史保留 or 只留代码快照）？",
    ],
    "D5": [
        "重写期间 v24 是否继续服务？双写/双读如何避免两套权威？",
        "v24 的 10 张冻结表是沿用还是重设计？沿用时 schema 迁移策略是什么？",
        "验收标准：什么证据能证明正式版「不弱于 v24 + 不弱于 v26 的可行性结论」？",
        "迁移期数据（journal/历史 effect）如何保留可审计性？",
    ],
}

TITLES = {
    "D1": "ledger/composition identity and single write authority",
    "D2": "receipt/effect-journal mapping",
    "D3": "host-import callback registration/context/capability/budget boundary",
    "D4": "L3 host responsibilities and v25 reuse boundary",
    "D5": "migration/coexistence path from v24/v25 to formal version",
}

FORMAL_DECISIONS = {
    "D1": [
        "canonical chain/step/attempt identity",
        "singleton versus run-scoped immutable or append-only evidence registries",
        "the single writer/authority model and its machine-checkable bypass prevention boundary",
    ],
    "D2": [
        "durable receipt schema",
        "observer projection ownership and derivation rules",
        "self-contained identity fields in observer projections",
        "idempotency-key ownership",
        "exact receipt/effect cardinality",
    ],
    "D3": [
        "whether host-mediated composition is sufficient or real guest-visible host imports/callbacks are required",
        "callback registration privilege/channel if real imports or callbacks are required",
        "unforgeable callback context propagation if real imports or callbacks are required",
        "capability propagation and narrowing if real imports or callbacks are required",
        "budget accounting and narrowing if real imports or callbacks are required",
        "reentry and firewall semantics if real imports or callbacks are required",
    ],
    "D4": [
        "ownership of admission",
        "ownership of catalog behavior",
        "ownership of executor lifecycle",
        "ownership of recovery",
        "ownership of evidence retention",
        "ownership of artifact trust",
        "ownership of migration boundaries",
        "the reuse boundary for v25 host/runtime components",
    ],
    "D5": [
        "coexistence of v24/v25 and the formal version",
        "schema migration",
        "artifact migration",
        "evidence compatibility",
        "rollback",
        "operational cutover",
    ],
}

NOT_DECIDED = {
    "D1": [
        "Whether pg_cordis fiber/episode identity and v24.runs identity are unified or separate.",
        "Which component is the first writer of an effect and how conflicts are ordered.",
        "Whether advance remains the only write port or a replacement single-authority write port exists.",
        "Whether composition and ledger writes share one PostgreSQL transaction or use nested/separate transaction structure.",
        "Any production schema, role, permission, artifact-policy, or registry implementation shape.",
    ],
    "D2": [
        "Whether step_receipt and v24 effect receipt are two views of one record or independent records.",
        "How receipts are marked when a wasm step succeeds transactionally but the outer effect becomes unknown or aborts.",
        "Which receipt source is authoritative for audit and whether the other is derived or parallel.",
        "How output_hash/output_commitment_contract align with v24 journal fields.",
        "Durable production receipt schema, observer projection schema, idempotency ownership, or exact cardinality.",
    ],
    "D3": [
        "Whether host-mediated composition is sufficient for the formal version.",
        "Whether real guest-visible host imports or callbacks are required.",
        "Any registration channel, context token format, capability rule, budget rule, reentry rule, or firewall semantics.",
        "Any production host-import implementation or enablement.",
    ],
    "D4": [
        "Whether L3 is a thin driver or retains the v25 hard-core recovery/fencing model.",
        "Which layer owns owner_epoch, fencing, deadlines, admission, catalog, executor lifecycle, recovery, evidence retention, artifact trust, or migration boundaries.",
        "Which v25 host/runtime components, if any, are reused in a formal version.",
        "How historical m1-* branches and bundles are dispositioned.",
    ],
    "D5": [
        "Whether v24 continues serving during rewrite and how dual authority is prevented.",
        "Whether v24 frozen tables are retained or redesigned and what schema migration strategy applies.",
        "What evidence would prove the formal version is not weaker than v24 plus the bounded v26 feasibility conclusions.",
        "How migration-period journal/effect history remains auditable.",
        "Coexistence, artifact migration, evidence compatibility, rollback, or operational cutover mechanics.",
    ],
}

W7_IMPLICATIONS = {
    "D1": [
        "W7 shows host-mediated composition can use pinned body-chain inputs/outputs under scratch authority; this informs, but does not decide, canonical chain/step/attempt identity or write authority."
    ],
    "D2": [
        "W7 proves scratch effect/receipt atomicity for host-mediated chain steps, including exactly-one effect/receipt helper behavior and receipt/envelope replay inside the W7 boundary."
    ],
    "D3": [
        "W7 explicitly uses host-mediated invoke with an empty guest import table; it does not implement guest-visible host imports, callbacks, capability propagation, or guest-host-guest nesting."
    ],
    "D4": [
        "W7 clarifies that scratch host orchestration can mediate chain execution, pin validation, ledger writes, replay, freshness controls, and run-scoped evidence without settling production L3 ownership."
    ],
    "D5": [
        "W7 provides risk evidence about host-mediated composition and evidence packaging only; it provides no migration implementation or operational cutover path.",
    ],
}

W8_IMPLICATIONS = {
    "D1": [
        "W8 shows transaction-boundary authority-first locking, post-lock reread, recovery journaling, and idempotency conflict behavior in scratch PostgreSQL; these are implications for the authority model question, not an answer."
    ],
    "D2": [
        "W8 proves atomic effect/receipt/inverse transaction-boundary behavior, unknown retention, reconcile journals, duplicate/out-of-order replay handling, and no automatic retry of unknown inside the scratch spike model."
    ],
    "D3": [
        "W8 does not advance host-import semantics: it is not an in-backend wasm executor test and does not define guest-visible imports, callbacks, capabilities, or reentry/firewall behavior."
    ],
    "D4": [
        "W8 clarifies scratch host/harness responsibilities for crash injection, read-only export, reconcile, evidence retention, and recovery observation, while leaving production L3 ownership and v25 reuse unresolved."
    ],
    "D5": [
        "W8 provides crash-recovery risk evidence and boundary knowledge but no schema migration, artifact migration, coexistence design, rollback procedure, or operational cutover implementation.",
    ],
}

EVIDENCE_PATHS = {
    "plan": "docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md",
    "debt": "v26/integration-debt.md",
    "w7_readme": "v26/w7/README.md",
    "w7_summary": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json",
    "w7_handoff": "v26/w7/handoff/w7-20261207T190913Z-92515x722662.json",
    "w7_p01": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P01.json",
    "w7_p02": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P02.json",
    "w7_l01": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-L01.json",
    "w7_l02": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-L02.json",
    "w7_pin01": "v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-PIN01.json",
    "w7_review": "docs/reviews/v26-w7-final-review-2026-12-08.md",
    "w8_readme": "v26/w8/README.md",
    "w8_summary": "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json",
    "w8_handoff": "v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json",
    "w8_w02": "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-02.json",
    "w8_w06k0": "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-06-k0.json",
    "w8_w07k3": "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-07-k3.json",
    "w8_w10m1": "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-10-m1.json",
    "w8_review": "docs/reviews/v26-w8-implementation-review-2026-12-08.md",
    "w8_ledger": "docs/reviews/v26-w8-deviation-ledger-2026-12-08.md",
}

EVIDENCE_BY_DEBT = {
    "D1": {
        "w7": ["w7_readme", "w7_summary", "w7_p01", "w7_p02", "w7_pin01"],
        "w8": ["w8_readme", "w8_summary", "w8_w06k0", "w8_w07k3"],
        "context": ["plan", "debt", "w7_review", "w8_review"],
    },
    "D2": {
        "w7": ["w7_readme", "w7_summary", "w7_l01", "w7_l02"],
        "w8": ["w8_readme", "w8_summary", "w8_w10m1", "w8_w06k0", "w8_w07k3"],
        "context": ["plan", "debt", "w7_review", "w8_review"],
    },
    "D3": {
        "w7": ["w7_readme", "w7_summary", "w7_p01", "w7_p02"],
        "w8": ["w8_readme", "w8_summary"],
        "context": ["plan", "debt", "w7_review", "w8_review"],
    },
    "D4": {
        "w7": ["w7_readme", "w7_summary", "w7_handoff"],
        "w8": ["w8_readme", "w8_summary", "w8_handoff"],
        "context": ["plan", "debt", "w7_review", "w8_review"],
    },
    "D5": {
        "w7": ["w7_readme", "w7_summary", "w7_handoff"],
        "w8": ["w8_readme", "w8_summary", "w8_handoff", "w8_ledger"],
        "context": ["plan", "debt", "w7_review", "w8_review"],
    },
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (Path.cwd(), *here.parents):
        if (candidate / "v26").is_dir() and (candidate / "docs").is_dir():
            return candidate
    raise SystemExit("could not locate repository root containing v26/ and docs/")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_lane_a(repo_root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, dict[str, Any]]]:
    base = repo_root / "v26" / "w9" / "inventory" / "generated"
    inventory = load_json(base / "baseline-inventory.json")
    pins_doc = load_json(base / "baseline-source-pins.json")
    pin_by_path = {p["path"]: p for p in pins_doc["pins"]}
    return inventory, pins_doc, pin_by_path


def artifact_ref(pin_by_path: dict[str, dict[str, Any]], key: str, role: str, evidence_class: str = "F_context") -> dict[str, Any]:
    path = EVIDENCE_PATHS[key]
    pin = pin_by_path.get(path)
    if pin is None:
        raise KeyError(f"required Lane A pin absent for {path}")
    return {
        "ref_type": "artifact",
        "ref_id": key,
        "path": path,
        "sha256": pin.get("sha256"),
        "bytes": pin.get("bytes"),
        "availability": pin.get("availability"),
        "protected_input": pin.get("protected_input"),
        "lane_a_evidence_class_hint": pin.get("evidence_class_hint"),
        "evidence_class": evidence_class,
        "role": role,
        "pin_semantics": "lane_a_pre_lane_c_baseline_pin",
    }


def refs_for(pin_by_path: dict[str, dict[str, Any]], keys: list[str], role: str, evidence_class: str = "F_context") -> list[dict[str, Any]]:
    return [artifact_ref(pin_by_path, key, role, evidence_class) for key in keys]


def formal_decision_objects(debt_id: str) -> list[dict[str, Any]]:
    objects = []
    for index, question in enumerate(FORMAL_DECISIONS[debt_id], 1):
        objects.append({
            "id": f"{debt_id}-FVD-{index:02d}",
            "decision_question": question,
            "status": "deferred_to_formal_version",
            "answered_in_v26": False,
            "informed_but_not_answered_by_w7_w8": True,
            "question_register_not_design_answer": True,
            "non_authorization": NON_AUTHORIZATION,
        })
    return objects


def build_debt_delta(repo_root: Path) -> dict[str, Any]:
    inventory, pins_doc, pin_by_path = load_lane_a(repo_root)
    items = []
    for debt_id in DEBT_IDS:
        evidence_keys = EVIDENCE_BY_DEBT[debt_id]
        w7_refs = refs_for(pin_by_path, evidence_keys["w7"], "w7_implication_evidence", "D_corroborating")
        w8_refs = refs_for(pin_by_path, evidence_keys["w8"], "w8_implication_evidence", "A_direct_reviewed")
        context_refs = refs_for(pin_by_path, evidence_keys["context"], "question_or_boundary_source", "F_context")
        items.append({
            "debt_id": debt_id,
            "title": TITLES[debt_id],
            "original_questions_preserved": True,
            "original_questions": [{"index": i, "question": q} for i, q in enumerate(ORIGINAL_QUESTIONS[debt_id], 1)],
            "w7_implications": [
                {"statement": statement, "evidence_refs": w7_refs}
                for statement in W7_IMPLICATIONS[debt_id]
            ],
            "w8_implications": [
                {"statement": statement, "evidence_refs": w8_refs}
                for statement in W8_IMPLICATIONS[debt_id]
            ],
            "formal_version_decisions_required": formal_decision_objects(debt_id),
            "explicitly_not_decided_in_v26": NOT_DECIDED[debt_id],
            "evidence_refs": context_refs + w7_refs + w8_refs,
            "question_register_not_design_answer": True,
            "non_authorization": NON_AUTHORIZATION,
        })
    return {
        "schema_version": "v26-w9-integration-debt-delta-v1",
        "generated_utc": utc_now(),
        "lane": "v26-w9-lane-c",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "artifact_semantics": "machine-readable question/decision register delta only; it is not a production design answer and not run-scoped authoritative W9 evidence",
        "does_not_answer_formal_version_questions": True,
        "lane_a_baselines": [
            {
                "path": "v26/w9/inventory/generated/baseline-inventory.json",
                "sha256": sha256_file(repo_root / "v26" / "w9" / "inventory" / "generated" / "baseline-inventory.json"),
                "bytes": (repo_root / "v26" / "w9" / "inventory" / "generated" / "baseline-inventory.json").stat().st_size,
                "role": "lane_a_inventory_baseline",
            },
            {
                "path": "v26/w9/inventory/generated/baseline-source-pins.json",
                "sha256": sha256_file(repo_root / "v26" / "w9" / "inventory" / "generated" / "baseline-source-pins.json"),
                "bytes": (repo_root / "v26" / "w9" / "inventory" / "generated" / "baseline-source-pins.json").stat().st_size,
                "role": "lane_a_source_pin_baseline",
            },
        ],
        "reference_semantics": "artifact refs use Lane A pre-Lane-C source pins; run-scoped Lane E materialization must recompute and repin exact bytes after the authorized append",
        "debt_items": items,
        "w5_addendum_questions_preserved": [
            {
                **q,
                "preserved": True,
                "informed_but_not_answered_in_v26": True,
                "question_register_not_design_answer": True,
                "non_authorization": NON_AUTHORIZATION,
            }
            for q in W5_ADDENDUM_QUESTIONS
        ],
        "non_authorization": NON_AUTHORIZATION,
    }


def _ref_lines(refs: list[dict[str, Any]]) -> list[str]:
    lines = []
    seen = set()
    for ref in refs:
        key = (ref["path"], ref["sha256"], ref["role"])
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"  - `{ref['path']}` · sha256 `{ref['sha256']}` · role `{ref['role']}`")
    return lines


def build_addendum_text(delta: dict[str, Any]) -> str:
    lines = [
        "",
        "---",
        "",
        ADDENDUM_HEADING,
        "",
        "本节只追加，不改写前文 D1–D5、W4 历史登记或 W5 startup supersession addendum。它仍只是正式版问题/决策登记，不是生产设计答案，不授权实现、生产启用、C1/C4/P0/P1、release、依赖安装或上游重跑。机器可读基线伴生物为 `v26/w9/debt/generated/integration-debt-delta.json`；后续权威 W9 run-scoped artifact 必须由 Lane D/E 按最终证据包重新物化与 pin。",
        "",
    ]
    for item in delta["debt_items"]:
        lines.extend([
            f"### {item['debt_id']} · {item['title']}",
            "",
            "- `original_questions_preserved`: `true`",
            "- Original questions preserved:",
        ])
        for q in item["original_questions"]:
            lines.append(f"  {q['index']}. {q['question']}")
        lines.append("- W7 implications:")
        for implication in item["w7_implications"]:
            lines.append(f"  - {implication['statement']}")
        lines.append("- W8 implications:")
        for implication in item["w8_implications"]:
            lines.append(f"  - {implication['statement']}")
        lines.append("- Formal-version decisions required:")
        for decision in item["formal_version_decisions_required"]:
            lines.append(f"  - `{decision['id']}` — {decision['decision_question']}（仍 deferred to formal version）")
        lines.append("- Explicitly not decided in v26:")
        for statement in item["explicitly_not_decided_in_v26"]:
            lines.append(f"  - {statement}")
        lines.append("- Evidence refs:")
        lines.extend(_ref_lines(item["evidence_refs"]))
        lines.append("")
    lines.extend([
        "### W5 addendum questions preserved",
        "",
    ])
    for question in delta["w5_addendum_questions_preserved"]:
        lines.extend([
            f"- `{question['id']}` — {question['statement_original']} normalized: {question['statement_normalized']}. Informed by subsequent evidence shape, but **not answered in v26**.",
        ])
    lines.extend([
        "",
        "上述 W5 问题与 D1–D5 的全部 formal-version decisions required 均保持未裁决。W9 只记录 W7/W8 对问题边界的影响与证据引用；任何把它们当作已回答设计、生产实现依据或授权的行为都违反本节边界。",
        "",
    ])
    return "\n".join(lines)


def append_addendum_once(repo_root: Path, addendum_text: str) -> dict[str, Any]:
    target = repo_root / "v26" / "integration-debt.md"
    before_bytes = target.read_bytes()
    before_sha = sha256_bytes(before_bytes)
    marker = ADDENDUM_HEADING.encode("utf-8")
    existing_count = before_bytes.count(marker)
    if existing_count > 1:
        raise ValueError("W9 finalization addendum marker is already duplicated")
    if existing_count == 1:
        addition = addendum_text.encode("utf-8")
        if not before_bytes.endswith(addition):
            raise ValueError("W9 finalization addendum marker is present but the exact addendum is not the file suffix")
        pre_addendum_bytes = before_bytes[: -len(addition)]
        before_sha = sha256_bytes(pre_addendum_bytes)
        before_bytes = pre_addendum_bytes
        after_sha = sha256_file(target)
        status = "already_present"
    else:
        addition = addendum_text.encode("utf-8")
        target.write_bytes(before_bytes + addition)
        after_sha = sha256_file(target)
        status = "appended"
    after_bytes = target.read_bytes()
    return {
        "schema_version": "v26-w9-integration-debt-append-result-v1",
        "path": "v26/integration-debt.md",
        "operation": "append_only_w9_finalization_addendum",
        "status": status,
        "idempotence_marker": ADDENDUM_HEADING,
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "before_bytes": len(before_bytes),
        "after_bytes": len(after_bytes),
        "appended_bytes": len(after_bytes) - len(before_bytes),
        "existing_bytes_preserved_byte_identical": after_bytes[: len(before_bytes)] == before_bytes,
        "addendum_occurrences_after": after_bytes.count(marker),
        "non_authorization": NON_AUTHORIZATION,
    }


def validate_debt_delta(delta: dict[str, Any], pin_by_path: dict[str, dict[str, Any]] | None = None) -> list[str]:
    errors: list[str] = []
    if delta.get("schema_version") != "v26-w9-integration-debt-delta-v1":
        errors.append("debt delta schema_version mismatch")
    if delta.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append("debt delta authorization boundary mismatch")
    if not delta.get("does_not_answer_formal_version_questions"):
        errors.append("debt delta does not explicitly refrain from answering formal questions")
    items = delta.get("debt_items")
    if not isinstance(items, list) or [i.get("debt_id") for i in items] != DEBT_IDS:
        errors.append("debt items must be exactly ordered D1-D5")
        items = []
    formal_total = 0
    for item in items:
        debt_id = item.get("debt_id", "<unknown>")
        if item.get("original_questions_preserved") is not True:
            errors.append(f"{debt_id}: original questions marker is not true")
        if not item.get("original_questions"):
            errors.append(f"{debt_id}: original questions missing")
        if not item.get("w7_implications"):
            errors.append(f"{debt_id}: W7 implications missing")
        if not item.get("w8_implications"):
            errors.append(f"{debt_id}: W8 implications missing")
        decisions = item.get("formal_version_decisions_required")
        if not decisions:
            errors.append(f"{debt_id}: formal-version decisions required missing")
            decisions = []
        formal_total += len(decisions)
        for decision in decisions:
            if decision.get("status") != "deferred_to_formal_version" or decision.get("answered_in_v26") is not False:
                errors.append(f"{debt_id}: debt question represented as answered: {decision.get('id')}")
            if not decision.get("question_register_not_design_answer"):
                errors.append(f"{debt_id}: decision lacks question-register marker: {decision.get('id')}")
            for forbidden in ("answer", "design_answer", "production_design", "implementation_instruction"):
                if forbidden in decision and decision[forbidden]:
                    errors.append(f"{debt_id}: decision contains answer-like field {forbidden}: {decision.get('id')}")
            if "no implementation" not in decision.get("non_authorization", "") and "no implementation, production" not in decision.get("non_authorization", ""):
                errors.append(f"{debt_id}: decision lacks explicit non-authorization: {decision.get('id')}")
        if not item.get("explicitly_not_decided_in_v26"):
            errors.append(f"{debt_id}: explicit not-decided statements missing")
        if item.get("production_design_answer"):
            errors.append(f"{debt_id}: production design answer present")
        refs = item.get("evidence_refs") or []
        if not refs:
            errors.append(f"{debt_id}: evidence refs missing")
        for ref in refs:
            if not ref.get("path") or not ref.get("sha256"):
                errors.append(f"{debt_id}: evidence ref lacks path/sha256")
            elif pin_by_path is not None and ref["path"] not in pin_by_path:
                errors.append(f"{debt_id}: evidence ref unresolved in Lane A pins: {ref['path']}")
    questions = delta.get("w5_addendum_questions_preserved") or []
    if len(questions) != 4:
        errors.append("W5 addendum question preservation count must be 4")
    for question in questions:
        if not question.get("preserved") or not question.get("informed_but_not_answered_in_v26"):
            errors.append(f"W5 question not preserved as unanswered: {question.get('id')}")
    if formal_total != 28:
        errors.append(f"formal-version decision count mismatch: expected 28, got {formal_total}")
    return errors


def integration_debt_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-integration-debt-delta-schema-v1",
        "artifact": "integration-debt-delta.json",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "rules": [
            {"id": "W9-DEBT-SCHEMA-001", "rule": "schema_version must be v26-w9-integration-debt-delta-v1"},
            {"id": "W9-DEBT-SCHEMA-002", "rule": "debt_items must be exactly D1 through D5 in order"},
            {"id": "W9-DEBT-SCHEMA-003", "rule": "each item must set original_questions_preserved true and preserve nonempty original question text"},
            {"id": "W9-DEBT-SCHEMA-004", "rule": "each item must contain nonempty W7 and W8 implications"},
            {"id": "W9-DEBT-SCHEMA-005", "rule": "each item must enumerate formal_version_decisions_required with stable IDs"},
            {"id": "W9-DEBT-SCHEMA-006", "rule": "each formal decision must remain deferred_to_formal_version with answered_in_v26 false"},
            {"id": "W9-DEBT-SCHEMA-007", "rule": "each item must explicitly state what is not decided in v26"},
            {"id": "W9-DEBT-SCHEMA-008", "rule": "each item must include exact evidence refs with path, sha256, bytes, role, and Lane A pin semantics"},
            {"id": "W9-DEBT-SCHEMA-009", "rule": "the four W5 addendum questions must be preserved as informed but unanswered"},
            {"id": "W9-DEBT-SCHEMA-010", "rule": "no debt item or formal decision may contain a production design answer or implementation instruction"},
            {"id": "W9-DEBT-SCHEMA-011", "rule": "every item and formal decision must carry explicit non-authorization language"},
        ],
    }
