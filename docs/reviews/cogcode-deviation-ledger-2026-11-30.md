# cogcode 偏差台账

日期：2026-11-30
状态：P0/P1 实现收尾。每条偏差都说明影响、当前处置与关闭条件；未关闭项不冒充验收。

| ID | 偏差 | 影响 | 处置 / 关闭条件 |
|---|---|---|---|
| D-COG-01 | 根项目 DuckDB 固定为 1.6.0.dev 本地 wheel，该 wheel 当前不在磁盘；根 `uv run` 无法同步 | 不能用根项目命令跑 cogcode | cogcode 使用独立 `cogcode/pyproject.toml` + venv，DuckDB 2.0.1；关闭：恢复 wheel 或根依赖迁移后再评估 |
| D-COG-02 | 未构建 Linux AMD64 镜像；沙箱是进程级（临时目录、清空环境、超时、输出上限），不是容器 | 不声称容器隔离或 seccomp 边界 | P2 生产化时补镜像、非 root、只读挂载、网络命名空间、硬内存；当前只用 `enable_external_access=false` + 对象 allowlist |
| D-COG-03 | EGM 真实模型未调用；评审使用 `FixtureReviewerFactory` | 只证明协议与独立性守卫，不证明模型评审质量 | 接入真实独立子 Agent 并把 `context_id/model/persona_hash/prompt_hash/input_hash/output_hash` 写入运行记录；缺失时保持 stopped |
| D-COG-04 | `parse_ast_list_table` 只返回行位置，无列/字节；adapter 的字节区间由行首推导 | SD 与 CPython 的字节范围不完全一致 | 对账改用行范围（`AnalysisRunner`）；EvidenceRef 字节范围以 CPython 为准；关闭：改用带列位置的 parse 变体并更新 golden |
| D-COG-05 | gnomon 1.0.2（调查稿写 1.0.1）；分支写要求 `gnomon_c`；SQL-only 下 schema-qualified 读 main | 与蓝图伪代码的“未限定名”不完全一致 | 迁移与 Resolver 使用 `spec.source_files`；测试用 `gnomon_c` preload；SQL-only 不是验收路径；关闭：记录上游版本并复测 SQL-only |
| D-COG-06 | 初始 `review_reports.decision` check 不含 `APPROVE` | 评审通过无法写库 | 增加 `0007_review_conclusion.sql`；`ReviewConclusion` 与 `FindingClass` 分离；APPROVE 仍需人工批准 |
| D-COG-07 | `verification_runs` 的 guard 除约定列外允许一次写入 `exit_code/junit_xml_sha256/stdout_sha256/stderr_sha256/truncated` | 比蓝图允许的可变列多 | 终态后冻结；关闭：把结果写入独立的不可变 result 表再收紧 guard |
| D-COG-08 | `approve_staged_revision` 不 UPDATE revision.status；revision 严格 append-only | 批准由 decision + map 指针/发布记录表达 | 与“修订不可变”一致；文档化；关闭：无需关闭，若需要状态列则改为 append-only approval 表 |
| D-COG-09 | 增加 `FileStatus.SKIPPED`；非 Python 文件在 bundle 中标记 skipped，不参与实体 | 与蓝图“完整文件清单”兼容，但状态集合扩展 | 迁移 0003 已允许 `skipped`；关闭：若上游冻结状态集，则把非 Python 文件单列到 `non_source_files` |
| D-COG-10 | P0-08 未输出独立 JSON Schema 文件；协议用 Python dataclass 校验器 + golden 哈希 | 跨语言消费者不能直接拿 Schema | 当前 Python 首版可接受；关闭：导出 `schemas/*.json` 并用 `jsonschema` 做 golden |
| D-COG-11 | API 层只有 CLI 子集（skeleton/analyze/patch/verify/query），没有完整 Command API/Query API 服务器 | 不声称公共 HTTP/命令面完整 | CLI 与库共享领域对象；关闭：按蓝图 §18.1 补 Command/Query API |
| D-COG-12 | `v24/s13/test_tools.py` 在本次环境因 `v24/s1` pgembed helper 退出（`uv` 元数据失败）而 RED | 不是本次工具改动导致，但无法声明该 gate 绿 | 记录为环境失败；`v24/s13/test_contracts.py` 与 `v24/ui/test_cogcode_tools.py` 已实跑；关闭：修复根 wheel/uv 后重跑 |
| D-COG-13 | `cogcode` 独立 venv 的 gate 用 `uv run --project cogcode`；不是仓库根统一 `uv run python ...` | 与 AGENTS.md 示例命令不同 | 子项目隔离避免污染 v13/v24；关闭：根依赖修复后统一入口 |
| D-COG-14 | 补丁拒绝 C-quoted 路径、空文件 add/delete、rename/copy、mode change、binary、submodule | 部分合法 Git 补丁需改写或拒绝 | 明确 fail closed；关闭：实现 quoted path 解码与 rename 表达后再放行 |
| D-COG-15 | pytest runner 只清空环境变量，不建立网络命名空间 | 测试代码仍可能主动联网 | gate 内测试不联网；关闭：P2 容器/网络隔离 |
| D-COG-16 | `SnapshotStore.freeze` 按 `(project_id,snapshot_hash)` 复用已有 snapshot id | 同一内容/坐标返回旧 id，而不是新随机 id | 符合幂等；审计坐标存 `external`；关闭：无 |
| D-COG-17 | v24 插件 `cogcode_analyze` 固定使用合成 run/snapshot UUID，且明确 `cpython_only` | 输出不能直接写入 PG；状态不假装双提取器 | 工具是只读预览；完整证据走库/CLI；关闭：接入受控 host 查询/命令面 |
| D-COG-18 | Ubuntu/Linux 外的路径大小写、Unicode 规范化未做跨平台 golden | 首版 macOS 开发环境 | 语料含 Unicode/CRLF；关闭：Linux CI 加 golden |
| D-COG-19 | 确定性 V24 会话 gate 使用 `ScriptedUiAdapter`；另有 LiteLLM step-5-preview 真实探针，但探针不是 gate | gate 证明 host/dispatch/pin/journal/恢复；探针只证明一个真实模型在一次固定 prompt 下能调用两个工具 | `test_cogcode_session.py` 47 checks + `litellm_session.py` 两次成功；关闭：扩大真实 prompt/仓库样本并统计失败率 |
| D-COG-20 | `test_cogcode_session.py` 在 `setup_db()` 内部把 helper 的 `uv run python` 替换为 `sys.executable`（根 `uv` 因缺 wheel 失败） | 这是 gate 的环境适配，不改变生产布局 | 已在脚本内 patch；关闭：根依赖修复后删除 patch |
| D-COG-21 | `cogcode` toolset 只含 6 个键（3 个 cogcode + read/read_file/file_search），不是全部 Pi/RP 读取工具 | 为容纳 8 KiB legacy body 上限；10 工具 descriptor 约 10.3 KiB | 需要完整读取面时另设 toolset；关闭：提升 body 上限或压缩 descriptor |
| D-COG-22 | step-5-preview 不返回 DeepSeek 风格的 `reasoning_content`；LiteLLM adapter 在续轮历史中补空字符串 | 只影响 LiteLLM adapter；DeepSeek 的 reasoning 校验不变 | `test_litellm_adapter.py` 覆盖；关闭：上游返回 reasoning 后保留原值 |
| D-COG-23 | `v24/ui/litellm_session.py` 是新增的受控 provider 探针入口，不是默认 UI 路径 | 需要显式 `--real-provider-smoke` 与 StepFun 凭据；已加入 AGENTS 受控入口列表 | 不进入 `test_*.py` 网络路径；关闭：如需长期使用，并入 `v24/ui/real.py` 的 provider 选项 |
| D-COG-24 | 真实探针只跑两次固定 prompt，未做失败率、长历史、并发和真实仓库 | 不能据此声称生产可用或模型质量 | 结论只写“可调用/可返回”；关闭：扩大样本与故障注入 |
| D-COG-25 | 数据工具只移植 `workbench_plugin/duck_data` 的 register/query/list，不含 PG 快照、preview/columns/show_create/drop | 与 session 的 7 工具面不全等；但保留了 PG+DuckDB 分析的核心 | 当前 v24 工具进程不持有 PG 凭据，故不暴露任意 pg_uri；关闭：由 host 注入受控只读快照 URI 再补 PG ingress |
| D-COG-26 | 数据工具用 DuckDB 2.0.1（UI venv），但没有加载会话的 infinisql 扩展 | 不支持 `INTO`/`SAVE`/`SHOW VIEWS` 语法；使用标准 DuckDB SELECT | 与当前 `cogcode` 的“不依赖自定义扩展”一致；关闭：把扩展作为独立 bundle 签名加载 |
| D-COG-27 | `cogcode_data` 是独立 toolset，不并入 `cogcode` code toolset | 两套工具各 6 键、各约 6.3–6.5 KiB，无法在 8 KiB body 内合并 | 这是“并列”而非“同一 body”；关闭：提升 body 上限或做动态工具路由 |
| D-COG-28 | 数据 run 数据库落在 `V24_SPILL_ROOT/cogcode-data`，没有 TTL/清理任务 | 临时文件会累积 | 文件名含 workspace+run_id 摘要，0700；关闭：加 host 侧 sweep |

## 已接受但不阻塞的残余风险

- `DuckDB memory_limit` 只约束缓冲管理器；没有硬 RSS 上限。
- gnomon 的 historical retention/thaw 未在 P1 压测。
- `analysis_runs` 的租约到期扫描是显式调用，不是后台 daemon。
- `AlignmentService.compute` 首次发布时 `impact` 可以为空（没有旧实体差异）；发布仍要求 verification/analysis 坐标与 approval。
- `contract_results` 表已建，但 P1 的切片主要直接使用 structural_checks 与 verification_case_contracts；派生结果闭合视图留给 P2。
