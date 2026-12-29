# V29 A4 — G5H HM 退出表、H4 与 R1/R2 证据对账（交付记录）

**任务：** `docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A4、§5。
**基线：** `main` / `5fd13885defa162725f06c2e1886dae2591e70c9`。
**工作树：** `rp/agent/a4-g5h-hm-exit-recon`（Reprompt worktree `rp-worktree-rp-agent-a4-g5h-hm-exit-recon-444c9cfb-4970e148`）。
**状态：** 对账完成；**本文件不是 gate PASS、不是 H1–H4 关闭、不是 production activation**。所有 56 条 HM 阶段退出行保持 `PENDING`。

---

## 1. 范围、方法与证据纪律

1. 只做核对与记录，不实现生产缺口，不 commit/push，不改主工作区，不跑真实 provider/网络，不覆盖既有证据文件。
2. 历史记录 **不是** 当前候选实测。本文凡引用计数，均标注来源候选/报告；凡无当前候选机器绑定的行，一律保持 `PENDING`（沿用计划 §5 第 2 条）。
3. 本次实跑仅限**不建库、不联网、不建 scratch** 的静态核对（§2.2）；数据库、Wasm 与 live gate 一律 `NOT_RUN` 并写明原因（§2.3）。
4. 共享文件（`v29/migrations.py`、registrar、registry 测试、runtime/registry manifest、`v29/README.md`）**未写**；确需改动处以未应用 patch proposal 形式给出（§9.3）。

---

## 2. 执行坐标

### 2.1 当前树代码坐标（本次实跑，静态导入，非 gate）

命令（仓库/worktree 根，`/Users/wxl/Projects/pg-agent/.venv/bin/python`）：

```
python -c "<importlib 加载 v29/migrations.py，打印 G5H_REQUIRED_VERSIONS /
           G2_RESERVED_HOLE_VERSIONS / max(MIGRATION_CATALOG) / _accept_g5h_registry.__doc__ /
           g5h probe INSERT 字面量>"
