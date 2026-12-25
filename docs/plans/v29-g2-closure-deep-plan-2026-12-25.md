# V29 G2 Closure — Deep Plan（2026-12-25）

状态：**实施计划，未运行本计划验收**。工作分支 `rp/v29-g2-closure`，规划基线 `0d06205`；最新实测报告的源码为 `97b562a`，不是本次规划或未来交付 HEAD 的实跑证据。本次仅编辑本文件，不 stage/commit/push。Deep Plan 两次在 context_builder 停滞；本稿使用直接文件和 Git 核验，不依赖其产物。

## 1. 目标、权威和不可变边界

| 判定 | 当前 | 本轮退出条件 |
|---|---|---|
| G2 base migration acceptance | pass（历史实测） | 原 `accept --profile g2` 当次八门、库存、迁移、cleanup 及 receipt/coverage back-link 全绿；base coverage 仍为 `incomplete`，不重写原矩阵结果。 |
| G2-Core closure | **incomplete** | v2 当前源码绑定的 9/9 Core 行全部满足；Driver 仅可标为 **Core scope v2 下通过**，不能扩大成原完整生产 Driver。任何未满足仍报 `incomplete`。 |
| G2 integrated closure | **incomplete** | 分母 15（9 Core + 6 park），7 non-claim 始终独立；即使两个 successor park 补齐，本轮默认仍是 11/15、4 deferred，**不得宣称 integrated / full G2 closed**。 |

权威顺序：以 [12-25 关闭确认](../reviews/v29-g2-closure-confirmation-2026-12-25.md) 作为状态快照，以 [规范矩阵](../reviews/v29-g2-conformance-matrix.md) §3/4/4e.1、[scope v1](../reviews/v29-g2-core-scope-v1.json) 的逐 claim/condition、[复审](../reviews/v29-g2-coverage-reaudit-2026-12-22.md) 为范围来源；行为以实际版本化 SQL/port、既有 gate 和 [advance 移植设计](../designs/v29-g2-advance-port.md) 对账（历史草稿单参签名不覆盖实装双参 ABI）。历史 evidence 以 [M1](v29-m1-g2-core-cross-coverage-2026-12-22.md) §12 为准；M2 [计划](v29-m2-cordis-ports-real-authority-2026-12-24.md)、[矩阵](../reviews/v29-m2-conformance-matrix-2026-12-24.md)、[台账](../reviews/v29-m2-deviation-ledger-2026-12-24.md)；M3 [计划](v29-m3-autonomous-cordis-dispose-2026-12-24.md)、[矩阵](../reviews/v29-m3-conformance-matrix-2026-12-24.md)、[台账](../reviews/v29-m3-deviation-ledger-2026-12-24.md)；[G2 偏差台账](../reviews/v29-g2-deviation-ledger.md) §9–10 和 [D-G2-17/G3 v3](../reviews/v29-g3-d-g2-17-contract-amendment-2026-12-24.md) 优先于历史 open 条目。v24 `v24/cordis/dp6/driver.py::SwitchDriver` 与 `test_upgrade.py` 是行为对照，不作为 V29 proof，不直接 import。

- 不填版本 6，不改 G1 的 `1..5`、ACL 校验、receipt/vector 字节；G2 base 仍 `1,2,3,4,5,7`。保留 B7 receipt/coverage v1、M1 cross-coverage v1 脚本/测试/manifest/pins 和原矩阵 marked rows。M1 历史 `2/7/6/7` 只属 `84cc5eb`；当前 v1 CLI source preflight 会拒绝漂移，不拿它作当前验收命令。
- 单业务 writer `advance(uuid,bytea)`；现有 `advance_v2` 投影、G4 session/barrier 与 operator `debt_resolve` 维持各自限定权限。scanner 只读、同一 G `(24,1)` 锁重验后才用既有写口；没有第二 reducer、直接 DML、通用 SQL port、扩大 GRANT / RLS、伪造 continuation、隐式 admin 回退或重建 V25 owner。新增 work 默认无产品 DDL。若证明确实缺少安全 authority，停对应 milestone，保留失败证据，单独拟定最小版本化变更及 successor pins/回归，不直接改冻结 step 7、body checking 或旧 runner 来求绿。
- 仅 disposable 本地 PostgreSQL 18.4（Unix socket）与 fake typed callbacks / 已有本地 fixture；无真实 provider/network IO、无人为开关或 owner 审批层。禁止执行外部 IO 于 DB 事务内。测试拥有者仅可 setup、故障注入、独立 readback；被测 writer 用实际单组 LOGIN。禁止覆盖/删除旧证据、生产写入和破坏性 Git；保持目录/文件私有，公开只报安全状态、计数和 digest。

## 2. 实施顺序与独占写集

下表均为未来交付路径，未列文件只读。每项代码、测试和证明一起交付。`docs/reviews/v29-g2-closure-mN.md` 由对应 M4–M8 独占，记录实际源码、命令、counts、lane/断言证据、cleanup 与仍未满足项，不提前宣称结论；M9 独占共享 closeout 文件。新文件名下同。无临时跳过或 test-only 生产路径。

