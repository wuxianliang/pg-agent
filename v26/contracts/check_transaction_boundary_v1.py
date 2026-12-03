#!/usr/bin/env python3
"""Structural checks for v26/contracts/transaction-boundary-v1.md.

This is deliberately a document-structure checker, not a semantic proof.  It makes
the Z5 walkthrough reviewable by machine-checking the shapes that the plan says
must not be left to prose.
"""

from __future__ import annotations

import re
import sys
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONTRACT = ROOT / "transaction-boundary-v1.md"
WALK = ROOT / "transaction-boundary-v1-walkthrough.md"
QNEW = ROOT / "transaction-boundary-v1-q-new.md"
README = ROOT / "README.md"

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


def table_lines_after(text: str, start_marker: str) -> list[str]:
    pos = text.find(start_marker)
    if pos < 0:
        return []
    lines = text[pos:].splitlines()
    out: list[str] = []
    for line in lines:
        if line.strip().startswith("|"):
            out.append(line.strip())
        elif out:
            break
    return out


def validate_sql_blocks(text: str, owner: str) -> None:
    blocks = re.findall(r'<SQL id="([^"]+)">\s*(.*?)</SQL>', text, re.S)
    check(bool(blocks), f"{owner}: no SQL pseudo blocks found")
    seen: set[str] = set()
    for sql_id, body in blocks:
        if sql_id in seen:
            fail(f"{owner}: duplicate SQL id {sql_id}")
        seen.add(sql_id)
        fields: dict[str, tuple[int, str]] = {}
        for line in body.strip().splitlines():
            m = re.match(r"^(table|lock|isolation|where):\s*(.*\S)\s*$", line.strip())
            if m:
                fields[m.group(1)] = (line.find(m.group(1)), m.group(2).strip())
        for key in ("table", "lock", "isolation", "where"):
            check(key in fields and bool(fields.get(key, (0, ""))[1]), f"{owner}: SQL block {sql_id} missing nonempty {key}")
        if all(k in fields for k in ("table", "lock", "isolation", "where")):
            ordered = [body.find(f"{k}:") for k in ("table", "lock", "isolation", "where")]
            check(ordered == sorted(ordered), f"{owner}: SQL block {sql_id} fields are not in table/lock/isolation/where order")


def parse_w4_blocks(text: str, owner: str) -> dict[str, tuple[tuple[str, ...], tuple[str, ...], frozenset[tuple[str, str, str]]]]:
    parsed: dict[str, tuple[tuple[str, ...], tuple[str, ...], frozenset[tuple[str, str, str]]]] = {}
    for domain, tag in (("Cordis", "W4-CORDIS-COVERAGE"), ("CAD", "W4-CAD-COVERAGE")):
        pat = rf'<{tag} readers="([^"]+)" states="([^"]+)">\s*(.*?)</{tag}>'
        matches = re.findall(pat, text, re.S)
        check(len(matches) == 1, f"{owner}: expected exactly one {tag} block, got {len(matches)}")
        for readers_s, states_s, body in matches:
            readers = tuple(x.strip() for x in readers_s.split(",") if x.strip())
            states = tuple(x.strip() for x in states_s.split(",") if x.strip())
            expected = set(product(readers, states))
            positions = set()
            leaves: set[tuple[str, str, str]] = set()
            for line in body.splitlines():
                m = re.match(r"\s*leaf:\s*(\S+)\s*×\s*(\S+)\s*->\s*(.+?)\s*$", line)
                if m:
                    position = (m.group(1), m.group(2))
                    if position in positions:
                        fail(f"{owner}: duplicate {domain} leaf {position}")
                    positions.add(position)
                    check(bool(m.group(3)), f"{owner}: empty output at {domain} leaf {position}")
                    leaves.add((m.group(1), m.group(2), m.group(3).strip()))
            missing = expected - positions
            extra = positions - expected
            check(not missing, f"{owner}: {domain} decision tree missing leaves: {sorted(missing)}")
            check(not extra, f"{owner}: {domain} decision tree has leaves outside input cartesian product: {sorted(extra)}")
            parsed[domain] = (readers, states, frozenset(leaves))
    return parsed


