# Agent 底座设计方案 —— PostgreSQL + pgwasm 1.0 + DuckDB 检索层组成的多语言插件 Agent 系统

日期: 2026-12-03（同日按用户裁决修订：数据库化主体 / sitting_duck ingestion / DuckDB 检索层；2026-12-03 再按 arXiv 2608.25512v1 与 v26 独立审查修订；同日按论文启发 Oracle 裁决吸收修订：§5 第 7 条步边界、§10 北星第 6/7 条；同日随 pgwasm 设计 §15.5/§15.6 同步 packaging 段命名与 git 仓形态引用） · 状态: 设计稿（未裁决） · 关联: `v26/designs/pgwasm-1.0-engine-2026-12-03.md`（执行引擎）、`docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md`（组合面数学）、`docs/investigations/repoprompt-foundation-audit-2026-12-03.md`（搬迁实证输入）

## 0. 一句话定位

**一个 PostgreSQL 实例 = agent 系统内权威可变状态的唯一权威**（effect journal、组合状态、逆账本、发布 watermark）；**DuckDB = agent 的统一检索/扫描层**，只服务经过完整代次发布门控的派生数据或显式 ephemeral scratch；**pgwasm 1.0 把受信纯计算插件身体放进 PG 库内**，组合面数学（r2）把插件连成系统。三者的分工由一条架构事实决定：**pg-agent 是全数据库化系统——中间过程没有外部文件依赖，只在最终修改代码文件时触碰外部文件**。

## 1. 架构事实与三次裁决输入

**事实输入（用户裁决，2026-12-03）**：

1. **全数据库化**：ingestion 之后文件内容/AST/索引全部以关系数据驻留，组合链中段零文件 IO；外部文件只在两个边缘出现——ingestion 读取（一次性）与终写（最终修改代码文件的终态 effect）。
2. **sitting_duck 生态**：DuckDB 的 tree-sitter 扩展（多语言 AST 关系化、语义提取、模式匹配）构成可复用的文件处理 ingestion 生态；其 grammar、parser、配置、输出 schema 与运行时语义都必须进入派生键，sitting_duck 本身不证明代次完整性。
3. **DuckDB 检索层裁决**：**PG 不使用 pg_duckdb**；DuckDB 作为检索层/scan 层独立存在，**agent 总是从 DuckDB 发起 SQL**——扫描分析类直接在 DuckDB 内执行，需要权威数据的经 postgres_scanner 类机制下推到 PG 执行后端。

**调查/实证输入（证据等级限定）**：双库（SpacetimeDB）被否定的理由——组合状态权威分裂、跨库原子性不存在——在本设计中不出现：DuckDB 不持有组合状态权威，只是派生数据的检索层（§4 裁决 D1 精确界定）；库内执行价值（pgwasm 0.1.0 可行性证明）；Swift embedded spike 是**本地可复跑但尚未独立验收的最小可行性证据**；repoprompt-ce Foundation 审计是**本地静态审计输入，不是迁移覆盖率承诺**——其数字须附固定 commit、审计脚本、分类规则和复跑结果后才能用于排期。