| 里程碑 / 依赖 | 独占写集（另含本项 M 号的 review；M9 见本行） | 退出条件 |
|---|---|---|
| M4 Driver 合同修订，先行 | `docs/designs/v29-g2-driver-core-v2.md`, `v29/runtime/cordis_sql_driver.py`, `v29/tests/test_m2_driver_port.py`, `v29/tests/test_g2_driver_core_v2.py` | §3 能力与拒绝面、GC-08 边界和 legacy 隔离全部可查；`finish` 在 commit 前事务内重读已写结果与 frozen snapshot，并逐字段核验适配器收到的 reply；不一致必须 rollback，不得发布成功。 |
| M5a advance reply contract prerequisite，依赖 M4 | `docs/designs/v29-g2-command-reply-v2.md`, `v29/cordis/sql_command_port.py`, `v29/tests/test_m2_command_port.py`, `docs/reviews/v29-g2-closure-m5a.md` | 对账 SQL 实际返回与 M2 closed union；为 schema 已定义的 `ready_effects` 增加严格版本化形状校验，替换错误负例，M2/M3 保护回归全绿。 |
| M5 durable upgrade，依赖 M5a 边界与 M3 locked primitive | `v29/cordis/upgrade_switch.py`, `v29/tests/test_g2_upgrade_switch.py` | §4 全链从新进程仅用 DB 恢复；确认真正 `disposed`，旧地址释放不算退役；没有 stale write。依赖 M6 通用 scanner 前，测试可调用 M5 的生产 step，不能手写 reducer。 |
| M6 本地 lifecycle/recovery，依赖 M5，并复用 M3 | `v29/cordis/lifecycle_scanner.py`, `v29/cordis/lifecycle_driver.py`, `v29/tests/test_g2_lifecycle_recovery.py` | §5 事件和自产债务闭环；生产有界 `run_once` 可推进已授权 phase，不靠测试脚本拼续步。 |
| M7 command/coeffect/bypass 与偏差对账，依赖 M6 | `v29/tests/test_g2_core_matrices.py`, `v29/tests/vectors/g2-core-matrices-v2.json`, `docs/designs/v29-g2-advance-reconciliation-v2.md` | §5 矩阵无未分类格、§7 各偏差有技术处置；测试用实际 port/SQL。若发现产品缺口，按 §1 单列修复，不把 gate-only 提交说成里程碑完成。 |
| M7a command error-detail prerequisite，依赖 M7 | `docs/designs/v29-g2-command-error-detail-v2.md`, `v29/cordis/sql_command_port.py`, `v29/tests/test_m2_command_port.py`, `v29/tests/test_g2_core_matrices.py`, `docs/reviews/v29-g2-closure-m7a.md` | 对账 SQL 真实 `receipt_conflict/pin_drift` 的 `{reason,key}` detail；严格扩展 error-detail union，3 条 coeffect lane 与 M2/M7 回归全绿。 |
| M8 integrated successor 两行，依赖 M6/M7 | `v29/tests/test_g2_integrated_successor.py` | §6 28 格与双序竞争；四项 deferred 不进本阶段 writer。若未通过，可显式把 M8 移至 Core closeout 之后：M9 登记未满足或有证据的 scoped partial，不让 integrated 阻塞 Core；补交时另发 successor binding revision 并重跑，不能后台绕过失败。 |
| M9 cross-coverage v2/closeout，依赖 M4–M7；M8 为 integrated 增量 | `v29/g2_cross_coverage_v2.py`, `v29/tests/test_g2_cross_coverage_v2.py`, `docs/reviews/v29-g2-core-scope-v2.json`, `docs/reviews/v29-g2-source-bindings-v2.json`, `docs/reviews/v29-g2-closure-result-v2-2026-12-25.md`, `docs/reviews/v29-g2-conformance-matrix.md`（仅非 marked 附录）, `docs/reviews/v29-g2-deviation-ledger.md`（仅追加）, `v29/README.md` | §8–9 当前源码再跑、独立重读派生；公开附件标清 base/Core/integrated。M8 未交付时不把 M8 设为可静默跳过的 gate：须在冻结 v2 binding 前显式选未纳入的 scope 版本并保留两行未闭合。 |

M5/M6 默认不改 `_LockedCommandExecution` 或现有 dispose 模块；如公开/内部接缝不足，在实际改动前收缩为单独顺序切片并重分配明确文件所有权，不能并行共写。若发生合规的后续 guarded DDL，使用 V29 自己的 composer/registry/manifest，禁止改 `v8/load.py`（V29 不走该 loader）。

## 3. M4：Driver 精确版本化收窄

发布 `v29-g2-driver-core-v2` 规范修订并由 scope v2 明确引用：保留 v1 `port_protocols.driver_port` 原文、旧证据和未覆盖义务；在 v2 通过显式 supersession 映射替换为下表子 claims，非原要求的无条件通过。生产 V25 部分移为有 owner 的非本轮 Driver 扩展义务（G3 execution / G4 wiring），不偷换六个 park 的分母，也不承诺 legacy 是默认生产 send 授权。只就既有实装收窄，不改变 `ports.py`。如果产品要求原 criterion 的完整 production handoff，则停止宣称该行闭合，另做 descriptor/permit/owner 版本化交付，直到其 durable-result、projection-only 和 `known_not_sent` 正向矩阵绑定。

| 子 claim | v2 允许与必测 | 明确排除 / 负例 |
|---|---|---|
| `driver_v2.prepare_claim` | `g4v2` / step 12；可信固定 runtime login、独立 readonly；闭 `{run_id}`，真实所属 current binding、running、无 cancel、ready model/tool；G 下重验，恰一次 `advance_v2` claim；有效 no_work/refused、经验证的 prepared opaque handle + typed dispatch，precommit 检验，commit 后才返回，两个连接一胜；`deferred` 只允许 static 注入（当前合法 model/tool live 不可达）。 | foreign/missing 同形、cancel/terminal、ready 有 obligation、ambiguous、expired claimed 不 reclaim、descriptor-bearing `unsupported` 并 rollback、g4 无降级；不向真实 provider 发任何请求，不提供 V25 permit，不覆盖其它 effect kind。 |
| `driver_v2.prepare_recovery` | claimed + durable receipt 只出 `projection_only` typed recovery 引用，无 dispatch/handle；由现有 GC-08 `project_effect` 重验完整 durable facts，独立证明有效 projection 与缺证/拒绝。 | 不从 receipt join 推断可发送或已结算；拒绝回落到发送。GC-08 为生产 projection 权威（`advance_v2` not_sent，不等于 failure），不是 `finish` 实装证据。 |
| `driver_v2.finish_legacy` | 仅明确 opt-in 且与 V25 owner 互斥的可信 legacy/no-V25 lane；闭 `{handle,result}`、真实 `ExecutionResult`、实例/线程/owner/run/effect/fence/attempt 绑定，一次性消费；`responded_ok/error/send_uncertain` → success/failure/unknown；重读已写入结果与冻结 snapshot，型别/状态/回复验毕后 commit。 | 不接受 dict 假造 token、arbitrary envelope 或 projection-only handle；`known_not_sent` 只证拒绝、零 settle、仍 claimed，消费 handle，不可改成 failure；拒绝 stale/foreign/consumed handle；重启不恢复可发送 handle。 |
| `driver_v2.boundary` | writer/observer 入口及成功出口 IDLE；busy 零接管；precommit 失败 rollback；commit unknown 弃连接、隔离 run，独立观察原 effect/receipt，不自动重 claim/settle/send；真实“未提交/已提交 ACK 丢失”均验证。 | `refresh` 不在四 Protocol 范围；M2 `prepare`/`finish` 在原口径仍 partial；D-M2-01/02 不标 production 已修。 |

