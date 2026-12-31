# V29 G8–G10 统一路线图与分派顺序

基线 `f73faab2`；本文件只定依赖、写域和验收排期。不可从计划推导产品 Gate 已通过。用户确认：**CopilotKit、官方 DeepSeek API `deepseek-flash` 实测与 macOS 真 Swift 均纳入首版；G9 在工具链有阻断时允许另列有限范围**。协议不在此重复；见[共同合同](../designs/v29-g8-g10-common-contract.md)及[现状审核](../reviews/v29-g8-g10-baseline-review.md)。

## 1. DAG 与里程碑

| 波次 | 可并行启动与合流条件 | 出口 / 暂估 |
|---|---|---|
| W0 定界与证据 | A1 控制端口合同、A2 CopilotKit 自定义 bridge/连接能力验证、A4 DeepSeek/V25 最窄接缝与离线契约、S0 stream 合同、N0 真 Swift 工件/协议、G9-0 的 0E/0P/0C/0M 首批；各自取证，不等 G8-F/G7-X。S0+N0+G4 持久身份对齐后锁住读写/路由接口；分 lane 记录 lacking input。 | 1–2 个工程日；Swift 制品授权/离线依赖、实际 CopilotKit 版本、async probes 的依赖不在估算内。 |
| W1 各轨首版 | A1-start 接受控本地 DriverPort（离线 profile `g4v2`，因 `CordisSqlDriver` 依赖 `advance_v2`）；A1-read 在 S3/S4-min 后接 Python HTTP 读面，A2 可先用 seed cursor 与 mock 后端独立开发；S1/S2 改 additive registry/writer，S3 reader、S5 terminal、S6 payload/sink按接口分头并行，S4-min 接 S3；N1 Cordis admission/binding 与 N2 Swift supervisor 分头，N3 接两条；B3-M（V25 in-process model action）与 A4 离线协议并行，A4 live 等 B3-M。共享 SQL/migrations/worker 由集成台串行。G9-0 GO 才进入 G9-1/2，不与 native supervisor 相互阻塞。 | 假设已有离线 Swift 与前端依赖，5–9 个工程日（并行关键路径粗估），产出三条三轨子验收；不能先用 mock 联验挂真 Swift 标签。 |
| W2 A3 三轨联合验收 | A1 + A2 + **A4** + **B3-M** + S0…S6 首版项 + N0…N3；B3-M 未通过则真实联验记 `not_run`。实际联网使用官方 `deepseek-flash`、真实本地 PG/Swift 和 CopilotKit；先用 CLI 排错但最终必须是 UI。 | 取得 A4 窄 owner 接缝和实际 provider 可用性后再估联合节奏；无真模型证据不得过关。仍不含 G8-F、G8-S 全矩阵、G9 或生产。 |
| W3 继续并行 | 通用 V25 生产恢复、多 provider 和真实联网的完整故障矩阵不作为 A3 首版前置。G8-S 剩余 S4/S6/S7，G10-N4 扩读，F1/F2 故障矩阵准备并行。G9-2 后并行 G9-3 与 G9-4；B3/B5/B7/C2 先对齐义务/投影/恢复，再解锁 G9-5。 | 不以 Gate 编号排列，不把 spike 时间当交付承诺；待 W0 和 W1 用维护者容量与环境事实重排。 |
| W4 各自收口 | 满足各自范围才结算 G8-S 完整、G8-F reference freeze、G9 完整/有限范围等；G10 名字与扩大 rollout 另定。 | 分开证据、分开结论，无默认生产打开、无隐含 gate 通过。 |

DAG（没有写出箭头就不是硬前置；W0 先验证依赖形状）：

```text
G4 Cordis/Session + 17/22 已有 schema 能力 ─┬─ A1 local control ───────────────┐
                                         ├─ S0→S1/S2→{S3→S4-min,S5,S6} ───┼─ A3 本地联合
CopilotKit bridge 版本可复验 ─── A2（接 A1-read；A1-read 接 S3/S4-min） ──┤
Swift 协议/资产 ── N0→N2；N0 合同+D0→N1；N1+N2+A1→N3 ───────────────┘
S1…S6 完整语义/WP4 余项 ──→ S7 完整 G8-S ──→ G8-F 的 stream 矩阵/最终冻结
A1 模型 slot + B3/B5 窄 V25 接缝 ──→ A4 官方 DeepSeek Flash ──→ A3 本地联合
同步 G7 资格输入 + G9-0 出口 ──→ G9-1→G9-2→┬─ G9-3 ─┐
                                            └─ G9-4 ─┼─→ G9-6（仅声明实测范围）
                     B3/B5/B7/C2 接缝 + G9-4 ──→ G9-5 ─┘
```

