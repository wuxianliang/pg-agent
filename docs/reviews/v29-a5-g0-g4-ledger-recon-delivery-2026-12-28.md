# V29 A5 — G0/G1/G1-R/G3/G3s/G4 台账与 scope 对账交付

日期：2026-12-28
任务：`docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 **A5** 行
审计输入：[G7 启动前遗留问题审计](v29-pre-g7-debt-audit-2026-12-28.md) 的「G0、G1 与 G1-R」与「G3、G3s 与 G4」两节
基线：`5fd13885defa162725f06c2e1886dae2591e70c9`
worktree：`rp/agent/a5-g0-g4-ledger-recon`
性质：**只做台账与 scope 对账**。不实现缺失资产/能力，不 commit、不 push、不改主工作区、不覆盖既有证据。

---

## 1. 结论摘要

| 项 | 结果 |
|---|---|
| 对账条目 | **33 条**（G0 10 + G1 3 + G1-R 8 + G3 6 + G3s 3 + G4 7，含跨 gate 继承项） |
| 其中真正缺资产/能力 | **11 项** → 第二批候选（§5） |
| DEV-06 | 由「四 Protocol 无实现」**收窄为**「三条 scoped pass + 两条 partial + 六项生产缺口」；状态仍 `open`（§4） |
| 本轮实跑 | 2 个 gate，均 exit 0（§6.1）；未跑 G3/G4/G5/G5H/G6 重型回归 |
| 是否 gate 全绿 | **否**。本轮只证明 G0 静态 validator 与 G1 closed-vector runner 在当前候选上通过；其余 gate 结论全部沿用历史绑定，未重跑 |

---

## 2. 文档写集与冻结边界

### 2.1 本轮实际写入（均 uncommitted）

| 文件 | 动作 | 原因 |
|---|---|---|
| `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` | **新建** | G0 主台账与 G0 conformance 被冻结索引，不能改（见 §2.2） |
| `docs/reviews/v29-g1-deviation-ledger.md` | 追加 §8 + D2/D10 的 2026-12-28 更新句 | G1 侧继承引用 |
| `docs/reviews/v29-g1-r-deviation-ledger.md` | DEV-06 行回写 + 新增 §2.1 正文 + §6 对账 | **本任务关键交付** |
| `docs/reviews/v29-g1-r-conformance-matrix.md` | 「Cordis 四端口」行补充 + 未关闭项重写 | 与 DEV-06 回写一致 |
| `docs/reviews/v29-g3-deviation-ledger.md` | 追加 §A5 | 计数坐标、向量分母、已接受残余 |
| `docs/reviews/v29-g3-conformance-matrix.md` | 追加 §A5 | 同上（矩阵侧） |
| `docs/reviews/v29-g3s-deviation-ledger.md` | 追加 §A5 | D-G3S-01/02 后继状态 |
| `docs/reviews/v29-g4-deviation-ledger.md` | 追加 §A5 | 归属说明 + S0–S3 计数 + D-G4-03…08 指向 |
| `docs/reviews/v29-g4-conformance-matrix.md` | 追加 §A5 | 归属说明 |
| `docs/reviews/v29-a5-g0-g4-ledger-recon-delivery-2026-12-28.md` | **新建** | 本交付 |

全部为追加式或行级替换，未删除任何历史段落。

### 2.2 明确禁止写入的文件（及其冻结机制）

| 文件 | 冻结机制 | 后果 |
|---|---|---|
| `docs/reviews/v29-g0-deviation-ledger.md` | `docs/designs/v29-g0/validation-summary.json` 的 `digests.reviews` 逐文件摘要 | 改动会让 `validate_g0_artifacts.py` 的 `freeze_index_digests` 从 42/42 掉到 41/25 → G1 静态预检红 |
| `docs/reviews/v29-g0-conformance.md` | 同上 | 同上 |
| `docs/reviews/v29-reference-asset-map.md` | 同上 | 同上 |
| `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md` | `v29/exec/accept.py` 的 G3 closeout 冻结来源列表（digest 参与 source binding） | 改动会让 G3 closeout 的 `source_digest` 与历史 receipt 不再一致 |
| `docs/reviews/v29-g1-conformance.md` | `v29/migrations.py` 的 artifact key `…#section10-schema-text` 与 §10 段摘要 | 改动会破坏 G1 receipt 的 15 条 artifact digest 绑定 |
| `docs/reviews/v29-g0-reference-freeze.md` | `v29/migrations.py:124` `FREEZE_INDEX_PATH` | 改动会破坏 freeze index 自绑定 |
| `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md` | canonical section digest `a2a3c2ac…` | 改动会破坏该 snapshot 的 self-digest |
| `v29/migrations.py`、registrar、registry 测试、manifest、`v29/README.md` | 共享写集（计划 §2） | 不在 A5 写集；若确需改动，见 §7 的未应用 patch |

