# V29 原生 RepoPrompt 工具面开发计划（非 MCP）

**日期：** 2026-12-29
**状态：** 历史设计草案；当前派工以 [§9 G10 首版](#9-f73faab2-修订g10暂名首版派工) 为准。下文 P0–P5 保留原提案和测量背景，不是 Gate 或生产验收。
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
       └─ run_delta → tool_call {key:"slot:tools:repo_read_file",
                                args:{tool:"read_file", arguments:{...}}}
            └─ NativeToolGateway (Python)（两个工具使用各自独立 slot）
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

- **首版选定一个工具一个 stack**：`read_file → slot:tools:repo_read_file`，`get_code_structure → slot:tools:repo_get_code_structure`；`args = {"tool": "<name>", "arguments": {...}}`。模型侧仍看到独立工具名，由 V29 model adapter 映射。现有 `SqlCordisDriverPort` 要求同一模型结果中的 `tool_calls[].key` 唯一，若两项工具共用 `slot:tools:repo`，真模型并行返回两工具会产生重复 key 并被 `invalid_request` 拒绝。一个 Cordis native plugin 可以提供两个 contribution，不为每工具新建插件或管理面。
- **历史备选**：一个 domain 一个 stack（`slot:tools:repo`）只适用于每个模型结果至多一个该 domain 工具的受控串行路径；首版允许模型自然选择分轮或并行工具，因此不采用。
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

## 9. f73faab2 修订：G10（暂名）首版派工

以[共同合同](../designs/v29-g8-g10-common-contract.md)与[Provider Registry §9](v29-provider-plane-2026-12-30.md#9-oracle-评审2026-12-30)收敛历史候选。用户确认 **macOS 真实 Swift** 资格；其他平台替身只证明协议。取 RepoPrompt transport-neutral `readFile` / `inspectCodeStructure`、CodeMap 与生成 schema；不引入完整 MCP 服务、外部薄代理、通用 V25 daemon、dylib 或 Swift WASI。**P0 是报告过的 scratch spike，不是 N0 已通过**。N0–N3 只定义 `host_owned`、run scope、固定两个只读工具；不恢复 live workspace/selection/prompt 状态，可信 fixture roots 从 V29 受控配置取得并入 run 绑定。没有直接写 live 仓库或启动真实 provider。

### 9.1 设计决议

1. **Body、角色、工具目录。** `NativeServiceBodyV1` 声明 `native_service`、script mode 不可替代；签入 artifact identity、platform/signer、protocol、scope 与有界资源政策。它提供两个 tool contributions：`read_file → slot:tools:repo_read_file`、`get_code_structure → slot:tools:repo_get_code_structure`，模型工具名映射到对应 key 与 `args={tool,arguments}`；这是现有 G4 `tool_calls[].key` 唯一性所要求的形状，不能把两项工具压回同一个 stack 后靠分轮提示规避；请求/结果沿用冻结 `{call_id,key,args}` / `{status,output,usage}`。Cordis install/pin/attempt/receipt 仍唯一。现树 `install_payload_valid`、delta shape 对 artifact kind 是闭集，step 23 亦有限定；实现须先穷举 gate/SQL/contracts、additive successor 窄写、证明其他 kind/入口原语义不变；不能用 `wasm_component`/`process_invoke` 别名伪装、手工塞表或用 runtime 改 pin。加独立 qualification policy，默认关闭。模型 provider 只是另一个 contribution 角色，不要求也用 `native_service`。
2. **三份目录身份。** `source_catalog_digest` 描述生成来源全量（不是准入）；`implemented_catalog_digest` 钉本制品实际协议/工具/规范 schema；`effective_catalog_digest` 钉 run 经策略筛选的两个只读 schema、工具名映射、预算/副作用类。handshake 验 artifact/protocol/implemented digest，V29 独立重算 effective digest 并与 pin 核对，pin 单调不改。declared contribution ≠ active binding ≠ readiness：install 的声明先支撑 run pin，lazy 场景可向模型提供该 pin 的 effective schema，但实际派发必须等启动成功并发布 active/ready。ready 不是新的 pin；generation 失败只撤销可用性，不改历史 catalog/pin，也不自动把模型重新路由给另一工具。工具结果按现有 Cordis receipt 记录；pin/artifact/catalog/generation 等证据由绑定在同一 dispatch/receipt 的受控关联读出，不随意向冻结的 result envelope 加字段。
3. **协议与边界。** 资格协议 `repoprompt-tool-framed-json@1`：stdio，4 字节 big-endian 长度前缀 + exact UTF-8 JSON；stdout 只承载帧，stderr 有界且脱敏；先检查长度后分配；handshake 先于调用。Host 从当前绑定构造 `request_id`，响应必须回送关联身份并由 host 核对，不听任 child 自报 generation；拒绝异常编码、未知字段、重复/晚到响应、短帧、超限和版本不合。该协议有意不同于 spike 的 line-JSON，不能直接拿原 binary 当生产实现。首版每 generation 串行、一条在飞；请求 ≤64 KiB、输出较小者（descriptor/模型预算，硬上限 256 KiB）、调用 ≤30 s；读文件分页/明确 `truncated` 且保持合法 UTF-8/JSON；server wall-time 限制不靠 Swift 自报。网络禁止需可验证宿主约束而非 manifest flag；macOS 真实制品须验证受保护不可变 staging、签名/摘要、FD/env allowlist、只读 fixture roots、symlink/重命名竞态、无 shell/PATH 解析、无 PG/provider key、无任意子进程/网络。若窄读 API无法证明不越出根，或平台隔离负例失败，只停留协议替身，不宣称 macOS 真 Swift 联验或同 UID 安全。
4. **RuntimeBindingV1。** Cordis activation 的受控扩展，保存 `activation_id, run_id, pinned_descriptor_digest, artifact_digest, implemented_catalog_digest, effective_catalog_digest, owner_epoch, generation_id, state, cleanup_status`（process handle 是 executor 局部，PID 单独不是身份证明）。状态：`starting → ready → revoked → released`；崩溃/超时置非 ready，cleanup 为 pending/unknown/confirmed；首版无自动 restart，即使读工具也不重发未知 attempt，不重用旧 generation。保留启动预约先提交，事务外 spawn/handshake；CAS 发布 ready 必重验 activation active、owner epoch/代际、pin 不变、未 dispose；慢启动输掉就关 child，不重注册。注册/撤销属于 Cordis contribution lifecycle effect，ready 只是可用性事实而非第二 registry。
5. **派发、结算、回收。** ToolGateway 在短事务下以同一 run pin/claim/ready 发布 dispatch 关联 `(activation_id, owner_epoch, generation_id, effect_id, attempt_fence)`；短事务提交后再向 child 写。已保留发送资格后遇进程/worker 崩溃或 ACK 丢失，旧身份只能重读同一 dispatch/receipt；没有可信的明确未发送证据则进入 unknown，不重复写 socket。只有已提交或精确重读的 Cordis 结算允许 worker 继续，不能因为 executor 回包就继续。向进程发送前重新检 owner admission，dispose 与 dispatch admission 在同一 binding 上线性化：dispose 先赢，不发送；已获资格的在飞交 drain；本地写入队列与 revoke 要有受控 executor fence，远端 revoke 不得假称追回已发送。恢复只能重读相同身份事实。成功 settle 重验已提交关联和未被撤销的当前身份；dispose 与 settle 两顺序中，先提交的合法 receipt 不篡改；先 revoke 的未结算响应只能走审计/recovery，不能生成成功。确证未发送才报拒绝/known-not-sent；发送后无有效结果是 `send_uncertain`/unknown，不造结果；已收到可验证拒绝才是 typed error。`begin_dispose` 提交后立刻不接新调用，再 drain、close/受限 kill、reap，确认 release 后 `finalize_dispose`；超时或孤儿无法确认保持 `cleanup_pending/unknown` 与既有 debt/reconcile 可见，不把 G4 terminal 或 child `close` 等同完成。`ProviderGateway` 不持子进程。解析失配、crash、late reply 都无二次 settle。

### 9.2 D0：接缝先行的可审差量（N1 实施前）

**目的与写集。** 由 N1 owner 先在本计划追加 exact 函数/约束/角色/事务清单，核对 [Cordis guarded inventory](../../v29/cordis/guarded_ddl_manifest.json)、[核心 SQL](../../v29/cordis/schema_v2.sql) 和 [projection 12](../../v29/cordis/schema_v3_projection.sql)。D0 只写设计与候选测试向量，和 N0 并行，不编辑 frozen SQL、guard manifest 或实施代码。以下为拟议入口，实际命名/锁序随 D0 的可行性证明收敛；若有旁路或必须改历史字节，停止 N1/N3，不拿手改 fixture 兜底。

| 接缝 | 拟议差量与绕过防线 |
|---|---|
| install/pin | `install_native_v1` 作为 Cordis CommandPort 的受限新命令，同一 install/effect/contribution/pin 记录与唯一 writer。逐一对表 `installs_artifact_kind_closed`、`manifest_shape_valid`、`install_payload_valid`、`install_delta` 与 adaptations/step 23；typed body 由受控 canonical descriptor 绑定现有 install identity，不伪造 Wasm/V25 attestation。仅 loader policy 可装、角色不能直接 INSERT。从每个工具的专属 slot 拿真实 run pin，binding 绑定实际派发的 pin；绑定唯一键设计为 `(run_id, pin_id)`，其 `activation_id` 是 run-owned native activation 身份，引用既有 episode/fiber 而不把整个 episode 当 run；同 episode 两个 run 不共享 child。 |
| 生命周期 | `native_binding_begin` / `native_binding_publish_ready` / `native_binding_revoke` / `native_binding_confirm_release` 在 Cordis 同一 activation 边界内；撤销 run 级 binding 可在 live pin 时进行，不用普通 install `dispose_plan` 当强制杀进程命令。显式 dispose、正常 run 结束和 owner 丢失都必须进入同一撤销/回收流；全安装的物理 dispose 仍等现有 pin/effect 与回收证据，保持原 preflight/debt；run pin 已释放后仅允许从历史 binding 找到原 child 做回收，绝不恢复调用；不以 `host_io` 注册永久阻塞原 dispose 的进程 effect。若未知清理，完成逻辑撤销但不得 finalize。 |
| effect / settle | `native_effect_bind` 记录已有 tool effect 的 dispatch 关联；`native_effect_settle` 仅对受控 host 执行连接开放，重验并锁 binding/attempt，把确切 outcome digest 绑定到仅在该事务有效的一次许可，再委托现有 `advance` 写 receipt。选用 additive effects settle guard 拦截 native-pin outcome：没有同事务许可或绑定/代际/摘要错，旧 `advance` / `advance_v2` 直调、projection 和批量路径一样拒绝；不接受 `SET LOCAL` 自报 flag、不让未绑定的 native effect 绕过分类。普通关停/失败/unknown 也需明确权威路径，避免守卫把旧 closeout 全拦。D0 必须列出全部 outcome/receipt 写路径和锁顺序（含 legacy 调用不会因先拿 effect 锁再等 binding 而死锁），保证直接重放和 fence 过期都不能产生二份成功；若触发器无法覆盖全部路径，改为受控入口/ACL 收敛，不准只新增可选 wrapper。 |

D0 退出只查现有 SQL/ACL 静态 inventory、在本计划写清拟建角色/锁矩阵（`test_native_service_registry.py` 的实现与运行属于 N1，不是 D0 前置）：合法 loader ＋绑定 host 可从 install 到 pin 到同一 receipt；未授权 runtime/loader/PUBLIC、已撤销/错误 generation、试走旧 `advance(_v2)`、late publish、进程未收殓的 finalize 均明确失败、旁路零新事实。端口、安全和锁定证据在后续 N1/N3 真实验证前保留 `not_run`。此处是主设计原“外部 IO 经 V25”针对**本地受信只读资格**的显式范围增量：只有独立 NativeServiceExecutor 管它自己的 child，不放开模型网络、V25 executable mode 或生产默认路径。

### 9.3 切片（未来实施，测试入口待建除明示）

| ID、目标 / 非目标 | 依赖 / 写集 | 正负例、停止与证据 |
|---|---|---|
| N0 制品与协议预检；不是 runtime | 立即可做；计划新 `v29/native/repoprompt_host/**`（最小可分发构建封装/依赖锁/NOTICE），`v29/tests/test_native_service_protocol.py`；外部源码/制品只作为显式获准、可固定输入，不改外部活仓库。 | 离线取授权源码/签名工件，两次 clean build 验证 digest 或记录构建不可复现并阻塞计划的制品验收；真 Swift mock workspace 两工具正例、帧溢出/错误 digest/未知工具/额外 schema/只读根越界拒绝。P0 scratch 路径缺失、只有装机 DSH MCP、无法提供授权制品/NOTICE 或无法复验，不得记 GO。留工具链 lock、source coordinate、SHA/签名与脱敏过程 trace。 |
| N1 Cordis install/pin、RuntimeBinding 与可撤销注册；不增加 provider plane | D0 接缝对账、共同合同与 N0 的 descriptor/协议固定值；N0 实物可并行。新增 `v29/native/{contracts,binding}.py`、`v29/cordis/schema_native_service_v1.sql`（编号经单写），`v29/tests/test_native_service_registry.py`；共享 registry/port 集成单写。 | 现有 `test_cordis_install.py`、`test_cordis_pin.py`、`test_cordis_role_audit.py` 回归；待建 gate：host-owned 批准/pin/贡献可用，拒未批准制品、第三方/trust class、错 platform、默认关闭、直接 SQL、错/过期 pin，负例零 spawn/effect；不能走既有权威或证据不绑定即停。保留 descriptor/registry diff 和各阶段状态差分。 |
| N2 Executor/supervisor 与系统隔离；不做 fleet/restart | N0 协议与本地真 Swift 制品，N1 port 可先用 fake binding 测；新增 `v29/native/{executor,protocol}.py`、`v29/tests/test_native_service_lifecycle.py`。 | 待建 gate 对真 child 及可控替身：eager/lazy 可选其一（首版 lazy），验证 handshake/正常关闭/reap；kill、短帧、deadline、慢启动 vs dispose、generation 迟到、路径竞态、资源 cap/env/FD/网络负例，审计无事务保持；关闭未证明只留 pending/unknown；无法证明路径/隔离停止启用，保留 syscall/子进程计数与退出状态。 |
| N3 ToolGateway—Cordis 收敛；不开放新工具 | N1+N2、G8-A1 模型 slot；新 `v29/runtime/native_tool_gateway.py`、`v29/tests/test_native_service_live.py`；worker/settlement composition 和 SQL 提交由共享单写人。 | 真实 scratch PG + Swift 执行正常读与 codemap，固定同 run pin/attempt、唯一 receipt；角色/已 revoke/错 catalog 零调，crash/late/ACK-loss/close failure 无伪成功/无重复 settle；证明同事务 fence 校验，不能用 fixture 手改 pin 或默默回落其它 lane。留独立 observer 差分、process generation/cleanup 和 IDLE 证据；随后进入 A3 联验。 |
| N4 扩面及资格收尾（不阻塞首版） | N3；其余三只读工具逐项启用，`workspace_context` 需可信状态快照；后续新增 `docs/reviews/v29-g10-{conformance-matrix,deviation-ledger}.md`、相应 vectors/gate，README 单写。共享进程/fleet、升级、写工具、第三方 native、生产 rollout 各有后续合同。 | 首版证据与扩面分母分列。写入需要 B3/B5/C2 等恢复、approval/write journal/inverse 与真正隔离；只有无损兼容、未知收敛、双版本 pin 与负例实测才可能扩大。未建入口按 `not_run`，不宣布 G10 正式 Gate。 |
