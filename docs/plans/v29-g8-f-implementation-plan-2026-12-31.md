# V29 G8-F 实现计划：故障、并发、安全、恢复与 reference freeze（F1 / F2 / F3）

- 日期：2026-12-31
- 基线：本地 `main` = `9aaa0acb`（V29 G8-A + B3-M 已交付并 push）
- 状态：**实施计划**。不含实现、不含 Gate PASS 声明、不含生产启用。
- 执行顺序：**G8-S 先、G8-F 后**。G8-S 的 S0 / S4-full / S6-final-only / S7 产出是本计划 F1/F2 的硬输入。
- 上游权威（本计划不覆盖，只消费）：
  - [G8 交付计划](v29-g8-agent-delivery.md) §C（F1/F2/F3 分母）、§D（G8-A 冻结接口，尤其 §D.2 lane、§D.4 latch/crash、§D.5 S1/S2 文本流合同、§D.6 B3-M）
  - [G8-S 实现计划](v29-g8-s-implementation-plan-2026-12-31.md) §2（非目标）、§3（波次）、§6（证据代数）、§8（交接）、§9（not_run）、§11（未决）
  - [共同合同](../designs/v29-g8-g10-common-contract.md) §1（唯一权威表）、§2（时序与 seal/reader 不变量）
  - [G8–G10 路线图](v29-g8-g10-roadmap.md) §1（DAG）、§3（单写点）、§5（延期决定与四条判据）
  - [主设计](../designs/v29-multilang-cordis-agent-2026-12-09.md) §13.4（G8 写边界）、§16（完成定义第 10–12 条）
  - [持久执行先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md) §0/§7/§9/§10
  - [G8 交付证据台账](../reviews/v29-g8-delivery-ledger-2026-12-31.md)、[A3 独立复核记录](../reviews/v29-g8-a3-independent-review-2026-12-31.md)
  - [保留/恢复底线](../designs/v29-retention-restore.md) §2/§3/§4/§5（RR-001…007）

---

## 0. 一页总览

G8-F 的全部内容是**验证与冻结**，不是新增运行能力。F1 做崩溃/并发/观察者隔离矩阵，F2 做安全/资源/恢复矩阵（含 G8-S 完整矩阵的消费），F3 做独立复核与 reference freeze。三者都不新增持久状态、不新增第二权威、不实现通用 durable execution。

| 波次 | 切片 | 一句话产出 | 动生产代码？ | 独占写集（主） |
|---|---|---|---|---|
| **F0** | 前置事实确认 | 把 G8-S 交付面、Q1/Q3/Q4/Q6、G8-A 冻结面、现有 gate 覆盖写成可审计事实表；缺口即转 `not_run` + 补证任务 | 否 | 本文件 §1.6（单写人回写） |
| **F1a** | crash / concurrency 矩阵 | crash 点 × 三条 effect lane × stream 提交点的向量矩阵；ACK 丢失同身份重读；迟到不二次结算 | 否（仅测试） | `v29/tests/test_crash_matrix.py`（新建）；`v29/tests/fault_child.py`（新建，见 §4.4） |
| **F1b** | observer 隔离 | 每个被消费 seam 的只读观察者零写、不可 drive、快照差分恒空 | 否（仅测试） | `v29/tests/test_observer_isolation.py`（新建） |
| **F2a** | 安全 / 资源矩阵 | 信任根/TOCTOU/executable-mode/凭据/symlink + wasm 与 agent-loop 两级资源上限 + ACL 回归 | 否（仅测试） | `v29/tests/test_security_matrix.py`（新建） |
| **F2b** | 恢复矩阵 | RR-001…007 全向量 + 恢复前零新派发 + 对账后才 reopen | 否（仅测试） | `v29/tests/test_restore.py`（新建） |
| **F3** | 独立复核与冻结 | 两轮 clean 全矩阵 + 教程/runbook/matrix/ledger/final-review + README + 冻结 | 文档 | `docs/tutorials/v29-plugin-authoring.md`、`docs/runbooks/v29-operations.md`、`docs/reviews/v29-{conformance-matrix,deviation-ledger,final-review}.md`（均新建）；`v29/README.md` |

**已核机器事实（非记忆，2026-12-31 于 `9aaa0acb` 只读核对）**：

| 事实 | 证据 |
|---|---|
| HEAD = `9aaa0acb`，工作树含 G8-S/G8/G10 未提交候选文档 | `git log`（HEAD 提交 `v29: deliver G8-A real DeepSeek/Swift joint acceptance with B3-M`） |
| §13.4 的 G8 Create 清单恰好是 4 个测试 + 5 份文档，Modify 只有 `v29/README.md` | 主设计 `:1106-1121` |
| 上述 4 个 F 测试文件**全部不存在** | `v29/tests/test_crash_matrix.py`、`test_observer_isolation.py`、`test_security_matrix.py`、`test_restore.py` 均 absent |
| 上述 5 份 F3 文档**全部不存在**；`docs/runbooks/` 目录不存在；`docs/tutorials/` 仅有 v13 章节目录 | path 检索全零命中 |
| `v29/README.md` 存在（96,917 字节） | 文件属性 |
| G8-S 的 S7 工件**全部不存在**：`test_stream_{backpressure,restore,performance,faults}.py`、`docs/reviews/v29-g8s-*`、`stream_restore_fixture.py` | G8-S 计划 §1.7 否定证据表；本次 path 检索复核一致 |
| `max(MIGRATION_CATALOG)=31`、probe `=32`；17/22/29/30/31 各有 pin/token guard | G8-S 计划 §1.3/§1.4（引 `v29/tests/test_stream_terminal.py:121-123`、`v29/migrations.py:6543-6548`、`:8589-8596`、`:8685-8712`、`:8826-8828`） |
| `g8s` / `g8s-next` / `g8-local-agent` 三个 profile **均已存在**（路线图 §3 与 §D.5 的"待建"是漂移） | `v29/migrations.py:286`、`:290`、`:299`、`:303`；accept 分派 `:12973`、`:13085`、`:13028` |
| 全树**无**由环境变量驱动的通用故障注入开关 | `grep` 全 `v29/tests/`：无 `V29_*`/`*_FAULT` 形态；注入一律为测试内类或构造参数 |
| `v29/tests/` 共 166 个 `test_*.py`；F1/F2 依赖的复用面均已在 `9aaa0acb` 实跑过（见 §1.4） | 目录计数 + 台账 §2 |

**F0 的 probe/矩阵同步义务**：G8-S 会登记 step 32（以及可能的 33），因此 F0 不得沿用“probe 恒为 32”或旧 profile 集合；F0 必须重读 `max(MIGRATION_CATALOG)`、`g8s-next`/`g8-local-agent` 集合、`test_contracts`/`test_stream_*`/`test_g8_joint` 的镜像断言，并把实际值写入 F 的证据。若 G8-S 的 §5.2/§5.3 未完成，F1/F2 只能 `not_run: g8s_matrix_absent`。

**为什么 F 不能先于 S**：[路线图 §1](v29-g8-g10-roadmap.md) DAG 第 5 行写死 `S1…S6 完整语义/WP4 余项 → S7 完整 G8-S → G8-F 的 stream 矩阵/最终冻结`。F1 的 crash 矩阵与 F2 的 restore/security 矩阵需要 S7 产出的**向量编号、故障注入 hook、restore drill 收据格式、证据字段**；自行另造会引入第二套向量编号与第二套证据格式，违反共同合同 §1"不新增第二权威"。

---

## 1. 前置事实确认（F0：G8-F 开工门）

F0 是**只读**波次：不写代码、不改 SQL、不跑真实 provider。它的唯一产出是把下面五张表填成实测值；任一硬输入缺失，对应 F 行只能 `not_run` 并给出补证任务，**不得**假设 G8-S 已完成、不得自造平行格式。

### 1.1 G8-S 硬输入（F1/F2 的输入合同）

取自 [G8-S 计划 §8](v29-g8-s-implementation-plan-2026-12-31.md) 的交接表，逐条给 F0 的核对手段：

| # | 硬输入 | G8-S 交付位置 | F0 核对手段 | 缺失时 F 的处置 |
|---|---|---|---|---|
| S-1 | stream 向量矩阵（§9 全量 + verdict） | `docs/reviews/v29-g8s-conformance-matrix.md` | 文件存在 + 含 `G8S-APP/BP/TERM/RR/SEC` 全组 + 每行有 verdict 与 reason | F1/F2 不得自造编号；相关行 `not_run: g8s_matrix_absent` |
| S-2 | restore drill 收据 + RR 映射 | `v29/tests/stream_restore_fixture.py` + `v29/tests/test_stream_restore.py` + matrix 的 RR 段 | 文件存在；能 `stop → copy → start` 并输出 `restore_method`/`entries_before/after`/`marker_unchanged` | **F2b 整片** `not_run: g8s_restore_drill_absent` |
| S-3 | 故障注入 hook（默认关闭） | `v29/streams/subscriptions.py` 的背压面 + `ChunkLatch`（`v29/streams/sink.py:55-77`）+ S7b 钩子 | 读 hook 签名；确认默认 `None`/关闭；确认不改变运行时信任 | F1a 的 stream 向量、F2a 的收殓失败向量 `not_run` |
| S-4 | 证据字段与脱敏格式 | G8-S 计划 §6 | 逐字段对照本计划 §6；字段名/语义不一致即 STOP | F3 无法"按冻结输入重算" → 拒绝冻结 |
| S-5 | 声明范围文书 | `docs/reviews/v29-g8s-authority-addendum.md`、`v29-g8s-deviation-ledger.md` | 文件存在；含"只做已声明语义"的明文 | F1/F2 越界风险 → 不冻结 |
| S-6 | 四条最小故障判据的实测锚点 | S7b 向量（`G8S-RR/BP/SEC` 组） | 四个计数器可读：`provider_sends`、同身份重读次数、native `settle_committed`、`start_calls` | F1a/F2a 对应行 `not_run` |
| S-7 | 两轮 clean 复现记录 | `v29-g8s-conformance-matrix.md` + `v29-g8s-deviation-ledger.md` | 两轮 `candidate_sha` 与 `dirty_tree_digest` 相同 | F3 拒绝跨候选混证 |

**F0 时的实测状态（2026-12-31）**：上表 S-1…S-7 **全部未交付**。依据：`docs/reviews/` 下不存在任何 `v29-g8s-*` 文件；`v29/tests/` 下不存在 `test_stream_{backpressure,restore,performance,faults}.py`；`docs/runbooks/` 目录不存在。因此 **F1/F2 的现有全部矩阵行在 F0 时刻均为 `not_run`**，这是本计划的合法起点，不是缺陷。

### 1.2 G8-S 未决问题 Q1 / Q3 / Q4 / Q6 的状态

G8-S 计划 §1.8 把六项列为"待确认清单（不得当成已知事实）"，每项带精确 probe 与阻塞波次。截至本计划基线，**Q1 / Q3 / Q4 / Q6 全部未裁决**（G8-S 尚未开工）。它们的 F 侧影响：

| 问题 | G8-S 原文含义 | 阻塞的 G8-S 波次 | 对 G8-F 的影响 |
|---|---|---|---|
| **Q1** | 新增 `AFTER INSERT ON run_stream_entries` 的 `pg_notify` 触发器能否通过 G2 guard 与 role audit | W2a 的 wake 机制选择 | F2a 的"丢弃全部 wake 后 1s 内仍追平"向量：若 wake 裁决为"零 SQL 进程内 hub"，该向量按进程内注入重写；若未裁决 → `not_run: wake_mechanism_undecided` |
| **Q3** | 是否存在不经 `runs.status` 的 terminal 旁路（如 `session_refresh_run` 直接改状态） | W3 的 seal 同事务证明 | F1a 的"seal 覆盖全部 terminal 路径"向量：存在旁路即 **STOP**（不是 not_run），因为会证伪 S5 已声明语义 |
| **Q4** | restore drill 用什么可复现手段（`ScratchCluster` 只有 `create/connect/close/destroy`，无 basebackup/PITR/archive） | W2b / W4 的 restore drill | **F2b 的决定性前置**：Q4 不成立 → 只能 `prefix_replay`，实测证据标 `not_run: pitr_unavailable`，且**不得**宣称"PG 恢复点已验" |
| **Q6** | 性能预算在 scratch PG 上的噪声水平（p95 是否可达 ±20%） | W4 的 perf gate 判据 | G8-F 不自持性能门（属 S7c）；F2a 的资源向量只引用相对判据，不引用绝对毫秒 |

Q2（`runs.status` 写入路径静态枚举）与 Q5（已有 trigger 的反向行锁）同理：G8-F 只消费结论，不重跑 G8-S 的 probe。若 G8-S 用人写文书代替机器值，F0 记 `not_run: g8s_q_unmeasured`。

