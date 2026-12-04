# v26-Z1b — 核心 schema 合同 harness

日期：2026-12-04 · 计划：`docs/plans/v26-z1b-core-schema-contract-plan-2026-12-03.md` · 签章：`v0-draft`

本目录只承载 Z1b 的校验 harness。合同工件在 `v26/contracts/schema/`；本 plan 不交付业务逻辑、触发器、函数、RLS/GRANT 实施或生产迁移框架。

## 交付物

| 路径 | 作用 |
|---|---|
| `v26/contracts/schema/0001_pgagent_wasm_catalog.sql` | pgagent_wasm 核心五表 + receipt query-log 子表纯 DDL |
| `v26/contracts/schema/logical-schemas-v0.md` | catalog 字段独立权威清单、budget/capability/typed_error/envelope 逻辑形状、receipt 写入权责合同、query-log 裁决 |
| `v26/z1b/run_checks.py` | scratch PostgreSQL 安装、机读形状比对、信任链/receipt/枚举负例 gate |
| `v26/z1b/README.md` | 本说明 |

## 正式 gate

从仓库根运行：

```bash
uv run python v26/z1b/run_checks.py
```

退出码 0 且 stdout 末行 `RESULT PASS` 为通过。harness 只读取 `v26/toolchain-lock.toml` 的 `[postgresql].bin_dir`，当前即 `../pgembed/src/pgembed/pginstall/bin`，并核对 lockfile 记录的 `postgres/psql/pg_config` 18.4 版本输出；它不使用 PATH 中的系统客户端或 libpq 客户端充当服务端。每次运行都会：

1. 在临时目录初始化独立 PostgreSQL scratch cluster（Unix socket、`listen_addresses=''`）；
2. DROP/CREATE 独立测试数据库 `z1b_contract_check`；
3. 连续两次安装同一 DDL，验证裸 SQL 幂等安装 exit 0；
4. 以 `logical-schemas-v0.md` 内机器可读独立字段清单为权威，比对物理表列集、列序、类型、NOT NULL 与主键；
5. 插入一条完整 artifact → build → approval → attestation → receipt → query-log 正例；
6. 逐条执行负例并断言必须失败且失败来自预期约束；
7. 机检 receipt 外键只指向 artifact 信任链，不指向 fiber/episode/pin/inverse 等组合面对象；
8. 机检 typed_error 机器枚举值不含 cancel/fatal/abort 类（正文说明 F5 传播不受影响）；
9. 重算并打印 v0-draft digest 输入全集的复合 SHA-256。

## 负例清单覆盖

| 负例 | 断言方式 |
|---|---|
| attestation 引用不存在的 approval | INSERT 必败于 `artifact_build_attestation_exact_approval_builder_fk` |
| attestation 引用不存在的 build | INSERT 必败于 `artifact_build_attestation_exact_build_fk` |
| build 引用不存在的 artifact | INSERT 必败于 `artifact_build_artifact_fk` |
| approval 引用不存在的 artifact | INSERT 必败于 `artifact_approval_artifact_fk` |
| digest 长度错误 | INSERT 必败于 `artifact_digest_is_sha256_hex` |
| digest 字符集错误 | INSERT 必败于 `artifact_digest_is_sha256_hex` |
| builder 身份与 approval/attestation 绑定不匹配 | INSERT 必败于 `artifact_build_attestation_exact_approval_builder_fk` |
| approval/build artifact 错绑 | INSERT 必败于 `artifact_build_attestation_exact_approval_builder_fk` |
| receipt source digest 与 artifact 坐标错绑 | INSERT 必败于 `step_receipt_exact_artifact_source_fk` |
| receipt cwasm digest 与 build 坐标错绑 | INSERT 必败于 `step_receipt_exact_build_fk` |
| 同 `(execution_id, attempt)` receipt 重复插入 | INSERT 必败于 `step_receipt_pkey` |
| query-log 超过结构性 256 条帽 | INSERT 必败于 `step_receipt_query_log_seq_cap` |

## Z1b 关键裁决摘要

- **query-log**（`D-Z1b-QUERYLOG-01`）：采用 `step_receipt_query_log` 子表，不采用内联 jsonb；每条 receipt 结构性强帽 256 行。子表只存 hash 与计量，不存查询结果 payload，因此不能透传 output payload；固定宽度元数据构成至多 256 行的有界审计侧信道。host/query import 必须在发起第 257 次查询前以 `capacity_denied` fail-closed，DDL CHECK 只是最后防线；该帽独立于运行时 output/serialization/host SQL 帽，也不替代它们。
- **receipt 写入**：pg_cordis host/pump 发起；v0-draft 执行形态为受控直接 INSERT，不创建写入函数。逻辑角色 `pgagent_wasm_receipt_writer` 与 `execute_step` 直调/装载管理角色 `pgagent_wasm_loader` **不是同一角色**。权限实施归 C1。
- **事务边界**：receipt 写在调用者外层事务内；失败诊断 receipt 的位置只引用 Z5 TB1.9/TB1.10/TB3.2，Z1b 不重复裁决。
- **组合面倒置**：`step_receipt` 不引用 fiber/episode/pin；关联责任在 pg_cordis 一侧。

## 协调者复核风险点

1. plan 称 `budget_context` 为「十二字段」，pgwasm §5 原文实际展开 13 字段；本交付按上游设计稿 13 字段全集实现。
2. 上游未规定 digest SQL 表示；本草案裁决为 lowercase hex SHA-256 text/64 字符，以实现长度与字符集纯 DDL 机检。
3. `D-Z1b-BUILDER-02`：为让「builder 身份错绑」可由纯 DDL 拒绝，`artifact_approval` 增加 `approved_builder_identity` 并采用一 approval 一 builder 的保守绑定；同一 artifact/policy 可用多个 approval 行授权多个 builder，但单 approval 多 builder 见证模型暂不支持。
4. `D-Z1b-QUERYLOG-01`：query-log 结构帽 256 是 v0-draft 保守容量裁决，无上游实测出处；本草案不引入物化外存引用列、不持久化查询 payload，hash-only 子表不能单独充当 pgwasm §8 快速重放虚拟数据源，超过帽的步必须以容量拒绝收尾或拆小步。
5. `D-Z1b-BUDGET-USAGE-03`：`budget_usage` 的 1024 字节文本帽是草稿保守裁决；精确 usage schema 与最终帽归 C4/合同升版。
6. receipt 资格边界：完整信任链形成前的 load/authorization rejection 不产生 `step_receipt`；该读出需要在协调者复核中确认。
7. `output_hash` 对 canonical outcome 或 typed error 字节的精确编码依赖 Z2/后续升版；Z1b 只固定其 receipt 身份与非空 digest 形状。
8. `status`/`build_status` 只做非空白形状约束，未发明状态枚举；状态机须由后续实施合同关闭。
