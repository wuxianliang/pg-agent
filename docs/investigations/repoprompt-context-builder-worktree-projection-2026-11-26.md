# Investigation: RepoPrompt Context Builder worktree projection failure — 2026-11-26

## Summary

结论：这不是单一 bug，也不是 Context Builder 模型参数问题，而是三段叠加故障：早期我误用 schema 不支持的 `prompt`/`worktree` 参数，导致任务文本和 worktree 路由被静默忽略并放大旧 selection/错误 discovery 的影响；随后显式 selection 中的 worktree-only 文件在 generated Oracle packaging 阶段 fail-closed；最后失败的 `manage_workspaces` add-folder 尝试极可能把 physical worktree 部分引入 primary root catalog，破坏 session-bound projection，导致后续 `mismatchedProjection` 快速失败。`typescript.mts` 作为文本字面量本身不会触发错误；`already MCP-controlled` 是 Context Builder 自己 token 冲突/泄漏，不是 ACP 会话固有冲突。

## Symptoms

已观察到的精确症状：

1. 主 `RepoPrompt` 连接在当前 ACP tab 调用 `context_builder` 报：`Context Builder is already MCP-controlled for this tab`。
2. 早期调用报：`PromptSelectedFileContentUnavailableError(paths: ["/Users/wxl/Projects/pg-agent/v25/tests/fixtures/backends/typescript.mts"])`；该文件在 session-bound worktree 中存在，但主检出对应路径不可用/不可解析。
3. 后续调用报出一整组 `PromptSelectedFileContentUnavailableError`，路径包括主检出形式的 `prompt-exports/v25-m1-b3-source-draft-20261111-01/...` 私稿文件；这些文件实际在 worktree 内。
4. 清理 selection、只保留 scaffold、并确认 `read_file` 能通过 session-bound worktree 正确读取 scaffold 后，`context_builder` 仍报：`Error: mismatchedProjection`。
5. 尝试把 worktree 作为额外 folder 加入 workspace 报：`WorkspaceRootReadinessFailure error 1`。
6. 子 agent 在正确 worktree 中按修正步骤重试，清空 selection 且 scaffold 非 0 tokens 后仍报同一个 `typescript.mts` unavailable；主会话随后移除 scaffold 中该字面路径后，后续错误变为 `mismatchedProjection`。这只是时间顺序，不证明字面路径直接触发 unavailable；详见 Root Cause。

## Initial Hypotheses

- H1：最初提示词/调用参数错误是直接根因。早期我误用 `prompt` 参数，而 schema 只接受 `instructions`；这可能导致 Context Builder 忽略任务文本并改为打包当前 tab 的已有 selection。
- H2：根因是 selection 污染。旧 selection 含有主检出无法解析的 `typescript.mts` 与 11-11 私稿路径；清理后应恢复。
- H3：根因是 session-bound worktree 与 canonical workspace root 的投影不一致。`read_file` 支持 root remapping，但 Context Builder 的 prompt packaging/discovery admission 不支持或使用了不同投影缓存，因此即使 selection 清理也产生 `mismatchedProjection`。
- H4：主连接和 CE 连接的差异只是表象；真正问题是当前 tab 已由 ACP/MCP 控制，Context Builder 不能安全复用该 tab，而子 agent tab 又继承了同样的 worktree 投影缺陷。
- H5：`typescript.mts` 字面路径出现在 scaffold 文本中会触发自动文件引用解析，因此即使未显式 selected 也会失败；如果是这样，用户最初提示词/我的 scaffold 内容对失败有直接贡献。

## Background / Prior Research

初步源码证据（主会话只读核实，后由 pair investigator 复核扩展）：

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPContextBuilderToolProvider.swift:413`：app-backed Context Builder 读取 `args["instructions"]?.stringValue ?? ""`；未发现 `prompt` 参数 schema。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/Prompt/Services/PromptSelectedFileContentRequirement.swift:5-23`：`PromptSelectedFileContentUnavailableError` 语义是 Oracle prompt 将缺少“显式 selected full/slice file contents”时 fail-closed；`:32-38` 只枚举 selection 的 `selectedPaths + slicePaths`；`:80-88` 在 preassembly 后 throw。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/MCPInvocationContext.swift:189-220`：`mismatchedProjection` 对外 errorCode 为 `workspace_authority_mismatch`，语义是 root catalog 不再匹配 loaded roots，且明确“不使用 canonical checkout 替代”。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel.swift:6748-6765`：capture frozen authority 时，若存在 binding projection，则要求 `projection.visibleLogicalRootRefs == rootCatalogSnapshot.primaryRoots`；随后还要求 `store.rootRefs(scope:.visibleWorkspace)==canonicalRoots`；任一不等即 `mismatchedProjection`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel+TabContext.swift:2128-2135`：`WorkspaceRootCatalogSnapshotError.inconsistentRootProjection` 映射为 `.mismatchedProjection`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/ViewModels/ContextBuilderAgentViewModel.swift:4751-4769`：同一 tab 已有 `mcpControlToken` 时抛 `Context Builder is already MCP-controlled for this tab`。
- 三个 OpenCode explore 探针均因 provider transport `getaddrinfo ENOTFOUND opencode.ai` 中断，未产生可信报告；不将其内容作为证据。

