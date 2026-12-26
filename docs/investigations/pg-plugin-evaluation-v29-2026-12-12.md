# 评估：9 个 PostgreSQL 插件对 V29 及后续开发的价值

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | 调研结论，非计划、非冻结文档、未提交 |
| 方法 | 逐个抓取官方文档/仓库原始页面（PGXN、GitHub README、pgjev.com），再对照本仓库 V29 合同与既有实现 |
| 判定基准 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`v29-authority-matrix.md`、`v29-threat-model.md`、`docs/plans/v29-g1-*.md`，以及 v13/v12 既有实现 |

---

## 0. 结论（TL;DR）

**没有一个应该在 G1–G8 装进 V29。** 这不是保守，而是这 9 个插件解决的问题类别，大多正好在 V29 的**非目标**里：

- `任意 guest SQL` 是非目标（主设计 §1.2）→ 命中 pg_agent_gate；
- `完整 DuckDB/CAD 检索层` 是非目标（§1.2）→ 命中 4 个向量插件；
- `外部 IO 不得发生在数据库事务内`（§3.1、§10.2）、`gateway 不直接调用 provider`（TM-GATE-001）→ 命中 jev、pg_conduit；
- G1 明确不加第二个驱动、不加新依赖，且 OG-PGBIN 的 PG 18.4 是**复制出来的固定树**，往里加扩展要先改 provenance/`toolchain.lock`。

分层结论：

| 层 | 插件 | 建议 |
|---|---|---|
| 抄机制，不装 | `pg_agent_gate` | **9 个里最相关**，但方向与 V29 相反：它是"给持 DB 凭据的 agent 加闸"，V29 是"agent 根本不持凭据"。借它的 4 个机制（行数上限、回滚式 dry_run、绑定断言、append-only 拒绝记录）作 G7/未来数据分析的设计输入 |
| 抄机制，不装 | `pg_phasevec`、`pg_recall_guard`、`pg_grammar_guard` | 三个都是"证据/漂移"类工具，与 V29 的 digest + conformance 文化同构；但都绑定向量/约束解码场景，V29 当前没有该场景。概念可 20 行 SQL 自实现 |
| 未来产品面（V29 之后、独立库） | `pg_pinecone`、`pg_vectorsearch` | 只在真正做大规模检索时评估；且 PG 18.4 固定树里**已经有 pgvector 0.8.2 和 vchord**，它们是在跟已有的东西抢位置 |
| 明确不建议 | `jev/pg-jev`、`pg_conduit`、`PostgresAI`（除 pg_ash 试点） | 各有硬阻断：PG 版本上限、`plpython3u`+superuser、事务内外呼、`dblink`、beta 产品线 |

一句话：**这 9 个的价值是"设计参照"，不是"依赖"。V29 真正该抄的是它们的失败语义，不是它们的二进制。**

---

## 1. 判定基准：在 V29 里"有用"意味着什么

| V29 硬约束 | 出处 | 对插件的直接后果 |
|---|---|---|
| 唯一语义权威在 PostgreSQL；projection 可重建但不得决定命令合法性 | §1.3、§10.2 | 任何自带调度表/自带审计表的扩展都是**第二权威**候选，只能当观测面 |
| 插件不持 PG 凭据；角色不能由插件自选；SQL 从登录身份重推 principal | §11.2、authority matrix §1 | 面向"agent 自己连库"的扩展（pg_agent_gate）模型不成立 |
| 外部 IO 不得发生在数据库事务内 | §3.1、§10.2 | 库内 HTTP（pg-jev、pg_typesafe、`http`/`pg_net`）不能进权威事务路径 |
| gateway 不得直接 spawn/provider 调用，一律经 V25OwnerRuntime | TM-GATE-001 | 任何绕过 V25 的 provider 通道都是红 |
| 任意 guest SQL、完整检索层、多主机 HA、多租户 hostile sandbox 均为非目标 | §1.2 | 9 个里有 5 个正落在非目标上 |
| G1 不加第二个 DB 驱动、不加 JSON Schema 包；migration 只跑 0001–0005 | G1 实施计划 §6 | G1 期间任何 `CREATE EXTENSION` 都越界 |
| 验收用复制出来的 PG 18.4 私有集群，只用复制树里的二进制 | OG-PGBIN | 新扩展必须先进那棵树并留 digest，否则 G1S-07/G8 根本看不到它 |

