# V29 G0 Deviation Ledger（candidate）

日期：2026-12-12。记录整理稿与“可签认 G0 Reference Freeze”之间的差距。`closed_artifact` 只表示本轮要求的候选 artifact 缺口已补齐；它不表示 owner 批准、migration/vector 实跑或 freeze 生效。

| id | 状态 | 偏差 / 当前状态 | 影响 | 关闭条件或已核验证据 |
|---|---|---|---|---|
| D1 | open | 五份合同、artifact sets 与评审记录仍是 candidate，未经 owner 签认 | 不能声称 freeze 生效 | owner 明确批准并把 freeze 文档置为 signed/readonly |
| D2 | open_partially_reduced | `docs/designs/v29-g0/vectors/` 已有 closed-set machine-readable contract candidate corpus：48/48 IDs、8/8 manifest file digests、48/48 vector digests机器核验通过；但 entries 明确 `executable: false`，无 v29 runner，`ES-CANON-001` concrete golden bytes 未 pin，未实跑 | 不能运行或关闭 G0 vector gate | 生成 executable fixtures/golden bytes 与 runner manifest，并由对应 gate 实跑 |
| D3 | closed_artifact | obligation/schema exact reference SQL 缺口已补齐：`docs/designs/v29-g0/sql/` 含 README、0001–0006 ordered migration reference SQL、`security_definer_api.sql`；static checks 核验 34 个 `CREATE FUNCTION` = 32 个 public API entrypoints + 2 个 internal helpers | G1 migration author 不再需要 invent object/type/index/constraint/GRANT/search_path names | 0001–0006 SQL 文件逐列/reference GRANT 已生成并将纳入 freeze digest；此项不含 owner approval、PostgreSQL parse 或 migration execution |
| D4 | open | V25 vendored 源只冻结目录边界，逐文件 path/digest 清单未补齐 | 不能防止未审核源码进入 | 完整 vendored 清单与 digest；owner 批准 |
| D5 | open | 工作区 dirty，参考资产 commit/digest 未最终锁定；当前 freeze digest 是 working-tree candidate digest | freeze digest 可能漂移 | 在干净提交上重算 digest 或显式记录并批准 working-tree digest baseline |
| D6 | open | JS/TS zero-import（P2d）仍 unresolved | G6 风险保持开放 | G6 前验证 jco/工具链；失败按 G0 变更流程重裁 |
| D7 | open | W9 committed-branch 仍是证据项，不是定理 | restore/crash 定理不能超出文本 | G0/G8 收集 COMMIT-in-flight 证据，不写成定理 |
| D8 | open | G3 支持平台、owner/child UID、trusted-root 建立方案未选定 | script/process profile 不能默认开放 | 平台矩阵与可信根检查单冻结 |
| D9 | open | G0–G8 receipt/coverage 只有 v0 框架，逐 gate JSON Schema 与示例未完全展开 | 后续 gate 结果不可机读审计 | 定义 receipt/coverage JSON Schema 与示例 |
| D10 | open_reduced | 已运行 `docs/designs/v29-g0/validate_g0_artifacts.py` 的静态机器检查；仍未运行任何 runtime vector、migration、PostgreSQL parse/execution 或 G0–G8 gate | 本批文档和静态验证不是验收 | 对应 gate 与 live PostgreSQL parse/execution 实跑并更新 conformance evidence |

## 禁止误读

- 本 ledger 不是设计缺陷清单；它记录 G0 候选与可签认 freeze 的距离。
- D3 的 `closed_artifact` 不抵消 D1/D10；exact SQL 仍是 candidate reference，且未做 live PostgreSQL parse/execution。
- D2 的进展不表示 vector 已 executable 或 pass；`manifest.json` 中 `owner_signed: false`、`runner: null`。
- 不把 candidate 文档当只读合同；签认前仍可修订。
