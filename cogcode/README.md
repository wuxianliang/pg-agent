# cogcode — 认知 → Skeleton → 代码 → AST

本目录是 `认知到Skeleton到代码到AST_可直接开发的实现蓝图.md` 的 P0/P1 实现。它把模型提出的语义候选变成**可校验、可复现、可查询**的机器状态：

```text
CognitionCandidate → DesignCandidate → SkeletonIR/.pyi
→ CodeChangeSet（unified diff）→ SnapshotManifest
→ AnalysisResultBundle → VerificationResultBundle → AlignmentPlan → aligned
```

`PostgreSQL` 是权威存储，`DuckDB + Sitting Duck` 是可删除重建的分析工作区，`.pyi` 是 SkeletonIR 的结构投影，模型不直接写库、不改快照、不执行测试命令。

## 快速开始

`cogcode` 是独立子项目；根目录的 `uv run` 依赖一个当前磁盘上不存在的 DuckDB 1.6.0 dev wheel，因此不要用根项目同步本包。使用子项目 venv：

```bash
cd cogcode
uv sync
uv run python run_checks.py          # 全部 gate；退出码 0 = 全过
uv run python tests/unit/test_context.py
uv run python tests/unit/test_context_codemap.py
uv run python tests/unit/test_context_cognition.py
# v24 UI:
v24/ui/.venv/bin/python v24/ui/test_context_tools.py
v24/ui/.venv/bin/python v24/ui/test_cogcode_session.py
uv run python tests/slices/test_slice_g.py
```

`run_checks.py` 的每个条目都是独立脚本；单跑一个 gate 也是同样的命令。

## 目录

| 路径 | 职责 |
|---|---|
| `domain/` | canonical JSON、内容哈希、稳定 ID、错误码、四态、证据引用、信封 |
| `cognition/` | FRAS 候选、Managed Scope、独立评审、人工批准、Overview、PG 投影 |
| `egm/` | Elephant/Goldfish Port、独立上下文守卫、确定性 fixture |
| `compiler/` | 认知→设计覆盖矩阵、设计→SkeletonIR |
| `skeleton/` | IR、签名/函数体规范化、`.pyi` 渲染与回读、四态比较 |
| `snapshot/` | gnomon branch/as-of Resolver、不可变清单、Blob 存储、物化 |
| `analysis/` | Sitting Duck 原始树、CPython 实体、对账、import/call resolver、Bundle、Result Writer |
| `codegen/` | 严格 unified diff、preimage/postimage、写范围、隔离工作区应用 |
| `verification/` | 固定 pytest runner、JUnit 映射、契约证据、Verification Writer |
| `alignment/` | 三级漂移、强关系 BFS、AlignmentPlan、CAS 发布 |
| `context/` | （C1–C3）Selection/Codemap/CognitionCard/ContextPack、canonical hash、content-addressed CAS store；CPython + Sitting Duck codemap、DuckDB 检索索引；v24 `cogcode_context` 工具 |
| `workspace/` | DuckDB `analyzed_ready` DDL、视图/表宏、内容校验和、原子构建 |
| `gateway/` | 单条只读 SQL、对象 allowlist、行/字节上限、审计回执 |
| `storage/` | PG 连接/事务/幂等命令、不可变修订、迁移 runner |
| `api/` | CLI（skeleton/analyze/patch/verify/query） |

## 迁移

`migrations/0001`–`0007` 覆盖身份/认知、设计/Skeleton、快照/分析、验证/对齐/审计、gnomon 源表、AlignmentPlan 完整载荷、评审结论 `APPROVE`。应用启动**不**自动迁移；测试与运维显式调用：

```python
from cogcode.storage.db import connect
from cogcode.storage.migrations import load_migrations
conn = connect(dsn)
load_migrations(conn)
```

`gnomon` + `gnomon_c` 必须在迁移前启用；`spec.source_files` 由 `gnomon.track` 跟踪。生产读取要求 `gnomon_c`（schema-qualified 名称才会路由到分支），SQL-only 回退读 main，不是验收路径。

## 测试与验收

仓库根：

```bash
uv run --project cogcode python cogcode/run_checks.py
python3 v24/ui/test_cogcode_tools.py
v24/ui/.venv/bin/python v24/ui/test_cogcode_session.py
./.venv/bin/python v24/s13/test_contracts.py
```

P0/P1 证据与偏差见：

- `docs/reviews/cogcode-conformance-matrix-2026-11-30.md`
- `docs/reviews/cogcode-deviation-ledger-2026-11-30.md`
- `docs/reviews/cogcode-threat-model-2026-11-30.md`

## v24 agent 工具

`v24/ui/plugins/cogcode_tools.py` 是一个 ABI v2 单文件插件，toolset `cogcode`：

| 工具 | 作用 |
|---|---|
| `cogcode_skeleton` | 校验 SkeletonIR；渲染 `.pyi`；返回四态 round-trip |
| `cogcode_analyze` | 对工作区 `.py` 做 CPython 事实包（明确 `cpython_only`，不声称双提取器） |
| `cogcode_patch_check` | 严格解析补丁、校验 preimage/写范围，在临时树应用并返回哈希；**不写工作区** |

三个工具都只读、无网络、无 PG 凭据、无 DuckDB 依赖；完整双提取器与测试证据仍走 `cogcode` 库/CLI。

