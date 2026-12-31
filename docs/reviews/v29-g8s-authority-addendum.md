# V29 G8-S S0 Authority Addendum：写边界、锁图、ACL、CAS、wake 与 final-only

- 日期：2026-12-31
- 基线：本地 `main` = `9212a40e`（产品代码 = `9aaa0acb`；`9212a40e` 只新增 G8-S/G8-F 计划与评审文档）
- 输入计划：`docs/plans/v29-g8-s-implementation-plan-2026-12-31.md`（W1 开始时 699 行，sha256 `d6979e4c8df3e7996b8ca1f2bbeffca25bc8e651a31fc0a1515b3cfb2d42f125`；W1 修完 r4 minor 后 702 行，sha256 `348ee9fbf966e8e11e937a3d8fc76e6ecb47984014f0a41f1071a636965dd32b`）
- 输入评审：`docs/reviews/v29-g8-s-plan-review-r4-2026-12-31.md`（verdict `accept`，sha256 `1246f96c93869548705b0a936d8999e453e9fdc5604345d28d9b0362d21e9238`）
- 状态：**S0 文书裁决**。不是实现、不是 Gate PASS、不是生产启用。本文只把 G8-S 计划 §4.1 的六项裁决中的五项（锁图/ACL/CAS/wake/final-only）与编号真值写成可审计事实；R1/R2 与 restore 口径见 [`v29-g8s-retention-addendum.md`](v29-g8s-retention-addendum.md)。
- 证据口径：每条断言给 `file:line`；实跑 gate 给 `argv`、`exit_code`、`cases`。未跑项明确 `not_run`，不用散文替代。

---

## 0. 一页裁决

| 编号 | 裁决 | 结论 | 证据锚点 |
|---|---|---|---|
| A1 | 写边界 | G8-S 只拥有 durable run stream 的写/读/水位/字节引用；不拥有模型调用、执行结果、cancel、HTTP/SSE/前端、第二 stream 权威 | 本文件 §1；[共同合同](../designs/v29-g8-g10-common-contract.md) §1 G8-S 行 |
| A2 | 锁图 | 两族锁序叠合**无环**；禁止“持 `runs` 行锁再取 `pg_advisory_xact_lock(24,1)`”；seal trigger 不取 advisory | 本文件 §2；`schema_v3_streams.sql:323-337/:179-211`；`schema_v12_terminal_seal.sql:27-45` |
| A3 | ACL | runtime/loader/operator/readonly/PUBLIC 均无 stream 表 DML；`append_model_text` 仅 `v29_runtime`；裸 `run_stream_append` 无 EXECUTE；`run_stream_project_entry` 仅 `v29_runtime` | 本文件 §3；`test_stream_registry.py` 197、`test_stream_model_append.py` 318、`test_stream_terminal.py` 272 全绿 |
| A4 | CAS | **方案 A 成立**：`ImmutableByteStore` 是 R2 CAS root；`run_stream_payloads` 只是索引，不是第二 CAS root；孤儿字节只记录不回收 | 本文件 §4；`payload_store.py:16-19/:184-.../:406-435`；`schema_v3_streams.sql:106-124` |
| A5 | wake | **选 (a) additive `pg_notify` trigger**：step 32，`AFTER INSERT ON run_stream_entries`，只发 hint、必须 fail-open、必须有 fallback poll；final-only 顺延 step 33 | 本文件 §5；Q1 scratch probe 见 §5.2 |
| A6 | final-only | 降级事实只存 `message_id/settled_model_effect/replaces_through_seq/outcome_digest`，与 terminal/seal **同事务**；reader 投影 `model_text_final/v1`（`render=replace`），与 terminal 同一确认批；不新增 entry、不消耗 producer seq、不存第二份全文 | 本文件 §6；`schema_v12_terminal_seal.sql:29-33/:47-56` |
| N | 编号 | 当前 `max(MIGRATION_CATALOG)=31`、probe `=32`；首个新 step **32**；wake 占 32 后 probe 33，final-only 占 33 后 probe 34 | 本文件 §7；catalog/profile 实测见 §7.1 |

**未触发的偏差条目**：`D-G8S-FREEZE-001`（需改冻结字节）未触发；`D-G8S-CAS-001`（CAS 不闭合）未触发；无 ACL 越权；无锁图环。Q1 的“SQL wake 形态”已裁决，不记 `wake_mechanism_undecided`。

---

## 1. A1 写边界（Create / Modify / Forbidden）

### 1.1 唯一权威与不拥有

