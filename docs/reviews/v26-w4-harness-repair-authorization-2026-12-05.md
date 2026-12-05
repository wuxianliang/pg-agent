# v26 W4 harness-only 修复授权

日期：2026-12-05 · 状态：**owner 明确授权一次 W4 harness-only 修复周期** · 性质：授权记录，不改合同或 SQL 语义

## 授权原文

> 你用 repoprompt 先生成修正W4 的 Deep plan，然后再交给 orchestrate 工作流执行计划。

本记录把该请求解释为以下有边界授权；超出范围的变更仍需另行授权。

## 授权范围

- 允许：ReproPrompt **Deep Plan** → **Orchestrate**；
- 允许：仅修复 `v26/w4/harness/concurrency.py` 中 `run_intent_vs_seal` 的 `evaluation.active_status_scan_matrix` 有损聚合，补传 raw 已携带的 `evidence_origin` 与 `fixture_injected`；
- 允许：新增与该修复直接相关的窄测试、证据与收尾文档；
- 允许：修复后运行一次完整 `uv run --frozen python v26/w4/run_checks.py`；
- 允许：gate 转绿后更新 W4 README/conformance/deviation/handoff 并按仓库纪律提交。

## 明确不在范围内

- 不修改 SQL 030–033、Active-only admission、锁序、seal 语义、backend-scoped root marker；
- 不修改 Lane C provenance fail-closed 检查、角色期望、append comparator、valid-concurrent-roots 硬断言；
- 不修复 post-commit cell 独立性偏差；
- 不修复 singleton handoff 覆盖设计；
- 不调查或修复 intermittent infrastructure timeout；
- 不启动 W5。

## 执行与停止纪律

1. Deep Plan 必须先于任何代码修改；
2. Orchestrate 只能执行已评审计划；
3. 本授权只覆盖一次修复周期与一次完整 gate；
4. 若 gate 仍红：停止，不再自动开第二轮修复；
5. 若 gate 转绿：W4 仅达 `pass_green_spike_only`，不构成生产批准；
6. `141521` 保持 diagnostic / infrastructure confirmation 分类，新授权运行使用新的 run id 与明确 `authorized_repair` 标签。
