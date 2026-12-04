# v26-Z1b core schema contract — deviation ledger

更新：2026-12-04。状态：正式 gate 当前 **PASS / exit 0**。本台账只登记草稿裁决与后续义务，不改变合同语义。

| ID | 偏差 / 边界 | 状态 / 处理 |
|---|---|---|
| DEV-Z1B-1 | plan 称 budget_context「十二字段」，pgwasm §5 实际展开 13 字段；实现按 13 字段 | RECORDED；计数差异已写入 logical schema 与 README，若字段语义冲突再升 owner |
| D-Z1b-QUERYLOG-01 | query-log hash-only、结构帽 256，无上游实测出处；不能单独支持快速重放 | OPEN_FUTURE；快速重放/外存/payload/保留期归 Z2 后合同升版与 C5 |
| D-Z1b-BUILDER-02 | 增加 `approved_builder_identity`，采用单 approval 单 builder 保守绑定 | OPEN_FUTURE；单 approval 多 builder 见证模型若需要须合同升版 |
| D-Z1b-BUDGET-USAGE-03 | `budget_usage` 1024 字节文本帽是草稿裁决 | OPEN_FUTURE；精确 usage schema 与帽归 C4/合同升版 |
| DEV-Z1B-5 | 完整信任链形成前的 load/authorization rejection 不产生 `step_receipt` | OPEN_OWNER；receipt 资格边界需协调者/owner 复核 |
| DEV-Z1B-6 | digest 采用 lowercase hex SHA-256 text/64；execution/approval/attestation id 采用 `uuid` | OPEN_FUTURE；均为 v0-draft 物理表示裁决，后续合同评审确认 |
| DEV-Z1B-7 | `output_hash` canonical outcome/typed error 字节编码未定 | OPEN_FUTURE；依赖 Z2 与合同升版 |
| DEV-Z1B-8 | `status`/`build_status` 只约束非空白，未定义状态机 | OPEN_FUTURE；状态机由后续实施合同关闭 |
| DEV-Z1B-9 | receipt writer/loader 已逻辑分离但权限未实施 | OPEN_FUTURE；GRANT/RLS/角色边界归 C1 |

补充：scratch PostgreSQL 来自 `v26/toolchain-lock.toml` 的 pgembed 18.4 bin_dir；PATH 中 libpq 客户端不是权威服务端来源。harness 每次 DROP/CREATE 独立测试库，不触碰生产数据库。
