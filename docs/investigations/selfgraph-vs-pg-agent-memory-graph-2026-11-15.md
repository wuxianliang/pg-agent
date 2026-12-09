# selfgraph 对 pg-agent 的价值评估：要不要吸收、要不要做 Postgres AGE 版

日期：2026-11-15。状态：**调查报告，未实施，不代表任何里程碑通过**。
对象：<https://github.com/hydra-db/selfgraph>（Apache-2.0，clone 于 `/tmp/selfgraph-research/selfgraph` @ `168d6c6`）。
对照面：pg-agent 现行主线（HEAD `c145690`，M4 已收口）+ v25 文档（未实施）。
Apache AGE 事实取自 2026-11-15 的 apache/age 仓库与公开资料。

---

## 0. 结论先行

1. **对 v25 本身：零价值，且有害。** v25 是 Rust control pump 迁移，范围表里没有知识/检索/记忆任何一项；v25 M0 的准入条件要求 `B-M4 → v25` 在冻结面上**零 diff**（`v24/sql/**`、`v24/load.py`、`v24/s1`–`s12`、`v24/host/deepseek.py`）。现在往这条线上塞图/本体代码，等于让 M0 基线不可冻结。见 §2。

2. **对 pg-agent 的能力面：selfgraph 有 3 个真缺口，1 个伪缺口。** 真缺口：时间化事实（retire + as-of）、术语/本体接地（synonyms + 覆盖判定）、answerability/readiness（"能不能答"）。伪缺口：分层 `level`/tier —— pg-agent 的 `deterministic_floor` + 三态降级 + 策略行已经是同构物，而且更严格。见 §3、§4。

3. **"直接吸取"（搬代码）：不值。** 上游 2026-11-04 才建仓，36 个提交、10 天、2 个 git 身份（其中一个叫 `Claude`）、13 star、0 open issue、版本 0.2.0；Python 18,085 行 + TS 20,018 行。它的语义层（`_ops.py` 3,252 行）与 pg-agent 的"唯一存储端口 + 行不可变 + 预算/回执"是两套治理模型，且**自带的 LLM 层没有任何 token/成本核算**。搬进来等于引入一个 10 天龄、无成本纪律的 1.8 万行第二真相源。见 §1、§5。

4. **"做一个 Postgres AGE 版"：明确否决，且是三条路线里最差的一条。** 决定性理由是：**selfgraph 自己并不需要图查询语言。** 它的遍历是 Python 逐跳 BFS/PPR（每跳一条 `match_edges`），as-of 是 Python 侧全版本翻页，BM25 是 Python Okapi；全仓 Cypher 只有 `MATCH`/`MERGE`/`UNWIND`/`DETACH DELETE`，**零 APOC、零 `*1..` 变长路径、零 shortestPath**。既然不需要 VLE/最短路，AGE 唯一能提供的增量（Cypher 路径表达力）对这个移植毫无用处，剩下的全是代价：`agtype` 边界、手建 per-label 索引、planner 选择性写死（#2560）、`pg_dump` 静默失效（#2503）、以及直接撞上 pg-agent 已裁决的 OQ1。见 §5。

5. **如果哪天真要"PG 原生 selfgraph"，正确形态是"纯 SQL store"，不是 AGE。** 上游真正要实现的契约只有 20 个原语（`stores/_cypher.py:350-738`；TS 侧 `protocols.ts:78-160` 才是诚实规格），Kuzu 后端 439 行就是证据。一个 plain-SQL 后端约 600–900 行，能在任何托管 PG 上跑，还能保住 RLS/FK/`pg_dump`/pgvector。AGE 版是同一个工作量之上再加一整套运维面，换来的表达力上游根本不用。

**建议动作：现在不写代码。** v25 占着主线且需要干净基线。把 §4 的三项列成 v26 / mgraph v3 的候选，等 `mgraph` 的 `read_enabled`/`write_enabled` 真被打开（当前默认关）再做，因为在那之前这三项没有产品出口。

---

## 1. selfgraph 实测画像（决定"能不能搬"）

