# pgwasm 1.0 设计方案 —— PostgreSQL 库内 WASM Component 执行引擎

日期: 2026-12-03（2026-12-03 再按 arXiv 2608.25512v1 与 v26 独立审查修订；同日按论文启发 Oracle 裁决吸收修订：§3.1 恢复域、§5 收窄代数、§7 逐调用授权、§13 对照表；同日新增 §15.5 git 仓形态裁决、§15.6 命名裁决 `pgagent_wasm`） · 状态: 设计稿（未裁决） · 关联: `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md`（组合面）、`v26/spikes/swift-embedded-component/`（Swift 路线最小可行性 spike）

## 0. 命名与定位声明

**pgwasm 1.0 不是 pgwasm 0.1.0 的 fork，也不是其延续。** 0.1.0 是单人原型；固定提交解剖与 v26 独立审查确认的承重风险是：Store+Instance 池跨调用保留 guest 内存、实例 release/poison 决策不看 PG 事务最终 commit/abort、成功调用留下的污染可服务后续调用、跨后端失效不完整（来自 2026-12-02 调查）、线程/engine/pool/AOT 状态的进程生命周期不能假定可跨 fork 继承、capability enforcement 未闭环、AOT 路径未建立 source/cwasm/engine/compiler/approval 信任链。本设计以新扩展边界从零开始；0.1.0 只作为反例库和选择性参考（catalog 形状、WIT/type mapping、fixture/构建配置、pgrx+wasmtime 可行性线索），不继承其运行时状态模型、开放 linker、前缀 SQL 闸门或动态 trampoline 开户方式。「1.0」意指**第一个以生产语义为目标设计的版本**。

**pgwasm 1.0 是什么**：PostgreSQL 扩展形态的 WASM Component Model 执行引擎，是 r2 组合面（fiber registry/pin/逆账本/调用演算）的**库内纯计算 fiber body 执行层**。在严格限定的 zero-import、纯计算、outcome/effect journal 同事务提交的 wasm 路径内，它分别消解三类问题：**同一 attempt/step 之间不再有可污染的 guest 内存**（对应 L5 的库内部分）；**纯计算 outcome 与账本同事务，不存在外部执行—DB commit 原子性窗口**（对应 L2 的库内纯计算部分）；**没有常驻 provider 进程需要 spawn/kill 建模**（对应 L7 的库内部分）。这些表述不覆盖 process body、外部 IO、host 分配资源或对端服务；那些仍由 r2 §7 的 execution/attempt/idempotency/fencing/unknown 协议处理。

**pgwasm 1.0 不是什么**：

- 不是多租户 hostile-code 平台。崩溃爆炸半径是整个数据库实例，因此只承载**经批准的受信制品**——这与 v24/v25 的批准制模型一致，不是削弱。
- 不是通用 UDF 框架。唯一执行语义是 r2 的**纯步进函数**（§3），不为任意 SQL 函数后门开户。
- 不依赖 pgwasm 0.1.0 上游的任何发布节奏。
- 不把 fresh instance 当成外部 IO、外部进程或跨系统 compensation 的解决方案。

## 1. 设计约束输入（事实、推断与待验证证据分开）

| 编号 | 约束/证据 | 证据等级 |
|---|---|---|
| C1 | PostgreSQL 错误经 siglongjmp 跳帧；穿透 Rust/wasmtime 栈帧可能跳过析构、锁和运行时清理，必须按不可接受的跨帧错误处理 | PG 内核机制事实 + 工程推论 |
| C2 | host import 内层开子事务 + PG_TRY/PG_CATCH，错误转普通值，最外层才 ereport，是 plpython/plv8 类扩展的成熟方向；具体 Rust 实现仍须故障矩阵证明 | 成熟模式，不等于本实现已安全 |
| C3 | work_mem/statement_timeout 管不住 guest 内存与 CPU；fuel + epoch interruption + ResourceLimiter 是必要防线，但不覆盖 embedder 分配、编译、实例化、host SQL、序列化和进程 RSS | 必要但不充分 |
| C4 | wasmtime 微秒级实例化和 spike 的 ~102µs fresh instantiate+call 只能作为**最小样例本地观测**；不能外推 PG 内 Rust host、真实组件体积或生产延迟 | 待独立复跑/分布测量 |
| C5 | Embedded Swift + 手写 canonical ABI glue 可产最小 zero-import 组件；不证明 Foundation、Codable、完整标准库或真实 RepoPrompt 模块可迁移 | 最小可行性证据 |
| C6 | WASI 0.2 pinned 是阶段性 ABI 收缩决策；WASI 0.3.0 已发布，必须写明兼容、升级和回滚政策，而不是把 0.2 描述为唯一或永久稳定层 | 版本政策义务 |
| C7 | v24/v25 不变量：制品不可变+批准制、descriptor/digest 多方比对、插件不持 PG 凭据 | 既有设计约束 |

## 2. 范围与非目标

**范围**：单 PostgreSQL 扩展；WASI 0.2 pinned 自定义 world；纯步进函数执行；事务内嵌套调用；catalog/制品治理；端到端资源预算；确定性重放支撑。

