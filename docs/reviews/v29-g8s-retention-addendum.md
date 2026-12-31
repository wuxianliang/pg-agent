# V29 G8-S S0 Retention Addendum：R1/R2、缺字节 quarantine 与 restore 口径

- 日期：2026-12-31
- 基线：本地 `main` = `9212a40e`（产品代码 `9aaa0acb`）
- 输入：`docs/designs/v29-retention-restore.md`（R1/R2 `:55-56`、RR-003/004 `:69-70`、restore 检查单 `:77`）、G8-S 计划 §4.1/§4.3/§4.4.1、Deep Plan §16.1、共同合同 §2
- 状态：**S0 文书裁决**。不是实现、不是 Gate PASS、不是生产恢复承诺。本文只把 G8-S 的 R1/R2 映射、缺字节判据、restore drill 合同写成可审计事实；锁图/ACL/CAS/wake/final-only 见 [`v29-g8s-authority-addendum.md`](v29-g8s-authority-addendum.md)。
- 证据口径：`file:line` + 实跑 gate；未跑项标 `not_run`。

---

## 0. 一页裁决

| 编号 | 裁决 | 结论 |
|---|---|---|
| R-1 | R1 authority | event、entry/index、producer、state/watermark、payload index/retention 引用属 R1；不随 R4 投影清理 |
| R-2 | R2 immutable bytes | 精确 UTF-8 chunk 字节只在 `ImmutableByteStore`；digest 可验；删除前必须有 PG retention marker；首版不删 |
| R-3 | retention 分类 | DB 只强制 `retention_class` 非空，**没有** “只允许 R1/R2/R4” 的 CHECK；分类契约在 `v29/streams/retention.py`（fail-closed） |
| R-4 | 删除/7 天 | `DELETION_ENABLED=False`；`reclaimable_entries()` 恒空；7 天不是保留承诺；entry/state 不随 R4 清理 |
| R-5 | RR-003 stream 侧 | 高水位/entry 链不可证明 → fail-closed，停在坏条目前，`paused`/quarantine/debt；**不把 `global_seq` 自然稀疏当丢数据**；不合成正文 |
| R-6 | RR-004 stream 侧 | CAS 缺字节/坏字节 → `payload_unavailable`/`payload_quarantine`；已发布 outcome 保留；追加 debt/quarantine；不重发、不合成 |
| R-7 | restore drill | W2b 先做 cold-copy 事实确认（Q4）；`stop → copy datadir → start` 后 marker/entry/outcome 不变；不可得则 `not_run: pitr_unavailable`，只做 prefix replay，不宣称 PG 恢复点 |

**未触发**：`D-G8S-RET-001`（R1/R2 分类不闭合）未触发；`D-G8S-RESTORE-001`（cold-copy 不可得且未标 not_run）未触发。Q4 尚未实跑，见 §4。

---

## 1. R1/R2 逐类映射

### 1.1 R1 authority（不随投影清理）

| 数据 | 载体 | 证据 | 恢复/保留 |
|---|---|---|---|
| 事件顺序与 event payload | `v29_cordis.events(global_seq)` + 单行 `event_allocator` | `schema_v2.sql`（step 7）＋ `schema_v3_streams.sql:415` | PG 备份/恢复；事件 append-only（`events_no_update/delete/truncate`，`schema_v2.sql:6478-6480`） |
| stream entry/index | `v29_cordis.run_stream_entries` | `schema_v3_streams.sql:32-64` | R1；`PK(global_seq)`、FK→events、`UNIQUE(run_id,stream_id,producer_id,producer_seq)`；不随 R4 清理 |
| producer CAS 水位 | `v29_cordis.run_stream_producers` | `schema_v3_streams.sql:66-83` | R1；`next_seq` 是 producer 水位；退休 producer 不删除 |
| stream incarnation / seal | `v29_cordis.run_stream_state` | `schema_v3_streams.sql:86-102` | R1；`closed=false ⟺ terminal_global_seq IS NULL`；marker 唯一 |
| payload 引用/index | `v29_cordis.run_stream_payloads` | `schema_v3_streams.sql:106-124` | R1 索引；**不是 CAS root**；可选行，reader 缺失时回退 entry ref |
| retention 窗口 | `v29_cordis.run_stream_retention` | `schema_v3_streams.sql:126-139` | R1；`earliest<=latest`；首版不删 |

`run_stream_entries` 的写入方在三个入口硬编码 `'R1 authority'`：`schema_v3_streams.sql:425`、`:636`、`schema_v11_model_text.sql:338`。`retention.py:27-28` 的 `R1_AUTHORITY` 与之一致。

