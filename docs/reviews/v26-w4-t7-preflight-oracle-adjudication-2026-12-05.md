# v26 W4 T7 preflight Oracle 裁决与恢复 addendum

日期：2026-12-06 · 状态：**T7 false-positive 已裁决；owner 书面采纳；允许从 RW5 复核后执行唯一一次 RW6** · 性质：授权恢复记录，不新增 gate 额度
Oracle group：`5EF96E7D-B65A-407B-9137-322198000870`（2/2 lanes completed）
Oracle 导出：`prompt-exports/oracle-review-2026-12-06-003627-new-chat-d83d81-f0c1.md`
原 closeout：`docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md`
原 closeout SHA-256：`06d61e95f54a40a6735e4eb805ca6db64763d5bf876d73d907426d2b5011069f`

## Oracle reconciliation

两个 Oracle lane 均完成：`claude-opus-5-5` 与 `gpt-6.2-sol`。

| # | 材料 claim | 来源 lane | 核对证据 | disposition |
|---|---|---|---|---|
| 1 | T7 唯一失败 `summary_written_before_handoff` 是静态探针误报 | Oracle 1 + Oracle 2 | `run_checks.py::main` 先 `write_summary`，再 `build_w5_handoff(summary_sha256=sha256_file(summary_path))`；`source.find("build_w5_handoff(")` 先命中函数定义 | accepted |
| 2 | roster 重建、green rule、handoff green 分支模拟均成功 | Oracle 1 + Oracle 2 | T7 artifact：COMMIT roster len3、ROLLBACK len2、17/17 lock-tier rows、`pass_green_spike_only` | accepted |
| 3 | 不存在 confirmed green-path runtime failure | Oracle 1 + Oracle 2 | T7 三个实质检查均 ok；唯一 false 来自顺序探针 | accepted |
| 4 | T7 不能改称 PASS，原 artifact 必须保留 `confirmed_failure` | Oracle 1 + Oracle 2 | T7 按自身合同未以 PASS 结束 | accepted |
| 5 | 当前 gate 额度未消耗 | Oracle 1 + Oracle 2 | closeout：`gate_consumed=false`、无新 run、handoff hash 未变 | accepted |
| 6 | 恢复不需要重写 T7、`run_checks.py` 或重跑 T1–T7 | Oracle 1 + Oracle 2 | 两行修复与 T1–T6 已通过；T7 仅静态误报 | accepted |
| 7 | 恢复需要 owner 书面采纳 Oracle addendum | Oracle 1 + Oracle 2 | closeout §1 保留 owner 决策点 | accepted |
| 8 | 真实 gate 是否 green 仍未确定 | Oracle 1 + Oracle 2 | M4 未端到端执行 | accepted |

## Owner 书面采纳

Owner 已作出以下书面指令：

> 你用 repoprompt 先生成修正W4 的 Deep plan，然后再交给 orchestrate 工作流执行计划。

且此前已明确授权：

> 不用让我裁决，Oracle 裁决，你执行。

本 addendum 将上述两项书面指令合并视为对 Oracle T7 裁决的采纳：允许在同一冻结工作树上从 RW5 只读复核恢复，并执行剩余且仅一次 RW6。该采纳不授权修 T7、`run_checks.py`、SQL、Lane C、timeout、handoff 设计或任何范围外事项。

## 恢复规则

1. 从 RW5 checklist 开始，只核对 hash、git dirty 集合、无并行 writer、无遗留 scratch PG；
2. 不重跑 RW0–RW4，不重跑 T1–T7；
3. 不编辑 `v26/w4/repair/` 下任何脚本或测试 artifact；
4. 恰好执行一次 `uv run --frozen python v26/w4/run_checks.py`；
5. green 判定按 Deep Plan §0.3，其中 §0.3(1) 的「T7 无 confirmed failure」解释为「无实质性 T7 failure；T7 原始 `confirmed_failure` 已由本 addendum 裁定为 false-positive」；
6. 任何非 GREEN 按原计划 §7 分类并停止；
7. `141521` 保持 diagnostic / infrastructure confirmation；
8. 新增 limitation **M13**：T7 顺序探针 false-positive，未重写，T7 记录上仍为 un-passed。

## 冻结清单

恢复前必须逐项复核：

- `concurrency.py` SHA-256 `6c03a9afa4284c7dd9fb1eee089faaaa35fa3af87ef5683a4ab1601af3fbf832`
- `authorized-repair.diff` SHA-256 `c1446bbc8d150b3bd6868210a0e334c3d108413fc3ab8d00b14d28617a5244f0`
- diff manifest SHA-256 `8f6fb18e71f1ae51d577cd366df589b47fbead21df900d008d567d7d2d7311ab`
- `checks.py` SHA-256 `69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074`
- `matrix.py` SHA-256 `4c2026c13a42cf3d721c422db02465e0ea60538d2d4a895128b70cc1c57316de`
- `run_checks.py` SHA-256 `ca2136683ae97615c081387f761030850f43310417ab3f87992ded7ef3a3d8ca`
- 两份 write-surface manifest SHA-256 `af81699e50022b454d103ac50970dac7ed9eac515af96d108c4137eb47bb6fe5`
- T7 artifact SHA-256 `6112bb943fa9ea593f8115facc250788c1ec2564caacc446d08f4e600571d0cb`
- singleton handoff 与 pre-repair 副本 SHA-256 `e6a04be1967997c114553e748983c44f3881e5a631b520303b3e9a2f2d6d0289`
- 旧 evidence 树 `140531` / `141521` hash 不变
- 根 `pyproject.toml` / `uv.lock` 未变
- 无并行 writer、无遗留 scratch PostgreSQL 进程

任一不符即停止，不消耗 gate。
