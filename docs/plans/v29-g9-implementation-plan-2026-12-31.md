# V29 G9 异步多语言插件实施计划（R2）

2026-12-31 · `main` / `322dfadb4445e12d3d89c5c7114449762f4ce355` · **计划，G9 全项 NOT_RUN，非生产资格**。本文只登记未来工作；没有执行探针、构建、迁移、gate 或外呼。

**修订范围。** 本版回应 [R1 独立评审](../reviews/v29-g9-implementation-plan-oracle-review-r1-2026-12-31.md) 的 18 项意见。R1 中的 P 行号对应摘要 `a1000e5b…bed5a` 的原稿，不是本版行号。下文 `P-xx`、`L-xx` 是评审编号；`P1`–`P10`、`W/A/B/C/D/R` 仍为原 Gate 验收编号。**当前只具备隔离探索的设计输入**，技术可行性、锁图和上游受管能力须用新候选实证。

|先读哪一处|此次修订要回答的问题|谁据此决定下一步|
|---|---|---|
|§3、§5 G9-2（P-01 至 P-08、P-10）|现场停在哪个阶段？怎么让出、取消、回滚，并区分未进入和进入后无提交？|0E/0P 负责人先验证调度与安全点；若公共路径不可行，不能靠删语言放行。|
|§4、§5 G9-1/2、§8（P-09）|先准入、后安装执行器，哪些字节在哪一波起不可变？|M/N 分开冻结，I 按预先选定范围生成运行单。|
|§5 G9-4、§6.2–6.3（L-03/04/07/08）|B 怎样不挤占模型后继？谁交付 C、谁收旧债、如何防重复收费？|4 编码前先评接口与锁图，不等到 5 才补。|
|§6.1、§6.4–6.5（L-01/02/05/06）|哪些判断由真实 owner 给出？缺行、撤销、补偿和续接如何互斥？|5a 前查 B3/B5/B7/C2 证据；上游缺口不由本包模拟。|

## 1. 一页决策与派工索引

目标：用 WASI 0.3 的异步 ABI 形状让真实组件在一个 PostgreSQL step 内互调；等待外部结果时结束 step，而不是保存执行现场。验收的是一条从准入、执行、结算到新 guest 续接的资格路径，不是让数据库成为通用异步宿主。

**判读顺序**：`AGENTS.md` 的安全边界；`docs/plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md`（下称 Gate）§14 覆盖早期冲突，§1–4 的不变量和全量分母不删；`docs/designs/v29-g8-g10-common-contract.md:14–30` 定权威，`docs/plans/v29-g8-g10-roadmap.md:23–39` 定依赖。当前实现与交付记录校正历史计划，不把本计划的拟建符号说成已有。

```text
首批：0E 交只读锁包和 Rust 参考 ─┬→ 0P 真 PG 公共硬门 ─┐
     0P/C/M 可并行准备夹具     ├→ 0C C17 WAIT ───────┼→ 范围冻结 → 1 → 2 ┬→ 3 ──────┐
                              └→ 0M MoonBit bytes ─┘                    └→ 4 → 5 ─┼→ 6
同步 G7 合同与旧 pin ─────────────────────────→ 1、2；G2/G4/G5H 绑定 ─────→ 4    ↑   │
可提前只读审 §6，B3/B5/B7/C2 实际输入、恢复证据和 handoff 可行性 ────────────────┘   │
同候选旧版回归、逐项实测、两轮独立复核 ────────────────────────────────────────────┘
```

|包 / 规模|目标与关键文件（下文路径别名）|依赖 → 完成条件|
|---|---|---|
|0E L / 0P XL / 0C L / 0M L|§3 四个 `run_*_probe.py`；第一批只派这四人|E 先交坐标；P 证明进度与安全，C/M 决定语言；只出可行性结论|
|G9-1 L|`W/async_resolver`、`schema_v8_async.sql`、准入集冻结|§3 合流 → W01–W04、默认关、旧身份不动|
|G9-2 XL|`async_executor.rs`、Rust 参考、执行集冻结|1 → A01–A10、B06 在真实后端闭合|
|G9-3 L|C17、MoonBit async 树、`g9-parity.json`|2 + 各语言 GO → B01–B06 按原分母登记|
|G9-4 XL|`RT/g9_scheduler.py`、Cordis successor|2 + 受管绑定 + §6.3 接口与锁图审查 → D01–D05；与 3 并行|
|G9-5 XL|`RT/g9_continuation.py`、§6 子合同|4 + §6.1 全部消费项 → C01–C08；不可先接通再补恢复|
|G9-6 L|`RT/worker.py` 组合验收、`g9-manifest.json`、matrix/ledger|所声明的 1–5 → §7–8 同候选复验与分母对账|

**三层唯一写者**：L1 单 backend、单顶层事务、一个父 attempt，局部队列不是业务调度器；L2 只用 Cordis claim/fence、Harness fold 与条件 `advance`；L3 才有独立外部执行与新 guest attempt。全程默认关，只有显式、绑定候选的本地 qualification。禁止事务内外部 I/O、保存 Wasm 栈、第二调度/账本、生产 activation、外部 exactly-once、daemon/多 host、新 AgentPolicy 或替换执行循环。G7-X 剩余语义并入 5，不另等 G7-X、G8 整体或 G10；不扩 JS/TS、Go、Python、Erlang、Swift 或 C++。

路径均相对仓库：`W=v29/wasm/pgagent_wasm`，`L=v29/wasm/languages`，`V=v29/wasm/vectors`，`RT=v29/runtime`，`EX=v29/exec`，`CD=v29/cordis`，`T=v29/tests`，`DR=docs/reviews`。花括号分项展开。`v15/v16` 等指 SQL 文件后缀，不是迁移号。规模是协调复杂度，不是工时承诺。

## 2. 开工事实：可复用到哪里

|事实锚点（本 HEAD）|复用边界与缺口|
|---|---|
|`W/Cargo.toml:23`、`W/Cargo.lock:1411–1412`、`W/src/runtime.rs:12–69`、`W/src/trust_chain.rs:27–105,660–750`|Wasmtime `=52.0.1` 仅 runtime/cranelift/component-model。`configure` 开 component、fuel、epoch，禁 signal traps/Mach ports，stack 524288；全局 `OnceLock<Engine>` 与按 cwasm digest 的缓存，编译和反序列化同源。CORE/HOST 编入 WIT 与 manifest；旧 `wasi=off`、coarse 1s、fuel on、指纹重算不证明新 feature graph。Core 上限 component 65536 B、fuel 10⁹、memory 16 MiB、table 1024、输入/输出/序列化各 1 MiB、depth 1；Host 树限额另计，不能放宽旧值。|
|`W/resolver/src/main.rs:21–26,1010–1017,1512–1526,1802–1806,1920–1924,2345–2361`、`W/resolver/Cargo.toml`|独立 crate 不依赖 Wasmtime；async 函数 kind 2/6/10、async 位与统计已有，Future/Stream 仍 `unsupported_type_kind`。不能只翻 feature。`W/sql/schema.sql:1073–1075,1131–1133` 与 `W/sql/schema_v6_host_admission.sql:759–830` 展示 step 14→27 的准入/拒绝/context/approval 闭集演进。|
|`W/src/executor.rs:30–130,213–420`、`W/src/pg_guard.c:45,188–216,348–417,552`、`W/src/pg_guard.rs:290–332,418–433`、`W/src/host_import.rs:124–182`|Core 空 linker、Host invoke/query + step，旧结果含 string；同步 call/post_return、`Level::charge_store`、10ms OS 线程 EpochTicker 不等于 PG async 资格。guard 深度上限 8；C 捕获错误与子事务成对恢复才是可复用纪律。|
|`DR/v29-g7-conformance-matrix.md:11–21,51,86–149`、`W/sql/schema_v5_host_import.sql:159–205`|G7 限域同步已交付；X01 只证截断。append-only `step_execution_links` 存 root/parent/depth/PID/context/snapshot，不存 attempt、effect、obligation、intent。`step_query_logs` 是树内事实，不可拿 parent 列跨事务续接。|
|`CD/schema_v4_harness.sql:100–170,204–228,355,847–905`、`RT/harness_attempts.py:218–309,485–566,805,1127–1205`|SQL `s1_wasm/s3_process`、`g5/v25`；`FrozenTarget` 只接 S1，拒 S3。prepared/dispatched/settled/unknown/inverse_started/inverse_done/torn_down 七类，seq 与 payload digest 参与 fold。`DR/v29-g5h-r2-pass-evidence.md:19–65` 的 R2 限域结果不等于默认打开，更不替代 G9 真实绑定。|
|`RT/worker.py:115–136,280–328,361–410`、`RT/effect_lanes.py`、`RT/harness_dispatch.py:1–35`、`RT/cordis_sql_driver.py:52–104,213–219`|`effect_lanes` 与 `harness_opt_in` 互斥，Worker 只分 legacy/v25_model/native_tool，先 resolve 再 projection/send；旧 T2 有单连接单 commit 模板，driver `advance_v2` 有 commit 参数。新 lane 必须显式截断失败分支，不能落入普通 settle。|
|`v29/migrations.py:239–327,13554–13778`、`W/migrations.py`、`DR/v29-conformance-matrix.md` §3|Wasm registrar 14/15/16/25/26/27/28；g5h=g8s+18…24，g7=g5h+26…28，g8s-next=g5h+29/30/32/33，g8-local-agent 再加 31。**max=33，34 仅未知探针，6 永久保留**；`DR/v29-g8-g10-baseline-review.md` 的 28/29、路线图旧 31/32 均不用于分号。无 g9。|

### 2.1 历史交付分类，不转移资格

- `DR/v29-g8-delivery-ledger-2026-12-31.md:10–12,86–113,145–151`、`DR/v29-g8-a3-independent-review-2026-12-31.md:74`：A3 本地真实联合、B3-M 窄模型路径已存在，不能再按早期共同合同写“完全没有模型动作”。不证明通用 process owner、第二独立联合复现、控制字符 canonical 一致或 op31→settle 恢复；模型窗口 `RECEIPTED/in_doubt` 不重发。消费该输入域才要求补证，不为 G9 重跑外呼。
- `DR/v29-g8s-conformance-matrix.md:13–33,131–141`、`DR/v29-g8s-deviation-ledger.md:12–23`：S6 final-only 等限域交付覆盖早期待办；禁真实删除、PITR 不可得、跨进程 wake 未覆盖。流的 append/replay 不是 L1 stream 或 owner recovery。
- `DR/v29-conformance-matrix.md:4,54–59`、`DR/v29-final-review.md`、`DR/v29-deviation-ledger.md:15–29`：G8-F **33c58e1d** 两轮 37/37 是 reference freeze，不是本 HEAD 或生产资格。合成 durable send fact、零值死计数器、同点 cold-copy、删除 stream R2 chunk、operator 直插 debt 都不能证明 B 链。`DR/v29-deviation-ledger.md:30,105` 的 F2-RES-005T/005R 也未跑，max_steps 不能代替 tokens/wall-clock 或耗尽时的 stop_recovery；消费这两项须新增实证，不挡不依赖它们的局部 fuel/epoch。使用点替换检查与 native launch 未观测、同 inode 改写、精确 g2/g4 observer 限制须在被消费的路径补证；不要用 privileged fixture、plain driver 自身兼 observer 或手造 ledger 行替代。

## 3. G9-0：补证工单和决策树

`docs/plans/v29-g9-0-toolchain-spike-plan-2026-12-29.md` §§2–6 的 host-only 限制由 Gate §14.1 仅对下一轮 scratch 扩展。`DR/v29-g9-0-toolchain-spike-report-2026-12-29.md:11–41` 及 §§2–6：H1 宿主 suspension、H2 已有字节/静态解耦、H3 Rust echo/halve 与 import、H4 C17 export/raw lowering、H5 MoonBit bytes export/标量 import、H6 宿主 block_on；均不能推出 in-PG。`DR/v29-g9-0-language-expansion-2026-12-29.md` §§1–8 不增分母，Swift 进程实验尤其不证明组件 ABI。

每人只 Create 自己的 `v29/.scratch/g9-0-followup/<目录>/**`，无 Modify，禁止改产品、历史 scratch、共享 vendor、SQL、证据。四个未来入口见 §8。开始前登记 owner、截止时间（建议每语言从完整 E 包到位起两个工作日）、可复现实验编号、工具缺项；E 输出 immutable lock bundle，P/C/M 只按 digest 读取，输入不同视作新轮。每项两轮空目录重建和实跑，记录 §8.3 公共字段。

**0E / engine — 构建负责人。** 先在隔离副本盘点 `W/{rust-toolchain.toml,toolchain.lock,toolchain-v2.lock,resolver_manifest.json,host_runtime_manifest.json}` 与各 lock checksum。同步和 async 分 Cargo workspace、target、缓存、离线源；按 manifest 的 Rust 1.99.1、aarch64-apple-darwin、release、locked/offline、路径 remap 重建冻结 resolver；parser 坐标 `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`。核 `anyhow 1.0.103`、`serde_json 1.0.140`、ryu 偏斜及历史 188-crate vendor 缺 `async-trait 0.1.89`、`futures-executor/futures-macro 0.3.34`、`macro-string 0.3.0`、`prettyplease 0.3.0` 等，实际以 lock 为准；缺包报 `0E-offline-closure`，不联网补、不把 path patch 当正式坐标。