G8-S 的第一权威仍是 Cordis 的 `v29_cordis.events(global_seq)` + 单行 `event_allocator`；`run_stream_entries` 是索引，`run_stream_producers` 是 producer CAS 水位，`run_stream_state` 是 incarnation/seal 水位，R2 字节只在受控 immutable store。共同合同 §1 已写死：stream writer 用 `events/global_seq` 唯一顺序，entry 是索引，producer CAS 去重，payload 只指向 R2；reader 按 principal/session/generation/run 授权；“不拥有模型调用、执行结果或 cancel；不从可丢 projection、NOTIFY 或 AG-UI 事件号推进 cursor”。

**本裁决明确不拥有**：模型/工具执行、V25 结算、G4 run 状态机、cancel 语义、HTTP/SSE/AG-UI 映射、第二 offset/cursor/receipt/event log/scheduler/server、真实删除与生产启用。

### 1.2 G8-S 写集（S0 冻结）

| 类别 | 路径 | 说明 |
|---|---|---|
| Create | `v29/tests/test_stream_backpressure.py` | W2a：有界队列/慢消费者/共享 poller/wake/关停 |
| Create | `v29/tests/stream_restore_fixture.py` | W2b：cold-copy restore fixture + `__main__` 自检 |
| Create | `v29/tests/test_stream_faults.py`、`v29/tests/test_stream_restore.py`、`v29/tests/test_stream_performance.py` | W4：§9 向量、restore、性能 |
| Create | 新 SQL 文件（step 32 wake；step 33 final-only） | 仅 migration 单写人；文件名按计划 §5.1 命名，不预占 |
| Create | `docs/reviews/v29-g8s-authority-addendum.md`、`v29-g8s-retention-addendum.md`、`v29-g8s-conformance-matrix.md`、`v29-g8s-deviation-ledger.md` | S0/W5 文书 |
| Modify | `v29/streams/subscriptions.py` | W2a：唯一实现文件（wake consumer/有界队列/共享 poller/关停） |
| Modify | `v29/cordis/stream_reader.py` | W3：`model_text_final/v1` replace 投影与确认批 |
| Modify | `v29/streams/sink.py` | W3：freeze 后的降级意向接线（不新增权威） |
| Modify | `v29/runtime/provider_stream.py` | W3：把最终 outcome 文本交给降级入口 |
| Modify | `v29/tests/test_stream_provider.py`、`v29/tests/test_stream_payload.py` | W3：把 `not_run` 改为实跑；加降级/替换用例 |
| Modify | `v29/tests/test_stream_registry.py`、`test_stream_model_append.py`、`test_stream_terminal.py`、`test_stream_payload.py`、`test_stream_provider.py`、`test_g8_joint.py`、`g8_joint_fixture.py` 及计划 §5.2/§5.3 列出的 probe/profile 镜像测试 | 仅 migration/集成单写人同次提交；逐站点改，不全局替换 |
| Modify | `v29/cordis/migrations.py`、`v29/migrations.py` | 仅 migration 单写人：新 step、guard、profile、accept 分派、probe |
| Modify | `v29/README.md` | W5：stream API/非目标/命令 |
| Modify | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`docs/plans/v29-g8-g10-roadmap.md`、`docs/plans/v29-g8-agent-delivery.md` | 仅 W1 指定段落的漂移修订 |

### 1.3 Forbidden（硬墙）

1. **冻结 step 字节一律不动**：17、22、29、30、31，以及 14、18、19、20、21、23、25、26、27、28。guard 会以 `digest_mismatch` / `guard_artifact_invalid` 拒绝；不得重签 manifest、覆盖 pin 或改 guard 常量。
2. **不新增第二 stream 权威**：不新建 offset/cursor/receipt/event log/session/ledger/approval 权威；不引入“先预留 offset 再 dedupe”的 Hatchet 式顺序。
3. **不把 NOTIFY 当交付路径**：wake 只能是可丢加速器；fallback poll 是正确性兜底；通知丢失不得导致漏读。
4. **不做真实删除 / R4 reclamation**：`DELETION_ENABLED=False` 保持；不把“7 天”当保留承诺。
5. **不做 HTTP/SSE/前端**：S4 只交 transport-neutral subscriptions；`v29/runtime/local_stream_http.py` 的既有行为不在 W2a 改写；CopilotKit 不进本轨写集。
6. **不改 G4 `after_event_seq`、session v1 信封、AG-UI event id**。
7. **不做生产启用/签名/隔离**；不把 G8-S 当 G8-F。
8. **测试不联网、不跑真实 provider**；真实模型只在既有 A3/A4 受控入口，本计划不重跑。