本地持久化/ live 状态证据（主会话只读核实）：

- `/Users/wxl/Library/Application Support/RepoPrompt CE/Workspaces/Workspace-stannum-35EB7839-89DB-498E-B76C-198E39E1C44E/workspace.json` 当前 `repoPaths` 同时包含 canonical `/Users/wxl/Projects/pg-agent` 与 physical worktree `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。这并不自动证明它就是第一次失败前状态；但它与测试要求“worktree 绝不能成为 primary root”存在潜在冲突，且与添加额外 folder 失败后的持续 `mismatchedProjection` 时间线吻合。
- 同一 `workspace.json` 的活动 compose tab `0F2E4598-0CEC-4A8A-8330-17FAC0274709`（`v25 M1 B3 registry/launcher 深规划`）当前 selection 只有 canonical logical path `/Users/wxl/Projects/pg-agent/docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md`；session-bound projection 正常应把它映射到 worktree 内文件。
- 2026-11-26 只读 `workspace_context` live probe 明确输出：scope 为 session-bound worktree，root remapping `pg-agent` → worktree `wt_e291d972...`/T140，selected files 1 个 full file；同时 token accounting 标注 `stale from bound_tab_cache; refresh pending`。
- 同一 `workspace.json` 中另有独立 tab `13108C14-AB1E-48CD-BB01-714517E1CCFD` 名为 `T140`，无 active agent/chat session，selection 为空。这说明“worktree label tab”和当前 ACP compose tab 不是同一个对象，不能把 T140 tab 的存在当作 projection 已健康的证据。

## Investigator Findings

### 结论

1. **最初把任务文本放进 `prompt` 确实是调用参数错误，但 app-backed `context_builder` 不会严格拒绝这个未知参数，也不会把它当作 instructions。** 实际行为是：`prompt` 被忽略，`instructions` 缺省为空字符串；空字符串随后转成 `nil`，于是沿用目标 tab 里已有的 Context Builder instructions 继续跑。它不是“报错”，也不是“把 `prompt` 当 instructions”。
2. **没有发现 Context Builder 会静态扫描 instructions 中的 file-like 路径并加入 selection。** instructions 只被原样嵌入 discovery user message 的 `<discover_instructions>`。`PromptSelectedFileContentUnavailableError` 的 fail-closed 对象只来自显式 selection 的 full-file paths 与 slice paths。因此，`typescript.mts` 只作为 scaffold 文本出现，本身不足以触发 unavailable error。
3. **但 instructions 可以间接造成该文件进入 selection：discovery agent 若按文本调用 `read_file` 并成功读取，Agent Mode 的 read-file auto-selection 会把实际读取的文件加入 selection。** 后续带 `response_type=question/plan/review` 的 Oracle packaging 会要求这些显式 full/slice 文件内容必须可解析可读，否则 fail-closed。这解释了“删掉 scaffold 中字面路径后症状变化”为何可能与 agent 行为相关，而不能证明存在静态路径扫描。
4. **session-bound worktree projection 是 Context Builder 明确支持的路径，不是整体不支持。** Agent Mode 调用的 `context_builder` 禁止用显式 `context_id` 替换 invoking run-scoped tab；它冻结 invoking tab/session/run，若有 hydrated worktree bindings，就通过 `AgentWorkspaceLookupContextResolver` 物化 canonical logical root → session worktree physical root 的 projection。测试里有 fully-bound 与 mixed-bound 的真实 socket 覆盖。
5. **在“单一 canonical root `/Users/wxl/Projects/pg-agent` + 单一 session-bound worktree”且 catalog 稳定、projection 完整物化的正常情况下，`MCPFrozenFileToolAuthority.capture` 的两个 `mismatchedProjection` guard 都不应该失败。** projection 的 `visibleLogicalRootRefs` 来自当时的 visible primary roots；workspace root catalog 的 `primaryRoots` 也来自同一批 configured primary roots；`.visibleWorkspace` 只包含 `.primaryWorkspace`，不包含 `.sessionWorktree`。因此，观察到的 `mismatchedProjection` 不是 session-bound worktree 机制的必然结果。
6. **若硬比较两个 guard，第一个 guard 更敏感于 projection 捕获后 logical primary catalog 的增加/卸载/替换；第二个 guard 检查当前 visible primary store roots 是否仍等于 capture 的 root catalog。** 但本次不能归因于二者之一：`mismatchedProjection` 还可能在 capture 之前由 root-catalog inconsistent projection 映射产生，或在更下游由 scoped root projection 为空产生。
7. **当前主 `RepoPrompt` 连接的只读交叉证据更指向下游 scoped projection 为空，而不是两个 capture guard 中的某一个。** 本次调查中对 `get_file_tree(type=roots)` 的只读调用返回 `Roots: 0` 并附带“root catalog no longer matches the loaded roots”，该路径在源码中当 snapshot roots 为空且 workspace 并非真正 rootless 时抛 `mismatchedProjection`。这说明当前 session-bound scope 没有可查询 root；它不证明 capture guard 1 或 guard 2 失败。
8. **`Context Builder is already MCP-controlled for this tab` 不是因为主会话本身是 ACP/MCP-controlled tab。** 该错误只看 Context Builder 自己 per-tab 的 `mcpControlToken` 是否已存在。主 Agent Mode/ACP 连接受 MCP 控制并不会自动设置这个 token。错误表示同一 tab 上有仍在运行的 Context Builder MCP run，或前一次 run 的 token 泄漏未清理。
9. **综合因果链：** 参数误用造成任务文本被忽略/沿用旧状态，是噪声和误导性贡献；旧 selection 或 discovery 后 read-file auto-selection 能解释 `typescript.mts` 的 selected-content unavailable；清理 selection 后仍存在的 `mismatchedProjection` 是独立的 workspace/worktree authority 投影问题。三类因素不能合并成单一 root cause。

### 证据（file:line）

#### A. 参数解析与未知参数行为

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPContextBuilderToolProvider.swift:347-360`：app-backed tool schema 的 properties 只有 `instructions`、`response_type`、`oracle_preset`、`context_pack_ref`、`export_response`，required 为空；没有 `prompt`。
- 同文件 `403-413`：执行入口只显式拒绝 app-backed 不允许的 `context_pack_ref`，随后 `instructions = args["instructions"]?.stringValue ?? ""`；没有任何未知参数遍历或拒绝逻辑。
- 同文件 `610-613`：调用 discovery 时传 `instructionsOverride: instructions.isEmpty ? nil : instructions`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/ViewModels/ContextBuilderAgentViewModel.swift:2164-2167`：只有 `instructionsOverride` 非 nil 才覆盖 `session.contextBuilderInstructions`；nil 表示沿用该 tab 已保存 instructions。
- `/Users/wxl/Projects/repoprompt-ce/.build/checkouts/jsonschema/Sources/JSONSchema/JSONSchema.swift:43-54`：JSONSchema object 的 `additionalProperties` 默认 nil；`579-581` 显示只有非 nil 才编码该字段。app-backed schema 未提供它，所以 schema 本身也未声明 `additionalProperties:false`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/MCPConnectionManager.swift:13940-13959`：server 只规范化 transport/control 参数并得到 cleaned payload；`15172-15185` 把 effective args 直接放入 resolved invocation。`/Users/wxl/Projects/repoprompt-ce/Sources/RepoPromptDomainRuntime/MCPDomainHost.swift:302-320`：host 最终直接 `resolved.binding(arguments)`。调查未在这条 app-backed dispatch 路径发现 JSONSchema validation。
- 对比项：`/Users/wxl/Projects/repoprompt-ce/Sources/RepoPromptMCPCore/DirectHeadlessToolAdvertisement.swift:29-41` 只有 direct-headless projection 显式设置 `additionalProperties=false` 和 instructions/context_pack_ref oneOf；这不是 app-backed 行为。

