# Investigation: V29 对 V24–V27 基础资产的可复用性与 G1 阻塞约定

日期：2026-12-13
性质：只读调查；不修改实现代码，不提交。

## Summary

待调查完成后填写。

## Symptoms

- V29 被定位为在 V24/V25/V26/V27 基础上的重写，但当前 G1 计划/切片把早期版本资产主要当作只读参考或语义输入，未形成系统化 port/reuse 路径。
- G1 文件边界、migration 编排、closed-vector 语义、验收命令和若干禁止事项被写死在计划、README、runner 与测试工件中，可能与后续 G2–G8 开发不匹配。
- 需要区分：哪些约束是 G0/G1 正确性所必需，哪些只是 G1 执行便利或阶段性边界，后续应修订、隔离或废除。

## Background / Prior Research

### Git archaeology: V29 G1 硬约束的引入与演化（explore agent，已复核其报告但尚未逐条复核 file:line）

- 约束文件均已在 HEAD 提交且当前干净；不是未提交草稿。当前 HEAD：`68157d2`（报告时）。
- `b31d5fc`（2026-12-12 02:45，v29: add owner-approved G0 reference freeze）：引入上层设计/freeze 边界，包括设计 §13.3 的 G1 不得修改 `v24/**`–`v28/**`、§10.4 的唯一 orchestrator/ledger/固定 0001→0006 顺序。
- `b8561ca`（2026-12-12 23:06，v29: add G1 implementation and execution plans）：一次性成文 G1 硬约束；两份计划此后未再修改。包含 G1 只应用 0001–0005、0006 deferred、唯一 `v29/migrations.py`、禁止 vendor `v25/**`、禁止 production V25 adapter、固定 SQL homes、`vectors.pass=0/checks_recorded` 初始口径。
- `86b3521`：新增 G1 skeleton runner 与 README，README 初版采用 `vectors.pass=0` / `vector_execution:not_run` / `checks_recorded`。
- `65e4b5a`：ACL repair plan 将 freeze §4 closed vectors 收窄到 5 个 ID，提出 `vectors.pass=5`/`closed_vectors_pass` 条件，并重申 version 6 deferred、不得发明 version 7。
- `e0c551f`：manifest 中 5 条改为 `executable:true` 并指定 runner；`61837ae` 新增 `v29/g1_vector_runner.py` 执行证据。
- `0da92b0`：README 正式翻转为 `vectors.pass=5` / `vector_execution=closed_set_executed` / `closed_vectors_pass`；这是 vector 口径的关键语义演化。
- `dcbc08b` 与 `68157d2`：记录 review/conformance 与 owner signoff。

复核命令（来自 explore 报告）：`git log --format='%h %ad %s' --date=iso -- docs/plans/v29-g1-implementation-plan-2026-12-12.md docs/plans/v29-g1-execution-slices-2026-12-12.md v29/README.md`；`git show b8561ca --stat`；`git show 0da92b0 -- v29/README.md`；`git show e0c551f -- docs/reviews/v29-g0-reference-freeze.md docs/designs/v29-g0/vectors/manifest.json`。

## Investigator Findings

待 pair investigator 补充。

## Investigation Log

### Phase 1 - 初步分诊

**Hypothesis:** H1：V24–V27 中存在可直接移植或改造的高价值资产（端口、运行时状态机、向量、harness、SQL/迁移纪律），但 G1 没有把它们转换为明确的复用接口。
**Findings:** 初步文件映射显示 V24 有 cordis/host/SQL 内核，V25 有 Rust core/owner/harness/vectors，V26 有 contracts/designs/integration evidence，V27 有 session/runtime/provider adapter；`docs/reviews/v29-reference-asset-map.md` 已列出参考资产，但要求 port/requalify/retire 决策。
**Evidence:** `docs/reviews/v29-reference-asset-map.md`; `docs/investigations/v24-v27-boundary-code-audit-2026-12-08.md`; `v24/**`; `v25/**`; `v26/**`; `v27/**`; `v29/**`
**Conclusion:** 待验证。

**Hypothesis:** H2：G1 的主要阻塞不是缺少设计，而是计划/切片/README/runner/tests 把冻结验收边界误当成长期架构边界，例如禁止修改 v24–v28、禁止 vendor、禁止生产 V25 adapter、唯一 orchestrator、固定 SQL homes、固定 aggregate/vector 口径。
**Findings:** `docs/plans/v29-g1-execution-slices-2026-12-12.md` 明确列出 HC-2/HC-3/HC-5/HC-7 等硬约束；`v29/README.md` 固定 closed-vector candidate 语义和验收命令。
**Evidence:** `docs/plans/v29-g1-implementation-plan-2026-12-12.md`; `docs/plans/v29-g1-execution-slices-2026-12-12.md`; `v29/README.md`
**Conclusion:** 待验证。

### Phase 2 - Context Builder 工具故障

**Hypothesis:** 不适用；这是调查基础设施记录。
**Findings:** `context_builder` 以详细 instructions + `response_type:question` 调用一次、以精简 instructions 无 `response_type` 再调用一次，两次都在 discovery 结束后返回同一错误：`Context Builder discovery finished without its MCP route`。随后 `manage_selection op=get` 显示 `0 total tokens`，说明没有可用选择被写入。
**Evidence:** 本会话工具调用记录；报告时间 2026-12-13。
**Conclusion:** 按“重复相同失败即停止重试”原则，不再重试 `context_builder`；后续由协调者手工维护文件选择，pair investigator 做主线证据收集，Oracle 在手工选择上下文上综合。

## Root Cause

待调查完成后填写。

## Recommendations

待调查完成后填写。

## Preventive Measures

待调查完成后填写。
