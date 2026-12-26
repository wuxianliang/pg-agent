# V29 G5H Deviation Ledger

**状态：** 偏差台账（G5H 尚未成为 gate PASS；本文件只记录已发生的偏差与处置）。  
**基线：** `main` / `a0590a51`。

| ID | 偏差 | 证据 | 处置 | 状态 |
|---|---|---|---|---|
| **D-G5H-01** | MoonBit 作为 S1 首批语言的准入实验结论为 **NO-GO**：M4 同实例重复调用在 9,961,472 B（低于 16 MiB）发生非预期 `MemoryOutOfBounds`，非 limiter 正常拒绝。M1/M2/M3/M5/M6/M7/M8 通过。 | `docs/reviews/v29-h5-moonbit-report.md`；`v29/.scratch/h5-moonbit/runs/t4/final-summary-v2.json`；`runs/t3/status.json` | MoonBit 移出 S1；G5H 首版语言集回到 **C17 + Rust**；不放宽 G5 限额、不以 fresh-instance 成功外推。 | open（等待 MoonBit canonical ABI 修复后重新准入） |

**备注：**

- 该偏差不改变 G5 的既有证据与 production 状态。
- 该偏差不改变 G6 的 zero-import core 语言矩阵；G6 仍按 C17/Rust 首批。
- 重新准入条件：修复 canonical ABI shim 的内存回收/复用，重跑 H5 M4/M5/M7。
