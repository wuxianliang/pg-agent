# cogcode P0/P1 符合性矩阵

日期：2026-11-30
对象：`cogcode/` 与 `v24/ui/plugins/cogcode_tools.py`
权威：`docs/plans/cogcode-p0-p1-2026-11-30.md`、蓝图原文
口径：只有**实际跑过且退出码 0** 的条目标 PASS；未证明的标 PARTIAL/NOT RUN，不把设计或 fixture 当作运行证据。

## 1. P0 技术尖刺

| 任务 | 状态 | 证据 | 限制 |
|---|---|---|---|
| P0-01 工具链矩阵 | PARTIAL | Python 3.12.11；PostgreSQL 18.4；gnomon 1.0.2；DuckDB 2.0.1；Sitting Duck v1.19.0；pytest 9.2.0（`test_sitting_duck.py` probe 行） | macOS arm64；未构建 Linux AMD64 镜像 |
| P0-02 Sitting Duck 批处理 | PASS | `tests/integration/test_sitting_duck.py`（103 checks）；golden `tests/golden/sitting_duck_schema.json` | `parse_ast_list_table` 只有行号，无列/字节；字节区间由行首推导 |
| P0-03 CPython 签名尖刺 | PASS | `tests/unit/test_signature.py`（9）、`tests/unit/test_skeleton.py`（22） | 仅 Python 3.12 |
| P0-04 gnomon 坐标 | PASS | `tests/integration/test_gnomon.py`（4）：branch、as-of、坐标丢失、base64 失败 | 分支路由要求 `gnomon_c`；SQL-only 下 schema-qualified 读 main |
| P0-05 DuckDB 沙箱 | PARTIAL | `tests/integration/test_workspace_gateway.py`（4）：只读打开、`enable_external_access=false`、对象 allowlist、行/字节上限 | 进程级限制，不是容器/seccomp；`memory_limit` 非硬上限 |
| P0-06 补丁执行器 | PASS | `tests/unit/test_patch.py`（81）：preimage/postimage、路径、symlink、binary、mode、sensitive、env | C-quoted 路径拒绝；renames 需 delete+add |
| P0-07 EGM 独立性 | PARTIAL | `tests/unit/test_cognition.py`（11）：无独立上下文 -> stopped；同上下文 -> stopped；hash/persona 校验 | fixture 不是真实独立模型；未调用真实 provider |
| P0-08 协议 Schema | PARTIAL | 领域 dataclass 校验器 + golden 哈希测试；`test_compiler`/`test_cognition` | 未输出机器可读 JSON Schema 文件；协议由 Python 校验器冻结 |
| P0-09 威胁模型 | PASS（文档） | `docs/reviews/cogcode-threat-model-2026-11-30.md` | 文档结论不是执行证据 |

## 2. P1 确定性地基

| 任务 | 状态 | 证据 |
|---|---|---|
| P1-01 Domain | PASS | `test_canonical` 9、`test_signature` 9、`test_alignment` 6 |
| P1-02 PostgreSQL 迁移/事务 | PASS | `test_migrations` 28、`test_idempotency` 4、`test_revision_immutability` 6 |
| P1-03 Cognition Service | PARTIAL | `test_cognition` 11、`test_slice_g`；Proposal/approval/Overview 已实现；真实 EGM 未调用 |
| P1-04 两阶段编译器 | PASS | `test_compiler` 10、`test_slice_g` |
| P1-05 Skeleton 引擎 | PASS | `test_skeleton` 22、`test_slice_g` round-trip |
| P1-06 Snapshot Service | PASS | `test_gnomon` 4、`test_snapshot_store` 2、`test_slice_b` |
| P1-07 AST 基础分析 | PASS | `test_cpython_extract` 39、`test_resolver` 25、`test_bundle` 26、`test_sitting_duck` 103、`test_analysis_service` 8 |
| P1-08 Result Writer | PASS | `test_result_writer` 9：完整包/计数/快照覆盖/幂等/迟到租约 |
| P1-09 Patch Service | PASS | `test_patch` 81、`test_slice_g` 实际应用 |
| P1-10 Verification Runner | PASS | `test_verification` 11、`test_verification_writer` 1 |
| P1-11 Workspace Query | PASS | `test_workspace_gateway` 4：trace/overview/allowlist/limits |
| P1-12 Alignment 基础 | PASS | `test_alignment` 6、`test_slice_b` CAS 冲突与重定基 |
| P1-13 切片 G | PASS | `tests/slices/test_slice_g.py`：11 步、approve/analysis/verify/publish/optional-now fail |
| 切片 B | PASS | `tests/slices/test_slice_b.py`：origin/事实/反向候选/同 Blob 新坐标/漂移/CAS |