补充一条**仓库既有实践**（比 V29 更早、更硬）：v13 的 `G-sql-write-closed` 规定 SQL 工具是**具名闭集**——名单外的 `VOLATILE` 一律拒；`VOLATILE` 还必须声明 `write_targets` 才能启用；`prosrc` 里出现 `dblink`/`pg_net`/`COPY PROGRAM` 直接判红；扩员要 guard 源码、设计修订、部署 gate 同步发。也就是说，本仓库对"agent 跑 SQL"的既有答案一直是**白名单函数**，不是"任意 SQL + 运行时检查"。

---

## 2. 逐项评估

### 2.1 `pg_agent_gate` —— 最相关，但方向相反

**它真正做什么**（据其 threat-model / verbs / execution 文档）：

- 注册过的 agent 角色被 server hook 限制：会话里**除了七个动词、事务控制、`SHOW`/`DISCARD`/`DEALLOCATE`/`RESET` 之外什么都执行不了**；
- 提案先过 PostgreSQL 自己的 parser/planner/analyzer/rewriter，再按 agent 自身权限执行；
- `max_rows`：一条写入触及的行数超限就回滚（含 trigger/函数写的行）；
- `dry_run`：在子事务里真跑一遍然后回滚，给出 touched rows 与每条写入行的 before/after；
- 绑定断言（依赖同作者的 `pg_living_assertions`）：写入后求值，`broken` **或求值报错**都撤销；
- append-only 记录提案、执行与拒绝原因。

版本 0.4.5（2026-12-06）、Apache-2.0、Rust/pgrx 0.19.2、要求 **PG 18+**（文档实测 18.7/19.0）、建议 `shared_preload_libraries`。

**与 V29 的三个真实接点**

1. **G7 query handle 的"能查什么"边界**。V29 G7 给 wasm guest 开放 `query`，目前靠 capability handle + 快照 + query log 控制。`max_rows` 这类**行数预算**是 V29 没有的维度（V29 只有 wasm 的 fuel/memory/table 预算，没有 SQL 影响面预算）。
2. **G4/G7 的"提案—预览—提交"形状**。V29 完全没有"先把影响面给人看再提交"的机制；`dry_run` 的子事务回滚 + before/after 影像是可借用的一种实现。
3. **断言的失败语义**。"check 跑不起来 ≠ check 通过"这一句，正好是 V29 全部 fail-closed 向量要求的东西；可以直接拿来做 `v29_obs` projection 的一致性断言。

**四个阻断点**

1. **安全模型相反。** 它假设 agent 持有一条数据库连接（威胁模型原文："it holds a connection as its role"）。V29 的 `AM-ROLE-001` 要求插件/进程环境**没有 PG secret**，agent 只调 capability。装它等于换一套安全模型。
2. **默认配置会静默失效（fail-open）。** 文档自己写了：只用 `register_agent` 设的 per-role `session_preload_libraries` 时，"the sessions of other roles do not load the gate, and a superuser's session that has not loaded it can still `GRANT` the agent role to another"。没预加载 = 闸不存在。V29 的文化是"缺一行就 fail-closed"，这条运维属性不能接受。
3. **第二审计权威。** 它自己的 append-only 记录不是 `v29_cordis.events`。V29 §10.2 规定事件权威唯一；外挂记录只能当观测，不能当证据——那它的审计价值就掉了一半。
4. **供应链。** 0.x + 后端 hook + 必须预加载，进 OG-PGBIN 的复制树要新增 provenance、digest、`toolchain.lock` 条目，还要为它加 Rust 构建链。对 G1 来说是纯负债。

