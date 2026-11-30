# v24 Context Plane 设计：Selection / Codemap / Cognition

状态：设计稿；C1 模型/存储、C2 codemap/DuckDB 索引已实施（2026-11-30），后续 C3–C7 待做
日期：2026-11-30
范围：v24 代码工具的上下文构建；为后续数据分析上下文留同构接口
依据：RepoPrompt CE 源码、pgembed 0.3.0rc2（PG 18.4）、DuckDB 2.0.1 + Sitting Duck 插件族、`cogcode` 现有认知/快照/分析/验证/对齐模型

---

## 1. 目标与非目标

### 目标

1. 把“选择、codemap、上下文”做成 **scope 级一等对象**，不是 `read_file` 的隐藏参数。
2. 用 **pgembed/PostgreSQL** 保存认知与项目事实，用 **DuckDB + Sitting Duck 插件族** 构建可丢弃的检索索引。
3. 把代码过程中的 **认知数据**（候选、评审、设计、Skeleton、快照、AST、验证、漂移）纳入上下文构建，而不是只拼文件内容。
4. 保持 v24 的 closed 10-table schema、ABI v2、pin/journal/租约不变量；不把 PG 凭据交给插件进程。
5. 先做 Python，Sitting Duck 负责跨语言结构；未知/未解析保持 `unknown`，不补全。

### 非目标

- 不做 RepoPrompt CE 的完整 UI、26 工具产品面、macOS 卡片/审批系统。
- v1 不做 embedding/向量召回；先 BM25 + 结构图 + 显式选择。
- v1 不做自动 `context_builder` 子 Agent；先把 pack/工具/渲染做对。
- 不把任意数据库连接串暴露给模型；数据分析的 PG 入口必须 host 注入、只读。
- 不复制 CE 的 Swift codemap 引擎；用 `cogcode` 提取器 + Sitting Duck 重建 Python/多语言索引。

---

## 2. 设计原则

| 原则 | 含义 |
|---|---|
| Context is host-owned | `ContextPack` 由 v24 host 创建、校验、导出；模型只通过工具改变 selection |
| Immutable + CAS | pack 不可变，`context_id = sha256(canonical pack)`；`expected_revision` 防丢更新 |
| Explicit > implicit | 工具默认不偷偷读 selection；需要时显式 `use_selection=true` |
| PG authoritative, DuckDB derived | 认知/快照/验证以 PG 为准；DuckDB 索引可删除重建 |
| No DB in plugin | 插件只读写 `V24_CONTEXT_ROOT` 的只读/受控文件；PG 只在 host |
| Fail closed | stale、unknown、越界、符号链接、缺 hash 一律拒绝或标 unknown |
| Token budget first-class | 每个 item 有 token 估算，pack 有预算，渲染有 included/omitted 清单 |
| Cognition is context | 候选/评审/设计/Skeleton/验证/漂移是上下文条目，不是旁注 |

---

## 3. 总体架构

```text
                      ┌──────────────────────────────┐
                      │ v24 AgentRuntime (host)       │
                      │  ContextService               │
                      │  ├─ load cognition from PG    │
                      │  ├─ build/refresh pack        │
                      │  ├─ CAS head                  │
                      │  └─ export V24_CONTEXT_ROOT   │
                      └──────────────┬───────────────┘
                                     │ files + digest
              ┌──────────────────────┴──────────────────────┐
              │                                             │
   ┌──────────▼──────────┐                       ┌──────────▼──────────┐
   │ context plugin       │                       │ code/data tools      │
   │ manage_selection     │                       │ read / file_search   │
   │ get_code_structure   │                       │ cogcode_analyze      │
   │ workspace_context    │                       │ cogcode_data_*       │
   └──────────┬───────────┘                       └──────────┬──────────┘
              │                                              │
              └───────────────┬──────────────────────────────┘
                              │
              ┌───────────────▼────────────────┐
              │ DuckDB 2.0.1 retrieval index    │
              │ sitting_duck / duck_block_utils│
              │ read_lines / markdown / ...    │
              └─────────────────────────────────┘

   PostgreSQL (pgembed 18.4)
     cogcode.* 认知/设计/Skeleton/快照/分析/验证/对齐（权威）
     optional stannum BM25 / pgvector（后续）
```

数据流：

