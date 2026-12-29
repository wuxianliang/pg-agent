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
| G1R-DEV-06 | open（2026-12-28 回写，正文见 §2.1） | 2026-12-21 行写作"Cordis 四 Protocol 仍只有类型骨架 / 仍未实现"，该表述**已不成立**。`v29/cordis/ports.py` 的四个 Protocol 本身仍是 declaration-only（`:659`–`:689`），但 **M2 已交付四个绑定这些 Protocol 形状的真实 adapter**：`v29/cordis/sql_command_port.py::SqlCommandPort`（`execute`）、`v29/cordis/sql_query_port.py::SqlQueryPort`（`query`）、`v29/runtime/sql_session_port.py::SqlSessionPort`（`send`）、`v29/runtime/cordis_sql_driver.py::SqlCordisDriverPort`（`prepare`/`finish`） | 问题收窄为"受验证范围与生产缺口"，见 §2.1。`execute`/`query`/`send` 为 scoped pass，`prepare`/`finish` 为 partial；不把 G2 `G2-PORT-PROTOCOLS` 行从 `not_run` 升级为 `pass` |
| G1R-DEV-07 | covered（2026-12-21 更新） | session G1-R structural profile 检查 inert runtime 文件 | 已由 G4 覆盖：`v29/tests/test_session.py` 默认 profile 与 `--profile g1-r` 都走 structural profile；旧的 inert AST 快照保留在 `--profile g1-inert-archive` |

## 2.1 G1R-DEV-06 回写（2026-12-28）：M2 已有实现、受验证范围与生产缺口

本节是 A5 对 `G1R-DEV-06` 的正文回写。它不关闭 DEV-06、不改写 2026-12-21 的历史表述，只把"M2 已有什么、证到什么程度、还差什么"写清楚。依据为 `docs/reviews/v29-m2-conformance-matrix-2026-12-24.md`（M2 收尾矩阵，最终代码基线 `f198b9c`）与本 worktree 上的源码直读。

### 2.1.1 现状：Protocol 仍是骨架，实现已存在

`v29/cordis/ports.py:659`–`:689` 定义四个 `typing.Protocol`，方法体仍是 `...`：

| Protocol | 方法 | 签名 |
|---|---|---|
| `CordisCommandPort` | `execute` | `(request_canonical: bytes) -> bytes` |
| `CordisQueryPort` | `query` | `(request_canonical: bytes) -> bytes` |
| `CordisDriverPort` | `prepare` / `finish` | `(dispatch: Mapping[str, Any]) -> Any` / `(result: Mapping[str, Any]) -> Any` |
| `CordisSessionCommandPort` | `send` | `(request_canonical: bytes) -> bytes` |

`v29/tests/test_session.py:286`–`:311` 的 `check_cordis_port_protocols()` 仍断言这四个 Protocol 为 declaration-only（`Protocol` 基类、方法体仅 `...`、无数据库/网络/进程 import）。**该断言描述的是 `ports.py` 这一层，与 M2 adapter 不矛盾**：M2 明确"不改四 Protocol"（`docs/plans/v29-m2-cordis-ports-real-authority-2026-12-24.md:9`），实现放在独立模块里。

### 2.1.2 已有实现与受验证范围

| Protocol / 方法 | 生产实现 | 真实 authority | M2 判定 | 受验证范围（已证） |
|---|---|---|---|---|
| `CordisCommandPort.execute` | `v29/cordis/sql_command_port.py::SqlCommandPort` | 唯一 `v29_cordis.advance(uuid, bytea)` | **pass（scoped）** | 三 command kinds、五 reconcile actions、canonical/base64、ID 本地推导 + SQL 重验、replay/conflict/deferred、rollback/commit unknown；不恢复 28-method API |
| `CordisQueryPort.query` | `v29/cordis/sql_query_port.py::SqlQueryPort` | 独立 `v29_readonly` observer 上的固定参数化 SELECT | **pass（scoped）** | 仅 `command_receipt` 与 `current_run` 两个点查；subject 从已认证 writer 绑定；missing 与不可见同字节 |
| `CordisSessionCommandPort.send` | `v29/runtime/sql_session_port.py::SqlSessionPort` | G4 `session_start/poll/wait/cancel/steer/respond` 六函数 | **pass（scoped）** | 六动词 literal SQL whitelist；原 bytes/回包；SessionBinding/receipt 仍在 SQL；不新增第七动词或第二 authority |
| `CordisDriverPort.prepare` | `v29/runtime/cordis_sql_driver.py::SqlCordisDriverPort.prepare` | `g4v2` `advance_v2` claim + READ COMMITTED 同锁可见性重读 | **partial** | 真实 model/tool claim、竞争、no-work/refused、projection-only 恢复交接；descriptor-bearing claim 不支持，live deferred 不可达，不发送 provider IO |
| `CordisDriverPort.finish` | 同类 `finish` | `advance_v2` / frozen `advance` 的 typed legacy settlement | **partial** | 仅显式 legacy/no-V25 lane；`responded_ok`/`responded_error`/`send_uncertain`；`known_not_sent` 零 settle 且拒绝 |