**非目标**：WASI 0.3 async 的首批实现；共享内存跨后端预热的实例缓存（0.1.0 的 fork 悖论教训）；多版本并存热升级（由 r2 生命周期面负责，引擎只执行）；任何网络/文件系统 host import（capability 全关是默认值，例外由组合面显式裁决而非引擎开口）；任意动态 SQL 通道。

## 3. 核心执行模型：纯步进函数

### 3.1 步进语义

一次执行 = 一次 `execution_id + attempt` 的唯一尝试：

```
step(envelope: bytes) -> result<outcome: bytes, error: typed_error>
```

- **fresh instance per step and per attempt**：同一 `execution_id` 的不同 `attempt`，以及同一 fiber 的不同 step，绝不共享可变 guest Store/Instance。可共享的只有不可变 Engine、Component 和经过验证的编译缓存；即对任意 `a ≠ a'`，`MutableGuestState(e,a) ∩ MutableGuestState(e,a') = ∅`。
- **重试不复用实例**：成功、业务错误、guest trap、host error、SQL ERROR、QUERY_CANCELED、事务 abort 和进程崩溃后，任何重试都必须重新实例化。
- **WASI 全关**：P0 实例不链接任何 wasi:* 接口。spike 只证明最小 zero-import 组件可构建可运行，不证明完整语言生态可迁移。
- **无 emission 能力**：组件不能直接发事件/写库/联网。P0 的一切对外作用只能经返回的 outcome 由 host（组合面）裁决与记账；P1 若开放受控 `invoke/query`，也只能通过 host 签发的不透明句柄进入经批准的回调。无论哪种路径，effect 事实的产生权在 host，不在 fiber。
- **恢复域的精确边界（2026-12-03 吸收修订）**：丢弃实例只回收**实例私有状态**——guest 线性内存、表、全局变量。host 写入、经 `invoke/query` 逃逸的句柄效果、已返回并记账的 outcome 不随实例消失，它们的逆义务照旧归组合面逆账本/compensation 纪律。换言之：guest 内存走 derived realization（恢复 = 丢弃，无需逆条目）；宿主 effect 走 in-place realization（必须有逆描述符）。空逆只允许给经验证未逃逸的实例状态；不得把「fresh instance」读成 wasm 路径一切恢复问题的答案。

### 3.2 实例成本与预编译

fresh-per-attempt 的经济性依赖于预编译和实例化成本，但当前数字只是待复跑证据，不进入工期承诺。配套设计：

- **模块预编译**：制品安装时编译为 wasmtime 序列化 artifact（`.cwasm`），与完整信任链绑定存入 catalog；加载 = mmap + deserialize，规避每次编译。
- **不池化 Store/Instance**：池化的是**编译产物**（只读、无状态），不是执行状态。实例状态根本不存在复用，于是「事务 abort 不回滚 WASM 状态」「污染实例回流」两类问题在设计上不存在。
- **每后端模块缓存**：编译产物缓存于 backend 进程本地（非共享内存），以 `(cwasm_digest, engine_fingerprint)` 为键；catalog 失效通知经行版本比对在每次调用前廉价核对。不碰 postmaster fork 共享内存，避免把 engine/pool/ticker 生命周期假定成可跨 fork 继承；该模型仍由 §10 生命周期矩阵验证。

### 3.3 与 PostgreSQL 事务的关系（承重墙）

- 步在**调用者的事务内**执行。wasm→wasm 嵌套调用共享同一事务：成功路径的 effect/逆/receipt 同事务提交；外层事务 abort 时整链回滚。该强结论仅限 zero-import 或受控 query/invoke 的库内纯计算路径；process body、外部 IO 和对端服务不适用。
- 嵌套调用的物理路径是 guest→host callback→`execute_step`→guest。P0 禁止该重入；P1 只有在嵌套深度、锁顺序、预算继承、子事务错误边界和连续错误后的 backend 存活矩阵通过后才可以开放。若矩阵失败，组合面必须降级到 process executor 或步级编排。
- 子步 trap/业务错误是独立 attempt 的失败：其子事务内局部 effect 回滚，typed error 可返回父步；父步是否继续属于组合语义，不由引擎强迫。失败 attempt 的诊断 receipt 必须写在其内部错误边界之外、外层事务之内。取消/FATAL/外层 PG ERROR 不适用此规则，按 F5 处理。
- 事务 abort：因为 fiber 无跨步 guest 状态、所有可变权威状态必须 reify 为 DB 行（组合面义务），abort 回滚权威事实；guest 内存随步消亡。host 分配、子事务、锁、Wasmtime Store 和错误路径清理仍必须由 §4 防火墙与 §10 故障矩阵证明。
- 嵌套深度有界（配置上限），防自引用无穷递归；深度计入预算。

## 4. siglongjmp 防火墙（C1/C2 的直接翻译）

这是引擎生死所在，单列一节。

