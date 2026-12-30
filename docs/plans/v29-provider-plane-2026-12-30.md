# V29 Provider Registry：native service 是插件，不是插件系统之外的 plane

**日期：** 2026-12-30
**状态：** 设计提案；修正上一版“Provider Plane 在插件系统之外”的写法；不改生产代码；不是 Gate。
**背景：** [RepoPrompt 工具面 spike](../reviews/v29-repoprompt-tool-spike-2026-12-29.md) 证明 sidecar 可用。但用户提出的问题是对的：如果 DSH 已经“一切即插件”，为什么 V29 还要在插件系统之外多一层 provider plane？
**结论：** **不需要。** Provider 是插件系统里的一个**角色/registry**，不是第二套管理面。

---

## 0. 结论

1. **DSH 的“一切即插件”不是“没有 provider 概念”，而是：**
   - 一个 **capability seam** 插件定义服务/registry（`ctx.web`、`ctx.tools`、`ctx.lsp`、`ctx.subagents`、`ctx.mcpManager`）；
   - 一组 **provider 插件**把自己注册进 seam；
   - 注册是**插件 fiber 的 effect**，插件 dispose 时自动撤销；
   - 子进程/长连接由 provider 插件自己 supervise（MCP client、LSP stdio、terminal PTY），或由一个 manager 插件 compose（MCP manager）；
   - **没有**在插件系统之外另起一个 provider 控制面。
2. **V29 应该照这个模型做。** `native_service` 是 Cordis 的**一种 plugin body/executor**，不是独立的 `v29_services` 权威。
3. **安装/审批/pin/dispose 仍归 Cordis。** 进程 supervisor 是 body executor 或插件内部组件，不是新的生命周期权威。
4. **Provider Registry 只做只读投影**：给模型/router/ops 看有哪些 provider、版本、工具、健康状态；不拥有 install/pin/dispose。
5. **保留上一版的分析维度，删掉它的第二控制面：** manifest/release/lease/call 仍然有用，但它们分别映射到 plugin descriptor/install/child generation/tool_call effect，不新增 DB 权威。
6. **native code 的准入用 install policy，隔离用 runtime policy**：`untrusted` 只能 wasm；第一版只开 `host_owned`（macOS trusted native），`admin_approved` 需要 OS sandbox/等价隔离；manifest 不是 sandbox。

---

## 1. DSH 的实证（@deepseek-ai/dsh 0.2.2-rc.5 安装文档）

### 1.1 capability seam + provider registry

`@deepseek-ai/dsh-web`：

- 定义 `ctx.web.search()` / `ctx.web.fetch()` 和 search/fetch provider registry；
- provider 插件调用 `ctx.web.registerSearchProvider()` / `registerFetchProvider()`；
- **“Registration is effect-based: providers register with the calling fiber and unregister when it disposes.”**
- 没有独立的 web provider 管理面；provider 就是插件。

`@deepseek-ai/dsh-packages` 的包表里，`llm`、`web`、`lsp`、`subagent`、`mcp`、`terminal`、`storage` 都是“seam + provider 插件”的结构：

- `dsh-llm` + `dsh-llm-deepseek-account` / `dsh-llm-deepseek-api-key` / `dsh-llm-pi-ai`
- `dsh-web` + `dsh-web-deepseek-api` / `dsh-web-fetch-http`
- `dsh-lsp` + `dsh-lsp-stdio`
- `dsh-subagent` + `dsh-subagent-acp` / `dsh-subagent-dsh-sdk`
- `dsh-mcp-client` / `dsh-mcp-manager`

### 1.2 子进程 provider：MCP client 就是 sidecar 的模板

`@deepseek-ai/dsh-mcp-client`：

- 一个插件，`apply` 时启动/恢复子进程或 HTTP 连接；
- 发现工具后注册到 `ctx.tools`，工具名 `mcp__<server>__<tool>`；
- 自己实现 reconnect/backoff、startup/tool timeout、status、probe、env scrub、cleanup；
- 插件 dispose 时取消 reconnect、关闭 transport、等在飞操作、撤销工具注册；
- 没有单独的 “MCP provider plane”。

### 1.3 manager 也只是插件

`@deepseek-ai/dsh-mcp-manager`：

- 一个插件，按配置 mount 多个 `dsh-mcp-client` 子插件实例；
- **“Children are ordinary plugin instances mounted under the manager's fiber”**；
- 注册是 effect；删除/禁用插件实例时自动撤销工具；
- cleanup failure 保留可观察状态，不伪造成功；
- 它仍然是插件，不是插件系统之外的控制面。

