# v25 Rust control pump 设计稿

> **ARCHIVED — 历史参考（2026-12-06）**：本稿属于已停止的 Rust 迁移路线，仅作设计与开发参考。当前入口为 [V25 外部执行核心设计](v25-external-execution-core-design-2026-12-06.md)。本稿不授权恢复 M0–M3、parity、shadow 或旧 Rust pump 实施。

日期：2026-11-06。版本：v25-design-r1。状态：**设计，未实施，未运行 v25 gate**。

配套计划：[v25 实施与验收计划](../plans/v25-rust-control-pump-2026-11-06.md)。本次仅新增这两份文档；不修改既有文档、运行时代码，不暂存、提交或推送。

## 1. 总览、范围与非目标

Rust 是已确定的战略目标，M2 是 shadow go/no-go gate，不重新讨论语言选择。v25 将 control pump、两条 PG 连接、journal writer、registry 批准验证、provider adapter、插件派发与进程监管整体迁入独立 Rust binary；Python 保留 UI、session、catalog 配置生产、兼容门面和旧 pump 回退实现。独立进程，不使用 PyO3。

PostgreSQL 继续拥有资格、effect/claim/receipt、pin、预算、后继和提交顺序；host 负责事务外执行及受信回执。DuckDB 和 PostgreSQL 都不是语言或执行后端；PostgreSQL 在这里仅作为既有控制账本。

交付范围：single/fair 调度、prepare/execute/finish、journal 互操作、DeepSeek 合同移植、多语言 one-shot 后端合同 v1、六项已知缺陷的 Rust 修正、完整 M2 证据和 M3 原子接管。

非目标：SQL 插件、跨语言 service proxy、L3 有状态 service、多主机 lease/接管、租户沙箱、外部 exactly-once、自动重放 unknown、真实 provider 网络 gate、daemon/hello 实施、扩大 D-S7-2 为 starvation-freedom。Cordis 归档为参考语义与一致性测试资产，不成为运行时依赖。

性能、RSS、吞吐与 IPC 开销必须测量并报告；本版没有速度准入阈值。性能不能替代正确性，也不决定是否采用 Rust。

## 2. 基线、证据分级与当前边界

### 2.1 基线与 M4 隔离

本次只读检查确认 HEAD=`994860d`，分支为 main、跟踪 origin/main，工作区 22 modified + 13 untracked；不能据此宣称远程实时相等。当前改动属于用户给定的 M4 session-control 基线，不属于 v25。设计可以引用工作树，但不得把它当成已验收版本。

运行时施工必须等待 **M4 正式验收且独立提交**，取得 `B-M4` 完整 SHA、验收 receipt 与 review 结论。M0 之前只允许文档准备，不新增运行时 harness 或 Rust 代码。不得把 M4 改动暂存或折入 v25 提交。

基线证明必须分开：

1. `B-HIST=994860d → B-M4`：如实审计 M4 差异与验收归属，非零不得写成零。
2. `B-M4 → v25 candidate`：冻结面必须零 v25 diff：`v24/sql/**`、`v24/load.py`、`v24/s1`–`s12`、`v24/host/deepseek.py`。

无法取得正式 M4 基线或差异归属不明，M0 不通过。不得通过重定基线掩盖未授权修改。

### 2.2 本次限定核查结果

以下是定义或源码观察，不是本次运行通过证明。

| 承重事实 | 本次证据与准确口径 |
|---|---|
| M4 34 checks | `v24/ui/run_m4_checks.py:26` 的 CHECKS 和 `:179` 的 complete 条件要求完整集合、无失败、数量 34；未执行 runner，M4 正式通过状态为 **M0 待核实**。 |
| 104 状态、3,168 场景 | `v24/s12/README.md:30` 明确该口径；`test_g11.py:667` 与 `:773` 有独立枚举循环。本次仅核查来源，枚举摘要和实际通过为 **M0 待核实**。 |
| 11 closeout 命令 | `v24/s7/README.md:210` 列出完整顺序；历史 11/11 不包含后续 host extension、Node、多语言或 M4。 |
| journal 顶层及锁 | `v24/host/journal.py:35` 的 `_CORE_KEYS` 为 `v,seq,event_type,effect_id,request_digest,claim,payload`，可选仅 run_id；`:125` 在原文件 fd 上非阻塞独占 flock。读取器的 claim 兼容性以原校验为准，不追溯收紧。 |
| `lease_ok` 未接生产路径 | 仓库可搜索文件只见 `worker.py:1513` 定义和 `s10/test_g9.py:1107` 测试调用；不能推出实际工具 dispatch 已受统一 lease guard 保护。动态调用完整性为 **M0 待核实**。 |
| `run_once` 调用面 | `v24/ui/control.py:116` 安装循环、`:157` 退役循环、`:248` drive；`worker.py:181` 的 run_until_idle。M3 必须保留这些单 scope 调用语义。其他调用面为 **M0 待核实**。 |

Oracle 导出提供设计依据而非代码验收证据。除上表及 §3.8 的条款定位外，本稿的接口清单、阈值和模块责任都是待实施合同；现有实现的精确行为由 M0 向量确认，不把 Oracle 的观察直接升级为已核实事实。

## 3. 设计合同

### 3.1 决策与所有权

| 主体 | 接管后职责 | 禁止事项 |
|---|---|---|
| PostgreSQL | 资格、授权、事实、提交顺序、G、恢复与后继解释 | 作为插件语言/执行后端，持事务跨外部 IO |
| Rust owner | 两连接、唯一 journal writer、registry、provider、dispatcher、scheduler、supervisor | 直读私表、任意 SQL、回调 Python handler 执行业务 |
| Python | UI/session、catalog 批准快照生产、兼容门面、旧实现回退 | Rust 模式另建 DB 连接或 journal writer，伪造 outcome |
| one-shot backend | 一次已批准的工具或资源操作 | DB/provider 凭据、claim/recover、运行时扩展 provides |

接管必须整体转移执行侧；不允许“Rust 仅 run_once，fair 留 Python”。M2 失败时 Python 仍为默认执行者。

```mermaid
flowchart TB
    P[Python UI / session / catalog] --> F[兼容门面]
    F -->|私有长度前缀 IPC| R[Rust 单 owner]
    R -->|control 公共 API| DB[(PostgreSQL)]
    R -->|service advance| DB
    R --> J[唯一 journal writer]
    R -->|事务外| B[one-shot backend]
    R -->|受控产品入口 事务外| H[provider]
```

#### 3.1.1 两连接与 UI 控制面

Rust 接管时只建 control LOGIN 与 v24_service LOGIN 两条连接，核验 session_user；不得 SET ROLE 冒充登录身份。Python 不构造 HostDB/HostJournal 执行实例。

两个权限接口共享同一 control connection，由 owner 串行调用：

- `HostDb`：九个公开 host reader、command_recover；service 只调用 advance 的 claim/settle。
- `UiControl`：现有 scope_control/install/fiber_control/dispose/start/poll/wait_check/cancel/steer/respond 的结构化操作；M0 待核实完整参数与调用点。

pump 的十一项领域函数闭集不等于整个 UI 的函数闭集。UI wrapper 仍通过既有 SQL 提交机制工作；Rust 不重新实现领域解释器。IPC 不接受 SQL 文本、任意 argv 或任意文件读取请求。

#### 3.1.2 兼容门面与 ticket

