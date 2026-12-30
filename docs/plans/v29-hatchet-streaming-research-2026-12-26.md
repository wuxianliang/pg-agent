# Hatchet 流式处理研究及 V29 借鉴建议

- 日期：2026-12-26
- 本地仓库：`/Users/wxl/Projects/hatchet`
- 研究基线：`main` / `b97bde3e696ea81a774ee87d7ed3a6731a7dd777`（2026-12-24，已执行 `git pull --ff-only`）
- 状态：research / 设计建议；不修改 Hatchet，不表示 V29 已实现

## 1. 结论

可以借鉴，而且借鉴价值较高。Hatchet 把流式拆成两个不同层级：

1. **legacy run stream**：低延迟、进程内/pub-sub 为主、订阅前事件会丢，适合 provider token delta 和进度提示。
2. **Durable Streams**：PostgreSQL 持久化 topic log、producer 排序、cursor 回放、保留期、payload ref、慢消费者断开，适合权威事件和可恢复订阅。

V29 不应二选一，而应同时采用这两种语义，并明确区分：

- **权威控制流**：run 状态、tool lifecycle、terminal、debt、interaction，必须持久化并可回放。
- **尽力而为的展示流**：provider token delta、临时进度，可丢、可合并、可从最终结果重建。
- **可选的持久化文本流**：若产品要求刷新后恢复半截回答，则显式开启持久化 chunk log，不把它当成默认免费能力。

最值得借鉴的具体机制：

1. PG 持久化 stream entry + 单一递增 offset；
2. `producer_id + producer_seq` 处理并发/重发/乱序；
3. opaque versioned cursor；
4. 每 topic 一个 tail poller，wake + 定时兜底；
5. 每 listener 有界队列，慢消费者断开并从 cursor 恢复；
6. terminal/hangup 等待已提交 chunk 排空；
7. 大 payload 用 immutable ref，不把大字节塞进控制事件；
8. 前端用快照恢复 + 增量追加，不把进程内 stream 当历史权威。

---

## 2. Hatchet 的旧版 run stream

### 2.1 行为

官方文档明确说明：

- worker 通过 `ctx.put_stream` 发送 chunk；
- consumer 通过 workflow run ref 的 stream 方法消费；
- **必须先订阅再 publish，订阅前事件会丢**；
- 推荐应用 backend 做 proxy，再转发到 frontend。

