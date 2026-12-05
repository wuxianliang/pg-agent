# v26 W4 迭代到通过的授权

日期：2026-12-06 · 状态：**owner 明确授权 Iterate-until-green** · 性质：授权记录，不改合同或 SQL 语义

## 授权原文

> 让 repoprompt 使用 investigate 工作流调查当前 W4 仍然不能通不过的根本原因，然后用 deep plan 写修正计划，再 orchestrate 执行，直到 W4 通过。

## 授权范围

每个迭代周期固定为：

1. RepoPrompt **Investigate**：只读定位当前 red 的根本原因；
2. 必要时 Oracle 复核根因；
3. RepoPrompt **Deep Plan**：写针对性修正计划；
4. RepoPrompt **Orchestrate**：执行计划并运行一次完整 gate；
5. 若仍红，保留证据后进入下一周期；若 green，按仓库纪律收尾提交。

当前首要目标：解决 `inverse-error-lock-retention` 的 `timed out waiting for B.B-consume` 间歇性 infrastructure timeout，使 W4 authoritative gate 首次达到 `RESULT PASS`。

## 边界

- 允许修复 W4 harness、并发调度、证据与基础设施代码，但必须有根因证据；
- 允许为定位 timeout 增加只读诊断与窄测试；
- 不允许用降低 N、跳过 iteration、放宽 Lane C、修改 SQL 锁语义或把 infrastructure missing 转成 pass 的方式制造 green；
- 不允许启动 W5；
- 不允许修改 `v26/contracts/**` 或既有设计语义；
- 每个周期只允许一次完整 gate；gate 仍红时先调查，不原地重跑；
- 若同一根因连续两次 targeted repair 仍复现，必须升级 Oracle 根因复核，不得继续盲修。