新增 `v25/compat/`，不在旧 HostWorker 中混入 Rust 分支。保留以下外形，精确默认值与返回类型由 M0 调用清单冻结：

```text
run_once(scope) -> RoundStats
run_until_idle(scope, max_rounds=16) -> RoundStats
run_scopes_until_idle(scope_ids=None, max_rounds=16) -> RoundStats
prepare(scope, *, allow_dispatch=True, fair=False, offload_kinds=None)
finish(prepared, result) -> RoundStats
lease_ok(effect_id, token, timeout_s) -> bool
```

RustHostDB 提供兼容 reader 和结构化 recover；原始 claim/settle 只供 Rust worker 内部使用，不暴露为 IPC 写口。为兼容属性检测可保留同名 Python 方法，但调用固定抛 HostContractError(raw_write_unavailable)，不得透传 Python outcome。M0 必须证明产品调用点不依赖这两个裸写方法；若存在则阻塞并先定义 ticket 化适配，不能假装行为兼容。RustJournalView 仅返回 records/has/last/records_for/records_for_run 快照，无 append/open writer 权限；RustRegistryView 只读。发现裸连接或私有字段访问时在 M0 列出机械适配位置，不暴露真实 connection。

prepare 的 Python PendingDispatch callable 只提交 `execute_ticket`。真实 transport facts、interpret、journal、settle 均由 Rust 保存和执行；finish 只引用 ticket 并触发 owner 完成处理，不能提交 Python 自造 outcome。

票据状态机固定如下，保持 execute 与 finish 之间可发生 cancel/steer 的阶段边界：

| 状态/操作 | owner 行为与槽状态 |
|---|---|
| prepare→Prepared | claim/读回/准备及必要的 started durable 已完成，保存执行输入并占槽；尚未发送 |
| execute_ticket→Running | 至多一次运行捕获的外部 IO；重复请求关联原任务，不再执行 |
| Running→Completed | 保存原 transport facts，返回完成通知；不 interpret、不写 finished、不 settle、不释放槽 |
| finish(ticket) | owner 解释原 facts，写 durable dispatch_finished，再按原 token settle/对账，返回首次缓存 RoundStats；完成后才释放槽 |
| 重复 finish/status | 返回原缓存或当前状态，零 IO；Running 时 finish 等待原执行完成，不另启动任务 |
| IPC EOF/shutdown | 停 admission；Prepared 未发送走已知 no-I/O 处理，Running 等有限 transport deadline，Completed 使用原 facts 完成 durable finish/settle；无法保存则停止并保留恢复债务 |

无独立 ticket 自动过期/重发机制。通道仍存活但客户端未 finish 时保持 busy，可 status/shutdown，不能静默释放或自动 settle；Python 门面必须用 finally 保证 finish 或关闭通道，持有任务异常退出时关闭通道触发上述收尾。存储/DB/invariant 失败 poison owner，不带着未决事实回到可执行 idle。crash harness 在 owner finish 内分别设置 finished durable 与 settle COMMIT 屏障。

ticket 绑定 effect_id、task_id、driver_epoch、原 claim token。重复 finish 返回首次结果；跨 epoch、未知 ticket、同 ticket 异内容为 contract error。丢失完成通知只能查询原 ticket，不生成新执行资格。进程重启后 ticket 不恢复为可执行许可，由 DB/journal 恢复合同接管。

#### 3.1.3 私有 IPC、凭据和生命周期

宿主协议 `v25.host-control.v1` 与 backend wire 严格区分：stdio 匿名 pipes，4-byte unsigned big-endian 长度前缀，随后 UTF-8 JSON，单帧上限 16 MiB。

```text
request:  {v:1, request_id, operation, args}
success:  {v:1, request_id, ok:true, result}
error:    {v:1, request_id, ok:false, error:{code,message}}
```

闭集 operation：replace_registry、worker 六类操作（run_once/run_until_idle/run_scopes_until_idle/prepare/finish/lease_ok）、execute_ticket、ticket_status、具名 reader、recover、具名 UI verb、journal_snapshot、status、shutdown。recover 只收 scope/limit/原 command key，限 idle owner，复用严格恢复实现；busy 时 contract error，不穿插进已捕获 dispatch。没有原始 claim/settle/outcome 写操作。精确参数 schema 与重复请求向量在 M0 固定。bootstrap 使用单独匿名 pipe，不是普通 operation；本版不增加 daemon/hello 握手入口。

request_id 在 host epoch 内唯一。同 ID 异内容拒绝；同 ID 同内容的缓存/在途关联不得触发二次操作。ID 只用于相关性，不授予数据库幂等性；写响应丢失时按原 command key/bytes 对账，禁止换 key 自动重发。超限、半帧、非法版本、未定义 operation 关闭通道，停止新 admission。

DSN/provider key 仅经单独继承的 bootstrap pipe 一次传入，双方读写后关闭；不进 argv、普通 IPC、日志、journal、receipt 或 backend env。Rust 内存中的凭据包装为秘密类型，错误只输出稳定分类，不输出驱动/HTTP 原始异常。backend close_fds 且不继承 PG、bootstrap 或 host IPC fd，env 无条件剥离 provider key、PG* 和 DSN。

registry 以完整 snapshot、expected revision、内容摘要发布。Rust 再验证并原子替换；相同五字段 key 不得绑定不同执行配置；已准备 dispatch 保持捕获的不可变批准输入。

正常 shutdown 或父 IPC EOF：停止 admission，等待当前有限 timeout，保存可用 durable outcome、尝试 settle，关闭两连接与 journal。SIGKILL/OOM 不伪造完成；下次从原文件和 DB 恢复。cancel/steer 是领域控制，不等于未发送，也不自动授权重新调用。

### 3.2 crate、模块、关键类型与并发

采用 Lane 2 的两个 crate，具体依赖版本/MSRV、离线缓存为 **M0 待核实**，不得虚构现有工具链：

```text
v25/rust/
  Cargo.toml / Cargo.lock
  crates/pump/                 library + pg-agent-pump
  crates/backend-launcher/     pg-agent-backend-launcher
```

模块依赖原则：types/canonical 为纯层；db/clock/journal/registry/descriptor/schema 为合同层；line_json/process_io/provider/renderers/tool_results/tool_pages 为转换或执行层；plugins/dispatch 组装；scheduler/worker 编排；supervisor/ipc/ui_control/main 为 owner 边界。db/journal 不依赖调度器，process_io 不知道 effect/DB，dispatch 执行任务拿不到 DB/journal/registry 句柄。

owner 使用单线程事件循环；建议 Tokio current-thread、tokio-postgres 及受控 HTTP client，选型在 M0 固定。提交 Cargo.lock，gate 使用 locked/offline；gate 构建必须选择不可访问 live HTTP 的 Fake transport，不能仅依赖 Python monkeypatch。