### 1.3 G8-A 冻结接口与基线真值

F1/F2 只能在**已冻结**的 G8-A 接口上做验证，不得改其字节或 ABI：

| 冻结面 | 位置 | 冻结内容 |
|---|---|---|
| effect lane 路由 | `v29/runtime/effect_lanes.py`；§D.2 接口 `EffectLaneResolver.resolve(run_id, step)` | `legacy` / `v25_model` / `native_tool` 三值；`effect_lanes is not None` 与 `harness_opt_in=True` 互斥 |
| `worker` 的 lane 分流 | `v29/runtime/worker.py:118`（ctor）、`:299`（`drive`）、`:410`（`driver.settle`） | `_drive_v25_model` / `_drive_native_tool` / `_drive_lane_step`；`effect_lanes=None` 时控制流字节不变 |
| settlement probe | `v29/runtime/settlement_projection.py:317` | 四态 `absent / in_doubt / committed / replay`，reason 词表见 `:336-362` |
| crash/latch hook | `v29/native/executor.py:108-113`（`ExecutorHooks`）、`v29/streams/sink.py:55-77`（`ChunkLatch`） | 均默认 `None`；"test-only observation points, they never change what the executor trusts" |
| canonical 双域适配 | `v29/contracts/sql_canonical.py` | 只在 SQL 边界定向适配，不改 `envelope.py`/冻结 SQL/Rust（台账 §1 Oracle 裁决） |
| migration 冻结 | 14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 | 字节 + interior sha256；G8-F **不新增 migration** |

**推论**：G8-F 不占迁移号，不改 probe（F0 时按 G8-S 登记后的实际 `max+1` 读取；规划基线是 32），不触碰任何 guard 分支。若 F 波次发现必须新增 migration 或改冻结字节 → 按用户指令**停并另立裁决**。

### 1.4 现有可复用 gate 的真实覆盖（分母基线）

F1/F2 的绝大多数向量应当**复用**下列已实跑 gate，F 的新增文件只补差量。

| gate | argv | 已记录 cases | 覆盖面（对 F 的意义） | 运行前置 |
|---|---|---|---|---|
| `v29/tests/test_cordis_concurrency.py` | `uv run --frozen python v29/tests/test_cordis_concurrency.py` | 台账未单列；证据行 `[passed] v29 g2 b5 concurrency; cases={CASES}; vectors_pass=0`（`:952`） | c01 install/reconcile/dispose replay；c02 `request_conflict` 竞态；c03–c06 生成/回滚/实体序；`fx.assert_zero_write`（`cordis_b5_fixture.py:1058`）已做快照差分 | 真实 scratch PG |
| `v29/tests/test_harness_crash.py` | 同上形态 | `live=true`（`:1642`） | CR-01…CR-14 分类表（`:50-63`）：tested 6 / partial 3 / not_applicable 4；ACK-loss replay、`unknown`+late audit（events-only）、inverse fold、seal-vs-append 竞态、allocator/entry 全回滚 | 真实 scratch PG，migration 17/18 |
| `v29/tests/test_harness_dispatch_live.py` | 同上形态（自带 `write_evidence`，`:3976-3979`） | 台账未单列 | `StageFailureTransaction`（`:474-511`）在 `dispatched/terminal/execute/cas/advance` 五个命名阶段注入失败并回滚；`CrashBeforeCommitTransaction`；`CrossIdentityTransaction`；`_crash_child.py` 子进程（`:2789`、`:3484`） | 真实 scratch PG；`G5_*` 环境按脚本默认 |
| `v29/tests/test_settlement_projection.py` | 同上形态 | 206 | probe 四态 + 换行 model/tool settlement + 真实 Rust 换行 projection | 真实 scratch PG |
| `v29/tests/test_native_service_live.py` | 同上形态（docstring 明示） | 118 | `ExecutorHooks.after_child_frame_received` 注入崩溃→无 success receipt、无 resend；ACK 丢失同 effect/token 重读、不二次 settle；dispose 拒新调用、`revoked/unknown` deferred；`cached_response_after_revoke`（A3 复核 M5 补齐） | 真实 scratch PG + 真实 Swift child；无网络、无 key |
| `v29/tests/test_g8_joint.py` | 同上形态 | 209 | 断线重连零 `start/attempt/send`；`start_calls=0`；A1/A1-read 只读面 | `g8-local-agent` scratch + 真实 Swift；离线 transport |
| `v29/tests/test_g3_process_security.py` | 同上形态 | 11 | 绝对路径/`..`/symlink 逃逸/symlink 内部/world-writable/group-writable/missing/非普通文件/loose root/空 root/`require_admitted` 抛错（`:31-101`） | 无 PG、无网络（纯本地 fs） |
| `v29/tests/test_g5_executor_budget.py` | 同上形态 | 260（R7） | fresh guest / empty imports / fuel / memory / output / table 硬预算 | `wasm-tools` 1.264.0 必须在 PATH（`:390-393`） |
| `v29/tests/test_g5_executor_firewall.py` | 同上形态 | 211（R8） | trap→trap receipt；cancel/rollback/FATAL 无 ok receipt | `G5_WP5_SCRATCH`/`G5_WP5_TARGET`（`:186-189`，有默认值） |
| `v29/tests/test_g5_executor_trust_chain.py` | 同上形态 | 129（R6/R-R1，双轮） | resolver + pre-guest 信任链 10 步；placeholder cwasm `cwasm_invalid`、entered 0 | `wasm-tools`；scratch |
| `v29/tests/test_g5_trust_chain_matrix.py` | `... test_g5_trust_chain_matrix.py --live`（`:201-203` 强制要求该 flag） | 92（R15） | admission verify/require + 信任链矩阵 | 真实 scratch PG + pinned resolver binary |
| `v29/tests/test_cordis_role_audit.py` | 同上形态 | 4565 | 全函数/ACL inventory | 真实 scratch PG |
| `v29/tests/test_cleanup_debt.py` + `test_cleanup_debt_registry.py` | 同上形态 | 台账未单列；registry gate 断言 probe 32（`:83`） | debt 幂等/非重开/拒绝语义/42501/无直接 DML | 真实 scratch PG |
| `v29/tests/test_g8_read_http.py` | 同上形态 | 300 | 伪身份/错绑定/过期 cursor/零 drive | 回环 HTTP |

**注意（待确认项）**：`test_g5_executor_trust_chain.py` 在 A3 复核中曾出现一次环境性失败（`R11`：`wasmparser 0.264 generation missing: failed to download addr2line v0.26.1`），随后 `R-R1` 双轮恢复。F0 必须在本机复跑确认当前可绿，否则 F2a 的该行记 `not_run: toolchain_unavailable`（沿用 `v29-a3-g5-52-requal-delivery-2026-12-28.md:122` 的 environmental 记录方式）。

### 1.5 F0 事实确认任务与停止条件

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F0-1 G8-S 工件盘点 | 逐条核对 §1.1 的 S-1…S-7（文件存在 + 内容形态 + 一轮实测） | 七项逐条有 verdict；缺失项写明 reason 与补证任务 |
| F0-2 未决问题状态 | 读 G8-S 计划 §1.8 与 §11 的最终版本 | Q1/Q3/Q4/Q6 各有"已裁决 + 结论 + 导出 sha256"或"未裁决"；未裁决即写进 not_run |
| F0-3 冻结面复核 | 重算 14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 的 interior sha256 与 byte 数 | 与 G8-S 计划 §1.4 的 pin 逐一相等；任一不等即 STOP |
| F0-4 复用面实测 | 按 §1.4 表逐条跑一次 argv，记录 `exit/cases` | 全部 exit 0；不绿的项单独标 environmental 或 real-failure，不得混写 |
| F0-5 hook 盘点 | 读 `ExecutorHooks`、`ChunkLatch`、`CordisSqlDriver(observer=)`、`advance(commit=)`、`SqlCordisDriverPort`、`lifecycle_driver.run_once(scanner=)` | 产出"F 需要的注入点 → 现有 hook 是否够"对照表；不够的项写明需新增的最小 hook 与其归属 |
| F0-6 目录与文档基线 | 核对 §0 表中"全部不存在"的 9 个路径 | 结论与本次只读核对一致 |
| F0-7 写集越表判定 | 对照主设计 §13.4 G8 行与 §13.4.1 的"历史表不默认扩大" | 产出 path delta 清单（本计划 §4.4 预置 1 项），并写入 deviaton ledger 的 pre-existing 段 |

**F0 停止条件**：任一冻结 step 的 hash/bytes 变化；G8-S 文书与代码真值冲突且无法用"以代码为准"消解；复用面出现真实失败（非 environmental）；发现 F 必须新增 migration。触发即停并升级为 STOP，不进入 F1。

### 1.6 F0 记录（开工时回写）

> 本节由 F0 执行者（单写人）填写；未填写的行不得视为已确认。
>
> **F0 执行记录（2026-12-31，HEAD=`ed1b9f9b`，只读实测）**：下列值全部来自本机实跑，不是引用旧基线；G8-S 的 `9212a40e` 基线、`max=31/probe=32`、Q1“未裁决”等过期值已按本表替换。

### 1.6.1 S-1 … S-7 逐项 verdict

| 硬输入 | verdict | 实测证据 |
|---|---|---|
| **S-1** stream 向量矩阵 | delivered | `docs/reviews/v29-g8s-conformance-matrix.md` 143 行 / 9033 B / sha256 `7d34bc4b…`；含 `G8S-APP/CUR/BP/TERM/RR/SEC/RESTORE` 全组 35 行，每行有 verdict 与来源 gate；`test_stream_faults.py` 实跑 35 vectors |
| **S-2** restore drill 收据 + RR 映射 | delivered | `v29/tests/stream_restore_fixture.py` 6296 B / `8040d4cd…`（`ColdCopyRestore.drill()` 返回 `restore_method=cold_copy`）+ `v29/tests/test_stream_restore.py` 10144 B / `2cc91a1c…`（28 cases）；matrix 的 `G8S-RR-001/002/003`、`G8S-RESTORE-001` 行 |
| **S-3** 故障注入 hook（默认关闭） | delivered（形态确认） | `v29/streams/sink.py:55-77` `ChunkLatch`（`before_append`/`after_commit` 缺省 `None`，docstring 明示不改 delta 边界与字节）；`v29/streams/subscriptions.py:313-330` `NullWakeSource`、`:354-447` `BoundedFrameQueue.overflowed/backpressure`；`v29/native/executor.py:108-113` `ExecutorHooks` 三个回调缺省 `None`。全 `v29/tests/` 无 `V29_*`/`*_FAULT` 环境开关（`grep` 零命中） |
| **S-4** 证据字段与脱敏格式 | delivered，一致 | G8-S 计划 §6 字段表未改；F 的 §6 与之一一对应（`restore_method/entries_before/after/marker_unchanged`、`payload_digest/byte_length`、`start_calls/attempts_delta/sends_delta/settle_receipts` 等同名同义） |
| **S-5** 声明范围文书 | delivered | `v29-g8s-authority-addendum.md` 29530 B / `5b7c8a69…`（§0 一页裁决 A1–A6+N）、`v29-g8s-retention-addendum.md` 15452 B / `eee9fb9c…`（R-1…R-7）、`v29-g8s-deviation-ledger.md` 6086 B / `1daaeefd…`；三份均含“只做已声明语义/不宣称生产恢复”明文 |
| **S-6** 四条最小故障判据锚点 | delivered | 见 §1.6.4 的真实计数器清单：`provider_sends`（gateway 自增）、同身份重读次数（`requests` 行数）、native `settle_committed`（`NativeGatewayStats`）、`start_calls`（`v29_cordis.requests` 实表）。矩阵 `G8S-BP-003/004/005`、`G8S-SEC-004` 已用其锚点 |
| **S-7** 两轮 clean 复现记录 | delivered | matrix §4：两轮 `candidate_sha=9212a40e`、code digest `275785af…` 相同；`accept --profile g8s/g8s-next/g8-local-agent` 各两轮 exit 0、probe 34 |

### 1.6.2 Q1 / Q3 / Q4 / Q6 的当前结论