| 维度 | 实测 | 对移植的含义 |
|---|---|---|
| 年龄/活性 | 建仓 2026-11-04；36 commits；2 身份（`arrry-hydraDB` 27 / `Claude` 9）；13 star、1 fork、0 open issue | 总线因子=1~2，API 必churn；fork 后要长期背 1.8 万行 |
| 代码量 | Python 18,085 行 / 63 文件；TS 20,018 行 / 46 文件（近乎 1:1 镜像）；pytest 286 例、vitest 202 例 | 双语言镜像意味着每次语义变更要改两遍；pg-agent 只要 Python 部分也得跟上游分歧 |
| 存储契约 | `GraphStore` Protocol 只有 3 个成员（`protocols.py:47-68`），**真实契约是 `CypherPrimitives` 的 20 个方法 + `lock_node`**（`stores/_cypher.py:350-738`） | 契约文档与代码不一致；照 Protocol 实现后端会在运行期炸 |
| 后端 | Neo4j/Memgraph(`CypherStore`)、FalkorDB、Kuzu（439 行，双表 `N`/`R` + JSON 属性）、HydraDB（817 行） | **没有 SQL 后端、没有 Postgres、没有 AGE**；树内 `postgres|psycopg|sqlite` 零命中 |
| 逃生舱 | `run_cypher` 是公开一等能力（`graph.run_cypher`、MCP `run_cypher`、CLI `query`） | 非 Cypher 后端下这三处永久损坏，必须额外做门禁/禁用 |
| 时间模型 | 边按 `revision` 多版本物理共存，`is_current` 唯一；退休=置 `is_current=false, invalidated_at, invalidated_by`，不删行；as-of 由 Python 翻全部版本再挑 revision（`_ops.py:2376-2433`） | 语义可移植到 SQL；但 as-of 是 O(该端点全部版本) 扫描，无索引设计 |
| 检索 | 纯 Python Okapi BM25（k1=2.0,b=1.0，`retrieval.py:224-276`）、RRF、邻接哈希 PPR（`:635-677`）、hub 度 50 | 语料统计与打分全在进程内，DB 只负责分页取行；pg-agent 的 stannum 库内 BM25 是另一档 |
| 抽取/LLM | `litellm` + `instructor`；4 个 pass 的内联 prompt；**无 usage/成本核算**（`LLMConfig` 只有 model/temperature/retries/timeout/concurrency） | 与 pg-agent "provider 合同 + 预算 + claim/receipt" 直接冲突 |
| 本体 | pydantic `Schema`（`schema.py:106`）；`Definition.expression`（如 `count(Person)`）**全仓零引用、从不解析求值**；`from_tables` 只从表/列元数据草稿类型 | "认证定义"是文档装饰，不是可执行能力；不要被 README 的 ontology 叙事骗到 |
| 运维 | 测试默认需要活 Neo4j（`tests/helpers.py:24-37`），无 docker-compose | 想复用它的 286 个测试，得先搭 Neo4j 或改走 Kuzu 模式 |

**一句话**：工程质量不差（97.8% 参数有注解、async-first、sync 是代理不重复逻辑），但它是一个**"语义在 Python、存储要 Cypher"**的 SDK，而 pg-agent 是**"语义与真相在 SQL、零图扩展"**的运行时。两者不是同一物种。

---

## 2. 为什么对 v25 是零价值

三条硬事实：

1. **范围不含。** v25 交付面是 single/fair 调度、prepare/execute/finish、journal 互操作、DeepSeek 合同移植、多语言 one-shot 后端合同 v1、六项缺陷修正（`docs/designs/v25-rust-control-pump-2026-11-06.md` §1）。非目标里也没有隐藏的知识层：设计稿里 `检索|知识|记忆|memory|graph` 命中 0 次，计划里唯一命中是 `.gitignore` 的 `memory` 目录（`:447`）。
2. **基线不允许。** v25 M0 的 no-go 条件之一就是冻结面非零 diff（同上 §2.1）。图/本体相关改动必然落在 `v24/sql/**` 或新增 `v24/s*`，直接污染 `B-M4 → v25` 冻结面。
3. **阶段前置不允许并行。** M0 尚未开始（`v25/` 目录不存在，只有 4 份未跟踪文档）。此时插入另一条设计线，M0 的"稳定基线"目标就失效了。

结论：selfgraph 与 v25 的关系是**层次错位**，不是"有价值但优先级低"。它属于 v13 记忆/上下文那条线（`mgraph`），不属于 v25。