- 从 `W/resolver_manifest.json:8,32`、`W/host_runtime_manifest.json:90,105–108` 逐字节比 core 源树 `e1939c5d…d608`、core binary `b9cb58e0…a507`、host binary `223f4365…aecb`；`W/runtime_manifest.json:24–29` core engine `92f0f5dc…dc5a5`、manifest `092f01f3…414fd`，host manifest `ed653bba…84200`。缩写仅供定位，判据用全值，另比实际 native、linker、Config、预编译和加载行为。
- 新引擎精确 52.0.1 加 `component-model-async`；以旧实验 `wasm_component_model_async(true)`、`concurrency_support(true)`、`func_wrap_concurrent`、`call_async` 为待验配方，不靠废弃 `async_support`。Rust 参考先取 `wasm32-unknown-unknown` + wit-bindgen 0.64.1，guest 编译器另锁，非假设已装 wasip3。真实 import/export 即返及至少一次 Pending→wake→Ready；关 feature、关 concurrency、错类型、同步同名 WIT、错 profile 载入 cwasm/缓存互换必须拒。交付精确 feature graph、两套可复建身份、Rust A/B 组件和 WIT 草本。只多一个 OnceLock 不能隔离 Cargo feature 合并。旧指纹漂移先隔离重建；仍漂移停，另立新坐标走 A3 级 G5 再资格化及受影响 G6/G7，不能改旧 pin 追认。
- **E → P 输入（P-01/06/10）**：交付可解析的实际探针 WIT、编译出的组件类型面、导入/导出方向、传输原语与回调清单，以及仅用 byte list 假装异步的负件。分别列出 guest ABI、引擎内部实现与 PG 资源三层，记录 `component-model-async → async → wasmtime-fiber` 的实际构建图和所走路径。查本机 52.0.1 `Cargo.toml:47–48,74–75` 与 `src/runtime/store.rs:1120–1155` 可知 fuel 让出 API 存在；不等于新组件能在外层按时让出。

**0P / pg — PG 与 Wasm 负责人。** 仅用 disposable PG 与 `v29/.scratch/g9-0-followup/pg/**`，按 0E immutable lock bundle 的 digest 读取真实 async WIT 与 Rust A/B；本探针不接 Cordis、不写产品 SQL、无网络/文件 I/O。0C/0M 的宿主 GO 只作语言判断，不作 PG 证据。所有判据在首轮前预注册：PG18 构建、engine feature/config、总/单片 fuel、yield interval、单 poll/总时长、取消延迟、采样与两轮算法；实测只许收紧，不得考后放宽。每 case 固定六段：坐标→准入/进入→悬挂/负载→终止（完成/取消/错误）→清理/回滚→同 PID 新事务与两轮复现；逐段留证，不以 exit code 代替。同 PID 用 scratch 只读调试函数 读进程内非事务计数（entered/yield/wake/peak/fuel/guard depth/首因），持久事实由独立连接 observer 只读核对；两列分记，0P 未接 Cordis 时真实 settlement 记 N/A，以 scratch sentinel 零行证零业务写入，不得拿空表冒充。

- **P-01/P-02 让出、状态与可达项。** 单线程 local ready queue + `call_async` + `Store::fuel_async_yield_interval(Some(n))` 驱动，不靠宿主同步完成，不新增 OS 线程、外部 reactor 或忙等，也不用后台 PG API；先证初始化（`instantiate_async`/start）、根、嵌套子组件都把控制权交回最外层。fuel interval 不是墙钟上限；fuel yield 是调度让出，waitable/future 完成才是业务 wake，自动 repoll 不计；每次让出后在同一线程推进 epoch、检查 deadline 与 PG 中断标志，无进度有界退出。五态按下表分别列可达刺激、进入屏障与判据，未列组合记 N/A，不得用同一超时代替：

|态|可达刺激与跨连接屏障|判据与不可达项|
|---|---|---|
|纯 CPU，根和嵌套分别测|无 import 的初始化/start 与死循环，循环前不插 guest 检查点；首次最外层 fuel yield 后，由驱动在安全点发出已让出屏障。大总 fuel 下分别触发根 deadline 与独立连接 `pg_cancel_backend`，另跑小总 fuel 耗尽。|有首次让出、最大 poll、剩余 fuel 和期望原因；不能只靠总 fuel 或 watchdog 结束。|
|协作 guest|调用协议中真实取消点；在 guest 交回控制后发出屏障，由本地驱动向 waitable 发送一次受控取消并取 guest 确认，另测 PG 强制取消。|协作分支须见确认，无成功发布；不能以 PG 强杀替代。|
|静止 Pending|所有生产者均本地、无可就绪任务且无 wake 源，立即以无进度失败；同时测一个仍有可达生产者的合法 Pending。|无 wake 不再空轮询；不要求静止 guest 耗尽 fuel。等待中强制取消另在有生产者、已挂起未完成的路径触发，不把未到达的组合报通过。|
|自唤醒与真实背压|分别注入无状态变化的连续自唤醒、重复空 wake、以及容量已满的第二写；以传输等待状态为屏障，分支测消费解阻和取消。|记录实际操作进度、峰值、poll 与 CPU；重复通知可合并但不能重复完成，自唤醒无进度须有界失败。|
|同步 SPI / 锁等待|对 frame 写、query、审计、发布各选择真实访问的对象，由另一会话持冲突锁，`pg_blocking_pids` 核实指定 PID/阻塞者，分别触发本地超时、外层更短时限及 PG cancel。|每次命中指定阶段；不靠 guest fuel，不能重启外层计时。|

**M1 / P-02、P-07：先停稳再触发。** 显式事务先分配顶层 xid，按初始化、根、子、import 前后和返回记录 PID/xid、root/frame、组件摘要、poll 序列。资格夹具使用每案唯一键和两条连接，试验前锁定握手期限（建议 1 s，包含在根时限内、预留取消窗口）。控制连接先持专用放行锁。backend 只在最外层 poll 已返回、临时 PG 状态已清时，记录目标状态与递增序号，禁止推进队列/消费端；用无竞争的事务级 advisory 标记公布阶段，随后在 C 保护边界有界、可中断地等放行锁。控制连接用 `pg_locks` 与 `pg_blocking_pids` 同时核 PID、阶段键和真实阻塞者；错配即拒。普通对照释放锁，取消分支在保持锁时发 PG cancel，得到退出或超时再释放；清理必退控制锁和标记。不得靠 sleep，握手超时算试验失败。每案只设一个停点，锁不参与业务、不作为生产唤醒器。

|停点|冻结条件与分离证明|
|---|---|
|初始化/根/子首次让出|最外层已记录对应 CPU yield；握手只证此安全点能取消，**另以无握手计算样本**测实际最大片长和原生中断：外部见首个事务标记后发 cancel，不暂停驱动，目标是持续计算至中断；必须多次让出且中断在 fuel/deadline 前被观察。|
|协作、合法 Pending、背压|分别在取消点、未完成且生产者可达、第二写未完成且尚未读时冻结；协作分支由驱动在正常放行后先投递协议取消，再检查 guest 确认，PG 分支只证明冻结态的数据库中断。无锁对照必须实际完成消费/恢复，排除假 Pending。|
|发布前、释放中、阻塞 SQL|发布前冻结在最后一次资格检查前；释放阶段仅在安全 C 测试点注入，不能带着清理状态挂起 Rust。四类 SPI 锁等待用真实阻塞关系，不用放行锁冒充。|

分记进入、停点、请求、该态中断/确认、退出、回滚和清理；错阶段、未进入或缺证只记覆盖不足，必测子项不得跳过。普通路径回滚后同一 PID 读非事务诊断，独立 observer 读持久差分；对照未进入、已进入后回滚、实际提交 sentinel 三组。0P 不认领真实 Cordis settlement。A05 使用 **2 的实际候选库**内既有资格构建的一次性诊断槽（`async_guard.c` 与 `async_guard.rs`，登记在执行集），仅受限 SQL 读取本 backend 最近一次匹配 case 的有界计数和状态，不写业务表、不存正文；同库测试握手仅资格策略和专属角色双重匹配可用，默认关，负例验证普通调用零干预。不得用 0P 二进制或已回滚的行代证。

- **P-03/P-05 悬挂安全点与失败原子性。** 每次悬挂前断言异步 guard 的实际深度（类比 `pgaw_guard_depth()`）等于根 step 前深度，SPI 已 finish、无 cursor/portal、无可变 PG 上下文、ResourceOwner/MemoryContext 已还原；否则返回 typed `suspend_under_pg_state_refused` 并回滚，不进入悬挂。首版只允许单活跃 PG 分支；可悬挂帧不得处于 guard 子事务内且默认不做 PG 业务写入；写只允许根帧或同步完成的子事务子帧，失败子树必须零残留，调用方不得捕获后继续。若提前 release 子事务，后续失败必须毒化根并整树回滚，不能把已 release 的兄弟写入留成业务事实；同步子事务的兄弟隔离语义不变。测：子事务内请求悬挂被拒且回滚后零写入；A release 后 B 悬挂并失败，A 行随根回滚；双向 stream 两端不互等，互等即按无进度失败。deadline 在入口只算一次绝对 root deadline，所有 SPI/query/审计/发布取 min(root 剩余, 既有外层 PG deadline)，不得传零、重启或延长；持锁分别测本地超时与 PG cancel，有效期限不得晚于两者较小值。记录原 timer 的绝对期限、本地设置与恢复、PG 中断标志和控制连接请求。仅能正证纯本地时限时归本地超时；同报 57014、来源不明或同到一律按 PG 中断处理，不能仅凭 timer indicator 或错误文本降级。四类锁等待都测外层先到、本地先到、用户先到与近同时，全部禁止成功发布。
- **P-06 真 ABI 与背压。** 只用 0E 实际可解析的 async WIT 与真实 Rust A/B：A→PG host→B→A，B 的结果改变 A 输出；双连接/两独立 step 为反例。`future<u32>` pending→单次 resolve→consume，重复 resolve 拒；`stream<u8>` 容量先一块，首块写入成功，未消费时第二写 Pending，消费释放后同一次唤醒继续；比较读粒度与写块边界（不得假设相等）、顺序、EOF、零丢失、峰值/总量/digest。把 ABI 类型降级为 bytes 模拟的版本必须拒绝或失败；永久 pending、重复完成、越界、提前 close、坏句柄、typed error、PG ERROR 均不得成功。
- **M2 / P-04、P-08：三条 PG 出口。** PG 操作（包括 SPI、资源释放、诊断）只在 backend 原生栈的 C 边界执行；不从带 `PG_TRY` 的保护区回调 Rust，不从临时 fiber 直调 PG。每个可能 ERROR 的操作由本层 C 捕获，另设纯 C 外层保护错误复制与逐项清理；二次 ERROR 时只保留预分配固定状态码，不再次分配、复制或递归清理。分别记录首次业务错误、最高 PG 中断与清理错误，任一均可否决发布。`catch_unwind` 不能处理 PG longjmp。
  1. 普通 ERROR：成对恢复子事务、SPI、身份/GUC、ResourceOwner、MemoryContext 和 timer；校验真实事务层级与 guard 深度，再返回有限状态。注入 begin/release/rollback/CopyErrorData 失败、深度 8/9；二次错或无法确认恢复即污染，禁止继续业务，退至无 Rust 帧的 C 顶层终止并隔离 backend。
  2. 可捕获 QueryCancel：清理成功后退出 Rust/Wasmtime、在顶层恢复 PG 取消语义，核 57014、业务回滚与同 PID 新事务健康。先发生业务错误也不得吞掉取消。清理受损走污染隔离；在业务失败、释放、发布前均测竞争。
  3. ProcDie/FATAL：可能直接退出，**不承诺**先 drop、同 PID 诊断或原进程可复用。独立 observer 验旧 PID 消失、未提交事务回滚、零成功发布、外部资源回收及新 PID 健康；污染隔离亦走独立检查。只能在专用 disposable backend 做故障注入，不把强杀当普通取消通过。
- **P-07 判定。** 首轮前将阈值、时钟与统计口径写进锁包（建议单 poll ≤50 ms、独立取消样本根时限余量 >2 s 且取消确认 ≤2 s；无来源静止立即拒绝，空 wake 连续无进度达预锁 poll/时间任一上限即拒）。不是实测结论。为每个可观测计数器提供正对照，缺屏障、正例或所属出口的强制观测不得 PASS。两轮任一超界即该候选失败；缺材料 BLOCKED。若可复现必须跨栈 longjmp、依赖外部 reactor/新线程、无法限时中断或真 WIT/背压不可行，记 `0P-engine-interrupt-proof`、`0P-subtx-safety` 或 `0P-WIT-shape` 公共 NO-GO；不得删语言放行。

- **M2 / P-10 本版规范选择。** Gate §10 的禁止项在此明确为 guest 可使用的 stack-switching 指令/ABI、stackful async、业务栈续接；`wasm_stack_switching(false)`、`wasm_component_model_async_stackful(false)` 并拒绝相应组件。只允许引擎私有、同一 backend 线程/step/事务内的临时 fiber 在 polls 间存活；必须不承载 PG 临时状态、不可导出/持久化，记录实际运行路径、栈峰值、`async_stack_size`、`async_stack_zeroing` 和 pooling 时的 `async_stack_keep_resident`，按上述出口验证释放或隔离。此解释是**先于 0E 的设计合同**，不由探针结果自动放宽；如上位规范禁止引擎内部 fiber 或无法达成上述限制，停在兼容性审查，不以 feature 自带为例外。

**0C / c17 — C 负责人。** 从历史 clang 23.1.6 与相同 generator 起重新锁。callback stackless 状态机区分立即完成、注册 waitable set、WAIT、事件匹配 resume、task-return、取消/失败；一 subtask 一 owner，终态一次 drop，晚到事件不可二次完成。Rust↔C17 双向真实组件，强制至少一次 import WAIT→resume，至少一种 future/stream 往返，对照结果与错误 bytes。错 subtask、重复 close、提前关闭、取消、allocator 失败/超限均不成功；计分配峰值和净泄漏。只有 raw `[async-lower]`、EXIT、同步或宿主串两步不算。`0C-WAIT-resume` 未闭合不得进产品树。

**0M / moonbit — MoonBit 负责人。** 以历史 moon 0.1.20261218 为起点固定 moon/moonc、generator 和 component 化工具。Rust↔MoonBit 双向 async import/export，检查实际 WIT 无 string；成功和错误分别用字面量、拼接、非 ASCII、嵌 NUL 重新构造逐字节比，非指针 echo；至少一种 future/stream、取消与释放。隔离复现旧 `halve(7)` 得 `o\0d` 的 UTF-16/UTF-8 反例，拒未知版本、畸形长度、oversized；任一失败路径损坏或残留 string 不纳入。`0M-bytes-error-parity` 不靠修上游生成器放行。

