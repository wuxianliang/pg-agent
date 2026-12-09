# Lightdash 的 DuckDB 工程经验对 pg-agent v26 的启发

### —— 兼论「DuckDB 作为 PostgreSQL 检索层」的三处设计修正建议

日期：2026-12-05 · 状态：**分析稿（非 plan、非裁决、不改任何设计与合同）** · 上游权威：`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md`（下称「底座设计」）、`docs/plans/v26-roadmap-index-2026-12-03.md` §4 Phase B、`v26/designs/pgwasm-1.0-engine-2026-12-03.md`
对照对象：`/Users/wxl/Projects/lightdash` @ `0e02de4ebe`（v3.526.2，2026-12-04），关键提交 `4a7d133b67 perf(composer): run DuckDB queries on local copies of their references (#34080)`

本文件只做一件事：**把 Lightdash 已经踩过的坑，翻译成 v26 B 线（CAD 检索层，B1–B7）可以逐条验收的输入**。所有涉及 v26 语义变更的地方都标「建议 owner 裁决」，本文件不替 owner 决定。

---

## 0. 结论摘要

一句话：Lightdash 用一年时间把「DuckDB 直连远端数据源」收敛成「**DuckDB 只读本次查询显式引用的、已物化的不可变副本**」，并把安全边界从「SQL 权限」搬到「**会话里没有别的东西可命名**」。这与底座设计 §3.3 的 as-of 代次方向同构；但它对 §3.1 的 `postgres_scanner` 活读下推构成**反例**，而不是佐证。

| # | 判断 | 落点 | 证据等级 |
|---|---|---|---|
| A1 | **采纳**：会话即边界——`allowed_paths/allowed_directories` + `enable_external_access=false` + `lock_configuration=true`，配合「不引用任何东西就拒绝执行」的默认拒绝 | B6 查询网关 | 代码直读 |
| A2 | **采纳**：两阶段解析——先在 32MB/单线程/无外部访问的**无能力实例**里解析 SQL 依赖，再只为被引用对象建档并上锁 | B6 | 代码直读 |
| A3 | **采纳**：分级校验 + `refusal` 作为**独立结局**（不是 error），并把执行规格整行持久化到 query history | B6、B7 | 代码直读 |
| A4 | **采纳**：有界暂存——全局字节帽、下载 deadline、崩溃残留按 `host+pid` 回收、`0600`+`wx` 防覆盖 | B4、B7 | 代码直读 |
| A5 | **采纳**：实例缓存按配置摘要寻址，refCount + idle TTL + maxAge + LRU + 连续失败驱逐 + 凭据变更 drain | B4、B6 | 代码直读 |
| M1 | **修正**：`postgres_scanner` 不应出现在 agent 查询路径上；PG→DuckDB 的 attach 只许作为 ingestion 期一次性拷贝 | 底座设计 §3.1、B2、B4、B6 | 本机实测 + 代码直读 |
| M2 | **修正**：派生键 K 目前不含「引擎类型映射」这一语义输入；DuckDB 版本升级可在 K 不变的情况下改变派生内容 | 底座设计 §3.3、D5、B2、B3 | 本机实测 + 文档直读 |
| M3 | **修正**：覆盖完整性要分两层——字节/路径完整（v26 有）与**语义可服务性**（v26 无）；建议引入 `Coverage(M_g, Q)` 与持久化 miss reason | B6、B7 | 代码直读 |
| R1 | **否决**：「每个节点的结果各自不可变」不能替代 as-of 代次——那是 Lightdash 的模型，照搬会把 §5.5 反例二（逐行正确、整体不一致）重新引回来 | 全 B 线 | 代码 + 文档直读 |
| R2 | **否决**：把 Lightdash 的 results cache 当作 manifest 的近亲——它只有 TTL，没有代次、没有覆盖集合、没有发布记录 | B6 | 代码直读 |

补充一条**新增缺口**（不在上表，因为它不是「启发」而是「对照出来的空白」）：

| # | 判断 | 落点 | 证据等级 |
|---|---|---|---|
| G1 | v26 的 L4 检索查询**没有任何持久化记录**：底座设计 §5.5 说即席查询「不进 effect 账本」（正确），但同时要求「记录其 generation/manifest 依据」——**没有地方记录**。Lightdash 的 `DuckdbExecutionSpec` 证明这件事成本极低。 | 新增 `retrieval_query_log`（PG 内，独立于 ledger） | 代码直读 |

---

## 1. 证据基础

### 1.1 Lightdash 侧读到的文件

| 文件 | 用途 |
|---|---|
| `packages/warehouses/src/warehouseClients/DuckdbWarehouseClient.ts`（3673 行） | 会话 bootstrap、confinement、SQL 校验、实例缓存、并发闸门、错误处理 |
| `packages/warehouses/src/warehouseClients/MotherduckInstanceCache.ts` | 实例生命周期与驱逐策略 |
| `packages/warehouses/src/warehouseClients/pgProtocolGuard.ts` | 远端字节 → 进程崩溃的止血带（**注意：它拦的是 `pg-protocol` 对 Redshift 认证子码 13 的同步抛出，与 DuckDB 无关**；文件自身 :84–95 写明不覆盖 DuckDB） |
| `packages/backend/src/services/AsyncQueryService/ComposerResultStaging.ts` | 有界本地暂存与崩溃残留回收 |
| `packages/backend/src/services/AsyncQueryService/AsyncQueryService.ts` | 引用→CTE→受限会话的编排（约 12386 行起） |
| `packages/backend/src/services/AsyncQueryService/mergeQueryExecution.ts` | 行帽触顶即拒跑的完整性守卫 |
| `packages/common/src/types/queryHistory.ts`（`DuckdbExecutionSpec`，:213） | 可重建的检索执行规格 |
| `packages/common/src/types/resultsCacheProjectSettings.ts`（:71） | miss reason 作为 DB 契约枚举 |
| `packages/backend/src/models/QueryHistoryModel/QueryHistoryModel.ts` | 缓存键构成与世代计数器失效 |
| `packages/common/src/composer/composerChart.ts` | pipeline/node/reference 的定义形态与图不变量 |
| `docs/pre-aggregates/CONTEXT.md`、`docs/composer-queries/CONTEXT.md` | 物化/指纹/匹配/快照的**领域词汇权威** |

