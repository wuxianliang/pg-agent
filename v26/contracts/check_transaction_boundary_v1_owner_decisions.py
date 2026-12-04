#!/usr/bin/env python3
"""Structural checks for the Z5 Q-new owner-decision addendum.

This is deliberately a document-structure checker, not a semantic proof.  It checks
that the frozen v0 transaction-boundary draft is preserved, that the canonical
Q-new ledger records the 2026-12-05 owner-delegated Oracle adjudication, and that
the addendum carries the conservative clauses required by that adjudication.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "transaction-boundary-v1.md"
QNEW = ROOT / "transaction-boundary-v1-q-new.md"
ADDENDUM = ROOT / "transaction-boundary-v1-owner-decisions-2026-12-05.md"
README = ROOT / "README.md"
EXPECTED_BASE_DIGEST = "7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02"
ADDENDUM_NAME = ADDENDUM.name

errors: list[str] = []


def fail(msg: str) -> None:
    errors.append(msg)


def check(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


def read(path: Path) -> str:
    if not path.exists():
        fail(f"missing file: {path.name}")
        return ""
    return path.read_text(encoding="utf-8")


def md_row_cells(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        return []
    return [c.strip() for c in stripped[1:-1].split("|")]


def base_digest(text: str) -> str:
    # The v0 file header defines its self-digest input as the canonical UTF-8/LF
    # byte stream with the self-referential "本合同正文" table row removed.
    lines = text.splitlines(keepends=True)
    filtered = [ln for ln in lines if not ln.startswith("| 本合同正文 |")]
    return hashlib.sha256("".join(filtered).encode("utf-8")).hexdigest()


def owner_rows(qnew: str) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in qnew.splitlines():
        cells = md_row_cells(line)
        if len(cells) == 7 and re.fullmatch(r"`?Q-new-Z5-\d+`?", cells[0]):
            rows[cells[0].strip("`")] = cells
    return rows


def main() -> int:
    base = read(BASE)
    qnew = read(QNEW)
    addendum = read(ADDENDUM)
    readme = read(README)
    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return 1

    # Frozen v0 baseline is preserved exactly according to its own digest rule.
    check("版本签章：**v0-draft**" in base, "base contract: v0-draft seal missing")
    check(base_digest(base) == EXPECTED_BASE_DIGEST, "base contract: v0 frozen digest changed or canonical encoding mismatch")
    check(EXPECTED_BASE_DIGEST in addendum, "addendum: does not pin the v0 base digest")

    # Addendum versioning/provenance is explicit and does not overclaim final merge.
    for needle in (
        "版本签章：**v1-owner-decision-addendum**",
        "升版原因：owner-delegated Oracle adjudication of `Q-new-Z5-1..8`",
        "owner-delegated Oracle technical adjudication",
        "partial",
        "最初一条详细 lane 已失败",
        "不是双 lane unanimous consensus",
        "End of Oracle group: 2 lanes above.",
        "prompt-exports/oracle-chat-2026-12-05-021933-new-chat-59f5ad-6b2c.md",
        "不是完整 merged v1 contract",
        "不是 roadmap §9 已完成的最终冻结",
    ):
        check(needle in addendum, f"addendum: missing provenance/version phrase: {needle}")

    # Canonical ledger: all eight items are owner-decided, dated, and point to this addendum.
    rows = owner_rows(qnew)
    expected_qids = [f"Q-new-Z5-{i}" for i in range(1, 9)]
    for qid in expected_qids:
        check(qid in rows, f"q-new: missing owner table row for {qid}")
        if qid not in rows:
            continue
        cells = rows[qid]
        check(len(cells) == 7, f"q-new: owner row for {qid} does not have 7 cells")
        if len(cells) == 7:
            check(cells[1] == "owner-decided", f"q-new: {qid} status is {cells[1]!r}, not owner-decided")
            check(cells[5] == "2026-12-05", f"q-new: {qid} decision date is not 2026-12-05")
            check(ADDENDUM_NAME in cells[6], f"q-new: {qid} landing position does not name {ADDENDUM_NAME}")
            check(f"OD-Z5-{qid[-1]}" in cells[6], f"q-new: {qid} landing position lacks OD clause reference")
            check(cells[4] != "待裁决" and len(cells[4]) > 20, f"q-new: {qid} owner summary missing/too thin")
    check("单详细 lane 的 partial Oracle evidence" in qnew, "q-new: partial-lane provenance limitation missing")
    check("最初一条详细 lane 已失败" in qnew, "q-new: failed initial detailed-lane provenance missing")
    check("不是双 lane 一致共识" in qnew, "q-new: non-unanimous provenance missing")
    check("完整 v1 合同合并、roadmap §9 升版登记和受影响 plan 标注仍属后续债务" in qnew, "q-new: residual merge/roadmap debt missing")

    # OD sections and clause subnumbering are present and continuous.
    expected_counts = {1: 4, 2: 5, 3: 4, 4: 2, 5: 5, 6: 4, 7: 4, 8: 4}
    for qnum, count in expected_counts.items():
        check(len(re.findall(rf"^## \d+\. OD-Z5-{qnum}：", addendum, re.M)) == 1, f"addendum: expected exactly one OD-Z5-{qnum} section")
        found = sorted(int(x) for x in re.findall(rf"\*\*OD-Z5-{qnum}\.(\d+)\*\*", addendum))
        check(found == list(range(1, count + 1)), f"addendum: OD-Z5-{qnum} clause numbering mismatch: {found}")

    for prefix, count in (("OD-VER", 5), ("OD-GEN", 4)):
        found = sorted(int(x) for x in re.findall(rf"\*\*{prefix}-(\d+)\*\*", addendum))
        check(found == list(range(1, count + 1)), f"addendum: {prefix} numbering mismatch: {found}")

    # Supersession map and source concordance enumerate all eight Q-new items exactly once in their tables.
    sup_rows = [ln for ln in addendum.splitlines() if ln.startswith("| Q-new-Z5-")]
    check(len(sup_rows) >= 16, f"addendum: expected supersession and concordance rows for all Q-new items, got {len(sup_rows)}")
    for qid in expected_qids:
        check(sum(1 for ln in sup_rows if ln.startswith(f"| {qid} |")) == 2, f"addendum: {qid} must appear once in supersession map and once in concordance")

    # Every TB reference in the addendum exists in the v0 base contract.
    base_tbs = set(re.findall(r"\*\*(TB\d+\.\d+)\*\*", base))
    add_tbs = set(re.findall(r"TB\d+\.\d+", addendum))
    missing_tbs = sorted(add_tbs - base_tbs)
    check(not missing_tbs, f"addendum: references TB clauses absent from v0 base: {missing_tbs}")

    # Conservative decision content required by the owner-delegated adjudication.
    conservative_needles = (
        "禁止静默跳过",
        "禁止自动重试同一 inverse",
        "unknown` 永不自动重试",
        "缺失证据本身永远不证明",
        "普通观察",
        "观测域隔离是逐逆提交 refinement 的启用门槛",
        "普通 SQL、其他 episode",
        "受信 host/pump",
        "普通任意 SQL caller",
        "每个顶层事务至多一个逻辑根入口",
        "仅超时、仅本地无响应",
        "本地 fence 只封堵迟到 settle",
        "窗口外查无 row",
        "保持 `unknown`",
        "最终 close 必须把 Recovery exactness 降级",
        "对端条件执行的可验证证据",
        "复核 PG ownership",
        "不得自动新派、自动重试、自动跳过或自动降级",
        "degraded terminal",
        "target 翻回时复用落点",
        "不开放 transition 空隙内的新普通步准入",
    )
    for needle in conservative_needles:
        check(needle in addendum, f"addendum: missing conservative decision text: {needle}")

    # The addendum must be explicit about what is still owed rather than pretending full closure.
    for needle in (
        "完整合同合并前",
        "仍欠：把 OD 条款完整合并进新的合同正文与 walkthrough",
        "不证明观测域隔离在物理 schema/执行器中可实施",
        "不定义 retention window 的具体时长",
        "不改变 Z1b schema、Z2 envelope、roadmap 或 risk register",
        "不是语义证明",
    ):
        check(needle in addendum, f"addendum: residual-debt statement missing: {needle}")

    # Logical-symbol discipline: no schema-qualified physical references in the new artifact.
    physical_pattern = re.compile(r"\b(?:pg_cordis|pgagent_wasm|v24|v25|public)\.[A-Za-z_]")
    match = physical_pattern.search(addendum)
    check(match is None, f"addendum: physical schema-qualified dependency found: {match.group(0) if match else ''}")

    # Evidence index mentions both new artifacts.
    for needle in (ADDENDUM_NAME, "check_transaction_boundary_v1_owner_decisions.py"):
        check(needle in readme, f"README: missing evidence index entry for {needle}")

    if errors:
        print("transaction-boundary-v1 owner-decision structural check FAILED")
        for e in errors:
            print(f"ERROR: {e}")
        return 1

    print("transaction-boundary-v1 owner-decision structural check OK")
    print(f"checked: v0 digest preserved, {len(expected_qids)} owner-decided Q-new rows, {sum(expected_counts.values())} OD decision clauses")
    return 0


if __name__ == "__main__":
    sys.exit(main())