**合流规则**：缺原始可复验输入/锁/vendor/PG → BLOCKED，未跑 case=NOT_RUN；只证部分机制 → CONDITIONAL；锁定坐标反复出现同一技术障碍且有最小反例 → NO-GO；全部正负、两轮字节和清理满足 → 该探针 GO。0C/M 宿主 GO 不是 B 组 PG 实证。

1. E 或 P 非 GO 或 Rust 参考不成立：停在 0，连 G9-S1 也不可开；公共 NO-GO 要换设计再立候选。
2. 两轴独立。语言轴默认 Rust+C17+MoonBit，C/M 只有可复现 NO-GO 或时间盒届满、具名阻断、失败证据与补证条件齐备才可缩减。能力轴默认 L1+L2+L3；若 §6.1 上游存在具名阻断，同样须在合流时预先形成独立限定计划和原分母差异，才可声明 L1 或 L1+L2。例如三语言均 GO 但 B5 尚无可靠恢复门，预先选“三语言 L1+L2 / G9-S1”，P3 仍全测，P6 与 C01–C08 明记 NOT_RUN，不能宣称完整 G9。缺裁决则范围不变，后续遇红即停，换范围须新候选与两轮重跑。
3. S1 必列语言、方向、层级和每个排除项。无 C17 则 B01/B02 不计；无 MoonBit 则 B03/B04 不计；只 Rust 再排 B05，不能声称 parity。B06 仍必测。缩减语言时 P3 原分母不满，纳入语言仍逐个两轮；仅 L1 排 P5/D01–D05 和 P6/C01–C08；L1+L2 仅排 P6/C01–C08，不能因 L3 缺证自动改称 S1。P1/P2/P4/P7–P10 不降；P10 同列原分母。任一纳入项不绿不授子范围 PASS。

## 4. 写域、迁移协议与停线

以下为未来实施写集，**未列路径一律 Forbidden**。所有包禁止改 `W/resolver/**`、旧 contracts/WIT、旧 resolver/expected/runtime/DDL manifests、旧 SQL/control pin、同步 loader/linker/runner 语义、已登记 migration（含 14、17–33）、旧审批、旧矩阵/台账/receipt、`v25/**`、`EX/native/v25-*/**`、`.loopx/`、他人文件与历史证据。不得改 G8/G10 生产开关。共享文件不并写。具体职责：

- **M 迁移单写人**：1/2/4/5 每次登记同时 Modify `v29/migrations.py` 及下列 `T/test_{contracts,cleanup_debt_registry,episode_registry,episode_snapshot,g2_successor_ready,g5_registry,g5_executor_registry,g7_registry,g8_joint,harness_attempt,harness_binding,harness_lifecycle,harness_r2_prereq,harness_registry,stream_model_append,stream_registry,stream_terminal}.py` 的受影响注册/探针断言和输出；无影响不改。1/2 改 `W/migrations.py`，4/5 改 `CD/migrations.py`。各包 SQL/DDL guard 也仅 M 写。
- **M 登记事务（P-09）**：先核 catalog/registrar、profile 和 guard。四次独立 additive 登记依次为准入、执行器、Cordis L2、Cordis L3；若从当前 33 连续分配，则暂算 `34/35/36/37`，每次未知探针分别 `35/36/37/38`。**不是预占号**。每波开工重读 `max+1`，若上游另有步骤或后缀冲突，重做实际闭包、编号与镜像，不预注册空 SQL。`g9` required=allowed=G7 集合加已交付 G9 和实际依赖的闭包，不默认引入 29–33。准入显依赖 28，执行器显依赖准入，L2 显依赖执行器与实际 Harness/snapshot/claim binding，L3 显依赖 L2 与已交付的 exec 前置。旧 profile 不加新号；只在 g9 校验 successor 差异，旧 guard 不得全局跳过。
- 同步 `REGISTRY_PROFILE_REQUIRED_VERSIONS`/allowed、`_accept_g9_registry`、`accept`、`main` 两种参数拼法和 usage；`T/test_g7_registry.py:202–203` 的非法名改 `g9x` 保留 usage/2。`v29/migrations.py:13154–13546` 等所有探针插入、名称、报错、输出和负例清理统一 max+1，测试另断言独立预期值；核 `T/test_contracts.py:1509–1516,1566–1570`，不能替换 2033 的 34 stubs。每次登记跑 §8 R05 全套。M 在 2/4/5 仅可更新 `T/test_g9_registry.py` 中本波独立预期集合与 probe；G9 新测试从首波起按独立范围清单校验每波预期集合及 max+1，不把未来迁移号固定到已冻结材料中。
- **N 原生单写人**掌管 async 构建、ABI、guard 和 trust chain。**H runtime 单写人**掌管 4→5→6 的 Worker/Harness/投影接线；语言作者只交独占树。**I 集成单写人**在首个交付切片 Create `DR/v29-g9-{conformance-matrix,deviation-ledger}.md`，逐波 Modify 它们与 `v29/README.md` 的 G9 节，6 Create `DR/v29-g9-final-review.md`。每包交接附实际路径差分、上游 digest、入口与停止结果；未闭合不得交下一依赖包。
- **统一回退**：任一漏拒、旧身份漂移、证据矛盾、清理失败即停止该候选；禁 enable、停止新 claim/dispatch，保留已提交 intent、receipt、unknown 和 debt；只读重读，不用旧 worker 接未完 G9 run。隔离新集群复验，不做线上降级、删表或改写历史。变更上游则重绑所有消费者。不得以 review 代替机器证据。

## 5. G9-1 至 G9-6 任务卡

每卡叠加 §4 限制；§7 的对应行是必测正负与证据，§8 的入口号是完整 argv，不是已执行记录。

### G9-1 · 合同、准入、默认关闭（M + N）

前置 §3 公共 GO、语言范围裁决与旧 pin。**Create** `W/async_native/contracts/pgagent-fiber-async-1.0.0-fiber/{expected.wit,contract.json,provenance.md}`、`W/async_resolver/{Cargo.toml,Cargo.lock,rust-toolchain.toml,build.py,src/main.rs}`、`W/{async_expected_contract_manifest.json,async_ddl_manifest.json,async_admission.py}`、`W/sql/schema_v8_async.sql`、`T/test_g9_{async_static,registry}.py`。**Modify** §4 M/I。执行与 L2 都不接通。

**P-09 路径差异须在 1 前确认。** `v29/migrations.py:6127–6168` 将原 crate `src/**/*.rs` 和 `contracts/**` 全部纳入 G5 构建摘要，即便新文件未被编译也会改变身份。因此本版相对 Gate §7/14 提议将新增合同与异步源放到 `W/async_native/{contracts,src}`、安装/升级脚本后移到 2、仅构造 intent 的模块随 2 冻结。原 control 保持不动。M/N 在 1 前把路径差异与同步构建输入逐项比对，写入交接清单；如上游写域不容纳、打包枚举溢出或 pin 漂移，停线重审，不得偷偷排除旧摘要输入。

**P-09 两次冻结，分开发布。** 本波只冻结准入集：实际 WIT 与类型面、resolver 源码/二进制/lock、admission profile、预期合同、准入 DDL/guard 与角色。`async_expected_contract_manifest.json` 绑定 0E/0P 已证的目标配置和 ABI，不预填尚不存在的库 SHA；`async_ddl_manifest.json` 不含执行器、扩展升级或未来 native 签名。此波 g9 仍使用原 1.1.0 扩展；不得安装缺符号的壳。验收可对真实组件做资格准入，但执行请求一律 fail-closed。G9-2 才首次登记独立执行集，之后不得改写两套已登记材料。测试脚本后续仅按 §4 显式同步探针与回归，不能借改测试追认旧字节。

1. 固定 `pgagent:fiber-async@1.0.0#fiber` / `v29-wasm-async-admission-profile-v1`。拟定 async export `step(input:list<u8>)`、async imports `invoke(handle:u64,op:u32,payload:list<u8>)` 与 `query(handle:u64,params:list<u8>)` 均返回 `result<list<u8>,list<u8>>`；op 只取注册编号。future<u32>、stream<u8> 的真实方向、签名与回调表以 0P 及入选语言实证冻结，不以 bytes 模拟。错误帧拟 `v:u8,code:u16be,len:u32be,detail:bytes`，合同锁版本、闭集 code、字节上限；拒尾随、截断、溢出、未知值，文本子域再验 UTF-8。**零 string**，无 WASI I/O/CLI/FS/network、共享内存、线程、guest 级栈切换、跨 suspension resource；`engine.wasi=async-only` 并非完整 WASI。

**P-10 兼容性门**沿用 §3：实际 WIT、模块指令、Config、内部 fiber 的生命周期与清理均须同一坐标实证。内部调度让出不等于允许 guest 栈切换，也不要求内部 fiber 在每次 poll 返回时已销毁；若不能满足原 Gate 的栈边界则停在 0。

2. 新 resolver 新 workspace、独立工具与 pin；对 future/stream 递归引用、嵌套限制、规范类型编码与计数加正负例，保留 async kind 语义。expected WIT 与实际 artifact 各自解析，比较 package/version/world、导入导出方向、async 位、精确类型与 allowlist；surface、expected-wit、context、section 分域。以 `W/admission.py:295,417–474` 为模板，不接受用户传 resolver 路径或自报摘要。工具在事务外生成声明；相同 loader 权威由受信 profile 选择并复验，不能在 PG callback 启动工具。准入集的 resolver 字节与旧 core resolver 分开 pin；旧 resolver 字节、默认和调用不动。

3. SQL successor 按 step 27 扩 admissions/rejections/approval/context、验证和绑定函数，仅允许三个成对组合。独立 approval/attestation 绑定 artifact、build、surface、parser、ABI、profile、目标和环境。expected manifest 记 WIT/source/provenance、resolver source/lock/binary；准入 DDL manifest 锁字节、签名、依赖、owner、ACL、固定 search_path 与默认拒绝。执行器上线后须额外核实 G9-2 的发布身份，不能单凭准入获得执行权。

4. 使用 `CD/schema_v1.sql:8–27` 既有角色。默认无 enable；仅 `v29_loader_admin` 经受限 publish/revoke 写候选摘要、环境、有效期和撤销代次；普通用户、PUBLIC、服务角色直接 DML/私有 native EXECUTE 全拒，SECURITY DEFINER 固定受信 schema、对象限定名、防临时对象遮蔽；生产即使有行也拒。入场、每个子调用和提交前受锁再验。角色审计必须在 g9 链另跑，`test_cordis_role_audit.py` 的 g2 不覆盖新对象；准入函数不得因执行集未交付而放宽为可执行。

5. **准入出口 S/Q/G**：两轮实际 apply、空 replay、rollback、篡改拒绝、cleanup；W01–W04 覆盖静态和真实 admission，执行入口未安装须明记未安装，而非捏造 native entered=0。默认拒绝、旧 core/host 指纹不动；P7 在每波复验。

### G9-2 · L1 executor 与 Rust（N + M）

前置 1 准入出口、0P 原坐标、P-10 兼容性结论。**Create** `W/async_native/{Cargo.toml,Cargo.lock,build.rs,src/lib.rs}`、`W/async_native/src/{async_runtime.rs,async_trust_chain.rs,async_executor.rs,async_import.rs,async_continuation.rs,async_reentry.rs,async_guard.c,async_guard.rs}`、`W/{async_runtime_manifest.json,async_executor_ddl_manifest.json}`、`W/sql/{schema_v9_async_executor.sql,pgagent_wasm--1.2.0.sql,pgagent_wasm--1.1.0--1.2.0.sql}`、`L/rust/async/**`、`V/g9-async.json`、`T/test_g9_async_live.py`。**Modify** §4 M/I。执行集独立 successor 依赖准入集；单独固定真实库 digest、Config/feature graph、engine fingerprint、caps、linker、编译选项、policy、control 摘要、扩展成员/安装升级脚本、DDL/ACL 和默认关闭；与 0E/0P 不一致退回探针，绝不追改 1。

**P-09 安装合同**：`W/pgagent_wasm.control:2` 默认仍为 1.1.0；`v29/migrations.py:5790–5801,6053–6066` 钉住文件。使用隔离 staging 的唯一原 control + 显式 `VERSION '1.2.0'`；不改旧 Cargo/lock、MODULE_PATHNAME、旧符号或共享安装。保留旧成员，新私有 SQL 函数指定单独库及实际 wrapper 符号（按 `W/sql/pgagent_wasm--1.1.0.sql` 先例），owner=`v29_wasm_extension_owner`、撤 PUBLIC。新建 1.2、1.1→1.2、1.0→1.1→1.2 要求成员、owner、ACL、运行时等价；缺库/符号、错库、旧缓存分别测安装、加载或执行前拒绝，不把检查不到当成功。旧目录闭集或身份漂移无法隔离则停 `extension-upgrade-chain`。

- 新库的业务执行仅导出私有 `_execute_async_step_native(bytea)→bytea`，另含 §3 仅资格可用的受限诊断读取符号（两者一起纳入执行集成员、签名、ACL 与撤销测试），外层受控 `execute_async_step` 限资格调用；检查同时加载两库的符号隔离。新 Config 编译与执行共源，由 0E feature graph 锁定：`wasm_component_model_async(true)`、`concurrency_support(true)`、`wasm_component_model_async_stackful(false)`、`wasm_stack_switching(false)`，fuel/epoch 同旧；`async_stack_size`、`async_stack_zeroing`（pooling 时含 `async_stack_keep_resident`）显式取值并入 manifest。缓存只存经核验的 Engine/Component，键含 profile、engine、compiler、async config、cwasm digest；先验证来源与 build 再 deserialize，跨 profile/配置命中算失败。复用 `Profile`/`ExecutionIdentity` 的核验顺序，不把旧 `verify_runtime_pins` 的 off 放宽；进 guest 前锁 admission/approval、run/principal、pin、能力、snapshot、attempt、预算，独立 entry 计数。此包用真实受控资格身份，不伪造 L2 完成。

