# V29 G5H Deviation Ledger

**状态：** 偏差台账（G5H 尚未成为 gate PASS；本文件只记录已发生的偏差与处置）。  
**基线：** `main` / `08e9e5b8`。

| ID | 偏差 | 证据 | 处置 | 状态 |
|---|---|---|---|---|
| **D-G5H-01** | MoonBit S1 准入先 **NO-GO**（M4 同实例 OOB），后经 H5b 修复 allocator 与 post-return 转为 **条件 GO**。 | H5：`docs/reviews/v29-h5-moonbit-report.md`；H5b：`docs/reviews/v29-h5b-moonbit-report.md`；`v29/.scratch/h5b-moonbit/runs/repeat-final.json`、`runs/t4-fixed2/summary.json` | H5b：同实例 20×1 MiB 20/20、内存恒定 4,980,736 B；两轮 digest 一致；G5 120/120。条件：allocator 补丁固化、`cabi_post_step` 必需、记录上游 `mizchi/moon_component 0.5.7` 缺陷。 | **resolved（条件）** |

**备注：**

- 该偏差不改变 G5 的既有证据与 production 状态。
- 该偏差不改变 G6 的 zero-import core 语言矩阵；G6 首批为 C17/Rust/MoonBit（MoonBit 条件准入）。
- 重新准入条件已满足：allocator 补丁 + post-return；后续 MoonBit/上游升级须重跑 M4b/M5/M7。