1. `AgentRuntime.create_scope` 后，`ContextService.prepare(scope)` 从 PG 读取当前项目/认知版本；
2. 生成初始 `ContextPack`（空 selection + cognition cards + workspace 摘要）；
3. 导出到 `V24_CONTEXT_ROOT`，包含 `head.json`、`packs/<digest>.json`、`cognition.json`、`codemap.duckdb`（按需）；
4. 模型调用 `manage_selection`/`get_code_structure`/`workspace_context`；
5. 每次 selection 变更生成新 pack/head；模型请求记录 `context_digest`；
6. `workspace_context` 渲染最终 prompt/selection/codemap/tokens；
7. 文件或认知版本变化时，旧 pack 标 `stale`，不静默复用。

---

## 4. 对象模型

### 4.1 Selection

```text
Selection {
  revision: int,
  entries: [SelectionEntry],
  digest: sha256
}
SelectionEntry {
  path: relative POSIX path,
  mode: full | slices | codemap_only,
  ranges: [{start_line, end_line}],   // slices only
  reason: string,
  blob_sha256: string,
  stale: bool
}
```

规则：

- 路径必须是 workspace 内相对 POSIX；拒绝 `..`、绝对路径、反斜线、`.git`、符号链接。
- 同一 path 只能有一条 entry；`mode=full` 与 `slices` 不能并存。
- `codemap_only` 不读正文，只生成签名/结构。
- 文件内容 hash 记录在 entry；渲染前重新校验，变化则 `stale=true`。
- 最大 128 个文件、单文件 1 MiB、总正文 4 MiB；超出 fail closed。

### 4.2 Codemap

```text
Codemap {
  digest, files:[{path, language, blob_sha256, status}],
  symbols:[{symbol_key, kind, qualname, signature, start_line, end_line,
            visibility, body_hash, extractor}],
  edges:[{source, target, kind, confidence, reason}],
  diagnostics:[{code, path, message}],
  unresolved:[...],
  truncated: bool
}
```

- Python：`cogcode.analysis.cpython_extract` + resolver，语义键/签名 hash 与现有 `cogcode_analyze` 一致。
- 其他语言：Sitting Duck `parse_ast`/`ast_to_blocks_from`，标记 `extractor=sitting_duck`，不冒充 CPython。
- `symbol_key` 稳定：Python 用 `module:qualname:kind`；其他语言用 `path#qualname:kind`。
- `edges` 只保留可解释的 import/call/defines 关系；不确定给 `confidence=unknown` 或省略，不猜。
- codemap 是 ContextPack 的派生条目，不直接等于完整 AST。

### 4.3 CognitionCard

```text
CognitionCard {
  card_id, kind, title, status, summary,
  source_revision_id, source_hash, evidence_refs,
  confidence, token_estimate, priority
}
```

kind 枚举：

- `cognition_node`：活跃概念、职责、约束、public_contract；
- `review_finding`：CONTEST/ESCALATE/PROPOSE_FIX/DECLINE 及结论；
- `design_row`：模块、符号、contract、deferred；
- `skeleton_symbol`：签名、trace、unresolved；
- `snapshot`：snapshot hash、文件数、origin；
- `analysis_fact`：实体/边/unknown/diagnostic；
- `verification_failure`：失败/unknown/not_applicable；
- `alignment_drift`：文件/实体/计划漂移与 impact。

规则：

- 只放结构化摘要 + evidence refs，不把原始 prompt/reasoning/密钥放进上下文；
- 同一 revision 的卡片按 `source_hash` 去重；
- `status=fail/unknown` 的卡片优先级高于普通节点；
- 认知卡片必须带 `source_revision_id`；旧 revision 标 stale，不静默替换。

### 4.4 ContextPack

```text
ContextPack {
  context_id, scope_id, revision,
  parent_context_id,
  workspace_root, workspace_digest,
  selection: Selection,
  codemap_digest: string | null,
  cognition_digest: string,
  data_digest: string | null,
  items: [ContextItem],
  token_estimate, token_budget,
  created_at, stale: bool,
  digest: sha256
}
ContextItem {
  item_id, kind: file|slice|codemap|cognition|data,
  path?, symbol_key?, card_id?,
  content_digest, token_estimate, score, reason
}
```