**M4 实证修订（2026-12-25）。** 首次 Orchestrate 在 `9577211` 记录的真实故障探针证明：`SqlCordisDriverPort.finish` 只验证 `advance_v2` 回包的 bytea/JSON/effect ID 形状，没有在提交前重读已写结果与 frozen snapshot；故障注入可让适配器返回持久状态中不存在的 `emitted` successor。为满足本节原有退出条件，M4 独占写集显式增加 `v29/runtime/cordis_sql_driver.py` 与 `v29/tests/test_m2_driver_port.py`。修复必须在同一 writer 事务内、commit 前重读受保护 effect/run/snapshot 及真实 successor 事实，逐字段比较 normalized reply；任何不一致回滚并不发布 settled。不得用 postcommit 断言、test-only adapter 或削弱 reply validator 代替。新增 M4 gate 必须包含该故障向量及 reverse 对照（真实 reply 与持久状态一致时仍可提交）。

其余三个 port 不收窄成类型存在：M2 Command 验 3 kinds 和 5 reconcile actions / closed bytes / error/replay/conflict/zero writes；Query 验两种点查及不可见与缺失同字节、无写、无 RLS 声称（read-only 不适用 mutating replay/conflict）；Session 验 start/poll/wait/cancel/steer/respond、原 bytes、既有绑定与 receipt、poll/wait 无新 mutation receipt；各验证 ACL、精确 transaction ownership 和 commit-unknown（仅变更操作）。

## 3a. M5a：advance reply 合同 prerequisite

首次 M5 实证（`docs/reviews/v29-g2-closure-m5.md`）证明 listener-bearing activation continuation 的真实 SQL 成功回包包含 `ready_effects`，而 M2 `validate_command_response` 的 closed union 拒绝该键。`schema_v2.sql` 与 advance 设计都定义该字段，因此不能通过删除 SQL 字段或放宽为任意键来求绿。

M5a 发布 `v29-g2-command-reply-v2`：成功 reply 在原有 `v/disposition/effect_id/emitted/revision/claim` 与可选 `reason` 之外，允许**可选** `ready_effects`。其形状必须为 array，每项恰为 `{effect_id: canonical UUID, kind: "listener_call"}`，且所有 ID 属于 emitted 集合、无重复；缺省不添加，未知键/错误 kind/非 canonical UUID/重复或非 emitted 引用一律 `invalid_reply` 并在 commit 前 rollback。错误 reply 仍保持原闭集。M2 静态负例中“ready_effects 一律非法”替换为上述正例和细粒度负例；M2/M3 live 回归证明普通 command 字节不变，listener continuation 可验证通过。该修订只扩展被 schema 实际产生的字段，不改变 disposition、error、claim 或 replay 语义。

## 4. M5：install → drain → switch → retire

**接缝。** `UpgradeSwitchDriver.start(plan)`、`status(operation_id)`、`resume(operation_id)`、`step(candidate)`：只信 authenticated runtime login（不接受 actor/SQL/DSN 作为 wire 输入），status/resume 短只读事务；每次写 step 单个自有事务 G→重读→最多一次原 `advance`→验回包和 postcondition→commit；复用 M3 locked command primitive，不在它外层另 commit。child/owned 的中性新声明，用原 Command closed payload；同 scope、owner 当前 episode、identity 和 canonical slot address set，独立目标 install/fiber、不同版本、允许相同 artifact digest。拒绝原位覆盖、异状 scope/overlay/policy、目标先存在、旧 install 的其它仍可执行/被复用实例或会包含新 install 的退役子树；历史已退役实例只作为 readback 验证，不清理或复活。若不能在既有 SQL 观察面证明安全 retire closure，停并记录，不能跳过 retire。默认支持本地内部 inverse；遇 `0A000` host-IO 或无物理解锁证明则停止推进，非重试错误。

**持久身份，无新 journal。** 首次 `command_install` 的 exact committed receipt 就是 intent；版本化 key `cordis/g2-upgrade/v1/<operation-uuid>/<source-install>/<source-fiber>/<source-episode>/<source-seq>/<owner-episode>/start`（canonical UUID、十进制，≤512）；actor 来自 receipt principal + effect.request_actor；target IDs、scope/owner、digest、version 来自 exact canonical install payload；source epoch、scope、闭合 slot address 从已绑定且不可变的源 episode/声明独立校验，不从变化后的当前 provider 猜测。后续固定 key 使用同一 operation UUID + 固定 phase (`off`, `on`, `retire`)；需要多步 dispose/ensure 时加入原 phase receipt/最新持久进展的 digest，预期 CAS 锚包含 source/target install/fiber/episode/epoch/control_seq、owner/scope、phase receipt 与真实 continuation identity。所有传入 selector 与实际数据重验；phase key 不借用 `cordis/reconcile/`，真实 continuation 恰用已有 parent/ordinal/actor/key/payload。key 前缀不是授权：复验 `requests` 的 `(principal,key)`、verb、canonical payload bytes/digest、effect_id、committed envelope 及对应 actor/effect/state，拒绝伪造、重复/歧义或 phase 缺链。受信组合根只向 upgrade 暴露该 intent namespace；不能用 key 自行声明角色，既有有权 SQL 命令竞态按 stale 处理。相同 operation 的不同 actor/payload 以及未完成 operation 争同 source/重叠地址，在 G 下扫描 exact start receipt 与存量声明，先存在者获胜、不生成孤儿目标。未能证明 namespace/admission/地址冲突检查安全时停止，不靠 host cache 保证唯一。

| Phase | 允许写与完成 witness | 拒绝 / 暂缓 |
|---|---|---|
| install | `command_install` 原 canonical payload；新不可变 declaration + dormant target（`want_on=false`, seq 0, 无 episode），源不变。 | duplicate/version/identity mismatch、source 控制代/owner 漂移、同槽冲突零写；不把“同 digest”当相同声明。 |
| drain | 对 source 发一次 `reconcile/off`（冻结 seq CAS）；按真实续步由 authority withdraw/P6/strict seq DESC inverse，必要时按 §5 的已授权 ensure。 | pin、open run、未结算 listener/effect、child barrier、unknown/debt 时不 release/不 switch；无 request/effect/event/pin/allocator 增量的 deferred 保留 ready；resolved metadata 不等于物理释放。 |
| switch | 全部旧地址均释放、源 episode 已关闭、目标仍 dormant 且无第三方接管后 `reconcile/on`，真实 continuation 激活；通过真实 resolver/独立 readback 确认每个地址只解析至目标 episode/epoch，旧 pin/history 不重绑，事件快照不混代。 | 可观察空窗，不承诺无停机；提前 on、owner 或 target 漂移、其它 writer 已接管 → 拒绝或 stale；缺 dependency 无造 episode/无自动 rollback。 |
| retire | **接管已证且仍是本次目标代**，G 下重验旧 install/unit subtree 确无目标及其它活跃实例后发 `command_dispose`（旧 install ID）；以 M3 真实 continuation/anchor 继续；最终 `installs.state=disposed`、该 install 的全部应退 fiber tombstone、无 live contribution/pin、对账 receipts、历史声明/事件保留。 | 仅地址释放不能 complete；target 在不可逆 dispose intent 前变化 → 零写停止。已提交 intent 是对**该旧 install** 的单向授权，后续 dispose 只延续该 frozen closure，不跟随新的 provider；M6 仲裁 upgrade 与 generic dispose，不让两条路径在同 tick 各发一步。普通显式 dispose 的独立竞态不冒充本 operation 的 retire witness。 |