对这些文件需要补的内容，以**未应用 patch** 形式给在 §7。

---

## 3. 逐条对账表

列含义：**现状** → **本次补的引用/状态** → **依据（文件:行）**。

### 3.1 G0（10 条）

| # | 条目 | 现状（主台账原状态） | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 1 | **D1** 技术冻结索引与 scope | open；五份合同/artifact sets/评审记录仍 candidate，未签认 | 补：技术冻结索引与 scope 可机读核对——`validation-summary.json` 为冻结索引，本轮实跑 `freeze_index_digests: 42/42`、`freeze index self-indexed=False`、`digests.reviews` 恰 3 份；签认已由治理重置移出执行门槛。**状态保持 open**，不宣称 freeze 生效 | `v29-g0-deviation-ledger.md:7`；`docs/designs/v29-g0/validation-summary.json`；`v29-personal-governance-reset-2026-12-16.md`；本轮实跑 §6.1 |
| 2 | **D3** SQL scope | closed_artifact；34 = 32 public + 2 helpers；不含 owner approval、PG parse/execution | 补 scope 再界定：G1 用同一批 object/type/index/GRANT/search_path 名在 PG 18.4 实跑落地，`AM-SEARCHPATH-001` 证明 34 函数 exact `proconfig`；但 G0 自身仍未执行 migration。**主台账行不改写** | `v29-g0-deviation-ledger.md:9`；`v29-g1-r-conformance-matrix.md:36`；`v29-g0-conformance.md:17` |
| 3 | **D2** 48 向量 / 5 closed / 8+35 分区 | open_partially_reduced；`executable:false`、无 runner、`ES-CANON-001` golden 未 pin | 补：三项**均已过期**——runner 存在（`v29-g1-vector-runner-v1`）；`ES-CANON-001` golden 已 pin；本轮实跑 `executable closed set 5/5`、gate `cases=37; vectors_pass=5`。**剩余 43 行（8 partial + 35 later_gate）仍 not_run** | `v29/g1_vector_runner.py:138,141`；`docs/designs/v29-g0/vectors/manifest.json:82`；`v29-g1-deviation-ledger.md:215-219,227-228`；本轮实跑 §6.1 |
| 4 | **D4** V25 vendored 逐文件清单 | open | 补：G3 已补三份逐文件 port ledger（source/target sha256）；S2/S3/S4 有 76/68/36 reference tests。**仍缺**其余 V25 资产 disposition + owner freeze | G0 addendum §2；`v29-g3-conformance-matrix.md:51-53`；三份 `v29-g3-*-port-ledger.json` |
| 5 | **D5** working-tree digest baseline | open | 补：无后继实现；本轮基线为干净 checkout `5fd13885`，但未把 freeze digest 重算为 commit baseline；`v29/migrations.py` 属 contract v2 允许的 controlled exception | G0 addendum §2；`v29-g4-conformance-matrix.md:26-28` |
| 6 | **D6** JS/TS zero-import | open（G6 风险保持开放） | 补：G6 JS/TS S1 `NO-GO`、S3 `INCONCLUSIVE`；2026-12-28 用户选择 B 口径，`D-G6-01` RESOLVED（R-10）。转为「按 B 口径延期」 | `v29-g6-js-ts-verdict.md`；`v29-g6-scope-decision-2026-12-28.md`；`v29-g6-conformance-matrix.md:3` |
| 7 | **D7** W9 committed-branch | open（证据非定理） | 补：无后继实现；`W9-NOT-A-THEOREM` 保持不变，G3 closeout non-claims 同样不把它写成定理。**状态保持 open** | `v29-g1-deviation-ledger.md:352`；`v29-g3-closeout-matrix-2026-12-22.md:49-61` |
| 8 | **D8** 平台/UID/trusted-root | open | 补：trusted-root 已有 scoped 证据（`process_security.rs` + 13 例）；**仍缺**平台矩阵与 owner/child UID；lane 限 macOS POSIX | `v29-g3-conformance-matrix.md:56`；`v29-g3-closeout-matrix-2026-12-22.md:60` |
| 9 | **D9** receipt/coverage schema | open（只有 v0 框架） | 补：逐 gate 局部 schema 已存在（G1 v2/v3、G2 v1、G3 v1 + closeout v2）；**全量对照仍缺** | `v29-g1-deviation-ledger.md:316-326`；`v29-g1-r-deviation-ledger.md` §6.2 DEV-05；`v29-g3-closeout-matrix-2026-12-22.md:38` |
| 10 | **D10** 只做过静态机检 | open_reduced；旧 addendum 称「G5–G8 仍未执行」 | 补：该表述**已过期**——G5/G5H/G6 已执行并有机读坐标，G7 未执行；`0006` 保留洞保留 | G0 addendum §3；`v29/migrations.py:186-188,221,260-261`；`runtime_manifest.json:23`；`v29-g5-admission-conformance-matrix.md:31`；`v29-g6-conformance-matrix.md:3-10` |