### 1.2 R2 immutable bytes（精确正文）

| 项 | 契约 | 证据 |
|---|---|---|
| 路径 | `<root>/runs/<run_id>/<sha256>.bin` | `payload_store.py:16-19`、`:184-...` |
| 写入 | `O_EXCL` + `0600`；run dir `0700`；文件与目录 `fsync` 后才返回引用 | `payload_store.py` 头部注释、`put` |
| 重放 | 同 digest 校验既有字节；异字节拒绝；不覆盖 | `_verify_file`（`:253`） |
| 上限 | 单块 ≤16 KiB；单 run ≤256 KiB | `MAX_CHUNK_BYTES/MAX_RUN_BYTES` |
| 授权 | 引用只在 `run:<uuid>` 可见 | `retention.py:94-118`；`stream_reader.py` 的 `payload_not_visible` |
| 读取 | 事务外读；长度/digest/严格 UTF-8 全验 | `stream_reader.py:707-730` |
| 孤儿 | IO 成功/PG 回滚 → `orphans.jsonl`，只记录不回收 | `payload_store.py:406-435` |

**R2 不是 entry class**：`retention.classify_entry(R2_TEXT_BYTES)` 返回 `readable=False, reason="bytes_are_not_entries"`（`retention.py:72-74`）。R2 只作为 payload index 的 `retention_class` 被 `classify_payload` 接受（`:78-87`）。

### 1.3 R4 / R3 / R5

- R4 projection：`classify_entry(R4)` → `readable=False`，`reason="projection_not_read_authority"`（`retention.py:70-71`）。stream entry/state **不**使用 R4；不随 R4 清理（Deep Plan §16.1）。
- R3 observation JSONL：G8-S 不消费；restore epoch 的 JSONL 高水位属于 V25 观察证据（`v29-retention-restore.md:55-56`），不是 stream entry。
- R5 secrets：不进 artifact/evidence/log/receipt；G8-S 证据只留状态/计数/digest。

### 1.4 DB 分类事实（纠正计划的措辞）

计划 §4.1 F1-3 写“与 17 的 `retention_class` CHECK 对齐”。实测 17 **没有** 枚举 CHECK：`run_stream_entries_retention_class_nonempty` 只要求非空白（`schema_v3_streams.sql:57`）；`run_stream_payloads_retention_class_nonempty` 同样只要求非空（`:120`）；`run_stream_retention_class_nonempty` 同理（`:135`）。因此：

- **DB 层**：分类是自由文本，非空即可；不可把 DB CHECK 当分类权威。
- **代码层**：`retention.py` 的 `KNOWN_RETENTION_CLASSES={R1,R2,R4}`、`READABLE_ENTRY_CLASSES={R1}` 是读面 fail-closed 契约；未知 class → `unknown_retention_class`，不可读。
- 这是 S0 的事实裁决，不新增 SQL；若未来要把分类收紧为 DB CHECK，必须新 step，不得改 17。

---

## 2. 删除、7 天与 reclamation

- `DELETION_ENABLED = False`（`retention.py:40`）；`deletion_enabled()` 恒 False（`:121-124`）。
- `reclaimable_entries(...)` 签名接受上下文但**恒返回 `()`**，不触存储（`:127-136`）。
- `v29-retention-restore.md` 的 R1 规则：“不得随 projection 清理；保留至 owner 批准生命周期结束”（`:55`）；R2：“digest 可验证；删除前必须有 PG retention marker”（`:56`）。
- **7 天不是保留承诺**：G8-S 不实现按时间删除；不把任何 TTL 写进契约；不把 R4 清理应用到 entry/state。
- 真实删除/R4 reclamation 的合法 `not_run` 是 `deletion_disabled_by_design`（计划 §9）；不是“已完成”。

**裁决**：首版不自动删、不手工删、不回收孤儿字节；只记录 debt/quarantine/orphan。删除需要后继 retention 合同（marker/window、引用闭包、restore 对账）另开 step。

---

## 3. RR-003 / RR-004 的 stream 侧判据

### 3.1 RR-003（高水位/链断档）

`v29-retention-restore.md:69` 的原始判据是“JSONL 高水位断档 → fail-closed；相关 dispatch unknown/quarantine”。映射到 stream：

