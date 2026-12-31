# V29 G8-S Durable Run Streams Deep Plan

- 日期：2026-12-26
- 状态：历史 Deep Plan；实施派工先读[基线重审与 WP0–WP7 更新](#16-f73faab2-重审首版与完整矩阵)，其对账覆盖下文过期的坐标、写集和依赖。不表示整轨已验收。
- 仓库基线：`main` / `2e1b2da1`（G5 association read grant 已合入）
- 上游权威：
  - `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`
  - `docs/designs/v29-authority-matrix.md`
  - `docs/designs/v29-threat-model.md`
  - `docs/designs/v29-retention-restore.md`
- 直接研究输入：
  - `docs/plans/v29-hatchet-streaming-research-2026-12-26.md`
  - `docs/plans/v29-g8-copilotkit-frontend-research-2026-12-26.md`（只取控制面/流式约束，不含前端）
- 范围：独立、无前端的 Durable Run Streams 里程碑

---

## 0. 开头结论

### 0.1 现在是否应该写计划

**应该，而且现在就是合适时间。**

原因：

1. G2/G3/G4/G5 已提供 stream 所需的 PG 单写口、`global_seq`、session cursor、terminal barrier、V25 evidence 和 WASM executor。
2. G7 尚未完成，但 G8-S 的核心控制流不依赖 host import/capability/reentry。
3. 越晚冻结 stream contract，G7 越可能各自发明事件形状，最后被迫在 G8 做语义适配。
4. 先写计划可以提前暴露三个真实缺口：通用 CAS API、冻结事件 kind 闭集、G8 写边界未包含 stream 路径。

### 0.2 哪些可以先做，哪些等 G7

| 工作 | 是否需要等 G7 |
|---|---|
| WP0 contract/write-boundary freeze | 否 |
| WP1 migration/profile/schema/ACL | 否 |
| WP2 producer seq + global_seq append | 否 |
| WP3 cursor/read projection/replay/gap | 否 |
| WP4 wake/fallback/backpressure/shutdown | 否 |
| WP5 terminal high-watermark 集成 | 否 |
| WP6 durable text payload + provider/tool stream sink | 否；使用 fake/controlled provider 与现有 effect receipt |
| WP7 故障/并发/恢复/性能 closeout | 否 |
| host-import/query/reentry 事件适配 | **是**，作为 G7→G8-S integration addendum |
| 最终 V29 全系统验收 | **是**，随原 G8-F |

**Migration 编号约定**：本计划让 G8-S 使用 version 17，G7 使用后续可用版本（≥18）。WP0 必须检查 G7 是否已有冲突编号；若 G7 已先占用 17，则在 WP0 内重排 G8-S 版本，不得在实现中争抢。G8-S 的 stream event kind 必须采用可扩展 registry，不能把 G7 未来 kind 提前封死。

### 0.3 Gate 命名

**不要把新里程碑直接命名为原 G8 并覆盖旧定义。**

推荐：

```text
G8-S = Durable Run Streams（本计划）
G8-F = 原 G8 Fault/Restore/Security/Freeze（保持不变）
```

关系：

- G8-S 完成 ≠ G8 完成；
- G8-F 仍必须执行 crash/concurrency/observer/resource/security/restore drill；
- G8-F 仍必须交付教程、runbook、conformance matrix、deviation ledger、独立 final review 和 reference freeze；
- 如果未来必须重排 gate 编号，应另开架构变更，不在本计划静默改号。

---

## 1. 现状基线

### 1.1 已具备

- G5 executor 已 closeout；`g5` profile 应用版本 `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16`。
- migration catalog 当前最大版本为 16；unknown probe 当前为 17。
- `v29_cordis.event_allocator` 是单行权威，写事务持锁到 commit；`events.global_seq` 唯一。
- G4 `poll/wait` 已使用 `after_event_seq`，同快照返回 binding/run/event page/watermark。
- G4 terminal barrier 已有六阶段 durable witness。
- V25 已有 claim→boundary→execute→evidence→settle 纪律和 `send_uncertain` 零自动重试。
- V29 已有 append-only observation evidence、CAS index 字段和 digest-addressed artifact 读取模式。

### 1.2 尚未具备

- 没有 run stream entry 表；
- 没有 `producer_id/producer_seq` 去重与排序合同；
- 没有 stream read projection；
- 没有 wake/fallback/backpressure/shutdown 管理器；
- 没有 stream retention/gap/expired 语义；
- 没有通用 V29 CAS 读写 API；
- 冻结的 G2 `event_payload_valid` 当前没有 `run_stream_chunk` kind；
- 当前 §13.4 G8 写边界不包含 stream 路径。

### 1.3 关键兼容事实

- `g4_session_read` 返回事件只有 `global_seq/entity_type/entity_id/seq/kind/payload_digest`，不返回 payload。
- Python `Cursor` 支持 `window_start/cursor_expired`，但 SQL `g4_session_read` 当前没有完整 `window_start` 分支。
- 冻结 step 7/9/13/14/15/16 不得修改；新行为必须 additive。
- G1–G5 profile 的版本集合和既有字节不得因 G8-S 改变。

---

## 2. 目标、非目标、完成定义

### 2.1 目标

1. 为 V29 run 增加 transport-neutral 的 durable stream read model。
2. 控制事件持久化、可回放、可按 cursor 恢复。
3. 支持单 producer 的 chunk 排序、去重和跳序检测。
4. 支持可选持久文本 chunk；默认 provider token delta 仍是尽力展示流。
5. 慢消费者断开重连，不阻塞 agent/runtime。
6. terminal 成为 stream 高水位，消费者追平后才结束。
7. 所有新增事实仍归 PostgreSQL 单一权威。

### 2.2 非目标

- CopilotKit、Next.js、React、浏览器、AG-UI 实现；
- 第二套 event/offset/cursor/receipt/session/ledger/approval authority；
- 跨 producer 的全局文本因果序；
- 任意 guest SQL；
- provider exactly-once；
- 自动重发 `send_uncertain`；
- 把 token delta 当 V25 receipt 或 tool result；
- 修改 G0 freeze、G1–G5 冻结 SQL/manifest、v26、Hatchet；
- 用 G8-S 替代原 G8-F。

### 2.3 G8-S 完成定义

同时满足才算 G8-S 完成：

1. 新 additive migration/profile 两轮 clean scratch accept 通过；
2. 控制事件在订阅前提交也可回放；
3. 同一 producer 重发不重复、乱序按 seq 拼接、跳序明确失败；
4. cursor 不越过未提交事件；过期/retention gap 明确返回；
5. 慢 listener 被断开后可从最后确认 cursor 追平；
6. wake 丢失由 fallback poll 兜底；
7. terminal 后不允许新 stream entry；terminal seq 即高水位；
8. provider stream sink 失败降级 final-only，不触发 provider 重发；
9. durable text payload 有明确存储、digest、权限、retention 和 reader；
10. G2/G3/G4/G5 回归全绿；
11. conformance matrix、deviation ledger、README 更新；
12. 未解决 blocker/major 为零。

### 2.4 非承诺

- 不承诺 token 级 exactly-once；
- 不承诺跨 producer 全局顺序；
- 不承诺持久文本流永久保留；
- 不承诺 G7 host-import 事件已接入；
- 不承诺生产启用；
- 不承诺 G8-F 已完成。

---

## 3. 依赖 DAG

```text
G2 Cordis kernel ───────────────┐
G3 V25 backend ─────────────────┤
G4 Agent Run/session/barrier ────┤
G5 WASM executor ───────────────┼──→ G8-S WP1..WP5 ──→ G8-S WP7 closeout
                                │
V25 EvidenceStore/CAS contract ──┘──→ G8-S WP6 durable text

G7 Host Import ─────────────────────→ G7→G8-S integration addendum
G8-S + G7 ───────────────────────────→ G8-F final fault/restore/security/freeze
```

关键解释：

- WP1–WP5 不依赖 G7；
- WP6 的 provider/tool 路径可用 fake provider 和现有 effect receipt 验证；
- G7 只影响 host-import/query/reentry 事件的 producer adapter；G7 自己的 migration/kind 必须通过 `run_stream_event_kinds` 扩展，不能改写 G8-S 闭集；
- stream schema/read contract 必须先冻结，避免 G7 自行创造事件形状。

G4 open deviation 约束：

- `D-G4-07`（wait 无 LISTEN/NOTIFY）不是 WP4 的前置；WP4 的 wake 来自新 stream writer 的 PG commit notify，并有 fallback poll；
- `D-G4-03`（interaction/active-steer/cancel-aware seal）和 `D-G4-08`（model-originated waiting interaction）未关闭前，WP5 只覆盖现有 G4 已实现状态；
- 未实现的 interaction/cancel 映射列为明确 non-goal，不得以“G4 已提供”作为完成依据。

---

## 4. 合同设计

### 4.1 三类流

| 类型 | 内容 | 持久化 | 回放 | 失败策略 |
|---|---|---|---|---|
| Control stream | run/step/effect/tool/interaction/debt/terminal | 是 | 是 | 必须可靠 |
| Text delta stream | provider token、临时进度 | 默认否 | 默认否 | 可丢/可合并，最终文本补发 |
| Durable text stream | 半截回答 chunk | 显式开启 | 是 | retention/gap 明示 |

### 4.2 Stream entry 语义

建议逻辑结构：

```text
run_stream_entries(
  global_seq bigint PK REFERENCES v29_cordis.events(global_seq),
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  producer_id text NOT NULL,
  producer_seq bigint NOT NULL,
  kind text NOT NULL,
  payload_ref text,
  payload_digest text NOT NULL,
  byte_length integer NOT NULL,
  retention_class text NOT NULL,
  created_at timestamptz NOT NULL,
  UNIQUE(run_id, stream_id, producer_id, producer_seq)
)

run_stream_producers(
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  producer_id text NOT NULL,
  identity_kind text NOT NULL,
  identity_id text NOT NULL,
  next_seq bigint NOT NULL,
  last_payload_digest text,
  created_at timestamptz NOT NULL,
  PRIMARY KEY(run_id, stream_id, producer_id)
)

run_stream_state(
  run_id uuid PRIMARY KEY,
  principal_id text NOT NULL,
  session_id uuid NOT NULL,
  binding_generation bigint NOT NULL,
  closed boolean NOT NULL DEFAULT false,
  terminal_global_seq bigint,
  created_at timestamptz NOT NULL,
  closed_at timestamptz
)

run_stream_retention(
  run_id uuid NOT NULL,
  stream_id text NOT NULL,
  retention_class text NOT NULL,
  earliest_global_seq bigint NOT NULL,
  latest_global_seq bigint NOT NULL,
  updated_at timestamptz NOT NULL,
  PRIMARY KEY(run_id, stream_id, retention_class)
)

run_stream_event_kinds(
  kind text PRIMARY KEY,
  schema_id text NOT NULL,
  validator_version integer NOT NULL,
  enabled boolean NOT NULL
)

run_stream_payloads(
  payload_ref text PRIMARY KEY,
  cas_digest text NOT NULL,
  cas_offset bigint NOT NULL,
  byte_length integer NOT NULL,
  visibility text NOT NULL,
  retention_class text NOT NULL,
  created_at timestamptz NOT NULL
)
```

权威边界：

- `v29_cordis.events` 是唯一事件与排序权威；
- `run_stream_entries` 是派生索引/投影，不拥有独立 payload 内容权威；
- control payload 的内容权威是 event payload；entry 只保存 digest/ref；
- durable text 的内容权威是 immutable bytes，`run_stream_payloads` 只是 PG 索引，event/entry 只保存 ref/digest；
- `run_stream_producers` 是去重状态，不是第二事件日志；
- `run_stream_state` 是 terminal fence 与 principal 授权投影；
- `run_stream_retention` 持久保存最早可读水位，区分“从未有数据”和“已过期”。

约束：

- `global_seq` 来自现有 `event_allocator`，不新建 stream allocator；
- producer CAS 成功后才分配 `global_seq`；
- 重复 seq 必须校验 payload digest 一致，否则 `producer_payload_conflict`；
- 跳 seq 拒绝，零 offset 消耗；
- `producer_id` 由服务端从 run/effect/incarnation 派生并鉴权，不接受调用方自报；
- control entry 默认引用 event inline payload；
- durable text 默认 payload ref；
- retention class 只使用 R1–R5 中明确允许的子集，WP0 列出逐类映射。

### 4.3 Event kind 与冻结闭集

不得修改冻结 step 7 的 `event_payload_valid`，也不能假装新 kind 已进入它的闭集。

WP0 必须硬裁决并审计：

- 新 stream writer 作为 additive Cordis executor 窄写口，使用新 step 的 `stream_event_payload_valid` 校验 event payload；
- `run_stream_event_kinds` 注册 `run_stream_chunk` 及未来 G7 kind，validator 按 `schema_id/version` 分派；
- 现有 `advance` 仍只接受冻结 G2 kind，不接受 stream kind；
- 审计是否存在全局 trigger/validator 会拒绝未知 kind；若存在且无法 additive 兼容，则 STOP 并提交 G0 合同变更。

明确边界：

- `events` 仍是唯一事件权威；
- stream kind 是 additive event contract extension，不是第二事件模型；
- `run_stream_entries` 必须 FK 到 `events(global_seq)`，是可重建投影；
- 不得复用 `receipt`/`run_progress` 伪装 stream kind；
- 不得通过绕过所有校验的直接 INSERT 冒充“已注册 kind”。

### 4.4 Producer 模型

```text
producer_id = provider_executor_incarnation | tool_effect_id | runtime_incarnation
stream_id   = model:<run_id>:<step> | tool:<effect_id> | control:<run_id>
producer_seq = 该 producer 内单调递增序号
```

规则：

- 单 producer 严格连续；
- 重发使用同 seq；
- 多 producer 不承诺互相全局有序；
- 控制事件按 `global_seq`；
- 文本按 `(stream_id, producer_seq)` 拼接；
- retry/新 attempt 使用新 `producer_id`，不复用旧 seq 空间。

### 4.5 Cursor

定义独立的 `v29-stream-cursor/v1`，复用 V29 cursor 的编码/校验原则，但不直接复用 session `Cursor` 对象：

```text
v, principal_id, session_id, run_id, binding_generation,
stream_id, incarnation_id, after_global_seq
```

stream read 返回：

```text
next_global_seq
terminal_global_seq?
earliest_retained_global_seq?
gap?
entries[]
```

规则：

- principal 从认证解析，不能由 cursor 自报；
- 历史 run 通过 `run_stream_state.principal_id/session_id/binding_generation` 授权，不依赖 `session_bindings.current_run_id`；
- successor 后旧 run cursor 仍可读其自己的 stream，但不能读到 successor；
- cursor 身份不匹配返回 `redirected/cursor_stale`；
- 请求早于 `run_stream_retention.earliest_global_seq` 返回 `cursor_expired + window_start`；
- durable text 过期但 control 仍可读时返回显式 `gap`，不静默跳过；
- 空页只能推进到同快照 watermark；
- 不使用时间戳作为 cursor；
- 若 v1 只支持 current run，必须在 WP0 明确缩窄，不能默认为历史 run 已支持。

### 4.6 Terminal 高水位

**不新增 barrier stage，不修改冻结六阶段，但必须增加显式 terminal stream fence。**

现状不能直接假设“已有 terminal event”：`session_refresh_run` 更新 `runs.status/ended_at` 不写事件；barrier `publish` 才写 receipt，且不是每次终止都经过 barrier。

推荐 additive 实现：

1. `run_stream_state` 在 run 首次产生 stream 时创建，记录 principal/session/binding；
2. append 事务先 `SELECT ... FOR UPDATE` 锁定对应 `runs` 行；
3. 锁内检查 `run_stream_state.closed=false`；
4. 锁内完成 producer CAS、allocator 更新、event/entry 写入；
5. migration 17 增加 terminal trigger：当 `runs.status` 首次进入 terminal 集合时，在同一事务调用 `seal_run_stream`；
6. `seal_run_stream` 分配一个 `run_stream_closed` marker 的 `global_seq`，写入 `run_stream_state.terminal_global_seq` 和 `closed=true`；
7. terminal 事务与 append 通过同一 run 行锁串行化：
   - append 先拿锁：entry 先提交，marker 后提交，marker 成为高水位；
   - terminal 先拿锁：marker 先提交，append 后看到 closed 并拒绝；
8. barrier publish 等后续事件可以拥有更大 `global_seq`，但不属于 stream；reader 只追到 `terminal_global_seq`。

WP0 必须确认 trigger 不会破坏冻结 terminal 的原子性、错误分类或 barrier witness。若不能安全增加 trigger，则 STOP，不得用“检查后写入”的 READ COMMITTED 竞态冒充高水位。

### 4.7 Read API

新增 transport-neutral Python 合同：

```text
RunStreamReader.read(canonical_request) -> canonical_response
RunStreamReader.subscribe(canonical_request) -> AsyncIterator[StreamEntry]
```

可选 CLI：

```bash
uv run --frozen python -m v29.streams read --request <file>
uv run --frozen python -m v29.streams tail --request <file>
```

不新增 HTTP/WebSocket/SSE 实现；未来 CopilotKit BFF 只消费该合同。

### 4.8 Session v1 兼容

- 不修改 `poll/wait` 信封；
- 不把 payload 塞进现有事件 descriptor；
- 新 reader 返回 entry payload/ref；
- 现有 `SessionAPI` 保持不变；
- 新 stream cursor 逻辑复用 `Cursor`/`CursorEvidence`，不复制公式。

---

## 5. Payload 存储与 CAS 边界

### 5.1 Control entry

- 小 JSON payload 直接放 `events.payload` / `run_stream_entries.payload`；
- 受 bytes cap 限制；
- 不引入 CAS。

### 5.2 Durable text entry

`v29_exec.evidence_index` 绑定 `(execution_id, attempt)`，不是通用 CAS index；不能把任意 stream chunk 塞进去冒充 execution evidence。

WP0 必须二选一：

**方案 A（推荐）：additive immutable byte payload index**

```text
StreamSink
  → ImmutableByteStore.append exact bytes
  → run_stream_payloads(cas_digest, offset, length, visibility, retention_class)
  → event/entry.payload_ref
```

- `run_stream_payloads` 是 PG 索引，不是第二 CAS root；
- bytes 必须落现有或明确新增的 immutable byte store；
- 不与 `v29_exec.evidence_index` 混用；
- 不改变 V25 execution evidence 语义。

**方案 B：绑定真实 V25 execution/attempt**

只适用于确实属于某次 provider/tool execution 的 chunk；必须明确 execution/attempt、writer、visibility 和 retention。普通 control chunk 不得使用此方案。

要求：

- payload ref 绑定 digest、length、visibility、retention class；
- reader 校验 exact bytes/digest；
- 缺字节返回 debt/quarantine 语义，不合成内容；
- 不直接借用 G5 wasm artifact CAS root；
- retention 只使用该方案明确支持的 class 子集。

### 5.3 STOP 条件

若 WP0 无法证明方案 A 或 B 的完整映射：

- 停止 WP6；
- 记录 `D-G8S-CAS-001`；
- G8-S 只能声明 control stream 完成，不能声明 durable text 完成；
- 不得临时改用 PG 大 bytea、G5 CAS 或自建文件存储冒充完成。

---

## 6. 文件边界与写边界扩展

### 6.1 建议新增路径

```text
v29/cordis/schema_v3_streams.sql
v29/cordis/stream_writer.py
v29/cordis/stream_reader.py
v29/streams/__init__.py
v29/streams/contracts.py
v29/streams/producer.py
v29/streams/sink.py
v29/streams/subscriptions.py
v29/streams/retention.py
v29/runtime/provider_stream.py
v29/tests/test_stream_contract.py
v29/tests/test_stream_append.py
v29/tests/test_stream_cursor.py
v29/tests/test_stream_backpressure.py
v29/tests/test_stream_terminal.py
v29/tests/test_stream_restore.py
v29/tests/test_stream_performance.py
v29/tests/test_stream_faults.py
v29/tests/test_stream_payload.py
v29/tests/test_stream_provider.py
docs/reviews/v29-g8s-conformance-matrix.md
docs/reviews/v29-g8s-deviation-ledger.md
docs/reviews/v29-g8s-authority-addendum.md
docs/reviews/v29-g8s-retention-addendum.md
```

### 6.2 建议修改路径

```text
v29/migrations.py
v29/cordis/migrations.py
v29/tests/test_contracts.py
v29/tests/test_g3_registry_catalog.py
v29/tests/test_g5_registry.py
v29/tests/test_g5_executor_registry.py
v29/README.md
docs/designs/v29-multilang-cordis-agent-2026-12-09.md（仅 §13.4 G8-S 行与阶段说明）
```

### 6.3 写边界规则

- 当前 §13.4 没有 G8-S；WP0 必须先新增显式 G8-S Create/Modify 行；
- 不修改 G0 freeze 文档；
- 不修改 step 7/9/13/14/15/16；
- 每个 WP 只改自己的独占文件；
- `v29/migrations.py`、`test_contracts.py`、G3/G5 registry 测试、README 按 WP 串行修改。

---

## 7. Migration 策略

### 7.1 版本

建议：

```text
version 17 = 0017_cordis_durable_run_streams
domain = cordis
depends_on = (7, 9, 13)
profile = g8s
unknown probe 移到 18
```

依赖说明：

- 7：Cordis event allocator/kernel；
- 9：session/run/barrier；
- 13：successor readiness/debt serialization。

### 7.2 Profile

```text
g8s = g5 required versions ∪ {17}
```

- `g1..g5` 版本集合不变；
- version 6 继续 deferred；
- 新 profile 不接受未知更高版本；
- unknown probe 的 catalog 期望同步改为 18。

### 7.3 Guard 与 manifest

- 新 step 使用 guarded manifest；
- manifest 绑定 exact SQL digest、函数 inventory、表、ACL；
- 不放宽 `_validate_g2_guarded_step`；
- migration 17 在 WP1 一次交付全部 stream SQL 合同：表、validator registry、append/read/seal 函数、terminal trigger、ACL；
- WP2–WP6 只实现 Python adapters/tests，不得修改已公布的 migration 17；发现 SQL 缺陷必须新增后续 additive version；
- 两轮 clean scratch accept；
- 旧 profile 回归字节/计数不变。

### 7.4 回滚

- 不做 destructive down migration；
- feature flag `runtime.streams.enabled=false` 时零 stream 写入；
- 关闭后已有 stream 表只读保留；
- 重新开启必须重新验证 cursor/retention/terminal 状态；
- 不删除历史 stream evidence。

### 7.5 拟定 gate 命令

以下命令是**实施时的目标入口**，当前尚未全部存在，不得表述为已通过：

```bash
# WP1 / WP7：两轮 clean scratch acceptance
uv run --frozen python -m v29.migrations accept --profile g8s

# WP1
uv run --frozen python v29/tests/test_stream_contract.py
uv run --frozen python v29/tests/test_contracts.py

# WP2
uv run --frozen python v29/tests/test_stream_append.py

# WP3
uv run --frozen python v29/tests/test_stream_cursor.py

# WP4
uv run --frozen python v29/tests/test_stream_backpressure.py

# WP5
uv run --frozen python v29/tests/test_stream_terminal.py

# WP6
uv run --frozen python v29/tests/test_stream_payload.py
uv run --frozen python v29/tests/test_stream_provider.py

# WP7
uv run --frozen python v29/tests/test_stream_restore.py
uv run --frozen python v29/tests/test_stream_faults.py
uv run --frozen python v29/tests/test_stream_performance.py
```

每个 live gate 必须使用 disposable PostgreSQL 18.4、scrubbed child environment、有限 timeout、无真实 provider，并在结束时证明 cleanup。WP7 还必须运行现有 G2/G3/G4/G5 回归命令，具体清单在 WP7 实施时从各 gate 入口固定，不得临时挑选。

---

## 8. WP 拆分

### WP0 — Contract 与写边界冻结

**目标**：关闭 CAS、event kind、gate 命名、migration 17、API 形状。

**依赖**：无。

**产出**：

- 本计划评审版；
- §13.4 G8-S 写边界；
- authority/retention addendum；
- `v29-stream-api/v1` contract note；
- event kind additive validator/registry 结论；
- terminal trigger/fence 与锁顺序结论；
- 全局锁顺序审计（run row、producer row、event_allocator、barrier/effect）无死锁环；
- producer 持久状态/identity/retention 结论；
- stream cursor/history run 结论；
- CAS 可行性结论；
- migration 17 与 G7 编号约定。

**Gate**：

- event kind、terminal fence、producer state 三项 blocker 全部关闭；
- 所有歧义有明确裁决；
- 不修改冻结工件；
- G8-S/G8-F 关系明确；
- 无前端路径；
- 无第二权威；
- migration/profile/unknown probe 兼容清单完整。

**完成定义**：可交给 WP1，且无需在实现中重新设计合同。

---

### WP1 — Migration 17、Schema、SQL 合同、Profile、ACL

**目标**：一次建立 stream 表、SQL validator/append/read/seal 函数、terminal trigger、角色、profile、guard manifest；后续 WP 不再修改 migration 17。

**依赖**：WP0。

**独占文件**：

```text
v29/cordis/schema_v3_streams.sql
v29/cordis/migrations.py
v29/migrations.py
v29/tests/test_contracts.py
v29/tests/test_g3_registry_catalog.py
v29/tests/test_g5_registry.py
v29/tests/test_g5_executor_registry.py
v29/tests/test_stream_contract.py
docs/reviews/v29-g8s-conformance-matrix.md
docs/reviews/v29-g8s-deviation-ledger.md
```

**实现顺序**：

1. 表/约束/索引；
2. stream event validator registry 与 SQL 校验函数；
3. append/read/seal SQL 函数；
4. terminal trigger；
5. ACL；
6. registrar/catalog/profile；
7. guard manifest；
8. 新增 `_accept_g8s_registry` 与 CLI `--profile g8s`，复用 G5 extension staging；
9. 将所有 unknown probe 全面改为 18，包括 `migrations.py` 硬编码、G3/G5 registry 测试和 live `0018_unknown`；
10. 两轮 accept。

**Gate**：

- `g8s` 两轮 clean apply/replay/cleanup；
- `g1..g5` 回归；
- version 6 不加载；
- unknown 18 拒绝；
- 冻结 SQL diff 为空；
- guard manifest 绑定全部 stream SQL 对象；
- terminal trigger 只注册一次且函数 inventory 精确；
- role audit 证明 runtime/loader/PUBLIC 无 stream DML。

**完成定义**：schema/SQL 合同可安装，Python writer/reader 尚未接入。

---

### WP2 — Producer CAS 与 Append Writer

**目标**：实现单 writer、producer seq 去重、global_seq 分配、event+entry 同事务。

**依赖**：WP1。

**独占文件**：

```text
v29/cordis/stream_writer.py
v29/streams/contracts.py
v29/streams/producer.py
v29/streams/sink.py
v29/tests/test_stream_append.py
```

**实现顺序**：

1. 服务端派生并鉴权 producer identity；
2. 锁 run 行，检查 terminal fence；
3. `run_stream_producers` CAS；
4. 接受新 entry 后分配 global_seq；
5. event 与 entry 同事务；
6. wake；
7. 负例/并发 gate。

注意：G1 的 `v29_cordis.allocate_event_global_seq(bytea)` 仍是 reference stub，不得假设可直接调用。必须像 G2 `advance` 一样，在写事务内 `UPDATE event_allocator ... FOR UPDATE` 并持锁到 commit，或新增同等语义的 additive 窄函数。

**Gate**：

- 正常 append；
- 同 seq 同 digest 重放零写；
- 同 seq 异 digest 冲突拒绝；
- 跳 seq 零 offset；
- 并发同 producer 串行；
- 多 producer 独立 seq；
- global_seq 连续；
- event/entry 同事务回滚；
- run terminal 后拒绝；
- append 与 terminal 两种锁顺序均正确；
- 与 G2 advance/G4 barrier 的锁顺序无死锁环；
- 无第二写者。

**完成定义**：control entry 可权威写入。

---

### WP3 — Cursor、Read Projection、Replay、Gap

**目标**：实现 transport-neutral read/tail API。

**依赖**：WP2。

**独占文件**：

```text
v29/cordis/stream_reader.py
v29/streams/contracts.py
v29/streams/retention.py
v29/tests/test_stream_cursor.py
```

**Gate**：

- 订阅前事件可回放；
- cursor 身份错拒绝；
- 空页同快照推进；
- cursor expired/window_start；
- retention gap 明示；
- payload ref digest 校验；
- principal 隔离；
- successor 后历史 run cursor 仍只读旧 run；
- 64 entry 分页；
- 不修改 session v1。

**完成定义**：可靠控制流可读。

---

### WP4 — Wake、Fallback、Backpressure、Shutdown

**目标**：实现长连接订阅管理器，但不实现 HTTP/SSE。

**依赖**：WP3。

**独占文件**：

```text
v29/streams/subscriptions.py
v29/tests/test_stream_backpressure.py
```

**Gate**：

- wake 丢失 1 秒内 fallback 恢复；
- 每 listener 64 帧队列；
- 慢 listener 断开不阻塞 producer；
- 重连从最后 cursor；
- 无重复/跳过；
- shutdown 主动关闭且不卡死；
- 无 listener 时 poller 退出；
- 控制事件不合并。

**完成定义**：transport-neutral tail 可用。

---

### WP5 — Terminal 高水位与生命周期集成

**目标**：terminal seq 成为高水位，reader 追平后结束。

**依赖**：WP4。

**独占文件**：

```text
v29/streams/subscriptions.py
v29/cordis/stream_writer.py
v29/tests/test_stream_terminal.py
```

**Gate**：

- terminal trigger 首次迁移只 seal 一次；
- 最终文本先于 terminal；
- terminal 后 append 拒绝；
- append/terminal 两种锁顺序均无 post-terminal entry；
- reader 不越过 terminal；
- terminal 前已提交 entry 全部可读；
- cancel/blocked_unknown/compensating 仅映射现有 G4 已实现状态；
- model-originated waiting interaction 未 claim 的部分明确标 non-goal；
- successor run 不串 stream；
- barrier 六阶段字节不变。

**完成定义**：控制流生命周期闭合。

---

### WP6 — Durable Text Payload 与 Provider/Tool Sink

**目标**：可选持久文本 chunk，默认 token delta 仍不强制持久化。

**依赖**：WP2、WP5、WP0 CAS 裁决。

**独占文件**：

```text
v29/streams/sink.py
v29/exec/evidence.py（仅新增窄 port，不改冻结 SQL）
v29/runtime/provider_stream.py（新增独立 optional port，不修改 ProviderGateway v1）
v29/tests/test_stream_payload.py
v29/tests/test_stream_provider.py
```

**Gate**：

- exact bytes/digest；
- payload ref reader；
- retention；
- sink 失败 final-only；
- provider unknown 不重发；
- token delta 不充当 receipt；
- 工具子进程不继承 secret；
- fake provider 流式与最终 outcome 一致；
- 无打开 DB 事务时进行外部 IO。

**STOP**：CAS 不可闭合时停止 WP6，见 §5.3。

---

### WP7 — 故障、恢复、性能与 Closeout

**目标**：证明 G8-S 全量正确性。

**依赖**：WP1–WP6。

**独占文件**：

```text
v29/tests/test_stream_restore.py
v29/tests/test_stream_performance.py
v29/tests/test_stream_faults.py
docs/reviews/v29-g8s-conformance-matrix.md
docs/reviews/v29-g8s-deviation-ledger.md
v29/README.md
```

**Gate**：

- 两轮完整 clean reproduction；
- crash/concurrency/backpressure/cursor/terminal/shutdown 向量；
- PG restore 后 dispatch/stream 行为符合 retention/restore 合同；
- 性能达到预算；
- G2/G3/G4/G5 回归；
- 零 blocker/major。

---

## 9. 向量清单

### 9.1 Append/Producer

- `G8S-APP-001` 正常 control entry；
- `G8S-APP-002` 同 seq replay 零写；
- `G8S-APP-003` 跳 seq 拒绝且不消耗 global_seq；
- `G8S-APP-004` 并发同 producer；
- `G8S-APP-005` 多 producer 独立顺序；
- `G8S-APP-006` event/entry 同事务 rollback；
- `G8S-APP-007` terminal 后 append 拒绝。

### 9.2 Cursor/Replay

- `G8S-CUR-001` 订阅前回放；
- `G8S-CUR-002` cursor 身份不匹配；
- `G8S-CUR-003` 空页同快照 watermark；
- `G8S-CUR-004` cursor expired/window_start；
- `G8S-CUR-005` retention gap；
- `G8S-CUR-006` principal 隔离；
- `G8S-CUR-007` payload digest mismatch。

### 9.3 Backpressure/Transport

- `G8S-BP-001` 慢 listener 断开；
- `G8S-BP-002` 重连追平；
- `G8S-BP-003` wake 丢失 fallback；
- `G8S-BP-004` 无 listener poller 退出；
- `G8S-BP-005` shutdown 不阻塞；
- `G8S-BP-006` 控制事件不合并；
- `G8S-BP-007` text delta 可合并但不改权威 entry。

### 9.4 Terminal/Run

- `G8S-TERM-001` terminal 高水位；
- `G8S-TERM-002` terminal 前 chunk 不丢；
- `G8S-TERM-003` terminal 后零 append；
- `G8S-TERM-004` cancel/blocked/compensating；
- `G8S-TERM-005` successor 不串 stream；
- `G8S-TERM-006` barrier 冻结字节不变。

### 9.5 Restore/Security

- `G8S-RR-001` 同世代 crash 重读；
- `G8S-RR-002` PG 旧恢复点；
- `G8S-RR-003` evidence/CAS 缺字节；
- `G8S-SEC-001` 伪造 principal/run；
- `G8S-SEC-002` payload secret/redaction；
- `G8S-SEC-003` role/ACL 越权；
- `G8S-SEC-004` retry 不重发 provider。

---

## 10. 性能预算

初始目标，WP0 可收紧但不得放松正确性：

- control append p95 < 20ms（本地 scratch PG）；
- read page 64 entries p95 < 30ms；
- wake→delivery p95 < 100ms；
- fallback 检测 < 1s；
- 单 listener 队列 64 帧；
- 单 entry inline cap 64KiB；
- durable text chunk 建议 1–16KiB；
- 单 run 默认 stream retention 7 天；
- producer dedupe watermark 覆盖最长 retry 窗口；
- 性能测试必须报告 p50/p95/p99、bytes、listener 数、PG 版本。

---

## 11. 安全与隐私

- stream reader 必须认证授权；
- payload 按 event policy 脱敏；
- 不记录 provider key、Authorization、raw prompt、raw reasoning；
- durable text 默认不包含 reasoning；
- payload ref 不可枚举越权；
- 工具子进程不继承 provider/PG secret；
- 所有新增函数固定 `search_path`；
- runtime/loader/PUBLIC 无 stream DML；
- restore 后缺行不得判为 not-sent；
- `send_uncertain` 零自动重发。

---

## 12. Orchestrate 拆解

建议任务顺序：

1. `G8S-WP0-contract-freeze`
2. `G8S-WP1-migration-schema`
3. `G8S-WP2-append-producer`
4. `G8S-WP3-cursor-read`
5. `G8S-WP4-subscription-backpressure`
6. `G8S-WP5-terminal-watermark`
7. `G8S-WP6-durable-text-sink`
8. `G8S-WP7-fault-performance-closeout`

并行规则：

- WP1–WP5 可与 G7 并行；
- WP6 可与 G7 并行，但不得修改 G7 文件；
- `v29/migrations.py`、`test_contracts.py`、README 串行；
- G7→G8-S integration addendum 必须等 G7 合同稳定。

---

## 13. Stop 条件

出现以下情况立即停止，不降低门槛：

- 必须修改冻结 step 7/9/13/14/15/16 才能注册 event kind；
- 新 kind 无法通过 additive validator/registry 进入单一事件合同；
- 需要第二套 stream offset authority；
- `run_stream_entries` 与 `events` 无法证明投影/权威关系；
- producer 去重状态无法覆盖 retry/retention 窗口；
- terminal fence 无法与 append 在 run 锁上串行化；
- 需要把 Pub/Sub 当交付路径；
- 需要修改 session v1 信封；
- CAS payload 无法闭合；
- cursor 会越过未提交事件；
- provider sink 失败导致自动重发；
- G8-S 被要求替代 G8-F；
- 性能测试靠丢控制事件通过。

---

## 14. 收尾工件

每个 WP 完成后：

- 更新 `docs/reviews/v29-g8s-conformance-matrix.md`；
- 更新 `docs/reviews/v29-g8s-deviation-ledger.md`；
- 按里程碑提交并推送；
- 不把多个 WP 积压成一次提交。

G8-S closeout 额外要求：

- `v29/README.md` 增加 stream API/非目标/命令；
- 发布 stream contract note；
- 记录 migration 17 digest；
- 记录两轮 clean reproduction；
- 明确 G7 integration addendum 尚未完成；
- 明确 G8-F 尚未开始。

---

## 15. 最终建议

**合理，而且建议现在写计划、现在启动 WP0。**

但应把“Durable Run Streams”定位为 **G8-S**，而不是覆盖原 G8。核心实现可在 G7 前完成；G7 只影响后续 host-import/query 事件适配。这样既能尽快获得可恢复、可背压、可追平的流式基础设施，又不会破坏 V29 原有的最终故障/恢复/安全/冻结门槛。

## 16. f73faab2 重审：首版与完整矩阵

本节是当前实施差量，不重写上文历史研究。权威见[共同合同](../designs/v29-g8-g10-common-contract.md)，排期见[路线图](v29-g8-g10-roadmap.md)。联验只拿 **S0/S2/S3/S4-min/S5/S6**（含 S1 增量与旧 profile 回归），完整 G8-S 仍须结清剩余 WP4/WP6/WP7。WP5 不再等完整订阅管理器；S3/S5/S6 在接口冻结后可并行构建，新 SQL 由单写人串接。CopilotKit 消费读面但不进本轨写集。

**基线修正。** Step 17 已注册并拥有 6 种 Harness registry、event/entry/CAS、seal helper；step 18 已消费内部 seam、19 已是 episode snapshot，**非 probe**；step 22 已有 `run_stream_ensure`（带业务身份前提），当前 catalog max=28、probe=29；`g8s` 包含 25、不含 18，历史 profiles 保持精确。源码 [migration 17](../../v29/cordis/schema_v3_streams.sql)、[初始化 22](../../v29/cordis/schema_v8_r2.sql)、[profiles](../../v29/migrations.py) 是实现事实。17 曾在首次注册 `27c93c5f` 后，由 `7e902d2e` 和 `b7b138b6` 加入 append/project；这是旧计划说「注册后不改 17」的历史偏差。以本基线的 17 字节为后继输入；若实际库登记的是早期 digest，fail-closed 并记录版本差异，不能重签 marker/assertion、覆盖历史或拿 clean scratch 通过冒充原地升级。本地新 run 联验只承诺 clean qualification profile。既有 [WP1 registry](../../v29/tests/test_stream_registry.py) 与 [WP2 append](../../v29/tests/test_stream_append.py) 只能证明已覆盖的 schema/ACL、内部 append/project、手动 seal/dedupe/并发；不是客户端 read、自动 terminal 接线、文本 bytes 或生产服务。联合使用 step 22 的已有初始化入口及其 migration closure，不复制第二个 state writer；必须用真实 SessionAPI 创建 UUID 身份绑定后通过该入口，不能模仿 privileged fixture 改绑定。独立 17 profile 仍可验证旧合同；如果以后要让无 22 的新 profile 启动文本流，另做仍由原 stream 权威承载的 additive 合同，不修改 17 或 22。

### 16.1 首版写读合同与停点

- **沿用 §5 方案 A。** 首版沿用现行 17 的 R1 entry 保留分类：event、entry/index、producer、state/watermark 与引用不随 R4 投影清理（entry 仍不是第二事件权威），R2 为专用受控 immutable bytes。HA 旧提案的 R4 entries/state 不应用到本候选；真实删除之前须用后继规范对账保留 marker/window、引用闭包与重建测试。客户端只读展示不构成 C1 的 delivery declaration/completion。现有 `run_stream_payloads` 是索引骨架，不是通用存储。[EvidenceStore](../../v29/exec/evidence.py) 的 append/fsync 不等于通用 stream reader/CAS，以专用 `ImmutableByteStore` 窄口对接：每块 canonical UTF-8 字节、digest+长度、visibility=授权该 run、不可覆盖、0700/0600、持久成功才允许索引。文件 IO 全在事务外；引用按 run 授权，不能把 URL/路径或可跨 run 读取的 CAS 地址交给客户端。单块初始上限 16 KiB、每个 run 256 KiB 文本总预算、页 ≤64 条且限制总字节；从该资格 scope 再调参。首版不自动删，禁止把 7 天当保留承诺；restore 有缺字节明示 quarantine，不合成正文。未完成完整映射则停止 S6/联合，不用大 bytea、V25 evidence index 或 G5 artifact root 顶替。IO 成功/PG 回滚的孤儿字节只记录，等有 marker 和独立清理策略再回收。
- **producer 和提交。** 新 `model_text_chunk/v1` 只由可信 wrapper 注册/写入，为 model effect+已提交 attempt/fence 派生 `model:<effect_id>` stream 及 incarnation producer；首块 1。字段覆盖 message ID/chunk seq/确定性 ref/digest/length；同 key 要重验整个不可变 descriptor（包括 kind/ref/length/identity），不沿用裸 append 只比 payload digest 的重放作上层授权保证。允许同序同事实零写重读，跳号/陈旧 fence/其他身份/异元数据拒绝，零 offset。使用 additive Cordis `append_model_text` 窄写口：同一短事务锁 run/producer/state，校验 claim 和 exact descriptor、先处理 CAS/dedupe，再用同一 allocator 写带 effect 关联的唯一 `model_text_chunk/v1` event 与 entry/ref。17 裸 append 会写 descriptor event、`effect_id=NULL`，不调用业务 validator，**不开放 grant、不作为模型业务写入口**；如复用 `project_entry` 的内部逻辑，必须按 model event 自身的 digest 与 R2 payload digest 两者分别校验，并禁止现有通用授权入口为 model kind 另写/伪造投影；保留 Harness 行为与现有角色范围。只在 COMMIT 后可见。Harness 七→六与 late audit 维持 [HA](../designs/v29-g5h-g8s-interface-addendum-2026-12-27.md)，不让普通 producer 伪造 Harness fact。
- **读与确认。** reader 取授权绑定、分页/高水位/terminal marker 同一快照，投影只含当前 run，保留 G4 `after_event_seq` v1。客户端 `v29-stream-cursor/v1` 绑定 principal/session/binding generation/run/过滤范围与 `after_global_seq`；首版为整个 run 自身的文本/批准控制投影，不允许用其他 run 或过滤范围的 cursor。验证边界、越界、过期；空页只推进已证明安全的快照水位，不越过 marker。读取/校验 bytes 在事务之后且确认权限，缺失或 digest 错停在坏条目前；只对已应用页面恢复 cursor，发了未应用可重投，UI 按稳定 message/chunk ID 去重。`after_global_seq` 允许非本 run 引起的自然稀疏，不把 offset 差当丢数据。
- **终态与降级。** 单有上游终态不够：最后 chunk 决议（flush 成功，或冻结 producer 且显式 final-only）在最终 settle 前，经选定的真实 terminal 写入口，同一短事务接 `seal_run_stream`；完整矩阵仍须覆盖所有被声明的 terminal 路径。统一依当前 append 锁顺序：固定 advisory → run → producer → state → allocator；和 G4 barrier/effect 同时审计，禁在已有反向行锁的 trigger 内再拿 advisory。验证 append-first/terminal-first；禁止 terminal commit 后另开事务补 seal。`blocked_unknown` 不 seal；marker 后新写拒绝，受控 late audit 仅 events。对纳入 profile 的所有 terminal 转换使用同一窄收口，涵盖 `terminal_cancelled`（即使首版 UI/CLI 不暴露 cancel）、`terminal_failure`、`terminal_blocked` 与正常 success；任何不能接住的声明路径都是 STOP。
- **final-only / 非终态 wire。** sink 失败后冻结该 producer 的新 chunk 写资格；不能可靠拿到最终结局时只保留已提交前缀。最终 settle 若能提交真实成功文本，在 terminal/seal 事务中同时持久标记 R1 降级事实（`message_id, settled_model_effect, replaces_through_seq`，绑定既有最终 outcome digest，不另存全文）。读面从这个权威快照投影 `model_text_final/v1`（`render=replace`；不是新 entry、没有 producer seq），只读已提交 outcome 的文本；读者在消耗完 marker 前的条目后，以同 message ID 替换至指定前缀，**与 terminal 组成同一个逻辑确认批**，两者均已应用才确认 marker cursor。重读按 `run_id/message_id/terminal_global_seq` 去重；CLI 与 AG-UI 共用语义，不追加重复前缀。已提交引用坏字节仍是 quarantine，不能借降级跳过坏条目或伪造已丢 chunk。reader 同快照返回 `{run_status, tail_state, cleanup_status, debt_summary}`（授权可见的 code/计数）；排空已提交 entry 后遇 `blocked_unknown`/非终态 debt 则报告 `paused` 并结束该订阅，不发 terminal、保留 cursor 可稍后只读重连。run 已 terminal 后新增 cleanup pending/debt 单独从 snapshot 读取，不改原 terminal marker/outcome。

### 16.2 WP0–WP7 派工表

下表 `test_...` 均位于 `v29/tests/`，未标现有的为待建；共享路径交路线图单写人。证据保留脱敏数值/摘要、候选、profile、退出码；不运行在生产。

| 切片 / 当前状态 | 目标 / 非目标；依赖及写集 | 验收入口、真实正负例、退出/停止 |
|---|---|---|
| S0 / WP0 部分合同 | 上面条款 + ACL、锁图、R1/R2 和版本 proof；不重开 HA；先开始。只改本 Deep Plan 和 G8-S authority/retention review 附录。 | 取现有 17/18/22/25–28 inventory 与 reader/writer/terminal call graph；允许窄 wrapper 复用、拒绝第二写者/跨事务反锁和伪造 producer；无可审计存储或锁序则只推进独立读面设计，不放行文本。 |
| S1 / WP1 既有注册与部分能力 | 复用 17，补 additive successor 新 kind/reader/收口 ACL；不重跑 17 实施。S0 后；SQL successor 和 registrar/profile 集成单写。 | 现有 `test_stream_registry.py` 和 `python -m v29.migrations accept --profile g8s` 只做旧范围回归；待建 `python -m v29.migrations accept --profile g8s-next` 使用 step 22 + 下一个空闲号（18 已被 `0018_cordis_harness_attempts` 占用；当前 max=28/probe=29，由单写人从 29 起登记并同步 probe），两轮 clean accept/apply/replay，拒绝错 digest、未知版本、PUBLIC/loader 直写、保留 6/probe；坏 profile 或旧 hash drift 停。 |
| S2 / WP2 内部实现，外部 wrapper 缺失 | S0/S1 接口后；只做 model producer wrapper，不包通用 Harness writer。`v29/cordis/stream_writer.py`、`v29/streams/{contracts,producer}.py` 和 `test_stream_model_append.py`，SQL 交单写。 | 现有 `test_stream_append.py`；新 gate 验真实模型 claim 的 event/index/entry 同 commit；同键重读、异 ref/size、fake fence、跳 seq、A 事务回滚后 B 不越位；出现零事实消耗 offset 或裸 append 公共可执行即停。 |
| S3 / WP3 客户端读面缺失 | S0 接口后，可先用合成已提交索引开发；接真实 S2/S6。`v29/cordis/stream_reader.py`、`v29/streams/retention.py`、`test_stream_cursor.py`；不改 G4 cursor。 | 新 gate：实时和重新读同一组 bytes，旧 run 在 successor 后只读自身，空页重开正常；错 principal/generation、越界、已过期 marker、缺字节、慢 IO 都不跳 cursor、不持 DB 事务；实际删除不在首版。 |
| S4-min / WP4；完整未做 | S3；最小有界轮询/分页、断开释放 reader，不设唤醒; 完整版补 commit wake + fallback/shared poller/backpressure/shutdown。`v29/streams/subscriptions.py`、`test_stream_backpressure.py`；只交 subscriptions，HTTP 由 G8-A1-read 单写，A2 只做 AG-UI 映射。 | 待建 gate：慢 listener 被断开能补读、生产继续；丢 wake、阻塞/积压、shutdown 资源计数与上限只在完整版逐项结算；如果 writer 等 listener 或断一下就 cancel，首版即停。 |
| S5 / WP5 helper 存在、接线缺失 | S0 锁合同 + S2；完整 WP4 非前置。SQL successor 与 driver/settle 接线由单写人；`test_stream_terminal.py`；worker 只在 settle 之前提供事务外 flush hook，不做 after-commit seal。默认在新 step 建 `AFTER UPDATE OF status ON v29_cordis.runs` 触发器（仅四个 terminal、仅首次转换），落地前静态枚举全部 terminal 写入路径并证明 status 更新后同事务无合法 chunk 写入；若 G2 guard/role audit 拒绝新增 trigger，改用 `advance_v3`（调 `advance` 后同事务 seal）+ 显式 cancel wrapper，不得回退为无 seal。不在 17 加 trigger 或新裸 grant。 | 实际 terminal 转换与 seal 同提交；成功/失败/blocked/cancelled 各跑受管真实入口，cancel intent 不抢先 seal；A/B 两序、重复 terminal、barrier 回归、`blocked_unknown` 暂停不 seal、events-only audit、旧/新 run、未受管路径不能伪发布；如需另开补 seal 事务或无法同提交，停联合。 |
| S6 / WP6 payload/sink 缺失 | S0 CAS 决议、S2/S3/S5 接口；`v29/streams/{sink,payload_store}.py`、`v29/runtime/provider_stream.py`、`test_stream_payload.py`、`test_stream_provider.py`。用 fake 验收源无关的 sink；A4 经 V25 将真实 DeepSeek `content` delta 接入同一接口，A3 必须查到真实正文至少两次独立提交；latch 接口（`ChunkLatch.after_commit/before_append`）与 A3 编排见 [G8-A §D.4](v29-g8-agent-delivery.md#d4-a3-真模型判定与夹具)，默认关闭；通用 provider/tool stream 仍另算。 | 离线 fake 至少两块（包括多字节边界），在模型完成前独立提交；真模型证据只出自 A3 的受控联验，每个非空上游 delta 一次独立 append 提交，不合并/切分；至少两个不同 delta，否则 `not_qualified`；故障注入 fsync 后 PG 回滚、同 digest 重读、坏 bytes/IO fail、超限 final-only；已显示前缀后降级、在 replace 后 terminal 前断开并补读，最终全文恰好一次展示，确认后再重读零重复；证明无重发；store 发布窗口/可读主体验证未闭合则不交联合。 |
| S7 / WP7 完整矩阵未做 | WP1–WP6 完整项；`test_stream_{restore,performance,faults}.py`、既有 matrix/ledger 计划路径及 README 回写；不包含原 G8-F 所有威胁。 | 两轮完整 clean scratch，测 §9 全向量、§10 性能预算、慢客户端/恢复/性能及 G2/G3/G4/G5/HA 回归；restore 保留已结局，缺字节不准重发。任何当轮 required 向量未跑、cleanup 失败、超预算或 major 留存即不报 G8-S PASS。 |