### 3.2 G1 / RP-07R（3 条）

| # | 条目 | 现状 | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 11 | **G1 继承 D2、D4–D10** | G1 ledger §5 非关闭声明 + §6/§7 两个 addendum 均不关闭任一条 | 补：新增 §8，逐号给后继坐标，并明确 **RP-07R 的 receipt `deviations` 数组仍是精确 8 项**，因此必须逐号引用、不能合并成「D2–D10 全部解决」 | `v29-g1-deviation-ledger.md` §8.1–§8.2（新增）；原 `:335` 的 deviations 数组 |
| 12 | **RP-07R 两个非文件 artifact key** | 只校验存在与 digest 形状，未独立重算 | 补：列为仍 open 的残余（§8.3）；不进第二批（属加固，不是缺资产） | `v29-g1-deviation-ledger.md:353`；新增 §8.3 |
| 13 | **RP-07R broader scratch-cluster path hardening** | 仅覆盖 receipt/coverage 私有 JSON 写路径 | 补：列为仍 open（§8.3） | `v29-g1-deviation-ledger.md:293`；新增 §8.3 |

### 3.3 G1-R（8 条）

| # | 条目 | 现状 | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 14 | **DEV-01** owner signoff | open_owner_signoff | 补：**保持 candidate**；治理重置把签认移出执行门槛，故不作为 A5 阻塞项，也不改写为 gate pass | `v29-g1-r-deviation-ledger.md:23`、§6.2 |
| 15 | **DEV-02** 执行路由偏差 | recorded | 补：保持 recorded（历史事实） | `:24` |
| 16 | **DEV-03** frozen-registry 测试修正 | corrected | 补：保持 corrected | `:25` |
| 17 | **DEV-04** v7 / `schema_v2.sql` | covered（2026-12-21） | 补后继确认：version 7 已在 `g3`/`g4`/`g5`/`g5h` 各 profile 链内（本 worktree 打印 `g3=(1,2,3,4,5,7,8)`） | `:26`、§6.2；`v29/migrations.py` profile 元组 |
| 18 | **DEV-05** receipt/coverage 分区 | covered（2026-12-21） | 补后继分版：G2 `v29-g2-receipt-v1`/`-coverage-v1`；G3 `v29-g3-receipt-v1`/`-coverage-v1` + closeout v2；G1-R v3 保持历史 | `:27`、§6.2；`v29-g3-closeout-matrix-2026-12-22.md:38` |
| 19 | **DEV-06** 四 Protocol | open；写作「四 Protocol 无实现」 | **回写**：改为「Protocol 层仍是骨架 + M2 已交付四个真实 adapter」，判定三条 scoped pass / 两条 partial，并列出六项生产缺口。**状态仍 open** | 见 §4 正文；`v29-m2-conformance-matrix-2026-12-24.md:9-27,54-61`；`v29/cordis/ports.py:659-689`；`v29/tests/test_session.py:286-311` |
| 20 | **DEV-07** session structural profile | covered（2026-12-21） | 补后继确认：`test_session.py` 44 与 `--profile g1-r` 44 | `:29`、§6.2；`v29-g4-conformance-matrix.md:62` |
| 21 | **G1-R 继承 D2/D4–D10** | §1 表逐号继承 | 补：§6.1 逐号给 2026-12-28 后继坐标 | `:6-17`、新增 §6.1 |

