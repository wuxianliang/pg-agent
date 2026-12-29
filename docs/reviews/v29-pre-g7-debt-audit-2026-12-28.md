# V29 G7 启动前遗留问题审计

基线为 2026-12-28 的 `main@5fd13885defa162725f06c2e1886dae2591e70c9`。本次用三个独立工作树调查 G0–G2、G3–G5 系列和 G6/G7，再用原始 ledger、设计、受跟踪源码与 Git blob 复核关键结论。运行数字来自相应历史候选的验收记录。本次完成了静态取证，未重跑数据库、Wasm、provider 或 live gate。私有 scratch 只引用公开记录中的摘要、计数和绑定。

后续开发采用用户确认的并行排期。同步 G7 满足自身入口条件后，可与其余遗留清理并行实施。工作流、任务拆分、共享文件顺序和完成条件以开发计划为准。[遗留清理与同步 G7 开发计划](../plans/v29-pre-g7-cleanup-and-sync-host-import.md)

## 结论与清理顺序

1. **先确定 G7 的 native 修改范围。** 主设计要求 G7 修改 G5 linker、回调错误边界和同 backend 重入。§13.4 的 G7 `Modify` 列只列 `v29/README.md`，与该要求不一致。计划冻结时应写清允许修改的 native、admission 与测试接口，列出必须保持的 core-world、预算与错误传播回归。设计调查可以先行，Host Import 启用以真实 reentry 矩阵为前提。[主设计 §6–7、§13、§13.4](../designs/v29-multilang-cordis-agent-2026-12-09.md)
2. **给 G7 选定的 G2/G5/G6 输入重新绑定证据。** G2 有 Core-v2 9/9 的历史验收，G2-integrated 仍为 `9 pass / 2 partial / 4 not_run / 7 not_applicable`。当前 HEAD 与历史 G2 绑定存在实质文件漂移。G6 revision-2 在 B 口径下已通过，当前文档摘要有两处过期标注。[G2 ledger §12–13](v29-g2-deviation-ledger.md) · [G6 矩阵 §4、§5.3](v29-g6-conformance-matrix.md)
3. **清理 integrated 的生产缺口和证据缺口。** 优先核对并绑定 M8-R 的 32 格，补齐 M8-C 的 7 格，再对 delivery、完整 debt matrix、external inverse、fresh install 逐条给出可验证的行为或适用的版本化拒绝策略。G7 的同步纯库内路径与外部 child continuation 依赖不同。G7 若交付后者，必须证明父事务外的 obligation、恢复与偿付归因；完整 integrated 关闭另有自己的分母。[G2 closure plan §6、§10](../plans/v29-g2-closure-deep-plan-2026-12-25.md) · [主设计 §7.3](../designs/v29-multilang-cordis-agent-2026-12-09.md#73-invoke-与-reentry)

下文区分入口事项、G7 验收事项、条件依赖及仍在原 gate 台账中的其余遗留。`partial`、`not_run`、正式延期和已接受残余按原分母保留。某项被后续实现部分覆盖时，分别记录实现进展与正式证据是否重新绑定。

## G0、G1 与 G1-R

| 项 | 现行遗留与退出条件 |
|---|---|
| G0 D1 / D3 | G0 仍是 candidate。D3 仅为函数声明工件关闭（32 public + 2 helper）。补技术冻结索引、scope 与证据绑定即可对账；历史 signoff 栏不形成当前执行审批。 |
| G0 D2 | 48 个向量 ID 与 8 个 manifest 摘要已核；G1 只给 5 个 closed vector 可执行证据，剩余 43 行分区为 8/35。补 `ES-CANON-001` golden pin、runner 与各来源所承诺的可执行矩阵。 |
| G0 D4 / D5 | G3 已补 v25 Core/Process/Owner 的逐文件来源与目标摘要，剩余资产仍需按实际复用范围区分 vendor/consult/retire 并冻结使用的输入。G7 对 v26 W7 的继承需单独列引用与再资格化。 |
| G0 D6 / D7 | D6 需补指向 G6 JS/TS NO-GO 与 B 范围裁决的后继记录；JS 路线仍有限制。D7 的 W9 committed-branch 保持实验证据范围；若 G7 依赖更强不变量，应明列其证据。 |
| G0 D8 / D9 / D10 | trusted-root 已有 scoped 证据，平台与 owner/child UID 矩阵仍缺。各 gate receipt/coverage 已有局部 schema 和校验器，缺全量对照。旧 addendum 的 G5–G8 未执行表述已过期，应补 G5/G5H/G6 的实跑坐标并保留 migration 6 的保留洞。 |
| G1 / RP-07R | skeleton 有证据，继承 D2、D4–D10。私有 JSON 写入的路径硬化范围有限；两个非文件 artifact key 校验存在与 digest 形状，未独立重算。若引用其验证链，补失配负例、可复算证据和实际消费路径。 |
| G1-R | DEV-01 保持 candidate；02/03 为历史或已更正；04、05、07 分别由 G2 migration、后继分版 receipt/coverage、G4 structural profile 覆盖。DEV-06 仍写四 Protocol 无实现；M2 已有 `sql_command_port`、`sql_query_port`、`cordis_sql_driver`、`sql_session_port`，问题收窄为回写具体受验证范围及生产缺口。 |

来源。[G0 ledger](v29-g0-deviation-ledger.md) · [G0 addendum](v29-g0-deviation-ledger-addendum-2026-12-21.md) · [G1 ledger §5、§7](v29-g1-deviation-ledger.md) · [G1-R ledger §1–2](v29-g1-r-deviation-ledger.md) · [个人治理重置](../plans/v29-personal-governance-reset-2026-12-16.md)

## G2-integrated 专项

| 判定对象 | 已记录结论与适用坐标 |
|---|---|
| base `g2` | 历史验收 `pass`，迁移 `1,2,3,4,5,7`，保留洞 6。B7 receipt 八门 2,585 例；4,565 例 role audit 为额外验收记录。22 行原始 coverage 分区 `2/2/11/7`。 |
| Core-v2 | 9 required 行全部通过。`c00581a3` 重绑 265 个依赖后重新推导；2026-12-26 M2/M3 合入后 run `64c062d8-4fba-48b9-a664-5e467ff85eed` 重绑并维持 Core 9/9。Core-v2 对 Driver 的验证范围有明确收窄。 |
| integrated | 15 个有效要求（9 Core + 6 park），另 7 个 non-claim。最新公开派生仍为 **`9 pass / 2 partial / 4 not_run / 7 not_applicable`**。M8-R 的独立结果未并入该推导。 |

[原始矩阵 §3–4、§6–7](v29-g2-conformance-matrix.md) · [Core-v2 scope](v29-g2-core-scope-v2.json) · [closure result v2](v29-g2-closure-result-v2-2026-12-25.md) · [G2 ledger §10–13 与 12-26 重评](v29-g2-deviation-ledger.md)

Core-v2 的 9 行依次覆盖 `COMMAND-API`、`PIN-COEFFECT`、`INVERSE-TEARDOWN`、`EVENT-MODES`、`LIFECYCLE-DEBT`、`SCANNER-DRIVER`、`CONCURRENCY-BYPASS`、`RECEIPT-COVERAGE`、`PORT-PROTOCOLS`。M1 为初始交叉覆盖，M2 为四端口，M3 为恢复，M4 收窄 Driver 核心，M5a/M5、M6、M7/M7a 补矩阵及命令契约，M9 汇总对账。M8-R 独立交付，M8-C 未执行。后继绑定按各行的 scope 和 evidence gate 判定。[G2 closure plan §2](../plans/v29-g2-closure-deep-plan-2026-12-25.md) · [G2 矩阵 §4、§6–7](v29-g2-conformance-matrix.md)

### 六个 park 的清理台账

| Park | 现行状态与进展 | 清理验收及 G7 关系 |
|---|---|---|
| `SUCCESSOR-READY` | integrated `partial`。最初 delivery open debt 被 barrier 漏计，slot 13 successor 修复并有 M8-R 32 条独立 live 记录（`7be919d9`）：7 debt kind × 4 state，加 4 条 insert/resolve × barrier 竞争。R31/R32 使用生产 writer 的合同 fallback。 | 给 M9 增加正式 successor binding、该 lane 的 argv/profile/条件映射与原始/追加矩阵。证明 blocking debt、零重复 ready witness、锁序和 commit 顺序。若 G7 使用 terminal successor 或以 ready 为 continuation 前提，则直接消费这条不变量。 |
| `SUCCESSOR-CREATION` | `partial`；已有 G4 scoped terminal steer。M8-C 7 格仍 `not_run`（3 dual-steer + 4 steer 对 barrier/resolve 排序），不作为 M8-R 失败计数。 | 真生产入口证明只生成一个 successor、binding generation 同步、败方 exact replay 或稳定 conflict/stale 且零写，未 ready 时保持拒绝。只在 G7 所选路径需要该种 successor 时前置。 |
| `DELIVERY-COMPLETION` | G8 delivery，`deferred/not_run`。 | 补权威 declaration/identity/writer 及 success/failure/unknown、replay/rollback/refusal。terminal/ready/successor 自身不提供交付完成证明。G7 若声称交付完成才直接依赖。 |
| `DEBT-MATRIX` | G2/G3/G4 producer、G8 集成，`deferred/not_run`。G5H migration 20 / D-G5H-18 补了 cleanup producer，migration 21 / D-G5H-19 补了狭义 inverse event binding。 | 重新核四类生产者 `cleanup/compensation/settlement/delivery` × 四状态，以及 replay/rollback/crash/concurrent resolution；保留已有 dispatch/inverse/execution。不以 barrier 消费证据或 cleanup 单一 writer 结清整行。G7 外部续接按所用债务类型追踪。 |
| `EXTERNAL-INVERSE` | G2/G3 接口、G8 集成，`deferred/not_run`。已有 D-G2-14 的 unknown/inverse-unknown 本地投影。 | 绑定原 effect、可信 observation、attempt/receipt，验证外部 IO 事务外及 link、execute、settle、consume 各失效窗口。若 G7 启用外部 child 且交付补偿，属于直接依赖。 |
| `FRESH-INSTALL` | G2 admission/G4 执行，`deferred/not_run`。 | 明确启用受控 fresh execution 还是版本化禁止；前者证明权限、overlay、execution binding 与零写负例，后者提交完整拒绝矩阵。现有 chat_tool 限域行为不足以覆盖本行。若 G7 引入 fresh admission 路径才直接前置。 |

[G2 closure plan §6、§10](../plans/v29-g2-closure-deep-plan-2026-12-25.md) · [M8-R plan §1、§5、§9.3](../plans/v29-g2-m8-successor-ready-deep-plan-2026-12-25.md) · [G2 ledger §13](v29-g2-deviation-ledger.md) · [G5H ledger](v29-g5h-deviation-ledger.md)

### G2 横切问题与关闭判据

- **再绑定尚未完成。** 对两份 manifest 中登记的依赖与 candidate-self 文件逐项比较 Git blob SHA-256。与 `c00581a3` 清单比较，共 19 项变化（265 个依赖加 3 个 self record 中，18 个依赖和 1 个 self record）；与 `5fd13885` 树中最新 manifest 比较，455 个依赖中有 32 项不匹配，3 个 self record 匹配。差异包含 `v29/README.md`、迁移、Driver、Gateway、Worker 与 G5/parser 工件。这是已列项的摘要核对，未计 selector 新增路径。关闭时选定新候选，按 selector 重新枚举、重算 base/M1–M7a/M8-R 对应证据、记录新 UUID 和分区。`10/1/4/7` 只能作为 readiness 重新绑定并通过后的预期分区。[source bindings](v29-g2-source-bindings-v2.json) · [G2 ledger §12–13](v29-g2-deviation-ledger.md) · [v2 runner](../../v29/g2_cross_coverage_v2.py)
- **M2/M3 生产路径仍限域。** `D-M2-01/02` 的 `prepare` 只证明 model/tool claim 与 scoped 恢复，`finish` 只证明显式开启的 legacy/no-V25 typed 路径。`D-M2-03` 的 run-level owner lane 隔离仍依赖部署约束；`D-M2-04` 的 QueryPort 只覆盖 `command_receipt`/`current_run`，一般资源 ACL/RLS 未证明。应对真实 owner/permit、descriptor、scanner、事务交接与生产 `upgrade_switch` 分别绑定实际 writer 与回滚/重放证据。`D-M3-03` 的 M1 v1 绑定限制保留为历史；v2 提供 scoped coverage，同 actor、未知物理 blocker、unsupported 路径维持原范围。[M2 ledger](v29-m2-deviation-ledger-2026-12-24.md) · [G2 ledger §11 与 12-26 重评](v29-g2-deviation-ledger.md) · [G2 closure plan §7、§10](../plans/v29-g2-closure-deep-plan-2026-12-25.md)
- **偏差和文档标注。** D-G2-10 由 M7/M7a 关闭，D-G2-17 的确定性投影与默认 body checking 已关闭，保留 PL/pgSQL SCC 与明确动态 SQL 边界。D-G2-15（共用 singleton 的 inline allocator 重复）、D-G2-18（23 项替换对账后的剩余防御分支）为 accepted C；若新增 writer 或改变被调用分支应定向重新资格化。历史 `12` 替换/`174` 函数与后继 `23` 替换/`175` 函数分属不同时点。D-G2-04 所提的 module-ownership 更新仍需和主设计 §13.4 对账；B7 历史 row-set digest `8c9f600c…` 与 v2 `d127ba7a…` 需明确各自的计算对象和生效范围。[G2 ledger §1、§4、§6、§9–13](v29-g2-deviation-ledger.md) · [G2 矩阵 §6](v29-g2-conformance-matrix.md)

## G3、G3s 与 G4

| 遗留 | 当前边界 | 清理验收与 G7 关系 |
|---|---|---|
| G3 冻结与生产限定 | `47deacf` 双跑 24 gates / 1213 cases、aggregate 19/19、GC-01…11 通过，`298279b` 另有文档后校验。向量 `21/0/2` 含 deferred 的 `OA-CANCEL-001`（operator reread/cancel）和 `OA-RESTORE-001`（restore/reopen）。后继 G5 的 `26/1318` 是另一时点。 | 给两套计数补坐标和范围。保留 D-G3-01a/01b 与四条已接受 mutation 残余（B5 custody、boundary ACK physical no-action、repeat intent physical no-action、unprivileged role）。同步 G7 对后续全量产品能力无已知直接依赖。 |
| GC-05/06/07/08 | GC-05 保留取消与恢复两条延期向量；GC-06 real-process 只覆盖所测平台/运行形态；GC-07 保留 op31 前崩溃重建、完整 reconciler/worker、通用 provider shape 与多主机耐久性缺口；GC-08 settlement projection 限已测 shape。R2/F7 依赖 private trusted clock、速率界和时钟无前跳等前提。 | 若 G7 纳入 post-commit V25 continuation，只对所选平台、owner 形态、重启及 projection 路径补证，且保持 coverage 的原限定。 |
| G3s `D-G3S-01/02` | slot/phase 约束在 host；DB 没有同等强制，frozen kernel 无 per-call `teardown_safe` 分类器。 | G7 capability 若消费 slot/phase 或 teardown 语义，应由所采用的权威路径给出独立证明。 |
| `D-G4-03` / `D-G4-08` | `respond` 对已存在的 waiting interaction 有证据；模型产出 waiting interaction、active-steer 后续消费及 cancel-aware seal 仍缺。 | 为真实模型交互起源、恰一次续接、活动任务的 steer/cancel 定义并执行矩阵。G7 若在 callback 支持交互才直接依赖。 |
| `D-G4-04` | `start/cancel/steer/respond` 有 replay/conflict，缺 pending/unknown → linked terminal 历史和 `request_resolve`。 | 证明同一请求 authority 下的历史与恢复。G7 若要求跨步恢复并向 operator 暴露该历史，则纳入。 |
| `D-G4-05` | `teardown_uncertain` 靠权威重查与释放原资源身份恢复，缺 operator `barrier_resolve`。 | 若提供 operator 处置，验证其与原资源、状态及恢复证据绑定。G7 的嵌套调用若依赖这一 barrier，先界定读取和恢复条件。 |
| `D-G4-06` | `session_start` 直接使用 G2 helper 写 run、pin、binding 和首个 model effect，未走 G2 `run_start` successor。 | 若 G7 query log 仅需已持久化的 run/effect/attempt 归因，先证明该路径身份足够。若声称包含 `run_start` lineage，需另补路由与证据。 |
| `D-G4-07` | `wait` 使用有界权威重读与时钟循环，缺 LISTEN/NOTIFY。 | 若交付订阅，证明重连与提示丢失后的权威重读。当前与同步 Host Import 无直接依赖。 |

G4 的 S0–S3 有 21/9 static、102/43 live 和 `test_session` 44 的记录。G4 ledger、matrix 混入了标题类似本 gate closeout 的 G3 冻结记录，应补一条归属说明。以上六个 G4 项保持原 ledger 的 open 状态。[G3 closeout](v29-g3-closeout-matrix-2026-12-22.md) · [G3 ledger](v29-g3-deviation-ledger.md) · [G3s ledger](v29-g3s-deviation-ledger.md) · [G4 矩阵](v29-g4-conformance-matrix.md) · [G4 ledger](v29-g4-deviation-ledger.md)

## G5、G5H 与 MoonBit

| 遗留 | 当前边界 | 清理验收与 G7 关系 |
|---|---|---|
| G5 执行证据换代 | admission 通过至 migration 14，独立 executor 通过至 15，association 读关联使用 16，均有各自分母。G5 文档仍称 52 未合并，实际 main 已用 Wasmtime `52.0.1`，后继 G6 已记录 11 项 G5 回归与两轮当前 `g5h`。原 G5 双轮要求和后继测试范围仍须逐项对账。 | 把 44 对应的 cwasm、fuel 和验收标作历史；给 52/parser-v2 补现行接受坐标、替代关系与对应 gate，重跑尚未被后继覆盖的条目。保持 hard/coarse/observed、整份 CBOR 1 MiB 及 execution-only receipt 的声明边界。属于 G7 入口的证据整理。 |
| parser-v2 与扩展坐标 | engine policy 的 migration 17 预案被实际迁移 25 取代；17 已用于 G8-S。policy 把旧 parser 的 import-only panic 错引为 `D-ENG2-05`，G5 ledger 中该项实际为 `D-ENG2-04`。`D-ENG2-06` 已记录同源 rebuild 字节差异，不能外推 bit-for-bit。 | 更正指针与历史版本；用绑定过的 0.264 resolver、runtime、manifest 和 G7 host world 验证，不将旧 parser 的记录计作当前 Host Import 证明。 |
| G5H 完成与 H1–H4 exit | 已有 G5H scoped acceptance，包含 PASS-22（live claim/settle）与 PASS-19（durable cleanup debt binding），保留 H4 范围与 retention 删除关闭。H1–H4 exit 独立表仍 `PENDING`。H1-EXIT-01 从 `1–5,7–18` 到 `1–5,7–21` 的演进缺历史标注，当前 `g5h` 含 parser-v2 实际为 `1–5,7–25`。 | 建立各阶段的版本与回归映射。`D-G5H-15/16/18/19/20/22` 的实现收口记录与 `GRD`、`AUTH`、`INV-09`/`TD-03`、`PROC-12` 及 H2b live 行逐一绑定；未绑定时保留机器状态。G7 只前置其实际消费的 H 能力。 |
| H4 / late audit / retention | H4 closeout 首尾仍称仅 subprocess，后续 H4-06 已给限域真实 V25 owner 的两例；未见全 lane exit。`D-G5H-03` 仍缺 late audit 的 `STR-21`，`D-G5H-04` 异常诊断与绑定待核对，`D-G5H-06` 仍 open，`D-G5H-14` 为 documented。retention 删除继续关闭。 | 为 H2b/H3 补 WP1/WP2 后继指针，为 H4 补 H4-06 的 lane、版本和 obligation 路径。G7 若采用 external continuation，验证实际 owner 链，不能凭 H4 标题选证据。 |
| H0/H2 仍待对账的合同项 | `D-G5H-02` 连续 `entity_seq`/fold 待对应矩阵回写；`05` inverse descriptor 限闭集；`07` 迁移 17/18 的 staged 证据与现行 probe 需分时点；`08` claim token/composition、`09` artifact UUID 与 descriptor/digest 的绑定仅有部分后继记录；`11` H2a/H2b 分拆需独立结算；`12` advisory 例外与 `13` business-event writer 有实现记录。`14` 仍保留失效 claim 无 exact historical replay 的边界。 | 将已实现或 scoped 的能力逐行绑定到 HM，保留仍缺的负例。G7 若复用 Harness settlement、replay、事件或身份，按所消费的条目验收。 |
| R1 / R2 | R1-FIX-04 的最终结果为 18/18，首轮 R1-18 blocked 保留为历史；8 条 fixture lane 资产已受跟踪。R2 在 `2c565132` 接受，F08 用正式 claim 重领，F17 走 composed projection-only recovery；F06/F07 是 child-crash fixture，F14 是 invariant，F16 是不可验证 replay 后停止恢复，F18 是限定样本的性能观察。R2 文件仍含 `no R2 PASS`、旧 F17 OPEN 与 `Residual (not PASS)` 下的 F17 PASS，生成细节多指向私有 scratch。 | 以候选绑定及最新证据更新读取指针，区分每条故障的真实、fixture 或 invariant 路径。G7 callback/重入另需故障覆盖；选择继承 R2 的条目应公开足以查验的路径、计数与摘要。 |
| MoonBit H5 → H5b/H5c → G6-3 | H5 的旧 NO-GO 由后继条件 GO 取代；H5c 以 allocator 与 `cabi_post_step` 修复、同实例复验建立 preflight 证据。H5c 报告列出的 12 个源/配置文件与当前 Git blob 一致，G6 另增 `harness/**` 和 `build_harness.sh` 交付 envelope guest。 | 保留 H5c 的旧引擎与 raw contract 时点，升级工具链或扩大 allocator/重入范围时重做相应条件；G7 选用 MoonBit host-world 时需新资格化。 |

证据来源。[G5 admission](v29-g5-admission-conformance-matrix.md) · [G5 矩阵](v29-g5-conformance-matrix.md) · [G5 ledger](v29-g5-deviation-ledger.md) · [engine policy](../designs/v29-engine-version-policy-2026-12-27.md) · [G5H 矩阵 §24、WP1/WP2、R1](v29-g5h-conformance-matrix.md) · [G5H ledger](v29-g5h-deviation-ledger.md) · [G5H 验收](v29-g5h-final-acceptance.md) · [H4 closeout](v29-g5h-h4-closeout.md) · [R2 矩阵](v29-g5h-r2-conformance.md) · [F01–F18](v29-g5h-r2-07-residual-ledger.md) · [R2 fix status](v29-g5h-r2-08-fix-status.md) · [H5c](v29-h5c-moonbit-landing-report.md) · [G6 矩阵 §4.6–4.7](v29-g6-conformance-matrix.md)

## G6 现行结论与残余

**G6-S1 在已记录的 B 口径下 PASS（C17、Rust、MoonBit），原始 A 口径（C17、Rust、JS/TS）未满足。** `04e1d6b9` 为 revision-2 closeout 提交，17/17。revision-1 的 `14 PASS / 3 NOT MET` 与 REJECT 保留为历史。revision-2 重开 G6-1 后补合同、向量和三棵正式树，重验 G6-1/2/3 并执行 G6-4。新评审摘要 `938a298b…` 与当前受跟踪评审匹配；`5fd13885` 追加用户 B 选择（R-10），D-G6-01 因范围裁决关闭。九条 deviation 均已结算，以下约束仍适用。[G6 ledger §2.1、§2.5–2.7](v29-g6-deviation-ledger.md) · [R-10](v29-g6-scope-decision-2026-12-28.md) · [revision-2 review](v29-g6-final-review-r2.md)

| 项 | 当前边界 | G7 处置 |
|---|---|---|
| 正式树 18 格 | 三语言均有 `ok`、`invalid_input`、`unsupported_operation`、`g6.unknown`、`g6.trap`、`g6.denied` 的源码与 live 记录。`g6.unknown` 为确定性 probe，覆盖 Host withheld/stop-recovery。静态 2108、live 456 与 17 个 closeout 谓词为独立统计。 | 对真实 Host Import 另设矩阵，probe 操作保持测试限定。 |
| 未证明的扩展情形 | `timeout`/`crash` 为 R2 fixture-lane/smoke。probe 级 replay 标 `defined_not_live`；trap/denied 的无 response document 由 ABI 与 public outcome 推导。离线 probe CLI `51.0.0` 与 live engine `52.0.1` 各有坐标。 | 若纳入 G7 合同，补显式输出、exact replay 和真实 callback 故障证据。 |
| JS/TS | S1 `NO-GO`、S3 `INCONCLUSIVE`；历史 raw preflight component `973,588 B` 对 `65,536 B` 限额、envelope `1,298,753 B` 对 `1,048,576 B`、table `7,712` 对 `1,024`，两轮 6/6 不一致。没有正式 G6 JS/TS 在 52 上的 live evidence。 | B 口径下可延期。若重开 JS/TS，需正式 guest 合同与新工具链实测。 |
| 摘要与 profile 记录 | 矩阵 `E-G6-R2-CONTRACT` 两个“当前”摘要属于 `04e1d6b9`（`ee726a32…`、`d09fc717…`）；`5fd13885` 增加状态附注后为 `a3d279f2…`、`2beac1ed…`。正式向量及评审摘要匹配。`baseline` 与 `revision2_baseline` 分别对应旧、新运行坐标。`_accept_g5h_registry` docstring 写 probe 21，实际断言拒绝 26。Harness 合同的 S1 条目仍称 Wasmtime 44，JS verdict 的 D-G6-09 红灯也停留在旧时点。 | 标清历史候选与当前引用，给 policy、Harness 合同和验收入口补后继指针。复核使用 `g5h=1–5,7–25`、hole 6、probe 26，`wasmparser/wit-parser 0.264.0` 与 `wasm-tools 1.264.0`。 |

来源。[G6 矩阵 §4、§5.3、§10](v29-g6-conformance-matrix.md) · [G6 guest 合同](../designs/v29-g6-guest-contract-2026-12-28.md) · [JS/TS verdict](v29-g6-js-ts-verdict.md) · [Harness 合同 §13.1](../designs/v29-cordis-harness-contract-2026-12-26.md) · [runtime manifest](../../v29/wasm/pgagent_wasm/runtime_manifest.json) · [迁移实现](../../v29/migrations.py)

## G7 进入与验收清单

| 阶段 | 项 | 可核验的完成条件 |
|---|---|---|
| 进入实现前 | native 与合同路径对账 | 使主设计 §13.4 与 §7.3、§13 一致，明确 native linker/firewall/reentry、admission、版本化合同、必要 SQL 与测试的写入边界。明确 `fiber-host` WIT 如何接入现有 `contracts/**/expected.wit` 布局。当前主设计提出 `wit/fiber-host.wit`，admission 使用 `contracts/**`。 |
| 进入实现前 | 绑定选用的上游 | 在同一候选记录 G2 principal/pin/effect/attempt、必要 G3/G4 authority、G5 Wasmtime/parser/fresh-instance 与回归、G6 B 的 guest 约束。给出源绑定、命令、退出码和计数。 |
| G7 验收 | world 和 capability | 独立批准 `fiber-host@1.1.0`，保持 `fiber-core@1.0.0` 原 import 边界。用 world 与 import/export 正负矩阵验证 load/approval。handle 绑定 principal、run/effect/attempt、fiber/episode、操作、资源、有效期和预算；callback 注册纳入特权审计。 |
| G7 验收 | 真实同 backend invoke | 在真实 guest→host→guest 链证明 wasm-body 调用、fresh Store/Instance、canonical key 顺序、子局部回滚与父 abort 的作用域，以及 nesting、父子预算和 capability 交集。PG 错误边界覆盖真实 callback，取消与外层 abort 保持传播。 |
| G7 验收 | 只读 query 与 query log | 预登记 SQL digest、参数及结果 schema、search_path、RLS、行数/字节/时间上限。证明 REPEATABLE READ 下快照继承与不可继承时的失败关闭或新 attempt。记录 handle、params/result 摘要、行数、字节和 snapshot evidence，关联原 execution authority。`observe` 保持 Harness 原有受限语义。 |
| G7 条件依赖 | post-commit 外部目标 | 同步 invoke 仅 wasm-body；外部目标按主设计返回 `external_target_requires_commit`。若本轮交付后继执行，证明父提交后 dispatch、独立提交 `ExternalObligation`、真实 owner 路径及重启后补偿/committed/unknown 归因。按所选路径绑定 G2 park、M2 Driver 与 G3/G5H 证据。 |
| 可延期 | async/resource、额外产品面 | 当前 WIT 为同步接口。只有合同纳入 async/resource 时才要求对应 feature 和矩阵。`db.write`、streaming cursor、W11/W12、OCI/sigstore、retention 删除与 JS/TS 扩展按各自范围处理。 |

G7 的实现前置可与 G2 integrated 清理并行核对。完整 integrated 验收、H1–H4 全退出和 G7 hard gate 各有独立结论。若采用较窄的同步 G7 交付，应在启用前明确外部目标处置及其未覆盖范围，并为进入验收的每条路径绑定证据。[G7 主设计 §6–7、§13](../designs/v29-multilang-cordis-agent-2026-12-09.md) · [轨道 A+C](../plans/v29-development-strategy-2026-12-18.md) · [engine policy T3](../designs/v29-engine-version-policy-2026-12-27.md) · [延期与拒绝草案](../plans/v29-deferred-and-rejected-note-2026-12-15.md)
