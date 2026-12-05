#!/usr/bin/env python3
"""v26 W1 文档结构机检。

只检查 docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md 的**结构完备性**：
五节齐全、P1–P5 各有 expected/observed、W2–W8 各有 gate 与四字段向量、
每步 3–5 条必答问题、四态与不授权边界模板存在、§6 四条停止条件映射存在。

它不判断语义正确性，也不证明任何命题成立——W1 gate 的另一半是 owner 评审。

用法（仓库根）：
    python3 v26/w1/check_plan.py
退出码：0 = 结构通过；1 = 有缺项（逐条打印）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PLAN = Path("docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md")


def fail(msg: str, errors: list[str]) -> None:
    errors.append(msg)


def section(text: str, start: str, end: str | None) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    if end is None:
        return text[i:]
    j = text.find(end, i + len(start))
    return text[i:] if j < 0 else text[i:j]


def numbered_items(block: str) -> int:
    return len(re.findall(r"^\d+\.\s", block, flags=re.MULTILINE))


def main() -> int:
    errors: list[str] = []
    if not PLAN.exists():
        print(f"FAIL: 找不到 {PLAN}")
        return 1
    text = PLAN.read_text(encoding="utf-8")

    # 1. 五节齐全
    for n in range(1, 6):
        if not re.search(rf"^## {n}\. ", text, flags=re.MULTILINE):
            fail(f"缺少第 {n} 节", errors)

    # 2. P1–P5 各自成节，且含 expected / observed
    p_sections = {}
    for n in range(1, 6):
        head = f"### 3.{1 + n} P{n} ·"
        block = section(text, head, None)
        if not block:
            fail(f"缺少 P{n} 小节（{head}）", errors)
            continue
        # 截到下一个 ### 3.x
        nxt = re.search(r"^### 3\.\d+ P", block[len(head):], flags=re.MULTILINE)
        if nxt:
            block = block[: len(head) + nxt.start()]
        p_sections[n] = block
        for kw in ("expected", "observed"):
            if kw not in block:
                fail(f"P{n} 缺少 `{kw}` 列/字段", errors)

    # 3. W2–W8：gate + 四字段向量表
    w_block = section(text, "### 3.7", "### 3.8")
    for n in range(2, 9):
        head = f"#### W{n} ·"
        if head not in w_block:
            fail(f"3.7 缺少 {head}", errors)
            continue
    for kw in ("攻击者", "输入", "期望结局", "证据落点"):
        if kw not in w_block:
            fail(f"3.7 向量表缺少字段「{kw}」", errors)
    if w_block.count("**Gate**") < 7:
        fail("3.7 中 gate 声明不足 7 处（W2–W8 各需一处）", errors)

    # 4. 每步 3–5 条必答问题
    q_block = section(text, "### 3.9", "### 3.10")
    for n in range(2, 9):
        head = f"#### W{n}"
        i = q_block.find(head)
        if i < 0:
            fail(f"3.9 缺少 {head} 的必答问题", errors)
            continue
        j = q_block.find("#### W", i + len(head))
        block = q_block[i:] if j < 0 else q_block[i:j]
        cnt = numbered_items(block)
        if not (3 <= cnt <= 5):
            fail(f"3.9 {head} 必答问题数 = {cnt}，应在 3–5", errors)

    # 5. 四态与不授权边界模板
    for kw in ("pass", "fail", "not-applicable", "missing"):
        if kw not in text:
            fail(f"缺少四态词 `{kw}`", errors)
    b_block = section(text, "### 3.10", "## 4.")
    if "本证据不授权" not in b_block:
        fail("3.10 缺少不授权边界模板（应含「本证据不授权」）", errors)

    # 6. §6 四条停止条件映射
    s_block = section(text, "### 3.8", "### 3.9")
    for n in range(1, 5):
        if not re.search(rf"^\| {n}\. ", s_block, flags=re.MULTILINE):
            fail(f"3.8 停止条件表缺少第 {n} 条", errors)

    if errors:
        print(f"FAIL: {PLAN} 结构缺项 {len(errors)} 处")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"PASS: {PLAN} 结构完备（P1–P5、W2–W8、3–5 问、四态、边界模板、§6 四条）")
    print("注意：本检查器只验结构不验语义；gate 闭合以文档状态行与 owner 评审记录为准。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