#### B. instructions、selection 与 unavailable error

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/ViewModels/ContextBuilderAgentViewModel.swift:4052-4111`：discovery user message 由 run-start/snapshot/live selection 构造 file tree，并传入 `discoverInstructions`。
- 同文件 `4152-4159`：`discoverInstructions` 仅原样包进 `<discover_instructions>`；相邻代码没有路径抽取、路径 normalization 或 selection mutation。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/Prompt/Services/PromptSelectedFileContentRequirement.swift:32-38`：required content paths 只取 `selection.selectedPaths + slicePaths`；`61-88` 对 missing/invalid/unread direct entries fail-closed 并抛 `PromptSelectedFileContentUnavailableError`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/Prompt/ViewModels/PromptViewModel+HeadlessPlan.swift:117-138`：该 guard 只在 Oracle-bound headless prompt（`oraclePromptConfiguration != nil`，即 Context Builder 的 generated response）且 includeFiles 时启用；不是 discovery instructions 的通用解析器。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPFileToolProvider.swift:670-696`：workspace `read_file` 成功且非 one-shot 时会提交 read-file auto-selection side effect。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel.swift:4487-4518`：auto-selection 对 `.agentModeRun` 适用，并把读取结果投影为 full 或 slice intent；`4538-4553` enqueue 到对应 tab context。

#### C. tab/workspace resolution 与 session-bound worktree 支持

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel.swift:4065-4080`：`resolveContextBuilderTab` 先取 explicit hint 与 existing binding；Agent Mode run 中禁止 explicit context override。
- 同文件 `4088-4107`：通过 `resolveTabContext` 解析 invoking/bound/explicit tab context，并要求 compose tab 存在。
- 同文件 `4109-4128`：`purpose == .agentModeRun` 时构造 `ContextBuilderWorkspaceContext`；非 Agent Mode 则 `workspaceContext = nil`（`4129-4131`）。
- 同文件 `4133-4165`：lookup context 优先取 workspaceContext；inactive workspace 走 canonical configured roots；否则走 `resolveFileToolLookupContext`。
- 同文件 `4200-4239`：非 Agent MCP 调用若无 explicit/bound/run-scoped context，创建 isolated blank background compose tab，并使用 `.visibleWorkspace`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/Services/ContextBuilderWorkspaceContext.swift:39-50`：Agent Mode workspace context 必须有 parent session/run/workspace 和 hydrated binding state。
- 同文件 `53-83`：无 bindings 时验证 primary roots；有 bindings 时调用 `AgentWorkspaceLookupContextResolver.requiredLookupContext`，失败则 fail-closed，不回退 canonical checkout。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/AgentMode/Services/AgentWorkspaceLookupContextResolver.swift:129-149`：required resolver 先捕获 visible roots 并复查其稳定；`172-197` 要求 binding logical roots 是 visible primary roots 且 logical/physical 不同；`217-232` 物化 projection 且要求 fully materialized 与 rootScope available。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPromptWorkspaceContext/WorkspaceRootBindingProjection.swift:960-964`：projection 的 `visibleLogicalRoots` 就是 materialization 时捕获的 visible roots。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPromptWorkspaceContext/WorkspaceFileContextStore.swift:23356-23358`：`.visibleWorkspace` 只过滤 `.primaryWorkspace`；`23377-23393` 显示 session-bound validated scope 才同时按 canonical primary roots 与 sessionWorktree physical roots 选择。