Gate 证据（M2 收尾矩阵 §3/§6，最终代码基线 `f198b9c`，`uv run --frozen python` 实跑、exit 0）：`test_m2_port_boundary.py` 210；`test_m2_command_port.py` static 195 / live 186（live 总 385）；`test_m2_query_port.py` 603 / 61；`test_m2_session_port.py` 357 / 87；`test_m2_driver_port.py` 258 / 187。live 侧使用 disposable PostgreSQL 18.4 与 FakeProviderGateway，无真实 provider/network IO。

### 2.1.3 生产缺口（仍未满足的部分）

1. **Query 只覆盖两个点查。** 不提供任意 scope/fiber/episode/contribution/pin/run 历史查询；不声称 RLS 或通用资源 ACL（M2 矩阵 §5）。G2 ledger 的 `D-M2-04` 范围与此一致。
2. **Driver `prepare` 不证明 provider send。** 无 V25 permit/owner 接线、无 descriptor-bearing claim、无其余 effect kinds；live deferred 路径不可达。
3. **Driver `finish` 只覆盖显式 legacy/no-V25 lane。** production V25 durable result finish、projection-only finish、arbitrary envelope、known-not-sent 投影均未覆盖。
4. **Run-level owner lane 隔离仍靠 trusted composition root 断言。** bridge 只能使 lane 不可变、绑定 handle、做 SQL no-obligation recheck，不能自证部署永不混用 projection/legacy owner（M2 矩阵 §5）。
5. **`refresh` 不属于这四个 Protocol。** 旧 `CordisSqlDriver` 与 RuntimeWorker 调用路径不变。
6. **不声称** exactly-once、multi-host、universal clock、独立 lease provenance 或 general-purpose PostgreSQL `LedgerPort`（M2 矩阵 §5，G3 closeout non-claims 同）。

### 2.1.4 与 G2 coverage 的关系

M2 明确"不等于 G2/G2-Core 关闭"，也不把 G2 的 `G2-PORT-PROTOCOLS` 规范行从 `not_run` 升级为 `pass`（`docs/reviews/v29-m2-conformance-matrix-2026-12-24.md:15`）；M2 收尾时 G2 coverage 仍为 2 pass / 2 partial / 11 not_run / 7 not_applicable（同文件 §5）。跨 gate evidence 绑定由 M1 cross-coverage 合同决定，不由本 ledger 决定。

### 2.1.5 状态

`G1R-DEV-06` 保持 **open**：四 Protocol 的"无实现"部分已由 M2 后端实现覆盖（三条 scoped pass、两条 partial），但 §2.1.3 的六项生产缺口仍在，且没有任何后继 gate 把 G2 端口行升级为正式 pass。真正的剩余工作（真实 owner/permit 接线、descriptor-bearing claim、production V25 finish、通用 query/ACL）列入 A5 第二批候选。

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

## 6. A5 2026-12-28 台账对账（继承项与 DEV-01/04/05/07）

本节只补后继引用，不改写 §1–§5 的历史记录，也不关闭任何一条。

### 6.1 继承 deviation 的后继坐标（§1 表的 2026-12-28 补充）