- **判据**：reader 不能证明“已提交 entry 链 + 已发布 outcome + 高水位”连续时，停在坏条目前，返回 `paused`/stop reason，保留 cursor，不发 terminal，不合成正文。
- **不等价于 `global_seq` 数字连续**：`global_seq` 由全库 allocator 分配，跨 run/其他事件自然稀疏；计划 §16.1 明写“`after_global_seq` 允许非本 run 引起的自然稀疏，不把 offset 差当丢数据”。因此 RR-003 的 stream 侧是“引用/水位不可证明”，不是“数字不连续”。
- **可观测**：`stream_reader.py` 的 `STOP_REASONS`（`:168-180`）包含 `invalid_entry`、`retention_blocked`、`payload_index_missing`、`payload_not_visible`、`payload_index_mismatch`、`payload_quarantine`、`payload_unavailable`、`blocked_unknown`、`debt_pending`；`tail_state=paused` 时不发 terminal（`:629-636`）。
- **处置**：fail-closed；不越过坏条目；不重新派发；已发布 outcome 保留；追加 debt/quarantine（若实现侧有 debt 写入；本切片只读，不新增 debt 权威）。

### 3.2 RR-004（CAS 缺字节）

`v29-retention-restore.md:70` 的原始判据是“CAS 缺外部响应字节 → 已发布 outcome 保留；追加 debt/quarantine，不重发”。映射到 stream：

- **缺文件/不可读** → `payload_unavailable`（`stream_reader.py:711-712` 捕获 `payloads.read` 异常）。
- **短字节/坏 digest/坏 UTF-8** → `payload_quarantine`（`:714-726`）。
- **坏条目之前**：page 正常返回已提交的 prefix；坏条目处停止；cursor 停在最后已应用 entry（`:604-615`）。
- **不合成正文、不重发**：reader 只读已提交引用；provider/sink 不因读失败重发；sink 失败冻结 producer（`sink.py:183` `freeze`），不触发 provider 重发。
- **已发布 outcome**：terminal/seal 与 outcome 的既有事实不回写；缺字节只追加 quarantine/debt，不改写 outcome。
- **重读稳定**：同一坏字节重复读返回同一 stop reason（`test_stream_cursor.py:1014-1023`，既有 382 cases 覆盖）。

### 3.3 边界

- `payload_index_missing` 不是缺字节：entry ref 缺失/为空 → 结构错误，停在坏条目前。
- `payload_not_visible` 不是缺字节：授权/可见性拒绝，不能降级为 quarantine 读取。
- `retention_blocked` 不是缺字节：R4/未知 class 不可读，不能借 replace/final-only 跳过。

---

## 4. Restore drill（S7a / W2b）

### 4.1 现状（Q4 未跑）

`ScratchCluster` 只有 `create/connect/close/destroy`（`v29/migrations.py:2651/:2739/:2768/:2795`），**没有** basebackup/PITR/WAL archive 原语；`close()` 用 `pg_ctl -m immediate`（`:2773-2781`）只适合测试收尾，不是 restore drill 的 stop 语义。

**Q4 状态：`not_run`（W2b 事实确认）**。本文只冻结 drill 合同，不宣称 cold-copy 已可用，也不宣称 PG 恢复点已验。

### 4.2 drill 合同（W2b 必须先实证再写 fixture）

1. **方法**：`pg_ctl -m fast stop` → `cp -a <data_dir> <copy>` → 同端口/socket/database 的 `pg_ctl start`；记录 `restore_elapsed_ms`、磁盘字节、PG 版本。
2. **API**：`stop()/copy_datadir()/start()/reconnect()`；使用 `ScratchCluster.install_dir`、`data_dir`、`socket_dir`、`port`、`database`（`connect` 校验依赖 socket_dir/database）；**不改** `ScratchCluster.create` 语义；`close()` 的 `-m immediate` 只用于测试收尾。
3. **通过判据**：
   - 已提交 entry 全可读；`entries_before == entries_after`（同一 run/stream 口径）。
   - `terminal_global_seq` 与 marker 不变；`run_stream_state.closed` 不变。
   - 已 settled outcome 不回写、不重新结算。
   - 人为截断 R2 字节：自该条起 `payload_quarantine`（短字节）或 `payload_unavailable`（缺文件）；坏条目前正常返回；零重发、零新派发。
   - 旧连接不复活；新 reader 用原 cursor 能重连（cursor 绑定旧 run/generation，不自动跟随 successor）。
   - restore 前无新 dispatch；restore 后 dispatch 仍由既有 restore epoch/absence 规则决定，不能因“能读”就自动 reopen。
4. **cleanup proof**：fixture 用完 `close()`/`destroy()`，断言 `postmaster_pid_absent`、`root_removed`、`socket_removed`、`destroyed`；scratch 不残留。
5. **not_run**：cold-copy 不可得（例如 `pg_ctl fast stop`/copy/start 在本地 scratch 不成立）→ `not_run: pitr_unavailable`；只做“前缀重放 + 缺字节 quarantine”降级口径；不得宣称“PG 恢复点已验”。

