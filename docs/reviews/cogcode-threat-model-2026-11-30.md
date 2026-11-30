# cogcode P0 威胁模型

日期：2026-11-30
范围：`cogcode` P0/P1 的模型候选、补丁、测试、DuckDB/Sitting Duck、gnomon、v24 工具插件。
口径：本文是威胁评审结论；每项控制都必须指向实际 gate 或明确标为未证明。没有“设计上应该安全”这一档。

## 1. 资产与信任边界

| 资产 | 信任边界 | 控制 |
|---|---|---|
| 认知/设计/Skeleton 修订 | 模型只能提出候选；批准只属于 human actor | 候选校验、独立评审、decision record、不可变触发器 |
| 源码快照与 Blob | 只 insert；hash 逐字节计算 | `source_blobs` 去重、`snapshot_files`、`code_snapshots` 触发器等 |
| 补丁与写范围 | 模型不能直接写权威表或原地改快照 | 严格 diff、preimage/postimage、临时树、`git apply` 固定 argv |
| 测试证据 | AST 与行为分离；退出码不是充分条件 | 固定 pytest argv/env、JUnit 用例映射、contract manifest |
| DuckDB 工作区 | 可丢弃；不持有 PG 凭据 | 只读打开、`enable_external_access=false`、对象 allowlist、行/字节上限 |
| Sitting Duck 扩展 | 供应链边界 | 版本 pin、签名加载、专用扩展目录、加载后 lock down |
| v24 工具进程 | 工作区文件边界 | 单文件插件、workspace root、路径 lstat/symlink 拒绝、只读工具 |

## 2. 威胁与控制

| ID | 威胁 | 控制 | 证据 | 残余 |
|---|---|---|---|---|
| T-01 | 模型输出畸形/越权候选 | JSON 形状 + 领域校验：键唯一、边端点、自环、FRAS 证据、Managed Scope、预算 | `test_cognition`（11）、`test_compiler`（10） | 语义正确性仍需独立评审 |
| T-02 | 同上下文自审冒充 Goldfish | `capabilities.independent_context` 与 `context_id != author` 双检；缺失 stopped | `test_cognition` review_flow | fixture 非真实模型（D-COG-03） |
| T-03 | 未经人工批准推进基线 | `ApprovalRequest.actor_kind == human`、report hash、candidate hash、expected base 复验 | `test_cognition` approval、`test_slice_g` | 真实人类决定记录未接入 UI |
| T-04 | 修订被覆盖 | 触发函数拒绝 UPDATE/DELETE/TRUNCATE；发布只改 map 指针 | `test_revision_immutability`（6）、`test_migrations`（28） | 超级用户可绕过（数据库信任边界） |
| T-05 | 补丁路径逃逸/symlink | 严格 POSIX 相对路径、`..`/NUL/反斜线/`.git` 拒绝、逐级 lstat、临时树 | `test_patch`（81） | C-quoted 路径拒绝；不是 OS 级沙箱 |
| T-06 | 补丁越写范围 | `write_scope` 与 `expected_files` 双重校验；sensitive paths 需 approval id | `test_patch` | 目录/glob 语义是本地约定 |
| T-07 | preimage 变化被覆盖 | `SOURCE_PREIMAGE_MISMATCH` stopped；不生成部分成功快照 | `test_patch` | 无 |
| T-08 | 测试未跑却判通过 | 退出码 5 -> `no_tests`；JUnit 用例/manifest/contract 闭合 | `test_verification`（11） | runner 只清环境，无网络命名空间（T-13） |
| T-09 | AST 存在性冒充功能正确 | 结构/行为四态分离；`overall_status` 只有双 pass 才 pass | `test_skeleton`（22）、`test_verification` | 行为契约表达力有限 |
| T-10 | SQL 注入/多语句/ATTACH/扩展 | 单条 SELECT、AST 校验、对象 allowlist、拒绝外部函数/系统 schema、只读连接 | `test_workspace_gateway`（4） | 解析器与执行器同源 DuckDB；不是容器 |
| T-11 | DuckDB 内存/结果耗尽 | `max_rows`/`max_result_bytes`/`max_sql_bytes`、`memory_limit`、单线程 | `test_workspace_gateway` limits | `memory_limit` 非硬上限 |
| T-12 | 扩展供应链/未签名加载 | DuckDB 2.0.1 + SD v1.19.0 pin、signed LOAD、专用目录、失败 SANDBOX_FAILURE | `test_sitting_duck`（103） | 首次 INSTALL 需网络 |
| T-13 | 测试网络/凭据泄露 | runner 只传 PATH/HOME/LANG/LC_ALL，清空 provider/PG 环境；断言缺失 | `test_verification` env case | 无网络命名空间；测试代码仍可主动连接 |
| T-14 | 日志/错误泄露 prompt、key、SQL 路径 | 稳定错误码、bounded message；不打印 source/prompt/key；SQL 错误不回显 | `test_result_writer`、`test_verification_writer` | 未做全量日志扫描 |
| T-15 | 幂等键重放导致重复发布 | `command_requests` 同键同 hash 返回原响应；不同 hash conflict；plan hash/approval 复验 | `test_idempotency`（4）、`test_alignment`（6） | 响应丢失依赖存储事务 |
| T-16 | CAS 被第三方覆盖 | map advisory lock + `current_revision_id` CAS + plan hash | `test_slice_b` stale CAS | 外部写者仍可绕过应用 |
| T-17 | gnomon 坐标丢失被当成空快照 | `coordinate_text()` 必须非空；SQL 错误 -> `EXTERNAL_COORDINATE_LOST` stopped | `test_gnomon`（4） | 未压测 retention/thaw |
| T-18 | v24 工具越工作区/写文件 | 路径 lstat/symlink、16 文件/1 MiB 上限、只读 handler、无 PG/DuckDB import | `v24/ui/test_cogcode_tools.py`（45） | 插件进程不是容器 |
| T-19 | 插件描述符/参数越界 | 封闭 schema、literal TOOL_SPECS、artifact digest、host 校验 | `test_cogcode_tools` catalog/protocol | 依赖 host ABI 的既有边界 |
| T-20 | 供应链依赖漂移 | 子项目 pin DuckDB 2.0.1、pytest 9.2.0、jsonschema 4.26.0；golden 版本 | `test_sitting_duck` golden | 未生成 SBOM/镜像 digest |

## 3. 未证明或明确不做

- 容器/seccomp/用户命名空间/网络命名空间隔离；当前是进程级控制。
- 真实 provider 与真实独立 Goldfish 模型的安全/质量；gate 不调用 provider。
- 任意 SQL 的完整语义安全；解析器守卫是纵深防御之一，不替代隔离。
- 跨语言（Node/Rust）插件对同一 descriptor 的独立实现；本版只验证 Python 插件。
- DuckDB 自定义 grammar、DuckPGQ、运行时 trace。
- 备份/恢复和灾难场景下的 outbox 消费 exactly-once；P1 只做单库事务和显式 lease。

## 4. 评审结论

P0 的五个“最难返工”假设都在本机实测过：字段是否够 AST（不够，已改为行范围并保留 CPython 字节证据）、gnomon 坐标是否可冻结（可）、DuckDB/Sitting Duck 是否能沙箱运行（可，进程级）、签名规范化是否覆盖 Python 参数（可）、无独立 reviewer 时能否停止（可）。剩余高风险项集中在**隔离强度**（T-05/T-10/T-11/T-13/T-18）和**真实模型评审**（T-02），已登记为 P2 关闭条件，不以文档替代执行证据。