| G0 id | §1 原记录 | 2026-12-28 后继引用 |
|---|---|---|
| D2 | G1 closed-vector 5/5 可执行；其余 43 行 not_run | 现由 `v29/g1_vector_runner.py` 承担；`ES-CANON-001` golden bytes 已 pin（runner `:138`/`:141`），2026-12-28 实跑 `cases=37; vectors_pass=5; execution_sha256=f931811e…`；分区仍 `5/8/35`（`docs/reviews/v29-g1-deviation-ledger.md:227-228`） |
| D4 | V25 vendored 逐文件 digest 未闭环；G1-R 不 vendor | G3 补三份逐文件清单：`docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`；G3 S2/S3/S4 的 76/68/36 reference tests（`docs/reviews/v29-g3-conformance-matrix.md:51-53`）。其余 V25 资产 disposition 与 owner freeze 仍缺 |
| D5 | 参考资产 working-tree/vendor 决策仍开放；G1-R 不改参考资产 | 无后继；仍按 working-tree digest baseline 记录 |
| D6 | JS/TS zero-import 未解决 | G6 JS/TS S1 `NO-GO`、S3 `INCONCLUSIVE`（`docs/reviews/v29-g6-js-ts-verdict.md`）；2026-12-28 用户选择 B 口径，`D-G6-01` RESOLVED（R-10，`docs/reviews/v29-g6-scope-decision-2026-12-28.md`） |
| D7 | committed-branch 仍非定理 | 无后继，`W9-NOT-A-THEOREM` 保持不变（`docs/reviews/v29-g1-deviation-ledger.md:352`） |
| D8 | G3 平台/UID/trusted-root 未选定 | trusted-root 有 scoped 证据：`v29/exec/native/src/process_security.rs` + `v29/tests/test_g3_process_security.py` 13 例（`docs/reviews/v29-g3-conformance-matrix.md:56`）；平台矩阵与 owner/child UID 仍缺（G3 closeout 明确只覆盖 macOS POSIX，`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:60`） |
| D9 | G1-R 使用现有 framework 并新增 v3 profile；不是全 Gate JSON Schema 闭环 | 逐 gate 局部 schema 已存在：G2 `v29-g2-receipt-v1`/`v29-g2-coverage-v1`、G3 `v29-g3-receipt-v1`/`v29-g3-coverage-v1`（本节 §2 DEV-05 行）；全量对照仍缺 |
| D10 | G1-R 已跑真实 PostgreSQL 18.4 scratch；不关闭其他 gate runtime | 后继实跑坐标见 `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §3：G5 `g5` 链含 14/15/16/25、Wasmtime `52.0.1`、`gates=26 cases=1318`；G5H `g5h=1–5,7–25`；G6 revision-2 PASS；G7 未执行；migration 6 保留洞保留 |

### 6.2 DEV-01 / 04 / 05 / 07

| ID | 现行状态 | 2026-12-28 补充引用 |
|---|---|---|
| G1R-DEV-01 | **保持 candidate**（未签认） | 不变。`docs/plans/v29-personal-governance-reset-2026-12-16.md` 与 `AGENTS.md` 已把签认仪式移出执行门槛，因此该条不作为 A5 的阻塞项，也不改写为 gate pass |
| G1R-DEV-04 | covered（G2 覆盖：`v29/cordis/schema_v2.sql` step `0007_cordis_kernel` 与 version 7） | 后继确认：version 7 已在 `g3`/`g4`/`g5`/`g5h` 各 profile 链内（本 worktree 读 `v29/migrations.py` 打印版本元组：`g3=(1,2,3,4,5,7,8)`） |
| G1R-DEV-05 | covered（G2/G3 各自独立 receipt/coverage schema，G1-R v3 作为历史） | 后继分版：G2 `v29-g2-receipt-v1`/`v29-g2-coverage-v1`；G3 `v29-g3-receipt-v1`/`v29-g3-coverage-v1`，另有 G3 closeout v2（`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:38`）；G1-R v3 保持历史 |
| G1R-DEV-07 | covered（G4 覆盖：`v29/tests/test_session.py` 默认 profile 与 `--profile g1-r` 都走 structural profile） | 后继确认：`docs/reviews/v29-g4-conformance-matrix.md:62` 记录 `test_session.py` 44 与 `--profile g1-r` 44 |

### 6.3 边界

- 本节不关闭 DEV-01/04/05/06/07 中的任何一条；DEV-06 仍是 open。
- 所有引用都指向"后继 gate 已做了什么"，不把后继证据当作 G1-R 自身的 gate pass。
- 本轮无代码改动：A5 只做台账对账与引用回写。