| 类型 | 必须表达的性质 |
|---|---|
| `Pump<Idle>` / `Pump<ModelBusy>` | owner 独占 DB/journal/registry/scheduler；状态决定可执行操作 |
| `ClaimToken` | attempt/fence/owner 及原 token 严格保持 |
| `PendingDispatch` | owner context 与拥有型执行输入分开；执行资格不可 Clone |
| `ModelPermit` | 私有构造、不可 Clone/Copy，只有 idle 可消费 |
| `DispatchTicket` | effect/task/epoch/token 绑定，运行时校验重复与跨 epoch |
| `DispatchOutcome` | Responded / KnownNotSent / SendUncertain 三互斥变体，附 value/reason/wall_ms |
| `PreparedRound` / `RoundStats` | 保留现有字段；集合跨 IPC 稳定排序 |
| `HostDb` / `UiControl` | 两连接，不同 callable 权限，无任意 SQL |
| `HostJournal` | 原 fd/flock、seq、索引、poisoned 状态 |
| `ApprovedRegistry` / `ToolBinding` | 不可变 revision snapshot，五字段索引 |
| `LeaseObservation` | server_time、monotonic 采样区间、保守剩余值 |
| `RecoveryReport` | commands/applied/skipped/has_more/manual_debt 分开 |

只有 Pump<Idle> 能移动 ModelPermit 启动 model；完成后由 owner durable finish/settle 再归还资格。busy 接口只允许完成 ticket、同 scope 无观察 skipped、其他 scope host-class、UI 控制/观察、shutdown；拒绝 fair 顶层和第二个 model/tool dispatch。tool/resource 由 owner 串行执行。

安全 Rust 编译失败测试证明 permit 不可复制及 busy 无第二次 dispatch API；运行时 gate 证明 IPC 无法绕过。类型不证明 scope 值、跨进程唯一性或外部 exactly-once；这些分别由准入校验、原 flock 和 SQL 合同约束。

错误分层：Contract→HostContractError，DatabaseEnvelope→HostDBError（保留 domain code），Journal Locked/Version/Corrupt/Io/Secret→停止或启动失败，NotApproved→AdapterNotFound 稳定 reason。pre-spawn 已知未发送与 post-spawn unknown 必须分开；不按异常文本猜分类，不把 SQLSTATE、domain envelope、内部错误混写。

single 与 fair 共用 token/准备/执行/finish/reconcile/recover 实现，保持不同选择策略：single 的 reconcile→resume→orphan→expiry/recover→discovery；fair 的 RR、cursor/streak、burst=3、完整分页、每 visit prepared/recover(16)/fresh 配额与每调用每 effect 一次物理 claim。精确顺序及全部 stats 由 M0 固定，不用 Cordis topic scheduler 替换。

### 3.3 SQL、事务、时间与六项修复

#### 3.3.1 不变量

1. 产品 owner 恰好两条连接。每次 RPC 为独立短事务，成功（包括正常 domain-error envelope）commit，驱动异常 rollback，返回前确认 ReadyForQuery=IDLE。
2. 保留五项会话动作：显式 READ COMMITTED、default_transaction_isolation=read committed、statement_timeout=30s、lock_timeout=5s、idle_in_transaction_session_timeout=5s；精确模板 M0 待核实。
3. provider/backend/文件外部 IO 前两连接全部 IDLE，journal 文件 IO 也不得跨打开的数据库事务；状态不明就停止 dispatch。settle 后再次确认。
4. `v24.advance` 是唯一领域写口；UI 公共 wrapper 仍遵循该提交代数。G 锁只在 SQL 内获取，host 不取替代 advisory lock、不持 G 跨 IO。
5. host 禁止直接 `FROM v24.*`，也禁止直接 INSERT/UPDATE/DELETE、私有 helper 或任意 SQL。fixture owner 快照仅属于测试审计，不可进入产品。
6. claim COMMIT 确认后重读 effect/token，匹配原执行资格，再 journal；dispatch_started durable 后才发送，dispatch_finished durable 后才 settle。
7. 原 outcome 仅按原 effect/token/content 对账。token 变化、cancel、expiry 不授权重执行；unknown 不重试、不洗成功，重领仅服从既有 replay policy。
8. late receipt、pin、资源静默与后继生成服从 SQL；不新增 SQL 文件、loader 条目或修改冻结 stage 适配 Rust。

静态模板扫描、LOGIN 负例、事务状态探针及 SQL 锁事实必须交叉证明；仅搜索字符串不能证明全部运行路径安全。

#### 3.3.2 DB 时间采样

选用 Lane 2 的固定 reader SELECT 附带 `pg_catalog.clock_timestamp()` 标量，不新增 v24 函数、不改 reader envelope、不增加 RPC。session_user/状态确认与该标量列入基础设施白名单，十一项 v24 领域函数闭集保持。是否满足现有 LOGIN 权限和模板合同为 **M0 待核实**；验证失败则 M0 no-go，不退回宿主墙钟或私表。

```text
remaining_at_receive = max(0, lease_until - server_time - full_RPC_round_trip)
remaining_at_dispatch = max(0, remaining_at_receive - monotonic_elapsed)
```

采样区间从查询前到 commit/IDLE 确认后；完整 RTT 保守扣除。dispatch 前用新样本重读 token；无效、中断、陈旧或无法建立时间边界的样本拒绝 dispatch。host wall clock 不参与。任意 DB 时钟跳变仍受 DB 自身 lease 语义限制，不声称建立远端原子性。

#### 3.3.3 六项已知缺陷的规范修正

本表是 Rust 目标合同；Python 对应路径与精确原轨迹均为 **M0 待核实**，不声称已修复。

| ID | Rust 规范 | 必需正例、边界及失败例 |
|---|---|---|
| D-LEASE | 所有 resume/model/tool/resource 共用 DB sample+monotonic 下界 | host 墙钟±24h 不变；RTT/等待只能缩短；跨重启、DB 时间异常、样本失效零外呼 |
| D-RECOVER | 两模式严格校验 RecoveryReport；recovered/recovery_commands 计已确认命令，recovery_applied 计动作；settled 不因发送 recover 增加 | applied=0/16、has_more、manual-only、domain error、malformed；空 sweep 不是公平推进 |
| D-TOKEN | journal 原 token 是唯一旧 outcome 提交 token；变化以原 token 记 conflict，保留当前事实 | token 改变后零旧 outcome settle RPC、零 IO；不以新 token 包装旧回执 |
| D-NOIO | 所有 no-I/O 在 settle 前 durable 写既有形状 dispatch_finished{kind,outcome,no_io:true}，不写 dispatch_started | prepared/finished 后 kill、settle 回执丢失均零 backend IO；history 不造 assistant/tool |
| D-ERROR | build 前已知无 IO 的适配失败→failure；send 后未分类/interpret/panic→unknown，保存可取得原响应；DB/journal/invariant 错误停止 owner | build/send/interpret 逐段错误、坏返回、线程 panic；unknown 不重发，不生业务 successor |
| D-TOOLLEASE | v1/v2 工具及资源在批准与完整预检后、spawn 紧前检查 remaining≥timeout_ms+5000 | requirement−1/等于/+1，token 替换、旧样本；不足零 spawn，mode 不改公式 |

RoundStats 全字段保留，progress 原公式保持；fair 的实际推进按执行/结算/恢复动作/本地债务核销独立计算，不能用空 recover 命令制造进展。

### 3.4 journal、canonical 与 provider history

版本继续为 journal v1，使用原文件和原 flock，不另建 lock 文件。正式 writer 切换须旧 owner 停止、两连接关闭、flock 释放后才启动新 owner；拿不到锁快速失败。shadow 不打开 journal writer，只有 tape 与内存 sink。

顶层封闭字段和可选 run_id 见 §2.2；六事件为 command_prepared、command_committed、effect_prepared、dispatch_started、dispatch_finished、settlement_committed。本版不写 writer 字段，来源放 receipt 外部元数据；不增加 parity 排除项。