`context_id = content_hash(pack without context_id/digest)`；`digest` 同值。pack 不含原始大文件正文，正文按需从 workspace 读取/校验；需要缓存时单独 content-addressed。

### 4.5 ContextView

```text
ContextView {
  context_id, revision,
  prompt, selection, code, tree, files, tokens,
  included: [item_id], omitted: [{item_id, reason}],
  token_estimate, truncated, stale
}
```

`workspace_context` 的 `include`：`prompt|selection|code|tree|files|tokens|cognition`。默认不返回完整 `files`，只给摘要/hash/行号；`include=files` 才附正文并受 token budget 限制。

---

## 5. 存储

### 5.1 PG（cogcode schema，认知/项目事实权威；context 表为 Phase 2 可选）

v1 不要求把每个 `ContextPack` 写进 PG；v1 的 pack 是 **context root 的内容寻址文件**，PG 负责认知、设计、Skeleton、快照、分析、验证、对齐这些权威事实，以及可选的 BM25 索引。若后续需要跨 session 查询/审计，再落下面四张表（Phase 2）；它们属于 `cogcode` schema，不碰 v24 closed 10-table。

Phase 2 可选表（v1 不建；C6 再决定）：

```sql
cogcode.context_packs(
  context_id uuid primary key,
  scope_id uuid not null,
  revision bigint not null,
  parent_context_id uuid,
  workspace_root text not null,
  workspace_digest bytea not null,
  selection jsonb not null,
  selection_digest bytea not null,
  codemap_digest bytea,
  cognition_digest bytea not null,
  data_digest bytea,
  token_estimate int not null,
  token_budget int not null,
  stale boolean not null default false,
  created_at timestamptz not null default now(),
  unique(scope_id, revision)
);

cogcode.context_heads(
  scope_id uuid primary key,
  context_id uuid not null references cogcode.context_packs(context_id),
  revision bigint not null,
  updated_at timestamptz not null default now()
);

cogcode.context_items(
  context_id uuid not null references cogcode.context_packs(context_id),
  item_id text not null,
  kind text not null,
  path text,
  symbol_key text,
  card_id uuid,
  content_digest bytea not null,
  token_estimate int not null,
  score real not null,
  reason text not null,
  primary key(context_id, item_id)
);

cogcode.codemap_entries(
  codemap_digest bytea not null,
  path text not null,
  symbol_key text not null,
  kind text not null,
  qualname text not null,
  signature text,
  start_line int,
  end_line int,
  body_hash bytea,
  extractor text not null,
  primary key(codemap_digest, path, symbol_key)
);
```

- v1 只使用现有 `cogcode` 认知/设计/Skeleton/快照/分析/验证/对齐表，只读引用，不复制真相。
- `pg_jsonschema` 可选校验导出的认知卡片 JSON；`stannum` 可选 BM25 索引；`pgvector` 后置。
- 若 C6 启用上述表：`context_packs` append-only；`context_heads` CAS 指针；`context_items`/`codemap_entries` 可重建；迁移脚本只创建 `cogcode` schema，v24 `setup_db` 不加载它。
- 不启用时，context pack 的审计依靠 `head.json` + pack digest + model request 的 `context_digest`；不伪造“数据库里有一等对象”。

### 5.2 Context root（v1 权威，host 导出，插件可见）

v1 的 `ContextPack`/`head` 以这个目录为准；PG 只提供认知输入和可选检索索引。

```text
<data_dir>/context/<scope_id>/
  head.json                 # {context_id, revision, digest}
  packs/<digest>.json       # 不可变 ContextPack
  cognition.json            # CognitionCard[] + source hashes
  selection.json            # 当前 Selection（head 的副本）
  codemap.duckdb            # 可丢弃检索索引（按需）
  index-meta.json           # 扩展版本/构建时间/输入 digest
```

- 目录 0700，文件 0600；不写 workspace；不提交 Git。
- `manage_selection` 只改这个 root；`get_code_structure`/`workspace_context` 只读。
- host 在 run start 前校验 `head.json`、pack digest、cognition digest；不匹配 `context_corrupt`。
- 每次 selection 变更写新 pack + 原子替换 head；旧 pack 保留到 GC（默认 7 天/64 个版本）。

### 5.3 DuckDB 检索索引（可丢弃，v1 主检索面）