**执行集重复验收**：1 中因入口未安装而不能提供 `entered` 的每条拒绝，在 2 安装后用同 ID 重跑，分别记录 SQL 拒绝、实际 native 拒绝及受控正例。SQL 前置截断时 native 返回字段仍 N/A，必须以真实入口计数前后差和正对照证明零进入，不能凭空补零。

- `AsyncRoot` 持 PID/xid、根 step、不可变身份/上下文、剩余额度、绝对 deadline、预注册 poll/yield 预算、首次终止原因、取消位和 bounded ready queue；`AsyncFrame` 每次 fresh Store/Instance、新 step、root/parent/depth、授权交集再剔除入场 grant，记录进入前异步 guard 的实际深度（类比 `pgaw_guard_depth()`），不增业务 effect。快照同根，句柄按 root/frame/generation 定域，禁止错目标、环、越深和重用。`AsyncWaitable` pending→ready→consumed 或 cancelled/failed，单完成单消费，重复 wake 合并、重复完成拒；`AsyncStream` FIFO 记录序号、双端 close、总量、摘要，容量先一块，满时写 Pending，消费后同一次唤醒推进，单块或累计硬超限失败，绝不截断。future/stream 只用真实 async 类型，不接受 bytes 模拟。`call_async` 用 `fuel_async_yield_interval` 单线程驱动，控制权必须回到最外层；fuel yield 只算调度让出，waitable/future 完成才算 wake，自动 repoll 不算业务 wake。每次悬挂前断言无未配对子事务/SPI/cursor/可变 PG 上下文，且只有一条活跃 PG 分支；可悬挂帧不在 guard 子事务内且默认不做 PG 业务写入；写只允许根帧或同步完成子事务，失败子树零残留、调用方不得捕获后继续；同步子事务的兄弟隔离语义不变。

- manifest 在执行前锁值：按 0P 实测与相应资格上限取严，区分树/帧 fuel、memory、table、stack（含 async_stack_size）、深度、调用/任务数、队列块/字节、查询次数/行数/时间、输出与序列化、deadline、poll 上限与无进度界，缺项拒。每片按实际增量收费，子消耗合到根一次；失败、取消、子回滚不返还。复杂度按实际 poll/块计，内存受全树限制。query 只用注册只读模板、参数绑定、RLS、截断拒绝与审计；所有 SPI 和 PG 状态操作走 §3 C 边界并在返回前完成，禁止持 cursor、可变 PG 上下文或未配对子事务挂起。deadline 入口只算一次，所有同步 PG 段取 min(root 剩余, 外层 PG deadline)，不传零、不重启、不延长；持锁分别测本地超时与 PG cancel。P-10：guest 可见 ABI 无栈切换；引擎内部临时 fiber 仅同 step 内存瞬时存在，不持久化、不跨事务、不携带 PG 状态；执行 §3 预先确定的兼容性门，0E 不自行放宽。

- 取消/不可恢复错误锁死首次原因，停止新帧，断开 producer/consumer，回收子至根、执行约定 post-return/清理，复核 guard 深度和发布资格；清理每步单独 PG_TRY/CATCH，分别保留首因、PG 中断和清理错误，清理错误不覆盖首因，清理失败即标上下文不可复用、禁止发布；可捕获取消在退出 Rust 后交还，FATAL 优先并按 §3 独立隔离，不依赖析构，`CHECK_FOR_INTERRUPTS` 仅经 §3 的 C 保护边界。同库 `async_continuation.rs` 只构造有界、版本化、无秘密的业务续接材料，外部目标仅返回 `external_target_requires_commit`，5 前不得派发。入口 A+S/Q/G+R03，复跑 0P 全反例、B06 和 A01–A10；A05 按 §3 五态的跨连接屏障证明 entered，同 PID 计数+独立 observer 双证，普通取消健康样本与清理失败或 FATAL 隔离样本分开；A07 必测 PG ERROR 与清理二次错误。可回收路径资源不归零、隔离未证、后台 PG、预算返还、child 子事务跨悬挂、忙等/自动 repoll 当 wake、普通路径 backend 不健康、或无法证明最外层让出即关；原 38 向量与 P1–P10 分母不降，任何纳入该范围的未跑项均阻断对应结论。

### G9-3 · 发布语言包（各语言作者）

2 的 ABI/执行器稳定及各自 GO。**Create** `L/{c17,moonbit}/async/**`、`V/g9-parity.json`、`T/test_g9_async_languages.py`；**Modify** `L/rust/async/**` 的互调向量入口和 §4 I；禁止改 runtime、同步语言目录和 4 的文件。各树必须含 `toolchain.lock`、`build.sh`、`build.json`，记录 source、WIT、generator、compiler、target、flags、组件化 argv、声明、两轮 raw wasm/component digest 及 admission/build/attestation 对应。C17 移植已证回调和有界 allocator，MoonBit 只用 bytes。入口 B：同向量逐个 caller×callee（含 MoonBit 与另两门双向）真实 PG 互调，至少一次强制挂起，校验子帧、错误、分块次序及摘要；同语言重建同字节，跨语言比语义字节而非二进制相等。只 echo、导出无导入、超限、跨步骤串接、错包或字节漂移停对应范围，不追改分母。

### G9-4 · L2 调度与结算（H + M）

2 后与 3 并行。先对当前候选复验 G2/G4 principal/session/run pin、claim owner/generation、G5H snapshot/budget/binding、B7 本包实际用的 late audit/settlement/replay；文件变化触发相应 A1–A6 重绑，历史 HM 或 r16 不外推。4 编码前由 H/M 只读走查 §6.3 的 B 投影、兄弟计数、锁序和预算；先确定接口，不提前实现 5；5 负责 T-S/T-X/T-R 等关联，OP21/33 与补偿仍由受管 owner/义务服务负责，本包只冻结 adapter、admission 与锁前置。L-03、L-04、L-07、L-08 的接口和锁图在 4 前完成设计复核；跨域 5 的实证不作为 4 的自依赖。**Create** `RT/g9_scheduler.py`、`CD/{schema_v15_g9_harness.sql,g9_harness_ddl_manifest.json}`、`T/test_g9_scheduler.py`；**Modify** §4 M/I、`RT/{worker,effect_lanes,harness_attempts,harness_protocol,harness_composition,harness_runtime_identity,harness_gateway,harness_dispatch,harness_teardown}.py`。不改旧 G5Invoker、不启生产 R2、不写 V25 ledger。

1. **L-04 专用适配器。** 不改 `RT/cordis_sql_driver.py:109–211`。旧 `step` 在 resolver 前就能领 ready，且会将带 V25 receipt 的 claimed 当投影恢复，`_context` 也不排除中间工具；因此仅靠 lane 分流不够。由 `RT/g9_scheduler.py` 的 `G9CordisAdapter` 在进入 worker 前按受信 run pin 固定路由，拒双 opt-in。`observe` 以业务 effect 去重计算活动数，等待 A 仍活跃；`context` 在分页前滤 B 与交接事件。`step` 在 4 即能经受限 SQL 领取普通 G9 ready 业务步骤（含初始 A）；5 再按 lineage 交付已 claim 的 C。绝不把等待 A 或 B 当成普通任务。非 G9 保持旧路由。`RuntimeWorker._drive_lane_step` 显式走 g9，resolver 签名不变；仅提交或精确重读才 continue，其余 stop/withheld，不进旧 projection/send 或 `worker.py:410`。G9 不另起轮询器。旧 worker 与受限写入口的隔离见 §6.3。

**M3 / 组合归属与有界推进。** 4 在 `RT/g9_scheduler.py` 创建真实资格组合工厂，`RT/worker.py` 在显式 g9 模式下、普通 `step()` 返回空而退出之前调用适配器的 `progress_once(run_id)`，不能只靠 ready 队列；4 未接续接时明确返回不适用。5a 注册 `RT/g9_continuation.py` 的推进器，5b 启用实际 owner；6 只复用工厂集成验收。每次进入 drive 和 T-A 后都先刷新并检查取消/恢复资格；若已有可交付的 A/C 或普通业务步骤就由 `step` 交付，否则对已提交的等待态至多推进一个 intent 的一个可恢复阶段（含不能拆开的 owner 调用），读取新事实再决定继续。T-A 返回已交接非终态而非 ordinary success。无工作、未决、等待批准、失败或零进度立即退出并返回原因；每次推进或交付消耗一次本轮驱动配额，统一受 `max_steps` 和绝对 deadline 约束，不重复扣业务步。禁止空转、把超限当终态成功或增设后台轮询器。首次与恢复都由原受管 Session 调用方按同一 run 显式调用 `drive`，冷启先对账，不能靠 UI 重连唤起。正例在批准已可取且预锁配额足够时只从真实 Session/Worker 入口走完 A→B→C；外部条件晚到时下一次受管 drive 从原键继续，禁测试直调内部阶段造进度。

2. **R1 L-03/L-04/L-07 身份。** `harness_protocol.py:680` 的 1…256 字节与 ABI 闭集内新增仅资格路径 `s1_wasm_async` + `pgagent:fiber-async@1.0.0#fiber` + execution_lane `g9`，不带 V25 boundary_digest；不能只放宽全局 ABI。C 不是新业务 effect：effect 仍是 A，`derive_attempt_id(A_effect,aC,fC)` 派生 C 的 harness UUID（≠A），新 root/step、fresh Store/Instance；B 永不进入此 profile，身份见 §6.3。`FrozenTarget` 绑 build_id/logical_artifact_id、contract/descriptor/budget digest、强制 pin；`build_attempt_identity` 从受信材料生成。`adapt` 与 `HarnessAttemptRecorder` 四个 `_…_payload`、`request_for_event`、teardown 的 PROFILE_ABI_VERSIONS/EXECUTION_LANES 和 `_binding_error` 对称校验；v15 successor 同步 `event_payload_valid`、`harness_event_append`、`harness_attempt_fold` 与 identity 读取，4 只加 g9 的 `harness.aborted` 与历史 fold 分支，5 的 v16 再加 `harness.handed_off` 及 §6.3 的全部关联与受限入口；旧七类、CBOR、S3 拒绝、g5/v25 组合不变。测 seq gap、digest 错、越序、新旧混配及 C UUID 唯一。

3. **R1 L-07 准入与旧 prepared。** `HarnessGatewayConfig` 显式注入 G9 invoker；`_profile_material/_attempt_material/send` 先构造 canonical prepared。`SqlAttemptAdmission.admit` 只有 fresh→`_execute_fresh`；replay→`_replay_committed` 读 `read_terminal_payload/read_committed_outcome`；pending/unknown 停读；conflict/stale/refused/integrity_error 零执行；prepared 在 T1 单独确认提交，不能把 step id 塞进 prepared/dispatched。**历史读取不授写权。** 以 `(effect_id,attempt,fence,attempt_uuid)` + seq/digest 只读 fold；A 已 handoff 或 C 已换 fence 后仍能读 A，重呈旧 append 必 stale。未决 prepared 由 Cordis 恢复负责人按原 attempt 登记唯一可见待核查债；核实旧事务已决且无 terminal/handoff 后，原 claim 仍有效按第 5 项处理。若已过期或换代，仅当前受限恢复 writer 可锁验代次和终止证明，按旧 UUID 追加一次 audit-only `harness.aborted`（无 step、无伪 dispatched），不改新 claim 或恢复旧执行权限；已存在 handoff/terminal 只读。无证明保持隔离，重读与升级有明确责任人。

4. **R1 L-08 T2 与锁序。** 参照 `G5DispatchTransaction` 建 G9 T2：唯一 writer 入场 IDLE、非 autocommit，确认 run_stream_state；首语句取 §6.3 的 advisory(24,1)，按实际入口预锁 A（必要时 B）→ run/generation → intent/绑定，requests 留在实际 advance 入口内取。按 `RT/harness_dispatch.py:332–370` 从 prepared 的实际序号 1 追加 dispatched（expected_entity_seq=1，实际 2），同事务锁验 claimed/attempt/fence/token owner/generation，调用一次 L1，必要时 episode snapshot CAS，提交前重验 cancel/revoke/approval，通过专用受限入口复用 `advance_v2` 的条件结算语义（known_not_sent 用原 not_sent 合同），terminal settled/unknown 仅在有真实 step 时绑定 root。按 359–362 行，settled 成功/失败绑定 `effects.outcome_digest`；not_sent/cancelled 无 outcome，核回执/原因/状态，不合成 digest；unknown 不带 receipt_digest，核权威 unknown 与 debt。由 append 邻接投影，一次 commit；子帧只留 step link/费用，无第二 receipt。5 的 handoff 是专门分支，不执行普通结算。

5. **R1 L-04/L-07 失败、恢复与 T-R 交付。** 可提交 typed failure 经条件 failure settle + settled；不确定结果经 unknown + debt。PG 错误/guard/CAS 令 T2 全回滚时仅 prepared 可能已在；commit ACK 不明废弃连接，在新可信连接按原身份 refold，不补跑。只有权威确认回滚且原 claim 仍有效，才由同一 Cordis successor 的恢复入口锁验后以专用 abort 事实关闭 prepared（无 step、无伪 dispatched），按未入场/已撤销/执行不明分别走 not_sent、cancelled、unknown+debt；未证明时保留 pending、记待核查债，旧 fence 只读。**T-R 提交后立即崩溃只能交付原 C**：adapter 从 lineage 与 A 的 C claim 重读交付，不重新申请 C；同一逻辑 owner、有效 lease/fence 且能证明仍未入场时才允许首次执行，按原 C UUID 竞争唯一 fresh admission。换 owner、过期或无证明只核查，不重跑 L1；并发由 prepared/claim CAS 去重；prepared-only 按失败恢复，不再分配 C。等待超时只触发核查，不自动接管；A 退出按 §6.5；B 影响未明时，已核销不退、未核销保持 held。测试重复收口、恢复 ACK 丢失、终态已存在零新结算，及旧 worker 竞争、重启、分页历史不抢 B、不发送、不改业务。撤销先权威写入再拒新 step；提交先赢则迟到只 audit/debt。复用 `RT/{harness_inverse,harness_debt}.py` 的 inverse 与 cleanup debt，不能替代外部补偿。入口 D + R2 回归；若不能证明锁序、observer 独立、异常不降级或 B7 重读，停 `G9-4-worker-transaction-map`。