必须复现 seq、UTF-8/LF、0700/0600、fsync/read-back、不完整尾行修剪、内部完整坏行 fail-closed。append/write/fsync/read-back 任一步失败即 poisoned，停止新 IO，保留文件，不清空重建。完整读取行为与旧合法记录兼容性由 M0 向量确认。

新写 payload 按 event+effect kind 封闭 host 外层变体：prepared 普通/seed/appended/local_failure，started model/tool/resource，finished model/tool/resource/no_io，settlement committed/reconciled/terminal/token conflict，command 保留既有变体。完整键集由 Python 生产路径在 M0 导出；业务 request/result/value 开放部分仍按各自合同验证。读取不追溯增加 payload 限制，未知合法历史内容不得被重写丢弃。

三种 canonical 分开实现，禁止直接假设 serde_json 默认输出等价：

| 用途 | 固定合同 |
|---|---|
| journal/request digest/provider | Python 对应编码：紧凑、排序、ensure_ascii=False、allow_nan=False；具体浮点/大整数范围 M0 待核实 |
| compact J / wire v2 | safe integer、无 float/重复键/孤立代理项，UTF-8 字节预算 |
| descriptor digest | PostgreSQL jsonb::text 对应表示 |

向量覆盖有限浮点、负零、整数边界、Unicode/转义/键排序、深层值、重复键、非法常量和非法 Unicode。既有 wire v1 宽松行为不得悄悄改成严格 J；新增严格性若影响有效基线外行为须先具名修订合同，不隐含第七条 delta。

Rust history 重放同一 journal：首份 seed、steer/respond appended、assistant 原文/reasoning、provider tool-call ID、按 parent ordinal 插入 tool result。不得用 DB 投影补造缺失原文。互操作须比较下一次 provider 请求 bytes，而不只比较能否 parse。

### 3.5 多语言后端合同 v1

#### 3.5.1 版本与冻结 wire

“v25 后端合同 v1”是首次交付的批准/制品/执行合同；legacy wire v1 与 line-json.v2 保持独立。新语言 entry 使用 line-json.v2，未来 daemon transport v2 不在本版。

| 项 | legacy wire v1 | line-json.v2 |
|---|---|---|
| 请求 | {v:1,operation,reservation,args} | {v:2,operation,reservation,args}；invoke 另必需 tool |
| operation | prepare/invoke/release/inspect | 同左；非 invoke 禁止 tool |
| reservation | 原稳定 identity | 同左；tool 为 v24:tool_call:<effect_id> |
| success / exit 0 | {ok:true,result:<内含 JSON object 的字符串>} | {ok:true,v:2,result:<object>} |
| known error / exit 3 | {ok:false,error,message} | {ok:false,v:2,error:{code,message}} |
| 其他 exit/信号/超时/坏帧 | unknown | unknown |
| stdout 分帧 | 复现 Python splitlines 历史集合，包括 Unicode 换行 | LF byte 分帧，恰一帧+末尾 LF，拒绝 BOM/额外行/缺 LF |
| JSON | 保留旧解析行为，M0 导出 | 严格 J，拒绝重复键/浮点/非安全整数/非法常量/孤立代理项 |
| invoke result | 原 object | {value,meta?} |
| resource result | 原合同 | prepare {prepared:true}；release {released:true}；inspect {observed:known或absent} |

v2 tool 匹配 `^[a-z][a-z0-9_.-]{0,127}$`，不等于 agent.spawn；error.code 匹配 `^[a-z][a-z0-9_]{0,63}$`、message≤1024 UTF-8 bytes，内容限制和键集由 ABI 原文向量冻结，**M0 待核实**。资源 receipt 数据库外层仍为既有 v1 形状，工具 usage 仅 wall_ms。

stdin≤1 MiB；stdout≤65536、stderr≤16384 bytes（stdout 含末尾 LF）；进程通用 timeout 默认 5000ms、范围 (0,300000]，但 v2 invoke 另受 descriptor/registry cap 限制。请求字节、reservation、tool、参数和 renderer/model text 必须匹配向量；插件响应键顺序不要求等于 host 请求排序。

一旦可能产生进程/发送，EOF、坏 JSON/UTF-8、额外帧、超限、超时、信号、异常退出均不得伪称未执行；kill process group 并 reap，返回 unknown。对完整合法 exit 3 才分类 known error。批准/预检失败必须零 spawn。

#### 3.5.2 身份、artifact_mode 与单文件

五字段 install key 保持原样，字段名/规范编码在 M0 从冻结 ABI 导出；不加第六字段。adapter_id 是批准配置标签，不替代 install identity。

既有 entry 缺省 script，原 adapter declaration digest 字节保持。新 entry 声明封闭对象：adapter、version、protocol、language、artifact_mode、bundle_policy、runtime_digest；固定值为 adapter=v25.line-json、version=1、protocol=v24.line-json.v2、bundle_policy=single-file-v1，摘要为 compact J 的 SHA-256。artifact_mode 由声明摘要承诺，不伪装进 language。

| language | mode | 唯一 runtime artifact |
|---|---|---|
| python | script | 单 .py bundle，业务模块合入 |
| javascript | script | 单 .mjs bundle |
| typescript | script | 预构建单 .mjs bundle，由 Node 执行 |
| go / rust / swift | executable | 单个预编译本机 executable |

script argv 恰为 `[绝对 interpreter,绝对 artifact]`；executable 恰为 `[绝对 pg-agent-backend-launcher,绝对 artifact]`。采用 Lane 2 launcher，artifact_digest 始终覆盖 argv[1]，runtime_digest 绑定 interpreter/launcher；不采用 Lane 1 的单 argv executable 特例。

launcher 只 execve argv[1]，不解释 shell/PATH/模型参数。拒绝额外 argv；artifact resolve 后在批准 cwd 内、regular file、SHA-256 匹配，executable 有 owner-exec 且拒绝 setuid/setgid。runtime 与 artifact 都须启动前重新核验，变化零 spawn。

批准需本地 build attestation：唯一 artifact、摘要、language/mode、toolchain/runtime identity、依赖清单。多制品、自有 sidecar、未声明用户模块/动态库/资源拒绝；不在运行时下载、编译或调用包管理器。每语言增加孤立目录测试：只拷 runtime artifact 到空目录，在声明 runtime 环境跑完整向量。

这是受信构建合同，不是沙箱或任意依赖完备证明。OS、系统标准库/runtime 是声明的信任边界，artifact_digest 不覆盖所有可能动态执行字节。

provides 精确等于 DB 已提交 install；runtime 响应不能注册新工具。request key、pin、descriptor/digest 与批准条目一致。后端无 DB 配置入口，env allowlist 不能覆盖强制秘密剥离。

#### 3.5.3 lease、deadline 与未来 transport

v2 invoke timeout 来自冻结 descriptor，受 registry cap≤25000ms；legacy invoke/资源取 entry timeout。工具默认 claim lease=30000ms，spawn 紧前要求剩余≥timeout+5000；model 保持 `min((ceil(timeout_s)+60)*1000,300000)`。精确现状数值由 M0 向量核实，backend 不自报或延长 lease，mode/language 不影响公式。

deadline 涵盖创建、管道处理、等待退出和后代持有 pipe 的情况；主进程退出也不能导致无限等待后代。超限/超时杀整组并 reap，负例须留下进程级证据。