**建议**：不装。把 `max_rows` 预算、回滚式 dry_run、绑定断言、拒绝也入审计这 4 个机制写进 G7 / 未来"数据分析能力"的设计输入。真要试，放在**独立的一次性 scratch 库**里做，不进 `v29/`（见 §5）。

---

### 2.2 `pg_conduit` —— 事实更正 + 不建议

**先更正**：它**不是** `manu15` 的作品。PGXN 作者页显示作者是 `brunolnetto`（Bruno Peixoto），该作者名下仅此一个发行版。`manu15` 名下是 7 个：`pg_agent_gate`、`pg_grammar_guard`、`pg_living_assertions`、`pg_phasevec`、`pg_plan_guard`、`pg_promise_guard`、`pg_recall_guard`。

**事实**：0.2.0（2026-12-09）、MIT、PGXN 状态 **Testing**、元数据 PG 14+，CI 只覆盖 14/15/16（**17/18 未证**）；依赖 `dblink` + `plpgsql`，装 `dblink` 要 superuser；并行 worker 靠 `dblink`；`conduit.run`/`catchup` 在步骤间提交，**不能放进事务块**。

**为什么不建议**：对 V29 它是**第二个编排状态机**（Cordis 已有 run/fiber/event/retry 语义），而且 `dblink` 正是 v13 `G-sql-write-closed` 明令拒绝的通道。它擅长的 DAG-of-DAG、semantic layer、medallion 是 BI 面，不是 V29 的验收面。运维上我们已经有 `pg_cron`（仓库在用）。

**唯一可借**：它的"versioned JSON manifest + data contract"形状，与 V29 的 migration/envelope 版本化思路同源，但没有超出我们已经有的做法。

---

### 2.3 `pg_pinecone` —— 真实、成熟度最高，但不是 V29 的事

**事实**：0.14.0（2026-12-08）、Apache-2.0、PG 17/18、pgrx 0.19.2、需要 superuser。三种引擎（`pgvector` / `native` / `remote`），`native` 是 IVF + RaBitQ，在本机跑、过滤在搜索中生效、无网络。

**两个必须更正的点**：

1. **`native` 引擎仍然要求装 pgvector。** README 的 Requirements 明写 "PostgreSQL 17 or 18, superuser access, and pgvector installed on the server"，示例先 `CREATE EXTENSION vector`。所以"一个索引三种引擎"不等于"可以摆脱 pgvector"。
2. **`remote` 引擎有读己之写问题**：提交后的写入是异步同步到 Pinecone 的，remote 搜索不保证 read-your-writes；且要 `shared_preload_libraries`。

**对 V29**：V29 不做检索层（§1.2 非目标），当前没有任何 embedding 列；而固定的 PG 18.4 树里**已经有 pgvector 0.8.2 和 vchord**。它相对 pgvector 的真实优势是"大过滤 + 低内存"，属于规模问题，不是架构问题。

**建议**：V29 不装。等真出现"过滤强、内存紧、千万级以上"的检索需求时再比 pgvector / vchord / pg_pinecone 三家。

---

### 2.4 `pg_vectorsearch` —— alpha 是真的 alpha

**事实**：0.2.0（2026-11-20）、PostgreSQL License、PG 18+、C/Meson。README 自己写 **"Status: alpha. Meant for testing, not production."** 0.2.0 因为 on-disk 格式变化**要求重建全部 PRISM 索引**。已披露问题包括：过滤扫描可能返回少于 `LIMIT` 的行、有序扫描会被 `work_mem` 大小的缓冲静默截断、rebalance 后旧 posting list 空间要 `REINDEX`、部分参数设置会显著降低 recall、拒绝 unlogged 表和表达式索引。

PRISM = 分区路由 + 分层质心 + 密集 posting list；RaBitQ = 二值量化 + 误差界，用来先粗筛再回表精排。它能直接建在已有 `vector`/`halfvec` 列上，不必改表——这是它最漂亮的地方。