### 4.3 与 retention/absence 规则的关系

`v29-retention-restore.md` §2/§3 的 restore epoch 与 absence 规则继续适用：

- 跨 PG restore / JSONL/CAS 与 PG 不一致 / owner generation 不连续 → dispatch 默认关闭；缺行不得作为未发送证据。
- 已有不可变 settled/published outcome → 保留原结局；缺字节只追加 debt/quarantine，不改 unknown、不重发。
- 重新开放 dispatch 前必须完成 restore epoch 对账；W9 committed-branch 仍是证据项，不是定理。

G8-S 的 stream drill 只验证“stream 侧读/水位/字节/终态在 cold-copy 后不变”，不替代 V25/G4 的完整 restore 验收，也不替代 G8-F F2。

---

## 5. W2b / W4 开工前置

### 5.1 W2b（S7a，fixture）

- 先做 Q4 cold-copy 事实确认（§4.2 的 1–4），把结论写进当波证据；确认失败即 `not_run: pitr_unavailable`，不边写边猜。
- 交付 `v29/tests/stream_restore_fixture.py`：fixture + `if __name__ == "__main__"` 自检；只交 fixture/自检，不改 `ScratchCluster.create` 语义。
- 自检 argv：`uv run --frozen python v29/tests/stream_restore_fixture.py`；exit 0；证据含 `restore_method`、`restore_elapsed_ms`、`entries_before/after`、`marker_unchanged`、`quarantine_count`、`resends=0`、`dispatches_after_restore=0`。
- 不联网、不跑真实 provider；scratch 用完 close 并断言 cleanup proof。

### 5.2 W4（S7b/S7c）

- `test_stream_restore.py` 承载 `G8S-RR-003` + `G8S-RESTORE-001`（显式扩展；不复用 retention 的 RR-004 编号）。
- `test_stream_faults.py` 覆盖 §9 向量；`test_stream_performance.py` 的测量协议在 W4 开头写死（warmup/采样/噪声判据）。
- 任一 required 向量未跑 → 不得 PASS；`NOT_RUN` 必须带 reason 与补证任务。
- restore 前新派发 → fail；迟到结果二次结算 → fail；cursor 越未提交 → fail；seal 另开事务 → fail。

---

## 6. 证据附录

### 6.1 本轮实跑（W1，离线/scratch）

| argv（`uv run --frozen python`） | exit | cases | 用途 |
|---|---|---|---|
| `v29/tests/test_stream_payload.py` | 0 | 127 | R2 store O_EXCL/fsync、sink、latch |
| `v29/tests/test_stream_cursor.py` | 0 | 382 | reader 授权/分页/水位/`paused`/quarantine |
| `v29/tests/test_stream_registry.py` | 0 | 197 | 17 六表/五函数 ACL |
| `v29/tests/test_stream_model_append.py` | 0 | 318 | step 29 writer/ACL |
| `v29/tests/test_stream_terminal.py` | 0 | 272 | step 30 seal/ACL |
| `python -m v29.migrations accept --profile g8s-next` | 0 | 2 轮 | applied `…,29,30`，probe 32，cleanup pass |

> 实测输出：payload `[passed] ... cases=127; live=true`；cursor `[passed] ... cases=382; live=false`。与台账 §2 的 127/382 一致。

### 6.2 代码/文档 pin

- `retention.py` 的 `KNOWN_RETENTION_CLASSES`、`READABLE_ENTRY_CLASSES`、`DELETION_ENABLED`、`reclaimable_entries` 见 `:34-40`、`:63-87`、`:121-136`。
- `v29-retention-restore.md`：R1/R2 `:55-56`；RR-003/004 `:69-70`；operator checklist `:77`。
- `payload_store.py`：store 契约头部 `:16-19`；`put`/`_verify_file`；`note_orphan` `:406-435`。
- `stream_reader.py`：`STOP_REASONS` `:168-180`；quarantine/verify `:690-730`；paused/terminal `:629-636`。

### 6.3 未跑 / not_run

- Q4 cold-copy restore：`not_run`（W2b 事实确认）。
- 真实删除/R4 reclamation：`not_run: deletion_disabled_by_design`。
- PITR/生产恢复点：`not_run: pitr_unavailable`（若 Q4 不成立；当前未跑，不得宣称）。
- 真实 provider/网络：`not_run`（本切片不需要）。

*(本文只读代码/SQL/测试；未改产品代码、SQL、测试或冻结工件；未 commit/push。)*