**规则 F1**：PostgreSQL 的 `longjmp` 永远不得穿透 wasmtime/Rust 栈帧。所有可能 PG-errexit 的操作（SPI 调用、内存上下文分配、锁等待）只能发生在受控边界内。

**规则 F2**：host import 的实现遵循统一模式——内部子事务 + `PG_TRY`/`PG_CATCH` 捕获，错误复制到稳定内存并转普通返回值/陷阱码穿过 WASM 边界；只有在引擎最外层入口（SQL 可见的调用点）才允许 `ereport`。内部子事务是错误边界，不是另起独立数据库连接；调用栈、事务栈、快照和锁所有权必须在实现文档中画出。

**规则 F3**：禁止依赖 Rust 析构做 PG 资源清理。PG 侧资源（快照、子事务、pin）用显式状态机管理，在 PG_CATCH 路径显式回收。Rust 侧 panic 一律 catch 在引擎边界内转陷阱，绝不 unwinding 进 C 帧。

**规则 F4**：引擎入口全路径有「唯一 outer boundary」——SQL 调用点持有 PG_TRY，内部任何层级不得直接 ereport。这条可评审、可测试（注错测试矩阵 §10）。

**规则 F5**：`QUERY_CANCELED`、`statement_timeout`、FATAL、postmaster/backend 退出信号和外层事务 abort 不是普通 guest 业务错误。它们可以在最窄 C 边界内被暂时捕获以完成清理，但清理后必须由最外层重抛或使外层事务失败；不得包装成可被 guest 或父步吞噬的 outcome error。普通约束冲突、类型错误、权限错误与 guest trap 才属于可返回的 typed error 域。

## 5. 资源治理（必要三件套 + 端到端预算）

Wasmtime ResourceLimiter 只限制 Store 相关资源增长，不代表 Store 全部内存，也不跟踪 embedder 自己的分配；epoch interruption 还需要安全的 epoch 推进机制。因此三件套不是完整资源治理。一次步进必须携带端到端 `budget_context`：

```text
budget_context = {
  wall_clock_deadline,
  fuel_limit,
  guest_memory_limit,
  table_limit,
  host_sql_time_limit,
  host_sql_row_limit,
  host_sql_bytes_limit,
  input_bytes_limit,
  output_bytes_limit,
  compile_time_limit,
  instantiation_time_limit,
  serialization_bytes_limit,
  max_nesting_depth
}
```

| 资源 | 机制 | 说明 |
|---|---|---|
| CPU | fuel 计量 + epoch interruption（后者需通过 §10 生命周期 spike） | fuel 给出确定性上限；epoch 是兜底，不替代 host import 内 deadline |
| guest 内存/表 | ResourceLimiter + 实例内存硬顶 | 初始内存、linear memory、table 都计入 |
| host/序列化内存 | 显式字节帽 + PG memory context 审计 | embedder 分配不受 ResourceLimiter 覆盖 |
| 栈/嵌套 | wasmtime 栈上限 + host import 递归深度上限 | 嵌套调用深度显式计数 |
| host SQL | time/rows/bytes 三重硬帽 | query import 的每次调用单独计量并计入总预算 |
| 输入/输出 | input/output/serialization bytes 硬帽 | 超大结果不得借 query log 或 receipt 绕过 |
| 编译/实例化 | compile/instantiation time 硬帽 | 编译队列长度和并发编译数也必须有帽 |
| 进程总量 | backend RSS 观测帽 + 活跃实例/排队调用帽 | 防止每个调用都“合规”但 backend 整体失控 |

预算由 pg_cordis 下发但由 pgwasm 强制执行；超限产生标准 typed error 和审计事件。预算语义与 v24/v25 claim/budget 对齐：一次步进消耗声明在 receipt 中记账，超限是「预算耗尽」不是普通业务错误。

**嵌套收窄代数（2026-12-03 吸收修订，Oracle 裁决承重项）**：嵌套调用中父步向子步传递的 budget/capability 上下文，收窄语义是 **meet（交/取小）而不是覆盖**——capability 集合取交集、deadline 取较早值、各类字节/行/时间帽取较小值、子调用实际用量计入父级余额。不得采用 right-biased 覆盖代数：覆盖语义下多个各自「合法」的子调用可以合谋耗穿父预算。子步不得借任何通道获得比父步更宽的预算或能力；相等是上限，收窄是常态。

**epoch 推进的显式裁决**：P0 不在 postmaster 初始化 engine 或线程；engine 每 backend lazy 创建。若启用 epoch，epoch ticker 只能是 backend-local、生命周期明确、不调用 PG API 的受控线程，并且必须先通过 preload、fork、backend 首载、正常退出、ERROR、FATAL、backend crash、postmaster restart、并发 backend 和 join 的 spike 矩阵。若该模型不能证明安全，P0 不得暗地依赖 epoch，也不得声称 `wall_clock_deadline` 在 guest 连续执行期间可强制生效：zero-import 组件没有 host 调用点可检查 deadline，fuel 也只限制指令工作量不限制墙钟时间。此时 P0 只能接受「取消/超时延迟上界由 fuel_limit 的标定执行时间给出」这一降级语义，或把需要硬墙钟 deadline 的执行降级到外部 executor；若产品要求库内硬 deadline，epoch/替代中断机制 spike 就是 P0 前置条件。

