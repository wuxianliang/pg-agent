# V29 G8-A / A2：CopilotKit bridge + 回环 BFF + 最小 Chat（W1）

```text
verdict : GO
tests   : pnpm --dir v29/ui/copilotkit test:e2e -> exit 0, cases 15, pass 15, fail 0, not_run(case) 0
evidence: evidence/agent-reconnect.json（pin、counts、AG-UI 帧摘要；无 key/无正文以外的内容）
```

基线 `f73faab2`；本目录全部为新增候选，未 `git add`/commit/push。它实现 A2 的 bridge/BFF/Chat，不含 BFF 业务、Provider 管理、真实模型或 `tests/joint.spec.ts`（A3 专属）。

## 1. 版本 pin

`package.json` 全部精确版本（无 `^`/`~`），`pnpm-lock.yaml` 锁定全部传递依赖，`pnpm-workspace.yaml` 把解析范围限制在本目录。

| 包 | 版本 | 用途 |
|---|---|---|
| `@copilotkit/runtime` | `1.93.1` | BFF 的 AG-UI 运行时（`CopilotRuntime` + `createCopilotRuntimeHandler`，SSE） |
| `@copilotkit/core` | `1.93.1` | 浏览器侧 `CopilotKitCore`（UI 与 Node e2e 都用它） |
| `@copilotkit/react-core` | `1.93.1` | W2 `CopilotChat` 的升级路径（本版未用，见 §7） |
| `@copilotkit/react-ui` | `1.93.1` | 同上 |
| `@ag-ui/client` / `@ag-ui/core` / `@ag-ui/encoder` | `1.0.5` | `AbstractAgent`、事件常量/校验、SSE 帧 |
| `rxjs` | `7.8.1` | `AgentRunner` 的 `Observable` |
| `esbuild` | `0.25.12` | 只用于构建 UI bundle（浏览器用例） |
| `react` / `react-dom` | `19.2.0` | UI 运行时 |
| `typescript` | `5.9.3` | 仅类型（运行靠 Node 原生类型擦除） |

为什么是 `1.93.1` 而不是 `1.93.2`：`react-ui` 只发布到 `1.93.1` 并钉住 `react-core@1.93.1`；混用会在同一进程里出现两份 `@copilotkit/core`。统一后每包只有一份物理副本，AG-UI 跟随 CopilotKit 自带的精确 `1.0.5`。

`@scarf/scarf`（CopilotKit 传递依赖里的安装期遥测钩子）在 `pnpm-workspace.yaml` 中显式 `allowBuilds: "@scarf/scarf": false`；运行时强制 `COPILOTKIT_TELEMETRY_DISABLED=true`。除 npm registry 外没有出站请求。

## 2. 拓扑

```text
浏览器（src/ui/main.tsx，React 19 + CopilotKitCore）
  │  x-v29-session: <opaque>，Origin 校验
  │  POST /api/copilotkit/agent/v29/{run,connect}   SSE
  ▼
BFF（src/bff.ts，127.0.0.1，端口自管）
  │  路由：/  /client.js  /api/{start,snapshot,stream}  /api/copilotkit/**
  │  持有：control token、principal、上游 URL（都不下发浏览器）
  │
  ├─ runner.run      → POST {V29_CONTROL_URL}/start        （唯一启动路径）
  ├─ runner.connect  → GET  {V29_CONTROL_URL}/snapshot      （重新授权）
  │                  → GET  {V29_STREAM_URL}/stream?cursor= （A1-read，只读）
  ▼
Python A1（真实或 mock）：ControlServer + LocalStreamHTTP（可不同端口）
```

## 3. 路由与 DTO

### 3.1 浏览器 → BFF