### 1.2 v26 侧对照锚点

- 底座设计 §3.1（查询路径与强制点）、§3.2（写路径纪律）、§3.3（as-of 代次 CAD）、§4（D1–D5）、§5.5（L4 不进账本）
- roadmap §4 Phase B：B1 generation_allocator、B2 postgres_scanner spike、B3 sitting_duck ingestion、B4 derivation worker、B6 发布 watermark + 查询网关、B7 CAD 反例矩阵
- `docs/analysis/v6-duckdb-workbench-2026-08-28.md` §4.5.1（**本机实测**的 postgres 扩展行为，见本文件 §4 M1）
- `v26/toolchain-lock.toml` `[duckdb_sitting_duck]`（DuckDB 2.0.1 / sitting_duck v1.19.0 / sha256 已锁）

### 1.3 证据分级（沿用仓库 §1 诚实口径）

- **实测**：本机跑过，附命令/输出位置；
- **代码直读**：Lightdash 源码，附 `文件:行`；
- **文档直读**：Lightdash 的 CONTEXT/AGENTS 文档或 v26 设计稿原文；
- **推断**：以上都不足以证明、本文件明确标为推断的内容。

本文件**没有**对 Lightdash 做任何构建或运行；其生产行为一律按代码直读处理，不外推为性能承诺。

---

## 2. 两套系统的结构对照

先把「像」和「不像」摆清楚，否则后面每条建议都会被误用。

| 维度 | Lightdash | pg-agent v26 | 可迁移性 |
|---|---|---|---|
| DuckDB 的角色 | 每查询一次的**计算引擎**；数据来自 agent 显式引用的既有结果文件 | 常驻的**检索层**；数据是整代派生视图 | 部分 |
| 权威状态 | PostgreSQL（应用库）+ S3（结果文件） | PostgreSQL（唯一权威） | 同构 |
| 派生的粒度 | **一次查询的结果**（node result），彼此独立，各自过期 | **一整代**（generation），有 COMPLETE manifest 与发布 watermark | **不同构（关键）** |
| 一致性模型 | 每个节点结果不可变 + TTL；节点之间可以来自不同时刻 | as-of g；同一查询必须绑定单一完整代次 | **不同构（关键）** |
| 发布动作 | 结果文件落 S3 + query history 行标记可引用 | PG 发布 `(g, digest(M_g))` | 形似而神不同 |
| 查询入口 | Agent tool → composer pipeline → 受限 DuckDB 会话 | 受控 SQL 入口 → generation 绑定视图/宏 | 同构 |
| 安全强制点 | 会话可见对象集 + 配置锁 + 无引用即拒绝 | 「若部署形态无法强制则失败关闭」（未给形态） | **Lightdash 补齐了形态** |
| 隔离单位 | **凭据**（实例缓存键不含 projectUuid） | 代次 + 租户（设计要求，尚无实现） | 直接抄会串租户 |
| 失效语义 | 拒绝（过期/缺失/触顶） | 拒绝或显式 `STALE` | Lightdash 不提供 STALE |
| 审计 | `query_history` 行 + `DuckdbExecutionSpec`（可只凭行重建） | effect 账本 + query-log（仅 C 线 query import） | **v26 有空白（G1）** |
| 沙箱 | 独立层（E2B/MicroVM），与 DuckDB 无关 | pgwasm（库内） | 不同问题，勿混 |

**一句话差异**：Lightdash 的一致性单位是「一个节点结果」，v26 的一致性单位是「一整代输入映射 + 一份 manifest」。前者的正确性论证是「这个结果文件在生成后没变过」，后者的正确性论证是「这一代所有路径都覆盖了、且这一代被发布过」。**前者推不出后者**。

---

## 3. 可直接采纳的机制（A1–A5）

每条格式：Lightdash 事实 → v26 缺口 → 建议 → 验收 gate。

### A1 会话即边界：把「不能访问」变成「没有可命名的东西」

**事实**（`DuckdbWarehouseClient.ts`）：