### 3.4 G3（6 条）

| # | 条目 | 现状 | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 22 | **24 gates / 1213 cases** | 冻结 HEAD `47deacf` A/B 双跑 | 补坐标：`47deacf` 为 closeout 分母；`298279b` 为文档后验证 HEAD；两条 run id 与 receipt/coverage digest 已在台账；**不与 `26/1318` 互换** | `v29-g3-deviation-ledger.md:5-12`；`v29-g3-closeout-matrix-2026-12-22.md:7-16`；新增 §A5.1–A5.2 |
| 23 | **aggregate 19/19** | 冻结字节 A/B | 补：19 = 15 G3 项 + 4 G4 项（`g4_agent_loop`、`g4_agent_loop_live`、`g4_terminal_barrier`、`g4_terminal_barrier_live`） | `v29-g4-conformance-matrix.md:19-21,63`；新增 §A5.1 |
| 24 | **GC-01…GC-11** | B run 全 pass | 补：GC-09/10/11 为 active pass；GC-05…GC-08 保留 scoped production qualifier，closeout pass ≠ 生产就绪 | `v29-g3-closeout-matrix-2026-12-22.md:26-40`；新增 §A5.1 |
| 25 | **向量 21/0/2** | `pass=21 / not_run=0 / deferred=2` | 补：两条 deferred 点名 `OA-CANCEL-001`（defer G4/G8）、`OA-RESTORE-001`（defer G8）；21 条 required lanes 清单给全 | `v29-g3-closeout-matrix-2026-12-22.md:42-47`；`v29-g4-deviation-ledger.md:329-334`；新增 §A5.1 |
| 26 | **D-G3-01a/01b** | 均 accepted | 补：保持 accepted；R2/F7 只在 private trusted-clock contract 内关闭；不重开 | `v29-g3-deviation-ledger.md:16-24,111-128`；新增 §A5.3 |
| 27 | **四条已接受 mutation 残余** | `171 cases / 80 mutants killed / 4 accepted residual` | 补精确 ID：`B5-rust-missing-permit-custody`、`owner-boundary-ack-no-action`、`owner-unprivileged-role`、`owner-repeat-intent-no-action`；并记录「删除残余或丢 anchor 视为 validation failure」 | `v29/tests/check_g3_d_g3_01_mutations.py:247-255`；`v29-g3-conformance-matrix.md:55`；新增 §A5.3 |

### 3.5 G3s（3 条）

| # | 条目 | 现状 | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 28 | **D-G3S-01** slot/phase 只在 host | accepted | 补：无后继实现——catalog 最大版本 25，无 slot_layers / CHECK 步骤；需 ≥9 新版本 + 新 profile，version 6 仍留 wasm | `v29-g3s-deviation-ledger.md:5-13`；新增 §A5；`v29/migrations.py:221` |
| 29 | **D-G3S-02** 无 `teardown_safe` 分类器 | accepted（scope interpretation） | 补：G3/G4/G5 都未引入该调用类；G4 `teardown_uncertain` 恢复只按原资源身份重查，不构成 classifier | `v29-g3s-deviation-ledger.md:15-29`；新增 §A5；`v29-g4-deviation-ledger.md:85-93` |
| 30 | **G3s 63 static / 277 live** | green 基线 | 补：作为 G3s 唯一绿色基线引用，不扩大为 SQL 级强制 | `v29-g3s-conformance-matrix.md:12-13`；新增 §A5 |

### 3.6 G4（7 条）

