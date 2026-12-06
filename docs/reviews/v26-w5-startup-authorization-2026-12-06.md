# v26 W5 启动条件授权

日期：2026-12-06 · 状态：**owner 明确授权** · 性质：授权记录，不改合同或 W4 证据

## 授权原文

> 我授权你启动 orchestrate 工作流实现W5 的启动条件，但是W5 的 deep plan 必须用 deep plan 工作流。

## 授权解释

本授权覆盖两个阶段：

1. **RepoPrompt Orchestrate**：实现 W5 启动条件，包括 owner launch decision 文档、W4 provenance pin、handoff §14 fidelity 处置、stale 状态文档 supersession、W5 Deep Plan 输入包与启动条件校验器。
2. **RepoPrompt Deep Plan**：在启动条件闭合后，使用 Deep Plan 工作流生成 W5 实施计划。

## 明确不在本授权范围内

- 不执行 W5 实施代码、SQL、gate；
- 不修改 W4 authoritative evidence、summary、handoff 或历史 run；
- 不修改 `v26/contracts/**` 或既有设计语义；
- 不把 W4 green spike-only 解释为生产批准；
- 不关闭 W4 open missing；只能记录 disposition；
- 不重跑 W4 gate。

W5 Deep Plan 完成并提交后，W5 实施需另行放行。