## 6. Host ABI 与 WIT world

### 6.1 world 形状（v1 pinned）

最小面、bytes-in/bytes-out——spike 证明这个形状让手写 ABI 有界（最小样例约 150–180 行 C glue）：

```wit
package pgagent:fiber@0.1.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
  // 后续版本增量（host import 侧）:
  // import invoke: func(capability-handle, op, payload) -> ...
  //        —— host 签发的不透明能力句柄; 引擎不解释 fiber/target/episode
  // import query: func(query-handle, params) -> result<list<u8>, string>
  //        —— 预注册只读查询句柄, 同事务快照执行 (见 §6.3)
  // 不提供 fiber/cell/listener 等组合概念专属 import；这些语义全部由
  // pg_cordis 在 capability/query 回调层解释。
}
```

### 6.2 ABI 纪律

- canonical ABI 版本与 world 版本**钉死在设计时**，不追上游演进。spike 实证：扁平化多值返回是「callee 自分配返回区、返回单 i32 指针」（wasm-tools 1.263 实测），不是调用方传 ret_area——此类细节以 wasm-tools 校验为准，逐一锁定。
- envelope/outcome 的**内部序列化格式是组合面契约**，与 ABI 无关（CBOR/JSON 待定，但 canonical 化必填：键序确定、无浮点模糊、NaN 规范化）。
- 未知 export/import 一律拒绝装载（封闭 schema，v25 descriptor 纪律的延续）。
- WASI 0.2 pinned 是阶段性政策：任何 WIT world、工具链、canonical ABI、组件适配器升级都必须产生新 abi/version 向量、兼容矩阵、测试向量和回滚路径；WASI 0.3 的存在不自动扩大攻击面。

### 6.3 数据供给两模式（2026-12-03 修订）

全数据库化架构（底座设计 §1 事实 1）下，fiber 的输入是 DB 驻留关系数据而非文件。两种合规供给机制：

1. **feed 模式**：host 在步前把数据装入 envelope。适合小规模、host 可预知的输入。自包含性最好——重放只需 envelope。
2. **query import 模式**：受控只读查询接口，fiber 在**同一事务快照**内自行拉取。适合大范围关系扫描（如全库 AST 遍历、跨文件引用闭包）。语义约束：
   - **只读**：写操作无此通道（写是 effect，归逆账本/compensation 纪律）；
   - **同事务**：查询在调用者事务快照执行，一致性由 PG 快照隔离保证；内部子事务只作错误边界，不是独立连接或独立事务语义；
   - **预注册查询句柄**：不允许任意 SQL 文本。每个句柄绑定批准 digest、SQL 解析结果、参数 schema、返回 schema、行/字节/时间帽、执行身份、search_path、RLS/隔离要求和审计归属；guest 只能提供类型化参数；
   - **拒绝动态危险面**：多语句、数据改写 CTE、volatile/危险函数、序列写入、未声明身份切换和超大结果一律失败关闭；
   - **query log**：每次查询的请求与结果摘要写入 receipt（§8），是重放证据的组成部分；
   - **不到达 DuckDB**：组合事务不跨库（底座设计裁决 D2），查询目标仅限 PG 内数据。DuckDB 派生扫描数据须经 ingestion reify 或步前 feed 进入组合视野；
   - host import 的实现遵循 §4 siglongjmp 防火墙（SPI 调用在 PG_TRY 内；普通 SQL 错误转 outcome error，取消/FATAL/外层 abort 按 F5 重抛）。

`query` import 是否进 world v1 或作为 v1.1 增量，仍取决于 P0 防火墙与注册权限 gate；倾向 P1 与嵌套调用同批引入，因为纯 feed 模式对大范围扫描输入不经济。

## 7. 安全与 confinement

