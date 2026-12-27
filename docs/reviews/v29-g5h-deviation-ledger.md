# V29 G5H Deviation Ledger

**状态：** 偏差台账（G5H 尚未成为 gate PASS；本文件只记录已发生的偏差与处置）。  
**基线：** `main` / `08e9e5b8`。

| ID | 偏差 | 证据 | 处置 | 状态 |
|---|---|---|---|---|
| **D-G5H-01** | MoonBit S1 准入先 **NO-GO**（M4 同实例 OOB），后经 H5b 修复 allocator 与 post-return 转为 **条件 GO**。 | H5：`docs/reviews/v29-h5-moonbit-report.md`；H5b：`docs/reviews/v29-h5b-moonbit-report.md`；`v29/.scratch/h5b-moonbit/runs/repeat-final.json`、`runs/t4-fixed2/summary.json` | H5b：同实例 20×1 MiB 20/20、内存恒定 4,980,736 B；两轮 digest 一致；G5 120/120。条件：allocator 补丁固化、`cabi_post_step` 必需、记录上游 `mizchi/moon_component 0.5.7` 缺陷。 | **resolved（条件）** |

**备注：**

- 该偏差不改变 G5 的既有证据与 production 状态。
- 该偏差不改变 G6 的 zero-import core 语言矩阵；G6 首批为 C17/Rust/MoonBit（MoonBit 条件准入）。
- 重新准入条件已满足：allocator 补丁 + post-return；后续 MoonBit/上游升级须重跑 M4b/M5/M7。

---

## H0 Addendum（2026-12-27）

**H0 口径声明（2026-12-27 更新）：** 用户明确裁决 **MoonBit 作为 harness 语言接入**，S1 语言集为 **C17 + Rust + MoonBit**（MoonBit 条件准入）。证据链：H5 历史 NO-GO（同实例 OOB）→ H5b 修复 allocator 与 `cabi_post_step` 后条件 GO（`docs/reviews/v29-h5b-moonbit-report.md`）→ H5c 落地 `v29/wasm/languages/moonbit/**`，`build.sh` 退出 0、两轮 digest 一致、C1/C2 破坏性校验 fail-closed（`docs/reviews/v29-h5c-moonbit-landing-report.md`）。`D-G5H-01` 记为 resolved（条件），`D-G5H-10` 关闭；H5 报告的 NO-GO 作为历史记录保留，不删除。条件：补丁模板与 `patches/0001-cabi-allocator.patch` 固化在语言目录；MoonBit/上游升级后重跑 M4b/M5/M7。

**本附录范围：** 只登记 H0 已确认的设计差异、证据链冲突与后续关闭条件；不是新发现的机器失败，不是 gate PASS，不制造 evidence；所有新增条目均未运行机器验证。**证据纪律：** 只引用 HC/HA/PLAN 的合同/计划指针与已跟踪报告、提交；不引用未跟踪 scratch 或未提交 H5 改写作为已提交证据。H0 Addendum 表在既有 `ID / 偏差 / 证据 / 处置 / 状态` 基础上增加 `责任阶段` 与 `关闭条件` 两列，以满足 H0-70 的关闭条件要求；既有 14 行保持原表不变。