---

## 2. A2 锁图（F1-1）

### 2.1 两族锁序

**族 A：append / model-text append（advisory 先）**

```text
pg_advisory_xact_lock(24,1)
  -> runs FOR UPDATE
    -> run_stream_producers FOR UPDATE
      -> run_stream_state FOR UPDATE
        -> event_allocator UPDATE
          -> events INSERT
            -> run_stream_entries INSERT
```

- `schema_v3_streams.sql:323`（advisory）→ `:325`（runs）→ `:333`（producers）→ `:337`（state）→ `:405`（allocator）→ `:415`（events）→ `:420`（entries）。
- `schema_v11_model_text.sql:197`（advisory）→ `:199`（runs）→ `:207`（producers）→ `:211`（state）→ `:318`（allocator）→ `:327`（events）→ `:333`（entries）。
- `schema_v3_streams.sql:434-644` `run_stream_project_entry` 是族 A 的“只投影已存在 event”变体：`runs`（`:549`）→ `producers`（`:557`）→ `state`（`:561`）→ `entries`（`:631`），**不取 advisory**；调用方在组合事件写入时持共享 advisory（函数注释 `:639-640` 写死）。

**族 B：terminal seal（run 行锁先，无 advisory）**

```text
runs 行锁（由执行 UPDATE 的事务已持有）
  -> run_stream_state FOR UPDATE
    -> event_allocator UPDATE
      -> events INSERT (run_stream_closed marker)
        -> run_stream_state UPDATE (closed/terminal_global_seq)
```

- `schema_v12_terminal_seal.sql:80-86` 的 `AFTER UPDATE OF status` 行触发器；函数 `:58-75` 只做两个状态 guard 后 `PERFORM seal_run_stream(NEW.run_id)`。
- `seal_run_stream` 的锁序：`schema_v3_streams.sql:179`（runs，已由更新事务持有）→ `:183`（state）→ `:193`（allocator）→ `:207`（events）→ `:211`（state update）。
- 触发器注释 `schema_v12_terminal_seal.sql:27-45` 明写：**不得**在已持有 run 行锁后再取 `pg_advisory_xact_lock(24,1)`；这正是反向锁序。

### 2.2 叠加 G4 / barrier / effect 写路径

- `advance`：`pg_advisory_xact_lock(24,1)`（`schema_v2.sql:278`）→ 请求/效果行（`:286`/`:338`）→ `lock_closure`（`:1509-1560`，类型顺序 `scopes→runs→effects→installs→fibers→episodes→contributions→pins`）。advisory 永远在行锁之前。
- `session_start`/`session_cancel`/`session_steer`/`session_respond`：session advisory → 全局 `(24,1)`（`runtime/schema_v1.sql:551/553`、`:653/655`、`:770/772`、`:910/912`）→ binding/run/effects。
- `session_refresh_run`：`runs FOR UPDATE`（`runtime/schema_v1.sql:983`）→ 可能的 `UPDATE runs SET status`（`:1033-1036`）→ pins（`:1037`）；**不取 advisory**。这是 terminal 触发器的合法调用者。
- `session_cancel` 的 `UPDATE runs SET status`（`:704`）只把 `waiting_interaction` 改为 `running`，不是 terminal；`session_respond`（`:953`）同样；`session_steer`（`:858`）只改 `pending_steer`/generation，不动 status；`blocked_unknown`（`:1010`）不是 terminal。

### 2.3 现有 trigger 叠加（Q5）

实测 `g8s-next` scratch（step 31 后）上，`runs`/`events`/`effects`/`run_stream_entries` 的非内部 trigger：

| 表 | trigger | 来源 | 行为/锁 |
|---|---|---|---|
| `runs` | `runs_graph` | step 7，`schema_v2.sql:6477` | `CONSTRAINT ... DEFERRABLE INITIALLY DEFERRED`，`guard_fiber_graph()` 只读 `fibers/pins/runs`（`:1057-1100`），无 `FOR UPDATE` |
| `runs` | `runs_immutable` | step 7，`:6465` | `guard_immutable()` 只检查不可变字段（`:1101-1170`），无锁 |
| `runs` | `runs_g4_runtime` | step 9，`runtime/schema_v1.sql:63` | 只改 `NEW.revision`/检查 terminal 不可变，无锁 |
| `runs` | `runs_terminal_stream_seal` | step 30，`schema_v12:80` | seal（run 已锁 → state → allocator） |
| `events` | `events_no_update`/`events_no_delete`/`events_no_truncate` | step 7，`schema_v2.sql:6478-6480` | 只拒绝变更；**无 INSERT trigger** |
| `run_stream_entries` | 无 | step 17/29/30 | 截至 step 31 无 trigger |