### 1.4 结论

DSH 的 “everything is a plugin” 是：

```text
seam plugin (service/registry)
  + provider plugin (registers itself/tools as effects)
  + optional manager plugin (composes provider plugins)
  = provider capability
```

**Provider Registry 是 seam 的内部投影；不是独立的 plane。**

---

## 2. V29 映射

| 上一版概念 | 正确的 V29 位置 |
|---|---|
| `ProviderManifest` | Cordis plugin descriptor / manifest + `body` + `contracts` |
| `ProviderRelease` | Cordis install + artifact/approval + pin |
| `ProviderLease` | provider 插件/executor 的 **RuntimeBinding**（activation_id / owner_epoch / generation_id / pin identity / cleanup state）；可复用现有 ownership/activation 记录，不新增 provider registry |
| `ProviderCall` | 既有 Cordis `tool_call` effect / attempt / receipt |
| `ProviderCatalog` | 已安装插件/contributions 的只读投影 |
| `Supervisor` | `native_service` body executor，或 provider 插件内部组件 |
| `Provider Plane` | **不存在的独立层**；最多是 catalog projection 的别名 |

### 2.1 native service 作为 plugin body

```json
{
  "body": {
    "kind": "native_service",
    "protocol": "repoprompt-tool-json@1",
    "artifact": {"path": "...", "digest": "sha256:..."},
    "lifecycle": {"scope": "run", "restart": "on_crash", "drain_ms": 5000},
    "environment": {"roots": "workspace", "journal_dir": "state", "network": false}
  }
}
```

- `install` / `approve` / `pin` / `dispose` 仍由 Cordis 执行；`native_service` 只是 body kind。
- `dispose` 的 plan 由 body executor 提供：drain → close → unregister；失败进入 cleanup debt/unknown，不伪造 success。
- `pin` 冻结的是 plugin descriptor + artifact digest，不是进程。

### 2.2 provider 插件注册 tool slot

`native_service` 插件激活后：

1. 校验 artifact/platform/trust；
2. 启动/连接 child（lazy 或 eager，由 config）；
3. handshake + catalog digest 校验；
4. 注册 `slot:tools:<stack>` contribution（effect）；
5. 提供 `status/restart/probe` service 方法（可选）；
6. `ctx.effect` / disposer 负责 close + unregister。

`tool_call` 仍走既有 effect/attempt/receipt；provider 插件不写第二套结算。

### 2.3 多 run 共享

- 默认 `scope=run`：每个 run 一个 plugin fiber/child；dispose 关闭。
- **第一版只允许 `scope=run`**，不支持跨 run 共享/manager/refcount；等第二个 native 插件或明确内存压力再评估。共享时必须按 trust/roots/permissions 分组，不能只按 workspace id。
- manager 插件的 fleet 状态是插件 service 的 projection，不是第二套 lifecycle。

---

## 3. 保留 / 删除

### 保留（作为插件内部实现）

- manifest 字段：id/version/artifact digest/protocol/platform/trust/tools/limits/lifecycle/health/upgrade。
- catalog digest 校验：child 启动后 `catalog` 必须与 pin 的 digest 一致。
- health/restart/backoff/drain/quarantine：provider 插件内部 supervisor。
- status/probe/restart service 方法：给 operator/Remote 用，但不绕过 plugin lifecycle。
- blue/green upgrade：新插件版本 install/pin，新 fiber 启动新 child，旧 fiber drain/dispose；manager 可编排。
- trust class：install policy；native 只允许 admin/host，untrusted 仍 wasm。
- receipt：记录 plugin/contribution/artifact/generation id；`generation` 参与 dispatch identity 与迟到响应隔离，不是独立权威。dispatch identity = `(activation_id, owner_epoch, generation_id, effect_id, attempt_fence)`。

### 删除

- 独立的 `v29_services` registry/authority。
- 独立的 `v29 service start/stop/upgrade` 生命周期面。
- 插件系统之外的 global supervisor。
- “host-owned service 不 installable”作为默认架构；它可以是一个 host 安装的 admin-trust 插件。
- `Provider Plane` 作为第二控制面的说法。

---

## 4. 生命周期（插件语义）

