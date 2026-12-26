# V29 G5H G0 收口评审（2026-12-27）

**状态：** G0 scoped closeout。**不是** H1/H2/H3 的 gate PASS，不是 production activation，不创建 signoff。  
**LoopX goal：** `v29-g5h-g0`；**基线：** `main` / `4e890f77`。  
**范围：** WP0 合同闭合 + migration 17 注册 + H0 文档同步 + 本评审。

---

## 1. 结论

**G0 在其声明范围内完成：** WP0 的三项合同裁决已写入 HA/HM；migration 17 已注册、可独立安装、两轮 accept 通过；H0 文档已按事实同步。

**但 H1 不能立即开始：** HA §WP1-02 要求的“受控内部 append/CAS/entry 能力”在 17 中只落地了表与 seal，**append/CAS/cursor 属 G8-S WP2，尚未实现**；H1 的 `harness_event_append` 计划委托 17 的内部能力，因此 H1 前置缺一个 WP2 append 接缝。

**裁决：** G0 记 `DONE`；新增 **H1-pre（WP2 append seam）** todo，作为 H1 的硬前置。

## 2. 证据

| 项 | 证据 |
|---|---|
| WP0 advisory-first / retention 禁用 | HA §7.2、§WP0 闭合；commit `32738c35` |
| migration 17 注册 | `v29/cordis/schema_v3_streams.sql`（228 行）、`stream_ddl_manifest.json`（160 行）、`g8s` profile、probe 18；commit `27c93c5f` |
| 两轮 accept | `g8s_accept=pass applied=…17 probe=18 cleanup=pass` ×2；本次复核再次 `pass` |
| 测试 | `test_stream_registry` 172、`test_contracts` exit 0、`test_g5_registry` 87、`test_g5_executor_registry` 135、`test_g3_registry_catalog` 13、`test_g2_successor_ready` pass |
| 文档同步 | HA WP1 执行状态 10 行、P-13 更新；HM `MIG-02` PASS、`MIG-10` 注明 17 已完成；commit `4e890f77` |

## 3. G0 退出清单

| 条件 | 状态 |
|---|---|
| `g8s` 精确安装 `1–5,7–17` | 通过 |
| `g5` 仍到 16，version 6 未加载 | 通过 |
| unknown probe = 18 | 通过 |
| 17 独立安装、两轮 accept、cleanup | 通过 |
| guard manifest 与 ACL | 通过（`test_stream_registry`） |
| H0 HA/HM 同步 | 通过 |
| retention 删除禁用 | 通过（合同层） |
| STR-24/P-04、并发锁序 | **PENDING**（H1 机器测试） |

## 4. 未闭合项与风险

| ID | 项 | 影响 | 责任 |
|---|---|---|---|
| R1 | **WP2 append/CAS/cursor 未实现** | H1 的 18 无法委托 append；H1 不能开工 | H1-pre |
| R2 | `STR-24/P-04` seal-before-entry | 同一事务最后一条 event 可能被 seal 提前封口 | H1 |
| R3 | retention 删除仍禁用 | 不能启用 stream 清理；不影响 17/18 安装 | 后续 todo |
| R4 | advance↔barrier/refresh/report 并发锁序无机器测试 | 锁图正确性仅有静态证据 | H1 |
| R5 | G8-S WP0 未正式接受 HA 三张同步表（P-09） | 联合合同仍有一处待 G8-S 确认 | G8-S WP0 |

## 5. 建议

1. 先做 **H1-pre/WP2 append seam**（`run_stream_append` 事务入口 + producer CAS + entry 写入 + 幂等/跳号），再开 H1。
2. H1 开始时先跑 `STR-24/P-04` 与并发锁序的最小机器测试，红则停。
3. retention 删除的启用单独排队，不与 H1 混做。

**本文件不是 gate PASS；G0 的完成仅指其声明范围。**