| 路由 | 方法 | 认证 | 行为 |
|---|---|---|---|
| `/`、`/client.js` | GET | 页面自带 session token | 静态 UI；token 由 BFF 注入 HTML |
| `/api/start` | POST | token + Origin | 代理 A1 `POST /start`；body 闭集 `{client_session_key, request_key, text}`，**不接受** principal/budget/catalog |
| `/api/snapshot` | GET | token | 代理 A1 `GET /snapshot?session_id=&run_id=&generation=`（只读，绝不 drive） |
| `/api/stream` | GET | token | 代理 A1-read `GET /stream?cursor=&limit=&max_bytes=&timeout_ms=`（透传错误码） |
| `/api/copilotkit/info` | GET | token | 运行时能力；不含 model/provider/secret |
| `/api/copilotkit/agent/v29/connect` | POST | token + Origin | **只读** attach；cursor 由 `forwardedProps.__v29Cursor` 改写为 `lastSeenEventId` |
| `/api/copilotkit/agent/v29/run` | POST | token + Origin | 唯一 start 入口：`runner.run` → A1 `POST /start` |
| `/api/copilotkit/agent/v29/stop/:threadId` | — | — | 首版不挂；`runner.stop()` 只计数并返回未受理 |

认证两道闸（`src/auth.ts`）：`x-v29-session` 常量时间比较 + `Origin` 必须等于本 BFF origin（unsafe 方法缺 Origin 直接 403）。浏览器拿不到 control token / principal / 上游 URL；上游请求只带 `Authorization: Bearer <control token>`。

### 3.2 BFF → Python A1（上游合同）

| 上游 | 方法 | 说明 |
|---|---|---|
| `POST {V29_CONTROL_URL}/start` | POST | body 为 `LocalControl` DTO（`{v,principal,client_session_key,request_key,text}`）；`Authorization: Bearer`；`Origin` 缺省（server-to-server，ControlServer 允许 loopback 或缺省） |
| `GET {V29_CONTROL_URL}/snapshot?session_id=&run_id=&generation=` | GET | 身份来自 token；不重复 principal；**不** drive/claim/start |
| `GET {V29_STREAM_URL}/stream?cursor=&limit=&max_bytes=&timeout_ms=` | GET | A1-read；`V29_STREAM_URL` 缺省回退 `V29_CONTROL_URL` |

`V29_STREAM_URL` 存在的原因：A1-start 与 A1-read 可能是两个独立进程，各自 `port=0`。e2e 里 mock 也真的开两个端口，避免"同端口假装分离"。

### 3.3 threadId

| 形态 | 含义 | 允许 |
|---|---|---|
| `v29n.<b64url(client_session_key)>` | 未绑定 run 的起始 thread | 只允许 `run`（start） |
| `v29r.<session_id>.<run_id>.<generation>` | 已绑定 run | 只允许 `connect`（只读）；`run` 返回 `V29_THREAD_BOUND` |

浏览器给的 `threadId` 只是关联 id：`connect` 先用 `GET snapshot` 按服务端 principal 重新授权，绑定不符即 `not_found_or_denied`。UI 支持 `?thread=v29r.…` 深链：无本地快照时按授权起点重建。

## 4. AG-UI 映射（`src/agui.ts`）

- **一条已提交 `model_text_chunk/v1` entry → 恰好一个 `TEXT_MESSAGE_CONTENT`**；不合并、不切分（用例 "one entry one content" 断言 `contents === entries === cursors`）。
- `TEXT_MESSAGE_START` 每个 `message_id` 一次；消息切换或流结束时 `TEXT_MESSAGE_END`。
- `terminal` 只在 marker 之后、且已提交 entry 全部发完（`tail_state == "terminal"`，等价 `after_global_seq == terminal_global_seq`）才映射为 `RUN_FINISHED`。
- 显式非成功：`tail_state=paused` → `RUN_ERROR V29_PAUSED_{BLOCKED_UNKNOWN,DEBT_PENDING}`；`terminal_failure/cancelled/blocked` 与 `cleanup_status=pending` → `RUN_ERROR V29_TERMINAL_*`。**不**用 `RUN_FINISHED` 冒充成功。
- cursor：每个 entry 发一条 `CUSTOM v29.cursor {v,message_id,delta_index,after_global_seq,cursor}`；UI 存总 cursor + per-message cursor。
- 工具状态：非文本 entry 只发 `CUSTOM v29.tool_status {v,kind,message_id,effect_id,attempt,fence,after_global_seq}`（白名单字段），不带 payload/源码/正文；用例断言卡片里没有 `payload/source/reasoning/text/sha256`。
- 状态：每页发 `CUSTOM v29.state {status,tail_state,cleanup_status,debt,after_global_seq,high_watermark,terminal_global_seq}`。
- 上游错误 → `RUN_ERROR`，code 统一 `V29_<UPSTREAM_CODE>`（如 `V29_CURSOR_EXPIRED` 带 `hint_after_global_seq`，并先发 `CUSTOM v29.resync`）。
- 协议顺序：`RUN_STARTED` 必须是首帧（否则客户端 `AGUIError: First event must be 'RUN_STARTED'`）；`v29.run` 自定义帧在其后。