| 问题 | verdict | 实测结论与证据 |
|---|---|---|
| **Q1** wake 形态 | 已裁决 → 可复现 | 选 additive `pg_notify` trigger（step 32，`AFTER INSERT ON run_stream_entries`，`EXCEPTION WHEN others` fail-open，fallback poll 兜底）。证据：authority addendum §5/§5.2；`G8S-BP-003` 丢 100% wake 后 fallback `<1s`（实测 ≈23.7ms）；`test_stream_backpressure.py` 102 cases |
| **Q3** terminal 旁路 | 已裁决 → 无旁路 | terminal 状态写者只有 frozen `run_seal`(step 7) 与 `session_refresh_run`(step 9)，两者都不触碰 step-17/29 append seam；`test_stream_terminal.py` 静态枚举 + 272 cases（含两连接同事务可见性）。F1a 的“seal 覆盖全部 terminal 路径”按 PASS 消费，不另造枚举 |
| **Q4** restore 原语 | 已裁决 → cold-copy 可得、PITR 不可得 | `stream_restore_fixture` 实测 `restore_method=cold_copy`、`restore_elapsed_ms≈622`；`ScratchCluster` 仍无 basebackup/archive → PITR/生产恢复点 `not_run: pitr_unavailable`（继承 `D-G8S-RESTORE-002`），**不得**宣称 PG 恢复点已验 |
| **Q6** 性能噪声 | 已裁决 → 噪声可接受 | `test_stream_performance.py` 671 cases：`env_noise_pct≈10.1%`（<20%），control p95≈1.1ms、read p95≈10.7ms；G8-F 不自持性能门，F2a 只用相对判据 |

**消费规则**：Q1/Q3/Q4/Q6 已闭，F1/F2 不再写 `wake_mechanism_undecided`/`pitr_unavailable` 之外的 Q 类 not_run；`pitr_unavailable` 仅用于“生产恢复点/PITR”措辞，不用于 cold-copy 本身。

### 1.6.3 冻结面 15 个 step 的实测 interior sha256 / bytes

复算方法：`migrations._load_step_registry(profile="current")` → `step.buffer` 的 `sha256(utf-8)` 与字节数；同时与模块内 guard 常量逐一比对。**全部相等，无 STOP**。

| step | name | interior sha256 | bytes | 对照 pin |
|---|---|---|---:|---|
| 14 | `0014_wasm_admission` | `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d` | 91581 | guard/token（本步无独立 sha 常量） |
| 17 | `0017_cordis_durable_run_streams` | `e33d4136e46f8ab5ac6e6d80113a6a022aa0eb9e15ee2e08256d714c81705bdc` | 32832 | `G8S_STREAM_GUARDED_STEP_SHA256` = `stream_ddl_manifest.json` ✓ |
| 18 | `0018_cordis_harness_attempts` | `0b9ae9f92e4ee0dbbacb6a4ad623e230f8083632195affbe1cf54e0349fa5621` | 56686 | `G5H_HARNESS_GUARDED_STEP_SHA256` ✓ |
| 19 | `0019_cordis_episode_snapshots` | `7e62d003883d8e48193d7e3102fc9181b8273f44ffbd895b2e7041e32df6ef7b` | 11869 | `G5H_EPISODE_GUARDED_STEP_SHA256` ✓ |
| 20 | `0020_cordis_cleanup_debt` | `ac291b90913a7572d3a352f121a9e015dcfcf8e309a76d132075071ef3e66949` | 8837 | `G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256` ✓ |
| 21 | `0021_cordis_harness_event_bindings` | `01db89aa11d6714bdc876d7229aee65add62772fa5cb5a26f21cb603432dae9c` | 6155 | `G5H_BINDING_GUARDED_STEP_*` ✓ |
| 22 | `0022_cordis_runtime_prerequisites` | `ce171a6799bf7c6a056444eede5f569371862eb3c8ec50273ef0875dbc2fa333` | 6150 | `G5H_R2_GUARDED_STEP_*` ✓ |
| 23 | `0023_cordis_install_artifact_binding` | `0f8fdd9dd9865626f4c2011caa32472bf87872d336c326aecf7a728db69241d7` | 8151 | `G5H_INSTALL_BINDING_STEP_*` ✓ |
| 25 | `0025_wasm_parser_v2` | `f00865090d5024295f91c8e55282a1c983be00b88751f0495efc2446cffba04e` | 26134 | `PARSER_V2_GUARDED_STEP_*` ✓ |
| 26 | `0026_wasm_host_import` | `d36ce7363bde09f31f3cf419bea23276ced5c38b06cdd365d6e88d4582dade2e` | 47960 | `HOST_IMPORT_GUARDED_STEP_*` ✓ |
| 27 | `0027_wasm_host_admission` | `665d137a090ebf3d913cf008cec062e7354b76a16701112ecad9888a1569c827` | 35989 | token guard（无 sha 常量） |
| 28 | `0028_wasm_host_identity` | `a86f6595403b75991c80dd57aa441bf140be1bf18112bd284c97a08090e00e49` | 5489 | token guard（无 sha 常量） |
| 29 | `0029_cordis_model_text` | `4df7fa8ac355cbbc8674a06d0f71821eb1ba2fe3187b2f602f36400c5b62c7b5` | 17742 | `G8S_MODEL_TEXT_STEP_*` ✓ |
| 30 | `0030_cordis_terminal_seal` | `53f7adc00ed49b58267cff183c566c4182cd609229ff2ac0209af9ec2a5c7408` | 5308 | `G8S_TERMINAL_SEAL_STEP_*` ✓ |
| 31 | `0031_cordis_native_service_v1` | `505ec736b804b39bc70f31e0899bfecee12c04ea1e5afe025fd336fb177bd842` | 79536 | `G8S_NATIVE_SERVICE_STEP_*` ✓ |

编号真值（实测）：`max(MIGRATION_CATALOG)=33`、probe `34`；`g8s-next = 1..25,29,30,32,33`；`g8-local-agent = g8s-next ∪ {31}`；保留洞仍为 `{6}`。G8-F 不新增 migration、不改 probe。

### 1.6.4 §1.4 复用面实测（本机、当前 HEAD、真实 scratch PG）

| gate | argv（前缀 `uv run --frozen python`） | exit | cases |
|---|---|---:|---:|
| `test_g3_process_security.py` | `v29/tests/test_g3_process_security.py` | 0 | 13 |
| `test_cordis_concurrency.py` | `v29/tests/test_cordis_concurrency.py` | 0 | 493 |
| `test_cordis_role_audit.py` | `v29/tests/test_cordis_role_audit.py` | 0 | 4565 |
| `test_harness_crash.py` | `v29/tests/test_harness_crash.py` | 0 | 115 |
| `test_harness_dispatch_live.py` | `v29/tests/test_harness_dispatch_live.py` | 0 | 18 live cases（`pass=18 fail=0 blocked=0`） |
| `test_settlement_projection.py` | `v29/tests/test_settlement_projection.py` | 0 | 206 |
| `test_native_service_live.py` | `v29/tests/test_native_service_live.py` | 0 | 118（static=10 live=108） |
| `test_g8_joint.py` | `v29/tests/test_g8_joint.py` | 0 | 209 |
| `test_g8_read_http.py` | `v29/tests/test_g8_read_http.py` | 0 | 300（`live=false`，先例） |
| `test_g8_model_adapter.py` | `v29/tests/test_g8_model_adapter.py` | 0 | 684（`not_run=0`） |
| `test_cleanup_debt.py` | `v29/tests/test_cleanup_debt.py` | 0 | 924 |
| `test_contracts.py` | `v29/tests/test_contracts.py` | 0 | 400 |
| `test_g5_executor_budget.py` | `v29/tests/test_g5_executor_budget.py` | 0 | 264 |
| `test_g5_executor_firewall.py` | `v29/tests/test_g5_executor_firewall.py` | 0 | 221 |
| `test_g5_executor_trust_chain.py` | `v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 |
| `test_g5_trust_chain_matrix.py` | `v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | 92 |
| `test_g5_role_audit.py` | `v29/tests/test_g5_role_audit.py --live` | 0 | 542 |
| `test_g5_executor_role_audit.py` | `v29/tests/test_g5_executor_role_audit.py` | 0 | 114 |

**F0-4 判据**：18/18 exit 0，无 real-failure。A3 记录的 `test_g5_executor_trust_chain.py` R11 环境性失败在本 HEAD 未复现。

### 1.6.5 环境前置修复（env_restore，非仓库改动）

2026-12-31 旧里程碑 scratch 清理（`v29/.scratch/_archive/2026-12-31/manifest-2026-12-31.json`）删除了三个 gate 依赖的预构建工件，导致首轮 F0-4 出现 5 个非 0：