---

## 3. 能力对照：pg-agent 已经有了什么

pg-agent 的 `v13/mgraph`（3,408 行 SQL）已经把 selfgraph 的大部分意图用另一套形态做过一遍：

| 能力 | selfgraph | pg-agent 现状 | 判定 |
|---|---|---|---|
| 两表图承载 | 每 label 一张 AGE/Neo4j 表 | `memory_nodes` + `memory_links`，PK 含 `session_id`（`v13/mgraph/README.md:47`） | 已有；pg-agent 多了会话隔离与内容哈希自证 CHECK |
| 行不可变 | 只在边版本上"不删" | 节点/边 UPDATE 触发器拒 V3009 | **pg-agent 更严** |
| 关系闭集 | 任意 `type` | 九值闭集 `semantic|causes|caused_by|entity|temporal|proximity|contradicts|redundant_with|related_to` | 已有 |
| 矛盾 | `contradiction` 判 + retire | `mem_rel_contradicts` 模板 + V2 矛盾通路 | 已有（判定而非退休，差异见 §4.1） |
| 词法检索 | Python BM25 全扫 | stannum 单索引 + TINQL 谓词 + 43 键策略行（`v13_mgraph.sql:223`） | **pg-agent 更强**（库内、索引化、策略版本化） |
| 实体/关键词特征 | spaCy/regex + 别名匹配 | `v13_mgraph_entities_of`/`keywords_of`/`jaccard`，正则+分段器 | 已有（CJK 走 jieba） |
| 逐跳遍历 | Python BFS，每跳 `match_edges` | `v13_mgraph_neighbors` 一跳 JOIN + walk/round，每跳之间夹判断提交 | 已有，且计划里明写"不能收成一条递归 CTE"（`v13-dp9-memory-graph-plan-2026-09-23.md:56`） |
| LLM 判断 | `llm.generate` 直调 | `typesafe_ask` + 六族 29 模板 + `judgment_defaults` 三态 + 缓存 + 成本 | 已有；selfgraph 无成本核算 |
| 确定性兜底 | `level=light/balanced` | `deterministic_floor` + 策略行 + 降级三态（write/read exclude/degrade） | 同构，不必移植 |
| 单一存储端口 | `CypherPrimitives` 20 原语 | `v13_mgraph_neighbors` 是"唯一知道存储形态的端口" | **设计同构**（这条恰好独立验证了双方的选择） |
| 图查询语言 | Cypher 全量 | **零图扩展、`cypher(` 计数=0**（`README.md:48`、`:124`） | 相反路线 |

净结论：**重叠约七成，且重叠部分 pg-agent 的形态更贴自己的不变量。** 值得看的只剩下面四项。

---

## 4. 真增量：四项，按"价值/风险"排序

### 4.1 时间化事实（retire + as-of）——唯一真正缺的一等能力

**缺口证据**：pg-agent 的 supersede 只到语料/来源层（`v13_recall.sql:145,169` 的 `src.superseded_by IS NULL`）；`memory_links` 是纯不可变的当前态，没有 `event_time`/`invalidated_at`/`as_of`。也就是说，问"Ann 2021 年在哪工作"这类**历史态**问题，mgraph 目前答不了；selfgraph 的核心卖点正好是这一条（`README.md` "Facts that change"）。

**冲突点（必须先设计，不能照搬）**：pg-agent 的边**不可变**（UPDATE 触发器拒 V3009）。selfgraph 的做法是同一逻辑边多版本物理共存 + `is_current` 唯一。在 pg-agent 里照抄 `is_current` 等于给不可变表开口子，A1 组 gate（"UPDATE 节点/边 V3009"）会红。

**pg-agent 惯用形态**：新增**退休侧表**（append-only），而不是改边：

- `memory_link_retirements(session_id, src_hash, dst_hash, rel, retired_at, effective_at, retired_by_decision_id, replacement_src_hash, replacement_dst_hash)`；
- 读取端口 `v13_mgraph_links_as_of(sid, at)`：在 `memory_links` 上做 `NOT EXISTS (退休行 covering at)`，仍是一跳 JOIN + `ORDER BY structural DESC NULLS LAST, dst_hash ASC`（保持"唯一存储端口"不变）；
- 退休动作必须带 `decision_id`（照 `origin='jev'` 的既有 CHECK 形态），且只由 consolidate/route 角色写；
- 新策略键（`temporal_mode`、`retirement_min_confidence`）与新 `G-mg` 组，源码扫描闸门保持 `cypher(`=0 / `FOR UPDATE`=0。