| # | 条目 | 现状 | 本次补的引用/状态 | 依据 |
|---|---|---|---|---|
| 31 | **归属说明**（ledger/matrix 混入 G3 冻结记录） | 未说明 | 补：明确 ledger `:3-12`/`:299-371` 与 matrix `:41-50` 都是 **G3 的** closeout 记录；G4 无 GC 编号，其证据是 S0–S3 与 `G4-AL-*`/`G4-TB-*` | `v29-g4-deviation-ledger.md:3-12,299-371`；`v29-g4-conformance-matrix.md:41-50,303-334`；新增 §A5.1 |
| 32 | **S0–S3 计数** | 分散记录 | 补：static 21/9、live 102/43、`test_session` 44、aggregate 4 项；并标 `22/632` 是 G4 closeout 时点的 G3 计数 | `v29-g4-conformance-matrix.md:60-63`；新增 §A5.2 |
| 33 | **D-G4-03/04/05/06/07/08** | 六项均 open | 补：逐项给现行边界 + 待补能力 + 后继指向 B6；`D-G4-07` 明确**按产品范围延期**、与 G8 stream wake 各自验收。**不改任何状态** | `v29-g4-deviation-ledger.md:52-125`；新增 §A5.3–A5.4 |

---

## 4. DEV-06 回写正文（本任务关键交付）

> 回写位置：`docs/reviews/v29-g1-r-deviation-ledger.md` §2.1（正文）与 DEV-06 表行。
> 下面是与该文件一致的正文副本，供本交付独立阅读。

### 4.1 结论

`G1R-DEV-06` 的 2026-12-21 表述「Cordis 四 Protocol 仍只有类型骨架 … 仍未实现」**已不成立**。准确表述是：

- **Protocol 层仍是骨架**：`v29/cordis/ports.py:659`–`:689` 的 `CordisCommandPort`、`CordisQueryPort`、`CordisDriverPort`、`CordisSessionCommandPort` 仍是 `typing.Protocol` + `...` 方法体；`v29/tests/test_session.py:286`–`:311` 的 `check_cordis_port_protocols()` 仍断言这一点。
- **实现层已存在**：M2 在**独立模块**交付了四个绑定这些 Protocol 形状的真实 adapter，并明确「不改四 Protocol」（`docs/plans/v29-m2-cordis-ports-real-authority-2026-12-24.md:9`）。
- **判定**：`CordisCommandPort.execute`、`CordisQueryPort.query`、`CordisSessionCommandPort.send` 为 **pass（scoped）**；`CordisDriverPort.prepare`、`CordisDriverPort.finish` 为 **partial**。
- **状态仍 open**：六项生产缺口未消；且没有后继 gate 把 G2 的 `G2-PORT-PROTOCOLS` 行从 `not_run` 升级为 `pass`。

### 4.2 已有实现与真实 authority

| Protocol / 方法 | 生产实现 | 真实 authority | 判定 |
|---|---|---|---|
| `CordisCommandPort.execute` | `v29/cordis/sql_command_port.py::SqlCommandPort` | 唯一 `v29_cordis.advance(uuid, bytea)` | pass（scoped） |
| `CordisQueryPort.query` | `v29/cordis/sql_query_port.py::SqlQueryPort` | 独立 `v29_readonly` observer 上的固定参数化 SELECT | pass（scoped） |
| `CordisSessionCommandPort.send` | `v29/runtime/sql_session_port.py::SqlSessionPort` | G4 `session_start/poll/wait/cancel/steer/respond` 六函数 | pass（scoped） |
| `CordisDriverPort.prepare` | `v29/runtime/cordis_sql_driver.py::SqlCordisDriverPort.prepare` | `g4v2` `advance_v2` claim + READ COMMITTED 同锁可见性重读 | partial |
| `CordisDriverPort.finish` | 同类 `finish` | `advance_v2` / frozen `advance` 的 typed legacy settlement | partial |

`refresh` 不属于这四个 Protocol；旧 `CordisSqlDriver` 与 RuntimeWorker 调用路径不变（`v29-m2-conformance-matrix-2026-12-24.md:27`）。

### 4.3 受验证范围（已证）

| Protocol | 已证内容 |
|---|---|
| `execute` | 三 command kinds、五 reconcile actions、canonical/base64、ID 本地推导 + SQL 重验、replay/conflict/deferred、rollback/commit unknown；不恢复 28-method API |
| `query` | 仅 `command_receipt` 与 `current_run` 两个点查；subject 从已认证 writer 绑定；missing 与不可见同字节 |
| `send` | 六动词 literal SQL whitelist；原 bytes/回包；SessionBinding/receipt 仍在 SQL；不新增第七动词或第二 authority |
| `prepare` | 真实 model/tool claim、竞争、no-work/refused、projection-only 恢复交接 |
| `finish` | 仅显式 legacy/no-V25 lane；`responded_ok`/`responded_error`/`send_uncertain`；`known_not_sent` 零 settle 且拒绝 |