**T-R 与 T1 间的空窗（L-04/07）。** 未换代且有效时仅原 C 竞争一次 fresh admission；过期、换代时由当前 Cordis 恢复 writer 与 T1 共锁并先封闭该 C 的新 admission，查 lineage、原事务终局、原 C 的事件和 step binding。若 T1 确证从未进入且 T2 不可能在途，按 §6.5 无 C 执行的失败/取消出口终结，保留原 lineage，不能伪造 prepared/aborted；否则创建唯一 `(intent_id,c_attempt_uuid,reason)` 隔离债，原权威负责核查，不能续领。已 prepared 走上述 abort 分支。T-C 已提交后冷启只重读原终态、业务回执和 `(A,0)`，核零重入、零重扣、零新后继。

   4 的 D01–D05 只测 L2、旧入口拒绝及历史隔离。C 的交付、B 的隔离投影、T-R 崩溃与跨域额度核销是 5 在 v16 到位后追加的强制 C 组用例，不让 4 先建占位表。

### G9-5 · 受管续接（H + M + N）

只在 4 与 §6 独立审查及上游输入均通过后实施。5a 在 4 的 abort 与历史读取上增加 handoff 对称 fold、对接受管桥接接口和隔离投影，验证旧 lane 不可消费、A 等待不推进；5b 前先在该绑定上完成无动作的组合验证，5b 才连接受管动作与恢复；5c 跑全窗口。**Create** `RT/g9_continuation.py`、`CD/{schema_v16_g9_continuation.sql,g9_continuation_ddl_manifest.json}`、`V/g9-continuation.json`、`T/test_g9_continuation.py`。**Modify** §4 M/I、`RT/{g9_scheduler,harness_dispatch,harness_attempts,harness_protocol,harness_composition,harness_teardown,worker}.py` 仅接 handoff/重读；B effect 仍由 g9 分支按受信关联转 V25。`RT/{settlement_projection,cordis_sql_driver}.py` 与 `EX/{native.py,obligation.py,seam.py,native/src/lib.rs,schema_v1.sql,schema_v2.sql,schema_v3.sql}` 只消费，不补写。缺 V25 能力另开上游 successor，禁止用 fixture 或临时表顶替。入口 C + V25 回归；任一窗口失败停，详 §6。 2 冻结的 native 不再改：2 已按合同返回有界外部目标描述（不派发）；5 仅接收、重验并持久化该材料。

### G9-6 · 最终组合（I + H）

**Create** `V/g9-manifest.json`、`T/test_g9_integrated.py` 与 §4 收尾；**Modify** §4 I、纳入 L2 时才修改 `RT/g9_scheduler.py` 与 `RT/worker.py` 的集成断言接线，不延后 4 的组合工厂或 5 的推进器。`RT/{harness_runtime,harness_runtime_compose}.py` 仅对照，不改旧默认。全量要求真实 Session/driver→RuntimeWorker.drive→L2→L1→受管 L3→fresh guest→唯一终态，同 run 贯穿观察；禁用、错身份、撤销中断、恢复、旧 worker 遇新 run 拒绝，与明示 S1 同路径子集对照。入口 I 及 §8 全量；任一红项回所属波，重建候选再两轮。不得重写旧 gate 或宣布生产启用。

## 6. G9-5 L3 子合同（可独立评审）

### 6.1 准入清单：不是“有这个函数”就放行

|实际消费|必须交给 5 的当前候选证据|缺口影响|
|---|---|---|
|B3 Driver/permit/action|实际受管 owner、有界 lease、强制有效 approval、独立义务/claim/boundary、使用点校验及事务外真实本地 process。上游须先证实 OP20 与 21 之间可阻断的受管桥接接口、失败零动作及授权竞争语义；5a 只负责 G9 关联实现。|仅一体化 FFI 没有该接口时停 5：另立上游交付，不越 §4 写集。首套无网络、合成输入、真实受管进程，不用 fake owner，不新增外呼入口。|
|B5 lifecycle/restore|原身份 restart、owner generation/fence、响应归属、结算恢复。所有缺行判断前有同代连续性及原事务已决证明；上游提交真实恢复分类与停派发证据，5c 在 G9 上复验。|不是 A4 正常路径；消费模型还需补 op31 promotion 和 canonical 控制字符域。缺受管恢复路径时停 5，不以 G9 自己的未来实测作为自身开工条件。|
|B7 Harness|4 的条件结算、late audit、历史重读，现有身份与状态可见；G9 专用 handoff fold 是 5a 的首项出口，不是开工前置|只挡实际消费者，不等所有 HM；缺本包事实阻断相应 4/5。|
|C2 external inverse|实际补偿策略、独立尝试、预算和未知处置；真实 owner 结算|不以 cleanup、单纯只读或模拟撤销替代。未齐则 5 不开。|


**分段证据门，禁止循环依赖。** ① 在 5a 前，B3/B5/B7/C2 各自单写人以通用受管测试身份交付真实接口、FFI 门控、签发/消费、归属 CAS 与唯一性、撤销、恢复、补偿及跨域锁序证据；4 交付 L2。此时不要求证明尚不存在的 G9 表已绑定。② 5a 的 M/H 用 v16 建立 §6.3 关联，接通受限调用、历史 fold 与隔离投影；禁止实际外部动作。③ 5b 前，M/H 与上游用真实 G9 身份验证排重、锁闭包、T-X 与授权各负例，在各指定负例阶段或最终授权处拒绝，动作计数为零。通过才允许 5b 的真实本地动作；5c 对应完整恢复/补偿与各窗口验收。任何缺项停在相应边界，不降低 §6.1。
评审输入为本节、当前源码身份、锁序/角色矩阵和四项证据索引；独立复核人逐窗核对，结果进 G9 ledger。缺项时 G9-5 与 C01–C08 均 NOT_RUN，可先做接口审查，不能靠签字解锁。首套同 run，不创建 terminal successor；将来若用 successor，先补当前 A2 候选证据。

### 6.2 实际权威与三身份

- `EX/obligation.py:1–3` 是空门面，不是服务缺失。`EX/schema_v1.sql:259–290` 的 `external_obligations` 以 obligation_id 为 PK、external_execution_id 唯一、generation CAS，effect 仅逻辑引用。`EX/schema_v2.sql:190–213` 的预算与 16 方法 dispatcher 是基础；以 `EX/schema_v3.sql:331,396–435,909–929` 的 v2 路由和实际安装定义为准。`v29-exec-seam/v1`、v=1、method、payload、request_key；principal 取 session_user。写回执 `obligation_receipts_v2` 按 principal/key，method 或严格 payload digest 异则冲突，get 只读不占键。create→planned，按已登记边推进 boundary_committed/executing/evidence_ready/settled 或 visibility_unknown/unknown、compensating/compensation_not_sent、resolved_not_sent/resolved，禁止自创边。
- **执行路径以真实 FFI 为准（L-02）**：`EX/native.py:413–423,690–830` 与 `EX/native/src/lib.rs:1700–1756,1289–1507` 的 `v29_owner_execute → owner_execute_flow`。先核 `ToolResultBuffer`，存在、损坏或读失败均停发入核查，不能覆盖。用 `EX/ledger.py` 对账；`EX/native/v25-owner/src/{owner,recovery}.rs` 是对照，`dispatch_once` 的 ACK 重读和 `RecoveryRequired/SecondExternalIoBlocked` 不能充当真实 FFI 已接入恢复的证据。`RT/harness_process_v25.py:30` 的 frame invoker、`FixtureSeamPort` 不证明完整 custody。

|身份|稳定键、关联与 fence|唯一写者|
|---|---|---|
|A parent|run、episode/epoch、fiber、effect A、attempt A、fence A、owner、driving_generation、派生 Harness UUID A、root step A；`K=(attempt_uuid_A,step_A,intent_digest)`|Cordis claim/Harness、Wasm step writer，各写原对象；受限 Cordis handoff 绑定 K|
|B external|不占 A 后继槽的独立 Cordis effect B 与其 claim token；稳定 external_execution_id B、origin_execution_id、obligation_id、policy、generation；V25 `(execution_id,attempt_B)`、original/current fence、incarnation、lease、ticket；不等于 A/C 的 attempt|`v29_obligation_service` 经既有受控函数独写义务；V25 owner/ledger 独写执行、boundary、outcome、settle，permit 仅内存一次性；projection 仅写 B 的 Cordis 结果|
|C resumed|同 run 的原业务 effect A 上新 attempt/fence/claim、派生 UUID C≠A，新 root step C≠A，fresh Store/Instance；`resume_key=H(intent_id,B execution/attempt,ticket,settle receipt digest)`|Cordis 唯一 consume 入口建 C claim；Wasm 写新 root，depth=1、parent=NULL、root=self。跨事务关系只走 lineage，B receipt 不是 guest ID|

`H` 采用版本域 + 长度前缀的规范字节 SHA-256；intent 覆盖目标、请求、业务续接数据、profile/pin、授权/预算、父身份和补偿策略；写操作 key 按 `K+phase+逻辑尝试/预期 generation` 派生，ACK 丢失重读原值，绝不重新采样生成键。外部 idempotency_key 随 B 逻辑请求固定，不把物理重试次数冒充新业务。区分 `input_bytes_sha256`、`DispatchRequest.expected_wire_sha256`、Harness CBOR、SQL canonical outcome、公开信封各域。

### 6.3 拟建事实与锁图

**L-03：B 不占 A 的后继槽。** `CD/schema_v1.sql:538,552` 要求 parent/ordinal 同空或同非空，且成对唯一。`CD/schema_v2.sql:2445–2454,3103–3120,6357–6363` 在最后一个工具成功或失败、无 unknown、结算前 remaining_steps≥2 时固定生成 `(A,0)` 的模型后继。B 因此是独立受限 `tool_call`，`parent_effect_id` 与 `ordinal` 均为 NULL，run/fiber/episode 同 A，受信 pin、key、call_id、args、descriptor、contract 仍核验。T-S 在 `g9_continuation_claims` 固定其 ID，T-O 通过既有逻辑引用建义务，**T-O 已确认才在 T-K 的 Cordis 短事务创建并 claim B**，不暴露 ready；后续由 T-X 绑定真实 V25 claim。不得把 B 塞进 batch、兄弟计数或普通业务历史。C 仍在 A 上，只增加 attempt/fence。首版仅独占单工具 batch、无活动兄弟、A 无子 effect，每业务根只跳一次，C 再请求外部目标拒绝。正反两路强制 C 产生下一模型步骤，各核 `(A,0)` 恰一行、业务扣步一次，不能用预算耗尽绕开。

**L-04：等待、原 C 交付和旧路径隔离。** `CD/schema_v1.sql:542–551` 现无等待态；v16 additive successor 在 Cordis 权威内为 G9 A 新增受限等待态、匹配 CHECK 和 handoff fold。T-A 原子释放 claim、保留原身份引用、无 terminal outcome，不消耗 `requests_effect_unique`（:607）。等待计活跃、不可 seal/重领；同步核 cancel、refresh、回收、投影及历史。T-R 一次 CAS 在原 A 上授新 claim 并写 lineage，C 未入场时仅 §5 适配器可交付同一 token；T-C 的结果和 root 绑定同事务。测 T-R 后崩溃、两 worker 并发、旧 owner/过期、prepared 后崩溃四组；原 C 至多首次执行一次。无损扩展不了则停 `L3-Cordis-handoff-writer`。

4 起用独立资格 principal 与受限 SQL 函数；由 v15→v16 additive successor 在普通 claim、refresh、advance/v2、settle 的服务端入口按已锁定的真实 run/pin/关联拒绝 G9 专属状态，不能只靠 Python、可设置的 GUC 或调用者自报。G9 专用入口也拒普通 run。5 扩到 B、等待与 C 的全部写者；普通 not_sent 不检查 batch，必须单列。老驱动的直接 SELECT 并不自动过滤 B，故旧 worker 不分配 G9 run，资格入口按真实身份拒绝旧组合；受管历史只经专用查询，禁止把旧 `_context` 当过滤器。重放或读取可见不等于授权发送。以旧 worker 并发、权限负例和历史分页证明零新 claim/外呼/收据、B 不入业务上下文；无法阻止旧路径消费即停。

**B 的隔离投影（5a 必证）。** `RT/g9_continuation.py` 给 `SettlementProjectionWriter` 注入只限 B 的 driver 适配器，复用 `_facts/_validate_facts/_response_body`、request_key、精确 replay 与 `project_effect` 签名。其 advance/advance_v2 仅把原 canonical envelope 送到 v16 的 `advance_g9_external`：共用 Cordis requests 和 effect 权威，锁验 B 绑定、目标 pin、原 token、V25 已提交事实和 digest，仅按 §6.4 允许的事实形状条件结算 B；无完整投影链时禁止强行调用；禁止推进 reducer、改原 batch、生成业务 successor 或双写 receipt。普通 advance 及通用投影拒 B，专用入口拒非 B。测 B 前后 state、remaining_steps、兄弟数、队列、requests 差分，只有 C 的正常终结推进原业务；无法隔离则停 5a，不绕行。

**L-08 / M5：分开核销 B 和 C。** 唯一余额来源是 Cordis 的 run 行与该 run 锁下的 intent 预留，非 worker 内存。B 的 run 级动作上限来自创建时固定的可信 pin，所有 intent 必须绑定同一上限摘要；可用量 = 上限 − 同 run 的 `b_state` 为 held 或 accounted 的额度之和。C 可用业务步 = `runs.remaining_steps` − 所有 `c_state=held` 的步数。T-A 按 §6.3 顺序取得 advisory、effect 和 run 锁后再查余额，任一不足均整体拒绝；同时置 B/C 为 held。所有竞争扣步、预留、核销、取消和恢复者都锁同一 run，普通扣步不得动预留，C 只可使用自己的份额。冲突、缺 pin 或存在未纳入的扣费入口即停。

