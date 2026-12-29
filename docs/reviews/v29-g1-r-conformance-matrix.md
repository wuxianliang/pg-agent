# V29 G1-R Conformance Matrix

日期：2026-12-14
状态：candidate matrix；不替代 owner signoff。
证据：`docs/reviews/v29-g1-r-conformance.md`。

| 需求 | 实现 | 验证 | 结果 | 边界 |
|---|---|---|---|---|
| G1 已签 1–5 bytes 不变 | `G1_EXECUTABLE_SHA256_BY_VERSION` pin | registry baseline test；executable equivalence 5 steps | PASS | 只允许新 candidate 机制，不改旧 SQL |
| data-driven registry | `MIGRATION_CATALOG`、`RegistrarBinding`、declaration metadata | fake sparse registrar 正负例 | PASS | 未知 version/name/file 仍拒绝 |
| sparse version 7 | version 7 catalog entry，依赖 1..5 | fake v7 apply/ledger/topology | PASS | 6 仍 deferred，不实际应用 |
| unknown higher version | catalog/ledger allowlist | fake version 8 negative | PASS | fail-closed |
| missing dependency | declaration dependency check | fake missing dependency negative | PASS | fail-closed |
| duplicate version | registrar/catalog duplicate check | fake duplicate negative | PASS | fail-closed |
| object/marker mismatch | ledger/object bidirectional validation | fake mismatch negative | PASS | fail-closed |
| path/symlink escape | package file reader | fake path/symlink negatives | PASS | fail-closed |
| versioned stub policy | `G1_FAIL_CLOSED_STUB_POLICY` | 34 legacy bodies + aggregate pin；future step unconstrained | PASS | 旧 stub 逐字节不变 |
| default accept 兼容 | `accept()` / v2 evidence | default live scratch accept | PASS | 1..5、5 rows、deferred 0006 |
| G1-R v3 profile | `accept(profile="g1-r")` | v3 live scratch accept + validators | PASS | 不回写 v2 |
| v2 validator 兼容 | 原 v2 validator 保留 | v1/v2 fixture regressions | PASS | 历史 evidence 可读 |
| v3 domain separation | v3 schema/profile/command/domain | v3 positive + wrong-domain/profile/schema negatives | PASS | 不混淆 v2/v3 |
| frozen G1 runner | `_load_step_registry(profile="g1")`、`_g1_registry_view` | sparse registry filtered to 1..5；vector runner 5 pass | PASS | live v7 不进入 closed vectors |
| session G1 profile | default inert AST | `test_session.py` cases 66 | PASS | 历史形状保留 |
| session G1-R profile | structural AST | `test_session.py --profile g1-r` cases 44 | PASS | 禁止直连 DB/network/provider |
| Cordis 四端口（类型骨架） | `v29/cordis/ports.py` 四个 `Protocol` | AST exact-method、ellipsis-only、import checks | PASS（仍为 declaration-only） | 无连接、无表写权。**2026-12-28 补充**：本行只证明 Protocol 层是骨架；M2 已在独立模块交付绑定这些形状的真实 adapter（`sql_command_port.py`、`sql_query_port.py`、`sql_session_port.py`、`cordis_sql_driver.py`），判定为三条 scoped pass + 两条 partial，见 `docs/reviews/v29-g1-r-deviation-ledger.md` §2.1 |
| README | G1-R addendum + commands | diff check/public scan | PASS | 明确非 signoff |
| independent Review | RepoPrompt Review final session | PASS；无 must-fix | PASS | 只读复审，未跑 DB/provider |
| scratch cleanup | ScratchCluster finally | 18 cleanup entries、proof digest、destroyed=true | PASS | 私有证据不入库 |

## Closed-vector 结果

| Vector | 结果 | 说明 |
|---|---|---|
| AM-MIG-001 | pass | digest/partial/unknown/gap/atomicity/replay |
| AM-MIG-002 | pass | v29_obs projection-only |
| AM-SEARCHPATH-001 | pass | 34 functions exact proconfig |
| ES-CANON-001 | pass | canonical golden binding |
| ES-VERSION-001 | pass | closed envelope/version surface |

`vectors.pass=5`；其余 43 行仍 `not_run`，partition 保持 5/8/35。

## 未关闭项（2026-12-28 A5 复核）

- G1-R owner signoff（`G1R-DEV-01` 保持 candidate；`docs/plans/v29-personal-governance-reset-2026-12-16.md` 与 `AGENTS.md` 已把签认仪式移出执行门槛，故不阻塞本地开发，也不改写为 gate pass）；
- G2 asset mapping / Deep Plan / implementation（**部分由后继交付**：M2 四端口 adapter，见 `docs/reviews/v29-m2-conformance-matrix-2026-12-24.md`；不等于 G2/G2-Core 关闭）；
- G3/G4/G5/G7 合同与 schema 修补（G3/G4 已各自收口并保留 scoped 生产限定；G5 已执行；**G7 仍未执行**，Host Import 关闭）；
- D2/D4–D10（逐号后继引用见 `docs/reviews/v29-g1-deviation-ledger.md` §8 与 `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §2）。

**2026-12-28 坐标补充。** 本文件的 5/8/35 分区与 `vectors.pass=5` 仍是 2026-12-14 的分母；G1-R 之后同一 runner 的现行实跑为 `v29/tests/test_g1_vector_runner.py` → exit 0、`cases=37; vectors_pass=5; execution_sha256=f931811e…`（与冻结 G1 execution SHA 相同）。closed set 仍是那 5 个 ID（`AM-MIG-001`、`AM-MIG-002`、`AM-SEARCHPATH-001`、`ES-CANON-001`、`ES-VERSION-001`），其余 43 行仍 `not_run`。