```

结果（**exit 0**）：

| 项 | 值 |
|---|---|
| `G5H_REQUIRED_VERSIONS` | `1,2,3,4,5,7,…,25`（**hole 6**） |
| `G2_RESERVED_HOLE_VERSIONS` | `{6}` |
| `max(MIGRATION_CATALOG)` | `25` |
| `_accept_g5h_registry` docstring | `Apply the g5h chain on a scratch cluster, check probe 21, and prove cleanup.` |
| `_accept_g5h_registry` probe INSERT 字面量 | `26`（`VALUES (26, '0026_unknown')`） |
| 打印串（源码字面，未执行） | `g5h_accept=pass applied={applied} probe=26 cleanup=pass started={started}` |

**结论 1（可作为 A4 当前坐标）：** 当前 `g5h` = `1–5,7–25`，hole 6，probe 26，catalog max 25。注意：上述 probe/打印串均为**源码字面**核对（未执行 `accept`，见 §2.3）。此三点与 `v29-pre-g7-debt-audit-2026-12-28.md` G5/G5H 节的「当前 `g5h=1–5,7–25`、hole 6、probe 26」一致。

**结论 2（文档缺陷，见 §9）：** `_accept_g5h_registry` 与 `_accept_g8s_registry` 的 docstring 仍写 “check probe 21”，与两函数实际断言的 probe 26 不符。该文件为共享禁写文件，只交 patch proposal（§9.3 P-1）。

### 2.2 目标命令存在性矩阵（本次实跑，`test -f`，exit 0）

HM §24/§26 列出的 23 条未来命令中，以下 7 个目标文件在 `5fd13885` 树上**不存在**：

| §24/§26 目标文件 | 存在性 | 树上实际承担同族的入口 |
|---|---|---|
| `v29/tests/test_g5h_registry.py` | **MISSING** | `test_harness_registry.py` |
| `v29/tests/test_cordis_harness.py` | **MISSING** | 无单一入口：`test_harness_protocol/gateway/composition/idempotency/negative` + `test_harness_dispatch_live.py` |
| `v29/tests/test_cordis_harness_inverse.py` | **MISSING** | `test_harness_inverse.py` |
| `v29/tests/test_cordis_harness_process.py` | **MISSING** | `test_harness_process.py` / `_process_live.py` / `_process_session.py` / `_process_v25.py` / `_process_v25_live.py` |
| `v29/tests/test_stream_contract.py` | **MISSING** | `test_stream_registry.py` |
| `v29/tests/test_stream_terminal.py` | **MISSING** | 无独立入口（`run_stream_*` 由 `test_stream_registry.py` / `test_stream_append.py` / `test_harness_lifecycle.py` 覆盖） |
| `v29/tests/test_stream_cursor.py` | **MISSING** | 无独立入口 |

其余 §26 目标（`test_contracts.py`、`test_g3_registry_catalog.py`、`test_g5_registry.py`、`test_g5_executor_registry.py`、`test_wasm_executor.py`、`test_g5_executor_budget.py`、`test_g5_executor_trust_chain.py`、`test_g5_g3_g4_integration.py`、`test_agent_loop.py`、`test_settlement_projection.py`、`test_stream_append.py`、`test_cordis_inverse.py`、`test_terminal_barrier.py`）均存在。

**含义：** §24 表格的 `Target command` 列**按字面无法执行**。逐行绑定必须先做「目标命令 → 实际入口」映射，否则任何 HM 行都不能合法转 PASS。本文每行给出映射建议，但**不把映射后的历史计数当作当前证据**。

### 2.3 未实跑项与原因（`NOT_RUN`）

| 项 | 原因 |
|---|---|
| 全部 scratch PostgreSQL gate（含 `accept --profile g5h`、`test_harness_registry.py` 等 live 行） | ① 本 worktree 无 `v29/.scratch/g5-executor-wp1/package`（`G5_EXECUTOR_PACKAGE_DIR` 不存在 → `_stage_g5_executor_extension` 必抛 `extension_package_absent`）；② 共享磁盘余量仅 ~3.4 GiB（99% 占用），与 A1/A2/A3 并行线争用，不建临时集群。 |
| 全部 real-G5 / Wasm live 行 | 主 `.venv`（3.12.11）无 `wasmtime` 模块（`ModuleNotFoundError`）；按任务约定不联网安装。 |
| H4-06 复跑（`test_harness_process_v25_live.py`） | 需 `native.build(with_custody=True)` + 离线 cargo 闭包 + scratch PG，同上。 |
| 任何 R1/R2 live 矩阵复跑 | 同上（真实 PG + 真实 `pgagent_wasm.execute_step`）。 |

`psycopg2` 与 `pgembed` 在 `.venv` 中可用；缺的是 wasm 运行时与扩展包。

### 2.4 待 A3 绑定项（不自行发明）

A3（`rp/agent/a3-g5-wasmtime52-rebind`）当前工作树 `git status` 为空、`docs/reviews/` 无 A4 可引用的坐标清单产物，故以下坐标**待 A3 绑定**，本文不在任何 HM 行上使用它们：

| # | 待绑定坐标 | 用途 |
|---|---|---|
| A3-1 | `g5h` / `g8s` 两轮 `accept` 的 argv、候选 SHA、`applied`/`probe`/`cleanup`、退出码 | H1-EXIT-01/05、MIG-10 |
| A3-2 | 「hole 6 未加载」现行断言入口与计数（`test_contracts.py` 或等价） | H1-EXIT-03、MIG-01/05 |
| A3-3 | unknown probe（当前 26）拒绝的现行断言入口与计数 | H1-EXIT-04、MIG-05/09 |
| A3-4 | `test_g5_registry.py`、`test_g5_executor_registry.py`、`test_g5_executor_trust_chain.py`、`test_g5_executor_budget.py`、`test_wasm_executor.py`、`test_g5_admission.py`、`test_g5_approval.py`、`test_g5_cbor_profile.py`、`test_g5_executor_firewall.py`、`test_g5_role_audit.py`、`test_g5_trust_chain_matrix.py`、`test_g5_packaging_staging.py` 的 argv/exit/计数 | H1-EXIT-02、H2-EXIT-03/04/05/13 |
| A3-5 | parser-v2（migration 25）的现行接受坐标：覆盖该步的 gate、版本断言位置、与 `probe=26` 的登记点 | H1-EXIT-01、MIG-03/13 |
| A3-6 | Wasmtime `52.0.1` / `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0` 的 manifest digest 绑定与 G6 的 11 项 G5 回归现行坐标 | H2-EXIT-03/04、LANG-05 |
| A3-7 | `g5h=1–5,7–25` 复核用 argv（G6 侧）与 G6 revision-2 回归分母 | H2-EXIT-13、MIG-12 |

---

## 3. HM 阶段退出表（56 行逐行）

口径：
- **当前实现** = `5fd13885` 树上真实存在的代码/函数/迁移（本次静态核对）。
- **历史证据** = 已提交报告中的计数，标注来源；**不构成当前候选绑定**。
- **状态** = 56 行全部 `PENDING`（§5 第 2 条：未执行或未满足的条目保留原状态）。`PENDING` 原因统一为：目标命令按字面不存在（§2.2）或未在绑定候选上重跑（§2.3/§2.4）。

### 3.1 H1（15 行）

| Exit ID | 目标 | Matrix rows | 当前实现 | 历史证据（非当前绑定） | 状态 |
|---|---|---|---|---|---|
| H1-EXIT-01 | `g5h` 精确安装 `1–5,7–21` | MIG-03/06/08 | `G5H_REQUIRED_VERSIONS` = `1–5,7–25`（**目标文本已过期，应为 `1–5,7–25`**） | H1 closeout：`1–5,7–18`／probe 19；H3：19／probe 20；H4：20／probe 21；WP1/WP2：21／probe 22；R2：24／probe 字面 24（实际 INSERT 25） | PENDING（待 A3-1/A3-5） |
| H1-EXIT-02 | G5/G8-S profile 保持历史边界 | MIG-02/06 | `G5_REQUIRED`/`G8S_REQUIRED` 独立集合，`g5h` 为其超集 | `test_g5_registry.py` 100、`test_stream_registry.py` 196（H1 closeout）；`test_stream_registry.py` 172 + `accept g8s ×2`（MIG-02 行） | PENDING（待 A3-4） |
| H1-EXIT-03 | version 6 未加载 | MIG-01/05 | `G2_RESERVED_HOLE_VERSIONS={6}`，`_load_step_registry` 逐 profile 断言 | `test_contracts.py`（H1 目标，未记计数） | PENDING（待 A3-2） |
| H1-EXIT-04 | unknown 19 正确拒绝 | MIG-05/09 | probe INSERT 现值 **26**（目标文本 `19` 已过期） | `accept --profile g5h` 历史 probe 19/20/21/22 拒绝通过 | PENDING（待 A3-3） |
| H1-EXIT-05 | 两轮 clean scratch fresh apply、replay、cleanup | MIG-10/11 | `_accept_g5h_registry` 内置 replay + cleanup proof | H1 closeout：`g5h ×2`、`g8s ×2` 均 `pass probe=19 cleanup=pass`；R2 pass-evidence 单轮 `probe=24`（字面） | PENDING（待 A3-1） |
| H1-EXIT-06 | migration 18 manifest 与函数 inventory | GRD-01/02/09 | `v29/cordis/harness_ddl_manifest.json` + `schema_v4_harness.sql` | `test_harness_registry.py` 243（H1）→ 250 live（R1/R2） | PENDING（目标文件不存在 → `test_harness_registry.py`） |
| H1-EXIT-07 | legacy event validation 未放宽 | GRD-06/07/08 | 18 复用既有 `event_payload_valid` replacement | H1 closeout：注入负例通过 | PENDING |
| H1-EXIT-08 | 非 Harness kind 不能经窄 writer 写入 | GRD-14、AUTH-09 | `harness_event_append` 窄闭集 + 角色约束 | H1 closeout：42501 负例、非 Harness kind 拒绝 | PENDING |
| H1-EXIT-09 | 合法迁移与非法跳转各有独立证据 | ATT-10–15、ATT-19–22 | `harness_attempt_fold`（migration 18） | `test_harness_attempt.py` 3238（H1）→ 3242 live（R1） | PENDING |
| H1-EXIT-10 | 同授权并发只有一个 attempt | IDEM-01/08 | `harness_attempts.py` + 18 `prepared` 唯一准入 | `test_harness_attempts_live.py` 127 live，`receipts=0`（R1） | PENDING |
| H1-EXIT-11 | exact replay 不产生新 event/entry/allocator 消耗 | IDEM-02/13 | append 语义 `replay/conflict/stale`（§3.3.8 合同已落 18） | `test_harness_dispatch_live.py` R1-02/R1-12（events 1→1、stream 1→1） | PENDING |
| H1-EXIT-12 | prepared 崩溃形成 unknown+debt | CR-01/02 | migration 18 fold + migration 20 cleanup debt writer | `test_harness_crash.py` 115；R1-17（子进程 exit 17，receipt 13→13） | PENDING |
| H1-EXIT-13 | 重复/跳号/冲突/迟到/sealed audit 可判定 | IDEM-03/04/11、STR-20/21 | 18 fold + `audit_only` 字段（`schema_v4_harness.sql`：`audit_only` 为 boolean 且主路径要求 `false`） | **STR-21 仍 `INCOMPLETE`**（矩阵 316 行内 15 条 INCOMPLETE 之一） | PENDING（`D-G5H-03` 仍 open） |
| H1-EXIT-14 | event/entry 正常路径原子提交与回滚 | STR-13/15、CR-14 | 17 `run_stream_project_entry` + 18 同事务写 | `test_stream_append.py` 789（H1 closeout） | PENDING（目标 `test_stream_append.py` 存在） |
| H1-EXIT-15 | authority role 审计无新增越权 | GRD-04/05/11 | 18 专属 manifest + 角色 | `test_cordis_role_audit.py` / `test_g5_role_audit.py`（未记本轮计数） | PENDING |

### 3.2 H2（13 行）

| Exit ID | 目标 | Matrix rows | 当前实现 | 历史证据（非当前绑定） | 状态 |
|---|---|---|---|---|---|
| H2-EXIT-01 | C17、Rust 解析同一 Harness v1 request | LANG-02/03 | `harness_protocol.py` + 三语 fixture | protocol 759；C17/Rust/MoonBit 同一 37 B 输出（H2a） | PENDING（目标 `test_cordis_harness.py` 不存在） |
| H2-EXIT-02 | 同一业务向量产生相同规范化结果 | LANG-03 | 同上 + canonical S1 业务 JSON 49 B | 三语 `output_digest` 相同（R1-18）；`parity.json` 37/37 | PENDING |
| H2-EXIT-03 | 两轮 clean build 符合 S1 | LANG-04、G5-11 | `v29/wasm/languages/{c17,rust,moonbit}` | 两轮 digest 一致（H5b/H5c）；`test_g5_executor_trust_chain.py`（计数待 A3-4） | PENDING（待 A3-4/A3-6） |
| H2-EXIT-04 | 真实 G5 admission/approval/build/attestation/CAS/execute/receipt | G5-15、G5-18 | G5 executor 链（14/15/16/25） | R1-18 八 lane 走真实 `execute_step`；G5-18 行仍 `INCOMPLETE` | PENDING（待 A3-4） |
| H2-EXIT-05 | guest input 与 native 外层 envelope 严格分层 | G5-01/02/03、ENV-27/28 | `harness_protocol.py` 分层 | protocol 759；`test_wasm_executor.py` / `test_g5_executor_budget.py` | PENDING |
| H2-EXIT-06 | ENV 系列全部正负向量 | ENV-01–30 | 协议闭集 | H2a closeout：ENV 30/30，部分边界留 admission/gateway | PENDING |
| H2-EXIT-07 | Host 验证 effect/run/pin/episode/artifact 联合身份 | AUTH-03/04、ENV-29 | `harness_composition.py` + `harness_runtime_identity.py` | composition 620；identity 29 unit；**AUTH-03 仍 PENDING、`D-G5H-04` open** | PENDING（`D-G5H-04` open） |
| H2-EXIT-08 | step receipt ↔ Harness attempt 真实关联 | G5-07/08、ATT-28 | `step_execution_id` 入 receipt（R1-09/R1-14 断言） | dispatch_live R1-09/R1-14；**G5-07/G5-08 仍 `INCOMPLETE`** | PENDING（`D-G5H-04` open） |
| H2-EXIT-09 | disposition 与 Cordis outcome 正确映射 | PROC-13、G5-12 | `harness_gateway.py` 四标签映射 | `test_settlement_projection.py`；H2a 五状态映射 | PENDING |
| H2-EXIT-10 | 无第二次 settlement、无自动重发 uncertain | DEBT-08/09、IDEM-10 | `withheld` 全分支 + R2 opt-in 决策闭集 | idempotency 433；negative 185（`not_implemented=0`）；R2 FIX-01/05 | PENDING |
| H2-EXIT-11 | stale/ACL/rollback/崩溃窗口故障注入 | CR-03–05、AUTH-05、G5-13 | 18 fold + R2 worker 决策 | crash 115；R1-04/05/15/17；R2 F09/F11/F12/F13/F15 | PENDING |
| H2-EXIT-12 | tool_call 与 host listener_call 分别验证 | ATT-30、G5-15 | `harness_listener.py` + `harness_listener_coordinator.py` | **WP1**：`test_harness_listener_live.py` 28 live（五模式 + error/unknown）；listener 22 / coordinator 26 | PENDING（目标文件不存在；WP1 后继指针见 §11.3） |
| H2-EXIT-13 | G5、G3、G4 回归不变 | G5-19、MIG-06 | 各独立 profile | 历史 `test_g5_g3_g4_integration.py`（计数待 A3-4） | PENDING（待 A3-4/A3-7） |

### 3.3 H3（15 行）

| Exit ID | 目标 | Matrix rows | 当前实现 | 历史证据（非当前绑定） | 状态 |
|---|---|---|---|---|---|
| H3-EXIT-01 | 四种 request kind 正负控制 | ATT-01/14/15/16 | `harness_protocol.py` request 闭集 | protocol 759 | PENDING（目标 `test_cordis_harness.py` 不存在） |
| H3-EXIT-02 | snapshot 首写/空 bytes/连续 revision/CAS conflict | CAS-01–05 | migration 19 `schema_v5_episode.sql` + `harness_episode_snapshot_cas` | `test_episode_snapshot.py` 1162（真实 19 CAS）；`test_episode_registry.py` 104 | PENDING |
| H3-EXIT-03 | 多 writer 并发仅一个相同期望 revision 成功 | CAS-04 | 同上（CAS 单赢家） | `test_episode_snapshot.py` 1162 | PENDING |
| H3-EXIT-04 | CAS/settlement/权威事件无部分提交 | CAS-09、G5-14 | 19 + 18 同事务约束 | `test_harness_lifecycle.py` 136 live（H3）→ 138 live（R1） | PENDING |
| H3-EXIT-05 | observe 不创建 claim、不推进业务状态 | OBS-01/04/08 | **无 observe 执行路径**（`v29/runtime/` 无 observe 模块；`schema_v4_harness.sql` 无 observe 函数；R1 closeout §9.6 明列「observe 执行路径」未做） | 无 | PENDING（**实现缺失 → B7**，见 §10 B7-1） |
| H3-EXIT-06 | service/listener inverse 用 `delete_row` | INV-01 | `harness_inverse.py` closed-op | `test_harness_inverse.py` 827 | PENDING（目标 `test_cordis_harness_inverse.py` 不存在 → `test_harness_inverse.py`） |
| H3-EXIT-07 | child inverse 用 `dispose_child` + tombstone | INV-02/08 | 同上 | `test_harness_inverse.py` 827 | PENDING |
| H3-EXIT-08 | closing 顺序 seq DESC | INV-04 | 同上 | `test_harness_inverse.py` 827 | PENDING |
| H3-EXIT-09 | 原 pin 与 ownership 不被 latest 替换 | INV-06/15、TD-02 | `harness_teardown.py` pin-aware | `test_harness_teardown.py` 1624 | PENDING |
| H3-EXIT-10 | inverse 重放不重复 apply | INV-10、IDEM-12 | 同上 | `test_harness_inverse.py` 827 | PENDING |
| H3-EXIT-11 | inverse/teardown failure 有可恢复 debt | INV-09、INV-18、TD-03 | migration 20 cleanup debt writer（D-G5H-18 resolved） | `test_harness_teardown.py` 1624；`test_cleanup_debt.py` / `_registry.py`（清理族 112，final acceptance §4） | PENDING（WP2 后继指针见 §11.3） |
| H3-EXIT-12 | unknown 迟到证据不覆盖原结局 | ATT-17/18、TD-11 | `audit_only` 字段已落 18 | **STR-21 `INCOMPLETE`**；`D-G5H-03` 仍 open | PENDING（`D-G5H-03` open） |
| H3-EXIT-13 | accepted_unknown/cleanup debt/readiness 保持原合同 | DEBT-03–05、BAR-03–05 | 18 + 20 合同 | `test_terminal_barrier.py`；`test_harness_debt_unit.py` 139 | PENDING |
| H3-EXIT-14 | 六阶段 terminal barrier 不变 | BAR-01/02 | 6 阶段 barrier 合同 | `test_terminal_barrier.py` | PENDING（BAR-13 仍 INCOMPLETE） |
| H3-EXIT-15 | 未使用未授权外部 inverse/补偿扩展 | INV-03/14/19 | 首版 closed-op 收窄（D-G5H-05 documented） | `test_harness_inverse.py` 827 | PENDING |

### 3.4 H4（13 行）

H4 的 §24 目标命令 `test_cordis_harness_process.py` **不存在**；实际入口为 `test_harness_process.py`(51) / `_process_live.py`(17) / `_process_session.py`(25) / `_process_v25.py`(11) / `_process_v25_live.py`(2)。

| Exit ID | 目标 | Matrix rows | 当前实现 | 历史证据（非当前绑定） | 状态 |
|---|---|---|---|---|---|
| H4-EXIT-01 | S3 one-shot process profile 与批准 descriptor mapping | PROC-07/10/16 | `harness_process.py` `ProcessProfileV1` + `process.make_process_descriptor` | process 51 | PENDING |
| H4-EXIT-02 | 真实 V25 owner→process round trip | PROC-12 | `harness_process_v25.py` + `NativeOwnerExecute` | **仅 2 live cases（H4-06）**：ok lane + payload 往返；PROC-12 仍 `DOCUMENTED/PENDING` | PENDING（scoped；见 §7.2） |
| H4-EXIT-03 | 身份、exact wire、可信启动 | AUTH-08、PROC-07/14 | `trusted_roots` + `make_auth(owner,fence)` | H4-06 2 cases；process_live 17 | PENDING |
| H4-EXIT-04 | timeout 处理 | PROC-08 | `harness_process_runner` 超时强杀 | process_live 17（含 timeout）；process_session 25 | PENDING（本地 transport） |
| H4-EXIT-05 | cancel 处理 | PROC-08/11 | `HarnessProcessSession` cancel | process_session 25 | PENDING（本地 transport） |
| H4-EXIT-06 | crash 处理 | PROC-08、CR-07 | 同上 | process_live 17（含 crash）；R2 F06/F07 为 **Harness dispatch** 层 child crash（非 S3 process lane） | PENDING |
| H4-EXIT-07 | unknown/reconcile | PROC-08、DEBT-10 | session reconcile（不执行） | process_session 25 | PENDING |
| H4-EXIT-08 | cleanup 收尾 | PROC-11、TD-03 | 20 cleanup debt writer | teardown 1624；cleanup debt 112 | PENDING |
| H4-EXIT-09 | 零自动重试 | DEBT-09、IDEM-10、PROC-03 | session 状态机 | process_session 25 | PENDING |
| H4-EXIT-10 | 无 DB 事务内外部 IO | PROC-05/06 | subprocess/owner 在事务外 | process_v25 11 | PENDING |
| H4-EXIT-11 | 二进制 state 表示与结果归一化 | PROC-16 | frame base64 + `tool_result_records.normalized_value` | H4-06 2 cases | PENDING |
| H4-EXIT-12 | 不新增 V25 顶层字段、不把裸 CBOR 交给 process | PROC-07/15 | frame 封装在 `process_invocation` | process_v25 11 | PENDING |
| H4-EXIT-13 | 真实 native owner evidence 与 process gate | PROC-12、G5-15 | `NativeOwnerExecute` + `PermitAuthorityTransport` | H4-06 2 live cases | PENDING（scoped） |

---

## 4. PENDING 汇总

| 分类 | 行数 | 说明 |
|---|---:|---|
| HM 阶段退出行总数 | **56** | H1 15 / H2 13 / H3 15 / H4 13（本次实跑 `grep` 计数一致，exit 0） |
| 保持 `PENDING` | **56** | 无一条取得当前候选机器绑定 |
| 其中「目标命令按字面不存在」 | **45** | H1 **10**（EXIT-04/06/07/08/09/10/11/12/13/15 → `test_g5h_registry.py`）、H2 **9**（EXIT-01/02/04/06/07/08/10/11/12 → `test_cordis_harness.py`）、H3 **13**（EXIT-01–05 → `test_cordis_harness.py`；EXIT-06–12/15 → `test_cordis_harness_inverse.py`）、H4 **13**（全部 → `test_cordis_harness_process.py`）。由脚本对 §24 的 `Target command` 列逐行解析 + `Path.is_file()` 判定，见 §2.2 |
| 目标命令存在（11 行） | 11 | H1-EXIT-01/05（`accept --profile g5h`）、H1-EXIT-02（`test_g5_registry.py`）、H1-EXIT-03（`test_contracts.py`）、H1-EXIT-14（`test_stream_append.py`）、H2-EXIT-03/05/09/13、H3-EXIT-13/14 |
| 其中「实现缺失」 | 1 | H3-EXIT-05（observe 执行路径） |
| 其中「被 open 偏差阻塞」 | 3 | H1-EXIT-13 / H3-EXIT-12（`D-G5H-03` STR-21）、H2-EXIT-08（`D-G5H-04`） |
| 可转 PASS 的行 | **0** | — |

补充口径：45 行全部来自 4 个 §24 目标文件（`test_g5h_registry.py`、`test_cordis_harness.py`、`test_cordis_harness_inverse.py`、`test_cordis_harness_process.py`）；§2.2 另 3 个缺失文件（`test_stream_contract/terminal/cursor.py`）只出现在 §26 未来命令区，不承载 §24 行。

HM 矩阵本体：文档 §28 自报「矩阵行总数 337」、`PENDING 334 / PASS 3 / FAIL 0`；本次按 `^\| [A-Z]+-\d+ ` 在 §4–§23 内可解析 **316** 行（`FROZEN 265 / DOCUMENTED 36 / INCOMPLETE 15`，含 `LANG-13`/`LANG-14` 各两行）。差额属 §28 计数口径问题，已列 §9.2 N-6，不在本文擅自改数。3 条 PASS 为 **MIG-02、MIG-03、MIG-10**（本次 `grep '\| PASS \|'` 实跑确认，exit 0），均为 H1 时点的迁移登记结论，且 MIG-03 的目标文本 `g5h 精确 1–5,7–18` 已被后续版本演进覆盖（见 §11.1）。

---

## 5. R1 范围表（保留 scoped acceptance 与最终 18/18）

**范围：** durable S1 **tool dispatch** idempotency。**不含** observe、inverse/teardown 真实 Cordis authority、H4 异常 lane、G8-S §14、worker 生产接线、retention、新 migration、冻结 SQL 修改。

| 项 | 结论 | 边界 |
|---|---|---|
| R1-01..R1-18 | **18/18 PASS**（最终，R1-FIX-04） | 候选绑定：`v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json`（**ignored**，非仓库工件） |
| 首轮 R1-18 | **BLOCKED**（17 PASS / 1 BLOCKED，`dispatch_live` exit 2） | **历史**；由 R1-FIX-02 committed fixtures 关闭，不得作为当前失败计数 |
| 核心 gate | 16 条 exit 0 | 计数见 r1-review §8.4 / closeout §9.2 |
| Stage 回归 | 13 条 exit 0 | 含 `lifecycle 138 live`、`process_v25_live 2` |
| verdict | **ACCEPT**（r1-review §9.1） | — |
| 未闭合（R1 内） | R1-A5-P（部署 grant，fail closed）、R1-F4（`run_stream_state` 生产 writer）、R1-F3（canonical replay 约束） | 见 §6.3 对 F4 的 R2 后继 |

**R1 → HM 的映射限制：** R1 的机器证据绑定 R1 的 18 行，**不是** HM 的 MIG/CR/IDEM 行。R1 明确「不关闭任何 H 阶段」（HM §R1 段、final acceptance §6/§7）。本文据此不把 R1 的任何计数上抬为 HM 行 PASS。

---

## 6. R2 范围表（各条各自范围，不做整体外推）

**范围：** 显式 opt-in 的 `Cordis driver → RuntimeWorker → HarnessGateway → R1 T1/T2 → G5 → Cordis settlement` 闭环 + worker 级故障矩阵。**不含** production activation、H1–H4 关闭、listener/observe/inverse/teardown、H4 异常 lane、retention、锁优化。

| 项 | 结论 | 范围限定 |
|---|---|---|
| R2 总体 | **PASS ACCEPTED at `2c565132`**（r2-conformance / r2-pass-evidence，Oracle re-review ACCEPT FULL R2 PASS，zero blockers） | `PASS ≠ production activation` |
| F01/F05 | PASS | 依赖 `_committed_replay`；F05 为 T2 ACK loss 后 `stop_recovery` |
| F02/F03 | PASS | 并发 / 双 Worker；`claim_busy` → no work |
| F04 | PASS | T1 commit ACK loss，prepared-only、0 receipt |
| **F06/F07** | PASS | **child-crash fixture**：子进程真实 `os._exit(17)`（prepared 后 / execute 后） |
| **F08** | PASS | **正式 claim 重领**：`2c565132` 经 `advance_v2` 正式 claim 路径（lease 到期、attempt/fence 1→2、旧 token `stale_claim`） |
| F09/F11/F12/F13/F15 | PASS | stale/forged、`57014`、缺 A5-P（42501）、stream 缺失、非 IDLE |
| **F14** | PASS-by-**invariant** | `guard_immutable`：contribution identity/inverse 不可变；release 被 live pin 阻挡。**无运行时负例**（需违反 schema） |
| **F16** | PASS | **不可验证 replay 后停止**：settle 后 owner 缺失 → `stop_recovery`，不 replay |
| **F17** | PASS | **composed projection-only recovery**：`test_harness_runtime_f17_live.py`（10 checks），真实 `NativeOwnerExecute` V25 settle + 中断 + fresh opt-in Harness worker + `SettlementProjectionWriter`；零 Harness start/send、无第二次 V25 settle |
| **F18** | PASS | **限定样本性能观察**：8 workers × 5 runs（148.3/149.5/262.9/160.4/273.7 ms，p50 160.4、p95 273.7）；不设阈值、不外推吞吐 |
| R2-FIX-01..06 | DONE | 见 r2-conformance §R2-FIX 与 r2-08-fix-status |
| Smoke 计数 | default 23 / ACK2 34–37 / ACK3 30 / trap 18 / non-IDLE 25 / nostream 18 / denied 19 / crash 41–49 | 同一场景在不同候选上的计数不同，**不合并分母** |
| 未声明 | 无 production activation、无 H1–H4 关闭 | — |

### 6.1 R2 内部矛盾（必须纠正的指针）

| 文件 | 矛盾 | 处置 |
|---|---|---|
| `v29-g5h-r2-conformance.md` L3 vs L51 | L3「R2 PASS ACCEPTED at `2c565132`」↔ L51「**no R2 PASS**」 | L51 系 pre-accept 模板残留。已在本 worktree 改为「no production activation, no H1–H4 closure; R2 PASS accepted at `2c565132`」（§9.1 C-1） |
| `v29-g5h-r2-07-residual-ledger.md` L25–30 | 「**Residual (not PASS)**」标题下 F17 行为 **PASS**，并有空占位行 `| — | — | — |` | 标题与内容互斥。已改为「Residual history (reclassified)」并删空行（§9.1 C-2） |
| `v29-g5h-r2-08-fix-status.md` L3 vs L5–14 | L3「Oracle review: REQUEST CHANGES. R2 PASS remains withheld.」↔ 表内 A–E/G 全 **DONE** | 该文件是 `45b7a65f` 之后的**历史快照**（早于 R2-A freeze 与最终 accept）。已加历史标注（§9.1 C-3） |
| `v29-g5h-r2-08-fix-status.md` L13 vs L25 | L13「F17 OPEN / NOT VERIFIED」↔ L25「F17 covered by `test_harness_runtime_f17_live.py`」 | 同文件内自否。保留 L13 为历史、指向 L25 与 §6 F17 |
| `v29-g5h-r2-08-fix-status.md` L22–26「Remaining blockers」 | 三条均已被后续提交关闭（FIX-E → `fef46fd1`；F17 → `3d965089/107716ca/30029692`；FIX-G → `fb9f01da`/`dd731397`） | 标注为已关闭并给提交指针 |
| `v29-g5h-r2-08-oracle-review-final.md` | 「REJECT (R2-A)」针对候选 `8baf8116` | **历史**：该候选被后续修复取代，最终 verdict 见 r2-conformance。已加历史标注（§9.1 C-4） |
| `v29-g5h-r2-pass-evidence.md` L8 | `applied=1,2,3,4,5,7..24 probe=24` | 在 `2c565132` 上 `G5H_REQUIRED` 末位为 24（正确），但 probe **INSERT 字面量已是 25**，`probe=24` 只是未同步的打印串（`6d32dabd` 移 INSERT 未移打印）。已加注（§9.2 C-5），并在 B7 列为「probe 标签与实现不同步」的文档修复 |

### 6.2 R2 与 HM 的关系

R2 的 18 条 F 行与 E01–E09 **不映射**到 HM 的 56 条阶段退出行；R2 明确未做 H1–H4 关闭。R2 可为 HM 提供**候选级回归依赖输入**（如 H2-EXIT-10/11 的故障注入证据），但在 A3 坐标绑定前不作为 HM 行证据。

### 6.3 R1-F4（`run_stream_state` 生产 writer）的 R2 后继

R2-01 落地 migration 22 `v29_cordis.run_stream_ensure(bytea)`（本次静态核对：`v29/cordis/schema_v8_r2.sql:14`，owner `v29_cordis_executor`），即 R1-F4 所述缺口已有**实现**。但：
- R1 closeout §9.5 仍把 F4 列为剩余风险（该文件早于 migration 22 的最终定稿表述）；
- 本轮无当前候选 live 绑定证明「首次 admission 前必存在」。

因此本文记为：**实现已存在、正式关闭证据待绑定**（B7-4）。

---

## 7. H4 / late audit / retention 对账

### 7.1 H4 closeout 首尾过期表述

`v29-g5h-h4-closeout.md` 存在**首尾与中段互斥**：

| 位置 | 原文要点 | 实际 |
|---|---|---|
| §1 结论第 2、3 条 | 「transport 是本地 `subprocess`，**不是 V25 owner**；未走 obligation/boundary/evidence/settle」「H4 的真实 V25 owner 退出条件**不满足**（D-G5H-20）」 | 已被 H4-06 取代 |
| §3 退出清单 | 「真实 V25 owner：**通过**（H4-06：harness frame 经 NativeOwnerExecute，2 live cases）」 | 与 §1 冲突 |
| §4 | 「D-G5H-20 **已解决**」 | 与 §1 冲突 |
| §5 建议 1 | 「若要完成 H4：接 V25 `v25_process` 的 owner 执行链，**或**明确把 subprocess 标为非生产并重裁 H4」 | 过期建议 |

处置：§1 第 2/3 条与 §5 建议 1 标为 `[STALE pre-H4-06]`，并在 §7.2 补 H4-06 的 lane/版本/obligation 路径（已写入该文件，§9.1 C-6）。

### 7.2 H4-06 的 lane、版本与 obligation 路径（补齐审计要求）

来源：`v29/tests/test_harness_process_v25_live.py`（本次逐行核对）。

| 维度 | 实际取值 |
|---|---|
| gate | `v29/tests/test_harness_process_v25_live.py`，**2 cases**（`owner->adapter ok`、`payload round-trip through owner`），exit 0（R1-FIX-03 后） |
| **lane** | S3-process lane 的 **ok 分支**：`HarnessProcessAdapter`（`ProcessProfileV1`）+ `invoker=owner_execute`；**不含** timeout/cancel/crash/unknown 的 V25 分支 |
| 身份 | `CREATE ROLE v29h4_*` + `GRANT v29_exec_owner`；`v29_exec.owner_incarnations(owner_id='owner-h4-v25', fence='fence-h4-v25', generation=1, deadline 60000, margin 1000)` |
| **版本（迁移 profile）** | `migrations._load_step_registry(profile="g3")` → `1,2,3,4,5,7,8`（**不是** `g5h`；该 gate 不消费 17–25） |
| 引擎 | 无 wasm guest；artifact 是 Python wrapper 脚本，解释器为 `test_g3_process_wire.gc06_fd_capable_python()`（G3 的 fd-capable python） |
| **obligation 路径** | `native.make_obligation_create_envelope(execution_id, POLICY)`（`compensation_policies.policy_version='g3'`, `unknown_safe=true`, `approval_required=false`）→ `process.attach_process_invocation(envelope, invocation)` → `native.NativeOwnerExecute(PermitAuthorityTransport(conn), trusted_roots=[root, interpreter_dir]).execute(record, native.make_auth(owner,fence), evidence_dir, envelope)`；`native.build(with_custody=True)` |
| 结果断言 | 只读 `v29_exec.tool_result_records.normalized_value`（`external_execution_id` + `attempt=1`），断言 frame base64 往返；随后 `conn.rollback()` |
| **未断言的环节** | obligation 的 **settle/compensation 终态**、evidence/boundary 的逐项字段、`boundary ACK`、cleanup；即 H4-06 证明的是 **create→execute→tool_result promotion→frame 往返**，不是完整 settle 链 |

**结论：** `D-G5H-20` 的 resolved 只在「harness frame 经真实 `NativeOwnerExecute` 执行」这一层成立，且限于 **2 个 ok 分支 case、`g3` profile、无 guest**。G7 若采用 external continuation，**不能凭 H4 标题选证据**（与审计一致），须按 §7.2 的路径逐项补证。

### 7.3 D-G5H-03 / 04 / 06 / 14 逐项核对（保持原状态）

| ID | 台账状态 | 本次核对 | 结论 |
|---|---|---|---|
| **D-G5H-03**（late audit vs terminal 拒绝） | `open（WP0/H1）` | 18 已实现 `audit_only` 字段语义（`schema_v4_harness.sql`：`audit_only` 必须 boolean；主 append 路径要求 `audit_only=false`）；但矩阵 **STR-21 = `INCOMPLETE`**（七条件含历史 binding/审计权限/锁图），**STR-22/STR-24/BAR-13 仍 PENDING**，`BAR-13` = `INCOMPLETE`；WP0 锁图未闭合 | **保持 `open`**；关闭所需的 `STR-21` 机器证据仍缺 |
| **D-G5H-04**（G5 receipt 无归因） | `open（H2）` | **G5-07 / G5-08 两条矩阵行 `INCOMPLETE`**；**AUTH-03 为 `FROZEN` 文档状态 / `PENDING` 机器状态**（三者均无当前机器证据）；`step_execution_id` 已在 R1 路径断言（R1-09/R1-14）但不足以满足「联合身份 + 无伪造结算」 | **保持 `open`**；不得以 R1 计数关闭 |
| **D-G5H-06**（§13.4 无 G5H/G8-S 路径） | `open（正式裁决）` | **BOUND-03 / MIG-14 仍 PENDING**；主设计 §13.4 未修订 | **保持 `open`**；属 B7/正式裁决 |
| **D-G5H-14**（claim-first，claim 失效不 replay） | `documented` | H1-03 基线测试已把顺序固定；R1 的 replay 规则是其实现约束；R2 F16「不可验证 replay 后停止」与之一致 | **保持 `documented`**；不得写成 resolved |
| retention 删除 | 关闭 | 本轮无任何 retention 改动；final acceptance §3 明列「继续关闭，等 owner freeze」 | **保持关闭** |

---

## 8. H0/H2 合同项逐行绑定（D-G5H-02/05/07/08/09/11/12/13/14）

| ID | 台账状态 | 可绑定的 HM 行（当前实现） | 该行状态 | 仍缺什么 |
|---|---|---|---|---|
| **D-G5H-02**（连续 `entity_seq` vs 固定 P1–P7） | `documented（H1）` | `ATT-02`、`ATT-19`、`ATT-20`、`ATT-21`、`ATT-22`（18 `harness_attempt_fold` 已实现显式 fold） | 5 行全 `PENDING`（`FROZEN` 合同） | 五行的「合法链 → 正确状态」「非法链 → `integrity_error`」负例在绑定候选上的实跑；现仅有历史 `test_harness_attempt.py` 3238/3242 |
| **D-G5H-05**（inverse descriptor 收窄） | `documented（H3）` | `INV-01`、`INV-02`、`INV-03`、`INV-14`、`INV-19`（`harness_inverse.py` closed-op 已实现） | 前四条 `PENDING`，`INV-19` `DOCUMENTED` | closed-op 之外的「任意 descriptor → `refused`」负例；扩展需 H3 单独变更申请 |
| **D-G5H-07**（17/18/probe 时序） | `open（WP1/H1）` | `MIG-02`/**PASS**、`MIG-03`/**PASS**、`MIG-10`/**PASS**（历史时点）、`MIG-12`/`MIG-13` **PENDING** | 3 PASS + 2 PENDING | `MIG-12`（17+18 联合 profile 跨阶段向量）、`MIG-13`（三时间点串行）缺当前绑定；MIG-03 文本 `1–5,7–18` 已过期 |
| **D-G5H-08**（claim token 未显式携带） | `open（H2）` | `AUTH-07`（FROZEN）、`AUTH-10`（**INCOMPLETE**）；实现侧 `harness_runtime_identity.py` + R2-FIX-02「caller claim token required」 | `PENDING` | `AUTH-10` 的 negative：无完整 token 尝试结算 → `refused`/`stale_claim` 的当前候选实跑 |
| **D-G5H-09**（catalog UUID vs digest） | `open（H2）` | `DIG-16`（**INCOMPLETE**）、`G5-18`（**INCOMPLETE**） | `PENDING` | 真实 catalog UUID + descriptor + digest 绑定的当前候选证据；演进到 migration 23 `identity_get_v2` 后需重新绑定 |
| **D-G5H-11**（H2 拆 H2a/H2b） | `documented` | H2a：`H2-EXIT-01..11/13`；H2b：`H2-EXIT-12` + WP1 listener live 28 | 全 `PENDING` | H2b 的 live 五模式虽由 WP1 补足，但 `H2-EXIT-12` 目标命令不存在、且 `ATT-30`（profile/lane 一致，含 S3 仅 H4 获准后启用）未绑定 |
| **D-G5H-12**（advisory 白名单收窄） | `documented（H1-pre）` | 无独立 HM 行；由 `GRD`/`STR` 的 guard 行承载 | — | 已由 `test_stream_registry.py` 4 负例 + `test_stream_append.py` 789 覆盖（历史）；HM 无对应专属行，建议 §24 不新增行（H0 合同已冻结） |
| **D-G5H-13**（`run_stream_append` 六 kind vs Harness 事件） | `open（待 H1 裁决）` | `STR-*` 族 + 17 `run_stream_project_entry`（D-G5H-15 追加实现） | `PENDING` | 「不得把 append 描述符冒充 Harness 事件」的负例；H1 裁决记录缺失（台账仍 open） |
| **D-G5H-14** | `documented` | `H2-EXIT-10`、`IDEM-*`、R2 F16 | `PENDING` | 历史 replay 授权身份尚未新增（若 H2 决定需要） |

**补充绑定（审计要求 D-G5H-15/16/18/19/20/22）：**

| ID | 状态 | 应绑定的 HM 行 | 行状态 | 备注 |
|---|---|---|---|---|
| D-G5H-15 | resolved（H1-04） | `GRD-01/02/09` | `PENDING` | 函数清单：`harness_event_append`、`harness_attempt_fold`、`run_stream_project_entry` 已在 18/17 |
| D-G5H-16 | resolved（H2a-03a） | `AUTH-10`、`AUTH-07` | `PENDING` | context adapter 在 composition 层补齐，非 worker 接口 |
| D-G5H-18 | resolved（migration 20） | `INV-09`、`TD-03`（H3-EXIT-11） | `PENDING` | cleanup debt writer 已存在 |
| D-G5H-19 | resolved（WP2，migration 21） | `INV-09`、`TD-03`、`ATT-17/18` | `PENDING` | `HarnessBindingReader.inverse_event_binding` 17 live |
| D-G5H-20 | resolved（H4-06，scoped） | `PROC-12`、H4-EXIT-02/13 | `PENDING` | 仅 2 live ok cases、`g3` profile（§7.2） |
| D-G5H-22 | resolved（WP1） | H2b live 行（`H2-EXIT-12`） | `PENDING` | `test_harness_listener_live.py` 28 live |

---

## 9. 文档自相矛盾指针与应修正内容

### 9.1 已在本 worktree 修正（uncommitted）

| 编号 | 文件 | 修正 |
|---|---|---|
| C-1 | `docs/reviews/v29-g5h-r2-conformance.md` | 「no R2 PASS」→ 明确 `R2 PASS accepted at 2c565132`；仅保留「no production activation / no H1–H4 closure」 |
| C-2 | `docs/reviews/v29-g5h-r2-07-residual-ledger.md` | 「Residual (not PASS)」标题 → 「Residual history (reclassified)」；删除空占位行 |
| C-3 | `docs/reviews/v29-g5h-r2-08-fix-status.md` | 顶部加历史标注（`45b7a65f` 后快照，早于 R2-A freeze 与最终 accept） |
| C-4 | `docs/reviews/v29-g5h-r2-08-oracle-review-final.md` | 顶部加历史标注（REJECT 针对 `8baf8116`，已被 `2c565132` 取代） |
| C-5 | `docs/reviews/v29-g5h-r2-pass-evidence.md` | 注记 `probe=24` 为未同步打印串（实际 INSERT 25） |
| C-6 | `docs/reviews/v29-g5h-h4-closeout.md` | §1 第 2/3 条与 §5 建议 1 标 `[STALE pre-H4-06]`；补 §7.2 的 H4-06 lane/版本/obligation 路径 |
| C-7 | `docs/reviews/v29-g5h-conformance-matrix.md` | 新增 A4 对账段：56 行全 PENDING + 目标命令映射 + 当前 `1–5,7–25`/hole 6/probe 26 坐标 + LANG ID 冲突 + §29 语言行过期 |

### 9.2 记录但未修（需共享写集或属他线）

| 编号 | 位置 | 应修正内容 |
|---|---|---|
| N-1 | HM §24 `H1-EXIT-01` | 目标文本 `1–5,7–21` → `1–5,7–25`（含 parser-v2 25） |
| N-2 | HM §24 `H1-EXIT-04` | 「unknown 19 正确拒绝」→ probe 26 |
| N-3 | HM §24 全表 `Target command` | 7 个不存在文件需改成实际入口（§2.2 映射） |
| N-4 | HM §29「语言准入」行 | 「S1 = C17 + Rust；MoonBit NO-GO」→ `C17 + Rust + MoonBit（条件准入）`（H5b/H5c 已由用户裁决） |
| N-5 | HM §14 LANG 族 | **`LANG-13` 与 `LANG-14` 各出现两次**（不同内容、同 ID；`LANG-13` 一次 `FROZEN` 一次 `DOCUMENTED`，`LANG-14` 一次 `FROZEN` 一次 `INCOMPLETE`）。需重编号并同步 §28 计数 |
| N-6 | HM §28 | 「HM 文件总行数 818」→ 当前 969；「矩阵行总数 337」与本轮可解析 316 行（18 族 + 退出表 56）口径需重述 |
| N-7 | HM §24 H2b/H3 | 缺 WP1/WP2 后继指针（见 §11.3） |
| N-8 | `v29-g5h-h2b-closeout.md` | 「live claim/settle 未做」「D-G5H-22」已由 WP1 关闭，首段仍为 scoped-closeout 时点表述 |
| N-9 | `v29-g5h-h3-closeout.md` | 「cleanup debt 无 SQL writer（D-G5H-18）」「事件绑定未持久化（D-G5H-19）」已由 migration 20/21 关闭 |
| N-10 | `v29-g5h-h1-closeout.md` §2/§3 | `g5h=1–5,7–18`、probe 19 为 H1 时点，需后继指针 |
| N-11 | `v29-g5h-final-acceptance.md` §6 | 首轮 R1 状态（BLOCKED/未提交）已有 §7 覆盖，但 §6 表格自身无 `[HISTORICAL]` 标记 |

### 9.3 未应用 patch proposal（共享禁写文件）

**P-1：`v29/migrations.py` — `_accept_g5h_registry` / `_accept_g8s_registry` docstring**

现状（`5fd13885`，两处同形）：

```python
def _accept_g5h_registry() -> int:
    """Apply the g5h chain on a scratch cluster, check probe 21, and prove cleanup."""
