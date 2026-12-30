# V29 原生 RepoPrompt 工具面开发计划（非 MCP）

**日期：** 2026-12-29
**状态：** 设计提案 / 开发计划草案；不是 Gate，不改生产代码，不声称任何能力已验收。
**上游：** [V29 × RepoPrompt 划分提案](v29-repoprompt-port-split-2026-12-29.md)。该文的 A 方案（RepoPrompt 作为外部 MCP 后端）与当前目标冲突；B 方案（Cordis 管理的 daemon）也不必走。本文给出第三条路。
**长期管理：** [Provider Plane：Cordis 插件与 native sidecar 的统一管理](v29-provider-plane-2026-12-30.md)。
**对象：** `~/Projects/repoprompt-ce`（当前 HEAD `718d614bf`，Apache-2.0，Swift 6.2 / macOS 26+）。

---

## 0. 结论

1. **不要把整个 RepoPrompt 编译成 V29 plugin body。** 它是 macOS/Swift 应用栈；V29 是 PostgreSQL + Python + pgrx/Rust。直接复用只有三种形态：同包 Swift target、C ABI dylib、私有协议 sidecar。
2. **RepoPrompt 已经有一条 transport-neutral 的缝。** `MCPDomainCanonicalWorkspaceService` + `DomainCanonicalWorkspaceAdapter` 把 read/search/tree/codemap/workspace-context/selection/prompt 的语义与状态适配器分离；`ApplyEditsService` + `FileEditHost` 同样可注入。这是“直接使用”的正确入口，不是 MCP server。
3. **V29 需要的不是“换传输”，而是补一个 tool plane：** tool-level 合同、native tool host、workspace 状态、写入安全、model 侧工具目录。这五件缺一不可。
4. **状态权威必须留在 V29/PostgreSQL。** RepoPrompt 的 workspace/selection/prompt 若原样保留，会成为第二权威；因此 native host 只做无状态算法，状态由 V29 注入/落库。
5. **最小可用路径是先读后写。** 先做 `read_file` / `file_search` / `get_file_tree` / `get_code_structure` / `workspace_context` 五个只读工具；`apply_edits` 和 worktree 后置。

---

## 1. 可直接复用 / 必须重写

| RepoPrompt 能力 | 复用判断 | 说明 |
|---|---|---|
| `MCPDomainCanonicalWorkspaceService`：read_file、file_search、get_file_tree、get_code_structure、workspace_context、manage_selection、prompt | **直接复用** | 通过 `DomainCanonicalWorkspaceAdapter` 注入 V29 的 roots/prompt/selection 快照与 mutation 收集器；不启动 MCP server。 |
| `RepoPromptCodeMapCore` | **直接复用** | 只依赖 tree-sitter/regex/Foundation/CryptoKit，是最干净的复用岛；14 种语言 grammar 与 codemap 提取不值得重写。 |
| `ApplyEditsService` / `ApplyEditsEngine` / `FileEditHost` | **复用引擎，重写 host** | 编辑语义（模糊匹配、转义回退、diff）可复用；host 负责 V29 的 path fence、journal、pre/post hash。 |
| `MCPDomainCanonicalToolDefinitions` / `MCPDomainToolCatalog` | **生成 catalog** | 32 个 canonical 定义，含 inputSchema、readOnly/destructive/idempotent hints、capability、admission class；生成 JSON 并 pin digest。 |
| `GitService` / `RepoPromptVCS` | **可选，不优先** | 依赖 `RepoPromptDomainRuntime`/`FileSystem`，体量大；只读 git 用 V29 侧 argv allowlist 更轻。 |
| `manage_worktree` / worktree 绑定 | **重写** | 状态 + git worktree 生命周期，属于 V29 workspace 域；RepoPrompt 代码复用价值低。 |
| `oracle_*` / `ask_oracle` / `context_builder` / `agent_*` / `session_admin` / `self_*` | **不复用** | 这些是 LLM/agent run，不是同步工具；复用会与 V29 provider/run authority 冲突。 |
| App UI / AppKit / app_settings | **不复用** | host/app concern。 |

**一句话：** 值得直接复用的是“文件/上下文/CodeMap/编辑算法”，不是 RepoPrompt 的 agent/oracle 编排，也不是 MCP transport。

---

## 2. V29 当前的五个缺口