- B：OP21 提交且 26 已证后、E 前，按不可变 `boundary_id` 唯一关联 execution/attempt/wire digest，将 `b_state` 从 held CAS 到 accounted；重放只读，不为 E 重新授权。已核销不可退款。仅确证无边界且无动作才可释放未核销预留。边界已决但核销中断只补同一笔，未决保持 held。
- C：T-R 不收费；T-C 正常业务结算在同一事务把 `c_state` 从 held 转为 accounted，扣一次 remaining_steps；已证永不执行的 C 按 §6.5 释放，不退 A 的既有消耗。执行是否发生不明则保留预留和债，已证执行失败的处置见出口表。分别测试仅余一份时两次并发预留、B 已核销而 C 永不执行、核销 ACK 丢失、取消及 unknown，核两种余额不超发、不重复收费。

**L-02/L-06 协作边界。** T-S/T-X 仅持久化受管身份及关联，OP20/21/33 不归 Cordis writer 所有。T-R 和补偿不得同时取得推进权；关闭 resume 不等于禁止迟到影响的补偿，详 §6.5。

只加以下协调关联，不复制 ledger。UUID 按原列，execution_id 为 text，计数 bigint，时间 timestamptz，摘要为小写 hex64；约束对应类型、角色、receipt PK 和跨 schema 引用须先完成 `L3-schema-binding` 对照，逻辑引用不擅加跨域 FK。仅受限 writer；协调版本列按 CAS 更新，其余行 append-only，拒直接 DML、更新/删除/截断，不回填历史。

|拟建 Cordis 对象|字段、唯一性与生命周期|
|---|---|
|`g9_continuation_intents`|intent_id UUID PK、K UNIQUE 且每 A step 最多一个；A 全身份（原 attempt/fence 与等待转换时的 generation）、pin/build、profile/ABI、policy、target/input/budget/binding/snapshot digest、有界版本化 intent_bytes、state/generation、互斥分支、补偿影响键（有值时唯一）、reserved_step、外部额度与上限摘要、独立 b_state/c_state（各 held/accounted/released） 与 boundary_identity UNIQUE（核销后非空）、created_at 非空。仅允许无秘密的业务数据，不含 credential、连接、handle、permit、task、栈。|
|`g9_continuation_claims`|intent_id PK 引用前行；claim_owner/fence、generation 从 1、claimed_at；首次固定 B effect UUID、external_execution_id、obligation UUID，各唯一；T-S 只固定身份，Cordis claim 在 T-K 落账；V25 claim 的精确关联在 T-X 落账。只按 CAS 更新协调版本，不发 permit，不自动超时接管。|
|`g9_external_bindings`|intent_id 与 B effect 各自 UNIQUE，一次写入 Cordis B attempt/fence/owner、run generation、V25 execution/attempt、original fence、ticket digest、input/wire digests、obligation/generation、pin 引用、批准引用摘要；在 T-K 取得真实关联后、T-B 前一次写入并持久确认。不是新许可或结果表。|
|`g9_continuation_lineage`|intent_id PK、B 三个稳定 ID、attempt、obligation_generation、ticket/outcome/settlement_receipt/projection digest、resume_key UNIQUE、A effect（C 不另建 effect）、UNIQUE(A effect,c_attempt,c_fence)、c_attempt_uuid UNIQUE、created_at；在分配 C 时一次写。|
|`g9_resumed_step_bindings`|C attempt UUID PK、实际 step UUID UNIQUE、intent 引用；T-C 追加，不预造 step、不回写旧 link。|

**L-08 锁图。** 现有 `CD/schema_v4_harness.sql:492–501` 先取事务 advisory(24,1)→effect→run；`CD/schema_v3_projection.sql:59–85` 的 not_sent 是同一 advisory→requests（effect 键、principal 键）→effect；`RT/harness_dispatch.py:332–354` 的 T2 先 append 再 advance，不能声称整个 T2 都先锁 requests。共同 advisory 能串行这两个入口，不能据此断言已有死锁或所有路径均安全。

拟建 G9 Cordis 写入按事务边界列首锁：T2/T-A、T-S、Cordis claim、T-X、T-P、T-R/T-C、cancel、abort、补偿分支选择均在任何行锁前取同一事务 advisory；已有行依次 A（C 同行）→B→run/generation→intent/claims/关联/预算，最后进入各自 append、CAS、requests、allocator/stream 闭包，记录嵌套实际顺序；不存在的行靠唯一键裁决，不能声称锁住了空集。requests 可晚于 effect 的前提是**所有竞争路径先持共同锁**或已证明无反向依赖。不得携带先锁 run/episode 的外层事务进入。V25 自有事务不推定持此锁，禁止跨事务保锁：M/H 在 4 前列每一普通/新入口的锁、角色、交集与反向依赖；涉及批准/撤销、义务或恢复的跨域交集另由上游给出统一预锁顺序；5a 前先证上游通用顺序，5b 前再证实际组合。无覆盖证明即停；双连接反序实测扫描/发布/撤销/取消/补偿/恢复与 lock_timeout，核完整回滚、重读、无残留。业务取消以持久提交判先后，`pg_cancel_backend` 不是业务取消回执。

**共同锁闭包验收单。** 4 前枚举普通 advance/v2、append、会话刷新/取消、episode CAS、seal 和所有扣步入口；5a 前补上游 OP20/21/33、approval_issue/revoke、义务状态、restore fence 和补偿，5b 前把 T-X、T-P、T-R、C 交付逐条展开到实际嵌套 SQL。每个组合入口先取共同 advisory，再按前述 Cordis 顺序；参与权限/代次决策的上游回调亦须在取任何行锁前进入同一串行域，追加顺序为受管恢复代次→义务/执行身份→批准行（同类按稳定键）→内部写路径。旧入口不能无损遵守时，须有上游统一预锁与无反向等待证明，否则禁止接线。禁止在外部动作期间持锁。核竞争双方的首锁、等待图与提交顺序，不能以“没跑出死锁”代替覆盖。

### 6.4 提交序列与 resume-ready

**B3 的签发顺序不能靠重放改参数（L-02）。** `EX/schema_v3.sql:434–468,1343–1379` 的 create 用 principal/key/method/payload 识别重放，approval_issue 需要已存在的义务。`EX/native/src/lib.rs:765–820` 现从 create payload 解析可选 approval_ref；`EX/ledger.py:351–362,615–622` 的边界服务调用只额外传 boundary_ref。现状不是 G9 所需的闭环。上游必须先交付分阶段受管调用：T-O 固定原 create 字节，不带未来的 ref；O 已证后由既有受权签发入口独立签发，锁定到同一 obligation/run/policy，受管 owner 在 20 前取得并验证独立绑定，21 在写 boundary 的同一短事务向服务传入同一 ref 并原子消费（`EX/schema_v3.sql:735–776`）；33 只复核该消费及有效性（:1184–1214）。不能给已提交的 OP30 换 payload、重新造义务或绕过核验。缺签发、已撤销、错误绑定、消费回滚、33 前失效和 ACK 丢失分别测零动作。

**真实 FFI（L-02）**：`EX/native/src/lib.rs:1353–1506` 的 `owner_execute_flow`（非 vendored `owner.rs`）序为 OP30→20→21→26→32→22→IDLE→时钟→条件 33→IDLE→动作；22/33 在 21 后。21 只认 Committed，Replay=`boundary_replay_no_action`，Unknown/Conflict 立即失败零动作；20 Unknown 即败；30 的 Committed/Replay 只证 generation=1、planned、同义务，不授权。

**目标协议。** 以下是对 G9 的约束，不是可手工调用的 OP 脚本。每个 T 是短事务；一行含多个 T/OP 时仍由各自唯一写者分别完成和确认，不得持有前一事务等待下一步或外部结果。A/B/C 表示身份，T-B 是 boundary 事务，二者勿混。

|阶段|事实、发布条件与失败出口|
|---|---|
|T-A|真实 step 返回 `external_target_requires_commit`，在同一 T2 提交等待、K、intent、handed_off 和额度预留；无 B effect/claim/义务/boundary。|
|T-S|扫描已提交 intent，验恢复门、未取消、A fold、pin、预算，唯一 CAS 占用、固定 B effect/执行/义务三个 ID。只登记计划身份，不创建可派发任务。|
|T-O / 签发|原键 OP30 独立提交 planned，第二连接核真实最新状态、代次与身份；Replay 回执不能证明当前仍 planned。再经上游义务服务按原身份与预期 generation 做一次受管 adoption（不改 planned 状态），独立提交、重读 adopted 后才签发并绑定；过期或无效不进 K。|
|T-K|先验 T-O、有效批准与预留；受限 Cordis 入口按预定 ID 一次创建并 claim 独立 B，提交后受管 V25 才执行 OP20，分别留证；两次 claim 不共用 token。|
|T-X|OP20 确认后由 B3 受管接缝调用 5a 的关联入口，持久化 `g9_external_bindings` 含 approval 引用摘要，独立重读后才准 OP21；无桥接即停。任何提前退出由受管恢复者锁核原 claim 与义务、记待核查债；不得伪造 T-X。|
|T-B|OP21 同事务写边界并消费批准，仅 Committed 才可继续。26 精确重读 boundary；按 §6.3 核销 B 预留，核销缺证停止。不得把核销重读当作动作许可。|
|最终授权 / E|32 时钟采样→22 重验→IDLE→时钟和 lease 界限→强制 33（§6.5 竞争规则）→再验所有参与连接 IDLE、剩余时限仍足。仅同一次合法控制流允许一次事务外动作。任一拒绝/未决均停止；禁止由 restart/replay 重新进入 E。|
|T-V / T-P|事务外持久化 evidence、OP31 记录 outcome、复核原响应字节、OP23 结算并对账义务；T-P 经专用入口只投影 B。`EX/native/src/lib.rs:1635–1684` 中 23 Replay 也非本次调用成功；需按原身份核查，不重做 E。|
|T-R / T-C|锁内重算资格，唯一 `resume_key` CAS＋创建 lineage＋授予 C claim 原子提交。专用适配器仅交付原 C，使用已绑定结果与续接输入而非原请求重跑；T-C 在 fresh guest 上建立新 root，step binding 与业务结算原子提交。|

**L-05 资格不是投影的同义词。** `RT/settlement_projection.py:140–211,317–410` 查多张表并允许 `unattributed`；不能单靠 probe、Python 预读或义务状态继续。T-P 和 T-R 均要求在权威写者内锁验 intent→B、原 Cordis claim（含 owner）、external execution/attempt、ticket、原 fence、generation 及实际目标与输入摘要，核唯一义务、最新归属和结果链。`EX/schema_v1.sql:275–296` 的 effect 索引不唯一，`EX/schema_v3.sql:449–468` 创建时是 unattributed。上游须经唯一义务服务提供受管归属确证（adopted）和仅对 G9 的排重约束，涵盖并发 create 与代次变化；不得用 SELECT 后再写或无行行锁充当唯一性。无通用受管接口停 5a；实际 G9 组合排重未证停 5b，不改变旧 profile 的既有语义。

**代次传递。** 30 初建为 `unattributed/planned, g=1`；由义务服务在签发前检查原 run/episode/fiber/effect 预绑定及目标摘要，CAS→`adopted/planned, g=2`，相同 adoption key 重读同一回执，ACK 未决停。并发另一义务、身份不同或过期 generation 均拒。`EX/native/src/lib.rs:1374` 现以 `Some(1)` 起步，故 **B3 需传入真实最新 g**，不是把新代次硬填进旧 FFI。T-K/X 绑定 adoption 的 g；21、31、23 与服务每次变化用前一已证 g 作 CAS 输入，后继采用实际回执和权威重读的 g，不猜增量。T-X 的历史 g 不追改，T-P/T-R 验合法连续转换与最新 g，断链隔离。

|外部结果|义务与 boundary|B 的投影与 A 的退出|C 资格|
|---|---|---|---|
|responded_ok|adopted、settled、边界匹配、完整结果链|专用 v1 success，核 B 的 terminal digest，A 保持等待至 T-R|仅通过全部 ready 条件才走结果分支|
|responded_error|同上，真实错误记录与摘要一致|专用 v1 failure，禁止误投影为业务成功|只允许预绑定的错误续接；否则明确失败，按需补偿|
|known_not_sent|同代未发送正证，adopted、resolved_not_sent；无 boundary 与有 boundary 但能证明未执行分测|链完整时专用 v2 not_sent 以原请求回执比对，B 无 outcome。若 20 前、无桥接或缺投影记录，只按上游显式未发送证明经受限 abort 收口；未证则隔离，不虚构 v2 receipt，也不把 A 判未发|否|
|send_uncertain|边界/动作未决，或义务 unknown/visibility_unknown|仅在完整对齐的 settled 事实允许时投影 v1 unknown；不满足 `_facts` 时不作普通投影，权威核查者将 A/B 隔离并登记可见 debt|否；无自动重试|

完整结果链要求唯一可见 outcome、SETTLED 记录、settle receipt、原票据/摘要一致；有响应还须核实际 tool result、CAS/JSONL、wire 字节域及归属。T-P ACK 丢失以 T-X 的**原** claim 重读（`CD/schema_v10_claim_owner.sql:14–15` 对 not_sent 不留 last_claim_owner）；不得从当前会话重造。T-R 还须 A 唯一等待、原投影 committed 或精确 replay、当前恢复门/授权/pin/预算全有效、无取消、阻断债、补偿或已消费 lineage；已有 C 只读。任一歧义（含多条义务、归属未证、第二结算）一律停发、隔离、登记核查责任。

### 6.5 崩溃、取消、补偿、恢复矩阵

逐窗在真实连接/owner 上以提交前后屏障、进程中断、ACK 丢失、双竞争、重启重读取证。commit/rollback unknown 先弃连接、原键重读；无证明则 withheld/in_doubt＋可见 debt，禁 legacy/fake/普通 settle 兜底。**absence 不是证据（L-01）**：缺义务/boundary/record/JSONL/CAS 水位/`restore_epoch_checks` 行，读失败、N/A、epoch 变化不得推出 not_sent 或已撤销；只原身份、同 epoch、owner 代次与水位齐备才可分类，且接入全部缺行与重派入口。