**成本**：约 1 个里程碑（SQL ≈500 行 + 新 gate 组 + 策略键 + 账页 + README/matrix/ledger）。
**风险**：中。会动到读取端口与 `v13_verify_mgraph`；必须先钉"as-of 与现行读环共存"的结构断言。

### 4.2 术语/本体接地（synonyms + 覆盖判定）——中价值，低成本

**缺口证据**：`grep -ril "synonym|ontology|answerab|readiness" v13/*/*.sql v24/sql/*.sql` **零命中**。目前唯一的"同义词"是硬编码在策略 JSON 里的两张意图词表（`v13_mgraph.sql:176-177` 的 `routing_intent_causal/temporal`），改词表要翻策略版本，形态对但只能覆盖两个意图。

selfgraph 的取法（`terms.py:48,100` 的 `schema_forms`/`expand_tokens`）值得学的是**把同义词升成数据**：一张 `v13_ontology_terms(term, canonical, kind∈entity|relation|definition, synonyms text[], certified bool, version)`，锚项编译时并入 `v13_mgraph_anchor_terms`，让"雇主/公司/firm"都能落到 `Company`。

**成本**：约 0.5 个里程碑（表 + 策略版本 + 锚编译器一处改动 + 一组 gate）。
**风险**：低。但它只在"用户词汇与图词汇不一致"的真实数据上才有收益，需要一份小语料 benchmark 才证明得出来，否则就是加了一层没人用的表。

### 4.3 answerability / readiness —— 概念有价值，实现要重写

selfgraph 的 `answerability`（`retrieval.py:1100-1213`）是**纯确定性**的：把问题词项对到 schema 词项，未覆盖的即 `missing`，由此在无 LLM 情况下说"这图里没有你要的东西"。这正是"知道自己没有答案"的一半，而 pg-agent 只有 stopping/足够度判断（`v13_mgraph.sql` 的 `missing_stop_hi`/`continue_min`），没有"问题根本超出知识面"这一档。

但要按 pg-agent 纪律重写：不新造第二真相源，不新增 provider 调用。合理形态 = 一个 `mem_answerable` **新 point**（或在 §4.2 的术语表上做确定性覆盖），输出 `missing[]`，缺态走 `degrade` 而非伪造判断。和 §4.2 同批做，边际成本小。

### 4.4 不取的两项（明确记录，免得后来重议）

- **tier / `level` 阶梯**：pg-agent 的 `deterministic_floor` + 三态 + 策略行已等价，且策略行是 fail-closed 的（键集漂移即 V3009），比 selfgraph 的构造参数强。
- **Store Protocol / Cypher / MCP / CLI / TS SDK**：pg-agent 的 host/UI 面是 v24 的六动词 + 插件 ABI，与 selfgraph 的 MCP 37 工具不是同一层；引入即第二个控制面。

---

## 5. 为什么否决 "Postgres AGE 版"

### 5.1 撞已裁决的 OQ1（最硬的一条）

`docs/plans/v13-dp9-memory-graph-plan-2026-09-23.md:64-69` 已裁决：**OQ1 = A，两表 + 索引化一跳 JOIN，AGE 不进运行时**；已否决支线 B（AGE 图）的理由是"元原则『EXPLAIN 可钉』『单一真相』不成立 + pin 缺陷"。AGE 进核心的三条台账触发条件是（`:68`）：

1. 热路径变成**无逐跳判断的变长展开或最短路**，且一跳 JOIN 的 p95 实测不够；
2. pin 含 #2465/#2179/#2486/#2551/#2517（或等价）；
3. 刻画 gate 能钉确定性结构断言（不钉 EXPLAIN 原文）、单一真相、无双写，并重过 §8 元原则。

selfgraph 移植**一条都满足不了**：它的遍历带逐跳判断（不满足①）、它连变长路径都不用；仓库 pin 至今未修（②不满足，见 5.3）；把实体搬进 AGE 的 label 表意味着与 `memory_*` 双写或换真相源（③不满足）。