| ID | 差异 | 证据 | 处置 | 责任阶段 | 关闭条件 | 状态 |
|---|---|---|---|---|---|---|
| **D-G5H-02** | 上位计划候选模型使用固定阶段序号 P1–P7；HC §8.2 改为连续 `entity_seq`（从 1 开始），阶段目录仅作语义名；固定编号与分支、迟到事实不兼容。 | `HC §8.2 / HC:479-489`；`HC §8.8 / HC:619-635`；`HC §8.6 / HC:557-605` | HC 采用连续 `entity_seq` + 显式 fold；HA 只消费事件事实；H1 实现并验证四分支图、late audit 与 fold。 | H1 | H1 通过连续 seq、四分支图、late audit 与 fold 负例；HM `ATT-02`、`ATT-19–ATT-22` 从 PENDING 取得合格证据。 | documented（H1） |
| **D-G5H-03** | G8-S terminal trigger 按 run terminal 拒绝所有 post-terminal append；Harness 需要 unknown attempt 的 late audit，二者冲突。 | `HA §8.3 / HA:283-319`；`HC §8.7 / HC:607-617`；`HA §13.1 P-04/P-06 / HA:518-520` | 正常 append 继续拒绝；受控 late audit 只写 events、不写 entry、不推进 producer、不覆盖 outcome；仍需 WP0 锁图与 H1 历史绑定/权限联合验证。 | WP0/H1 | WP0 锁图 + H1 late audit 历史绑定/权限 + append-first/terminal-first 两顺序；HM `STR-21`、`STR-22`、`STR-24`、`BAR-13`、`CR-10`、`ATT-17/18` 取得合格证据。 | open（WP0/H1） |
| **D-G5H-04** | G5 `step_receipts` 不含 effect/run/attempt/principal；G5 `check_associations` 为独立检查，不能证明同一执行链或 Cordis 结算；G5 receipt 不含归因。 | `HC §3 / HC:100`；`HC §13.3 / HC:927`；`G5M:105-122`；`T6:118-126` | Host 联合验证 + 唯一事件归因；G5 receipt 只作 execution-only evidence；H2 证明 step receipt ↔ Harness attempt 真实关联。 | H2 | H2 证明真实 receipt↔attempt 关联、联合身份与无伪造结算；HM `G5-07`、`G5-08`、`AUTH-03` 取得合格证据。 | open（H2） |
| **D-G5H-05** | 主设计要求版本化 descriptor、原 effect/observation-domain 约束；当前 G2 append 仅支持 `{op}` closed set；HC 首版收窄为 service/listener `delete_row`、child `dispose_child` + `child_fiber_id`。 | `HC §11.1 / HC:752-763`；`T1:92-96`；`v29/cordis/schema_v2.sql:3340-3400` | 首版显式收窄；migration 18 不扩展 arbitrary descriptor；H3 单独前置变更申请。 | H3 | H3 通过 closed-op、非法 descriptor 拒绝、pin/ownership、失败入债；HM `INV-01–INV-03`、`INV-14`、`INV-19` 取得合格证据。 | documented（H3） |
| **D-G5H-06** | 主设计 §13.4 Create/Modify 路径无 G5H/G8-S 联合行；H0 §16 只登记未来路径，不是授权。 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`；`HC §16.1 / HC:1051-1073`；`HA §11.1 WP0-12 / HA:420`；`HA I-08 / HA:605` | 登记后续 Create/Modify 需求；H0 不编辑 §13.4；H1 前必须正式路径裁决。 | 正式裁决（G0/H1） | G0/H1 正式 §13.4 修订覆盖 G5H/G8-S 路径；HM `BOUND-03`、`MIG-14` 取得合格证据；无授权前禁止生产写入。 | open（正式裁决） |
| **D-G5H-07** | 主计划与 G8-S 对 17/18/probe 的时间点不同；17 可独立安装，18 依赖 17，probe 随真实注册迁移；共享文件串行。 | `HC §12.1 / HC:800-806`；`HA §10.2 / HA:353-361`；`HA §11.2 / HA:422-435`；`HC §12.4 / HC:878` | 冻结 17→18→19 串行；17 独立、18 显式依赖 17；probe 只在真实注册后迁移；WP1/H1 共享文件串行。 | WP1/H1 | WP1 注册 17、H1 注册 18、两轮 accept、probe 18/19、`g5h` profile；HM `MIG-02`、`MIG-03`、`MIG-10`、`MIG-12`、`MIG-13` 取得合格证据。 | open（WP1/H1） |
| **D-G5H-08** | `GatewayDispatch` 未显式携带完整 claim token；`settlement_envelope` 只处理 model/tool；G4→V25 通用生产 composition 未证明；不能把现有 Protocol 形状当已接通。 | `HC §3 / HC:110`；`HC §5.3 / HC:185`；`T6:78-86`；`T1:46` | Host 从可信调用上下文绑定原 token；H2 必须证明 writer 接线与原子组合；无完整 token 不结算。 | H2 | H2 composition 证明 token 绑定、无 stale settlement、无复制 permit；HM `AUTH-07`、`AUTH-10` 与 T6 S4 负例取得合格证据。 | open（H2） |
| **D-G5H-09** | G5 catalog 逻辑 artifact UUID 与主设计 digest 表述不同；HC §5.2 要求 S1 使用实际 catalog UUID，不冒充 SHA-256，不从 UUID 推导 digest。 | `HC §5.2 / HC:166-170`；`HC §6.3 / HC:342`；`G5M:105-122` | 各自保留身份与 digest 域；H2 证明真实 catalog ID、descriptor identity 与 digest 绑定。 | H2 | H2 证明 catalog UUID + descriptor + digest 绑定；HM `DIG-16`、`G5-18` 取得合格证据。 | open（H2） |
| **D-G5H-10** | H5 报告（HEAD）结论 NO-GO；H5b 报告/台账 `D-G5H-01` 为条件 GO；同一 S1 准入存在两条冲突证据链。 | `docs/reviews/v29-h5-moonbit-report.md`（历史 NO-GO）；`docs/reviews/v29-h5b-moonbit-report.md:1-115`；`docs/reviews/v29-h5c-moonbit-landing-report.md:1-10`；`HL:8`；commit `5c2542d3`；`HC §13.2 / HC:915` | 2026-12-27 用户裁决：接受 H5b/H5c，**MoonBit 作为 S1 第三语言条件准入**；H0 文档同步修订 HC §13、HA §1.1、HM `LANG-*`；H5 历史 NO-GO 保留为历史记录，不删除、不改写。 | 用户/H0 | 已完成：HC/HA/HM/HL 与主计划统一为 C17+Rust+MoonBit（条件）；后续仅在补丁失效、升级重验失败或同实例 OOB 复现时重新打开。 | resolved（用户裁决 2026-12-27） |

### 逐条判定

#### D-G5H-02 — 固定阶段序号 vs 连续 entity_seq

- **判定：** 这是 HC 对候选模型的显式细化，不是机器测试失败；HC §8.2 已改为连续 `entity_seq`，并要求显式 fold，不能保留固定编号与连续序号两种互斥规则。
- **证据链：** `HC §8.2 / HC:479-489`；`HC §8.8 / HC:619-635`。
- **处置：** H1 实现连续 seq、四分支图、late audit 与 fold；HA 只消费事件事实。
- **关闭：** H1 对应 HM `ATT-02`、`ATT-19–ATT-22` 从 PENDING 取得合格证据；当前 documented（H1）。

#### D-G5H-03 — G8-S terminal 拒绝 vs late audit

- **判定：** 这是 G8-S 与 Harness 的接口冲突，不是已发生的机器失败；HA §8.3 已裁决“正常 append 拒绝、受控 audit events-only”，但锁图与历史绑定/权限仍需联合验证。
- **证据链：** `HA §8.3 / HA:283-319`；`HC §8.7 / HC:607-617`；`HA §13.1 P-04/P-06 / HA:518-520`。
- **处置：** WP0 审计锁图，H1 证明 late audit 历史绑定、权限与两种并发顺序；audit-only 不写 entry、不推进 producer、不覆盖 outcome。
- **关闭：** 对应 HM `STR-21`、`STR-22`、`STR-24`、`BAR-13`、`CR-10`、`ATT-17/18` 取得合格证据；当前 open（WP0/H1）。

#### D-G5H-04 — G5 receipt 不含归因

- **判定：** G5 receipt 是 execution-only evidence，不含 effect/run/attempt/principal；不能把它当 Cordis settlement 或跨语言归因证明。
- **证据链：** `HC §3 / HC:100`；`HC §13.3 / HC:927`；`G5M:105-122`；`T6:118-126`。
- **处置：** Host 联合验证 effect/run/pin/episode/artifact，建立 step receipt ↔ Harness attempt 的唯一事件归因；H2 证明真实关联。
- **关闭：** 对应 HM `G5-07`、`G5-08`、`AUTH-03` 取得合格证据；当前 open（H2）。

#### D-G5H-05 — inverse descriptor 收窄

- **判定：** 主设计的完整 inverse descriptor 超出现有 G2 `{op}` 形状；HC 首版明确收窄为 closed-op，不是已实现完整 descriptor。
- **证据链：** `HC §11.1 / HC:752-763`；`T1:92-96`；`v29/cordis/schema_v2.sql:3340-3400`。
- **处置：** 首版只支持 service/listener `delete_row`、child `dispose_child` + `child_fiber_id`；扩展需 H3 单独前置变更申请，不夹带进 migration 18。
- **关闭：** 对应 HM `INV-01–INV-03`、`INV-14`、`INV-19` 取得合格证据；当前 documented（H3）。

#### D-G5H-06 — §13.4 无 G5H 路径

- **判定：** 主设计 §13.4 没有 G5H/G8-S 联合 Create/Modify 行；HC §16 只登记未来路径，不是 §13.4 授权或 G0 freeze 调整。
- **证据链：** `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`；`HC §16.1 / HC:1051-1073`；`HA §11.1 WP0-12 / HA:420`；`HA I-08 / HA:605`。
- **处置：** 登记后续路径需求，H0 不编辑 §13.4；H1 生产写入前必须逐路径正式裁决。
- **关闭：** 正式 §13.4 修订覆盖 G5H/G8-S 路径；对应 HM `BOUND-03`、`MIG-14` 取得合格证据；当前 open（正式裁决）。

#### D-G5H-07 — 17/18/probe 时间点

- **判定：** 这是迁移时序与共享文件协调差异，不是机器失败；17 必须可独立安装，18 显式依赖 17，probe 只在真实注册后迁移。
- **证据链：** `HC §12.1 / HC:800-806`；`HA §10.2 / HA:353-361`；`HA §11.2 / HA:422-435`；`HC §12.4 / HC:878`。
- **处置：** 冻结 17→18→19 串行；WP1 注册 17、H1 注册 18；共享文件串行；两轮 clean scratch accept。
- **关闭：** 对应 HM `MIG-02`、`MIG-03`、`MIG-10`、`MIG-12`、`MIG-13` 取得合格证据；当前 open（WP1/H1）。

#### D-G5H-08 — GatewayDispatch 未携带完整 claim token

- **判定：** 现有 `GatewayDispatch` 不显式携带完整 claim token，且 G4→V25 通用生产 composition 未证明；不能把 Protocol 形状当作已接通。
- **证据链：** `HC §3 / HC:110`；`HC §5.3 / HC:185`；`T6:78-86`；`T1:46`。
- **处置：** Host 从可信调用上下文绑定原 token；H2 证明 writer 接线、原子组合与 stale 拒绝；无完整 token 不结算。
- **关闭：** 对应 HM `AUTH-07`、`AUTH-10` 与 T6 S4 负例取得合格证据；当前 open（H2）。

#### D-G5H-09 — G5 catalog UUID vs 设计 digest

- **判定：** G5 catalog 逻辑 artifact UUID 与主设计 digest 是不同身份域；HC §5.2 要求 S1 使用实际 catalog UUID，不冒充 SHA-256，也不从 UUID 推导虚构 digest。
- **证据链：** `HC §5.2 / HC:166-170`；`HC §6.3 / HC:342`；`G5M:105-122`。
- **处置：** 各自保留身份与 digest 域；H2 证明真实 catalog ID、descriptor identity 与 digest 的绑定。
- **关闭：** 对应 HM `DIG-16`、`G5-18` 取得合格证据；当前 open（H2）。

#### D-G5H-10 — H5 NO-GO 与 H5b 条件 GO 的证据链冲突

- **判定：** 这是 H5 与 H5b 两条并行证据链的冲突，不是新的机器失败；H0 采用更保守口径，按 NO-GO 冻结 S1。
- **证据链：** `docs/reviews/v29-h5-moonbit-report.md`（HEAD，NO-GO）；`docs/reviews/v29-h5b-moonbit-report.md:1-115`；`HL:8`；commit `5c2542d3`；`HC §13.2 / HC:913-919`。
- **处置：** H0 按 NO-GO 冻结 S1（C17+Rust）；H5b 条件 GO 为待裁决输入；H0 不关闭 `D-G5H-01`；现有 `D-G5H-01` 行按指示原样保留。
- **关闭：** 用户明确裁决；若接受 H5b，只需修订 HC §13、HM `LANG-*` 与 HL `D-G5H-01`/`D-G5H-10`，不需要重开 H0；若维持 NO-GO，则 H5b 记为未准入、S1 不变。当前 open（待用户裁决）。

**H0 Addendum 备注：**

- 本附录不覆盖现有 14 行，不关闭或改写 `D-G5H-01` 的既有证据；`D-G5H-01` 的 `resolved（条件）` 是 H5b 并行记录，H0 不将其作为 S1 准入依据。
- 所有新增条目都是设计差异或证据链冲突，不是新发现的机器测试失败；没有执行任何测试、数据库、gate、provider 或网络。
- 关闭判定以 HM 对应行从 `PENDING` 取得合格机器证据为准；在此之前不得把 documented/open 写成 resolved。
- H5 未提交改写待用户裁决；本附录不读取、不引用、不修改该改写。
| **D-G5H-11** | H2 原为单一里程碑，同时覆盖 `tool_call` 与 host `listener_call`；后者缺已获准的独立 writer 接缝，导致 H2 无法按 todo 机器验收。 | `docs/designs/v29-cordis-harness-contract-2026-12-26.md` §5.5；`v29/runtime/worker.py:72-105`（settlement_envelope 仅 model/tool）；Oracle 裁决 `untitled-chat-9590EC`；`docs/plans/v29-cordis-harness-plan-2026-12-26.md` §7 | 采纳 Oracle A+：H2 拆为 **H2a（tool_call 闭环）** 与 **H2b（listener_call 闭环）**；拆分交付、不拆分合同；H2 总状态仅在两者都 PASS 时为 PASS；H2b 以 listener writer 接缝（P2）为启动前置。 | H2a/H2b | H2a PASS 且 H2b PASS；H2b 未启动或阻塞时 H2 记 INCOMPLETE。 | documented（H2a/H2b 拆分已入计划 §7） |
| **D-G5H-12** | G8-S stream guard 原规则对整个 step 17 拒绝任何 `pg_advisory`，与 HA §7.2 的 append advisory-first 冲突。 | `v29/cordis/schema_v3_streams.sql:223`（`run_stream_append`）；`v29/migrations.py`（guard 收窄）；`v29/tests/test_stream_registry.py`（4 负例） | 收窄为精确白名单：整 step 仅允许一个 `pg_advisory_xact_lock(24,1)`、仅位于 `run_stream_append` 内、且在任何行锁之前；其他函数/位置/第二个 advisory/不同 key 仍拒绝。 | H1-pre | 已由 `test_stream_registry` 4 负例与 `test_stream_append` 789 cases 覆盖；H1 若需新的 advisory 必须再开偏差。 | documented（H1-pre 已实现） |
| **D-G5H-13** | `run_stream_append` 的请求只含六种 stream kind，且 `events.payload` 为 append 描述符、`effect_id` 为 NULL；HA §3.2 的 `harness.inverse_started/inverse_done/torn_down` 无法表达，H1 若直接委托会丢失事件语义。 | `v29/cordis/schema_v3_streams.sql:223-430`；`v29/cordis/stream_ddl_manifest.json`；HA §3.2/§7.4；本任务最终回复 §5.2 | H1 必须二选一：additive 扩展 append 请求（增加业务 event kind/effect_id/payload），或由 migration 18 的窄 writer 自行写完整 Harness event 并只调用 17 的 entry 能力；不得把 append 描述符冒充 Harness 事件。 | H1 | H1 合同评审通过且对应测试落地。 | open（待 H1 裁决） |
| **D-G5H-14** | HC §9.2 把 semantic slot/replay 判定放在 claim 重验之前；H1-02 按任务书实现为 **claim/fence 校验在前**，因此 claim 失效后无法 exact replay 历史事实。 | `v29/cordis/schema_v4_harness.sql`（`harness_event_append`）；HC §9.2；H1-02 最终回复 §5.2 | 当前请求闭集无独立历史授权身份；H2 若需要“claim 失效后 replay”，必须新增只读历史身份或调整判定顺序，并同步 HC。 | H2 | H1-03 已把该顺序写成基线测试；H2 再决定是否加历史 replay 授权。 | documented（H1-03 基线，H2 裁决） |
| **D-G5H-15** | HC §12.2 只列 `event_payload_valid` replacement 与 `harness_event_append`；H1-02 额外实现 `harness_attempt_fold`（18）与 `run_stream_project_entry`（17），用于 D-G5H-13 方案 2。 | `v29/cordis/schema_v4_harness.sql`、`v29/cordis/schema_v3_streams.sql`、两份 manifest | 在 H1-04 同步 HC §12.2/HA §10 的函数清单与 guard 说明；不改变 authority 划分。 | H1-04 | HC/HA 函数清单已更新（HC §12.2、HA §10.3.1）。 | resolved（H1-04） |
| **D-G5H-16** | `GatewayDispatch.context` 当前只含 `run_input/pending_steer/history`，不含 claim token（attempt/fence/owner）与 `episode_id/fiber_id/binding_digest`；`dispatch.input` 也缺 `op` 与业务 `input` bytes。H2a-02 gateway 按合同要求这些字段必填，否则 `stale_claim`。 | `v29/runtime/cordis_sql_driver.py`（`_context`）；`v29/runtime/worker.py`（dispatch 构造）；`v29/runtime/harness_gateway.py`；H2a-02 最终回复 §接线假设 | H2a-03 必须在 driver/composition 层把 `DriverStep.token` 与 claim 行字段并入 context，并提供适配后的 `input`（`key/op/input bytes`）；不得修改 `worker.py` 的对外接口。 | H2a-03 | context 含全部必填字段且 gateway 不再返回 stale；H2a-03 集成测试通过。 | resolved（H2a-03a，adapter 已在 composition 层补齐） |
| **D-G5H-17** | G5H 计划假设 Wasmtime 44.0.0，但 main 的 `v29/wasm/pgagent_wasm/runtime_manifest.json` 现为 **52.0.1**；H2a C17 live G5 复用了 engine-v2 candidate worktree 的 host library/helper（声称与 main 的 `v29/wasm/pgagent_wasm` 逐文件相同）。 | `v29/wasm/pgagent_wasm/runtime_manifest.json`；`docs/reviews/v29-g5h-h2a-c17-report.md` §provenance；commit `2def677a` | H2a 以当前 main 的 52.x 为准；H2a-03c/04 需在报告中记录 engine 版本，并在 H2a-05 统一修订 HC/HA 的 engine 假设；不得静默回退到 44。 | H2a-05 | HC/HA 已写明当前 runtime_manifest 为 52.0.1；H2a live 证据记录版本。 | resolved（H2a-05，HC/HA 已改记 52.x 并注明 44 假设过时） |
| **D-G5H-18（已解决）** | cleanup debt 没有面向 `kind='cleanup'` 的窄 SQL writer；migration 18 不提供通用 debt DML，H3-03 只能消费 `DebtPort` 返回的权威 id。 | `v29/runtime/harness_teardown.py`；`docs/reviews/v29-g5h-h3-closeout.md`；H3-03 最终回复 | 复用已有 Cordis debt writer（若覆盖 cleanup），或新增 additive migration 提供窄 SECURITY DEFINER writer；在此之前 teardown 失败只能进入端口债务，不能独立落库。 | H4 前或独立 | 真实 cleanup debt 落库且有 `debt_id` 回读。 | resolved（migration 20） |
| **D-G5H-19（已解决）** | H3-02/H3-04 的事件绑定（attempt/effect/fence）是合成身份，当前 schema 没有持久化该绑定，也没有对应 writer。 | `v29/runtime/harness_inverse.py`；`test_harness_lifecycle.py`；H3-04 最终回复 | 在 H4 前接真实 event binding，或把绑定持久化纳入后续 additive migration；不得把合成绑定当作生产证据。 | H4 | migration 21 + `HarnessBindingReader.inverse_event_binding` 已落地（17 live）。 | resolved（WP2） |
| **D-G5H-20** | H4-02 的 process transport 是本地 `subprocess` invoker，不是 V25 native owner；frame 协议端到端已证明，但未经过 V25 的 obligation/boundary/evidence/settle 链。 | `v29/runtime/harness_process_runner.py`；`v29/tests/test_harness_process_live.py`；H4-02 报告 | H4-03 必须接 V25 native 或明确把本地 transport 标为非生产；不得把 subprocess 结果当作 V25 settled evidence。 | H4-03/05 | 调查结论：`v29/exec/native.py` 已暴露 `v29_owner_execute` 与 `process_invocation`，但没有 Python harness transport、也没有 run/effect/pin fixture；接线需要 dedicated change。H4 记为 scoped PASS、V25 单列 blocked。 | resolved（H4-06：harness frame 经 NativeOwnerExecute 真实执行，根因是解释器须用 G3 的 fd-capable python） |
| **D-G5H-21** | H2b 的 listener writer 接缝经用户批准后落地为：**复用既有 `advance_v2` 的 listener_call claim/settle**，不新增 migration/表。证据：`v29/cordis/schema_v2.sql:542-551`（listener contract 校验）、`:2649-2697`（listener_call settle 与 result schema）、`advance_v2` 委托 v1。缺口只是 Python 侧没有 listener driver/settlement 路径。 | H2b-00 调查；`v29/cordis/schema_v3_projection.sql:14-29` | H2b-01 实现 listener claim/settle driver（走 `advance_v2`），H2b-02 接 Harness 五模式，H2b-03 测试与 closeout；不新增 migration 21。 | H2b | H2b-03 通过且 listener result schema 与 dispatch debt 可复核。 | resolved（H2b-01/02 落地；writer 仍为 advance_v2） |
| **D-G5H-22（已解决）** | H2b 的 listener claim/settle 与五模式协调器只有单元证据；live claim/settle 需要先构造带 listeners 的 dispatch 行与 listener_call 子行，现有 fixture 没有现成 dispatch 构造器，未做 live 验证。 | `v29/runtime/harness_listener.py`；`harness_listener_coordinator.py`；H2b-03 收口 | 后续补一个 dispatch+listener fixture 或在 G2/G5 现有 dispatch 测试上扩展；在此之前 H2b 记为 **scoped**，不声称 live 五模式。 | H2b 后续 | 已关闭：`test_harness_listener_live.py` 28 live cases（五模式 + error/unknown）。 | resolved（WP1） |

---

## R1 偏差与状态（2026-12-27，G5H 后续里程碑）

> 本节只登记 `v29-g5h-r1`（durable S1 tool dispatch idempotency）的偏差与状态。**不修改、不关闭**上文 `D-G5H-06`（§13.4 路径授权，仍 `open（正式裁决）`）与 `D-G5H-14`（claim-first、claim 失效后不 exact replay，仍 `documented`）。R1 的 replay 规则是 `D-G5H-14` 的实现约束，不是关闭它。依据：R1 PLAN §8.3；review `docs/reviews/v29-g5h-r1-review.md`；closeout `docs/reviews/v29-g5h-r1-closeout.md`。

| ID | 偏差/状态 | 证据 | 处置 | 状态 |
|---|---|---|---|---|
| **R1-00** | 默认 `HarnessGateway.send` 在同一 `(effect_id,attempt,fence)` 上重复执行真实 G5（缺陷基线）；T1/T2 所需的 9 个原语均可用。 | `docs/reviews/v29-g5h-r1-00-transaction-audit.md`；`v29/tests/test_harness_dispatch_repro.py`（`--expect=defect`） | 审计 GO；R1-01..R1-03 据此实现；不改 SQL/不新增 migration。 | resolved（R1-00 PASS） |
| **R1-01** | attempt admission（T1）缺失：此前无持久化唯一准入，slot hooks 只在进程内。 | `v29/runtime/harness_attempts.py`；`test_harness_attempts.py`（306）、`test_harness_attempts_live.py`（127 live，`receipts=0`） | 复用 migration 18 `harness_event_append(prepared)` + `harness_attempt_fold`；决策闭集；caller 不能覆盖派生 attempt id。 | resolved（实现 + live 证据） |
| **R1-02** | 默认 gateway 在无 admission 时仍执行 G5；`send_uncertain` 会被 worker 结算成 unknown。 | `v29/runtime/harness_gateway.py`；`v29/runtime/harness_dispatch.py`；`v29/runtime/gateway.py`（`settlement/replayed`）；`v29/runtime/worker.py`（withheld guard） | 默认 fail closed；仅 `fresh` 进入单事务 T2；非 fresh 全部 `withheld`；worker 只加 guard，不接线。 | resolved（实现 + 单测/live 证据） |
| **R1-03** | 缺少真实 PG/G5 的重复、并发、ACK loss、crash、replay 证据。 | `test_harness_dispatch_live.py`（exit 0，**18/18 PASS**）；`v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json` | 18 行 PASS（含 R1-18 committed lane）；单事务/单次 execute/零重复执行证据完整。 | resolved（18/18，R1-FIX-02/04） |
| **R1-04** | 独立 review 与文档回写。 | `docs/reviews/v29-g5h-r1-review.md` §8–§9；`docs/reviews/v29-g5h-r1-closeout.md` §9；HM R1 最终段；final acceptance §7；`v29/README.md` | review verdict **`ACCEPT`**；核心 16 + stage 13 全 exit 0；按路径逐项提交并推送。 | resolved（R1-FIX-04） |
| **R1-A5-P** | `v29_runtime` 无 `execute_step` EXECUTE；`v29_wasm_executor` 不能并入 Cordis family，单连接 T2 依赖 additive 函数级 ACL。 | `docs/reviews/v29-g5h-r1-00-transaction-audit.md` §3 A5-P / §8；`v29/runtime/harness_dispatch.py:717-726`（部署前提说明） | 部署前提：`GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime`；代码不执行该 GRANT；缺失时 T2 fail closed（42501 → `execute_denied`/withheld），不得改用第二连接。 | documented（部署前提，open deployment item） |
| **R1-F4** | `run_stream_state` 无生产 writer；run-scoped T2 的 terminal 投影依赖该行存在。 | R1-00 F4；`harness_dispatch.py:304-308,373-384`（`stream_state_missing` 前置失败） | live 测试用 fixture 插入；生产由 G8-S/run 生命周期提供。未修改生产代码。 | open（G8-S/run 生命周期） |
| **R1-F3** | `effects.outcome` 不含原始 output bytes，`output_digest` 绑定只在 canonical JSON 业务输出下成立。 | R1-00 A9；`harness_attempts.py:1267-1289`；R1-09/R1-11 | terminal `receipt_digest = effects.outcome_digest` 提供密码学绑定；非 canonical → `replay_unavailable`，不合成。 | documented（实现约束） |
| **R1-BASE-01** | `test_harness_lifecycle.py` 断言 `applied[-1] == 19`，而 `G5H_REQUIRED_VERSIONS` 已到 21；20/21 注册后该 gate 即为红（R1 未修改该测试与 migrations）。 | `test_harness_lifecycle.py:1006`；`v29/migrations.py:244`；commit `569544b6` vs `dcdb4409`/`bbc671f2` | **R1-FIX-01**：修正为 21/22 口径；实跑 exit 0、`cases=138 live`。 | resolved（R1-FIX-01） |
| **R1-BASE-02** | `test_harness_process_v25_live.py` 在离线 cargo 下无法下载 `cfg-if v1.0.4`。 | 失败日志（`v29/exec/native.py:157`）；R1-00 §1 同类限制 | **R1-FIX-03**：补齐 `~/.cargo` 中 3 个 locked crate（checksum 与 `Cargo.lock` 一致），未改仓库文件；`process_v25_live` exit 0（2 cases）。 | resolved（R1-FIX-03） |
| **R1-FIX-02** | R1-18 lane 资产此前只存在于 ignored `v29/.scratch/h2a-harness-guests`，且缺 C17 denied/timeout/unknown；normal lane 只能提交为 failed。 | `v29/tests/fixtures/harness_dispatch/**`（committed 文本：README/manifest/build.py/6 C/3 Rust/1 MoonBit）；`test_harness_dispatch_fixtures.py`（246）；live R1-18（8 lane，`digest_match=True`） | committed source + locked manifest + controlled build entry；normal 三语言真实 `succeeded` 且 digest 相同；fault lane 真实 authority 分支；无 fake/无 scratch lane component、未放宽 decoder。 | resolved（R1-FIX-02） |

**备注：**

- 上述 R1 行**不新增** `D-G5H-*` 编号，避免与既有台账编号冲突；`D-G5H-06`/`D-G5H-14` 原文保持不动。
- R1 未新增 migration、未修改冻结 SQL、未接 production worker/driver、未做 observe/inverse/H4/G8-S。
- H1–H4 退出表仍 `PENDING`；R1 不构成任何 H 阶段关闭或 production activation。