```

实际行为：函数在 `v29_migrations.schema_migrations` 插入 `VALUES (26, '0026_unknown')` 并断言 `unknown_higher_version`；打印串为 `probe=26`。

建议 patch（**未应用**，两条同改）：

```diff
-    """Apply the g5h chain on a scratch cluster, check probe 21, and prove cleanup."""
+    """Apply the g5h chain on a scratch cluster, check probe 26, and prove cleanup."""
-    """Apply the g8s chain on a scratch cluster, check probe 21, and prove cleanup."""
+    """Apply the g8s chain on a scratch cluster, check probe 26, and prove cleanup."""
```

理由：G6 审计已把该点列为「docstring 写 probe 21，实际断言拒绝 26」；probe 随 catalog max 演进（19→20→21→22→23→25→26），硬编码数字的 docstring 会持续失配。可选更稳写法：`"""Apply the g5h chain on a scratch cluster, reject the unknown probe, and prove cleanup."""`（两个函数同改，不再写死数字）。**该文件属共享写集，本文不写。**

---

## 10. 交 B7（G5H 生产缺口 Deep Plan）

| B7 项 | 缺的行为 | 所需权威 | 验收条件 |
|---|---|---|---|
| **B7-1 observe 执行路径** | 无任何 observe 运行时实现（`v29/runtime/` 无模块、18 无函数）；OBS-01..10 全 `PENDING`，H3-EXIT-05 无实现 | HC §10.2 / §8.6（只读观察、无 permit）；HA §3.4/§5.2（不推 producer、不建 entry/cursor） | 提供只读 observe 入口；证明不创建 claim/permit/stream entry、不推进 producer 水位；正负例在真实 PG 上绑定候选 |
| **B7-2 late audit 完整闭环（D-G5H-03 / STR-21）** | 18 有 `audit_only` 字段，但 STR-21 七条件（历史 binding、审计权限、无冲突槽位、不改 outcome/pin/snapshot/readiness/successor/seal）缺机器证据；WP0 锁图与 terminal trigger 原子性（BAR-13/STR-24）未闭合 | HA §8.3、HC §8.7、HA §13.1 P-04/P-06 | WP0 锁图 + late audit 权限/历史绑定 + append-first/terminal-first 两顺序；`STR-21/22/24`、`BAR-13`、`CR-10`、`ATT-17/18` 取得合格证据 |
| **B7-3 G5 receipt ↔ Harness attempt 归因（D-G5H-04 / AUTH-03 / G5-07 / G5-08）** | `step_execution_id` 已在 R1 路径断言，但「effect/run/pin/episode/artifact 联合身份 + 无伪造结算」无当前证据 | HC §3、§5.3、§13.3 | H2-EXIT-07/08 的正负例（三独立合法 ID 交叉拼接 → `association_unverified`，零 settlement） |
| **B7-4 `run_stream_state` 生产 writer 正式关闭（R1-F4）** | migration 22 `run_stream_ensure` 已实现；缺「首次 admission 前必存在」的当前候选 live 证据与 R1 closeout §9.5 的状态回写 | R2 plan §2 C 裁决；G8-S/run 生命周期 | 真实 run 路径证明 stream state 在 admission 前幂等存在（重复/并发只一行），并回写 R1-F4 状态 |
| **B7-5 H4 全 lane（timeout/cancel/crash/unknown/reconcile）经真实 V25 owner** | H4-06 只覆盖 ok 分支 2 cases（`g3` profile、无 guest）；H4-EXIT-04..07/09 的 V25 分支只有本地 subprocess 证据 | HC §13.1/§13.3（S3）；LANG-12 | 每条异常 lane 经 `NativeOwnerExecute`；含 obligation settle/compensation 终态断言（H4-06 未断言） |
| **B7-6 H4 obligation settle/compensation 终态** | H4-06 只断言 `tool_result_records.normalized_value` 往返与 `conn.rollback()`；未断言 obligation 终态、boundary ACK、cleanup | HC §13.3；G3 V25 合同 | 证明 create→execute→promote→settle（或 unknown+debt）全链终态，并与 G7 external continuation 复用同一权威 |
| **B7-7 §13.4 G5H/G8-S 路径正式裁决（D-G5H-06）** | `BOUND-03`/`MIG-14` 仍 PENDING；主设计 §13.4 未含 G5H/G8-S 联合 Create/Modify 行 | 主设计 §13.4；HC §16.1/§16.3 | 正式 §13.4 修订覆盖逐路径写集；无授权前禁止生产写入 |
| **B7-8 claim 失效后的历史 replay（D-G5H-14，若 H2 决定需要）** | 当前 claim-first 顺序使 claim 失效后不能 exact replay 历史事实 | HC §9.2 | 新增只读历史身份或调整判定顺序，并同步 HC；负例：伪造历史身份 → 拒绝 |
| **B7-9 A5-P 部署 grant** | `GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime` 为部署前提，代码不执行 | R1-00 A5-P；R2 plan §2 E | 部署文档前置条件 + 缺失时 fail closed（42501 → `execute_denied`/withheld）已有 F12 证据；需正式部署清单 |
| **B7-10 pinned host library provisioning（F-12）** | live gate 从 scratch staging 加载 `libpgagent_wasm.dylib`（`sha256=808fb002…`）；干净 clone 上 live gate BLOCKED | R1 review §8.7 F-12 | 打包 pinned host library 或补齐 offline cargo 闭包；不得因此放宽断言 |
| **B7-11 probe 标签/docstring 与实现同步（P-1 的正式落地）** | docstring 写 21、实际 26；`2c565132` 上打印串 `probe=24` 与 INSERT 25 不同步 | §5 第 1 条（argv 核对） | 去掉硬编码数字或随 catalog max 派生；补一条 registry 断言防止再漂移 |
| **B7-12 HM 目标命令与 §24 表对齐** | 7 个目标命令文件不存在（§2.2）；其中 4 个承载 §24 的行，45 条退出行因此无法按字面执行 | 计划 §5 第 1 条 | 建立「目标命令 → 实际入口」映射并回写 §24/§26，或补建入口文件 |

**不属于 B7（已明确范围外，保留原状态）：** retention 删除（等 owner freeze）、async/resource、`db.write`、JS/TS、额外平台、MOC/OCI 等按各自计划。

---

## 11. 待回写 G5H 记录内容

### 11.1 版本/探针演进标注（HM §24、§28、各 closeout）

| 时点 | `g5h` 版本集合 | probe | 来源 |
|---|---|---|---|
| H1 | `1–5,7–18` | 19 | `v29-g5h-h1-closeout.md` §2/§3 |
| H3 | `1–5,7–19` | 20 | `v29-g5h-h3-closeout.md` §2 |
| H4 | `1–5,7–20` | 21 | HM「H4 实施证据」 |
| WP1/WP2 | `1–5,7–21` | 22 | HM「WP1/WP2 实施证据」 |
| R2（`2c565132`） | `1–5,7–24` | 打印 24 / INSERT **25** | `v29-g5h-r2-pass-evidence.md`、本次 `git show` 核对 |
| **当前 `5fd13885`** | **`1–5,7–25`**（含 parser-v2 25） | **26** | 本次静态实跑 |

回写要求：HM §24 `H1-EXIT-01` 与各 closeout 的版本串需带「时点」标注，不得让任何单一串被读成当前坐标；当前坐标只能引用 §2.1 的三个值。

### 11.2 §24 与 §26 的入口映射

把 §2.2 的「目标命令 → 实际入口」表并入 §24/§26，并注明 `Target command` 一律需在执行前核对 argv（计划 §5 第 1 条）。

### 11.3 WP1/WP2 后继指针（H2b/H3）

| HM 行 | 后继证据 | 计数 |
|---|---|---|
| H2-EXIT-12（`ATT-30`、`G5-15`） | WP1 `test_harness_listener_live.py`（`advance_v2` 正式 claim → settle，`v29_runtime` 登录） | 28 live（五模式 + error/unknown） |
| H3-EXIT-11（`INV-09`、`TD-03`） | WP2 migration 21 `harness_event_bindings` + `harness_bind_event`/`harness_read_binding`；`HarnessBindingReader.inverse_event_binding` | 17 live + 16 unit；probe 22（时点） |
| H3-EXIT-12（`ATT-17/18`、`TD-11`） | 同上（持久 binding）+ `audit_only` 字段 | 仍受 `D-G5H-03`/STR-21 阻塞 |

### 11.4 R2 边界与矛盾纠正（§6.1）

`v29-g5h-r2-conformance.md` 的 `Not claimed` 段、`r2-07` 的 Residual 标题、`r2-08-fix-status` 的历史标注、`r2-08-oracle-review-final` 的候选标注，按 §9.1 C-1..C-5 回写。

---

## 12. 结论与下一项

1. **56 条 HM 阶段退出行全部保持 `PENDING`**，无一条取得当前候选机器绑定；其中 **45 行**（H1 10 / H2 9 / H3 13 / H4 13）因目标命令按字面不存在而不可执行，11 行目标命令存在但未在绑定候选重跑，1 行实现缺失（observe），3 行被 open 偏差阻塞。
2. **当前坐标已固化**（静态实跑，exit 0）：`g5h = 1–5,7–25`、hole 6、catalog max 25、probe 26；docstring 仍写 21（共享文件，只交 P-1）。
3. **R1** 保留 scoped acceptance 与最终 **18/18**，首轮 R1-18 BLOCKED 为历史；**R2** 按各条范围记录（F06/F07 child-crash、F14 invariant、F16 停止恢复、F17 composed projection-only、F18 限定样本、F08 正式重领），并纠正 5 处自相矛盾指针。
4. **H4** 的 resolved 只在「frame 经真实 `NativeOwnerExecute`」这一层成立（2 cases、`g3` profile、无 guest、未断言 settle）；closeout 首尾过期表述已标 `[STALE pre-H4-06]`。
5. **D-G5H-03/04/06 保持 open，D-G5H-14 保持 documented，retention 保持关闭**。
6. **B7 交接 12 项**（§10），其中 B7-1（observe）、B7-2（late audit/STR-21）、B7-5/6（H4 全 lane 与 settle）、B7-7（§13.4）为阻塞 H1–H4 实质关闭的主项。
7. **下一项：** 等 A3 交付 §2.4 的 A3-1..A3-7 坐标后，按 §3 每行的映射在同一候选上重跑，把可绑定的行从 `PENDING` 转出；在此之前不得改任何 HM 行的 `Machine Status`。

---

**本文件不是 gate PASS，不是 H1–H4 关闭，不是 production activation，不构成任何提交或推送授权。**
