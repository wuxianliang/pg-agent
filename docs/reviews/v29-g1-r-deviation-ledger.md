# V29 G1-R Deviation Ledger

日期：2026-12-14
状态：candidate consequence record；不关闭 G0/G1 deviation，不替代 owner signoff。

## 1. 继承的 open deviations

| ID | G0 状态 | G1-R 影响 | 本组是否关闭 |
|---|---|---|---|
| D2 | open | G1 closed-vector 5/5 可执行；其余 43 行仍 not_run | 否 |
| D4 | open | V25 vendored 逐文件 digest 未闭环；G1-R 不 vendor | 否 |
| D5 | open | 参考资产 working-tree/vendor 决策仍开放；G1-R 不改参考资产 | 否 |
| D6 | open | JS/TS zero-import 未解决 | 否 |
| D7 | open | committed-branch 仍非定理 | 否 |
| D8 | open | G3 平台/UID/trusted-root 未选定 | 否 |
| D9 | open | G1-R 使用现有 receipt/coverage 框架并新增 v3 profile；不是全 Gate JSON Schema 闭环 | 否 |
| D10 | open_reduced | G1-R 已跑真实 PostgreSQL 18.4 scratch；不关闭其他 gate runtime | 否 |

## 2. G1-R 特有偏差与限制

| ID | 状态 | 说明 | 处置 |
|---|---|---|---|
| G1R-DEV-01 | open_owner_signoff | G1-R candidate 尚未 owner 签认 | 保留 candidate 状态；不宣称 gate pass |
| G1R-DEV-02 | recorded | RepoPrompt Orchestrate 完成 slice 1；slice 2 Devin/Claude run 持续超时且无产出，协调者取消后直接接管 slice 2/3 | 执行路由偏差已记录；代码与测试仍由协调者独立复验 |
| G1R-DEV-03 | corrected | 新增 frozen-registry 测试最初比较完整 `ExecutableStep`，因临时目录 source 路径不同而红 | 改为比较 signed digest 集合；未降低安全断言 |
| G1R-DEV-04 | covered（2026-12-21 更新） | G1-R 尚未创建 `schema_v2.sql` 或 version 7 executable artifact | 已由 G2 覆盖：`v29/cordis/schema_v2.sql` 的 step `0007_cordis_kernel` 与 version 7 已落地（G1-R 原样保留，不改写其历史） |
| G1R-DEV-05 | covered（2026-12-21 更新） | G1-R receipt v3 仍沿用 G1 5/8/35 vector partition | G2/G3 已各自定义独立的 receipt/coverage schema（`v29-g2-receipt-v1`/`v29-g2-coverage-v1`；G3 的 `v29-g3-receipt-v1`/`v29-g3-coverage-v1`），G1-R v3 作为历史保留 |
| G1R-DEV-06 | open（2026-12-21 更新） | Cordis 四 Protocol 仍只有类型骨架：`v29/cordis/ports.py` 里 `CordisCommandPort`/`CordisQueryPort`/`CordisDriverPort`/`CordisSessionCommandPort` 是 declaration-only；G2 的写入通过 SQL `advance` 完成，不是通过这四个 Python 端口 | 仍未实现；`v29/tests/test_session.py` 显式断言这些协议方法为 declaration-only |
| G1R-DEV-07 | covered（2026-12-21 更新） | session G1-R structural profile 检查 inert runtime 文件 | 已由 G4 覆盖：`v29/tests/test_session.py` 默认 profile 与 `--profile g1-r` 都走 structural profile；旧的 inert AST 快照保留在 `--profile g1-inert-archive` |

## 3. 写边界核对

G1-R 只修改/新增：

- `v29/migrations.py`
- `v29/cordis/migrations.py`
- `v29/exec/migrations.py`
- `v29/g1_vector_runner.py`
- `v29/tests/test_contracts.py`
- `v29/tests/test_session.py`
- `v29/cordis/ports.py`
- `v29/README.md`
- `docs/reviews/v29-g1-r-conformance.md`
- `docs/reviews/v29-g1-r-conformance-matrix.md`
- `docs/reviews/v29-g1-r-deviation-ledger.md`

未修改：

- `v29/cordis/schema_v1.sql`
- `v29/exec/schema_v1.sql`
- `v29/tests/test_g1_vector_runner.py`（保留历史 runner gate）
- `v29/contracts/envelope.py`
- `v29/exec/seam.py`
- `v29/runtime/{session,worker,gateway}.py`
- G0 freeze/SQL/vectors
- G1 signoff/conformance/matrix/deviation
- V24–V28

## 4. 独立 Review 发现与修复

RepoPrompt Review（session `443C5541-16F0-445F-8F42-03D599CC1ACB`）返回 FAIL，blocking finding 为 frozen G1 profile 在规范化前跳过未知版本，导致 unknown v8 被静默过滤。修复：

- 在过滤前验证 declaration version 为整数且属于 `MIGRATION_CATALOG`；unknown version 在 `current` 与 `g1` profile 均拒绝。
- 新增 `current × g1` unknown-v8 回归。
- v3 `pass_green` receipt 新增 ledger_rows、applied_versions、step order/name、marker/executable digest 语义校验。
- session structural profile 扩大禁用依赖；Protocol 检查固定方法集合与 ellipsis-only body。
- 三份 G1-R Markdown 去除行尾双空格，并修正文档细节。

修复后静态 cases：contracts 341、session G1 66、session G1-R 44。最终 live 回归结果见 conformance 文档更新。

RepoPrompt Review 最终 session `B421AEB9-DE1A-445C-AB2B-D2C511042973` 返回 **PASS**，无 must-fix；前次 blocking finding 全部关闭。

## 5. Cleanup 与秘密边界

- 私有 receipt/coverage 位于 `v29/.scratch/receipts/`，mode 0600，untracked。
- 两条最终 receipt 均 `scratch_destroyed=true`，cleanup entries 18，proof digest `87066d01cbf04cdf8d3a826b4026a5ec52b64db06dd8f7384410e5234134c2d6`。
- 公开文档只记录 run id、hash、count、status；不记录 DSN、password、socket、port、prompt、content、reasoning 或 key。
