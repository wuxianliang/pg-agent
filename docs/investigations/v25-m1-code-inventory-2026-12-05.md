# v25 M1 代码盘点与备份状态（2026-12-05）

**目的**：v25 在 2026-12-03 被主动停用（`v26` 转向 pgwasm + pg_cordis），其 M1 代码是否还在、状态如何、对「正式版从头实现 V24+V25+V26 整合系统」有多少参考价值。本文只做盘点与事实登记，不改任何 v25/v26 语义。

**结论先说**：**代码没丢**。95,466 行 Rust 在本地分支 `v25/m1-c2-2026-11-29`（head `8db04d4`）上；`B1/B2/B3/C1` 四个子里程碑有验收 closeout；`C2` 有 4,891 行**未验收 WIP**；`C3–C5/G` 未开始。远端已有 `v25/m0-baseline` 与**只含代码的 `v25-code-snapshot`**；M1 五条原分支因两个超过 GitHub 上限的文件未推，完整历史打成 24 MB bundle。

---

## 1. 代码位置与恢复状态

| 项 | 值 |
|---|---|
| 本地分支 | `v25/m1-c2-2026-11-29` @ `8db04d4`（2026-12-03 15:57，`v25: archive divergent main-tree document copies at discontinuation`） |
| 已恢复的 worktree | `/Users/wxl/Projects/pg-agent-v25`（`git worktree add`，与 main 互不影响） |
| 完整备份 bundle | `/Users/wxl/Projects/pg-agent-v25-backup-20261205.bundle`（24 MB，`git bundle verify` = *records a complete history*） |
| 远端（已推） | `v25/m0-baseline` @ `324ca73`；**`v25-code-snapshot` @ `73fb84d`（orphan，只含 `v25/rust` 134 文件 / 95,466 行）** |
| 远端（未推） | `m1-*` 五条被 pre-receive 拒绝 |
| 推送阻塞原因 | `v25/vectors/v6/canonical/pg_numeric.json` **106.54 MB** > GitHub 100 MB 硬限；`v25/tests/fixtures/m1_a3_cases.json` 74.72 MB > 50 MB 警告。**删文件再提交无效**——新 commit 的祖先链仍携带这两个 blob，GitHub 检查的是推送涉及的全部对象 |
| 不可恢复项 | 已删除 worktree 的**未提交改动**（`git fsck --unreachable` 未见 v25 相关 dangling commit，仅 11-30 cogcode 与 v99 index） |

恢复命令：

```bash
git worktree add ../pg-agent-v25 v25/m1-c2-2026-11-29      # 已在本次执行
git bundle verify ../pg-agent-v25-backup-20261205.bundle   # 已在本次执行
# 需要时从 bundle 恢复：
git clone pg-agent-v25-backup-20261205.bundle pg-agent-v25-restore
```

> bundle 与仓库同盘，**不等于异地备份**；需另存到独立介质/云盘后才算消除单点。

## 2. 分支与提交

| 分支 | head | 提交日期 | 说明 |
|---|---|---|---|
| `v25/m0-baseline` | `324ca73` | — | M0 基线（harness/vectors/evidence），**同内容已在 main** |
| `v25/m1-b1-closeout-2026-11-15` | `e2dd713` | 2026-11-25 | B1 新合同验收（dual-seed L2 receipt） |
| `v25/m1-b2-2026-11-25` | `77fe554` | 2026-11-25 | B2 wire/process 验收 |
| `v25/m1-b3-2026-11-26` | `6efa7e8` | 2026-11-26 | B3 registry/launcher 验收 |
| `v25/m1-c1-2026-11-28` | `b267744` | 2026-11-29 | C1 provider/history/pricing 验收 |
| `v25/m1-c2-2026-11-29` | `8db04d4` | 2026-12-03 | 停工归档 + C2 WIP snapshot |

> 分支名是**计划日期**，不等于提交日期（如 B1 分支名 11-15，closeout 提交在 11-25）。引用时不要拿分支名当时间线。

## 3. 规模

| 部分 | 文件 | 行数 |
|---|---:|---:|
| `crates/pump/src`（产品代码） | 42 | 28,468 |
| `crates/pump/tests`（门/驱动/向量） | 73 | 66,961 |
| `crates/backend-launcher/src` | 1 | 37 |
| **合计 Rust** | **116** | **95,466** |

依赖很薄：`tokio`、`tokio-postgres`、`serde_json`、`sha2`、`rustix`、`bigdecimal`，`ureq`/`rustls` 为可选（`live-http` feature）。没有 axum/sqlx 之类重框架。

## 4. 子里程碑状态

依据 `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md` 的 M1 分解表。