- `hardenInstance`（:1118–1123）关掉社区扩展、自动安装、自动加载、未脱敏 secret；
- 对象存储模式 `restrictToObjectStorage`（:1131–1164）：`temp_directory` 指到私有目录 → `allowed_directories = [tempDir, ...buckets]` → **最后**才 `enable_external_access=false`（注释明确：锁死之后不可再抬）；
- 本地文件模式（:2419–2427）：`allowed_paths=[...文件全路径]` → `enable_external_access=false` → `allowed_configs=['TimeZone']` → **`lock_configuration=true`**；
- 组合查询（`AsyncQueryService.ts:12386` 起）：每个引用变成一个 CTE，`resultFileUris` 就是「这个会话能碰到的全部」；**`references` 为空直接拒绝**（"a query that references nothing has nothing to run on"）；
- 物理 URI 永不出现在 agent/用户书写的 SQL 里；出错时 `sanitizeDuckdbError` 把 `s3://…` 全替换成 `[external source data]`；
- **用户 SQL 的禁用函数正则里明确含 `postgres_scan`**（:548），与 `read_*` 家族、`parquet_scan`、`sqlite_scan`、`mysql_scan` 并列；parquet 模式还额外禁 `duckdb_*|pragma_*|pg_*|information_schema`（:3306–3331）；
- parquet 会话的 `allowed_directories=[ ]`、`allowed_paths` 恰为**本次查询**的 manifest 文件清单，且该 manifest **每个会话重新解析、不跨查询缓存 listing**（:1378，测试 :424–433）。

**v26 缺口**：底座设计 §3.1 只说「若部署形态无法用 DuckDB 权限、独立只读库或网关重写强制执行，就必须失败关闭」，没有给出可实施的形态；B6 的 gate 也只写「裸基表不可达」这个结果，没写怎么达成。

**建议**（B6 可直接抄的三段式）：

1. **物理定位在网关**：agent 只看得到 `current_snapshot(get_generation())` 这类逻辑视图；物理路径由网关注入，不进 agent SQL。
2. **每次查询一个新会话**，`allowed_paths` 恰为该代次 manifest 声明的产物集合（不是目录，是文件清单），随后 `enable_external_access=false` + `lock_configuration=true`。
3. **无代次即拒绝**：解析不出「这次查询绑定哪一代」的语句直接拒，不允许「默认最新」。

第 3 条比 v26 现行设计更严：底座设计让 `current_*` 在 PG 里解析最新已发布代次，这在语义上没错，但**解析动作必须发生在 PG 侧并把结果写进查询记录**，不能留给 DuckDB 会话「自己看着办」。

**验收 gate**：会话内执行 `ATTACH ':memory:'`、`read_parquet('/etc/passwd')`、`INSTALL httpfs`、`SET enable_external_access=true` 四类操作全部失败且**错误码可区分**；`duckdb_settings()` 里 `lock_configuration` 为 true 之后任何 `SET` 均失败。

### A2 两阶段解析：先无能力解析，再受限执行

**事实**：`getParquetQueryTables`（:1339–1359）用一个 `DuckDBInstance.create(':memory:', {enable_external_access:'false', autoload:'false', autoinstall:'false', threads:'1', memory_limit:'32MB'})` 的**一次性解析实例**跑 `getTableNames(sql)`，只为「被 SQL 真正引用的表」建档；解析实例碰不到任何文件。引用本身也是**类型化输入**：表名匹配 `^[a-zA-Z_][a-zA-Z0-9_]{0,62}$`、值必须是 UUID、总数上限 20（`authorizeQueryReferences` :12154–12191），全部在解析/授权阶段校验，不是等到执行时。

**v26 缺口**：B6 没有规定「agent SQL 如何被解析」。若直接在受限会话里跑，一个恶意/错误的 SQL 会在**拥有代次访问权**的会话里失败——失败本身无害，但错误信息可能泄漏路径、且解析期需要比执行期更宽的权限。

**建议**：B6 明确两阶段——(1) 零能力解析实例确定「引用集合 + 绑定代次」；(2) 只把该集合对应的产物路径喂给执行会话。解析实例的配置写进 gate，防止有人「顺手」给它开 `enable_external_access`。

**验收 gate**：解析实例上 `SELECT * FROM read_csv_auto('/etc/hosts')` 必须失败；解析阶段拿不到任何代次产物内容。

### A3 分级校验 + `refusal` 是独立结局 + 执行规格整行可重建

**事实**：

- 三道校验：文本层黑名单（`validateUserSqlFileAccess` :3255–3272，先 `stripSqlComments` 再匹配禁用函数/文件表路径）→ 引擎解析层（`validateSelectSql` :3274–3300，用 DuckDB 自己的 `extractStatements` 数语句、准备语句、枚举 `statementType`，只放行 SELECT）→ 运行时 confinement（A1）；
- `DuckdbQueryRefusal`（`DuckdbQueryRefusal.ts`）不是 error：注释写明「与失败不同，拒绝写在行上，报告方可以区分两者」；
- `DuckdbExecutionSpec`（`queryHistory.ts:213–245`）把 **references（表名→queryUuid）、engine 约束、columns 探测模式、guard、storedCompiledSql、cacheHit、refusal** 全部持久化在 history 行上，注释：「worker 只凭这一行就能重建这次运行」；携带私有 URI 时 `storedCompiledSql` 写 null；
- 重试的条件是**调用方什么都没看到**：`retryable = () => !hasEmittedRows`（:3477），且只失效出问题的那一个缓存条目，不清空整个缓存（:2860–2876）；
- **引擎原文永不出境**：`AnalyticsQueryError`（:9–82）把错误归成一组固定码（`sql_parser_error`/`sql_binder_error`/`sql_not_allowed`/`storage_access_denied`/`duckdb_resource_limit`/…），只回固定文案 + HTTP 状态。理由写在注释里：**DuckDB 的错误消息会回显 SQL、字段名和签名 URL**。

**v26 缺口**：v26 的结局词汇只有 success / typed error / `STALE` / `inverse_failed` / `UNKNOWN`。**「查询被拒绝执行」没有位置**——它既不是成功，也不是错误，更不是 STALE（STALE 是返回了旧代次的结果，拒绝是没返回结果）。B7 的反例矩阵若把「拒绝」算成「失败」，测试就无法区分「安全地拒绝了」和「坏了」。