| 缺口 | 现状 | 需要补什么 |
|---|---|---|
| **tool-level 合同** | `tool_call` 只有 `{call_id, key, args}`；`chat_tool_schema()` 固定为 `chat_tool_v1`；没有单工具 schema/副作用类/审批类。 | `ToolDescriptor`：name、description、input_schema、effect_class、idempotency、timeout、max_output、approval、version、schema_digest；以及模型工具名 → `(stack, tool)` 的映射。 |
| **native body** | 只有 `wasm_component` 与 V25 one-shot `process_invoke`；V25 的 **executable mode 明确 fail-closed**（`verified-fd replacement-window closure` 未实现），所以 Swift 可执行文件不能直接当 V25 进程 artifact；daemon body 在设计 §1.2 明确为非目标。 | 一个 native tool host：run-scoped sidecar 或 in-process dylib；有 start/health/call/cancel/close、deadline、崩溃/孤儿处理。也可以另开一个 V25 executable-mode 合同，但那是独立且不小的工程。 |
| **workspace 状态** | V29 没有 workspace/roots/selection/prompt schema（`v29/cordis`、`v29/runtime` 中无 workspace 状态）。 | `workspace` / `context` / `selection` / `prompt` / revision 的 PG 表与 SQL 函数；per-workspace 锁与乐观并发。 |
| **写入安全** | 没有面向普通工具调用的 approval/journal/inverse；只有 compensation 的 `operator_approvals`。 | 写前 intent、写后 post-hash、逆补丁、审批交互、崩溃对账、并发编辑冲突检测。 |
| **model 侧工具目录** | 只有 `FakeProviderGateway`；`toolset` digest 是 pin descriptor 的聚合，不是工具 schema。 | 从 catalog 生成模型工具列表；`model_call` 携带 toolset/schema digest；生产 provider gateway 接线。 |

---

## 3. 目标形态

```text
model
  └─ model_call（工具列表来自 pinned catalog）
       └─ run_delta → tool_call {key:"slot:tools:repo",
                                args:{tool:"read_file", arguments:{...}}}
            └─ NativeToolGateway (Python)
                 ├─ stateless: repo-toolhost（Swift/Rust，run-scoped）
                 │    └─ RepoPrompt canonical service
                 │         （roots/prompt/selection 由请求注入）
                 └─ stateful: V29 host tool（SQL，按 effect_id 幂等）
            └─ {status, output, usage}
                 └─ V29 settle + receipt
```

**状态分工：**

- **PostgreSQL/V29**：workspace、roots、context、selection、prompt、revision、mutation journal、approval、receipt。
- **native host**：只保留可丢弃的缓存（文件树、codemap、search index）；重启后可从 PG + 磁盘重建。
- **RepoPrompt**：不持有权威状态；不直接连 PG；不持有 provider key。

**host 形态（四选一，建议 P0 直接做 2 的 `serve` 模式；1 只作为对照；3 当前走不通，4 是以后可选的 V25 扩展）：**

1. **in-process dylib**：Swift dynamic library + `@_cdecl`，Python `ctypes` 调用。最少代码，但崩溃会带走 worker，且绕过 V25；只适合 spike。
2. **run-scoped sidecar**：私有 length-prefixed JSON/stdio；由 `NativeServiceExecutor` 按 run activation 管理；`ProviderGateway` 不拥有 child；崩溃隔离、可取消、可测试。推荐生产形态。
3. **per-call V25 one-shot**：V25 当前只支持 **script** artifact；`artifact_mode=executable` 在 `v25-process/src/profile.rs:260` 明确 fail-closed。要直接跑 Swift 可执行文件，必须新增 executable-mode 合同（verified-fd replacement-window closure），不是现成能力。
4. **扩展 V25 executable mode**：保留 V25 的审批/摘要/一次性纪律，用 per-call Swift 可执行文件；隔离最好，但工作量大于 sidecar，且要新 gate。

---

## 4. 工具合同要点

- **一个 domain 一个 stack**：`slot:tools:repo`；`args = {"tool": "<name>", "arguments": {...}}`。模型侧仍看到独立工具名；由 V29 的 model adapter 做映射。这样不改冻结的 `{call_id,key,args}` 形状。
- **备选**：一个工具一个 stack（`slot:tools:repo_read_file`），dispatch 更直接，但 slot 数量多、模型名与 slot 名耦合。P0 决定。
- **descriptor 必须 pin**：tool 列表、每个 inputSchema、effect class、版本进入 descriptor digest；`toolset` digest 覆盖它。升级 = 新 digest + 迁移说明，不允许静默漂移。
- **结果形状**：继续用冻结的 `{status, output, usage}`；native host 的富输出（content blocks、diff、codemap）在 gateway 归一化为 `output` 下的稳定 JSON。**不要**把 `state_delta` 塞进 tool result。
- **限制**：单次 output 上限（建议 256 KiB，模型侧再按 token 预算截断/分页）；`read_file` 用 `start_line/limit` 分页；超限必须显式 `truncated`，不得静默截断。
- **错误**：typed code（`path_outside_root`、`stale_revision`、`file_changed`、`timeout`、`cancelled`、`host_crashed`）；写工具不得自动重试。

---

## 5. 分阶段