```text
code_files(path, language, blob_sha256, status)
code_symbols(symbol_key, path, kind, qualname, signature,
             start_line, end_line, body_hash, extractor)
code_edges(source, target, kind, confidence, reason)
code_blocks(path, start_line, end_line, kind, content, token_estimate)
docs(path, kind, title, content, token_estimate)
cognition_cards(card_id, kind, status, title, summary, source_hash, priority)
```

- 索引按 `workspace_digest + codemap config + extension versions` 生成；删除可重建。
- `GET_CODE_STRUCTURE` 可只查 DuckDB；`workspace_context` 仍需从 PG 的 cognition cards 读取（host 导出 JSON）。
- 检索查询只允许只读 SELECT；`enable_external_access=false`，文件内容由 host 以内容字符串注入或 path guard 读取。

---

## 6. 工具面

新增 ABI v2 family `v24.ui.context_tools`，toolset `cogcode_context`（6 键）：

```text
read, read_file, file_search,
manage_selection, get_code_structure, workspace_context
```

这样 descriptor 约 6.5–7 KiB，仍在 8 KiB legacy body 内；不把 context 工具塞进 `cogcode`。

### 6.1 manage_selection

```json
{
  "op": "get|add|remove|set|clear|preview|promote|demote",
  "paths": ["src/a.py"],
  "slices": [{"path": "src/a.py", "ranges": [{"start_line": 10, "end_line": 20}]}],
  "mode": "full|slices|codemap_only",
  "view": "summary|files|content|codemaps",
  "expected_revision": 3,
  "strict": true
}
```

- `get` 返回 selection + revision + token summary。
- `add/remove/set/clear` 修改 selection；`preview` 只计算不提交。
- `promote/demote` 在 full/codemap_only 之间切换。
- `expected_revision` 不匹配返回 `context_conflict`；变更内部用文件锁 + 原子 head。
- 目录递归展开，但遵守 symlink/`.git`/大小限制。
- annotations：exclusive、非 read_only、非 open_world；replay_class `mutating`。
- 返回 `context_id`、`revision`、`selection_digest`、`token_estimate`、`stale`。

### 6.2 get_code_structure

```json
{
  "paths": ["src/a.py"],           // optional; default selection
  "use_selection": true,
  "depth": 1,
  "kinds": ["function", "class"],
  "include_edges": true,
  "max_symbols": 500
}
```

- 默认对 selection 生成；`paths` 显式时取并集。
- 返回 `codemap_digest`、files、symbols、edges、diagnostics、unresolved、truncated。
- Python 用 `cogcode` CPython extractor；其他语言用 Sitting Duck，明确 `extractor`。
- 不返回完整正文；正文由 `read`/`workspace_context` 提供。
- annotations：parallel、read_only。

### 6.3 workspace_context

```json
{
  "include": ["prompt", "selection", "code", "tokens", "cognition"],
  "context_id": "sha256:...",
  "max_tokens": 6000
}
```

- 默认 `include=["prompt","selection","tokens"]`。
- 返回 `context_id`、`revision`、`prompt`、`selection`、`code`、`tokens`、`included/omitted`、`stale`、`truncated`。
- 渲染顺序：system/task 摘要 → cognition cards（fail/unknown 优先）→ selection → codemap → 文件/slices → token 说明。
- `max_tokens` 超预算时按优先级裁剪，`omitted` 解释原因；不静默截断。
- annotations：parallel、read_only。

### 6.4 现有工具接入

- `read`/`read_file`：增加 `use_selection`；路径必须在 selection 内；显式路径仍可用。
- `file_search`：增加 `scope="selection|workspace"`，默认 workspace；selection 内搜索用 `scope=selection`。
- `cogcode_analyze`：`paths` 可省略，默认 selection；返回 `context_digest`。
- `cogcode_patch_check`/`apply_edits`：增加 `expected_selection_digest`；selection 变了就拒绝，避免旧选择上打补丁。
- `cogcode_data_*`：增加 `context_id`/`dataset_digest` 校验（C6）。

---

## 7. 认知上下文构建

### 7.1 数据来源