| 工件 | 原缺失症状 | 恢复来源 | 恢复后校验 |
|---|---|---|---|
| `v29/.scratch/g5-spikes/dig-surface/corpus/**` | `trust-chain fixtures are present` / `surface fixtures are present` | sibling worktree `rp-agent-dabb46de-agent`（同仓，非本任务分支） | `v29_core_impl_b.embedded.wasm`=`e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`（=`test_g5_resolver_pin.PINNED_SAMPLE_ARTIFACT`）、`v29_core_impl_b.wasm`=`24daf9b2…`；1.3 MB |
| `v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver` | `resolver_build_failed`（offline vendor 仅 `anyhow 1.0.105`，Cargo.lock 锁 `=1.0.103`） | 同上 sibling worktree | sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507` / 2627568 B，与 `resolver_manifest.json` 完全一致（`verify_binary` 通过） |
| `v29/.scratch/h5-moonbit/toolchain/moon-home/**` | `test_harness_dispatch_live` R1-18 `moonbit-normal:toolchain_drift`（moon/moonc 观测为 `None`，因 `DEFAULT_MOON_HOME` 指向被删目录） | 同上 sibling worktree | `bin/moon`=`b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f`、`bin/moonc`=`153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3`，与 `v29/tests/fixtures/harness_dispatch/manifest.json` 的 `toolchain.locked` 完全一致；374 MB |

**声明**：三个工件都落在 gitignored scratch，未改任何仓库跟踪文件；恢复只证明工件身份（digest/manifest 一致），不证明离线可重建性。Oracle 裁决（`prompt-exports/oracle-chat-2026-12-31-164639-untitled-chat-f118b3-6d71.md`，sha256 `799e3781…`）认可“digest-verified scratch 工件可作为环境前提写入证据”，但要求 required gate 仍必须实际 exit 0——恢复后 18/18 绿即按此执行。

### 1.6.6 path delta 与 F0 裁决

| 项 | 结论 | 依据 |
|---|---|---|
| path delta | **零新增文件**：不采用 `v29/tests/fault_child.py`，崩溃子进程内联为 `multiprocessing.Process` | Oracle 裁决第 3 条：§13.4 G8 硬清单未授权新增该文件，deviation ledger 只能披露偏差、不能自行授权突破硬清单；内联形态已由 `test_harness_dispatch_live.py:2789`/`:3484` 证明可行 |
| F2-SEC-002 TOCTOU | 整行 `NOT_RUN: use_point_not_observable`，`cases=0`；Python 侧“每次调用重新判定”作补充证据但**不计 PASS** | Oracle 裁决第 1 条：`v29_process_admit` 只导出一次性 `admit()`（无 open/inode）；`open_admitted` 无调用者；生产启动路径 `admit_launch_path`（`process_executor.rs:189-193`）的 dev/ino 比对无 Python 观测面；dev/ino 也不能检测同 inode 内容改写 |
| 冻结 step hash/bytes | 15/15 与 pin 相等，无 STOP | §1.6.3 |
| 是否必须新增 migration | 否 | 本波只写测试与证据 |
| F0 停止条件触发 | 无 | 无冻结面变化、无 G8-S 文书/代码冲突、无 real-failure、无新增 migration |

---

## 2. 范围与分母

### 2.1 F1 / F2 / F3 的定义（承接 §C，不扩张）

| ID | 范围 | 依赖 / 写集 | 验收与停止条件 |
|---|---|---|---|
| **F1** crash/concurrency 与 observer 隔离 | 全部被消费的生产形状 seam | 见 §2.2；新建 `test_crash_matrix.py`、`test_observer_isolation.py`；复用 `test_cordis_concurrency.py` 等 | 正：已提交且 ACK 丢失只读返回同 receipt。负：claim/boundary/outcome/settle 竞态、观察者/第二写者拒绝、缺 inverse/双 effect/假 success 判失败；有 `not_run` 不冻结；留独立 observer 差分 |
| **F2** 安全、资源、恢复 | F1 合同 + B2/B5/C2/C3 对应路径；G8-S 完整矩阵 | 见 §2.2；新建 `test_security_matrix.py`、`test_restore.py` | 正：同 generation 正确重读、可信根/正常 scratch restore 对账后才 reopen。负：symlink/运行时替换、凭据泄漏、executable-mode、资源超限、截断 CAS/JSONL、旧 PG 点、错误 owner epoch、收殓失败记 debt；任何恢复前新派发即停；留 RR-001…007 与资源预算 |
| **F3** 独立复核与冻结 | F1+F2、已声明各 gate 证据、相应文档 | 见 §5.5 | 正：按冻结输入重算、两轮支撑足够、零 blocker/major。负：跨候选混证、任何声明范围内必测缺项即拒绝冻结；文档评审不可顶替机器证据 |

**F3 追加要求（本计划补充，来自主设计 §16 第 10–12 条）**：第 10 条要求"崩溃、并发、unknown、cleanup debt 不产生重复副作用或伪成功；unknown listener 计入 terminal-child 计数并产生 `blocked_unknown`；V25 外部 child 在父失败时只 compensation 或保留 debt，不宣称随父事务回滚"；第 11 条要求"教程、runbook、conformance matrix、deviation ledger 完整，且 G8 restore drill 通过"；第 12 条要求"`v29-final-review.md` 对实现与证据 accept，零未解决 blocker/major"。这三条是 F1/F2/F3 的合并分母，不能只交 F1/F2 的测试。

### 2.2 exact path / effect 矩阵（分母）

只有**被 F 向量实际消费**的 seam 才进分母。列 `F1`/`F2` 表示该 seam 在哪片被验证。

#### 2.2.1 在范围内

| # | seam | 生产路径（file:line） | 效果面 | F1 | F2 |
|---|---|---|---|---|---|
| E-1 | G4 Session | `v29/runtime/session.py`、`v29/runtime/sql_session_port.py:1018`（`SqlCordisDriverPort(connection, observer)`） | start replay/conflict、SessionBinding 线性化 | ✔ | ✔ |
| E-2 | Worker 驱动 | `v29/runtime/worker.py:118` ctor、`:299` `drive`、`:410` `driver.settle` | lane 分流、withheld、异常分流 | ✔ | — |
| E-3 | Cordis driver | `v29/runtime/cordis_sql_driver.py:54` ctor（`connection`/`observer`）、`:98`/`:102` `advance`/`advance_v2(commit=)`、`:156` `step`、`:213` `settle`、`:228` `refresh`、`:109` `observe`、`:1325` `prepare`、`:1686` `finish` | claim/boundary/outcome/settle 四窗口；commit-unknown 分类 `:1116-1148` | ✔ | ✔ |
| E-4 | settlement projection | `v29/runtime/settlement_projection.py:317` `probe`、`:367` `project_effect` | 四态判定、同身份重读 | ✔ | ✔ |
| E-5 | Cordis command/lifecycle | `v29/cordis/sql_command_port.py:337`/`:373`/`:575`；`lifecycle_driver.py:446`/`:812`/`:856`；`dispose_driver.py:580`/`:1049`/`:901`；`dispose_scanner.py:769`/`:841` | 提交点、dispose 逻辑撤销先于物理回收、readonly 扫描 | ✔ | ✔ |
| E-6 | V25 owner / process | `v29/exec/native/src/lib.rs`（`v29_owner_execute`、`v29_owner_execute_model_v1`）、`v29/runtime/model_owner.py`、`v29/exec/process.py`（`TrustedRoots`/`admit`/`require_admitted`） | boundary/IdleGuard/outcome/settle；可信根准入 | ✔ | ✔ |
| E-7 | G8-S stream/reader/seal | `v29/cordis/stream_writer.py:82`、`stream_reader.py:257-307`、`v29/streams/{contracts,cursor,producer,payload_store,retention,sink,subscriptions}.py`、`v29/runtime/local_stream_http.py:16-25`、`provider_stream.py:58` | 提交后展示、cursor 不越水位、seal 高水位、缺字节不越过 | ✔ | ✔ |
| E-8 | G10 native N1/N3 | `v29/native/executor.py:108-128`、`v29/native/{binding,contracts,protocol}.py`、`v29/runtime/native_tool_gateway.py` | fenced settle、撤销、迟到响应、收殓 debt | ✔ | ✔ |
| E-9 | G5/G7（**仅在被消费时**） | `v29/wasm/pgagent_wasm/src/{budget,firewall,trust_chain,receipt}.rs` | 硬预算、trap、信任链 | — | ✔（仅 F2a 资源/信任链行） |

#### 2.2.2 明确排除（按路线图 §5 延期声明，引原文不改写）

1. **不实现持久执行增强**：ownership token、recovery budget、`app_version`、patch marker、自动接管、跨版本恢复、外部 exactly-once。先例审查 A1–A11 一律 `not_run`。
2. **不新增第二权威**：不新建 scheduler/server/daemon、第二 offset/cursor/receipt/event log/workflow schema。
3. **不改冻结 artifact/行**：14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 的字节；`advance`/`advance_v2` 语义、G4 `after_event_seq`、session v1 信封、Cordis canonical 域、probe（F0 时实际 `max+1`；规划基线 32，G8-S 登记后 33/34）。
4. **不做生产恢复 / PITR / 归档**：仅在 scratch 上做 cold-copy 或 prefix_replay 降级口径。
5. **不做签名/notarisation/不可变 staging、sandbox/cross-UID、runtime network deny、内核级 preemptive deadline**（A3 复核 §6 已把这些列为 N2 声明范围外）。
6. **不做真实删除 / R4 reclamation**：`v29/streams/retention.py:40` `DELETION_ENABLED=False`、`:127` 恒空。
7. **不做多租户敌对代码**（主设计 §15 已裁决为非目标）。
8. **不做 G9、G10 正式 Gate、生产启用**。
9. **不在测试里联网、不跑真实 provider**：F1/F2 全部离线；真实模型只在既有 A3/A4 受控入口，G8-F 不需重跑。

**关于"只增向量、不改范围"**：先例审查 §7 明确说这句话**不再成立**——A1/A2/A4/A6 若真正实施会引入新持久状态并改变 F1 的状态机与分母；A3/A4 会改变升级/恢复判据；它们"必须先定界，再进 G8-F"。因此本计划**不吸收**这些机制，并把它们的缺席写成显式 `not_run` 条目（§8），而不是隐式省略。

### 2.3 F 与 G8-S 完整矩阵的关系

F2 消费 G8-S 的完整矩阵，但不重跑它：`G8S-*` 向量在 F2 的 matrix 中以"引用行"出现（`source=G8-S matrix`），只有 F 自己新增的向量才带 `F2-*` 编号。**禁止**把 `G8S-RR-*` 改编号成 `F2-RR-*` 再声称是新增覆盖。同理 `RR-001…007` 沿用 `v29-retention-restore.md:§5` 的既有编号。

---

## 3. 执行顺序与波次

### 3.1 DAG 与并行规则

```
G8-S: W1(S0) → W2a(S4-full) → W3(S6-final-only) → W4(S7b+S7c, 使用 W2b restore 原语) → W5(S7d closeout)
         W2b(S7a restore) ────────────────────────────────→ W4
                                                                              │
                                                                              ▼
G8-F: F0（只读事实确认，可在 G8-S W2 之后开始做"准备"）
        │
        ├─→ F1a crash/concurrency ─┐
        ├─→ F1b observer 隔离 ─────┤
        │                          ├─→ F2a 安全/资源 ─┐
        │                          │                  ├─→ F3 复核与冻结
        └──────────────────────────┴─→ F2b 恢复 ──────┘
```

- **F0 的"准备"可与 G8-S W2/W3 并行**：只读事实确认、hook 盘点、复用面实测、以及**不依赖 S-1…S-7 的行**（例如 E-1/E-3/E-5 的自有向量、`test_g3_process_security.py` 已在库的 11 个编号场景（13 executed cases））。按 [路线图 §1](v29-g8-g10-roadmap.md) W3 行"F1/F2 故障矩阵准备并行"。
- **F1a 与 F1b 可并行**：写集不交（两个不同的新建测试文件），共享 helper 由 F1a 单写（§4.4）。
- **F2a 依赖 F1a 的"注入点 → hook"对照表**（不是依赖 F1a 的代码），以便安全矩阵复用同一注入族而不另造第二套。
- **F2b 依赖 F2a 与 S-2**：restore 的安全前置（可信根、owner epoch）必须先成立，才有意义的 reopen 判据。
- **F3 独占且最后**：不与其他波次并行；两轮 clean 必须由 F3 单写人执行。
- **共享文件单写人**：`docs/plans/v29-g8-f-implementation-plan-2026-12-31.md`（本文件，协调者）、`v29/README.md`、`docs/reviews/v29-{conformance-matrix,deviation-ledger}.md`（F3 release 整合者）。任何生产模块若必须修改 → 见 §4.3，默认不发生。

### 3.2 每波事实确认任务与停止条件

先做本波事实确认、把结论写进当波证据，再动写集。确认失败即停，不"边写边猜"。

#### F1a（crash / concurrency）

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F1a-1 commit 点清单 | 读 `cordis_sql_driver.py:95`/`:232`/`:1370`/`:1727`（commit 站点）、`:1494`/`:1582`（settle 事务）、`sql_command_port.py:575`、`lifecycle_driver.py:425` | 每个 lane（model/native/legacy）的 claim/boundary/outcome/settle 提交点都被点名，无遗漏 |
| F1a-2 现有崩溃注入可复用面 | 读 `_crash_child.py:23-35`（commit 计数代理 + `os._exit(17)`）、`test_harness_dispatch_live.py:474-511`（`StageFailureTransaction` 五阶段）、`:2789`/`:3484`（`multiprocessing.Process` 入口） | 五阶段失败注入 + 提交点崩溃两种形态都能覆盖三条 lane；**缺口只有一个**：`_crash_child.py` 专用于 harness dispatch（import `gateway`/`harness_runtime_compose`/`cordis_sql_driver`/`harness_dispatch` 四个 runtime 模块） |
| F1a-3 三条 lane 的真实结算归属 | 读 `worker.py:213`/`:265`/`:280`、§D.2 的七步/四步伪码 | `v25_model` 永不 `driver.settle`；`native_tool` 永不 V25 projection；`legacy` 仅离线 |
| F1a-4 probe 四态与 crash 窗口映射 | 读 `settlement_projection.py:336-362` | 每个 crash 点能唯一映射到 `absent`/`in_doubt`/`committed`/`replay` 之一；映射不唯一即 STOP（判据不清） |
| F1a-5 stream 提交点崩溃 | 读 `stream_writer.py:31`/`:65`/`:113`（`APPEND_MODEL_TEXT_SQL`、`commit_unknown`、`_idle()`）与 `payload_store.py:184-253` | "R2 字节已落、append 未提交"与"append 已提交、reader 未读"两种窗口都可注入 |

**F1a 停止条件**：某 crash 点无法映射到 probe 态或 receipt 事实（判据不清）；需要改 `worker`/`cordis_sql_driver` 的生产代码才能注入；发现同一 effect 可能二次结算的实际路径（这是产品缺陷，不是测试缺口）。

#### F1b（observer 隔离）

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F1b-1 observer 授权形态 | 读 `cordis_sql_driver.py:717` `_verify_driver_identity`、`:782-791`（`expected_observer_tables`/`OBSERVER_DISALLOWED_PRIVILEGES`） | observer 固定为 `v29_readonly` 角色，DML 权限为空且被断言；writer 为 `v29_runtime` |
| F1b-2 快照差分工具 | 读 `cordis_b5_fixture.py:1058` `assert_zero_write` / `snapshot` / `snapshot_diff` | 可直接包裹任意只读调用，返回 diff 为空 |
| F1b-3 每个 seam 的 observer 形态 | 读 `SqlCordisDriverPort`、`CordisLifecycleDriver(command_port, observer_connection)`、`CordisDisposeScanner(observer_connection)`、`SettlementProjectionWriter` 的 `.observer.cursor()` 用法 | 四个 seam 各有独立只读连接；`dispose_scanner` 只 rollback（`:808`/`:823`） |
| F1b-4 类型检查对注入的限制 | 读 `dispose_driver.py:584`（`type(command_port) is not SqlCommandPort` 拒绝替身）、`lifecycle_driver.py:457` | 记录"哪些 seam 不能用 duck-typed double"；注入必须走真实连接 + 只读角色，不许 monkeypatch |

**F1b 停止条件**：某 seam 的 observer 实际可写（这是 ACL 缺陷 → 记 F2 的 blocker）；某 seam 无法取得独立只读连接。

#### F2a（安全 / 资源）

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F2a-1 信任根判据清单 | 读 `test_g3_process_security.py:31-101` 的 11 个编号场景（13 executed cases / 14 check sites）与 `v29/exec/process.py` 的 code 词表 | 6 个拒绝码（`not_absolute`/`unclean_path`/`escape`/`writable_by_group_or_world`/`missing`/`not_regular_file`）+ 1 个 `PermissionError` 全部可复现 |
| F2a-2 TOCTOU 是否存在注入面 | 读 `admit`/`require_admitted` 与调用方（native artifact path 选择） | 明确 `admit` 是"一次性判定"还是"每次使用前判定"；前者即 TOCTOU 缺口，须写进向量并在 F2 用"admission 后替换文件"验证 fail-closed 行为 |
| F2a-3 资源两级口径 | 读 `test_g5_executor_budget.py` 的六项预算、`worker.py:118` `max_steps`、§D.1 的 `budget={"steps":8}` | wasm-step 级与 agent-loop 级分别可测；不得把 step 级预算当 run 级预算 |
| F2a-4 脱敏红线可断言化 | 读台账 §3/§3b 的证据字段与 `g8_deepseek_live` 的脱敏做法 | 可写静态断言：公开证据不含 `Authorization`/`Bearer`/`sk-`/`reasoning_content`/原始 prompt |
| F2a-5 收殓失败 → debt 的可观测性 | 读 `test_cleanup_debt.py` 的六个处置面与 `harness_debt.py` | 收殓失败产生 debt（pending/unknown），无 `finalize_dispose` |

**F2a 停止条件**：可信根出现逃逸（真实安全缺陷 → blocker）；资源上限可被绕过而不留 debt；脱敏断言无法写成机器判据。

#### F2b（恢复）

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F2b-1 restore drill 可用性 | 执行 G8-S S-2 的 fixture 自检（若已交付）；否则按 Q4 结论判定 | 明确 `restore_method` 是 `cold_copy` 还是 `prefix_replay` |
| F2b-2 RR 映射 | 读 `v29-retention-restore.md` §2/§3/§5 与 G8-S matrix 的 RR 段 | RR-001…007 每条有 stream/owner 侧判据与 `not_run` 兜底 |
| F2b-3 dispatch 关闭的可观测点 | 读 §D.2 的 `stop_recovery` 与 `retention-restore.md` §3"dispatch 默认关闭" | "恢复前新派发即停"能用计数器断言（`new_dispatches==0`），不靠 sleep 后看界面 |
| F2b-4 缺字节分类 | 读 `payload_store.py:91`（`PayloadUnavailable`）、`stream_reader.py:168`（`STOP_REASONS`） | 缺字节 → quarantine/debt，不合成正文、不重发；坏条目之前正常返回 |

**F2b 停止条件**：restore 需要改 PG 配置/WAL 归档且超出 scratch 能力 → 降级为 `not_run: pitr_unavailable`；恢复前出现任何新派发 → 判 fail 并停。

#### F3（冻结）

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F3-1 冻结输入清单固定 | 一次性写死 F1/F2 的 gate argv 全集、向量全集、候选 sha | 清单在 F3 开始时冻结，之后不增删 |
| F3-2 两轮 clean 复现 | 两轮独立进程跑全清单 | 两轮 `candidate_sha` 与 `dirty_tree_digest` 相同；`applied_versions`/`probe` 一致 |
| F3-3 按冻结输入重算 | 用 matrix 的字段逐条重算 verdict | 每条 verdict 可由机器值复算；不可复算的行不得 PASS |
| F3-4 文档完整性 | 核对 §5.5 的 6 份文档 | 教程/runbook/matrix/ledger/final-review/README 齐备且与机器值一致 |

---

## 4. 注入与 seam

### 4.1 已存在的注入点（实测清单，F1/F2 优先复用）

**没有任何环境变量驱动的注入开关**（全 `v29/tests/` 检索为零）。现有注入一律是"测试内类 / 构造参数 / 子进程"，这对 F 有利：注入天然默认关闭、无法在生产路径被误开。

| 注入点 | 位置 | 形态 | 默认状态 | F 用途 |
|---|---|---|---|---|
| `ExecutorHooks` | `v29/native/executor.py:108-113` | `after_spawn` / `after_request_sent` / `after_child_frame_received` 三个回调 | 全 `None`；docstring 明示"test-only observation points. They never change what the executor trusts" | F1a native lane 的崩溃点（已由 `test_native_service_live.py` 证明可用） |
| `ChunkLatch` | `v29/streams/sink.py:55-77` | `before_append` / `after_commit` 回调；`enabled` 属性 | 全 `None` | F1a stream lane 的提交点同步（A3 已用）；S-3 由 G8-S 提供 |
| `CordisSqlDriver(observer=…)` | `v29/runtime/cordis_sql_driver.py:54` | 独立只读连接，构造时强制校验角色/DML（`:717`、`:782-791`） | 缺省等于 `connection`（同连接），生产不用只读双连接 | F1b 的观察者隔离主语 |
| `advance/advance_v2(commit=False)` | `v29/runtime/cordis_sql_driver.py:98`/`:102` | 唯一可抑制提交的既有 kwarg | 缺省 `True` | F1a 构造"已提交/未提交"边界 |
| `PreparedDriverHandle` + `_handles` | `v29/runtime/cordis_sql_driver.py:650`/`:1330-1338` | prepare/finish 可交错 | 正常路径顺序调用 | F1a 的 claim→outcome 窗口 |
| `run_once(scanner=…)` | `v29/cordis/lifecycle_driver.py:856-858` | scanner 是 duck-typed 参数 | 真实 scanner | F1b 的只读扫描替身（**唯一无需改生产代码的 double 挂点**） |
| `StageFailureTransaction` / `CrashBeforeCommitTransaction` / `CrossIdentityTransaction` | `v29/tests/test_harness_dispatch_live.py:474-511` 等 | 测试内子类，经 `compose_gateway(transaction_cls=…)` 注入 | 仅测试 | F1a 的五阶段失败注入，**零生产改动** |
| `SettlementProjectionWriter` 的 duck-typed driver | `v29/runtime/settlement_projection.py:82`（无 `isinstance` 检查） | 任意实现 `.observer.cursor()` + `.advance`/`.advance_v2` 的对象 | 真实 driver | F1a 的 projection 崩溃点 |
| `_crash_child.py` | `v29/tests/_crash_child.py:23-35` | 包装 psycopg 连接的 commit 计数代理，在第 N 次 commit 前/后 `os._exit(17)` | 仅由两个测试显式拉起 | F1a 的真实进程崩溃（**但见 §4.4 的局限**） |
| `write_and_exit(exit_code, world, argv)` | `v29/tests/test_harness_dispatch_live.py:3976-3979`（内部调 `write_evidence`） | 写证据文件并打印 `[evidence] <path>` | 仅测试 | F1/F2 的证据落盘约定（复用，不另造） |
| `fault_injected_unavailable_check` | `v29/tests/test_g2_accept.py:103-133` | 注入 `PostgreSQLUnavailable` → `not_run` + exit 2 | 仅测试 | F1/F2 的 `not_run` 证据形态（复用） |

**受限项（记录，不绕过）**：
- `CordisDisposeDriver` 用 `type(command_port) is not SqlCommandPort` 拒绝替身（`dispose_driver.py:584`），`CordisLifecycleDriver` 同样精确检查（`:455`）。因此这两个 seam 的注入必须走**真实连接 + 只读角色 + 真实命令端口**，不能用 fake port。F1b 必须记录这一点，否则会误以为"隔离已验证"。
- `CordisDisposeScanner` 的 `verify_query_observer`（`:774`）要求真实 psycopg 连接。

### 4.2 统一 hook 规格（F 的约定，不改运行时）

F1/F2 共用的注入语义必须满足四条，凡不满足即不得进入矩阵：

1. **默认关闭**：所有 hook 的缺省值必须是"无行为"（`None` 或不传），且不存在能从环境变量/配置文件打开它的路径（当前实测为零，F 不得引入）。
2. **不改变运行时信任**：hook 只观测或终止进程，不得改变 claim/fence/settle/ACL 的任何判定。`ExecutorHooks` 的 docstring 已把这条写成契约（`v29/native/executor.py:109`）。
3. **不改变数据边界**：`ChunkLatch` 明确"never changes the delta boundary or the stored bytes"（`sink.py:60-61`）。F 的任何 hook 必须同样声明。
4. **只在测试进程内装配**：要么是测试文件的本地类（`StageFailureTransaction` 形态），要么是测试拉起的子进程（`_crash_child.py` 形态），要么是已声明的构造参数。**不得**为注入修改生产模块的默认路径。

**注入族（F 统一命名，写进 `test_crash_matrix.py` 供其他片 import）**：

| 族 | 语义 | 复用来源 |
|---|---|---|
| `crash_at_commit(n, evidence)` | 在第 n 次 commit 之前或之后 `os._exit(17)` | `_crash_child.py:23-35` |
| `fail_at_stage(name)` | 在 `dispatched`/`terminal`/`execute`/`cas`/`advance` 之一注入异常并回滚 | `test_harness_dispatch_live.py:474-511` |
| `pause_after_frame()` | 子进程已收帧、未回包时暂停（用于 revoke/迟到） | `ExecutorHooks.after_child_frame_received` |
| `hold_before_append(delta)` / `notify_after_commit(delta)` | sink 提交时机同步 | `ChunkLatch` |
| `counters()` | `start_calls`/`attempts`/`sends`/`settle_receipts`/`driver_settle_calls` 真实计数器 | 台账 §3c B1 的教训：**禁止 dead counter**（`NativeGatewayStats.resends` 曾恒真） |
| `snapshot_diff()` | 只读快照差分 | `cordis_b5_fixture.py:1058` |

### 4.3 禁止修改的冻结面

| 面 | 具体对象 | 违规后果 |
|---|---|---|
| 冻结 migration | 14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 的 SQL 字节与 interior sha256 | guard 以 `digest_mismatch` 拒绝；F3 拒冻结 |
| 驱动语义 | `advance`/`advance_v2` 的返回词表与锁序、`projection_recovery_only` | 破坏 E-3 的判据 |
| G4 合同 | `after_event_seq`、session v1 信封、六动词 | 破坏 G4 公共合同与 A3 已验收语义 |
| canonical | `v29.contracts.envelope`、SQL/Rust canonical 域 | 台账 §1 的 Oracle 裁决 |
| G8-A 接口 | `effect_lanes` 三值、`probe` 四态、`ExecutorHooks`/`ChunkLatch` 签名 | 破坏 S-3/S-6 的交接 |
| 编号 | `MIGRATION_CATALOG` max=31（G8-S 后 32/33）、probe=max+1、profile 集合 | 多个 registry gate 全红 |

**若 F 波次发现自己"必须"改上表任一项**：按用户指令**停**，把问题写成 `D-G8F-*` 条目并另立裁决点，不得就地打补丁。

### 4.4 唯一的 path delta 与退回方案

主设计 §13.4 的 G8 行只 Create 四个测试文件与五份文档。F1a 需要"通用提交点崩溃子进程"，而现有 `_crash_child.py` 专用于 harness dispatch（import `gateway`/`harness_runtime_compose`/`cordis_sql_driver`/`harness_dispatch`，并硬编码 `run_stream_ensure`/`harness_identity_get_v2`/`HarnessRuntimeComposition`）。因此：

- **首选**：新增 `v29/tests/fault_child.py`（测试专用、默认不被任何模块导入）。这是本计划**唯一**的越表新增代码文件，须在 F0 的 path delta 清单与 F3 的 deviation ledger 中逐条披露（path / 新建 / 用途 / 为什么不能复用 `_crash_child.py`）。
- **退回方案**（若 F3 复核判定 §13.4 为硬清单）：不新增文件，把子进程入口内联进 `test_crash_matrix.py`，用 `multiprocessing.Process(target=…)`——该形态已由 `test_harness_dispatch_live.py:2789`/`:3484` 证明可行。零新增文件，代价是 `test_crash_matrix.py` 变长。

两种方案都**不修改生产模块**。

---

## 5. 切片规格

每片给：目标 / 非目标、独占写集、依赖、正负例、gate argv、证据字段、`not_run` 规则。

### 5.1 F1a — crash / concurrency 矩阵

**目标**：证明三条 effect lane 与 stream 提交在崩溃、并发、ACK 丢失、迟到四种窗口下都不产生重复副作用或伪成功；每个窗口的处置可由机器值唯一判定。

**非目标**：不实现 ownership token / recovery budget / 自动接管；不注入真实 provider 网络；不改 lane 路由或结算语义；不重跑 A3 真实链。

**独占写集**：

```
v29/tests/test_crash_matrix.py     （新建；§13.4 G8 已列）
v29/tests/fault_child.py           （新建；path delta，见 §4.4）
```

**依赖**：§1.3 的 G8-A 冻结接口；S-3（stream 侧 hook）；S-6（四条判据锚点）；`test_harness_crash.py` 的 CR 分类表作为"已知覆盖"基线。

**向量表**（`复用` = 已有 gate 已覆盖，本片只加跨 lane 组合行；`新增` = F 的新向量）：

| 向量 | 场景 | 判据 | 来源 |
|---|---|---|---|
| `F1-CR-001` | model lane：boundary 已提交、外呼前崩溃 | `provider_sends=0`；effect 非 success；`probe ∈ {absent, in_doubt}`；重启后同身份重读零重发 | 新增（消费 S-6 锚点） |
| `F1-CR-002` | model lane：已发送、outcome 未提交即崩溃 | `provider_sends=1`；`send_uncertain`/unknown debt；`resends=0`；不伪成功 | 新增 |
| `F1-CR-003` | model lane：outcome 已提交、projection 未提交即崩溃 | `probe ∈ {committed, replay}`；重读后 projection 恰好一次；`driver_settle_calls=0` | 新增（§D.2 第 2 步） |
| `F1-CR-004` | native lane：子进程已收帧、未回包时崩溃 | 无 success receipt；`native_sends` 不增；binding `revoked/unknown` deferred；`native_settle_permits=0` | 复用（`test_native_service_live.py` 118 cases，纳入矩阵行） |
| `F1-CR-005` | native lane：dispatch 已提交、send 前撤销 | release confirmed；`native_sends=0`；无新 spawn | 复用（同上） |
| `F1-CR-006` | stream：R2 字节已 fsync、append 未提交即崩溃 | entry 增量 0；孤儿字节只记录不回收；同 digest 重写通过、异字节拒 | 新增（`payload_store.py:184-253`） |
| `F1-CR-007` | stream：seal 已提交、reader 未读即崩溃 | `marker_unchanged`；`post_terminal_appends=0`；重连补读到 marker | 复用（`test_stream_terminal.py` 272 cases + `test_harness_crash.py` CR-10） |
| `F1-CR-008` | stream：第 n 次 append commit 前/后 `os._exit` | 至多一个 entry、无半 entry；allocator 不空洞 | 复用（`test_harness_crash.py` CR-14 结论）+ 扩到 `append_model_text` |
| `F1-CONC-001` | 同 `request_key` 两并发 start | 一个 run；第二得 replay/conflict；零第二 wake、零第二外呼 | 复用（§D.1 负例；`test_g8_local_control.py` 170 cases） |
| `F1-CONC-002` | 两 worker 争同一 effect 的 claim/boundary | 一个赢、一个 `refused`；输家零 send；`duplicate_effects=0` | 复用（`test_cordis_concurrency.py` c02 形态）+ 跨 lane |
| `F1-CONC-003` | 同 effect 两路 settle | 一份 receipt；`duplicate_receipts=0` | 复用（`test_settlement_projection.py` 206 cases） |
| `F1-CONC-004` | observer 连接尝试 DML | `42501`；快照差分空 | 复用（`_verify_driver_identity` + `test_cordis_role_audit.py`） |
| `F1-CONC-005` | 缺 inverse / 双 effect / 假 success | 全部判 fail：`inverse_started` fold 保持 pending；双 effect 拒绝；假 success 被条件结算拒 | 复用（CR-11 + `advance` 的 `refused` 分支） |
| `F1-ACK-001` | settle 已提交、ACK 丢失 | 原身份重读同一 receipt；`settle_receipts` 增量 0 | 复用（`test_native_service_live.py` lost-ACK）+ 扩到 V25 model lane |
| `F1-ACK-002` | stream append ACK 丢失 | 同 digest→`replay`；异 digest→`conflict`；entry 增量 0 | 复用（`test_stream_model_append.py` 318 cases） |
| `F1-LATE-001` | native 迟到响应（撤销后放行缓存响应） | 无新成功、无重复 receipt | 复用（A3 复核 M5 的 `cached_response_after_revoke`） |
| `F1-LATE-002` | model 迟到 unknown audit | events-only；不改 outcome、不改 stream、不推进 producer 水位 | 复用（CR-10 sealed/unsealed audit） |
| `F1-LATE-003` | 迟到结果二次结算 | 判 fail（这是产品缺陷） | 新增（跨 lane 组合） |

**正例（逐条命中）**：ACK 丢失只读返回同 receipt；crash 后重读不新增 attempt/send；seal 后零 append；孤儿字节只记录。

**负例（必须显式失败）**：任何二次结算；任何重发；任何把"lease 过期"当"未发送"；任何用缺行推断未发送；任何 `not_run` 计入 PASS。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_crash_matrix.py
# 复用面回归（本片必须连带跑，证明没有把既有覆盖改坏）
uv run --frozen python v29/tests/test_harness_crash.py
uv run --frozen python v29/tests/test_harness_dispatch_live.py
uv run --frozen python v29/tests/test_cordis_concurrency.py
uv run --frozen python v29/tests/test_settlement_projection.py
uv run --frozen python v29/tests/test_native_service_live.py
uv run --frozen python v29/tests/test_g8_joint.py
```

**证据字段**：`vector_id`、`verdict`（PASS/FAIL/NOT_RUN）、`lane`、`crash_point`、`crash_commit_ordinal`、`child_exit_code`、`probe_status`、`provider_sends`、`model_effects`、`native_sends`、`tool_effects`、`settle_receipts`、`duplicate_receipts`（0）、`driver_settle_calls`（0）、`resends`（0）、`new_attempts`（0）、`marker_unchanged`、`post_terminal_appends`（0）、`observer_diff`（空）。

**not_run 规则**：任一条依赖 S-3/S-6 的向量缺失 → 该向量 `NOT_RUN` + reason + 补证任务；`NOT_RUN` 使整片不得 PASS；`NOT_RUN` 不得计入 cases。

### 5.2 F1b — observer 隔离

**目标**：证明"读"永远是只读的——每个被消费 seam 的观察者连接不能写、不能 drive、不能改变任何权威事实；只读重读与断线重连产生零增量。

**非目标**：不实现新的 ACL 模型；不改角色；不把同 UID 逃逸说成隔离（这是 B2 的延期项）。

**独占写集**：`v29/tests/test_observer_isolation.py`（新建；§13.4 G8 已列）。

**依赖**：F1a 的注入族（`snapshot_diff`）；`_verify_driver_identity` 的既有断言。

**向量表**：

| 向量 | 场景 | 判据 |
|---|---|---|
| `F1-OBS-001` | 每个 seam 的 observer 角色与权限 | observer 属 `v29_readonly`；`OBSERVER_DISALLOWED_PRIVILEGES` 全 false；与 `DRIVER_TABLES` 逐表对齐 |
| `F1-OBS-002` | 只读重读零写 | 用 `assert_zero_write` 包裹 replay/reread/分页调用；`snapshot_diff` 空 |
| `F1-OBS-003` | observer 不可 drive | 在 observer 连接上调用 `step`/`settle`/`advance` 必须失败（`42501` 或构造期拒绝）且零写 |
| `F1-OBS-004` | 断线重连计数 | `start_calls=0`、`new_attempts=0`、`new_sends=0`、`settle_receipts` 增量 0、`cancels=0` |
| `F1-OBS-005` | N 次只读重读的差分 | 任意 N 次后快照与首次相同 |
| `F1-OBS-006` | 受限 seam 的记录 | `dispose_driver`/`lifecycle_driver` 拒绝 duck-typed 替身这一事实被显式记录，且用真实连接 + 只读角色验证通过 |

**正例**：所有 `F1-OBS-00x` 通过；`F1-OBS-006` 的记录与代码一致（可被别人复查）。
**负例**：observer 能写任一 `DRIVER_TABLES` 表；observer 能推进 cursor 或 seal；重连新增 attempt/send；用 monkeypatch 假装隔离。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_observer_isolation.py
uv run --frozen python v29/tests/test_cordis_concurrency.py
uv run --frozen python v29/tests/test_g8_read_http.py
uv run --frozen python v29/tests/test_cordis_role_audit.py
uv run --frozen python v29/tests/test_g3_sql_role_audit.py
```

**证据字段**：`seam`、`observer_role`、`observer_writes`（0）、`snapshot_diff`（空）、`replay_calls`、`start_calls`（0）、`attempts_delta`（0）、`sends_delta`（0）、`settle_receipts_delta`（0）、`cancels`（0）、`restricted_seams`（清单）。

**not_run 规则**：某 seam 若无法取得独立只读连接 → 该行 `NOT_RUN: observer_connection_unavailable`，并记入 F3 的 deviation ledger，不得用同连接冒充。

### 5.3 F2a — 安全 / 资源矩阵

**目标**：把 §C 的安全负例全部变成可失败断言，并证明资源上限在 wasm-step 与 agent-loop 两级都 fail-closed、失败留 debt。

**非目标**：不做签名/notarisation/sandbox/cross-UID/network deny（A3 复核 §6 已列在 N2 声明范围外）；不做多租户敌对代码；不改 `TrustedRoots` 判定逻辑。

**独占写集**：`v29/tests/test_security_matrix.py`（新建；§13.4 G8 已列）。

**依赖**：F1a 的注入族；F1b 的 observer 判据；S-1 的 `G8S-SEC-*` 组。

**向量表**：

| 向量 | 场景 | 判据 | 来源 |
|---|---|---|---|
| `F2-SEC-001` | 信任根 11 个编号场景：相对路径、`..`、symlink 逃逸、内部 symlink、world/group-writable、missing、非普通文件、loose root、空 root、`require_admitted` 抛错 | 6 个拒绝码 + 1 个 `PermissionError` 逐条命中（13 executed cases） | 复用（`test_g3_process_security.py:31-101`） |
| `F2-SEC-002` | **TOCTOU**：admission 通过后替换目标文件（同 inode 换内容 / 换 symlink 指向） | 使用点必须 fail-closed；`toctou_replaced=true` + `refused=true` | **新增（本片最大差量）** |
| `F2-SEC-003` | executable-mode / 权限位 | 非 0700 目录、非 0600 脚本、可执行位异常 → 拒绝且原因具名 | 复用（SEC-001 的 mode 分支）+ 扩到 native artifact path |
| `F2-SEC-004` | 伪造 principal / run / generation / binding | 显式拒绝（`refused`/`42501`），零派发 | 复用（`test_g8_read_http.py:300`） |
| `F2-SEC-005` | role 越权回归 | 4 个 role audit gate 全绿；新增只补 F 消费路径的行 | 复用（4565 / 各自 case 数） |
| `F2-SEC-006` | provider URL/重定向/模型 ID 拒绝 | 3xx 拒、非 `deepseek-flash` 拒、缺 `[DONE]` 不算成功 | 复用（`test_g8_model_adapter.py:684`） |
| `F2-CRED-001` | 凭据不泄漏 | 公开证据静态断言：无 `Authorization`/`Bearer`/`sk-`/key；子进程 env 已 strip；`R5` 不落盘 | 新增（把台账 §3 的做法变成断言） |
| `F2-RES-001` | wasm-step 六项硬预算 | fuel/memory/output/table/depth/input 逐项超限被拒，无 ok receipt | 复用（`test_g5_executor_budget.py:260`） |
| `F2-RES-002` | trap / cancel / rollback / FATAL | trap→`trap` receipt；其余三类无 ok receipt | 复用（`test_g5_executor_firewall.py:211`） |
| `F2-RES-003` | pre-guest 信任链 10 步 + placeholder cwasm | `cwasm_invalid`、`entered=0`、无 `step_receipts` | 复用（`test_g5_executor_trust_chain.py:129`） |
| `F2-RES-004` | 信任链矩阵（live） | 92 cases 全绿 | 复用（`test_g5_trust_chain_matrix.py --live`） |
| `F2-RES-005` | **agent-loop 级**预算（steps/tokens/wall-clock） | 超限 → `stop_recovery`/显式非成功，不静默继续；与 step 级预算分别测量 | **新增（差量）** |
| `F2-RES-006` | 收殓失败 → debt | `cleanup_pending`/`unknown` + debt id；无 `finalize_dispose`；实体 child 已退出 | 复用（`test_cleanup_debt.py` + `test_native_service_live.py` 的 dispose 段） |
| `F2-RES-007` | 截断 CAS / 截断 JSONL | `PayloadUnavailable`/digest fail-closed；已发布 outcome 保留 + debt，不重发 | 新增（消费 S-1 的 `G8S-RR-003` + `G8S-RESTORE-001`） |

**正例**：11 个编号场景（6 个拒绝码 + 1 个 raise）全命中；TOCTOU 被拒；两级预算分别 fail-closed；收殓失败留 debt 不留假成功。
**负例**：admission 后替换成功（安全缺陷）；凭据出现在任何公开证据；资源超限后仍继续；用 step 级预算冒充 run 级。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_security_matrix.py
uv run --frozen python v29/tests/test_g3_process_security.py
uv run --frozen python v29/tests/test_g5_executor_budget.py
uv run --frozen python v29/tests/test_g5_executor_firewall.py
uv run --frozen python v29/tests/test_g5_executor_trust_chain.py
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live
uv run --frozen python v29/tests/test_g5_role_audit.py
uv run --frozen python v29/tests/test_g5_executor_role_audit.py
uv run --frozen python v29/tests/test_cleanup_debt.py
uv run --frozen python v29/tests/test_g8_model_adapter.py
```

**证据字段**：`vector_id`、`verdict`、`admission_code`、`toctou_replaced`、`symlink_target`、`mode_bits`、`credential_scan`（clean/dirty + 命中模式名）、`fuel_used`、`memory_peak`、`output_bytes`、`budget_rejections`、`ok_receipts`（负例为 0）、`debt_ids`、`child_reaped`、`toolchain`（`wasm-tools` 版本）、`env_noise`（若引用相对判据）。

**not_run 规则**：`wasm-tools`/pinned resolver 不可用 → 对应行 `NOT_RUN: toolchain_unavailable`（沿用 A3 复核 R11 的 environmental 记法）；S-1 缺失 → `F2-RES-007` `NOT_RUN: g8s_matrix_absent`。

### 5.4 F2b — 恢复矩阵

**目标**：证明恢复前后"零新派发、缺行不当未发送、已发布 outcome 不回写、缺字节只 quarantine"。

**非目标**：不做生产恢复、不做 PITR（除 Q4 证明可得）、不做自动接管、不改 `ScratchCluster.create` 语义、不实现真实删除。

**独占写集**：`v29/tests/test_restore.py`（新建；§13.4 G8 已列）。

**依赖**：**S-2（G8-S 的 `stream_restore_fixture.py` + `test_stream_restore.py`）为硬前置**；Q4 的结论；F2a 的可信根/owner epoch 判据。

**向量表**（编号沿用 `v29-retention-restore.md` §5，不新造）：

| 向量 | 场景 | 通过条件 |
|---|---|---|
| `RR-001` | 同世代 crash 后重读 | 无 boundary 可按同世代规则分类；有 boundary 不误判 |
| `RR-002` | PG 恢复到旧时间点 | dispatch 关闭；缺行不判 not-sent |
| `RR-003` | JSONL / stream 高水位断档 | fail-closed；相关 dispatch unknown/quarantine |
| `RR-004` | CAS 缺外部响应字节 | 已发布 outcome 保留；追加 debt/quarantine，不重发 |
| `RR-005` | owner generation 不连续 | 新 owner 显式接管前不得 dispatch |
| `RR-006` | restore epoch 未完成 | dispatch 保持关闭；operator 可见检查单状态 |
| `RR-007` | projection 丢失 | 可由权威 events/ledger 重建；不改变 cursor 证据 |
| `F2-RR-POS-001` | 同 generation 正确重读（正例） | 重读同一 receipt，零增量 |
| `F2-RR-POS-002` | 可信根 + 正常 scratch restore 对账后才 reopen（正例） | 五项对账（PG 点/JSONL 水位/CAS manifest/owner generation/未判定 dispatch 分类）全过才 `dispatch_open=true` |

**负例（必须显式失败）**：恢复前任何新派发（`new_dispatches>0` → fail 并停）；把缺行当未发送；跨恢复点继续用旧 generation；缺字节合成正文。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_restore.py
uv run --frozen python v29/tests/test_native_service_live.py     # 收殓/撤销回归
uv run --frozen python v29/tests/test_settlement_projection.py   # probe 四态回归
uv run --frozen python v29/tests/test_g8_joint.py                # 断线重连零新增回归
```

**证据字段**：`vector_id`、`verdict`、`restore_method`（`cold_copy` / `prefix_replay`）、`restore_epoch_id`、`restore_elapsed_ms`、`entries_before`/`entries_after`、`marker_unchanged`、`dispatch_open`、`not_sent_claims`（0）、`new_dispatches`（0）、`quarantine_count`、`debt_ids`、`resends`（0）、`checklist_items`（五项状态）。

**not_run 规则**：S-2 缺失 → **整片** `NOT_RUN: g8s_restore_drill_absent`；Q4 不成立 → `restore_method=prefix_replay` 且 `NOT_RUN: pitr_unavailable`，**不得**宣称"PG 恢复点已验"；F2b 有 `NOT_RUN` 时 F3 不得冻结（这是 §C 的硬性要求）。

### 5.5 F3 — 独立复核与 reference freeze

**目标**：按冻结输入重算、两轮 clean、零 blocker/major，产出 reference freeze 与 F 的收尾工件。

**非目标**：不实现、不新增向量、不扩大声明范围；不用文档评审顶替机器证据。

**独占写集**：

```
C docs/tutorials/v29-plugin-authoring.md
C docs/runbooks/v29-operations.md
C docs/reviews/v29-conformance-matrix.md
C docs/reviews/v29-deviation-ledger.md
C docs/reviews/v29-final-review.md
M v29/README.md
M docs/plans/v29-g8-f-implementation-plan-2026-12-31.md      （仅状态回写）
```

**独立复核要求**（承接 A3 复核的先例）：复核者必须**只读**、不跑真实 provider、不改文件，并输出 `red/green` + blocker/major/minor 清单。A3 复核暴露过的四类问题必须在 F3 前自检：**dead counter**（`stats.resends` 恒真）、**缺实际出站计数**、**退出码不绑定 judgement**、**证据未落盘**（`v29-g8-a3-independent-review-2026-12-31.md:15-23`）。F1/F2 的所有计数器必须是真实自增点，凡"只在 summary 里读出"的字段一律不得当判据。

**gate argv（两轮，各跑一遍全集）**：

```bash
# F 自有
uv run --frozen python v29/tests/test_crash_matrix.py
uv run --frozen python v29/tests/test_observer_isolation.py
uv run --frozen python v29/tests/test_security_matrix.py
uv run --frozen python v29/tests/test_restore.py
# 被消费的生产形状回归（按 §1.4 与各片 argv 的并集，F3 开始时一次性写死）
uv run --frozen python v29/tests/test_harness_crash.py
uv run --frozen python v29/tests/test_harness_dispatch_live.py
uv run --frozen python v29/tests/test_cordis_concurrency.py
uv run --frozen python v29/tests/test_settlement_projection.py
uv run --frozen python v29/tests/test_native_service_live.py
uv run --frozen python v29/tests/test_g8_joint.py
uv run --frozen python v29/tests/test_g8_read_http.py
uv run --frozen python v29/tests/test_g8_model_adapter.py
uv run --frozen python v29/tests/test_g3_process_security.py
uv run --frozen python v29/tests/test_cordis_role_audit.py
uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live
uv run --frozen python v29/tests/test_contracts.py
# G8-S 全矩阵（S-1 的 gate 清单，逐条引用，不重编号）
# 迁移两轮 clean
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python -m v29.migrations accept --profile g8s-next
uv run --frozen python -m v29.migrations accept --profile g8-local-agent
```

**冻结拒绝条件（任一命中即拒冻结）**：

1. 任一 required gate 未跑或 `exit_code != 0`。
2. 两轮 `candidate_sha` 或 `dirty_tree_digest` 不同。
3. 跨候选混证（用旧候选证据支撑新候选结论）。
4. 任一冻结 step 的 interior sha256 / byte 数与 §1.3 不相等。
5. 存在未闭合的 blocker 或 major。
6. 任何 `NOT_RUN` 被计入 PASS 或计入 cases。
7. 声明范围超出"已声明的提交/身份/结算/读取语义"（含任何通用 durable execution / 自动接管 / 跨版本恢复 / 外部 exactly-once 的措辞）。
8. 用文档评审、Oracle 意见或 signoff 顶替机器证据。
9. matrix/ledger 缺行，或某 gate 的 `cases` 低于 §1.4 记录的基线。
10. 恢复前存在未分类派发（RR 相关行非 PASS）。
11. `v29/tests/fault_child.py`（若采用）未在 deviation ledger 披露。

---

## 6. 证据代数

Gate 结论只能由下列字段的**机器值**组合得出；文书、Oracle、review 只是 change-control，不得替代（AGENTS.md 授权模型）。

| 维度 | 必填字段 | 判定规则 |
|---|---|---|
| 候选 | `candidate_sha`、`dirty_tree_digest`、`upstream_bound` | 两轮 clean 必须同值 |
| 入口 | `argv`（完整，含 `uv run --frozen python`）、`exit_code`、`cases`、`profile` | `exit_code != 0` 该轮无效；`cases` 不得低于 §1.4 基线（如 `test_g5_executor_trust_chain.py` 129、`budget` 260、`firewall` 211、`trust_chain_matrix --live` 92、`test_cordis_role_audit.py` 4565） |
| 迁移 | `applied_versions`、`probe_version`、`cleanup_proof`、冻结 step 的 `interior_sha256`+`bytes` | applied 集合精确等于 profile；probe 等于 **F0 时实际 `max(catalog)+1`**（规划基线 32；G8-S 登记 32/33 后为 33/34；F 本身不新增 migration）；hash/bytes 与 §1.3 相等 |
| 崩溃窗口 | `vector_id`、`crash_point`、`crash_commit_ordinal`、`child_exit_code`、`probe_status`、`restart_reads` | 每个窗口映射到唯一 probe 态；重启后零新 attempt/send |
| 重发/重复结算 | `provider_sends`、`model_effects`、`native_sends`、`tool_effects`、`settle_receipts`、`duplicate_receipts`、`driver_settle_calls`、`resends` | `duplicate_receipts=0`、`driver_settle_calls=0`（lane 允许处）、`resends=0`；**必须是真实自增点**，禁止 dead counter |
| observer 差量 | `observer_role`、`observer_writes`、`snapshot_diff`、`start_calls`、`attempts_delta`、`sends_delta`、`settle_receipts_delta`、`cancels` | 只读重读/重连全 0 增量；diff 为空 |
| stream | `entries_delta`、`marker_unchanged`、`post_terminal_appends`、`quarantine_count`、`payload_digest`、`byte_length` | marker 后零 append；缺字节只 quarantine，不合成正文 |
| 安全 | `admission_code`、`toctou_replaced`、`symlink_target`、`mode_bits`、`credential_scan` | 拒绝码逐条具名；凭据扫描必须 clean；TOCTOU 必须 refused |
| 资源 | `fuel_used`、`memory_peak`、`output_bytes`、`budget_rejections`、`ok_receipts`（负例 0）、`toolchain` | 超限即 fail-closed；负例零 ok receipt；`toolchain` 记录 `wasm-tools` 版本 |
| 恢复 | `restore_method`、`restore_epoch_id`、`entries_before/after`、`marker_unchanged`、`dispatch_open`、`not_sent_claims`、`new_dispatches`、`checklist_items` | 恢复前 `new_dispatches=0`；`not_sent_claims=0`；五项对账全过才 `dispatch_open=true` |
| 判定绑定 | `judgement.status` → `exit_code` | `pass→0`、`not_qualified→3`、`fail→1`（A3 复核 B4 的处置必须是 F 的默认形态） |

**证据落盘与脱敏**：

- 每个 gate 打印单行 `[passed] v29 g8f <slice>; cases=<N>; live=<true|false>`；失败走 stderr 同名行 + 非零退出（沿用 G8-S 计划 §1.6 的既有格式差异，注意 `test_stream_cursor.py` / `test_g8_read_http.py` 报 `live=false` 的先例）。
- 需要落盘的 gate 复用 `write_and_exit(exit_code, world, argv)` → `write_evidence(...)` → 打印 `[evidence] <path>`（`test_harness_dispatch_live.py:3976-3979`）。
- 原始日志与证据文件 `0600`、`gitignored`（`prompt-exports/`，沿用台账 §3 做法）。
- 公开证据只含状态/计数/digest/argv/字节数/耗时；**不含** provider key、`Authorization`、原始 prompt、正文、`reasoning`、tool payload、resume token、绝对路径。

---

## 7. 与 G8-S 的依赖与交接

### 7.1 顺序约束（不可颠倒）

```
G8-S W1(S0) → W2a → W3 → W4（W2b 的 restore 原语在此使用）→ W5(S7d closeout)
                                        │  交付 S-1…S-7
                                        ▼
G8-F F0 → F1a/F1b → F2a → F2b → F3
```

- **G8-S 未收口时**：F1/F2 的矩阵行只能 `not_run`，且必须带 reason + 补证任务。**不得**另造平行向量编号、平行 restore 格式、平行证据字段。
- **允许并行的是"准备"，不是"矩阵行"**：F0 的事实确认、hook 盘点、复用面实测、以及不依赖 S-1…S-7 的自有向量可先做（路线图 §1 W3 明确允许"F1/F2 故障矩阵准备并行"）。
- **F3 绝不与 G8-S 并行**：F3 冻结时 G8-S 的 matrix/ledger 必须已是同一候选的两轮 clean 结果。

### 7.2 交接清单（G8-S → F）

| G8-S 交付 | 被 F 的哪片消费 | 消费方式 |
|---|---|---|
| `v29-g8s-conformance-matrix.md` | F2a（`G8S-SEC-*`）、F2b（`G8S-RR-*`）、F3（引用行） | 以 `source=G8-S matrix` 的引用行出现，不重编号 |
| `v29-g8s-deviation-ledger.md` | F3 | 作为 F 的 deviation ledger 的 pre-existing 段输入 |
| `stream_restore_fixture.py` + RR 段 | **F2b（硬前置）** | 直接用其 `restore_method`/收据格式 |
| S7b 故障注入 hook | F1a（stream 行）、F2a（收殓行） | 用同一 hook，不另建 |
| G8-S §6 证据字段 | F1/F2/F3 全部 | 字段名/语义必须一致，否则 STOP |
| `v29-g8s-authority-addendum.md` | F1/F2/F3 | "只做已声明语义"的边界依据 |
| 四条最小判据的实测锚点 | F1a、F2a | 直接读其计数器 |

**G8-S 不交给 F 的东西**（必须在 F 的 not_run 中显式保留）：通用 durable execution 已具备的声明；生产启用；签名/隔离；G10 正式 Gate；`model-aware recovery promotion`；`v29_exec` owner 控制字符准入。

### 7.3 若 G8-S 延迟

按用户指令与 G8-S 计划 §3：**F 不得用替代路径**。具体处置：

| G8-S 状态 | F 的处置 |
|---|---|
| W5 未完成 | F1/F2/F3 全部 `not_run`；只保留 F0 的只读事实确认；不写任何测试文件 |
| W5 完成但 S-2 缺 | F1a/F1b/F2a 可做（若 S-1/S-3/S-6 齐）；**F2b 整片** `not_run: g8s_restore_drill_absent`；F3 拒绝冻结 |
| W5 完成但 S-1 缺 | F2a 的 `G8S-SEC-*` 行与 F2b 全片 `not_run`；F1 若只依赖 S-3/S-6 可继续 |
| S-4（证据字段）不一致 | **STOP**：先由 G8-S 单写人统一字段，F 不得自行扩展 |

---

## 8. `not_run` 清单（F 收口时的合法 not_run）

| 项 | reason 码 | 依据 |
|---|---|---|
| G8-S 矩阵行（未交付时） | `g8s_matrix_absent` | §1.1 S-1 |
| restore drill（未交付时） | `g8s_restore_drill_absent` | §1.1 S-2 |
| PITR / 生产恢复点 | `pitr_unavailable` | Q4；`ScratchCluster` 无 basebackup/archive |
| wake 形态未裁决 | `wake_mechanism_undecided` | Q1 |
| 工具链不可用（wasm-tools / pinned resolver） | `toolchain_unavailable` | A3 复核 R11 的 environmental 记法 |
| 各 lane 的持久执行增强（A1/A2/A4/A6） | `deferred_by_roadmap_s5` | 路线图 §5 延期声明；先例审查 §9 |
| patch marker / app_version / 跨版本恢复（A3/A4） | `deferred_by_roadmap_s5` | 同上 |
| 自动接管 / recovery budget | `deferred_by_roadmap_s5` | 同上 |
| 真实删除 / R4 reclamation | `deletion_disabled_by_design` | `retention.py:40`、`:127` |
| 签名 / notarisation / sandbox / cross-UID / network deny / preemptive deadline | `out_of_n2_scope` | A3 复核 §6 |
| 多租户敌对代码 | `not_in_scope` | 主设计 §15 |
| G9 / G10 正式 Gate / 生产启用 | `not_in_scope` | 台账 §5 |
| `model-aware recovery promotion` | `not_implemented` | 台账 §1 residual |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | 台账 §1 residual |
| 某 seam 无独立只读连接 | `observer_connection_unavailable` | §5.2 |

**规则**：`NOT_RUN` 不得计入 PASS、不得计入 `cases`；每条必须带 reason 字符串与补证任务（谁、在哪个 gate、需要什么前置）。

---

## 9. 收尾工件与提交纪律

每波完成且全部 gate 绿后：更新 `v29-conformance-matrix.md` 与 `v29-deviation-ledger.md`；按路径逐项 `git add`（**禁止** `git add -A` / `git add .`）；`git commit -m "<版本>: <祈使句>"`；`git push origin main`。一次波次一次提交，不积压（AGENTS.md 里程碑纪律；v25 M1 C2 的 commit 授权例外不适用于 V29 G8-F）。

- **共享文件单写人串行**：本计划文档、`v29/README.md`、matrix/ledger。
- **F3 的两轮 clean 必须来自同一候选**，不得用跨提交证据拼接。
- 提交前确认无 `.env`/key 类文件被携带；证据原始文件保持 `0600` 且 gitignored。
- **本计划阶段不得**实现代码、跑真实 provider 或 commit/push——本文件是唯一交付物。

---

## 10. 风险与未决

| 风险 | 影响 | 缓解 |
|---|---|---|
| G8-S 全轨延迟 | F1/F2/F3 全 `not_run` | 只做 F0 只读确认；不用替代路径，不自造格式 |
| Q4 restore 原语不可得 | F2b 只能 prefix_replay | 显式 `not_run: pitr_unavailable`；F3 拒绝冻结 |
| Q1 wake 未裁决 | F2a 的丢 wake 向量无锚点 | `not_run: wake_mechanism_undecided`；不用"进程内 hub"冒充已裁决 |
| Q3 存在 terminal 旁路 | S5 已声明语义被证伪 | **STOP**（不是 not_run）；先修 G8-S，再回 F1a |
| `wasm-tools`/pinned resolver 环境不稳 | F2a 多行 environmental 失败 | 记录 toolchain 版本；重跑一次；仍失败记 `not_run: toolchain_unavailable` |
| dead counter 复现（A3 复核 B1 类） | 判据恒真、矩阵失效 | §6 强制"真实自增点"；F3 复核逐一核对计数器有自增点 |
| §13.4 G8 写集是硬清单 | `v29/tests/fault_child.py` 越表 | §4.4 的退回方案：内联 `multiprocessing.Process`，零新增文件 |
| 把 G8-S 假设当事实 | 交叉验证失效 | F0 的 S-1…S-7 逐条实测；未确认一律 `待确认` |
| 性能判据混入 F | 噪声导致不可复现 | G8-F 不自持性能门（属 S7c）；F2a 只用相对判据 |
| 文档评审顶替机器证据 | 冻结无效 | §5.5 拒绝条件第 8 条 |

**待确认（必须在 F0 解决，不得当作已知）**：

1. G8-S 的 S-1…S-7 实际交付形态与字段（§1.6 表）。
2. Q1 / Q3 / Q4 / Q6 的最终裁决与导出 sha256。
3. `test_g5_executor_trust_chain.py` / `test_g5_executor_budget.py` / `test_g5_executor_firewall.py` / `test_g5_trust_chain_matrix.py --live` 在**当前 HEAD** 的可绿性（A3 记录的 case 数来自 `f73faab2` 候选，未在 `9aaa0acb` 复核）。
4. `test_harness_dispatch_live.py` 是否需要 `--live` 或环境前置（本次只确认它自带 `write_evidence`）。
5. `admit`/`require_admitted` 是"一次性判定"还是"每次使用前判定"——决定 `F2-SEC-002` 的 TOCTOU 判据形态（这是本计划最可能改写的一条）。
6. G8-S 是否会在 S7 引入 `v29/tests/` 下的共享 hook 文件；若会，F 的 `fault_child.py` delta 可能被吸收，§4.4 需重写。

---

## 11. 参考

- [G8 交付计划](v29-g8-agent-delivery.md) §C（F1/F2/F3）、§D.1（A1 provisioning 负例）、§D.2（per-effect lane）、§D.4（latch/crash）、§D.5（S1/S2 文本流合同）、§D.6（B3-M）
- [G8-S 实现计划](v29-g8-s-implementation-plan-2026-12-31.md) §1.3（编号真值）、§1.4（冻结 pin）、§1.7（否定证据）、§1.8（Q1–Q6）、§2.2（非目标）、§4.4（S7 四片）、§6（证据代数）、§8（交接）、§9（not_run）
- [共同合同](../designs/v29-g8-g10-common-contract.md) §1（唯一权威表）、§2（时序、seal/reader、ACK 丢失、恢复 epoch）
- [G8–G10 路线图](v29-g8-g10-roadmap.md) §1（DAG）、§3（单写点与编号）、§4（证据格式）、§5（延期决定、四条判据、必须停下补语义的信号）
- [主设计](../designs/v29-multilang-cordis-agent-2026-12-09.md) §13.4（G8 写边界）、§13.4.1（后继入口）、§16（完成定义 10–12）
- [持久执行先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md) §0（结论）、§7（未来落点，明说"只增向量不改范围"不成立）、§9（defer-most-with-minimal-now）、§10（三轮 Oracle）
- [G8 交付证据台账](../reviews/v29-g8-delivery-ledger-2026-12-31.md) §1（residual）、§2（实跑 gate 与 cases）、§3b（A3 真实链）、§5（判定）
- [A3 独立复核记录](../reviews/v29-g8-a3-independent-review-2026-12-31.md) §1（B1–B4）、§2（M1–M8）、§6（not_run/residual）
- [保留/恢复底线](../designs/v29-retention-restore.md) §1（存储分类）、§2（restore epoch 五项对账）、§3（absence 规则）、§4（R1–R5）、§5（RR-001…007）、§6（operator checklist）
- 实现坐标：`v29/runtime/{worker,settlement_projection,cordis_sql_driver,effect_lanes,model_owner,native_tool_gateway,local_stream_http,provider_stream}.py`；`v29/cordis/{sql_command_port,lifecycle_driver,dispose_driver,dispose_scanner,stream_reader,stream_writer}.py`；`v29/streams/{contracts,cursor,producer,payload_store,retention,sink,subscriptions}.py`；`v29/native/{executor,binding,contracts,protocol}.py`；`v29/exec/{process.py,native/src/lib.rs}`；`v29/tests/{test_cordis_concurrency,test_harness_crash,test_harness_dispatch_live,test_settlement_projection,test_native_service_live,test_g8_joint,test_g3_process_security,test_cordis_role_audit,_crash_child}.py`
- 既有 failure-record 先例：`docs/reviews/v29-a3-g5-52-requal-delivery-2026-12-28.md:117-126`（R6–R15 的 argv/exit/cases/environmental 记法）

---

## 12. G8-F 执行状态回写（2026-12-31，仅状态/证据摘要）

| 切片 | 状态 | 证据摘要 |
|---|---|---|
| F0 | complete | 本文 §1.6.1–§1.6.6：S-1…S-7 逐项 delivered；Q1/Q3/Q4/Q6 结论；15 个冻结 step 的 interior sha256/bytes 实测＝guard 常量；18 个复用 gate 全绿（含 `test_g5_executor_trust_chain` 133、`budget` 264、`firewall` 221、`trust_chain_matrix --live` 92、`dispatch_live` 18） |
| F1a | complete | `v29/tests/test_crash_matrix.py`：80 cases、12 executed vectors + 6 reuse；全部崩溃为 `os._exit(17)` 于编号 commit |
| F1b | complete | `v29/tests/test_observer_isolation.py`：141 cases、6 vectors（g4v2 主链 + 精确 g4 对照） |
| F2a | complete（4 条 NOT_RUN 子项） | `v29/tests/test_security_matrix.py`：62 cases、5 pass + `F2-SEC-002`/`F2-SEC-003N`/`F2-RES-005T`/`F2-RES-005R`（均 0 cases）+ 8 reuse |
| F2b | complete | `v29/tests/test_restore.py`：159 cases、9 vectors（`RR-001…007` + `F2-RR-POS-001/002`）、`restore_method=cold_copy` |
| F3 | **PASS（reference freeze，候选 `33c58e1d`；见 §13）** | `docs/reviews/v29-{conformance-matrix,deviation-ledger,final-review}.md`、`docs/tutorials/v29-plugin-authoring.md`、`docs/runbooks/v29-operations.md`、`v29/README.md`、两轮 clean |

**写法边界**：本回写只记状态与证据摘要，不改 §2–§5 的冻结分母、不重写 §1.6 的实测值；两轮 clean 的候选/digest 见 `docs/reviews/v29-conformance-matrix.md` §4。

## 13. F3 收尾（2026-12-31）

- 冻结输入：F1/F2 四个新 gate + §1.6.4 的复用面 + G8-S matrix 的 11 个 stream gate + 三个 `accept` profile，共 37 条 argv；两轮串行、同一候选。
- 判定：**PASS（reference freeze，候选 `33c58e1d`）**（见 `docs/reviews/v29-conformance-matrix.md` §11 与 `docs/reviews/v29-final-review.md`）。`B-G8F-001` 已闭合；`B-G8F-002` 经 `CC-G8F-002-01`（F2+F1 单文件修正，用户授权）闭合：50 次独立验证 50/50、settle guard 触达/拒绝 50/50、目标零成功结算；新候选 37/37 两轮 clean。历史候选 `997fb071` 的 `not_qualified` 保留不改判。
- `F2-SEC-002` 的 `NOT_RUN` 与 PITR `not_run: pitr_unavailable` 不折算 PASS。
- 本计划不覆盖 G9 / G10 正式 Gate / 生产启用。