**结论：无环。** 唯一禁止的反向路径是“已经持有 `runs` 行锁 → 再取 `pg_advisory_xact_lock(24,1)`”。新的 wake trigger 若落在 `run_stream_entries AFTER INSERT`，只允许 `pg_notify`，不得取 advisory、不得 `FOR UPDATE`、不得读写任何表；否则 STOP。

### 2.4 锁图 STOP 条件

- 出现“持 run/state/producer 行锁后取 `(24,1)`”的新路径。
- wake 或 final-only 需要在 `runs`/`events` trigger 内取 advisory 或行锁。
- 任何新 trigger 使 append 等待 listener，或使 listener 成为提交前置。

---

## 3. A3 ACL / role（F1-2）

### 3.1 现有 grant 清单

| 对象 | owner | grant | 证据 |
|---|---|---|---|
| `run_stream_event_kinds`、`entries`、`producers`、`state`、`payloads`、`retention` | `v29_cordis_executor` | `SELECT` → `v29_runtime, v29_readonly`；无 INSERT/UPDATE/DELETE/TRUNCATE | `schema_v3_streams.sql:646-651`；`test_stream_registry.py:313-365` |
| `run_stream_project_entry(bytea)` | `v29_cordis_executor` | `EXECUTE` → `v29_runtime` only | `schema_v3_streams.sql:643-644` |
| `run_stream_append(bytea)` | `v29_cordis_executor` | **无任何 EXECUTE**（仅 `REVOKE ALL ... FROM PUBLIC`） | `schema_v3_streams.sql:430-432` |
| `seal_run_stream(uuid)` | `v29_cordis_executor` | **无任何 EXECUTE** | `schema_v3_streams.sql:219-221` |
| `run_stream_closed_payload_valid(jsonb)`、`run_stream_is_sealed(uuid)` | `v29_cordis_executor` | 无 EXECUTE；PUBLIC revoked | `schema_v3_streams.sql:153-163` |
| `model_text_chunk_payload_valid(jsonb)` | `v29_cordis_executor` | 无 EXECUTE；PUBLIC revoked | `schema_v11_model_text.sql:101-103` |
| `append_model_text(bytea)` | `v29_cordis_executor` | `EXECUTE` → `v29_runtime` only | `schema_v11_model_text.sql:343-346` |
| `run_stream_terminal_seal()` | `v29_cordis_executor` | 无 EXECUTE；PUBLIC revoked | `schema_v12_terminal_seal.sql:76-78` |

### 3.2 实测

- `test_cordis_role_audit.py`（g2 profile，4565 cases）exit 0：runtime/loader/operator/readonly 无 G2 表 DML；PUBLIC 无越权。**注意**：该 gate 只应用 1,2,3,4,5,7，不覆盖 17/29/30；它是 G2 ACL 基线，不是 stream ACL 的充分证据。
- `test_stream_registry.py` 197 cases exit 0：step 17 六表 SELECT、runtime/loader 无 DML、PUBLIC 0、五个函数 owner/ACL。
- `test_stream_model_append.py` 318 cases exit 0：`_assert_model_text_contract_loaded` 证明 writer 仅 `v29_runtime`、loader/operator/readonly 不可执行、PUBLIC 0、裸 `run_stream_append` 不可执行、四角色无 events/entries/producers/allocator 写权限（`v29/migrations.py:12421-12552`）。
- `test_stream_terminal.py` 272 cases exit 0：`_assert_terminal_seal_contract_loaded` 证明 trigger 仅 status、函数不可被四角色直接执行、`seal_run_stream` grant 未被放宽（`v29/migrations.py:12554-12660`）。

### 3.3 新函数的最小授权规则

- 任何 G8-S 新函数：owner = `v29_cordis_executor`，固定 `search_path=pg_catalog,v29_cordis,pg_temp`，`REVOKE ALL ... FROM PUBLIC`。
- 业务入口只给 `v29_runtime`；**绝不**给 `PUBLIC`、`v29_loader_admin`、`v29_operator`、`v29_readonly`。
- 不新增表 DML grant；新函数不得成为绕过 `append_model_text`/`project_entry` 的第二写入口。
- 新 step 的 guard/metadata 必须自己断言 owner、ACL、trigger/function 形状；不能依赖 `test_cordis_role_audit.py`（它不覆盖 17/29/30/32/33）。