**论文权威**：组合面引用以 [arXiv:2608.25512v1](https://arxiv.org/abs/2608.25512) 为准：生命周期/编排共九条规则，`relied upon` 是 Definition 54，Progress 是 Theorem 73，Algorithm 5 是 component lifecycle，Algorithm 6 是 proxy-mediated context access。仓库内旧论文转换快照仅作检索参考。

## 2. 分层解剖（修订版）

```
┌────────────────────────────────────────────────────────────┐
│ L4  检索层 (DuckDB + sitting_duck)                          │
│     agent SQL 统一入口 · AST/内容扫描 · 分析查询              │
│     已发布完整代次的派生数据 · 经 postgres_scanner 下推 PG    │
├────────────────────────────────────────────────────────────┤
│ L3  Host/Pump 层 (v25-core conformant; Rust 首选实现)         │
│     model loop 驱动 + 组合面 host 职责 + ingestion 编排       │
├────────────────────────────────────────────────────────────┤
│ L2  组合面 (r2, PostgreSQL schema + host 逻辑)               │
│     fiber registry · pin/committed view · 逆账本 ·           │
│     生命周期九规则 · 事件/监听 · 稳态调用演算                  │
├────────────────────────────────────────────────────────────┤
│ L1  账本面 (v24 血统, PostgreSQL schema)                     │
│     effect journal · claim/receipt · 预算 · unknown/fencing │
├────────────────────────────────────────────────────────────┤
│ L0  执行基座 (PostgreSQL + pgwasm 1.0 扩展)                  │
│     事务基础设施 · 库内 wasm 执行 · catalog/制品治理           │
└────────────────────────────────────────────────────────────┘
   边缘(IO 仅存的两个位置):
     ingestion:  文件 → sitting_duck/DuckDB 解析 → 关系数据落库
     终写:       最终修改代码文件 (终态 effect, compensation/unknown 纪律)
```

### 分工铁律（修订）

| 层 | 拥有 | 不拥有 |
|---|---|---|
| L4 DuckDB 检索层 | 派生扫描数据（AST/内容索引）的服务、agent 即席查询、scan 下推编排、完整代次 manifest 的物理存储 | 组合状态权威、写路径权威、未发布代次的可信解释权 |
| L3 pump | model 循环、工具结算编排、ingestion 编排、host-mediated invocation 实施 | 状态权威（永远在 PG）；只有全部 intent/lease/attempt/result 已持久化或可从持久记录重建时，崩溃后才可称无状态重启 |
| L2 组合面 | fiber 装配/绑定/逆/事件/调用路由 | 物理执行（委托 L0 或 process body） |
| L1 账本 | effect/claim/预算/unknown/fencing 的唯一权威记录 | 任何执行 |
| L0 pgwasm | 执行语义、资源治理、siglongjmp 防火墙、制品验证 | 生命周期语义、组合逻辑 |

**Packaging 物理形态（2026-12-03 裁决）**：分层铁律物理化为两个独立 PG 扩展——**pgwasm 单独成库**（native 扩展：机制层，P0–P3 后趋近冻结，最重评审），**pg_cordis 为纯 SQL 扩展**（策略层：fiber registry/pin/逆账本/生命周期/路由，无 native 代码，schema migration 可在线演进）。组合面不需要自己的 native 代码——其逻辑全是关系性的。两者按**机制/策略倒置**接缝：pgwasm 只暴露通用 `execute_step` 原语，对 Cordis 语义零知识；逻辑签名至少包含 `artifact_digest、abi_version、input、execution_id、attempt、budget_context、capability_context`（安全上下文可经受信会话状态传入，不必全部暴露为普通 SQL 参数）。invoke/query 的 host import 只能转发到 pg_cordis 经特权安装操作注册的 SQL 回调函数。版本协同用扩展依赖声明（`requires = 'pgagent_wasm'`——正式扩展名，命名裁决见 pgwasm 设计 §15.6）加 pg_cordis 安装/升级脚本中的显式 extversion 兼容检查；control 的 `requires` 本身不能表达版本区间。详见 pgwasm 设计 §15。注意「单独成库」指**独立 PG 扩展制品**，不是独立 git 仓——git 仓形态按 pgwasm 设计 §15.5 裁决为合仓开发、触发器提取。

**关键不变量（修订）**：系统内所有**权威可变状态**都在 PG 行里；外部服务自身可能拥有不可纳入 PG 的权威状态，PG 中只是 claim/receipt/reconciliation 记录。DuckDB 中的数据必须是**可重建或可明确拒绝的派生数据**，且只有完整发布代次可被查询信任（裁决 D1，§4）。wasm fiber 在同一 `execution_id` 的不同 `attempt`、同一 fiber 的不同 step 之间不共享可变 guest Store/Instance；逆账本与 effect 同事务；外部补偿是 compensation/saga，不伪装成数学逆。

## 3. 检索层架构（本轮裁决的核心新增）

### 3.1 查询路径

```
agent ──SQL──> 受控 DuckDB 查询入口（不是 unrestricted shell）
                ├── 本地执行: 已发布代次的 AST/内容/语义派生视图或表宏
                │             (sitting_duck 生态, 列存向量化执行的天然主场)
                └── 下推 PG:  组合状态、effect 账本、fiber registry 等权威数据
                              (postgres_scanner READ_ONLY attach; 谓词下推, 成熟技术)
```

**为什么这个分工是对的**：扫描/分析负载（AST 遍历、全库内容搜索、结构模式匹配）是列存向量化的天然主场，PG 行存执行在这类负载上没有竞争力；而组合状态/账本是低基数高一致性的权威数据，PG 的事务语义不可替代。各引擎做各自最优的事，agent 只需面对一个 SQL 入口。

**查询强制点**：agent 不取得能直接扫描派生基表的裸 DuckDB 连接。host 控制的连接/查询网关只暴露按 generation 绑定的视图或表宏；`current_*` 宏先在 PG `derivation_release` 中解析已发布完整代次，`at_generation(g, ...)` 宏校验该代次可见后再读对应派生数据。原始派生基表、ingestion scratch schema 和未完成代次不对 agent 角色可见；若部署形态无法用 DuckDB 权限、独立只读库或网关重写强制执行这一点，就必须失败关闭，而不能靠文档纪律。

### 3.2 写路径纪律（不可让渡）

agent **不**经 DuckDB 或其他任何通道直接写权威表。一切权威状态变更是 effect——经组合面/账本纪律（claim/receipt/逆或显式 compensation）。postgres_scanner 必须使用 `READ_ONLY` attach，并使用在 PG 侧只有必要 `SELECT` 权限的专用角色；写路径由 host 的 effect 结算独占。若所用 postgres_scanner 版本没有可靠只读 attach 或 PG 角色无法收紧，该集成不得接入权威表。这是 pg-agent 哲学的延续：mutation 必须有 receipt。

### 3.3 ingestion 管线与派生层：as-of 代次 CAD（按独立审查重写）

内容寻址可以证明「某段字节对应某个 hash」，PG 事务可以保证可变映射自身的原子更新；两者**不能**推出 DuckDB 总有完整派生集，也不能推出 PG 与 DuckDB 原子提交。设计目标因此不是「跨库无故障」，而是：**任何故障下都不把不完整、不匹配或未发布的派生代次当作可信结果**。

```
可变权威 (小型, 全在 PG, 事务原子):
  generation_allocator(id singleton, next_generation)
      ← 写事务先锁住该单行再分配 g, 保证代次分配顺序与提交可见性顺序一致;
        不用裸 sequence 充当严格 as-of 时间线
  path_state_current(path, generation, content_hash, tombstone)
      ← 当前 fast path; 与 revision 同事务维护
  path_state_revision(path, generation, content_hash, tombstone)
      ← 追加式历史; I_g 由「每路径最后一条 generation ≤ g 的 revision」重物化,
        tombstone 也作为历史事实保留
  input_generation(generation, input_digest, coverage_digest)
      ← 固定快照下完整输入映射 I_g 的摘要; 导出快照只在 worker 事务内短暂使用,
        不作为可持久权威字段保存
  derivation_release(generation, manifest_digest, published_at, status)
      ← 哪个派生代次可被系统信任的发布记录
  toolchain_registry(tool_artifact_digest, tool_config_digest,
                     grammar_digest, schema_version, runtime_semantics_version)
      ← 影响派生输出的全部语义输入

不可变输入字节 (PG 权威, 内容寻址; 物理可分块):
  content(source_digest → bytes)
      ← ingestion 后的源字节必须可在 PG 内重读; hash 只证明字节身份,
        不证明批准/语义/可见性。若未来外置大对象存储, 其可用性/保留期必须满足
        同一代次重建不变量, 并作为显式架构偏差登记

派生产物 (可重建, 内容寻址):
  derived_artifact(derived_key → bytes/关系数据)
      ← 纯函数或受控构建产物; 必须能被完整 manifest 覆盖, 可存 DuckDB/外部派生存储
```

派生键定义为：

```text
K = H(domain
      || schema_version
      || source_digest
      || tool_artifact_digest
      || tool_config_digest
      || grammar_digest
      || runtime_semantics_version)
```

内容寻址不自动证明确定性。若工具链未通过确定性或 reproducible-build 测试，产物只能视为某次受控构建制品，并记录完整构建身份；不得声称任意环境可逐比特重建。

**发布协议（完整代次，而非逐条放行正确行）**：

1. **PG 权威提交**：写事务先锁 `generation_allocator` 分配 g，同事务写入 content 字节、`path_state_revision` 追加行、`path_state_current` 投影与删除 tombstone。
2. **固定输入代次**：派生 worker 在一个 PG 快照中按 revision 历史重物化代次 g 的完整输入映射 `I_g`，记录输入摘要、覆盖集合和输入数量；派生过程中不追逐最新行。因 revision 与 content 是不可变/追加事实，worker 崩溃后仍可重建同一 `I_g`。
3. **构造不可变产物**：每个输出以完整派生键 K 寻址；错误也进入代次记录，不能简单跳过。
4. **DuckDB 原子提交完整代次**：产物与 `COMPLETE manifest M_g` 在同一 DuckDB 事务中对查询可见；manifest 记录 as-of g、输入映射摘要、覆盖集合、派生键域、错误集合、产物摘要和完成标记。
5. **PG 发布 watermark**：只有确认 `M_g` 完整提交后，PG 才在 `derivation_release` 发布 `(g, digest(M_g))`。PG 不拥有 DuckDB 内容，但拥有「哪个代次可被系统信任」的发布记录。
6. **查询绑定代次**：查询指定或解析到一个 as-of g，经 §3.1 的受控入口读取已发布 manifest 和对应派生视图；先验证整代覆盖，再执行检索。逐行 digest 复核只作为纵深防御。
7. **失败关闭或显式 STALE**：缺 manifest、manifest digest 不符、覆盖不全、代次不符、删除 tombstone 未处理或工具语义版本不符时，不得静默混读；可以拒绝，或在 API 明确返回 `STALE` 且调用方接受时使用旧的完整代次。
8. **GC**：派生产物只回收超过保留窗口、未被任何已发布 manifest 或活跃查询 lease 引用的物理对象；`path_state_revision` 与 source content 只有在所有需要重物化的已发布/保留输入代次都不再引用后才可回收。回收前复查 PG 发布记录、输入代次保留集合、活跃查询 lease 和 DuckDB manifest，防止竞态删除。

可见性门控：

```text
Visible(g) ⇔ PublishedInPG(g, digest(M_g))
             ∧ CompleteInDuckDB(M_g)
             ∧ Coverage(M_g, I_g) = complete
             ∧ AllDeclaredArtifactsVerifiable(M_g)
```

**崩溃纪律**：PG 提交前崩溃 → 仍看旧完整代次；PG 已提交但 worker 未启动 → 旧代次或显式 STALE；派生到一半崩溃 → 新代次不可见，部分对象待 GC；DuckDB 已提交而 PG 未发布 → 不得当作已发布代次；PG 已发布而 DuckDB 丢失 → 失败关闭并从 `I_g` 重建；查询期间 PG 推进到 g+1 → 当前查询仍固定 g，下一查询再绑定新完整代次。

**混合新鲜度策略**：

| 查询类型 | 机制 | 新鲜度/完整性 |
|---|---|---|
| 小范围精确查询（单文件/编辑目标） | 固定 PG 快照内取内容后 `parse_ast` 按需解析 | 与所用 PG 快照一致；范围小所以成本可控 |
| 大范围扫描（全库结构搜索/统计） | DuckDB 已发布完整代次 | 只允许滞后于 PG；缺完整 manifest 时拒绝或显式 STALE |
| 组合链输入 | host feed 或 PG reify，携带 generation/content_hash/必要时的 manifest_digest | fiber 锚定确定代次和确定内容；重放证据自包含 |

postgres_scanner 侧事实边界：其并行扫描可用 `pg_export_snapshot()` / `SET TRANSACTION SNAPSHOT` 让多个扫描连接看到同一个 PG 快照；这只覆盖**一次 PG 扫描的快照一致性**，不证明 DuckDB 派生提交与 PG watermark 原子，也不能替代完整 manifest。

## 4. 数据驻留裁决（按 as-of CAD 方案修订）

**D1（权威单一性，精确版）**：需要单一权威的**可变状态**——映射、组合事实、账本、发布 watermark——全部且仅在 PG；为满足固定代次重建，source content 与 path revision 历史的保留锚点也在 PG（或满足同等保留不变量并具名登记的外置存储）。**不可变字节的 hash 只证明字节身份**，不证明批准链、语义版本、覆盖完整性或可见性。判别测试修订为：清空 DuckDB 后，(a) 系统权威语义不变；(b) 派生查询可以失败关闭或显式 STALE，直到按固定输入代次重建并验证 manifest；(c) 若工具链通过确定性验证，重建产物可与原产物逐比特一致，否则只能要求语义等价并记录构建身份。若任何组合决策依赖了无法锚定 PG 权威映射、固定代次或已发布 manifest 的事实，即为权威泄漏，属架构违规。

**D2（组合事务不跨库，精确版）**：wasm fiber 的组合事务一致性覆盖 PG 内数据。扫描型输入两机制不变（feed/reify），但输入必须携带或可对验 `generation + content_hash`；若输入来自大范围派生扫描，还必须绑定已发布 `manifest_digest`。fiber 不依赖「新鲜度」这种时间概念，只依赖可验证身份；重放语义因此完整：input_hash/envelope/query-log 自包含。

**D3（不用 pg_duckdb）**：用户裁决，不变。DuckDB 不嵌进 PG；两引擎进程分离，postgres_scanner 方向（DuckDB→PG）单向只读集成。

**D4（写路径，新增）**：一切权威状态变更是 effect，经组合面/账本纪律。postgres_scanner 只许读；DuckDB 内 agent 探索性 scratch 表合法但必须 namespaced 为 ephemeral——**scratch 变承重是权威泄漏的第一腐蚀路径**：组合决策引用 scratch 内容时，必须在 effect 记账点 reify 进 PG，receipt 只承认 PG 来源或 envelope 自带字节。

**D5（派生确定性，新增）**：派生管线是确定性义务区——tool artifact、tool config、grammar、schema、runtime semantics 全部钉死进 PG 权威记录，同输入重算必须按声明等级通过逐比特或语义等价校验，ingestion/派生全程幂等。违反此纪律则 D1(b) 的可重建判别失效，CAD 方案退化回普通双写问题。

## 5. Agent loop × 组合面：接缝设计（修订）

1. model outcome 声明 tool_call → pump advance 派生 tool_call effect（v25 既有）。
2. tool 解析经 L2 pin 绑定（committed view）→ fiber 实例与制品 digest。
3. 执行按 body 分派：wasm body → pgwasm 步进（同事务嵌套，fresh instance per step/attempt）；process body → `v25-execution-host-core` 的三态/fencing/deadline/恢复纪律 + `v25-process-backend-contract-v1` 的进程/artifact/wire profile，再由组合面执行 acquisition/unknown/fencing 协议。v25 层只执行 opaque input，不解释 fiber/pin/episode。
4. fiber 的数据供给：feed 模式（envelope）或 query import（PG 内同事务只读，见 pgwasm 设计 §6/§8）；**组合链所需扫描数据已按 D2 在 ingestion 时 reify、固定代次 feed 或经 PG 快照 query 进入组合视野**。
5. agent 的即席探索查询（codemap 浏览、结构搜索、上下文自举）走 L4 DuckDB——**不占用组合链，不进 effect 账本**（只读、幂等、无逆义务）；只有当查询结果驱动 mutation 决策时，该决策本身作为 effect 记账，并记录其 generation/manifest 依据。
6. 结算回 model，budget 扣减，循环继续。
7. **步骤边界的定义与粒度纪律（2026-12-03 吸收修订，Oracle 裁决承重项）**：步（step/iteration）是长任务的可观测检查点——resolution/pin 的重校验只发生在步边界，步内按固定 resolution 执行到底。论文 Theorem 64 的析取是惯性下能保证的精确极限：要么全程 resolution 相干，要么完整恢复，没有第三种形状。粒度纪律：不是每条 SQL、每次嵌套调用都构成边界——步越短，按过期 resolution 白算的工作越少，但调度与事务开销越大；步边界由组合面按任务的观测语义显式划定，不以事务嵌套层数推断。改道（divert）合法性以 r2 的 L-Divert 前置条件（target view 翻转）为准，燃料/超时被强制中断的步按 attempt 失败处理而不是 abort-and-divert——重试是新 attempt、新实例、按当时 resolution 重新解析。嵌套调用继承父步上下文（发布代次 + 解析结果），不重查 `latest`；能力与预算按 pgwasm 设计 §5 的 meet 收窄代数传递。

**修订后的 wasm 覆盖域**：全数据库化架构下，组合链中段是纯计算占多数——wasm 红利（库内事务边界/µs 级实例化目标/确定性重放/confinement）覆盖的是**主体而非切面**。残留在 process body 的是真边缘：ingestion 编排、终写、git 变更、网络 provider——这些是外部执行，必须走 `execution_id/attempt/idempotency_key/owner_epoch/claim/receipt/unknown` 协议；补偿失败与不可逆残留要显式记账，不能声称与库内纯计算具有相同原子性。

## 6. fiber body 双形态与迁移路线（修订）

```
阶段 0  组合面 process body 落地 + DuckDB as-of 代次检索层 + ingestion 管线
        └── 第一批真实能力: sitting_duck AST 检索 (完整代次门控后可用)
            + repoprompt 计算核 (Swift 原生进程)
阶段 1  full-swift-wasm spike 裁决 Swift 天花板 (critical path)
        pgwasm 1.0 立项评审 (按 v26 独立审查 Gate 0–3)
阶段 2  pgwasm P0→P1, 库内路径上线, query import 接通
        └── 受信纯计算核迁入库内
阶段 3  语言梯队扩展 + 确定性重放 (query-log 证据) 上线
```

**process body 的终态领土（修订）**：ingestion 编排（DuckDB/sitting_duck 进程）、终写执行、git 变更操作、网络 provider——全部是边缘 effect/compensation 形状。曾经的「IO 本体大块」（FileSystem/VCS/Process 的读侧）在全数据库化架构下大部消解为检索层查询或 reify 数据。

## 7. RepoPrompt 搬迁（修订后的形状）

| 批次 | 内容 | 形态 | 备注 |
|---|---|---|---|
| 一 | **codemap 逻辑变性**: tree-sitter 解析职能由 sitting_duck 接管, Swift 代码中「关系化 AST 上的分析纯计算」剥离迁移 | wasm/检索层混合 | tree-sitter-in-wasm 风险**整体消解**——解析不进 wasm；但 grammar/config/schema 进派生键 |
| 二 | RegexCore + 搜索/路径匹配/上下文组装切片 | wasm 候选 | 输入已是关系数据/feed 数据 |
| 三 | DomainRuntime 计算核 (~40k, 本地审计 E1 71%) | wasm 候选 | 审计最高置信但仍需固定 commit 与编译实测 |
| 边缘 | ingestion 编排、终写、git 变更、provider 网关 | process body 终态 | 小而硬的边缘；走 unknown/fencing/compensation |
| 不搬 | MCP host 编排、SecureStorage、app shell | — | host 角色由 L2/L3 取代 |

**Swift 位阶**：wasm 变主体后，Swift-in-wasm 质量天花板直接决定 repoprompt 搬迁天花板。full-swift-wasm spike 是 critical path 第一优先；Embedded Swift 最小 spike 证明 zero-import 路线存在，但它不覆盖 Foundation、Codable、完整标准库或真实模块迁移成本。审计中的 LOC/命中率只能作为本地静态分析输入，不能作为迁移承诺。

## 8. 风险登记（修订）

| 风险 | 评估 | 缓解 |
|---|---|---|
| CAD 代次不完整或混代被静默接受 | 高（P0，未闭环前阻断） | as-of generation + COMPLETE manifest + PG 发布门控 + 失败关闭/STALE + 故障矩阵 gate |
| 物理孤儿产物积累 | 中 | 承认其存在；保留窗口 + 活跃查询 lease + GC 前复查发布记录 |
| 检索层与组合面的边界腐蚀（scratch 变承重） | 中 | D4 ephemeral 命名空间 + effect 记账点强制 reify, receipt 只承认 PG/envelope 来源 |
| 派生不确定性（工具链/grammar/config 漂移破坏可重建性） | 中 | D5 全语义输入钉死 + 确定性/语义等价测试；不足则降级为受控构建制品 |
| pgwasm siglongjmp 边界复杂度 | 高影响中概率 | pgwasm 设计 §10 注错矩阵先行；立项仍是条件制 |
| 外部执行 unknown 被误当失败重试 | 高（P0） | execution/attempt/idempotency/fencing/receipt 协议；非幂等操作人工或策略 reconciliation |
| callback 注册权限绕过机制/策略边界 | 高（P0） | 特权安装通道 + 不可伪造上下文令牌 + 审计归属；未闭环不得开放 host import |
| full Swift wasm 运行期 Foundation 覆盖率不足 | 中 | spike 先行量化；embedded 只是最小保底路线，不代表真实覆盖率 |
| postgres_scanner 下推性能/语义边界 | 中 | 锁定版本实测快照导出、并行连接、隔离级别、取消、重连与大结果集 |
| 组合面演算未经验证 | 中 | 每条公理配可证伪 gate；阶段 0 即检验 |

## 9. 与其他 v 线的关系（不变）

v24 账本纪律直接继承；事务外执行遵守候选 `v25-execution-host-core`，process backend 遵守候选 `v25-process-backend-contract-v1`；v24→Rust 的 legacy migration/M0–M3 是独立下游工程，不构成 v26 组合面设计的前置依赖。Cordis v2 归档参考，权威设计以 r2 为准，r2 的论文引用以 arXiv 2608.25512v1 为准。

## 10. 验收北星（修订）

1. agent 从 DuckDB 单一口径完成 AST/内容检索与权威数据查询，写路径零直通；派生检索只使用已发布完整代次或明确返回 `STALE`。
2. repoprompt 第一批计算核以插件身份在组合面内被 agent loop 调用，全链路 effect/逆或 compensation/账本可审计。
3. wasm-wasm 嵌套链在单事务内提交/回滚，重放证据（含 query log）零漂移；同一 `execution_id` 的不同 `attempt` 不共享可变 guest state。
4. CAD 反例全部通过：应命中但漏行、返回行逐行正确但跨代混合、删除后旧路径残留、DuckDB 已提交而 PG 未发布、manifest 覆盖不全——系统分别拒绝、固定旧完整代次或显式 `STALE`，绝不静默返回貌似正常的结果。
5. 任何一层崩溃后系统从 PG 行恢复；不发布未验证代次，不自动把 unknown 外部执行当失败重试，物理孤儿产物由 GC 在有界保留窗口后回收。
6. **（2026-12-03 吸收修订）退役不损毁新版本**：新版本覆盖同一状态后退役旧 episode，旧逆经所有权校验被拦截或精确只收回自己的贡献——绝不静默回写旧值损毁新版本效果；`inverse_failed`/compensation 路径可观测、可对账（对应 r2 §5.3 第 5 条与 §13 故障矩阵）。
7. **（2026-12-03 吸收修订）并发发布/读取不混代**：并发 ingestion 提交、派生发布与 agent 查询矩阵下，任何查询要么绑定单一完整已发布代次，要么显式 `STALE`/拒绝；sequence 间隙、乱序提交、staging 已提交未发布三态都不造成混读或中间态泄漏（对应 r2 §13 两条工程红线：代次分配持锁推进、首发单权威写入点）。
