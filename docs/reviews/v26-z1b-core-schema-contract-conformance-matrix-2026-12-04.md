# v26-Z1b core schema contract — conformance matrix

更新：2026-12-04。实施范围：`v26/contracts/schema/`、`v26/z1b/`。合同签章为 `v0-draft`。

正式 gate：`uv run --frozen python v26/z1b/run_checks.py` 于 2026-12-04 复跑 **exit 0**；stdout 末行 `RESULT PASS`。当次 `CONTRACT_DIGEST`：`89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2`。

| 合同要求 | 实现与当次证据 | 结果 |
|---|---|---|
| catalog 五表 + receipt query-log 子表纯 DDL | `0001_pgagent_wasm_catalog.sql` 在 scratch PG 18.4 连续两次安装成功 | PASS |
| 逻辑 schema 独立权威清单 | `logical-schemas-v0.md` 机器块与物理表列集、列序、类型、NOT NULL、主键逐项比对 | PASS |
| artifact → build → approval → attestation → receipt 正例 | 完整 INSERT 正例成功 | PASS |
| 12 类负例必败 | 全部负例 INSERT 失败且失败来自预期约束 | PASS |
| digest 形状 | digest/hash/fingerprint 固定 lowercase hex SHA-256 text/64 的 DDL CHECK | PASS |
| receipt 只引用 artifact 信任链 | 机检不引用 fiber/episode/pin/inverse 等组合面对象 | PASS |
| receipt writer/loader 角色分离 | 文档与 DDL 注释登记 `pgagent_wasm_receipt_writer` ≠ `pgagent_wasm_loader`；权限实施留 C1 | PASS |
| query-log 子表裁决 | `step_receipt_query_log` hash-only，结构性 256 行帽，第 257 条 INSERT 必败 | PASS |
| budget/capability/typed_error/envelope 逻辑形状 | 机器可读 JSON 块与文档检查通过；budget_context 按 pgwasm §5 实际 13 字段实现 | PASS |
| digest 输入全集 | `0001_pgagent_wasm_catalog.sql` 与 `logical-schemas-v0.md` 两项；复合 digest 打印并核对 | PASS |
| SQL_LOAD_ORDER | Z1b 是 v26 合同 DDL，不注册进 v8 `SQL_LOAD_ORDER` | N/A |

## 非目标确认

未实现 GRANT/RLS/函数/触发器/生产迁移框架；未创建 receipt 写入函数；未定义状态机枚举；未把 query-log 当作可自包含快速重放数据源。
