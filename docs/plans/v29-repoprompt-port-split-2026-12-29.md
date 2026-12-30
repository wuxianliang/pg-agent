# V29 × RepoPrompt：代码复用与“工具 / 插件”划分提案

**日期：** 2026-12-29
**状态：** 设计提案，不是实施计划、不是 Gate、不改生产代码。
**对象：** `~/Projects/repoprompt-ce`（Swift/macOS，Apache-2.0，约 191k LOC MCP/domain 栈）。
**目标：** 尽量复用 RepoPrompt 代码，把它接进 V29；明确哪些是 Cordis 插件、哪些是工具、哪些必须是 run。

---

## 0. 结论摘要

1. **不能把 RepoPrompt 直接编译成 V29 plugin body。** V29 body 只有两种：`wasm_component`（纯计算、G5/G9）和 `process_invoke`（V25 一次性脚本进程）。RepoPrompt 是长期运行的 Swift/macOS 应用，带索引、selection、agent session、oracle chat 和 provider IO；两者不匹配。
2. **工具 / 插件 / run 三分：**
   - **插件** = 有生命周期、跨调用状态、提供 tool stack 的域（workspace、edit、vcs、oracle、agent）。
   - **工具** = 单次 `tool_call`，有 schema、副作用类、审批、幂等/回执；一个插件可以提供一个 tool stack 下的多个工具。
   - **run** = 长时间、可取消/steer/respond 的 agent/oracle/context builder；不是 tool_call。
3. **最大复用路径** = RepoPrompt 作为**外部工具后端**（headless MCP/CLI），V29 加一层薄代理插件；工具是 V29 工具，RepoPrompt 本身**不是** Cordis 插件（没有 install/pin/dispose）。
4. **要真正的 Cordis 插件**，必须先给 V29/V25 增加**长驻 process body（daemon）**；当前 V25 只有 one-shot，executable mode 还不支持。
5. **不要复用 RepoPrompt 的 agent/oracle/provider 编排**：V29 的 provider/run 权威会与它冲突；复用它的文件/搜索/CodeMap/编辑/VCS/工具 schema 即可。

---

## 1. V29 合同（决定划分的硬约束）

- Cordis plugin manifest：`identity/version/scope/requires/provides/priority` + `body` + `contracts/capabilities/budget/policy`。
- `provides[].key = 'slot:<phase>:<stack>'`；v1 只 live 注册 `slot:model:*` 与 `slot:tools:*`。
- `slot:tools:<stack>` 是**工具栈**，不是单个工具；`tool_call` 带工具名/参数，路由到提供该 stack 的 provider fiber。
- body 只有 `wasm_component`（G5，zero-import、同步、≤64 KiB）与 `process_invoke`（V25，one-shot、script mode）。
- `tool_call` 是 effect：有 budget、approval、attempt/fence、receipt、ToolResultRecord；失败/unknown 不得伪 success。
- agent/oracle/context builder 这类长任务走 **G4 run 六动词**（start/poll/wait/cancel/steer/respond），不是同步 tool。
- V25 process 的 child env 禁止 PG/DEEPSEEK/provider key；provider/network 只能走 V29 的 provider gateway 或 G7-X，不在 process child 里直连。

---

## 2. 划分规则（可直接当 checklist）

| 问题 | 归属 |
|---|---|
| 跨调用保存状态（workspace、selection、index、chat、session、worktree lock）？ | **插件** |
| 单次调用、无跨调用状态、可用 descriptor 描述？ | **工具** |
| 会 spawn/continue 一个 agent 或 LLM 对话，需要 cancel/steer/respond？ | **run**，不是工具 |
| 写文件/删文件/改 selection？ | **工具** + 审批 + inverse；由 domain 插件提供 |
| 只读文件/搜索/树/CodeMap？ | **工具**；由 domain 插件提供，可缓存 |
| 只是传输层（MCP/HTTP/CLI/stdio）？ | **adapter**，不是插件/工具 |
| UI/window/app 设置？ | host/app concern；最多薄工具，不做 domain 插件 |
| 一个工具一个插件？ | **不要**；一个域一个插件/一个 tool stack |

---

## 3. RepoPrompt 域 → V29 划分

| RepoPrompt 域 | V29 归属 | tool stack / run | 说明 |
|---|---|---|---|
| workspace / context / selection / file tree / read / search / CodeMap | **插件** `repoprompt.workspace` | `slot:tools:repo_read` | 有索引/缓存/selection 状态；read-only 工具从这里出 |
| apply_edits / file_actions | **插件** `repoprompt.edit` | `slot:tools:repo_write` | 需要 approval、inverse/undo、写前校验 |
| git / manage_worktree | **插件** `repoprompt.vcs` | `slot:tools:repo_vcs` | repo 锁、worktree 状态；读工具 + 管理工具 |
| app_settings / prompt / bind_context / manage_workspaces | **插件** `repoprompt.settings`（薄） | `slot:tools:repo_admin` | 读多写少；写操作要审批 |
| oracle / context_builder / oracle_chat_log | **run/provider** | G4 run + provider gateway | 长任务、provider IO、可取消；不是同步工具 |
| agent_explore / agent_run / agent_session_link / overseer / self_* | **run/control** | G4 run 六动词 | `agent.spawn` 明确不能作为 tool 名；会话控制走 run/control |
| MCP server / CLI | **adapter** | — | 传输层；V29 可作为 MCP client 或自己的 MCP front-end |

**工具清单（建议按副作用拆，不按 RepoPrompt 原名拆）：**