### 5.2 会让现有 gate 变红

`v13/mgraph/README.md:48,124` 与计划 `:380` 的源码扫描闸门断言 `cypher(` 计数=**0**（另含 `typesafe_ask`/`v13_append_event`/`FOR UPDATE`/`mock_response`）。AGE 形态必然引入 `cypher(`，A7 组直接红。这不是"改个断言"的事：那条断言是"单一真相"的可执行化。

### 5.3 AGE 自身在 2026-11-15 的状态

- **版本碎片**：最新 `1.8.0`，但按 PG 主版本的实际发布是 PG11/12/13→1.5.0、PG14→1.6.0、**PG16→1.6.0**、PG17→1.7.0、PG18→1.8.0；**没有 `release/PG16/1.8.0` 与 `release/PG17/1.8.0` 分支**。所有 tag 都带 `-rc0` 后缀（命名约定，非真 RC）。
- **活跃但窄**：已从孵化器毕业（2022-05-17）；近 6 月 65 commits、18 作者、头名占 43%；**235 open issue + 30 open PR**，近 6 月新开 90 / 关闭 31，积压 3:1。
- **数据安全**：`pg_dump`/restore **静默损坏**——`ag_graph.graphid` 是裸 `oid`，逻辑恢复后保留源集群值，所有 Cypher 查询报 `graph with oid N does not exist`，而 `psql -f` 退出码仍是 0（**#2503，2026-08-09 仍 open**）。对一个以"账本 + 回执"为立身之本的仓库，这是致命的运维面。
- **planner 不可钉**：内联属性映射选择性写死，多跳 `MATCH` "flips to" 坏计划（**#2560 open，2026-09-02**）——正是 pg-agent 元原则"EXPLAIN 可钉"要挡的东西。
- **RLS 刚补**：2026-09–10 才加执行（#2561/#2593），生成器里的 `INSERT` 权限检查仍 open（#2585）；≤1.7.0 的遍历实质绕过 RLS。
- **部署**：源码编译为主（`make install` + `pg_config`）；**PGDG apt 无包**（bookworm-pgdg 5,648 包里零命中）、Homebrew 404、PGXN 404；官方 Docker `apache/age` 有；托管只有 **Azure Flexible Server**（2026-04 起支持 PG18，且官方警告不支持就地主版本升级）。
- **性能旁证**（第三方、多数与竞品相关，仅作方向参考）：pg-raggraph 评测 GraphRAG 负载 p50 **3,079–3,906 ms vs plain 32–73 ms**；edgequake 在 PG18.6 + AGE 1.8.0、20 万节点上测得 plain 邻接表几乎每项都 ≤ AGE（最差比 1.087）。没有找到中立的一手 2–4 跳基准 —— 标 **unknown**。

### 5.4 决定性一条：上游根本不需要图语言

这是本次调查最有分量的发现，直接改变结论方向：

- 遍历：Python 逐跳 BFS/DFS/PPR，每次一条单跳 `match_edges`（`retrieval.py:439,635`）；
- 时间：Python 翻全版本挑 revision（`_ops.py:2376-2433`）；
- 检索：Python BM25 + RRF；
- Cypher 用量：`MATCH`×64、`MERGE`×35、`UNWIND`×11、`DETACH DELETE`×11，**零 APOC、零 `*1..`、零 shortestPath、零列表推导**。

也就是说：**selfgraph 对图数据库的全部要求 = "带属性索引的邻接表 + 单跳按端点/类型过滤 + 批量 UPSERT"。** 这恰是 Postgres 普通两张表 + btree + `INSERT ... ON CONFLICT` 能做的；AGE 的 VLE/路径类型在这里连一次都用不上。因此"AGE 版"是**用一个更贵、更难钉、更难备份的存储，去换上游不需要的表达力**。

同理，pg-agent 侧也不该用 AGE：`v13_mgraph_neighbors` 已经是一跳 JOIN，"逐跳夹判断"是架构选择（`:56`），不是待优化的缺陷。

### 5.5 如果目标其实是"做一个 PG 原生的 selfgraph 产品"