---

## 4. A4 CAS（F1-4）

### 4.1 方案 A 成立

**R2 root = `ImmutableByteStore` 的文件系统目录，不是 PG 表。**

- 每块一个文件：`<root>/runs/<run_id>/<sha256>.bin`；`O_EXCL` + `0600`；run dir `0700`；先写文件并 `fsync` 文件与目录，再返回引用（`payload_store.py:16-19`、`:184-...`）。
- 同 digest 重放：校验既有字节，返回 `created=False`；异字节拒绝；不覆盖（`payload_store.py:253` `_verify_file`）。
- 单块 ≤16 KiB；单 run ≤256 KiB；按 run 目录实际字节计预算（`payload_store.py` 头部注释；`MAX_CHUNK_BYTES/MAX_RUN_BYTES`）。
- `run_stream_payloads` 是**可选索引**：`PK(payload_ref)`、`cas_digest` 非唯一索引、`visibility` 必须 `run:<uuid>`、`retention_class` 非空（`schema_v3_streams.sql:106-124`）。表注释明写 “this table is an index, not a second CAS root”（`:123`）。
- `append_model_text` 只写 entry 的 `payload_ref='sha256:<digest>'` 与 `payload_digest/byte_length`，**不写 `run_stream_payloads`**；reader 在 index 行缺失时直接用 entry ref + offset 0（`stream_reader.py:668-685`）。
- Reader 在事务外读 bytes，校验长度/digest/严格 UTF-8；失败停在坏条目前（`stream_reader.py:707-730`），`payload_unavailable`/`payload_quarantine` 都是 stop reason（`:168-180`）。
- IO 成功、PG 回滚的孤儿字节：`note_orphan` 追加 `orphans.jsonl`，**只记录不回收**（`payload_store.py:406-435`）。

**裁决**：方案 A 成立。索引 ≠ CAS root；不存在第二 CAS 权威；不触发 `D-G8S-CAS-001`。真实删除/R4 reclamation 仍 `deletion_disabled_by_design`（见 retention addendum）。

---

## 5. A5 wake 裁决（F1-5 / Q1）

### 5.1 裁决

**选 (a) additive `pg_notify` trigger，占 step 32。**

- 形态：一个 `SECURITY DEFINER` trigger function（owner `v29_cordis_executor`，固定 `search_path`，`REVOKE ALL FROM PUBLIC`）+ 一个 `AFTER INSERT ON v29_cordis.run_stream_entries FOR EACH ROW` trigger。
- 行为：只 `PERFORM pg_notify('v29_stream_entry', NEW.run_id::text || ':' || NEW.global_seq::text)`；**不取 advisory、不取行锁、不读写任何表、不新增 grant、不改变 entry**。
- **fail-open 是硬要求**：trigger function 必须捕获 `pg_notify` 的异常并 `NULL`，保证通知失败绝不 abort append；通知只是 hint，read 才是事实（共同合同 §2）。W2a 必须在 guard 中断言异常块存在，并在测试中证明 append 不因 wake 失败而回滚（可用故障注入/函数替换，若不可注入则静态断言 + 事务边界检查）。
- fallback：必须有 poll fallback；丢弃 100% 通知后 ≤1s 追平（计划 §4.2 正例 2）。
- 编号后果：step 32 = wake；W3 的 final-only = step 33；probe 先 33、后 34（见 §7.2）。

### 5.2 Q1 scratch probe（事实确认，不是 gate）

在 disposable `g8s-next` scratch 上执行临时 probe（`/tmp/v29_wake_probe.py`，未入库）：

```text
argv: uv run --frozen python /tmp/v29_wake_probe.py
exit: 0
applied_tail: [24, 25, 29, 30]  count=26
function_shape: (security_definer=True, owner='v29_cordis_executor',
                 runtime_execute=False, loader_execute=False, public_grants=0)
entry_triggers: [('run_stream_entries_wake_probe', 'O',
                  'CREATE TRIGGER ... AFTER INSERT ON v29_cordis.run_stream_entries ...')]
relevant_triggers: runs_graph, runs_immutable, runs_g4_runtime, runs_terminal_stream_seal,
                   events_no_update, events_no_delete, events_no_truncate,
                   effects_immutable, effects_capture_last_claim_owner,
                   run_stream_entries_wake_probe
notifies: [('v29_stream_wake_probe', '{"run_id" : "...", "seq" : 7}')]
```

