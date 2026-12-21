# V29 G0 deviation ledger — addendum 2026-12-21

`docs/reviews/v29-g0-deviation-ledger.md` 的逐文件摘要在
`docs/designs/v29-g0/validation-summary.json` 里被冻结索引（`digests.reviews`），直接改该文件会让
`validate_g0_artifacts.py` 的 `freeze_index_digests` 检查失败（24/25 match → fail），进而让 G1 的静态预检红。
所以本文件不重写 G0 的行，只追加"后续 gate 已覆盖到哪里"的事实。G0 主台账的行状态仍是它自己的历史记录。

以下三条对应 G0 主台账里的 open 条目，后续 gate 已经部分或大部分覆盖：

| G0 id | 主台账原状态 | 2026-12-21 更新 |
|---|---|---|
| D4 | open（V25 vendored 逐文件 path/digest 清单未补） | G3 已为已 vendor 的 `v25/core`、`v25/process`、`v25/owner` 生成逐文件摘要清单：`docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`（每个 asset 带 `source_sha256` / `target_sha256`；composer `tools/compose_v25_exec.py --check` 复核）。其余 V25 资产在 G3 计划的 per-asset reuse ledger 中按 consult/retire 处置。**仍缺**：owner 批准与其余 V25 资产的全量 freeze。 |
| D8 | open（G3 平台 / owner-child UID / trusted-root 方案未选定） | G3-S7 已实现 trusted-root admission：`v29/exec/native/src/process_security.rs`（绝对路径、canonicalize 后不逃逸、属主与 mode 检查、open 后 `fstat` 与先前 `stat` 的 device/inode 比对、失败关闭），由 `v29/tests/test_g3_process_security.py` 13 例证明。**仍缺**：平台矩阵与 owner/child UID 方案未冻结。 |
| D10 | open_reduced（只做过静态机检，未跑 runtime/migration/live PG） | G1–G4 均已实跑并留证：G2 `accept --profile g2`（`g2_accept=pass`、`g2_evidence=pass`）、G3 `tools/check_g3_regression.py --through G3-S8 --full`（23 gate / 881 例 + 15 项 aggregate）、G4 `test_agent_loop.py --live`（102）与 `test_terminal_barrier.py --live`（43）。**仍缺**：`0006_wasm` 仍保留洞，G5–G8 仍未执行。 |

## 边界

- 本 addendum 不关闭 G0 的任何一条；它只是把"后续 gate 已经做了，但 G0 台账因为被冻结无法改"的事实写在一个不破坏冻结索引的位置。
- G0 主台账的 `D1`（freeze 未签认）状态没有变化。`docs/plans/v29-personal-governance-reset-2026-12-16.md` 仍然把签认仪式视为非执行门槛，freeze index 仍是技术一致性参照（同 G2 ledger §3）。
- 未来若要真正改写 G0 主台账的 D4/D8/D10 行，需要同时更新
  `docs/designs/v29-g0/validation-summary.json` 的对应摘要并重算 freeze index；那是一次显式的 G0 freeze
  变更，不属于 2026-12-21 的文档对齐。