|#|窗口|唯一动作（禁项即判红）|
|---|---|---|
|1|A 回滚|intent/handoff/B effect、义务、B claim、boundary、send 增量均零，允许 A 的 prepared 已存在；禁提前消费|
|2|A commit ACK 丢失|按 A UUID 查 fold/step/K，仅已提交才扫描；禁重进 A|
|3|scan 竞争/T-S ACK 丢失|按 PK+generation 重读唯一胜者与 B ID；禁双占用|
|4|S 后 O 前|核占用、原键 receipt、owner，证未创建才补 O；禁换 ID/跳 O|
|5|O ACK 丢失|同 principal/key/method/payload 重读或幂等重呈；禁 Replay 当许可|
|6|O 后 K 前|核当前义务和批准签发回执，planned＋OP25/26 重读，交受管恢复判定；禁缺行推未发|
|7|K 后 B 前、claim ACK 丢失|分别在 Cordis claim 与 OP20 提交后中断；核原 incarnation/lease/fence/ticket，20 Unknown 即停；禁复制 permit 或再 claim|
|8|K 后桥接前/ACK 丢失|查原 claim 与桥接唯一行，无桥接禁 21；禁补 token|
|9|OP21 Replay、Unknown、Conflict 分测|本次 FFI 立即失败、零动作；不得以重读补发或推断 not_sent，后续核查另走恢复门|
|10|boundary 后至动作返回前崩溃（含核销前/后、动作已发生）|隔离并核销已证边界，按原 execution/attempt/wire_sha256 分类；禁重发|
|11|响应到、evidence/31 不全|核原字节/CAS/JSONL/归属，OP24 reconcile，缺失隔离；禁重构|
|12|31 后 settle 前|核 visible outcome，只走受管 promotion；禁凭回执恢复|
|13|settle ACK 丢失|核 execution/fence/settle receipts，仅原 owner 幂等重呈|
|14|settle 后投影前/ACK 丢失|原 effect key 与桥接 token 只补 B projection；禁通用 settle|
|15|第二义务/多结算/归属变化/伪 lineage/跨 run/旧 fence|`_facts/_validate_facts` 与锁验，conflict 拒并审计；禁首条猜|
|16|ready 后 R 前、R ACK 丢失|重算谓词，唯一 `resume_key` 查 C；禁第二 C|
|17|C claim 后/执行中崩溃|读 admission/fold/step binding，仅证 fresh 才执行；禁盲重进|
|18|C commit ACK 丢失|原 C 精确 terminal/receipt 重读，对账一次结算；禁再建 attempt|
|19|取消/撤销在 A/S/O/K/boundary 前|每界重验封新动作；义务只按权威未发送关闭；禁凭 cancel 推 not_sent|
|20|boundary 后取消、迟到响应、R/C 竞态|保原外部事实，禁新 step；锁下已提交先赢，迟到可审计、记债或按影响补偿，不能重开续接|
|21|父业务/C 失败且 B 已有影响|按 C2 policy 调 start_compensation，独立 execution/边界/结果；禁整树回滚|
|22|恢复点变化/证据缺失|关派发、冻结旧 generation、分类 open dispatch；禁旧授权重发|

**L-06 授权与取消。** 21 消费批准不等于执行。上游需使 33 的同一短事务在既有批准检查之外与取消/撤销共用一个可串行化的 G9 授权决策（由原权威持锁重验取消、代次、恢复门并记录一次性决定）。线性化点为此事务明确提交；现有只读 checkpoint 单独不够。撤销先提交则 E=0。授权先提交但尚未动作时，若发现已失效则不动作；否则最坏允许本次已授权动作一次，后到撤销禁止任何新动作/续接，已产生影响只对账或补偿，不承诺跨事务物理抢占。授权 ACK 丢失、IDLE/时钟复验失败、崩溃均不得基于已记录决定重新发。测最终授权前后、调用前后、迟到结果与 T-R 竞争四类屏障，保留实际调用计数。

**分界反例（M5）。** T-S 仅检查当前 run 权限、取消、代次、预算与恢复资格，赢者只固定身份；不得获得 B 执行权。T-K 的 Cordis B claim、OP20 的 V25 claim、OP21 的边界消费、OP33 的动作授权，分别由各自权威在 **该次写入事务内部** 按 §6.3 的共享锁序再核上述条件以及对应批准、有效期、原身份和前序事实，不能复用上个事务的检查结论。撤销/失效在某界先赢，该界及后续新增事实全零：例如 T-K 已提交但 20 前撤销，保留 B 的 Cordis claim 待核，V25 claim、boundary、动作均零。各界前后都用双连接屏障核独立行数与调用计数；不能只验零 E。21 已消费批准后，业务取消仍需独立于旧 approval_revoke 的可见取消事实，33 必检查。

**M4 / M5：A 无正常 C 结算时的唯一出口。** v16 的受限 `finish_g9_wait` 锁原 A、存在时的 B、run、intent 和 lineage，核 §6.3 预留与原身份。按 `(intent_id,终止阶段)` 幂等，业务终态与唯一原 A 的 Cordis request receipt、关闭事件及预算变更同事务提交，复读只返原结论；不更改旧 attempt 的 handoff/abort，不生成假的 C step。取消态无 outcome，失败态有合法失败 outcome/digest，两者均写 settled_at、清除 claim；不能满足 CHECK 即停。无 C 正常结算时由专用关闭分支处理原 batch 并交还既有 run 终态屏障，不调用普通 reducer 启动下一模型。

|条件|A / fold 与业务收据|预留、后继与责任|
|---|---|---|
|B 有明确未发证明，或错误无续接分支且无需补偿|A failed，记录具名原因和唯一失败收据；B 未发不代表 A 未执行|C 未入场释放；B 按边界状态独立处理，无新后继|
|取消/撤销赢，已分类且无需补偿；或原 C 在 T1 前过期且已证未入场|取消对应 A cancelled；单纯过期 A failed；保留既有 lineage 和终止事件，不造 prepared|释放未用 C，不退已核销 B；不再授予 C|
|C 已执行后失败且 T-C 全回滚，已证无成功提交|按原 attempt 的真实 fold/abort 记录 A failed；已提交的普通业务结果只读|C 预留核销并扣一步；有外部影响另走补偿，不再建 C|
|事实不明、需核查或补偿|先持久化 `resume_closed`，隔离 A/B，保留原事实与唯一责任债，不能先写业务成功；原受管恢复者核清后才能进入对应终止出口|未知份额 held；无后继，补偿未决保持关闭|

**补偿与恢复互斥（L-06）。** T-R 前共用 intent generation 和分支 CAS：只有未关闭且未选择者可选 resume；取消/失败先赢则永久封闭 resume。封闭后可根据迟到证据首次选择补偿；T-R 先赢后 C 失败/撤销也允许按已证影响另行补偿，不删除 lineage。两条入口均用同一 `impact_key=H(B execution,attempt,boundary_id)` 排重，锁下先持久化决定，义务服务按同一影响只开一个补偿流程；已终结 A 不翻案，迟到只追加审计、债及必要补偿。补偿成功后未终结 A 按原失败/取消原因关闭。`EX/schema_v2.sql:190–201` 的次数 <3、距首次 <5 分钟均须核，测第 4 次、恰 5 分钟、重复键和并发 CAS；每个获准尝试独立身份/预算/边界，未知与 ACK 不明不得自动重发。必测 E→取消封闭→迟到确认影响（零 C、至多一次补偿）、T-R 与补偿竞争、C 失败后重复通知。

**L-01 恢复门先于所有分类。** 同一恢复点与 owner 世代连续、原提交已决、PG/JSONL/CAS 水位与边界有正证才可做核查分类；全部未结派发完成分类后才可恢复派发；T-S、O/K/X、21、33、T-P、T-R、C 交付和补偿的每次恢复/重入都要复查，包括 owner 内部 ACK 分支。正常首次执行也要有当前连续性基线，不能以空表自证。对 COMMIT 在途，先由受管写者用原键串行化并核实原事务终局；对旧 PG 点或不可证明的代次则先关闭派发，冻结旧授权。两者都不能仅由未查到事实推断 not_sent 或允许第二次动作。恢复期间只允许核查、隔离和登记债；不得回写已发布结果。

**防止旧全绿快照自证。** 不把同一 PG 内的绿行、可见 fence 或 PID 相等当作跨启动连续性。首版选择保守路线：受管入口每次冷启、数据库重连且无法证明同一实例连续、恢复或 owner 代次变化均先关闭派发；以原 owner 的独立保管证据（不与 PG 同回退的 JSONL/CAS 高水位、当前实例/代次见证）对账，由原恢复权威重建新的 epoch 并封旧 fence。所有消费者在本次可验证的实例生命周期内才允许读取该资格；旧快照即使含同一 owner/fence 和完整全绿检查也不得复用。无非同退见证则持续关闭、只核查，不新建第二账本。负例要同时恢复旧全绿行与原可见身份；同代 COMMIT 在途另测，不以旧绿或超时推断未发。

`EX/schema_v1.sql:820–863` 六项持久检查与 `EX/schema_v3.sql:1029–1104` 六项受理检查不能机械映射，`recorded=true` 只证请求回执。上游须交可持久、同 epoch 的实际 writer 和所有消费者的派发门，绑定恢复点、证据水位、owner/fence、open dispatch 分类、检查人/时间及检查单；新 epoch 一律重新关闭，缺行、N/A、未决不放行。必验真实 owner 重启、PG 回到动作前的较早点但动作已发生、原提交在途、缺外部响应 CAS、JSONL 截断、代次断裂、未分类边界及完整一致对照。各自核零误判、零重发、原结果不变；不以同点 cold-copy 或回执模拟。上游能力不足须另立 successor，本包不直插表。

### 6.6 接口合流时必须走通的两条轨迹

- **正常与错误返回**：选择已通过资格且只含一个工具 A 的 run，结算前预留后仍有至少两步。分别注入 `responded_ok` 和允许续接的 `responded_error`；比较 T-A、T-P、T-R、T-C 各点的剩余步数、活动业务数、原 batch、历史和 successor。只有 T-C 改原 batch、扣一次原业务步并提交 `(A,0)` 的模型后继。B 仍可按自身标识核查，C 普通业务历史不重复暴露 B。若缺专用关联或 C 重启交付，整条路径不成立。
- **外部已发生、PG 落后**：保留外部动作计数和真实证据，将隔离 PG 还原至仅有 T-O 的点及有 claim 无 boundary 的点分别验证。先在 owner 入口拒重派，按原 K 标记待核查，观察零新增动作、零假未发、零新 C；再做同一恢复代次下原提交尚未决的对照。前者不能靠原 key 再送一次，后者不能把暂时不可见当回滚。均须证明分类者先查恢复门而不是先做 absence 推断。

## 7. 原 ID 追踪表

以下全部为未来判据。每个 ID 拆正、负子例与可复算差分，波号即 G9 后缀；§3 的探针不能代替 §5 的集成向量。§6 的事务窗口均是 C 组强制子例，单列结果，不增删原 38 个 ID。表中 B/C 用作入口时指语言/续接测试，用作身份时指外部 effect/恢复 attempt。

|谓词|波/入口|通过证据|
|---|---|---|
|P1|1 S/Q|W01–W04 live 与 static，拒绝零进入|
|P2|0E、1–2 E/S/A|两轮锁、resolver/native、engine 指纹、交叉加载拒绝|
|P3|2–3 A/B|三语言独立 build.json、两轮同字节、B 全向|
|P4|2 A|A01–A10 真 PG、受控 query/invoke|
|P5|4 D|D01–D05 原账本、单 settlement|
|P6|5 C|C01–C08、§6 每窗、真实 V25 与恢复|
|P7|1–6 Q/A/D/C/I|无策略、生产、撤销、漂移、普通角色、直 SQL 及绕路零执行；正例只限资格|
|P8|6 R01–R05|同候选旧版实跑和 cleanup|
|P9|6 I|README、matrix、ledger、两份独立复核记录及 digest|
|P10|0/6 I|原分母与 S1 并列，逐项状态和缺口不可删|