Gate 证据（M2 收尾矩阵，最终代码基线 `f198b9c`，全部 exit 0）：`test_m2_port_boundary.py` 210；`test_m2_command_port.py` 195 static / 186 live（live 总 385）；`test_m2_query_port.py` 603 / 61；`test_m2_session_port.py` 357 / 87；`test_m2_driver_port.py` 258 / 187。live 使用 disposable PostgreSQL 18.4 + FakeProviderGateway，**无真实 provider/network IO**（`v29-m2-conformance-matrix-2026-12-24.md:31-44`）。

### 4.4 生产缺口（仍未满足）

1. **Query 只覆盖两个点查**：无任意 scope/fiber/episode/contribution/pin/run 历史查询；不声称 RLS 或通用资源 ACL。
2. **`prepare` 不证明 provider send**：无 V25 permit/owner 接线、无 descriptor-bearing claim、无其余 effect kinds；live deferred 路径不可达。
3. **`finish` 只覆盖显式 legacy/no-V25 lane**：production V25 durable result finish、projection-only finish、arbitrary envelope、known-not-sent 投影均未覆盖。
4. **Run-level owner lane 隔离靠 trusted composition root 断言**：bridge 只能使 lane 不可变、绑定 handle、做 SQL no-obligation recheck，不能自证部署永不混用 projection/legacy owner。
5. **`refresh` 不在四 Protocol 内**。
6. **不声称** exactly-once、multi-host、universal clock、独立 lease provenance、general-purpose PostgreSQL `LedgerPort`。

---

## 5. 第二批候选（真正缺资产/能力）

| ID | 缺什么 | 需要什么权威 | 验收条件 | 计划落点 |
|---|---|---|---|---|
| **A5-B1** | G0 D2 的 43 行（8 `g1_partial` + 35 `later_gate`）没有 executable fixture/golden 与 runner 入口 | G0/G1 后续 gate 计划；逐 gate 的 harness 归属 | 每行有 `executable:true` 合同条目 + runner identity + 实际 pass 记录；分区从 5/8/35 收敛且不静默降级 | §4 **B1** |
| **A5-B2** | G0 D4 其余 V25 资产的 vendor/consult/retire 逐项 disposition 与 owner freeze | V25 资产 owner 裁决 | 全量 per-file path/digest + disposition 表；`compose_v25_exec.py --check` 复核通过 | B1/Deep Plan |
| **A5-B3** | G0 D5 的 commit-baseline freeze digest | 冻结变更流程（含 validation-summary 重算） | 在干净提交上重算 digest 并完成一次显式 G0 freeze 变更 | 未列入计划，需单独立项 |
| **A5-B4** | G0 D8 平台矩阵 + owner/child UID + trusted-root 检查单 | 部署范围决策 | 平台矩阵冻结；非 macOS POSIX lane 有实跑证据；UID 方案成文 | §4 **B2** |
| **A5-B5** | G0 D9 全量 per-gate receipt/coverage JSON Schema + examples（G5/G5H/G6/G7 未纳入） | 各 gate owner | 每 gate 有机读 schema 与示例，且能校验真实 receipt | B2 相邻 |
| **A5-B6** | G3 `OA-CANCEL-001`（operator reread/cancel）与 `OA-RESTORE-001`（restore/dispatch-reopen）两条 deferred 向量的产品能力 | G4/G8 authority 与 operator 交互契约 | 两条 lane 从 `not_applicable_for_g3` 转为可执行并通过；GC-05 的 production qualifier 相应更新 | §4 **B5** |
| **A5-B7** | G3 GC-07 的 crash-before-op31 重建、完整 reconciler/worker、general provider shapes、multi-host durability；GC-06 的非 macOS/多主机 | 生产恢复与部署权威 | 各条独立 lane + 崩溃窗口证据；不得用现有 scoped lane 外推 | §4 **B5** / B7 |
| **A5-B8** | G3s `D-G3S-01` 的 SQL 级 slot/phase 强制（需 ≥9 新版本 + 新 profile，`slot_layers` 或 CHECK） | 迁移写集（共享文件，须协调者串行） | 新版本 additive migration + 新 profile + 直接 SQL 旁路负例全部 fail-closed | §4 **B8** |
| **A5-B9** | G4 `D-G4-03`/`04`/`05`/`06`/`08`（交互起源、request 历史、`barrier_resolve`、`run_start` lineage、模型产出 waiting interaction） | 产品交互范围 + G2 单写者边界 | 逐项 Deep Plan 切片 + 矩阵；保持 G2 单写者 | §4 **B6** |
| **A5-B10** | G4 `D-G4-07` LISTEN/NOTIFY 订阅 | 产品范围（已明确延期） | 重连与提示丢失后的权威重读证据；与 G8 stream wake 分别验收 | §4 **B6** / C1 |
| **A5-B11** | G1-R DEV-06 剩余生产缺口（真实 owner/permit 接线、descriptor-bearing claim、production V25 finish、通用 query/ACL、run-level lane 隔离自证） | G2/G5H 生产接缝权威 | 各缺口有独立 lane + 负例；G2 `PORT-PROTOCOLS` 行按其自身 evidence gate 升级 | §4 **B3** / B4 |