| 子里程碑 | 定义 | 代码 | 状态 | 证据 |
|---|---|---|---|---|
| P0 合同冻结 | O1–O8 落入合同、V1–V5 核对 | 文档 | 完成（随 M1 排期） | 合同内核文档 |
| A1 workspace/lock | 两 crate、stable、离线 lock | `Cargo.toml`/`Cargo.lock` | 代码在 | 无独立 closeout |
| A2 types/codec | 类型与三编码 | `types.rs`、`canonical.rs` | 代码在 + 有 driver | `tests/a2_contract_driver.rs` |
| A3 journal | 原文件互操作、poison | `journal.rs` | 代码在 + 有 driver | `tests/a3_journal_driver.rs` |
| A4 DB/clock | 两 LOGIN、短事务、可信 lease | `db.rs`、`db/protocol.rs`、`db/params.rs`、`clock.rs` | 代码在 + 有 driver | `tests/a4_db_clock_driver.rs` |
| **B1** 纯工具合同 | descriptor/schema/result/page/render | `descriptor.rs`、`schema.rs`、`tool_results.rs`、`tool_pages.rs`、`renderers.rs` | **PASS** | `e2dd713`（11-25，dual-seed L2 receipt） |
| **B2** wire/process | v1/v2 分离、有限进程 | `line_json.rs`、`process_io.rs` | **PASS** | `77fe554`（11-25） |
| **B3** registry/launcher | 六语言批准与执行链 | `registry.rs`、`preflight.rs`、`attestation.rs`、`crates/backend-launcher` | **PASS** | `6efa7e8`（11-26） |
| **C1** provider/history/pricing | adapter 合同 + Fake | `provider.rs` + `provider/`（11 个文件） | **PASS** | `b267744`（11-29） |
| **C2** 共享 spine | claim/prepare/execute/finish/reconcile/recover | `dispatch.rs`、`dispatch/owner.rs`、`dispatch/pending.rs`、`worker.rs`、`worker/{reconcile,recovery}.rs`、`plugins{,/model,/tool,/resource}.rs` | **未验收 WIP（4,891 行）** | 仅 `12-03 snapshot … work in progress`；计划自称 `NOT_AUTHORIZED / NOT_IMPLEMENTED` |
| C3 两调度器 | 保留策略、共用执行 | **无** | 未开始 | `scheduler.rs` 不存在 |
| C4 owner/IPC/ticket | 有限生命周期与私有协议 | **无** | 未开始 | `supervisor/ipc/ui_control` 不存在 |
| C5 compat/capabilities | 外形兼容、零 Python outcome 写口 | **无** | 未开始 | `compat` 不存在 |
| G 完整 M1 | 继承验收 | — | 未开始 | — |

**C2 的特殊性**：它有 4,891 行代码、有 `c2_*` 测试族（`c2_fault_matrix`、`c2_l3_driver`、`c2_owner_flow`、`c2_red_falsifiers`、`c2_spine/*`），但**没有 closeout、没有 receipt**，且提交信息自述是「work in progress」。它比「没有」多，比「验收」少——正式版不能按已验收资产复用。

## 5. 模块清单（`pump/src`，按归属）

| 归属 | 模块 | 行数 |
|---|---|---:|
| A2 | `canonical.rs`(1766)、`types.rs`(401) | 2,167 |
| A3 | `journal.rs`(1024) | 1,024 |
| A4 | `db.rs`(1507)、`db/protocol.rs`(469)、`db/params.rs`(256)、`clock.rs`(394) | 2,626 |
| B1 | `renderers.rs`(1517)、`schema.rs`(1040)、`tool_pages.rs`(357)、`tool_results.rs`(329)、`descriptor.rs`(282) | 3,525 |
| B2 | `process_io.rs`(1318)、`line_json.rs`(692) | 2,010 |
| B3 | `registry.rs`(1501)、`preflight.rs`(799)、`attestation.rs`(369)、`backend-launcher`(37) | 2,706 |
| C1 | `provider/`：`fake`(1722)、`interpret`(1316)、`request`(1104)、`deadline`(999)、`live`(878)、`tz`(727)、`transport`(647)、`pydecimal`(528)、`history`(466)、`pricing`(399)、`tools`(388)、`guard`(307)、`provider.rs`(41) | 9,522 |
| **C2（未验收）** | `dispatch/owner`(3067)、`dispatch/pending`(999)、`worker`(128)、`worker/reconcile`(82)、`worker/recovery`(63)、`plugins/resource`(200)、`plugins/tool`(184)、`plugins/model`(95)、`plugins.rs`(58)、`dispatch.rs`(15) | 4,891 |
| 骨架 | `main.rs`(4)、`lib.rs`(30) | 34 |

## 6. 对「正式版从头实现」的参考价值分级

| 级别 | 内容 | 理由 |
|---|---|---|
| **可直接当规格参考** | A2 codec、A3 journal、A4 DB/clock、B1 纯工具合同、B2 wire/process、B3 registry/launcher、C1 provider | 有 PASS + receipt，边界写死过；且 v25-core 说 pgwasm 与 process backend **不共享** transport/artifact 信任链，所以能借的是**纪律**不是代码平移 |
| **只能当 WIP 参考** | C2 的 dispatch/owner、pending、worker、plugins | 未验收、未授权；`owner.rs` 3,067 行是最大单文件，也是最需要重审的 |
| **完全没有** | C3 scheduler、C4 supervisor/IPC、C5 compat | 正式版要自己设计 |
| **方法论** | 66,961 行 gate/receipt 测试与哈希链 | 「先冻结输入、再跑、receipt 哈希可回读」这套做法本身可复用 |
| **反面教训** | C2 在计划仍标 `NOT_AUTHORIZED` 时写出了 4,891 行 | 正式版应先签 plan 再写代码，否则只能以 WIP 收场 |

## 7. 待办（若要把 M1 变成可用资产）

1. **异地备份**：把 24 MB bundle 移出本盘（外置盘/云盘）。代码已通过 `v25-code-snapshot` 上了 GitHub，但**完整历史、两个大 fixture/vector、C2 WIP 仍只在 bundle 里**；如确需完整历史在远端，唯一路径是对 M1 五条分支做 Git LFS 迁移（重写历史、改变提交哈希）。
2. **C2 定位裁决**：承认它是 WIP（默认），还是补 plan 签署 + gate 后升格。
3. **在 v26/README 修 v25 陈述**：M0 在 main（`324ca73`）、Rust 在 `v25/m1-*` 分支、worktree 已删，当前 README 仍写着旧 worktree 路径。