| 卡片 | 来源 | 关键字段 |
|---|---|---|
| cognition_node | `cogcode.cognition_revisions`/candidate | concept_key, kind, title, responsibility, constraints, evidence, confidence |
| review_finding | `review_reports` | decision/finding class, target, message, evidence |
| design_row | design revision | module, symbol_keys, contract_keys, constraints, deferred |
| skeleton_symbol | skeleton revision | symbol_key, signature, trace, unresolved |
| snapshot | snapshot manifest | snapshot_hash, files, origin |
| analysis_fact | analysis bundle | entities, edges, status, diagnostics |
| verification_failure | verification bundle | case, contract, status, failure code |
| alignment_drift | alignment plan | drift kind, file/entity, impact, required_contracts |

### 7.2 选择与排序

初始 pack：

1. 当前 run 的 user instruction / task goal 与 cognition concepts 的 BM25 匹配；
2. 未决 review finding、unresolved decision、verification fail/unknown、alignment drift；
3. selection 文件的 skeleton symbols + analysis entities；
4. 1-hop 认知关系/调用边邻居；
5. 历史/文档/ADR（预算允许）。

评分（可解释，不合成黑盒）：

```text
priority = status_weight
         + explicit_weight
         + structural_proximity
         + bm25_score
         + recency
```

- `status_weight`：fail/unknown > contest/escalate > active > historical；
- `explicit_weight`：selection 直接命中的文件/符号最高；
- `structural_proximity`：imports/calls/tests 1-hop，不无限扩散；
- `bm25_score`：PG `stannum`/`psql_bm25s`（v1 用 `stannum` 或 `pg_trgm` 回退）；
- `recency`：同分时新 revision 优先；
- 所有卡片保留 `reason`，`workspace_context.omitted` 解释为什么没进。

### 7.3 隐私与去重

- 不包含 prompt、reasoning、API key、PG DSN、文件正文中的 secret；secret 扫描在 host。
- 同一 `source_hash` 只保留最高优先级卡片；同一文件只保留最新 blob hash。
- 认知卡片正文 ≤ 2 KiB/条；超长截断并标记 `truncated`。
- `unknown`/`unresolved` 必须显示，不能为了“干净上下文”隐藏。

---

## 8. DuckDB / Sitting Duck 方案

### 8.1 版本与插件（实测）

DuckDB 2.0.1 + 社区扩展（2026-11-30 实测）：

| 插件 | 版本 | 用途 | v1 |
|---|---|---|---|
| sitting_duck | 1.19.0 | `parse_ast`/`read_ast`、AST 表、ast_* 宏、跨语言 | 是 |
| duck_block_utils | 4.1.0 | `ast_to_blocks_from` → `duck_blocks_validate` → `duck_blocks_to_text` | 是 |
| read_lines | 0.4.3 | 行范围读取/切片 | 是 |
| markdown | 1.10.0 | Markdown 文档块 | 是 |
| duck_tails | 1.9.0 | git 历史/差异上下文 | 评估 |
| duck_hunt | 1.14.0 | 测试/CI 日志解析 | 评估 |
| webbed | 2.16.1 | HTML/XML/XPath | 评估 |
| duckdb_mcp | 2.4.0 | DuckDB MCP 服务 | v1 不用；暴露面过大 |

- 全部 `INSTALL ... FROM community`、签名加载、版本/SHA pin；运行时不联网。
- 扩展只装在专用 context worker/venv；不把根项目 DuckDB 1.6.0.dev 与 2.0.1 混用。
- 统一管线：
  ```sql
  parse_ast($content, $lang, peek := 'full')
  -> ast_to_blocks_from(...)
  -> duck_blocks_validate(...)
  -> duck_blocks_to_text(...)
  ```
  需要文件时先用 host 读取内容（值）或 `read_lines` 的 path guard；sealed 查询 `enable_external_access=false`。

### 8.2 索引构建

1. host 取 selection + workspace 文件 hash；
2. Python 用 `cogcode` extractor；其他语言用 Sitting Duck；
3. `duck_block_utils` 把 AST 转 blocks/text，按 token 预算切片；
4. 写入 `codemap.duckdb`（只读连接 + 外部访问关闭）；
5. `index-meta.json` 记录 DuckDB/扩展版本、输入 digest、构建时间；
6. 任一版本/输入变化 → 新索引，不原地改。

### 8.3 检索