- **capability 默认全关**：P0 无 WASI、无 host import 超出 world 声明。zero-import 是基线；任何未声明 import 出现在制品审计中即拒绝。
- **制品信任链**：制品不可变、批准制、安装时 digest 核验。catalog 必须把逻辑制品身份与 build 绑定分开，同时把 `source_digest`、`cwasm_digest`、`engine_fingerprint`、`compiler_options_digest`、`approval_id` 与 `build_attestation_id` 连成可验证链；兼容性回答「当前 Wasmtime 能否安全反序列化」，真实性/批准性回答「该制品是否由已批准源和配置产生」。二者不得混为一个 engine 自比 hash。
- **反序列化失败关闭**：`.cwasm` 加载路径必须在最小权限、可失败关闭边界内；篡改 source、cwasm、engine fingerprint、compiler options、approval 或 build attestation 任一环节都拒绝。
- **callback 注册是特权安装操作**：普通数据库用户不得注册任意 SQL 函数后取得 host 能力。安装期回调、会话期执行上下文和单次调用 capability 必须区分，并用 backend-local、不可伪造的上下文令牌绑定；SQL 函数名本身不是授权凭据。所有 callback 必须定义重入规则、search_path、执行身份、row security、错误码和审计归属。该威胁模型未闭环前，host import 不得开放。
- **宿主分发的逐调用授权（2026-12-03 吸收修订，Oracle 裁决承重项）**：P1 的 `invoke` 是通用 bytes 通道，组件的 WIT 声明因此不再有区分度（每个组件的 import 列表都一样）——能力边界完全转移到运行时，运行时校验就必须写成显式纪律：`invoke` 载荷内凡能选择宿主能力的 op/操作码，必须在 host 分发点**逐调用**对照该 artifact 已批准且本步上下文已授权的能力集校验，默认拒绝；一个通用 import 绝不构成对所有宿主操作的授权。WIT world 描述的是接口边界，不自动表达授权、资源范围或预算——这三者由 capability 上下文按 §5 的收窄代数携带。
- **陷阱隔离**：wasmtime trap 是可恢复的引擎内事件（转 outcome error），不是进程事故；但引擎自身 bug 可 crash backend 乃至集群（C-级别风险）——因此受信批准制是硬性前提，且保留「外部 executor 降级通道」给更低信任层级（§12 路线）。
- **凭据**：插件不持 PG 凭据（C7 自然成立——它根本没有独立连接能力）。

## 8. 确定性与重放（query-log 证据）

目标：相同批准制品 + 相同 ABI + 相同输入 + 相同 query-log/快照证据 → bit 级相同输出，可验证。

- 禁时钟/随机数 import（world 不提供，结构性达成）。
- NaN 规范化、燃料确定性计数。
- 重放证据：receipt 记录 `(artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, approval_id, build_attestation_id, abi_version, execution_id, attempt, input_hash, output_hash, fuel_consumed, budget_usage)`；审计方可独立重算比对。这使 r2 的「确定性重放」从论文义务变为可执行 gate。
- **query-log**：使用 query import 的步，receipt 追加每次查询的 `(query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)` 序列。PostgreSQL 导出快照只在原事务存活期间可用，不能当作可持久引用；`snapshot_evidence_digest` 只是该次快照证据摘要，全档重放所需等价快照必须由重放环境另行构造或显式导入。重放验证分两档：
  - **快速档**：独立重放器以 query log 为虚拟数据源重算步逻辑，比对 output_hash——不需要数据库；
  - **全档**：在等价 DB 快照上重放整步，比对 query log 本身——验证查询层行为。
  receipt 体积按 row_count/bytes 有界，超阈值时降级为 result_hash 摘要 + 物化外存引用；不得因此绕过 output bytes 帽。

## 9. SQL 接口与 catalog 形状（机制/策略倒置）

借鉴 0.1.0 的方向性正确点（catalog 形状），重设计为**机制层最小面**：

```
pgagent_wasm.artifact(
  artifact_digest,            -- 逻辑制品身份: 承诺 source_digest 与 canonical descriptor
  source_digest,
  source_blob 或不可变外部引用,
  descriptor jsonb,
  descriptor_digest,
  status
)
pgagent_wasm.artifact_build(
  artifact_digest,
  engine_fingerprint,
  compiler_options_digest,
  cwasm_digest,
  cwasm bytes 或受保护引用,
  build_status,
  PRIMARY KEY (artifact_digest, engine_fingerprint, compiler_options_digest)
)
pgagent_wasm.artifact_approval(
  approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, ...
)
pgagent_wasm.artifact_build_attestation(
  attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest,
  artifact_approval_id, builder_identity, created_at, ...
)
pgagent_wasm.execute_step(
  artifact_digest,
  abi_version,
  input bytes,
  execution_id,
  attempt,
  budget_context,
  capability_context          -- 逻辑参数; 实际可经受信会话状态传入
) -> outcome                  -- 通用执行原语（唯一 outer boundary）
pgagent_wasm.register_callback(hook text, sql_function regproc, approval_id, ...)  -- 特权安装操作
pgagent_wasm.step_receipt(...)                                                     -- 记账写入（由 host 驱动）
```

`artifact_digest` 是**逻辑制品身份**，只承诺 source/descriptor 这类不随本机引擎升级而变化的事实（canonical 编码在 P0 接口合同中钉死）；编译绑定不塞进该身份，否则每次 Wasmtime 安全升级都会无意义地改变制品身份并迫使重放证据失效。`artifact_build` 把同一逻辑制品在某个 `engine_fingerprint + compiler_options_digest` 下的 `cwasm_digest` 单独固定；`artifact_approval` 批准逻辑制品及策略版本。执行前必须同时验证：(a) artifact 已批准且 abi/descriptor 匹配；(b) 当前 engine/compiler 组合存在受信 build；(c) `artifact_build_attestation` 把该 build 的 `.cwasm` digest、engine fingerprint、compiler options 显式绑回有效 `artifact_approval` 与 builder 身份；(d) source digest 与 catalog 全链一致。若工具链通过 reproducible-build 验证，attestation 可由独立重算刷新；否则它只是受控构建证据，不得宣称任意环境可重建。兼容性回答「当前 Wasmtime 能否安全反序列化」，真实性/批准性回答「该制品是否由已批准源和配置产生」，二者不得混为一个 engine 自比 hash。