**重启/失败。** `resume` 只按 operation/可信身份从 DB 重构并严格校验每个 phase exact receipt 和 live generation；重新 keyset 扫描，不持久页游标。已知 rollback/precommit crash 原步骤仍可按同 key 发现；已知已提交、kill after commit 从下一锚继续；ACK 丢失丢弃 writer，fresh observer 查 exact committed receipt/phase witness 才能进入下一阶段；pending/unknown 或缺行不是未提交证明，不自动重发、不换 key。进程内记住未知尝试并封锁该 operation。重启先以同库新事务取 G，在 READ COMMITTED 下于取得锁后重读，验证原写事务已退出其唯一临界区：仅当该阶段任何成功写必同事务产生 exact receipt（或既有 continuation 的终态 witness）、receipt/witness 不存在、无 pending/unknown 且完整前锚未变时，才能证明没有已提交阶段变更；硬崩溃测试应在此条件下恢复原 step。若显式返回过 commit unknown，仅在显式原身份对账并证实终止/未提交后才允许重新提交原 key；自动轮询不重发该 attempt。没有全部上述证明，单纯读取缺行不能区分，保持 `unknown`，不承诺所有未提交窗口都自动活化。对显式新请求也要走原冷启动 admission，不把未知升级成全新 operation。终态 replay 只返回旧 witness，不能沿用任何写权限；败方 stale candidate 不执行新 phase。并发用双连接和 `pg_locks`/barrier，不按 sleep 推断竞争。

**验收 map（18 lanes，计划值，每 lane 全断言通过才计 1）：** U01 新声明/同 digest 新 version；U02 原位/重复拒绝；U03 正常四阶段；U04 pin；U05 run；U06 listener/child；U07 unknown/debt；U08 单地址/空窗/early on；U09 unresolved dependency；U10 precommit crash；U11–U14 每阶段提交后 kill/restart（U12 含 drain 中和 release 边界，U14 含 pending 到 disposed）；U15 lost ACK 两种；U16 双 driver 同/异 operation、actor/payload 冲突；U17 source/target/owner/closure stale、独立 on/off/第三方接管；U18 服务与 listener 新代、旧 install disposed/reuse 拒绝、replay。对应 dp6 H1–H5/H7/H8；H6 的复用 rollback 不是 V29 自动动作，退役后旧 install 不能复用，故障恢复旧版本须另作新声明策略；H9 文件 tick/HMR、下载、执行不在 scope。

## 5. M6/M7：残余矩阵与生产路径

共同断言：已允许格必须从生产入口触发，独立读取 ordered durable snapshot（scope/install/fiber/episode/run/contributions/pins/effects/requests/events/allocator/dispatch/debt/resolutions，按 lane 涉及的完整闭包）；负格冻结稳定 code/disposition、持久写集为空；同 key/同 bytes replay、变 bytes/kind conflict、precommit rollback、stale 锚各自对账。不能只比 count，需比身份、canonical bytes、全部变更和无预期外 delta。锁验证用可观察 waiter 与独立连接；所有 case ID 根据版本化枚举生成且不可跳过。

| G2 行 / 写集归属 | 必须物化的矩阵与 oracle |
|---|---|
| COMMAND-API / M7 | 命令矩阵有 **9** 类行为：install root/reuse/child、普通 reconcile `on/off/retry/ensure`、`dispose`、reserved `advance`；owned-existing scope 作为 install 正分支另列。对每行为列适用状态和全部拒绝格：root 空/重复，existing 开/关/override/intercept，child parent 开/关/错误 owner episode，reuse installed/pending/disposed、digest/owner drift；on inactive/activating/active、off active/closing/closed、retry current failed 与其它、ensure has-work/no-work 或 stale、dispose installed/pending/disposed 与 pin/effect/debt barrier、advance ready/consumed/foreign/stale/forged。角色轴 loader/runtime/operator/readonly/无组/多组，SQL ACL 拒绝与 `role_allowed` 逻辑两层分开：operator 的逻辑 allow 不授予 `advance` EXECUTE；continuation 要原 actor。每条可达边证明 scope→fiber→episode→contribution/pin/teardown 的具体 delta、**同 key exact replay / 冲突零写**；fresh execution 不由中性 install 证明。 |
| PIN-COEFFECT / M7 | 冻结集合以真实消费路径对账：slot full key、contribution/provider fiber/episode/epoch、contract digest、frozen descriptor 和其中实际被消费的 path/capability/budget policy。分别列 pin-time authority 与 claim-time revalidation；剩余 budget/run 计数、lease、当前 slot 可见性、可信 V25 permit 为 dynamic 或边界外，不能假称冻结。固定 path/capability/budget 三轴 × 4 向量（原值、withdraw/replacement 保旧 pin、篡改/越界零写、exact replay）= **12**；另复用 P08 forged path/capability 和 slots/v1 五类 forgery。预算正例必须显示既有权威消费冻结的限制（并与可变 remaining budget 分开），不能只断言 JSON 被复制；若无真实 budget edge，登记精确缺口，保持 partial，另拟最小版本化实现或合同修订。 |
| EVENT-MODES / M6 | 保留 E01–E14。对 emit/parallel/serial/bail/waterfall × 4 recovery 向量（crash 后 explicit unknown、未到期/foreign or stale token 拒绝、恢复与真实 settle 竞争、replay/restart）= **20**。从真实 dispatch→listener snapshot→claim 后让本地 fake worker 崩溃；scanner read-only keyset 发现已 claim 候选，writer G 下重验 effect/kind、actor/claim owner、attempt/fence、持久状态与 expiry，按原 `unknown` settle ABI 使用原 claim token，不调用 `claim` 或任何 gateway。到期仅为保守调查触发，不能证明 crash/not-sent；只对同一受信恢复 owner 的明确丢失/未确认结果处理 unknown（有可信 durable settlement 时走其权威路径，未知不作 not_sent），禁止自动重派。断言 exactly one unknown/debt/progress，emit 不倒推父完成、parallel partial/blocked_unknown 正确，顺序模式不派下一子或伪造成功；冻结 snapshot/allocator 无重复。 |
| LIFECYCLE-DEBT / M6 | `dispatch/execution/inverse` × `open/reconciling/resolved/accepted_unknown` = **12** 消费格，加每 kind × `production/replay/rollback/restart/concurrent resolution` = **15**，共 **27**。三种 debt 由真实 SQL producer 触发并绑定 fiber/episode/effect/run、确定性 identity（一条），不是直接 seed debt；若状态无合法 producer 转移，标为消费 fixture，必须另有该 kind 的实产证明及无公权写入证明。用 operator `debt_resolve` 原权威，不从 scanner 自动接受/解决 unknown；metadata resolved、物理仍阻塞要分开。固定 keyset 发现已承诺的生命周期工作（durable on/off、真实 ready continuation、legal ensure work、dispose_pending、upgrade phase、同 owner recovery），不发任意 on/off 或在无 intent 时 dispose。稳定 `(work_kind, immutable_id)` 游标、有限 page/round、每步 G 下重验 generation/actor，blocked 零写且新轮可见，不自旋；比较“进程重启后扫描自产并消费”的实跑链与手工续步。 |
| CONCURRENCY-BYPASS / M7 | 生成 `实际 role × 受保护 relation × 写入口 × runtime path` 的闭合资料表。角色为前述六类加内部 executor/迁移角色（内部特权不是业务授权）；relation 由目标 profile live catalog 和 guarded inventory 的并集固定（含 events/allocator、requests、debt、pins、readiness、session binding），未知新增立即失败。写入口分类 direct INSERT/UPDATE/DELETE/TRUNCATE（含列级/继承权限）、trigger/private helper、advance/v2、legacy stub、operator debt_resolve、G4 session/barrier、loader management/DDL。逐格给 role/entry/live ACL、静态调用位置、表读写闭包、实际 permitted/denied 或结构性不可达理由；live 执行各 direct DML 及允许入口/拒绝边界，报告 SQLSTATE 与零写；不把权限拒绝误作 trigger 行为。枚举 `v29/cordis`, `v29/runtime`, `v29/exec` DB 接触路径，含 M2 ports、M3/M5/M6 scanner/driver、worker/GC-08/Session/barrier/operator/migration；逐文件 AST/固定 SQL + SQL 函数传递闭包，防动态 SQL 或 shadow path 漏计。GC-08 只证明其投影走既有 writer，role audit/22 trigger inventory + 双连接败方/allocator rollback/commit 顺序仍单列。不复活已撤 loader INSERT，不把 G1 legacy stub callability 等同 operative grants。 |

