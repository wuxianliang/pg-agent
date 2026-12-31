# V29 G8-S 实现计划：Durable Run Streams 剩余矩阵（S0 / S4-full / S6-final-only / S7）

- 日期：2026-12-31
- 基线：本地 `main` = `9aaa0acb`（V29 G8-A + B3-M 已交付并 push）
- 状态：**已实施并收口（2026-12-31）**。S0/S4-full/S6-final-only/S7 按 [conformance matrix](../reviews/v29-g8s-conformance-matrix.md) 收口；G8-F 仍未执行。
- 上游权威（本计划不覆盖，只消费）：
  - [共同合同](../designs/v29-g8-g10-common-contract.md) §1/§2（G8-S 权威表、时序、seal/reader 不变量）
  - [G8-S Deep Plan §16](v29-g8-durable-run-streams-deep-plan-2026-12-26.md#16-f73faab2-重审首版与完整矩阵)（首版/完整矩阵拆分、WP0–WP7 派工）
  - [G8 交付计划](v29-g8-agent-delivery.md) §A–§D（尤其 §D.4 latch/cursor、§D.5 S1/S2 合同、§C G8-F 分母）
  - [G8–G10 路线图](v29-g8-g10-roadmap.md) §1/§3/§5（DAG、单写点、延期决定）
  - [持久执行先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md) §0/§9/§10（只做已声明语义）
  - [G8 交付证据台账](../reviews/v29-g8-delivery-ledger-2026-12-31.md)（已跑 gate 与 residual 的机器记录）
  - [保留/恢复底线](../designs/v29-retention-restore.md)（R1/R2、RR-003/004、restore 检查单）

---

## 0. 一页总览

G8-S 首版（S1/S2/S3/S4-min/S5/S6 除 final-only）已在 `9aaa0acb` 落地并经真实 A3 链穿过一次。**剩余分母 = S0 文书裁决 + S4 完整背压/wake/共享 poller/关停 + S6 final-only 降级替换 + S7 restore/faults/performance/closeout**。G8-S 必须先于 G8-F 收口：S7 产出的向量矩阵、restore drill、故障注入 hook、证据字段是 F1/F2 的硬输入，缺失则 F1/F2 只能记 `not_run`。

| 波次 | 切片 | 一句话产出 | 动 SQL？ | 独占写集（主） |
|---|---|---|---|---|
| W1 | **S0** 合同与写边界冻结 | 锁图/ACL/R1-R2/CAS/wake/final-only 六项裁决落成可审计文书 + 编号真值 | 否（只读 + 文档） | `docs/reviews/v29-g8s-{authority,retention}-addendum.md`（新建）；主设计 §13.4 G8-S 行；路线图 §3 与 D.5 的漂移句 |
| W2a | **S4-full** | 有界 per-listener 队列 + 慢消费者断开 + 共享 poller + 关停账目；wake 仅作可丢加速器 | 可能（wake 走 SQL 时占 1 个 step） | `v29/streams/subscriptions.py`；`v29/tests/test_stream_backpressure.py`（新建） |
| W2b | **S7a** restore 原语 | 可复现 cold-copy restore 助手 + retention RR-003/004 的 stream 侧判据（注意：不是 G8S 向量编号） | 否 | `v29/tests/stream_restore_fixture.py`（新建） |
| W3 | **S6-final-only** | 权威 R1 降级事实 + reader `model_text_final/v1` replace 帧 + marker 原子确认 | 是（1 个新 step） | `v29/cordis/stream_reader.py`；`v29/streams/sink.py`；`v29/runtime/provider_stream.py`；两个既有 test |
| W4 | **S7b + S7c** | §9 全向量故障矩阵 + restore 向量 + 性能预算实测 | 否 | `v29/tests/test_stream_faults.py`、`test_stream_restore.py`、`test_stream_performance.py`（新建） |
| W5 | **S7d** closeout | 两轮 clean 全矩阵 + matrix/ledger/README + G8-F 交接包 | 否 | `docs/reviews/v29-g8s-conformance-matrix.md`、`v29-g8s-deviation-ledger.md`（新建）；`v29/README.md` |
| 之后 | 不属本计划 | G8-F F1/F2/F3 消费本计划的矩阵/drill/hook/证据格式 | — | — |

**已核机器事实（非记忆）**：`max(MIGRATION_CATALOG) == 31`、unknown probe `== 32`；step 17/29/30/31 已登记；`g8s / g8s-next / g8-local-agent` 三个 profile **均已存在**；17/22/29/30/31 各有 byte pin + token guard；全树**无任何** `pg_notify`/`LISTEN`；`test_stream_{backpressure,restore,performance,faults}.py` 均**不存在**；`docs/reviews/v29-g8s-*` 任何文书均**不存在**。

---

## 1. 事实基线（每条附证据来源）

### 1.1 基线与工作树

| 事实 | 证据 |
|---|---|
| HEAD = `9aaa0acb` | `git rev-parse HEAD` |
| G8-S/G8/G10 文档为**未提交候选**（`AGENTS.md` 与 6 个 docs `M`；common-contract / agent-delivery / roadmap / prior-art / kickoff / baseline-review / doc-review 等 `??`） | `git status --short` |
| 工作树文档是权威输入，不 reset/clean/改写；本计划只新增一份文件 | 同左 |

### 1.2 已交付实现面（Python）

| 模块 | 行数 | 已具备 | 明确缺失 |
|---|---|---|---|
| `v29/cordis/stream_writer.py` | 210 | `ModelTextWriter`（`:82`）、`APPEND_MODEL_TEXT_SQL`（`:31`）、连接 IDLE 断言 `_idle()`（`:113`）、`commit_unknown` 分类（`:65`） | — |
| `v29/cordis/stream_reader.py` | 1080 | `ReadPrincipal`（`:257`）、`StreamPageSource`（`:284`）、`StreamPayloadSource`（`:299`）、`StreamChunk`（`:307`）、`MAX_PAGE_ENTRIES=64`/`DEFAULT=32`/`MAX_PAGE_BYTES=256KiB`/`MAX_CHUNK_BYTES=16KiB`/`MAX_RUN_TEXT_BYTES=256KiB`（`:69-74`）、`TERMINAL_STATUSES` 四值（`:76-78`）、`NON_TERMINAL_STATUSES`（`:79-87`）、`DEBT_KINDS` 与 `BLOCKING_DEBT_KINDS = DEBT_KINDS − {cleanup}`（`:90-100`）、`STOP_REASONS`（`:168`）、`tail_state=paused` | `model_text_final/v1` replace 帧（S6-final-only） |
| `v29/streams/contracts.py` | 483 | 事件/payload/entry 闭合键集与 kind 常量 | — |
| `v29/streams/cursor.py` | 239 | `CURSOR_SCHEMA="v29-stream-cursor/v1"`（`:50`）、token ≤4096 字符 / ≤512 字节（`:55-57`）、`StreamCursor`（`:98`）、`advance`（`:140`）、`new_cursor`（`:151`）、`decode_cursor`（`:177`） | — |
| `v29/streams/producer.py` | 261 | `ModelTextProducer`（`:54`）、`require_current_claim`（`:130`）、`DeltaIndexLedger`（`:151`，含 `plan/record/abandon/chunks`） | — |
| `v29/streams/payload_store.py` | 477 | `ImmutableByteStore`（`:184`）：`O_EXCL` + `0600`、run dir `0700`、先 `fsync` 后索引、同 digest 重复校验、异字节拒（`:16-19`）、`_verify_file`（`:253`）、`PayloadUnavailable`（`:91`） | 缺字节的 **quarantine 接线**（S7b） |
| `v29/streams/sink.py` | 342 | `ChunkLatch.wait_before_append/notify_after_commit`（`:71`/`:75`）、`freeze()` 首因胜（`:183`）、`emit()` 永不抛（`:191`）、孤儿字节记录 `_note_orphan`（`:310`） | **final-only 替换语义**（只有 freeze，没有 replace） |
| `v29/streams/retention.py` | 155 | `KNOWN_RETENTION_CLASSES={R1,R2,R4}`（`:34`）、`READABLE_ENTRY_CLASSES={R1}`（`:36`）、`DELETION_ENABLED=False`（`:40`）、`reclaimable_entries()→()`（`:127`） | 真实删除**按设计不在首版**（须在 S0 写成文书） |
| `v29/streams/subscriptions.py` | 391 | `SUBSCRIPTION_SCHEMA`（`:40`）、`POLL_STATUSES={ready,terminal,paused,timeout,disconnected,released}`（`:41-43`）、`PollLimits`（`:99`）、`StreamSubscriptions`（`open/release/wait/close_all` 于 `:185/:198/:212/:231`）、`BoundedLongPoll`（`:283`）、`DEFAULT_POLL_INTERVAL_S=0.05`/`DEFAULT_MAX_WAIT_S=25.0`/`DEFAULT_MAX_PAGES=8`/`MAX_POLL_INTERVAL_S=5.0`/`MAX_WAIT_S=300.0`/`MAX_PAGES=64`/`MAX_ACTIVE_SUBSCRIPTIONS=64`（`:44-50`） | **wake / 共享 poller / 有界队列 / 关停资源矩阵**——文件头 `:11-19` 自述 "Full S4 (commit wake-up, shared poller, backpressure, shutdown resource matrix) stays out of scope" |
| `v29/runtime/local_stream_http.py` | 608 | `GET` 零 drive/claim/start/cancel（`:16`）、每次读页开闭事务、HTTP 等待不持事务（`:20`）、断线仅释放订阅（`:23-25`）；`is_disconnected`（`:346`）、`stats["disconnects"]`（`:351-352`，`:301` 计数） | — |
| `v29/runtime/provider_stream.py` | 124 | `ProviderTextStream`（`:58`）、`on_content`（`:79`）→ `sink.emit`；sink 失败冻结该 producer 新 chunk 资格（`:20`） | 降级后的**最终文本替换**（S6-final-only） |

**关键否定事实**：`grep -rn "pg_notify\|LISTEN \|add_listener\|notifies" --include=*.py v29/` 除 `subscriptions.py` 的"没有 wake"说明性注释外**零命中**。当前长轮询是唯一推进机制。

### 1.3 迁移、profile 与编号（当前真值）

| 事实 | 证据 |
|---|---|
| 每域 registrar 声明 + 中央 catalog 交叉校验 | `v29/cordis/migrations.py:11-19`（`MigrationStep`）、`:21`（`MIGRATION_STEPS`）；`v29/migrations.py:171-252`（`MIGRATION_CATALOG_ENTRIES`）、`:253`（dict）、`:2133-2144`（registrar 与 catalog 必须一致） |
| step 17 = `0017_cordis_durable_run_streams` | catalog `v29/migrations.py:192`；registrar `v29/cordis/migrations.py:59-65` |
| step 29 = `0029_cordis_model_text`，depends `(7,9,17,22)` | catalog `v29/migrations.py:239`；registrar `:101-107` |
| step 30 = `0030_cordis_terminal_seal`，depends `(7,9,17,22)` | catalog `:245`；registrar `:113-119` |
| step 31 = `0031_cordis_native_service_v1` | catalog `:251`；registrar `:125-131` |
| **catalog max = 31；probe = 32（未登记）** | `v29/tests/test_stream_terminal.py:121-123`（`max==31`、`+1 not in catalog`、`+1==32`）；同断言另见 `test_stream_registry.py:96-97`、`test_stream_model_append.py:124/126`、`test_g5_registry.py:107`、`test_g7_registry.py:120`、`test_harness_binding.py:118`、`test_episode_registry.py:92-93`、`test_cleanup_debt_registry.py:83`、`test_g5_executor_registry.py:143`、`test_harness_registry.py:85`、`test_contracts.py:1566` |
| 三个 profile **均已存在**（文档说"待建"是漂移） | `G8S_REQUIRED_VERSIONS = G5 ∪ {17}`（`:286`）、`G5H_REQUIRED_VERSIONS = G8S ∪ {18,19,20,21,22,23,24}`（`:290`）、`G8S_NEXT_REQUIRED_VERSIONS = G5H ∪ {29,30}`（`:299`）、`G8_LOCAL_AGENT_REQUIRED_VERSIONS = G8S_NEXT ∪ {31}`（`:303`）；accept 入口 `_accept_g8s_registry`（`:12973`）、`_accept_g8_local_agent_registry`（`:13028`）、`_accept_g8s_next_registry`（`:13085`）、`_accept_g5h_registry`（`:13141`） |
| 保留洞 6（deferred wasm）永久 | `:304`（`G2_RESERVED_HOLE_VERSIONS = frozenset({6})`）、`:255-258` |
| 每 step 一个事务 + advisory `829051001` + 同事务写 ledger；digest 变更即 `digest_mismatch` | `_apply_one_step` `:2358-2362`（`with connection:` / `pg_advisory_xact_lock` / `lock_timeout`）、ledger 插入 `:2479`、拒绝 `:2189`（`digest_mismatch`）、提交后重读 digest `:2492` |
| step 内禁止自带 `BEGIN;`/`COMMIT;` | `:726-727`（解析器拒绝） |

**文档漂移（W1 由单写人就地修正，不新开文件）**：[路线图 §3](v29-g8-g10-roadmap.md) 仍写"`28` 最大、`29` 是 probe 不是预留 migration""`g8s-next`/`g8-local-agent` 目前待建"；[交付计划 §D.5](v29-g8-agent-delivery.md) 亦写"两者目前都不存在"。台账 `:8` 与代码已是 `max=31 / probe=32 / 三 profile 存在`。**以台账与代码为准**。

### 1.4 冻结面（不可改，本计划的硬墙）

| step | pin（interior sha256 / bytes） | 位置 |
|---|---|---|
| 17 | `e33d4136…` / 32832 | `v29/migrations.py:6543-6548` + `v29/cordis/stream_ddl_manifest.json`；guard 分派 `:2383` |
| 22 | `ce171a67…` / 6150 | `:9131-9136` + `v29/cordis/r2_prereq_ddl_manifest.json`；`:2404` |
| 29 | `4df7fa8a…` / 17742 | `:8589-8596` + 必需/禁止 token 表 `:8597-8629`；`:2432` |
| 30 | `53f7adc0…` / 5308 | `:8685-8712`；`:2438` |
| 31 | `505ec736…` / 79536 | `:8824-8829`（含 `G8S_NATIVE_SERVICE_TRIGGER="native_guard_effect_settle"`）；guard 分派 `:2445` |

另有 14/18/19/20/21/23/25/26/27/28 的 pin 或 token guard（`_apply_one_step` `:2367-2445`）。**推论**：S4 的唤醒与 S6 的 final-only **都不可能**靠修改 17/29/30 实现，只能新增 additive step。

### 1.5 SQL 合同现状（所有改动必须与之相容）

**step 17**（`v29/cordis/schema_v3_streams.sql`）6 表 / 3 索引 / **0 trigger**：

- `run_stream_event_kinds`（`:10-19`）：`kind` PK + `schema_id` + `validator_version` + `enabled`；种子仅 6 个 Harness kind（`:24-30`）。
- `run_stream_entries`（`:32-59`）：`PK(global_seq)`、FK→`events(global_seq)`、FK→`event_kinds(kind)`、**`UNIQUE(run_id,stream_id,producer_id,producer_seq)`**（`:51`）、`producer_seq>=1`、`payload_digest ~ '^[0-9a-f]{64}$'`；索引 `(run_id,global_seq)`（`:63`）、`(run_id,stream_id,global_seq)`（`:64`）。
- `run_stream_producers`（`:66-82`）：`PK(run_id,stream_id,producer_id)`、`next_seq>=1`。
- `run_stream_state`（`:86-101`）：`PK(run_id)`、**`closed=false ⟺ terminal_global_seq IS NULL`**（`:99`）与 `closed_at` 配对（`:100`）。
- `run_stream_payloads`（`:106-121`）：`PK(payload_ref)`、**digest 索引非唯一**（`:124`）。
- `run_stream_retention`（`:126-139`）：`PK(run_id,stream_id,retention_class)`、`earliest<=latest`（`:138`）。
- 函数：`run_stream_closed_payload_valid`（IMMUTABLE/INVOKER，`:143-155`）、`run_stream_is_sealed`（STABLE/INVOKER，无 state 行即 false，`:157-163`）、`seal_run_stream`（DEFINER，锁 run→state，**不取 advisory**，幂等，已 sealed 返回既有值，`:165-221`）、`run_stream_append`（DEFINER，**先 `pg_advisory_xact_lock(24,1)` 再 run→producer→state**，返回 `committed/replay/conflict/gap/sealed/refused`，`EXECUTE` 不给任何角色，`:223-432`）、`run_stream_project_entry`（DEFINER，分配 0 个 `global_seq`，**`GRANT EXECUTE TO v29_runtime`**，函数 `:434-644`；`GRANT` 实在 `:644`，r4 的 `:645` 经 HEAD 复核为 off-by-one）。
- ACL：6 表 `GRANT SELECT` 给 `v29_runtime, v29_readonly`（`:646-651`）；**无任何表 DML grant**；owner 统一 `v29_cordis_executor`（`:20/:60/:83/:102/:122/:140`）。

**step 29**（`schema_v11_model_text.sql`）：注册 `model_text_chunk/v1`（`:58-59`）；给 producer 加 `claim_attempt/claim_fence` 与三约束（`:61-75`）；索引 `(run_id,stream_id,claim_attempt,claim_fence)`（`:80-81`）；`model_text_chunk_payload_valid` 强制 `1≤byte_length≤16384` 且**永不接受正文**（`:83-103`）；`append_model_text`（DEFINER，`:105-346`）：强制 `message_id=effect_id`、派生 `stream_id=model:<effect_id>` 与 `producer_id=model:<effect>:<attempt>:<fence>`、要求 `effects.status='claimed'` 且 `kind='model_call'`、`delta_index` 即 producer seq、**先 advisory `(24,1)` 再行锁**、退休 producer 拒绝、`EXECUTE` 仅 `v29_runtime`（`:346`）。

**step 30**（`schema_v12_terminal_seal.sql`）：`run_stream_terminal_seal()`（DEFINER/固定 `search_path`，双重前置判定，`:58-75`）+ `AFTER UPDATE OF status ON v29_cordis.runs` 触发器，`WHEN NEW.status IN ('terminal_success','terminal_failure','terminal_cancelled','terminal_blocked') AND OLD.status IS DISTINCT FROM NEW.status`（`:80-86`），注释明示"terminal 写永不与其 marker 分离提交"（`:87`）；文件内**零 `GRANT`**。

**与读面对齐的终态词表**（`stream_reader.py:76-100`）：terminal 四值如上；非终态含 `running / waiting_interaction / awaiting_reconciliation / blocked_unknown / compensating`；`CLEANUP_STATUSES={none,pending}` 且 cleanup debt 永不 pause。

### 1.6 已实跑 gate（台账 §2 的机器记录，本计划不重跑）

| gate | exit | cases |
|---|---|---|
| `v29/tests/test_stream_registry.py` | 0 | 197 |
| `v29/tests/test_stream_append.py` | 0 | 789 |
| `v29/tests/test_stream_model_append.py` | 0 | 318（真实 SessionAPI claim + 两次独立 COMMIT） |
| `v29/tests/test_stream_terminal.py` | 0 | 272（step 30 trigger、四终态、`blocked_unknown` 不 seal） |
| `v29/tests/test_stream_payload.py` | 0 | 127（R2 O_EXCL/fsync、sink、latch） |
| `v29/tests/test_stream_provider.py` | 0 | 57，**含 1 个 `not_run`：final-only replacement** |
| `v29/tests/test_stream_cursor.py` | 0 | 382（codec + 授权/分页/水位/paused） |
| `v29/tests/test_g8_read_http.py` | 0 | 300（伪身份/错绑定/过期 cursor/零 drive） |
| `v29/tests/test_g8_joint.py` | 0 | 209（A3 Phase 2 离线联合） |
| `test_cordis_role_audit.py` | 0 | 4565 |
| `test_contracts.py` | 0 | 400（`static_preflight=pass`、`migration_accept=pass_green`） |
| `python -m v29.migrations accept --profile g8s-next` | 0 | 2 轮，applied `…,29,30`，probe 32，cleanup pass |
| `python -m v29.migrations accept --profile g8-local-agent` | 0 | 2 轮，applied `…,29,30,31`，probe 32 |
| `accept --profile g8s` / `g5h` | 0 | 旧 profile 回归 |

A3 真实链（台账 §3b）：`stream.entries=483`、`delta_indices=1..483`、`terminal_global_seq=504`、`start_calls=0`、`native sends=2 / tool_effects=2`、`model projections=[replay,replay]`、`projection=committed/replay` 一致。这证明 S2/S3/S5 已被真实链穿过**一次**，但**不**是 S4-full/S6-final/S7 的证据。

gate 证据格式是 stdout 单行：`[passed] <name>; cases=<N>; live=<true|false>`（如 `test_stream_payload.py:613`），失败走 stderr 同名行 + 非零退出（`:621`）。注意既有差别：`test_stream_cursor.py:1606` 与 `test_g8_read_http.py:884` 报 `live=false`。

### 1.7 明确未交付（否定证据）

| 缺口 | 否定证据 |
|---|---|
| S4-full（wake / 共享 poller / 有界队列 / 关停矩阵） | `subscriptions.py:11-19` 自述 out of scope；`v29/tests/` 无 `test_stream_backpressure.py` |
| S6 final-only 替换 | `test_stream_provider.py:73-77` 记为 `not_run` + `reason=final_only_marker_absent`；台账 `:12`、`:140` |
| S7 restore / faults / performance | `v29/tests/` 无 `test_stream_{restore,performance,faults}.py`；全树无 `p95|percentile` 代码 |
| G8-S matrix / ledger / addendum | `docs/reviews/` 无 `v29-g8s-*` 任何文件 |
| 真实删除 / R4 reclamation | `retention.py:40` `DELETION_ENABLED=False`；`:127` 恒空 |
| 通用 durable execution（自动接管/跨版本恢复/外部 exactly-once） | [先例审查 §9](../reviews/v29-durable-execution-prior-art-2026-12-31.md) 裁决 `defer-most-with-minimal-now` |

### 1.8 待确认清单（不得当成已知事实）

| # | 待确认项 | 需要的精确 probe | 阻塞 |
|---|---|---|---|
| Q1 | 新增 `AFTER INSERT ON run_stream_entries` 的 `pg_notify` 触发器能否通过 G2 guard 与 role audit（新函数 owner / `REVOKE` / 函数 inventory 精确性） | 在 scratch copy 写最小 trigger + 函数，跑 `test_cordis_role_audit.py` 与 `_validate_*_marked_catalog` 同类形状检查，比对函数 inventory 断言 | W2a 的 wake 机制选择 |
| Q2 | `v29_cordis.runs` 状态更新的**全部**写入路径能否静态枚举完（trigger 与 append 同事务与锁序证明的前提） | `grep -rn "UPDATE v29_cordis.runs\|SET status" --include=*.sql --include=*.py v29/`，逐条落到函数名，产出路径清单 | W3 的 seal 同事务证明 |
| Q3 | 是否存在不经 `runs.status` 的 terminal 旁路（如 `session_refresh_run` 直接改状态） | 读 `session_refresh_run`（migration 9）与 `advance*` 系列函数体，确认都走 `UPDATE runs SET status` | W3；存在旁路即 STOP |
| Q4 | restore drill 用什么可复现手段（`ScratchCluster` 只有 `create/connect/close/destroy`，`:2650/:2739/:2768/:2795`，无 basebackup/PITR/archive） | 试做 cold-copy：`pg_ctl stop` → `cp -a datadir` → 新端口 `pg_ctl start`，确认 `cleanup_proof` 与 digest 校验仍成立；记录耗时/磁盘 | W2b / W4 的 restore drill |
| Q5 | 冻结 `events`/`runs` 上是否已有其它 trigger 会与新 trigger 形成反向行锁 | `SELECT tgname, tgrelid::regclass FROM pg_trigger WHERE NOT tgisinternal` 在 `g8-local-agent` scratch 上跑，逐个对照其锁序 | W2/W3 锁图 |
| Q6 | 性能预算在 scratch PG 上的噪声水平（p95 是否可达 ±20%） | 对现有 `run_stream_append` 做 3×200 次空跑，报告 p50/p95/p99 与离散度 | W4 的 perf gate 判据 |

**未确认一律按最保守处理**：Q1 未确认前 wake 只能做进程内可选加速器（不影响正确性）；Q2/Q3 未确认前不得声称 seal 覆盖全部 terminal 路径；Q4 未确认前 S7a 只做"前缀重放 + 缺字节 quarantine"降级口径并显式标 `not_run`。

---

## 2. 范围与分母

### 2.1 S0–S7 状态表

| 切片 | Deep Plan §16.2 原始描述 | 现状态（据 §1） | 本计划动作 |
|---|---|---|---|
| **S0** | 合同/ACL/锁图/R1-R2/版本 proof；不重开 HA | **未完成**：无 addendum 文书；主设计 §13.4 只有一行指针（`v29-multilang-cordis-agent-2026-12-09.md:1124`），无 G8-S Create/Modify 行 | W1 全量补 |
| **S1** | 复用 17，补 additive successor 新 kind/reader/ACL | **基本已交付**：step 29/30 + `g8s-next` profile + `test_stream_registry.py` 197 cases + 两轮 accept | 只在 S7d 补矩阵行，不重跑 17 实施 |
| **S2** | model producer wrapper | **已交付**：step 29 `append_model_text`、`ModelTextWriter`、318 cases、A3 真实 483 entry | 无 |
| **S3** | 客户端读面 | **已交付**：`stream_reader.py`、`cursor.py`、`retention.py`、382 cases | 由 S6-final 扩 replace 帧 |
| **S4-min** | 有界轮询/分页/断开释放 | **已交付**：`BoundedLongPoll`、`local_stream_http.py` 断线释放、300 cases | 保留为 S4-full 基线 |
| **S4-full** | commit wake + fallback + shared poller + backpressure + shutdown | **未完成**（文件自述 out of scope） | W2a 全量 |
| **S5** | terminal 高水位 | **已交付**：step 30 trigger、272 cases、A3 `terminal_global_seq=504` | W3 复用同一 seal 事务承载 final-only 事实 |
| **S6** | payload/sink | **部分交付**：store/sink/latch 127 cases；`not_run: final_only_marker_absent` | W3 补 final-only |
| **S7** | restore/perf/faults/closeout | **未完成**：无任何 harness 与文书 | W2b / W4 / W5 |

### 2.2 明确不做（非目标，写死在此）

1. **不引入持久执行增强**：不实现 ownership token、recovery budget、`app_version`、patch marker、自动接管、跨版本恢复、外部 exactly-once。依据 [先例审查 §9](../reviews/v29-durable-execution-prior-art-2026-12-31.md) 与 [路线图 §5](v29-g8-g10-roadmap.md)。A1–A11 一律 `not_run`。
2. **不新增第二权威**：事件/排序仍只有 `v29_cordis.events` + `event_allocator`；不新建 stream offset / cursor / receipt / session / ledger / approval 权威；不引入 Hatchet 式"先预留 offset 再 dedupe"。
3. **不改冻结 step**：17/22/29/30/31 与 14/18/19/20/21/23/25/26/27/28 的字节一律不动；新行为只走新 step。
4. **不做 HTTP/SSE/前端**：S4 只交 transport-neutral subscriptions；`GET stream` 归 `v29/runtime/local_stream_http.py`（A1-read 已完成）；CopilotKit 不进本轨写集。
5. **不做真实删除 / retention reclamation**：`DELETION_ENABLED` 保持 `False`；不把"7 天"当保留承诺；entry/state 不随 R4 投影清理（§16.1 裁决）。
6. **不改 G4 `after_event_seq` 与 session v1 信封**；不用 AG-UI event id 推进 cursor。
7. **不做生产启用/签名/隔离**；不把 G8-S 当 G8-F。
8. **不在测试里联网、不跑真实 provider**：本计划所有 gate 都是离线/本地 scratch；真实模型只在既有 A3/A4 受控入口，本计划**不需重跑**。

---

## 3. 执行顺序与波次

G8-S 先于 G8-F。依据 [路线图 §1](v29-g8-g10-roadmap.md) DAG 第 5 行：`S1…S6 完整语义/WP4 余项 → S7 完整 G8-S → G8-F 的 stream 矩阵/最终冻结`。F1 要做 crash/concurrency 矩阵、F2 要做 restore 与安全矩阵，两者都需要 S7 产出的**向量编号、故障注入 hook、restore drill 收据格式、证据字段**；若 G8-S 未收口，F1/F2 只能记 `not_run`，或另造平行格式（违反"不新增第二权威"）。

```
W1 S0（文书裁决 + 编号真值）
   ├─→ W2a S4-full ──────────────────────────→ W3 S6-final-only（占迁移号，单写人）────┐
   └─→ W2b S7a restore 原语 ───────────────────────────────────────────────────┤
                                                                             ▼
                                                              W4 S7b faults + restore + S7c performance
                                                                             └─→ W5 S7d closeout + 交接包 → G8-F
```

W2b 不阻塞 W3（S6-final-only 只依赖 W2a 的 subscriptions.py）；W2b 的 restore 原语与 S7b 一起在 W4 使用。

**并行规则**：W2a 与 W2b 写集不交，可并行（不同人/不同文件）；W3 必须等 W2a 的 `subscriptions.py` 稳定（S6 的失败冻结与可观测性依赖它），但**不**等 W2b；W4 必须等 W2a + W2b（restore 原语）+ W3；W5 独占。共享文件（`v29/migrations.py`、`v29/cordis/migrations.py`、`v29/streams/contracts.py`、`v29/cordis/stream_reader.py`、README、matrix/ledger）**单写人串行**。

### 3.1 每波"事实确认任务"与停止条件

波次开发前必须先做完本波的事实确认，并把结论写进当波证据；确认失败即停，不"边写边猜"。

#### W1（S0）事实确认

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F1-1 锁图枚举 | 读 `seal_run_stream`（17 `:165-221`）、`run_stream_append`（17 `:223-432`）、`append_model_text`（29 `:105-346`）、`run_stream_terminal_seal`（30 `:58-78`）及 G4 barrier/effect 写路径，画"A：advisory(24,1) → run → producer → state → allocator"与"B：run → state（seal，无 advisory）"两族，再叠 barrier/effect 行锁 | 两族叠合**无环**；若出现"持 run 锁再取 advisory(24,1)"的反向路径即 **STOP**（见 Q5） |
| F1-2 ACL/role 审计 | 读 17 `:644-651`、29 `:346`、30 `:78`；以 `test_cordis_role_audit.py`（4565 cases）为基线 | runtime/loader/PUBLIC 无 stream DML；`append_model_text` 仅 `v29_runtime`；裸 `run_stream_append` 无任何 `EXECUTE` grant；`run_stream_project_entry` 只给 `v29_runtime` |
| F1-3 R1/R2 与 retention 分类 | 读 `retention.py:34-40`、`v29-retention-restore.md:55-56`，与 17 的 `retention_class` CHECK 对齐 | R1=authority（不随投影清理）、R2=immutable bytes（digest 可验、删除前须 marker）、R4 不用于 stream entry；形成逐类映射表 |
| F1-4 CAS 可行性 | 核对 `payload_store.py:16-19`（O_EXCL/fsync/0700-0600）与 `run_stream_payloads`（`PK(payload_ref)`、digest 索引非唯一）能否承担"索引 ≠ CAS root" | 结论为"方案 A 成立"或"不成立→只声明 control stream 完成"（Deep Plan §5.3 的 `D-G8S-CAS-001`） |
| F1-5 唤醒机制裁决 | 按 Q1 在 scratch copy 试最小 trigger + 新函数，跑 role audit 与 catalog 形状检查 | 二选一并写死：(a) additive `pg_notify` trigger（占新 step）；(b) 仅进程内 post-commit hub + fallback poll（零 SQL）。**不得**为 wake 修改 17/29/30 |
| F1-6 编号与 probe | 核 `max=31 / probe=32`，列出全部 probe 站点（§5.2） | 站点清单完整，且区分"真 probe"与"无关的 32" |
| F1-7 文档漂移 | 对照路线图 §3、D.5 与台账 `:8` | 漂移清单落表，W5 一并修正 |

**W1 停止条件**：锁图出现环；ACL 已存在越权；CAS 无法闭合；wake 必须在冻结 step 内实现；任一裁决需改冻结字节。触发即停该切片并记 `D-G8S-*` 偏差条目。

#### W2a（S4-full）事实确认

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F2-1 现有长轮询上限的真实行为 | 读 `PollLimits`（`subscriptions.py:99-130`）与 `BoundedLongPoll.run`（`:297-355`）；`POLL_STATUSES` 含 `disconnected/released`（`:41-43`） | 明确当前语义 = **每连接独立轮询**；`MAX_ACTIVE_SUBSCRIPTIONS=64` 是唯一全局闸；`MAX_PAGES=64`、默认 8 |
| F2-2 producer 是否可能被 listener 阻塞 | 读 `sink.emit`（`sink.py:191-310`）与 `ModelTextWriter` 提交路径（`stream_writer.py:82-210`） | 证明 append 提交与 listener 消费之间只经 DB 行、无共享内存队列 → producer **不可能**等 listener |
| F2-3 断线语义已成立的部分 | 读 `local_stream_http.py:16-25`、`:346-352`、`:301` | 断线只释放订阅、零 cancel（已由 `test_g8_read_http.py` 300 cases 覆盖） |
| F2-4 Q1 的最终技术选择 | 由 W1 F1-5 结论落地 | 有 SQL 则先由单写人登记新 step；无 SQL 则 `subscriptions.py` 独立完成 |
| F2-5 关停资源口径 | `close_all(reason)`（`:231`）语义与 `stats()`（`:301`）计数键 | 定义"关停后 listener 计数归零、poll 线程不残留、未读帧可枚举"的可测断言语义 |

**W2a 停止条件**：需要 writer 等 listener 才正确；断线必须 cancel run 才正确；wake 变成正确性前提（而非可丢加速器）；必须跨进程共享内存才能实现而不引入新权威。

#### W2b（S7a）事实确认

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F2′-1 restore 原语 | Q4 的 cold-copy 试验 | 同一测试内 `stop → copy → start` 后 `cleanup_proof` 仍成立；记录耗时/磁盘 |
| F2′-2 RR 映射 | 读 `v29-retention-restore.md:69-70`（RR-003/RR-004）与 §1 的 R1/R2 定义 | `RR-003`（JSONL 高水位断档）与 `RR-004`（CAS 缺字节）各有明确 stream 侧判据 |
| F2′-3 缺字节分类 | 读 `payload_store.py:91`（`PayloadUnavailable`）与 `stream_reader.py:168`（`STOP_REASONS`） | 缺字节 → `quarantine/debt`，**不合成正文、不重发**；坏条目之前的 page 正常返回 |

**W2b 停止条件**：restore 需要改 PG 配置/WAL 归档且超出本地 scratch 能力 → 只做"前缀重放 + 缺字节 quarantine"降级口径，证据里标 `not_run: pitr_unavailable`，不得宣称"PG 恢复点已验"。

#### W3（S6-final-only）事实确认

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F3-1 Q2/Q3：terminal 写入路径全覆盖 | 静态枚举所有 `runs.status` 写入点 | 每条都经 `UPDATE ... runs SET status`（从而必触发 step 30 trigger）；存在旁路即 **STOP** |
| F3-2 降级事实的权威载体 | 读 17 `run_stream_state`（`:86-101`）与 29 producer 列；判断是否需要新表 | 新 step 只加**不可变 R1 降级事实**（`message_id, settled_model_effect, replaces_through_seq, outcome_digest`），**不存全文** |
| F3-3 同事务可行性 | 读 `seal_run_stream`（`:165-221`）与 settle 路径 | 降级事实与 seal 必须同一事务；"terminal 提交后另开事务补写"即 **STOP** |
| F3-4 reader 确认批语义 | 读 `stream_reader.py` 的 page/watermark/`paused` 与 `cursor.py:140` `advance` | 定义"marker 仅在 prefix entries + final frame 都已应用后才确认"的可测断言 |

**W3 停止条件**：terminal 路径有旁路；降级事实无法与 seal 同事务；需要存第二份全文；需要消耗 producer seq 或新增 entry。

#### W4（S7b/S7c）与 W5（S7d）事实确认

| 任务 | 手段 | 通过判据 |
|---|---|---|
| F4-1 故障注入点清单 | 盘点已有钩子：`ChunkLatch`（`sink.py:71/75`）、`v29/tests/test_harness_crash.py`、`v29/tests/_crash_child.py` | §9 每个向量都有对应注入点或明确新增点；钩子**默认关闭** |
| F4-2 性能测量协议 | 按 Q6 先测噪声 | 固定 warmup/迭代数/报告项；给出"噪声过大则 `not_run: perf_environment_unstable`"的判据 |
| F4-3 回归清单固定 | 列出 G2/G3/G4/G5/HA 的既有 gate 入口 | 在 W4 开始时**一次性写死**，不得临时挑选（Deep Plan §7.5） |
| F5-1 两轮 clean 复现 | `accept --profile g8s / g8s-next / g8-local-agent` 各两轮 | applied 版本集与 probe 号一致、cleanup proof 成立 |
| F5-2 冻结面 diff 为零 | 对 17/22/29/30/31 重算 interior sha256 与 byte 数 | 与 §1.4 的 pin 逐一相等 |

**W4/W5 停止条件**：任一 required 向量未跑；cleanup 失败；超预算；有 major 未闭合；冻结字节 diff 非空。

---

## 4. 切片规格

每片给：目标/非目标、独占写集、依赖、正负例、gate argv、证据字段、`not_run` 规则。

### 4.1 S0 — 合同与写边界冻结（W1，文档 only）

**目标**：把 Deep Plan §16.2 列为 S0 的四项（ACL、锁图、R1/R2、版本 proof）从"计划里的承诺"变成"可审计文书"，并裁决本计划新增的两个机制（wake、final-only）的边界与编号真值。

**非目标**：不写代码、不加 SQL、不改 profile、不重跑 17 实施。

**独占写集**：

```
docs/reviews/v29-g8s-authority-addendum.md              （新建）
docs/reviews/v29-g8s-retention-addendum.md              （新建）
docs/designs/v29-multilang-cordis-agent-2026-12-09.md   （仅 §13.4 的 G8-S 行与阶段说明）
docs/plans/v29-g8-g10-roadmap.md                        （仅 §3 编号/单写点的漂移句）
docs/plans/v29-g8-agent-delivery.md                     （仅 §D.5 "profile 待建"的漂移句）
```

**依赖**：无。**必须先于任何新 SQL。**

**交付内容（逐条可审计）**：

1. **写边界**：主设计 §13.4 增加 G8-S 的 Create/Modify/Forbidden 三行；Forbidden 明确列 17/22/29/30/31 与 14/18/19/20/21/23/25/26/27/28。
2. **锁图**：A/B 两族锁序 + 叠合结论；若 Q5 发现反向锁，写明"禁止在已有反向行锁的 trigger 内再取 advisory"。
3. **ACL**：现有 grant 清单表 + 本计划新增函数的最小授权（只给 `v29_runtime`，绝不 `PUBLIC`）。
4. **R1/R2**：逐类映射表 + "首版不自动删、7 天不是保留承诺、entry/state 不随 R4 清理"的明文。
5. **CAS**：方案 A 成立/不成立的裁决 + 孤儿字节（IO 成功/PG 回滚）只记录不回收。
6. **wake 裁决**：F1-5 的二选一结论 + 为什么 wake 只能是"可丢加速器"（引共同合同 §2 "通知可丢，read 才是事实"）。
7. **final-only 裁决**：降级事实字段、同事务约束、reader 的 replace 帧语义与确认批。
8. **编号真值**：`max=31 / probe=32`；接受"首个新 step = 32，不预占"；并列出 §5.2 的 probe 翻转清单归属。

**正例**：文书齐备；每条断言有 file:line；六项裁决无 "TBD"。
**负例**：发现冻结 step 必须改（→ `D-G8S-FREEZE-001`，停）；CAS 不闭合（→ `D-G8S-CAS-001`，只声明 control stream）；发现 terminal 旁路（→ 停 W3）。

**gate argv**（只读/离线）：

```bash
uv run --frozen python v29/tests/test_cordis_role_audit.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python -m v29.migrations accept --profile g8s-next
```

**证据字段**：`candidate_sha`、`dirty_tree_digest`、上述三条 gate 的 `argv/exit/cases`、锁图与 ACL 对照表（含行号）、六项裁决条目 ID。
**not_run 规则**：S0 是文书切片，**不接受 `not_run`**；任一项无法裁决即整波停止并升级为 STOP。

### 4.2 S4-full — 完整订阅管理器（W2a）

**目标**：把"每连接一轮询"升级为"有界、可共享、可关停、wake 仅加速"的订阅管理器，并证明 producer 永不被 listener 拖慢。

**非目标**：不实现 HTTP/SSE（归 `local_stream_http.py`）；不做跨进程消息总线；不引入第二 poller 权威；不改 G4 `after_event_seq`。

**独占写集**：

```
v29/streams/subscriptions.py            （唯一实现文件，单写人）
v29/tests/test_stream_backpressure.py   （新建）
```

若 W1 裁决 wake 走 SQL，则额外（**仅 migration 单写人**）：

```
v29/cordis/migrations.py、v29/migrations.py、新 SQL 文件、§5.2 的 probe 站点
```

**依赖**：S0 的 wake/锁图裁决；S3 的 `StreamPageSource`/`ReadPrincipal` 接口（已存在）。

**内部拆分（顺序执行，各自独立断言）**：

| 子项 | 内容 | 关键断言 |
|---|---|---|
| 4a 有界队列 | 每 listener ≤64 帧的有界缓冲；满时策略 = 标记该 listener 失效并断开，**不丢控制事件、不阻塞 producer** | 64 帧上限可测；第 65 帧触发断开而非丢帧 |
| 4b 慢消费者 | 注入慢 reader（在 `page()` 之后 sleep），证明 poll 侧不持 DB 事务、writer 提交延迟不受影响 | writer p95 在慢 listener 存在时不回归 >10% |
| 4c 共享 poller | 单进程内一个 poller 服务 N 个订阅；无订阅时 poller 退出且线程计数归零 | `active_count`→0 后 poller 停止、残留线程 = 0 |
| 4d wake（加速器） | 二选一：additive `pg_notify` trigger（新 step）或进程内 post-commit hub；**必须**有 fallback poll | 人为丢弃 100% 唤醒信号后，1 秒内仍读到已提交 entry |
| 4e 关停 | `close_all` + 关停资源矩阵：listener 计数、poller 线程、句柄、未读帧 | 关停后三项计数全 0 且不超时 |

**正例（逐条命中）**：

1. 慢 listener 被断开后，从最后已确认 cursor 重连可追平，无重复、无跳过。
2. 丢弃全部 wake 后 fallback 在 1 秒内追平（Deep Plan §10 "fallback 检测 < 1s"）。
3. 无 listener 时 poller 退出，`active_count==0`。
4. 控制事件在队列满时**不合并**（text delta 可合并但不改权威 entry）。
5. 关停不卡死：`close_all()` 返回后无残留线程。
6. 断线释放 listener 时 run/attempt/send 计数不变（沿用 `test_g8_read_http.py` 的零 drive 断言）。

**负例（必须显式失败）**：

1. writer 因 listener 背压而阻塞 → fail（§7 的 STOP 条件）。
2. 断线触发 cancel 或新 start → fail。
3. wake 丢失导致漏读 → fail（fallback 必须兜住）。
4. 队列满时静默丢控制事件 → fail。
5. 用"丢控制事件"换性能达标 → fail。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_stream_backpressure.py        # 新建
uv run --frozen python v29/tests/test_stream_cursor.py              # 回归
uv run --frozen python v29/tests/test_g8_read_http.py               # 回归
uv run --frozen python v29/tests/test_stream_payload.py             # 回归
uv run --frozen python -m v29.migrations accept --profile g8s-next  # 若加了 step
```

**证据字段**：`cases`、`live`、`max_listeners`、`queue_depth_observed`、`dropped_wakes_injected`、`fallback_recovery_ms`、`writer_p95_baseline_ms` / `writer_p95_with_slow_listener_ms`、`threads_after_close`、`disconnects`、`aborted_runs`（0）、`attempts_delta`（0）、`start_calls`（0）。

**not_run 规则**：若 Q1 未裁决，wake 子项记 `not_run: wake_mechanism_undecided`，**但 4a/4b/4c/4e 必须实跑**——wake 不是 S4-full 的正确性前提。perf 侧噪声过大时只用"writer p95 不回归"的相对判据，不用绝对毫秒。

### 4.3 S6-final-only — 降级替换（W3）

**目标**：sink 失败降级后，最终成功文本以**权威 R1 事实**发布，读面投影为 `model_text_final/v1`（`render=replace`），与 terminal 构成同一逻辑确认批；全文只展示一次。

**非目标**：不新增 entry、不消耗 producer seq、不存第二份全文、不改 17/29/30、不让普通 producer 伪造 Harness fact、不把 token delta 当 receipt。

**独占写集**：

```
v29/cordis/stream_reader.py            （加 replace 帧投影；S3 已收口，此处接管）
v29/streams/sink.py                    （freeze 后记录降级意向）
v29/runtime/provider_stream.py         （把最终 outcome 文本交给降级入口）
v29/tests/test_stream_provider.py      （把 not_run 改为实跑）
v29/tests/test_stream_payload.py       （加降级/替换用例）
新 SQL 文件 + v29/cordis/migrations.py + v29/migrations.py   （仅 migration 单写人）
```

**依赖**：S0 的 final-only 裁决；S5 的 seal 事务（已存在）；S4-full 的失败冻结语义（**W2a 交付 subscriptions.py 的冻结入口；sink.py 的冻结接线在本片**）。

**字段与语义**：降级事实只存 `message_id`、`settled_model_effect`、`replaces_through_seq`、`outcome_digest`，绑定既有最终 outcome digest，**不另存全文**；写入必须与 terminal/seal **同事务**（step 30 注释已把该约束写死）。

**正例**：

1. delta-1/2 正常提交 → 第 3 块 sink 失败冻结 → 最终 settle 提交真实成功文本 → 降级事实与 seal 同事务提交 → reader 返回 `render=replace` 的 `model_text_final/v1`，前缀被替换为完整文本且**恰好一次**。
2. 消费者在 replace 之后、marker 之前断开 → 重连补读，仍恰好一次，无重复前缀。
3. 已提交引用坏字节 → 仍是 quarantine，**不能借 replace 跳过坏条目**。
4. 降级时 `tail_state` 与 terminal 组成同一确认批：两者都应用后才确认 marker cursor。
5. 重读按 `(run_id, message_id, terminal_global_seq)` 去重，零重复。

**负例**：

1. 降级后在 terminal 事务之外补写 → fail。
2. replace 帧新分配 `global_seq` / producer seq → fail。
3. 存第二份全文 → fail。
4. 前缀重复追加（而非替换）→ fail。
5. 借降级伪造已丢 chunk 或跳过坏字节 → fail。
6. sink 失败触发 provider 重发 → fail。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_stream_provider.py
uv run --frozen python v29/tests/test_stream_payload.py
uv run --frozen python v29/tests/test_stream_terminal.py
uv run --frozen python v29/tests/test_stream_cursor.py
uv run --frozen python -m v29.migrations accept --profile g8s-next      # 两轮
uv run --frozen python -m v29.migrations accept --profile g8-local-agent
```

**证据字段**：`final_only_marker`（present/absent）、`replace_frame_emitted`、`replace_applied_once`、`prefix_bytes_before/after`、`outcome_digest`、`seal_global_seq`、`same_transaction_proof`（txid 观测）、`duplicate_apply_count`（0）、`quarantine_entries`、`provider_resends`（0）。

**not_run 规则**：若 W1 裁决 CAS/降级映射不闭合，整片 `not_run: final_only_mapping_unclosed`，且**不得**把 `test_stream_provider.py` 的 57 cases 计为 PASS；台账必须保留 `final_only_marker_absent` 直到真正实跑。

### 4.4 S7 — 故障、恢复、性能与 closeout

#### 4.4.1 S7a restore 原语（W2b）

**目标**：给出可复现 restore drill 手段与 retention 的 RR-003/RR-004 的 stream 侧判据（`G8S` 向量另用 `G8S-RR-001..003` + `G8S-RESTORE-001`），成为 F2 的硬输入。

**非目标**：不声明生产恢复；不实现 PITR（若 Q4 证明不可得）；不改 `ScratchCluster.create` 既有语义。

**独占写集**：`v29/tests/stream_restore_fixture.py`（新建；只交 fixture 与自检）。

**正例**：`stop → copy datadir → start` 后：已提交 entry 全可读；terminal marker 与 `terminal_global_seq` 不变；已 settled outcome 不回写。
**负例**：人为截断 R2 字节 → 自该条起 `quarantine`，坏条目之前正常返回，**零重发、零新派发**。
**事实确认（开工前，先做再写）**：用真实 scratch 走一次 `pg_ctl -m fast stop` → `cp -a data_dir` → 同端口/socket `pg_ctl start`；确认：
1. 已提交 entry 全可读、terminal marker 与 `terminal_global_seq` 不变；
2. 截断 R2 字节后自该条起 quarantine，坏条目之前正常返回；
3. 旧连接不复活、新 reader 用原 cursor 能重连；
4. 明确 fixture API：`stop()/copy_datadir()/start()/reconnect()`，使用 `ScratchCluster.install_dir`、`data_dir`、`socket_dir`、`port`、`database`（connect 校验依赖 socket_dir/database），不改 `ScratchCluster.create` 语义；probe 用 `pg_ctl -m fast`，`ScratchCluster.close()` 的 `-m immediate` 只用于测试收尾，不能当作 restore drill 的 stop 语义。
**gate argv**：本片先跑 `uv run --frozen python v29/tests/stream_restore_fixture.py`（fixture 自检）；fixture 文件必须自带 `if __name__ == "__main__": raise SystemExit(main())` 自检入口，否则该 argv 无输出；S7b 的 `test_stream_restore.py` 再引用。
**证据字段**：`restore_method`（cold_copy / prefix_replay）、`restore_elapsed_ms`、`entries_before/after`、`marker_unchanged`、`quarantine_count`、`resends`（0）、`dispatches_after_restore`（0）。
**not_run 规则**：cold-copy 不可得 → `not_run: pitr_unavailable`，只用 prefix_replay 口径，且不得宣称"PG 恢复点已验"。

#### 4.4.2 S7b 故障矩阵（W4）

**独占写集**：`v29/tests/test_stream_faults.py`（新建）、`v29/tests/test_stream_restore.py`（新建；承载 `G8S-RR-003` 与 `G8S-RESTORE-001`（显式扩展）及 cold-copy/quarantine 向量）。

**必须覆盖（Deep Plan §9 向量）**：

| 向量组 | 断言要点 |
|---|---|
| `G8S-APP-*`（多为已有，本片只补跨切片组合） | append 与 seal 两序、并发 producer |
| `G8S-BP-003/004/005` | 丢 wake fallback、无 listener poller 退出、shutdown 不阻塞 |
| `G8S-TERM-001..006` | 高水位、终态前 chunk 不丢、终态后零 append、cancel/blocked/compensating、successor 不串、barrier 冻结字节不变 |
| `G8S-RR-001..003` + `G8S-RESTORE-001`（显式扩展） | 同世代 crash 重读、旧恢复点、缺字节 quarantine、cold-copy restore 对账（`test_stream_restore.py`）；`G8S-RESTORE-001` 不在 Deep Plan §9，是本计划的显式扩展，G8-F 必须按此名消费，不得复用 retention 的 RR-004 |
| `G8S-SEC-001..004` | 伪造 principal/run、payload 脱敏、role 越权、retry 不重发 |

**负例**：恢复前新派发（→ 停）、迟到结果二次结算（→ fail）、cursor 越未提交（→ fail）、seal 另开事务（→ fail）。

**gate argv**：

```bash
uv run --frozen python v29/tests/test_stream_faults.py
uv run --frozen python v29/tests/test_stream_restore.py
```

**证据字段**：`vector_id` / `verdict`（PASS/FAIL/NOT_RUN）、`observer_diff`（只读对照计数）、`resends`、`new_dispatches`、`settle_receipts`、`quarantine_count`。
**not_run 规则**：任一 required 向量未跑即整片不得 PASS；`NOT_RUN` 必须带 reason 字符串与补证任务。

#### 4.4.3 S7c 性能预算（W4）

**独占写集**：`v29/tests/test_stream_performance.py`（新建）。

**预算（Deep Plan §10，只收紧不放松）**：control append p95 < 20ms；read page 64 entries p95 < 30ms；wake→delivery p95 < 100ms；fallback 检测 < 1s；单 entry inline cap 64KiB；durable chunk 1–16KiB；单 run 文本总预算 256KiB（`stream_reader.py:74` 已有常量）。

**测量协议（须先由 F4-2 定死）**：warmup ≥20 次、采样 ≥200 次、报告 p50/p95/p99 + bytes + listener 数 + PG 版本 + 迭代数；单进程单线程基准；每次测量前后断言连接 IDLE。`test_stream_performance.py` 内固定一个纯函数 `percentile(values, p)`（最近秩，含自测），不得依赖外部库或各波次各自实现。

**负例**：靠丢控制事件达标 → fail；靠把 chunk 合并成更大块达标 → fail；`not_run` 却计入 PASS → fail。

**证据字段**：三类各一组 `p50/p95/p99`、`samples`、`bytes_per_page`、`listeners`、`pg_version`、`env_noise_pct`。
**not_run 规则**：`env_noise_pct > 20%` → `not_run: perf_environment_unstable`，并附三次重复测量原始值。

#### 4.4.4 S7d closeout（W5）

**独占写集**：

```
docs/reviews/v29-g8s-conformance-matrix.md    （新建）
docs/reviews/v29-g8s-deviation-ledger.md      （新建）
v29/README.md                                 （stream API/非目标/命令）
docs/plans/v29-g8-s-implementation-plan-2026-12-31.md  （本文件状态回写）
```

**交付**：两轮完整 clean 复现；§9 全向量登记；G2/G3/G4/G5/HA 回归（清单在 W4 开头一次性写死）；冻结面 diff 为零；零 blocker/major；G8-F 交接包（§8）。

**gate argv（完整一轮，两轮各跑一遍）**：

```bash
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python -m v29.migrations accept --profile g8s-next
uv run --frozen python -m v29.migrations accept --profile g8-local-agent
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_cordis_role_audit.py
uv run --frozen python v29/tests/test_stream_registry.py
uv run --frozen python v29/tests/test_stream_append.py
uv run --frozen python v29/tests/test_stream_model_append.py
uv run --frozen python v29/tests/test_stream_terminal.py
uv run --frozen python v29/tests/test_stream_payload.py
uv run --frozen python v29/tests/test_stream_provider.py
uv run --frozen python v29/tests/test_stream_cursor.py
uv run --frozen python v29/tests/test_stream_backpressure.py
uv run --frozen python v29/tests/test_stream_faults.py
uv run --frozen python v29/tests/test_stream_restore.py
uv run --frozen python v29/tests/test_stream_performance.py
uv run --frozen python v29/tests/test_g8_read_http.py
uv run --frozen python v29/tests/test_g8_joint.py
```

**not_run 规则**：任一 required gate 未跑、cleanup 失败、超预算、有 major → 整轮不得报 G8-S PASS；两轮必须同候选 digest。

---

## 5. 迁移与编号

### 5.1 规则（单写人、additive-only、不预占）

1. **当前真值**：`max(MIGRATION_CATALOG)=31`，probe `=32`（§1.3 证据）。第一个新 step **就是 32**。
2. 本计划**不预留** 32/33/34。由 migration 单写人按波次实际到达顺序分配：若 W2a 的 wake 走 SQL，它先占 32，W3 的 final-only 顺延为 33；若 W1 裁决 wake 不走 SQL，则 32 = final-only marker。
3. 每个新 step 必须同时改：域 registrar `MigrationStep`（`v29/cordis/migrations.py:21`）+ 中央 `MigrationCatalogEntry`（`v29/migrations.py:171-252`）+ `_apply_one_step` 的 guard 分支（`:2367-2445`）+ profile 集合（`:254-334`）+ accepted profile 分派（`:12973`/`:13028`/`:13085`/`:13141`）+ 新 SQL 文件的 `-- v29-migration-step:` 标记对（`:706-736`）。
4. step 内不得自带 `BEGIN;`/`COMMIT;`（`:726-727`）。每 step 单事务 + advisory `829051001` + 同事务 ledger。
5. **不改** 17/22/29/30/31 及 14/18/19/20/21/23/25/26/27/28 任何字节；guard 会以 `digest_mismatch` 拒绝。
6. 保留洞 6 永久（`:304`）。

### 5.2 probe 翻转清单（登记第一个新 step 后：max=32，probe=33）

> 下表的“当前”是 2026-12-31 基线（max=31 / probe=32）的实际形态；“目标”是登记 step 32 后的形态。所有真 probe 数字 +1；**不得**用 `sed -i 's/32/33/g'` 全局替换。

| 文件 | 当前（31→32） | 目标（32→33） |
|---|---|---|
| `v29/migrations.py` | `VALUES (32,'0032_unknown',…)` 于 11284/12828/12998/13055/13111/13169；accept 打印 `probe=32` 于 12883/13020/13077/13133/13191 | `VALUES (33,'0033_unknown',…)`；`probe=33` |
| `v29/tests/test_contracts.py` | 1508-1516（`step7._replace(version=32)` 构造 unknown 案）、1565-1570（`unknown_version==32`、`rows=[(32,'0032_unknown',…)]`） | `_replace(version=33)`、`==33`、`[(33,'0033_unknown',…)]`、`"unknown version 33"`（原 :1510/:1515） |
| `v29/tests/test_stream_registry.py` | 96-97、565 | `+1==33`、`0033_unknown` |
| `v29/tests/test_stream_terminal.py` | 121-123：`max==31` / `==32` | `max==32` / `==33`；`+1 not in catalog` 保留 |
| `v29/tests/test_stream_model_append.py` | 124 `max==31`；125-126 | `max==32`；`+1==33` |
| `v29/tests/test_g5_registry.py` | 106-107 | `+1==33` |
| `v29/tests/test_g5_executor_registry.py` | 142-143、372 | `+1==33`、`0033_unknown` |
| `v29/tests/test_g7_registry.py` | 119-120、1041（INSERT 32）、1054（DELETE version=32）、1217（`probe=32`） | `+1==33`、`0033_unknown`、`DELETE version=33`、`probe=33` |
| `v29/tests/test_harness_registry.py` | 84-85、1098 | `+1==33`、`0033_unknown` |
| `v29/tests/test_harness_binding.py` | 118 | `+1==33` |
| `v29/tests/test_harness_attempt.py` | 695-696 | `+1==33` |
| `v29/tests/test_harness_lifecycle.py` | 1019：只有 `+1 not in catalog`，没有等式断言 | 只需保持 `not in`（无需 `+1==33`） |
| `v29/tests/test_harness_r2_prereq.py` | 118 | `+1==33` |
| `v29/tests/test_episode_registry.py` | 92-93、357 | `+1==33`、`0033_unknown` |
| `v29/tests/test_episode_snapshot.py` | 267：只有 `+1 not in catalog` | 只需保持 `not in`（无需 `+1==33`） |
| `v29/tests/test_cleanup_debt_registry.py` | 82-83、417 | `+1==33`、`0033_unknown` |
| `v29/tests/test_g2_successor_ready.py` | 358：label `unknown_probe_30`（实际检查 `max+1`） | label 更新为 `unknown_probe_33`；断言随 `max+1` 自动为 33 |
| `v29/tests/fv2_final_migration_revalidation_harness.py` | 184：`unknown_version = max(catalog)+1`（动态，无等式断言） | 无需改；随 `max+1` 自动为 33 |

**绝对不要动（与 probe 无关的同值数字）**：`test_cordis_inverse.py:585,952`（seq/pin 计数；`:576` 不命中该 grep，已移除）、`test_harness_protocol.py:1694`（`MAX_DEPTH==32`）、`test_m2_port_boundary.py:321`（JSON 深度）、`test_stream_cursor.py:1227`（分页 `limit==32`）、`test_g2_successor_binding.py:259,284`（M8R 32 lanes；`:436` 不命中该 grep，已移除）、`a2_m8c_successor_matrix.py:237`、`v29/migrations.py:1514`（reference 函数计数 32）、`v29/runtime/harness_protocol.py`（`MAX_DEPTH==32` 等）、`v29/migrations.py:2233/2439/2474`、`test_native_service_registry.py:450`（step 31 版本）、`test_stream_terminal.py:201`（`dataclasses.replace(real, version=32)` 是 step 30 guard 的负例，不是 probe；guard 要求 `version == 30`，32/33/34 都仍被拒，**不要改**）。

> 单写人必须先 `grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 31\|== 32\|probe=32\|version *= *32\|_replace(version=32)\|32 not in"` 全量列出、逐条判定“真 probe / 无关”（`== 31` 是 max 断言，`version *= *32` 是探针行清理（含 g7:1054 的 `DELETE … WHERE version = 32`），`_replace(version=32)` 是 unknown 案构造），把清单写进当次提交说明；**不得** `sed -i 's/32/33/g'`。
> W2a 的 wake 已裁决走 SQL（W1，见 authority addendum）：step 32 = wake、step 33 = final-only。必须逐波完整翻（W2a: 32→33；W3: 33→34），每跳都逐站点改；不允许只翻一次就登记第二个。

### 5.3 新 step 的 profile/registry 镜像（B2/N1）

新 step 登记不只改 probe；它同时改变 profile 集合与多处镜像断言。**step 32（以及可能的 33）属于 G8-S 的 `g8s-next`，并因此进入 `g8-local-agent`**（A3 使用的 profile）。单写人必须同步：

| 面 | 位置/断言 | 目标 |
|---|---|---|
| 中央 profile | `G8S_NEXT_REQUIRED_VERSIONS`、`G8_LOCAL_AGENT_REQUIRED_VERSIONS`、`REGISTRY_PROFILE_REQUIRED_VERSIONS/ALLOWED_VERSIONS`、`accept()` 分派 | `g8s-next = g5h ∪ {29,30,32}`（若 wake 也占 step 则 `{29,30,32,33}`）；`g8-local-agent = g8s-next ∪ {31}` |
| 全 registry 断言 | `test_contracts.py:1657-1658` `G7 ∪ {29,30,31}` | `G7 ∪ {29,30,31,32}`（含 wake 时再 ∪{33}） |
| g8s-next 镜像 | `test_stream_model_append.py:73/129/131/135/139/164/169/176/182/989-990`；`test_stream_terminal.py:70/126/128/132/136/164/170/177/183/896-897`；**`test_stream_payload.py:477`、`test_stream_provider.py:306`**（`applied[-1] == 30`） | `EXPECTED_PROFILE` 加 32；`set(G8S_NEXT)-set(G5H)=={29,30,32}`；`applied[-1] == 32`（wake 先占则 33）；`applied.count(29/30/32)==1` |
| `applied[-1]` 消息串 | `test_stream_payload.py:477`、`test_stream_provider.py:306`（`"g8s-next chain applies through step 30"`）；`test_stream_model_append.py:990`、`test_stream_terminal.py:897`（`"step 30 is the last applied step"`） | W2a（wake 占 32）改 `32` + 文案 "through step 32" / "step 32 is the last applied step"；W3（final-only 占 33）再改 `33` + 对应文案；断言值与消息串必须同次改 |
| g8-local-agent 尾部 | `test_g8_joint.py:136` `[-3:] == (29,30,31)`、`:138` `32 not in`、`:308` `[-3:] == (29,30,31)`；`g8_joint_fixture.py:4` 文档 | W2a（wake 32）：`:136`/`:308` 改 `[-4:] == (29,30,31,32)`，`:138` 改 `33 not in`；W3（final-only 33）：`[-5:] == (29,30,31,32,33)`，`:138` 改 `34 not in`；fixture 文档同步 |
| native 注册 | `test_native_service_registry.py` / `test_native_service_live.py` 用 `G8_LOCAL_AGENT_REQUIRED_VERSIONS` 动态取值 | 通常无需改；若硬编码尾部则同步 |

**顺序**：先由单写人登记新 step + 改 profile + 改上述镜像 + 翻 probe，四件事同一次提交；否则 `accept` 与 registry 回归必红。`v29/migrations.py:11283` 的注释仍写旧 probe，登记时一并更正。

**本轮编号裁决（W1）**：wake 走 SQL，step 32 = wake，step 33 = final-only；W2a 先完整翻到 33，W3 再完整翻到 34。每跳都要逐站点改；不允许只翻一次就登记第二个。

---

## 6. 证据代数

Gate 结论只能由下列字段的**机器值**组合得出；文书、Oracle、review 只是 change-control，不得替代（AGENTS.md 授权模型）。

| 维度 | 必填字段 | 判定规则 |
|---|---|---|
| 候选 | `candidate_sha`、`dirty_tree_digest`、`upstream_bound` | 两轮 clean 复现必须同 `candidate_sha` |
| 入口 | `argv`（完整，含 `uv run --frozen python`）、`exit_code`、`cases`、`profile` | `exit_code != 0` 该轮无效；`cases` 不得低于台账基线（append 789、cursor 382、payload 127、terminal 272、read_http 300） |
| 迁移 | `applied_versions`、`probe_version`、`cleanup_proof`、每个冻结 step 的 `interior_sha256` + `bytes` | applied 集合精确等于 profile 定义；probe 等于 `max+1`；冻结 step 的 hash/bytes 与 §1.4 逐一相等 |
| observer 差量 | `start_calls`、`attempts_delta`、`sends_delta`、`settle_receipts`、`driver_settle_calls` | 断线重连/只读重读必须全 0 增量；用真实计数器，不用 dead counter（台账 §3c B1） |
| payload | `payload_digest`（sha256）、`byte_length`、`unique_digest_count`、`entries_count` | `byte_length` 等于实际字节；同 digest 异字节必须被拒 |
| cursor | `after_global_seq`、`terminal_global_seq`、`earliest_retained_global_seq`、`tail_state` | cursor 不得越过未提交/未证明安全的 watermark；`paused` 时不发 terminal |
| seal | `seal_global_seq`、`same_transaction`（txid 观测）、`post_terminal_appends`（0） | seal 与 terminal 同事务；marker 后零 append |
| 慢消费者/丢 wake | `listeners`、`queue_depth`、`dropped_wakes_injected`、`fallback_recovery_ms`、`writer_p95_with_slow_listener_ms` | fallback ≤1s；慢 listener 存在时 writer p95 不回归 >10% |
| 断线补读 | `disconnects`、`resume_from_cursor`、`duplicate_frames`（0）、`skipped_frames`（0）、`new_starts`（0） | 补读连续且零新增 start/attempt/send |
| restore | `restore_method`、`entries_before/after`、`marker_unchanged`、`quarantine_count`、`resends`（0）、`dispatches_after_restore`（0） | 恢复前任何新派发即 fail |
| 性能 | `p50/p95/p99`、`samples`、`env_noise_pct`、`bytes_per_page`、`listeners`、`pg_version` | 超预算即 fail；噪声 >20% 记 `not_run` 并附原始值 |

**脱敏红线**：公开证据只含状态/计数/digest/argv/字节数；不记 provider key、`Authorization`、原始 prompt、正文、`reasoning`、tool payload、resume token。原始日志 0600 + gitignored（沿用台账 §3 的 `prompt-exports/*.log` 做法）。

---

## 7. 停止条件（全局，触发即停该切片）

1. writer 需要等 listener 才能正确。
2. 断线必须 cancel run 才能正确。
3. cursor 可能越过未提交事件。
4. seal 需要另开事务、或 terminal 提交后补 seal。
5. 恢复（restore）之前发生任何新派发。
6. 需要第二套 stream 权威（第二 offset/cursor/receipt/event log）。
7. 必须修改冻结 step 17/22/29/30/31（或 14/18/19/20/21/23/25/26/27/28）的字节。
8. 需要把 `pg_notify`/Pub-Sub 当**交付路径**而非可丢加速器。
9. 需要修改 session v1 信封或 G4 `after_event_seq` 语义。
10. CAS/降级映射无法闭合却仍想声明 durable text 完成。
11. sink 失败导致 provider 自动重发。
12. 性能达标依赖丢控制事件或合并权威 entry。
13. 用 G8-S 子集替代 G8-F。
14. 引入持久执行增强（ownership token / recovery budget / `app_version` / patch / 自动接管 / 跨版本恢复）。

---

## 8. 与 G8-F 的交接（G8-S → F1/F2）

G8-S 必须在 F1 开始前交付下列**可复用工件**，否则 F1/F2 对应行只能 `not_run`：

| 工件 | 消费方 | 交付位置 | 为什么是硬输入 |
|---|---|---|---|
| **stream 向量矩阵**（§9 全量 + verdict） | F1（crash/concurrency）、F2（security/restore） | `docs/reviews/v29-g8s-conformance-matrix.md` | F1/F2 不得自造向量编号；`G8S-RR-*`/`G8S-SEC-*` 直接进 F2 分母 |
| **restore drill 收据 + RR 映射** | F2 `test_restore.py` | §4.4.1 的 fixture + S7b 的 `test_stream_restore.py` + matrix 的 RR 段 | F2 正例是"同 generation 正确重读、可信根/正常 scratch restore 对账后才 reopen"；无 drill 格式无法对账 |
| **故障注入 hook（默认关闭）** | F1 crash 矩阵、F2 资源/收尾失败 | `ChunkLatch`（`sink.py:71/75`）+ `_crash_child.py` 模式 + S7b 钩子 | F1 需要"已提交且 ACK 丢失只读返回同 receipt"的注入点；hook 由 G8-S 单写人提供，不由集成者叠补丁 |
| **证据字段与脱敏格式** | F1/F2/F3 全部 | 本文件 §6 | F3 冻结时须"按冻结输入重算"，字段不一致无法重算 |
| **声明范围文书**（只做已声明语义） | F1/F2/F3 | `v29-g8s-authority-addendum.md` + `v29-g8s-deviation-ledger.md` | F1/F2 只能验证"已声明的提交/身份/结算/读取语义"；越界等于偷偷引入持久执行增强 |
| **四条最小故障判据的实测锚点** | F1/F2 | S7b 向量 | [路线图 §5](v29-g8-g10-roadmap.md) 的四条判据（模型已发未知→不重发、ACK 丢失→原身份重读、native 迟到→不新成功、UI 重连→零新增）需要 G8-S 侧的可观测计数 |
| **两轮 clean 复现记录** | F3 冻结 | matrix + ledger | F3 拒绝跨候选混证 |

**G8-S 明确不交给 F 的东西**：不交"通用 durable execution 已具备"的声明；不交生产启用；不交签名/隔离；不交 G10 正式 Gate。`model-aware recovery promotion` 与 `v29_exec` owner 控制字符准入仍是 residual，**继续 `not_run`**（台账 §1/§4）。

---

## 9. `not_run` 清单（本计划结束时的合法 not_run）

| 项 | 原因码 | 依据 |
|---|---|---|
| 真实删除 / R4 reclamation | `deletion_disabled_by_design` | `retention.py:40`、`:127`；Deep Plan §16.1 |
| PITR / 生产恢复点 | `pitr_unavailable`（若 Q4 不成立） | `ScratchCluster` 无 basebackup/archive 原语 |
| 性能绝对毫秒判据 | `perf_environment_unstable`（噪声 >20%） | §4.4.3 协议 |
| wake 走 SQL 的形态 | `wake_mechanism_undecided`（Q1 未裁决时） | §4.2 not_run 规则 |
| final-only 替换 | `final_only_mapping_unclosed`（若 W1 裁决不闭合） | §4.3 |
| model-aware recovery promotion | `not_implemented` | 台账 §1 residual |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | 台账 §1 |
| 跨进程唤醒 | `out_of_scope_single_process` | 共同合同 §2「通知可丢」 |
| 生产启用/签名/隔离 | `not_in_scope` | 本计划 §2.2 |
| G8-F 全矩阵、G10 正式 Gate、G9 | `not_in_scope` | 台账 §5 |

**规则**：`not_run` 不得计入 PASS；每个 `not_run` 必须带 reason 字符串与"补证任务"（谁、在哪个 gate、需要什么前置）。

---

## 10. 收尾工件与提交纪律

每波完成且全部 gate 绿后：更新 `v29-g8s-conformance-matrix.md` 与 `v29-g8s-deviation-ledger.md`；按路径逐项 `git add`（**禁止** `git add -A`/`.`）；`git commit -m "<版本>: <祈使句>"`；`git push origin main`。一次波次一次提交，不积压。共享文件（`migrations.py`、`contracts.py`、`stream_reader.py`、README、matrix/ledger）由单写人串行。提交前确认无 `.env`/key 类文件被携带。

**本计划阶段不得**实现代码、跑真实 provider 或 commit/push——本文件是唯一交付物。

---

## 11. 风险与未决

| 风险 | 影响 | 缓解 |
|---|---|---|
| Q1/Q5 未裁决（trigger 与锁序） | W2a/W3 可能被迫改为纯进程内 wake 或 `advance_v3` 路线 | W1 先做 scratch copy 试验；不通过则选零 SQL 方案，正确性不受影响 |
| Q4 restore 原语缺失 | S7a 只能降级为 prefix_replay | 显式 `not_run: pitr_unavailable`；F2 相应行不得冻结 |
| 性能噪声 | 绝对预算不可达 | 相对判据（writer p95 不回归）+ 三次重复原始值 |
| probe 翻转遗漏 | 多个 registry gate 全红 | §5.2 逐条清单 + 单写人复核，禁止全局替换 |
| 文档漂移（路线图 `28`/probe `29`、D.5 "profile 待建"） | 实施者按旧号分配，与 29/30/31 冲突 | W1 F1-7 + W5 一并修正；以台账 `:8` 与代码为准 |
| final-only 与 seal 同事务的实际可行性 | 可能要改受 pin 保护的 settle 路径 | W3 F3-1/F3-3 先证路径全覆盖与同事务；不可行即 STOP，不发明"提交后补写" |
| 把 S4-full 的 wake 当正确性前提 | 悄悄引入第二通知权威 | 共同合同 §2「通知可丢，read 才是事实」写进 S0 文书与 S4 负例 |

---

## 12. 参考

- [共同合同](../designs/v29-g8-g10-common-contract.md) §1（唯一权威表 G8-S 行）、§2（时序图与 seal/reader 不变量）
- [G8-S Deep Plan §16](v29-g8-durable-run-streams-deep-plan-2026-12-26.md#16-f73faab2-重审首版与完整矩阵)：§16.1 首版写读合同与停点；§16.2 WP0–WP7 派工表（S0–S7 原始定义）；§9 向量清单；§10 性能预算；§13 Stop 条件
- [G8 交付计划](v29-g8-agent-delivery.md) §C（F1/F2/F3 分母）、§D.4（latch/crash 判定）、§D.5（S1/S2 最小文本流合同）
- [G8–G10 路线图](v29-g8-g10-roadmap.md) §1（DAG）、§3（单写点与编号规则）、§5（延期决定与四条判据）
- [持久执行先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md) §0、§9、§10
- [交付证据台账](../reviews/v29-g8-delivery-ledger-2026-12-31.md) §1/§2/§3b/§4/§5
- [保留/恢复底线](../designs/v29-retention-restore.md)：R1/R2（`:55-56`）、RR-003/RR-004（`:69-70`）、restore 检查单（`:77`）
- 实现坐标：`v29/cordis/{schema_v3_streams,schema_v11_model_text,schema_v12_terminal_seal}.sql`、`v29/cordis/{stream_reader,stream_writer}.py`、`v29/streams/{contracts,producer,cursor,retention,subscriptions,payload_store,sink}.py`、`v29/runtime/{local_stream_http,provider_stream}.py`、`v29/migrations.py`

---

## 13. W5 收口记录（2026-12-31）

- 切片：S0、S4-full、S6-final-only、S7a/S7b/S7c/S7d 已交付；G8-F 仍未执行。
- 迁移：step 32（wake）、step 33（final-only）additive 登记；`max=33`、probe `34`；`g8s-next = 1..25,29,30,32,33`、`g8-local-agent = g8s-next + 31`。
- 证据：[conformance matrix](../reviews/v29-g8s-conformance-matrix.md)、[deviation ledger](../reviews/v29-g8s-deviation-ledger.md)、[authority addendum](../reviews/v29-g8s-authority-addendum.md)、[retention addendum](../reviews/v29-g8s-retention-addendum.md)、`v29/README.md`。
- 两轮 clean：`accept --profile g8s / g8s-next / g8-local-agent` 各两轮；全 gate set 两轮 exit 0；同候选 `9212a40e`（工作树未提交候选）。
- 合法 not_run：真实 provider 网络/A3 重跑、真实删除、PITR/生产恢复点、G8-F/G10/G9、跨进程 wake；RR-002 同点 cold-copy residual 已披露。
- 本文件不改变 G8-F 的 F0/F1/F2/F3 分母；F0 必须重读实际 `max+1`、profile 集合与 S-1…S-7 交付面。
