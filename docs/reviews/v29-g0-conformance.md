# V29 G0 Conformance Matrix（candidate）

日期：2026-12-12。范围：只核对 G0 freeze-candidate artifact 覆盖和机器可检查一致性，不证明实现、migration、vector gate 或运行通过。

状态含义：

- `artifact_complete_candidate`：该主题要求的 G0 合同 artifact 已生成并被纳入 candidate digest；仍需 owner 批准，且不是执行证据。
- `artifact_partial_open`：仍有明确 artifact 缺口。
- `decision_or_evidence_open`：合同文字/向量已有，但 owner 决策、平台选择、drill 或 gate evidence 仍开放。

| §17.2 项 | 覆盖 artifact | G0 artifact 状态 | 仍未关闭的执行/证据状态 |
|---|---|---|---|
| 1 exec-seam JSON Schema/golden/error/replay/conflict | `docs/designs/v29-exec-seam-v1.md` §2–§8；`docs/designs/v29-g0/vectors/es.json` | artifact_complete_candidate | ES 12/12 IDs 有 machine-readable contract entries；`ES-CANON-001` 仍未 pin concrete golden bytes，无 v29 runner，不能计 gate pass |
| 2 obligation SQL/API/状态迁移向量 | `docs/designs/v29-obligation-api-v1.md` §2–§6；`vectors/oa.json`；`sql/0003_exec_base.sql`、`0004_exec_runtime.sql`、`security_definer_api.sql` | artifact_complete_candidate | OA 11/11 IDs 有 contract entries；reference SQL 未做 PostgreSQL parse/execution，也不是 executable migration |
| 3 0001–0006 migration 映射 | `docs/designs/v29-authority-matrix.md` §4；`docs/designs/v29-g0/sql/README.md`；`0001`–`0006` SQL | artifact_complete_candidate | 6 个 ordered reference SQL files 已列 exact object/privilege detail；未执行 migration，未做 live PostgreSQL parse |
| 4 vendored V25 源清单/permit custody/FFI | `docs/reviews/v29-reference-asset-map.md`；`v29-exec-seam-v1.md` §3 | artifact_partial_open | 目录边界和 custody 规则有；V25 vendored 逐文件 path/digest 清单仍未补齐，工作区/reference baseline 未最终锁定 |
| 5 role/GRANT/SECURITY DEFINER/search_path | `docs/designs/v29-authority-matrix.md` §1、§5；`sql/security_definer_api.sql` | artifact_complete_candidate | 34 个 `CREATE FUNCTION` = 32 个 public API entrypoints + 2 个 internal helpers；static privilege/search_path checks pass，但未做数据库 parse/execution |
| 6 G0–G8 gate 命令/vector manifest/receipt/coverage schema | `docs/reviews/v29-g0-reference-freeze.md` §4–§7；`docs/designs/v29-g0/vectors/manifest.json`；`docs/designs/v29-g0/validation-summary.json` | artifact_partial_open | closed vector manifest 与机器验证存在；receipt/coverage 仍是 v0 框架，逐 gate JSON Schema/examples 未展开，无 runner/gate evidence |
| 7 G3 平台/UID/trusted-root/路径校验 | `docs/designs/v29-threat-model.md` §3、§6；`vectors/tm.json` | decision_or_evidence_open | TM 12/12 contract IDs 有；平台矩阵、owner/child UID 方案和 trusted-root 检查单仍未选定 |
| 8 evidence retention/高水位/restore epoch/drill | `docs/designs/v29-retention-restore.md`；`vectors/rr.json` | decision_or_evidence_open | RR 7/7 contract IDs 有；restore drill 未实跑，W9 COMMIT-in-flight 仍是 evidence-only 而非定理 |
| 9 compensation admission principal 作用域 | `v29-obligation-api-v1.md` §5；`v29-authority-matrix.md` §3；`vectors/oa.json` | artifact_complete_candidate | OA-ADMIT-REPLAY-001 有 contract entry；无 executable harness evidence |
| 10 provider 去重 wire-key 负向量 | `v29-exec-seam-v1.md` §6、§8；`vectors/es.json` | artifact_complete_candidate | ES-RETRY-001/002/003 有 contract entries；无 executable harness evidence |
| 11 跨层写者/提交点全表 | `v29-authority-matrix.md` §3；`vectors/am.json`；SQL writer/owner/grant details | artifact_complete_candidate | AM 6/6 IDs 有 contract entries；writer matrix 是 candidate reference，owner 尚未裁决 |

## 结论

G0 candidate 现在覆盖全部 11 个主题，其中 1、2、3、5、9、10、11 的**合同 artifact** 已补齐到本轮要求的 machine-readable/reference-SQL 形态；4、6、7、8 仍有明确 artifact、决策或 evidence 缺口。机器检查通过不代表任何 vector、migration 或 gate 已通过。owner 未批准前，**不能宣称 G0 Reference Freeze 已签认或生效**。