def validate_w4_blocks(text: str, owner: str) -> dict[str, tuple[tuple[str, ...], tuple[str, ...], frozenset[tuple[str, str, str]]]]:
    return parse_w4_blocks(text, owner)


def main() -> int:
    contract = read(CONTRACT)
    walk = read(WALK)
    qnew = read(QNEW)
    readme = read(README)
    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return 1

    # Draft seal and digest inputs.
    check("版本签章：**v0-draft**" in contract, "contract: missing v0-draft seal")
    for needed in (
        "docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md",
        "v26/designs/pgwasm-1.0-engine-2026-12-03.md",
        "v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md",
        "prompt-exports/oracle-plan-2026-12-03-231601-new-chat-514bd0-0546.md",
        "arXiv:2608.25512v1",
    ):
        check(needed in contract, f"contract: digest input set missing {needed}")

    # Five required chapters.
    for i, title in enumerate(("事务树 BNF", "九规则事务包络表", "三态行为表", "UNKNOWN 重试身份", "MVCC-pin 语义映射表"), 1):
        check(f"# 第 {i} 章 {title}" in contract, f"contract: missing chapter {i} {title}")

    # Nine base rules plus explicitly separated L-Raise extension.
    rules = ["O-Insert", "O-Retire", "O-Remove", "L-Begin", "L-Iter", "L-Finish", "L-Divert", "L-Leave", "L-Unload"]
    for rule in rules:
        rows = [ln for ln in contract.splitlines() if re.match(rf"^\|\s*{re.escape(rule)}\s*\|", ln)]
        check(len(rows) == 1, f"contract: expected one transaction-envelope row for {rule}, got {len(rows)}")
        if rows:
            cells = md_row_cells(rows[0])
            check(len(cells) == 7 and all(cells), f"contract: rule row {rule} has blank or wrong cell count")
            check(bool(re.search(r"arXiv|r2 §|N-Z5|Q-new", cells[-1])), f"contract: rule row {rule} lacks precise source/new-ruling cell")
    raise_rows = [ln for ln in contract.splitlines() if ln.startswith("| L-Raise")]
    check(len(raise_rows) == 1 and "扩展" in raise_rows[0], "contract: L-Raise must appear exactly once as a separate extension row")

    # Normative TB clauses carry exact source or new-ruling annotations.
    tb_lines = [ln for ln in contract.splitlines() if re.search(r"\*\*TB\d+\.\d+\*\*", ln)]
    check(len(tb_lines) >= 20, f"contract: suspiciously few TB clauses ({len(tb_lines)})")
    for ln in tb_lines:
        check(("【来源：" in ln) or ("【新增裁决：" in ln), f"contract: TB clause lacks source/new-ruling annotation: {ln[:100]}")

    # Three-state matrix has no empty cells.
    tri = table_lines_after(contract, "| 三态 \\ 事实 |")
    check(len(tri) >= 5, "contract: three-state matrix not found or too short")
    if tri:
        header = md_row_cells(tri[0])
        required_cols = ["三态 \\ 事实", "effect 行", "逆条目", "逆消费标记", "receipt", "intent", "pin", "generation/progress 推进"]
        check(header == required_cols, f"contract: three-state matrix header mismatch: {header}")
        data_rows = [ln for ln in tri[2:] if ln.startswith("|")]
        check(len(data_rows) == 3, f"contract: expected 3 rows in three-state matrix, got {len(data_rows)}")
        for ln in data_rows:
            cells = md_row_cells(ln)
            check(len(cells) == len(required_cols) and all(cells), f"contract: blank cell in three-state matrix row: {ln[:100]}")

    # Five outcomes each have a terminal-state row.
    outcomes = ["succeeded", "not_sent", "attempt_failed", "aborted", "unknown"]
    for outcome in outcomes:
        rows = [ln for ln in contract.splitlines() if ln.startswith(f"| {outcome} |")]
        check(len(rows) == 1, f"contract: expected one terminal row for outcome {outcome}, got {len(rows)}")
        if rows:
            cells = md_row_cells(rows[0])
            check(len(cells) == 5 and all(cells), f"contract: outcome row {outcome} has blank or wrong cell count")

    # Four walkthrough interleaving tables have the required columns and rows.
    expected_header = ["初始已提交状态", "两个事务/调用方的动作交错", "故障切点", "允许的观察结果", "禁止的观察结果", "重试身份", "合同条款引用"]
    for scene in ("W1", "W2", "W3", "W4"):
        pos = walk.find(f"## {scene}：")
        check(pos >= 0, f"walkthrough: missing scene {scene}")
        if pos < 0:
            continue
        next_pos = walk.find("\n---\n\n## W", pos + 1)
        section = walk[pos: next_pos if next_pos >= 0 else len(walk)]
        lines = section.splitlines()
        header_index = next((i for i, ln in enumerate(lines) if md_row_cells(ln) == expected_header), None)
        check(header_index is not None, f"walkthrough {scene}: interleaving table header missing/mismatched")
        if header_index is not None:
            rows = []
            for ln in lines[header_index + 2:]:
                if not ln.strip().startswith("|"):
                    break
                rows.append(ln)
            min_rows = 4 if scene == "W4" else 3
            check(len(rows) >= min_rows, f"walkthrough {scene}: expected at least {min_rows} interleaving rows, got {len(rows)}")
            for ln in rows:
                cells = md_row_cells(ln)
                check(len(cells) == len(expected_header) and all(cells), f"walkthrough {scene}: blank cell in interleaving row")
                if len(cells) == len(expected_header):
                    check(bool(re.search(r"TB\d+\.\d+", cells[4])), f"walkthrough {scene}: forbidden observation lacks TB clause reference: {cells[4][:80]}")
                    check(bool(re.search(r"TB\d+\.\d+", cells[6])), f"walkthrough {scene}: clause-reference column lacks TB clause: {cells[6][:80]}")

    # SQL pseudo blocks in both documents have table/lock/isolation/WHERE.
    validate_sql_blocks(contract, "contract")
    validate_sql_blocks(walk, "walkthrough")

    # W2 boundary positions: concrete n=3 and symbolic n+1 coverage.
    for point in ("P0", "P1", "P2", "P3"):
        check(bool(re.search(rf"^\| {point} \|", walk, re.M)), f"walkthrough: missing concrete crash boundary {point}")
    coverage = re.search(r"<INVERSE-RESUME-COVERAGE[^>]*>\s*(.*?)</INVERSE-RESUME-COVERAGE>", walk, re.S)
    check(coverage is not None, "walkthrough: missing symbolic inverse resume coverage block")
    if coverage:
        body = coverage.group(1)
        for needle in ("P0", "Pk", "Pn", "CONSUME(x1)", "CONSUME(x[k+1])", "CLOSE_OR_CONFIRM_L_UNLOAD"):
            check(needle in body, f"walkthrough: inverse coverage missing {needle}")
    check("n+1" in walk and "提交成功但应答丢失" in walk, "walkthrough: W2 must explicitly cover n+1 positions and commit-success/lost-response")

    # W4 decision trees cover the full input cartesian product in both normative contract and evidence,
    # and the evidence copy must not diverge from the normative tree.
    contract_w4 = validate_w4_blocks(contract, "contract")
    walk_w4 = validate_w4_blocks(walk, "walkthrough")
    for domain in ("Cordis", "CAD"):
        if domain in contract_w4 and domain in walk_w4:
            check(contract_w4[domain] == walk_w4[domain], f"walkthrough: {domain} W4 decision tree diverges from contract")

    # New rulings are continuous, indexed, and actually used; round-2 seal/admission invariants are explicit.
    ruling_rows = re.findall(r"^\| (N-Z5-(\d+)) \|", contract, re.M)
    ruling_ids = [x[0] for x in ruling_rows]
    ruling_nums = sorted(int(x[1]) for x in ruling_rows)
    check(ruling_nums == list(range(1, len(ruling_nums) + 1)) and ruling_nums, f"contract: N-Z5 numbering not continuous from 1: {ruling_nums}")
    check(len(ruling_ids) == len(set(ruling_ids)), "contract: duplicate N-Z5 ruling id")
    cited_rulings = set(re.findall(r"N-Z5-\d+", contract))
    check(cited_rulings == set(ruling_ids), f"contract: N-Z5 citations/index mismatch: cited-not-indexed={sorted(cited_rulings-set(ruling_ids))}, indexed-not-cited={sorted(set(ruling_ids)-cited_rulings)}")
    for needle in ("inverse_intake_sealed", "FOR SHARE", "resolution_drift_pending", "retire-requested-active"):
        check(needle in contract, f"contract: missing round-2 invariant term {needle}")
        check(needle in walk, f"walkthrough: missing round-2 invariant term {needle}")

    # Process/compensation spans must expose the crash-relevant control boundaries.
    for needle in (
        "ProcessControlTx", "CompensationIntentTx", "CompensationControlTx", "CompensationSettleTx",
        "CompensationSpan", "RECONCILE_COMPENSATION", "BLOCKED_COMPENSATION_DEBT",
    ):
        check(needle in contract, f"contract: missing process/compensation boundary term {needle}")
    for needle in ("DISPATCHED 已 COMMIT", "crash 在 DISPATCHED COMMIT 前", "compensation settle 提交成功但应答丢失"):
        check(needle in walk, f"walkthrough: W2 missing external compensation crash evidence: {needle}")

    # Logical schema-demand register is continuous.
    sd_rows = re.findall(r"^\| (SD-Z5-(\d+)) \|", contract, re.M)
    sd_nums = sorted(int(x[1]) for x in sd_rows)
    check(sd_nums == list(range(1, len(sd_nums) + 1)) and sd_nums, f"contract: SD-Z5 numbering not continuous from 1: {sd_nums}")
    check(len(sd_rows) == len({x[0] for x in sd_rows}), "contract: duplicate SD-Z5 schema-demand id")

    # W1 receipt disappearance and W3 inverse_failed persistence are explicit.
    check("诊断 receipt 也消失" in walk, "walkthrough: W1 outer-abort receipt disappearance is not explicit")
    check("inverse_failed" in walk and "边界外持久化" in walk, "walkthrough: W3 inverse_failed durable failure-commit is not explicit")

    # Q-new numbering is continuous and mirrored in the contract index.
    q_rows = re.findall(r"^\| (Q-new-Z5-(\d+)) \|", qnew, re.M)
    q_ids = [x[0] for x in q_rows]
    q_nums = sorted(int(x[1]) for x in q_rows)
    check(q_nums == list(range(1, len(q_nums) + 1)) and q_nums, f"q-new: numbering not continuous from 1: {q_nums}")
    check(len(q_ids) == len(set(q_ids)), "q-new: duplicate question id")
    for qid in q_ids:
        check(qid in contract, f"contract: Q-new index missing {qid}")
    check("倾向答案" in qnew and "理由" in qnew, "q-new: table must include倾向答案 and理由 columns")

    # Logical-symbol discipline: no schema-qualified physical references.
    physical_pattern = re.compile(r"\b(?:pg_cordis|pgagent_wasm|v24|v25|public)\.[A-Za-z_]")
    for name, text in (("contract", contract), ("walkthrough", walk), ("q-new", qnew)):
        match = physical_pattern.search(text)
        check(match is None, f"{name}: physical schema-qualified dependency found: {match.group(0) if match else ''}")

    # Evidence index exists and points at the three deliverables plus checker.
    for needle in ("transaction-boundary-v1.md", "transaction-boundary-v1-walkthrough.md", "transaction-boundary-v1-q-new.md", "check_transaction_boundary_v1.py"):
        check(needle in readme, f"README: missing evidence index entry for {needle}")

    if errors:
        print("transaction-boundary-v1 structural check FAILED")
        for e in errors:
            print(f"ERROR: {e}")
        return 1

    print("transaction-boundary-v1 structural check OK")
    print(f"checked: {len(rules)} base rules + L-Raise, {len(tb_lines)} TB clauses, {len(q_ids)} Q-new items")
    return 0


if __name__ == "__main__":
    sys.exit(main())