结论：函数/trigger 形状可附加；owner/ACL 干净；NOTIFY 在提交后可达。**限制**：这是手工 DDL，不经过 migration guard；`test_cordis_role_audit.py`（g2）不覆盖 stream step，4565 cases 只是基线。W2a 必须为新 step 写独立的 pinned guard + metadata/ACL 断言，不能把本 probe 当 gate。

### 5.3 为什么不是进程内 hub

- 计划 W2a 的实现写集是 `v29/streams/subscriptions.py`（唯一实现文件）；hub 需要 writer/commit 后回调，必须改 `stream_writer.py`/调用方，扩大写集。
- SQL trigger 在 DB 提交边界产生 hint，不需要 writer 认识订阅者；跨进程也能工作（虽然 S4 声明单进程）。
- 风险由 fail-open + fallback 兜住；通知永远不是正确性前提。

### 5.4 若 W2a 出现硬阻断

若 pinned guard 无法精确收口、或实测 trigger 不能 fail-open、或 append 因通知失败回滚：**停止 W2a 并报告**，不得静默改用 hub 或放宽 guard。按计划 §4.2 的 not_run/回退需要重新裁决并留 `D-G8S-WAKE-*` 条目。

---

## 6. A6 final-only 裁决（W3）

### 6.1 权威载体

降级事实是 **R1 不可变事实**，只存：

```text
message_id            = 既有 model effect/message id
settled_model_effect  = 已结算的 model effect id
replaces_through_seq  = 被替换的已提交前缀高水位（producer seq / entry seq）
outcome_digest        = 既有最终 outcome digest
```

不存全文、不存第二份文本、不新增 entry、不消耗 producer seq、不新分配 `global_seq`。事实必须与 terminal/seal **同一事务**提交；terminal 提交后另开事务补写即 STOP（`schema_v12_terminal_seal.sql:29-33` 已写死同事务约束）。

### 6.2 reader 语义

- 投影 `model_text_final/v1`，`render=replace`；只读已提交 outcome 的文本。
- 读者消耗完 marker 前的 prefix entries 后，以同 `message_id` 替换到 `replaces_through_seq`；与 terminal 组成**同一个逻辑确认批**，两者都已应用才确认 marker cursor。
- 重读按 `(run_id, message_id, terminal_global_seq)` 去重；零重复前缀。
- 已提交引用坏字节仍是 `payload_quarantine`/`payload_unavailable`，**不能借 replace 跳过坏条目**或伪造已丢 chunk。
- sink 失败冻结该 producer 新 chunk 资格；provider 不因 sink 失败重发。

### 6.3 编号

final-only 占 **step 33**（wake 占 32 之后）；不得改 29/30 的字节，不得把降级事实塞进 `run_stream_state` 的既有列或 17/29/30 的函数。

---

## 7. 编号与 probe 真值（F1-6）

### 7.1 当前真值（实测）

```text
max(MIGRATION_CATALOG) = 31
probe = max+1 = 32 (not registered)
catalog entries = 31 (1..5,7..31; hole 6 stays deferred)
g8s-next = g5h ∪ {29,30};        len=26, tail=(...,29,30)
g8-local-agent = g8s-next ∪ {31}; len=27, tail=(...,29,30,31)
g8s-next − g5h = {29,30}; g8-local-agent − g8s-next = {31}
```

### 7.2 未来编号（本裁决）

| 波次 | 新 step | max | probe | 说明 |
|---|---|---|---|---|
| W1 | 无 | 31 | 32 | 本文书 |
| W2a | 32 = wake | 32 | 33 | 注册后**完整翻一次**全部 probe/mirror |
| W3 | 33 = final-only | 33 | 34 | 再完整翻一次；或按计划 §5.1 先登记两个再翻 34（本轮采用逐波翻） |

**禁止** `sed -i 's/32/33/g'`。每个站点必须逐条判定“真 probe / 无关”，清单见计划 §5.2/§5.3，并在每次提交说明中列出。**不要动**的同值命中（部分）：`test_cordis_inverse.py:585,952`、`test_harness_protocol.py:1694`（`MAX_DEPTH==32`）、`test_m2_port_boundary.py:321`、`test_stream_cursor.py:1227`（分页 limit）、`test_g2_successor_binding.py:259,284`、`a2_m8c_successor_matrix.py:237`、`v29/migrations.py:1514`、`v29/runtime/harness_protocol.py`、`v29/migrations.py:2233/2439/2474`、`test_native_service_registry.py:450`。r4 指出的 `test_cordis_inverse.py:576`、`test_g2_successor_binding.py:436` 不出现于该 grep，已从“不要动”清单移除。