```text
install(plugin) → approve → pin
  → fiber activate
      → body executor: verify artifact/platform/trust
      → start child (lazy/eager) → handshake → catalog digest check
      → register tools (effect)
      → status=ready
  → tool_call effects (Cordis)
  → fiber dispose
      → stop accepting
      → drain in-flight
      → close child
      → unregister tools
      → cleanup debt if close fails
```

**崩溃：**

- child crash → provider 插件标记 unhealthy；工具调用 fail/unknown；按 config reconnect/backoff；超过上限 → 撤销工具/停止 reconnect（像 MCP client 的 maxAttempts）。
- 写工具崩溃 → `unknown` + journal；不自动重试。
- cleanup 失败 → debt/unknown；插件保留可观察状态；不新建第二权威。

**升级：**

- 新版本 install → 新 pin → 新 fiber/child → health/catalog check → 新 run 用新 pin；旧 fiber drain/dispose。
- 失败 → 不切 pin；旧 fiber 继续。
- 不需要原地替换二进制。

---

## 5. V29 仍然需要的硬约束

1. **Cordis 是唯一 install/pin/effect/receipt 权威。** native service 插件不写 PG 权威表。
2. **native code 的信任边界不能靠“插件”二字消失。** `native_service` 只允许 admin/host install；artifact digest + code signature；env scrub；roots allowlist；network=false；无 PG/provider key。
3. **进程不能进 DB 事务。** executor 在 DB 事务外启动/关闭；service events 作为 evidence。
4. **dispose 必须能表达 unknown。** 关闭失败/子进程不退出 → cleanup debt，不伪造 stopped。
5. **tool 注册必须是 effect。** 插件卸载/禁用自动撤销工具；不能留下幽灵 tool。
6. **provider catalog 只读。** 可以给模型/router/ops 看，不提供 install/pin/dispose 权限。
7. **native service 不是默认路径。** wasm 仍是默认可移植/低信任路径；native 只在需要 Swift/本地进程能力时使用。

---

## 6. 分阶段

| 阶段 | 内容 | 验收 |
|---|---|---|
| **S0** | `native_service` body kind + executor 接口；plugin descriptor 字段；artifact/platform/trust 校验 | install/pin/dispose 走 Cordis；body 不被 pgagent_wasm 执行；负例拒绝 |
| **S1** | provider 插件内的 child supervisor：start/handshake/health/drain/close；tool 注册 effect | 卸载插件撤销工具/关闭 child；crash 不留下幽灵工具 |
| **S2** | 先只做 `status`；`probe/restart` 受 activation/权限/审计约束；manager/fleet 延后到第二个 native 插件出现 | manager 仍由 install/pin 管理；cleanup 失败可观察；不先建通用 fleet |
| **S3** | blue/green upgrade：新版本 install/pin，旧 fiber drain | 在飞写不丢；失败不切 pin；旧 child 清理 |
| **S4** | 安全/并发/恢复矩阵；gate | 全绿才算第一等；未跑标 `not_run` |

**不需要 S5“另加 provider plane”。** S0–S4 全在插件系统内。

**Oracle 评审后的收敛：** 第一版只做 **S0 + S1 的 run-scoped / host_owned / 只读切片**（`read_file`、`get_code_structure`，随后五个只读工具）；S2 的 manager/fleet、S3 的升级、S4 的写工具分别延后。不要在第一个真实 native 插件之前把通用 executor/manager/upgrade 平台全部抽象完。

---

## 7. 判断“不是补丁”的清单（修订）

- [ ] native service 有 plugin body kind，走 Cordis install/pin/dispose。
- [ ] tool 注册是 effect；卸载插件自动撤销。
- [ ] child 生命周期由 provider 插件/executor 管理；没有 ad-hoc `Popen`。
- [ ] catalog digest 与 pin 一致；漂移 fail closed。
- [ ] crash/timeout/cleanup failure → unknown/debt，不伪造 success。
- [ ] upgrade 走 install/pin + blue/green，不原地替换。
- [ ] native install 是 admin/host-only；untrusted 仍 wasm。
- [ ] 没有独立 `v29_services` 权威或 `v29 service` 第二生命周期面。
- [ ] provider catalog 只读；模型/router 只能看/用，不能管理。
- [ ] 有 gate 与证据；未跑项标 `not_run`。

**全部满足，它就是一个插件；不满足，才需要补丁。**

---

## 8. 一句话

**Provider 不是插件系统之外的 plane，而是插件系统里的一种角色。**

DSH 用“seam + provider 插件 + effect 注册”做到了；V29 应该用“Cordis body/executor + provider 插件 + effect 注册”做到，而不是再加一层 `v29_services`。