**建议**：不采用。等 0.3/1.0 且上述正确性问题关闭。作为"pgvector 列原地换索引"的路线图值得记一笔。

---

### 2.5 `pg_phasevec` —— 概念最贴 V29，产品最不成熟

**事实**：0.20.1（2026-12-06）、Apache-2.0、PG 18/19、C+SQL、PGXS、UTF8 库。它把 embedding 与**被读的那行文本的 SHA-256**、以及 reader 绑定在一起，行变了就能判 stale。README 自述 **"0.x preview"**、"research software by one author"、"Do not put data you cannot rebuild behind it yet"，并公开列出 red-team findings。搜索需要**本地 reader 进程通过 Unix socket**；它自己明说**不是大语料向量索引**。

**对 V29 的价值在概念层，不在二进制**：V29 整套 digest/evidence/artifact-trust 的纪律（artifact 绑定 source digest、build_id、approval、attestation）与 phasevec 的"reading 绑定文本哈希 + 权重哈希"是**同一种思维**。未来若做 RAG，正确姿势就是：

```sql
-- 20 行就够，不需要扩展
embedding vector(1024),
embedding_text_sha256 bytea NOT NULL,
embedding_model_digest bytea NOT NULL,
-- 查询时只接受 sha256(current_text) = embedding_text_sha256 的行
```

**建议**：不装，借"provenance 三件套"（文本哈希、模型/权重 digest、reader 身份）。

---

### 2.6 `pg_grammar_guard` —— 更正一个关键预期

**事实**：0.5.0（2026-12-06）、Apache-2.0、PG 11+（CI 11.22–19.0）、**纯 SQL，无共享库**；依赖同作者的 `pg_living_assertions >= 0.5.6`；`CREATE EXTENSION` 需要 superuser（二者都不是 trusted）。

**必须更正**：它**不生成 SQL 语法**。文档明说它从 catalog 生成的是**标识符**级 grammar（表名、列名、enum label），"does not generate a grammar for SQL itself and does not validate open-ended fields such as shell commands, file paths, free text, or arbitrary SQL"。它保证的是"不存在的表/列不可达"，同时自己强调"does **not** make the answer right"。

**对 V29**：两个现实障碍。

1. **消费端不在我们手里。** GBNF 要由采样器执行；V29 的 provider 走 V25OwnerRuntime 的受管通道，DeepSeek 这一类 OpenAI-compatible 接口是否支持 grammar 约束**未验证**，且 TM-GATE-001 不允许我们另开一条带语法的通道。
2. **V29 没有"给用户看 schema"的场景。** 它是内部权威库，表名本身不是要暴露给模型的东西。

**建议**：不装。若将来做 text-to-SQL 产品面，它的两个机制值得抄：**从 live catalog 生成 grammar**、**把 grammar 连同 catalog digest 一起批准，之后检测 drift**。

顺带：v6 已经做过 DuckDB 侧的 grammar guardrail（`v6/dialect_guardrails`、`v6/session_durability/duckdb_grammar.py`），但那是 DuckDB 方言，与本插件无关。

---

### 2.7 `pg_recall_guard` —— 未来 RAG 的验收范式

**事实**：0.3.0（2026-12-06）、Apache-2.0、PG 10+、SQL-only。做法：从 catalog 发现向量索引 → 采样查询 → 与**精确**最近邻对比 → 记录获准的 recall 基线 → 之后报 drift（ok/critical）。成本是每条采样查询一次精确全表扫描，定位是**定时采样**而非每次请求。RLS 生效的表不测量，`measure()` 抛错、`check()` 报 `COULD NOT MEASURE`。README 明说"Nobody has run this against a production workload"。

**对 V29**：V29 现在没有 ANN 索引，装了也无对象可测。但它的**形状**（基线 + 漂移 + 无法测量不等于通过）与 V29 的 conformance/evidence 文化完全一致，值得作为将来检索层的验收模板。