## 3. 门禁命令与结果

从仓库根执行：

```bash
uv run --project cogcode python cogcode/run_checks.py
```

2026-11-30 实际结果：`[passed] cogcode gates; total=24`。

| Gate | Checks（脚本报告） |
|---|---|
| `tests/unit/test_canonical.py` | 9 |
| `tests/unit/test_signature.py` | 9 |
| `tests/unit/test_skeleton.py` | 22 |
| `tests/unit/test_cognition.py` | 11 |
| `tests/unit/test_compiler.py` | 10 |
| `tests/unit/test_snapshot_model.py` | 10 |
| `tests/unit/test_patch.py` | 81 |
| `tests/unit/test_verification.py` | 11 |
| `tests/unit/test_alignment.py` | 6 |
| `tests/unit/test_cpython_extract.py` | 39 |
| `tests/unit/test_resolver.py` | 25 |
| `tests/unit/test_bundle.py` | 26 |
| `tests/integration/test_workspace_gateway.py` | 4 |
| `tests/integration/test_sitting_duck.py` | 103 |
| `tests/integration/test_migrations.py` | 28 |
| `tests/integration/test_idempotency.py` | 4 |
| `tests/fault/test_revision_immutability.py` | 6 |
| `tests/integration/test_gnomon.py` | 4 |
| `tests/integration/test_snapshot_store.py` | 2 |
| `tests/integration/test_analysis_service.py` | 8 |
| `tests/integration/test_result_writer.py` | 9 |
| `tests/integration/test_verification_writer.py` | 1 |
| `tests/slices/test_slice_g.py` | 1 case（内部 20+ 断言） |
| `tests/slices/test_slice_b.py` | 3 cases（内部 20+ 断言） |

v24 集成：

```bash
python3 v24/ui/test_cogcode_tools.py
# [passed] v24 cogcode tools; checks=45
v24/ui/.venv/bin/python v24/ui/test_cogcode_session.py
# [passed] v24 cogcode session; checks=47
./.venv/bin/python v24/s13/test_contracts.py
# [passed] W1 contract inventory; suites=10; cases=71; ...

./.venv/bin/python v24/ui/test_litellm_adapter.py
# [passed] v24 LiteLLM adapter; checks=30
v24/ui/.venv/bin/python v24/ui/test_cogcode_data_tools.py
# [passed] v24 cogcode data tools; checks=53
v24/ui/.venv/bin/python v24/ui/test_cogcode_session.py
# [passed] v24 cogcode session; checks=73
```

真实会话 gate 使用 `AgentRuntime` + PostgreSQL + `HostWorker` + `PluginDispatcher`，脚本化 provider 实际调用 `cogcode_skeleton` 与 `cogcode_analyze`。它验证：

- run pins 恰好 6 个键（3 个 cogcode + read/read_file/file_search）；
- 3 次 provider 调用的 `tools` 投影与 pin 集合逐键一致；
- 2 个 tool effect 均为 `succeeded`，journal 有配对的 `dispatch_started`/`dispatch_finished`；
- 崩溃窗口（`dispatch_started` 之后）租约到期后恢复为 `unknown`，run 为 `blocked_unknown`，工具不重跑；
- journal 磁盘记录与内存记录一致，事件词汇属于封闭集合。

## 4. 未纳入 PASS 的项

- 真实 EGM 模型评审质量、真实 provider 调用（受 AGENTS.md 限制，不在 gate 内）。
- Linux AMD64 固定镜像、容器隔离、seccomp、无网络命名空间。
- 旧项目完整 P2：跨文件方法动态分派、完整 import resolver 边界、运行时 trace、属性图查询。
- P0-08 JSON Schema 的独立分发文件；当前协议以 Python 校验器和 golden 为准。
- 根项目 `uv run` 因缺失 DuckDB 1.6.0.dev wheel 失败；cogcode 用独立子项目 venv，不改根依赖。
- `v24/s13/test_tools.py` 在本次环境因 `v24/s1` pgembed helper 退出而失败（与本次改动无关，记录为环境失败）。