未来 daemon 方向固定为 stdio+4-byte big-endian framing，不使用 UDS、不加 service proxy。预留 host hello：transport/type/protocol/nonce/install_key/provides_digest；backend 精确回显并加 ok:true；transport=v25.daemon.v2、type=hello、protocol=2；5s deadline、1 MiB max frame。hello 不提供新 provides，不协商权限或 replay；失败杀组/reap，在途 invoke 为 unknown，不自动重发。**这些仅为未来设计约束，M0–M3 不实现 daemon parser、hello 或占位 runtime。**

### 3.6 M2 GATE 完整定义

#### 3.6.1 S lane：严格无副作用 shadow

Python 是唯一主动 writer，在 disposable fixture 中执行真实 DB、Fake provider 和本地 backend。采集 tape 包含初始配置/registry/journal bytes、顶层输入、RPC 名/参数/原始结果/事务状态、DB/monotonic 时间、provider build/send/interpret、ProcessSpec 与返回、append bytes、visit/选择/stats/stop_reason。

Rust shadow **ZERO DB connections、ZERO backend spawn、ZERO HTTP、ZERO journal writer**。不构造真实 connector/executor/writer；内存 sink 只计算拟写字节。进程能力计数、Fake 构建身份与独立 IO 观测都必须为零，不能只声称“只读”。Rust 不连接生产数据库。

协议是逐步 propose→compare→release-response：

1. Rust 先提出下一操作、全部参数/拟写 bytes。
2. harness 与 tape 当前边界逐项比较，匹配后才释放该响应。
3. 不允许预读未来 tape、把 Python selected effect/最终 stats/下一决定作为输入；初始 journal 仅含起始记录。
4. 错、漏、多操作、未耗尽 tape、提前拿响应、绕过端口均失败。gate 自身须有这些破坏性负例。

不做同库 shadow claim、replica gate 或 live spectator gate。Lane 1 live read-only spectator 被拒为 gate 输入，非必需；若另行诊断也不得在 M2 连接生产 DB，且不得记入本 gate 证据。

#### 3.6.2 R lane：隔离主动与差分验证

Rust 在独立 disposable DB 使用真实两连接、原 SQL、真实 journal、本地实际 backend、Fake provider，验证事务、权限、kill/restart、fsync、COMMIT 回执丢失、六修复和新 executable。普通无缺陷场景与同初始 fixture 的 Python 独立运行差分；六修复按独立规范向量验收。

S/R 不共享活跃 DB 或 writer。R lane 中 Rust 是其 fixture 的主动 owner，不是 shadow；不得借此给 shadow 开连接。全程不调用真实 provider，DB 仅允许受控 Unix PG socket；网络拒绝必须覆盖 Rust 与 backend，不能只 patch Python。M0 固定可用的构建隔离/OS 观测或拒绝设施，无法证明则未验证。

#### 3.6.3 必需 corpus

1. G9 全部 11 ID：A/B/C/D/E/F/L/J1/J2/J3/R；三个 journal 重启窗口逐项映射。
2. worker phases 的同步/拆分等价、owner 隔离、在飞槽、same-scope no-op、other-scope host-only、fair 拒绝、取消/迟到/restart。
3. G11-A…L，以及 104 纯选择状态和全部 3,168 独立模型入口场景，不是少量抽样；M0 固定枚举器摘要。
4. G5 K1–K10 逐项适用性表；适用宿主边界用 Rust 生产路径重证，SQL-only 项由继承 gate 证明，不得静默跳过。
5. G10 八 case、Node、s13 全部 wire/descriptor/schema/render/result/page 向量和限额边界。
6. Python/JS/TS/Go/Rust/Swift 每语言独立完整生命周期，至少一条同 run 跨全部六种已批准语言的 batch、单 continuation。
7. 六修复正例、边界、失败、crash；两连接/IDLE/SQL/LOGIN、journal 互读/锁竞争、兼容 ticket/错误/序列化。
8. §3.6.4 的 2×2 全窗口崩溃互操作；COMMIT 丢失、journal 撕裂/内部损坏、进程后代持 pipe。

固定 seeds=0/1/25，三个 seed 各完整执行 corpus；104/3,168 每次全覆盖，不按 seed 抽样。Python 基线先重复采集两次，归一化后正常精确维度必须自身相等，否则先修采集/归一化，不降低 Rust 阈值。

#### 3.6.4 2×2 OS 崩溃互操作（必选）

| 崩溃 writer \ 重启 owner | Python restart | Rust restart |
|---|---|---|
| Python crash | py→py | py→rs |
| Rust crash | rs→py | rs→rs |

每格覆盖 effect_prepared durable 后、dispatch_started durable 后、dispatch_finished durable 后、settle COMMIT 前、COMMIT 已成功但回执未达/settlement_committed 未写、settlement_committed durable 后。每窗口通过 READY/go pipe、held-G/提交见证等确定性屏障定位，父进程对真实子进程发 **OS SIGKILL**，确认退出并启动新 PID；异常抛出、对象重建、线程重启不代替。

同初始 fixture、同窗口的四格须达到相同归一化 DB 终态、相同原 token/业务 outcome/history、相同下一 provider request；重启方语言不得改变语义收敛。每格原始 journal 必须逐行验证自身 seq 连续、内容/摘要/顺序合法。delta-free 场景的尾部严格同构；仅 D-NOIO 等已具名的本地证据增补，允许按 delta_rules 指定的 effect/token/no_io 记录位置建立精确对应，先验证各格完整原记录，再比较对齐后的语义尾部与相对 seq。不能删除整个 event 类或 payload，也不能忽略因记录缺失而丢失的 outcome/history。

必须用跨重启保留的外部调用计数/去重见证证明 **零第二次外呼**，不能只看本进程计数。prepared 尚未发送的场景可以执行一次经原资格允许的首次调用；started 后无 finished 的不确定场景只能按原合同收敛为 unknown/债务，不能补发；finished 后只重交原回执。任何同一不可重放 effect 第二次外呼均失败。

互操作 corpus 使用双方可解释的既有批准项与 journal 格式，不以旧 Python 无批准的新 executable 作为强切回退借口。M0 在 scenarios/delta_rules 明确标记 delta-free 与 delta-triggered 场景，两类都运行完整四格；D-NOIO 必须证明 Rust 记录能被 Python 恢复，并逐格固定原始记录及上述证据对应关系。delta 仅解释已批准的本地证据形状差异，不豁免相同 DB 终态、原 token、业务 outcome、history、下一请求和零二次外呼。D-LEASE/D-TOKEN 等若实际造成四格语义不收敛，则登记阻塞并 M2 no-go，不能接受按语言不同的 DB 终态、删格或只测 py→rs。

#### 3.6.5 比较维度、归一化与阈值

| 比较物 | 硬阈值 |
|---|---|
| RPC | 名称、顺序、参数 100% 相等；时间标量单列但不得漏操作 |
| advance | claim/settle outcome canonical bytes、class/kind/token/result 完全相等 |
| recover | scope/limit/key 结构及幂等复用关系相等 |
| journal | 记录数、顺序、seq、event、digest、claim、payload、canonical bytes 100% 相等，具名 delta 场景除外 |
| provider/history | 请求 bytes、tool names/maps、reasoning、tool-call ID、history、mapping 完全相等 |
| registry/backend | 批准/拒绝 reason、argv/cwd/env、stdin bytes、ProcessSpec、spawn 数、结果/model_text 完全相等 |
| DB | run/effect/pin/预算/events/successors/首次与 replay response 归一化相等；十表审计无额外写 |
| errors/stats/fair | domain code、三态分类、RoundStats 全字段、roster/visit/选择/cursor/streak/claim guard/配额/stop_reason 完全相等 |
| IO、安全、恢复 | 未授权 IO、非 IDLE IO、秘密泄露、第二次未经授权外呼均为 0；所有必需 OS 窗口通过 |
| 性能 | 全部报告，无速度/RSS 准入阈值 |
| 完整性 | 必需项 100% exit 0；0 skip/exit 2/缺证据/未批准差异 |