**建议**：(1) B6 结局加 `refused(reason)`；(2) 沿用 `storedCompiledSql` 的纪律——**可重放的规格里不出现物理路径**，物理定位单独存、按权限读；(3) **词法层只是体验，不是边界**：据调用点，Lightdash 对 `duckdb` 节点的 SQL 跳过了词法检查、只跑 parser 层，因为能力边界是真的——v26 若照抄三层校验，必须把「哪一层是边界」写进合同，否则下一个人会以为最外层能兜底。

**另外两条边界纪律**（B6 可直接用）：

- **上限只能收紧**：Lightdash 注入 `LIMIT` 用的是 `Math.min(现有上限, 注入上限)`（`utils.ts:712–751`，尤其 :737–740），任何查询都不可能把自己的行帽放宽；超过硬上限的请求在工具边界直接拒绝，而不是静默改写。
- **「是否被截断」只推导、不存储**：`rowCount >= (limit ?? default)` 是唯一判据，所有界面统一说「可能被截断」（`querySources.ts:465–469`）；他们**拒绝**了「取 limit+1 来判定」的做法，因为那会让每次查询多付一行。v26 同理：**不要把「覆盖完整」做成一个可写的布尔列**，它必须从 manifest 推导，否则就是第二份会漂移的事实。

**验收 gate**：多语句 / 非 SELECT / 禁用函数 / 无引用 四类输入分别得到 `refused` 且 reason 可区分；同一查询重放只需 history 行 + 代次，不需要原始 SQL 文本。

### A4 有界暂存：帽、deadline、崩溃残留回收

**事实**（`ComposerResultStaging.ts`）：

- 进程级全局 `MAX_STAGED_BYTES = 1 GiB`，逐 chunk 累加，超帽抛错（:13、:67）；
- 下载统一挂 `AbortSignal.timeout(30s)`（:10、:83）；
- 临时目录名带 `hostname + pid`（:17），启动时扫 tmpdir 回收「pid 已不存在」的残留（`removeAbandonedResults`，用 `process.kill(pid,0)` 判活；ESRCH 才算死）；
- 文件 `mode 0o600` + `flags:'wx'`（**不覆盖**已有文件）；
- **all-or-nothing**：某个表暂存失败就整表退回远端，绝不把「本地文件 + 远端文件」混进同一个 `read_parquet`（:1560–1604；测试 `parquetCache.test.ts:99–179` 只放行带签名的请求，断言该表仍可读）；
- 失败路径同时 `abort` 其余下载并 `cleanup()`，cleanup 失败只 warn 不抛。

**v26 缺口**：B4（derivation worker）与 B3（ingestion）都没写**磁盘预算**与**崩溃残留**。CAD 有「物理孤儿产物由 GC 回收」，但那是**已发布/已提交**产物的 GC；worker 半途崩溃留下的临时文件不在 manifest 里，GC 看不见，只能靠命名空间约定回收——这正是 Lightdash 的 `host+pid` 前缀解决的问题。

**建议**：B4 明确规定 (1) 暂存字节帽与单次 deadline；(2) 临时命名空间形如 `deriv-<generation>-<host>-<pid>`，启动时回收「同 host、pid 已死」的目录；(3) 临时文件 `0600` + `O_EXCL`；(4) 崩溃残留的回收**以 PG 为准**：先查 `derivation_release` 有无该 g，再决定回收，避免与正在跑的 worker 抢；(5) **一次扫描内不得混来源**——同一个 `read_parquet`/扫描算子要么全读已提交代次产物，要么整块失败；这条在 v26 里等价于「不得把旧代次文件补进新代次缺口」，是 §3.3 故障纪律的算子级表述。

**验收 gate**：`kill -9` worker 在暂存中途 → 重启后不产生可查询代次、残留目录被回收、`derivation_release` 无新行。

### A5 实例缓存：按配置摘要寻址 + 按原因驱逐

**事实**（`MotherduckInstanceCache.ts:94–101`）：默认 `idleTtlMs=10min`、`maxAgeMs=60min`、`maxEntries=8`、`maxConsecutiveFailures=3`；驱逐原因枚举含 `idle_ttl / max_age / lru / stale / auth / failures / credentials_updated / shutdown`；条目带 `refCount`、`draining`、`closed`、`closePromise`，凭据更新时 drain 而不是立刻 close；创建是单飞（`pendingCreations` + generation 计数，失效后到达的实例**被关闭而不是被采用**，:196–243、:406–432）；驱逐只摘链，`refCount` 归零才真正 close（:132–165）。

两条**必须一起抄的边界**：

- **缓存键即实例身份**：`sha256(JSON.stringify({connectionString, v:1}))`（:118–121）。`projectUuid` **不在键里**，只用于遥测——也就是说 Lightdash 的隔离单位是**凭据**，不是租户。对 v26 的直接含义：如果键里只有「连接信息」，两个租户/两个代次会共享实例；键必须显式包含代次与租户。
- **Manifest 每会话重解析**：parquet 模式每个会话重新 `resolveSource`，从不跨查询缓存 listing（:1378；测试 :424–433 断言新文件与刷新后的凭据会被看见）。这与 A5 的「实例可复用」是互补的两条：**实例可以热，输入清单不能热**。

**v26 缺口**：v26 的 DuckDB 是「检索层」，天然需要复用实例（否则每次查询冷启动）；但一旦复用，**实例就是缓存，缓存就会陈旧**。B6 只说「查询绑定代次」，没说「复用的实例如何保证不跨代」。