**建议**：不装。等有 ANN 索引时再评估；届时它需要独立只读副本，因为精确对比会打主库。

---

### 2.8 `jev / pg-jev` —— 三重硬阻断，而且我们已经有了

**事实**：0.2.1（2026-10-03）、PostgreSQL License、**PG 14–17**、`plpython3u`（untrusted）+ **superuser** 安装；默认向 `https://api.typesafe.ai/v1/systemone` 发 HTTPS，按行批量（默认 20 行/请求）调用，按输入 token 计价（其自带 SQL 用 `$42 / 十亿 input tokens` 估算）；无向量列、无索引。

**三重阻断**：

1. **版本**：文档明写 "Self-hosted PostgreSQL 14–17"。V29 固定 **18.4**，直接不兼容。
2. **权限模型**：`plpython3u` + superuser，与 authority matrix 的窄角色/SECURITY DEFINER 体系冲突。
3. **IO 位置**：`WHERE jev(...)` 必然在事务内发网络请求，违反 §3.1/§10.2 与 TM-GATE-001。

**而且我们已经有更好的形态**：`v12/jev_client.py` 是**事务外**客户端（OpenRouter `/api/alpha/decisions`，与 TypeSafe 原生 systemone 同 body），`v12/indb/v12_indb.sql` 是当年测过的库内 `pg_typesafe` 变体（实测库内判断持锁 1.3–1.6s），v16 用 `FakeJev` + 反空转断言把它接进记忆控制面。V29 的设计正是把这个"库内判断"例外**收回**：外部 IO 一律走 V25。

**建议**：V29 不采用。保留 v13/v16 的事务外客户端形态；真要在未来产品里用，走客户端 + provider 治理，不要走扩展。

---

### 2.9 `PostgresAI` —— 不是扩展，按部件分开看

**事实**（逐个部件）：

| 部件 | 事实 | 对 V29 |
|---|---|---|
| `pgai skills`（`npx pgai`） | Apache-2.0；npm `latest` 当前是 `4.0.0-pre22`，`rc` 是 `4.0.0-rc.10`（稳定 4.0 GA 状态未证）；APG 17–19 | 是"给 coding agent 的 PG 运维技能包"。可作 G8 runbook 的写法参考，不必依赖 |
| `pg_ash 2.0` | Apache-2.0、**纯 SQL**、GA、PG 14–19、采样 `pg_stat_activity`、`ash.report()` 不发 LLM 调用 | **唯一低成本可试点项**：放进 scratch 集群诊断 G2/G8 的等待事件。但它采样自身也有开销 |
| Monitoring v4 | **public beta**；Rust 单二进制 `pgai-mon` + Parquet/S3 + 内嵌 DuckDB | 不适用；且是另一套存储面 |
| DBLab 5 分支 | 公告是 beta，**其官方文档同时说仍是 pre-release，且当前没有任何 npm `pgai` 构建含 DBLab 5 命令**；稳定版仍是 4.2.2；依赖 ZFS（Linux） | 对 G2–G8 的 crash 矩阵并行化**思想上有价值**（秒级 thin clone），但 macOS + APFS 直接不可用，且 5 不可装 |
| Continuous Health Control | 商业 Console/套餐（$16/$128/$512 起） | 不涉及 |

**建议**：`pg_ash` 可作为**可选诊断试点**（不进权威路径、不进 `v29/`）。DBLab 只在将来有 Linux CI + ZFS 时再谈——它是唯一能实质加速 V29 G8 崩溃矩阵的东西，但当前环境不具备。

---

### 2.10 清单外补充：`pg_living_assertions` 比清单里多数更贴 V29

因为它被两个清单项依赖，顺手查了：0.5.12（2026-12-06）、Apache-2.0、**PG 11+、纯 SQL、无共享库**、`schema = living_assertions`、`relocatable = false`。

它的定位是"把'应该一直为真'的事写成查询，登记批准人、最近一次检查时间与结果；检查在只读子事务里跑并回滚；**每个结论都带年龄，因为过期的 holds 和新鲜的 holds 读起来一模一样**"。