**不进第二批**（属加固而非缺资产）：RP-07R 两个非文件 artifact key 的独立重算、broader scratch-cluster path hardening；这两项在 G1 ledger §8.3 保留为 open 残余。

---

## 6. 本轮实跑记录

### 6.1 实跑（argv + 退出码）

```bash
# 1) G0 静态 artifact validator（无 DB）
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH \
  /Users/wxl/Projects/pg-agent/.venv/bin/python docs/designs/v29-g0/validate_g0_artifacts.py
# exit 0
# overall_status=pass
# vector_coverage: pass: source contracts 48/48, manifest declared 48/48, family entries 48/48; exclusions 0
# vector_digests_and_invariants: pass: 48/48 vector digests match; executable closed set 5/5; 0 candidate-invariant failures
# freeze_index_digests: pass: 42/42 required indexed artifact digests match; freeze index self-indexed=False
# sql_static_artifacts: pass: 34 CREATE FUNCTION = 32 public + 2 internal helpers

# 2) G1 closed-vector runner gate（scratch PostgreSQL 18.4）
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH \
  /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_g1_vector_runner.py
# exit 0
# [passed] v29 g1 vector runner checks; cases=37; vectors_pass=5;
#          execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978
```

`execution_sha256` 与 `v29/exec/accept.py` 的 `FROZEN_G1_SHA`、`v29-g4-conformance-matrix.md:24` 记录的 `f931811e…` 逐字符相同。

Cleanup：runner 内部 `ScratchCluster.create(run_id, "vector-main")`（`v29/migrations.py:2507`），运行结束 `v29/.scratch/pg/` 为空、`cleanup_ok=true`、`cleanup_entries=9`；无残留 postmaster。

**未实跑**：G3 24-gate 回归、G4 static/live、G5/G5H/G6 各 gate。这些需要 Rust toolchain 与多轮 scratch PG，且会改变候选绑定；本轮不重跑，其结论全部按历史绑定引用，**不**写成当前候选的 gate pass。

### 6.2 环境前置（根因 + 未应用 patch proposal）

**根因。** `v29/environment_policy.py` 的 `child_environment()` 是 fail-closed 白名单，会剥离 `UV_*`。`v29/migrations.py` 内部以 `uv run --frozen python …` 启动子步骤；在隔离 worktree 中该 `uv run` 会尝试解析 `../pgembed` 并联网下载，必然失败。因此需要把已安装好的项目解释器转交给 `uv`。

**本轮用的 shim（已存在，非本轮新增）：**

```bash
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH
```

该 shim 只把 `uv run [--frozen|--no-sync] python <args>` 转交到已装好的项目解释器；其他 `uv` 调用一律 `exit 97`，避免任何联网解析。

**未应用 patch proposal（不在 A5 写集，交协调者裁决）：**

```diff
--- a/v29/environment_policy.py
+++ b/v29/environment_policy.py
@@
 def child_environment(...):
-    # fail-closed allowlist; UV_* stripped
+    # fail-closed allowlist; UV_* stripped, except a read-only,
+    # pinned passthrough for UV_PROJECT / UV_NO_SYNC / UV_OFFLINE
+    # so nested `uv run --frozen python` resolves the existing
+    # project interpreter instead of fetching ../pgembed.
```