流水线依赖声明：A3 的故障反例只覆盖指定 crash/late-response/dispose，S7 的完整故障、慢消费者、restore、性能集合不提前作为首验前置；原 G8-F 仍审其最终声明路径，不要求 G9 首先完成（若将来把 G9 纳入 reference scope，才增加相应矩阵）。G9-0 探针与本地产品线并行；不能用共同 fixture 把 L1 async 等同 AG-UI streaming。

## 2. G2 / G5H / B、C 旧账怎么排

以 [pre-G7 排期 §4](v29-pre-g7-cleanup-and-sync-host-import.md#4-可与同步-g7-并行的遗留工作)、[G2 ledger §14](../reviews/v29-g2-deviation-ledger.md)、[G5H R2](../reviews/v29-g5h-r2-pass-evidence.md)、[A4 HM 对账](../reviews/v29-a4-g5h-hm-exit-recon-delivery-2026-12-28.md) 为历史来源。下表按行为拆分；一组旧账可能一小段是硬前置、全文不是。

| 分类 | 消费点与理由 |
|---|---|
| **首版硬前置（窄能力）** | G2/G4 实际消费的真实 principal/session/run pin、slot、claim/fence/settle、逻辑撤销及 debt 可见；只验证候选受影响入口，不要求 G2 Integrated 全量、M8-C successor creation 或所有 M8-R 组合。G5H 已有 17–22 依赖闭包用于复用真实 `run_stream_ensure` 及身份/锁契约，不等 HM 56 行、H4 或开 R2；SQL 已安装不等于生产能力已验收。B2 仅消费平台/可信制品与只读根、凭据/资源隔离；B4 仅消费同 run 的可验证重读和停用策略；B3/B5 消费 A4 的窄 V25 owner 发送、边界、结算、同身份重读和未知不重发，不等全部生产恢复；B6 仅需 start/replay/read 和已有基本身份护栏（不含完整交互）。C3 仅消费原 cleanup debt 的 pending/unknown 可见入口，不提前完成全矩阵。若这些窄入口本身不能复用，相关 S/N/A 切片停，不用 privileged fixture 或假状态补。 |
| **只阻塞后续能力** | **B2** 完整跨平台和结构性同 UID 隔离；**B3/B5** 完整 V25 生产 Driver/permit/owner 恢复仍阻塞生产与 G9-5，A4 已消费的窄接缝除外；**B7** 真实 Harness 结算/late audit/历史 replay 只在其能力被消费时阻塞 G9-4 或 5，不挡本地 native/客户端流；**C2** 外部 inverse/补偿是 G9-5、写工具和对应 G8-F 的前置；B4 生产 scanner/upgrade/通用 QueryPort、B6 steer/respond/cancel 命令持久历史及模型 interaction、B8 DB phase/teardown 扩面，仅对应启用这些能力；**C1** 正式 delivery declaration/completion、**C3** 完整 debt matrices、**C4** fresh-execution 准入或禁止矩阵按 G8-F/Integrated scope 单独收口（成熟既有行为不能替代全矩阵）。G7-X 由 G9-5 承接，不在此另排。 |
| **可独立收尾** | pre-G7 A1/A2 的 G2 绑证/rebind 与 M8-C 等分母对账（若未来实施改变已绑定文件，正式新候选结论仍需 rebind）；pre-G7 A3 的 G5 历史 Wasmtime 44 → 52/parser-v2 账目/证据维持，G9 涉及核心 pin/fingerprint 漂移才必须重新资格化；pre-G7 A4 的 HM 证据逐行 reconcile、R1/R2 与 H4 分母，pre-G7 A5 G0–G4 历史对账、B1 的向量/来源 housekeeping、各自可受审的偏差；使用旧验收证据须绑定实际候选及范围。不要把历史收尾做成联验审批门。 |

G2 r16 已有 `R+C 11/0/4/7`、`R-only 10/1/4/7` 机器结果，历史 `9/2/4/7` 仍有效于原坐标，不能把 r16 原样当本 HEAD 的再绑定。四个 park（C1–C4）不算已关闭。G5H 的 scoped R1 `18/18`、R2 opt-in closed 与 A4 的 HM `PENDING` 可以同时成立；不因先前的 B/C 名单就重做已验收行或推定未证行已交付。

## 3. 并行分派与单写点

| 首批拿单 | 独占输出 / 交接对象 |
|---|---|
| G8-A1 端口与 fake；G8-A2 UI | A1-start 独占本地 Python start/snapshot/CLI、A1-read 独占 HTTP stream adapter，A2 独占 `v29/ui/copilotkit/**`（不含 A3 的 `tests/joint.spec.ts`）；先交已认证 start/只读 connect 的 DTO、mock snapshots、版本锁与负例。 |
| G8-A4 真模型接线 | 并行做固定 `deepseek-flash` 的协议/离线矩阵、`effect_lanes` 路由与窄 V25 owner 接缝；A4 必须先完成独立的单请求无工具 smoke（不等于 A3），再进入联合验收。接口见 [G8 计划 §D.2–D.3](v29-g8-agent-delivery.md#d2-a4-per-effect-lane)。 |
| B3-M V25 model action | A4 live 的硬前置：在既有 native owner custody 内加受信、同步、父进程内 Python callback；默认关闭，不改 `v29_owner_execute` 旧行为；B5 验 outcome/settle/projection。见 [G8 计划 §D.6](v29-g8-agent-delivery.md#d6-b3-ma4-live-的硬前置)。2026-12-31 已批准；未通过 B5 验收前 A4 live 与 A3 real 仍 `not_run`。 |
| G8-S S0/S2 写面；S3 读面 | S0 负责 CAS/锁图/角色清单；写面、读面分路径，先交换 descriptor/cursor vectors，随后 S5/S6 接线。 |
| G10-N0 制品预检与 D0 接缝审计 | 分开交可信来源/真 Swift 可运行性，以及 install/revoke/settle 的 exact 写入口与无旁路锁图。D0 后派 N1，N2 可先用协议替身，真 Swift 资格仍等 N0。 |
| G9-0P/0C/0M + 0E | 仅各自 scratch copy/候选报告；共享锁由 0E 提供。只读复验同步 G7 输入，不提交产品异步实现。 |

**未来 profile。** 现有 `g8s/g5h/g7` 的精确集合不变。`g8s-next = g5h 已有 schema 闭包 + G8-S 首版 additive steps`（当前 `G8S_NEXT_REQUIRED_VERSIONS = g5h ∪ {29,30}`，使用 22 初始化，独立于 native）；`g8-local-agent = g8s-next + G10 native step`（当前 `= g8s-next ∪ {31}`，不含 G7 的 26–28 新能力，不开启 R2/生产，A3 唯一联合 profile）。两个 profile 及对应 `python -m v29.migrations accept --profile …` 均已存在；如果第一个实际依赖比表中更窄，由迁移单写人用真实依赖闭包校准，不改现有 profile 或悄悄引用 G7 fixture。G9 保留独立 `g9` 异步资格坐标。

**共享路径不并写。** 一名 migration 库管理员按候选排分配 `v29/migrations.py`、`v29/{cordis,wasm/pgagent_wasm}/migrations.py`、新 SQL/guard manifest、registry 共享测试 (`test_contracts.py`/G3/G5/G8S/G7)；首版合入优先 S1/S2/S5 所需 successor 与 N1，再接 G9-1 需要的号；G9 不为等待该 merge slot 停止 scratch。当前 `6` 保留；catalog max=31（29/30/31 已登记），probe=32；`18` 已被 `0018_cordis_harness_attempts` 占用，G8-S 剩余新 step 从 32 起由单写人登记并同步 probe。登记下一新号后同步全部未知 probe（包括硬编码脚本/测试/文案）、历史 profile allow/required set 和 digest；guard 在各自 profile 两轮 clean 检查含 rollback/replay。不要重用 17/19 或编辑冻结 artifact。

**同一 runtime 集成者**桥接 `v29/runtime/{worker,cordis_sql_driver,harness_runtime,harness_runtime_compose,harness_gateway}.py` 中确需的最小改动、审 worker 的 projection/withheld/eligible 分流；默认路径行为不变，N3 与 S5 的事务接缝由同一人检查，G9-4/5 后接。实现者交各自窄 adapter 与独立测试，禁止对同一事务 seam 分别叠 patch。主设计 §13.4 已冻结 **G8-S** 的写边界；原 G8 行仍只覆盖 G8-F 原始范围。其余产品切片以本表/各轨路径为候选扩展清单，先将确认的 Create/Modify/Forbidden 写入相应设计增量，不能把旧冻结证据或未实施候选视为现行写集。README、总 matrix/ledger 与权威文档由 release 整合者单写；README 是某些 source-binding 输入，不为纯文案改旧绑定。各轨 evidence 对应 lane 独占，不覆盖历史。

## 4. 验收与证据格式

每个包交：`candidate SHA / 未提交候选 digest、已绑定 upstream、完整 argv、环境/工具 lock、profile、向量 ID 与 PASS/FAIL/NOT_RUN、退出码、只读 observer 计数/必要 digest、cleanup 及独立 review`；只用合成输入、脱敏输出、私有原始记录不进公开文档。不记录真实 key、prompt/response 正文。脚本存在性、静态检查、spike、fixture 和实际 live 分别结算，有缺少的输入给出补证任务，不填空为 PASS。

## 5. 外部先例：候选机制与持久执行增强的延期决定

[持久执行先例审查](../reviews/v29-durable-execution-prior-art-2026-12-31.md) 比较了 durablegres、Absurd、DBOS、Restate、Hatchet，结论是**没有可替换的引擎**：任何外部 workflow/steps/journal 一旦接管执行，都会成为第二权威。经两轮 Oracle 复核（见审查 §10），当前采用 **`defer-most-with-minimal-now`**。

**候选机制（均非首版前置）：** Absurd 的 claim token / checkpoint 重放、DBOS 的 ownership token / park / patch / app_version、Restate 的 signal / awakeable / promise / select、Hatchet 的 poller / 有界队列 / wake-fallback、durablegres 的 `tx_step` / 记录时间随机 / guarantees 表。逐条落点与启用条件见审查 §4、§7；**不抄** Hatchet 的"先预留 offset 再 dedupe"。

**当前只做三项（0.5–1.5 天）：**

| 项 | 内容 | 估算 |
|---|---|---|
| M0-1 | 范围声明：当前不声明通用 durable execution、自动恢复、失主接管、跨版本恢复、外部 exactly-once | 0.1–0.25 天 |
| M0-2 | 接缝核验：随 A4/N3 确认现有 boundary、receipt 重读、条件结算、异常分流可复用 | 0.25–0.75 天 |
| M0-3 | 最小故障判据：四条窗口绑入 A4/N3/A3，不建新矩阵 | 0.15–0.5 天 |

**四条判据：** 模型已发送但结果未知 → 不自动重发、不伪成功；settle 已提交、ACK 丢失 → 原身份精确重读；native 已发送、随后撤销或崩溃 → 迟到结果不得新成功；UI 断线重连 → 只读已提交事实，零新增 attempt/start/外呼。

**不延的持久事实：** V25 boundary 后才外呼、未知不重发、Cordis fence/条件结算、native dispatch 身份与撤销、G8-S 提交后展示、cursor 不越未提交、G9 L3 committed intent/obligation/lineage。`effect_lanes` 只是按 effect 的结算路由，不是持久执行增强，不受本次延期约束。B3-M 是 V25 执行权威的窄扩展，也不是持久执行增强；但它是新 gate/合同，需单独裁决，未通过前 A4 live/A3 real 记 `not_run`。

**延期声明（引用时以此为准）：**

> 当前 G8-A、G8-S 首版、G10 首版及适用的 G9 切片，仅验证各自已声明的提交、身份、结算与读取语义，不声明通用 durable execution、进程重启后自动恢复、失主接管、跨版本恢复或外部 exactly-once。先例审查 A1–A11 均为候选机制，不因研究优先级转为首版硬前置；新增 ownership、recovery budget、app_version、patch 等延期至实际执行路径形成后评估，未验证项为 `NOT_RUN`。延期不豁免已有 V25 boundary、Cordis fence/receipt、native 条件结算、G8-S 持久读取及 G9 L3 committed obligation/lineage 合同；无法确定执行状态时停止，不自动重发或伪成功。首次引入自动接管、跨版本恢复、通用外部写，或进入相关 G8-F 冻结范围前，必须重新评估并按实际声明范围绑定证据。

**必须停下补语义的信号：** A4 无法证明 boundary 已提交就发送；worker 异常后可能自动重发；同一 effect 迟到结果可能二次结算；native 只能"先查 epoch 再另开事务写成功"；重连会新增 attempt 或模型调用；cursor 可能越未提交或读失败数据；要允许 owner 崩溃后自动接管、或新版本恢复旧 run；G9 L3 需要跨事务保留 guest 内存。触发后只停受影响切片，不冻结其他轨道。

**A3 一票否决验收卡：** 两个工具测试均走同一 run 的官方 DeepSeek API `deepseek-flash`→既有 G4/Cordis→pinned 真实 Swift→Cordis receipt→后续真实 DeepSeek 请求；UI 先显示至少一块已提交文本，断线期间又有一块提交，指定旧 cursor 重连至最后正文后 terminal，原 run/attempt 计数不因重连增长；dispose 后新调用无 IO；独立注入 Swift crash 不伪成功，迟到响应和收殓失败可观察。不准用 fake model、独立 API smoke、fake Swift、最终全文重新 start、浏览器内存历史或只跑 CLI 替代；真实请求必须在 V25 boundary 提交后由 owner 发出，逐 model effect 核对 `projection=committed/replay` 与 Cordis receipt；文本至少两块须来自两个不同上游 content delta，各自独立提交。B3-M 未通过时真实联验只能记 `not_run: model_action_profile_unavailable`。判定分级见 [G8 计划 §D.4](v29-g8-agent-delivery.md#d4-a3-真模型判定与夹具)：工具不足或单 delta 记 `not_qualified`，不变量违反记 `fail`，缺前置记 `not_run`，三者都不得计 PASS。A3 停止不阻塞独立 G9-0；A3 通过也不宣告产品总体 Gate。
