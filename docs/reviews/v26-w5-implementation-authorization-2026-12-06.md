# v26 W5 实施授权

日期：2026-12-06 · 状态：**owner 明确授权 W5 Orchestrate 实施** · 性质：授权记录，不改合同或 W4 证据

## 授权原文

> 开始 W5 orchestrate 实施

## 授权范围

- 使用 RepoPrompt **Orchestrate** 执行已提交的 W5 Deep Plan：
  `docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md`；
- 允许创建 W5 spike SQL、fixtures、harness、gate、evidence 与收尾文档；
- 允许在 plan 定义的 lanes A/B/C 内并行/串行实施；
- 窄测试通过后运行一次完整 `uv run --frozen python v26/w5/run_checks.py`；
- green 时按仓库纪律提交/push；red 时保留证据并停止，不自动重跑完整 gate。

## 边界

- 仅 spike-grade，不是生产批准；
- 不修改 W4 evidence/handoff、`v26/contracts/**`、既有设计语义；
- 不启动 W6/W7；
- 不关闭 W4 open missing，只按 plan 记录 disposition；
- 不访问真实外部 provider/network；CompensationSpan 使用 plan 定义的 fake executor；
- 不得降低 N、跳过 iteration、放宽 Lane C 或把 infrastructure missing 转成 pass。