- 只读：`repo.read_file`、`repo.file_search`、`repo.get_file_tree`、`repo.get_code_structure`、`repo.workspace_context`、`repo.manage_selection.get`、`repo.git.read`、`repo.history`、`repo.oracle_chat_log`、`repo.app_settings.get`、`repo.agent_manage.list`。
- 写入：`repo.apply_edits`、`repo.file_actions`、`repo.manage_selection.set`、`repo.prompt.set`、`repo.manage_workspaces.write`、`repo.manage_worktree`、`repo.app_settings.set`、`repo.bind_context.bind`。
- 不进工具：`context_builder`、`ask_oracle`、`oracle_send`、`agent_explore`、`agent_run`、`agent_session_link`、`become_overseer`、`self_compact`、`self_configure_wake`、`share_thoughts`、`set_status`、`wait_for_next_user_instruction`、`ask_user`。

---

## 4. 代码复用映射

| RepoPrompt 模块 | V29 复用方式 | 复用度 |
|---|---|---|
| `MCPDomainCanonicalToolDefinitions` | 直接生成 V29 工具 descriptor/schema（JSON Schema） | 高，低风险 |
| `RepoPromptFileSystem` / `RepoPromptCodeMapCore` | Swift 进程工具（read/search/tree/codemap） | 高 |
| `RepoPromptDomainRuntime/ApplyEdits`、`Diffing` | Swift 进程工具（apply_edits 校验/应用） | 高 |
| `RepoPromptVCS` | Swift 进程工具（git） | 高 |
| `RepoPromptDomainRuntime` workspace/selection/session 状态 | 外部服务状态，或 V29 插件状态（需移植） | 中 |
| `RepoPromptAgentRuntime` / providers / oracle | **不复用**；V29 run + provider gateway 重做 | 低/不做 |
| `RepoPromptMCP` / `MCPServer` | MCP adapter / V29 MCP front-end | 中 |
| `RepoPrompt` app UI | 不复用 | 0 |

**结论：** “尽量重用代码”应聚焦 **tool schema + 文件/搜索/CodeMap/编辑/VCS**；agent/oracle/provider 不复用，避免双 agent authority。

---

## 5. 三种接入形态

### A. 外部工具后端（推荐先做，复用最大）

- RepoPrompt 以 headless MCP/CLI 运行，保持在 V29 之外。
- V29 侧一个薄 `repoprompt` 代理插件（V25 script mode 的 Python adapter），每次 `tool_call` 调 RepoPrompt 一次。
- 优点：RepoPrompt 代码几乎不改；工具/审批/回执在 V29。
- 缺点：RepoPrompt **不是 Cordis 插件**（无 install/pin/dispose）；外部状态不受 V29 生命周期控制；V25 每次 one-shot；provider/oracle 不走这条路。

### B. 真正的 Cordis 插件（需要新 Gate）

- 给 V25/V29 增加**长驻 process body（daemon）**：install/activate 启动，dispose 停止，restart/unknown/debt 有合同。
- RepoPrompt 作为被管理的 daemon，插件提供 tool stack；工具调用走本地 RPC。
- 优点：真正的 lifecycle/pin/teardown；复用 Swift 核心。
- 缺点：当前不支持；需要新 gate（process daemon + supervision + recovery），工作量大于 A。

### C. 移植纯逻辑到 wasm（复用最小）

- 把 CodeMap 解析、搜索索引、diff 计算等纯算法移植到 Rust/C17 wasm；文件 IO 走 process/query；状态进 Postgres/Cordis。
- 优点：可进 G5/G9 纯 profile；低延迟。
- 缺点：不是“重用 Swift 代码”；只适合热点纯函数。

---

## 6. 分阶段建议

| 阶段 | 内容 | 验收 |
|---|---|---|
| P0 | 从 RepoPrompt canonical definitions 生成 V29 工具清单/JSON Schema；按 read/write/run 分类 | 清单与 RepoPrompt 工具一一对应；无遗漏 |
| P1 | 外部后端 + read-only 代理插件（`repo_read` stack） | 一个 read_file/file_search 端到端；V29 tool_call + receipt；RepoPrompt 不改 |
| P2 | 写工具 + 审批 + inverse（apply_edits/file_actions） | 失败可逆；审批/拒绝矩阵；不伪 success |
| P3 | V25 daemon 评估（若必须真插件） | 新 gate 的 lifecycle/restart/unknown 矩阵 |
| P4 | 可选 wasm 化纯函数（CodeMap/search） | 只做热点；不替代 P1/P2 |

---

## 7. 待裁决

1. RepoPrompt 是**外部服务**还是**V29 管理的 daemon**？（决定 A vs B）
2. oracle/agent 是否必须复用 RepoPrompt？若是，会与 V29 provider/run 权威冲突；建议不复用。
3. workspace/selection 状态的权威在 RepoPrompt 还是 Cordis？双权威会破坏 pin/dispose。
4. RepoPrompt 的 approval/admission class 如何映射到 V29 的 tool class（`file_read`/`file_write`/`git_read`/`worktree_manage`）？
5. MCP 作为 V29 的 front-end 还是 RepoPrompt 的 transport？两者只能选一个权威。
6. V25 process 的 no-sandbox 与 provider-key 禁止，是否接受 RepoPrompt 进程只做本地文件/VCS，不做 LLM？

---

## 8. 非目标

- 不把 RepoPrompt 的 AppKit/UI 搬进 V29。
- 不在 V29 里复制第二套 agent/oracle authority。
- 不把长期运行的 Swift 应用硬塞进 G5 wasm。
- 不在本提案里改 V25/V29 生产代码或开新 Gate。