那正解也不是 AGE，而是 **fork + 一个 plain-SQL store 后端**：

- 契约只有 20 个原语 + `lock_node` + `initialize`/`transaction`/`close`（TS `protocols.ts:78-160` 是诚实规格；Python `Protocol` 不可信）；
- 参照 Kuzu 后端（439 行、双表 `N`/`R` + JSON 属性）就能写：两表 + `jsonb` 属性 + `ON CONFLICT` + btree/GIN，约 **600–900 行**；
- 收益：任何托管 PG 可用、保住 RLS/FK/`pg_dump`/pgvector、可与业务表同事务；
- 代价：要处理 `run_cypher`/MCP/CLI `query` 这个一等逃生舱（非 Cypher 后端下必须显式禁用并改文档），以及**长期背一条与 10 天龄上游分歧的 1.8 万行代码**；License Apache-2.0，搬代码需更新 `THIRD_PARTY_NOTICES.md`。

结论：技术上可行且不贵，**但现在不值得做**——上游 API 还会变（0.2.0、36 commits、单作者），fork 的维护成本会吞掉收益。触发条件建议：上游到 1.0 或 ≥6 个月稳定、或出现官方 SQL 后端、或有第二个真实采用者。

---

## 6. 建议动作

| 时间 | 动作 | 判定标准 |
|---|---|---|
| 现在 | **不写任何图/检索代码**；本文归档为调查结论 | v25 M0 冻结面零 diff 不受影响 |
| v25 M0 收口后 | 若 `mgraph` 的 `read_enabled`/`write_enabled` 仍默认关，则本议题**继续挂起**（没有产品出口） | 打开开关 = 立项前提 |
| 立项时 | 只做 §4.1 + §4.2/§4.3，作为 mgraph v3 / v26 的 2 个里程碑；形态必须是"退休侧表 + 唯一存储端口 + 新 G-mg 组 + 策略键" | 源码扫描闸门 `cypher(`=0 不许放宽；A1 组"UPDATE 拒 V3009"不许放宽 |
| 长期 | 把 §5.5 记为"PG 原生 selfgraph"的可选项与触发条件，不排期 | 上游 1.0 / 官方 SQL 后端 |

**反向触发（什么情况下重开本议题）**：① 有真实问题需要"历史态/时点"答案，且现有 recall 的 `superseded_by` 表达不了；② 出现"用户词汇与图词汇大面积不一致"的实测语料；③ 业务要求"库里没这东西时必须说不知道"，而 stopping 判断给不出。

---

## 7. 证据与未核实项

**本次实测**：selfgraph clone `168d6c6`（2026-11-14），LOC/测试/提交数由 `git`、`wc`、AST 统计得出；存储契约行号取自 `src/selfgraph/stores/_cypher.py`、`protocols.py`、`typescript/src/protocols.ts`；"零 `*1..`/零 APOC/零 shortestPath"由全仓正则确认；`Definition.expression` 零引用由 `grep '\.expression'` 在 `src` 与 `typescript/src` 确认。
**pg-agent 事实**：`docs/plans/v13-dp9-memory-graph-plan-2026-09-23.md:56,64,68,69,207-209,380`；`v13/mgraph/README.md:47-48,124`；`v13/recall/v13_recall.sql:145,169`；`v13/mgraph/v13_mgraph.sql:176-177,223`；v25 设计与计划 §1、§2.1。
**AGE 事实**：apache/age 仓库 `age.control`、`META.json`、branches、releases、`regress/sql/*`、`RELEASE`；Docker Hub `apache/age`；Azure 扩展文档与 2026-04 release notes；NVD 关键词查询。
**未核实 / 保留**：
- selfgraph 的 GitHub star 数与 contributor 字段来自 API，未做重复采样；
- "AGE 慢 42–111×" 来自第三方（且与竞品相关）评测，不当作定论；
- 没有找到中立的一手 AGE 2–4 跳基准；
- pg-agent 侧 `mgraph` 的 p95 一跳 JOIN 实测数据本次未跑，因此"一跳 JOIN 够不够"仍按计划口径视为未验证 —— 但这不影响结论，因为 selfgraph 根本不用变长展开；
- v25 M0 尚未开始，v25 的任何准入判断以 M0 实际 receipt 为准，本文不预填。