**建议**：v26 的实例复用必须满足四条约束，Lightdash 提供了第 1、3、4 条的现成形状：

1. **缓存键含代次身份**：`(generation, manifest_digest, toolchain_digest)`，不是「连接串」；
2. **发布即 drain**：`derivation_release` 插入新代次时，host 必须把旧代次实例标记 draining（已在进行中的查询跑完即销毁），**不能让新查询命中旧实例**——Lightdash 的 `draining` 状态给了实现形状，但它的触发条件是凭据轮换，v26 的触发条件是**发布**；
3. **准入控制**：DuckDB 是共享资源，必须像 Lightdash 的 `ConcurrencyBudget` 那样有硬上限与**有界等待**（embedded 8 全局 / 4 每组织，parquet 2，槽位等待 15s 超时，`DuckdbWarehouseClient.ts:590–599`、:700、:603–607）。v26 的 agent 会 fan-out 出大量即席查询，没有准入控制时「检索层」会先压垮 host，再压垮 PG；
4. **身份键按内容、不按运行 id**：Lightdash 的组合查询缓存键在**引用绑定之后**用「被引用结果文件的 URI」重算，而不是用被引用查询的 uuid——注释给的理由是：命中缓存的上游会生成一条**新的** history 行但仍指向同一文件，用 uuid 做键会永远 miss（`AsyncQueryService.ts:15436–15449`、:15565–15567）。这是 v26「内容寻址」在**网关缓存层**的复述：键必须落在 K / manifest_digest 上，落不到 `execution_id`、`query_id` 上。

**验收 gate**：发布 g 的瞬间并发发起 N 个查询，全部落在 g 或显式 STALE，无一个落在 g−1 的实例上。

---

## 4. 三处设计修正建议（M1–M3）

### M1 `postgres_scanner` 不应出现在 agent 查询路径上

**v26 现状**（底座设计 §3.1/§3.2）：agent 从 DuckDB 发起 SQL，权威数据「经 postgres_scanner 类机制下推到 PG 执行后端」；要求 `READ_ONLY` attach + 专用只读角色；B2 是「postgres_scanner 实测 spike」。

**本机已测事实**（`docs/analysis/v6-duckdb-workbench-2026-08-28.md` §4.5.1；实测引擎为 `duckdb==1.6.0.dev365` / `SELECT version()` = `v2.0.0-alpha38615`，v26 锁的是 2.0.1，结论必须复跑）：

| 行为 | 实测结果 |
|---|---|
| `ATTACH … (TYPE postgres, READ_ONLY)` | 成功，filter pushdown 真实发生 |
| 附加表是否快照 | **不是**：PG 侧 UPDATE 后附加表看见新值（live ≠ snapshot） |
| `INSERT` 经 READ_ONLY attach | 拒绝 |
| `postgres_execute` 写 | 拒绝 |
| `SET enable_external_access=false` 之后 | `ATTACH` 被拒，但**同一连接上已 LOAD 的 `postgres_scan` 仍能出网** |
| `UNLOAD postgres` | 语法错误（该版本） |
| `JSONB` 类型映射 | **`JSONB → VARCHAR`**，不是 JSON/VARIANT |

**Lightdash 的独立佐证**（代码直读）：除了 `Ducklake` 模式（PG 作 lakehouse **catalog**，不是扫描源，且 bootstrap 期临时开 autoload 再在 :2417 harden），**查询面没有任何「attach 一个 Postgres 去读权威表」的路径**；它给出的替代是「物化成本地不可变副本 + 会话只认这些副本」。`#34080` 的标题就是这件事：让 DuckDB 跑在**引用的本地副本**上。更强的一条：**它把 `postgres_scan` 写进了用户 SQL 的禁用函数正则**（`DuckdbWarehouseClient.ts:548`）——在这个产品的威胁模型里，这个函数连出现在不可信 SQL 的可达面上都不允许。

**结论**：`READ_ONLY` attach 不是安全边界（它挡写，不挡读穿），也不是一致性边界（它是 live 读）。把它放在 **agent 查询路径**上，等于给「会话即边界」（A1）开了一个无法 `lock_configuration` 封死的洞。

**建议**（影响 §3.1，需 owner 裁决）：

1. PG→DuckDB 的 attach 只允许出现在 **B4 ingestion/派生 worker**：一次性连接、拷贝到本地或代次产物、`DETACH`、销毁连接；绝不把 attach 留在 agent 查询会话里。
2. agent 侧的「权威数据查询」改成：网关把该查询需要的权威行**物化成本次查询的只读快照**（或由 host 以 `pg_export_snapshot()` 固定快照后导入），并把 `snapshot_evidence_digest` 写进 G1 的检索记录。
3. B2 的 spike 目标从「验证 attach 能用」改成「**证明 attach 无法进入查询面**」：在同一进程里先建受限会话，再尝试任何 attach/scan 路径，全部失败；并实测 DuckDB 2.0.1 是否有 `UNLOAD`、`DETACH` 后能否重锁。

这条修正与 v26 既有裁决 D3（不用 pg_duckdb）不冲突，反而是它的加强版：**连方向相反的 attach 也要限制在 ingestion 期**。

> 诚实边界：上述「`postgres_scan` 越过 `enable_external_access=false`」是 **1.6.0.dev365 / v2.0.0-alpha38615** 上的实测，不是 2.0.1 上的实测。B2 必须在锁定版本上复跑，不得直接引用本表当结论。