**机制/策略倒置（修订核心）**：初稿此处写作 `invoke(fiber_ref, ...)`——`fiber_ref` 是组合概念，把策略渗漏进了引擎层，与分层铁律矛盾。修订后：

- 引擎只提供 `execute_step` **通用执行机制**——它不知道 fiber、pin、逆账本、路由、target 或 episode 的存在；
- host import 的 `invoke`/`query` 回调只能转发到**经特权注册、带批准链和授权上下文的 SQL 函数**；策略实现（pin 解析/committed view/预算扣减/逆记账）由 pg_cordis 层以普通 SQL 函数提供并注册——这些函数在同事务内执行，事务共享性质不受分层影响；
- 倒置的审计红利：§10 验证矩阵可脱离任何组合 schema 独立运行（引擎的 zero-import 纪律与机制正确性自足）；组合面的演算 gate 对着稳定机制接口检验。

不变的分工：装载/卸载/重载是 SQL 一等公民，但**生命周期语义不归引擎**；引擎不暴露「任意 SQL 函数创建」接口——防止绕过组合面直接开户。`execute_step` 的调用权本身就是能力：不经组合面路由的直接调用在受信部署中应限于管理角色（pgagent_wasm_loader），编排流量永远经 pg_cordis 路由层；角色边界与审计日志形状是 P0 关闭项，不是后期易用性优化。

## 10. 验证矩阵（P0/P1 必跑，不限于此）

| 场景 | 期望 |
|---|---|
| host import 内 PG 错误（约束冲突、类型错误、权限错误） | 转 outcome error，事务可选继续；不跳帧 |
| `QUERY_CANCELED` / `statement_timeout` | 仅在最窄 C 边界内临时捕获以清理；随后最外层重抛或事务失败；不得成为 guest/父步可吞噬的 outcome error |
| SPI 连接失败 / SPI 调用 nested error | 子事务正确回滚，错误码/SQLSTATE 保留，backend 存活 |
| host callback panic | 引擎边界捕获，不 unwind 进 C 帧；backend 后续查询可用 |
| guest trap / guest 业务 error | 转 outcome error；不复用实例 |
| guest 死循环 | fuel 耗尽陷阱 → 预算耗尽 receipt |
| epoch 超时（若启用） | 同一 typed error 语义；ticker join/退出无死锁 |
| guest 内存爆炸 / table 爆炸 | ResourceLimiter 拒止 → 预算耗尽 receipt |
| 输入/输出/序列化超限 | 失败关闭，标准错误码和审计事件 |
| 编译/实例化超时或过大 | 编译队列拒绝或失败关闭，不阻塞 backend |
| 事务 abort 夹在嵌套调用中 | 全部权威事实回滚，无 WASM 侧可观测残留 |
| rollback 后重试同一 execution 的新 attempt | fresh Store+Instance；guest 全局计数器/内存不继承 |
| 嵌套 guest→callback→guest（P1 gate） | 深度/预算/锁顺序继承正确；连续嵌套 ERROR/trap/cancel 后 backend 存活；未通过前该能力保持关闭 |
| 子步业务失败 | 子 attempt 局部 effect 回滚；诊断 receipt 写在外层事务；父步按组合语义处理或传播 |
| 多 key 嵌套调用 | 按 canonical key 顺序取锁；锁等待/死锁转 typed error，不残留锁或子事务 |
| 连续多轮 ERROR/trap/cancel | backend 存活，锁/子事务/内存上下文无残留 |
| digest/source/cwasm/engine/compiler/approval/build attestation 任一篡改或错配 | 装载或执行前拒绝 |
| preload、fork、backend 首载、正常退出、FATAL、backend crash、postmaster restart、并发 backend | 无死锁、use-after-free、信号重入或无法 join；失败则禁用 epoch/缩小能力面 |

## 11. 语言 onboarding 管线

| 语言 | 路线 | 状态 |
|---|---|---|
| Rust | cargo-component（WASI 0.2 一等） | 直接 |
| Swift | Embedded Swift + 手写 glue（最小 spike）/ full Swift Wasm（独立 spike） | 最小可行性有本地证据；真实迁移未验证 |
| Go | TinyGo（有坑） | 可评估 |
| JS/TS | jco | 可评估 |
| Python | componentize-py（重） | 不优先 |

每个语言一条「golden vector」流水线：固定输入 → 固定输出 hash，进 CI。Swift 的体积/延迟数字必须附工具链、SDK、target、优化选项、strip 设置、glue 版本、component 包装版本、host 绑定和分布数据，否则只标为最小样例本地观测。

## 12. 分阶段路线