`cogcode` toolset 的完整键集是 6 个：`cogcode_skeleton`、`cogcode_analyze`、`cogcode_patch_check`、`read`、`read_file`、`file_search`。这是为了在 8 KiB legacy body 上限内保留实际可用的读取面；需要更多 Pi/RP 读取工具时另开 toolset，而不是把 10–11 个工具塞进同一个 body。

### 真实 AgentRuntime 会话证据

`v24/ui/test_cogcode_session.py` 不是直接 spawn 插件，而是：

1. 用 `setup_db()` 建真实 PostgreSQL v24 环境；
2. `AgentRuntime` 安装 `cogcode` family，`start_run` 产生 6 个 pin；
3. 脚本化 provider 发出 `cogcode_skeleton` / `cogcode_analyze` 两次 tool call；
4. `HostWorker` 真实 claim、`PluginDispatcher` spawn 插件子进程、journal 写 `dispatch_started`/`dispatch_finished`、SQL 结算；
5. 第二个 scope 在 `dispatch_started` 后崩溃，租约到期后恢复为 `unknown`，run `blocked_unknown`，工具不重跑。

实测结果：`[passed] v24 cogcode session; checks=47`（`pins=6; provider_calls=3; effects=5; tools=2`）。

### 并列的数据分析工具 `cogcode_data`

[v24/ui/plugins/cogcode_data_tools.py](v24/ui/plugins/cogcode_data_tools.py) 是从会话 `session-2b4aba59-976b-4109-ac80-40f5d45406e6` 的 `workbench_plugin` `duck_data` 处理器移植的 ABI v2 family，和代码工具并列：

| 工具 | 作用 |
|---|---|
| `cogcode_data_register` | 从 `range(...)` 或工作区 CSV/Parquet/JSON 建 run-scoped DuckDB 表 |
| `cogcode_data_query` | 单条只读 SELECT；可用 `view` 把结果固化为 `wb.<view>` 供后续链式查询 |
| `cogcode_data_list` | 列出 run 的 `main`/`wb` 表和视图 |

`cogcode_data` toolset 是 6 个键（3 个数据工具 + `read`/`read_file`/`file_search`），和 `cogcode` 代码 toolset 并列；workspace 只读，run 数据库落在 `V24_SPILL_ROOT/cogcode-data`，查询连接 `enable_external_access=false`。没有移植 PG 快照入口：当前 v24 工具进程不持有 PG 凭据，任意 `pg_uri` 会把数据库网络面暴露给模型。

```bash
v24/ui/.venv/bin/python v24/ui/test_cogcode_data_tools.py
# [passed] v24 cogcode data tools; checks=53

zsh -ic 'v24/ui/.venv/bin/python v24/ui/litellm_session.py --real-provider-smoke --toolset cogcode_data'
# {"ok":true,"toolset":"cogcode_data","status":"completed","pins":6,
#  "provider_calls":4,"tool_keys":["cogcode_data_register","cogcode_data_query","cogcode_data_list"],
#  "data_register_rows":5,"data_query_rows":[[5]],"data_list_names":["cnt","src"],
#  "tool_effects":3,"effect_count":7,"dispatch_pairs":10,"final_text":"done"}
```

两次真实 step-5-preview 数据会话均成功；`test_cogcode_session.py` 的数据分支用脚本化 provider 覆盖 host dispatch、pins、journal 配对和 DuckDB run 隔离（总 73 checks）。

### 真实 LiteLLM / step-5-preview 探针

用真实 `step-5-preview` 模型（StepFun OpenAI-compatible endpoint，经 LiteLLM）跑同一套 `cogcode` 工具：

```bash
STEPFUN_API_KEY=... STEPFUN_CODING_PLAN_API=... \
  ./.venv/bin/python v24/ui/litellm_session.py --real-provider-smoke
```

两次实测均返回：

```json
{"ok": true, "status": "completed", "final_text": "done", "pins": 6,
 "provider_calls": 3, "tool_keys": ["cogcode_skeleton", "cogcode_analyze"],
 "skeleton_status": "pass", "analysis_mode": "cpython_only",
 "tool_effects": 2, "effect_count": 5, "dispatch_pairs": 8}
```

这是**受控探针，不是 gate**：它证明真实模型能经 host dispatch 调用两个工具并拿到正确结果，不证明真实模型在开放任务上的质量，也不替代确定性切片。`v24/ui/test_litellm_adapter.py` 用 fake completion 覆盖 adapter 的 build/send/interpret，30 checks，不联网。

```bash
V24_UI_MODE=fake V24_UI_TOOLSET=cogcode python -m chainlit run v24/ui/app.py
```

`cogcode` toolset 不改变默认 `read`/`write`/`exec` 的 7/10/11 键集。

## 已实现边界

已通过：canonical/签名、IR/`.pyi`、认知评审/批准、两阶段编译、gnomon 快照、Sitting Duck + CPython 对账、Result Writer、严格补丁、pytest/JUnit、DuckDB 工作区、只读 SQL 网关、漂移/影响/CAS、切片 G 与切片 B。

未在本环境证明：真实模型/EGM 评审质量、Linux AMD64 容器镜像、跨语言 sitting_duck 语法、跨文件动态分派、DuckDB 自定义 grammar。任何未知都保持 `unknown`/`unresolved`，不补全。