### M2 派生键 K 缺「引擎类型映射」这一语义输入

**v26 现状**（§3.3）：

```text
K = H(domain || schema_version || source_digest || tool_artifact_digest
      || tool_config_digest || grammar_digest || runtime_semantics_version)
```

`runtime_semantics_version` 是唯一能吸收「DuckDB 行为变化」的槽位，但它没有定义**包含什么**。D5 要求「同输入重算必须逐比特或语义等价」，而**类型映射变化会让同一份 AST 产出不同的派生字节**：

- 同一份 PG 行，`JSONB` 在扩展映射下变 `VARCHAR`；升级后若改为 `JSON`/`VARIANT`，派生表 schema 变了、下游查询语义变了，但 **K 不变**；
- Lightdash 在另一个维度上踩过同一个坑：`DimensionType` 把 BigQuery `DATETIME`/`TIMESTAMP`/`TIME` 折叠成 `timestamp`，于是 `packages/warehouses/src/warehouseClients/AGENTS.md` 规定必须用 `setCatalogNativeType` 记录**原生类型 sidecar**，因为「差别会改变 agent 写的 SQL」。类型折叠是**不可逆的信息损失**，只能旁路保存。

**建议**（影响 §3.3、D5、B2、B3，需 owner 裁决）：

1. `runtime_semantics_version` 的**内容清单**写进合同：至少 `duckdb_engine_version`、`postgres_extension_version`、`type_mapping_table_digest`、`sitting_duck_version`；
2. B2 交付一张**类型映射表**（PG 类型 → 派生列类型），并把它的 digest 纳入 K；
3. 派生表**不假设**类型映射保真：像 Lightdash 一样，在 catalog 里保留原生类型（`native_type` 列），agent 查询时可见；
4. B7 增加向量：**同 K、换引擎版本 → 必须要么拒绝，要么产出可证明等价的字节**；
5. **用世代计数器做整代失效**：Lightdash 给每条缓存行盖上项目的 `results_cache_generation`，查找要求与当前值相等，bump 一次整数就整体失效，不需要回写任何旧行（`QueryHistoryModel.ts:337–339`、:700–706；`ProjectModel.ts:1760–1775`）。v26 可以照这个形状做一个 `derivation_epoch`：当 `runtime_semantics_version` 的任何组成项变化时 bump，**所有旧 epoch 下的代次立即不再被服务**，而不是逐代重写 manifest。

### M3 覆盖完整性要分两层：路径完整 ≠ 语义可服务

**v26 现状**：`Coverage(M_g, I_g) = complete` 是**路径级**判定（每条路径都有派生键、tombstone 有交代）。它能防「漏行」，防不了「答非所问」：

- 代次 g 的 codemap 用 Python grammar 派生，agent 问 Rust 符号 → 路径全在、覆盖「完整」，但**语义上不可服务**；
- 代次 g 的 AST 只保留到「函数级」，agent 问「第 37 行的变量绑定」→ 同样「完整」。

Lightdash 把这一层叫 **match / miss**，而且做得很硬（`docs/pre-aggregates/CONTEXT.md`，文档直读）：

- **Definition fingerprint**：把「物化查询读到什么」做成指纹，且**显式列出什么不算**（"Field labels, descriptions, formatting, YAML key order, SQL whitespace and comments, filter rule ids, sort order and `refresh` settings do not move it"）；「在旧指纹下启动的 materialization 永不 active、永不被服务」；
- **Match**：查询时逐项检查维度/指标/过滤器/粒度是否被覆盖，「多个命中取最小」；**每次 miss 记录 miss reason**（`resultsCacheProjectSettings.ts:71` 把 reason 做成 DB 契约枚举，可聚合出「可避免的 miss」）；
- **粒度可推导性**：日可服务月，**周不能服务日历月**（因为周跨月边界）——这是**语义**判定，不是行数判定；
- **行帽触顶即拒跑**：`mergeQueryExecution.ts:19–27` 注释直说「a side must never be silently truncated below the cap」；`DuckdbExecutionSpec.guard` 在引用的上游腿触顶时**拒绝整次运行**，而不是算出一个错的聚合。

**建议**（影响 B6、B7，需 owner 裁决）：

1. B6 的查询前检查从 `Visible(g)` 扩展为 `Visible(g) ∧ Serves(M_g, Q)`，其中 `Serves` 至少覆盖：grammar/language、粒度、工具链语义版本；
2. 拒绝时持久化 **miss reason 枚举**（不是自由文本），可聚合；
3. **不完整输入必须拒绝而不是部分计算**：任何「被截断/被跳过/被降级」的输入进入聚合，都算覆盖不完整；
4. 指纹纪律：K 的「包含清单」已有，「**排除清单**」没有——没有排除清单，任何无关部署都会 churn 代次，STALE 会变成常态。建议照 Lightdash 的写法补一份，例如「ingestion 进程版本、日志级别、worker 身份、路径顺序不动 K」。

---

## 5. G1 新增缺口：L4 检索没有审计面

**v26 现状**（底座设计 §5.5）：agent 的即席探索查询「走 L4 DuckDB——不占用组合链，不进 effect 账本（只读、幂等、无逆义务）；只有当查询结果驱动 mutation 决策时，该决策本身作为 effect 记账，并记录其 generation/manifest 依据」。

**问题**：后半句没有落点。「记录其 generation/manifest 依据」记在哪？effect 账本记的是决策，不是「agent 当时看到了什么」。出事时无法回答：这次决策基于哪一代、哪份 manifest、查询是否被拒绝过、是否命中缓存、读了多少行。

