# V29 G9 实施计划独立设计评审 R1：0P 可行性与 G9-5 事务恢复

2026-12-31 · **需修订后再冻结（request changes）** · 静态设计评审，不是探针或 Gate 证据。

对象：[实施计划](../plans/v29-g9-implementation-plan-2026-12-31.md)（下称 P，371 行，未跟踪草稿，SHA-256 `a1000e5bfce7aff8cba7d51fd4a616b335d5335f4651e6eddaa1c0184e6bed5a`）。源码基线 `main@322dfadb4445e12d3d89c5c7114449762f4ce355`；规范以 [G9 Gate §14](../plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md#L284-L318) 与保留的原分母为准。引用的 P 行号只适用于此摘要。

## 1. 决策

|问题|R1 结论|解锁条件|
|---|---|---|
|能启动什么？|可准备 0E、0P、0C、0M 的隔离 scratch；不是 G9-0 GO|0E 先锁离线坐标与 Rust 参考组件，0P 才能运行可归因的实验。不得据宿主实验推断 PG 可行。|
|能冻结 0P 判据、开始 1/2 吗？|不能|把下表的运行状态、取消、事务安全点、诊断和打包规则写成可失败条件；公共探针与 Rust 通过，两轮实证并预先裁定语言范围。|
|G9-4 能先定接口吗？|可以设计，不能照当前接口实施|除原先的 G9-2、G2/G4/G5H 前置外，先处理 L-03/04/07/08；不要求先实现 L3。|
|能冻结 G9-5 或开 5a 吗？|不能|先修正常路径和缺行恢复，冻结状态/锁/预算协议，再满足 B3/B5/B7/C2 的实际输入门和 G9-4。不能把 5a 自己负责的交付写成已有能力。|

保留三层划分、L1 单事务、L2 沿用 Cordis、L3 新 attempt 与 fresh guest、默认关闭、无外部 exactly-once 承诺。**0P 是可证伪性不足，不是已经实测 NO-GO；G9-5 则已有与现行接口和唯一约束直接冲突的条文。** G9-5 的问题不应阻塞 0E/0P 的独立探索。

## 2. G9-0P：先分清“让出 CPU”“业务有进度”和“数据库可中断”

### 2.1 开工前应明确的最小实验合同

[计划 P61–66](../plans/v29-g9-implementation-plan-2026-12-31.md#L61-L66) 把多种负载与取消手段放在同一句。以下按可达状态拆分，避免把不可能发生的组合当成通过条件。

|状态|触发和唯一需要证明的事实|不能算通过的结果|
|---|---|---|
|纯计算，不调用 import|根和嵌套子 guest 分开测；总 fuel 足够长，记录最外层首次让出、最大 poll 时长、剩余 fuel，在此基础上分别测 deadline、PG cancel。另测总 fuel 耗尽。|只在总 fuel 耗尽后退出；用 watchdog 杀 backend 冒充受控取消。|
|可协作 guest|在已进入且取消点可达时请求取消；核确认、资源回收和发布差分。|把不检查协议的死循环当作协作成功。|
|无 wake 的永久 Pending|若所有生产者均在本地且不再有进度来源，规定即时无进度失败；如要测等待中取消，先给出有界、可被 PG interrupt 唤醒的等待机制与同步屏障。|期待静止 guest 自行消耗 fuel；忙等、空 repoll、把未到达的取消计入分母。|
|自唤醒或背压|区分调度让出、重复 wake 和消费释放容量；真组件第二写先 Pending 后因消费完成。|宿主自己模拟 Pending；拿 poll 数当交付数；把 stream 的读块边界假定为写块边界。|
|同步 SPI / 锁等待|另一连接持锁，分别阻塞 frame 写、query、审计与发布。有效期限不得晚于 root 的剩余期限或既有 PG 外层期限；分别测本地超时与 PG cancel。|依赖 guest fuel 中断阻塞 SQL；重新起算外层超时。|

实验前锁定环境、总 fuel、让出间隔、单次 poll/总时长、取消延迟上限、采样和判定方法。对照“拒绝未进入 / 进入后取消并回滚 / 正常完成”三条轨迹。每条均需要分阶段证据，而不是只检查退出码。预期正常取消后同 PID 新事务可用；严重清理失败必须停止使用该执行上下文，不能作为健康恢复样本。

### 2.2 Oracle 发现及复判

|ID / 裁定|依据与风险|最小修订、验收或停止条件|
|---|---|---|
|P-01 关键待证，初审阻断已下调|P61、65、110；[同步 EpochTicker](../../v29/wasm/pgagent_wasm/src/executor.rs#L38-L69) 另起线程。单线程若只在 poll 间推进 epoch，第一次 poll 不返回就无法中断。|Wasmtime 52.0.1 已有 `Store::fuel_async_yield_interval`，先测它而非假设需要线程。确认初始化、根和嵌套组件实际把控制权交回最外层；自动 repoll 不算业务 wake。指令间隔不是墙钟上限。|
|P-02 阻断判据冻结|P63–66、109–111。CPU 死循环、无 wake 的 Pending 和协作取消不是同一状态。|采用上表分组，每项预先写明刺激、可达屏障、预期终止原因、不可达项和对应替代负例，不以一次超时代替全部。|
|P-03 必改边界，非原文自相矛盾|P110 **已禁止**未配对子事务挂起。现有 [同步 reentry](../../v29/wasm/pgagent_wasm/src/reentry.rs#L8-L23) 将整个子调用包在一个子事务里，失败回滚整棵子树。|定义每个挂起点如何退出 SPI、释放可变 PG 状态以及如何维持子树失败原子性。首版可先限制单活跃 PG 分支；若为挂起提前释放子事务，仍须证明后续失败不会留下子业务事实。测兄弟隔离与双向流不互等。|
|P-04 阻断判据冻结|P66、111；[C guard](../../v29/wasm/pgagent_wasm/src/pg_guard.c#L347-L438) 的软件深度和真实 PG 栈不是同一事实。清理阶段还可能再次报错。|区分原错、清理错和不可复用状态；说明二次 ERROR 如何避免跨 Rust/Wasmtime 帧。逐点测 begin/release/rollback/复制错误/清理失败，检查真实事务层级、ResourceOwner、MemoryContext、SPI 和身份。|
|P-05 阻断判据冻结|P65–66、110；[SPI guard](../../v29/wasm/pgagent_wasm/src/pg_guard.c#L211-L280) 按 local_deadline 条件设时限，非查询可传零。|绝对 root deadline 覆盖所有同步 PG 段；给出 PG timeout 与用户取消竞合规则。持锁试验必须可中断且不延长外层期限。|
|P-06 高|P63、96、109；[resolver](../../v29/wasm/pgagent_wasm/resolver/src/main.rs#L1010-L1017) 旧类型集不能证明真实组件 future/stream。|0E 先交实际可解析的探针 WIT、方向和组件类型证据；P 使用真实 producer/consumer。变换读粒度比有序字节与 EOF；移除 ABI 类型的模拟版本必须失败。|
|P-07 高|P63–66、369；[guest entry 计数](../../v29/wasm/pgagent_wasm/src/executor.rs#L30) 在进程内，数据库回滚会抹去事务行。|scratch 限定的同 PID 只读数值诊断，与独立 observer 的持久事实差分分开。需要证明已进入后才取消；0P 未接 Cordis 时不能拿空表证明真实结算为零。|
|P-08 高|P109–111。首次业务错误不应吞掉清理阶段到达的 PG 中断。|分开保存首次业务原因、PG 中断级别与清理错误；任一禁止发布均不能提交成功。分别在失败、释放和发布前取消，核 SQLSTATE 与终止语义。|
|P-09 高，1/2 交接|P94–106、311–321。1 要先登记，2 才能交付可执行库；安装脚本与 manifest 的首次冻结集合不明确。|分别列 admission-only 与 executable 两次冻结集合，或明确首次联交。已登记字节不得追改；缺库/错库、fresh/升级、旧缓存分别验证。S1 运行单按预冻结语言展开。|
|P-10 高，规范解释|P96、原 Gate §10。上游 async feature 引入 fiber 依赖，不能据此推定满足或违反“禁止栈切换”。|明确区分 guest 可见 ABI 与引擎内部临时 fiber。若连后者也禁，先裁定路线兼容性；不得默许例外。无论如何不得跨事务保存栈或悬挂 PG 状态。|

本机只读核对：离线 `wasmtime-52.0.1` 的 `Cargo.toml:47–48,74–75` 中 `component-model-async → async → wasmtime-fiber`；`src/runtime/store.rs:1120–1155` 说明该 API 要求启用 fuel、非零间隔并使用 async 入口。仅证 API 存在，不证 PG 实际行为。[当前扩展](../../v29/wasm/pgagent_wasm/Cargo.toml#L15-L24) 仍未开启此异步配置。

## 3. G9-5：两条必须先走通的轨迹

**正常路径反例（L-03，已由 SQL 坐实）**。[P157、165](../plans/v29-g9-implementation-plan-2026-12-31.md#L153-L167) 规定 B 是 A 的 ordinal 0 子 effect，C 是同一 A 上的新 attempt。取独占单工具、无 unknown、结算前 `remaining_steps ≥ 2`。B 即使已终结仍占 `(A,0)`；C 按普通业务结算，成功或失败都会 [emit_model](../../v29/cordis/schema_v2.sql#L2445-L2454)，[模型后继固定为 0](../../v29/cordis/schema_v2.sql#L3103-L3120)，[插入仍以 A 为 parent](../../v29/cordis/schema_v2.sql#L6357-L6363)，违反 [唯一约束](../../v29/cordis/schema_v1.sql#L552)。这不是调度概率问题。B 的持久关联必须移出 A 的普通业务后继槽位，不能靠删 B、猜一个备用序号、用预算耗尽跳过后继来过关。

**恢复路径反例（L-01，条件风险）**。B 的外部动作已发生，PG 回到仅有 planned 义务的时点，或只剩执行记录而 boundary 不可见。若以“没有记录”重走首次派发，或把相同 owner/fence 但无 boundary 直接判为未发送，结论可能错误。[恢复代码](../../v29/exec/native/v25-owner/src/recovery.rs#L269-L311) 存在这些分类；这不表示当前 V29 FFI 在 ACK 丢失时自动走这条路径。应先隔离 B、停止新动作与 C，证明原提交已决和恢复点连续性，再按原身份分类。旧恢复点缺行与正在提交的暂时不可见必须分开测试。

### 3.1 真实 V29 owner 与计划的差异（L-02）

以 [FFI 入口](../../v29/exec/native/src/lib.rs#L1700-L1756) 调用的 `owner_execute_flow` 为依据，不可混用 [vendored dispatch_once](../../v29/exec/native/v25-owner/src/owner.rs#L608-L642) 的分支。操作编号见 [native.py](../../v29/exec/native.py#L413-L423)。

|阶段|当前真实入口|计划必须修订之处|
|---|---|---|
|独立义务 OP30|[精确 Committed/Replay](../../v29/exec/native/src/lib.rs#L1353-L1374)，核 generation、planned、ID|Replay 仅证明同一义务，不签发动作许可。|
|claim OP20 → boundary OP21|[直接顺序调用](../../v29/exec/native/src/lib.rs#L1375-L1392)。20 Unknown 返回失败；21 只有 Committed 能继续，Replay 为 `boundary_replay_no_action`，Unknown/Conflict 均不动作。|P188–189、211 必改。G9 的 claim 后、boundary 前受管桥接是**新增上游条件**，不是现有能力；未确认不得调用 21。不得让 Replay 或 Unknown 重读授权执行。|
|动作前最终检查|[重读 26、时钟 32、重验 22、IDLE、时间界限、条件式 33、再次 IDLE，最后执行](../../v29/exec/native/src/lib.rs#L1389-L1506)|22 和 33 不在 21 之前。G9 若要求 approval，须明确强制有效绑定并测缺失拒绝；当前 33 是有绑定时才执行。|

### 3.2 必改条款与复审验收

|ID / 严重性|计划位置与设计修订|最低反证测试|
|---|---|---|
|L-01 阻断|P199、206–212、230。把同 epoch 连续性、owner 代次、证据水位与原提交已决检查接到**所有**缺行分类及重派入口，而非仅 scanner；[记录函数](../../v29/exec/schema_v3.sql#L1067-L1104) 的请求回执不等于 [持久检查表](../../v29/exec/schema_v1.sql#L820-L863)。|旧 PG 点、提交未决、缺 JSONL/CAS、generation 断裂分开注入；无证明时不得推 not_sent、重派或创建 C。|
|L-02 阻断|P175、188–191、211。按上表改顺序。claim 前保存关联意图，20 后 21 前由受管 owner 确认完整桥接；明确 20 提前返回、无桥接时由谁收口。|20/21 Unknown、21 Replay 及缺必需批准均零动作；桥接未证时 21 调用零。桥接 ACK 丢失不得猜 token 或复制 permit。|
|L-03 阻断|P157、165、191。B 身份与业务后继命名空间分离，见正常路径反例。|C 成功与失败均强制实际提交一个模型后继，核唯一性、正常批次、一次扣步。|
|L-04 阻断|P119–125、163、186、191、219。[driver.step](../../v29/runtime/cordis_sql_driver.py#L156-L211) 只取 ready 或存在外部 settle 的 claimed 投影；已 claim 的 C 无正常恢复交付，B 暴露为 ready 又可能先被旧路径领取。冻结受管 observe/step/context、B 历史隔离与 SQL 拒绝；显式选专用适配器或修订写集。|T-R 提交后立即崩溃，只交付原 C；旧 worker 竞争、重启、分页历史不抢 B、不发送、不污染业务，不重复申请 C。|
|L-05 高|P167、190–195、216–217。[现有投影](../../v29/runtime/settlement_projection.py#L140-L211) 可接受 unattributed，且依赖完整 receipt 链。分四类 outcome 列义务、归属、boundary、投影、A 出口与 C 资格真值表；T-P/T-R 写者锁下重验。|无 boundary 的 not_sent、unknown、归属改变、第二义务并发；必须可收口或有明确责任人隔离，不误续。|
|L-06 高|P179、188–191、221–226。定义最终授权与撤销谁先提交生效，及补偿和 T-R 的共同排他条件；不能靠跨事务持锁。|最终检查后、动作前后、补偿与 resume 竞争分别设屏障；互斥分支不能同时成功。|
|L-07 高|P123–125、204、219–226。区分历史只读 fold、当前写权与旧 prepared 债务收口。[旧 writer](../../v29/cordis/schema_v4_harness.sql#L494-L515) 会先核当前 attempt/fence。|prepared 留下后租约过期、C 换 fence 后查看 A、恢复 ACK 丢失；旧事实可读但不恢复旧执行权，pending 有可见出口。|
|L-08 高，未证明死锁|P124、165、179、188。[T2 先 append 后 advance](../../v29/runtime/harness_dispatch.py#L332-L354)；[append](../../v29/cordis/schema_v4_harness.sql#L492-L501) 和 [not_sent](../../v29/cordis/schema_v3_projection.sql#L59-L85) 的行锁顺序不同，但有共同事务 advisory，不能直接断言必死锁。列出完整锁图、预锁规则和共享锁覆盖；对外额度预留后按不可变 boundary 身份核销。|双连接反序覆盖 cancel、projection、扫描及收口。边界提交与扣费之间崩溃，未决不释放，不重复核销或超发。|

## 4. 下一版最短修订顺序

1. **先改 P61–66、96、109–111、§7–8**：按状态拆探针，明确安全点、可观测性、超时和失败分类；把首次可证伪实验缩到无 import CPU 循环和永久 Pending，再接 SPI、子调用及真实 stream。0E/0P 的实跑结果未取得前不冻结公共 GO。
2. **G9-4 接口先行**：先解决 B 槽位、C 恢复交付、历史 fold、取消和锁/预算协议，随后做一次正常成功和失败两路的完整纸面推演。不要等到 5 才发现 4 的写集不够。
3. **再审 §6**：以真实 FFI 重排事务表，补 owner 桥接、恢复门、四类结果真值表、补偿互斥与逐窗故障验收。5a 不以原 G8 合成结算事实、同点 cold-copy 或文书签字解锁。

## 5. 评审来源与边界

RepoPrompt Oracle：同一个已配置模型 `CLI·GPT-6.3 Astra High`，两个互相隔离的新上下文、各一次初审和一次定向复判，不是两个不同模型投票。下列时间为 2026-12-31 上海时间。导出仅存于 gitignored `prompt-exports/`，权限 0600。本文按复判合并，初审中与补充源码冲突的表述不采用。

|范围|会话 / 导出文件|SHA-256|
|---|---|---|
|0P 初审 20:45:56|B6BC21 · `oracle-chat-2026-12-31-204556-untitled-chat-b6bc21-3b9f.md`|`238e7bdad7d4f96e879a32b89252a8674c766ec9b731dfc5daccd37f7174bdd8`|
|L3 初审 20:47:52|9CA54A · `oracle-chat-2026-12-31-204752-untitled-chat-9ca54a-a204.md`|`31c1e3f8032665fff7c6c9aa75f81061a9686e5895211cabd3d9b7d1d015058a`|
|L3 复判 20:49:43|9CA54A · `oracle-chat-2026-12-31-204943-untitled-chat-9ca54a-d3be.md`|`2fc50562d5e555504c1db7a48ec34839eb04217c01a385c9afd38d06f0a04701`|
|0P 复判 20:51:40|B6BC21 · `oracle-chat-2026-12-31-205140-untitled-chat-b6bc21-0e9d.md`|`973b074ccdae883ccc4edd4d0defa83f698a5b8ddae928f7404bcedf43f666ff`|

关键输入除计划外均按上述 Git commit 定位。复核摘要：G9 Gate `cb81e06289e1ea1f10e2ff12ecc1f262fcfbf5e24c7e23c48d10bff9e53199df`；`pg_guard.c` `d76a55a72c80451af338fa175750f2c285c80bc9a15dfadac2d2bf511e16c511`；`executor.rs` `9b5d6905902ce41fe7b30391131864cdff9edd3d4e39aa0d78d1c9f92bf495d5`；Wasmtime 52.0.1 `src/runtime/store.rs` `6bf93b070c7beca497fa2d43264c369baa3cfc86f7563eb5b71d2def397b9594`；V29 FFI `lib.rs` `c8c63604f23ab2ada66d5071da768434cc2b34b48305528259ce14aef3aad8ee`；Cordis `schema_v2.sql` `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`；`recovery.rs` `dd4048e6205da514ce55135b373b75ea0f67f7b8a6264eea1742cb66844f027b`。

未修改原计划、产品、测试、SQL 或历史证据，未运行构建、探针、数据库或真实 provider。本文不是实现审批或机器验收。