- 结构查询：symbols/edges/definitions/call graph（SQL）。
- 文本查询：BM25/`pg_trgm`/DuckDB FTS；v1 以 PG `stannum` 为主，DuckDB 负责结构。
- 语义检索后置：`pgvector`/VectorChord 需要 embedding provider，先不做。
- 图查询可用 PG 递归 CTE；AGE 后置，避免多一套查询语言。

---

## 9. pgembed / PostgreSQL 集成

- PG 18.4 由 pgembed 提供；`cogcode` schema 迁移 `0008` 由 host 显式执行，不进 v24 `setup_db` 的 v24 schema。
- 使用 `pg_jsonschema`（可选）校验 `ContextPack`/`CognitionCard`。
- 使用 `stannum` 或 `psql_bm25s` 建 BM25 索引：
  - `cogcode.context_items(title/summary/body)`；
  - `cogcode.codemap_entries(signature/qualname)`；
  - 中文/英文 tokenizer 需实测；默认 unicode，中文用 `jieba`。
- `pgvector`/VectorChord 后置；不把 embedding 作为 v1 阻塞项。
- `gnomon` 可用于 context revision/time travel，但 v1 用 `context_packs` append-only + `context_heads`；gnomon 作为评估项。
- 角色/权限：context 表只授予 service role；插件无 PG 凭据；host 用 service DSN。
- 迁移失败/扩展缺失 → 明确 `context_store_unavailable`，不静默降级到无认知上下文。

---

## 10. v24 host 集成

### 10.1 ContextService

```text
v24/ui/context.py
  ContextService(env, db)
    prepare(scope) -> ContextPack       # 读 PG 认知，建 root/head
    load(scope) -> ContextPack | None   # 校验 head/pack/digest
    export_cognition(scope) -> CognitionCard[]
    build_index(scope, selection) -> IndexMeta
    validate(scope) -> ContextPack      # host 侧校验，不解释 SQL
```

- v1 的 mutation 由 **context plugin**（`manage_selection`）在 context root 内原子完成；host 不把 selection 写进 V24 DB。
- 每个 scope 一个 head；同一 scope 的 mutation 串行（文件锁 + CAS）；host 在 run start 前 `load/validate`。
- `prepare` 在 `create_scope` 后调用；`install_tools` 前完成。
- `context_digest` 写入 `start_run` payload；host 的 DB 事务只用于短读，外部 IO 前关闭。
- 插件环境增加 `V24_CONTEXT_ROOT`（catalog allowlist）。
- `HostWorker` 的 `tool_handler` 不需要改：context 工具仍是 plugin；handler 只读写 context root。
- 崩溃/租约恢复：context root 是文件，pack/head 原子替换；恢复后重新读取 head，若 pack/digest 不匹配 `context_corrupt`。
- 若后续把 context 表落 PG：ContextService 增加 `persist/load_from_db`，插件仍只读写 root；不把 PG 凭据下放。

### 10.2 为什么不把 context 放进 v24 closed schema

- v24 10-table 是 M4 的刻意冻结；context 是 scope 级会话状态，不是 effect/pin 的领域行。
- 先放 `cogcode` schema + context root；需要跨 session SQL 查询时再把 `context_packs/heads` 落 PG。
- 这样不破坏现有 `test_ui_gate` closed-schema 断言，也不把上下文塞进 `slots`/`pins` 的语义。

### 10.3 run 与审计

- `start_run` 的 model request `input` 增加 `context_digest`；`v24.start` 只校验字符串/shape。
- model call 的 `effect.request.input.context_digest` 落 journal，可追溯“这次 run 用了哪版上下文”。
- context 变更后，下一次 model call 的 input 更新 digest；工具结果返回新 revision。
- 不把 context 内容写进 journal（只写 digest/摘要）。

---

## 11. Harness

### H1 Tool Contract Harness

- 三个 context 工具 + 现有代码/数据工具的 ABI 帧、descriptor、pin、timeout、超限、只读/独占、错误码。
- CAS/并发：两个 `manage_selection` 同 revision，只有一个成功。
- 路径：`..`/绝对/符号链接/`.git`/超大/超多。
- stale：文件变化后 codemap/view 标 stale。

### H2 Context Harness

- 固定小型 Python repo + 文档 + cognition fixtures；
- 同一任务下对比 selection only / +codemap / +cognition / +BM25 的 token 与关键项覆盖；
- 宽表/大文件/多语言（Sitting Duck）样例；
- 断言 `omitted` 原因可见，不是静默丢。