- **P0 引擎内核**：zero-import、纯计算、单步、fresh Store+Instance per step/attempt、WASI-off linker、fuel/ResourceLimiter/端到端预算、siglongjmp 防火墙、catalog 最小信任链。gate：§10 矩阵中 P0 项全绿。
- **P1 受控 host import**：`invoke` 与预注册 `query` 句柄同批评估。gate：callback 权限威胁模型、query 行/字节/时间帽、RLS/身份/search_path、错误边界矩阵全绿后才开放。
- **P2 确定性重放**：receipt hash 链 + 独立重放器。gate：重放比对零漂移。
- **P3 语言管线**：Rust 先行，Swift embedded/full-wasm 分路线 spike 后裁决。
- **平行 fallback**：低信任制品或外部 IO 走外部 executor/process body——组合面语义同一，但引擎不背不可信代码，也不把外部 compensation 伪装成数学逆。

## 13. 与 0.1.0 的缺陷对照（每条刻意反向）

| 0.1.0 缺陷 | 1.0 对策 |
|---|---|
| Store/Instance 池跨事务泄漏 | 不池化执行状态；fresh-per-step/per-attempt |
| abort 不回滚 WASM 状态 | 无跨步 guest 状态可回滚（恢复域边界见 §3.1：仅实例私有状态，宿主 effect 逆义务照旧）；权威状态全 reify，资源清理由防火墙矩阵验证 |
| 成功调用后的污染实例可回流并服务后续调用 | 实例不复用；重试必须新 attempt 新实例 |
| engine/pool/ticker 的进程生命周期不可假定跨 fork 继承 | 不碰共享内存 preload；每后端本地缓存；epoch ticker 生命周期先 spike |
| capability 空洞 | zero-import 基线 + 封闭 world + 装载审计 + 特权 callback 注册 |
| AOT 校验缺失 | source/cwasm/engine/compiler/approval/build-attestation 全链校验 |
| 无 siglongjmp 纪律 | §4 五条防火墙规则 + §10 故障矩阵 |

## 14. 未决项

- **E1**：引擎实现语言 pgrx(Rust) vs 纯 C 扩展。倾向 pgrx（wasmtime 是 Rust），但 panic/longjmp 边界需要 §4 的显式纪律，工作量集中在边界层。
- **E2**：envelope 序列化格式（CBOR vs JSON canonical）——影响所有语言管线，宜早钉。
- **E3**：`invoke`/`query` 是否同批进 P1——原则同意同批评估，但任一未过权限/防火墙 gate 不得开放。
- **E4**：epoch 推进机制——backend-local ticker、其他 watchdog 或完全不用 epoch，必须由 §10 生命周期 spike 裁决；不得用纸面线程方案带过。

## 15. Packaging 裁决：单独成库与信任边界（2026-12-03 新增）

**裁决：pgwasm 是独立的 native PostgreSQL 扩展，不与组合面一体化。** 论证与结构如下。

### 15.1 为什么分离

pgwasm 与 pg_cordis 有不同的信任级别与变化节奏，一体化强制捆绑评审：

| | pgwasm | pg_cordis |
|---|---|---|
| 本质 | **机制**(mechanism) | **策略**(policy) |
| 形态 | native 扩展（pgrx/C） | **纯 SQL 扩展**（无 native 代码） |
| 内容 | step 执行原语、资源治理、siglongjmp 防火墙、制品验证、host ABI 传输层 | fiber registry、pin/committed view、逆账本、生命周期九规则、调用路由 |
| 变化节奏 | P0–P3 后趋近冻结 | 随 r2 数学演进持续生长 |
| 升级性质 | 二进制替换，最重评审 | schema migration，可在线修复 |
| 崩溃影响 | 实例级（固有） | 数据逻辑级（可回滚） |

一体化的真实代价：每次组合面数学演进（稳态调用演算尚未验证、operation 分类可能修订）都迫使重新评审/构建/部署最危险的二进制——评审面无谓放大，迭代速度被引擎谨慎拖死，引擎稳定性被逻辑层演进污染。

### 15.2 关键认识：组合面不需要 native 代码

fiber registry、逆账本、pin 解析全是关系逻辑——schema + SQL 函数 + 约束完整承载。pg_cordis 作为 PG 扩展打包（pgxs + 版本化迁移脚本）是为了迁移纪律，不是因为需要 C。

### 15.3 版本协同与诚实代价

- pg_cordis control 文件可声明 `requires = 'pgagent_wasm'`（命名裁决见 §15.6；写 `pgwasm` 会错误声明依赖上游原型扩展），但 PostgreSQL control 文件的 `requires` 只列扩展名，不能表达版本区间；版本兼容检查必须放进 pg_cordis 安装/升级脚本，在脚本中读取 pgagent_wasm 的 `extversion`/能力表并按显式兼容矩阵失败关闭；
- 反方观点「一体化保证测试过的版本组合」由依赖声明 + 安装期版本检查 + CI 组合矩阵等价覆盖；
- 「嵌套调用同事务」是运行时耦合而非部署耦合——跨扩展 SQL 函数依赖在 PG 是一等公民；
- 分离的另一收益是对未来自己的纪律：一体化会诱发在 native 层写「就这一次方便」的组合逻辑 shortcut，分层铁律随时间腐蚀；物理分离堵死这个诱惑。