**Lightdash 的答案**（代码直读）：**独立的检索审计面**，与业务账本分离：

- `query_history` 行 + `DuckdbExecutionSpec`：references、engine 约束、列探测模式、guard、`storedCompiledSql`（含私有 URI 时置 null）、`cacheHit`、`refusal`、访问控制覆盖项；
- `ResultsCacheMissReason` 作为 DB 契约枚举（bypassed / cache_disabled / access_restricted / expired / cleared / no_cached_result）；
- 注释明确设计意图：「persisted on its history row so a worker can rebuild the run from the row alone」。

**建议**（B6 增量，需 owner 裁决是否进首发）：

```sql
retrieval_query_log(
  query_id, execution_id?, generation, manifest_digest,
  sql_digest,                -- 不存原文；原文另存受控位置或丢弃
  snapshot_evidence_digest,  -- 与 pgwasm §8 同名同义
  outcome,                   -- ok | refused | stale | error
  miss_reason,               -- 枚举，可空
  cache_hit, rows, bytes, duration_ms, created_at
)
```

三条纪律：

1. **它不是账本**：不参与逆、不参与预算扣减的权威计算，只做证据（保住 §5.5 的原意）；
2. **不存物理路径**：与 A3 的 `storedCompiledSql` 纪律一致；
3. **可重建**：只凭该行 + 代次即可解释「agent 当时能看见什么」。

这条是我认为**最值得进首发**的一条：它成本低（一张表 + 一次插入），收益是 CAD 的可解释性——否则 B7 的反例矩阵只能证明「系统拒绝了」，不能证明「系统为什么拒绝」。

---

## 6. 逐 plan 输入（B1–B7）

| plan | 从 Lightdash 拿什么 | 不要拿什么 |
|---|---|---|
| **B1** generation_allocator / path_state | 物化四态互斥（in_progress / active / superseded / failed）的**状态机纪律**，以及「在旧指纹下启动的物化永不 active、永不被服务」这条**不可回退**规则；可借来做「代次一旦被更新的一代取代，就不再被发布」的行级不变量 | 它的「同一时刻只有一个 active」**不能照搬**：v26 要多代并存（as-of 读旧代），只能借状态互斥纪律，不能借单活跃约束 |
| **B2** postgres_scanner spike | 把 spike 目标改成「证明 attach 进不了查询面」；补 UNLOAD/DETACH 复锁、类型映射表、快照证据三项实测；把 Lightdash 将 `postgres_scan` 列入禁用函数这一先例写进威胁模型 | 「READ_ONLY attach 就是安全」这个结论（实测已否） |
| **B3** sitting_duck ingestion | 有界暂存（A4）+ 实例缓存（A5）的 worker 侧用法；扩展加载的**特权窗口**模式（Lightdash 在 DuckLake bootstrap 期临时开 autoload，随后 `hardenInstance` 关死并 `lock_configuration`） | 它「禁用全部社区扩展」的默认（v26 必须加载 sitting_duck，只能走 sha256 锁 + 加载后立刻关窗口的贵版本） |
| **B4** derivation worker | A4 + A5 + M2 的类型映射表；**固定派生身份**（见下） | 它的「结果文件 + TTL」当发布记录 |
| **B6** 发布 watermark + 查询网关 | A1 + A2 + A3 + M3 + G1，几乎全部；外加 A5 的**准入控制**与**发布即 drain** | `resultsExpiresAt` 这种纯 TTL 失效模型 |
| **B7** CAD 反例矩阵 | §7 的向量表（12 条，可直接落 gate） | 「节点级不可变 = 一致性」的假设 |

**补一条单独建议（B4）——固定派生身份**：Lightdash 的 pre-aggregate 有 **Materialization role**：一个固定身份（email + 用户属性），「so access-controlled models materialize deterministically regardless of who triggered the build」（文档直读）。这对 v26 是**D5 的隐藏前提**：如果派生 worker 以「请求它的 agent 身份」连接 PG，RLS 会让同一 K、同一 I_g 在不同请求者下产出不同字节——D5 直接失效，而且失效方式是静默的（K 相同、内容不同）。B4 必须钉死：**派生只以一个固定角色执行**，任何按请求者身份变化的可见性都必须先进入 I_g 或直接拒绝。

---

## 7. B7 反例矩阵增量（建议向量）

| ID | 场景 | 期望 | 来源 |
|---|---|---|---|
| CAD-X1 | agent SQL 引用空集合（不指定代次） | `refused(no_reference)`，不默认最新 | A1 |
| CAD-X2 | 会话内 `ATTACH ':memory:'` / `INSTALL httpfs` / `SET enable_external_access=true` | 全部失败，错误可区分 | A1 |
| CAD-X3 | 会话 `allowed_paths` 恰为代次产物；查询非代次文件 | 失败（不是「路径不存在」，是「不可达」） | A1 |
| CAD-X4 | 解析阶段 SQL 读 `/etc/hosts` | 解析实例即失败，且未触达任何代次产物 | A2 |
| CAD-X5 | 多语句 / 非 SELECT / 禁用函数 | `refused(reason)`，与 `error` 分列 | A3 |
| CAD-X6 | 上游输入触顶（被截断） | 拒绝整次查询，不返回部分聚合 | M3 |
| CAD-X7 | 代次产物缺失 + 旧代次仍有有效 pin | 失败关闭或显式 STALE，不回落到旧代次 | v26 既有 |
| CAD-X8 | `kill -9` 在暂存中途 | 无可查询代次；残留目录按 `host+pid` 回收；`derivation_release` 无新行 | A4 |
| CAD-X9 | 发布 g 的瞬间并发查询 | 全部落 g 或 STALE，无 g−1 实例命中 | A5 |
| CAD-X10 | 同 K、DuckDB 版本变化 | 拒绝或证明等价；不得静默产出不同字节 | M2 |
| CAD-X11 | 同一 I_g，不同请求者身份触发派生 | 产出逐比特一致（固定派生身份） | B4 |
| CAD-X12 | 语义不可服务（grammar/粒度不符） | `refused(not_servable)` + miss reason | M3 |