### H3 Run Harness

- `AgentRuntime` + 真实 PG + 脚本化 provider：
  `manage_selection → get_code_structure → workspace_context → read → final`；
- 验证 pins、journal、dispatch pairs、context_digest、恢复；
- 代码和数据各一套 scenario。

### H4 Task/Eval Harness

- 代码任务：定位/影响/补丁/测试选择；
- 数据任务：schema/profile/查询/图表（后续）；
- golden 结果、false-pass/unknown 统计、token/工具调用/耗时；
- 真实 provider 只做 probe，不作 gate。

---

## 12. 里程碑

| 阶段 | 内容 | Gate |
|---|---|---|
| C0 | 设计冻结、fixtures、扩展版本 pin | 文档评审；版本/函数实测记录 |
| C1 | ContextPack/Selection/Codemap/Card 模型 + content-addressed store + CAS（**已实施**）；PG 认知导出移至 C4 | `tests/unit/test_context.py`（9 checks） |
| C2 | codemap builder：CPython + Sitting Duck/duck_block_utils（**已实施**） | `tests/unit/test_context_codemap.py`（14 checks） |
| C3 | 三个 context 工具 + toolset + catalog（**已实施**） | `tests/unit/test_context.py`、`v24/ui/test_context_tools.py`（52 checks）、`test_cogcode_session.py` context branch（101 checks） |
| C4 | cognition cards + 排序/预算 + 渲染（**已实施**） | `tests/unit/test_context_cognition.py`（5 checks）；`test_context_tools.py` cognition_render |
| C5 | 代码工具接入（`cogcode_analyze` 默认 selection；patch `expected_selection_digest`）（**已实施**） | `v24/ui/test_cogcode_tools.py` 50 checks |
| C6 | 数据 context（schema cards/sample/dataset digest）（**已实施**） | `test_cogcode_data_tools.py` 60 checks；`test_context_tools.py` data_render 62 checks |
| C7 | 真实 provider probe + 文档/偏差台账（**已实施**） | 两次 `--toolset cogcode_context` 真实会话（非 gate） |

C1 实施记录（2026-11-30）：

- 新增 `cogcode/src/cogcode/context/{model,store,__init__}.py`；
- `Selection/Codemap/ContextPack/CognitionCard` 全部 canonical hash；pack `context_id` 为内容摘要；
- store 以 `<root>/<scope>/packs/<digest>.json` + `head.json` 原子提交，`flock` + `expected_revision` CAS；
- 路径/符号链接/重叠 slice/重复 item/篡改 head/pack 全部 fail closed；
- `tests/unit/test_context.py` 9 checks，加入 `run_checks.py`；全套 25 gates 通过。
- C2 新增 `cogcode/src/cogcode/context/codemap.py`：CPython 精确符号 + Sitting Duck 其他语言 + `duck_block_utils` 渲染；`codemap.duckdb` 含 `code_files/code_symbols/code_edges/code_blocks`；`open_index` 只读且关闭外部访问；`test_context_codemap.py` 14 checks；全套 26 gates 通过。
- C3 新增 `v24/ui/plugins/context_tools.py`：`manage_selection`/`get_code_structure`/`workspace_context`，toolset `cogcode_context` 6 键；context root 文件 CAS、stale、路径守卫；`test_context_tools.py` 52 checks；`test_cogcode_session.py` 新增 context session（pins=6、3 tools、7 effects），总 101 checks。
- C4 新增 `cogcode/src/cogcode/context/cognition.py`：从 `cogcode` schema 读取 cognition/design/skeleton/snapshot/analysis/verification/alignment，生成带 source_revision/source_hash 的卡片；`rank_cards` 按 status/path/query/token budget 选择；`workspace_context` 已使用该排序（58 checks）。PG 集成测试 `test_context_cognition.py` 5 checks；全套 27 gates 通过。
- C5 `cogcode_analyze` 的 `paths` 可省略并默认 context selection；返回 `context_digest`；`cogcode_patch_check` 支持 `expected_selection_digest`，旧选择在打补丁前拒绝。`test_cogcode_tools.py` 50 checks。
- C7 真实 `step-5-preview` 上下文会话两次成功：6 pins、4 provider calls、3 tools、7 effects；`manage_selection` revision=2、`get_code_structure` 1 symbol、`workspace_context` context_id/ token 非空、final=`done`。初始空选择的 `expected_revision=0` 与显式 paths 均已修正。