这与 V29 §12 的"证据须带时间与来源"、conformance/vector 文化高度同构。**潜在用途**：给 `v29_cordis`/`v29_exec` 写运行时不变量（例如"没有 receipt 的 effect 不存在"、"没有 permit consume 的 boundary 不存在"）当**断言式 tripwire**，而不是只靠 Python gate。

**但同样不建议现在装**：V29 G0 freeze 的写入边界不含它，装进固定树要改 provenance；而且我们的 gate 本来就是确定性 Python 脚本，运行时 tripwire 属于"更晚的生产运维"话题。**结论：记一笔，G8 之后再评估。**

---

## 3. 对你原始 brief 的事实更正

| 你的描述 | 实际 |
|---|---|
| 1/2/5/6/7 都标了 manu15 相关 | 只有 1/5/6/7 是 manu15；**pg_conduit 是 brunolnetto**，且该作者只有这一个发行版 |
| pg_conduit "原生 PostgreSQL 的 DAG 编排引擎" | 需 `dblink` + superuser，步骤间提交、不能进事务块，PGXN 状态 **Testing**，CI 只到 PG16 |
| pg_pinecone "一个索引三种引擎（native/pgvector/remote）" | 对，但 **native 也要求装 pgvector**；remote 异步同步、不保证读己之写 |
| pg_vectorsearch "目前仍是 alpha" | 对，且比"alpha"更严重：0.2.0 变更 on-disk 格式需重建索引，有限制扫描少返行、有序扫描被 `work_mem` 截断等已披露缺陷 |
| pg_phasevec "记录 embedding 对应的文本哈希和 reader" | 对；但它是 0.x preview、"research software by one author"、**不是大语料索引**、搜索需本地 reader 进程走 Unix socket |
| pg_grammar_guard "让 constrained LLM 无法生成不存在的表/列/值" | 对；但它**不生成 SQL 语法**、不校验开放式字段，且依赖 `pg_living_assertions`、装它要 superuser |
| jev "无需向量列或索引" | 对；但 **只支持 PG 14–17**、要 `plpython3u` + superuser、默认逐批外呼 TypeSafe API |
| PostgresAI "DBLab 5（秒级 thin clone 分支）" | DBLab 5 仍是 pre-release，官方文档说当前构建里还没有这些命令；稳定版 4.2.2；依赖 ZFS |

---

## 4. 建议路线（按时间轴）

| 时间 | 动作 | 理由 |
|---|---|---|
| G1 期间（现在） | **一个都不装**，一个都不写进 `v29/` | freeze 边界 + 无新依赖 + 复制树 provenance；装了也进不了 G1S-07 的验收 |
| G2–G6 | 不引入外部扩展；把这 9 个的失败语义当作 review checklist（见下） | Cordis/V25/wasm 的正确性靠我们自己的向量证明，不靠第三方监控 |
| G4 设计评审时 | 把 `max_rows` 影响面预算、回滚式 dry-run、绑定断言写进"未来 SQL 能力"输入 | 若 G4/G7 之后真要做数据分析，这是唯一值得抄的部分 |
| G7（query handle） | 明确记录：任意 SQL 仍是**非目标**；capability + 快照 + query log 不变 | 否则 pg_agent_gate 会以"很方便"的名义被引进来 |
| G8 | 可选：`pg_ash` 进 scratch 集群做诊断试点（不权威、可丢弃） | 唯一低成本的 Ops 试点 |
| post-V29 / 检索产品 | 才评估 `pg_pinecone` / `pg_vectorsearch` / `pg_recall_guard` / `pg_phasevec` | 那时才有 embedding 列和索引可谈 |
| 永不进核心 | `pg_conduit`、`pg-jev`、PostgresAI Console | 第二编排器 / 事务内外呼 / 商业控制面 |

**可复用的 review checklist（从这批插件抄来的问题，值得进 V29 的 review 模板）**：