S lane 同一 tape 身份，claim owner/attempt/fence、scope/run/effect、usage.wall_ms 不得删去。R lane 独立 DB 只允许稳定双射映射 UUID/role/token-owner、临时绝对路径/PID/task/epoch，保留引用关系与相等性；DB 时间保留先后、lease 时长与边界分类，event seq 可映相对顺序但不得删事件。

真实 wall_ms 先独立验证非负/deadline，再以相同脚本值做合同字节比较；不删除 usage 或 journal wall_ms。digest 先校验原值，身份影响时再计算规范化 digest。request/artifact/descriptor/batch digest、reasoning/tool text、预算和 outcome 不得整块忽略。比较器自身须有破坏双射、丢 token/事件、篡 digest、宽泛 ignore 的失败向量。

#### 3.6.6 六项 delta rules

M0 固定 `v25/gate/delta_rules.json`，闭集仅 D-LEASE、D-RECOVER、D-TOKEN、D-NOIO、D-ERROR、D-TOOLLEASE。每条绑定 scenario ID、触发前提、Python 原轨迹、Rust 规范轨迹、具名分歧点、允许变化的字段/事件位置、DB/journal 后置条件、不变 token/预算/IO 断言。不得写成“这类字段可以不同”。

Python 提前异常或 Rust 后续多步骤时，S lane 比较共同前缀和分歧点；后续按固定规范向量与 R lane 验证，不能把缺失 Python tape 当答案。非法输入 fail-closed 用专门向量；wire v1 有效基线兼容不能被宽泛异常豁免覆盖。

出现第七差异必须先具名修订设计/向量版本和测试，再重跑；不增加全局 ignore，不以登记 debt 代替验收。六条规则不能绕过 crash 矩阵、SQL/IDLE 或安全门。

#### 3.6.7 go/no-go、source identity 与失败

Go 必须同时满足 S/R 全部 corpus、三 seed、六修复、2×2 恢复、六语言、权限/IDLE/秘密负例、完整继承回归、零未批准差异与零未验证；matrix 无缺项、ledger 无接管阻塞；源码前后 hash 一致，完整 receipt 可复核。

receipt 绑定 B-M4、Rust 执行闭包、Cargo.lock/feature/build identity、harness/compat 协议、scenario/vector/delta/command manifest 的哈希。M2 冻结的是 core 与合同；M3 新增接线单列身份，但最终候选必须重新执行完整 M2、继承回归及 M3 gate，形成与最终树匹配的 receipt。不能要求整个树 hash 不变却又默许接线漂移。

exit 0=通过、1=失败、2=未验证。缺 cargo/缓存/任一语言工具链、skip、only 子集、缺 OS 或网络证明均为 no-go，保留 incomplete receipt。

No-go 停在 M2，Python 默认不变；修 Rust 回 M1，修采集/向量回 M0 对应生成验证，随后重跑全量 M2。保留失败证据；不因 run_once 已通过而接管，不把 fair 残差留给 Python，不靠性能放行，不重置基线或删样本造绿。需要 SQL/ABI revision 则另立授权修订，本计划停止该路径。

### 3.7 M0–M3 与接管/退出

| 里程碑 | 输出与准入 |
|---|---|
| M0 | M4 正式验收/独立提交后固定 B-M4、完整调用面、合同/六修复向量、语言工具链、时间采样与 source/gate manifest、容量测量 |
| M1 | 两 crate、合同模块、共享执行 spine、single/fair、IPC/ticket；隔离主动运行，产品默认 Python |
| M2 | §3.6 全部证据，明确 go/no-go；无部分接管 |
| M3 | 原子转移连接/journal/执行所有权、全调用面兼容、将缺省 Rust 纳入未发布最终候选；该树 M2/M4/M3 和回退全绿后才启用同一候选 |

启动选择统一为 `V25_PUMP_IMPL=python|rust`，不在进程运行中切换。M0–M2 的产品缺省 Python；M3 构造未发布的缺省 Rust 最终候选，包含缺省值所在源码/配置的全部身份，并测试显式两种选择及未设变量。验收期间实际产品显式保持 Python。候选树完整 M2/M4/M3、回退及 review 全绿后才启用该同一候选，不在 receipt 后再改源码/默认配置。Python 实现至少保留一个发布周期。

回退先停止 admission，处理当前有限 IO、保留 unknown 和可用 outcome；排空/退役 Python 不支持的存活 install；关闭 Rust 两连接和 writer 后才启动 M0 固定的 PYTHON_FALLBACK_COMMIT（通常为 B-M4）。必须先证明它能解释当前 journal 和批准项；否则保留上一已验收 Rust build 或停止，不强切。使用当前 DB 与原 journal，不数据库回滚、不 reset --hard、不删证据、不改 token。

### 3.8 既有文档的精确版本化增补文本

以下文本仅在未来 M3 文档同步中插入；本次不改原文。每段采用独立日期标题，保留历史条款、gate 数与裁决。位置已核查：core §1.5、ABI D9、Cordis §9.3–9.4、followup D5。

#### 3.8.1 `docs/designs/v24-pg-agent-2026-10-22.md` §1.5 末尾

> **v25 执行宿主补充（2026-11-06，v25-design-r1；接管生效以 M3 正式验收记录为准）**
>
> “一个受信执行宿主”继续表示单宿主信任边界。v25 以独立 Rust control pump 承接执行侧，两条 PostgreSQL 连接、唯一 host journal writer、provider 适配、插件派发和恢复由该 owner 持有；Python 保留 UI、session、catalog 配置生产与兼容门面。数据库的资格、授权、领域事实和提交顺序，以及 host journal 的对话原文与执行证据职责不变。同一 journal 同时只能有一个宿主持有原文件 writer flock。本补充不扩大多宿主、外部 exactly-once 或任意插件恢复承诺，v24 历史实现与验收结论保持。

#### 3.8.2 `docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md` D9 表后

> **v25 host 与制品合同补充（2026-11-06，v25-design-r1；接管生效以 M3 正式验收记录为准）**
>
> D9 的 one-shot 裁决保持；legacy wire v1 与 line-json.v2 使用独立解析器，宿主改为 Rust 不改变冻结帧、receipt、replay 或预算合同。v25 后端合同 v1 不是新的 wire 版本。既有 adapter declaration digest 原样保留；新 v25 声明将 artifact_mode（script 或 executable）与 language、protocol、bundle_policy、runtime_digest 一并纳入声明摘要，install key 仍为 D4 的原五字段，不增加第六字段。两种 mode 的 artifact_digest 均覆盖 argv[1]：script 使用批准 interpreter，executable 使用批准 launcher；argv 均恰两项。daemon/hello 属未来独立 transport revision，M0–M3 不实现，不属于 line-json.v2；不引入跨语言 service proxy。