C6 未做：数据上下文（dataset schema/sample/dataset digest）需要 host 注入只读数据集坐标；当前 `cogcode_data` 仍只有 register/query/list，不接 context selection。

完成标准：

- `cogcode` 24 gates + v24 现有 gate 不回归；
- context 工具 6 键、descriptor ≤ 8 KiB；
- context pack digest 可复现；stale/CAS/路径/超限全部 fail closed；
- 真实 provider 能完成“选择 → codemap → 渲染 → 读取 → 修改”闭环；
- 认知卡片至少覆盖 candidate/review/design/skeleton/verification 五类。

---

## 13. 风险与偏差

| 风险 | 处置 |
|---|---|
| DuckDB 版本/ABI 墙（根 1.6.0.dev vs 2.0.1） | 专用 context worker/venv；pin 2.0.1；不让根 venv 混用 |
| 扩展供应链 | 签名社区安装 + 版本/SHA pin；运行时不联网 |
| Sitting Duck 文档漂移（列数/语言） | gate 以 `duckdb_functions()`/实测 schema 为准 |
| codemap 跨语言不一致 | Python 用 cogcode，其他语言标 extractor；不合并字节/列假设 |
| token 估算不准 | 保守 bytes/4 + margin；超预算显式 omitted |
| context 与 workspace/cognition 不一致 | blob hash/revision hash；stale fail closed |
| 插件无 PG 凭据 | PG 只在 host；插件读 context root |
| closed schema 变更 | 不加 v24 表；context 在 cogcode schema/root |
| 认知数据含敏感内容 | 只导出结构化摘要/evidence refs；secret scan |
| v1 无 embedding | BM25 + 结构图；向量后置 |

---

## 14. 待决问题

1. `stannum` vs `psql_bm25s` 的最终选择（v1 先用 `stannum`，中文 tokenizer 需实测）。
2. Context root 的 GC 策略（7 天/64 版本）是否够。
3. `cogcode_context` 工具集是否要包含 `context_builder`（自动发现子 Agent）还是先只做三个原语。
4. 跨语言 codemap 的 symbol_key 规范是否需要独立命名空间。
5. 是否把 `context_packs` 迁移到 v24 schema（当前结论：不；v1 文件，Phase 2 可选 `cogcode` 表）。
6. v1 是否坚持 plugin 文件 CAS，还是把 `manage_selection` 提升为 host-native 工具（当前结论：plugin，保持 ABI 统一）。

---

## 15. 参考

- RepoPrompt CE:
  - `Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPSelectionToolProvider.swift`
  - `Sources/RepoPrompt/Infrastructure/MCP/WindowTools/MCPContextBuilderToolProvider.swift`
  - `Sources/RepoPromptDomainRuntime/MCPDomainToolCatalog.swift`
  - `Sources/RepoPromptDomainRuntime/MCPDomainToolExecutionWatchdog.swift`
  - `Sources/RepoPromptWorkspaceContext/TokenAccounting/*`
  - `Sources/RepoPromptCodeMapCore/*`
- pgembed:
  - `README.md`（PG 18.4；pgvector/VectorChord/stannum/psql_bm25s/age/pg_jsonschema/gnomon）
- DuckDB/Sitting Duck:
  - `docs/plans/v6.1-code-file-workbench-plan-2026-09-17.md`
  - `docs/designs/v13-tool-ports.md`
  - 2026-11-30 实测：sitting_duck 1.19.0、duck_block_utils 4.1.0、read_lines 0.4.3、markdown 1.10.0、duck_tails 1.9.0、duck_hunt 1.14.0、webbed 2.16.1、duckdb_mcp 2.4.0（DuckDB 2.0.1）
- cogcode:
  - `cogcode/src/cogcode/cognition/models.py`
  - `cogcode/src/cogcode/compiler/skeleton.py`
  - `cogcode/src/cogcode/snapshot/model.py`
  - `cogcode/src/cogcode/analysis/*`
  - `cogcode/src/cogcode/verification/*`
  - `cogcode/src/cogcode/alignment/*`