1. 该机制默认配置下会不会**静默失效**？（pg_agent_gate 的 fail-open 教训）
2. 它的"检查通过"是否包含"检查**跑不起来**"？（应算失败）
3. 它是否引入**第二份审计/状态**？权威在哪？
4. 它的预算维度是资源（fuel/memory）还是**影响面**（行数/字节）？
5. 它是否在事务内做网络/外部 IO？
6. 它的"漂移/过期"是否有**年龄**，还是只报一个布尔？

---

## 5. 如果仍想亲手验证 pg_agent_gate（低成本、不碰 V29）

不做这个也不影响结论；做的话建议严格隔离：

1. 从固定树复制 PG 18.4 到临时目录（沿用 `v26/w4/harness/pg_scratch.py` 的复制纪律），`initdb` + Unix socket；
2. 装 `pg_living_assertions`（纯 SQL，先装它）+ `pg_agent_gate`（pgrx 0.19.2 构建，需与 18.4 头文件匹配）；
3. 写 `shared_preload_libraries`，`register_agent` 建一个非 superuser 角色，`bind_assertion` 绑一条不变量；
4. 跑四件事：正常 `propose/commit`、超 `max_rows` 被撤销、断言 broken 被撤销、**故意不预加载**看它是否静默放行；
5. 全程不写 `v29/`、不动 `toolchain.lock`、不提交。结论只回填到设计讨论。

预计 0.5–1 天。第 4 步的"不预加载"实验是唯一能直接回答"我们该不该抄它的失败语义"的实验。

---

## 6. 未验证项与来源

**未验证（不要在后续文档里当事实引用）**：

- `pg_conduit` 在 PG 17/18 上的行为（CI 只到 16）；
- `pg_pinecone` 在生产负载下的稳定性（只有项目自述）；
- `pg_vectorsearch` 的 recall 数字（项目基准，单机、生成数据集）；
- `pg_recall_guard` 的基线在任何真实流量下的有效性（作者自述无生产验证）；
- jev 的"校准概率"是否真校准（厂商声明，未独立复现）；
- `pgai` 稳定 4.0 GA 状态（npm `latest` 仍是 pre22）；
- DBLab 5 的实际可安装性（公告 beta 与文档 pre-release 自相矛盾）。

**本地核查过的事实**：固定树 `/Users/wxl/Projects/pgembed/src/pgembed/pginstall` 是 PostgreSQL 18.4，扩展目录含 `vector`（0.8.2）、`vchord`、`typesafe`、`stannum`、`pgmq`、`pg_cron`、`pg_net`、`http`、`provsql`、`timescaledb` 等；不含 `pg_living_assertions` / `pg_agent_gate` / `pg_pinecone` / `pg_vectorsearch` / `pg_phasevec` / `pg_grammar_guard` / `pg_recall_guard` / `jev`。

**主要来源**：

- https://pgxn.org/dist/pg_agent_gate/ · https://pgxn.org/dist/pg_agent_gate/docs/threat-model.html · https://pgxn.org/dist/pg_agent_gate/docs/verbs.html · https://pgxn.org/dist/pg_agent_gate/docs/execution-and-record.html · https://pgxn.org/user/manu15/
- https://pgxn.org/dist/pg_conduit/ · https://pgxn.org/user/brunolnetto/
- https://github.com/pinecone-io/pg_pinecone · https://docs.pinecone.io/guides/pg-pinecone/storage-engines
- https://github.com/timescale/pg_vectorsearch
- https://pgxn.org/dist/pg_phasevec/
- https://pgxn.org/dist/pg_grammar_guard/
- https://pgxn.org/dist/pg_recall_guard/
- https://pgjev.com/docs/getting-started/where-it-runs · https://pgjev.com/docs/how-it-works · https://github.com/realZachi/pg-jev
- https://postgres.ai/ · https://postgres.ai/docs/monitoring · https://pgxn.org/dist/pg_living_assertions/