### 7.3 站点归属

- **migration 单写人**：`v29/migrations.py`（catalog、profile、accept 分派、`VALUES (32/33,'00xx_unknown')`、`probe=32/33/34` 文案）、`v29/cordis/migrations.py`、新 SQL、guard。
- **集成单写人**：`test_contracts.py`、`test_stream_registry.py`、`test_stream_model_append.py`、`test_stream_terminal.py`、`test_stream_payload.py`、`test_stream_provider.py`、`test_g8_joint.py`、`g8_joint_fixture.py` 及 §5.2 其余 registry 镜像。
- **禁止**把同一文件分给两个 worker；禁止只改等式不改消息串/相邻 DELETE。

---

### 7.4 文档漂移清单（F1-7）

| 位置 | 修订前（漂移） | 修订后（真值） | 状态 |
|---|---|---|---|
| 路线图 §3 `:54` | “两个 profile 及对应 accept 目前待建” | `g8s-next = g5h ∪ {29,30}`、`g8-local-agent = g8s-next ∪ {31}` 均已存在，accept 可用 | 已改 |
| 路线图 §3 `:56` | “`28` 最大，`29` 是 probe 不是预留 migration” | catalog max=31（29/30/31 已登记），probe=32；G8-S 剩余新 step 从 32 起 | 已改 |
| 路线图 §3 `:58` | “主设计 §13.4 现有写边界只覆盖原 G8” | G8-S 写边界已冻结；原 G8 行仍只覆盖 G8-F 原始范围 | 已改 |
| 交付计划 D.5 `:212` | “catalog max=28、probe=29，故从 29 起” | 29/30/31 已登记；max=31、probe=32；剩余新 step 从 32 起 | 已改 |
| 交付计划 D.5 `:218` | “两者目前都不存在，不能写成已具备” | 两个 profile 均已存在；A3 绑定 `g8-local-agent` | 已改 |
| 主设计 §13.4 | 无 G8-S 行；§13.4.1 只写“后继按路线图登记” | 新增 G8-S Create/Modify 行 + Forbidden 段；§13.4.1 指向该冻结 | 已改 |
| 计划 §1.5 `:102` | `run_stream_project_entry` 的 `GRANT` 标 `:434-644`（r4 误作 `:645`） | 函数 `:434-644`，`GRANT` 实在 `:644` | 已改 |
| 计划 §5.2 `:569` | “不要动”含不命中的 `:576`、`:436`；缺 `terminal:201` 归类 | 移除两个不命中；`terminal:201` 归为 guard 负例、不改 | 已改 |
| 计划 §5.3 | `applied[-1]` 的四处消息串未列；两个新 step 的翻法不够明确 | 新增消息串行（W2a→32、W3→33）；写明逐波翻 33/34 | 已改 |
| 计划 §4.4.1 `:450` | fixture 自检 argv 未要求 `__main__` | 明确要求 `if __name__ == "__main__": raise SystemExit(main())` | 已改 |
| 计划 §3 图 `:195-199` | W3/W2b 拐角与竖线错列 | 统一在 col 77 合流 | 已改 |

### 7.5 G8-S → G8-F 交接状态（只读，F 本轮不执行）

| F0 硬输入 | 当前状态 | 说明 |
|---|---|---|
| S-1 stream 向量矩阵 | 未交付 | W4/W5；`v29-g8s-conformance-matrix.md` 尚不存在 |
| S-2 restore drill 收据 + RR 映射 | 未交付 | W2b fixture + W4 `test_stream_restore.py` |
| S-3 故障注入 hook（默认关闭） | 未交付 | W2a/W4；`ChunkLatch` 已有，S7b 钩子未建 |
| S-4 证据字段与脱敏格式 | 可用 | G8-S 计划 §6 未改；W5 matrix/ledger 按此填 |
| S-5 声明范围文书 | 部分 | 本文书已交付；`v29-g8s-deviation-ledger.md` 在 W5 |
| S-6 四条最小故障判据锚点 | 未交付 | W4 向量 |
| S-7 两轮 clean 复现 | 未交付 | W5 |