来源：[Hatchet Streaming 文档](https://docs.hatchet.run/v1/streaming)，本地对应 [streaming.mdx](/Users/wxl/Projects/hatchet/frontend/docs/content/docs/v1/streaming.mdx#L13-L88)。

Next.js proxy 示例非常薄：启动 run，然后 `Readable.from(hatchet.runs.subscribeToStream(...))` 直接转成 HTTP response，见 [nextjs-proxy.ts](/Users/wxl/Projects/hatchet/examples/typescript/streaming/nextjs-proxy.ts#L5-L19)。

### 2.2 后端如何排序

Go context 为每个 step run 维护本地递增 `streamEventIndex`，发送时带上 index，见 [context.go](/Users/wxl/Projects/hatchet/pkg/worker/context.go#L665-L677)。

Dispatcher 的 `StreamEventBuffer`：

- 以 `stepRunId` 分别维护 expected index；
- 连续 chunk 立即发送；
- 乱序 chunk 进入 buffer，按 `EventIndex` 排序；
- 等缺口补齐后连续释放；
- 超时后按当前顺序 flush，并重置 expected index；
- step terminal 先记录 completion time，不立即清空 buffer；
- workflow hangup 延迟发布，等待 buffer 排空或达到最大等待；
- completion 后 2 秒 grace，仍未到的 chunk 在 cleanup 中 flush，而不是丢弃。

关键实现：[server.go](/Users/wxl/Projects/hatchet/internal/services/dispatcher/server.go#L752-L1181)。

### 2.3 这套机制的性质

优点是低延迟、实现直接、适合 token 流。

缺点也明确：

- 不是持久 log；
- 新订阅者不能补历史；
- 进程重启后内存 buffer 丢失；
- 乱序恢复依赖 index 和 timeout，不是永久重放；
- terminal 与 chunk 的竞态只能通过 grace/quiet/max-wait 缓解；
- `StreamEventBuffer` 只有 expected index，没有 seen-set，重复旧 index 仍可能被缓存并 flush；
- Python SDK 的 stream index 是 per-attempt 从 0 开始，而 dispatcher buffer 只按 task id 建 key、忽略 retry count，快速重试存在串序风险。

因此它更接近“实时通知通道”，不是 V29 的权威事件源。V29 可以借鉴“终态等待 buffer 排空”的意图，但不应复制这套 index buffer 作为持久正确性机制。

---

## 3. Hatchet Durable Streams

### 3.1 定位与保证

官方文档把 Durable Streams 标为 **Labs feature**，并明确与 legacy run stream 区分。其保证是：

1. 单个 publisher 的消息按 publish 顺序持久化和投递；
2. topic 内消息持久化，consumer 可在保留期内从任意 cursor 恢复；
3. 不承诺跨多个 publisher 的全序。

来源：[Durable Streams 文档](https://docs.hatchet.run/v1/durable-streams)，本地 [durable-streams.mdx](/Users/wxl/Projects/hatchet/frontend/docs/content/docs/v1/durable-streams.mdx#L11-L38)。

### 3.2 数据模型

核心表/操作：

- `v1_stream_topic`：topic 元数据、`last_offset`、`starting_offset`；
- `v1_stream_message`：消息 offset、payload 或 payload ref、producer id/seq；
- `v1_stream_producer_cursor`：每个 producer 的已接收 seq watermark；
- `v1_stream_payload`：大 payload 的独立存储。

关键 SQL：[streams.sql](/Users/wxl/Projects/hatchet/pkg/repository/sqlcv1/streams.sql#L36-L102)。

### 3.3 Offset 与提交顺序

`ReserveStreamTopicOffsets` 在 topic 行上更新 `last_offset`，行锁持有到事务提交。因此 offset 按提交可见顺序分配，不会出现“后提交的小 offset 先被看到”。

消费查询固定：

```text
WHERE id > after_id
ORDER BY id ASC
```

并按 payload 字节预算分页，见 [streams.sql](/Users/wxl/Projects/hatchet/pkg/repository/sqlcv1/streams.sql#L176-L198)。

这一点与 V29 的 `event_allocator` + `events.global_seq` 非常相似。V29 已经拥有“单写口分配全局序号、序号按提交顺序可见”的基础，不需要另造一套 stream offset authority。

但 Hatchet 还有一个重要反例：它先预留 topic offset，再做 producer dedupe/gap 判断；重复或跳号消息不插入，却已经消耗 offset。因此 **offset 连续不等于消息完整**。V29 应先在同一个事务内完成 producer seq 的接受/去重判断，只有真正接受的新 entry 才分配 `global_seq`，避免制造空洞。

### 3.4 Producer 去重与乱序

publish 携带：

```text
producer_id
producer_seq
```

数据库只接受 `producer_seq == last_seq + 1` 的新消息；重复 seq 视为已存储；跳号返回 `FailedPrecondition`。见 [server.go](/Users/wxl/Projects/hatchet/internal/services/streams/server.go#L169-L177) 和 [streams.sql](/Users/wxl/Projects/hatchet/pkg/repository/sqlcv1/streams.sql#L46-L102)。

这解决的是：

- 网络重发不产生重复消息；
- 同一 producer 的并发 publish 不共享同一 seq；
- 消息先到不等于乱序可见；
- 多 publisher 之间不假装全局有序。

注意保留期：Hatchet 的 producer watermark 默认只保留 3 天，而消息默认保留 30 天；producer 长期空闲后恢复会触发 gap，SDK 只能换 producer id。V29 的 dedupe 记录必须覆盖所有可能重试窗口，不能只覆盖消息展示保留期。

### 3.5 Cursor

cursor 是版本化 opaque string，内部包含：

```text
version
namespace
topic
created_at
id
```

比较只按 `id`，不按时间戳，因为 `created_at` 是事务开始时间，不是 offset 顺序。见 [streams_cursor.go](/Users/wxl/Projects/hatchet/pkg/repository/streams_cursor.go#L11-L54)。

这是 V29 应该直接借鉴的设计：**cursor 必须绑定权威位置，不能绑定 wall clock。**

### 3.6 持久化与唤醒

publisher 先提交 PG，再 best-effort 发 wake。wake 丢了只延迟投递，不丢消息，因为 poller 还有 1 秒 fallback tick，见：

- [publish_batcher.go](/Users/wxl/Projects/hatchet/internal/services/streams/publish_batcher.go#L79-L111)
- [publish_batcher.go](/Users/wxl/Projects/hatchet/internal/services/streams/publish_batcher.go#L212-L239)
- [topic_poller.go](/Users/wxl/Projects/hatchet/internal/services/streams/topic_poller.go#L173-L243)

### 3.7 共享 poller 与慢消费者

一个 `(tenant, namespace, topic)` 只有一个 tail poller，所有 subscriber 共享 PG 读取，见 [topic_poller.go](/Users/wxl/Projects/hatchet/internal/services/streams/topic_poller.go#L33-L103)。

每个 listener 有独立 goroutine 和 **64 帧有界队列**：

- 慢消费者不会阻塞 poller 锁；
- 队列满则断开该 listener；
- listener 从最后收到的 cursor 重连；
- 30 分钟无活动后 idle hangup。

见 [listener_queue.go](/Users/wxl/Projects/hatchet/internal/services/streams/listener_queue.go#L17-L62) 和 [topic_poller.go](/Users/wxl/Projects/hatchet/internal/services/streams/topic_poller.go#L262-L295)。

### 3.8 SDK 重连

TypeScript SDK 的 `subscribe()`：

- 维护 last delivered cursor；
- 断线后从该 cursor resubscribe；
- 250ms–10s 指数退避 + jitter；
- 永久错误停止；
- payload ref 获取失败有限重试；
- 只有成功 yield 后才推进 cursor；
- 服务端 hangup 与异常断开区分处理。

见 [streams.ts](/Users/wxl/Projects/hatchet/sdks/typescript/src/core/features/streams.ts#L259-L342)。

### 3.9 Shutdown

stream session registry 在 graceful shutdown 时主动取消所有长连接，避免 gRPC `GracefulStop` 永久等待，见 [registry.go](/Users/wxl/Projects/hatchet/internal/services/shared/streams/registry.go#L10-L69)。

---

## 4. Hatchet 前端的消费方式

当前 main 未发现通用 SSE handler。后端主路径是 gRPC/Connect server streaming；WebSocket 主要出现在 serverless operator 的 durable relay，不是普通 run 推送通道。`sql/schema/v2.sql` 虽有 event-sourced 方向，但对应查询/运行代码尚未实现，不能当作已验证方案。

### 4.1 产品 Dashboard：轮询为主，没有现成 WebSocket 客户端

当前 main 的产品前端是 **React 18 + Vite + TanStack Router/Query**，不是 Next.js；`frontend/docs` 才是 Next 文档站。产品前端的 run/logs/streams “实时”主要靠 REST 轮询和增量查询，没有统一的 WebSocket/EventSource/SSE client。

task 级 logs 使用分页 API + 1 秒轮询：

- 初始按 DESC 拉最新页；
- 运行时按 `since` 拉新日志；
- 用 log key 去重；
- 多页合并；
- 防止 overlapping poll。

见 [use-logs.tsx](/Users/wxl/Projects/hatchet/frontend/app/src/components/v1/cloud/logging/log-search/use-logs.tsx#L123-L267)。

但这套实现**不应作为 V29 的游标范本**：

- live poll 没有显式传 ASC/DESC，而服务端默认 ASC；代码却把返回第一行当最新行，一次涌入超过一页时会严重落后；
- `since/until` 是严格时间比较，同时间戳多条日志可能被截断；
- 去重键使用 `createdAt + message`，会误删同毫秒同文本的并发日志；
- 轮询错误只写 console，UI 的 Live 徽标只看 run status，不能反映真实连接状态。

V29 应使用已有 `global_seq`，并明确区分 run 状态、传输状态和用户 follow/pause 状态。

### 4.2 pi-durable 示例：快照 view + SSE

实验性的 `typescript-pi-durable` 示例展示了一个更贴近 Agent UI 的模式：

- 后端维护 session 的权威 view；
- 前端通过 SSE 接收完整 `SessionView` snapshot；
- `live` 状态与已提交 transcript 分开；
- transcript 条目是稳定 ID；
- 半截 assistant 文本、tool 状态放在 `live`；
- 刷新时从 topic header/commit log 重建 view。

关键文件：

- [server.ts](/Users/wxl/Projects/hatchet/sdks/typescript-pi-durable/examples/coding-agent/server.ts#L44-L60)
- [view.ts](/Users/wxl/Projects/hatchet/sdks/typescript-pi-durable/src/view.ts#L64-L107)
- [protocol.ts](/Users/wxl/Projects/hatchet/sdks/typescript-pi-durable/src/protocol.ts#L78-L91)
- [hatchet-storage.ts](/Users/wxl/Projects/hatchet/sdks/typescript-pi-durable/src/hatchet-storage.ts#L83-L149)

这个模式很适合 CopilotKit：

- `STATE_SNAPSHOT` / `MESSAGES_SNAPSHOT` 负责重建；
- `TEXT_MESSAGE_CONTENT` / `TOOL_CALL_*` 负责实时增量；
- 本地 React state 只是 projection。

但不要照搬它的 topic storage 作为第二权威；V29 的 PG run/events 已经是权威。

---

## 5. 借鉴到 V29 的推荐架构

### 5.1 三类流

| 类型 | 内容 | 持久化 | 可回放 | 失败策略 |
|---|---|---|---|---|
| Control stream | run status、step/effect、tool lifecycle、interaction、debt、terminal | 是 | 是 | 必须可靠，cursor 恢复 |
| Text delta stream | provider token、临时日志 | 默认否 | 默认否 | 可丢/可合并，最终文本补发 |
| Durable text stream | 半截回答的 chunk log | 显式开启 | 是 | 有界保留、payload ref、cursor 恢复 |

建议 G8 第一版先实现 Control stream + 最终文本，再按需要开启 Durable text stream。不要为了 UI 流畅度把每个 token 都写成 V29 权威 effect。

### 5.2 复用 V29 global_seq

推荐新增 run stream entry 索引：

```text
run_stream_entries(
  global_seq PK REFERENCES v29_cordis.events(global_seq),
  run_id,
  stream_id,
  producer_id,
  producer_seq,
  kind,
  payload_ref,
  payload_digest,
  byte_length,
  created_at,
  UNIQUE(run_id, stream_id, producer_id, producer_seq)
)
```

对**需要持久化的 control/durable text entry**，每次发布：

1. 在短事务内先做 producer seq CAS/去重判断；
2. 只有真正接受的新 entry 才分配 `events.global_seq`；
3. 写 `run_stream_chunk` event descriptor 和 stream entry；
4. 提交；
5. 事务外 best-effort 发 wake。

重复 seq 返回已有 entry，不分配新 `global_seq`；跳 seq 拒绝，不预留 offset。这样 V29 的 `global_seq` 不会出现 Hatchet 那种“offset 已消耗但消息未插入”的空洞。

默认尽力 token delta 不走这条持久化路径，只进入 BFF 的有界展示队列；最终文本仍写权威结果。这样：

- cursor 继续使用 V29 `after_event_seq`；
- 不会出现 stream offset 与 event offset 两套权威；
- terminal 事件天然带有 stream 高水位；
- session poll 的“不越过未提交事件”规则继续成立。

### 5.3 不修改现有 session v1 信封

当前 `poll/wait` 返回的事件只有：

```text
global_seq/entity/seq/kind/payload_digest
```

没有 payload bytes，见 [session.py](/Users/wxl/Projects/pg-agent/v29/runtime/session.py#L258-L274) 和 [schema_v1.sql](/Users/wxl/Projects/pg-agent/v29/runtime/schema_v1.sql#L404-L435)。

建议新增独立 read projection：

```text
GET /api/v29/runs/{run_id}/stream?after_global_seq=...
```

返回：

```text
{
  run_id,
  binding_generation,
  after_global_seq,
  next_global_seq,
  terminal_global_seq?,
  entries: [
    {
      global_seq,
      stream_id,
      producer_seq,
      kind,
      payload_ref?,
      payload?
    }
  ]
}
```

约束：

- principal 从会话认证解析；
- 只能读当前/授权 run；
- payload 按 event policy 脱敏；
- 大 payload 返回 ref，由受控 CAS reader 读取；
- cursor 过期返回 `window_start`，不伪造历史；
- 不把 v1 `poll/wait` 静默改成大 payload 接口。

### 5.4 Producer 模型

```text
producer_id = provider_executor_incarnation 或 tool_effect_id
producer_seq = 该 producer 内单调递增序号
stream_id = model:<run_id>:<model_step> / tool:<effect_id>
```

规则：

- 同一 producer 顺序发布；
- 重发使用同 seq；
- 跳序拒绝；
- 多 producer 不承诺互相全局有序；
- UI 文本按 `(stream_id, producer_seq)` 拼接；
- 控制事件按 `global_seq` 排序。

### 5.5 Backpressure

借鉴 Hatchet：

- BFF 每连接最多 64 帧；
- 慢连接断开，而不是阻塞 runtime；
- 客户端用最后 `global_seq` 重连；
- 控制事件不能丢；
- text delta 队列满时可合并成较大 delta；
- 合并只允许发生在展示投影，不改写已持久化 entry；
- provider/tool 的 bytes、chunks、wall time 纳入 V25 budget。

### 5.6 Wake + fallback

- PG commit 后发 wake；
- wake 是 best-effort；
- Python control service 保留 1 秒 fallback poll；
- 单 run 或单 session 的 tail poller 可共享；
- 进程重启后从 cursor 重建；
- shutdown 时主动关闭 SSE/gRPC/WebSocket，避免优雅退出卡住。

### 5.7 Terminal 与 hangup

V29 已有 terminal barrier，不建议复制 Hatchet 的 timeout/grace 状态机。推荐：

1. provider/tool terminal receipt 提交时，记录该 producer 的最终 seq；
2. terminal event 携带 `stream_high_watermark` 或等价 digest；
3. BFF 收到 terminal 后继续从 cursor 读到高水位；
4. 追平后才发 AG-UI `RUN_FINISHED/RUN_ERROR`；
5. 若无法追平，明确返回 `cursor_expired` 或 stream gap，不能假装完整。

这样 terminal 不会越过已提交但尚未投递的 chunk。

### 5.8 Provider streaming 与 V25 边界

provider executor 消费 provider SSE 后，调用受控 `StreamSink`：

```text
ProviderExecutor
  → StreamSink.append(kind, producer_seq, bytes)
  → 短事务写 PG event + stream entry
  → 可选 wake
```

约束：

- provider 外部 IO 期间不得持有打开的业务 DB 事务；
- stream sink 失败不能触发 provider 自动重发；
- sink 失败降级为 final-only，并记录 stream debt/诊断；
- 最终 assistant message 与 outcome 仍必须走原有 V25 evidence/settle；
- token delta 不是 tool result，不能替代 receipt；
- Next.js 不直接连接 provider，也不直接转发 provider SSE 作为权威。

### 5.9 AG-UI 投影

| V29 stream entry | AG-UI |
|---|---|
| run started | `RUN_STARTED` |
| model text delta | `TEXT_MESSAGE_START/CONTENT/END` |
| tool started | `TOOL_CALL_START` |
| tool args delta | `TOOL_CALL_ARGS` |
| tool args complete | `TOOL_CALL_END` |
| tool receipt | `TOOL_CALL_RESULT` |
| run snapshot | `STATE_SNAPSHOT` |
| waiting interaction | `RUN_FINISHED outcome=interrupt` |
| terminal success | `RUN_FINISHED outcome=success` |
| failure/cancel/blocked | `RUN_ERROR` + metadata，或明确的终态投影 |
| catch-up/reconnect | 先 snapshot，再从 cursor 追加 |

去重键使用 `(run_id, global_seq)`。CopilotKit 本地消息 ID 到 V29 message/effect ID 的映射必须稳定，不能每次重连随机生成。

### 5.10 前端状态与渲染背压

CopilotKit/React 层至少区分三种状态：

```text
run status: queued / running / waiting / reconciling / terminal
transport: connecting / live / reconnecting / offline
follow: following / paused / has_new_events
```

要求：

- 传输失败时保留已渲染 transcript，显示“实时更新中断，正在重连”，不要重置为 loading；
- 用户离开最新端时暂停 tail，但继续保留 run 状态；
- 文本 delta 按动画帧或 16–32ms 合并渲染，避免每个 token 触发一次 React render；
- tool call 和 terminal 事件不能合并；
- cancel 点击后进入 `cancelling`，收到权威 ack/terminal 后才显示 `cancelled`；
- reconnect/回放不得重新执行有副作用的 tool。

---

## 6. 不应照搬的部分

1. **不要照搬 legacy stream 的“订阅前丢事件”作为权威语义。** 它只适合尽力展示流。
2. **不要用 timestamp 做权威 cursor。** V29 已有更好的 `global_seq`。
3. **不要引入第二套 offset authority。** Hatchet topic offset 适合它自己的架构；V29 应复用 event allocator。
4. **不要把每个 token 都写成交付 effect。** 会造成 PG 写放大、evidence 膨胀和敏感内容保留问题。
5. **不要跨 producer 承诺全局文本顺序。** 只保证控制事件全局序和单 producer chunk 序。
6. **不要让慢 UI 阻塞 agent。** 断开和 cursor 恢复优于无限队列。
7. **不要把 AG-UI stream 关闭等同于 run cancel。** 客户端断线只取消订阅；显式 stop 才调用 V29 cancel。
8. **不要把 Labs Durable Streams 当前实现当作稳定 API 直接依赖。** 借鉴机制，不绑定 Hatchet 内部表结构。
9. **不要把 Pub/Sub 当交付路径。** Hatchet legacy stream 依赖 tenant Pub/Sub，且其 PG fallback 对大 payload 可能只被一个 subscriber 消费；V29 必须 PG 先持久化，Pub/Sub 只做 wake。
10. **不要用 offset 连续证明 evidence 完整。** dedupe、evidence、业务提交和 cursor 是不同事实；V25 evidence 仍需稳定 event id、事务归属和 digest。
11. **不要复制 Hatchet 的 timestamp cursor、`createdAt+message` 去重和 status-only Live 徽标。** 这些在其前端已有明显 catch-up、漏日志和假 Live 风险。

---

## 7. 对 G8 实施计划的调整建议

建议把上一份 G8 CopilotKit 方案中的流式部分改为三个 slice：

### G8-S1：可靠控制流

- run snapshot + control events；
- PG-backed cursor/reconnect；
- tool lifecycle cards；
- terminal 追平；
- 最终 assistant 文本。

### G8-S2：尽力 token 流

- provider executor 产出 delta；
- BFF 有界队列；
- 断线不丢最终结果；
- 不承诺刷新恢复半截文本；
- UI 显示“实时增量 / 最终结果”两种状态。

### G8-S3：可选持久文本流

- `run_stream_entries` + payload ref；
- producer seq；
- retention；
- cursor replay；
- gap/expired 明确报错；
- 只有通过故障矩阵后才开启。

**G8-S1 是前端原型必需；G8-S2 是体验优化；G8-S3 是耐久性升级。** 不应把三者混成一个必须全部实现的前端门槛。

---

## 8. 最小验收向量

### Control stream

- 订阅前已提交的控制事件可回放；
- 断线重连不重复、不跳过；
- cursor 过期返回 window start；
- 慢消费者被断开后能追平；
- terminal 前已提交 chunk 不丢失；
- shutdown 不阻塞。

### Text delta

- 同一 producer 乱序到达仍按 seq 拼接；
- 重复 seq 不重复显示；
- 跳 seq 明示 gap；
- sink 失败降级 final-only；
- provider unknown 不自动重发；
- 断线不取消 run。

### AG-UI

- reconnect 先 snapshot 后 delta；
- `(run_id, global_seq)` 去重；
- blocked_unknown 不显示 success；
- interaction resume 使用原 interaction ID；
- 浏览器历史不覆盖 PG 权威；
- UI 不把传输结束解释为外部动作未发送。

---

## 9. 最终判断

Hatchet 的经验说明：

> 流式可靠性不是靠“把 WebSocket/SSE 接上”实现的，而是靠持久化 offset、producer 序号、cursor 回放、有界队列和 terminal 高水位共同实现的。

V29 已经具备其中最难的 PG 单写口、`global_seq`、session cursor、terminal barrier 和 V25 evidence 纪律。因此不需要复制 Hatchet 的整套 topic 系统，只需要增加一个薄的 run stream projection，并把“控制流可靠、文本流分层、断线可恢复、terminal 可追平”四条原则写进 G8。