---

## 9. Oracle 评审（2026-12-30）

RepoPrompt Oracle（`codex_custom_gpt-6.3-astra-high`）对本文修订版的 verdict 是 **`no separate plane`**，但同时认为“当前修正版还不能直接进实现”。它反对上一版的独立 Provider Plane，也反对把 sidecar 简单塞进插件生命周期而不定义 runtime binding。

**Export:** `prompt-exports/oracle-chat-2026-12-30-072615-untitled-chat-41057b-059d.md`
**SHA-256:** `539cc3bf74812a0358d73a1508454e342d1269923a925bdc081487130bbf8cd4`

### 9.1 它同意的

- 不需要独立 provider plane；Cordis 是唯一 install/pin/dispose/effect/receipt 权威。
- `native_service` 作为 body kind + 通用 executor；provider 是插件角色，registry 是只读投影。
- DSH 的 seam + provider plugin + manager plugin + effect registration 值得照搬拓扑。
- 第一版 run-scoped、host_owned、只读优先，不建 manager/fleet/upgrade controller。

### 9.2 它要求补的

1. **RuntimeBinding 可能需要持久化**：`activation_id / owner_epoch / generation_id / pinned_descriptor_digest / artifact_digest / catalog_digest / state / cleanup_status`。能复用现有 run ownership/activation 就复用，但它不是 provider registry，也不接受独立 install/pin/upgrade。
2. **逻辑撤销与物理回收分离**：`begin_dispose → revoke admission → drain → close → confirm release → finalize_dispose`。close 失败只能是 `cleanup_pending`/`unknown`，不能恢复调用资格，也不能声称 stopped。
3. **DB 条件提交**：spawn 后发布 ready 必须 CAS 校验 `activation 仍 active / owner_epoch 未变 / pin 未变 / 未请求 dispose`，否则慢启动 child 会在 dispose 后重新发布工具。
4. **generation 不是 observability**：迟到响应必须用 `(activation_id, owner_epoch, generation_id, effect_id, attempt_fence)` 隔离；DB fence 不能撤销已经发生的文件写入。
5. **幽灵工具三层分离**：declared contribution / active binding / runtime readiness。crash 只失效 readiness，不改 pin 或历史 toolset；暂时不可用返回 `provider_unavailable`。
6. **多 run 共享第一版禁止**：spawn+ping 6.9 ms、首次 codemap 67 ms、warm 0.78 ms、RSS 22 MiB，没有证据值得引入跨 run 所有权复杂度。共享 key 必须含 trust/roots/permissions，不只是 workspace。
7. **升级切“新 run 的选择”，不改已有 pin**：旧 generation 的在飞写保留到完成/unknown；旧 child 可能写同一 workspace 时，冻结相关写 admission，不能凭 lease 失效就放新 child 写入。
8. **install policy 不是 sandbox**：需要 OS 或受控宿主层的运行隔离、FD/env allowlist、资源上限；第一版只开 `host_owned`，不开放一般第三方 native binary。V25 executable fail-closed 不能成为绕过。
9. **`ProviderGateway` 不拥有 sidecar**：模型 ProviderGateway 管模型；ToolGateway 管工具解析/effect；NativeServiceExecutor 管进程。切换模型不应重启文件工具。
10. **五个盲点**：`native_service` ≠ provider role；source/implemented/effective catalog digest 要分开；line-JSON vs length-prefixed 要统一；status/probe/restart 权限不同；不要在第一个真实插件前建通用平台。

### 9.3 建议新增的合同/gate

- `NativeServiceBodyV1`：artifact/protocol/platform/trust/resource policy/scope。
- `RuntimeBindingV1`：activation/owner epoch/generation/pin identity/cleanup state。
- `NativeExecutorV1`：start/health/call/drain/close + `unknown`/`cleanup_pending` 结果。
- `ToolContributionV1`：pinned schema/effect class/approval/模型名映射/effective catalog digest。
- Gates：`NS-G0 Identity`、`NS-G1 Lifecycle`、`NS-G2 Ownership`、`NS-G3 Isolation`、`NS-G4 Mutation`（写工具才需要 G4）。

### 9.4 结论

Oracle 的判断与本文一致：**不要独立 plane**；但它把“插件内合同”提高到了必须明确的 executor/runtime binding 层。本文的 S0–S4 需要按上述 10 点收敛，第一版只做 run-scoped/host_owned/只读切片，不先建 manager/fleet/upgrade controller。