## 5. 与计划/合同的对齐与偏差

**对齐**

- GET 只读：`connect` 只调用 `GET snapshot` + `GET stream`；用例断言 connect 期间 `/api/start` 请求数为 0、`runner.startCalls` 为 0、上游 `start_calls` 不增。
- 断线不 cancel：关页走 `detachActiveRun()`（释放订阅），断言 `cancels=0`、`stopCalls=0`；`stopAgent()`（Stop 按钮语义）**不**用于模拟关页。
- 重启 BFF 无第二 start：新建 runtime/runner（零内存状态）重连同 run，`start_calls` 仍为 1。
- 浏览器不持 key：`/info` 无 model/provider/secret；UI token 不出现在上游请求；BFF 只持 control token；runner 源码不引用模型 SDK。
- 有/无本地快照一致：有快照（含一行伪造文本）与无快照重建结果相同，伪造行被已提交事实覆盖。

**偏差（已在 W0 实测，W1 沿用）**

1. **connect 是"重建"不是"追写"**：钉住的 OSS 客户端在每次 connect 前注入 `MESSAGES_SNAPSHOT []`，只回放 cursor 之后的事件会丢掉 cursor 之前的内容。因此 BFF 每次 attach 都从**授权起点**重建投影；cursor 不做字节跳过，而是：① 交给 A1-read 做位置校验（过期 → 409 + hint → `v29.resync`）；② 作为 UI 的续读位置与 per-message 记账。全量重建仍是只读、零 start/零 cancel/零外呼，不构成第二日志。
2. **cursor 以 `forwardedProps.__v29Cursor` 传给 BFF**，BFF 改写成 runtime 读取的 `lastSeenEventId`（OSS 客户端在 SSE 模式不填该字段）。
3. **工具卡片目前是"标识符卡片"**：A1-read 只投影文本 entry，Cordis receipt 的安全摘要还没有只读路由；映射接缝已按白名单实现并用合成非文本 entry 验证。

## 6. 证据（本次运行）

| 用例 | 观察 |
|---|---|
| start + 实时 chunk | `/api/copilotkit/agent/v29/run` 一次；chunk-1/2 在 run 未结束时就渲染 |
| 一 entry 一 content | `contents=3, cursors=3`，两条消息文本精确无重复无丢失 |
| terminal 时序 | seal 前 `RUN_FINISHED` 计数为 0；seal 后为 1 |
| 刷新重连（原 cursor） | `start_calls` 仍为 1；connect 请求 `rewritten=true`；`/api/start` 调用 0 |
| 快照一致性 | 有/无快照同文本；伪造行不进结果 |
| 陈旧 cursor | 0 次上游 stream 读，`RUN_ERROR V29_CURSOR_INVALID` |
| 伪造 origin / 错 token | 403 / 401，控制面 0 调用 |
| 断线 + 重启 BFF | `cancels=0`，`start_calls=1`，新 BFF 重连成功 |
| debt / blocked / cancelled / cleanup | 四种都 `RUN_ERROR`，`RUN_FINISHED` 为 0 |
| cursor 过期 | 409 hint=1 → `v29.resync` + `RUN_ERROR V29_CURSOR_EXPIRED` |
| 非文本 entry | 仅标识符卡片（无 payload/source/reasoning/text/sha256） |
| **真实 Python 后端** | `ControlServer` + `LocalStreamHTTP` 两端口：`start_calls=1`、`snapshot_calls=2`、`drive_calls=0`、stream `reads=6`、`denied=0`，重连后文本两段 |
| **真实浏览器** | CDP 驱动系统 Chrome：深链渲染 chunk、`cursor=saved`、刷新后两段且 `phase=terminal`；`start_calls=1`、`start_proxy_calls=1`、`connect_calls=2` |