| 阶段 | 内容 | 验收 | 粗估 |
|---|---|---|---|
| **P0 spike** | 在 RepoPrompt fork 内加一个 `RepoPromptToolHost` target：dump catalog；用合成 state adapter 调 `read_file`/`get_code_structure`/`apply_edits`；测冷启动、二进制大小、构建是否需要联网。**已执行**，见 [spike 报告](../reviews/v29-repoprompt-tool-spike-2026-12-29.md)。 | 三个工具在 fixture 上输出正确；catalog digest 可复现；记录构建时间/依赖；给出 dylib vs sidecar 结论。 | 2–3 天 |
| **P1 只读面** | V29 tool catalog、`NativeToolGateway`、host 协议、run-scoped 启动/关闭；五个只读工具 + fake model 端到端；path fence、输出上限、取消。 | 模型→tool_call→host→receipt→模型可见；越界/软链/超时/崩溃负例；catalog 与 host 输出 digest 一致。 | 5–7 天 |
| **P2 状态面** | workspace/context/selection/prompt schema 与 SQL 函数；`manage_selection`/`prompt` 作为 host-side 工具；revision/锁；`workspace_context` 读快照。 | 选择/提示跨调用持久；并发 revision 冲突可检；重启后状态可恢复；无第二权威。 | 4–6 天 |
| **P3 写面** | `apply_edits`、`file_actions.create/move`；写前 journal、写后 post-hash、逆补丁；审批交互；崩溃对账；并发编辑检测。 | 审批拒绝矩阵；pre-hash 冲突拒绝；crash-before/after-write 可对账；重复 effect 不二次写。 | 7–10 天 |
| **P4 git/worktree + 硬化** | 只读 git（status/diff/log）；worktree list/create/bind/remove；大文件/二进制/unicode/ignore 语料；性能预算。 | git 负例与 argv 注入负例；worktree 生命周期；p95 延迟记录。 | 4–6 天 |
| **P5 收口** | 版本 pin、离线制品、许可证/NOTICE、conformance matrix、deviation ledger、独立 review。 | 可复现构建/字节一致；文档与证据齐全；未跑项标 `not_run`。 | 5–7 天 |

**P0 实测结论（2026-12-30）：** release 52.32 MiB；spawn+ping 6.9 ms；每 run 首次 codemap 67 ms，warm 0.78 ms；warm read 0.42 ms；warm apply_edits 1.22 ms（含 journal）；RSS 22 MiB；大仓库 3 文件 codemap 首调 25.7 ms / warm 15.5 ms，27 文件目录 170 ms。`limits`/truncation/deadline 与 pre/post hash + journal 已在 scratch 实现并测试（79/79 + 58/58）。V25 executable mode 仍 fail-closed，**sidecar 优先**。

**最小可用：P0 + P1 ≈ 2 周**，得到“读文件/搜索/树/CodeMap/上下文”五件套；写工具再 2–3 周。

---

## 6. 写工具的安全模型

1. **审批**：写工具（`apply_edits`、`file_actions` 变更、worktree 变更）在 dispatch 前进入 G4 interaction；拒绝 = `responded_error`，不执行。
2. **journal**：`(effect_id, workspace_id, path, pre_sha, post_sha, inverse, state)`；写前 `prepared`，写后 `applied`；恢复时按当前 hash 对账，不重放。
3. **原子写**：同目录临时文件 + fsync + rename；保留 mode；拒绝软链逃逸；`.git` 与配置中的 deny 路径默认拒绝。
4. **逆**：`apply_edits` 由 pre/post 内容生成逆补丁；`file_actions.delete` 移到 workspace 内 trash（或 macOS Trash），不直接 unlink。
5. **并发**：per-workspace advisory lock + `pre_sha` 校验；不匹配返回 `file_changed`，不覆盖。

---

## 7. 不做 / 风险

**不做：**

- 不把 RepoPrompt 的 agent/oracle/context builder/provider 编排搬进 V29。
- 不让 RepoPrompt 持有 workspace/selection 的权威状态。
- 不让 native host 拿 PG 凭据/provider key。
- 不在 PG 事务内做文件 IO。
- 不自动重试写工具。
- 不把 long-running 工具（context builder/oracle）做成同步 tool；它们是 run。

**风险：**

- SwiftPM 首次构建需要网络/大量依赖；V29 的离线 gate 不能依赖 Swift 构建。建议 pin 预构建制品 + 独立 macOS CI 重建校验。
- macOS-only：若 V29 以后要跑 Linux，Swift host 必须替换为 Rust；这是最大的可移植性风险。
- 二进制体积/冷启动：full domain runtime 可能很大；P0 必须测量。
- 64 KiB/350 ms 的 V25 默认值不适合大文件/CodeMap；需要新 profile 或 native host 自有预算。
- V25 `artifact_mode=executable` 当前 fail-closed；不要把它当成“已经可以用”的一条路。script wrapper 启动 Swift 二进制会绕过 V25 的 artifact/exec 纪律，不建议作为生产方案。
- 许可：Apache-2.0；需要 NOTICE 与第三方 grammar 许可证。

---

## 8. 待裁决

1. **部署边界**：V29 是否接受“工具面只在 macOS 上可用”，Linux 以后走 Rust fallback？
2. **host 形态**：生产用 run-scoped sidecar，还是 in-process dylib？（建议 sidecar；P0 先用 dylib 验证。）
3. **工具映射**：一个 domain 一个 stack + `args.tool`，还是一个工具一个 stack？
4. **首批范围**：只读五件套先上，还是首版就带 `apply_edits`？
5. **状态权威**：确认 workspace/selection/prompt 全部进 V29 PG（建议是）。