理由：`environment_policy.py` 是共享安全面，A5 不改动；若后续任务需要频繁实跑 v29 gate，建议由协调者以窄 patch 形式引入上述只读透传，并在 G3 回归中验证它不改变 `execution_sha256` 与 G1/G2 冻结绑定。

---

## 7. 待回写各 gate ledger 的未应用 patch 内容

以下三份文件被代码/gate 摘要冻结，A5 未改动；需要在其中补的同类说明以 patch 形式给出（上下文行均在文件末尾附近，可直接追加）。

### 7.1 `docs/reviews/v29-g0-deviation-ledger.md`（冻结：`digests.reviews`）

```diff
--- a/docs/reviews/v29-g0-deviation-ledger.md
+++ b/docs/reviews/v29-g0-deviation-ledger.md
@@
 ## 禁止误读
+
+> **2026-12-28 A5 对账指针。** 本表行状态保持原样（本文件被
+> `docs/designs/v29-g0/validation-summary.json` 的 `digests.reviews` 冻结索引，
+> 改动会使 `validate_g0_artifacts.py` 的 `freeze_index_digests` 检查失败）。
+> D2 的「无 runner / `ES-CANON-001` golden 未 pin」与 D10 的「G5–G8 仍未执行」
+> 两项已过期，后继事实见
+> `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md` §2 与 §3。
```

若采纳，必须同时更新 `docs/designs/v29-g0/validation-summary.json` 中该文件的摘要并重算 freeze index；那是一次显式 G0 freeze 变更。

### 7.2 `docs/reviews/v29-g0-conformance.md`（冻结：`digests.reviews`）

```diff
--- a/docs/reviews/v29-g0-conformance.md
+++ b/docs/reviews/v29-g0-conformance.md
@@
 ## 结论
+
+> **2026-12-28 A5 对账指针。** 第 1、2、6、7、8 行中「未 pin / 无 runner /
+> receipt-coverage 仅 v0 / G5–G8 未执行」的表述已被后继 gate 部分覆盖；
+> 见 `docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-28.md`。
+> 本文件状态列不改写（冻结索引）。
```

### 7.3 `docs/reviews/v29-g3-closeout-matrix-2026-12-22.md`（冻结：`v29/exec/accept.py` 来源列表）

```diff
--- a/docs/reviews/v29-g3-closeout-matrix-2026-12-22.md
+++ b/docs/reviews/v29-g3-closeout-matrix-2026-12-22.md
@@
 ## 4. Binding non-claims
+
+> **2026-12-28 A5 坐标说明。** 本文件的 `24 gates / 1213 cases`、aggregate `19/19`、
+> vector `pass=21 / not_run=0 / deferred=2` 是 frozen HEAD `47deacf` 的 G3 closeout 分母。
+> 后继 `gates=26 cases=1318` 是 D-G2-17 v3 contract 之后的保护性基线
+> （`docs/reviews/v29-g5-admission-conformance-matrix.md:31`），两套分母不可互换。
+> 两条 deferred 为 `OA-CANCEL-001`（G4/G8）与 `OA-RESTORE-001`（G8）。
+> 本文件 digest 参与 G3 closeout 的 source binding，故此处只给未应用 patch。
```

**注意**：该文件 digest 参与 `v29/exec/accept.py` 的 `source_digest` 绑定，采纳上述 patch 会使历史 closeout receipt 的 source binding 不再逐字节匹配；若确需采纳，应按 G3 的证据变更流程重跑 closeout 并保留旧 receipt。

---

## 8. 未做与边界

- **未做**：任何缺失资产/能力的实现（全部转 §5 第二批）；任何代码改动；任何 commit/push；对共享写集（`v29/migrations.py`、registrar、registry 测试、manifest、`v29/README.md`）的修改。
- **未重跑**：G3/G4/G5/G5H/G6 gate。其计数与结论均按历史绑定引用，标注了时点与分母。
- **不声称**：文档对账等于 gate 全绿。本交付只主张「G0 静态 validator 与 G1 closed-vector runner 在当前候选上 exit 0」这一条实跑事实，其余全部是引用对账。
- 历史 signoff / owner-approved 字样按 `AGENTS.md` 与 `v29-personal-governance-reset-2026-12-16.md` 只作历史事实读，不构成本轮执行审批。