#### D. mismatchedProjection 的精确来源与更可能机制

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel.swift:6747-6762`：capture 时两个 guard：先比较 `projection.visibleLogicalRootRefs == rootCatalogSnapshot.primaryRoots`，再比较当前 `store.rootRefs(scope:.visibleWorkspace) == canonicalRoots`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/Workspaces/ViewModels/WorkspaceManagerViewModel.swift:6944-6995`：root catalog snapshot 的 `primaryRoots` 按 workspace configured root paths 与已加载 `.primaryWorkspace` roots 精确匹配生成；`6975-6979` 若数量/path 集合不一致直接 `inconsistentRootProjection`。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/ViewModels/MCPServerViewModel+TabContext.swift:2028-2038` 与 `2128-2135`：root catalog await/mapping 阶段会把 `inconsistentRootProjection` 映射为 `.mismatchedProjection`，因此该错误并非只能来自 capture 的两个 guard。
- `/Users/wxl/Projects/repoprompt-ce/Tests/RepoPromptTests/ContextBuilder/ContextBuilderMultiRootDiscoveryTests.swift:2112-2120`：测试明确要求 bound discovery projection 捕获 full logical catalog、等于 live visible roots 与 configured roots，且 worktree 绝不能成为 primary root；physical scope 只含 worktree。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPFileToolProvider.swift:510-514`：`get_file_tree(type=roots)` 若 snapshot roots 为空但 workspace 不是 genuinely rootless，抛 `mismatchedProjection`；`554-558` 对 files tree 的 `.rootProjectionEmpty` 也同样处理。
- 本次只读交叉证据：主 `RepoPrompt` MCP 连接执行 `get_file_tree(type=roots)` 返回 `Roots: 0` 与 “The workspace root catalog no longer matches the loaded roots.” 这与上述 empty scoped projection 分支吻合；它没有暴露 capture guard 的内部分支。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPromptWorkspaceContext/WorkspaceFileContextStore.swift:8297-8326`：session-bound rootScope availability 要求 canonical/physical root id、kind、path 均匹配且 `publishedSeededAuthorityIsQueryable`；所以 physical worktree root 虽存在但未 queryable/被 unload/退役，会使 scope 不可用或后续投影为空。

#### E. already MCP-controlled

- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/ViewModels/ContextBuilderAgentViewModel.swift:4751-4774`：`beginMCPControlledRun` 只检查 `session.mcpControlToken == nil`；非 nil 即抛 “Context Builder is already MCP-controlled for this tab”。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPContextBuilderToolProvider.swift:550-567`：token 在 Context Builder MCP run 即将启动前创建，并注册 cleanup 清除。
- `/Users/wxl/Projects/repoprompt-ce/Sources/RepoPrompt/Features/ContextBuilder/ViewModels/ContextBuilderAgentViewModel.swift:2500-2508`：非 completed 的 MCP run finalize 也会清 token。未见 ACP/Agent Mode 自身设置该 token 的路径。

#### F. session-bound worktree 的测试支持/缺口

- `/Users/wxl/Projects/repoprompt-ce/Tests/RepoPromptTests/ContextBuilder/ContextBuilderMultiRootDiscoveryTests.swift:1773-1800`：`testActualSocketFullyBoundDiscoveryReadsWorktree` 使用真实 socket，单一 configured primary root 完全绑定到 worktree，断言 canonical logical path 读到 worktree README 与 worktree-only file，且 search/tree 走 worktree。
- 同文件 `1804-1830`：mixed-bound 测试同时验证 bound root 读 worktree、unbound sibling 读 canonical。
- 同文件 `1870-1896`：additional primary root 会 revoke nested scope 且恢复 catalog 不恢复 authority；`1907-1930`：bound logical root unload 会 revoke；`1941-1998`：root capture 后 catalog change 会 revoke；`2012-2031`：retired worktree lifetime 应返回 `.worktreeScopeUnavailable`。
- 在 `Tests/RepoPromptTests/ContextBuilder`、`Tests/RepoPromptTests/Prompt`、`Tests/RepoPromptTests/MCP` 范围内检索，未找到覆盖“稳定 session-bound worktree + Context Builder generated Oracle response + selected-file content guard/mismatchedProjection”组合的专门测试；`mismatchedProjection` 直接命中主要是 `/Users/wxl/Projects/repoprompt-ce/Tests/RepoPromptTests/MCP/Control/BindContextFileAuthorityTests.swift:329-353` 的 canonical root mutation authority 测试。

### 排除或削弱的假设

- **排除“app-backed context_builder 严格拒绝未知 `prompt` 参数”。** 源码路径显示它会被忽略并继续。
- **排除“instructions 中 file-like 文本本身会自动加入 selection”。** instructions 只进入 prompt 文本；unavailable guard 只看显式 selection。
- **排除“session-bound worktree projection 整体不被 Context Builder 支持”。** resolver、workspace context、nested tab context 与真实 socket tests 都明确支持。
- **排除“already MCP-controlled 只是因为主会话是 MCP-controlled ACP tab”。** 该错误是 Context Builder 自有 token 冲突。
- **排除“清理 selection 后所有失败都可由 selection 污染解释”。** 受控复现仍报 `mismatchedProjection`，且该错误属于 workspace/worktree authority/catalog 层。
- **排除“系统设计上允许回退 canonical checkout”。** 多处错误文本和 resolver 均 fail-closed，明确不用 canonical checkout 替代。

### 仍未知点

1. 失败当时 live workspace 的精确 root catalog：configured primary roots、loaded primary roots、sessionWorktree roots、各 root id/kind/path/queryable 状态。当前只读 probe 只能证明后续某时刻 scoped roots 为空，不能回溯第一次失败瞬间。
2. `typescript.mts` 第一次进入 selection 的确切路径形态与来源：legacy explicit selection、read_file auto-selection、file_search auto-selection，还是手动 manage_selection。需要当时 selection revision/history 或 auto-selection diagnostics。
3. 若当时没有仍在运行的 Context Builder run，`mcpControlToken` 为何残留。正常 cleanup/finalize 都存在；需要 DEBUG startup observation、tab session state 或日志确认是否 crash/取消路径绕过清理。
4. 当前 investigation 使用 `/Users/wxl/Projects/repoprompt-ce` 本地源码作为实现证据；若生产 `RepoPrompt` 连接运行的是不同版本，需要再用对应版本核对行号。行为症状与 CE 源码高度吻合，但版本差未完全排除。
5. 仍不能将 `mismatchedProjection` 精确分配到 capture guard 1、guard 2、root-catalog inconsistent 映射，或 downstream empty projection。现有证据最强指向“物理 session worktree root 未处于可查询/可用 catalog 状态或 logical catalog 发生漂移”，而不是单一固有 guard。


## Investigation Log

### Phase 1 - 初始症状整理

**Hypothesis:** 需要先区分参数误用、selection 污染、worktree 投影缺陷。

**Findings:** 已记录上述症状；尚未做源码/日志确认。

**Evidence:** 本报告 Symptoms。

**Conclusion:** Needs more investigation。

### Phase 2 - 受控 Context Builder 复现

**Hypothesis:** 若错误由 scaffold 中的 `typescript.mts` 字面路径或旧 selection 单独造成，则在 selection 只含本调查报告、instructions 不提该文件时，Context Builder 应能启动。

**Findings:** 2026-11-26 受控调用使用正确参数名 `instructions`、`response_type=question`，selection 只含本报告且已刷新为非 0 tokens；仍立即返回 `Error: mismatchedProjection`。未进入 discovery/provider 阶段，未生成 chat/export。

**Evidence:** RepoPromptCE MCP 返回 `Error: mismatchedProjection`；selection 当时仅 `docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md`（831 tokens）。

**Conclusion:** H2（仅是旧 selection/文件名触发）被削弱；H3（session-bound worktree 投影层缺陷）增强。仍需源码确认 mismatchedProjection 的精确比较对象。

### Phase 4 - 精确时间线与调用参数重建

**Hypothesis:** 需要判断参数误用、selection 污染、workspace root mutation 三者的先后和因果关系，而不能只靠症状排列。

**Findings:**

1. Devin CLI `sessions.db` 的 `tool_call_state` 证实：最早多次 `context_builder` 调用的 `rawInput` keys 是 `export_response/prompt/response_type/worktree`，**没有 `instructions`**；`response_type=plan`、`worktree=T140`、长任务文本都放在 schema 不支持的 `prompt` 中。也就是说不仅 `prompt` 被忽略，`worktree=T140` 也被忽略。
2. 同一数据库显示后续正确调用改为 `instructions/response_type[/export_response]`。正确参数后的首轮 CE 调用仍报 physical worktree `prompt-exports/...` unavailable；再之后的正确调用才报 `mismatchedProjection`。
3. Devin CLI 日志时间戳证实早期 `PromptSelectedFileContentUnavailableError` 不是启动前失败：`RepoPrompt` 三次调用分别约 12min08s、7min51s、8min49s 后才返回错误；explicit bind 后的 CE 调用约 16min03s 后返回 physical draft unavailable。相反，`mismatchedProjection` 调用在约 0.1s 内返回。这推翻了我早前“unavailable 也发生在 discovery 开始前”的表述；准确说法是 unavailable 至少发生在 discovery/上下文收集之后的 Oracle packaging fail-closed 阶段，而 `mismatchedProjection` 是 admission/projection 阶段的快速失败。
4. 精确顺序是：正确 bind 后 CE `context_builder` 04:59:04 启动、05:15:07 报 physical draft unavailable；05:15:51 `manage_workspaces` 尝试添加 worktree folder 返回 `WorkspaceRootReadinessFailure`；05:18:30 起 `context_builder` 在约 0.1s 内报 `mismatchedProjection`。因此“添加 folder 失败/部分 root mutation”先于首次 observed `mismatchedProjection`，不是之后。
5. 当前 persisted `workspace.json` 的 `repoPaths` 同时含 canonical 与 physical worktree；测试合同明确 worktree 不应成为 primary root。由于 add-folder 返回失败，不能断言 mutation 已完整提交；但当前持久态与“部分应用/陈旧 root catalog”高度吻合。

**Evidence:** Devin CLI `sessions.db` `tool_call_state` rows 601/609/611/613/619（错误 `prompt+worktree`），622/626/629/634/639/695（正确 `instructions` 序列）；`devin_20261126-095947_24008.log:1731/1826/2155/2211/2246/2305`；`devin_20261126-125833_4921.log:197/324/433/530/1409`；history MESSAGE 72/74/82；`workspace.json` `repoPaths`。

**Conclusion:** H1 被精确化：参数误用是真实且可证的早期放大/误导因素，但不是后期 `mismatchedProjection` 的直接根因。H2 解释 unavailable 的一类直接 trigger，但不能解释后期 mismatch。H3 增强为两层：session-bound projection 本身受支持，但 workspace root catalog/physical worktree 状态在 add-folder 失败后进入不一致或不可查询状态，造成后续快速 fail-closed。

### Phase 5 - Oracle 综合裁决

**Hypothesis:** 在源码、调用参数、持久化 workspace 状态和精确时间线齐备后，可以区分直接根因、放大因素和未证假设。

**Findings:** Oracle 两轮综合后确认：上一轮按症状编号推断 mismatch 早于 add-folder 是错误的；时间戳证明 add-folder 在先。最终裁决认为：`prompt` 误用对 early unavailable 是放大因素但因果偏弱；add-folder mutation 对后期 mismatch 因果较强但仍属高度可疑而非完全证明。

**Evidence:** Oracle chat `untitled-chat-6232F5`；输入证据为本报告 Phase 4 与 Investigator Findings。

**Conclusion:** 见下方 Root Cause。

## Root Cause

### 总结论

`context_builder` 反复失败不是 B3 计划内容、用户新设置的 Context Builder 模型、或 discovery 模型本身导致的。它是三层独立但相互放大的上下文/工作区状态故障。

### 1. 早期不可用文件错误：参数误用 + 显式 selection 内容缺失

【已证】最初调用把长任务文本放在 `prompt`，并附加 `worktree=T140`；app-backed `context_builder` schema 只定义 `instructions/response_type/oracle_preset/context_pack_ref/export_response` 等键，不支持这两个键；其中 `context_pack_ref` 仅属 direct-headless adapter，app-backed 会显式拒绝。源码 `MCPContextBuilderToolProvider.swift:413` 只读取 `args["instructions"]?.stringValue ?? ""`，`:610-613` 空 instructions 转为 nil；`ContextBuilderAgentViewModel.swift:2164-2167` nil 时沿用目标 tab 已保存 instructions。app-backed 路径未发现 strict unknown-argument validation，因此错误调用没有立即报错。

【已证】`PromptSelectedFileContentUnavailableError` 不是“看到文本里有文件路径”就触发。`PromptSelectedFileContentRequirement.swift:32-38` 只收集显式 selection 的 `selectedPaths + slicePaths`，`:61-88` 在 Oracle packaging preassembly 后 fail-closed。`ContextBuilderAgentViewModel.swift:4152-4159` 仅把 instructions 原样包进 `<discover_instructions>`，没有静态路径抽取。因而 scaffold 文本中的 `typescript.mts` 字面量本身不足以触发错误。

【已证/精确化】早期 unavailable 不是 admission 前失败。Devin 日志显示这些调用运行约 8–16 分钟后才失败；这符合 discovery/上下文收集已经发生、随后在 generated Oracle response packaging 时发现显式 selection 内容缺失的路径。`read_file` 成功后可能通过 Agent Mode auto-selection 把文件加入 selection（`MCPFileToolProvider.swift:670-696`、`MCPServerViewModel.swift:4487-4553`），所以 instructions 可以间接影响 selection，但不是静态注入。

【贡献判断】`prompt`/`worktree` 参数误用是真实、直接的我方调用错误，并且会放大错误：任务文本没有作为 instructions 生效，worktree 路由提示也没有生效，discovery 沿用错误/陈旧上下文运行。但它不是唯一根因，因为后续使用正确 `instructions` 后仍出现 physical draft unavailable。early unavailable 的直接 fail-closed 条件是显式 selection 中含当前 lookup/projection 无法解析或读取的 worktree-only 文件；为什么这些文件在当次 packaging lookup 中不可解析，仍依赖当时 root/projection 状态，无法完全回溯。

### 2. `already MCP-controlled`：Context Builder token 冲突/泄漏

【已证】`ContextBuilderAgentViewModel.swift:4751-4774` 只检查同一 Context Builder session 的 `mcpControlToken`；非 nil 才抛该错误。`MCPContextBuilderToolProvider.swift:550-567` 和 `ContextBuilderAgentViewModel.swift:2500-2508` 都有清理路径，调查未发现 ACP/Agent Mode 自身设置该 token。因此它不是“主会话本身是 ACP/MCP-controlled”的必然结果，而是前次 Context Builder run 并发、取消或失败路径造成 token 冲突/泄漏。精确残留路径未证。

### 3. 后期 `mismatchedProjection`：add-folder 后 workspace/worktree catalog 投影损坏

【已证】session-bound worktree projection 并非整体不支持。`ContextBuilderWorkspaceContext.swift:53-83`、`AgentWorkspaceLookupContextResolver.swift:129-232` 和真实 socket 测试（`ContextBuilderMultiRootDiscoveryTests.swift:1773-1830`）明确支持 bound root 读 worktree。

【已证】`mismatchedProjection` 是 fail-closed authority/catalog 错误，不允许回退 canonical checkout。`MCPServerViewModel.swift:6748-6765` 在 capture 时比较 projection visible logical roots、root catalog primary roots 和 live visible roots；`MCPServerViewModel+TabContext.swift:2128-2135` 也会把 `inconsistentRootProjection` 映射成该错误。

【强相关但未完全证明】精确时间线是：bind 后 CE `context_builder` 04:59:04 启动并运行约 16 分钟，05:15:07 报 physical draft unavailable；05:15:51 `manage_workspaces` add folder 返回 `WorkspaceRootReadinessFailure`；05:18:30 起同类 `context_builder` 约 0.1s 内报 `mismatchedProjection`。当前 persisted `workspace.json` 的 `repoPaths` 同时包含 canonical `/Users/wxl/Projects/pg-agent` 与 physical session worktree，而测试合同明确 worktree 不能成为 primary root，且新增 primary root 会 revoke nested scope。live probe 后续出现 scoped roots 为空的 mismatch 分支。最可信解释是 add-folder 失败并非完全无副作用：它至少留下了 configured root/catalog 与 session-bound projection 的不一致，或触发 root revocation 后 authority 未恢复。

【边界】这仍是“高度可疑的最强因果链”，不是百分百证明：没有拿到 add-folder mutation 的事务日志、首次 mismatch 瞬间 root id/kind/queryable 状态，也没有错误分支标识。不能把当前 `workspace.json` 状态单独当作失败瞬间状态。

### 与最初提示词/参数的关系

- **有关系，但不是全部根因。** `prompt` 与 `worktree` 都是错误参数；它们被静默忽略，是我方调用错误，直接解释了为什么最初任务文本和 T140 路由提示没有按预期生效。
- **对 early unavailable：放大因素。**它让 Context Builder 沿用错误/陈旧上下文并长时间 discovery，增加旧 selection/auto-selection 污染影响；但正确 instructions 后仍出现 unavailable，所以不是充分根因。
- **对后期 mismatch：基本无关。**`mismatchedProjection` 在正确参数、最小 selection 的受控复现中仍 0.1s 失败，时间线上紧跟 add-folder 失败，属于 workspace authority/catalog 层。
- **scaffold 中 `typescript.mts` 字面路径：不是直接触发器。**它不会被静态扫描；只有 discovery 实际 `read_file` 并 auto-select 后才可能间接参与 unavailable。

## Recommendations

1. **不要再把 physical session worktree 作为普通 folder 加入 workspace。**这违反 Context Builder bound-projection 测试不变量，并可能 revoke nested authority。
2. **先修复 workspace 状态再重试：**经用户确认并备份 `workspace.json` 后，通过 RepoPrompt UI 从 stannum workspace 移除 physical worktree folder，或新建只含 canonical root 的干净 workspace；不要在 app 运行时手改 JSON。随后重启/刷新 RepoPrompt，使 root catalog 与 loaded roots 一致。
3. **用新的 Agent session/tab 重新建立 worktree binding。**测试表明 catalog 恢复不必然恢复已 revoke authority；不要继续在同一受污染 tab 上重试。若 `mcpControlToken` 仍残留，换新 tab 或重启 app。
4. **调用前做 roots 预检：**`get_file_tree(type="roots")` 必须返回非 0；`read_file` 必须能读取一个 logical canonical path（例如 scaffold/investigation report）且 selection token 非 stale/0，再调用 `context_builder`。
5. **严格使用 schema：**只传 `instructions`、`response_type`、`export_response` 等已声明键；不要传 `prompt` 或 `worktree`。worktree 路由应通过 agent/session binding 或 `bind_context`/agent_run 机制，而不是 Context Builder 参数。
6. **保持初始 selection 最小并使用 logical/relative paths。**不要手工加入 physical worktree absolute paths；对 `prompt-exports` 等 ignored/private evidence，先确认能 materialize/read，再让 generated response 依赖它。
7. **上游修复建议：**app-backed MCP dispatch 应 strict reject unknown arguments；`manage_workspaces` add-folder 应事务化/失败回滚；`mismatchedProjection` 应暴露具体分支和 root id/kind/path；`mcpControlToken` 清理应覆盖取消/异常路径；增加“session-bound worktree + Context Builder generated response + explicit ignored file selection + failed add-folder rollback”回归测试。

## Preventive Measures

- 对关键 MCP 工具调用前读取 schema，并把 schema 证据写入操作日志；不要凭记忆使用 `prompt`/`worktree`。
- 对长运行工具记录启动/结束时间和错误类型，区分 admission failure、discovery failure、packaging failure、provider failure。
- 任何 workspace root mutation 前先导出/备份 workspace 状态；失败后把 mutation 当作可能部分生效，先验证 root catalog，不要继续重试。
- 在 session-bound worktree 中始终用 logical canonical paths 对上层上下文操作；physical paths 只用于本地 shell 验证，不进 selection。
- 报告错误时避免过度断言“discovery 未开始”；必须用时间戳和工具阶段验证。