|ID|波/入口|观测与拒绝判据|
|---|---|---|
|W01|1 S/Q|exact surface；错版本、缺 async、额外 import、未声明 WASI 拒|
|W02|1 S/Q|三 world 各准入，六向互冒、core 带 async、host 带 stream 拒|
|W03|1 S/Q|函数 kind/async 位入摘要，错放同步 world 拒|
|W04|1 Q|独立 approval/attestation；借用旧审批、错 build 拒|
|A01|2 A|真实 async 初始化/根/子入口和最外层让出；同步冒充、只耗尽总 fuel 才退出均拒|
|A02|2 A|真 invoke/query、兄弟隔离与挂起安全点；错目标/回调、越权/RLS、失败子树残留均拒|
|A03|2 A|真实 future 单 resolve/consume；零 wake、空 wake、自唤醒无业务进度、重复完成分别判定|
|A04|2 A|真实 stream 多块，改变读粒度比有序字节、EOF 与峰值；模拟类型、超限、乱序、提前 close 拒|
|A05|2 A|按 §3 分根/子计算、协作、静止、SPI 锁等待；证入口与中断先后、最大切片、取消时延、同 PID 健康，不以 kill 冒充|
|A06|2 A|写端真实 Pending→消费→完成，满容量不丢块；双向等待有界拒绝，区分重轮询与业务进度|
|A07|2 A|typed error、PG ERROR、清理二次错误与中断竞合；无穿栈/成功发布，空状态与已污染状态不得混算|
|A08|2 A|父子 fuel 只计一次、失败与子回滚不返还；同步 SQL 含发布阶段不延长根/外层截止|
|A09|2 A|实例 nonce 与重置哨兵；跨 step 状态/句柄复用拒|
|A10|2 A|资源净零；检查持久 schema、摘要前像白名单，无 task/waitable|
|B01|3 B|C17→Rust 子帧 WAIT；两宿主 step 不计|
|B02|3 B|Rust→C17 结果影响调用方；异事务拒|
|B03|3 B|MoonBit async callee 身份，core 替代拒|
|B04|3 B|MoonBit async caller 真 import，缺工具 NOT_RUN|
|B05|3 B|相同向量 response/error/stream 摘要一致，错字节红|
|B06|2/3 A/B|父子恢复前后 PID/xid/root attempt 相等，跨连接反例|
|C01|5 C|提交前仅截断；A 回滚时 intent、B 义务/claim/boundary/动作均零，旧 worker 不抢 B|
|C02|5 C|A→B→C 新 attempt 与 fence；T-R 后崩溃只交原 C，旧 fence 能读历史不能写|
|C03|5 C|C 新 root/step/实例，旧 handle 拒|
|C04|5 C|独立 observer 证 OP30→20→桥接→21；未桥接零 21，20/21 Unknown、21 Replay、无有效批准均零动作|
|C05|5 C|补偿与 T-R 排他，覆盖 C 失败、次数/时间边界、撤销与不可逆授权竞合、未知结果不重发|
|C06|5 C|先验恢复门，历史缺行与提交未决分测；四类结果、第二义务、CAS/JSONL 断档无假 not_sent、重发或误续|
|C07|5 C|并发只建一个 C，成功/失败两路各出唯一正常模型后继；原业务只扣一步，外部预留与核销在崩溃后幂等|
|C08|5 C|持久字段、digest 前像与重启证明只有业务数据，无 durable stack|
|D01|4 D|activate/invoke/settle 走真实 claim，子帧不增 attempt；旧路径不可抢占、旁路或污染历史|
|D02|4 D|取消与执行/发布顺序可复核；取消赢后不发新 step；锁图含反序并发和超时清理|
|D03|4 D|相同身份一次 receipt，重复仅重读/拒绝；相反锁序与未证回滚不得双写|
|D04|4 D|prepared 后过期、换 fence、abort ACK 丢失；旧事件只读、unknown/debt 有责任人且重启可见|
|D05|4 D|重启前后实际调用差分零，未决不得 fallback 或重进；5 另测桥接与 C 交付|
|R01|6 R01|G5 core 合同、resolver、执行、封装全绿|
|R02|6 R02|G6 B 三语言 core 构建与 live，非 async 证据|
|R03|6 R03|G7 同步、X01、旧合同及 Harness R2 回归|
|R04|1/6 R04+Q|角色成员、owner/ACL、函数/触发器、PUBLIC/private 拒绝|
|R05|每次 M/6 R05+G|旧集合、g9 逐波闭包、保留洞、未知版本、两轮 apply/replay/cleanup；准入与可执行分封，错库/升级/篡改拒绝|

## 8. 验收运行单与证据

### 8.1 待建入口（本轮禁止执行）

未来在仓库根、独立干净候选副本按当前波与已冻结范围串行执行适用命令；环境预置 `PGRX_PG_CONFIG_PATH` 为锁定 PG18 pg_config 绝对路径，`CLANG_NO_DEFAULT_CONFIG=1 CARGO_NET_OFFLINE=true UV_OFFLINE=1`，固定隔离 CARGO_HOME、target、locale、时区、remap 和只读 vendor；无凭据、无真实 provider、无共享安装前缀。缺坐标先 BLOCKED。每轮新 scratch/PG/证据目录，0 包按目录自取 E bundle 并校验；正式入口默认跑全包，不以无参数跳过 live。下列是命令目录，不是无条件串跑脚本。E/P/0C/0M 为四探针，S/Q/G 为 static/registry/accept，A/B/D/C/I 为 L1/语言/L2/L3/集成。执行顺序遵循 §1 依赖图；每阶段先完成所需构建，再跑对应命令。

```bash
uv run --frozen python v29/.scratch/g9-0-followup/engine/run_engine_probe.py
uv run --frozen python v29/.scratch/g9-0-followup/pg/run_pg_probe.py
uv run --frozen python v29/.scratch/g9-0-followup/c17/run_c17_probe.py
uv run --frozen python v29/.scratch/g9-0-followup/moonbit/run_moonbit_probe.py
uv run --frozen python v29/tests/test_g9_async_static.py
uv run --frozen python v29/tests/test_g9_registry.py
uv run --frozen python -m v29.migrations accept --profile g9
uv run --frozen python v29/tests/test_g9_async_live.py
uv run --frozen python v29/tests/test_g9_async_languages.py
uv run --frozen python v29/tests/test_g9_scheduler.py
uv run --frozen python v29/tests/test_g9_continuation.py
uv run --frozen python v29/tests/test_g9_integrated.py
```

E/S 分别调 scratch 和正式隔离构建；正式两轮各执行并记录。由 §3 的范围清单先行冻结，6 时 `g9-manifest.json` 绑定同一 `scope.languages`（全量 = rust/c17/moonbit；G9-S1 = 经 §3 裁决的语言/方向/层级子集），冻结后本候选内不得改；改 scope 即新候选并重跑两轮。本表只裁正式构建范围，不裁 §3 的 E/P 公共门：S1 仍须 0E/0P GO 与 Rust 参考成立。

```bash
cargo +1.99.1 build --manifest-path v29/wasm/pgagent_wasm/async_resolver/Cargo.toml --release --locked --offline
cargo +1.99.1 build --manifest-path v29/wasm/pgagent_wasm/async_native/Cargo.toml --release --locked --offline --no-default-features --features pg18
bash v29/wasm/languages/rust/async/build.sh
bash v29/wasm/languages/c17/async/build.sh
bash v29/wasm/languages/moonbit/async/build.sh
```

全量 scope 五行全跑。G9-S1 必跑 resolver、native 与 `rust`（G9-2 参考实现必需），`c17`/`moonbit` 两行仅当对应语言已冻结进 scope 时执行；未执行的行走同一记录格式记 `NOT_RUN (scope-excluded)`，不得删行、改 argv 或把未跑当通过。两轮按 §8.3 的 clean 规则，语言包另记 `build.json`、raw wasm/component digest 与确定性字节比较。上述是拟建 CLI 合同；若 E 证明新单元不能用该工具链，先登记新坐标重做 E，禁止静默替换；语言因工具链 NO-GO 被排除时，须附 0C/0M 的可复现 NO-GO 与具名阻断，不能用省略命令代替。

`test_g9_async_languages.py` 仍跑，按 scope 逐语言输出；scope 外不得因缺产物判红，也不得计 PASS。分母不随 scope 缩小：matrix/ledger 仍列原 38 个向量与 P1–P10；scope 外语言的 B01–B06 行保留并标 `NOT_RUN (scope-excluded)`（有可复现 NO-GO 时另记原因），不计 PASS、不删行；scope 内 B06 仍必测，B05 至少两门语言才计。只有 `G9-S1` 预先冻结的限定分母全绿才可写 G9-S1 PASS，且不得写成三语言或原分母 PASS。

**S1 分层执行规则。** 语言与层级分别冻结：S/Q/G、A、B06、I 的范围核验及 R01–R05 不可删。只声明 L1 时 I 从真实资格入口验 L1，未纳入的 D、C 入口与其集成子例标范围外；声明 L1+L2 时 I 必走真实 worker→L2→L1、D 全跑，C 未纳入单列。全量 I 必达 5、C 全跑；不得因上游未交、命令失败或缺证事后选 S1。§8.2 旧版回归仍按原语言与原 profile 执行，不因新异步范围裁剪。正式 manifest 在 6 创建，之前使用 §3 合流时冻结的私有范围清单，6 原样绑定其摘要。

### 8.2 已有入口（将来复跑）

以 `DR/v29-g7-conformance-matrix.md:91–145` 与 `DR/v29-g5h-r2-pass-evidence.md:19–65` 为起点。以下为 Bash，循环每次只跑一个独立脚本，按展开后的 argv 逐条取证；每组独立设置 `set -e`，失败即停。历史 detached 校验另以原候选和已有只读 bundle 配 `G7_EVIDENCE_ROOT` 运行 `uv run --frozen python v29/tests/test_g7_evidence.py`，缺 bundle 如实 NOT_RUN，不把新候选套旧 write-set 或算新证据。

```bash
set -e
# R01 / A3
cargo +1.99.1 metadata --manifest-path v29/wasm/pgagent_wasm/Cargo.toml --locked --offline --format-version 1
cargo +1.99.1 build --manifest-path v29/wasm/pgagent_wasm/Cargo.toml --release --offline --locked --no-default-features --features pg18
for t in contracts g5_expected_contract g5_resolver_pin g5_registry; do uv run --frozen python "v29/tests/test_${t}.py"; done
for t in g5_admission g5_role_audit g5_approval g5_trust_chain_matrix; do uv run --frozen python "v29/tests/test_${t}.py" --live; done
for t in g5_cbor_profile g5_executor_registry g5_executor_role_audit g5_executor_trust_chain g5_executor_budget g5_executor_firewall; do uv run --frozen python "v29/tests/test_${t}.py"; done
uv run --frozen python v29/tests/test_wasm_executor.py --live
uv run --frozen python v29/tests/test_g5_g3_g4_integration.py
uv run --frozen python v29/tests/test_g5_packaging_staging.py --fresh-target
# R02
uv run --frozen python v29/tests/test_multilang.py
uv run --frozen python v29/tests/test_multilang_live.py
# R03 与 D 的 Harness 回归
for t in host_import reentry g7_capability g7_query g7_host_admission g7_registry g7_core_host_differential g7_integrated; do uv run --frozen python "v29/tests/test_${t}.py"; done
uv run --frozen python v29/tests/test_harness_dispatch_repro.py --expect=fixed
for t in protocol gateway composition idempotency negative inverse teardown process binding_unit attempts attempts_live dispatch dispatch_live dispatch_fixtures binding registry lifecycle crash attempt debt_unit listener listener_live listener_coordinator process_live process_session process_v25 process_v25_live runtime_preflight runtime_identity runtime_decision runtime_worker runtime_composition install_binding r2_prereq runtime_smoke_live runtime_f17_live; do uv run --frozen python "v29/tests/test_harness_${t}.py"; done
R2_ACK=2 uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_ACK=3 uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_LANE=c17-trap R2_EXPECT=fail uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_NONIDLE=1 uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_EXPECT=nostream uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_EXPECT=denied uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
R2_CRASH=1 uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py
# R04（加 Q 的全链角色反例）
uv run --frozen python v29/tests/test_cordis_role_audit.py
uv run --frozen python v29/tests/test_g3_sql_role_audit.py
uv run --frozen python v29/tests/test_g5_role_audit.py --live
uv run --frozen python v29/tests/test_g5_executor_role_audit.py
# R05（加 G、Q）
for t in contracts cleanup_debt_registry episode_registry episode_snapshot g5_registry g5_executor_registry g7_registry g8_joint harness_attempt harness_binding harness_lifecycle harness_r2_prereq harness_registry stream_model_append stream_registry stream_terminal; do uv run --frozen python "v29/tests/test_${t}.py"; done
uv run --frozen python v29/tests/test_g2_successor_ready.py --live
uv run --frozen python -m v29.migrations accept
for p in g1-r g2 g5 g8s g5h g7 g8s-next g8-local-agent; do uv run --frozen python -m v29.migrations accept --profile "$p"; done
# V25/G8 对照，不能替代 C
for t in g3_obligation g3_native_owner g3_v25_owner g3_v25_process g3_process_wire g3_process_security owner_model_action settlement_projection crash_matrix restore stream_restore; do uv run --frozen python "v29/tests/test_${t}.py"; done
```

### 8.3 两轮 clean 和结论算法

1. I 先冻结 `g9-manifest.json` 的 scope、case 清单、期望、预算、上游引用与分母。分别给探针、resolver、engine、每语言记 candidate_sha、dirty_tree_digest、source/lock/vendor/toolchain/feature/config/compiler/linker digest、环境与上游摘要。最终两轮同一候选、全新绝对路径、空 target/缓存、独立 PG 与 run-id，串行跑声明链及旧回归。比较确定性字节（含 native、cwasm、resolver、语言包）与规范结果；随机 ID 不跨轮比值，只核每轮关系。不得借历史预构件冒充 clean rebuild。
2. `prompt-exports/g9/<candidate>/<round>/<run-id>/` 私有 0700，文件 0600、排他新建、只追加新记录，碰撞即停，不改已有 evidence。每行记时间、profile/lane、case/subcase、正负、层次（static/fixture/host/PG/V25/restore）、实际 argv、环境白名单、输入输出摘要、exit、checks、状态、阻断原因、cleanup、日志 digest、复核引用。补充 PID/xid、yield/wake、peak/预算、取消延迟、资源差、身份/序号/授权代次、边界和实际入口/动作/receipt 前后计数及观测来源。独立最小权限 observer 验证，真实计数器做正对照，不能以常数零或不可观测当零。公开仅状态、数值、标识摘要；不写 key、Authorization、prompt/content/reasoning、原始响应、私有路径、permit/token 或 guest 内存。
   每条记录同时保留 `batch_index` 与独立 `db_run_id`。探针先分清事务外的同 PID 诊断和独立观察者能看到的已提交行；记录未进入、已进入后回滚、已提交三种对照及上限来源。L3 另记各边界提交及原事务已决证明、owner 真实返回阶段、授权先后、独立核销键和实际动作增量；同一外观的异常与明确拒绝不可互相代替。
3. 每轮核 scratch 退出、连接与进程无残留、共享前缀零写，保留失败诊断。FAIL、BLOCKED、NOT_RUN、跳过、零 cases、缺观察、两轮不一致、清理失败均不计 PASS。每轮后不同独立复核者只读核对同候选、证据哈希、旧 pin、失效窗口及漏项，记录人/时间/范围/发现/处置/digest；修订候选重跑两轮。matrix 按原 ID 拆语言/方向/窗口，ledger 记偏差与重入条件；README 写默认关闭、入口与非目标，final review 给原分母和限定分母。
4. 只有 P1–P10、全部 38 个原向量及其必测子例、旧回归与两轮复核均闭合才写 **G9 PASS（C17+Rust+MoonBit）**。经 §3 预先限定且其分母全绿才可写 **G9-S1 PASS（列明范围；原始三语言/能力范围未满足）**；其余保持未完成。当前未决且能改变排期的仅为 0E 离线锁与隔离、0P 可中断 ABI、C/M 可行性、升级路径、L2/L3 交接锁图和真实 owner/restore 输入，均按上述具名门返回，不凭计划裁定成功。