## 7. 没证明 / 未实现（`not_run`，不当作通过）

| 检查 | 原因 |
|---|---|
| `CopilotChat` 组件树（react-ui + CSS） | A2 v1 用最小自定义聊天（计划允许）；组件树、工具渲染 hook 属 W2 |
| 真实模型 / 任何 provider 连接 | 本切片禁止；只证前端不持 key |
| 跨 principal 的控制面隔离 | mock 单 principal；BFF 级 token/origin 闸已测，控制面隔离属 A1 测试 |
| S6 sink 真实写出 + worker 驱动 | 未接线；真实 Python e2e 用合成已提交 entry（计划允许） |
| `tests/joint.spec.ts` | A3 专属，本切片不碰 |

## 8. 复现

```bash
pnpm --dir v29/ui/copilotkit install        # 只访问 npm registry
pnpm --dir v29/ui/copilotkit test:e2e       # == COPILOTKIT_TELEMETRY_DISABLED=true \
                                            #    DO_NOT_TRACK=1 node --test tests/agent-reconnect.spec.ts
```

- 退出码 0 = 全绿；证据写到 `evidence/agent-reconnect.json`（每次覆盖，只有计数/事件类型/message id/长度）。
- 依赖：`uv`（跑真实 Python 后端用例；缺 `uv` 时该用例记 `not_run: python backend unavailable`）、系统 Chrome（缺 Chrome 时浏览器用例记 `not_run: browser_runner_unavailable` + 精确错误，verdict 变 `GO_WITH_NOT_RUN`）。
- 端口全部 `port=0` 临时分配；结束 `closeAllConnections()` + `server.close()`；Chrome 用一次性 `--user-data-dir`（`tests/browser/.build/`，已忽略）。
- 真实运行态：`V29_CONTROL_URL=… V29_STREAM_URL=… V29_CONTROL_TOKEN=… pnpm --dir v29/ui/copilotkit start`（先 `pnpm --dir v29/ui/copilotkit build:ui`）。

## 9. 文件

```text
v29/ui/copilotkit/
├── package.json / pnpm-lock.yaml / pnpm-workspace.yaml / .gitignore
├── src/
│   ├── config.ts     环境解析（V29_CONTROL_URL / V29_STREAM_URL / V29_CONTROL_TOKEN / V29_PRINCIPAL / …）
│   ├── control.ts    A1 上游客户端（POST /start、GET /snapshot、GET /stream）
│   ├── agui.ts       threadId、cursor、entry→AG-UI 映射与 terminal 判定
│   ├── runner.ts     自定义 AgentRunner（connect 只读 / run 唯一 start / isRunning / stop 无操作）
│   ├── bff.ts        Node BFF：静态 UI + 认证/CSRF + 3 个代理 + CopilotKit 运行时
│   ├── auth.ts       session token + Origin
│   ├── serve.ts      `pnpm start` 入口
│   └── ui/           index.html + main.tsx（最小聊天：消息、工具卡、状态、cursor 持久化）
├── scripts/
│   ├── build-ui.mjs  esbuild → dist/ui
│   └── real_backend.py  真实 ControlServer + LocalStreamHTTP（合成已提交 entry）
├── tests/
│   ├── agent-reconnect.spec.ts   node:test，15 用例（含真实 Python 后端与真实浏览器）
│   └── support/{mock-a1,harness,cdp}.ts
└── evidence/agent-reconnect.json
```

写集：仅 `v29/ui/copilotkit/**`。未触碰 `v29/runtime/**`、`v29/tests/**`、`v29/migrations.py`、任何 `.sql`、`docs/`、`AGENTS.md`、`tests/joint.spec.ts`。未 `git add`/commit/push。