本地 recovery 要可重启：dispatcher 的旧连接不跨调用；若无可靠同 owner 与丢失/不确定 outcome 来源，scanner 仅报告 candidate，保持 partial；禁止为凑 case 将时间到期解释为“不曾发送”。包级静态依赖检查和真 live snapshots 都需要；出现合法未覆盖分支先加矩阵格，禁止跑完后按输出改预期数字。Command 的 full Cartesian 采用逐行为状态 registry（不是任意组合抽样）；bypass 对 catalog 笛卡尔积全部分类，结构性不可达格允许静态证据但必须显式给理由。两个矩阵的确切整数随 reviewed vector manifest 固定，见 §9。

## 6. M8：六个 park 的逐项处置

| Park | 本轮 disposition / 主管 | 重新打开或关闭条件 |
|---|---|---|
| `G2-PARK-SUCCESSOR-READY` | G4 barrier，有 scoped 证据；M8 目标 pass，不再称 authority absent | `delivery/dispatch/inverse/compensation/execution/cleanup/settlement` × `open/reconciling/resolved/accepted_unknown` **28** 格；open/reconciling/accepted_unknown 阻塞，仅 resolved 可放行（其他条件齐备）。fixture 仅作为 ready 消费输入；各格证明唯一六阶段/ready witness、无跳过 blocking debt、冻结 debt IDs、exact replay 无第二写。debt insert × barrier、resolve × barrier 各双序，观察真实锁链和提交顺序；插入先提交不得漏 debt，ready 先提交时必须有受检的后发契约（拒绝/隔离，不能留下可绕过的 blocking debt）。不存在安全锁序即保留不闭合；不能在测试外包一把 G 锁冒充生产。 |
| `G2-PARK-SUCCESSOR-CREATION` | G4 terminal steer，有 scoped 证据；M8 目标 pass | 同 key 同 bytes 与同 key 不同 bytes、异 key 三竞争格；胜方只建一后继并与 binding generation 原子关联，败方 exact replay 原 ID 或稳定 conflict/stale，零写；steer × barrier/resolve 各双序；未 ready 仍 `stale/teardown_pending`。D-G4-06 fresh run 或 `run_start` 不算终态后继。 |
| `G2-PARK-DELIVERY-COMPLETION` | **deferred/not_run**，G8 delivery | 权威声明 identity/schema/writer；success/failure/unknown、replay/rollback/refusal 矩阵；证明 terminal/ready/successor 均不是 declaration/completion。 |
| `G2-PARK-DEBT-MATRIX` | **deferred/not_run**，G2/G3/G4 producer，G8 集成 | cleanup/compensation/settlement/delivery 四生产 writer，4×4 kind/state，replay/rollback/crash/concurrent resolution，无重复 debt/丢 resolution；现有三自产 kind 不丢，G3 scoped/fixture、G4 consumption 不算生产。 |
| `G2-PARK-EXTERNAL-INVERSE` | **deferred/not_run**，G2/G3 接口，G8 集成 | 冻结 inverse effect、observation domain、attempt/receipt identity/digest 并绑定可信观测；link→boundary→execute→evidence→settle→consume 各 crash 窗口；链接 DB 事务之外执行，不能 rollback/replay 实际 IO。 |
| `G2-PARK-FRESH-INSTALL` | **deferred/not_run**，G2 admission/G4 执行 | 真正受控 fresh execution policy/产品层 authorization、overlay 验证和 execution binding，以及负例/零写/replay/conflict；或者将禁止 fresh execution 明写入新的规范版本并验完整拒绝矩阵。当前 chat_tool 拒绝和历史 fixture 不算通过；产品权限不是人类审批层。 |

M8 固定 **39** live lanes：28 readiness + 4 debt/barrier 竞争 + 3 dual steer + 4 steer/barrier 或 resolve；每个双序各计一 lane，使用独立连接、实际 SQL、生产路径锁 witness。`barrier_stage` 当前先锁 run 行，不能猜它会与所有 debt 写共享 G；按 `runtime/schema_v1.sql` 和 Cordis producer/operator 调用路径核对真实线性化点。不得借直接 fixture INSERT 的人工加锁冒充生产写者；未有生产 writer 的类型只参与 28 格消费证据。四个 deferred 在 v2 明列 unmet/owner/恢复条件，仍在分母；未来如改产品合同需 successor 版本、差异映射和重算，不转成 NA。