同一文字规则在该文 §5.1 的批准/制品说明处交叉引用设计 §3.5，§7.5 同步清单追加 v25 matrix/ledger；不得改旧 digest 或伪造历史批准身份。

#### 3.8.3 `docs/designs/cordis-plugin-system-2026-10-25.md` §9.4 末尾（覆盖 §9.3–9.4）

> **v25 归档边界补充（2026-11-06，v25-design-r1）**
>
> 自 v25 起，Cordis 分支归档为参考语义、边界说明与一致性测试资产；v24/cordis/** 及 DP1–DP6 历史结论和既有 gate 保留，不再扩展新执行职责，不作为 v25 runtime 的 executor、scanner、writer 或 service proxy。§9.3 的同步 disposer、ESM HMR、对象身份与活引用、prototype/动态方法、同步 next 栈五项红边界不变；§9.4 的完备性仍限于声明式、数据化、单宿主、受信主体。v25 不导入第二生命周期解释器，也不把 PostgreSQL/DuckDB 作为语言或执行后端。

#### 3.8.4 `docs/plans/v24-post-closeout-followup-2026-10-25.md` D5 表后

> **D5 的 v25 范围补充（2026-11-06，v25-design-r1）**
>
> D5 保留为 2026-10-25 当轮“不实施第二批语言”的历史裁决。v25 的 Rust control-pump 宿主替换不属于 D5 的工具后端语言批次；v25 独立定义 Python、JavaScript、TypeScript、Go、Rust、Swift 的单文件后端合同与逐语言验收。新 artifact_mode、执行和工具链合同作为本轮扩展依据，不反写旧裁决或旧通过结果。DuckDB 和 PostgreSQL 明确排除为语言或执行后端。

M3 若现有 AGENTS/UI real-entry 文义需要适配 Rust adapter 进程，必须先明确受控入口仍满足 key→adapter→preflight→scratch→DB 的顺序及缺 key 零创建行为；不得以本稿静默改 AGENTS 或扩大真实 provider 授权。具体差异为 M0 待核实，存在冲突即阻塞相关 M3 路径。

## 4. 文件影响

本次仅新增本设计和配套计划。未来逐文件职责、依赖及阶段见计划 §4；运行时集中于 v25/rust、compat、harness、tests、vectors、gate，以及 M3 最小 AgentRuntime/source-manifest 接线。旧 host 实现保留 oracle/回退用途，不为移植重构；冻结面见 §2.1。

## 5. 风险、未决项与退出条件

| 风险/未决项 | 验证与退出条件 |
|---|---|
| M4 未正式收口 | M0 核实完整 receipt/review/独立 SHA；不满足只保留文档 |
| 时间标量权限/采样语义 | M0 用原 LOGIN 和固定模板验证；失败停止，不退回墙钟 |
| canonical、history、pricing 不兼容 | M0 导出真实向量，M1 字节验收；不改旧 journal/digest 解围 |
| app/real/session 裸连接或私有字段 | M0 全仓调用清单；未覆盖或需要 Python handler 回调则 M3 no-go |
| shadow 预读答案/隐蔽 IO | propose-before-response、零能力实例、IO 观测与破坏性 gate；缺证明未验证 |
| py/rs 互操作被旧缺陷阻断 | 全窗口矩阵必须通过；登记阻塞，不豁免为 delta 或缩矩阵 |
| executable 无法 Python 回退 | 排空退役或留在兼容 Rust，不能强切 |
| journal/DB/source 漂移 | poisoned 或 receipt 失效，停止新 IO；保留原证据，重新验收 |
| 工具链/网络拒绝设施缺失 | M0 待核实；exit 2 不算通过，不自动联网安装 |
| 规模超预期 | 初估 6–13k Rust 生产行、约 10–19 人周，M0 实测校准；不删 gate 或改变战略 |

尚未核实的事实集中为：M4 正式验收/独立提交、枚举摘要、完整 ABI/reader/UI 参数、时间采样权限、三 canonical 数值边界、payload 变体、provider pricing、全调用面、Rust/六语言离线工具链、IO 拒绝设施、AGENTS real-entry 文义兼容。均由 M0 可证伪检查解决；不是重开既定方向的理由。

## 6. Oracle 两 lane 裁决对照

| 分歧/共识 | 本稿裁决 |
|---|---|
| M2 shadow | 采用 Lane 2 的 tape、先提操作后得响应；补明零 DB/零 backend/零 HTTP/零 journal writer。拒绝 Lane 1 live spectator 为 gate 输入，M2 不连接生产 DB。 |
| M3 失败分支 | 采用 Lane 2 all-or-nothing；拒绝 Lane 1 仅 run_once 接管而 fair 留 Python。M2 失败 Python 默认不变。 |
| 崩溃互操作 | 保留 Lane 1 决策区的 2×2 py/rs crash×py/rs restart、OS SIGKILL、同收敛、零第二次外呼，并细化全部 durable/COMMIT 窗口。六 delta 的本地证据增补逐格验证原始日志后精确对齐；不接受按语言不同的 DB/业务收敛。 |
| 结构与执行制品 | 采用 Lane 2 双 crate、两项 argv+launcher，避免 executable 特例改变 argv[1] 绑定；保留 Lane 1 的孤立目录与秘密/权限负例。 |
| 时钟与六 delta | 采用 Lane 2 DB 时间样本+monotonic、六项具名差异；不采用早期 Lane 1 的宿主偏移估计和隐含第七条严格 JSON 偏差。 |
| journal 来源标记 | 采用两份最终稿的不写 writer 字段，来源在 receipt；不采用早期 Lane 1 payload.writer 变更。 |
| 已达共识 | 独立 Rust binary、无 PyO3；stdio+4-byte big-endian 私有 IPC；artifact_mode 进 adapter declaration digest，非第六 install key；v1/v2 parser 分离；daemon/hello 后置；无跨语言 service proxy；Cordis 归档；无 DuckDB/PostgreSQL 执行后端。 |

来源：`prompt-exports/oracle-plan-2026-11-06-213201-rust-m2-gate-1f5bea-5204.md`。读取 Lane 2 设计/计划与 Lane 1 决策及差异设计区段；导出是推理记录，不是测试证书，也不属于应提交证据。

## 7. M0 实施核实索引（2026-11-08）

§2 的 HEAD/工作区与“待核实”文字描述2026-11-06设计时点。现已固定 B-M4=`c1456908e3617a2e5382fbcb1bd681800269a9c3`，在 `v25/m0-baseline` 独立工作树实施；不等待远程推送，不修改 `v24/**`。调用面、三套canonical、journal/history/pricing、九reader权限与clock采样、六语言工具链、真实SIGKILL、依赖闭包与容量的实际结论统一见 [M0 baseline review](../reviews/v25-rust-control-pump-baseline-2026-11-07.md)，对应精确合同见 [M0实施计划](../plans/v25-m0-baseline-2026-11-07.md)。设计历史不得充当验收结果。

M0 的 `rust_probe_lock.txt` 是125包候选能力验证配方，**不替代M1a正式Cargo.lock**。`v25/rust/` 仍不在M0范围。实际源字节与真实PG `jsonb::text` 的负零差异登记 `DEV-M0-5`，在M1实现前具名处理，不扩大六个运行时delta闭集。Rust仍为战略目标，M2完整go/no-go与M3全量接管保持；不接入DuckDB或PostgreSQL执行后端。

## 8. PG numeric 身份日期化修订（2026-11-09）

**M1-ADJ-PGNUM-20261109 / DEV-M1-1 扩展**：[完整规范裁决](../reviews/v25-m1-pgnum-adjudication-2026-11-09.md)及[M1计划§9](../plans/v25-m1-rust-contract-kernel-2026-11-08.md)。本节补足§3.4三codec的来源合同；历史正文保留，冲突以本修订为准。Oracle两lane中L2完成、L1断流失败，未称双lane一致；P0仍BLOCKED。

PG descriptor身份按实际JSON token的精确十进制值、指数展开与display scale生成，不先经过binary64，不Decimal normalize。Python内存输入先得到已验证Python bytes再解释为PG来源；raw PG返回的token另存不可变snapshot，再独立生成旧reader语义视图。Python journal/request/provider保持原精确整数/binary64行为，compact J仍strict；PG精确数不得跨域改变业务bytes。

现有tokio-postgres结果列FromSql边界保存同次JSONB wire及嵌套descriptor bytes，wire版本、来源绑定、完整域及与独立PG text相等须能力实测；不增加SQL/RPC/第三产品连接或未批准依赖。snapshot不授予IO资格，事务/IDLE/取消停止规则不变。

registry仅准入原构造及原真实pin匹配接受、五字段身份一致，且独立批准输入的旧helper bytes=新PG bytes=实际raw pin bytes、原声明及各SHA=pin摘要的项；比较全bytes，保留旧拒绝reason/阶段。`1e-5`即使新codec摘要正确仍拒绝。相容旧项保持原摘要；有效reader-derived输入须有独立批准来源，不得把原输入改为当前pin。缺证/不相容按项阻断，必需旧有效项被拒仍阻塞整体。无双摘要、JSONB数值相等、自我批准或全局禁float。

这不是第七runtime豁免：旧拒绝/接受集合、拒绝reason、journal/request/providerbytes改变均停步，不适用六delta免责。v24、M0 manifests/v5/normalizer/六规则及历史结果保全，新目标另版v6。M1不实施重新批准/身份迁移，不改旧slot/pin/journal；后续须显式审批新manifest/version/install身份。

完整裁决§8明确P0先用既有批准依赖的隔离临时raw-driver探针及Python/reference validator，独立冻结source/lock/build；不依赖或提前创建正式产品workspace。P0冻结PG边界/Unicode/深度/错误、最低24格（16接受/8拒绝）、seed0/1/25各4096finite patterns双形状、30 payload完整业务适用性＋index完整性绑定（共31物理文件）和负控；计数执行依[M1-ADJ-V5-COUNT-20261109](../reviews/v25-m1-v5-count-adjudication-2026-11-09.md)；A2/A4/B3随后重放同一完整corpus做Rust产品差分。§7.1绑定原14命令，不减验收范围。批准A只能来自匹配pin前独立批准的不可变快照revision/bytes/digest，禁止P→A路径；调查的I未读回DB、reason仅源码推断，后续须实证。其余P0与完整M1 gate仍不可省略。本轮只完成调查与规范选择，不以文档代替技术验收，不修改旧P0 FAIL。

同日用户授权继续按Oracle裁决推进，[M1-ADJ-ANCHOR-RECOVERY-20261109](../reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md)定义当前保全：先精确SHA恢复缺失历史receipt，不可恢复才逐槽独立完整M4新验证；显式M1 profile和入口替换M1-PRESERVATION中的historical责任，原M0入口/阶段断言保持。当前保全是整体P0/A1必要条件，不禁止无依赖的临时P0工作。PGNUM三项来源/阶段澄清见续裁§4；核心批准谓词及三codec保持。本批不启动正式M1，不把锚点恢复等同P0放行。

## 9. B1 RSS 3GiB 预算修约（2026-11-14）

**M1-ADJ-B1-RSS-3GIB-20261114 / DEV-M1-B1-RSS-3GIB**：[完整修约与历史 supersession 索引](../reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md)。用户 2026-11-14 授权把当前 B1 内存上限提高到 3 GiB，并要求先完成全项目文档一致修订，再由 Oracle 制定收尾计划并执行。本节只改规范预算边界；不改实现、不运行生产/finite/测试、不 Git 写、不调用 Oracle。

当前 B1 的 `owned`（包括 live foreground parent）与 `inner group` 两项 sampled RSS 上限统一为 **3221225472 B（3 GiB = 3 × 1024³）**，判定仍为 `<=`。owned/inner 域、0.5 s 采样目标、连续 Guardian 覆盖、worker 仅为 owned 子集、native maxrss 单列及 `memory_limit_kind=sampled RSS threshold, not hard allocation limit` 均不变。其他预算全部不变：command 240 s、output 33554432 B、start 13958643712 B、run free 8589934592 B、scratch 6442450944 B/abort 5905580032 B、Guardian 14400 s/owner 14430 s、offline 125 packages/7997 files/jobs1、唯一 PG owner。A4、v24、v15、M0 等其他版本/阶段的 `2147483648` 预算不适用本修约，保持原值。

历史 2 GiB 原证、失败、冻结计划、旧 reconciliation 与私有包不替换数字、不改 pins。原 `owned2407383040 B > 2147483648 B`、`worker2366685184 B` 等记录仍按其当时合同解释；原 failure `REJECTED_INCOMPLETE_ORIGINAL_PREFIX`、P STOP、Q NOT_TRIGGERED、FULL1/FULL2 LOCKED、B1 UNVERIFIED 均不因本修约改判。3 GiB 只前向适用于下一份 Oracle 具名计划界定的新批次；**不自动产生新 P 机会、不无限重试、不删除或放宽旧 Q 条件、不授予 FULL/release**。实现同步来源见修约 §4，当前 `NOT_IMPLEMENTED`。

## 10. E11 worker lifetime RSS 4GiB 修约（2026-11-18）

**M1-ADJ-E11-LIFETIME-RSS-4GIB-20261118 / DEV-M1-E11-LIFETIME-RSS-4GIB**：用户明确批准 E11 2→4 GiB 资源修约并继续 B1 收尾。[修约与 qualification 清单](../reviews/v25-m1-b1-e11-lifetime-rss-4gib-proposal-2026-11-18.md)记录具体两行差异与原证。

E11 SQL evidence RSS 指执行该调用的整个 worker 进程生命周期 `ru_maxrss`，在批准的 macOS CPython 运行时以字节计；上限为 **4294967296 B（4 GiB）**，仅值大于上限时拒绝。这仅前向 supersede §9 及 2026-11-14 修约中 A4 SQL evidence `2147483648` 声明与对应执行常量的“不变”约束。原周期及写后检查、180 s wall、512 MiB file、递归/native/origin/双扫描/O_EXCL/poisoning/restoration 和 validator 窗口不变；无环境开关、调用方覆盖或业务语义豁免。

B1 owned/inner sampled-current RSS 仍按独立的[2026-11-16 4 GiB 修约](../reviews/v25-m1-b1-rss-4gib-amendment-2026-11-16.md)执行；两个度量不能互代。新候选需新 source/受影响 pins、具名 frozen delta、qualification 和独立 review。旧失败/封存/输入不追溯改判，已消耗 run 不重用；本修约不授予 A4/B1/M1 验收，B1 UNVERIFIED、M1 INCOMPLETE。