### 15.4 P0 关闭项

- callback 注册的安全面：谁有权 register/replace 回调，必须与 artifact 批准同级审批；需定义上下文令牌、重入、search_path、执行身份、RLS、错误码和审计归属。**未关闭不得开放 host import。**
- `execute_step` 直调的角色边界与审计日志形状。**未关闭不得进入联调。**

### 15.5 git 仓库形态裁决（2026-12-03 新增）：合仓开发、触发器提取

**裁决：本引擎在 pg-agent 仓内合仓开发，不在现阶段独立 git 项目；待提取触发条件命中后，以 subtree 提取为独立仓。**

理由：

- **git 分仓是治理边界，不是承重边界。** 承重边界是制品边界（独立扩展二进制 + 独立版本号）、部署边界（PG 内两个扩展的升级本来就不原子——这在合仓时也存在）、合同边界（`execute_step` 签名 / schema / typed error 分类 / receipt）。git 仓随时可分：子树自包含则 `git filter-repo` 提取后历史完整保留。在最高搅动期用最高成本的协调机制守最不承重的边界，是本末倒置。
- **合同必然被实现证伪。** P0/P1 阶段 siglongjmp 防火墙、嵌套重入矩阵、epoch spike 任一跑不顺，都会回头改 `execute_step` 语义或预算形状——合同 v1 在实现完成前一定是错的几个版本。合仓改合同是顺手的事；分仓后每次都要走完整变更协议，而在没有任何外部依赖者时，这套协议的价值为零——是为不存在的观众表演治理纪律。
- **集成验收是现阶段的真 gate。** 底座设计 §10 北星第 3/6/7 条全是跨层端到端场景，合仓单一 CI 管线跑它们是免费的；分仓后要先搭跨仓制品 pin/构建矩阵才能跑同样的东西。

**合仓期间三道纪律**（抵消 §15.1 已点名的 shortcut 腐蚀风险——一体化诱发 native 层写「就这一次方便」的组合逻辑，分层铁律随时间腐蚀）：

1. **仓中仓目录结构**：引擎 native 代码自包含子树（独立 Cargo.toml、独立构建），不 import 任何组合面代码；pg_cordis 纯 SQL、对引擎零源码依赖——它在源码层面只引用合同文档。子树从第一天当「仓中仓」对待，未来提取是机械动作而非架构手术。
2. **合同 artifact + CI 检查**：`execute_step` 签名、WIT world、budget/receipt schema、typed error 表提取为独立版本化合同文档（分仓前的充分准备，分仓后原样沿用）；**native 代码出现 fiber/episode/pin 等组合概念字样即 CI 红**——这是机制层对组合语义零知识的字面验证。
3. **运行时协商第一天就写**：extversion/能力表/兼容矩阵失败关闭（§15.3）。它不是分仓后的需求，是 PG 扩展升级不原子的运营现实，合仓也躲不掉。

**提取触发器**（任一命中即启动提取；均不命中则永远合仓也是合法终态——PostGIS 家族多扩展单仓长期健康，分仓是治理工具不是架构美德）：

1. 合同连续无破坏性变更达到明确窗口（建议 P1 完成后两个月）——证明界面猜对了；
2. 出现第一个 pg-agent 之外的使用者或重用意图——治理观众真实存在；
3. wasmtime CVE 响应需要独立发布节奏——安全公告不等组合面演进节奏；
4. 评审面痛苦实测出现——组合面每次数学演进被迫重审 native 二进制，或引擎稳定性被逻辑层演进污染成为事实而非预测。

### 15.6 命名裁决（2026-12-03 新增）：`pgagent_wasm`

**裁决：正式扩展名为 `pgagent_wasm`**——control 文件、shared library、`CREATE EXTENSION`、catalog schema（§9 已在用）同一身份。

证据与排除（2026-12-03 实际核查）：

- **`pgwasm` 被上游占用**：jnicholls/pgwasm 0.1.0——即本文 §0 明确不继承的解剖对象——且已进 PIGSTY 扩展目录（`pig install pgwasm`，PG 14–19 全系打包）。用此名则 `CREATE EXTENSION pgwasm` 与上游直接撞车，部署侧无法区分；
- **`pg_wasm` 同样已被占用**：PG 生态已存在另一个 `extname = 'pg_wasm'`（0.4.x，schema 为 `wasm`）的扩展；且它与 pgwasm 仅差一个下划线，三方混淆，运维与文档层面长期受罪；
- **`pgagent_wasm` 无冲突且天然一致**：§9 catalog schema 已经是 `pgagent_wasm.artifact/artifact_build/...`，扩展名/schema/control/二进制/文档引用同一字符串，明确归属 pgagent 项目族，不与任何既有 PG 扩展撞名（冻结前仍须按 PGXN/pig 目录复核一次，作为发布义务）。

文档称呼约定：本文及关联设计稿中「pgwasm 1.0」作为**设计线称呼**保留（dated artifact 的历史连续性）；一切 SQL 可见面、制品、control、schema、仓中仓目录名一律 `pgagent_wasm`。