**M8 当前处置（2026-12-25）。** 首次 live 在 `ready.delivery.open` 证明 production `g4_barrier_blocking_debts` 遗漏 `delivery` kind，open debt 仍发布 ready。修复需要新的 successor migration/pin 与 unknown-version probe 维护，不能直接改 frozen step 9。因此 M8 保持 `INCOMPLETE`，两条 successor park 不升 pass；按 §2 允许的顺序先推进 M9 的 G2-Core closeout，integrated 继续 incomplete。M8 的未提交 red gate 不进入 M9 source binding 或 main。

## 7. 偏差对账与退出规则

- **D-G2-10**（M7）：追加合同对账 §2.4。双参 `advance`，`(principal,key)` identity；install exact committed replay 从存储响应 canonical bytes **仅投影 `disposition=replay`**，不写回；其他命令保留原 stored bytes（可能仍 `committed`），无二级 receipt/no-op 再 admission；同 key 变 bytes/verb 与坏 effect id 分别校验。用 M2 与 residual gate 证明后才追加 closed；若发现 docs 未能覆盖某 branch，保留 C。
- **D-G2-15**（M7）：默认记 **accepted severity-C residual**，暂不重构。对账 G2/G4 各 inline allocator 的所有调用点、同一 singleton、锁与 commit/rollback visibility、序号回收和无 gap；约束后续可抽单 helper，但不得有第二 allocator 或改 G1 bytes。若发现真实顺序违反，不是 C 豁免，Core 红。
- **D-G2-18**（M7）：逐一列 **23** 项：`role_family, advance, install_payload_valid, install_preflight, install_delta, validate_delta, validate_install_domain, target_refs, lock_closure, delta_write_closure_ok, validate_and_apply_delta, assert_delta_applied, closing_delta, pin_readable, activation_consistent, dispatch_fold, activation_event_plan, event_delta, validate_event_domain, event_payload_valid, fiber_live_state, reconcile_branch, debt_resolve`。按 `schema_v2_adaptations.sql` 的真实签名逐项记录机械原版/override、v29 delta、实际可达 caller、重要分支和 live/negative lane 或剩余理由；`debt_resolve` 标明替换 G1 stub、不是 v24 机械移植。只在当前 required 行都证实、其余未证分支有准确边界时把未完成对账留 accepted C；不得用 C 盖住缺失 Core behavior。
- **D-G2-17 保持 closed**；默认 body checking，`ensure_branch`/`reconcile_branch` PL/pgSQL SCC 与三处 classified dynamic SQL（`contributions.prev_contribution_id`, `installs.policy_ref`, `installs.overlay`）在原证明边界外；不把普通 live 覆盖宣称为全分支编译证明。禁止重新开启 `check_function_bodies=off`，保持 G3 active v3 保护口径。
- **D-M2-01/02** 保留原生产缺口，公开标注 §3 v2 修订；**D-M3-03** 的 v1 限制是历史事实，v2 首次绑定后仅追加「由 v2 提供覆盖」，不回填旧结果。M3 同 actor、未知物理 blocker 和 unsupported 边界仍有效。旧 B4/Stage-0 台账不批量改写。

## 7a. M7a：command error-detail 合同 prerequisite

M7 实证三条 coeffect tamper/out-of-bounds lane 的真实 SQL 结果为 `receipt_conflict`，detail 为 `{reason: "pin_drift", key: <service-key>}`，且完整 snapshot 零写；M2 `validate_command_response` 只允许 `{}` 或 `{reason}`，因此公开 Command port 无法运输该已存在分支。

M7a 发布 `v29-g2-command-error-detail-v2`：error detail 在原有 `{}`、`{reason:string}` 之外，仅增加精确 `{reason:string,key:string}`；`key` 必须非空字符串，不得增加其它键或类型。错误码、disposition、claim、replay 与事务语义不变。M2 增加正例和 wrong type/missing/extra/empty key 负例；M7 三条 lane 改为通过公开 port 验证 canonical SQL error 和零写，不再直接绕过 port。不得用任意 detail 或吞错来求绿。

## 8. M9：cross-coverage v2 的可重算合同