**G8-F F0 不得沿用**：G8-F 计划基线的 `HEAD=9aaa0acb`、`max=31/probe=32`、Q1“未裁决”均会随 G8-S 波次变化；F0 必须重读实际 `max+1` 与 profile 集合（G8-F 计划 §1.1 已写此义务）。G8-F 本轮不执行，也不因本文书提前开始 F0/F1/F2。

### 7.6 W1 退出条件核对

| 条件 | 结论 | 证据 |
|---|---|---|
| F1-1 锁图无环 | 通过 | §2；无“持 run 锁再取 advisory”路径 |
| F1-2 ACL 无越权 | 通过 | §3；role audit 4565 + registry 197 + model_append 318 + terminal 272 |
| F1-3 R1/R2 映射 | 通过 | retention addendum §1；DB 只强制非空，分类在 `retention.py` |
| F1-4 CAS 方案 A | 通过 | §4；store 是 CAS root，index 不是 |
| F1-5 wake 二选一 | 通过 | §5；选 (a) SQL trigger，step 32；fail-open + fallback |
| F1-6 编号/probe 真值 | 通过 | §7；max=31/probe=32；新 step 32/33 |
| F1-7 文档漂移 | 通过 | §7.4；三处文档 + 计划 minor 已改 |

---

## 8. 停止条件与偏差登记

| 条件 | 处置 |
|---|---|
| 锁图出现环，或新路径“持 run 锁再取 advisory” | 停该切片，记 `D-G8S-LOCK-001` |
| ACL 已存在越权，或新函数无法只给 `v29_runtime` | 停，记 `D-G8S-ACL-001` |
| CAS 不闭合 / 需要第二 CAS root | 停，记 `D-G8S-CAS-001`；只声明 control stream |
| wake trigger 无法 fail-open，或通知成为 append 前置 | 停 W2a，记 `D-G8S-WAKE-001`；不得静默改 hub |
| final-only 需要 terminal 后补写、第二全文、新 entry/seq | 停 W3，记 `D-G8S-FINAL-001` |
| 需要改冻结 step 字节 | 停，记 `D-G8S-FREEZE-001` |

**当前均未触发。** 唯一需要 W2a 实证的是 wake trigger 的 fail-open 与 guard 收口；本 probe 只证明形状可附加，不证明 gate。

---

## 9. 证据附录

### 9.1 实跑 gate（本轮 W1，离线/scratch）

| argv（`uv run --frozen python`） | exit | cases | 备注 |
|---|---|---|---|
| `v29/tests/test_cordis_role_audit.py` | 0 | 4565 | g2 ACL 基线；不覆盖 stream step |
| `v29/tests/test_contracts.py` | 0 | 400 | `static_preflight=pass`、`migration_accept=pass_green` |
| `python -m v29.migrations accept --profile g8s-next` | 0 | 2 轮 | applied `1..25,29,30`，probe 32，cleanup pass |
| `v29/tests/test_stream_registry.py` | 0 | 197 | step 17 六表/五函数 ACL |
| `v29/tests/test_stream_model_append.py` | 0 | 318 | step 29 writer ACL/contract |
| `v29/tests/test_stream_terminal.py` | 0 | 272 | step 30 trigger/ACL |
| `/tmp/v29_wake_probe.py`（临时） | 0 | 1 probe | trigger 形状/NOTIFY；非 gate |

`accept` stdout 摘要：`g8s_next_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,29,30 probe=32 cleanup=pass`。

### 9.2 文档/代码 pin

- 计划：W1 前 `d6979e4c…`（699 行）→ W1 后 `348ee9fb…`（713 行，含 W5 收口记录；W1 minor/图/行号/文案修正）；r4 `1246f96c…`；G8-F 计划 `c0a69acf…`。
- 冻结 step 17 pin：`e33d4136…` / 32832 bytes（`v29/cordis/stream_ddl_manifest.json`；`v29/migrations.py:6543-6548`）。
- 冻结 step 29：`4df7fa8a…` / 17742；step 30：`53f7adc0…` / 5308；step 31：`505ec736…` / 79536（见计划 §1.4）。

### 9.3 本轮未跑 / not_run

- 真实 provider / 网络：`not_run`（W1 不需要）。
- Q4 cold-copy restore：`not_run`，W2b 事实确认（见 retention addendum §4）。
- Q2/Q3 的完整 terminal 路径枚举：W3 F3-1 的正式交付；本文只给锁图所需的路径分类（§2.2），不声称“全部 terminal 路径已证明”。

*(本文只读代码/SQL/测试；未改产品代码、SQL、测试或冻结工件；未 commit/push。)*