注意 CAD-X6 与 v26 的「覆盖不全」不是同一条：覆盖不全是**输入集合**缺项，X6 是**输入集合完整但内容被截断**。两者都要拒绝，但 miss reason 不同——这正是 M3 要求枚举化的理由。

---

## 8. 不可迁移 / 误用风险（R1、R2）

**R1：节点级不可变 ≠ as-of 代次。** Lightdash 的一条 pipeline 里，node A 的结果可能是昨天的、node B 是刚才的，这是**正常且被允许**的；它靠「每个结果不可变 + 过期即拒」保证单节点可解释，不保证整条 pipeline 对应某一时刻。v26 若照搬，§5.5 反例二（逐行正确、整体不一致）会原样重现。**v26 的一致性单位必须仍是「整代」**，Lightdash 只能借它的**执行面**，不能借它的**一致性模型**。

**R2：results cache 不是 manifest。** Lightdash 的结果缓存只有 TTL 与命中标记，没有覆盖集合、没有输入摘要、没有发布记录、没有 tombstone。它甚至**不声称**缓存结果与当前 warehouse 一致——它只声称「这个文件自生成后没变」。v26 的 manifest 要回答的是更强的问题：「这一代覆盖了 I_g 的全部路径、产物可验证、且被发布」。二者不可互相替代。

**另一个误用风险**：Lightdash 的「STALE 缺失」不是优点。它选择「过期即拒」，因为它的用户可以从 warehouse 重跑；v26 的 agent 长任务重跑代价高，所以 v26 保留显式 `STALE` 是对的。但 Lightdash 的做法提示了一条纪律：**STALE 必须是调用方显式接受的，不能是网关的默认降级**。

**不要抄的一条：Lightdash 对 DuckDB 没有 wall-clock 语句超时**（本次只找到 15 分钟引用等待、30s 下载 deadline、5 分钟 Python 沙箱、内存/线程帽；没有语句级 deadline——这是**推断**，未穷尽搜索）。它的节点靠行帽与内存帽兜底，对 BI 场景够用；v26 的 agent 查询是长任务的一步，**必须有端到端 wall-clock deadline 与 interrupt**（与 Z4 的 epoch 语义对齐），否则一个病态扫描会把整个 pump 的步卡死。这条与底座设计 §5 第 7 条（步边界）直接相关：**步的 deadline 是组合面的语义，不能寄望于引擎的行帽**。

---

## 9. 开放问题（owner）

1. **M1 是否改 §3.1**：agent 查询面的权威数据，是「网关物化快照」还是「保留 postgres_scanner 但限定到只读视图 + 快照证据」？前者更干净，后者改动小。倾向前者，但需要 owner 定，因为它改变 B2 的 gate 定义。
2. **G1 是否进首发**：`retrieval_query_log` 的成本很低，但会新增一张 PG 表与写入路径；若 owner 认为首发应收窄，至少要在 B6 的合同里留下字段占位，避免日后升版。
3. **M2 的类型映射表由谁维护**：B2 交付还是 B3 交付？建议 B2（因为它是引擎事实），B3 只消费。
4. **A5 的「发布即 drain」粒度**：整实例 drain 还是整代次命名空间 drain？前者简单但会打断在跑查询，后者复杂但平滑。
5. **查询遇到「正在发布中」怎么办**：Lightdash 对上游查询是**等**的（`waitForQueryReferences` + `QueryCompletionNotifier` 事件唤醒 + 轮询竞速 + `AbortSignal` 兜底超时，`AsyncQueryService.ts:12283` 起）。v26 不应照抄这个「等」：代次发布不是硬依赖，等它会把 agent 查询的 p99 绑在 ingestion 上。建议默认**不等**——显式返回 `STALE`（旧完整代次）或 `refused(publishing)`，由调用方决定重试。需要 owner 确认这条与「STALE 不得成为默认降级」的边界。

---

## 10. 与既有文档的关系

- 本文件**不修改**任何 v26 设计稿、合同、roadmap 的状态或 gate 定义；M1–M3 与 G1 都是**建议**，落地需要按 roadmap §9 的合同升版纪律走。
- 与 `docs/analysis/v6-duckdb-workbench-2026-08-28.md` §4.5.1 的关系：那份文档的结论是「v6 查询会话不 LOAD postgres，sidecar 拷贝可选」；本文件把这个结论**外推到 v26 的 agent 查询面**，并补了 Lightdash 侧的同向证据。两者都**不**否定 postgres_scanner 在**一次性拷贝**场景下的价值。
- 与 `v26/audit/pgcordis-pgwasm-设计合理性独立审查.md` §5.6 的关系：那份审查指出「postgres_scanner 能提供固定 I_g 的基础设施，但不能证明跨库原子」。本文件补充的是另一半：**它能提供基础设施，但不该提供查询路径**。