新增独立 CLI `python -m v29.g2_cross_coverage_v2`、schema IDs `v29-g2-core-scope-v2` / `v29-g2-cross-coverage-v2` / source-bindings v2；不在 base accept 注册第九门。沿用 v1 的 canonical JSON、各独立域名加 NUL 的摘要、自身 digest 排除、closed fields、拒绝重复 key/非规范值、repo-relative refs；不要 monkeypatch v1 常量或 import 后改其白名单。相同 22 行 ID/顺序及原矩阵 digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`；v2 scope 复制语义并精确记录 v1 claim/condition → v2 claim、原样/细分/显式替换依据（只允许 §3 的 Driver 收窄），包含 owner、deferred 条件，禁止 manifest 指定结果。v2 evidence refs 绑定 `gate/profile/mode/lane/terminal+lane digest/source pin`；每个 claim 的所有必须 lane 满足后才关闭对应 condition。证据引用/remaining conditions 逐项重算；有实际 scoped support 才 partial，无支持 not_run，原七条 non-claim 才 NA。

| 绑定输入（按 §9 固定顺序运行） | 可授予的证据，不多算 |
|---|---|
| base pair + 原八门 | 原 lane、两个 base pass（inverse/internal teardown、receipt/back-link）；不是新行为或第二次独立 live inventory。 |
| role audit / slots live / terminal barrier live | v1 同范围的 ACL、owned activation/pin/replacement 和 barrier 信号；barrier 不是 producer、slots 显式续步不是 scanner/upgrade。 |
| M2 boundary、Command/Query/Session/Driver live | boundary 补 rollback/commit unknown；四接口仅各自 scoped claims，不能用四个绿灯盖住 Driver 原残余；Command 另补已证 command 子格，不能代替 M7 的闭矩阵。 |
| M3 scanner/driver/recovery live | 分别绑定 `scanner_driver.keyset_scan`, `.deferred_zero_write`, `.dispose_recovery`，不绑 `.upgrade_switch`；自产债务各自另绑定 M6。 |
| GC-08 与 M4 Driver gate | GC-08 projection authority 与 runtime-static 只绑定相应边界；M4 负格与最小 v2 能力，不给真实发送或 projection-only finish credit。 |
| M5/M6/M7 新 gate | upgrade 四阶段；local debt/event recovery+scanner；command/coeffect/bypass closed matrices，分别绑定对应 residual ID。 |
| M8（采纳 M8 绑定的 revision） | 两 integrated successor 残余；不证明其余 4 park。 |

Runner 同一次观测：无 caller-selected argv/profile、旧 artifacts 或 gate registry；用新 UUID，只消费本次 base marker 命名的一对新文件，核对 invocation UTC 窗口、bytes/ACL、source profile、artifact 与 back-links。复用 base validator 的独立静态期望和本次 accept 的唯一 live inventory observation。绑定每个 gate 实际 stdout 语法与退出码、必要的 typed lane marker 或 reviewed pin 保证执行时不可跳过的断言；不要把 M2 Driver 独有 `PASS …` 送入 B7 或按通用 `[passed]` 解析器吞错。新 gate 单一 terminal + claim 对应的 lane set；候选文档不提供自己的预期事实，validator 用独立 capture 和 pinned contracts 重建全文再比对。负例：stale base UUID、swapped/rewrapped pair、static 冒 live、重复/混合 terminal、错 profile/count/cleanup、删 lane、cross-claim 盗用、重封假 verdict、deferred→NA、跨版本消费、源码开跑前/运行中漂移、launch/timeout/写后失败均 fail closed；任何 required gate 没跑或失败不发布成功文档。

Source contract 固定 reviewed path→bytes digest 和 selector（脚本、fixture/传递依赖、全部执行 SQL/composer/migration registry、runtime、envelope/environment、锁文件/配置、V25 native inputs；不得只 hash 入口）。M9 提交前生成候选 pin，人工/协调者按 diff 核对，不允许 CLI 自动信任当前树；exclude 自引用 manifest/module 的自摘要环，单独记录自身与候选路径/bytes；记录 HEAD/tree digest、working tracked bytes/mode、明确候选文件 digest，阶段间及 final re-read 严格比对，缺文件、symlink、未知 import shadow/漂移拒绝。不把 source stability 说成供应链 attestation。提交流程通过候选字节验证，然后在已提交实现 HEAD 使用新 run ID 复验，再以文档专门 commit 记录对应 implementation HEAD（避免摘要 commit 自引用）。

Runner 使用 scrubbed env（PG/provider/Python 注入变量清除）、本地依赖、固定 argv 无 shell；网络服务不可作为前提。串行 fail-fast、每子进程输出上限 8 MiB，base 9000 s，旧 supplemental 各 900 s，新 live 各 1800 s，local preflight ≤60 s，总 33000 s（含清理），无自动重跑；超时/信号有界回收，不假称 cleanup。私有 `v29/.scratch/g2-cross-coverage-v2/` 先查 ignored，0700/0600，目录 fd no-follow/uid 验证；独占 stage 写/flush/fsync/re-read 严格验证，no-clobber 原子发布及目录 fsync 后再重读，失败只可处理当前创建且已知身份的 staging/发布路径，不碰旧 evidence。孤儿无当次成功状态不能作证。输出仅封闭 stage/reason 或一行 `g2_cross_coverage_v2=pass run_id=<uuid> base=2/2/11/7 assessed=<P/Pa/NR/NA> core_verdict=<closed|incomplete> integrated_verdict=<closed|incomplete> document_digest=<hex>`；`pass` 指派生，不等于任一 closure。Core 所需全绿、M8 双项闭合时预期 `11/0/4/7`，否则按实际值（例如两项仍 scoped partial 则 `9/2/4/7`）；不是 hard-code 判定。

## 9. 验证命令、基线与发布纪律

从 repo root 串行，`export PATH="$HOME/.cargo/bin:$PATH"`；下表中的 Python 命令统一前置 `.venv/bin/python `。不装依赖不连真实库；缺本地 PG/依赖即 not_run，exit 0 不能替代语义和清理检查。旧数字为 12-25 报告或所注明的历史基线，新数字为验收设计，均须在候选、最终绑定的源码重新实跑；新/旧 counts 漂移先诊断，不默许更新。每次 milestone 跑本项及受影响生产/静态 gates + base/composer/diff；最后 M9 全表执行（v2 内已同次执行的输入不再无谓复跑）。

| argv（Python 后，亦为 v2 binding 顺序的输入区） | 基准与 marker |
|---|---|
| `-m v29.migrations accept --profile g2` | exit 0，唯一末尾两行 `g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=<UTC>` / `g2_evidence=pass run_id=<uuid> gates=8 cases=2585 receipt_digest=<hex> coverage_digest=<hex> matrix_row_set_digest=<hex>`；kernel/install/pin/inverse/events/debt/concurrency/operator = **96/188/82/405/1162/136/493/23**；五项 cleanup facts（pg_ctl 0，其余 true）、base `2/2/11/7`。 |
| `v29/tests/test_cordis_role_audit.py` | `[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1`；g2，无 `--live`，无条件 live。 |
| `v29/tests/test_cordis_slots.py --live` | `[passed] v29 g3s slots live; cases=277; vectors_pass=0`；g3。 |
| `v29/tests/test_terminal_barrier.py --live` | `[passed] v29 g4 terminal barrier; cases=43; live=true`；g4。 |
| `v29/tests/test_m2_port_boundary.py` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=0; live=no`（本命令的 445，勿把 M3 文档其它 runner 计数混入）。 |
| `v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=473; live_cases=220; live=yes`，g2。 |
| `v29/tests/test_m2_query_port.py --live` | `[passed] v29 m2 query port checks; static_cases=603; live_cases=61; live=yes; cleanup_proof=<all true>; exit_code=0`，真实 g2 和 g4 两 lane。 |
| `v29/tests/test_m2_session_port.py --live` | `[passed] v29 m2 session port; mode=static+live; cases=287; live_cases=57`，g4。`cases` 为实测 terminal 字段，不拿旧总数分解反推。 |
| `v29/tests/test_m2_driver_port.py --live` | `PASS static_cases=128 live_cases=74 mode=live`；g4v2 实证与 g4 负例，不用旧 123/74。 |
| `v29/tests/test_m3_dispose_scanner.py --live` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=<all true>; exit_code=0`，g2。 |
| `v29/tests/test_m3_dispose_driver.py --live` | 同语法 `m3 dispose driver checks`，187 static / 77 live，g2。 |
| `v29/tests/test_m3_dispose_recovery.py --live` | 同语法 `m3 dispose recovery checks`，37 static / **293** live（不是旧 291），g2。 |
| `v29/tests/test_settlement_projection.py` | `[passed] v29 settlement projection; cases=130`（M2 保护基线）；实际 local fixture/GC-08、不是 provider 或 G3 closeout。 |
| `v29/tests/test_g2_driver_core_v2.py --live` | 新 gate **4** lanes，分别为 §3 四子 claim；生产拒绝与隔离为必测，fake 回调时两个 connection IDLE。 |
| `v29/tests/test_g2_upgrade_switch.py --live` | 新 gate **18** lanes U01–U18。 |
| `v29/tests/test_g2_lifecycle_recovery.py --live` | 新 gate **47** lanes：20 event + 27 debt，每条使用 scanner 的实际发现/推进/恢复路径。 |
| `v29/tests/test_g2_core_matrices.py --live` | 新 gate **12 + C + B** lanes；12 coeffect；C=版本化 vector manifest 的 command cell IDs 数，B=同文件中全部 bypass cell IDs 数（可含结构性不可达的验证）。在首次 live 前提交候选 manifest 中的实际展开整数与期望 cell set 供 review/pin；validator 拒绝缺格、额外格、重复格与未分类格，不以实跑打印值决定 C/B。23 项对账是 review count，不重复充 live cases。 |
| `v29/tests/test_g2_integrated_successor.py --live` | 采纳 M8 revision 时必跑，**39** live lanes。 |

新 gate 固定 `g2-<driver-core-v2|upgrade-switch|lifecycle-recovery|core-matrices|integrated-successor>` label；每 lane 成功后发 `[lane] <stable-id> pass`，最后一行 `[passed] <label>; live=yes; lanes=<N>; cleanup=pass`，profiles 及 applied chain 由 pinned fixture 和实际 catalog 两者验证；没有 required grid 的 `skip` 分支。对上述五脚本也运行**无 `--live`** 的静态命令，末行 `live=no`/`cleanup=not_applicable`，独立计数，不能绑定 live。所有新脚本启用前固定具体 ID、profile/链、cleanup cluster 数；动态矩阵只允许明确的 manifest 扩展，不自动学习运行输出。

表外保护命令（同一 Python 前缀，exit 0；不吃进 v2 或 G3 原有分母）：

- `v29/tests/test_g2_evidence.py` **405**、`v29/tests/test_g2_accept.py` **60**、`v29/tests/test_g2_cross_coverage.py` **344**（纯验证；不运行旧 v1 live）。`v29/tests/test_g2_registry.py` **48**、`v29/tests/test_cordis_port_rewriter.py` **11**（D-G2-17 保护基线）；`v29/tests/test_g2_cross_coverage_v2.py` 跑 §8 contract 负矩阵，初始正/负 case ID 和精确计数写在测试常量，新增计数不预报为历史实测。
- `tools/compose_schema_v2.py --check` **175 functions**，schema `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`，step `19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283`（默认路径不改 SQL）。
- `tools/check_g3_regression.py --through G3-S8 --full` → `g3_regression=pass through=G3-S8 gates=26 cases=1318`、`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true`、`g3_aggregate=pass commands=19`；G1 SHA `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`、5 vectors；G4 agent loop 与 terminal barrier 各 static/live 四项须实际出现在结果中；缺项补跑 `v29/tests/test_agent_loop.py`、`v29/tests/test_agent_loop.py --live`、`v29/tests/test_terminal_barrier.py`、`v29/tests/test_terminal_barrier.py --live`，不能把 runner 漏跑说成全通过。G3 80 mutants/4 accepted residual 归属不动，不跑新 G3 closeout。
- `-m v29.g2_cross_coverage_v2` 按表执行并写新私有文档；独立重读重算确认 22 行、两个 verdict、base 原行/digest、owner/park、source lineage、mode/no-clobber 与 marker。`git diff --check` 与逐路径检查（含 untracked/index）必须过，任何旧 matrix marked 行、v1 证据、冻结 G1 或版本 6 diff 都是红灯。

**提交/推送**：实际测试通过 → 收尾工件（每项 review；最终矩阵附录、追加 ledger、README、公开证据仍由 M9 拥有）→ `git status` → `git add <本 milestone 逐路径>` → `git status` / `git diff --cached --check` 与内容审查 → `git commit -m "v29: <祈使句>"` → 正常 push。M9 先验证候选并提交实现，已提交源码 fresh run 后才提交公开证据附录，不将摘要 commit 冒认为运行版本。保持每个完成里程碑独立提交并推送，不把未完成或红测写成里程碑；绝无 `git add .`/`-A`、跳 hook、force 或 reset。此隔离分支正常推明确同名目标 `git push origin HEAD:refs/heads/rp/v29-g2-closure`（执行前核对协调目标，不把 worktree 当 main）；已集成到 main 时由协调者按仓库规则 `git push origin main`。被拒先 fetch、查差异；只有能安全整合才重试，分叉/归属不明停下说明，绝不覆盖远端。私有 `.scratch`、原始日志/请求、环境/密钥均不暂存；本设计交付不执行这些操作。

## 10. Orchestrate 交接 / 真正开放的决策

1. 按 `rp/v29-g2-closure@0d06205` 核对 HEAD 和本计划的未提交状态，保留无关改动；逐项分发 §2 独占路径、读 §1 权威，先交 M4 再 M5→M6→M7；M8 优先补 integrated 两个 successor，若出现 authority 缺口单列，不阻塞可独立验收的 Core。M9 先冻结 gate/claim/phase 接缝与 expected pins 再实跑，不借历史 receipt。若工作流再次卡在 context 构建，可按本表手工顺序实施，不持有挂起 agent 或重复运行相同步骤。
2. 回报每项：实现 commit/tree、精确写集、实际命令/exit/count/markers、cleanup、可追溯 lane/claim、持久 readback 摘要、Core/integrated 两结论和阻塞；失败即 `INCOMPLETE`，保留原 evidence 与首个可复现失败。交付不依赖新签核流程。
3. **风险与进入下一切片前的事实检查**：receipt-only upgrade 是否能安全区分未知尝试与可继续步骤、避免前缀碰撞和 stale retire；claimed listener 的保守恢复是否有可信同 owner 事实；预算冻结是否真的在消费路径强制；barrier/debt/steer 是否有投产锁序；源码依赖与 terminal 语法漂移。任何一项不成立，按 §1 报精确缺口，受影响 claim 不升 pass。
4. **产品开放决策（均不阻塞按本计划实施 Core）**：是否另做完整生产 Driver（descriptor → 既有 V25 owner/permit → durable projection-only finish，含 known_not_sent；默认留 G3/G4 后续）；未来何时兑现 delivery、四类 producer、external inverse 三个 deferred 集成合同；fresh execution 是增加受控 admission 还是正式禁止（默认继续拒绝，暂不改变 integrated 要求）。若要改变这些范围，另版登记并验证，不向现有 9/15 分母偷换。技术风险不是等待用户签字的批准事项。
