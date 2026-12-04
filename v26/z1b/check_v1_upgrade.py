#!/usr/bin/env python3
"""v26-Z1b contract v1 upgrade checks (Z4 wall_clock_deadline semantics slice).

Static machine checks for v26/contracts/schema/logical-schemas-v1.md:

1. v0 snapshot integrity: recompute the v0 composite digest over the five v0
   digest inputs (same algorithm as v26/z1b/run_checks.py) and require the
   historically recorded value. Any drift means a v0 digest input mutated,
   which is a contract event that must not pass silently.
2. Carry-forward fidelity: the five machine-readable blocks shared with v0
   (field inventory, budget context, capability context, typed error,
   envelope outcome) must be deep-equal modulo the version string, and the
   envelope physical encoding must remain pending_z2_decision (Z2 is not part
   of this upgrade).
3. Z4 enforcement semantics: the new json-z1b-wall-clock-enforcement block
   must exactly match the approved semantic marker set.
4. Owner-resolution traceability: the verbatim 2026-12-05 owner resolution
   text must appear in both the v1 contract and the Z4 decision document.
5. v1 digest-input self-consistency plus recomputed v1 composite digest.

This script is deliberately static: physical DDL shape validation is
inherited transitively from the untouched v0 gate (v26/z1b/run_checks.py),
because the v1 inventory is machine-verified to be identical to the v0
inventory modulo version strings and the DDL file itself is pinned by the
v0 composite digest check. Both gates must run; neither replaces the other.

Run from repository root:

    uv run --frozen python v26/z1b/check_v1_upgrade.py

Exit code 0 and final stdout line `RESULT PASS` means pass.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
V0_LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v0.md"
V1_LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v1.md"
DECISION_PATH = ROOT / "v26/designs/epoch-interrupt-decision-v1.md"

# Historically recorded v0 snapshot identity. This value is registered in
# docs/reviews/v26-z1b-core-schema-contract-conformance-matrix-2026-12-04.md
# and reproduced from the working tree on 2026-12-05 before this upgrade.
# It is pinned, not recomputed-and-printed, because the v0 snapshot must
# remain historically intact: any mutation of a v0 digest input is a
# contract event (or evidence of tampering) and must fail closed here.
V0_COMPOSITE_DIGEST_PINNED = "89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2"

V0_DIGEST_INPUTS = [
    "v26/contracts/schema/0001_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v0.md",
    "v26/z1b/run_checks.py",
    "v26/z1b/README.md",
    "v26/toolchain-lock.toml",
]

V1_DIGEST_INPUTS = [
    "v26/contracts/schema/0001_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v1.md",
    "v26/z1b/check_v1_upgrade.py",
    "v26/toolchain-lock.toml",
]

SHARED_BLOCK_MARKERS = [
    "json-z1b-field-inventory",
    "json-z1b-budget-context",
    "json-z1b-capability-context",
    "json-z1b-typed-error",
    "json-z1b-envelope-outcome",
]

ENFORCEMENT_MARKER = "json-z1b-wall-clock-enforcement"

OWNER_RESOLUTION_VERBATIM = (
    "批准 wall_clock_deadline 在普通库内执行中表示 coarse、nondeterministic、best-effort epoch interruption，"
    "且必须保持 fuel mandatory；该语义不是 hard wall-clock guarantee。backend-local epoch ticker 仅批准为 P0 设计方向，"
    "生产启用须通过补证 gate。任何要求 hard wall-clock 的调用不得由库内执行承接，必须拒绝或路由到经独立验收、"
    "能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。"
    "nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。"
)

EXPECTED_ENFORCEMENT: dict[str, Any] = {
    "version": "v1-draft",
    "field": "wall_clock_deadline",
    "upgrade_scope": "z4_epoch_semantics_only",
    "data_shape_changed_from_v0": False,
    "meet_algebra_changed_from_v0": False,
    "applies_to": "ordinary_in_library_execution",
    "enforcement_scope": "continuous_zero_import_guest_execution",
    "enforcement_strength": "coarse_nondeterministic_best_effort_epoch_interruption",
    "deadline_to_tick_conversion": "floor_rounded_epoch_tick_budget",
    "ceil_conversion_forbidden": True,
    "deadline_must_be_finite_timestamptz": True,
    "hard_wall_clock_guarantee": False,
    "hard_upper_bound_exists": False,
    "lateness_upper_bound": "unbounded_scheduling_dependent",
    "fuel_mandatory": True,
    "fuel_is_only_deterministic_in_guest_work_bound": True,
    "epoch_replaces_fuel": False,
    "epoch_coverage_exclusions": ["host_imports", "compile", "instantiation", "serialization", "native_heap"],
    "cancel_observation": "only_after_wasmtime_interruption_point_or_host_boundary",
    "cancel_precedence_over_budget_classification": True,
    "cancel_sqlstate": "57014",
    "cancel_swallowable_as_typed_outcome": False,
    "exhaustion_typed_error": "budget_exhausted",
    "typed_error_enum_changed_from_v0": False,
    "probe_sqlstate_53000_is_production_contract": False,
    "hard_wall_clock_caller_policy": "reject_or_route_to_independently_validated_external_executor",
    "in_library_hard_wall_clock_acceptance": "forbidden",
    "external_executor_requirements": ["independent_validation", "termination_evidence", "fence_evidence", "unknown_outcome_semantics"],
    "external_executor_independently_validated": False,
    "nested_reentry_p0": "closed",
    "in_backend_threaded_worker_fibers_p0": "closed",
    "backend_local_epoch_ticker_approval": "p0_design_direction_only",
    "production_enablement_approved": False,
    "owner_resolution_date": "2026-12-05",
    "source_decision_document": "v26/designs/epoch-interrupt-decision-v1.md",
    "v0_snapshot_composite_digest": V0_COMPOSITE_DIGEST_PINNED,
}

V1_REQUIRED_SENTINELS = [
    "**v1-draft**",
    "不得原地改写本 `v1-draft` 快照",
    "本升版不是生产启用批准",
    "probe-local SQLSTATE `53000`",
    "cancel precedence 必须高于 budget classification",
    "**禁止 ceil**",
    "coarse、nondeterministic、best-effort epoch interruption",
    "不是 hard wall-clock guarantee",
    "fuel mandatory",
    V0_COMPOSITE_DIGEST_PINNED,
]

# The v0 deferral sentence must no longer be present as the live contract
# position in v1 (it was resolved, not carried forward).
V1_FORBIDDEN_SENTINELS = [
    "留待 Z4 epoch 裁决，本节只规定数据形状与 meet 代数。",
    "**v0-draft**（草案，不是冻结",
]

BUDGET_FIELDS = [
    "wall_clock_deadline",
    "fuel_limit",
    "guest_memory_limit",
    "table_limit",
    "host_sql_time_limit",
    "host_sql_row_limit",
    "host_sql_bytes_limit",
    "input_bytes_limit",
    "output_bytes_limit",
    "compile_time_limit",
    "instantiation_time_limit",
    "serialization_bytes_limit",
    "max_nesting_depth",
]

# Exact line-multiset of v0 lines retired (replaced) in v1. The v1 upgrade
# retires exactly these v0 lines and no others: title, signature, digest
# input section, the section-4 deferral paragraph, and the five machine
# block version strings. Every other v0 line must survive in v1 with at
# least its v0 multiplicity. Because the v0 document is digest-pinned, this
# list cannot silently go stale: a wrong entry fails the check loudly.
# Deliberate changes to inherited prose are impossible under this gate by
# design; they require a new contract version, not an in-place v1 edit.
V0_LINES_RETIRED_IN_V1: list[tuple[str, int]] = [
    ('# v26 pgagent_wasm 核心 schema 逻辑合同 `logical-schemas-v0`', 1),
    ('日期：2026-12-04 · 版本签章：**v0-draft**（草案，不是冻结；下游引用按 roadmap §9.3 自动继承草案地位） · 适用计划：`docs/plans/v26-z1b-core-schema-contract-plan-2026-12-03.md` · 物理 DDL：`v26/contracts/schema/0001_pgagent_wasm_catalog.sql` · 地位：机制层最小数据面合同；不定义 fiber/episode/pin 等组合面 schema。', 1),
    ('## 文件头：digest 输入全集', 1),
    ('本草案的 digest 输入全集**恰好**是以下五项的 canonical UTF-8/LF 字节流：', 1),
    ('2. `v26/contracts/schema/logical-schemas-v0.md`', 1),
    ('3. `v26/z1b/run_checks.py`', 1),
    ('4. `v26/z1b/README.md`', 1),
    ('5. `v26/toolchain-lock.toml`', 1),
    ('digest 算法：逐项计算文件字节的 SHA-256，再按上表顺序把 `相对路径 + NUL + 文件 digest 二进制 + LF` 输入复合 SHA-256。`v26/z1b/run_checks.py` 每次实跑时重新计算并打印该草案 digest；因为输入包含本文自身，digest 不内嵌回本文，避免自引用伪冻结。Z2 裁决 envelope 物理编码后，必须按 roadmap §9 走合同升版 PR，不得原地改写本 `v0-draft` 快照。', 1),
    ('pgwasm §5 原文展开的 `budget_context` 实际为 **13 个字段**；plan 文中称「十二字段」是计数不一致。本合同按上游设计稿全集实现，并把该不一致列为协调者复核风险。所有字段逻辑必填；缺省不是无限，而是调用无效。数值帽为 0 表示该类资源无可用量；wall-clock deadline 已过期表示无可用量。`wall_clock_deadline` 的强制强度（尤其 guest 连续执行期间能否硬中断）留待 Z4 epoch 裁决，本节只规定数据形状与 meet 代数。', 1),
    ('  "version": "v0-draft",', 5),
]


class CheckFailure(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def extract_json_block(text: str, marker: str) -> dict[str, Any]:
    pattern = rf"```{re.escape(marker)}\n(.*?)\n```"
    matches = re.findall(pattern, text, flags=re.S)
    require(len(matches) == 1, f"{marker}: expected exactly one machine block, found {len(matches)}")
    try:
        value = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"{marker}: invalid JSON: {exc}") from exc
    require(isinstance(value, dict), f"{marker}: top-level JSON must be an object")
    return value


def composite_digest(inputs: list[str]) -> str:
    composite = hashlib.sha256()
    for rel in inputs:
        path = ROOT / rel
        require(path.is_file(), f"digest input missing: {rel}")
        data = path.read_bytes()
        require(b"\r" not in data, f"{rel}: digest input is not LF-only")
        file_digest = hashlib.sha256(data).digest()
        composite.update(rel.encode("utf-8"))
        composite.update(b"\0")
        composite.update(file_digest)
        composite.update(b"\n")
    return composite.hexdigest()


def without_version(block: dict[str, Any]) -> dict[str, Any]:
    copy = dict(block)
    copy.pop("version", None)
    return copy


def check_v0_snapshot_integrity() -> None:
    actual = composite_digest(V0_DIGEST_INPUTS)
    require(
        actual == V0_COMPOSITE_DIGEST_PINNED,
        "v0 snapshot composite digest drifted: "
        f"expected {V0_COMPOSITE_DIGEST_PINNED}, got {actual}. "
        "A v0 digest input (DDL, logical-schemas-v0.md, run_checks.py, z1b/README.md, "
        "toolchain-lock.toml) mutated; the v0 snapshot must remain historically intact. "
        "This is a contract event and must not pass silently.",
    )


def check_digest_input_listing(v1_text: str) -> None:
    require("### digest 输入全集" in v1_text, "v1 missing digest input section")
    section = v1_text.split("### digest 输入全集", 1)[1].split("## 1.", 1)[0]
    entries = re.findall(r"^\d+\. `([^`]+)`", section, flags=re.M)
    require(entries == V1_DIGEST_INPUTS, f"v1 digest input list mismatch: {entries!r}")


def check_carry_forward(v0_text: str, v1_text: str) -> dict[str, dict[str, Any]]:
    v0_blocks: dict[str, dict[str, Any]] = {}
    v1_blocks: dict[str, dict[str, Any]] = {}
    for marker in SHARED_BLOCK_MARKERS:
        v0_blocks[marker] = extract_json_block(v0_text, marker)
        v1_blocks[marker] = extract_json_block(v1_text, marker)
    for marker in SHARED_BLOCK_MARKERS:
        v0_block = v0_blocks[marker]
        v1_block = v1_blocks[marker]
        require(v0_block.get("version") == "v0-draft", f"{marker}: v0 block version is not v0-draft")
        require(v1_block.get("version") == "v1-draft", f"{marker}: v1 block version is not v1-draft")
        require(
            without_version(v0_block) == without_version(v1_block),
            f"{marker}: carried-forward content diverged between v0 and v1 (modulo version string)",
        )

    budget = v1_blocks["json-z1b-budget-context"]
    require(budget.get("field_count") == 13, "v1 budget_context field_count must remain 13")
    names = [field["name"] for field in budget.get("fields", [])]
    require(names == BUDGET_FIELDS, f"v1 budget_context field list/order drifted: {names!r}")
    require(all(field.get("required") is True for field in budget["fields"]), "v1 budget fields must all remain required")
    require(budget["fields"][0].get("meet") == "earlier", "v1 wall_clock_deadline meet must remain earlier")
    require(all(field.get("meet") == "min" for field in budget["fields"][1:]), "v1 numeric budget fields must keep min meet")
    require(budget["fields"][0].get("type") == "timestamptz", "v1 wall_clock_deadline type must remain timestamptz")

    envelope = v1_blocks["json-z1b-envelope-outcome"]
    require(
        envelope.get("physical_encoding") == "pending_z2_decision",
        "v1 envelope physical encoding must remain pending_z2_decision; Z2 is not part of this upgrade",
    )

    typed_error = v1_blocks["json-z1b-typed-error"]
    values = [item.get("value", "") for item in typed_error.get("enum_values", [])]
    require(len(values) == 7 and len(set(values)) == 7, "v1 typed_error enum must remain exactly seven unique values")
    forbidden = [value for value in values if re.search(r"cancel|fatal|abort", value, flags=re.I)]
    require(not forbidden, f"v1 typed_error enum contains forbidden cancel/fatal/abort values: {forbidden!r}")

    inventory = v1_blocks["json-z1b-field-inventory"]
    require(inventory.get("schema") == "pgagent_wasm", "v1 inventory schema mismatch")
    receipt = {table["name"]: table for table in inventory.get("tables", [])}["step_receipt"]
    require(receipt["primary_key"] == ["execution_id", "attempt"], "v1 receipt primary key drifted")

    return v1_blocks


def check_line_level_carry_forward(v0_text: str, v1_text: str) -> None:
    missing = Counter(v0_text.splitlines()) - Counter(v1_text.splitlines())
    expected = Counter(dict(V0_LINES_RETIRED_IN_V1))
    require(
        missing == expected,
        "line-level carry-forward violation: v0 lines retired in v1 differ from the approved upgrade set.\n"
        f"unexpected_retired={dict(missing - expected)!r}\n"
        f"approved_but_present={dict(expected - missing)!r}\n"
        "Inherited v0 prose must not be edited in place; contract changes require a new version.",
    )


def check_enforcement_block(v1_text: str, typed_error_values: list[str]) -> None:
    block = extract_json_block(v1_text, ENFORCEMENT_MARKER)
    require(block == EXPECTED_ENFORCEMENT, "enforcement block diverged from approved semantic marker set:\n"
            f"expected={json.dumps(EXPECTED_ENFORCEMENT, sort_keys=True, ensure_ascii=False)}\n"
            f"actual={json.dumps(block, sort_keys=True, ensure_ascii=False)}")

    # Semantic cross-checks against the carried-forward typed error enum.
    require(
        block["exhaustion_typed_error"] in typed_error_values,
        "enforcement exhaustion typed error must be a member of the unchanged closed enum",
    )
    require(
        block["cancel_sqlstate"] not in typed_error_values,
        "cancel SQLSTATE must never become a swallowable typed-error enum value",
    )
    require(
        block["hard_wall_clock_guarantee"] is False and block["production_enablement_approved"] is False,
        "enforcement block must keep hard-guarantee and production-enablement explicitly negative",
    )
    require(
        block["fuel_mandatory"] is True and block["epoch_replaces_fuel"] is False,
        "enforcement block must keep fuel mandatory and never replaced by epoch",
    )


def check_owner_resolution_traceability(v1_text: str) -> None:
    require(DECISION_PATH.is_file(), f"missing Z4 decision document {DECISION_PATH}")
    decision_text = DECISION_PATH.read_text(encoding="utf-8")
    require(
        OWNER_RESOLUTION_VERBATIM in decision_text,
        "owner resolution verbatim text not found in Z4 decision document; semantic source drifted",
    )
    require(
        OWNER_RESOLUTION_VERBATIM in v1_text,
        "v1 contract does not quote the owner resolution verbatim",
    )


def check_prose_sentinels(v0_text: str, v1_text: str) -> None:
    for sentinel in V1_REQUIRED_SENTINELS:
        require(sentinel in v1_text, f"v1 missing required semantic sentinel: {sentinel!r}")
    for sentinel in V1_FORBIDDEN_SENTINELS:
        require(sentinel not in v1_text, f"v1 still contains forbidden sentinel: {sentinel!r}")
    # v0 must remain the open-deferral historical snapshot (cross-check of immutability).
    require(
        "留待 Z4 epoch 裁决，本节只规定数据形状与 meet 代数。" in v0_text,
        "v0 no longer contains its original deferral sentence; v0 content drifted at semantic level",
    )
    require("**v0-draft**" in v0_text, "v0 lost its v0-draft signature marker")


def main() -> int:
    try:
        require(V0_LOGICAL_PATH.is_file(), f"missing {V0_LOGICAL_PATH}")
        require(V1_LOGICAL_PATH.is_file(), f"missing {V1_LOGICAL_PATH}")
        v0_text = V0_LOGICAL_PATH.read_text(encoding="utf-8")
        v1_text = V1_LOGICAL_PATH.read_text(encoding="utf-8")
        require(v0_text != v1_text, "v1 document is byte-identical to v0; upgrade content missing")

        check_v0_snapshot_integrity()
        print("CHECK v0_snapshot_integrity ok pinned=" + V0_COMPOSITE_DIGEST_PINNED)

        check_digest_input_listing(v1_text)
        print(f"CHECK v1_digest_input_listing ok count={len(V1_DIGEST_INPUTS)}")

        v1_blocks = check_carry_forward(v0_text, v1_text)
        print(f"CHECK carry_forward_fidelity ok blocks={len(SHARED_BLOCK_MARKERS)}")

        check_line_level_carry_forward(v0_text, v1_text)
        print(f"CHECK line_level_carry_forward ok retired_lines={sum(dict(V0_LINES_RETIRED_IN_V1).values())}")

        typed_values = [item["value"] for item in v1_blocks["json-z1b-typed-error"]["enum_values"]]
        check_enforcement_block(v1_text, typed_values)
        print("CHECK z4_enforcement_semantics ok")

        check_owner_resolution_traceability(v1_text)
        print("CHECK owner_resolution_traceability ok")

        check_prose_sentinels(v0_text, v1_text)
        print("CHECK prose_sentinels ok")

        digest = composite_digest(V1_DIGEST_INPUTS)
        print(f"CHECK v1_digest_inputs ok count={len(V1_DIGEST_INPUTS)}")
        print(f"V1_CONTRACT_DIGEST {digest}")
        print("RESULT PASS")
        return 0
    except CheckFailure as exc:
        print(f"RESULT FAIL {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
